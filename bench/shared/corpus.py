"""Read the public Cantonese and English test sets without extracting either archive."""

import concurrent.futures
import csv
import hashlib
import itertools
import random
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from array import array
from contextlib import contextmanager
from pathlib import Path

# Other folders import this file too.
sys.path.append(str(Path(__file__).resolve().parent))
from paths import DATASETS as DATA
from paths import LINUX

CV_URL = (
    "https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2/"
    "resolve/00d2d93efedca183fc034bdbf3e24ce2c211ccfd/raw.zip"
)
CV_INDEX_START = 4206168214
CV_SIZE = 4207664710
CV_INDEX_SHA = "5818caa70a37cf3186e839cef8da994e535e619e0df876da7ee1597e58344850"
TAIL_MS = 100
PACED = ("live", "long", "metal")
FRAME = 320  # 20 ms @ 16 kHz
SILENCE_MS = (1000, 3000, 6000)
ROOM_TAILS = ("cv_00158", "cv_01169", "cv_02500", "cv_09363", "cv_10185", "cv_15081")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def is_expected(raw, row):
    if digest(raw) == row["sha256"]:
        return True
    # FFmpeg resamples to slightly different values on x86, so the hashes from a
    # Mac can't match there. The archive's CRC covers the source audio, and this
    # catches a file that is empty or was cut short.
    whole = len(raw) >= int(row["end_ms"]) * 32 and len(raw) % 2 == 0
    return LINUX and row["id"].startswith("cv_") and whole and any(raw)


def byte_range(start, stop):
    data = subprocess.check_output(
        [
            "curl",
            "-fsSL",
            "--retry",
            "4",
            "--max-time",
            "60",
            "--max-filesize",
            str(stop - start),
            "--range",
            f"{start}-{stop - 1}",
            CV_URL,
        ]
    )
    if len(data) != stop - start:
        raise ValueError(f"Bad response for byte range {start}-{stop - 1}")
    return data


def cv_labels():
    labels = {}
    for line in (DATA / "cc.list").read_text().splitlines():
        name, speaker, _, text = line.split("|", 3)
        labels[Path(name).stem] = (speaker, text.strip(" ⠀"))
    return labels


@contextmanager
def common_voice_archive():
    # Keep the official directory and CRC checks. A sparse file lets ZipFile
    # read the selected members without transferring four GB of other audio.
    index = DATA / "zip-index"
    if not index.exists():
        index.write_bytes(byte_range(CV_INDEX_START, CV_SIZE))
    directory = index.read_bytes()
    if digest(directory) != CV_INDEX_SHA:
        raise ValueError("Unexpected Common Voice archive directory")
    with tempfile.TemporaryFile(dir=DATA) as sparse:
        sparse.seek(CV_INDEX_START)
        sparse.write(directory)
        sparse.seek(0)
        with zipfile.ZipFile(sparse) as z:
            yield sparse, z


def fetch_common_voice(ids):
    out = DATA / "raw"
    out.mkdir(exist_ok=True)
    missing = sorted("raw/" + clip + ".wav" for clip in ids if not (out / f"{clip}.wav").exists())
    if not missing:
        return
    with common_voice_archive() as (sparse, z):
        offsets = [m.header_offset for m in z.infolist()] + [CV_INDEX_START]
        end = dict(itertools.pairwise(offsets))

        def member(name):
            pos = z.getinfo(name).header_offset
            return name, pos, byte_range(pos, end[pos])

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for name, pos, chunk in pool.map(member, missing):
                sparse.seek(pos)
                sparse.write(chunk)
                (out / Path(name).name).write_bytes(z.read(name))


def libri_audio(ids):
    """Only read the selected FLAC records. Never unpack paths from the tar."""
    with tarfile.open(DATA / "test-clean.tar.gz", "r|gz") as tar:
        for member in tar:
            name = Path(member.name)
            if name.suffix == ".flac" and name.stem in ids:
                yield name.stem, tar.extractfile(member).read()


def pcm16(source):
    return decode_audio(source, "s16le")


def decode_audio(source, fmt):
    return subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            "pipe:0",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            fmt,
            "pipe:1",
        ],
        input=source,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout


def manifest(suite=None):
    with Path(__file__).with_name("clips.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    result = {r["id"]: r for r in rows}
    if len(result) != len(rows):
        raise ValueError("Duplicate recording ID")
    if suite == "long":
        # Stress only. Take the longest 9–12 s pair per speaker, in source order.
        pairs = {}
        mixed = [r for r in rows if r["group"] == "mix"]
        for a, b in itertools.combinations(mixed, 2):
            if a["speaker"] != b["speaker"]:
                continue
            end = int(a["end_ms"]) + TAIL_MS + 200 + int(b["end_ms"])
            k = a["speaker"]
            if 9000 <= end <= 12000 and (k not in pairs or end > pairs[k]["end_ms"]):
                pairs[k] = {
                    "id": a["id"] + "+" + b["id"],
                    "group": "mix",
                    "speaker": k,
                    "split": a["split"],
                    "text": a["text"] + " " + b["text"],
                    "end_ms": end,
                    "parts": (a, b),
                }
        return {r["id"]: r for r in pairs.values()}
    return result


def samples(row, full=False):
    if "parts" in row:
        a, b = row["parts"]
        return samples(a) + array("f", [0]) * (200 * 16) + samples(b)
    raw = (DATA / "full" / row["id"]).read_bytes()
    if not is_expected(raw, row):
        raise ValueError(f"PCM mismatch for {row['id']}")
    if not full:
        n_bytes = (int(row["end_ms"]) + TAIL_MS) * 32
        raw = raw[:n_bytes].ljust(n_bytes, b"\0")
    return array("f", (s / 32768 for s in array("h", raw)))


def controls():
    for ms in SILENCE_MS:
        yield f"silence-{ms}", array("f", [0]) * (16 * ms)
        rng = random.Random(ms)
        yield f"noise-{ms}", array("f", (rng.uniform(-0.01, 0.01) for _ in range(16 * ms)))
    # One second of recorded room sound from six distinct speakers. Keep
    # levels unchanged. Start 200 ms after the marked end of speech.
    refs = manifest()
    for k in ROOM_TAILS:
        start = (int(refs[k]["end_ms"]) + 200) * 16
        clip = samples(refs[k], full=True)[start : start + 16000]
        if len(clip) != 16000 or not any(clip):
            raise ValueError(f"Invalid room control from {k}")
        yield f"room-{k}", clip


def conditions(model, group, suite):
    if suite == "long":
        return [("yue", 0)] if group == "mix" and model == "hk17" else []
    if suite == "metal":
        # Repeat only the English comparison with the timestamp observer.
        if model != "unified" or group != "en":
            return []
        suite = "live"
    if model == "unified":
        if group not in ("en", "control"):
            return []
        return [("en", ms) for ms in ([0, 160, 320] if suite == "live" else [0])]
    # Measure known language as a controlled comparison and auto as a single
    # setting across languages. Also test forcing Cantonese on English alone.
    modes = [("en" if group == "en" else "yue", 0)]
    if suite == "offline" or (suite == "live" and model == "hk17"):
        modes.append((None, 0))
    if suite == "offline" and group == "en":
        modes.append(("yue", 0))
    return modes


def prepare_english(ids):
    """Materialize only the selected LibriSpeech clips from test-clean."""
    full = DATA / "full"
    full.mkdir(exist_ok=True)
    missing = {key for key in ids if not (full / key).exists()}
    if missing:
        for key, flac in libri_audio(missing):
            (full / key).write_bytes(pcm16(flac))


def prepare():
    records = manifest()
    full = DATA / "full"
    full.mkdir(exist_ok=True)
    # Without a hash to check these against on Linux, convert them again every time.
    missing = [k for k in records if not (full / k).exists() or (LINUX and k.startswith("cv_"))]
    common = [k for k in missing if k.startswith("cv_")]
    english = set(missing) - set(common)
    fetch_common_voice(common)
    for k in common:
        (full / k).write_bytes(pcm16((DATA / "raw" / (k + ".wav")).read_bytes()))
    prepare_english(english)
    labels = cv_labels()
    for k, row in records.items():
        if k.startswith("cv_") and labels[k] != (row["speaker"], row["text"]):
            raise ValueError(f"Unexpected source label for {k}")
        if not is_expected((full / k).read_bytes(), row):
            raise ValueError(f"Unexpected PCM for {k}. Check the source and FFmpeg version.")
    print(f"Verified {len(records)} labeled clips.")


if __name__ == "__main__":
    prepare()
