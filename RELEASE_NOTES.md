# transcribe.blood 0.3.0 alpha

Run speech recognition locally with prebuilt downloads for **Apple Silicon Macs** (macOS 15+, Metal 3.2), **Linux x86-64** (NVIDIA CUDA compute capability 7.5+ & CPU), and **Windows x86-64** (CPU: TinyASR and Silero VAD). [Set up the CLI](README.md#transcribe-a-wav) and give it a 16 kHz mono WAV. It downloads and verifies the model on first use. Your recording stays on your machine.

- On Apple Silicon or Linux with an NVIDIA GPU (compute capability 7.5+), start with `transcribe -m parakeet recording.wav` for English, `-m qwen` for automatic language detection or `-m qwen-hk -l yue` for Cantonese mixed with English.
- On CPU-only Linux or Windows (no GPU required), start with `transcribe -m tinyasr-en-es-it-pt -l en recording.wav` or `-m tinyasr-yue recording.wav`. [Manage downloads](README.md#manage-models) or pass a [local GGUF](README.md#supported-models).
- Use any supported model for files. Add `--live` with Qwen, Parakeet Unified or TinyASR to replay audio at speaking speed. See [tested checkpoints and other supported variants](README.md#supported-models).
- Add [Silero VAD](native/silero/README.md) to a live session to skip recordings without detected speech. This optional CPU filter can miss quiet or very short replies.
- [Add live transcription](README.md#live-transcription) to a Blood app. Partial results can change as more audio arrives. Qwen and TinyASR can reuse a result that covers every sample. Unified can finish the stream or transcribe the full recording again.
- [Switch a compatible v0.6.0 app and roll back](README.md#use-an-existing-transcribecpp-client) without replacing the original installation. Static clients need rebuilding. Only Unified streams through the C API.

## What changed in 0.3.0

- **Linux NVIDIA CUDA backend & prebuilt Linux packages:** Qwen3-ASR, Parakeet (Unified, TDT, Ultra), Cohere Transcribe 2, and Whisper run on NVIDIA GPUs (compute capability 7.5+: Turing/T4, Ampere, Ada/L4, Hopper, Blackwell) via the CUDA Driver API (`dlopen("libcuda.so.1")`) with embedded compiled kernels (`nvcc 12.9+` at build time; driver-only at runtime, with automatic CPU fallback for TinyASR and Silero VAD when no supported GPU is present). Verified on an NVIDIA L4 across all 175 Blood unit tests, C ABI context preservation (`abi/tests/context.c` on Qwen, Parakeet Unified/TDT, Cohere, and Whisper), Linux ABI + C/Python swap checks, and CUDA parity (TDT 25/25, Unified, Qwen, and Whisper; Linux Whisper parity skips text comparison on `noise-auto` and `zh-long-auto`). [CUDA guide](bench/cuda/README.md)
- **Cross-platform builds, CI, and prebuilt releases (macOS, Linux, Windows):** CPU-only models (TinyASR and Silero VAD) load without touching GPU drivers. Added a portable C ABI builder ([abi/build.py](abi/build.py), `staticlib` on macOS/Linux and `cdylib` on Windows) exporting all 171 v0.6.0 symbols, OS-native model caches (`XDG_DATA_HOME`/`~/.local/share`, `%LOCALAPPDATA%`/`%USERPROFILE%`), in-process SHA-256 verification (removing the external `openssl` dependency), automated macOS/Linux/Windows CI, and prebuilt release archives for macOS arm64, Linux x86-64, and Windows x86-64 (plus Homebrew Linux, Scoop, and Winget manifest generation).
- **Whisper GPU decoding speed & CLI timestamps:** Moved greedy token picking, suppression bitsets, and timestamp masking onto the GPU with `compute.Pipeline` overlap, reusable decoder buffers, fused residual LayerNorm, head-major KV cache, and `mv_q8_512` (`0eb0d1e`). Whisper Base decode time dropped 32–44% on M4 Pro (**99.8×** `en` and **104.8×** `auto` on 35 English files, +27% to +37% faster than `transcribe.cpp` v0.6.0). CLI Whisper decoding now tracks timestamps by default, fixing repeated or dropped sentences past 30 s.
- **Bounded Metal residency & Parakeet updates:** Added lazy, bounded `MTLResidencySet` keepalive across all Metal models (`c4da65c`), intended to limit memory pressure on smaller Macs while cutting Blood’s Cohere 2.0 paced-dictation `encode_ms` from 136.9 to 68.0 ms (moving paced dictation against `transcribe.cpp` v0.6.0 from 3/24 to 24/24 Blood wins; median **101 ms** Blood vs 135 ms C++ via replay). Parakeet cached encoder tables and overlapped projections in `57fe6d9` (**109.6×** on 35 Unified English files, +37% vs `transcribe.cpp`), and subsequent commits (`8a5fb73`, `5ab2a54`) added and uncapped multithreaded CPU RNN-T predictor execution.

## Before you try it

The code is [MIT licensed](LICENSE). See the [third-party notices](THIRD_PARTY.md) and check each model’s terms separately. GPU models run on Apple Silicon Macs (macOS 15+, Metal 3.2) and Linux x86-64 with an NVIDIA driver and compute capability 7.5+ GPU; TinyASR and Silero VAD run on the CPU across macOS, Linux, and Windows without a GPU. The CLI reads a WAV file and never opens the microphone. Speaker diarization is unsupported. [Silence can produce text](bench/results/accuracy.md#silence-and-short-replies).

## What we measured

On an M4 Pro (`48 GB`, Metal, Q8_0 weights resident), `transcribe.blood` matched `transcribe.cpp` v0.6.0 on text and language across all paired trials:

- **Live dictation (0.1.0 baseline, updated Parakeet on `57fe6d9`):** Qwen3-ASR median wait **93 ms** vs 350 ms (−73%, 70/70 English trials); Koelony HK **79 ms** vs 234 ms (−66%); Parakeet Unified **54 ms** vs 62 ms (−13%).
- **File transcription (0.1.0 + `57fe6d9`/`8fb9f66`/`0eb0d1e` updates):** Cohere Nano **163.0×** vs 108.9× (+50%), Parakeet Unified **109.6×** vs 80.2× (+37%), Whisper base auto **104.8×** vs 76.6× (+37%), Cohere 2.0 **54.1×** vs 38.9× (+39%), and identical text across [41,260 public recordings](bench/results/README.md#public-accuracy).
- **Linux NVIDIA L4 (source build):** 175/175 Blood unit tests, `abi/tests/context.c`, Linux ABI + C/Python swap checks (macOS app checks excluded), and TDT/Unified/Qwen/Whisper parity passed on CUDA. See [bench/cuda/README.md](bench/cuda/README.md) and [bench/results/README.md](bench/results/README.md) for test conditions and full M4 Pro tables.

## Library compatibility

The library exports all 171 functions of the v0.6.0 C ABI and passes the C ABI tests across macOS (`staticlib` + `cdylib`), Linux (`staticlib` + `cdylib` + `context.c`), and Windows (`cdylib`, shipping `transcribe.dll`, `transcribe_runtime.dll`, and `transcribe.lib`).

Swap/rollback client checks (0.1.0 baseline: 99 launches across 33 [C, Python](bench/tools/compatibility/swap/README.md), [TypeScript, Rust, and Swift](bench/tools/compatibility/bindings/README.md) cases) and Linux L4 ABI + C/Python swap checks pass.

## Verify this build

Each full archive contains the CLI, shared library, and transcribe.cpp v0.6.0 C headers (`transcribe.blood-macos-arm64.tar.gz`, `transcribe.blood-linux-x86_64.tar.gz`, `transcribe.blood-windows-x86_64.zip`). [Verify the archive and extracted files](packaging/INSTALL.md#verify-and-unpack) with `SHA256SUMS` or the per-archive `.sha256` file. See `provenance/inputs.txt` in the archive for the engine revision and toolchain used to build it.

The macOS release build is checked against an [offline rebuild](packaging/README.md) that must match both binaries byte for byte. On Windows, Blood 0.0.28’s `PoolTasks` scheduler inherits `WS2_32.dll` loopback-waker imports in `transcribe.exe` and `transcribe_runtime.dll` despite zero `.Net` capabilities (`transcribe.dll` has zero network imports, and all three binaries have zero HTTP/DNS imports).
