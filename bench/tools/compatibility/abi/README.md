# transcribe.cpp v0.6.0 C ABI checks

Run from the project root on Apple Silicon or Linux (CUDA) with Python 3.9+, Clang and the
stock headers and build under `.bench/cpp`. The default checks need no recordings
or weights. Add `--include path/to/include` to check a packaged header tree.

```sh
lib=.native/bin/libtranscribe.dylib
python3 -B bench/tools/compatibility/abi/check.py "$lib"
python3 -B bench/tools/compatibility/abi/check.py "$lib" --metadata-only
```

Omit the dylib to run stock alone. Each case runs in a fresh process with just
one provider. Clang derives all 171 function pointer types, constants, records
and field checks from the pinned upstream umbrella header. Mach-O exports carry
names only. The C client calls through those types and checks declarations in
the candidate headers when supplied.

The metadata pass checks checkpoint headers and masked backend errors without
inference. Two threads also compare tokenizer IDs against a serial result on
each shared Qwen and Whisper model. It uses `.bench/models/{hk17,unified}.gguf`
and `.bench/models/{tdt,whisper}.gguf`. Select a subset with `--models`.
Inference also needs the checksummed Phase 0 corpus. Use `--backend cpu` for
stock CPU checks. The default is Metal on macOS and CUDA on Linux.

```sh
python3 -B bench/tools/compatibility/abi/check.py "$lib" --models qwen unified tdt whisper
python3 -B bench/tools/compatibility/abi/check.py "$lib" --models vad --metadata-only
python3 -B bench/tools/compatibility/abi/check.py "$lib" --models vad --backend cpu
```

The [Silero](../../../../native/silero/README.md) check uses `.bench/models/vad.gguf`
and generates its own audio. It covers role selection, partial frames, option
validation, cancellation, resets and the lifetime of the last result.

This runs stock first and compares the candidate against it. For separate runs,
add `--snapshot path/to/stock.json` to both commands, omitting the dylib on
the first. Keep the backend, inputs and headers fixed. Snapshots compare
deterministic observations including text, timestamps, token IDs and stream
revisions. Optional features are exercised when advertised. Timings are
checked for API behavior only and excluded from comparisons.

transcribe.cpp can't stream Qwen or TinyASR, so those have [their own test](../../../../abi/tests/live.c).
Pass a model, a language (or `""`) and a 16 kHz mono PCM16 WAV. Linux builds already have the `.0.6` link.

```sh
ln -sf libtranscribe.dylib .native/bin/libtranscribe.0.6.dylib
clang -std=gnu23 -I.bench/cpp/source/include abi/tests/live.c "$lib" -Wl,-rpath,"$(dirname "$lib")" -o .native/bin/live
.native/bin/live .bench/models/hk17.gguf "" .bench/cpp/source/samples/jfk.wav
```
