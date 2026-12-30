"""Volatile, two-phase starts. SQLite serializes every mutation before this lock.

A heartbeat may renew one existing generation. It cannot enroll. Browser
approval, reservation, commit and delivery are distinct capabilities. Only
the letter state and the actual pickup receipt survive a Hub restart.
"""

import threading
from dataclasses import dataclass, field
from typing import Literal

from fastapi import APIRouter, HTTPException, Request

from . import letters, plugin
from . import models as m
from .db import alert, digest, expire, now, uid
from .security import identify

router = APIRouter()
LEASE = 20
QUEUE_TTL = 120
RESERVE_TTL = 10
PICKUP_TTL = 90
DRAFT_TTL = 600


class Listener(m.Model):
    listener: m.ID


class Prepare(Listener):
    protocol: Literal["handoff-v2"]


class Register(Listener):
    challenge: m.ID
    web: bool
    device: bool


class Poll(Listener):
    generation: m.ID | None = None
    busy: bool


class Stop(Listener):
    generation: m.ID | None = None


class Start(m.Model):
    offer: m.ID
    version: m.Version


class Reserve(m.Model):
    operation: m.ID
    intent: Literal["start", "read"]
    version: m.Version
    role_version: m.Version
    stage: Literal["open", "accepted", "working", "replied", "done"]
    listener: m.ID | None = None
    generation: m.ID | None = None
    stream: plugin.Stream | None = None


class Confirm(m.Model):
    operation: m.ID
    reservation: m.ID


class Pickup(m.Model):
    operation: m.ID | None = None
    pickup: m.ID | None = None


class Draft(m.Model):
    version: m.Version
    role_version: m.Version


@dataclass(frozen=True)
class Review:
    connection: str
    version: int
    role_version: int
    token: str
    until: int


@dataclass
class Click:
    browser: str
    version: int
    role_version: int
    until: int
    operation: str | None = None


@dataclass
class Terminal:
    connection: str
    listener: str
    until: int
    web: bool
    device: bool
    generation: str = field(default_factory=uid)
    queue: dict[str, Click] = field(default_factory=dict)
    rotations: dict[str, str] = field(default_factory=dict)

    def offer(self, browser, letter, version, role_version):
        salt = self.rotations.get(letter, self.generation)
        return digest(f"{salt}:{browser}:{letter}:{version}:{role_version}")[:32]

    def drop(self, db, member, letter):
        if self.queue.pop(letter, None):
            # A delayed POST must not enqueue the same click a second time.
            self.rotations[letter] = uid()
            alert(db, member)


@dataclass
class Job:
    connection: str
    letter: str
    agent: str
    version: int
    role_version: int
    stage: str
    intent: str
    until: int
    reservation: str
    generation: str | None = None
    listener: str | None = None
    browser: str | None = None
    stream: str | None = None
    result: dict | None = None
    pickup: str | None = None


def require(condition):
    if not condition:
        raise letters.conflict()


def role(db, user, row, *, reading=False):
    agent = db.execute(
        """SELECT a.version, a.paused FROM agents a JOIN plugin_agents p ON p.agent=a.id
           WHERE a.id=? AND a.owner=? AND a.binding=?""",
        (row["agent_id"], user.id, user.route),
    ).fetchone()
    # The person may still inspect previously accepted mail after a pause.
    require(agent and (reading or not agent["paused"]))
    return agent["version"]


def stage(row):
    return "working" if row["state"] == "accepted" and row["picked_at"] else row["state"]


def browser_live(db, user, browser, at):
    return db.execute(
        "SELECT 1 FROM credentials WHERE id=? AND member=? AND kind='browser' AND expires>?",
        (browser, user.id, at),
    ).fetchone()


class Handoffs:
    def __init__(self):
        self.lock = threading.Lock()
        self.terminals = {}
        self.challenges = {}
        self.jobs = {}
        self.reviews = {}

    def invalidate_modes(self, db, members, letters):
        """Called with the same SQLite write lock as enrollment and confirmation."""
        with self.lock:
            for key, terminal in list(self.terminals.items()):
                if key[0] in members:
                    del self.terminals[key]
                else:
                    for letter in terminal.queue.keys() & letters:
                        terminal.drop(db, key[0], letter)
            for nonce, (key, *_) in list(self.challenges.items()):
                if key[0] in members:
                    del self.challenges[nonce]
            for key, job in list(self.jobs.items()):
                if key[0] in members or job.letter in letters:
                    del self.jobs[key]
            for key in list(self.reviews):
                if key[0] in members or key[2] in letters:
                    del self.reviews[key]

    def annotate(self, db, user, items):
        """Only the addressee gets an opaque button, never a route or an online roster."""
        if user.kind != "browser":
            return
        letters.annotate_holds(db, user, items)
        if user.isolated():
            return
        eligible = [
            item
            for item in items
            if item["by_plugin"]
            and not item.get("delivery_hold")
            and item["recipient"] == user.id
            and item["state"] == "open"
        ]
        if not eligible:
            return
        at = now()
        connections = {
            row[0]
            for row in db.execute(
                """SELECT c.id FROM credentials c JOIN connections x ON x.credential=c.id
                   WHERE c.member=? AND x.scope='plugin' AND c.expires>?""",
                (user.id, at),
            )
        }
        roles = {
            row["id"]: (row["binding"], row["version"])
            for row in db.execute(
                """SELECT id,binding,version FROM agents WHERE owner=? AND NOT paused
                   AND NOT EXISTS(SELECT 1 FROM isolated_agents ia WHERE ia.agent=agents.id)""",
                (user.id,),
            )
        }
        with self.lock:
            for item in eligible:
                if item["expires"] <= at or item["agent_id"] not in roles:
                    continue
                binding, version = roles[item["agent_id"]]
                terminal = self.terminals.get((user.id, binding))
                if (
                    not terminal
                    or not terminal.web
                    or terminal.until <= at
                    or terminal.connection not in connections
                ):
                    continue
                click = terminal.queue.get(item["id"])
                item["handoff"] = {
                    "offer": terminal.offer(user.credential, item["id"], item["version"], version),
                    "queued_until": click.until
                    if click and click.until > at and click.role_version == version
                    else None,
                }
                if click and click.operation and item["handoff"]["queued_until"]:
                    item["handoff"]["reserved"] = True

    def enqueue(self, db, user, letter, body):
        if user.isolated():
            raise letters.missing()
        at = now()
        row = db.execute(
            """SELECT l.id,l.sender,l.recipient,l.version,l.state,l.expires,
                      a.binding,a.paused,a.version AS role_version
               FROM letters l JOIN plugin_mail p ON p.letter=l.id
               JOIN letter_routes r ON r.letter=l.id JOIN agents a ON a.id=r.agent_id
               WHERE l.id=? AND l.recipient=? AND a.owner=? AND l.sent IS NOT NULL
                 AND NOT EXISTS(SELECT 1 FROM isolated_agents ia WHERE ia.agent=a.id)
                 AND NOT EXISTS(SELECT 1 FROM isolated_participants ip
                                WHERE ip.letter=l.id AND ip.member=l.recipient)""",
            (letter, user.id, user.id),
        ).fetchone()
        if not row:
            raise letters.missing()
        letters.check_delivery(db, user, row, browser_handoff=True)
        require(
            row["state"] == "open"
            and row["version"] == body.version
            and not row["paused"]
            and row["expires"] > at
        )
        with self.lock:
            terminal = self.terminals.get((user.id, row["binding"]))
            if (
                not terminal
                or not terminal.web
                or terminal.until <= at
                or terminal.offer(user.credential, letter, body.version, row["role_version"])
                != body.offer
                or not db.execute(
                    "SELECT 1 FROM credentials WHERE id=? AND member=? AND expires>?",
                    (terminal.connection, user.id, at),
                ).fetchone()
            ):
                raise HTTPException(409, "请在原会话开启网页交办，再刷新问题进度")
            previous = terminal.queue.get(letter)
            if previous and previous.role_version == row["role_version"]:
                require(previous.until > at)
                return {"queued_until": previous.until}
            until = min(at + QUEUE_TTL, row["expires"])
            terminal.queue[letter] = Click(
                user.credential, body.version, row["role_version"], until
            )
            alert(db, user.id)
            return {"queued_until": until}

    def prepare(self, db, user, body):
        key = user.id, user.route
        require(
            db.execute(
                """SELECT 1 FROM agents a JOIN plugin_agents p ON p.agent=a.id
               WHERE a.owner=? AND a.binding=? AND NOT EXISTS(
                   SELECT 1 FROM isolated_agents ia WHERE ia.agent=a.id) LIMIT 1""",
                key,
            ).fetchone()
        )
        with self.lock:
            challenge = uid()
            self.challenges[challenge] = (
                key,
                user.credential,
                digest(body.listener),
                now() + RESERVE_TTL,
            )
            return {"protocol": body.protocol, "challenge": challenge}

    def register(self, db, user, body):
        key = user.id, user.route
        owner = digest(body.listener)
        with self.lock:
            attempt = self.challenges.get(body.challenge)
            at = now()
            require(
                attempt
                and attempt[:3] == (key, user.credential, owner)
                and attempt[3] > at
                and (body.web or body.device)
            )
            previous = self.terminals.get(key)
            if previous and previous.listener == owner:
                # A lost enrollment acknowledgement must not reset the queue,
                # take over a newer connection or revive an expired lease.
                require(
                    previous.connection == user.credential
                    and previous.until > at
                    and previous.web == body.web
                    and previous.device == body.device
                )
                del self.challenges[body.challenge]
                return {"generation": previous.generation}
            # A late registration prepared for the previous generation cannot
            # undo a replacement. Neither a poll nor an old button can register.
            self._retire(key)
            terminal = self.terminals[key] = Terminal(
                user.credential, owner, at + LEASE, body.web, body.device
            )
            alert(db, user.id)
            return {"generation": terminal.generation}

    def _retire(self, key, connection=None, owner=None, generation=None):
        terminal = self.terminals.get(key)
        for nonce, (scope, cid, who, _) in list(self.challenges.items()):
            if scope == key and (owner is None or (who == owner and connection == cid)):
                del self.challenges[nonce]
        if terminal and (
            owner is None
            or (
                terminal.connection == connection
                and terminal.listener == owner
                and generation in (None, terminal.generation)
            )
        ):
            del self.terminals[key]
        for k, job in list(self.jobs.items()):
            if (
                k[:2] == key
                and job.generation
                and (
                    owner is None
                    or (
                        job.listener == owner
                        and job.connection == connection
                        and generation in (None, job.generation)
                    )
                )
            ):
                del self.jobs[k]

    def stop(self, db, user, body):
        key = user.id, user.route
        with self.lock:
            terminal = self.terminals.get(key)
            self._retire(key, user.credential, digest(body.listener), body.generation)
            if terminal and key not in self.terminals:
                alert(db, user.id)
        return {"ok": True}

    def screen_off(self, connection):
        # Re-enabling title access must not revive an earlier touch or send
        # ticket. Keep any web queue under the same registration intact.
        with self.lock:
            for terminal in self.terminals.values():
                if terminal.connection == connection:
                    terminal.device = False
            for key, job in list(self.jobs.items()):
                if job.connection == connection and job.stream:
                    del self.jobs[key]

    def _terminal(self, user, body):
        terminal = self.terminals.get((user.id, user.route))
        require(
            terminal
            and body.listener
            and terminal.until > now()
            and terminal.connection == user.credential
            and terminal.listener == digest(body.listener)
            and terminal.generation == body.generation
        )
        return terminal

    def device(self, user, body):
        with self.lock:
            require(self._terminal(user, body).device)

    def poll(self, db, user, body):
        if not body.generation:
            # Existing plugins can still work manually, but never claim from a poll.
            return {"start": None, "manual_only": True}
        with self.lock:
            terminal = self._terminal(user, body)
            at = now()
            terminal.until = at + LEASE
            if (
                body.busy
                or not terminal.web
                or any(
                    k[:2] == (user.id, user.route)
                    and job.intent == "start"
                    and job.pickup
                    and job.until > at
                    for k, job in self.jobs.items()
                )
            ):
                return {"start": None}
            for letter, click in list(terminal.queue.items()):
                row = plugin.routed(db, user, letter, "recipient")
                if (
                    click.until <= at
                    or row["expires"] <= at
                    or row["state"] != "open"
                    or row["version"] != click.version
                    or not browser_live(db, user, click.browser, at)
                    or not db.execute(
                        "SELECT 1 FROM agents WHERE id=? AND version=? AND NOT paused",
                        (row["agent_id"], click.role_version),
                    ).fetchone()
                ):
                    terminal.drop(db, user.id, letter)
                    continue
                if click.operation:
                    return {"start": None}
                click.operation = uid()
                click.until = min(at + RESERVE_TTL, click.until, row["expires"], terminal.until)
                alert(db, user.id)
                return {
                    "start": self._book(
                        user,
                        row,
                        click.operation,
                        click.role_version,
                        "start",
                        click.until,
                        terminal.generation,
                        listener=terminal.listener,
                        browser=click.browser,
                    )
                }
            return {"start": None}

    def _book(self, user, row, operation, version, intent, until, generation, **source):
        key = user.id, user.route, operation
        require(key not in self.jobs)
        reservation = uid()
        self.jobs[key] = Job(
            user.credential,
            row["id"],
            row["agent_id"],
            row["version"],
            version,
            stage(row),
            intent,
            until,
            digest(reservation),
            generation,
            **source,
        )
        return {
            "id": row["id"],
            "agent": row["agent_id"],
            "version": row["version"],
            "role_version": version,
            "operation": operation,
            "reservation": reservation,
            "until": until,
        }

    def reserve(self, db, user, letter, body):
        row = plugin.routed(db, user, letter, "recipient")
        letters.check_delivery(db, user, row)
        reading = body.intent == "read"
        require(
            body.stage == stage(row)
            and row["version"] == body.version
            and role(db, user, row, reading=reading) == body.role_version
            and (
                row["state"] in ("accepted", "replied", "done")
                if reading
                else body.stage in ("open", "accepted")
            )
        )
        at = now()
        until = at + RESERVE_TTL
        if row["state"] in ("open", "accepted"):
            until = min(until, row["expires"])
        require(until > at)
        with self.lock:
            if body.stream is not None:
                require(body.listener and body.generation and not reading)
                terminal = self._terminal(user, body)
                require(terminal.device)
                plugin.check_screen(db, user, letter, body.stream, body.version)
                until = min(until, terminal.until)
            else:
                require(not body.listener and not body.generation)
            return self._book(
                user,
                row,
                body.operation,
                body.role_version,
                body.intent,
                until,
                body.generation,
                listener=digest(body.listener) if body.listener else None,
                stream=body.stream,
            )

    def _check_source(self, db, user, job, version):
        if job.browser:
            require(browser_live(db, user, job.browser, now()))
        if job.stream:
            plugin.check_screen(db, user, job.letter, job.stream, version)

    def confirm(self, db, user, letter, body):
        row = plugin.routed(db, user, letter, "recipient")
        letters.check_delivery(db, user, row)
        with self.lock:
            at = now()
            job = self.jobs.get((user.id, user.route, body.operation))
            require(
                job
                and job.until > at
                and job.connection == user.credential
                and job.letter == letter
                and job.reservation == digest(body.reservation)
                and job.agent == row["agent_id"]
            )
            if job.result:
                # Lost response: the route can learn the outcome, never wake or
                # fetch twice. In particular, do not return a new pickup token.
                require(job.result["version"] == row["version"])
                return {**job.result, "duplicate": True}
            require(
                job.version == row["version"]
                and job.stage == stage(row)
                and job.role_version == role(db, user, row, reading=job.intent == "read")
                and (row["state"] not in ("open", "accepted") or row["expires"] > at)
            )
            terminal = self.terminals.get((user.id, user.route))
            if job.generation:
                require(
                    terminal
                    and terminal.until > at
                    and terminal.connection == user.credential
                    and terminal.generation == job.generation
                )
            if job.browser:
                click = terminal.queue.get(letter)
                require(click and click.operation == body.operation and click.until > at)
            self._check_source(db, user, job, row["version"])
            # An accepted-but-unread row can have only one outstanding start.
            # Even two authenticated connections to the same route compete here.
            for key, other in self.jobs.items():
                if key[:2] != (user.id, user.route):
                    continue
                if other.result and other.pickup and other.until > at:
                    require(other.intent != "start" or job.intent != "start")
                    require(other.letter != letter)
            if row["state"] == "open":
                letters.apply_transition(
                    db, user, row, m.Action(action="accept", version=job.version)
                )
                row = plugin.routed(db, user, letter, "recipient")
            if terminal:
                terminal.drop(db, user.id, letter)
            pickup = uid()
            job.pickup = digest(pickup)
            job.until = at + PICKUP_TTL
            if row["state"] == "accepted":
                job.until = min(job.until, row["expires"])
            job.result = {
                "id": letter,
                "agent": job.agent,
                "state": row["state"],
                "version": row["version"],
                "role_version": job.role_version,
                "operation": body.operation,
            }
            return {**job.result, "pickup": pickup}

    def accepted(self, db, user, row):
        """Manual acceptance only retires the offer. Reading needs its own grant."""
        with self.lock:
            terminal = self.terminals.get((user.id, user.route))
            if terminal:
                terminal.drop(db, user.id, row["id"])

    def _pending(self, db, user, row, body):
        """Check the single-use grant under the handoff lock without consuming it."""
        require(body.operation and body.pickup)
        key = user.id, user.route, body.operation
        job = self.jobs.get(key)
        token = digest(body.pickup)
        require(
            job
            and job.result
            and job.connection == user.credential
            and job.letter == row["id"]
            and job.agent == row["agent_id"]
            and job.result["version"] == row["version"]
            and job.until > now()
            and job.pickup == token
            and job.role_version == role(db, user, row, reading=job.intent == "read")
            and (job.intent == "read" or not row["picked_at"])
        )
        self._check_source(db, user, job, row["version"])
        return job

    def ready(self, db, user, letter, body):
        """The confirmation response may have crossed a revocation or cancellation."""
        row = plugin.routed(db, user, letter, "recipient")
        letters.check_delivery(db, user, row)
        with self.lock:
            job = self._pending(db, user, row, body)
            terminal = self.terminals.get((user.id, user.route))
            require(
                job.intent == "start"
                and row["state"] == "accepted"
                and terminal
                and terminal.until > now()
                and terminal.generation == job.generation
                and terminal.connection == job.connection
            )
            return {"ready": True}

    def pickup(self, db, user, row, body):
        letter = row["id"]
        with self.lock:
            job = self._pending(db, user, row, body)
            job.pickup = None
        # Do not issue receipts for metadata queries, commits or duplicates.
        item = letters.read_by_session(db, user, letter)
        return {
            **letters.summary(row),
            "picked_at": item["picked_at"],
            "mission": item["mission"],
            "question": item["question"],
        }

    def draft(self, db, user, letter, body):
        """Invalidate any earlier revision across connections, without uploading draft text."""
        row = plugin.routed(db, user, letter, "recipient")
        letters.check_delivery(db, user, row)
        require(
            row["state"] == "accepted"
            and row["picked_at"]
            and row["expires"] > now()
            and row["version"] == body.version
            and role(db, user, row) == body.role_version
        )
        token = uid()
        with self.lock:
            self.reviews[user.id, user.route, letter] = Review(
                user.credential,
                row["version"],
                body.role_version,
                digest(token),
                min(row["expires"], now() + DRAFT_TTL),
            )
        return {"draft": token}

    def check_reply(self, user, row, role_version, body):
        with self.lock:
            approval = self.reviews.get((user.id, user.route, row["id"]))
            require(
                approval
                and approval.connection == user.credential
                and approval.version == row["version"] == body.version
                and approval.role_version == role_version
                and approval.until > now()
                and body.draft
                and approval.token == digest(body.draft)
                and body.role_version == role_version
            )

    def prune(self, db, at):
        with self.lock:
            for nonce, entry in list(self.challenges.items()):
                if entry[3] <= at:
                    del self.challenges[nonce]
            for key, job in list(self.jobs.items()):
                if job.until <= at:
                    del self.jobs[key]
            for key, approval in list(self.reviews.items()):
                if approval.until <= at:
                    del self.reviews[key]
            for key, terminal in list(self.terminals.items()):
                if terminal.until <= at:
                    del self.terminals[key]
                    alert(db, key[0])
                    continue
                for letter, click in list(terminal.queue.items()):
                    if click.until <= at:
                        terminal.drop(db, key[0], letter)


@router.post("/letters/{letter}/start", status_code=202)
def start(request: Request, letter: m.ID, body: Start):
    state = request.app.state
    with state.store.connect(write=True) as db:
        user = identify(request, db)
        user.human()
        state.limiter.check("start", user.id, 60)
        expire(db, now())
        return state.handoffs.enqueue(db, user, letter, body)


def update(request, operation, *args):
    state = request.app.state
    with state.store.connect(write=True) as db:
        user = identify(request, db)
        user.plugin()
        plugin.require_ordinary(user)
        state.limiter.check("control", user.id, 600)
        return operation(db, user, *args)


@router.post("/plugin/control/prepare")
def prepare(request: Request, body: Prepare):
    return update(request, request.app.state.handoffs.prepare, body)


@router.post("/plugin/control/register")
def register(request: Request, body: Register):
    return update(request, request.app.state.handoffs.register, body)


@router.post("/plugin/control")
def control(request: Request, body: Poll):
    return update(request, request.app.state.handoffs.poll, body)


@router.post("/plugin/control/off")
def stop(request: Request, body: Stop):
    return update(request, request.app.state.handoffs.stop, body)


def operate(request, action, letter, body):
    with plugin.connected(request, write=True) as (db, user):
        plugin.require_ordinary(user)
        return action(db, user, letter, body)


@router.post("/plugin/{letter}/reserve")
def reserve(request: Request, letter: m.ID, body: Reserve):
    return operate(request, request.app.state.handoffs.reserve, letter, body)


@router.post("/plugin/{letter}/confirm")
def confirm(request: Request, letter: m.ID, body: Confirm):
    return operate(request, request.app.state.handoffs.confirm, letter, body)


@router.post("/plugin/{letter}/draft")
def draft(request: Request, letter: m.ID, body: Draft):
    return operate(request, request.app.state.handoffs.draft, letter, body)


@router.post("/plugin/{letter}/ready")
def ready(request: Request, letter: m.ID, body: Pickup):
    return operate(request, request.app.state.handoffs.ready, letter, body)
