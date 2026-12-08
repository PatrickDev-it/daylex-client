"""A Claude model through the official Claude Agent SDK and the login already stored on this machine, in a clean,
tool-free child process.

Anthropic's Agent SDK documentation (read 2026-11-27): "Unless previously approved, Anthropic does not allow third
party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude
Agent SDK." Use this for the signed-in owner's own work, or with that approval; serve anyone else with `Remote` and
an API key.

The child only reports what the SDK said, as JSON; the parent judges it like any other answer, so a login error, a
spent quota or a cut answer is a `ProviderError` and never text. The child imports this package and the SDK from the
interpreter's own site-packages, where the `claude-code` extra installs both. It reads its request from stdin, never
from its arguments, which any local user can read: the system prompt and the client's name travel in a length-prefixed
header before the prompt. It runs in a process group of its own, and a call that is cancelled or outlives its deadline
ends the whole group, the CLI the SDK started with it."""

from __future__ import annotations

__all__ = ["ClaudeCodeLogin"]

import asyncio
import contextlib
import json
import os
import re
import signal
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from agent_providers import Failure, ProviderError, Wire, _deadline, _failure, _judge, _require

# What the child inherits: enough to start and find its login, and none of the parent's keys, proxies, model
# overrides or hooks.
_ENV_KEPT = frozenset({"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
                       "TMPDIR", "LANG", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"})
# The SDK's own error kinds that say more than the HTTP status; any other is judged by the status.
_LOGIN_ERRORS = {"authentication_failed": Failure.CREDENTIAL, "rate_limit": Failure.RATE_LIMIT,
                 "billing_error": Failure.RATE_LIMIT}
# A child that dies before it reports leaves its reason on stderr, in the words of the CLI and the SDK. The parent keeps
# the first `_STDERR_BYTES` of it, looks for these and returns the failure of the first it finds, else UNAVAILABLE:
# the text itself, which may hold paths or account data, never leaves.
_STDERR_BYTES = 4096
_CHILD_STDERR = ((b"Please run /login", Failure.CREDENTIAL), (b"Not logged in", Failure.CREDENTIAL),
                 (b"Invalid API key", Failure.CREDENTIAL), (b"OAuth token has expired", Failure.CREDENTIAL),
                 (b"Credit balance is too low", Failure.RATE_LIMIT))
# The request on the child's stdin: the size of a header (four bytes, big endian), the header (JSON: the system prompt
# and the client's name), then the prompt up to the caller's limit.
_LENGTH = struct.Struct(">I")
_HEADER_BYTES = 65_536
# A child that ignores SIGTERM has this long to leave before the group is killed.
_TERM_GRACE = 0.5
_OWN_GROUP = ({"start_new_session": True} if os.name == "posix"
              else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP})
# The CLI says which model answered with the context tag the request carried and, for a snapshot, its date.
_SNAPSHOT = re.compile(r"(-\d{8})?(\[1m\])?\Z")


@dataclass(frozen=True)
class ClaudeCodeLogin:
    """`model` is a full model ID, never an alias: the answer must come from the model that was asked for, and an
    alias names whichever one the CLI resolves it to. `timeout` is the whole call's deadline in seconds, the caller's
    to give: the call then fails as TIMEOUT and its child's whole process group is ended."""

    model: str
    config_dir: str = ""  # the Claude Code home holding the login; empty for the user's default one
    effort: str = "high"
    system_prompt: str = "Answer with only what the request asks for."
    client_app: str = "agent-providers"
    max_prompt_bytes: int = 65_536
    timeout: float = field(kw_only=True)

    def __post_init__(self) -> None:
        if not self.model.startswith("claude-"):
            raise ValueError("model must be a full model ID (claude-...), not an alias")
        _deadline(self.timeout)
        _header(self.system_prompt, self.client_app)
        _require("claude_agent_sdk", "claude-code")

    async def __call__(self, prompt: str) -> str:
        if len(prompt.encode("utf-8")) > self.max_prompt_bytes:
            raise ValueError("prompt over max_prompt_bytes")
        env = {key: value for key, value in os.environ.items() if key.upper() in _ENV_KEPT}
        env.update(CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")
        if self.config_dir:
            env["CLAUDE_CONFIG_DIR"] = self.config_dir
        with tempfile.TemporaryDirectory() as work:
            process = None
            finished = False
            try:
                async with asyncio.timeout(self.timeout):
                    process = await asyncio.create_subprocess_exec(
                        sys.executable, "-I", str(Path(__file__).resolve()), self.model, self.effort,
                        str(self.max_prompt_bytes), cwd=work, env=env, stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, **_OWN_GROUP)
                    output, errors = await _exchange(process, _frame(self.system_prompt, self.client_app, prompt))
                    finished = True
            except TimeoutError:
                pass  # raised below, outside the `except`: the failure keeps no reference to this one
            finally:
                if process is not None and not finished:  # a deadline or a cancellation: nothing may outlive it
                    await _end_group(process)
            if not finished:
                raise ProviderError(Failure.TIMEOUT)
            if process.returncode:
                raise ProviderError(_child_failure(errors))
        return _answer(output, self.model)


def _header(system_prompt: str, client_app: str) -> bytes:
    header = json.dumps({"system_prompt": system_prompt, "client_app": client_app}).encode("utf-8")
    if len(header) > _HEADER_BYTES:
        raise ValueError("system_prompt and client_app over the header's limit")
    return header


def _frame(system_prompt: str, client_app: str, prompt: str) -> bytes:
    """The child's stdin: what `_unframe` reads."""
    header = _header(system_prompt, client_app)
    return _LENGTH.pack(len(header)) + header + prompt.encode("utf-8")


def _unframe(stream: BinaryIO, limit: int) -> tuple[str, str, str] | None:
    """The system prompt, the client's name and the prompt that `_frame` wrote, read from `stream`; None when the
    request is cut or the prompt is over `limit` bytes."""
    size = stream.read(_LENGTH.size)
    if len(size) < _LENGTH.size or (length := _LENGTH.unpack(size)[0]) > _HEADER_BYTES:
        return None
    header, prompt = stream.read(length), stream.read(limit + 1)
    if len(header) < length or len(prompt) > limit:
        return None
    fields = json.loads(header)
    return fields["system_prompt"], fields["client_app"], prompt.decode("utf-8")


async def _exchange(process: asyncio.subprocess.Process, request: bytes) -> tuple[bytes, bytes]:
    """The child's stdout, and the start of its stderr, once it has read `request` and ended."""
    async def send() -> None:
        with contextlib.suppress(ConnectionError):  # a child that ended without reading its request
            process.stdin.write(request)
            await process.stdin.drain()
        process.stdin.close()

    _, output, errors, _ = await asyncio.gather(send(), process.stdout.read(), _kept(process.stderr, _STDERR_BYTES),
                                                process.wait())
    return output, errors


async def _kept(stream: asyncio.StreamReader, limit: int) -> bytes:
    """The first `limit` bytes of `stream`; the rest is read and dropped, so a talkative child never blocks."""
    kept = bytearray()
    while chunk := await stream.read(65_536):
        kept += chunk[:limit - len(kept)]
    return bytes(kept)


def _child_failure(errors: bytes) -> Failure:
    """What a child that ended without a report amounts to, from the start of its stderr."""
    return next((failure for marker, failure in _CHILD_STDERR if marker in errors), Failure.UNAVAILABLE)


async def _end_group(process: asyncio.subprocess.Process) -> None:
    """End the child and everything it started: SIGTERM to its process group, a moment to leave, then SIGKILL to the
    group. Killing the launcher alone leaves the CLI it started running, holding the login and spending its quota.
    Where there are no process groups, `taskkill /T` ends the tree."""
    if os.name != "posix":
        with contextlib.suppress(OSError):
            killer = await asyncio.create_subprocess_exec("taskkill", "/F", "/T", "/PID", str(process.pid),
                                                          stdout=asyncio.subprocess.DEVNULL,
                                                          stderr=asyncio.subprocess.DEVNULL)
            await killer.wait()
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        return
    with contextlib.suppress(OSError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        async with asyncio.timeout(_TERM_GRACE):
            await process.wait()
    except TimeoutError:
        pass
    finally:  # a member of the group can outlive its launcher or ignore SIGTERM
        with contextlib.suppress(OSError):
            os.killpg(process.pid, signal.SIGKILL)
    await process.wait()


def _identity(model: str) -> str:
    """The model a name stands for: without the context tag and the date of a snapshot, which the CLI treats as the
    same model."""
    return _SNAPSHOT.sub("", model)


def _answer(output: bytes, model: str) -> str:
    """The child's report as the answer, or the `ProviderError` it amounts to. A report that is not one is
    UNAVAILABLE: the child stopped before the SDK answered."""
    try:
        report = json.loads(output)
        result, error, answered_by = report["result"], report["error"], report["model"]
        failed, status, stop, text = result["error"], result["status"], result["stop"], result["text"]
        valid = (isinstance(text, str) and isinstance(answered_by, str) and isinstance(error, str | None)
                 and isinstance(status, int | None) and isinstance(stop, str | None))
    except (ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        raise ProviderError(Failure.UNAVAILABLE)
    if failed or error:
        raise ProviderError(_LOGIN_ERRORS.get(error) or _failure(status))
    if _identity(answered_by) != _identity(model):
        raise ProviderError(Failure.UNAVAILABLE)  # the login answered with a model other than the one asked for
    return _judge(Wire.ANTHROPIC_MESSAGES, stop, text)


async def _query(model: str, effort: str, system_prompt: str, client_app: str, prompt: str) -> dict:
    """What the SDK said, for the parent to judge: an error result's text never leaves the child."""
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ProcessError, ResultMessage, TextBlock, query

    options = ClaudeAgentOptions(model=model, effort=effort, tools=[], permission_mode="dontAsk", setting_sources=[],
                                 strict_mcp_config=True, max_turns=1, client_app=client_app,
                                 system_prompt=system_prompt,
                                 extra_args={"safe-mode": None, "disable-slash-commands": None,
                                             "no-session-persistence": None, "no-chrome": None})
    report = {"model": "", "error": None, "result": None}
    try:
        async for message in query(prompt=prompt, options=options):
            if isinstance(message, AssistantMessage):
                if any(isinstance(block, TextBlock) for block in message.content):
                    report["model"] = message.model
                report["error"] = message.error or report["error"]
            if isinstance(message, ResultMessage):
                report["result"] = {"error": message.is_error, "status": message.api_error_status,
                                    "stop": message.stop_reason,
                                    "text": "" if message.is_error else message.result or ""}
    except ProcessError:
        # The CLI exits non-zero after a result that is an error, and the SDK then raises (a `ResultError`): the report
        # holds what it said. A CLI that died before any result leaves nothing to report.
        if report["result"] is None:
            raise
    return report


if __name__ == "__main__":
    model, effort, limit = sys.argv[1:4]
    request = _unframe(sys.stdin.buffer, int(limit))
    if request is None:
        sys.exit(1)
    report = asyncio.run(_query(model, effort, *request))
    sys.stdout.buffer.write(json.dumps(report).encode("utf-8"))
