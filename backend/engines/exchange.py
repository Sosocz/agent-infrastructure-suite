"""Top trading cycles for one exclusive lease per participant, in strict preference order.

Unlisted items rank below keeping the current lease. A self-cycle is a refusal to
exchange. Every round removes at least one cycle in a finite functional graph.
The graph is advisory, never the source of a permission or evidence of settlement.
"""


def trading_cycles(offers):
    """Return canonical cycles, each participant receiving the next participant's lease."""
    owner = {offer["resource"]: actor for actor, offer in offers.items()}
    if len(owner) != len(offers):
        raise ValueError("duplicate_endowment")
    remaining = set(offers)
    order = sorted(offers)
    cycles = []
    while remaining:
        target = {
            actor: next(
                (owner[name] for name in offers[actor]["wants"] if owner.get(name) in remaining),
                actor,
            )
            for actor in remaining
        }
        seen = set()
        for start in order:
            if start not in remaining or start in seen:
                continue
            path = []
            at = {}
            node = start
            while node not in seen:
                at[node] = len(path)
                path.append(node)
                seen.add(node)
                node = target[node]
            if node in at:
                ring = path[at[node] :]
                remaining.difference_update(ring)
                if len(ring) > 1:
                    k = ring.index(min(ring))
                    cycles.append(ring[k:] + ring[:k])
    return cycles
