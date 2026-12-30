"""Run a benchmark: read the choices, take the GPU lock, save every measurement, then report."""

import argparse
import fcntl
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from core import config, datasets, engines, metrics

from check import check_source, model_hash, sha
from files import build_client
from paths import LINUX, RESULTS, STOCK

ROOT, TOOLS = config.ROOT, datasets.TOOLS
LOCK = Path("/tmp/transcribe-bench.lock")


def output(*command):
    r = subprocess.run(command, check=False, text=True, capture_output=True, cwd=ROOT)
    return r.stdout.strip() if r.returncode == 0 else ""


def machine():
    if LINUX:
        gpu = output("nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader")
        memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        about = {"chip": gpu, "linux": platform.release(), "ac_power": True}
    else:
        memory = int(output("sysctl", "-n", "hw.memsize") or 0)
        about = {
            "chip": output("sysctl", "-n", "machdep.cpu.brand_string"),
            "macos": platform.mac_ver()[0],
            "ac_power": "AC Power" in output("pmset", "-g", "batt"),
        }
    return {**about, "memory_gb": memory >> 30, "load": os.getloadavg()[0]}


class Run:
    """One benchmark run. Everything measured so far is already on disk."""

    def __init__(self, plan, report, out, temp):
        self.plan, self.report, self.out, self.temp = plan, report, out, temp
        self.engines, self.found, self.built = {}, {}, None
        self.failed = report["failed"]

    def client(self):
        self.built = self.built or build_client(self.temp)
        return self.built

    def save(self):
        text = json.dumps(self.report, ensure_ascii=False, indent=2) + "\n"
        (self.out / "result.json").write_text(text)

    def skip(self, name, why):
        """Leave something out. Only a quick run may do that and still pass."""
        self.report["skipped"].append(name)
        print(f"\n{name}\n  skipped. {why}")
        if self.plan.required:
            self.failed.append(name)

    def weights(self, pair):
        """Return the checked model file, or None when it is not on this Mac."""
        base = pair.weights["base"]
        if base not in self.found:
            path = next((p for p in map(config.path, pair.weights["files"]) if p.exists()), None)
            if path:
                digest = sha(path)
                if pair.weights.get("pinned") and digest != model_hash(base):
                    raise SystemExit(f"{path} is not the pinned {base} model")
                self.report["models"][base] = digest
            self.found[base] = path
        return self.found[base]

    def check(self, engine, name, *args):
        """Run an existing checker, keep its whole log and return a pass or fail row."""
        names, file, shown = list(self.engines), name, name
        if len(names) > 1:
            file, shown = f"{name}-{names.index(engine) + 1}", f"{name} on {label(engine, names)}"
        log, start = self.out / f"{file}.log", time.monotonic()
        with log.open("x") as f:
            code = subprocess.run(args, check=False, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT).returncode
        print(f"  {shown}: {'passed' if code == 0 else 'FAILED'}", flush=True)
        if code:
            print("\n".join(log.read_text(errors="replace").splitlines()[-8:]) + f"\n  Full log: {log}")
        return {"engine": engine, "id": name, "passed": code == 0, "took": round(time.monotonic() - start, 1)}

    def collect(self, pair, rows):
        """Save measurements as they arrive, so a late failure loses nothing."""
        kept, shown = [], time.monotonic()
        with (self.out / "trials.jsonl").open("a", buffering=1) as f:
            for row in rows:
                kept.append(row)
                f.write(json.dumps({"run": pair.title, **row}, ensure_ascii=False) + "\n")
                if time.monotonic() - shown > 30:
                    shown = time.monotonic()
                    print(f"  {row['engine']}: {len(kept)} done", file=sys.stderr, flush=True)
        return kept


def summarize(report, rows, names, *, checked=False):
    """Print one table and its comparisons. Return the numbers and whether anything failed.

    `checked` rows come from existing checkers. Each engine passes or fails on its own.
    """
    kind, sides = report["benchmark"], list(report["builds"])
    arms = {s: [r for r in rows if r["engine"] == s] for s in sides}
    if checked:
        arms = {s: a for s, a in arms.items() if a}
    result, shown = {"engines": {}, "against": {}}, {}
    for side, arm in arms.items():
        result["engines"][side], shown[side] = metrics.measure(kind, names, arm, checked=checked)
    columns = list(next(iter(shown.values())))
    lines = [["engine", *columns]] + [[label(s, sides), *v.values()] for s, v in shown.items()]
    sizes = [max(map(len, column)) for column in zip(*lines, strict=True)]
    for first, *rest in lines:
        cells = (f"{c:>{n}}" for c, n in zip(rest, sizes[1:], strict=True))
        print(f"  {first:<{sizes[0]}}  {'  '.join(cells)}".rstrip())
    if checked:
        return {**result, "failed": not all(r["passed"] for r in rows)}
    first, *others = arms
    failed, builds = False, report["builds"]
    for other in others:
        compared, text = metrics.compare(
            kind,
            arms[first],
            arms[other],
            same_build="sha256" in builds[first] and builds[first]["sha256"] == builds[other].get("sha256"),
            same_model="command" not in builds[first] and "command" not in builds[other],
        )
        result["against"][other] = compared
        failed |= compared["failed"]
        print(f"  {label(first, sides)} against {label(other, sides)}: {text}")
    if kind == "throughput" and any(r["status"] for r in rows):
        failed = True
        print("  Some output was cut short, so these times cover less work.")
    if kind == "accuracy" and not any(r["units"] for r in rows):
        failed = True
        print("  None of these recordings has a usable human transcript, so nothing was scored.")
    return {**result, "failed": failed}


def label(name, names):
    """Builds given by path often share a file name, so call them by their folder unless that repeats."""
    folders = [Path(n).parent.name for n in names if "/" in n]
    folder = Path(name).parent.name
    return folder if "/" in name and folders.count(folder) == 1 else name


def heading(title, scoring, count, length):
    details = [f"{count} recordings, {length / 60:.1f} minutes"] if count else []
    details += [f"{scoring} scoring"] if scoring else []
    print(f"\n{title}" + (f"  ({', '.join(details)})" if details else ""), flush=True)


@contextmanager
def start(plan, out=None):
    """Check the setup, take the GPU lock, copy the builds and open the results directory."""
    libraries = any("library" in e for e in plan.engines.values())
    if libraries and not STOCK.exists():
        raise SystemExit("Build the C++ reference first: bash bench/shared/setup.sh --library-only")
    if libraries or any("samples" in p.source for p in plan.pairs):
        check_source()
    # Other checkouts share this GPU, so the lock covers the whole machine.
    with LOCK.open("a") as lock, tempfile.TemporaryDirectory() as temp:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another benchmark is using the GPU. Try again when it finishes.") from None
        ready = {
            n: engines.prepare(e, Path(temp) / f"build{i}") for i, (n, e) in enumerate(plan.engines.items())
        }
        out = (out or RESULTS / time.strftime(f"{plan.kind}-%Y%m%d-%H%M%S")).resolve()
        try:
            out.mkdir(parents=True)
        except FileExistsError:
            raise SystemExit(f"{out} already exists. Choose a new directory.") from None
        report = {
            "benchmark": plan.kind,
            "complete": False,
            "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "config": {
                "suite": plan.suite,
                "runs": [p.record() for p in plan.pairs],
                "metrics": plan.metrics,
                "rounds": plan.rounds,
                "limit": plan.limit,
                "checks": plan.checks,
            },
            "machine": machine(),
            "checkout": {
                "commit": output("git", "rev-parse", "HEAD"),
                "changed": bool(output("git", "status", "--porcelain")),
            },
            "builds": {n: record for n, (_, record) in ready.items()},
            "models": {},
            "results": {},
            "skipped": [],
            "failed": [],
        }
        run = Run(plan, report, out, Path(temp))
        run.engines = {n: entry for n, (entry, _) in ready.items()}
        if plan.kind in config.TIMED:
            if not report["machine"]["ac_power"]:
                print("Warning: on battery power, so timings may drift.")
            if report["machine"]["load"] > os.cpu_count() / 2:
                print("Warning: this computer is busy, so small differences may not show.")
        # Saved now and after every result, so a run that stops early can still be read.
        run.save()
        yield run
        if not report["results"]:
            raise SystemExit("Nothing was measured.")
        report["complete"] = not report["skipped"]
        run.save()
        print(f"\nSaved to {out}")


def execute(plan, measure, out=None):
    """Measure every pair in the plan. `measure` yields one row for each measurement."""
    with start(plan, out) as run:
        for pair in plan.pairs:
            uses_file = any("command" not in e for e in plan.engines.values())
            if pair.model and uses_file and not run.weights(pair):
                run.skip(pair.title, f"No model file. Get it with: {pair.weights['get']}")
                continue
            labels, audio = {}, {}
            if pair.source and "saved" not in pair.source:
                labels, audio = datasets.load(pair.source, plan.limit)
            length = sum(map(datasets.seconds, audio.values()))
            heading(pair.title, plan.kind == "accuracy" and pair.source["scoring"], len(audio), length)
            rows = run.collect(pair, measure(run, pair, labels, audio))
            if not rows:
                continue
            result = summarize(run.report, rows, plan.metrics, checked=pair.checked)
            run.report["results"][pair.title] = result
            if result["failed"]:
                run.failed.append(pair.title)
            run.save()
    return int(bool(run.failed))


def reread(kind, folder, names=None):
    """Work out the metrics again from saved measurements. Nothing runs and nothing is changed."""
    report = json.loads((folder / "result.json").read_text())
    if report["benchmark"] != kind:
        raise SystemExit(f"{folder} does not hold {kind} results")
    if "failed" not in report:
        raise SystemExit(f"{folder} was saved by an older version of these benchmarks")
    runs = report["config"]["runs"]
    if names and all("saved" in entry for entry in runs):
        raise SystemExit(config.ONLY_PASSED)
    names = names or report["config"]["metrics"]
    metrics.check(kind, names)
    trials, groups = folder / "trials.jsonl", {}
    for line in trials.read_text().splitlines() if trials.exists() else ():
        row = json.loads(line)
        groups.setdefault(row["run"], []).append(row)
    failed = bool(report["failed"])
    for entry in runs:
        title = entry["title"]
        rows = groups.get(title, [])
        if title in report["skipped"]:
            continue
        if title not in report["results"]:
            failed = True
            print(
                f"\n{title}\n  did not finish, so it has no result. {len(rows)} measurements are in {trials}"
            )
            continue
        lengths = {r["id"]: r["seconds"] for r in rows if "seconds" in r}
        scoring = kind == "accuracy" and entry["scoring"]
        heading(title, scoring, len(lengths), sum(lengths.values()))
        checked = kind == "compatibility" or "saved" in entry
        failed |= summarize(report, rows, names, checked=checked)["failed"]
    if report["skipped"]:
        print(f"\nSkipped: {', '.join(report['skipped'])}")
    return int(failed)


def options(kind, doc):
    p = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    many = {"action": "append", "metavar": "NAME"}
    p.add_argument("--suite", metavar="NAME", help="a saved run from bench.toml, quick by default")
    p.add_argument(
        "--engine", **many, help="an engine from bench.toml or the path of a build. Repeat to compare"
    )
    if kind != "compatibility":
        p.add_argument("--model", **many, help="a model from bench.toml")
        p.add_argument("--data", **many, help="a dataset from bench.toml or a folder of recordings")
        p.add_argument("--language", help="what is spoken in that folder, such as en or yue")
        p.add_argument("--limit", type=int, metavar="N", help="only the first N recordings, to try a setup")
    if kind in config.TIMED:
        p.add_argument("--rounds", type=int, metavar="N", help="how often to repeat every recording")
    if kind != "compatibility":
        p.add_argument("--metric", **many, help="show these metrics instead. METRICS.md explains them")
    p.add_argument("--out", type=Path, metavar="FOLDER", help="new folder for the results")
    p.add_argument(
        "--from", type=Path, dest="saved", metavar="FOLDER", help="report saved results, run nothing"
    )
    return p


def main(kind, doc, measure):
    args = options(kind, doc).parse_args()
    if args.saved:
        return reread(kind, args.saved, getattr(args, "metric", None))
    plan = config.plan(kind, args)
    if kind != "compatibility":
        datasets.with_packages(kind, plan)
    return execute(plan, measure, args.out)
