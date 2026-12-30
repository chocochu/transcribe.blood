"""Recompute paired latency, throughput, GPU time and error rates without a GPU."""

import argparse
import csv
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m1"))
from replay import manifest, reference
from score import TAIL_MS, errors, p95, rtfx


def trials(name, model, clips, group=None, mode="live", *, passes=2, repeats=1):
    with (HERE / name).open(encoding="utf-8") as f:
        rows = [
            r
            for r in csv.DictReader(f, delimiter="\t")
            if r["workload"] == model and (group is None or (r["group"], r["mode"]) == (group, mode))
        ]
    expected = Counter(
        (k, str(p), str(i)) for k in clips for p in range(1, passes + 1) for i in range(1, repeats + 1)
    )
    if Counter((r["clip"], r["pass_id"], r.get("trial", "1")) for r in rows) != expected:
        raise ValueError(f"{name}: missing, duplicated or unexpected {model} trial")
    for r in rows:
        clip = clips[r["clip"]]
        samples = clip["samples"] if "samples" in clip else (int(clip["end_ms"]) + TAIL_MS) * 16
        if int(r["samples"]) != samples:
            raise ValueError(f"{name}: wrong recording length for {r['clip']}")
        order = int(r["pass_id"])
        # Every replay round has one probe. File probes and the alternating
        # client control each ran in both orders once, independently of the repeat.
        fields = {"ms": True, "gpu_ms": order % 2 == 1 if group else order <= 2}
        if "stock_adjacent_ms" in r:
            fields["adjacent_ms"] = order <= 2
        if "stock_flush_ms" in r:
            fields["flush_ms"] = model == "unified-stream"
        for side in ("stock", "blood"):
            for suffix, required in fields.items():
                value = r[f"{side}_{suffix}"]
                if (not required and value != "") or (required and not 0 < float(value) < math.inf):
                    raise ValueError(f"{name}: invalid {side} {suffix} for {r['clip']}")
    return rows


def score_finals(clips, model, language, window=0):
    # Both clients verify every final against the same output for its mode.
    # Score it just once per recording against the human label.
    finals = reference(model)
    counts = Counter()
    for key, clip in clips.items():
        final = finals[key, language, window]
        if final["status"] != "ok":
            raise ValueError(f"No successful reference for {key}")
        counts.update(errors(clip["text"], final["text"]))
    return counts


def speaker_range(rows, clips):
    times = defaultdict(list)
    for r in rows:
        times[clips[r["clip"]]["speaker"]].append(TAIL_MS + float(r["blood_ms"]))
    rng = random.Random(1441)
    groups = sorted(times)
    draws = sorted(
        median(t for s in rng.choices(groups, k=len(groups)) for t in times[s]) for _ in range(1999)
    )
    return draws[49], draws[1949]


def comparison(title, rows, paced=False):
    samples = sum(int(r["samples"]) for r in rows)
    saved = [float(r["stock_ms"]) - float(r["blood_ms"]) for r in rows]
    delta = median(saved)
    change = "saving" if delta >= 0 else "extra time"
    print(
        f"  {title} · Blood faster in {sum(t > 0 for t in saved)}/{len(rows)} pairs"
        f" · median {change} {abs(delta):.2f} ms"
    )
    for side, engine in (("blood", "transcribe.blood"), ("stock", "transcribe.cpp")):
        times = [float(r[side + "_ms"]) for r in rows]
        m, p = median(times), p95(times)
        measured = [r for r in rows if r[side + "_gpu_ms"]]
        gpu = [float(r[side + "_gpu_ms"]) for r in measured]
        if paced:
            seconds = sum(int(r["samples"]) for r in measured) / 16000
            print(
                f"    {engine:16} {m + TAIL_MS:.2f} / {p + TAIL_MS:.2f} ms from speech end"
                f" · {m:.2f} / {p:.2f} ms from release · {sum(gpu) / seconds:.2f} GPU ms/audio s"
            )
        elif rows[0].get("workload") in ("tdt", "whisper"):
            print(f"    {engine:16} {m:.2f} / {p:.2f} ms · {median(gpu):.2f} median GPU ms")
        else:
            total = sum(times)
            print(
                f"    {engine:16} {m:.2f} / {p:.2f} ms · {median(gpu):.2f} median GPU ms"
                f" · {samples / 16000:.2f} s audio / {total / 1000:.3f} s = {rtfx(samples, total):.1f}×"
            )
    if "stock_adjacent_ms" in rows[0]:
        for start in (1, 3):
            pair = [r for r in rows if int(r["pass_id"]) in (start, start + 1)]
            n = sum(int(r["samples"]) for r in pair)
            speeds = [rtfx(n, sum(float(r[side + "_ms"]) for r in pair)) for side in ("blood", "stock")]
            print(f"    Passes {start}–{start + 1} · Blood {speeds[0]:.1f}× · C++ {speeds[1]:.1f}×")
        gains = [
            float(r["stock_adjacent_ms"]) - float(r["blood_adjacent_ms"])
            for r in rows
            if r["stock_adjacent_ms"]
        ]
        print(
            f"    Alternating clients · Blood faster in {sum(g > 0 for g in gains)}/{len(gains)} pairs"
            f" · median saving {median(gains):.2f} ms"
        )


def base_qwen_trials(path, index, *, published=True):
    """Check coverage, paired metadata and both timing clocks before aggregating."""
    groups = defaultdict(list)
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            groups[row["blood_commit"], row["dataset"]].append(row)
    sizes = {"short": 35, "other": 33, "calls": 18, "fleurs": 8}
    repeats = ("short", "calls")
    expected = {("c81a4de", key) for key in sizes} | {("7f7a479", key) for key in repeats}
    if not groups or (published and groups.keys() != expected):
        raise ValueError("Expected four base Qwen datasets and repeats of short dictation and calls")
    fields = ("clip", "samples", "detected", "edits", "words")
    if published:
        for key in repeats:
            original, repeat = (groups[build, key] for build in ("c81a4de", "7f7a479"))
            if any(a[k] != b[k] for a, b in zip(original, repeat) for k in fields):
                raise ValueError(f"{key}: different inputs or scores on the second build")
    for (_, group), rows in groups.items():
        if group not in sizes:
            raise ValueError(f"Unknown Qwen dataset: {group}")
        n = sizes[group]
        first = rows[:n]
        ids = {r["clip"] for r in first}
        if len(ids) != n or len(rows) != n * 2:
            raise ValueError(f"{group}: missing or duplicate clip")
        if group == "short":
            selected = {k for k, v in index.items() if v["group"] == "en" and v["split"] == "eval"}
            if ids != selected or any(
                int(r["samples"]) != 16 * (int(index[r["clip"]]["end_ms"]) + TAIL_MS) for r in first
            ):
                raise ValueError("Wrong English dictation input")
        if group == "other" and (
            len({k.split("-")[0] for k in ids}) != n
            or {k.split("-")[0] for k in ids} & {r["speaker"] for r in index.values() if r["group"] == "en"}
            or any(not 32000 <= int(r["samples"]) < 144000 for r in first)
        ):
            raise ValueError("Expected one short test-other clip per speaker")
        if group == "calls":
            calls = {k.split("/")[0] for k in ids}
            slots = {(r["clip"].split("/")[0], int(r["samples"]) // 96000) for r in first}
            if len(calls) != 6 or slots != {(key, band) for key in calls for band in (2, 3, 4)}:
                raise ValueError("Expected six calls in three duration ranges")
        if group == "fleurs" and ids != {"de", "en", "es", "fr", "id", "ja", "ru", "zh"}:
            raise ValueError("Wrong FLEURS sample")
        for a, b in zip(first, reversed(rows[n:])):
            if (a["pass_id"], b["pass_id"]) != ("1", "2") or any(
                a[k] != b[k] for k in fields
            ):
                raise ValueError(f"{group}: mismatched return pass")
            if not a["detected"] or int(a["samples"]) <= 0:
                raise ValueError(f"{group}: missing language or audio")
            if group == "fleurs":
                if a["edits"] or a["words"]:
                    raise ValueError("FLEURS samples have no score")
            elif int(a["edits"]) < 0 or int(a["words"]) <= 0:
                raise ValueError(f"{group}: invalid word counts")
        for side in ("stock", "blood"):
            for r in rows:
                first_ms = r[f"{side}_first_ms"]
                wait = float(r[f"{side}_ms"])
                queue = float(r[f"{side}_queue_ms"])
                worker = float(r[f"{side}_worker_ms"])
                if not (
                    0 <= queue < queue + worker <= wait < math.inf
                    and 0 < float(r[f"{side}_file_ms"]) < math.inf
                ):
                    raise ValueError(f"{group}: invalid timing")
                if r[f"{side}_busy"] not in ("0", "1") or int(r[f"{side}_previews"]) < 0:
                    raise ValueError(f"{group}: invalid preview count")
                unchanged = r[f"{side}_unchanged"]
                if unchanged not in ("0", "1") or (unchanged == "1" and not first_ms):
                    raise ValueError(f"{group}: invalid preview match")
                if first_ms and (
                    not int(r[f"{side}_previews"]) or not 0 < float(first_ms) <= int(r["samples"]) / 16
                ):
                    raise ValueError(f"{group}: invalid first preview time")
    return groups


def report_base_qwen(path, index, *, published=True):
    print("\nQwen3-ASR 1.7B · automatic language detection · release to final text")
    for (build, group), rows in base_qwen_trials(path, index, published=published).items():
        clips = [r for r in rows if r["pass_id"] == "1"]
        savings = [float(r["stock_ms"]) - float(r["blood_ms"]) for r in rows]
        faster = sum(delta > 0 for delta in savings)
        ms = [median(float(r[f"{side}_ms"]) for r in rows) for side in ("blood", "stock")]
        print(
            f"  {build} {group} · {len(clips)} clips · Blood faster in {faster}/{len(rows)} live pairs"
            f" · median reduction {1 - ms[0] / ms[1]:.1%} · median paired saving {median(savings):.1f} ms"
        )
        if group != "fleurs":
            errors, words = (sum(int(r[k]) for r in clips) for k in ("edits", "words"))
            print(f"    {errors}/{words} word errors ({errors / words:.2%})")
            # Both passes of a recording are related. Drop the whole speaker or call together.
            reductions = []
            for key in {r["clip"].split("/")[0] for r in clips}:
                keep = [r for r in rows if r["clip"].split("/")[0] != key]
                a, b = (median(float(r[f"{side}_ms"]) for r in keep) for side in ("blood", "stock"))
                reductions.append(1 - a / b)
            print(f"    Leave one speaker or call out · {min(reductions):.1%} to {max(reductions):.1%}")
        else:
            print(f"    Language ID {sum(r['detected'] == r['clip'] for r in clips)}/{len(clips)}")
        samples = sum(int(r["samples"]) for r in rows)
        for side, engine in (
            ("blood", "transcribe.blood"),
            ("stock", "transcribe.cpp"),
        ):
            times = [float(r[f"{side}_ms"]) for r in rows]
            files = [float(r[f"{side}_file_ms"]) for r in rows]
            first = [float(r[f"{side}_first_ms"]) for r in rows if r[f"{side}_first_ms"]]
            seen = f"{median(first):.1f} ms" if first else "none"
            busy = sum(int(r[f"{side}_busy"]) for r in rows)
            unchanged = sum(int(r[f"{side}_unchanged"]) for r in rows)
            queued, work = (
                sum(float(r[f"{side}_{k}_ms"]) for r in rows) / len(rows) for k in ("queue", "worker")
            )
            total = sum(times) / len(times)
            print(
                f"    {engine:16} {median(times):.2f} / {p95(times):.2f} ms"
                f" · first text {seen} ({len(first)}/{len(rows)})"
                f" · unchanged at release {unchanged}/{len(rows)}"
                f" · full files {rtfx(samples, sum(files)):.1f}× ({median(files):.1f} / {p95(files):.1f} ms)"
            )
            print(
                f"      Mean {total:.1f} ms · queue {queued:.1f} · final pass {work:.1f}"
                f" · submission and delivery {total - queued - work:.1f} · preview busy {busy}/{len(rows)}"
            )


def report_full_files(path):
    """Pool the two engine orders for speed and score each recording once."""
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    splits = {"cv-yue": (17400, 16182, "cer"), "test-clean": (2620, 2620, "wer")}
    if {r["split"] for r in rows} != splits.keys():
        raise ValueError("Expected Common Voice and LibriSpeech test-clean")
    for split, (files, scored, metric) in splits.items():
        passes = [r for r in rows if r["split"] == split]
        if sorted(int(r["pass_id"]) for r in passes) not in ([1, 2], [1, 2, 3, 4]):
            raise ValueError(f"{split}: expected both engine orders for each round")
        first = passes[0]
        if (int(first["files"]), int(first["scored"]), first["metric"]) != (files, scored, metric):
            raise ValueError(f"{split}: wrong recording or label coverage")
        fixed = first.keys() - {"pass_id", "stock_ms", "blood_ms", "blood_faster"}
        if any(first[k] != r[k] for r in passes[1:] for k in fixed):
            raise ValueError(f"{split}: inconsistent audio, outputs or scores between passes")
        n, units = int(first["samples"]), int(first["units"])
        same = int(first["identical_text"])
        wins = [int(r["blood_faster"]) for r in passes]
        if not all(0 <= count <= files for count in [same, *wins]):
            raise ValueError(f"{split}: invalid paired counts")
        print(f"\n{split} · {files:,} files · {scored:,} scored · {same:,} matching transcripts")
        print(f"  Blood faster in {sum(wins):,}/{files * len(passes):,} pairs")
        for side, name in (("blood", "Blood"), ("stock", "C++")):
            times = [float(r[side + "_ms"]) for r in passes]
            if n <= 0 or units <= 0 or any(not math.isfinite(t) or t <= 0 for t in times):
                raise ValueError(f"{split}: invalid timing or denominator")
            edits = int(first[side + "_edits"])
            print(
                f"  {name} · {rtfx(len(passes) * n, sum(times)):.1f}× real time"
                f" · {edits}/{units} {metric.upper()} ({edits / units:.2%})"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, nargs="?", default=HERE, help="Saved tables, rc-full.tsv or Qwen paired.tsv"
    )
    parser.add_argument("--historical", action="store_true", help="Read the earlier 22dbd1c tables")
    args = parser.parse_args()
    root = args.directory.resolve()
    history = args.historical
    if root.is_file() and not history:
        with root.open(encoding="utf-8") as f:
            base_qwen = "dataset" in f.readline().strip().split("\t")
        if base_qwen:
            report_base_qwen(root, manifest(), published=False)
        else:
            report_full_files(root)
        return
    api = root / ("api.tsv" if history else "rc-api.tsv")
    live = root / ("live.tsv" if history else "rc-live.tsv")
    label = ("22dbd1c" if history else "c81a4de") if root == HERE else root
    index = manifest()
    if not history and root == HERE:
        report_base_qwen(HERE.parent / "m4/qwen-live.tsv", index)
    print(f"\n{label} · median / nearest-rank p95 · {TAIL_MS} ms simulated release delay")
    previews = Counter()
    for model, name, group, hint, unit in (
        ("hk17", "Qwen HK 1.7B", "mix", "yue", "mixed units"),
        ("unified", "Parakeet Unified EN", "en", "en", "words"),
    ):
        clips = {k: r for k, r in index.items() if r["group"] == group and r["split"] == "eval"}
        unified = model == "unified"
        score = score_finals(clips, model, hint)
        edits, n = score["edits"], score["units"]
        print(f"\n{name} · {len(clips)} recordings · {edits / n:.2%} error ({edits}/{n} {unit})")
        for mode in ("live", "offline", "flush") if unified else ("live", "offline"):
            rows = trials(live, model, clips, group, mode, passes=4 if unified and not history else 2)
            if unified and history:
                rows += trials(root / "unified-repeat.tsv", model, clips, group, mode)
            for side in ("stock", "blood"):
                previews[side] += sum(int(r[f"{side}_previews"]) for r in rows)
            if mode == "flush":
                stream = score_finals(clips, model, hint, 320)
                print(f"  Streaming final · {stream['edits']}/{stream['units']} word errors")
            label = "Streaming" if mode == "flush" else mode.title()
            comparison("Dictation · " + label, rows, paced=True)
            if mode == "live":
                low, high = speaker_range(rows, clips)
                print(f"    Blood median across speaker resamples (95%)  {low:.1f}–{high:.1f} ms")
                if not unified:
                    for label, subset in (
                        ("all", rows),
                        ("<5 s", [r for r in rows if int(r["samples"]) < 80000]),
                        ("≥5 s", [r for r in rows if int(r["samples"]) >= 80000]),
                    ):
                        fast = sum(float(r["blood_ms"]) + TAIL_MS < 200 for r in subset)
                        print(f"    Under 200 ms from speech end · {label} · {fast}/{len(subset)}")
        comparison("Transcription", trials(api, model, clips, passes=2 if history else 4))
        if unified:
            comparison(
                "Unpaced streaming calls",
                trials(api, "unified-stream", clips, passes=2 if history else 4),
            )

    if not history and (root / "rc-full.tsv").is_file():
        report_full_files(root / "rc-full.tsv")

    controls = {k: r for k, r in index.items() if r["group"] == "yue" and r["split"] == "eval"}
    for mode in ("live", "offline"):
        rows = trials(live, "hk17", controls, "yue", mode)
        for side in ("stock", "blood"):
            previews[side] += sum(int(r[f"{side}_previews"]) for r in rows)
    print(
        f"\nDisplayed partial results including {len(controls)} Cantonese controls · "
        f"{previews['blood']} Blood / {previews['stock']} C++"
    )
    print(
        "\nSingle recordings · TDT includes Python result construction · Whisper times the native call"
    )
    for model, keys in (
        ("tdt", ("turn-complete-en", "fleurs-de", "ru-long")),
        ("whisper", ("jfk-en", "es-auto", "dots-en")),
    ):
        path = HERE.parent / model / "metal.jsonl"
        clips = {r["id"]: r for r in map(json.loads, path.read_text().splitlines())}
        rows = trials(
            api if history else root / "rc-checkpoints.tsv",
            model,
            {k: clips[k] for k in keys},
            repeats=10,
        )
        for key in keys:
            comparison(f"{model} · {key}", [r for r in rows if r["clip"] == key])


if __name__ == "__main__":
    main()
