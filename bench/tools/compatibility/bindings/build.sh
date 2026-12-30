#!/bin/bash
# Build the v0.6.0 examples against stock once, outside the GPU queue.
set -euo pipefail
if [[ $# != 1 ]]; then echo "usage: bash $0 NEW_DIRECTORY" >&2; exit 2; fi
root=$(cd "$(dirname "$0")/../../../.." && pwd)
stock=$root/.bench/cpp/build
pin=fcdf11ce393741db1bf7a84c9d3b6d74c6684866
for tool in git node npm cargo swift xcodebuild otool; do
    command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 2; }
done
node -e 'if (Number(process.versions.node.split(".")[0]) < 22) throw Error("Need Node 22+")'
xcodebuild -version
cargo --version
swift --version
node --version
npm --version
mkdir "$1"
cd "$1"
work=$PWD
git -C "$root/.bench/cpp/source" archive "$pin" Cargo.toml Cargo.lock include \
    bindings/{rust,swift,typescript} samples/jfk.wav | tar -x

# The lock omits the optional @transcribe-cpp providers. Install its locked
# dependencies in the parent, leaving the actual package and Koffi intact.
export npm_config_cache=$work/cache/npm
cp bindings/typescript/package{,-lock}.json .
npm pkg delete optionalDependencies
npm ci --ignore-scripts --no-audit --no-fund
npm --prefix bindings/typescript run build

# Give the sys crate the stock CMake build's shared install layout.
export TRANSCRIBE_DIR=$work/prefix CARGO_HOME=$work/cache/cargo CARGO_TARGET_DIR=$work/target
mkdir -p prefix/lib
ln -s "$work/include" prefix/include
ln -s "$stock/transcribe-link.json" "$stock/src/libtranscribe"{,.0.6}.dylib prefix/lib/
cargo build --locked -j 2 -p transcribe-cpp --features shared --example transcribe-file --example streaming

# The unchanged SwiftPM binaryTarget needs a local XCFramework. Only the
# Clang module map is new. All declarations come from the stock umbrella.
printf '%s\n' 'module CTranscribe { header "transcribe/extensions.h" export * }' > include/module.modulemap
cp -L "$stock/src/libtranscribe.dylib" .
export TRANSCRIBE_XCFRAMEWORK_PATH=build-apple/TranscribeCpp.xcframework
xcodebuild -create-xcframework -library "$work/libtranscribe.dylib" -headers "$work/include" \
    -output "$work/bindings/swift/$TRANSCRIBE_XCFRAMEWORK_PATH"
swift build --package-path bindings/swift --jobs 2 --cache-path "$work/cache/swift"
for exe in {target/debug/examples,bindings/swift/.build/debug}/{transcribe-file,streaming} \
           bindings/swift/.build/debug/batch; do
    otool -L "$exe" | grep -F '@rpath/libtranscribe.0.6.dylib'
done
