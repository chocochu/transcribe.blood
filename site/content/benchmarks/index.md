---
title: Compare engines
description: transcribe.blood, blood-stt, whisper.blood, whisper.cpp and transcribe.cpp on the same recordings and model weights. Measured on an Apple M4 Pro with 48 GB and macOS 27.3.
searchTitle: Benchmarks | transcribe.blood
full: true
icon: zap
image: /benchmarks/whisper-base-en.png
imageAlt: Whisper base.en on an Apple M4 Pro. For 23 min 52 s of English, transcribe.blood v0.4.0 took 1.58 s, blood-stt v0.1.0 took 1.99 s and whisper.blood v2 took 2.32 s.
---

::ui[benchmarks]{height=662 title="Compare engines" nosource}

WER is word error rate. A dash means we have no comparable run. [Every result as plain tables](/benchmarks/results/) also has the test methods, all measurements of each run and a smaller LibriSpeech test. [Download the results (TSV)](/data/benchmarks.tsv).

## Test setup [#file-method]

Each row of the table uses the same audio and model weights across engines. Speed is audio duration divided by elapsed time. Word error rate (WER) counts added, missing and substituted words per 100 reference words. A dash means we have no comparable run.

We built [transcribe.blood v0.4.0 · fe13e85](https://github.com/chocochu/transcribe.blood/tree/fe13e85f10c85d63fd940b57ce1c0414ab4c0e21) with Blood 0.0.28. We used [blood-stt v0.1.0 · 932a5d5](https://github.com/forktheseguys/blood-stt/tree/932a5d53b619edc09993bd147e1174ee33981d34) and [whisper.blood v2 · 9d2bb14](https://github.com/Heman10x-NGU/whisper.blood/tree/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3). The blood-stt code matches the v0.1.0 tag. The whisper.blood README calls this version v2. There’s no corresponding release tag.

We also tested [whisper.cpp v1.9.6 · 96ec4d9](https://github.com/ggml-org/whisper.cpp/tree/96ec4d9823e9d0211944172da35f9f29134af990) and [transcribe.cpp v0.6.0 · fcdf11c](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866).

For [LibriSpeech](https://www.openslr.org/12/) we used the fastest tested mode of each engine on stock weights. The same run supplies the time, word errors and memory. We rotated the engine order. Only transcribe.blood and blood-stt ran TinyASR. [All modes and timing ranges](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#file-speed)

English Whisper used stock F16 weights unless marked [ACFT](https://github.com/futo-org/whisper-acft). FUTO’s audio context fine-tuning lets Whisper process shorter audio windows. Only whisper.blood used `--trim` on these weights. FUTO used English [FLEURS](https://huggingface.co/datasets/google/fleurs) for training.

Parallel decoding can change words and use more memory. Use [--parity](/cli/#flags) to restore the earlier decoder. [Accuracy tests](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#accuracy) · [Reproduce the runs](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#method)

## Trial data [#trials]

The summary includes all builds. The trial files contain individual measurements. For live dictation, the table uses the `later` run with the usual CPU pool.

- [Full comparison](/data/benchmarks.tsv)
- [318 file trials](/data/files-0.4.0.tsv)
- [150 ACFT trials](/data/files-acft-0.4.0.tsv)
- [4,592 paired requests](/data/whisperedAudio-0.4.0.tsv)
- [6,291 FLEURS timings](/data/fleurs-0.4.0.tsv)
- [900 live releases](/data/live-0.4.0.tsv)

[Recompute the results](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#trial-data)
