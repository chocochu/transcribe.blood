"""Time one recording in transcribe.cpp's CUDA build and transcribe.blood.

Both run 20 times in one process after a warm-up, without model loading.
For Qwen, dictation then replays the recording with an update for every second of it.
"""

import argparse
import array
import json
import statistics
import subprocess
import sys
import time
import wave
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".cuda/python"))


def output(*command):
    return subprocess.check_output(command, text=True, cwd=ROOT).strip()


def samples(path):
    with wave.open(str(path)) as f:
        if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (1, 2, 16000):
            raise SystemExit("Expected a 16 kHz mono 16-bit WAV")
        data = array.array("h", f.readframes(f.getnframes()))
    return array.array("f", (v / 32768 for v in data))


def stock(model, pcm):
    import transcribe_cpp as tc

    start = time.perf_counter()
    with tc.Model(str(model), backend="cuda") as weights, weights.session() as session:
        load = time.perf_counter() - start
        if weights.device.kind != "cuda":
            raise SystemExit(f"transcribe.cpp chose {weights.device.kind}, not CUDA")
        run = partial(session.run, timestamps="none")  # As in warm.blood. They change what Whisper writes.
        run(pcm)  # Warm up before timing.
        times = []
        for _ in range(20):
            start = time.perf_counter()
            text = run(pcm).text
            times.append((time.perf_counter() - start) * 1000)
        live = []
        for end in [*range(16000, len(pcm), 16000), len(pcm)]:
            start = time.perf_counter()
            run(pcm[:end])
            live.append((time.perf_counter() - start) * 1000)
    return {"text": text.strip(), "load_ms": load * 1000, "median_ms": statistics.median(times), "ms": times,
            "live_ms": live}


def native(model, wav):
    r = subprocess.run([ROOT / ".cuda/warm", model, wav], text=True, capture_output=True, cwd=ROOT)
    if r.returncode:
        raise SystemExit(f"transcribe.blood  {r.stderr.strip()}")
    result = json.loads(r.stdout)
    return {**result, "median_ms": statistics.median(result["ms"])}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default="qwen", help="GGUF to run, or catalog name of one to download")
    p.add_argument("--wav", type=Path, default=ROOT / ".cuda/english.wav")
    p.add_argument("--output", type=Path, default=ROOT / ".cuda/result.json")
    a = p.parse_args()
    gpu = output("nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader")
    model = Path(a.model) if a.model.endswith(".gguf") else Path(output("./transcribe", "models", "pull", a.model))
    pcm = samples(a.wav)
    result = {
        "gpu": gpu,
        "commit": output("git", "rev-parse", "HEAD"),
        "model": a.model,
        "seconds": len(pcm) / 16000,
        "stock": stock(model, pcm),
        "native": native(model, a.wav.resolve()),
    }
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    s, n = result["stock"], result["native"]
    print(f"{gpu} · {result['seconds']:.1f} s of audio")
    print(f"transcribe.cpp    {s['median_ms']:.1f} ms  {s['text']}")
    print(f"transcribe.blood  {n['median_ms']:.1f} ms  {n['text']}")
    for name, r in (("transcribe.cpp  ", s), ("transcribe.blood", n)) if n["live_ms"] else ():
        print(f"{name}  dictation: {statistics.median(r['live_ms']):.0f} ms per update, final text after {r['live_ms'][-1]:.0f} ms")
    if n["text"] != s["text"]:
        raise SystemExit("The transcripts differ")
    print("The transcripts match")


if __name__ == "__main__":
    main()
