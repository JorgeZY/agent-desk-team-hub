"""Same-origin HTTP and WebSocket transport. The socket only invalidates HTTP views."""

import asyncio
from contextlib import suppress
from urllib.parse import urlsplit

from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from .db import EVERYONE
from .security import COOKIE, authenticate, permitted, protected_members


def clean_origin(value):
    if not value:
        return ""
    origin = urlsplit(value)
    if (
        origin.scheme not in ("http", "https")
        or not origin.hostname
        or origin.username
        or origin.password
        or origin.path not in ("", "/")
        or origin.query
        or origin.fragment
    ):
        raise ValueError("HUB_ORIGIN must be an origin, e.g. https://desk.example.org")
    return value.rstrip("/")


def same_origin(headers, origin, required=False):
    browser = headers.get("origin")
    if browser is None:
        return not required
    return browser == (origin or "http://" + headers.get("host", ""))


class Guard:
    """Enforce origin checks, safe response headers and a hard JSON request bound."""

    def __init__(self, app, origin):
        self.app, self.origin = app, origin

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def secure(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Cache-Control"] = (
                    "no-store" if scope["path"].startswith("/api") else "no-cache"
                )
                headers["Content-Security-Policy"] = (
                    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                    "connect-src 'self'; object-src 'none'; base-uri 'none'; "
                    "form-action 'self'; frame-ancestors 'none'"
                )
            await send(message)

        async def error(status, text):
            await JSONResponse({"detail": text}, status)(scope, receive, secure)

        headers = Headers(scope=scope)
        if len(headers.getlist("authorization")) > 1 or len(headers.getlist("x-desk-mode")) > 1:
            return await error(403, "请求身份不明确")
        # Refuse legacy plugin surfaces before FastAPI parses their bodies.
        # identify() also enforces the policy inside the operation transaction.
        auth = headers.get("authorization", "")
        if auth.startswith(("Bearer plug_", "Bearer desk_")) and not permitted(
            scope["method"], scope["path"]
        ):
            state = scope["app"].state

            def restricted():
                with state.store.connect() as db:
                    selected = protected_members(db, state)
                    if selected is None:
                        return True
                    if not selected:
                        return False
                    try:
                        return authenticate(db, auth[7:], "agent").id in selected
                    except HTTPException:
                        return False

            if await run_in_threadpool(restricted):
                return await error(403, "请在独立审核终端处理")
        if not same_origin(headers, self.origin):
            return await error(403, "来源不匹配，请使用团队地址")
        if scope["method"] in ("GET", "HEAD"):
            return await self.app(scope, receive, secure)
        if headers.get("x-desk") != "1":
            return await error(403, "缺少 X-Desk 请求头")
        body = bytearray()
        while True:
            chunk = await receive()
            if chunk["type"] == "http.disconnect":
                return
            if len(body) + len(chunk["body"]) > 32768:
                return await error(413, "请求内容太长")
            body.extend(chunk["body"])
            if not chunk.get("more_body"):
                break
        if body and headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return await error(415, "需要 JSON 正文")
        replay = [{"type": "http.request", "body": bytes(body), "more_body": False}]

        async def read_once():
            return replay.pop() if replay else await receive()

        return await self.app(scope, read_once, secure)


def inspect_session(store, cookie):
    with store.connect() as db:
        user = authenticate(db, cookie, "browser")
        version = db.execute(
            "SELECT sum(counter) FROM revisions WHERE audience IN (?,?)", (user.id, EVERYONE)
        ).fetchone()[0]
        return version


async def changes(ws: WebSocket):
    state = ws.app.state
    if not same_origin(ws.headers, state.origin, required=True):
        await ws.close(code=1008)
        return
    cookie = ws.cookies.get(COOKIE)
    try:
        await run_in_threadpool(inspect_session, state.store, cookie)
    except HTTPException:
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        previous = None
        while True:
            current = await run_in_threadpool(inspect_session, state.store, cookie)
            if current != previous:
                await ws.send_json({"type": "sync"})
                previous = current
            try:
                frame = await asyncio.wait_for(ws.receive(), timeout=1.0)
            except TimeoutError:
                continue
            if frame["type"] == "websocket.disconnect":
                break
            # No client-sent commands on the notification socket.
            await ws.close(code=1008)
            break
    except HTTPException:
        with suppress(WebSocketDisconnect, RuntimeError):
            await ws.close(code=1008)
    except WebSocketDisconnect:
        pass
