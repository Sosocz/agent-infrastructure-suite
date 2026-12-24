"""What the laboratory shows. One shape, read from disk at every call, served live or frozen in a snapshot.

A brick may carry `lab.json`, a study `studies/<id>.json`: questions, findings, figures and form, all declarative. Every
number is a pointer into a result file, never a copy. A new engine appears on the site by adding a folder.
Format of the pages: `lab: 1`. A reader ignores a page whose version it does not know.
"""

import json
import os
import re
from pathlib import Path

import host

HERE = host.BRICKS.parent
KINDS = {"bars", "interval", "line", "record"}
FORMATS = {"pct", "pts", "num", "int", "yes", "text", "list", "table"}
EVIDENCE = {"real", "fault", "model", "synthetic"}
CONTROLS = {"slider", "choice", "toggle", "json"}
ACCESS = {
    "outcomes",
    "text",
    "agent",
    "states",
}  # what an engine must be able to see, from the least to the most
STATUS, ORIGIN = {"exploratory", "confirmed"}, {"published", "reproduced", "ais"}
NEEDED = {
    "lab",
    "access",
    "order",
    "question",
    "summary",
    "equation",
    "findings",
    "figures",
    "limits",
    "prior",
    "bench",
}
OPTIONAL = {"id", "title", "form", "examples", "show", "sweep", "trace"}


def at(value, pointer):
    """JSON pointer (RFC 6901)."""
    for part in pointer.split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def check(page, results):
    """Refuse a page that points to nothing: a broken pointer must fail here, not on the site."""
    if page.get("lab") != 1 or NEEDED - set(page) or set(page) - NEEDED - OPTIONAL:
        raise host.Refused("invalid_lab_page")
    if page["access"] not in ACCESS:
        raise host.Refused("unknown_access")
    used = set()
    for f in page["findings"]:
        if f["kind"] not in ("result", "negative"):
            raise host.Refused("unknown_finding")
        if f.get("status", "confirmed") not in STATUS or f.get("origin", "ais") not in ORIGIN:
            raise host.Refused("unknown_status_or_origin")
        if sorted(map(int, re.findall(r"\{(\d+)\}", f["text"]))) != list(range(len(f["values"]))):
            raise host.Refused("finding_values_mismatch")
        for v in f["values"]:
            used.add(v["result"])
            if v["as"] not in FORMATS or not isinstance(
                at(results[v["result"]], v["at"]), (int, float)
            ):
                raise host.Refused("finding_is_not_a_number")
    for f in page["figures"]:
        used.add(f["result"])
        if f["kind"] not in KINDS or f["evidence"] not in EVIDENCE:
            raise host.Refused("unknown_figure")
        base = at(results[f["result"]], f["at"])
        rows = (
            [base]
            if f["kind"] in ("line", "record")
            else [v for v in base.values() if isinstance(v, dict) or not f["columns"][0]["at"]]
        )
        for row in rows:
            for c in f["columns"]:
                at(row, c["at"])
    for c in page.get("form", []):
        if c["control"] not in CONTROLS:
            raise host.Refused("unknown_control")
        for e in page["examples"]:
            at(e["payload"], c["at"])
    if not all(u.startswith("https://") for _, u in page["prior"]):
        raise host.Refused("https_sources_only")
    return sorted(used)


def registry():
    """Experiments recorded elsewhere, with their own scale. AIS_LAB_REGISTRY points to such an index, read only."""
    path = os.environ.get("AIS_LAB_REGISTRY")
    if not path:
        return []
    kept = ("id", "hypothese", "nature", "maturite", "limite")
    return [
        {k: str(x[k]) for k in kept}
        for x in json.loads(Path(path).read_text(encoding="utf-8"))["experiences"]
    ]


# "archived": closed at V1.0 without a verdict. Never read as supported.
STATES = {"untested", "being_tested", "supported", "refuted", "archived"}


def hypotheses(known, skipped):
    """Statements that are not established, each with the experiment that would refute it."""
    path, kept = HERE / "hypotheses.json", []
    for h in json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []:
        fields = set(h) - {"page"} == {"id", "state", "claim", "why", "test", "sources"}
        if (
            fields
            and h["state"] in STATES
            and all(u.startswith("https://") for _, u in h["sources"])
        ):
            kept.append({k: v for k, v in h.items() if k != "page" or v in known})
        else:
            skipped.append({"id": str(h.get("id")), "why": "invalid_hypothesis"})
    return kept


def build():
    raw = {p.stem: p.read_text(encoding="utf-8") for p in sorted((HERE / "results").glob("*.json"))}
    results, pages, skipped = {k: json.loads(v) for k, v in raw.items()}, [], []
    for folder in sorted(p for p in host.BRICKS.iterdir() if (p / "lab.json").is_file()):
        try:
            manifest, code = host.load(folder.name, host.BRICKS)
            page = json.loads((folder / "lab.json").read_text(encoding="utf-8"))
            files = check(page, results)
            pages.append(
                page
                | {
                    "id": folder.name,
                    "title": manifest["title"],
                    "engine": manifest,
                    "files": files,
                }
                | {"code_sha256": host.sha(code)}
            )
        except (host.Refused, KeyError, IndexError, TypeError, ValueError) as error:
            skipped.append({"id": folder.name, "why": str(error)})
    for path in sorted((HERE / "studies").glob("*.json")):
        try:
            page = json.loads(path.read_text(encoding="utf-8"))
            files = check(page, results)
            pages.append(
                page | {"id": path.stem, "engine": None, "files": files, "code_sha256": None}
            )
        except (host.Refused, KeyError, IndexError, TypeError, ValueError) as error:
            skipped.append({"id": path.stem, "why": str(error)})
    pages.sort(key=lambda p: (p["order"], p["id"]))
    shown = {f for p in pages for f in p["files"]}
    return {
        "catalogue": 1,
        "pages": pages,
        "skipped": skipped,
        "registry": registry(),
        "hypotheses": hypotheses({p["id"] for p in pages}, skipped),
        "results": {
            k: {"sha256": host.sha(v.encode()), "text": v} for k, v in raw.items() if k in shown
        },
    }
