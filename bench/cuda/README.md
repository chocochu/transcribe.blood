# CUDA on Linux

The Linux build uses the same model code as macOS with a [CUDA backend](../../native/compute/cuda). Matrix products run on CUDA. The remaining model kernels are not written yet, so no model transcribes on Linux.

Open [colab.ipynb](https://colab.research.google.com/github/chocochu/transcribe.blood/blob/cuda-linux/bench/cuda/colab.ipynb) in Colab with an L4 or T4, or run the same steps as root on x86-64 Ubuntu with an NVIDIA driver:

```sh
bash bench/cuda/setup.sh
source .cuda/env
blood --frozen test native/compute cmd src native/weights native/silero
python3 bench/cuda/compare.py --model qwen
```

`setup.sh` installs pinned compilers and transcribe.cpp's CUDA build. `compare.py` writes the GPU, both transcripts and timings to `.cuda/result.json`.

After changing [kernels.cu](../../native/compute/cuda/kernels.cu), run [build.sh](../../native/compute/cuda/build.sh) before `blood build`. It needs `nvcc`. People running the result need only the NVIDIA driver.
