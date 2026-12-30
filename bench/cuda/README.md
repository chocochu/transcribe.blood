# CUDA on Linux

The Linux build uses the same model code as macOS with a [CUDA backend](../../native/compute/cuda). Qwen, Parakeet, Cohere and Whisper run on it.

Open [colab.ipynb](https://colab.research.google.com/github/chocochu/transcribe.blood/blob/cuda-linux/bench/cuda/colab.ipynb) in Colab with an L4 or T4, or run the same steps as root on x86-64 Ubuntu with an NVIDIA driver:

```sh
bash bench/cuda/setup.sh
source .cuda/env
blood --frozen test native/compute native/encoder native/decoder native/qwen native/conformer native/rnnt native/cohere native/whisperenc native/whisper cmd src native/weights native/silero
python3 bench/cuda/compare.py --model qwen
```

`setup.sh` installs pinned compilers and transcribe.cpp's CUDA build. `compare.py` writes the GPU, both transcripts and timings to `.cuda/result.json`. Both engines run in one process after a warm-up, first on the whole recording, then, for Qwen, as dictation with an update every second. `--model` takes a GGUF or any catalog name for these families. Model loading is timed separately.

## Parity and compatibility

`setup.sh` also builds the C library as `.native/bin/libtranscribe.so`. To check it against transcribe.cpp's CUDA build, download the models and recordings, capture the TDT reference on the same machine, then run the [usual benchmarks](../README.md):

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
