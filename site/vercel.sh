#!/usr/bin/env bash
# Vercel builds from the repository root on x86-64 Amazon Linux 2023.
set -euo pipefail

# Vercel skips on exit 0. The Scoop commit follows publication of all downloads.
if [[ ${1:-} == --ignore ]]; then
    published=$(sed -nE 's/^[[:space:]]*"version":[[:space:]]*"([0-9]+\.[0-9]+\.[0-9]+)",?$/\1/p' bucket/transcribe-blood.json) || exit 0
    [[ -n $published ]] || exit 0
    if [[ $(head -n 1 RELEASE_NOTES.md) == "# transcribe.blood $published" ]]; then exit 1; fi
    echo "Waiting for the new release. The published CLI is v$published."
    exit 0
fi

dnf install -y -q clang19 lld19
version=$(sed -n 's/.*toolchain: "\([^"]*\)".*/\1/p' site/workspace.blood)
archive="blood-$version-linux-x86_64.tar.gz"
tools=$(mktemp -d)
# From SHA256SUMS.txt in the Blood 0.0.28 release.
sha256=6722f48ec0407017595c0539682077132385607710f1657e3766884a6483365b
curl -fsSL --retry 3 "https://github.com/anomalyco/blood/releases/download/v$version/$archive" -o "$tools/$archive"
echo "$sha256  $tools/$archive" | sha256sum -c -
tar -xzf "$tools/$archive" -C "$tools"
export PATH="$tools:/usr/lib64/llvm19/bin:$PATH"

bash site/build.sh https://transcribe-blood.chocology.dev
cd site
blood --frozen test
