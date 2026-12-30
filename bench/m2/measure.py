"""Summarize a Qwen kernel run or compare two matched, paced Blood clients."""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "m1"))
from replay import SMOKE, manifest, reference
from report import MS, TAIL_MS, distribution, read, release_ms


def comparison(rows, index):
    before, after = ([TAIL_MS + release_ms(r[i]) for r in rows] for i in (0, 1))
    deltas = [b - a for a, b in zip(before, after, strict=True)]
    # A speaker can have multiple clips in the evaluation set.
    speakers = defaultdict(list)
    for (stock, _), change in zip(rows, deltas, strict=True):
        speakers[index[stock["id"]]["speaker"]].append(change)
    return {
        "trials": len(rows),
        "stock_ms": distribution(before),
        "native_ms": distribution(after),
        "paired_median_ms": round(median(deltas), 2) if rows else None,
        "native_faster": sum(d < 0 for d in deltas),
        "speakers": len(speakers),
        "native_faster_speakers": sum(median(s) < 0 for s in speakers.values()),
    }


def paired(stock, native, model):
    # read() verifies both the plan and all results against the same fixtures.
    groups = defaultdict(list)
    index = manifest()
    for a, b in zip(read(stock, model, "live"), read(native, model, "live"), strict=True):
        key = index[a["id"]]["group"], a["mode"]
        groups[key].append((a, b))
    result = {}
    for (group, mode), rows in sorted(groups.items()):
        summary = comparison(rows, index)
        # Compare the same utterances when both backends were interrupted.
        # A slow preview can itself change which releases qualify.
        if mode == "live":
            both = [pair for pair in rows if all(r["result"]["preview_in_flight"] for r in pair)]
            free = [pair for pair in rows if not any(r["result"]["preview_in_flight"] for r in pair)]
            summary["both_busy"] = comparison(both, index)
            summary["both_free"] = comparison(free, index)
            for i, name in enumerate(("stock", "native")):
                spans = [pair[i]["result"] for pair in both]
                summary[f"{name}_busy_queue_ms"] = distribution(
                    [(s["started_ns"] - s["queued_ns"]) / MS for s in spans]
                )
        result[f"{group}-{mode}"] = summary
    return result


def span(samples):
    return {kind: round(median(r[kind + "_ns"] for r in samples) / MS, 3) for kind in ("gpu", "wall")}


def kernels(path):
    data = list(map(json.loads, path.read_text().splitlines()))
    if len(data) != 13 * 4:
        raise ValueError("Expected 13 rounds of three prompts and one single-row product set")
    expected = reference("hk17")
    groups = defaultdict(list)
    singles = []
    for i in range(13):
        batch = data[4 * i : 4 * i + 4]
        if sorted(r["rows"] for r in batch[:3]) != [44, 70, 131]:
            raise ValueError(f"Unexpected prompt sizes in round {i}")
        for r in batch[:3]:
            if r["iteration"] != i or r["products"] != 197 or r["weight_bytes"] != 1_827_979_264:
                raise ValueError("Expected 28 Q8_0 decoder blocks and a tied vocabulary head")
            if r["text"] != expected[r["id"], "yue", 0]["text"] or len(r["steps"]) < 2:
                raise ValueError(f"Bad profile output in round {i} for {r['id']}")
            if i >= 3:
                groups[r["rows"]].append(r)
        if i >= 3:
            singles.append(batch[3])
    result = {1: {"products_ms": span(singles)}}
    for n, rows in sorted(groups.items()):
        result[n] = {
            "id": rows[0]["id"],
            "products_ms": span([r["matrices"] for r in rows]),
            "encoder_wall_ms": round(median(r["encoder_ns"] for r in rows) / MS, 3),
            "prefill_ms": span([r["steps"][0] for r in rows]),
            "step_ms": span([step for r in rows for step in r["steps"][1:]]),
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=SMOKE, default="hk17", help="checkpoint for paired replay")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--kernels", type=Path, help="JSONL from the native kernel benchmark")
    action.add_argument(
        "--live", nargs=2, type=Path, metavar=("STOCK", "NATIVE"), help="paired replay directories"
    )
    args = parser.parse_args()
    if args.kernels and args.model != "hk17":
        parser.error("kernel timings use Qwen HK 1.7B")
    print(json.dumps(kernels(args.kernels) if args.kernels else paired(*args.live, args.model), indent=2))
