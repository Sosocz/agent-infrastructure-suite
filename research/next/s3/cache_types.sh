#!/usr/bin/env bash
# Section A3: the same questions with each cache type of llama.cpp, one server at a time, same settings otherwise.
# usage: cache_types.sh <llama-server.exe> <model.gguf> <python>. f16b repeats f16: it measures the noise of the server.
set -u
cd "$(dirname "$0")/.."
for name in f16 f16b q8_0 q5_0 q4_0; do
  kind=${name%b}
  "$1" -m "$2" --host 127.0.0.1 --port 8091 -ngl 99 -ncmoe 19 -ot per_layer_token_embd=CPU -np 4 -c 12288 \
    -ctk "$kind" -ctv "$kind" -fa on --jinja -cram 0 > /dev/null 2>&1 &
  server=$!
  for _ in $(seq 1 60); do curl -s -m 2 http://127.0.0.1:8091/health | grep -q '"ok"' && break; sleep 2; done
  "$3" s3/collect_model.py cache "$name" && echo "$(date +%T) $name done"
  kill "$server"; wait "$server" 2> /dev/null
done
