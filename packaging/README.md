# Release packages (macOS, Linux, Windows)

## Draft a GitHub release

Update [RELEASE_NOTES.md](../RELEASE_NOTES.md) before tagging the release commit. Pushing a new tag such as `v0.3.0` starts the [release workflow](../.github/workflows/release.yml). Use `vMAJOR.MINOR.PATCH` without a suffix. The notes can call the software an alpha while GitHub treats it as a regular release.

To dry-run the full three-platform build, offline verification, packaging, and manifest generation on GitHub Actions **before** creating a tag, trigger **Draft GitHub release** manually via `workflow_dispatch` (creates no tag or GitHub release).

On a tag push, the workflow builds and verifies all three targets in parallel, then assembles a draft titled `transcribe.blood X.Y.Z`:

| Target | Runner / base | CLI archive | C SDK archive | Full package |
| --- | --- | --- | --- | --- |
| Apple Silicon macOS 15+ | `macos-26` | `transcribe-blood-X.Y.Z-arm64-macos.tar.gz` | `transcribe-blood-X.Y.Z-sdk-arm64-macos.tar.gz` | `transcribe.blood-macos-arm64.tar.gz` |
| Linux `x86_64` (CUDA 7.5+ & CPU) | `ubuntu-24.04` in `ubuntu:22.04` (glibc 2.35) + `nvcc 12.9` | `transcribe-blood-X.Y.Z-x86_64-linux.tar.gz` | `transcribe-blood-X.Y.Z-sdk-x86_64-linux.tar.gz` | `transcribe.blood-linux-x86_64.tar.gz` |
| Windows `x86_64` (CPU) | `windows-2025` | `transcribe-blood-X.Y.Z-x86_64-windows.zip` | `transcribe-blood-X.Y.Z-sdk-x86_64-windows.zip` | `transcribe.blood-windows-x86_64.zip` |

The draft also includes per-full-package `.sha256` files, `INSTALL.md`, the combined `CHANGELOG.md`, and a unified `SHA256SUMS`. Review the draft in **Releases**, leave **Pre-release** off, and select **Publish release** when ready. Existing drafts and published releases are left alone.

### Sign the macOS CLI and update package managers

Do step 1–2 before publishing the draft, then run step 3–5 after publishing so every package manager URL is live:

1. Take `bin/transcribe` out of the draft's macOS CLI archive (`transcribe-blood-X.Y.Z-arm64-macos.tar.gz`), sign it with your Developer ID certificate, and notarize it (`xcrun notarytool store-credentials transcribe-blood` if the Keychain profile is missing):

   ```sh
   codesign --force --sign "Developer ID Application" --options runtime --timestamp \
     --identifier blood.transcribe.cli bin/transcribe
   ditto -c -k --norsrc --keepParent bin notary.zip
   xcrun notarytool submit notary.zip --keychain-profile transcribe-blood --wait
   codesign --verify --strict --check-notarization -R='notarized' bin/transcribe
   ```

   The last check can fail until Apple's ticket is available. Wait before the first try, because a failure is cached.
2. Rebuild `transcribe-blood-X.Y.Z-arm64-macos.tar.gz` with `write_archive` from [package.py](package.py). Upload it to the draft with an updated `SHA256SUMS`, note in `CHANGELOG.md` and the release text that the macOS CLI is signed and notarized, and **Publish release**.
3. Generate the exact Homebrew (macOS + Linux), Scoop, and Winget manifests from the published `SHA256SUMS`:

   ```sh
   python3 -B packaging/manifests.py --version X.Y.Z dist/SHA256SUMS dist/manifests
   ```

4. Publish the generated manifests:
   - **Homebrew (macOS arm64 + Linux x86-64):** Copy `dist/manifests/homebrew/Formula/transcribe-blood.rb` and `dist/manifests/homebrew/README.md` into [chocochu/homebrew-tap](https://github.com/chocochu/homebrew-tap) and push `main`. Both macOS and Linux pull directly from the `transcribe.blood` GitHub release (pass `--homebrew-macos-base-url` if mirroring to `homebrew-tap` releases).
   - **Scoop (Windows x86-64):** Copy `dist/manifests/scoop/bucket/transcribe-blood.json` to `bucket/transcribe-blood.json` in this repository (or a Scoop bucket repo) and push `main`.
   - **WinGet (Windows x86-64):** Open a PR to [`microsoft/winget-pkgs`](https://github.com/microsoft/winget-pkgs) adding `dist/manifests/winget/manifests/c/chocochu/transcribe-blood/X.Y.Z/`.
5. Update the download size and link in [benchmarks.blood](../site/pages/benchmarks.blood) and [install.blood](../site/pages/install.blood) and push `main`, which deploys the site.

## Assemble a local candidate

Run from the repository root at the commit you want to test. Fetch locked Blood dependencies (`blood pkg fetch`) and the pinned v0.6.0 checkout (`.bench/cpp/source` at `fcdf11ce393741db1bf7a84c9d3b6d74c6684866`) once before working offline.

### macOS (Apple Silicon)

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch
mkdir -p .native
rc=$(mktemp -d "$PWD/.native/rc.XXXXXXXX")
mkdir "$rc/bin"
BLOOD_CPU=generic MACOSX_DEPLOYMENT_TARGET=15.0 blood --frozen build asr.main --release --offline -o "$rc/bin/transcribe"
BLOOD_CPU=generic MACOSX_DEPLOYMENT_TARGET=15.0 TRANSCRIBE_ABI_TESTS=1 bash abi/build.sh "$rc/bin/libtranscribe.dylib"
BLOOD_CPU=generic python3 -B packaging/package.py --verify-source "$rc/bin" "$rc/dist"
BLOOD_CPU=generic bash packaging/test.sh "$rc/bin" --verify-source
```

### Linux (`x86_64`)

Compile `native/compute/cuda/kernels.fatbin` with `nvcc 12.9+` first (`bash native/compute/cuda/build.sh`) for a CUDA + CPU package, or omit it for a CPU-only package:

```sh
mkdir -p .native/bin
BLOOD_CPU=generic blood --frozen build asr.main --release --offline -o .native/bin/transcribe
BLOOD_CPU=generic TRANSCRIBE_ABI_TESTS=1 python3 -B abi/build.py .native/bin/libtranscribe.so
BLOOD_CPU=generic bash packaging/test.sh .native/bin --verify-source
BLOOD_CPU=generic python3 -B packaging/package.py --release-tag v0.3.0 .native/bin .native/dist-linux
```

### Windows (`x86_64`, Git Bash)

```sh
mkdir -p .native/bin
BLOOD_CPU=generic blood --frozen build asr.main --release --offline -o .native/bin/transcribe.exe
BLOOD_CPU=generic TRANSCRIBE_ABI_TESTS=1 python -B abi/build.py .native/bin/transcribe.dll
BLOOD_CPU=generic python -B packaging/package.py --release-tag v0.3.0 .native/bin .native/dist-windows
```

## What verification covers

- **Offline rebuild (`--verify-source`):** Exports Git `HEAD` into a fresh scratch directory, rebuilds the CLI and C library offline using the packaged headers, and requires byte-for-byte identical outputs (recording the commit, compiler, Clang, SDK/libc, and CUDA fatbin SHA-256 in `provenance/inputs.txt`). Omit `--verify-source` for quick local experiments with uncommitted edits.
- **Binary & ABI inspection:** Verifies architecture, `LC_ID_DYLIB`/SONAME/aliases, zero unexpected shared library or network imports (allowing the documented Blood 0.0.28 Windows `PoolTasks` `ws2_32.dll` loopback-waker imports on `transcribe.exe` and `transcribe_runtime.dll`), zero `ggml`/`gguf` symbols, and an exact match across all **171** public `transcribe_*` symbols parsed directly from the pinned v0.6.0 headers via Clang AST (plus stock dylib parity and `sandbox-exec` client relocation on macOS).
- **Client & CLI smoke tests:** Compiles [client.c](client.c) against the unpacked headers and library, runs it from an empty temporary directory verifying the exact loaded image path, version, commit, and struct layout, and verifies `transcribe --help`.
- **Determinism & manifests:** [test.sh](test.sh) verifies byte-identical archives across shifted paths, timestamps, and permissions, verifies damaged checksums are rejected, and exercises [manifests.py](manifests.py) (`ruby -c` and JSON validation).
