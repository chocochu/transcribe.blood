#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PATH="$HOME/.blood/bin:$PATH"
command -v blood >/dev/null || { echo "Install the Blood version pinned in workspace.blood first" >&2; exit 1; }
bash bench/phase0/setup.sh --library-only

# Match the locally built Metal dylib instead of Blood's macOS 15 default.
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-$(sw_vers -productVersion)}"

# The compiler accepts regular, package-local link inputs. Give the link
# copy the stock library's absolute name so temporary test binaries work too.
vendor=bench/reference/vendor
mkdir -p "$vendor/include/transcribe" "$vendor/lib" .m1/bin
cp .phase0/upstream/include/transcribe.h "$vendor/include/"
cp .phase0/upstream/include/transcribe/parakeet.h "$vendor/include/transcribe/"
cp -L .phase0/build/src/libtranscribe.dylib "$vendor/lib/libtranscribe.dylib"
install_name_tool -id "$PWD/.phase0/build/src/libtranscribe.0.6.dylib" "$vendor/lib/libtranscribe.dylib"

blood pkg fetch
blood --frozen build reference.main -o .m1/bin/transcribe
blood --frozen build reference.play.main -o .m1/bin/replay
