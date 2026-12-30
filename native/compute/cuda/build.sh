#!/bin/bash
# Compile the CUDA kernels into kernels.fatbin, which bridge.c embeds.
# Needs nvcc 12.9 or newer. People running the result need only the driver.
set -euo pipefail
cd "$(dirname "$0")"
nvcc=${NVCC:-$(command -v nvcc || echo /usr/local/cuda/bin/nvcc)}
# Ready-made code for GTX 16, RTX 20, 30, 40 and 50, and the A100, H100 and B200
# families. The driver compiles the PTX once for cards newer than this build.
"$nvcc" --fatbin -std=c++17 -O3 -Werror all-warnings \
    --generate-code arch=compute_75,code=sm_75 \
    --generate-code arch=compute_80,code=[sm_80,compute_80] \
    --generate-code arch=compute_86,code=sm_86 \
    --generate-code arch=compute_90,code=sm_90 \
    --generate-code arch=compute_100,code=sm_100 \
    --generate-code arch=compute_120,code=sm_120 \
    kernels.cu -o kernels.fatbin.tmp
mv kernels.fatbin.tmp kernels.fatbin
