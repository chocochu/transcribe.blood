#!/usr/bin/env bash
# Vercel builds from the repository root on x86-64 Amazon Linux 2023.
set -euo pipefail

dnf install -y -q clang19 lld19
version=$(sed -n 's/.*toolchain: "\([^"]*\)".*/\1/p' site/workspace.blood)
archive="blood-$version-linux-x86_64.tar.gz"
tools=$(mktemp -d)
# From SHA256SUMS.txt in the Blood 0.0.26 release.
sha256=48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6
curl -fsSL --retry 3 "https://github.com/anomalyco/blood/releases/download/v$version/$archive" -o "$tools/$archive"
echo "$sha256  $tools/$archive" | sha256sum -c -
tar -xzf "$tools/$archive" -C "$tools"
export PATH="$tools:/usr/lib64/llvm19/bin:$PATH"

bash site/build.sh https://transcribe-blood.chocology.dev
cd site
blood --frozen test
