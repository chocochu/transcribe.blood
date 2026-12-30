"""Run one recording through transcribe.cpp's CUDA build and transcribe.blood."""

import argparse
import array
import json
import statistics
import subprocess
import sys
import time
import wave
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


def stock(model, pcm, repeats):
    import transcribe_cpp as tc

    start = time.perf_counter()
    with tc.Model(str(model), backend="cuda") as weights, weights.session() as session:
        load = time.perf_counter() - start
        if weights.device.kind != "cuda":
            raise SystemExit(f"transcribe.cpp chose {weights.device.kind}, not CUDA")
        session.run(pcm)  # Warm up before timing.
        times = []
        for _ in range(repeats):
            start = time.perf_counter()
            text = session.run(pcm).text
            times.append((time.perf_counter() - start) * 1000)
    return {"text": text.strip(), "load_ms": load * 1000, "median_ms": statistics.median(times), "ms": times}


def native(model, wav):
    start = time.perf_counter()
    r = subprocess.run([ROOT / "transcribe", "-m", model, wav], text=True, capture_output=True, cwd=ROOT)
    # Includes process startup and loading the model onto the GPU.
    wall = (time.perf_counter() - start) * 1000
    return {"text": r.stdout.strip(), "wall_with_load_ms": wall, "error": r.stderr.strip() if r.returncode else None}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default="qwen", help="catalog name of the model to download and run")
    p.add_argument("--wav", type=Path, default=ROOT / ".cuda/english.wav")
    p.add_argument("--repeats", type=int, default=20)
    p.add_argument("--output", type=Path, default=ROOT / ".cuda/result.json")
    a = p.parse_args()
    gpu = output("nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader")
    model = Path(output("./transcribe", "models", "pull", a.model))
    pcm = samples(a.wav)
    result = {
        "gpu": gpu,
        "commit": output("git", "rev-parse", "HEAD"),
        "model": a.model,
        "seconds": len(pcm) / 16000,
        "stock": stock(model, pcm, a.repeats),
        "native": native(model, a.wav.resolve()),
    }
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    s, n = result["stock"], result["native"]
    print(f"{gpu} · {result['seconds']:.1f} s of audio")
    print(f"transcribe.cpp    {s['median_ms']:.1f} ms  {s['text']}")
    if n["error"]:
        raise SystemExit(f"transcribe.blood  {n['error']}")
    print(f"transcribe.blood  {n['text']}")
    if n["text"] != s["text"]:
        raise SystemExit("The transcripts differ")
    print("The transcripts match")


if __name__ == "__main__":
    main()
