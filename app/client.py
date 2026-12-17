import asyncio
import json

import httpx

from .conversation import Problem

BASE = "https://xzfzznt.gaj.sh.gov.cn"


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def check(status):
    if status == 401:
        raise Problem(502, "upstream_unauthorized")
    if status == 429:
        raise Problem(429, "upstream_rate_limited")
    if not 200 <= status < 300:
        raise Problem(502, "upstream_rejected")


def decode(data):
    try:
        obj = json.loads(data)
    except (ValueError, RecursionError):
        raise Problem(502, "invalid_upstream_json") from None
    if not isinstance(obj, dict):
        raise Problem(502, "invalid_upstream_payload")
    code = obj.get("code", 200)
    if code not in (0, 200, "0", "200"):
        check(int(code) if str(code) in ("401", "429") else 502)
    if obj.get("error"):
        raise Problem(502, "upstream_error")
    return obj.get("data")


class Client:
    def __init__(self, http, config):
        self.http = http
        self.access = config.access
        self.refresh = config.refresh
        self.lock = asyncio.Lock()

    async def post(self, path, token):
        response = await self.http.post(path, headers=headers(token), json={})
        check(response.status_code)
        return decode(response.content)

    async def renew(self, old):
        async with self.lock:
            if old != self.access:
                return
            if not self.refresh:
                raise Problem(502, "upstream_unauthorized")
            data = await self.post("/api/v1/user/token/refresh", self.refresh)
            if not isinstance(data, dict):
                raise Problem(502, "refresh_failed")
            access = data.get("access_token")
            refresh = data.get("refresh_token") or self.refresh
            if not all(isinstance(t, str) and t and t.isascii() and t.isprintable()
                       and " " not in t for t in (access, refresh)):
                raise Problem(502, "refresh_failed")
            self.access, self.refresh = access, refresh

    async def answers(self, query):
        sent = False
        size = 0
        try:
            for attempt in range(2):
                token = self.access
                try:
                    data = await self.post("/api/ai/create_session", token)
                    sid = data.get("data") if isinstance(data, dict) else None
                    if not isinstance(sid, str) or not sid.strip():
                        raise Problem(502, "missing_session")
                    async with self.http.stream(
                        "POST", "/api/ai/chat?type=0", headers=headers(token),
                        json={"conversation_id": sid, "query": query}
                    ) as response:
                        check(response.status_code)
                        async for line in response.aiter_lines():
                            size += len(line)
                            if size > 4_000_000:
                                raise Problem(502, "upstream_response_too_large")
                            if line.startswith("event:") and line[6:].strip() == "error":
                                raise Problem(502, "upstream_stream_error")
                            if not line or line.startswith((":", "event:", "id:", "retry:")):
                                continue
                            if not line.startswith("data:"):
                                decode(line)
                                raise Problem(502, "expected_event_stream")
                            raw = line[5:].strip()
                            if raw == "[DONE]":
                                if not sent:
                                    raise Problem(502, "empty_answer")
                                return
                            event = decode(raw)
                            if not isinstance(event, dict):
                                raise Problem(502, "invalid_event")
                            if event.get("type") in ("error", "failed") or event.get("error"):
                                raise Problem(502, "upstream_stream_error")
                            if event.get("type") in ("message_end", "done"):
                                if not sent:
                                    raise Problem(502, "empty_answer")
                                return
                            if event.get("type") == "answer":
                                part = event.get("answer")
                                if not isinstance(part, str):
                                    raise Problem(502, "invalid_answer")
                                if part:
                                    part.encode()
                                    sent = True
                                    yield part
                    raise Problem(502, "incomplete_stream")
                except Problem as exc:
                    # 已交付文字後禁止重播，避免重複輸出。
                    if attempt or sent or exc.code != "upstream_unauthorized":
                        raise
                    await self.renew(token)
        except httpx.TimeoutException:
            raise Problem(504, "upstream_timeout") from None
        except (httpx.HTTPError, UnicodeError):
            raise Problem(502, "upstream_transport_error") from None
