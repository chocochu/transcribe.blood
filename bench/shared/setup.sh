#!/bin/bash
# Build an unmodified reference. Keep libraries, weights and audio out of Git.
set -euo pipefail
cd "$(dirname "$0")/../.."
ref=fcdf11ce393741db1bf7a84c9d3b6d74c6684866
mkdir -p .bench/{models,datasets,cpp,results,references/{qwen,tdt,whisper}}
if [[ ! -e .bench/cpp/source ]]; then
    git clone --depth 1 --branch v0.6.0 https://github.com/handy-computer/transcribe.cpp.git .bench/cpp/source
fi
if [[ "$(git -C .bench/cpp/source rev-parse HEAD)" != "$ref" || -n "$(git -C .bench/cpp/source status --porcelain)" ]]; then
    echo "Expected a clean transcribe.cpp checkout at $ref" >&2
    exit 1
fi
export CC=/usr/bin/clang CXX=/usr/bin/clang++
cmake=(uvx --from cmake==3.31.10 cmake)
common=(-DCMAKE_BUILD_TYPE=Release -DTRANSCRIBE_BUILD_SHARED=ON -DTRANSCRIBE_BUILD_TESTS=OFF
        -DTRANSCRIBE_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON -DGGML_CCACHE=OFF)
"${cmake[@]}" -S .bench/cpp/source -B .bench/cpp/build -G Ninja "${common[@]}"
if [[ ${1:-} == --library-only ]]; then
    "${cmake[@]}" --build .bench/cpp/build --target transcribe --parallel 6
    exit 0
fi
"${cmake[@]}" --build .bench/cpp/build --target transcribe-cli --parallel 6
"$CC" -O2 -dynamiclib bench/shared/counters.c -o .bench/cpp/build/counters.dylib

# The probe exposes token IDs and Metal completion times in separate diagnostics.
"${cmake[@]}" -S .bench/cpp/source -B .bench/cpp/probe -G Ninja "${common[@]}" \
    -DCMAKE_PROJECT_transcribe_INCLUDE="$PWD/bench/shared/trace.cmake"
"${cmake[@]}" --build .bench/cpp/probe --target transcribe --parallel 2

bash bench/shared/download.sh
