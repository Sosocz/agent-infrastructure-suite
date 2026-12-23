#!/usr/bin/env bash
# One model, one server, then every experiment asked for. Nothing leaves the computer.
# s4/run.sh <llama-server.exe> <model.gguf> <name> "<server options>" "self" "chain banking77 0" ...
set -u
server=$1 model=$2 name=$3 options=$4; shift 4
cd "$(dirname "$0")/.."
"$server" -m "$model" --host 127.0.0.1 --port 8091 --jinja -cram 0 -fa on $options > /dev/null 2>&1 & pid=$!
trap 'kill $pid 2>/dev/null' EXIT
until curl -s -m 2 http://127.0.0.1:8091/health | grep -q '"ok"'; do kill -0 $pid || exit 1; sleep 2; done
for job in "$@"; do
  uv run --no-project --python 3.12 --with-requirements s4/requirements.txt python s4/collect.py "$name" $job || echo "FAILED $name $job"
done
echo "$name done"
