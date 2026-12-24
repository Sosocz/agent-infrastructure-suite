"""AIS capability map, read from the code itself at every run: nothing here is typed by hand.

Writes research/AIS-CAPABILITY-MAP.md and research/AIS-DEPENDENCY-GRAPH.json.
Core engines and modules (backend/), integrations, research bricks (research/next/bricks), and who imports whom.
A capability is "tested" when a test file imports it or runs it; "exposed" when a module declares REST routes.
Run: python research/capability_map.py   (standard library only, about one second)
"""

import ast
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN = ("backend", "integrations", "tests", "research", "scripts", "sdk/python")
SKIP = {"node_modules", "__pycache__", ".venv", "raw", "graphify-out", "dist"}


def files():
    for top in SCAN:
        for p in (ROOT / top).rglob("*.py"):
            if not SKIP & set(p.relative_to(ROOT).parts):
                yield p


def name_of(p):
    return ".".join(p.relative_to(ROOT).with_suffix("").parts)


def first_line(doc):
    return (doc or "").strip().split("\n")[0][:160]


def read(p):
    try:
        return ast.parse(p.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return None


def imports(tree, here):
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = ".".join(here.split(".")[: -node.level] + ([base] if base else []))
            out.add(base)
            out |= {f"{base}.{a.name}" for a in node.names}
    return out


def main():
    trees = {name_of(p): (p, read(p)) for p in files()}
    core = {n for n in trees if n.startswith(("backend.engines.", "backend.modules."))}
    core |= {n for n in trees if n.count(".") == 1 and n.startswith("backend.")}
    core |= {n for n in trees if n.startswith("integrations.") and not n.endswith("__init__")}
    core -= {n for n in core if n.endswith("__init__")}
    users = defaultdict(set)
    for n, (_, tree) in trees.items():
        if tree:
            for target in imports(tree, n) & core:
                if target != n:
                    users[target].add(n)

    test_bodies = {
        name_of(p): p.read_text(encoding="utf-8") for p in (ROOT / "tests").rglob("*.py")
    }
    rows = []
    for n in sorted(core):
        p, tree = trees[n]
        if not tree:
            continue
        text = p.read_text(encoding="utf-8")
        public = [d.name for d in tree.body if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not d.name.startswith("_")]  # fmt: skip
        paths = re.findall(r"""@router\.(?:get|post|put|patch|delete)\(\s*["']([^"']+)""", text)
        prefix = (re.findall(r"""APIRouter\([^)]*prefix\s*=\s*["']([^"']+)""", text) or [""])[0]
        stems = {(prefix + q.split("{")[0]).rstrip("/") for q in paths} - {""}
        seek = [
            re.compile(r"""["'/]""" + re.escape(q.lstrip("/")) + r"""(?![\w-])""") for q in stems
        ]
        by_route = {t for t, body in test_bodies.items() if any(r.search(body) for r in seek)}
        tests = sorted({u for u in users[n] if u.startswith("tests.")} | by_route)
        rows.append({
            "id": n, "kind": n.split(".")[1] if n.startswith("backend.") and n.count(".") == 2 else n.split(".")[0],
            "path": p.relative_to(ROOT).as_posix(), "summary": first_line(ast.get_docstring(tree)),
            "lines": text.count("\n") + 1, "public": len(public), "routes": len(re.findall(r"@router\.(get|post|put|patch|delete)\(", text)),
            "tests": len(tests), "used_by": sorted(u for u in users[n] if not u.startswith("tests.")),
        })  # fmt: skip

    bricks, hyp = [], json.loads((ROOT / "research/next/hypotheses.json").read_text("utf-8"))
    states = defaultdict(list)
    for h in hyp if isinstance(hyp, list) else hyp["hypotheses"]:
        states[h["page"]].append(h["state"])
    tests_text = {p.name: p.read_text("utf-8") for p in (ROOT / "research/next").glob("test_*.py")}
    bench_text = {p.name: p.read_text("utf-8") for p in (ROOT / "research/next").glob("bench_*.py")}
    for m in sorted((ROOT / "research/next/bricks").glob("*/manifest.json")):
        man = json.loads(m.read_text("utf-8"))
        lab = m.parent / "lab.json"
        page = json.loads(lab.read_text("utf-8")) if lab.exists() else {}
        bid = man["id"]
        called = lambda texts, bid=bid: sorted(
            k for k, t in texts.items() if re.search(rf"""engine\(\s*["']{bid}["']""", t)
        )
        bricks.append({
            "id": bid, "version": man.get("version"), "status": man.get("status"), "title": man.get("title"),
            "access": page.get("access"), "page": lab.exists(), "findings": len(page.get("findings", [])),
            "negative": sum(f["kind"] == "negative" for f in page.get("findings", [])),
            "hypotheses": dict(sorted({s: states[bid].count(s) for s in set(states[bid])}.items())),
            "tests": called(tests_text), "benches": called(bench_text), "lines": (m.parent / "engine.py").read_text("utf-8").count("\n") + 1,
            "dependencies": man.get("dependencies", []), "guarantee": man.get("guarantee", ""),
        })  # fmt: skip

    stale = []
    old = ROOT / "research/AIS-MASTER-INVENTORY.json"
    if old.exists():
        known = {r["id"].rsplit(".", 1)[-1]: r["path"] for r in rows} | {
            b["id"]: f"research/next/bricks/{b['id']}" for b in bricks
        }
        for el in json.loads(old.read_text("utf-8"))["elements"]:
            key = re.sub(r"\W+", "_", el.get("element", "").lower()).strip("_")
            if el.get("etat") == "absent" and key in known:
                stale.append({"element": el["element"], "found": known[key]})

    graph = {"nodes": [{"id": r["id"], "kind": r["kind"]} for r in rows] + [{"id": f"brick.{b['id']}", "kind": "brick"} for b in bricks],
             "edges": [[u, r["id"]] for r in rows for u in r["used_by"] if u in core]}  # fmt: skip
    (ROOT / "research/AIS-DEPENDENCY-GRAPH.json").write_text(json.dumps(graph, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")  # fmt: skip

    untested = [r for r in rows if not r["tests"]]
    unused = [r for r in rows if r["kind"] == "engines" and not r["used_by"]]
    out = ["# AIS · carte des capacités, lue dans le code", "",
           ("Écrit par `research/capability_map.py`, rien n'est saisi à la main : relancer le script après chaque changement. "
           "« Tests » : fichiers de `tests/` qui importent le module ou citent une de ses routes. Un test qui passe par le SDK ou MCP n'est pas vu : un zéro veut dire « non trouvé », pas « non testé » ; seule une mesure de couverture le dirait. « Exposé » : le module déclare des routes REST. "
           "Les briques de recherche sont hors du cœur et du pilote ; leur statut vient de leur manifeste, leurs hypothèses de `research/next/hypotheses.json`."), "",
           (f"Cœur et intégrations : {len(rows)} modules, {sum(r['routes'] for r in rows)} routes REST, {len(rows) - len(untested)} testés. "
           f"Briques de recherche : {len(bricks)}. Liens d'import dans le cœur : {len(graph['edges'])}."), ""]  # fmt: skip
    for kind, title in (
        ("engines", "Moteurs du cœur (`backend/engines`)"),
        ("modules", "Modules exposés (`backend/modules`)"),
    ):
        out += [
            f"## {title}",
            "",
            "| Module | Rôle (docstring) | Lignes | Routes | Tests | Utilisé par |",
            "|---|---|---|---|---|---|",
        ]
        for r in (r for r in rows if r["kind"] == kind):
            users_ = ", ".join(u.rsplit(".", 1)[-1] for u in r["used_by"][:6]) + (
                " …" if len(r["used_by"]) > 6 else ""
            )
            out.append(
                f"| `{r['id'].rsplit('.', 1)[-1]}` | {r['summary'] or '—'} | {r['lines']} | {r['routes'] or ''} | {r['tests'] or '**0**'} | {users_ or '—'} |"
            )
        out.append("")
    out += [
        "## Autres modules du cœur et intégrations",
        "",
        "| Module | Rôle | Lignes | Routes | Tests |",
        "|---|---|---|---|---|",
    ]
    out += [f"| `{r['id']}` | {r['summary'] or '—'} | {r['lines']} | {r['routes'] or ''} | {r['tests'] or '**0**'} |" for r in rows if r["kind"] not in ("engines", "modules")]  # fmt: skip
    out += ["", "## Briques de recherche (`research/next/bricks`, hors cœur)", "",
            "| Brique | Titre | Version | Statut | Accès | Hypothèses | Constats (dont négatifs) | Tests | Bancs |", "|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for b in bricks:
        hs = ", ".join(f"{k} {v}" for k, v in b["hypotheses"].items()) or "—"
        out.append(f"| `{b['id']}` | {b['title']} | {b['version']} | {b['status']} | {b['access'] or '—'} | {hs} | {b['findings']} ({b['negative']}) | {len(b['tests']) or '**0**'} | {len(b['benches'])} |")  # fmt: skip
    out += ["", "## Écarts trouvés automatiquement", ""]
    out += [
        f"- Aucun test trouvé par import ni par route (à vérifier par couverture) : {', '.join('`' + r['id'] + '`' for r in untested) or 'aucun'}."
    ]
    out += [
        f"- Moteurs que rien n'importe : {', '.join('`' + r['id'].rsplit('.', 1)[-1] + '`' for r in unused) or 'aucun'}."
    ]
    out += [f"- {s['element']} : dit « absent » dans l'inventaire du 16 décembre, présent dans le code : `{s['found']}`." for s in stale] or ["- Inventaire du 16 décembre : aucune capacité dite absente n'a été retrouvée."]  # fmt: skip
    (ROOT / "research/AIS-CAPABILITY-MAP.md").write_text(
        "\n".join(out) + "\n", encoding="utf-8", newline="\n"
    )
    print(
        len(rows),
        "modules,",
        len(bricks),
        "bricks,",
        len(untested),
        "untested,",
        len(stale),
        "stale",
    )


if __name__ == "__main__":
    main()
