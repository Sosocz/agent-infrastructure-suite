"""Test L of s6/PROTOCOLE.md: the promises engine on real exchanges of agents, recorded by others. Outside judges only.

uv run --no-project --python 3.12 --with duckdb --with jsonschema --with openai python bench_exchanges.py <hub|code|wide>
"""

import copy
import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from common import HERE, engine

E = engine("promises")
JUDGED = {"max_tokens", "max_completion_tokens", "stop", "n", "logprobs", "top_logprobs", "response_format", "tool_choice", "parallel_tool_calls"}  # fmt: skip


def official(raw):
    """The same stream, put back together by OpenAI's own library."""
    from openai.lib.streaming.chat import ChatCompletionStreamState
    from openai.types.chat import ChatCompletionChunk

    state = ChatCompletionStreamState()
    for line in raw.splitlines():
        if line.startswith("data:") and line[5:].strip() not in ("", "[DONE]"):
            event = json.loads(line[5:])
            if "choices" in event:
                state.handle_chunk(ChatCompletionChunk.model_validate(event))
    return json.loads(state.current_completion_snapshot.model_dump_json())


def seen(answer):
    """What the engine relies on, in one shape for both assemblers."""
    out = []
    for c in answer["choices"]:
        m = c["message"]
        calls = [[x["function"]["name"], x["function"]["arguments"]] for x in m.get("tool_calls") or []]  # fmt: skip
        out.append([c.get("finish_reason"), m.get("content") or "", calls])
    return out, (answer.get("usage") or {}).get("completion_tokens")


def plants(request, answer):
    """Our own faults, one at a time, in a real exchange: (name, request, answer, setting that must be named)."""
    choice = answer["choices"][0]
    calls, text = choice["message"].get("tool_calls") or [], choice["message"].get("content") or ""
    used = (answer.get("usage") or {}).get("completion_tokens")
    if calls:
        bad = copy.deepcopy(answer)
        bad["choices"][0]["message"]["tool_calls"][0]["function"]["name"] += "_v2"
        yield "a tool never offered", request, bad, "tools"
        bad = copy.deepcopy(answer)
        bad["choices"][0]["message"]["tool_calls"] = [calls[0], calls[0]]
        yield "a second call", request | {"parallel_tool_calls": False}, bad, "parallel_tool_calls"
        yield "a call after no", request | {"tool_choice": "none"}, answer, "tool_choice"
    if used and used > 1:
        plain = {k: v for k, v in request.items() if k not in ("max_completion_tokens", "max_tokens")}  # fmt: skip
        yield "one token too many", plain | {"max_tokens": used - 1}, answer, "max_tokens"
    if len(text) > 20:
        yield "a stop word left", request | {"stop": [text[10:16]]}, answer, "stop"


def hub(path):
    import duckdb

    for request, response in duckdb.connect().execute(f"select request, response from '{path}'").fetchall():  # fmt: skip
        response = json.loads(response)
        yield json.loads(request), response["raw"] if response.get("stream") else response


def wide(path):
    """Traces in the OpenTelemetry shape. Offered tools are not always recorded: calls are then left out, not blamed."""
    import duckdb

    db = duckdb.connect()
    db.execute("set memory_limit='1500MB'; set threads=1")
    names = ("request.model", "request.max_tokens", "request.stop_sequences", "tool.definitions", "output.messages", "response.finish_reasons", "usage.output_tokens")  # fmt: skip
    wanted = ", ".join(f's.attributes."gen_ai.{n}"' for n in names)
    found = db.execute(f"select {wanted} from (select unnest(spans) s from '{path}')")
    while rows := found.fetchmany(200):
        for model, most, stop, tools, told, ends, used in rows:
            tools = json.loads(tools) if tools else []
            request = {"model": model, "max_tokens": most, "stop": stop, "tools": [{"type": "function", "function": t.get("function") or {k: v for k, v in t.items() if k != "type"}} for t in tools]}  # fmt: skip
            choices = []
            for m, end in zip(json.loads(told or "[]"), ends or [None], strict=False):
                parts = m.get("parts") or []
                calls = [{"type": "function", "function": {"name": p["name"], "arguments": p["arguments"] if isinstance(p.get("arguments"), str) else json.dumps(p.get("arguments"))}} for p in parts if p.get("type") == "tool_call"]  # fmt: skip
                text = "".join(p.get("content") or "" for p in parts if p.get("type") == "text")
                end = {"max_tokens": "length", "tool_call": "tool_calls", "tool_use": "tool_calls", "end_turn": "stop"}.get(end, end)  # fmt: skip
                choices.append({"finish_reason": end, "message": {"content": text, "tool_calls": calls if tools else []}})  # fmt: skip
            yield {k: v for k, v in request.items() if v}, {"choices": choices, "usage": {"completion_tokens": used}}  # fmt: skip


def read(job):
    import jsonschema

    name, path = job
    count, alarms, differ, loose, odd, planted, settings, models = (
        Counter(),
        [],
        [],
        [],
        [],
        Counter(),
        Counter(),
        Counter(),
    )
    for i, (request, response) in enumerate(READERS[name](path)):
        count["answers"] += 1
        models[request.get("model")] += 1
        whole = E.assemble(response) if isinstance(response, str) else response
        r = E.run({"request": request, "response": response})
        where = [path.name, i]
        settings.update(k for k in request if k not in ("messages", "tools", "model"))
        count["refused"] += r["refused"]
        count["something_to_check"] += bool(r["kept"] or r["broken"])
        settings.update(f"kept: {k}" for k in r["kept"])
        alarms += [where + [b] for b in r["broken"]]
        if r["refused"]:
            continue
        count["cut"] += any(c.get("finish_reason") in (None, "length", "content_filter") for c in whole["choices"])  # fmt: skip
        if isinstance(response, str):
            count["streams"] += 1
            try:
                if seen(official(response)) != seen(whole):
                    differ.append([*where, "different"])
            except Exception as e:  # noqa: BLE001  the outside library refused this stream
                differ.append([*where, f"{type(e).__name__}: {str(e)[:120]}"])
        tools = {t["function"]["name"]: t["function"] for t in request.get("tools") or [] if "function" in t}  # fmt: skip
        for c in whole["choices"]:
            for call in c["message"].get("tool_calls") or []:
                tool = tools.get(call["function"]["name"])
                if not tool:
                    continue
                if c.get("finish_reason") not in ("stop", "tool_calls"):
                    continue
                count["calls"] += 1
                mine = E.misfit(call["function"]["arguments"] or "{}", tool.get("parameters") or {})
                try:
                    value = json.loads(call["function"]["arguments"] or "{}")
                except ValueError:
                    count["calls_judged_alike"] += mine == "not JSON"
                    loose.append([*where, tool["name"], "not JSON", c.get("finish_reason")])
                    continue
                bad = next(jsonschema.Draft202012Validator(tool.get("parameters") or {}).iter_errors(value), None)  # fmt: skip
                count["calls_judged_alike"] += bool(bad) == bool(mine)
                if bool(bad) != bool(mine):
                    odd.append(
                        [
                            *where,
                            tool["name"],
                            mine,
                            bad and bad.message[:140],
                            json.dumps(tool.get("parameters"))[:600],
                        ]
                    )
                if bad:
                    loose.append([*where, tool["name"], bad.validator, bad.message[:140]])
        if i % 5 == 0:
            for fault, q, a, must in plants(request, whole):
                found = {b["setting"] for b in E.run({"request": q, "response": a})["broken"]}
                planted[f"{fault}: {'found' if must in found else 'missed'}"] += 1
    return {"count": count, "alarms": alarms, "differ": differ, "loose": loose, "odd": odd, "planted": planted, "settings": settings, "models": models}  # fmt: skip


READERS = {"hub": hub, "code": hub, "wide": wide}


def main():
    name = sys.argv[1]
    files = sorted((HERE / "s6/raw" / name).glob("*.parquet"))
    total = {"count": Counter(), "planted": Counter(), "settings": Counter(), "models": Counter(), "alarms": [], "differ": [], "loose": [], "odd": []}  # fmt: skip
    with ProcessPoolExecutor(4) as pool:
        for part in pool.map(read, [(name, f) for f in files]):
            for k, v in part.items():
                total[k] += v
    kinds = Counter(a[2]["setting"] for a in total["alarms"])
    out = {
        "set": name, "files": len(files), "engine_sha256": hashlib.sha256((HERE / "bricks/promises/engine.py").read_bytes()).hexdigest()[:16],
        **total["count"], "models": dict(total["models"].most_common()), "settings": dict(total["settings"].most_common()), "alarms": len(total["alarms"]), "alarm_kinds": dict(kinds),
        "alarm_list": total["alarms"][:400], "streams_different": len(total["differ"]), "different_list": total["differ"][:60],
        "planted": dict(sorted(total["planted"].items())), "loose_arguments": len(total["loose"]),
        "loose_kinds": dict(Counter(x[3] for x in total["loose"]).most_common()), "loose_list": total["loose"][:200], "odd_calls": len(total["odd"]), "odd_list": total["odd"][:60],
    }  # fmt: skip
    (HERE / f"s6/raw/exchanges-{name}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")  # fmt: skip
    print(json.dumps({k: v for k, v in out.items() if not k.endswith("_list")}, indent=1))


if __name__ == "__main__":
    main()
