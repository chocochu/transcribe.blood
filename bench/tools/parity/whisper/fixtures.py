"""Prepare the Whisper base Q8_0 checkpoint and reproducible 16 kHz inputs."""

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
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parents[2] / "shared"))
from paths import CPP, MODELS, REFERENCES, STOCK, SUFFIX, UPSTREAM
from paths import NATIVE as BUILDS

WORK = REFERENCES / "whisper"
MODEL = MODELS / "whisper.gguf"
CPU = CPP / f"whisper/src/libtranscribe{SUFFIX}"
PROBE = CPU.with_name(f"probe{SUFFIX}")
METAL = STOCK
METAL_PROBE = CPP / "whisper-metal-probe/src/libtranscribe.dylib"
NATIVE = BUILDS / f"libtranscribe{SUFFIX}"
COMMIT = "fcdf11ce393741db1bf7a84c9d3b6d74c6684866"
REVISION = "42fcd2077de47c36d779309e0e91b76ec620f56d"
SHA256 = "81c069428bc8a24551a8169cf31cf09bcfd9d4cf50389ae281323c9aa9648c81"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(download=False):
    git = ["git", "--no-optional-locks", "-C", UPSTREAM]
    if subprocess.check_output(
        [*git, "rev-parse", "HEAD"]
    ).decode().strip() != COMMIT or subprocess.check_output([*git, "status", "--porcelain"]):
        raise ValueError(f"Expected clean transcribe.cpp v0.6.0 at {UPSTREAM}")
    catalog = json.loads((UPSTREAM / "catalog/whisper-base.json").read_text())
    (entry,) = (item for item in catalog["downloads"] if item["quant"] == "Q8_0")
    size = entry["size_bytes"]

    def check(path):
        if path.stat().st_size != size or digest(path) != SHA256:
            raise ValueError(f"Expected {size}-byte multilingual Whisper base Q8_0 at {path}")

    if MODEL.exists() or not download:
        check(MODEL)
        return
    url = f"https://huggingface.co/{catalog['published_repo']}/resolve/{REVISION}/{entry['filename']}"
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=MODEL.parent) as tmp:
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "--retry",
                "4",
                "--max-filesize",
                str(size),
                "--connect-timeout",
                "20",
                "--max-time",
                "600",
                url,
            ],
            stdout=tmp,
            check=True,
        )
        check(Path(tmp.name))
        os.link(tmp.name, MODEL)  # Other readers can only see a complete, verified file.


@dataclass(frozen=True)
class Case:
    id: str
    audio: str
    hint: str = ""
    timestamps: str = "segment"
    translate: bool = False
    prefix: str = ""
    seed: int = 0
    logprob_thold: float = -1.0

    def request(self):
        return {k: v for k, v in asdict(self).items() if k not in ("id", "audio")}


def labels():
    with (HERE / "heldout.tsv").open() as f:
        return {r["audio"]: r["reference"] for r in csv.DictReader(f, delimiter="\t")}


CASES = [
    Case("jfk-en", "jfk", "en", "none"),
    Case("jfk-auto", "jfk"),
    Case("jfk-default", "jfk", timestamps="auto"),
    Case("jfk-prefix", "jfk", "en", "auto", prefix="And so my fellow Americans,"),
    Case("es-auto", "es"),
    Case("es-forced", "es", "es"),
    Case("es-wrong", "es", "en"),
    Case("es-translate", "es", "es", translate=True),
    Case("es-cut", "cut", "es"),
    Case("silence-auto", "silence"),
    Case("silence-gated", "silence", logprob_thold=-0.5),
    Case("noise-auto", "noise", seed=17),
    Case("dots-en", "dots", "en"),
    Case("dots-none", "dots", "en", "none"),
    Case("dots-at-30", "at-30", "en", "none"),
    Case("dots-over-30", "over-30", "en", "none"),
    Case("bad-language", "jfk", "zz"),
    Case("bad-word", "jfk", "en", "word"),
    Case("bad-token", "jfk", "en", "token"),
    Case("bad-prefix", "jfk", "en", prefix="And so"),
    Case("empty", "empty", "en"),
    Case("nonfinite", "nonfinite", "en"),
    Case("cancelled", "jfk", "en"),
    # Reserve these recordings for evaluation. Pin fallback sampling per utterance.
    *(Case(f"{clip}-auto", clip, seed=17) for clip in labels()),
]


def add_cases(parser):
    ids = [case.id for case in CASES]
    parser.add_argument(
        "--case",
        action="append",
        choices=ids,
        metavar="ID",
        help="Repeat to select from " + ", ".join(ids),
    )


@cache
def pcm(name):
    if sys.byteorder != "little":
        raise ValueError("Expected little-endian PCM")
    if name == "empty":
        return array("f")
    if name == "nonfinite":
        return array("f", [0] * 200 + [float("nan")])
    if name == "cut":
        return pcm("es")[:48237]  # Interrupted mid-utterance, off a 160-sample hop.
    if name in ("at-30", "over-30"):
        return pcm("dots")[: 480000 if name == "at-30" else 480160]
    source = "fleurs-es" if name == "es" else name
    with wave.open(str(UPSTREAM / "samples" / f"{source}.wav"), "rb") as w:
        if w.getparams()[:3] != (1, 2, 16000):
            raise ValueError(f"Expected mono 16 kHz PCM16 for {source}")
        samples = array("h", w.readframes(w.getnframes()))
        if len(samples) != w.getnframes():
            raise ValueError(f"Truncated {source}")
    return array("f", (x / 32768 for x in samples))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pcm-dir", type=Path, help="Export raw little-endian float32 to a new directory")
    args = p.parse_args()
    verify(download=True)
    print(SHA256, MODEL)
    if args.pcm_dir:
        args.pcm_dir.mkdir(parents=True)
        for name in dict.fromkeys(c.audio for c in CASES):
            (args.pcm_dir / f"{name}.f32").write_bytes(pcm(name).tobytes())
