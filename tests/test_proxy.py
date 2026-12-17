import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.client import BASE, Client
from app.config import MODEL, Settings
from app.routes import create_app

AUTH = {"Authorization": "Bearer local-test"}
CHAT = "/v1/chat/completions"
RESP = "/v1/responses"
QUESTION = {"messages": [{"role": "user", "content": "問題"}]}
CONFIG = Settings("local-test", "old", "refresh", concurrency=1)
DONE = "data: [DONE]\n\n"


def answer(text):
    return "data: " + json.dumps({"data": {"type": "answer", "answer": text}}) + "\n\n"


def mock(request):
    if request.url.path.endswith("refresh"):
        return httpx.Response(200, json={"code": 200, "data": {"access_token": "new"}})
    if request.url.path.endswith("create_session"):
        return httpx.Response(200, json={"code": 200, "data": {"data": "test-session"}})
    return httpx.Response(200, text=answer("甲") + answer("乙") + DONE)


def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines()
            if line.startswith("data: ") and line != "data: [DONE]"]


class ProxyTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.handler = mock

        def send(request):
            self.calls.append(request)
            return self.handler(request)

        self.api = self.enterContext(TestClient(create_app(CONFIG, httpx.MockTransport(send))))
        self.api.headers.update(AUTH)

    def test_config(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {}, clear=True):
            file = Path(root) / ".env"
            file.write_text("PROXY_API_KEY=private\nFANZHA_ACCESS_TOKEN=secret\nPORT=3456")
            self.assertEqual(Settings.load(file).port, 3456)
            os.environ["PORT"] = "4567"
            self.assertEqual(Settings.load(file).port, 4567)
            self.assertNotIn("secret", repr(Settings.load(file)))
            with self.assertRaises(ValueError):
                Settings("same", "same")

    def test_auth(self):
        self.api.headers.clear()
        self.assertEqual(self.api.get("/health").status_code, 200)
        self.assertEqual(self.api.get("/models").status_code, 401)
        self.assertEqual(self.api.post(CHAT, json=QUESTION).status_code, 401)
        self.assertEqual(self.api.post(RESP, headers={"Authorization": "Bearer old"}).status_code, 401)
        self.assertFalse(self.calls)

    def test_model(self):
        self.assertEqual([d["id"] for d in self.api.get("/v1/models").json()["data"]], ["反詐中心模型"])

    def test_chat(self):
        result = self.api.post(CHAT, json=QUESTION).json()
        self.assertEqual(result["model"], MODEL)
        self.assertEqual(result["choices"][0]["message"]["content"], "甲乙")
        self.assertNotIn("usage", result)
        self.assertEqual(json.loads(self.calls[-1].content)["query"], "問題")
        self.assertEqual(self.calls[-1].headers["authorization"], "Bearer old")

    def test_history(self):
        messages = [{"role": role, "content": role} for role in
                    ("system", "developer", "user", "assistant", "user")]
        self.api.post(CHAT, json={"messages": messages})
        query = json.loads(self.calls[-1].content)["query"]
        self.assertEqual(json.loads(query.split("\n", 1)[1]), messages)

    def test_responses(self):
        result = self.api.post(RESP, json={"instructions": "規則", "input": "你好"}).json()
        self.assertEqual(result["output"][0]["content"][0]["text"], "甲乙")
        self.assertIn("規則", json.loads(self.calls[-1].content)["query"])
        self.assertIsNone(result["usage"])

    def test_streams(self):
        for _ in range(2):
            chat = self.api.post(CHAT, json={**QUESTION, "stream": True})
            self.assertTrue(chat.text.endswith(DONE))
            self.assertEqual(events(chat)[-1]["choices"][0]["finish_reason"], "stop")
            data = events(self.api.post(RESP, json={"input": "test", "stream": True}))
            self.assertEqual([e["sequence_number"] for e in data], list(range(len(data))))
            self.assertEqual(data[-1]["type"], "response.completed")
            self.assertEqual(data[-1]["response"]["output"][0]["content"][0]["text"], "甲乙")

    def test_validation(self):
        for bad in (None, [], {}, {"messages": [1]}, {"messages": [{"role": "user",
                    "content": [{"type": "image_url"}]}]}, {**QUESTION, "tools": []},
                    {**QUESTION, "model": "gpt-4o-mini"}, {**QUESTION, "temperature": 1},
                    {**QUESTION, "stream": "false"}):
            self.assertEqual(self.api.post(CHAT, json=bad).status_code, 400)
        for size in (32001, 270000):
            self.assertEqual(self.api.post(RESP, json={"input": "x"*size}).status_code, 413)
        self.assertFalse(self.calls)

    def test_refresh_both_stages(self):
        for stage in ("create_session", "chat"):
            calls = []

            def handler(req):
                calls.append(req)
                if req.url.path.endswith(stage) and req.headers["authorization"] == "Bearer old":
                    return httpx.Response(401)
                return mock(req)

            with TestClient(create_app(CONFIG, httpx.MockTransport(handler))) as api:
                self.assertEqual(api.post(CHAT, json=QUESTION, headers=AUTH).status_code, 200)
                self.assertEqual(calls[-1].headers["authorization"], "Bearer new")
                self.assertEqual(sum(r.url.path.endswith("refresh") for r in calls), 1)

    def test_refresh_limit(self):
        self.handler = lambda r: mock(r) if r.url.path.endswith("refresh") else httpx.Response(401)
        self.assertEqual(self.api.post(CHAT, json=QUESTION).status_code, 502)
        self.assertEqual(len(self.calls), 3)

    def test_bad_session(self):
        self.handler = lambda r: httpx.Response(200, json={"data": {}})
        self.assertEqual(self.api.post(CHAT, json=QUESTION).status_code, 502)
        self.assertEqual(len(self.calls), 1)

    def test_failures(self):
        for status, body, expected in [(429, "secret", 429), (500, "secret", 502),
                                       (200, DONE, 502), (200, "data: bad", 502),
                                       (200, "", 502), (200, 'data: {"code":429}', 429)]:
            self.handler = lambda r: (httpx.Response(status, text=body)
                                      if r.url.path.endswith("chat") else mock(r))
            for stream in (False, True):
                result = self.api.post(CHAT, json={**QUESTION, "stream": stream})
                self.assertEqual(result.status_code, expected)
                self.assertNotIn("secret", result.text)
                self.assertIn("error", result.json())

    def test_interrupted(self):
        self.handler = lambda r: (httpx.Response(200, text=answer("partial"))
                                  if r.url.path.endswith("chat") else mock(r))
        self.assertEqual(self.api.post(CHAT, json=QUESTION).status_code, 502)
        chat = self.api.post(CHAT, json={**QUESTION, "stream": True})
        self.assertNotIn("[DONE]", chat.text)
        self.assertIn("error", events(chat)[-1])
        resp = self.api.post(RESP, json={"input": "x", "stream": True})
        self.assertEqual(events(resp)[-1]["type"], "response.failed")

    def test_timeout(self):
        def timeout(req):
            raise httpx.ReadTimeout("private")

        self.handler = timeout
        response = self.api.post(CHAT, json=QUESTION)
        self.assertEqual(response.status_code, 504)
        self.assertNotIn("private", response.text)

    def test_busy(self):
        self.api.app.state.slots.acquire_nowait()
        self.assertEqual(self.api.post(CHAT, json=QUESTION).status_code, 429)
        self.assertFalse(self.calls)

    def test_end_event(self):
        body = answer("ok") + 'data: {"data":{"type":"message_end"}}\n\n'
        self.handler = lambda r: (httpx.Response(200, text=body)
                                  if r.url.path.endswith("chat") else mock(r))
        self.assertEqual(self.api.post(CHAT, json=QUESTION).status_code, 200)

    def test_invalid_environment(self):
        with patch.dict(os.environ, {"PORT": "invalid"}, clear=True):
            with self.assertRaises(ValueError):
                Settings.load(Path("missing.env"))
        with self.assertRaises(ValueError):
            Settings("", "")


class ConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_disconnect(self):
        app = create_app(CONFIG, httpx.MockTransport(mock))
        async with app.router.lifespan_context(app):
            scope = dict(type="http", method="POST", path=CHAT, query_string=b"",
                         headers=[(b"authorization", b"Bearer local-test")],
                         asgi={"version": "3.0", "spec_version": "2.4"})

            async def receive():
                return {"type": "http.request", "body": json.dumps(
                    {**QUESTION, "stream": True}).encode()}

            async def send(message):
                if message["type"] == "http.response.body":
                    raise asyncio.CancelledError

            with self.assertRaises(asyncio.CancelledError):
                await app(scope, receive, send)
            self.assertEqual(app.state.slots.value, 1)

    async def test_single_refresh(self):
        calls = []

        async def delayed(req):
            calls.append(req)
            await asyncio.sleep(0)
            return mock(req)

        async with httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(delayed)) as http:
            client = Client(http, CONFIG)
            await asyncio.gather(*(client.renew("old") for _ in range(8)))
            self.assertEqual(len(calls), 1)
