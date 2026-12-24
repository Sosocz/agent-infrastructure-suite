"""Public traces of agents on Claude, Gemini, GPT, Kimi and DeepSeek: one line per call, no text.

Source: https://huggingface.co/datasets/Exgentic/agent-llm-traces (CDLA-Permissive-2.0). Only the small columns are read,
by HTTP ranges: tokens, reason of the end, status, times. Messages are neither read nor kept.
uv run --no-project --python 3.12 --with pyarrow==22.0.0 python s4/fetch_exgentic.py
"""

import io
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pyarrow.parquet as pq

HUB = "https://huggingface.co/datasets/Exgentic/agent-llm-traces"
WANTED = (
    "usage.input_tokens",
    "usage.output_tokens",
    "finish_reasons",
    "start_time",
    "end_time",
    "status.code",
    "request.model",
)


class Remote(io.RawIOBase):
    """A file read by HTTP ranges."""

    def __init__(self, url):
        self.url, self.at, self.read_bytes = url, 0, 0
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as r:
            self.size, self.url = int(r.headers["Content-Length"]), r.url

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, to, whence=0):
        self.at = to + (0, self.at, self.size)[whence]
        return self.at

    def read(self, n=-1):
        n = self.size - self.at if n is None or n < 0 else min(n, self.size - self.at)
        if n <= 0:
            return b""
        ask = urllib.request.Request(
            self.url, headers={"Range": f"bytes={self.at}-{self.at + n - 1}"}
        )
        with urllib.request.urlopen(ask, timeout=60) as r:
            data = r.read()
        self.at += len(data)
        self.read_bytes += len(data)
        return data


def one(i):
    remote = Remote(f"{HUB}/resolve/main/data/train-{i:05d}-of-00039.parquet")
    f = pq.ParquetFile(remote)
    names = [f.schema.column(k).path for k in range(len(f.schema))]
    keep = [
        k
        for k, n in enumerate(names)
        if n in ("harness", "benchmark", "session_id")
        or (n.startswith("spans") and any(w in n for w in WANTED))
    ]
    out = []
    seconds = lambda a, b: round(
        (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds(),
        1,
    )
    for g in range(f.num_row_groups):
        for row in f.reader.read_row_group(g, column_indices=keep, use_threads=False).to_pylist():
            calls, model = [], None
            for s in sorted(row["spans"], key=lambda s: s["start_time"]):
                a = s["attributes"] or {}
                model = model or a.get("gen_ai.request.model")
                calls.append([a.get("gen_ai.usage.input_tokens"), a.get("gen_ai.usage.output_tokens"), (a.get("gen_ai.response.finish_reasons") or [None])[0],
                              (s.get("status") or {}).get("code"), seconds(s["start_time"], s["end_time"])])  # fmt: skip
            out.append([row["benchmark"], row["harness"], model, calls])
    return out, remote.read_bytes


if __name__ == "__main__":
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(one, range(39)))
    runs = sorted((r for rows, _ in got for r in rows), key=json.dumps)
    text = json.dumps({"source": HUB, "license": "CDLA-Permissive-2.0", "columns": ["tokens in", "tokens out", "end", "status", "seconds"], "runs": runs}, separators=(",", ":"))  # fmt: skip
    (Path(__file__).resolve().parents[1] / "data/exgentic-calls.json").write_text(
        text + "\n", encoding="utf-8", newline="\n"
    )
    print(len(runs), "runs,", sum(b for _, b in got) >> 20, "MB read,", len(text) >> 10, "KB kept")
