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

    def bound(self) -> str:
        if self.kind != "agent" or not self.route:
            raise HTTPException(403, "请在已接入的 Claude Code 项目会话中操作")
        return self.route

    def human(self):
        if self.kind != "browser":
            raise HTTPException(403, "请本人在网页上确认")

    def manager(self):
        self.human()
        if not self.admin:
            raise HTTPException(403, "仅管理员可操作")


def authenticate(db, secret: str | None, kind: str) -> Principal:
    if secret and len(secret) <= 96:
        user = db.execute(
            """SELECT m.id,m.admin,c.id AS credential FROM members m
               JOIN credentials c ON m.id=c.member WHERE m.active=1 AND c.digest=?
               AND c.kind=? AND c.expires>?""",
            (digest(secret), kind, now()),
        ).fetchone()
        if user:
            return Principal(user["id"], bool(user["admin"]), kind, user["credential"])
    raise HTTPException(401, "请重新登录或检查个人令牌")


def identify(request: Request, db) -> Principal:
    auth = request.headers.get("authorization")
    if auth is not None:
        if not auth.startswith("Bearer "):
            raise HTTPException(401, "令牌格式错误")
        user = authenticate(db, auth[7:], "agent")
        proof = request.headers.get("x-desk-session")
        if proof is None:
            return user
        if not re.fullmatch("[0-9a-f]{64}", proof):
            raise HTTPException(403, "无效的会话标识")
        return replace(user, route=digest(proof))
    return authenticate(db, request.cookies.get(COOKIE), "browser")


def issue(db, member, kind, label):
    at = now()
    raw = ("desk_" if kind == "agent" else "web_") + secrets.token_urlsafe(32)
    life = AGENT_LIFE if kind == "agent" else BROWSER_LIFE
    db.execute(
        "INSERT INTO credentials VALUES (?,?,?,?,?,?,?)",
        (uid(), digest(raw), member, kind, label, at, at + life),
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


def public_profile(row):
    return {
        **{k: row[k] for k in ("id", "name", "role", "agent", "avatar", "availability", "version")},
        "skills": json.loads(row["skills"]),
        "active": bool(row["active"]),
    }


def own_profile(row):
    return {**public_profile(row), "handle": row["handle"], "admin": bool(row["admin"])}
