"""Compare the Blood engine's generated IDs and optional first-window tensors."""

import argparse
import ctypes
import hashlib
import json
import math
import subprocess
import sys
from array import array
from pathlib import Path

from fixtures import CASES, MODEL, add_cases, pcm, verify
from run import METAL_GOLDEN, accepted, differences, read_rows

# The native decoder exports raw logits before masking and normalization.
BOUNDARIES = [
    "enc.mel.in",
    "enc.conv1.out",
    "enc.conv2.out",
    "enc.pos_emb",
    "enc.embed.out",
    *(f"enc.block.{i}.out" for i in range(6)),
    "enc.final",
    "dec.token_emb",
    "dec.pos_emb",
    "dec.embed_sum",
    *(f"dec.block.{i}.out" for i in range(6)),
    "dec.out_before_head",
    "dec.logits_raw",
]


def tensor_error(reference, native, name):
    info = json.loads((reference / (name + ".json")).read_text())
    a = array("f", (reference / (name + ".f32")).read_bytes())
    b = array("f", (native / (name + ".f32")).read_bytes())
    if (
        info["name"] != name
        or info["dtype"] != "f32"
        or info["layout"] != "row-major"
        or not a
        or len(a) != len(b)
        or len(a) != math.prod(info["shape"])
    ):
        raise ValueError(f"Wrong tensor shape for {name}")
    peak = total = energy = error = 0.0
    for x, y in zip(a, b):
        d = abs(x - y)
        peak = max(peak, d)
        total += d
        energy += x * x
        error += d * d
    if not math.isfinite(error):
        raise ValueError(f"Nonfinite tensor {name}")
    result = {
        "shape": info["shape"],
        "max_abs": peak,
        "mean_abs": total / len(a),
        "relative_l2": math.sqrt(error / energy) if energy else None,
    }
    if name.startswith("dec.logits_raw"):
        for key, tensor in (("stock", a), ("native", b)):
            row = tensor[-info["shape"][-1] :]
            result[key + "_argmax"] = row.index(max(row))
    return result


def compare_tensors(reference, native):
    names = BOUNDARIES + [
        name
        for name in ("dec.logits_raw.gen1", "dec.logits_raw.gen20")
        if (reference / (name + ".json")).exists()
    ]
    report = {}
    for name in names:
        r = report[name] = tensor_error(reference, native, name)
        print(
            name,
            "max abs {:.6g} mean abs {:.6g}".format(r["max_abs"], r["mean_abs"]),
            "relative L2",
            r["relative_l2"],
            flush=True,
        )
    return report


def projection(row):
    return {
        "id": row["id"],
        "text": row["text"],
        "raw": row["raw"],
        "language": row["language"],
        "generated": accepted(row),
        "chunks": row["chunks"],
        "segments": [{k: seg[k] for k in ("text", "t0_ms", "t1_ms")} for seg in row["segments"]],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path, help="whisperbench executable")
    p.add_argument("output", type=Path, help="New diagnostic directory")
    p.add_argument("--reference", type=Path, default=METAL_GOLDEN, help="Override frozen Metal probe IDs")
    add_cases(p)
    p.add_argument("--tensors", type=Path, help="Compare a single case with a run.py --dump directory")
    args = p.parse_args()
    verify()
    ref = read_rows(args.reference)
    cases = (
        [c for c in CASES if c.id in args.case]
        if args.case
        else [c for c in CASES if c.id in ref and not ref[c.id]["status"]]
    )
    if not cases or any("ids" not in ref.get(c.id, {}) for c in cases):
        p.error("Selected cases need a successful probe reference with IDs")
    if args.tensors:
        info = json.loads((args.tensors / "result.json").read_text())
        if (
            len(cases) != 1
            or info["id"] != cases[0].id
            or info["input_sha256"] != ref[info["id"]]["input_sha256"]
        ):
            p.error("Select the single --case used for this stock tensor dump")
    args.output.mkdir(parents=True)
    plan = []
    for c in cases:
        dest = args.output / c.id
        dest.mkdir()
        data = pcm(c.audio)
        if (hashlib.sha256(data).hexdigest(), c.request()) != (
            ref[c.id]["input_sha256"],
            ref[c.id]["request"],
        ):
            raise ValueError(f"Changed input or options for {c.id}")
        (dest / "input.f32").write_bytes(data.tobytes())
        timestamps = c.timestamps == "segment" or (c.timestamps == "auto" and not c.prefix)
        plan.append({**c.request(), "id": c.id, "timestamps": timestamps, "dump": bool(args.tensors)})
    (args.output / "plan.json").write_text(json.dumps(plan))
    result = args.output / "native.jsonl"
    with result.open("x") as f:
        subprocess.run([args.binary.resolve(), MODEL, args.output], stdout=f, check=True)
    observed = read_rows(result)
    if set(observed) != {c.id for c in cases}:
        raise ValueError("Unexpected native case set")
    drift, changed = {}, {}
    for case in cases:
        row = observed[case.id]
        # Restore f32 precision from Blood's shortest decimal serialization.
        for chunk in row["chunks"]:
            for k in ("compression_ratio", "temperature_used", "avg_logprob", "no_speech_prob"):
                chunk[k] = ctypes.c_float(chunk[k]).value
        expected = projection(ref[case.id])
        diff = differences(expected, row, drift, strict=False)
        if diff:
            changed[case.id] = diff
        print(
            case.id,
            len(row["generated"]),
            "accepted IDs",
            "different " + ", ".join(diff) if diff else "match",
        )
    print(f"{len(cases) - len(changed)}/{len(cases)} match", "max absolute drift", drift)
    if args.tensors:
        report = compare_tensors(args.tensors, args.output / cases[0].id)
        (args.output / "errors.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return int(bool(changed))


if __name__ == "__main__":
    sys.exit(main())
