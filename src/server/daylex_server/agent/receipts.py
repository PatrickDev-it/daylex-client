"""Project private executor state into the closed vocabulary understood by the reporting worker."""

import asyncio
from functools import partial

from .. import protocol
from ..tools import EXPORT_TOOLS
from .edit_delivery import delivery_gap
from .orchestration import mirror
from .public_task import Receipt
from .runstate import Outcome
from .scheduler import pinging


def verified_facts(run, failed, private_card):
    plan, calls = run.plan, run.state.calls
    acknowledged = {c.name for c in calls if c.result.get("ok") is True}
    confirmed = [c for c in calls if c.result.get("ok") is True]
    facts = []
    if "create_document" in acknowledged:
        facts.append(Receipt.CREATED)
    elif plan.document is not None and not delivery_gap("edit", plan.document, confirmed):
        if plan.field_replacement and any(c.name == "replace_text" and c.args == plan.field_replacement for c in confirmed):
            facts.append(Receipt.FIELD)
        elif plan.edit_target == "fill_examples" and not delivery_gap("fill_examples", plan.document, confirmed):
            facts.append(Receipt.FILLED)
        else:
            facts.append(Receipt.EDITED)
    if acknowledged & EXPORT_TOOLS:
        facts.append(Receipt.EXPORTED)
    if private_card:
        facts.append(Receipt.RESULT)
    if not facts:
        facts.append(Receipt.UNCONFIRMED)
    if failed:
        facts.append(Receipt.INCOMPLETE)
    return tuple(facts)


def findings_card(run):
    plan = run.plan
    if (plan.edit_target or plan.new_document or not plan.public_goals
            or not set(plan.public_goals) <= {"answer", "compare", "summarize", "research", "calculate", "clarify"}
            or run.state.outcome not in {Outcome.DONE, Outcome.DONE_IDLE, Outcome.ANALYSIS, Outcome.PARTIAL}):
        return None
    findings = "".join(run.state.reply).strip()
    if findings:
        return protocol.ui(protocol.Component.MATRIX, {"title": "Risultato privato sul dedicato", "pages": [],
            "sections": [{"title": "Riscontro locale", "items": [findings]}]})
    return None


async def report(run, settings, failed, private_card):
    from bounded_planner import PlanningError
    from bounded_planner.reporting import ReceiptReport

    public = ReceiptReport(verified_facts(run, failed, private_card))
    send = partial(mirror, settings.planner_socket, run.plan.planner_holder, run.plan.planner_selection)
    task = asyncio.create_task(public.compose(send))
    try:
        async for beat in pinging(task):
            yield beat
        message = " ".join(await task)
    except PlanningError:
        run.metrics.preflight["reportDelivered"] = 0
        run.state.outcome = Outcome.MODEL_ERROR
        yield protocol.error("Resoconto cloud indisponibile. Controlla lo stato del documento nell’editor.")
        return
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    run.metrics.preflight["reportDelivered"] = 1
    if failed:
        yield protocol.error(message)
    else:
        yield protocol.text(message)
        yield protocol.DONE
