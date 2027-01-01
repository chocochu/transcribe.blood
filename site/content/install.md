---
title: Install
description: Install transcribe.blood on a Mac, Linux or Windows, transcribe a first WAV, or switch an app over from transcribe.cpp.
searchTitle: Install | transcribe.blood
icon: download
---

Run transcribe.blood on Apple Silicon (macOS 15+, Metal 3.2), Linux `x86_64` (NVIDIA CUDA 7.5+ or CPU) or Windows `x86_64` (TinyASR and Silero VAD on CPU).It’s [MIT licensed](/licenses/transcribe.blood-LICENSE.txt).

## Get the CLI [#setup]

Choose [Homebrew](https://brew.sh/) or curl on macOS and Linux. On Windows, use WinGet or [Scoop](https://scoop.sh/).

```sh tab="Homebrew" tab-group="install"
brew install chocochu/tap/transcribe-blood
```
```sh tab="curl"
curl -fsSL https://transcribe-blood.chocology.dev/install.sh | sh
```
```sh tab="WinGet"
winget install chocochu.transcribe-blood
```
```sh tab="Scoop"
scoop bucket add transcribe-blood https://github.com/chocochu/transcribe.blood
scoop install transcribe-blood
```

The [curl installer](https://transcribe-blood.chocology.dev/install.sh) verifies the release checksum and installs `transcribe` in `~/.local/bin`. Follow the printed `PATH` instructions if needed. Run it again to update.

The [v0.4.0 release](https://github.com/chocochu/transcribe.blood/releases/tag/v0.4.0) includes full packages for all three platforms and the C SDKs.

:::details[Windows ZIP]{#windows}
Download the [Windows v0.4.0 ZIP](https://github.com/chocochu/transcribe.blood/releases/download/v0.4.0/transcribe-blood-0.4.0-x86_64-windows.zip). The Windows CLI runs TinyASR and Silero VAD on CPU.
:::

:::details[Build from source]{#build}
From the root of the [transcribe.blood v0.4.0 source tree](https://github.com/chocochu/transcribe.blood/tree/v0.4.0), use [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28), Git and Apple Clang on macOS (Clang 18+ on Linux/Windows). For Linux with an NVIDIA GPU (compute capability 7.5+), build the CUDA kernels first ([CUDA guide](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/cuda/README.md)). CPU models (TinyASR and Silero VAD) also build on Linux and Windows (`-o .native/cli/transcribe.exe`) without a GPU SDK. This adds `transcribe` to your current terminal session.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch &&
  mkdir -p .native/cli &&
  blood --frozen build asr.main --release -o .native/cli/transcribe &&
  export PATH="$PWD/.native/cli:$PATH" &&
  transcribe --help
```

:::details[Build the optional dynamic library]{#dylib}
For [app switching](#swap), set `TRANSCRIBE_INCLUDE` to the [transcribe.cpp v0.6.0 `include` directory](https://github.com/handy-computer/transcribe.cpp/tree/v0.6.0/include). Pass `.so` on Linux or `transcribe.dll` on Windows (also writes `transcribe_runtime.dll`) to `abi/build.py`.

```sh
TRANSCRIBE_INCLUDE=/path/to/transcribe.cpp/include python3 -B abi/build.py lib/libtranscribe.dylib &&
  lib="$PWD/lib/libtranscribe.dylib"
```
:::
:::

:::details[Local archive]{#package}
Start beside the archive and its trusted `.sha256` file. This verifies the archive, unpacks a fresh copy and checks its contents.

```sh
archive=transcribe.blood-macos-arm64.tar.gz
shasum -a 256 -c "$archive.sha256" &&
  dest=$(mktemp -d "$HOME/transcribe.XXXXXXXX") &&
  tar -xzf "$archive" -C "$dest" &&
  pkg="$dest/transcribe.blood-macos-arm64" &&
  (cd "$pkg" && shasum -a 256 -c SHA256SUMS) &&
  lib="$pkg/lib/libtranscribe.dylib" &&
  export PATH="$pkg/bin:$PATH" &&
  transcribe --help
```

Stop on any error. Keep the CLI, library, `lib/` links and headers together.

:::warning[Check the source]
Use an archive and checksum from a source you trust.
:::
:::

## Choose a model [#model]

Start with `parakeet` for English (731 MB). Use `qwen` for automatic language detection or `qwen-hk` for Cantonese mixed with English (2.19 GB each). `cohere-nano` is fast in 14 languages (528 MB), and [TinyASR](/cli/#models) is the smallest download (33–41 MB).

The first run downloads your chosen model from Hugging Face and verifies its SHA-256 checksum. Later runs work offline. Your audio stays on your device.

:::details[Manage model downloads]{#downloads}
Check download sizes and see which models are installed.

```sh
transcribe models list
```

To prepare for offline use, download a model ahead of time. This example gets multilingual Qwen (2.19 GB).

```sh
transcribe models pull qwen
```

Models stay in `~/Library/Application Support/transcribe.blood/models` after uninstalling the CLI. To free space, run `transcribe models remove qwen` while the CLI is installed.
:::

:::details[Use your own GGUF]{#local}
Pass a local path instead of a model name to skip the download. Replace `./model.gguf` and `recording.wav` with your files.

```sh
transcribe -m ./model.gguf recording.wav
```
:::

### Compare models [#checkpoints]

Pass the name or a local file path to `-m`. Download TDT and Whisper manually. Each model has its own terms.

| Model<small>Name or path</small> | Dictation<small>Live</small> | Files<small>Recorded</small> |
| --- | --- | --- |
| [Parakeet Unified EN 0.6B](https://huggingface.co/handy-computer/parakeet-unified-en-0.6b-gguf/blob/843b1b175ace04f5a89d379c79e2518c0d065b25/parakeet-unified-en-0.6b-Q8_0.gguf)<small>English</small> `parakeet` | Yes | Yes |
| [Qwen3-ASR 1.7B](https://huggingface.co/handy-computer/Qwen3-ASR-1.7B-gguf/blob/0e0a596e3959c3f3f2ab7d443a5b6f0f4a4bba6f/Qwen3-ASR-1.7B-Q8_0.gguf)<small>Multilingual</small> `qwen` | Yes | Yes |
| [Qwen3-ASR · Koelony HK v2.1](https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK-GGUF/blob/13ada9659b14a04e85dd1ac5ec9759f151464019/transcribe-cpp/Qwen3-ASR-1.7B-Cantonese-HK-transcribe-cpp-Q8_0.gguf)<small>Cantonese + English</small> `qwen-hk` | Yes | Yes |
| [Parakeet Ultra 0.6B](https://huggingface.co/handy-computer/parakeet-ultra-gguf/blob/a1539be1b849ea7463b88343e5277b373d0c4ea9/parakeet-ultra-Q8_0.gguf)<small>25 European languages</small> `parakeet-ultra` | No | Yes |
| [Cohere Transcribe 2 Nano](https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf/blob/e964315c3683c5c767418452ccce0819f455ac11/cohere-transcribe-2.0-nano-Q8_0.gguf)<small>14 languages</small> `cohere-nano` | No | Yes |
| [Cohere Transcribe 2](https://huggingface.co/handy-computer/cohere-transcribe-2.0-gguf/blob/c5ee570b152bafdede71a08da15a10526d889209/cohere-transcribe-2.0-Q8_0.gguf)<small>14 languages</small> `cohere` | No | Yes |
| [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR/tree/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models) on the CPU<small>Cantonese</small> `tinyasr-yue` | Yes | Yes |
| [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR/tree/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models) on the CPU<small>English, Russian, Ukrainian</small> `tinyasr-en-ru-uk` | Yes | Yes |
| [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR/tree/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models) on the CPU<small>English, Spanish, Italian, Portuguese</small> `tinyasr-en-es-it-pt` | Yes | Yes |
| [Parakeet TDT 0.6B v3](https://huggingface.co/handy-computer/parakeet-tdt-0.6b-v3-gguf/blob/d8d8c32cb2017c57e5307767343e97870f8a7f53/parakeet-tdt-0.6b-v3-Q8_0.gguf)<small>Multilingual</small> `./tdt.gguf` | No | Yes |
| [Whisper base](https://huggingface.co/handy-computer/whisper-base-gguf/blob/42fcd2077de47c36d779309e0e91b76ec620f56d/whisper-base-Q8_0.gguf)<small>Multilingual</small> `./whisper.gguf` | No | Yes |

Qwen requests a new preview every 400 ms. Unified uses 160 ms chunks with 160 ms of lookahead. Whisper supports multiple windows. GGUF models above are `Q8_0`. The CLI also accepts additional Whisper (`tiny` through `large-v3-turbo`, including `.en`) and Parakeet RNN-T/TDT variants in `Q8_0`/`F16`/`F32`. See the [Whisper and TinyASR benchmarks](/benchmarks/) and [earlier model tests](/benchmarks/earlier/).

## Transcribe a WAV [#transcribe]

:::steps
### Prepare the file

Use your own 16 kHz mono `english.wav`, or save the [English sample](/voices/english.mp3) as `english.mp3` and convert it.

```sh tab="macOS"
afconvert -f WAVE -d LEI16@16000 -c 1 english.mp3 english.wav
```
```sh tab="FFmpeg"
ffmpeg -i english.mp3 -ar 16000 -ac 1 -c:a pcm_s16le english.wav
```

### Run the model

Parakeet uses Metal or CUDA. Use TinyASR on a CPU.

```sh tab="Parakeet"
transcribe -m parakeet english.wav
```
```sh tab="TinyASR"
transcribe -m tinyasr-en-es-it-pt -l en english.wav
```

With the sample, Parakeet prints the following transcript.

> We’ll be quite comfortable here, I told Conseil.

### Try live dictation

Replay the same audio at speaking speed. The CLI reads the file without opening your microphone.

```sh tab="Parakeet"
transcribe -m parakeet --live english.wav
```
```sh tab="TinyASR"
transcribe -m tinyasr-en-es-it-pt -l en --live english.wav
```

Final text goes to stdout. `--live` also sends partial results to stderr. For the earlier file decoder or TinyASR dictation behavior, add [--parity](/cli/#flags). [What changed in v0.4.0?](/benchmarks/0.4.0/)
:::

### Transcribe with multilingual Qwen3-ASR [#qwen]

The [base model](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) detects the language automatically. To give it a hint, add `-l es` for Spanish or `-l fr` for French.

```sh
transcribe -m qwen english.wav
transcribe -m qwen --live english.wav
```

### Cantonese with English [#cantonese]

Use the [Koelony HK v2.1 fine-tune](https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK-GGUF/blob/13ada9659b14a04e85dd1ac5ec9759f151464019/transcribe-cpp/Qwen3-ASR-1.7B-Cantonese-HK-transcribe-cpp-Q8_0.gguf) for Hong Kong Cantonese mixed with English. Replace `recording.wav` with your 16 kHz mono WAV.

```sh
transcribe -m qwen-hk -l yue recording.wav
```

### Skip silence with Silero [#vad]

Save [Silero v6.2 F32](https://huggingface.co/handy-computer/silero-vad-v6.2-gguf/blob/a9b2d61c20ae4ddf3644edb34969e8185a485448/silero-vad-v6.2-F32.gguf) as `vad.gguf` beside your WAV.

```sh
transcribe -m parakeet --live --vad vad.gguf english.wav
```

Silero runs on the CPU. If it detects speech, the engine transcribes the entire recording. Otherwise it returns empty text. Test short and quiet replies, which the filter can miss.

## Use it in an app

### Switch a transcribe.cpp v0.6.0 app [#swap]

The library exports all 171 public C symbols (`arm64`). Keep your original app and settings intact. Test with the same GGUF and audio before and after.

#### Python

Verify library selection in three processes (only the middle prints `$lib`), then run with `TRANSCRIBE_LIBRARY`:

```sh
check='import transcribe_cpp as t; print(t.library_path())'
python3 -c "$check"
TRANSCRIBE_LIBRARY="$lib" python3 -c "$check"
python3 -c "$check"
TRANSCRIBE_LIBRARY="$lib" python3 app.py
python3 app.py
```

#### Compiled clients

```sh
otool -L /path/to/app
otool -l /path/to/app | grep -A2 LC_RPATH
```

| Client | What to do |
| --- | --- |
| Dynamic (`@rpath`) | Ensure `@rpath/libtranscribe.0.6.dylib` resolves to `$pkg/lib/` (source build: `ln -s libtranscribe.dylib lib/libtranscribe.0.6.dylib`) |
| Static / signed | Static clients need rebuilding; signed apps require the owner’s build. Leave SIP enabled. |
| <span id="rollback"></span>Roll back | Quit the test process and run without `TRANSCRIBE_LIBRARY` or from the original binary path. |

### Compatibility and test coverage [#compatibility]

| Part | Support |
| --- | --- |
| Backend | Metal on Apple Silicon and CUDA on Linux. TinyASR and Silero VAD run on CPU on macOS, Linux and Windows. TinyASR uses up to four threads per layer in the C API and eight in the CLI and Blood sessions. Parakeet’s predictor uses available CPU threads. The C API processes batches serially. |
| KV cache & streaming | Qwen requires default or F16 KV cache; only Unified streams through the C API |
| Timestamps | Parakeet token times, TinyASR word times, Whisper & Cohere segment times |
| Client checks | 33 swap/rollback cases across C, Python, TypeScript, Rust & Swift; upstream Python suite 187 pass / 47 skip / 25 fail (CPU-only or unsupported models), run with v0.1.0 |

### Embed in Blood [#embed]

Add `src` and `native` to your workspace; depend on `transcribe`, `compute`, and `engine` (`allow_ffi: true` on the last two and `caps: [.Scheduler]` on `engine`; see `bench/tools/latency/native/package.blood`). Pass 16 kHz mono `f32` samples.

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

Reuse one session per model and keep the mapped GGUF unchanged until both close.

### Live transcription in Blood [#live]

In `.Live`, replace displayed text on each poll update (or skip polling for final text only). Call `request_final(tail)?` for async finish or `cancel()` to abort.

```blood
let _ = session.begin("auto", .Live)?
for frame in frames {
    session.feed(frame)?
    if session.poll()? is .Some(update) {
        show(update.text)
    }
}
let result = session.finish(tail)?
show(result.text)
```

`.Offline` defers work until finish; Unified `.Stream` keeps streaming state ([accuracy & timing](/benchmarks/earlier/#dictation)).
