# Native Parakeet Unified on the M4 Pro

The [native client](../native/main.blood) runs Parakeet Unified EN 0.6B Q8_0 through the same [Blood session](../../src/session.blood) as Qwen. It reads the existing [Unified GGUF](https://huggingface.co/handy-computer/parakeet-unified-en-0.6b-gguf/tree/843b1b175ace04f5a89d379c79e2518c0d065b25).

## How the modes differ

- **Offline (`.Offline`)** runs the encoder over the whole recording with unrestricted attention. Each decode starts with zero predictor state.
- **Live transcription (`.Live`)** returns partial results from 160 ms chunks with 160 ms of lookahead and up to 5.6 s of history. When recording stops, the engine runs a fresh offline pass.
- **Streaming (`.Stream`)** uses the same decoder for partial results and the final transcript. At release it processes the retained lookahead with another 160 ms of zero padding. The extra samples never count toward recording length.

A short example shows why offline and streaming modes have separate references. For [the first frozen case](../m1/unified.jsonl), the offline result is `To day I shouted.` and the stream result is `To day? I shouted`.

## What runs where

The [loader](../../native/weights/parakeet_parse.blood) validates the frontend, FastConformer graph, token roles and streaming options. The supported checkpoint has 961 tensors. Encoder weights stay in the read-only Metal mapping. The [recurrent decoder](../../native/rnnt/network.blood) unpacks the predictor and joint weights once on the CPU.

The [frontend](../../native/conformer/mel.blood) computes a paired 512-point real FFT and 128 mel bins. It excludes the last padding frame from normalization. Offline mode drops that frame before subsampling, while buffered mode keeps it and masks the extra encoder row. The [Metal encoder](../../native/conformer/encoder.blood) applies three stride-two convolutions, 24 FastConformer blocks and relative attention. The [RNN-T decoder](../../native/rnnt/decode.blood) commits its two LSTM layers only on a non-blank emission. macOS single-precision math preserves the checkpoint's reference rounding.

## First native build

The initial Blood implementation agreed with transcribe.cpp on the final text and language of every paired trial. It took about **29 ms longer offline** on the typical recording. Using the streaming result was fastest in both engines, with three more word errors than the offline final on this set.

The [English workload](../phase0/README.md) has 35 recordings and 444 reference words. Offline and live transcription made 7 word errors each (1.58% WER). Streaming mode made 10 (2.25%). Each mode uses its own frozen reference. This set is small and contains read English.

Times below are **median / p95 milliseconds from estimated speech end**, including the same 100 ms until release for both engines. The final column gives the median of the 35 within-recording differences. A positive number means Blood finished later.

| Run order | Mode | transcribe.cpp | Blood | Paired difference |
|---|---|---:|---:|---:|
| C++ first | Offline | 177 / 226 | 199 / 301 | +28.8 |
| Blood first | Offline | 173 / 219 | 209 / 242 | +29.3 |
| C++ first | Live transcription | 169 / 634 | 168 / 231 | +4.7 |
| Blood first | Live transcription | 159 / 210 | 172 / 226 | +13.1 |
| C++ first | Streaming | 147 / 210 | 148 / 220 | +3.2 |
| Blood first | Streaming | 148 / 189 | 149 / 194 | +5.9 |

Blood finished earlier offline on 4 of 35 recordings in each order. C++ took unusually long to return the final transcript in two live trials on the first pass. Both are included above. The delays did not recur on the second pass. Across matching audio prefixes, Blood took a median 7.2 and 9.3 ms longer to have the next update ready. Polling every 20 ms amplified the difference to about 19 ms on screen.

Each partial result preserved all previously displayed words. The final offline pass revised earlier words on the same 6 of 35 recordings in both engines, including “francs” becoming “franks”. Streaming mode never retracted a word in these runs.

Independent prefix replays matched all 1,839 native and 1,844 reference partial results. In a separate diagnostic pass, the median GPU command time per second of audio was 12.4 ms offline, 238.5 ms in live mode and 235.9 ms in streaming mode on Blood. The reference used 11.9, 145.8 and 146.0 ms respectively. The times cover active command intervals during recording and finalization. They do not measure energy.

Three detailed cases matched byte for byte on 18 predictor tensors, 51 offline tensors and 1,020 streamed tensors. All 40 offline token IDs, 41 streaming IDs and 68 chunk updates matched. Supplying the audio in one call preserved the streaming results. The [boundary checks](edges.py) also matched on all 85 trials.

These measurements precede the M4 optimizations. The replay executable SHA-256 prefixes were `ad13d5a5f4a4` for Blood and `31b9751f5b1b` for the reference.

## Reproduce

Use the [native build requirements](../../README.md#transcribe-a-wav) and [Phase 0 tools](../phase0/README.md#reproduce-phase-0). Run from the repository root with a fresh output directory. The reference build and the corpus are needed only for comparisons.

```sh
export PATH="$HOME/.blood/bin:$PATH"
bash bench/phase0/setup.sh
bash bench/m1/build.sh
bash bench/native/build.sh
run=.m3/run-01
run_benchmark() { uv run --no-project --python 3.13 python "$@"; }
run_benchmark bench/m1/unified.py "$run/reference"
run_benchmark bench/m3/check.py "$run/tensors" --stock "$run/reference"
run_benchmark bench/m1/replay.py --model unified --native --out "$run" smoke check
run_benchmark bench/m3/edges.py "$run/edges"
```

The [trace client](../native/unified.blood) receives audio and saved decoder inputs. The [verifier](check.py) keeps expected transcripts and state outside the process. It tests the predictor from frozen encoder output first, then the complete offline model, then streaming with 20 ms feeds and a separate flush. A final single-call stream run has tracing disabled. Use `--only offline` or `--only stream` with a new output directory to isolate a path, or `--verify-only` to recheck an existing one without using Metal.

For latency, compare the same [replay plan](../m1/README.md) in both orders. Measure GPU command time separately. The [observer](../phase0/trace.cmake) is enabled only in the reference diagnostic run.

```sh
bash bench/native/compare.sh unified "$run/paired"
```

The [comparison script](../native/compare.sh) saves the paired summaries, both executable hashes, per-clip measurements, Metal reports and independent preview checks.
