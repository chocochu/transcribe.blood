"""Check dictation filters separately from raw Cantonese recognition."""

import argparse
import csv
import hashlib
import json
import math
import random
import subprocess
import sys
import tempfile
from array import array
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path

BENCH = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(BENCH / name) for name in ("tools/throughput", "tools/compatibility/swap", "shared")]
from check import check_library, check_source, model_hash, sha
from corpus import (
    DATA,
    common_voice_archive,
    controls,
    cv_labels,
    decode_audio,
    fetch_common_voice,
    manifest,
    pcm16,
)
from paths import MODELS, STOCK
from files import build_client, resident
from public import packet
from score import units

from bench.tools.latency.dictation.holdout import floats


def speech_sets():
    """Two speaker-disjoint checks. Choose every input before running a detector."""
    seen = {r["speaker"] for r in manifest().values()}
    labels = cv_labels()
    replies = {}
    for key, (speaker, text) in sorted(labels.items()):
        if speaker not in seen and 1 <= len(units(text)) <= 2:
            replies.setdefault(speaker, key)
    seen.update(replies)
    # In this pinned archive each file has a 78-byte header and mono PCM16 at
    # 44.1 kHz. Preselect by duration without downloading the whole archive.
    eligible = defaultdict(list)
    with common_voice_archive() as (_, archive):
        for key, (speaker, text) in sorted(labels.items()):
            if speaker not in seen and archive.getinfo(f"raw/{key}.wav").file_size <= 78 + 44100 * 2 * 3.5:
                eligible[speaker].append(key)
    rng = random.Random(1441)
    people = sorted(eligible)
    rng.shuffle(people)
    for speaker in people:
        rng.shuffle(eligible[speaker])
    # One recording per speaker before taking a second one.
    short = [eligible[s][i] for i in range(2) for s in people if i < len(eligible[s])][:700]
    if len(replies) != 95 or len(short) != 700:
        raise ValueError("Unexpected Common Voice selection")
    return {
        k: (group, labels[k][1])
        for group, keys in (("reply", replies.values()), ("short", short))
        for k in keys
    }


def rms(pcm):
    return math.sqrt(math.fsum(v * v for v in pcm) / len(pcm))


def mixture(voice, noise):
    # Add the first part of a desk recording at +10 dB signal-to-noise.
    # A single final gain avoids clipping without changing that ratio.
    noise = noise[: len(voice)]
    factor = rms(voice) / (math.sqrt(10) * rms(noise))
    mix = [x + factor * y for x, y in zip(voice, noise, strict=True)]
    scale = max(1, max(map(abs, mix)) / 0.999)
    return array("f", (v / scale for v in mix))


def desk(replies):
    # ESC-50, Karol J. Piczak, CC BY-NC 3.0. Opt-in research controls only.
    base = "https://raw.githubusercontent.com/karolpiczak/ESC-50/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6"

    def download(name):
        curl = ["curl", "-fsSL", "--retry", "3", "--max-time", "60", "--max-filesize", "1200000"]
        return subprocess.check_output([*curl, base + "/" + name])

    info = csv.DictReader(download("meta/esc50.csv").decode().splitlines())
    rows = [r for r in info if r["category"] in ("mouse_click", "keyboard_typing")]
    keys = sorted(replies)
    random.Random(1441).shuffle(keys)
    digest = hashlib.sha256()
    for row, k in zip(rows, keys[:80], strict=True):
        name = Path(row["filename"])
        raw = download("audio/" + name.name)
        digest.update(hashlib.sha256(raw).digest())
        sound = array("f", decode_audio(raw, "f32le"))
        yield name.stem, row["category"], sound, ""
        voice, ref = replies[k]
        yield k + "-desk", "mixed", mixture(voice, sound), ref
    if digest.hexdigest() != "823d407ef92de77adca4951a78700f2bddc94b012792f82fbee63b54c724889b":
        raise ValueError("Unexpected ESC-50 audio")


def cases(include_desk=False):
    for key, buf in controls():
        yield key, key.split("-")[0], buf, ""
    yield "silence-580", "silence", array("f", [0]) * 9280, ""
    # Length of the all-zero MCE recording, using a zero reference for this check only.
    yield "mce-2977", "silence", array("f", [0]) * 113323, ""
    for ms in (580, 1000, 3000, 6000):
        for db in (-55, -48, -38):
            rng = random.Random(1441 + ms + db)
            scale = math.sqrt(3) * 10 ** (db / 20)
            noise = array("f", (rng.uniform(-1, 1) * scale for _ in range(16 * ms)))
            yield f"noise-{ms}-{db}", "noise", noise, ""
    selection = speech_sets()
    fetch_common_voice(selection)
    digest = hashlib.sha256()
    replies = {}
    for key, (group, ref) in selection.items():
        wav = (DATA / "raw" / (key + ".wav")).read_bytes()
        digest.update(key.encode() + b"\0" + ref.encode() + b"\0" + wav)
        pcm = floats(pcm16(wav))
        if group == "short" and len(pcm) > 56000:
            raise ValueError(f"{key}: exceeds 3.5 seconds")
        if group == "reply":
            replies[key] = (pcm, ref)
        yield key, group, pcm, ref
    if digest.hexdigest() != "0a481333a6f1b3d3bc5d53483ea118efcb99cd3aaa237e4f2654c5e294103fbd":
        raise ValueError("Unexpected Common Voice data")
    if include_desk:
        yield from desk(replies)


@contextmanager
def silero():
    """Use one stock CPU detector for all recordings in a comparison."""
    from gate import tc

    path = MODELS / "vad.gguf"
    if sha(path) != model_hash("vad"):
        raise ValueError("wrong Silero checkpoint")
    tc.set_log_callback(None)
    with tc.Model(str(path), backend="cpu") as model, model.vad_session(n_threads=1) as detector:
        yield detector


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--desk", action="store_true", help="include ESC-50 typing and clicks (CC BY-NC 3.0)")
    parser.add_argument("--compare-base", type=Path, help="compare language hints with base Qwen3-ASR 1.7B")
    args = parser.parse_args()
    model = MODELS / "hk17.gguf"
    if sha(model) != model_hash("hk17"):
        parser.error("wrong Koelony HK 1.7B checkpoint")
    if args.compare_base:
        from bench.tools.parity.qwen.checkpoints import BASE_SHA

        if sha(args.compare_base) != BASE_SHA:
            parser.error("wrong base Qwen3-ASR 1.7B checkpoint")
    check_source()
    libraries = {"stock": STOCK, "blood": args.candidate.resolve(strict=True)}
    for lib in libraries.values():
        check_library(lib)
    if args.out.exists():
        parser.error("choose a new output directory")
    audio, info = {}, {}
    with silero() as det:
        for key, group, pcm, ref in cases(args.desk):
            if key in audio:
                raise ValueError(f"Duplicate {key}")
            audio[key] = packet(pcm.tobytes())
            info[key] = {
                "group": group,
                "ref_text": ref,
                "speech": bool(det.run(pcm).segments),
                "rms": rms(pcm),
            }

    with tempfile.TemporaryDirectory() as tmp:
        client = build_client(tmp)
        recognize(args.out, client, libraries, model, "yue", audio, info)
        if args.compare_base:
            # Hold the same 95 replies and 26 controls fixed as the hint changes.
            small = {k: r for k, r in info.items() if r["group"] in ("reply", "room", "silence", "noise")}
            for name, weights, hint in (
                ("hk-auto", model, ""),
                ("base-auto", args.compare_base, ""),
                ("base-yue", args.compare_base, "yue"),
            ):
                recognize(args.out / name, client, libraries, weights, hint, audio, small)


def recognize(out, client, libraries, model, hint, audio, info):
    out.mkdir(parents=True)
    first = {}
    if not hint:
        audio = {k: (audio[k][0], None, None) for k in info}
    for side, lib in libraries.items():
        counts = defaultdict(Counter)
        with (
            (out / f"{side}.jsonl").open("x") as f,
            resident(client, lib, model, hint, audio) as (commit, submit),
        ):
            last = 0
            for key, sample in info.items():
                r = submit(key, last)
                last = r["end_ns"]
                text, status = r["hyp_text"], r["status"]
                result = {k: r[k] for k in ("id", "samples", "hyp_text", "status", "detected")}
                print(json.dumps({**sample, **result}, ensure_ascii=False, allow_nan=False), file=f)
                counts[sample["group"]].update(
                    clips=1,
                    text=bool(text),
                    passed=sample["speech"],
                    text_after_silero=sample["speech"] and bool(text),
                    changed=(text, status) != first.setdefault(key, (text, status)),
                )
        print(out.name, side, commit, json.dumps(counts))


if __name__ == "__main__":
    main()
