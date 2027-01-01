#!/usr/bin/env bash
# Run for the PR candidate and again after signing, when the Mac CLI digest changes.
set -euo pipefail
python3 -B packaging/package.py --assemble-release "$RELEASE_TAG" dist "$@"
(cd dist && shasum -a 256 --check --strict SHA256SUMS)
python3 -B packaging/manifests.py --version "${RELEASE_TAG#v}" dist/SHA256SUMS manifests
ruby -c manifests/homebrew/Formula/transcribe-blood.rb
python3 -m json.tool manifests/scoop/bucket/transcribe-blood.json >/dev/null
