"""How many mistakes are there against human transcripts?

Give one engine to score it, or more to compare each with the first.
"""

import re
import sys
import unicodedata

from core import engines
from core.datasets import PACKAGED, public
from core.run import main

from score import align, units


def plain(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("’", "'")


def splitter(scoring):
    """Return the function that turns a transcript into the units we count."""
    if scoring in PACKAGED:
        return public.normalizer(PACKAGED[scoring])
    return {
        "mixed": units,
        "words": lambda text: re.findall(r"[^\W_]+(?:'[^\W_]+)*", plain(text)),
        "characters": lambda text: [c for c in plain(text) if c.isalnum()],
    }[scoring]


def score(reference, text, split):
    """Count wrong, missing and extra units. Zero units means there is nothing to score against."""
    a = split(reference) if reference is not None else ""
    if not a:
        return {"units": 0, "errors": 0, "wrong": 0, "missing": 0, "extra": 0}
    b = split(text)
    errors, _, _, inserted = align(a, b)
    extra = len(inserted)
    missing = len(a) - len(b) + extra
    wrong = errors - extra - missing
    return {"units": len(a), "errors": errors, "wrong": wrong, "missing": missing, "extra": extra}


def measure(run, pair, labels, audio):
    split = splitter(pair.source["scoring"])
    for name in run.engines:
        with engines.start(run, name, pair, audio) as transcribe:
            for key in audio:
                row = transcribe(key)
                yield {**row, "reference": labels[key], **score(labels[key], row["text"], split)}


if __name__ == "__main__":
    sys.exit(main("accuracy", __doc__, measure))
