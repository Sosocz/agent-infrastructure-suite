// The four tabs are complete programs. The local E2E test runs these exact strings.
const setup = String.raw`import os
from hashlib import sha256

url = os.environ["AIS_API_URL"].rstrip("/")
manager = os.environ["AIS_MANAGER_KEY"]
observer = os.environ["AIS_OBSERVER_KEY"]
files = {
    "report.pdf": b"%PDF-1.7 quarterly report",
    "data.csv": b"id,amount\n1,10\n2,20\n",
}
spec = {
    "request_id": os.environ["AIS_REQUEST_ID"],
    "revision": "release-1",
    "observer": os.environ["AIS_OBSERVER_ID"],
    "criterion_sha256": sha256(b"both files present and byte-identical").hexdigest(),
    "artifacts": {name: sha256(data).hexdigest() for name, data in files.items()},
    "critical": ["data.csv"],
}

def proof(name, event_id):
    item = {"item": name, "status": "success", "sha256": sha256(files[name]).hexdigest()}
    return {"job_id": job["id"], "scope": job["scope"],
            "event_id": event_id, "data": {"items": [item]}}`;

const report = `print(job["id"], first["decision"], first["unresolved"])
print(final["decision"], checked["current_validity"])
if not (checked["signature_valid"] and checked["current_validity"] == "current"
        and checked["claims"]["decision"] == final["decision"] == "accept"):
    raise RuntimeError("The signed acceptance could not be confirmed")`;

const rest = `import httpx
${setup}

def request(key, path, body=None, method="POST"):
    response = httpx.request(method, url + "/v1/verify/" + path,
                             headers={"X-API-Key": key}, json=body, trust_env=False)
    response.raise_for_status()
    return response.json()

job = request(manager, "prepare", spec)
root = job["id"] + "/"
request(observer, "observe", proof("report.pdf", "check-1"))
first = request(manager, root + "status", method="GET")
request(observer, "observe", proof("data.csv", "check-2"))
final = request(manager, root + "finalize")
receipt = request(manager, root + "certificate")
checked = request(manager, root + "check", receipt)
${report}`;

const python = `from ais_client import Client
${setup}

with Client(url, manager) as owner, Client(url, observer) as checker:
    job = owner.verify.prepare(spec)
    checker.verify.observe(proof("report.pdf", "check-1"))
    first = owner.verify.status(job["id"])
    checker.verify.observe(proof("data.csv", "check-2"))
    final = owner.verify.finalize(job["id"])
    receipt = owner.verify.certificate(job["id"])
    checked = owner.verify.check(job["id"], receipt)

${report}`;

const typescript = String.raw`import { Client } from "@ais/sdk";
import { createHash } from "node:crypto";

const env = process.env;
const owner = new Client(env.AIS_API_URL!, env.AIS_MANAGER_KEY!).verify;
const checker = new Client(env.AIS_API_URL!, env.AIS_OBSERVER_KEY!).verify;
const digest = (data: string) => createHash("sha256").update(data).digest("hex");
const files = {
  "report.pdf": "%PDF-1.7 quarterly report",
  "data.csv": "id,amount\n1,10\n2,20\n",
};
const job = await owner.prepare({
  request_id: env.AIS_REQUEST_ID!, revision: "release-1",
  observer: env.AIS_OBSERVER_ID!,
  criterion_sha256: digest("both files present and byte-identical"),
  artifacts: Object.fromEntries(Object.entries(files).map(([k, v]) => [k, digest(v)])),
  critical: ["data.csv"],
});

function observe(item: keyof typeof files, event_id: string) {
  return checker.observe({
    job_id: job.id, scope: job.scope, event_id,
    data: {items: [{item, status: "success", sha256: digest(files[item])}]},
  });
}
await observe("report.pdf", "check-1");
const first = await owner.status(job.id);
console.log(job.id, first.decision, first.unresolved);
await observe("data.csv", "check-2");
const final = await owner.finalize(job.id);
const receipt = await owner.certificate(job.id);
const checked = await owner.check(job.id, receipt);
console.log(final.decision, checked.current_validity);
if (!checked.signature_valid || checked.current_validity !== "current" ||
    checked.claims.decision !== final.decision || final.decision !== "accept") {
  throw new Error("The signed acceptance could not be confirmed");
}`;

const mcp = String.raw`import json
import subprocess
import sys
from contextlib import contextmanager
from itertools import count
${setup}

@contextmanager
def server(key):
    env = {name: value for name, value in os.environ.items() if not name.startswith("AIS_")}
    env.update(AIS_API_URL=url, AIS_API_KEY=key)
    with subprocess.Popen([sys.executable, "-m", "ais_client.mcp"], env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        ids = count(1)

        def rpc(method, params):
            message = {"jsonrpc": "2.0", "method": method, "params": params}
            if method != "notifications/initialized":
                message["id"] = next(ids)
            print(json.dumps(message), file=proc.stdin, flush=True)
            if "id" in message:
                return json.loads(proc.stdout.readline())["result"]

        rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                           "clientInfo": {"name": "ais-demo", "version": "1"}})
        rpc("notifications/initialized", {})
        names = {tool["name"] for tool in rpc("tools/list", {})["tools"]}

        def call(name, args):
            if name not in names:
                raise RuntimeError("Missing grant for " + name)
            result = rpc("tools/call", {"name": name, "arguments": args})
            if result.get("isError"):
                raise RuntimeError(result["content"][0]["text"])
            return result["structuredContent"]

        yield call

with server(manager) as manage, server(observer) as observe:
    job = manage("ais_verify_prepare", spec)
    target = {"job_id": job["id"]}
    observe("ais_verify_observe", {"event": proof("report.pdf", "check-1")})
    first = manage("ais_verify_status", target)
    observe("ais_verify_observe", {"event": proof("data.csv", "check-2")})
    final = manage("ais_verify_finalize", target)
    receipt = manage("ais_verify_certificate", target)
    checked = manage("ais_verify_check", {**target, "certificate": receipt})

${report}`;

export const VERIFY_EXAMPLES = [
  { label: "REST", title: "verify_http.py", code: rest },
  { label: "Python", title: "verify_sdk.py", code: python },
  { label: "TypeScript", title: "verify.mts", code: typescript },
  { label: "MCP", title: "verify_mcp.py", code: mcp },
];
