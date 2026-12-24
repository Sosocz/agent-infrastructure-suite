"""Test account, keys and files for e2e/products.mjs, on a local portal's API. Writes one JSON file, owner-only.

    python e2e/products_setup.py http://127.0.0.1:8767 <empty folder>    # prints the JSON file's path
"""

import json
import os
import sys
import urllib.request
import uuid
from pathlib import Path

api, folder = sys.argv[1].rstrip("/") + "/v1/", Path(sys.argv[2])
assert api.startswith(("http://127.0.0.1", "http://localhost")), "local API only"


def call(method, path, body=None, session=None):
    headers = {"Content-Type": "application/json"} | ({"Authorization": "Bearer " + session} if session else {})
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(api + path, data=data, method=method, headers=headers)
    return json.loads(urllib.request.urlopen(request, timeout=30).read())


email, password = f"e2e-{uuid.uuid4().hex[:8]}@example.test", uuid.uuid4().hex
out = call("POST", "account/signup", {"email": email, "password": password, "organization": "E2E products"})
token = (out.get("email_verification") or {}).get("token")
assert token, "the local API must run in development mode (it returns the verification token)"
call("POST", "account/verify-email", {"token": token})
session, org = out["session_token"], out["organization"]["id"]


def key(name, role, modules):
    return call("POST", f"orgs/{org}/api-keys", {"name": name, "role": role, "modules": modules}, session=session)


manager, observer = key("audit-manager", "manager", ["audit"]), key("audit-observer", "observer", ["audit"])
sync_manager = key("sync-manager", "manager", ["sync"])
a, b = key("agent-a", "agent", ["sync"]), key("agent-b", "agent", ["sync"])
# Sync refuses a review by a key created by the author's member (D-14): a second member makes the reviewer key.
second_email = f"e2e-{uuid.uuid4().hex[:8]}@example.test"
second = call("POST", "account/signup", {"email": second_email, "password": uuid.uuid4().hex, "organization": "Reviewer"})
call("POST", "account/verify-email", {"token": second["email_verification"]["token"]})
invite = call("POST", f"orgs/{org}/invitations", {"email": second_email, "role": "developer"}, session=session)
call("POST", "account/invitations/accept", {"token": invite["invitation"]["token"]}, session=second["session_token"])
reviewer = call(
    "POST", f"orgs/{org}/api-keys", {"name": "reviewer", "role": "reviewer", "modules": ["sync"]},
    session=second["session_token"],
)
files = folder / "files"
(files / "altered").mkdir(parents=True)
population = ["contract.txt"] + [f"invoice-{n}.txt" for n in range(1, 9)]
for name in population:
    (files / name).write_text(f"{name}: checked content\n", encoding="utf-8")
(files / "extract.json").write_text('{"rows": 42}\n', encoding="utf-8")
(files / "altered" / "extract.json").write_text('{"rows": 41}\n', encoding="utf-8")
(files / "result.txt").write_text("report v1\n", encoding="utf-8")
setup = {
    "email": email, "password": password, "files": str(files), "population": population,
    "manager": manager["key"], "observer": observer["key"], "observer_id": observer["id"],
    "sync_manager": sync_manager["key"], "agent_a": a["key"], "agent_a_id": a["id"],
    "agent_b": b["key"], "agent_b_id": b["id"], "reviewer": reviewer["key"], "reviewer_id": reviewer["id"],
}
path = folder / "setup.json"
descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(descriptor, "w") as target:
    json.dump(setup, target)
print(path)
