"""Compare the unchanged v0.6.0 examples in fresh stock, candidate and rollback processes."""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from bench.shared.corpus import manifest, samples
from bench.tools.compatibility.swap import check as swap
from bench.tools.latency.replay.replay import write_wav


def examples(args):
    build = args.build.resolve()
    ts = build / "bindings/typescript/examples"
    rust = build / "target/debug/examples"
    swift = build / "bindings/swift/.build/debug"
    jfk = build / "samples/jfk.wav"
    unified = swap.MODELS / "unified.gguf"
    cases = [("transcribe-file", unified, jfk), ("streaming", unified, jfk)]
    cases.extend(("transcribe-file", path.resolve(), jfk) for path in args.offline)
    if args.qwen:
        # Swift and TS transcribe-file hardcode segment timestamps, unsupported on Qwen.
        clip = build / "cv_00427.wav"
        write_wav(clip, samples(manifest()[clip.stem]))
        cases.append(("batch", swap.MODELS / "hk17.gguf", clip))
    for name, model, audio in cases:
        yield "TypeScript", ["node", ts / f"{name}.mjs"], model, audio
        yield "Rust", [rust / ("transcribe-file" if name == "batch" else name)], model, audio
        yield "Swift", [swift / name], model, audio


def launch(command, model, audio, library, cpu):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DYLD_", "TRANSCRIBE_", "GGML_"))}
    env.update(
        TRANSCRIBE_SMOKE_MODEL=str(model),
        TRANSCRIBE_SMOKE_STREAMING_MODEL=str(model),
        TRANSCRIBE_SMOKE_AUDIO=str(audio),
        DYLD_PRINT_LIBRARIES="1",
    )
    if cpu:
        env.update(TRANSCRIBE_BACKENDS="cpu", GGML_METAL_DEVICES="0")
    if command[0] == "node":
        env["TRANSCRIBE_LIBRARY"] = str(library)
    else:
        env["DYLD_LIBRARY_PATH"] = str(library.parent)
    p = subprocess.run(command, capture_output=True, text=True, env=env, timeout=180, check=False)
    if p.returncode:
        errors = [line for line in p.stderr.splitlines() if not line.startswith("dyld[")]
        raise ValueError(f"exit {p.returncode}\n" + "\n".join(errors[:20] or p.stderr.splitlines()[-20:]))
    return p.stdout, swap.loaded_images(p.stderr, library)


def result(out, example, qwen):
    # The examples can skip with exit 0. Require a real transcript for each fixture.
    if example == "streaming":
        partials, _, final = out.partition("\nfinal")
        if "Americans" not in partials or "country" not in final:
            raise ValueError(f"missing partials or final\n{out}")
    elif qwen:
        if "work" not in out or "error" in out.lower():
            raise ValueError(f"missing Qwen transcript or failed batch\n{out}")
        if example == "batch" and not re.fullmatch(r"\[0\] \S.*\n\[1\] \S.*\n", out):
            raise ValueError(f"expected two nonempty batch results\n{out}")
    elif "country" not in out.lower() or "  [" not in out:
        raise ValueError(f"missing JFK transcript or segments\n{out}")
    # Keep model, language, segment times, all partials, revisions and final text.
    out = re.sub(r"(?m)^transcribe-cpp .*\n|^timings: .*\n| \| encode [\d.]+ ms$", "", out)
    return out.splitlines(keepends=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="directory created by build.sh")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--cpu", action="store_true", help="stock only, disable Metal")
    mode.add_argument("--stock-only", action="store_true", help="stock with default backend")
    mode.add_argument("--candidate", type=Path, help="staged libtranscribe.dylib")
    parser.add_argument("--qwen", action="store_true", help="add HK 1.7B, Phase 0 clip cv_00427")
    parser.add_argument(
        "--offline", type=Path, action="append", default=[], help="TDT or Whisper Q8_0 for JFK"
    )
    args = parser.parse_args()
    trials = [("stock", swap.STOCK)]
    if args.candidate:
        if args.candidate.samefile(swap.STOCK):
            parser.error("--candidate resolves to the stock library")
        trials += [("candidate", args.candidate.absolute()), ("rollback", swap.STOCK)]
    swap.check_source()
    for lib in {lib for _, lib in trials}:
        swap.check_library(lib)
    jobs = list(examples(args))
    files = {p for _, cmd, model, audio in jobs for p in (cmd[-1], model, audio)}
    ts = args.build / "bindings/typescript"
    files.update([ts / "examples/_support.mjs", *(ts / "dist").glob("*.js")])
    hashes = {p: swap.sha(p) for p in files | {lib for _, lib in trials}}
    extra = {p.resolve() for p in args.offline}
    for model in {model for _, _, model, _ in jobs}:
        allowed = ("tdt", "whisper") if model in extra else (model.stem,)
        if hashes[model] not in {swap.model_hash(name) for name in allowed}:
            raise ValueError(f"Expected a pinned Q8_0 checkpoint ({' or '.join(allowed)}) at {model}")
    reference = {}
    failures = 0
    for stage, lib in trials:
        for index, (client, cmd, model, audio) in enumerate(jobs):
            example = cmd[-1].stem
            label = f"{stage} {client} {example} {model.name}"
            row = {
                "phase": stage,
                "client": client,
                "example": example,
                "model": model.name,
                "client_sha256": hashes[cmd[-1]],
                "library_sha256": hashes[lib],
                "model_sha256": hashes[model],
                "wav_sha256": hashes[audio],
            }
            try:
                out, images = launch(cmd, model, audio, lib, args.cpu)
                row.update(images=images, stdout=out)
                if example == "transcribe-file":
                    backend = "CPU" if args.cpu else "MTL0"
                    if f" on {backend}" not in out:
                        raise ValueError(f"expected {backend}\n{out}")
                    if client == "Rust":
                        version = re.match(r"transcribe-cpp 0\.6\.0 \(([^\s()]+)\)\n", out)
                        if not version:
                            raise ValueError(f"unexpected library version\n{out}")
                        if lib == swap.STOCK and (
                            len(version[1]) < 7 or not swap.COMMIT.startswith(version[1])
                        ):
                            raise ValueError(f"unexpected stock build\n{out}")
                lines = result(out, example, audio.stem == "cv_00427")
                if stage == "stock":
                    reference[index] = lines
                elif lines != reference[index]:
                    diff = difflib.unified_diff(reference[index], lines, "stock", stage)
                    raise ValueError("".join(diff))
                print("PASS", label, file=sys.stderr)
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                row["error"] = str(error)
                print("FAIL", label, error, file=sys.stderr)
                failures += 1
            print(json.dumps(row, ensure_ascii=False), flush=True)
        if stage == "stock" and failures:
            break
    for path, digest in hashes.items():
        if swap.sha(path) != digest:
            raise ValueError(f"changed during test: {path}")
    return int(bool(failures))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
