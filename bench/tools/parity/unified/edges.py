"""Check arbitrary Unified tails and multi-tile audio on a separate LibriSpeech recording."""

import argparse
import sys
from array import array
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE.parent),
    str(HERE.parents[2] / "tools/latency/replay"),
    str(HERE.parents[2] / "shared"),
]
from corpus import digest, libri_audio, pcm16
from paths import MODELS
from qwen.checkpoints import compare
from replay import write_wav

CLIP = "6930-75918-0003"
SHA = "bb2d2606b35016a2e4f6ad91a195605d323c7add07390822755831877a25707a"


def prepare(out):
    _, flac = next(libri_audio({CLIP}))
    raw = pcm16(flac)
    if digest(raw) != SHA:
        raise ValueError(f"Unexpected PCM for {CLIP}")
    pcm = array("f", (s / 32768 for s in array("h", raw)))
    out.mkdir(parents=True)
    # STFT normalization, subsampling, lookahead, sliding history, and two
    # encoder tile boundaries. A flush pads even a single real sample.
    sizes = {1, 159, 160, 319, 320, 321, len(pcm)}
    for pivot in (1280, 2560, 5120, 7680, 94720, 97280, 128 * 1280, 256 * 1280):
        sizes.update((pivot - 1, pivot, pivot + 1))
    plan = []
    for n in sorted(sizes):
        path = out / f"{CLIP}-{n}.wav"
        write_wav(path, pcm[:n])
        modes = ["flush"] if n < 320 else ["offline", "live", "flush"]
        for mode in modes:
            plan.append(
                {
                    "path": str(path),
                    "mode": mode,
                    "language": "auto",
                    "paced": False,
                    "idle_ms": 0,
                    "wake": False,
                }
            )
    return plan


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    compare(args.out, "unified", MODELS / "unified.gguf", prepare(args.out))
