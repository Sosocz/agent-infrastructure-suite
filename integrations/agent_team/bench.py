"""Measure the team channel with separate OS processes against a running API.

    python -m integrations.agent_team.bench --api http://127.0.0.1:8790 --out .local/agent-team-bench

Provisions a throw-away team (never the real one), then measures:
- conflicts avoided: N processes reserve overlapping path sets at the same instant; a conflict
  avoided is a refused reservation that would otherwise have edited a path held by another;
  correctness = no path ever has two live holders (checked from the server's view);
- message delay: send -> first appearance in the recipient's inbox, with the recipient polling
  every `--poll` seconds (what a hook or a channel push loop does); also the raw request time;
- hand-offs: an agent claims, releases to a named teammate, who claims with a higher epoch; the
  former owner's late submit must be refused.
These are scripted processes, not language-model agents: the figures bound the channel, not the
team's behaviour.
"""

import argparse
import json
import multiprocessing as mp
import os
import statistics
import subprocess
import sys
import time
import uuid
from pathlib import Path

from ais_client import APIError

from integrations.agent_team.provision import provision
from integrations.agent_team.team import Team, TeamError

NAMES = ("a1", "a2", "a3", "a4", "a5", "a6")
RUN = Path(__file__).with_name("run.py")


def _ms(values, q):
    values = sorted(values)
    return round(values[int(q * (len(values) - 1))] * 1000, 1)


def _hook(config, event):
    started = time.perf_counter()
    done = subprocess.run(
        [sys.executable, str(RUN), "hook"],
        input=json.dumps(event),
        env=os.environ | {"AIS_TEAM_CONFIG": config},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return time.perf_counter() - started, json.loads(done.stdout) if done.stdout else None


def hooks(configs, count):
    """Wall time of the hook command as a client runs it (new process each time)."""
    sender, receiver = Team(configs[0]), Team(configs[1])
    prompt, guard, chars = [], [], []
    for i in range(count):
        sender.send(f"hook-{i}", to=receiver.name, journal=False)
        took, out = _hook(configs[1], {"hook_event_name": "UserPromptSubmit"})
        prompt.append(took)
        chars.append(len(out["hookSpecificOutput"]["additionalContext"]))
        edit = {
            "hook_event_name": "PreToolUse",
            "cwd": str(Path.cwd()),
            "tool_name": "Edit",
            "tool_input": {"file_path": str(Path.cwd() / "bench" / "free.py")},
        }
        guard.append(_hook(configs[1], edit)[0])
    receiver.ack(receiver.inbox()["messages"][-1]["seq"])
    return {
        "runs": count,
        "user_prompt_hook_ms_median": _ms(prompt, 0.5),
        "user_prompt_hook_ms_p95": _ms(prompt, 0.95),
        "pre_tool_use_guard_ms_median": _ms(guard, 0.5),
        "pre_tool_use_guard_ms_p95": _ms(guard, 0.95),
        "context_chars_per_new_message_median": sorted(chars)[len(chars) // 2],
    }


def _reserver(config, paths, start, out):
    team = Team(config)
    start.wait()
    t0 = time.perf_counter()
    try:
        team.reserve(paths, minutes=1)
        out.put((team.name, "held", time.perf_counter() - t0))
    except TeamError:
        out.put((team.name, "refused", time.perf_counter() - t0))


def conflicts(configs, rounds):
    refused = held = 0
    double = 0
    durations = []
    for r in range(rounds):
        shared = f"bench/{r}/shared.py"
        start, out = mp.Barrier(len(configs)), mp.Queue()
        procs = [
            mp.Process(target=_reserver, args=(c, [shared, f"bench/{r}/{i}.py"], start, out))
            for i, c in enumerate(configs)
        ]
        for p in procs:
            p.start()
        for p in procs:
            p.join()
        results = [out.get() for _ in procs]
        held += sum(1 for _, s, _ in results if s == "held")
        refused += sum(1 for _, s, _ in results if s == "refused")
        durations += [d for _, _, d in results]
        live = Team(configs[0]).reservations()["reservations"]
        owners = {}
        for res in live:
            owners.setdefault(res["resource"], set()).add(res["owner"])
        double += sum(1 for o in owners.values() if len(o) > 1)
        # Each round: exactly one holder of the shared path, and the losers hold nothing.
        winners = [n for n, s, _ in results if s == "held"]
        assert len(winners) == 1, results
        mine = {x["resource"] for x in live if x["resource"].startswith(f"bench/{r}/")}
        assert len(mine) == 2, mine
    return {
        "rounds": rounds,
        "processes_per_round": len(configs),
        "reservations_granted": held,
        "reservations_refused": refused,
        "paths_with_two_live_holders": double,
        "reserve_request_ms_median": round(statistics.median(durations) * 1000, 1),
    }


def _receiver(config, sender_id, count, poll, out):
    team = Team(config)
    seen = set()
    deadline = time.time() + 60
    while len(seen) < count and time.time() < deadline:
        for m in team.inbox()["messages"]:
            if m["sender"] == sender_id and m["text"] not in seen:
                seen.add(m["text"])
                out.put((m["text"], time.time()))
                team.ack(m["seq"])
        time.sleep(poll)


def messages(configs, count, poll):
    sender, receiver = Team(configs[0]), Team(configs[1])
    out = mp.Queue()
    proc = mp.Process(target=_receiver, args=(configs[1], sender.me, count, poll, out))
    proc.start()
    time.sleep(1)
    sent, request = {}, []
    for i in range(count):
        text = f"bench-{i}-{uuid.uuid4().hex[:6]}"
        t0 = time.time()
        sender.send(text, to=receiver.name, journal=False)
        request.append(time.time() - t0)
        sent[text] = t0
        time.sleep(poll * 0.37)  # desynchronise sends from the poll period
    received = {}
    while len(received) < count:
        text, at = out.get(timeout=90)
        received[text] = at
    proc.join()
    delays = sorted(received[t] - sent[t] for t in sent)
    return {
        "messages": count,
        "delivered": len(received),
        "poll_seconds": poll,
        "send_request_ms_median": round(statistics.median(request) * 1000, 1),
        "delivery_ms_median": round(statistics.median(delays) * 1000, 1),
        "delivery_ms_p95": round(delays[int(0.95 * (len(delays) - 1))] * 1000, 1),
        "delivery_ms_max": round(delays[-1] * 1000, 1),
    }


def handoffs(configs, count):
    owner_cfg = configs[0]
    manager = Team(owner_cfg)
    ok = fenced = 0
    for i in range(count):
        old, new = Team(configs[1 + i % 2]), Team(configs[2 - i % 2])
        task = f"bench-{i}"
        manager.add_task(task, f"bench task {i}")
        first = old.claim(task)
        stale = dict(old._state()["claims"][task])
        old.release_task(task, to=new.name, note="usage limit")
        second = new.claim(task)
        try:
            old.client().sync(
                "submit_result",
                request_id=uuid.uuid4().hex,
                workspace=old.workspace,
                task=task,
                result_sha256="0" * 64,
                **stale,
            )
        except APIError as exc:
            fenced += exc.code in ("stale_version", "lease_lost")  # epoch fence
        new.submit(task, "done")
        ok += second["epoch"] == first["epoch"] + 1
    return {"handoffs": count, "taken_over_with_new_epoch": ok, "stale_submits_refused": fenced}


def main():
    cli = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    cli.add_argument("--api", required=True, help="API measured (written into the configs)")
    cli.add_argument("--provision-api", help="API used to create accounts (development mode)")
    cli.add_argument("--hooks", type=int, default=20)
    cli.add_argument("--out", required=True)
    cli.add_argument("--rounds", type=int, default=20)
    cli.add_argument("--messages", type=int, default=30)
    cli.add_argument("--poll", type=float, default=1.0)
    cli.add_argument("--handoffs", type=int, default=20)
    args = cli.parse_args()
    out = Path(args.out)
    provision(
        args.provision_api or args.api,
        list(NAMES),
        out,
        domain=uuid.uuid4().hex[:12] + ".invalid",
        roles=("agent",),
        public_api=args.api,
    )
    configs = [str(out / f"{n}.json") for n in NAMES]
    report = {
        "conflicts": conflicts(configs, args.rounds),
        "messages": messages(configs, args.messages, args.poll),
        "handoffs": handoffs(configs, args.handoffs),
        "hooks": hooks(configs, args.hooks),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
