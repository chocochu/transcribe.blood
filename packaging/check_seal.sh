#!/usr/bin/env bash
# Verify that the CLI and C library declare no Blood .Net capability,
# import zero network symbols, and link only Apple system libraries.
# Usage: bash packaging/check_seal.sh [CLI_PATH] [DYLIB_PATH]
set -euo pipefail
cd "$(dirname "$0")/.."

cli="${1:-./transcribe}"
dylib="${2:-}"

[ -f "$cli" ] && [ -x "$cli" ] || { echo "seal: missing executable $cli (build with: blood --frozen build asr.main --release -o ./transcribe)" >&2; exit 1; }

# 1. Verify no package in the engine, CLI, or ABI declares .Net.
rc=0
hits=$(grep -nE '\.Net\b' src/package.blood cmd/package.blood abi/package.blood native/*/package.blood) || rc=$?
if [ "$rc" -eq 0 ]; then
    echo "seal: network capability declared:" >&2
    echo "$hits" >&2
    exit 1
fi
[ "$rc" -eq 1 ] || { echo "seal: capability grep failed (exit $rc)" >&2; exit 1; }

bad='_?(socket|socketpair|connect|bind|listen|accept|getaddrinfo|gethostbyname|send|sendto|sendmsg|recv|recvfrom|recvmsg)(@.*)?$|CFNetwork|NSURL'

check_bin() {
    local target="$1"
    local is_dylib="$2"
    local syms names sym_hits libs paths extra rc

    syms=$(nm -u "$target") || { echo "seal: nm failed on $target" >&2; exit 1; }
    [ -n "$syms" ] || { echo "seal: nm returned no undefined symbols for $target" >&2; exit 1; }
    names=$(printf '%s\n' "$syms" | awk '{print $NF}')
    rc=0
    sym_hits=$(printf '%s\n' "$names" | grep -E "^($bad)") || rc=$?
    if [ "$rc" -eq 0 ]; then
        echo "seal: network symbols in $target:" >&2
        echo "$sym_hits" >&2
        exit 1
    fi
    [ "$rc" -eq 1 ] || { echo "seal: symbol scan failed on $target (exit $rc)" >&2; exit 1; }

    libs=$(otool -L "$target") || { echo "seal: otool failed on $target" >&2; exit 1; }
    if [ "$is_dylib" = "1" ]; then
        paths=$(printf '%s\n' "$libs" | tail -n +3 | awk '{print $1}')
    else
        paths=$(printf '%s\n' "$libs" | tail -n +2 | awk '{print $1}')
    fi
    [ -n "$paths" ] || { echo "seal: otool listed no linked libraries for $target" >&2; exit 1; }
    rc=0
    extra=$(printf '%s\n' "$paths" | grep -vE '/(Metal|Foundation|CoreFoundation|libSystem\.B\.dylib|libobjc\.A\.dylib)$') || rc=$?
    if [ "$rc" -eq 0 ]; then
        echo "seal: unexpected linked library in $target:" >&2
        echo "$extra" >&2
        exit 1
    fi
    [ "$rc" -eq 1 ] || { echo "seal: library scan failed on $target (exit $rc)" >&2; exit 1; }
}

check_bin "$cli" 0
if [ -n "$dylib" ]; then
    [ -f "$dylib" ] || { echo "seal: missing library $dylib" >&2; exit 1; }
    check_bin "$dylib" 1
    echo "seal ok: 0 .Net caps, 0 network symbols in $cli and $dylib"
else
    echo "seal ok: 0 .Net caps, 0 network symbols in $cli"
fi
