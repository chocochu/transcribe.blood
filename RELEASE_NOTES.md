# transcribe.blood 0.4.1

**Apps that use the C library can now show live text with Qwen3-ASR and TinyASR.** In 0.4.0, only Parakeet Unified could.

## What changed

- **Qwen3-ASR and TinyASR** work with the same `transcribe_stream_*` calls as Parakeet Unified, including from the transcribe.cpp Python package. TinyASR runs on the CPU, so this also brings live text to machines without a GPU.
- **Each update separates finished text from text that can still change**, so an app can show the rest in gray. TinyASR finishes a sentence at a time, Qwen a few words at a time.
- **Long TinyASR dictations use a steady amount of memory**, in Blood sessions too. The decoder used to keep the whole recording, about 230 MB an hour.

In a 40-second dictation on an Apple M4 Pro:

| | TinyASR | Qwen3-ASR |
| --- | --- | --- |
| First words after recording starts | 1.1 s | 0.4 s |
| Longest wait in one audio call | 0.09 s | 0.54 s |
| Final text after stopping | 0.03 s | 0.55 s |

[Show live text in an app](docs/LIVE_TEXT.md) · [Install or verify a download](packaging/INSTALL.md) · [Choose a model](README.md#supported-models)

## Upgrading from 0.4.0

- **Apps can switch to live text on their own.** `supports_streaming` is now true for Qwen and TinyASR, so an app that checks it may start streaming with them. Audio calls wait for the model, so make them on a background thread.
- **Save the full text at the end.** Qwen rereads the recording and can correct a word or a comma it already marked as finished. `transcribe_full_text` has the corrections.
- **Live Qwen and TinyASR text has no timestamps.** TinyASR still returns word times for files.
- **`transcribe_detected_language` is now empty for TinyASR**, also for files. It used to repeat the language the app had set.

File transcripts, Parakeet Unified streaming and the CLI work as they did in 0.4.0. The [C library](README.md#use-an-existing-transcribecpp-client) still exports all 171 symbols of the transcribe.cpp v0.6.0 ABI.

## Platforms and downloads

Apple Silicon Macs use Metal on macOS 15 or later. Linux x86-64 supports NVIDIA GPUs with compute capability 7.5 or later. TinyASR and Silero VAD run on CPU on macOS, Linux and Windows x86-64.

The CLI reads a 16 kHz mono WAV and downloads the selected model on first use. Your audio stays on your machine. See the [MIT license](LICENSE) and [third-party notices](THIRD_PARTY.md) for the software. Model weights have separate terms.

Each full package includes the CLI, C library, headers and build details in `provenance/inputs.txt`. [Verify and unpack the archive](packaging/INSTALL.md#verify-and-unpack) using the release checksums.
