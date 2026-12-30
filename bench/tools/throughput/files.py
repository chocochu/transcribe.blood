"""Time transcription of complete recordings with the same C client and both libraries."""

import argparse
import json
import math
import os
import random
import struct
import subprocess
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path[:0] = [str(TOOLS / "compatibility/swap"), str(TOOLS / "latency/replay")]
from check import (
    COMMIT,
    check_library,
    check_source,
    loaded_images,
    loader,
    model_hash,
    quiet,
    sha,
)
from replay import SMOKE, manifest, reference, samples
from paths import LINUX, MODELS, PROBE, STOCK, UPSTREAM, is_pinned
from score import gpu_ms, gpu_trials, p95, rtfx

WORKLOADS = {"hk17": ("mix", "yue", 0), "unified": ("en", "en", 0), "unified-stream": ("en", "en", 320)}


def recordings(workload, smoke):
    group, lang, window = WORKLOADS[workload]
    model = workload.split("-")[0]
    table, clips = reference(model), manifest()
    keys = [k for k, v in clips.items() if v["group"] == group and v["split"] == "eval"]
    if len(keys) != (69 if group == "mix" else 35):
        raise ValueError(f"Unexpected {group} split")
    keys.sort(key=lambda k: int(clips[k]["end_ms"]))
    prime = [keys[0], keys[-1], keys[len(keys) // 2]]
    random.Random(1441).shuffle(keys)
    if smoke:
        keys = [SMOKE[model]]
        prime = keys
    audio = {}
    for k in keys:
        ref = table[k, lang, window]
        if ref["status"] != "ok":
            raise ValueError(f"{k}: failed reference")
        pcm = samples(clips[k])
        audio[k] = (struct.pack("<I", len(pcm)) + pcm.tobytes(), ref["text"], ref["detected"])
    return prime, keys, audio


def read_row(pipe, key, audio, previous):
    fields = pipe.readline().split()
    if len(fields) != 12:
        raise ValueError(f"{key}: incomplete latency row")
    n, start, flush, end, cpu, peak = map(int, fields[:6])
    pcm, expected, lang = audio[key]
    status, size = map(int, fields[-2:])
    if status and (expected is not None or status not in (18, 19)):
        raise ValueError(f"{key}: incomplete result (status {status})")
    if size < 0 or (expected is not None and size != len(expected.encode())):
        raise ValueError(f"{key}: invalid text length")
    raw = pipe.read(size)
    if len(raw) != size:
        raise ValueError(f"{key}: incomplete transcript")
    detected = fields[9].decode()
    if lang is not None and detected != (lang or "-"):
        raise ValueError(f"{key}: unexpected language {fields[9]!r}")
    text = raw.decode()
    if (expected is not None and text != expected) or n * 4 + 4 != len(pcm):
        raise ValueError(f"{key}: {n} samples, got {raw!r}, expected {expected!r}")
    if not previous < start <= flush < end or cpu <= 0 or peak <= 0:
        raise ValueError(f"{key}: invalid clock or resident size")
    mel, encode, decode = map(float, fields[6:9])
    if not all(math.isfinite(t) and t >= 0 for t in (mel, encode, decode)):
        raise ValueError(f"{key}: invalid stage timing")
    row = {
        "id": key,
        "samples": n,
        "start_ns": start,
        "end_ns": end,
        "wall_ms": (end - start) / 1e6,
        "flush_ms": (end - flush) / 1e6,
        "cpu_ms": cpu / 1e6,
        "peak_bytes": peak,
        "mel_ms": mel,
        "encode_ms": encode,
        "decode_ms": decode,
    }
    # New evaluation sets have human labels, but no frozen engine outputs.
    if expected is None:
        row["hyp_text"] = text
        row["status"] = status
        row["detected"] = "" if detected == "-" else detected
    return row


def batches(prime, keys, alternate):
    """Each batch uses fresh clients. Pass 0 always means stock ran first."""
    orders = (("stock", "blood"), ("blood", "stock"))
    if not alternate:
        for i, clips in enumerate((keys, keys[::-1])):
            for side in orders[i]:
                yield [(side, k, i, j < len(prime)) for j, k in enumerate(prime + clips)]
        return

    def pairs(clips, warmup):
        return [(side, k, i % 2, warmup) for i, k in enumerate(clips) for side in orders[i % 2]]

    # Reverse both the clip order and the provider order for each return pair.
    forward = pairs(keys, False)
    backward = [(side, k, 1 - order, False) for side, k, order, _ in reversed(forward)]
    yield pairs(prime, True) + forward + backward


@contextmanager
def resident(client, library, model, lang, audio, *, stream=False, gpu=False, cpu=False):
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("DYLD_", "TRANSCRIBE_", "PHASE0_", "GGML_"))
    }
    env.update(loader(library))
    if gpu:
        env["PHASE0_METAL" if library == PROBE else "TRANSCRIBE_BLOOD_GPU_TIMES"] = "1"
    if cpu:
        env["TRANSCRIBE_BACKENDS"] = "cpu"
    args = [client, model, lang, "stream" if stream else "offline"]
    rows = []
    with (
        tempfile.TemporaryFile() as log,
        subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as proc,
    ):
        try:
            header = proc.stdout.readline().decode().split()
            if len(header) != 2:
                log.seek(0)
                errors = quiet(log.read().decode(errors="replace"))
                raise RuntimeError(f"{library}: missing version\n{errors[-950:]}")
            version, commit = header
            if version != "0.6.0":
                raise ValueError(f"Unexpected version {version}")
            if library in (STOCK, PROBE) and not is_pinned(commit, COMMIT):
                raise ValueError(f"Unexpected stock commit {commit}")

            def submit(key, previous):
                proc.stdin.write(audio[key][0])
                proc.stdin.flush()
                row = read_row(proc.stdout, key, audio, previous)
                if gpu:
                    rows.append(row)
                return row

            yield commit, submit
            proc.stdin.close()
            if proc.wait(timeout=60) or proc.stdout.read():
                raise RuntimeError(f"{library}: unexpected client output or exit status")
        finally:
            if proc.poll() is None:
                proc.kill()
        log.seek(0)
        trace = log.read().decode(errors="replace")
    loaded_images(trace, library)
    if gpu:
        lines = (line for line in trace.splitlines() if line.startswith("gpu_interval "))
        for row, trial in gpu_trials(rows, lines):
            row["gpu_ms"] = gpu_ms(trial)


def summarize(rows):
    def stats(a):
        return [round(median(a), 3), round(p95(a), 3)]

    summary = {}
    fields = ["wall_ms", "cpu_ms", "mel_ms", "encode_ms", "decode_ms"]
    if rows[0]["workload"] == "unified-stream":
        fields.append("flush_ms")
    if "gpu_ms" in rows[0]:
        fields.append("gpu_ms")
    by_side = {}
    for side in ("stock", "blood"):
        arm = [r for r in rows if r["side"] == side and not r["prime"]]
        by_side[side] = {(r["pass"], r["id"]): r["wall_ms"] for r in arm}
        if len(by_side[side]) != len(arm):
            raise ValueError("Duplicate observations")
        summary[side] = {k: stats([r[k] for r in arm]) for k in fields}
        if "gpu_ms" not in fields:
            samples = sum(r["samples"] for r in arm)
            wall = sum(r["wall_ms"] for r in arm)
            summary[side]["rtfx"] = round(rtfx(samples, wall), 3)
        summary[side]["peak_mib"] = round(max(r["peak_bytes"] for r in arm) / 2**20, 2)
    a, b = by_side.values()
    ids = {k for i, k in a}
    if a.keys() != b.keys() or set(a) != {(i, k) for k in ids for i in range(2)}:
        raise ValueError("Missing pair")
    deltas = [b[k] - a[k] for k in a]
    return dict(
        pairs=len(deltas),
        faster=sum(d < 0 for d in deltas),
        paired_delta_ms=stats(deltas),
        paired_median_by_pass_ms=[round(median(b[i, k] - a[i, k] for k in ids), 3) for i in range(2)],
        **summary,
    )


def build_client(directory):
    client = Path(directory) / "latency"
    subprocess.run(
        [
            "clang",
            "-std=gnu11",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            f"-I{UPSTREAM}/include",
            HERE / "files.c",
            f"-L{STOCK.parent}",
            "-ltranscribe",
            f"-Wl,-rpath,{STOCK.parent}",
            "-o",
            client,
        ],
        check=True,
    )
    return client


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--alternate", action="store_true", help="Compare each clip on both resident clients before advancing"
    )
    mode.add_argument(
        "--gpu", action="store_true", help="Use the instrumented stock build in a separate pass"
    )
    args = parser.parse_args()
    stock = PROBE if args.gpu else STOCK
    candidate = args.candidate.resolve(strict=True)
    check_source()
    check_library(STOCK)
    check_library(candidate)
    libs = {"stock": stock, "blood": candidate}
    args.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as temp:
        client = build_client(temp)
        report = {
            "client": sha(client),
            "libraries": {k: sha(v) for k, v in libs.items()},
            "smoke": args.smoke,
            "gpu": args.gpu,
            "alternate": args.alternate,
            "models": {},
            "commits": {},
        }
        for workload, (_, lang, window) in WORKLOADS.items():
            if LINUX and window:
                print(workload, "left out. transcribe.cpp v0.6.0 returns no text when it streams on CUDA")
                continue
            family = workload.split("-")[0]
            model = MODELS / f"{family}.gguf"
            if family not in report["models"]:
                identity = sha(model)
                if identity != model_hash(family):
                    raise ValueError(f"{model}: checkpoint changed")
                report["models"][family] = identity
            prime, keys, audio = recordings(workload, args.smoke)
            rows = []
            previous = 0
            for batch in batches(prime, keys, args.alternate):
                with ExitStack() as stack:
                    sessions = {}
                    for side, key, order, warmup in batch:
                        if side not in sessions:
                            arm = resident(
                                client, libs[side], model, lang, audio, stream=bool(window), gpu=args.gpu
                            )
                            commit, sessions[side] = stack.enter_context(arm)
                            if report["commits"].setdefault(side, commit) != commit:
                                raise ValueError("Client version changed")
                        row = sessions[side](key, previous)
                        previous = row["end_ns"]
                        row.update(workload=workload, side=side, prime=warmup)
                        row["pass"] = order
                        rows.append(row)
            with (args.out / f"{workload}.jsonl").open("x") as f:
                for row in rows:
                    f.write(json.dumps(row, allow_nan=False) + "\n")
            report[workload] = summarize(rows)
            print(workload, report[workload], flush=True)
        (args.out / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
