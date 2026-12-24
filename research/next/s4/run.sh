#!/usr/bin/env bash
# One model, one server, then every experiment asked for. Nothing leaves the computer.
# AIS_COLLECT=s5/collect.py picks the experiments of another cycle.
# s4/run.sh <llama-server.exe> <model.gguf> <name> "<server options>" "stale" "chain banking77 0" ...
set -u
server=$1 model=$2 name=$3 options=$4; shift 4
cd "$(dirname "$0")/.."
collect=${AIS_COLLECT:-s4/collect.py}
export AIS_PARALLEL=$(echo "$options" | sed -n "s/.*-np \([0-9]*\).*/\1/p")
if curl -s -m 2 http://127.0.0.1:8091/health > /dev/null; then echo "port 8091 already answers"; exit 1; fi
"$server" -m "$model" --host 127.0.0.1 --port 8091 --jinja -cram 0 -fa on $options > /dev/null 2>&1 & pid=$!
trap 'kill $pid 2>/dev/null; wait $pid 2>/dev/null' EXIT
until curl -s -m 2 http://127.0.0.1:8091/health | grep -q '"ok"'; do kill -0 $pid || exit 1; sleep 2; done
curl -s http://127.0.0.1:8091/props | grep -qF "$(basename "$model")" || { echo "another model answers"; exit 1; }
for job in "$@"; do
  uv run --no-project --python 3.12 --with-requirements "$(dirname "$collect")/requirements.txt" python "$collect" "$name" $job || echo "FAILED $name $job"
done
echo "$name done"
