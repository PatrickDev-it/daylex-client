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
            return ""
        with patch.dict("agent_providers._SEND", {Wire.ANTHROPIC_MESSAGES: empty}),                 self.assertRaises(ProviderError) as caught:
            asyncio.run(Remote(ANTHROPIC, "a-model", "key")("hello"))
        self.assertIs(caught.exception.reason, Failure.EMPTY)


class ClaudeCodeLoginTests(unittest.TestCase):
    """The child process: what it inherits, where it runs, and what it refuses before starting."""

    def _spawn(self, login, prompt, returncode=0, answer=b"ok"):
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

    def test_a_failed_child_is_an_error_without_its_output(self):
        from agent_providers.claude_code import ClaudeCodeLogin

        with self.assertRaises(RuntimeError) as caught:
            self._spawn(ClaudeCodeLogin("a-model"), "hello", returncode=1, answer=b"secret detail")
        self.assertNotIn("secret", str(caught.exception))


@unittest.skipUnless(_installed("anthropic", "openai", "httpx2", "google.genai"),
                     "install the anthropic, openai and gemini extras")
class WireTests(unittest.IsolatedAsyncioTestCase):
    """The request each SDK really builds: host, path, the prompt in the body, no tools, no stored conversation."""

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

    async def test_anthropic_messages(self):
        answer, request, body = await self._exchange(Remote(ANTHROPIC, "test-model", "fake-key", 1024), {
            "id": "msg_test", "type": "message", "role": "assistant", "model": "test-model",
            "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 1, "output_tokens": 1}})
        self.assertEqual((answer, request.url.host), ("ok", "api.anthropic.com"))
        self.assertTrue(request.url.path.endswith("/messages"))
        self.assertEqual((body["max_tokens"], body["messages"][0]["content"]), (1024, "A synthetic prompt about a garden."))
        self.assertNotIn("tools", body)

    async def test_openai_responses_are_never_stored(self):
        answer, request, body = await self._exchange(Remote(OPENAI, "test-model", "fake-key"), {
            "id": "resp_test", "object": "response", "created_at": 0, "model": "test-model",
            "output": [{"id": "m", "type": "message", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": "ok", "annotations": []}]}]})
        self.assertEqual((answer, request.url.host), ("ok", "api.openai.com"))
        self.assertTrue(request.url.path.endswith("/responses"))
        self.assertFalse(body["store"])
        self.assertEqual(body["input"], "A synthetic prompt about a garden.")
        self.assertNotIn("tools", body)

    async def test_chat_completions_for_deepseek_and_a_local_server(self):
        completion = {"id": "c", "object": "chat.completion", "created": 0, "model": "test-model",
                      "choices": [{"index": 0, "finish_reason": "stop",
                                   "message": {"role": "assistant", "content": "ok"}}]}
        for remote, host in ((Remote(DEEPSEEK, "test-model", "fake-key", json=True), "api.deepseek.com"),
                             (Remote(compatible("http://127.0.0.1:8080/v1", keyed=False), "test-model"), "127.0.0.1")):
            with self.subTest(host=host):
                answer, request, body = await self._exchange(remote, completion)
                self.assertEqual((answer, request.url.host), ("ok", host))
                self.assertTrue(request.url.path.endswith("/chat/completions"))
                self.assertEqual(body["messages"], [{"role": "user", "content": "A synthetic prompt about a garden."}])
                self.assertEqual("response_format" in body, remote.json)
                self.assertNotIn("tools", body)

    async def test_gemini_asks_for_json_when_told(self):
        answer, request, body = await self._exchange(Remote(GEMINI, "test-model", "fake-key", json=True), {
            "candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}, "finishReason": "STOP"}]})
        self.assertEqual((answer, request.url.host), ("ok", "generativelanguage.googleapis.com"))
        self.assertTrue(request.url.path.endswith(":generateContent"))
        self.assertEqual(body["contents"][0]["parts"][0]["text"], "A synthetic prompt about a garden.")
        self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")


if __name__ == "__main__":
    unittest.main()
