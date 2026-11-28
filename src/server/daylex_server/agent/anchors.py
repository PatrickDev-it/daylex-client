"""The attached decision an atto opposes or appeals, and the data of it the atto must state: its court, R.G. and
amount, what the judge reads first. Chosen at admission (`opposed`), checked before a new atto is applied
(`unanchored`) and again when the run ends (`unfinished_atto`)."""

from __future__ import annotations

import re
from typing import Any

from ..casefile.fascicolo import INJUNCTION
from ..kit.rules import refusal, system_note
from .checks import Call, text_of, writes, written_text
from .playbooks import ATTO, Playbook, atto_unfinished
from .runstate import Plan, uses

_OPPOSED = ((INJUNCTION, re.compile(r"(?i)\bdecret\w*\s+ingiunt|\bD\.\s?I\.|opposizion\w*\s+(?:a|al)\s+decreto")),
            ("sentenza", re.compile(r"(?i)\bsentenz|\bappell")),
            ("ordinanza", re.compile(r"(?i)\bordinanz|\breclam")))


def opposed(prompt: str, playbooks: list[Playbook], cards: list[dict[str, Any]]) -> list[tuple[int, str, list[str]]]:
    """(doc. N, kind, [court, R.G., amount]) of each attached decision of the kind the request opposes. The amount
    only of a decreto ingiuntivo, whose sum is what the opposition contests: the first figure of a judgment is
    whatever it states first (a provvisionale, the costs) and identifies nothing - demanded in a memoria for the
    appeal, it sent the whole atto back three times a run (eval, 2026-11-14)."""
    if not cards or not uses(playbooks, ATTO):
        return []
    kinds = {kind for kind, words in _OPPOSED if words.search(prompt)}
    return [(c["index"], c["kind"], [f for f in (c["court"], f"R.G. {c['rg']}" if c["rg"] else "",
                                                   (c.get("amounts") or [""])[0] if c["kind"] == INJUNCTION else "")
                                     if f])
            for c in cards if c["kind"] in kinds]


_FACT_PART = re.compile(r"(?im)^\W*(?:in\s+)?fatto\b[^\n]{0,40}$")


def drafts_atto(plan: Plan, calls: list[Call]) -> bool:
    """Whether the work of a run whose request picked the atto's guide is an atto: one it creates, or the open
    document when that is one - titled as an atto, or written in its parts. A table added to a note is not, though
    the request lists «il termine per la replica» among its fields (q8_hard estrazione: the finish note had the 9B
    add IN DIRITTO and the conclusions to the note 8 times in 25)."""
    if plan.document is None or any(c.ok and c.name == "create_document" for c in calls):
        return True
    title = str((plan.document.get("metadata") or {}).get("title") or "")
    return ATTO.asked_in(title.lower()) or bool(_FACT_PART.search(text_of(plan.document)))


def unfinished_atto(plan: Plan, calls: list[Call]) -> str | None:
    """An atto written in this run that stops before its conclusions, or never states which attached decision
    it opposes (its court, R.G. and amount: what the judge reads first)."""
    if not writes(calls) or not plan.is_atto or not drafts_atto(plan, calls):
        return None
    written = "\n".join([text_of(plan.document), written_text(calls)])
    missing = _missing(plan, written)
    anchors = system_note(f"l'atto non riporta questi dati del provvedimento allegato: {missing}. "
                          f"Inseriscili nel primo paragrafo del FATTO con UN solo update_block che riporta il "
                          f"paragrafo intero, senza riscrivere il resto dell'atto.") if missing else None
    return "\n".join(n for n in (atto_unfinished(written), anchors) if n) or None


def unanchored(plan: Plan, args: dict[str, Any]) -> str | None:
    """A new atto against an attached decision opens with that decision's court, R.G. and amount: the first
    page goes back before it is applied, while rewriting it costs nothing."""
    if not plan.anchors or not plan.is_atto:
        return None
    missing = _missing(plan, text_of(args))
    return refusal(f"l'atto non identifica il provvedimento che impugna. Nell'intestazione e nel primo "
                   f"paragrafo del FATTO riporta: {missing}.") if missing else None


def _missing(plan: Plan, written: str) -> str:
    """"decreto ingiuntivo (doc. 1): R.G. 18733/2024, 27.950,00 €" for what the atto does not state yet."""
    return "; ".join(f"{kind} (doc. {index}): {', '.join(lost)}" for index, kind, facts in plan.anchors
                     if (lost := [f for f in facts if not states(written, f)]))


def states(text: str, fact: str) -> bool:
    """"R.G. 18733/2024", "27.950,00 €" and "Tribunale di Milano" however the atto writes them."""
    flat = re.sub(r"\s", "", text)
    if fact.startswith("R.G. "):
        return re.sub(r"\s", "", fact.removeprefix("R.G. ")) in flat
    if fact.endswith("€"):
        return fact.split(",")[0].replace(".", "") in re.sub(r"(?<=\d)\.(?=\d{3})", "", flat)
    return fact.lower() in text.lower()
