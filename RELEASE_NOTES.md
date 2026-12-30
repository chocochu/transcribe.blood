# transcribe.blood 0.2.0 alpha

Run speech recognition locally on an Apple Silicon Mac with macOS 15 or later. [Set up the CLI](README.md#transcribe-a-wav) and give it a 16 kHz mono WAV. It downloads and verifies the model on first use. Your recording stays on your Mac.

- Start with `transcribe -m parakeet recording.wav` for English, `-m qwen` for automatic language detection or `-m qwen-hk -l yue` for Cantonese mixed with English. [Manage downloads](README.md#manage-models) or pass a [local GGUF](README.md#supported-models).
- Use any supported model for files. Add `--live` with Qwen, Parakeet Unified or TinyASR to replay audio at speaking speed. See [tested checkpoints and other supported variants](README.md#supported-models).
- Add [Silero VAD](native/silero/README.md) to a live session to skip recordings without detected speech. This optional CPU filter can miss quiet or very short replies.
- [Add live transcription](README.md#live-transcription) to a Blood app. Partial results can change as more audio arrives. Qwen can reuse a result that covers every sample. Unified can finish the stream or transcribe the full recording again.
- [Switch a compatible v0.6.0 app and roll back](README.md#use-an-existing-transcribecpp-client) without replacing the original installation. Static clients need rebuilding. Only Unified streams through the C API.

## What changed in 0.2.0

Three new model families, all available by name:

- **Cohere Transcribe 2** in 14 languages. `cohere-nano` (528 MB) is the fast one and `cohere` (2.35 GB) the large one. Text and segment times matched transcribe.cpp v0.6.0 in every comparison, and the median English clip finished in about two thirds of the time. Both are poor at Cantonese. [Results](native/cohere/README.md)
- **Parakeet Ultra** in 25 European languages: `parakeet-ultra` (740 MB). Long recordings are split at pauses.
- **TinyASR** on the CPU, with downloads of 33 to 41 MB: `tinyasr-yue`, `tinyasr-en-ru-uk` and `tinyasr-en-es-it-pt`. Name the language with `-l` when a pack has several. A few transcripts differ from the original engine, with about as many errors. English clips and long recordings take longer than in the original. [Results](native/tiny/README.md)

Cohere and Parakeet Ultra transcribe finished recordings only. TinyASR also works with `--live`.

## Before you try it

The code is [MIT licensed](LICENSE). See the [third-party notices](THIRD_PARTY.md) and check each model’s terms separately. The macOS downloads require Metal, although TinyASR runs on the CPU. The CLI reads a WAV file and never opens the microphone. Speaker diarization is unsupported. [Silence can produce text](bench/results/accuracy.md#silence-and-short-replies).

## What we measured

These results are from 0.1.0. We have not rerun these benchmarks for 0.2.0. Parakeet Unified, Parakeet TDT v3 and Whisper large-v3-turbo each gave the same text as transcribe.cpp on 12 recordings. Qwen3-ASR was not rerun on recordings.

With multilingual Qwen3-ASR on an M4 Pro, the median wait from the last audio sample to final text was **93 ms** in transcribe.blood and **350 ms** in transcribe.cpp v0.6.0. Text and language matched in all 70 [short English trials](bench/tools/latency/dictation/README.md#multilingual-qwen3-asr).

With Parakeet Unified and Koelony HK, both engines returned identical text on [41,260 recordings](bench/results/README.md#public-accuracy). See the [benchmark guide](bench/results/README.md) for file speed, errors against human transcripts and test conditions.

## Library compatibility

These client tests used 0.1.0. The 0.2.0 library passes the C ABI tests and exports the same 171 functions.

All 99 launches across 33 [C and Python](bench/tools/compatibility/swap/README.md) and [TypeScript, Rust and Swift](bench/tools/compatibility/bindings/README.md) cases loaded the intended library, including rollback. The upstream Python suite had 187 passes, 47 skips and 25 failures on unsupported backends or models. Five model-free binding tests required a CPU backend. Three separate Node startup tests expected a CPU device or a log message this build omits.

## Verify this build

The full archive contains the CLI, `libtranscribe.dylib` and transcribe.cpp v0.6.0 C headers. [Verify the archive and extracted files](packaging/INSTALL.md#verify-and-unpack) with the checksum supplied alongside your download. See `provenance/inputs.txt` in the archive for the engine and toolchain used to build it.

The release build is checked against an [offline rebuild](packaging/README.md) that must match both binaries byte for byte. Installation on a second Mac remains untested.
