# Local paired qualification

`backend.qualification` evaluates a precommitted bounded paired experiment in observation mode. It is an internal local library. Reports carry `authorizes_action: false`. Promotion, authorization, dataset admissibility and current permissions belong to the operator and the executing service.

The initial contract follows MASTER-HANDOFF C1.2 and the pinned Industrialization qualification reference. V3–V6 are supplementary evidence. The provisional V6 targeted-stratum planner remains outside this implementation.

## Inputs and trust

Record the baseline and candidate releases, dataset passport, experiment vault, audit reservation, sampling design, scorer, runtime, policy and units as SHA-256 anchors. The caller retains the expected context and expected plan hash independently before inspecting outcomes. Freeze axes, bounds, margins, alpha allocation, schedule, AB/BA order, sampling units and critical gates at the same time. The plan includes a candidate scope, a minimum count per axis and at most 512 pairs.

Obtain observations from an authorized scorer and retain their trace hashes. Each observation must match the next scheduled ID, order and scope. Labels must correspond to the same committed comparison. Group correlated repetitions according to the frozen sampling design. This library checks structure and binding; the caller establishes provenance and the statistical assumptions.

The required assumption is `bounded_conditional_mean`. Under each null axis, the oriented paired difference has conditional expectation at most its frozen target, given the past, and lies within its frozen bounds. An independent common sampling law can justify that assumption in an appropriate design. Repeated deterministic fixtures alone establish no field error bound.

## Evaluation and independent reading

```python
import json
from pathlib import Path
from backend.qualification import evaluate, verify_report

plan = json.loads(Path("plan.json").read_text())
pairs = json.loads(Path("observations.json").read_text())
anchors = json.loads(Path("operator-anchors.json").read_text())
kwargs = dict(
    expected_context=anchors["context"],
    expected_plan_sha256=anchors["plan_sha256"],
    assumption="bounded_conditional_mean",
)
report = evaluate(plan, pairs, **kwargs)
verified = verify_report(report, plan, pairs, **kwargs)
assert verified["result"]["authorizes_action"] is False
```

Operator anchors come from the retained precommitment. A receiving application must obtain current anchors from its trusted authority. Context changes require a new explicit decision and invalidate reuse of a report under the previous context. Recomputing a report hash is insufficient to validate its verdict; `verify_report` recomputes all states and compares the complete report.

## Calculation and states

For an axis with bound h, target m and oriented paired difference d, two wealth branches multiply by `1 + (d-m)/(4h)` and `1 + (d-m)/(2h)`. Both start with half the total wealth. Each update rounds downward on a 64-bit fixed grid. This conservatively underestimates the exact rational wealth. The alpha allocation across axes is bounded by the committed cap. Dependence between axes is allowed under their individual conditional-mean assumptions.

Qualification requires every axis to cross its threshold after its own minimum number of valid pairs. A later candidate critical failure produces `BLOCK_CRITICAL`. Missing values or unresolved critical evidence produce `HOLD_UNRESOLVED`. An intact experiment without sufficient evidence produces `INSUFFICIENT`. Canary observation produces `MONITORING`, `HALT_STATISTICAL` or `HALT_CRITICAL` as report values. No runtime is stopped automatically by this module.

Tests compare directed rounding against rational products, check exact agreement with seven supplied synthetic reference fixtures, and reject altered context, schedules, scope, risk allocation and forged verdicts. Codex2 supplies independent rational and multi-axis null-path checks. These are implementation checks. A qualification of an actual AIS change still requires its own authorized, frozen comparison data.

Wealth values use exact Python integers, including the initial 64-bit grid and larger products. This local report format requires lossless integer handling when recomputing its hash. A future JSON or TypeScript adapter needs a separately tested lossless representation before exposing these reports through a public SDK or MCP tool.
