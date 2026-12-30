"""Replay saved audio and Koelony transcripts through Munia's Mac dictation checks."""

import argparse
import io
import json
import shutil
import struct
import subprocess
import tarfile
import tempfile
from array import array
from collections import Counter, defaultdict
from pathlib import Path

from accuracy import corpus
from score import errors
from speech import cases, silero

REV = "ade0aa65f2169bed61937b80bd7fb7f58ed72a08"


def build(source, root):
    # Compile just the reference modules with their own model, versions and features.
    modules = ["hallucination.rs", "silence.rs", "mvad", "transcript.rs", "vocabulary.rs"]
    paths = ["Cargo.lock", "Cargo.toml", "assets/mvad", *("src/stt/" + m for m in modules)]
    data = subprocess.check_output(["git", "-C", source, "archive", f"{REV}:apps/desktop/src-tauri", *paths])
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(root, filter="data")
    manifest = root / "Cargo.toml"
    deps = manifest.read_text().split("[dependencies]\n", 1)[1].split("\n[", 1)[0]
    wanted = ("serde =", "serde_json =", "tracing =", "ort =")
    manifest.write_text(
        '[package]\nname="probe"\nversion="0.1.0"\nedition="2021"\n[dependencies]\n'
        + "\n".join(line for line in deps.splitlines() if line.startswith(wanted))
    )
    shutil.copyfile(Path(__file__).with_suffix(".rs"), root / "src/main.rs")
    subprocess.run(
        ["cargo", "build", "--quiet", "--release", "--target-dir", root / "target"], cwd=root, check=True
    )
    return root / "target/release/probe"


def recordings(directory, rows):
    report = directory / "summary.json"
    if report.exists():
        run = json.loads(report.read_text())
        if run["smoke"]:
            raise ValueError("Expected a full split")
        split = run["split"]
        labels, audio, _ = corpus(split)
        for key, (packet, _, _) in audio.items():
            yield key, split, packet[4:], labels[key], run["model"] == "hk17"
    else:
        for key, group, pcm, label in cases(any(k.endswith("-desk") for k in rows)):
            yield key, group, pcm.tobytes(), label, True


def tally(counts, group, row, decision):
    text = row["hyp_text"]
    audio = decision["energy"] and decision["mvad"]
    counts.update(clips=1, energy=decision["energy"], both=audio)
    checks = {"raw": True, "mvad": decision["mvad"], "munia": audio, "silero": decision["silero"]}
    if "accepted" in decision:
        checks["text_only"] = decision["accepted"]
        checks["munia"] = audio and decision["accepted"]
    # Score brief replies and mixed-language MCE with one unit per English word.
    # Other splits retain the original score, including AMI's empty-reference rule.
    score = errors(row["ref_text"], text) if group == "mce" or "units" not in row else row
    n = score["units"]
    counts["units"] += n
    for name, keep in checks.items():
        counts[name + "_rejected"] += int(not keep)
        counts[name + "_outputs"] += int(keep and bool(text))
        if n:
            # A rejected recording produces an empty answer. Count every deletion.
            counts[name + "_edits"] += score["edits"] if keep else n
            counts[name + "_lost_exact"] += int(not keep and score["edits"] == 0)


def compare(directory, proc, detector):
    rows = {}
    with (directory / "blood.jsonl").open() as f:
        for line in f:
            row = json.loads(line)
            if row["id"] in rows:
                raise ValueError(f"Duplicate {row['id']}")
            rows[row["id"]] = row
    counts = defaultdict(Counter)
    for key, group, pcm, label, check_text in recordings(directory, rows):
        row = rows.pop(key)
        if row["ref_text"] != label or row["samples"] * 4 != len(pcm):
            raise ValueError(f"Different recording {key}")
        text = row["hyp_text"].encode() if check_text else b""
        proc.stdin.write(struct.pack("<II", row["samples"], len(text)) + pcm + text)
        proc.stdin.flush()
        decision = json.loads(proc.stdout.readline())
        decision["silero"] = bool(detector.run(array("f", pcm)).segments)
        if "speech" in row and row["speech"] != decision["silero"]:
            raise ValueError(f"Silero decision changed on {key}")
        if not check_text:
            del decision["accepted"]
        # Keep empty normalized references out of the scored AMI denominator.
        bucket = group + "_unscored" if row.get("units") == 0 else group
        tally(counts[bucket], group, row, decision)
        print(json.dumps(dict(id=key, group=group, **decision)))
    if rows:
        raise ValueError("Unmatched transcripts")
    return counts


def main():
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Local clone of koelony/munia")
    parser.add_argument("results", nargs="+", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(args.source, Path(tmp))
        with (
            silero() as detector,
            subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc,
        ):
            for directory in args.results:
                print(directory, json.dumps(compare(directory, proc, detector)), file=sys.stderr)
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError("Munia reference check failed")


if __name__ == "__main__":
    main()
