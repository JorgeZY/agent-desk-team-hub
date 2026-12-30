"""Browser sessions, restricted personal tokens and local resource limits."""

import json
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, replace

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request

from .db import digest, now, uid

COOKIE = "desk_session"
BROWSER_LIFE = 7 * 86400
AGENT_LIFE = 90 * 86400
PLUGIN_PROTOCOL = "2"
passwords = PasswordHasher(memory_cost=32768, time_cost=3, parallelism=1)
_dummy = passwords.hash(secrets.token_hex(16))
_slots = threading.BoundedSemaphore(2)


def hash_password(password: str) -> str:
    with _slots:
        return passwords.hash(password)


def verify(encoded: str | None, password: str) -> bool:
    with _slots:
        try:
            return passwords.verify(encoded or _dummy, password) and encoded is not None
        except VerifyMismatchError:
            return False


class RateLimit:
    """In-process sliding window for one hub worker. No credentials in logs."""

    def __init__(self):
        self.windows = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, category: str, key: str, limit: int = 30):
        with self.lock:
            at = time.monotonic()
            if len(self.windows) > 4096:
                for old in [k for k, q in self.windows.items() if not q or q[-1] <= at - 60]:
                    del self.windows[old]
                if len(self.windows) > 4096:
                    raise HTTPException(429, "请求过于频繁，请稍后再试")
            window = self.windows[category, key]
            while window and window[0] <= at - 60:
                window.popleft()
            if len(window) >= limit:
                raise HTTPException(429, "操作过于频繁，请稍后再试")
            window.append(at)


@dataclass(frozen=True)
class Principal:
    id: str
    admin: bool
    kind: str
    credential: str
    route: str | None = None
    scope: str = ""
    protected: frozenset[str] | None = frozenset()
    draining: frozenset[str] = frozenset()
    mixed: bool = False
    epoch: int = 0

    def isolated(self, member=None) -> bool:
        return self.protected is None or (member or self.id) in self.protected

    def delivery_allowed(self, member: str, isolated: bool) -> bool:
        return (
            member not in self.draining
            and self.id not in self.draining
            and isolated == self.isolated(member)
            and (self.mixed or isolated == self.isolated())
        )

    def bound(self) -> str:
        if self.kind != "agent" or not self.route:
            raise HTTPException(403, "请在已接入的 Claude Code 项目会话中操作")
        return self.route

    def plugin(self):
        if self.kind != "agent" or self.scope != "plugin":
            raise HTTPException(403, "请使用已配对的 Claude Code 插件")
        return self.bound()

    def human(self):
        if self.kind != "browser":
            raise HTTPException(403, "请本人在网页上确认")

    def manager(self):
        self.human()
        if not self.admin:
            raise HTTPException(403, "仅管理员可操作")


def authenticate(db, secret: str | None, kind: str, *, screen=False) -> Principal:
    if secret and len(secret) <= 96:
        user = db.execute(
            """SELECT m.id,m.admin,c.id AS credential,x.scope FROM members m
               JOIN credentials c ON m.id=c.member LEFT JOIN connections x ON x.credential=c.id
               WHERE m.active=1 AND c.digest=?
               AND c.kind=? AND c.expires>?""",
            (digest(secret), kind, now()),
        ).fetchone()
        if user and (user["scope"] == "screen") == screen:
            return Principal(
                user["id"], bool(user["admin"]), kind, user["credential"], scope=user["scope"] or ""
            )
    raise HTTPException(401, "请重新登录或检查个人令牌")


def protected_members(db, state):
    """Read in the same transaction as the operation, including write locks."""
    required = state.protected
    if required is None or db.execute("SELECT forced FROM team_mode").fetchone()[0]:
        return None
    return required.union(
        r[0] for r in db.execute("SELECT member FROM member_modes WHERE isolated OR forced")
    )


def permitted(method, path):
    if method == "GET":
        return path in ("/api/v1/me", "/api/v1/plugin/mode")
    if method == "DELETE":
        return path == "/api/v1/plugin/connection"
    return method == "POST" and path in {
        "/api/v1/pair/start",
        "/api/v1/isolation/request",
        "/api/v1/isolation/authorize",
        "/api/v1/isolation/action",
    }


def require_protocol(request: Request):
    # An interoperability guard, never authentication. Older hooks cannot
    # enforce the same turn/preview checks and must not silently keep running.
    if request.headers.get("x-desk-protocol") != PLUGIN_PROTOCOL:
        raise HTTPException(426, "请将 Hub 和插件一同升级到 0.14.0 或更新版本")


def identify(request: Request, db) -> Principal:
    state = request.app.state
    auth = request.headers.get("authorization")
    if auth is not None:
        if not auth.startswith("Bearer "):
            raise HTTPException(401, "令牌格式错误")
        user = authenticate(db, auth[7:], "agent")
        proof = request.headers.get("x-desk-session")
        if proof is not None:
            if not re.fullmatch("[0-9a-f]{64}", proof):
                raise HTTPException(403, "无效的会话标识")
            user = replace(user, route=digest(proof))
    else:
        user = authenticate(db, request.cookies.get(COOKIE), "browser")
    row = db.execute("SELECT epoch FROM member_modes WHERE member=?", (user.id,)).fetchone()
    user = replace(
        user,
        protected=protected_members(db, state),
        draining=state.draining,
        mixed=state.allow_mixed,
        epoch=row[0] if row else 0,
    )
    if user.kind == "agent":
        path = request.scope["path"]
        if user.scope == "plugin" and path != "/api/v1/plugin/connection":
            require_protocol(request)
        if user.isolated() and not permitted(request.method, path):
            raise HTTPException(403, "请在独立审核终端处理")
        if user.scope == "plugin" and path not in (
            "/api/v1/me",
            "/api/v1/plugin/mode",
            "/api/v1/plugin/connection",
        ):
            # Never admit a stale preview after ordinary → isolated → ordinary.
            version = request.headers.get("x-desk-mode")
            if version != str(user.epoch):
                raise HTTPException(409, "协作模式已变化，请重新核对当前模式")
    return user


def issue(db, member, kind, label, *, scope=None, parent=None):
    at = now()
    prefix = {"plugin": "plug_", "screen": "screen_"}.get(scope)
    raw = (prefix or ("desk_" if kind == "agent" else "web_")) + secrets.token_urlsafe(32)
    life = AGENT_LIFE if kind == "agent" else BROWSER_LIFE
    key = uid()
    db.execute(
        "INSERT INTO credentials VALUES (?,?,?,?,?,?,?)",
        (key, digest(raw), member, kind, label, at, at + life),
    )
    if scope:
        db.execute(
            "INSERT INTO connections(credential,scope,parent) VALUES(?,?,?)", (key, scope, parent)
        )
    return raw


def session(db, member, response, secure):
    secret = issue(db, member, "browser", "Web")
    response.set_cookie(
        COOKIE,
        secret,
        max_age=BROWSER_LIFE,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )


def public_profile(row, *, legacy=False):
    identity = {k: row[k] for k in ("id", "name", "avatar", "version")}
    if legacy:
        identity.update({k: row[k] for k in ("role", "agent", "availability")})
        identity.update(skills=json.loads(row["skills"]), online=None)
    return {**identity, "active": bool(row["active"])}


def own_profile(row):
    return {**public_profile(row), "handle": row["handle"], "admin": bool(row["admin"])}
