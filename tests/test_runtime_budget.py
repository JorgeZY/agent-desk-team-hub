"""Persistent notification budgets, using a simulated wall clock and actual Node processes."""

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_native_plugin import HOOK, NODE

pytestmark = pytest.mark.skipif(not NODE, reason="Node.js required")
BASE = """\
import { strict as assert } from 'node:assert'
import { read, write, configPath } from './local.mjs'
import { enter, transact } from './runtime.mjs'
import { settings, watching, debit, remaining } from './watch.mjs'
const config = {connection:'f'.repeat(32)}
const ctx = {folder:process.env.TEAM_HUB_HOME, tag:process.argv[1].padStart(64,'0')}
const opt = () => read(ctx.folder+'/watch/'+ctx.tag+'.json')?.subscription
const spend = () => transact(ctx, () => debit(ctx, config, opt()))
Date.now = () => Number(process.argv[2])*1000
"""


def node(home, program, route=1, at=10_000):
    result = subprocess.run(
        [NODE, "--input-type=module", "-e", BASE + program, str(route), str(at)],
        cwd=HOOK.parents[1] / "lib",
        env={**os.environ, "TEAM_HUB_HOME": str(home)},
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr.decode()
    return result.stdout.strip()


def test_opt_in_clock_rollback_restart_and_rolling_hour(tmp_path):
    node(
        tmp_path,
        """
write(configPath, config)
enter(ctx, config)
assert.equal(watching(ctx, config), false)
assert.equal(spend(), false)
settings(ctx, config, 'on')
assert.equal(spend(), true)
""",
    )
    node(
        tmp_path,
        """
enter(ctx, config, {start:true})
const old = opt()
settings(ctx, config, 'off')
settings(ctx, config, 'on')
assert.equal(debit(ctx, config, old), false)
assert.equal(spend(), true)
assert.equal(spend(), true)
assert.equal(spend(), false)
assert.deepEqual(remaining(ctx, config), {route:0, pairing:7})
""",
        at=10_200,
    )
    for at in [500, 10_003, 13_599]:
        node(tmp_path, "assert.equal(spend(), false)", at=at)
    # Exactly the oldest charge falls out, not the two later ones.
    node(
        tmp_path,
        """
assert.deepEqual(remaining(ctx, config), {route:1, pairing:8})
assert.equal(spend(), true)
assert.equal(spend(), false)
""",
        at=13_600,
    )
    node(tmp_path, "assert.equal(remaining(ctx,config).route, 2)", at=13_800)
    (ledger,) = tmp_path.glob("watch/*.budget")
    assert len(json.loads(ledger.read_bytes())["events"]) == 3
    ledger.write_text("{}")
    node(tmp_path, "assert.throws(spend)", at=13_900)


def test_concurrent_projects_cannot_overspend_the_pairing_budget(tmp_path):
    node(tmp_path, "write(configPath, config)")
    for route in range(1, 6):
        node(tmp_path, "enter(ctx,config);settings(ctx,config,'on')", route)
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(
            pool.map(
                lambda tag: node(
                    tmp_path,
                    "console.log([spend(), spend(), spend(), spend()].filter(Boolean).length)",
                    tag,
                ),
                range(1, 6),
            )
        )
    counts = [int(v) for v in results]
    assert sum(counts) == 10 and max(counts) <= 3
    node(tmp_path, "assert.equal(spend(), false)", route=1)
    node(
        tmp_path,
        """
enter(ctx,config,{start:true})
assert.equal(remaining(ctx,config).pairing,0)
assert.equal(spend(),false)
""",
        route=5,
        at=13_599,
    )
    node(tmp_path, "assert.equal(remaining(ctx,config).pairing,10)", route=5, at=13_600)


def test_ledger_retries_only_contention_and_rechecks_stop(tmp_path):
    node(
        tmp_path,
        """
import fs from 'node:fs'
import { setStopped } from './runtime.mjs'
write(configPath, config)
enter(ctx, config)
settings(ctx, config, 'on')
const mkdir = fs.mkdirSync
let codes = process.platform === 'win32' ? ['EPERM','EACCES','EBUSY','EEXIST'] : ['EEXIST']
let stopped = false
fs.mkdirSync = (name, ...args) => {
  if (name.endsWith('.budget.lock') && codes.length) {
    if (stopped) setStopped(ctx, false, true)
    throw Object.assign(new Error('mock'), {code: codes.shift()})
  }
  return mkdir(name, ...args)
}
assert.equal(spend(), true)
assert.equal(codes.length, 0)
codes = ['EIO']
assert.throws(spend)
codes = ['EEXIST']
stopped = true
assert.equal(spend(), false)
assert.equal(remaining(ctx,config).pairing, 9)
""",
    )
