"""Daylex's public task vocabulary and the private worker that executes a validated schedule."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from typing import TYPE_CHECKING, Any

from .. import protocol
from ..kit.config import Settings
from .critique import tool_claims, work_claims
from .public_task import PLANNER_BUDGET, Action, Goal, WorkerReason
from .runstate import Phase, Run
from .scheduler import Scheduler, StructuredOutputError, pinging
from .workflow import verification_request

if TYPE_CHECKING:
    from bounded_planner import PublicTask, Transport

    from .pipeline import Phases


WORK = {
    Action.EXTRACT: "Ricava i requisiti, i vincoli e gli elementi mancanti dalla richiesta e dai turni pertinenti.",
    Action.COMPARE: "Confronta i materiali ammessi. Indica riscontri, divergenze e limiti delle prove.",
    Action.CALCULATE: "Controlla importi, date e passaggi di calcolo richiesti sui dati disponibili.",
    Action.OUTLINE: "Elenca i prodotti richiesti, i loro vincoli e le dipendenze nell'ordine operativo.",
}
NOTE_SCHEMA = {"type": "object", "properties": {"note": {"type": "string", "maxLength": 1500}},
               "required": ["note"], "additionalProperties": False}


# Planner failures a second request cannot change: the credential, the quota, a provider's refusal, the host's profile,
# and a request or a vocabulary refused as such. Any other (a timeout, an invalid or cut answer) is asked for once more.
LASTING = frozenset({"credential", "rate_limit", "refused", "vocabulary", WorkerReason.PROFILE, WorkerReason.REQUEST})


class OrchestrationError(Exception):
    """Only locally authored messages are exposed to the app."""


async def mirror(socket_path: str, holder: str, selection: dict[str, str] | None, public: PublicTask) -> str:
    """The worker's answer. Its `{"error": reason}`, or no answer at all, is the `PlanningError` with that reason."""
    from bounded_planner import PlanningError

    # The worker receives only the public codes, and reconstructs even the instructions independently.
    reader, writer = await asyncio.open_unix_connection(socket_path)
    try:
        message = {"holder": holder, "public": public.codes()}
        if selection is not None:
            message["selection"] = selection
        writer.write(json.dumps(message).encode() + b"\n")
        await writer.drain()
        reply = (await reader.readline()).decode()
    finally:
        writer.close()
        await writer.wait_closed()
    if reason := refusal(reply):
        raise PlanningError("Planner worker gave no answer", reason)
    return reply


def refusal(reply: str) -> StrEnum | None:
    """The reason in the worker's reply line: the member of `Cause`, `Failure` or `WorkerReason` that it names, which
    is what `bounded_planner` lets cross a relay; `worker` for no reply or a reason none of them has. None for an
    answer, which `bounded_planner` judges."""
    from agent_providers import Failure
    from bounded_planner import Cause

    if not reply.strip():
        return WorkerReason.SILENT
    try:
        data = json.loads(reply)
    except ValueError:
        return None
    if not isinstance(data, dict) or set(data) != {"error"}:
        return None
    closed = {member.value: member for vocabulary in (WorkerReason, Failure, Cause) for member in vocabulary}
    return closed.get(data["error"], WorkerReason.SILENT) if isinstance(data["error"], str) else WorkerReason.SILENT


@dataclass
class Asked:
    """One request to the worker, and whether the wait for it was cut off (rfc/086): the caller's deadline ran out
    before the worker answered or closed its connection, so the worker may still be running and spending quota."""

    send: Transport
    cut: bool = False

    async def __call__(self, public: PublicTask) -> str:
        try:
            return await self.send(public)
        except asyncio.CancelledError:
            self.cut = True
            raise


async def prepare_work(run: Run, scheduler: Scheduler, settings: Settings, phases: Phases) -> AsyncIterator[dict[str, Any]]:
    """Only enum members reach the planner. Local working notes go only into this run's private context."""
    if not run.plan.public_goals:
        raise OrchestrationError("Non ho identificato gli obiettivi della richiesta. Puoi precisare il risultato atteso?")
    try:
        from bounded_planner import Language, Planner, PlanningError
        if run.plan.planner_holder is None:
            raise OrchestrationError("Profilo di pianificazione non disponibile.")
        transport = partial(mirror, settings.planner_socket, run.plan.planner_holder, run.plan.planner_selection)
    except ImportError:
        raise OrchestrationError("Il modulo di pianificazione non è installato sul server.") from None
    operations = {}
    direct_edit = bool(run.plan.table_arguments or run.plan.field_replacement or run.plan.fields_only_note)
    available_work = () if direct_edit else WORK
    if not direct_edit:
        if settings.legal_query_planning and phases.needs_law(run):
            operations[Action.SEARCH] = phases.retrieve_law
        if run.plan.precedents:
            operations[Action.MATRIX] = phases.matrix
        if run.plan.critique:
            operations[Action.CHECKLIST] = phases.checklist
    planner = Planner(Goal, Action, Action.DELIVER, Language.ITALIAN, deadline=PLANNER_BUDGET)
    started = time.monotonic()
    schedule = None
    # Planning has no side effect: one schedule the planner's validation refuses is asked for once more, unless the
    # failure is one a second request cannot change (LASTING), or the wait was cut off at the API's own deadline: the
    # worker may still be running, and a second one would spend the quota twice (rfc/086). Refused or unreachable, the
    # run goes on in reduced mode (rfc/050 §7) on the operations it requires, in their order, then the delivery: no
    # action the planner named runs, and the work is not dropped for want of an order. The reason is recorded (rfc/072).
    for attempt in range(2):
        asked = Asked(transport)
        planning = asyncio.create_task(planner.plan((Goal(code) for code in run.plan.public_goals), asked,
            available=[*available_work, *operations, Action.DELIVER], required=operations))
        try:
            async for beat in pinging(planning):
                yield beat
            schedule = await planning
            run.metrics.preflight["plannerActions"] = len(schedule.actions)
            break
        except PlanningError as error:
            run.metrics.preflight["plannerRetries"] = attempt + 1
            run.metrics.preflight["plannerFailure"] = str(error.reason)
            if asked.cut:
                run.metrics.preflight["plannerCutOff"] = 1
            if error.reason in LASTING or asked.cut:
                break
        finally:
            run.metrics.preflight["plannerMs"] = round((time.monotonic() - started) * 1000)
            planning.cancel()
            await asyncio.gather(planning, return_exceptions=True)

    if schedule is None:
        run.metrics.preflight["plannerFallback"] = 1
        actions: tuple[Action, ...] = (*operations, Action.DELIVER)
        yield protocol.status(protocol.Step.SELF_CHECK, "Piano cloud non disponibile. Proseguo sul server privato")
    else:
        actions = schedule.actions
        provider = {"claude": "Claude", "codex": "Codex", "gemini": "Gemini"}[settings.planner_provider]
        yield protocol.status(protocol.Step.SELF_CHECK, f"Piano ricevuto da {provider}. Esecuzione sul server privato")
    if run.plan.edit_target:
        yield protocol.status(protocol.Step.SELF_CHECK, "Piano pronto. Preparo le modifiche al documento")
    elif verification_request(run.plan.request):
        yield protocol.status(protocol.Step.SELF_CHECK, "Controllo la richiesta sul testo disponibile")
    elif schedule is not None:
        yield {"type": "planner_cover", "text": schedule.cover}
    for action in actions[:-1]:
        if action in operations:
            async with aclosing(operations[action](run)) as events:
                async for event in events:
                    yield event
            continue
        instruction = WORK[action] + " Scrivi una nota di lavoro privata e concisa, usando solo le evidenze disponibili."
        messages = [*run.state.messages[:-1], {**run.state.messages[-1],
                    "content": run.state.messages[-1]["content"] + "\n\n" + instruction}]
        note = None
        try:
            async with aclosing(scheduler.structured(messages, NOTE_SCHEMA, 512, run.metrics,
                                                     phase=Phase.PREPARATION, key=run.plan.session_id)) as events:
                async for event in events:
                    if event.get("type") == "json":
                        note = event["data"].get("note") if isinstance(event["data"], dict) else None
                    else:
                        yield event
        except StructuredOutputError:
            pass
        # A note that reports work as done (edited, created, ready) is a receipt the tools never gave: read back, it
        # stands in for the work. One that says what the tools cannot do keeps them from being tried.
        if (not isinstance(note, str) or not note.strip() or len(note) > 1500 or work_claims(note)
                or tool_claims(note)):
            metrics = run.metrics.preflight
            metrics["discardedWorkNotes"] = metrics.get("discardedWorkNotes", 0) + 1
            continue
        run.state.put_in_request("Appunti di lavoro da verificare sui materiali (" + action.value + "):\n" + note,
                                 run.state.messages[-1]["content"])
