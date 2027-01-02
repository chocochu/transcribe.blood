---
title: Install
description: Install transcribe.blood on an Apple Silicon Mac, Linux or Windows, build it from source, or use it in an app in place of transcribe.cpp.
searchTitle: Install | transcribe.blood
icon: download
---

| Platform | GPU models | CPU models (TinyASR, Silero VAD) |
| --- | --- | --- |
| macOS (Apple Silicon, 15+) | <span class="tag tag-blue">Metal 3.2</span> | <span class="tag tag-win">Yes</span> |
| Linux `x86_64` | <span class="tag tag-blue">CUDA 7.5+</span> | <span class="tag tag-win">Yes</span> |
| Windows `x86_64` | <span class="tag tag-muted">—</span> | <span class="tag tag-win">Yes</span> |

Intel Macs aren’t supported. [MIT licensed](/licenses/transcribe.blood-LICENSE.txt).

## Get the CLI [#setup]

::include(parts/get-cli.md){cwd}

The [curl installer](https://transcribe-blood.chocology.dev/install.sh) verifies checksums, installs to `~/.local/bin`, and updates in place when re-run. All platform packages and C SDKs are on the [v0.4.1 release](https://github.com/chocochu/transcribe.blood/releases/tag/v0.4.1).

Next: [Quick start](/quick-start/) · [Models](/models/)

:::details[Windows ZIP]{#windows}
Download the [Windows v0.4.1 ZIP](https://github.com/chocochu/transcribe.blood/releases/download/v0.4.1/transcribe-blood-0.4.1-x86_64-windows.zip) (runs TinyASR and Silero VAD on CPU).
:::

:::details[Build from source]{#build}
Requires [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28), Git, and Apple Clang (macOS) or Clang 18+ (Linux/Windows) from the [v0.4.1 source tree](https://github.com/chocochu/transcribe.blood/tree/v0.4.1). On Linux with NVIDIA CUDA 7.5+, build the CUDA kernels first ([CUDA guide](https://github.com/chocochu/transcribe.blood/blob/v0.4.1/bench/cuda/README.md)).

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch &&
  mkdir -p .native/cli &&
  blood --frozen build asr.main --release -o .native/cli/transcribe &&
  export PATH="$PWD/.native/cli:$PATH" &&
  transcribe --help
```

:::details[Build the dynamic library]{#dylib}
Set `TRANSCRIBE_INCLUDE` to the [transcribe.cpp v0.6.0 `include` directory](https://github.com/handy-computer/transcribe.cpp/tree/v0.6.0/include) (use `.so` on Linux or `transcribe.dll` on Windows).

```sh
TRANSCRIBE_INCLUDE=/path/to/transcribe.cpp/include python3 -B abi/build.py lib/libtranscribe.dylib &&
  lib="$PWD/lib/libtranscribe.dylib"
```
:::
:::

:::details[Local archive]{#package}
Verify the archive and checksum from a trusted source, unpack, and verify `SHA256SUMS`. Keep `bin/`, `lib/` and headers together.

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
:::

## Use it in an app [#app]

### Drop-in replacement for transcribe.cpp v0.6.0 [#swap]

Exports all 171 public C ABI symbols (`arm64`). Keep your original app intact and test with the same GGUF and audio.

```sh tab="Python"
# Verify only the middle run loads $lib, then run your app
check='import transcribe_cpp as t; print(t.library_path())'
python3 -c "$check"
TRANSCRIBE_LIBRARY="$lib" python3 -c "$check"
TRANSCRIBE_LIBRARY="$lib" python3 app.py
```
```sh tab="Compiled clients"
# Inspect linked library and rpath
otool -L /path/to/app
otool -l /path/to/app | grep -A2 LC_RPATH
```

| Client | Action |
| --- | --- |
| Dynamic (`@rpath`) | Point `@rpath/libtranscribe.0.6.dylib` to `$pkg/lib/` (source build: `ln -s libtranscribe.dylib lib/libtranscribe.0.6.dylib`) |
| Static / signed | Rebuild static clients; signed apps need the owner’s build. Keep SIP enabled. |
| <span id="rollback"></span>Roll back | Quit and run without `TRANSCRIBE_LIBRARY` or from the original binary. |

### Compatibility [#compatibility]

| Area | Support |
| --- | --- |
| Backends | <span class="tag tag-blue">Metal</span> (Apple Silicon) · <span class="tag tag-blue">CUDA</span> (Linux) · <span class="tag tag-amber">CPU</span> (TinyASR & Silero VAD) |
| Threading | TinyASR: up to 4 threads/layer for C API files, 8 for live text and CLI/Blood. C API runs batches serially. |
| Streaming & KV | Parakeet Unified, Qwen and TinyASR stream [live text](https://github.com/chocochu/transcribe.blood/blob/main/docs/LIVE_TEXT.md) via C API; Qwen requires default or F16 KV cache |
| Timestamps | Parakeet tokens · TinyASR words · Whisper & Cohere segments |
| Test suite | <span class="tag tag-win">33/33</span> swap/rollback cases (C, Python, TS, Rust, Swift) · <span class="tag tag-win">187/212</span> upstream Python tests pass |

### Embed in Blood [#embed]

Add `src` and `native` to your workspace and depend on `transcribe`, `compute`, and `engine` (`allow_ffi: true` on the last two; `caps: [.Scheduler]` on `engine`; see `bench/tools/latency/native/package.blood`). Pass 16 kHz mono `f32` PCM and reuse one session per model.

```blood tab="Transcribe"
provide {
    std.sys.Host, std.sys.Threads.Live,
    compute.Api, std.tasks.PoolTasks, engine.Live,
} {
    let model = transcribe.Model.open(path)?
    defer transcribe.Model.close(move model)
    let session = model.session()?
    defer transcribe.Session.close(move session)
    let result = session.transcribe(pcm, "auto")?
    std.sys.Stdio.write_out("${result.text}\n")?
}
```
```blood tab="Live dictation"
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

<span id="live"></span>In `.Live`, replace displayed text on each poll update (`request_final(tail)?` for async finish, `cancel()` to abort). `.Offline` defers work until finish; Parakeet Unified `.Stream` keeps streaming state ([benchmarks](/benchmarks/parakeet/#test-short-live)).