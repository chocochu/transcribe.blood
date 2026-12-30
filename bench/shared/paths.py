"""Where the benchmarks keep everything that stays out of Git."""

import sys
from pathlib import Path

# The builds this computer can test.
LINUX = sys.platform == "linux"
GPU, SUFFIX = ("cuda", ".so") if LINUX else ("metal", ".dylib")

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / ".bench"
MODELS = BENCH / "models"
DATASETS = BENCH / "datasets"
REFERENCES = BENCH / "references"
RESULTS = BENCH / "results"

# transcribe.cpp v0.6.0: its source, builds and programs.
CPP = BENCH / "cpp"
UPSTREAM = CPP / "source"
STOCK = CPP / f"build/src/libtranscribe{SUFFIX}"
PROBE = CPP / f"probe/src/libtranscribe{SUFFIX}"

# Blood builds.
NATIVE = ROOT / ".native/bin"


def is_pinned(commit, revision):
    """Whether transcribe.cpp reports the pinned commit. Its Linux package, which setup verifies, names none."""
    return commit == "unknown" if LINUX else len(commit) >= 7 and revision.startswith(commit)
