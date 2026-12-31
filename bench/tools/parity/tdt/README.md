# Parakeet TDT 0.6B v3 Q8_0

Run from the repository root on Apple Silicon with Python 3.11 or newer.
Use `bash bench/shared/setup.sh --library-only` if the pinned transcribe.cpp
[v0.6.0](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866)
checkout and stock library are absent. The harness uses its Python binding.

```sh
python3 -B bench/tools/parity/tdt/fixtures.py --pcm-dir .bench/references/tdt/pcm
python3 -B bench/tools/parity/tdt/run.py
python3 -B bench/tools/parity/tdt/test_tdt.py
```

Only the first command downloads the model, and only if absent. It checks
the catalog size and pinned SHA-256 before installing
`.bench/models/tdt.gguf`. The optional PCM export is mono 16 kHz f32le,
converted from the pinned PCM16 WAVs by dividing by 32768. Existing files
must match. Neither weights nor speech are stored in this directory.

## Compare a library

The stock CPU and Metal runs each cover 25 cases with 488 timed tokens.
By default, CPU checks use `golden.jsonl` and both `--metal` and `--native`
use `metal.jsonl`. These are independent stock captures on an M4 Pro.
In `ru-short`, token 1505 “ят” and its word “выходят” end at 5840 ms on
CPU and 5760 ms on Metal. Both preserve a zero-duration token at 2720 ms.
All other boundaries and token IDs agree. This keeps each gate exact.

Use `--case ru-short` to isolate that recording. To regenerate the CPU
baseline for review, run `python3 -B bench/tools/parity/tdt/run.py --capture .bench/references/tdt/check.jsonl`.
Capture requires a new path and the stock library.

To check against a fresh stock Metal run on the same machine, run both
commands under exclusive GPU access. Use a fresh output filename. Omit
the path after `--native` to use the [locally built library](../../../../README.md#use-an-existing-transcribecpp-client)
in `.native/bin/libtranscribe.dylib`.

```sh
ref=.bench/references/tdt/stock-metal.jsonl
python3 -B bench/tools/parity/tdt/run.py --metal --capture "$ref"
python3 -B bench/tools/parity/tdt/run.py --native /path/to/libtranscribe.dylib --expected "$ref"
```

The client requests two threads, reuses one session, supplies no custom
vocabulary and requests token timestamps by default. The Blood predictor
uses available CPU threads for sufficiently large projections and shares input loads across adjacent outputs.
The gate compares PCM hashes, request settings, status, clean and raw text, detected language,
returned granularity and every segment, word and token field. Token rows are
`[id,start_ms,end_ms,piece,segment_index,word_index,confidence]`.
Confidence is rounded to six decimals, checked for range and reported as a
maximum absolute difference. All other fields must match exactly.

The short English question also exercises AUTO, NONE, SEGMENT and WORD with
a language hint. The error probes call the C API through the pinned binding
to test malformed input, unsupported requests, cancellation and session reuse.
A result naming an earlier case means its snapshot survived the rejection.
A 159-sample request fails and clears the result. A 160-sample silent frame
succeeds with no rows. To inspect a single stock case, create an empty
directory and set `TRANSCRIBE_DUMP_DIR` to it when using `--case`.

## Paired timing

Use an idle GPU and a new output directory. The default runs 20 pairs per clip.
Use `--smoke` for a single trial per clip per order.

```sh
python3 -B bench/tools/parity/tdt/timing.py .bench/results/tdt-timing-01 --native /path/to/libtranscribe.dylib
```

Each pass starts a fresh process, loads the same model and warms each input
once. Stock then native run the 3.64 s English, 11.16 s German and 33.84 s
Russian clips. Both orders reverse on the second pass. Wall time covers
`Session.run` through Python result materialization. Loading, audio conversion,
validation and JSON writing are excluded. The four raw JSONL files include
CPU time, reported library timings, process peak RSS and all results. The
summary gives median and nearest-rank p95 wall time plus paired native minus
stock latency. Negative values favor native. Every measured result must
match the first stock Metal output for its input.

To measure GPU execution separately, use the completion observer in
`.bench/cpp/probe/src/libtranscribe.dylib` built by the
[Phase 0 probe step](../../../shared/setup.sh#L26-L29). The library-only setup
skips this step. Run the same command with a fresh directory and `--gpu`.
The stock observer and native bridge write raw Metal command-buffer
timestamps to four `.gpu` files. The summary counts overlapping intervals
once, excludes warmup and rejects missing or out-of-call execution. Use
only the uninstrumented command for wall-clock latency.

## Accuracy and sources

The CPU baseline has **5 edits in 188 words (2.66% WER)** across eight
FLEURS test recordings in English, German, Spanish, French, Russian and
Ukrainian. This small regression set cannot estimate population accuracy.
Scoring uses Unicode NFKC, case folding and word edit distance. Internal
apostrophes are retained, curly apostrophes normalized and hyphens split.
The two English edits include the source label's singular “year”.
Silence, the short question, the first 39,233 samples of the English clip
and repeated hint cases are excluded from WER.

- NVIDIA's [Parakeet checkpoint](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)
  was converted and quantized by [Handy](https://huggingface.co/handy-computer/parakeet-tdt-0.6b-v3-gguf/tree/d8d8c32cb2017c57e5307767343e97870f8a7f53).
- The [pinned samples](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/samples/README.md)
  identify the [Google FLEURS](https://huggingface.co/datasets/google/fleurs)
  and [Pipecat Smart Turn v3.2](https://huggingface.co/datasets/pipecat-ai/smart-turn-data-v3.2-test)
  recordings. Silence is generated. `labels.tsv` retains column 3 of
  [Google's test TSVs](https://huggingface.co/datasets/google/fleurs/tree/70bb2e84b976b7e960aa89f1c648e09c59f894dd/data)
  matched by configuration, utterance ID and sample count.
- Model, speech and FLEURS labels are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
