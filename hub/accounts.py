"""Enrollment, profiles and access management. No administrator mailbox access."""

import json
import secrets

from fastapi import APIRouter, HTTPException, Request, Response

from . import letters, modes
from . import models as m
from .db import EVERYONE, alert, digest, now, uid
from .security import (
    COOKIE,
    hash_password,
    identify,
    issue,
    own_profile,
    public_profile,
    session,
    verify,
)

router = APIRouter()


def find_member(db, member):
    return db.execute("SELECT * FROM members WHERE id=?", (member,)).fetchone()


def browser_profile(request, db, row):
    state = request.app.state
    policy = modes.current(state, db, row["id"])
    return {
        **own_profile(row),
        "isolated": policy["mode"] == "isolated",
        "mode_forced": policy["forced"],
        "mode_epoch": policy["epoch"],
        "draining": row["id"] in state.draining,
    }


def profile_values(profile):
    return (
        profile.name,
        profile.role,
        json.dumps(profile.skills, ensure_ascii=False),
        profile.agent,
        profile.avatar,
        profile.availability,
    )


def enroll(db, store, body: m.Join, encoded):
    first = not db.execute("SELECT 1 FROM members LIMIT 1").fetchone()
    at, member = now(), uid()
    if first:
        expected = store.bootstrap.read_text(encoding="utf8") if store.bootstrap.is_file() else ""
        ok = secrets.compare_digest(expected.encode(), body.code.encode())
    else:
        ok = db.execute(
            "SELECT 1 FROM invites WHERE digest=? AND used_by IS NULL AND expires>?",
            (digest(body.code), at),
        ).fetchone()
    if not ok:
        raise HTTPException(403, "邀请码无效、已使用或已过期")
    if db.execute("SELECT 1 FROM members WHERE handle=?", (body.handle,)).fetchone():
        raise HTTPException(409, "这个登录名已被使用")
    db.execute(
        """INSERT INTO members(id,handle,password,name,role,skills,agent,avatar,availability,admin,created)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (member, body.handle.lower(), encoded, *profile_values(body), int(first), at),
    )
    if not first:
        db.execute("UPDATE invites SET used_by=? WHERE digest=?", (member, digest(body.code)))
    alert(db, EVERYONE)
    return member, first


def limit_login(request):
    request.app.state.limiter.check("auth", request.client.host if request.client else "local")


@router.get("/setup")
def setup(request: Request):
    with request.app.state.store.connect() as db:
        first = not db.execute("SELECT 1 FROM members LIMIT 1").fetchone()
        try:
            user = identify(request, db)
            me = (
                browser_profile(request, db, find_member(db, user.id))
                if user.kind == "browser"
                else None
            )
        except HTTPException:
            me = None
        return {"first": first, "me": me}


@router.post("/join", status_code=201)
def join(request: Request, response: Response, body: m.Join):
    limit_login(request)
    store = request.app.state.store
    encoded = hash_password(body.password)
    with store.connect(write=True) as db:
        member, first = enroll(db, store, body, encoded)
        session(db, member, response, request.app.state.secure)
        profile = browser_profile(request, db, find_member(db, member))
    if first:
        store.bootstrap.unlink(missing_ok=True)
    return profile


@router.post("/login")
def login(request: Request, response: Response, body: m.Login):
    limit_login(request)
    store = request.app.state.store
    with store.connect() as db:
        row = db.execute(
            "SELECT * FROM members WHERE handle=? AND active=1", (body.handle,)
        ).fetchone()
    if not verify(row["password"] if row else None, body.password):
        raise HTTPException(401, "登录名或密码不正确")
    with store.connect(write=True) as db:
        current = find_member(db, row["id"])
        if not current["active"] or current["password"] != row["password"]:
            raise HTTPException(401, "账号状态已变更")
        session(db, current["id"], response, request.app.state.secure)
        return browser_profile(request, db, current)


@router.post("/logout")
def logout(request: Request, response: Response):
    with request.app.state.store.connect(write=True) as db:
        db.execute(
            "DELETE FROM credentials WHERE kind='browser' AND digest=?",
            (digest(request.cookies.get(COOKIE, "")),),
        )
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/password")
def change_password(request: Request, response: Response, body: m.ChangePassword):
    limit_login(request)
    store = request.app.state.store
    with store.connect() as db:
        user = identify(request, db)
        user.human()
        row = find_member(db, user.id)
    if not verify(row["password"], body.current):
        raise HTTPException(403, "当前密码不正确")
    encoded = hash_password(body.password)
    with store.connect(write=True) as db:
        identify(request, db).human()
        db.execute("UPDATE members SET password=? WHERE id=?", (encoded, user.id))
        db.execute("DELETE FROM credentials WHERE member=?", (user.id,))
        session(db, user.id, response, request.app.state.secure)
    return {"ok": True}


@router.get("/me")
def me(request: Request):
    with request.app.state.store.connect() as db:
        user = identify(request, db)
        row = find_member(db, user.id)
        if user.kind != "browser":
            return public_profile(row, legacy=not user.scope)
        return browser_profile(request, db, row)


@router.put("/me")
def update(request: Request, body: m.Edit):
    with request.app.state.store.connect(write=True) as db:
        user = identify(request, db)
        user.human()
        row = db.execute(
            """UPDATE members SET name=?,avatar=?,
               version=version+1 WHERE id=? AND version=? RETURNING *""",
            (body.name, body.avatar, user.id, body.version),
        ).fetchone()
        if not row:
            raise letters.conflict()
        alert(db, EVERYONE)
        return browser_profile(request, db, row)


@router.get("/members")
def members(request: Request, q: str = ""):
    with request.app.state.store.connect() as db:
        user = identify(request, db)
        legacy = user.kind == "agent" and not user.scope
        profiles = []
        for row in db.execute("SELECT * FROM members ORDER BY created,rowid"):
            p = public_profile(row, legacy=legacy)
            if not p["active"] and user.kind != "browser":
                continue
            text = (
                " ".join([p["name"], p["agent"], p["role"], *p["skills"]]) if legacy else p["name"]
            )
            if q.strip().casefold() in text.casefold():
                profiles.append(p)
        return {"self": user.id, "members": profiles}


@router.get("/tokens")
def tokens(request: Request):
    with request.app.state.store.connect() as db:
        user = identify(request, db)
        user.human()
        return [
            dict(r)
            for r in db.execute(
                """SELECT c.id,c.label,c.created,c.expires,coalesce(x.scope,'legacy') AS scope,
                      x.parent,x.seen,EXISTS(SELECT 1 FROM screen_topics s WHERE s.credential=c.id) AS topics
                      FROM credentials c LEFT JOIN connections x ON x.credential=c.id
                      WHERE member=?
               AND kind='agent' AND expires>? ORDER BY created DESC""",
                (user.id, now()),
            )
        ]


@router.put("/tokens/{token_id}/topics")
def topics(request: Request, token_id: m.ID, body: m.Topics):
    with request.app.state.store.connect(write=True) as db:
        user = identify(request, db)
        user.human()
        screen = db.execute(
            """SELECT x.parent FROM credentials c JOIN connections x ON x.credential=c.id
               WHERE c.id=? AND c.member=? AND x.scope='screen' AND c.expires>?""",
            (token_id, user.id, now()),
        ).fetchone()
        if not screen:
            raise HTTPException(404, "找不到这台 Agent Desk")
        if body.enabled:
            if user.isolated():
                raise HTTPException(403, "隔离配置禁止显示标题详情")
            db.execute("INSERT OR IGNORE INTO screen_topics VALUES(?)", (token_id,))
        else:
            db.execute("DELETE FROM screen_topics WHERE credential=?", (token_id,))
            request.app.state.handoffs.screen_off(screen["parent"])
        return {"enabled": body.enabled}


@router.post("/tokens", status_code=201)
def token(request: Request, body: m.Token):
    with request.app.state.store.connect(write=True) as db:
        user = identify(request, db)
        user.human()
        if (
            db.execute(
                "SELECT count(*) FROM credentials WHERE member=? AND kind='agent' AND expires>?",
                (user.id, now()),
            ).fetchone()[0]
            >= 8
        ):
            raise HTTPException(409, "请先撤销闲置令牌，每人最多 8 个")
        return {"token": issue(db, user.id, "agent", body.label)}


@router.delete("/tokens/{token_id}")
def revoke(request: Request, token_id: m.ID):
    with request.app.state.store.connect(write=True) as db:
        user = identify(request, db)
        user.human()
        db.execute(
            "DELETE FROM credentials WHERE member=? AND id=? AND kind='agent'", (user.id, token_id)
        )
    return {"ok": True}


@router.post("/invites", status_code=201)
def invite(request: Request, body: m.Invite):
    with request.app.state.store.connect(write=True) as db:
        user = identify(request, db)
        user.manager()
        at = now()
        if (
            db.execute(
                "SELECT count(*) FROM invites WHERE expires>? AND used_by IS NULL", (at,)
            ).fetchone()[0]
            + body.count
            > 50
        ):
            raise HTTPException(409, "最多保留 50 个待使用的邀请码")
        codes = []
        for _ in range(body.count):
            code = "join_" + secrets.token_urlsafe(18)
            key = uid()
            db.execute(
                "INSERT INTO invites VALUES (?,?,?,?,?,NULL)",
                (key, digest(code), user.id, at, at + 7 * 86400),
            )
            codes.append({"id": key, "code": code, "expires": at + 7 * 86400})
        return codes


@router.get("/invites")
def invitations(request: Request):
    with request.app.state.store.connect() as db:
        identify(request, db).manager()
        return [
            dict(r)
            for r in db.execute(
                """SELECT id,created,expires FROM invites WHERE used_by IS NULL AND expires>?
               ORDER BY created DESC""",
                (now(),),
            )
        ]


@router.delete("/invites/{invite_id}")
def invalidate(request: Request, invite_id: m.ID):
    with request.app.state.store.connect(write=True) as db:
        identify(request, db).manager()
        db.execute("DELETE FROM invites WHERE id=? AND used_by IS NULL", (invite_id,))
    return {"ok": True}


@router.post("/members/{member}/disable")
def disable(request: Request, member: m.ID):
    with request.app.state.store.connect(write=True) as db:
        identify(request, db).manager()
        row = find_member(db, member)
        if not row or row["admin"]:
            raise HTTPException(403, "无法停用管理员或未知成员")
        db.execute("UPDATE members SET active=0,version=version+1 WHERE id=?", (member,))
        db.execute("DELETE FROM credentials WHERE member=?", (member,))
        letters.cancel_active(db, member)
        alert(db, EVERYONE)
    return {"ok": True}
