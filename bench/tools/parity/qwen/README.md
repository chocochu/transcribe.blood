# Native Qwen3-ASR on the M4 Pro

The [native client](../../latency/native/main.blood) and the [reference client](../../latency/reference/play.blood) use the same [session API](../../../../src/session.blood), [replay loop](../../latency/replay/main.blood) and WAV files. The native build runs the entire model from 16 kHz PCM to text in Blood and Metal. The comparison build calls transcribe.cpp v0.6.0.

## Short dictation

M2 cut the longest waits when the last audio frame interrupted a preview. Offline decoding was slower than stock. Both clients scheduled partial results once per second. See [M4](../../latency/dictation/README.md) for the current 400 ms schedule and verified draft tokens.

The M2 comparison used the same 69 Cantonese and English recordings from 43 speakers, the Koelony HK 1.7B v2.1 Q8_0 checkpoint and the Cantonese hint. We ran stock, native, native, stock on the same 48 GB M4 Pro, with three warm-ups per pass. The second pair reverses the first pair's order.

Times are **median / p95 in ms** from the last sample to final text. Paired change is the median of native minus stock for each recording.

| Mode | Pair | Stock | Native | Paired change | Native faster |
| --- | ---: | ---: | ---: | ---: | ---: |
| Offline | 1 | 247 / 381 | 286 / 402 | +50 | 7/69 |
| Offline | 2 | 240 / 373 | 272 / 390 | +35 | 8/69 |
| Live transcription | 1 | 249 / 439 | 230 / 374 | −15 | 45/69 |
| Live transcription | 2 | 235 / 477 | 224 / 339 | −9 | 43/69 |

Giving each speaker one vote yields the same conclusion. In each pair, the median change per speaker favored native for 30 of 43 speakers during live transcription and 4 of 43 offline.

On the 15 and 14 recordings where **both** engines were still running a preview at release, the median wait to start the final fell from 139 to 4.6 ms and from 161 to 3.6 ms. Native finished earlier in every such comparison, by a paired median of 110 and 155 ms. When both were free, the paired gains shrank to 8 and 1 ms. Two recordings in pair 1 had different busy states and count only in the overall results.

All 69 clips showed text. The first partial result appeared after a median 1.12 s on Blood and 1.10 s on transcribe.cpp. Across both passes, native retracted earlier units in 122 of 326 partial results and in 48 of 138 finals. Stock did so in 122 of 328 updates and 48 of 138 finals. On the separate nine short Cantonese replies, live transcription with Blood had medians of 235 and 211 ms against 204 and 216 ms on stock. The direction changed between runs.

Independent stock replays matched all 970 displayed previews, including 484 native and 486 reference previews. These include the short Cantonese replies.

In the separate Metal run, median GPU command time per second of mixed audio was 54 ms offline and 167 ms during live transcription on Blood, versus 55 ms and 179 ms on stock. These figures measure command execution, not energy. For an offline final, the **mean** delay between the worker starting inference and the first GPU command starting was 50.7 ms native versus 7.7 ms stock. From there to the result it averaged 229.6 and 247.9 ms respectively. Live transcription reduced the first interval to 6.2 and 5.8 ms. The [report](../../latency/replay/report.py) excludes preview commands when splitting final inference time.

## Correctness

**All 302 Koelony HK 1.7B v2.1 Q8_0 outcomes matched in both offline and live transcription modes.** Each mode covers two language settings for 139 speech clips and 12 controls. That preserves [43 errors per 886 mixed units, 86 of 102 English words and 120 of 148 language switches](../../../shared/README.md#cantonese-and-english-in-one-utterance) on the 69 evaluation clips with `yue`. Both engines returned text on [all six synthetic controls and five of six recording tails](../../../results/accuracy.md#silence-and-short-replies). The engine has no speech detector.

The [seven frozen examples](../../../shared/golden.jsonl) test the graph at three entry points. The [verifier](verify.py) checks token IDs, transcript text, raw model output and detected language. Each case also runs with tracing off, so dumping a tensor cannot hide a change to the normal greedy path.

| Input | What must match stock Metal | M4 Pro result |
| --- | --- | --- |
| Last hidden row | Tied vocabulary projection | All 1,063,552 logits byte-identical |
| Frozen encoder output | Six decoder tensors per case and every later logit vector | 121/121 byte-identical |
| Raw audio | Seven encoder and six decoder tensors per case and every later logit vector | 170/170 byte-identical |
| All decoding paths | Prompt and greedy IDs through EOS | 86/86 generated IDs in each path |

The two tensor counts overlap. Each includes 79 logit vectors after the first token. The [probe](../../../shared/trace.cmake) records these to catch errors that appear only after updating the key/value cache. The original 91 tensors have frozen SHA-256 digests. Later vectors come from a fresh C++ capture with the same inputs and IDs. The CPU comparison calibrates per-tensor absolute and relative L2 limits for investigating differences on other hardware. Use `--exact` on this Mac.

The [checkpoint comparison](checkpoints.py) runs each additional GGUF against its **own** transcribe.cpp outputs. Both base Qwen3-ASR 1.7B and Koelony HK 0.6B matched 300 successful decodes and two repetition errors each. The base checkpoint repeated on six-second silence and noise with `yue`. The smaller checkpoint repeated on six-second silence with both language settings. All 53 extra HK 1.7B cases matched, covering 11 sample-count boundaries, 12 longer pairs and 30 language prompts on one recording. The last group tests prompt compatibility only.

## Matrix and decoder timings

The [kernel benchmark](../../latency/native/kernels.blood) uses the resident 1.7B weights. Each isolated pass reads 197 matrices totaling 1,827,979,264 bytes with a synthetic input. Only the last row enters the final feed-forward network and tied output head. The full decoder pass uses real audio. The initial pass processes the entire prompt and produces the first token. Later steps each consume one token and update the cache.

Medians in ms after three warm-up rounds and ten measured rounds. Each cell with two values gives **GPU command time / wall time**. Encoder wall time includes the mel transform. The isolated pass is a separate measurement and can vary independently of the integrated graph.

| Input | Matrix products | Encoder wall | Full prompt | Subsequent token |
| --- | ---: | ---: | ---: | ---: |
| One position | 7.82 / 8.07 | — | — | — |
| 44 positions | 42.13 / 42.54 | 16.93 | 45.15 / 47.23 | 8.88 / 9.15 |
| 70 positions | 61.31 / 61.77 | 23.78 | 60.60 / 62.95 | 8.86 / 9.13 |
| 131 positions | 90.54 / 91.05 | 40.82 | 94.59 / 97.24 | 8.86 / 9.15 |

The [matrix kernel](../../../../native/compute/metal/kernels/matmul.metal) stages contiguous 8×8 tiles and shares a Q8_0 scale across 16 weights per thread. In two alternating comparisons, the isolated 70-position pass fell from 65.1 / 65.0 ms to 52.5 / 54.0 ms. All four passes used the same shapes and weights. For [dictation](../../../results/README.md#dictation), we measure the full wait after speaking with audio arriving at microphone speed.

The [decoder](../../../../native/decoder/decoder.blood) checks for cancellation between groups of four prompt blocks and after each token. In a stress test on `cv_02500`, release waited a median 4.8 ms and p95 12.5 ms for the active preview, down from 23.4 and 98.0 ms with one large prompt submission. The test fed all but 320 samples at once, waited one of 12 delays from 10 to 250 ms, then sent the remaining samples. All 48 trials per version matched the offline transcript. The timing distribution is specific to this test.

## Reproduce

The [native quick start](../../../../README.md#transcribe-a-wav) needs no reference checkout. For comparisons, use the [Phase 0 prerequisites](../../../shared/README.md#reproduce-phase-0), the [workspace toolchain](../../../../workspace.blood) and a fresh output directory. The commands below run from the repository root on Apple Silicon. Run GPU workloads one at a time.

```sh
export PATH="$HOME/.blood/bin:$PATH"
bash bench/shared/setup.sh
bash bench/tools/latency/replay/build.sh
bash bench/tools/latency/native/build.sh
blood --frozen check
blood --frozen lint
MACOSX_DEPLOYMENT_TARGET="$(sw_vers -productVersion)" blood --frozen test --release
run=.bench/results/qwen-01
run_benchmark() { uv run --no-project --python 3.13 python "$@"; }
run_benchmark bench/shared/capture.py "$run/metal"
run_benchmark bench/shared/capture.py "$run/cpu" --backend cpu
run_benchmark bench/tools/parity/qwen/verify.py "$run/tensors" --stock "$run/metal/trace" --cpu "$run/cpu/trace" --exact
run_benchmark bench/tools/latency/replay/replay.py --native --model hk17 --out "$run" smoke check
.native/bin/kernels .bench/models/hk17.gguf "$run/audio" > "$run/kernels.jsonl"
run_benchmark bench/tools/parity/qwen/measure.py --kernels "$run/kernels.jsonl"
```

For additional checkpoints, download [the base Q8_0 GGUF](https://huggingface.co/handy-computer/Qwen3-ASR-1.7B-gguf/resolve/0e0a596e3959c3f3f2ab7d443a5b6f0f4a4bba6f/Qwen3-ASR-1.7B-Q8_0.gguf) and run `run_benchmark bench/tools/parity/qwen/checkpoints.py "$run/other" --base /path/to/base17.gguf`. The script checks its SHA-256 digest. Phase 0 already provides both Cantonese checkpoints.

The following runs both orders of the paced comparison. Each pass replays 603 seconds of input plus finalization time. The last two passes collect Metal command timestamps separately. The reports give median and nearest-rank p95 in that order.

```sh
bash bench/tools/latency/native/compare.sh hk17 "$run/paired"
```

The [comparison script](../../latency/native/compare.sh) saves the paired summaries, both executable hashes, per-clip measurements, Metal reports and independent preview checks.
