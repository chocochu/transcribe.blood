#!/bin/bash
# Fetch the pinned models and recordings, then prepare and verify the recordings.
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p .bench/{models,datasets}
while read -r sha file url; do
    dest=".bench/$file"
    if [[ ! -e "$dest" ]]; then
        echo "Fetching $file"
        curl -fsSL --retry 4 --connect-timeout 20 --speed-time 60 --speed-limit 1000 \
            -C - -o "$dest.part" "$url"
        echo "$sha  $dest.part" | shasum -a 256 -c -
        mv "$dest.part" "$dest"
    else
        echo "$sha  $dest" | shasum -a 256 -c -
    fi
done < bench/shared/sources.txt
if command -v uv >/dev/null; then
    uv run --no-project --python 3.13 python bench/shared/corpus.py
else
    python3 bench/shared/corpus.py
fi
