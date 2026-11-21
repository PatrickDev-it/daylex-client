"""Defects found in the refactor review (partition srv_a): access keys, body limit, case-file reading and order,
degraded admission, settings ranges."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Iterator
from contextlib import aclosing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_config import deploy_env
from test_runs import ScriptedModel, _run, _settings

from paperagent_server import access
from paperagent_server import app as api
from paperagent_server.access import AccessKeys
from paperagent_server.agent.runs import RunManager
from paperagent_server.casefile import fascicolo
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.kit.config import ConfigError, Settings
from paperagent_server.legal.library import Library
from paperagent_server.protocol import Step

TOKEN = "t" * 40


def test_a_key_with_no_valid_holder_name_never_resolves(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "keys.tsv"
    good = "dlx_good"
    access.write(path, [(access.digest(good), "Rossi", "2026-10-01"), (access.digest("dlx_empty"), "", "2026-10-01"),
                        (access.digest("dlx_slash"), "a/b", "2026-10-01"),
                        (access.digest("dlx_blank"), " Bianchi", "2026-10-01")])
    keys = AccessKeys(str(path))
    assert keys.holder(good) == "Rossi"
    assert [keys.holder(k) for k in ("dlx_empty", "dlx_slash", "dlx_blank")] == [None, None, None]
    assert access.main([str(path), "list"]) == 0
    assert "a/b" in capsys.readouterr().out


def test_a_key_with_an_empty_holder_is_refused_by_the_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "keys.tsv"
    access.write(path, [(access.digest("dlx_empty"), "", "2026-10-01")])
    monkeypatch.setattr(api.app.state, "settings", Settings.from_env(deploy_env()), raising=False)
    monkeypatch.setattr(api.app.state, "keys", AccessKeys(str(path)), raising=False)
    response = TestClient(api.app).get("/v1/tools", headers={"Authorization": "Bearer dlx_empty"})
    assert response.status_code == 401


def test_a_chunked_body_over_the_limit_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings.from_env(deploy_env(MAX_BODY_BYTES="2000"))
    monkeypatch.setattr(api.app.state, "settings", settings, raising=False)
    monkeypatch.setattr(api.app.state, "keys", AccessKeys("none"), raising=False)

    def chunks() -> Iterator[bytes]:
        for _ in range(10):
            yield b" " * 500

    http = TestClient(api.app)
    headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    refused = http.post("/v1/sessions/s1/attachments", content=chunks(), headers=headers)
    assert refused.status_code == 413 and refused.json() == {"detail": "Richiesta troppo grande."}
    declared = http.post("/v1/sessions/s1/attachments", content=b" " * 3000, headers=headers)
    assert declared.status_code == 413 and declared.json() == {"detail": "Richiesta troppo grande."}


def test_one_file_upload_is_refused_at_its_declared_length_past_the_largest_file(
        monkeypatch: pytest.MonkeyPatch) -> None:
    from paperagent_server import protocol
    from paperagent_server.kit.limits import MAX_INLINE_FILE_BYTES
    assert protocol.MAX_UPLOAD_CHARS == len(base64.b64encode(bytes(MAX_INLINE_FILE_BYTES)))
    monkeypatch.setattr(api.app.state, "settings", Settings.from_env(deploy_env(MAX_BODY_BYTES=str(10**8))),
                        raising=False)
    monkeypatch.setattr(api.app.state, "keys", AccessKeys("none"), raising=False)
    monkeypatch.setattr(api, "UPLOAD_BODY_BYTES", 2000)
    http = TestClient(api.app)
    headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    refused = http.post("/v1/sessions/s1/attachments", content=b" " * 3000, headers=headers)
    assert refused.status_code == 413 and refused.json() == {"detail": "Richiesta troppo grande."}
    assert http.post("/v1/agent/runs", content=b" " * 3000, headers=headers).status_code != 413


def _manager(tmp_path: Path) -> RunManager:
    settings = _settings(tmp_path)
    return RunManager(settings, ScriptedModel([]), Library(settings.legal_db),  # type: ignore[arg-type]
                      Store(settings.fascicoli_dir))


def _ingest(manager: RunManager, session: str, attachments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    async def go() -> list[dict[str, Any]]:
        async with aclosing(manager.ingest(session, attachments)) as stream:
            return [event async for event in stream]
    return asyncio.run(go())


def test_an_undecodable_attachment_shows_up_among_the_problems(tmp_path: Path) -> None:
    good = base64.b64encode(b"Contratto di locazione.").decode()
    events = _ingest(_manager(tmp_path), "s", [{"name": "rotto.pdf", "mimeType": "application/pdf", "data": "abc"},
                                               {"name": "bene.txt", "mimeType": "text/plain", "data": good}])
    assert "rotto.pdf" in events[-1]["detail"] and "bene.txt" not in events[-1]["detail"]
    alone = _ingest(_manager(tmp_path), "t", [{"name": "rotto.pdf", "mimeType": "application/pdf", "data": "abc"}])
    assert alone and "rotto.pdf" in alone[-1]["detail"]
    assert _ingest(_manager(tmp_path), "u", [{"name": "gia.pdf", "mimeType": "application/pdf", "data": ""}]) == []


def _names(store: Store, session: str) -> list[str]:
    return [c["name"] for c in store.cards(session)]


def _add(store: Store, name: str, added: float | None = None) -> None:
    store.add("s", name, "text/plain", f"Contenuto di {name}, pagina unica.".encode(), added)


def test_a_clock_that_steps_back_does_not_reorder_the_case_file(tmp_path: Path,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    store = Store(str(tmp_path / "f"))
    clock = iter([1000.0, 990.0, 991.0, 992.0])
    monkeypatch.setattr(fascicolo.time, "time", lambda: next(clock))
    _add(store, "primo.txt")
    _add(store, "secondo.txt")
    assert _names(store, "s") == ["primo.txt", "secondo.txt"]


def test_an_upload_between_a_run_s_files_keeps_the_run_s_order_and_comes_after_them(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = Store(str(tmp_path / "f"))
    monkeypatch.setattr(fascicolo.time, "time", lambda: 1000.0)
    run = store.reserve("s", 3)
    assert run == sorted(run) and len(set(run)) == 3
    _add(store, "caricato.txt")
    for name, stamp in zip(("a.txt", "b.txt", "c.txt"), run, strict=True):
        _add(store, name, stamp)
    assert _names(store, "s") == ["a.txt", "b.txt", "c.txt", "caricato.txt"]
    again = store.reserve("s", 2)
    assert again[0] > run[-1]


def test_an_unreadable_case_file_is_a_status_and_a_log_field(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(self: Store, *args: Any) -> Any:
        raise OSError("disk")
    monkeypatch.setattr(Store, "cards", lambda self, session: [{"name": "x", "index": 1}])
    monkeypatch.setattr(Store, "document_heads", broken)
    monkeypatch.setattr(Store, "context", broken)
    events, log, model = _run(tmp_path, "Scrivi un parere sul contratto.", [("text", "Ecco.")])
    degraded = [e for e in events if e.get("kind") == Step.DEGRADED]
    assert len(degraded) == 1 and degraded[0]["detail"]
    assert set(log["degraded"]) == {"case_file", "precedents"}
    assert not any("disk" in m["content"] for r in model.requests for m in r if isinstance(m.get("content"), str))


def test_a_healthy_admission_reports_nothing_degraded(tmp_path: Path) -> None:
    events, log, _ = _run(tmp_path, "Scrivi un parere sul contratto.", [("text", "Ecco.")])
    assert not [e for e in events if e.get("kind") == Step.DEGRADED] and "degraded" not in log


@pytest.mark.parametrize("key, value", [
    ("MAX_OUTPUT_TOKENS", "0"), ("MAX_STEPS", "-1"), ("DOCUMENT_BUDGET_CHARS", "0"), ("TOOL_RESULT_BUDGET_CHARS", "-5"),
    ("HISTORY_BUDGET_CHARS", "0"), ("MAX_BODY_BYTES", "0"), ("FASCICOLO_TTL_DAYS", "0"), ("LLM_PORT", "0"),
    ("LLM_PORT", "70000"),
])
def test_a_setting_out_of_range_is_refused_naming_the_key(key: str, value: str) -> None:
    with pytest.raises(ConfigError, match=key):
        Settings.from_env(deploy_env(**{key: value}))


def test_the_deploy_values_are_all_in_range() -> None:
    assert Settings.from_env(deploy_env()).max_steps > 0
