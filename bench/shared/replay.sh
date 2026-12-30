#!/bin/bash
# Run once after setup.sh. One Metal workload at a time.
set -euo pipefail
cd "$(dirname "$0")/../.."
out=$(mktemp -d .bench/results/run-XXXXXXXX)
echo "Capturing $out"
run_python() {
    local script="$1"
    shift
    uv run --no-project --python 3.13 python "bench/shared/$script.py" "$@"
}
run_python test_shared
run_python capture "$out" --ids-only
run_python capture "$out"
run_python gate "$out/vad.jsonl"
for model in hk17 hk06 unified; do
    run_python run live "$model" "$out/$model-live.jsonl"
done
for model in hk17 hk06 unified; do
    run_python run offline "$model" "$out/$model-offline.jsonl" --repeats 3
done
run_python run profile hk17 "$out/hk17-profile.jsonl"
run_python run full hk17 "$out/hk17-full.jsonl"
run_python run long hk17 "$out/hk17-long.jsonl"
run_python run metal unified "$out/unified-metal.jsonl"
run_python score "$out"/*-{live,offline,profile,full,long,metal}.jsonl > "$out/results.csv"
run_python verify "$out"
echo "Results: $out/results.csv"
