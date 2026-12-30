# Check the v0.6.0 TypeScript, Rust and Swift clients

[Build](build.sh) the [upstream examples](https://github.com/handy-computer/transcribe.cpp/tree/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/bindings) once against stock. [Run](check.py) the same clients in fresh processes with stock, the candidate, then stock again. No binding, example or package source changes between runs.

On an M4 Pro running macOS 27.3, all 15 examples matched stock Metal with the [packaged dylib from `c81a4de`](../../../../RELEASE_NOTES.md#verify-this-build) and again after rollback. Each client loaded the requested library in all 45 launches.

All three upstream Parakeet buffered-stream extension tests passed on both libraries. In the three model-free suites, stock passed 42 of 42 and Blood passed 37. Two TypeScript tests, one Rust test and two Swift tests require a registered CPU backend. Blood requires Metal.

The separate [Node startup tests](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/bindings/typescript/test/bootstrap.test.mjs) passed seven cases on stock and four on both Blood builds (`22dbd1c` and `c81a4de`). One test expects a CPU device. Two expect a startup log message that Blood omits, so they never exercise the log callback. All builds skipped one test that needs a library without backend modules.

| Client | How the library is selected | When to rebuild |
| --- | --- | --- |
| TypeScript on Node | The stock loader opens `TRANSCRIBE_LIBRARY` through Koffi. | Restart with the new file path. No relink. |
| Rust | `TRANSCRIBE_DIR` points to stock's shared CMake manifest. Cargo's `shared` feature adds the runtime search path. | Default static clients need a rebuild. These shared executables switch by path. |
| Swift | SwiftPM uses an arm64 macOS XCFramework made locally from the stock dylib, public headers and a Clang module map for `CTranscribe`. | Apps linked to upstream's `CTranscribe.framework` need repackaging or relinking for this bare dylib. The rebuilt examples switch by path. |

For the two compiled clients, `otool -L` must show `@rpath/libtranscribe.0.6.dylib`. The runner sets `DYLD_LIBRARY_PATH` to the directory containing that alias. These are local development processes. Signed app bundles, library validation and iOS are outside this check.

## Reproduce on Apple Silicon

Start at the repository root after [Phase 0 setup](../../../shared/README.md#reproduce-phase-0). Use Python 3.11+, Node 22+ with npm, Rust 1.82+ with Cargo, and full Xcode with Swift 5.9+. The build needs access to the npm and Cargo registries. It installs dependencies in a fresh directory. The upstream npm lockfile omits its optional native providers, so the build drops those dependencies from a separate parent manifest and keeps the original TypeScript package intact.

```sh
mkdir -p .bench/cpp
work=.bench/cpp/apps
nice -n 18 bash bench/tools/compatibility/bindings/build.sh "$work"
nice -n 18 python3 -B bench/tools/compatibility/bindings/check.py "$work" --cpu
```

The CPU check runs six stock examples. Each language runs Unified offline and streaming on the pinned `samples/jfk.wav`. TypeScript feeds one second at a time with stable-prefix commits. Rust and Swift feed 100 ms at a time with automatic commits. Stock Unified streams return token rows without words or segments, even at finalization. Upstream tests that expect streaming segments or request Moonshine options do not apply to this model.

For all 15 cases, [verify and unpack the package](../../../../packaging/INSTALL.md#verify-and-unpack) to set `pkg`. Return to the repository root and fetch the [TDT](../../parity/tdt/fixtures.py) and [Whisper](../../parity/whisper/fixtures.py) checkpoints. Run the Metal check alone on the GPU.

```sh
python3 -B bench/tools/parity/tdt/fixtures.py
python3 -B bench/tools/parity/whisper/fixtures.py
python3 -B bench/tools/compatibility/bindings/check.py "$work" --candidate "$pkg/lib/libtranscribe.dylib" \
  --qwen --offline .bench/models/tdt.gguf --offline .bench/models/whisper.gguf \
  > "$work/swap.jsonl"
```

Use `--stock-only` in place of `--candidate PATH` for the default-backend reference alone. Each `--offline` adds a file transcription on JFK. `--qwen` adds HK 1.7B with automatic language detection on Phase 0 clip `cv_00427`. Rust's file example selects the supported timestamp level. The TypeScript and Swift file examples require segment timestamps, unavailable on Qwen. Their stock `batch` examples use default timestamps and send the clip plus its first half (TypeScript) or two identical clips (Swift).

Check the exit status and the 45 JSON lines for a full run. Successful launches record loaded images, SHA-256 hashes and original stdout. Failed launches include an `error`. A missing tool, wrong checkpoint, skipped example, wrong loaded library, ggml in the candidate, or changed output fails the check.

Each client is compared with its own stock Metal output, including displayed timestamps, stream changes and final text. Only runtime timings and the commit in Rust's v0.6.0 banner may differ. The backend matters even with stock. On an M4 Pro the same Whisper text had one segment on Metal and two on CPU. Qwen's half-clip ended in `同你講` on Metal and `同你` on CPU. For full API rows see the [C and Python swap checks](../swap/README.md).
