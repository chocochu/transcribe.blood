# Contributing to transcribe.blood

Keep pull requests small and focused on one change.

## Areas where help is welcome

- **Apple Silicon coverage:** testing builds, Metal kernels, and timings on M1, M2, M3, and M5 Macs.
- **Models & quantizations:** additional speech architectures (for example Moonshine, SenseVoice, or larger Whisper variants) and more GGUF weight formats.
- **Live dictation & VAD:** microphone capture integrations, streaming accuracy, and Silero VAD edge cases.
- **C ABI compatibility:** testing more `transcribe.cpp` v0.6.0 clients across C, Python, Swift, TypeScript, and Rust.
- **Additional backends:** CUDA, Vulkan, or CPU inference paths validated against the frozen reference outputs.

## Before opening a PR

1. Build and run unit tests with Blood `0.0.28`:

   ```sh
   blood pkg fetch
   blood --frozen build asr.main --release -o ./transcribe
   blood --frozen test src cmd native/weights native/silero native/tiny
   ```

2. Verify correctness before optimizing. Any model, kernel, or decoding change must preserve output parity against `transcribe.cpp` v0.6.0 (or document and justify any intentional difference). Run `python3 -B bench/parity.py` and see [bench/README.md](bench/README.md).
3. Include your hardware (chip, RAM, macOS version), Blood version, exact commands run, and any checks you could not run.

## Performance PRs

For speedups, compare against your starting build with [bench/throughput.py](bench/README.md) and `bench/latency.py`. Report before-and-after measurements on the same machine, the exact command and checkpoint used, and any memory, latency-percentile, or accuracy tradeoff. See [docs/OPTIMIZATIONS.md](docs/OPTIMIZATIONS.md) for the measurement methodology and existing optimizations.
