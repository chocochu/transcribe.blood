"""Check Unified's offline and buffered encoder outputs and carried RNN-T state."""

import argparse
import json
import math
import os
import subprocess
import sys
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
from corpus import FRAME, digest, manifest, samples
from paths import CPP, MODELS, UPSTREAM
from replay import HERE, reference

# A natural tail, a long exact boundary with sliding left context, and one
# sample beyond the first complete window. Exercise all three on one session.
CASES = [("8455-210777-0063", None), ("672-122797-0013", None), ("8455-210777-0063", 5121)]
STEP = 160 * 16
ENCODER = ("enc.mel.in", "enc.pre_encode.out", "enc.block.0.out", "enc.final")


def tensor(path, name):
    meta = json.loads((path / f"{name}.json").read_text())
    raw = (path / f"{name}.f32").read_bytes()
    if (
        meta["dtype"] != "f32"
        or len(raw) != math.prod(meta["shape"]) * 4
        or not all(map(math.isfinite, array("f", raw)))
    ):
        raise ValueError(f"Invalid tensor {path}/{name}")
    return {"shape": meta["shape"], "sha256": digest(raw)}


def inspect(path, pcm, result, chunks):
    names = [*ENCODER, "dec.embed.0", "dec.joint.0"]
    names.extend(f"dec.lstm.{layer}.{value}.0" for layer in range(2) for value in ("h", "c"))
    tensors = {name: tensor(path, name) for name in names}
    if tensors["enc.final"] != tensor(path, "dec.enc_out"):
        raise ValueError("Offline decoder did not receive the encoder output")
    if len(result["boundaries"]) != len(chunks):
        raise ValueError("Missing chunk observations. Rebuild the Phase 0 probe.")
    state = None
    next_frame, prev, emitted = 0, -1, 0
    for i, (boundary, observation) in enumerate(zip(result["boundaries"], chunks, strict=True)):
        offset, frames, before, after, count = observation
        prefix = f"stream.chunk.{i}."
        last = i == len(chunks) - 1
        end = boundary["samples"]
        # The final step folds retained lookahead and pads another 160 ms.
        audio = pcm[max(0, end - 5920 * 16) : end].tobytes() + bytes(STEP * 4 if last else 0)
        if (path / f"{prefix}audio_in.f32").read_bytes() != audio:
            raise ValueError(f"Wrong audio window {prefix}")
        old = tensor(path, prefix + "state.in")
        new = tensor(path, prefix + "state.out")
        if i == 0:
            state = {"shape": old["shape"], "sha256": digest(bytes(4 * math.prod(old["shape"])))}
            result["state_shape"] = old["shape"]
        if old != state or new["shape"] != old["shape"] or (offset, before) != (next_frame, prev):
            raise ValueError(f"Broken decoder carry {prefix}")
        tokens = result["stream"]["ids"]
        if (
            not emitted <= count <= len(tokens)
            or after != (tokens[count - 1] if count else -1)
            or (count == emitted and old != new)
        ):
            raise ValueError(f"RNN-T commit mismatch {prefix}")
        enc = tensor(path, prefix + "enc_out")
        if not 0 < frames <= enc["shape"][0] or frames != (enc["shape"][0] if last else 2):
            raise ValueError(f"Invalid decode span {prefix}")
        encoded = (path / f"{prefix}enc.final.f32").read_bytes()
        if digest(encoded[-4 * math.prod(enc["shape"]) :]) != enc["sha256"]:
            raise ValueError(f"Incorrect left-context slice {prefix}")
        if i == 0 or last:
            for name in (*ENCODER, "enc.conv.pad_mask"):
                tensors[prefix + name] = tensor(path, prefix + name)
        boundary.update(
            offset=offset,
            frames=frames,
            emitted=count,
            last_token=after,
            encoder=enc,
            state_sha256=new["sha256"],
        )
        state, next_frame, prev, emitted = new, offset + frames, after, count
    if emitted != len(result["stream"]["ids"]):
        raise ValueError("Incomplete stream token sequence")
    result["tensors"] = tensors


def output(r):
    return {"text": r.text, "raw": r.raw_text, "language": r.language, "ids": [t.id for t in r.tokens]}


def capture(out, stock):
    current = out / "current"
    if not stock:
        os.environ["TRANSCRIBE_DUMP_DIR"] = str(current)
    build = "build" if stock else "probe"
    os.environ["TRANSCRIBE_LIBRARY"] = str(CPP / build / "src/libtranscribe.dylib")
    sys.path.insert(0, str(UPSTREAM / "bindings/python/src"))
    import transcribe_cpp as tc

    chunks = []

    def logger(level, msg):
        if msg.startswith("m1.chunk "):
            chunks.append(tuple(map(int, msg.split()[1:])))
        elif level in (2, 3):
            print(msg.strip(), file=sys.stderr)

    tc.set_log_callback(logger)
    refs = reference("unified")
    options = tc.ParakeetBufferedStreamOptions(left_ms=5600, chunk_ms=160, right_ms=160)
    trace = out / ("stock.jsonl" if stock else "trace.jsonl")
    with (
        tc.Model(MODELS / "unified.gguf", backend="metal") as model,
        model.session() as session,
        trace.open("x") as file,
    ):
        if model.device.kind != "metal" or not tc.native_commit().startswith("fcdf11c"):
            raise ValueError("Wrong backend or source revision")
        for key, limit in CASES:
            pcm = samples(manifest()[key])[:limit]
            name = f"{key}-{len(pcm)}"
            if not stock:
                current.mkdir()
            chunks.clear()
            offline = output(session.run(pcm, language="en", timestamps="token"))
            with session.stream(language="en", timestamps="token", family=options) as stream:
                boundaries = []
                for start in range(0, len(pcm), FRAME):
                    end = min(start + FRAME, len(pcm))
                    update = stream.feed(memoryview(pcm)[start:end])
                    if end >= 2 * STEP and end % STEP == 0:
                        if update.audio_committed_ms != (end - STEP) // 16:
                            raise ValueError(f"Wrong committed audio at {end}")
                        boundaries.append({"samples": end, "text": stream.text().full})
                final = stream.finalize()
                streamed = output(stream.snapshot())
                if not final.is_final or final.audio_committed_ms != len(pcm) // 16:
                    raise ValueError("Incomplete flush")
                boundaries.append({"samples": len(pcm), "text": streamed["text"]})
            if limit is None:
                for window, actual in [(0, offline), (320, streamed)]:
                    ref = refs[key, "en", window]
                    if (actual["text"], actual["language"]) != (ref["text"], ref["detected"]):
                        raise ValueError(f"Stock mismatch at {key}/{window}")
            row = {
                "id": name,
                "input_sha256": digest(pcm.tobytes()),
                "offline": offline,
                "stream": streamed,
                "boundaries": boundaries,
            }
            if not stock:
                row["chunks"] = chunks
                current.rename(out / name)
            print(json.dumps(row, ensure_ascii=False), file=file, flush=True)


def verify(out):
    stock = list(map(json.loads, (out / "stock.jsonl").read_text().splitlines()))
    traces = list(map(json.loads, (out / "trace.jsonl").read_text().splitlines()))
    refs = manifest()
    for (key, limit), a, b in zip(CASES, stock, traces, strict=True):
        pcm = samples(refs[key])[:limit]
        name = f"{key}-{len(pcm)}"
        chunks = b.pop("chunks")
        if a != b or a["id"] != name or a["input_sha256"] != digest(pcm.tobytes()):
            raise ValueError(f"Probe changed {name} inputs or output")
        inspect(out / name, pcm, b, chunks)
    golden = list(map(json.loads, (HERE / "unified.jsonl").read_text().splitlines()))
    if golden != traces:
        raise ValueError("Unified trace changed. Compare the raw arrays before proceeding.")
    print(f"Verified {len(traces)} Unified cases and {sum(len(r['boundaries']) for r in traces)} chunks.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--stock", action="store_true", help=argparse.SUPPRESS)
    p.add_argument(
        "--verify-only", action="store_true", help="rehash an existing capture without using Metal"
    )
    args = p.parse_args()
    out = args.output.resolve()
    if args.verify_only:
        verify(out)
        return
    if "TRANSCRIBE_DUMP_DIR" in os.environ:
        p.error("unset TRANSCRIBE_DUMP_DIR first")
    if args.stock:
        capture(out, True)
        return
    out.mkdir(parents=True)
    subprocess.run([sys.executable, __file__, str(out), "--stock"], check=True)
    capture(out, False)
    verify(out)


if __name__ == "__main__":
    main()
