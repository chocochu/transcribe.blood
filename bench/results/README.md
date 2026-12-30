# Dictation and transcription on the M4 Pro

**Dictation** measures the wait for a final transcript after speech ends or you release the key. **File transcription** measures how fast an engine processes a complete recording. [Recompute the results](#reproduce) from the saved timings or see the [earlier package](#earlier-package) for historical diagnostics.

For **multilingual Qwen3-ASR 1.7B with language detection**, see the [English dictation and full-file comparison](../m4/README.md#multilingual-qwen3-asr). The Qwen rows below use the separate Koelony HK checkpoint.

We compared the [release candidate](#tested-package) at `c81a4de` with [transcribe.cpp v0.6.0](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) on one 48 GB M4 Pro running macOS 27.3 on AC power. Both engines used Metal, the same resident Q8_0 weights and identical 16 kHz audio, one request at a time, with voice activity detection off.

For dictation, Qwen3-ASR 1.7B (Koelony Cantonese HK v2.1, `yue`) heard 69 Cantonese–English Common Voice clips from 43 speakers. Parakeet Unified EN 0.6B (`en`) heard 35 English LibriSpeech clips from 35 speakers. Each clip was under nine seconds. We used these recordings during tuning. The [public accuracy tests](#public-accuracy) include all 104 at their original lengths.

**Both engines returned identical final transcripts** in live, offline and file transcription on these clips. Each made 43 errors in 886 [mixed units](../phase0/README.md#cantonese-and-english-in-one-utterance) for Qwen (4.85%) and 7 errors in 444 words for Unified (1.58%). We scored each recording once.

## Dictation

The [replay client](../m1/main.blood) sends 20 ms frames in real time. It simulates a finger lift **100 ms after estimated speech end** and includes new audio in the last frame. The timer stops when the caller receives the final transcript. It includes queueing and excludes microphone hardware, automatic endpoint detection and text insertion.

In live transcription (`.Live`), the engine works during speech and can display partial results. On release, Blood verifies Qwen’s draft tokens against the whole recording. Unified makes a fresh pass. `.Offline` defers recognition until release. Unified’s `.Stream` keeps the streaming final.

From **scheduled release to the final transcript**, Qwen live took **79 / 137 ms** in Blood and 234 / 505 ms in C++ (median / p95). Unified took **57 / 100 ms** in Blood and 60 / 103 ms in C++. The table adds the 100 ms finger lift to show the wait from speech end.

| [Mode](rc-live.tsv) | Blood median / p95 from speech end | C++ median / p95 from speech end | Blood faster | GPU ms per audio second, Blood / C++ |
| --- | ---: | ---: | ---: | ---: |
| Qwen · live | **179 / 237 ms** | 334 / 605 ms | 136/138 | 204 / 388 |
| Unified · live | **157 / 200 ms** | 160 / 203 ms | 90/140 | 179 / 195 |
| Qwen · offline | 288 / 453 ms | 326 / 493 ms | 124/138 | 42 / 51 |
| Unified · offline | 177 / 219 ms | 170 / 208 ms | 48/140 | 8.5 / 10.5 |
| Unified · streaming | 138 / 163 ms | 151 / 204 ms | 118/140 | 180 / 196 |

Each Qwen clip ran twice, once in each engine order. Each Unified clip ran four times. The p95 is the time by which 95% of trials finished.

- **Qwen live** saved a median 154.9 ms per pair. Blood finished under 200 ms from speech end on 102/138 trials, including 91/102 shorter than five seconds and 11/36 at least five seconds long. Resampling the 43 speakers as groups gave a 95% range of 171–186 ms for the median (1,999 draws, seed 1441).
- **Unified live** saved a median 4.6 ms per pair. The saving fell from 7.6 ms in the first two passes to 1.3 ms in the repeat. **Unified offline took 6.7 ms longer per pair in Blood.**
- **Unified streaming** changed 29 of 35 transcripts compared with the full pass. Six differences survived normalization. The streaming final made 10 word errors in 444 words, up from 7.

The GPU column divides total active GPU time by total audio duration in separate instrumented replays. This includes partial results, cancelled work and final recognition. GPU work overlaps speech and the wait after release.

All 1,464 measured final transcripts and detected languages matched their mode-specific references. This count includes nine additional Cantonese controls. Independent stock inference on the same audio prefixes matched every displayed partial result (4,990 Blood and 4,931 C++).

## Transcription

The [C client](../swap/latency.c) starts the clock when it submits a complete recording from memory and stops it when it retrieves the transcript. Timings exclude model loading, file I/O, audio conversion, scoring and printing. Speed is total audio duration divided by total recognition time.

### Full recordings

We timed **20,020 original-length recordings** (26.16 hours of audio). Each pass used a fresh resident client per engine and three untimed warmups per client. We ran C++ first on a shuffled order (seed 1441), then reversed both the library order and the recording order. LibriSpeech ran for two rounds, one before Common Voice and one after it.

| [Full collections](rc-full.tsv) | Files | Blood speed | C++ speed | Blood median / p95 | C++ median / p95 | Blood faster |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen · Common Voice 16.1 Cantonese subset | 17,400 | 28.2× | 22.9× | 138 / 269 ms | 173 / 318 ms | 34,682/34,800 |
| Unified · LibriSpeech test-clean | 2,620 | 121.1× | 117.3× | 49 / 132 ms | 54 / 126 ms | 7,369/10,480 |

**Qwen used 18.6% less recognition time.** For 20.76 hours of Cantonese audio, the timed calls totaled 44 min 14 s in Blood and 54 min 21 s in C++ on average per pass. Blood was faster on 17,282 of 17,400 files in both orders. All 1,218 files without labels count toward speed. See [public accuracy](#public-accuracy) for scoring.

### LibriSpeech test-clean

Blood ran at 121.2× and 121.1× across the two rounds. C++ ran at 117.4× and 117.3×. The table pools all four passes.

**C++ was faster on recordings of nine seconds or more.** On the 1,903 files under nine seconds, Blood ran at 109.0× and C++ at 99.6×. On the 717 longer files, Blood ran at 134.6× and C++ at 139.7×. This split is exploratory. We chose the cutoff after inspecting the initial accuracy run.

Two additional passes are outside the balanced comparison. The initial C++-first accuracy run measured 104.6× for Blood and 119.8× for C++ (186.008 and 162.364 seconds for 19,452.481 seconds of audio). A reverse pass switched to battery power during the run (118.5× and 99.9×). We repeated that pass on AC power. All runs returned the same transcripts.

### Short recordings

Each of the 104 tuning clips ran four times, twice in each order. These recordings end at simulated key release.

| [Short files](rc-api.tsv) | Blood speed | C++ speed | Blood median / p95 | C++ median / p95 | Blood faster | Median GPU ms, Blood / C++ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen | **23.8×** | 20.0× | 166 / 309 ms | 198 / 353 ms | 269/276 | 155 / 185 |
| Unified | **106.4×** | 79.4× | 39 / 69 ms | 48 / 122 ms | 136/140 | 22 / 32 |

Across four passes, Qwen processed 1,146.88 seconds in 48.244 seconds with Blood and 57.260 with C++. Unified processed 651.26 seconds in 6.119 and 8.203 seconds. The median saving per pair was 34.0 ms for Qwen and 6.0 ms for Unified.

**Nine of 35 Unified calls exceeded 100 ms in the first C++ pass.** None did in the other three. We could not establish the cause. We repeated both orders for all file workloads and kept every trial. The second round began about five hours after the first. Unified’s first and second rounds ran at 104.0× and 109.0× in Blood, 67.4× and 96.7× in C++.

In a separate check alternating two resident clients on each recording, Blood finished first in 138/138 Qwen and 70/70 Unified pairs, saving a median 36.4 and 6.0 ms respectively.

**Unpaced streaming is a different workload.** Feeding the same complete English files in 20 ms frames as fast as possible took 414 / 1,353 ms in Blood and 568 / 1,899 ms in C++ (median / p95). Timing only the last call would give medians of 26 and 35 ms and omit the earlier work.

## Public accuracy

**Blood and C++ returned identical text on all 41,260 recordings** across eight public collections (53.84 hours). Every call completed successfully. The [accuracy runner](../swap/accuracy.py) used the same models and language hints as the short tests, with no silence filter. We count each recording once across all timing passes.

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

**Coverage beyond tuning.** The [curated Common Voice subset](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2) has 16,182 transcripts from 648 speakers. The remaining 1,218 WAVs count toward speed and agreement only. Excluding all 62 speakers in our [original selection](../phase0/clips.tsv) left 13,688 labeled recordings from 586 speakers. Both engines made 5,193 errors in 141,367 characters (3.67%).

Our original selection included one file from each of the 40 LibriSpeech test-clean speakers, including five development clips. On the other 2,580 files both engines made 851 errors in 52,498 words (1.62%). These checks measure overlap with our own testing. Model training overlap is unknown.

**Scoring.** Common Voice and FLEURS count characters after conversion to Simplified Chinese. The optional FLEURS number conversion warned on some strings and does not enter this score. For [MCE](../m4/mce-fresh.tsv), each Han character, English word or digit sequence counts once and script differences count as errors. The English sets use normalized word error. Normalization emptied 990 AMI and four Earnings22 labels. Each engine emitted 111 and eight words on those recordings, respectively. We excluded those files from word error.

The [earlier study](accuracy.md) covers other checkpoints, automatic language detection and WenetSpeech-Yue on `22dbd1c`.

## TDT and Whisper

The release dylib matched [stock TDT](../tdt/README.md#compare-a-library) in all 25 cases, including 488 timed tokens. Both made 5 word errors in 188 words on eight labeled recordings. [Whisper](../whisper/README.md#compare-public-results) matched all 27 cases on discrete public outputs, including seven expected errors. Average log probability and no-speech probability differed by at most 0.00000012. We did not compare internal Whisper token IDs in this run.

**Agreement can include poor recognition.** On four Whisper samples, both engines made 5/38 Japanese, 14/36 Korean, 1/92 Indonesian and **70/75 Mandarin** character errors. Each language here has one recording.

Each [timing row](rc-checkpoints.tsv) repeats **one recording** ten times in each order. Blood finished first in all 20 wall-time pairs per row. [TDT v3 0.6B](../tdt/README.md#paired-timing) includes Python result construction. [Whisper base](../whisper/README.md#measure-warm-inference) times the native call. Both used Q8_0.

| Recording | Blood median / p95 | C++ median / p95 | Median GPU ms, Blood / C++ |
| --- | ---: | ---: | ---: |
| TDT · English, 3.64 s | 33 / 34 ms | 43 / 45 ms | 21 / 32 |
| TDT · German, 11.16 s | 88 / 89 ms | 92 / 94 ms | 41 / 62 |
| TDT · Russian, 33.84 s | 249 / 254 ms | 265 / 269 ms | 119 / 178 |
| Whisper · JFK, 11 s | 62 / 63 ms | 68 / 69 ms | 46 / 48 |
| Whisper · Spanish auto, 9.72 s | 70 / 73 ms | 80 / 83 ms | 51 / 57 |
| Whisper · English, 35.33 s | 226 / 229 ms | 242 / 244 ms | 153 / 163 |

## Tested package

The file tests use the dylib unpacked from the arm64 archive. We also checked the packaged CLI on one Qwen and one Unified recording in file and live modes. The paced sessions used two release builds of the [same replay client](../m1/main.blood) with the [native engine](../native) or the [stock library adapter](../reference). The native replay links the matching engine source directly. We used Blood 0.0.26 with a macOS 15.0 deployment target for the candidate and 27.3 for the stock adapter.

| Artifact | SHA-256 |
| --- | --- |
| Archive | `665487fad12bdefcf8006c4ce0a962db9002e113c6d8407769f36dce9c7f5268` |
| Blood dylib | `ea731f268c6a3ea69ac758a46146f061db1055d05085b2413673823f194b6aab` |
| Blood CLI | `a978eefa54380b7a1d2b1130c22dc8a964ed6afa3c61e42fa8ed19d9f0497bd0` |
| Stock dylib | `b45f100ab2f337e4e79ea843048110cbcf9136a9415302fd06a0fe24b5785fa0` |
| Blood replay | `47efcb24449a0cb7c28e9298c11756a5620ef120a945e3f634f28410abf459a4` |
| Stock replay | `c41f0986f628c9bbd063de3cd7530a3848e35730a9da020f55f77a513cb70ce1` |

## Reproduce

From the project root, run `python3 -B bench/results/summary.py` to recompute throughput, short-clip timings and accuracy, and the two full-collection error rates. It needs no models, recordings or GPU. Add `--historical` for the [earlier package](#earlier-package). For short clips, the summary checks recording IDs, lengths and run orders. It scores the [Qwen](../phase0/reference.tsv) and [Unified](../m1/unified.tsv) transcripts against the [human labels](../phase0/clips.tsv) once per clip. The [replay](../m1/replay.py) and [C client](../swap/latency.py) check every final transcript and detected language against the frozen output for that mode before accepting a timing.

### Reading the samples

- [Dictation](rc-live.tsv) starts at scheduled release. Add 100 ms to `stock_ms` or `blood_ms` for the speech-end clock. `mix` and `en` are the headline groups. `yue` adds nine Cantonese controls. `live` processes speech during capture, `offline` waits until release and `flush` keeps Unified’s streaming final. `*_previews` counts displayed partial results.
- [File calls](rc-api.tsv) use the same clips. `unified-stream` feeds a complete recording in frames as fast as possible. `*_flush_ms` covers only its last call. `*_adjacent_ms` comes from the separate alternating-client test.
- The [full-file table](rc-full.tsv) has one row per collection and pass. Divide total `samples` by 16,000 and total `*_ms` by 1,000, then divide audio seconds by recognition seconds. Count `units` and `*_edits` once per collection. [Rerun the benchmark](../swap/README.md#time-the-full-common-voice-and-librispeech-sets) to calculate per-file percentiles or compare the same file in both orders. The individual logs include transcripts and stay local.
- [TDT and Whisper](rc-checkpoints.tsv) include the repetition number within each order. Each repetition is a new call on the same recording.
- Odd `pass_id` values mean C++ first and even values mean Blood first. The C client reverses clip order on the return pass. Dictation keeps clip order fixed. We exclude warmups, keep all measured pairs and use nearest-rank p95.
- `*_gpu_ms` is the union of measured Metal command intervals for that clip in a separate run. Each dictation round has one probe per engine, shown on odd passes. File probes and alternating-client controls cover only passes 1 and 2. Blank cells indicate no measurement. GPU time does not measure energy use.

### Repeat on hardware

Start at the repository root and set `pkg` to the absolute path of the directory [unpacked from the archive](../../packaging/INSTALL.md#verify-and-unpack). Run in Bash on Apple Silicon with Blood 0.0.26, Xcode command line tools, Python 3.13, `uv`, Ninja and FFmpeg. Setup fetches [pinned data and models](../phase0/README.md#reproduce-phase-0). Reserve several hours on an otherwise quiet GPU for the paced replays, instrumentation and independent checks.

```sh
set -euo pipefail
checkout="$PWD"
work=$(mktemp -d)
git archive c81a4de | tar -xf - -C "$work"
cp bench/results/{collect,summary}.py "$work/bench/results/"
cd "$work"
export PATH="$HOME/.blood/bin:$PATH"
bash bench/phase0/setup.sh
bash bench/m1/build.sh
MACOSX_DEPLOYMENT_TARGET="$(sw_vers -productVersion)" \
    blood --frozen build reference.play.main --release -o .m1/bin/replay
MACOSX_DEPLOYMENT_TARGET=15.0 bash bench/native/build.sh
python3.13 -B bench/tdt/fixtures.py
bash bench/whisper/setup.sh --metal-probe
lib="$pkg/lib/libtranscribe.dylib"
out=$(mktemp -d "$PWD/.native/run.XXXXXXXX")
python3.13 -B bench/swap/latency.py "$out/swap-wall" --candidate "$lib"
bash bench/native/compare.sh hk17 "$out/paired-hk"
bash bench/native/compare.sh unified "$out/paired"
bash bench/native/compare.sh unified "$out/unified-repeat"
python3.13 -B bench/swap/latency.py "$out/swap-gpu" --candidate "$lib" --gpu
for model in tdt whisper; do
    python3.13 -B "bench/$model/timing.py" "$out/$model-wall" --native "$lib" --repeats 10
    python3.13 -B "bench/$model/timing.py" "$out/$model-gpu" --native "$lib" --repeats 10 --gpu
done
python3.13 -B bench/swap/latency.py "$out/adjacent" --candidate "$lib" --alternate
python3.13 -B bench/swap/latency.py "$out/swap-repeat" --candidate "$lib"
python3.13 -B bench/results/collect.py "$out" --candidate "$lib"
python3.13 -B bench/results/summary.py "$out"
```

The [comparison script](../native/compare.sh) runs the GPU probe and partial-result checks after each batch. Here we ran all three batches of uninstrumented replays first, then the probes and checks. Both replay binaries were release builds. The commands extract the measured engine and benchmark sources into a fresh directory, then add the current reporting scripts.

For full output comparisons, run the [TDT](../tdt/README.md#compare-a-library) and [Whisper](../whisper/README.md#compare-public-results) checks against fresh stock Metal captures. To repeat the [public tests](../swap/README.md#measure-accuracy-on-public-data), use the same library and a new output directory per split.

```sh
python3.13 -B bench/tdt/run.py --metal --capture "$out/tdt-stock.jsonl"
python3.13 -B bench/tdt/run.py --native "$lib" --expected "$out/tdt-stock.jsonl"
python3.13 -B bench/whisper/run.py metal --record --out "$out/whisper-stock.jsonl"
python3.13 -B bench/whisper/run.py native --library "$lib" \
    --reference "$out/whisper-stock.jsonl" --out "$out/whisper-blood.jsonl"
for split in mce fleurs-yue test-clean test-other voxpopuli ami earnings22; do
    uv run --python 3.13 --script bench/swap/accuracy.py "$split" "$out/accuracy/$split" --candidate "$lib"
done
```

For the paired [Common Voice and LibriSpeech runs](../swap/README.md#time-the-full-common-voice-and-librispeech-sets), stay in the temporary checkout. Copy the updated reader with `cp "$checkout/bench/swap/accuracy.py" bench/swap/`, then follow the linked setup and commands. Both passes use the same frozen client source and model weights.

## Earlier package

The following timings, longer recordings and compatibility counts come from `22dbd1c` unless another build is named.

On the same short recordings, **both uses returned identical final transcripts** for Qwen (69 clips) and Unified (35 clips) in both engines. We used these clips while tuning. For evidence beyond this set, see the [public accuracy benchmarks](accuracy.md) and [longer recordings](#longer-recordings).

We compared transcribe.blood at `22dbd1c` (Blood 0.0.26) with [transcribe.cpp v0.6.0](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866) on one 48 GB M4 Pro running macOS 27.3 on AC power. Both used Metal, the same resident Q8_0 weights and the same 16 kHz audio, one request at a time. Qwen3-ASR 1.7B used Koelony Cantonese HK v2.1 with a Cantonese hint (`yue`). Parakeet Unified EN 0.6B used English. Compare the engines within each row. The two models heard different speech.

### Dictation on 22dbd1c

**Hold a shortcut, speak, then let go.** The engine works while you speak. The app can show partial results or ignore them. On release, Blood verifies Qwen’s draft tokens against the whole recording. Unified makes a fresh pass over all the audio. The clock stops when the caller receives the final transcript.

| Speech | Blood median / p95 from speech end | C++ median / p95 from speech end | Final errors, both |
| --- | ---: | ---: | ---: |
| Qwen · Cantonese–English | **187 / 251 ms** | 354 / 652 ms | 4.85% mixed |
| Unified · English | **158 / 196 ms** | 161 / 252 ms | 1.58% word |

The [test client](../m1/main.blood) sends 20 ms of audio every 20 ms and schedules release **100 ms after estimated speech end**. This fixed delay simulates lifting a finger. From scheduled release alone, Blood took **87 / 151 ms** for Qwen and **58 / 96 ms** for Unified. The p95 is the time by which 95% of trials finished. Microphone hardware, automatic speech detection and inserting text into an app are outside the clock.

The same Blood worker drove both engines through the [native](../native) and [C++](../reference) adapters. Each Qwen clip ran twice in opposite engine orders. Each Unified clip ran four times, including a [repeat after stalls in C++](#unified-repeat). We kept all trials.

### Transcription on 22dbd1c

**Submit a recording that’s already available.** The same [C client](../swap/latency.c) calls each library once per clip, starting with the audio in memory and stopping when it retrieves the full text. The client runs as fast as possible. Model loading, reading files and printing text are outside the timer.

| Short recordings | Blood speed | C++ speed | Final errors, both |
| --- | ---: | ---: | ---: |
| Qwen · Cantonese–English | **23.8×** | 20.0× | 4.85% mixed |
| Unified · English | **110.4×** | 90.9× | 1.58% word |

Speed is total seconds of audio divided by total seconds spent processing it. Across both run orders, Qwen processed 573.44 seconds in 24.10 seconds with Blood and 28.74 with C++. Unified processed 325.63 seconds in 2.95 and 3.58 seconds. Each file was under nine seconds. These rates describe a collection of short recordings.

| Time per file | Blood median / p95 | C++ median / p95 | Blood faster | Median saving per pair |
| --- | ---: | ---: | ---: | ---: |
| Qwen | 166 / 291 ms | 201 / 340 ms | 138/138 | 29.9 ms |
| Unified | 36 / 66 ms | 45 / 91 ms | 70/70 | 4.8 ms |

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

**Qwen dictation took 187.40 ms at the median, including 87.40 ms after release.** To show an additive breakdown, we sorted 138 calls by total time for each engine and averaged the stages of the two middle calls. The parts add to the median before rounding. A median computed separately for each stage would describe different calls.

| Dictation stage | Blood | C++ |
| --- | ---: | ---: |
| Last word to scheduled release | 100 ms | 100 ms |
| Wake the client and submit the last frame | 4.91 ms | 6.83 ms |
| Wait for the worker | 0.02 ms | 0.01 ms |
| Run final recognition | 82.45 ms | 247.19 ms |
| Return text to the caller | 0.02 ms | 0.01 ms |
| **After release** | **87.40 ms** | **254.04 ms** |
| **After speech ends** | **187.40 ms** | **354.04 ms** |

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

**Qwen transcription** starts from scratch. The [C client](../swap/latency.c) reads the stage timers after stopping the clock. As in the first table, each column describes the two middle calls by total time.

| Transcription stage | Blood | C++ |
| --- | ---: | ---: |
| Extract audio features | 0.50 ms | 0.49 ms |
| Encode speech | 17.65 ms | 23.72 ms |
| Decode text | 148.01 ms | 175.90 ms |
| Other call time | 0.05 ms | 1.07 ms |
| **Submit to final transcript** | **166.22 ms** | **201.18 ms** |

### Accuracy

For the larger sets, see [English word error](accuracy.md#english), [Cantonese checkpoints](accuracy.md#cantonese), [mixed-language dictation](accuracy.md#dictation-on-unfamiliar-recordings) and [what silence filters miss](accuracy.md#silence-and-short-replies).

Across the main replays, the pause test and the second speech corpus, all 7,404 Blood partial results matched independent stock inference on the same audio prefixes. We count each unique clip once, even when timings include repeated passes. The [scorer](../phase0/score.py) folds case and ignores most punctuation. Each Han character, English word or run of digits counts as one unit. Traditional and Simplified forms stay distinct.

- **Qwen.** With a Cantonese hint, both engines made 43 edits in 886 [mixed units](../phase0/README.md#cantonese-and-english-in-one-utterance). Both kept 86/102 English words, 18/20 names or terms and 120/148 language switches. [Silence and noise can produce text](../m2/README.md#correctness).
- **Unified.** Dictation and transcription each made 7 errors in 444 English words. Compare each mode with [its own stock output](../m3/README.md#how-the-modes-differ).
- **Additional mixed speech.** On [48 untrimmed recordings](../m4/README.md#check-mixed-speech-from-another-source), all 144 final transcripts matched across engines. Both made 55 edits in 806 units in each setting, including automatic language detection. We checked all 582 Blood partial results independently on stock. Release to final transcript (p50 / p95) took 479 / 742 ms in C++ and 105 / 166 ms in Blood. This check ran C++ first only. The recordings have no labeled speech endpoint.

### Work during dictation

**Ignoring partial results and deferring recognition have different costs.** With `.Live`, recognition proceeds while the speaker talks even if the caller ignores partial results. With `.Offline`, the engine buffers audio and can prepare weights, but recognition begins on release. Both paths produced identical final transcripts in 138/138 Qwen pairs and 140/140 Unified pairs per engine.

| Engine behavior | Blood median / p95 after speech | C++ median / p95 after speech | GPU ms per audio second, Blood / C++ |
| --- | ---: | ---: | ---: |
| Qwen · process during speech | 187 / 251 ms | 354 / 652 ms | 225 / 426 |
| Qwen · wait for release | 310 / 476 ms | 342 / 476 ms | 47 / 61 |
| Unified · process during speech | 158 / 196 ms | 161 / 252 ms | 168 / 206 |
| Unified · wait for release | 172 / 218 ms | 173 / 227 ms | 9 / 11 |
| Unified · keep the streaming final | 138 / 169 ms | 151 / 207 ms | 167 / 204 |

Both engines schedule Qwen partial results every 400 ms when available. In Blood, processing during speech cut the median wait after release from 210 to 87 ms for Qwen and from 72 to 58 ms for Unified. GPU time includes partial results, cancelled work and final recognition. It overlaps with the wait. We did not measure battery drain.

We also ran a separate Qwen pass with the caller ignoring partial results. All 69 final transcripts matched. The median wait after release was 85 ms with partial results ignored, 83 ms with them read and 217 ms with recognition deferred. The two-millisecond difference between reading and ignoring partial results is too small to interpret from one run.

Unified can also keep the streaming final (`.Stream`). It changed the text on 29 of 35 recordings compared with a full pass. Six differed even after scoring normalization, including “Edison” becoming “Addison”. This faster option made 10 word errors instead of 7.

### Streaming calls on a complete file

Sending a complete file to Unified in 20 ms frames as fast as possible took 412 / 1,323 ms in Blood and 545 / 1,909 ms in C++ (median / p95). Blood was faster on 70/70 pairs, saving a median 138.5 ms per pair. Timing only the final call would show 25 ms in Blood and 33 ms in C++, omitting the earlier work.

### Run order

We repeated the transcription and streaming calls with [two warm clients](alternating.tsv), one per library. They took turns on each recording and swapped who went first on the return pass. Blood won 273/278 pairs. The first two timing columns below give the median saving per pair in the original runs. The last column shows the alternating run.

| Workload | C++ first | Blood first | Adjacent pairs |
| --- | ---: | ---: | ---: |
| Qwen · one call | 28.9 ms faster | 30.8 ms faster | 36.5 ms faster |
| Unified · one call | 5.8 ms faster | 3.9 ms faster | 4.5 ms faster |
| Unified · streaming calls | 137.4 ms faster | 147.3 ms faster | 210.3 ms faster |

### Qwen live transcription

**94/138 replays finished under 200 ms.** The median was 190 ms with C++ first and 186 ms with Blood first. Blood saved a median 168 ms per pair. Of the 69 clips, 44 cleared 200 ms twice, six once and 19 neither time.

Resampling the 43 speakers as groups (1,999 draws, seed 1441) gave a central 95% range of **182–195 ms** for the median. This checks sensitivity to the speaker mix here. It cannot predict results with a different microphone, room or device. The previous build (`dfae719`) measured 193 ms at the median and 254 ms at p95. Both builds used the same Qwen graph.

**Most misses were on longer clips.** Of the replays with less than five seconds of submitted audio, 89/102 finished under 200 ms. At five seconds or longer, 5/36 did. Even when the last partial result matched the final transcript exactly, 12/16 longer replays missed the target. We chose the split after seeing the timings. Duration includes the 100 ms release delay.

**What happens at release.** In the 25 pairs where both engines were still decoding a partial result, the median wait for final recognition to start fell from 168 ms in C++ to 4.4 ms in Blood. In the 70 pairs where both were free, Blood still saved a median 113 ms per pair. The groups contain different recordings, so the difference between them does not isolate the effect of cancellation.

**Partial results can change.** The first text appeared a median 505 ms after recording started. Its first scored character or word differed from the final transcript on 112/138 replays. The first two scored units settled at 1,308 ms in Blood and 1,343 ms in C++. We count them as stable once they survive all later revisions. Blood retracted text on 424/1,082 updates between partial results and 38/138 releases. C++ did so on 411/1,043 transitions and 45/138 releases.

### Unified repeat

One C++ pass had 13 calls that took more than 175 ms after release. The longest took 5.44 seconds, almost entirely in inference. We could not establish the cause. We repeated both orders and kept all observations from the [initial run](live.tsv) and [repeat](unified-repeat.tsv). The slowest call in the repeat took 134 ms after release.

Times below start at estimated speech end. The last column gives the median change within pairs.

| Dictation mode | C++ p50 / p95, ms | Blood p50 / p95, ms | Blood wins | Blood per pair |
| --- | ---: | ---: | ---: | ---: |
| Process during speech · initial | 164 / 464 | 160 / 194 | 43/70 | 2.9 ms faster |
| Process during speech · repeat | 158 / 206 | 157 / 197 | 49/70 | 7.7 ms faster |
| Wait for release · initial | 176 / 322 | 175 / 218 | 35/70 | 0.1 ms faster |
| Wait for release · repeat | 171 / 208 | 167 / 219 | 39/70 | 2.5 ms faster |
| Keep the streaming final · initial | 151 / 250 | 139 / 175 | 56/70 | 10.0 ms faster |
| Keep the streaming final · repeat | 151 / 180 | 136 / 159 | 63/70 | 14.4 ms faster |

- **Processing while recording.** Blood saved 5.3 ms per pair and won 92/140. Both engines showed the first partial result at a median 1.32 s. Blood retracted text on 24/140 releases and C++ on 25/140.
- **Waiting for release.** The engines were close to a tie. Blood won 74/140 pairs and saved 1.1 ms per pair. Its p95 was 12 ms slower in the repeat.
- **Keeping the streaming final** saved a median 12.5 ms per pair and won 119/140.

We isolated the effect of [preparing Unified weights](preparation.tsv) on `dfae719`. Asking Metal to keep weights resident every 400 ms during offline capture saved 12.7 ms per pair against the same build without the hint, winning 59/70 pairs. We rotated all six orders of C++, Blood and Blood with preparation across six groups of clips, then reversed the sequence. Preparation performs no recognition and leaves one-shot C calls unchanged.

### Qwen after a ten-second pause

[Each of 69 mixed clips](pause.tsv) ran under three conditions. We rotated all six orderings. The gap measures application inactivity. We did not measure GPU power states. First text and stable opening are measured from recording start. All three columns show medians.

| Qwen live transcription | First text | Stable opening | Release to final transcript |
| --- | ---: | ---: | ---: |
| Back to back | 485 ms | 1,287 ms | 81 ms |
| After a 10 s gap | 560 ms | 1,301 ms | 82 ms |
| Same gap, decode 100 ms of silence at recording start | 486 ms | 1,306 ms | 82 ms |

The silence warm-up took a median of 136 ms during capture. Compared clip by clip with the same gap, warm-up brought the first partial result forward on 67/69 recordings, with a median saving of 62 ms. It delayed the stable opening by 1.0 ms and the final transcript by 1.2 ms at the median. The default leaves it off. All 1,835 displayed partial results matched independent stock inference.

### Other checkpoints

Each row uses **one recording**, repeated ten times per order. These are timing checks on individual files. The [TDT timer](../tdt/README.md#paired-timing) includes Python result construction. The [Whisper timer](../whisper/README.md#measure-warm-inference) covers the native call.

| Checkpoint and recording | C++ p50 / p95, ms | Blood p50 / p95, ms | Blood wins | Paired saving |
| --- | ---: | ---: | ---: | ---: |
| TDT · English, 3.64 s | 43 / 56 | 39 / 46 | 19/20 | 9.2 ms |
| TDT · German, 11.16 s | 91 / 101 | 87 / 104 | 15/20 | 4.5 ms |
| TDT · Russian, 33.84 s | 260 / 262 | 244 / 250 | 20/20 | 15.5 ms |
| Whisper · JFK, 11 s | 67 / 68 | 61 / 63 | 20/20 | 6.3 ms |
| Whisper · Spanish auto, 9.72 s | 80 / 81 | 70 / 72 | 20/20 | 9.6 ms |
| Whisper · English, 35.33 s | 243 / 247 | 226 / 230 | 20/20 | 16.3 ms |

TDT’s German case was sensitive to order. Blood saved 5.3 ms per pair with C++ first, trailed by 0.1 ms with Blood first and had a higher p95 overall.

[TDT](../tdt/README.md#compare-a-library) matched all 25 stock Metal cases, including 488 timed tokens. Its eight labeled recordings had 5 errors in 188 words.

[Whisper](../whisper/README.md#compare-public-results) matched all 27 cases, including expected errors, and all 20 successful sequences of accepted token IDs. On the four labeled files, the two engines made 5/38 Japanese, 14/36 Korean, 1/92 Indonesian and **70/75 Mandarin** character errors, one file per language.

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

Use `python3 -B bench/results/summary.py --historical` for these tables. The [hardware procedure](#repeat-on-hardware) above now includes an extra round of file calls. To repeat the two additional historical diagnostics on the earlier engine, also run the following commands with a fresh output directory.

```sh
python3.13 -B bench/m4/holdout.py "$out/holdout" --live
python3.13 -B bench/m1/replay.py --native --model hk17 --out "$out/pause" pause
python3.13 -B bench/m1/report.py "$out/pause" --model hk17 --suite pause --verify-previews
```

The main comparisons use fresh processes in C++, Blood, Blood, C++ order. For the timing pairs in [transcription](api.tsv) and [dictation](live.tsv), `pass_id` 1 means C++ first and 2 means Blood first. These correspond to `pass` 0 and 1 in the C client logs. The C client reverses the recording order for its second pass. The dictation test keeps it fixed. We exclude warmups, pool both orders, and use nearest-rank p95. Win counts include repeats.

- In the dictation tables, `stock_ms` and `blood_ms` start at scheduled release. Add 100 ms for the estimated speech-end clock except on the untrimmed `mce` recordings. The [Unified repeat](unified-repeat.tsv) has the same columns and clip order.
- `mix` marks the primary Cantonese–English group. `yue` contains nine other Cantonese recordings. `en` contains 35 English recordings.
- In [dictation](live.tsv), `live` processes speech during capture, `offline` waits until release and `flush` keeps the streaming final. In [transcription](api.tsv), `unified-stream` uses streaming calls.
- For each engine (`stock_` or `blood_`), `release_changed` marks any change from the last partial result, including appends. Only a retraction of displayed words or characters sets `release_edit`.
- Dictation GPU measurements appear on pass 1 only. Blank cells mean the quantity was unavailable or did not apply.

### Package checks on 22dbd1c

The archive passed 99 [client launches](../swap/README.md) including [TypeScript, Rust and Swift](../bindings/README.md), library replacement and rollback. Both libraries passed all three buffered-stream extension tests. Five of 42 separate tests without a model require a CPU backend and failed on Blood.

The unmodified Python suite passed 187 cases and skipped 47. Nine tests require CPU inference and 16 use other model families. Those 25 failed on Blood and passed on stock. All eight Whisper checks adapted to Metal passed on both libraries.

The [packaging checks](../../packaging/README.md) used a fresh directory on the same Mac. An offline rebuild from the signed Git commit and package headers reproduced both binaries byte for byte. We have not tested a second Mac or signed the binaries for distribution.

| Tested artifact | SHA-256 |
| --- | --- |
| CLI | `060e1a17ab9230ea8c9e2815d879431e373022eaa58b46a564b5b11b437a3ee3` |
| Dylib | `cd36a0e64d5e9bccd71ea18b80fe4d1acb4cc999b734e37fb3acf275f54d5416` |
| Archive | `6537692ddef86080ed464d8d93f4f79964549905eed89cc472e30f38fe30f2ec` |
