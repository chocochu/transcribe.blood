# transcribe.blood v0.4.0 on Apple M4 Pro

**Whisper `base.en` transcribed 23 min 52 s of English in 1.58 s (905× real time).** That took 20.7% less time than blood-stt v0.1.0 on the same three [LibriSpeech](https://www.openslr.org/12/) files. Both used stock F16 weights. We included process launch, model loading, file I/O and exit.

| Model | **transcribe.blood v0.4.0** | blood-stt v0.1.0 | whisper.blood v2 `--chunks` | whisper.cpp v1.9.6 `-p 4` | transcribe.cpp v0.6.0 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whisper base.en | **1.58 s** | 1.99 s | 2.32 s | 6.07 s | 9.68 s |
| Whisper small.en | **4.77 s** | 5.68 s | 7.90 s | 16.63 s | 20.84 s |
| TinyASR en-es-it-pt | **3.62 s** | 6.69 s | — | — | — |

With `base.en`, v0.4.0 made 110 errors in 4,010 reference words. Both blood-stt and whisper.blood `--chunks` made 109. With `small.en`, v0.4.0 made 64 errors and took 16.2% less time than blood-stt. TinyASR used 45.8% less time than blood-stt on CPU.

In [live dictation](#live-dictation), TinyASR returned the final text **43 ms** after the last sound on four French clips, compared with **103 ms** for blood-stt. With a pause before release, both took about 1 ms.

We measured the v0.4.0 engine at [`fe13e85`](https://github.com/chocochu/transcribe.blood/tree/fe13e85f10c85d63fd940b57ce1c0414ab4c0e21) on one 48 GB M4 Pro. [Compare v0.3.0 with v0.4.0](0.4.0.md) for changes in speed, accuracy and memory.

**The v0.4.0 CLI and Blood sessions use the faster paths by default** for eligible files and TinyASR live dictation. Split points, words and punctuation can change. Use `--parity` for the earlier file decoder, `--live --parity` for the earlier TinyASR previews and final, or `model.session(.None, true)` in Blood. The C API keeps its original decoder.

[File speed](#file-speed) · [How it works](#where-the-time-went) · [Dictation](#dictation) · [Live dictation](#live-dictation) · [Startup and serving](#startup-and-serving) · [Accuracy](#accuracy) · [Method](#method) · [Trial data](#trial-data)

## File speed

Each time is a median in **seconds**. We added the elapsed times for all the files in one round, then took the median across rounds. For the cuts we used the first 30 s or 240 s of each of readers 1284, 1995 and 260. The full recordings contain 4,010 words. The five-file set adds readers 1320 and 2094 for 39 min 42 s and 6,825 words. Word error rate (WER) is the total insertions, substitutions and deletions divided by reference words. Lower time and WER are better.

### Whisper base.en

| Engine | 3 × 30 s | 3 × 240 s | 3 full | 5 full | 3-file speed | WER 3 | WER 5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood v0.4.0** | 0.41 | 1.04 | 1.58 | 2.67 | 905× | 2.74% | 3.08% |
| transcribe.cpp v0.6.0 | 1.05 | 5.10 | 9.68 | 16.31 | 148× | 3.19% | 3.43% |
| whisper.cpp v1.9.6 greedy | 1.19 | 5.81 | 10.96 | 18.38 | 131× | 3.07% | 3.37% |
| blood-stt v0.1.0 | 0.94 | 1.35 | 1.99 | 3.38 | 718× | 2.72% | 3.14% |
| whisper.blood v2 | 0.85 | 2.00 | 3.17 | 5.40 | 452× | 3.12% | 3.41% |
| whisper.blood v2 `--chunks` | 0.56 | 1.44 | 2.32 | 3.88 | 617× | 2.72% | 3.08% |
| whisper.cpp v1.9.6 `-p 4` | 1.13 | 3.57 | 6.07 | 10.26 | 236× | 4.19% | 4.18% |
| whisper.cpp v1.9.6 default | 1.44 | 8.22 | 15.85 | 26.89 | 90× | 2.79% | 3.12% |

**Check the transcript on short inputs.** On the first 30 s of reader 260, whitespace-separated word counts were **transcribe.blood v0.4.0** 70, whisper.blood `--chunks` 3, whisper.blood 70, blood-stt 62. The recording contains four complete utterances by 27.47 s. We report WER for the full recordings because the cuts can end in the middle of a word.

### Whisper small.en

| Engine | 3 × 30 s | 3 × 240 s | 3 full | 5 full | 3-file speed | WER 3 | WER 5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood v0.4.0** | 0.83 | 2.85 | 4.77 | 8.03 | 300× | 1.60% | 2.17% |
| transcribe.cpp v0.6.0 | 1.88 | 10.96 | 20.84 | 34.94 | 69× | 1.90% | 2.45% |
| whisper.cpp v1.9.6 greedy | 2.37 | 12.42 | 23.99 | 40.31 | 60× | 1.87% | 2.43% |
| blood-stt v0.1.0 | 1.87 | 3.50 | 5.68 | 9.64 | 252× | 2.00% | 2.49% |
| whisper.blood v2 | 1.80 | 5.86 | 9.87 | 16.50 | 145× | 2.09% | 2.52% |
| whisper.blood v2 `--chunks` | 1.46 | 4.24 | 7.90 | 13.17 | 181× | 1.80% | 2.30% |
| whisper.cpp v1.9.6 `-p 4` | 2.54 | 9.28 | 16.63 | 28.04 | 86× | 2.59% | 3.06% |
| whisper.cpp v1.9.6 default | 2.80 | 16.23 | 31.64 | 52.99 | 45× | 2.09% | 2.51% |

Across the two stock models v0.4.0 was fastest in 30 of 30 round totals, including the overlapping three- and five-file sets. It beat blood-stt in 84 of 84 individual timings and `--chunks` in 80 of 84. All 4 faster `--chunks` runs came from the three-word answer above.

**Accuracy differed by model.** On three files, `base.en` made 110 errors versus 109 for blood-stt and 109 for `--chunks`. On five files it made 210, the same as `--chunks` and four fewer than blood-stt. On five files `small.en` made 148 errors versus 170 for blood-stt and 157 for `--chunks`. v0.4.0 returned the same text every time for each stock file and cut.

<details>
<summary>How often v0.4.0 was fastest, timing ranges and peak memory</summary>

Each fraction counts rounds where v0.4.0 took less total time than every alternative in that column. The three- and five-file sets share recordings.

| Rounds won | 3 × 30 s | 3 × 240 s | 3 full | 5 full |
| --- | ---: | ---: | ---: | ---: |
| base.en F16 | 5/5 | 5/5 | 5/5 | 3/3 |
| base.en ACFT | — | — | 3/3 | 3/3 |
| small.en F16 | 3/3 | 3/3 | 3/3 | 3/3 |
| small.en ACFT | — | — | 3/3 | 3/3 |

The individual process counts compare the same recording and round. We count each process once even when a reader appears in two totals. The last column takes the median of the per-process percentage reductions.

| Individual process wins | vs blood-stt v0.1.0 | vs whisper.blood v2 (chunks or trim) | Median time saved vs blood-stt v0.1.0 |
| --- | ---: | ---: | ---: |
| Whisper base.en | 51/51 | 47/51 | 23.5% |
| Whisper small.en | 33/33 | 33/33 | 18.2% |
| Whisper base.en ACFT | 15/15 | 15/15 | 20.4% |
| Whisper small.en ACFT | 15/15 | 15/15 | 15.6% |
| TinyASR en-es-it-pt | 15/15 | — | 44.2% |

Ranges show minimum and maximum round totals in seconds. Errors are median counts. Memory columns are the maximum across the five-file runs in MiB. macOS reports resident set size (RSS) and physical footprint separately. Footprint includes GPU allocations that RSS can miss.

**Whisper base.en**

| Engine | 3-file range | 5-file range | Errors 3 / 5 | RSS | Footprint |
| --- | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood v0.4.0** | 1.58–1.62 | 2.67–2.75 | 110 / 210 | 119 | 373 |
| transcribe.cpp v0.6.0 | 9.63–9.76 | 16.28–16.39 | 128 / 234 | 220 | 258 |
| whisper.cpp v1.9.6 greedy | 10.91–11.04 | 18.35–18.45 | 123 / 230 | 377 | 416 |
| blood-stt v0.1.0 | 1.98–2.03 | 3.37–3.57 | 109 / 214 | 329 | 580 |
| whisper.blood v2 | 3.16–3.20 | 5.40–5.43 | 125 / 233 | 304 | 506 |
| whisper.blood v2 `--chunks` | 2.30–2.35 | 3.87–3.88 | 109 / 210 | 312 | 770 |
| whisper.cpp v1.9.6 `-p 4` | 6.04–6.11 | 10.21–10.29 | 168 / 285 | 505 | 545 |
| whisper.cpp v1.9.6 default | 15.83–15.88 | 26.86–26.97 | 112 / 213 | 476 | 514 |

**Whisper small.en**

| Engine | 3-file range | 5-file range | Errors 3 / 5 | RSS | Footprint |
| --- | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood v0.4.0** | 4.76–4.82 | 8.02–8.09 | 64 / 148 | 116 | 689 |
| transcribe.cpp v0.6.0 | 20.76–21.04 | 34.82–35.15 | 76 / 167 | 268 | 307 |
| whisper.cpp v1.9.6 greedy | 23.87–24.12 | 40.24–40.43 | 75 / 166 | 807 | 846 |
| blood-stt v0.1.0 | 5.68–5.69 | 9.60–9.64 | 80 / 170 | 984 | 1,292 |
| whisper.blood v2 | 9.86–9.87 | 16.49–16.51 | 84 / 172 | 952 | 1,256 |
| whisper.blood v2 `--chunks` | 7.87–7.94 | 13.15–13.23 | 72 / 157 | 961 | 1,519 |
| whisper.cpp v1.9.6 `-p 4` | 16.62–16.66 | 27.99–28.06 | 104 / 209 | 1,089 | 1,129 |
| whisper.cpp v1.9.6 default | 31.54–31.84 | 52.89–53.22 | 84 / 171 | 977 | 1,016 |

**TinyASR en-es-it-pt**

| Engine | 3-file range | 5-file range | Errors 3 / 5 | RSS | Footprint |
| --- | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood v0.4.0** | 2.62–4.24 | 4.33–6.48 | 149 / 281 | 661 | 657 |
| blood-stt v0.1.0 | 4.79–7.02 | 7.91–12.64 | 151 / 289 | 565 | 564 |

The peak footprint for v0.4.0 was lower than blood-stt’s with both Whisper models and higher with TinyASR (657 vs 564 MiB).

</details>

<details>
<summary>All eight whisper.blood timing controls passed</summary>

We kept all rounds in the main tables. The [whisper.blood timing filter](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/bench/run_bench.py) keeps rounds whose four-minute whisper.cpp control falls within 5% of the fastest. All eight rounds passed, so the filter leaves the medians unchanged.

**base.en** kept 5 of 5 rounds. The controls took 2.16, 2.13, 2.13, 2.12, 2.16 s.

**small.en** kept 3 of 3 rounds. The controls took 4.53, 4.56, 4.56 s.

</details>

### TinyASR on CPU

We used the same compressed en-es-it-pt pack for both engines. The other engines in this comparison cannot run this model.

| Engine | 3 full | 5 full | 3-file speed | WER 3 | WER 5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood v0.4.0** | 3.62 | 5.64 | 395× | 3.72% | 4.12% |
| blood-stt v0.1.0 | 6.69 | 10.33 | 214× | 3.77% | 4.23% |

<details>
<summary>What changes when both libraries get the same CPU pool?</summary>

The main comparison uses the normal runtime pool. Our TinyASR decoder requests up to eight workers per layer. The blood-stt README command requests four. Multiple pieces can also run in parallel.

For this control we set `BLOOD_THREADS` to four and then eight for both processes, matching the per-layer setting as well. We kept beam width four. The pool size is a scheduling target. We used five model loads for the **11.76 s / 58.80 s** cells and three rounds of fresh processes for the five full English files. v0.4.0 kept its text at both settings. At eight workers, blood-stt changed “survived” to “survive” on the longer en-ru-uk example, increasing errors from seven to eight. Two full en-es-it-pt files also changed in punctuation or case. The five-file counts stayed at 281 errors for v0.4.0 and 289 for blood-stt in all rounds.

| Workers | Engine | en-es-it-pt (ms) | fr-de (ms) | en-ru-uk (ms) | Five files (s) |
| --- | --- | ---: | ---: | ---: | ---: |
| 4 | v0.4.0 | 58.2 / 185.4 | 79.7 / 241.4 | 78.2 / 217.7 | 7.390 |
| 4 | blood-stt v0.1.0 | 82.8 / 327.8 | 104.9 / 376.5 | 106.5 / 329.7 | 13.584 |
| 8 | v0.4.0 | 66.0 / 166.6 | 62.7 / 164.0 | 66.7 / 155.5 | 5.300 |
| 8 | blood-stt v0.1.0 | 74.4 / 258.0 | 88.8 / 231.8 | 100.5 / 219.6 | 8.917 |

Over the full-file runs the ratio of CPU seconds to wall seconds was 4.6 for v0.4.0 and 3.8 for blood-stt at four workers. At eight workers it was 7.4 and 6.0. This includes startup, voice detection where used and file I/O.

</details>

### ACFT English checkpoints

[FUTO’s audio context fine-tuning (ACFT)](https://github.com/futo-org/whisper-acft) lets Whisper work with shorter audio windows. In the [150 file trials](files-acft-0.4.0.tsv), each engine received the same fine-tuned English weights within a model size. Only whisper.blood v2 used `--trim`. FUTO used English FLEURS for training, so interpret the FLEURS scores with that overlap in mind.

| ACFT | Engine | 3 full (s) | 5 full (s) | JFK (ms) | 5-file WER | FLEURS WER |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| base.en | **transcribe.blood v0.4.0** | 1.61 | 2.69 | 97 | 3.19% | 7.51% |
| base.en | transcribe.cpp v0.6.0 | 9.57 | 16.21 | 199 | 4.13% | 8.07% |
| base.en | whisper.cpp v1.9.6 greedy | 10.90 | 18.36 | 242 | 3.34% | 8.12% |
| base.en | blood-stt v0.1.0 | 2.00 | 3.38 | 163 | 3.24% | 7.23% |
| base.en | whisper.blood v2 `--trim` | 1.88 | 3.16 | 120 | 3.24% | 7.56% |
| small.en | **transcribe.blood v0.4.0** | 4.83 | 8.11 | 164 | 2.21% | 5.55% |
| small.en | transcribe.cpp v0.6.0 | 20.77 | 34.88 | 332 | 2.48% | 5.78% |
| small.en | whisper.cpp v1.9.6 greedy | 24.29 | 40.72 | 447 | 2.39% | 5.78% |
| small.en | blood-stt v0.1.0 | 5.69 | 9.57 | 299 | 2.39% | 5.50% |
| small.en | whisper.blood v2 `--trim` | 6.65 | 11.15 | 224 | 2.23% | 5.74% |

### Whisper large-v3-turbo

Times in seconds on the first 12 s, first 60 s and all of reader 1284. transcribe.blood v0.4.0 and blood-stt used five new rounds. The C++ figures come from the [earlier comparison](readme-comparison-0.3.0.md#starting-a-new-process-for-each-file).

| Turbo Q8 | 12 s | 60 s | 475.27 s | Full WER |
| --- | ---: | ---: | ---: | ---: |
| **transcribe.blood v0.4.0** | 0.30 | 0.97 | 6.73 | 1.03% |
| transcribe.cpp v0.6.0 | 0.74 | 2.06 | 12.74 | 0.89% |
| whisper.cpp v1.9.6 greedy | 1.38 | 2.70 | 13.70 | 0.89% |
| blood-stt v0.1.0 | 0.38 | 1.14 | 7.05 | 2.26% |

## Where the time went

The main gain came from processing independent windows together. We changed one setting at a time in a local build of [blood-stt’s scheduler](https://github.com/forktheseguys/blood-stt/blob/932a5d53b619edc09993bd147e1174ee33981d34/ears/card.blood#L803-L919) to isolate the effect of concurrency on the three full `base.en` files.

| Maximum simultaneous windows | 1 | 4 | 8 | 16 | 24 |
| --- | ---: | ---: | ---: | ---: | ---: |
| blood-stt v0.1.0 after load, three files (s) | 10.27 | 3.83 | 2.61 | 2.01 | 1.71 |

All five settings returned the same text. This experiment isolates concurrency within blood-stt. Its one-window setting has different split points and kernels from our old decoder. Two smaller gains came from overlapping encoder work and packing audio keys and values into four bits. In separate paired tests on the same files, serial encoding took 2.21 s versus 1.73 s with overlap. A half-precision cache took 1.88 s and 857 MiB versus 1.71 s and 581 MiB with four bits.

- **Whisper** follows [whisper.blood’s pause-based cuts](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/src/chunks.blood). Our [batch decoder](../../native/whisper/batch.blood) groups up to 24 windows within a 640 MiB attention-cache budget. It shares weight reads, retires finished rows and retries suspect windows with the original decoder. [F16 matrix products](../../native/compute/metal/kernels/matmul.metal#L144) with complete 32-value blocks skip a bounds check on each load. Over six runs on the three files after loading the model, this cut median time from 1.623 to 1.518 s on `base.en` and 5.421 to 5.109 s on `small.en`, with identical text. Short files use less padding. The multilingual path detects the language once from the first audible window.
- **TinyASR** decodes [independent pieces](../../native/tiny/offline.blood) in parallel on a shared CPU pool. It divides a minute of speech into four pieces and uses up to eight workers per layer. It looks for a pause within four seconds of each target cut and keeps every piece within 24 seconds. This avoids repeatedly checking for sentence endings on files. Short replies and pieces ending in audible sound get 320 ms of trailing silence to help the decoder recover the last word.
- **Parakeet TDT** keeps adjacent cuts within its cached range of relative positions and reuses their projections. It prepares the next spectrogram and advances the previous prediction while Metal encodes the [current window](../../native/parakeet/offline.blood). Q8 file decoding uses signed-byte dot products on Apple Silicon.
- **Startup** follows [whisper.blood’s device lookup](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/src/metal_bridge.m#L38-L43) on single-GPU Macs and [blood-stt’s shared mapping](https://github.com/forktheseguys/blood-stt/blob/932a5d53b619edc09993bd147e1174ee33981d34/ears/card.blood#L438-L465) for read-only weight pages.

## Dictation

With the model loaded, the v0.4.0 median beat blood-stt on **26 of 26** model and duration pairs. It was faster in **154 of 154** paired trials against blood-stt. Cohere 2 Nano ran on Metal here and on CPU in blood-stt.

Each cell gives the processing time in **milliseconds** for **11.76 s / 58.80 s** of audio. We used the same FLEURS recordings across engines in each row. They match the durations in blood-stt’s README, which omits clip IDs. A dash means we have no comparable measurement. These are unpaced file requests. Speaking-speed results are separate.

### After loading the model

Each independent load included one unmeasured short request before the timed requests. We alternated short and long order. We measured five loads per model and nine for each Parakeet TDT model. Our [replay client](../tools/latency/replay/main.blood) submitted 20 ms frames to a Blood session and waited for the final text. blood-stt uses its internal timer. The whisper.blood server includes WAV reading and communication with the client.

| Model | **v0.4.0** | transcribe.cpp v0.6.0 | whisper.cpp v1.9.6 | blood-stt v0.1.0 | whisper.blood v2 chunks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whisper base.en | 46.4 / 109.2 | 90.4 / 334.4 | 92.8 / 385.2 | 182.1 / 163.0 | 71.4 / 143.5 |
| Whisper small.en | 115.1 / 299.3 | 227.4 / 788.3 | 237.5 / 877.2 | 188.0 / 419.6 | 192.3 / 458.2 |
| TinyASR en-es-it-pt | 45.8 / 117.8 | — | — | 83.4 / 207.0 | — |
| TinyASR fr-de | 65.3 / 165.0 | — | — | 108.2 / 250.7 | — |
| TinyASR en-ru-uk | 65.2 / 150.6 | — | — | 109.6 / 223.8 | — |
| Parakeet v3 | 59.8 / 216.9 | 92.0 / 454.2 | — | 66.0 / 239.8 | — |
| Parakeet Ultra | 59.0 / 218.1 | 90.7 / 500.3 | — | 66.2 / 239.1 | — |
| Parakeet v2 | 56.6 / 214.0 | 84.6 / 427.4 | — | 66.8 / 237.1 | — |
| Cohere 2 Nano | 51.6 / 239.5 | 83.7 / 385.4 | — | 261.2 / 543.1 | — |
| Whisper base | 40.3 / 102.9 | 96.1 / 341.1 | 122.2 / 390.6 | 81.1 / 157.0 | — |
| Whisper small | 101.4 / 273.1 | 223.7 / 746.4 | 310.2 / 907.2 | 200.4 / 420.9 | — |
| Whisper medium | 243.4 / 770.2 | 558.9 / 1463.3 | 818.7 / 1900.9 | 463.7 / 1104.4 | — |
| Whisper large-v3-turbo | 219.5 / 898.9 | 568.7 / 1769.0 | 986.7 / 1737.8 | 248.9 / 989.4 | — |

<details>
<summary>Did each engine transcribe the whole recording?</summary>

These are word error rates in percent for the same **short / long** requests. Each pair comes from just two recordings. The longer one joins clips from different speakers, which can expose dropped phrases at a split.

| Model | **v0.4.0** | transcribe.cpp v0.6.0 | whisper.cpp v1.9.6 | blood-stt v0.1.0 | whisper.blood v2 chunks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whisper base.en | 2.86 / 3.68 | 5.71 / 4.41 | 5.71 / 6.62 | 5.71 / 16.91 | 5.71 / 30.88 |
| Whisper small.en | 2.86 / 5.88 | 2.86 / 2.94 | 2.86 / 4.41 | 2.86 / 16.91 | 2.86 / 41.18 |
| TinyASR en-es-it-pt | 0.00 / 5.15 | — | — | 0.00 / 5.15 | — |
| TinyASR fr-de | 2.94 / 4.17 | — | — | 2.94 / 3.47 | — |
| TinyASR en-ru-uk | 0.00 / 3.68 | — | — | 0.00 / 5.15 | — |
| Parakeet v3 | 2.86 / 3.68 | 5.71 / 18.38 | — | 0.00 / 3.68 | — |
| Parakeet Ultra | 0.00 / 2.21 | 0.00 / 2.94 | — | 0.00 / 2.94 | — |
| Parakeet v2 | 0.00 / 2.94 | 0.00 / 2.21 | — | 2.86 / 2.94 | — |
| Cohere 2 Nano | 0.00 / 2.21 | 0.00 / 2.21 | — | 0.00 / 2.21 | — |
| Whisper base | 5.71 / 8.09 | 5.71 / 10.29 | 5.71 / 10.29 | 11.43 / 41.91 | — |
| Whisper small | 2.86 / 4.41 | 2.86 / 5.15 | 2.86 / 5.15 | 2.86 / 41.91 | — |
| Whisper medium | 2.86 / 2.21 | 2.86 / 4.41 | 2.86 / 4.41 | 2.86 / 13.97 | — |
| Whisper large-v3-turbo | 2.86 / 2.21 | 2.86 / 2.21 | 2.86 / 1.47 | 2.86 / 2.21 | — |

On the 136-word English file, Parakeet v3 made five errors. TinyASR en-es-it-pt made seven, tying blood-stt. On the French file the fr-de pack made six errors versus five for blood-stt.

</details>

### New process per file

v0.4.0 beat blood-stt on **all 20 medians** and 120 of 124 individual trials, including startup, model load and exit. We ran nine matched rounds on Parakeet and five on the other models. The TinyASR packs here are uncompressed.

| Model | **v0.4.0** | transcribe.cpp v0.6.0 | whisper.cpp v1.9.6 | blood-stt v0.1.0 |
| --- | ---: | ---: | ---: | ---: |
| Parakeet v3 | 143 / 300 | 219 / 580 | — | 171 / 350 |
| Parakeet Ultra | 139 / 295 | — | — | 175 / 348 |
| Parakeet v2 | 138 / 294 | — | — | 157 / 332 |
| TinyASR en-es-it-pt | 83 / 185 | — | — | 115 / 368 |
| TinyASR en-ru-uk | 100 / 201 | — | — | 146 / 290 |
| TinyASR fr-de | 115 / 217 | — | — | 143 / 317 |
| Whisper base | 104 / 164 | — | — | 163 / 247 |
| Whisper small | 173 / 340 | — | — | 293 / 512 |
| Whisper medium | 319 / 833 | — | — | 555 / 1205 |
| Whisper large-v3-turbo | 286 / 1019 | 716 / 1941 | 1365 / 2101 | 360 / 1169 |

<details>
<summary>Repeat under a different system load</summary>

We repeated the short and long dictation pairs, the five-file TinyASR comparison and the four- and eight-worker controls on the same Mac. The median one-minute system load average recorded at the end of each process or batch went from 10.1 to 3.8. This includes our own work. We kept both sets and used the first for the main file tables. All 1,025 recorded transcripts, including warm-ups, matched their counterparts.

Each fraction counts wins for v0.4.0 over blood-stt v0.1.0. Medians count model and duration pairs. Trials count individual matched requests or processes.

| Dictation | Medians | Trials | Repeat medians | Repeat trials |
| --- | ---: | ---: | ---: | ---: |
| After load | 26/26 | 154/154 | 26/26 | 154/154 |
| New process | 20/20 | 120/124 | 20/20 | 123/124 |
| TinyASR · 4 workers | 6/6 | 27/30 | 6/6 | 30/30 |
| TinyASR · 8 workers | 6/6 | 27/30 | 6/6 | 30/30 |

| TinyASR, five files (s) | v0.4.0 | blood-stt v0.1.0 | Repeat v0.4.0 | Repeat blood-stt v0.1.0 |
| --- | ---: | ---: | ---: | ---: |
| Usual pool | 5.640 | 10.329 | 4.054 | 7.262 |
| 4 workers | 7.390 | 13.584 | 7.212 | 13.494 |
| 8 workers | 5.300 | 8.917 | 4.550 | 7.326 |

</details>

## Live dictation

**Immediate release took 43.0 ms with transcribe.blood v0.4.0 and 102.8 ms with blood-stt v0.1.0.** We also measured the v0.4.0 `--parity` option as a control. When the recording already ended in silence, the default and blood-stt both took about 1 ms. The difference of 0.16 ms is below the interval between the player’s clock checks.

The [TinyASR live decoder](../../native/tiny/live.blood) processes only new audio for voice detection. It keeps completed sentences, decodes the open sentence about every 200 ms during speech and prepares the full text after 80 ms of quiet. A word can stay hidden until the next word or a 240 ms pause. The final reply uses the complete decode, including words withheld from previews. Models that predict sentence endings use the same encoder pass for that decision. With other packs, a pause of 320 ms after eight seconds of speech lets the decoder keep the earlier text and move on.

We replayed **12 French [FLEURS](https://huggingface.co/datasets/google/fleurs) clips** (132.66 s) at normal speed. Blood-stt’s README omits the clip IDs. We used the same recordings as the [original live test](readme-comparison-0.3.0.md#french-tinyasr-at-speaking-speed). Times are in **milliseconds**. Each cell is the median of three runs unless otherwise stated. Word columns give the median / mean delay from a word’s estimated end to its first appearance and to the point when every word through it stopped changing, ignoring case and punctuation. All 12 clips showed previews with each decoder. Parity had the shortest median time to a visible word. A few late words raised its mean, and it revised more text.

| TinyASR fr-de | First preview | Word visible | Word stable | Edits / 100 chars | Final wait | WER |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood v0.4.0** | 1,671 | 400 / 599 | 420 / 770 | 2.09 | 1.23 | 8.82% |
| v0.4.0 `--parity` | 1,640 | 260 / 958 | 341 / 1,535 | 35.08 | 82.85 | 9.36% |
| blood-stt v0.1.0 | 2,056 | 585 / 869 | 607 / 979 | 3.18 | 1.07 | 9.63% |

Word timing uses 343 of 346 words aligned across all three decoders and every repeat. The timing reference is TinyASR’s own word timestamps on the full audio. We used the 374-word FLEURS reference for WER. The median number of words first shown at release was 2 for fast mode, 29 for parity and 12 for blood-stt. The v0.4.0 default changed two of the 12 final transcripts compared with parity.

Each decoder repeated its own final transcripts across all three runs. We counted 33 word errors for the default, 35 for parity and 36 for blood-stt. Edits count the smallest number of character changes to turn the previous preview into a prefix of the new text, per 100 final characters. Appending text costs zero.

### Releasing the button during speech

The full clips include quiet tails. To test immediate release, we cut the first four clips at the last 20 ms frame within 35 dB of peak frame RMS. Each cell shows the median across the four per-clip medians, followed by their range. The second test adds 300 ms of silence before release.

| Release timing | At the last sound (ms) | After 300 ms (ms) |
| --- | ---: | ---: |
| **transcribe.blood v0.4.0** | 43.0 (0.5–58.0) | 1.0 (0.5–1.3) |
| v0.4.0 `--parity` | 105.6 (82.3–164.8) | 80.4 (76.1–152.7) |
| blood-stt v0.1.0 | 102.8 (1.6–147.5) | 1.2 (0.8–70.1) |

A release during a preview can wait for that pass to finish before the worker handles the tail.

<details>
<summary>Live timing and accuracy checks</summary>

We rotated the order of the three decoders. Each process loaded the model once, warmed up on a separate French recording, then received 20 ms packets. We matched blood-stt’s 1 ms clock checks in a local copy of the [replay driver](../tools/latency/replay/main.blood). The timers include scheduling delay relative to the end of the audio. From final submission to receipt, the median for fast mode was 0.20 ms. The CLI’s WAV replay sleeps to each deadline and can wake several milliseconds late.

The first three timing columns below are per-run median waits for full clips in ms. The last three report the slowest individual wait for each release condition across all runs.

| Engine | Run 1 | Run 2 | Run 3 | Max full clip | Max immediate | Max +300 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **v0.4.0** | 1.23 | 0.81 | 1.30 | 47.4 | 58.2 | 4.4 |
| v0.4.0 `--parity` | 84.05 | 82.85 | 79.58 | 267.1 | 169.7 | 155.9 |
| blood-stt v0.1.0 | 1.07 | 0.84 | 1.68 | 90.1 | 149.1 | 75.4 |

We also replayed 138 clips as fast as the live API would accept them, including the 12 above. The default changed 33 final transcripts. After ignoring case and punctuation, 20 still differed. English / French / Spanish WER was 7.36% / 8.22% / 4.32% with the default and 7.77% / 8.38% / 4.32% with parity (232 vs 239 errors in 3,423 reference words). Parity reproduced all 138 earlier transcripts. These files test the final answer independently of display timing.

</details>

<details>
<summary>Live dictation with the CPU pool set to four</summary>

We repeated all 180 timed releases with `BLOOD_THREADS=4`. This sets the same CPU pool target for both libraries. Each cell gives a median using the method above. Times are in ms. Each decoder kept its final text on all 60 paired requests.

| TinyASR fr-de | First preview | Word visible | Word stable | Edits / 100 chars | Full clip wait | Last sound wait |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| v0.4.0 | 1,681 | 400 | 420 | 2.09 | 1.47 | 53.5 |
| v0.4.0 `--parity` | 1,640 | 261 | 341 | 35.08 | 84.80 | 104.6 |
| blood-stt v0.1.0 | 2,055 | 576 | 606 | 3.18 | 1.25 | 77.6 |

</details>

<details>
<summary>All 900 timed releases, including the busy periods</summary>

Other work on the Mac overlapped parts of the first three sets. We repeated both pool settings later with the same binaries, recordings and order. The main live tables use the two later sets. Each set includes 180 timed releases. Rows marked “4” used the four-worker setting.

Each row combines 36 full clips, 12 immediate releases and 12 releases after 300 ms. The medians use the method above. The last two columns cover all 60 individual waits.

| Run | Decoder | Full (ms) | Immediate (ms) | +300 ms | Slowest (ms) | Over 100 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| First | v0.4.0 | 0.96 | 44.3 | 0.4 | 497.1 | 5/60 |
| First | v0.4.0 `--parity` | 79.05 | 166.8 | 90.7 | 1982.5 | 35/60 |
| First | blood-stt v0.1.0 | 1.00 | 92.2 | 1.0 | 1130.4 | 9/60 |
| First, 4 | v0.4.0 | 0.85 | 51.4 | 1.1 | 721.8 | 3/60 |
| First, 4 | v0.4.0 `--parity` | 116.56 | 151.3 | 84.5 | 1226.5 | 32/60 |
| First, 4 | blood-stt v0.1.0 | 1.04 | 82.3 | 1.2 | 696.2 | 9/60 |
| Repeat | v0.4.0 | 1.16 | 44.8 | 0.8 | 445.0 | 4/60 |
| Repeat | v0.4.0 `--parity` | 91.14 | 98.1 | 73.0 | 12564.4 | 27/60 |
| Repeat | blood-stt v0.1.0 | 1.24 | 79.0 | 21.8 | 416.8 | 13/60 |
| Later | v0.4.0 | 1.23 | 43.0 | 1.0 | 58.2 | 0/60 |
| Later | v0.4.0 `--parity` | 82.85 | 105.6 | 80.4 | 267.1 | 20/60 |
| Later | blood-stt v0.1.0 | 1.07 | 102.8 | 1.2 | 149.1 | 6/60 |
| Later, 4 | v0.4.0 | 1.47 | 53.5 | 0.8 | 64.0 | 0/60 |
| Later, 4 | v0.4.0 `--parity` | 84.80 | 104.6 | 68.7 | 269.2 | 21/60 |
| Later, 4 | blood-stt v0.1.0 | 1.25 | 77.6 | 1.0 | 151.9 | 4/60 |

In the two later sets, no default release took more than 100 ms. Blood-stt exceeded that threshold 10 times and parity 41 times, each out of 120. Both transcribe.blood modes kept their respective final text in all five sets. The slowest parity request in the earlier repeat took 12.56 seconds. It waited 2.68 seconds for a preview to finish, then spent 9.88 seconds decoding. The one-minute system load average reached 318 around that request. These figures describe one shared Mac under varying load. We cannot attribute an individual delay entirely to the decoder.

</details>

<details>
<summary>Can a quiet speaker disappear after a loud one?</summary>

We used 549 additional English, French and Spanish FLEURS recordings (13,840 words) to check for dropped speech. We also joined the same sentences twice, in groups of three, five or nine with 0–720 ms of added silence (27,680 words). The table shows WER and, in parentheses, how many times the word alignment dropped four or more consecutive words. These were development tests. Live requests ran without waiting for real time.

| TinyASR | 549 individual clips | 236 joined files |
| --- | ---: | ---: |
| Live at `d0e951c` | 7.59% (4) | 7.40% (6) |
| **v0.4.0 live** | 7.15% (1) | 7.24% (1) |
| Offline at `d0e951c` | 7.39% (2) | 7.85% (9) |
| **v0.4.0 offline** | 7.16% (1) | 7.51% (3) |
| blood-stt v0.1.0 offline | 7.20% (2) | 7.74% (3) |

On an earlier development build (`d0e951c`), live voice detection already adjusted for quiet speakers. Even so, the search sometimes chose an empty transcript. The [live decoder](../../native/tiny/recording.blood) now raises the level of a quiet passage uniformly, by at most 32×. If the search returns nothing for a span of at least a second after speech starts, it reads the same encoder output greedily. The [file decoder](../../native/tiny/offline.blood) searches farther for a pause and avoids amplifying room noise before the first word.

We also reduced 70 recordings to peaks of 64 and 256 on a 16-bit scale. On those 140 clips the two live changes reduced errors from 494 to 301 in 3,692 words (13.38% to 8.15%). Runs of at least four missing words fell from 10 to 0. All 90 live tests with silence, hum, impulses or noise stayed empty across the three packs.

</details>

## Startup and serving

Launching the CLI on the 11 s JFK recording took the following median times in ms. We started ten processes per engine for stock `base.en` and five for each other row. System caches may already be warm.

| Weights | **v0.4.0** | blood-stt v0.1.0 | whisper.blood v2 chunks or trim | whisper.blood v2 default |
| --- | ---: | ---: | ---: | ---: |
| base.en F16 | 98 | 162 | 140 | 140 |
| base.en ACFT | 97 | 163 | 120 | — |
| small.en F16 | 162 | 293 | 278 | 261 |
| small.en ACFT | 164 | 299 | 224 | — |

<details>
<summary>First launch from a new executable path</summary>

Each of 11 rounds per engine and checkpoint used a fresh copy of the executable at a unique path. We ran the same JFK command, rotating the engines. We made the copy before starting the timer. This includes the cost of opening a new executable. The OS can still cache weights, libraries and compiled shaders. Cells show median (minimum–maximum) in ms.

| Engine | New path, base.en (ms) | New path, small.en (ms) |
| --- | ---: | ---: |
| **transcribe.blood v0.4.0** | 149.3 (115–352) | 212.4 (176–218) |
| blood-stt v0.1.0 | 200.3 (166–388) | 333.6 (316–345) |
| whisper.blood v2 | 169.4 (155–345) | 304.9 (268–312) |
| whisper.blood v2 `--chunks` | 169.7 (130–183) | 301.1 (276–316) |
| transcribe.cpp v0.6.0 | 223.2 (194–815) | 351.9 (312–366) |
| whisper.cpp v1.9.6 greedy | 271.7 (256–884) | 468.0 (444–490) |

</details>

<details>
<summary>One loaded model serving repeated requests</summary>

A client sent one path at a time over pipes. Each wall time includes the WAV read, inference and reply. We used `Session.transcribe` for the v0.4.0 build. The first 40 requests supply the median and nearest-rank 95th percentile (p95). Each `base.en` run continued to 201 requests. The last-40 column covers requests 162–201. Footprint shows the first and last samples, in MiB. A distinct text count of one means every request to that worker returned the same text.

| Weights | Engine | Median / p95 (ms) | Last 40 (ms) | Footprint (MiB) | Distinct texts |
| --- | --- | ---: | ---: | ---: | ---: |
| base.en | **transcribe.blood v0.4.0** | 33.6 / 35.0 | 33.6 | 147 / 153 | 1 |
| base.en | transcribe.cpp v0.6.0 | 71.6 / 74.3 | 71.7 | 168 / 183 | 1 |
| base.en | whisper.cpp v1.9.6 greedy | 71.2 / 72.5 | 70.8 | 370 / 369 | 1 |
| base.en | blood-stt v0.1.0 | 52.8 / 56.5 | 56.0 | 304 / 306 | 1 |
| base.en | whisper.blood v2 `--chunks` | 56.0 / 57.1 | 55.6 | 419 / 419 | 1 |
| base.en ACFT | **transcribe.blood v0.4.0** | 33.5 / 34.7 | 33.6 | 147 / 147 | 1 |
| base.en ACFT | transcribe.cpp v0.6.0 | 71.5 / 74.0 | 71.5 | 167 / 183 | 1 |
| base.en ACFT | whisper.cpp v1.9.6 greedy | 70.7 / 72.6 | 71.0 | 370 / 369 | 1 |
| base.en ACFT | blood-stt v0.1.0 | 56.3 / 57.8 | 56.1 | 305 / 306 | 1 |
| base.en ACFT | whisper.blood v2 `--trim` | 38.6 / 39.7 | 38.8 | 419 / 419 | 1 |
| small.en | **transcribe.blood v0.4.0** | 86.3 / 88.3 | — | 172 / 173 | 1 |
| small.en | transcribe.cpp v0.6.0 | 180.1 / 182.5 | — | 215 / 229 | 1 |
| small.en | whisper.cpp v1.9.6 greedy | 183.2 / 185.9 | — | 772 / 772 | 1 |
| small.en | blood-stt v0.1.0 | 135.8 / 140.2 | — | 670 / 671 | 1 |
| small.en | whisper.blood v2 `--chunks` | 157.9 / 160.2 | — | 1007 / 1007 | 1 |
| small.en ACFT | **transcribe.blood v0.4.0** | 86.3 / 87.7 | — | 172 / 173 | 1 |
| small.en ACFT | transcribe.cpp v0.6.0 | 178.7 / 181.3 | — | 216 / 231 | 1 |
| small.en ACFT | whisper.cpp v1.9.6 greedy | 182.2 / 185.8 | — | 772 / 772 | 1 |
| small.en ACFT | blood-stt v0.1.0 | 137.1 / 140.7 | — | 670 / 670 | 1 |
| small.en ACFT | whisper.blood v2 `--trim` | 102.9 / 104.6 | — | 1007 / 1007 | 1 |

</details>

## Accuracy

**Accuracy depends on the recording.** On the whispered sentences, Whisper `small.en` had 5.71% word error vs 5.14% with whisper.blood `--chunks` and 10.55% with blood-stt. The [audio preparation](../../src/pcm.blood) in v0.4.0 raises quiet voices and skips stationary noise. It can still miss speech.

### English speech and whispers

WER on 100 [FLEURS](https://huggingface.co/datasets/google/fleurs) clips (2,144 reference words) and the same 164 [whisperedAudio](https://huggingface.co/datasets/Malfaro43/whisperedAudio-benchmark) sentences read aloud and whispered (1,944 words per condition). The last column counts silent responses on the whispered recordings.

| Model | Engine | FLEURS 100 | Read | Whispered | Empty whispers |
| --- | --- | ---: | ---: | ---: | ---: |
| Whisper base.en | **transcribe.blood v0.4.0** | 7.18% | 4.99% | 8.28% | 0 |
| Whisper base.en | transcribe.cpp v0.6.0 | 7.51% | 4.48% | 7.46% | 0 |
| Whisper base.en | whisper.cpp v1.9.6 greedy | 7.60% | 4.32% | 7.51% | 0 |
| Whisper base.en | blood-stt v0.1.0 | 7.74% | 12.40% | 16.62% | 8 |
| Whisper base.en | whisper.blood v2 | 8.30% | 4.48% | 8.64% | 0 |
| Whisper base.en | whisper.blood v2 `--chunks` | 8.02% | 4.22% | 8.28% | 0 |
| Whisper small.en | **transcribe.blood v0.4.0** | 5.46% | 3.29% | 5.71% | 0 |
| Whisper small.en | transcribe.cpp v0.6.0 | 5.60% | 3.24% | 4.99% | 0 |
| Whisper small.en | whisper.cpp v1.9.6 greedy | 5.78% | 3.40% | 4.58% | 0 |
| Whisper small.en | blood-stt v0.1.0 | 5.50% | 3.55% | 10.55% | 8 |
| Whisper small.en | whisper.blood v2 | 5.60% | 3.14% | 5.56% | 0 |
| Whisper small.en | whisper.blood v2 `--chunks` | 5.69% | 3.40% | 5.14% | 0 |
| TinyASR en-es-it-pt | **transcribe.blood v0.4.0** | 7.70% | 5.76% | 7.77% | 5 |
| TinyASR en-es-it-pt | blood-stt v0.1.0 | 7.98% | 5.76% | 8.18% | 6 |
| TinyASR en-ru-uk | **transcribe.blood v0.4.0** | 6.44% | 4.78% | 6.58% | 5 |
| TinyASR en-ru-uk | blood-stt v0.1.0 | 6.76% | 4.99% | 6.58% | 5 |

### Speed on whisperedAudio

We timed [164 pairs](https://huggingface.co/datasets/Malfaro43/whisperedAudio-benchmark/tree/f39f747149951c55d401c25b1a68819f93295912) in a separate run. Each cell shows **speed relative to real time · word error rate**. The read recordings total 12 min 25 s and the whispered ones 13 min 03 s. Both contain 1,944 reference words.

| Model | Engine | Read aloud | Whispered |
| --- | --- | ---: | ---: |
| Whisper base.en | transcribe.blood v0.4.0 | 182.7× · 4.99% | 185.9× · 8.28% |
| Whisper base.en | blood-stt v0.1.0 | 93.4× · 12.40% | 104.9× · 16.62% |
| Whisper base.en | whisper.blood v2 serve | 95.5× · 4.22% | 101.2× · 8.28% |
| Whisper base.en | whisper.cpp v1.9.6 greedy | 75.8× · 4.32% | 79.9× · 7.51% |
| Whisper base.en | transcribe.cpp v0.6.0 | 70.4× · 4.48% | 74.8× · 7.46% |
| Whisper small.en | transcribe.blood v0.4.0 | 72.0× · 3.29% | 74.9× · 5.71% |
| Whisper small.en | blood-stt v0.1.0 | 41.2× · 3.55% | 42.1× · 10.55% |
| Whisper small.en | whisper.blood v2 serve | 33.2× · 3.40% | 35.1× · 5.14% |
| Whisper small.en | whisper.cpp v1.9.6 greedy | 29.9× · 3.40% | 31.5× · 4.58% |
| Whisper small.en | transcribe.cpp v0.6.0 | 29.2× · 3.24% | 30.8× · 4.99% |
| TinyASR en-es-it-pt | transcribe.blood v0.4.0 | 225.3× · 5.76% | 225.0× · 7.77% |
| TinyASR en-es-it-pt | blood-stt v0.1.0 | 121.5× · 5.76% | 120.7× · 8.18% |
| TinyASR en-ru-uk | transcribe.blood v0.4.0 | 167.5× · 4.78% | 165.8× · 6.58% |
| TinyASR en-ru-uk | blood-stt v0.1.0 | 101.2× · 4.99% | 101.5× · 6.58% |

Each engine loaded the model once and processed two untimed warm-ups. We alternated the speaking style that came first and rotated engine order for each recording. We timed one WAV path at a time from submission to receipt of the transcript, including file reading. The whisper.blood server uses its chunked decoder. We divided the total audio duration by the sum of the request times, keeping empty transcripts in the scores.

This is one pass per model and engine. The error rates and empty whisper counts matched the earlier accuracy run. One transcribe.cpp transcript changed on a spoken `base.en` clip, with five errors both times. [Download the 4,592 requests](whisperedAudio-0.4.0.tsv) or run `python3 -B bench/results/medians.py --whispers` for the total time, median request duration and nearest-rank p95.

### Three languages

Each cell gives **English / French / Spanish WER in percent** on the first 55 US English, 43 French and 40 Latin American Spanish FLEURS test clips. This matches blood-stt’s sample counts. Its exact subset is unknown. The [release comparison](0.4.0.md#accuracy) covers changes across all three languages.

| Model | **v0.4.0** | transcribe.cpp v0.6.0 | whisper.cpp v1.9.6 | blood-stt v0.1.0 |
| --- | ---: | ---: | ---: | ---: |
| TinyASR en-es-it-pt | 7.27 / — / 3.92 | — | — | 7.85 / — / 4.32 |
| TinyASR fr-de | — / 8.13 / — | — | — | — / 8.30 / — |
| TinyASR en-ru-uk | 5.87 / — / — | — | — | 5.95 / — / — |
| Parakeet v3 | 4.55 / 4.85 / 2.91 | 4.55 / 4.68 / 3.01 | — | 4.13 / 5.42 / 3.11 |
| Parakeet Ultra | 4.05 / 4.93 / 2.31 | 3.97 / 5.09 / 2.41 | — | 3.88 / 5.75 / 2.51 |
| Parakeet v2 | 3.39 / — / — | 3.72 / — / — | — | 4.38 / — / — |
| Cohere 2 Nano | 3.80 / 4.85 / 2.81 | 3.80 / 4.85 / 2.81 | — | 3.64 / 4.68 / 2.81 |
| Whisper base | 8.60 / 27.69 / 10.54 | 9.17 / 28.92 / 11.35 | 9.17 / 28.02 / 11.24 | 8.84 / 27.03 / 11.24 |
| Whisper small | 5.37 / 14.87 / 5.72 | 5.70 / 14.30 / 5.32 | 5.79 / 14.30 / 5.32 | 5.95 / 15.04 / 5.22 |
| Whisper medium | 3.55 / 9.12 / 3.41 | 3.64 / 9.12 / 3.61 | 3.64 / 9.29 / 4.72 | 3.72 / 8.87 / 3.82 |
| Whisper large-v3-turbo | 4.55 / 7.31 / 3.31 | 4.21 / 6.33 / 2.51 | 4.21 / 6.16 / 2.51 | 4.55 / 6.74 / 4.12 |

**Controls.** v0.4.0 produced empty output on all 75 silence, steady hum and noise trials across 15 model configurations. All 28 normal and very quiet JFK trials returned text. We used the [release noise recipe](readme-comparison-0.3.0.md#5-method-and-sources). A nonempty response only verifies that speech survived the input filter.

### FLEURS timing

The [single-pass speed table](https://transcribe-blood.chocology.dev/benchmarks/compare/?metric=speed&dataset=FLEURS) includes 28 model and sample combinations. Each engine processed the same recordings with its model loaded. We recovered these times from separate accuracy runs. They include the first request and do not measure run-to-run variation.

We divided total audio duration by total recognition time, excluding WAV reads. The [transcribe.blood replay client](../tools/latency/replay/main.blood) timed the session from the start of a request through the last 20 ms frame and final response. Blood-stt timed its recognition call and reported milliseconds to one decimal place. Both C++ clients timed the recognition call before reading the text back. Blood-stt used CPU for Cohere 2 Nano. The other two engines ran it on Metal.

The 100-clip English test includes four Whisper comparisons where whisper.blood timed a WAV path through text delivery. We kept the raw times and show only word errors for those four comparisons. For the two English TinyASR packs, the 55-clip sample uses the first 55 requests from transcribe.blood’s 100-clip run. Blood-stt ran the subset separately.

Run `python3 -B bench/results/medians.py --fleurs` to recompute the 90 displayed speeds from [6,291 FLEURS timings](fleurs-0.4.0.tsv). The download includes the four mixed-timer comparisons and records each timed request once.

## Method

We ran on a 14-core Apple M4 Pro with 48 GB of unified memory. The paired whisperedAudio trials ran on macOS 27.4. The other tests in this report ran on macOS 27.3. We built transcribe.blood v0.4.0 on 1 January 2027 (Hong Kong time) with Blood 0.0.28. All compared times are local. We reran the English file tables against the same executables. The C++ dictation and corpus scores come from the [original runs](readme-comparison-0.3.0.md#5-method-and-sources).

| Engine | Exact code | Build and modes |
| --- | --- | --- |
| transcribe.blood v0.4.0 | [`fe13e85`](https://github.com/chocochu/transcribe.blood/tree/fe13e85f10c85d63fd940b57ce1c0414ab4c0e21) | Release build, default unless marked `--parity` |
| blood-stt v0.1.0 | [`932a5d5`](https://github.com/forktheseguys/blood-stt/tree/932a5d53b619edc09993bd147e1174ee33981d34) | Blood 0.0.23, `bench.mac` on Metal, CPU for TinyASR and Cohere |
| whisper.blood v2 | [`9d2bb14`](https://github.com/Heman10x-NGU/whisper.blood/tree/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3) | Blood 0.0.22, default, `--chunks` on stock, `--trim` on ACFT, native `serve` |
| whisper.cpp v1.9.6 | [`96ec4d9`](https://github.com/ggml-org/whisper.cpp/tree/96ec4d9823e9d0211944172da35f9f29134af990) | Release build, greedy, default or four processors (`-p 4`) |
| transcribe.cpp v0.6.0 | [`fcdf11c`](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) | Release CLI and C API |

blood-stt’s [package](https://github.com/forktheseguys/blood-stt/blob/932a5d53b619edc09993bd147e1174ee33981d34/package.blood#L3) says v0.1.0. Only README text and artwork changed between the tag and the tested commit. whisper.blood uses [v2 in its README](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/README.md#L78-L94) and has no matching release tag. The version labels apply to these exact revisions.

On Apple Silicon we enabled SDOT for blood-stt as in its [build script](https://github.com/forktheseguys/blood-stt/blob/932a5d53b619edc09993bd147e1174ee33981d34/build.sh#L16-L18) and linked Metal and Foundation for `bench.mac`. Local clients recorded preview times and served repeated requests against a loaded model. The file tables use the upstream benchmark entry points.

### Trial data

The [website table](benchmarks.tsv) includes the selected modes, [ACFT file trials](files-acft-0.4.0.tsv) and [paired speech results](#speed-on-whisperedaudio). The raw [paired requests](whisperedAudio-0.4.0.tsv) include empty responses.

Run `python3 -B bench/results/medians.py` from the repository root to [recompute the tables](medians.py) for full files and live releases. It reads the two TSVs with the Python standard library. No model weights, audio or GPU are needed.

- [318 full-file trials](files-0.4.0.tsv). Group by model, engine and round. Sum wall times for readers 1284, 1995 and 260, then take the median of those totals. For five files use the first three rounds and include 1320 and 2094. Divide total audio samples by 16,000 to get seconds. Sum errors and reference words per round before calculating WER. Footprint is in bytes.
- [900 real-time releases](live-0.4.0.tsv). The main table uses `later` and the four-worker control uses `later-4`. Each includes the default, the v0.4.0 `--parity` control and blood-stt. `fr_row` identifies the zero-based FLEURS French test row. For full clips take the median of the three round medians. Divide the total edits or errors in each round by its total final characters or reference words, then take the median rate. For each cut use the median of three repeats per clip, then the median over four clips. Cuts omit reference scores.

### Reproducing a run

```sh
blood --frozen build asr.main --release -o ./transcribe
./transcribe -m "$gguf" -l en "$wav"
./transcribe -m "$gguf" -l en --parity "$wav"
./transcribe -m "$french_pack" -l fr --live "$french_wav"
./transcribe -m "$french_pack" -l fr --live --parity "$french_wav"
```

The v0.4.0 CLI was 2,329,603 bytes excluding model files. It links only system libraries on this Mac. The model and language flags above assume local weights and a 16 kHz mono WAV. TinyASR also needs `silero-vad.gguf` beside the pack.

<details>
<summary>Checks on the new defaults and parity mode</summary>

- `--parity` reproduced the earlier text on 41 file cases. The old TinyASR live decoder matched 138 of 138 earlier final transcripts. Timing determines which previews the client can observe.
- We compared 200 packet and session variations against 34 single-delivery reference cases. All finals matched. The variations covered short packets, packets longer than 30 s, a partial last frame, cancellation and session reuse.
- The Parakeet Unified and Qwen replay suites verified 771 cases, including five smoke cases. The C API matched all 27 Whisper references and all 25 Parakeet TDT cases, including 488 timed tokens.
- Release and debug each passed 199 tests. The debug result included 23 cached passes. A Linux CUDA test was skipped on macOS. AddressSanitizer passed 47 selected tests and UndefinedBehaviorSanitizer passed 74. Lint and packaging checks passed. We did not measure CUDA, Windows or other Apple chips.

</details>

<details>
<summary>Repeat check on the final code</summary>

We repeated the stock and ACFT tests in three more rounds with two seconds of rest between processes. We rotated the v0.4.0 build, blood-stt and whisper.blood (`--chunks` for stock, `--trim` for ACFT). The v0.4.0 output matched the original runs on all 96 processes. The build won 12 of 12 medians and 36 of 36 round totals. These overlapping groups are a cross-check. We kept the original rounds separate. Times are in seconds.

| Weights | Files | **v0.4.0** | blood-stt v0.1.0 | whisper.blood v2 |
| --- | --- | ---: | ---: | ---: |
| base.en F16 | 3 × 30 s | 0.437 | 0.913 | 0.606 |
| base.en F16 | 3 × 240 s | 1.034 | 1.354 | 1.464 |
| base.en F16 | 3 full | 1.608 | 2.004 | 2.346 |
| base.en F16 | 5 full | 2.713 | 3.396 | 3.921 |
| small.en F16 | 3 × 30 s | 0.850 | 1.929 | 1.479 |
| small.en F16 | 3 × 240 s | 2.871 | 3.534 | 4.257 |
| small.en F16 | 3 full | 4.894 | 5.688 | 7.923 |
| small.en F16 | 5 full | 8.164 | 9.638 | 13.208 |
| base.en ACFT | 3 full | 1.608 | 2.007 | 1.904 |
| base.en ACFT | 5 full | 2.710 | 3.386 | 3.181 |
| small.en ACFT | 3 full | 4.822 | 5.723 | 6.642 |
| small.en ACFT | 5 full | 8.112 | 9.642 | 11.141 |

</details>

We checked the start and end times of 2,868 benchmark processes and batches, including the repeats. None overlapped. Other work on the Mac could still affect timings.

The stock English file results use five rounds for the three `base.en` files and their cuts, three for `small.en` and three for both five-file totals. Each stock run had five seconds of rest. The ACFT runs had four seconds of rest, the TinyASR files three. We rotated execution order and kept all completed rounds. Wall time includes `/usr/bin/time -l`, file I/O, computation and exit. We scored the captured text against the same normalized references and checked edit distances independently.

Use the [release commands, weight revisions and scoring details](readme-comparison-0.3.0.md#5-method-and-sources) with a release build of `asr.main` at the commit above. Stock GGML and GGUF files were checked tensor by tensor. The [published timings](readme-comparison-0.3.0.md#published-results-and-local-reruns) came from other machines. We compare only local runs above.
