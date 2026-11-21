"""Patterns for case identifiers that must come from a supplied source."""

from __future__ import annotations

import re

IDENTIFIERS = (
    re.compile(r"\b(?:Via|Viale|Piazza|Piazzale|Corso|Largo|Vicolo)\s+[A-ZÀ-Ý][^\n,;()]{1,40}?,?\s*\d+[a-zA-Z]?\b"),
    re.compile(r"\b(?:P\.?\s?IVA|partita IVA)[:\s]*(?:IT)?\d{11}\b", re.IGNORECASE),
    re.compile(r"\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b"),
    re.compile(r"\bIT\d{2}\s?[A-Z]\s?(?:\d\s?){10}(?:[0-9A-Z]\s?){12}\b"),
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    re.compile(r"(?<![\w/.,])(?:\+39\s?)?0\d{1,3}[\s.-]?\d{5,8}\b|(?<![\w/.,])3\d{2}[\s.-]?\d{6,7}\b"),
)
