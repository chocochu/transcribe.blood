"""Check the frozen correctness cases and report any divergence between runs."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from capture import inspect
from corpus import controls, manifest
from score import load_run


def rows(path):
    with path.open() as f:
        return list(map(json.loads, f))


def check_transcripts(trials):
    """Compare results, including language detection and negative controls, without timing noise."""
    with Path(__file__).with_name("reference.tsv").open() as f:
        frozen = list(csv.DictReader(f, delimiter="\t"))

    def index(records):
        return {(r["id"], r["language"]): (r["status"], r["detected"], r["text"]) for r in records}

    expected, actual = index(frozen), index(trials)
    if len(expected) != len(frozen) or len(actual) != len(trials):
        raise ValueError("Duplicate 1.7B reference cases")
    changed = sorted(k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k))
    if changed:
        raise ValueError(f"{len(changed)} stock 1.7B results changed, starting with {changed[:5]}")
    print(f"Matched {len(actual)} frozen 1.7B transcripts and language labels.")


def verify_trace(path):
    golden = rows(Path(__file__).with_name("golden.jsonl"))
    trace = rows(path / "trace/trace.jsonl")
    ids = rows(path / "normal-ids/trace.jsonl")
    if trace != golden:
        raise ValueError(
            "Trace changed from this Mac's frozen Q8_0 reference. Compare tensors before proceeding."
        )
    if ids != [{k: v for k, v in r.items() if k != "tensors"} for r in golden]:
        raise ValueError("Debug capture changed generated IDs or text")
    for row in golden:
        tensors = inspect(path / "trace" / row["id"], row["prompt"], row["generated"])
        if tensors != row["tensors"]:
            raise ValueError(f"Stored tensor mismatch for {row['id']}")
    print(f"Verified {len(golden)} sequences and {sum(len(r['tensors']) for r in golden)} tensors.")
    return {(r["id"], r["language"]): r for r in golden}


def verify(path):
    refs = manifest()
    golden = verify_trace(path)
    vad = rows(path / "vad.jsonl")
    expected = set(refs) | set(dict(controls()))
    if {r["id"] for r in vad} != expected or len(vad) != len(expected):
        raise ValueError("Unexpected VAD fixture set")
    print(
        "VAD speech drops",
        sum(not r["speech"] for r in vad if r["group"] != "control"),
        "background passes",
        sum(r["speech"] for r in vad if r["group"] == "control"),
    )
    files = [f"{m}-{s}" for m in ("hk17", "hk06", "unified") for s in ("live", "offline")]
    seen = defaultdict(set)
    controls_with_errors = Counter()
    for f in files + ["hk17-full", "hk17-profile", "hk17-long", "unified-metal"]:
        meta, _, trials = load_run(path / (f + ".jsonl"))
        suite, model = meta["suite"], meta["model"]
        if (
            f != f"{model}-{suite}"
            or meta["commit"] != "fcdf11c"
            or meta["version"] != "0.6.0"
            or not meta["backend"].startswith("MTL")
            or meta["repeats"] != (3 if suite == "offline" else 1)
        ):
            raise ValueError(f"Unexpected benchmark configuration in {f}")
        if f == "hk17-live":
            check_transcripts(trials)
        for r in trials:
            if r["status"] != "ok":
                if r["group"] != "control":
                    raise ValueError(f"Recognition failed on {f}/{r['id']}: {r['status']}")
                controls_with_errors[model, r["id"], r["status"]] += 1
            if suite == "full":
                continue  # intentionally different PCM
            if suite == "profile" and "profile" not in r:
                raise ValueError(f"Missing step profile for {r['id']}")
            key = r["id"], r["language"]
            if (
                model == "hk17"
                and key in golden
                and (r["raw"], r["text"]) != (golden[key]["raw"], golden[key]["text"])
            ):
                raise ValueError(f"Stock result disagrees with the trace for {key} in {f}")
            seen[model, *key, r["window"]].add((r["status"], r["raw"], r["text"], r["detected"]))
        print(f, len(trials), "trials")
    changed = [k for k, v in seen.items() if len(v) > 1]
    if changed:
        raise ValueError(f"Different outputs across comparable runs: {len(changed)}, including {changed[:5]}")
    for (model, clip, status), n in controls_with_errors.items():
        print(f"Negative control {model}/{clip} produced {status} in {n} trials.")
    print("All comparable recognition outputs matched.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    verify(parser.parse_args().path)
