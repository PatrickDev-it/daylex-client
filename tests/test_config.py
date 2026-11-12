"""The settings come from the deploy env files only, and what the model server decides is read from it."""

from __future__ import annotations

from pathlib import Path

import pytest

from paperagent_server.config import ConfigError, Settings, read_env_file
from paperagent_server.protocol import MAX_ATTACHMENT_BYTES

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


def test_the_body_limit_takes_the_most_files_the_app_sends_at_once():
    # base64 is 4 bytes for every 3; prompt, history and document fit in what is left.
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
