"""Exercise real provider SDK serialization without making a network request."""

import importlib.util
import json
import unittest
from unittest.mock import patch

from bounded_planner import Language, PublicTask
from bounded_planner.providers import Provider, SdkTransport


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("anthropic", "openai", "httpx2"))
                     and importlib.util.find_spec("google.genai"), "install the three SDK extras")
class SdkWireTests(unittest.IsolatedAsyncioTestCase):
    async def test_official_requests_and_tool_free_responses(self):
        import httpx2
        public = PublicTask(("restore",), ("finish",), (), "finish", Language.ENGLISH)
        answer = '{"actions":["finish"],"cover":"I will finish."}'
        message = {"id": "msg_test", "type": "message", "role": "assistant", "model": "test-model",
                   "content": [{"type": "text", "text": answer}], "stop_reason": "end_turn",
                   "usage": {"input_tokens": 1, "output_tokens": 1}}
        responses = {"id": "resp_test", "object": "response", "created_at": 0, "model": "test-model",
                     "output": [{"id": "m", "type": "message", "role": "assistant", "status": "completed",
                                 "content": [{"type": "output_text", "text": answer, "annotations": []}]}]}
        gemini = {"candidates": [{"content": {"role": "model", "parts": [{"text": answer}]},
                                  "finishReason": "STOP"}]}
        for provider, response, path in ((Provider.CLAUDE, message, "/messages"),
                                         (Provider.CODEX, responses, "/responses"),
                                         (Provider.GEMINI, gemini, ":generateContent")):
            requests = []
            async def send(client, request, **kwargs):
                requests.append(request)
                return httpx2.Response(200, json=response, request=request)
            with self.subTest(provider=provider), patch.object(httpx2.AsyncClient, "send", send):
                transport = SdkTransport(provider, "test-model", "fake-test-key")
                self.assertEqual(await transport(public), answer)
                self.assertEqual(len(requests), 1)
                request, = requests
                self.assertTrue(request.url.path.endswith(path))
                body = json.loads(request.content)
                self.assertNotIn("tools", body)
                if provider is Provider.CLAUDE:
                    self.assertEqual(request.url.host, "api.anthropic.com")
                    content = body["messages"][0]["content"]
                elif provider is Provider.CODEX:
                    self.assertEqual(request.url.host, "api.openai.com")
                    self.assertFalse(body["store"])
                    content = body["input"]
                else:
                    self.assertEqual(request.url.host, "generativelanguage.googleapis.com")
                    content = body["contents"][0]["parts"][0]["text"]
                self.assertEqual(content, public.prompt())
