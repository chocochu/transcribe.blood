<div align="center">

<img src="assets/icon.svg" width="64" height="64" alt="transcribe.blood">

# transcribe.blood

**Local speech-to-text on Apple Silicon, rebuilt from scratch in [Blood `0.0.26`](https://blood-lang.org/) and Metal**

Drop-in `transcribe.cpp` v0.6 C library & CLI · **93 ms** live Qwen3-ASR dictation (**73% shorter wait**) · **1.16 MB** dylib (**88.9% smaller**) · Zero `.Net` cap

<p>
  <a href="https://github.com/chocochu/transcribe.blood/stargazers"><img src="https://img.shields.io/github/stars/chocochu/transcribe.blood?style=flat-square&color=E81728" alt="GitHub stars"></a>
  <img src="https://img.shields.io/badge/Blood-0.0.26-E81728?style=flat-square" alt="Blood 0.0.26">
  <img src="https://img.shields.io/badge/Apple_Silicon-Metal_3.2-111111?style=flat-square" alt="Apple Silicon Metal 3.2">
  <img src="https://img.shields.io/badge/Qwen3--ASR-93_ms_(--73%25)-E81728?style=flat-square" alt="Qwen3-ASR 93 ms (-73%)">
  <img src="https://img.shields.io/badge/CLI-1.67_MB-E81728?style=flat-square" alt="1.67 MB CLI">
  <img src="https://img.shields.io/badge/C_ABI-1.16_MB_dylib-111111?style=flat-square" alt="1.16 MB dylib">
  <img src="https://img.shields.io/badge/network-zero_.Net_cap-111111?style=flat-square" alt="Zero network capability">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License"></a>
</p>

<p>
  <a href="#transcribe-a-wav"><b>Quick Start</b></a> ·
  <a href="#benchmarks-on-an-m4-pro"><b>Benchmarks</b></a> ·
  <a href="#supported-models"><b>Models</b></a> ·
  <a href="#use-an-existing-transcribecpp-client"><b>C Library</b></a> ·
  <a href="#zero-network-access"><b>Zero Network</b></a> ·
  <a href="RELEASE_NOTES.md"><b>Release Notes</b></a> ·
  <a href="CONTRIBUTING.md"><b>Contribute</b></a>
</p>

<p>
  <b>v0.1 developer preview</b> · macOS 15+ · PRs welcome for <b>M1–M5 testing</b>, <b>new model families</b>, <b>quantizations</b>, and <b>CUDA/Vulkan</b>.
</p>

</div>

---

| | `transcribe.blood` |
| --- | --- |
| **Models** | Unmodified `transcribe.cpp` GGUFs — **Qwen3-ASR**, **Parakeet**, **Whisper**, and CPU **Silero VAD** (no `ggml`, no `transcribe.cpp`, no Python) |
| **Footprint** | **1.16 MB** `libtranscribe.dylib` (**88.9% / 9.0× smaller**) · **1.67 MB** standalone CLI (**84.4% / 6.4× smaller**), Metal shaders embedded |
| **C ABI** | Drop-in `transcribe.cpp` v0.6.0 (`171` exported symbols) for C, Python, Swift, TypeScript, and Rust apps |
| **Parity** | Identical final transcripts to `transcribe.cpp` v0.6.0 across **41,260 recordings** (8 public datasets) and all paired live trials |
| **Offline seal** | Engine & `libtranscribe.dylib` declare `caps: []` (zero `.Net`, zero `.Process`); **0 network symbols** verified by [check_seal.sh](packaging/check_seal.sh) |
| **vs. [`whisper.blood`](https://github.com/Heman10x-NGU/whisper.blood)** | `whisper.blood` is an English-only offline Whisper CLI (`base.en`/`small.en`); `transcribe.blood` is a multi-architecture engine + `transcribe.cpp` v0.6 C library built for sub-100 ms live dictation |

## Benchmarks on an M4 Pro

Measured on a 48 GB M4 Pro (`c81a4de` vs. `transcribe.cpp` v0.6.0, Q8_0 weights resident in memory, Metal, VAD off).

### Live dictation

| Workload (median / p95 wait after key release or last sample) | transcribe.blood | transcribe.cpp v0.6.0 | Win vs. C++ |
| --- | ---: | ---: | ---: |
| Qwen3-ASR · base · 35 English clips (auto) | **93 / 202 ms** | 350 / 1,136 ms | **73% shorter (3.8×)** · p95 **82% (5.6×)** |
| Qwen3-ASR · base · 33 unseen speakers (`test-other`) | **77 / 129 ms** | 354 / 724 ms | **78% shorter (4.6×)** |
| Qwen3-ASR · base · 18 earnings-call excerpts (12–30 s) | **293 / 601 ms** | 1,265 / 2,190 ms | **77% shorter (4.3×)** |
| Qwen3-ASR · Koelony HK · 69 Cantonese–English clips | **79 / 137 ms** | 234 / 505 ms | **66% shorter (3.0×)** · p95 **73% (3.7×)** |
| Parakeet Unified · 35 English clips | **57 / 100 ms** | 60 / 103 ms | **5% shorter (1.05×)** |

Audio replayed at speaking speed (Qwen previews every 400 ms; first words at 883 ms Blood vs. 904 ms C++ on the 35 English clips). Blood finished first in **172/172** base Qwen pairs with identical final text and language IDs. [Method & raw trials →](bench/m4/README.md#multilingual-qwen3-asr)

### File transcription

| Collection (speed vs. real time, weights & audio in memory) | Files | transcribe.blood | transcribe.cpp | Win vs. C++ | Parity / error rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen HK · Common Voice 16.1 Cantonese | 17,400 | **28.2×** | 22.9× | **23% faster** | identical · 3.84% CER |
| Qwen3-ASR · base · 35 English clips | 35 | **21.2×** | 17.9× | **18% faster** | identical transcripts |
| Parakeet Unified · LibriSpeech `test-clean` | 2,620 | **121.1×** | 117.3× | **3% faster** | identical · 1.62% WER |

On LibriSpeech, C++ was faster on [files ≥ 9 s](bench/results/README.md#librispeech-test-clean). Across [41,260 recordings in 8 public datasets](bench/results/README.md#public-accuracy), both engines produced identical text on every file.

### Binary & runtime footprint

Apple Silicon (`arm64` macOS, Metal shaders embedded, model weights separate):

| Artifact (+ required non-system dylibs) | transcribe.blood | transcribe.cpp v0.6.0 | Win vs. C++ |
| --- | ---: | ---: | ---: |
| C library (`libtranscribe.dylib`) | **1.16 MB** (`1,164,376` B · 1 file) | 10.51 MB (`10,509,448` B · 5 dylibs) | **88.9% smaller (9.0×)** |
| Standalone CLI (`transcribe`) | **1.67 MB** (`1,668,583` B · 1 binary) | 10.67 MB (`10,674,104` B · CLI + 5 dylibs) | **84.4% smaller (6.4×)** |

`transcribe.cpp` ships `libtranscribe` (2.56 MB), `libggml-metal` (6.11 MB), `libggml-cpu` (1.00 MB), `libggml-base` (0.78 MB), `libggml` (0.06 MB), and `transcribe-cli` (0.16 MB) covering 16+ families + `ggml` backends; `transcribe.blood` compiles 4 families + Metal + CPU Silero VAD directly in Blood with zero non-system dylibs.

## Transcribe a WAV

Requires Apple Silicon, macOS 15+ (Metal 3.2), Git, Apple Clang with `#embed`, and [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26).

```sh
# 1. Install Blood 0.0.26 (skip if installed)
curl -fsSL https://github.com/anomalyco/blood/raw/v0.0.26/tools/install/install.sh -o install.sh
sh install.sh --version 0.0.26 && rm install.sh
export PATH="$HOME/.blood/bin:$PATH"

# 2. Clone & build
git clone https://github.com/chocochu/transcribe.blood && cd transcribe.blood
blood pkg fetch
blood --frozen build asr.main --release -o ./transcribe

# 3. Convert the sample clip to 16 kHz mono WAV & run (models download + verify on first use)
afconvert -f WAVE -d LEI16@16000 -c 1 site/public/voices/english.mp3 english.wav
./transcribe -m parakeet english.wav
./transcribe -m parakeet --live english.wav
./transcribe -m qwen --live english.wav        # multilingual auto-detect (-l es, -l fr, etc.)
```

- Output: final text on `stdout`; `--live` prints replaceable previews on `stderr`. The CLI never opens the microphone.
- Offline paths: pass any local `.gguf` to `-m` (`./transcribe models list` shows cached models).
- Silence gating: [silence can produce text](bench/results/accuracy.md#silence-and-short-replies). Add `--live --vad vad.gguf` for optional CPU [Silero VAD](native/silero/README.md).

## Supported models

Unmodified `transcribe.cpp` GGUF files (`Q8_0`, `F16`, or `F32`; Silero VAD uses `F32`).

| Family | Verified & benchmarked (`Q8_0`) | Additional supported variants *(unverified)* | Capabilities | Docs |
| --- | --- | --- | --- | --- |
| **Qwen3-ASR** | [`qwen3-asr-1.7b`][qwen] (base & [Koelony HK][qwen-hk]), `qwen3-asr-0.6b` | Compatible fine-tunes (`Q8_0`/`F16`/`F32`) | live dictation (400 ms), auto lang ID, offline | [bench/m2](bench/m2/README.md) · [bench/m4](bench/m4/README.md) |
| **Parakeet** | [`unified-en-0.6b`][unified], [`tdt-0.6b-v3`][tdt] | `tdt-0.6b-v2`, `tdt-1.1b`, `rnnt-0.6b`, `rnnt-1.1b` (`Q8_0`/`F16`/`F32`) | buffered streaming (`unified`), token timestamps (C API), offline | [bench/m3](bench/m3/README.md) · [bench/tdt](bench/tdt/README.md) |
| **Whisper** | [`whisper-base`][whisper] | `whisper-tiny`, `small`, `medium`, `large`, `large-v2`, `large-v3`, `large-v3-turbo`, `.en` (`Q8_0`/`F16`/`F32`) | segment timestamps (C API), auto lang ID, multi-window offline | [bench/whisper](bench/whisper/README.md) |
| **Silero VAD** | [`silero-vad-v6.2`][silero] *(`F32`, CPU)* | — | streaming & batch VAD, `--live --vad`, C API | [native/silero](native/silero/README.md) |

[qwen]: https://huggingface.co/handy-computer/Qwen3-ASR-1.7B-gguf/blob/0e0a596e3959c3f3f2ab7d443a5b6f0f4a4bba6f/Qwen3-ASR-1.7B-Q8_0.gguf
[qwen-hk]: https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK-GGUF/blob/13ada9659b14a04e85dd1ac5ec9759f151464019/transcribe-cpp/Qwen3-ASR-1.7B-Cantonese-HK-transcribe-cpp-Q8_0.gguf
[unified]: https://huggingface.co/handy-computer/parakeet-unified-en-0.6b-gguf/blob/843b1b175ace04f5a89d379c79e2518c0d065b25/parakeet-unified-en-0.6b-Q8_0.gguf
[tdt]: https://huggingface.co/handy-computer/parakeet-tdt-0.6b-v3-gguf/blob/d8d8c32cb2017c57e5307767343e97870f8a7f53/parakeet-tdt-0.6b-v3-Q8_0.gguf
[whisper]: https://huggingface.co/handy-computer/whisper-base-gguf/blob/42fcd2077de47c36d779309e0e91b76ec620f56d/whisper-base-Q8_0.gguf
[silero]: https://huggingface.co/handy-computer/silero-vad-v6.2-gguf/blob/a9b2d61c20ae4ddf3644edb34969e8185a485448/silero-vad-v6.2-F32.gguf

Parity and benchmark claims apply to the **Verified & benchmarked** checkpoints; additional variants share the same kernels and load-time invariant checks ([checkpoint.blood](native/engine/checkpoint.blood)). **Not yet supported:** Parakeet CTC heads, 4/5/6-bit quants, other `transcribe.cpp` families (Moonshine, Canary, Cohere, SenseVoice, Voxtral, Granite, GigaAM), diarization, standalone lang-ID, and turn detection.

## Use an existing transcribe.cpp client

Exports all 171 symbols of the [v0.6.0 C ABI](bench/abi/README.md). Build with `TRANSCRIBE_INCLUDE` pointing to the [transcribe.cpp v0.6.0 `include/` directory](https://github.com/handy-computer/transcribe.cpp/tree/v0.6.0/include):

```sh
TRANSCRIBE_INCLUDE=/path/to/transcribe.cpp/include bash abi/build.sh lib/libtranscribe.dylib
lib="$PWD/lib/libtranscribe.dylib"
```

**Python** (switch for one process; omit `TRANSCRIBE_LIBRARY` to roll back):

```sh
TRANSCRIBE_LIBRARY="$lib" python3 -c 'import transcribe_cpp as t; print(t.library_path())'
TRANSCRIBE_LIBRARY="$lib" python3 app.py
```

| Area | Behavior / limit |
| --- | --- |
| **Compiled apps** | Create `ln -s libtranscribe.dylib lib/libtranscribe.0.6.dylib` and match `@rpath/libtranscribe.0.6.dylib` ([switch & rollback guide](packaging/INSTALL.md#switch-an-existing-v060-app-and-roll-back)); static clients need rebuilding |
| **Bindings tested** | [C & Python](bench/swap/README.md), [Swift, TypeScript & Rust](bench/bindings/README.md) |
| **Backend & threading** | Metal required; batches run serially; Parakeet predictor uses 1 CPU thread; Qwen rejects `TRANSCRIBE_KV_TYPE_F32` |
| **Streaming & timestamps** | Buffered C API streaming on Unified only; Parakeet token times & Whisper segment times in C API (use `TRANSCRIBE_TIMESTAMPS_NONE` for CLI parity) |

## Embed in Blood

Add [`src`](src) and [`native`](native) to your [workspace](workspace.blood), depend on `transcribe`, `metal`, and `engine` (`allow_ffi: true` on the latter two; see [bench/native/package.blood](bench/native/package.blood)). Supply **16 kHz mono `f32`** samples:

```blood
provide { std.sys.Host, std.sys.Threads.Live, metal.Api, engine.Live } {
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
| `.Live` *(Qwen / Unified)* | Periodic / buffered previews | Full-audio pass (Qwen reuses exact-match preview) | 320 (Unified) · 201 (Qwen) |
| `.Stream` *(Unified only)* | Streaming decoder previews | Flushes streaming state (punctuation can differ) | 1 |

## Zero network access

| Layer | Blood caps | Compiled symbols (`nm -u`) | Linked libraries (`otool -L`) |
| --- | --- | --- | --- |
| Engine & C library (`src/`, `native/`, `abi/`, `libtranscribe.dylib`) | `caps: []` (no `.Net`, no `.Process`) | **0** network symbols | Apple system frameworks only |
| CLI (`cmd/`, `./transcribe`) | No `.Net`; `.Process` only for `curl` on `-m parakeet`/`qwen`/`qwen-hk` | **0** network symbols | Apple system frameworks only |

Verify both compiled Mach-O binaries (covering the Objective-C Metal bridge and C ABI wrapper outside Blood’s capability checker):

```sh
bash packaging/check_seal.sh ./transcribe lib/libtranscribe.dylib
```

## Verify and benchmark

Run `python3 -B bench/results/summary.py` to recompute published tables from saved measurements without a GPU.

| Doc | Covers |
| --- | --- |
| [bench/results/README.md](bench/results/README.md) · [accuracy.md](bench/results/accuracy.md) | Dictation latency, file speed, 41,260-file public parity, silence & VAD |
| [docs/PLAN.md](docs/PLAN.md) · [docs/OPTIMIZATIONS.md](docs/OPTIMIZATIONS.md) | Architecture roadmap (following [llama.blood](https://github.com/Heman10x-NGU/llama.blood/tree/43d65dd4480de96d230c98014667d6a70b69ea11)) & 21-technique optimization catalog |
| [bench/m4](bench/m4/README.md) · [bench/m2](bench/m2/README.md) · [bench/m3](bench/m3/README.md) | Qwen verified preview reuse, Qwen3-ASR & Parakeet Unified benchmarks |
| [bench/tdt](bench/tdt/README.md) · [bench/whisper](bench/whisper/README.md) | Parakeet TDT v3 token timing & Whisper multi-window decoding |
| [bench/phase0](bench/phase0/README.md) · [bench/m1](bench/m1/README.md) | Reference setup, corpora, scoring & live replay tests |
| [CONTRIBUTING.md](CONTRIBUTING.md) | PR guidelines, hardware checks & performance PR rules |

## License

[MIT License](LICENSE). See [THIRD_PARTY.md](THIRD_PARTY.md) and [site/README.md](site/README.md#credits) for third-party notices. Models and datasets retain their own terms.
