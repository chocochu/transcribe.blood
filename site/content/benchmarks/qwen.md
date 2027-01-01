---
title: Qwen3-ASR
description: Live dictation, file speed and error rates of Qwen3-ASR 1.7B and Koelony HK in transcribe.blood and transcribe.cpp, on an Apple M4 Pro.
searchTitle: Qwen3-ASR benchmarks | transcribe.blood
icon: box
---

- On [35 English dictations](#test-short-live), final text arrived in a median of **70 ms** with transcribe.blood v0.4.0 and 350 ms with transcribe.cpp v0.6.0.
- On [17,400 Cantonese recordings](#test-cantonese), Koelony HK ran at **27.6× real time** versus 22.9×. Both engines had a 3.84% character error rate on the 16,182 labeled files.
- The two engines made the same number of errors on each Qwen3-ASR test.

We ran one pass of v0.4.0 and kept the original transcribe.cpp measurements. The English tests use Qwen3-ASR 1.7B with automatic language detection. The Cantonese and mixed-language tests use Koelony HK with a Cantonese hint. [Test setup](/benchmarks/compare/#file-method) · [Compare engines](/benchmarks/compare/?model=Qwen3-ASR)

::include(target/results/qwen.md){cwd}

:::details[Qwen3-ASR tests before v0.4.0]{#historical}

These tests used transcribe.blood v0.1.0 alpha and transcribe.cpp v0.6.0. [Builds and method](/benchmarks/compare/#method)

## Dictation [#dictation]

We replayed audio at speaking speed and timed the wait from the last sample to final text.

| Median wait<small>From last sample</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen3-ASR<small>35 English clips · auto</small> | **93 ms**<small>p95 **202 ms**</small> | 350 ms<small>p95 1,136 ms</small> | 73% · 257 ms<small>p95 82% · 934 ms</small><small>Blood faster</small> |
| Qwen HK<small>69 Cantonese–English clips</small> | **79 ms**<small>p95 **137 ms**</small> | 234 ms<small>p95 505 ms</small> | 66% · 155 ms<small>p95 73% · 368 ms</small><small>Blood faster</small> |

Qwen checks the words it predicted while you spoke, so it has less to do when you stop. transcribe.blood finished first in 70/70 English pairs and 136/138 Qwen HK pairs.

:::details[New speakers and longer recordings]{#qwen-english}
LibriSpeech test-other uses new speakers. The Earnings22 excerpts come from six calls.

| Median wait<small>From last sample</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) other<small>33 clips · 2–9 s</small> | **77 ms**<small>p95 **129 ms**</small> | 354 ms<small>p95 724 ms</small> | 78% · 277 ms<small>p95 82% · 595 ms</small><small>Blood faster</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22)<small>18 clips · 12–30 s</small> | **293 ms**<small>p95 **601 ms**</small> | 1,265 ms<small>p95 2,190 ms</small> | 77% · 972 ms<small>p95 73% · 1589 ms</small><small>Blood faster</small> |

transcribe.blood finished first in all 172 pairs across the three English sets. Text and language matched every time.
:::

:::details[Repeat with both clients rebuilt]{#qwen-repeat}
The original clients targeted different macOS versions. We rebuilt both from one revision for macOS 27.3.

| Median wait<small>From last sample</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Short dictation<small>35 English clips</small> | **75 ms**<small>p95 **147 ms**</small> | 323 ms<small>p95 797 ms</small> | 77% · 248 ms<small>p95 82% · 650 ms</small><small>Blood faster</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22)<small>18 excerpts</small> | **282 ms**<small>p95 **437 ms**</small> | 1,200 ms<small>p95 2,254 ms</small> | 77% · 918 ms<small>p95 81% · 1817 ms</small><small>Blood faster</small> |

transcribe.blood finished first in all 106 pairs. Text and language matched the original run.
:::

:::details[Live and offline modes]{#modes}
Live mode works as you speak. Offline mode starts when recording stops.

| Median wait<small>From last sample</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>Live</small> | **79 ms**<small>p95 **137 ms**</small> | 234 ms<small>p95 505 ms</small> | 66% · 155 ms<small>p95 73% · 368 ms</small><small>Blood faster</small> |
| Qwen HK<small>Offline</small> | **188 ms**<small>p95 **353 ms**</small> | 226 ms<small>p95 393 ms</small> | 17% · 38 ms<small>p95 10% · 40 ms</small><small>Blood faster</small> |

Qwen HK used 204 ms of GPU time per second of audio live and 42 ms offline.
:::

:::details[Previews while you speak]{#previews}
| Result | Value |
| --- | --- |
| First words | 883 ms in Blood vs 904 ms in C++ (median) |
| Preview cadence | 20 ms audio frames · Qwen requests a preview every 400 ms |
| Preview matched final text | 50/70 Qwen trials in Blood vs 23/70 in C++ by the last audio sample |
| Scope | Includes queueing and final processing. Excludes microphone hardware, voice detection and text insertion. |
:::

## Files [#transcription]

We processed 20.76 hours of Cantonese one file at a time. Speed is audio duration divided by processing time.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>[Common Voice](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2) · 17,400 files</small> | **28.2×** | 22.9× | 23.1%<small>Blood faster</small> |

:::details[English files]{#qwen-files}
We ran each file twice through the same C client with automatic language detection.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) clean<small>35 short clips</small> | **21.2×** | 17.9× | 18.4%<small>Blood faster</small> |
| [LibriSpeech](https://www.openslr.org/12/) other<small>33 clips · 2–9 s</small> | **20.5×** | 16.6× | 23.5%<small>Blood faster</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22)<small>18 clips · 12–30 s</small> | **27.9×** | 24.2× | 15.3%<small>Blood faster</small> |

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) clean<small>35 short clips</small> | **183 ms**<small>p95 **396 ms**</small> | 219 ms<small>p95 455 ms</small> | 16% · 36 ms<small>p95 13% · 59 ms</small><small>Blood faster</small> |
| [LibriSpeech](https://www.openslr.org/12/) other<small>33 clips · 2–9 s</small> | **192 ms**<small>p95 **389 ms**</small> | 247 ms<small>p95 476 ms</small> | 22% · 55 ms<small>p95 18% · 87 ms</small><small>Blood faster</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22)<small>18 clips · 12–30 s</small> | **720 ms**<small>p95 **1,304 ms**</small> | 820 ms<small>p95 1,401 ms</small> | 12% · 100 ms<small>p95 7% · 97 ms</small><small>Blood faster</small> |

Qwen can verify words predicted during dictation. With a complete file, it starts from scratch.
:::

:::details[Time per Cantonese file]{#full}
We ran on AC power and reversed engine and recording order between passes. We timed recognition from audio in memory to final text, excluding loading, file access and printing.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>17,400 files · 2 passes</small> | **138 ms**<small>p95 **269 ms**</small> | 173 ms<small>p95 318 ms</small> | 20% · 35 ms<small>p95 15% · 49 ms</small><small>Blood faster</small> |
:::

:::details[69 short files used for tuning]{#files}
Two passes per engine order. transcribe.blood finished first in 269/276 trials.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>69 Cantonese–English clips</small> | **23.8×** | 20.0× | 19.0%<small>Blood faster</small> |

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>69 files · under 9 s</small> | **166 ms**<small>p95 **309 ms**</small> | 198 ms<small>p95 353 ms</small> | 16% · 32 ms<small>p95 12% · 44 ms</small><small>Blood faster</small> |

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>First · passes 1–2</small> | **23.0×** | 19.8× | 16.2%<small>Blood faster</small> |
| Qwen HK<small>Repeat · passes 3–4</small> | **24.6×** | 20.3× | 21.2%<small>Blood faster</small> |
:::

:::details[Longer files]{#longer}
We joined clips with pauses and speaker changes. Continuous speech may behave differently.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>Earlier build</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>5 files · 56–58 s</small> | **23.2×** | 21.4× | 8.4%<small>Blood faster</small> |
| Qwen HK<small>2 files · 141–145 s</small> | **20.7×** | 19.8× | 4.5%<small>Blood faster</small> |

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>Earlier build</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Qwen HK<small>5 files · 56–58 s · 886 mixed units</small> | 6.32%<small>56 edits</small> | 6.32%<small>56 edits</small> | 0.00 pp<small>Same rate</small> |
| Qwen HK<small>2 files · 141–145 s · 886 mixed units</small> | 17.49%<small>155 edits</small> | 17.49%<small>155 edits</small> | 0.00 pp<small>Same rate</small> |
:::

## Accuracy [#accuracy]

Both engines returned identical text on 18,475 Cantonese and mixed recordings across three collections.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [Common Voice](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2)<small>Qwen HK · 16,182 labeled · 167,397 characters</small> | 3.84%<small>6,434 edits</small> | 3.84%<small>6,434 edits</small> | 0.00 pp<small>Same rate</small> |
| [MCE](https://huggingface.co/datasets/AlienKevin/mixed_cantonese_and_english_speech)<small>Qwen HK · 256 files · 6,840 mixed units</small> | 7.89%<small>540 edits</small> | 7.89%<small>540 edits</small> | 0.00 pp<small>Same rate</small> |
| [FLEURS](https://huggingface.co/datasets/google/fleurs) HK<small>Qwen HK · 819 files · 28,997 characters</small> | 5.78%<small>1,676 edits</small> | 5.78%<small>1,676 edits</small> | 0.00 pp<small>Same rate</small> |

We scored the 17,257 recordings with transcripts. Rates count edits per reference unit. Differences are in percentage points (pp).

:::details[English speech]{#english-score}
| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) clean<small>35 tuning clips · 444 words</small> | 2.25%<small>10 edits</small> | 2.25%<small>10 edits</small> | 0.00 pp<small>Same rate</small> |
| [LibriSpeech](https://www.openslr.org/12/) other<small>33 new speakers · 452 words</small> | 2.65%<small>12 edits</small> | 2.65%<small>12 edits</small> | 0.00 pp<small>Same rate</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22)<small>18 excerpts · 864 words</small> | 7.06%<small>61 edits</small> | 7.06%<small>61 edits</small> | 0.00 pp<small>Same rate</small> |

We scored each clip once, using the original scorer for tuning clips and Whisper’s English normalizer for the other sets.

Both engines identified the language and matched on text for all eight [transcribe.cpp language samples](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/samples/README.md#language-id-clips-fleurs). One clip per language can’t establish multilingual accuracy.
:::

:::details[Which Cantonese files count?]{#public}
The 1,218 unlabeled [Common Voice](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2) files count only toward speed and agreement. On 13,688 labeled files from speakers outside our tuning set, both engines scored 3.67% character error.

We converted Common Voice and FLEURS text to Simplified Chinese. We skipped number conversion on FLEURS because it produced warnings.

Koelony used MCE for training and development. Overlap with our sample is unknown.
:::

:::details[The 69 tuning clips]{#tuning}
Transcripts matched across engines in both dictation and file transcription.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [Common Voice](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2)<small>Qwen HK · 69 clips · 886 mixed units</small> | 4.85%<small>43 edits</small> | 4.85%<small>43 edits</small> | 0.00 pp<small>Same rate</small> |

The public sets use the original recordings and character scoring for Cantonese.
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

Trial data · [English](/data/qwen-live.tsv) · [Qwen HK dictation](/data/dictation-c81a4de.tsv) · [Short files](/data/transcription-c81a4de.tsv) · [Full files](/data/file-totals-c81a4de.tsv)

Original runs (PNG) · [Short dictation](/benchmarks/share.png) · [Longer English clips](/benchmarks/earnings22.png)
:::
