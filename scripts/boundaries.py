"""Who may receive which file: the proprietary server, the client kit, the public guides, internal work.

    python -m scripts.boundaries            # counts per class
    python -m scripts.boundaries client     # files of one class

The longest matching prefix wins. tests/independent/test_boundaries.py checks that every tracked file has a
class, that nothing in the client kit imports the server, and that both archives respect this map.
"""

import ast
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLASSES = {
    "core": "Proprietary server. Never leaves the owner or a contracted self-hosted customer.",
    "portal": "Proprietary web portal. Delivered as a running site, not as source.",
    "client": "Runs at the customer: SDKs, MCP server, observers. Redistributable once the owner picks a licence.",
    "guide": "Documentation, API schemas and third-party notices that accompany a delivery.",
    "internal": "Research, tests, coordination and build tooling. Not delivered.",
}
PREFIXES = {
    "": "internal",
    "backend/": "core",
    "infrastructure/": "core",
    "alembic.ini": "core",
    "Dockerfile": "core",
    "docker-compose": "core",
    ".dockerignore": "core",
    "pyproject.toml": "guide",
    "uv.lock": "guide",
    "integrations/": "core",
    "integrations/__init__.py": "client",
    "integrations/oauth": "client",
    "integrations/remote.py": "client",
    "integrations/mcp_v2/": "client",
    "integrations/transfer/": "client",
    "integrations/verify/criteria.py": "client",
    "integrations/verify/files.py": "client",
    "integrations/verify/private.py": "client",
    "integrations/agent_supervisor/": "client",
    "integrations/agent_team/": "client",
    "integrations/agent_team/enroll.py": "core",
    "integrations/agent_team/rotate.py": "core",
    "integrations/agent_team/service/": "core",
    "Dockerfile.client": "client",
    "apps/": "portal",
    "sdk/": "client",
    "sdk/python/tests/": "internal",
    "sdk/typescript/test/": "internal",
    "docs/": "guide",
    "docs/internal/": "internal",
    "schemas/": "guide",
    "third-party-licenses/": "guide",
    "LICENSE.md": "guide",
    # Operator tools and one evidence helper shipped with the server archive only.
    "demos/": "core",
    "scripts/pilot_isolation.py": "core",
    "research/validation/t72-c3/provider.py": "core",
}


def kind(name):
    return PREFIXES[max((p for p in PREFIXES if name.startswith(p)), key=len)]


def tracked(root=ROOT):
    done = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True)
    return [n for n in done.stdout.decode().split("\0") if n]


def imports(source):
    """Top-level package names imported anywhere in a Python file, also inside functions."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module.split(".")[0])
    return found


if __name__ == "__main__":
    names = tracked()
    if len(sys.argv) > 1:
        print("\n".join(n for n in names if kind(n) == sys.argv[1]))
    else:
        counts = Counter(map(kind, names))
        for name, meaning in CLASSES.items():
            print(f"{counts[name]:5}  {name:9} {meaning}")
