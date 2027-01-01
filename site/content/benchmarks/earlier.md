---
title: v0.1.0 and transcribe.cpp
description: Earlier tests of dictation, files, accuracy and size against transcribe.cpp v0.6.0.
searchTitle: v0.1.0 and transcribe.cpp | transcribe.blood
icon: history
---

We ran transcribe.blood v0.1.0 alpha and transcribe.cpp v0.6.0 on the same M4 Pro with identical audio and weights. Voice activity detection was off. The tables include updated Parakeet results from `57fe6d9`, Cohere file results from `8fb9f66` and Whisper results from `0eb0d1e`.

## Dictation [#dictation]

We replayed audio at speaking speed and timed the wait from the last sample to final text.

| Median wait<small>From last sample</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen3-ASR<small>35 English clips · auto</small> | **93 ms**<small>p95 **202 ms**</small> | 350 ms<small>p95 1,136 ms</small> | 73% · 257 ms<small>p95 82% · 934 ms</small><small>Blood faster</small> |
| Parakeet Unified<small>35 English clips</small> | **54 ms**<small>p95 **97 ms**</small> | 62 ms<small>p95 147 ms</small> | 13% · 8 ms<small>p95 34% · 50 ms</small><small>Blood faster</small> |
| Qwen HK<small>69 Cantonese–English clips</small> | **79 ms**<small>p95 **137 ms**</small> | 234 ms<small>p95 505 ms</small> | 66% · 155 ms<small>p95 73% · 368 ms</small><small>Blood faster</small> |

:::details[Qwen3-ASR on new speakers and longer recordings]{#qwen-english}
LibriSpeech test-other uses new speakers. The Earnings22 excerpts come from six calls.

| Median wait<small>From last sample</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) other<small>33 clips · 2–9 s</small> | **77 ms**<small>p95 **129 ms**</small> | 354 ms<small>p95 724 ms</small> | 78% · 277 ms<small>p95 82% · 595 ms</small><small>Blood faster</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22)<small>18 clips · 12–30 s</small> | **293 ms**<small>p95 **601 ms**</small> | 1,265 ms<small>p95 2,190 ms</small> | 77% · 972 ms<small>p95 73% · 1589 ms</small><small>Blood faster</small> |

transcribe.blood finished first in all 172 pairs across the three English sets. Text and language matched every time.
:::

:::details[Qwen3-ASR repeat with both clients rebuilt]{#qwen-repeat}
The original clients targeted different macOS versions. We rebuilt both from one revision for macOS 27.3.

| Median wait<small>From last sample</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Short dictation<small>35 English clips</small> | **75 ms**<small>p95 **147 ms**</small> | 323 ms<small>p95 797 ms</small> | 77% · 248 ms<small>p95 82% · 650 ms</small><small>Blood faster</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22)<small>18 excerpts</small> | **282 ms**<small>p95 **437 ms**</small> | 1,200 ms<small>p95 2,254 ms</small> | 77% · 918 ms<small>p95 81% · 1817 ms</small><small>Blood faster</small> |

transcribe.blood finished first in all 106 pairs. Text and language matched the original run.
:::

:::details[Trial setup and results]{#parakeet}
| Result | Value |
| --- | --- |
| Paired wins | 70/70 base Qwen3-ASR · 74/105 Unified · 136/138 Qwen HK (rotated engine orders) |
| First words (Qwen) | 883 ms in Blood vs 904 ms in C++ (median) |
| Preview cadence | 20 ms audio frames · Qwen requests a preview every 400 ms |
| Preview matched final text | 50/70 Qwen trials in Blood vs 23/70 in C++ by the last audio sample |
| Scope | Includes queueing and final processing. Excludes microphone hardware, voice detection and text insertion. |
:::

:::details[Live, offline and streaming modes]{#modes}
Live mode works as you speak. Offline mode starts when recording stops. Unified streaming skips the final pass.

| Median wait<small>From last sample</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>Live</small> | **79 ms**<small>p95 **137 ms**</small> | 234 ms<small>p95 505 ms</small> | 66% · 155 ms<small>p95 73% · 368 ms</small><small>Blood faster</small> |
| Qwen HK<small>Offline</small> | **188 ms**<small>p95 **353 ms**</small> | 226 ms<small>p95 393 ms</small> | 17% · 38 ms<small>p95 10% · 40 ms</small><small>Blood faster</small> |
| Parakeet Unified<small>Live</small> | **54 ms**<small>p95 **97 ms**</small> | 62 ms<small>p95 147 ms</small> | 13% · 8 ms<small>p95 34% · 50 ms</small><small>Blood faster</small> |
| Parakeet Unified<small>Offline</small> | 77 ms<small>p95 119 ms</small> | **70 ms**<small>p95 **108 ms**</small> | 10% · 7 ms<small>p95 10% · 11 ms</small><small>Blood slower</small> |
| Parakeet Unified<small>Streaming</small> | **38 ms**<small>p95 **63 ms**</small> | 51 ms<small>p95 104 ms</small> | 25% · 13 ms<small>p95 39% · 41 ms</small><small>Blood faster</small> |

Skipping Unified’s final pass raised word errors from 7 to 10 in 444 words. Qwen HK used 204 ms of GPU time per second of audio live and 42 ms offline.
:::

:::details[Paced offline dictation (Cohere & Whisper)]{#paced-offline}
Twelve duration-stratified English clips replayed at speaking speed across two balanced rounds (24 pairs) with bounded Metal residency (`c4da65c`) and Whisper’s GPU greedy decoder (`0eb0d1e`). Text and language matched in every pair.

| Median wait<small>From last sample</small> | transcribe.blood<small>c4da65c / 0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Cohere Nano<small>en · 12 clips × 2 (c4da65c)</small> | **50 ms**<small>p95 123 ms</small> | 62 ms<small>p95 **88 ms**</small> | 19% · 12 ms<small>Blood faster</small><small>p95 40% · 35 ms, slower</small> |
| Cohere 2.0<small>en · 12 clips × 2 (c4da65c)</small> | **101 ms**<small>p95 **191 ms**</small> | 135 ms<small>p95 234 ms</small> | 25% · 34 ms<small>p95 18% · 43 ms</small><small>Blood faster</small> |
| Whisper base<small>en · 12 clips × 2 (0eb0d1e)</small> | **72 ms**<small>p95 **100 ms**</small> | 86 ms<small>p95 119 ms</small> | 16% · 14 ms<small>p95 16% · 19 ms</small><small>Blood faster</small> |
| Whisper base<small>auto · 12 clips × 2 (0eb0d1e)</small> | **65 ms**<small>p95 **93 ms**</small> | 93 ms<small>p95 115 ms</small> | 30% · 28 ms<small>p95 19% · 22 ms</small><small>Blood faster</small> |

Blood finished first in 24/24 Cohere 2.0 (paired −26.3 ms; C ABI 90 vs 127 ms), 17/24 Cohere Nano (−8.9 ms), 22/24 Whisper en (−16.8 ms) and 22/24 Whisper auto (−28.4 ms) pairs.
:::

## Transcription [#transcription]

We processed 26.16 hours one file at a time. Speed is audio duration divided by processing time.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>[LibriSpeech](https://www.openslr.org/12/) clean · 2,620 files</small> | **121.1×** | 117.3× | 3.2%<small>Blood faster</small> |
| Qwen HK<small>[Common Voice](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2) · 17,400 files</small> | **28.2×** | 22.9× | 23.1%<small>Blood faster</small> |

On LibriSpeech files lasting nine seconds or more, transcribe.cpp was faster.

:::details[Base Qwen3-ASR on the same English audio]{#qwen-files}
We ran each file twice through the same C client with automatic language detection.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) clean<small>35 short clips</small> | **21.2×** | 17.9× | 18.4%<small>Blood faster</small> |
| [LibriSpeech](https://www.openslr.org/12/) other<small>33 clips · 2–9 s</small> | **20.5×** | 16.6× | 23.5%<small>Blood faster</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22)<small>18 clips · 12–30 s</small> | **27.9×** | 24.2× | 15.3%<small>Blood faster</small> |

Qwen can verify words predicted during dictation. With a complete file, it starts from scratch.
:::

:::details[Time per file and test order]{#full}
We ran on AC power and reversed engine and recording order between passes.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>17,400 files · 2 passes</small> | **138 ms**<small>p95 **269 ms**</small> | 173 ms<small>p95 318 ms</small> | 20% · 35 ms<small>p95 15% · 49 ms</small><small>Blood faster</small> |
| Parakeet Unified<small>2,620 files · 4 passes</small> | **49 ms**<small>p95 132 ms</small> | 54 ms<small>p95 **126 ms**</small> | 9% · 5 ms<small>Blood faster</small><small>p95 5% · 6 ms, slower</small> |

We timed recognition from audio in memory to final text, excluding loading, file access and printing.

For the 717 longer LibriSpeech files, Blood ran at 134.6× and C++ at 139.7×. We chose the nine-second cutoff after seeing the initial results.
:::

:::details[The 104 short files used for tuning]{#files}
Qwen HK ran twice per engine order; Unified ran nine rounds on `57fe6d9`.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>35 English clips</small> | **109.6×** | 80.2× | 36.7%<small>Blood faster</small> |
| Qwen HK<small>69 Cantonese–English clips</small> | **23.8×** | 20.0× | 19.0%<small>Blood faster</small> |

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>69 files · under 9 s</small> | **166 ms**<small>p95 **309 ms**</small> | 198 ms<small>p95 353 ms</small> | 16% · 32 ms<small>p95 12% · 44 ms</small><small>Blood faster</small> |
| Parakeet Unified<small>35 files · under 9 s</small> | **37 ms**<small>p95 **70 ms**</small> | 48 ms<small>p95 116 ms</small> | 23% · 11 ms<small>p95 40% · 46 ms</small><small>Blood faster</small> |

transcribe.blood finished first in 269/276 Qwen HK trials and 315/315 Unified trials.
:::

:::details[Parakeet after v0.1.0 (files, unpaced streaming & TDT)]{#parakeet-update}
Nine rotated rounds on `57fe6d9` comparing the current build (cached encoder tables and concurrent projections) against `2fb861b` and transcribe.cpp v0.6.0. All transcripts matched.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>57fe6d9</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>Files · 35 clips (109.6×)</small> | **37 ms**<small>p95 **70 ms**</small> | 48 ms<small>p95 116 ms</small> | 23% · 11 ms<small>p95 40% · 46 ms</small><small>Blood faster</small> |
| Parakeet Unified<small>Unpaced streaming · 35 clips</small> | **476 ms**<small>p95 **1,610 ms**</small> | 727 ms<small>p95 2,441 ms</small> | 35% · 251 ms<small>p95 34% · 831 ms</small><small>Blood faster</small> |
| Parakeet TDT<small>Files · 10 clips, 6 languages (115.9×)</small> | **87 ms**<small>p95 274 ms</small> | 88 ms<small>p95 **271 ms**</small> | 1% · 1 ms<small>Blood faster</small><small>p95 1% · 3 ms, slower</small> |

Against the previous Blood build (`2fb861b`), total time fell 3.6% on Unified files, 6.6% on unpaced streaming and 1.0% on TDT. Blood finished first in all 315/315 Unified file and 315/315 unpaced streaming pairs against C++.
:::

:::details[Cohere Transcribe 2 and Whisper base (35 English clips)]{#cohere-whisper}
Six alternating rounds after a full warmup pass on the same 35 English clips (162.8 s): Cohere on `8fb9f66` and Whisper on `0eb0d1e` (after GPU greedy token picking, pipelining and Metal kernel optimizations). All paired calls matched on text, detected language and status.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>8fb9f66 / 0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Cohere Nano<small>35 English clips · en</small> | **163.0×** | 108.9× | 49.7%<small>Blood faster</small> |
| Cohere Nano<small>35 English clips · auto</small> | **162.6×** | 109.0× | 49.2%<small>Blood faster</small> |
| Cohere 2.0<small>35 English clips · en</small> | **54.1×** | 38.9× | 39.1%<small>Blood faster</small> |
| Whisper base<small>35 English clips · en (0eb0d1e)</small> | **99.8×** | 78.6× | 27.0%<small>Blood faster</small> |
| Whisper base<small>35 English clips · auto (0eb0d1e)</small> | **104.8×** | 76.6× | 36.8%<small>Blood faster</small> |

| Median time per file<small>Lower is better</small> | transcribe.blood<small>8fb9f66 / 0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Cohere Nano<small>en · 6 rounds</small> | **25 ms**<small>p95 **45 ms**</small> | 39 ms<small>p95 68 ms</small> | 36% · 14 ms<small>p95 34% · 23 ms</small><small>Blood faster</small> |
| Cohere Nano<small>auto · 6 rounds</small> | **25 ms**<small>p95 **47 ms**</small> | 38 ms<small>p95 69 ms</small> | 34% · 13 ms<small>p95 32% · 22 ms</small><small>Blood faster</small> |
| Cohere 2.0<small>en · 6 rounds</small> | **73 ms**<small>p95 **140 ms**</small> | 106 ms<small>p95 192 ms</small> | 31% · 33 ms<small>p95 27% · 52 ms</small><small>Blood faster</small> |
| Whisper base<small>en · 6 rounds (0eb0d1e)</small> | **45 ms**<small>p95 **61 ms**</small> | 57 ms<small>p95 80 ms</small> | 21% · 12 ms<small>p95 24% · 19 ms</small><small>Blood faster</small> |
| Whisper base<small>auto · 6 rounds (0eb0d1e)</small> | **43 ms**<small>p95 **55 ms**</small> | 57 ms<small>p95 81 ms</small> | 25% · 14 ms<small>p95 32% · 26 ms</small><small>Blood faster</small> |

Blood finished first in 210/210 Cohere Nano (en and auto), 209/210 Cohere 2.0, 206/210 Whisper (en) and 210/210 Whisper (auto) pairs. Peak RSS was 32–50 MiB in Blood versus 155–168 MiB in C++.
:::

:::details[Whisper base after v0.2.0 (single files & multi-window)]{#whisper-update}
Twenty pairs per recording on `0eb0d1e` (`timing.py`, ten repeats per engine order). All 60 paired runs matched on text, language, timestamps and fallback decisions.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>0eb0d1e</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Whisper<small>[JFK](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/samples/jfk.wav) · 11.0 s · en</small> | **48 ms**<small>p95 **50 ms**</small> | 66 ms<small>p95 69 ms</small> | 27% · 18 ms<small>p95 28% · 19 ms</small><small>Blood faster</small> |
| Whisper<small>Spanish · 9.72 s · auto</small> | **52 ms**<small>p95 **52 ms**</small> | 79 ms<small>p95 82 ms</small> | 34% · 27 ms<small>p95 37% · 30 ms</small><small>Blood faster</small> |
| Whisper<small>English · 35.33 s · 2 windows</small> | **150 ms**<small>p95 **151 ms**</small> | 237 ms<small>p95 239 ms</small> | 37% · 87 ms<small>p95 37% · 88 ms</small><small>Blood faster</small> |

Blood finished first in all 20/20 pairs on every file (paired median −18.5 ms on JFK, −27.5 ms on Spanish auto, −86.9 ms on the 35.33 s two-window file). Peak RSS was 74–79 MiB in Blood versus 197–203 MiB in C++.
:::

:::details[Short files by round]{#rounds}
In the first C++ pass, nine Unified calls took over 100 ms. None did in later passes. We kept all trials.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>First · passes 1–2</small> | **23.0×** | 19.8× | 16.2%<small>Blood faster</small> |
| Qwen HK<small>Repeat · passes 3–4</small> | **24.6×** | 20.3× | 21.2%<small>Blood faster</small> |
| Parakeet Unified<small>First · passes 1–2</small> | **104.0×** | 67.4× | 54.3%<small>Blood faster</small> |
| Parakeet Unified<small>Repeat · passes 3–4</small> | **109.0×** | 96.7× | 12.7%<small>Blood faster</small> |
:::

:::details[Parakeet TDT and Whisper]{#multilingual}
We repeated each recording ten times per engine order. TDT includes Python result creation. Whisper times the native call.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| TDT<small>English · 3.64 s</small> | **33 ms**<small>p95 **34 ms**</small> | 43 ms<small>p95 45 ms</small> | 23% · 10 ms<small>p95 24% · 11 ms</small><small>Blood faster</small> |
| TDT<small>German · 11.16 s</small> | **88 ms**<small>p95 **89 ms**</small> | 92 ms<small>p95 94 ms</small> | 4% · 4 ms<small>p95 5% · 5 ms</small><small>Blood faster</small> |
| TDT<small>Russian · 33.84 s</small> | **249 ms**<small>p95 **254 ms**</small> | 265 ms<small>p95 269 ms</small> | 6% · 16 ms<small>p95 6% · 15 ms</small><small>Blood faster</small> |
| Whisper<small>[JFK](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/samples/jfk.wav) · 11 s</small> | **62 ms**<small>p95 **63 ms**</small> | 68 ms<small>p95 69 ms</small> | 9% · 6 ms<small>p95 9% · 6 ms</small><small>Blood faster</small> |
| Whisper<small>Spanish · 9.72 s</small> | **70 ms**<small>p95 **73 ms**</small> | 80 ms<small>p95 83 ms</small> | 13% · 10 ms<small>p95 12% · 10 ms</small><small>Blood faster</small> |
| Whisper<small>English · 35.33 s</small> | **226 ms**<small>p95 **229 ms**</small> | 242 ms<small>p95 244 ms</small> | 7% · 16 ms<small>p95 6% · 15 ms</small><small>Blood faster</small> |
:::

## Longer files [#longer]

We joined clips with pauses and speaker changes. Continuous speech may behave differently.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>Earlier build</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>5 files · 56–58 s</small> | **23.2×** | 21.4× | 8.4%<small>Blood faster</small> |
| Qwen HK<small>2 files · 141–145 s</small> | **20.7×** | 19.8× | 4.5%<small>Blood faster</small> |
| Parakeet Unified<small>3 files · 48–58 s</small> | 123.3× | **137.6×** | 10.4%<small>Blood slower</small> |
| Parakeet Unified<small>1 file · 163 s</small> | 116.3× | **125.7×** | 7.5%<small>Blood slower</small> |

:::details[How longer files affected accuracy]{#joined}
| Error rate<small>vs human transcripts</small> | transcribe.blood<small>Earlier build</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>5 files · 56–58 s · 886 mixed units</small> | 6.32%<small>56 edits</small> | 6.32%<small>56 edits</small> | 0.00 pp<small>Same rate</small> |
| Qwen HK<small>2 files · 141–145 s · 886 mixed units</small> | 17.49%<small>155 edits</small> | 17.49%<small>155 edits</small> | 0.00 pp<small>Same rate</small> |
| Parakeet Unified<small>3 files · 48–58 s · 444 words</small> | 1.58%<small>7 edits</small> | 1.58%<small>7 edits</small> | 0.00 pp<small>Same rate</small> |
| Parakeet Unified<small>1 file · 163 s · 444 words</small> | 2.03%<small>9 edits</small> | 2.48%<small>11 edits</small> | 0.45 pp<small>Blood lower</small> |

Beyond 120 seconds, C++ limits Unified’s context by default. Blood uses the full file. [Compare short clips](#accuracy).
:::

## Download and binary sizes [#footprint]

These earlier sizes exclude model weights and macOS system libraries.

| Size<small>Apple Silicon</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Download<small>.tar.gz</small> | **799 KB**<small>[Homebrew CLI](https://github.com/chocochu/homebrew-tap/releases/tag/transcribe-blood-0.1.0)</small> | 2.82 MB<small>[Libraries only](https://github.com/handy-computer/transcribe.cpp/releases/tag/v0.6.0)</small> | 71.7%<small>2.03 MB less</small> |
| CLI<small>Built from source</small> | **1.67 MB**<small>1 binary</small> | 10.67 MB<small>CLI + 5 dylibs</small> | 84.4%<small>9.01 MB less</small> |
| C library<small>Built from source</small> | **1.16 MB**<small>1 dylib</small> | 10.51 MB<small>5 dylibs</small> | 88.9%<small>9.35 MB less</small> |

The transcribe.cpp Metal archive contains five libraries and no CLI. Compare the CLIs in the second row. Both builds include Metal shaders and required libraries, including ggml for transcribe.cpp.

## Accuracy [#accuracy]

Both engines returned identical text on 41,260 recordings across eight collections.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) clean<small>Unified · 2,620 files · 53,029 words</small> | 1.62%<small>860 edits</small> | 1.62%<small>860 edits</small> | 0.00 pp<small>Same rate</small> |
| [LibriSpeech](https://www.openslr.org/12/) other<small>Unified · 2,939 files · 52,884 words</small> | 3.10%<small>1,640 edits</small> | 3.10%<small>1,640 edits</small> | 0.00 pp<small>Same rate</small> |
| [VoxPopuli](https://github.com/facebookresearch/voxpopuli)<small>Unified · 1,842 files · 44,079 words</small> | 5.76%<small>2,540 edits</small> | 5.76%<small>2,540 edits</small> | 0.00 pp<small>Same rate</small> |
| [AMI](https://groups.inf.ed.ac.uk/ami/corpus/) meetings<small>Unified · 12,643 files · 89,648 words</small> | 9.99%<small>8,958 edits</small> | 9.99%<small>8,958 edits</small> | 0.00 pp<small>Same rate</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22) calls<small>Unified · 2,741 files · 48,899 words</small> | 11.31%<small>5,530 edits</small> | 11.31%<small>5,530 edits</small> | 0.00 pp<small>Same rate</small> |
| [Common Voice](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2)<small>Qwen HK · 16,182 labeled · 167,397 characters</small> | 3.84%<small>6,434 edits</small> | 3.84%<small>6,434 edits</small> | 0.00 pp<small>Same rate</small> |
| [MCE](https://huggingface.co/datasets/AlienKevin/mixed_cantonese_and_english_speech)<small>Qwen HK · 256 files · 6,840 mixed units</small> | 7.89%<small>540 edits</small> | 7.89%<small>540 edits</small> | 0.00 pp<small>Same rate</small> |
| [FLEURS](https://huggingface.co/datasets/google/fleurs) HK<small>Qwen HK · 819 files · 28,997 characters</small> | 5.78%<small>1,676 edits</small> | 5.78%<small>1,676 edits</small> | 0.00 pp<small>Same rate</small> |

We scored 39,048 recordings with usable transcripts. Rates count edits per reference unit. Differences are in percentage points (pp).

:::details[Which files count toward accuracy?]{#public}
The 1,218 unlabeled [Common Voice](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2) files count only toward speed and agreement. On 13,688 labeled files from speakers outside our tuning set, both engines scored 3.67% character error.

Normalization left 990 AMI and four Earnings22 transcripts empty. We excluded them from word error.

We converted Common Voice and FLEURS text to Simplified Chinese. We skipped number conversion on FLEURS because it produced warnings.

Koelony used MCE for training and development. Overlap with our sample is unknown.
:::

:::details[Qwen3-ASR on English speech]{#english-score}
| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) clean<small>35 tuning clips · 444 words</small> | 2.25%<small>10 edits</small> | 2.25%<small>10 edits</small> | 0.00 pp<small>Same rate</small> |
| [LibriSpeech](https://www.openslr.org/12/) other<small>33 new speakers · 452 words</small> | 2.65%<small>12 edits</small> | 2.65%<small>12 edits</small> | 0.00 pp<small>Same rate</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22)<small>18 excerpts · 864 words</small> | 7.06%<small>61 edits</small> | 7.06%<small>61 edits</small> | 0.00 pp<small>Same rate</small> |

We scored each clip once, using the original scorer for tuning clips and Whisper’s English normalizer for the other sets.

Both engines identified the language and matched on text for all eight [transcribe.cpp language samples](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/samples/README.md#language-id-clips-fleurs). One clip per language can’t establish multilingual accuracy.
:::

:::details[Unified and Qwen HK on the 104 tuning clips]{#tuning}
Transcripts matched across engines in both dictation and file transcription.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) clean<small>Unified · 35 clips · 444 words</small> | 1.58%<small>7 edits</small> | 1.58%<small>7 edits</small> | 0.00 pp<small>Same rate</small> |
| [Common Voice](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2)<small>Qwen HK · 69 clips · 886 mixed units</small> | 4.85%<small>43 edits</small> | 4.85%<small>43 edits</small> | 0.00 pp<small>Same rate</small> |

The public sets use the original recordings, character scoring for Cantonese and a different English normalizer.
:::

:::details[Cohere and Whisper on the 35 English clips]{#cohere-whisper-score}
Transcripts and detected language matched across engines in all 1,050 paired file calls.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>8fb9f66</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Cohere Nano<small>35 clips · en or auto · 444 words</small> | 1.58%<small>7 edits</small> | 1.58%<small>7 edits</small> | 0.00 pp<small>Same rate</small> |
| Cohere 2.0<small>35 clips · en · 444 words</small> | 2.25%<small>10 edits</small> | 2.25%<small>10 edits</small> | 0.00 pp<small>Same rate</small> |
| Whisper base<small>35 clips · en or auto · 444 words</small> | 4.50%<small>20 edits</small> | 4.50%<small>20 edits</small> | 0.00 pp<small>Same rate</small> |

Scored once per recording with the original scorer against the same 444 reference words as Unified and Qwen3-ASR.
:::

:::details[TDT and Whisper on FLEURS]{#samples}
The [FLEURS](https://huggingface.co/datasets/google/fleurs) clips for TDT span six languages. The Whisper samples are too small to compare languages.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet TDT v3<small>8 files · 188 words</small> | 2.66%<small>5 edits</small> | 2.66%<small>5 edits</small> | 0.00 pp<small>Same rate</small> |
| Whisper · Japanese<small>1 file · 38 characters</small> | 13.16%<small>5 edits</small> | 13.16%<small>5 edits</small> | 0.00 pp<small>Same rate</small> |
| Whisper · Korean<small>1 file · 36 characters</small> | 38.89%<small>14 edits</small> | 38.89%<small>14 edits</small> | 0.00 pp<small>Same rate</small> |
| Whisper · Indonesian<small>1 file · 92 characters</small> | 1.09%<small>1 edit</small> | 1.09%<small>1 edit</small> | 0.00 pp<small>Same rate</small> |
| Whisper · Mandarin<small>1 file · 75 characters</small> | 93.33%<small>70 edits</small> | 93.33%<small>70 edits</small> | 0.00 pp<small>Same rate</small> |
:::

:::details[Earlier WenetSpeech-Yue tests]{#wsyue}
| Error rate<small>vs human transcripts</small> | transcribe.blood<small>Earlier build</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [WenetSpeech-Yue](https://huggingface.co/datasets/ASLP-lab/WSYue-ASR-eval) short<small>Qwen HK · 7,060 files · 123,054 mixed units</small> | 8.19%<small>10,084 edits</small> | 8.19%<small>10,084 edits</small> | 0.00 pp<small>Same rate</small> |
| [WenetSpeech-Yue](https://huggingface.co/datasets/ASLP-lab/WSYue-ASR-eval) long<small>Qwen HK · 370 files · 35,466 mixed units</small> | 8.44%<small>2,993 edits</small> | 8.44%<small>2,993 edits</small> | 0.00 pp<small>Same rate</small> |

We converted text to Simplified Chinese and spelled out digits.
:::

:::details[How we count edits and mixed units]{#mixed}
Each insertion, deletion or substitution counts once. Mixed speech uses Han characters, English words and digit sequences. Traditional and Simplified characters count separately.
:::

### Why check for silence? [#silence]

Both engines produced text on all five silence tests and 15 synthetic noise clips with Koelony HK, even with automatic language detection.

With a Cantonese hint, 15 of 80 keyboard and mouse clips also produced text. [Enable Silero VAD](/install/#vad) to check for speech first.

## Raw data [#repeat]

- [Qwen3-ASR](/data/qwen-live.tsv)
- [Unified & Qwen HK](/data/dictation-c81a4de.tsv)
- [Parakeet (57fe6d9)](/data/parakeet-57fe6d9.tsv)
- [Cohere & Whisper (8fb9f66)](/data/cohere-whisper-8fb9f66.tsv)
- [Whisper (0eb0d1e)](/data/whisper-0eb0d1e.tsv)
- [Full files](/data/file-totals-c81a4de.tsv)
- [Short files](/data/transcription-c81a4de.tsv)
- [TDT & Whisper](/data/checkpoints-c81a4de.tsv)

Original runs (PNG) · [Short dictation](/benchmarks/share.png) · [Longer English clips](/benchmarks/earnings22.png)

:::details[Reproduce the results]{#method}
| Part | Setup |
| --- | --- |
| Hardware & OS | 48 GB Apple M4 Pro · macOS 27.3 · Metal · 1 request at a time · Q8\_0 resident |
| Builds | transcribe.blood v0.1.0 alpha (Blood 0.0.26) vs [transcribe.cpp v0.6.0](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) |
| Revisions | Main run `c81a4de` · Parakeet update `57fe6d9` · Cohere files `8fb9f66` · Whisper update `0eb0d1e` · Qwen repeat `7f7a479` · earlier tests `22dbd1c` |
| Models | Base Qwen3-ASR 1.7B (`auto`), Koelony HK v2.1 (`yue`), Parakeet Unified EN (`en`), Cohere Transcribe 2 & Nano (`en`/`auto`), Whisper base (`en`/`auto`) · [Checkpoints](/install/#checkpoints) |
| Run order | Odd passes C++ first, even passes Blood first · warmups excluded · median and nearest-rank p95 |
| Recompute | Run `python3 -B bench/results/summary.py` (no GPU required) |
| TSV columns | Filter Qwen rows by `blood_commit` and `dataset` (`short`, `calls` or `other`). Compare `blood_ms` and `stock_ms` for dictation, or `blood_file_ms` and `stock_file_ms` for files. |

Full methodology in `bench/tools/latency/dictation/README.md`, `bench/results/README.md` and `bench/results/accuracy.md`.
:::
