# Release packages (macOS, Linux, Windows)

## Ship a version

1. Open a PR from a version branch such as `0.4.1` in this repository to `main`. Use `MAJOR.MINOR.PATCH` without a `v`. The [release workflow](../.github/workflows/release.yml) checks [release notes](../RELEASE_NOTES.md), [install instructions](INSTALL.md), the [README](../README.md), the [site version](../site/pages/main.blood) and [site downloads](../site/content/install.md). Leave [Scoop](../bucket/transcribe-blood.json) at the last published version.
2. Wait for **Verify release candidate** and CI. GitHub-hosted runners test the site and all three platforms. Download `release-candidate` from Actions to inspect the archives, checksums, changelog and package manifests. PR builds have no signing or publishing credentials.
3. **Merge to release.** GitHub rebuilds Linux and Windows from the merged commit. The private Mac runner builds the same commit, signs the standalone macOS CLI and waits for Apple to accept it. GitHub verifies the Mac package, recalculates the checksums, tags that commit (`v0.4.1`) and publishes the GitHub release as latest. The SDK and full archives retain their reproducible binaries.
4. Actions downloads the published `SHA256SUMS`, verifies its digest and updates the [Homebrew formula](https://github.com/chocochu/homebrew-tap) and Scoop in that order. The Scoop commit on `main` lets [Vercel deploy the site](../site/README.md#deployment) with working download links.

## One-time setup

Follow the [private Mac runner setup](https://github.com/chocochu/transcribe-blood-mac#readme) for `chocochu/transcribe-blood-mac`. Register the signing Mac only in that private repository. Its workflow accepts a merged version PR number and commit SHA, checks both against this public repository and uses the Mac’s login Keychain. Keep the Mac awake and signed in for releases. PR previews, manual dry runs and direct tag pushes use GitHub-hosted runners.

Create a GitHub Actions [environment](https://github.com/chocochu/transcribe.blood/settings/environments) named `release` here. Restrict deployment branches to `main`. The release runs on the push to `main` that merging creates, because GitHub treats a pull request event as `refs/pull/N/merge` and would block it. Add two fine-grained GitHub tokens, each restricted to one repository.

| Secret | Repository | Permission |
| --- | --- | --- |
| `MAC_RUNNER_TOKEN` | `chocochu/transcribe-blood-mac` | Actions read and write to dispatch the private job and download its signed artifact |
| `HOMEBREW_TAP_TOKEN` | `chocochu/homebrew-tap` | Contents read and write to update the formula |

The built-in `GITHUB_TOKEN` creates the tag and release and writes `bucket/transcribe-blood.json` to `main`. Repository rules must allow those operations and a direct formula update on the tap’s `main`. The website uses its existing Vercel Git integration.

## Dry runs and recovery

- **Actions → Release → Run workflow** exercises packaging with a synthetic tag. It creates no tag, release or package updates. A direct push of a new `vX.Y.Z` tag keeps the old draft-only behavior. Creating that tag in advance blocks the automatic release.
- If the Mac job fails, open the private run linked in **Request the signed build**. Check runner availability, Keychain access and notarization, then use **Re-run failed jobs** in the public workflow. A conflicting tag, draft or published release stops publication. Investigate the tag and commit before taking further action.
- If a package update fails after publication, **Re-run failed jobs** resumes distribution using the published checksums. Matching manifests are skipped. Newer versions and conflicting checksums at the same version are protected. Final manifests are available in the `release-manifests` artifact.

## Release files

| Target | Runner / base | CLI archive | C SDK archive | Full package |
| --- | --- | --- | --- | --- |
| Apple Silicon macOS 15+ | `macos-26` previews, private Mac for publication | `transcribe-blood-X.Y.Z-arm64-macos.tar.gz` | `transcribe-blood-X.Y.Z-sdk-arm64-macos.tar.gz` | `transcribe.blood-macos-arm64.tar.gz` |
| Linux `x86_64` (CUDA 7.5+ & CPU) | `ubuntu-24.04` in `ubuntu:22.04` (glibc 2.35) + `nvcc 12.9` | `transcribe-blood-X.Y.Z-x86_64-linux.tar.gz` | `transcribe-blood-X.Y.Z-sdk-x86_64-linux.tar.gz` | `transcribe.blood-linux-x86_64.tar.gz` |
| Windows `x86_64` (CPU) | `windows-2025` | `transcribe-blood-X.Y.Z-x86_64-windows.zip` | `transcribe-blood-X.Y.Z-sdk-x86_64-windows.zip` | `transcribe.blood-windows-x86_64.zip` |

Each release also includes three full-package `.sha256` files, `INSTALL.md`, `CHANGELOG.md` and a combined `SHA256SUMS`.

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
BLOOD_CPU=generic python3 -B packaging/package.py --release-tag v0.4.1 "$rc/bin" "$rc/dist"
BLOOD_CPU=generic bash packaging/test.sh "$rc/bin" --verify-source
```

### Linux (`x86_64`)

Compile `native/compute/cuda/kernels.fatbin` with `nvcc 12.9+` first (`bash native/compute/cuda/build.sh`) for a CUDA + CPU package, or omit it for a CPU-only package:

```sh
mkdir -p .native/bin
BLOOD_CPU=generic blood --frozen build asr.main --release --offline -o .native/bin/transcribe
BLOOD_CPU=generic TRANSCRIBE_ABI_TESTS=1 python3 -B abi/build.py .native/bin/libtranscribe.so
BLOOD_CPU=generic bash packaging/test.sh .native/bin --verify-source
BLOOD_CPU=generic python3 -B packaging/package.py --release-tag v0.4.1 .native/bin .native/dist-linux
```

### Windows (`x86_64`, Git Bash)

```sh
mkdir -p .native/bin
BLOOD_CPU=generic blood --frozen build asr.main --release --offline -o .native/bin/transcribe.exe
BLOOD_CPU=generic TRANSCRIBE_ABI_TESTS=1 python -B abi/build.py .native/bin/transcribe.dll
BLOOD_CPU=generic python -B packaging/package.py --release-tag v0.4.1 .native/bin .native/dist-windows
```

## What verification covers

- **Offline rebuild.** Both `--release-tag` and `--verify-source` rebuild the CLI and C library from Git `HEAD` using the packaged headers. Both binaries must match byte for byte. The full package records the commit, compiler, Clang, SDK/libc and CUDA fatbin SHA-256 in `provenance/inputs.txt`. For a quick local experiment with uncommitted edits, omit both flags.
- **Binary & ABI inspection:** Verifies architecture, `LC_ID_DYLIB`/SONAME/aliases, zero unexpected shared library or network imports (allowing the documented Blood 0.0.28 Windows `PoolTasks` `ws2_32.dll` loopback-waker imports on `transcribe.exe` and `transcribe_runtime.dll`), zero `ggml`/`gguf` symbols, and an exact match across all **171** public `transcribe_*` symbols parsed directly from the pinned v0.6.0 headers via Clang AST (plus stock dylib parity and `sandbox-exec` client relocation on macOS).
- **Client & CLI smoke tests:** Compiles [client.c](client.c) against the unpacked headers and library, runs it from an empty temporary directory verifying the exact loaded image path, version, commit, and struct layout, and verifies `transcribe --help`.
- **Determinism & manifests:** [test.sh](test.sh) verifies byte-identical archives across shifted paths, timestamps, and permissions, verifies damaged checksums are rejected, and exercises [manifests.py](manifests.py) (`ruby -c` and JSON validation).
