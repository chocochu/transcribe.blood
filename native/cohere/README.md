# Cohere Transcribe 2

Runs the `Q8_0`, `F16` and `F32` GGUF files of [Cohere Transcribe 2 Nano](https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf) and [Cohere Transcribe 2](https://huggingface.co/handy-computer/cohere-transcribe-2.0-gguf) on Metal (macOS) and CUDA (Linux). Only `Q8_0` was tested.

- Arabic, Chinese, Dutch, English, French, German, Greek, Italian, Japanese, Korean, Polish, Portuguese, Spanish and Vietnamese. Without `-l` the model decides, but does not report which language it heard.
- A recording over 35 seconds is cut into pieces of at most that length at a quiet moment. Each piece is a segment in the C API.
- Word timestamps, the "clean" transcript style, vocabulary hints and live previews are unsupported. transcribe.cpp has the first two.

## Against transcribe.cpp v0.6.0

Text and segment times were identical on 139 English, Cantonese and mixed clips with the language left open, on 40 English clips with it given, on recordings of 30 to 189 seconds, and on silence. Nano was also identical on one synthesized sentence in each of 13 languages.

| Model | 35 English clips, ours / C++ (median) | p95 | 163-second file |
| --- | ---: | ---: | ---: |
| Nano | 23 / 37 ms | 44 / 69 ms | 0.76 / 1.11 s |
| Cohere Transcribe 2 | 69 / 108 ms | 140 / 186 ms | 2.62 / 3.33 s |

Times are the best of three on an M4 Pro in use, with the engines taking turns. In a six-round alternating [file benchmark](../../bench/results/README.md#cohere-and-whisper-files) on the same 35 English clips, Nano ran at 163.0× versus 108.9× in C++ (median 25 vs 39 ms, 1.58% WER) and Cohere Transcribe 2 ran at 54.1× versus 38.9× (median 73 vs 106 ms, 2.25% WER). Both models are poor at Cantonese.
