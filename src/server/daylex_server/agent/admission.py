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
from ..tools import EXPORT_FORMATS, INLINE_HIGHLIGHT, WRITES_TEXT, app_features, offered
from . import articles, critique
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
from .playbooks import PARERE, PRECEDENT, PRECEDENT_WRITING, Playbook, named, request_text
from .playbooks import select as select_playbooks
from .recipes import Brief
from .runstate import Plan, uses
from .scope import Resolution
from .web_search import search_description
from .workflow import read_only

PASSAGES_OMITTED = ("[passi già letti e omessi per spazio: se ti serve un fatto preciso rileggilo con "
                    "cerca_negli_allegati o leggi_allegato]")
SOURCES_OMITTED = "[fonti già fornite e omesse per spazio: cita solo norme che hai già usato]"
DEGRADED = {"sources": "le fonti verificate non sono disponibili: controlla le norme citate",
            "precedents": "le sentenze allegate non sono state lette come precedenti",
            "case_file": "gli allegati del fascicolo non sono stati letti: la risposta non li considera"}
WRITE_ROOM_TOKENS = 1500
SHORT_STEP_TOKENS = 2560
MIN_STEP_TOKENS = 1536
CHARS_PER_TOKEN = 4
CASE_FLOOR_FIRST = 3000
DOCUMENT_FLOOR = 2000
CASE_FLOOR_LAST = 1200
PRECEDENT_BONUS_CHARS = 1500
# The case file of a task Claude gave (rfc/115): the documents it names whole up to this, so the 9B reads them in its
# request instead of a page at a time; a slot of 64k tokens still has room for the work (_give_way halves it if not).
BRIEF_CASE_BUDGET = 48000
LONG_REQUEST_CHARS = 600
CAPACITY_NOTE = "La richiesta è troppo ampia. Indica il punto prioritario e seleziona i documenti necessari."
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
    reading: bool
    # The features the run's app declares: the tools it is offered, and counted.
    app: frozenset[str]
    doc: Any
    document: dict[str, Any] | None
    page_count: int
    current_page: int | None
    attachments: list[tuple[str, str]]
    said: list[str]
    conversation: str
    new: set[str]
    cited: dict[int, str]
    playbooks: list[Playbook]
    guides: list[str]
    today: str
    critique: str
    history: list[dict[str, str]]
    previous_reply: str
    doc_budget: int
    case_budget: int
    fascicolo: str = ""
    passages: str = ""
    evidence: str = ""
    notices: str = ""
    sources: str = ""
    cards: list[dict[str, Any]] = field(default_factory=list)
    conflicts: tuple[SourceConflict, ...] = ()
    topic: str = ""
    resolution: Resolution | None = None
    brief: Brief | None = None
    trimmed: list[str] = field(default_factory=list)
    degraded: list[str] = field(default_factory=list)


def _lacks(degraded: list[str] | None, key: str) -> None:
    """Notes that the run goes on without `key` (once): the user is told, the run log keeps the name."""
    if degraded is not None and key not in degraded:
        degraded.append(key)


def reading_lane(settings: Settings, request: dict[str, Any], *, stored_material: bool = False) -> bool:
    """A turn that only reads and explains: its own system prompt and tools. A task Claude gave the 9B is one when
    its kind is to read (recipes.Task), whatever its words."""
    if (task := request.get("_task")) is not None:
        return task == "read"
    material = stored_material or request.get("document") is not None or bool(request.get("attachments"))
    return settings.reading_workflow and read_only(request["prompt"], document_questions=material)


def kept_history(settings: Settings, request: dict[str, Any]) -> list[dict[str, str]]:
    """The conversation as a run's first request carries it, before any trimming to fit."""
    return trim_history(request.get("history", []), settings.history_budget_chars, settings.stable_history)


def opening(settings: Settings, request: dict[str, Any], *, stored_material: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """What a run's first request starts with - its lane's system prompt and the history as kept - and its tools:
    the beginning the intake filter shares with it (rfc/046 B2b)."""
    reading = reading_lane(settings, request, stored_material=stored_material)
    system = READ_SYSTEM_PROMPT if reading else SYSTEM_PROMPT
    return ([{"role": "system", "content": system}, *kept_history(settings, request)],
            offered(reading, settings, app_features(request)))


class Admission:
    def __init__(self, settings: Settings, llm: LlmClient, library: Library, store: Store,
                 today: Callable[[], str] = terms.today) -> None:
        self.settings = settings
        self.llm = llm
        self.library = library
        self.store = store
        self.today = today
        self._fixed_tokens: dict[tuple[bool, frozenset[str]], int] = {}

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

    async def count(self, messages: list[dict[str, Any]], app: frozenset[str]) -> int:
        """The prompt tokens of `messages` in the run of an app declaring `app`: with the tools that run is offered."""
        reading = bool(messages and messages[0].get("content") == READ_SYSTEM_PROMPT)
        tools = json.dumps(offered(reading, self.settings, app))
        canonical = READ_SYSTEM_PROMPT if reading else SYSTEM_PROMPT
        actual = messages[0].get("content") if messages and messages[0].get("role") == "system" else None
        if (reading, app) not in self._fixed_tokens:
            fixed = await self._tokens([READ_SYSTEM_PROMPT if reading else SYSTEM_PROMPT, tools])
            self._fixed_tokens[reading, app] = int(fixed * TOOLS_TEMPLATE_FACTOR)
        fixed = self._fixed_tokens[reading, app]
        if actual != canonical:
            fixed = int(await self._tokens([actual or "", tools])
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
        # A task Claude gave (rfc/115) is read by its recipe and Claude's own words, never by the skeleton around them.
        work: Brief | None = request.get("_brief")
        words = str(request.get("_topic") or prompt) if work is not None else prompt
        said = [str(t.get("text", "")) for t in request.get("history", []) if t.get("role") == "user"]
        conversation = "\n".join([*said, words])
        topic = "\n".join([words, *(text for _, text in resolution.recalled)]) if resolution else words
        degraded: list[str] = []
        cited = await asyncio.to_thread(self._precedents, session_id, conversation, degraded)
        title = str((doc.get("metadata") or {}).get("title", "")) if document is not None else ""
        if work is not None:
            playbooks = named(work.recipe.playbooks, topic)
        else:
            playbooks = [] if router.document_only(prompt) else select_playbooks(topic, title)
        if cited and not uses(playbooks, PRECEDENT):
            playbooks.append(PRECEDENT)
        if document is None:
            critique_text = ""
        elif work is not None:
            critique_text = topic if work.recipe.critique else ""
        else:
            critique_text = critique.critique_of(prompt, said)
        guides = [p.guide for p in playbooks]
        if INLINE_HIGHLIGHT in app_features(request):
            # Only for a conversation that asks for marks: shown to every request, its ==__(appunto)__== was copied
            # around a note asked plain (q8_hard urbanistica-appunto_nuovo on src27).
            if critique.asks_marks(conversation):
                guides.append("Per evidenziare un passo usa replace_text sulla pagina interessata: "
                              "racchiudi soltanto le parole richieste in ==...==; per evidenziare e sottolineare "
                              "insieme usa ==__(appunto)__==. Conserva parentesi e testo circostante.")
            guides.append("Gli allegati sono consultabili; solo il documento aperto è modificabile.")
        guides.append("Stato ricerca esterna: " + search_description(
            self.settings.web_search_provider, self.settings.brave_search_api_key))
        if uses(playbooks, PRECEDENT) and not critique_text:
            guides.append(PRECEDENT_WRITING)
        draft = _Draft(
            session_id=session_id, prompt=prompt, reading=False,
            app=app_features(request), doc=doc, document=document,
            page_count=len(doc.get("pages") or []) if document is not None else 0,
            current_page=request.get("currentPage"),
            attachments=[(a["name"], a["mimeType"]) for a in request.get("attachments", [])],
            said=said, conversation=conversation, new={a["name"] for a in request.get("attachments", [])},
            cited=cited, playbooks=playbooks, guides=guides, today=self.today(), critique=critique_text,
            history=kept_history(self.settings, request),
            previous_reply=last_reply(request.get("history", [])) if self.settings.stable_history else "",
            doc_budget=self.settings.document_budget_chars,
            case_budget=(BRIEF_CASE_BUDGET if work is not None else CONTEXT_BUDGET)
            + (PRECEDENT_BONUS_CHARS if cited else 0), degraded=degraded,
            topic=topic, resolution=resolution, brief=work)
        draft.fascicolo, draft.passages, draft.evidence, draft.notices = await asyncio.to_thread(
            self._case_file, session_id, topic, draft.new, draft.case_budget, cited, draft.degraded, work)
        draft.reading = reading_lane(self.settings, request, stored_material=bool(draft.fascicolo))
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
        if work is None or work.norms:
            draft.sources = await self._sources(words, doc, playbooks, draft.passages, draft.notices, conversation,
                                                draft.degraded, draft.today, law=work is not None)
        else:
            draft.sources = router.calculations(words, draft.notices, draft.passages, conversation, draft.today)
        return draft

    async def _assemble(self, draft: _Draft) -> tuple[list[dict[str, Any]], int]:
        """The run's first request as the draft stands, and what it costs in tokens."""
        # Resolve an implicit follow-up only from turns the intake actually linked, and only when the request names
        # no article of its own, by number or by the subject of its heading.
        focus = draft.topic if draft.brief is not None else draft.prompt
        if (draft.resolution and draft.resolution.recalled and not articles.ARTICLE.search(focus)
                and not articles.designated(focus, articles.headings(draft.document))):
            focus = max(draft.resolution.recalled, key=lambda turn: turn[0])[1]
        compact = compact_document(draft.doc, draft.doc_budget, request=focus, focus_page=draft.current_page)
        resolved = resolved_request(draft.resolution.recalled) if draft.resolution else ""
        message = user_message(draft.prompt, compact, draft.page_count, draft.current_page, draft.attachments,
                               draft.guides, draft.today, draft.sources, draft.fascicolo, resolved,
                               draft.previous_reply)
        system = READ_SYSTEM_PROMPT if draft.reading else SYSTEM_PROMPT
        messages = [{"role": "system", "content": system}, *draft.history, {"role": "user", "content": message}]
        return messages, await self.count(messages, draft.app)

    async def _give_way(self, draft: _Draft) -> bool:
        """Takes one more thing out of a request that does not fit, False when nothing is left to take."""
        if draft.sources:
            draft.sources = ""
            draft.trimmed.append("sources")
        elif draft.history:
            draft.history = drop_oldest_exchange(draft.history)
            draft.trimmed.append("history")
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
            self._case_file, draft.session_id, draft.topic, draft.new, draft.case_budget, draft.cited, draft.degraded,
            draft.brief)
        draft.trimmed.append("attachments")

    async def _plan(self, draft: _Draft, messages: list[dict[str, Any]], tokens: int, request: dict[str, Any]) -> Plan:
        work = draft.brief
        prompt = draft.topic if work is not None else draft.prompt
        conversation, notices = draft.conversation, draft.notices
        facts = "\n".join(p for p in (prompt, terms.computed(prompt, notices, draft.today)) if p)
        asked = request_text(prompt)
        cards = draft.cards or (await asyncio.to_thread(self.store.cards, draft.session_id) if draft.fascicolo else [])
        return Plan(
            session_id=draft.session_id, history=draft.history, messages=messages, prompt_tokens=tokens,
            reading=draft.reading, app=draft.app,
            trimmed=draft.trimmed, degraded=tuple(draft.degraded), playbooks=draft.playbooks, prompt=facts,
            request=prompt, document=draft.document,
            today=draft.today, sources=draft.sources,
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
            export_formats=frozenset(request.get("exportFormats") or ()) & frozenset(EXPORT_FORMATS),
            anchors=opposed(prompt, draft.playbooks, [c for c in cards if c["index"] not in draft.cited]),
            internal=frozenset(c["index"] for c in cards if c["kind"] == INTERNAL),
            ocr_docs=ocr_documents(cards),
            source_conflicts=len(draft.conflicts),
            aliases=await asyncio.to_thread(self.store.aliases, draft.session_id) if draft.fascicolo else {},
            precedents=draft.cited, conversation=conversation, critique=draft.critique, brief=work,
            analysis=(work.recipe.analysis and bool(draft.fascicolo) if work is not None else
                      not draft.playbooks and not draft.critique and analysis.wants_analysis(prompt)
                      and bool(draft.fascicolo or len(prompt) > LONG_REQUEST_CHARS)))

    async def _sources(self, prompt: str, doc: Any, playbooks: list[Playbook], passages: str = "",
                       notices: str = "", conversation: str = "", degraded: list[str] | None = None,
                       today: str = "", law: bool = False) -> str:
        """The router: verified sources for this request, chosen without spending a model call."""
        try:
            document_text = text_of(doc) if isinstance(doc, dict) else ""
            return await asyncio.to_thread(
                router.sources_for, self.library, prompt, f"{document_text}\n{passages}".strip(),
                [a for p in playbooks for a in p.anchors], parere=uses(playbooks, PARERE),
                notices=notices, attachments=passages, conversation=conversation, today=today, law=law)
        except Exception:
            logging.getLogger(__name__).exception("verified sources unavailable for this request")
            _lacks(degraded, "sources")
            return ""

    def _precedents(self, session_id: str, conversation: str, degraded: list[str] | None = None) -> dict[int, str]:
        """The attached decisions of another trial the user treats as case law (precedents.py)."""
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
            logging.getLogger(__name__).exception("precedents of session %s unreadable", session_id)
            _lacks(degraded, "precedents")
            return {}

    def _case_file(self, session_id: str, prompt: str, new: set[str], budget: int,
                   cited: dict[int, str] | None = None, degraded: list[str] | None = None,
                   work: Brief | None = None) -> tuple[str, str, str, str]:
        """The FASCICOLO block, the passages it quotes, the full text for the checks and the text of the attached
        decrees and relate (where the notification date is), each "" when there is none. A task's documents come
        whole as far as the budget goes."""
        try:
            block, passages = (self.store.context(session_id, prompt, new, budget, cited, whole=budget,
                                                  only=work.documents()) if work is not None
                               else self.store.context(session_id, prompt, new, budget, cited))
            if not block:
                return "", "", "", ""
            return (block, passages, passages,
                    self.store.text_of_kinds(session_id, NOTICE_KINDS))
        except Exception:
            logging.getLogger(__name__).exception("case file of session %s unreadable", session_id)
            _lacks(degraded, "case_file")
            return "", "", "", ""

    async def fit(self, messages: list[dict[str, Any]], sources: str = "", passages: str = "",
                  matrix_note: str = "", history: Sequence[dict[str, Any]] = (), *, app: frozenset[str]) -> int:
        """Keeps a run inside its slot: the attachments' raw passages leave first (the tools fetch any page
        again), then the matrix of a precedent (the checks keep their copy), older tool results shrink to their
        summary, the older exchanges of the conversation leave, refused drafts shrink to a stub, the verified
        sources already used leave the request (the citation audit keeps its own copy) and, last, the exchange just
        before the request.

        Returns the tokens the step may write: the whole reserve, or, when the request fills more than its share,
        what the slot has left - a closing reply or a page needs far less than a whole document."""
        reserve = self.settings.max_output_tokens

        async def room() -> int:
            return self.settings.ctx_per_slot - await self.count(messages, app)

        if await room() >= reserve:
            return reserve
        if passages and matrix_note:
            _replace_in_request(messages, passages, PASSAGES_OMITTED)
            if await room() >= reserve:
                return reserve
        if matrix_note:
            _remove_from_request(messages, matrix_note)
            if await room() >= reserve:
                return reserve
        tool_indexes = _tool_indexes(messages)
        for i in tool_indexes[:-1]:
            shrunk = summary_only(messages[i]["content"])
            if shrunk == messages[i]["content"]:
                continue
            messages[i] = {**messages[i], "content": shrunk}
            if await room() >= reserve:
                return reserve
        while drop_history_exchange(messages, history, keep=2):
            if await room() >= reserve:
                return reserve
        if (left := await room()) >= SHORT_STEP_TOKENS:
            return left - STEP_MARGIN_TOKENS
        tool_indexes = _tool_indexes(messages)
        if tool_indexes and await room() < reserve:
            drop_rejected_drafts(messages)
        if tool_indexes and await room() < reserve:
            compact_acknowledged_writes(messages)
        if sources and await room() < reserve:
            _replace_in_request(messages, sources, SOURCES_OMITTED)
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



def compact_acknowledged_writes(messages: list[dict[str, Any]]) -> None:
    """Keep the address and receipt of older confirmed writes; the exact payload stays in RunState.calls."""
    confirmed = {m.get("tool_call_id") for m in messages if m["role"] == "tool"
                 and (tool_header(m.get("content", "")) or {}).get("ok") is True}
    batches = [m for m in messages if m["role"] == "assistant" and m.get("tool_calls")]
    for message in batches[:-1]:
        for call in message["tool_calls"]:
            operation = call["function"]
            raw = operation.get("arguments")
            if (call.get("id") not in confirmed or operation["name"] not in WRITES_TEXT
                    or not isinstance(raw, str) or len(raw) < 700):
                continue
            try:
                args = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(args, dict):
                continue
            address = {k: args[k] for k in ("page", "block") if type(args.get(k)) is int}
            operation["arguments"] = json.dumps({**address, "nota": "modifica confermata; testo disponibile in read_document"})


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
