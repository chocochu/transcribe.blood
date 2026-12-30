"""Audit the replay before reporting timings. Use uninstrumented runs for latency."""

import argparse
import json
import os
import sys
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from statistics import fmean, median

from replay import (
    DEFAULT_SUITES,
    SMOKE,
    SUITES,
    WORK,
    controls,
    jobs,
    manifest,
    reference,
    samples,
    verify,
)
from score import TAIL_MS, gpu_ms, gpu_trials, p95, units

MS = 1_000_000


def distribution(values):
    return [round(median(values), 2), round(p95(values), 2)] if values else None


def read(out, model, suite):
    cases = [j for j in jobs(model, suite) if j["mode"] != "exercise"]
    table = reference(model)
    lengths = {k: (int(r["end_ms"]) + TAIL_MS) * 16 for k, r in manifest().items()}
    lengths.update({k: len(pcm) for k, pcm in controls()})
    path = out / f"{model}-{suite}.jsonl"
    rows = list(map(json.loads, path.read_text().splitlines()))
    if len(rows) != len(cases):
        raise ValueError(f"Expected {len(cases)} cases in {path}, found {len(rows)}")
    seen = set()
    last = 0
    for job, r in zip(cases, rows, strict=True):
        if any(r[k] != v for k, v in job.items()):
            raise ValueError(f"Different inputs or ordering in {path}: {job}")
        verify(job, r, lengths[job["id"]], table)
        uid = r["result"]["utterance"]
        if uid in seen or r["start_ns"] < last + job["idle_ms"] * MS or bool(r["warm_ns"]) != job["wake"]:
            raise ValueError(f"Invalid lifecycle or pacing in {path}: {uid}")
        seen.add(uid)
        last = r["end_ns"]
    if suite == "metal":
        attach_gpu(rows, path.with_suffix(".log"))
    return [r for r in rows if r["condition"] != "prime"]


def attach_gpu(rows, path):
    for r, trial in gpu_trials(rows, path.read_text().splitlines()):
        r["gpu_ms"] = gpu_ms(trial)
        # A preview may run past release. Only work during the final decode
        # belongs to that decode. The worker submits one request at a time.
        final = r["result"]
        start, end = final["started_ns"], final["ready_ns"]
        spans = [(a, b) for a, b in trial if start <= round(a * 1e9) and round(b * 1e9) <= end]
        r["final_gpu_ms"] = gpu_ms(spans)
        first = round(spans[0][0] * 1e9)
        r["before_first_gpu_ms"] = (first - start) / MS
        r["first_gpu_to_ready_ms"] = (end - first) / MS
        if r["wake"]:
            r["warm_gpu_ms"] = gpu_ms([(a, b) for a, b in trial if b * 1e9 <= r["start_ns"] + r["warm_ns"]])


def stock_api():
    os.environ["TRANSCRIBE_LIBRARY"] = str(WORK / "build/src/libtranscribe.dylib")
    sys.path.insert(0, str(WORK / "upstream/bindings/python/src"))
    import transcribe_cpp as tc

    tc.set_log_callback(None)
    return tc


def verify_previews(tc, model, rows, recordings=None):
    """Replay displayed prefixes independently of the Blood worker and WAV reader."""
    by_clip = defaultdict(dict)
    total = 0
    for r in rows:
        for item in r["previews"]:
            s = item["snapshot"]
            prefix = by_clip[r["id"], r["language"]]
            expected = s["text"], s["language"]
            if prefix.setdefault(s["samples"], expected) != expected:
                raise ValueError(f"Conflicting previews for {r['id']} at {s['samples']} samples")
            total += 1
    if not total:
        raise ValueError("No previews to verify")
    index = manifest() if recordings is None else None
    options = tc.ParakeetBufferedStreamOptions(left_ms=5600, chunk_ms=160, right_ms=160)
    path = model if isinstance(model, Path) else WORK / f"models/{model}.gguf"
    with tc.Model(path, backend="metal") as weights, weights.session() as session:
        if weights.device.kind != "metal" or not tc.native_commit().startswith("fcdf11c"):
            raise ValueError("Wrong backend or source revision")
        for (key, lang), prefixes in by_clip.items():
            pcm = memoryview(samples(index[key]) if recordings is None else recordings[key])
            if min(prefixes) <= 0 or max(prefixes) > len(pcm):
                raise ValueError(f"Invalid preview length for {key}")
            if model == "unified":
                with session.stream(language=lang, family=options) as stream:
                    for i in range(0, max(prefixes), 320):
                        stream.feed(pcm[i : i + 320])
                        if i + 320 in prefixes:
                            actual = stream.snapshot()
                            if prefixes.pop(i + 320) != (actual.text, actual.language):
                                raise ValueError(f"Wrong preview for {key} at {i + 320} samples")
                if prefixes:
                    raise ValueError(f"Unaligned previews for {key}")
            else:
                for n, expected in prefixes.items():
                    actual = session.run(pcm[:n], language=lang, timestamps="none")
                    if expected != (actual.text, actual.language):
                        raise ValueError(f"Wrong preview for {key} at {n} samples")
    return total


def revoked(old, new):
    """Count previously displayed scoring units replaced after the common prefix."""
    if new.startswith(old):
        return 0
    a, b = units(old), units(new)
    for i, (x, y) in enumerate(zip(a, b, strict=False)):
        if x != y:
            return len(a) - i
    return max(0, len(a) - len(b))


def stable_start_ns(row):
    """Earliest display of the first two final scoring units that survives all revisions."""
    prefix = units(row["result"]["text"])[:2]
    if not prefix:
        return None
    when = row["end_ns"]
    for item in reversed(row["previews"]):
        if units(item["snapshot"]["text"])[: len(prefix)] != prefix:
            break
        when = item["observed_ns"]
    return when


def preview_stats(rows):
    first, stable, gaps, queue, lag = [], [], [], [], []
    first_changed = final_only = 0
    rewrites = removed = changed = release_edits = 0
    for r in rows:
        when = stable_start_ns(r)
        if when is not None:
            stable.append((when - r["start_ns"]) / MS)
            final_only += int(when == r["end_ns"])
        previews = r["previews"]
        if not previews:
            continue
        visible = next((p for p in previews if p["snapshot"]["text"]), None)
        if visible:
            first.append((visible["observed_ns"] - r["start_ns"]) / MS)
            first_changed += int(units(visible["snapshot"]["text"])[:1] != units(r["result"]["text"])[:1])
        for item in previews:
            s = item["snapshot"]
            queue.append((s["started_ns"] - s["queued_ns"]) / MS)
            lag.append((item["observed_ns"] - r["start_ns"] - s["samples"] * 62500) / MS)
        for a, b in pairwise(previews):
            gaps.append((b["observed_ns"] - a["observed_ns"]) / MS)
            count = revoked(a["snapshot"]["text"], b["snapshot"]["text"])
            rewrites += int(count > 0)
            removed += count
        previous, final = previews[-1]["snapshot"]["text"], r["result"]["text"]
        changed += int(previous != final)
        release_edits += int(revoked(previous, final) > 0)
    return {
        "clips_with_preview": len(first),
        "first_ms": distribution(first),
        "first_unit_changed": first_changed,
        "clips_with_final_units": len(stable),
        "stable_start_ms": distribution(stable),
        "stable_only_at_final": final_only,
        "gaps_ms": distribution(gaps),
        "preview_queue_ms": distribution(queue),
        "audio_to_display_ms": distribution(lag),
        "transitions": len(gaps),
        "rewrites": rewrites,
        "revoked_units": removed,
        "changed_at_release": changed,
        "rewritten_at_release": release_edits,
    }


def release_ns(r):
    return r["start_ns"] + r["result"]["samples"] * 62500


def release_ms(r):
    return (r["end_ns"] - release_ns(r)) / MS


def live_stats(rows, offline):
    waits = [release_ms(r) for r in rows]
    busy = [r for r in rows if r["result"]["preview_in_flight"]]

    def queue(r):
        return (r["result"]["started_ns"] - r["result"]["queued_ns"]) / MS

    def delta(subset):
        return distribution([release_ms(r) - release_ms(offline[r["id"]]) for r in subset])

    def lag(r):
        return (r["result"]["queued_ns"] - release_ns(r)) / MS

    slow = max(rows, key=release_ms)
    final = slow["result"]
    return {
        "clips": len(rows),
        "end_to_text_ms": distribution([TAIL_MS + x for x in waits]),
        "release_ms": distribution(waits),
        "submission_lag_ms": distribution([lag(r) for r in rows]),
        "queue_ms": distribution([queue(r) for r in rows]),
        "slowest": {
            "id": slow["id"],
            "submission_lag_ms": round(lag(slow), 2),
            "queue_ms": round(queue(slow), 2),
            "inference_ms": round((final["ready_ns"] - final["started_ns"]) / MS, 2),
            "delivery_ms": round((slow["end_ns"] - final["ready_ns"]) / MS, 2),
        },
        "busy_at_release": len(busy),
        "busy_queue_ms": distribution([queue(r) for r in busy]),
        "paired_delta_ms": delta(rows),
        "busy_paired_delta_ms": delta(busy),
        "free_paired_delta_ms": delta(r for r in rows if not r["result"]["preview_in_flight"]),
        **(preview_stats(rows) if rows[0]["mode"] != "offline" else {}),
    }


def idle_stats(rows):
    by_mode = defaultdict(dict)
    for r in rows:
        by_mode[r["condition"]][r["id"]] = (r["end_ns"] - r["result"]["queued_ns"]) / MS

    def diff(a, b):
        return [v - by_mode[b][k] for k, v in by_mode[a].items()]

    return {
        "clips": len(by_mode["idle"]),
        "post_queue_ms": {m: distribution(list(v.values())) for m, v in by_mode.items()},
        "paced_minus_hot_ms": distribution(diff("paced", "hot")),
        "idle_minus_paced_ms": distribution(diff("idle", "paced")),
        "wake_minus_idle_ms": distribution(diff("wake", "idle")),
        "wake_faster": sum(x < 0 for x in diff("wake", "idle")),
        "warmup_ms": distribution([r["warm_ns"] / MS for r in rows if r["wake"]]),
    }


def summarize(out, model, suite, tc=None):
    rows = read(out, model, suite)
    if suite == "idle":
        return idle_stats(rows)
    if suite in ("check", "smoke"):
        return {"verified": len(rows)}
    filters = {r.get("vad") for r in rows if r["mode"] == "live"}
    if len(filters) > 1 or any("vad" in r and r["mode"] != "live" for r in rows):
        raise ValueError("Inconsistent voice detection settings in replay")
    vad = next(iter(filters), None)
    data = {"live_vad": vad} if vad else {}
    if suite == "pause":
        conditions = defaultdict(list)
        for r in rows:
            conditions[r["condition"]].append(r)
        for name, subset in conditions.items():
            data[name] = {
                "release_ms": distribution([release_ms(r) for r in subset]),
                "warmup_ms": distribution([r["warm_ns"] / MS for r in subset]),
                **preview_stats(subset),
            }
        if tc is not None:
            data["verified_previews"] = verify_previews(tc, model, rows)
        return data
    groups = defaultdict(list)
    index = manifest()
    for r in rows:
        if r["condition"] == "trial":
            groups[index[r["id"]]["group"], r["mode"]].append(r)
    for (group, mode), subset in sorted(groups.items()):
        if suite == "live":
            baseline = {r["id"]: r for r in groups[group, "offline"]}
            data[f"{group}-{mode}"] = live_stats(subset, baseline)
        else:
            data[f"{group}-{mode}"] = {
                "gpu_ms": distribution([r["gpu_ms"] for r in subset]),
                "gpu_ms_per_second": distribution(
                    [r["gpu_ms"] * 16000 / r["result"]["samples"] for r in subset]
                ),
                # Means add across phases. GPU execution is a subset of
                # first_gpu_to_ready_ms, which also includes CPU work.
                "final_means": {
                    name: round(fmean(r[name] for r in subset), 2)
                    for name in ("before_first_gpu_ms", "first_gpu_to_ready_ms", "final_gpu_ms")
                },
            }
    if suite == "metal":
        data["warmup_gpu_ms"] = distribution([r["warm_gpu_ms"] for r in rows if r["wake"]])
    if suite == "live" and tc is not None:
        data["verified_previews"] = verify_previews(tc, model, rows)
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--suite", choices=SUITES)
    p.add_argument("--model", choices=SMOKE)
    p.add_argument("--verify-previews", action="store_true", help="check displayed live text on stock Metal")
    a = p.parse_args()
    if a.verify_previews and a.suite not in (None, "live", "pause"):
        p.error("--verify-previews needs the live or pause suite")
    models = [a.model] if a.model else SMOKE
    suites = [a.suite] if a.suite else DEFAULT_SUITES
    tc = stock_api() if a.verify_previews else None
    report = {model: {suite: summarize(a.out, model, suite, tc) for suite in suites} for model in models}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
