"""The settings come from the deploy env files only, and what the model server decides is read from it."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import re
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path

import httpx
import pytest
from test_ingestion_coverage import FakePageOcr
from test_runs import ScriptedModel, _settings

from daylex_server.agent.runs import RunManager
from daylex_server.casefile import case_retrieval
from daylex_server.casefile.fascicolo import Store
from daylex_server.composition import VENVS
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
    assert re.fullmatch(r"/opt/daylex/retrieval/generations/[0-9a-f]{64}", common["RETRIEVAL_INDEX"])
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


def test_the_9b_serves_the_pinned_adapter_in_slots_of_the_measured_length():
    """rfc/064, rfc/074: the 9B runs with daylex-v1, a trained file kept where its catalog keeps it: llm.env pins its
    path and hash, install.sh checks that hash and the unit loads it; each slot holds the 65536 tokens up to which the
    9B was measured reading as well as with an f16 cache (src/reports/docs/contesto-9b-2026-12-08)."""
    llm = read_env_file(DEPLOY / "llm.env")
    assert re.fullmatch(r"[0-9a-f]{64}", llm["LLM_LORA_SHA256"])
    install = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    assert '"${LLM_LORA_SHA256}  ${LLM_LORA_PATH}" | sha256sum --check' in install
    assert "--lora ${LLM_LORA_PATH} " in (DEPLOY / "daylex-llm.service").read_text(encoding="utf-8")
    assert int(llm["LLM_CTX_SIZE"]) == 65536 * int(llm["LLM_PARALLEL"])
    assert llm["LLM_CACHE_TYPE"] == "q4_0"


def test_the_release_runs_the_lean_server_its_candidate_was_measured_on():
    """rfc/063, rfc/064: daylex-v1 was measured on the lean server, the one that leaves reading the request to the
    model; the default stays off for the other models, so production names it (it did not, until 09-12)."""
    assert Settings.from_env(deploy_env()).lean_harness


def test_both_models_run_the_one_llama_build():
    """rfc/074: the 9B and the OCR model run the llama.cpp commit host.env pins, the one both were measured on,
    installed once in /opt/daylex/bin. Its CUDA backend includes nvml.h, so the toolkit comes with NVML's headers
    (the build stopped without them, 09-12)."""
    host = read_env_file(DEPLOY / "host.env")
    assert re.fullmatch(r"[0-9a-f]{40}", host["LLAMA_COMMIT"])
    assert {k for k in host if "LLAMA" in k} == {"LLAMA_REPO", "LLAMA_COMMIT"}
    assert f"cuda-nvml-dev-{host['CUDA_VERSION'].replace('.', '-')}" in host["CUDA_PACKAGES"].split()
    for name in ("daylex-llm.service", "daylex-ocr-model.service"):
        assert "ExecStart=/opt/daylex/bin/llama-server " in (DEPLOY / name).read_text(encoding="utf-8"), name


def test_the_layout_reads_on_the_card_only_with_paddle_s_cuda_wheel_and_the_nvidia_devices():
    """rfc/074: OCR_LAYOUT_DEVICE=gpu needs Paddle's CUDA wheel in place of the CPU one (both install `paddle`, so
    never both), pinned by its hash, and a worker unit that opens the NVIDIA devices and no other device."""
    assert read_env_file(DEPLOY / "ocr.env")["OCR_LAYOUT_DEVICE"] == "gpu"
    lock = (DEPLOY / "ocr-requirements.lock").read_text(encoding="utf-8")
    assert re.search(r"^paddlepaddle-gpu @ https://\S+/cu130/\S+-cp313-cp313-linux_x86_64\.whl \\\n"
                     r"    --hash=sha256:[0-9a-f]{64}$", lock, re.MULTILINE)
    assert not re.search(r"^paddlepaddle[=\s]", lock, re.MULTILINE)
    unit = (DEPLOY / "daylex-ocr.service").read_text(encoding="utf-8")
    assert "PrivateDevices=" not in unit and "DevicePolicy=closed\n" in unit
    assert set(re.findall(r"^DeviceAllow=(.+)$", unit, re.MULTILINE)) == {"char-nvidia rw", "char-nvidia-uvm rw"}


def test_the_ocr_worker_s_memory_limit_keeps_half_again_its_peak_with_paddle_on_the_card():
    """With the CUDA context the worker peaked at 2.65 GB with two scanned cases read at once (09-12), 88% of the 3G
    it had: a larger page would have been killed mid-read."""
    unit = (DEPLOY / "daylex-ocr.service").read_text(encoding="utf-8")
    limit = int(re.search(r"^MemoryMax=(\d+)G$", unit, re.MULTILINE)[1]) * 2**30
    assert limit >= 1.5 * 2_652_323_840


def test_a_snapshot_keeps_what_a_release_writes_and_leaves_the_production_hold():
    """rfc/064 §3: snapshot.sh brings a release back, so it keeps every path install.sh and bootstrap.sh write under
    /opt/daylex, /etc and /usr/local/sbin but the build's inputs; and it never saves, removes or puts back
    production_hold.py's file and drop-ins, since the hold has no automatic release path."""
    from deploy.production_hold import DROPIN, HOLD

    script = (DEPLOY / "snapshot.sh").read_text(encoding="utf-8")
    release = re.search(r"^readonly release=\((.*?)\)$", script, re.MULTILINE | re.DOTALL)[1].replace("'", "").split()
    inputs = ("opt/daylex/src/llama.cpp-", "opt/daylex/src/uv", "etc/os-release", "etc/caddy/Caddyfile.new")
    for name in ("install.sh", "bootstrap.sh"):
        text = (DEPLOY / name).read_text(encoding="utf-8")
        for path in re.findall(r"/((?:opt/daylex|etc|usr/local/sbin)/[\w@./-]*[\w@-])", text):
            assert path.startswith(inputs) or any(
                fnmatch(path, kept) or path.startswith(kept + "/") or kept.startswith(path + "/") for kept in release
            ), (name, path)
    hold = re.search(r"^readonly hold=\((.*?)\)$", script, re.MULTILINE)[1].replace("'", "").split()
    assert hold == [str(HOLD)[1:], f"etc/systemd/system/daylex-*.service.d/{DROPIN}"]


@pytest.mark.parametrize(("built", "served", "verified"), [
    (None, {"legal.sqlite": "legal", "lang_bias.json": "legal"}, "legal"),
    ((), {"legal.sqlite": "legal", "lang_bias.json": "legal"}, "legal"),
    (("lang_bias.json",), {"legal.sqlite": "legal", "lang_bias.json": "build"}, "legal"),
    (("legal.sqlite", "lang_bias.json"), {"legal.sqlite": "build", "lang_bias.json": "build"}, "build"),
    (("legal.sqlite",), None, None),
])
def test_install_puts_in_what_was_built_and_verifies_the_library_it_will_serve(tmp_path, built, served, verified):
    """bootstrap.sh hands install.sh its build folder whatever it rebuilt: a new model rebuilds the language bias alone
    and keeps the library, which stopped every such release; a library without the bias built from it is refused."""
    legal, build = tmp_path / "legal", tmp_path / "build"
    for folder, names in ((legal, ("legal.sqlite", "lang_bias.json")), (build, built or ())):
        folder.mkdir()
        for name in names:
            (folder / name).write_text(folder.name)
    log = recorder(tmp_path / "api" / "venv" / "bin" / "python", '"$3"')
    step = install_step('echo "== legal sources"', 'echo "== ').replace("/opt/daylex/legal", str(legal))
    done = run_step(step, here=str(DEPLOY), api_root=str(tmp_path / "api"),
                    **({} if built is None else {"LEGAL_BUILD": str(build)}))
    assert (done.returncode == 0) == (served is not None), done.stderr
    assert {name: (legal / name).read_text() for name in ("legal.sqlite", "lang_bias.json")} == (
        served or {"legal.sqlite": "legal", "lang_bias.json": "legal"})
    assert (log.read_text().split() if log.exists() else None) == (
        verified and [str(tmp_path / verified / "legal.sqlite")])


@pytest.mark.parametrize(("made", "again"), [
    ("home = /usr/bin\n", True), ("home = /usr/bin\nuv = 0.13.1\n", False), (None, True)])
def test_install_makes_the_api_venv_again_unless_uv_made_it(tmp_path, made, again):
    """The composition holds the API venv without pip, as uv makes it; one `python -m venv` made keeps its pip through
    `uv pip sync`, and the release check found it on the host (09-12)."""
    assert next(v for v in VENVS if v.component == "api").seed == ()
    if made is not None:
        (tmp_path / "api" / "venv").mkdir(parents=True)
        (tmp_path / "api" / "venv" / "pyvenv.cfg").write_text(made)
    log = recorder(tmp_path / "uv", '"$@"')
    done = run_step(install_step("readonly api_python=", '"$uv" pip sync'), api_root=str(tmp_path / "api"),
                    uv=str(tmp_path / "uv"))
    assert done.returncode == 0, done.stderr
    assert (log.read_text().split()[:3] if log.exists() else None) == (["venv", "--quiet", "--clear"] if again else None)


@pytest.mark.parametrize("linked", [True, False])
def test_install_puts_the_package_back_with_the_admin_console_linked_in(tmp_path, linked):
    """09-12: install.sh removed the package and copied it again without the console's link, and admin.daylex.it
    answered 500 until 10-12; a host the receiver never published to gets no link."""
    src, api, build = tmp_path / "src", tmp_path / "api", tmp_path / "admin-assets" / "1db097dfe926"
    for package, text in ((src / "daylex_server", "new"), (api / "daylex_server", "old")):
        package.mkdir(parents=True)
        (package / "app.py").write_text(text)
    (src / "pyproject.toml").write_text("")
    build.mkdir(parents=True)
    if linked:
        (api / "daylex_server" / "admin_dist").symlink_to(build)
    step = install_step('echo "== agent API"', 'find "$api_root"')
    done = run_step(f'. "{DEPLOY / "admin-console.sh"}"\n' + step, src=str(src), api_root=str(api))
    assert done.returncode == 0, done.stderr
    assert (api / "daylex_server" / "app.py").read_text() == "new"
    assert sorted(p.name for p in api.iterdir()) == ["daylex_server", "pyproject.toml"]
    console = api / "daylex_server" / "admin_dist"
    assert (console.readlink() == build) if linked else not console.exists(follow_symlinks=False)


def install_step(start: str, end: str) -> str:
    """The lines of install.sh from the one that starts with `start` to the next one that starts with `end`."""
    return re.search(rf"^({re.escape(start)}.*?)^{re.escape(end)}", (DEPLOY / "install.sh").read_text(encoding="utf-8"),
                     re.MULTILINE | re.DOTALL)[1]


def recorder(path: Path, words: str) -> Path:
    """An executable at `path` that appends `words`, shell words over its arguments, to the file it returns."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'#!/bin/sh\necho {words} >> "$0.log"\n', newline="\n")
    path.chmod(0o755)
    return path.with_name(path.name + ".log")


def run_step(script: str, **env: str) -> subprocess.CompletedProcess[str]:
    """A step of install.sh, which runs as root, here as the test's user: chown does nothing."""
    return subprocess.run(["bash", "-c", "set -euo pipefail\nchown() { :; }\n" + script],
                          env={"PATH": os.environ["PATH"], **env}, capture_output=True, text=True, check=False)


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


def test_personal_cloud_profile_ignores_configured_spare_voice():
    settings = Settings.from_env(deploy_env(PLANNER_PROVIDER="claude", WEB_SEARCH_PROVIDER="off",
                                            VOICE_PORT="8085", VOICE_MODEL="test-spare"))
    assert settings.voice_llm_url == ""


@pytest.mark.parametrize("override", [{"GRAMMAR_URL": "https://third-party.example"},
                                      {"CAPABILITY_LLM_URL": "http://other.example"}, {"WEB_SEARCH_PROVIDER": "auto"},
                                      {"PLANNER_PROVIDER": "codex"}])
def test_private_planning_profile_requires_local_readers(override):
    with pytest.raises(ConfigError):
        Settings.from_env(deploy_env(**{"PLANNER_PROVIDER": "claude", **override}))
