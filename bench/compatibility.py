"""Can an app built for transcribe.cpp switch to another library without changes?

Checks every C function, struct and constant, then swaps the library under
existing C, Python, TypeScript, Rust and Swift apps.
"""

import sys

from core import config
from core.datasets import has_corpus
from core.run import TOOLS, main

from paths import CPP, LINUX
from paths import MODELS as FILES

HERE = TOOLS / "compatibility"
APPS = CPP / "apps"
MODELS = ("tdt", "whisper", "unified", "hk17")
CASES = {
    "tdt": ["tdt", "tdt-de"],
    "whisper": ["whisper", "whisper-en", "whisper-long"],
    "unified": ["unified", "unified-stream"],
    "hk17": ["qwen", "qwen-auto"],
}


def commands(library, models):
    """What each check in bench.toml runs, or why it cannot run here."""

    def clients(count):
        cases = [f for m in models for c in CASES[m][:count] for f in ("--case", c)]
        files = [f for m in ("tdt", "whisper") if m in models for f in (f"--{m}", models[m])]
        return (
            [HERE / "swap/check.py", "--candidate", library, *files, *cases] if cases else "No model files."
        )

    everything = len(models) == len(MODELS)
    missing = "This needs all four models and the test recordings."
    offline = [f for m in ("tdt", "whisper") if m in models for f in ("--offline", models[m])]
    apps = [HERE / "bindings/check.py", APPS, "--candidate", library, "--qwen", *offline]
    build = f"Build the apps with: bash bench/tools/compatibility/bindings/build.sh {APPS}"
    inference = [HERE / "abi/check.py", library, "--models", "qwen", "unified", "tdt", "whisper"]
    return {
        "interface": [HERE / "abi/check.py", library],
        "inference": inference if everything else missing,
        "clients": clients(1),
        "all-clients": clients(None),
        "apps": (apps if everything else missing) if APPS.is_dir() else build,
    }


def measure(run, pair, labels, audio):
    settings, models = config.load(), {}
    for m in MODELS:
        # The checkers only look for models here, not where the CLI keeps its own.
        weights = {**config.model(settings, m), "files": [str(FILES / f"{m}.gguf")]}
        path, get = run.weights(config.Pair(m, m, weights=weights)), weights["get"]
        if m in ("unified", "hk17"):
            # These are checked on the test recordings, which come with them.
            path, get = path if has_corpus() else None, "bash bench/shared/download.sh"
        if path:
            models[m] = path
        else:
            run.skip(m, f"Get what it needs with: {get}")
    for check in run.plan.checks:
        if check == "apps" and LINUX:
            print("\napps\n  only on a Mac, because building them needs Xcode")
            continue
        for name, library in config.candidates(run.engines).items():
            args = config.pick("check", commands(library, models), check)
            if isinstance(args, str):
                run.skip(check, args)
                break
            yield run.check(name, check, sys.executable, "-B", *args)


if __name__ == "__main__":
    sys.exit(main("compatibility", __doc__, measure))
