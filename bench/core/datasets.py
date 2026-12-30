"""Load the recordings a dataset names. All audio becomes mono 16 kHz samples in memory."""

import os
import struct
import sys
import wave
from array import array
from importlib.util import find_spec
from pathlib import Path

from core import config

TOOLS = config.ROOT / "bench/tools"
sys.path[:0] = [str(TOOLS / p) for p in ("throughput", "compatibility/swap", "accuracy", "latency/replay")]
import public
from files import recordings as dictation
from paths import DATASETS, UPSTREAM
from replay import manifest

SHARDS = ("ami", "earnings22", "voxpopuli")
# Scoring that uses the packages public.py lists, and its name there.
PACKAGED = {"english": "wer", "chinese": "cer", "mixed-numbers": "mixed"}


def seconds(packet):
    return (len(packet) - 4) / 4 / 16000


def packet(pcm):
    return struct.pack("<I", len(pcm)) + pcm.tobytes()


def write_wav(path, data):
    """Write 32-bit float samples, so nothing is rounded."""
    n = len(data) - 4
    header = struct.pack(
        "<4sI8sIHHIIHH4sI", b"RIFF", 36 + n, b"WAVEfmt ", 16, 3, 1, 16000, 64000, 4, 32, b"data", n
    )
    path.write_bytes(header + data[4:])


def has_corpus():
    return (DATASETS / "full").is_dir()


def sample(name):
    """A recording bundled with transcribe.cpp. `name:4` keeps the first four seconds."""
    name, _, length = name.partition(":")
    with wave.open(str(UPSTREAM / "samples" / f"{name}.wav"), "rb") as f:
        if f.getparams()[:3] != (1, 2, 16000):
            raise ValueError(f"Expected mono 16 kHz PCM16 for {name}")
        pcm = array("h", f.readframes(int(length) * 16000 if length else f.getnframes()))
    return packet(array("f", (s / 32768 for s in pcm)))


def folder(path, limit=None):
    """Your own recordings: audio files and a transcripts.tsv."""
    table = path / "transcripts.tsv"
    if not table.is_file():
        raise SystemExit(f"{path} needs a transcripts.tsv with `file name<TAB>transcript` lines")
    labels, audio = {}, {}
    for n, line in enumerate(table.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        name, tab, text = line.partition("\t")
        if not tab or name in labels or not (path / name).is_file():
            raise SystemExit(f"{table}:{n} needs a tab, and a file name that exists and appears once")
        labels[name] = text
        audio[name] = public.recording((path / name).read_bytes())[0]
        if len(audio) == limit:
            break
    return labels, audio


def load(source, limit=None):
    """Return each recording's human transcript, if it has one, and its audio."""
    if "samples" in source:
        labels, audio = {}, {k: sample(k) for k in source["samples"][:limit]}
    elif "path" in source:
        labels, audio = folder(config.path(source["path"]), limit)
    elif "public" in source:
        labels, found, _ = public.corpus(source["public"], limit)
        audio = {k: v[0] for k, v in found.items()}
    else:
        if not has_corpus():
            raise SystemExit("This needs the test recordings: bash bench/shared/setup.sh")
        _, keys, found = dictation({"en": "unified", "mix": "hk17"}[source["clips"]], smoke=False)
        rows, audio = manifest(), {k: found[k][0] for k in keys[:limit]}
        labels = {k: rows[k]["text"] for k in audio}
    if not audio:
        raise SystemExit("That dataset has no recordings")
    return labels, audio


def with_packages(kind, plan):
    """Restart under uv when the chosen datasets need packages this Python lacks."""
    if not any(
        p.source.get("public") in SHARDS or (kind == "accuracy" and p.source["scoring"] in PACKAGED)
        for p in plan.pairs
    ):
        return
    needed = ("cn2an", "opencc", "pyarrow", "whisper_normalizer")
    if all(map(find_spec, needed)):
        return
    if os.environ.get("BENCH_PACKAGES"):
        raise SystemExit(f"Missing one of these packages: {', '.join(needed)}")
    os.environ.update(BENCH_PACKAGES="1", PYTHONWARNINGS="ignore::SyntaxWarning")
    listed = Path(public.__file__).resolve()
    command = ["uv", "run", "--quiet", "--no-project", "--python", "3.13", "--with-requirements", listed]
    try:
        os.execvp("uv", [*map(str, command), "python", "-B", *sys.argv])
    except FileNotFoundError:
        raise SystemExit("This dataset needs uv: https://docs.astral.sh/uv") from None
