# Accuracy

## Measure accuracy on public data

Before downloading, check the terms for each dataset, including [MCE](https://github.com/Shelton1013/Whisper_MCE#-license), [WenetSpeech-Yue](https://huggingface.co/datasets/ASLP-lab/WSYue-ASR-eval) and the optional [ESC-50 desk sounds](https://github.com/karolpiczak/ESC-50/blob/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/LICENSE). Keep raw recordings, transcripts and per-clip results local. Even a smoke test can download a full archive.

Use the [library swap setup](../compatibility/swap/README.md), with `uv` and FFmpeg. The [accuracy runner](public.py) submits original-length recordings to both libraries, then compares each transcript with its human reference. Start with three files. Each command needs a fresh output directory.

```sh
lib="$pkg/lib/libtranscribe.dylib"
out=$(mktemp -d "$PWD/.bench/results/accuracy.XXXXXXXX")
run_set() {
    uv run --python 3.13 --script bench/tools/accuracy/public.py "$@" --candidate "$lib"
}
run_set test-clean "$out/check" --smoke
```

To reproduce the [public results](../../results/accuracy.md), choose a split below. The first run downloads its data. The runner verifies the [leaderboard files](leaderboard.sha256), other archives and [MCE samples](../latency/dictation/mce-fresh.tsv) before inference.

```sh
for split in test-clean test-other voxpopuli ami earnings22; do
    run_set "$split" "$out/unified-$split"
done
for split in fleurs-yue mce wsyue-short wsyue-long; do
    run_set "$split" "$out/hk-$split"
done
```

For base Qwen, set `base` to the [base 1.7B Q8_0 file](../parity/qwen/README.md#reproduce). Without a hint, the model must also identify the language. `--force-language` repeats the comparison with the same hint as Koelony.

```sh
for split in test-clean test-other voxpopuli fleurs-yue mce wsyue-short wsyue-long; do
    run_set "$split" "$out/base-$split" --base "$base"
done
for split in fleurs-yue mce; do
    run_set "$split" "$out/base-$split-forced" --base "$base" --force-language
done
```

`summary.json` reports total edits, reference units, the error rate and the number of identical transcripts. The two JSONL files keep original text, hypotheses, times and status codes, including truncation (18) and repetition stops (19). Scores include incomplete transcripts. With automatic language selection the files also record each prediction. Each engine warms up on three files before timing starts.


## Check silence and short replies

```sh
python3.13 -B bench/tools/accuracy/speech.py "$out/speech" --candidate "$lib" --desk --compare-base "$base"
```

The [speech check](speech.py) runs Koelony with a Cantonese hint on **every** recording. It logs the raw text and the stock CPU Silero verdict separately. The short Common Voice clips come from speakers outside the original test. Omit `--desk` to skip [Karol J. Piczak’s ESC-50](https://github.com/karolpiczak/ESC-50/tree/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6) mouse and keyboard recordings and the simulated noisy replies ([CC BY-NC 3.0, clip credits](https://github.com/karolpiczak/ESC-50/blob/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/LICENSE)). Keep these and [MCE](https://github.com/Shelton1013/Whisper_MCE#-license) for research.

The optional `--compare-base` flag repeats the same 26 controls and 95 brief replies in three other settings. Compare the top-level transcripts with `hk-auto`, `base-yue` and `base-auto` by ID to isolate the checkpoint and the language hint.

To reproduce the [Mac filter comparison](../../results/accuracy.md#silence-and-short-replies), give the [probe](munia.py) a local clone of Koelony’s Munia and any of the completed output directories below. It builds the pinned upstream Rust modules and embedded speech classifier in a temporary directory and checks the same audio with the stock Silero CPU model. This optional benchmark needs Cargo and network access for the dependencies and ONNX Runtime. The engine and CLI don’t use them.

```sh
git clone --filter=blob:none --no-checkout https://github.com/koelony/munia.git "$out/munia"
uv run --python 3.13 --no-project --with pyarrow==27.0.0 python -B bench/tools/accuracy/munia.py "$out/munia" \
    "$out/speech" "$out/hk-mce" "$out/hk-fleurs-yue" \
    "$out/hk-wsyue-long" "$out/hk-wsyue-short" "$out/unified-ami" \
    > "$out/decisions.jsonl"
```

The summary on stderr counts nonempty transcripts (`_outputs`), rejected recordings (`_rejected`) and exact answers lost (`_lost_exact`) for each check. Divide `_edits` by `units` for the error rate. A rejection costs one deletion per reference unit. The probe uses [mixed units](../../shared/score.py) for MCE and brief replies, and the original scorer for each other split. AMI’s empty normalized references appear under `ami_unscored`.

For individual decisions, join each group in `decisions.jsonl` to its own `blood.jsonl` by ID. The same silence appears as a control and as a labelled MCE example. The [probe](munia.rs) runs each check independently. Munia requires `energy` and `mvad`, plus `accepted` for the Koelony transcript body. The C API has already removed language tags. For the Silero comparison use only `silero`.
