"""Admission: a run starts only after a preflight proves it can finish.

The model answers its health check and the whole prompt, plus the output reserve, fits one llama-server slot.
Anything that does not fit is trimmed (oldest history first, then the attachments, the document and the sources)
or refused up front with a clear message - never discovered halfway through a stream. During the run `fit` keeps
every later step inside the same slot, in the same spirit.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..casefile import analysis, precedents
from ..casefile.fascicolo import CONTEXT_BUDGET, INTERNAL, NOTICE_KINDS, Store, ocr_documents
from ..casefile.provenance import SourceConflict, consultation_evidence, source_conflicts
from ..casefile.references import citation_map
from ..kit.config import Settings
from ..kit.llm import STEP_MARGIN_TOKENS, TOOLS_TEMPLATE_FACTOR, LlmClient, LlmError, structured_tokens
from ..legal import router, terms
from ..legal.library import Library
from ..tools import offered
from . import critique
from .anchors import opposed
from .checks import text_of
from .context import (
    READ_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    clip,
    compact_document,
    last_reply,
    resolved_request,
    summary_only,
    tool_header,
    trim_history,
    user_message,
)
from .playbooks import PARERE, PRECEDENT, PRECEDENT_WRITING, Playbook, request_text
from .playbooks import select as select_playbooks
from .runstate import Plan, uses
from .scope import Resolution
from .web_search import search_description
from .workflow import read_only

PASSAGES_OMITTED = ("[passi già letti e omessi per spazio: se ti serve un fatto preciso rileggilo con "
                    "cerca_negli_allegati o leggi_allegato]")
SOURCES_OMITTED = "[fonti già fornite e omesse per spazio: cita solo norme che hai già usato]"
# What a run can go on without, and what the lawyer is told it lacks (Step.DEGRADED, and the run log by key).
DEGRADED = {"sources": "le fonti verificate non sono disponibili: controlla le norme citate",
            "precedents": "le sentenze allegate non sono state lette come precedenti",
            "case_file": "gli allegati del fascicolo non sono stati letti: la risposta non li considera"}
# Room a run keeps, beside its consultations, for the calls that follow them (searches, edits, short notes).
WRITE_ROOM_TOKENS = 1500
# A later step that cannot have the whole output reserve still runs with this much: a closing reply or one page.
# Down to SHORT_STEP_TOKENS the request loses nothing more for it; below, the sources and the last exchange go
# first. The margin covers the token count's estimate of the tool schemas.
SHORT_STEP_TOKENS = 2560
MIN_STEP_TOKENS = 1536
# Italian legal text, Qwen3.8 tokenizer: 4.0-4.4 characters per token on the case files' pages (2026-10-15).
CHARS_PER_TOKEN = 4
# The template renders the tool schemas a little differently from plain JSON: the fixed prefix counts +10%.
# The attachments' share of the request, in characters, and where each trim stops: the case file is halved down to
# CASE_FLOOR_FIRST before the document is, the document down to DOCUMENT_FLOOR, the case file then to CASE_FLOOR_LAST.
CASE_FLOOR_FIRST = 3000
DOCUMENT_FLOOR = 2000
CASE_FLOOR_LAST = 1200
PRECEDENT_BONUS_CHARS = 1500  # the precedent's map, and passages of its reasons beside those of its facts
# A request longer than this, with no case file, may be a pasted case: the analysis card answers it.
LONG_REQUEST_CHARS = 600
CAPACITY_NOTE = "La richiesta è troppo ampia. Indica il punto prioritario e seleziona i documenti necessari."
# The newest tool result, when the slot is still short, keeps a third of itself and never less than this.
NEWEST_RESULT_MIN_CHARS = 1000
NEWEST_RESULT_DIVISOR = 3


class PreflightError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class _Draft:
    """A request as admission builds it: what it is made of, and what it can still give up to fit the slot."""

    session_id: str
    prompt: str
    doc: Any  # as sent: a document dict, or anything else when the app has none open
    document: dict[str, Any] | None
    page_count: int
    current_page: int | None
    attachments: list[tuple[str, str]]
    said: list[str]  # what the lawyer wrote earlier in this conversation
    conversation: str  # `said` and the request, oldest first
    new: set[str]  # the names this run brought
    cited: dict[int, str]  # the attached decisions of another trial (precedents.py)
    playbooks: list[Playbook]
    guides: list[str]
    today: str
    critique: str
    history: list[dict[str, str]]  # the earlier turns kept; the oldest leave first
    previous_reply: str  # with a stable history, the last reply longer than the history keeps it (rfc/046 B1)
    doc_budget: int  # characters of the document in the message
    case_budget: int  # characters of the case file in the message
    fascicolo: str = ""
    passages: str = ""
    evidence: str = ""
    notices: str = ""
    sources: str = ""
    cards: list[dict[str, Any]] = field(default_factory=list)
    conflicts: tuple[SourceConflict, ...] = ()
    topic: str = ""  # what the case file and the guides are matched on: the request, and how the chat reads it
    resolution: Resolution | None = None  # the request as the conversation makes it read (rfc/043)
    trimmed: list[str] = field(default_factory=list)  # what left the request: "history", "attachments", ...
    degraded: list[str] = field(default_factory=list)  # what could not be read: the DEGRADED keys


def _lacks(degraded: list[str] | None, key: str) -> None:
    """Notes that the run goes on without `key` (once): the lawyer is told, the run log keeps the name."""
    if degraded is not None and key not in degraded:
        degraded.append(key)


def reading_lane(settings: Settings, prompt: str) -> bool:
    """A turn that only reads and explains: its own system prompt and tools."""
    return settings.reading_workflow and read_only(prompt)


def kept_history(settings: Settings, request: dict[str, Any]) -> list[dict[str, str]]:
    """The conversation as a run's first request carries it, before any trimming to fit."""
    return trim_history(request.get("history", []), settings.history_budget_chars, settings.stable_history)


def opening(settings: Settings, request: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """What a run's first request starts with - its lane's system prompt and the history as kept - and its tools:
    the beginning the intake filter shares with it (rfc/046 B2b)."""
    reading = reading_lane(settings, request["prompt"])
    system = READ_SYSTEM_PROMPT if reading else SYSTEM_PROMPT
    return [{"role": "system", "content": system}, *kept_history(settings, request)], offered(reading, settings)


class Admission:
    def __init__(self, settings: Settings, llm: LlmClient, library: Library, store: Store,
                 today: Callable[[], str] = terms.today) -> None:
        self.settings = settings
        self.llm = llm
        self.library = library
        self.store = store
        self.today = today
        self._fixed_tokens: dict[bool, int] = {}

    @property
    def limit(self) -> int:
        return self.settings.ctx_per_slot - self.settings.max_output_tokens

    async def ready(self) -> None:
        if not await self.llm.healthy():
            raise PreflightError(503, "Il servizio si sta avviando o non è disponibile. Riprova tra poco.")

    async def fits_structured(self, messages: list[dict[str, Any]], max_tokens: int,
                              schema: dict[str, Any] | None = None) -> bool:
        """Whether a schema-constrained generation of up to `max_tokens` has its room in a slot."""
        return (await structured_tokens(self.llm, messages, schema or {}) + max_tokens
                <= self.settings.ctx_per_slot - STEP_MARGIN_TOKENS)

    async def count(self, messages: list[dict[str, Any]]) -> int:
        reading = bool(messages and messages[0].get("content") == READ_SYSTEM_PROMPT)
        canonical = READ_SYSTEM_PROMPT if reading else SYSTEM_PROMPT
        actual = messages[0].get("content") if messages and messages[0].get("role") == "system" else None
        if reading not in self._fixed_tokens:
            # System prompt + tool schemas: identical for every request, counted once.
            fixed = await self._tokens([READ_SYSTEM_PROMPT if reading else SYSTEM_PROMPT,
                                        json.dumps(offered(reading, self.settings))])
            self._fixed_tokens[reading] = int(fixed * TOOLS_TEMPLATE_FACTOR)
        fixed = self._fixed_tokens[reading]
        if actual != canonical:
            # Custom systems are never substituted by the general drafting prompt.
            fixed = int(await self._tokens([actual or "", json.dumps(offered(reading, self.settings))])
                        * TOOLS_TEMPLATE_FACTOR)
        texts = []
        for message in messages[1:] if actual is not None else messages:
            text = message.get("content") or ""
            if message.get("tool_calls"):
                text += json.dumps(message["tool_calls"], ensure_ascii=False)
            texts.append(text)
        return fixed + await self._tokens(texts)

    async def _tokens(self, texts: list[str]) -> int:
        try:
            return await self.llm.count_tokens(texts)
        except LlmError as e:
            # The preflight cannot prove the run fits: refused up front like a model still loading, not a 500.
            logging.getLogger(__name__).warning("token count failed: %s", e)
            raise PreflightError(503, "Il servizio non risponde. Riprova tra poco.") from e

    async def prepare(self, request: dict[str, Any], resolution: Resolution | None = None) -> Plan:
        await self.ready()
        draft = await self._draft(request, resolution)
        while True:
            messages, tokens = await self._assemble(draft)
            if tokens <= self.limit:
                return await self._plan(draft, messages, tokens, request)
            if not await self._give_way(draft):
                raise PreflightError(413, CAPACITY_NOTE)

    async def _draft(self, request: dict[str, Any], resolution: Resolution | None = None) -> _Draft:
        """Everything the request is made of, before any trimming."""
        doc = request.get("document")
        document = doc if isinstance(doc, dict) else None
        prompt = request["prompt"]
        session_id = request["sessionId"]
        # What the lawyer wrote in this conversation: "la difesa invocherà la sentenza" may be three turns back.
        said = [str(t.get("text", "")) for t in request.get("history", []) if t.get("role") == "user"]
        conversation = "\n".join([*said, prompt])
        # "mi scrivi il pdf" names nothing to search for: the case file and the guides are matched on the request
        # and on what it means in this chat, never on the reading alone (rfc/043).
        topic = "\n".join([prompt, *(text for _, text in resolution.recalled)]) if resolution else prompt
        degraded: list[str] = []
        cited = await asyncio.to_thread(self._precedents, session_id, conversation, degraded)
        title = str((doc.get("metadata") or {}).get("title", "")) if document is not None else ""
        playbooks = select_playbooks(topic, title)
        if cited and not uses(playbooks, PRECEDENT):
            playbooks.append(PRECEDENT)
        # A critique of the draft is answered by fixing the draft.
        critique_text = critique.critique_of(prompt, said) if document is not None else ""
        guides = [p.guide for p in playbooks]
        guides.append("Stato ricerca esterna: " + search_description(
            self.settings.web_search_provider, self.settings.brave_search_api_key))
        if uses(playbooks, PRECEDENT) and not critique_text:
            guides.append(PRECEDENT_WRITING)
        draft = _Draft(
            session_id=session_id, prompt=prompt, doc=doc, document=document,
            page_count=len(doc.get("pages") or []) if document is not None else 0,
            current_page=request.get("currentPage"),
            attachments=[(a["name"], a["mimeType"]) for a in request.get("attachments", [])],
            said=said, conversation=conversation, new={a["name"] for a in request.get("attachments", [])},
            cited=cited, playbooks=playbooks, guides=guides, today=self.today(), critique=critique_text,
            history=kept_history(self.settings, request),
            previous_reply=last_reply(request.get("history", [])) if self.settings.stable_history else "",
            doc_budget=self.settings.document_budget_chars,
            case_budget=CONTEXT_BUDGET + (PRECEDENT_BONUS_CHARS if cited else 0), degraded=degraded,
            topic=topic, resolution=resolution)
        draft.fascicolo, draft.passages, draft.evidence, draft.notices = await asyncio.to_thread(
            self._case_file, session_id, topic, draft.new, draft.case_budget, cited, draft.degraded)
        if draft.passages:
            draft.cards = await asyncio.to_thread(self.store.cards, session_id)
            numbers = {card["index"]: card["name"] for card in draft.cards}
            draft.guides.append(citation_map(numbers))
            internal = frozenset(card["index"] for card in draft.cards if card["kind"] == INTERNAL)
            passages = consultation_evidence(draft.passages, numbers, internal, cited,
                                             attachment=True, ocr=ocr_documents(draft.cards), scope=session_id,
                                             source_ids={c["name"]: c["sourceId"] for c in draft.cards if "sourceId" in c})
            draft.conflicts = source_conflicts(passages, limit=2)
            if draft.conflicts:
                label = ("POSSIBILI CONTRASTI DA VERIFICARE NEL FASCICOLO" if any(
                    source.uncertain for conflict in draft.conflicts for source in conflict.sources)
                    else "CONTRASTI ESPLICITI NEL FASCICOLO")
                draft.guides.append(label + ": " + " | ".join(
                    conflict.note() for conflict in draft.conflicts) +
                    ". Attribuisci le due versioni ai rispettivi documenti; non scegliere senza un criterio probatorio.")
        # The norms the attachments argue on (the other side's "art. 1667 c.c.") are looked up too, and the
        # deadline runs from the notification date on the attached relata.
        draft.sources = await self._sources(prompt, doc, playbooks, draft.passages, draft.notices, conversation,
                                            draft.degraded, draft.today)
        return draft

    async def _assemble(self, draft: _Draft) -> tuple[list[dict[str, Any]], int]:
        """The run's first request as the draft stands, and what it costs in tokens."""
        compact = compact_document(draft.doc, draft.doc_budget)
        resolved = resolved_request(draft.resolution.recalled) if draft.resolution else ""
        message = user_message(draft.prompt, compact, draft.page_count, draft.current_page, draft.attachments,
                               draft.guides, draft.today, draft.sources, draft.fascicolo, resolved,
                               draft.previous_reply)
        system = READ_SYSTEM_PROMPT if reading_lane(self.settings, draft.prompt) else SYSTEM_PROMPT
        messages = [{"role": "system", "content": system}, *draft.history, {"role": "user", "content": message}]
        return messages, await self.count(messages)

    async def _give_way(self, draft: _Draft) -> bool:
        """Takes one more thing out of a request that does not fit, False when nothing is left to take."""
        if draft.sources:
            # Law can be looked up by exact citation; the lawyer's task and case passages cannot
            # be replaced with generic lexical matches just to fill the context.
            draft.sources = ""
            draft.trimmed.append("sources")
        elif draft.history:
            draft.history = drop_oldest_exchange(draft.history)
            draft.trimmed.append("history")
        # The attachments are what the request is about: they give way after the history, a little at a time.
        elif draft.fascicolo and draft.case_budget > CASE_FLOOR_FIRST:
            await self._halve_case_file(draft)
        elif draft.document is not None and draft.doc_budget > DOCUMENT_FLOOR:
            draft.doc_budget //= 2
            draft.trimmed.append("document")
        elif draft.fascicolo and draft.case_budget > CASE_FLOOR_LAST:
            await self._halve_case_file(draft)
        else:
            return False
        return True

    async def _halve_case_file(self, draft: _Draft) -> None:
        draft.case_budget //= 2
        draft.fascicolo, draft.passages, *_ = await asyncio.to_thread(
            self._case_file, draft.session_id, draft.topic, draft.new, draft.case_budget, draft.cited, draft.degraded)
        draft.trimmed.append("attachments")

    async def _plan(self, draft: _Draft, messages: list[dict[str, Any]], tokens: int, request: dict[str, Any]) -> Plan:
        prompt, conversation, notices = draft.prompt, draft.conversation, draft.notices
        # A conditional calculation is shown with its assumptions; it is not a verified case fact.
        facts = "\n".join(p for p in (prompt, terms.computed(prompt, notices, draft.today)) if p)
        asked = request_text(prompt)
        cards = draft.cards or (await asyncio.to_thread(self.store.cards, draft.session_id) if draft.fascicolo else [])
        return Plan(
            session_id=draft.session_id, history=draft.history, messages=messages, prompt_tokens=tokens,
            reading=reading_lane(self.settings, draft.prompt),
            trimmed=draft.trimmed, degraded=tuple(draft.degraded), playbooks=draft.playbooks, prompt=facts,
            request=prompt, document=draft.document,
            today=draft.today, sources=draft.sources,
            # A default/conditional calculation is not a verified fact that can veto the lawyer's edits.
            deadlines=(),
            asked=None if asked == prompt else asked, evidence=draft.evidence, passages=draft.passages,
            case_evidence=("\n".join(e.text for e in consultation_evidence(
                draft.passages, {c["index"]: c["name"] for c in cards}, frozenset(), draft.cited, attachment=True,
                scope=draft.session_id, source_ids={c["name"]: c["sourceId"] for c in cards if "sourceId" in c})
                if e.document not in draft.cited) if draft.cited else draft.evidence),
            doc_names={c["index"]: c["name"] for c in cards},
            source_ids={c["name"]: c["sourceId"] for c in cards if "sourceId" in c},
            source_units={c["name"]: c.get("coverage", {}).get("unit", "page") for c in cards},
            source_links_version=request.get("sourceLinksVersion", 0),
            # A precedent of another trial is never the decision this atto challenges.
            anchors=opposed(prompt, draft.playbooks, [c for c in cards if c["index"] not in draft.cited]),
            internal=frozenset(c["index"] for c in cards if c["kind"] == INTERNAL),
            ocr_docs=ocr_documents(cards),
            source_conflicts=len(draft.conflicts),
            aliases=await asyncio.to_thread(self.store.aliases, draft.session_id) if draft.fascicolo else {},
            precedents=draft.cited, conversation=conversation, critique=draft.critique,
            # Only as a question on the case: "scrivi l'atto sulla base dei collegamenti" is an atto.
            # A critique of the draft is answered by fixing the draft, not by a new analysis.
            analysis=(not draft.playbooks and not draft.critique and analysis.wants_analysis(prompt)
                      and bool(draft.fascicolo or len(prompt) > LONG_REQUEST_CHARS)))

    async def _sources(self, prompt: str, doc: Any, playbooks: list[Playbook], passages: str = "",
                       notices: str = "", conversation: str = "", degraded: list[str] | None = None,
                       today: str = "") -> str:
        """The router: verified sources for this request, chosen without spending a model call."""
        try:
            document_text = text_of(doc) if isinstance(doc, dict) else ""
            return await asyncio.to_thread(
                router.sources_for, self.library, prompt, f"{document_text}\n{passages}".strip(),
                [a for p in playbooks for a in p.anchors], parere=uses(playbooks, PARERE),
                notices=notices, attachments=passages, conversation=conversation, today=today)
        except Exception:
            # A broken library must never block a run...
            # ...but it must show: without this block the model answers with no verified sources at all.
            logging.getLogger(__name__).exception("verified sources unavailable for this request")
            _lacks(degraded, "sources")
            return ""

    def _precedents(self, session_id: str, conversation: str, degraded: list[str] | None = None) -> dict[int, str]:
        """The attached decisions of another trial the lawyer treats as case law (precedents.py)."""
        try:
            cards = self.store.cards(session_id)
            if not cards:
                return {}
            for i, card in enumerate(cards, 1):
                card.setdefault("index", i)
            texts: dict[int, str] = {}
            texts = self.store.document_heads(session_id, conversation)
            return precedents.find(conversation, cards, texts)
        except Exception:
            # An unreadable case file costs the precedent checks, never the run.
            logging.getLogger(__name__).exception("precedents of session %s unreadable", session_id)
            _lacks(degraded, "precedents")
            return {}

    def _case_file(self, session_id: str, prompt: str, new: set[str], budget: int,
                   cited: dict[int, str] | None = None,
                   degraded: list[str] | None = None) -> tuple[str, str, str, str]:
        """The FASCICOLO block, the passages it quotes, the full text for the checks and the text of the attached
        decrees and relate (where the notification date is), each "" when there is none."""
        try:
            block, passages = self.store.context(session_id, prompt, new, budget, cited)
            if not block:
                return "", "", "", ""
            return (block, passages, passages,
                    self.store.text_of_kinds(session_id, NOTICE_KINDS))
        except Exception:
            # An unreadable case file must never block a run...
            # ...but it must show: the model then answers as if nothing was attached.
            logging.getLogger(__name__).exception("case file of session %s unreadable", session_id)
            _lacks(degraded, "case_file")
            return "", "", "", ""

    async def fit(self, messages: list[dict[str, Any]], sources: str = "", passages: str = "",
                  matrix_note: str = "", history: Sequence[dict[str, Any]] = ()) -> int:
        """Keeps a run inside its slot: the attachments' raw passages leave first (the tools fetch any page
        again), then the matrix of a precedent (the checks keep their copy), older tool results shrink to their
        summary, the older exchanges of the conversation leave, refused drafts shrink to a stub, the verified
        sources already used leave the request (the citation audit keeps its own copy) and, last, the exchange just
        before the request.

        Returns the tokens the step may write: the whole reserve, or, when the request fills more than its share,
        what the slot has left - a closing reply or a page needs far less than a whole document."""
        reserve = self.settings.max_output_tokens

        async def room() -> int:
            return self.settings.ctx_per_slot - await self.count(messages)

        if await room() >= reserve:
            return reserve
        # The matrix says, checked on the pages, who decides what and on which data: worth more than raw passages.
        if passages and matrix_note:
            _replace_in_request(messages, passages, PASSAGES_OMITTED)
            if await room() >= reserve:
                return reserve
        if matrix_note:
            _remove_from_request(messages, matrix_note)
            if await room() >= reserve:
                return reserve
        tool_indexes = _tool_indexes(messages)
        # Oldest first, only as far as needed: what the model read last is what it is about to use.
        for i in tool_indexes[:-1]:
            shrunk = summary_only(messages[i]["content"])
            if shrunk == messages[i]["content"]:
                continue
            messages[i] = {**messages[i], "content": shrunk}
            if await room() >= reserve:
                return reserve
        # The exchange just before the request stays: "punto 1" points into it.
        while drop_history_exchange(messages, history, keep=2):
            if await room() >= reserve:
                return reserve
        # A shorter reserve costs less than the sources or the exchange "punto 1" points into.
        if (left := await room()) >= SHORT_STEP_TOKENS:
            return left - STEP_MARGIN_TOKENS
        tool_indexes = _tool_indexes(messages)  # moved up with the history
        if tool_indexes and await room() < reserve:
            drop_rejected_drafts(messages)
        if sources and await room() < reserve:
            _replace_in_request(messages, sources, SOURCES_OMITTED)
        # The attachments' passages, already read: the cards stay, and the tools fetch any page again.
        if passages and await room() < reserve:
            _replace_in_request(messages, passages, PASSAGES_OMITTED)
        if tool_indexes and await room() < reserve:
            newest = messages[tool_indexes[-1]]
            newest["content"] = clip(newest["content"],
                                 max(NEWEST_RESULT_MIN_CHARS, len(newest["content"]) // NEWEST_RESULT_DIVISOR))
        if tool_indexes and await room() < reserve:
            drop_rejected_drafts(messages, newest_too=True)
        if (left := await room()) >= MIN_STEP_TOKENS:
            return min(reserve, left - STEP_MARGIN_TOKENS)
        drop_history_exchange(messages, history, keep=0)
        if (left := await room()) >= MIN_STEP_TOKENS:
            return min(reserve, left - STEP_MARGIN_TOKENS)
        # Which message filled the slot: the run log has only the totals.
        sizes = [f"{m['role']}:{len(m.get('content') or '')}c/"
                 f"{await self._tokens([m.get('content') or ''])}t"
                 + (f"+{len(m['tool_calls'])}calls" if m.get("tool_calls") else "") for m in messages[1:]]
        logging.getLogger(__name__).warning("slot full: fixed %st, limit %st, %s", self._fixed_tokens,
                                            self.limit, " ".join(sizes))
        raise PreflightError(413, CAPACITY_NOTE)


def _tool_indexes(messages: list[dict[str, Any]]) -> list[int]:
    return [i for i, m in enumerate(messages) if m["role"] == "tool"]


def _remove_from_request(messages: list[dict[str, Any]], text: str) -> None:
    """`text` out of the request, with the blank line that follows it."""
    for i, m in enumerate(messages):
        if m["role"] == "user" and text in (m.get("content") or ""):
            messages[i] = {**m, "content": m["content"].replace(f"{text}\n\n", "").replace(text, "")}


def _replace_in_request(messages: list[dict[str, Any]], text: str, stub: str) -> None:
    for i, m in enumerate(messages):
        if m["role"] == "user" and text in (m.get("content") or ""):
            messages[i] = {**m, "content": m["content"].replace(text, stub)}


def drop_history_exchange(messages: list[dict[str, Any]], history: Sequence[dict[str, Any]], keep: int) -> bool:
    """Takes the oldest exchange of the conversation (a user turn and the reply) out of the run's messages, as long
    as more than `keep` of its turns are left. The history's turns are the plan's own objects: they are found by
    identity, whatever the run appended after them."""
    turns = {id(t) for t in history}
    indexes = [i for i, m in enumerate(messages) if id(m) in turns]
    if len(indexes) <= keep:
        return False
    for i in reversed(indexes[:2]):
        del messages[i]
    return True


def drop_oldest_exchange(history: list[dict[str, str]]) -> list[dict[str, str]]:
    rest = history[1:]
    while rest and rest[0]["role"] != "user":
        rest = rest[1:]
    return rest


def drop_rejected_drafts(messages: list[dict[str, Any]], newest_too: bool = False) -> None:
    """A draft sent back by the checks stays in the context with the whole document as its arguments; after two
    or three of them a long atto no longer fits. All but the newest assistant message (all of them, as a last
    resort) keep only a stub of the calls that were refused - the refusal, in the tool result, says what to fix."""
    refused = {m.get("tool_call_id") for m in messages
               if m["role"] == "tool" and (tool_header(m["content"]) or {}).get("ok") is False}
    assistants = [i for i, m in enumerate(messages) if m["role"] == "assistant" and m.get("tool_calls")]
    for i in assistants if newest_too else assistants[:-1]:
        calls = messages[i]["tool_calls"]
        if any(c["id"] in refused for c in calls):
            messages[i] = {**messages[i], "tool_calls": [
                {**c, "function": {**c["function"], "arguments": json.dumps({"bozza": "respinta, omessa"})}}
                if c["id"] in refused else c for c in calls]}
