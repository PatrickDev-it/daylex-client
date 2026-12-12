"""When the model sees the verified sources, and how its citations are checked against them.

Three routes, all deterministic, so no model call is spent deciding:
- exact: every "art. N <atto>" and "Corte cost. n. X/Y" in the request and the open document is
  looked up and put in the message with its official text (the model checks, never recalls);
- anchors: the norms a drafting playbook rests on (a diffida rests on art. 1219 c.c.);
- search: a legal question, or a parere, also gets the best lexical matches of the request.
On top of that the model can call `cerca_fonti` itself (see `search`).

The audit then runs on every write: an article or Corte costituzionale ruling the snapshot
cannot verify sends the call back; Cassazione and merits
case law, which the library can never verify, becomes "[giurisprudenza da verificare]" unless
the user or the document already cited it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from itertools import zip_longest
from typing import Any

from ..kit.italian import not_italian
from ..kit.rules import refusal
from . import temporal, terms, topics
from .citations import UNVERIFIABLE, UNVERIFIED
from .library import Article, Library, Ruling
from .retrieval import LegalProvider, retrieve_articles

SOURCES_BUDGET = 5000
_MIN_ARTICLE_CHARS = 300
_MAX_ENTRIES = 12
_LEAD_ENTRIES = 3
_HEADER_CHARS = 110
SEARCH_BUDGET = 4000
_ARTICLE_CHARS = 700
_RULING_CHARS = 500
_CITED_CHARS = 300
_LOOKUP_ARTICLE_CHARS = 1800
_LOOKUP_RULING_CHARS = 1200

_NEEDS_LAW = re.compile(
    r"\b(?:parere|"
    r"norm[ae]|articol[io]|legge|codice|disciplin|termin[ei]\s+(?:per|di)|prescri|decadenz|risarc|responsabilit|"
    r"inadempi|nullit|annull|competen|impugn|opposizion|opporr|ricorr|recess|risoluzion|licenzi|sfratt|"
    r"locazion|interessi\s+(?:legali|moratori)|compens[io]\s+(?:professional|forens)|"
    r"memo|dismiss|jobs\s+act|ruling|statute|law\b|legal\s+(?:basis|grounds)|payment\s+(?:demand|order)|injunction)",
    re.IGNORECASE,
)
_CONSTITUTIONAL = re.compile(r"costituzional|incostituzional|Corte\s+cost|legittimit[aà]\s+costituzionale|"
                             r"constitutional\s+court",
                             re.IGNORECASE)
_DOCUMENT_LOOKUP = re.compile(r"\b(?:(?:cosa|che\s+cosa)\s+(?:dice|riporta|contiene)|riassumi|estrai|trova|"
                              r"(?:documento|istanza|allegato)\s+(?:cosa\s+)?(?:mi\s+)?(?:chiede|richiede)|"
                              r"(?:spiega\w*|contenuto|sintesi|riepilogo|riassunto).{0,60}(?:documento|istanza|allegato))\b",
                              re.IGNORECASE)
_LEGAL_LABEL = re.compile(r"\b(?:norm\w*|articol\w*|legge|codice|giurisprudenza|sentenza|diritto)\b",
                          re.IGNORECASE)
_ABBREVIATED_ARTICLE = re.compile(r'\bartt?\.\s*\d+', re.IGNORECASE)


_LAYOUT = re.compile(r"\b(?:sottolineatur\w*|grassetto|corsivo|impagina\w*|colora\w*|allinea\w*)\b", re.IGNORECASE)
_MARK_EXCERPT = re.compile(r"\b(?:sottolinea\w*|evidenzia\w*)\b.{0,100}\b(?:parentesi|appunt[io]|parol[ae]|"
                           r"fras[ei]|giallo|corsivo|grassetto|sottolinea\w*)\b", re.IGNORECASE)
# A clause of the open document, by its number ("l'art. 12 del contratto") or asked for by its subject ("quale
# articolo del contratto disciplina la penale?").
_PRIVATE_ARTICLE = re.compile(r"\b(?:art(?:icolo|\.)\s*\d+(?:[- ](?:bis|ter))?|(?:quale|quali|che)\s+(?:articol[oi]|"
                              r"clausol[ae]))\s+(?:del(?:la)?\s+|dell['’]\s*|di quest[oa]\s+)"
                              r"(?:contratto|documento|accordo|bozza|modello|capitolato)\b", re.IGNORECASE)
_LAW_TASK = re.compile(r"\b(?:giurisprudenz\w*|normativ\w*|norm[ae]|verifica\w*\s+(?:la\s+)?validit[aà]|"
                       r"conformit[aà]|compatibilit[aà]|validit[aà]|valid[oa]|nullit[aà]|efficac\w*|legge|codice|legittim\w*|ricerc\w*|parere|applicabil\w*|responsabilit[aà])\b|"
                       r"\bc\.\s*(?:p\.\s*c\.|c\.|p\.)", re.IGNORECASE)


def document_only(prompt: str) -> bool:
    """Recognise a local formatting or contract-clause task; a combined legal question keeps retrieval."""
    return bool((_LAYOUT.search(prompt) or _MARK_EXCERPT.search(prompt) or _PRIVATE_ARTICLE.search(prompt)) and not _LAW_TASK.search(prompt))


def legal_intent(prompt: str, law: bool = False) -> bool:
    """A document reading request does not trigger topical law search merely because it ends in '?' . `law`: the
    law is wanted whatever the words say (a parere, a task whose recipe or planner asks for it)."""
    if document_only(prompt):
        return False
    if law or _ABBREVIATED_ARTICLE.search(prompt):
        return True
    if _DOCUMENT_LOOKUP.search(prompt) and not _LEGAL_LABEL.search(prompt):
        return False
    return bool(_NEEDS_LAW.search(prompt) or ("?" in prompt and topics.matched(prompt)))


def topic_anchors(prompt: str) -> list[tuple[str, str]]:
    """The norms of the everyday topics the request is about ("opposizione a decreto ingiuntivo" -> art. 645 c.p.c.)."""
    return [a for found in topics.matched(prompt) for a in found]


def clip(text: str, limit: int, sep: str = " ") -> str:
    """`text` cut at the last `sep` (a word, by default) within `limit` characters, with an ellipsis when cut."""
    return text if len(text) <= limit else text[:limit].rsplit(sep, 1)[0] + " …"


def _within(budget: int, texts: Iterable[str]) -> list[str]:
    """The leading texts that fit `budget` together: the first that would not fit ends the list."""
    out: list[str] = []
    used = 0
    for text in texts:
        if used + len(text) > budget:
            break
        out.append(text)
        used += len(text)
    return out


def article_head(article: Article, dated: bool = False) -> str:
    """The "[citation - rubrica]" line an article's text is read under, with its vigenza date when `dated`."""
    rubrica = f" - {article.rubrica}" if article.rubrica else ""
    vigenza = f" | versione indicizzata al {_date(article.vigenza)}" if dated and article.vigenza else ""
    if article.as_of:
        vigenza = f" | versione al {article.as_of}; stato {article.temporal_status}; applicabilità da verificare"
    return f"[{article.citation}{rubrica}{vigenza}]"


def _article_text(article: Article, limit: int) -> str:
    return f"{article_head(article, dated=True)}\n{clip(article.text, limit)}"


def _ruling_text(ruling: Ruling, limit: int) -> str:
    head = f"[{ruling.citation}{f', depositata il {_date(ruling.filed)}' if ruling.filed else ''}]"
    return f"{head}\n{clip(ruling.dispositivo or ruling.excerpt, limit)}"


def _date(value: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", value or "")
    return f"{m[3]}/{m[2]}/{m[1]}" if m else value


def sources_for(library: Library | None, prompt: str, document_text: str, anchors: list[tuple[str, str]],
                parere: bool = False, notices: str = "", attachments: str = "", conversation: str = "",
                today: str = "", law: bool = False) -> str:
    """The FONTI VERIFICATE block of the user message, or "" when nothing applies.

    `attachments` is the text of the case file's passages: the subject its facts are about ("vizi della merce" in
    the contract) also brings its norms, when the question itself does not name it ("può rifiutare il
    pagamento?"). `conversation` is what the user wrote in the thread: the deadline computed on an earlier
    turn stays in front of the model on the later ones, which recounted it from memory. `law`: the law is wanted
    whatever the words say (legal_intent)."""
    if document_only(prompt) or library is None or not library.available:
        return ""
    try:
        as_of = temporal.requested_date(prompt) or temporal.requested_date(conversation)
    except ValueError as exc:
        return f"VIGENZA NON RISOLTA: {exc}. Non sostituire con norme attuali."
    if as_of:
        cited = [(c.act, c.num) for c in library.citations(document_text)]
        return historical_sources(library, prompt, as_of, [*anchors, *cited])["summary"]
    entries: list[Callable[[int], str]] = []
    seen: set[tuple[str, str]] = set()
    seen_rulings: set[tuple[int, int]] = set()

    def add(article: Article | None, chars: int = _ARTICLE_CHARS) -> None:
        if article is not None and (article.act, article.num) not in seen:
            seen.add((article.act, article.num))
            entries.append(lambda per, a=article, c=chars: _article_text(a, min(c, per)))

    def add_ruling(ruling: Ruling | None) -> None:
        if ruling is not None and (ruling.number, ruling.year) not in seen_rulings:
            seen_rulings.add((ruling.number, ruling.year))
            entries.append(lambda per, r=ruling: _ruling_text(r, min(_RULING_CHARS, per)))

    for citation in library.citations(prompt):
        add(library.article(citation.act, citation.num))
    for number, year, _ in library.rulings_cited(prompt):
        add_ruling(library.ruling(number, year))
    wants_law = legal_intent(prompt, parere or law)
    matched = topics.matched(prompt) if wants_law else []
    topical = [a for rank in zip_longest(*matched) for a in rank if a is not None]
    for act, num in topical:
        add(library.article(act, num))
    for act, num in anchors:
        add(library.article(act, num))
    if wants_law and attachments:
        for act, num in topic_anchors(attachments):
            add(library.article(act, num))
    if wants_law:
        if parere or _CONSTITUTIONAL.search(prompt):
            for ruling in library.search_rulings(prompt, 2):
                add_ruling(ruling)
        if not _VERIFY.search(prompt) and not not_italian(prompt):
            for article in retrieve_articles(library, UNVERIFIABLE.sub(" ", prompt), 2 if topical else 4):
                add(article)
    if wants_law or _VERIFY.search(prompt):
        for citation in library.citations(document_text):
            add(library.article(citation.act, citation.num), _CITED_CHARS)
        for number, year, _ in library.rulings_cited(document_text):
            add_ruling(library.ruling(number, year))

    check = verification(library, document_text) if _VERIFY.search(prompt) else ""
    parts: list[str] = [p for p in (calculations(prompt, notices, attachments, conversation, today), check) if p]
    lead = min(len(entries), _LEAD_ENTRIES)
    rest = max(1, min(len(entries), _MAX_ENTRIES) - lead)
    per = max(_MIN_ARTICLE_CHARS, min(_ARTICLE_CHARS, (SOURCES_BUDGET - lead * (_ARTICLE_CHARS + _HEADER_CHARS))
                                      // rest - _HEADER_CHARS))
    parts += _within(SOURCES_BUDGET, (make(_ARTICLE_CHARS if i < lead else per) for i, make in enumerate(entries)))
    return "\n\n".join(parts)


def calculations(prompt: str, notices: str = "", attachments: str = "", conversation: str = "", today: str = "") -> str:
    """What the server counts for the request, exactly: the deadline of an opposition, the days between the case's
    dates. Counts, not law: a task that reads no law has them too, and without them the 9B counted 60 days from
    12/01/2026 to 11/03/2026 and called a notification of 25/03/2026 timely (task_bench verifica_notifica, rfc/115).
    The days between the dates only for a request about a term; what the papers themselves count from a date, always:
    asked for an opinion on a contract of «36 mesi dal 01/01/2025», the 9B ended it on 31/12/2026 (parere_recesso)."""
    days = terms.date_intervals(attachments, prompt, between=_ASKS_TERM.search(prompt) is not None)
    computed = (terms.computed(prompt, notices, today)
                or (terms.computed(conversation, notices) if conversation else ""))
    return "\n\n".join(p for p in (computed, days) if p)


_ASKS_TERM = re.compile(r"tempestiv|tardiv|in\s+tempo|in\s+ritardo|decad|prescri|scadut|\btermin[ei]\b|"
                        r"entro\s+(?:quanto|quando|il\s+termine)|\bgiorni\b|rifiutare\s+il\s+pagamento|"
                        r"denunci\w*\s+(?:\w+\s+){0,3}vizi", re.IGNORECASE)
_VERIFY = re.compile(r"\b(?:verific|controll|ricontroll|correggi|rivedi)\w*\b.{0,80}?"
                     r"\b(?:citazion|norm|riferiment|articol|fonti)", re.IGNORECASE | re.DOTALL)
_VERIFY_BUDGET = 1600


def verification(library: Library, text: str) -> str:
    """What the library says about every citation of the document, for a "check the citations" request:
    whether it exists and its rubrica, so a real article cited for the wrong subject shows up too."""
    lines: list[str] = []
    for citation in library.citations(text):
        if not library.has_act(citation.act):
            lines.append(f"- {citation.text}: atto non presente nelle fonti, da controllare a mano")
        elif (article := library.article(citation.act, citation.num)) is None:
            lines.append(f"- {citation.text}: {_missing_article(library, citation.act, citation.num)}")
        else:
            lines.append(f"- {citation.text}: «{article.rubrica or 'senza rubrica'}»")
    for number, year, written in library.rulings_cited(text):
        if library.ruling(number, year):
            lines.append(f"- {written}: esiste")
        else:
            lines.append(f"- {written}: non verificata nelle pronunce scaricate, da controllare a mano")
    if not lines:
        return ""
    body = "\n".join(dict.fromkeys(lines))
    if len(body) > _VERIFY_BUDGET:
        body = body[:_VERIFY_BUDGET].rsplit("\n", 1)[0] + "\n- …"
    return ("VERIFICA DELLE CITAZIONI DEL DOCUMENTO (fatta sulle fonti ufficiali). Verifica a mano le citazioni "
            "non presenti; per le altre controlla che la rubrica tratti proprio ciò per cui sono citate, altrimenti "
            "sostituiscile con la norma giusta delle FONTI VERIFICATE:\n" + body)


def _missing_article(library: Library, act: str, num: str) -> str:
    """A snapshot proves presence, not the nonexistence of an article it lacks."""
    if library.unknown(act, num):
        return "testo non disponibile nelle fonti scaricate, da controllare a mano"
    return "articolo non verificato nelle fonti disponibili, da controllare a mano"


def historical_sources(library: Library, query: str, as_of: str,
                       anchors: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    targets = list(dict.fromkeys([*((c.act, c.num) for c in library.citations(query)), *(anchors or [])]))
    results = [temporal.resolve(library, act, num, as_of) for act, num in targets[:8]]
    retrieval = None
    if not results:
        retrieval = LegalProvider(library, as_of=as_of).retrieve(query, limit=4)
        results = [temporal.resolve(library, c.locator['act'], c.locator['num'], as_of) for c in retrieval.items]
    header = (f"FONTI TEMPORALI al {as_of}. Copertura storica parziale; nessun fallback al testo attuale. "
              + temporal.NOTE)
    texts = _within(SEARCH_BUDGET - len(header), (temporal.render(r, 1200) for r in results))
    if not texts:
        texts = ["Nessuna versione pertinente verificata alla data richiesta; acquisire la fonte ufficiale."]
    return {"ok": True, "as_of": as_of, "summary": header + "\n\n" + "\n\n".join(texts),
            "retrieval": retrieval.record() if retrieval else None,
            "resolutions": [{k: r[k] for k in ("act", "num", "status", "applicability")} for r in results]}


def search(library: Library | None, query: str, fonte: str = "tutte", data_vigenza: str = "") -> dict[str, Any]:
    """The `cerca_fonti` tool: an exact citation is looked up, anything else is searched."""
    if library is None or not library.available:
        return {"ok": False, "summary": "Le fonti verificate non sono disponibili su questo server: non citare "
                                        "norme o sentenze che non siano già nella richiesta o nel documento."}
    query = (query or "").strip()
    if not query:
        return {"ok": False, "summary": "query vuota: scrivi una citazione o le parole del tema."}
    try:
        as_of = temporal.requested_date(query, data_vigenza)
    except ValueError as exc:
        return {"ok": False, "summary": f"VIGENZA NON RISOLTA: {exc}. Non sostituire con norme attuali."}
    if as_of:
        return historical_sources(library, query, as_of)
    texts: list[str] = []
    missing: list[str] = []
    retrieval = None
    for citation in library.citations(query):
        if article := library.article(citation.act, citation.num):
            texts.append(_article_text(article, _LOOKUP_ARTICLE_CHARS))
        elif library.has_act(citation.act):
            missing.append(f"{citation.text}: {_missing_article(library, citation.act, citation.num)}")
        else:
            missing.append(f"{citation.text}: l'atto non è tra le fonti verificate")
    for number, year, written in library.rulings_cited(query):
        if ruling := library.ruling(number, year):
            texts.append(_ruling_text(ruling, _LOOKUP_RULING_CHARS))
        else:
            missing.append(f"{written}: pronuncia non trovata tra quelle della Corte costituzionale")
    words = UNVERIFIABLE.sub(" ", query).strip()
    if not texts and not missing and len(re.findall(r"[a-zà-ÿ]{4,}", words.lower())) >= 2:
        if fonte in ("norme", "tutte"):
            retrieval = LegalProvider(library).retrieve(words, limit=4)
            texts += [_article_text(a, _ARTICLE_CHARS) for c in retrieval.items
                      if (a := library.article(c.locator['act'], c.locator['num']))]
        if fonte in ("corte_costituzionale", "tutte"):
            texts += [_ruling_text(r, _RULING_CHARS) for r in library.search_rulings(words, 2 if fonte == "tutte" else 4)]
    if UNVERIFIABLE.search(query):
        missing.append(f"la giurisprudenza di Cassazione e di merito non è nelle fonti: scrivi {UNVERIFIED}")
    out = _within(SEARCH_BUDGET, texts)
    if not out:
        note = "; ".join(missing) or "nessuna fonte pertinente trovata"
        return {"ok": True, "summary": f"Nessun risultato ({note}). Non citare ciò che non è stato trovato.",
                "retrieval": retrieval.record() if retrieval else None}
    summary = f"{len(out)} fonti trovate (testo ufficiale, cita solo queste):\n\n" + "\n\n".join(out)
    if missing:
        summary += "\n\nNon trovato: " + "; ".join(missing) + "."
    return {"ok": True, "summary": summary, "retrieval": retrieval.record() if retrieval else None}


def _norm(text: str) -> str:
    return re.sub(r"[\s.,]+", "", text.lower())


_SOURCE_HEADER = re.compile(r"[ \t]*-[ \t]*[^|\n\]\[]{1,160}?\|[ \t]*(?:testo vigente|versione indicizzata) al[ \t]*(?:\d{2}/\d{2}/\d{4}|\[[^\]]*\])"
                            r"|[ \t]*\|[ \t]*(?:testo vigente|versione indicizzata) al[ \t]*(?:\d{2}/\d{2}/\d{4}|\[[^\]]*\])", re.IGNORECASE)


def strip_source_headers(text: str) -> str:
    return _SOURCE_HEADER.sub("", text)


def fix_case_law(known: str, text: str) -> tuple[str, list[str]]:
    """Unverifiable case law the user did not give becomes a visible placeholder."""
    known_numbers = _norm(known)
    replaced: list[str] = []

    def swap(m: re.Match[str]) -> str:
        numbers = re.findall(r"\d+", m[0])
        if numbers and all(n in known_numbers for n in numbers[-2:]):
            return m[0]
        replaced.append(m[0])
        return UNVERIFIED

    return UNVERIFIABLE.sub(swap, text), replaced


def audit(library: Library | None, known: str, text: str, *, reply: bool = False) -> str | None:
    """A citation in new text that the library proves wrong: the reason, else None."""
    if library is None or not library.available or not text:
        return None
    known_citations = {(c.act, c.num) for c in library.citations(known)} if known else set()
    wrong: list[str] = []
    for citation in library.citations(text):
        if (citation.act, citation.num) in known_citations or not library.has_act(citation.act):
            continue
        if library.article(citation.act, citation.num) is None:
            wrong.append(f"{citation.text} (citazione non verificata nelle fonti disponibili)")
    known_rulings = {(n, y) for n, y, _ in library.rulings_cited(known)} if known else set()
    for number, year, written in library.rulings_cited(text):
        if (number, year) not in known_rulings and library.ruling(number, year) is None:
            wrong.append(f"{written} (pronuncia non verificata nelle fonti disponibili)")
    if not wrong:
        return None
    next_step = "correggi la risposta" if reply else "rimanda la chiamata"
    return refusal(f"citazione non verificata - {'; '.join(dict.fromkeys(wrong))}. Cerca la norma giusta "
                   f"con cerca_fonti oppure togli il riferimento, poi {next_step}.")
