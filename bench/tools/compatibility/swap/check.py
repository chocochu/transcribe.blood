"""Run stock → candidate → stock in new processes, with one stock-linked C binary."""

import argparse
import csv
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import wave
from array import array
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
COMMIT = "fcdf11ce393741db1bf7a84c9d3b6d74c6684866"

sys.path.insert(0, str(HERE.parents[3]))
from bench.shared import corpus
from bench.shared.paths import GPU, LINUX, MODELS, PROBE, ROOT, STOCK, UPSTREAM, is_pinned

# The name an app linked against transcribe.cpp looks for. Its Linux package has no version in it.
SONAME = "libtranscribe.so" if LINUX else "libtranscribe.0.6.dylib"
INSTALL = SONAME if LINUX else f"@rpath/{SONAME} (compatibility version 0.6.0, current version 0.6.0)"
OWN_INSTALL = "libtranscribe.so.0.6" if LINUX else INSTALL

BINDING = UPSTREAM / "bindings/python/src"


class Case(NamedTuple):
    model: str
    clip: str
    language: str
    timestamps: str
    mode: str = "offline"


CASES = {
    "qwen": Case("hk17", "cv_08946", "yue", "none"),
    "qwen-auto": Case("hk17", "cv_08946", "", "none"),
    "unified-stream": Case("unified", "8455-210777-0063", "en", "token", "stream"),
    "unified": Case("unified", "8455-210777-0063", "en", "token"),
    "tdt": Case("tdt", "turn-complete-en", "", "token"),
    "tdt-de": Case("tdt", "fleurs-de", "", "token"),
    "whisper": Case("whisper", "jfk", "", "segment"),
    "whisper-en": Case("whisper", "jfk", "en", "none"),
    "whisper-long": Case("whisper", "ru-long", "ru", "segment"),
}


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def model_hash(name):
    if name == "tdt":
        from bench.tools.parity.tdt.fixtures import SHA256

        return SHA256
    if name == "whisper":
        from bench.tools.parity.whisper.fixtures import SHA256

        return SHA256
    sources = (ROOT / "bench/shared/sources.txt").read_text().splitlines()
    return next(line.split()[0] for line in sources if line.split()[1] == f"models/{name}.gguf")


def inputs(case):
    """Reuse the two frozen dictation references. Other models use the same live stock oracle."""
    if case.model in ("hk17", "unified"):
        pcm = corpus.samples(corpus.manifest()[case.clip])
        table = "shared/reference.tsv" if case.model == "hk17" else "tools/latency/replay/unified.tsv"
        with (ROOT / "bench" / table).open() as f:
            (row,) = (
                r
                for r in csv.DictReader(f, delimiter="\t")
                if r["id"] == case.clip
                and r["language"] == (case.language or "auto")
                and r.get("window", "0") == ("320" if case.mode == "stream" else "0")
            )
        return pcm.tobytes(), (row["text"], row["detected"])
    with wave.open(str(UPSTREAM / "samples" / f"{case.clip}.wav"), "rb") as f:
        if f.getparams()[:3] != (1, 2, 16000):
            raise ValueError(f"Expected mono 16 kHz PCM16 for {case.clip}")
        pcm = array("h", f.readframes(f.getnframes()))
    return array("f", (s / 32768 for s in pcm)).tobytes(), None


def check_source():
    git = ["git", "--no-optional-locks", "-C", UPSTREAM]
    if subprocess.check_output(
        [*git, "rev-parse", "HEAD"], text=True
    ).strip() != COMMIT or subprocess.check_output([*git, "status", "--porcelain"]):
        raise ValueError(f"Expected an unchanged transcribe.cpp v0.6.0 checkout at {UPSTREAM}")


def links(path):
    """What a library calls itself, if it is one, then everything it links."""
    if LINUX:
        found = subprocess.check_output(["readelf", "-d", path], text=True)
        names = re.findall(r"\((SONAME|NEEDED)\).*\[(.+)\]", found)
        return [n for _, n in sorted(names, key=lambda n: n[0] != "SONAME")]
    lines = subprocess.check_output(["otool", "-L", path], text=True).splitlines()
    return [line.strip() for line in lines[1:]]


def check_library(lib):
    alias = lib.parent / SONAME
    if not alias.is_file() or not alias.samefile(lib):
        raise ValueError(f"{alias} must resolve to {lib} for an existing stock-linked app")
    entries = links(lib)
    expected = INSTALL if lib in (STOCK, PROBE) else OWN_INSTALL
    if not entries or entries[0] != expected:
        raise ValueError(f"{lib}: expected {expected}, got {entries[:1]}")
    if lib != STOCK:
        if sha(lib) == sha(STOCK):
            raise ValueError("Candidate is a copy of stock")
        for entry in entries[1:]:
            if "libggml" in entry or "libtranscribe" in entry:
                raise ValueError(f"Unexpected candidate dependency: {entry}")


def loader(lib, redirect=True):
    """Settings that log everything an app loads and, with `redirect`, make it load this library."""
    if LINUX:
        # NVIDIA's runtime libraries can be on the inherited path.
        paths = [*([str(lib.parent)] if redirect else []), *filter(None, [os.environ.get("LD_LIBRARY_PATH")])]
        return {"LD_DEBUG": "files", "LD_LIBRARY_PATH": ":".join(paths)}
    return {"DYLD_PRINT_LIBRARIES": "1", **({"DYLD_LIBRARY_PATH": str(lib.parent)} if redirect else {})}


LOADED = r"^\s*\d+:\s+calling init: (/.+)$" if LINUX else r"^dyld\[\d+\]: (?:<[^>]+> )?(/.+)$"


def quiet(log):
    """Drop what the Linux loader logs, so an error is readable."""
    return re.sub(r"^\s*\d+:\t.*\n?", "", log, flags=re.MULTILINE) if LINUX else log


def loaded_images(log, lib):
    # Check what the loader actually mapped, including transitive dependencies and dlopen.
    names = re.findall(LOADED, log, re.MULTILINE)
    images = [
        Path(name).resolve() for name in names if Path(name).name.startswith(("libtranscribe", "libggml"))
    ]
    engines = [p for p in images if p.name.startswith("libtranscribe")]
    ggml = [p for p in images if p.name.startswith("libggml")]
    if engines != [lib.resolve()]:
        raise ValueError(f"Expected exactly {lib.resolve()} from the loader, got {engines}")
    if lib in (STOCK, PROBE):
        home = lib.parent if LINUX else lib.parents[1] / "ggml"
        if not ggml or any(not p.is_relative_to(home.resolve()) for p in ggml):
            raise ValueError(f"Stock did not load its local ggml libraries: {ggml}")
    elif ggml:
        raise ValueError(f"Candidate loaded ggml: {ggml}")
    return [str(p) for p in images]


def launch(client, lib, backend, case, model, pcm, cwd):
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("DYLD_", "TRANSCRIBE_", "GGML_", "PYTHON"))
    }
    # Stock's own path and the Python setting must be enough.
    env.update(loader(lib, redirect=lib != STOCK and client.suffix != ".py"))
    if backend == "cpu":
        env["GGML_METAL_DEVICES"] = "0"
    command = [client]
    if client.suffix == ".py":
        command = [sys.executable, "-B", "-P", "-S", client]
        env.update(PYTHONPATH=str(BINDING), TRANSCRIBE_LIBRARY=str(lib))
    args = [model, case.language, case.timestamps, case.mode, backend, str(len(pcm) // 4)]
    proc = subprocess.run(
        [*command, *args], input=pcm, capture_output=True, env=env, cwd=cwd, timeout=300, check=False
    )
    log = proc.stderr.decode(errors="replace")
    if proc.returncode:
        details = "\n".join(line for line in log.splitlines() if not re.match(r"dyld\[|\s*\d+:\t", line))
        raise ValueError(f"exit {proc.returncode}\n{(details or log)[-1500:]}")
    images = loaded_images(log, lib)
    result = json.loads(proc.stdout.decode(errors="replace"))
    if Path(result["library"]).resolve() != lib.resolve():
        raise ValueError(f"Client reported {result['library']}, expected {lib}")
    if (
        client.suffix == ".py"
        and Path(result["binding"]).resolve() != (BINDING / "transcribe_cpp/__init__.py").resolve()
    ):
        raise ValueError(f"Unexpected Python binding: {result['binding']}")
    return result, images


def validate(r, case, backend, frozen, stock):
    if r["version"] != "0.6.0" or not r["commit"] or r["missing"] != 3:
        raise ValueError("Wrong native version, missing commit metadata or wrong missing-model status")
    if r["backend"].lower() not in ({"cpu"} if backend == "cpu" else {"metal", "mtl0", "cuda", "cuda0"}):
        raise ValueError(f"Unexpected backend: {r['backend']}")
    tm = r["timings"]
    if tm["load_ms"] <= 0 or not all(math.isfinite(v) and v >= 0 for v in tm.values()):
        raise ValueError(f"Invalid transcribe_get_timings result: {tm}")
    if not r["text"] or (frozen and (r["text"], r["language"]) != frozen):
        raise ValueError(
            f"Unexpected transcript or language: {r['text']!r}, {r['language']!r}, expected {frozen}"
        )
    if r["kind"] != {"none": 0, "segment": 2, "token": 4}[case.timestamps]:
        raise ValueError(f"Wrong returned timestamp kind: {r['kind']}")
    if case.timestamps != "none" and not r[case.timestamps + "s"]:
        raise ValueError(f"Missing {case.timestamps} timestamps")
    # Only transcribe.blood streams Qwen.
    if r["streaming"] != (case.model == "unified" or (case.model == "hk17" and not stock)):
        raise ValueError(f"Wrong streaming capability: {r['streaming']}")
    if case.mode == "stream":
        updates = r["updates"]
        if (
            len(updates) < 2
            or not updates[-1][1]
            or updates[-1][-2:] != [r["text"], ""]
            or not updates[-2][-3]
            or updates[-2][-3] == r["text"]
        ):
            raise ValueError("Expected partial text and a final flush that appends the last word")


def compare(stock, result, *ignored):
    for key, expected in stock.items():
        if key in ("library", "binding", "commit", "timings", *ignored):
            continue
        actual = result[key]
        if actual != expected:
            if isinstance(expected, list):
                for i, (a, b) in enumerate(zip(expected, actual)):
                    if a != b:
                        raise ValueError(f"{key}[{i}] expected {a!r}, got {b!r}")
                raise ValueError(f"{key} expected {len(expected)} rows, got {len(actual)}")
            raise ValueError(f"{key} expected {expected!r}, got {actual!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--candidate", type=Path, help="Packaged library, tested on the GPU")
    target.add_argument("--reference", action="store_true", help="Only check the two stock clients on CPU")
    parser.add_argument("--tdt", type=Path, help="Also test Parakeet TDT 0.6B v3 Q8_0")
    parser.add_argument("--whisper", type=Path, help="Also test Whisper base Q8_0")
    parser.add_argument("--case", choices=CASES, action="append", help="Restrict to this case (repeatable)")
    args = parser.parse_args()
    if args.candidate and args.candidate.samefile(STOCK):
        parser.error("--candidate resolves to the stock library")
    models = {"hk17": MODELS / "hk17.gguf", "unified": MODELS / "unified.gguf"}
    for key in ("tdt", "whisper"):
        if path := getattr(args, key):
            models[key] = path.resolve(strict=True)
    names = args.case or [name for name, case in CASES.items() if case.model in models]
    for name in names:
        if CASES[name].model not in models:
            parser.error(f"{name} requires --{CASES[name].model} MODEL")
    check_source()
    backend = "cpu" if args.reference else GPU
    steps = [("stock", STOCK)]
    if args.candidate:
        steps.extend([("candidate", args.candidate.absolute()), ("rollback", STOCK)])
    for lib in {lib for _, lib in steps}:
        check_library(lib)
    failures = 0
    with tempfile.TemporaryDirectory(prefix="transcribe-swap-") as tmp:
        binary = Path(tmp) / "client"
        subprocess.run(
            [
                "clang",
                "-std=gnu11",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-I",
                UPSTREAM / "include",
                HERE / "client.c",
                STOCK,
                "-Xlinker",
                "-rpath",
                "-Xlinker",
                STOCK.parent,
                "-o",
                binary,
            ],
            check=True,
        )
        if INSTALL not in links(binary):
            raise ValueError("C client did not link the stock install name")
        clients = {"C": binary, "Python": HERE / "client.py"}
        digests = {p: sha(p) for p in {*clients.values(), *(lib for _, lib in steps)}}
        commits = {}
        for name in names:
            case = CASES[name]
            model = models[case.model]
            if model not in digests:
                digests[model] = sha(model)
            if digests[model] != model_hash(case.model):
                raise ValueError(f"Expected the pinned {case.model} Q8_0 checkpoint at {model}")
            pcm, frozen = inputs(case)
            # What stock returns on Metal. Its CUDA build rounds the input of every Q8_0
            # product to eight bits, which changes a few words of this recording.
            file = HERE / f"{name}.json"
            saved = json.loads(file.read_text()) if file.exists() else {}
            baseline = None
            before = failures
            for phase, lib in steps:
                # transcribe.cpp v0.6.0 returns no text when it streams on CUDA. Its CPU backend does.
                mixed = LINUX and case.mode == "stream"
                chosen = "cpu" if mixed and lib == STOCK else backend
                for client, app in clients.items():
                    record = {
                        "case": name,
                        "phase": phase,
                        "client": client,
                        "request": case._asdict(),
                        "client_sha256": digests[app],
                        "library_sha256": digests[lib],
                        "model_sha256": digests[model],
                        "pcm_sha256": hashlib.sha256(pcm).hexdigest(),
                    }
                    try:
                        result, images = launch(app, lib, chosen, case, model, pcm, tmp)
                        record.update(result=result, images=images)
                        validate(result, case, chosen, frozen, lib == STOCK)
                        commit = result["commit"]
                        if lib == STOCK and not is_pinned(commit, COMMIT):
                            raise ValueError(f"Unexpected stock commit: {commit}")
                        if commits.setdefault(lib, commit) != commit:
                            raise ValueError(f"Native commit changed for {lib}")
                        if phase == "stock" and baseline is None:
                            baseline = result
                        if baseline is not None:
                            expected = baseline | saved if phase == "candidate" else baseline
                            compare(expected, result, "streaming", *(["backend"] if mixed else []))
                    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                        failures += 1
                        record["error"] = str(error)
                        print(f"FAIL {name} {phase} {client}: {error}", file=sys.stderr)
                    print(json.dumps(record, ensure_ascii=False), flush=True)
            if failures == before:
                print(f"PASS {name} C + Python {' → '.join(p for p, _ in steps)}", file=sys.stderr)
        for path, digest in digests.items():
            if sha(path) != digest:
                raise ValueError(f"Changed during the test: {path}")
    check_source()
    return int(bool(failures))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
