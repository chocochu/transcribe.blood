# transcribe.blood optimization catalog

Qwen uses the live preview as a draft. The final pass verifies each token against the complete recording, so the model can correct earlier guesses.

[Results](#1-measured-results) · [Technique index](#2-technique-index) · [Implementation notes](#3-implementation-notes) · [Rejected and deferred approaches](#4-rejected-and-deferred-approaches) · [Measurement lessons](#5-measurement-lessons) · [Open questions](#6-open-questions) · [Sources](#7-sources-and-reproduction)

## 1. Measured results

For 0.4.0, see [Whisper batching, TinyASR and Parakeet changes](../bench/results/offline-sprint.md#where-the-time-went) and the [comparison with 0.3.0](../bench/results/0.4.0.md).

### Qwen source comparison

In the [longer recording tests](../bench/tools/latency/dictation/README.md#longer-recordings), we always sent new audio in the last frame. This ruled out [reusing a completed transcript](#o4-reuse-an-exact-audio-match-at-release). The timings capture the combined effects of draft retention, matching, prompt caching and matrix multiplication.

**Output checks.** Across 282 paired trials on 141 recordings, 9,858 partial results and 564 final transcripts matched independent C++ inference on the same audio, covering 3,288 distinct prefixes including full recordings. For [file transcription](../bench/tools/latency/dictation/README.md#verified-preview-tokens), 8,505 Koelony runs and 1,445 base Qwen runs with automatic language selection matched the saved C++ text, language, sample count and status. All four repetition stops matched, including their partial text.

### Earlier package comparison

See the [transcribe.blood 0.1.0 alpha benchmarks](../bench/results/README.md#earlier-benchmarks) for the comparison with transcribe.cpp v0.6.0. The [earlier package](../bench/results/README.md#earlier-package) used the same Mac but a different build. [Early Qwen tests](../bench/tools/parity/qwen/README.md) also used a one-second preview interval, which changed to 400 ms. Direct comparisons across those runs mix several changes.

**Duration matters.** C++ was faster on [joined Unified recordings](../bench/results/README.md#longer-recordings). Above 120 seconds the upstream default also changes attention context. On Qwen, joining clips into two files over two minutes long increased both engines’ mixed error rate from 4.85% to 17.49%. Agreement with a reference engine measures implementation fidelity. Human transcripts measure recognition quality.

## 2. Technique index

Follow a technique to its implementation and evidence. **High** means the same dependency or computation exists in the named architecture. **Medium** means the benefit depends heavily on the input distribution, device or scheduling. Neither rating predicts a speedup on another model.

**Qwen** covers Qwen3-ASR 0.6B and 1.7B. **Unified** and **TDT** refer to Parakeet Unified and TDT v3. **Whisper** refers to Base. **Cohere** refers to Cohere Transcribe 2.0 and Nano. **All** means shared Metal code used across all Metal paths. Each row credits both the starting point and local work. **Project** means work done here, **C++** means transcribe.cpp and **Hex** means Hex Blood. See [source credits](#7-sources-and-reproduction) for the upstream projects.

| Technique | Applied to | Origins | Transfer confidence |
|---|---|---|---|
| [O1. Verify preview tokens in batches](#o1-verify-preview-tokens-in-batches) | Qwen | Project, llama.blood, ggml, Koelony | High for greedy autoregressive decoders with reusable key/value state |
| [O2. Keep the full preview](#o2-keep-the-full-preview) | Qwen | speech.cpp, project | High for decoders with long matching prefixes |
| [O3. Resume after a correction](#o3-resume-after-a-correction) | Qwen | Project | Medium for speculative decoding with local edits or repeated phrases |
| [O4. Reuse an exact audio match at release](#o4-reuse-an-exact-audio-match-at-release) | Qwen (`.Live`) | speech.cpp, project | High for deterministic full-prefix recognition |
| [O5. Schedule previews around a busy worker](#o5-schedule-previews-around-a-busy-worker) | Qwen (`.Live`) | Project, Hex | Medium for periodic full-audio recognition |
| [O6. Cache complete acoustic chunks](#o6-cache-complete-acoustic-chunks) | Qwen | Project | High for chunk-local convolution before global attention |
| [O7. Cache the text before the audio](#o7-cache-the-text-before-the-audio) | Qwen | Project, llama.blood | High for causal multimodal prompts with an invariant prefix |
| [O8. Pack half-precision activations once](#o8-pack-half-precision-activations-once) | Qwen | Project | Medium for quantized Transformers with several projections per input |
| [O9. Select matrix kernels by shape](#o9-select-matrix-kernels-by-shape) | All | llama.blood, ggml, project | High for Apple GPU Transformers and Conformers |
| [O10. Specialize single-token steps](#o10-specialize-single-token-steps) | Qwen | Project, llama.blood | High for grouped-query attention and SwiGLU decoders |
| [O11. Fuse decoder work and prune unused outputs](#o11-fuse-decoder-work-and-prune-unused-outputs) | Qwen | llama.blood, C++, ggml | High for causal decoders with rotary embeddings and RMSNorm |
| [O12. Bound convolution scratch and fuse encoder work](#o12-bound-convolution-scratch-and-fuse-encoder-work) | Qwen | Project, C++, ggml | Medium for convolutional Transformer encoders such as Whisper |
| [O13. Batch relative positions by head](#o13-batch-relative-positions-by-head) | Unified, TDT | Project, ggml | High for Transformer-XL style relative attention |
| [O14. Skip masked tiles and batch attention scores](#o14-skip-masked-tiles-and-batch-attention-scores) | TDT, Unified | C++, project | High for local attention in Conformers |
| [O15. Tile subsampling and fold normalization](#o15-tile-subsampling-and-fold-normalization) | Unified, TDT | C++, project, ggml | High for depthwise FastConformer encoders with frozen BatchNorm |
| [O16. Reuse audio keys and values, fuse norms and pick greedy tokens on GPU](#o16-reuse-audio-keys-and-values-fuse-norms-and-pick-greedy-tokens-on-gpu) | Whisper | C++, ggml, whisper.blood, project | High for Whisper variants and other cross-attention decoders |
| [O17. Map weights directly into Metal](#o17-map-weights-directly-into-metal) | All | llama.blood, Vein | High for memory-mappable weights on unified memory |
| [O18. Maintain bounded Metal weight residency](#o18-maintain-bounded-metal-weight-residency) | All | llama.blood, C++, project | Medium for resident Metal models with idle periods |
| [O19. Reuse one large scratch buffer](#o19-reuse-one-large-scratch-buffer) | Qwen, Whisper | Project, Hex | High for pipelines with disjoint buffer lifetimes |
| [O20. Pipeline GPU submissions](#o20-pipeline-gpu-submissions) | All | llama.blood, project | High for multi-layer inference with cancellation |
| [O21. Schedule independent projections together](#o21-schedule-independent-projections-together) | All | llama.blood, Hex, project | Medium for parallel Transformer projections on Metal |
| [O22. Process four 400-point FFTs together](#o22-process-four-400-point-ffts-together) | Qwen, Whisper | Hex, C++, project | High for 400-point speech frontends |
| [O23. Pack real samples for 512-point FFTs](#o23-pack-real-samples-for-512-point-ffts) | Unified, TDT | Hex, C++, project | High for NeMo-style 512-point speech frontends |
| [O24. Reuse prediction state and vectorize projections](#o24-reuse-prediction-state-and-vectorize-projections) | Unified, TDT | Hex, C++, ggml, project | High for RNN-T and duration transducers |
| [O25. Avoid repeated window and token work](#o25-avoid-repeated-window-and-token-work) | Unified, Qwen, Whisper | Project, C++ | High for buffered streaming or byte-pair tokenization |
| [O26. Separate model ownership from session control](#o26-separate-model-ownership-from-session-control) | All | Project, Blood | High for native engines with a shared model and C callers |
| [O27. Keep encoder tables with the model](#o27-keep-encoder-tables-with-the-model) | Unified, TDT | Hex, project | High for buffered streaming with relative positions |

## 3. Implementation notes

### Qwen preview verification and reuse

#### O1. Verify preview tokens in batches

Generating one token at a time requires another pass over the decoder weights at each step. The [Qwen engine](../native/qwen/qwen.blood) saves raw token IDs from the last successful preview, even when the app hides preview text. A cancelled preview leaves the previous guesses available. The [decoder](../native/decoder/decoder.blood) appends guesses to the prompt and verifies them in parallel. Causal attention lets each row see only the preceding context and its own input. The last prompt row predicts the first token. Each appended row predicts the next.

The [Metal verifier](../native/compute/metal/kernels/decoder.metal) uses `dec_batch_q8` for the proposed rows. Its 8×8 tiles preserve the arithmetic and summation order of one-token decoding. Prompt rows can use the faster packed path in O8. `dec_argmax` returns one winning ID per row. The decoder accepts matches, keeps the target’s first correction and ignores later predictions that depended on the rejected token. When all guesses match, it gets one extra prediction. Advancing the valid key/value (KV) length only through confirmed inputs makes rollback cheap. End-of-sequence (EOS), repetition and output limits still apply.

The project combined llama.blood’s speculative acceptance logic, ggml’s numerical conventions and Koelony’s verification-cost observations. An early four-row prototype reduced median PCM-to-text time from 241.7 to 166.7 ms on 138 calls. In the [package breakdown](../bench/results/README.md#where-the-time-goes), 41 of 69 clips finished in the first pass. Blood averaged 1.23 additional passes per clip versus 13.70 for C++. The [verification cost study](../bench/tools/latency/dictation/README.md#verification-cost) separates scoring cost from the cost and quality of producing guesses. The idea also fits greedy Whisper or Canary decoding if the verifier can reproduce their token constraints. CTC and transducer models use different decoding loops.

#### O2. Keep the full preview

Previously the decoder dropped all guesses after token 32. Following speech.cpp’s approach, it now keeps the valid preview on the CPU up to the first EOS, invalid ID or output limit. [Batch limits](../native/weights/types.blood) bound GPU work independently of that list. The first pass checks up to 31 guesses plus one prediction, filling four eight-row tiles. Each continuation checks up to 15 more guesses plus one prediction.

On 16 development clips lasting 12–29 seconds, decoder passes fell from 1,073 to 213. Median / p95 final decoding time fell from 798 / 1,352 to 377 / 695 ms. This test used fixed drafts. The [24-clip held-out replay](#qwen-source-comparison) includes preview scheduling and the rest of the release path.

In a separate nine-configuration sweep on 25 long drafts, `(31, 15)` saved a median 5.45 ms per pair over `(32, 7)`. Its worst slowdown was 24.38 ms. Some wider batches saved more at the median but cost 94–118 ms on their worst inputs. Rejected guesses waste more work in a wider batch.

#### O3. Resume after a correction

A corrected token can leave most of a preview usable. The initial implementation in `dfae719` required two consecutive matches to resume guessing. On 69 fixed replays this reduced total passes from 218 to 168.

The [decoder](../native/decoder/decoder.blood) now accepts a single matching token within one position of the expected index, covering short insertions and deletions. Farther away it requires two consecutive matches. To avoid skipping ahead to a repeated phrase, `next_cursor` advances beyond the generated text only if the extra target prediction agrees too. Every proposed token still goes through O1. On a separate set of 117 finals, passes fell from 268 to 254. The [draft tests](../bench/tools/latency/native/drafts.blood) also exercise misleading repeats, truncation and invalid IDs.

#### O4. Reuse an exact audio match at release

The speech.cpp idea applies when a preview already represents **every submitted sample in the current utterance**. The native Qwen backend opts in through [`exact_preview`](../src/model.blood). An empty release by itself is insufficient. The [worker](../src/worker.blood) can reuse a completed result even after the caller read it, or wait for an exact preview already in flight. It gives the final a fresh revision and release timestamps. Extra audio, incomplete coverage or a failed in-flight preview requires a fresh pass.

In [13 recordings tested with both release APIs](../bench/tools/latency/dictation/README.md#verified-preview-tokens), all 26 completed matches needed zero new GPU submissions. Adding one sample forced a fresh decode in all 13 cases. In a separate in-flight check on the same clips, joining the active preview reduced median release time from 279 to 195 ms. A streaming preview with different context or decoding rules needs its own equivalence check before enabling this shortcut.

#### O5. Schedule previews around a busy worker

The [session](../src/session.blood) schedules a preview every 6,400 samples at 16 kHz when the worker is free. If a boundary passes during a decode, the next nonempty feed can catch up. A newer preview never interrupts the current one. Release can cancel a stale preview or wait for an exact match under O4.

In the [scheduling study](../bench/tools/latency/dictation/README.md#when-to-refresh-a-preview), a fixed 400 ms interval produced the first preview about 200 ms earlier than adaptive timing and cancelled fewer previews. The small difference in final latency was inconclusive.

#### O6. Cache complete acoustic chunks

A louder ending can change the normalization of earlier mel features. The [encoder](../native/encoder/encoder.blood) recomputes the normalized input and compares every float bit for bit. It reuses projections for consecutive identical, complete 100-frame chunks, stopping at the first difference. The retained inputs and projections have a 4 MiB budget. Positions and global attention still run over the whole recording.

An early 400 ms preview experiment reused about 71% of the one-second convolution chunks and saved 4.8 ms at the median on the final encoder pass. Transfer is less promising after Parakeet’s per-feature normalization, which changes earlier frames as the recording grows. A cache before normalization would need separate measurement.

#### O7. Cache the text before the audio

The [decoder header](../native/decoder/decoder.blood) keeps one causal tile of eight text tokens before the first audio placeholder. Reuse requires the same model identity and leading IDs, at least 20 prompt rows remaining after the tile and at most 1 MiB of KV data. A full tensor dump recomputes every row. Audio-dependent decoder state never carries across previews. A new utterance clears the cache.

The [attention kernels](../native/compute/metal/kernels/decoder.metal) keep prompt and step arithmetic distinct even with a nonzero past length. They zero the unused tail of the final tile. Tile alignment matters for both masking and speed. In a 69-clip timing probe, skipping eight rows saved a median 7.70 ms when it removed a full 16-row matrix tile (30 clips), versus 0.26 ms otherwise (39 clips). In a separate 55-case test the header alone saved a median 5.97 ms of GPU time. Short Whisper prompts that already attend to audio lack this reusable causal prefix.

### Metal matrix multiplication

#### O8. Pack half-precision activations once

For eligible Qwen projections with 17–512 rows, [`mm_pack`](../native/compute/metal/kernels/matmul.metal) rounds the input to half precision once and puts it in the lane order needed by the SIMD matrix instructions. `mm_packed_q8` computes a 16×16 tile per SIMD group, loading operands directly into registers. The decoder shares packed inputs across query, key and value projections and across the gate and up projections. The encoder reuses scratch space. Draft rows retain O1’s arithmetic.

The [host checks](../native/compute/compute.blood) require Q8_0 weights, input width divisible by 32, output width divisible by 16 and a weight block count that fits a 32-bit index. Unsupported shapes take the general path. Switching the inner indexing to 32 bits reduced time about 8% in a prompt kernel test. Encoder packing saved a median 3.54 ms of encoder time on 55 development clips, improving all 55. Combining the matrix changes with O7 saved a median 9.34 ms of GPU time on the same set, with 51 wins. Those medians describe separate comparisons and cannot be added.

#### O9. Select matrix kernels by shape

The [Metal bridge](../native/compute/metal/bridge.m) dispatches by input rows, width, alignment and weight type. The [kernels](../native/compute/metal/kernels/matmul.metal) follow ggml’s reduction order. Vector products (`mv_*`) cover single rows and narrow cases. Eligible batches through 16 rows use split reductions in float (`small_*`), starting at 2 rows for Q8_0, 3 for F16 or 6 for F32. Larger tiled products (`mm_*`) round operands to half and accumulate in float.

For 17–144 Q8_0 rows the general path can choose 24- or 16-row tiles to reduce padding. Beyond that range, extra weight reads can outweigh the savings. With 73–80 rows, five 16-row tiles cover 80 rows while three 32-row tiles cover 96. Which is faster is an open measurement question for Unified. Earlier Qwen tests saved about 11 ms on each of 44- and 70-row prompts. The optimized 9–16 row kernels won all 96 measured cases, with 48.25 million float values checked across the kernel tests. For single-row Q8_0 products with `k <= 512` (at most 16 Q8_0 blocks), `mv_q8_512` splits a 128-thread group into two 64-thread pairs computing four output columns each (eight columns per threadgroup, zero idle SIMD groups, bit-exact `mm_partial` reduction order), reaching ~259 GB/s on Whisper Base’s 28.2 MB output projection.

### Model-specific kernels

#### O10. Specialize single-token steps

[`dec_step_one`](../native/compute/metal/kernels/decoder.metal) processes eight cached keys and values per loop and handles the remainder in order. If the mapped Q8_0 query, key and value weights are adjacent and share a width, the [decoder](../native/decoder/decoder.blood) issues one wider vector product. Otherwise it keeps the projections separate. `dec_gate_pair` reduces pairs of gate and up columns together and writes the SwiGLU result directly.

On the 28-layer model at 76 context positions, the isolated attention step fell from 0.53 to 0.19 ms. An alternating 924-step test of all three changes measured 10.28 versus 9.55 ms per token. The benefit scales with the number of single-token steps left after O1.

#### O11. Fuse decoder work and prune unused outputs

[Qwen decoder kernels](../native/compute/metal/kernels/decoder.metal) combine residual addition with RMS normalization (`dec_rms`) and head normalization with rotary embeddings and half-precision KV writes (`dec_heads`). A contiguous per-layer KV cache with padded rows avoids separate prefix and tail dispatches. `dec_embed` reads the mapped embedding table directly. `dec_argmax` breaks ties by lowest token ID and returns four bytes per prediction in place of roughly 608 kB of logits.

In the [production graph](../native/decoder/decoder.blood), only prediction rows need the last layer’s feed-forward network and output projection. A full tensor trace also evaluates the skipped rows. Prompt attention uses the tiled path from 20 rows up. Proposed tokens always follow step arithmetic. A prototype that pruned the final feed-forward work saved about 25 ms on a long prompt.

#### O12. Bound convolution scratch and fuse encoder work

The [Qwen encoder](../native/encoder/encoder.blood) handles at most four convolution chunks at a time, keeping its convolution workspace near 76 MiB on the measured model. Attention and feed-forward projections reuse a work buffer. [`enc_conv0`](../native/compute/metal/kernels/encoder.metal) reads the unpadded mel input, handles boundaries and applies bias and GELU. `enc_flatten` combines the final convolution’s bias, activation and transpose. Short attention uses `enc_short` below 20 rows and `enc_attention` otherwise.

One development check matched 203 frozen tensors, about 11.1 million floats. Combining two 13-row output projections into a single 26-row product changed 26,622 of 26,624 outputs because it crossed the precision boundary in O9. The encoder keeps those projections separate.

#### O13. Batch relative positions by head

The [Conformer encoder](../native/conformer/encoder.blood) previously transposed the projected position table and issued eight products per layer. For more than 16 rows and at least 16 relative positions, [`pk_relative`](../native/compute/metal/kernels/conformer.metal) reads that layout directly and computes 16×16 tiles with heads on the third grid axis. Edge tiles shift inward to keep loads in bounds. Entire tiles outside the visible band can be skipped.

With all eight heads in one batch, 24 layers need 24 relative-position dispatches in place of 216. Small shapes retain the fallback and larger inputs can require several head batches. The [package GPU timings](../bench/results/README.md#gpu-time-and-memory) measured 22 ms per Unified call versus 33 ms for C++ across the whole model.

#### O14. Skip masked tiles and batch attention scores

TDT v3 uses a local radius of 256 frames. [`pk_attention`](../native/compute/metal/kernels/conformer.metal) skips 64-key tiles outside each eight-query group’s visible range. That bounds the key loop for long inputs. Unified uses the context required by its offline or buffered mode. Both paths share kernels, with a zero buffer for absent TDT biases.

The [score allocation](../native/conformer/encoder.blood) targets 64 MiB by grouping as many heads as fit. It always allocates at least one head, so a single large head can exceed the target. On the [33.84-second Russian TDT file](../bench/results/README.md#other-checkpoints), Blood took 116 ms of GPU time and 244 ms wall time at the median, compared with 175 and 260 ms for C++. These are whole-engine measurements. The [TDT correctness checks](../bench/tools/parity/tdt/README.md#compare-a-library) matched all 25 stock Metal cases, including 488 timed tokens.

#### O15. Tile subsampling and fold normalization

[Subsampling](../native/conformer/subsample.blood) processes strips of up to 128 output rows with an overlap at the boundary. This bounds the convolution workspace as input length grows. The [encoder](../native/conformer/encoder.blood) computes a scale and shift from the stored BatchNorm statistics when the model loads. [Temporal convolution and SiLU](../native/compute/metal/kernels/conformer.metal) apply them without a separate normalization pass.

Other fused operations combine spatial convolution with activation, flattening with layout changes, attention bias with KV conversion and gated activation with padding masks. A development comparison matched 781 frozen tensors, about 32.8 million floats. Specializing the score calculation at compile time changed its rounding. The runtime branch preserves the tested arithmetic.

#### O16. Reuse audio keys and values, fuse norms and pick greedy tokens on GPU

Whisper shares its mel frontend, Transformer components and byte-pair tokenizer with Qwen. [`whisper_im2col`](../native/whisperenc/encoder.metal) handles the end of a short window without copying a padded mel array. [`wh_norm`, `wh_cache` and `wh_tile`](../native/whisper/decoder.metal) fuse residual addition with register-cached LayerNorm (preserving `enc_residual` + `enc_norm` float rounding via explicit `volatile` intermediate stores against Metal fast-math reassociation), combine value bias with head-major `[head, capacity, 64]` binary16 KV cache writes (128 B vs 1,024 B stride), and split attention across keys. Language detection retains its separate full-precision path and reads only the contiguous language-ID slice of logits (`[lang_lo..lang_hi]`, 396 B instead of 207 kB).

The [graph](../native/whisper/graph.blood) keeps a reusable per-engine Metal workspace across windows and calls (zero per-window decoder allocations for prompts up to 17 rows), fuses adjacent Q8_0 `k` and `v` projections (`k.off + k.byte_len == v.off`) in both self- and cross-attention, and reuses cross-attention KV across tokens and fallback attempts. Keeping up to 17 rows in the output projection preserves the reference matrix path for long prompts.

For greedy decoding (`temperature == 0.0`, excluding diagnostic tensor traces), [`decode.blood`](../native/whisper/decode.blood) moves suppression bitsets, Whisper’s full `timestamps()` masking rules, first-equal argmax, log-partition (`avg_logprob`) and `<|nospeech|>` probability onto the GPU via two-stage online softmax (`wh_pick_part` across 32 threadgroups × 256 threads + single-SIMD `wh_pick_finish`, ~8.5 µs total) and `wh_prob`. The GPU writes each chosen token ID straight into `s.ids` and updates the three-word timestamp state on device, reducing per-token host readback from 207 kB to 16 bytes and allowing `compute.Pipeline` (O20) to overlap step `t+1` on the GPU while the CPU inspects step `t` and checks EOS. On prefill when `temperature_inc > 0.0`, `wh_copy` saves the last prompt row’s logits on GPU so fallback retries (`temperature > 0.0`) keep the exact CPU `mt19937` sampler.

The [compression test](../native/whisper/compression.blood) counts DEFLATE bits using miniz rules without materializing a compressed output buffer. Across all 27 public cases, Blood matched `metal.jsonl` identically (`27/27`, max absolute drift `1.79e-7` on `avg_logprob` and `1.19e-7` on `no_speech_prob`). In paired M4 Pro benchmarks on `0eb0d1e` ([raw trials](../bench/results/whisper-0eb0d1e.tsv)) and interleaved before/after comparisons against `c4da65c` and `transcribe.cpp` v0.6.0 (0 text diffs):

| Workload (Whisper Base) | Prior Blood (`c4da65c`) | After `0eb0d1e` | `transcribe.cpp` | Change vs prior / C++ |
|---|---:|---:|---:|---|
| 35 English files (`en`, 6 rounds in TSV) | 50.10 ms (dec 15.72, 88.8×) | **45.16 ms** (dec **10.76**, **99.8×**) | 56.61 ms (dec 22.17, 78.6×) | −33.5% dec (4-rd pair) / **26.8% faster** (206/210) |
| 35 English files (`auto`, 6 rounds in TSV) | 49.44 ms (dec 16.51, 88.6×) | **42.97 ms** (dec **11.22**, **104.8×**) | 57.01 ms (dec 26.66, 76.6×) | −32.4% dec (4-rd pair) / **36.7% faster** (210/210) |
| `jfk-en` (11.0 s, 20 pairs) | 60.37 ms (dec 28.49) | **47.84 ms** (dec **17.54**) | 66.22 ms (dec 35.91) | −38.4% dec / **1.38× faster** (20/20) |
| `es-auto` (9.72 s, 20 pairs) | 69.81 ms (dec 37.58) | **51.84 ms** (dec **21.96**) | 79.34 ms (dec 48.71) | −41.6% dec / **1.53× faster** (20/20) |
| `dots-en` (35.33 s, 2 windows, 20 pairs) | 223.88 ms (dec 161.75) | **150.20 ms** (dec **91.41**) | 236.86 ms | −43.5% dec / **1.58× faster** (20/20) |
| Paced dictation `en` (12 clips × 2 rounds) | 74.49 ms (p95 120.19) | **71.72 ms** (p95 **99.89**) | 85.52 ms (p95 119.15) | 18/24 vs prior (−9.13 ms) · 22/24 vs C++ (−16.75 ms) |
| Paced dictation `auto` (12 clips × 2 rounds) | 78.37 ms (p95 127.12) | **65.04 ms** (p95 **92.87**) | 92.57 ms (p95 114.95) | 21/24 vs prior (−15.94 ms) · 22/24 vs C++ (−28.41 ms) |

#### O17. Map weights directly into Metal

The [Metal bridge](../native/compute/metal/bridge.m) maps each GGUF file read-only, rounds to the system page size and wraps it in a shared `newBufferWithBytesNoCopy` buffer. Releasing the storage unmaps the file. With `no_mmap`, the bridge reads directly into a shared Metal allocation. This avoids a second full weight copy. An earlier mapping approach showed a first-access stall of at least 170 ms in development.

C23 `#embed` includes seven Metal source files in the build. The bridge compiles them when opening the GPU and caches pipeline states and binding information. Peak [resident process size](../bench/results/README.md#gpu-time-and-memory) in the short Qwen test was 50 MiB for Blood and 382 MiB for C++. These figures omit some mapped and GPU memory and cannot establish total memory savings.

#### O18. Maintain bounded Metal weight residency

In offline capture, [the session](../src/session.blood) signals the worker when input crosses a 400 ms boundary and calls [`Checkpoint.prepare()`](../native/engine/checkpoint.blood), which invokes `asr_prepare` across all Metal checkpoints (Qwen, Unified, TDT, Whisper and Cohere; no-op for CPU-only TinyASR). Inside [`bridge.m`](../native/compute/metal/bridge.m), `MTLResidencySet` activates lazily on the first GPU submission or `asr_prepare` (not at `asr_map_file`, so one-shot CLI runs add zero startup threads or residency overhead), refreshes weights on a gentle keepalive timer (1 s) across speaking pauses so both Blood `Session` and direct C ABI callers stay hot, calls `endResidency` after a bounded 120 s idle timeout or on `dealloc`, and skips residency if a weight buffer exceeds 25% of `device.recommendedMaxWorkingSetSize` or current Metal allocations exceed 50% of it, limiting memory pressure on smaller Macs.

In earlier Unified testing rotating all six orders of C++, Blood and Blood with the hint, preparation saved a median 12.7 ms per pair (59/70 wins), and a Qwen pilot cut submission-to-GPU-start wait from ~41 to 4 ms. Extending bounded residency to all Metal checkpoints (`c4da65c`) cut Cohere 2.0 paced-dictation `encode_ms` from 136.9 to 68.0 ms and flipped paced dictation against `transcribe.cpp` from 3/24 to 24/24 Blood wins (median 101 vs 135 ms via native `.native/bin/replay` and 90 vs 127 ms via the C ABI, with zero diffs).

#### O19. Reuse one large scratch buffer

The [GPU object](../native/compute/metal/bridge.m) can retain one spare scratch buffer up to 80 MiB when its last user releases it. A later request can reuse the spare if it fits. Larger allocations are transient. The 80 MiB limit applies only to that spare. Live tensors, weights and command buffers have separate lifetimes.

In a Qwen development test, new Metal allocations per utterance fell from 97.6 to 8.2 MiB. The combined wait after submission and between encoder and decoder fell by a median 2.23 ms per pair, with 95 wins in 96. The allocation call itself accounted for only about 0.055 ms of the difference.

#### O20. Pipeline GPU submissions

[`compute.Pipeline`](../native/compute/compute.blood) submits the next command buffer before waiting on the preceding one. The CPU can encode work while the GPU runs the previous batch. The pipeline drains on completion, required readbacks and early exits. Qwen typically batches two layers at a time and submits a single-token decoder step in one buffer. The Conformer encoder groups up to four layers, using smaller batches for tracing or long inputs. The [Whisper encoder](../native/whisperenc/encoder.blood) pipelines the fused conv stem and per-layer blocks (cutting nine synchronous submits per 30 s window down to one drain and reducing inter-batch encoder gaps from ~1.22 to 0.03 ms), while the [Whisper greedy decoder](../native/whisper/decode.blood) and [Cohere decoder](../native/cohere/decoder.blood) pipeline consecutive token steps (cutting Whisper’s inter-step GPU idle gap on `jfk-en` from 0.383 to 0.001 ms/step).

Smaller batches limit the time a cancelled preview can hold up a final result. A Unified pilot reduced preview lag from 64 to 44 ms on 11 clips. In the [package comparison](../bench/results/README.md#qwen-live-transcription), both engines were still previewing at release in 25 pairs. The median wait for the final to start was 4.4 ms for Blood versus 168 ms for C++. This includes worker and cancellation behavior.

#### O21. Schedule independent projections together

The [bridge](../native/compute/metal/bridge.m) supports a concurrent compute encoder (`g.overlap()`). In the [Qwen](../native/decoder/decoder.blood) and [Cohere](../native/cohere/decoder.blood) decoders, `e.independent()` allows a dispatch to share a scheduling group when its inputs were ready before the group and its writes are disjoint—such as query, key and value projections, gate and up projections, and separate prompt and draft work.

Dependent reads still need a buffer barrier. Removing unnecessary barriers saved about 7 ms in an 18-clip Qwen development test. Actual overlap depends on GPU resources and matrix shape: in Whisper, `g.overlap()` + `e.independent()` overlaps Q/K/V in the [encoder](../native/encoder/encoder.blood) (when `packed` is absent) and overlaps cross-attention KV projection/cache writes with LayerNorm and Q during decoder prefill, whereas single-token Whisper decode steps stay on a serial encoder (`s.gpu.begin()`) because ~78 explicit `MTLBarrierScopeBuffers` barriers per step cost ~24 µs/step (~3.6 ms on `dots-en`) compared with serial hazard tracking.

The [Conformer encoder](../native/conformer/encoder.blood) groups its query, key, value and position projections. The projected positions have their own buffer because the value projection occupies the space they used before. See O27 for timings.

#### O27. Keep encoder tables with the model

The [Parakeet engine](../native/parakeet/engine.blood) computes the folded BatchNorm coefficients and one position table at load, where every encode used to rebuild both. A table for a smaller radius is the middle of a larger one, so one table of radius 256 serves live windows, local TDT attention and clips up to about 20 seconds. Longer Unified clips still build their own. The tables take 2.3 MB.

[Throughput](../bench/throughput.py) compared builds from before and after this change and O21’s projection groups, in nine rounds on an M4 Pro. [Latency](../bench/latency.py) replayed the clips at speaking speed in three. See the [full results](../bench/results/README.md#parakeet-after-010) for conditions and transcribe.cpp timings.

| Workload | Before, median | After, median | Total time |
|---|---:|---:|---:|
| Unified files, 35 clips | 38 ms | 37 ms | −3.6% (−4.2 to −2.0% by round) |
| Unified stream, unpaced, 35 clips | 491 ms | 476 ms | −6.6% (−8.8 to −5.6%) |
| TDT files, 10 clips | 89 ms | 87 ms | −1.0% (−2.5 to +0.4%) |
| Unified live, wait after speech, 35 clips | 57 ms | 54 ms | No clear change (shorter in 53 of 105 pairs) |

All text matched the previous build and transcribe.cpp. Traces of 10 Unified files, 5 Unified streams and 9 Ultra files matched the previous build bit for bit.

### Audio features, transducers and tokenization

#### O22. Process four 400-point FFTs together

[`power400`](../native/encoder/mel.blood) processes four overlapping frames in `f32x4` lanes. It precomputes the 400 roots and evaluates 13 of 25 bins at the real-input leaves, reconstructing the rest by conjugate symmetry. Later stages retain the reference operation order because quarter-turn rounding can break that shortcut.

A development comparison on the Qwen frontend improved median warm mel time from 503 to 221 µs and cold time from 523 to 277 µs. All 270 pairs were faster and about 9.68 million mel values matched bit for bit. Whisper uses this frontend too.

#### O23. Pack real samples for 512-point FFTs

Parakeet’s [`power512`](../native/conformer/mel.blood) packs even and odd samples into a 256-point complex FFT. Two frames share `f64x2` operations through the transform. It rounds to float at the same point as the reference, then accumulates sparse mel filters in paired `f32x2` lanes. The frontend and [position table](../native/conformer/encoder.blood) use the platform’s single-precision math functions to match the reference.

The development checks matched 3.20 million mel values and 277,504 positional values. Computing sine and cosine separately had changed 2,434 entries by one unit in the last place. The conversion point and math functions both affect reproducibility.

#### O24. Reuse prediction state and vectorize projections

The [RNN-T network](../native/rnnt/network.blood) unpacks predictor and joint weights to contiguous CPU floats at load time. The [decoder](../native/rnnt/decode.blood) keeps the candidate prediction and projection ready through blank frames, including across chunk boundaries. It swaps candidate and committed state when a symbol is emitted.

In [the SIMD kernels](../native/rnnt/kernels.blood), `dot_pair` shares each input load across two output rows, with bounds checks outside the inner loop. `project_four` uses a weight read for four consecutive Unified frames. TDT can jump over frames, so it skips this grouping. On three Unified fixtures, grouping reduced passes over the encoder projection weights from 137 to 38. Paired dot products saved about 12 ms on the 33.84-second TDT development file. Large products split their rows across the available CPU threads, so one core does not read all the weights. Each row keeps its own accumulators, so the split never changes a bit.

#### O25. Avoid repeated window and token work

Unified’s [`AudioWindow`](../native/parakeet/stream.blood) compacts samples only when it runs out of append space. Direct streaming can drop consumed audio. When a chunk emits no new IDs, the decoder returns the cached string and avoids a detokenization pass. In one trace, 46 of 68 chunks had no new symbols.

For Qwen and Whisper, the [byte-pair tokenizer](../native/weights/bpe.blood) compiles merge rules into a map keyed by token pairs and builds a byte lookup table at load time. Linked symbols and a priority queue let each merge update only affected neighbors. This targets repeated tokenization work in prompts and vocabulary hints.

### Session control, model loading and the C interface

#### O26. Separate model ownership from session control

One [worker](../src/worker.blood) owns inference for a session. A mutex protects job selection, audio transfer and result delivery. A live full-prefix job can clone audio under that lock. Inference runs outside it. An atomic stop signal interrupts stale work, and the utterance ID prevents a late result from reaching the next recording.

The [C ABI](../abi/model.c) serializes access to a model’s Blood handle with a per-model mutex. A thread-local depth counter makes nested calls try the lock without waiting, avoiding deadlocks between callbacks. C metadata reads bypass the lease. An early concurrent-read test went from 1,396 failures in 2,048 attempts to zero. See [ABI checks](../bench/tools/compatibility/abi/README.md) for the independent client tests.

The [checkpoint reader](../native/engine/checkpoint.blood) starts with up to 128 KiB and expands only as needed. The [GGUF parser](../native/weights/parse.blood) indexes metadata once and borrows entries from the header. A Qwen development parse took about 19 ms. Separately, moving from Blood 0.0.25 to 0.0.26 (`648ac3a`) saved about 5 ms on Qwen offline and 1.7 ms on Unified offline in an alternating build test. Compiler effects belong in the benchmark baseline.

## 4. Rejected and deferred approaches

These decisions reflect the workloads tested here. The two external reports are leads from the original review. They carry less weight than experiments with the same checkpoint, device and scoring rules.

### Recognition and scheduling

| Attempt and origin | Model | Outcome and reason |
|---|---|---|
| [Finish on a pause](../bench/tools/latency/dictation/README.md#can-a-pause-predict-the-final-text) · project, Hex | Qwen | Speech resumed after 156 of 206 triggers. No completed candidate covered the full input. Skipping the tail changed 4 of 42 surviving candidates. In one case 60 ms changed “team” to “添”. Keep early text provisional. |
| [Adaptive preview schedule](../bench/tools/latency/dictation/README.md#when-to-refresh-a-preview) · Hex, project | Qwen | Adaptive won 40 of 69 pairs against 400 ms. The speaker-resampled range included a slowdown. It delayed the first preview and cancelled more work. Keep O5. |
| [Five-bit weights](../bench/tools/latency/dictation/README.md#five-bit-weights) · Koelony, C++ | Qwen | Q5_0 and Q5_K_M ran faster in stock Metal. Mixed errors rose from 43 to 48 and 63 per 886 units. Both lost English words and switches. Keep Q8_0. |
| [DFlash and DFlash2](../bench/tools/latency/dictation/README.md#alternative-draft-models) · wilsonzheng0327, Koelony | Qwen | The first draft’s vocabulary excluded 37 of 945 generated token occurrences. DFlash2 covered the vocabulary and won 60/69 and 42/48 offline pairs on an older decoder. It added memory and slowed a live prototype that already had preview guesses. Retest offline separately. |
| Smaller ASR model as drafter · external mlx-qwen3-asr report | Qwen | The reported 0.6B → 1.7B pipeline paid for two audio encoders and ran at about half the target-only speed. A shared-encoder design would be a different experiment. |
| Nearest-pair or unrestricted single-token matching · speech.cpp, project | Qwen | The nearest pair led to more batches with zero accepted guesses. Unrestricted single tokens added 108–119 passes in repeated-phrase tests. O3 limits distant jumps. |
| Wider draft batches · project | Qwen | Widths up to 96 reduced calls but made some corrections much slower. The `(63, 31)` combination raised p95 from 468 to 539 ms on 25 long drafts. See O2. |
| [Decode 100 ms of silence after idle](../bench/results/README.md#qwen-after-a-ten-second-pause) · Koelony, project | Qwen | After ten seconds idle the warm-up saved a paired median 62 ms to first text, cost 136 ms during capture and delayed the stable opening and final slightly. Leave it off. |
| [Use the streaming result by default](../bench/results/README.md#unified-repeat) · C++, project | Unified | The streaming text differed from a full pass on 29/35 recordings, six after normalization. One changed “Edison” to “Addison”. Keep `.Stream` optional. |
| Reuse normalized frames and token projections · project | Unified | None of 21,712 normalized frames matched between growing windows in a trace. Only one of 40 offline tokens repeated. Revisit earlier processing stages if profiling warrants it. |
| Core ML on the Neural Engine · external soniqo.audio report | Qwen | The external comparison favored an MLX configuration over a padded Core ML graph. Precision and execution paths differed. A local trial would need matched accuracy and duration distributions. |

### Kernels and runtime

| Attempt and origin | Model | Outcome and reason |
|---|---|---|
| One tiled product for prompt and guesses · project | Qwen | Ordinary clips matched, but half-precision staging changed scores and flipped the winning ID from 118121 to 35946 in a 17-row near tie. Use the split arithmetic in O1. |
| Four-column, barrier-free `mv_q8` · llama.blood | Qwen | Slower on the output head, down and output projections on the M4 Pro. It changed 111,330 of 151,936 tested scores. |
| 64×64 tiles and a separate tail · llama.blood, project | Qwen | On eight layers at 70 rows, the split run took 15.12 ms, a 32-row tile took 14.42 ms and a 24-row tile took 10.97 ms. Extra dispatches and padding both matter. |
| Direct 16×16 products and larger accumulator layouts · project | Qwen | The best unpacked variant was 5.6–7.4% slower. Larger layouts showed much steeper regressions. Packing activations once in O8 worked better. |
| Three prepacked half-weight layouts · project | Qwen | Each ran slower than reading Q8_0 weights directly. Expanding weights increases memory traffic on every pass. |
| Merge head normalization into attention, force unrolling or clamp keys · project | Qwen | Fusion regressed at four tested context lengths. Forced unrolling gave no measurable gain. Clamping changed 57,344 outputs. O10 handles the remainder explicitly. |
| More packed Q8_0 tile variants · project | Qwen | A follow-up checked 64 configurations including the current one at 49, 76, 86, 97, 120 and 224 rows. All checked outputs matched. The best average relative time was 98% of the current path, with mixed results by shape. No further change was selected. |
| Apply the packed Qwen path broadly · project | TDT | Long TDT files slowed down without a consistent gain elsewhere. Keep the shape-specific path in O9. |
| Smaller changes · project | Qwen, Unified | Device-only audio handoff, vectorized argmax, cached mel tables, fewer position dispatches, shorter preview readback and first-layer projection reuse saved little or gave noisy totals. A custom logarithm also changed results. A CPU transducer thread pool added coordination costs. |
| Whisper attention/barrier variants · project | Whisper | Narrower `wh_attention` threadgroups (512 cross / 128 self vs 1,024) slowed `dots-en` decode from 98.6 to 105.9 ms and shifted softmax rounding enough to diverge on `zh-long-auto`’s 5-tier temperature fallback. Split-K cross-attention (`wh_cross_part` + `wh_cross_reduce`, 64 threadgroups) stayed bit-exact but added 6 dispatches/step and slowed `dots-en` by ~1.0 ms. Halving `mv_q8` to 64 threads without raising columns per threadgroup was flat/slower; `mv_q8_512` (8 cols/TG) won instead. Using `g.overlap()` on 1-token Whisper steps lost ~24 µs/step (~3.6 ms on `dots-en`) to ~78 explicit `MTLBarrierScopeBuffers` barriers vs serial `g.begin()`. |

## 5. Measurement lessons

1. **Count the extra prediction.** The [verification sweep](../bench/tools/latency/dictation/README.md#verification-cost) took 10.85 ms at one position, 14.12 at eight, 19.69 at nine and 22.61 at sixteen. An extra row can cost an entire tile. Tune guesses plus the target prediction together. Recheck O7 whenever matrix tile sizes change.
2. **Separate queueing and execution.** Log submission, GPU start and GPU end separately. In one 13-pair probe, idle gaps of at least 250 ms coincided with about 10 ms more encoder GPU time. Other long gaps increased the wait before execution. Treat power state and memory residency as hypotheses until measured directly.
3. **Compare the arithmetic at the point of divergence.** Metal fast math can change a winning token even if most text matches. Qwen’s `dec_rms` and `dec_add` preserve intermediate rounding with explicit fused multiply-adds. Whisper’s `wh_tile` stores a rescaled partial before adding the next tile. Conformer’s `pk_score` retains a runtime branch. Check the platform math functions and FFT conversion points in O22–O24 too.
4. **Check model conventions against actual checkpoints.** The [Qwen prompt](../native/qwen/prompt.blood) resolves `<asr_text>` by its vocabulary entry. In the [tested GGUF](../native/weights/parse_tests.blood), ID 151704 has ordinary token type 1. The audio-only rotary coordinates coincide, allowing split-half rotation. The encoder attends over the recording, so an earlier acoustic projection and an earlier attention result have different reuse conditions.
5. **Measure what the user can keep.** In the [400 ms study](../bench/tools/latency/dictation/README.md#when-to-refresh-a-preview), 56/69 first previews started with a different scoring unit from the final. “我哋嘅” led 37 of them. Report the first stable words, retractions and final latency alongside first text. Record whether inference ran during speech, whether partial results were displayed and what triggered release. A 20 ms polling interval can obscure smaller differences.
6. **Count missed speech when filtering noise.** In the [silence study](../bench/results/accuracy.md#what-gets-through-and-what-gets-lost), Silero suppressed all 35 unwanted outputs on silence, synthetic noise and desk sounds. It also rejected 11 of 7,060 short Cantonese recordings, including five that transcribed perfectly. These checks ran outside the engine. A detector’s operating point depends on the application.
7. **Keep timing and correctness controls separate.** Reverse run order, keep stalls, vary clip lengths and release timing, and report medians and tail latency. Pair against the same device and reference backend. CPU and Metal can disagree. For exact decoding, check intermediate scores, EOS and error outcomes as well as text. Human references still matter when both engines agree on an error.

## 6. Open questions

These are experiments to consider. Estimates from kernel tests do not establish an end-to-end benefit.

| Candidate | Model | What would justify adopting it? |
|---|---|---|
| 1. Compare 16-, 32- and 64-row products and K-slice register prefetching | Unified, TDT, Whisper | Measure the trade between fewer weight reads and padding in O9 for 73–80 rows, long Conformer files and Whisper’s 1,500–3,000-row encoder projections (leaving short Qwen prompts on the 16/24-row tiles from section 4). Test 64×64 tiles with padded shared-memory strides and K-slice register prefetching inside `mm_tile` across Q8_0 and F16 reductions while preserving exact reduction order. |
| 2. Reuse encoder workspace and precompute position projections | Unified, TDT | O27 covers the static tables. Measure per-call allocation, startup, retained memory and exact outputs across different windows. |
| 3. Resolve block offsets, pipeline IDs and Metal function constants once | All | Profile GGUF lookups and per-dispatch kernel lookup (Metal `NSString`/`@synchronized` dictionary lookup in `asr_dispatch` and CUDA name lookup) before replacing them with pre-resolved handles. Test `MTLFunctionConstantValues` for fusing bias and activation epilogues into matrix stores without duplicating kernels, checking rounding on each specialized kernel (see O15). |
| 4. Fuse contiguous QKV, temporal activation or register-cached residual normalization | Unified, TDT, Whisper, Qwen | Check each candidate independently. Whisper’s decoder already ships fused register-cached residual + LayerNorm (`wh_norm`, O16); test the same pattern for `enc_norm` (where `d / 4 <= 256` fits one `float4` per thread) and `enc_residual` + `enc_norm` on Whisper/Qwen encoders and Unified/TDT projections. Verify checkpoint layout, window masks, boundaries and `float4` reduction order on all affected models. |
| 5. Batch likely blank frames and cache the initial predictor state | Unified, TDT | Compare speculative output projection, packed CPU weights and cached state separately. Include symbol bursts, duration jumps, streaming resets and memory costs. |
| 6. Fuse multi-row gate and up projections or output projection and argmax | Qwen | Compare tile order and double-buffered input staging on representative prompt lengths. Preserve O1’s exact predictions and keep diagnostic readbacks available. |
| 7. Retune `dec_batch_q8` and replace per-threadgroup `mm_position` ramps | Qwen, All | Earlier microbenchmarks suggested 4.5–5.7% lower verifier time; repeat on real draft lengths with corrections and check the full release path. Separately, probe the 8×8 `simdgroup_matrix` lane layout once at startup (`lane_map`) and pass it via function constants to remove `mm_position`’s 256 B threadgroup memory and barrier from every threadgroup of `mm_packed_q8`, `mm_pack`, `mm_small` and `dec_batch_q8` (bit-exact, raising occupancy on 32-thread `mm_packed_q8`). |
| 8. Evaluate DFlash2 on long offline files | Qwen | Use the current decoder on unseen clips over ten seconds. Include draft computation, loading, memory, punctuation, language switches and EOS. Compare against the single-model path. |
| 9. Overlap independent projections in the Qwen encoder | Qwen | Whisper’s encoder and greedy decoder now ship O20 pipelining, reusable decoder buffers, head-major KV, fused `k+v`, `wh_norm` and GPU greedy picking (O16/O20/O21; narrower `wh_attention` widths and split-K cross-attention were rejected in section 4). Test switching Qwen’s encoder (`native/encoder/encoder.blood`) from `g.begin()` to `g.overlap()` when `packed` is absent (already wired for Whisper via `e.independent()`), checking cancellation responsiveness, barrier cost on short vs long prompts, and frozen encoder traces. |
| 10. Replace `enc_attention` with register-resident tiled attention | Whisper, Qwen | Upgrade `enc_attention` from eight queries per threadgroup with threadgroup-spilled scores to 128 queries per threadgroup with padded K/V shared-memory tiles and register-resident online softmax using the startup `lane_map` XOR masks (as in `whisper.blood`’s `attn_enc`). Test `half` Q and 32- vs 64-key tiles against frozen Whisper and Qwen encoder traces and end-to-end accuracy. |
| 11. Split long offline recordings at silence pauses and batch-decode lanes | Whisper, Qwen | Cut long offline audio (>30 s) at the quietest 200 ms energy pause near even splits (or Silero VAD boundaries) and decode up to eight lanes together per weight read using slotted KV caches and existing 2–8 row Q8_0 batch kernels (`dec_batch_q8`/`small_q8_block`), as an opt-in offline mode when cross-window carry (`condition_on_prev_tokens`) is off. Because altered window boundaries break exact `transcribe.cpp` parity, justify adoption with both multi-minute throughput and human-reference WER — especially checking whether chunked lanes avoid Qwen’s error jump above two minutes (4.85% → 17.49%). |
| 12. Cohere CTC-drafted speculative verification (`ts.ctc` head) | Cohere | Use the checkpoint’s built-in `ts.ctc.weight` / `ts.ctc.bias` head on encoder block 8 (`stt.cohere_v2.ctc.token_to_label` maps 16,180 of 16,384 decoder tokens to 14,964 CTC labels) to produce a full-utterance CTC draft in one matmul, then batch-verify with `dec_batch_q8` (O1) and O3 resume-after-correction for 100% bit-exact greedy parity on both files and dictation. Before adopting, measure layer-8 CTC greedy token agreement against `<\|pnc\|>` (punctuated and cased) decoder outputs and find the clip-length break-even against reading the 46–77 MB F32 `ts.ctc.weight` matrix (especially for 10–60 s files where decode dominates). |
| 13. Live-preview speculative verification (O1–O4) on Cohere and Whisper | Cohere, Whisper | Enable `.Periodic` live previews with draft verification (O1–O3) and O4 exact-match reuse in `.Live` dictation mode as an opt-in UX/latency mode. Measure release latency savings and retraction rate against the trade-off of background GPU work and power draw during speech, given Cohere Nano and 2.0 already achieve ~50 ms and ~90–101 ms offline paced latency (and Whisper Base ~65–72 ms) without speculative previews. |

## 7. Sources and reproduction

This catalog began with an audit of 76 project sessions. It covers engine work through `3be41cc` and the benchmark presentation in `258156f`. The implementation notes include development measurements from those sessions. Treat them as historical observations when no raw data is linked. Measurements from different builds, modes and workloads cannot be added together.

- **Code and design sources.** [THIRD_PARTY.md](../THIRD_PARTY.md) identifies the revisions and contributions of llama.blood, Hex Blood, transcribe.cpp, miniz, ggml and llamafile. [PLAN.md](PLAN.md) links the speech.cpp [draft decoder](https://github.com/nyosegawa/speech.cpp/blob/94dd8f5fa0d622f88068a090306c3a88553d2dce/src/families/qwen3-asr/decoder.cpp#L73-L153) and [release logic](https://github.com/nyosegawa/speech.cpp/blob/94dd8f5fa0d622f88068a090306c3a88553d2dce/tools/common/utterances.cpp#L337-L348) and describes [Koelony’s verification experiments](https://koelony.com/blog/zh-hk/qwen3-asr-cuda-engine-rtx-3080-ti/). The original review also credited [Vein](https://github.com/AidenGeunGeun/Vein) for the file-mapping investigation. [whisper.blood](https://github.com/Heman10x-NGU/whisper.blood/tree/504c2b633eeab9fbd8d55aac74b3d63343b93179) informed the Whisper and Metal open questions in section 6 (GPU token picking, silence-cut multi-lane batching, startup `lane_map` probing, function constants, register-tiled encoder attention and K-slice prefetching).
- **Paired timings.** From the repository root, run `python3 -B bench/results/summary.py` for [transcribe.blood 0.1.0 alpha](../bench/results/README.md#reproduce). Group by dataset, retain both run orders, and compute each build’s median and nearest-rank p95 over the times in that group.
- **Exactness.** The [draft verifier](../bench/tools/latency/native/drafts.blood) compares one real preview and nine synthetic drafts with greedy decoding through EOS. It captures scores without disabling the final-layer pruning in O11. The [instructions](../bench/tools/latency/dictation/README.md#verified-preview-tokens) include a sample invocation. Across 90 cases with 0.6B and 1.7B checkpoints, Cantonese and automatic language selection, all 1,384,136,960 next-token scores matched bit for bit. The [verifier’s regression tests](../bench/tools/latency/native/drafts_tests.blood) also detect changed scores with unchanged winning IDs, missing rows and shifted steps. A separate 70-case cached run matched 421,926,272 scores. The [frozen checks](../bench/tools/parity/qwen/verify.py) matched 533 tensors against stock Metal across feature, matching draft, stale draft and PCM inputs.
- **Additional checks.** See the [public accuracy sets](../bench/results/accuracy.md), [session regression tests](../src/session_tests.blood), [TDT checks](../bench/tools/parity/tdt/README.md), [Whisper checks](../bench/tools/parity/whisper/README.md) and [C ABI comparison](../bench/tools/compatibility/abi/README.md).
