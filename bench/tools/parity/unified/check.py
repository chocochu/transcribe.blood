"""Check native Parakeet Unified at the saved encoder, PCM and buffered boundaries."""

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE.parent),
    str(HERE.parents[2] / "tools/latency/replay"),
    str(HERE.parents[2] / "shared"),
]
from corpus import digest, manifest, samples
from paths import MODELS, NATIVE
from qwen.verify import metrics
from unified import CASES, ENCODER, tensor
from unified import verify as verify_capture

OFFLINE = ("decoder", "offline")
STREAM = ("stream", "joined")
BLOCKS = (
    "enc.block.0.ff1",
    "enc.block.0.attn",
    "enc.block.0.conv",
    "enc.block.0.ff2",
    "enc.block.12.out",
    "enc.block.23.out",
)


def names(row, mode):
    """Only the last call in each joined replay is observed, with tracing off."""
    if mode in OFFLINE:
        yield from (n for n in row["tensors"] if n.startswith("dec."))
        if mode == "offline":
            yield from (*ENCODER, *BLOCKS, "enc.pos_emb")
    if mode == "stream":
        for i in range(len(row["boundaries"])):
            for key in (
                "audio_in",
                *ENCODER,
                *BLOCKS,
                "enc.conv.pad_mask",
                "enc_out",
                "state.in",
                "state.out",
            ):
                yield f"stream.chunk.{i}.{key}"


def expected(row, mode):
    boundaries = []
    if mode == "stream":
        for b in row["boundaries"]:
            boundaries.append(
                {k: b[k] for k in ("samples", "offset", "frames", "last_token", "emitted", "text")}
            )
    return dict(
        id=row["id"], mode=mode, boundaries=boundaries, **row["offline" if mode in OFFLINE else "stream"]
    )


def prepare(out, rows):
    index = manifest()
    for (key, limit), row in zip(CASES, rows, strict=True):
        data = samples(index[key])[:limit].tobytes()
        if digest(data) != row["input_sha256"]:
            raise ValueError(f"Input PCM changed for {key}")
        folder = out / row["id"]
        folder.mkdir(parents=True)
        (folder / "input.f32").write_bytes(data)
    (out / "plan.json").write_text(json.dumps([row["id"] for row in rows]))


def run(out, rows, stock, mode):
    for row in rows:
        (out / row["id"] / mode).mkdir()
    with (out / f"{mode}.jsonl").open("x") as log:
        subprocess.run(
            [NATIVE / "unified", MODELS / "unified.gguf", stock, out, mode],
            stdout=log,
            check=True,
        )


def check(out, rows, stock, mode):
    records = list(map(json.loads, (out / f"{mode}.jsonl").read_text().splitlines()))
    failures, deltas = [], defaultdict(list)
    n = floats = bad = 0
    for row, actual in zip(rows, records, strict=True):
        key = row["id"]
        want = expected(row, mode)
        if actual != want:
            for field in want:
                if actual.get(field) != want[field]:
                    failures.append(f"{key}/{field} (got {str(actual.get(field))[:160]})")
            if set(actual) != set(want):
                failures.append(f"{key}/fields")
        if digest((out / key / "input.f32").read_bytes()) != row["input_sha256"]:
            raise ValueError(f"Different input for {key}")
        folder = out / key / mode
        required = set(names(row, mode))
        present = {file.stem for file in folder.glob("*.f32")}
        if required != present:
            raise ValueError(f"Unexpected tensor set for {key}/{mode}: {sorted(required ^ present)[:10]}")
        for name in sorted(required):
            ref = (stock / key / f"{name}.f32").read_bytes()
            # M1 freezes a subset of internal values. Check shape and finiteness
            # for the additional intermediate arrays against the same capture.
            if name not in row["tensors"]:
                tensor(stock / key, name)
            got = (folder / f"{name}.f32").read_bytes()
            n += 1
            floats += len(got) // 4
            if ref != got:
                bad += 1
                label = name.split(".", 3)[-1] if name.startswith("stream.chunk.") else name
                deltas[label].append(metrics(ref, got))
                failures.append(f"{key}/{name}")
    if n:
        print(f"{mode}: {n - bad}/{n} byte-identical tensors ({floats:,} floats)")
    for label in sorted(deltas):
        peak, rel = map(max, zip(*deltas[label], strict=True))
        print(f"  {label:24} max absolute {peak:.6g}, relative L2 {rel:.6g}")
    if failures:
        raise ValueError(f"{len(failures)} mismatches for {mode}, starting with {failures[:5]}")
    ids = sum(len(r["ids"]) for r in records)
    steps = sum(len(r["boundaries"]) for r in records)
    print(
        f"{mode}: {len(records)} transcripts and raw outputs, {ids} token IDs, {steps} chunk updates verified"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--stock", required=True, type=Path, help="M1 unified.py capture")
    p.add_argument("--only", choices=("offline", "stream"))
    p.add_argument("--verify-only", action="store_true", help="Check existing outputs without using the GPU")
    args = p.parse_args()
    verify_capture(args.stock)
    rows = list(
        map(json.loads, (HERE.parents[2] / "tools/latency/replay/unified.jsonl").read_text().splitlines())
    )
    modes = {"offline": OFFLINE, "stream": STREAM, None: OFFLINE + STREAM}[args.only]
    if not args.verify_only:
        prepare(args.out, rows)
    for mode in modes:
        if not args.verify_only:
            run(args.out, rows, args.stock, mode)
        check(args.out, rows, args.stock, mode)


if __name__ == "__main__":
    main()
