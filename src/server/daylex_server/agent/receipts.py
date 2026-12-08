"""Project private executor state into the closed vocabulary understood by the reporting worker."""

import asyncio
from functools import partial

from .. import protocol
from ..tools import EXPORT_TOOLS
from .context import TURN_CHARS, clip_turn
from .edit_delivery import delivery_gap
from .orchestration import mirror
from .public_task import PLANNER_BUDGET, Receipt
from .runstate import Outcome
from .scheduler import pinging
from .situations import Situation
from .source_transfer import transfer_gap

# A request turned away at admission: its reason is the whole answer, delivered as it is.
ADMISSION = {Situation.MISSING_OPERATION: Receipt.MISSING_OPERATION, Situation.OUT_OF_SCOPE: Receipt.OUT_OF_SCOPE}


def verified_facts(run, failed, private_card):
    plan, calls = run.plan, run.state.calls
    if run.state.outcome == Outcome.ADMISSION and plan.admission:
        reason = ADMISSION.get(plan.admission.situation)
        if reason:
            return (reason,)
    acknowledged = {c.name for c in calls if c.result.get("ok") is True}
    confirmed = [c for c in calls if c.result.get("ok") is True]
    facts = []
    if "create_document" in acknowledged:
        facts.append(Receipt.CREATED)
        if plan.source_fields:
            facts.append(Receipt.SOURCE_PENDING if transfer_gap(plan.source_fields, confirmed) else Receipt.SOURCE_MATCHED)
    elif plan.document is not None and not delivery_gap("edit", plan.document, confirmed):
        if plan.field_replacement:
            if (any(c.name == "replace_text" and c.args == plan.field_replacement for c in confirmed)
                    and not delivery_gap("literal", plan.document, calls)):
                facts.append(Receipt.FIELD)
        elif plan.edit_target == "fill_examples":
            if not delivery_gap("fill_examples", plan.document, calls):
                facts.append(Receipt.FILLED)
        else:
            facts.append(Receipt.EDITED)
    if acknowledged & EXPORT_TOOLS:
        facts.append(Receipt.EXPORTED)
    if not facts and (plan.new_document or plan.edit_target):
        facts.append(Receipt.UNCONFIRMED)
    if failed and private_card and run.state.outcome == Outcome.STUCK and run.state.clarification_requested:
        return (*facts, Receipt.QUESTION)
    if private_card:
        facts.append(Receipt.PARTIAL_RESULT if failed else Receipt.RESULT)
    if failed:
        facts.append({Outcome.STEP_LIMIT: Receipt.STEP_LIMIT, Outcome.CONTEXT_FULL: Receipt.CONTEXT_FULL,
                      Outcome.WEB_UNVERIFIED: Receipt.WEB_UNVERIFIED}
                     .get(run.state.outcome, Receipt.INCOMPLETE))
    return tuple(facts)


def delivered(plan, facts):
    if facts and set(facts) <= set(ADMISSION.values()):
        return True
    if "export" in plan.public_goals and Receipt.EXPORTED not in facts:
        return False
    if plan.new_document:
        return Receipt.CREATED in facts and (not plan.source_fields or Receipt.SOURCE_MATCHED in facts)
    if plan.field_replacement:
        return Receipt.FIELD in facts
    if plan.edit_target == "fill_examples":
        return Receipt.FILLED in facts
    if plan.edit_target:
        return Receipt.EDITED in facts
    return bool(facts)


def findings_card(run):
    plan = run.plan
    if (plan.edit_target or plan.new_document or not plan.public_goals
            or not set(plan.public_goals) <= {"answer", "compare", "summarize", "research", "calculate", "clarify"}
            or run.state.outcome not in {Outcome.DONE, Outcome.DONE_IDLE, Outcome.ANALYSIS, Outcome.PARTIAL}):
        return None
    findings = "".join(run.state.reply).strip()
    if findings:
        return protocol.ui(protocol.Component.MATRIX, {"title": protocol.FINDINGS_TITLE, "pages": [],
            "digest": clip_turn(findings, TURN_CHARS),
            "sections": [{"title": protocol.FINDINGS_SECTION, "items": [findings]}]})
    return None


async def report(run, settings, failed, private_card):
    from bounded_planner import Language, PlanningError
    from bounded_planner.reporting import ReceiptReport

    facts = verified_facts(run, failed, private_card)
    if not failed and not delivered(run.plan, facts):
        failed = True
        run.state.outcome = Outcome.PARTIAL if any(f is not Receipt.UNCONFIRMED for f in facts) else Outcome.STUCK
        facts = verified_facts(run, failed, private_card)
    last_reply = next((t["content"] for t in reversed(run.plan.history) if t["role"] == "assistant"), "")
    public = ReceiptReport.following(facts, last_reply, language=Language.ITALIAN)
    send = partial(mirror, settings.planner_socket, run.plan.planner_holder, run.plan.planner_selection)
    task = asyncio.create_task(public.compose(send, deadline=PLANNER_BUDGET))
    # The model only chooses among sentences already approved: whatever it fails at, the run keeps its outcome and its
    # report is composed without it (rfc/088). `reportDelivered` is the model's own, and `reportFailure` says why not.
    try:
        async for beat in pinging(task):
            yield beat
        sentences = await task
        run.metrics.preflight["reportDelivered"] = 1
    except PlanningError as error:
        run.metrics.preflight["reportDelivered"] = 0
        run.metrics.preflight["reportFailure"] = str(error.reason)
        sentences = public.default()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    message = " ".join(sentences)
    if failed:
        yield protocol.error(message)
    else:
        yield protocol.text(message)
        yield protocol.DONE
