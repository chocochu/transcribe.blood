#!/usr/bin/env bash
# Build the same packages on the hosted PR runner and on the release Mac.
set -euo pipefail
scratch=$(mktemp -d "${RUNNER_TEMP:?}/transcribe.XXXXXXXX")
# Keep the runner's caches, compiler and build products out of the user's checkout and home.
export HOME="$scratch/home" BLOOD_CPU=generic MACOSX_DEPLOYMENT_TARGET=15.0
version=$(sed -n 's/.*toolchain: "\([0-9.]*\)".*/\1/p' workspace.blood)
archive="blood-$version-macos-arm64.tar.gz"
export TRANSCRIBE_BLOOD_DIR="$HOME/.blood/toolchains/v$version"
mkdir -p "$TRANSCRIBE_BLOOD_DIR" "$scratch/bin"
curl -fsSL --retry 3 "https://github.com/anomalyco/blood/releases/download/v$version/$archive" -o "$scratch/$archive"
# macos-arm64 from the pinned Blood release's SHA256SUMS.txt
echo "67037f4b13d6e8eacfd9f320dac2a02f9f6fe393263bed06d02ba281db2d9ee1  $scratch/$archive" | shasum -a 256 -c -
tar -xzf "$scratch/$archive" -C "$TRANSCRIBE_BLOOD_DIR"
export PATH="$TRANSCRIBE_BLOOD_DIR:$PATH"

blood pkg fetch
bash bench/shared/setup.sh --library-only
blood --frozen test src cmd abi native/weights native/silero native/tiny native/engine
blood --frozen check
blood --frozen lint
blood --frozen build asr.main --release --offline -o "$scratch/bin/transcribe"
TRANSCRIBE_ABI_TESTS=1 bash abi/build.sh "$scratch/bin/libtranscribe.dylib"
bash packaging/check_seal.sh "$scratch/bin/transcribe" "$scratch/bin/libtranscribe.dylib"
bash packaging/test.sh "$scratch/bin" --verify-source
python3 -B packaging/package.py --release-tag "${RELEASE_TAG:?}" "$scratch/bin" "$scratch/dist"
mkdir dist-upload
cp "$scratch/dist/"*.tar.gz "$scratch/dist/"*.sha256 dist-upload/
