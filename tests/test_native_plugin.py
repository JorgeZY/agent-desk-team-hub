"""Run the distributable JS hook as two users, with no MCP or model process."""

import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from test_agents import CARD

from client import routing

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "plugins" / "hub" / "bin" / "entry.mjs"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node.js 20+ required for native plugin tests")


class Desk:
    def __init__(self, tmp, name):
        self.home = tmp / (name + " home")
        self.root = tmp / (name + " project")
        self.root.mkdir()
        self.sid = str(uuid.uuid4())
        self.submitted = None

    def hook(self, values, **override):
        event = {"cwd": str(self.root), "session_id": self.sid, **values, **override}
        if event["hook_event_name"] == "UserPromptSubmit":
            self.submitted = event.get("prompt_id")
        result = subprocess.run(
            [NODE, str(HOOK)],
            env={
                **os.environ,
                "CLAUDE_PROJECT_DIR": str(self.root),
                "TEAM_HUB_HOME": str(self.home),
            },
            input=json.dumps(event).encode(),
            cwd=self.root,
            capture_output=True,
            timeout=10,
            check=True,
        )
        assert not result.stderr
        if not result.stdout:
            return None
        raw = result.stdout.decode("utf8")
        assert not re.search(r"(?:plug|screen)_[\w-]{43}", raw)
        assert all(k not in raw for k in ("/routing/", self.sid, str(self.root)))
        reply = json.loads(raw)
        self.system_message = reply.get("systemMessage", "")
        if reply.get("decision") == "block":
            return {"blocked": True, "error": reply["reason"]}
        data = reply["hookSpecificOutput"]
        assert data["hookEventName"] == event["hook_event_name"]
        text = data["additionalContext"]
        if text.startswith("HUB_RESULT "):
            model = json.loads(text.split(" ", 1)[1])
            self.model_result = model
            return from_terminal(model, self.system_message)
        return text

    def command(self, name, args="", **override):
        prompt = override.setdefault("prompt_id", str(uuid.uuid4()))
        if self.submitted and prompt != self.submitted:
            self.hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "prompt_id": prompt,
                    "prompt": f"/hub:{name} {args}",
                }
            )
        return self.hook(
            {
                "hook_event_name": "UserPromptExpansion",
                "expansion_type": "slash_command",
                "command_name": "hub:" + name,
                "command_source": "plugin",
                "command_args": args,
            },
            **override,
        )

    def notify(self, feedback):
        """Simulate Claude delivering the actual asynchronous hook feedback."""
        prompt = str(uuid.uuid4())
        self.hook(
            {
                "hook_event_name": "UserPromptSubmit",
                "prompt_id": prompt,
                "prompt": "<task-notification>Stop hook feedback</task-notification>\n" + feedback,
            }
        )
        return prompt

    def model(self, prompt, op, /, **fields):
        """Only what the model can request, without simulating a user command."""
        return self.hook(
            {
                "hook_event_name": "PostToolUse",
                "prompt_id": prompt,
                "tool_name": "Skill",
                "tool_input": {"skill": "hub:run", "args": json.dumps({"op": op, **fields})},
                "tool_use_id": "toolu_" + uuid.uuid4().hex,
                "tool_response": {"success": True, "commandName": "hub:run"},
            }
        )

    def run(self, op, **fields):
        """Simulate a person selecting an action. Use hook/after for untrusted calls."""
        prompt = str(uuid.uuid4())
        key = fields.get("letter_id", "")
        agent = fields.get("agent_id", "")
        direct = {
            "mine": ("agent", ""),
            "inbox": ("inbox", ""),
            "read": ("inbox", key),
            "status": ("inbox", f"进度 {key}"),
        }
        if op in direct:
            return self.command(*direct[op], prompt_id=prompt)
        commands = {
            "create": ("agent", "创建"),
            "update": ("agent", f"修改 {agent}"),
            "avatar": ("avatar", "生成头像"),
            "delegate": ("delegate", agent),
            "reply": ("reply", key),
            "accept": ("inbox", f"接单 {key}"),
            "decline": ("inbox", f"婉拒 {key}"),
            "done": ("inbox", f"完成 {key}"),
            "cancel": ("inbox", f"撤回 {key}"),
        }
        if op in commands:
            grant = self.command(*commands[op], prompt_id=prompt)
            if not grant.get("ready"):
                return grant
        return self.model(prompt, op, **fields)

    def pair(self, lab, human, display=False):
        start = self.command("connect", lab.url)
        assert "claim" not in start
        response = human.post(
            "pair/approve", json={"code": start["pairing_code"], "with_desk": display}
        )
        assert response.is_success, response.text
        done = self.command("connect")
        assert done["paired"] and done["desk_enabled"] == display
        assert (self.home / "desk-link.json").is_file() == display
        return json.loads((self.home / "plugin/connection.json").read_bytes())

    def confirm(self, preview):
        assert preview.get("local_preview"), preview
        return self.command("confirm", preview["confirm"].split()[1])


def from_terminal(model, message):
    """Simulate the human reading the local UI. Never give its codes to the test model."""
    result = dict(model)
    assert not {"pairing_code", "confirm", "discard"} & model.keys()
    if model.get("pairing"):
        match = re.search(r"本人在 (\S+) 输入配对码 ([A-Z2-9]{8})", message)
        assert match and match[2] not in str(model)
        result.update(site=match[1], pairing_code=match[2])
    if model.get("local_preview"):
        match = re.search(r"(/hub:confirm ([a-f0-9]{10})) 或 (/hub:discard \2)", message)
        assert match and match[2] not in str(model)
        result.update(confirm=match[1], discard=match[3])
        if model["description"]["op"] != "avatar":
            assert set(model["description"]) <= {"op", "letter_id"}
            result["description"] = json.JSONDecoder().raw_decode(message.split("\n", 1)[1])[0]
    return result


def test_connect_guide_uses_browser_origin(tmp_path):
    # Render the real settings dialog without a browser, canvas or live connection.
    (tmp_path / "package.json").write_text('{"type":"module"}')
    for name in ("access.js", "ui.js"):
        shutil.copyfile(ROOT / "hub" / "web" / name, tmp_path / name)
    (tmp_path / "art.js").write_text("export const face=null,room=null,town=null")
    (tmp_path / "sprites.js").write_text("export const portraits=[]")
    script = r"""
import assert from 'node:assert/strict'
const modal = { open: true, addEventListener() {}, querySelector: () => null }
globalThis.document = {
  querySelector: selector => selector === '#modal' ? modal : selector === '#modal [name=screen]' ? {} : null,
  querySelectorAll: () => [], addEventListener() {},
}
globalThis.matchMedia = () => ({ matches: true })
globalThis.setInterval = () => {}
let tokens = []
globalThis.fetch = async (url) => ({
  ok: true, json: async () => url.endsWith('/transition') ? { isolated: false } : tokens,
})
const { actions, forms, S } = await import('./ui.js')
S.me = { id: 'bob', isolated: false }
await import('./access.js')
const { origin: pluginOrigin } = await import(process.argv[1])
for (const [origin, canDownload] of [
  ['http://192.168.50.12:49152', false], ['http://[fd00::7]:8080', false],
  ['http://team.example.test', false], ['https://team.example.test:8443', true],
  ['https://team.example.test', true], ['http://localhost:49000', true],
  ['http://127.0.0.1:9090', true], ['http://[::1]:49000', true],
]) {
  globalThis.location = new URL(origin + '/team?x=test#join=private')
  await actions.connect()
  assert.ok(modal.innerHTML.includes('Agent Team Hub'))
  assert.ok(modal.innerHTML.includes('/plugin install hub@agent-team-hub'))
  assert.ok(!modal.innerHTML.includes('迁移指南'))
  assert.ok(modal.innerHTML.includes('/hub:control on'))
  assert.ok(modal.innerHTML.includes('<code id="connectCmd">/hub:connect ' + origin + '</code>'), origin)
  assert.equal(pluginOrigin(origin), origin)
  assert.equal(modal.innerHTML.includes('HTTP 明文'), origin.startsWith('http://'), origin)
  assert.equal(modal.innerHTML.includes('href="/api/v1/plugin/marketplace.zip"'), canDownload, origin)
}
tokens = [{ scope: 'plugin', label: 'Local', id: '123456', expires: 1900000000 }]
await actions.connect()
assert.ok(modal.innerHTML.includes('docs/CLAUDE_CODE.md#更新插件'))
assert.ok(modal.innerHTML.includes('保留原配对'))
assert.ok(modal.innerHTML.includes('/plugin install hub@agent-team-hub'))
for (const bad of [
  'ftp://hub.test', 'http:hub.test', 'http://name:pass@hub.test', 'http://hub.test:0',
  'https://hub.test/other', 'http://hub.test/a/..', 'http://hub.test?x=1', 'https://hub.test#join=secret',
  'http://hub.test\\path', 'http://hub.test\nx',
]) {
  assert.throws(() => pluginOrigin(bad), { name: 'Error' })
}
await forms.pair({ code: 'ABCD-EFGH' })
assert.ok(modal.innerHTML.includes('<code id="claim">/hub:connect</code>'))
S.me = { id: 'bob', isolated: true }
const recent = []
const connection = 'a'.repeat(32)
globalThis.fetch = async (url, init) => {
  recent.push([url, init.body && JSON.parse(init.body)])
  const data = {
    '/api/v1/tokens': [],
    '/api/v1/isolation/transition': { isolated: true, roles: [], screens: 0, open: 1 },
    '/api/v1/isolation/inspect': {
      connection, purpose: 'review', label: 'Local', created: 1800000000, until: 1800000300,
    },
  }
  return { ok: true, json: async () => data[url] ?? {} }
}
await actions.connect()
assert.ok(modal.innerHTML.includes('node ./bin/review.mjs'))
assert.ok(modal.innerHTML.includes('data-form="inspectReview"'))
assert.ok(modal.innerHTML.includes('无需重装或重新配对'))
assert.ok(modal.innerHTML.includes('/plugin install hub@agent-team-hub'))
assert.doesNotMatch(modal.innerHTML, /hub:connect|hub:control on|name="screen"|下载隔离版插件/)
await forms.pair({ code: 'ABCD-EFGH' })
assert.ok(!modal.innerHTML.includes('/hub:connect'))
assert.deepEqual(recent.at(-1), ['/api/v1/pair/approve', {
  code: 'ABCDEFGH', with_desk: false, with_topics: false,
}])
await forms.inspectReview({ code: 'QRST-UVWX' })
assert.ok(modal.innerHTML.includes('data-form="approveReview"'))
assert.ok(modal.innerHTML.includes('#aaaaaaaa'))
assert.deepEqual(recent.at(-1), ['/api/v1/isolation/inspect', { code: 'QRSTUVWX' }])
await forms.approveReview({ connection, code: 'QRSTUVWX' })
assert.deepEqual(recent.at(-1), ['/api/v1/isolation/approve', {
  connection, code: 'QRSTUVWX', purpose: 'review',
}])
assert.ok(modal.innerHTML.includes('审核已授权'))
actions.guide()
assert.doesNotMatch(modal.innerHTML, /hub:connect|hub:control on/)
"""
    subprocess.run(
        [NODE, "--input-type=module", "-e", script, (ROOT / "plugins/hub/lib/link.mjs").as_uri()],
        cwd=tmp_path,
        check=True,
        timeout=10,
    )


def test_hub_commands_require_the_exact_plugin_and_skill_namespace(tmp_path):
    plugin = Desk(tmp_path, "namespace")
    assert "/hub:connect" in plugin.command("agent")["error"]
    for prefix in ("desk:", "hubs:", "other:hub:"):
        assert plugin.command("connect", command_name=prefix + "connect") is None
    assert plugin.command("connect", command_source="user") is None
    for source, target in (("desk:run", "hub:run"), ("hub:run", "desk:run")):
        assert (
            plugin.hook(
                {
                    "hook_event_name": "PostToolUse",
                    "tool_name": "Skill",
                    "tool_input": {"skill": source, "args": '{"op":"mine"}'},
                    "tool_response": {"success": True, "commandName": target},
                    "tool_use_id": "mismatched",
                }
            )
            is None
        )
    assert not (plugin.home / "plugin/connection.json").exists()


def test_http_pairing_warns_before_authorization_and_on_resume(tmp_path, lab, people):
    desk = Desk(tmp_path, "http")
    start = desk.command("connect", lab.url + "/")
    warning = start["warning"]
    assert "HTTP 明文" in warning and "令牌" in warning and "HTTPS" in warning
    assert desk.system_message.startswith(warning)
    assert start["pairing_code"] in desk.system_message and "claim" not in start
    pending = desk.command("connect")
    assert pending["pending"] and pending["warning"] == warning
    assert not (desk.home / "plugin/connection.json").exists()
    people[1].post("pair/approve", json={"code": start["pairing_code"]}).raise_for_status()
    for _ in range(2):  # claim, then check the saved connection
        done = desk.command("connect")
        assert done["paired"] and done["site"] == lab.url
        assert done["warning"] == warning == desk.system_message
    assert "warning" not in desk.command("agent")
    assert desk.command("disconnect")["revoked"]


def test_plugin_local_first(tmp_path, lab, people, monkeypatch):
    admin, a, b = people
    sales = Desk(tmp_path, "sales")
    product = Desk(tmp_path, "product")
    first = sales.command("connect")
    assert (
        first["paired"] is False
        and "连接插件" in first["next"]
        and "127.0.0.1" not in first["next"]
    )
    assert "error" in sales.command("connect", "ftp://hub.test")
    assert "error" in sales.command("connect", lab.url + "/login")
    sales.pair(lab, a)
    cfg = product.pair(lab, b, True)
    notes = "LOCAL-ONLY-CHECKLIST"
    other = str(uuid.uuid4())
    private = product.run("create", **CARD, instructions=notes)
    code = private["confirm"].split()[1]
    assert "error" in product.command("confirm", code, session_id=other)
    assert product.command("confirm", code, agent_id="subagent") is None
    assert product.command("confirm", code, command_source="projectSettings") is None
    assert "error" in product.run("confirm", code=code)
    assert b.get("agents").json()["agents"] == []
    role = product.confirm(private)["role"]
    assert role["here"] and "error" in product.confirm(private)
    assert notes not in b.get("agents").text
    assert (product.home / "routing/agents" / (role["agent_id"] + ".json")).is_file()
    monkeypatch.setenv("TEAM_HUB_HOME", str(product.home))
    v1 = routing.local_session(product.sid, str(product.root))
    python = lab.client(cfg["token"])
    python.headers["X-Desk-Session"] = routing.proof(v1["tag"], lab.url)
    assert python.get("agents").json()["agents"][0]["here"]
    assert not product.command("agent", session_id=other)["roles"][0]["here"]
    other_dir = tmp_path / "unrelated"
    other_dir.mkdir()
    orig = product.root
    product.root = other_dir
    assert not product.command("agent")["roles"][0]["here"]
    product.root = orig
    second = product.confirm(product.run("create", **{**CARD, "name": "演示小熊"}))
    assert second["role"]["here"] and len(product.run("mine")["roles"]) == 2
    result = sales.command("find", "小獭")
    target = result["agents"][0]
    assert sales.command("find", role["agent_id"])["agents"] == [target]
    assert target in sales.command("find", "谁能看订单分页")["agents"]
    params = dict(
        agent_id=target["agent_id"],
        agent_version=target["version"],
        topic="确认公开范围",
        question="CONFIRMED-QUESTION",
    )
    unsafe = sales.run("delegate", **{**params, "question": sales.sid})
    assert "error" in unsafe
    preview = sales.run("delegate", **params)
    assert "我的个人形象" in str(preview)
    assert a.get("letters").json()["total"] == 0 and b.get("letters").json()["total"] == 0
    sent = sales.confirm(preview)["letter"]
    assert sent["state"] == "open"
    key = sent["id"]
    assert admin.get("letters/" + key).status_code == 404
    assert product.command("inbox", session_id=other)["items"] == []
    pending = product.command("inbox")
    assert pending["items"][0]["id"] == key
    assert "CONFIRMED-QUESTION" not in str(pending)
    envelope = product.command("inbox", "信封 " + key)
    assert envelope["id"] == key and "accept" in envelope["allowed"]
    assert "topic" not in envelope and "question" not in envelope
    assert sales.command("inbox", "进度 " + key)["state"] == "open"
    assert "error" in product.command("inbox", key)
    accept = product.run("accept", letter_id=key, version=sent["version"])
    assert product.confirm(accept)["state"] == "accepted"
    # Exercise the separately opted-in compatibility path on this disposable role.
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    task = product.run("read", letter_id=key)
    assert task["model_context"]
    assert task["local_instructions"] == notes and task["letter"]["question"] == params["question"]
    assert sales.run("status", letter_id=key)["picked_at"]
    answer = product.run(
        "reply",
        letter_id=key,
        version=task["letter"]["version"],
        answer="REVIEWED-RESULT",
        source="公开清单",
    )
    assert sales.run("read", letter_id=key)["letter"]["answer"] is None
    assert product.confirm(answer)["state"] == "replied"
    assert sales.command("inbox", session_id=other)["items"] == []
    assert sales.command("inbox", key)["letter"]["answer"] == "REVIEWED-RESULT"
    assert sales.confirm(sales.run("done", letter_id=key, version=4))["state"] == "done"
    assert sales.command("inbox")["items"] == []
    change = product.run("update", agent_id=role["agent_id"], version=1, paused=True)
    assert product.command("discard", change["discard"].split()[1])["discarded"]
    assert "error" in product.confirm(change)
    assert product.command("disconnect")["revoked"]
    assert not (product.home / "desk-link.json").exists()
    assert "error" in product.command("inbox")


def test_named_courier_is_optional_and_bound_to_the_current_project(tmp_path, lab, people):
    _, a, b = people
    source, dest = Desk(tmp_path, "sales"), Desk(tmp_path, "research")
    source.pair(lab, a)
    dest.pair(lab, b)
    target = dest.confirm(dest.run("create", **CARD))["role"]
    actor = source.confirm(
        source.run("create", **{**CARD, "name": "信使松果", "avatar": "35" * 128})
    )["role"]
    body = dict(
        agent_id=target["agent_id"],
        agent_version=target["version"],
        topic="确认范围",
        question="会话私有问题",
        from_agent_id=actor["agent_id"],
        from_agent_version=actor["version"],
    )
    assert "error" in source.run("delegate", **{**body, "from_agent_id": target["agent_id"]})
    assert "error" in source.run("delegate", **{**body, "from_agent_version": 9})
    original = source.sid
    source.sid = str(uuid.uuid4())
    assert "error" in source.run("delegate", **body)
    source.sid = original
    proposal = source.run("delegate", **body)
    assert "我的 Agent · 信使松果" in str(proposal) and actor["avatar"] not in str(proposal)
    assert not b.get("letters").json()["total"]
    sent = source.confirm(proposal)["letter"]
    assert "sender_avatar" not in sent
    visible = b.get("letters/" + sent["id"]).raise_for_status().json()
    assert visible["from_agent"] == actor["name"] and visible["sender_avatar"] == actor["avatar"]
    assert visible["target_avatar"] == CARD["avatar"] and "question" not in visible
    assert "sender_avatar" not in str(dest.command("inbox"))
    assert dest.command("inbox")["items"][0]["id"] == sent["id"]


def test_expired_preview_and_untrusted_event(tmp_path, lab, people):
    _, a, _ = people
    desk = Desk(tmp_path, "one")
    desk.pair(lab, a)
    p = desk.run("create", **CARD)
    file = next((desk.home / "plugin").glob("*/drafts/*/*.json"))
    file.write_text(json.dumps({**json.loads(file.read_bytes()), "expires": 0}))
    assert "error" in desk.confirm(p)
    event = {"hook_event_name": "UserPromptSubmit", "prompt": p["confirm"]}
    assert desk.hook(event)["blocked"]
    assert desk.hook(event, prompt_id=str(uuid.uuid4())) is None
    assert not a.get("agents").json()["agents"]
    assert (
        desk.hook(
            {
                "hook_event_name": "PostToolUse",
                "tool_name": "Skill",
                "tool_input": {"skill": "hub:confirm", "args": p["confirm"]},
                "tool_use_id": "fake",
                "tool_response": {"success": True, "commandName": "hub:confirm"},
            }
        )
        is None
    )
    assert "error" in desk.command("agent", session_id="not-a-session")
    assert desk.hook({"hook_event_name": "UserPromptSubmit", "prompt": "private"}) is None


def test_detailed_avatars_stay_local_until_approved(tmp_path, lab, people):
    _, member, peer = people
    plugin = Desk(tmp_path, "detailed")
    plugin.pair(lab, member)
    design = {"hair": "waves", "color": "violet", "glasses": "round", "item": "star"}
    for invalid in ({"hair": "unknown"}, {}, {**design, "prompt": "secret"}):
        assert "error" in plugin.run("avatar", design=invalid)
    assert "error" in plugin.run("avatar", pixels=["0z" * 32] * 64)
    pre = plugin.run("avatar", design=design, prompt="never publish these notes")
    assert "never publish" not in str(pre)
    assert pre["description"]["size"] == 64
    assert len(pre["description"]["preview"].splitlines()) == 16
    assert member.get("me").json()["avatar"] == member.me["avatar"]
    assert plugin.confirm(pre)["committed"] == "avatar"
    key = member.get("me").json()["avatar"]
    assert key == "look1-270000130"
    assert "error" in plugin.confirm(pre)
    role = plugin.confirm(plugin.run("create", **{**CARD, "avatar": {"design": design}}))["role"]
    assert role["avatar"] == key
    data = {"pixels": ["0G" * 32] * 64, "palette": ["abc345"] * 42}
    preview = plugin.run("avatar", **data)
    assert preview["description"]["pixels"] == data["pixels"]
    assert member.get("me").json()["avatar"] == key
    assert plugin.confirm(preview)["committed"] == "avatar"
    saved = member.get("me").json()["avatar"]
    assert saved == "".join(data["pixels"]) + "~" + "".join(data["palette"])
    assert peer.get("me").json()["avatar"] == peer.me["avatar"]
    assert member.get("agents").json()["agents"][0]["avatar"] == key


def test_local_avatar_and_independent_companions(tmp_path, lab, people):
    _, a, b = people
    plugin = Desk(tmp_path, "artist")
    plugin.pair(lab, a)
    assert plugin.command("avatar", "戴围巾的猫")["ready"]
    rows = ["0" * 16] * 16
    for invalid in [rows, rows[:-1], ["z" * 16] * 16, "11", ["1" * 17] * 16]:
        assert "error" in plugin.run("avatar", pixels=invalid)
    rows[5] = "0001aaaaaaa11000"
    preview = plugin.run("avatar", pixels=rows)
    assert preview["description"]["pixels"] == rows
    assert a.get("me").json()["avatar"] == a.me["avatar"]
    stale = plugin.run("avatar", pixels=rows)
    assert plugin.confirm(preview)["committed"] == "avatar"
    assert "error" in plugin.confirm(stale)
    assert a.get("me").json()["avatar"] == "".join(rows)
    assert b.get("me").json()["avatar"] == b.me["avatar"]
    fields = {k: v for k, v in CARD.items() if k != "avatar"}
    one = plugin.confirm(plugin.run("create", **fields))["role"]
    repeat = plugin.confirm(plugin.run("create", **fields))["role"]
    assert one == repeat and re.fullmatch("[0-9a-f]{256}", one["avatar"])
    two = plugin.confirm(plugin.run("create", **{**fields, "name": "调研员"}))["role"]
    changed = plugin.confirm(
        plugin.run("update", agent_id=one["agent_id"], version=one["version"], mission="答疑")
    )
    assert changed["role"]["avatar"] == one["avatar"]
    assert len({"".join(rows), one["avatar"], two["avatar"]}) == 3
    assert "online" not in one
