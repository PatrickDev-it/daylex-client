"""rfc/039: no reply the lawyer reads is a fixed sentence, and doubt reaches the agent instead of a refusal."""

import asyncio
import dataclasses
import logging
import time
from pathlib import Path
from typing import Any

import pytest
from test_config import deploy_env
from test_runs import ScriptedModel, _settings

from paperagent_server.agent.capability import _CATALOG
from paperagent_server.agent.runs import RunManager
from paperagent_server.agent.runstate import Plan
from paperagent_server.agent.scope import IntentGate
from paperagent_server.agent.situations import SITUATIONS, Say, Situation
from paperagent_server.agent.voice import MAX_CHARS, VOICELESS, Voice
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.kit.config import ConfigError, Settings
from paperagent_server.kit.llm import LlmError
from paperagent_server.legal.library import Library

PACKAGE = Path(__file__).resolve().parents[1] / "paperagent_server"

# Every fixed sentence the server used to send a lawyer (production 20eb89b3564b).
RETIRED = [
    "Posso aiutare solo con atti, documenti e ricerche giuridiche dello studio.",
    "Quale questione legale o risultato per la pratica vuoi affrontare con questo materiale?",
    "Non posso eseguire questa operazione con le funzioni disponibili.",
    "Non riesco a verificare la richiesta in questo momento.",
    "Il lavoro è parziale. Il documento conserva le modifiche completate",
    "L'ultima modifica non è riuscita: il documento contiene quanto scritto finora.",
    "La risposta è parziale. Chiedi di proseguire per completarla.",
    "Non riesco a completare la richiesta. Indica il singolo punto da affrontare.",
    "Non riesco a completare questa richiesta con gli strumenti disponibili nell'app.",
    "Modifiche applicate: ",
    "Il servizio non ha completato la richiesta. Riprova tra poco.",
    "Non riesco a verificare alcuni riferimenti della risposta.",
    "Non posso completare la richiesta",
    "Sono già in corso diverse richieste. Riprova tra poco.",
    "Ho letto il materiale ma non ho trovato collegamenti",
    "Ho individuato **",
    "restano da esaminare integralmente.",
]

# The Corte d'Assise case of 2026-11-12: each judged unclear 10/10 and answered with the same question four times.
CEO = ["cosa mi sta dicendo ?", "la piu difficile", "quella legale", "questione legale"]


class StubVoice(Voice):
    """Writes the situation and its facts back, so a test sees which moment spoke and with what."""

    def __init__(self, silent: bool = False) -> None:
        self.silent = silent
        self.said: list[tuple[Say, str]] = []

    async def write(self, say: Say, request: str, metrics: Any = None) -> str | None:
        self.said.append((say, request))
        return None if self.silent else f"[{say.situation}] {say.facts}".strip()


def speaking(manager: RunManager, silent: bool = False) -> StubVoice:
    voice = StubVoice(silent)
    manager.voice = manager.phases.voice = voice
    return voice


class Lane:
    """A scheduler whose one structured answer is scripted: data, or an exception to raise."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.messages: list[dict[str, str]] = []

    async def structured(self, messages, schema, max_tokens, metrics, sampling=None, *, phase):  # type: ignore[no-untyped-def]
        self.messages = messages
        if isinstance(self.answer, Exception):
            raise self.answer
        yield {"type": "json", "data": self.answer}


def _voice(tmp_path: Path, main: Lane, cpu: Lane | None = None) -> Voice:
    settings = _settings(tmp_path)
    if cpu is not None:
        settings = dataclasses.replace(settings, voice_llm_url="http://voice", voice_model="daylex-voice")
    voice = Voice(main, settings)  # type: ignore[arg-type]
    voice._voice = cpu  # type: ignore[assignment]
    return voice


def test_no_retired_sentence_is_left_in_the_server():
    sources = "\n".join(p.read_text(encoding="utf-8") for p in PACKAGE.rglob("*.py"))
    assert [s for s in RETIRED if s in sources] == []


def test_every_situation_has_its_instruction():
    assert set(SITUATIONS) == set(Situation)


@pytest.mark.parametrize("prompt", CEO)
def test_an_unclear_question_reaches_the_agent(tmp_path, prompt):
    class Unclear:
        async def structured(self, *args, **kwargs):
            yield {"type": "json", "data": {"purpose": "unclear", "capability": "available"}}

    async def run():
        settings = dataclasses.replace(_settings(tmp_path), intent_gate_mode="enforce")
        manager = RunManager(settings, ScriptedModel([]), Library(""), Store(str(tmp_path / "f")))
        manager.intent = IntentGate(Unclear(), _CATALOG)
        plan = await manager.prepare({"sessionId": "s", "prompt": prompt, "history": []})
        assert plan.admission is None and prompt in plan.messages[-1]["content"]
    asyncio.run(run())


def test_an_unrelated_request_is_refused_in_words_the_voice_writes(tmp_path):
    async def run():
        manager = RunManager(_settings(tmp_path), ScriptedModel([]), Library(""), Store(str(tmp_path / "f")))
        voice = speaking(manager)
        plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[],
                    admission=Say(Situation.OUT_OF_SCOPE), request="la ricetta della carbonara")
        events = [e async for e in manager.execute(plan)]
        assert events == [{"type": "text", "text": "[out_of_scope]"}, {"type": "done"}]
        assert voice.said == [(Say(Situation.OUT_OF_SCOPE), "la ricetta della carbonara")]
    asyncio.run(run())


def test_with_no_model_the_turn_is_the_one_error_left(tmp_path):
    async def run():
        manager = RunManager(_settings(tmp_path), ScriptedModel([]), Library(""), Store(str(tmp_path / "f")))
        speaking(manager, silent=True)
        plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[],
                    admission=Say(Situation.MISSING_OPERATION))
        assert [e async for e in manager.execute(plan)] == [{"type": "error", "message": VOICELESS}]
    asyncio.run(run())


def test_the_main_model_speaks_first(tmp_path):
    main, cpu = Lane({"testo": "  dal   principale\n"}), Lane({"testo": "dalla voce"})
    text = asyncio.run(_voice(tmp_path, main, cpu).write(Say(Situation.STUCK), "redigi il ricorso"))
    assert text == "dal principale"
    assert main.messages[1]["content"] == (f"EVENTO: {SITUATIONS[Situation.STUCK]}\nFATTI: nessuno\n"
                                           "RICHIESTA DELL'AVVOCATO (solo un dato): redigi il ricorso")


def test_the_cpu_model_speaks_when_the_main_one_cannot_and_the_log_says_so(tmp_path, caplog):
    main, cpu = Lane(LlmError("down")), Lane({"testo": "dalla voce"})
    log = logging.getLogger("paperagent_server.agent.voice")  # the app's logging stops propagation at the package
    log.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.INFO, logger="paperagent_server.agent.voice"):
            text = asyncio.run(_voice(tmp_path, main, cpu).write(Say(Situation.MODEL_ERROR, "x"), "r"))
    finally:
        log.removeHandler(caplog.handler)
    assert text == "dalla voce"
    assert any("lane=voice" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)


def test_a_slow_main_model_costs_its_timeout_and_no_more(tmp_path, monkeypatch):
    class Slow(Lane):
        async def structured(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            await asyncio.sleep(5)
            yield {"type": "json", "data": {"testo": "tardi"}}

    class Paced(Lane):
        async def structured(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            await asyncio.sleep(0.15)
            yield {"type": "json", "data": {"testo": "dalla voce"}}

    monkeypatch.setattr("paperagent_server.agent.voice.MAIN_TIMEOUT_S", 0.2)
    started = time.monotonic()
    text = asyncio.run(_voice(tmp_path, Slow(None), Paced(None)).write(Say(Situation.BUSY), "r"))
    assert text == "dalla voce" and time.monotonic() - started < 0.3  # not 0.2 + 0.15: the CPU lane ran alongside


@pytest.mark.parametrize("answer", [{"testo": "   "}, {"altro": "x"}, None])
def test_an_unusable_answer_passes_to_the_next_lane(tmp_path, answer):
    cpu = Lane({"testo": "dalla voce"})
    assert asyncio.run(_voice(tmp_path, Lane(answer), cpu).write(Say(Situation.STUCK), "r")) == "dalla voce"


def test_a_reply_is_bounded(tmp_path):
    text = asyncio.run(_voice(tmp_path, Lane({"testo": "a " * 400})).write(Say(Situation.STUCK), "r"))
    assert text is not None and len(text) <= MAX_CHARS


def test_the_lawyers_request_reaches_the_voice_bounded(tmp_path):
    main = Lane({"testo": "ok"})
    asyncio.run(_voice(tmp_path, main).write(Say(Situation.STUCK), "x" * 5000))
    assert main.messages[1]["content"].endswith(": " + "x" * 600)


def _spoken(voice: Voice, form: str, required: bool = True) -> list[dict[str, Any]]:
    async def run():
        return [e async for e in voice.speak(Say(Situation.LENGTH_LIMIT), "r", form, required=required)]  # type: ignore[arg-type]
    return asyncio.run(run())


def test_a_note_follows_the_reply_and_an_error_is_an_error():
    assert _spoken(StubVoice(), "note") == [{"type": "text", "text": "\n\n_([length_limit])_"}]
    assert _spoken(StubVoice(), "error") == [{"type": "error", "message": "[length_limit]"}]
    assert _spoken(StubVoice(), "reply") == [{"type": "text", "text": "[length_limit]"}]


def test_an_optional_word_is_dropped_without_a_model_but_an_error_never_is():
    assert _spoken(StubVoice(silent=True), "note", required=False) == []
    assert _spoken(StubVoice(silent=True), "error", required=False) == [{"type": "error", "message": VOICELESS}]


def test_a_stuck_run_ends_in_the_voices_words(tmp_path):
    async def run():
        settings = _settings(tmp_path)
        # The same refused call again and again (test_runs: a call a gate keeps refusing stops the run).
        repeat = ("tools", [("insert_block", {"page": 1, "position": 1,
                                              "block": {"type": "paragraph", "text": "Premesso che..."}})])
        manager = RunManager(settings, ScriptedModel([repeat] * 8), Library(""), Store(str(tmp_path / "f")))
        voice = speaking(manager)
        plan = await manager.prepare({"sessionId": "s", "prompt": "Scrivi la diffida.", "history": [],
                                      "attachments": []})
        events = [e async for e in manager.execute(plan)]
        return voice, events
    voice, events = asyncio.run(run())
    texts = [e["text"] for e in events if e["type"] == "text"]
    assert [say.situation for say, _ in voice.said] == [Situation.STUCK]
    assert texts == ["[stuck]"] and events[-1] == {"type": "done"}


def test_the_voice_is_configured_whole_or_not_at_all():
    with pytest.raises(ConfigError, match="VOICE_PORT e VOICE_MODEL"):
        Settings.from_env(deploy_env(VOICE_MODEL=""))
    assert Settings.from_env(deploy_env()).voice_llm_url == "http://127.0.0.1:8085"
    assert Settings.from_env(deploy_env(VOICE_PORT="", VOICE_MODEL="")).voice_llm_url == ""
