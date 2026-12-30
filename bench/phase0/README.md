# Short dictation on an M4 Pro

These Phase 0 measurements use the original C++ engine through its Python bindings.

**Qwen HK 1.7B took 327–338 ms at the median and 492–499 ms at p95** from the estimated end of speech to final text. After the simulated 100 ms release delay, the remaining wait was 227–238 ms at the median. All models ran with Q8_0 weights on Metal, with 48 GB of unified memory.

The timing columns show **run 1 / run 2** in milliseconds. Each run reloaded the models and warmed up before measurement. All 3,251 paired trials, including 609 paced trials, returned identical text and recognition statuses across runs.

### Cantonese and English in one utterance

| Model and hint | Median | p95 | Mixed errors | English words kept | Switches kept |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Qwen HK 1.7B v2.1](https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK-GGUF) · Cantonese | 338 / 327 | 492 / 499 | 43/886 (4.85%) | 86/102 | 120/148 |
| Qwen HK 1.7B · automatic | 365 / 363 | 497 / 548 | 43/886 (4.85%) | 86/102 | 120/148 |
| [Qwen HK 0.6B](https://huggingface.co/koelony/Qwen3-ASR-0.6B-Cantonese-HK-GGUF) · Cantonese | 232 / 242 | 323 / 309 | 61/886 (6.88%) | 80/102 | 104/148 |

- **Keep 1.7B with the Cantonese hint** (`yue`) as the reference. Automatic mode returned identical text on all 69 mixed clips. The hint saved 26–36 ms at the median. The smaller model was faster on every clip but made 18 more errors, including `GitHub` → `Gitter`.
- **Short phrases need special attention.** Below three seconds, 1.7B kept 16/24 English words. Across the full set it preserved 48/49 occurrences of 喺、咗、嘅、唔 and 18/20 selected names or technical terms. Six misses were `hea`. The two missed names were `Edan` → `Eden` and the spacing change `Deep Speech` → `DeepSpeech`.
- The scorer found no empty mixed transcripts, deleted endings or inserted repetitions. With the original trailing audio, four normalized 1.7B transcripts changed and the error count rose to 47.

The mixed recordings span 1.80–8.52 seconds. As separate duration checks, 1.7B took 224 / 218 ms at the median for nine short Cantonese replies and 643 / 655 ms for seven longer cases (9.28–11.92 seconds). The longer cases join two recordings from the same speaker with 200 ms of added silence.

### English only

[Parakeet Unified EN 0.6B](https://github.com/handy-computer/transcribe.cpp/blob/v0.6.0/docs/models/parakeet-unified-en-0.6b.md) is the reference for English dictation and buffered streaming on 35 recordings from 35 speakers.

| Model and mode | Median | p95 | Word errors |
| --- | ---: | ---: | ---: |
| Qwen HK 1.7B · English | 347 / 316 | 567 / 576 | 9/444 (2.03%) |
| Qwen HK 1.7B · automatic | 356 / 362 | 575 / 605 | 8/444 (1.80%) |
| Qwen HK 0.6B · English | 234 / 226 | 364 / 390 | 10/444 (2.25%) |
| Unified · offline | 171 / 172 | 209 / 205 | 7/444 (1.58%) |
| Unified · 160 ms | 151 / 150 | 209 / 196 | 14/444 (3.15%) |
| Unified · 320 ms | 154 / 153 | 207 / 203 | 10/444 (2.25%) |

For final text alone, Unified offline had the fewest errors. Streaming at 320 ms saved 17–19 ms at the median and produced the first partial text about 1.31 s from recording start. Both streaming modes only appended text. Finalization added text on 7/35 clips at 160 ms and 17/35 at 320 ms.

**A stable preview can still differ from offline text.** In both runs, the 320 ms stream and offline result differed on 29/35 clips. Six differed after scoring normalization, including `Edison` offline versus `Addison` streamed. Fourteen offline transcripts ended in a period, question mark or exclamation mark, compared with zero streamed. The English references lack punctuation, so these counts only describe formatting.

**Streaming uses more compute during speech.** Median GPU command time per clip was 46 / 45 ms offline, 1,072 / 996 ms at 160 ms and 562 / 585 ms at 320 ms. Median process CPU energy in the stock runs was 126 / 126, 958 / 889 and 612 / 556 mJ respectively. The GPU diagnostic pass had occasional stalls over a second. Only uninstrumented runs supply the latency tables.

Qwen 1.7B labeled 16/35 English clips as Cantonese in automatic mode despite returning English text. In a separate unpaced check, using the Cantonese hint on the English clips also gave nine word errors.

### What to optimize

**Start with Qwen prompt processing and single-token decoding.** On mixed speech, those stages together used 77–79% of post-release time. In separate unpaced profiles, the median prompt had 70 positions and the median utterance took 13 serial steps. Across 945 steps, the two runs averaged 9.21 and 9.29 ms per step, accounting for 58–61% of total API time. These are whole-step timings. The [native decoder benchmark](../m2/README.md#matrix-and-decoder-timings) measures individual matrix products separately. For Unified offline, the encoder dominated at 69–72% of post-release time.

A first end-to-end target is **300 ms median and 450 ms p95**. Compare with C++ on the same Mac, audio, weights and language setting. Match the seven reference token sequences, preserve at least 86/102 English words and keep mixed errors at or below 43. Matching the smaller model’s speed with 1.7B accuracy is the longer-term goal.

**Check for speech before accepting text.** Raw 1.7B returned text for all three digital silences, all three synthetic noise clips and five of six recording tails. One second of silence yielded `我哋嘅生活`. The 0.6B model returned text on all 12 and triggered its repetition guard on six seconds of silence.

[Silero VAD](https://huggingface.co/handy-computer/silero-vad-v6.2-gguf) passed all 139 speech clips and rejected 11/12 controls. The one it passed, [`room-cv_01169`](reference.tsv#L288-L289), contains a second voice speaking Cantonese after the main speaker finishes. We kept the original recording and counts. Treat the recording tails separately from the six synthetic controls. Silero also helped estimate speech endings, so we [checked it on independent speech](../results/accuracy.md#silence-and-short-replies).

## Reproduce Phase 0

Use an Apple Silicon Mac with Metal, Apple Clang, Git, `uv`, Ninja, FFmpeg and about 5 GB of free space. The reference used macOS 27.3, Apple Clang 21, Python 3.13.18, Ninja 1.13.2 and FFmpeg 9.1.

```sh
bash bench/phase0/setup.sh
bash bench/phase0/replay.sh
```

Setup builds [transcribe.cpp v0.6.0](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) in Release mode with embedded Metal shaders, then verifies [downloads](sources.txt) and [PCM checksums](clips.tsv). Replay takes about an hour and writes `.phase0/run-*/results.csv`, per-trial JSONL and tensor dumps. It never opens a microphone. To run just the fast checks, use `uv run --no-project --python 3.13 python bench/phase0/test_phase0.py`.

### What the clock measures

- Use the `live` rows for latency. The model stays loaded. Each buffering setting has a separate session and three warm-ups. Trials run one at a time in a seeded shuffle.
- Replay uses 16 kHz mono audio and 20 ms frames. Offline inference starts at the simulated release. Unified streaming uses 5.6 seconds of left context, then 80 + 80 or 160 + 160 ms of chunk and right context.
- `end_to_text_ms` includes the 100 ms release delay, queued input, finalization and the Python binding returning text. `ready_ms` omits only the release delay. Model loading, automatic endpoint detection, speech filtering and text insertion are excluded. Nearest-rank p95 is the fourth slowest mixed clip and second slowest English clip.
- Three unpaced repetitions, untrimmed audio, Qwen profiling and Metal diagnostics run separately. GPU time merges overlapping compute command intervals. The [process counter](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/kern/task.c#L6387-L6443) measures CPU energy only, including replay overhead.

### Inputs and scoring

The [Common Voice 16.1 Cantonese subset](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2) contains 17,400 WAVs. Its [pinned transcript list](sources.txt) covers 16,182 of them. Just 87 transcripts from 51 speakers contain both Han characters and at least two consecutive Latin letters, including loanwords. We took all 87 for the mixed-language study, plus 12 short Cantonese replies. For English we took one recording per speaker from the 2,620 files in [LibriSpeech test-clean](https://www.openslr.org/12/). Both collections contain read speech. Model training overlap is unknown.

We split by speaker. The **104 dictation clips** are the 69 mixed recordings from 43 evaluation speakers and 35 English recordings. We report the nine evaluation replies separately. To measure time from the last spoken word, we checked speech endings against spectrograms before recognition and trimmed or padded the audio to simulate key release 100 ms later. The [full-file tests](../swap/README.md#time-the-full-common-voice-and-librispeech-sets) use the same recordings at their original lengths alongside the rest of both collections. Controls include 1, 3 and 6 seconds of silence and seeded noise plus six one-second recording tails.

[Scoring](score.py) applies NFKC and case folding and ignores punctuation except internal apostrophes. Mixed error rate counts edits per reference unit, treating each Han character, English word or digit run as one unit. Traditional and Simplified characters stay distinct. A switch counts as preserved if its two neighboring units match in adjacent positions.

### Correctness reference

[302 recorded 1.7B outputs](reference.tsv) include both language settings, controls and run 1 release timings. [Seven trace cases](golden.jsonl) freeze input hashes, prompts, greedy token IDs through EOS, text and 13 intermediate tensors per case. A [separate build](trace.cmake) exposes token IDs. Replay checks token parity with and without tensor capture, audio embedding placement, the first logit argmax and stock transcripts. Exact tensor hashes describe this Mac and build. Compare the float arrays when changing kernels or hardware.

The Common Voice subset is CC0 1.0, curated by hon9kon9ize from the work of Ardila et al., [*Common Voice*](https://aclanthology.org/2020.lrec-1.520/) (LREC 2020). [LibriSpeech](https://www.openslr.org/12/) © 2014 Vassil Panayotov, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), is described by Panayotov, Chen, Povey and Khudanpur (ICASSP 2015). This benchmark selects transcripts, resamples audio and changes trailing silence. We keep weights and benchmark audio outside Git except for the [two MP3 excerpts on the site](../../site/public/voices).
