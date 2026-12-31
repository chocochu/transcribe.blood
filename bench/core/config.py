"""Read bench.toml and work out what a run covers. Anything that cannot work is refused here."""

import os
import sys
import tomllib
from pathlib import Path
from typing import NamedTuple

from core import metrics

sys.path.append(str(Path(__file__).resolve().parents[2]))
from bench.shared.paths import LINUX, ROOT, STOCK, SUFFIX

FILE = ROOT / "bench/bench.toml"
# What an engine must offer for each benchmark. Any one of these is enough.
NEEDS = {
    "parity": ("library",),
    "compatibility": ("library",),
    "latency": ("replay",),
    "throughput": ("library", "command"),
    "accuracy": ("library", "command"),
}
TIMED = ("latency", "throughput")
SCORING = ("english", "chinese", "mixed", "mixed-numbers", "words", "characters")
# Used for your own recordings when `scoring` is missing.
DEFAULT_SCORING = {"en": "english", "yue": "mixed", "zh": "mixed", "ja": "characters", "th": "characters"}
SOURCES = ("samples", "clips", "public", "path", "saved")
ONLY_PASSED = "Saved results only pass or fail, so --metric has nothing to show"


class Pair(NamedTuple):
    """One model on one dataset, with their bench.toml entries."""

    title: str
    model: str = ""
    data: str = ""
    weights: dict = {}
    source: dict = {}

    @property
    def hint(self):
        """The language to tell the model, or nothing when it should detect it."""
        spoken = self.source.get("language", "auto")
        return spoken if spoken != "auto" and self.weights.get("hint", True) else ""

    @property
    def checked(self):
        """Whether existing checkers pass or fail this, instead of the benchmark transcribing it."""
        return not self.source or "saved" in self.source

    def record(self):
        """Everything needed to tell later what this measured."""
        stream = self.weights.get("stream", False)
        return {"title": self.title, "model": self.model, "data": self.data} | (
            {"hint": self.hint, "stream": stream, **self.source} if self.source else {}
        )


class Plan(NamedTuple):
    kind: str
    suite: str | None
    engines: dict
    pairs: list
    metrics: list
    rounds: int = 1
    limit: int | None = None
    required: bool = False
    checks: tuple = ()


def load(file=FILE):
    return tomllib.loads(file.read_text())


def _linux_data_home():
    xdg = os.environ.get("XDG_DATA_HOME", "")
    return xdg.rstrip("/") if xdg.startswith("/") else "~/.local/share"


def path(text):
    if LINUX:
        # Match cmd/models.blood: use absolute XDG_DATA_HOME, else ~/.local/share.
        text = str(text).replace("~/Library/Application Support/", f"{_linux_data_home()}/")
    p = Path(text).expanduser()
    if p.suffix == ".dylib":
        p = p.with_suffix(SUFFIX)
    return p if p.is_absolute() else ROOT / p


def pick(kind, table, name):
    if name not in table:
        raise SystemExit(f"No {kind} called {name}. bench.toml has: {', '.join(table)}")
    return table[name]


def engine(settings, kind, name):
    """An engine from bench.toml, or the path of a build. Return only the part this benchmark uses."""
    if name not in settings["engines"] and path(name).is_file():
        entry = {"library" if Path(name).suffix in (".dylib", ".so") else "replay": path(name)}
    else:
        entry = pick("engine", settings["engines"], name)
    use = next((n for n in NEEDS[kind] if n in entry), None)
    if not use:
        raise SystemExit(f"{name} cannot run {kind}, which needs a {' or '.join(NEEDS[kind])}")
    if use == "command":
        return {"command": entry["command"], "models": entry.get("models", {})}
    return {use: path(entry[use])}


def candidates(engines):
    """The libraries to check. They are checked against transcribe.cpp, so it is left out."""
    return {n: e["library"] for n, e in engines.items() if e["library"] != STOCK}


def model(settings, name):
    """A model from bench.toml. A variant takes whatever it leaves out from its `base`."""
    entry = pick("model", settings["models"], name)
    base = entry.get("base")
    return {**pick("model", settings["models"], base), **entry} if base else {**entry, "base": name}


def dataset(settings, name, language=None):
    """A dataset from bench.toml, or a folder of recordings."""
    if name not in settings["datasets"] and Path(name).expanduser().is_dir():
        if not language:
            raise SystemExit(f"Say which language {name} is in, for example --language en")
        entry = {"path": str(Path(name).expanduser().resolve()), "language": language}
    else:
        entry = pick("dataset", settings["datasets"], name)
        if language and language != entry["language"]:
            raise SystemExit(f"{name} is in {entry['language']}, not {language}")
    if sum(k in entry for k in SOURCES) != 1 or "language" not in entry:
        raise SystemExit(f"Dataset {name} needs a language and one of: {', '.join(SOURCES)}")
    if "samples" in entry or "saved" in entry:
        return entry
    scoring = entry.get("scoring") or DEFAULT_SCORING.get(entry["language"], "words")
    if scoring not in SCORING:
        raise SystemExit(f"Dataset {name} has unknown scoring {scoring}. Choose from: {', '.join(SCORING)}")
    return {**entry, "scoring": scoring}


def pair(settings, kind, engines, m, name, language):
    """Match a model with a dataset, or say why they do not fit."""
    weights, source = model(settings, m), dataset(settings, name, language)
    title, spoken = f"{m} on {Path(name).name}", weights["languages"]
    if len(spoken) == 1 if source["language"] == "auto" else source["language"] not in spoken:
        raise SystemExit(f"{title}: {m} is set up for {', '.join(spoken)}, not {source['language']}")
    if "saved" in source and (kind != "parity" or source["saved"] != weights["base"]):
        raise SystemExit(f"{title}: these are saved results for {source['saved']}, only used by parity")
    if kind == "parity" and "saved" not in source and len(engines) < 2:
        raise SystemExit(f"{title}: parity needs a second engine to compare with")
    if kind == "accuracy" and "scoring" not in source:
        raise SystemExit(f"{title}: {name} has no human transcripts")
    if kind == "latency" and not weights.get("live"):
        raise SystemExit(f"{title}: the live replay does not support {m}")
    for e, entry in engines.items():
        if "command" in entry and (weights.get("stream") or m not in entry["models"]):
            raise SystemExit(f"{title}: {e} has no model for {m} in bench.toml")
    return Pair(title, m, name, weights, source)


def whole(p):
    return f"{p.model} on {p.source.get('path', p.data)}"


def plan(kind, args, settings=None):
    """Combine a saved suite with the choices on the command line."""
    settings = settings or load()
    suites = settings["suites"][kind]
    suite = pick(f"{kind} suite", suites, args.suite or "quick")
    engines = {n: engine(settings, kind, n) for n in args.engine or suite["engines"]}
    asked = getattr(args, "metric", None)
    names = asked or suite.get("metrics") or settings["metrics"].get(kind, [])
    metrics.check(kind, names)
    limit, rounds = getattr(args, "limit", None), getattr(args, "rounds", None)
    rounds = suite.get("rounds", 1) if rounds is None else rounds
    if (limit is not None and limit < 1) or rounds < 1:
        raise SystemExit("--limit and --rounds must be at least 1")
    if kind in TIMED and rounds % len(engines):
        raise SystemExit(
            f"{len(engines)} engines need a multiple of {len(engines)} rounds, so each goes first equally often"
        )
    label = args.suite or "quick"
    reference = "These checks compare with transcribe.cpp itself, so choose another engine"
    if kind == "compatibility":
        if not candidates(engines):
            raise SystemExit(reference)
        pairs = [Pair("compatibility")]
        return Plan(
            kind, label, engines, pairs, names, required=label != "quick", checks=tuple(suite["checks"])
        )

    runs, models, data = suite["runs"], args.model, args.data
    if data:
        if not models:
            raise SystemExit("Say which model to run on that dataset, for example --model unified")
        runs = {m: data for m in models}
    elif models:
        for m in models:
            model(settings, m)
            if m not in runs:
                raise SystemExit(f"Say which dataset to run {m} on, for example --data dictation-en")
        runs = {m: runs[m] for m in models}
    pairs = [
        pair(settings, kind, engines, m, name, args.language)
        for m, datasets in runs.items()
        for name in dict.fromkeys(datasets)
    ]
    if LINUX and kind == "throughput" and any(e.get("library") == STOCK for e in engines.values()):
        streams = [p.title for p in pairs if p.weights.get("stream")]
        why = f"{' and '.join(streams)}: transcribe.cpp v0.6.0 returns no text when it streams on CUDA"
        if streams and models:
            raise SystemExit(why)
        if streams:
            print(f"Left out {why}")
        pairs = [p for p in pairs if p.title not in streams]
    if asked and all(p.checked for p in pairs):
        raise SystemExit(ONLY_PASSED)
    saved = [p.title for p in pairs if p.checked]
    if saved and limit:
        raise SystemExit(
            f"--limit can't shorten {' or '.join(saved)}, which always checks every case. Choose other runs with --model"
        )
    if saved and not candidates(engines):
        raise SystemExit(reference)
    # Two folders can share a name. Give those their whole path, and a repeated one a single run.
    names_used = [p.title for p in pairs]
    pairs = [p if names_used.count(p.title) == 1 else p._replace(title=whole(p)) for p in pairs]
    pairs = list({p.title: p for p in pairs}.values())
    required = bool(models) or label != "quick"
    return Plan(kind, None if data else label, engines, pairs, names, rounds, limit, required)
