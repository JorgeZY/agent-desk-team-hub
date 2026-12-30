"""Run the real ASGI app on isolated loopback ports. Never touch a user's desk or Claude settings."""

import json
import re
import secrets
import socket
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn

from hub.app import create_app

PASSWORD = "test-" + secrets.token_hex(12)


@pytest.fixture
def robot_pixels():
    example = Path(__file__).parents[1] / "docs/assets/robot.json"
    portrait = json.loads(example.read_text(encoding="utf8"))
    assert portrait["format"] == "agent-desk-16-v1"
    rows = portrait["pixels"]
    assert isinstance(rows, list) and len(rows) == 16
    assert all(re.fullmatch("[0-9a-f]{16}", row) for row in rows)
    return rows


class Lab:
    def __init__(self, url, store, stack):
        self.url, self.store, self.stack = url, store, stack

    def client(self, token=None):
        headers = {"X-Desk": "1", "X-Desk-Protocol": "2", "X-Desk-Mode": "0"}
        if token:
            headers["Authorization"] = "Bearer " + token
        return self.stack.enter_context(
            httpx.Client(
                base_url=self.url + "/api/v1/",
                headers=headers,
                trust_env=False,
                timeout=8,
                # Discard idle sockets before Uvicorn closes them at 5 s.
                # The busy-review test deliberately waits a full 5 s between GETs.
                limits=httpx.Limits(
                    max_connections=100, max_keepalive_connections=20, keepalive_expiry=2
                ),
            )
        )

    def join(self, code, name="owner", **kw):
        client = self.client()
        profile = dict(name=name, agent="赤豆", role="产品", skills=["批量导出"], avatar="fox")
        profile.update(kw)
        response = client.post(
            "join", json={"handle": name, "code": code, "password": PASSWORD, **profile}
        )
        assert response.status_code == 201, response.text
        client.me = response.json()
        return client

    def token(self, client):
        response = client.post("tokens", json={"label": "test device"})
        assert response.status_code == 201
        return response.json()["token"]


@contextmanager
def running_hub(app):
    with socket.socket() as sock, ExitStack() as stack:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        config = uvicorn.Config(app, log_level="error", access_log=False, ws_max_size=1024)
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(400):
                if server.started:
                    break
                time.sleep(0.025)
            assert server.started
            yield Lab(url, app.state.store, stack)
        finally:
            stack.close()
            server.should_exit = True
            thread.join(timeout=6)
            assert not thread.is_alive()


@pytest.fixture
def lab(tmp_path):
    with running_hub(create_app(tmp_path, origin="")) as service:
        yield service


@pytest.fixture
def people(lab):
    owner = lab.join(lab.store.bootstrap.read_text())
    invites = owner.post("invites", json={"count": 2}).json()
    a = lab.join(invites[0]["code"], "sandy", role="销售")
    b = lab.join(invites[1]["code"], "lin", avatar="raccoon")
    return owner, a, b


def question(recipient, **kw):
    return {
        "recipient": recipient.me["id"],
        "topic": "演示范围",
        "question": "批量导出可以演示吗？",
        "client_id": secrets.token_hex(12),
        **kw,
    }


def action(actor, letter, step, expected=200, **params):
    response = actor.post(
        "letters/" + letter["id"] + "/actions",
        json={
            "version": letter["version"],
            "action": step,
            **params,
        },
    )
    assert response.status_code == expected, response.text
    return response.json()
