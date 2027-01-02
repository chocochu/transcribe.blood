#!/usr/bin/env bash
# Build the site into out/. Usage: bash site/build.sh [ORIGIN]
# Or show it while you write, on http://localhost:3000: bash site/build.sh dev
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

results=../bench/results
# Compile the table and the race transcript into their respective modules.
embed() {
    printf '/// Written by build.sh from %s.\nnamespace %s\n\npriv const %s: str = r#"' "$3" "$1" "$2"
    cat "$3"
    echo '"#'
}
embed preview RESULTS "$results/benchmarks.tsv" > grid/data.blood
embed home READING public/home/reading.txt > home/data.blood

mkdir -p target
blood pkg fetch
builds=()
for module in grid home links; do
    blood --frozen build "$module" -o "target/$module.wasm" --target wasm32-unknown-unknown --emit cdylib --opt z --lto full &
    builds+=("$!")
done
blood --frozen build pages.main -o target/pages
for pid in "${builds[@]}"; do wait "$pid"; done
install -m 0644 target/links.wasm public/links.wasm
install -m 0644 target/home.wasm public/home/home.wasm

# The table's frame, as Bloody expects a live view, with the browser side of Blood's UI library.
cached() { blood pkg info "$1" | sed -n 's/^ *cached: *//p'; }
rm -rf .bloody/ui public/data public/licenses
mkdir -p .bloody/ui/benchmarks .bloody/ui/host public/data public/licenses
install -m 0644 target/grid.wasm .bloody/ui/benchmarks/surface.wasm
install -m 0644 grid/frame.html .bloody/ui/benchmarks/index.html
for file in abi trap host window render editor; do
    install -m 0644 "$(cached ui.web)/js/$file.js" .bloody/ui/host/
done
install -m 0644 "$(cached ui)/linux/shaders.wgsl.inc" .bloody/ui/host/ui.wgsl

install -m 0644 "$results"/{files-0.3.0,paired-live,files-0.4.0,files-acft-0.4.0,live-0.4.0,whisperedAudio-0.4.0,fleurs-0.4.0,qwen-unified-0.4.0,benchmarks,parakeet-57fe6d9}.tsv public/data/
install -m 0644 ../bench/tools/latency/dictation/qwen-live.tsv public/data/
install -m 0644 "$results/rc-live.tsv" public/data/dictation-c81a4de.tsv
install -m 0644 "$results/rc-api.tsv" public/data/transcription-c81a4de.tsv
install -m 0644 "$results/rc-full.tsv" public/data/file-totals-c81a4de.tsv
install -m 0644 "$results/rc-checkpoints.tsv" public/data/checkpoints-c81a4de.tsv
install -m 0644 "$results/cohere-whisper-8fb9f66.tsv" public/data/
install -m 0644 "$results/whisper-0eb0d1e.tsv" public/data/

install -m 0644 ../LICENSE public/licenses/transcribe.blood-LICENSE.txt
install -m 0644 serumui/LICENSE public/licenses/serumui-LICENSE.txt
for name in blood bloody; do
    install -m 0644 "vendor/$name-LICENSE" "public/licenses/$name-LICENSE.txt"
done

if [ "${1:-}" = dev ]; then exec target/pages dev; fi
SITE_ORIGIN=${1:-} target/pages build
