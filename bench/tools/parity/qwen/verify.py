"""Check native Qwen outputs at the projection, frozen-feature and raw-PCM boundaries."""

import argparse
import json
import math
import subprocess
import sys
from array import array
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2] / "tools/latency/replay"), str(HERE.parents[2] / "shared")]
from capture import inspect
from corpus import digest
from paths import MODELS, NATIVE, REFERENCES
from replay import controls, manifest, reference, samples

DECODER_MODES = ("features", "verified", "stale")

# Max absolute delta and normalized L2 ceilings. Rounded up from the worst
# CPU-vs-Metal differences on the independent 0.6.0 reference, before tuning.
LIMITS = {
    "enc.mel.in": (0, 0),
    "enc.subsample.out": (0.020, 0.004),
    "enc.pos_add.out": (0.020, 0.004),
    "enc.block.0.out": (0.045, 0.006),
    "enc.block.23.out": (1.25, 0.020),
    "enc.ln_post.out": (0.100, 0.032),
    "enc.proj.out": (0.005, 0.026),
    "dec.token_emb": (0, 0),
    "dec.audio_injected": (0.005, 0.020),
    "dec.block.0.out": (0.50, 0.027),
    "dec.block.27.out": (92, 0.087),
    "dec.out_before_head": (16, 0.085),
    "dec.logits_raw": (1.8, 0.066),
    "dec.step": (1.5, 0.095),
}


def metrics(ref, got):
    if len(got) != len(ref) or not got or len(got) % 4:
        raise ValueError(f"Wrong F32 size {len(got)}, expected {len(ref)}")
    if ref == got:
        return 0.0, 0.0
    peak = norm = mse = 0.0
    for a, b in zip(array("f", ref), array("f", got), strict=True):
        d = abs(a - b)
        peak = max(peak, d)
        mse += d * d
        norm += a * a
    if not math.isfinite(mse + norm):
        raise ValueError("Non-finite value")
    return peak, math.sqrt(mse / max(norm, 1e-30))


def prepare(out, rows, stock):
    clips, negative, cases = manifest(), dict(controls()), []
    for r in rows:
        k = r["id"]
        pcm = (samples(clips[k]) if k in clips else negative[k]).tobytes()
        if digest(pcm) != r["input_sha256"]:
            raise ValueError(f"PCM changed for {k}")
        if inspect(stock / k, r["prompt"], r["generated"]) != r["tensors"]:
            raise ValueError(f"Stock trace changed for {k}")
        for mode in ("pcm", *DECODER_MODES):
            (out / k / mode).mkdir(parents=True)
        (out / k / "input.f32").write_bytes(pcm)
        cases.append({"id": k, "language": "" if r["language"] == "auto" else r["language"]})
    (out / "plan.json").write_text(json.dumps(cases))
    with (out / "result.jsonl").open("x") as file:
        subprocess.run([NATIVE / "trace", MODELS / "hk17.gguf", stock, out], stdout=file, check=True)


def verify(out, rows, stock, cpu=None, exact=False):
    table = reference("hk17")
    stats = defaultdict(list)
    failures = []
    matches = Counter()
    lines = (out / "result.jsonl").read_text().splitlines()
    it = iter(map(json.loads, lines))
    for r in rows:
        k, ids = r["id"], r["generated"]
        outputs = {key: r[key] for key in ("id", "prompt", "generated", "text", "raw")}
        outputs["language"] = table[k, r["language"], 0]["detected"]
        for mode in (*DECODER_MODES, "pcm", "normal"):
            record = next(it, None)
            if record != dict(mode=mode, **outputs):
                raise ValueError(f"Token, text or language mismatch at {k}/{mode}: {record}")
        names = list(r["tensors"]) + [f"dec.step.{i}" for i in range(1, len(ids))]
        for name in names:
            path = k + "/" + name + ".f32"
            ref = (stock / path).read_bytes()
            step = name.startswith("dec.step.")
            label = "dec.step" if step else name
            if step:
                scores = array("f", ref)
                if (
                    len(scores) != 151936
                    or not all(map(math.isfinite, scores))
                    or scores.index(max(scores)) != ids[int(name.split(".")[-1])]
                ):
                    raise ValueError(f"Invalid step reference {path}")
            elif digest(ref) != r["tensors"][name]["sha256"]:
                raise ValueError(f"Changed reference {path}")
            if name == "dec.logits_raw" and (out / k / "head.f32").read_bytes() != ref:
                raise ValueError(f"Tied projection mismatch for {k}")
            candidates = {"pcm": out / k / "pcm" / (name + ".f32")}
            if label.startswith("dec."):
                for mode in DECODER_MODES:
                    candidates[mode] = out / k / mode / (name + ".f32")
            if cpu:
                candidates["cpu"] = cpu / path
            for mode, file in candidates.items():
                got = file.read_bytes()
                delta = metrics(ref, got)
                stats[mode, label].append(delta)
                matches[mode] += got == ref
                if (exact and mode != "cpu" and got != ref) or any(
                    d > limit for d, limit in zip(delta, LIMITS[label], strict=True)
                ):
                    failures.append(f"{mode} {path} {delta}")
    if next(it, None) is not None:
        raise ValueError("Extra output row")
    for mode in (*DECODER_MODES, "pcm", "cpu"):
        group = {label: v for (m, label), v in stats.items() if mode == m}
        if not group:
            continue
        print(f"{mode}: {matches[mode]}/{sum(map(len, group.values()))} tensors byte-exact")
        for label, values in group.items():
            peak, rel = map(max, zip(*values))
            if peak:
                print(f"  {label:22s} max absolute {peak:.6g}, relative L2 {rel:.6g}")
    if failures:
        raise ValueError(f"{len(failures)} tensor mismatches, starting with {failures[:4]}")
    print(
        f"{len(rows)} projections, {sum(len(r['generated']) for r in rows)} greedy IDs through EOS, "
        f"all {len(lines)} outputs verified"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--stock", type=Path, default=REFERENCES / "qwen/metal/trace")
    p.add_argument("--cpu", type=Path, help="Also check the same C++ probe using the CPU backend")
    p.add_argument("--exact", action="store_true", help="Require every native float to match stock Metal")
    p.add_argument("--verify-only", action="store_true")
    a = p.parse_args()
    rows = list(map(json.loads, (HERE.parents[2] / "shared/golden.jsonl").read_text().splitlines()))
    if not a.verify_only:
        prepare(a.out, rows, a.stock)
    verify(a.out, rows, a.stock, a.cpu, a.exact)


if __name__ == "__main__":
    main()
