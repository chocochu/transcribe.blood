# macOS packages

## Draft a GitHub release

Update [RELEASE_NOTES.md](../RELEASE_NOTES.md) before tagging the release commit. Pushing a new tag such as `v0.1.0` starts the [release workflow](../.github/workflows/release.yml). Use `vMAJOR.MINOR.PATCH` without a suffix. The notes can call the software an alpha while GitHub treats it as a regular release.

The workflow verifies the build on Apple Silicon and creates a draft titled `transcribe.blood 0.1.0` for that tag. Review the draft in **Releases**, leave **Pre-release** off and select **Publish release** when ready. Existing drafts and published releases are left alone.

The draft includes the CLI archive in the Homebrew layout, the C SDK, the full package and its checksum, `INSTALL.md`, `CHANGELOG.md` and `SHA256SUMS`. The changelog combines the tagged release notes with commits since the previous reachable version tag. The first release includes the full history. The workflow leaves the Homebrew tap unchanged.

### Sign the CLI and update Homebrew

Do this before publishing the draft. Signing needs the Developer ID certificate in the Keychain, and notarizing needs the notarytool profile `transcribe-blood`. If the profile is missing, create it with `xcrun notarytool store-credentials transcribe-blood` and an App Store Connect API key.

1. Take `bin/transcribe` out of the draft's CLI archive, sign it and send it to Apple.

   ```sh
   codesign --force --sign "Developer ID Application" --options runtime --timestamp \
     --identifier blood.transcribe.cli bin/transcribe
   ditto -c -k --norsrc --keepParent bin notary.zip
   xcrun notarytool submit notary.zip --keychain-profile transcribe-blood --wait
   codesign --verify --strict --check-notarization -R='notarized' bin/transcribe
   ```

   The last check can fail until Apple's ticket is available. Wait before the first try, because a failure is cached.
2. Rebuild the CLI archive with `write_archive` from [package.py](package.py). Upload it to the draft with an updated `SHA256SUMS`, and say in `CHANGELOG.md` and the release text that the CLI is signed and notarized. Then publish.
3. Release the same archive in [homebrew-tap](https://github.com/chocochu/homebrew-tap) as `transcribe-blood-X.Y.Z`. After that, push the formula's new URL and checksum.
4. Update the download size and link in [benchmarks.blood](../site/pages/benchmarks.blood) and push `main`, which deploys the site.

## Assemble a local candidate

Run on Apple Silicon from the repository root at the commit you want to test. Use the [pinned Blood toolchain](../README.md#transcribe-a-wav) under `~/.blood/toolchains/`, Apple Clang with `#embed`, Python 3.9+, `sandbox-exec` and the [Phase 0](../bench/shared/README.md) v0.6.0 checkout and shared library. Fetch the locked Blood dependencies once before working offline.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch
mkdir -p .native
rc=$(mktemp -d "$PWD/.native/rc.XXXXXXXX")
mkdir "$rc/bin"
MACOSX_DEPLOYMENT_TARGET=15.0 blood --frozen build asr.main --release --offline -o "$rc/bin/transcribe"
MACOSX_DEPLOYMENT_TARGET=15.0 TRANSCRIBE_ABI_TESTS=1 bash abi/build.sh "$rc/bin/libtranscribe.dylib"
python3 -B packaging/package.py --verify-source "$rc/bin" "$rc/dist"
bash packaging/test.sh "$rc/bin" --verify-source
```

The archive and its SHA-256 file appear in `$rc/dist` only after the rehearsal succeeds. To preview all seven GitHub downloads locally, replace `--verify-source` in the `package.py` command with `--release-tag v0.1.0` in a checkout with full Git history. This also verifies the source and creates no tag or release.

Follow [INSTALL.md](INSTALL.md) to unpack, switch libraries or roll back. The archive contains both binaries unchanged, relative library aliases, pinned headers and ABI hash, dependency lock, the [MIT license](../LICENSE), third-party notices and instructions. Supply models and audio separately.

With `--verify-source`, the packager exports Git `HEAD` into a fresh directory and rebuilds the CLI and dylib offline using the packaged headers. Both must match the supplied bytes. The archive records the full engine commit, compiler and SDK in `provenance/inputs.txt`. After a mismatch, check the source revision, lock file, toolchain and macOS deployment target before rebuilding. For local experiments with uncommitted code, omit the flag from both commands to mark the binaries' source as unverified.

The rehearsal validates checksums, arm64, deployment targets, loader paths, signatures, direct dependencies and all 171 public names against stock. It links one C client against stock and runs it with stock, the unpacked library and stock again. The middle run and CLI help use an empty home and working directory, no loader overrides and a macOS sandbox blocking reads from the checkout. The client checks the loaded file, version and one parameter layout.

The test compares archive bytes across paths, timestamps and permissions. It checks both checksum layers against damage, rejects the stock library and exercises a mismatched rebuild in verified mode. Test [inference and client rollback](../bench/tools/compatibility/swap/README.md) separately. A local rehearsal leaves installation on a second Mac, Developer ID signing and notarization untested.
