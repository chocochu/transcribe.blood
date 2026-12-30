# Install transcribe.blood 0.2.0 alpha

Use an Apple Silicon Mac with macOS 15+ and Metal 3.2. Start with a **16 kHz mono WAV**.

Install the CLI with [Homebrew](https://brew.sh/).

```sh
brew install chocochu/tap/transcribe-blood
```

Transcribe an English recording with Parakeet.

```sh
transcribe -m parakeet recording.wav
```

The first run downloads the selected model. See [model options](#transcribe-a-recording) for other languages.

## Verify and unpack

The full archive includes the CLI, the dynamic library and public transcribe.cpp v0.6.0 headers. Start in the directory containing the archive and its trusted checksum. A checksum detects changed bytes. It does not authenticate the publisher. This package has no Developer ID or notarization guarantee.

```sh
archive=transcribe.blood-macos-arm64.tar.gz
shasum -a 256 -c "$archive.sha256" &&
  dest=$(mktemp -d "$HOME/transcribe.XXXXXXXX") &&
  tar -xzf "$archive" -C "$dest" &&
  pkg="$dest/transcribe.blood-macos-arm64" &&
  (cd "$pkg" && shasum -a 256 -c SHA256SUMS) &&
  lib="$pkg/lib/libtranscribe.dylib" &&
  export PATH="$pkg/bin:$PATH" &&
  transcribe --help
```

Stop on any error. Keep the folder together, including the relative links in `lib/`. This adds `transcribe` to the current terminal session only. Use the same terminal for the commands below.

## Transcribe a recording

Choose one command for your recording. On first use, the CLI downloads the selected model from Hugging Face and verifies its SHA-256 checksum. Later runs work offline. Your audio stays on your Mac.

| Speech | Command | Download |
| --- | --- | ---: |
| English | `transcribe -m parakeet recording.wav` | 731 MB |
| Multilingual, automatic language detection | `transcribe -m qwen recording.wav` | 2.19 GB |
| Cantonese and English, Koelony HK v2.1 | `transcribe -m qwen-hk -l yue recording.wav` | 2.19 GB |
| 25 European languages | `transcribe -m parakeet-ultra recording.wav` | 740 MB |
| 14 languages, fast | `transcribe -m cohere-nano recording.wav` | 528 MB |
| Cantonese, smallest download | `transcribe -m tinyasr-yue recording.wav` | 41 MB |
| English, smallest download | `transcribe -m tinyasr-en-es-it-pt -l en recording.wav` | 33 MB |

Add `--live` to replay the file at speaking speed with Parakeet Unified, Qwen or TinyASR. Replaceable previews go to stderr and the final transcript goes to stdout. Silence can produce text.

To use your own GGUF without a download, run `transcribe -m ./model.gguf recording.wav`.

### Manage downloaded models

- `transcribe models list` shows sizes, download status and the cache directory.
- `transcribe models pull qwen` downloads Qwen ahead of time and prints its path.
- `transcribe models remove qwen` frees the space used by that cached model.

The cache in `~/Library/Application Support/transcribe.blood/models` is separate from the archive.

## Switch an existing v0.6.0 app and roll back

1. Keep the original library, dependencies, app and configuration. Run a known recording with the original provider first.
2. For the stock Python binding, set the library for one process. Repeat the same command without the prefix to restore the previous provider.

   ```sh
   TRANSCRIBE_LIBRARY="$lib" python3 app.py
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
