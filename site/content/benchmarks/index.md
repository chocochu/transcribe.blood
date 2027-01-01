---
title: Benchmark overview
description: The best result of each model family in transcribe.blood, next to other engines on the same Apple M4 Pro.
searchTitle: Speech to text benchmarks | transcribe.blood
icon: zap
image: /benchmarks/whisper-base-en.png
imageAlt: Whisper base.en on an Apple M4 Pro. For 23 min 52 s of English, transcribe.blood v0.4.0 took 1.58 s, blood-stt v0.1.0 took 1.99 s and whisper.blood v2 took 2.32 s.
---

transcribe.blood v0.4.0 was fastest in **:var[speed_wins] [file speed comparisons](/benchmarks/compare/)** with timings from at least two engines. We used the same recordings and model weights for each comparison on an Apple M4 Pro with 48 GB of memory.

## Best results [#best]

::best[whisper](/benchmarks/whisper/)

::best[tinyasr](/benchmarks/tinyasr/)

::best[cohere](/benchmarks/cohere/)

::best[parakeet](/benchmarks/parakeet/)

::best[qwen](/benchmarks/qwen/)

Speed is audio duration divided by processing time. The first two tests include startup and model loading. Cohere and Parakeet used a loaded model. For Qwen3-ASR we measured the wait from the last audio sample to the final transcript.

The count above excludes the three-file subset shown here because those recordings also appear in the five-file test. Qwen3-ASR and Parakeet Unified use one v0.4.0 pass and [previously recorded C++ results](/benchmarks/compare/#file-method).

## Choose a model [#models]

These models transcribed the same [FLEURS](https://huggingface.co/datasets/google/fleurs) clips in transcribe.blood v0.4.0: 55 in English, 43 in French and 40 in Spanish. Word errors are per 100 words, so lower is better. Bold marks the best in each column. A dash means we didn’t test that language.

::include(target/results/models.md){cwd}

We haven’t run Qwen3-ASR or the English-only Whisper models on these clips with comparable timings. See [Qwen3-ASR](/benchmarks/qwen/) and [Whisper](/benchmarks/whisper/).

## Where other engines did better [#tradeoffs]

- **Whispered speech:** whisper.cpp and transcribe.cpp made fewer word errors with the [English Whisper models](/benchmarks/whisper/#test-whispered).
- **Whisper large-v3-turbo:** both also made fewer errors with this model in [English, French and Spanish](/benchmarks/whisper/#test-en55).
- **Memory:** transcribe.cpp used the least on [long files](/benchmarks/whisper/#test-files5). Decoding in parallel makes transcribe.blood faster but takes more memory.

[Compare all engines in one table](/benchmarks/compare/) · [What changed in v0.4.0](/benchmarks/0.4.0/) · [Download the results (TSV)](/data/benchmarks.tsv)
