---
title: CLI
description: Flags, model downloads, audio conversion, live replay, voice detection and exit codes of the transcribe command.
searchTitle: CLI | transcribe.blood
icon: terminal
---

## Usage [#usage]

```sh
transcribe -m <MODEL> [-l <CODE>] [--live] [--parity] [--vad <VAD_GGUF>] <FILE.wav>
transcribe models <list | pull <NAME> | remove <NAME>>
```

```sh tab="English"
transcribe -m parakeet-unified-en-0.6b english.wav
```
```sh tab="Multilingual"
transcribe -m qwen3-asr-1.7b english.wav
```
```sh tab="Cantonese"
transcribe -m qwen3-asr-1.7b-cantonese-hk -l yue recording.wav
```
```sh tab="Live + VAD"
transcribe -m parakeet-unified-en-0.6b --live --vad "$(transcribe models pull silero-vad-v6.2)" english.wav
```

Reads a 16 kHz mono WAV file and never opens your microphone. [Install the CLI](/install/#setup) · [Browse models](/models/)

## Flags [#flags]

| Flag | Behavior |
| --- | --- |
| `-m, --model <MODEL>`<small><span class="tag tag-red">Required</span></small> | [Catalog name](/models/#checkpoints) or local `.gguf` / TinyASR path (existing files, and values with `/`, `\` or a model file ending, open directly). |
| `-l, --language <CODE>`<small><span class="tag tag-blue">Default: auto</span></small> | ISO code (`en`, `yue`, `es`, `fr`) or `auto`. Required for multi-language TinyASR packs. |
| `--live` | Replay WAV in 20 ms frames; replaceable drafts go to `stderr`, final text to `stdout`. |
| `--parity` | Restore v0.3.0 decoder behavior (combine with `--live` for earlier TinyASR previews). |
| `--vad <PATH>`<small><span class="tag tag-amber">Requires --live</span></small> | Silero VAD v6.2 GGUF (CPU); skips GPU recognition and prints empty text when no speech is detected. |
| `<FILE>`<small><span class="tag tag-red">Required</span></small> | Non-empty 16 kHz mono PCM WAV file (one per run). |
| `-h, --help` | Built-in usage for `transcribe` or `transcribe models`. |

## Model management [#models]

| Subcommand | Effect |
| --- | --- |
| `transcribe models list` | List catalog names, install status, sizes and cache directory. |
| `transcribe models pull <NAME>` | Download, verify SHA-256 and print the local path. |
| `transcribe models remove <NAME>` | Delete cached model and `.verified` receipt. |

**Cache directory:** `~/Library/Application Support/transcribe.blood/models` (macOS) · `$XDG_DATA_HOME/transcribe.blood/models` or `~/.local/share/transcribe.blood/models` (Linux) · `%LOCALAPPDATA%\transcribe.blood\models` (Windows).

## Audio conversion [#audio]

<span id="ffmpeg"></span>Convert other formats or sample rates to 16 kHz mono PCM WAV:

```sh tab="macOS (afconvert)"
afconvert -f WAVE -d LEI16@16000 -c 1 input.m4a output.wav
```
```sh tab="FFmpeg"
ffmpeg -i input.mp4 -ar 16000 -ac 1 -c:a pcm_s16le output.wav
```

## Live replay & Silero VAD [#live]

Supported with `parakeet-unified-en-0.6b`, `qwen3-asr-1.7b`, `qwen3-asr-1.7b-cantonese-hk` and TinyASR.

| Behavior | Details |
| --- | --- |
| `stderr` drafts | Each line is the full draft so far, replacing the previous one. |
| `stdout` final | Printed once after the last sample finishes decoding. |
| Preview cadence | Qwen: every 400 ms · Parakeet Unified: 160 ms chunks + 160 ms lookahead · TinyASR: holds completed sentences and prepares final text during pauses. |
| `--vad` | Runs Silero v6.2 on CPU; suppresses silence and desk noise, but may reject very short or quiet replies. [Get Silero](/models/#vad) |

## Streams, exit codes & scripting [#scripting]

:::compare
::side[stdout]
Final transcript + newline (or model subcommand output).
::side[stderr]
Live drafts, download progress and errors.
:::

| Code | Meaning |
| --- | --- |
| <span class="tag tag-win">0</span> | Success |
| <span class="tag tag-red">1</span> | Invalid WAV, missing file, `--vad` without `--live`, checksum mismatch or inference error |
| <span class="tag tag-amber">130</span> | Cancelled by `SIGINT` (`Ctrl-C`); incomplete downloads are discarded |

```sh
# Copy transcript to macOS clipboard
transcribe -m parakeet-unified-en-0.6b english.wav | pbcopy

# Save final text while watching live drafts
transcribe -m qwen3-asr-1.7b --live english.wav > transcript.txt

# Batch-transcribe a folder
for f in *.wav; do
  printf '%s\t%s\n' "$f" "$(transcribe -m parakeet-unified-en-0.6b "$f")"
done
```