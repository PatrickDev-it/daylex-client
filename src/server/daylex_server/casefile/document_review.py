"""Version-bound Italian review. Suggestions are evidence to inspect, never automatic edits.

The local engine has finite coverage: a clean report means no issue detected, not perfect Italian.
PDF checks examine the exported bytes, independently of the editor's layout check.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import unicodedata
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx

from ..docsim import read_theme, shown_region

RULESET = "it-LT6.6-v2"
ENABLED_RULES = "GR_01_001,GR_02_001"
_ADVISORY_RULES = frozenset({"UPPERCASE_SENTENCE_START", "GR_09_004", "DATE_WEEKDAY", "WHITESPACE_RULE",
                           "ST_03_001", "WHITESPACE_PUNCTUATION", "COMMA_PARENTHESIS_WHITESPACE"})
MAX_UNIT = 19000
_QUOTES = re.compile(r'«[^»]*»|“[^”]*”|"[^"\n]*"')
# What a legal letter writes and the Italian dictionary does not know: a word in one of these is protected only
# inside the whole expression, never on its own.
_LEGAL_LATIN = (
    "fumus boni iuris", "periculum in mora", "legitimatio ad causam", "legitimatio ad processum", "ne bis in idem",
    "reformatio in peius", "iura novit curia", "onus probandi", "mutatio libelli", "emendatio libelli", "causa petendi",
    "petitum", "in limine litis", "inaudita altera parte", "ius superveniens", "sub iudice", "res iudicata",
    "ultra petita", "extra petita", "ultra vires", "ope legis", "ope iudicis", "ex officio", "de plano", "in executivis",
    "ad litem", "ad lites", "ad negotia", "a quo", "ad quem", "dies a quo", "dies ad quem", "ratio decidendi",
    "obiter dictum", "obiter dicta", "an debeatur", "quantum debeatur", "prima facie", "erga omnes", "inter partes",
    "pacta sunt servanda", "rebus sic stantibus", "inadimplenti non est adimplendum", "exceptio inadimpleti contractus",
    "culpa in contrahendo", "culpa in vigilando", "culpa in eligendo", "damnum emergens", "lucrum cessans",
    "restitutio in integrum", "condicio sine qua non", "conditio sine qua non", "ius variandi", "ius poenitendi",
    "in solido", "pro quota", "pro rata", "una tantum", "ad nutum", "in re ipsa", "mortis causa", "inter vivos",
    "de cuius", "iure proprio", "iure hereditatis", "in itinere", "in dubio pro reo", "favor rei",
    "nullum crimen sine lege", "nulla poena sine lege", "nemo tenetur se detegere", "in bonam partem", "in malam partem",
    "pro tempore", "ex lege", "ex nunc", "ex tunc", "ex ante", "ex post", "de iure", "de facto", "de iure condito",
    "de iure condendo", "contra legem", "praeter legem", "secundum legem", "lex specialis", "a fortiori", "a contrario",
    "ad abundantiam", "ad colorandum", "ad hoc", "ad personam", "a latere", "inter alia", "mutatis mutandis",
    "per relationem", "status quo", "brevi manu", "ab origine", "ab initio", "in claris non fit interpretatio",
    "quater", "quinquies", "sexies", "septies", "octies", "novies", "decies",
)
_ABBREVIATIONS = (
    "sig.", "sigg.", "sig.ra", "sig.re", "sig.na", "avv.", "avv.ti", "dott.", "dott.ri", "dott.ssa", "prof.",
    "prof.ssa", "ing.", "arch.", "geom.", "rag.", "on.", "ill.mo", "ill.ma", "ill.mi", "ecc.mo", "ecc.ma", "ecc.mi",
    "gent.mo", "gent.ma", "gent.mi", "egr.", "preg.mo", "preg.ma", "chiar.mo", "spett.le", "cfr.", "ss.", "segg.",
    "cit.", "op. cit.", "pag.", "pagg.", "par.", "cap.", "lett.", "cpv.", "co.", "nn.", "c.a.", "p.c.", "all.", "doc.",
    "docc.", "trib.", "cass.", "sez.", "sent.", "ord.", "decr.", "ric.", "r.g.", "r.g.n.r.", "c.t.u.", "c.t.p.",
    "proc.", "cod.", "disp. att.", "d.lgs.", "d.l.", "d.p.r.", "d.m.", "r.d.", "g.u.", "c.c.", "c.p.", "c.p.c.",
    "c.p.p.", "cost.", "s.m.i.", "ecc.",
)
_LATIN = re.compile(r"\b(?:" + "|".join(sorted((r"\s+".join(map(re.escape, term.split()))
                                                for term in _LEGAL_LATIN + _ABBREVIATIONS), key=len, reverse=True))
                    + r")(?!\w)", re.IGNORECASE)
_FIELDS = frozenset({"text", "title", "subtitle", "caption", "author", "client", "label", "value", "delta"})


class ReviewUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Unit:
    path: str
    page: int
    text: str
    protected: bool = False


def _prints_section(theme: dict[str, Any], page: dict[str, Any], number: int) -> bool:
    if page.get("layout") == "cover":
        return False
    slots = ("firstHeader", "firstFooter") if number == 1 else ("header", "footer")
    regions = (shown_region(theme, slot) for slot in slots)
    return any("{sezione}" in region.get(side, "") for region in regions for side in ("left", "center", "right"))


def text_units(document: dict[str, Any], *, printed_only: bool = False) -> list[Unit]:
    """Preserve field boundaries. Outline labels are reviewed even on pages that do not print them."""
    units: list[Unit] = []

    def walk(value: Any, path: str, page: int, protected: bool = False, key: str = "") -> None:
        if isinstance(value, str):
            if value.strip() and (key in _FIELDS or key in {"items", "columns", "rows"}):
                units.append(Unit(path, page, value, protected or key in {"author", "client", "value"}))
        elif isinstance(value, list):
            for i, child in enumerate(value):
                walk(child, f"{path}/{i}", page, protected, key)
        elif isinstance(value, dict):
            for k, child in value.items():
                walk(child, f"{path}/{k}", page, protected or value.get("type") == "quote", k)

    walk(document.get("metadata", {}), "/metadata", 0)
    theme = read_theme(document.get("theme")) if printed_only else None
    for p, page in enumerate(document.get("pages", []), 1):
        if theme is not None and not _prints_section(theme, page, p):
            page = {k: v for k, v in page.items() if k != "title"}
        walk(page, f"/pages/{p - 1}", p)
    return units


def fingerprint(document: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(document, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def _utf16(text: str, start: int, length: int) -> str:
    return text.encode("utf-16-le")[start * 2:(start + length) * 2].decode("utf-16-le")


def _issue(unit: Unit, match: dict[str, Any]) -> dict[str, Any]:
    offset, length = match["offset"], match["length"]
    token = _utf16(unit.text, offset, length)
    prefix = _utf16(unit.text, 0, offset)
    protected = unit.protected or any(m.start() <= len(prefix) < m.end()
                                      for pattern in (_QUOTES, _LATIN) for m in pattern.finditer(unit.text))
    spelling = match["rule"].get("issueType") == "misspelling"
    proper_name = spelling and token[:1].isupper()
    advisory = match["rule"]["id"] in _ADVISORY_RULES or match["rule"].get("issueType") == "style"
    message = ("Controlla gli spazi prima e dopo la punteggiatura."
               if match["rule"]["id"] == "COMMA_PARENTHESIS_WHITESPACE" else match["message"])
    return {"path": unit.path, "page": unit.page, "offset": offset, "length": length,
            "text": token, "message": message, "rule": match["rule"]["id"],
            "suggestions": [r["value"] for r in match.get("replacements", [])[:5]],
            "protected": protected, "spelling": spelling,
            "blocking": not protected and not proper_name and not advisory}


class DocumentReview:
    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")
        self._slots = asyncio.Semaphore(2)
        self._cache: OrderedDict[str, tuple[list[dict[str, Any]], int]] = OrderedDict()
        self._cache_bytes = 0

    async def _matches(self, text: str) -> list[dict[str, Any]]:
        if len(text.encode("utf-16-le")) // 2 > MAX_UNIT:
            raise ReviewUnavailable("Passaggio troppo lungo: suddividerlo in paragrafi per completare la verifica.")
        key = hashlib.sha256((RULESET + text).encode()).hexdigest()
        async with self._slots:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key][0]
            try:
                async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
                    response = await client.post(self.url + "/v2/check", data={
                        "language": "it", "text": text, "enabledRules": ENABLED_RULES})
                    response.raise_for_status()
                    data = response.json()
                if data.get("warnings", {}).get("incompleteResults") or data["software"]["version"] != "6.6":
                    raise ValueError("incomplete or unexpected engine")
                matches = data["matches"]
                if not isinstance(matches, list):
                    raise TypeError("invalid matches")
            except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
                raise ReviewUnavailable("Verifica dell'italiano non disponibile. Riprovare prima dell'esportazione.") from e
            size = len(json.dumps(matches).encode()) + 128
            self._cache[key] = matches, size
            self._cache_bytes += size
            while len(self._cache) > 8192 or self._cache_bytes > 16 * 1024 * 1024:
                _, (_, removed) = self._cache.popitem(last=False)
                self._cache_bytes -= removed
            return matches

    async def review(self, document: dict[str, Any], pdf: str | None = None) -> dict[str, Any]:
        if not self.url:
            raise ReviewUnavailable("Verifica dell'italiano non configurata sul server.")
        units = text_units(document)
        issues = []
        for unit in units:
            matches = await self._matches(unit.text)
            if matches:
                hidden = list(_inline_syntax(unit.text))
                for match in matches:
                    issue = _issue(unit, match)
                    start = len(_utf16(unit.text, 0, issue["offset"]))
                    if not any(a <= start and start + len(issue["text"]) <= b for a, b in hidden):
                        issues.append(issue)
        result = {"revision": fingerprint(document), "ruleset": RULESET, "complete": True,
                  "unitsChecked": len(units), "issues": issues, "pdf": None}
        if pdf is not None:
            result["pdf"] = await asyncio.to_thread(inspect_pdf, document, pdf)
        return result


_INLINE_TOKENS = re.compile(r"\\[*_=]|\*+|_+|=+")


def _inline_syntax(text: str) -> Iterator[tuple[int, int]]:
    """Source ranges hidden by the editor's paired marks and backslash escapes."""
    marks = {"**", "*", "__", "=="}
    tokens = list(_INLINE_TOKENS.finditer(text))
    last_close = {m[0]: m.start() for m in tokens if m[0] in marks and m.start() and not text[m.start()-1].isspace()}
    active = set()
    for m in tokens:
        token = m[0]
        if token.startswith("\\"):
            yield m.start(), m.start() + 1
        elif token in active and m.start() and not text[m.start()-1].isspace():
            active.remove(token)
            yield m.span()
        elif (token not in active and m.start() < last_close.get(token, -1)
              and m.end() < len(text) and not text[m.end()].isspace()):
            active.add(token)
            yield m.span()


def printed_inline(text: str) -> str:
    """Visible characters of the editor's paired inline marks, including escaped and literal runs."""
    parts = []
    start = 0
    for left, right in _inline_syntax(text):
        parts.append(text[start:left])
        start = right
    return "".join((*parts, text[start:]))


def _normal(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if not c.isspace())


def inspect_pdf(document: dict[str, Any], encoded: str) -> dict[str, Any]:
    import pypdfium2 as pdfium

    from .fascicolo import _PDFIUM, render_scale

    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 40 * 1024 * 1024:
            raise ValueError("PDF oltre il limite di verifica di 40 MiB.")
        issues: list[str] = []
        units = text_units(document, printed_only=True)
        rendered_text: list[str] = []
        with _PDFIUM, pdfium.PdfDocument(raw) as pdf:
            if len(pdf) != len(document.get("pages", [])):
                issues.append("Il numero di pagine esportate non corrisponde al documento.")
            for i in range(len(pdf)):
                page = pdf[i]
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_range()
                    normal = _normal(text)
                    rendered_text.append(normal)
                    for unit in units:
                        if unit.page == i + 1 and _normal(unit.text) not in normal and _normal(printed_inline(unit.text)) not in normal:
                            issues.append(f"Pagina {i + 1}: testo mancante o non fedele al documento ({unit.path}).")
                    if "\ufffd" in text:
                        issues.append(f"Pagina {i + 1}: caratteri non rappresentati correttamente.")
                    width, height = page.get_size()
                    for j in range(textpage.count_chars()):
                        left, bottom, right, top = textpage.get_charbox(j)
                        if left < -1 or bottom < -1 or right > width + 1 or top > height + 1:
                            issues.append(f"Pagina {i + 1}: testo fuori dai margini della pagina.")
                            break
                    scale = render_scale(width, height, 1)
                    bitmap = page.render(scale=scale)
                    try:
                        raster = bitmap.to_pil().convert("L")
                        if normal and raster.getextrema()[0] > 245:
                            issues.append(f"Pagina {i + 1}: testo presente ma non visibile nella resa grafica.")
                        for rect in range(textpage.count_rects()):
                            left, bottom, right, top = (v * scale for v in textpage.get_rect(rect))
                            box = (max(0, int(left)), max(0, int(height * scale - top)),
                                   min(raster.width, int(right + 1)),
                                   min(raster.height, int(height * scale - bottom + 1)))
                            if box[2] > box[0] + 2 and box[3] > box[1] + 2:
                                low, high = raster.crop(box).getextrema()
                                if high - low < 4:
                                    issues.append(f"Pagina {i + 1}: un passaggio non risulta visibile nella resa grafica.")
                                    break
                    finally:
                        bitmap.close()
                finally:
                    textpage.close()
                    page.close()
            pages = len(pdf)
        title = str(document.get("metadata", {}).get("title", ""))
        if title and not any(_normal(title) in text or _normal(printed_inline(title)) in text for text in rendered_text):
            issues.append("Il titolo completo del documento non è presente nel PDF.")
        return {"complete": True, "pagesChecked": pages, "issues": list(dict.fromkeys(issues)),
                "sha256": hashlib.sha256(raw).hexdigest()}
    except (ValueError, pdfium.PdfiumError) as e:
        raise ReviewUnavailable("PDF non verificabile: " + str(e)) from e
