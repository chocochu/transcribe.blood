#!/bin/bash
# Build the native CLI, replay client and numerical probes.
set -euo pipefail
cd "$(dirname "$0")/../../../.."
export PATH="$HOME/.blood/bin:$PATH"
out=.native/bin
mkdir -p "$out"
blood pkg fetch
blood --frozen build asr.main --release -o "$out/transcribe"
blood --frozen build nativebench.main --release -o "$out/replay"
probes=(trace kernels unified whispertrace)
for probe in "${probes[@]}"; do
    blood --frozen build "nativebench.$probe.main" --release -o "$out/$probe"
done
for name in transcribe replay "${probes[@]}"; do
    bin="$out/$name"
    links=$(otool -L "$bin")
    if grep -Eq 'lib(transcribe|ggml)' <<< "$links"; then
        echo "Unexpected dependency in $bin" >&2
        exit 1
    fi
    shasum -a 256 "$bin"
done
