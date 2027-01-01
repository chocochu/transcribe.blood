---
title: Overview
description: The best result of each model family in transcribe.blood, next to other engines on the same Apple M4 Pro.
searchTitle: Speech to text benchmarks | transcribe.blood
icon: zap
image: /benchmarks/whisper-base-en.png
imageAlt: Whisper base.en on an Apple M4 Pro. For 23 min 52 s of English, transcribe.blood v0.4.0 took 1.58 s, blood-stt v0.1.0 took 1.99 s and whisper.blood v2 took 2.32 s.
---

Fastest in <span class="gain">:var[speed_wins]</span> [file speed comparisons](/benchmarks/compare/) on an Apple M4 Pro (48 GB), using the same recordings and model weights across all five engines.

## Best results [#best]

::best[whisper](/benchmarks/whisper/)

::best[tinyasr](/benchmarks/tinyasr/)

::best[cohere](/benchmarks/cohere/)

::best[parakeet](/benchmarks/parakeet/)

::best[qwen](/benchmarks/qwen/)

:::details[Notes on timing]
- **Speed** is audio duration ÷ processing time. Whisper and TinyASR bars include process startup and model load; Cohere and Parakeet used a loaded model.
- **Qwen3-ASR** shows live dictation wait from last audio sample to final text (lower is better).
- The win count excludes the 3-file subset above because those speakers also appear in the 5-file test. Qwen3-ASR and Parakeet Unified use one v0.4.0 pass against [saved C++ runs](/benchmarks/compare/#file-method).
:::

## Tradeoffs [#tradeoffs]

:::warning[Where other engines did better]
- **Whispered speech:** `whisper.cpp` and `transcribe.cpp` had lower WER on [English Whisper models](/benchmarks/whisper/#test-whispered).
- **Whisper large-v3-turbo:** both also had lower WER in [English, French and Spanish](/benchmarks/whisper/#test-en55).
- **Memory:** `transcribe.cpp` used less RAM on [long files](/benchmarks/whisper/#test-files5); parallel decoding trades memory for speed.
:::

[Compare all engines](/benchmarks/compare/) · [v0.3.0 → v0.4.0](/benchmarks/0.4.0/) · [Download TSV](/data/benchmarks.tsv)