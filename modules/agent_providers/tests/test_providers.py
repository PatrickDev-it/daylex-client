"""The public contract, each wire through the real SDK with the network replaced by a recorded answer, and the child
process of the Claude Code login."""

import asyncio
import gc
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
import weakref
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agent_providers import (
    ANTHROPIC,
    DEEPSEEK,
    GEMINI,
    OPENAI,
    PROVIDERS,
    Failure,
    ProviderError,
    Remote,
    Wire,
    claude_code,
    compatible,
)
from agent_providers.claude_code import ClaudeCodeLogin


def _installed(*modules):
    try:
        return all(importlib.util.find_spec(m) for m in modules)
    except ModuleNotFoundError:
        return False


class ContractTests(unittest.TestCase):
    def setUp(self):
        # What the contract says needs no SDK: MissingSdkTests is the one that looks for it.
        patcher = patch("agent_providers._require")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_registry_names_each_provider_once_and_cannot_be_changed(self):
        self.assertEqual(sorted(PROVIDERS), ["anthropic", "deepseek", "gemini", "openai"])
        with self.assertRaises(TypeError):
            PROVIDERS["other"] = ANTHROPIC

    def test_a_key_never_appears_in_the_representation(self):
        self.assertNotIn("secret-value", repr(Remote(OPENAI, "a-model", "secret-value", timeout=1)))

    def test_a_keyed_provider_requires_a_key_and_a_local_one_does_not(self):
        with self.assertRaises(ValueError):
            Remote(ANTHROPIC, "a-model", timeout=1)
        with self.assertRaises(ValueError):
            Remote(ANTHROPIC, " ", "key", timeout=1)
        Remote(compatible("http://127.0.0.1:8080/v1", "local", keyed=False), "a-model", timeout=1)

    def test_a_deadline_is_the_callers_and_a_finite_positive_number(self):
        """rfc/080: no default hides a policy in the module."""
        with self.assertRaises(TypeError):
            Remote(OPENAI, "a-model", "key")
        for seconds in (0, -1, float("nan"), float("inf")):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                Remote(OPENAI, "a-model", "key", timeout=seconds)
        self.assertEqual(Remote(OPENAI, "a-model", "key", timeout=0.5).timeout, 0.5)

    def test_compatible_accepts_only_http_urls(self):
        for url in ("file:///etc/passwd", "ftp://host", "api.example.com"):
            with self.assertRaises(ValueError):
                compatible(url)
        self.assertEqual(compatible("https://gateway.example/v1/").base_url, "https://gateway.example/v1")

    def test_a_key_travels_over_https_or_to_this_machine_only(self):
        """rfc/085: over plain http a key is read by everyone on the way; a server on this machine is no way."""
        for url in ("http://gateway.example/v1", "http://127.0.0.1.example/v1", "http://localhost.example/v1",
                    "http://127.0.0.1@gateway.example/v1", "http://10.0.0.5:8080/v1", "http://[2001:db8::1]/v1",
                    "http://"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                compatible(url)
        for url in ("https://gateway.example/v1", "http://127.0.0.1:8080/v1", "http://127.1.2.3/v1",
                    "http://localhost:8080/v1", "http://[::1]:8080/v1"):
            with self.subTest(url=url):
                compatible(url)
        compatible("http://gateway.example/v1", keyed=False)  # no key, nothing to protect

    def test_status_codes_become_reasons_and_the_payload_is_dropped(self):
        for status, reason in ((401, Failure.CREDENTIAL), (403, Failure.CREDENTIAL), (429, Failure.RATE_LIMIT),
                               (500, Failure.UNAVAILABLE)):
            async def fail(remote, prompt, status=status):
                raise _SdkError(status)
            with self.subTest(status=status), patch.dict("agent_providers._SEND", {Wire.OPENAI_RESPONSES: fail}):
                with self.assertRaises(ProviderError) as caught:
                    asyncio.run(Remote(OPENAI, "a-model", "key", timeout=1)("hello"))
                self.assertIs(caught.exception.reason, reason)
                self.assertNotIn("secret", str(caught.exception))
                self.assertIsNone(caught.exception.__cause__)

    def test_a_failure_keeps_no_reference_to_the_sdk_exception(self):
        """rfc/079: `from None` only hides the exception: its `__context__` still held the request, and the key in
        its headers, for whoever walks the chain."""
        planted = []

        async def fail(remote, prompt):
            error = _SdkError(500)
            planted.append(weakref.ref(error))
            raise error

        with patch.dict("agent_providers._SEND", {Wire.OPENAI_RESPONSES: fail}), \
                self.assertRaises(ProviderError) as caught:
            asyncio.run(Remote(OPENAI, "a-model", "key", timeout=1)("hello"))
        gc.collect()
        self.assertIsNone(caught.exception.__context__)
        self.assertIsNone(caught.exception.__cause__)
        self.assertIsNone(planted[0](), "something the ProviderError holds still reaches the SDK exception")

    def test_a_call_that_outlives_its_deadline_fails_as_timeout(self):
        async def never(remote, prompt):
            await asyncio.sleep(3600)

        with patch.dict("agent_providers._SEND", {Wire.ANTHROPIC_MESSAGES: never}):
            started = time.monotonic()
            with self.assertRaises(ProviderError) as caught:
                asyncio.run(asyncio.wait_for(Remote(ANTHROPIC, "a-model", "key", timeout=0.2)("hello"), 5))
        self.assertIs(caught.exception.reason, Failure.TIMEOUT)
        self.assertLess(time.monotonic() - started, 0.2 + 1)
        self.assertIsNone(caught.exception.__context__)

    def test_an_empty_answer_is_a_failure(self):
        async def empty(remote, prompt):
            return "", "end_turn"
        with patch.dict("agent_providers._SEND", {Wire.ANTHROPIC_MESSAGES: empty}), \
                self.assertRaises(ProviderError) as caught:
            asyncio.run(Remote(ANTHROPIC, "a-model", "key", timeout=1)("hello"))
        self.assertIs(caught.exception.reason, Failure.EMPTY)

    def test_a_blank_answer_is_empty_in_every_transport_and_a_text_is_stripped(self):
        """rfc/083: whitespace is no answer, whichever transport gave it; the text keeps its inner whitespace."""
        whole = {ANTHROPIC: "end_turn", OPENAI: "completed", DEEPSEEK: "stop", GEMINI: "STOP"}
        for provider, stop in whole.items():
            for text, expected in (("  \n\t", None), ("\n ok  go \n", "ok  go")):
                async def answer(remote, prompt, text=text, stop=stop):
                    return text, stop
                with self.subTest(provider=provider.name, text=text), \
                        patch.dict("agent_providers._SEND", {provider.wire: answer}):
                    remote = Remote(provider, "a-model", "key", timeout=1)
                    if expected is not None:
                        self.assertEqual(asyncio.run(remote("hello")), expected)
                        continue
                    with self.assertRaises(ProviderError) as caught:
                        asyncio.run(remote("hello"))
                    self.assertIs(caught.exception.reason, Failure.EMPTY)
        for text, expected in (("  \n\t", None), ("\n ok  go \n", "ok  go")):
            with self.subTest(provider="claude code", text=text):
                report = _report(text)
                if expected is not None:
                    self.assertEqual(claude_code._answer(report, "claude-test-1"), expected)
                    continue
                with self.assertRaises(ProviderError) as caught:
                    claude_code._answer(report, "claude-test-1")
                self.assertIs(caught.exception.reason, Failure.EMPTY)

    def test_only_a_whole_answer_is_returned(self):
        """rfc/072: an answer cut by the output budget or blocked by a filter is never text. A stop reason no wire
        lists yet is TRUNCATED; a missing one is whole, as a Chat Completions server may omit it."""
        cases = ((ANTHROPIC, "end_turn", None), (ANTHROPIC, "stop_sequence", None),
                 (ANTHROPIC, "max_tokens", Failure.TRUNCATED), (ANTHROPIC, "pause_turn", Failure.TRUNCATED),
                 (ANTHROPIC, "model_context_window_exceeded", Failure.TRUNCATED),
                 (ANTHROPIC, "refusal", Failure.REFUSED), (ANTHROPIC, "a_reason_added_later", Failure.TRUNCATED),
                 (OPENAI, "completed", None), (OPENAI, None, None), (OPENAI, "max_output_tokens", Failure.TRUNCATED),
                 (OPENAI, "content_filter", Failure.REFUSED), (OPENAI, "failed", Failure.UNAVAILABLE),
                 (DEEPSEEK, "stop", None), (DEEPSEEK, None, None), (DEEPSEEK, "length", Failure.TRUNCATED),
                 (DEEPSEEK, "content_filter", Failure.REFUSED), (DEEPSEEK, "tool_calls", Failure.TRUNCATED),
                 (GEMINI, "STOP", None), (GEMINI, "MAX_TOKENS", Failure.TRUNCATED), (GEMINI, "SAFETY", Failure.REFUSED),
                 (GEMINI, "PROHIBITED_CONTENT", Failure.REFUSED), (GEMINI, "OTHER", Failure.TRUNCATED))
        for provider, stop, reason in cases:
            async def answer(remote, prompt, stop=stop):
                return "partial", stop
            with self.subTest(provider=provider.name, stop=stop), \
                    patch.dict("agent_providers._SEND", {provider.wire: answer}):
                remote = Remote(provider, "a-model", "key", timeout=1)
                if reason is None:
                    self.assertEqual(asyncio.run(remote("hello")), "partial")
                    continue
                with self.assertRaises(ProviderError) as caught:
                    asyncio.run(remote("hello"))
                self.assertIs(caught.exception.reason, reason)

    def test_a_blocked_answer_without_text_is_refused_not_empty(self):
        async def blocked(remote, prompt):
            return "", "SAFETY"
        with patch.dict("agent_providers._SEND", {Wire.GEMINI: blocked}), self.assertRaises(ProviderError) as caught:
            asyncio.run(Remote(GEMINI, "a-model", "key", timeout=1)("hello"))
        self.assertIs(caught.exception.reason, Failure.REFUSED)


class _SdkError(Exception):
    """An SDK's exception as the real ones are: the provider's words, and the request with the key in its headers."""

    def __init__(self, status):
        super().__init__("provider said: secret detail")
        self.status_code = status
        self.request = SimpleNamespace(headers={"authorization": "Bearer planted-key"})


class MissingSdkTests(unittest.TestCase):
    def test_a_missing_sdk_is_a_configuration_error_when_the_model_is_made(self):
        """rfc/085: a caller retries an outage; only an install fixes this, and it shows at start, not at a call."""
        cases = ((lambda: Remote(ANTHROPIC, "a-model", "key", timeout=1), ("anthropic",)),
                 (lambda: Remote(OPENAI, "a-model", "key", timeout=1), ("openai",)),
                 (lambda: Remote(DEEPSEEK, "a-model", "key", timeout=1), ("openai",)),
                 (lambda: Remote(GEMINI, "a-model", "key", timeout=1), ("google", "google.genai")),
                 (lambda: ClaudeCodeLogin("claude-test-1", timeout=1), ("claude_agent_sdk",)))
        for build, hidden in cases:
            with self.subTest(hidden=hidden), patch.dict("sys.modules", dict.fromkeys(hidden)), \
                    self.assertRaises(ImportError) as caught:
                build()
            self.assertIn("agent-providers[", str(caught.exception))


def _report(text="ok", stop="end_turn", *, error=None, failed=False, status=None, model="claude-test-1"):
    """What the child writes: the SDK's facts, never judged there."""
    return json.dumps({"model": model, "error": error,
                       "result": {"error": failed, "status": status, "stop": stop, "text": text}}).encode()


WHOLE = _report()


class ClaudeCodeLoginTests(unittest.TestCase):
    """The child process: what it inherits, where it runs, what it is sent, what it refuses before starting, and how
    its report is judged."""

    def setUp(self):
        patcher = patch("agent_providers.claude_code._require")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _spawn(self, login, prompt, returncode=0, answer=WHOLE, errors=b""):
        seen = {}

        class Sink:
            def __init__(self):
                self.data = b""

            def write(self, data):
                self.data += data

            async def drain(self):
                pass

            def close(self):
                pass

        def reader(data):
            stream = asyncio.StreamReader()
            stream.feed_data(data)
            stream.feed_eof()
            return stream

        class Child:
            def __init__(self):
                self.stdin, self.stdout, self.stderr = Sink(), reader(answer), reader(errors)
                self.returncode = returncode

            async def wait(self):
                return self.returncode

        async def spawn(*args, **kwargs):
            seen.update(args=args, child=Child(), **kwargs)
            return seen["child"]

        with patch("asyncio.create_subprocess_exec", spawn), \
                patch.dict("os.environ", {"ANTHROPIC_API_KEY": "parent-key", "HTTPS_PROXY": "http://proxy"}):
            result = asyncio.run(login(prompt))
        return result, seen

    def _failure(self, login, answer, **spawn):
        with self.assertRaises(ProviderError) as caught:
            self._spawn(login, "hello", answer=answer, **spawn)
        self.assertIsNone(caught.exception.__context__)
        self.assertIsNone(caught.exception.__cause__)
        return caught.exception.reason

    def test_the_child_inherits_no_key_proxy_or_working_folder(self):
        login = ClaudeCodeLogin("claude-test-1", "/home/someone/.claude", "low", timeout=5)
        answer, seen = self._spawn(login, "Name a fruit.")
        self.assertEqual(answer, "ok")
        self.assertNotIn("ANTHROPIC_API_KEY", seen["env"])
        self.assertNotIn("HTTPS_PROXY", seen["env"])
        self.assertEqual(seen["env"]["CLAUDE_CONFIG_DIR"], "/home/someone/.claude")
        self.assertEqual(seen["args"][1:3], ("-I", str(Path(claude_code.__file__).resolve())))
        self.assertFalse(Path(seen["cwd"]).exists())

    def test_the_request_goes_in_stdin_and_the_arguments_hold_only_the_configuration(self):
        """rfc/085: any local user reads a process's arguments; its stdin only the process does."""
        login = ClaudeCodeLogin("claude-test-1", "", "low", "Answer in verse.", "tests", 100, timeout=5)
        _, seen = self._spawn(login, "Name a fruit.")
        self.assertEqual(seen["args"][3:], ("claude-test-1", "low", "100"))
        self.assertEqual(claude_code._unframe(io.BytesIO(seen["child"].stdin.data), 100),
                         ("Answer in verse.", "tests", "Name a fruit."))

    def test_the_child_starts_in_a_group_of_its_own(self):
        _, seen = self._spawn(ClaudeCodeLogin("claude-test-1", timeout=5), "hello")
        self.assertEqual({key: seen[key] for key in claude_code._OWN_GROUP}, claude_code._OWN_GROUP)

    def test_a_request_is_read_back_as_it_was_written_and_never_past_its_limit(self):
        frame = claude_code._frame("Réponds.", "app", "Un fruit, s'il vous plaît.")
        self.assertEqual(claude_code._unframe(io.BytesIO(frame), 100),
                         ("Réponds.", "app", "Un fruit, s'il vous plaît."))
        self.assertIsNone(claude_code._unframe(io.BytesIO(frame), 5))  # a prompt over the limit
        self.assertIsNone(claude_code._unframe(io.BytesIO(frame[:6]), 100))  # a request cut inside its header
        self.assertIsNone(claude_code._unframe(io.BytesIO(frame[:2]), 100))  # and inside its size
        self.assertIsNone(claude_code._unframe(io.BytesIO(b"\xff\xff\xff\xff" + frame[4:]), 100))  # a header too big

    def test_an_oversized_prompt_is_refused_before_the_child_starts(self):
        with patch("asyncio.create_subprocess_exec") as spawn, self.assertRaises(ValueError):
            asyncio.run(ClaudeCodeLogin("claude-test-1", max_prompt_bytes=8, timeout=5)("more than eight bytes"))
        spawn.assert_not_called()

    def test_a_login_is_made_with_a_full_model_id_a_deadline_and_a_header_that_fits(self):
        """rfc/084: an alias names whichever model the CLI resolves it to, and the answer could not be checked."""
        for alias in ("opus", "sonnet", "haiku", "best", "opusplan", "opus[1m]", ""):
            with self.subTest(alias=alias), self.assertRaises(ValueError):
                ClaudeCodeLogin(alias, timeout=5)
        ClaudeCodeLogin("claude-test-1[1m]", timeout=5)
        with self.assertRaises(TypeError):
            ClaudeCodeLogin("claude-test-1")
        for seconds in (0, -1, float("nan"), float("inf")):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                ClaudeCodeLogin("claude-test-1", timeout=seconds)
        with self.assertRaises(ValueError):
            ClaudeCodeLogin("claude-test-1", system_prompt="x" * 70_000, timeout=5)

    def test_a_failed_child_is_unavailable_without_its_output(self):
        with self.assertRaises(ProviderError) as caught:
            self._spawn(ClaudeCodeLogin("claude-test-1", timeout=5), "hello", returncode=1, answer=b"secret detail",
                        errors=b"Traceback: secret detail in /home/someone/.claude")
        self.assertIs(caught.exception.reason, Failure.UNAVAILABLE)
        self.assertNotIn("secret", str(caught.exception))

    def test_a_child_that_dies_says_why_in_a_closed_reason(self):
        """rfc/085: its stderr was thrown away, and every death read as an outage. Only the start of it is kept, and
        only a reason it names ever leaves."""
        login = ClaudeCodeLogin("claude-test-1", timeout=5)
        for errors, reason in ((b"Not logged in \xc2\xb7 Please run /login", Failure.CREDENTIAL),
                               (b"Invalid API key", Failure.CREDENTIAL),
                               (b"Credit balance is too low", Failure.RATE_LIMIT),
                               (b"Claude Code not found: /somewhere", Failure.UNAVAILABLE),
                               (b"", Failure.UNAVAILABLE),
                               (b"x" * 5000 + b"Please run /login", Failure.UNAVAILABLE)):
            with self.subTest(errors=errors[:40]):
                self.assertIs(self._failure(login, b"", returncode=1, errors=errors), reason)

    def test_the_login_report_is_judged_like_any_answer(self):
        """03-12: the login's spent quota came back as an empty answer, and read as a model error for hours."""
        login = ClaudeCodeLogin("claude-test-1", timeout=5)
        for answer, reason in ((_report("", None, error="rate_limit", failed=True), Failure.RATE_LIMIT),
                               (_report("", None, error="billing_error", failed=True), Failure.RATE_LIMIT),
                               (_report("", None, error="authentication_failed", failed=True), Failure.CREDENTIAL),
                               (_report("", None, failed=True, status=429), Failure.RATE_LIMIT),
                               (_report("", None, failed=True, status=403), Failure.CREDENTIAL),
                               (_report("", None, failed=True, status=529), Failure.UNAVAILABLE),
                               (_report("API Error", None, error="server_error"), Failure.UNAVAILABLE),
                               (_report("cut", "max_tokens"), Failure.TRUNCATED),
                               (_report("no", "refusal"), Failure.REFUSED),
                               (_report(" "), Failure.EMPTY),
                               (b"", Failure.UNAVAILABLE), (b"not a report", Failure.UNAVAILABLE),
                               (json.dumps({"model": "", "error": None, "result": None}).encode(), Failure.UNAVAILABLE),
                               (_report(["ok"]), Failure.UNAVAILABLE)):
            with self.subTest(answer=answer):
                self.assertIs(self._failure(login, answer), reason)
        self.assertEqual(self._spawn(login, "hello", answer=_report(" ok\n", None))[0], "ok")

    def test_an_answer_from_another_claude_model_is_refused(self):
        """rfc/084: the CLI reports the model that answered with its context tag and, for a snapshot, its date; both
        name the model that was asked for, another model does not."""
        login = ClaudeCodeLogin("claude-test-1", timeout=5)
        for answered_by in ("claude-test-1", "claude-test-1[1m]", "claude-test-1-20261201",
                            "claude-test-1-20261201[1m]"):
            with self.subTest(answered_by=answered_by):
                self.assertEqual(self._spawn(login, "hello", answer=_report(model=answered_by))[0], "ok")
        for answered_by in ("claude-other-2", "claude-test-2", "claude-test-1-2026", "claude-test-1-beta", ""):
            with self.subTest(answered_by=answered_by):
                self.assertIs(self._failure(login, _report(model=answered_by)), Failure.UNAVAILABLE)
        dated = ClaudeCodeLogin("claude-test-1-20261201", timeout=5)
        self.assertEqual(self._spawn(dated, "hello", answer=_report(model="claude-test-1"))[0], "ok")


def _alive(pid):
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0]
    except FileNotFoundError:
        return False
    return state != "Z"


# A child that starts a grandchild, as the CLI is started by the child, and says both pids. In "ignore" mode neither
# leaves on SIGTERM.
GROUP = """
import os, signal, subprocess, sys, time
mode = sys.argv[2]
sleeper = "import time; time.sleep(30)"
if mode == "ignore":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    sleeper = "import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN); " + sleeper
grandchild = subprocess.Popen([sys.executable, "-c", sleeper])
with open(sys.argv[1] + ".new", "w") as pids:
    pids.write(f"{os.getpid()} {grandchild.pid}")
os.replace(sys.argv[1] + ".new", sys.argv[1])
time.sleep(30)
"""
# A child whose own child leaves, and says so, when it is asked to, and which leaves only after it: the ask must reach
# the group and not the launcher alone, for the grandchild to hear it before the kill.
GRACEFUL = """
import signal, subprocess, sys, time
def wait(*_):
    grandchild.wait()
    sys.exit(0)
signal.signal(signal.SIGTERM, wait)
grandchild = subprocess.Popen([sys.executable, "-c", '''
import signal, sys, time
def leave(*_):
    open(sys.argv[1] + ".left", "w").write("asked")
    sys.exit(0)
signal.signal(signal.SIGTERM, leave)
open(sys.argv[1], "w").write("ready")
time.sleep(30)
''', sys.argv[1]])
time.sleep(30)
"""
# A child that fails with a long diagnosis, longer than the pipe holds: it ends only if the parent keeps reading.
TALKATIVE = "import sys; sys.stderr.write(sys.argv[1] + 'x' * 1_000_000 + sys.argv[2]); sys.exit(1)"


@unittest.skipUnless(os.name == "posix" and Path("/proc/self/stat").exists(), "process groups, read through /proc")
class ChildProcessTests(unittest.IsolatedAsyncioTestCase):
    """A real child, in place of the one that asks the SDK, for what only a process can show."""

    def setUp(self):
        patcher = patch("agent_providers.claude_code._require")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _child(self, script, *args):
        start = asyncio.create_subprocess_exec

        async def spawn(*_command, **kwargs):
            return await start(sys.executable, "-c", script, *args, **kwargs)
        return patch("asyncio.create_subprocess_exec", spawn)

    async def _pids(self, path):
        for _ in range(200):
            if path.exists():
                return [int(pid) for pid in path.read_text().split()]
            await asyncio.sleep(0.05)
        self.fail("the child never started its grandchild")

    async def test_cancelling_a_call_ends_every_process_it_started(self):
        """rfc/081: the CLI the child starts held the login and spent its quota until it ended by itself."""
        with tempfile.TemporaryDirectory() as folder, self._child(GROUP, str(Path(folder, "pids")), "term"):
            call = asyncio.create_task(ClaudeCodeLogin("claude-test-1", timeout=30)("hello"))
            pids = await self._pids(Path(folder, "pids"))
            self.assertTrue(all(_alive(pid) for pid in pids))
            call.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await call
        await asyncio.sleep(1)
        self.assertEqual([pid for pid in pids if _alive(pid)], [])

    async def test_a_child_is_asked_to_leave_before_it_is_killed(self):
        with tempfile.TemporaryDirectory() as folder, self._child(GRACEFUL, str(Path(folder, "state"))):
            call = asyncio.create_task(ClaudeCodeLogin("claude-test-1", timeout=30)("hello"))
            for _ in range(200):
                if Path(folder, "state").exists():
                    break
                await asyncio.sleep(0.05)
            self.assertTrue(Path(folder, "state").exists(), "the grandchild never started")
            call.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await call
            self.assertEqual(Path(folder, "state.left").read_text(), "asked")

    async def test_a_deadline_ends_the_group_though_its_members_ignore_sigterm(self):
        for mode in ("term", "ignore"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder, \
                    self._child(GROUP, str(Path(folder, "pids")), mode):
                started = time.monotonic()
                with self.assertRaises(ProviderError) as caught:
                    await asyncio.wait_for(ClaudeCodeLogin("claude-test-1", timeout=1.5)("hello"), 10)
                self.assertLess(time.monotonic() - started, 1.5 + 1)
                pids = await self._pids(Path(folder, "pids"))
                await asyncio.sleep(0.2)
                self.assertEqual([pid for pid in pids if _alive(pid)], [])
            self.assertIs(caught.exception.reason, Failure.TIMEOUT)
            self.assertIsNone(caught.exception.__context__)

    async def test_a_child_that_talks_much_never_blocks_and_never_leaves_its_words(self):
        login = ClaudeCodeLogin("claude-test-1", timeout=30)
        for diagnosis, reason in (("Please run /login ", Failure.CREDENTIAL), ("", Failure.UNAVAILABLE)):
            with self.subTest(diagnosis=diagnosis), self._child(TALKATIVE, diagnosis, "secret detail"):
                with self.assertRaises(ProviderError) as caught:
                    await login("hello")
                self.assertIs(caught.exception.reason, reason)
                self.assertNotIn("secret", str(caught.exception))


@unittest.skipUnless(_installed("claude_agent_sdk"), "install the claude-code extra")
class ClaudeCodeChildTests(unittest.IsolatedAsyncioTestCase):
    """What the child reports from the SDK's real message types, with the CLI replaced by recorded messages."""

    async def _report(self, *messages, then=None):
        from agent_providers.claude_code import _query

        async def query(prompt, options):
            for message in messages:
                yield message
            if then:
                raise then

        with patch("claude_agent_sdk.query", query):
            return json.dumps(await _query("claude-test-1", "low", "Answer.", "tests", "hello")).encode()

    async def test_a_whole_answer_and_the_model_that_gave_it(self):
        from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

        report = await self._report(
            AssistantMessage(content=[TextBlock(text="ok")], model="claude-test-1", stop_reason="end_turn"),
            ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
                          session_id="s", stop_reason="end_turn", result="ok"))
        self.assertEqual(claude_code._answer(report, "claude-test-1"), "ok")

    async def test_a_spent_quota_reaches_the_parent_as_its_reason_without_its_text(self):
        from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

        report = await self._report(
            AssistantMessage(content=[TextBlock(text="secret detail")], model="<synthetic>", error="rate_limit"),
            ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=True, num_turns=1,
                          session_id="s", result="secret detail", api_error_status=429))
        self.assertNotIn(b"secret", report)
        with self.assertRaises(ProviderError) as caught:
            claude_code._answer(report, "claude-test-1")
        self.assertIs(caught.exception.reason, Failure.RATE_LIMIT)

    async def test_the_exit_the_cli_makes_after_an_error_result_does_not_hide_the_result(self):
        """The CLI exits non-zero after a result that is an error, and the SDK raises a `ResultError` for it: the
        report was complete by then, and the parent judges the status it holds."""
        from claude_agent_sdk import ProcessError, ResultError, ResultMessage

        result = ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=True, num_turns=1,
                               session_id="s", result="secret detail", api_error_status=429)
        report = await self._report(result, then=ResultError("Claude Code returned an error result", exit_code=1))
        with self.assertRaises(ProviderError) as caught:
            claude_code._answer(report, "claude-test-1")
        self.assertIs(caught.exception.reason, Failure.RATE_LIMIT)
        with self.assertRaises(ProcessError):  # a CLI that died before any result leaves no report
            await self._report(then=ProcessError("Command failed", exit_code=1))


ANTHROPIC_ANSWER = {"id": "msg_test", "type": "message", "role": "assistant", "model": "test-model",
                    "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
                    "usage": {"input_tokens": 1, "output_tokens": 1}}
RESPONSES_ANSWER = {"id": "resp_test", "object": "response", "created_at": 0, "model": "test-model",
                    "output": [{"id": "m", "type": "message", "role": "assistant", "status": "completed",
                                "content": [{"type": "output_text", "text": "ok", "annotations": []}]}]}
CHAT_ANSWER = {"id": "c", "object": "chat.completion", "created": 0, "model": "test-model",
               "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}]}
GEMINI_ANSWER = {"candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}, "finishReason": "STOP"}]}
REFUSAL = {"type": "refusal", "refusal": "I cannot help with that."}


def _responses(*content):
    return RESPONSES_ANSWER | {"output": [RESPONSES_ANSWER["output"][0] | {"content": list(content)}]}


def _chat(**message):
    return CHAT_ANSWER | {"choices": [CHAT_ANSWER["choices"][0] | {"message": {"role": "assistant", **message}}]}


@unittest.skipUnless(_installed("anthropic", "openai", "httpx2", "google.genai"),
                     "install the anthropic, openai and gemini extras")
class WireTests(unittest.IsolatedAsyncioTestCase):
    """The request each SDK really builds: host, path, the prompt in the body, no tools, no stored conversation, the
    caller's deadline and no retries; and where each SDK puts the reason an answer stopped."""

    async def _exchange(self, remote, response, status=200):
        import httpx2

        self.sent = requests = []

        async def send(client, request, **kwargs):
            requests.append(request)
            return httpx2.Response(status, json=response, request=request)

        with patch.object(httpx2.AsyncClient, "send", send):
            answer = await remote("A synthetic prompt about a garden.")
        request, = requests
        return answer, request, json.loads(request.content)

    async def _stopped(self, remote, response, status=200):
        with self.assertRaises(ProviderError) as caught:
            await self._exchange(remote, response, status)
        return caught.exception.reason

    async def test_anthropic_messages(self):
        answer, request, body = await self._exchange(Remote(ANTHROPIC, "test-model", "fake-key", 1024, timeout=7),
                                                     ANTHROPIC_ANSWER)
        self.assertEqual((answer, request.url.host), ("ok", "api.anthropic.com"))
        self.assertTrue(request.url.path.endswith("/messages"))
        self.assertEqual((body["max_tokens"], body["messages"][0]["content"]),
                         (1024, "A synthetic prompt about a garden."))
        self.assertNotIn("tools", body)
        self.assertEqual(request.extensions["timeout"]["read"], 7)
        remote = Remote(ANTHROPIC, "test-model", "fake-key", timeout=7)
        for stop, reason in (("max_tokens", Failure.TRUNCATED), ("refusal", Failure.REFUSED)):
            with self.subTest(stop=stop):
                self.assertIs(await self._stopped(remote, ANTHROPIC_ANSWER | {"stop_reason": stop}), reason)

    async def test_openai_responses_are_never_stored(self):
        answer, request, body = await self._exchange(Remote(OPENAI, "test-model", "fake-key", timeout=7),
                                                     RESPONSES_ANSWER)
        self.assertEqual((answer, request.url.host), ("ok", "api.openai.com"))
        self.assertTrue(request.url.path.endswith("/responses"))
        self.assertFalse(body["store"])
        self.assertEqual(body["input"], "A synthetic prompt about a garden.")
        self.assertNotIn("tools", body)
        self.assertEqual(request.extensions["timeout"]["read"], 7)
        remote = Remote(OPENAI, "test-model", "fake-key", timeout=7)
        self.assertEqual((await self._exchange(remote, RESPONSES_ANSWER | {"status": "completed"}))[0], "ok")
        for change, reason in (({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}},
                                Failure.TRUNCATED),
                               ({"status": "incomplete", "incomplete_details": {"reason": "content_filter"}},
                                Failure.REFUSED),
                               ({"status": "incomplete"}, Failure.TRUNCATED),
                               ({"status": "failed"}, Failure.UNAVAILABLE)):
            with self.subTest(change=change):
                self.assertIs(await self._stopped(remote, RESPONSES_ANSWER | change), reason)

    async def test_chat_completions_for_deepseek_and_a_local_server(self):
        for remote, host in ((Remote(DEEPSEEK, "test-model", "fake-key", json=True, timeout=7), "api.deepseek.com"),
                             (Remote(compatible("http://127.0.0.1:8080/v1", keyed=False), "test-model", timeout=7),
                              "127.0.0.1")):
            with self.subTest(host=host):
                answer, request, body = await self._exchange(remote, CHAT_ANSWER)
                self.assertEqual((answer, request.url.host), ("ok", host))
                self.assertTrue(request.url.path.endswith("/chat/completions"))
                self.assertEqual(body["messages"], [{"role": "user", "content": "A synthetic prompt about a garden."}])
                self.assertEqual("response_format" in body, remote.json)
                self.assertNotIn("tools", body)
                self.assertEqual(request.extensions["timeout"]["read"], 7)
        remote = Remote(DEEPSEEK, "test-model", "fake-key", timeout=7)
        for stop, reason in (("length", Failure.TRUNCATED), ("content_filter", Failure.REFUSED)):
            with self.subTest(stop=stop):
                choice = CHAT_ANSWER["choices"][0] | {"finish_reason": stop}
                self.assertIs(await self._stopped(remote, CHAT_ANSWER | {"choices": [choice]}), reason)

    async def test_gemini_asks_for_json_when_told(self):
        answer, request, body = await self._exchange(Remote(GEMINI, "test-model", "fake-key", json=True, timeout=7),
                                                     GEMINI_ANSWER)
        self.assertEqual((answer, request.url.host), ("ok", "generativelanguage.googleapis.com"))
        self.assertTrue(request.url.path.endswith(":generateContent"))
        self.assertEqual(body["contents"][0]["parts"][0]["text"], "A synthetic prompt about a garden.")
        self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")
        self.assertEqual(request.headers["x-server-timeout"], "7")
        remote = Remote(GEMINI, "test-model", "fake-key", timeout=7)
        candidate = GEMINI_ANSWER["candidates"][0]
        for response, reason in (({"candidates": [candidate | {"finishReason": "MAX_TOKENS"}]}, Failure.TRUNCATED),
                                 ({"candidates": [candidate | {"finishReason": "SAFETY"}]}, Failure.REFUSED),
                                 ({"promptFeedback": {"blockReason": "SAFETY"}}, Failure.REFUSED)):
            with self.subTest(response=response):
                self.assertIs(await self._stopped(remote, response), reason)

    async def test_no_sdk_asks_a_second_time(self):
        """rfc/080: the caller's deadline is the whole call, and its retries are the caller's."""
        for remote in (Remote(ANTHROPIC, "test-model", "fake-key", timeout=7),
                       Remote(OPENAI, "test-model", "fake-key", timeout=7),
                       Remote(DEEPSEEK, "test-model", "fake-key", timeout=7),
                       Remote(GEMINI, "test-model", "fake-key", timeout=7)):
            with self.subTest(provider=remote.provider.name):
                self.assertIs(await self._stopped(remote, {"error": {"message": "overloaded"}}, status=503),
                              Failure.UNAVAILABLE)
                self.assertEqual(len(self.sent), 1)

    async def test_an_openai_refusal_is_refused_not_empty(self):
        """rfc/082: both APIs give a refusal beside an empty text, under a normal status and finish reason."""
        responses = Remote(OPENAI, "test-model", "fake-key", timeout=7)
        chat = Remote(DEEPSEEK, "test-model", "fake-key", timeout=7)
        for remote, refused in ((responses, _responses(REFUSAL)),
                                (responses, _responses(RESPONSES_ANSWER["output"][0]["content"][0], REFUSAL)),
                                (chat, _chat(content=None, refusal="I cannot help with that.")),
                                (chat, _chat(content="partial", refusal="I cannot help with that."))):
            with self.subTest(wire=remote.provider.wire, refused=refused):
                self.assertIs(await self._stopped(remote, refused), Failure.REFUSED)
        self.assertEqual((await self._exchange(chat, _chat(content="ok", refusal=None)))[0], "ok")
        self.assertEqual((await self._exchange(chat, _chat(content="ok", refusal="")))[0], "ok")

    async def test_a_blank_answer_is_empty_in_every_wire(self):
        blank = {ANTHROPIC: ANTHROPIC_ANSWER | {"content": [{"type": "text", "text": " \n"}]},
                 OPENAI: _responses({"type": "output_text", "text": "\n\t ", "annotations": []}),
                 DEEPSEEK: _chat(content="  \n"),
                 GEMINI: {"candidates": [{"content": {"role": "model", "parts": [{"text": " \n "}]},
                                          "finishReason": "STOP"}]}}
        for provider, response in blank.items():
            with self.subTest(provider=provider.name):
                self.assertIs(await self._stopped(Remote(provider, "test-model", "fake-key", timeout=7), response),
                              Failure.EMPTY)
        padded = ANTHROPIC_ANSWER | {"content": [{"type": "text", "text": "\n ok \n"}]}
        remote = Remote(ANTHROPIC, "test-model", "fake-key", timeout=7)
        self.assertEqual((await self._exchange(remote, padded))[0], "ok")


if __name__ == "__main__":
    unittest.main()
