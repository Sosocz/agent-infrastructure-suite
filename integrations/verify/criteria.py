"""Offline JSON Schema observer. Only the observer process submits evidence."""

import argparse
import json
import os
import re
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path

from jsonschema import Draft202012Validator, validators

# JSON Schema counts integral numbers independently of their lexical representation.
ExactValidator = validators.extend(
    Draft202012Validator,
    type_checker=Draft202012Validator.TYPE_CHECKER.redefine(
        "integer",
        lambda _, x: type(x) is int or (isinstance(x, Decimal) and x == x.to_integral_value()),
    ),
)

from integrations.verify.files import DEVICE, ITEM, _read

# Deliberately small, non-executable profile. No references, regex, or network resolution.
KEYWORDS = {
    "type",
    "required",
    "properties",
    "additionalProperties",
    "items",
    "minItems",
    "maxItems",
    "minimum",
    "maximum",
    "minLength",
    "maxLength",
    "const",
    "enum",
}


def digest(value):
    return sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def number(raw):
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError("invalid number") from exc
    if not value.is_finite():
        raise ValueError("nonfinite")
    return value


def decode(raw):
    return json.loads(
        raw.decode("utf-8"), object_pairs_hook=unique, parse_float=number, parse_constant=number
    )


def profile(schema, depth=0):
    if type(schema) is not dict or depth > 16 or schema.keys() - KEYWORDS or "type" not in schema:
        raise ValueError("unsupported schema")
    for child in schema.get("properties", {}).values():
        profile(child, depth + 1)
    if "items" in schema:
        profile(schema["items"], depth + 1)
    if type(schema.get("additionalProperties", True)) is not bool:
        raise ValueError("additionalProperties must be boolean")


def prepare(plan):
    """Manager merges these fields with request_id and observer before generation."""
    if "nonce" in plan and not re.fullmatch("[a-f0-9]{64}", plan["nonce"]):
        raise ValueError("use a 32-byte random hexadecimal nonce")
    if set(plan) - {"nonce"} != {"revision", "items", "critical", "schema"}:
        raise ValueError("invalid plan")
    items, critical = plan["items"], plan["critical"]
    if (
        type(items) is not list
        or not 1 <= len(items) <= 10000
        or any(not ITEM.fullmatch(i) or DEVICE.fullmatch(i) for i in items)
        or len(set(items)) != len(items)
        or type(critical) is not list
        or len(set(critical)) != len(critical)
        or not set(critical) <= set(items)
    ):
        raise ValueError("invalid population")

    def exact(value):
        if isinstance(value, (float, Decimal)):
            raise ValueError("use integer constants in the plan")  # noqa: TRY004 - invalid JSON profile
        if isinstance(value, dict):
            for child in value.values():
                exact(child)
        if isinstance(value, list):
            for child in value:
                exact(child)

    exact(plan)
    profile(plan["schema"])
    Draft202012Validator.check_schema(plan["schema"])
    return {
        "revision": plan["revision"],
        "criteria_items": items,
        "critical": critical,
        "criterion_sha256": digest(["ais.json-schema-subset.v1", plan]),
    }


def evaluate(plan, job, root):
    """Read each item once from a trusted read-only snapshot. Never execute it."""
    spec = prepare(plan)
    scope = job["scope"]
    expected = digest(
        ["ais.criteria.v1", "verify", scope["observer"], plan["items"], sorted(plan["critical"])]
    )
    if (
        scope["rule_version"] != spec["criterion_sha256"]
        or scope["data_version"] != expected
        or scope["revision"] != plan["revision"]
    ):
        raise ValueError("untrusted rule or population")
    if root.is_symlink() or root.is_junction() or not root.is_dir():
        raise ValueError("snapshot required")
    validator = ExactValidator(plan["schema"])
    evidence = []
    remaining = 64 * 1024**2
    for name in plan["items"]:
        row = {"item": name, "status": "skipped"}
        try:
            raw = _read(root / (name + ".json"), min(remaining, 1024**2))
            remaining -= len(raw)
            try:
                valid = validator.is_valid(decode(raw))
            except (UnicodeError, ValueError):
                valid = False
            row.update(status="success" if valid else "failed", sha256=sha256(raw).hexdigest())
        except (OSError, ValueError, RecursionError):
            pass  # inaccessible or unsafe evidence stays unverified
        evidence.append(row)
    return {
        "scope": scope,
        "job_id": job["id"],
        "event_id": digest([job["id"], scope, evidence]),
        "data": {"items": evidence},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--job", type=Path)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--submit", action="store_true")
    args = parser.parse_args()
    plan = decode(_read(args.plan, 262144))
    if args.job is None and not args.snapshot and not args.submit:
        print(json.dumps(prepare(plan)))
        return
    if not args.job or not args.snapshot:
        parser.error("--job and --snapshot required")
    event = evaluate(plan, decode(_read(args.job, 1048576)), args.snapshot)
    if args.submit:
        from ais_client import Client

        with Client(os.environ["AIS_API_URL"], os.environ["AIS_OBSERVER_KEY"]) as client:
            print(json.dumps(client.verify.observe(event)))
    else:
        print(json.dumps(event))


if __name__ == "__main__":
    main()
