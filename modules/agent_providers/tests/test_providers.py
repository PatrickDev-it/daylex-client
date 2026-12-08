"""The public contract, and each wire through the real SDK with the network replaced by a recorded answer."""

import asyncio
import importlib.util
import json
import unittest
from pathlib import Path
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
    compatible,
)


def _installed(*modules):
    try:
        return all(importlib.util.find_spec(m) for m in modules)
    except ModuleNotFoundError:
        return False


class ContractTests(unittest.TestCase):
    def test_registry_names_each_provider_once_and_cannot_be_changed(self):
        self.assertEqual(sorted(PROVIDERS), ["anthropic", "deepseek", "gemini", "openai"])
        with self.assertRaises(TypeError):
            PROVIDERS["other"] = ANTHROPIC

    def test_a_key_never_appears_in_the_representation(self):
        self.assertNotIn("secret-value", repr(Remote(OPENAI, "a-model", "secret-value")))

    def test_a_keyed_provider_requires_a_key_and_a_local_one_does_not(self):
        with self.assertRaises(ValueError):
            Remote(ANTHROPIC, "a-model")
        with self.assertRaises(ValueError):
            Remote(ANTHROPIC, " ", "key")
        Remote(compatible("http://127.0.0.1:8080/v1", "local", keyed=False), "a-model")

    def test_compatible_accepts_only_http_urls(self):
        for url in ("file:///etc/passwd", "ftp://host", "api.example.com"):
            with self.assertRaises(ValueError):
                compatible(url)
        self.assertEqual(compatible("https://gateway.example/v1/").base_url, "https://gateway.example/v1")

    def test_a_missing_sdk_is_an_unavailable_provider_not_an_import_error(self):
        remote = Remote(GEMINI, "a-model", "key")
        with patch.dict("sys.modules", {"google": None, "google.genai": None}),                 self.assertRaises(ProviderError) as caught:
            asyncio.run(remote("hello"))
        self.assertIs(caught.exception.reason, Failure.UNAVAILABLE)

    def test_status_codes_become_reasons_and_the_payload_is_dropped(self):
        class Refused(Exception):
            def __init__(self, status):
                super().__init__("provider said: secret detail")
                self.status_code = status

        for status, reason in ((401, Failure.CREDENTIAL), (403, Failure.CREDENTIAL), (429, Failure.RATE_LIMIT),
                               (500, Failure.UNAVAILABLE)):
            async def fail(remote, prompt, status=status):
                raise Refused(status)
            with self.subTest(status=status), patch.dict("agent_providers._SEND", {Wire.OPENAI_RESPONSES: fail}):
                with self.assertRaises(ProviderError) as caught:
                    asyncio.run(Remote(OPENAI, "a-model", "key")("hello"))
                self.assertIs(caught.exception.reason, reason)
                self.assertNotIn("secret", str(caught.exception))
                self.assertIsNone(caught.exception.__cause__)

    def test_an_empty_answer_is_a_failure(self):
        async def empty(remote, prompt):
            return "", "end_turn"
        with patch.dict("agent_providers._SEND", {Wire.ANTHROPIC_MESSAGES: empty}),                 self.assertRaises(ProviderError) as caught:
            asyncio.run(Remote(ANTHROPIC, "a-model", "key")("hello"))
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
                remote = Remote(provider, "a-model", "key")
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
            asyncio.run(Remote(GEMINI, "a-model", "key")("hello"))
        self.assertIs(caught.exception.reason, Failure.REFUSED)


def _report(text="ok", stop="end_turn", *, error=None, failed=False, status=None, model="a-model"):
    """What the child writes: the SDK's facts, never judged there."""
    return json.dumps({"model": model, "error": error,
                       "result": {"error": failed, "status": status, "stop": stop, "text": text}}).encode()


WHOLE = _report()


class ClaudeCodeLoginTests(unittest.TestCase):
    """The child process: what it inherits, where it runs, what it refuses before starting, and how its report is
    judged."""

    def _spawn(self, login, prompt, returncode=0, answer=WHOLE):
        seen = {}

        class Child:
            def __init__(self):
                self.returncode = None

            async def communicate(self, payload):
                seen["stdin"] = payload
                self.returncode = returncode
                return answer, b""

        async def spawn(*args, **kwargs):
            seen.update(args=args, **kwargs)
            return Child()

        with patch("asyncio.create_subprocess_exec", spawn),                 patch.dict("os.environ", {"ANTHROPIC_API_KEY": "parent-key", "HTTPS_PROXY": "http://proxy"}):
            result = asyncio.run(login(prompt))
        return result, seen

    def _failure(self, login, answer):
        with self.assertRaises(ProviderError) as caught:
            self._spawn(login, "hello", answer=answer)
        return caught.exception.reason

    def test_the_child_inherits_no_key_proxy_or_working_folder(self):
        from agent_providers import claude_code
        from agent_providers.claude_code import ClaudeCodeLogin

        answer, seen = self._spawn(ClaudeCodeLogin("a-model", "/home/someone/.claude", "low"), "Name a fruit.")
        self.assertEqual(answer, "ok")
        self.assertEqual(seen["stdin"], b"Name a fruit.")
        self.assertNotIn("ANTHROPIC_API_KEY", seen["env"])
        self.assertNotIn("HTTPS_PROXY", seen["env"])
        self.assertEqual(seen["env"]["CLAUDE_CONFIG_DIR"], "/home/someone/.claude")
        self.assertEqual(seen["args"][1:3], ("-I", str(Path(claude_code.__file__).resolve())))
        self.assertEqual(seen["args"][3:], ("a-model", "low", ClaudeCodeLogin.system_prompt, "agent-providers", "65536"))
        self.assertFalse(Path(seen["cwd"]).exists())

    def test_an_oversized_prompt_is_refused_before_the_child_starts(self):
        from agent_providers.claude_code import ClaudeCodeLogin

        with patch("asyncio.create_subprocess_exec") as spawn, self.assertRaises(ValueError):
            asyncio.run(ClaudeCodeLogin("a-model", max_prompt_bytes=8)("more than eight bytes"))
        spawn.assert_not_called()

    def test_a_failed_child_is_unavailable_without_its_output(self):
        from agent_providers.claude_code import ClaudeCodeLogin

        with self.assertRaises(ProviderError) as caught:
            self._spawn(ClaudeCodeLogin("a-model"), "hello", returncode=1, answer=b"secret detail")
        self.assertIs(caught.exception.reason, Failure.UNAVAILABLE)
        self.assertNotIn("secret", str(caught.exception))

    def test_the_login_report_is_judged_like_any_answer(self):
        """03-12: the login's spent quota came back as an empty answer, and read as a model error for hours."""
        from agent_providers.claude_code import ClaudeCodeLogin

        login = ClaudeCodeLogin("a-model")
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
        from agent_providers.claude_code import ClaudeCodeLogin

        login = ClaudeCodeLogin("claude-test-1")
        self.assertEqual(self._spawn(login, "hello", answer=_report(model="claude-test-1[1m]"))[0], "ok")
        self.assertIs(self._failure(login, _report(model="claude-other-2")), Failure.UNAVAILABLE)


@unittest.skipUnless(_installed("claude_agent_sdk"), "install the claude-code extra")
class ClaudeCodeChildTests(unittest.IsolatedAsyncioTestCase):
    """What the child reports from the SDK's real message types, with the CLI replaced by recorded messages."""

    async def _report(self, *messages):
        from agent_providers.claude_code import _query

        async def query(prompt, options):
            for message in messages:
                yield message

        with patch("claude_agent_sdk.query", query):
            return json.dumps(await _query("claude-test-1", "low", "Answer.", "tests", "hello")).encode()

    async def test_a_whole_answer_and_the_model_that_gave_it(self):
        from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

        from agent_providers.claude_code import _answer

        report = await self._report(
            AssistantMessage(content=[TextBlock(text="ok")], model="claude-test-1", stop_reason="end_turn"),
            ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
                          session_id="s", stop_reason="end_turn", result="ok"))
        self.assertEqual(_answer(report, "claude-test-1"), "ok")

    async def test_a_spent_quota_reaches_the_parent_as_its_reason_without_its_text(self):
        from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

        from agent_providers.claude_code import _answer

        report = await self._report(
            AssistantMessage(content=[TextBlock(text="secret detail")], model="<synthetic>", error="rate_limit"),
            ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=True, num_turns=1,
                          session_id="s", result="secret detail", api_error_status=429))
        self.assertNotIn(b"secret", report)
        with self.assertRaises(ProviderError) as caught:
            _answer(report, "claude-test-1")
        self.assertIs(caught.exception.reason, Failure.RATE_LIMIT)


ANTHROPIC_ANSWER = {"id": "msg_test", "type": "message", "role": "assistant", "model": "test-model",
                    "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
                    "usage": {"input_tokens": 1, "output_tokens": 1}}
RESPONSES_ANSWER = {"id": "resp_test", "object": "response", "created_at": 0, "model": "test-model",
                    "output": [{"id": "m", "type": "message", "role": "assistant", "status": "completed",
                                "content": [{"type": "output_text", "text": "ok", "annotations": []}]}]}
CHAT_ANSWER = {"id": "c", "object": "chat.completion", "created": 0, "model": "test-model",
               "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}]}
GEMINI_ANSWER = {"candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}, "finishReason": "STOP"}]}


@unittest.skipUnless(_installed("anthropic", "openai", "httpx2", "google.genai"),
                     "install the anthropic, openai and gemini extras")
class WireTests(unittest.IsolatedAsyncioTestCase):
    """The request each SDK really builds: host, path, the prompt in the body, no tools, no stored conversation; and
    where each SDK puts the reason an answer stopped."""

    async def _exchange(self, remote, response):
        import httpx2

        requests = []

        async def send(client, request, **kwargs):
            requests.append(request)
            return httpx2.Response(200, json=response, request=request)

        with patch.object(httpx2.AsyncClient, "send", send):
            answer = await remote("A synthetic prompt about a garden.")
        request, = requests
        return answer, request, json.loads(request.content)

    async def _stopped(self, remote, response):
        with self.assertRaises(ProviderError) as caught:
            await self._exchange(remote, response)
        return caught.exception.reason

    async def test_anthropic_messages(self):
        answer, request, body = await self._exchange(Remote(ANTHROPIC, "test-model", "fake-key", 1024),
                                                     ANTHROPIC_ANSWER)
        self.assertEqual((answer, request.url.host), ("ok", "api.anthropic.com"))
        self.assertTrue(request.url.path.endswith("/messages"))
        self.assertEqual((body["max_tokens"], body["messages"][0]["content"]), (1024, "A synthetic prompt about a garden."))
        self.assertNotIn("tools", body)
        remote = Remote(ANTHROPIC, "test-model", "fake-key")
        for stop, reason in (("max_tokens", Failure.TRUNCATED), ("refusal", Failure.REFUSED)):
            with self.subTest(stop=stop):
                self.assertIs(await self._stopped(remote, ANTHROPIC_ANSWER | {"stop_reason": stop}), reason)

    async def test_openai_responses_are_never_stored(self):
        answer, request, body = await self._exchange(Remote(OPENAI, "test-model", "fake-key"), RESPONSES_ANSWER)
        self.assertEqual((answer, request.url.host), ("ok", "api.openai.com"))
        self.assertTrue(request.url.path.endswith("/responses"))
        self.assertFalse(body["store"])
        self.assertEqual(body["input"], "A synthetic prompt about a garden.")
        self.assertNotIn("tools", body)
        remote = Remote(OPENAI, "test-model", "fake-key")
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
        for remote, host in ((Remote(DEEPSEEK, "test-model", "fake-key", json=True), "api.deepseek.com"),
                             (Remote(compatible("http://127.0.0.1:8080/v1", keyed=False), "test-model"), "127.0.0.1")):
            with self.subTest(host=host):
                answer, request, body = await self._exchange(remote, CHAT_ANSWER)
                self.assertEqual((answer, request.url.host), ("ok", host))
                self.assertTrue(request.url.path.endswith("/chat/completions"))
                self.assertEqual(body["messages"], [{"role": "user", "content": "A synthetic prompt about a garden."}])
                self.assertEqual("response_format" in body, remote.json)
                self.assertNotIn("tools", body)
        remote = Remote(DEEPSEEK, "test-model", "fake-key")
        for stop, reason in (("length", Failure.TRUNCATED), ("content_filter", Failure.REFUSED)):
            with self.subTest(stop=stop):
                choice = CHAT_ANSWER["choices"][0] | {"finish_reason": stop}
                self.assertIs(await self._stopped(remote, CHAT_ANSWER | {"choices": [choice]}), reason)

    async def test_gemini_asks_for_json_when_told(self):
        answer, request, body = await self._exchange(Remote(GEMINI, "test-model", "fake-key", json=True),
                                                     GEMINI_ANSWER)
        self.assertEqual((answer, request.url.host), ("ok", "generativelanguage.googleapis.com"))
        self.assertTrue(request.url.path.endswith(":generateContent"))
        self.assertEqual(body["contents"][0]["parts"][0]["text"], "A synthetic prompt about a garden.")
        self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")
        remote = Remote(GEMINI, "test-model", "fake-key")
        candidate = GEMINI_ANSWER["candidates"][0]
        for response, reason in (({"candidates": [candidate | {"finishReason": "MAX_TOKENS"}]}, Failure.TRUNCATED),
                                 ({"candidates": [candidate | {"finishReason": "SAFETY"}]}, Failure.REFUSED),
                                 ({"promptFeedback": {"blockReason": "SAFETY"}}, Failure.REFUSED)):
            with self.subTest(response=response):
                self.assertIs(await self._stopped(remote, response), reason)


if __name__ == "__main__":
    unittest.main()
