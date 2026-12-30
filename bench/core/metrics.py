"""Every number the benchmarks report. METRICS.md explains each one.

A metric is computed from the saved measurements of one engine, so a new one can
be read out of old results with --from.
"""

import math
import random
import re
from collections import defaultdict
from fractions import Fraction
from statistics import median

DRAWS = 1000
# Fewer recordings than this say too little about others like them.
ENOUGH = 20
# The fewest results that can agree too often for chance. Five would still happen 1 time in 16.
AGREE = 6


def percentile(values, p):
    """The nearest-rank percentile, or None when it would only be the slowest value."""
    values = sorted(values)
    rank = math.ceil(len(values) * Fraction(str(p)) / 100)
    return values[rank - 1] if rank < len(values) else None


def scored(rows):
    return [r for r in rows if r["units"]]


def rate(rows):
    units = sum(r["units"] for r in rows)
    return 100 * sum(r["errors"] for r in rows) / units if units else None


def middle(values):
    """The range that holds 95% of the values."""
    values = sorted(values)
    cut = round(0.025 * len(values))
    return [values[cut], values[-1 - cut]]


def resample(count):
    """Pick a new random set of recordings, with repeats, again and again."""
    rng = random.Random(1441)
    for _ in range(DRAWS):
        yield rng.choices(range(count), k=count)


def likely(rows):
    rows = scored(rows)
    if len(rows) < ENOUGH:
        return None
    return middle(rate([rows[i] for i in chosen]) for chosen in resample(len(rows)))


def total(key):
    return lambda rows: sum(r[key] for r in scored(rows))


def times(rows):
    return [r["ms"] for r in rows]


def last_call(rows):
    waits = [r["last_ms"] for r in rows if r.get("last_ms") is not None]
    return median(waits) if waits else None


def ms(v):
    return f"{v:.1f} ms" if v < 10 else f"{v:.0f} ms"


# Shared by several benchmarks.
RECORDINGS = (lambda rows: len({r["id"] for r in rows}), str)
CUT_SHORT = (lambda rows: len({r["id"] for r in rows if r.get("status")}), str)
MEDIAN = (lambda rows: median(times(rows)), ms)
SLOWEST = (lambda rows: max(times(rows)), ms)

# Each metric is how to compute it, then how to show it. None shows as a dash.
METRICS = {
    "parity": {"recordings": RECORDINGS, "cut-short": CUT_SHORT},
    "compatibility": {},
    "latency": {"median": MEDIAN, "slowest": SLOWEST, "waits": (len, str), "recordings": RECORDINGS},
    "throughput": {
        "speed": (lambda rows: 1000 * sum(r["seconds"] for r in rows) / sum(times(rows)), "{:.1f}×".format),
        "median": MEDIAN,
        "slowest": SLOWEST,
        "last-call": (last_call, ms),
        "recordings": RECORDINGS,
        "cut-short": CUT_SHORT,
    },
    "accuracy": {
        "errors": (lambda rows: rate(scored(rows)), "{:.2f}%".format),
        "likely-range": (likely, lambda v: f"{v[0]:.2f}–{v[1]:.2f}%"),
        "count": (lambda rows: [total("errors")(rows), total("units")(rows)], lambda v: f"{v[0]} / {v[1]}"),
        "wrong": (total("wrong"), str),
        "missing": (total("missing"), str),
        "extra": (total("extra"), str),
        "perfect": (lambda rows: sum(not r["errors"] for r in scored(rows)), str),
        "unscored": (lambda rows: len(rows) - len(scored(rows)), str),
        "recordings": RECORDINGS,
        "cut-short": CUT_SHORT,
    },
}
# Existing checkers only pass or fail, so this is all their rows can show.
PASSED = (lambda rows: [sum(r["passed"] for r in rows), len(rows)], lambda v: f"{v[0]} / {v[1]}")


def find(kind, name):
    """A metric by name. The timed benchmarks also accept any percentile, such as p95 or p99.9."""
    if name in METRICS[kind]:
        return METRICS[kind][name]
    p = re.fullmatch(r"p(\d{1,2}(?:\.\d+)?)", name)
    if p and kind in ("latency", "throughput") and 0 < float(p[1]) < 100:
        return lambda rows: percentile(times(rows), float(p[1])), ms
    return None


def check(kind, names):
    for name in names:
        if not find(kind, name):
            more = ", or a percentile such as p95" if kind in ("latency", "throughput") else ""
            raise SystemExit(
                f"{kind} has no metric called {name}. Choose from: {', '.join(METRICS[kind])}{more}"
            )


def measure(kind, names, rows, *, checked=False):
    """Return each metric's value and how it is shown."""
    chosen = {"passed": PASSED} if checked else {n: find(kind, n) for n in names}
    values = {n: compute(rows) for n, (compute, _) in chosen.items()}
    return values, {n: "–" if v is None else chosen[n][1](v) for n, v in values.items()}


def sign_test(changes):
    """Two-sided, at 5%. With six trials every one must agree."""
    slower, faster = sum(c > 0 for c in changes), sum(c < 0 for c in changes)
    n = slower + faster
    if n < AGREE:
        return "too few trials" if len(changes) < AGREE else "too close to call"
    chance = 2 * sum(math.comb(n, k) for k in range(min(slower, faster) + 1)) / 2**n
    return "too close to call" if chance > 0.05 else "faster" if faster > slower else "slower"


def paired(first, other, key):
    """Line up the same trials from two engines."""
    a, b = ({key(r): r for r in rows} for rows in (first, other))
    if a.keys() != b.keys() or len(a) != len(first) or len(b) != len(other):
        raise ValueError("Missing or repeated trials")
    return [(a[k], b[k]) for k in a]


def different(first, other, *, text_only):
    """Recordings where any call gave another answer, so an engine that disagrees with itself counts."""
    seen = defaultdict(set)
    for r in (*first, *other):
        seen[r["id"]].add(r["text"] if text_only else (r["text"], r.get("status"), r.get("language")))
    return sorted(k for k, answers in seen.items() if len(answers) > 1)


def compare_latency(first, other):
    changes = [a["ms"] - b["ms"] for a, b in paired(first, other, lambda r: (r["round"], r["id"]))]
    faster = sum(c < 0 for c in changes)
    result = {"change_ms": median(changes), "faster": faster, "pairs": len(changes)}
    shown = f"{result['change_ms']:+.0f} ms, shorter in {faster} of {len(changes)} pairs"
    return sign_test(changes), result, shown


def compare_throughput(first, other):
    sums = defaultdict(lambda: [0, 0])
    for a, b in paired(first, other, lambda r: (r["round"], r["id"])):
        sums[a["round"]][0] += a["ms"]
        sums[a["round"]][1] += b["ms"]
    changes = [100 * (a / b - 1) for a, b in sums.values()]
    result = {
        "change_pct": median(changes),
        "range_pct": [min(changes), max(changes)],
        "rounds": len(changes),
    }
    shown = f"{result['change_pct']:+.1f}% time ({min(changes):+.1f}% to {max(changes):+.1f}% over {len(changes)} rounds)"
    return sign_test(changes), result, shown


def compare_accuracy(first, other):
    pairs = [p for p in paired(first, other, lambda r: r["id"]) if p[0]["units"]]
    if not pairs:
        return "nothing to score", {}, "no usable human transcripts"

    def gap(chosen):
        return rate([p[0] for p in chosen]) - rate([p[1] for p in chosen])

    better, worse = (sum(s * (a["errors"] - b["errors"]) < 0 for a, b in pairs) for s in (1, -1))
    result = {"change_points": gap(pairs), "range_points": None, "better": better, "worse": worse}
    shown = f"{result['change_points']:+.2f} points"
    if len(pairs) < ENOUGH:
        return "too few recordings", result, shown
    low, high = middle(gap([pairs[i] for i in chosen]) for chosen in resample(len(pairs)))
    result["range_points"] = [low, high]
    verdict = "fewer errors" if high < 0 else "more errors" if low > 0 else "too close to call"
    if better + worse < AGREE:
        verdict = "too close to call"
    return verdict, result, f"{shown} ({low:+.2f} to {high:+.2f})"


def compare(kind, first, other, *, same_build=False, same_model=True):
    """Compare the first engine with another. Changes are the first minus the other.

    `same_model` engines run the same model file, so they should also agree on the text.
    """
    changed = different(first, other, text_only=not same_model)
    count = len({r["id"] for r in first})
    if kind == "parity":
        paired(first, other, lambda r: r["id"])
        verdict, result, shown = "different" if changed else "identical", {}, ""
        failed = bool(changed)
    else:
        verdict, result, shown = {
            "latency": compare_latency,
            "throughput": compare_throughput,
            "accuracy": compare_accuracy,
        }[kind](first, other)
        if kind == "accuracy":
            verdict = verdict if changed else "same text"
            failed = same_model and verdict == "more errors"
        else:
            verdict = "noise check" if same_build else verdict
            failed = same_model and bool(changed)
    names = f": {', '.join(changed[:5])}{' …' if len(changed) > 5 else ''}" if changed and same_model else ""
    parts = [verdict, shown, f"text differs on {len(changed)} of {count}{names}"]
    result = {"verdict": verdict, **result, "different_text": changed, "failed": failed}
    return result, ", ".join(p for p in parts if p)
