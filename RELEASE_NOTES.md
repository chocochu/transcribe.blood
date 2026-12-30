# transcribe.blood v0.1 · developer preview

Run speech recognition locally on Apple Silicon using Blood and Metal. [Build from source](README.md#transcribe-a-wav) on macOS 15 or later, choose a [Q8_0 GGUF](README.md#supported-models) and supply 16 kHz mono audio.

- Start with Parakeet Unified EN for English dictation or multilingual Qwen3-ASR 1.7B for automatic language detection.
- Transcribe files with the verified Q8_0 checkpoints (Qwen3-ASR 1.7B / 0.6B, Parakeet Unified EN 0.6B, Parakeet TDT v3, Whisper base). The source build also accepts additional Whisper (`tiny` through `large-v3-turbo`, including `.en`) and Parakeet RNN-T/TDT variants (`tdt-0.6b-v2`, `tdt-1.1b`, `rnnt-0.6b`, `rnnt-1.1b`) in `Q8_0`/`F16`/`F32`, though parity and benchmarks cover the verified checkpoints. Use `--live` with Qwen or Unified to replay a file at speaking speed.
- Add [Silero VAD](native/silero/README.md) to a live session to skip recordings without detected speech. This optional CPU filter can miss quiet or very short replies.
- [Add live transcription](README.md#live-transcription) to a Blood app. Partial results can change as more audio arrives. Qwen can reuse a result that covers every sample. Unified can finish the stream or transcribe the full recording again.
- [Switch a compatible v0.6.0 app and roll back](README.md#use-an-existing-transcribecpp-client) without replacing the original installation. Static clients need rebuilding. Only Unified streams through the C API.

## Before you try it

The code is [MIT licensed](LICENSE). See the [third-party notices](THIRD_PARTY.md) and check each model’s terms separately. Inference requires Metal. The CLI reads a WAV file and never opens the microphone. Speaker diarization is unsupported. [Silence can produce text](bench/results/accuracy.md#silence-and-short-replies).

## What we measured

[Benchmarks](bench/results/README.md) separate live dictation latency from file transcription speed. They use the local `c81a4de` build, which predates the optional Silero filter. The multilingual base model and Koelony HK fine-tune have separate results.

On [35 English clips](bench/m4/README.md#multilingual-qwen3-asr) with automatic language detection, base Qwen3-ASR took a median 93 ms from simulated key release to final text in Blood and 350 ms in C++. Blood finished first in all 70 pairs with identical final text and language IDs.

On 18 longer English excerpts, Blood returned the final transcript a median 293 ms after the last audio sample, compared with 1,265 ms in C++. Giving each engine the same complete files up front yielded 27.9× and 24.2× real time, respectively.

In a separate test with Parakeet Unified and Qwen HK, Blood matched transcribe.cpp’s text on all [41,260 recordings across eight public collections](bench/results/README.md#public-accuracy). Both engines made the same errors against the reference transcripts, including 1.62% word error with Parakeet Unified on LibriSpeech test-clean and 3.84% character error with Koelony HK on the labeled Common Voice Cantonese subset.

## Local package tested at `c81a4de`

The test archive includes the CLI, `libtranscribe.dylib` and transcribe.cpp v0.6.0 C headers. There’s no public binary download. The binaries carry ad hoc signatures only, without Developer ID or notarization. We tested a clean directory on the development M4 Pro. Installation on a second Mac remains untested.

All 99 launches across 33 [C and Python](bench/swap/README.md) and [TypeScript, Rust and Swift](bench/bindings/README.md) cases loaded the intended library, including rollback. The upstream Python suite had 187 passes, 47 skips and 25 failures on unsupported backends or models. Five model-free binding tests required a CPU backend. Three separate Node startup tests expected a CPU device or a log message this build omits.

[Check the archive and extracted files](packaging/INSTALL.md#verify-and-unpack) before running them. The archive’s `provenance/inputs.txt` identifies the engine and toolchain. An offline rebuild reproduced both binaries byte for byte.

| Item | Identifier |
| --- | --- |
| Engine commit | `c81a4dee589f5aa67e94545d27c599652fca0be2` |
| `transcribe.blood-macos-arm64.tar.gz` SHA-256 | `665487fad12bdefcf8006c4ce0a962db9002e113c6d8407769f36dce9c7f5268` |
