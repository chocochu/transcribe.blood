---
title: Compare engines
description: transcribe.blood, blood-stt, whisper.blood, whisper.cpp and transcribe.cpp on the same recordings and model weights. Measured on an Apple M4 Pro with 48 GB of memory.
searchTitle: Compare speech engines | transcribe.blood
full: true
redirectFrom: [/benchmarks/results, /benchmarks/earlier]
icon: grid
image: /benchmarks/whisper-base-en.png
imageAlt: Whisper base.en on an Apple M4 Pro. For 23 min 52 s of English, transcribe.blood v0.4.0 took 1.58 s, blood-stt v0.1.0 took 1.99 s and whisper.blood v2 took 2.32 s.
---

::ui[benchmarks]{height=662 title="Compare engines" nosource}

Bold marks the best value (live waits within 1 ms tie; single-engine runs are unranked). [Results by family](/benchmarks/) · [Download TSV](/data/benchmarks.tsv)

## Unpaced dictation · 11.8 s / 58.8 s [#dictation]

Same FLEURS recordings (`11.76 s / 58.80 s`, French for `TinyASR fr-de`, English for others). `transcribe.blood` v0.4.0 won every tested model and duration; `blood-stt` is omitted on Cohere 2 Nano (ran on CPU).

:::tabs
::tab[Loaded model · ms]
| Model | <span class="ours-col">transcribe.blood</span> <small>v0.4.0</small> | blood-stt <small>v0.1.0</small> | whisper.blood <small>v2 chunks</small> | whisper.cpp <small>v1.9.6</small> | transcribe.cpp <small>v0.6.0</small> |
| --- | --- | --- | --- | --- | --- |
| Whisper base.en | <span class="win">46.4 / 109.2</span> | 182.1 / 163.0 | 71.4 / 143.5 | 92.8 / 385.2 | 90.4 / 334.4 |
| Whisper small.en | <span class="win">115.1 / 299.3</span> | 188.0 / 419.6 | 192.3 / 458.2 | 237.5 / 877.2 | 227.4 / 788.3 |
| TinyASR en-es-it-pt | <span class="win">45.8 / 117.8</span> | 83.4 / 207.0 | — | — | — |
| TinyASR fr-de | <span class="win">65.3 / 165.0</span> | 108.2 / 250.7 | — | — | — |
| TinyASR en-ru-uk | <span class="win">65.2 / 150.6</span> | 109.6 / 223.8 | — | — | — |
| Parakeet v3 | <span class="win">59.8 / 216.9</span> | 66.0 / 239.8 | — | — | 92.0 / 454.2 |
| Parakeet Ultra | <span class="win">59.0 / 218.1</span> | 66.2 / 239.1 | — | — | 90.7 / 500.3 |
| Parakeet v2 | <span class="win">56.6 / 214.0</span> | 66.8 / 237.1 | — | — | 84.6 / 427.4 |
| Cohere 2 Nano | <span class="win">51.6 / 239.5</span> | — | — | — | 83.7 / 385.4 |
| Whisper base | <span class="win">40.3 / 102.9</span> | 81.1 / 157.0 | — | 122.2 / 390.6 | 96.1 / 341.1 |
| Whisper small | <span class="win">101.4 / 273.1</span> | 200.4 / 420.9 | — | 310.2 / 907.2 | 223.7 / 746.4 |
| Whisper medium | <span class="win">243.4 / 770.2</span> | 463.7 / 1,104.4 | — | 818.7 / 1,900.9 | 558.9 / 1,463.3 |
| Whisper large-v3-turbo | <span class="win">219.5 / 898.9</span> | 248.9 / 989.4 | — | 986.7 / 1,737.8 | 568.7 / 1,769.0 |
::tab[New process · ms]
Includes process startup, model load and exit (uncompressed TinyASR packs; 9 rounds Parakeet, 5 rounds others).

| Model | <span class="ours-col">transcribe.blood</span> <small>v0.4.0</small> | blood-stt <small>v0.1.0</small> | whisper.cpp <small>v1.9.6</small> | transcribe.cpp <small>v0.6.0</small> |
| --- | --- | --- | --- | --- |
| Parakeet v3 | <span class="win">143 / 300</span> | 171 / 350 | — | 219 / 580 |
| Parakeet Ultra | <span class="win">139 / 295</span> | 175 / 348 | — | — |
| Parakeet v2 | <span class="win">138 / 294</span> | 157 / 332 | — | — |
| TinyASR en-es-it-pt | <span class="win">83 / 185</span> | 115 / 368 | — | — |
| TinyASR en-ru-uk | <span class="win">100 / 201</span> | 146 / 290 | — | — |
| TinyASR fr-de | <span class="win">115 / 217</span> | 143 / 317 | — | — |
| Whisper base | <span class="win">104 / 164</span> | 163 / 247 | — | — |
| Whisper small | <span class="win">173 / 340</span> | 293 / 512 | — | — |
| Whisper medium | <span class="win">319 / 833</span> | 555 / 1,205 | — | — |
| Whisper large-v3-turbo | <span class="win">286 / 1,019</span> | 360 / 1,169 | 1,365 / 2,101 | 716 / 1,941 |
::tab[Loaded WER · %]
Word error rates on the same two recordings (the 58.8 s clip joins speakers, exposing dropped phrases at split points).

| Model | <span class="ours-col">transcribe.blood</span> <small>v0.4.0</small> | blood-stt <small>v0.1.0</small> | whisper.blood <small>v2 chunks</small> | whisper.cpp <small>v1.9.6</small> | transcribe.cpp <small>v0.6.0</small> |
| --- | --- | --- | --- | --- | --- |
| Whisper base.en | <span class="win">2.86 / 3.68</span> | 5.71 / 16.91 | 5.71 / 30.88 | 5.71 / 6.62 | 5.71 / 4.41 |
| Whisper small.en | 2.86 / 5.88 | 2.86 / 16.91 | 2.86 / 41.18 | 2.86 / 4.41 | <span class="win">2.86 / 2.94</span> |
| TinyASR en-es-it-pt | 0.00 / 5.15 | 0.00 / 5.15 | — | — | — |
| TinyASR fr-de | 2.94 / 4.17 | <span class="win">2.94 / 3.47</span> | — | — | — |
| TinyASR en-ru-uk | <span class="win">0.00 / 3.68</span> | 0.00 / 5.15 | — | — | — |
| Parakeet v3 | 2.86 / 3.68 | <span class="win">0.00 / 3.68</span> | — | — | 5.71 / 18.38 |
| Parakeet Ultra | <span class="win">0.00 / 2.21</span> | 0.00 / 2.94 | — | — | 0.00 / 2.94 |
| Parakeet v2 | 0.00 / 2.94 | 2.86 / 2.94 | — | — | <span class="win">0.00 / 2.21</span> |
| Cohere 2 Nano | 0.00 / 2.21 | — | — | — | 0.00 / 2.21 |
| Whisper base | <span class="win">5.71 / 8.09</span> | 11.43 / 41.91 | — | 5.71 / 10.29 | 5.71 / 10.29 |
| Whisper small | <span class="win">2.86 / 4.41</span> | 2.86 / 41.91 | — | 2.86 / 5.15 | 2.86 / 5.15 |
| Whisper medium | <span class="win">2.86 / 2.21</span> | 2.86 / 13.97 | — | 2.86 / 4.41 | 2.86 / 4.41 |
| Whisper large-v3-turbo | 2.86 / 2.21 | 2.86 / 2.21 | — | <span class="win">2.86 / 1.47</span> | 2.86 / 2.21 |
:::

## Test setup [#file-method]

Apple M4 Pro (48 GB), same audio and weights across engines. `transcribe.blood` v0.4.0 CLI binary is **2.33 MB** on Apple Silicon.

| Engine | Version & commit | Notes |
| --- | --- | --- |
| `transcribe.blood` | [v0.4.0 · fe13e85](https://github.com/chocochu/transcribe.blood/tree/fe13e85f10c85d63fd940b57ce1c0414ab4c0e21) | Built with Blood 0.0.28 · `--parity` restores earlier decoder |
| `blood-stt` | [v0.1.0 · 932a5d5](https://github.com/forktheseguys/blood-stt/tree/932a5d53b619edc09993bd147e1174ee33981d34) | Matches v0.1.0 tag |
| `whisper.blood` | [v2 · 9d2bb14](https://github.com/Heman10x-NGU/whisper.blood/tree/9d2bb14a1a004902de43393d4eced2e2a5d3d0c3) | `--chunks` (stock), `--trim` (ACFT), `serve` (paired) |
| `whisper.cpp` | [v1.9.6 · 96ec4d9](https://github.com/ggml-org/whisper.cpp/tree/96ec4d9823e9d0211944172da35f9f29134af990) | `-p 4` (stock long files), `greedy` elsewhere |
| `transcribe.cpp` | [v0.6.0 · fcdf11c](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) | Saved runs reused for Qwen3-ASR & Parakeet Unified |

:::details[Methodology & dataset details]
- **Metrics:** Speed = audio duration ÷ processing time. Live wait = median time from last audio sample to final text. Error rates count edits per 100 reference units (WER words, CER characters, MER mixed units).
- **OS & runs:** macOS 27.3 for most runs; macOS 27.4 for whisperedAudio and the single-pass [Qwen3-ASR / Parakeet Unified runs](https://github.com/chocochu/transcribe.blood/tree/61c7af93035ff644ec8e1b6326242440b68f5d3d) (6 of those compare error rates only; see [Error rate](/benchmarks/compare/?metric=error)).
- **Weights:** English Whisper used stock F16 weights unless marked [ACFT](https://github.com/futo-org/whisper-acft) (trained by FUTO on English FLEURS).
- **Datasets:** [LibriSpeech](:var[LibriSpeech]) · [FLEURS](:var[FLEURS]) · [whisperedAudio](:var[whisperedAudio]) · [Common Voice](:var[Common Voice]) · [MCE](:var[MCE]) · [VoxPopuli](:var[VoxPopuli]) · [AMI](:var[AMI]) · [Earnings22](:var[Earnings22])
- **Full write-up:** [All modes & timing ranges](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#file-speed) · [Reproduce](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#method)
:::

## Trial data [#trials]

[Full comparison](/data/benchmarks.tsv) · [318 file trials](/data/files-0.4.0.tsv) · [150 ACFT trials](/data/files-acft-0.4.0.tsv) · [4,592 whisperedAudio](/data/whisperedAudio-0.4.0.tsv) · [6,291 FLEURS](/data/fleurs-0.4.0.tsv) · [900 TinyASR live](/data/live-0.4.0.tsv) · [41,640 Qwen & Unified](/data/qwen-unified-0.4.0.tsv) · [Recompute](https://github.com/chocochu/transcribe.blood/blob/v0.4.0/bench/results/offline-sprint.md#trial-data)