# /// script
# requires-python = ">=3.11"
# dependencies = ["pyarrow==27.0.0", "whisper-normalizer==0.1.12"]
# ///
"""Replay the same audio through base Qwen3-ASR on both engines, with language detection."""

import argparse
import csv
import json
import os
import random
import struct
import subprocess
import sys
import tarfile
import tempfile
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1]
sys.path[:0] = [str(TOOLS / name) for name in ("accuracy", "throughput", "compatibility/swap")]
from check import check_library, check_source, links, sha
from paths import MODELS, NATIVE, STOCK, UPSTREAM
from files import batches, build_client, resident
from public import SHARDS, normalizer, source
from replay import BIN, jobs, manifest, samples, verify, write_wav
from report import release_ms, release_ns, stock_api, verify_previews
from score import align, errors

from bench.shared.corpus import digest, pcm16, prepare_english
from bench.tools.latency.dictation.holdout import floats
from bench.tools.parity.qwen.checkpoints import BASE_SHA


def calls(out):
    """Choose on file ID and duration only, before running either engine."""
    import pyarrow.parquet as pq

    selected = {}
    for name in sorted(SHARDS):
        if not name.startswith("earnings22/"):
            continue
        for batch in pq.ParquetFile(source(name)).iter_batches(batch_size=32):
            for row in batch.to_pylist():
                seconds = row["audio_length_s"]
                if 12 <= seconds < 30:
                    key = row["id"]
                    slot = (key.split("/")[0], int(seconds // 6))
                    if slot not in selected or digest(key.encode()) < digest(selected[slot]["id"].encode()):
                        selected[slot] = row
    if len(selected) != 18 or len({call for call, _ in selected}) != 6:
        raise ValueError("Expected six calls, each with excerpts in all three duration ranges")
    rows = [selected[slot] for slot in sorted(selected)]
    random.Random(1441).shuffle(rows)
    for row in rows:
        path = out / row["id"].replace("/", "-")
        pcm = pcm16(row["audio"]["bytes"])
        if abs(len(pcm) // 2 - round(16000 * row["audio_length_s"])) > 1:
            raise ValueError(f"Unexpected duration for {path}")
        write_wav(path, floats(pcm))
        yield row["id"], (path, len(pcm) // 2, row["text"])


def other(out):
    """One test-other recording per speaker, without trimming or inspecting predictions."""
    labels, best = {}, {}
    with tarfile.open(source("test-other.tar.gz"), "r|gz") as archive:
        for item in archive:
            name = Path(item.name)
            if name.name.endswith(".trans.txt"):
                for line in archive.extractfile(item).read().decode().splitlines():
                    key, label = line.split(" ", 1)
                    labels[key] = label
            elif name.suffix == ".flac":
                key = name.stem
                speaker = key.split("-")[0]
                if speaker in best and digest(key.encode()) >= digest(best[speaker][0].encode()):
                    continue
                pcm = pcm16(archive.extractfile(item).read())
                if 32000 <= len(pcm) // 2 < 144000:
                    best[speaker] = key, pcm
    if len(labels) != 2939 or best.keys() != {k.split("-")[0] for k in labels}:
        raise ValueError("Expected one 2–9 s file per test-other speaker")
    selected = sorted(best.values())
    random.Random(1441).shuffle(selected)
    for key, pcm in selected:
        path = out / f"{key}.wav"
        write_wav(path, floats(pcm))
        yield key, (path, len(pcm) // 2, labels[key])


def inputs(dataset, out):
    if dataset == "short":
        # Reuse the entire English dictation split, its order and the three warmups.
        index, clips, prime = manifest(), {}, []
        schedule = jobs("unified", "live")
        source("test-clean.tar.gz")
        prepare_english(job["id"] for job in schedule)
        for job in schedule:
            key = job["id"]
            if job["condition"] == "prime":
                prime.append(key)
            elif job["mode"] == "live":
                path = out / f"{key}.wav"
                pcm = samples(index[key])
                write_wav(path, pcm)
                clips[key] = path, len(pcm), index[key]["text"]
        if len(clips) != 35:
            raise ValueError("Expected 35 English clips")
        return clips, prime
    if dataset in ("calls", "other"):
        clips = dict(calls(out) if dataset == "calls" else other(out))
    else:
        clips = {}
        for lang in ("de", "en", "es", "fr", "id", "ja", "ru", "zh"):
            path = UPSTREAM / f"samples/fleurs-{lang}.wav"
            with wave.open(str(path)) as wav:
                if wav.getparams()[:3] != (1, 2, 16000):
                    raise ValueError(f"Invalid WAV {path}")
                clips[lang] = path, wav.getnframes(), None
    keys = list(clips)
    return clips, [keys[0], keys[-1], keys[len(keys) // 2]]


def plan(clips, prime, tag):
    order = list(clips)
    if tag == "2":
        order.reverse()
    for i, key in enumerate(prime + order):
        paced = tag != "offline" and i >= len(prime)
        yield (
            key,
            {
                "path": str(clips[key][0]),
                "mode": "live" if paced else "offline",
                "language": "auto",
                "paced": paced,
                "idle_ms": 0,
                "wake": False,
            },
        )


def replay(out, clips, prime, binaries, model):
    # One warm resident client per engine per pass. Reverse both orders.
    for tag, sides in (
        ("offline", ("stock",)),
        ("1", ("stock", "blood")),
        ("2", ("blood", "stock")),
    ):
        path = out / f"{tag}.json"
        with path.open("x") as f:
            json.dump([job for _, job in plan(clips, prime, tag)], f)
        for side in sides:
            print(tag, side, flush=True)
            with (out / f"{tag}-{side}.jsonl").open("x") as f:
                subprocess.run([binaries[side] / "replay", model, path], stdout=f, check=True)


def pairs(out, dataset, clips, prime, previews):
    """Validate saved runs against their input order and the stock full-audio result."""
    references = {}
    normalize = normalizer("wer") if dataset in ("other", "calls") else None

    def read(tag, side):
        planned = json.loads((out / f"{tag}.json").read_text())
        log = out / f"{tag}-{side}.jsonl"
        rows = {}
        last = 0
        for (key, job), saved, line in zip(
            plan(clips, prime, tag), planned, log.read_text().splitlines(), strict=True
        ):
            row = json.loads(line)
            if job != saved or "result" not in row or row["start_ns"] <= last:
                raise ValueError(f"{log}: failed or out-of-order trial {key}")
            last = row["end_ns"]
            if tag == "offline":
                r = row["result"]
                references.setdefault(
                    (key, "auto", 0),
                    {"text": r["text"], "detected": r["language"], "status": "ok"},
                )
            verify(dict(job, id=key), row, clips[key][1], references)
            if job["paced"]:
                # The stock Python API uses an empty language for auto-detection.
                previews.append(dict(row, id=key, language=""))
            rows[key] = row
        return rows

    offline = read("offline", "stock")
    scores = {}
    for key, row in offline.items():
        text = row["result"]["text"]
        label = clips[key][2]
        if normalize:
            ref = normalize(label)
            scores[key] = align(ref, normalize(text))[0], len(ref)
        elif label is not None:
            counts = errors(label, text)
            scores[key] = counts["edits"], counts["units"]
        else:
            scores[key] = "", ""

    for tag in ("1", "2"):
        timed = {side: read(tag, side) for side in ("stock", "blood")}
        for key, job in plan(clips, prime, tag):
            if not job["paced"]:
                continue
            edits, words = scores[key]
            pair = {
                "dataset": dataset,
                "pass_id": int(tag),
                "clip": key,
                "samples": clips[key][1],
                "detected": offline[key]["result"]["language"],
                "edits": edits,
                "words": words,
            }
            for side, rows in timed.items():
                row = rows[key]
                # A late last frame can let another update arrive after simulated key-up.
                visible = [p for p in row["previews"] if p["observed_ns"] <= release_ns(row)]
                first = next(
                    (p["observed_ns"] for p in visible if p["snapshot"]["text"].strip()),
                    None,
                )
                last = visible[-1]["snapshot"]["text"] if visible else ""
                final = row["result"]
                pair[f"{side}_ms"] = release_ms(row)
                pair[f"{side}_busy"] = int(final["preview_in_flight"])
                pair[f"{side}_queue_ms"] = (final["started_ns"] - final["queued_ns"]) / 1e6
                pair[f"{side}_worker_ms"] = (final["ready_ns"] - final["started_ns"]) / 1e6
                pair[f"{side}_previews"] = len(row["previews"])
                pair[f"{side}_first_ms"] = (first - row["start_ns"]) / 1e6 if first else ""
                pair[f"{side}_unchanged"] = int(bool(last.strip()) and last == final["text"])
            yield pair


def load_pcm(clips):
    result = {}
    for key, (path, size, _) in clips.items():
        with wave.open(str(path)) as f:
            samples = floats(f.readframes(size))
        if len(samples) != size:
            raise ValueError(f"Wrong WAV length for {key}")
        result[key] = samples
    return result


def file_control(out, clips, prime, model, library, pcm, rows):
    """Compare the same two libraries through the stock C API, with no live worker."""
    libs = {"stock": STOCK, "blood": library.resolve()}
    saved = (out / "offline-stock.jsonl").read_text().splitlines()[len(prime) :]
    audio = {}
    for key, line in zip(clips, saved, strict=True):
        expected = json.loads(line)["result"]
        data = struct.pack("<I", len(pcm[key])) + pcm[key].tobytes()
        audio[key] = data, expected["text"], expected["language"]

    # Same pass order and warmups. resident() checks the dylib actually mapped.
    index = {(r["pass_id"], r["clip"]): r for r in rows}
    with tempfile.TemporaryDirectory() as directory:
        client = build_client(directory)
        for batch in batches(prime, list(clips), alternate=False):
            side = batch[0][0]
            with resident(client, libs[side], model, "", audio) as (commit, submit):
                print("File control", side, commit, flush=True)
                previous = 0
                for _, key, order, warmup in batch:
                    row = submit(key, previous)
                    previous = row["end_ns"]
                    if not warmup:
                        trial = index[order + 1, key]
                        trial[f"{side}_file_ms"] = row["wall_ms"]
                        if side == "blood":
                            trial["blood_commit"] = commit


def write_pairs(path, rows):
    with path.open("x") as f:
        writer = csv.DictWriter(f, rows[0].keys(), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", choices=("short", "other", "calls", "fleurs"))
    p.add_argument("out", type=Path)
    p.add_argument(
        "--native",
        type=Path,
        default=NATIVE,
        help="directory containing the native replay client",
    )
    p.add_argument("--stock", type=Path, default=BIN, help="directory containing the stock replay client")
    p.add_argument("--base", type=Path, default=MODELS / "base17.gguf")
    p.add_argument(
        "--library",
        type=Path,
        help="Blood library for whole files (default: libtranscribe.dylib next to the native replay client)",
    )
    p.add_argument(
        "--verify-previews",
        action="store_true",
        help="re-run each displayed prefix through stock",
    )
    args = p.parse_args()
    if any(k.startswith(("TRANSCRIBE_", "GGML_", "PHASE0_METAL", "DYLD_")) for k in os.environ):
        p.error("unset backend, probe and dynamic loader overrides first")
    check_source()
    check_library(STOCK)
    library = (args.library or args.native / "libtranscribe.dylib").resolve()
    check_library(library)
    binaries = {"stock": args.stock, "blood": args.native}
    for side, folder in binaries.items():
        deps = [line.split(" (compatibility")[0] for line in links(folder / "replay")]
        engines = [Path(dep) for dep in deps if Path(dep).name.startswith(("libtranscribe", "libggml"))]
        if side == "stock":
            if len(engines) != 1 or not engines[0].is_file() or not engines[0].samefile(STOCK):
                p.error("expected a replay client linked to the stock v0.6.0 library")
        elif engines:
            p.error("the native replay client must run independently of transcribe.cpp and ggml")
    if sha(args.base) != BASE_SHA:
        p.error("Expected base Qwen3-ASR 1.7B Q8_0")
    args.out.mkdir(parents=True)
    clips, prime = inputs(args.dataset, args.out)
    paths = [folder / "replay" for folder in binaries.values()] + [STOCK, library]
    with (args.out / "binaries.sha256").open("x") as f:
        for path in paths:
            print(sha(path), path.resolve(), sep="  ", file=f)
    replay(args.out, clips, prime, binaries, args.base)
    previews = []
    rows = list(pairs(args.out, args.dataset, clips, prime, previews))
    pcm = load_pcm(clips)
    file_control(args.out, clips, prime, args.base, library, pcm, rows)
    if args.verify_previews:
        n = verify_previews(stock_api(), args.base, previews, pcm)
        print(f"Verified {n} partial results")
    write_pairs(args.out / "paired.tsv", rows)
    print(f"{len(rows)} live pairs agreed with the offline C++ transcripts and language IDs")


if __name__ == "__main__":
    main()
