"""How long is the wait between the end of speech and the final text?

Recordings play at speaking speed, so this takes at least as long as the audio.
Engines take turns on every recording.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from core.datasets import seconds, write_wav
from core.run import main

from replay import verify
from report import release_ms


def play(program, weights, folder, plan, counts):
    """Replay a few recordings in one process, which takes a model and a plan. See replay/main.blood."""
    file = folder / "plan.json"
    file.write_text(json.dumps(plan))
    blocked = ("DYLD_", "TRANSCRIBE_", "GGML_", "PHASE0_")
    env = {k: v for k, v in os.environ.items() if not k.startswith(blocked)}
    limit = 120 + 2 * sum(counts[job["id"]] for job in plan) / 16000
    done = subprocess.run(
        [program, weights, file], check=False, env=env, text=True, capture_output=True, timeout=limit
    )
    records = [json.loads(line) for line in done.stdout.splitlines()]
    if done.returncode or len(records) != len(plan):
        raise SystemExit(f"{program} returned {len(records)}/{len(plan)} results\n{done.stderr[-900:]}")
    for job, record in zip(plan, records, strict=True):
        if "status" in record:
            raise SystemExit(f"{program} stopped early on {job['id']}: {record['status']}")
        # Check pacing and event order only. Transcripts are compared between engines.
        r = record["result"]
        same = {"text": r["text"], "detected": r["language"], "status": "ok"}
        verify(job, record, counts[job["id"]], {(job["id"], job["language"], 0): same})
    return records


def measure(run, pair, labels, audio):
    """Give each wait its own process, so a busy moment can't slow one engine's whole set."""
    folder, jobs = Path(tempfile.mkdtemp(dir=run.temp)), []
    for i, (key, data) in enumerate(audio.items()):
        path = folder / f"{i}.wav"
        write_wav(path, data)
        job = {"id": key, "path": str(path), "language": pair.hint or "auto", "mode": "live"}
        jobs.append({**job, "idle_ms": 0, "wake": False, "paced": True})
    counts = {key: (len(data) - 4) // 4 for key, data in audio.items()}
    names, weights = list(run.engines), run.weights(pair)
    for turn in range(run.plan.rounds):
        for i, job in enumerate(jobs):
            # The recording before it warms up the model, untimed and at full speed.
            plan = [{**jobs[i - 1], "paced": False}, job]
            first = (turn + i) % len(names)
            for name in names[first:] + names[:first]:
                _, record = play(run.engines[name]["replay"], weights, folder, plan, counts)
                key, final = job["id"], record["result"]
                row = {"engine": name, "id": key, "seconds": seconds(audio[key]), "round": turn}
                answer = {"text": final["text"], "language": final["language"], "status": 0}
                yield {**row, **answer, "ms": release_ms(record), "previews": len(record["previews"])}


if __name__ == "__main__":
    sys.exit(main("latency", __doc__, measure))
