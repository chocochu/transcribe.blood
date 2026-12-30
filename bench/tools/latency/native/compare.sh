#!/bin/bash
# Replay the exact same recording schedule in both backend orders.
set -euo pipefail
cd "$(dirname "$0")/../../../.."
if [[ $# != 2 || ( $1 != hk17 && $1 != unified ) ]]; then
    echo "Usage: bash bench/tools/latency/native/compare.sh hk17|unified NEW_OUTPUT_DIRECTORY" >&2
    exit 2
fi
model=$1
out=$2
mkdir -p "$(dirname "$out")"
mkdir "$out"
shasum -a 256 .bench/cpp/bin/replay .native/bin/replay > "$out/binaries.sha256"

run_benchmark() { uv run --no-project --python 3.13 python "$@"; }

replay_pass() {
    local id=$1 suite=$2
    local flags=(--model "$model")
    if [[ $id == native* ]]; then flags+=(--native); fi
    date -u
    run_benchmark bench/tools/latency/replay/replay.py "${flags[@]}" --out "$out/$id" "$suite"
    run_benchmark bench/tools/latency/replay/report.py "$out/$id" --model "$model" --suite "$suite" > "$out/$id/$suite-report.json"
}

replay_pass stock1 live
replay_pass native1 live
replay_pass native2 live
replay_pass stock2 live
for i in 1 2; do
    run_benchmark bench/tools/parity/qwen/measure.py --model "$model" --live "$out/stock$i" "$out/native$i" | tee "$out/pair$i.json"
done
replay_pass native1 metal
replay_pass stock1 metal

# Independent prefix checks use stock Metal. Keep them outside all timed passes.
for id in native1 native2 stock1 stock2; do
    date -u
    run_benchmark bench/tools/latency/replay/report.py "$out/$id" --model "$model" --suite live --verify-previews > "$out/$id/verified.json"
    grep verified_previews "$out/$id/verified.json"
done
shasum -c "$out/binaries.sha256"
date -u
