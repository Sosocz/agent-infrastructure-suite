"""Which episodes can be deleted without changing any answer? A rule for one declared family of questions.

Episodes are pairs (x, side) in order of arrival, side 0 or 1. Declared questions: "which side for x?", now or after any
future episodes. Declared rules: a threshold c and a direction, side = (x > c) or side = (x <= c), constant since an
unknown date. The answer of the full memory is the side given by every rule that fits the longest recent run of
episodes that some rule fits, "unknown" when the fitting rules disagree.

The memory keeps, for each direction, the boundary episodes: the two that can still limit c, now or once older ones have
been dropped by a change of rule. An episode is dead for a direction when a later one limits c at least as much, or when
a later one contradicts it. Dropping dead episodes changes no answer, now or later: test_s3.py checks it by enumeration.

Outside the declared family nothing is promised: "how many episodes?" already needs what was deleted.
"""

import json
import sys


def limits(x, side, up):
    """An episode says c < x ("under") or c >= x ("over") for the given direction."""
    return "under" if bool(side) == up else "over"


def live(episodes):
    """Positions still needed. For each direction: the later episodes only tighten or replace, so keep the staircases."""
    keep = set()
    for up in (True, False):
        under, over = None, None  # tightest limits among later episodes: c < under, c >= over
        for i in range(len(episodes) - 1, -1, -1):
            x, side = episodes[i]
            if limits(x, side, up) == "under":
                if over is not None and x <= over:
                    keep.add(i)  # it marks where this direction stops fitting
                    break
                if under is None or x < under:
                    under = x
                    keep.add(i)
            else:
                if under is not None and x >= under:
                    keep.add(i)
                    break
                if over is None or x > over:
                    over = x
                    keep.add(i)
    return sorted(keep)


def spans(episodes):
    """For each direction: how far back it fits, and its limits on c there."""
    out = []
    for up in (True, False):
        under, over, start = None, None, 0
        for i in range(len(episodes) - 1, -1, -1):
            x, side = episodes[i][:2]
            a, b = under, over
            if limits(x, side, up) == "under":
                a = x if under is None else min(x, under)
            else:
                b = x if over is None else max(x, over)
            if a is not None and b is not None and b >= a:
                start = i + 1
                break
            under, over = a, b
        out.append((up, start, under, over))
    return out


def answer(episodes, dates, x):
    """Side given by the rules that fit the longest recent run. dates: arrival numbers of the episodes."""
    if not episodes:
        return "unknown"
    found = spans(episodes)
    since = lambda start: dates[start - 1] if start else -1
    best, said = min(since(s) for _, s, _, _ in found), set()
    for up, start, under, over in found:
        if since(start) > best:
            continue
        if under is None or x < under:  # some c >= x still fits
            said.add(0 if up else 1)
        if over is None or x > over:
            said.add(1 if up else 0)
    return said.pop() if len(said) == 1 else "unknown"


def run(payload):
    episodes = [tuple(e) for e in payload["episodes"]]
    if not episodes or any(len(e) != 2 or e[1] not in (0, 1) for e in episodes):
        raise ValueError("invalid_request")
    kept = live(episodes)
    small = [episodes[i] for i in kept]
    full = [answer(episodes, list(range(len(episodes))), x) for x in payload["ask"]]
    return {
        "keep": kept,
        "delete": [i for i in range(len(episodes)) if i not in set(kept)],
        "share_kept": len(kept) / len(episodes),
        "answers": full,
        "answers_after_deletion": [answer(small, kept, x) for x in payload["ask"]],
        "assumptions": [
            "only_the_declared_questions_will_be_asked",
            "the_rule_is_a_threshold_since_an_unknown_date",
            "no_wrong_label",
        ],
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
