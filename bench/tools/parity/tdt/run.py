"""Check the v0.6.0 TDT result hierarchy with the unmodified Python binding."""

import argparse
import ctypes
import hashlib
import json
import os
import re
import sys
import unicodedata
from contextlib import contextmanager
from pathlib import Path

from fixtures import (
    COMMIT,
    GPU,
    HERE,
    MODEL,
    NATIVE,
    PROBE,
    REFERENCES,
    SHORT,
    STOCK,
    UPSTREAM,
    is_stock_binary,
    labels,
    recordings,
    verify_model,
)

# Spawned timing workers inherit this path. Keep our run.py ahead of shared/run.py.
sys.path.append(str(HERE.parents[2] / "shared"))
from score import align

GOLDEN = HERE / "golden.jsonl"
METAL_GOLDEN = HERE / "metal.jsonl"
# CUDA results are captured from transcribe.cpp on the machine under test.
GPU_GOLDEN = METAL_GOLDEN if GPU == "metal" else REFERENCES / "tdt" / f"{GPU}.jsonl"
THREADS = 2
REQUEST = {"timestamps": "token"}
CEILINGS = ("auto", "none", "segment", "word")


@contextmanager
def open_session(library, backend, logger=None):
    """Use one provider per process, including the stock binding's ABI checks."""
    library = library.resolve(strict=True)
    os.environ["TRANSCRIBE_LIBRARY"] = str(library)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(UPSTREAM / "bindings/python/src"))
    import transcribe_cpp as tc

    if Path(tc.library_path()).resolve() != library or tc.native_version() != "0.6.0":
        raise ValueError("Expected transcribe.cpp 0.6.0 ABI at " + str(library))
    if library in (STOCK.resolve(), PROBE.resolve()):
        revision = tc.native_commit()
        if len(revision) < 7 or not COMMIT.startswith(revision):
            raise ValueError("Stock library is not the pinned build")
    tc.set_log_callback(logger)
    with tc.Model(MODEL, backend=backend) as model, model.session(n_threads=THREADS) as session:
        if model.device.kind != backend:
            raise ValueError(f"Requested {backend}, got {model.device.kind}")
        if (model.arch, model.variant) != ("parakeet", "tdt-0.6b-v3"):
            raise ValueError(f"Unexpected checkpoint {model.arch}/{model.variant}")
        yield tc, session


def snapshot(tc, r):
    return {
        "text": r.text,
        "raw": r.raw_text,
        "detected": r.language,
        "timestamps": tc._TIMESTAMPS[r.timestamp_kind],
        "segments": [
            [s.t0_ms, s.t1_ms, s.text, s.first_word, s.n_words, s.first_token, s.n_tokens, s.speaker_id]
            for s in r.segments
        ],
        "words": [[w.t0_ms, w.t1_ms, w.text, w.seg_index, w.first_token, w.n_tokens] for w in r.words],
        "tokens": [
            [t.id, t.t0_ms, t.t1_ms, t.text, t.seg_index, t.word_index, round(t.p, 6)] for t in r.tokens
        ],
    }


def error_cases(tc, session, pcm, before):
    # Use the binding's generated C signatures directly to bypass Python input
    # validation. A rejected call must leave the last successful result intact.
    lib, h = tc._lib, session._h
    buf = (ctypes.c_float * len(pcm)).from_buffer_copy(pcm)
    for name in ("empty", "null", "nan", "struct", "language", "translate", "stream", "abort"):
        params = tc._generated.transcribe_run_params()
        lib.transcribe_run_params_init(ctypes.byref(params))
        data, n = buf, len(buf)
        if name == "empty":
            n = 0
        elif name == "null":
            data = None
        elif name == "nan":
            data = (ctypes.c_float * 2)(0, float("nan"))
            n = 2
        elif name == "struct":
            params.struct_size = 0
        elif name == "language":
            params.language = b"ja"
        elif name == "translate":
            params.task = tc._generated.TRANSCRIBE_TASK_TRANSLATE
        elif name == "abort":
            session.cancel()  # Armed before C dispatch. Python run() would clear this.
        if name == "stream":
            status = lib.transcribe_stream_begin(h, ctypes.byref(params), None)
        else:
            status = lib.transcribe_run(h, data, n, ctypes.byref(params))
        after = snapshot(tc, session._materialize(h))
        yield {
            "id": "error-" + name,
            "status": status,
            "aborted": lib.transcribe_was_aborted(h),
            "result": SHORT if after == before else after,
        }
        if name == "stream" and not status:
            lib.transcribe_stream_reset(h)


def observations(tc, session, audio, selected):
    jobs = [(name, name, REQUEST) for name in audio]
    jobs += [(f"hint-{kind}", SHORT, {"timestamps": kind, "language": "en"}) for kind in CEILINGS]
    for key, source, options in jobs:
        if selected and key != selected:
            continue
        pcm = audio[source]
        row = {"id": key, "samples": len(pcm), "sha256": hashlib.sha256(pcm).hexdigest(), "request": options}
        try:
            result = session.run(pcm, **options)
        except tc.TranscribeError as e:
            if not e.status:
                raise
            yield dict(row, status=e.status, **snapshot(tc, session._materialize(session._h)))
            continue
        state = snapshot(tc, result)
        yield dict(row, status=0, **state)
        if key == SHORT and not selected:
            yield from error_cases(tc, session, pcm, state)


def encode(row):
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def corpus(rows):
    index = {r["id"]: r for r in rows}
    if not index or len(index) != len(rows):
        raise ValueError("Expected nonempty, unique TDT case IDs")
    return index


def read_rows(path=GOLDEN):
    return corpus([json.loads(line) for line in path.read_text().splitlines()])


def word_errors(reference, text):
    def words(s):
        normalized = unicodedata.normalize("NFKC", s).casefold().replace("’", "'")
        return re.findall(r"[^\W_]+(?:'[^\W_]+)*", normalized)

    ref = words(reference)
    return align(ref, words(text))[0], len(ref)


def accuracy(rows):
    edits = total = 0
    for key, label in labels().items():
        if key in rows:
            n, count = word_errors(label, rows[key].get("text", ""))
            print(f"  {key} {n}/{count} word edits")
            edits += n
            total += count
    if total:
        print(f"FLEURS micro WER {edits}/{total} = {edits / total:.2%}")


def differences(expected, actual, deltas):
    """Exact public fields. Confidence is backend-dependent, so quantify its drift."""
    for field in sorted(expected.keys() | actual.keys()):
        if field not in expected or field not in actual:
            yield f"{field} missing on one side"
            continue
        a, b = expected[field], actual[field]
        if field not in ("segments", "words", "tokens"):
            if a != b:
                yield f"{field} expected {a!r}, got {b!r}"
            continue
        if len(a) != len(b):
            yield f"{field} expected {len(a)} rows, got {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            if field == "tokens":
                if not 0 <= y[-1] <= 1:
                    yield f"tokens[{i}] invalid probability {y[-1]}"
                    break
                if x[:-1] == y[:-1]:
                    deltas.append(abs(x[-1] - y[-1]))
                    continue
            if x != y:
                yield f"{field}[{i}] expected {x!r}, got {y!r}"
                break


def check(expected, actual):
    if expected.keys() != actual.keys():
        raise ValueError(f"Different case sets: {sorted(expected.keys() ^ actual.keys())}")
    deltas, failed = [], 0
    for key, row in expected.items():
        issues = list(differences(row, actual[key], deltas))
        if issues:
            failed += 1
            for issue in issues:
                print(key, issue, file=sys.stderr)
    if failed:
        raise SystemExit(f"{failed}/{len(expected)} TDT cases differ")
    print(
        f"Matched {len(expected)} cases, {len(deltas)} timed tokens, "
        f"max absolute confidence change {max(deltas, default=0):.6f}"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capture", type=Path, help="Freeze stock output in a NEW file")
    p.add_argument("--expected", type=Path, help="Override the stock JSONL for the requested backend")
    p.add_argument("--native", nargs="?", const=NATIVE, type=Path, help="Test the native library on the GPU")
    p.add_argument("--gpu", "--metal", action="store_true", help="Use stock on the GPU (default stock CPU)")
    p.add_argument("--case", help="Check one speech or silence case by ID")
    args = p.parse_args()
    if args.capture and (args.native or args.case):
        p.error("Capture requires the full stock suite")
    if args.capture and args.capture.exists():
        p.error("Capture needs a new path")
    if os.getenv("TRANSCRIBE_DUMP_DIR") and not args.case:
        p.error("Use a single --case for diagnostics, unset TRANSCRIBE_DUMP_DIR otherwise")
    if args.native and is_stock_binary(args.native):
        p.error("Native path points to the stock binary")
    verify_model()
    audio = recordings()
    if args.case and args.case not in audio and args.case not in {f"hint-{k}" for k in CEILINGS}:
        p.error(f"Unknown standalone case {args.case}")
    backend = GPU if args.native or args.gpu else "cpu"
    with open_session(args.native or STOCK, backend) as (tc, session):
        rows = corpus(list(observations(tc, session, audio, args.case)))
    accuracy(rows)
    if args.capture:
        if any(bool(r["status"]) != key.startswith("error-") for key, r in rows.items()):
            raise ValueError("Unexpected stock status, refusing to freeze")
        data = "".join(encode(row) + "\n" for row in rows.values())
        with args.capture.open("x", encoding="utf-8") as f:
            f.write(data)
        print(f"Captured {len(rows)} stock {backend} cases in {args.capture}")
    else:
        expected = read_rows(args.expected or (GPU_GOLDEN if backend == GPU else GOLDEN))
        if args.case:
            expected = {args.case: expected[args.case]}
        check(expected, rows)


if __name__ == "__main__":
    main()
