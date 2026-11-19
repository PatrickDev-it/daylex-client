"""How Italian case law is cited, read in one place: the Corte costituzionale rulings the library verifies, the
rulings it can never hold (Cassazione, Consiglio di Stato, merits courts), any court's "n. N/YYYY" a request names,
and the placeholder the documents write instead of an unverifiable ruling."""

from __future__ import annotations

import re

# What a document writes where it would cite case law the library cannot verify.
UNVERIFIED = "[giurisprudenza da verificare]"

# "Corte cost. n. 194/2018", "C. cost. 194 del 2018": number and year (groups 1-2), checked in the library.
CONSTITUTIONAL = re.compile(
    r"(?:Corte\s+cost(?:ituzionale)?\.?|C\.\s?cost\.)[^;\n]{0,40}?(?:n\.\s*)?"
    r"(\d{1,4})\s*(?:/|del\s+)\s*(\d{4})", re.IGNORECASE)

# Rulings the library can never hold (SentenzeWeb is excluded): Cassazione, Consiglio di Stato, merits courts.
UNVERIFIABLE = re.compile(
    r"\b(?:Cass(?:azione)?\.?(?:\s+(?:civ|pen|lav)(?:ile|ale|oro)?\.?)?"
    r"(?:,?\s*(?:sez\.?|sezione|SS\.?\s?UU\.?|S\.?\s?U\.?|Sezioni\s+Unite)[^,;\n]{0,25})?"
    r"|Cons(?:iglio)?\.?\s+(?:di\s+)?Stato(?:,?\s*sez\.?[^,;\n]{0,15})?"
    r"|Trib(?:unale)?\.?\s+(?:di\s+)?[A-Z][a-zà-ù]+|App(?:ello)?\.?\s+(?:di\s+)?[A-Z][a-zà-ù]+"
    r"|T\.?A\.?R\.?\s+[A-Z][\w]+)"
    r"[,\s]*(?:(?:sent(?:enza)?|ord(?:inanza)?)\.?\s*)?(?:(?:del\s+)?\d{1,2}[./]\d{1,2}[./]\d{2,4}\s*,?\s*)?"
    # "n. 12345/2020", "12345 del 2020", or the year first: "2019, n. 1", "12 marzo 2020, n. 6789"
    r"(?:(?:n\.\s*)?\d{1,6}\s*(?:/|del\s+)\s*\d{4}|(?:\d{1,2}\s+[a-z]+\s+)?\d{4}\s*,?\s*n\.\s*\d{1,6})"
)

# "Cass. SU n. 38343/2014", "Cassazione, sez. IV, sent. 1234/2020", "Trib. Milano n. 55/2023".
ANY_RULING = re.compile(r"(?i)\b(?:Cass(?:azione)?|Corte|Trib(?:unale)?|App(?:ello)?|Cons(?:iglio)?\s+di\s+Stato|"
                        r"C\.\s?d\.\s?S|T\.?A\.?R|sent(?:enza)?)\b[^\n;()]{0,40}?(\d{2,6})\s*/\s*(\d{2,4})\b")
