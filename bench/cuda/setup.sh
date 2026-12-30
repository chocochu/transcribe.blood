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
apt-get install -y -qq binutils ffmpeg git curl ca-certificates xz-utils python3-pip >/dev/null
if ! apt-cache policy clang-18 | grep 'Candidate: [0-9]' >/dev/null; then
    # Blood needs Clang 16. Ubuntu 22.04 ships 14, so use LLVM's own packages.
    release=$(. /etc/os-release && echo "$VERSION_CODENAME")
    curl -fsSL https://apt.llvm.org/llvm-snapshot.gpg.key -o /etc/apt/trusted.gpg.d/llvm.asc
    echo "deb https://apt.llvm.org/$release/ llvm-toolchain-$release-18 main" > /etc/apt/sources.list.d/llvm.list
    apt-get update -qq
fi
apt-get install -y -qq clang-18 lld-18 >/dev/null
cat > .cuda/env <<EOF
export PATH=$root/.cuda/blood:/usr/lib/llvm-18/bin:\$PATH
export LD_LIBRARY_PATH=$root/.cuda/python/nvidia/cuda_runtime/lib:$root/.cuda/python/nvidia/cublas/lib:\${LD_LIBRARY_PATH:-}
EOF
jobs=()
fetch 6722f48ec0407017595c0539682077132385607710f1657e3766884a6483365b blood.tar.gz \
    "https://github.com/anomalyco/blood/releases/download/v$blood/blood-$blood-linux-x86_64.tar.gz" & jobs+=($!)
fetch 7a1a5b652e5ef85c82b721d10672fc9a2dbaab44e9bd3c65a69517bf53998c35 nvcc.tar.xz \
    "$nvidia/cuda_nvcc/linux-x86_64/cuda_nvcc-linux-x86_64-12.9.86-archive.tar.xz" & jobs+=($!)
fetch 1f6ad42d4f530b24bfa35894ccf6b7209d2354f59101fd62ec4a6192a184ce99 cudart.tar.xz \
    "$nvidia/cuda_cudart/linux-x86_64/cuda_cudart-linux-x86_64-12.9.79-archive.tar.xz" & jobs+=($!)
wheel=transcribe_cpp-0.6.0-py3-none-any.whl
native=transcribe_cpp_native_cu12-0.6.0-py3-none-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
fetch ff3d52a1ae704163a5340ff19c92842b8a9906ca44e1d87e4c5c2178b596d85f "$wheel" "$stock/$wheel" & jobs+=($!)
fetch 308f4856e5da1da06a25c20d3d817a1323d94eb693c593cd34d6fc4569c1b86c "$native" "$stock/$native" & jobs+=($!)
# transcribe.cpp loads NVIDIA's runtime libraries from these packages.
libraries=()
while read -r sum dir file; do
    libraries+=(".cuda/downloads/$file")
    fetch "$sum" "$file" "https://files.pythonhosted.org/packages/$dir/$file" & jobs+=($!)
done <<'EOF'
25bba2dfb01d48a9b59ca474a1ac43c6ebf7011f1b0b8cc44f54eb6ac48a96c3 bc/46/a92db19b8309581092a3add7e6fceb4c301a3fd233969856a8cbf042cd3c nvidia_cuda_runtime_cu12-12.9.79-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl
d7d51055f161b317c7105ddaae90e71eda059026074ffef93cf7cde2886bfe72 7b/ea/9b6c36aef90766eebb4763aded157039e797ae9789c9c216e960d1d3cd47 nvidia_cublas_cu12-12.9.3.13-py3-none-manylinux_2_27_x86_64.whl
210cf05005a447e29214e9ce50851e83fc5f4358df8b453155d5e1918094dcb4 b8/85/e4af82cc9202023862090bfca4ea827d533329e925c758f0cde964cb54b7 nvidia_cuda_nvrtc_cu12-12.9.86-py3-none-manylinux2010_x86_64.manylinux_2_12_x86_64.whl
EOF
for job in "${jobs[@]}"; do wait "$job"; done
tar -xzf .cuda/downloads/blood.tar.gz -C .cuda/blood
tar -xJf .cuda/downloads/nvcc.tar.xz --strip-components 1 -C .cuda/nvcc
tar -xJf .cuda/downloads/cudart.tar.xz --strip-components 1 -C .cuda/nvcc
# --no-deps because only the CUDA library is wanted, not the default one. Its
# own dependencies are listed above.
python3 -m pip install -q --no-deps --target .cuda/python --upgrade ".cuda/downloads/$wheel" ".cuda/downloads/$native" "${libraries[@]}"

# Put transcribe.cpp where the benchmarks look for it.
source=.bench/cpp/source
mkdir -p .bench/{models,datasets,results,references/{tdt,whisper}} .bench/cpp/build
[[ -d $source ]] || git clone -q --depth 1 --branch v0.6.0 https://github.com/handy-computer/transcribe.cpp.git $source
ln -sfn "$root/.cuda/python/transcribe_cpp_native_cu12/_native" .bench/cpp/build/src

echo "Building transcribe.blood"
source .cuda/env
NVCC="$root/.cuda/nvcc/bin/nvcc" bash native/compute/cuda/build.sh
blood pkg fetch
blood --frozen build asr.main --release -o ./transcribe
TRANSCRIBE_ABI_TESTS=1 bash abi/build.sh .native/bin/libtranscribe.so
blood --frozen build nativebench.warm.main --release -o .cuda/warm
blood --frozen build nativebench.drafts.main --release -o .cuda/drafts
ffmpeg -nostdin -v error -y -i site/public/voices/english.mp3 -ar 16000 -ac 1 -c:a pcm_s16le .cuda/english.wav
ls -l transcribe
