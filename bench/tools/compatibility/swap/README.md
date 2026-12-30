# Verify a v0.6.0 library swap

On an M4 Pro running macOS 27.3, the [packaged dylib from `c81a4de`](../../../../RELEASE_NOTES.md#verify-this-build) matched stock Metal in all nine cases below. All 54 C and Python launches loaded the intended library, including rollback. The [TypeScript, Rust and Swift checks](../bindings/README.md) covered another 45 launches.

Run from the repository root on Apple Silicon with Clang and Python 3.13. Use the [Phase 0 setup](../../../shared/README.md#reproduce-phase-0) for the pinned upstream checkout, stock dylib, audio and Q8_0 weights. Set `pkg` to the [unpacked package](../../../../packaging/INSTALL.md#verify-and-unpack).

Start with one Cantonese–English recording. The first command checks the two stock clients on CPU. The second runs stock, candidate and stock again on Metal.

```sh
python3.13 -B bench/tools/compatibility/swap/check.py --reference --case qwen
python3.13 -B bench/tools/compatibility/swap/check.py --candidate "$pkg/lib/libtranscribe.dylib" --case qwen
```

Omit `--case` for Qwen with and without a language hint, Unified buffered streaming and Unified offline. Add the [TDT](../../parity/tdt/fixtures.py) and [Whisper](../../parity/whisper/fixtures.py) checkpoints for all nine cases.

```sh
python3.13 -B bench/tools/compatibility/swap/check.py --candidate "$pkg/lib/libtranscribe.dylib" \
  --tdt .bench/models/tdt.gguf --whisper .bench/models/whisper.gguf
```

Each launch writes a JSON record to stdout. Passes and failures go to stderr. A failed comparison exits nonzero. The records include SHA-256 digests, loaded images, model and version metadata, the missing-model error, text, language, timestamp rows and every stream update. The test compares the two clients, the replacement and the rollback to stock. Token probabilities are excluded. Library timing fields are checked for valid values only.

The [C app](client.c) links once against stock with an `@rpath/libtranscribe.0.6.dylib` dependency. Only the candidate launch sets `DYLD_LIBRARY_PATH` to the package’s `lib` directory. The [Python app](client.py) imports the original v0.6.0 binding in a new process with `TRANSCRIBE_LIBRARY` pointing to each dylib. The test checks dyld’s image list for a single requested engine and rejects ggml in the candidate. Run with a Python interpreter that permits dyld diagnostics.

For an existing app, inspect `otool -L` first. Static clients need rebuilding. An incompatible install name, a fixed path or library validation can require relinking or an app-owner signing change. Use the original library path and restart to roll back.

## Check the upstream Python suite

With Whisper base and Unified available, the [v0.6.0 tests](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/bindings/python/tests) passed 212 cases on stock and 187 on Blood. Blood failed the same 25 tests as the earlier package from `22dbd1c`. Nine require a CPU backend and 16 use language identification, voice activity detection or turn detection models.

Both libraries skipped the same 47 tests. Of these, 41 needed unavailable models and two required an installed Python distribution. Upstream disabled four Moonshine streaming tests.

```sh
for lib in .bench/cpp/build/src/libtranscribe.dylib "$pkg/lib/libtranscribe.dylib"; do
    PYTHONPATH="$PWD/.bench/cpp/source/bindings/python/src" \
    TRANSCRIBE_LIBRARY="$lib" \
    TRANSCRIBE_SMOKE_MODEL="$PWD/.bench/models/whisper.gguf" \
    TRANSCRIBE_SMOKE_PARAKEET_BUFFERED_MODEL="$PWD/.bench/models/unified.gguf" \
    uv run --no-project --python 3.13 --with pytest --with numpy \
        python -B -m pytest .bench/cpp/source/bindings/python/tests -p no:cacheprovider -q -rs
done
```

The unmodified suite exits nonzero on Blood. In a separate diagnostic, we changed eight Whisper tests to request Metal and checked `model.device.kind` for the selected backend. All eight passed on both libraries. The [C checks](../abi/README.md) also verify that an unsupported text setting produces a warning naming the requested value, such as `transcript_style=CLEAN`.
