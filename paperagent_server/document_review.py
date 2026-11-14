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
from dataclasses import dataclass
from typing import Any

import httpx

RULESET = "it-LT6.6-v1"
ENABLED_RULES = "GR_01_001,GR_02_001"
# Observed false positives on legal documents: stylistic preferences, abbreviations and paragraph boundaries.
_ADVISORY_RULES = frozenset({"UPPERCASE_SENTENCE_START", "GR_09_004", "DATE_WEEKDAY", "WHITESPACE_RULE",
                           "ST_03_001", "WHITESPACE_PUNCTUATION", "COMMA_PARENTHESIS_WHITESPACE"})
MAX_UNIT = 19000
_QUOTES = re.compile(r'«[^»]*»|“[^”]*”|"[^"\n]*"')
# Whole conventional expressions only: no global exemption for individual misspelled words.
_LATIN = re.compile(r"\b(?:fumus boni iuris|periculum in mora|legitimatio ad causam|"
                    r"ne bis in idem|reformatio in peius|iura novit curia|onus probandi|"
                    r"pacta sunt servanda|in dubio pro reo|mutatio libelli|emendatio libelli)\b", re.IGNORECASE)
_FIELDS = frozenset({"text", "title", "subtitle", "caption", "author", "client", "label", "value", "delta"})


class ReviewUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Unit:
    path: str
    page: int
    text: str
    protected: bool = False


def text_units(document: dict[str, Any]) -> list[Unit]:
    """Only visible strings, preserving field boundaries and literal quotations."""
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
    for p, page in enumerate(document.get("pages", []), 1):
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
    # Unknown proper names are visible advisories, not instructions to rename a party.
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
                async with httpx.AsyncClient(timeout=15) as client:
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
            issues.extend(_issue(unit, m) for m in await self._matches(unit.text))
        result = {"revision": fingerprint(document), "ruleset": RULESET, "complete": True,
                  "unitsChecked": len(units), "issues": issues, "pdf": None}
        if pdf is not None:
            result["pdf"] = await asyncio.to_thread(inspect_pdf, document, pdf)
        return result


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
        units = text_units(document)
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
                        if unit.page == i + 1 and _normal(unit.text) not in normal:
                            issues.append(f"Pagina {i + 1}: testo mancante o non fedele al documento ({unit.path}).")
                    if "\ufffd" in text:
                        issues.append(f"Pagina {i + 1}: caratteri non rappresentati correttamente.")
                    width, height = page.get_size()
                    for j in range(textpage.count_chars()):
                        left, bottom, right, top = textpage.get_charbox(j)
                        if left < -1 or bottom < -1 or right > width + 1 or top > height + 1:
                            issues.append(f"Pagina {i + 1}: testo fuori dai margini della pagina.")
                            break
                    # 1 pixel a point, fewer on a page too large to render whole (RENDER_MAX_PIXELS).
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
        if title and not any(_normal(title) in text for text in rendered_text):
            issues.append("Il titolo completo del documento non è presente nel PDF.")
        return {"complete": True, "pagesChecked": pages, "issues": list(dict.fromkeys(issues)),
                "sha256": hashlib.sha256(raw).hexdigest()}
    except (ValueError, pdfium.PdfiumError) as e:
        raise ReviewUnavailable("PDF non verificabile: " + str(e)) from e
