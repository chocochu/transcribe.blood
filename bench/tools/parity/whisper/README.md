# Whisper base multilingual Q8_0

Run from the project root on Apple Silicon with Python 3.11+, uv, Ninja and
Apple Clang. Only the first two commands prepare upstream or download weights.
Skip the first if the pinned checkout and Metal library already exist.

```sh
bash bench/shared/setup.sh --library-only
bash bench/tools/parity/whisper/setup.sh
python3 -B bench/tools/parity/whisper/test_whisper.py
python3 -B bench/tools/parity/whisper/run.py stock
python3 -B bench/tools/parity/whisper/run.py probe
```

The setup verifies the clean [transcribe.cpp v0.6.0 checkout](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866)
and the [catalogued GGUF](https://huggingface.co/handy-computer/whisper-base-gguf/blob/42fcd2077de47c36d779309e0e91b76ec620f56d/whisper-base-Q8_0.gguf)
against the catalog size and SHA-256 in `fixtures.py`. Weights go to
`.bench/models/whisper.gguf`. Mono 16 kHz audio comes from the pinned
[samples](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/samples).
To export headerless little-endian float32, run
`python3 -B bench/tools/parity/whisper/fixtures.py --pcm-dir NEW_DIR`. PCM16 samples are
divided by 32768.

## Compare public results

The 27 cases have independent stock references from an Apple M4 Pro.
`stock` and `probe` use `golden.jsonl` for CPU. `metal`, `metal-probe` and
`native` use `metal.jsonl` for Metal, also on [NVIDIA GPUs](../../../cuda/README.md).
The harness reuses one session with two requested threads through the pinned
Python binding. It sends invalid inputs straight to the C API. Each comparison
checks the request, PCM hash, status, cancellation, detected language, raw and
clean text, timestamp mode, segments, word and token counts, window boundaries,
fallback decisions and compression ratio. Stock CPU confidence fields must also
match exactly on a normal run. Cross-device and tensor runs report maximum
absolute differences in average log probability and no-speech probability.

Use an idle GPU. The default native path is
[`.native/bin/libtranscribe.dylib`](../../../../README.md#use-an-existing-transcribecpp-client).
Override it with `--library PATH`.

```sh
python3 -B bench/tools/parity/whisper/run.py metal
python3 -B bench/tools/parity/whisper/run.py native
```

To compare against a fresh capture, use new output filenames and pass
`--reference` to the native run. Use `--case ID` on both commands for a
subset. Only clean stock accepts `--record`.

```sh
d=.bench/references/whisper
python3 -B bench/tools/parity/whisper/run.py metal --record --out "$d/metal.jsonl"
python3 -B bench/tools/parity/whisper/run.py native --reference "$d/metal.jsonl" --out "$d/native.jsonl"
```

Use the same-device reference to judge native parity. On an M4 Pro, the
unmodified CPU and Metal libraries agreed on 22 of 27 cases. They differed
in wording on `es-wrong` and `zh-long-auto`, the last timestamp on
`es-translate` (8.84 vs 8.82 s), a comma on `dots-en` and a space on
`ko-short-auto`.

Forced language leaves the detected-language field empty. AUTO timestamps
produce segments unless a prefix is present. On stock CPU the 35.33 s
recording advances to 27 s with timestamps and 30 s without. The extra 10 ms
in `dots-over-30` opens a second window. Default silence returns “you” while
`silence-gated` discards the window with a stricter log probability threshold.
The error cases exercise prior-result retention, invalid arguments,
unsupported timestamps, cancellation and subsequent reuse.

The four automatic-language cases in `heldout.tsv` are reserved for evaluation.
Labels are original test transcripts from [Google FLEURS](https://huggingface.co/datasets/google/fleurs/tree/70bb2e84b976b7e960aa89f1c648e09c59f894dd/data)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The TSV lists
the dataset configuration and test utterance ID. Character edit distance uses
NFKC, case folding and alphanumeric characters. Stock CPU errors were 5/38
Japanese, 14/36 Korean, 1/92 Indonesian and 75/75 Mandarin. The long Mandarin
clip exhausted all five retries in its first window. These are individual
recordings and measure a different property from parity with stock.

## Inspect IDs and tensors

Whisper returns no public token or word rows. The CPU probe instruments a
scratch copy of the Whisper source, then setup relinks stock from unmodified
sources. To regenerate observations for review, record `stock` to a fresh file,
then run `probe --reference FILE --out NEW_FILE`. Each window stores the final
tier's prompt and sampled IDs, including EOS when sampled, before the silence
gate. The Blood diagnostic defaults to the frozen Metal IDs. It compares
accepted IDs without EOS or skipped windows. For example, the two stock
backends sampled different IDs on the last 10 ms of `dots-over-30`, then
both discarded that window. Their public outputs and accepted IDs agree.
Omit both `--case` and `--tensors` on the last command for all successful cases.

```sh
d=.bench/references/whisper
python3 -B bench/tools/parity/whisper/run.py probe --case jfk-en --dump "$d/reference-jfk"
blood --frozen build nativebench.whispertrace.main --release -o "$d/whisperbench"
python3 -B bench/tools/parity/whisper/trace.py "$d/whisperbench" "$d/check-jfk" \
  --case jfk-en --tensors "$d/reference-jfk"
```

Dumped tensors cover the first window and initial temperature. JSON sidecars
describe row-major float32 arrays. `first.f32` is the last prompt row of
`dec.logits_raw`, before masking. The probe also dumps logits after feeding
one generated ID. Use `metal` instead of `probe` to obtain stock Metal tensors.
The diagnostic rejects invalid dimensions or nonfinite values and writes
maximum and mean absolute differences and relative L2 to `errors.json`.
Inspect these separately from exact output checks. Dumping can change graph
scheduling and floating-point results.

To recapture token IDs on the same device, use the clean Metal JSONL from the
public comparison above. Both frozen references include IDs from probes that
matched all 27 public results from their respective unmodified libraries.

```sh
bash bench/tools/parity/whisper/setup.sh --metal-probe
python3 -B bench/tools/parity/whisper/run.py metal-probe --reference "$d/metal.jsonl" --out "$d/metal-ids.jsonl"
python3 -B bench/tools/parity/whisper/trace.py "$d/whisperbench" "$d/check-metal" --reference "$d/metal-ids.jsonl"
```

## Measure warm inference

On an idle GPU, use a new directory. Override the native path with `--native PATH`.
For a smoke check add `--case jfk-en --repeats 1`.

```sh
python3 -B bench/tools/parity/whisper/timing.py .bench/results/whisper-timing-01
```

The default runs 20 pairs each for `jfk-en`, `es-auto` and `dots-en`. Each of
four fresh processes warms each case once. Stock then native run ten repeats,
then both library and clip orders reverse. Wall and process CPU times cover
`transcribe_run` only, excluding loading, PCM conversion and result copying.
Raw JSONL includes outputs, reported stage timings and process peak RSS in
bytes. The summary gives
median and nearest-rank p95 wall time, paired native minus stock latency
and deviations from the first measured stock Metal result. Negative deltas
favor native. A discrete mismatch fails the run.

For a separate GPU diagnostic, build the Metal probe as above and run
`python3 -B bench/tools/parity/whisper/timing.py .bench/results/whisper-gpu-01 --gpu`.
The stock completion observer and native bridge record Metal command-buffer
start and end times in `.gpu` files. This mode summarizes the union of GPU
execution intervals per call, excluding warmup and overlapping time. Missing
or out-of-trial intervals fail the check. Use the uninstrumented run for
wall-clock latency.
