"""Recompute the 0.4.0 file and live tables from the published TSVs. No models required."""

import argparse
import csv
from collections import Counter, defaultdict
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
    parser.add_argument("--upgrade", action="store_true", help="Compare the two transcribe.blood revisions")
    upgrade = parser.parse_args().upgrade
    files = read("files-0.4.0.tsv")
    if upgrade:
        files = read("files-0.3.0.tsv") + [r for r in files if r["engine"] == "transcribe.blood 0.4.0"]
    print("Model\tFiles\tEngine\tSeconds\tReal time\tErrors\tWER\tPeak MiB")
    for model, n, engine, seconds, speed, errors, wer, peak in sorted(file_results(files)):
        print(f"{model}\t{n}\t{engine}\t{seconds:.2f}\t{speed:.0f}×\t{errors}\t{wer:.2f}%\t{peak:.0f}")
    print("\nRun\tEngine\tFull ms\tImmediate ms\t+300 ms\tEdits per 100\tWER")
    live = read("paired-live.tsv" if upgrade else "live-0.4.0.tsv")
    for run, engine, full, now, later, edits, wer in live_results(live):
        print(f"{run}\t{engine}\t{full:.2f}\t{now:.1f}\t{later:.1f}\t{edits:.2f}\t{wer:.2f}%")


if __name__ == "__main__":
    main()
