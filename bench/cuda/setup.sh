#!/bin/bash
# Prepare a fresh x86-64 Ubuntu machine, such as a Colab runtime. Run as root.
# Everything downloaded is pinned and lands in .cuda/.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=$PWD
mkdir -p .cuda/{downloads,blood,nvcc}
blood=$(sed -n 's/.*toolchain: "\([0-9.]*\)".*/\1/p' workspace.blood)
nvidia=https://developer.download.nvidia.com/compute/cuda/redist
stock=https://github.com/handy-computer/transcribe.cpp/releases/download/v0.6.0

fetch() { # sha256, file, URL
    local file=.cuda/downloads/$2
    if ! echo "$1  $file" | sha256sum --check --status 2>/dev/null; then
        curl -fsSL --retry 4 "$3" -o "$file.part"
        echo "$1  $file.part" | sha256sum --check --quiet
        mv "$file.part" "$file"
    fi
}

echo "Installing the compilers and transcribe.cpp's CUDA build"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq ffmpeg curl ca-certificates xz-utils python3-pip >/dev/null
if ! apt-cache policy clang-18 | grep 'Candidate: [0-9]' >/dev/null; then
    # Blood needs Clang 16. Ubuntu 22.04 ships 14, so use LLVM's own packages.
    release=$(. /etc/os-release && echo "$VERSION_CODENAME")
    curl -fsSL https://apt.llvm.org/llvm-snapshot.gpg.key -o /etc/apt/trusted.gpg.d/llvm.asc
    echo "deb https://apt.llvm.org/$release/ llvm-toolchain-$release-18 main" > /etc/apt/sources.list.d/llvm.list
    apt-get update -qq
fi
apt-get install -y -qq clang-18 lld-18 >/dev/null
echo "export PATH=$root/.cuda/blood:/usr/lib/llvm-18/bin:\$PATH" > .cuda/env
jobs=()
fetch 48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6 blood.tar.gz \
    "https://github.com/anomalyco/blood/releases/download/v$blood/blood-$blood-linux-x86_64.tar.gz" & jobs+=($!)
fetch 7a1a5b652e5ef85c82b721d10672fc9a2dbaab44e9bd3c65a69517bf53998c35 nvcc.tar.xz \
    "$nvidia/cuda_nvcc/linux-x86_64/cuda_nvcc-linux-x86_64-12.9.86-archive.tar.xz" & jobs+=($!)
fetch 1f6ad42d4f530b24bfa35894ccf6b7209d2354f59101fd62ec4a6192a184ce99 cudart.tar.xz \
    "$nvidia/cuda_cudart/linux-x86_64/cuda_cudart-linux-x86_64-12.9.79-archive.tar.xz" & jobs+=($!)
wheel=transcribe_cpp-0.6.0-py3-none-any.whl
native=transcribe_cpp_native_cu12-0.6.0-py3-none-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
fetch ff3d52a1ae704163a5340ff19c92842b8a9906ca44e1d87e4c5c2178b596d85f "$wheel" "$stock/$wheel" & jobs+=($!)
fetch 308f4856e5da1da06a25c20d3d817a1323d94eb693c593cd34d6fc4569c1b86c "$native" "$stock/$native" & jobs+=($!)
for job in "${jobs[@]}"; do wait "$job"; done
tar -xzf .cuda/downloads/blood.tar.gz -C .cuda/blood
tar -xJf .cuda/downloads/nvcc.tar.xz --strip-components 1 -C .cuda/nvcc
tar -xJf .cuda/downloads/cudart.tar.xz --strip-components 1 -C .cuda/nvcc
# --no-deps because only the CUDA library is wanted, not the default one.
python3 -m pip install -q --no-deps --target .cuda/python --upgrade ".cuda/downloads/$wheel" ".cuda/downloads/$native"

echo "Building transcribe.blood"
source .cuda/env
NVCC="$root/.cuda/nvcc/bin/nvcc" bash native/compute/cuda/build.sh
blood pkg fetch
blood --frozen build asr.main --release -o ./transcribe
ffmpeg -v error -y -i site/public/voices/english.mp3 -ar 16000 -ac 1 -c:a pcm_s16le .cuda/english.wav
ls -l transcribe
