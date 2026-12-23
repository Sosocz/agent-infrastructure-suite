"""T76-C4: every REST route of the six products is reachable from the Python SDK and from MCP.

The routes are those the clients really send: each public SDK method and each MCP tool is called
with placeholder arguments against a recording transport. The TypeScript client has the same check
in sdk/typescript/test/parity.test.mjs. Documented exceptions only.
"""

import inspect
import json
import re
from pathlib import Path

import httpx
from ais_client import Client, mcp

ROOT = Path(__file__).resolve().parents[2]
PRODUCTS = {"verify", "audit", "transfers", "sync", "independence", "topology"}
# docs/EXISTING-PRODUCTS.md: revocation stays an API or SDK decision, not an MCP tool.
# Creating or resetting a ladder and approving a permit widen an agent's autonomy: humans only.
MCP_EXCLUDED = {
    ("POST", "verify/*/revoke"),
    ("POST", "audit/*/revoke"),
    ("POST", "audit/autonomy"),
    ("POST", "audit/autonomy/*/reset"),
    ("POST", "audit/autonomy/*/permits/*/approve"),
}


def routes():
    spec = json.loads((ROOT / "schemas/openapi.json").read_text(encoding="utf-8"))
    return {
        (method.upper(), re.sub(r"\{[^}]+\}", "*", path.removeprefix("/v1/")))
        for path, ops in spec["paths"].items()
        if path.startswith("/v1/") and path.split("/")[2] in PRODUCTS
        for method in ops
    }


def recorder():
    sent = []

    def handler(request):
        sent.append((request.method, request.url.path.removeprefix("/v1/")))
        return httpx.Response(200, json={})

    return sent, Client(
        "http://127.0.0.1", "ais_" + "k" * 43, transport=httpx.MockTransport(handler)
    )


def placeholder(parameter):
    kind = str(parameter.annotation)
    if "dict" in kind or "Data" in kind or "Mapping" in kind:
        return {}
    if "list" in kind or "Sequence" in kind:
        return ["x1"]
    if "bool" in kind:
        return False
    if "int" in kind and "str" not in kind:
        return 1
    return "x1"


def fill(schema):
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object":
        required = schema.get("required", [])
        return {k: fill(v) for k, v in schema.get("properties", {}).items() if k in required}
    if kind == "array":
        return [fill(schema.get("items", {"type": "string"}))] * max(1, schema.get("minItems", 1))
    if kind in {"integer", "number"}:
        return max(1, schema.get("minimum", 1))
    if kind == "boolean":
        return False
    return "x1"


def missing(expected, sent):
    def reached(route):
        pattern = "^" + re.escape(route[1]).replace(r"\*", "[^/]+") + "$"
        return any(m == route[0] and re.match(pattern, p) for m, p in sent)

    return sorted(r for r in expected if not reached(r))


def test_python_sdk_reaches_every_product_route():
    sent, client = recorder()
    for _, namespace in [("client", client), *vars(client).items()]:
        for name, method in inspect.getmembers(namespace, inspect.ismethod):
            if name.startswith("_") or name == "close":
                continue
            args, kwargs = [], {}
            for p in inspect.signature(method).parameters.values():
                if p.default is not p.empty or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
                    continue
                if p.kind == p.KEYWORD_ONLY:
                    kwargs[p.name] = placeholder(p)
                else:
                    args.append(placeholder(p))
            try:
                method(*args, **kwargs)
            except (TypeError, ValueError, KeyError, AttributeError):
                pass  # local validation of placeholders; routes are covered by other methods
    assert missing(routes(), sent) == []


def test_mcp_reaches_every_product_route_but_documented_exceptions():
    sent, client = recorder()
    reached = {}
    for name, (_, schema, _, _) in mcp.TOOLS.items():
        enum = schema.get("properties", {}).get("product", {}).get("enum")
        for args in [fill(schema) | {"product": e} for e in enum] if enum else [fill(schema)]:
            before = len(sent)
            mcp.call_tool(client, name, args)
            reached.setdefault(name, []).extend(sent[before:])
    assert missing(routes() - MCP_EXCLUDED, sent) == []
    # The exclusion is real: no MCP tool revokes a certificate. Withdrawing a pooling
    # consent only reduces sharing, so ais_audit_trial_pool_revoke is allowed.
    certificate = [
        n
        for n, r in reached.items()
        if any(p.endswith("/revoke") and not p.endswith("/pool/revoke") for _, p in r)
    ]
    assert not certificate
    human = re.compile(r"audit/autonomy(/[^/]+/(reset|permits/[^/]+/approve))?")
    assert not [r for r in sent if r[0] == "POST" and human.fullmatch(r[1])]


def test_new_read_tools_are_read_only_and_role_scoped():
    for name in ("ais_sync_inbox", "ais_sync_members", "ais_sync_tasks", "ais_sync_reservations"):
        assert mcp.TOOLS[name][3] is True
        assert mcp.visible(name, "reader", {"sync"}) and not mcp.visible(name, "reader", {"audit"})
    assert mcp.TOOLS["ais_get_transfer"][3] is True
    assert mcp.visible("ais_get_transfer", "reader", {"transfers"})
    assert not mcp.visible("ais_get_transfer", "observer", {"transfers"})


def test_every_mcp_tool_is_visible_to_at_least_one_role():
    modules = {
        *("coverage", "contracts", "economics", "failures", "datasets", "experiments"),
        *("knowledge", *PRODUCTS),
    }
    roles = ("manager", "agent", "observer", "reviewer", "reader")
    assert not [t for t in mcp.TOOLS if not any(mcp.visible(t, r, modules) for r in roles)]
