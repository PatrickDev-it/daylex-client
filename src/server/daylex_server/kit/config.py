"""Settings: the deploy env files are their only source (deploy/common.env, api.env, llm.env).

No value has a default here: a key missing from the environment stops the server at start, named, instead of
running with a number that differs from production. What the model server decides (its model, its slots, the
context of one slot) is read from llama-server itself when the API starts (`with_model_server`), never written
twice.
"""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ..protocol import TOOL_RESULT_TIMEOUT_S
from .retrieval import MODES, LocalBackend

ENV_DIR = Path("/etc/daylex")
ENV_FILES = ("common.env", "api.env", "token.env")


class ConfigError(RuntimeError):
    pass


RANGES: dict[str, tuple[int, int]] = {
    "LLM_PORT": (1, 65535), "API_PORT": (1, 65535), "VOICE_PORT": (1, 65535), "MAX_OUTPUT_TOKENS": (1, 10**6), "MAX_STEPS": (1, 1000),
    "DOCUMENT_BUDGET_CHARS": (1, 10**8), "TOOL_RESULT_BUDGET_CHARS": (1, 10**8),
    "HISTORY_BUDGET_CHARS": (1, 10**8), "MAX_BODY_BYTES": (1, 2**40), "FASCICOLO_TTL_DAYS": (1, 36500),
}
RFC046_FLAGS: dict[str, str] = {
    "STABLE_HISTORY": "stable_history",
    "TARGETED_REPAIR": "targeted_repair",
    "EDIT_SCOPE": "edit_scope",
    "NORMS_CARD_LINES": "norms_card_lines",
    "SHORT_ANALYSIS": "short_analysis",
    "INTAKE_SLOT": "intake_slot",
    "INTAKE_PREFIX": "intake_prefix",
    "TABLE_FILL": "table_fill",
}
RETRIEVAL_URL, RETRIEVAL_MODE, CASE_RETRIEVAL_MODE = (
    "DAYLEX_RETRIEVAL_URL", "DAYLEX_RETRIEVAL_MODE", "DAYLEX_CASE_RETRIEVAL_MODE")
RETRIEVAL_ENV: dict[str, str] = {RETRIEVAL_URL: "", RETRIEVAL_MODE: "bm25", CASE_RETRIEVAL_MODE: "bm25"}
# What the pair's second model does in a run (rfc/060 §7, agent/pair.py): reads the work against the request, and
# writes again the work sent back; a run the server sees fail is run again from the start, by the same writer
# (retry) or by the second model (fallback).
PAIR_ROLES = frozenset({"review", "repair", "retry", "fallback"})
# The sampling a model's makers recommend, laid over kit/llm.SAMPLING (Qwen's): LLM_SAMPLING for the first model,
# PARTNER_SAMPLING for the pair's second, as `temperature=1.0,top_p=0.95,top_k=64`; empty keeps the defaults. A
# request's own sampling (structured output, the pair's review) still wins. top_k=0 turns top-k off.
SAMPLING_RANGES: dict[str, tuple[float, float]] = {"temperature": (0.0, 2.0), "top_p": (0.0, 1.0), "top_k": (0, 1000),
                                                   "min_p": (0.0, 1.0)}


def retrieval_env(key: str) -> str:
    """A retrieval key (RETRIEVAL_ENV) as this process has it; the API checked them all when it started."""
    return os.getenv(key, RETRIEVAL_ENV[key])


def _retrieval(env: Mapping[str, str]) -> None:
    """The retrieval keys all given, the modes known, and the service's address a loopback one, present whenever a
    mode needs it; ConfigError naming the key otherwise."""
    if missing := [key for key in RETRIEVAL_ENV if key not in env]:
        raise ConfigError(f"configurazione incompleta, mancano: {', '.join(missing)} (deploy/api.env)")
    for key in (RETRIEVAL_MODE, CASE_RETRIEVAL_MODE):
        if env[key] not in MODES:
            raise ConfigError(f"{key} deve essere uno di: {', '.join(sorted(MODES))}")
    if not env[RETRIEVAL_URL] and {env[RETRIEVAL_MODE], env[CASE_RETRIEVAL_MODE]} != {"bm25"}:
        raise ConfigError(f"{RETRIEVAL_URL} serve a ogni modo diverso da bm25 (daylex-retrieval, RETRIEVAL_PORT)")
    try:
        LocalBackend(env[RETRIEVAL_URL])
    except ValueError as e:
        raise ConfigError(f"{RETRIEVAL_URL}={env[RETRIEVAL_URL]!r}: {e}") from e


def _pair(env: Mapping[str, str]) -> frozenset[str]:
    """PAIR_ROLES as the env lists them (comma separated), with the partner's server they need: a loopback address
    given with its model's name. ConfigError naming the key otherwise."""
    url = env.get("PARTNER_LLM_URL", "")
    if bool(url) != bool(env.get("PARTNER_MODEL")):
        raise ConfigError("PARTNER_LLM_URL e PARTNER_MODEL devono essere configurati insieme")
    try:
        LocalBackend(url)
    except ValueError as e:
        raise ConfigError(f"PARTNER_LLM_URL={url!r}: {e}") from e
    roles = frozenset(role.strip() for role in env.get("PAIR_ROLES", "").split(",") if role.strip())
    if unknown := roles - PAIR_ROLES:
        raise ConfigError(f"PAIR_ROLES ammette {', '.join(sorted(PAIR_ROLES))}, non {', '.join(sorted(unknown))}")
    if {"retry", "fallback"} <= roles:
        raise ConfigError("PAIR_ROLES: una corsa si rifà una volta sola, con retry oppure con fallback")
    if roles and not url:
        raise ConfigError("PAIR_ROLES richiede PARTNER_LLM_URL e PARTNER_MODEL")
    return roles


def _sampling(env: Mapping[str, str], key: str) -> tuple[tuple[str, float], ...]:
    """`key` as `name=value,...` (SAMPLING_RANGES), sorted by name; ConfigError naming the key otherwise."""
    given: dict[str, float] = {}
    for item in filter(None, (part.strip() for part in env.get(key, "").split(","))):
        name, _, value = (s.strip() for s in item.partition("="))
        if name not in SAMPLING_RANGES:
            raise ConfigError(f"{key}: {name!r} non è un parametro di campionamento ({', '.join(SAMPLING_RANGES)})")
        low, high = SAMPLING_RANGES[name]
        try:
            number = float(value)
        except ValueError as e:
            raise ConfigError(f"{key}: {name}={value!r} non è un numero") from e
        if not low <= number <= high:
            raise ConfigError(f"{key}: {name} va da {low:g} a {high:g}, non {value}")
        given[name] = int(number) if name == "top_k" else number
    return tuple(sorted(given.items()))


def _number(env: Mapping[str, str], key: str) -> int:
    """The integer in `key`, inside its RANGES; ConfigError naming the key and the range otherwise."""
    low, high = RANGES[key]
    try:
        value = int(env[key])
    except ValueError as e:
        raise ConfigError(f"{key}={env[key]!r} non è un numero intero (da {low} a {high})") from e
    if not low <= value <= high:
        raise ConfigError(f"{key}={value} fuori intervallo: da {low} a {high}")
    return value


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines, as systemd's EnvironmentFile reads them (comments and blank lines skipped)."""
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"')
    return values


def deploy_env(directory: Path = ENV_DIR) -> dict[str, str]:
    """The environment the API service runs with, for the evals and scripts started by hand on the host."""
    env: dict[str, str] = {}
    for name in ENV_FILES:
        path = directory / name
        if not path.exists():
            raise ConfigError(f"{path} non esiste: esegui deploy/install.sh")
        try:
            env |= read_env_file(path)
        except PermissionError as e:
            raise ConfigError(f"{path} non è leggibile (serve sudo)") from e
    return env


def api_url(env: Mapping[str, str]) -> str:
    return f"http://127.0.0.1:{env['API_PORT']}"


def llm_url(env: Mapping[str, str]) -> str:
    return f"http://127.0.0.1:{env['LLM_PORT']}"


@dataclass(frozen=True)
class Settings:
    llm_url: str
    api_token: str
    max_output_tokens: int
    max_steps: int
    document_budget_chars: int
    tool_result_budget_chars: int
    history_budget_chars: int
    max_body_bytes: int
    run_log: str
    legal_db: str
    lang_bias: str
    fascicoli_dir: str
    fascicolo_ttl_days: int
    access_keys: str
    operations_db: str = ""
    device_required: bool = False
    admin_token: str = dataclasses.field(default="", repr=False)
    admin_host: str = ""
    managed_access: bool = False
    capture_prompts: bool = False
    analytics_retention_days: int = 30
    watchdog_state: str = ""
    capability_llm_url: str = ""
    capability_model: str = ""
    voice_llm_url: str = ""
    voice_model: str = ""
    partner_llm_url: str = ""  # the pair's second model (PAIR_ROLES); the first model's own URL reads its work twice
    partner_model: str = ""
    partner_lang_bias: str = ""
    pair_roles: frozenset[str] = frozenset()
    sampling: tuple[tuple[str, float], ...] = ()  # LLM_SAMPLING, over kit/llm.SAMPLING for this model
    partner_sampling: tuple[tuple[str, float], ...] = ()  # PARTNER_SAMPLING, the second model's
    grammar_url: str = ""
    legal_query_planning: bool = False
    stream_reply: bool = False
    case_prewarm: bool = False
    stable_history: bool = False
    targeted_repair: bool = False
    edit_scope: bool = False
    norms_card_lines: bool = False
    short_analysis: bool = False
    intake_slot: bool = False
    intake_prefix: bool = False
    table_fill: bool = False
    # LEAN_HARNESS (rfc/063): the server keeps its invariants and leaves to the model what needs reading the request -
    # the gates, fixes and closing notes marked `reads_request` stay off.
    lean_harness: bool = False
    semantic_audit_mode: str = "off"
    intent_gate_mode: str = "off"
    planner_provider: str = "local"
    planner_owner_device: str = dataclasses.field(default="", repr=False)
    planner_socket: str = "/run/daylex-planner.sock"
    reading_workflow: bool = True
    web_search_provider: str = "off"
    brave_search_api_key: str = dataclasses.field(default="", repr=False)
    tool_timeout_s: float = TOOL_RESULT_TIMEOUT_S
    model: str = ""
    parallel: int = 0
    ctx_per_slot: int = 0
    llm_build: str = ""
    n_vocab: int = 0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """From the service's environment (or `env`). Raises ConfigError naming every key that is missing, or
        the first one outside its range (RANGES)."""
        env = os.environ if env is None else env
        keys = ("LLM_PORT", "API_TOKEN", "MAX_OUTPUT_TOKENS", "MAX_STEPS", "DOCUMENT_BUDGET_CHARS",
                "TOOL_RESULT_BUDGET_CHARS", "HISTORY_BUDGET_CHARS", "MAX_BODY_BYTES", "RUN_LOG", "LEGAL_DB",
                "LANG_BIAS", "FASCICOLI_DIR", "FASCICOLO_TTL_DAYS", "ACCESS_KEYS")
        if missing := [k for k in keys if not env.get(k)]:
            raise ConfigError(f"configurazione incompleta, mancano: {', '.join(missing)} (deploy/*.env)")
        if len(env["API_TOKEN"]) < 32:
            raise ConfigError("API_TOKEN troppo corto (almeno 32 caratteri)")
        for key in ("DEVICE_REQUIRED", "CAPTURE_PROMPTS"):
            if env.get(key, "off") not in ("on", "off"):
                raise ConfigError(f"{key} deve essere on oppure off")
        if env.get("DEVICE_REQUIRED") == "on" and not env.get("OPERATIONS_DB"):
            raise ConfigError("DEVICE_REQUIRED richiede OPERATIONS_DB")
        if env.get("MANAGED_ACCESS", "off") not in ("on", "off"):
            raise ConfigError("MANAGED_ACCESS deve essere on oppure off")
        if env.get("MANAGED_ACCESS") == "on" and not env.get("OPERATIONS_DB"):
            raise ConfigError("MANAGED_ACCESS richiede OPERATIONS_DB")
        admin = env.get("ADMIN_TOKEN", "")
        if admin and (len(admin) < 32 or admin == env["API_TOKEN"]):
            raise ConfigError("ADMIN_TOKEN deve avere almeno 32 caratteri ed essere distinto da API_TOKEN")
        try:
            retention = int(env.get("ANALYTICS_RETENTION_DAYS", "30"))
        except ValueError as exc:
            raise ConfigError("ANALYTICS_RETENTION_DAYS deve essere un intero") from exc
        if not 1 <= retention <= 365:
            raise ConfigError("ANALYTICS_RETENTION_DAYS deve essere tra 1 e 365")
        if bool(env.get("CAPABILITY_LLM_URL")) != bool(env.get("CAPABILITY_MODEL")):
            raise ConfigError("CAPABILITY_LLM_URL e CAPABILITY_MODEL devono essere configurati insieme")
        if bool(env.get("VOICE_PORT")) != bool(env.get("VOICE_MODEL")):
            raise ConfigError("VOICE_PORT e VOICE_MODEL devono essere configurati insieme")
        if env.get("VOICE_PORT"):
            _number(env, "VOICE_PORT")
        if env.get("LEGAL_QUERY_PLANNING", "off") not in ("on", "off"):
            raise ConfigError("LEGAL_QUERY_PLANNING deve essere on oppure off")
        if env.get("SEMANTIC_AUDIT_MODE", "off") not in ("off", "shadow"):
            raise ConfigError("SEMANTIC_AUDIT_MODE deve essere off o shadow")
        if env.get("INTENT_GATE_MODE", "off") not in ("off", "shadow", "enforce"):
            raise ConfigError("INTENT_GATE_MODE deve essere off, shadow o enforce")
        planner = env.get("PLANNER_PROVIDER", "local")
        if planner not in {"claude", "codex", "gemini", "local"}:
            raise ConfigError("PLANNER_PROVIDER deve essere claude, codex, gemini o local")
        if planner != "local":
            if env.get("WEB_SEARCH_PROVIDER", "off") != "off":
                raise ConfigError("La pianificazione privata richiede WEB_SEARCH_PROVIDER=off")
            if env.get("INTENT_GATE_MODE") != "enforce":
                raise ConfigError("La pianificazione cloud richiede INTENT_GATE_MODE=enforce")
            for name in ("CAPABILITY_LLM_URL", "GRAMMAR_URL"):
                try:
                    LocalBackend(env.get(name, ""))
                except ValueError as e:
                    raise ConfigError(f"{name} richiede un endpoint HTTP di loopback") from e
        if env.get("READING_WORKFLOW", "on") not in ("on", "off"):
            raise ConfigError("READING_WORKFLOW deve essere on oppure off")
        if env.get("LEAN_HARNESS", "off") not in ("on", "off"):
            raise ConfigError("LEAN_HARNESS deve essere on oppure off")
        if env.get("WEB_SEARCH_PROVIDER", "off") not in ("off", "auto", "brave", "duckduckgo"):
            raise ConfigError("WEB_SEARCH_PROVIDER deve essere off, auto, brave o duckduckgo")
        for key in RFC046_FLAGS:
            if env.get(key, "off") not in ("on", "off"):
                raise ConfigError(f"{key} deve essere on oppure off")
        _retrieval(env)
        pair_roles = _pair(env)
        if env.get("API_PORT"):
            _number(env, "API_PORT")
        _number(env, "LLM_PORT")
        return cls(
            llm_url=llm_url(env),
            api_token=env["API_TOKEN"],
            max_output_tokens=_number(env, "MAX_OUTPUT_TOKENS"),
            max_steps=_number(env, "MAX_STEPS"),
            document_budget_chars=_number(env, "DOCUMENT_BUDGET_CHARS"),
            tool_result_budget_chars=_number(env, "TOOL_RESULT_BUDGET_CHARS"),
            history_budget_chars=_number(env, "HISTORY_BUDGET_CHARS"),
            max_body_bytes=_number(env, "MAX_BODY_BYTES"),
            run_log=env["RUN_LOG"],
            legal_db=env["LEGAL_DB"],
            lang_bias=env["LANG_BIAS"],
            fascicoli_dir=env["FASCICOLI_DIR"],
            fascicolo_ttl_days=_number(env, "FASCICOLO_TTL_DAYS"),
            access_keys=env["ACCESS_KEYS"],
            operations_db=env.get("OPERATIONS_DB", ""),
            device_required=env.get("DEVICE_REQUIRED", "off") == "on",
            admin_token=admin,
            admin_host=env.get("ADMIN_HOST", ""),
            managed_access=env.get("MANAGED_ACCESS", "off") == "on",
            capture_prompts=env.get("CAPTURE_PROMPTS", "off") == "on",
            analytics_retention_days=retention,
            watchdog_state=env.get("WATCHDOG_STATE", ""),
            capability_llm_url=env.get("CAPABILITY_LLM_URL", ""),
            grammar_url=env.get("GRAMMAR_URL", ""),
            capability_model=env.get("CAPABILITY_MODEL", ""),
            voice_llm_url=f"http://127.0.0.1:{env['VOICE_PORT']}" if env.get("VOICE_PORT") and planner == "local" else "",
            voice_model=env.get("VOICE_MODEL", ""),
            partner_llm_url=env.get("PARTNER_LLM_URL", ""),
            partner_model=env.get("PARTNER_MODEL", ""),
            partner_lang_bias=env.get("PARTNER_LANG_BIAS", ""),
            pair_roles=pair_roles,
            sampling=_sampling(env, "LLM_SAMPLING"),
            partner_sampling=_sampling(env, "PARTNER_SAMPLING"),
            legal_query_planning=env.get("LEGAL_QUERY_PLANNING", "off") == "on",
            stream_reply=env.get("STREAM_REPLY", "off") == "on",
            case_prewarm=env.get("CASE_PREWARM", "off") == "on",
            semantic_audit_mode=env.get("SEMANTIC_AUDIT_MODE", "off"),
            intent_gate_mode=env.get("INTENT_GATE_MODE", "off"),
            planner_provider=planner,
            planner_owner_device=env.get("PLANNER_OWNER_DEVICE", ""),
            planner_socket=env.get("PLANNER_SOCKET", "/run/daylex-planner.sock"),
            reading_workflow=env.get("READING_WORKFLOW", "on") == "on",
            lean_harness=env.get("LEAN_HARNESS", "off") == "on",
            web_search_provider=env.get("WEB_SEARCH_PROVIDER", "off"),
            brave_search_api_key=env.get("BRAVE_SEARCH_API_KEY", ""),
            **{field: env.get(key, "off") == "on" for key, field in RFC046_FLAGS.items()},
        )

    def with_model_server(self, props: Mapping[str, object]) -> Settings:
        """The model server's own figures, from llama-server's GET /props (and its vocabulary size, n_vocab, 0 when
        the server did not say: see model_server_props)."""
        generation = props.get("default_generation_settings")
        ctx = generation.get("n_ctx") if isinstance(generation, dict) else None
        slots = props.get("total_slots")
        if not isinstance(ctx, int) or not isinstance(slots, int) or ctx <= 0 or slots <= 0:
            raise ConfigError(f"llama-server /props senza slot o contesto: total_slots={slots}, n_ctx={ctx}")
        if ctx <= self.max_output_tokens:
            raise ConfigError(f"contesto per slot ({ctx}) non maggiore di MAX_OUTPUT_TOKENS ({self.max_output_tokens})")
        vocab = props.get("n_vocab")
        return dataclasses.replace(self, model=str(props.get("model_alias") or ""), parallel=slots,
                                   ctx_per_slot=ctx, llm_build=str(props.get("build_info") or ""),
                                   n_vocab=vocab if isinstance(vocab, int) else 0)
