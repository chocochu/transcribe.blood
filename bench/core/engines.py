"""Start an engine and transcribe complete recordings with it.

Every engine gives back the same row, so the benchmarks do not care which one ran.
"""

import json
import math
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from contextlib import contextmanager, suppress
from pathlib import Path

from core import config
from core.datasets import seconds, write_wav

from check import SONAME, check_library, sha
from files import resident
from paths import LINUX, STOCK


# How many seconds another runtime may take to load, or to transcribe one recording.
PATIENCE = 600


def prepare(entry, directory):
    """Copy a build, so a rebuild cannot change it mid-run. Return what to run and its record."""
    if "command" in entry:
        return entry, entry
    use, path = next(iter(entry.items()))
    if not path.is_file():
        raise SystemExit(f"No build at {path}. See bench/README.md.")
    record = {"path": str(path), "sha256": sha(path)}
    if path != STOCK:
        directory.mkdir()
        # Apps load the library by this name.
        copy = directory / (SONAME if use == "library" else path.name)
        path = Path(shutil.copy2(path.resolve(strict=True), copy))
        if use == "library":
            check_library(path)
    return {use: path}, record


@contextmanager
def library(client, path, weights, pair, audio, exact):
    """An engine with the transcribe.cpp C API, called from a small C program."""
    packets, previous = {k: (v, None, None) for k, v in audio.items()}, 0
    stream = pair.weights.get("stream", False)
    # transcribe.cpp v0.6.0 returns no text when it streams on CUDA. Its CPU backend does.
    cpu = exact and stream and LINUX and path == STOCK
    with resident(client, path, weights, pair.hint, packets, stream=stream, cpu=cpu) as (_, submit):

        def transcribe(key):
            nonlocal previous
            r = submit(key, previous)
            previous = r["end_ns"]
            row = {
                "text": r["hyp_text"],
                "language": r["detected"],
                "status": r["status"],
                "ms": r["wall_ms"],
            }
            return {**row, "last_ms": r["flush_ms"]} if stream else row

        yield transcribe


@contextmanager
def command(args, model, pair, audio):
    """Any other runtime, through a program that speaks the JSON lines described in README.md."""
    with tempfile.TemporaryDirectory() as temp, (Path(temp) / "log").open("w+") as log:
        paths = {}
        for i, (key, data) in enumerate(audio.items()):
            paths[key] = Path(temp) / f"{i}.wav"
            write_wav(paths[key], data)
        proc = subprocess.Popen(
            [*args, model],
            cwd=config.ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
            start_new_session=True,
        )

        def stop():
            """Stop the program and anything it started, which could otherwise keep its output open."""
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)

        def fail(why):
            log.seek(0)
            raise SystemExit(f"{args[0]} {why}\n{log.read()[-900:]}")

        def read(expected, valid):
            timer = threading.Timer(PATIENCE, stop)
            timer.start()
            try:
                line = proc.stdout.readline()
            finally:
                timer.cancel()
            if not line:
                fail(f"stopped, or took over {PATIENCE // 60} minutes, instead of replying with {expected}")
            with suppress(ValueError):
                reply = json.loads(line)
                if isinstance(reply, dict) and valid(reply):
                    return reply
            return fail(f"did not reply with {expected}: {line!r}")

        def transcribed(r):
            ms = r.get("ms")
            return isinstance(r.get("text"), str) and type(ms) in (int, float) and 0 < ms < math.inf

        def transcribe(key):
            # If the program has stopped, reading its reply explains why.
            with suppress(BrokenPipeError):
                proc.stdin.write(json.dumps({"path": str(paths[key]), "language": pair.hint or None}) + "\n")
                proc.stdin.flush()
            reply = read("its `text` and the milliseconds it took as `ms`", transcribed)
            return {"text": reply["text"], "language": reply.get("language"), "status": 0, "ms": reply["ms"]}

        try:
            read('{"ready": true}', lambda r: r.get("ready") is True)
            yield transcribe
            proc.stdin.close()
            if proc.wait(timeout=60):
                fail("failed after its last recording")
        finally:
            stop()
            proc.wait()
            proc.stdout.close()
            with suppress(BrokenPipeError):
                proc.stdin.close()


@contextmanager
def start(run, name, pair, audio, *, exact=False):
    """Load a model in one engine. Yields a function that transcribes one recording.

    `exact` asks for the reference text, even from a slower backend.
    """
    entry = run.engines[name]
    if "command" in entry:
        opened = command(entry["command"], entry["models"][pair.model], pair, audio)
    else:
        opened = library(run.client(), entry["library"], run.weights(pair), pair, audio, exact)
    with opened as transcribe:
        yield lambda key: {"engine": name, "id": key, "seconds": seconds(audio[key]), **transcribe(key)}
