---
title: Compare engines
description: transcribe.blood, blood-stt, whisper.blood, whisper.cpp and transcribe.cpp on the same recordings and model weights. Measured on an Apple M4 Pro with 48 GB and macOS 27.3.
searchTitle: Compare speech engines | transcribe.blood
full: true
redirectFrom: [/benchmarks/results, /benchmarks/earlier]
icon: grid
image: /benchmarks/whisper-base-en.png
imageAlt: Whisper base.en on an Apple M4 Pro. For 23 min 52 s of English, transcribe.blood v0.4.0 took 1.58 s, blood-stt v0.1.0 took 1.99 s and whisper.blood v2 took 2.32 s.
---

::ui[benchmarks]{height=662 title="Compare engines" nosource}

WER is word error rate. A dash means we have no comparable run. The model family pages have the same results as plain tables, with the method of each test, plus a smaller LibriSpeech test and the Qwen3-ASR results. [Download the results (TSV)](/data/benchmarks.tsv).

## Test setup [#file-method]

Each row of the table uses the same audio and model weights across engines. Speed is audio duration divided by elapsed time. Word error rate (WER) counts added, missing and substituted words per 100 reference words. A dash means we have no comparable run.

We built [transcribe.blood v0.4.0 · fe13e85](https://github.com/chocochu/transcribe.blood/tree/fe13e85f10c85d63fd940b57ce1c0414ab4c0e21) with Blood 0.0.28. We used [blood-stt v0.1.0 · 932a5d5](https://github.com/forktheseguys/blood-stt/tree/932a5d53b619edc09993bd147e1174ee33981d34) and [whisper.blood v2 · 9d2bb14](https://github.com/Heman10x-NGU/whisper.blood/tree/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3). The blood-stt code matches the v0.1.0 tag. The whisper.blood README calls this version v2. There’s no corresponding release tag.

We also tested [whisper.cpp v1.9.6 · 96ec4d9](https://github.com/ggml-org/whisper.cpp/tree/96ec4d9823e9d0211944172da35f9f29134af990) and [transcribe.cpp v0.6.0 · fcdf11c](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866).

For [LibriSpeech](https://www.openslr.org/12/) we used the fastest tested mode of each engine on stock weights. The same run supplies the time, word errors and memory. We rotated the engine order. Only transcribe.blood and blood-stt ran TinyASR. [All modes and timing ranges](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#file-speed)

English Whisper used stock F16 weights unless marked [ACFT](https://github.com/futo-org/whisper-acft). FUTO’s audio context fine-tuning lets Whisper process shorter audio windows. Only whisper.blood used `--trim` on these weights. FUTO used English [FLEURS](https://huggingface.co/datasets/google/fleurs) for training.

Parallel decoding can change words and use more memory. Use [--parity](/cli/#flags) to restore the earlier decoder. [Accuracy tests](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#accuracy) · [Reproduce the runs](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#method)

## Download and binary sizes [#footprint]

We measured transcribe.blood v0.1.0 alpha. Sizes exclude model weights and macOS system libraries. The v0.4.0 CLI is 2.33 MB.

| Size<small>Apple Silicon</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Download<small>.tar.gz</small> | **799 KB**<small>[Homebrew CLI](https://github.com/chocochu/homebrew-tap/releases/tag/transcribe-blood-0.1.0)</small> | 2.82 MB<small>[Libraries only](https://github.com/handy-computer/transcribe.cpp/releases/tag/v0.6.0)</small> | 71.7%<small>2.03 MB less</small> |
| CLI<small>Built from source</small> | **1.67 MB**<small>1 binary</small> | 10.67 MB<small>CLI + 5 dylibs</small> | 84.4%<small>9.01 MB less</small> |
| C library<small>Built from source</small> | **1.16 MB**<small>1 dylib</small> | 10.51 MB<small>5 dylibs</small> | 88.9%<small>9.35 MB less</small> |

The transcribe.cpp Metal archive contains five libraries and no CLI. Compare the CLIs in the second row. Both builds include Metal shaders and required libraries, including ggml for transcribe.cpp.

## Trial data [#trials]

The summary includes all builds. The trial files contain individual measurements. For live dictation, the table uses the `later` run with the usual CPU pool.

- [Full comparison](/data/benchmarks.tsv)
- [318 file trials](/data/files-0.4.0.tsv)
- [150 ACFT trials](/data/files-acft-0.4.0.tsv)
- [4,592 paired requests](/data/whisperedAudio-0.4.0.tsv)
- [6,291 FLEURS timings](/data/fleurs-0.4.0.tsv)
- [900 live releases](/data/live-0.4.0.tsv)

[Recompute the results](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#trial-data)

## Earlier builds [#method]

Qwen3-ASR, Parakeet Unified and Cohere 2.0 results come from builds before v0.4.0, compared only with transcribe.cpp. Voice activity detection was off.

| Part | Setup |
| --- | --- |
| Hardware & OS | 48 GB Apple M4 Pro · macOS 27.3 · Metal · 1 request at a time · Q8\_0 resident |
| Builds | transcribe.blood v0.1.0 alpha (Blood 0.0.26) vs [transcribe.cpp v0.6.0](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) |
| Revisions | Main run `c81a4de` · Parakeet update `57fe6d9` · Cohere files `8fb9f66` · Whisper update `0eb0d1e` · Qwen repeat `7f7a479` · earlier tests `22dbd1c` |
| Models | Base Qwen3-ASR 1.7B (`auto`), Koelony HK v2.1 (`yue`), Parakeet Unified EN (`en`), Cohere Transcribe 2 & Nano (`en`/`auto`), Whisper base (`en`/`auto`) · [Checkpoints](/install/#checkpoints) |
| Run order | Odd passes C++ first, even passes Blood first · warmups excluded · median and nearest-rank p95 |
| Recompute | Run `python3 -B bench/results/summary.py` (no GPU required) |
| TSV columns | Filter Qwen rows by `blood_commit` and `dataset` (`short`, `calls` or `other`). Compare `blood_ms` and `stock_ms` for dictation, or `blood_file_ms` and `stock_file_ms` for files. |

Full methodology in `bench/tools/latency/dictation/README.md`, `bench/results/README.md` and `bench/results/accuracy.md`.
