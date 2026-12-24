"""Test K of s6/PROTOCOLE.md: which promises does each server break in silence? Reads recorded answers, no model needed."""

import json
import sys

from common import HERE, engine

sys.path.insert(0, str(HERE / "s6"))
from settings import CASES

E = engine("promises")
SERVERS = ("llama.cpp", "ollama", "vllm")
CALLS = {"tool_choice required", "tool_choice none", "tool_choice one function", "tool_choice allowed_tools", "parallel_tool_calls false"}  # fmt: skip
SETTING = {"response_format json_object": "response_format", "strict tool arguments": "strict", "parallel_tool_calls false": "parallel_tool_calls", "logprobs": "top_logprobs"}  # fmt: skip


def by_hand(name, answer):
    try:
        return bool(CASES[name][1](answer))
    except (KeyError, IndexError, TypeError, ValueError):
        return False


def target(name):
    return "response_format" if name.startswith("schema ") else "tool_choice" if name.startswith("tool_choice") else SETTING.get(name, name)  # fmt: skip


def judge(row, body):
    """True kept, False broken, None cannot tell; `body` holds the rule, even for the control."""
    r = E.run({"request": body, "response": row["answer"]})
    name = target(row["setting"])
    if any(b["setting"] in {name, "logprobs" if name == "top_logprobs" else name} for b in r["broken"]):  # fmt: skip
        return False
    return True if name in r["kept"] else None


def read(server):
    data = json.loads((HERE / f"data/s6-promises-{server}.json").read_text("utf-8"))
    rows = data["rows"]
    plain = [r for r in rows if r["setting"] not in ("made_up_setting", "seed, asked one at a time")]  # fmt: skip
    names = list(dict.fromkeys(r["setting"] for r in plain))
    out, agree, differ, cut, alarms = [], 0, [], 0, []
    for name in names:
        mine = [r for r in plain if r["setting"] == name]
        body = next(r["request"] for r in mine if r["arm"] == "rule")
        arms = {}
        for arm in ("rule", "control"):
            got = [r for r in mine if r["arm"] == arm]
            fine = [r for r in got if r["http"] == 200]
            seen = [judge(r, body) for r in fine]
            arms[arm] = {"refused": len(got) - len(fine), "kept": seen.count(True), "broken": seen.count(False), "cannot_tell": seen.count(None)}  # fmt: skip
            if name in CASES:
                for r, s in zip(fine, seen, strict=True):
                    cut += s is None
                    if s is not None:
                        ok = by_hand(name, r["answer"])
                        agree += ok == s
                        if ok != s:
                            differ.append([name, arm, s, r["answer"]["choices"][0]["message"]])
            if arm == "control":  # judged on its own request, which holds no rule but a type
                for r in fine:
                    own = E.run({"request": r["request"], "response": r["answer"]})["broken"]
                    alarms += [[name, b] for b in own]
        rule, control = arms["rule"], arms["control"]
        verdict = (
            "ignored in silence" if rule["broken"]
            else "refused" if rule["refused"]
            else "applied" if rule["kept"] and control["broken"]
            else "undecided"
        )  # fmt: skip
        row = {"setting": name, "verdict": verdict, "promised_by_openai": name not in data["not_promised_by_openai"], **{f"{a}_{k}": v for a, d in arms.items() for k, v in d.items()}}  # fmt: skip
        bad = next((r for r in mine if r["arm"] == "rule" and r["http"] == 200 and judge(r, body) is False), None) or next((r for r in mine if r["http"] != 200), None)  # fmt: skip
        if bad:
            a = bad["answer"]
            row["example"] = (a if isinstance(a, str) else json.dumps(a["choices"][0]["message"], ensure_ascii=False))[:220]  # fmt: skip
        out.append(row)
    same = [r["answer"]["choices"][0]["message"].get("content") for r in rows if r["setting"] == "seed, asked one at a time" and r["http"] == 200]  # fmt: skip
    out.append({"setting": "seed, asked one at a time", "verdict": "applied" if len(set(same)) == 1 else "ignored in silence", "promised_by_openai": False})  # fmt: skip
    made_up = next(r["http"] for r in rows if r["setting"] == "made_up_setting")
    count = lambda v: sum(r["verdict"] == v for r in out)
    lost = [r["setting"] for r in out if r["verdict"] == "ignored in silence" and r["promised_by_openai"]]  # fmt: skip
    return {
        "version": data["version"], "model": data["model"], "settings": len(out), "made_up_setting_http": made_up,
        "applied": count("applied"), "refused": count("refused"), "ignored": count("ignored in silence"), "undecided": count("undecided"),
        "ignored_and_promised": len(lost), "which": lost, "rows": out,
        "engine": {"agrees": agree, "differs": len(differ), "examples": differ[:6], "cannot_tell": cut, "alarms_without_a_rule": len(alarms), "alarm_examples": alarms[:6]},
    }  # fmt: skip


def main():
    found = {s: read(s) for s in SERVERS if (HERE / f"data/s6-promises-{s}.json").exists()}
    second = read("llama.cpp-granite")
    table = {}
    for s, d in found.items():
        for r in d["rows"]:
            table.setdefault(r["setting"], {"promised": r["promised_by_openai"]})[s] = r["verdict"]
    traps = [n for n, t in table.items() if t["promised"] and {"applied", "ignored in silence"} <= {t.get(s) for s in SERVERS}]  # fmt: skip
    out = {
        "data": "real", "source": "three free servers on this computer, 24 December 2026", "servers": found, "table": table,
        "kept_here_broken_there": {"settings": len(traps), "which": traps},
        "second_model": second,
        "by_server": {n: {k: x[k] for k in ("applied", "refused", "ignored", "undecided")} for n, x in (("llama.cpp, Gemma", found["llama.cpp"]), ("llama.cpp, Granite", second), ("Ollama, Gemma", found["ollama"]), ("vLLM, Qwen3", found.get("vllm"))) if x},
        "named_tool": {n: next({"broken": r["rule_broken"], "times": r["rule_broken"] + r["rule_kept"]} for r in x["rows"] if r["setting"] == "tool_choice one function") for n, x in (("gemma", found["llama.cpp"]), ("granite", second))},
        "same_server_other_model": [r["setting"] for r, g in zip(found["llama.cpp"]["rows"], second["rows"], strict=True) if r["promised_by_openai"] and {r["verdict"], g["verdict"]} == {"applied", "ignored in silence"}],
        "K1": {"holds": all(found.get(s, {"ignored_and_promised": 0})["ignored_and_promised"] >= 3 for s in SERVERS[1:])},
        "K2": {"holds": len(traps) >= 3},
        "K3": {"holds": len(found) == 3 and all(d["made_up_setting_http"] == 200 for d in found.values())},
        "K4": {"answers": sum(d["engine"]["agrees"] + d["engine"]["differs"] for d in found.values()), "differs": sum(d["engine"]["differs"] for d in found.values()), "differs_only_on": sorted({x[3]["content"].split('"')[3] for d in found.values() for x in d["engine"]["examples"]}), "alarms_without_a_rule": sum(d["engine"]["alarms_without_a_rule"] for d in found.values()), "first_version_differed": 0,
               "note": "The first engine agreed with every hand-written test, and both were wrong on the year 0000, which RFC 3339 allows. The engine was corrected after reading the answers; the tests were left as they were."},
    }  # fmt: skip
    (HERE / "results/s6_promises.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")  # fmt: skip
    for n, t in table.items():
        print(f"{n:30}", *(f"{t.get(s, '-'):20}" for s in SERVERS), "" if t["promised"] else "(not promised)")  # fmt: skip
    for s, d in found.items():
        print(s, {k: v for k, v in d.items() if k != "rows"})
    print(
        "granite", {k: v for k, v in second.items() if k != "rows"}, out["same_server_other_model"]
    )
    print(out["kept_here_broken_there"], {k: out[k] for k in ("K1", "K2", "K3", "K4")})


if __name__ == "__main__":
    main()
