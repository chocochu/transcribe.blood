#!/bin/bash
# Build from the workspace root with the matching v0.6.0 public headers.
set -euo pipefail
if [[ $# != 1 ]]; then
    echo 'usage: bash abi/build.sh path/to/libtranscribe.dylib (.so on Linux)' >&2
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
       -I"$include" -I"$tmp" -DTRANSCRIBE_COMMIT="\"$commit\"")
if [[ $(uname) == Darwin ]]; then
    flags+=(-Wl,-dead_strip)
    libraries=("$tmp/runtime.a" -framework Metal -framework Foundation)
    shared=(-dynamiclib -fobjc-arc abi/*.c abi/*.m
            '-Wl,-exported_symbol,_transcribe_*' -install_name @rpath/libtranscribe.0.6.dylib
            -compatibility_version 0.6.0 -current_version 0.6.0)
else
    echo '{ global: transcribe_*; local: *; };' > "$tmp/exports"
    flags+=(-D_GNU_SOURCE -fPIC -ffunction-sections -fuse-ld=lld -Wl,--gc-sections)
    libraries=("$tmp/runtime.a" -lm -ldl -lpthread)
    shared=(-shared abi/*.c "-Wl,--version-script=$tmp/exports" -Wl,-soname,libtranscribe.so.0.6 -Wl,-z,defs)
fi

# Opt in on native developer builds. Cross builds never need to run target code.
if [[ ${TRANSCRIBE_ABI_TESTS:-0} == 1 ]]; then
    "${CC:-clang}" "${flags[@]}" abi/tests/stream.c abi/results.c abi/types.c -o "$tmp/test-stream"
    "$tmp/test-stream"
    "${CC:-clang}" "${flags[@]}" abi/tests/leases.c abi/model.c "${libraries[@]}" -o "$tmp/test-leases"
    "$tmp/test-leases"
fi

"${CC:-clang}" "${flags[@]}" "${shared[@]}" "${libraries[@]}" -o "$tmp/library"
mv "$tmp/library" "$output"

# Apps linked against the library look for the name inside it.
if [[ $(uname) != Darwin ]]; then
    [[ $(basename "$output") == libtranscribe.so.0.6 ]] ||
        ln -sfn "$(basename "$output")" "$(dirname "$output")/libtranscribe.so.0.6"
    if [[ ${TRANSCRIBE_ABI_TESTS:-0} == 1 ]]; then
        "${CC:-clang}" -std=gnu23 -I"$include" abi/tests/context.c "$output" -ldl -o "$tmp/test-context"
        LD_LIBRARY_PATH=$(dirname "$output"):${LD_LIBRARY_PATH:-} "$tmp/test-context"
    fi
fi
