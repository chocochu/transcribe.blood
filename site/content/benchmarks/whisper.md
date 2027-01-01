---
title: Whisper
description: Speed, word errors and memory of eight Whisper models in transcribe.blood and four other engines, on an Apple M4 Pro.
searchTitle: Whisper benchmarks | transcribe.blood
full: true
icon: box
image: /benchmarks/whisper-base-en.png
imageAlt: Whisper base.en on an Apple M4 Pro. For 23 min 52 s of English, transcribe.blood v0.4.0 took 1.58 s, blood-stt v0.1.0 took 1.99 s and whisper.blood v2 took 2.32 s.
---

::stats[whisper]

Fastest in every speed test, with the lowest WER on long files. Other engines had lower WER on whispered speech and `large-v3-turbo`; `transcribe.cpp` used less memory on long files. [Test setup](/benchmarks/compare/#file-method) · [Compare engines](/benchmarks/compare/?model=Whisper)

::include(target/results/whisper.md){cwd}