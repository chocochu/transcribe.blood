"""Pair the verified replay and library logs, keeping probe times separate from wall times."""

import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "m1"))
from report import manifest, read, release_ms
from score import gpu_ms, gpu_trials


def records(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def sessions(root):
    clips = manifest()
    binaries = None
    previous = 0
    for model, name, offset in (
        ("hk17", "paired-hk", 0),
        ("unified", "paired", 0),
        ("unified", "unified-repeat", 2),
    ):
        inputs = (root / name / "binaries.sha256").read_text().splitlines()
        hashes = [line.split()[0] for line in inputs]
        if len(hashes) != 2 or hashes[0] == hashes[1] or (binaries and hashes != binaries):
            raise ValueError(f"Inconsistent replay binaries in {name}")
        binaries = hashes
        # The repeat must use new trials, even when its schedule and inputs match.
        if not offset:
            previous = 0
        for client in ("stock1", "native1", "native2", "stock2"):
            path = root / name / client
            side = "stock" if client.startswith("stock") else "blood"
            order = int(client[-1])
            # read() validates each schedule and final against the frozen reference.
            rows = read(path, model, "live")
            traces = read(path, model, "metal") if order == 1 else []
            if any(r.get("vad") for r in rows + traces):
                raise ValueError(f"Expected unfiltered audio in {path}")
            if rows[0]["start_ns"] <= previous:
                raise ValueError(f"Unexpected replay order in {path}")
            previous = rows[-1]["end_ns"]
            report = json.loads((path / "verified.json").read_text())[model]["live"]
            if report["verified_previews"] != sum(len(r["previews"]) for r in rows):
                raise ValueError(f"Unchecked partial results in {path}")
            probe = {(r["id"], r["mode"]): r["gpu_ms"] for r in traces if r["condition"] == "trial"}
            for r in rows:
                clip, mode = r["id"], r["mode"]
                key = {
                    "workload": model,
                    "group": clips[clip]["group"],
                    "mode": mode,
                    "pass_id": order + offset,
                    "clip": clip,
                    "samples": r["result"]["samples"],
                }
                metrics = {
                    "ms": release_ms(r),
                    "previews": len(r["previews"]),
                    "gpu_ms": probe[clip, mode] if order == 1 else "",
                }
                yield key, side, metrics


def checked_run(path, digest):
    info = json.loads((path / "summary.json").read_text())
    libraries = info["libraries"]
    if libraries.get("blood", libraries.get("native")) != digest:
        raise ValueError(f"Different candidate in {path}")
    probe = info.get("gpu", info.get("metric") == "gpu_ms")
    if (
        probe != path.name.endswith("-gpu")
        or info.get("alternate", False) != (path.name == "adjacent")
        or info.get("differences")
        or info.get("smoke")
    ):
        raise ValueError(f"Unexpected run in {path}")
    return info


def call_index(path, model):
    rows = [r for r in records(path / f"{model}.jsonl") if not r["prime"]]
    # The alternating client reverses the order of clips as well as the engines.
    index = {(r["pass"], r["id"], r["side"]): r for r in rows}
    if len(index) != len(rows) or any(r["workload"] != model for r in rows):
        raise ValueError(f"Invalid {model} calls in {path}")
    return index


def calls(root, digest):
    paths = [root / name for name in ("swap-wall", "swap-repeat", "swap-gpu", "adjacent")]
    reports = [checked_run(p, digest) for p in paths]
    for report in reports[1:]:
        if any(report[k] != reports[0][k] for k in ("models", "commits", "client")):
            raise ValueError("Different inputs or clients across file runs")
        if not report["gpu"] and report["libraries"] != reports[0]["libraries"]:
            raise ValueError("Different libraries across uninstrumented file runs")
    for model in ("hk17", "unified", "unified-stream"):
        first, repeat, gpu, adjacent = (call_index(p, model) for p in paths)
        if not first.keys() == repeat.keys() == gpu.keys() == adjacent.keys():
            raise ValueError(f"Unmatched {model} calls")
        for offset, run in ((0, first), (2, repeat)):
            for index, r in run.items():
                order, clip, side = index
                samples = first[index]["samples"]
                if any(arm[index]["samples"] != samples for arm in (repeat, gpu, adjacent)):
                    raise ValueError(f"Different recording lengths for {index}")
                if first[index]["start_ns"] == repeat[index]["start_ns"]:
                    raise ValueError(f"Reused timing for {index}")
                key = {
                    "workload": model,
                    "pass_id": order + 1 + offset,
                    "clip": clip,
                    "samples": samples,
                }
                metrics = {
                    "ms": r["wall_ms"],
                    "flush_ms": r["flush_ms"] if model == "unified-stream" else "",
                    "gpu_ms": gpu[index]["gpu_ms"] if not offset else "",
                    "adjacent_ms": adjacent[index]["wall_ms"] if not offset else "",
                }
                yield key, side, metrics


def checkpoints(root, digest):
    for model, names in (
        ("tdt", ("stock-1", "native-1", "native-2", "stock-2")),
        ("whisper", ("1-metal", "2-native", "3-native", "4-metal")),
    ):
        wall, gpu = root / f"{model}-wall", root / f"{model}-gpu"
        timing, trace = (checked_run(p, digest) for p in (wall, gpu))
        if any(timing[k] != trace[k] for k in ("order", "model_sha256", "threads")):
            raise ValueError(f"Different {model} configurations")
        clips = timing["clips"]
        trial, checksum = ("repeat", "sha256") if model == "tdt" else ("trial", "input_sha256")
        for i, name in enumerate(names):
            rows, probe = (records(p / f"{name}.jsonl") for p in (wall, gpu))
            for r in probe:
                if model == "tdt":
                    r["end_ns"] = r["start_ns"] + r["wall_ns"]
                else:
                    r.update(r["timing"])
            lines = (
                s
                for s in (gpu / f"{name}.gpu").read_text().splitlines()
                if s.startswith("gpu_interval ")
            )
            for r, (p, spans) in zip(rows, gpu_trials(probe, lines), strict=True):
                if any(r[k] != p[k] for k in ("id", trial, checksum)):
                    raise ValueError(f"Unmatched {model} trial in {name}")
                key = {
                    "workload": model,
                    "pass_id": i // 2 + 1,
                    "clip": r["id"],
                    "trial": r[trial] + 1,
                    "samples": round(clips[r["id"]]["seconds"] * 16000),
                }
                ms = r["wall_ns"] / 1e6 if model == "tdt" else r["timing"]["wall_ms"]
                yield key, "stock" if i in (0, 3) else "blood", {"ms": ms, "gpu_ms": gpu_ms(spans)}


def full_files(root, digest):
    """Keep per-pass totals for the full collections. Transcripts stay local."""
    for split, model, language in (("cv-yue", "hk17", "yue"), ("test-clean", "unified", "en")):
        first = {}
        paths = [root / f"{split}-{suffix}" for suffix in ("forward", "reverse")]
        repeated = [root / "repeat" / path.name for path in paths]
        if any(path.exists() for path in repeated):
            paths.extend(repeated)
        for order, path in enumerate(paths, 1):
            reverse = order % 2 == 0
            info = json.loads((path / "summary.json").read_text())
            if (
                info["smoke"]
                or info.get("reverse", False) != reverse
                or (info["split"], info["model"], info["language"]) != (split, model, language)
                or info["blood"]["library"] != digest
            ):
                raise ValueError(f"Unexpected full-file run in {path}")
            stock = records(path / "stock.jsonl")
            blood = records(path / "blood.jsonl")
            if len({r["id"] for r in stock}) != len(stock):
                raise ValueError(f"Duplicate recording in {path}")
            same = faster = 0
            for a, b in zip(stock, blood, strict=True):
                if any(a[k] != b[k] for k in ("id", "samples", "ref_text")):
                    raise ValueError(f"Unpaired recordings in {path}")
                same += a["hyp_text"] == b["hyp_text"]
                faster += b["latency_ms"] < a["latency_ms"]
            for side, rows in (("stock", stock), ("blood", blood)):
                meta = info[side]
                times = [r.pop("latency_ms") for r in rows]
                if any(not math.isfinite(t) or t <= 0 for t in times):
                    raise ValueError(f"Invalid time in {path} for {side}")
                result = info["weights"], meta["library"], rows[::-1] if reverse else rows
                if first.setdefault(side, result) != result:
                    raise ValueError(f"Different inputs, order or results in {path} for {side}")
                key = {
                    "split": split,
                    "pass_id": order,
                    "files": len(rows),
                    "scored": sum(r["edits"] is not None for r in rows),
                    "samples": sum(r["samples"] for r in rows),
                    "metric": info["metric"],
                    "units": sum(r["units"] for r in rows),
                    "identical_text": same,
                    "blood_faster": faster,
                }
                values = {
                    "ms": math.fsum(times),
                    "edits": sum(r["edits"] or 0 for r in rows),
                    "partial": sum(r["status"] != 0 for r in rows),
                }
                yield key, side, values


def paired(measurements):
    pairs = {}
    for key, side, values in measurements:
        row = pairs.setdefault(tuple(key.values()), dict(key))
        if side + "_ms" in row:
            raise ValueError(f"Duplicate {side} in {key}")
        row.update(
            {f"{side}_{k}": round(v, 6) if isinstance(v, float) else v for k, v in values.items()}
        )
    if not pairs:
        raise ValueError("No paired measurements")
    fields = next(iter(pairs.values())).keys()
    if not {"stock_ms", "blood_ms"} <= fields or any(r.keys() != fields for r in pairs.values()):
        raise ValueError("Incomplete pairs")
    return list(pairs.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Directory of completed benchmark runs")
    parser.add_argument("--candidate", required=True, type=Path, help="Unpacked libtranscribe.dylib")
    parser.add_argument("--full-files", action="store_true", help="Collect the full-file passes only")
    args = parser.parse_args()
    digest = hashlib.sha256(args.candidate.read_bytes()).hexdigest()
    if args.full_files:
        tables = {"rc-full.tsv": paired(full_files(args.root, digest))}
    else:
        tables = {
            "rc-live.tsv": paired(sessions(args.root)),
            "rc-api.tsv": paired(calls(args.root, digest)),
            "rc-checkpoints.tsv": paired(checkpoints(args.root, digest)),
        }
    for name, rows in tables.items():
        with (args.root / name).open("x", newline="") as f:
            writer = csv.DictWriter(f, rows[0].keys(), delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        print(args.root / name, len(rows), "pairs")
