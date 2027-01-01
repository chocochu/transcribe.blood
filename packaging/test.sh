#!/bin/bash
# Exercise both the producer and the installed files on macOS arm64 or Linux x86_64.
set -euo pipefail
if [[ $# != 1 && ( $# != 2 || ${2:-} != --verify-source ) ]]; then
    echo 'usage: bash packaging/test.sh PRODUCTS [--verify-source]' >&2
    exit 2
fi
products=$1
shift
version=$(awk 'NR == 1 { print $3; exit }' RELEASE_NOTES.md)
if [[ ${1:-} == --verify-source ]]; then
    # Exercise the same verified downloads as a tag push, without touching Git refs.
    set -- --release-tag "v$version"
fi

os=$(uname -s)
if [[ "$os" == Darwin ]]; then
    name=transcribe.blood-macos-arm64
    cli_asset=transcribe-blood-$version-arm64-macos.tar.gz
    sdk_asset=transcribe-blood-$version-sdk-arm64-macos.tar.gz
    lib=libtranscribe.dylib
    alias1=libtranscribe.0.6.dylib
    alias2=libtranscribe.0.6.0.dylib
    sha_check=(shasum -a 256 -cs)
elif [[ "$os" == Linux ]]; then
    name=transcribe.blood-linux-x86_64
    cli_asset=transcribe-blood-$version-x86_64-linux.tar.gz
    sdk_asset=transcribe-blood-$version-sdk-x86_64-linux.tar.gz
    lib=libtranscribe.so
    alias1=libtranscribe.so.0.6
    alias2=libtranscribe.so.0.6.0
    sha_check=(sha256sum --check --status)
else
    echo "Unsupported OS for packaging/test.sh: $os" >&2
    exit 1
fi

scratch=$(mktemp -d "${TMPDIR:-/tmp}/package test.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
archive=$name.tar.gz

python3 -B packaging/package.py "$@" "$products" "$scratch/first"
mkdir "$scratch/inputs"
cp "$products/transcribe" "$products/$lib" "$scratch/inputs/"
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
cmp "$products/$lib" "$scratch/$name/lib/$lib"
inputs="$scratch/$name/provenance/inputs.txt"
if [[ $# != 0 ]]; then
    grep -Fxq "Engine source: $(git rev-parse HEAD)" "$inputs"
    (cd "$scratch/first" && "${sha_check[@]}" SHA256SUMS)
    cmp packaging/INSTALL.md "$scratch/first/INSTALL.md"
    grep -Fxq "# Install transcribe.blood $version" "$scratch/first/INSTALL.md"
    grep -Fxq "$(head -n 1 RELEASE_NOTES.md)" "$scratch/first/CHANGELOG.md"
    grep -Fxq "## Changelog for v$version" "$scratch/first/CHANGELOG.md"
    tar -xzf "$scratch/first/$cli_asset" -C "$scratch"
    tar -xzf "$scratch/first/$sdk_asset" -C "$scratch"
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
    test "$(readlink "$sdk/lib/$alias1")" = "$lib"
    test "$(readlink "$sdk/lib/$alias2")" = "$lib"

    # Serve the candidate to the public installer without contacting GitHub.
    mkdir "$scratch/downloads"
    cp "$scratch/first/"{SHA256SUMS,"$cli_asset"} "$scratch/downloads/"
    cat > "$scratch/downloads/curl" <<'EOF'
#!/bin/sh
set -eu
while [ "$1" != -o ]; do shift; done
base=https://github.com/chocochu/transcribe.blood/releases
case "$3" in
    "$base/latest/download/SHA256SUMS"|"$base/download/v$expected_version/SHA256SUMS"|"$base/download/v$expected_version/$cli_asset")
        cp "$(dirname "$0")/${3##*/}" "$2" ;;
    *) echo "Unexpected download: $3" >&2; exit 1 ;;
esac
EOF
    chmod +x "$scratch/downloads/curl"
    (
        export HOME="$scratch/new user" PATH="$scratch/downloads:$PATH" cli_asset expected_version="$version"
        installed=$HOME/.local/bin/transcribe
        docs=$HOME/.local/share/doc/transcribe-blood
        sh < site/public/install.sh > "$scratch/log"
        grep -Fq "Installed transcribe.blood $version at " "$scratch/log"
        grep -Fq 'export PATH=' "$scratch/log"
        cmp "$cli/bin/transcribe" "$installed"
        diff -r "$cli/licenses" "$docs/licenses"
        "$installed" --help >/dev/null
        sh -s -- --version "$version" < site/public/install.sh

        reject_update() {
            if sh < site/public/install.sh > "$scratch/log" 2>&1; then
                echo "Expected installer to reject update: $1" >&2
                exit 1
            fi
            grep -Fq "$1" "$scratch/log" || { cat "$scratch/log" >&2; exit 1; }
            test -z "$(find "$HOME" -name '.transcribe-blood.*')"
        }
        mv "$docs/LICENSE" "$scratch/original"
        ln -s "$scratch/original" "$docs/LICENSE"
        reject_update 'Refusing to follow symlinks'
        mv -f "$scratch/original" "$docs/LICENSE"
        printf 'different program' > "$installed"
        reject_update 'Refusing to replace'
        grep -Fxq 'different program' "$installed"
        cp "$cli/bin/transcribe" "$installed"
        printf 'damage' >> "$scratch/downloads/$cli_asset"
        reject_update 'SHA-256 mismatch'
        cmp "$cli/bin/transcribe" "$installed"
    )

    # Exercise manifest generation across all three package managers (synthetic multi-platform sums).
    cp "$scratch/first/SHA256SUMS" "$scratch/all.sums"
    fake_sha=$(printf '0%.0s' {1..64})
    for asset in transcribe-blood-"$version"-{arm64-macos.tar.gz,x86_64-linux.tar.gz,x86_64-windows.zip}; do
        grep -Fq "  $asset" "$scratch/all.sums" || printf '%s  %s\n' "$fake_sha" "$asset" >> "$scratch/all.sums"
    done
    python3 -B packaging/manifests.py --version "$version" "$scratch/all.sums" "$scratch/manifests" >/dev/null
    if command -v ruby >/dev/null 2>&1; then
        ruby -c "$scratch/manifests/homebrew/Formula/transcribe-blood.rb" >/dev/null
    fi
    python3 -m json.tool "$scratch/manifests/scoop/bucket/transcribe-blood.json" >/dev/null
    test -f "$scratch/manifests/winget/manifests/c/chocochu/transcribe-blood/$version/chocochu.transcribe-blood.installer.yaml"

    printf 'damage' >> "$scratch/inputs/$lib"
    if python3 -B packaging/package.py "$@" "$scratch/inputs" "$scratch/mismatch" >"$scratch/log" 2>&1; then
        echo "Claimed a source match for different inputs" >&2
        exit 1
    fi
    grep -Fq "lib/$lib differs from the clean build" "$scratch/log" || { cat "$scratch/log" >&2; exit 1; }
    test ! -e "$scratch/mismatch"
else
    grep -Fq 'source revision is unverified' "$inputs"
fi
printf 'damage' >> "$scratch/first/$archive"
printf 'damage' >> "$scratch/$name/bin/transcribe"
if (cd "$scratch/first" && "${sha_check[@]}" "$archive.sha256"); then
    echo "Accepted damaged archive" >&2
    exit 1
fi
if (cd "$scratch/$name" && "${sha_check[@]}" SHA256SUMS); then
    echo "Accepted damaged installed file" >&2
    exit 1
fi

if [[ "$os" == Darwin && -f .bench/cpp/build/src/libtranscribe.dylib ]]; then
    # A real stock build has matching symbols but brings in ggml.
    cp .bench/cpp/build/src/libtranscribe.dylib "$scratch/inputs/"
    if python3 -B packaging/package.py "$scratch/inputs" "$scratch/rejected" >"$scratch/log" 2>&1; then
        echo "Accepted the stock library" >&2
        exit 1
    fi
    grep -q 'unexpected dependency .*libggml' "$scratch/log" || { cat "$scratch/log" >&2; exit 1; }
    test ! -e "$scratch/rejected"
fi
test -z "$(find "$scratch" -name 'transcribe rehearsal *')"
echo "Package checks passed"
