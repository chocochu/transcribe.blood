#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../../.."
export PATH="$HOME/.blood/bin:$PATH"
command -v blood >/dev/null || { echo "Install the Blood version pinned in workspace.blood first" >&2; exit 1; }
bash bench/shared/setup.sh --library-only

# Match the locally built Metal dylib instead of Blood's macOS 15 default.
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-$(sw_vers -productVersion)}"

# The compiler accepts regular, package-local link inputs. Give the link
# copy the stock library's absolute name so temporary test binaries work too.
vendor=bench/tools/latency/reference/vendor
mkdir -p "$vendor/include/transcribe" "$vendor/lib" .bench/cpp/bin
cp .bench/cpp/source/include/transcribe.h "$vendor/include/"
cp .bench/cpp/source/include/transcribe/parakeet.h "$vendor/include/transcribe/"
cp -L .bench/cpp/build/src/libtranscribe.dylib "$vendor/lib/libtranscribe.dylib"
install_name_tool -id "$PWD/.bench/cpp/build/src/libtranscribe.0.6.dylib" "$vendor/lib/libtranscribe.dylib"

blood pkg fetch
blood --frozen build reference.main -o .bench/cpp/bin/transcribe
blood --frozen build reference.play.main -o .bench/cpp/bin/replay
