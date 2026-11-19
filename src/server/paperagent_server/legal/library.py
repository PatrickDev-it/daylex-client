"""Read-only access to the legal library: exact article lookup, lexical search, citation checks."""

from __future__ import annotations

import re
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

from ..dates import DATE, parse_date
from ..lexicon import ITALIAN_STOPWORDS, REQUEST_WORDS, VERB_NOUNS, fts_query
from .catalog import ACQUISITIONS, CODES, EXTRAS, NUMBER_PATTERN, num_key
from .citations import CONSTITUTIONAL
from .registry import CORTE_SITE, admitted, article_url

_NUM = NUMBER_PATTERN
# "art. 1219", "artt. 633, 634 e 642", "art. 5, comma 1, lett. a)", "articolo 2043 del"
_ARTICLES = (r"\b(?:artt?\.|articol[io])\s*((?:" + _NUM + r")(?:\s*(?:,|e|ed|-|ss\.|e\s+ss\.|segg\.)\s*(?:" + _NUM
             + r"))*)(?:\s*,?\s*(?:comma|co\.|c\.)\s*\d+[\w-]*)?(?:\s*,?\s*(?:lett(?:era)?\.?|n\.)\s*\w+\)?)?"
             r"\s*,?\s*(?:(?:del|della|dello|dell')\s+)?")
_KINDS = {
    "D.Lgs.": r"d\.?\s?lgs\.?|decreto\s+legislativo",
    "D.L.": r"d\.?\s?l\.(?!\s?gs)|decreto[\s-]+legge",
    "D.P.R.": r"d\.?\s?p\.?\s?r\.?|decreto\s+del\s+presidente\s+della\s+repubblica",
    "D.M.": r"d\.?\s?m\.?|decreto\s+ministeriale",
    "R.D.": r"r\.?\s?d\.?|regio\s+decreto",
    "L.": r"l\.|legge",
}
# "D.Lgs. 231/2002", "d.lgs. n. 231 del 2002", "decreto legislativo 9 ottobre 2002, n. 231"
_ACT_NUMBER = r"(?:n\.\s*)?(\d+)\s*(?:/|del\s+|,\s*)\s*(\d{4})"
_ACT_DATED = r"(?:\d{1,2}\s+\w+\s+)?(\d{4}),?\s*n\.\s*(\d+)"


# In the Normattiva "Codici" collection but repealed: the old public-contracts codes
# (replaced by D.Lgs. 36/2023).
REPEALED = ("D.Lgs. 163/2006", "D.Lgs. 50/2016")
CORE = ("c.c.", "c.p.c.", "c.p.", "c.p.p.", "disp. prel. c.c.", "disp. att. c.c.", "disp. att. c.p.c.",
        *(extra.key for extra in EXTRAS))
CORE_BONUS = 3.0


@dataclass(frozen=True)
class Article:
    act: str
    title: str
    num: str
    label: str
    rubrica: str
    text: str
    vigenza: str
    urn: str
    as_of: str = ""
    temporal_status: str = "snapshot"

    @property
    def citation(self) -> str:
        number = re.sub(r"^\s*art(?:icolo)?\.?\s*", "", self.label, flags=re.IGNORECASE).strip().rstrip(".")
        return f"art. {number} {self.act}"

    @property
    def url(self) -> str:
        return article_url(self.urn, self.num) + ("!vig=" + self.as_of if self.as_of else "")


@dataclass(frozen=True)
class Ruling:
    ecli: str
    kind: str
    number: int
    year: int
    filed: str
    dispositivo: str
    excerpt: str

    @property
    def citation(self) -> str:
        return f"Corte cost., {self.kind} n. {self.number}/{self.year}"

    @property
    def url(self) -> str:
        return CORTE_SITE + self.ecli


@dataclass(frozen=True)
class Citation:
    act: str        # the act key as the library stores it ("c.c.", "D.Lgs. 231/2002")
    num: str        # "1219", "2bis"
    text: str       # as written


def act_date_spans(text: str, references: list[Citation], articles: list[Article]) -> list[tuple[int, int]]:
    """Dates inside parsed act identities must match the canonical URN; never exempt operative dates."""
    canonical = {article.act: article for article in articles}
    spans = set()
    for reference in references:
        article = canonical.get(reference.act)
        if article is None:
            continue
        dates = list(DATE.finditer(reference.text))
        if not dates:
            continue
        issued = re.search(r':(\d{4}-\d{2}-\d{2});', article.urn)
        for stamp in dates:
            day = parse_date(stamp)
            if issued is None or day is None or day.isoformat() != issued[1]:
                raise ValueError('data identificativa dell’atto diversa dai metadati ufficiali: ' + reference.text)
            for occurrence in re.finditer(re.escape(reference.text), text):
                spans.add((occurrence.start() + stamp.start(), occurrence.start() + stamp.end()))
    return sorted(spans)


class Library:
    """One SQLite file opened read-only; a connection per thread."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._local = threading.local()
        self._aliases: list[tuple[re.Pattern[str], str]] = []
        for act in (*CODES, *EXTRAS, *ACQUISITIONS):
            for alias in act.aliases:
                self._aliases.append((re.compile(alias, re.IGNORECASE if alias.lower() == alias else 0), act.key))
        # Longest alias first, so "disp. att. c.p.c." wins over "c.p.c.".
        self._aliases.sort(key=lambda a: -len(a[0].pattern))
        self._act_pattern = "|".join(f"(?:{p.pattern})" for p, _ in self._aliases)

    @property
    def available(self) -> bool:
        return self.path.exists()

    def _db(self) -> sqlite3.Connection:
        db = getattr(self._local, "db", None)
        if db is None:
            db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
            try:
                for source, in db.execute("SELECT DISTINCT source FROM acts"):
                    admitted(source)
            except (ValueError, sqlite3.DatabaseError):
                db.close()
                raise
            self._local.db = db
        return db

    # -- citations ---------------------------------------------------------------------------

    def _act_key(self, text: str) -> str | None:
        for pattern, key in self._aliases:
            if pattern.fullmatch(text.strip()):
                return key
        for kind, pattern in _KINDS.items():
            if m := re.fullmatch(rf"(?:{pattern})\s*{_ACT_NUMBER}", text.strip(), re.IGNORECASE):
                return self._generic(kind, m[1], int(m[2]))
            if m := re.fullmatch(rf"(?:{pattern})\s*{_ACT_DATED}", text.strip(), re.IGNORECASE):
                return self._generic(kind, m[2], int(m[1]))
        return None

    def _generic(self, kind: str, number: str, year: int) -> str | None:
        row = self._db().execute("SELECT key FROM acts WHERE kind=? AND number=? AND year=? ORDER BY main DESC LIMIT 1",
                                 (kind, number, year)).fetchone()
        return row[0] if row else f"{kind} {number}/{year}"

    def citations(self, text: str) -> list[Citation]:
        """Every "art. N <act>" in the text, with lists ("artt. 633 e 642 c.p.c.") expanded."""
        generic = "|".join(f"(?:{p})\\s*(?:{_ACT_NUMBER}|{_ACT_DATED})" for p in _KINDS.values())
        pattern = re.compile(_ARTICLES + rf"({self._act_pattern}|{generic})", re.IGNORECASE)
        found: list[Citation] = []
        cited_at: set[int] = set()
        for m in pattern.finditer(text):
            act = self._act_key(m[2])
            if not act:
                continue
            cited_at.add(m.start())
            for num in re.findall(_NUM, m[1]):
                found.append(Citation(act, num_key(num), m[0].strip()))
        # "D.Lgs. 231/2002, art. 5": the act before the article - unless that article names its own act,
        # as in "art. 5 D.Lgs. 231/2002, art. 1284 c.c.".
        after = re.compile(rf"(?P<act>{generic})\s*,?\s*(?P<art>art\.)\s*(?P<num>{_NUM})", re.IGNORECASE)
        for m in after.finditer(text):
            if m.start("art") in cited_at:
                continue
            if act := self._act_key(m["act"]):
                found.append(Citation(act, num_key(m["num"]), m[0].strip()))
        return list(dict.fromkeys(found))

    def norms_in(self, text: str) -> dict[str, str]:
        """Every norm the text names, by key, and how to show it: "art. 1385 c.c." and the acts named on their
        own ("interessi ex D.Lgs. 231/2002"). The same key whatever the spelling, so two texts compare."""
        # An article as its key: "artt. 1218 e 1219 c.c." is two norms, each shown alone.
        articles = [f"art. {c.num} {c.act}" for c in self.citations(text)]
        found = {key: key for key in articles}
        for kind, pattern in _KINDS.items():
            # Not inside another kind: the "L. 18/2020" of "D.L. 18/2020" is no law.
            for m in re.finditer(rf"(?<![\w.])(?:{pattern})\s*(?:{_ACT_NUMBER}|{_ACT_DATED})", text, re.IGNORECASE):
                number, year = (m[1], m[2]) if m[1] else (m[4], m[3])
                if act := self._generic(kind, number, int(year)):
                    found.setdefault(act, m[0].strip())
        return found

    def rulings_cited(self, text: str) -> list[tuple[int, int, str]]:
        return [(int(m[1]), int(m[2]), m[0]) for m in CONSTITUTIONAL.finditer(text)]

    # -- lookup ------------------------------------------------------------------------------

    def article(self, act: str, num: str, as_of: str | None = None) -> Article | None:
        if as_of is not None:
            from .temporal import resolve
            result = resolve(self, act, num, as_of)
            if result["evidence"] is None:
                return None
            e = result["evidence"]
            return Article(act, e["title"], num_key(num), e["label"], e["rubrica"], e["text"], as_of,
                           e["urn"], as_of, result["status"])
        row = self._db().execute(
            "SELECT a.key, a.title, r.num, r.label, r.rubrica, r.text, a.vigenza, a.urn FROM articles r "
            "JOIN acts a ON a.id = r.act_id WHERE r.act_id = (SELECT id FROM acts WHERE key = ? LIMIT 1) "
            "AND r.num = ? LIMIT 1", (act, num_key(num))).fetchone()
        return Article(*row) if row else None

    def unknown(self, act: str, num: str) -> bool:
        """Whether the source did not give this article when the library was built: its absence proves nothing."""
        try:
            return self._db().execute("SELECT 1 FROM gaps WHERE act_key = ? AND num = ?",
                                      (act, num_key(num))).fetchone() is not None
        except sqlite3.OperationalError:  # a library built before gaps were recorded
            return False

    def has_act(self, act: str) -> bool:
        return self._db().execute("SELECT 1 FROM acts WHERE key = ? LIMIT 1", (act,)).fetchone() is not None

    def ruling(self, number: int, year: int) -> Ruling | None:
        row = self._db().execute("SELECT ecli, kind, number, year, filed, dispositivo, substr(text, 1, 600) "
                                 "FROM rulings WHERE number = ? AND year = ?", (number, year)).fetchone()
        return Ruling(*row) if row else None

    # -- search ------------------------------------------------------------------------------

    def search_articles(self, query: str, limit: int = 5, acts: tuple[str, ...] = ()) -> list[Article]:
        return [article for article, _ in self.search_scored(query, limit, acts, prioritized=True)]

    def search_scored(self, query: str, limit: int = 5,
                      acts: tuple[str, ...] = (), *, prioritized: bool = False) -> list[tuple[Article, float]]:
        match = legal_query(query)
        if not match:
            return []
        where = f" AND a.key IN ({','.join('?' * len(acts))})" if acts else ""
        # Repealed codes stay citable by number, but a search must never offer them as the law.
        repealed = f" AND a.key NOT IN ({','.join('?' * len(REPEALED))})"
        # Preserve the former priority bonus only for the explicit legacy baseline.
        # The shared provider gives every matter the same lexical ranking policy.
        core = ",".join("?" * len(CORE))
        priority = (f" + CASE WHEN a.main = 1 THEN 0 ELSE 2 END + CASE WHEN a.key IN ({core}) "
                    f"THEN -{CORE_BONUS} ELSE 0 END") if prioritized else ''
        rows = self._db().execute(
            "SELECT a.key, a.title, r.num, r.label, r.rubrica, r.text, a.vigenza, a.urn, "
            "bm25(articles_fts, 4.0, 1.0) FROM articles_fts f "
            "JOIN articles r ON r.id = f.rowid JOIN acts a ON a.id = r.act_id "
            f"WHERE articles_fts MATCH ?{where}{repealed} ORDER BY bm25(articles_fts, 4.0, 1.0){priority}, r.id "
            "LIMIT ?", (match, *acts, *REPEALED, *(CORE if prioritized else ()), limit)).fetchall()
        return [(Article(*row[:8]), float(row[8])) for row in rows]

    def retrieve_articles(self, query: str, limit: int = 5) -> list[Article]:
        from .retrieval import LegalProvider
        result = LegalProvider(self).retrieve(query, limit=limit)
        return [a for item in result.items if (a := self.article(item.locator['act'], item.locator['num']))]

    def search_rulings(self, query: str, limit: int = 3) -> list[Ruling]:
        match = legal_query(query)
        if not match:
            return []
        rows = self._db().execute(
            "SELECT r.ecli, r.kind, r.number, r.year, r.filed, r.dispositivo, "
            "snippet(rulings_fts, 2, '', '', ' … ', 60) FROM rulings_fts f JOIN rulings r ON r.id = f.rowid "
            "WHERE rulings_fts MATCH ? ORDER BY bm25(rulings_fts, 3.0, 2.0, 1.0) LIMIT ?", (match, limit)).fetchall()
        return [Ruling(*row) for row in rows]

    def ruling_years(self) -> tuple[int, int]:
        """The years the Corte costituzionale archive covers: outside them a number cannot be checked."""
        years = getattr(self._local, "years", None)
        if years is None:
            row = self._db().execute("SELECT min(year), max(year) FROM rulings").fetchone()
            years = self._local.years = (row[0] or 0, row[1] or 0)
        return years

    def stats(self) -> dict[str, str]:
        return dict(self._db().execute("SELECT key, value FROM meta").fetchall())

    def release_id(self) -> str | None:
        row = self._db().execute("SELECT value FROM meta WHERE key='release_id'").fetchone()
        return row[0] if row else None


# Words every request about law has: searched, they match every article.
_LEGAL_WORDS = frozenset("norma norme articolo articoli legge codice prevede previsto".split())


def legal_query(text: str) -> str:
    """The FTS query for the norms and the rulings."""
    return fts_query(text, ITALIAN_STOPWORDS | REQUEST_WORDS | _LEGAL_WORDS, VERB_NOUNS)
