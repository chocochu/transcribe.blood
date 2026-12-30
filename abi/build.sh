#!/bin/bash
# Build from the workspace root with the matching v0.6.0 public headers.
set -euo pipefail
if [[ $# -lt 1 ]]; then
    echo 'usage: bash abi/build.sh [build.py flags...] path/to/libtranscribe.{dylib,so,dll}' >&2
    exit 2
fi
exec python3 -B "$(dirname "$0")/build.py" "$@"
