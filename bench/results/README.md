# Dictation and transcription on the M4 Pro

**[Five engines compared with transcribe.blood v0.4.0](offline-sprint.md)** · [Changes from v0.3.0 to v0.4.0](0.4.0.md) · [File trials](files-0.4.0.tsv) · [Live trials](live-0.4.0.tsv)

From the project root, run [`python3 -B bench/results/medians.py`](medians.py) to recompute the full-file and live results. Add `--upgrade` to compare the two transcribe.blood versions or `--whispers` to recompute [paired speech speed and error rates](offline-sprint.md#speed-on-whisperedaudio) from [4,592 timed requests](whisperedAudio-0.4.0.tsv).

The [website table](benchmarks.tsv) has one row per test, model and engine. Each row keeps the speed, memory and error rate of the same decoder mode. Blank cells mean no comparable measurement. The five-file set includes the three-file subset. `en100`, `en55`, `fr43` and `es40` identify [FLEURS samples](offline-sprint.md#accuracy) by language and clip count. Their error rates use the aggregate edit counts. The [FUTO file trials](files-acft-0.4.0.tsv) use separate weights.

Use `python3 -B bench/results/medians.py --fleurs` to recompute the [single-pass speeds](offline-sprint.md#fleurs-timing) from [6,291 timings](fleurs-0.4.0.tsv). After updating the table, run `python3 -B -m unittest discover -s bench/results` to check the scores and the links between the displayed metrics and their underlying trials.

## Qwen3-ASR and Parakeet Unified

We reran the 18 [Qwen3-ASR](https://transcribe-blood.chocology.dev/benchmarks/compare/?model=Qwen3-ASR) and [Parakeet Unified](https://transcribe-blood.chocology.dev/benchmarks/compare/?model=Parakeet+Unified+EN+0.6B) tests with [transcribe.blood v0.4.0 · `61c7af9`](https://github.com/chocochu/transcribe.blood/tree/61c7af93035ff644ec8e1b6326242440b68f5d3d). We used the same M4 Pro, Q8_0 weights and samples as the [transcribe.cpp v0.6.0 results](#earlier-benchmarks). The new runs used macOS 27.4 on a shared machine. We kept all 18 original C++ measurements from macOS 27.3. Small timing differences may reflect other work on the Mac.

We ran [one pass per test and model](qwen-unified-0.4.0.tsv), with 41,450 file requests and 190 live releases. Run `python3 -B bench/results/medians.py --qwen-unified` to recompute the table from the per-request measurements.

The short tests reuse recordings from the larger collections. Each `id` identifies a recording within its test. For files, `ns` measures recognition in nanoseconds, excluding model loading, audio reads and scoring. Divide the total 16 kHz samples by 16,000 and then by total processing seconds for speed relative to real time. For live requests, `ns` measures the wait from the last sample to final text. We report median time to first text (`preview_ns` from the start of audio) only when every recording has a preview before release. The median and nearest-rank p95 use all requests in the pass. All 190 dictations produced a preview and matched the final text of their file runs.

We counted errors once per scored recording. The eight public collections contain 41,260 recordings. We timed 1,218 unlabeled Common Voice clips and 994 AMI and Earnings22 clips with empty normalized references, and excluded them from scoring. Six collections have a single timed pass for transcribe.blood and no saved C++ timing. Their C++ error rates remain available.

## Earlier benchmarks

We compared [transcribe.blood v0.1.0 alpha](#tested-package) with [transcribe.cpp v0.6.0](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) on a 48 GB M4 Pro running macOS 27.3 on AC power. Both engines used Metal, the same Q8_0 weights in memory and identical 16 kHz audio. We ran one request at a time with voice activity detection off.

[Multilingual Qwen3-ASR](../tools/latency/dictation/README.md#multilingual-qwen3-asr) · [Parakeet update](#parakeet-after-010) · [Cohere and Whisper files](#cohere-and-whisper-files) · [Recompute results](#reproduce) · [Earlier package](#earlier-package)

## Dictation

The [client](../tools/latency/replay/main.blood) replays audio in 20 ms frames at speaking speed. We time the wait **from the last audio sample to final text**, including late submissions and queueing. We exclude microphone hardware, endpoint detection and text insertion.

- **Live** processes audio as it arrives. At the end, Blood verifies Qwen’s draft tokens against the full recording. Unified makes a fresh pass.
- **Offline** waits for the whole recording before starting recognition.
- **Streaming** keeps Unified’s streaming result and skips the final pass.

| [Mode](rc-live.tsv) | Blood median / p95 | C++ median / p95 | Blood faster | GPU ms per audio second, Blood / C++ |
| --- | ---: | ---: | ---: | ---: |
| Qwen HK · live | **79 / 137 ms** | 234 / 505 ms | 136/138 | 204 / 388 |
| Unified · live | **57 / 100 ms** | 60 / 103 ms | 90/140 | 179 / 195 |
| Qwen HK · offline | 188 / 353 ms | 226 / 393 ms | 124/138 | 42 / 51 |
| Unified · offline | 77 / 119 ms | 70 / 108 ms | 48/140 | 8.5 / 10.5 |
| Unified · streaming | 38 / 63 ms | 51 / 104 ms | 118/140 | 180 / 196 |

Both engines returned identical transcripts within each mode. Unified’s streaming result differed from its full pass on 29 of 35 clips. Six differences survived normalization, raising word errors from 7 to 10 in 444 words.

### Recordings and trial order

We used these clips during tuning. All were under nine seconds. The [public accuracy tests](#public-accuracy) include them at their original lengths.

- **Qwen3-ASR 1.7B, Koelony HK v2.1** (`yue`) used 69 Cantonese–English Common Voice clips from 43 speakers, once per engine order. Both engines made 43 errors in 886 [mixed units](../shared/README.md#cantonese-and-english-in-one-utterance) (4.85%). Resampling speakers gave a 95% range of 71–86 ms for Blood’s live median (1,999 draws, seed 1441).
- **Parakeet Unified EN 0.6B** (`en`) used 35 English LibriSpeech clips from 35 speakers, twice per order. Both engines scored 1.58% word error in live and offline mode. Blood’s median saving per live pair fell from 7.6 ms in the first round to 1.3 ms in the repeat.

GPU time comes from separate runs. It includes partial results, cancelled work and final recognition, some of which overlap with speech.

All 1,464 final transcripts and language IDs matched their mode-specific references, including nine extra Cantonese controls. Independent stock inference on the same audio prefixes matched all displayed partial results (4,990 Blood and 4,931 C++).

## Transcription

The [C client](../tools/throughput/files.c) starts the clock when it submits a complete recording from memory and stops it when it retrieves the transcript. Timings exclude model loading, file I/O, audio conversion, scoring and printing. Speed is total audio duration divided by total recognition time.

### Full recordings

Each pass used a fresh client per engine with three untimed warmups. We shuffled the recordings (seed 1441), ran C++ first, then reversed both orders. We ran LibriSpeech before and after Common Voice, for 26.16 hours of unique audio across both collections.

| [Full collections](rc-full.tsv) | Files | Blood speed | C++ speed | Blood median / p95 | C++ median / p95 | Blood faster |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen · Common Voice 16.1 Cantonese subset | 17,400 | 28.2× | 22.9× | 138 / 269 ms | 173 / 318 ms | 34,682/34,800 |
| Unified · LibriSpeech test-clean | 2,620 | 121.1× | 117.3× | 49 / 132 ms | 54 / 126 ms | 7,369/10,480 |

A full pass over 20.76 hours of Common Voice took 44 min 14 s in Blood and 54 min 21 s in C++ on average. We included unlabeled recordings for speed and excluded them from [accuracy scoring](#public-accuracy).

### LibriSpeech test-clean

**File length changed which engine was faster.** On the 1,903 files under nine seconds, Blood ran at 109.0× and C++ at 99.6×. On the 717 longer files, Blood ran at 134.6× and C++ at 139.7×. We chose this cutoff after inspecting the initial accuracy run.

Two additional passes are outside the balanced comparison. The initial C++-first accuracy run measured 104.6× for Blood and 119.8× for C++ (186.008 and 162.364 seconds for 19,452.481 seconds of audio). A reverse pass switched to battery power during the run (118.5× and 99.9×). We repeated that pass on AC power. All runs returned the same transcripts.

### Short recordings

We ran the 104 dictation clips as complete files, twice in each engine order.

| [Short files](rc-api.tsv) | Blood speed | C++ speed | Blood median / p95 | C++ median / p95 | Blood faster | Median GPU ms, Blood / C++ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen | **23.8×** | 20.0× | 166 / 309 ms | 198 / 353 ms | 269/276 | 155 / 185 |
| Unified | **106.4×** | 79.4× | 39 / 69 ms | 48 / 122 ms | 136/140 | 22 / 32 |

**Nine of 35 Unified calls exceeded 100 ms in the first C++ pass.** None did in the other three. We could not establish the cause. We repeated both orders for all file workloads and kept every trial. The second round began about five hours after the first. Unified’s first and second rounds ran at 104.0× and 109.0× in Blood, 67.4× and 96.7× in C++.

In a separate check alternating two resident clients on each recording, Blood finished first in 138/138 Qwen and 70/70 Unified pairs, saving a median 36.4 and 6.0 ms respectively.

**Unpaced streaming is a different workload.** Feeding the same complete English files in 20 ms frames as fast as possible took 414 / 1,353 ms in Blood and 568 / 1,899 ms in C++ (median / p95). Timing only the last call would give medians of 26 and 35 ms and omit the earlier work.

## Public accuracy

**Blood and C++ returned identical text on all 41,260 recordings** across eight public collections (53.84 hours). Every call completed successfully. The [accuracy runner](../tools/accuracy/public.py) used the same models and language hints as the short tests, with no silence filter. We count each recording once across all timing passes.

We could score **39,048 recordings** against nonempty reference text. Error rates divide the total edits by the total reference units in each row.

| Checkpoint and data | Files | Errors / reference units | Error rate, both |
| --- | ---: | ---: | ---: |
| Qwen · Common Voice 16.1 Cantonese subset | 17,400 | 6,434 / 167,397 characters | 3.84% |
| Qwen · MCE, Cantonese–English sample | 256 | 540 / 6,840 mixed units | 7.89% |
| Qwen · FLEURS Cantonese | 819 | 1,676 / 28,997 characters | 5.78% |
| Unified · LibriSpeech test-clean | 2,620 | 860 / 53,029 words | 1.62% |
| Unified · LibriSpeech test-other | 2,939 | 1,640 / 52,884 words | 3.10% |
| Unified · VoxPopuli | 1,842 | 2,540 / 44,079 words | 5.76% |
| Unified · AMI | 12,643 | 8,958 / 89,648 words | 9.99% |
| Unified · Earnings22 | 2,741 | 5,530 / 48,899 words | 11.31% |

**Coverage beyond tuning.** The [curated Common Voice subset](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2) has 16,182 transcripts from 648 speakers. The remaining 1,218 WAVs count toward speed and agreement only. Excluding all 62 speakers in our [original selection](../shared/clips.tsv) left 13,688 labeled recordings from 586 speakers. Both engines made 5,193 errors in 141,367 characters (3.67%).

Our original selection included one file from each of the 40 LibriSpeech test-clean speakers, including five development clips. On the other 2,580 files both engines made 851 errors in 52,498 words (1.62%). These checks measure overlap with our own testing. Model training overlap is unknown.

**Scoring.** Common Voice and FLEURS count characters after conversion to Simplified Chinese. The optional FLEURS number conversion warned on some strings and does not enter this score. For [MCE](../tools/latency/dictation/mce-fresh.tsv), each Han character, English word or digit sequence counts once and script differences count as errors. The English sets use normalized word error. Normalization emptied 990 AMI and four Earnings22 labels. Each engine emitted 111 and eight words on those recordings, respectively. We excluded those files from word error.

The [earlier study](accuracy.md) covers other checkpoints, automatic language detection and WenetSpeech-Yue on `22dbd1c`.

## TDT and Whisper

The release dylib matched [stock TDT](../tools/parity/tdt/README.md#compare-a-library) in all 25 cases, including 488 timed tokens. Both made 5 word errors in 188 words on eight labeled recordings. [Whisper](../tools/parity/whisper/README.md#compare-public-results) matched all 27 cases on discrete public outputs, including seven expected errors. Average log probability and no-speech probability differed by at most 0.00000012. We did not compare internal Whisper token IDs in this run.

**Agreement can include poor recognition.** On four Whisper samples, both engines made 5/38 Japanese, 14/36 Korean, 1/92 Indonesian and **70/75 Mandarin** character errors. Each language here has one recording.

Each [timing row](rc-checkpoints.tsv) repeats **one recording** ten times in each order. Blood finished first in all 20 wall-time pairs per row. [TDT v3 0.6B](../tools/parity/tdt/README.md#paired-timing) includes Python result construction. [Whisper base](../tools/parity/whisper/README.md#measure-warm-inference) times the native call. Both used Q8_0.

| Recording | Blood median / p95 | C++ median / p95 | Median GPU ms, Blood / C++ |
| --- | ---: | ---: | ---: |
| TDT · English, 3.64 s | 33 / 34 ms | 43 / 45 ms | 21 / 32 |
| TDT · German, 11.16 s | 88 / 89 ms | 92 / 94 ms | 41 / 62 |
| TDT · Russian, 33.84 s | 249 / 254 ms | 265 / 269 ms | 119 / 178 |
| Whisper · JFK, 11 s | 62 / 63 ms | 68 / 69 ms | 46 / 48 |
| Whisper · Spanish auto, 9.72 s | 70 / 73 ms | 80 / 83 ms | 51 / 57 |
| Whisper · English, 35.33 s | 226 / 229 ms | 242 / 244 ms | 153 / 163 |

## Parakeet after 0.1.0

This run compares the current engine (`57fe6d9`) with the build before Parakeet’s [encoder changes](../../docs/OPTIMIZATIONS.md#o27-keep-encoder-tables-with-the-model) (`2fb861b`) and transcribe.cpp v0.6.0. It used the same Mac on AC power and the 35 English clips above. TDT used ten samples in six languages, up to 34 seconds long. All transcripts matched.

| [Workload](parakeet-57fe6d9.tsv) (median / p95) | Rounds | Blood | Previous Blood | C++ | Blood against C++ |
| --- | ---: | ---: | ---: | ---: | --- |
| Unified · live, wait after speech | 3 | **54 / 97 ms** | 57 / 97 ms | 62 / 147 ms | 8 ms shorter, 74/105 pairs |
| Unified · files | 9 | **37 / 70 ms** (109.6×) | 38 / 70 ms (105.8×) | 48 / 116 ms (80.2×) | 17.8% less time |
| Unified · unpaced streaming | 9 | **476 / 1,610 ms** | 491 / 1,792 ms | 727 / 2,441 ms | 31.8% less time |
| TDT · files | 9 | 87 / 274 ms (115.9×) | 89 / 277 ms (114.7×) | 88 / 271 ms (117.8×) | Too close to call |

Against the previous build, files took 3.6% less time, unpaced streaming 6.6% and TDT 1.0%. The live wait showed no clear change (shorter in 53 of 105 pairs).

The [benchmarks](../README.md) handle the timing and the [verdicts](../METRICS.md#comparisons). To repeat them, build `2fb861b` outside the repository in `old`:

```sh
python3 -B bench/throughput.py --suite full --model unified --model unified-stream --model tdt \
    --engine blood --engine old/libtranscribe.dylib --engine cpp --rounds 9
python3 -B bench/latency.py --suite full --model unified --engine blood --engine old/replay --engine cpp --rounds 3
```

## Cohere and Whisper files

This run compares `transcribe.blood` (`8fb9f66`) with `transcribe.cpp` v0.6.0 on the same 48 GB M4 Pro (macOS 27.3, AC power, Metal, Q8_0 weights resident). Both engines processed all 35 English dictation clips (162.8 s) through the same C client across six alternating rounds after a full warmup pass. All 1,050 paired calls returned identical transcripts, detected language and status.

| [Workload](cohere-whisper-8fb9f66.tsv) (median / p95) | Rounds | Blood | C++ | Blood against C++ | Error rate, both |
| --- | ---: | ---: | ---: | --- | ---: |
| Cohere Transcribe 2 Nano · `en` | 6 | **25 / 45 ms** (163.0×) | 39 / 68 ms (108.9×) | **49.7% faster**, 210/210 pairs (−33.3% time) | 1.58% (7/444) |
| Cohere Transcribe 2 Nano · `auto` | 6 | **25 / 47 ms** (162.6×) | 38 / 69 ms (109.0×) | **49.2% faster**, 210/210 pairs (−33.0% time) | 1.58% (7/444) |
| Cohere Transcribe 2 · `en` | 6 | **73 / 140 ms** (54.1×) | 106 / 192 ms (38.9×) | **39.2% faster**, 209/210 pairs (−28.4% time) | 2.25% (10/444) |
| Whisper base · `en` | 6 | **53 / 74 ms** (83.8×) | 57 / 81 ms (77.6×) | **8.1% faster**, 203/210 pairs (−7.5% time) | 4.50% (20/444) |
| Whisper base · `auto` | 6 | **52 / 73 ms** (84.7×) | 61 / 84 ms (72.5×) | **16.9% faster**, 209/210 pairs (−14.6% time) | 4.50% (20/444) |

On Whisper `auto`, C++’s median decode time rose from 22.4 to 27.8 ms for language detection while Blood’s stayed near flat (16.5 to 17.0 ms). Peak RSS was 32–45 MiB in Blood versus 155–164 MiB in C++. See [Whisper after v0.2.0](#whisper-after-020) below for updated Whisper results after GPU greedy decoding, pipelining, and Metal kernel optimizations.

## Whisper after 0.2.0

This run compares `transcribe.blood` (`0eb0d1e`, with [GPU greedy token selection, GPU pipelining, reusable decoder buffers, fused norms/KV, head-major KV cache and `mv_q8_512`](../../docs/OPTIMIZATIONS.md#o16-reuse-audio-keys-and-values-fuse-norms-and-pick-greedy-tokens-on-gpu)) with `transcribe.cpp` v0.6.0 on the same 48 GB M4 Pro (macOS 27.3, AC power, Metal, Q8_0 weights resident).

All 420 paired file calls on the 35 English dictation clips (6 alternating rounds) and all 60 paired warm-inference calls on the three reference recordings (`bench/tools/parity/whisper/timing.py`, 20 pairs each) returned identical transcripts, detected language and status (max absolute confidence drift `1.34e-7` on `avg_logprob`, `1.12e-8` on `no_speech_prob`).

| [Workload](whisper-0eb0d1e.tsv) (median / p95) | Pairs | Blood | C++ | Blood against C++ | Error rate, both |
| --- | ---: | ---: | ---: | --- | --- |
| Whisper base · 35 English files (`en`, 6 rounds) | 210 | **45 / 61 ms** (99.8×) | 57 / 80 ms (78.6×) | **26.8% faster**, 206/210 pairs (−21.2% time) | 4.50% (20/444) |
| Whisper base · 35 English files (`auto`, 6 rounds) | 210 | **43 / 55 ms** (104.8×) | 57 / 81 ms (76.6×) | **36.7% faster**, 210/210 pairs (−26.9% time) | 4.50% (20/444) |
| Whisper · JFK, 11.0 s (`en`) | 20 | **48 / 50 ms** | 66 / 69 ms | **1.38× faster**, 20/20 pairs (−18.5 ms) | — |
| Whisper · Spanish auto, 9.72 s (`auto`) | 20 | **52 / 52 ms** | 79 / 82 ms | **1.53× faster**, 20/20 pairs (−27.5 ms) | — |
| Whisper · English, 35.33 s (2 windows, timestamps) | 20 | **150 / 151 ms** | 237 / 239 ms | **1.58× faster**, 20/20 pairs (−86.9 ms) | — |

On the 35 English clips, median decode time was **10.8 vs 22.2 ms** (`en`) and **11.2 vs 26.7 ms** (`auto`) — over 2× faster than C++. Peak RSS was 47–50 MiB in Blood versus 161–168 MiB in C++ on the 35-clip pass, and 74–79 MiB versus 197–203 MiB in the Python-hosted 20-pair timing run.

In separate paced offline dictation checks (12 duration-stratified English clips × 2 balanced rounds, replayed at speaking speed via `.native/bin/replay` vs `.bench/cpp/bin/replay`, 0 text diffs), [bounded Metal residency (`c4da65c`)](../../docs/OPTIMIZATIONS.md#o18-maintain-bounded-metal-weight-residency) and the `0eb0d1e` Whisper changes gave:

- **Cohere Transcribe 2 (`en`, `c4da65c`):** **101 / 191 ms** vs 135 / 234 ms (24/24 pairs, paired −26.3 ms; C ABI: **90 / 160 ms** vs 127 / 253 ms, 24/24).
- **Cohere Transcribe 2 Nano (`en`, `c4da65c`):** **50 / 123 ms** vs 62 / 88 ms (17/24 pairs, paired −8.9 ms).
- **Whisper base (`en`, `0eb0d1e`):** **72 / 100 ms** vs 86 / 119 ms (22/24 pairs, paired −16.8 ms).
- **Whisper base (`auto`, `0eb0d1e`):** **65 / 93 ms** vs 93 / 115 ms (22/24 pairs, paired −28.4 ms).

## Tested package

The main run used pre-publication revision `c81a4de` (squashed before public launch). File tests used the dylib from the arm64 archive. We also checked the packaged CLI on one Qwen and one Unified recording in file and live modes. The paced sessions used two release builds of the [same replay client](../tools/latency/replay/main.blood) with the [native engine](../tools/latency/native) or the [stock library adapter](../tools/latency/reference). The native replay links the matching engine source directly. We used Blood 0.0.26 with a macOS 15.0 deployment target for transcribe.blood and 27.3 for the stock adapter.

| Artifact | SHA-256 |
| --- | --- |
| Archive | `665487fad12bdefcf8006c4ce0a962db9002e113c6d8407769f36dce9c7f5268` |
| Blood dylib | `ea731f268c6a3ea69ac758a46146f061db1055d05085b2413673823f194b6aab` |
| Blood CLI | `a978eefa54380b7a1d2b1130c22dc8a964ed6afa3c61e42fa8ed19d9f0497bd0` |
| Stock dylib | `b45f100ab2f337e4e79ea843048110cbcf9136a9415302fd06a0fe24b5785fa0` |
| Blood replay | `47efcb24449a0cb7c28e9298c11756a5620ef120a945e3f634f28410abf459a4` |
| Stock replay | `c41f0986f628c9bbd063de3cd7530a3848e35730a9da020f55f77a513cb70ce1` |

## Reproduce

From the project root, run `python3 -B bench/results/summary.py` to recompute throughput, short-clip timings and accuracy, and the two full-collection error rates. It needs no models, recordings or GPU. For short clips, the summary checks recording IDs, lengths and run orders. It scores the [Qwen](../shared/reference.tsv) and [Unified](../tools/latency/replay/unified.tsv) transcripts against the [human labels](../shared/clips.tsv) once per clip. The [replay](../tools/latency/replay/replay.py) and [C client](../tools/throughput/files.py) check every final transcript and detected language against the frozen output for that mode before accepting a timing.

### Reading the samples

- [Dictation](rc-live.tsv) uses `stock_ms` and `blood_ms` directly. The timer starts when the last sample is due. The [clip preparation code](../shared/corpus.py) trims or pads the short recordings to 100 ms past estimated speech end. That audio is part of the input. We add no delay to the timings.
- Select `mix` for Qwen HK or `en` for Unified. `yue` adds nine Cantonese controls. `flush` means streaming. `*_previews` counts displayed partial results.
- [File calls](rc-api.tsv) use the same clips. `unified-stream` feeds a complete recording in frames as fast as possible. `*_flush_ms` covers only its last call. `*_adjacent_ms` comes from the separate alternating-client test.
- The [full-file table](rc-full.tsv) has one row per collection and pass. Divide total `samples` by 16,000 and total `*_ms` by 1,000, then divide audio seconds by recognition seconds. Count `units` and `*_edits` once per collection. [Rerun the benchmark](../tools/throughput/README.md#time-the-full-common-voice-and-librispeech-sets) to calculate per-file percentiles or compare the same file in both orders. The individual logs include transcripts and stay local.
- [TDT and Whisper](rc-checkpoints.tsv) include the repetition number within each order. Each repetition is a new call on the same recording.
- Odd `pass_id` values mean C++ first and even values mean Blood first. The C client reverses clip order on the return pass. Dictation keeps clip order fixed. We exclude warmups, keep all measured pairs and use nearest-rank p95.
- `*_gpu_ms` is the union of measured Metal command intervals for that clip in a separate run. Each dictation round has one probe per engine, shown on odd passes. File probes and alternating-client controls cover only passes 1 and 2. Blank cells indicate no measurement. GPU time does not measure energy use.

### Repeat on hardware

Start at the repository root and set `pkg` to the absolute path of the directory [unpacked from the archive](../../packaging/INSTALL.md#verify-and-unpack). Run in Bash on Apple Silicon with Blood 0.0.28, Xcode command line tools, Python 3.13, `uv`, Ninja and FFmpeg. Setup fetches [pinned data and models](../shared/README.md#reproduce-phase-0). Reserve several hours on an otherwise quiet GPU for the paced replays, instrumentation and independent checks.

```sh
set -euo pipefail
checkout="$PWD"
work=$(mktemp -d)
git archive HEAD | tar -xf - -C "$work"
cd "$work"
export PATH="$HOME/.blood/bin:$PATH"
bash bench/shared/setup.sh
bash bench/tools/latency/replay/build.sh
MACOSX_DEPLOYMENT_TARGET="$(sw_vers -productVersion)" \
    blood --frozen build reference.play.main --release -o .bench/cpp/bin/replay
MACOSX_DEPLOYMENT_TARGET=15.0 bash bench/tools/latency/native/build.sh
python3.13 -B bench/tools/parity/tdt/fixtures.py
bash bench/tools/parity/whisper/setup.sh --metal-probe
lib="$pkg/lib/libtranscribe.dylib"
out=$(mktemp -d "$PWD/.bench/results/run.XXXXXXXX")
python3.13 -B bench/tools/throughput/files.py "$out/swap-wall" --candidate "$lib"
bash bench/tools/latency/native/compare.sh hk17 "$out/paired-hk"
bash bench/tools/latency/native/compare.sh unified "$out/paired"
bash bench/tools/latency/native/compare.sh unified "$out/unified-repeat"
python3.13 -B bench/tools/throughput/files.py "$out/swap-gpu" --candidate "$lib" --gpu
for model in tdt whisper; do
    python3.13 -B "bench/$model/timing.py" "$out/$model-wall" --native "$lib" --repeats 10
    python3.13 -B "bench/$model/timing.py" "$out/$model-gpu" --native "$lib" --repeats 10 --gpu
done
python3.13 -B bench/tools/throughput/files.py "$out/adjacent" --candidate "$lib" --alternate
python3.13 -B bench/tools/throughput/files.py "$out/swap-repeat" --candidate "$lib"
python3.13 -B bench/results/collect.py "$out" --candidate "$lib"
python3.13 -B bench/results/summary.py "$out"
```

The [comparison script](../tools/latency/native/compare.sh) runs the GPU probe and partial-result checks after each batch. Here we ran all three batches of uninstrumented replays first, then the probes and checks. Both replay binaries were release builds. The commands extract the measured engine and benchmark sources into a fresh directory, then add the current reporting scripts.

For full output comparisons, run the [TDT](../tools/parity/tdt/README.md#compare-a-library) and [Whisper](../tools/parity/whisper/README.md#compare-public-results) checks against fresh stock Metal captures. To repeat the [public tests](../tools/accuracy/README.md#measure-accuracy-on-public-data), use the same library and a new output directory per split.

```sh
python3.13 -B bench/tools/parity/tdt/run.py --metal --capture "$out/tdt-stock.jsonl"
python3.13 -B bench/tools/parity/tdt/run.py --native "$lib" --expected "$out/tdt-stock.jsonl"
python3.13 -B bench/tools/parity/whisper/run.py metal --record --out "$out/whisper-stock.jsonl"
python3.13 -B bench/tools/parity/whisper/run.py native --library "$lib" \
    --reference "$out/whisper-stock.jsonl" --out "$out/whisper-blood.jsonl"
for split in mce fleurs-yue test-clean test-other voxpopuli ami earnings22; do
    uv run --python 3.13 --script bench/tools/accuracy/public.py "$split" "$out/accuracy/$split" --candidate "$lib"
done
```

For the paired [Common Voice and LibriSpeech runs](../tools/throughput/README.md#time-the-full-common-voice-and-librispeech-sets), stay in the temporary checkout. Copy the updated reader with `cp "$checkout/bench/tools/accuracy/public.py" bench/tools/compatibility/swap/`, then follow the linked setup and commands. Both passes use the same frozen client source and model weights.

## Earlier package

These tests used the earlier `22dbd1c` build (Blood 0.0.26) and transcribe.cpp v0.6.0 on the [same Mac and short recordings](#recordings-and-trial-order). Both engines returned identical final transcripts for live dictation, offline dictation and file transcription. We used these recordings during tuning. See [public accuracy](accuracy.md) for a broader comparison.

### Dictation on 22dbd1c

The [same worker](../tools/latency/replay/main.blood) drove the [native](../tools/latency/native) and [C++](../tools/latency/reference) adapters. We ran each Qwen clip once per engine order and each Unified clip twice per order, including the [repeat after C++ stalls](#unified-repeat).

| Mode | Blood median / p95 from last sample | C++ median / p95 | GPU ms per audio second, Blood / C++ |
| --- | ---: | ---: | ---: |
| Qwen HK · live | 87 / 151 ms | 254 / 552 ms | 225 / 426 |
| Qwen HK · offline | 210 / 376 ms | 242 / 376 ms | 47 / 61 |
| Unified · live | 58 / 96 ms | 61 / 152 ms | 168 / 206 |
| Unified · offline | 72 / 118 ms | 73 / 127 ms | 9 / 11 |
| Unified · streaming | 38 / 69 ms | 51 / 107 ms | 167 / 204 |

### Transcription on 22dbd1c

The [C client](../tools/throughput/files.c) processed complete recordings from memory. Both engines scored 4.85% mixed error on Qwen and 1.58% word error on Unified.

| Short recordings | Blood speed | C++ speed | Blood median / p95 | C++ median / p95 | Blood faster | Median saving per pair |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen HK | 23.8× | 20.0× | 166 / 291 ms | 201 / 340 ms | 138/138 | 29.9 ms |
| Unified | 110.4× | 90.9× | 36 / 66 ms | 45 / 91 ms | 70/70 | 4.8 ms |

### Longer recordings

We joined the same recordings in ID order, keeping their short pauses. A file could change speakers mid-sentence. These are stress tests. An uninterrupted meeting can behave differently.

| Model and input | Blood speed | C++ speed | Blood errors | C++ errors |
| --- | ---: | ---: | ---: | ---: |
| Qwen · 5 files of 56–58 s | 23.2× | 21.4× | 56/886 | 56/886 |
| Qwen · 2 files of 141–145 s | 20.7× | 19.8× | 155/886 | 155/886 |
| Unified · 3 files of 48–58 s | 123.3× | 137.6× | 7/444 | 7/444 |
| Unified · 1 file of 163 s | 116.3× | 125.7× | 9/444 | 11/444 |

Qwen’s text matched across engines. Joining the clips into two files raised the mixed error rate from 4.85% to **17.49%** and reduced English words retained from 86 to 66 of 102. This experiment changes both the duration and the surrounding speech.

Unified's [C++ implementation](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/docs/models/parakeet-unified-en-0.6b.md) limits each frame’s surrounding context after 120 seconds. [Blood](../../native/parakeet/engine.blood#L59-L62) uses the full recording. In two different clip orders the engines agreed at exactly 120 seconds. One extra silent sample changed the C++ result in both orders. One change affected only punctuation. Setting `TRANSCRIBE_PARAKEET_FULL_ATTENTION_MAX_S=600` in C++ restored exact agreement on all six controls, including the 163-second file and the upstream 306-second `dots-full.wav` sample. The table uses stock defaults.

### Where the time goes

For each engine, we sorted 138 Qwen calls by total wait and averaged the stages of the two middle calls. This preserves the median total. Taking each stage’s median separately would mix different calls.

| Dictation stage | Blood | C++ |
| --- | ---: | ---: |
| Wake the client and submit the last frame | 4.91 ms | 6.83 ms |
| Wait for the worker | 0.02 ms | 0.01 ms |
| Run final recognition | 82.45 ms | 247.19 ms |
| Return text to the caller | 0.02 ms | 0.01 ms |
| **Last sample to final text** | **87.40 ms** | **254.04 ms** |

**Inside final recognition.** A separate diagnostic run instrumented the final pass on all 69 Qwen clips. These averages describe that run and cannot be added to the median above. All 69 final transcripts matched.

| Mean work per final transcript | Blood | C++ |
| --- | ---: | ---: |
| Extract audio features | 0.75 ms | 1.34 ms |
| Encode speech | 21.50 ms | 28.46 ms |
| First decoder pass, including verification of draft tokens in Blood | 55.07 ms | 54.63 ms |
| Generate or correct the remaining text | 11.23 ms | 136.18 ms |
| Setup and other work | 0.20 ms | 4.44 ms |
| **Total recognition** | **88.74 ms** | **225.05 ms** |

Blood finished 41 of the 69 clips in the first decoder pass. On average, it needed 1.23 more passes per clip versus 13.70 for C++. The first pass cost about the same in both engines. Skipping repeated generation accounts for most of the difference. Queueing is separate and can grow when the engine is still producing a partial result.

**Qwen transcription** starts from scratch. The [C client](../tools/throughput/files.c) reads the stage timers after stopping the clock. As in the first table, each column describes the two middle calls by total time.

| Transcription stage | Blood | C++ |
| --- | ---: | ---: |
| Extract audio features | 0.50 ms | 0.49 ms |
| Encode speech | 17.65 ms | 23.72 ms |
| Decode text | 148.01 ms | 175.90 ms |
| Other call time | 0.05 ms | 1.07 ms |
| **Submit to final transcript** | **166.22 ms** | **201.18 ms** |

### Accuracy

For the larger sets, see [English word error](accuracy.md#english), [Cantonese checkpoints](accuracy.md#cantonese), [mixed-language dictation](accuracy.md#dictation-on-unfamiliar-recordings) and [what silence filters miss](accuracy.md#silence-and-short-replies).

Across the main replays, the pause test and the second speech corpus, all 7,404 Blood partial results matched independent stock inference on the same audio prefixes. We count each unique clip once, even when timings include repeated passes. The [scorer](../shared/score.py) folds case and ignores most punctuation. Each Han character, English word or run of digits counts as one unit. Traditional and Simplified forms stay distinct.

- **Qwen.** With a Cantonese hint, both engines made 43 edits in 886 [mixed units](../shared/README.md#cantonese-and-english-in-one-utterance). Both kept 86/102 English words, 18/20 names or terms and 120/148 language switches. [Silence and noise can produce text](../tools/parity/qwen/README.md#correctness).
- **Unified.** Dictation and transcription each made 7 errors in 444 English words. Compare each mode with [its own stock output](../tools/parity/unified/README.md#how-the-modes-differ).
- **Additional mixed speech.** On [48 untrimmed recordings](../tools/latency/dictation/README.md#check-mixed-speech-from-another-source), all 144 final transcripts matched across engines. Both made 55 edits in 806 units in each setting, including automatic language detection. We checked all 582 Blood partial results independently on stock. Last sample to final text (p50 / p95) took 479 / 742 ms in C++ and 105 / 166 ms in Blood. This check ran C++ first only. The recordings have no labeled speech endpoint.

### Work during dictation

Hiding live text leaves recognition running. In a separate Qwen check, the median wait was 85 ms with previews ignored, 83 ms with them read and 217 ms with recognition deferred. All 69 transcripts matched. A single run can’t establish a two-millisecond difference.

Unified can also keep the streaming final (`.Stream`). It changed the text on 29 of 35 recordings compared with a full pass. Six differed even after scoring normalization, including “Edison” becoming “Addison”. This faster option made 10 word errors instead of 7.

### Streaming calls on a complete file

Sending a complete file to Unified in 20 ms frames as fast as possible took 412 / 1,323 ms in Blood and 545 / 1,909 ms in C++ (median / p95). Blood was faster on 70/70 pairs, saving a median 138.5 ms per pair. Timing only the final call would show 25 ms in Blood and 33 ms in C++, omitting the earlier work.

### Run order

We repeated the transcription and streaming calls with two warm clients, one per library. They took turns on each recording and swapped who went first on the return pass. Blood won 273/278 pairs. The first two timing columns below give the median saving per pair in the original runs. The last column shows the alternating run.

| Workload | C++ first | Blood first | Adjacent pairs |
| --- | ---: | ---: | ---: |
| Qwen · one call | 28.9 ms faster | 30.8 ms faster | 36.5 ms faster |
| Unified · one call | 5.8 ms faster | 3.9 ms faster | 4.5 ms faster |
| Unified · streaming calls | 137.4 ms faster | 147.3 ms faster | 210.3 ms faster |

### Qwen live transcription

The median wait was 90 ms with C++ first and 86 ms with Blood first. Resampling 43 speakers as groups (1,999 draws, seed 1441) gave a 95% range of 82–95 ms for Blood’s median.

Blood finished within 100 ms on 94 of 138 replays. It did so on 89/102 replays under five seconds and 5/36 longer ones. We chose that split after seeing the timings. Even with an exact preview, 12/16 longer replays missed the target.

**What happens at release.** In the 25 pairs where both engines were still decoding a partial result, the median wait for final recognition to start fell from 168 ms in C++ to 4.4 ms in Blood. In the 70 pairs where both were free, Blood still saved a median 113 ms per pair. The groups contain different recordings, so the difference between them does not isolate the effect of cancellation.

**Partial results can change.** The first text appeared a median 505 ms after recording started. Its first scored character or word differed from the final transcript on 112/138 replays. The first two scored units settled at 1,308 ms in Blood and 1,343 ms in C++. We count them as stable once they survive all later revisions. Blood retracted text on 424/1,082 updates between partial results and 38/138 releases. C++ did so on 411/1,043 transitions and 45/138 releases.

### Unified repeat

Thirteen C++ calls in one pass took over 175 ms. The longest took 5.44 seconds, almost entirely in inference. We couldn’t identify the cause. We repeated both orders and kept both the initial run and the repeat. The final column gives the median change per pair.

| Mode | C++ p50 / p95, ms | Blood p50 / p95, ms | Blood wins | Blood per pair |
| --- | ---: | ---: | ---: | ---: |
| Live · initial | 64 / 364 | 60 / 94 | 43/70 | 2.9 ms faster |
| Live · repeat | 58 / 106 | 57 / 97 | 49/70 | 7.7 ms faster |
| Offline · initial | 76 / 222 | 75 / 118 | 35/70 | 0.1 ms faster |
| Offline · repeat | 71 / 108 | 67 / 119 | 39/70 | 2.5 ms faster |
| Streaming · initial | 51 / 150 | 39 / 75 | 56/70 | 10.0 ms faster |
| Streaming · repeat | 51 / 80 | 36 / 59 | 63/70 | 14.4 ms faster |

In live mode, the first preview appeared after a median 1.32 s in both engines. Blood retracted text on 24/140 final results and C++ on 25/140.

We isolated the effect of preparing Unified weights on `dfae719`. Asking Metal to keep weights resident every 400 ms during offline capture saved 12.7 ms per pair against the same build without the hint, winning 59/70 pairs. We rotated all six orders of C++, Blood and Blood with preparation across six groups of clips, then reversed the sequence. Preparation performs no recognition and leaves one-shot C calls unchanged.

### Qwen after a ten-second pause

Each of 69 mixed clips ran under three conditions. We rotated all six orderings. The gap measures application inactivity. We did not measure GPU power states. First text and stable opening are measured from recording start. All three columns show medians.

| Qwen live transcription | First text | Stable opening | Last sample to final text |
| --- | ---: | ---: | ---: |
| Back to back | 485 ms | 1,287 ms | 81 ms |
| After a 10 s gap | 560 ms | 1,301 ms | 82 ms |
| Same gap, decode 100 ms of silence at recording start | 486 ms | 1,306 ms | 82 ms |

The silence warm-up took a median of 136 ms during capture. Compared clip by clip with the same gap, warm-up brought the first partial result forward on 67/69 recordings, with a median saving of 62 ms. It delayed the stable opening by 1.0 ms and the final transcript by 1.2 ms at the median. The default leaves it off. All 1,835 displayed partial results matched independent stock inference.

### Other checkpoints

Each row uses **one recording**, repeated ten times per order. These are timing checks on individual files. The [TDT timer](../tools/parity/tdt/README.md#paired-timing) includes Python result construction. The [Whisper timer](../tools/parity/whisper/README.md#measure-warm-inference) covers the native call.

| Checkpoint and recording | C++ p50 / p95, ms | Blood p50 / p95, ms | Blood wins | Paired saving |
| --- | ---: | ---: | ---: | ---: |
| TDT · English, 3.64 s | 43 / 56 | 39 / 46 | 19/20 | 9.2 ms |
| TDT · German, 11.16 s | 91 / 101 | 87 / 104 | 15/20 | 4.5 ms |
| TDT · Russian, 33.84 s | 260 / 262 | 244 / 250 | 20/20 | 15.5 ms |
| Whisper · JFK, 11 s | 67 / 68 | 61 / 63 | 20/20 | 6.3 ms |
| Whisper · Spanish auto, 9.72 s | 80 / 81 | 70 / 72 | 20/20 | 9.6 ms |
| Whisper · English, 35.33 s | 243 / 247 | 226 / 230 | 20/20 | 16.3 ms |

TDT’s German case was sensitive to order. Blood saved 5.3 ms per pair with C++ first, trailed by 0.1 ms with Blood first and had a higher p95 overall.

[TDT](../tools/parity/tdt/README.md#compare-a-library) matched all 25 stock Metal cases, including 488 timed tokens. Its eight labeled recordings had 5 errors in 188 words.

[Whisper](../tools/parity/whisper/README.md#compare-public-results) matched all 27 cases, including expected errors, and all 20 successful sequences of accepted token IDs. On the four labeled files, the two engines made 5/38 Japanese, 14/36 Korean, 1/92 Indonesian and **70/75 Mandarin** character errors, one file per language.

### GPU time and memory

GPU times come from separate instrumented runs. We count overlapping command buffers once. GPU times can exceed wall times from a different run. Peak RSS is the largest process resident size in the wall run, including the client. It omits some mapped and GPU memory and cannot establish total memory savings.

| Workload | Median GPU ms per call, C++ / Blood | Peak RSS MiB, C++ / Blood |
| --- | ---: | ---: |
| Qwen · one call | 186 / 161 | 382 / 50 |
| Unified · one call | 33 / 22 | 198 / 58 |
| Unified · streaming calls | 461 / 385 | 191 / 58 |
| TDT, English · German · Russian | 33 / 25 · 63 / 41 · 175 / 116 | 314 / 158 |
| Whisper, JFK · Spanish · English | 48 / 46 · 56 / 50 · 162 / 152 | 197 / 71 |

### How these measurements compare

| Project | What it measures | What to compare here |
| --- | --- | --- |
| [Hex](https://github.com/anomalyco/hex/blob/dev/docs/perf.md) | Time from the stop command through final processing and History | Our timer ends earlier, when the caller gets the text. |
| [NVIDIA Riva](https://docs.nvidia.com/deeplearning/riva/user-guide/docs/asr/asr-performance.html) | Simulated microphone input for streaming, separate throughput tests with parallel requests | We send audio in real time for dictation and use one request at a time for both workloads. |
| [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/tools/transcribe-bench/main.cpp#L391-L436) | Time inside `transcribe_run` and individual model stages | Our transcription clock includes fetching the final transcript. |
| [FluidAudio Unified](https://github.com/FluidInference/FluidAudio/blob/main/Sources/FluidAudio/ASR/Parakeet/Unified/benchmark.md) | Total audio divided by elapsed processing time, and total errors divided by reference words | We use those ratios on short recordings and the full LibriSpeech clean split. |
| [Koelony](https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK) | Cantonese character errors, mixed-language errors and English word recall | We keep Traditional and Simplified characters distinct and track English words and names separately. |

### Reproduce the earlier runs

The pre-release `22dbd1c` raw TSVs are omitted from the release tree; the [hardware procedure](#repeat-on-hardware) above covers the current candidate (`rc-live.tsv`, `rc-api.tsv`, `rc-full.tsv`). To repeat the two additional diagnostics on your own hardware, run the following commands with a fresh output directory.

```sh
python3.13 -B bench/tools/latency/dictation/holdout.py "$out/holdout" --live
python3.13 -B bench/tools/latency/replay/replay.py --native --model hk17 --out "$out/pause" pause
python3.13 -B bench/tools/latency/replay/report.py "$out/pause" --model hk17 --suite pause --verify-previews
```

The main comparisons use fresh processes in C++, Blood, Blood, C++ order. For the timing pairs, `pass_id` 1 means C++ first and 2 means Blood first. These correspond to `pass` 0 and 1 in the C client logs. The C client reverses the recording order for its second pass. The dictation test keeps it fixed. We exclude warmups, pool both orders, and use nearest-rank p95. Win counts include repeats.

- In the dictation tables, `stock_ms` and `blood_ms` start when the last sample is due.
- `mix` marks the primary Cantonese–English group. `yue` contains nine other Cantonese recordings. `en` contains 35 English recordings.
- In dictation tables, `live` processes speech during capture, `offline` waits until release and `flush` keeps the streaming final. In transcription tables, `unified-stream` uses streaming calls.
- For each engine (`stock_` or `blood_`), `release_changed` marks any change from the last partial result, including appends. Only a retraction of displayed words or characters sets `release_edit`.
- Dictation GPU measurements appear on pass 1 only. Blank cells mean the quantity was unavailable or did not apply.

### Package checks on 22dbd1c

The archive passed 99 [client launches](../tools/compatibility/swap/README.md) including [TypeScript, Rust and Swift](../tools/compatibility/bindings/README.md), library replacement and rollback. Both libraries passed all three buffered-stream extension tests. Five of 42 separate tests without a model require a CPU backend and failed on Blood.

The unmodified Python suite passed 187 cases and skipped 47. Nine tests require CPU inference and 16 use other model families. Those 25 failed on Blood and passed on stock. All eight Whisper checks adapted to Metal passed on both libraries.

The [packaging checks](../../packaging/README.md) used a fresh directory on the same Mac. An offline rebuild from the signed Git commit and package headers reproduced both binaries byte for byte. We have not tested a second Mac or signed the binaries for distribution.

| Tested artifact | SHA-256 |
| --- | --- |
| CLI | `060e1a17ab9230ea8c9e2815d879431e373022eaa58b46a564b5b11b437a3ee3` |
| Dylib | `cd36a0e64d5e9bccd71ea18b80fe4d1acb4cc999b734e37fb3acf275f54d5416` |
| Archive | `6537692ddef86080ed464d8d93f4f79964549905eed89cc472e30f38fe30f2ec` |
