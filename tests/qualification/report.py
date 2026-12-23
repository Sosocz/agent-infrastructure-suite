"""Summarize the files written by replay_isolation.py.

    python -m tests.qualification.report replay.jsonl.* > isolation.json

Exit code 1 when a stranger succeeded on an addressed resource, or an anonymous caller got data.
Repeated values in listings are printed for a human reading: constants also repeat between customers.
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

# These routes authenticate with their body: a header changes nothing.
PUBLIC = {f"POST /account/{name}" for name in ("signup", "login", "verify-email")}
ROLES = ("manager", "agent", "observer", "reviewer", "reader")


def main(paths):
    rows = [
        json.loads(line)
        for path in paths
        for line in Path(path).read_text(encoding="utf-8").splitlines()
    ]
    anonymous, foreign = Counter(), Counter()
    opened, repeated, errors, roles = Counter(), Counter(), Counter(), defaultdict(set)
    for row in rows:
        who, status, route = row["who"], row["status"], row["route"]
        if who == "anonymous":
            anonymous[status] += 1
            if status < 300 and route not in PUBLIC:
                opened[f"anonymous {route}"] += 1
        elif who == "foreign":
            foreign[status] += 1
            if status < 300 and "{" in route:
                opened[f"foreign {route} -> {row['detail'][:120]}"] += 1
            if row["leaked"]:
                repeated[f"{route}: {row['leaked'][0][:60]}"] += 1
        elif who == "role" and status != 403:
            roles[route].add(row["as_"])
        if status >= 500 and who != "sample":
            errors[f"{who} {route}: {row['detail'][-120:]}"] += 1
    matrix = Counter(" ".join(r for r in ROLES if r in roles[k]) or "none" for k in roles)
    json.dump(
        {
            "routes": len({row["route"] for row in rows}),
            "anonymous_status": dict(anonymous),
            "foreign_status": dict(foreign),
            "opened_to_a_stranger": dict(opened),
            "values_seen_by_both": dict(repeated.most_common(60)),
            "server_errors_during_replay": dict(errors),
            "roles_not_refused": {k: v for k, v in matrix.most_common()},
            "roles_by_route": {k: sorted(v, key=ROLES.index) for k, v in sorted(roles.items())},
        },
        sys.stdout,
        indent=1,
    )
    return bool(opened)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
