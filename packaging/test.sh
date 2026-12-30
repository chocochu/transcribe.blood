#!/bin/bash
# Exercise both the producer and the installed files.
set -euo pipefail
if [[ $# != 1 && ( $# != 2 || ${2:-} != --verify-source ) ]]; then
    echo 'usage: bash packaging/test.sh PRODUCTS [--verify-source]' >&2
    exit 2
fi
products=$1
shift
if [[ ${1:-} == --verify-source ]]; then
    # Exercise the same verified downloads as a tag push, without touching Git refs.
    set -- --release-tag v0.1.0
fi
scratch=$(mktemp -d "${TMPDIR:-/tmp}/package test.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
name=transcribe.blood-macos-arm64
archive=$name.tar.gz

python3 -B packaging/package.py "$@" "$products" "$scratch/first"
mkdir "$scratch/inputs"
cp "$products/transcribe" "$products/libtranscribe.dylib" "$scratch/inputs/"
chmod 600 "$scratch/inputs/"*
touch -t 200001010000 "$scratch/inputs/"*
touch "$scratch/inputs/unrelated.gguf"
(umask 077; python3 -B packaging/package.py "$@" "$scratch/inputs" "$scratch/second")
diff -r "$scratch/first" "$scratch/second"

tar -xzf "$scratch/first/$archive" -C "$scratch"
diff -r .bench/cpp/source/include "$scratch/$name/include"
cmp LICENSE "$scratch/$name/LICENSE"
cmp THIRD_PARTY.md "$scratch/$name/licenses/THIRD_PARTY.md"
cmp .bench/cpp/source/src/third_party/miniz/LICENSE "$scratch/$name/licenses/miniz/LICENSE"
cmp "$products/transcribe" "$scratch/$name/bin/transcribe"
cmp "$products/libtranscribe.dylib" "$scratch/$name/lib/libtranscribe.dylib"
inputs="$scratch/$name/provenance/inputs.txt"
if [[ $# != 0 ]]; then
    grep -Fxq "Engine source: $(git rev-parse HEAD)" "$inputs"
    (cd "$scratch/first" && shasum -a 256 -cs SHA256SUMS)
    cmp packaging/INSTALL.md "$scratch/first/INSTALL.md"
    grep -Fxq "$(head -n 1 RELEASE_NOTES.md)" "$scratch/first/CHANGELOG.md"
    grep -Fxq '## Changelog for v0.1.0' "$scratch/first/CHANGELOG.md"
    tar -xzf "$scratch/first/transcribe-blood-0.1.0-arm64-macos.tar.gz" -C "$scratch"
    tar -xzf "$scratch/first/transcribe-blood-0.1.0-sdk-arm64-macos.tar.gz" -C "$scratch"
    cli="$scratch/transcribe-blood"
    sdk="$scratch/transcribe-blood-sdk"
    [[ ! -e "$cli/lib" && ! -e "$cli/include" && ! -e "$sdk/bin" ]]
    for package in "$cli" "$sdk"; do
        cmp LICENSE "$package/LICENSE"
        diff -r "$scratch/$name/licenses" "$package/licenses"
    done
    cmp "$products/transcribe" "$cli/bin/transcribe"
    "$cli/bin/transcribe" --help >/dev/null
    for folder in lib include provenance; do
        diff -r "$scratch/$name/$folder" "$sdk/$folder"
    done
    test "$(readlink "$sdk/lib/libtranscribe.0.6.dylib")" = libtranscribe.dylib
    test "$(readlink "$sdk/lib/libtranscribe.0.6.0.dylib")" = libtranscribe.dylib
    printf 'damage' >> "$scratch/inputs/libtranscribe.dylib"
    if python3 -B packaging/package.py "$@" "$scratch/inputs" "$scratch/mismatch" >"$scratch/log" 2>&1; then
        echo "Claimed a source match for different inputs" >&2
        exit 1
    fi
    grep -Fq 'lib/libtranscribe.dylib differs from the clean build' "$scratch/log" || { cat "$scratch/log" >&2; exit 1; }
    test ! -e "$scratch/mismatch"
else
    grep -Fq 'source revision is unverified' "$inputs"
fi
printf 'damage' >> "$scratch/first/$archive"
printf 'damage' >> "$scratch/$name/bin/transcribe"
if (cd "$scratch/first" && shasum -a 256 -cs "$archive.sha256"); then
    echo "Accepted damaged archive" >&2
    exit 1
fi
if (cd "$scratch/$name" && shasum -a 256 -cs SHA256SUMS); then
    echo "Accepted damaged installed file" >&2
    exit 1
fi

# A real stock build has matching symbols but brings in ggml.
cp .bench/cpp/build/src/libtranscribe.dylib "$scratch/inputs/"
if python3 -B packaging/package.py "$scratch/inputs" "$scratch/rejected" >"$scratch/log" 2>&1; then
    echo "Accepted the stock library" >&2
    exit 1
fi
grep -q 'unexpected dependency .*libggml' "$scratch/log" || { cat "$scratch/log" >&2; exit 1; }
test ! -e "$scratch/rejected"
test -z "$(find "$scratch" -name 'transcribe rehearsal *')"
echo "Package checks passed"
