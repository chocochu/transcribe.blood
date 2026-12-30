"""Summarize reference runs. A Han character and an English word count once each."""

import argparse
import csv
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
from statistics import median

from corpus import (
    FRAME,
    PACED,
    ROOM_TAILS,
    SILENCE_MS,
    TAIL_MS,
    conditions,
    digest,
    manifest,
)

# Count each whole name or technical phrase once, including multiword names.
TERMS = {
    "anson",
    "app",
    "browser",
    "captcha",
    "carrie",
    "chrome",
    "common voice",
    "corolla",
    "deep speech",
    "discourse",
    "edan",
    "email",
    "firefox",
    "github",
    "google",
    "instagram",
    "macbook",
    "macbook air",
    "mozilla common voice",
    "pay me",
    "wiki",
    "windows",
    "youtube",
}


def units(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return re.findall(r"[a-z]+(?:'[a-z]+)*|[0-9]+|[^\W_]", text)


def english(unit):
    return "a" <= unit[0] <= "z"


def align(a, b):
    """Return edit cost, exact matches, trailing deletions and inserted output positions."""
    d = [list(range(len(b) + 1))]
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(d[-1][j - 1] + (x != y), d[-1][j] + 1, row[-1] + 1))
        d.append(row)
    matches = {}
    inserted = set()
    last_aligned = 0
    i, j = len(a), len(b)
    while i and j:
        same = a[i - 1] == b[j - 1]
        if d[i][j] == d[i - 1][j - 1] + (not same):
            last_aligned = max(last_aligned, i)
            if same:
                matches[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif d[i][j] == d[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
            inserted.add(j)
    inserted.update(range(j))
    return d[-1][-1], matches, len(a) - last_aligned, inserted


def repeated_insertion(tokens, inserted):
    """Flag an extra copy of an adjacent phrase, or a run of 3+ identical units."""
    for i in inserted:
        if any(tokens[j : j + 3] == [tokens[i]] * 3 for j in range(max(0, i - 2), i + 1)):
            return True
        j = i + 1
        while j in inserted:
            j += 1
            phrase, width = tokens[i:j], j - i
            if tokens[j : j + width] == phrase or (i >= width and tokens[i - width : i] == phrase):
                return True
    return False


def errors(ref, hyp):
    a, b = units(ref), units(hyp)
    cost, hit, tail, inserted = align(a, b)
    en = {i for i, x in enumerate(a) if english(x)}
    colloquial = {i for i, x in enumerate(a) if x in "喺咗嘅唔"}
    terms = term_hits = 0
    for is_english, indices in groupby(range(len(a)), en.__contains__):
        span = list(indices)
        if is_english and " ".join(a[i] for i in span) in TERMS:
            terms += 1
            first = span[0]
            term_hits += first in hit and all(hit.get(i) == hit[first] + i - first for i in span)
    # Require the two neighbors of each switch to survive, in order and adjacent.
    switches = [i for i in range(1, len(a)) if (i in en) != (i - 1 in en)]
    return Counter(
        edits=cost,
        units=len(a),
        english=len(en),
        english_hits=len(en & hit.keys()),
        terms=terms,
        term_hits=term_hits,
        colloquial=len(colloquial),
        colloquial_hits=len(colloquial & hit.keys()),
        switches=len(switches),
        switch_hits=sum(i in hit and hit.get(i - 1) == hit[i] - 1 for i in switches),
        empty=int(not b),
        final_match=int(bool(a and b) and a[-1] == b[-1]),
        deleted_ending=int(tail > 0),
        new_repeat=int(repeated_insertion(b, inserted)),
    )


def p95(values):
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def rtfx(samples, wall_ms):
    """Audio seconds per processing second for the whole set of 16 kHz recordings."""
    return samples / (16 * wall_ms)


def gpu_ms(intervals):
    """Union of Metal execution intervals, including overlapping command buffers."""
    end = total = 0
    for start, stop in sorted(intervals):
        if not 0 < start <= stop:
            raise ValueError("Invalid Metal timestamps")
        total += max(0, stop - max(start, end))
        end = max(end, stop)
    if not total:
        raise ValueError("Missing GPU activity")
    return 1000 * total


def gpu_trials(rows, lines):
    # The probe reports absolute GPU intervals in seconds on the same uptime
    # clock as std.perf.now_ns(). Ignore model loading before the first trial.
    intervals = []
    for line in lines:
        if line.strip():
            tag, a, b = line.split()
            if tag != "gpu_interval":
                raise ValueError(f"Unexpected Metal log line: {line}")
            intervals.append((float(a), float(b)))
    intervals.sort(reverse=True)
    while intervals and intervals[-1][1] * 1e9 < rows[0]["start_ns"]:
        intervals.pop()
    for r in rows:
        trial = []
        while intervals and intervals[-1][0] * 1e9 <= r["end_ns"]:
            a, b = intervals.pop()
            if a * 1e9 < r["start_ns"] or b * 1e9 > r["end_ns"]:
                raise ValueError(f"GPU work outside {r['id']}")
            trial.append((a, b))
        yield r, trial
    if intervals:
        raise ValueError("GPU work after last trial")


def load_run(path):
    with path.open() as f:
        meta = json.loads(next(f))
        trials = [r for r in map(json.loads, f) if r["kind"] == "trial"]
    sha = digest(Path(__file__).with_name("clips.tsv").read_bytes())
    if meta["manifest_sha256"] != sha:
        raise ValueError(f"Fixture list changed since {path}")
    # Check coverage in every condition, including a missing last case or repeat.
    refs = manifest(meta["suite"])
    expected = set()
    clips = [(k, v["group"]) for k, v in refs.items()]
    clips += [(f"{kind}-{ms}", "control") for kind in ("noise", "silence") for ms in SILENCE_MS]
    clips += [(f"room-{k}", "control") for k in ROOM_TAILS]
    for k, group in clips:
        for lang, window in conditions(meta["model"], group, meta["suite"]):
            for rep in range(meta["repeats"]):
                expected.add((k, group, lang or "auto", window, rep))
    seen = {(r["id"], r["group"], r["language"], r["window"], r["rep"]) for r in trials}
    if len(seen) != len(trials) or expected != seen:
        raise ValueError(
            f"Missing, duplicate or unexpected trials in {path}: {len(trials)} / {len(expected)}"
        )
    if meta["suite"] in PACED:
        modes = {r["window"] for r in trials}
        if (
            meta.get("frame_samples") != FRAME
            or meta.get("sessions") != len(modes)
            or meta.get("tail_ms") != TAIL_MS
        ):
            raise ValueError(f"Unmatched playback protocol in {path}")
        for r in trials:
            if meta["suite"] == "metal":
                r["gpu_ms"] = gpu_ms(r["gpu_intervals"])
            if not math.isclose(r["ready_ms"], r["backlog_ms"] + r["finalize_ms"]):
                raise ValueError(f"Invalid clock accounting for {r['id']}")
            if r["id"] in refs:
                duration = int(refs[r["id"]]["end_ms"]) + TAIL_MS
                if r["samples"] != duration * 16 or not math.isclose(
                    r["end_to_text_ms"], r["ready_ms"] + TAIL_MS
                ):
                    raise ValueError(f"Invalid release timing for {r['id']}")
    return meta, refs, trials


def summarize(rows, refs):
    counts = Counter()
    variants = defaultdict(set)
    for r in rows:
        variants[r["id"]].add((r["status"], r["text"]))
        if r["group"] != "control":
            counts.update(errors(refs[r["id"]]["text"], r["text"]))
        else:
            counts["false_text"] += int(bool(r["text"].strip()))
    summary = {
        "clips": len(variants),
        "trials": len(rows),
        "failures": sum(r["status"] != "ok" for r in rows),
        "unstable": sum(len(v) > 1 for v in variants.values()),
    }
    for field in (
        "end_to_text_ms",
        "ready_ms",
        "backlog_ms",
        "finalize_ms",
        "mel_ms",
        "encode_ms",
        "decode_ms",
        "feed_ms",
        "first_partial_ms",
        "cpu_ms",
        "energy_mj",
        "gpu_ms",
    ):
        vals = [r[field] for r in rows if r.get(field) is not None]
        if vals:
            summary[field] = round(median(vals), 2)
            if field in ("end_to_text_ms", "ready_ms", "finalize_ms"):
                summary[field + "_p95"] = round(p95(vals), 2)
    if rows[0]["window"]:
        summary["revisions"] = sum(r["prefix_rewrites"] for r in rows)
        summary["flush_changes"] = sum(r["changed_at_flush"] for r in rows)
        summary["partial_changes"] = sum(r["changes"] for r in rows)
    elif "decode_ms" in rows[0]:
        # The API clock also covers transfers, graph setup and result materialization.
        remainder = [r["finalize_ms"] - r["mel_ms"] - r["encode_ms"] - r["decode_ms"] for r in rows]
        summary["other_ms"] = round(median(remainder), 2)
    if "profile" in rows[0]:
        # The debug report has nested timers. Never sum a phase with its children.
        def times(name):
            return [float(re.search(rf"\b{name}\s+([0-9.]+) ms", r["profile"])[1]) for r in rows]

        loop = times("step_loop")
        steps = [int(re.search(r"(\d+) steps,", r["profile"])[1]) for r in rows]
        summary["steps"] = median(steps)
        summary["step_loop_ms"] = round(median(loop), 2)
        summary["prefill_compute_ms"] = round(median(times("prefill_compute")), 2)
        summary["step_build_ms"] = round(median(times("graph_build")), 2)
        summary["step_share_pct"] = round(100 * sum(loop) / sum(r["finalize_ms"] for r in rows), 2)
        if sum(steps):
            summary["ms_per_step"] = round(sum(loop) / sum(steps), 2)
    if rows[0].get("language") == "auto" and rows[0]["group"] != "control":
        summary["detected_yue"] = sum(r["detected"] == "yue" for r in rows)
        summary["detected_en"] = sum(r["detected"] == "en" for r in rows)
    for name, n, d in [
        ("error_pct", "edits", "units"),
        ("en_recall_pct", "english_hits", "english"),
        ("switch_pct", "switch_hits", "switches"),
    ]:
        if counts[d]:
            summary[name] = round(100 * counts[n] / counts[d], 2)
    return {**summary, **counts}


def aggregate(files, split):
    for path in files:
        meta, refs, trials = load_run(path)
        groups = defaultdict(list)
        for r in trials:
            if r["group"] == "control" or split == "all" or refs[r["id"]]["split"] == split:
                groups[(r["group"], r["language"], r["window"])].append(r)
        for (group, lang, window), rows in sorted(groups.items()):
            yield dict(
                model=meta["model"],
                suite=meta["suite"],
                group=group,
                language=lang,
                window=window,
                **summarize(rows, refs),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--split", choices=["dev", "eval", "all"], default="eval")
    args = parser.parse_args()
    table = list(aggregate(args.files, args.split))
    columns = dict.fromkeys(k for row in table for k in row)
    w = csv.DictWriter(sys.stdout, fieldnames=list(columns), lineterminator="\n")
    w.writeheader()
    w.writerows(table)
