# TinyASR

Runs [TinyASR](https://github.com/dkaraush/tinyasr) packs (`.tzf` or `.tzf.gz`) on the CPU. The model also loads [Silero VAD](../silero/README.md) for live transcription and sentence timing, so `silero-vad.gguf` has to be in the same folder as the pack.

- A pack with several languages needs one of them named (`-l en`). It cannot detect the language.
- For files, the CLI and Blood session decode up to four pieces in parallel. Each can use up to four workers from the same CPU pool. The decoder cuts near pauses and raises the volume of sustained quiet speech.
- `--parity`, live previews and the C API use the sequential sentence decoder. It checks for an endpoint at pauses, limits pieces to 20 seconds and marks unfinished sentences with `...`. The C API reports a segment and word times for each piece.
- Vocabulary hints and native streaming are unsupported. `--live` transcribes the whole recording again for each preview.

## Against the original

Same clips, original Rust library with Silero from its ONNX file. The model rounds its activations to 8 bits, so differences in the last digit of the arithmetic can change a word. Neither engine is more accurate.

| Pack | Clips | Same text | Errors, ours / original | Median time, ours / original |
| --- | ---: | ---: | ---: | ---: |
| `yue` | 78 | 74 | 82 / 82 of 911 | 49 / 64 ms |
| `en-ru-uk` | 35 | 32 | 21 / 22 of 444 | 74 / 64 ms |
| `en-es-it-pt` | 35 | 30 | 20 / 20 of 444 | 50 / 42 ms |

Times are the best of three on a busy M4 Pro, over a quarter of the `yue` clips and half of the others. Recordings of one to two minutes took 1.2 to 1.5 times as long as in the original. Only English was tested in the packs with several languages.
