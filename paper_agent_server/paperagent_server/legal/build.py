"""Build the legal library: official open data -> one read-only SQLite file with FTS5.

    python -m paperagent_server.legal.build --raw /opt/paperagent/legal/raw \
        --out /opt/paperagent/legal/legal.sqlite [--download]

Every raw archive is kept next to the database with its SHA-256 in the manifest, so each answer
can be traced to the exact official file it came from. Articles are indexed one by one (the unit
a lawyer cites), rulings of the Corte costituzionale one by one.
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from .catalog import CODES, EXTRAS, FOLDER_KIND, NUMBER_PATTERN, SUFFIXES, Extra, num_key
from .jobs import digest, sync_dir
from .registry import CODICI_URL, CORTE_URL, NORMATTIVA_API, RAW_FILES, admitted, record
from .temporal import install as install_versions

AKN = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"
USER_AGENT = "PaperAgent-legal-library/1 (+studio legale; open data)"
GAPS_KEY = "_gaps"  # in extras.json: {act key: [articles the source did not give]}
FETCHED_KEY = "_fetched"  # acquisition day, NOT evidence of legal validity
SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
-- Articles the source did not give (a network error past the retries): unknown, never "does not exist".
CREATE TABLE gaps(act_key TEXT NOT NULL, num TEXT NOT NULL, PRIMARY KEY(act_key, num));
CREATE TABLE acts(id INTEGER PRIMARY KEY, key TEXT NOT NULL, title TEXT, urn TEXT, kind TEXT, number TEXT,
                  year INTEGER, part TEXT, vigenza TEXT, source TEXT, main INTEGER DEFAULT 0);
CREATE TABLE articles(id INTEGER PRIMARY KEY, act_id INTEGER NOT NULL, num TEXT NOT NULL, label TEXT,
                      rubrica TEXT, text TEXT NOT NULL);
CREATE INDEX articles_num ON articles(act_id, num);
CREATE VIRTUAL TABLE articles_fts USING fts5(rubrica, text, content='articles', content_rowid='id',
                                             tokenize='unicode61 remove_diacritics 2');
CREATE TABLE rulings(id INTEGER PRIMARY KEY, ecli TEXT UNIQUE, kind TEXT, number INTEGER, year INTEGER,
                     decided TEXT, filed TEXT, judge TEXT, epigrafe TEXT, dispositivo TEXT, text TEXT);
CREATE INDEX rulings_num ON rulings(number, year);
CREATE VIRTUAL TABLE rulings_fts USING fts5(epigrafe, dispositivo, text, content='rulings', content_rowid='id',
                                            tokenize='unicode61 remove_diacritics 2');
"""


def clean(text: str) -> str:
    text = html.unescape(text).replace("\r", "")
    text = re.sub(r"\(\(|\)\)", "", text)  # Normattiva's amendment markers
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _split_heading(text: str) -> tuple[str, str, str]:
    """"Art. 1219. (Costituzione in mora). Il debitore..." -> ("Art. 1219", "Costituzione in mora", body)."""
    # Article 1 comes with the enacting preamble ("IL PRESIDENTE DELLA REPUBBLICA ... Promulga ...").
    # Case-sensitive: the preamble cites "articolo 14 della legge ..." at the start of a line too.
    start = re.search(r"^[ \t]*Art(?:icolo)?\.?[ \t]*\d", text, re.MULTILINE)
    text = text[start.start():] if start else text
    # The suffix sits on the heading line itself: "Art. 4\n Termini" is article 4, not 4-ter.
    m = re.match(r"\s*(Art(?:icolo)?\.?\s*" + NUMBER_PATTERN + r")[ \t]*\.?\s*"
                 r"(?:\(\s*(.{1,300}?)\s*\)\s*\.?)?\s*(.*)", text, re.IGNORECASE | re.DOTALL)
    if not m:
        return "", "", text
    return m[1].strip(), (m[2] or "").strip().rstrip("."), m[3].strip()


def _fetch(url: str, *, data: bytes | None = None, timeout: int = 120) -> bytes:
    headers = {"User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def download(raw: Path) -> None:
    raw.mkdir(parents=True, exist_ok=True)
    for name, url in (("codici.akn.zip", CODICI_URL), ("corte.json.zip", CORTE_URL)):
        print(f"download {name}", file=sys.stderr)
        (raw / name).write_bytes(_fetch(url, timeout=900))  # the signed redirect is never stored
    extras: dict[str, Any] = {}
    gaps: dict[str, list[str]] = {}
    for extra in EXTRAS:
        missed: list[str] = []
        extras[extra.key] = list(_fetch_extra(extra, missed))
        if missed:
            gaps[extra.key] = missed
        print(f"  {extra.key}: {len(extras[extra.key])} articoli"
              + (f", NON SCARICATI {', '.join(missed)} (rilancia il download)" if missed else ""), file=sys.stderr)
    extras[GAPS_KEY] = gaps
    extras[FETCHED_KEY] = datetime.now(UTC).date().isoformat()
    (raw / "extras.json").write_text(json.dumps(extras, ensure_ascii=False), encoding="utf-8")


class Unreachable(Exception):
    """The source did not answer, past the retries: whether the article exists is not known."""


def _fetch_article(urn: str) -> dict[str, Any] | None:
    """The article, or None when the source says there is none. Raises [Unreachable] when it could not say."""
    body = json.dumps({"urn": urn}).encode()
    for attempt in range(3):
        try:
            payload = json.loads(_fetch(f"{NORMATTIVA_API}/atto/dettaglio-atto-urn", data=body, timeout=60))
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None  # only an explicit not-found answer rules out this article
            time.sleep(2 * (attempt + 1))
        except Exception:  # noqa: BLE001 - a flaky call is retried, then recorded as a gap
            time.sleep(2 * (attempt + 1))
    else:
        raise Unreachable(urn)
    atto = ((payload or {}).get("data") or {}).get("atto") or {}
    text = clean(re.sub(r"<[^>]+>", "\n", atto.get("articoloHtml") or ""))
    return {"text": text, "start": atto.get("articoloDataInizioVigenza")} if text else None


def _fetch_extra(extra: Extra, gaps: list[str]) -> Iterator[dict[str, Any]]:
    """Articles 1..last with their -bis, -ter... variants; the API answers any id, so the returned
    heading must carry the number asked for. One the source would not give goes in `gaps`."""
    for n in range(1, extra.last + 1):
        for suffix in ("",) + SUFFIXES:
            try:
                got = _fetch_article(f"{extra.urn}~art{n}{suffix}")
            except Unreachable:
                gaps.append(f"{n}{suffix}")
                break
            time.sleep(0.15)
            label, rubrica, body = _split_heading(got["text"]) if got else ("", "", "")
            if not got or num_key(label) != f"{n}{suffix}":
                break  # no -bis means no -ter either
            yield {"num": f"{n}{suffix}", "label": label, "rubrica": rubrica, "text": body, "start": got["start"]}


def _decode(raw: bytes) -> bytes:
    return raw if raw.lstrip().startswith(b"<") else base64.b64decode(b"".join(raw.split()), validate=True)


def _text(element: ElementTree.Element | None) -> str:
    return clean(" ".join(element.itertext())) if element is not None else ""


def _articles_by_part(root: ElementTree.Element) -> dict[str, list[dict[str, str]]]:
    """The articles of an Akoma Ntoso act by part: the body's own under "", each annex's under its name."""
    parts: dict[str, list[dict[str, str]]] = {}
    act = root.find(AKN + "act")
    body_element = act.find(AKN + "body") if act is not None else None
    for article in body_element.iter(AKN + "article") if body_element is not None else ():
        label = _text(article.find(AKN + "num"))
        rubrica = _text(article.find(AKN + "heading"))
        body = clean(" ".join(t for child in article if child.tag not in (AKN + "num", AKN + "heading")
                              for t in child.itertext()))
        # Some official AKN exports place an entire amended article inside <heading>.
        # Preserve that text; split only when an actual numbered paragraph is present.
        paragraph = re.search(r"(?:^|\n)\s*1\.\s", rubrica)
        if paragraph is not None:
            body = clean(rubrica[paragraph.start():] + "\n" + body)
            rubrica = rubrica[:paragraph.start()].strip().strip("(). ")
        parts.setdefault("", []).append({"num": num_key(label), "label": label, "rubrica": rubrica,
                                         "text": body})
    for doc in root.iter(AKN + "doc"):
        doc_name = doc.get("name") or ""
        if "-art." not in doc_name:
            continue
        prefix, _, art = doc_name.rpartition("-art.")
        label, rubrica, body = _split_heading(_text(doc.find(AKN + "mainBody")))
        parts.setdefault(prefix.strip(), []).append(
            {"num": num_key(art), "label": label or f"Art. {art.strip()}", "rubrica": rubrica, "text": body})
    return parts


def _codici(archive: Path) -> Iterator[tuple[dict[str, Any], list[dict[str, str]]]]:
    by_folder = {code.folder: [c for c in CODES if c.folder == code.folder] for code in CODES}
    with zipfile.ZipFile(archive) as z:
        for name in sorted(n for n in z.namelist() if n.endswith(".xml")):
            folder = name.split("/")[0]
            vigenza = name.split("VIGENZA_")[1][:10] if "VIGENZA_" in name else ""
            root = ElementTree.fromstring(_decode(z.read(name)))
            urn = next((a.get("value") for a in root.iter(AKN + "FRBRalias") if a.get("name") == "urn:nir"), "")
            title = _text(next(root.iter(AKN + "docTitle"), None))
            m = re.match(r"(.+)_(\d{4})(\d{2})(\d{2})_(\w+)$", folder)
            kind = FOLDER_KIND.get(m[1], m[1]) if m else ""
            number, year = (m[5], int(m[2])) if m else ("", 0)
            generic = f"{kind} {number}/{year}"
            parts = _articles_by_part(root)
            codes = by_folder.get(folder, [])
            biggest = max(parts, key=lambda p: len(parts[p]), default="")
            for part, articles in parts.items():
                # A code is either a named annex of its decree, or the decree's own biggest body.
                code = next((c for c in codes if c.part and c.part == part), None)
                if code is None and part == biggest:
                    code = next((c for c in codes if not c.part), None)
                key = code.key if code else (generic if not part else f"{generic} - {part}")
                yield ({"key": key, "title": code.title if code else (title if not part else f"{title} - {part}"),
                        "urn": urn, "kind": kind, "number": number, "year": year, "part": part,
                        "vigenza": vigenza, "source": "normattiva-codici",
                        "main": int(part == biggest)}, articles)


def _api_rubrica(article: dict[str, str]) -> dict[str, str]:
    """The API puts the rubrica on the first line of the text ("Importi\\n1. Il contributo...");
    D.P.R. 115/2002 also marks each article (L) or (R), which is not a rubrica."""
    if article.get("rubrica") and article["rubrica"] not in ("L", "R"):
        return {**article, "rubrica": re.sub(r"(?:\s*\(\d+\))+$", "", article["rubrica"].strip())}
    first, _, rest = article.get("text", "").partition("\n")
    first = re.sub(r"(?:\s*\(\d+\))+$", "", first.strip())  # footnote markers: "... da avvocati (7) (8)"
    if rest.strip() and 0 < len(first) <= 200 and not first.endswith((".", ";", ":", ",")):
        return {**article, "rubrica": first, "text": rest.strip()}
    return {**article, "rubrica": ""}


def _extras(path: Path) -> Iterator[tuple[dict[str, Any], list[dict[str, str]]]]:
    if not path.exists():
        return
    fetched = json.loads(path.read_text(encoding="utf-8"))
    # The legacy article endpoint did not pin a point-in-time version of the whole act.
    built = ""
    for extra in EXTRAS:
        articles = [_api_rubrica(a) for a in fetched.get(extra.key) or []]
        if articles:
            yield ({"key": extra.key, "title": extra.title, "urn": extra.urn, "kind": extra.kind,
                    "number": extra.number, "year": extra.year, "part": "", "vigenza": built,
                    "source": "normattiva-api", "main": 1}, articles)


def _rulings(archive: Path) -> Iterator[dict[str, Any]]:
    with zipfile.ZipFile(archive) as outer:
        for name in sorted(outer.namelist()):
            if not name.endswith(".zip"):
                continue
            with zipfile.ZipFile(io.BytesIO(outer.read(name))) as inner:
                for member in inner.namelist():
                    raw = inner.read(member)
                    try:
                        document = json.loads(raw.decode("utf-8-sig"))
                    except UnicodeDecodeError:
                        document = json.loads(raw.decode("cp1252"))
                    for record in document.get("elenco_pronunce") or []:
                        if isinstance(record, dict) and len(record) == 1 and isinstance(next(iter(record.values())), dict):
                            record = next(iter(record.values()))
                        if not isinstance(record, dict) or not record.get("ecli"):
                            continue
                        text = clean(record.get("testo") or "")
                        if not text:
                            continue
                        yield {"ecli": record["ecli"], "kind": "sentenza" if record.get("tipologia_pronuncia") == "S"
                               else "ordinanza", "number": int(record.get("numero_pronuncia") or 0),
                               "year": int(record.get("anno_pronuncia") or 0),
                               "decided": record.get("data_decisione"), "filed": record.get("data_deposito"),
                               "judge": record.get("relatore_pronuncia"),
                               "epigrafe": clean(record.get("epigrafe") or ""),
                               "dispositivo": clean(record.get("dispositivo") or ""), "text": text}


def _build(raw: Path, out: Path) -> dict[str, int]:
    tmp = out.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    from contextlib import closing

    with closing(sqlite3.connect(tmp)) as db:
        db.executescript(SCHEMA)
        counts = {"acts": 0, "articles": 0, "rulings": 0}
        if (raw / "extras.json").exists():
            for key, nums in json.loads((raw / "extras.json").read_text(encoding="utf-8")).get(GAPS_KEY, {}).items():
                db.executemany("INSERT OR IGNORE INTO gaps VALUES(?,?)", [(key, num_key(n)) for n in nums])
                counts["gaps"] = counts.get("gaps", 0) + len(nums)
        extension = json.loads((raw / "extensions.json").read_text()) if (raw / "extensions.json").exists() else []
        replacement = {a["key"] for a, _ in extension}
        original = [pair for pair in [*_codici(raw / "codici.akn.zip"), *_extras(raw / "extras.json")]
                    if pair[0]["key"] not in replacement]
        for act, articles in [*original, *extension]:
            admitted(act["source"])
            cursor = db.execute("INSERT INTO acts(key,title,urn,kind,number,year,part,vigenza,source,main) "
                                "VALUES(:key,:title,:urn,:kind,:number,:year,:part,:vigenza,:source,:main)", act)
            seen = set()
            for article in articles:
                if not article["text"] or article["num"] in seen:
                    continue
                seen.add(article["num"])
                db.execute("INSERT INTO articles(act_id,num,label,rubrica,text) VALUES(?,?,?,?,?)",
                           (cursor.lastrowid, article["num"], article["label"], article["rubrica"], article["text"]))
                counts["articles"] += 1
            counts["acts"] += 1
        for ruling in _rulings(raw / "corte.json.zip"):
            db.execute("INSERT OR REPLACE INTO rulings(ecli,kind,number,year,decided,filed,judge,epigrafe,dispositivo,text) "
                       "VALUES(:ecli,:kind,:number,:year,:decided,:filed,:judge,:epigrafe,:dispositivo,:text)", ruling)
            counts["rulings"] += 1
        history = raw / "temporal.json"
        install_versions(db, json.loads(history.read_text(encoding="utf-8")) if history.exists() else [])
        db.execute("INSERT INTO articles_fts(articles_fts) VALUES('rebuild')")
        db.execute("INSERT INTO rulings_fts(rulings_fts) VALUES('rebuild')")
        sources = raw / "sources.json"
        source_records = json.loads(sources.read_text()) if sources.exists() else None
        names = [*RAW_FILES]
        if source_records:
            names = [*source_records["resources"], "sources.json"]
        manifest = {name: digest(raw / name) for name in names}
        metadata = {"built_at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "manifest": json.dumps(manifest), "counts": json.dumps(counts),
                    "source_registry": json.dumps(record()), "temporal_schema": "1",
                    "temporal_observations": str(db.execute("SELECT count(*) FROM legal_versions").fetchone()[0])}
        if source_records:
            metadata.update(source_records=json.dumps(source_records), release_id=source_records["release_id"])
        for key, value in metadata.items():
            db.execute("INSERT INTO meta VALUES(?,?)", (key, value))
        db.commit()
        db.execute("VACUUM")
    tmp.replace(out)
    return counts


def build(raw: Path, out: Path) -> dict[str, int]:
    """Only a fully verified candidate can replace an existing index."""
    from .verify import verify

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="legal-build-", dir=out.parent) as staging:
        candidate = Path(staging) / "legal.sqlite"
        counts = _build(raw, candidate)
        verify(candidate, raw)
        with candidate.open("r+b") as stream:
            os.fsync(stream.fileno())
        candidate.replace(out)
        sync_dir(out.parent)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download:
        download(args.raw)
    print(json.dumps(build(args.raw, args.out)))


if __name__ == "__main__":
    main()
