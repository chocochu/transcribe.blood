"""Run the public v0.6.0 Python API. The binding selects its library at import."""

import json
import sys
from dataclasses import asdict, astuple

import transcribe_cpp as tc


def run(session, pcm, language, timestamps, mode, updates):
    if mode == "offline":
        return session.run(pcm, language=language, timestamps=timestamps)
    family = tc.ParakeetBufferedStreamOptions(left_ms=5600, chunk_ms=160, right_ms=160)
    with session.stream(language=language, timestamps=timestamps, family=family) as stream:
        for pos in range(0, len(pcm), 320):
            update = stream.feed(pcm[pos : pos + 320])
            updates.append(astuple(update) + astuple(stream.text()))
        updates.append(astuple(stream.finalize()) + astuple(stream.text()))
        if stream.state != "finished" or stream.last_status is not None:
            raise RuntimeError(f"stream ended in {stream.state}: {stream.last_status}")
        return stream.snapshot()


def main(path, language, timestamps, mode, backend, count):
    pcm = memoryview(sys.stdin.buffer.read()).cast("f")
    if len(pcm) != int(count):
        raise ValueError("wrong PCM sample count")
    try:
        tc.Model("missing.gguf", backend=backend)
    except tc.ModelFileNotFound as exc:
        missing = exc.status
    else:
        raise RuntimeError("missing model opened")
    with (
        tc.Model(path, backend=backend) as model,
        model.session(n_threads=2 if backend == "cpu" else 0) as session,
    ):
        streaming = model.capabilities.supports_streaming
        if not streaming:
            try:
                session.stream()
            except tc.NotImplementedByModel:
                pass
            else:
                raise RuntimeError("expected streaming to be unsupported")
        updates = []
        r = run(session, pcm, language or None, timestamps, mode, updates)
        print(
            json.dumps(
                {
                    "binding": tc.__file__,
                    "library": tc.library_path(),
                    "version": tc.native_version(),
                    "commit": tc.native_commit(),
                    "missing": missing,
                    "arch": model.arch,
                    "variant": model.variant,
                    "backend": model.backend,
                    "streaming": streaming,
                    "updates": updates,
                    "text": r.text,
                    "raw": r.raw_text,
                    "language": r.language,
                    "kind": ["none", "auto", "segment", "word", "token"].index(r.timestamp_kind),
                    "segments": [
                        [
                            s.t0_ms,
                            s.t1_ms,
                            s.first_word,
                            s.n_words,
                            s.first_token,
                            s.n_tokens,
                            s.speaker_id,
                            s.text,
                        ]
                        for s in r.segments
                    ],
                    "words": [
                        [w.t0_ms, w.t1_ms, w.seg_index, w.first_token, w.n_tokens, w.text] for w in r.words
                    ],
                    "tokens": [[t.id, t.t0_ms, t.t1_ms, t.seg_index, t.word_index, t.text] for t in r.tokens],
                    "timings": asdict(r.timings),
                }
            )
        )


if __name__ == "__main__":
    main(*sys.argv[1:])
