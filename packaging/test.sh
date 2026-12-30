#!/bin/bash
# Exercise both the producer and the installed files.
set -euo pipefail
if [[ $# != 1 && ( $# != 2 || ${2:-} != --verify-source ) ]]; then
    echo 'usage: bash packaging/test.sh PRODUCTS [--verify-source]' >&2
    exit 2
fi
products=$1
shift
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
diff -r .phase0/upstream/include "$scratch/$name/include"
cmp LICENSE "$scratch/$name/LICENSE"
cmp THIRD_PARTY.md "$scratch/$name/licenses/THIRD_PARTY.md"
cmp .phase0/upstream/src/third_party/miniz/LICENSE "$scratch/$name/licenses/miniz/LICENSE"
cmp "$products/transcribe" "$scratch/$name/bin/transcribe"
cmp "$products/libtranscribe.dylib" "$scratch/$name/lib/libtranscribe.dylib"
inputs="$scratch/$name/provenance/inputs.txt"
if [[ $# == 1 ]]; then
    grep -Fxq "Engine source: $(git rev-parse HEAD)" "$inputs"
    printf 'damage' >> "$scratch/inputs/libtranscribe.dylib"
    if python3 -B packaging/package.py --verify-source "$scratch/inputs" "$scratch/mismatch" >"$scratch/log" 2>&1; then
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
cp .phase0/build/src/libtranscribe.dylib "$scratch/inputs/"
if python3 -B packaging/package.py "$scratch/inputs" "$scratch/rejected" >"$scratch/log" 2>&1; then
    echo "Accepted the stock library" >&2
    exit 1
fi
grep -q 'unexpected dependency .*libggml' "$scratch/log" || { cat "$scratch/log" >&2; exit 1; }
test ! -e "$scratch/rejected"
test -z "$(find "$scratch" -name 'transcribe rehearsal *')"
echo "Package checks passed"
