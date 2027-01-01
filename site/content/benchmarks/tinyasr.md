---
title: TinyASR
description: Speed, live dictation, word errors and memory of TinyASR on the CPU in transcribe.blood and blood-stt, on an Apple M4 Pro.
searchTitle: TinyASR benchmarks | transcribe.blood
icon: box
---

- **Speed:** transcribe.blood ran 1.6× to 2.3× as fast as blood-stt in every speed test. Both engines ran it on the CPU.
- **Accuracy:** it made as many word errors or fewer on every set of recordings.
- **Dictation:** when speech ended at the last sound, final text arrived in 43 ms, against 103 ms. With a natural pause, both engines finished in about 1 ms.
- **Memory:** it used more on long files, 657 MiB against 564 MiB.

Only these two engines run TinyASR. Each test uses the same recordings and weights. [Test setup](/benchmarks/compare/#file-method) · [v0.4.0 and v0.3.0 compared](/benchmarks/0.4.0/#live)

::include(target/results/tinyasr.md){cwd}
