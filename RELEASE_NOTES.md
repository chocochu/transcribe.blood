# transcribe.blood 0.4.0

**Whisper `base.en` transcribed 23 min 52 s of English in 1.58 s on an Apple M4 Pro**, down from 6.88 s in 0.3.0. That’s 4.35× as fast, including startup and model loading. It made 18 fewer word errors across the same three files.

## What changed

- **Whisper on Apple Silicon** splits long recordings near pauses and decodes up to 24 windows together. Short files use less padding. Multilingual models detect the language once per recording.
- **TinyASR on CPU** transcribes independent parts of a file in parallel. During live dictation it keeps completed sentences and prepares the final text during pauses. On four French clips cut at the last sound, median wait fell from 101.7 ms to 44.2 ms. On 12 full clips, the first preview appeared 31 ms later and edits per 100 characters fell by 94%.
- **Parakeet TDT** reuses position calculations and prepares the next window while Metal processes the current one.
- **Installation** now takes one command on macOS and Linux. Run it again to update.

```sh
curl -fsSL https://transcribe-blood.chocology.dev/install.sh | sh
```

[Install on Windows or verify a download](packaging/INSTALL.md) · [Transcribe your first WAV](README.md#transcribe-a-wav) · [Choose a model](README.md#supported-models)

## Upgrading from 0.3.0

The CLI and Blood sessions use faster decoding by default for eligible files and TinyASR dictation. Split points, words and punctuation can change. Parallel decoding also uses more memory. On five English files, peak memory for Whisper `base.en` rose from 280 to 373 MiB. Both English Whisper models made more errors on whispered speech.

To keep the previous behavior, use `--parity` for files or `--live --parity` for TinyASR dictation. In Blood, use `model.session(.None, true)`. The [C library](README.md#use-an-existing-transcribecpp-client) keeps the previous decoding behavior and all 171 symbols of the transcribe.cpp v0.6.0 ABI.

[Compare 0.3.0 and 0.4.0](bench/results/0.4.0.md) · [Five-engine benchmarks and methods](bench/results/offline-sprint.md)

## Platforms and downloads

Apple Silicon Macs use Metal on macOS 15 or later. Linux x86-64 supports NVIDIA GPUs with compute capability 7.5 or later. TinyASR and Silero VAD run on CPU on macOS, Linux and Windows x86-64.

The CLI reads a 16 kHz mono WAV and downloads the selected model on first use. Your audio stays on your machine. See the [MIT license](LICENSE) and [third-party notices](THIRD_PARTY.md) for the software. Model weights have separate terms.

Each full package includes the CLI, C library, headers and build details in `provenance/inputs.txt`. [Verify and unpack the archive](packaging/INSTALL.md#verify-and-unpack) using the release checksums.
