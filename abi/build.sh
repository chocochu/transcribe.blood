#!/bin/bash
# Build from the workspace root with the matching v0.6.0 public headers.
set -euo pipefail
if [[ $# != 1 ]]; then
    echo 'usage: bash abi/build.sh path/to/libtranscribe.dylib' >&2
    exit 2
fi
output=$1
include=${TRANSCRIBE_INCLUDE:-.bench/cpp/source/include}
if [[ ! -f "$include/transcribe/extensions.h" ]]; then
    echo 'Set TRANSCRIBE_INCLUDE to the transcribe.cpp v0.6.0 include directory.' >&2
    exit 1
fi

mkdir -p "$(dirname "$output")"
tmp=$(mktemp -d "$(dirname "$output")/.transcribe.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
commit=$(git rev-parse --short HEAD 2>/dev/null || echo unknown)

export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-15.0}"
"${BLOOD:-blood}" --frozen build transcribe_ffi --release --emit staticlib \
    --emit-header "$tmp/runtime.h" -o "$tmp/runtime.a"
flags=(-std=gnu23 -O2 -Wall -Wextra -Werror -fvisibility=hidden
       -I"$include" -I"$tmp" -DTRANSCRIBE_COMMIT="\"$commit\"" -Wl,-dead_strip)

# Opt in on native developer builds. Cross builds never need to run target code.
if [[ ${TRANSCRIBE_ABI_TESTS:-0} == 1 ]]; then
    "${CC:-clang}" "${flags[@]}" abi/tests/stream.c abi/results.c abi/types.c -o "$tmp/test-stream"
    "$tmp/test-stream"
    "${CC:-clang}" "${flags[@]}" abi/tests/leases.c abi/model.c "$tmp/runtime.a" -o "$tmp/test-leases"
    "$tmp/test-leases"
    "${CC:-clang}" "${flags[@]}" abi/tests/devices.c abi/device.c abi/types.c "$tmp/runtime.a" \
        -framework Metal -framework Foundation -o "$tmp/test-devices"
    env -u TRANSCRIBE_BACKENDS "$tmp/test-devices" lazy
    TRANSCRIBE_BACKENDS=$'\xff,cpu' "$tmp/test-devices" malformed-env
    TRANSCRIBE_BACKENDS=$'cpu,\xff' "$tmp/test-devices" malformed-env
    TRANSCRIBE_BACKENDS=$'\xff' "$tmp/test-devices" malformed-env
    TRANSCRIBE_BACKENDS=$'\xff,metal' "$tmp/test-devices" malformed-metal
    TRANSCRIBE_BACKENDS='' "$tmp/test-devices" empty-env
fi

"${CC:-clang}" "${flags[@]}" -dynamiclib abi/*.c "$tmp/runtime.a" \
    -framework Metal -framework Foundation '-Wl,-exported_symbol,_transcribe_*' \
    -install_name @rpath/libtranscribe.0.6.dylib -compatibility_version 0.6.0 \
    -current_version 0.6.0 -o "$tmp/libtranscribe.dylib"
mv "$tmp/libtranscribe.dylib" "$output"
