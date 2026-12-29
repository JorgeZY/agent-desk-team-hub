"""Agent Desk Team Hub. WebSockets signal changes to mail and the town directory."""

import asyncio
import json
import logging
import os
import sqlite3
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import accounts, agents, desk, letters, plugin
from . import models as m
from .avatar import LIB, LOOKS
from .db import Store, expire, now
from .security import RateLimit, authenticate, identify
from .transport import Guard, changes, clean_origin

WEB = Path(__file__).parent / "web"
router = APIRouter()


@router.get("/desk")
def desk_preview(request: Request):
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer screen_"):
        with request.app.state.store.connect(write=True) as db:
            user = authenticate(db, auth[7:], "agent", screen=True)
            request.app.state.limiter.check("screen", user.credential, 24)
            db.execute("UPDATE connections SET seen=? WHERE credential=?", (now(), user.credential))
            return desk.preview(
                db,
                user,
                feed=request.headers.get("x-desk-feed") == "2",
                details=request.headers.get("x-desk-details") == "1",
                portraits=request.headers.get("x-desk-portraits") == "1",
            )
    with request.app.state.store.connect() as db:
        return desk.preview(db, identify(request, db))


@router.get("/letters")
def inbox(
    request: Request,
    offset: int = Query(0, ge=0, le=1000000),
    limit: int = Query(100, ge=1, le=100),
    view: Literal["all", "pending", "received", "sent", "drafts", "assigned"] = "all",
    q: str = Query("", max_length=60),
):
    with request.app.state.store.connect() as db:
        return letters.inbox(db, identify(request, db), offset, limit, view, q)


@router.get("/letters/pending-count")
def pending_count(request: Request):
    with request.app.state.store.connect() as db:
        return letters.pending_count(db, identify(request, db))


@router.get("/letters/{letter}")
def detail(request: Request, letter: m.ID):
    with request.app.state.store.connect() as db:
        user = identify(request, db)
        return letters.detail(db, user, letters.lookup(db, user, letter))


def write(request, operation, *args):
    with request.app.state.store.connect(write=True) as db:
        user = identify(request, db)
        if user.scope == "plugin" and operation not in (
            agents.create,
            agents.edit,
            letters.read_by_session,
        ):
            raise HTTPException(403, "插件只可提交本人确认后的会话操作")
        request.app.state.limiter.check("letters", user.id, 120)
        # Deadline is evaluated again inside this write lock, including after a long idle.
        expire(db, now())
        return operation(db, user, *args)


@router.get("/agents")
def directory(request: Request, q: str = Query("", max_length=60), mine: bool = False):
    with request.app.state.store.connect() as db:
        return agents.directory(db, identify(request, db), q, mine)


@router.post("/agents", status_code=201)
def create_agent(request: Request, body: m.Agent):
    return write(request, agents.create, body)


@router.put("/agents/{agent_id}")
def edit_agent(request: Request, agent_id: m.ID, body: m.EditAgent):
    return write(request, agents.edit, agent_id, body)


@router.post("/agents/pulse")
def pulse(request: Request):
    with request.app.state.store.connect(write=True) as db:
        user = identify(request, db)
        request.app.state.limiter.check("pulse", user.id, 240)
        expire(db, now())
        return agents.pulse(db, user)


@router.post("/letters", status_code=201)
def prepare(request: Request, body: m.NewLetter):
    return write(request, letters.create, body)


@router.put("/letters/{letter}")
def revise(request: Request, letter: m.ID, body: m.EditLetter):
    return write(request, letters.edit, letter, body)


@router.post("/letters/{letter}/read")
def session_read(request: Request, letter: m.ID):
    return write(request, letters.read_by_session, letter)


@router.put("/letters/{letter}/reply")
def save_reply(request: Request, letter: m.ID, body: m.Answer):
    return write(request, letters.reply, letter, body)


@router.post("/letters/{letter}/actions")
def action(request: Request, letter: m.ID, body: m.Action):
    return write(request, letters.transition, letter, body)


async def maintain(store):
    while True:
        await asyncio.sleep(2)
        try:
            await run_in_threadpool(store.tick)
        except sqlite3.Error:
            logging.exception("SQLite housekeeping failed")


@asynccontextmanager
async def lifespan(app):
    app.state.store.initialize()
    task = asyncio.create_task(maintain(app.state.store))
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def create_app(folder=None, origin=None):
    app = FastAPI(
        title="TeamHub",
        version="0.10.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    state = app.state
    state.store = Store(folder)
    state.limiter = RateLimit()
    state.origin = clean_origin(os.getenv("HUB_ORIGIN", "") if origin is None else origin)
    state.secure = state.origin.startswith("https://")
    app.add_middleware(Guard, origin=state.origin)
    app.include_router(accounts.router, prefix="/api/v1")
    app.include_router(plugin.router, prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    app.add_api_websocket_route("/api/v1/events", changes)

    @app.exception_handler(RequestValidationError)
    async def validation(request, exc):
        # Pydantic includes rejected input (e.g. passwords) in its default error response.
        return JSONResponse({"detail": "格式或长度不正确，请检查输入"}, 422)

    @app.get("/healthz", include_in_schema=False)
    def health():
        with state.store.connect() as db:
            db.execute("SELECT id FROM members LIMIT 1")
        return {"ok": True}

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/assets/companions.js", include_in_schema=False)
    def companion_catalogue():
        return FileResponse(LIB / "companions.mjs", media_type="text/javascript")

    @app.get("/assets/avatar.mjs", include_in_schema=False)
    def avatar_codec():
        return FileResponse(LIB / "avatar.mjs", media_type="text/javascript")

    @app.get("/assets/looks.mjs", include_in_schema=False)
    def avatar_catalogue():
        # Only this public JSON is shared. Node's filesystem loader stays private.
        return Response("export default " + json.dumps(LOOKS), media_type="text/javascript")

    app.mount("/assets", StaticFiles(directory=WEB), name="assets")
    return app


app = create_app()
