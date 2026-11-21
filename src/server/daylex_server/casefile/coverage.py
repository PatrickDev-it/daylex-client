"""High-precision coverage attestations; supplied text is not proof of semantic understanding."""
import re

from ..kit.evidence import Origin
from .provenance import ClaimResult, ClaimStatus


def merge(intervals: list) -> list[list[int]]:
    result = []
    for start, end in sorted(intervals):
        if result and start <= result[-1][1]:
            result[-1][1] = max(end, result[-1][1])
        else:
            result.append([start, end])
    return result


def delivered_intervals(body: str, fragments: list[str]) -> list[list[int]]:
    body = body.strip()
    intervals = []
    for fragment in fragments:
        if body and body in fragment:
            return [[0, len(body)]]
        fragment = fragment.strip()
        if fragment and (start := body.find(fragment)) >= 0:
            intervals.append([start, start + len(fragment)])
    return merge(intervals)


def full(body: str, intervals: list[list[int]]) -> bool:
    return bool(body.strip()) and intervals == [[0, len(body.strip())]]

_ATTESTATION = re.compile(
    r"(?i)\b(?:ho|abbiamo)\s+(?:letto|esaminato|analizzato|verificato|controllato)\s+"
    r"(?:integralmente|interamente|completamente|tutt[oi ae])|"
    r"\b(?:analisi|esame|verifica|lettura)\s+(?:integrale|completa|esaustiva)\s+(?:del|di)|"
    r"\b(?:nessun[ao]?|non\s+(?:vi\s+)?sono)\s+(?:omission[ei]|contraddizioni|discordanze)\s+"
    r"(?:in|nel)\s+(?:tutto\s+)?(?:il\s+)?fascicolo")


def attests_full_review(text: str) -> bool:
    for sentence in re.split(r"[.!?\n]", text):
        if re.search(r"(?i)\bnon\b.{0,35}(?:ho|abbiamo|integral|complet|esaustiv)", sentence):
            continue
        if _ATTESTATION.search(sentence) and re.search(
                r"(?i)\bfascicolo\b|\btutt[ie]\s+(?:(?:i|gli|le)\s+)?(?:documenti|allegati|pagine|sezioni)\b", sentence):
            return True
    return False


def verdict(text: str, complete: bool, missing: int) -> list[ClaimResult]:
    if complete or not attests_full_review(text):
        return []
    return [ClaimResult(text[:400], Origin.INFERENCE, ClaimStatus.UNSUPPORTED,
                        f"Esame integrale non dimostrato: {missing} unità senza testo completo fornito o estrazione verificabile. "
                        "Limita la conclusione ai passaggi esaminati, senza dichiarare copertura totale")]
