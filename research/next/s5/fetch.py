"""Contract clauses of LEDGAR, from LexGLUE (Chalkidis and others 2022, CC-BY-4.0). Clauses of 400 characters at most, 90 per type."""

import json
import random
from pathlib import Path

import duckdb

URL = "https://huggingface.co/datasets/coastalcph/lex_glue/resolve/main/ledgar/train-00000-of-00001.parquet"
db = duckdb.connect()
rows = db.execute("select label, trim(regexp_replace(text, '\\s+', ' ', 'g')) as t from read_parquet($1) where length(t) between 40 and 400 group by all order by all", [URL]).fetchall()  # fmt: skip
texts = {}
for y, t in rows:
    texts.setdefault(str(y), []).append(t)
rng = random.Random("5052026ledgar")
texts = {y: sorted(rng.sample(t, 90)) for y, t in sorted(texts.items()) if len(t) >= 90}
out = Path(__file__).resolve().parents[1] / "data/ledgar.json"
out.write_text(json.dumps({"source": "https://huggingface.co/datasets/coastalcph/lex_glue", "license": "CC-BY-4.0", "texts": texts}, ensure_ascii=False, indent=0), "utf-8", newline="\n")  # fmt: skip
print(len(texts), "types,", out.stat().st_size, "bytes")
