"""R15 in the product: statistical certification of a mission, kept apart from exhaustive certification.

Contract modes (decided by Soso, 15/12):
- ``exhaustive`` (default): every item needs its own proof. Exact guarantee.
- ``statistical``: a risk policy (risk limit, prior) is accepted in the contract, before the mission
  starts, and can never change afterwards. Critical obligations are excluded from the sample and
  still need an individual proof each. The non-critical items form the audited population.

Claim audited: at most ``m0 = N - ceil(minimum_coverage * N)`` of the N non-critical items lack a
valid proof. Items are unit weight (weighted sampling is out of scope). The audit order is drawn from a
server seed created only when the manager freezes the mission (``audit/start``); from then on agent
events are refused. Each item, in order, is good (observer proof, no conflict) or a defect (observer
failure, impossible for the epoch, or conflicting proofs). A skipped item stays unknown. The
audited prefix stops there until a verdict arrives for that same item. Later observations cannot
replace a missing verdict or trigger a new draw.

Engine: ``backend.engines.audit`` (prior-posterior-ratio confidence sequence, Waudby-Smith & Ramdas
2020), validated by exact oracles in ``research/r3``.
"""

import secrets
from fractions import Fraction
from hashlib import sha256
from math import ceil

from backend.engines import audit

METHOD = "ppr_confidence_sequence"
PLAN_LIMIT = 20_000  # above this population, the check table is computed on demand only


def population(body):
    critical = set(body.get("critical") or ())
    return sorted(k for k in body["items"] if k not in critical)


def tolerance(body):
    n = len(population(body))
    return n - ceil(Fraction(str(body["contract"]["minimum_coverage"])) * n)


def validate(items, critical, minimum_coverage):
    """Error code if the mission cannot be certified statistically, else None."""
    required = set(critical)
    pop = [k for k in items if k not in required]
    if not pop:
        return "statistical_mode_requires_population"
    if any(items[k] != 1 for k in pop):
        return "statistical_mode_requires_unit_weights"
    if Fraction(str(minimum_coverage)) == 1:
        return "statistical_mode_requires_tolerance"
    return None


def start(body):
    seed = secrets.token_bytes(32)
    return {"seed": seed.hex(), "seed_digest": sha256(seed).hexdigest()}


def order(body):
    return audit.audit_order(population(body), bytes.fromhex(body["audit"]["seed"]))


def outcomes(body, cov):
    """Defect flags along the committed order, up to the first item without a verdict."""
    good = set(body["items"]) - set(cov["missing"])
    bad = set(cov["failed_items"]) | set(cov["impossible_items"]) | set(cov["conflicts"])
    sequence = order(body)
    flags = []
    for item in sequence:
        if item in good:
            flags.append(False)
        elif item in bad:
            flags.append(True)
        else:
            break
    return sequence, flags


def state(body, cov):
    spec = body["contract"]["certification"]
    base = {
        "mode": "statistical",
        "method": METHOD,
        "risk_limit": spec["risk_limit"],
        "prior": spec["prior"],
        "population": len(population(body)),
        "tolerance": tolerance(body),
        "audit_started": "audit" in body,
    }
    if "audit" not in body:
        return {**base, "state": "not_started", "guarantee": None, "checked": 0, "defects": 0}
    sequence, flags = outcomes(body, cov)
    if body.get("strata"):
        # Filtering one uniform permutation gives a uniform order in each stratum.
        # Only the committed global prefix is admissible, even if later items are known.
        inspected = dict(zip(sequence, flags))
        reports = {}
        for name, group in body["strata"].items():
            items = group["items"]
            sample = [inspected[k] for k in items if k in inspected]
            result = audit.audit_state(
                len(items),
                group["tolerance"],
                Fraction(group["risk"]),
                sample,
                prior=tuple(spec["prior"]),
            )
            reports[name] = result | {
                "population": len(items),
                "tolerance": group["tolerance"],
                "allocated": group["risk"],
            }
        states = {report["state"] for report in reports.values()}
        verdict = next(s for s in ("refuted", "continue", "certified", "proved") if s in states)
        return base | {
            "method": "stratified_ppr_v1",
            "strata": reports,
            "state": verdict,
            "checked": len(flags),
            "defects": sum(flags),
            "seed_digest": body["audit"]["seed_digest"],
            "guarantee": {"continue": None, "certified": "statistical"}.get(verdict, "exact"),
        }
    result = audit.audit_state(
        base["population"],
        base["tolerance"],
        Fraction(spec["risk_limit"]),
        flags,
        prior=tuple(spec["prior"]),
    )
    return {
        **base,
        "state": result["state"],
        # exact for proved/refuted, statistical for certified, None while the audit continues
        "guarantee": result["guarantee"],
        "checked": result["checked"],
        "defects": result["defects"],
        "seed_digest": body["audit"]["seed_digest"],
    }


def plan(body, unit_cost_micros):
    spec = body["contract"]["certification"]
    n, m0 = len(population(body)), tolerance(body)
    if n > PLAN_LIMIT:
        return {"population": n, "tolerance": m0, "status": "too_large_for_online_plan"}
    return audit.plan(
        n, m0, Fraction(spec["risk_limit"]), unit_cost_micros, prior=tuple(spec["prior"])
    )
