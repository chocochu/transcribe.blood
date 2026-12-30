"""Measure warm transcribe_run on stock Metal and native Metal in both orders."""

import argparse
import json
import math
import multiprocessing
import os
import platform
import subprocess
import sys
from pathlib import Path
from statistics import median

from fixtures import (
    CASES,
    METAL,
    METAL_PROBE,
    NATIVE,
    SHA256,
    add_cases,
    digest,
    verify,
)
from run import METAL_GOLDEN, differences, observe, open_session, read_rows
from score import gpu_ms, p95

DEFAULT = ("jfk-en", "es-auto", "dots-en")
ORDER = ("metal", "native", "native", "metal")


def measure(path, side, library, cases, repeats, gpu):
    def logger(_level, msg):
        if msg.startswith("gpu_interval "):
            os.write(2, (msg.strip() + "\n").encode())

    if gpu:
        # The stock observer uses the binding callback. The native bridge
        # writes to stderr. Preserve both logs on the same macOS uptime clock.
        with path.with_suffix(".gpu").open("xb") as log:
            os.dup2(log.fileno(), 2)
        if side == "metal":
            side = "metal-probe"
            os.environ["PHASE0_METAL"] = "1"
        else:
            os.environ["TRANSCRIBE_BLOOD_GPU_TIMES"] = "1"
    with open_session(side, library, logger if gpu else None) as (tc, session), path.open("x") as f:
        for case in cases:
            if observe(tc, session, case)["status"]:
                raise ValueError(f"Warmup failed on {case.id}")
        for trial in range(repeats):
            for case in cases:
                row = observe(tc, session, case, measure=True)
                print(json.dumps(dict(row, trial=trial), ensure_ascii=False, allow_nan=False), file=f)


def schedule(out, cases):
    for i, side in enumerate(ORDER):
        yield out / f"{i + 1}-{side}.jsonl", side, cases if i < 2 else cases[::-1]


def attach_gpu(rows, path):
    spans = []
    for line in path.read_text().splitlines():
        if line.startswith("gpu_interval "):
            _, a, b = line.split()
            spans.append((float(a), float(b)))
    spans.sort(reverse=True)
    # Ignore loading and warmups. Every subsequent interval must be wholly
    # contained in one transcribe_run. Sort by timestamp, not callback order.
    while spans and spans[-1][1] * 1e9 < rows[0]["timing"]["start_ns"]:
        spans.pop()
    for row in rows:
        t = row["timing"]
        trial = []
        while spans and spans[-1][0] * 1e9 <= t["end_ns"]:
            a, b = spans.pop()
            if a * 1e9 < t["start_ns"] or b * 1e9 > t["end_ns"]:
                raise ValueError(f"GPU interval outside {row['id']} in {path}")
            trial.append((a, b))
        t["gpu_ms"] = gpu_ms(trial)
    if spans:
        raise ValueError(f"Extra GPU intervals after last trial in {path}")


def summarize(out, cases, repeats, gpu=False):
    golden = read_rows(METAL_GOLDEN)
    metric = "gpu_ms" if gpu else "wall_ms"
    first, changed, drift, peaks = {}, {}, {}, {}
    times = {c.id: {"metal": [], "native": []} for c in cases}
    for path, side, sequence in schedule(out, cases):
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        if gpu and rows:
            attach_gpu(rows, path.with_suffix(".gpu"))
        jobs = ((n, c.id) for n in range(repeats) for c in sequence)
        for (n, key), row in zip(jobs, rows, strict=True):
            if (row.pop("trial"), row["id"], row["input_sha256"]) != (
                n,
                key,
                golden[key]["input_sha256"],
            ):
                raise ValueError(f"Unexpected trial or input at {path.name} {n}/{key}")
            ms = row["timing"][metric]
            if row["request"] != golden[key]["request"]:
                raise ValueError(f"Changed request for {key}")
            if row["status"] or not math.isfinite(ms) or ms <= 0:
                raise ValueError(f"Missing successful measurement at {path.name} {n}/{key}")
            times[key][side].append(ms)
            peaks[path.stem] = max(peaks.get(path.stem, 0), row["timing"]["process_peak_bytes"])
            # The first stock Metal run supplies the same-device reference.
            fields = differences(first.setdefault(key, row), row, drift, strict=False)
            if fields:
                changed[f"{path.stem}/{n}/{key}"] = fields
    stats = {}
    for key, pair in times.items():
        delta = [b - a for a, b in zip(pair["metal"], pair["native"], strict=True)]
        stats[key] = dict(
            seconds=golden[key]["samples"] / 16000,
            pairs=len(delta),
            paired_native_minus_stock_ms=median(delta),
            native_faster=sum(x < 0 for x in delta),
            **{side: {"median_ms": median(v), "p95_ms": p95(v)} for side, v in pair.items()},
        )
    return {
        "metric": metric,
        "clips": stats,
        "differences": changed,
        "max_abs_drift": drift,
        "peak_rss_bytes": peaks,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path, help="New directory for four raw JSONL files and summary")
    p.add_argument("--native", type=Path, default=NATIVE)
    p.add_argument("--gpu", action="store_true", help="Measure GPU intervals in a separate probe run")
    add_cases(p)
    p.add_argument("--repeats", type=int, default=10, help="Measured repeats per case per order")
    args = p.parse_args()
    if (
        sys.platform != "darwin"
        or args.repeats <= 0
        or os.getenv("TRANSCRIBE_DUMP_DIR")
        or os.getenv("WHISPERREF_TOKENS")
        or os.getenv("PHASE0_METAL")
        or os.getenv("TRANSCRIBE_BLOOD_GPU_TIMES")
    ):
        p.error("Use macOS, positive repeats, and no debug dumps")
    verify()
    golden = read_rows(METAL_GOLDEN)
    cases = [c for c in CASES if c.id in (args.case or DEFAULT)]
    if any(golden[c.id]["status"] for c in cases):
        p.error("Only successful transcription cases can be timed")
    libraries = {
        "metal": METAL_PROBE if args.gpu else METAL,
        "native": args.native.resolve(strict=True),
    }
    hashes = {key: digest(path) for key, path in libraries.items()}
    if hashes["metal"] == hashes["native"]:
        p.error("Identical libraries on both sides")
    args.out.mkdir(parents=True)
    for path, side, sequence in schedule(args.out, cases):
        worker = multiprocessing.get_context("spawn").Process(
            target=measure, args=(path, side, libraries[side], sequence, args.repeats, args.gpu)
        )
        worker.start()
        worker.join()
        if worker.exitcode:
            raise SystemExit(f"{path.name} failed with exit {worker.exitcode}")
    verify()
    if any(hashes[k] != digest(path) for k, path in libraries.items()):
        raise ValueError("Library changed during measurement")
    report = dict(
        platform=platform.platform(),
        python=platform.python_version(),
        order=ORDER,
        chip=subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
        threads=2,
        warmups_per_case=1,
        model_sha256=SHA256,
        libraries=hashes,
        **summarize(args.out, cases, args.repeats, args.gpu),
    )
    text = json.dumps(report, indent=2, allow_nan=False)
    (args.out / "summary.json").write_text(text + "\n")
    print(text)
    return int(bool(report["differences"]))


if __name__ == "__main__":
    sys.exit(main())
