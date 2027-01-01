---
title: Whisper
description: Speed, word errors and memory of eight Whisper models in transcribe.blood and four other engines, on an Apple M4 Pro.
searchTitle: Whisper benchmarks | transcribe.blood
full: true
icon: box
image: /benchmarks/whisper-base-en.png
imageAlt: Whisper base.en on an Apple M4 Pro. For 23 min 52 s of English, transcribe.blood v0.4.0 took 1.58 s, blood-stt v0.1.0 took 1.99 s and whisper.blood v2 took 2.32 s.
---

- **Speed:** transcribe.blood was the fastest engine in every speed test. It ran Whisper base.en at up to 905× real time.
- **Accuracy:** it made the fewest word errors on the five long files, tied with whisper.blood on base.en. Other engines made fewer on whispered speech and with large-v3-turbo.
- **Memory:** it used less than the other engines that decode in parallel. transcribe.cpp used the least.

Each test uses the same recordings and weights in every engine. Bold marks the fastest engine, or the lowest error rate where we didn’t compare speed. [Test setup](/benchmarks/compare/#file-method) · [v0.4.0 and v0.3.0 compared](/benchmarks/0.4.0/#loaded-models)

::include(target/results/whisper.md){cwd}

## Earlier builds [#earlier]

We also compared Whisper base with transcribe.cpp on builds before v0.4.0. Both engines returned the same text. See the [builds and method](/benchmarks/compare/#method).

:::details[Single files and multiple windows]{#whisper-update}
Twenty pairs per recording on `0eb0d1e`, with ten repeats per engine order. All 60 paired runs matched on text, language, timestamps and fallback decisions.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Whisper<small>[JFK](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/samples/jfk.wav) · 11.0 s · en</small> | **48 ms**<small>p95 **50 ms**</small> | 66 ms<small>p95 69 ms</small> | 27% · 18 ms<small>p95 28% · 19 ms</small><small>Blood faster</small> |
| Whisper<small>Spanish · 9.72 s · auto</small> | **52 ms**<small>p95 **52 ms**</small> | 79 ms<small>p95 82 ms</small> | 34% · 27 ms<small>p95 37% · 30 ms</small><small>Blood faster</small> |
| Whisper<small>English · 35.33 s · 2 windows</small> | **150 ms**<small>p95 **151 ms**</small> | 237 ms<small>p95 239 ms</small> | 37% · 87 ms<small>p95 37% · 88 ms</small><small>Blood faster</small> |

Blood finished first in all 20/20 pairs on every file (paired median −18.5 ms on JFK, −27.5 ms on Spanish auto, −86.9 ms on the 35.33 s two-window file). Peak RSS was 74–79 MiB in Blood versus 197–203 MiB in C++.
:::

:::details[35 short English clips]{#cohere-whisper}
Six alternating rounds on `0eb0d1e` after a full warmup pass (162.8 s of audio). All paired calls matched on text, detected language and status.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>8fb9f66 / 0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Whisper base<small>35 English clips · en (0eb0d1e)</small> | **99.8×** | 78.6× | 27.0%<small>Blood faster</small> |
| Whisper base<small>35 English clips · auto (0eb0d1e)</small> | **104.8×** | 76.6× | 36.8%<small>Blood faster</small> |

| Median time per file<small>Lower is better</small> | transcribe.blood<small>8fb9f66 / 0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Whisper base<small>en · 6 rounds (0eb0d1e)</small> | **45 ms**<small>p95 **61 ms**</small> | 57 ms<small>p95 80 ms</small> | 21% · 12 ms<small>p95 24% · 19 ms</small><small>Blood faster</small> |
| Whisper base<small>auto · 6 rounds (0eb0d1e)</small> | **43 ms**<small>p95 **55 ms**</small> | 57 ms<small>p95 81 ms</small> | 25% · 14 ms<small>p95 32% · 26 ms</small><small>Blood faster</small> |

Blood finished first in 206/210 pairs with `en` and 210/210 with `auto`. Both engines made 20 errors in 444 words (4.50%).
:::

:::details[Dictation at speaking speed]{#paced-offline}
Twelve English clips replayed at speaking speed across two balanced rounds (24 pairs) on `0eb0d1e`. Recognition started when the recording stopped. Text and language matched in every pair.

| Median wait<small>From last sample</small> | transcribe.blood<small>c4da65c / 0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Whisper base<small>en · 12 clips × 2 (0eb0d1e)</small> | **72 ms**<small>p95 **100 ms**</small> | 86 ms<small>p95 119 ms</small> | 16% · 14 ms<small>p95 16% · 19 ms</small><small>Blood faster</small> |
| Whisper base<small>auto · 12 clips × 2 (0eb0d1e)</small> | **65 ms**<small>p95 **93 ms**</small> | 93 ms<small>p95 115 ms</small> | 30% · 28 ms<small>p95 19% · 22 ms</small><small>Blood faster</small> |

Blood finished first in 22/24 pairs with `en` (−16.8 ms) and 22/24 with `auto` (−28.4 ms).
:::

:::details[First release]{#multilingual}
We repeated each recording ten times per engine order and timed the native call.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Whisper<small>[JFK](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/samples/jfk.wav) · 11 s</small> | **62 ms**<small>p95 **63 ms**</small> | 68 ms<small>p95 69 ms</small> | 9% · 6 ms<small>p95 9% · 6 ms</small><small>Blood faster</small> |
| Whisper<small>Spanish · 9.72 s</small> | **70 ms**<small>p95 **73 ms**</small> | 80 ms<small>p95 83 ms</small> | 13% · 10 ms<small>p95 12% · 10 ms</small><small>Blood faster</small> |
| Whisper<small>English · 35.33 s</small> | **226 ms**<small>p95 **229 ms**</small> | 242 ms<small>p95 244 ms</small> | 7% · 16 ms<small>p95 6% · 15 ms</small><small>Blood faster</small> |
:::

:::details[Error rates by language]{#samples}
One [FLEURS](https://huggingface.co/datasets/google/fleurs) clip per language. The samples are too small to compare languages.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Whisper · Japanese<small>1 file · 38 characters</small> | 13.16%<small>5 edits</small> | 13.16%<small>5 edits</small> | 0.00 pp<small>Same rate</small> |
| Whisper · Korean<small>1 file · 36 characters</small> | 38.89%<small>14 edits</small> | 38.89%<small>14 edits</small> | 0.00 pp<small>Same rate</small> |
| Whisper · Indonesian<small>1 file · 92 characters</small> | 1.09%<small>1 edit</small> | 1.09%<small>1 edit</small> | 0.00 pp<small>Same rate</small> |
| Whisper · Mandarin<small>1 file · 75 characters</small> | 93.33%<small>70 edits</small> | 93.33%<small>70 edits</small> | 0.00 pp<small>Same rate</small> |
:::

Trial data · [Single files](/data/whisper-0eb0d1e.tsv) · [English clips](/data/cohere-whisper-8fb9f66.tsv) · [First release](/data/checkpoints-c81a4de.tsv)
