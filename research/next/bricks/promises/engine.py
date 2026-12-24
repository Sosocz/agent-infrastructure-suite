"""Was every setting of the request respected by the answer?

Reads one request and one answer in the "chat completions" format, whoever served it. A setting that is accepted
and then ignored gives no error: the answer is the only witness. What one answer cannot show is said, never guessed.
"""

import json
import re
import sys
from datetime import date, datetime, time
from decimal import Decimal
from fractions import Fraction
from ipaddress import IPv4Address, IPv6Address
from math import isinf
from urllib.parse import unquote
from uuid import UUID

# Fields of the format whose effect cannot be read in a single answer.
UNSEEN = {
    "temperature", "top_p", "seed", "frequency_penalty", "presence_penalty", "logit_bias", "reasoning_effort", "verbosity",
    "service_tier", "store", "metadata", "user", "safety_identifier", "prompt_cache_key", "prompt_cache_retention", "prediction",
    "web_search_options", "modalities", "audio",
}  # fmt: skip
SEEN = {"max_tokens", "max_completion_tokens", "stop", "n", "logprobs", "top_logprobs", "response_format", "tools", "tool_choice", "parallel_tool_calls"}  # fmt: skip
PLAIN = {"model", "messages", "stream", "stream_options"}
BEYOND = {"uniqueItems", "minProperties", "maxProperties", "not"}  # read by this engine, not promised by OpenAI in strict mode  # fmt: skip
SAYS_NOTHING = {"title", "description", "default", "examples", "$defs", "definitions", "$schema", "$id", "$comment", "deprecated", "readOnly", "writeOnly", "format"}  # fmt: skip
CHECKED = {
    "type", "enum", "const", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength",
    "pattern", "items", "minItems", "maxItems", "uniqueItems", "properties", "required", "additionalProperties", "minProperties",
    "maxProperties", "anyOf", "oneOf", "allOf", "not", "$ref",
}  # fmt: skip


def parses(reader):
    def ok(text):
        try:
            return bool(reader(text)) or True
        except ValueError:
            return False

    return ok


LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
DAY, HOUR = r"\d{4}-\d\d-\d\d", r"\d\d:\d\d:\d\d(\.\d+)?([Zz]|[+-]([01]\d|2[0-3]):[0-5]\d)"


def moment(shape, reader):
    """RFC 3339. It allows the year 0000 and the second 60, which Python refuses."""

    def ok(s):
        if not re.fullmatch(shape, s, re.ASCII):
            return False
        s = re.sub(r"^0000-", "2000-", s)  # both are leap years
        s = re.sub(r"(:\d\d):60", r"\1:59", s)
        s = re.sub(r"\.\d+", "", s)
        return parses(reader)(s.upper())

    return ok


FORMATS = {
    "date": moment(DAY, date.fromisoformat),
    "time": moment(HOUR, time.fromisoformat),
    "date-time": moment(f"{DAY}[Tt ]{HOUR}", datetime.fromisoformat),
    "duration": lambda s: bool(
        re.fullmatch(r"P(?!$)(\d+W|(\d+Y)?(\d+M)?(\d+D)?(T(?=\d)(\d+H)?(\d+M)?(\d+S)?)?)", s)
    ),
    "email": lambda s: bool(re.fullmatch(r"[^@\s]+@[^@\s]+", s)),
    "hostname": lambda s: len(s) < 254 and bool(re.fullmatch(rf"{LABEL}(\.{LABEL})*", s)),
    "ipv4": parses(IPv4Address),
    "ipv6": parses(IPv6Address),
    "uuid": lambda s: len(s) == 36 and parses(UUID)(s),
}


def decimal(text):
    """The number as written: a float would read 1.00000000000000001 as 1. Beyond 1e±400, a float is enough."""
    d = Decimal(text)
    return d if not d or abs(d.adjusted()) < 400 else float(text)


def no_constant(name):
    raise ValueError(f"{name} is not JSON")


def loads(text):
    return json.loads(text, parse_float=decimal, parse_constant=no_constant)


def exact(x):
    return Decimal(repr(x)) if isinstance(x, float) else x


def is_number(v):
    return isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)


NAMES = {
    "object": lambda v: isinstance(v, dict), "array": lambda v: isinstance(v, list), "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool), "null": lambda v: v is None,
    "number": is_number,
    "integer": lambda v: is_number(v) and (isinf(v) or v == int(v)),
}  # fmt: skip


def same(a, b):
    """JSON equality: true is not 1, and 1.0 is 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return exact(a) == exact(b)


class Reader:
    """Where a value breaks a schema: [path, word]. Words it does not read are collected, never passed over."""

    def __init__(self, root):
        self.root, self.unread = root, set()

    def follow(self, ref):
        if not ref.startswith("#"):
            return None
        node = self.root
        for part in unquote(ref[1:]).split("/")[1:]:
            part = part.replace("~1", "/").replace("~0", "~")
            if isinstance(node, list) and part.isdecimal() and int(part) < len(node):
                node = node[int(part)]
                continue
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
        return node

    def errors(self, v, s, path=""):
        if s is True or s == {}:
            return []
        if s is False:
            return [[path or "/", "false"]]
        out, bad = [], lambda word: out.append([path or "/", word])
        self.unread |= s.keys() - CHECKED - SAYS_NOTHING
        if "$ref" in s:
            target = self.follow(s["$ref"])
            if target is None:
                self.unread.add("$ref")
            else:
                out += self.errors(v, target, path)
        types = s.get("type")
        if types and not any(NAMES[t](v) for t in ([types] if isinstance(types, str) else types)):
            return [*out, [path or "/", "type"]]
        if "enum" in s and not any(same(v, x) for x in s["enum"]):
            bad("enum")
        if "const" in s and not same(v, s["const"]):
            bad("const")
        number = is_number(v)
        x = exact(v)
        size = len(v) if isinstance(v, (str, list, dict)) else None
        for word, applies, broken in (
            ("minimum", number, lambda b: x < exact(b)), ("maximum", number, lambda b: x > exact(b)),
            ("exclusiveMinimum", number, lambda b: x <= exact(b)), ("exclusiveMaximum", number, lambda b: x >= exact(b)),
            ("multipleOf", number and not isinf(v), lambda b: Fraction(str(v)) % Fraction(str(b)) != 0),
            ("minLength", isinstance(v, str), lambda b: size < b), ("maxLength", isinstance(v, str), lambda b: size > b),
            ("pattern", isinstance(v, str), lambda b: not re.search(b, v)),
            ("minItems", isinstance(v, list), lambda b: size < b), ("maxItems", isinstance(v, list), lambda b: size > b),
            ("uniqueItems", isinstance(v, list), lambda b: b and any(same(x, y) for i, x in enumerate(v) for y in v[:i])),
            ("minProperties", isinstance(v, dict), lambda b: size < b), ("maxProperties", isinstance(v, dict), lambda b: size > b),
        ):  # fmt: skip
            if applies and word in s and broken(s[word]):
                bad(word)
        if isinstance(v, str) and "format" in s:
            check = FORMATS.get(s["format"])
            if check is None:
                self.unread.add(f"format {s['format']}")
            elif not check(v):
                bad(f"format {s['format']}")
        if isinstance(v, list) and "items" in s:
            for i, x in enumerate(v):
                out += self.errors(x, s["items"], f"{path}/{i}")
        if isinstance(v, dict):
            out += [[f"{path}/{k}", "required"] for k in s.get("required") or [] if k not in v]
            known, extra = s.get("properties") or {}, s.get("additionalProperties", True)
            for k, x in v.items():
                if k in known:
                    out += self.errors(x, known[k], f"{path}/{k}")
                elif extra is False:
                    out.append([f"{path}/{k}", "additionalProperties"])
                else:
                    out += self.errors(x, extra, f"{path}/{k}")
        for word, right in (("anyOf", lambda n, _: n > 0), ("oneOf", lambda n, _: n == 1), ("allOf", lambda n, all_: n == all_)):  # fmt: skip
            if word in s and not right(sum(not self.errors(v, x, path) for x in s[word]), len(s[word])):  # fmt: skip
                bad(word)
        if "not" in s and not self.errors(v, s["not"], path):
            bad("not")
        return out


def events(raw):
    """The data of each server-sent event: an empty line ends it, and its data may span several lines."""
    data = []
    for line in [*re.split(r"\r\n|\r|\n", raw), ""]:
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        elif not line and data:
            yield "\n".join(data)
            data = []


def assemble(raw):
    """A streamed answer, as the text of its events, put back together. No end seen: the answer counts as cut."""
    answers, usage, error, ended = {}, None, None, False
    for data in events(raw):
        ended = ended or data.strip() == "[DONE]"
        try:
            event = json.loads(data)
        except ValueError:
            continue
        error = event.get("error") or error
        usage = event.get("usage") or usage
        for part in event.get("choices") or []:
            one = answers.setdefault(part.get("index", 0), {"finish_reason": None, "message": {"content": None}, "calls": {}})  # fmt: skip
            delta = part.get("delta") or {}
            one["finish_reason"] = part.get("finish_reason") or one["finish_reason"]
            for k in ("content", "refusal"):
                if delta.get(k) is not None:
                    one["message"][k] = (one["message"].get(k) or "") + delta[k]
            if (part.get("logprobs") or {}).get("content"):
                one.setdefault("logprobs", {"content": []})["content"] += part["logprobs"]["content"]  # fmt: skip
            for c in delta.get("tool_calls") or []:
                call = one["calls"].setdefault(c.get("index", len(one["calls"])), {"type": "function", "function": {"name": "", "arguments": ""}})  # fmt: skip
                told = c.get("function") or {}
                call["function"]["name"] = told.get("name") or call["function"]["name"]
                call["function"]["arguments"] += told.get("arguments") or ""
    if error and not any(a["finish_reason"] for a in answers.values()):
        return {"error": error}
    for one in answers.values():
        calls = one.pop("calls")
        if calls:
            one["message"]["tool_calls"] = [calls[i] for i in sorted(calls)]
    return {"choices": [answers[i] for i in sorted(answers)], "usage": usage, "ended": ended}


def study(request, response, tools_complete=True):
    broken, kept, unsure, unfit = [], [], [], []
    asked = {k: v for k, v in request.items() if v is not None}
    unknown = sorted(asked.keys() - UNSEEN - SEEN - PLAIN)
    choices = response.get("choices") or []

    def rule(setting, ok, seen, **more):
        (kept if ok else broken).append({"setting": setting} | ({} if ok else {"seen": seen} | more))  # fmt: skip

    def shrug(setting, why):
        if {"setting": setting, "why": why} not in unsure:
            unsure.append({"setting": setting, "why": why})

    for k in sorted(asked.keys() & UNSEEN):
        shrug(k, "one answer cannot show it")

    limit = "max_completion_tokens" if "max_completion_tokens" in asked else "max_tokens"
    used = (response.get("usage") or {}).get("completion_tokens")
    if limit in asked:
        if used is None:
            shrug(limit, "the answer gives no token count")
        else:
            most = asked[limit] * asked.get("n", 1)
            if asked[limit] < used <= most:
                shrug(limit, "only the total of all answers is given")
            else:
                rule(limit, used <= most, f"{used} tokens for {most} at most")
    if "n" in asked and len(choices) < asked["n"] and not response.get("ended", True):
        shrug("n", "the answer was cut short")
    elif "n" in asked:
        rule("n", len(choices) == asked["n"], f"{len(choices)} answers for {asked['n']}")

    tools = {t["function"]["name"]: t["function"] for t in asked.get("tools") or [] if t.get("type") == "function"}  # fmt: skip
    form = asked.get("response_format") or {}
    stops = [asked["stop"]] if isinstance(asked.get("stop"), str) else asked.get("stop") or []

    for i, choice in enumerate(choices):
        message, where = choice.get("message") or {}, {"answer": i} if len(choices) > 1 else {}
        content = message.get("content")
        content = content if isinstance(content, str) else ""
        calls = [c["function"] for c in message.get("tool_calls") or [] if "function" in c]
        names = [c.get("name") for c in calls]
        cut = choice.get("finish_reason") in (None, "length", "content_filter") or bool(message.get("refusal"))  # fmt: skip

        if stops:
            found = [s for s in stops if s in content]
            rule("stop", not found, f"{found[0]!r} is in the answer" if found else "", **where)
        if asked.get("logprobs"):
            tokens = (choice.get("logprobs") or {}).get("content") or []
            if tokens or content:
                rule("logprobs", bool(tokens), "none given", **where)
            most = asked.get("top_logprobs")
            if most and tokens:
                fewest = min(len(t.get("top_logprobs") or []) for t in tokens)
                rule("top_logprobs", fewest >= most, f"{fewest} given for {most}", **where)

        choice_ = asked.get("tool_choice")
        if choice_ is not None and tools:
            if choice_ == "none":
                rule("tool_choice", not calls, f"calls {names}", **where)
            elif choice_ != "auto":
                only, must = None, True
                if isinstance(choice_, dict) and choice_.get("type") == "function":
                    only = {choice_["function"]["name"]}
                elif isinstance(choice_, dict) and choice_.get("type") == "allowed_tools":
                    rules = choice_.get("allowed_tools") or choice_
                    only = {t["function"]["name"] for t in rules["tools"]}
                    must = rules.get("mode") == "required"
                if not calls and cut:
                    shrug("tool_choice", "the answer was cut short")
                elif must and not calls:
                    rule("tool_choice", False, "no tool called", **where)
                else:
                    wrong = [n for n in names if only and n not in only]
                    rule("tool_choice", not wrong, f"calls {wrong}, asked for {sorted(only or [])}", **where)  # fmt: skip
        if asked.get("parallel_tool_calls") is False and tools:
            rule("parallel_tool_calls", len(calls) <= 1, f"{len(calls)} calls", **where)

        for call in calls:
            name = call.get("name")
            if name not in tools and not tools_complete:
                shrug("tools", "the tool list given may be partial")
                continue
            rule("tools", name in tools, f"calls {name!r}, which was never offered", **where)
            if name not in tools:
                continue
            schema, told = tools[name].get("parameters") or {}, call.get("arguments") or ""
            if tools[name].get("strict"):
                check("strict", told, schema, cut, rule, shrug, where)
            elif not cut:
                wrong = misfit(told or "{}", schema)
                if wrong:
                    unfit.append({"tool": name, "seen": wrong} | where)

        if form.get("type") in ("json_object", "json_schema") and not calls:
            if form["type"] == "json_object":
                check("response_format", content, {"type": "object"}, cut, rule, shrug, where)
            elif not form["json_schema"].get("strict"):
                shrug("response_format", "a schema promises nothing without strict")
            else:
                check("response_format", content, form["json_schema"]["schema"], cut, rule, shrug, where)  # fmt: skip

    failing = {b["setting"] for b in broken}
    kept = sorted({k["setting"] for k in kept} - failing)
    return {"broken": broken, "kept": kept, "cannot_tell": unsure, "unknown": unknown, "unfit_calls": unfit}  # fmt: skip


def misfit(text, schema):
    """Arguments that break the schema of their own tool. Without `strict` nobody promised otherwise, but the call will fail."""
    try:
        value = loads(text)
    except ValueError:
        return "not JSON"
    errors = Reader(schema).errors(value, schema)
    return f"{errors[0][1]} at {errors[0][0]}" if errors else None


def check(setting, text, schema, cut, rule, shrug, where):
    try:
        value = loads(text)
    except ValueError:
        if cut:
            return shrug(setting, "the answer was cut short")
        return rule(setting, False, "not JSON", **where)
    reader = Reader(schema)
    errors = reader.errors(value, schema)
    if reader.unread:
        shrug(setting, "words not read: " + ", ".join(sorted(reader.unread)))
    if not errors:
        return rule(setting, True, "", **where)
    promised = [e for e in errors if e[1] not in BEYOND]
    path, word = (promised or errors)[0]
    return rule(setting, False, f"{word} at {path}", rules=errors, beyond_openai=not promised, **where)  # fmt: skip


def run(data):
    request, response = data["request"], data["response"]
    if isinstance(response, str):
        response = assemble(response)
    empty = not response.get("error") and not response.get("choices")
    if empty or response.get("error"):
        out = {
            "broken": [],
            "kept": [],
            "cannot_tell": [],
            "unknown": [],
            "unfit_calls": [],
            "refused": not empty,
        }
    else:
        complete = data.get("tools_complete", True)
        if type(complete) is not bool:
            raise ValueError("tools_complete must be true or false")
        out = study(request, response, complete) | {"refused": False}
    out["empty"] = empty
    out["all_kept"] = not out["refused"] and not empty and not out["broken"]
    said = "; ".join(f"{b['setting']}: {b['seen']}" for b in out["broken"])
    out["summary"] = said or (
        "the server refused"
        if out["refused"]
        else "no answer to read"
        if empty
        else "nothing broken"
    )
    return out | {
        "assumptions": [
            "chat completions format, whole or as the text of a stream",
            "a kept promise may be luck: only a request that pushes to break it proves something",
            "the token count is the one the server declares",
            "the tools of the request are all the tools offered, unless tools_complete is false",
        ]
    }


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
