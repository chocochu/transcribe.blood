"""Batch-one Metal reference. Replay files, never open an audio device."""

import argparse
import ctypes
import json
import os
import random
import subprocess
import sys
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
from time import perf_counter_ns as clock
from time import process_time_ns, sleep

from corpus import (
    FRAME,
    PACED,
    TAIL_MS,
    WORK,
    conditions,
    controls,
    digest,
    manifest,
    samples,
)

MS = 1_000_000
energy = ctypes.CDLL(str(WORK / "build/counters.dylib")).process_energy_nj
energy.restype = ctypes.c_uint64
energy.argtypes = []


def wait_until(t):
    remaining = (t - clock()) / 1e9
    if remaining > 0:
        sleep(remaining)


def trial(tc, session, pcm, language, window, paced):
    """Time through the final materialized result. Schedule from absolute sample time."""
    extra = {}
    status = "ok"
    cpu, nj = process_time_ns(), energy()
    start = clock()
    release = start + len(pcm) * 62500  # ns per sample
    if not window:
        if paced:
            # Match the streaming input cadence, including the final partial frame.
            for i in range(0, len(pcm), FRAME):
                wait_until(start + min(i + FRAME, len(pcm)) * 62500)
        begin = clock()
        try:
            result = session.run(pcm, language=language, timestamps="none")
        except tc.OutputTruncated as err:
            status, result = type(err).__name__, err.partial_result
            if result is None:
                raise
        done = clock()
    else:
        options = tc.ParakeetBufferedStreamOptions(left_ms=5600, chunk_ms=window // 2, right_ms=window // 2)
        changes = revisions = feed_ns = max_lag = 0
        first = None
        prev = ""
        view = memoryview(pcm)
        with session.stream(language=language, family=options) as stream:
            for i in range(0, len(pcm), FRAME):
                frame = view[i : i + FRAME]
                deadline = start + (i + len(frame)) * 62500
                if paced:
                    wait_until(deadline)
                t = clock()
                if paced:
                    max_lag = max(max_lag, t - deadline)
                update = stream.feed(frame)
                if update.result_changed:
                    text = stream.text().full
                    if text and first is None:
                        first = (clock() - start) / MS
                    revisions += int(not text.startswith(prev))
                    changes += int(text != prev)
                    prev = text
                feed_ns += clock() - t
            begin = clock()
            stream.finalize()
            result = stream.snapshot()
            done = clock()
        extra = {
            "first_partial_ms": first,
            "feed_ms": feed_ns / MS,
            "changes": changes,
            "max_feed_lag_ms": max_lag / MS,
            "last_partial": prev,
            "prefix_rewrites": revisions + int(not result.text.startswith(prev)),
            "changed_at_flush": (result.text != prev),
        }
    nj_after, cpu_after = energy(), process_time_ns()
    return dict(
        backlog_ms=(begin - release) / MS if paced else None,
        status=status,
        text=result.text,
        raw=result.raw_text,
        detected=result.language,
        finalize_ms=(done - begin) / MS,
        ready_ms=(done - release) / MS if paced else None,
        cpu_ms=(cpu_after - cpu) / MS,
        energy_mj=(nj_after - nj) / MS if nj and nj_after else None,
        **asdict(result.timings),
        **extra,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite", choices=(*PACED, "offline", "profile", "full"))
    p.add_argument("model", choices=("hk17", "hk06", "unified"))
    p.add_argument("output", type=Path)
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--limit", type=int, help="Smoke test with a subset per group")
    args = p.parse_args()
    if args.repeats < 1 or (args.limit is not None and args.limit < 1):
        p.error("Expected positive repeats and limit")
    if any(k.startswith(("TRANSCRIBE_", "GGML_")) and k != "TRANSCRIBE_LIBRARY" for k in os.environ):
        p.error("Remove transcribe.cpp / ggml environment overrides before running")
    if args.suite == "metal" and args.model != "unified":
        p.error("The Metal cost comparison requires unified")
    if args.suite in ("long", "profile", "full") and args.model != "hk17":
        p.error("The Qwen diagnostics require hk17")
    build = "probe" if args.suite == "metal" else "build"
    sys.path.insert(0, str(WORK / "upstream/bindings/python/src"))
    os.environ["TRANSCRIBE_LIBRARY"] = str(WORK / build / "src/libtranscribe.dylib")
    import transcribe_cpp as tc

    profile = []
    intervals = []
    if args.suite == "profile":
        os.environ["TRANSCRIBE_PERF_DEBUG"] = "1"
    if args.suite == "metal":
        os.environ["PHASE0_METAL"] = "1"

    def logger(level, msg):
        if "qwen3_asr perf breakdown:" in msg:
            profile.append(msg)
        if msg.startswith("gpu_interval "):
            intervals.append([float(t) for t in msg.split()[1:]])
        if level in (2, 3):
            print(msg.strip(), file=sys.stderr)

    tc.set_log_callback(logger)
    records = manifest(args.suite)
    inputs = {}
    jobs = []
    for group in ("mix", "yue", "en", "control"):
        configs = conditions(args.model, group, args.suite)
        if not configs:
            continue
        if group == "control":
            clips = dict(controls())
        else:
            rows = [r for r in records.values() if r["group"] == group][: args.limit]
            clips = {r["id"]: samples(r, args.suite == "full") for r in rows}
        inputs.update(clips)
        for k in clips:
            for lang, window in configs:
                jobs.append((k, group, lang, window))
    with args.output.open("x") as f:

        def emit(**data):
            print(json.dumps(data, ensure_ascii=False, allow_nan=False), file=f, flush=True)

        load_start = clock()
        with (
            tc.Model(str(WORK / "models" / (args.model + ".gguf")), backend="metal") as model,
            ExitStack() as sessions,
        ):
            pool = {w: sessions.enter_context(model.session()) for w in sorted({j[3] for j in jobs})}
            load_ms = (clock() - load_start) / MS
            device = model.device
            if device.kind != "metal" or not tc.native_commit().startswith("fcdf11c"):
                raise ValueError(f"Unexpected backend or revision: {device}, {tc.native_commit()}")
            emit(
                kind="meta",
                model=args.model,
                variant=model.variant,
                version=tc.native_version(),
                commit=tc.native_commit(),
                backend=model.backend,
                device=device.description,
                os=subprocess.check_output(["sw_vers", "-productVersion"], text=True).strip(),
                suite=args.suite,
                repeats=args.repeats,
                session_open_ms=load_ms,
                frame_samples=FRAME,
                sessions=len(pool),
                tail_ms=TAIL_MS if args.suite != "full" else None,
                manifest_sha256=digest(Path(__file__).with_name("clips.tsv").read_bytes()),
            )
            # Cover each streaming setting and several lengths before clocking trials.
            for window, session in pool.items():
                candidates = [j for j in jobs if j[3] == window and j[1] != "control"]
                candidates.sort(key=lambda j: len(inputs[j[0]]))
                for k, _, lang, _ in [candidates[i] for i in (0, -1, len(candidates) // 2)]:
                    warm = trial(tc, session, inputs[k], lang, window, False)
                    emit(kind="warmup", id=k, window=window, language=lang, **warm)
            for rep in range(args.repeats):
                random.Random(711 + rep).shuffle(jobs)
                for i, (k, group, lang, window) in enumerate(jobs):
                    profile.clear()
                    intervals.clear()
                    paced = args.suite in PACED
                    if args.suite == "metal":
                        earliest = clock() / 1e9
                    r = trial(tc, pool[window], inputs[k], lang, window, paced)
                    if args.suite == "metal":
                        if not intervals:
                            raise ValueError("No Metal timestamps. Rebuild the probe with setup.sh.")
                        latest = clock() / 1e9
                        if any(not earliest <= a <= b <= latest for a, b in intervals):
                            raise ValueError(f"Out-of-trial Metal commands for {k}")
                        r["gpu_intervals"] = intervals
                    if profile:
                        r["profile"] = profile[-1]
                    if paced and group != "control":
                        r["end_to_text_ms"] = TAIL_MS + r["ready_ms"]
                    emit(
                        kind="trial",
                        id=k,
                        group=group,
                        split=records.get(k, {}).get("split"),
                        language=lang or "auto",
                        window=window,
                        rep=rep,
                        samples=len(inputs[k]),
                        **r,
                    )
                    if (i + 1) % 10 == 0 or i + 1 == len(jobs):
                        print(args.model, args.suite, rep + 1, i + 1, "/", len(jobs), flush=True)


if __name__ == "__main__":
    main()
