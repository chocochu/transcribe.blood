"""Pinned TDT model and inputs. Only running this file may download weights."""

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import wave
from array import array
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
UPSTREAM = ROOT / ".phase0/upstream"
STOCK = ROOT / ".phase0/build/src/libtranscribe.dylib"
PROBE = ROOT / ".phase0/probe/src/libtranscribe.dylib"
WORK = ROOT / ".m4/launch"
NATIVE = ROOT / ".native/bin/libtranscribe.dylib"
MODEL = WORK / "models/tdt.gguf"
COMMIT = "fcdf11ce393741db1bf7a84c9d3b6d74c6684866"
REVISION = "d8d8c32cb2017c57e5307767343e97870f8a7f53"
SHA256 = "5859f77944efcd8eafa23a6350731960b2b55b2203df51f319665c807d802cc7"
SHORT = "turn-complete-en"


def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def is_stock_binary(path):
    digest = file_sha(path)
    return any(lib.exists() and file_sha(lib) == digest for lib in (STOCK, PROBE))


def verify_model(download=False):
    git = ["git", "--no-optional-locks", "-C", UPSTREAM]
    current = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    if current != COMMIT or subprocess.check_output([*git, "status", "--porcelain"]):
        raise ValueError(f"Expected a clean transcribe.cpp v0.6.0 at {UPSTREAM}")
    catalog = json.loads((UPSTREAM / "catalog/parakeet-tdt-0.6b-v3.json").read_text())
    (entry,) = (d for d in catalog["downloads"] if d["quant"] == "Q8_0")
    size = entry["size_bytes"]

    def verify(path):
        if path.stat().st_size != size or file_sha(path) != SHA256:
            raise ValueError(f"{path} is not the pinned {size}-byte TDT Q8_0 model")

    if MODEL.exists() or not download:
        verify(MODEL)
        return
    url = f"https://huggingface.co/{catalog['published_repo']}/resolve/{REVISION}/{entry['filename']}"
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    cache = WORK / "tdtref"
    cache.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=cache) as tmp:
        curl = ["curl", "-fsSL", "--retry", "4", "--connect-timeout", "20", "--max-filesize", str(size)]
        subprocess.run([*curl, "--speed-limit", "1000", "--speed-time", "60", url], stdout=tmp, check=True)
        verify(Path(tmp.name))
        os.link(tmp.name, MODEL)  # Publish only complete, verified data. Never overwrite.


def labels():
    with (HERE / "labels.tsv").open(encoding="utf-8") as f:
        return {r["clip"]: r["reference"] for r in csv.DictReader(f, delimiter="\t")}


def recordings():
    """Convert the v0.6.0 sample files without resampling or removing silence."""
    if sys.byteorder != "little":
        raise ValueError("The fixtures require little-endian PCM")
    pcm = {}
    for name in (SHORT, *labels(), "silence"):
        path = UPSTREAM / "samples" / f"{name}.wav"
        with wave.open(str(path), "rb") as f:
            if f.getparams()[:3] != (1, 2, 16000):
                raise ValueError(f"Expected mono 16 kHz PCM16 in {path}")
            values = array("h", f.readframes(f.getnframes()))
            if len(values) != f.getnframes():
                raise ValueError(f"Short read in {path}")
            pcm[name] = array("f", (v / 32768 for v in values))
    pcm["cut-en"] = pcm["fleurs-en"][:39233]  # Stop mid-utterance, off the mel hop.
    pcm["error-159"] = pcm["silence"][:159]
    pcm["frame-160"] = pcm["silence"][:160]  # First valid mel hop.
    return pcm


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pcm-dir", type=Path, help="Also export or verify headerless f32le files")
    args = p.parse_args()
    verify_model(download=True)
    print(SHA256, MODEL)
    if args.pcm_dir:
        args.pcm_dir.mkdir(parents=True, exist_ok=True)
    for name, pcm in recordings().items():
        print(name, len(pcm), hashlib.sha256(pcm).hexdigest())
        if args.pcm_dir:
            path = args.pcm_dir / f"{name}.f32"
            if path.exists():
                if path.read_bytes() != pcm.tobytes():
                    raise ValueError(f"Unexpected existing PCM in {path}")
            else:
                with path.open("xb") as f:
                    pcm.tofile(f)
