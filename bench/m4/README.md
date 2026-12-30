# Qwen dictation on the M4 Pro

## Multilingual Qwen3-ASR

**93 ms after key release**, down from 350 ms with transcribe.cpp v0.6.0. Both engines used the same [base Qwen3-ASR 1.7B Q8_0](https://huggingface.co/handy-computer/Qwen3-ASR-1.7B-gguf/blob/0e0a596e3959c3f3f2ab7d443a5b6f0f4a4bba6f/Qwen3-ASR-1.7B-Q8_0.gguf) with automatic language detection. That 73% reduction compares the median time to confirm a complete transcript on 35 short English recordings.

| Live English · `c81a4de` | Blood median / p95 | C++ median / p95 | Blood faster | Word errors, both engines |
| --- | ---: | ---: | ---: | ---: |
| [35 short dictations](../../site/public/benchmarks/share.png) | **93 / 202 ms** | 350 / 1,136 ms | 70/70 | 10/444 (2.25%) |
| 33 new speakers · test-other | **77 / 129 ms** | 354 / 724 ms | 66/66 | 12/452 (2.65%) |
| [18 Earnings22 excerpts](../../site/public/benchmarks/earnings22.png) | **293 / 601 ms** | 1,265 / 2,190 ms | 36/36 | 61/864 (7.06%) |

In the original run, Blood finished first in all **172 paired trials** across **86 English recordings**. Every final transcript and detected language matched the stock offline result. We report the [repeat on short clips and earnings calls](#build-controls) separately.

The recordings had median lengths of 3.6, 4.0 and 22.1 seconds respectively. For short dictation the clock starts at simulated key release, 100 ms after estimated speech end. Starting at speech end gives **193 vs 450 ms** at the median. The other two sets have no speech-end labels, so we started at the last sample.

On the original 18 Earnings22 excerpts, we subtracted Blood’s wait from the C++ wait in each of the 36 pairs. The median saving was **963 ms**. Leaving each of the six calls out in turn, the reduction in median wait ranged from 76.6% to 77.9%. On test-other the range was 76.9% to 79.7% when we left out one speaker at a time.

**First words and final confirmation are different.** On short dictations, the first words appeared 883 ms into the recording in Blood and 904 ms in C++ (medians). By release the last visible preview was already identical to the final text in 50/70 Blood trials and 23/70 C++ trials. We still timed the full confirmation.

We [replayed each distinct audio prefix](../m1/report.py) independently through stock C++. All 4,825 English preview updates matched the reference text and language for those 1,852 prefixes. The engines can display updates at different times. One update arrived after scheduled release and was excluded from the visible-at-release count.

### Where the wait went

These are **averages** over the same trials. The parts add up to the mean wait, subject to rounding. Queue time includes waiting for a running preview. The final pass includes model computation and decoding. The remaining time covers late audio submission and delivery back to the caller.

| Recording and engine | Queue | Final pass | Other | Total |
| --- | ---: | ---: | ---: | ---: |
| Short · Blood | 1.8 ms | 99.2 ms | 3.0 ms | **104.0 ms** |
| Short · C++ | 111.6 ms | 322.6 ms | 3.1 ms | 437.2 ms |
| Test-other · Blood | 1.2 ms | 80.7 ms | 2.1 ms | **84.0 ms** |
| Test-other · C++ | 119.1 ms | 270.0 ms | 2.1 ms | 391.2 ms |
| Earnings22 · Blood | 12.1 ms | 294.0 ms | 2.7 ms | **308.8 ms** |
| Earnings22 · C++ | 398.7 ms | 894.1 ms | 2.9 ms | 1,295.7 ms |

On Earnings22 a preview was running at release in 28/36 Blood trials and all 36 C++ trials. The [stock Qwen implementation](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/src/arch/qwen3_asr/model.cpp#L639-L643) checks cancellation only before inference. Blood can stop an obsolete preview [during decoding](../../native/decoder/decoder.blood) and use earlier predictions for the final pass. The breakdown measures time spent in each stage. It cannot isolate the effect of any single optimization.

### Whole files

With no preview work, the same models and recordings give a smaller speed difference. Speed is total audio duration divided by total recognition time. Both exclude loading weights and reading files.

| Same English audio | Blood speed | C++ speed | Blood median per file | C++ median per file |
| --- | ---: | ---: | ---: | ---: |
| 35 short dictations | **21.2×** | 17.9× | 183 ms | 219 ms |
| 33 new speakers · test-other | **20.5×** | 16.6× | 192 ms | 247 ms |
| 18 Earnings22 excerpts | **27.9×** | 24.2× | 720 ms | 820 ms |

### How we timed it

We sent 20 ms frames at speaking speed to the [same client](../m1/main.blood), with one warm model in memory. Both backends used Metal on a 48 GB M4 Pro running macOS 27.3 on AC power. A preview was due every 400 ms. The worker skipped superseded requests while busy. We sent new audio at simulated key release, so an exact cached final was never available. The timer starts when that frame is due and stops when the caller receives final text. It includes any late submission, queueing, inference and delivery. We left voice detection, GPU probes, the microphone and text insertion out of this test.

[Stock v0.6.0](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) provides whole-audio Qwen inference. Our [adapter](../reference/backend.blood) calls it on the audio so far for previews, then on all the audio for the final. Blood [verifies guesses from its last preview](#verified-preview-tokens) against the full recording. To measure file transcription separately we also gave each library the entire recording up front through the [same C client](../swap/latency.c).

Each pass used three untimed warmups. Short dictation uses the [existing warmup schedule](../m1/replay.py). The other sets use the first, last and middle recordings in the original order. C++ ran first in pass 1. We reversed both the engine and clip order in pass 2. The [paired trials](qwen-live.tsv) count each recording twice for speed and once for errors. We compare unrounded medians and use nearest-rank p95. Each final must match stock offline text and language exactly. Agreement between engines still allows errors against a human reference.

As a check, we removed both passes of every clip used for warmup. Median wait fell by 73.4% on the remaining 32 short dictations, 77.5% on 30 test-other clips and 77.3% on 15 Earnings22 excerpts. The tables above include all recordings.

### Recordings

- `short` uses every [English dictation clip](../phase0/clips.tsv) in the evaluation split of LibriSpeech test-clean, one per speaker. We used these clips during tuning. Only this group has an estimated speech endpoint. Add 100 ms for the simulated delay between speech end and release. The word counts use the [original scorer](../phase0/score.py).
- `other` uses a full 2–9 second recording from each of 33 different LibriSpeech test-other speakers. None of these speakers appear in the short set.
- `calls` uses 18 English [Earnings22](../swap/accuracy.py) excerpts across six calls, one per call in each of the 12–18, 18–24 and 24–30 second bands. Upper bounds are exclusive. For both this and test-other we selected the lowest SHA-256 of the clip ID per group before decoding, shuffled with seed 1441 and used the English Whisper normalizer for word error.
- `fleurs` checks all eight [language identification samples](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/samples/README.md#language-id-clips-fleurs) bundled with transcribe.cpp. Both engines identified Chinese, English, French, German, Indonesian, Japanese, Russian and Spanish correctly and returned identical text in 16/16 pairs. Median wait was 131 ms in Blood and 717 ms in C++. The upstream selection required another language classifier to get each clip right. With one recording per language, this is a compatibility check only.

For the three untrimmed sets we simulate release at the last sample. Real speech may end earlier. These are single-user replays of recorded speech on one Mac. A cold launch, automatic endpoint detection or a different preview cadence can change the wait.

### Build controls

The original Blood replay client used the [release candidate](../results/README.md#tested-package) at `c81a4de` and targeted macOS 15. The stock C++ adapter came from an earlier revision of this project, `22dbd1c`, and targeted macOS 27.3 (SHA-256 `d2c08e309783070a22d9d9faaeb01426f25945d521b339832c965988f36d0312`). Both binaries matched independent rebuilds byte for byte and used the same 400 ms preview schedule.

We built **both replay clients from `7f7a479` for macOS 27.3** and repeated the live test on the same 35 short English recordings and 18 Earnings22 excerpts. We kept the weights, warmups and run orders fixed. Both runs used unmodified transcribe.cpp v0.6.0 at `fcdf11c`.

| Live repeat · `7f7a479` | Blood median / p95 | C++ median / p95 | Median wait reduction | Blood faster |
| --- | ---: | ---: | ---: | ---: |
| 35 short dictations | **75 / 147 ms** | 323 / 797 ms | 76.8% | 70/70 |
| 18 Earnings22 excerpts | **282 / 437 ms** | 1,200 / 2,254 ms | 76.5% | 36/36 |

Blood finished first in all **106 repeat pairs**. Every final transcript and language ID matched the original run. On Earnings22, the median saving per pair was **922 ms** in the repeat.

Stock C++ independently reproduced the text and language of all 3,644 preview updates on 1,509 distinct audio prefixes. Three updates arrived after scheduled release. We excluded them when counting previews visible at release.

With the same recordings supplied as whole files, Blood processed short dictations at **17.3× real time** versus 14.4× for C++. On Earnings22 it reached **24.9×** versus 22.4×. Both comparisons used the same C client with a Blood library targeting macOS 15 or the stock C++ library.

In the [Qwen3-ASR TSV](qwen-live.tsv), filter `blood_commit` to `c81a4de` for the original run or `7f7a479` for the repeat. Select `short` in `dataset` for dictation or `calls` for Earnings22. The original run also includes `other` for test-other and `fleurs` for the language check. The headline uses only `c81a4de` and `short`.

### Repeat the comparison

From the project root, use Blood 0.0.26, Apple Clang, Git, Ninja, FFmpeg and `uv`. Save the linked Q8_0 file as `.m2/base17.gguf` or pass `--base`. The [runner](qwen_live.py) verifies the model digest, fetches only the selected dataset's sources, and writes plans, logs, binary hashes and a paired TSV into a new local folder. Audio and weights stay out of Git. Run one GPU job at a time.

```sh
set -eu
export PATH="$HOME/.blood/bin:$PATH"
bash bench/m1/build.sh
out=$(mktemp -d "$PWD/.m1/qwen.XXXXXXXX")
mkdir "$out/native" "$out/stock"
export MACOSX_DEPLOYMENT_TARGET="$(sw_vers -productVersion)"
blood --frozen build reference.play.main --release -o "$out/stock/replay"
blood --frozen build nativebench.main --release -o "$out/native/replay"
MACOSX_DEPLOYMENT_TARGET=15.0 bash abi/build.sh "$out/native/libtranscribe.dylib"
ln -s libtranscribe.dylib "$out/native/libtranscribe.0.6.dylib"
for split in short other calls fleurs; do
  uv run --python 3.13 --script bench/m4/qwen_live.py "$split" "$out/$split" \
    --native "$out/native" --stock "$out/stock" --verify-previews
  python3 -B bench/results/summary.py "$out/$split/paired.tsv"
done
```

To check the saved tables without recordings, weights or a GPU, run `python3 -B bench/results/summary.py`. Compare `blood_ms` with `stock_ms` for live confirmation after release and `blood_file_ms` with `stock_file_ms` for whole-file processing. `*_first_ms` starts at recording onset and ends at the first nonempty preview before release. `*_unchanged` means the last preview visible by the scheduled release already showed the entire final text. A blank first-preview time means no text appeared by then.

## Koelony HK development tests

Our primary test is **time from estimated speech end to final text** on 69 short Cantonese–English recordings from 43 speakers. Each replay feeds 20 ms frames and submits the last samples 100 ms after the estimated endpoint. The target is a median below 200 ms, leaving 100 ms after scheduled release. It includes any late submission, waiting for preview work to stop, inference and delivery to the caller. The [endpoint and score definitions](../phase0/README.md) are fixed across engines.

The following development results use Koelony Cantonese HK 1.7B v2.1 Q8_0 with a Cantonese hint unless stated otherwise. The checkpoint stays loaded. The [packaged build measurements](../results/README.md#dictation) are separate from the source comparison below. See [M2](../m2/README.md) and [M3](../m3/README.md) for the original native timings.

## Longer recordings

On 12–30 seconds of Cantonese speech, the median wait after release fell **from 893 to 325 ms**. All 24 recordings finished faster in both run orders. On the 69 Common Voice recordings, the median from estimated speech end fell from 187 to 177 ms. For the 18 longer ones, 16 of 36 trials finished under 200 ms, up from 10. Their median was still 5 ms above target.

| Recordings | Clock starts at | Before median / p95, ms | After median / p95, ms | Faster trials |
|---|---|---:|---:|---:|
| 51 Common Voice, under 5 s | Estimated speech end | 180 / 236 | 171 / 220 | 80/102 |
| 18 Common Voice, 5–8.6 s | Estimated speech end | 212 / 252 | 205 / 230 | 28/36 |
| 48 mixed Cantonese–English, 4–19 s | Release | 148 / 322 | 134 / 224 | 80/96 |
| 24 WenetSpeech-Yue, 12–30 s | Release | 893 / 1,506 | 325 / 553 | 48/48 |

The [paired trials](preview-latency.tsv) compare `43459de` (A) with the preview and matrix changes below (B). We ran each clip twice per build, reversing both build and clip order within blocks. Each block started with three offline warm-ups. The [replay](../m1/main.blood) submitted a nonempty final frame with GPU timing disabled. The file records milliseconds from scheduled release. Add 100 ms only for Common Voice. The other two sets have no marked endpoint. We sampled across durations from [MCE](mce-fresh.tsv) and [WenetSpeech-Yue Long](../swap/accuracy.py), excluding the recordings used for tuning.

We [decoded each distinct audio prefix](../m1/report.py) independently with transcribe.cpp `fcdf11c` (3,288 prefixes including full recordings). All 9,858 partial results and 564 final transcripts matched the reference text and language for the same audio.

On WenetSpeech-Yue the faster decoder displayed more partial results (1,811 to 2,155) and made more [revisions](../m1/README.md) between updates (431 to 517). About 24.5% of updates rewrote earlier text in both builds.

## Verified preview tokens

The [worker](../../src/worker.blood) can reuse a successful Qwen preview when it covers every submitted sample in this recording. This includes a preview still running at release or already read by the app. The final gets a new revision and release timestamps. If more audio arrives, the preview is incomplete, or it fails after release, the worker [decodes the full recording again](../../src/session_tests.blood).

We checked both release APIs on 13 recordings after reading a matching preview. All 26 finals needed zero new GPU submissions. Adding one sample triggered a fresh decode in all 13 checks. The paced trials above always submitted new samples at release.

The [decoder](../../native/decoder/decoder.blood) keeps the entire valid preview as a list of guesses. It scores the first 31 alongside the prompt and predicts one extra token. It accepts each guess only if the full recording predicts it. At the first disagreement it keeps the model’s correction and discards later predictions that depended on the rejected guess.

After a correction, a single matching token can identify the next position within one token of its expected index. A larger shift requires two consecutive matches. A distant repeat only advances the cursor beyond the current output if the extra prediction also agrees. Each continuation checks up to 15 more guesses. An end token, an invalid ID or the output budget ends the proposal.

The [encoder](../../native/encoder/encoder.blood) recomputes normalized mel features and reuses projected chunks only through the last identical prefix, comparing every band bit for bit. Attention sees the full recording. The decoder can reuse one eight-token tile **before** the audio, from the same loaded model with the same leading text. No audio-dependent decoder state carries over. A new utterance starts fresh.

For 17–512 rows, the [Metal matrix kernels](../../native/metal/kernels/matmul.metal) pack Q8_0 projection inputs into half-precision tiles. [Proposed tokens](../../native/metal/kernels/decoder.metal) keep the same floating-point operations and reduction order as one-at-a-time decoding. This matters when two next-token scores are close.

These kernels also run during file transcription. We checked 8,505 recordings with Koelony and repeated 1,445 with base Qwen 1.7B in automatic language mode. All 9,950 results matched the [saved C++ runs](../results/accuracy.md) on text, language, sample count and status. Both engines flagged the same four partial results for repetition.

The [frozen checks](../m2/verify.py) compare [normal, matching and deliberately stale decodes](../native/trace.blood) with stock Metal. The [draft verifier](../native/drafts.blood) checks every next-token score against one-token decoding through EOS. It tests a real preview and nine synthetic drafts, including insertions, deletions, repeated phrases, truncation and invalid IDs. Use any mono 16 kHz WAV that produces at least 40 tokens including EOS. The example uses a 67-token recording from the [256-recording MCE test](../swap/README.md#measure-accuracy-on-public-data).

```sh
mkdir -p .native/bin
blood --frozen build nativebench.drafts.main --release -o .native/bin/drafts
.native/bin/drafts .phase0/models/hk17.gguf yue .m4/holdout/mce-11697.wav
```

## When to refresh a preview

**Qwen schedules partial results every 400 ms in live mode.** The session measures audio samples. If a decode crosses a boundary, the next nonempty feed after completion requests a fresh preview of all available samples. Release always takes priority. Offline and Unified sessions keep their own schedules.

We rotated seven builds across seven groups of recordings balanced by duration. Each build saw the same audio in the same order within each group. All **483 full-audio finals** matched the frozen greedy tokens and text. This experiment used the first M4 build with a 16-token verification limit.

The control kept the original one-second timer. Other fixed schedules retried an overdue preview on the next feed after the worker became free. The adaptive schedule looked for falling energy, waited at least 240 ms between requests and refreshed after 600 ms even if the energy stayed level.

| Schedule | Speech end p50 / p95, ms | Release p50, ms | Under 200 ms | First preview p50, ms | GPU ms/s |
|---|---:|---:|---:|---:|---:|
| Control | 239 / 406 | 139 | 8 | 1,104 | 145 |
| 1,000 ms | 234 / 368 | 134 | 8 | 1,102 | 141 |
| 600 ms | 234 / 371 | 134 | 15 | 727 | 218 |
| 400 ms | 218 / 388 | 118 | 21 | 505 | 271 |
| Adaptive | 213 / 370 | 113 | 25 | 704 | 275 |

GPU time sums all measured work, including cancelled previews and final recognition, divided by the total audio duration. First preview starts at recording onset. A revision counts when it takes back at least one displayed unit, excluding plain extensions.

| Schedule | Draft tokens accepted / offered at release | Cancelled previews | Revisions / preview transitions | Recordings revised at release |
|---|---:|---:|---:|---:|
| Control | 606 / 716 | 14 | 61 / 166 | 24 |
| 1,000 ms | 621 / 719 | 13 | 61 / 166 | 24 |
| 600 ms | 696 / 787 | 19 | 150 / 335 | 21 |
| 400 ms | 735 / 824 | 17 | 210 / 537 | 20 |
| Adaptive | 742 / 814 | 25 | 208 / 515 | 20 |

Adaptive won 40 of the 69 paired comparisons with 400 ms. Its median paired advantage was 3.9 ms. Resampling the 43 speakers as groups gave a central 95% range from 3.3 ms slower to 9.4 ms faster across 1,999 resamples. The 400 ms timer showed the first preview about 200 ms earlier and cancelled eight fewer previews.

**How soon did the beginning settle?** On the 400 ms schedule, 56 of 69 first previews started with a different unit from the final transcript. The same phrase, “我哋嘅”, appeared first on 37 recordings. The first two [scoring units that survived every revision](../m1/README.md) appeared at a median of 1,344 ms with the 400 ms timer, 1,344 ms at 600 ms, 1,504 ms with the adaptive schedule and 2,124 ms at 1,000 ms. An app should keep early text replaceable.

## Can a pause predict the final text?

The two remaining builds started a candidate after at least 80 ms of voiced audio followed by 40 ms of quiet. Speech resuming invalidated it. Neither used the annotated speech endpoint. Both kept the one-second preview timer and withheld final results until release.

1. **Require all audio.** Speech resumed after 156 of 206 triggers. No completed candidate covered all the submitted samples. The full recording took 233 ms median and 390 ms p95 from speech end, with 174 GPU ms/s.
2. **Measure the risk of skipping the tail.** Letting a pending candidate finish before running the full decode raised measured latency to 262 / 556 ms and cost 184 GPU ms/s. Using the candidates directly would have given an estimated 220 / 398 ms. Four of 42 candidates that survived the speech check differed from the full result. Omitting 80 ms changed “幾多日annual leave” to “幾多人annual leave”. Omitting 60 ms changed the English word “team” to “添”.

We also replayed 60 stress cases based on 12 recordings, half ending in English and half in a Cantonese particle. We lowered the last 550 ms by 12 or 30 dB, inserted a 360 or 900 ms pause, or lowered the speech after a 500 ms pause by 24 dB. The detector caught 35 of 36 restarts. The missed restart would have dropped 1.96 seconds of audio, including the 500 ms pause and “咗三位阿sir”. Nine of 47 candidate texts changed. Using them would have raised mixed-unit errors from 42 to 48 over 695 units.

On the [48 untrimmed recordings](#check-mixed-speech-from-another-source), four of 20 candidates changed. One omitted a phrase after “希望”. All 108 full-audio results across both extra sets matched independent offline inference. The engine keeps early text provisional.

## Verification cost

[Koelony's RTX 3080 Ti study](https://koelony.com/blog/zh-hk/qwen3-asr-cuda-engine-rtx-3080-ti/) prompted a separate measurement on the M4 Pro. **The ninth token position raised median wall time by 5.57 ms.** The [Q8_0 kernel](../../native/metal/kernels/decoder.metal) processes eight positions together. The earlier decoder used one tile after a correction. Keeping longer previews makes a second tile useful. Including the extra prediction, the output head now processes up to four tiles initially and two in subsequent passes.

| Positions scored | 1 | 4 | 8 | 9 | 12 | 16 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Wall time, ms | 10.85 | 13.39 | 14.12 | 19.69 | 20.89 | 22.61 |
| GPU time, ms | 10.60 | 13.18 | 13.88 | 19.22 | 20.60 | 22.37 |

We used 24 mixed recordings with at least 17 frozen tokens. Each pass started at the end of the same cached prompt (63–131 positions). The timer covered writing token IDs, the [decoder forward pass](../../native/decoder/decoder.blood) and reading predictions. One position uses one GPU submission. Longer passes submit two layers at a time so a cancellation can stop the work early. The encoder, prompt processing and cost of producing guesses are excluded.

We tested every width from 1 to 16. Before timing, all 495,919,104 next-token scores per run matched serial decoding bit for bit. During timing we checked the winning IDs on every pass. We reversed the prompt order for the second run. The table shows the median of [48 measurements per width](../results/verification.tsv), each the median of six passes alternating between descending and ascending widths. These perfect guesses isolate the cost of verification. Real gains depend on how many guesses survive.

## Alternative draft models

The [first DFlash draft](https://huggingface.co/wilsonzheng0327/Qwen3-ASR-1.7B-dflash/tree/d62bd4051e68282e02f93de774036a35f22f1373) can propose 48,000 token IDs. It could never propose 37 of the 945 nonterminal tokens generated on the 69 mixed clips. Excluding the first token, which the target supplies anyway, leaves 34 missing occurrences across 25 clips. The target can still produce them, but a run of correct guesses must stop there.

[DFlash2](https://huggingface.co/wilsonzheng0327/Qwen3-ASR-1.7B-dflash2/tree/48feea20feb316503647965edab257d572dadc71) covers all 151,936 IDs. We tried three guesses per round in a separate Blood 0.0.25 prototype with an FP16 draft. After warm-up, each recording ran twice per mode in alternating order. The clock covered recognition from in-memory audio, including draft work. It excluded model loading and the endpoint delay.

| Offline set | Serial p50 / p95, ms | With draft p50 / p95, ms | Faster clips | Output tokens per round |
|---|---:|---:|---:|---:|
| Mixed evaluation | 226 / 392 | 197 / 332 | 60/69 | 2.76 |
| Second corpus | 314 / 527 | 255 / 470 | 42/48 | 2.51 |

Both modes returned identical token IDs, text and language. These gains apply to the older decoder. To justify shipping another model, it would need to improve the current decoder on the same recordings, including memory and startup costs. Live transcription already supplies draft tokens from the most recent partial result.

## Five-bit weights

We converted [Koelony HK v2.1](https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK/tree/99c1fa08f95e12ccf74a44de8cd973af795327be) with the upstream Qwen3-ASR converter and quantized it three ways. All 709 Q8_0 tensor payloads matched the reference GGUF. This experiment used **stock Metal** and the original one-second preview interval. Times are measured from estimated speech end on the same 69 recordings.

| Weights | Offline p50 / p95, ms | With previews p50 / p95, ms | Mixed errors / 886 | English words kept / 102 | Switches kept / 148 |
|---|---:|---:|---:|---:|---:|
| Q8_0 | 340 / 508 | 349 / 682 | 43 | 86 | 120 |
| Q5_0 | 302 / 445 | 320 / 552 | 48 | 83 | 110 |
| Q5_K_M | 319 / 468 | 310 / 510 | 63 | 76 | 103 |

Both five-bit variants were faster here. Both lost English words and language switches. On the second corpus the error counts also rose, from 55/806 to 60/806 and 64/806 respectively. The native release keeps Q8_0.

## Check mixed speech from another source

The [second corpus](https://huggingface.co/datasets/AlienKevin/mixed_cantonese_and_english_speech) contributes 48 untrimmed recordings. [The manifest](mce.tsv) pins row numbers and hashes over transcript plus 16 kHz audio. These files have no labeled speech endpoint. Use only release-to-text time for this set.

Build both clients using the [reference](../m1/README.md#reproduce) and [native](../m2/README.md) instructions. From the repository root, choose a fresh output path.

```sh
uv run --no-project --python 3.13 python bench/m4/holdout.py .m4/mixed-01 --live
```

The [runner](holdout.py) checks both engines offline with Cantonese and automatic language selection. With `--live`, it also replays the Cantonese cases in real time, compares every final with its offline result and independently verifies the native previews. The first run downloads the selected public recordings. Later runs check the local hashes.

For the [additional 256 recordings](../results/accuracy.md#cantonese-and-english-together), use the [public test runner](../swap/README.md#measure-accuracy-on-public-data). Its [manifest](mce-fresh.tsv) excludes all 24 sampling windows used to select the original 48.
