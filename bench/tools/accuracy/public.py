# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "whisper-normalizer==0.1.12", "opencc-python-reimplemented==0.1.7",
#   "pyarrow==27.0.0", "cn2an==0.5.24",
# ]
# ///
"""Compare Q8_0 offline recognition against human labels on original-length recordings."""

import argparse
import csv
import io
import json
import random
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import wave
import zipfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path[:0] = [str(TOOLS / "throughput"), str(TOOLS / "compatibility/swap")]
from check import check_library, check_source, model_hash, sha
from files import build_client, resident
from score import align, errors, rtfx, units
from paths import DATASETS, MODELS, STOCK

from bench.shared.corpus import CV_URL, cv_labels, decode_audio, digest

FLEURS = "https://huggingface.co/datasets/google/fleurs/resolve/70bb2e84b976b7e960aa89f1c648e09c59f894dd/data/yue_hant_hk"
WSYUE = (
    "https://huggingface.co/datasets/ASLP-lab/WSYue-ASR-eval/resolve/0f0596eef6b373b0e265dd9ad8b97743d7fffd1c"
)
# Recordings, model hint (unless auto) and primary scoring units.
SPLITS = {
    "cv-yue": (17400, "yue", "cer"),
    "fleurs-yue": (819, "yue", "cer"),
    "wsyue-short": (7060, "yue", "mixed"),
    "wsyue-long": (370, "yue", "mixed"),
    "test-clean": (2620, "en", "wer"),
    "test-other": (2939, "en", "wer"),
    "mce": (256, "yue", "cer"),
    "voxpopuli": (1842, "en", "wer"),
    "ami": (12643, "en", "wer"),
    "earnings22": (2741, "en", "wer"),
}
LEADERBOARD = "https://huggingface.co/datasets/hf-audio/open-asr-leaderboard/resolve/de79e57adf9983993bcc72586d7313460825f5eb"
SHARDS = {
    path: checksum
    for checksum, path in map(str.split, (HERE / "leaderboard.sha256").read_text().splitlines())
}
EXTRA = {
    "commonvoice-16.1-yue.zip": (
        "1d189f496ae1e86e1d2fe17a32ffbe7884d617f7abebe46b3b1c028112ace2c1",
        CV_URL,
    ),
    **{name: (value, f"{LEADERBOARD}/{name}") for name, value in SHARDS.items()},
    "wsyue/Short/content.txt": (
        "a82d5b411345924d57aadf137abc07ec8d4117a60af1b8de9fa469de12a98819",
        WSYUE + "/Short/content.txt",
    ),
    "wsyue/Short/wav.tar.gz": (
        "7c47ea39dbcc268aff795f35b1c7da0a3b913739d174604158822550665ce028",
        WSYUE + "/Short/wav.tar.gz",
    ),
    "wsyue/Long/TextGrid.tar.gz": (
        "429a5d05ecc531b8a1ace60f1afe34ae666cb42db6acaa8e8ccbb780443222a1",
        WSYUE + "/Long/TextGrid.tar.gz",
    ),
    "wsyue/Long/wav.tar.gz": (
        "32c8cbc247bae07302b468cfd99519c16102f9ca02fad0812e54bd183d910465",
        WSYUE + "/Long/wav.tar.gz",
    ),
    "test-other.tar.gz": (
        "d09c181bba5cf717b3dee7d4d592af11a3ee3a09e08ae025c5506f6ebe961c29",
        "https://www.openslr.org/resources/12/test-other.tar.gz",
    ),
    "yue-test.tsv": (
        "09fc75866119abbdd233fe83dcf9d4499bf55b6333dc0106e83639e112dc621c",
        FLEURS + "/test.tsv",
    ),
    "yue-test.tar.gz": (
        "6b0b4c9c75d7bf27b5ac45ad3d86016e0f5a6a0d0d40516df3f6ad2c3febe940",
        FLEURS + "/audio/test.tar.gz",
    ),
}


def source(name):
    path = DATASETS / name
    if name in EXTRA:
        digest, url = EXTRA[name]
    else:
        sources = (HERE.parents[1] / "shared/sources.txt").read_text().splitlines()
        digest, _, url = next(s.split() for s in sources if s.split()[1] == "datasets/" + name)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            part = Path(tmp) / path.name
            subprocess.run(["curl", "-fsSL", "--retry", "4", "-o", part, url], check=True)
            if sha(part) != digest:
                raise ValueError(f"Wrong download for {name}")
            path.hardlink_to(part)
    if sha(path) != digest:
        raise ValueError(f"Wrong checksum for {path}")
    return path


def packet(pcm, expected=None, *, resampled=False):
    n, extra = divmod(len(pcm), 4)
    # The Earnings22 durations reflect a different resampler. FFmpeg can
    # return one fewer 16 kHz sample. Preserve the actual PCM without padding.
    if not n or extra or (expected is not None and n != expected and not (resampled and n == expected - 1)):
        raise ValueError("Invalid sample count")
    return struct.pack("<I", n) + pcm, None, ""


def recording(data, expected=None, *, resampled=False):
    # AMI, VoxPopuli and FLEURS already contain mono 16 kHz IEEE float samples.
    # Match their complete WAV header before skipping one FFmpeg launch per file.
    if expected is not None:
        fmt = struct.pack("<4sIHHIIHHH", b"fmt ", 18, 3, 1, 16000, 64000, 4, 32, 0)
        fact = struct.pack("<4sII", b"fact", 4, expected)
        chunks = b"WAVE" + fmt + fact + struct.pack("<4sI", b"data", 4 * expected)
        header = struct.pack("<4sI", b"RIFF", len(chunks) + 4 * expected) + chunks
        if data.startswith(header):
            return packet(data[len(header) :], expected)
    return packet(decode_audio(data, "f32le"), expected, resampled=resampled)


def mixed(limit):
    from bench.tools.latency.dictation.holdout import DATA, floats, sample

    DATA.mkdir(parents=True, exist_ok=True)
    labels, audio = {}, {}
    with (TOOLS / "latency/dictation/mce-fresh.tsv").open() as f:
        for row in csv.DictReader(f, delimiter="\t"):
            wav, label = sample(int(row["row"]), row["sha256"])
            labels[wav.stem] = label
            with wave.open(str(wav)) as src:
                audio[wav.stem] = packet(floats(src.readframes(src.getnframes())).tobytes())
            if len(audio) == limit:
                break
    return labels, audio


def text_tier(grid):
    # In this pinned release the first tier is the transcript. Following
    # tiers describe the speakers. Keep only the text, in recording order.
    first, boundary, _ = grid.partition("item [2]:")
    count = re.search(r"intervals: size = (\d+)", first)
    phrases = re.findall(r'^\s*text = "([^"\n]*)"\s*$', first, re.MULTILINE)
    if not boundary or 'name = "文本"' not in first or not count or len(phrases) != int(count[1]):
        raise ValueError("Unexpected WenetSpeech-Yue text tier")
    return " ".join(p for p in phrases if p.strip())


def wsyue(split, limit):
    from bench.tools.latency.dictation.holdout import floats

    labels, audio = {}, {}
    folder = "wsyue/" + split.removeprefix("wsyue-").capitalize()
    if split == "wsyue-short":
        for line in source(folder + "/content.txt").read_text(encoding="utf-8-sig").splitlines():
            name, _, _, _, label = line.split("\t")
            labels[Path(name).stem] = label
    else:
        with tarfile.open(source(folder + "/TextGrid.tar.gz"), "r|gz") as archive:
            for item in archive:
                if item.isfile():
                    grid = archive.extractfile(item).read().decode("utf-8-sig")
                    labels[Path(item.name).stem] = text_tier(grid)
    with tarfile.open(source(folder + "/wav.tar.gz"), "r|gz") as archive:
        for item in archive:
            if not item.isfile():
                continue
            key = Path(item.name).stem
            with wave.open(io.BytesIO(archive.extractfile(item).read())) as wav:
                if key in audio or not labels.get(key) or wav.getparams()[:3] != (1, 2, 16000):
                    raise ValueError(f"Unexpected WenetSpeech-Yue recording {key}")
                n = wav.getnframes()
                audio[key] = packet(floats(wav.readframes(n)).tobytes(), n)
            if len(audio) == limit:
                break
    return labels, audio


def leaderboard(split, limit):
    import pyarrow.parquet as pq

    labels, audio, revised, fingerprints = {}, {}, {}, {}
    for name in SHARDS:
        corrected = split == "voxpopuli" and name.startswith("voxpopuli_cleaned_aa/")
        if not corrected and not name.startswith(split + "/"):
            continue
        for batch in pq.ParquetFile(source(name)).iter_batches(batch_size=32):
            for row in batch.to_pylist():
                key, data = row["id"], row["audio"]["bytes"]
                if corrected:
                    if key in revised or fingerprints.get(key) != digest(data):
                        raise ValueError(f"{key}: corrected label refers to different audio")
                    revised[key] = row["text"]
                else:
                    if key in audio or not row["text"].strip():
                        raise ValueError(f"{key}: duplicate audio or missing transcript")
                    labels[key] = row["text"]
                    if split == "voxpopuli":
                        fingerprints[key] = digest(data)
                    audio[key] = recording(
                        data,
                        round(16000 * row["audio_length_s"]),
                        resampled=split == "earnings22",
                    )
                    if len(audio) == limit:
                        return labels, audio, {}
    if split == "voxpopuli" and len(revised) != 628:
        raise ValueError("Incomplete VoxPopuli correction set")
    return labels, audio, revised


def common_voice(limit, unlabeled=False):
    source("cc.list")  # Verify the pinned transcript list before reading it.
    labels = {key: text for key, (_, text) in cv_labels().items()}
    with zipfile.ZipFile(source("commonvoice-16.1-yue.zip")) as archive:
        files = [name for name in archive.namelist() if name.endswith(".wav")]
        paths = {Path(name).stem: name for name in files}
        if len(paths) != len(files) or len(paths) != SPLITS["cv-yue"][0]:
            raise ValueError("Unexpected or duplicate Common Voice audio")
        if len(labels) != 16182 or labels.keys() - paths.keys():
            raise ValueError("Unexpected Common Voice references")
        # Time every file. A missing transcript is different from labeled silence.
        keys = sorted(paths)[:limit]
        if unlabeled:
            keys[-1] = min(paths.keys() - labels.keys())
        audio = {k: recording(archive.read(paths[k])) for k in keys}
    return {k: labels.get(k) for k in keys}, audio


def corpus(split, limit=None, *, unlabeled=False):
    """Read the first recordings of a split. `unlabeled` makes sure one of them lacks a transcript."""
    n = SPLITS[split][0]
    limit = limit if limit and limit < n else None
    revised = {}
    if split == "cv-yue":
        labels, audio = common_voice(limit, unlabeled)
    elif split in ("ami", "earnings22", "voxpopuli"):
        labels, audio, revised = leaderboard(split, limit)
    elif split == "mce":
        labels, audio = mixed(limit)
    elif split.startswith("wsyue-"):
        labels, audio = wsyue(split, limit)
    else:
        labels, audio = archive_data(split, limit)
    if len(audio) != (limit or n) or audio.keys() - labels.keys() or (not limit and len(labels) != n):
        raise ValueError(f"Incomplete {split} set, {len(labels)} labels and {len(audio)} recordings")
    return labels, audio, revised


def archive_data(split, limit):
    yue = split == "fleurs-yue"
    labels, lengths, audio = {}, {}, {}
    if yue:
        # The same FLEURS sentence may have multiple speakers. Key by recording.
        with source("yue-test.tsv").open(encoding="utf-8") as f:
            for _, name, _, label, _, samples, _ in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
                key = Path(name).stem
                labels[key] = label
                lengths[key] = int(samples)
    path = source("yue-test.tar.gz" if yue else f"{split}.tar.gz")
    with tarfile.open(path, "r|gz") as archive:
        for item in archive:
            if not item.isfile():
                continue
            name = Path(item.name)
            if not yue and name.name.endswith(".trans.txt"):
                for line in archive.extractfile(item).read().decode().splitlines():
                    key, label = line.split(" ", 1)
                    labels[key] = label
            elif name.suffix == (".wav" if yue else ".flac"):
                key = name.stem
                if key in audio:
                    raise ValueError(f"Duplicate audio {key}")
                if len(audio) == limit:
                    continue
                # Preserve FLEURS float WAV precision and original trailing silence.
                audio[key] = recording(archive.extractfile(item).read(), lengths.get(key))
    return labels, audio


def normalizer(metric, *, numbers=False):
    if metric == "wer":
        from whisper_normalizer.english import EnglishTextNormalizer

        normalize = EnglishTextNormalizer()
        return lambda text: normalize(text).split()
    from opencc import OpenCC

    t2s = OpenCC("t2s")
    if numbers or metric == "mixed":
        import cn2an

    if metric == "mixed":
        # The published labels use Simplified Chinese and spell out numbers.
        # Preserve Cantonese characters outside the Basic CJK block.
        return lambda text: units(cn2an.transform(t2s.convert(text), "an2cn"))

    # Match Koelony's public eval/eval_cer.py. Its published table also folds numbers.
    def characters(text):
        if numbers:
            # A sensitivity check. Koelony hasn't published its number rules.
            text = cn2an.transform(t2s.convert("".join(text.split())), "cn2an")
        return "".join(
            c
            for c in t2s.convert(text).lower()
            if c.isalnum() or "\u3400" <= c <= "\u9fff" or "\U00020000" <= c <= "\U0002ffff"
        )

    return characters


def evaluate(
    directory, client, model, split, labels, audio, revised, libraries, *, auto=False, reverse=False
):
    _, lang, metric = SPLITS[split]
    normalize = normalizer(metric)
    with_numbers = normalizer(metric, numbers=True) if split == "fleurs-yue" else None
    if split == "mce":
        from opencc import OpenCC

        fold = OpenCC("t2s").convert
    if auto:
        # The model chooses the language. Score against the original reference
        # even if its choice was wrong, missing, or different across engines.
        audio = {k: (v[0], None, None) for k, v in audio.items()}
    keys = sorted(audio)
    random.Random(1441).shuffle(keys)
    ranked = sorted(keys, key=lambda k: len(audio[k][0]))
    warm = [ranked[i] for i in (0, len(keys) // 2, -1)]
    if reverse:
        keys.reverse()
        libraries = dict(reversed(libraries.items()))
    totals, first = {}, {}
    for side, lib in libraries.items():
        output = directory / f"{side}.jsonl"
        edits = count = samples = same = partial = 0
        missing_refs = empty_refs = insertions = 0
        mixed_counts, folded = Counter(), Counter()
        paired = Counter()
        numeric = Counter()
        wall = 0.0
        with (
            output.open("x", encoding="utf-8") as f,
            resident(client, lib, model, "" if auto else lang, audio) as (commit, submit),
        ):
            last = 0
            for key in warm:
                last = submit(key, last)["end_ns"]
            for i, key in enumerate(keys, 1):
                r = submit(key, last)
                last = r["end_ns"]
                hyp = r["hyp_text"]
                ref = labels[key]
                partial += r["status"] != 0
                a = normalize(ref) if ref is not None else ""
                b = normalize(hyp)
                if split == "mce":
                    mixed_counts.update(errors(ref, hyp))
                    folded.update(errors(fold(ref), fold(hyp)))
                # The normalizer removes fillers like “um”. Keep these clips in
                # the run and report their insertions separately from scored words.
                if ref is None:
                    missing_refs += 1
                    distance = None
                elif a:
                    distance = align(a, b)[0]
                    edits += distance
                else:
                    empty_refs += 1
                    insertions += len(b)
                    distance = None
                count += len(a)
                samples += r["samples"]
                wall += r["wall_ms"]
                same += first.setdefault(key, hyp) == hyp
                row = {
                    "id": key,
                    "ref_text": ref,
                    "hyp_text": hyp,
                    "samples": r["samples"],
                    "latency_ms": r["wall_ms"],
                    "status": r["status"],
                    "edits": distance,
                    "units": len(a),
                }
                if auto:
                    row["detected"] = r["detected"]
                if key in revised:
                    c = normalize(revised[key])
                    row["corrected_text"] = revised[key]
                    paired.update(
                        edits=distance, units=len(a), corrected_edits=align(c, b)[0], corrected_units=len(c)
                    )
                if with_numbers:
                    c = with_numbers(ref)
                    numeric.update(edits=align(c, with_numbers(hyp))[0], units=len(c))
                f.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                if i % 250 == 0:
                    print(side, i, "/", len(keys), flush=True)
        if not count:
            raise ValueError(f"No scorable labels on {split}")
        totals[side] = {
            "commit": commit,
            "library": sha(lib),
            "clips": len(keys),
            "partial": partial,
            "edits": edits,
            "units": count,
            "error_pct": round(100 * edits / count, 4),
            "audio_s": samples / 16000,
            "wall_s": wall / 1000,
            "rtfx": round(rtfx(samples, wall), 3),
        }
        if missing_refs:
            totals[side]["missing_references"] = missing_refs
        if empty_refs:
            totals[side].update(empty_references=empty_refs, insertions_on_empty=insertions)
        if paired:
            totals[side]["paired_labels"] = dict(paired, clips=len(revised))
        for name, stats in (("number_check", numeric), ("mixed", mixed_counts), ("mixed_t2s", folded)):
            if stats:
                totals[side][name] = dict(stats, error_pct=round(100 * stats["edits"] / stats["units"], 4))
        print(side, totals[side], flush=True)
    totals["identical_text"] = same
    print("Identical text", same, "/", len(keys), flush=True)
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=SPLITS)
    parser.add_argument("out", type=Path)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument(
        "--reverse", action="store_true", help="Reverse engine and recording order for a second timing pass"
    )
    parser.add_argument("--base", type=Path, help="Use base Qwen3-ASR 1.7B Q8_0 on the selected split")
    parser.add_argument(
        "--force-language",
        action="store_true",
        help="Give base Qwen the same language hint as the other model",
    )
    parser.add_argument(
        "--smoke", action="store_true", help="Exercise three files without reporting a full split"
    )
    args = parser.parse_args()
    if args.force_language and not args.base:
        parser.error("--force-language only applies to --base")
    auto = bool(args.base and not args.force_language)
    _, lang, metric = SPLITS[args.split]
    if args.base:
        from bench.tools.parity.qwen.checkpoints import BASE_SHA

        name, model, digest = "base17", args.base, BASE_SHA
    else:
        name = "hk17" if lang == "yue" else "unified"
        model, digest = MODELS / f"{name}.gguf", model_hash(name)
    if sha(model) != digest:
        parser.error(f"wrong {name} checkpoint")
    check_source()
    libraries = {"stock": STOCK, "blood": args.candidate.resolve(strict=True)}
    for lib in libraries.values():
        check_library(lib)
    if args.out.exists():
        parser.error("choose a new output directory")
    labels, audio, revised = corpus(args.split, 3 if args.smoke else None, unlabeled=args.smoke)
    args.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as temp:
        client = build_client(temp)
        report = evaluate(
            args.out,
            client,
            model,
            args.split,
            labels,
            audio,
            revised,
            libraries,
            auto=auto,
            reverse=args.reverse,
        )
        if args.reverse:
            report["reverse"] = True
        report.update(
            model=name,
            weights=digest,
            split=args.split,
            language="auto" if auto else lang,
            smoke=args.smoke,
            client=sha(client),
            metric=metric,
        )
    (args.out / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
