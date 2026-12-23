"""Launcher usable from any client config: `python integrations/agent_team/run.py server|hook`.

Puts the repository root and the Python SDK on sys.path, so no PYTHONPATH is needed. The agent's
identity comes from AIS_TEAM_CONFIG (one configuration file per agent, never committed).
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "sdk" / "python")]

if __name__ == "__main__":
    # MCP and hook protocols are UTF-8 JSON; Windows consoles default to a legacy code page.
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "server":
        from integrations.agent_team.server import main
    elif command == "hook":
        from integrations.agent_team.hook import main
    else:
        sys.stderr.write("usage: run.py server|hook\n")
        raise SystemExit(2)
    raise SystemExit(main())
