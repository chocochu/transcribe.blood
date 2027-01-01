---
title: CLI
description: Flags, models, audio conversion, live replay, voice detection and exit codes of the transcribe command.
searchTitle: CLI | transcribe.blood
icon: terminal
---

## Usage [#usage]

[Install the CLI](/install/#setup), then pass a model name or local GGUF path and a WAV file.

```sh
transcribe -m <MODEL> [-l <CODE>] [--live] [--parity] [--vad <VAD_GGUF>] <FILE.wav>
transcribe models <list | pull <NAME> | remove <NAME>>
```

```sh tab="English"
transcribe -m parakeet english.wav
```
```sh tab="Multilingual"
transcribe -m qwen english.wav
```
```sh tab="Cantonese"
transcribe -m qwen-hk -l yue recording.wav
```
```sh tab="Live with VAD"
transcribe -m parakeet --live --vad vad.gguf english.wav
```

The CLI reads a WAV file and never opens your microphone. Run `transcribe --help` or `transcribe models --help` for built-in usage.

## Flags & arguments [#flags]

| Flag<small>Short / long</small> | Behavior |
| --- | --- |
| `-m, --model <MODEL>`<small>Required</small> | [Catalog name](#models) such as `parakeet`, or a local `.gguf` or TinyASR pack (with `silero-vad.gguf` in the same folder). Any value containing `/`, `\` or `.`, or matching an existing file, opens directly as a local path. |
| `-l, --language <CODE>`<small>Default: auto</small> | ISO language hint such as `en`, `yue`, `es`, `fr` or `auto` for automatic detection. Required for TinyASR packs with several languages. |
| `--live`<small>Optional</small> | Replay the WAV at speaking speed in 20 ms frames, printing replaceable partial transcripts to `stderr` and the final transcript to `stdout`. |
| `--parity`<small>Optional</small> | Use the earlier file decoder. Combine with `--live` for the earlier TinyASR previews and final text. The faster defaults can change words and punctuation. |
| `--vad <PATH>`<small>Requires --live</small> | Silero VAD v6.2 GGUF (up to 64 MiB). Runs on CPU; skips GPU recognition and prints an empty final if no speech is detected. |
| `<FILE>`<small>Required</small> | Path to a non-empty 16 kHz mono PCM WAV file. One file per invocation. |
| `-h, --help`<small>Optional</small> | Print usage and option summary for `transcribe` or `transcribe models`. |

## Model management [#models]

Catalog models download from Hugging Face on first use over HTTPS, verify their pinned SHA-256 digest in process and stay cached offline (`~/Library/Application Support/transcribe.blood/models` on macOS, `$XDG_DATA_HOME/transcribe.blood/models` or `~/.local/share/transcribe.blood/models` on Linux, `%LOCALAPPDATA%\transcribe.blood\models` or `%USERPROFILE%\AppData\Local\transcribe.blood\models` on Windows).

| Subcommand | Effect |
| --- | --- |
| `models list`<small>transcribe models</small> | Print catalog names, install status (`available`, `installed`, `unverified`), download sizes and the cache directory. |
| `models pull <NAME>`<small>transcribe models</small> | Download and SHA-256-verify a model ahead of time, then print its local path. |
| `models remove <NAME>`<small>transcribe models</small> | Delete the cached model and its `.verified` receipt. Safe if the model is not installed. |

| Name<small>Download size</small> | Checkpoint |
| --- | --- |
| `parakeet`<small>731 MB</small> | Parakeet Unified English 0.6B (`Q8_0`) · live & file |
| `parakeet-ultra`<small>740 MB</small> | Parakeet Ultra 0.6B (`Q8_0`) · file, 25 European languages |
| `qwen`<small>2.19 GB</small> | Qwen3-ASR 1.7B multilingual (`Q8_0`) · live & file, auto language |
| `qwen-hk`<small>2.19 GB</small> | Koelony Qwen3-ASR 1.7B Cantonese HK v2.1 (`Q8_0`) · live & file |
| `cohere-nano`<small>528 MB</small> | Cohere Transcribe 2 Nano (`Q8_0`) · file, 14 languages, fast |
| `cohere`<small>2.35 GB</small> | Cohere Transcribe 2 (`Q8_0`) · file, 14 languages |
| `tinyasr-yue`<small>41 MB</small> | TinyASR Cantonese · live & file, on the CPU |
| `tinyasr-en-ru-uk`<small>35 MB</small> | TinyASR English, Russian, Ukrainian · live & file, on the CPU, needs `-l` |
| `tinyasr-en-es-it-pt`<small>33 MB</small> | TinyASR English, Spanish, Italian, Portuguese · live & file, on the CPU, needs `-l` |
| `silero-vad`<small>1 MB</small> | Silero VAD v6.2 (`F32`) · CPU voice detector for `--live --vad` & TinyASR (not a transcription model) |

```sh
transcribe models list
transcribe models pull qwen
transcribe -m ./local-model.gguf recording.wav
```

TinyASR sizes include the 1 MB Silero voice detector it needs. Passing a local GGUF path works fully offline with any supported architecture, including [Parakeet TDT and Whisper](/install/#checkpoints).

## Audio input [#audio]

The CLI requires a non-empty 16 kHz, 1-channel (mono) PCM WAV file. Convert stereo audio or other sample rates before transcription.

Convert MP3, M4A, AAC or stereo WAV with macOS’s built-in `afconvert` (no extra install):

```sh
afconvert -f WAVE -d LEI16@16000 -c 1 input.m4a output.wav
```

### Convert with ffmpeg [#ffmpeg]

For Opus, WebM, FLAC or video containers, convert with `ffmpeg`:

```sh
ffmpeg -i input.mp4 -ar 16000 -ac 1 -c:a pcm_s16le output.wav
```

## Live replay & Silero VAD [#live]

`--live` feeds 20 ms chunks at real-time pace so you can test dictation behavior from a recorded WAV. Supported with `parakeet`, `qwen`, `qwen-hk` and TinyASR.

| Behavior | Details |
| --- | --- |
| Partial updates<small>stderr</small> | Each line is the full draft so far and replaces the previous draft. |
| Final transcript<small>stdout</small> | Printed once after the last sample finishes decoding. |
| Preview cadence<small>By model</small> | Qwen requests a preview every 400 ms. Parakeet Unified uses 160 ms chunks with 160 ms of lookahead. TinyASR keeps completed sentences and prepares final text during pauses. |
| Silero VAD (`--vad`)<small>CPU filter</small> | Runs Silero v6.2 on CPU alongside capture. Once speech is confirmed, the full recording is transcribed; otherwise it skips GPU work and outputs an empty line. |

```sh
transcribe -m qwen --live english.wav
transcribe -m qwen-hk -l yue --live --vad vad.gguf recording.wav
```

Silero suppresses silence and desk noise, but can reject very short or quiet replies. See [silence benchmarks](/benchmarks/earlier/#silence) and the [Silero download link](/install/#vad).

## Streams, exit codes & scripting [#scripting]

:::compare
::side[stdout]
The final transcript followed by a newline. Model management commands print a table, a path or the removal status.
::side[stderr]
Live drafts, download and verification progress, and error messages.
:::

| Exit code | Meaning |
| --- | --- |
| Exit `0`<small>Success</small> | Transcription or model command completed cleanly. |
| Exit `1`<small>Error</small> | Invalid WAV format, missing file, `--vad` without `--live`, SHA-256 mismatch or inference failure. |
| Exit `130`<small>Cancelled</small> | Interrupted by `SIGINT` (`Ctrl-C`); in-progress model downloads discard their staging file. |

Because `stdout` carries only the final transcript, `transcribe` composes directly with shell pipes:

```sh
# Copy final transcript to the macOS clipboard
transcribe -m parakeet english.wav | pbcopy

# Save final text while watching live drafts in the terminal
transcribe -m qwen --live english.wav > transcript.txt

# Transcribe a directory of 16 kHz mono WAVs
for f in *.wav; do
  printf '%s	%s
' "$f" "$(transcribe -m parakeet "$f")"
done
```
