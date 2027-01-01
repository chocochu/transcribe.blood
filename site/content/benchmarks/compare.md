---
title: Compare engines
description: transcribe.blood, blood-stt, whisper.blood, whisper.cpp and transcribe.cpp on the same recordings and model weights. Measured on an Apple M4 Pro with 48 GB of memory.
searchTitle: Compare speech engines | transcribe.blood
full: true
redirectFrom: [/benchmarks/results, /benchmarks/earlier]
icon: grid
image: /benchmarks/whisper-base-en.png
imageAlt: Whisper base.en on an Apple M4 Pro. For 23 min 52 s of English, transcribe.blood v0.4.0 took 1.58 s, blood-stt v0.1.0 took 1.99 s and whisper.blood v2 took 2.32 s.
---

::ui[benchmarks]{height=662 title="Compare engines" nosource}

Bold marks the best value at the precision shown. Live waits within 1 ms count as a tie. A dash means there’s no comparable result. We leave single-engine measurements unranked.

[Results by model family](/benchmarks/) · [Download the table (TSV)](/data/benchmarks.tsv)

[Qwen3-ASR](/benchmarks/compare/?model=Qwen3-ASR) and [Parakeet Unified](/benchmarks/compare/?model=Parakeet+Unified+EN+0.6B) use one pass of transcribe.blood v0.4.0 and the original transcribe.cpp v0.6.0 results. Six tests have C++ error rates only. See [Error rate](/benchmarks/compare/?metric=error) to compare them.

Recordings · [LibriSpeech](:var[LibriSpeech]) · [FLEURS](:var[FLEURS]) · [whisperedAudio](:var[whisperedAudio]) · [Common Voice](:var[Common Voice]) · [MCE](:var[MCE]) · [VoxPopuli](:var[VoxPopuli]) · [AMI](:var[AMI]) · [Earnings22](:var[Earnings22])

## Test setup [#file-method]

Speed is audio duration divided by processing time. Live wait is the median time from the last sample to final text. Error rates count substitutions, deletions and insertions per 100 reference units. WER counts words, CER counts characters and MER combines Chinese characters, English words and digit sequences.

We used an Apple M4 Pro with 48 GB of memory. The Qwen3-ASR and Parakeet Unified [v0.4.0 runs](https://github.com/chocochu/transcribe.blood/tree/61c7af93035ff644ec8e1b6326242440b68f5d3d) and the whisperedAudio trials used macOS 27.4. The other runs used macOS 27.3. We shared the Mac during the single-pass Qwen3-ASR and Parakeet Unified tests.

We built [transcribe.blood v0.4.0 · fe13e85](https://github.com/chocochu/transcribe.blood/tree/fe13e85f10c85d63fd940b57ce1c0414ab4c0e21) with Blood 0.0.28. We used [blood-stt v0.1.0 · 932a5d5](https://github.com/forktheseguys/blood-stt/tree/932a5d53b619edc09993bd147e1174ee33981d34) and [whisper.blood v2 · 9d2bb14](https://github.com/Heman10x-NGU/whisper.blood/tree/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3). The blood-stt code matches the v0.1.0 tag. The whisper.blood README calls this version v2. There’s no corresponding release tag.

We also tested [whisper.cpp v1.9.6 · 96ec4d9](https://github.com/ggml-org/whisper.cpp/tree/96ec4d9823e9d0211944172da35f9f29134af990) and [transcribe.cpp v0.6.0 · fcdf11c](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866).

For the three- and five-file [LibriSpeech](:var[LibriSpeech]) tests we used the fastest tested mode of each engine on stock weights. The same run supplies the time, word errors and memory. We rotated the engine order. Only transcribe.blood and blood-stt ran TinyASR. [All modes and timing ranges](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#file-speed)

English Whisper used stock F16 weights unless marked [ACFT](https://github.com/futo-org/whisper-acft). FUTO’s audio context fine-tuning lets Whisper process shorter audio windows. Only whisper.blood used `--trim` on these weights. FUTO used English [FLEURS](:var[FLEURS]) for training.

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

The summary includes all five engines. The [Qwen3-ASR and Parakeet Unified measurements](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/README.md#qwen3-asr-and-parakeet-unified) cover 41,450 file requests and 190 live releases. For TinyASR dictation the table uses the `later` run with the usual CPU pool.

- [Full comparison](/data/benchmarks.tsv)
- [318 file trials](/data/files-0.4.0.tsv)
- [150 ACFT trials](/data/files-acft-0.4.0.tsv)
- [4,592 paired requests](/data/whisperedAudio-0.4.0.tsv)
- [6,291 FLEURS timings](/data/fleurs-0.4.0.tsv)
- [900 TinyASR live releases](/data/live-0.4.0.tsv)
- [41,640 Qwen3-ASR and Parakeet Unified requests](/data/qwen-unified-0.4.0.tsv)

[Recompute the results](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#trial-data)

## Historical test setup [#method]

The model pages also include historical tests with different inputs or decoder settings. The settings below describe the original comparison with transcribe.cpp. We disabled voice activity detection.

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
