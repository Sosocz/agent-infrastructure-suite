"""One tool, every AI: what each provider refuses or silently ignores in a tool schema, and a schema all of them enforce.

Claude, GPT and Gemini constrain tool inputs with three different subsets of JSON Schema. Three outcomes for a keyword:
`refused` (the request fails), `ignored` (accepted, never enforced: the dangerous one), `unstated` (the documentation
does not say). Rules read on 24 December 2026 in the official pages listed in SOURCES. They will change: see `read_on`.

`rewrite` gives one schema inside the common part. What it cannot say leaves the schema:
- an optional field becomes required and may be null, null meaning absent;
- an object with free keys becomes a list of {key, value};
- an object about which nothing is said becomes a text holding JSON;
- free keys beside named ones go into one more field, `_more`;
- a union whose branches had to change says which branch it uses: {case, value};
- a rule that names fields without saying "object" is read as an object, and listed in `assumed`;
- bounds, lengths, patterns, uniqueness, exclusive unions are listed in `check_yourself` and repeated in the description.
`decode` undoes this on the answer of the model, then `errors` checks it against the ORIGINAL schema. The rewritten schema
is a help for the model. The guarantee comes from that last check.
"""

import json
import re
import sys
from fractions import Fraction

READ_ON = "2026-12-24"
SOURCES = {
    "claude": "https://platform.claude.com/docs/en/build-with-claude/structured-outputs/schema-rules",
    "openai": "https://developers.openai.com/api/docs/guides/structured-outputs#supported-schemas",
    "gemini": "https://ai.google.dev/gemini-api/docs/structured-output#json-schema-support",
}
NUMBERS = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"}
LENGTHS = {"minLength", "maxLength"}
COUNTS = {"minProperties", "maxProperties"}
CHOICES = {"if", "then", "else", "dependentRequired", "dependentSchemas"}
RARE = {
    "patternProperties",
    "propertyNames",
    "contentEncoding",
    "contentMediaType",
    "unevaluatedProperties",
}
CONTAINS = {"contains", "minContains", "maxContains"}
RULES = {  # provider -> outcome -> keywords, wherever they stand. Cases that depend on the place are in `inspect`.
    "claude": {"refused": NUMBERS | COUNTS | CHOICES | CONTAINS | {"oneOf", "not", "maxItems", "uniqueItems", "patternProperties"}, "ignored": LENGTHS, "unstated": RARE - {"patternProperties"}},
    "openai": {"refused": CHOICES | {"oneOf", "allOf", "not", "uniqueItems"}, "ignored": set(), "unstated": COUNTS | CONTAINS | RARE},
    "gemini": {"refused": set(), "ignored": LENGTHS | COUNTS | CONTAINS | {"uniqueItems", "allOf"}, "unstated": CHOICES | RARE | {"not", "pattern", "const", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"}},
}  # fmt: skip
SHARED_FORMATS = {"date-time", "date", "time"}
KEPT = {"type", "properties", "required", "additionalProperties", "items", "enum", "anyOf", "description", "title", "format"}  # fmt: skip


class NotPortable(ValueError):
    pass


def children(node):
    """(path step, sub-schema) for every sub-schema of a node."""
    for name, s in (node.get("properties") or {}).items():
        yield f"/{name}", s
    if isinstance(node.get("items"), dict):
        yield "/*", node["items"]
    if isinstance(node.get("additionalProperties"), dict):
        yield "/{key}", node["additionalProperties"]
    for k in ("anyOf", "oneOf", "allOf"):
        for i, s in enumerate(node.get(k) or []):
            yield f"/{k}[{i}]", s


def types(node):
    t = node.get("type")
    return t if isinstance(t, list) else [t] if t else []


def is_object(node):
    return "object" in types(node) or (not types(node) and "properties" in node)


def resolve(node, root, seen=()):
    """References replaced by what they name. A schema that contains itself has no portable form."""
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        ref = node["$ref"]
        found = re.fullmatch(r"#/(\$defs|definitions)/([^/]+)", ref)
        if ref in seen:
            raise NotPortable("the schema contains itself")
        if not found or found[2] not in root.get(found[1], {}):
            raise NotPortable("reference outside the schema")
        rest = {k: v for k, v in node.items() if k != "$ref"}
        return resolve(root[found[1]][found[2]], root, (*seen, ref)) | rest
    out = {k: v for k, v in node.items() if k not in ("$defs", "definitions", "$schema", "$id")}
    if "properties" in out:
        out["properties"] = {k: resolve(v, root, seen) for k, v in out["properties"].items()}
    for k in ("items", "additionalProperties", "not"):
        if isinstance(out.get(k), dict):
            out[k] = resolve(out[k], root, seen)
    for k in ("anyOf", "oneOf", "allOf"):
        if k in out:
            out[k] = [resolve(s, root, seen) for s in out[k]]
    return out


def tidy(node, path="", assumed=None):
    """The same rules with every kind written down. What the author left implicit is listed in `assumed`."""
    assumed = [] if assumed is None else assumed
    if node is True:
        return {}
    if not isinstance(node, dict):
        raise NotPortable("a field that accepts nothing")
    node = dict(node)
    if len(types(node)) == 1:
        node["type"] = types(node)[0]
    if not types(node) and not node.get("properties"):
        node.pop("properties", None)
    if not types(node) and not node.keys() & {"enum", "const"}:
        word = (
            "object"
            if node.get("properties")
            else "array"
            if isinstance(node.get("items"), dict)
            else None
        )
        if word:
            node["type"] = word
            assumed.append([path or "/", word])
    if (
        len(types(node)) > 1
        and {"object", "array"} & set(types(node))
        and not node.keys() & {"anyOf", "oneOf"}
    ):
        return {"anyOf": [tidy(node | {"type": t}, path, assumed) for t in types(node)]}
    if "properties" in node:
        node["properties"] = {
            k: tidy(s, f"{path}/{k}", assumed) for k, s in node["properties"].items()
        }
    if isinstance(node.get("items"), list):
        raise NotPortable("a list with a fixed order of kinds")
    if node.get("items") is True:
        node.pop("items")
    if node.get("items") is False:
        raise NotPortable("a list that accepts nothing")
    if isinstance(node.get("items"), dict):
        node["items"] = tidy(node["items"], path + "/*", assumed)
    if isinstance(node.get("additionalProperties"), dict):
        node["additionalProperties"] = tidy(node["additionalProperties"], path + "/{key}", assumed)
    for k in ("anyOf", "oneOf", "allOf"):
        if k in node:
            node[k] = [tidy(s, f"{path}/{k}[{i}]", assumed) for i, s in enumerate(node[k])]
    if isinstance(node.get("not"), bool):
        raise NotPortable("a rule that is always true or always false")
    return node


def inspect(schema):
    """Per provider, what is refused, ignored or not documented: [path, keyword]."""
    found = {p: {"refused": [], "ignored": [], "unstated": []} for p in RULES}

    def add(provider, outcome, path, word):
        found[provider][outcome].append([path or "/", word])

    def walk(node, path):
        if not isinstance(node, dict):
            return
        for p, rules in RULES.items():
            for outcome, words in rules.items():
                for w in sorted(words & node.keys()):
                    add(p, outcome, path, w)
        for w in sorted(k for k in node if k.startswith("x-")):
            add("claude", "refused", path, w)
            add("gemini", "unstated", path, w)
            add("openai", "unstated", path, w)
        if is_object(node):
            if node.get("additionalProperties") is not False:
                for p in ("claude", "openai"):
                    add(p, "refused", path, "additionalProperties")
            if set(node.get("properties") or {}) != set(node.get("required") or []):
                add("openai", "refused", path, "required")
        if node.get("minItems", 0) > 1:
            add("claude", "refused", path, "minItems")
        for k in ("anyOf", "oneOf"):
            if k in node and node.keys() - {k, "description", "title"}:
                add("gemini", "ignored", path, k)
                if k == "anyOf":
                    add("claude", "refused", path, k)
            elif k == "oneOf" and k in node:
                add("gemini", "ignored", path, "oneOf")
        if not path and ("anyOf" in node or types(node) != ["object"]):
            for p in ("openai", "gemini"):
                add(p, "refused", path, "type")
        if (
            path
            and not types(node)
            and not node.keys() & {"anyOf", "oneOf", "allOf", "enum", "const"}
        ):
            add("openai", "refused", path, "type")
        if "format" in node and node["format"] not in SHARED_FORMATS:
            for p in RULES:
                add(p, "unstated", path, "format")
        for step, s in children(node):
            walk(s, path + step)

    walk(schema, "")
    return found


def shape(node):
    """How a value of this schema is sent: plain, list of pairs, or JSON text."""
    if not node.keys() & {"type", "properties", "enum", "const", "anyOf", "oneOf"}:
        return "text"
    if types(node) == ["object"] and not node.get("properties"):
        extra = node.get("additionalProperties", True)
        if isinstance(extra, dict) and extra:
            return "pairs"
        if extra is not False:
            return "text"
    if "array" in types(node) and "items" not in node:
        return "text"
    return "plain"


def union(node):
    """The branches of a node that is nothing but a union."""
    return (
        [] if types(node) or "properties" in node else node.get("anyOf") or node.get("oneOf") or []
    )


def more(node):
    """The schema of the free keys that stand beside named ones, or None."""
    if (
        not node.get("properties")
        or not is_object(node)
        or node.get("additionalProperties") is False
    ):
        return None
    extra = node.get("additionalProperties", True)
    return {"type": "object", "additionalProperties": extra}


def unchanged(node):
    """True when a value is sent exactly as the original schema writes it."""
    if shape(node) != "plain" or more(node):
        return False
    if is_object(node) and set(node.get("properties") or {}) != set(node.get("required") or []):
        return False
    return all(unchanged(s) for _, s in children(node))


def rewrite(node, path="", checks=None):
    """The common schema of a resolved node. `checks` receives [path, keyword, value] for everything left out."""
    checks = [] if checks is None else checks
    how, left = shape(node), {}
    if how == "text":
        out = {"type": "string"}
        left = {
            k: v for k, v in node.items() if k in COUNTS | {"minItems", "maxItems", "uniqueItems"}
        }
        note = "JSON text."
    elif how == "pairs":
        value = rewrite(node["additionalProperties"], path + "/{key}", checks)
        out = {"type": "array", "items": {"type": "object", "properties": {"key": {"type": "string"}, "value": value}, "required": ["key", "value"], "additionalProperties": False}}  # fmt: skip
        left = {k: v for k, v in node.items() if k not in KEPT}
        note = "List of keys and values, each key once."
    else:
        note, out = "", {k: v for k, v in node.items() if k in KEPT and k not in ("properties", "items", "anyOf", "required", "additionalProperties")}  # fmt: skip
        left = {
            k: v
            for k, v in node.items()
            if k not in KEPT and k not in ("default", "examples") and not k.startswith("x-")
        }
        if "const" in left:
            c = left["const"]
            if isinstance(c, (str, int)) and not isinstance(c, bool):
                out["enum"] = [left.pop("const")]
                out.setdefault("type", "string" if isinstance(c, str) else "integer")
            else:
                out.setdefault("type", "boolean" if isinstance(c, bool) else "string")
        if "format" in out and out["format"] not in SHARED_FORMATS:
            left["format"] = out.pop("format")
        if is_object(node):
            props, need = node.get("properties") or {}, set(node.get("required") or [])
            out |= {"type": out.get("type", "object"), "properties": {}, "required": list(props), "additionalProperties": False}  # fmt: skip
            for name, s in props.items():
                inner = rewrite(s, f"{path}/{name}", checks)
                out["properties"][name] = inner if name in need else optional(inner)
            if more(node):
                if "_more" in props:
                    raise NotPortable("a field is already called _more")
                out["properties"]["_more"] = optional(rewrite(more(node), path + "/_more", checks))
                out["required"].append("_more")
        if isinstance(node.get("items"), dict):
            out["items"] = rewrite(node["items"], path + "/*", checks)
        branches = union(node)
        if branches:
            left.pop("oneOf", None)
            new = [rewrite(b, f"{path}/anyOf[{i}]", checks) for i, b in enumerate(branches)]
            if not all(map(unchanged, branches)):
                new = [{"type": "object", "properties": {"case": {"type": "string", "enum": [str(i)]}, "value": b}, "required": ["case", "value"], "additionalProperties": False} for i, b in enumerate(new)]  # fmt: skip
            out["anyOf"] = new
            if "oneOf" in node:
                left["oneOf"] = "exactly one"
        else:
            left |= {k: node[k] for k in ("anyOf", "oneOf") if k in node}
    for k, v in left.items():
        checks.append([path or "/", k, v])
    told = [
        f"{k} {json.dumps(v)}" for k, v in left.items() if not isinstance(v, (dict, list, bool))
    ]
    text = " ".join(
        x
        for x in (
            node.get("description", ""),
            note,
            "Rule: " + ", ".join(told) + "." if told else "",
        )
        if x
    )
    return out | ({"description": text} if text else {})


def optional(s):
    if "null" in types(s) and None in s.get("enum", [None]):
        return s
    if "anyOf" in s:
        return s | {"anyOf": [*s["anyOf"], {"type": "null"}]}
    if "enum" in s or len(types(s)) != 1 or s["type"] in ("object", "array"):
        text = {"description": s["description"]} if "description" in s else {}
        return {
            "anyOf": [{k: v for k, v in s.items() if k != "description"}, {"type": "null"}]
        } | text
    return s | {"type": [s["type"], "null"]}


def encode(value, node):
    """A right value of the original schema, as the rewritten schema wants it. An optional null is sent as absent."""
    how = shape(node)
    if how == "text":
        return json.dumps(value)
    if how == "pairs":
        return [
            {"key": k, "value": encode(v, node["additionalProperties"])} for k, v in value.items()
        ]
    if isinstance(value, dict) and is_object(node):
        props, need, out = node.get("properties") or {}, node.get("required") or [], {}
        for k, s in props.items():
            if k not in value and k in need or value.get(k, 0) is None and errors(None, s):
                raise ValueError(f"{k} is missing or null")
            out[k] = None if value.get(k) is None and k not in need else encode(value[k], s)
        free = {k: v for k, v in value.items() if k not in props}
        if more(node):
            return out | {"_more": encode(free, more(node)) if free else None}
        return out | free
    if isinstance(value, list) and isinstance(node.get("items"), dict):
        return [encode(v, node["items"]) for v in value]
    for i, s in enumerate(union(node)):
        if not errors(value, s):
            sent = encode(value, s)
            return sent if all(map(unchanged, union(node))) else {"case": str(i), "value": sent}
    return value


def decode(value, node):
    """The reverse. Raises ValueError, TypeError or KeyError on what cannot be read."""
    how = shape(node)
    if how == "text":
        return json.loads(value)
    if how == "pairs":
        keys = [x["key"] for x in value]
        if len(set(keys)) < len(keys):
            raise ValueError("a key is given twice")
        return {x["key"]: decode(x["value"], node["additionalProperties"]) for x in value}
    if isinstance(value, dict) and is_object(node):
        props, need = node.get("properties") or {}, node.get("required") or []
        out = {
            k: decode(v, props[k])
            for k, v in value.items()
            if k in props and (v is not None or k in need)
        }
        free = {k: v for k, v in value.items() if k not in props}
        if more(node):
            said = free.pop("_more", None)
            free |= {} if said is None else decode(said, more(node))
        if free.keys() & props.keys():
            raise ValueError("a named field is given again among the free ones")
        return out | free
    if isinstance(value, list) and isinstance(node.get("items"), dict):
        return [decode(v, node["items"]) for v in value]
    if union(node) and not all(map(unchanged, union(node))):
        return decode(value["value"], union(node)[int(value["case"])])
    return value


def free_root(node):
    """A tool that names no field but accepts any: its input must stay an object, so all goes into `_more`."""
    if node.get("properties") or node.get("additionalProperties") is False:
        return None
    return {"type": "object", "additionalProperties": node.get("additionalProperties", True)}


def send(value, root):
    """What a model should answer for this input of the tool. `receive` is the reverse."""
    if free_root(root):
        if kind(value) != {"object"}:
            raise TypeError("the input of a tool is an object")
        return {"_more": encode(value, free_root(root)) if value else None}
    return encode(value, root) if root.get("properties") else value


def receive(sent, root):
    if free_root(root):
        if set(sent) != {"_more"}:
            raise KeyError("_more")
        return {} if sent["_more"] is None else decode(sent["_more"], free_root(root))
    return decode(sent, root) if root.get("properties") else sent


def kind(v):
    if isinstance(v, bool):
        return {"boolean"}
    if isinstance(v, (int, float)):
        return {"number", "integer"} if float(v).is_integer() else {"number"}
    return {{str: "string", list: "array", dict: "object", type(None): "null"}[type(v)]}


def same(a, b):
    """Equality of JSON: true is not 1."""
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return a == b


def errors(v, s, path=""):
    """Where a value breaks a resolved schema: [path, keyword]. Keywords outside this list are refused by `known`."""
    out, bad = [], lambda word: out.append([path or "/", word])
    if types(s) and not kind(v) & set(types(s)):
        return [[path or "/", "type"]]
    if "enum" in s and not any(same(v, x) for x in s["enum"]):
        bad("enum")
    if "const" in s and not same(v, s["const"]):
        bad("const")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        for word, ok in (("minimum", lambda b: v >= b), ("maximum", lambda b: v <= b), ("exclusiveMinimum", lambda b: v > b), ("exclusiveMaximum", lambda b: v < b), ("multipleOf", lambda b: Fraction(str(v)) % Fraction(str(b)) == 0)):  # fmt: skip
            if word in s and not ok(s[word]):
                bad(word)
    if isinstance(v, str):
        if not s.get("minLength", 0) <= len(v) <= s.get("maxLength", len(v)):
            bad("length")
        if "pattern" in s and not re.search(s["pattern"], v):
            bad("pattern")
    if isinstance(v, list):
        if not s.get("minItems", 0) <= len(v) <= s.get("maxItems", len(v)):
            bad("items")
        if s.get("uniqueItems") and any(same(a, b) for i, a in enumerate(v) for b in v[:i]):
            bad("uniqueItems")
        if isinstance(s.get("items"), dict):
            for i, x in enumerate(v):
                out += errors(x, s["items"], f"{path}/{i}")
    if isinstance(v, dict):
        if not s.get("minProperties", 0) <= len(v) <= s.get("maxProperties", len(v)):
            bad("properties")
        out += [[f"{path}/{k}", "required"] for k in s.get("required") or [] if k not in v]
        extra = s.get("additionalProperties", True)
        for k, x in v.items():
            if k in (s.get("properties") or {}):
                out += errors(x, s["properties"][k], f"{path}/{k}")
            elif extra is False:
                out.append([f"{path}/{k}", "additionalProperties"])
            elif isinstance(extra, dict):
                out += errors(x, extra, f"{path}/{k}")
    fits = lambda word: sum(not errors(v, x, path) for x in s[word])
    if "anyOf" in s and not fits("anyOf"):
        bad("anyOf")
    if "oneOf" in s and fits("oneOf") != 1:
        bad("oneOf")
    if "allOf" in s and fits("allOf") != len(s["allOf"]):
        bad("allOf")
    if "not" in s and not errors(v, s["not"], path):
        bad("not")
    return out


def known(node):
    """Refuses to promise a check it cannot make."""
    cannot = (CHOICES | CONTAINS | RARE - {"contentEncoding", "contentMediaType"}) & node.keys()
    if cannot:
        raise NotPortable("cannot check " + ", ".join(sorted(cannot)))
    for _, s in children(node):
        known(s)
    if isinstance(node.get("not"), dict):
        known(node["not"])


def study(tool):
    out = {"name": tool["name"]}
    try:
        if not isinstance(tool["schema"], dict):
            raise NotPortable("no input schema")
        assumed = []
        written = resolve(tool["schema"], tool["schema"])
        whole = tidy(written, "", assumed)
        known(whole)
        if types(whole) != ["object"]:
            raise NotPortable("the input of a tool must be an object")
        checks = []
        out |= {
            "portable": True,
            "as_is": inspect(written),
            "schema": rewrite(whole, "", checks),
            "check_yourself": checks,
            "assumed": assumed,
        }
        if not whole.get("properties"):
            inner = free_root(whole)
            more_ = {"_more": optional(rewrite(inner))} if inner else {}
            out["schema"] = {"type": "object", "properties": more_, "required": list(more_), "additionalProperties": False}  # fmt: skip
        if "answer" in tool:
            try:
                value = receive(tool["answer"], whole)
                out |= {"value": value, "errors": errors(value, whole)}
            except (ValueError, TypeError, KeyError) as e:
                out |= {"value": None, "errors": [["/", f"cannot be decoded: {type(e).__name__}"]]}
    except NotPortable as why:
        out |= {"portable": False, "why": str(why)}
    return out


def original(schema):
    """The schema `send`, `receive` and `errors` work on."""
    return tidy(resolve(schema, schema))


def run(data):
    tools = [study(t) for t in data["tools"]]
    good = [t for t in tools if t["portable"]]
    clean = lambda t, *outcomes: not any(t["as_is"][p][o] for p in RULES for o in outcomes)
    return {
        "tools": tools,
        "summary": {
            "tools": len(tools), "portable": len(good), "accepted_everywhere_as_is": sum(clean(t, "refused") for t in good),
            "enforced_everywhere_as_is": sum(clean(t, "refused", "ignored") for t in good),
            "accepted_as_is": {p: sum(not t["as_is"][p]["refused"] for t in good) for p in RULES},
            "with_a_rule_ignored_in_silence": {p: sum(bool(t["as_is"][p]["ignored"]) for t in good) for p in RULES},
        },
        "read_on": READ_ON, "sources": SOURCES,
        "assumptions": [
            "strict mode is asked for; without it the providers promise nothing",
            "limits on the size of a schema are not modelled",
            "the answer of the model is decoded and checked before use",
        ],
    }  # fmt: skip


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
