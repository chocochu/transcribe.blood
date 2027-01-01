---
title: Models
description: Choose a speech model for your language and hardware, download it for offline use, or run your own model file.
searchTitle: Speech to text models | transcribe.blood
icon: box
---

Pass any catalog name to `-m`. First run downloads from Hugging Face, verifies SHA-256, and caches offline.

## Quick pick [#model]

| Need | Model | Hardware | Size |
| --- | --- | --- | ---: |
| English (files + live) | `parakeet` | <span class="tag tag-blue">Metal / CUDA</span> | 731 MB |
| Lowest English WER | `parakeet-tdt-v2` | <span class="tag tag-blue">Metal / CUDA</span> | 730 MB |
| Auto language detection | `qwen` | <span class="tag tag-blue">Metal / CUDA</span> | 2.19 GB |
| Cantonese + English | `qwen-hk` | <span class="tag tag-blue">Metal / CUDA</span> | 2.19 GB |
| Fastest Whisper (English) | `whisper-base-en` | <span class="tag tag-blue">Metal / CUDA</span> | 85 MB |
| Fast · 14 languages | `cohere-nano` | <span class="tag tag-blue">Metal / CUDA</span> | 528 MB |
| No GPU / Windows | [TinyASR](#tinyasr) | <span class="tag tag-amber">CPU</span> | 31–41 MB |

[Compare speed and accuracy](/benchmarks/)

## Full catalog [#checkpoints]

**60 pinned models** across all supported families. GPU models are `Q8_0` GGUF; TinyASR CPU sizes include the 1 MB Silero VAD. Each model has its own license.

:::tabs
::tab[Parakeet & Qwen (7)]
| Name | Model | Hardware | Live | Size |
| --- | --- | --- | --- | ---: |
| `parakeet` | [Parakeet Unified EN 0.6B](https://huggingface.co/handy-computer/parakeet-unified-en-0.6b-gguf/blob/843b1b175ace04f5a89d379c79e2518c0d065b25/parakeet-unified-en-0.6b-Q8_0.gguf)<small>English</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-win">Yes</span> | 731 MB |
| `parakeet-ultra` | [Parakeet Ultra 0.6B](https://huggingface.co/handy-computer/parakeet-ultra-gguf/blob/a1539be1b849ea7463b88343e5277b373d0c4ea9/parakeet-ultra-Q8_0.gguf)<small>25 European languages</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 740 MB |
| `parakeet-tdt` | [Parakeet TDT 0.6B v3](https://huggingface.co/handy-computer/parakeet-tdt-0.6b-v3-gguf/blob/d8d8c32cb2017c57e5307767343e97870f8a7f53/parakeet-tdt-0.6b-v3-Q8_0.gguf)<small>25 European languages</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 740 MB |
| `parakeet-tdt-v2` | [Parakeet TDT 0.6B v2](https://huggingface.co/handy-computer/parakeet-tdt-0.6b-v2-gguf/blob/58239cf6d0ecb0af921e7936c1e5e0a8dba91dbb/parakeet-tdt-0.6b-v2-Q8_0.gguf)<small>English</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 730 MB |
| `qwen` | [Qwen3-ASR 1.7B](https://huggingface.co/handy-computer/Qwen3-ASR-1.7B-gguf/blob/0e0a596e3959c3f3f2ab7d443a5b6f0f4a4bba6f/Qwen3-ASR-1.7B-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-win">Yes</span> | 2.19 GB |
| `qwen-06b` | [Qwen3-ASR 0.6B](https://huggingface.co/handy-computer/Qwen3-ASR-0.6B-gguf/blob/7e7c69a577fa2725dfedbe34b5e999336e30a19b/Qwen3-ASR-0.6B-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-win">Yes</span> | 850 MB |
| `qwen-hk` | [Qwen3-ASR · Koelony HK v2.1](https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK-GGUF/blob/13ada9659b14a04e85dd1ac5ec9759f151464019/transcribe-cpp/Qwen3-ASR-1.7B-Cantonese-HK-transcribe-cpp-Q8_0.gguf)<small>Cantonese + English</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-win">Yes</span> | 2.19 GB |
::tab[Whisper (12)]
| Name | Model | Hardware | Live | Size |
| --- | --- | --- | --- | ---: |
| `whisper-tiny` | [Whisper tiny](https://huggingface.co/handy-computer/whisper-tiny-gguf/blob/1bd61cda36bbd22c88fc5a33842498a6e1d30f45/whisper-tiny-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 46 MB |
| `whisper-tiny-en` | [Whisper tiny.en](https://huggingface.co/handy-computer/whisper-tiny.en-gguf/blob/9dd46e00ef0577e354e658c07b3ac5580e9cd211/whisper-tiny.en-Q8_0.gguf)<small>English</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 46 MB |
| `whisper-base` | [Whisper base](https://huggingface.co/handy-computer/whisper-base-gguf/blob/42fcd2077de47c36d779309e0e91b76ec620f56d/whisper-base-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 85 MB |
| `whisper-base-en` | [Whisper base.en](https://huggingface.co/handy-computer/whisper-base.en-gguf/blob/0dd374130837de419035c77d76440aad61ca135c/whisper-base.en-Q8_0.gguf)<small>English</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 85 MB |
| `whisper-small` | [Whisper small](https://huggingface.co/handy-computer/whisper-small-gguf/blob/4afdc7942ecf1997f359deae48a63506b062eac4/whisper-small-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 270 MB |
| `whisper-small-en` | [Whisper small.en](https://huggingface.co/handy-computer/whisper-small.en-gguf/blob/ab86448a84fcc15a96a9a2216d93a8dac8427da3/whisper-small.en-Q8_0.gguf)<small>English</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 270 MB |
| `whisper-medium` | [Whisper medium](https://huggingface.co/handy-computer/whisper-medium-gguf/blob/60cfb00405a9a5bb85ee347ef93b68df7a311dc5/whisper-medium-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 832 MB |
| `whisper-medium-en` | [Whisper medium.en](https://huggingface.co/handy-computer/whisper-medium.en-gguf/blob/e6370f41cfa6d73e2a89969f4f5055f8c7e4dbb6/whisper-medium.en-Q8_0.gguf)<small>English</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 831 MB |
| `whisper-large` | [Whisper large](https://huggingface.co/handy-computer/whisper-large-gguf/blob/3fd31d8c72ee5fd06ecc6b4a74f85a951c106173/whisper-large-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 1.67 GB |
| `whisper-large-v2` | [Whisper large-v2](https://huggingface.co/handy-computer/whisper-large-v2-gguf/blob/86dd8fbcd7324624f86d826e7fc241f4922ee987/whisper-large-v2-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 1.67 GB |
| `whisper-large-v3` | [Whisper large-v3](https://huggingface.co/handy-computer/whisper-large-v3-gguf/blob/274ad1d1cf680b7ee53cc70f78461394cd3a344b/whisper-large-v3-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 1.67 GB |
| `whisper-large-v3-turbo` | [Whisper large-v3-turbo](https://huggingface.co/handy-computer/whisper-large-v3-turbo-gguf/blob/18ada752005f5fddef499256f9a458d0b37a203a/whisper-large-v3-turbo-Q8_0.gguf)<small>Multilingual</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 886 MB |
::tab[Cohere (2)]
| Name | Model | Hardware | Live | Size |
| --- | --- | --- | --- | ---: |
| `cohere-nano` | [Cohere Transcribe 2 Nano](https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf/blob/e964315c3683c5c767418452ccce0819f455ac11/cohere-transcribe-2.0-nano-Q8_0.gguf)<small>14 languages</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 528 MB |
| `cohere` | [Cohere Transcribe 2](https://huggingface.co/handy-computer/cohere-transcribe-2.0-gguf/blob/c5ee570b152bafdede71a08da15a10526d889209/cohere-transcribe-2.0-Q8_0.gguf)<small>14 languages</small> | <span class="tag tag-blue">Metal / CUDA</span> | <span class="tag tag-muted">No</span> | 2.35 GB |
::tab[TinyASR · CPU (38)]
All 38 packs from [TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR/tree/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models) run on CPU with live dictation support and auto-download `silero-vad` (1 MB). Multi-language packs require `-l <CODE>`.

| Name | Languages | Size |
| --- | --- | ---: |
| `tinyasr-am` | Amharic | 38 MB |
| `tinyasr-ar` | Arabic | 33 MB |
| `tinyasr-be` | Belarusian | 38 MB |
| `tinyasr-bg-sr-hr-bs-sl-mk` | Bulgarian, Serbian, Croatian, Bosnian, Slovenian, Macedonian | 38 MB |
| `tinyasr-bn` | Bengali | 37 MB |
| `tinyasr-el` | Greek | 37 MB |
| `tinyasr-en-es-it-pt` | English, Spanish, Italian, Portuguese | 33 MB |
| `tinyasr-en-fa` | English, Persian | 31 MB |
| `tinyasr-en-km` | English, Khmer | 31 MB |
| `tinyasr-en-ru-uk` | English, Russian, Ukrainian | 35 MB |
| `tinyasr-fa` | Persian | 37 MB |
| `tinyasr-fr-de` | French, German | 34 MB |
| `tinyasr-gu-bn-pa-si-or-as` | Gujarati, Bengali, Punjabi, Sinhala, Odia, Assamese | 40 MB |
| `tinyasr-he` | Hebrew | 39 MB |
| `tinyasr-hi-mr-ur` | Hindi, Marathi, Urdu | 33 MB |
| `tinyasr-hu-fi-et` | Hungarian, Finnish, Estonian | 39 MB |
| `tinyasr-id-ms` | Indonesian, Malay | 33 MB |
| `tinyasr-ja` | Japanese | 40 MB |
| `tinyasr-ka-hy` | Georgian, Armenian | 38 MB |
| `tinyasr-kk-ky` | Kazakh, Kyrgyz | 39 MB |
| `tinyasr-ko` | Korean | 39 MB |
| `tinyasr-ku` | Kurdish | 38 MB |
| `tinyasr-lt-lv` | Lithuanian, Latvian | 38 MB |
| `tinyasr-mn` | Mongolian | 38 MB |
| `tinyasr-my` | Burmese | 37 MB |
| `tinyasr-nl-sv-no-da-is-af` | Dutch, Swedish, Norwegian, Danish, Icelandic, Afrikaans | 40 MB |
| `tinyasr-pl-cs-sk` | Polish, Czech, Slovak | 33 MB |
| `tinyasr-ro-sq` | Romanian, Albanian | 38 MB |
| `tinyasr-ta-te-kn-ml` | Tamil, Telugu, Kannada, Malayalam | 40 MB |
| `tinyasr-tg` | Tajik | 38 MB |
| `tinyasr-th-lo` | Thai, Lao | 38 MB |
| `tinyasr-tk` | Turkmen | 38 MB |
| `tinyasr-tr-az` | Turkish, Azerbaijani | 33 MB |
| `tinyasr-tt-ba` | Tatar, Bashkir | 39 MB |
| `tinyasr-uz` | Uzbek | 35 MB |
| `tinyasr-vi` | Vietnamese | 38 MB |
| `tinyasr-yue` | Cantonese | 41 MB |
| `tinyasr-zh` | Mandarin Chinese | 38 MB |
:::

## Language hints [#language]

<span id="qwen"></span><span id="cantonese"></span><span id="tinyasr"></span>`qwen`, `qwen-06b` and multilingual Whisper models auto-detect language; pass `-l` to hint it. Multi-language TinyASR packs require `-l`.

```sh
transcribe -m qwen recording.wav                      # auto-detect
transcribe -m qwen -l es recording.wav                # hint Spanish
transcribe -m qwen-hk -l yue recording.wav            # Cantonese + English
transcribe -m tinyasr-en-es-it-pt -l it recording.wav # TinyASR (required)
```

## Offline cache [#downloads]

```sh
transcribe models list          # all 60 catalog names, sizes & status
transcribe models pull qwen     # download & verify ahead of time
transcribe models remove qwen   # free disk space
```

Cached models remain if you uninstall the CLI ([cache paths](/cli/#models)).

## Bring your own GGUF [#local]

Pass a local path (`Q8_0`, `F16` or `F32`) instead of a catalog name to run custom fine-tunes, different quantizations, or other supported variants (such as Parakeet `tdt-1.1b`, `rnnt-0.6b`, `rnnt-1.1b`):

```sh
transcribe -m ./model.gguf recording.wav
```

## Skip silence with Silero VAD [#vad]

In `--live` mode, [Silero v6.2](https://huggingface.co/handy-computer/silero-vad-v6.2-gguf/blob/a9b2d61c20ae4ddf3644edb34969e8185a485448/silero-vad-v6.2-F32.gguf) (`silero-vad`, 1 MB, CPU) filters out silence and desk noise before running the GPU model:

```sh
transcribe -m parakeet --live --vad "$(transcribe models pull silero-vad)" english.wav
```

:::note[VAD behavior]
If speech is detected, the full recording is transcribed; otherwise it outputs empty text. Test short or quiet replies, which VAD can miss.
:::