"""The settings come from the deploy env files only, and what the model server decides is read from it."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import re
import sys
from pathlib import Path

import httpx
import pytest
from test_ingestion_coverage import FakePageOcr
from test_runs import ScriptedModel, _settings

from daylex_server.agent.runs import RunManager
from daylex_server.casefile import case_retrieval
from daylex_server.casefile.fascicolo import Store
from daylex_server.kit.config import RETRIEVAL_ENV, ConfigError, Settings, read_env_file
from daylex_server.kit.llm import LlmClient, served_vocab
from daylex_server.legal.library import Library
from daylex_server.ocr_worker import minicpm
from daylex_server.protocol import MAX_ATTACHMENT_BYTES

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
PROPS = {"total_slots": 8, "model_alias": "qwen3-14b", "build_info": "b1-7fe450e",
         "default_generation_settings": {"n_ctx": 16384}}


def deploy_env(**override: str) -> dict[str, str]:
    """The API service's environment as the deploy files give it, with a test token."""
    return {**read_env_file(DEPLOY / "common.env"), **read_env_file(DEPLOY / "api.env"), "API_TOKEN": "t" * 40,
            **override}


def test_the_deploy_files_are_all_the_api_needs():
    settings = Settings.from_env(deploy_env()).with_model_server(PROPS)
    assert settings.llm_url == f"http://127.0.0.1:{read_env_file(DEPLOY / 'common.env')['LLM_PORT']}"
    assert (settings.parallel, settings.ctx_per_slot, settings.model) == (8, 16384, "qwen3-14b")


def test_the_served_vocabulary_reaches_the_settings():
    def served(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"meta": {"n_vocab": 262144}}]})

    def silent(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    async def vocab(handler) -> int:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://unused") as http:
            return await served_vocab(http)

    assert (asyncio.run(vocab(served)), asyncio.run(vocab(silent))) == (262144, 0)
    settings = Settings.from_env(deploy_env())
    assert settings.with_model_server({**PROPS, "n_vocab": 262144}).n_vocab == 262144
    assert settings.with_model_server(PROPS).n_vocab == 0


def test_a_model_s_own_sampling_is_read_checked_and_laid_over_the_defaults(tmp_path):
    settings = Settings.from_env(deploy_env(LLM_SAMPLING="temperature=1.0, top_p=0.95,top_k=64",
                                            PARTNER_SAMPLING="top_k=0"))
    assert settings.sampling == (("temperature", 1.0), ("top_k", 64), ("top_p", 0.95))
    assert settings.partner_sampling == (("top_k", 0),)
    assert Settings.from_env(deploy_env()).sampling == ()
    for wrong in ("temp=1", "top_p=2", "temperature=calda"):
        with pytest.raises(ConfigError, match="LLM_SAMPLING"):
            Settings.from_env(deploy_env(LLM_SAMPLING=wrong))

    sent = []

    def served(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, text="data: [DONE]\n\n")

    async def ask(sampling=None) -> None:
        client = LlmClient(dataclasses.replace(_settings(tmp_path), sampling=settings.sampling))
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(served), base_url="http://unused")
        try:
            [_ async for _ in client.stream([{"role": "user", "content": "x"}], [], 16, sampling)]
        finally:
            await client.close()

    asyncio.run(ask())
    asyncio.run(ask({"temperature": 0, "top_p": 1}))
    assert [(s["temperature"], s["top_p"], s["top_k"], s["min_p"]) for s in sent] == [(1.0, 0.95, 64, 0.0),
                                                                                    (0, 1, 64, 0.0)]


def test_the_body_limit_takes_the_most_files_the_app_sends_at_once():
    room = Settings.from_env(deploy_env()).max_body_bytes - MAX_ATTACHMENT_BYTES * 4 // 3
    assert room >= 8 * 1024 * 1024


def test_a_missing_key_stops_the_server_and_is_named():
    env = deploy_env()
    del env["DOCUMENT_BUDGET_CHARS"], env["RUN_LOG"]
    with pytest.raises(ConfigError, match="DOCUMENT_BUDGET_CHARS, RUN_LOG"):
        Settings.from_env(env)
    with pytest.raises(ConfigError, match="API_TOKEN"):
        Settings.from_env(deploy_env(API_TOKEN="corto"))


def test_the_slots_and_their_context_come_from_llama_server():
    settings = Settings.from_env(deploy_env())
    with pytest.raises(ConfigError):
        settings.with_model_server({"total_slots": 8})
    with pytest.raises(ConfigError, match="MAX_OUTPUT_TOKENS"):
        settings.with_model_server({**PROPS, "default_generation_settings": {"n_ctx": 2048}})


def test_shared_keys_are_written_once():
    """A key in common.env is in no other env file: the two services read the same value."""
    common = set(read_env_file(DEPLOY / "common.env"))
    for name in ("api.env", "llm.env"):
        assert not common & set(read_env_file(DEPLOY / name)), name


def test_the_retrieval_keys_stop_the_server_when_missing_or_wrong():
    """Without them every search answered bm25 and nothing said so: an install.sh of deploy files that lacked them
    would have turned production from dense to bm25 in silence (rfc/046)."""
    for key in RETRIEVAL_ENV:
        env = deploy_env()
        del env[key]
        with pytest.raises(ConfigError, match=key):
            Settings.from_env(env)
    with pytest.raises(ConfigError, match="DAYLEX_RETRIEVAL_MODE"):
        Settings.from_env(deploy_env(DAYLEX_RETRIEVAL_MODE="densa"))
    with pytest.raises(ConfigError, match="DAYLEX_CASE_RETRIEVAL_MODE"):
        Settings.from_env(deploy_env(DAYLEX_CASE_RETRIEVAL_MODE=""))
    for url in ("http://10.0.0.2:8086", ""):
        with pytest.raises(ConfigError, match="DAYLEX_RETRIEVAL_URL"):
            Settings.from_env(deploy_env(DAYLEX_RETRIEVAL_URL=url))
    Settings.from_env(deploy_env(DAYLEX_RETRIEVAL_URL="", DAYLEX_RETRIEVAL_MODE="bm25",
                                 DAYLEX_CASE_RETRIEVAL_MODE="bm25"))


def test_the_deploy_files_give_the_retrieval_production_runs_with():
    """The values on the host, read 2026-11-16: /etc/daylex/api.env and the active drop-in 41-rfc035.conf."""
    api, common = read_env_file(DEPLOY / "api.env"), read_env_file(DEPLOY / "common.env")
    assert {key: api[key] for key in RETRIEVAL_ENV} == {"DAYLEX_RETRIEVAL_URL": "http://127.0.0.1:8086",
                                                        "DAYLEX_RETRIEVAL_MODE": "dense",
                                                        "DAYLEX_CASE_RETRIEVAL_MODE": "rrf"}
    assert api["DAYLEX_RETRIEVAL_URL"] == f"http://127.0.0.1:{common['RETRIEVAL_PORT']}"
    assert common["RETRIEVAL_INDEX"] == ("/opt/daylex/retrieval/generations/"
                                         "2942c80dea2f6233deff5f3e1984535f8ba9d0969e949682ae28ee2338f53f3d")
    unit = (DEPLOY / "daylex-retrieval.service").read_text(encoding="utf-8")
    assert "EnvironmentFile=/etc/daylex/common.env" in unit
    assert "--index ${RETRIEVAL_INDEX}" in unit and "--port ${RETRIEVAL_PORT}" in unit


def test_the_deploy_files_give_the_ocr_units_everything_they_read(monkeypatch):
    """rfc/060 §6: both OCR units start from common.env and ocr.env alone, the worker serves the socket the API
    reads, and the model server keeps the 8192 tokens per slot the measured runs had."""
    common, ocr, api = (read_env_file(DEPLOY / name) for name in ("common.env", "ocr.env", "api.env"))
    env = {**common, **ocr, "RUNTIME_DIRECTORY": "/run/daylex-ocr"}
    assert not set(common) & set(ocr)
    assert int(ocr["OCR_MODEL_CTX_SIZE"]) == 8192 * int(ocr["OCR_MODEL_PARALLEL"])
    for name in ("daylex-ocr.service", "daylex-ocr-model.service"):
        unit = (DEPLOY / name).read_text(encoding="utf-8")
        assert "EnvironmentFile=/etc/daylex/common.env\nEnvironmentFile=/etc/daylex/ocr.env\n" in unit, name
        assert set(re.findall(r"\$\{(\w+)\}", unit)) <= set(env), name
    assert f"--uds {api['OCR_WORKER_SOCKET']} " in (DEPLOY / "daylex-ocr.service").read_text(encoding="utf-8")
    monkeypatch.setitem(sys.modules, "page_ocr", FakePageOcr())
    minicpm(env)


def test_every_model_an_env_file_pins_is_downloaded_and_checked():
    """A weights file is three keys, PATH, URL and SHA256: bootstrap.sh downloads each and install.sh checks each."""
    keys = {k for name in ("llm.env", "voice.env", "ocr.env") for k in read_env_file(DEPLOY / name)}
    pinned = {k[:-4] for k in keys if k.endswith("_URL") and {k[:-4] + "_PATH", k[:-4] + "_SHA256"} <= keys}
    loop = re.compile(r"^for weights in ([A-Z_ ]+); do$", re.MULTILINE)
    loops = {name: loop.search((DEPLOY / name).read_text(encoding="utf-8"))[1] for name in ("bootstrap.sh", "install.sh")}
    assert set(loops["bootstrap.sh"].split()) == pinned
    assert set(loops["install.sh"].split()) | {"LLM_MODEL"} == pinned
    assert "tesseract" not in read_env_file(DEPLOY / "host.env")["HOST_PACKAGES"]


def test_only_config_reads_the_retrieval_keys(monkeypatch):
    package = DEPLOY.parent / "daylex_server"
    readers = sorted(path.relative_to(package).as_posix() for path in package.rglob("*.py")
                     if any(key in path.read_text(encoding="utf-8") for key in RETRIEVAL_ENV))
    assert readers == ["kit/config.py"]
    monkeypatch.setenv("DAYLEX_RETRIEVAL_URL", "http://127.0.0.1:8086")
    monkeypatch.setenv("DAYLEX_CASE_RETRIEVAL_MODE", "rrf")
    assert case_retrieval.CaseProvider(None, "s").backend.endpoint == "http://127.0.0.1:8086"
    assert case_retrieval._mode() == "rrf"


def test_health_says_which_retrieval_the_searches_use(tmp_path, monkeypatch):
    monkeypatch.setenv("DAYLEX_RETRIEVAL_MODE", "dense")
    monkeypatch.setenv("DAYLEX_CASE_RETRIEVAL_MODE", "rrf")
    settings = _settings(tmp_path)
    manager = RunManager(settings, ScriptedModel([]), Library(settings.legal_db), Store(settings.fascicoli_dir))  # type: ignore[arg-type]
    health = asyncio.run(manager.health())
    assert (health["retrievalMode"], health["caseRetrievalMode"]) == ("dense", "rrf")
