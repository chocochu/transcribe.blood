"""Freeze stock Silero output, then compare an independent native process on the same audio."""

import argparse
import json
import math
import os
import sys
from array import array
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compatibility/swap"))
from check import BINDING, check_source, corpus, model_hash, sha
from paths import MODELS, STOCK, UPSTREAM


def recordings(suite):
    if suite == "dictation":
        for key, row in corpus.manifest().items():
            yield key, corpus.samples(row)
        yield from corpus.controls()
    elif suite == "upstream":
        golden = UPSTREAM / "tests/golden/silero_vad/silero-vad-v6.2.manifest.json"
        for row in json.loads(golden.read_text())["cases"]:
            key = row["audio"]
            wav = (UPSTREAM / "samples" / f"{key}.wav").read_bytes()
            yield key, array("f", corpus.decode_audio(wav, "f32le"))
    elif suite in ("speech", "desk"):
        from speech import cases

        for key, _, pcm, _ in cases(suite == "desk"):
            yield key, pcm
    else:
        from accuracy import corpus as read_split

        for key, (packet, _, _) in read_split(suite)[1].items():
            yield key, array("f", packet[4:])


def stream(detector, pcm, step):
    values = []
    for start in range(0, len(pcm), step):
        feed = detector.stream_feed(pcm[start : start + step])
        if feed.first_frame != len(values) or feed.segments:
            raise ValueError(f"Invalid streaming result at sample {start}")
        values.extend(feed.probs)
    tail = detector.stream_flush()
    if tail.first_frame != len(values) or tail.segments:
        raise ValueError("Invalid streaming flush")
    return tuple(values) + tail.probs


def run(detector, args, data):
    tolerance = json.loads((UPSTREAM / "tests/tolerances/silero_vad.json").read_text())["vad.probs"]
    clips = accepted = frames = 0
    worst = total = 0.0
    for key, pcm in recordings(args.suite):
        result = detector.run(pcm)
        if result.first_frame or len(result.probs) != (len(pcm) + 511) // 512:
            raise ValueError(f"{key}: incorrect frame count")
        if not all(0 <= p <= 1 for p in result.probs):
            raise ValueError(f"{key}: invalid probability")
        if args.chunk and stream(detector, pcm, args.chunk) != result.probs:
            raise ValueError(f"{key}: streaming differs from offline")
        clips += 1
        accepted += bool(result.segments)
        frames += len(result.probs)
        row = {"id": key, "pcm": corpus.digest(pcm), **asdict(result)}
        if not args.candidate:
            print(json.dumps(row, allow_nan=False), file=data)
            continue
        reference = json.loads(data.readline())
        expected = reference.pop("probs")
        if not all(0 <= p <= 1 for p in expected):
            raise ValueError(f"{key}: invalid reference probability")
        actual = row.pop("probs")
        row["segments"] = list(row["segments"])
        if row != reference:
            raise ValueError(f"{key}: expected {reference}, got {row}")
        errors = [abs(x - y) for x, y in zip(expected, actual, strict=True)]
        diff = math.fsum(errors)
        if max(errors) > tolerance["max_abs"] or diff / len(errors) > tolerance["mean_abs"]:
            raise ValueError(f"{key}: max |Δ| {max(errors)}, mean |Δ| {diff / len(errors)}")
        worst = max(worst, max(errors))
        total += diff
    if not frames:
        raise ValueError("No frames were scored")
    if args.candidate and data.readline():
        raise ValueError("Reference includes additional recordings")
    print(f"{args.suite}: {clips} recordings, {accepted} with speech, {frames} frames")
    if args.candidate:
        print(f"Segments match. Probability max |Δ| {worst:.6g}, mean |Δ| {total / frames:.6g}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "reference", type=Path, help="New stock JSONL, or existing reference with --candidate"
    )
    parser.add_argument("--candidate", type=Path, help="Blood dylib to test in place of stock")
    parser.add_argument(
        "--suite",
        choices=(
            "dictation",
            "upstream",
            "speech",
            "desk",
            "wsyue-short",
            "wsyue-long",
            "fleurs-yue",
            "ami",
            "mce",
        ),
        default="dictation",
    )
    parser.add_argument(
        "--chunk", type=int, default=320, help="Streaming samples per call, 0 for offline only"
    )
    args = parser.parse_args()
    check_source()
    model = MODELS / "vad.gguf"
    library = args.candidate or STOCK
    if args.chunk < 0 or sha(model) != model_hash("vad"):
        parser.error("Invalid chunk size or Silero checkpoint")
    if args.candidate and sha(library) == sha(STOCK):
        parser.error("Candidate matches the stock dylib")
    os.environ.update(TRANSCRIBE_LIBRARY=str(library.resolve(strict=True)), TRANSCRIBE_BACKENDS="cpu")
    sys.path.insert(0, str(BINDING))
    import transcribe_cpp as tc

    if not library.samefile(tc.library_path()):
        raise ValueError("Binding loaded the wrong dylib")
    tc.set_log_callback(None)
    with (
        tc.Model(str(model), backend="cpu") as m,
        m.vad_session(n_threads=1) as detector,
        args.reference.open("r" if args.candidate else "x") as data,
    ):
        run(detector, args, data)


if __name__ == "__main__":
    main()
