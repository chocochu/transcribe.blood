---
title: Overview
description: The best results of transcribe.blood across speed, latency, accuracy and RAM usage, next to competing engines on the same Apple M4 Pro.
searchTitle: Speech to text benchmarks | transcribe.blood
icon: zap
image: /benchmarks/whisper-base-en.png
imageAlt: Whisper base.en on an Apple M4 Pro. For 23 min 52 s of English, transcribe.blood v0.4.0 took 1.58 s, blood-stt v0.1.0 took 1.99 s and whisper.blood v2 took 2.32 s.
---

::stats[overview]

Measured on an Apple M4 Pro (48 GB) using the same recordings and model weights across all five engines: fastest in <span class="gain">:var[speed_wins]</span> file speed tests and <span class="gain">:var[latency_wins]</span> per-clip latency tests, equal or lowest error rate in <span class="gain">:var[accuracy_best]</span> comparisons, and lowest RAM footprint when serving a loaded model.

## Best results [#best]

:::tabs
::tab[Speed]{#speed icon=zap}
Audio duration ÷ processing time · higher is faster · fastest in :var[speed_wins] file comparisons.

::best[speed-whisper](/benchmarks/whisper/#test-files3)

::best[speed-tinyasr](/benchmarks/tinyasr/#test-files5)

::best[speed-cohere](/benchmarks/cohere/#test-en55)

::best[speed-parakeet](/benchmarks/parakeet/#test-en55)

::best[speed-qwen](/benchmarks/qwen/#test-earnings)

[Compare all speed results](/benchmarks/compare/?metric=speed)

::tab[Latency]{#latency icon=clock}
Live dictation wait from last sound to final text (:var[wait_wins] fastest or tied within 1 ms) and median per-clip response on loaded models (:var[latency_wins] fastest) · lower is faster.

::best[latency-qwen](/benchmarks/qwen/#test-short-live)

::best[latency-tinyasr](/benchmarks/tinyasr/#test-release)

::best[latency-parakeet](/benchmarks/parakeet/#test-short-live)

::best[latency-whisper](/benchmarks/whisper/#test-read)

::best[latency-cohere](/benchmarks/cohere/#test-en55)

[Compare all live wait results](/benchmarks/compare/?metric=wait) · [All per-clip timings](/benchmarks/compare/?metric=speed)

::tab[Accuracy]{#accuracy icon=check}
Errors per 100 reference units (WER / CER) on identical model weights · lower is better · equal or lowest in :var[accuracy_best] comparisons.

::best[accuracy-whisper](/benchmarks/whisper/#test-files5)

::best[accuracy-parakeet](/benchmarks/parakeet/#test-en55)

::best[accuracy-tinyasr](/benchmarks/tinyasr/#test-en55)

::best[accuracy-cohere](/benchmarks/cohere/#test-es40)

::best[accuracy-qwen](/benchmarks/qwen/#test-cantonese)

[Compare all accuracy results](/benchmarks/compare/?metric=error)

::tab[RAM usage]{#ram icon=cpu}
Peak physical memory footprint including Metal GPU allocations · lower is better. Lowest of all five engines when serving a loaded model; lowest among parallel decoders on long files.

::best[ram-small-loaded](/benchmarks/whisper/#test-serving)

::best[ram-base-loaded](/benchmarks/whisper/#test-serving)

::best[ram-base-files](/benchmarks/whisper/#test-files5)

::best[ram-small-files](/benchmarks/whisper/#test-files5)

::best[ram-tinyasr-files](/benchmarks/tinyasr/#test-files5)

[Compare all memory results](/benchmarks/compare/?metric=memory) · [Loaded serving details](/benchmarks/whisper/#test-serving)
:::

:::details[Notes on methodology]
- **Speed** is audio duration ÷ processing time. Whisper and TinyASR bars include process startup and model load; Cohere, Parakeet and Qwen3-ASR used a loaded model.
- **Latency** shows live dictation wait from last audio sample to final text (Qwen3-ASR, TinyASR, Parakeet Unified) and median per-clip response on a loaded model (Whisper, Cohere).
- **Accuracy** compares WER / CER on identical model weights across engines.
- **RAM usage** measures peak macOS physical footprint including Metal GPU allocations. Loaded-model cards come from the [repeated-request serving test](/benchmarks/whisper/#test-serving); long-file cards come from the 5-file LibriSpeech benchmark.
- Summary counts exclude the 3-file subset because those speakers also appear in the 5-file test. Qwen3-ASR and Parakeet Unified use one v0.4.0 pass against [saved C++ runs](/benchmarks/compare/#file-method).
:::

## Tradeoffs [#tradeoffs]

:::warning[Where other engines did better]
- **Whispered speech:** `whisper.cpp` and `transcribe.cpp` had lower WER on [English Whisper models](/benchmarks/whisper/#test-whispered).
- **Whisper large-v3-turbo:** both also had lower WER in [English, French and Spanish](/benchmarks/whisper/#test-en55).
- **Long-file memory:** `transcribe.cpp` used less RAM on [long Whisper files](/benchmarks/whisper/#test-files5) (running serially at 4.4×–6.1× lower speed), and `blood-stt` used less RAM on [long TinyASR files](/benchmarks/tinyasr/#test-files5); parallel decoding trades memory for speed.
:::

[Compare all engines](/benchmarks/compare/) · [v0.3.0 → v0.4.0](/benchmarks/0.4.0/) · [Download TSV](/data/benchmarks.tsv)
