---
title: Cohere
description: Speed and word errors of Cohere Transcribe 2 Nano in transcribe.blood and transcribe.cpp, on an Apple M4 Pro.
searchTitle: Cohere Transcribe benchmarks | transcribe.blood
icon: box
---

::stats[cohere]

Runs at 202×–230× real time on Metal—1.7× faster than `transcribe.cpp` with identical WER across all three languages. [Test setup](/benchmarks/compare/#file-method) · [Compare engines](/benchmarks/compare/?model=Cohere)

::include(target/results/cohere.md){cwd}