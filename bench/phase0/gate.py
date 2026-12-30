"""Test a possible no-speech gate separately from raw recognition and timings."""

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter_ns

from corpus import WORK, controls, manifest, samples

os.environ["TRANSCRIBE_LIBRARY"] = str(WORK / "build/src/libtranscribe.dylib")
sys.path.insert(0, str(WORK / "upstream/bindings/python/src"))
import transcribe_cpp as tc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    tc.set_log_callback(None)
    counts = Counter()
    refs = manifest()
    inputs = {k: samples(r) for k, r in refs.items()}
    inputs.update(controls())
    with (
        args.output.open("x") as out,
        tc.Model(str(WORK / "models/vad.gguf"), backend="cpu") as m,
        m.vad_session(n_threads=1) as detector,
    ):
        detector.run(inputs["silence-1000"])
        for k, pcm in inputs.items():
            group = refs[k]["group"] if k in refs else "control"
            start = perf_counter_ns()
            r = detector.run(pcm)
            elapsed_ms = (perf_counter_ns() - start) / 1e6
            passed = bool(r.segments)
            counts[group, passed] += 1
            row = {
                "id": k,
                "group": group,
                "speech": passed,
                "max_probability": max(r.probs),
                "ms": elapsed_ms,
            }
            print(json.dumps(row), file=out)
    print("Speech gate counts", counts)


if __name__ == "__main__":
    main()
