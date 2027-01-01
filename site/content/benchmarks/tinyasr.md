---
title: TinyASR
description: Speed, live dictation, word errors and memory of TinyASR on the CPU in transcribe.blood and blood-stt, on an Apple M4 Pro.
searchTitle: TinyASR benchmarks | transcribe.blood
icon: box
---

::stats[tinyasr]

CPU-only models running 1.6× to 2.3× faster than `blood-stt` with equal or lower WER in every test. Uses more RAM on long files (657 vs 564 MiB). [Test setup](/benchmarks/compare/#file-method) · [Compare engines](/benchmarks/compare/?model=TinyASR)

::include(target/results/tinyasr.md){cwd}