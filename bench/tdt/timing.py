"""Paired warm TDT measurements on idle Metal, with stock and native in both orders."""

import argparse
import hashlib
import json
import multiprocessing
import os
import platform
import resource
import subprocess
import sys
from bisect import bisect_left
from dataclasses import asdict
from pathlib import Path
from statistics import median
from time import perf_counter_ns, process_time_ns

from fixtures import (
    NATIVE,
    PROBE,
    SHA256,
    SHORT,
    STOCK,
    file_sha,
    is_stock_binary,
    recordings,
    verify_model,
)
from run import REQUEST, THREADS, differences, encode, open_session, read_rows, snapshot
from score import gpu_ms, p95

CLIPS = (SHORT, "fleurs-de", "ru-long")
PASSES = (("stock", "native"), ("native", "stock"))


def schedule(out):
    for i, order in enumerate(PASSES):
        for side in order:
            yield out / f"{side}-{i + 1}.jsonl", side, CLIPS if i == 0 else CLIPS[::-1]


def measure(path, library, clips, repeats, gpu):
    def logger(_level, message):
        if message.startswith("gpu_interval "):
            os.write(2, (message.strip() + "\n").encode())

    if gpu:
        # The native bridge logs to stderr. Route the stock callback there too.
        with path.with_suffix(".gpu").open("xb") as log:
            os.dup2(log.fileno(), 2)
        os.environ["PHASE0_METAL" if library == PROBE else "TRANSCRIBE_BLOOD_GPU_TIMES"] = "1"
    audio, reference = recordings(), read_rows()
    for name in clips:
        if hashlib.sha256(audio[name]).hexdigest() != reference[name]["sha256"]:
            raise ValueError(f"Changed input for {name}")
    with open_session(library, "metal", logger if gpu else None) as (tc, session), path.open("x") as out:
        for name in clips:
            session.run(audio[name], **REQUEST)
        for i in range(repeats):
            for name in clips:
                pcm = audio[name]
                cpu = process_time_ns()
                start = perf_counter_ns()
                result = session.run(pcm, **REQUEST)
                wall_ns = perf_counter_ns() - start
                cpu_ns = process_time_ns() - cpu
                row = {
                    "id": name,
                    "repeat": i,
                    "sha256": reference[name]["sha256"],
                    "start_ns": start,
                    "wall_ns": wall_ns,
                    "cpu_ns": cpu_ns,
                    "maxrss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    "timings": asdict(result.timings),
                    "result": snapshot(tc, result),
                }
                print(encode(row), file=out)
                del result


def attach_gpu(rows, path):
    """Match completion times to calls, independent of callback arrival order."""
    ends = [r["start_ns"] + r["wall_ns"] for r in rows]
    spans = [[] for _ in rows]
    for line in path.read_text().splitlines():
        if not line.startswith("gpu_interval "):
            continue
        start, end = map(float, line.split()[1:])
        if not 0 < start <= end:
            raise ValueError(f"Invalid GPU interval in {path}")
        if end * 1e9 < rows[0]["start_ns"]:
            continue  # Loading and warmup.
        i = bisect_left(ends, end * 1e9)
        if i == len(rows) or start * 1e9 < rows[i]["start_ns"]:
            raise ValueError(f"GPU interval outside a trial in {path}")
        spans[i].append((start, end))
    for row, trial in zip(rows, spans, strict=True):
        row["gpu_ms"] = gpu_ms(trial)


def summarize(out, repeats, gpu=False):
    reference, first, deltas = read_rows(), {}, []
    times = {name: {"stock": [], "native": []} for name in CLIPS}
    peaks = {}
    for path, side, clips in schedule(out):
        rows = [json.loads(s) for s in path.read_text().splitlines()]
        if gpu:
            attach_gpu(rows, path.with_suffix(".gpu"))
        peaks[path.stem] = max(r["maxrss_bytes"] for r in rows)
        plan = ((n, k) for n in range(repeats) for k in clips)
        for (n, key), row in zip(plan, rows, strict=True):
            if (row["repeat"], row["id"], row["sha256"]) != (n, key, reference[key]["sha256"]):
                raise ValueError(f"{path.name} has a different input or schedule at {n}/{key}")
            if row["wall_ns"] <= 0 or not row["result"]["tokens"]:
                raise ValueError(f"{path.name} missing measurement or tokens at {n}/{key}")
            times[key][side].append(row["gpu_ms"] if gpu else row["wall_ns"] / 1e6)
            # Check native runs and later stock runs against the first stock Metal result.
            expected = first.setdefault(key, row["result"])
            for issue in differences(expected, row["result"], deltas):
                raise ValueError(f"{path.name} {n}/{key} {issue}")
    results = {}
    for key, pair in times.items():
        change = [b - a for a, b in zip(pair["stock"], pair["native"], strict=True)]
        results[key] = {
            "seconds": reference[key]["samples"] / 16000,
            "pairs": len(change),
            "paired_native_minus_stock_ms": median(change),
            "native_faster": sum(v < 0 for v in change),
            **{k: {"median_ms": median(v), "p95_ms": p95(v)} for k, v in pair.items()},
        }
    return {
        "metric": "gpu_ms" if gpu else "wall_ms",
        "clips": results,
        "peak_rss_bytes": peaks,
        "max_confidence_delta": max(deltas, default=0),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path, help="New directory for raw JSONL passes and summary")
    p.add_argument("--native", type=Path, default=NATIVE)
    p.add_argument("--gpu", action="store_true", help="Use the separate Metal command-buffer probe")
    count = p.add_mutually_exclusive_group()
    count.add_argument(
        "--repeats", type=int, default=10, help="Per clip per order (default 20 pairs per clip)"
    )
    count.add_argument(
        "--smoke", dest="repeats", action="store_const", const=1, help="One trial per clip per order"
    )
    args = p.parse_args()
    if args.repeats < 1 or sys.platform != "darwin":
        p.error("Use macOS and positive repeats")
    if any(
        k.startswith(("TRANSCRIBE_", "GGML_", "PHASE0_METAL")) and k != "TRANSCRIBE_LIBRARY"
        for k in os.environ
    ):
        p.error("Remove transcribe.cpp, ggml and Metal probe environment overrides")
    verify_model()
    libraries = {"stock": PROBE if args.gpu else STOCK, "native": args.native.resolve(strict=True)}
    hashes = {name: file_sha(lib) for name, lib in libraries.items()}
    if is_stock_binary(args.native):
        p.error("Native path points to a stock binary")
    args.out.mkdir(parents=True)
    # A fresh interpreter per pass avoids provider caching and shared native state.
    for path, side, clips in schedule(args.out):
        proc = multiprocessing.get_context("spawn").Process(
            target=measure, args=(path, libraries[side], clips, args.repeats, args.gpu)
        )
        proc.start()
        proc.join()
        if proc.exitcode:
            raise SystemExit(f"Failed {path.name}, exit {proc.exitcode}")
    verify_model()
    if hashes != {name: file_sha(lib) for name, lib in libraries.items()}:
        raise ValueError("Library changed during measurements")
    report = dict(
        platform=platform.platform(),
        python=platform.python_version(),
        backend="metal",
        chip=subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
        threads=THREADS,
        **REQUEST,
        warmups_per_clip=1,
        order=PASSES,
        libraries=hashes,
        model_sha256=SHA256,
        **summarize(args.out, args.repeats, args.gpu),
    )
    text = json.dumps(report, indent=2, allow_nan=False)
    (args.out / "summary.json").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
