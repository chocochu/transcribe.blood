---
title: Parakeet
description: Speed, latency and word errors of Parakeet v2, v3, Ultra and Unified in transcribe.blood, blood-stt and transcribe.cpp, on an Apple M4 Pro.
searchTitle: Parakeet benchmarks | transcribe.blood
icon: box
---

- transcribe.blood ran v2, v3 and Ultra at 205× to 218× real time, the fastest of three engines in every test.
- v2 had the lowest error rate of any model on our 55 English clips (3.39%), and Ultra the lowest in Spanish (2.31%). In English, blood-stt made fewer errors with v3 and Ultra.
- Parakeet Unified transcribed [2,620 LibriSpeech files](#test-clean) at **142.9× real time**, versus 117.3× for transcribe.cpp. Both made 860 word errors (1.62%).
- On [35 live dictations](#test-short-live) the median wait for final text was **50 ms** in transcribe.blood and 62 ms in transcribe.cpp.

We ran Unified once on v0.4.0 and kept the original transcribe.cpp results. For the four Unified collections without C++ timings we compare word errors. [Test setup](/benchmarks/compare/#file-method) · [v0.4.0 and v0.3.0 compared](/benchmarks/0.4.0/#loaded-models)

::include(target/results/parakeet.md){cwd}

:::details[Parakeet Unified and TDT before v0.4.0]{#historical}

## Parakeet Unified [#unified]

We tested the English streaming model on builds before v0.4.0, against transcribe.cpp. See the [builds and method](/benchmarks/compare/#method).

### Dictation [#dictation]

We replayed audio at speaking speed and timed the wait from the last sample to final text. Live mode works as you speak. Offline mode starts when recording stops. Streaming skips the final pass.

| Median wait<small>From last sample</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>Live · 35 English clips</small> | **54 ms**<small>p95 **97 ms**</small> | 62 ms<small>p95 147 ms</small> | 13% · 8 ms<small>p95 34% · 50 ms</small><small>Blood faster</small> |
| Parakeet Unified<small>Offline</small> | 77 ms<small>p95 119 ms</small> | **70 ms**<small>p95 **108 ms**</small> | 10% · 7 ms<small>p95 10% · 11 ms</small><small>Blood slower</small> |
| Parakeet Unified<small>Streaming</small> | **38 ms**<small>p95 **63 ms**</small> | 51 ms<small>p95 104 ms</small> | 25% · 13 ms<small>p95 39% · 41 ms</small><small>Blood faster</small> |

In live mode, transcribe.blood finished first in 74 of 105 pairs. Skipping the final pass raised word errors from 7 to 10 in 444 words.

### Files [#transcription]

We processed 5.4 hours one file at a time. Speed is audio duration divided by processing time.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>[LibriSpeech](https://www.openslr.org/12/) clean · 2,620 files</small> | **121.1×** | 117.3× | 3.2%<small>Blood faster</small> |

On files lasting nine seconds or more, transcribe.cpp was faster: 139.7× against 134.6× on 717 files. We chose the nine-second cutoff after seeing the initial results.

:::details[Time per file]{#full}
We ran on AC power and reversed engine and recording order between passes. We timed recognition from audio in memory to final text, excluding loading, file access and printing.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>2,620 files · 4 passes</small> | **49 ms**<small>p95 132 ms</small> | 54 ms<small>p95 **126 ms**</small> | 9% · 5 ms<small>Blood faster</small><small>p95 5% · 6 ms, slower</small> |
:::

:::details[35 short files used for tuning]{#files}
Nine rotated rounds on `57fe6d9`. transcribe.blood finished first in 315/315 trials.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>35 English clips</small> | **109.6×** | 80.2× | 36.7%<small>Blood faster</small> |

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>35 files · under 9 s</small> | **37 ms**<small>p95 **70 ms**</small> | 48 ms<small>p95 116 ms</small> | 23% · 11 ms<small>p95 40% · 46 ms</small><small>Blood faster</small> |
:::

:::details[Short files by round]{#rounds}
An earlier run on the same 35 files. In the first C++ pass, nine calls took over 100 ms. None did in later passes. We kept all trials.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>First · passes 1–2</small> | **104.0×** | 67.4× | 54.3%<small>Blood faster</small> |
| Parakeet Unified<small>Repeat · passes 3–4</small> | **109.0×** | 96.7× | 12.7%<small>Blood faster</small> |
:::

:::details[Streaming without pacing]{#parakeet-update}
We sent the same 35 clips as fast as possible, in nine rotated rounds on `57fe6d9`. All transcripts matched.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>57fe6d9</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>Unpaced streaming · 35 clips</small> | **476 ms**<small>p95 **1,610 ms**</small> | 727 ms<small>p95 2,441 ms</small> | 35% · 251 ms<small>p95 34% · 831 ms</small><small>Blood faster</small> |

Blood finished first in 315/315 pairs. Against the previous Blood build (`2fb861b`), total time fell 3.6% on files and 6.6% on unpaced streaming.
:::

### Longer files [#longer]

We joined clips with pauses and speaker changes. Continuous speech may behave differently. transcribe.cpp was faster on both lengths.

| Speed vs real time<small>Higher is faster</small> | transcribe.blood<small>Earlier build</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>3 files · 48–58 s</small> | 123.3× | **137.6×** | 10.4%<small>Blood slower</small> |
| Parakeet Unified<small>1 file · 163 s</small> | 116.3× | **125.7×** | 7.5%<small>Blood slower</small> |

:::details[How longer files affected accuracy]{#joined}
| Error rate<small>vs human transcripts</small> | transcribe.blood<small>Earlier build</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet Unified<small>3 files · 48–58 s · 444 words</small> | 1.58%<small>7 edits</small> | 1.58%<small>7 edits</small> | 0.00 pp<small>Same rate</small> |
| Parakeet Unified<small>1 file · 163 s · 444 words</small> | 2.03%<small>9 edits</small> | 2.48%<small>11 edits</small> | 0.45 pp<small>Blood lower</small> |

Beyond 120 seconds, C++ limits Unified’s context by default. Blood uses the full file.
:::

### Accuracy [#accuracy]

Both engines returned identical text on 22,785 recordings across five collections.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| [LibriSpeech](https://www.openslr.org/12/) clean<small>Unified · 2,620 files · 53,029 words</small> | 1.62%<small>860 edits</small> | 1.62%<small>860 edits</small> | 0.00 pp<small>Same rate</small> |
| [LibriSpeech](https://www.openslr.org/12/) other<small>Unified · 2,939 files · 52,884 words</small> | 3.10%<small>1,640 edits</small> | 3.10%<small>1,640 edits</small> | 0.00 pp<small>Same rate</small> |
| [VoxPopuli](https://github.com/facebookresearch/voxpopuli)<small>Unified · 1,842 files · 44,079 words</small> | 5.76%<small>2,540 edits</small> | 5.76%<small>2,540 edits</small> | 0.00 pp<small>Same rate</small> |
| [AMI](https://groups.inf.ed.ac.uk/ami/corpus/) meetings<small>Unified · 12,643 files · 89,648 words</small> | 9.99%<small>8,958 edits</small> | 9.99%<small>8,958 edits</small> | 0.00 pp<small>Same rate</small> |
| [Earnings22](https://github.com/revdotcom/speech-datasets/tree/main/earnings22) calls<small>Unified · 2,741 files · 48,899 words</small> | 11.31%<small>5,530 edits</small> | 11.31%<small>5,530 edits</small> | 0.00 pp<small>Same rate</small> |

We scored the 21,791 recordings with usable transcripts. Normalization left 990 AMI and four Earnings22 transcripts empty, so we excluded them. Rates count edits per reference word. Differences are in percentage points (pp). On the 35 tuning clips, both engines made 7 errors in 444 words (1.58%).

## Parakeet TDT v3 on earlier builds [#tdt]

The clips span six languages. Both engines returned the same text.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>57fe6d9</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet TDT<small>Files · 10 clips, 6 languages (115.9×)</small> | **87 ms**<small>p95 274 ms</small> | 88 ms<small>p95 **271 ms**</small> | 1% · 1 ms<small>Blood faster</small><small>p95 1% · 3 ms, slower</small> |

:::details[First release]{#multilingual}
We repeated each recording ten times per engine order. Timings include Python result creation.

| Median time per file<small>Lower is better</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| TDT<small>English · 3.64 s</small> | **33 ms**<small>p95 **34 ms**</small> | 43 ms<small>p95 45 ms</small> | 23% · 10 ms<small>p95 24% · 11 ms</small><small>Blood faster</small> |
| TDT<small>German · 11.16 s</small> | **88 ms**<small>p95 **89 ms**</small> | 92 ms<small>p95 94 ms</small> | 4% · 4 ms<small>p95 5% · 5 ms</small><small>Blood faster</small> |
| TDT<small>Russian · 33.84 s</small> | **249 ms**<small>p95 **254 ms**</small> | 265 ms<small>p95 269 ms</small> | 6% · 16 ms<small>p95 6% · 15 ms</small><small>Blood faster</small> |
:::

:::details[Error rate]{#samples}
[FLEURS](https://huggingface.co/datasets/google/fleurs) clips in six languages.

| Error rate<small>vs human transcripts</small> | transcribe.blood<small>v0.1.0 alpha</small> | transcribe.cpp<small>v0.6.0</small> | Diff<small>vs C++</small> |
| --- | --- | --- | --- |
| Parakeet TDT v3<small>8 files · 188 words</small> | 2.66%<small>5 edits</small> | 2.66%<small>5 edits</small> | 0.00 pp<small>Same rate</small> |
:::

Trial data · [Unified and TDT files](/data/parakeet-57fe6d9.tsv) · [Dictation](/data/dictation-c81a4de.tsv) · [Short files](/data/transcription-c81a4de.tsv) · [Full files](/data/file-totals-c81a4de.tsv) · [First TDT release](/data/checkpoints-c81a4de.tsv)
:::
