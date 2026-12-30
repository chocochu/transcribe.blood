#!/usr/bin/env bash
# Build the site into dist/. Usage: bash site/build.sh [ORIGIN] [BASE_PATH]
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.blood/bin:$PATH"

# Blood needs a WebAssembly linker. Rust ships one, so fall back to that.
if [ -z "${BLOOD_WASM_LD:-}" ] && ! command -v wasm-ld >/dev/null; then
    root=$(rustc --print sysroot 2>/dev/null || true)
    ld=$(find "$root/lib/rustlib" -path '*/gcc-ld/wasm-ld' 2>/dev/null | head -1 || true)
    [ -n "$ld" ] || { echo "site: install a WebAssembly linker with 'brew install lld'" >&2; exit 1; }
    export BLOOD_WASM_LD=$ld
fi

mkdir -p target
blood pkg fetch
blood --frozen build replay.bw_call -o target/replay.wasm --emit cdylib --target wasm32-unknown-unknown --opt z --lto full
blood --frozen build pages.main -o target/pages
target/pages dist "${1:-}" "${2:-}"
