"""Access keys: issued and revoked without a restart, stored as hashes, and each holder reaches only their own sessions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from paperagent_server import access
from paperagent_server import app as api
from paperagent_server.access import AccessKeys
from paperagent_server.kit.config import Settings, read_env_file

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
TOKEN = "t" * 40


def issue(path: Path, name: str, capsys: pytest.CaptureFixture[str]) -> str:
    assert access.main([str(path), "add", name]) == 0
    return capsys.readouterr().out.splitlines()[-1]


def test_a_key_counts_from_issue_to_revocation_and_only_its_hash_is_kept(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "keys.tsv"
    keys = AccessKeys(str(path))
    assert keys.holder("dlx_nothing") is None  # no file yet: no key
    key = issue(path, "Studio Rossi", capsys)
    assert key.startswith(access.PREFIX) and key not in path.read_text(encoding="utf-8")
    assert keys.holder(key) == "Studio Rossi"
    assert access.main([str(path), "add", "Studio Rossi"]) == 1  # one key per holder
    assert access.main([str(path), "add", "a/b"]) == 1  # a slash would let two holders' sessions meet
    assert access.main([str(path), "revoke", "Studio Rossi"]) == 0
    assert keys.holder(key) is None
    renewed = issue(path, "Studio Rossi", capsys)
    assert renewed != key and keys.holder(renewed) == "Studio Rossi"


class Sessions:
    """The run manager's case-file side: which session each request reached."""

    def __init__(self) -> None:
        self.files: dict[str, list[str]] = {}

    async def add_attachment(self, session: str, name: str, mime: str, data: bytes) -> dict[str, Any]:
        self.files.setdefault(session, []).append(name)
        return {"name": name}

    async def list_attachments(self, session: str) -> list[dict[str, Any]]:
        return [{"name": n} for n in self.files.get(session, [])]


def test_each_holder_reaches_only_their_own_sessions(
        tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    env = {**read_env_file(DEPLOY / "common.env"), **read_env_file(DEPLOY / "api.env"), "API_TOKEN": TOKEN,
           "ACCESS_KEYS": str(tmp_path / "keys.tsv")}
    rossi, bianchi = issue(tmp_path / "keys.tsv", "Rossi", capsys), issue(tmp_path / "keys.tsv", "Bianchi", capsys)
    sessions = Sessions()
    monkeypatch.setattr(api.app.state, "settings", Settings.from_env(env), raising=False)
    monkeypatch.setattr(api.app.state, "keys", AccessKeys(env["ACCESS_KEYS"]), raising=False)
    monkeypatch.setattr(api.app.state, "runs", sessions, raising=False)
    http = TestClient(api.app)  # no lifespan: only the requests

    def call(key: str, method: str = "GET") -> Any:
        return http.request(method, "/v1/sessions/s1/attachments", headers={"Authorization": f"Bearer {key}"},
                            json={"name": "atto.pdf", "mimeType": "application/pdf", "data": "JVBERi0="}
                            if method == "POST" else None)

    assert call(rossi, "POST").status_code == 200
    assert call(rossi).json() == [{"name": "atto.pdf"}]
    assert call(bianchi).json() == []  # the same sessionId, another lawyer: not Rossi's case file
    assert call(TOKEN).json() == []  # the host's token is unscoped, and Rossi's session is "Rossi/s1"
    assert set(sessions.files) == {"Rossi/s1"}
    refused = call("dlx_" + "x" * 43)
    assert refused.status_code == 401 and "chiave di accesso" in refused.json()["detail"]
    assert call("").status_code == 401
