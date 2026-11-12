"""Evaluate declared obligations against immutable sources; never invent applicability or execution."""
from __future__ import annotations

import calendar
import hashlib
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..canonical import canonical
from .calendars import civil_days
from .evidence import citation
from .temporal import resolve


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Fact(StrictModel):
    value: str = Field(default="", max_length=1000)
    status: Literal["confirmed", "unknown", "disputed"] = "unknown"
    evidence: str = Field(default="", max_length=500)


class Applicability(Fact):
    decision: Literal["applies", "not_applies", "unknown"] = "unknown"


class Reference(StrictModel):
    act: str = Field(min_length=1, max_length=100)
    num: str = Field(min_length=1, max_length=40)
    as_of: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    paragraph: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=10, max_length=2000)


class Rule(StrictModel):
    id: str = Field(min_length=1, max_length=120)
    version: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=1000)
    jurisdiction: str = Field(min_length=1, max_length=120)
    amount: int = Field(ge=1, le=3660, strict=True)
    unit: Literal["days", "months", "years"] = "days"
    calendar: Literal["elapsed", "civil_it"] = "elapsed"
    ferial: bool | None = None
    references: list[Reference] = Field(min_length=1, max_length=12)


class Trigger(StrictModel):
    kind: Literal["notification", "filing", "document", "knowledge", "service", "event"]
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: Literal["confirmed", "unknown", "disputed"] = "unknown"
    evidence: str = Field(default="", max_length=500)


class Completion(StrictModel):
    kind: Literal["none", "draft", "reminder", "receipt"] = "none"
    reference: str = Field(default="", max_length=500)
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class Obligation(StrictModel):
    obligation_id: str = Field(min_length=1, max_length=120)
    area: str = Field(min_length=1, max_length=100)
    sector: str = Field(min_length=1, max_length=100)
    prerequisite: Fact
    obligated_party: Fact
    applicability: Applicability
    transition: Fact
    exceptions: Fact
    trigger: Trigger
    rule: Rule
    documents_required: list[str] = Field(default_factory=list, max_length=30)
    responsible: str = Field(default="", max_length=200)
    completion: Completion = Field(default_factory=Completion)


def evaluate(library, request: Obligation) -> dict:
    """Equal semantics in every area/sector. Facts and legal selection are explicitly caller supplied."""
    data = request.model_dump()
    input_hash = hashlib.sha256(canonical(data)).hexdigest()
    blockers, citations = [], []
    for name in ("prerequisite", "obligated_party", "applicability", "transition", "exceptions"):
        fact = getattr(request, name)
        if fact.status != "confirmed" or not fact.value.strip() or not fact.evidence.strip():
            blockers.append(name + ": " + (fact.status if fact.status != "confirmed" else "missing_evidence"))
    if request.trigger.status != "confirmed" or not request.trigger.evidence.strip():
        blockers.append("trigger: " + request.trigger.status)
    if request.applicability.decision != "applies":
        blockers.append("applicability: " + request.applicability.decision)
    for reference in request.rule.references:
        resolved = resolve(library, reference.act, reference.num, reference.as_of)
        e = resolved.get("evidence")
        if resolved["status"] not in ("resolved", "repealed") or not e:
            blockers.append("source: " + resolved["status"])
            continue
        if e["text_sha256"] != reference.text_sha256:
            blockers.append("source: version_hash_mismatch")
            continue
        try:
            verified = citation(library, reference.act, reference.num, reference.as_of, quote=reference.quote)
        except ValueError:
            blockers.append("source: quote_missing_or_ambiguous")
            continue
        citations.append({"act": reference.act, "num": reference.num, "as_of": reference.as_of,
                          "version_id": e["id"], "source_sha256": e["source_sha256"],
                          "text_sha256": e["text_sha256"], "url": e["url"], "status": resolved["status"],
                          "paragraph_declared": reference.paragraph, "paragraph_verified": False,
                          "span": {"start": verified['start'], "end": verified['end'], "unit": verified['unit']},
                          "quote": reference.quote, "entailment_verified": False, "citation": verified})
    due, calculation = None, None
    # Invalid dates are input errors even when another fact is unknown.
    start = date.fromisoformat(request.trigger.date)
    rule = request.rule
    if rule.calendar == "civil_it" and (rule.unit != "days" or rule.ferial is None):
        blockers.append("calendar: civil_it requires days and explicit ferial policy")
    if not blockers:
        try:
            if rule.calendar == "civil_it":
                due_date, calculation = civil_days(start, rule.amount, suspended=rule.ferial)
            elif rule.unit == "days":
                due_date = start + timedelta(days=rule.amount)
            else:
                months = rule.amount * (12 if rule.unit == "years" else 1)
                year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
                due_date = date(year, month + 1, min(start.day, calendar.monthrange(year, month + 1)[1]))
            due = due_date.isoformat()
            calculation = calculation or {"policy": "elapsed_calendar_v1", "start_excluded": True,
                                           "roll_days": 0, "month_end": "clamp_to_last_day"}
        except (ValueError, OverflowError):
            blockers.append("calendar: unsupported date range or policy")
    completion = "unproven"
    if request.completion.kind == "receipt" and request.completion.reference and request.completion.sha256:
        completion = "receipt_declared_unverified"
    return {"schema": 1, "obligation_id": request.obligation_id, "area": request.area, "sector": request.sector,
            "status": "blocked" if blockers else "calculated_conditional", "due_date": due,
            "blockers": blockers, "calculation": calculation, "completion": completion,
            "fulfilled": False, "input_sha256": input_hash, "rule_sha256": hashlib.sha256(canonical(data["rule"])).hexdigest(),
            "rule_id": rule.id, "rule_version": rule.version, "trigger": data["trigger"],
            "prerequisite": data["prerequisite"], "obligated_party": data["obligated_party"],
            "applicability": data["applicability"], "transition": data["transition"], "exceptions": data["exceptions"],
            "documents_required": request.documents_required, "responsible": request.responsible,
            "citations": citations, "release_id": library.release_id(), "legal_qualification": False,
            "note": "Calcolo sulla regola dichiarata: citazione letterale verificata, selezione giuridica e fatti "
                    "non certificati. Bozza, promemoria o ricevuta dichiarata non provano l'adempimento."}
