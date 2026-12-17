import hmac
import json
from contextlib import asynccontextmanager

import anyio
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .client import BASE, Client
from .config import MODEL, Settings
from .conversation import Problem, parse
from .streaming import Output, log


def authorize(request):
    key = request.app.state.settings.key
    if not hmac.compare_digest(request.headers.get("authorization", "").encode(),
                               f"Bearer {key}".encode()):
        raise Problem(401, "invalid_proxy_key")


async def read_body(request):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 262144:
            raise Problem(413, "request_too_large")
        raw.extend(chunk)
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        raise Problem(400, "invalid_json") from None


def create_app(settings=None, transport=None):
    @asynccontextmanager
    async def lifespan(app):
        config = settings or Settings.load()
        app.state.settings = config
        app.state.slots = anyio.Semaphore(config.concurrency)
        async with httpx.AsyncClient(base_url=BASE, transport=transport, trust_env=False,
                                     timeout=config.timeout, limits=httpx.Limits(
                                         max_connections=config.concurrency)) as http:
            app.state.client = Client(http, config)
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(Problem)
    async def failure(request, exc):
        log.warning("proxy failure %s %s", exc.status, exc.code)
        return JSONResponse({"error": exc.error()}, status_code=exc.status)

    @app.get("/")
    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/models")
    @app.get("/v1/models")
    async def models(request: Request):
        authorize(request)
        return {"object": "list", "data": [dict(id=MODEL, object="model", created=0,
                                               owned_by="fanzha")]}

    @app.post("/v1/responses")
    @app.post("/v1/chat/completions")
    @app.post("/chat/completions")
    async def generate(request: Request):
        authorize(request)
        responses = request.scope["path"].endswith("/responses")
        query, stream = parse(await read_body(request), responses)
        slots = app.state.slots
        try:
            slots.acquire_nowait()
        except anyio.WouldBlock:
            raise Problem(429, "proxy_busy") from None
        output = Output(responses)
        source = app.state.client.answers(query)

        async def release():
            try:
                with anyio.CancelScope(shield=True):
                    await source.aclose()
            finally:
                slots.release()

        class ManagedStream(StreamingResponse):
            async def __call__(self, scope, receive, send):
                try:
                    await super().__call__(scope, receive, send)
                finally:
                    await release()

        handed_off = False
        try:
            if not stream:
                return output.result("".join([part async for part in source]))
            # 等首段成功再送出 HTTP 200，保留回報上游錯誤的機會。
            first = await anext(source)
            response = ManagedStream(output.stream(first, source), media_type="text/event-stream",
                                     headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
            handed_off = True
            return response
        finally:
            if not handed_off:
                await release()

    return app
