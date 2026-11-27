"""Immutable observations of legal text; textual validity is never case applicability."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import date

from ..kit.dates import DATE, parse_date
from ..kit.lexicon import legal_query
from .catalog import num_key
from .jobs import canonical
from .registry import admitted, article_url

SCHEMA = """
CREATE TABLE legal_versions(id TEXT PRIMARY KEY, act TEXT NOT NULL, num TEXT NOT NULL,
 valid_from TEXT NOT NULL, valid_to TEXT, checked_on TEXT NOT NULL, payload TEXT NOT NULL, text TEXT NOT NULL);
CREATE INDEX legal_versions_lookup ON legal_versions(act,num,valid_from,valid_to);
CREATE VIRTUAL TABLE legal_versions_fts USING fts5(text,content='legal_versions',content_rowid='rowid',
 tokenize='unicode61 remove_diacritics 2');
"""
NOTE = "Vigenza del testo distinta dall'applicabilità al caso: verificare deroghe e disciplina transitoria."
# The words that date a version of a norm, the server's own among them: router.article_head writes
# "versione indicizzata al 05/03/2026" and "versione al 2022-11-01" above the text it gives the model.
_VERSION_MARKER = re.compile(r'(?:vigente\s+(?:al|il)|vigenza\s+(?:al|del)|testo\s+(?:al|del)|'
                             r'normativa\s+(?:al|del)|versione\s+(?:indicizzata\s+)?al)\s*|'
                             r'vigenza\s+(?=\d{1,4}[/.-]\d)|'
                             r'alla\s+data\s+(?=[^?;\n]{0,180}\b(?:quale\s+testo|testo\s+vigente|'
                             r'quale\s+fonte\s+(?:normativa|legislativa|è\s+disponibile\s+per\s+art(?:icolo|\.)?)|'
                             r'normativa\s+vigente)\b[^?;\n]*\?)', re.IGNORECASE)


def iso(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("data richiesta in formato YYYY-MM-DD")
    return date.fromisoformat(value).isoformat()


def version_dates(text: str) -> list[tuple[int, int, str]]:
    """Exact spans of version metadata, distinct from dates of facts or operative legal provisions."""
    found = []
    for marker in _VERSION_MARKER.finditer(text):
        start = marker.end()
        raw = re.match(r'\d{4}-\d{2}-\d{2}\b', text[start:])
        if raw:
            found.append((start, start + raw.end(), iso(raw[0])))
        elif match := DATE.match(text, start):
            day = parse_date(match)
            if day is None:
                raise ValueError('data di vigenza inesistente')
            found.append((start, match.end(), day.isoformat()))
        elif text[start:start + 1].isdigit():
            raise ValueError('indicare la data completa di vigenza')
    return found


def requested_date(text: str, explicit: str = "") -> str | None:
    """Only explicit legal-time markers, never a notification or document date."""
    values = [value for _, _, value in version_dates(text)]
    if explicit:
        values.append(iso(explicit))
    if len(set(values)) > 1:
        raise ValueError("più date di vigenza: risolvere separatamente ciascuna versione")
    if not values and re.search(r"\b(?:testo\s+storico|normativa\s+storica)\b", text, re.IGNORECASE):
        raise ValueError("indicare la data completa di vigenza")
    return values[0] if values else None


def validate(record: dict) -> dict:
    """Validate one observation at both ingestion and release verification boundaries."""
    r = dict(record)
    if r.get("schema") != 1 or r.get("source") != "normattiva-api":
        raise ValueError("unsupported temporal observation")
    admitted(r["source"]).check_url(r["endpoint"])
    for field in ("act", "title", "num", "label", "urn", "text", "retrieved_at"):
        if not isinstance(r.get(field), str) or not r[field].strip():
            raise ValueError(f"missing temporal {field}")
    if not r["urn"].startswith("urn:nir:") or num_key(r["label"]) != r["num"]:
        raise ValueError("temporal article identity differs")
    for key in ("as_of", "valid_from", "checked_on"):
        iso(r[key])
    if r["valid_to"] is not None:
        iso(r["valid_to"])
    if not r["valid_from"] <= r["as_of"] <= min(r["valid_to"] or r["checked_on"], r["checked_on"]):
        raise ValueError("source interval does not cover requested date")
    if r["retrieved_at"][:10] != r["checked_on"]:
        raise ValueError("observation timestamp differs")
    if not re.fullmatch(r"[a-f0-9]{64}", r["source_sha256"]):
        raise ValueError("missing original digest")
    if r["text_sha256"] != hashlib.sha256(r["text"].encode()).hexdigest():
        raise ValueError("temporal text digest differs")
    return r


def install(db: sqlite3.Connection, records: list[dict]) -> None:
    db.executescript(SCHEMA)
    for item in records:
        r = validate(item)
        encoded = canonical(r)
        identity = hashlib.sha256(encoded).hexdigest()
        db.execute("INSERT OR IGNORE INTO legal_versions VALUES(?,?,?,?,?,?,?,?)",
                   (identity, r["act"], r["num"], r["valid_from"], r["valid_to"], r["checked_on"],
                    encoded.decode(), r["text"]))
    db.execute("INSERT INTO legal_versions_fts(legal_versions_fts) VALUES('rebuild')")


def verify_versions(db: sqlite3.Connection, resources: dict) -> int:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='legal_versions'").fetchone():
        return 0
    original_hashes = {r.get("sha256") for r in resources.values() if r.get("source") == "normattiva-api"
                       and r.get("role") != "derived"}
    count = 0
    for identity, act, num, start, end, checked, payload, text in db.execute("SELECT * FROM legal_versions"):
        r = validate(json.loads(payload))
        if (identity != hashlib.sha256(canonical(r)).hexdigest() or text != r["text"]
                or (act, num, start, end, checked) != (r["act"], r["num"], r["valid_from"],
                                                     r["valid_to"], r["checked_on"])):
            raise ValueError("temporal index differs from observation")
        if r["source_sha256"] not in original_hashes:
            raise ValueError("temporal original absent from manifest")
        count += 1
    db.execute("INSERT INTO legal_versions_fts(legal_versions_fts,rank) VALUES('integrity-check',1)")
    db.rollback()
    return count


def resolve(library, act: str, num: str, as_of: str | None = None) -> dict:
    """No latest-version fallback for an uncovered, conflicting or future date."""
    if as_of is not None:
        iso(as_of)
    result = {"schema": 1, "act": act, "num": num_key(num), "as_of": as_of,
              "status": "unknown", "applicability": "unknown", "note": NOTE, "evidence": None,
              "release_id": library.release_id()}
    if not as_of:
        article = library.article(act, num)
        if article:
            result.update(status="snapshot", evidence={"text": article.text, "label": article.label,
                          "title": article.title, "rubrica": article.rubrica, "urn": article.urn,
                          "snapshot_date": article.vigenza or None, "url": article.url,
                          "text_sha256": hashlib.sha256(article.text.encode()).hexdigest(),
                          "valid_from": None, "valid_to": None})
        return result
    db = library._db()
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='legal_versions'").fetchone():
        return result
    rows = db.execute("SELECT id,payload FROM legal_versions WHERE act=? AND num=? AND valid_from<=? "
                      "AND (valid_to IS NULL OR valid_to>=?) AND checked_on>=? ORDER BY checked_on DESC,id",
                      (act, num_key(num), as_of, as_of, as_of)).fetchall()
    observations = [(key, json.loads(payload)) for key, payload in rows]
    if len({r["text_sha256"] for _, r in observations}) > 1:
        return {**result, "status": "conflict", "candidates": [k for k, _ in observations]}
    if observations:
        key, r = observations[0]
        url = article_url(r["urn"], r["num"]) + "!vig=" + as_of
        repealed = bool(re.match(r"\s*(?:ARTICOLO|PROVVEDIMENTO|Art\.)[^\n]{0,40}\bABROGATO\b|\s*ABROGATO\b",
                                 r["text"], re.IGNORECASE))
        result.update(status="repealed" if repealed else "resolved", evidence={**r, "id": key, "url": url})
    return result


def search(library, query: str, as_of: str, limit: int = 4) -> list[dict]:
    iso(as_of)
    db = library._db()
    match = legal_query(query)
    if not match or not db.execute("SELECT 1 FROM sqlite_master WHERE name='legal_versions'").fetchone():
        return []
    rows = db.execute("SELECT v.act,v.num FROM legal_versions_fts f JOIN legal_versions v ON v.rowid=f.rowid "
                      "WHERE legal_versions_fts MATCH ? AND v.valid_from<=? "
                      "AND (v.valid_to IS NULL OR v.valid_to>=?) AND v.checked_on>=? "
                      "ORDER BY bm25(legal_versions_fts),v.id", (match, as_of, as_of, as_of))
    out, seen = [], set()
    for act, num in rows:
        if (act, num) not in seen:
            seen.add((act, num))
            result = resolve(library, act, num, as_of)
            if result["status"] == "resolved":
                out.append(result)
                if len(out) == limit:
                    break
    return out


def render(result: dict, limit: int = 1800) -> str:
    head = f"art. {result['num']} {result['act']}"
    evidence = result.get("evidence")
    if evidence is None:
        return (f"{head}: vigenza al {result['as_of']} {result['status']}; non usare il testo attuale. "
                "Per dichiarare la lacuna usa questa frase senza attribuire contenuti alla norma: "
                + unavailable_statement(result["act"], result["num"], result["as_of"]))
    status = "testo abrogato; possibile uso solo con disciplina transitoria verificata" if result["status"] == "repealed" \
        else "versione del testo verificata"
    return (f"[{head} | al {result['as_of']} | {status}]\n{evidence['text'][:limit]}\n"
            f"Fonte: {evidence['url']} | SHA256 {evidence['text_sha256']}\n{NOTE}")


def unavailable_statement(act: str, num: str, as_of: str) -> str:
    """A narrow, deterministic acknowledgement that the provenance gate can verify without legal text."""
    return (f"La versione dell'art. {num_key(num)} {act} al {date.fromisoformat(as_of):%d/%m/%Y} "
            "non è verificata nelle fonti disponibili.")
