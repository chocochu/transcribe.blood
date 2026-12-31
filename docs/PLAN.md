# transcribe.blood implementation plan

## Launch plan for transcribe.blood 0.1.0 alpha

**Developers should be able to swap the library in a transcribe.cpp v0.6.0 app and get faster dictation with the same code, settings and GGUF files.** Ship a prebuilt macOS library and CLI for Apple Silicon. Run inference in Blood and Metal without linking transcribe.cpp or ggml.

The [local candidate](../packaging/INSTALL.md) covers the four checkpoints below. See the [M4 Pro comparisons](../bench/results/README.md) for performance by workflow and the [client checks](../bench/tools/compatibility/swap/README.md) for compatibility limits. We tested installation in a fresh directory on the development Mac. A clean second Mac remains untested.

### Model priorities

Require the four models below for the alpha, starting with Q8_0. Publish support by tested checkpoint, quantization and mode.

| Model | Required workflow | What to verify |
| --- | --- | --- |
| Qwen3-ASR, led by Koelony Cantonese HK 1.7B v2.1 | Dictation and transcription with a language hint or automatic detection | Cantonese–English switches, names, short phrases and final words |
| Parakeet Unified EN 0.6B | Transcription and dictation with native buffered streaming | Partial revisions, timestamps, punctuation and final flush |
| [Parakeet TDT 0.6B v3](https://github.com/handy-computer/transcribe.cpp/blob/v0.6.0/docs/models/parakeet-tdt-0.6b-v3.md) | Offline multilingual transcription | Token timing and accuracy across languages |
| Whisper ([base](https://github.com/handy-computer/transcribe.cpp/blob/v0.6.0/docs/models/whisper-base.md)) | Offline transcription | Language selection, segment timing and audio spanning multiple windows |

Prioritize speed on Qwen and Unified. Publish measured performance for TDT and Whisper even where upstream wins. Moonshine, Moonshine Streaming and SenseVoice can ship early if they pass the same checks. Other architectures and weight formats can follow.

### Release checks

1. **Prove the swap.** Run an unchanged C app and the stock Python binding on a Qwen recording. Switch the library path (`TRANSCRIBE_LIBRARY` for Python), repeat and switch back. Extend the test to Unified streaming and every supported workflow. Test the packaged artifacts with upstream TypeScript, Rust and Swift clients. Document when relinking is required.
2. **Match the [v0.6.0 C ABI](https://github.com/handy-computer/transcribe.cpp/blob/v0.6.0/docs/bindings.md).** Check all 171 public symbols, struct layouts, version metadata and result lifetimes. Exercise session reuse, cancellation, reset and error handling. Advertise only working capabilities and return documented errors for unsupported models and operations.
3. **Verify outputs before optimizing.** Freeze upstream results for each checkpoint and mode. Compare intermediate tensors, final text, language, status and timestamps where available. Include unseen speech, silence, malformed input and interrupted recordings. Investigate every discrepancy and publish any accepted differences.
4. **Compare dictation and transcription.** Run both engines in both orders with identical audio, weights, settings and hardware. Report median and p95 wait for dictation, elapsed time and speed relative to real time for transcription, and final errors for both. Check memory, GPU time, preview stability and streaming behavior separately.
5. **Rehearse a clean install.** Test the release binaries on a clean Mac. Publish a static guide with install and rollback steps, a compatibility matrix, common CLI examples, benchmark commands, raw results and known limitations.

### Live transcription and scope limits

Live transcription is optional. Apps can display partial results while recording or wait for the final transcript. Qwen reprocesses all audio received so far and verifies proposed tokens against the complete recording. Only Unified exposes native streaming through the C API. Compare its streaming and offline results with the corresponding upstream modes. Also measure apps that start recognition when the recording ends.

The source build supports optional [Silero voice activity detection](../native/silero/README.md) during live transcription. Keep unfiltered runs as the baseline when measuring recognition accuracy. Report missed speech separately when testing the filter.

Defer the Hex adapter (M5), caption UI, HTTP server, new language bindings, full CLI flag parity and advanced batch scheduling. Speaker diarization, language ID models, turn detection and additional platforms or GPU backends can follow the alpha.

## Dictation performance target

**The target is a median under 100 ms from the last audio sample to final text on the 48 GB M4 Pro.** The primary test uses Koelony Cantonese HK v2.1 Q8_0, a Cantonese language hint and 69 short Cantonese–English clips. Report the 95th percentile, accuracy, preview behavior and GPU time alongside that result.

## M0–M1 · Reference and sessions

The [reference suite](../bench/shared/README.md) freezes the checkpoints, recordings, outputs, scoring and timing rules. The [Blood session](../src/session.blood) keeps one model resident across recordings. The worker can skip an intermediate update without losing audio. An utterance ID prevents late results from reaching a new recording. The CLI and embedders use the same API.

The [comparison adapter](../bench/tools/latency/reference) links transcribe.cpp. Its [M1 replay](../bench/tools/latency/replay/README.md) matched 760 expected outcomes. Each native path must preserve the corresponding final text, language and status. Verify each partial result against transcribe.cpp on the same audio prefix.

## M2 · Native Qwen3-ASR

The [graph](../native/qwen/qwen.blood) handles base and Cantonese checkpoints. The caller selects the language. The audio encoder uses the stored window and filters, removes convolution padding and applies full attention over valid rows. The greedy decoder inserts audio into the prompt. Only the first eight text positions can share decoder keys and values between previews.

In `.Live` mode, Qwen schedules transcription every 400 ms. If the worker is busy, the next update uses the latest audio. When recording stops, Qwen can finish an in-flight decode that covers the entire recording. Otherwise it checks proposed tokens against a new decode of the full audio. See the [schedule comparison](../bench/tools/latency/dictation/README.md#when-to-refresh-a-preview) and [original one-second baseline](../bench/tools/parity/qwen/README.md#short-dictation).

## M3 · Native Parakeet Unified EN 0.6B

The [Unified graph](../native/parakeet/engine.blood) runs FastConformer on Metal. The CPU predictor commits state only on non-blank tokens. The [checks](../bench/tools/parity/unified/README.md) start at the saved encoder output, then cover offline PCM, buffered windows and [decoder carry](../bench/tools/latency/replay/README.md#unified-correctness-fixtures).

Unified processes 160 ms chunks with 160 ms of lookahead. In `.Live`, it produces partial results during recording and runs a full offline pass for the final transcript. In `.Stream`, it finishes with the streaming decoder, so words and punctuation can differ.

## Adding another model

[The engine](../native/engine) maps each GGUF once and selects the graph from the architecture field. Each new architecture supplies its own weight schema, execution graph and decoder state. Reuse the session, CLI and relevant kernels. Add a new preview policy only if neither periodic replay nor buffered decoding fits.

- Blood's [GGUF package](https://github.com/anomalyco/blood/tree/5e39bf1df33b6f948a10ad29dc8060682bf0233d/pkg/gguf) preserves the convolution shapes that [llama.blood's loader](https://github.com/Heman10x-NGU/llama.blood/blob/43d65dd4480de96d230c98014667d6a70b69ea11/src/gguf_loader.blood#L134-L159) rejects.
- [llama.blood](https://github.com/Heman10x-NGU/llama.blood/tree/43d65dd4480de96d230c98014667d6a70b69ea11) informed the Metal bridge, kernels and Qwen tokenizer. Keep model graphs in Blood and isolate hardware execution in [the compute package](../native/compute). Add other backends when there is hardware and a workload to validate them.
- [Hex DSP](https://github.com/anomalyco/hex/tree/0a365c77604412fd8587bb76c3f5b284c78567bf/libs/hex_dsp) supplied FFT and RNN-T components. Unified requires [zero padding](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/src/arch/parakeet/model.cpp#L626-L635). Callers currently handle resampling and speech detection. Keep silence filtering separate from raw inference comparisons.

## M4 · Dictation on the M4 Pro

Two ideas from speech.cpp informed [Qwen dictation](../bench/tools/latency/dictation/README.md). Its [decoder](https://github.com/nyosegawa/speech.cpp/blob/94dd8f5fa0d622f88068a090306c3a88553d2dce/src/families/qwen3-asr/decoder.cpp#L73-L153) keeps the rest of the draft available after a correction. At [release](https://github.com/nyosegawa/speech.cpp/blob/94dd8f5fa0d622f88068a090306c3a88553d2dce/tools/common/utterances.cpp#L337-L348), it can use a completed or running preview if it covers exactly the same samples. We kept the 400 ms preview schedule. A pause alone was an unreliable signal to stop listening. For Unified, use `.Stream` for a streaming result and `.Live` for an offline pass at the end.

The [dictation test](../bench/tools/latency/native/compare.sh) feeds audio at microphone speed. Let the engine work while the user speaks, whether the app shows partial results or waits for the final transcript. Separate the scheduled release delay from the wait for final text. The [transcription test](../bench/tools/throughput/README.md#time-transcription) starts with all audio in memory. Keep short recordings and sustained speech separate.

[Koelony’s experiments](https://koelony.com/blog/zh-hk/qwen3-asr-cuda-engine-rtx-3080-ti/) motivated the [verification sweep](../bench/tools/latency/dictation/README.md#verification-cost), [draft comparison](../bench/tools/latency/dictation/README.md#alternative-draft-models) and [five-bit tests](../bench/tools/latency/dictation/README.md#five-bit-weights). Keep the single-model Q8_0 path for now. Recheck any faster path on unseen speech, English words, language switches, quiet endings and resumed speech. Long-recording attention windows need a separate accuracy study.

## M5 · Demonstrate embedding in Hex

Implement [Hex’s synchronous AsrEngine](https://github.com/anomalyco/hex/blob/0a365c77604412fd8587bb76c3f5b284c78567bf/libs/hex_asr/engine.blood#L254-L280) in a separate adapter. Let Hex own its worker, vocabulary policy, QoS and UI. Test model replacement, cancellation, draft revisions and final handoff with its worker. Hex’s [Unified file](https://github.com/anomalyco/hex/blob/0a365c77604412fd8587bb76c3f5b284c78567bf/src/model/artifacts.blood#L57-L62) matches the [Phase 0 checksum](../bench/shared/sources.txt). Compare [Hex’s extra offline padding](https://github.com/anomalyco/hex/blob/0a365c77604412fd8587bb76c3f5b284c78567bf/src/live/dispatch.blood#L28-L38) separately from Phase 0. Keep the Hex adapter outside the native model packages. The existing C ABI remains available to dynamically linked clients.
