"""Live, member-wide delegation policy. All decisions share the mailbox transaction."""

import os
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request

from . import models as m
from .db import EVERYONE, alert, expire, now, protect_work, revoke_pending_access
from .security import PLUGIN_PROTOCOL, identify

router = APIRouter()


def configure(state, selection):
    """Preserve a former deployment's explicit restrictions on either entry point."""
    if selection == "*":
        state.protected = None
    elif selection == "none":
        state.protected = frozenset()
    else:
        state.protected = frozenset(selection.split(","))
        if not all(re.fullmatch("[a-f0-9]{32}", key) for key in state.protected):
            raise ValueError("HUB_ISOLATED_MEMBERS 需要 *、none 或逗号分隔的完整成员 ID")
    state.draining = frozenset(filter(None, os.getenv("HUB_DRAINING_MEMBERS", "").split(",")))
    if not all(re.fullmatch("[a-f0-9]{32}", key) for key in state.draining):
        raise ValueError("HUB_DRAINING_MEMBERS 需要逗号分隔的完整成员 ID")
    state.allow_mixed = os.getenv("HUB_ALLOW_MIXED_DELIVERY", "1") == "1"


class Selection(m.Model):
    member: m.ID
    mode: Literal["ordinary", "isolated"]
    revision: m.Version
    team_revision: m.Version


class Requirement(m.Model):
    forced: bool
    revision: m.Version


class MemberRequirement(Requirement):
    team_revision: m.Version


def team(db):
    row = db.execute("SELECT * FROM team_mode WHERE singleton=1").fetchone()
    return {"forced": bool(row["forced"]), "revision": row["revision"]}


def describe(state, row, policy):
    member = row["id"]
    deployment = state.protected is None or member in state.protected
    forced = deployment or policy["forced"] or bool(row["forced"])
    isolated = forced or bool(row["isolated"])
    return {
        "member": member,
        "mode": "isolated" if isolated else "ordinary",
        "preference": "isolated" if row["isolated"] else "ordinary",
        "forced": forced,
        "member_forced": bool(row["forced"]),
        "team_forced": policy["forced"],
        "deployment_forced": deployment,
        "revision": row["revision"] or 1,
        "team_revision": policy["revision"],
        "epoch": row["epoch"] or 0,
        "mixed": state.allow_mixed,
    }


SELECT = """SELECT m.id,m.name,m.handle,p.isolated,p.forced,p.revision,p.epoch
            FROM members m LEFT JOIN member_modes p ON p.member=m.id WHERE m.active=1"""


def current(state, db, member):
    row = db.execute(SELECT + " AND m.id=?", (member,)).fetchone()
    if not row:
        raise HTTPException(404, "成员不存在或已停用")
    return describe(state, row, team(db))


def roster(state, db):
    policy = team(db)
    return {
        "team": policy,
        "members": [
            {**describe(state, row, policy), "name": row["name"], "handle": row["handle"]}
            for row in db.execute(SELECT + " ORDER BY m.created,m.rowid")
        ],
    }


def require_current(ok):
    if not ok:
        raise HTTPException(409, "安全设置已有变化，请重新打开并核对")


def sync_deployment(state):
    """Reconcile before serving. A crash must never record policy without revocation."""
    protected = "*" if state.protected is None else ",".join(sorted(state.protected))
    settings = (protected, ",".join(sorted(state.draining)), int(state.allow_mixed))
    with state.store.connect(write=True) as db:
        old = db.execute(
            "SELECT protected,draining,mixed FROM deployment WHERE singleton=1"
        ).fetchone()
        if old and tuple(old) == settings:
            return
        previous = set(old["protected"].split(",")) if old else set()
        draining = set(old["draining"].split(",")) if old else set()
        policy = team(db)
        changed = {True: set(), False: set()}
        for row in db.execute(
            """SELECT m.id,p.isolated,p.forced,p.revision,p.epoch
               FROM members m LEFT JOIN member_modes p ON p.member=m.id"""
        ):
            member = row["id"]
            current_mode = describe(state, row, policy)["mode"] == "isolated"
            was_isolated = bool(
                policy["forced"]
                or row["forced"]
                or row["isolated"]
                or "*" in previous
                or member in previous
            )
            if (
                not old
                or current_mode != was_isolated
                or old["mixed"] != settings[2]
                or (member in draining) != (member in state.draining)
            ):
                changed[current_mode].add(member)
        if not old and changed[False]:
            # A pre-v8 database cannot prove which ordinary-looking mail was
            # previously deployment-protected. Preserve it for independent review.
            protect_work(db, [(member,) for member in changed[False]])
        for isolated, members in changed.items():
            rotate(state, db, members, isolated)
        if old or any(changed.values()):
            db.execute("UPDATE team_mode SET revision=revision+1")
            alert(db, EVERYONE)
        db.execute(
            "INSERT OR REPLACE INTO deployment(singleton,protected,draining,mixed) VALUES(1,?,?,?)",
            settings,
        )


def rotate(state, db, changed, isolated):
    """Never transfer ownership or a session binding. Never lower old mail's label."""
    if not changed:
        return
    items = [(member,) for member in changed]
    db.executemany(
        """INSERT INTO member_modes(member,epoch) VALUES(?,1)
           ON CONFLICT(member) DO UPDATE SET epoch=epoch+1""",
        items,
    )
    db.executemany(
        """UPDATE agents SET version=version+1,lease=NULL,seen=0
           WHERE owner=? AND id IN (SELECT agent FROM plugin_agents)""",
        items,
    )
    if isolated:
        protect_work(db, items)
    else:
        db.executemany(
            "DELETE FROM isolated_agents WHERE agent IN (SELECT id FROM agents WHERE owner=?)",
            items,
        )
    revoke_pending_access(db, items)
    touched = {
        r["id"]
        for r in db.execute(
            """SELECT l.id,l.sender,l.recipient FROM letters l JOIN plugin_mail p ON p.letter=l.id
               WHERE l.state IN ('open','accepted','replied')"""
        )
        if r["sender"] in changed or r["recipient"] in changed
    }
    state.handoffs.invalidate_modes(db, changed, touched)
    for key, pending in list(state.review_requests.items()):
        if pending.member in changed:
            del state.review_requests[key]
    for row in db.execute("SELECT id,member FROM credentials WHERE kind='agent'"):
        if row["member"] in changed:
            state.reviewers.pop(row["id"], None)
    for slot in list(state.drafts):
        if slot[0] in changed or slot[2] in touched:
            del state.drafts[slot]


@router.get("/plugin/mode")
def plugin_mode(request: Request):
    """No body, role list or review capability in the routing decision."""
    with request.app.state.store.connect() as db:
        user = identify(request, db)
        if user.scope != "plugin":
            raise HTTPException(403, "请使用已配对的插件")
        return {
            "protocol": PLUGIN_PROTOCOL,
            "member": user.id,
            "connection": user.credential,
            "isolated": user.isolated(),
            "epoch": user.epoch,
        }


@router.get("/security/mode")
def personal(request: Request):
    state = request.app.state
    with state.store.connect() as db:
        user = identify(request, db)
        user.human()
        info = current(state, db, user.id)
        count = db.execute(
            """SELECT count(*) FROM letters l JOIN plugin_mail p ON p.letter=l.id
               WHERE (l.sender=? OR l.recipient=?) AND l.state IN ('open','accepted','replied')""",
            (user.id, user.id),
        ).fetchone()[0]
        return {**info, "pending": count}


def update(state, db, member, body, admin):
    policy = current(state, db, member)
    require_current(
        body.revision == policy["revision"] and body.team_revision == policy["team_revision"]
    )
    if admin:
        value = body.forced
        existing = policy["member_forced"]
        field = "forced"
    else:
        if policy["forced"]:
            raise HTTPException(403, "管理员要求使用隔离模式，个人无法更改")
        value = body.mode == "isolated"
        existing = policy["preference"] == "isolated"
        field = "isolated"
    if existing == value:
        return policy
    db.execute(
        f"""INSERT INTO member_modes(member,{field},revision) VALUES(?,?,2)
            ON CONFLICT(member) DO UPDATE SET {field}=excluded.{field},revision=revision+1""",
        (member, int(value)),
    )
    after = current(state, db, member)
    if after["mode"] != policy["mode"]:
        rotate(state, db, {member}, after["mode"] == "isolated")
    alert(db, EVERYONE)
    return current(state, db, member)


@router.put("/security/mode")
def change_personal(request: Request, body: Selection):
    state = request.app.state
    with state.store.connect(write=True) as db:
        user = identify(request, db)
        user.human()
        require_current(user.id == body.member)
        state.limiter.check("mode", user.id)
        expire(db, now())
        return update(state, db, user.id, body, False)


@router.get("/security/policies")
def policies(request: Request):
    state = request.app.state
    with state.store.connect() as db:
        identify(request, db).manager()
        return roster(state, db)


@router.put("/security/policies/{member}")
def force_member(request: Request, member: m.ID, body: MemberRequirement):
    state = request.app.state
    with state.store.connect(write=True) as db:
        user = identify(request, db)
        user.manager()
        state.limiter.check("policy", user.id, 120)
        expire(db, now())
        return update(state, db, member, body, True)


@router.put("/security/policies")
def force_team(request: Request, body: Requirement):
    state = request.app.state
    with state.store.connect(write=True) as db:
        user = identify(request, db)
        user.manager()
        state.limiter.check("team-policy", user.id)
        before = roster(state, db)
        require_current(body.revision == before["team"]["revision"])
        if before["team"]["forced"] != body.forced:
            expire(db, now())
            db.execute("UPDATE team_mode SET forced=?,revision=revision+1", (int(body.forced),))
            changed = {
                p["member"]
                for p in before["members"]
                if not p["deployment_forced"]
                and not p["member_forced"]
                and p["preference"] == "ordinary"
            }
            rotate(state, db, changed, body.forced)
            alert(db, EVERYONE)
        return roster(state, db)
