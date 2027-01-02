<h1 align="center">
  <img src="assets/readme/hero.webp" width="100%" alt="transcribe.blood — Speech to text, on your machine. Blood, Metal, CUDA, CPU.">
</h1>

<div align="center">

**Local speech-to-text rebuilt from scratch in [Blood `0.0.28`](https://blood-lang.org/) — Metal on Apple Silicon, CUDA on Linux, and CPU models on macOS, Linux & Windows**

Live dictation and file transcription · transcribe.cpp v0.6.0 C API · Offline inference

<p>
  <a href="https://github.com/chocochu/transcribe.blood/stargazers"><img src="https://img.shields.io/github/stars/chocochu/transcribe.blood?style=flat-square&color=E81728" alt="GitHub stars"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License"></a>
</p>

<p>
  <a href="https://transcribe-blood.chocology.dev"><b>Website</b></a> ·
  <a href="#transcribe-a-wav"><b>Quick Start</b></a> ·
  <a href="#benchmarks-on-an-m4-pro"><b>Benchmarks</b></a> ·
  <a href="#supported-models"><b>Models</b></a> ·
  <a href="#use-an-existing-transcribecpp-client"><b>C Library</b></a> ·
  <a href="#offline-inference"><b>Offline Inference</b></a> ·
  <a href="RELEASE_NOTES.md"><b>Release Notes</b></a> ·
  <a href="CONTRIBUTING.md"><b>Contribute</b></a>
</p>

<p>
  <a href="https://github.com/chocochu/transcribe.blood/releases/tag/v0.4.0"><b>transcribe.blood v0.4.0</b></a> · Apple Silicon macOS 15+ (Metal), Linux x86-64 (NVIDIA CUDA &amp; CPU), Windows x86-64 (CPU) · PRs welcome for <b>M1–M5 testing</b>, <b>new model families</b>, <b>quantizations</b>, and <b>Vulkan</b>.
</p>

</div>

---

| | `transcribe.blood` |
| --- | --- |
| **Models** | 60 catalog models across **Qwen3-ASR**, **Parakeet**, **Whisper**, **Cohere Transcribe 2**, **TinyASR** (73 languages on CPU), and **Silero VAD** — unmodified `transcribe.cpp` GGUFs & TinyASR packs (no `ggml`, no `transcribe.cpp`, no Python) |
| **C ABI** | Drop-in `transcribe.cpp` v0.6.0 (`171` exported symbols) for C, Python, Swift, TypeScript, and Rust apps |
| **Parity** | In v0.4.0, `--parity` reproduced the earlier text in [41 file tests and 138 TinyASR live sessions](bench/results/0.4.0.md#reproduce) |
| **Offline seal** | Engine declares only `.Scheduler` and `libtranscribe.dylib` declares only `.Env`, `.Fs`, `.Scheduler`, `.Random` (zero `.Net`, zero `.Process`); **0 network symbols** verified by [check_seal.sh](packaging/check_seal.sh) |
| **[Speed on M4 Pro](#benchmarks-on-an-m4-pro)** | Fastest in **all 48** v0.4.0 file benchmarks. Whisper `base.en` transcribed **23 min 52 s in 1.58 s** (905× real time); Qwen3-ASR 1.7B live dictation waited **70 ms** vs. 350 ms in C++ (5.0× faster). |

## Transcribe a WAV

Start with a **16 kHz mono WAV** on Apple Silicon (macOS 15+, Metal 3.2), Linux `x86_64` (NVIDIA CUDA compute capability 7.5+ or CPU), or Windows `x86_64` (CPU: TinyASR & Silero VAD).

On macOS or Linux, install the CLI with curl.

```sh
curl -fsSL https://transcribe-blood.chocology.dev/install.sh | sh
```

The [installer](site/public/install.sh) verifies the archive’s SHA-256 checksum and installs `transcribe` in `~/.local/bin`. If it prints a `PATH` command, run it in your shell. You can also [pin a version or choose a directory](packaging/INSTALL.md#install-the-cli).

Or install the same CLI with [Homebrew](https://brew.sh/).

```sh
brew install chocochu/tap/transcribe-blood
```

On Windows (`x86_64`), download the [v0.4.0 CLI ZIP](https://github.com/chocochu/transcribe.blood/releases/download/v0.4.0/transcribe-blood-0.4.0-x86_64-windows.zip) or install with [Scoop](https://scoop.sh/).

```powershell
scoop bucket add transcribe-blood https://github.com/chocochu/transcribe.blood
scoop install transcribe-blood
```

Transcribe an English recording (use `tinyasr-en-es-it-pt -l en` on CPU-only Linux or Windows):

```sh
transcribe -m parakeet recording.wav
```

The first run downloads the selected model from Hugging Face and verifies its SHA-256 checksum. TinyASR also downloads Silero VAD (1 MB) to find pauses. Later runs work offline. Your audio stays on your machine.

| Choose a model | Command | Download |
| --- | --- | ---: |
| English (files + live) · [Parakeet Unified EN][unified] | `transcribe -m parakeet recording.wav` | 731 MB |
| English · Parakeet TDT v2 | `transcribe -m parakeet-tdt-v2 recording.wav` | 730 MB |
| 25 European languages · [Parakeet Ultra][ultra] | `transcribe -m parakeet-ultra recording.wav` | 740 MB |
| 25 European languages · [Parakeet TDT v3][tdt] | `transcribe -m parakeet-tdt recording.wav` | 740 MB |
| Multilingual · [Qwen3-ASR 1.7B][qwen] (or `qwen-06b`, 850 MB) | `transcribe -m qwen recording.wav` | 2.19 GB |
| Cantonese and English · [Koelony HK v2.1][qwen-hk] | `transcribe -m qwen-hk -l yue recording.wav` | 2.19 GB |
| Whisper · [base][whisper] (`tiny`–`large-v3-turbo` + `-en`) | `transcribe -m whisper-base-en recording.wav` | 46 MB–1.67 GB |
| 14 languages, fast · [Cohere Transcribe 2 Nano][cohere-nano] | `transcribe -m cohere-nano recording.wav` | 528 MB |
| 14 languages · [Cohere Transcribe 2][cohere] | `transcribe -m cohere recording.wav` | 2.35 GB |
| Smallest, on the CPU · [TinyASR][tiny] (73 languages in 38 packs) | `transcribe -m tinyasr-en-es-it-pt -l en recording.wav` | 31–41 MB |

Run `transcribe models list` to see all 60 catalog models (4 Parakeet, 3 Qwen3-ASR, 12 Whisper, 2 Cohere, 38 TinyASR CPU packs covering 73 languages, and Silero VAD), or browse the [model catalog](https://transcribe-blood.chocology.dev/models/), [quick start](https://transcribe-blood.chocology.dev/quick-start/) and [CLI reference](https://transcribe-blood.chocology.dev/cli/).

### Decoding in v0.4.0

**Offline files** use parallel decoding by default with TinyASR on CPU, Parakeet TDT and F16 or Q8_0 Whisper on Apple Silicon. Whisper uses less padding for short files and detects the language once per recording. The file decoders split near pauses, skip steady noise and raise quiet voices.

**Live dictation** uses `--live` to replay the WAV at speaking speed with Parakeet Unified, Qwen or TinyASR. Previews go to `stderr`, final text to `stdout`. TinyASR now keeps completed sentences and prepares the final text during pauses. The CLI never opens the microphone. If [silence produces text](bench/results/accuracy.md#silence-and-short-replies), try `--live --vad vad.gguf` with [Silero VAD](native/silero/README.md).

**Compatibility.** The faster defaults can change words and punctuation. Use `--parity` to keep the earlier file decoder, including Ultra’s neural speech detector, or `--live --parity` for the earlier TinyASR previews and final. In Blood, use `model.session(.None, true)` for either mode. The C API keeps its existing behavior.

<p align="center">
  <img src="assets/readme/live.webp" width="100%" alt="Live dictation on Apple M4 Pro (v0.4.0, Qwen3-ASR 1.7B): 70 ms median wait from last audio sample to final text vs. 350 ms in transcribe.cpp (5.0× faster, identical transcripts).">
  <br><sub>Measured with v0.4.0 on Apple M4 Pro (Qwen3-ASR 1.7B, 35 English clips, identical 2.25% WER).</sub>
</p>

### Manage models

- `transcribe models list` shows sizes, download status and the cache directory.
- `transcribe models pull qwen` downloads Qwen ahead of time and prints its path.
- `transcribe models remove qwen` frees the space used by that cached model.

To skip downloads entirely, pass a [compatible model file](#supported-models) directly, e.g. `transcribe -m ./model.gguf recording.wav`. A TinyASR pack needs `silero-vad.gguf` in the same folder. An existing local file takes precedence over a model name.

### Build from source

For the C library, [build the dylib](#use-an-existing-transcribecpp-client) or [unpack the full archive](packaging/INSTALL.md#verify-and-unpack).

Use Git, Apple Clang (with `#embed` for Metal) on macOS or Clang 18+ on Linux/Windows (`abi/build.py` compiles the C wrapper with `-std=gnu23`), and [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28). From the project directory, use `./transcribe` (or `.\transcribe.exe` on Windows) in place of `transcribe` in the examples above. For **Linux with an NVIDIA GPU** (compute capability 7.5+: Turing/T4, Ampere, Ada/L4, Hopper, Blackwell), build the embedded CUDA kernels (`bash native/compute/cuda/build.sh` with `nvcc 12.9+`, embedded via `.incbin`) first — see [bench/cuda/README.md](bench/cuda/README.md). On **Linux without a GPU and Windows**, CPU models (TinyASR and Silero VAD) build and run without any GPU SDK.

```sh
# 1. Install Blood 0.0.28 (skip if installed; on Windows, use the blood-0.0.28-windows-x86_64.zip release)
curl -fsSL https://github.com/anomalyco/blood/raw/v0.0.28/tools/install/install.sh -o install.sh
sh install.sh --version 0.0.28 && rm install.sh
export PATH="$HOME/.blood/bin:$PATH"

# 2. Clone & build (on Windows: blood --frozen build asr.main --release -o transcribe.exe)
git clone --branch v0.4.0 https://github.com/chocochu/transcribe.blood && cd transcribe.blood
blood pkg fetch
blood --frozen build asr.main --release -o ./transcribe

# 3a. macOS demo (convert MP3 to 16 kHz mono WAV with afconvert, run Parakeet on Metal)
afconvert -f WAVE -d LEI16@16000 -c 1 site/public/voices/english.mp3 english.wav
./transcribe -m parakeet english.wav
./transcribe -m parakeet --live english.wav

# 3b. Linux / Windows CPU demo (convert with ffmpeg, run TinyASR on CPU; Linux CUDA can also run -m parakeet)
ffmpeg -i site/public/voices/english.mp3 -ar 16000 -ac 1 -c:a pcm_s16le english.wav
./transcribe -m tinyasr-en-es-it-pt -l en english.wav
```

## Benchmarks on an M4 Pro

**Fastest in all 48 v0.4.0 file speed comparisons** across all five model families on a 48 GB Apple M4 Pro. With Whisper `base.en`, [transcribe.blood v0.4.0](https://github.com/chocochu/transcribe.blood/tree/fe13e85f10c85d63fd940b57ce1c0414ab4c0e21) took **20.7% less time than blood-stt v0.1.0** (1.58 s vs. 1.99 s, 905× real time) and made one more word error (110 vs. 109 in 4,010 words).

[![Apple M4 Pro · transcribe.blood v0.4.0: 905× real-time Whisper base.en, 70 ms Qwen3-ASR live wait (5.0× faster than transcribe.cpp), and fastest in all 48 file benchmarks across all 5 model families.](assets/readme/benchmarks.webp)](https://transcribe-blood.chocology.dev/benchmarks/)

[Benchmark overview](https://transcribe-blood.chocology.dev/benchmarks/) · [Interactive engine comparison](https://transcribe-blood.chocology.dev/benchmarks/compare/) · [v0.3.0 → v0.4.0](https://transcribe-blood.chocology.dev/benchmarks/0.4.0/) ([report](bench/results/0.4.0.md)) · [All modes and test methods](bench/results/offline-sprint.md)

### English files

Each cell shows **median time · word error rate** for the same three [LibriSpeech](https://www.openslr.org/12/) files (23 min 52 s, 4,010 words). Lower is better for time, WER and memory. We timed each CLI from launch to exit on one 48 GB M4 Pro, including model loading, using engine commit `fe13e85`.

[![Whisper base.en on Apple M4 Pro. transcribe.blood v0.4.0 ran at 905× real time, blood-stt v0.1.0 at 718×, whisper.blood v2 at 617×, whisper.cpp v1.9.6 at 236× and transcribe.cpp v0.6.0 at 148×.](site/public/benchmarks/whisper-base-en.png)](bench/results/offline-sprint.md#file-speed)

| Fastest tested mode | Whisper `base.en` | `base.en` peak RAM | Whisper `small.en` | TinyASR (CPU) |
| --- | ---: | ---: | ---: | ---: |
| **transcribe.blood v0.4.0** | **1.58 s** · 2.74% | 378 MiB | **4.77 s** · 1.60% | **3.62 s** · 3.72% |
| [blood-stt v0.1.0](https://github.com/forktheseguys/blood-stt/tree/932a5d53b619edc09993bd147e1174ee33981d34) | 1.99 s · 2.72% | 581 MiB | 5.68 s · 2.00% | 6.69 s · 3.77% |
| [whisper.blood v2](https://github.com/Heman10x-NGU/whisper.blood/tree/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3) `--chunks` | 2.32 s · 2.72% | 770 MiB | 7.90 s · 1.80% | — |
| [whisper.cpp v1.9.6](https://github.com/ggml-org/whisper.cpp/tree/96ec4d9823e9d0211944172da35f9f29134af990) `-p 4` | 6.07 s · 4.19% | 545 MiB | 16.63 s · 2.59% | — |
| [transcribe.cpp v0.6.0](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) | 9.68 s · 3.19% | **258 MiB** | 20.84 s · 1.90% | — |

Whisper used stock F16 on Metal and TinyASR used `en-es-it-pt` on CPU. A dash means the engine lacks that model. We ran five rounds for `base.en` and three for each other model. [File timings and error counts](bench/results/files-0.4.0.tsv)

The links pin the tested code. blood-stt `932a5d5` has the same engine as v0.1.0. whisper.blood calls `9d2bb14` **v2** in its README and has no release tag.

### Live dictation

**Qwen3-ASR and Parakeet Unified** (Metal, Q8_0 weights in memory, median / p95 wait from last audio sample to final text; single v0.4.0 pass at `61c7af9` against saved `transcribe.cpp v0.6.0` runs):

| Workload (median / p95 wait) | transcribe.blood v0.4.0 | transcribe.cpp v0.6.0 | Speedup | Error rate |
| --- | ---: | ---: | ---: | ---: |
| Qwen3-ASR 1.7B · 35 English clips (auto) | **70 / 136 ms** | 350 / 1,136 ms | **5.0×** · p95 −88% | 2.25% WER (identical) |
| Qwen3-ASR 1.7B · 33 unseen speakers (`test-other`) | **87 / 127 ms** | 354 / 724 ms | **4.1×** · p95 −82% | 2.65% WER (identical) |
| Qwen3-ASR 1.7B · 18 earnings-call excerpts (12–30 s) | **259 / 459 ms** | 1,265 / 2,190 ms | **4.9×** · p95 −79% | 7.06% WER (identical) |
| Qwen3-ASR 1.7B Koelony HK · 69 Cantonese–English clips | **76 / 125 ms** | 234 / 505 ms | **3.1×** · p95 −75% | 4.85% MER (identical) |
| Parakeet Unified EN 0.6B · 35 English clips | **50 / 87 ms** | 62 / 147 ms | **1.2×** · p95 −41% | 1.58% WER |

**TinyASR on CPU** (12 French [FLEURS](https://huggingface.co/datasets/google/fleurs) clips replayed at speaking speed with `fr-de`, plus four clips cut at the last audible frame to measure immediate release, three rounds each):

| Median result | transcribe.blood v0.4.0 | blood-stt v0.1.0 |
| --- | ---: | ---: |
| Wait at the last sound · 4 clips | **43.0 ms** | 102.8 ms |
| Wait with natural trailing silence · 12 clips | 1.23 ms | 1.07 ms |
| Preview edits per 100 characters | **2.09** | 3.18 |
| Final word error rate | **8.82%** | 9.63% |

The 0.16 ms gap after silence was smaller than the 1 ms clock interval. The faster defaults can change words and use more memory. See the [accuracy and memory trade-offs](bench/results/0.4.0.md#accuracy) or [download all 900 release timings](bench/results/live-0.4.0.tsv).

### Across model families (loaded model, Metal)

| Model · recordings | transcribe.blood v0.4.0 | Fastest rival | Error rate |
| --- | ---: | ---: | ---: |
| Cohere Transcribe 2 Nano · 55 English [FLEURS](https://huggingface.co/datasets/google/fleurs) clips | **230.2×** | 138.7× (`transcribe.cpp`) | 3.80% WER (identical) |
| Parakeet TDT v2 · 55 English FLEURS clips | **215.9×** | 165.9× (`blood-stt`) | **3.39% WER** (lowest across all families) |
| Parakeet Unified EN 0.6B · [2,620 LibriSpeech `test-clean` files](https://www.openslr.org/12/) | **142.9×** | 117.3× (`transcribe.cpp`) | 1.62% WER (identical) |
| Qwen3-ASR 1.7B Koelony HK · [17,400 Common Voice Cantonese files](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2) | **27.6×** | 22.9× (`transcribe.cpp`) | 3.84% CER (identical) |

Speed is relative to real time. Cohere 2 Nano ran at 202×–230× across English, French and Spanish with identical WER to `transcribe.cpp`. **Tradeoffs:** `whisper.cpp` and `transcribe.cpp` had lower WER on whispered speech (English Whisper) and `whisper-large-v3-turbo` (EN/FR/ES), and `transcribe.cpp` used less memory on long files because parallel decoding trades RAM for speed. [All 18 Qwen & Unified comparisons](bench/results/README.md#qwen3-asr-and-parakeet-unified) · [Cohere](https://transcribe-blood.chocology.dev/benchmarks/cohere/) · [Parakeet](https://transcribe-blood.chocology.dev/benchmarks/parakeet/) · [Qwen3-ASR](https://transcribe-blood.chocology.dev/benchmarks/qwen/) · [Whisper](https://transcribe-blood.chocology.dev/benchmarks/whisper/) · [TinyASR](https://transcribe-blood.chocology.dev/benchmarks/tinyasr/)

<details>
<summary>v0.3.0 → v0.4.0 upgrade chart, binary sizes and archived v0.1.0 baseline</summary>

[![On three LibriSpeech files, transcribe.blood v0.4.0 ran 4.35× as fast as v0.3.0 with Whisper base.en, 3.83× with small.en and 3.70× with TinyASR.](site/public/benchmarks/upgrade-0.4.0.png)](https://transcribe-blood.chocology.dev/benchmarks/0.4.0/)

### Binary sizes (Apple Silicon)

On Apple Silicon, the v0.4.0 standalone CLI is **2.33 MB** (`2,329,603` B, excluding weights) and links only to Apple system frameworks. For full package and C library comparisons against `transcribe.cpp v0.6.0` (which bundles `ggml` for additional model families and backends), our measured v0.1.0 baseline was:

| Apple Silicon (excluding weights) | transcribe.blood | transcribe.cpp v0.6.0 | vs. C++ |
| --- | ---: | ---: | ---: |
| CLI from source (v0.4.0) | **2.33 MB** (`2,329,603` B · 1 binary) | 10.67 MB (`10,674,104` B · CLI + 5 dylibs) | **−78.2%** |
| C library from source (v0.1.0 baseline) | **1.16 MB** (`1,164,376` B · 1 file) | 10.51 MB (`10,509,448` B · 5 dylibs) | **−88.9%** |
| Download `.tar.gz` (v0.1.0 Homebrew CLI) | **[799 KB](https://github.com/chocochu/homebrew-tap/releases/tag/transcribe-blood-0.1.0)** (`798,544` B) | [2.82 MB](https://github.com/handy-computer/transcribe.cpp/releases/tag/v0.6.0) (`2,823,711` B · Metal libs) | **−71.7%** |

For earlier v0.1.0–v0.3.0 paired runs (including full Cohere Transcribe 2.0 at 54.1× vs. 38.9× and 172 paired Qwen / 105 paired Parakeet transcript-agreement checks), see [bench/results/README.md](bench/results/README.md#earlier-benchmarks) and [bench/results/readme-comparison-0.3.0.md](bench/results/readme-comparison-0.3.0.md).

</details>

## Supported models

Unmodified `transcribe.cpp` GGUF files (`Q8_0`, `F16`, or `F32`; Silero VAD uses `F32`) and TinyASR packs (`.tzf`, `.tzf.gz`).

| Family | Tested checkpoints | Additional supported variants | Capabilities | Docs |
| --- | --- | --- | --- | --- |
| **Qwen3-ASR** | [`qwen3-asr-1.7b`][qwen] (base & [Koelony HK][qwen-hk]), `qwen3-asr-0.6b` | Compatible fine-tunes (`Q8_0`/`F16`/`F32`) | live dictation (400 ms), auto lang ID, offline | [parity/qwen](bench/tools/parity/qwen/README.md) · [latency/dictation](bench/tools/latency/dictation/README.md) |
| **Parakeet** | [`unified-en-0.6b`][unified], `tdt-0.6b-v2`, [`tdt-0.6b-v3`][tdt], [`tdt-0.6b-ultra`][ultra] | `tdt-1.1b`, `rnnt-0.6b`, `rnnt-1.1b` (`Q8_0`/`F16`/`F32`) | buffered streaming (`unified`), token timestamps (C API), long files split at pauses (`ultra`), offline | [parity/unified](bench/tools/parity/unified/README.md) · [parity/tdt](bench/tools/parity/tdt/README.md) |
| **Whisper** | [`whisper-base`][whisper], `base.en`, `small`, `small.en`, `medium`, `large-v3-turbo` | `tiny`, `tiny.en`, `medium.en`, `large`, `large-v2`, `large-v3` | segment timestamps (C API), auto lang ID, multi-window offline | [parity/whisper](bench/tools/parity/whisper/README.md) |
| **Cohere Transcribe 2** | [`nano`][cohere-nano], [`cohere-transcribe-2.0`][cohere] | `F16`/`F32` | 14 languages, segment timestamps (C API), long files split at quiet moments, offline | [native/cohere](native/cohere/README.md) |
| **TinyASR** | [`yue`][tiny], [`en-ru-uk`][tiny], [`en-es-it-pt`][tiny], [`fr-de`][tiny] *(CPU)* | The other packs of the same collection | live dictation, word timestamps (C API), files split at pauses, explicit language for multilingual packs | [native/tiny](native/tiny/README.md) |
| **Silero VAD** | [`silero-vad-v6.2`][silero] *(`F32`, CPU)* | — | streaming & batch VAD, `--live --vad`, C API | [native/silero](native/silero/README.md) |

[qwen]: https://huggingface.co/handy-computer/Qwen3-ASR-1.7B-gguf/blob/0e0a596e3959c3f3f2ab7d443a5b6f0f4a4bba6f/Qwen3-ASR-1.7B-Q8_0.gguf
[qwen-hk]: https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK-GGUF/blob/13ada9659b14a04e85dd1ac5ec9759f151464019/transcribe-cpp/Qwen3-ASR-1.7B-Cantonese-HK-transcribe-cpp-Q8_0.gguf
[unified]: https://huggingface.co/handy-computer/parakeet-unified-en-0.6b-gguf/blob/843b1b175ace04f5a89d379c79e2518c0d065b25/parakeet-unified-en-0.6b-Q8_0.gguf
[tdt]: https://huggingface.co/handy-computer/parakeet-tdt-0.6b-v3-gguf/blob/d8d8c32cb2017c57e5307767343e97870f8a7f53/parakeet-tdt-0.6b-v3-Q8_0.gguf
[ultra]: https://huggingface.co/handy-computer/parakeet-ultra-gguf/blob/a1539be1b849ea7463b88343e5277b373d0c4ea9/parakeet-ultra-Q8_0.gguf
[whisper]: https://huggingface.co/handy-computer/whisper-base-gguf/blob/42fcd2077de47c36d779309e0e91b76ec620f56d/whisper-base-Q8_0.gguf
[cohere-nano]: https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf/blob/e964315c3683c5c767418452ccce0819f455ac11/cohere-transcribe-2.0-nano-Q8_0.gguf
[cohere]: https://huggingface.co/handy-computer/cohere-transcribe-2.0-gguf/blob/c5ee570b152bafdede71a08da15a10526d889209/cohere-transcribe-2.0-Q8_0.gguf
[tiny]: https://huggingface.co/TelegramMessenger/TinyASR/tree/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models
[silero]: https://huggingface.co/handy-computer/silero-vad-v6.2-gguf/blob/a9b2d61c20ae4ddf3644edb34969e8185a485448/silero-vad-v6.2-F32.gguf

The [benchmarks](bench/results/offline-sprint.md) and [parity tests](bench/README.md) cover specific models and weight formats. The faster defaults can change the text. See [TinyASR behavior](native/tiny/README.md) and [checkpoint validation](native/engine/checkpoint.blood). **Not yet supported:** Parakeet CTC heads, 4/5/6-bit quants, other `transcribe.cpp` families (Moonshine, Canary, the first Cohere Transcribe, SenseVoice, Voxtral, Granite, GigaAM), diarization, standalone lang-ID, and turn detection.

## Use an existing transcribe.cpp client

Exports all 171 symbols of the [v0.6.0 C ABI](bench/tools/compatibility/abi/README.md). Build on macOS, Linux, or Windows with `TRANSCRIBE_INCLUDE` pointing to the [transcribe.cpp v0.6.0 `include/` directory](https://github.com/handy-computer/transcribe.cpp/tree/v0.6.0/include):

```sh
TRANSCRIBE_INCLUDE=/path/to/transcribe.cpp/include python3 -B abi/build.py lib/libtranscribe.dylib
lib="$PWD/lib/libtranscribe.dylib"
```

Pass `.so` on Linux (also creates `libtranscribe.so.0.6`) or `.dll` on Windows (`transcribe.dll` + `transcribe_runtime.dll`). `bash abi/build.sh` delegates to [abi/build.py](abi/build.py).

**Python** (switch for one process; omit `TRANSCRIBE_LIBRARY` to roll back):

```sh
TRANSCRIBE_LIBRARY="$lib" python3 -c 'import transcribe_cpp as t; print(t.library_path())'
TRANSCRIBE_LIBRARY="$lib" python3 app.py
```

| Area | Behavior / limit |
| --- | --- |
| **Compiled apps** | Create `ln -s libtranscribe.dylib lib/libtranscribe.0.6.dylib` and match `@rpath/libtranscribe.0.6.dylib` ([switch & rollback guide](packaging/INSTALL.md#switch-an-existing-v060-app-and-roll-back)); static clients need rebuilding |
| **Bindings tested** | [C & Python](bench/tools/compatibility/swap/README.md), [Swift, TypeScript & Rust](bench/tools/compatibility/bindings/README.md) |
| **Backend & threading** | Metal on Apple Silicon or CUDA on Linux for GPU checkpoints. Silero VAD and TinyASR run on the CPU without a GPU (macOS, Linux, Windows). The C API uses a width of four for TinyASR files. [Live text, the CLI and Blood sessions](native/tiny/README.md) use up to eight per layer. Parakeet's predictor uses available CPU threads. Batches run serially. Qwen rejects `TRANSCRIBE_KV_TYPE_F32`. |
| **Live text** | Parakeet Unified, Qwen and TinyASR through `transcribe_stream_*`. transcribe.cpp streams only Unified of these, so check `supports_streaming` |
| **Timestamps** | Live Qwen and TinyASR text has none. For files: Parakeet token times, TinyASR word times, Whisper & Cohere segment times in C API |

### Show live text

Run this on a background thread. `transcribe_stream_feed` can wait for the model, for up to half a second in a 40-second Qwen dictation on an M4 Pro.

```c
struct transcribe_run_params run;
transcribe_run_params_init(&run);
run.language = "en";  // Required for a TinyASR pack with several languages
transcribe_stream_begin(session, &run, NULL);

while (recording) {
    int n = read_microphone(pcm);  // 16 kHz mono float, 20 ms at a time works well
    struct transcribe_stream_update update;
    transcribe_stream_update_init(&update);
    transcribe_stream_feed(session, pcm, n, &update);
    if (update.result_changed) {
        struct transcribe_stream_text text;
        transcribe_stream_text_init(&text);
        transcribe_stream_get_text(session, &text);
        show(text.committed_text, text.tentative_text);  // Replace the line. Copy the strings first.
    }
}
transcribe_stream_finalize(session, NULL);
save(transcribe_full_text(session));
```

Committed text never changes on screen, so an app can show the tentative rest in gray. TinyASR commits finished sentences. Qwen commits what three previews agree on, but rereads the whole recording each time and can later correct a word or add a comma. Save `transcribe_full_text`, which has the corrections. Previews get further apart in long Qwen recordings.

## Embed in Blood

Add [`src`](src) and [`native`](native) to your [workspace](workspace.blood), depend on `transcribe`, `compute`, and `engine` (`allow_ffi: true` on the latter two and `caps: [.Scheduler]` on `engine`; see [bench/tools/latency/native/package.blood](bench/tools/latency/native/package.blood)). Supply **16 kHz mono `f32`** samples:

```blood
provide { std.sys.Host, std.sys.Threads.Live, compute.Api, std.tasks.PoolTasks, engine.Live } {
    let model = transcribe.Model.open(path)?
    defer transcribe.Model.close(move model)
    let session = model.session()?
    defer transcribe.Session.close(move session)
    let result = session.transcribe(pcm, "auto")?
    std.sys.Stdio.write_out("${result.text}\n")?
}
```

### Live transcription

Call `session.begin("auto", .Live)?` → `session.feed(frame)?` → `session.poll()?` (replace displayed text on each update) → `session.finish(tail)?` (or `request_final(tail)?` + poll for `is_final`; `cancel()`/`reset()` to abort). Keep one open session per model.

| Session mode | During recording | At finish | Min samples |
| --- | --- | --- | --- |
| `.Offline` | Buffers audio | Transcribes full audio once | 320 (Unified) · 201 (Qwen) |
| `.Live` *(Qwen / Unified)* | Periodic / buffered previews | Full-audio pass (Qwen can reuse an exact-match preview) | 320 (Unified) · 201 (Qwen) |
| `.Live` *(TinyASR)* | Updates the open sentence as speech arrives | Uses the last decode if only silence followed, otherwise reads the final words | 1 |
| `.Stream` *(Unified only)* | Streaming decoder previews | Flushes streaming state (punctuation can differ) | 1 |

## Offline inference

The engine and C library use local files. Only the CLI downloads models, on first use of a model name or when you run `models pull`. It uses the system `curl` for downloads and verifies SHA-256 digests in process. `curl` never receives your recording.

| Layer | Blood caps | Compiled symbols (`nm -u`) | Linked libraries (`otool -L`) |
| --- | --- | --- | --- |
| Engine (`src/`, `native/`) | `.Scheduler` for CPU threads (no `.Net`, no `.Process`) | **0** network symbols | Apple system frameworks only |
| C library (`abi/`, `libtranscribe.dylib`) | `.Env`, `.Fs`, `.Scheduler`, `.Random` (no `.Net`, no `.Process`) | **0** network symbols | Apple system frameworks only |
| CLI (`cmd/`, `./transcribe`) | No `.Net`, uses `.Process` for model downloads | **0** network symbols | Apple system frameworks only |

Verify both compiled Mach-O binaries (covering the Objective-C Metal bridge and C ABI wrapper outside Blood’s capability checker):

```sh
bash packaging/check_seal.sh ./transcribe lib/libtranscribe.dylib
```

*(Note: on Windows, Blood `0.0.28`’s `PoolTasks` scheduler currently pulls `WS2_32.dll` loopback-waker imports into `transcribe.exe` and `transcribe_runtime.dll` despite zero `.Net` capabilities; Windows release seal guarantees remain gated on an upstream Blood fix.)*

## Verify and benchmark

Run `python3 -B bench/results/medians.py` (with `--upgrade`, `--whispers`, `--fleurs`, or `--qwen-unified`) and `python3 -B -m unittest discover -s bench/results` to recompute and verify the v0.4.0 tables from saved measurements without a GPU. Use `python3 -B bench/results/summary.py` for the archived v0.1.0 baseline in [bench/results](bench/results/README.md).

| Doc | Covers |
| --- | --- |
| [bench](bench/README.md) · [bench/cuda](bench/cuda/README.md) | How to run each benchmark & Linux NVIDIA CUDA setup, parity and compatibility |
| [bench/results/README.md](bench/results/README.md) · [accuracy.md](bench/results/accuracy.md) | Dictation latency, file speed, 41,260-file public parity, silence & VAD |
| [docs/PLAN.md](docs/PLAN.md) · [docs/OPTIMIZATIONS.md](docs/OPTIMIZATIONS.md) | Architecture roadmap (following [llama.blood](https://github.com/Heman10x-NGU/llama.blood/tree/43d65dd4480de96d230c98014667d6a70b69ea11)) & 33-technique optimization catalog |
| [latency/dictation](bench/tools/latency/dictation/README.md) · [parity/qwen](bench/tools/parity/qwen/README.md) · [parity/unified](bench/tools/parity/unified/README.md) | Qwen verified preview reuse, Qwen3-ASR & Parakeet Unified benchmarks |
| [parity/tdt](bench/tools/parity/tdt/README.md) · [parity/whisper](bench/tools/parity/whisper/README.md) | Parakeet TDT v3 token timing & Whisper multi-window decoding |
| [shared setup](bench/shared/README.md) · [latency/replay](bench/tools/latency/replay/README.md) | Reference setup, corpora, scoring & live replay tests |
| [CONTRIBUTING.md](CONTRIBUTING.md) | PR guidelines, hardware checks & performance PR rules |

## License

[MIT License](LICENSE). `native/tiny` is adapted from Apache-2.0 code. See [THIRD_PARTY.md](THIRD_PARTY.md) and [site/README.md](site/README.md#credits) for third-party notices. Models and datasets retain their own terms.
