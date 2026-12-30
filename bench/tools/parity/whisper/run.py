"""Exercise the v0.6.0 C ABI with stock, instrumented stock or the native library."""

import argparse
import ctypes as C
import hashlib
import json
import math
import os
import resource
import sys
import tempfile
import time
import unicodedata
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path

from fixtures import (
    CASES,
    COMMIT,
    CPU,
    HERE,
    METAL,
    METAL_PROBE,
    MODEL,
    NATIVE,
    PROBE,
    UPSTREAM,
    WORK,
    add_cases,
    digest,
    labels,
    pcm,
    verify,
)

# Spawned timing workers inherit this path. Keep Whisper's run.py first.
sys.path.append(str(HERE.parents[2] / "shared"))
from paths import GPU, LINUX, is_pinned
from score import align

LIBRARIES = {"stock": CPU, "probe": PROBE, GPU: METAL, "metal-probe": METAL_PROBE, "native": NATIVE}
GOLDEN = HERE / "golden.jsonl"
# Also for CUDA. transcribe.cpp rounds the input of Q8_0 products to eight bits
# there, so its Metal output is the closer reference.
METAL_GOLDEN = HERE / "metal.jsonl"
CPU_ENGINES = ("stock", "probe")


def baseline(engine):
    return GOLDEN if engine in CPU_ENGINES else METAL_GOLDEN


def read_rows(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    index = {r["id"]: r for r in rows}
    if not index or len(index) != len(rows):
        raise ValueError(f"Empty or duplicate reference data in {path}")
    return index


def accepted(row):
    """Native generated IDs exclude EOS and every discarded window."""
    result = []
    for chunk, ids in zip(row["chunks"], row["ids"], strict=True):
        if not chunk["no_speech_triggered"]:
            tokens = ids["sampled"]
            result.extend(tokens[:-1] if tokens[-1:] == [50257] else tokens)
    return result


def read_ids(path, chunks):
    # Each window may try several temperatures. The last attempt wins.
    lines = iter(path.read_text().splitlines())
    ids = []
    for chunk in chunks:
        for i in range(chunk["n_fallbacks"] + 1):
            before, after = next(lines).split("|")
            seek, tier, *prompt = map(int, before.split())
            if (seek, tier) != (chunk["t0_ms"], i) or 50258 not in prompt:
                raise ValueError(f"Probe and public trace disagree at {path}")
        ids.append({"prompt": prompt, "sampled": list(map(int, after.split()))})
    if next(lines, None) is not None:
        raise ValueError(f"Unexpected extra probe data in {path}")
    return ids


def chunks(tc, h):
    result = []
    for i in range(tc._lib.transcribe_get_whisper_chunk_count(h)):
        trace = tc._generated.transcribe_whisper_chunk_trace()
        tc._lib.transcribe_whisper_chunk_trace_init(C.byref(trace))
        if tc._lib.transcribe_get_whisper_chunk_trace(h, i, C.byref(trace)):
            raise ValueError(f"Failed to read chunk {i}")
        result.append({k: getattr(trace, k) for k, _ in trace._fields_ if k != "struct_size"})
    return result


def observe(tc, session, case, measure=False):
    # Use the pinned bindings' generated structs directly, so invalid PCM and
    # nonzero statuses cross the C boundary and timing excludes Python copies.
    lib, api = tc._lib, tc._generated
    audio = pcm(case.audio)
    data = (C.c_float * len(audio)).from_buffer(audio)
    p = api.transcribe_run_params()
    lib.transcribe_run_params_init(C.byref(p))
    p.language = case.hint.encode() or None
    p.timestamps = getattr(api, "TRANSCRIBE_TIMESTAMPS_" + case.timestamps.upper())
    if case.translate:
        p.task = api.TRANSCRIBE_TASK_TRANSLATE
    if case.prefix:
        p.prefix = case.prefix.encode()
    if case.seed or case.logprob_thold != -1.0:
        ext = api.transcribe_whisper_run_ext()
        lib.transcribe_whisper_run_ext_init(C.byref(ext))
        ext.seed = case.seed
        ext.logprob_thold = case.logprob_thold
        p.family = C.pointer(ext.ext)
    args = session._h, data, len(audio), C.byref(p)
    if not measure:
        before = session._materialize(session._h)
        prior_chunks = chunks(tc, session._h)
    if case.id == "cancelled":
        session.cancel()
    if measure:
        cpu = time.process_time_ns()
        start = time.perf_counter_ns()
    status = lib.transcribe_run(*args)
    if measure:
        end = time.perf_counter_ns()
        cpu_ms = (time.process_time_ns() - cpu) / 1e6
    if case.id == "cancelled":
        session._cancel.clear()  # What Session.run does on the next call.
    row = {
        "id": case.id,
        "request": case.request(),
        "samples": len(audio),
        "input_sha256": hashlib.sha256(audio).hexdigest(),
        "status": status,
        "aborted": session.was_aborted,
    }
    result = session._materialize(session._h)
    trace = chunks(tc, session._h)
    if status and not measure:
        row["prior_chunks_retained"] = trace == prior_chunks
        if status != api.TRANSCRIBE_ERR_ABORTED:
            row["prior_result_retained"] = result == replace(before, timings=result.timings)
            return row
    row.update(
        text=result.text,
        raw=result.raw_text,
        language=result.language,
        timestamps=result.timestamp_kind,
        segments=[asdict(s) for s in result.segments],
        n_tokens=len(result.tokens),
        n_words=len(result.words),
    )
    # An abort leaves the prior run's traces in place. Only include traces
    # belonging to the current recording.
    if not status:
        row["chunks"] = trace
    if measure:
        row["timing"] = dict(
            asdict(result.timings),
            start_ns=start,
            end_ns=end,
            wall_ms=(end - start) / 1e6,
            cpu_ms=cpu_ms,
            process_peak_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        )
    return row


def differences(expected, actual, drift, strict):
    """Compare discrete output exactly. Report continuous confidence drift separately."""
    changed = []
    for k in expected.keys() | actual.keys():
        if k == "timing" or (k == "ids" and not ("ids" in expected and "ids" in actual)):
            continue
        a, b = expected.get(k), actual.get(k)
        if k != "chunks" or not a or not b or len(a) != len(b):
            if a != b:
                changed.append(k)
            continue
        for i, (left, right) in enumerate(zip(a, b)):
            for key in left.keys() | right.keys():
                x, y = left.get(key), right.get(key)
                if key in ("avg_logprob", "no_speech_prob") and x is not None and y is not None:
                    if not math.isfinite(y) or (y > 0 if key == "avg_logprob" else not 0 <= y <= 1):
                        raise ValueError(f"Invalid {key} in {actual['id']}")
                    drift[key] = max(drift.get(key, 0), abs(x - y))
                    if not strict:
                        continue
                if x != y:
                    changed.append(f"chunks[{i}].{key}")
    return sorted(changed)


def is_sampled(row):
    """Text drawn at random differs with the last bits of the scores, so with the GPU."""
    return any(chunk["temperature_used"] > 0 for chunk in row.get("chunks", ()))


def character_errors(reference, text):
    def normalize(s):
        return [x for x in unicodedata.normalize("NFKC", s).casefold() if x.isalnum()]

    truth = normalize(reference)
    return align(truth, normalize(text))[0], len(truth)


@contextmanager
def open_session(engine, library=None, logger=None):
    """Load exactly one provider per process. Keep the stock ABI layout checks."""
    path = (library or LIBRARIES[engine]).resolve(strict=True)
    if engine == "native" and METAL.exists() and digest(path) == digest(METAL):
        raise ValueError("Native path points to stock Metal")
    # An interrupted setup may have left the probe at the stock path.
    if engine != "native" and (b"WHISPERREF_TOKENS" in path.read_bytes()) != engine.endswith("probe"):
        raise ValueError(f"Unexpected Whisper instrumentation at {path}")
    os.environ["TRANSCRIBE_LIBRARY"] = str(path)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(UPSTREAM / "bindings/python/src"))
    import transcribe_cpp as tc

    backend = "cpu" if engine in CPU_ENGINES else GPU
    if Path(tc.library_path()).resolve() != path or tc.native_version() != "0.6.0":
        raise ValueError(f"Expected v0.6.0 ABI at {path}")
    if engine != "native" and not is_pinned(tc.native_commit(), COMMIT):
        raise ValueError(f"Wrong upstream commit at {path}")
    tc.set_log_callback(logger)
    with tc.Model(MODEL, backend=backend) as model, model.session(n_threads=2) as session:
        if (model.device.kind, model.arch, model.variant) != (backend, "whisper", "whisper-base"):
            raise ValueError(f"Unexpected backend or model {model.device.kind}/{model.arch}/{model.variant}")
        yield tc, session


def execute(args, cases, reference, output, scratch):
    if os.getenv("TRANSCRIBE_DUMP_DIR") or os.getenv("WHISPERREF_TOKENS"):
        raise ValueError("Unset TRANSCRIBE_DUMP_DIR and WHISPERREF_TOKENS before running")
    if args.dump:
        args.dump.mkdir(parents=True)
        os.environ["TRANSCRIBE_DUMP_DIR"] = str(args.dump.resolve())
    changed, drift, truth, compared = {}, {}, labels(), len(cases)
    with open_session(args.engine, args.library) as (tc, session):
        for case in cases:
            if args.engine.endswith("probe"):
                ids = args.dump / "ids.txt" if args.dump else scratch / f"{case.id}.txt"
                os.environ["WHISPERREF_TOKENS"] = str(ids.resolve())
            row = observe(tc, session, case)
            if args.engine.endswith("probe") and not row["status"]:
                row["ids"] = read_ids(ids, row["chunks"])
            if args.dump:
                if row["status"]:
                    raise ValueError(f"Cannot dump failed run {case.id}")
                # The last prompt row predicts the first generated token.
                raw = (args.dump / "dec.logits_raw.f32").read_bytes()
                if not raw or len(raw) % (51865 * 4):
                    raise ValueError("Invalid Whisper base prompt logits")
                (args.dump / "first.f32").write_bytes(raw[-51865 * 4 :])
                (args.dump / "result.json").write_text(json.dumps(row, ensure_ascii=False, allow_nan=False))
            if output:
                print(
                    json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                    file=output,
                    flush=True,
                )
            if reference and LINUX and is_sampled(reference[case.id]):
                print(case.id, "is sampled at random, so its text is not compared")
                compared -= 1
                if row["status"] != reference[case.id]["status"]:
                    raise ValueError(f"{case.id} returned status {row['status']}")
            elif reference:
                # Even the stock dumper changes graph scheduling. Pin CPU
                # confidence bit-for-bit only on the normal graph.
                strict = args.engine in CPU_ENGINES and not args.dump
                diff = differences(reference[case.id], row, drift, strict)
                if diff:
                    changed[case.id] = diff
            note = ""
            if case.audio in truth and not row["status"]:
                errors, n = character_errors(truth[case.audio], row["text"])
                note = f" character errors {errors}/{n}"
            print(
                case.id,
                "status",
                row["status"],
                "windows",
                len(row.get("chunks", [])),
                "segments",
                len(row.get("segments", [])),
                note,
                flush=True,
            )
    if reference:
        print(
            f"{compared - len(changed)}/{compared} match {args.reference}",
            "max absolute drift",
            drift,
        )
    if changed:
        for name, fields in changed.items():
            print(name, "different", ", ".join(fields), file=sys.stderr)
        return 1
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("engine", choices=LIBRARIES)
    p.add_argument("--library", type=Path, help="Path to a different native libtranscribe")
    add_cases(p)
    p.add_argument("--out", type=Path, help="Write observations to a new JSONL file")
    p.add_argument("--dump", type=Path, help="New tensor directory for one stock or probe case")
    p.add_argument("--reference", type=Path, help="Override the frozen results for this backend")
    p.add_argument("--record", action="store_true", help="Record unmodified stock without a comparison")
    a = p.parse_args()
    a.reference = a.reference or baseline(a.engine)
    cases = [c for c in CASES if not a.case or c.id in a.case]
    if a.library and a.engine != "native":
        p.error("Only the native library may be overridden")
    if a.record and (a.engine not in ("stock", GPU) or not a.out):
        p.error("--record requires an unmodified stock library and --out")
    if a.dump and (len(cases) != 1 or a.engine == "native"):
        p.error("--dump requires one --case and an upstream library")
    verify()
    refs = {} if a.record else read_rows(a.reference)
    if refs and (not a.case and set(refs) != {c.id for c in cases} or any(c.id not in refs for c in cases)):
        p.error("Case list and reference disagree")
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as scratch:
        if a.out:
            with a.out.open("x") as output:
                return execute(a, cases, refs, output, Path(scratch))
        return execute(a, cases, refs, None, Path(scratch))


if __name__ == "__main__":
    sys.exit(main())
