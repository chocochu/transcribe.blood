# CUDA on Linux

The Linux build uses the same model code as macOS with a [CUDA backend](../../native/compute/cuda). Qwen, Parakeet, Cohere and Whisper run on NVIDIA GPUs with compute capability **7.5 or newer** (Turing/T4, Ampere, Ada/L4, Hopper, Blackwell).

Run these steps as root on x86-64 Ubuntu with an NVIDIA driver (for example an L4 or T4):

```sh
bash bench/cuda/setup.sh
source .cuda/env
blood --frozen test
python3 bench/cuda/compare.py --model qwen
```

`setup.sh` installs pinned compilers and transcribe.cpp's CUDA build. `compare.py` writes the GPU, both transcripts and timings to `.cuda/result.json`. Both engines run in one process after a warm-up, first on the whole recording, then, for Qwen, as dictation with an update every second. `--model` takes a GGUF or any catalog name for these families. Model loading is timed separately.

## Parity and compatibility

`setup.sh` also builds the C library as `.native/bin/libtranscribe.so`. Parity and compatibility scripts require **Python 3.11+** (`tomllib` and `hashlib.file_digest`; Ubuntu 22.04’s stock Python 3.10 is too old, whereas Ubuntu 24.04 ships 3.12). On Linux, `compatibility.py --suite full` covers the C ABI and C/Python swap checks (macOS-only Swift, TypeScript and Rust app checks and `latency.py` replay stay macOS-only). To check `.native/bin/libtranscribe.so` against transcribe.cpp’s CUDA build, download the models and recordings, capture the TDT reference on the same machine, then run:

```sh
bash bench/shared/download.sh
python3 -B bench/tools/parity/tdt/fixtures.py
python3 -B bench/tools/parity/tdt/run.py --gpu --capture .bench/references/tdt/cuda.jsonl
python3 -B bench/tools/parity/whisper/fixtures.py
python3 -B bench/parity.py
python3 -B bench/compatibility.py --suite full
```

Unified's live text is compared with transcribe.cpp's CPU backend, because v0.6.0 returns no text when it streams on CUDA. Whisper is compared with its saved Metal output, because its CUDA backend rounds the input of every Q8_0 product to eight bits.

## Kernels

After changing [kernels.cu](../../native/compute/cuda/kernels.cu), run [build.sh](../../native/compute/cuda/build.sh) before `blood build`. It needs `nvcc`. People running the result need only the NVIDIA driver.
