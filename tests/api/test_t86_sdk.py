"""Verify the frozen forecast receipt through TypeScript, REST, MCP and Python."""

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import httpx
from ais_client import Client

from demos.loopback import local_server
from scripts.t75_pilot import MCP_CLIENT
from tests.api.test_t82_typescript import compile_typescript

TS = """
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
const {sdk,base,key,spec} = JSON.parse(readFileSync(0,'utf8'));
const {Client}=await import(sdk);
const client=new Client(base,key);
const saved=await client.forecastFailures(spec);
assert.equal(saved.result.scored,2);
assert.equal(saved.result.missing,1);
assert.deepEqual(saved.result.forecasts.map(x=>x.scored),[true,false,true,false]);
assert.equal(saved.result.can_execute,false);
assert.deepEqual(await client.predictionResult(saved.id),saved);
const adaptive=await client.planAdaptiveTest({request_id:'select',unit:'sample_cost',
  prior:[{ability_milli:-1000,weight:1},{ability_milli:1000,weight:1}],
  items:{check:{kind:'table',success_ppm:[200000,800000],cost:1}},budget:1,horizon:1});
assert.equal(adaptive.result.policy.item,'check');
assert.equal((await client.adaptiveTestResult(adaptive.id)).result.worst_cost,1);
const {workspace}=await client.sync({op:'create_workspace',request_id:'adaptive-ws',members:[]});
const observation=await client.requestObservation({workspace,request_id:'task',
  plan_id:adaptive.id,measurement:'check',unit:'boolean',max_age_seconds:30,
  deadline:new Date(Date.now()+3600000).toISOString()});
assert.equal(observation.can_execute,false);
const collective=await client.collectiveAdvice({request_id:'aggr',classes:['y','n'],
  answers:{q:{a:'y',b:'n'},r:{a:'n',b:'n'}}});
assert.equal(collective.result.counts_as_verified,false);
assert.deepEqual(await client.collectiveAdviceResult(collective.id),collective);
const compact=await client.compactComputation({request_id:'narrow',values:{x:1,y:2},
  nodes:{a:{operation:'sum',parents:['x','y']},b:{operation:'sum',parents:['x','y']}},
  outputs:['a','b']});
assert.equal(compact.result.output_aliases.a,compact.result.output_aliases.b);
assert.deepEqual(await client.compactComputationResult(compact.id),compact);
process.stdout.write(JSON.stringify({forecast:saved,adaptive,observation,collective,compact}));
"""

MCP = (
    MCP_CLIENT
    + """
manager = MCP(c["key"])
try:
    saved = manager.tool("ais_audit_prediction_result", {"prediction_id": c["id"]})
    adaptive = manager.tool("ais_audit_adaptive_test_result", {"plan_id": c["adaptive"]})
    collective = manager.tool("ais_audit_collective_advice_result", {"advice_id": c["collective"]})
    compact = manager.tool("ais_audit_compact_computation_result", {"computation_id": c["compact"]})
finally:
    manager.close()
print(json.dumps({"forecast": saved, "adaptive": adaptive, "collective": collective,
                  "compact": compact}))
"""
)


FORECAST_SPEC = {
    "request_id": "forecast-cross",
    "features": ["provider"],
    "history": [
        {"unit": "a", "signals": {"provider": "x"}, "failed": False},
        {"unit": "b", "signals": {"provider": "y"}, "failed": None},
        {"unit": "c", "signals": {"provider": "x"}, "failed": True},
    ],
    "queries": [{"unit": "d", "signals": {"provider": "y"}}],
}


def test_forecast_transports_on_live_server(db, tmp_path):
    from backend.core import issue, revoke

    sdk = compile_typescript(tmp_path)
    org = uuid4().hex
    mid, key = issue(org, "manager", ["audit", "sync"])
    rid, reader = issue(org, "reader", ["audit"])
    spec = FORECAST_SPEC
    try:
        with local_server() as base, Client(base, key) as python:
            data = {"sdk": sdk, "base": base, "key": key, "spec": spec}
            run = subprocess.run(
                ["node", "--input-type=module", "-e", TS],
                input=json.dumps(data),
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            result = json.loads(run.stdout)
            saved = result["forecast"]
            adaptive = result["adaptive"]
            collective = result["collective"]
            compact = result["compact"]
            linked = python.observation_status(result["observation"]["id"])
            assert linked["contract"]["plan_id"] == adaptive["id"]
            assert linked["contract"]["plan_input_sha256"] == adaptive["input_sha256"]
            path = base + "/v1/audit/prediction/" + saved["id"]
            read = httpx.get(path, headers={"X-API-Key": reader}, trust_env=False)
            assert read.status_code == 403
            sdk_path = str(Path(__file__).resolve().parents[2] / "sdk" / "python")
            pythonpath = os.pathsep.join(filter(None, (sdk_path, os.getenv("PYTHONPATH"))))
            run = subprocess.run(
                [sys.executable, "-c", MCP],
                env={**os.environ, "PYTHONPATH": pythonpath},
                input=json.dumps(
                    data
                    | {
                        "id": saved["id"],
                        "adaptive": adaptive["id"],
                        "collective": collective["id"],
                        "compact": compact["id"],
                    }
                ),
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            assert json.loads(run.stdout) == {
                "forecast": saved,
                "adaptive": adaptive,
                "collective": collective,
                "compact": compact,
            }
            assert saved == python.forecast_failures(spec)
            assert adaptive == python.adaptive_test_result(adaptive["id"])
            replay = python.evaluate_computation(
                compact["result"]["packet"] | {"request_id": "replay"}
            )
            for name, alias in compact["result"]["output_aliases"].items():
                assert replay["result"]["outputs"][alias] == compact["result"]["outputs"][name]
    finally:
        revoke(rid)
        revoke(mid)
