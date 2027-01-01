"""Recompute the benchmark tables from the published trials. No models required."""

import argparse
import csv
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
READERS = ("1284", "1995", "260", "1320", "2094")


def read(name):
    with (HERE / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source, delimiter="\t"))


def groups(rows, *columns):
    by_key = defaultdict(list)
    for row in rows:
        by_key[tuple(row[key] for key in columns)].append(row)
    return by_key


def total(rows, field):
    return sum(int(row[field]) for row in rows)


def speech_timing(clips, seconds):
    elapsed = sum(seconds)
    speed = total(clips, "samples_16khz") / 16000 / elapsed
    times = sorted(t * 1000 for t in seconds)
    return elapsed, speed, median(times), times[ceil(0.95 * len(times)) - 1]


def fleurs_results(rows):
    """Only include tests where every engine timed in-memory audio."""
    # Both TinyASR English samples used the same prefix of our 100-clip pass.
    # blood-stt ran its own 55-clip pass. Keep those timings separate.
    prefix = [
        dict(r, test="en55") for r in rows
        if r["test"] == "en100" and r["engine"].startswith("transcribe.blood ")
        and r["model"].startswith("TinyASR ") and int(r["recording"][2:]) < 55
    ]
    lengths = {}
    for (model, test), trials in groups(rows + prefix, "model", "test").items():
        expected = [f"{test[:2]}{i:03d}" for i in range(int(test[2:]))]
        batches = groups(trials, "engine")
        for (engine,), batch in batches.items():
            if [r["recording"] for r in batch] != expected:
                raise ValueError(f"Missing, duplicate or reordered FLEURS clips for {model}, {test}, {engine}")
            for r in batch:
                samples = int(r["samples_16khz"])
                if lengths.setdefault(r["recording"], samples) != samples or float(r["elapsed_ms"]) <= 0:
                    raise ValueError(f"Mismatched FLEURS input or invalid timing for {model}, {test}, {engine}")
        if {r["timer"] for r in trials} != {"in-memory"}:
            continue
        for (engine,), batch in batches.items():
            yield model, test, engine, *speech_timing(batch, [float(r["elapsed_ms"]) / 1000 for r in batch])


def paired_speech(rows):
    """Time the two deliveries separately, including recordings with empty output."""
    expected = Counter((style, i) for style in ("read", "whispered") for i in range(164))
    inputs = {}
    for (model, engine), trials in groups(rows, "model", "engine").items():
        if Counter((r["style"], int(r["pair"])) for r in trials) != expected:
            raise ValueError(f"Missing or duplicated paired speech trials for {model}, {engine}")
        for r in trials:
            key = r["style"], r["pair"]
            audio = r["samples_16khz"], r["reference_words"]
            if inputs.setdefault(key, audio) != audio or int(r["wall_ns"]) <= 0:
                raise ValueError(f"Mismatched input or invalid timing for {model}, {engine}, {key}")
        for (style,), clips in groups(trials, "style").items():
            timing = speech_timing(clips, [int(r["wall_ns"]) / 1e9 for r in clips])
            errors = total(clips, "errors")
            wer = 100 * errors / total(clips, "reference_words")
            yield model, style, engine, *timing, errors, wer, total(clips, "empty")


def qwen_unified_results(rows):
    """One timed request per clip. Live ns starts at release, file ns covers recognition."""
    for (test, model), batch in groups(rows, "test", "model").items():
        live = test.endswith("-live")
        if len({r["id"] for r in batch}) != len(batch) or any(r["pass_id"] != "1" for r in batch):
            raise ValueError(f"Expected one pass per clip for {test}, {model}")
        metric = batch[0]["metric"]
        for r in batch:
            edits = sum(int(r[f]) for f in ("wrong", "missing", "extra"))
            scored = r["reference"] == "scored"
            if (r["metric"] != metric or int(r["errors"]) != edits or scored != (int(r["units"]) > 0)
                    or (not scored and edits) or int(r["samples"]) <= 0 or int(r["ns"]) <= 0):
                raise ValueError(f"Invalid score or timing for {test}, {model}, {r['id']}")
        times = sorted(int(r["ns"]) for r in batch)
        errors, units = total(batch, "errors"), total(batch, "units")
        elapsed_s = sum(times) / 1e9
        p50 = f"{median(times) / 1e6:.0f}"
        preview = [int(r["preview_ns"]) for r in batch if r["preview_ns"]]
        yield test, model, dict(
            recordings=len(batch), errors=errors, reference_units=units, error_unit=metric,
            error_pct=f"{100 * errors / units:.2f}", p95_ms=f"{times[ceil(0.95 * len(times)) - 1] / 1e6:.0f}",
            speed_x="" if live else f'{total(batch, "samples") / 16000 / elapsed_s:.1f}',
            time_s="" if live else f"{elapsed_s:.2f}",
            median_ms="" if live else p50, wait_ms=p50 if live else "",
            preview_ms=f"{median(preview) / 1e6:.0f}" if live and len(preview) == len(batch) else "",
        )


def file_results(rows):
    for (model, engine), trials in groups(rows, "model", "engine").items():
        rounds = 5 if model == "Whisper base.en" else 3
        expected = Counter(
            (i, reader) for i in range(1, rounds + 1) for reader in (READERS if i <= 3 else READERS[:3])
        )
        if Counter((int(r["round"]), r["reader"]) for r in trials) != expected:
            raise ValueError(f"Missing or duplicated file trials for {model}, {engine}")
        for size, count in ((3, rounds), (5, 3)):
            selected = [r for r in trials if r["reader"] in READERS[:size] and int(r["round"]) <= count]
            runs = list(groups(selected, "round").values())
            # Each process handles a single file. Take medians only after summing a round.
            seconds = median(sum(float(r["wall_ms"]) for r in run) for run in runs) / 1000
            errors = median(total(run, "errors") for run in runs)
            words = total(runs[0], "reference_words")
            audio = total(runs[0], "samples") / 16000
            peak = max(int(r["footprint_bytes"]) for r in selected) / 2**20
            yield model, size, engine, seconds, audio / seconds, errors, 100 * errors / words, peak


def live_results(rows):
    for (label, engine), trials in groups(rows, "run", "engine").items():
        expected = Counter(
            (release, i, clip)
            for release, count in (("full", 12), ("immediate", 4), ("plus300", 4))
            for i in range(1, 4)
            for clip in range(count)
        )
        if Counter((r["release"], int(r["round"]), int(r["fr_row"])) for r in trials) != expected:
            raise ValueError(f"Missing or duplicated live trials for {label}, {engine}")
        full = list(groups([r for r in trials if r["release"] == "full"], "round").values())

        def wait(batches):
            return median(median(float(r["wait_ms"]) for r in batch) for batch in batches)

        # For cuts we consolidate three repeats of each clip before combining the four clips.
        cuts = [
            wait(groups([r for r in trials if r["release"] == key], "fr_row").values())
            for key in ("immediate", "plus300")
        ]
        edits = median(100 * total(run, "preview_edits") / total(run, "final_chars") for run in full)
        wer = median(100 * total(run, "errors") / total(run, "reference_words") for run in full)
        yield label, engine, wait(full), *cuts, edits, wer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--upgrade", action="store_true", help="Compare the two transcribe.blood revisions")
    mode.add_argument("--whispers", action="store_true", help="Show read and whispered clips with the model loaded")
    mode.add_argument("--fleurs", action="store_true", help="Show FLEURS samples timed in memory across all engines")
    mode.add_argument("--qwen-unified", action="store_true", help="Show Qwen3-ASR and Parakeet Unified single-pass results")
    args = parser.parse_args()
    if args.qwen_unified:
        print("Test\tModel\tEngine\tClips\tReal time\tSeconds\tMedian ms\tWait ms\tp95 ms\tPreview ms\tError rate")
        for test, model, r in qwen_unified_results(read("qwen-unified-0.4.0.tsv")):
            speed = f"{r['speed_x']}×" if r["speed_x"] else ""
            print(test, model, "transcribe.blood v0.4.0", r["recordings"], speed, r["time_s"], r["median_ms"],
                  r["wait_ms"], r["p95_ms"], r["preview_ms"], f"{r['error_pct']}% {r['error_unit']}", sep="\t")
        return
    if args.fleurs:
        print("Model\tSample\tEngine\tSeconds\tReal time\tMedian ms\tp95 ms")
        for m, sample, engine, elapsed, speed, p50, p95 in sorted(fleurs_results(read("fleurs-0.4.0.tsv"))):
            print(f"{m}\t{sample}\t{engine}\t{elapsed:.2f}\t{speed:.1f}×\t{p50:.1f}\t{p95:.1f}")
        return
    if args.whispers:
        print("Model\tStyle\tEngine\tSeconds\tReal time\tMedian ms\tp95 ms\tErrors\tWER\tEmpty")
        for model, style, engine, elapsed, speed, p50, p95, errors, wer, empty in sorted(
            paired_speech(read("whisperedAudio-0.4.0.tsv"))
        ):
            print(
                f"{model}\t{style}\t{engine}\t{elapsed:.2f}\t{speed:.1f}×\t{p50:.1f}\t{p95:.1f}\t{errors}\t{wer:.2f}%\t{empty}"
            )
        return
    upgrade = args.upgrade
    files = read("files-0.4.0.tsv")
    if upgrade:
        files = read("files-0.3.0.tsv") + [r for r in files if r["engine"] == "transcribe.blood v0.4.0"]
    print("Model\tFiles\tEngine\tSeconds\tReal time\tErrors\tWER\tPeak MiB")
    for model, n, engine, seconds, speed, errors, wer, peak in sorted(file_results(files)):
        print(f"{model}\t{n}\t{engine}\t{seconds:.2f}\t{speed:.0f}×\t{errors}\t{wer:.2f}%\t{peak:.0f}")
    print("\nRun\tEngine\tFull ms\tImmediate ms\t+300 ms\tEdits per 100\tWER")
    live = read("paired-live.tsv" if upgrade else "live-0.4.0.tsv")
    for run, engine, full, now, later, edits, wer in live_results(live):
        print(f"{run}\t{engine}\t{full:.2f}\t{now:.1f}\t{later:.1f}\t{edits:.2f}\t{wer:.2f}%")


if __name__ == "__main__":
    main()
