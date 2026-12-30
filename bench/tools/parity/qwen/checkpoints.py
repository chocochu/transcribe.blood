"""Compare two more checkpoints with their own stock runs, plus edge cases on HK 1.7B."""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "tools/latency/replay"))
from replay import BIN, controls, jobs, manifest, samples, write_wav
from paths import MODELS, NATIVE
from report import stock_api

BASE_SHA = "9a0d81792dfea2d5f278b8a63deb3ea6e02139ce42c2301f32ea19c4f77526b7"


def prepare(directory):
    audio = directory / "audio"
    audio.mkdir(parents=True)
    for k, row in manifest().items():
        write_wav(audio / f"{k}.wav", samples(row))
    for k, pcm in controls():
        write_wav(audio / f"{k}.wav", pcm)
    tasks = [j for j in jobs("hk17", "check") if j["mode"] == "offline" and j["condition"] == "trial"]
    plan = [
        {
            "path": str(audio / (t["id"] + ".wav")),
            "mode": "offline",
            "language": t["language"],
            "paced": False,
            "idle_ms": 0,
            "wake": False,
        }
        for t in tasks
    ]
    edge = []
    pcm = samples(manifest()["cv_08946"])
    # The smallest valid centered frame, mel and chunk boundaries, a final
    # partial frame, then longer pairs from the same speaker.
    for n in (201, 319, 320, 321, 15999, 16000, 16001, 16159, 16160, 16161, len(pcm) - 1):
        path = audio / f"tail-{n}.wav"
        write_wav(path, pcm[:n])
        edge.append(dict(plan[0], path=str(path), language="yue"))
    for key, row in manifest("long").items():
        path = audio / f"{key}.wav"
        write_wav(path, samples(row))
        edge.append(dict(plan[0], path=str(path), language="yue"))
    # Exercise the checkpoint's entire hint vocabulary on one recording.
    # This checks prompt construction, not accuracy in those languages.
    with stock_api().Model(MODELS / "hk17.gguf", backend="metal") as weights:
        for code in weights.capabilities.languages:
            edge.append(dict(plan[0], path=str(audio / "cv_08946.wav"), language=code))
    return plan, edge


def outcome(r):
    if "status" in r:
        return (r["status"],)
    return "ok", r["result"]["text"], r["result"]["language"]


def compare(directory, label, model, plan):
    path = directory / f"{label}.json"
    path.write_text(json.dumps(plan))
    results = []
    for name, binaries in [("reference", BIN), ("native", NATIVE)]:
        output = directory / f"{label}-{name}.jsonl"
        with output.open("x") as f:
            subprocess.run([binaries / "replay", model, path], stdout=f, check=True)
        results.append([outcome(json.loads(r)) for r in output.read_text().splitlines()])
    counts = Counter()
    changed = []
    for item, ref, native in zip(plan, *results, strict=True):
        counts[ref[0]] += 1
        if ref != native:
            changed.append((Path(item["path"]).stem, item["mode"], item["language"], ref, native))
    print(label, len(plan), dict(counts), flush=True)
    if changed:
        raise ValueError(f"{len(changed)} differences, starting with {changed[:5]}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--base", type=Path, default=MODELS / "base17.gguf")
    a = p.parse_args()
    with a.base.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != BASE_SHA:
            p.error(f"unexpected base model {a.base}")
    plan, edge = prepare(a.out)
    compare(a.out, "boundaries", MODELS / "hk17.gguf", edge)
    compare(a.out, "base17", a.base, plan)
    compare(a.out, "hk06", MODELS / "hk06.gguf", plan)


if __name__ == "__main__":
    main()
