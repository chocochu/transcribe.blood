---
title: Cohere
description: Speed and word errors of Cohere Transcribe 2 and 2 Nano in transcribe.blood, blood-stt and transcribe.cpp, on an Apple M4 Pro.
searchTitle: Cohere Transcribe benchmarks | transcribe.blood
icon: box
---

- **Speed:** transcribe.blood ran Cohere 2 Nano at 202× to 230× real time, about 1.7× as fast as transcribe.cpp.
- **Accuracy:** both made the same number of word errors in English, French and Spanish. blood-stt made two fewer in English and in French.
- **Cohere 2.0:** we tested the larger model on an earlier build. It ran 1.4× as fast as in transcribe.cpp.

Each test uses the same recordings and weights in every engine. [Test setup](/benchmarks/compare/#file-method) · [v0.4.0 and v0.3.0 compared](/benchmarks/0.4.0/#loaded-models)

::include(target/results/cohere.md){cwd}

## Earlier builds [#earlier]

These tests include the larger Cohere 2.0 model. We ran 35 English clips (162.8 s) through build `8fb9f66` in six alternating rounds after a full warmup pass. All paired calls matched on text, detected language and status. See the [builds and method](/benchmarks/compare/#method).

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>8fb9f66 / 0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Cohere Nano<small>35 English clips · en</small> | **163.0×** | 108.9× | 49.7%<small>Blood faster</small> |
| Cohere Nano<small>35 English clips · auto</small> | **162.6×** | 109.0× | 49.2%<small>Blood faster</small> |
| Cohere 2.0<small>35 English clips · en</small> | **54.1×** | 38.9× | 39.1%<small>Blood faster</small> |

:::details[Time per file]{#cohere-whisper}
| Median time per file<small>Lower is better</small> | transcribe.blood<small>8fb9f66 / 0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Cohere Nano<small>en · 6 rounds</small> | **25 ms**<small>p95 **45 ms**</small> | 39 ms<small>p95 68 ms</small> | 36% · 14 ms<small>p95 34% · 23 ms</small><small>Blood faster</small> |
| Cohere Nano<small>auto · 6 rounds</small> | **25 ms**<small>p95 **47 ms**</small> | 38 ms<small>p95 69 ms</small> | 34% · 13 ms<small>p95 32% · 22 ms</small><small>Blood faster</small> |
| Cohere 2.0<small>en · 6 rounds</small> | **73 ms**<small>p95 **140 ms**</small> | 106 ms<small>p95 192 ms</small> | 31% · 33 ms<small>p95 27% · 52 ms</small><small>Blood faster</small> |

Blood finished first in 210/210 Nano pairs with `en` and with `auto`, and in 209/210 Cohere 2.0 pairs.
:::

:::details[Dictation at speaking speed]{#paced-offline}
Twelve English clips replayed at speaking speed across two balanced rounds (24 pairs) with bounded Metal residency (`c4da65c`). Recognition started when the recording stopped. Text and language matched in every pair.

| Median wait<small>From last sample</small> | transcribe.blood<small>c4da65c / 0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Cohere Nano<small>en · 12 clips × 2 (c4da65c)</small> | **50 ms**<small>p95 123 ms</small> | 62 ms<small>p95 **88 ms**</small> | 19% · 12 ms<small>Blood faster</small><small>p95 40% · 35 ms, slower</small> |
| Cohere 2.0<small>en · 12 clips × 2 (c4da65c)</small> | **101 ms**<small>p95 **191 ms**</small> | 135 ms<small>p95 234 ms</small> | 25% · 34 ms<small>p95 18% · 43 ms</small><small>Blood faster</small> |

Blood finished first in 24/24 Cohere 2.0 pairs (−26.3 ms; C ABI 90 vs 127 ms) and 17/24 Nano pairs (−8.9 ms).
:::

:::details[Error rates]{#cohere-whisper-score}
Scored once per recording against the same 444 reference words as Parakeet Unified and Qwen3-ASR.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>8fb9f66</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Cohere Nano<small>35 clips · en or auto · 444 words</small> | 1.58%<small>7 edits</small> | 1.58%<small>7 edits</small> | 0.00 pp<small>Same rate</small> |
| Cohere 2.0<small>35 clips · en · 444 words</small> | 2.25%<small>10 edits</small> | 2.25%<small>10 edits</small> | 0.00 pp<small>Same rate</small> |
:::

[Trial data](/data/cohere-whisper-8fb9f66.tsv)
