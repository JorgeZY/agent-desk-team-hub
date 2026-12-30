"""Synthetic content only. Check both sides of the network boundary."""

import json
import os
import shutil
import subprocess
import uuid

import conftest
import pytest
from conftest import action, question
from desk_screen import screen_bridge
from handoff_client import draft_proof, read_accepted
from test_agents import CARD, register, session, task
from test_desk_control import REPO, listener, requires_bridge, setup
from test_native_plugin import NODE, ROOT, Desk
from test_plugin import pair
from test_watch import decide, send

from client.__main__ import Connection
from hub import letters
from hub.privacy import SensitiveContent, check_public

FAKE = "sk-test-" + "Z" * 25
REJECT = [
    FAKE,
    "一段ghp_" + "Q" * 35,
    "AKIA" + "X" * 16,
    "plug_" + "p" * 43,
    "screen_" + "t" * 43,
    "配对码 ABCD2345",
    "X-Desk-Session: " + "a" * 64,
    "/hub:confirm dddddddddd",
    "/hub:discard 123456789a",
    "/desk:confirm dddddddddd",
    "/desk:discard 123456789a",
    "-----BEGIN OPENSSH PRIVATE KEY-----",
    "Authorization: Bearer synthetic-value",
    "Authorization: Basic ZmFrZTpmYWtl",
    "Cookie: id=private-value",
    "postgres://reader:example-pass@db.test/a",
    "密\u200b码：ＳＥＣＲＥＴ",
    '示例 {"api_key": "sensitive_example"}',
    r"C:\Users\Example\work",
    r"\\internal\example\work",
    "file:///opt/app/data",
    "/home/example/work",
    "~/.ssh/config",
    "<system-reminder>synthetic context</system-reminder>",
    "example@private.example",
    "138 0000 0000",
    "+8613800000000",
    "110000199001010001",
]
ALLOW = [
    "如何安全地更新 API Key？请提供脱敏示例。",
    "比较 Basic authentication 和 Bearer tokens 的使用场景。",
    "Authorization: Bearer [REDACTED]",
    "支持 HTTP 和 HTTPS 吗？http://dev.example/help",
    "请填写 password=[REDACTED]，密钥：****",
    "https://docs.example/tasks/task-0123456789abcdef",
    "密钥变量 API_KEY=" + "$" + "{EXAMPLE_KEY}",
    "2026-12-29 13:45:10，版本 123456，公开来源",
]


def test_public_text_rules():
    for sample in REJECT:
        with pytest.raises(SensitiveContent) as blocked:
            check_public({"question": sample})
        assert sample not in str(blocked.value)
    for sample in ALLOW:
        check_public({"question": sample})
    for left, right in (("topic", "question"), ("answer", "source")):
        with pytest.raises(SensitiveContent):
            check_public({left: FAKE[:6], right: FAKE[6:]})


@pytest.mark.skipif(not NODE, reason="Node required")
def test_mistyped_controls_and_pairing_filter_private_input_on_both_hooks(tmp_path):
    desk = Desk(tmp_path, "input")
    for name in ("control", "watch", "inbox", "confirm", "connect", "agent"):
        prompt = str(uuid.uuid4())
        arg = "wrong " + FAKE
        early = desk.hook(
            {
                "hook_event_name": "UserPromptSubmit",
                "prompt_id": prompt,
                "prompt": f"/hub:{name} {arg}",
            }
        )
        direct = desk.command(name, arg, prompt_id=prompt)
        for result in (early, direct):
            assert result["blocked"] and "已拦截" in result["error"]
            assert FAKE not in str(result)
    assert not (desk.home / "plugin" / "connection.json").exists()


@pytest.mark.skipif(not NODE, reason="Node required")
def test_plugin_rules_match_hub_before_any_network_or_preview(tmp_path):
    script = """
import fs from 'node:fs'
import assert from 'node:assert/strict'
const { propose, commit } = await import(process.argv[1])
const { reject, allow, ctx } = JSON.parse(fs.readFileSync(0, 'utf8'))
const { publicData } = await import(process.argv[2])
for (const sample of allow) publicData(ctx, {question: sample})
for (const [first, second] of [['topic', 'question'], ['answer', 'source']])
  assert.throws(() => publicData(ctx, {[first]:reject[0].slice(0,6), [second]:reject[0].slice(6)}), /已拦截/)
let calls = 0
const api = async () => { calls++; throw new Error('unexpected request') }
for (const sample of [...reject, ctx.proof, ctx.tag, ctx.session, ctx.project]) {
  for (const field of ['topic', 'question', 'answer', 'source']) {
    const op = ['topic', 'question'].includes(field) ? 'delegate' : 'reply'
    const data = {op, letter_id:'a'.repeat(32), agent_id:'a'.repeat(32),
      version:3, topic:'demo', question:'demo', answer:'demo', [field]:sample}
    const safeError = (e) => e.message.includes('已拦截') && !e.message.includes(sample)
    const tooLong = field === 'topic' && [...sample].length > 60
    await assert.rejects(propose(ctx, {}, api, data), tooLong ? /长度不符/ : safeError)
    await assert.rejects(commit(ctx, api, {op, id:data.letter_id, body:data}), safeError)
  }
}
assert.equal(calls, 0)
const key = 'c'.repeat(32)
const fake = async () => ({id:key, version:3, state:'accepted', recipient:'recipient',
    question:reject[0], source:'public', history:[{actor:'unnecessary'}],
    draft:{answer:'unnecessary'}, extra:'unnecessary'})
await assert.rejects(propose(ctx, {member:'sender'}, api, {op:'read', letter_id:key}), /请本人指定/)
assert.equal(calls, 0)
const item = await propose(ctx, {member:'sender'}, fake, {op:'read', letter_id:key}, {})
assert.ok(!JSON.stringify(item).includes('unnecessary'))
assert.ok(!JSON.stringify(item).includes(reject[0]))
assert.equal(item.letter.source, 'public')
"""
    ctx = {
        "folder": str(tmp_path),
        "project": str(tmp_path / "SYNTHETIC_PROJECT"),
        "session": str(uuid.uuid4()),
        "tag": "e" * 64,
        "proof": "c" * 64,
    }
    lib = ROOT / "plugins" / "hub" / "lib"
    subprocess.run(
        [
            NODE,
            "--input-type=module",
            "-e",
            script,
            (lib / "work.mjs").as_uri(),
            (lib / "privacy.mjs").as_uri(),
        ],
        input=json.dumps({"ctx": ctx, "reject": REJECT, "allow": ALLOW}).encode(),
        env={**os.environ, "TEAM_HUB_HOME": str(tmp_path)},
        check=True,
        timeout=12,
    )
    assert not list(tmp_path.iterdir())


def test_compatibility_client_checks_before_request(monkeypatch):
    def no_network(*args, **kwargs):
        pytest.fail("private content reached the transport")

    monkeypatch.setattr("client.__main__.httpx.request", no_network)
    connection = Connection("http://localhost", "desk_" + "x" * 43, "a" * 64)
    for field in ("question", "topic", "answer", "source"):
        for sample in (FAKE, connection.proof):
            with pytest.raises(SensitiveContent):
                connection.request("POST", "letters", json={field: sample})


@pytest.mark.skipif(not NODE, reason="Node required")
def test_legacy_web_draft_checks_before_upload(tmp_path, lab):
    browser = lab.client()
    for name in ("scan.mjs", "sensitive.json"):
        asset = browser.get(lab.url + "/assets/" + name).raise_for_status()
        assert asset.content == (ROOT / "plugins" / "hub" / "lib" / name).read_bytes()
        (tmp_path / name).write_bytes(asset.content)
    for name in ("ui.js", "mail.js"):
        shutil.copyfile(ROOT / "hub/web" / name, tmp_path / name)
    (tmp_path / "package.json").write_text('{"type":"module"}')
    (tmp_path / "art.js").write_text("export const face=null,room=null,town=null")
    (tmp_path / "sprites.js").write_text("export const portraits=[]")
    (tmp_path / "agents.js").write_text(
        "export const commandBox=()=>'',findAgent=()=>null,resumeLink=()=>''"
    )
    script = """
import assert from 'node:assert/strict'
import fs from 'node:fs'
globalThis.document = { querySelector: () => ({addEventListener(){}}), addEventListener(){} }
globalThis.setInterval = () => {}
globalThis.matchMedia = () => ({matches:false})
const { forms, S } = await import('./ui.js')
await import('./mail.js')
const rules = JSON.parse(fs.readFileSync('sensitive.json', 'utf8'))
let online = false
const uploaded = []
S.sync = async () => {}
globalThis.fetch = async (url, options) => {
  if (url === '/assets/sensitive.json') {
    assert.equal(options.body, undefined)
    return {ok:online, json:async () => rules}
  }
  uploaded.push(JSON.parse(options.body))
  return {ok:true, json:async () => ({})}
}
const form = {dataset:{letter:'one',version:'3',draft:'0'}}
await assert.rejects(forms.reply({answer:'public'},form), /草稿未上传/)
online = true
for (const field of ['answer','source','question','topic'])
  await assert.rejects(forms.reply({[field]:'token=example-secret'},form), /已拦截/)
assert.equal(uploaded.length,0)
await forms.reply({answer:'public'},form)
assert.deepEqual(uploaded,[{answer:'public',version:3,draft_version:0}])
"""
    subprocess.run([NODE, "--input-type=module", "-e", script], cwd=tmp_path, check=True, timeout=8)


def blocked(response):
    assert response.status_code == 422
    assert "已拦截" in response.json()["detail"] and FAKE not in response.text


def test_hub_rejects_unchecked_plugin_requests_atomically(lab, people):
    _, a, b = people
    sender = session(lab, pair(lab, a)["token"], "a" * 64)
    recipient = session(lab, pair(lab, b)["token"], "b" * 64)
    blocked(recipient.post("agents", json={**CARD, "mission": FAKE}))
    role = register(recipient)
    for field in ("topic", "question"):
        blocked(sender.post("plugin/send", json={**task(role), field: FAKE}))
    with lab.store.connect() as db:
        assert not db.execute("SELECT 1 FROM letters").fetchone()
    key = send(sender, role)
    decide(recipient, key, "accept", 2)
    read_accepted(recipient, key)
    reply = {"answer": "public", "source": "public", "version": 3, "draft_version": 0}
    reply.update(draft_proof(recipient, key))
    for field in ("answer", "source"):
        blocked(recipient.post(f"plugin/{key}/reply", json={**reply, field: FAKE}))
    with lab.store.connect() as db:
        assert not db.execute("SELECT 1 FROM replies").fetchone()
    assert sender.post(f"letters/{key}/read").json()["answer"] is None
    recipient.post(f"plugin/{key}/reply", json=reply).raise_for_status()


def test_draft_edits_and_upgrade_revalidation(lab, people):
    _, a, b = people
    blocked(a.post("letters", json=question(b, question=FAKE)))
    body = question(b)
    draft = a.post("letters", json=body).raise_for_status().json()
    key = draft["id"]
    path = "letters/" + key
    body.pop("client_id")
    blocked(a.put(path, json={**body, "version": 1, "topic": FAKE}))
    # Simulate an older database that hasn't been through the checker.
    with lab.store.connect(write=True) as db:
        db.execute("UPDATE letters SET question=? WHERE id=?", (FAKE, key))
    result = action(a, draft, "publish", 422)
    assert FAKE not in str(result)
    assert b.get(path).status_code == 404
    updated = a.put(path, json={**body, "version": 1}).raise_for_status().json()
    accepted = action(b, action(a, updated, "publish"), "accept")
    reply = {
        "answer": "public",
        "source": "public",
        "version": accepted["version"],
        "draft_version": 0,
    }
    blocked(b.put(path + "/reply", json={**reply, "source": FAKE}))
    b.put(path + "/reply", json=reply).raise_for_status()
    with lab.store.connect(write=True) as db:
        db.execute("UPDATE replies SET answer=? WHERE letter=?", (FAKE, key))
    result = action(b, accepted, "release", 422, draft_version=1)
    assert FAKE not in str(result)
    assert not a.get(path).json()["answer"]


@pytest.mark.skipif(not NODE, reason="Node required")
def test_local_notes_and_send_recheck(tmp_path, lab, people, monkeypatch):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    _, a, b = people
    desk = Desk(tmp_path, "private")
    desk.pair(lab, b)
    note = "Local only pricing 753"
    role = desk.confirm(desk.run("create", **CARD, instructions=note))["role"]
    sender = session(lab, pair(lab, a)["token"], "a" * 64)
    key = send(sender, role)
    assert desk.command("control", "start " + key)["local_instructions"] == note
    reply = {"letter_id": key, "version": 3, "answer": "public"}
    for value in (note, note.upper().replace(" ", "\n"), FAKE, desk.sid):
        result = desk.run("reply", **reply, source=value)
        assert "已拦截" in result["error"] and value not in str(result)
    assert not list(desk.home.glob("plugin/*/drafts/*/*.json"))
    preview = desk.run("reply", **reply, source="project summary")
    # New private notes must invalidate a preview created under older rules.
    record = next(desk.home.glob("plugin/*/roles/*.json"))
    data = json.loads(record.read_bytes())
    record.write_text(json.dumps({**data, "notes": "project summary"}), encoding="utf8")
    failure = desk.confirm(preview)
    assert "已拦截" in failure["error"] and "project summary" not in str(failure)
    assert sender.post(f"letters/{key}/read").json()["answer"] is None


@pytest.mark.skipif(not NODE, reason="Node required")
def test_personal_terms_never_leave_the_sender(tmp_path, lab, people):
    _, a, b = people
    desk = Desk(tmp_path, "personal")
    desk.pair(lab, a)
    recipient = session(lab, pair(lab, b)["token"], "b" * 64)
    role = register(recipient)
    fields = {
        "agent_id": role["agent_id"],
        "agent_version": role["version"],
        "topic": "进度",
        "question": "Project Orion 已发布吗？",
    }
    preview = desk.run("delegate", **fields)
    assert preview["local_preview"]
    terms = desk.home / "plugin" / "private-terms.txt"
    terms.write_text("# Local only\nPROJECT ORION\n保密客户\n", encoding="utf8")
    for result in [
        desk.confirm(preview),
        desk.run("delegate", **fields),
        desk.run("delegate", **{**fields, "topic": "保 密\u200b客户", "question": "公开资料"}),
    ]:
        assert "本机敏感词" in result["error"]
        assert "Orion" not in str(result) and "客户" not in str(result)
    assert not recipient.get("plugin/inbox").json()["items"]
    safe = desk.run("delegate", **{**fields, "question": "请提供公开资料。"})
    assert desk.confirm(safe)["letter"]["state"] == "open"


@requires_bridge
def test_touch_send_rechecks_terms_after_review(tmp_path, lab, people, monkeypatch):
    desk, sender, _, sent, profile = setup(tmp_path, lab, people)
    key = sent["id"]
    assert desk.command("control", "on")["device"]
    desk.confirm(desk.run("accept", letter_id=key, version=sent["version"]))
    version = desk.run("read", letter_id=key)["letter"]["version"]
    args = {"letter_id": key, "version": version, "answer": "public"}
    assert desk.run("reply", **args, source="Internal Codename")["local_preview"]
    attempts = []
    save = letters.save_answer

    def observe(db, user, row, body):
        attempts.append(body.source)
        return save(db, user, row, body)

    monkeypatch.setattr(letters, "save_answer", observe)
    with screen_bridge(REPO, desk, [profile]) as dev, listener(desk, profile):
        review = dev.review(sent)
        assert review["source"] == "Internal Codename"
        (desk.home / "plugin" / "private-terms.txt").write_text(
            "Internal Codename", encoding="utf8"
        )
        dev.tap(review["send"], "send", repeat=2)
        dev.wait(lambda: "review" not in dev.frame["team"]["feed"])
        assert sender.post("letters/" + key + "/read").json()["answer"] is None
        assert not attempts
        replacement = desk.run("reply", **args, source="Public release")
        assert replacement.get("local_preview"), replacement.get("error", "没有生成新预览")
        updated = dev.review(sent)
        assert updated["source"] == "Public release" and updated["send"] != review["send"]
        dev.tap(updated["send"], "send")
        dev.wait(lambda: dev.row(sent)["stage"] == "replied")
        assert attempts == ["Public release"]


@pytest.fixture
def terms_change(monkeypatch):
    """Count HTTP requests, including those the target might reject before storage."""
    state = {"requests": 0}
    create_app = conftest.create_app

    def factory(*args, **kwargs):
        app = create_app(*args, **kwargs)

        @app.middleware("http")
        async def monitor(request, next_handler):
            path = request.url.path
            if request.method == "POST" and path.endswith("/reply"):
                state["requests"] += 1
            response = await next_handler(request)
            if path.endswith("/envelope") and "update" in state:
                state.pop("update")()
                state["changed"] = True
            return response

        return app

    monkeypatch.setattr(conftest, "create_app", factory)
    return state


@pytest.mark.parametrize("source", ["local", "shared", "unreadable", "different"])
@pytest.mark.parametrize("touch", [False, pytest.param(True, marks=requires_bridge)])
def test_last_check_rejects_changed_rules_without_uncertain_receipt(
    tmp_path, terms_change, lab, people, monkeypatch, source, touch
):
    desk, sender, _, sent, profile = setup(tmp_path, lab, people)
    key = sent["id"]
    if touch:
        assert desk.command("control", "on")["device"]
    assert desk.confirm(desk.run("accept", letter_id=key, version=2))["state"] == "accepted"
    assert desk.run("read", letter_id=key)["letter"]["version"] == 3
    sample = "SampleTerm" + uuid.uuid4().hex[:9]
    if source == "local":
        policy = desk.home / "plugin/private-terms.txt"
    else:
        policy = tmp_path / "private-terms.txt"
        monkeypatch.setenv("TEAM_HUB_SHARED_TERMS_FILE", str(policy))
        profile["TEAM_HUB_SHARED_TERMS_FILE"] = str(policy)
    policy.write_text("SomeOtherRule", encoding="utf8")
    preview = desk.run("reply", letter_id=key, version=3, answer=sample)
    assert preview["local_preview"]

    def update():
        if source == "unreadable":
            policy.unlink()
        else:
            policy.write_text(
                "new unrelated rule" if source == "different" else sample, encoding="utf8"
            )

    if touch:
        with screen_bridge(REPO, desk, [profile]) as dev, listener(desk, profile):
            review = dev.review(sent)
            assert review["answer"] == sample
            terms_change["update"] = update
            dev.tap(review["send"], "send")
            dev.wait(lambda: not dev.frame["team"]["feed"].get("review"))
            dev.wait(lambda: terms_change.get("changed"))
    else:
        terms_change["update"] = update
        result = desk.confirm(preview)
        assert "error" in result and "待核实" not in result["error"]
    assert terms_change == {"requests": 0, "changed": True}
    assert sender.get("letters/" + key).json()["state"] == "accepted"
    assert not desk.command("control", "status").get("pending")
