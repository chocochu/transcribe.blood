# Verify a v0.6.0 library swap

On an M4 Pro running macOS 27.3, the [packaged dylib from `c81a4de`](../../RELEASE_NOTES.md#verify-this-build) matched stock Metal in all nine cases below. All 54 C and Python launches loaded the intended library, including rollback. The [TypeScript, Rust and Swift checks](../bindings/README.md) covered another 45 launches.

Run from the repository root on Apple Silicon with Clang and Python 3.13. Use the [Phase 0 setup](../phase0/README.md#reproduce-phase-0) for the pinned upstream checkout, stock dylib, audio and Q8_0 weights. Set `pkg` to the [unpacked package](../../packaging/INSTALL.md#verify-and-unpack).

Start with one Cantonese–English recording. The first command checks the two stock clients on CPU. The second runs stock, candidate and stock again on Metal.

```sh
python3.13 -B bench/swap/check.py --reference --case qwen
python3.13 -B bench/swap/check.py --candidate "$pkg/lib/libtranscribe.dylib" --case qwen
```

Omit `--case` for Qwen with and without a language hint, Unified buffered streaming and Unified offline. Add the [TDT](../tdt/fixtures.py) and [Whisper](../whisper/fixtures.py) checkpoints for all nine cases.

```sh
python3.13 -B bench/swap/check.py --candidate "$pkg/lib/libtranscribe.dylib" \
  --tdt .m4/launch/models/tdt.gguf --whisper .m4/launch/models/whisper.gguf
```

Each launch writes a JSON record to stdout. Passes and failures go to stderr. A failed comparison exits nonzero. The records include SHA-256 digests, loaded images, model and version metadata, the missing-model error, text, language, timestamp rows and every stream update. The test compares the two clients, the replacement and the rollback to stock. Token probabilities are excluded. Library timing fields are checked for valid values only.

The [C app](client.c) links once against stock with an `@rpath/libtranscribe.0.6.dylib` dependency. Only the candidate launch sets `DYLD_LIBRARY_PATH` to the package’s `lib` directory. The [Python app](client.py) imports the original v0.6.0 binding in a new process with `TRANSCRIBE_LIBRARY` pointing to each dylib. The test checks dyld’s image list for a single requested engine and rejects ggml in the candidate. Run with a Python interpreter that permits dyld diagnostics.

For an existing app, inspect `otool -L` first. Static clients need rebuilding. An incompatible install name, a fixed path or library validation can require relinking or an app-owner signing change. Use the original library path and restart to roll back.

## Check the upstream Python suite

With Whisper base and Unified available, the [v0.6.0 tests](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/bindings/python/tests) passed 212 cases on stock and 187 on Blood. Blood failed the same 25 tests as the earlier package from `22dbd1c`. Nine require a CPU backend and 16 use language identification, voice activity detection or turn detection models.

Both libraries skipped the same 47 tests. Of these, 41 needed unavailable models and two required an installed Python distribution. Upstream disabled four Moonshine streaming tests.

```sh
for lib in .phase0/build/src/libtranscribe.dylib "$pkg/lib/libtranscribe.dylib"; do
    PYTHONPATH="$PWD/.phase0/upstream/bindings/python/src" \
    TRANSCRIBE_LIBRARY="$lib" \
    TRANSCRIBE_SMOKE_MODEL="$PWD/.m4/launch/models/whisper.gguf" \
    TRANSCRIBE_SMOKE_PARAKEET_BUFFERED_MODEL="$PWD/.phase0/models/unified.gguf" \
    uv run --no-project --python 3.13 --with pytest --with numpy \
        python -B -m pytest .phase0/upstream/bindings/python/tests -p no:cacheprovider -q -rs
done
```

The unmodified suite exits nonzero on Blood. In a separate diagnostic, we changed eight Whisper tests to request Metal and checked `model.device.kind` for the selected backend. All eight passed on both libraries. The [C checks](../abi/README.md) also verify that an unsupported text setting produces a warning naming the requested value, such as `transcript_style=CLEAN`.

## Time transcription

[The timing client](latency.c) represents an app that already has a complete recording in memory. It links against transcribe.cpp once, then runs unchanged with each library. The clock starts when the client submits the audio and stops when it retrieves the text. Model loading, file I/O and printing are outside the timer.

**Transcription** sends the entire recording to `transcribe_run`. In the uninstrumented report, `rtfx` is the total audio duration divided by total wall time across all measured calls. A value of 20 means the engine processed 20 seconds of audio per second. Each result must match the frozen text and language before it counts.

The **streaming diagnostic** sends the same recording to Unified in 20 ms frames as fast as possible. Its wall time includes stream setup, all feeds and finalization. The separate `flush_ms` column measures just the last call through text retrieval. For a shortcut held while speaking, use the [dictation test](../results/README.md#dictation).

Use a fresh output directory for each run. Add `--smoke` to try one recording per workload. The GPU pass requires the [instrumented upstream build](../phase0/README.md) in `.phase0/probe`.

```sh
python3.13 -B bench/swap/latency.py .native/times --candidate "$pkg/lib/libtranscribe.dylib"
python3.13 -B bench/swap/latency.py .native/alternate --candidate "$pkg/lib/libtranscribe.dylib" --alternate
python3.13 -B bench/swap/latency.py .native/gpu --candidate "$pkg/lib/libtranscribe.dylib" --gpu
```

By default the [runner](latency.py) starts fresh processes in stock, Blood, Blood, stock order for each workload. It reverses the clip list on the second pass. Each process warms up with three excluded calls on a full run. The runner checks loaded libraries, model hashes, detected language and exact text against the frozen reference.

Use `--alternate` to check whether the time between measurements affects a result. This keeps two clients open and runs them one at a time on the same clip. The first provider alternates with each clip. The return trip reverses the whole sequence so each provider goes first once per clip. In both tests, pass 0 means stock went first, pass 1 means Blood did. Run `--gpu` separately.

Each JSONL row identifies the clip, pass, provider and whether it was a warm-up. `summary.json` reports median and p95 in milliseconds, paired differences (Blood minus stock) and peak process RSS in MiB. RSS excludes some mapped pages and GPU memory. GPU time counts overlapping Metal intervals once. Use the uninstrumented run for wall time. These runs measure an app that starts processing at release. For live previews and the wait after the last audio sample, see [live transcription](../m4/README.md).

## Measure accuracy on public data

Before downloading, check the terms for each dataset, including [MCE](https://github.com/Shelton1013/Whisper_MCE#-license), [WenetSpeech-Yue](https://huggingface.co/datasets/ASLP-lab/WSYue-ASR-eval) and the optional [ESC-50 desk sounds](https://github.com/karolpiczak/ESC-50/blob/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/LICENSE). Keep raw recordings, transcripts and per-clip results local. Even a smoke test can download a full archive.

Use the same setup as above, with `uv` and FFmpeg. The [accuracy runner](accuracy.py) submits original-length recordings to both libraries, then compares each transcript with its human reference. Start with three files. Each command needs a fresh output directory.

```sh
lib="$pkg/lib/libtranscribe.dylib"
out=$(mktemp -d "$PWD/.phase0/accuracy.XXXXXXXX")
run_set() {
    uv run --python 3.13 --script bench/swap/accuracy.py "$@" --candidate "$lib"
}
run_set test-clean "$out/check" --smoke
```

To reproduce the [public results](../results/accuracy.md), choose a split below. The first run downloads its data. The runner verifies the [leaderboard files](leaderboard.sha256), other archives and [MCE samples](../m4/mce-fresh.tsv) before inference.

```sh
for split in test-clean test-other voxpopuli ami earnings22; do
    run_set "$split" "$out/unified-$split"
done
for split in fleurs-yue mce wsyue-short wsyue-long; do
    run_set "$split" "$out/hk-$split"
done
```

For base Qwen, set `base` to the [base 1.7B Q8_0 file](../m2/README.md#reproduce). Without a hint, the model must also identify the language. `--force-language` repeats the comparison with the same hint as Koelony.

```sh
for split in test-clean test-other voxpopuli fleurs-yue mce wsyue-short wsyue-long; do
    run_set "$split" "$out/base-$split" --base "$base"
done
for split in fleurs-yue mce; do
    run_set "$split" "$out/base-$split-forced" --base "$base" --force-language
done
```

`summary.json` reports total edits, reference units, the error rate and the number of identical transcripts. The two JSONL files keep original text, hypotheses, times and status codes, including truncation (18) and repetition stops (19). Scores include incomplete transcripts. With automatic language selection the files also record each prediction. Each engine warms up on three files before timing starts.

### Time the full Common Voice and LibriSpeech sets

Use `run_set` from [the accuracy setup](#measure-accuracy-on-public-data). Each round starts with transcribe.cpp. The second pass reverses both engine and recording order. Repeat LibriSpeech after Common Voice to check timing variation. Keep the same model, machine and power settings across passes.

```sh
run_file_pair() {
    run_set "$1" "$2/$1-forward" &&
        run_set "$1" "$2/$1-reverse" --reverse
}
run_file_pair test-clean "$out" &&
    run_file_pair cv-yue "$out" &&
    run_file_pair test-clean "$out/repeat" &&
    python3.13 -B bench/results/collect.py "$out" --candidate "$lib" --full-files &&
    python3.13 -B bench/results/summary.py "$out/rc-full.tsv"
```

Unified runs on all 2,620 [LibriSpeech test-clean](https://www.openslr.org/12/) recordings with an English hint. We count word errors after Whisper English normalization.

Qwen runs with a Cantonese hint on the whole 4.2 GB [Common Voice 16.1 Cantonese subset](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2). This is a curated collection. The 17,400 WAVs contain 20.76 hours of audio including pauses, measured from the file headers. The [pinned transcript list](../phase0/sources.txt) covers 16,182 files. The other 1,218 have `null` references and edit counts. All files count toward throughput and engine agreement.

We count character errors on the labeled files, converting both texts to Simplified Chinese with OpenCC and keeping lowercase letters, digits and Han characters. Each English letter counts once. The [short mixed-language test](../phase0/README.md#cantonese-and-english-in-one-utterance) counts each English word once and preserves script differences.

The [collector](../results/collect.py) checks recording order, audio lengths and repeatability, then writes one row per pass and split to [rc-full.tsv](../results/rc-full.tsv). Only totals appear in the table. For each split, divide total audio seconds (`samples` ÷ 16,000) by total recognition seconds (`blood_ms` or `stock_ms` ÷ 1,000) across all passes. Score each recording once.

The clock covers recognition of audio already in memory. Files retain their original duration, including trailing silence. For live dictation, [the 104 short clips](../phase0/README.md#inputs-and-scoring) have manually checked speech endings.

### Check silence and short replies

```sh
python3.13 -B bench/swap/speech.py "$out/speech" --candidate "$lib" --desk --compare-base "$base"
```

The [speech check](speech.py) runs Koelony with a Cantonese hint on **every** recording. It logs the raw text and the stock CPU Silero verdict separately. The short Common Voice clips come from speakers outside the original test. Omit `--desk` to skip [Karol J. Piczak’s ESC-50](https://github.com/karolpiczak/ESC-50/tree/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6) mouse and keyboard recordings and the simulated noisy replies ([CC BY-NC 3.0, clip credits](https://github.com/karolpiczak/ESC-50/blob/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/LICENSE)). Keep these and [MCE](https://github.com/Shelton1013/Whisper_MCE#-license) for research.

The optional `--compare-base` flag repeats the same 26 controls and 95 brief replies in three other settings. Compare the top-level transcripts with `hk-auto`, `base-yue` and `base-auto` by ID to isolate the checkpoint and the language hint.

To reproduce the [Mac filter comparison](../results/accuracy.md#silence-and-short-replies), give the [probe](munia.py) a local clone of Koelony’s Munia and any of the completed output directories below. It builds the pinned upstream Rust modules and embedded speech classifier in a temporary directory and checks the same audio with the stock Silero CPU model. This optional benchmark needs Cargo and network access for the dependencies and ONNX Runtime. The engine and CLI don’t use them.

```sh
git clone --filter=blob:none --no-checkout https://github.com/koelony/munia.git "$out/munia"
uv run --python 3.13 --no-project --with pyarrow==27.0.0 python -B bench/swap/munia.py "$out/munia" \
    "$out/speech" "$out/hk-mce" "$out/hk-fleurs-yue" \
    "$out/hk-wsyue-long" "$out/hk-wsyue-short" "$out/unified-ami" \
    > "$out/decisions.jsonl"
```

The summary on stderr counts nonempty transcripts (`_outputs`), rejected recordings (`_rejected`) and exact answers lost (`_lost_exact`) for each check. Divide `_edits` by `units` for the error rate. A rejection costs one deletion per reference unit. The probe uses [mixed units](../phase0/score.py) for MCE and brief replies, and the original scorer for each other split. AMI’s empty normalized references appear under `ami_unscored`.

For individual decisions, join each group in `decisions.jsonl` to its own `blood.jsonl` by ID. The same silence appears as a control and as a labelled MCE example. The [probe](munia.rs) runs each check independently. Munia requires `energy` and `mvad`, plus `accepted` for the Koelony transcript body. The C API has already removed language tags. For the Silero comparison use only `silero`.
