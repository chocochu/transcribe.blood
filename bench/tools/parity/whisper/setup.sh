#!/bin/bash
# Use the pinned checkout prepared by bench/shared/setup.sh.
set -euo pipefail
cd "$(dirname "$0")/../../../.."
build=.bench/cpp/whisper
metal=OFF
case "${1:-}" in
    "") ;;
    --metal-probe) build=.bench/cpp/whisper-metal-probe; metal=ON ;;
    *) echo "Usage: $0 [--metal-probe]" >&2; exit 2 ;;
esac
python3 -B bench/tools/parity/whisper/fixtures.py
export CC=/usr/bin/clang CXX=/usr/bin/clang++
cmake=(uvx --from cmake==3.31.10 cmake)
configure=(-S .bench/cpp/source -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Release
           -DTRANSCRIBE_BUILD_SHARED=ON -DTRANSCRIBE_BUILD_TESTS=OFF
           -DTRANSCRIBE_METAL="$metal" -DGGML_CCACHE=OFF)
if [[ $metal == ON ]]; then configure+=(-DGGML_METAL_EMBED_LIBRARY=ON); fi
"${cmake[@]}" "${configure[@]}" -DCMAKE_PROJECT_transcribe_INCLUDE="$PWD/bench/tools/parity/whisper/probe.cmake"
"${cmake[@]}" --build "$build" --target transcribe --parallel 2
# Stock Metal already comes from bench/shared/setup.sh. For CPU, reuse object files to
# relink the clean library from unmodified sources.
if [[ $metal == ON ]]; then exit 0; fi
cp "$build/src/libtranscribe.dylib" "$build/src/probe.dylib"
"${cmake[@]}" "${configure[@]}" -UCMAKE_PROJECT_transcribe_INCLUDE
"${cmake[@]}" --build "$build" --target transcribe --parallel 2
