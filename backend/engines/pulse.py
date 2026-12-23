"""Finite cohorts. Missing outcomes can take either value, with no sampling assumption."""

from collections import Counter

PPM = 1_000_000


REVOCATION = "revocation"


def evidence(session):
    """Arrivals and corrections in receipt order. Revocations are journaled separately."""
    return [e for e in session["events"] if e.get("kind") != REVOCATION]


def view(session, now):
    """Latest evidence per item received by `now`, and revocations effective by `now`.

    Availability follows Pulse's receipt time; a revocation follows Verify's own time.
    Evidence received after `now` is never used, even for a historical view.
    """
    current = {}
    revoked = {}
    for event in session["events"]:
        if event.get("kind") == REVOCATION:
            if event["revoked_at_us"] <= now:
                revoked[event["verify_job"]] = event["revoked_at_us"]
        elif event.get("received_at_us", 0) <= now:
            current[event["item"]] = event
    return current, revoked


def state_of(event, revoked, now):
    if event["expires_at_us"] <= now:
        return "expired"
    if event.get("verify_job") in revoked:
        return "revoked"
    return event["outcome"]


def summarize(session, now):
    """Use only the last revision of each outcome, never fall back to older evidence."""
    items = session["items"]
    current, revoked = view(session, now)
    counts = Counter()
    debt = []
    waiting = []
    detail = {}
    due = session["receipt"]["registered_at_us"] + session["wait_seconds"] * PPM
    for item in sorted(items):
        event = current.get(item)
        if event is None:
            state = "pending" if now < due else "overdue"
            if now < due:
                waiting.append(item)
        else:
            state = state_of(event, revoked, now)
            if "verify_job" in event:
                detail[item] = {
                    "verify_job": event["verify_job"],
                    "outcome": event["outcome"],
                    "verified_at_us": event["verified_at_us"],
                    "expires_at_us": event["expires_at_us"],
                    "revoked_at_us": revoked.get(event["verify_job"]),
                    "valid_now": state in ("success", "failure"),
                }
        counts[state] += 1
        if state not in ("success", "failure"):
            debt.append(item)

    n = len(items)
    lo, hi = counts["success"], n - counts["failure"]
    required = (session["target_ppm"] * n + PPM - 1) // PPM
    verdict = "indeterminate"
    if lo >= required:
        verdict = "met"
    elif hi < required:
        verdict = "missed"
    # Each newly resolved item reduces interval width by exactly 1/n. Cost orders ties.
    pending = set(waiting)
    actionable = [i for i in debt if items[i] is not None and i not in pending]
    actionable.sort(key=lambda i: (items[i], i))
    missing = hi - lo
    return {
        "population": n,
        "success_min": lo,
        "success_max": hi,
        "coverage_numerator": n - missing,
        "counts": dict(counts),
        "debt": debt,
        "awaiting_receipts": waiting,
        "target_ppm": session["target_ppm"],
        "cohort_target": verdict,
        "further_checks": actionable if verdict == "indeterminate" else [],
        "min_successes_to_meet": max(0, required - lo) if hi >= required else None,
        "min_failures_to_miss": max(0, hi - required + 1) if lo < required else None,
        "can_execute": False,
    } | ({"evidence": detail} if session.get("verify") else {})


def compare(baseline, candidate, now):
    """Sharp count differences for matched declared cohorts, not causal effects."""
    if baseline["receipt"]["separation"] != candidate["receipt"]["separation"]:
        raise ValueError("unmatched_separation")
    if (
        any(baseline[k] != candidate[k] for k in MATCHED)
        or _verify_rule(baseline) != _verify_rule(candidate)
        or baseline["items"].keys() != candidate["items"].keys()
    ):
        raise ValueError("unmatched_cohorts")
    a, b = summarize(baseline, now), summarize(candidate, now)
    low = b["success_min"] - a["success_max"]
    high = b["success_max"] - a["success_min"]
    return {
        "population": a["population"],
        "separation": baseline["receipt"]["separation"],
        "success_delta_min": low,
        "success_delta_max": high,
        "cohort_change": "lower"
        if high < 0
        else "higher"
        if low > 0
        else "equal"
        if low == high
        else "indeterminate",
        "coverage_delta": b["coverage_numerator"] - a["coverage_numerator"],
        "can_execute": False,
    }


MATCHED = ("capability", "protocol_sha256", "observer", "target_ppm", "ttl_seconds", "wait_seconds")


def _verify_rule(session):
    return (session.get("verify") or {}).get("criterion_sha256")


def _stratum_counts(session, received_by, now):
    """Per stratum (N, S, F) using evidence received by `received_by`, judged at `now`."""
    current, revoked = view(session, now)
    late = 0
    groups = {}
    for item, stratum in session["strata"].items():
        n, s, f = groups.get(stratum, (0, 0, 0))
        event = current.get(item)
        state = None
        if event is not None:
            if event.get("received_at_us", 0) > received_by:
                late += 1
            else:
                state = state_of(event, revoked, now)
        groups[stratum] = (n + 1, s + (state == "success"), f + (state == "failure"))
    return groups, late


def _change(low, high):
    if high < 0:
        return "lower"
    if low > 0:
        return "higher"
    return "equal" if low == high == 0 else "indeterminate"


def _ppm(value, up=False):
    scaled = value * PPM
    return (
        -(-scaled.numerator // scaled.denominator) if up else scaled.numerator // scaled.denominator
    )


def standardized(baseline, candidate, now):
    """Compare cohorts with different units at equal maturity, adjusting for task mix.

    Each cohort only uses evidence received within the same delay after its own
    registration. Strata receive pooled weights. Bounds stay sharp under the same
    no-sampling assumption as summarize. Returns non_comparable instead of a verdict
    when the protocol differs or a stratum lacks units in either cohort.
    """
    from fractions import Fraction

    reasons = [k for k in MATCHED if baseline[k] != candidate[k]]
    if baseline["receipt"]["separation"] != candidate["receipt"]["separation"]:
        reasons.append("separation")
    if _verify_rule(baseline) != _verify_rule(candidate):
        reasons.append("verify_rule")
    if not baseline.get("strata") or not candidate.get("strata"):
        reasons.append("strata_missing")
    reg = [s["receipt"]["registered_at_us"] for s in (baseline, candidate)]
    maturity = max(0, min(now - reg[0], now - reg[1]))
    result = {"maturity_us": maturity, "can_execute": False}
    if reasons:
        return result | {"comparable": False, "reasons": sorted(set(reasons))}
    (ga, late_a), (gb, late_b) = (
        _stratum_counts(s, r + maturity, now) for s, r in zip((baseline, candidate), reg)
    )
    if ga.keys() != gb.keys():
        return result | {"comparable": False, "reasons": ["no_common_support"]}
    na, nb = sum(v[0] for v in ga.values()), sum(v[0] for v in gb.values())

    def bounds(groups, weights):
        low = sum(w * Fraction(groups[k][1], groups[k][0]) for k, w in weights.items())
        high = sum(
            w * Fraction(groups[k][0] - groups[k][2], groups[k][0]) for k, w in weights.items()
        )
        return low, high

    pooled = {k: Fraction(ga[k][0] + gb[k][0], na + nb) for k in ga}
    base_lo, base_hi = bounds(ga, pooled)
    cand_lo, cand_hi = bounds(gb, pooled)
    raw_a = bounds(ga, {k: Fraction(ga[k][0], na) for k in ga})
    raw_b = bounds(gb, {k: Fraction(gb[k][0], nb) for k in gb})
    strata = {}
    for k in sorted(ga):
        a_lo, a_hi = Fraction(ga[k][1], ga[k][0]), Fraction(ga[k][0] - ga[k][2], ga[k][0])
        b_lo, b_hi = Fraction(gb[k][1], gb[k][0]), Fraction(gb[k][0] - gb[k][2], gb[k][0])
        strata[k] = {
            "baseline_units": ga[k][0],
            "candidate_units": gb[k][0],
            "delta_min_ppm": _ppm(b_lo - a_hi),
            "delta_max_ppm": _ppm(b_hi - a_lo, up=True),
            "change": _change(b_lo - a_hi, b_hi - a_lo),
        }
    return result | {
        "comparable": True,
        "reasons": [],
        "mix_shift": any(Fraction(ga[k][0], na) != Fraction(gb[k][0], nb) for k in ga),
        "late_evidence_excluded": {"baseline": late_a, "candidate": late_b},
        "raw_delta_min_ppm": _ppm(raw_b[0] - raw_a[1]),
        "raw_delta_max_ppm": _ppm(raw_b[1] - raw_a[0], up=True),
        "raw_change": _change(raw_b[0] - raw_a[1], raw_b[1] - raw_a[0]),
        "delta_min_ppm": _ppm(cand_lo - base_hi),
        "delta_max_ppm": _ppm(cand_hi - base_lo, up=True),
        "cohort_change": _change(cand_lo - base_hi, cand_hi - base_lo),
        "strata": strata,
    }
