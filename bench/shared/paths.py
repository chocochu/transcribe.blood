"""Where the benchmarks keep everything that stays out of Git."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / ".bench"
MODELS = BENCH / "models"
DATASETS = BENCH / "datasets"
REFERENCES = BENCH / "references"
RESULTS = BENCH / "results"

# transcribe.cpp v0.6.0: its source, builds and programs.
CPP = BENCH / "cpp"
UPSTREAM = CPP / "source"
STOCK = CPP / "build/src/libtranscribe.dylib"
PROBE = CPP / "probe/src/libtranscribe.dylib"

# Blood builds.
NATIVE = ROOT / ".native/bin"
