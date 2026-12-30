# File speed

## Time transcription

[The timing client](files.c) represents an app that already has a complete recording in memory. It links against transcribe.cpp once, then runs unchanged with each library. The clock starts when the client submits the audio and stops when it retrieves the text. Model loading, file I/O and printing are outside the timer.

**Transcription** sends the entire recording to `transcribe_run`. In the uninstrumented report, `rtfx` is the total audio duration divided by total wall time across all measured calls. A value of 20 means the engine processed 20 seconds of audio per second. Each result must match the frozen text and language before it counts.

The **streaming diagnostic** sends the same recording to Unified in 20 ms frames as fast as possible. Its wall time includes stream setup, all feeds and finalization. The separate `flush_ms` column measures just the last call through text retrieval. For a shortcut held while speaking, use the [dictation test](../../results/README.md#dictation).

Use a fresh output directory for each run. Add `--smoke` to try one recording per workload. The GPU pass requires the [instrumented upstream build](../../shared/README.md) in `.bench/cpp/probe`.

```sh
python3.13 -B bench/tools/throughput/files.py .bench/results/times --candidate "$pkg/lib/libtranscribe.dylib"
python3.13 -B bench/tools/throughput/files.py .bench/results/alternate --candidate "$pkg/lib/libtranscribe.dylib" --alternate
python3.13 -B bench/tools/throughput/files.py .bench/results/gpu --candidate "$pkg/lib/libtranscribe.dylib" --gpu
```

By default the [runner](files.py) starts fresh processes in stock, Blood, Blood, stock order for each workload. It reverses the clip list on the second pass. Each process warms up with three excluded calls on a full run. The runner checks loaded libraries, model hashes, detected language and exact text against the frozen reference.

Use `--alternate` to check whether the time between measurements affects a result. This keeps two clients open and runs them one at a time on the same clip. The first provider alternates with each clip. The return trip reverses the whole sequence so each provider goes first once per clip. In both tests, pass 0 means stock went first, pass 1 means Blood did. Run `--gpu` separately.

Each JSONL row identifies the clip, pass, provider and whether it was a warm-up. `summary.json` reports median and p95 in milliseconds, paired differences (Blood minus stock) and peak process RSS in MiB. RSS excludes some mapped pages and GPU memory. GPU time counts overlapping Metal intervals once. Use the uninstrumented run for wall time. These runs measure an app that starts processing at release. For live previews and the wait after the last audio sample, see [live transcription](../latency/dictation/README.md).


## Time the full Common Voice and LibriSpeech sets

Use `run_set` from [the accuracy setup](../accuracy/README.md#measure-accuracy-on-public-data). Each round starts with transcribe.cpp. The second pass reverses both engine and recording order. Repeat LibriSpeech after Common Voice to check timing variation. Keep the same model, machine and power settings across passes.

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

Qwen runs with a Cantonese hint on the whole 4.2 GB [Common Voice 16.1 Cantonese subset](https://huggingface.co/datasets/hon9kon9ize/commonvoice_16_1_bert_vits2). This is a curated collection. The 17,400 WAVs contain 20.76 hours of audio including pauses, measured from the file headers. The [pinned transcript list](../../shared/sources.txt) covers 16,182 files. The other 1,218 have `null` references and edit counts. All files count toward throughput and engine agreement.

We count character errors on the labeled files, converting both texts to Simplified Chinese with OpenCC and keeping lowercase letters, digits and Han characters. Each English letter counts once. The [short mixed-language test](../../shared/README.md#cantonese-and-english-in-one-utterance) counts each English word once and preserves script differences.

The [collector](../../results/collect.py) checks recording order, audio lengths and repeatability, then writes one row per pass and split to [rc-full.tsv](../../results/rc-full.tsv). Only totals appear in the table. For each split, divide total audio seconds (`samples` ÷ 16,000) by total recognition seconds (`blood_ms` or `stock_ms` ÷ 1,000) across all passes. Score each recording once.

The clock covers recognition of audio already in memory. Files retain their original duration, including trailing silence. For live dictation, [the 104 short clips](../../shared/README.md#inputs-and-scoring) have manually checked speech endings.
