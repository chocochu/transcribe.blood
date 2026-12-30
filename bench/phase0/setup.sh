#!/bin/bash
# Build an unmodified reference. Keep libraries, weights and audio out of Git.
set -euo pipefail
cd "$(dirname "$0")/../.."
ref=fcdf11ce393741db1bf7a84c9d3b6d74c6684866
mkdir -p .phase0
if [[ ! -e .phase0/upstream ]]; then
    git clone --depth 1 --branch v0.6.0 https://github.com/handy-computer/transcribe.cpp.git .phase0/upstream
fi
if [[ "$(git -C .phase0/upstream rev-parse HEAD)" != "$ref" || -n "$(git -C .phase0/upstream status --porcelain)" ]]; then
    echo "Expected a clean transcribe.cpp checkout at $ref" >&2
    exit 1
fi
export CC=/usr/bin/clang CXX=/usr/bin/clang++
cmake=(uvx --from cmake==3.31.10 cmake)
common=(-DCMAKE_BUILD_TYPE=Release -DTRANSCRIBE_BUILD_SHARED=ON -DTRANSCRIBE_BUILD_TESTS=OFF
        -DTRANSCRIBE_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON -DGGML_CCACHE=OFF)
"${cmake[@]}" -S .phase0/upstream -B .phase0/build -G Ninja "${common[@]}"
if [[ ${1:-} == --library-only ]]; then
    "${cmake[@]}" --build .phase0/build --target transcribe --parallel 6
    exit 0
fi
"${cmake[@]}" --build .phase0/build --target transcribe-cli --parallel 6
"$CC" -O2 -dynamiclib bench/phase0/counters.c -o .phase0/build/counters.dylib

# The probe exposes token IDs and Metal completion times in separate diagnostics.
"${cmake[@]}" -S .phase0/upstream -B .phase0/probe -G Ninja "${common[@]}" \
    -DCMAKE_PROJECT_transcribe_INCLUDE="$PWD/bench/phase0/trace.cmake"
"${cmake[@]}" --build .phase0/probe --target transcribe --parallel 2

mkdir -p .phase0/{models,corpus}
while read -r sha file url; do
    dest=".phase0/$file"
    if [[ ! -e "$dest" ]]; then
        echo "Fetching $file"
        curl -fsSL --retry 4 --connect-timeout 20 --speed-time 60 --speed-limit 1000 \
            -C - -o "$dest.part" "$url"
        echo "$sha  $dest.part" | shasum -a 256 -c -
        mv "$dest.part" "$dest"
    else
        echo "$sha  $dest" | shasum -a 256 -c -
    fi
done < bench/phase0/sources.txt
uv run --no-project --python 3.13 python bench/phase0/corpus.py
