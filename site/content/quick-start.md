---
title: Quick start
description: Install the transcribe command, turn a recording into text on your own computer, and try live dictation.
searchTitle: Quick start | transcribe.blood
icon: rocket
---

:::note[Requirements]
Apple Silicon Mac with **Metal** (macOS 15+), or Linux / Windows `x86_64`. Intel Macs aren’t supported. Everything runs locally.
:::

:::steps
### Install the CLI [#install]

::include(parts/get-cli.md){cwd}

See [Install](/install/) for the Windows ZIP, source builds and library usage.

### Prepare a 16 kHz mono WAV [#audio]

Download the [English sample](/voices/english.mp3) and convert it (or use your own file):

```sh tab="macOS"
curl -fsSLO https://transcribe-blood.chocology.dev/voices/english.mp3
afconvert -f WAVE -d LEI16@16000 -c 1 english.mp3 english.wav
```
```sh tab="FFmpeg"
curl -fsSLO https://transcribe-blood.chocology.dev/voices/english.mp3
ffmpeg -i english.mp3 -ar 16000 -ac 1 -c:a pcm_s16le english.wav
```

### Transcribe it [#transcribe]

```sh tab="Mac Metal or NVIDIA" tab-group="hardware"
transcribe -m parakeet-unified-en-0.6b english.wav
```
```sh tab="CPU only"
transcribe -m tinyasr-en-es-it-pt -l en english.wav
```

Downloads on first run (`parakeet-unified-en-0.6b` 731 MB, `tinyasr` 33 MB), then works offline.

:::tip[Expected output]
We’ll be quite comfortable here, I told Conseil.
:::

### Try live dictation [#live]

Add `--live` to replay the WAV at speaking speed (never opens your microphone):

```sh tab="Mac Metal or NVIDIA" tab-group="hardware"
transcribe -m parakeet-unified-en-0.6b --live english.wav
```
```sh tab="CPU only"
transcribe -m tinyasr-en-es-it-pt -l en --live english.wav
```
:::

## Next steps [#next]

:::cards{cols=3}
::card[Choose a model](/models/){icon=box}
Other languages or smaller downloads.
::card[CLI reference](/cli/){icon=terminal}
Flags, audio conversion and scripting.
::card[Use it in an app](/install/#app){icon=download}
Swap in for transcribe.cpp or embed in Blood.
:::