"""How fast is a complete recording transcribed?

Engines take turns on every recording, after each has transcribed all of them once untimed.
"""

import sys
from contextlib import ExitStack

from core import engines
from core.run import main


def measure(run, pair, labels, audio):
    """Recordings keep one order, so no engine repeats the recording it just finished."""
    names = list(run.engines)
    with ExitStack() as stack:
        opened = {n: stack.enter_context(engines.start(run, n, pair, audio)) for n in names}
        for turn in range(-1, run.plan.rounds):
            for i, key in enumerate(audio):
                first = (turn + i) % len(names)
                for name in names[first:] + names[:first]:
                    row = opened[name](key)
                    if turn >= 0:
                        yield {**row, "round": turn}


if __name__ == "__main__":
    sys.exit(main("throughput", __doc__, measure))
