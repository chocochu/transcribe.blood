"""Freeze Qwen IDs and the 13 boundary tensors, separately from timed inference."""

import argparse
import json
import math
import os
import sys
from array import array
from pathlib import Path

from corpus import WORK, controls, digest, manifest, samples

CASES = {
    "cv_00129": "yue",
    "cv_02733": "yue",
    "cv_08946": "yue",
    "cv_02500": "yue",
    "cv_00427": None,
    "1089-134686-0014": "en",
    "silence-1000": "yue",
}
NAMES = [
    "enc.mel.in",
    "enc.subsample.out",
    "enc.pos_add.out",
    "enc.block.0.out",
    "enc.block.23.out",
    "enc.ln_post.out",
    "enc.proj.out",
    "dec.token_emb",
    "dec.audio_injected",
    "dec.block.0.out",
    "dec.block.27.out",
    "dec.out_before_head",
    "dec.logits_raw",
]


def inspect(directory, prompt, generated):
    records = {}
    for name in NAMES:
        info = json.loads((directory / (name + ".json")).read_text())
        raw = (directory / (name + ".f32")).read_bytes()
        if info["dtype"] != "f32" or len(raw) != 4 * math.prod(info["shape"]):
            raise ValueError(f"Bad tensor layout: {directory}/{name}")
        if not all(map(math.isfinite, array("f", raw))):
            raise ValueError(f"Nonfinite output: {directory}/{name}")
        records[name] = {"shape": info["shape"], "sha256": digest(raw)}
    logits = array("f", (directory / "dec.logits_raw.f32").read_bytes())
    if len(logits) != 151936 or logits.index(max(logits)) != generated[0]:
        raise ValueError(f"Prefill argmax mismatch: {directory}")
    # The audio span must replace exactly the audio placeholders, byte for byte.
    first = prompt.index(151669) + 1
    last = prompt.index(151670)
    if prompt[first:last] != [151676] * (last - first) or generated[-1] != 151645:
        raise ValueError(f"Bad prompt or missing EOS: {directory}")
    stride = 2048 * 4
    base = (directory / "dec.token_emb.f32").read_bytes()
    audio = (directory / "enc.proj.out.f32").read_bytes()
    joined = (directory / "dec.audio_injected.f32").read_bytes()
    if (
        len(base) != len(prompt) * stride
        or len(audio) != (last - first) * stride
        or joined != base[: first * stride] + audio + base[last * stride :]
    ):
        raise ValueError(f"Audio injection mismatch: {directory}")
    return records


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("--ids-only", action="store_true", help="Read IDs with the normal prefill graph")
    p.add_argument("--backend", choices=("metal", "cpu"), default="metal")
    args = p.parse_args()
    run = args.run.resolve()
    out = run / ("normal-ids" if args.ids_only else "trace")
    out.mkdir(parents=True, exist_ok=False)
    current = out / "current"
    if not args.ids_only:
        os.environ["TRANSCRIBE_DUMP_DIR"] = str(current)
    elif "TRANSCRIBE_DUMP_DIR" in os.environ:
        p.error("Unset TRANSCRIBE_DUMP_DIR first")
    os.environ["TRANSCRIBE_LIBRARY"] = str(WORK / "probe/src/libtranscribe.dylib")
    sys.path.insert(0, str(WORK / "upstream/bindings/python/src"))
    import transcribe_cpp as tc

    ids = {"phase0.prompt": [], "phase0.token": []}

    def logger(level, msg):
        if msg.startswith("phase0."):
            tag, value = msg.split()
            ids[tag].append(int(value))
        elif level in (2, 3):
            print(msg.strip(), file=sys.stderr)

    tc.set_log_callback(logger)
    clips, negative = manifest(), dict(controls())
    with (
        tc.Model(str(WORK / "models/hk17.gguf"), backend=args.backend) as m,
        m.session() as s,
        (out / "trace.jsonl").open("x") as file,
    ):
        if m.device.kind != args.backend or not tc.native_commit().startswith("fcdf11c"):
            raise ValueError("Wrong model backend or source revision")
        for k, language in CASES.items():
            prompt, generated = ids.values()
            prompt.clear()
            generated.clear()
            if not args.ids_only:
                current.mkdir()
            pcm = samples(clips[k]) if k in clips else negative[k]
            r = s.run(pcm, language=language, timestamps="none")
            if not generated or not prompt:
                raise ValueError("Missing token trace. Check the probe build from setup.sh.")
            row = {
                "id": k,
                "language": language or "auto",
                "input_sha256": digest(pcm.tobytes()),
                "prompt": prompt,
                "generated": generated,
                "text": r.text,
                "raw": r.raw_text,
            }
            if not args.ids_only:
                row["tensors"] = inspect(current, prompt, generated)
                current.rename(out / k)
            print(json.dumps(row, ensure_ascii=False), file=file, flush=True)
            print(k, len(prompt), len(generated), r.text, flush=True)


if __name__ == "__main__":
    main()
