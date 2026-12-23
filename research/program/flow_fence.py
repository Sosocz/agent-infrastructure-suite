"""Model checker: revocation across a Flow partition boundary under network partition (T88, Claude).

Level 2 (flow-distributed.md, Codex3's prototype) keeps a central authority and routes each tree
to a shard. Codex3 found the gap: a central lock released on an ambiguous network timeout says
nothing about a request the shard is still processing, so revocation is not linearizable.

Fix, classical (Gray and Cheriton 1989 leases; fencing tokens): the authority grants the shard a
lease (epoch e, valid until central time X). The shard applies an effect only under its current
epoch and while its own clock is below X - margin_s. A revocation bumps the epoch and is DECLARED
complete when the shard acknowledges the new epoch, or when the central clock passes X + margin_c.
Clocks differ by an unknown offset |d| <= skew. Messages are delayed, reordered or lost.

Claim checked here by exhaustive bounded exploration: no effect under a revoked epoch is applied
after the revocation is declared complete, if and only if margin_s + margin_c >= skew (+1 tick
for the discrete clock). The checker also finds the counter-example when the bound is violated,
and the one for "declare on timeout without lease" (Codex3's case).
"""

import argparse
import json
from collections import deque


def explore(skew, margin_s, margin_c, lease=3, horizon=9, use_lease=True):
    """BFS over (time, offset, central, shard, network). Returns (states, counter_example)."""
    # central: (epoch, lease_until, revoking, declared) ; shard: (epoch, until)
    # network: frozenset of in-flight messages ("grant", e, X) | ("fence", e) | ("ack", e)
    starts = []
    for d in range(-skew, skew + 1):
        central = (0, lease, False, False)
        shard = (0, lease)
        starts.append((0, d, central, shard, frozenset(), ()))
    seen, queue, states = set(), deque(starts), 0
    while queue:
        t, d, central, shard, net, trace = queue.popleft()
        key = (t, d, central, shard, net)
        if key in seen:
            continue
        seen.add(key)
        states += 1
        epoch, until_c, revoking, declared = central
        s_epoch, s_until = shard
        nexts = []
        # Shard applies an effect under its own epoch (a request that may have arrived long ago).
        allowed = (t + d < s_until - margin_s) if use_lease else True
        if allowed and declared and s_epoch < epoch:
            return states, [
                *trace,
                f"t={t} d={d}: shard applies under revoked epoch {s_epoch} after declaration",
            ]
        # Central revokes once.
        if not revoking:
            nexts.append(
                (
                    (epoch + 1, until_c, True, False),
                    shard,
                    net | {("fence", epoch + 1)},
                    f"t={t}: revoke -> epoch {epoch + 1}",
                )
            )
        # Central renews the current epoch's lease (never for a revoked epoch).
        if not revoking:
            x = t + lease
            nexts.append(
                (
                    (epoch, x, revoking, declared),
                    shard,
                    net | {("grant", epoch, x)},
                    f"t={t}: grant e{epoch} until {x}",
                )
            )
        # Central declares completion by timeout.
        if revoking and not declared:
            if use_lease:
                if t >= until_c + margin_c:
                    nexts.append(
                        (
                            (epoch, until_c, True, True),
                            shard,
                            net,
                            f"t={t}: declared by lease expiry",
                        )
                    )
            else:
                nexts.append(
                    (
                        (epoch, until_c, True, True),
                        shard,
                        net,
                        f"t={t}: declared on timeout (no lease)",
                    )
                )
        # Network: deliver or lose any message.
        for m in net:
            rest = net - {m}
            nexts.append((central, shard, rest, f"t={t}: lose {m}"))
            if m[0] == "fence" and m[1] > s_epoch:
                nexts.append(
                    (
                        central,
                        (m[1], s_until),
                        rest | {("ack", m[1])},
                        f"t={t}: shard fenced to e{m[1]}",
                    )
                )
            elif m[0] == "grant" and m[1] == s_epoch:
                nexts.append(
                    (
                        central,
                        (s_epoch, max(s_until, m[2])),
                        rest,
                        f"t={t}: shard lease until {m[2]}",
                    )
                )
            elif m[0] == "ack" and m[1] == epoch and revoking and not declared:
                nexts.append(((epoch, until_c, True, True), shard, rest, f"t={t}: declared by ack"))
        # Time passes.
        if t < horizon:
            nexts.append((central, shard, net, f"t={t}: tick"))
        for c2, s2, n2, label in nexts:
            t2 = t + 1 if label.endswith("tick") else t
            queue.append((t2, d, c2, s2, n2, trace + (label,)))
    return states, None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output")
    args = parser.parse_args()
    rows = []
    for skew in (0, 1, 2):
        for margin_s in range(3):
            for margin_c in range(3):
                states, bad = explore(skew, margin_s, margin_c)
                rows.append(
                    {
                        "skew": skew,
                        "margin_shard": margin_s,
                        "margin_central": margin_c,
                        "states": states,
                        "safe": bad is None,
                        "predicted_safe": margin_s + margin_c >= skew,
                        "counter_example": bad,
                    }
                )
    states, bad = explore(1, 2, 2, use_lease=False)
    out = {
        "rows": rows,
        "bound_matches_everywhere": all(r["safe"] == r["predicted_safe"] for r in rows),
        "no_lease_declare_on_timeout": {
            "states": states,
            "safe": bad is None,
            "counter_example": bad,
        },
    }
    text = json.dumps(out, indent=1)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(
        json.dumps(
            {k: v for k, v in out.items() if k != "rows"}
            | {
                "rows": [
                    (
                        r["skew"],
                        r["margin_shard"],
                        r["margin_central"],
                        r["states"],
                        r["safe"],
                        r["predicted_safe"],
                    )
                    for r in rows
                ]
            }
        )
    )


if __name__ == "__main__":
    main()
