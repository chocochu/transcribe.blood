# Try transcribe.blood locally

This local candidate targets Apple Silicon, macOS 15.0 and Metal. It includes a standalone CLI, a dynamic library and public transcribe.cpp v0.6.0 headers. Bring your own supported GGUF and 16 kHz mono WAV. The headers describe the full API. Model and operation support can be narrower.

## Verify and unpack

Start in the directory containing the archive and its trusted checksum. A checksum detects changed bytes. It does not authenticate the publisher. This package has no Developer ID or notarization guarantee.

```sh
archive=transcribe.blood-macos-arm64.tar.gz
shasum -a 256 -c "$archive.sha256" &&
  dest=$(mktemp -d "$HOME/transcribe.XXXXXXXX") &&
  tar -xzf "$archive" -C "$dest" &&
  pkg="$dest/transcribe.blood-macos-arm64" &&
  (cd "$pkg" && shasum -a 256 -c SHA256SUMS) &&
  "$pkg/bin/transcribe" --help
```

Stop on any error. Keep the folder together, including the relative links in `lib/`. No global install is needed.

## Transcribe a recording

```sh
"$pkg/bin/transcribe" -m /path/to/qwen.gguf recording.wav
"$pkg/bin/transcribe" -m /path/to/unified.gguf --live english.wav
```

Use the multilingual Qwen3-ASR 1.7B checkpoint for automatic language detection or pass a hint such as `-l es` for Spanish. Use Parakeet Unified EN for English. The final text goes to stdout. `--live` replays the file in real time and sends replaceable previews to stderr. Silence can produce text.

## Switch an existing v0.6.0 app and roll back

1. Keep the original library, dependencies, app and configuration. Run a known recording with the original provider first.
2. For the stock Python binding, set the library for one process. Repeat the same command without the prefix to restore the previous provider.

   ```sh
   TRANSCRIBE_LIBRARY="$pkg/lib/libtranscribe.dylib" python3 app.py
   python3 app.py
   ```

3. For an arm64 C app, check `otool -L /path/to/app`. An existing `@rpath/libtranscribe.0.6.dylib` reference works when the app searches the package's `lib/` first. For example, an app built with `@executable_path/../lib` as a run path can run from a copy in `$pkg/bin/`. Start the original app from its original location to roll back.
4. A static link requires rebuilding. An absolute library path or incompatible run path can require relinking. For a new client next to this package's CLI, use the following command.

   ```sh
   clang -arch arm64 -I"$pkg/include" app.c -L"$pkg/lib" -ltranscribe \
     -Wl,-rpath,@executable_path/../lib -o "$pkg/bin/app"
   ```

Restart the process after switching. Compare the same audio, GGUF and settings. Signed apps may require their owner's signed build and library validation policy. Leave system protections enabled.

transcribe.blood is distributed under the MIT License (see `LICENSE` in the archive). See `licenses/` for third-party notices and `provenance/` for build details. Model weights are distributed separately under their own terms.
