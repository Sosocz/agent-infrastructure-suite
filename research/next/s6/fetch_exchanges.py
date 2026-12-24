"""Public exchanges of agents: the request sent and the answer received. Nothing is copied into the repository.

hub, code: github.com/huggingface/agentcap captures (Apache-2.0). wide: Exgentic traces (CDLA-Permissive-2.0).
python s6/fetch_exchanges.py <hub|code|wide>
"""

import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAW = Path(__file__).resolve().parent / "raw"
SETS = {
    "hub": ("dacorvo/hf-hub-session-captures", "86fdbab89ace017cf82ba8a5a6c00baf818c41de", 10**9),
    "code": ("dacorvo/transformers-coding-session-captures", "ebf80ae3016c39616ccb08066198102eb8b16ed6", 45 * 2**20),
    "wide": ("Exgentic/agent-llm-traces-v2", "a66623128fe567c67c3cc467642c671a465f8fc2", 10**9),
}  # fmt: skip


def main():
    name = sys.argv[1]
    repo, commit, most = SETS[name]
    folder = RAW / name
    folder.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(f"https://huggingface.co/api/datasets/{repo}/revision/{commit}?blobs=true", timeout=60) as r:  # fmt: skip
        files = [f for f in json.load(r)["siblings"] if f["rfilename"].endswith(".parquet")]
    wanted = [f for f in files if f["size"] <= most]

    def get(f):
        to = folder / f["rfilename"].split("/")[-1]
        if to.exists() and to.stat().st_size == f["size"]:
            return 0
        part = to.with_suffix(".part")
        urllib.request.urlretrieve(f"https://huggingface.co/datasets/{repo}/resolve/{commit}/{f['rfilename']}", part)  # fmt: skip
        part.replace(to)
        return f["size"]

    with ThreadPoolExecutor(6) as pool:
        got = sum(pool.map(get, wanted))
    print(name, len(wanted), "files of", len(files), got // 2**20, "MB read")


if __name__ == "__main__":
    main()
