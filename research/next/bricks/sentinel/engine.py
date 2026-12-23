"""Alarm for a promise that no longer holds: a certificate, a memory, a model behind an API.

The promise is "the mean loss of a unit, given the past, is at most `limit`", losses in [0, 1]. For a bet s in
(0, 1 / limit), the process  M <- (M + 1) (1 + s (loss - limit))  is an e-detector (Shin, Ramdas and Rinaldo 2022).
Averages of e-detectors are e-detectors. The alarm sounds when the average reaches `every`.

Guarantee: as long as the promise holds, the mean number of units before a false alarm is at least `every`, whatever
the law of the losses and even if it moves below the limit. Nothing is promised about the delay of a true alarm: it is
measured. Losses may be audited on some units only, provided the choice does not depend on the loss.
"""

import json
import sys

BETS = (0.1, 0.2, 0.35, 0.5, 0.7, 0.9)  # as a share of the largest bet allowed


class Sentinel:
    def __init__(self, limit, every):
        if not 0 < limit < 1 or every < 1:
            raise ValueError("invalid_request")
        # with a loss of 0 the factor is 1 - share: always positive
        self.limit, self.every = limit, every
        self.bets, self.sums = [b / limit for b in BETS], [0.0] * len(BETS)

    def see(self, loss):
        if not 0 <= loss <= 1:
            raise ValueError("losses_between_0_and_1")
        self.sums = [
            min(1e300, (m + 1) * (1 + s * (loss - self.limit)))
            for m, s in zip(self.sums, self.bets)
        ]
        return self.value() >= self.every

    def value(self):
        return sum(self.sums) / len(self.sums)


def run(payload):
    guard, path, alarms = Sentinel(payload["limit"], payload["every"]), [], []
    for t, loss in enumerate(payload["losses"], 1):
        rung = guard.see(loss)
        path.append(min(1.0, guard.value() / payload["every"]))
        if rung:
            alarms.append(t)
            guard = Sentinel(payload["limit"], payload["every"])
    return {
        "alarms": alarms,
        "first_alarm": alarms[0] if alarms else None,
        "path": path,
        "units": len(path),
        "assumptions": [
            "losses_seen_in_order",
            "audited_units_chosen_without_looking_at_their_loss",
            "a_false_alarm_is_expected_at_most_once_every_so_many_units",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
