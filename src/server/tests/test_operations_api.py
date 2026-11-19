import dataclasses
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from paperagent_server import access, protocol
from paperagent_server import app as api
from paperagent_server.kit.config import Settings, read_env_file
from paperagent_server.operations import operations_api
from paperagent_server.operations.operations import OperationsStore
from paperagent_server.operations_contract import CONSENT_HEADER, DEVICE_HEADER

ADMIN = "admin-test-" * 5
KEY = "dlx_" + "x" * 43
HOST = "operator-" * 5


@pytest.fixture
def client(tmp_path):
    deploy = Path(__file__).resolve().parents[1] / "deploy"
    env = {**read_env_file(deploy / "common.env"), **read_env_file(deploy / "api.env"), "API_TOKEN": HOST}
    keys = tmp_path / "keys.tsv"
    access.write(keys, [(access.digest(KEY), "Studio Prova", "2026-11-07")])
    app = api.create_app()
    app.state.settings = dataclasses.replace(Settings.from_env(env), access_keys=str(keys), admin_token=ADMIN,
                                             device_required=True, capture_prompts=True)
    app.state.keys = access.AccessKeys(str(keys))
    app.state.operations = OperationsStore(tmp_path / "operations.sqlite")
    return TestClient(app)


def headers(key=KEY, device="d" * 43):
    return {"Authorization": f"Bearer {key}", DEVICE_HEADER: device}


def test_admin_separation_device_binding_revocation_and_no_cache(client):
    assert client.get("/v1/admin/overview", headers=headers()).status_code == 401
    assert client.get("/v1/admin/overview", headers=headers(HOST)).status_code == 401
    assert client.get("/v1/tools", headers=headers(device="")).status_code == 426
    assert client.get("/v1/tools", headers=headers()).status_code == 200
    assert client.get("/v1/tools", headers=headers(device="e" * 43)).status_code == 403
    overview = client.get("/v1/admin/overview", headers=headers(ADMIN))
    assert "no-store" in overview.headers["cache-control"]
    assert overview.json()["users"][0]["bound"] == 1
    key_hash = access.digest(KEY)
    assert client.post(f"/v1/admin/users/{key_hash}", json={"action": "revoke"}, headers=headers(ADMIN)).status_code == 200
    assert client.get("/v1/tools", headers=headers()).status_code == 401


def test_the_console_is_served_from_the_link_the_rollout_carries():
    area = Path(__file__).resolve().parents[1]
    link = re.search(r'admin_link="\$root/([^"]+)"', (area / "deploy" / "rollout-api.sh").read_text(encoding="utf-8"))
    assert link and operations_api.STATIC.resolve() == (area / link[1]).resolve()


@pytest.mark.skipif(not (operations_api.STATIC / "login.html").is_file(),
                    reason="no admin_dist here: the admin console's build is linked in on the host")
def test_admin_console_serves_its_login_page_unframeable(client):
    assert client.get("/admin").status_code == 200
    assert "frame-ancestors 'none'" in client.get("/admin").headers["content-security-policy"]


def test_presence_and_maintenance_block_new_work(client):
    reply = client.post("/v1/client/presence", json={"area": "review", "platform": "windows", "version": "1.0+1"}, headers=headers())
    assert reply.status_code == 200 and reply.json()["holder"] == "Studio Prova"
    assert client.post("/v1/client/presence", json={"area": "unknown"}, headers=headers()).status_code == 422
    client.put("/v1/admin/maintenance", json={"enabled": True, "message": "Rientro alle 18"}, headers=headers(ADMIN))
    assert client.get("/v1/client/status").json()["message"] == "Rientro alle 18"
    refused = client.post(protocol.RUNS_PATH, json={"sessionId": "s", "prompt": "articolo 1"}, headers=headers())
    assert refused.status_code == 503 and refused.headers["retry-after"] == "60"
    assert client.get("/v1/tools", headers=headers()).status_code == 200


def test_stream_error_is_not_reported_as_http_success_and_prompt_requires_disclosure(client, monkeypatch):
    class Runs:
        async def prepare(self, run): return run
        async def execute(self, plan):
            yield protocol.error("Test di errore")
            yield protocol.DONE
    client.app.state.runs = Runs()
    monkeypatch.setattr(api, "is_clearly_unrelated", lambda _: False)
    client.app.state.settings = dataclasses.replace(client.app.state.settings, intent_gate_mode="off")
    for disclosure in (False, True):
        h = headers()
        if disclosure: h[CONSENT_HEADER] = "1"
        response = client.post(protocol.RUNS_PATH, json={"sessionId": "s", "prompt": "Richiesta di prova"}, headers=h)
        assert response.status_code == 200
        assert json.loads(response.text.splitlines()[0])["type"] == "error"
    rows = client.get("/v1/admin/overview", headers=headers(ADMIN)).json()["requests"]
    assert all(r["outcome"] == "error" and r["seconds"] >= 0 for r in rows)
    assert rows[0]["prompt"] == "Richiesta di prova" and rows[1]["prompt"] is None


def test_an_unforeseen_failure_ends_the_stream_in_words_not_in_a_cut(client, monkeypatch):
    spoken = []

    class Voice:
        async def speak(self, say, request, kind):
            spoken.append((say.situation, kind))
            yield protocol.error("Si è verificato un problema")
            yield protocol.DONE

    class Runs:
        voice = Voice()
        async def prepare(self, run): return run
        async def execute(self, plan):
            yield protocol.status(protocol.Step.THINKING, "Sto elaborando")
            raise KeyError("testo del fascicolo")
    client.app.state.runs = Runs()
    monkeypatch.setattr(api, "is_clearly_unrelated", lambda _: False)
    client.app.state.settings = dataclasses.replace(client.app.state.settings, intent_gate_mode="off")
    response = client.post(protocol.RUNS_PATH, json={"sessionId": "s", "prompt": "Richiesta di prova"}, headers=headers())
    events = [json.loads(line) for line in response.text.splitlines()]
    assert [e["type"] for e in events[-2:]] == ["error", "done"] and spoken[0][1] == "error"
