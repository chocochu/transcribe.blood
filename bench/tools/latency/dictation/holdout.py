"""Compare short mixed-language speech outside the original Common Voice clips."""

import argparse
import csv
import json
import subprocess
import sys
import wave
from array import array
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE.parents[1] / "parity"),
    str(HERE.parents[2] / "tools/latency/replay"),
    str(HERE.parents[2] / "shared"),
]
from corpus import digest, pcm16
from paths import DATASETS, MODELS
from qwen.checkpoints import compare
from replay import write_wav
from report import distribution, preview_stats, release_ms, stock_api, verify_previews
from score import errors

DATA = DATASETS / "mce"
DATASET = "AlienKevin/mixed_cantonese_and_english_speech"
REV = "f2407dcb5dfab12fe0fc7275df8ac35affeddc93"
SERVER = "https://datasets-server.huggingface.co"


def get(url):
    return subprocess.check_output(
        ["curl", "-fsSL", "--retry", "6", "--max-filesize", "2097152", "--max-time", "40", url]
    )


def floats(raw):
    return array("f", (x / 32768 for x in array("h", raw)))


def sample(i, sha):
    text = DATA / f"mce-{i}.txt"
    wav = DATA / f"mce-{i}.wav"
    if not (text.exists() and wav.exists()):
        url = f"{SERVER}/rows?dataset={DATASET}&config=default&split=train&offset={i}&length=1"
        row = json.loads(get(url))["rows"][0]
        src = row["row"]["audio"][0]["src"]
        if row["row_idx"] != i or not src.startswith(f"{SERVER}/cached-assets/{DATASET}/--/{REV}/"):
            raise ValueError(f"Unexpected dataset revision at row {i}")
        label = row["row"]["sentence"].strip(' "')
        if not wav.exists():
            raw = pcm16(get(src))
            if digest(label.encode() + b"\0" + raw) != sha:
                raise ValueError(f"Changed transcript or PCM at row {i}")
            write_wav(wav, floats(raw))
        if not text.exists():
            with text.open("x") as f:
                f.write(label)
    label = text.read_text()
    with wave.open(str(wav), "rb") as f:
        data = f.readframes(f.getnframes())
        if f.getparams()[:3] != (1, 2, 16000) or digest(label.encode() + b"\0" + data) != sha:
            raise ValueError(f"Different cached sample at row {i}")
    return wav, label


def check_live(out, plan, samples):
    recordings = {}
    for wav, _ in samples:
        with wave.open(str(wav), "rb") as f:
            recordings[wav.stem] = floats(f.readframes(f.getnframes()))
    n = len(samples)
    for side in ("reference", "native"):
        path = out / f"mce-{side}.jsonl"
        data = [json.loads(line) for line in path.read_text().splitlines()]
        rows = []
        for job, offline, live in zip(plan[-n:], data[:n], data[-n:], strict=True):
            key = Path(job["path"]).stem
            a, b = offline["result"], live["result"]
            if a["samples"] != len(recordings[key]) or b["samples"] != a["samples"]:
                raise ValueError(f"Wrong recording length for {side} on {key}")
            if (a["text"], a["language"]) != (b["text"], b["language"]):
                raise ValueError(f"Live transcription changed the final result for {side} on {key}")
            rows.append(dict(live, id=key, language=job["language"]))
        # These untrimmed files have no annotated endpoints. Only report time
        # from the scheduled arrival of their last sample.
        print(side, "release_ms", distribution([release_ms(r) for r in rows]), preview_stats(rows))
        if side == "native":
            print("verified native previews", verify_previews(stock_api(), "hk17", rows, recordings))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path, nargs="?", help="omit to prepare recordings only")
    p.add_argument(
        "--live",
        action="store_true",
        help="also test live transcription at speaking speed with a Cantonese hint",
    )
    args = p.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    with (HERE / "mce.tsv").open() as f:
        rows = {int(r["row"]): r["sha256"] for r in csv.DictReader(f, delimiter="\t")}
    if len(rows) != 48:
        p.error("expected 48 distinct MCE rows")
    samples = [sample(i, sha) for i, sha in rows.items()]
    if args.out is None:
        return
    args.out.mkdir(parents=True)
    plan = []
    for language in ("yue", "auto"):
        for wav, _ in samples:
            plan.append(
                {
                    "path": str(wav),
                    "mode": "offline",
                    "language": language,
                    "paced": False,
                    "idle_ms": 0,
                    "wake": False,
                }
            )
    if args.live:
        plan += [dict(t, mode="live", paced=True) for t in plan[: len(samples)]]
    compare(args.out, "mce", MODELS / "hk17.gguf", plan)
    results = [
        json.loads(line)["result"] for line in (args.out / "mce-native.jsonl").read_text().splitlines()
    ]
    for i in range(0, len(plan), len(samples)):
        total = Counter()
        for (_, label), actual in zip(samples, results[i : i + len(samples)], strict=True):
            total.update(errors(label, actual["text"]))
        print(plan[i]["language"], plan[i]["mode"], dict(total))
    if args.live:
        check_live(args.out, plan, samples)


if __name__ == "__main__":
    main()
