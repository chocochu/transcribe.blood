"""Drive the Blood client with frozen audio. One model, one decoder, no microphone."""

import argparse
import csv
import hashlib
import json
import os
import random
import struct
import subprocess
import sys
import tempfile
import wave
from array import array
from io import BytesIO
from itertools import permutations
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "phase0"))
from corpus import ROOT, WORK, controls, manifest, samples

BIN = ROOT / ".m1/bin"
NATIVE = ROOT / ".native/bin"
DEFAULT_SUITES = ("smoke", "check", "idle", "live", "metal")
SUITES = (*DEFAULT_SUITES, "pause")
SMOKE = {"hk17": "cv_08946", "unified": "8455-210777-0063"}


def reference(model):
    path = HERE / "unified.tsv" if model == "unified" else HERE.parent / "phase0/reference.tsv"
    with path.open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    table = {(r["id"], r["language"], int(r.get("window", 0))): r for r in rows}
    if len(rows) != len(table) or len(rows) != (104 if model == "unified" else 302):
        raise ValueError(f"Incomplete or duplicate reference in {path}")
    return table


def write_wav(path, pcm):
    # All corpus samples are exact multiples of 1/32768. Seeded noise needs float.
    if path.stem.startswith("noise-"):
        n = len(pcm) * 4
        header = struct.pack(
            "<4sI8sIHHIIHH4sI", b"RIFF", 36 + n, b"WAVEfmt ", 16, 3, 1, 16000, 64000, 4, 32, b"data", n
        )
        data = header + pcm.tobytes()
    else:
        buf = BytesIO()
        with wave.open(buf, "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            f.writeframes(array("h", (int(x * 32768) for x in pcm)))
        data = buf.getvalue()
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Different audio already exists at {path}")
    else:
        with path.open("xb") as f:
            f.write(data)


def jobs(model, suite):
    """The client returns one measurement per row, except lifecycle exercises."""
    rows = manifest()
    unified = model == "unified"
    rng = random.Random(1441)
    modes = ["offline", "live"] + (["flush"] if unified else [])
    group = "en" if unified else "mix"
    ids = sorted(
        (k for k, r in rows.items() if r["group"] == group and r["split"] == "eval"),
        key=lambda k: int(rows[k]["end_ms"]),
    )

    def case(k, mode="offline", paced=False, condition="trial", language=None):
        hint = "en" if unified or rows.get(k, {}).get("group") == "en" else "yue"
        return {
            "id": k,
            "mode": mode,
            "language": language or hint,
            "paced": paced,
            "condition": condition,
            "idle_ms": 10000 if condition in ("idle", "wake") else 0,
            "wake": condition == "wake",
        }

    if suite == "smoke":
        k = SMOKE[model]
        return [case(k, "exercise")] + [case(k, mode, True) for mode in modes]
    result = [case(ids[i], condition="prime") for i in (0, -1, len(ids) // 2)]
    if suite == "check":
        tests = []
        for k, lang, window in reference(model):
            for mode in ["flush"] if window else ["offline", "live"]:
                tests.append(case(k, mode, language=lang))
        rng.shuffle(tests)
        return result + tests
    if suite == "idle":
        # Balance clip duration across conditions. Prime the device immediately
        # before each hot or paced control so those gaps are well defined.
        for i in range(12):
            k = ids[i * len(ids) // 12]
            conditions = ["hot", "paced", "idle", "wake"]
            rng.shuffle(conditions)
            for condition in conditions:
                if condition in ("hot", "paced"):
                    result.append(case(k, condition="prime"))
                result.append(case(k, paced=condition != "hot", condition=condition))
        return result
    if not unified:
        ids += [k for k, r in rows.items() if r["group"] == "yue" and r["split"] == "eval"]
    rng.shuffle(ids)
    if suite == "pause":
        orders = list(permutations(("paced", "idle", "wake")))
        for i, k in enumerate(k for k in ids if rows[k]["group"] == group):
            result.extend(case(k, "live", True, cond) for cond in orders[i % len(orders)])
        return result
    for k in ids:
        rng.shuffle(modes)
        result.extend(case(k, mode, True) for mode in modes)
    if suite == "metal":
        result.extend(case(k, condition="wake_cost") | {"wake": True} for k in ids[:3])
    return result


def verify(job, record, n, expected):
    key = (job["id"], job["language"], 320 if job["mode"] == "flush" else 0)
    ref = expected[key]
    if "status" in record:
        raise ValueError(f"{key} {job['mode']} returned {record['status']}, expected {ref['status']}")
    result = record["result"]
    if (result["text"], result["language"], "ok") != (ref["text"], ref["detected"], ref["status"]):
        raise ValueError(f"{key} {job['mode']} differs from Phase 0: {result} vs {ref}")
    previews = record["previews"]
    if job["mode"] == "offline" and previews:
        raise ValueError(f"Unexpected previews for {key}")
    revision = count = 0
    observed = record["start_ns"]
    for entry in previews + [{"snapshot": result, "observed_ns": record["end_ns"]}]:
        s = entry["snapshot"]
        final = s is result
        if not (
            s["is_final"] == final
            and s["utterance"] == result["utterance"]
            and revision < s["revision"]
            and 0 < s["samples"] <= n
            and count <= s["samples"]
            and observed <= entry["observed_ns"]
            and record["start_ns"]
            <= s["queued_ns"]
            <= s["started_ns"]
            <= s["ready_ns"]
            <= entry["observed_ns"]
            <= (record["end_ns"] if final else result["queued_ns"])
        ):
            raise ValueError(f"Invalid snapshot for {key}: {s}")
        if job["paced"] and s["started_ns"] < record["start_ns"] + s["samples"] * 62500:
            raise ValueError(f"Inference before audio arrived for {key}")
        revision, count, observed = s["revision"], s["samples"], entry["observed_ns"]
    if count != n or (job["paced"] and result["queued_ns"] < record["start_ns"] + n * 62500):
        raise ValueError(f"Missing input or early release for {key}")


def cli_smoke(model, path, expected, lang, binaries):
    for flag in ([], ["--live"]):
        cmd = [binaries / "transcribe", "-m", model, "--language", lang, *flag, path]
        p = subprocess.run(cmd, capture_output=True, text=True, check=True)
        if p.stdout != expected + "\n" or bool(p.stderr) != bool(flag):
            raise ValueError(f"Unexpected CLI output: {p}")


def run(out, suite, model, weights, native=False, *, vad=False):
    binaries = NATIVE if native else BIN
    tag = f"{model}-{suite}"
    cases = jobs(model, suite)
    refs = reference(model)
    rows, negative = manifest(), dict(controls())
    sizes = {}
    inputs = out / "audio"
    inputs.mkdir(exist_ok=True)
    plan = []
    for job in cases:
        k = job["id"]
        path = inputs / f"{k}.wav"
        if k not in sizes:
            pcm = samples(rows[k]) if k in rows else negative[k]
            sizes[k] = len(pcm)
            write_wav(path, pcm)
        plan.append(dict(path=str(path), **{a: b for a, b in job.items() if a not in ("id", "condition")}))
    if suite == "smoke":
        k, lang = SMOKE[model], cases[0]["language"]
        cli_smoke(weights, inputs / f"{k}.wav", refs[k, lang, 0]["text"], lang, binaries)
    plan_path = out / f"{tag}.json"
    with plan_path.open("x") as file:
        json.dump(plan, file)
    env = os.environ.copy()
    if native and suite == "metal":
        env.update(TRANSCRIBE_BLOOD_GPU_TIMES="1")
    elif suite == "metal":
        env.update(PHASE0_METAL="1", DYLD_LIBRARY_PATH=str(WORK / "probe/src"))
    timed = [j for j in cases if j["mode"] != "exercise"]
    command = [binaries / "replay", weights, plan_path]
    if vad:
        command.append(WORK / "models/vad.gguf")
    print(f"{tag} · {len(timed)} recordings", flush=True)
    with (
        (out / f"{tag}.jsonl").open("x") as log,
        (out / f"{tag}.log").open("x") as err,
        subprocess.Popen(
            command, env=env, stdout=subprocess.PIPE, stderr=err, text=True
        ) as proc,
    ):
        seen = set()
        for i, line in enumerate(proc.stdout):
            if i >= len(timed):
                raise ValueError(f"Extra result for {tag}")
            job = timed[i]
            record = json.loads(line)
            if vad and job["mode"] == "live":
                record["vad"] = "silero-v6.2"
            print(json.dumps({**job, **record}, ensure_ascii=False), file=log, flush=True)
            verify(job, record, sizes[job["id"]], refs)
            uid = record["result"]["utterance"]
            if uid in seen:
                raise ValueError(f"Reused utterance {uid}")
            seen.add(uid)
        if proc.wait() or len(seen) != len(timed):
            raise RuntimeError(f"{tag} returned {len(seen)}/{len(timed)} results. Inspect {err.name}")
    print(f"{tag} · {len(seen)} verified", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("suites", nargs="*")
    p.add_argument("--out", type=Path)
    p.add_argument("--model", choices=SMOKE)
    p.add_argument("--native", action="store_true", help="Use the independent Blood/Metal binaries")
    p.add_argument("--vad", action="store_true", help="Enable Silero for native live dictation trials")
    a = p.parse_args()
    a.suites = a.suites or (["live"] if a.vad else list(DEFAULT_SUITES))
    if a.vad and (not a.native or not set(a.suites) <= {"live", "metal", "pause"}):
        p.error("--vad requires --native and a dictation suite (live, metal or pause)")
    if not set(a.suites) <= set(SUITES) or len(set(a.suites)) != len(a.suites):
        p.error("choose each suite at most once from " + ", ".join(SUITES))
    if any(k.startswith(("TRANSCRIBE_", "GGML_", "PHASE0_METAL", "DYLD_")) for k in os.environ):
        p.error("unset backend, probe and dynamic loader overrides first")
    out = a.out or Path(tempfile.mkdtemp(prefix="run-", dir=(NATIVE if a.native else BIN).parent))
    out.mkdir(parents=True, exist_ok=True)
    print(out.resolve(), flush=True)
    sources = {
        name: sha
        for sha, name, _ in (
            line.split() for line in (HERE.parent / "phase0/sources.txt").read_text().splitlines()
        )
    }
    models = [a.model] if a.model else list(SMOKE)
    for model in models + (["vad"] if a.vad else []):
        name = f"models/{model}.gguf"
        with (WORK / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != sources[name]:
                raise ValueError(f"Unexpected model {name}")
    for suite in a.suites:
        for model in models:
            run(out, suite, model, WORK / f"models/{model}.gguf", a.native, vad=a.vad)


if __name__ == "__main__":
    main()
