"""What a budgeted noisy release costs in accuracy, and what repeated questions reveal.

Protocol, fixed before the first run. A count of n people is released, an attacker knows
everyone but one person and guesses whether that person is in the data (n or n + 1).
- H1: against the AIS ledger the attacker asks as often as allowed and never guesses right more
  often than the bound implied by the total zCDP loss: 1/2 + sqrt(rho / 2) / 2 (Pinsker), plus
  a one-sided 99% Hoeffding margin.
- H2: fresh noise without a ledger fails: 200 repetitions give the answer away (over 95%).
- H3: a replayed request gives no gain, since the first answer is returned.
- Reported: error of counts at several budgets, against rounding to tens and suppression below
  ten, which protect nobody here since the attacker sees exact changes at the boundaries.

Run: python -m research.program.privacy_t97 [output.json]
"""

import json
import sys
from math import log, sqrt
from pathlib import Path
from random import Random
from statistics import fmean
from time import perf_counter

from backend.engines import privacy

TRIALS, TOTAL = 1500, 100_000  # rho = 0.1 in total


def guess_rate(answers_of):
    rng, right = Random(97), 0
    for _ in range(TRIALS):
        n = rng.randrange(20, 1000)
        present = rng.randrange(2)
        mean = fmean(answers_of(n + present))
        right += (mean > n + 0.5 or (mean == n + 0.5 and rng.randrange(2))) == bool(present)
    return right / TRIALS


def draw(value, rho):
    return privacy.release({"n": value}, 1, rho)["n"]


def main():
    margin = sqrt(log(100) / (2 * TRIALS))
    bound = 0.5 + sqrt(TOTAL / privacy.MICRO / 2) / 2
    rates = {
        "ledger_one_question": guess_rate(lambda v: [draw(v, TOTAL)]),
        "ledger_split_in_ten": guess_rate(lambda v: [draw(v, TOTAL // 10) for _ in range(10)]),
        "ledger_same_request_ten_times": guess_rate(lambda v: [draw(v, TOTAL)] * 10),
        "no_ledger_200_fresh_answers": guess_rate(lambda v: [draw(v, TOTAL) for _ in range(200)]),
        "rounding_to_tens": guess_rate(lambda v: [round(v, -1)]),
    }
    accuracy = {}
    for rho in (1_000, 10_000, 100_000, 1_000_000):
        start = perf_counter()
        errors = [abs(draw(0, rho)) for _ in range(1500)]
        accuracy[str(rho / privacy.MICRO)] = {
            "mean_absolute_error": round(fmean(errors), 2),
            "half_width_95": privacy.half_width_95(1, rho),
            "epsilon_at_delta_1e-6": round(privacy.epsilon(rho, 1e-6), 2),
            "ms_per_draw": round(1000 * (perf_counter() - start) / len(errors), 3),
        }
    return {
        "lot": "T97",
        "kind": "simulation_of_a_worst_case_attacker",
        "trials": TRIALS,
        "total_rho": TOTAL / privacy.MICRO,
        "bound_on_success": round(bound, 4),
        "hoeffding_margin_99": round(margin, 4),
        "verdicts": {
            "H1_ledger_holds": all(
                v <= bound + margin for k, v in rates.items() if k.startswith("ledger")
            ),
            "H2_no_ledger_fails": rates["no_ledger_200_fresh_answers"] > 0.95,
            "H3_replay_gains_nothing": rates["ledger_same_request_ten_times"]
            <= rates["ledger_one_question"] + 2 * margin,
        },
        "attacker_success": rates,
        "accuracy_of_a_count": accuracy,
    }


if __name__ == "__main__":
    text = json.dumps(main(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
