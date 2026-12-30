#!/bin/bash
# Compile the CUDA kernels into kernels.fatbin, which bridge.c embeds.
# Needs nvcc 12.9 or newer. People running the result need only the driver.
set -euo pipefail
cd "$(dirname "$0")"
nvcc=${NVCC:-$(command -v nvcc || echo /usr/local/cuda/bin/nvcc)}
# Ready-made code for GTX 16 and RTX 20, 30, 40 and 50. The driver compiles
# the PTX once for other cards, including ones newer than this build.
"$nvcc" --fatbin -std=c++17 -O3 -Werror all-warnings \
    --generate-code arch=compute_75,code=[sm_75,compute_75] \
    --generate-code arch=compute_86,code=sm_86 \
    --generate-code arch=compute_120,code=sm_120 \
    kernels.cu -o kernels.fatbin.tmp
mv kernels.fatbin.tmp kernels.fatbin
