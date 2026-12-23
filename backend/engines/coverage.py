"""Exact integer sufficient statistics, ratios for presentation only."""

import re
from fractions import Fraction

SHA256 = re.compile("[0-9a-f]{64}")


def coverage(weights, batches, *, critical=None, legacy=False):
    if not weights or any(type(w) is not int or w <= 0 for w in weights.values()):
        raise ValueError("invalid_manifest")
    required = set(critical or ())
    if critical is not None and (
        isinstance(critical, str)
        or len(required) != len(critical)
        or not required.issubset(weights)
    ):
        raise ValueError("invalid_critical")
    seen, claims, formats, failed = set(), set(), set(), set()
    proofs = set()
    impossible = set()
    errors = duplicates = skipped = 0
    for role, items in batches:
        for row in items:
            item = row["item"]
            if item not in weights:
                raise ValueError("unexpected_item")
            if role != "observer":
                if row["status"] == "success":
                    claims.add(item)
            elif not legacy and row["status"] == "impossible_for_epoch":
                impossible.add(item)
            elif row["status"] == "failed":
                errors += 1
                failed.add(item)
            elif row["status"] == "skipped":
                skipped += 1
            elif row["status"] == "success" and SHA256.fullmatch(row.get("sha256") or ""):
                proof = (item, row["sha256"], row.get("format") or "unknown")
                duplicates += int(item in seen if legacy else proof in proofs)
                proofs.add(proof)
                seen.add(item)
                formats.add(row.get("format") or "unknown")
    if not legacy:
        from collections import Counter

        conflicts = (seen & impossible) | {
            k for k, count in Counter(p[0] for p in proofs).items() if count > 1
        }
        seen -= conflicts
        impossible -= conflicts
        formats = {fmt for key, _, fmt in proofs if key in seen}
    done = sum(weights[i] for i in seen)
    total = sum(weights.values())
    result = {
        "expected": len(weights),
        "validated": len(seen),
        "claimed": len(claims),
        "errors": errors,
        "skipped": skipped,
        "duplicates": duplicates,
        "missing": [k for k in weights if k not in seen],
        "ratio": len(seen) / len(weights),
        "weighted_ratio": done / total,
        "done_weight": done,
        "total_weight": total,
        "formats": sorted(formats),
    }
    # Older sealed receipts must reproduce byte-for-byte without the new fields.
    if critical is not None:
        missing = result["missing"]
        overclaimed = [key for key in missing if key in claims]
        result.update(
            overclaimed=len(overclaimed),
            overclaimed_items=overclaimed,
            critical_missing=[key for key in missing if key in required],
            contradictions=len(failed & seen),
            failed_items=[key for key in missing if key in failed],
        )
    if not legacy:
        result.update(
            bounds(weights, seen, impossible),
            conflict_count=len(conflicts),
            conflicts=sorted(conflicts),
            impossible_items=sorted(impossible),
        )
    return result


def ratio(n, d):
    value = Fraction(n, d)
    return {"num": str(value.numerator), "den": str(value.denominator)}


def bounds(weights, verified, impossible):
    if not weights or any(type(w) is not int or w <= 0 for w in weights.values()):
        raise ValueError("invalid_manifest")
    if set(verified) & set(impossible) or not (set(verified) | set(impossible)) <= weights.keys():
        raise ValueError("inconsistent_evidence")
    total = sum(weights.values())
    positive = sum(w for k, w in weights.items() if k in verified)
    negative = sum(w for k, w in weights.items() if k in impossible)
    return {
        "verified_weight": positive,
        "impossible_weight": negative,
        "unknown_weight": total - positive - negative,
        "coverage_lower": ratio(positive, total),
        "coverage_upper": ratio(total - negative, total),
    }


def threshold(cov, target):
    q = Fraction(str(target))
    if not 0 < q <= 1:
        raise ValueError("invalid_threshold")
    low = cov["verified_weight"]
    high = low + cov["unknown_weight"]
    minimum = q * (high + cov["impossible_weight"])
    return "pass" if low >= minimum else "fail" if high < minimum else "unknown"
