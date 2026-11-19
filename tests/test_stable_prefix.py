"""rfc/046 B1: the next turn's first request starts with this turn's, up to the start of its request.

llama-server resumes a hybrid model only from a checkpoint, and it makes one at the start of the last user
message (llama.cpp 7fe450e, server-context.cpp:3550-3556). The next turn reuses this turn's slot only if everything
before that point is the same: otherwise the system prompt, the tools and the whole history are read again, at about
800 tokens/s. No tokenizer here (it is on the model server): characters of the rendered chat.
"""

from __future__ import annotations

import asyncio
import dataclasses
from pathlib import Path
from typing import Any

import pytest
from test_runs import DOC, ScriptedModel, _settings

from paperagent_server.agent.context import LAST_REPLY_MARKER, TURN_CHARS, stable_history, trim_history
from paperagent_server.agent.runs import RunManager
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.kit.config import RFC046_FLAGS, Settings
from paperagent_server.legal.library import Library


def _render(messages: list[dict[str, Any]]) -> str:
    return "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages)


def _common(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _reply(n: int, chars: int) -> str:
    """An assistant reply of about `chars` characters ending with its proposals, as long chat replies do."""
    body = " ".join(f"Punto {n}.{i}: la caparra confirmatoria resta acquisita salvo diversa pattuizione."
                    for i in range(max(1, chars // 80)))
    return body[:chars] + "\n\nVuoi che proceda con: 1. la diffida; 2. il ricorso?"


def _exchanges(count: int, reply_chars: int) -> list[dict[str, str]]:
    turns: list[dict[str, str]] = []
    for n in range(count):
        turns += [{"role": "user", "text": f"Domanda {n} sulla caparra confirmatoria e sul recesso."},
                  {"role": "assistant", "text": _reply(n, reply_chars)}]
    return turns


# name: (history before turn N, turn N's prompt, its reply, turn N+1's prompt, document)
SCENARIOS: dict[str, tuple[list[dict[str, str]], str, str, str, dict[str, Any] | None]] = {
    "risposta breve": (_exchanges(2, 600), "E il recesso?", _reply(9, 700), "Grazie, e la clausola penale?", None),
    "risposta lunga": (_exchanges(2, 4200), "E il recesso, in tutti i suoi aspetti?", _reply(9, 4200), "Procedi con il punto 2.",
                       None),
    "bozza": (_exchanges(3, 1800), "Scrivi la diffida.", _reply(9, 900), "Aggiungi gli interessi.", DOC),
    "modifica": (_exchanges(6, 2600), "Correggi l'importo.", _reply(9, 2500), "Ora togli l'ultima riga.", DOC),
    "con allegati": (_exchanges(4, 1200), "Cosa dice il decreto allegato?", _reply(9, 3000),
                     "E la relata di notifica?", None),
}


def _first_request(tmp_path: Path, history: list[dict[str, str]], prompt: str, document: dict[str, Any] | None,
                   stable: bool) -> list[dict[str, Any]]:
    # Production's figures: a 32768-token slot (llm.env), so admission never drops an exchange to fit.
    settings = dataclasses.replace(_settings(tmp_path), history_budget_chars=10000, ctx_per_slot=32768,
                                   stable_history=stable)
    manager = RunManager(settings, ScriptedModel([]), Library(settings.legal_db),  # type: ignore[arg-type]
                         Store(settings.fascicoli_dir), today=lambda: "16/11/2026")
    attachments = [{"name": "decreto.pdf", "mimeType": "application/pdf"}] if "allegato" in prompt else []
    plan = asyncio.run(manager.prepare({"sessionId": "s1", "prompt": prompt, "document": document,
                                        "history": history, "attachments": attachments}))
    return plan.messages


def _measure(tmp_path: Path, name: str, stable: bool) -> tuple[int, int, int]:
    """(chars in common, where this turn's request starts, chars the next turn reads past the resume point)."""
    history, prompt, reply, following, document = SCENARIOS[name]
    this = _first_request(tmp_path, history, prompt, document, stable)
    after = history + [{"role": "user", "text": prompt}, {"role": "assistant", "text": reply}]
    nxt = _render(_first_request(tmp_path, after, following, document, stable))
    resume = len(_render(this[:-1]))  # the checkpoint at the start of this turn's request
    common = _common(_render(this), nxt)
    return common, resume, len(nxt) - (resume if common >= resume else 0)


# Measured on fixes-d's trim (rfc/046): where the plain history does not let the next turn resume.
LOST_WITHOUT_SWITCH = ["modifica", "risposta lunga"]


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_with_a_stable_history_the_next_turn_resumes_where_this_request_starts(tmp_path: Path, name: str) -> None:
    common, resume, reread = _measure(tmp_path, name, stable=True)
    assert common >= resume, (name, common, resume)
    # What is read again is the new exchange and the new request only, never the history before them.
    assert reread < 22000, (name, reread)


def _resumed_turns(tmp_path: Path, stable: bool, turns: int = 12) -> int:
    """Of `turns` consecutive turns of a conversation past the history budget, how many the next one resumes."""
    history = _exchanges(4, 1400)
    resumed = 0
    for n in range(turns):
        this = _first_request(tmp_path, history, f"E il punto {n}?", None, stable)
        history = history + [{"role": "user", "text": f"E il punto {n}?"}, {"role": "assistant", "text": _reply(n, 1500)}]
        nxt = _render(_first_request(tmp_path, history, f"E il punto {n + 1}?", None, stable))
        resumed += _common(_render(this), nxt) >= len(_render(this[:-1]))
    return resumed


def test_a_long_conversation_resumes_most_turns_only_with_a_stable_history(tmp_path: Path) -> None:
    # Past the budget the plain cut moves the oldest turn every time; the stable one moves a block every few turns.
    assert _resumed_turns(tmp_path, stable=False) == 2
    assert _resumed_turns(tmp_path, stable=True) == 8


def test_the_plain_history_loses_the_resume_point_where_it_reclips_or_drops_turns(tmp_path: Path) -> None:
    # The baseline the switch is measured against: the last reply shrinks from 5000 to 2000 characters once it is
    # not the last one, and a full budget drops or reclips the oldest turn, so everything is read again.
    lost = sorted(name for name in SCENARIOS if (m := _measure(tmp_path, name, stable=False))[0] < m[1])
    assert lost == LOST_WITHOUT_SWITCH


def test_a_turn_that_changes_lane_reads_everything_again_either_way(tmp_path: Path) -> None:
    # A known limit, not this switch's: a reading turn has its own system prompt and tools (rfc/045), so a turn
    # after one of the other lane shares only the first characters of the chat template.
    history, _, reply, _, _ = SCENARIOS["risposta lunga"]
    this = _render(_first_request(tmp_path, history, "Spiegami il recesso.", None, True))
    after = history + [{"role": "user", "text": "Spiegami il recesso."}, {"role": "assistant", "text": reply}]
    assert _common(this, _render(_first_request(tmp_path, after, "Procedi con il punto 2.", None, True))) < 100


def test_each_turn_is_clipped_by_its_own_length_and_the_oldest_leave_three_at_a_time() -> None:
    history = _exchanges(12, 1400)
    kept = stable_history(history, 10000)
    assert kept is not None and kept[0]["role"] == "user"
    first = history.index(next(t for t in history if t["text"] == kept[0]["content"]))
    assert (first // 2) % 3 == 0  # starts on the lawyer's turn 0, 3, 6, ...
    assert all(len(t["content"]) <= TURN_CHARS + 10 for t in kept)
    assert sum(len(t["content"]) for t in kept) <= 10000
    # One more exchange: the start stays, or moves by a whole block.
    later = stable_history(history + _exchanges(1, 1400), 10000)
    assert later is not None and (later[:len(kept)] == kept or later[0] != kept[0])
    # A block that cannot fit: the plain cut decides.
    assert stable_history(_exchanges(3, 9000), 4000) is None
    assert trim_history(_exchanges(3, 9000), 4000, stable=True) == trim_history(_exchanges(3, 9000), 4000)


def test_the_longer_last_reply_is_said_with_the_request(tmp_path: Path) -> None:
    history, prompt, reply, following, _ = SCENARIOS["risposta lunga"]
    after = history + [{"role": "user", "text": prompt}, {"role": "assistant", "text": reply}]
    request = _first_request(tmp_path, after, following, None, stable=True)[-1]["content"]
    assert LAST_REPLY_MARKER in request and "2. il ricorso?" in request.split(LAST_REPLY_MARKER)[1]
    assert request.index(LAST_REPLY_MARKER) < request.index("RICHIESTA:")
    plain = _first_request(tmp_path, after, following, None, stable=False)[-1]["content"]
    assert LAST_REPLY_MARKER not in plain


def test_every_rfc046_switch_is_in_the_deploy_file_on_or_off() -> None:
    """The deploy file says which switches are released; each must be written, and as on or off only."""
    env = {}
    for line in (Path(__file__).resolve().parents[1] / "deploy" / "api.env").read_text("utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            env[key] = value
    assert {key: env.get(key) in ("on", "off") for key in RFC046_FLAGS} == dict.fromkeys(RFC046_FLAGS, True)
    assert all(hasattr(Settings, field) for field in RFC046_FLAGS.values())
