# Live transcription on the M4 Pro

The [Blood client](main.blood) uses the public session API. These M1 results use the [temporary transcribe.cpp adapter](../reference). The [native Qwen](../m2/README.md) and [native Unified](../m3/README.md) benchmarks use the same client. The evaluator holds the expected transcripts outside the client process. No run reads the microphone.

## Results

In these M1 runs, Qwen produced partial results on a one-second schedule. The [current schedule](../m4/README.md#when-to-refresh-a-preview) uses 400 ms in both clients. Unified retains its native chunk timing.

**Live transcription matched every offline transcript.** Each run matched all 760 reference cases, including detected language and recognition status. Independent stock inference also matched the text and language of all 2,335 displayed partial results (1,163 and 1,172). The two runs used identical release binaries, the same M4 Pro with 48 GB of memory, and the [Phase 0 recordings and weights](../phase0/README.md#inputs-and-scoring). An earlier development run is excluded.

The table shows **run 1 / run 2** in milliseconds from estimated speech end to final text. Subtract 100 ms for the wait from scheduled release. All stalls are included. The M1 and Phase 0 clients use the same inference library.

| Workload | Mode | Median | p95 | Errors per run |
| --- | --- | ---: | ---: | ---: |
| Qwen HK 1.7B · 69 mixed clips | Offline | 329 / 320 | 508 / 465 | 43/886 |
| | Live transcription | 353 / 333 | 654 / 562 | 43/886 |
| Qwen HK 1.7B · 9 Cantonese replies | Offline | 212 / 207 | 297 / 237 | 1/25 |
| | Live transcription | 220 / 199 | 296 / 321 | 1/25 |
| Unified 0.6B · 35 English clips | Offline | 168 / 167 | 203 / 316 | 7/444 |
| | Live transcription | 159 / 155 | 198 / 329 | 7/444 |
| | Streaming | 147 / 142 | 202 / 177 | 10/444 |

**Qwen.** Both modes kept 86/102 English words and 120/148 language switches on the mixed set. Every live trial showed text, first at a median 1.10 s and then about every 1.04 s. Across the two runs, 123/328 partial results retracted prior text. At release, 47/138 finals revised earlier units.

On 31/138 mixed trials, the decoder was still processing audio at key release. Those trials took a median 95 ms longer than the same recordings offline. The [reference decoder](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/src/arch/qwen3_asr/model.cpp#L639-L643) only checks for cancellation at entry. Other delays matter too. On `cv_10438` in run 2, the client submitted the final frame 140 ms late, waited 2 ms for the decoder and spent 408 ms in inference.

**Unified.** Every live trial produced partial results. The first appeared after a median 1.32 s. The median gap was 162 ms. No words were retracted during 855 partial results. The final offline pass revised earlier words on 6/35 clips in each run. Keeping the streaming result saved a paired median of 8 and 12 ms but produced three more word errors. The English p95 is the second slowest clip in each run, so a few stalls can shift it substantially.

**GPU cost.** Per second of mixed speech, Qwen used a median 51 / 53 ms of GPU time offline and 170 / 167 ms during live transcription. For English, Unified used 12 / 12 ms offline, 187 / 158 ms live and 186 / 158 ms in streaming mode. Both live modes used more GPU time than offline transcription.

**Stalls.** Repeating the four Unified trials above 300 ms three times each reproduced one 370 ms delay. The other 11 took 154–209 ms. On three repeats of `cv_10438`, submission lag was 1–5 ms and end-to-text latency was 378–404 ms. The original results stand. The repeats show that the recordings alone do not explain the stalls.

## Reproduce

Use the [native build requirements](../../README.md#transcribe-a-wav) plus `uv`, Ninja, FFmpeg and about 5 GB for the [Phase 0 inputs](../phase0/sources.txt) and diagnostic tensors. Run these commands from the repository root. Allow about an hour per full replay and choose a fresh output directory for each run.

```sh
export PATH="$HOME/.blood/bin:$PATH"
bash bench/phase0/setup.sh
bash bench/m1/build.sh
MACOSX_DEPLOYMENT_TARGET="$(sw_vers -productVersion)" blood test
uv run --no-project --python 3.13 python bench/m1/test_m1.py
uv run --no-project --python 3.13 python bench/m1/replay.py --out .m1/run-01
uv run --no-project --python 3.13 python bench/m1/report.py .m1/run-01 --verify-previews
uv run --no-project --python 3.13 python bench/m1/unified.py .m1/run-01/tensors
```

For a quick end-to-end check, replace the last three commands with the following.

```sh
uv run --no-project --python 3.13 python bench/m1/replay.py smoke --out .m1/quick
.m1/bin/transcribe -m .phase0/models/hk17.gguf -l yue --live .m1/quick/audio/cv_08946.wav
```

The final line on stdout should be `我試過MacBook Air上嘅Chrome就得嘅`. The lines on stderr are successive replacements for the entire preview. The smoke test also checks mid-preview release, cancellation, reset and reuse after closing the original model handle.

Run `blood --frozen test src` to test just the core without compiling C++, staging headers or downloading any weights.

## How to read a replay

- **`check`** runs without pacing. Every [Qwen reference](../phase0/reference.tsv) runs in both offline and live modes. [Unified](unified.tsv) has separate references for offline and streaming modes. Live transcription must match the offline result on every clip, including the silence and noise controls. A failed decode produces no successful result.
- **`live`** feeds 20 ms frames on an absolute timeline. After three warm-ups, play clips in a seeded shuffle and vary mode order within each clip. Use `yue` for Cantonese and mixed speech and `en` for English. Report the [speaker-disjoint evaluation split](../phase0/README.md#inputs-and-scoring) separately by language group.
- **`idle`** disables previews. Repeat 12 clips spread across durations in four shuffled conditions. Compare back-to-back inference, real-time replay immediately after priming, replay after a 10 s application pause, and the same pause plus decoding 100 ms of silence at recording start. The last condition buffers audio during warm-up. Other applications can still use the GPU.
- **`pause`** is an optional live transcription test. Each of the 69 mixed or 35 English clips plays three ways. The `paced` recording starts without an added delay, `idle` follows a 10 s gap, and `wake` adds a 100 ms silence decode at recording start after the same gap. Rotate all six orders across clips. Compare first text, stable opening words and time from scheduled release to final text.
- **`metal`** repeats the paced workload with command-buffer timestamps enabled. Merge overlapping GPU intervals within each recording, then divide by the duration of its input audio. Three additional trials isolate the GPU cost of warming up. Only the uninstrumented `live` run supplies dictation latency.

Final latency starts at the estimated end of speech and includes 100 ms until release, any input backlog, queueing and the return of the final text. For the slowest clip in each group, the report splits the wait after scheduled release into late submission, queue delay, inference and delivery. Queue delay runs from submitting the final frame to starting its decode. The idle comparison measures from submission to return. No measurement includes loading weights, detecting endpoints or inserting text.

Two clocks start when recording begins. The caller polls every 20 ms.

- `first_ms` measures time to any nonempty preview. `first_unit_changed` counts clips where the first [scoring unit](../phase0/score.py) of that preview differs from the first unit of the final transcript.
- `stable_start_ms` measures time until the first two units of the final text appear and stay through every later revision. A Cantonese character counts as one unit, as does a complete English word. For a one-unit final, use that unit alone. Count the final response time if no preview qualifies and exclude finals without units. We can compute this only after release. Accuracy against a human transcript is a separate check.

Gaps count consecutive visible updates. A rewrite retracts at least one previously displayed unit after the common prefix. Literal extensions, including finishing a word, cost zero. A change at release includes extensions and punctuation. The report gives median and nearest-rank p95 in that order. Paired deltas compare the same clip before taking the median.

The report prints JSON. Pass `--verify-previews` to replay displayed prefixes through stock transcribe.cpp independently of the Blood WAV reader and scheduler. The other report checks need no GPU. For a single suite, use `replay.py live` and `report.py RUN_DIRECTORY --suite live`. Both accept `--model hk17` or `--model unified`.

Run the pause test explicitly after building the [native client](../native/build.sh). The Qwen run includes 23 minutes of idle time.

```sh
python3.13 -B bench/m1/replay.py --native --model hk17 --out .m1/pause-01 pause
python3.13 -B bench/m1/report.py .m1/pause-01 --model hk17 --suite pause --verify-previews
```

## Should recording start wake the GPU?

**Leave warm-up off.** Real-time playback after priming already cost a median 15–28 ms more than back-to-back Qwen requests and 13–23 ms more on Unified. Inserting another 10 s pause before recording shifted the median paired latency by less than 3 ms for either model in both runs.

- Qwen warm-up reduced the wait on 9/12 clips in the first run and 4/12 in the second. It saved a median 4.5 ms in one and added 9.4 ms in the other. The extra inference took 116–117 ms during recording.
- Unified improved on 6/12 and 9/12 clips. Median paired savings were 0.9 and 3.9 ms. The extra inference took 28–37 ms during recording.

These 12-clip comparisons estimate application behavior. They cannot establish a GPU power state or rule out occasional long stalls.

## Unified correctness fixtures

[Three traces](unified.jsonl) cover a partial final window, an exact chunk boundary past the 5.6 s left context, and a one-sample tail. Compare stock and instrumented token IDs, text and every visible stream boundary. Check the audio window, encoder slice, frame position, last emitted token and both layers of predictor state across 68 steps. A blank-only step must preserve state.

The [observer](../phase0/trace.cmake) works on build-directory copies. The raw float arrays stay under the output directory. Use `unified.py .m1/run-01/tensors --verify-only` to check them again without Metal. The hashes pin this reference build and Mac. Use the arrays for numerical comparison when changing kernels.
