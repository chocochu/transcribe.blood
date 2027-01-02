# TinyASR

Runs [TinyASR](https://github.com/dkaraush/tinyasr) packs (`.tzf` or `.tzf.gz`) on the CPU. The model also loads [Silero VAD](../silero/README.md) for live transcription and sentence timing, so `silero-vad.gguf` has to be in the same folder as the pack.

- A pack with several languages needs one of them named (`-l en`). It cannot detect the language.
- For files, the CLI and Blood session split near pauses and decode pieces in parallel. A minute of continuous speech yields four pieces. File and live decoding use the shared CPU pool with a scheduling width of up to eight. Files with sustained quiet speech get a volume boost. Short replies and pieces that end in speech get 320 ms of silence.
- With `--live`, the [live decoder](live.blood) keeps completed sentences and prepares the final text during pauses. It raises the level of quiet passages and can [recover speech](recording.blood) when the first search returns no words. Previews can omit uncertain words. Always use the final result on release.
- The faster defaults can change words and punctuation. Use `--parity` or `model.session(.None, true)` for the earlier file and live decoders. With `--live --parity`, each preview reads the recording from the start.
- The C API keeps the earlier sentence decoder for files, with segment and word times. Its live text uses the live decoder and has no times. Vocabulary hints and the `.Stream` session mode are unsupported.

## Against the original

Same clips, original Rust library with Silero from its ONNX file. The model rounds its activations to 8 bits, so differences in the last digit of the arithmetic can change a word. Neither engine is more accurate.

| Pack | Clips | Same text | Errors, ours / original | Median time, ours / original |
| --- | ---: | ---: | ---: | ---: |
| `yue` | 78 | 74 | 82 / 82 of 911 | 49 / 64 ms |
| `en-ru-uk` | 35 | 32 | 21 / 22 of 444 | 74 / 64 ms |
| `en-es-it-pt` | 35 | 30 | 20 / 20 of 444 | 50 / 42 ms |

Times are the best of three on a busy M4 Pro, over a quarter of the `yue` clips and half of the others. Recordings of one to two minutes took 1.2 to 1.5 times as long as in the original. Only English was tested in the packs with several languages.
