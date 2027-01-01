# transcribe.blood 0.3.0 compared with four speech engines

**Archived results.** These runs used transcribe.blood 0.3.0, blood-stt v0.1.0 (`932a5d5`) and whisper.blood v2 (`9d2bb14`). For the latest measurements see the [0.4.0 comparison](offline-sprint.md) or [what changed between versions](0.4.0.md).

**On 23.9 minutes of English audio, transcribe.blood finished in 6.97 s (205× real time).** That took 28% less time than transcribe.cpp and 37% less time than whisper.cpp greedy. On the same stock `base.en` weights, blood-stt took 2.02 s and whisper.blood took 3.20 s in its default mode.

**Our engine and transcribe.cpp returned identical text** on all 84 paired LibriSpeech runs with stock `base.en` and `small.en`. On the five-file test with `base.en`, both scored 3.43% word error rate (234 errors in 6,825 words). On those files, blood-stt scored 3.14%. On the 100 short English FLEURS clips, ours scored 7.51% and blood-stt scored 7.74%.

**Our TinyASR struggled with whispered speech.** With the same TinyASR en-es-it-pt pack, our word error rate was 36.01% versus 8.18% for blood-stt. Our Whisper `small.en` scored 4.99% on those recordings.

Measured locally on one 48 GB Apple M4 Pro. [whisper.blood](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/README.md) publishes the English clips and commands. [blood-stt](https://github.com/forktheseguys/blood-stt/blob/932a5d53b619edc09993bd147e1174ee33981d34/README.md) publishes durations and language counts, with some clip IDs missing. Sections 3 and 4 identify the substitutes. The tables separate local measurements from published figures.

[English files](#1-english-files) · [Startup and serving](#2-startup-and-serving) · [Short and long dictation](#3-short-and-long-dictation) · [Accuracy and live speech](#4-accuracy-and-live-speech) · [Method](#5-method-and-sources)

## 1. English files

For each duration, we transcribed each of three readers in a separate process, then added the three times. The tables show the median total across rounds. The three full recordings total 1,431.56 s. We ran five rounds for `base.en` and three for `small.en`. Each process loads its own model. Lower times and lower word error rates (WER) are better.

### Stock `base.en`

| Engine | 3 × 30 s | 3 × 240 s | 3 full | Speed | 3-file WER | 5-file WER | FLEURS WER |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood** | 0.83 | 3.69 | 6.97 | 205× | 3.19% | 3.43% | 7.51% |
| transcribe.cpp | 1.09 | 5.13 | 9.74 | 147× | 3.19% | 3.43% | 7.51% |
| whisper.cpp greedy | 1.19 | 5.89 | 11.09 | 129× | 3.07% | 3.37% | 7.60% |
| blood-stt | 0.95 | 1.34 | 2.02 | 708× | 2.72% | 3.14% | 7.74% |
| whisper.blood | 0.88 | 2.02 | 3.20 | 447× | 3.12% | 3.41% | 8.30% |
| whisper.cpp default | 1.47 | 8.45 | 16.37 | 87× | 2.79% | 3.12% | 7.23% |
| whisper.cpp `-p 4` | 1.17 | 3.65 | 6.17 | 232× | 4.19% | 4.18% | 23.51% |
| whisper.blood `--chunks` | 0.62 | 1.49 | 2.40 | 596× | 2.72% | 3.08% | 8.02% |

### Stock `small.en`

| Engine | 3 × 30 s | 3 × 240 s | 3 full | Speed | 3-file WER | 5-file WER | FLEURS WER |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood** | 2.51 | 9.73 | 18.51 | 77× | 1.90% | 2.45% | 5.60% |
| transcribe.cpp | 2.27 | 11.24 | 21.29 | 67× | 1.90% | 2.45% | 5.60% |
| whisper.cpp greedy | 2.61 | 12.67 | 26.73 | 54× | 1.87% | 2.43% | 5.78% |
| blood-stt | 1.95 | 3.56 | 5.79 | 247× | 2.00% | 2.49% | 5.50% |
| whisper.blood | 1.85 | 5.98 | 10.05 | 142× | 2.09% | 2.52% | 5.60% |
| whisper.cpp default | 2.91 | 16.69 | 32.32 | 44× | 2.09% | 2.51% | 5.22% |
| whisper.cpp `-p 4` | 3.24 | 9.50 | 16.99 | 84× | 2.59% | 3.06% | 19.31% |
| whisper.blood `--chunks` | 1.50 | 4.37 | 8.36 | 171× | 1.80% | 2.30% | 5.69% |

Times are in seconds. All rows use identical samples and the same F16 learned weights for their model size. Decoding and segmentation vary by engine. Three-file WER covers the same 4,010 words as the full timing run. Five-file WER adds two readers for 6,825 words, as in both READMEs. FLEURS WER covers the first 100 English test clips with 2,144 words. The extra whisper.cpp rows use default beam search or four greedy processors. `--chunks` uses a separate, timestamp-free decoder path.

**Short-clip caveat.** On the first 30 s of reader 260, `base.en --chunks` returned 3 words in each of 5 trials, versus 70 each time in default mode. The audio includes four complete utterances by 27.47 s. A quick exit can hide missing text. WER uses only the full recordings and the separate FLEURS set.

### Five-file test from blood-stt

We used the five readers from whisper.blood. They match the 6,825-word total and both published base.en error rates in blood-stt, which omits the reader IDs. The five files total 39 min 42 s. Each range spans the five per-file medians. Error counts cover all 6,825 reference words. Peak resident set size (RSS) and peak physical footprint are separate macOS counters, both in MiB. Metal allocations can make RSS alone misleading.

| Model | Engine | 5 files (s) | 1 file (s) | Errors | Peak RSS | Footprint |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `base.en` | **transcribe.blood** | 11.73 | 2.24–2.44 | 234 | 148 | 282 |
| `base.en` | transcribe.cpp | 16.41 | 3.12–3.48 | 234 | 221 | 259 |
| `base.en` | whisper.cpp greedy | 21.86 | 3.75–5.40 | 230 | 376 | 415 |
| `base.en` | blood-stt | 3.43 | 0.66–0.71 | 214 | 329 | 587 |
| `base.en` | whisper.blood | 5.69 | 1.03–1.36 | 233 | 305 | 507 |
| `base.en` | whisper.cpp default | 41.47 | 5.98–11.76 | 213 | 478 | 516 |
| `base.en` | whisper.cpp `-p 4` | 10.40 | 2.01–2.15 | 285 | 504 | 544 |
| `base.en` | whisper.blood `--chunks` | 4.43 | 0.76–1.03 | 210 | 313 | 770 |
| `small.en` | **transcribe.blood** | 31.02 | 6.06–6.38 | 167 | 148 | 349 |
| `small.en` | transcribe.cpp | 36.48 | 6.97–8.09 | 167 | 267 | 306 |
| `small.en` | whisper.cpp greedy | 43.27 | 8.07–9.31 | 166 | 807 | 845 |
| `small.en` | blood-stt | 9.80 | 1.86–2.01 | 170 | 985 | 1,294 |
| `small.en` | whisper.blood | 16.83 | 3.22–3.42 | 172 | 953 | 1,256 |
| `small.en` | whisper.cpp default | 53.99 | 10.36–11.25 | 171 | 978 | 1,016 |
| `small.en` | whisper.cpp `-p 4` | 29.48 | 5.53–6.56 | 209 | 1,089 | 1,129 |
| `small.en` | whisper.blood `--chunks` | 13.86 | 2.57–2.79 | 157 | 960 | 1,517 |

<details>
<summary>Round variation and the upstream timing filter</summary>

The main tables keep all clean rounds. The last four columns below apply the filter in [run_bench.py](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/bench/run_bench.py). It retains rounds whose 240 s whisper.cpp greedy control took at most 105% of the fastest control for that model. With one retained round, the filtered value is a single observation.

**base.en** kept 5 of 5 rounds. Control times were 2.20, 2.15, 2.24, 2.13, 2.16 s. The five-file columns use the three complete rounds.

| Engine | 3 full range (s) | 5 full range (s) | Error range | 30 s cuts | 240 s cuts | 3 full (s) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood** | 6.96–6.99 | 11.69–12.28 | 234 | 0.83 | 3.69 | 6.97 | 148 |
| transcribe.cpp | 9.70–9.79 | 16.37–20.46 | 234 | 1.09 | 5.13 | 9.74 | 221 |
| whisper.cpp greedy | 11.04–14.91 | 18.59–22.64 | 230 | 1.19 | 5.89 | 11.09 | 376 |
| blood-stt | 1.96–2.61 | 3.37–4.26 | 214 | 0.95 | 1.34 | 2.02 | 329 |
| whisper.blood | 3.19–4.29 | 5.46–7.04 | 233 | 0.88 | 2.02 | 3.20 | 305 |
| whisper.cpp default | 16.20–24.20 | 27.42–54.86 | 213 | 1.47 | 8.45 | 16.37 | 475 |
| whisper.cpp `-p 4` | 6.13–6.20 | 10.36–10.45 | 285 | 1.17 | 3.65 | 6.17 | 503 |
| whisper.blood `--chunks` | 2.33–3.20 | 3.94–5.09 | 210 | 0.62 | 1.49 | 2.40 | 312 |
| whisper.blood `--trim` | 1.90–2.14 | 3.18–3.33 | 221 | 0.67 | 1.23 | 1.95 | 317 |

**small.en** kept 2 of 3 rounds. Control times were 4.63, 4.64, 5.50 s. The five-file columns use the three complete rounds.

| Engine | 3 full range (s) | 5 full range (s) | Error range | 30 s cuts | 240 s cuts | 3 full (s) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood** | 18.45–21.81 | 30.93–36.36 | 167 | 2.16 | 10.65 | 20.13 | 148 |
| transcribe.cpp | 21.28–24.79 | 35.66–40.88 | 167 | 2.53 | 12.61 | 23.04 | 267 |
| whisper.cpp greedy | 24.35–28.24 | 42.28–47.29 | 166 | 3.22 | 14.15 | 27.48 | 807 |
| blood-stt | 5.74–5.87 | 9.75–9.92 | 170 | 1.98 | 3.57 | 5.81 | 985 |
| whisper.blood | 10.05–10.17 | 16.80–17.02 | 172 | 2.02 | 6.01 | 10.11 | 952 |
| whisper.cpp default | 32.27–32.43 | 53.96–54.17 | 171 | 3.05 | 17.53 | 32.35 | 978 |
| whisper.cpp `-p 4` | 16.89–19.16 | 28.41–34.01 | 209 | 2.93 | 9.46 | 18.07 | 1,088 |
| whisper.blood `--chunks` | 7.99–9.76 | 13.31–16.65 | 157 | 1.69 | 4.40 | 9.06 | 960 |
| whisper.blood `--trim` | 6.64–7.45 | 11.14–11.96 | 152 | 1.41 | 4.12 | 7.08 | 961 |

</details>

<details>
<summary>Short-context weights, TinyASR and the three-round speed test</summary>

The v2 protocol uses three full-file rounds and five JFK launches. FUTO ACFT is a fine-tune. Only whisper.blood uses its shortened-context `--trim` algorithm. The other engines decode the same fine-tuned tensors with their own policies. FUTO used English FLEURS in training, so the ACFT English scores are not independent test results.

| Weights | Engine | 3 full (s) | Speed | JFK (ms) | LibriSpeech | FLEURS |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `base.en` ACFT | **transcribe.blood** | 6.90 | 207× | 169 | 4.13% | 8.07% |
| `base.en` ACFT | transcribe.cpp | 9.69 | 148× | 199 | 4.13% | 8.07% |
| `base.en` ACFT | whisper.cpp greedy | 11.08 | 129× | 242 | 3.34% | 8.12% |
| `base.en` ACFT | blood-stt | 2.01 | 711× | 162 | 3.24% | 7.23% |
| `base.en` ACFT | whisper.blood `--trim` | 1.90 | 752× | 124 | 3.24% | 7.56% |
| `small.en` ACFT | **transcribe.blood** | 18.34 | 78× | 313 | 2.48% | 5.78% |
| `small.en` ACFT | transcribe.cpp | 21.18 | 68× | 332 | 2.48% | 5.78% |
| `small.en` ACFT | whisper.cpp greedy | 24.66 | 58× | 447 | 2.39% | 5.78% |
| `small.en` ACFT | blood-stt | 5.81 | 246× | 292 | 2.39% | 5.50% |
| `small.en` ACFT | whisper.blood `--trim` | 6.71 | 213× | 232 | 2.23% | 5.74% |
| TinyASR | **transcribe.blood** | 11.77 | 122× | 257 | 4.13% | 8.02% |
| TinyASR | blood-stt | 4.35 | 329× | 191 | 4.23% | 7.98% |

**Stock Whisper under the same three-round and five-launch rule**

| Weights | Engine | 3 full (s) | Speed | JFK (ms) |
| --- | --- | ---: | ---: | ---: |
| `base.en` | **transcribe.blood** | 6.99 | 205× | 145 |
| `base.en` | transcribe.cpp | 9.71 | 147× | 195 |
| `base.en` | whisper.cpp greedy | 13.95 | 103× | 227 |
| `base.en` | blood-stt | 2.02 | 708× | 162 |
| `base.en` | whisper.blood | 3.20 | 447× | 142 |
| `base.en` | whisper.cpp default | 20.55 | 70× | 243 |
| `base.en` | whisper.cpp `-p 4` | 6.17 | 232× | 300 |
| `base.en` | whisper.blood `--chunks` | 2.74 | 522× | 133 |
| `small.en` | **transcribe.blood** | 18.51 | 77× | 323 |
| `small.en` | transcribe.cpp | 21.29 | 67× | 327 |
| `small.en` | whisper.cpp greedy | 26.73 | 54× | 443 |
| `small.en` | blood-stt | 5.79 | 247× | 298 |
| `small.en` | whisper.blood | 10.05 | 142× | 279 |
| `small.en` | whisper.cpp default | 32.32 | 44× | 486 |
| `small.en` | whisper.cpp `-p 4` | 16.99 | 84× | 690 |
| `small.en` | whisper.blood `--chunks` | 8.36 | 171× | 284 |

</details>

## 2. Startup and serving

Timing the 11 s JFK recording includes process creation, model loading, transcription and exit. A fresh copy has a new executable path. File caches and system shader caches may already be warm. Warm launches use ten new processes for `base.en` and five for `small.en`.

| Engine | Fresh base (ms) | Warm base (ms) | Warm small (ms) | Runtime bytes |
| --- | ---: | ---: | ---: | ---: |
| **transcribe.blood** | 176 | 146 | 323 | 2,331,447 |
| transcribe.cpp | 211 | 200 | 327 | 10,674,104 |
| whisper.cpp greedy | 247 | 229 | 443 | 8,765,552 |
| blood-stt | 181 | 161 | 298 | 1,196,608 |
| whisper.blood | 404 | 142 | 279 | 418,895 |
| whisper.cpp default | 316 | 256 | 486 | 8,765,552 |
| whisper.cpp `-p 4` | 333 | 297 | 690 | 8,765,552 |
| whisper.blood `--chunks` | 147 | 139 | 284 | 418,895 |
| whisper.blood `--trim` | 143 | 123 | 232 | 418,895 |

<details>
<summary>Initial 30-second smoke test</summary>

All five programs returned text and exited successfully on the first 30 s of speaker 1284 with stock base.en. We excluded these single launches from the timing summaries. Output word counts use whitespace and do not measure accuracy.

| Engine | Elapsed (ms) | Output words | Exit code |
| --- | ---: | ---: | ---: |
| **transcribe.blood** | 311 | 95 | 0 |
| transcribe.cpp | 345 | 95 | 0 |
| whisper.cpp greedy | 456 | 94 | 0 |
| blood-stt | 320 | 93 | 0 |
| whisper.blood | 266 | 95 | 0 |

</details>

Runtime bytes include the executable and its unique non-system libraries, excluding weights. For blood-stt the timed Metal entry point is `bench.mac`. Its CPU command is 1,546,054 bytes. The `--trim` row always uses ACFT.

### One model load, repeated requests

Each worker accepts one path at a time. The first 40 requests include file read, decode and response. Times use a median and nearest-rank p95, and RSS is sampled after requests 1 and 40. The footprint range covers all 201 requests where measured. Memory is in MiB.

| Model | Engine | Median (ms) | p95 (ms) | RSS 1 → 40 | Footprint, 201 |
| --- | --- | ---: | ---: | ---: | ---: |
| `base.en` | **transcribe.blood** | 56.7 | 58.3 | 42 → 46 | 162–176 |
| `base.en` | transcribe.cpp | 72.9 | 75.2 | 130 → 145 | 168–188 |
| `base.en` | whisper.cpp greedy | 71.1 | 74.9 | 330 → 330 | 368–369 |
| `base.en` | blood-stt | 54.4 | 57.0 | 186 → 187 | 304–305 |
| `base.en` | whisper.blood serve | 56.8 | 59.7 | 306 → 307 | 418 |
| `base.en` | whisper.cpp default | 93.0 | 95.9 | 377 → 378 | — |
| `base.en` | whisper.cpp `-p 4` | 141.3 | 145.2 | 368 → 450 | — |
| `small.en` | **transcribe.blood** | 175.5 | 180.6 | 43 → 47 | — |
| `small.en` | transcribe.cpp | 185.4 | 189.7 | 178 → 192 | — |
| `small.en` | whisper.cpp greedy | 186.5 | 193.5 | 732 → 731 | — |
| `small.en` | blood-stt | 139.4 | 142.0 | 521 → 523 | — |
| `small.en` | whisper.blood serve | 160.2 | 162.8 | 958 → 958 | — |
| `small.en` | whisper.cpp default | 215.3 | 218.9 | 851 → 852 | — |
| `small.en` | whisper.cpp `-p 4` | 444.8 | 451.6 | 774 → 837 | — |

<details>
<summary>Resident workers with ACFT weights</summary>

| Model | Engine | Median (ms) | p95 (ms) | RSS 1 → 40 | Footprint, 201 |
| --- | --- | ---: | ---: | ---: | ---: |
| `base.en` | **transcribe.blood** | 56.9 | 58.6 | 42 → 46 | 162–176 |
| `base.en` | transcribe.cpp | 73.7 | 76.0 | 129 → 144 | 167–182 |
| `base.en` | whisper.cpp greedy | 71.9 | 73.6 | 330 → 330 | 369–370 |
| `base.en` | blood-stt | 56.3 | 57.5 | 186 → 188 | 304–306 |
| `base.en` | whisper.blood serve `--trim` | 39.2 | 40.5 | 307 → 307 | 418 |
| `small.en` | **transcribe.blood** | 183.3 | 198.1 | 43 → 48 | — |
| `small.en` | transcribe.cpp | 185.0 | 189.3 | 178 → 194 | — |
| `small.en` | whisper.cpp greedy | 185.6 | 189.2 | 732 → 732 | — |
| `small.en` | blood-stt | 139.7 | 143.4 | 523 → 523 | — |
| `small.en` | whisper.blood serve `--trim` | 103.4 | 105.9 | 958 → 958 | — |

</details>

whisper.blood uses its native `serve` path, which chunks the audio. The other four use resident clients over the engines’ own APIs. Standard input and output are included for every worker.

### Silence, hum and white noise

Each cell lists the non-speech inputs that produced any text, including labels such as `[BLANK_AUDIO]`. **S** means 5 s of silence, **H** a 60 Hz hum, and numbers are the standard deviations of 6 s white-noise clips in PCM units. None means all five returned empty text. Quiet JFK is the word error count at 1/500 volume.

| Engine | base.en false text | Quiet errors | small.en false text | Quiet errors |
| --- | ---: | ---: | ---: | ---: |
| **transcribe.blood** | S, H, 10 | 0 | S, H, 10, 300, 3000 | 0 |
| transcribe.cpp | S, H, 10 | 0 | S, H, 10, 300, 3000 | 0 |
| whisper.cpp greedy | S, H, 10 | 0 | S, 10, 300, 3000 | 0 |
| blood-stt | None | 0 | None | 0 |
| whisper.blood | S, H | 0 | S, H, 300 | 0 |
| whisper.cpp default | S, H, 10, 300, 3000 | 0 | S, H, 10, 300, 3000 | 0 |
| whisper.cpp `-p 4` | S, H, 10, 3000 | 2 | S, 10, 300, 3000 | 2 |
| whisper.blood `--chunks` | None | 0 | None | 0 |

<details>
<summary>Non-speech checks using ACFT</summary>

| Engine | base.en false text | Quiet errors | small.en false text | Quiet errors |
| --- | ---: | ---: | ---: | ---: |
| **transcribe.blood** | S, 10 | 0 | S, H, 10, 300, 3000 | 0 |
| transcribe.cpp | S, 10 | 0 | S, H, 10, 300, 3000 | 0 |
| whisper.cpp greedy | S, H, 300 | 0 | S, 10, 300 | 0 |
| blood-stt | None | 0 | None | 0 |
| whisper.blood `--trim` | None | 0 | H | 0 |

</details>

The pattern of empty and nonempty outputs held across three repetitions and agreed between whisper.blood’s chunked command-line and serving modes. We confirmed the stock C++ and transcribe.blood results with separate command-line runs. On base.en our unfiltered decoder returned “you” on silence and “Thanks for watching!” on hum. Both ours and transcribe.cpp transcribed every word of quiet JFK. Each engine used its own required inputs, including Silero for blood-stt. We applied no common speech filter.

<details>
<summary>Token checks against saved OpenAI decoder outputs</summary>

Each cell counts exact sequences including timestamp tokens. We used the [reference windows](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/tests/expected/lanes_base.en_1284.json) from whisper.blood. A single different token fails the whole window. End-of-text is excluded.

| Engine | base JFK | base 3 full | small JFK | small 2 × 240 s |
| --- | ---: | ---: | ---: | ---: |
| **transcribe.blood** | 1/1 | 65/69 | 1/1 | 30/30 |
| transcribe.cpp | 1/1 | 65/69 | 1/1 | 30/30 |
| whisper.cpp greedy | 1/1 | 42/69 | 1/1 | 15/30 |
| blood-stt | — | — | — | — |
| whisper.blood | 1/1 | 68/69 | 1/1 | 30/30 |

whisper.blood uses its own `--json` window boundaries. For the other timestamp decoders, separate diagnostic builds fed the published frame spans to the native encoders and captured greedy token IDs. No timing uses these builds. The Metal path in blood-stt decodes without timestamps. Its token sequences cannot be compared this way.

Our tokens matched transcribe.cpp on every tested window. The two checked-in small.en excerpts contain 14 and 16 windows. The README gives 31 for the two excerpts. JFK adds one separately scored window.

</details>

## 3. Short and long dictation

**Matched-duration substitutes.** The blood-stt README gives 11.8 s and 58.8 s without identifying the audio. We used 11.76 s and 58.80 s from FLEURS. Every cell is **short / long in milliseconds** on identical samples for that row. A dash marks an unsupported model or mode.

### After loading the model

Median of five independent loads, each followed by one untimed short warm-up. The measured short and long requests alternate order. The neural models use Metal where available. TinyASR and blood-stt’s Cohere implementation use the CPU. The stock English rows use F16 and the multilingual neural rows use Q8_0.

| Model | **transcribe.blood** | transcribe.cpp | whisper.cpp | blood-stt | whisper.blood |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whisper base.en | 68 / 250 | 90 / 334 | 93 / 385 | 185 / 166 | 71 / 145 |
| Whisper small.en | 205 / 714 | 227 / 788 | 238 / 877 | 187 / 418 | 190 / 460 |
| TinyASR en-es-it-pt | 68 / 393 | — | — | 84 / 189 | — |
| TinyASR fr-de | 88 / 623 | — | — | 105 / 223 | — |
| TinyASR en-ru-uk | 85 / 465 | — | — | 103 / 188 | — |
| Parakeet v3 | 80 / 307 | 92 / 454 | — | 66 / 243 | — |
| Parakeet Ultra | 79 / 362 | 91 / 500 | — | 66 / 249 | — |
| Parakeet v2 | 73 / 292 | 85 / 427 | — | 63 / 244 | — |
| Cohere 2 Nano | 51 / 235 | 84 / 385 | — | 253 / 485 | — |
| Whisper base | 61 / 218 | 96 / 341 | 122 / 391 | 81 / 157 | — |
| Whisper small | 177 / 606 | 224 / 746 | 310 / 907 | 199 / 425 | — |
| Whisper medium | 487 / 1,271 | 559 / 1,463 | 819 / 1,901 | 461 / 1,102 | — |
| Whisper large-v3-turbo | 607 / 1,882 | 569 / 1,769 | 987 / 1,738 | 251 / 988 | — |

Timers cover transcription from loaded PCM, except for whisper.blood, whose native `serve` protocol includes opening the WAV and returning text. The C++ Whisper column uses greedy decoding. The TinyASR fr-de row uses French recordings. All other timing rows use English.

**Shorter runtimes sometimes coincided with missing words.** On the 58.8 s English clip, base.en scored 4.4% WER for transcribe.blood, 16.9% WER for blood-stt, 30.9% WER for whisper.blood serve. On the same clip, Parakeet v3 scored 18.4% for both transcribe engines and 3.7% for blood-stt. These single clips illustrate why the larger accuracy sets matter.

<details>
<summary>Word error rates on the exact clips used for the timing table</summary>

Each cell shows short / long WER (%) across the same five trials, excluding the warm-up. English has 35 / 136 normalized reference words and French has 34 / 144. Each duration represents one recording, repeated five times.

| Model | **transcribe.blood** | transcribe.cpp | whisper.cpp | blood-stt | whisper.blood |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whisper base.en | 5.7 / 4.4 | 5.7 / 4.4 | 5.7 / 6.6 | 5.7 / 16.9 | 5.7 / 30.9 |
| Whisper small.en | 2.9 / 2.9 | 2.9 / 2.9 | 2.9 / 4.4 | 2.9 / 16.9 | 2.9 / 41.2 |
| TinyASR en-es-it-pt | 0.0 / 10.3 | — | — | 0.0 / 5.1 | — |
| TinyASR fr-de | 2.9 / 11.1 | — | — | 2.9 / 3.5 | — |
| TinyASR en-ru-uk | 0.0 / 8.1 | — | — | 0.0 / 5.1 | — |
| Parakeet v3 | 5.7 / 18.4 | 5.7 / 18.4 | — | 0.0 / 3.7 | — |
| Parakeet Ultra | 0.0 / 2.9 | 0.0 / 2.9 | — | 0.0 / 2.9 | — |
| Parakeet v2 | 0.0 / 2.2 | 0.0 / 2.2 | — | 2.9 / 2.9 | — |
| Cohere 2 Nano | 0.0 / 2.2 | 0.0 / 2.2 | — | 0.0 / 2.2 | — |
| Whisper base | 5.7 / 10.3 | 5.7 / 10.3 | 5.7 / 10.3 | 11.4 / 41.9 | — |
| Whisper small | 2.9 / 5.1 | 2.9 / 5.1 | 2.9 / 5.1 | 2.9 / 41.9 | — |
| Whisper medium | 2.9 / 4.4 | 2.9 / 4.4 | 2.9 / 4.4 | 2.9 / 14.0 | — |
| Whisper large-v3-turbo | 2.9 / 2.2 | 2.9 / 2.2 | 2.9 / 1.5 | 2.9 / 2.2 | — |

</details>

### Starting a new process for each file

For the same two FLEURS inputs, these medians include launch, loading and exit. Each pair is short / long in ms.

| Model | Runs | **transcribe.blood** | transcribe.cpp | whisper.cpp | blood-stt |
| --- | ---: | ---: | ---: | ---: | ---: |
| TinyASR en-es-it-pt · CPU | 5 | 120 / 445 | — | — | 123 / 224 |
| TinyASR fr-de · CPU | 5 | 128 / 669 | — | — | 138 / 264 |
| Parakeet v3 · Q8 Metal | 9 | 249 / 473 | 219 / 580 | — | 176 / 359 |
| Parakeet v3 · Q8 CPU | 5 | — | 529 / 2,361 | — | 543 / 909 |
| Whisper large-v3-turbo · Q8 Metal | 5 | 789 / 2,066 | 716 / 1,941 | 1,365 / 2,101 | 365 / 1,112 |
| Whisper large-v3-turbo · Q4 CPU | 5 | — | 6,074 / 12,290 | — | 1,889 / 7,977 |

**Eight-minute Turbo test.** This separate test uses the first 12 s, the first 60 s and all 475.27 s of LibriSpeech reader 1284. The README does not identify the source of its newer eight-bit timings. Each cell is the median of three complete processes, in seconds.

| Turbo Q8 Metal | 12 s | 60 s | 475.27 s | 475.27 s WER |
| --- | ---: | ---: | ---: | ---: |
| **transcribe.blood** | 0.80 | 2.19 | 13.09 | 0.89% |
| transcribe.cpp | 0.74 | 2.06 | 12.74 | 0.89% |
| whisper.cpp greedy | 1.38 | 2.70 | 13.70 | 0.89% |
| blood-stt | 0.40 | 1.19 | 8.32 | 2.26% |

The WER column uses the 1,460 reference words of this single reader. The other columns measure time in seconds. The published blood-stt times on unspecified audio were 0.64, 2.04 and 13.5 s.

<details>
<summary>Published Mac mini timings and local duration matches</summary>

The [blood-stt Mac comparison](https://github.com/forktheseguys/blood-stt/blob/932a5d53b619edc09993bd147e1174ee33981d34/README.md#L121-L148) used an M4 Mac mini. Each pair is short / long in ms. The audio is different, so these rows cannot isolate a hardware effect. For the five-run Parakeet Metal rows we use the first five of the nine local trials.

| Model | Comparator | Runs | Published | Local | Ours |
| --- | --- | ---: | ---: | ---: | ---: |
| Parakeet v3 Metal | blood-stt | 9 | 201 / 519 | 176 / 359 | 249 / 473 |
| Parakeet v3 Metal | blood-stt | 5 | 237 / 563 | 176 / 356 | 249 / 473 |
| Parakeet v3 Metal | transcribe.cpp | 5 | 314 / 1,094 | 218 / 580 | 249 / 473 |
| Parakeet v3 CPU | blood-stt | 5 | 695 / 1,604 | 543 / 909 | — |
| Parakeet v3 CPU | transcribe.cpp | 5 | 687 / 2,901 | 529 / 2,361 | — |
| TinyASR CPU | blood-stt | 5 | 165 / 346 | 123 / 224 | 120 / 445 |
| Turbo CPU | blood-stt | 5 | 2,765 / 12,944 | 1,889 / 7,977 | — |
| Turbo CPU | transcribe.cpp | 5 | 6,019 / 18,750 | 6,074 / 12,290 | — |

</details>

<details>
<summary>CPU file comparisons, including the packaged whisper.cpp build</summary>

For the two GGML comparisons every engine in a row reads the same `.bin` file. pywhispercpp 1.5.3 links whisper.cpp 1.8.5, matching the older release family used by blood-stt. The other whisper.cpp column uses 1.9.6. Timings exclude model load.

| CPU weights | blood-stt | pywhispercpp | whisper.cpp 1.9.6 | transcribe.cpp |
| --- | ---: | ---: | ---: | ---: |
| `ggml-base-q5_1.bin` | 122 / 413 | 206 / 754 | 211 / 721 | 488 / 1,114 |
| `ggml-small-q8_0.bin` | 438 / 846 | 749 / 1,896 | 788 / 2,589 | 991 / 3,205 |

Additional CPU timings, in ms, use the same eight-bit GGUF file within each row.

| Model | Engine | Device | MB | Open | Short | Long | RSS | FR | ES | EN |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Parakeet v3 | blood-stt | CPU | 739.5 | 450 | 378 | 832 | 1,520 | 5.01% | 3.01% | 4.13% |
| Parakeet v3 | transcribe.cpp | CPU | 739.5 | 73 | 419 | 2,260 | 1,407 | 5.09% | 3.01% | 4.71% |

| Model | Engine | Device | MB | Open | Short | Long | RSS |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Whisper large-v3-turbo | blood-stt | CPU | 886.4 | 773 | 1,611 | 7,841 | 2,091 |
| Whisper large-v3-turbo | transcribe.cpp | CPU | 886.4 | 31 | 4,555 | 13,739 | 1,007 |

</details>

## 4. Accuracy and live speech

### Three languages on FLEURS

Each cell gives **French / Spanish / English WER (%)**. We matched the README’s counts with the first 43 French, 40 Latin American Spanish and 55 US English test rows. Their normalized references contain 1,217, 996 and 1,210 words. The README does not give row IDs, so the published subset could differ.

| Model | **transcribe.blood** | transcribe.cpp | whisper.cpp | blood-stt |
| --- | ---: | ---: | ---: | ---: |
| TinyASR en-es-it-pt | — / 4.32 / 7.77 | — | — | — / 4.32 / 7.85 |
| TinyASR fr-de | 8.38 / — / — | — | — | 8.30 / — / — |
| TinyASR en-ru-uk | — / — / 6.03 | — | — | — / — / 5.95 |
| Parakeet v3 | 4.68 / 3.01 / 4.55 | 4.68 / 3.01 / 4.55 | — | 5.42 / 3.11 / 4.13 |
| Parakeet Ultra | 5.09 / 2.41 / 3.97 | 5.09 / 2.41 / 3.97 | — | 5.75 / 2.51 / 3.88 |
| Parakeet v2 | — / — / 3.72 | — / — / 3.72 | — | — / — / 4.38 |
| Cohere 2 Nano | 4.85 / 2.81 / 3.80 | 4.85 / 2.81 / 3.80 | — | 4.68 / 2.81 / 3.64 |
| Whisper base | 28.59 / 11.35 / 9.17 | 28.92 / 11.35 / 9.17 | 28.02 / 11.24 / 9.17 | 27.03 / 11.24 / 8.84 |
| Whisper small | 14.30 / 5.32 / 5.70 | 14.30 / 5.32 / 5.70 | 14.30 / 5.32 / 5.79 | 15.04 / 5.22 / 5.95 |
| Whisper medium | 9.12 / 3.61 / 3.64 | 9.12 / 3.61 / 3.64 | 9.29 / 4.72 / 3.64 | 8.87 / 3.82 / 3.72 |
| Whisper large-v3-turbo | 6.33 / 2.51 / 4.21 | 6.33 / 2.51 / 4.21 | 6.16 / 2.51 / 4.21 | 6.74 / 4.12 / 4.55 |

TinyASR uses an explicit language. The other multilingual engines choose the language. Parakeet v2 is English-only. whisper.blood supports the English Whisper models in section 1. Whisper Q8_0 uses GGML for whisper.cpp and GGUF for the others. The 908 quantized tensors matched byte for byte. Two convolution tensors per model used different float widths with identical numerical values.

<details>
<summary>Model size, load time, per-request time, peak memory and WER by engine</summary>

Model size is in decimal MB. Open, short and long are in ms. RSS is peak resident memory over the five warm trials in MiB. Model files exclude separate voice detectors. Open time for whisper.blood is unavailable through its protocol. Each engine does its own model initialization, which may defer work to the first request.

| Model | Engine | Device | MB | Open | Short | Long | RSS | FR | ES | EN |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| TinyASR en-es-it-pt | **transcribe.blood** | CPU | 36.9 | 22 | 68 | 393 | 196 | — | 4.32% | 7.77% |
| TinyASR en-es-it-pt | blood-stt | CPU | 36.9 | 18 | 84 | 189 | 293 | — | 4.32% | 7.85% |
| TinyASR fr-de | **transcribe.blood** | CPU | 37.0 | 19 | 88 | 623 | 227 | 8.38% | — | — |
| TinyASR fr-de | blood-stt | CPU | 37.0 | 16 | 105 | 223 | 279 | 8.30% | — | — |
| TinyASR en-ru-uk | **transcribe.blood** | CPU | 38.3 | 28 | 85 | 465 | 198 | — | — | 6.03% |
| TinyASR en-ru-uk | blood-stt | CPU | 38.3 | 18 | 103 | 188 | 298 | — | — | 5.95% |
| Parakeet v3 | **transcribe.blood** | Metal | 739.5 | 57 | 80 | 307 | 128 | 4.68% | 3.01% | 4.55% |
| Parakeet v3 | transcribe.cpp | Metal | 739.5 | 89 | 92 | 454 | 307 | 4.68% | 3.01% | 4.55% |
| Parakeet v3 | blood-stt | Metal | 739.5 | 69 | 66 | 243 | 126 | 5.42% | 3.11% | 4.13% |
| Parakeet Ultra | **transcribe.blood** | Metal | 740.4 | 55 | 79 | 362 | 128 | 5.09% | 2.41% | 3.97% |
| Parakeet Ultra | transcribe.cpp | Metal | 740.4 | 89 | 91 | 500 | 291 | 5.09% | 2.41% | 3.97% |
| Parakeet Ultra | blood-stt | Metal | 740.4 | 64 | 66 | 249 | 124 | 5.75% | 2.51% | 3.88% |
| Parakeet v2 | **transcribe.blood** | Metal | 729.6 | 61 | 73 | 292 | 78 | — | — | 3.72% |
| Parakeet v2 | transcribe.cpp | Metal | 729.6 | 83 | 85 | 427 | 240 | — | — | 3.72% |
| Parakeet v2 | blood-stt | Metal | 729.6 | 60 | 63 | 244 | 94 | — | — | 4.38% |
| Cohere 2 Nano | **transcribe.blood** | Metal | 527.8 | 44 | 51 | 235 | 43 | 4.85% | 2.81% | 3.80% |
| Cohere 2 Nano | transcribe.cpp | Metal | 527.8 | 95 | 84 | 385 | 236 | 4.85% | 2.81% | 3.80% |
| Cohere 2 Nano | blood-stt | CPU | 527.8 | 129 | 253 | 485 | 1,026 | 4.68% | 2.81% | 3.64% |
| Whisper base | **transcribe.blood** | Metal | 85.0 | 54 | 61 | 218 | 51 | 28.59% | 11.35% | 9.17% |
| Whisper base | transcribe.cpp | Metal | 85.0 | 83 | 96 | 341 | 164 | 28.92% | 11.35% | 9.17% |
| Whisper base | whisper.cpp greedy | Metal | 81.8 | 109 | 122 | 391 | 255 | 28.02% | 11.24% | 9.17% |
| Whisper base | blood-stt | Metal | 85.0 | 53 | 81 | 157 | 57 | 27.03% | 11.24% | 8.84% |
| Whisper small | **transcribe.blood** | Metal | 269.8 | 58 | 177 | 606 | 51 | 14.30% | 5.32% | 5.70% |
| Whisper small | transcribe.cpp | Metal | 269.8 | 86 | 224 | 746 | 218 | 14.30% | 5.32% | 5.70% |
| Whisper small | whisper.cpp greedy | Metal | 264.5 | 160 | 310 | 907 | 495 | 14.30% | 5.32% | 5.79% |
| Whisper small | blood-stt | Metal | 269.8 | 54 | 199 | 425 | 75 | 15.04% | 5.22% | 5.95% |
| Whisper medium | **transcribe.blood** | Metal | 831.5 | 55 | 487 | 1,271 | 53 | 9.12% | 3.61% | 3.64% |
| Whisper medium | transcribe.cpp | Metal | 831.5 | 97 | 559 | 1,463 | 346 | 9.12% | 3.61% | 3.64% |
| Whisper medium | whisper.cpp greedy | Metal | 823.4 | 326 | 819 | 1,901 | 1,171 | 9.29% | 4.72% | 3.64% |
| Whisper medium | blood-stt | Metal | 831.5 | 66 | 461 | 1,102 | 101 | 8.87% | 3.82% | 3.72% |
| Whisper large-v3-turbo | **transcribe.blood** | Metal | 886.4 | 55 | 607 | 1,882 | 57 | 6.33% | 2.51% | 4.21% |
| Whisper large-v3-turbo | transcribe.cpp | Metal | 886.4 | 103 | 569 | 1,769 | 201 | 6.33% | 2.51% | 4.21% |
| Whisper large-v3-turbo | whisper.cpp greedy | Metal | 874.2 | 327 | 987 | 1,738 | 1,094 | 6.16% | 2.51% | 4.21% |
| Whisper large-v3-turbo | blood-stt | Metal | 886.4 | 71 | 251 | 988 | 109 | 6.74% | 4.12% | 4.55% |

| Model | Engine | Device | MB | Open | Short | Long | RSS |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Whisper base.en | **transcribe.blood** | Metal | 151.1 | 56 | 68 | 250 | 53 |
| Whisper base.en | transcribe.cpp | Metal | 151.1 | 84 | 90 | 334 | 155 |
| Whisper base.en | whisper.cpp greedy | Metal | 148.0 | 125 | 93 | 385 | 341 |
| Whisper base.en | blood-stt | Metal | 148.0 | 67 | 185 | 166 | 324 |
| Whisper base.en | whisper.blood `--chunks` | Metal | 148.0 | — | 71 | 145 | 307 |
| Whisper small.en | **transcribe.blood** | Metal | 492.8 | 59 | 205 | 714 | 52 |
| Whisper small.en | transcribe.cpp | Metal | 492.8 | 97 | 227 | 788 | 204 |
| Whisper small.en | whisper.cpp greedy | Metal | 487.6 | 219 | 238 | 877 | 743 |
| Whisper small.en | blood-stt | Metal | 487.6 | 114 | 187 | 418 | 982 |
| Whisper small.en | whisper.blood `--chunks` | Metal | 487.6 | — | 190 | 460 | 959 |

</details>

<details>
<summary>Original four-bit CPU settings from blood-stt</summary>

transcribe.blood 0.3.0 does not read these Q4_K_M weights. These runs use the upstream file format on the two compatible engines. The CPU here is Apple Silicon. The README’s CPU results were measured on Linux. MB, ms and MiB follow the table above.

| Model | Engine | Device | MB | Open | Short | Long | RSS | FR | ES | EN |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Parakeet v3 | blood-stt | CPU | 485.4 | 375 | 379 | 760 | 1,025 | 5.01% | 3.31% | 4.13% |
| Parakeet v3 | transcribe.cpp | CPU | 485.4 | 76 | 534 | 2,794 | 1,165 | 5.26% | 3.21% | 3.97% |
| Parakeet Ultra | blood-stt | CPU | 486.3 | 324 | 378 | 773 | 1,025 | 5.83% | 2.81% | 3.31% |
| Parakeet Ultra | transcribe.cpp | CPU | 486.3 | 75 | 532 | 2,909 | 1,150 | 5.34% | 2.41% | 3.64% |
| Parakeet v2 | blood-stt | CPU | 475.5 | 296 | 376 | 782 | 1,003 | — | — | 4.38% |
| Parakeet v2 | transcribe.cpp | CPU | 475.5 | 69 | 529 | 2,785 | 1,119 | — | — | 3.64% |
| Cohere 2 Nano | blood-stt | CPU | 334.7 | 316 | 254 | 500 | 783 | 4.60% | 3.21% | 3.80% |
| Cohere 2 Nano | transcribe.cpp | CPU | 334.7 | 35 | 424 | 2,231 | 637 | 4.60% | 3.31% | 3.88% |
| Whisper base | blood-stt | CPU | 58.9 | 129 | 122 | 241 | 347 | 27.28% | 10.94% | 9.17% |
| Whisper base | transcribe.cpp | CPU | 58.9 | 26 | 383 | 1,177 | 154 | 29.66% | 11.95% | 9.50% |
| Whisper small | blood-stt | CPU | 171.6 | 243 | 427 | 829 | 724 | 14.87% | 5.82% | 6.12% |
| Whisper small | transcribe.cpp | CPU | 171.6 | 31 | 1,338 | 4,027 | 322 | 15.12% | 5.42% | 5.79% |
| Whisper medium | blood-stt | CPU | 504.1 | 548 | 1,232 | 2,449 | 1,599 | 8.71% | 3.71% | 3.88% |
| Whisper medium | transcribe.cpp | CPU | 504.1 | 32 | 3,971 | 8,362 | 770 | 8.96% | 3.71% | 3.80% |
| Whisper large-v3-turbo | blood-stt | CPU | 536.1 | 526 | 1,584 | 7,699 | 1,541 | 6.66% | 2.91% | 4.71% |
| Whisper large-v3-turbo | transcribe.cpp | CPU | 536.1 | 31 | 5,931 | 12,056 | 674 | 6.08% | 2.71% | 4.21% |

</details>

In the separate 100-clip English set, TinyASR en-ru-uk scored 6.81% with transcribe.blood and 6.76% with blood-stt. The stock and ACFT Whisper tests each produced identical transcripts for us and transcribe.cpp on all 100 FLEURS clips at both sizes (400 paired outputs).

Across the multilingual models shared with transcribe.cpp, 1,020 of 1,021 raw transcripts matched ours. The only difference occurred on French row 21 with Whisper base. Both engines struggled with that recording.

### The same 164 sentences spoken aloud and whispered

The paired [whisperedAudio](https://huggingface.co/datasets/Malfaro43/whisperedAudio-benchmark/tree/f39f747149951c55d401c25b1a68819f93295912) samples contain 143 Expresso and 21 EARS pairs. Normalized reference text matched in all 164 pairs, totaling 1,944 words in each condition. The difference is in percentage points (pp).

| Model | Engine | Aloud | Whispered | Δ (pp) | Empty whispers |
| --- | --- | ---: | ---: | ---: | ---: |
| TinyASR en-es-it-pt | **transcribe.blood** | 6.53% | 36.01% | +29.48 | 38 |
| TinyASR en-es-it-pt | blood-stt | 5.76% | 8.18% | +2.42 | 6 |
| TinyASR en-ru-uk | **transcribe.blood** | 5.81% | 34.41% | +28.60 | 41 |
| TinyASR en-ru-uk | blood-stt | 4.99% | 6.58% | +1.59 | 5 |
| Whisper base.en | **transcribe.blood** | 4.42% | 7.46% | +3.03 | 0 |
| Whisper base.en | transcribe.cpp | 4.48% | 7.46% | +2.98 | 0 |
| Whisper base.en | whisper.cpp greedy | 4.32% | 7.51% | +3.19 | 0 |
| Whisper base.en | blood-stt | 12.40% | 16.62% | +4.22 | 8 |
| Whisper base.en | whisper.blood | 4.48% | 8.64% | +4.17 | 0 |
| Whisper base.en | whisper.blood `--chunks` | 4.22% | 8.28% | +4.06 | 0 |
| Whisper small.en | **transcribe.blood** | 3.24% | 4.99% | +1.75 | 0 |
| Whisper small.en | transcribe.cpp | 3.24% | 4.99% | +1.75 | 0 |
| Whisper small.en | whisper.cpp greedy | 3.40% | 4.58% | +1.18 | 0 |
| Whisper small.en | blood-stt | 3.55% | 10.55% | +7.00 | 8 |
| Whisper small.en | whisper.blood | 3.14% | 5.56% | +2.42 | 0 |
| Whisper small.en | whisper.blood `--chunks` | 3.40% | 5.14% | +1.75 | 0 |

Our TinyASR en-es-it-pt output was empty on **38 of 164** whispers. Those clips accounted for 324 of the 700 word errors. With the same pack, blood-stt returned six empty transcripts. Our Whisper small.en returned text on all 164 and scored 4.99% WER. The two transcribe engines agreed on 654 of 656 spoken and whispered outputs across both Whisper sizes.

**Why were so many whispers empty?** A separate diagnostic using the 0.3.0 TinyASR speech detector found zero speech frames on the same **33 clips** with both packs. [Decoding stops at that point](https://github.com/chocochu/transcribe.blood/blob/8c5d7c91ee8b8f6937eede041bed8a878a152caa/native/tiny/recording.blood#L151-L158). These clips account for 249 missing words. The detector did mark speech on the other five empty clips with en-es-it-pt and eight with en-ru-uk. The test does not explain those failures.

We repeated all 656 TinyASR transcriptions per engine with compressed model packs. The release CLI matched our original API outputs exactly. The blood-stt batch program also reproduced all its outputs. The [published TinyASR result](https://github.com/forktheseguys/blood-stt/blob/932a5d53b619edc09993bd147e1174ee33981d34/README.md#L244-L249) was 7.0% aloud and 8.7% whispered. The README does not specify the pack or scoring details for that test.

### French TinyASR at speaking speed

The README omits the live clip IDs. Both libraries replayed the same 12 French FLEURS recordings (132.66 s) at 20 ms intervals. We counted revisions with the [blood-stt edit rule](https://github.com/forktheseguys/blood-stt/blob/932a5d53b619edc09993bd147e1174ee33981d34/bench/measure.blood), which charges for replacing a displayed character but allows appending new text. A preview can change before the final transcript.

| Engine | With previews | First (ms) | Word median / mean (ms) | Edits / 100 chars | Final wait (ms) | WER |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **transcribe.blood** | 12/12 | 1,635 | 266 / 962 | 35.1 | 90 | 9.36% |
| blood-stt | 12/12 | 2,054 | 570 / 871 | 2.7 | 1 | 9.63% |

First preview and final wait are medians measured from recording start and release, respectively. Word delay uses 344 of 346 TinyASR words aligned in both final outputs. For each, we timed the first preview carrying the final word at its final position, ignoring case and punctuation. We used the final response time when no preview had the word in that position. Estimated word ends came from the same offline TinyASR timestamps for both engines. A word can appear before its estimated end, so the delays are signed.

The median and mean differ because some words appeared late. For 29 words in transcribe.blood and 11 in blood-stt, the first match was in the final response. If we require the entire prefix through each word to stay unchanged, mean delay rises to 1,555 ms and 980 ms respectively.

We also ran the original blood-stt `measure` program. On these clips it reported **0.61 s** until a word was shown and **3.5** letters changed per 100. It advances a 100 ms audio clock and measures the word’s first appearance using its own boundaries. The README reports 0.61 s and 3.3 on its undisclosed set.

**Wait after release.** The first four French clips were cut at a reproducible estimate of the last sound. We took the median of three paced repeats per clip. Cells show the median in ms across the four clips, with the range in parentheses where it varied. The delayed case appends 300 ms of silence before release.

| Engine | Mode | Release immediately | Release 300 ms later |
| --- | --- | ---: | ---: |
| **transcribe.blood** | live | 112 (85–171) | 85 (68–161) |
| blood-stt | live | 71 (1–137) | 1 (1–71) |
| blood-stt | silent | 90 (1–96) | 1 |
| **transcribe.blood** | offline | 93 (85–179) | 94 (81–179) |

Live modes publish previews. In silent mode blood-stt processes audio in advance without displaying it. The transcribe.blood offline control waits for the entire recording. We cut at the last 20 ms frame above −35 dB relative to each clip’s peak frame RMS. For comparison, the published silent-mode release ranges on other recordings were 57–110 ms immediately and 0–22 ms after 300 ms of silence.

## 5. Method and sources

Testing began 31 December 2026 on a 14-core Apple M4 Pro with 48 GB unified memory and macOS 27.3. Runs were sequential on a Mac in regular use. We used four CPU threads where configurable and Metal for supported models. The 0.3.0 release runs TinyASR on CPU and requires Metal for the other models tested on macOS. Parallel whisper.cpp uses four processors, each configured with four threads.

| Engine at tested commit | Revision | Build and execution path |
| --- | --- | --- |
| [transcribe.blood](https://github.com/chocochu/transcribe.blood/tree/8c5d7c91ee8b8f6937eede041bed8a878a152caa) | 0.3.0 alpha | Blood 0.0.28 release CLI and C API, Metal or CPU TinyASR |
| [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) | 0.6.0 | Release CLI and shared C API, Metal or explicit CPU |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp/tree/96ec4d9823e9d0211944172da35f9f29134af990) | 1.9.6 | Release CLI and library, Metal with flash attention or explicit CPU |
| [blood-stt](https://github.com/forktheseguys/blood-stt/tree/932a5d53b619edc09993bd147e1174ee33981d34) | v0.1.0 (`932a5d5`) | Blood 0.0.23, bench.mac on Metal, bench.big and bench.whole on CPU |
| [whisper.blood](https://github.com/Heman10x-NGU/whisper.blood/tree/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3) | v2 (`9d2bb14`, README label) | Blood 0.0.22, Metal CLI and native serve |

The local project is **transcribe.blood v0.3.0**. Its upstream C++ baseline is **handy-computer/transcribe.cpp v0.6.0**. Each tool used its pinned source. The macOS blood-stt benchmark build links Metal and Foundation. The standard blood-stt command runs on CPU.

### Published results and local reruns

Compare the local columns for engine differences. Published timings came from other Macs with different software and background load.

| Protocol | Model | Comparator | Published (s) | Local (s) | Ours (s) |
| --- | --- | --- | ---: | ---: | ---: |
| v1 | `base.en` | whisper.blood | 6.42 | 3.20 | 6.97 |
| v1 | `base.en` | whisper.cpp greedy | 19.18 | 11.09 | 6.97 |
| v1 | `base.en` | whisper.cpp `-p 4` | 11.70 | 6.17 | 6.97 |
| v1 | `base.en` | whisper.cpp default | 24.25 | 16.37 | 6.97 |
| v1 | `small.en` | whisper.blood | 22.43 | 10.11 | 20.13 |
| v1 | `small.en` | whisper.cpp greedy | 52.74 | 27.48 | 20.13 |
| v1 | `small.en` | whisper.cpp `-p 4` | 52.90 | 18.07 | 20.13 |
| v1 | `small.en` | whisper.cpp default | 124.80 | 32.35 | 20.13 |
| v2 | `base.en` | whisper.blood | 5.83 | 3.20 | 6.99 |
| v2 | `base.en` | whisper.blood `--chunks` | 4.26 | 2.74 | 6.99 |
| v2 | `base.en` | whisper.blood `--trim` | 3.31 | 1.90 | 6.90 |
| v2 | `small.en` | whisper.blood `--trim` | 12.59 | 6.71 | 18.34 |
| v2 | `base.en` | whisper.cpp greedy | 16.75 | 13.95 | 6.99 |
| v2 | `base.en` | whisper.cpp `-p 4` | 11.40 | 6.17 | 6.99 |
| 5 files | `base.en` | blood-stt | 4.89 | 3.43 | 11.73 |
| 5 files | `base.en` | whisper.blood | 9.77 | 5.69 | 11.73 |

v1 and v2 are the [M4 MacBook Air results](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/README.md#benchmarks) over three files. v1 applies the control filter. v2 uses three rounds. For `--trim`, our comparison also uses ACFT. The five-file values are the [M4 Mac mini results](https://github.com/forktheseguys/blood-stt/blob/932a5d53b619edc09993bd147e1174ee33981d34/README.md#L166-L173).

<details>
<summary>Published accuracy compared with the same English benchmarks</summary>

**All eight published LibriSpeech error rates below matched our reruns to two decimal places.** The four FLEURS figures in the table also matched. Stock `small.en` gave 5.60% on FLEURS for both whisper.blood and transcribe.blood, matching the stock figure in the README. Each group shows the README, the local rerun of that engine and transcribe.blood in that order. A dash means the source gave no figure. For ACFT we compare both engines with the fine-tuned weights, including the 5.74% FLEURS figure in the [small.en footnote](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/README.md#L103).

| Model | Comparator | LibriSpeech · published / local / ours | FLEURS · published / local / ours |
| --- | --- | ---: | ---: |
| `base.en` | blood-stt | 3.14% / 3.14% / 3.43% | — / 7.74% / 7.51% |
| `base.en` | whisper.blood | 3.41% / 3.41% / 3.43% | 8.30% / 8.30% / 7.51% |
| `base.en` | whisper.blood `--chunks` | 3.08% / 3.08% / 3.43% | 8.02% / 8.02% / 7.51% |
| `base.en` ACFT | whisper.blood `--trim` | 3.24% / 3.24% / 4.13% | 7.56% / 7.56% / 8.07% |
| `small.en` ACFT | whisper.blood `--trim` | 2.23% / 2.23% / 2.48% | 5.74% / 5.74% / 5.78% |
| `base.en` | whisper.cpp greedy | 3.37% / 3.37% / 3.43% | — / 7.60% / 7.51% |
| `base.en` | whisper.cpp `-p 4` | 4.18% / 4.18% / 3.43% | — / 23.51% / 7.51% |
| `base.en` | whisper.cpp default | 3.12% / 3.12% / 3.43% | — / 7.23% / 7.51% |

</details>

<details>
<summary>Input selection, settings and checks for reproducing the tables</summary>

**Audio.** All engines received mono 16 kHz, signed 16-bit WAV with identical samples and a 44-byte header. The [LibriSpeech builder](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/tests/build_audio.py) joins sorted [test-clean FLACs](https://www.openslr.org/12) up to eight minutes per reader. We verified the five source WAV hashes after matching FFmpeg’s encoder metadata and independently checked every PCM sample against the 331 source files. The [JFK clip](https://github.com/ggml-org/whisper.cpp/blob/96ec4d9823e9d0211944172da35f9f29134af990/samples/jfk.wav) is 11 s.

| Reader | Utterances | Duration (s) | Words | Use |
| --- | ---: | ---: | ---: | ---: |
| 1284 | 62 | 475.265 | 1460 | Timing and WER |
| 1320 | 58 | 477.125 | 1477 | Five-file timing and WER |
| 1995 | 71 | 478.175 | 1274 | Timing and WER |
| 2094 | 59 | 472.925 | 1338 | Five-file timing and WER |
| 260 | 81 | 478.120 | 1276 | Timing and WER |

**FLEURS.** Rows are zero-based, in the pinned [test parquet files](https://huggingface.co/datasets/google/fleurs/tree/70bb2e84b976b7e960aa89f1c648e09c59f894dd). English uses `en_us`, French `fr_fr` and Spanish `es_419`. The 11.76 s clips are English row 548 and French row 80. The 58.80 s clips are rows 169–173 and 192–196 respectively, joined without added pauses. The live set uses French 0–11, with row 12 as a separate warm-up. The paired corpus uses tasks 1 and 2 from the original manifest.

**Scoring.** We sum word substitutions, deletions and insertions within each file and divide by the total number of reference words. We keep empty outputs. English uses `EnglishTextNormalizer` from openai-whisper 20250625 and FLEURS `transcription`. French and Spanish use NFKC, apostrophe normalization and `BasicTextNormalizer` with accents preserved. We checked the RapidFuzz edit counts against an independent bit-parallel Levenshtein implementation. Repeated five-file scores are medians of three complete runs. FLEURS, paired speech and the additional five-file ACFT checks use one scored pass per configuration. A single error changes the five-file score by 0.015 percentage points and the 100-clip FLEURS score by 0.047 points.

**Cross-checks.** An independent edit-distance calculation verified 14,567 corpus transcripts. A timestamp check found no overlapping benchmark tasks among the 2,128 retained records. We decoded English FLEURS rows 0, 24, 49, 74 and 99 again through the command-line interfaces for both model sizes and seven configurations. All 70 normalized transcripts matched their corresponding resident outputs. The default whisper.blood corpus run already used its command-line interface. On the FLEURS timing clips, all 174 whole-process outputs also matched their first warm counterpart after normalization.

**Repeatability.** Three of 2,077 corresponding multilingual, paired and English FLEURS transcripts differed between our engine and transcribe.cpp. One difference was punctuation. On French row 21 and spoken clip 40, each engine produced eight different texts in eight further attempts. One of eight fresh transcribe.cpp launches on the French clip emitted invalid UTF-8. All eight of ours emitted valid UTF-8. These extra checks left all original scores in place.

**Punctuation.** On reader 1320, both transcribe engines emitted eight literal replacement characters (U+FFFD) in place of punctuation with stock and ACFT `small.en`. We checked the original bytes. Dropping the characters or restoring quotation marks left the word error counts unchanged.

**Weights.** [GGML Whisper](https://huggingface.co/ggerganov/whisper.cpp/tree/5359861c739e955e79d9a303bcbc70fb988958b1) and [GGUF base.en](https://huggingface.co/handy-computer/whisper-base.en-gguf/tree/0dd374130837de419035c77d76440aad61ca135c) / [small.en](https://huggingface.co/handy-computer/whisper-small.en-gguf/tree/ab86448a84fcc15a96a9a2216d93a8dac8427da3) store the English checkpoints in different containers. We matched every learned tensor after name mapping. All 72,593,408 base.en and 241,734,144 small.en values agreed. We repeated this check after converting FUTO [base.en](https://huggingface.co/futo-org/acft-whisper-base.en/tree/cf5dc919c1511a194dbdd3577e770dbaaf07e470) and [small.en](https://huggingface.co/futo-org/acft-whisper-small.en/tree/8fade991687abdcf24e14f7c08c9153539cbc77c) with the [ACFT conversion](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/tests/acft2ggml.py).

**Other models.** [Telegram TinyASR](https://huggingface.co/TelegramMessenger/TinyASR/tree/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239) packs use their stated language codes. Long-file TinyASR uses en-es-it-pt. The implementations load their own Silero detector formats. The multilingual GGUF files are from the [transcribe.cpp catalog](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/catalog). File names and hashes were checked before use. Canary and diarization have no compatible path in 0.3.0. This comparison covers the five requested engines, excluding unrelated README baselines such as OpenAI Python, NeMo, Hex and Rust TinyASR.

**Pinned GGUF sources.** [Parakeet v2](https://huggingface.co/handy-computer/parakeet-tdt-0.6b-v2-gguf/tree/58239cf6d0ecb0af921e7936c1e5e0a8dba91dbb), [Parakeet v3](https://huggingface.co/handy-computer/parakeet-tdt-0.6b-v3-gguf/tree/d8d8c32cb2017c57e5307767343e97870f8a7f53), [Parakeet Ultra](https://huggingface.co/handy-computer/parakeet-ultra-gguf/tree/a1539be1b849ea7463b88343e5277b373d0c4ea9), [Cohere 2 Nano](https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf/tree/e964315c3683c5c767418452ccce0819f455ac11), [Whisper base](https://huggingface.co/handy-computer/whisper-base-gguf/tree/42fcd2077de47c36d779309e0e91b76ec620f56d), [Whisper small](https://huggingface.co/handy-computer/whisper-small-gguf/tree/4afdc7942ecf1997f359deae48a63506b062eac4), [Whisper medium](https://huggingface.co/handy-computer/whisper-medium-gguf/tree/60cfb00405a9a5bb85ee347ef93b68df7a311dc5) and [Whisper large-v3-turbo](https://huggingface.co/handy-computer/whisper-large-v3-turbo-gguf/tree/18ada752005f5fddef499256f9a458d0b37a203a). The C++ builds were Release shared libraries with Accelerate, Metal and embedded shaders. The GGML build enabled BLAS and native CPU compilation for whisper.cpp and disabled them for transcribe.cpp.

**Timed commands.** In the [whole-process harness](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/bench/run_bench.py) style we used the following forms with paths shortened for clarity. The upstream `-p 4` variation adds that flag to greedy. It divides each file across four processors, even on short FLEURS clips. Default removes `-bs 1 -bo 1 -nf -mc 0`. whisper.blood adds `--chunks` or uses ACFT with `--trim` only for the indicated rows.

```sh
transcribe -m "$gguf" -l en "$wav"
transcribe-cli -m "$gguf" -l en --threads 4 --backend metal -q -o "$out.txt" "$wav"
whisper-cli -m "$ggml" -f "$wav" -t 4 -np -otxt -of "$out" -bs 1 -bo 1 -nf -mc 0
mac "$ggml" silero_vad.onnx.gz 4 "$wav"
whisper_blood transcribe "$ggml" "$wav"
```

**Timing.** Whole-process wall time includes `/usr/bin/time -l`, as well as launch and exit. A five-second rest separates the main Whisper file trials. The engine order reverses between rounds. We replaced the entire first base.en file round after a one-time shader compilation from a setup check overlapped a trial. The replacement includes the control and all engines. The first smoke test is excluded. Our headline numbers use five complete three-reader rounds for base.en and three for small.en.

**Negative controls.** We used [the upstream noise recipe](https://github.com/Heman10x-NGU/whisper.blood/blob/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3/tests/check_chunks.py) with seed 1, three Gaussian levels, a 60 Hz sine of peak amplitude 3,000 and digital silence. Any nonempty text counts as a false response. The white-noise and hum cases span six seconds each. Quiet JFK uses PCM samples rounded after division by 500.

</details>
