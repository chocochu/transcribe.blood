# Install transcribe.blood 0.4.1

Run speech recognition locally on:

- **macOS (Apple Silicon):** macOS 15+ with Metal 3.2 (all GPU models + CPU TinyASR & Silero VAD)
- **Linux (`x86_64`):** NVIDIA driver + GPU with compute capability **7.5+** for GPU models, or any CPU for TinyASR & Silero VAD
- **Windows (`x86_64`):** CPU models (TinyASR and Silero VAD)

Start with a **16 kHz mono WAV**.

## Install the CLI

**macOS & Linux**

Install the latest CLI with curl. The [shell script](https://transcribe-blood.chocology.dev/install.sh) verifies the archive against the GitHub release’s `SHA256SUMS` before unpacking it.

```sh
curl -fsSL https://transcribe-blood.chocology.dev/install.sh | sh
```

The script installs `~/.local/bin/transcribe` without sudo or changes to your shell profile. If needed, run `export PATH="$HOME/.local/bin:$PATH"` and add that line to your shell profile for future sessions. Run the installer again to update.

Use `--version` to pin a release or `--prefix` to choose an absolute install path. This example installs `$HOME/tools/bin/transcribe`.

```sh
curl -fsSL https://transcribe-blood.chocology.dev/install.sh | sh -s -- --version 0.4.1 --prefix "$HOME/tools"
```

To uninstall, remove `~/.local/bin/transcribe` and `~/.local/share/doc/transcribe-blood` under the default prefix. [Cached models](#manage-downloaded-models) are separate.

Alternatively, install the CLI with [Homebrew](https://brew.sh/).

```sh
brew install chocochu/tap/transcribe-blood
```

**Windows**

Download the [0.4.1 CLI ZIP](https://github.com/chocochu/transcribe.blood/releases/download/v0.4.1/transcribe-blood-0.4.1-x86_64-windows.zip) or install with [Scoop](https://scoop.sh/).

```powershell
scoop bucket add transcribe-blood https://github.com/chocochu/transcribe.blood
scoop install transcribe-blood
```

Transcribe a recording:

```sh
# Apple Silicon Mac or Linux with an NVIDIA GPU (compute capability 7.5+)
transcribe -m parakeet-unified-en-0.6b recording.wav

# CPU-only Linux or Windows (no GPU required)
transcribe -m tinyasr-en-es-it-pt -l en recording.wav
```

The first run downloads the selected model. See [model options](#transcribe-a-recording) for other languages.

## Verify and unpack

Each full archive includes the CLI, the shared C library, and public transcribe.cpp v0.6.0 headers. Start in the directory containing the archive and its trusted checksum. A checksum detects changed bytes; it does not authenticate the publisher.

### macOS (`transcribe.blood-macos-arm64.tar.gz`)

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

### Linux (`transcribe.blood-linux-x86_64.tar.gz`)

```sh
archive=transcribe.blood-linux-x86_64.tar.gz
sha256sum -c "$archive.sha256" &&
  dest=$(mktemp -d "$HOME/transcribe.XXXXXXXX") &&
  tar -xzf "$archive" -C "$dest" &&
  pkg="$dest/transcribe.blood-linux-x86_64" &&
  (cd "$pkg" && sha256sum -c SHA256SUMS) &&
  lib="$pkg/lib/libtranscribe.so" &&
  export PATH="$pkg/bin:$PATH" &&
  transcribe --help
```

### Windows (`transcribe.blood-windows-x86_64.zip`, PowerShell)

```powershell
$archive = "transcribe.blood-windows-x86_64.zip"
$expected = (Get-Content "$archive.sha256" -Raw).Trim().Split()[0].ToLower()
$actual = (Get-FileHash $archive -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $expected) { throw "Checksum mismatch" }
$dest = Join-Path $env:TEMP ("transcribe-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
Expand-Archive -Path $archive -DestinationPath $dest -Force
$pkg = Join-Path $dest "transcribe.blood-windows-x86_64"
$env:Path = "$pkg\bin;$env:Path"
transcribe --help
```

Stop on any error. Keep the folder together, including the relative links in `lib/` (macOS/Linux) or `transcribe_runtime.dll` beside `transcribe.dll` (Windows).

## Transcribe a recording

Choose one command for your recording. On first use, the CLI downloads the selected model from Hugging Face and verifies its SHA-256 checksum. Later runs work offline. Your audio stays on your machine.

| Speech | Command | Backend | Download |
| --- | --- | --- | ---: |
| English (files + live) | `transcribe -m parakeet-unified-en-0.6b recording.wav` | Metal / CUDA | 731 MB |
| English (TDT v2) | `transcribe -m parakeet-tdt-0.6b-v2 recording.wav` | Metal / CUDA | 730 MB |
| 25 European languages | `transcribe -m parakeet-ultra recording.wav` | Metal / CUDA | 740 MB |
| 25 European languages (TDT v3) | `transcribe -m parakeet-tdt-0.6b-v3 recording.wav` | Metal / CUDA | 740 MB |
| Multilingual, automatic language detection | `transcribe -m qwen3-asr-1.7b recording.wav` | Metal / CUDA | 2.19 GB |
| Multilingual, smaller Qwen (0.6B) | `transcribe -m qwen3-asr-0.6b recording.wav` | Metal / CUDA | 850 MB |
| Cantonese and English, Koelony HK v2.1 | `transcribe -m qwen3-asr-1.7b-cantonese-hk -l yue recording.wav` | Metal / CUDA | 2.19 GB |
| Whisper (`tiny`–`large-v3-turbo` + `.en`) | `transcribe -m whisper-base.en recording.wav` | Metal / CUDA | 46 MB–1.67 GB |
| 14 languages, fast | `transcribe -m cohere-transcribe-2.0-nano recording.wav` | Metal / CUDA | 528 MB |
| 14 languages | `transcribe -m cohere-transcribe-2.0 recording.wav` | Metal / CUDA | 2.35 GB |
| CPU-only (38 TinyASR language packs) | `transcribe -m tinyasr-en-es-it-pt -l en recording.wav` | CPU | 31–41 MB |

Run `transcribe models list` to see all 60 catalog names (including all 12 Whisper variants and all 38 TinyASR CPU packs).

Add `--live` to replay the file at speaking speed with Parakeet Unified, Qwen or TinyASR. Replaceable previews go to stderr and the final transcript goes to stdout. Silence can produce text.

Since version 0.4.0, the CLI uses faster decoding for eligible files and TinyASR dictation. Words and punctuation can change. For the previous behavior, add `--parity` to a file command or use `--live --parity` with TinyASR.

To use your own GGUF without a download, run `transcribe -m ./model.gguf recording.wav`.

### Manage downloaded models

- `transcribe models list` shows sizes, download status and the cache directory.
- `transcribe models pull qwen3-asr-1.7b` (or `silero-vad-v6.2`, etc.) downloads a model ahead of time and prints its path.
- `transcribe models remove qwen3-asr-1.7b` frees the space used by that cached model.

The model cache is separate from the archive:

- **macOS:** `~/Library/Application Support/transcribe.blood/models`
- **Linux:** `$XDG_DATA_HOME/transcribe.blood/models` (or `~/.local/share/transcribe.blood/models`)
- **Windows:** `%LOCALAPPDATA%\transcribe.blood\models` (or `%USERPROFILE%\AppData\Local\transcribe.blood\models`)

## Switch an existing v0.6.0 app and roll back

1. Keep the original library, dependencies, app and configuration. Run a known recording with the original provider first.
2. For the stock Python binding, set `TRANSCRIBE_LIBRARY` for one process. Omit it to restore the previous provider:

   ```sh
   # macOS / Linux
   TRANSCRIBE_LIBRARY="$lib" python3 app.py
   python3 app.py
   ```

   ```powershell
   # Windows PowerShell (keep transcribe.dll and transcribe_runtime.dll in the same directory)
   $env:TRANSCRIBE_LIBRARY = "$pkg\lib\transcribe.dll"; python app.py
   Remove-Item Env:TRANSCRIBE_LIBRARY; python app.py
   ```

3. For a compiled dynamic app:
   - **macOS:** Check `otool -L /path/to/app`. An `@rpath/libtranscribe.0.6.dylib` reference resolves to `$pkg/lib/` when the app searches `$pkg/lib/` first. Link a new client with:
     ```sh
     clang -arch arm64 -I"$pkg/include" app.c -L"$pkg/lib" -ltranscribe \
       -Wl,-rpath,@executable_path/../lib -o "$pkg/bin/app"
     ```
   - **Linux:** Check `readelf -d /path/to/app`. The library carries SONAME `libtranscribe.so.0.6` with symlinks in `$pkg/lib/`. Link a new client with:
     ```sh
     clang -I"$pkg/include" app.c -L"$pkg/lib" -ltranscribe \
       -Wl,-rpath,'$ORIGIN/../lib' -o "$pkg/bin/app"
     ```
   - **Windows:** Keep `transcribe.dll` and `transcribe_runtime.dll` together beside the executable or on `PATH`. Link a new client against `$pkg\lib\transcribe.lib`:
     ```powershell
     clang -I"$pkg\include" app.c "$pkg\lib\transcribe.lib" -o "$pkg\lib\app.exe"
     ```
4. A static link requires rebuilding. Restart the process after switching, and compare the same audio, GGUF and settings. Signed macOS apps may require their owner's signed build and library validation policy. Leave system protections enabled.

transcribe.blood is distributed under the MIT License (see `LICENSE` in the archive). See `licenses/` for third-party notices and `provenance/` for build details. Model weights are distributed separately under their own terms.
