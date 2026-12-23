"""The TypeScript methods that no recorded request can prove: bytes, paging defaults, one effect."""

import json
import shutil
import subprocess
from hashlib import sha256

import pytest

from tests.api.test_t94_clients import ROOT, org, policy

__all__ = ["org"]
SCRIPT = """
import {Client} from DIST;
import assert from "node:assert/strict";
const p = JSON.parse(process.argv[1]), c = new Client(p.url, p.key), rows = Buffer.from("rows");
const print = await c.datasets.fingerprintStream(rows, 0);
assert.equal(print.sha256, p.sha256);
const set = await c.datasets.register(rows, {source:"s", license:"MIT", personal_data:false});
assert.deepEqual(await c.datasets.verifyBlock(set.id, rows, 0, print.path), {matches:true});
assert.deepEqual(await c.datasets.verifyBlock(set.id, Buffer.from("rowz"), 0, print.path), {matches:false});
assert.equal((await c.datasets.list(1, 0)).items[0].id, set.id);
for (const product of [c.transfers, c.experiments, c.knowledge]) {
  const page = await product.list(2, 0);
  assert.equal(page.limit, 2);
  assert.equal(page.has_more, false);
}
const feed = await c.signal.registerFeed({request_id:"h", publisher:p.observer});
const web = await c.web.create("h", [feed.id]);
await c.web.publish(web.id, {request_id:"r", claim:"q", statement_sha256:p.sha256,
  supports:[[{kind:"fact", feed:feed.id, fact:"f", match:"any"}]]});
assert.match(JSON.stringify(await c.web.history(web.id, "q")), new RegExp(p.sha256));
const ladder = await c.autonomy.create(p.policy);
const permit = await c.autonomy.requestPermit(ladder.id,
  {request_id:"1", action_sha256:p.sha256, loss:1, reversible:true});
await new Client(p.url, p.approver).autonomy.approve(ladder.id, permit.id);
let effects = 0;
const run = bytes => c.autonomy.execute(ladder.id, permit.id, bytes, x => { effects++; return x.length; });
await assert.rejects(run(new TextEncoder().encode("other")));
assert.equal(await run(new TextEncoder().encode("rows")), 4);
await assert.rejects(run(new TextEncoder().encode("rows")));
assert.equal(effects, 1);
"""


def test_typescript_bytes_paging_and_single_effect(org):
    dist = ROOT / "sdk/typescript/dist/index.js"
    if not (node := shutil.which("node")) or not dist.exists():
        pytest.skip("node or the built TypeScript SDK is missing")
    from backend.core import engine, issue

    with engine.connect() as conn:
        tenant = conn.exec_driver_sql(
            "SELECT org FROM api_keys WHERE id=%s", (org["manager"].key_id,)
        ).scalar_one()
    products = ("audit", "knowledge", "datasets", "transfers", "experiments")
    payload = {
        "url": org["manager"].url,
        "key": issue(tenant, "manager", products)[1],
        "approver": org["approver"].key,
        "observer": org["observer"].key_id,
        "policy": policy(org, "remaining"),
        "sha256": sha256(b"rows").hexdigest(),
    }
    script = SCRIPT.replace("DIST", json.dumps(dist.as_uri()))
    out = subprocess.run(
        [node, "--input-type=module", "-e", script, json.dumps(payload)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert out.returncode == 0, out.stderr
