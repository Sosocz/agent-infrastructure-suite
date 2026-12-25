"""Cross-language calls over real HTTP. No key in the process command line."""

import json
import subprocess
from uuid import uuid4

from ais_client import Client, mcp

from demos.loopback import local_server
from tests.api.test_t77_pulse_trial import protocol
from tests.test_preview_engine import model

NODE = """
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
const {sdk,url,manager,agent,user,ws,preview,trial} = JSON.parse(readFileSync(0,'utf8'));
const {Client}=await import(sdk);
const m=new Client(url,manager);
const a=new Client(url,agent);
const deadline = new Date(Date.now()+3600000).toISOString();
const {tree}=await m.createFlowTree({request_id:'cross',flow:'root',rights:['preview.read_state'],budget:3,deadline});
await m.flowOperation(tree,{op:'spawn',parent:'root',child:'child',holder:user,epoch:1,rights:['preview.read_state'],budget:2});
const {id}=await m.grantPreviewState({request_id:'read',tree,node:'child',beneficiary:user,epoch:1,preview_id:preview,alternative:'both',scenario:'partial',expires_at:deadline});
const result=await a.usePreviewGrant(id);
assert.equal(result.can_execute,false);
assert.equal(result.state,'partial');
await assert.rejects(a.usePreviewGrant(id),e=>e.status===409);
for(const [actor,item,want] of [[m,'first','second'],[a,'second','first']]) {
  await actor.sync({op:'reserve',workspace:ws,request_id:'lease',resources:[item]});
  await actor.publishResourceOffer(ws,{request_id:'bid',resource:item,epoch:1,wants:[want]});
}
const {cycles:[cycle]}=await a.discoverExchangeCycle(ws);
assert.equal((await m.acceptExchange(ws,cycle.id)).settled,false);
assert.equal((await a.acceptExchange(ws,cycle.id)).settled,true);
assert.equal((await m.trialMonitor(trial,'base','easy')).units,0);
process.stdout.write(JSON.stringify({cycle:cycle.id,tree}));
"""


NODE_REGISTRY = """
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
const {sdk,url,manager,agent,user,ws} = JSON.parse(readFileSync(0,'utf8'));
const {Client}=await import(sdk);
const m=new Client(url,manager);
const a=new Client(url,agent);
await a.sync({op:'reserve',workspace:ws,request_id:'registry-lease',resources:['registry/node']});
const offer={resource:'registry/node',epoch:1,capability:'inspect',version:'2.0',
             protocol:'mcp',unit_cost_micros:14,max_units:12};
assert.equal((await a.registerCapability(ws,offer)).provider,user);
assert.equal((await m.resolveCapability(ws,'inspect',{version:'2.0',protocol:'mcp',
                                                      min_units:8,max_unit_cost_micros:15})).providers.length,1);
assert.equal((await m.resolveCapability(ws,'inspect',{min_units:13})).providers.length,0);
assert.deepEqual((await m.findCapability('inspect',{protocol:'mcp'})).providers.map(p=>p.workspace),[ws]);
const {directory_revision}=await m.syncMembers(ws);
await m.sync({op:'set_agent_names',workspace:ws,request_id:'names',directory_revision,agent_names:{node:user}});
assert.deepEqual((await a.findAgent('node')).agents.map(x=>[x.workspace,x.member]),[[ws,user]]);
const {flows,can_execute}=await m.reservationFlow(ws,['registry/missing','registry/node']);
assert.equal(can_execute,false);
assert.deepEqual(flows.map(({holder,epoch})=>[holder,epoch]),[[user,1]]);
const saved=await m.allocateObservations({request_id:'allocate',unit:'sample_cost',budget:2,
  strata:{part:{weight:20,current:1,maximum:5,unit_cost:1}}});
assert.equal(saved.result.allocation.part.final,3);
assert.equal((await m.allocationResult(saved.id)).result.can_execute,false);
process.stdout.write(JSON.stringify({allocation:saved.id}));
"""


def compile_typescript(tmp_path):
    subprocess.run(
        [
            "node",
            "node_modules/typescript/bin/tsc",
            "-p",
            "sdk/typescript",
            "--outDir",
            str(tmp_path),
        ],
        check=True,
        timeout=90,
    )
    (tmp_path / "package.json").write_text('{"type":"module"}')
    return (tmp_path / "index.js").resolve().as_uri()


def test_typescript_to_python_live_roundtrip(db, tmp_path):
    from backend.core import issue, revoke

    compiled = compile_typescript(tmp_path)
    org = uuid4().hex
    mid, manager = issue(org, "manager", ["audit", "sync"])
    uid, agent = issue(org, "agent", ["sync"])
    try:
        with local_server() as url, Client(url, manager) as m:
            ws = m.sync("create_workspace", request_id="ws", members=[uid])["workspace"]
            preview = m.preview(model() | {"request_id": "case"})["id"]
            trial = m.pulse.freeze_trial(protocol())["id"]
            data = {
                "sdk": compiled,
                "url": url,
                "manager": manager,
                "agent": agent,
                "user": uid,
                "ws": ws,
                "preview": preview,
                "trial": trial,
            }
            run = subprocess.run(
                ["node", "--input-type=module", "-e", NODE],
                input=json.dumps(data),
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert run.returncode == 0, run.stderr
            result = json.loads(run.stdout)
            registry = subprocess.run(
                ["node", "--input-type=module", "-e", NODE_REGISTRY],
                input=json.dumps(data),
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert registry.returncode == 0, registry.stderr
            allocation = json.loads(registry.stdout)["allocation"]
            via_mcp = mcp.call_tool(m, "ais_audit_allocation_result", {"allocation_id": allocation})
            assert via_mcp["structuredContent"] == m.allocation_result(allocation)
            assert m.resolve_capability(ws, "inspect")["providers"][0]["provider"] == uid
            assert m.flow_tree(result["tree"])["effects"] == 1
            receipt = m.verify_exchange_completion(ws, result["cycle"])
            assert {r["owner"]: r["resource"] for r in receipt["held"]} == {
                mid: "second",
                uid: "first",
            }
    finally:
        revoke(uid)
        revoke(mid)
