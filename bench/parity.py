"""Does an engine return exactly what transcribe.cpp returns?

Compares text, language and status between engines. TDT and Whisper can instead
compare every timestamp, segment and error case with saved C++ results.
"""

import sys

from core import config, engines
from core.run import TOOLS, main

SAVED = {
    "tdt": lambda library: [TOOLS / "parity/tdt/run.py", "--native", library],
    "whisper": lambda library: [TOOLS / "parity/whisper/run.py", "native", "--library", library],
}


def measure(run, pair, labels, audio):
    if pair.checked:
        for name, library in config.candidates(run.engines).items():
            yield run.check(name, pair.data, sys.executable, "-B", *SAVED[pair.source["saved"]](library))
        return
    for name in run.engines:
        with engines.start(run, name, pair, audio, exact=True) as transcribe:
            yield from map(transcribe, audio)


if __name__ == "__main__":
    sys.exit(main("parity", __doc__, measure))
