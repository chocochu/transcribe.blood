#!/usr/bin/env python3
"""Generate Homebrew (macOS + Linux), Scoop, and Winget manifests from release SHA256SUMS."""

import argparse
import json
import re
from pathlib import Path

SEMVER = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
WINGET_SCHEMA_VERSION = "1.28.0"
WINGET_ID = "chocochu.transcribe-blood"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def parse_sums(path):
    entries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, sep, name = line.partition("  ")
        digest = digest.lower()
        require(sep == "  " and SHA256.fullmatch(digest), f"Malformed checksum line in {path}: {line!r}")
        entries[name] = digest
    return entries


def homebrew_formula(version, macos_url, macos_sha, linux_url, linux_sha):
    blocks = []
    if macos_sha:
        blocks.append(
            f"""  on_macos do
    depends_on arch: :arm64
    depends_on macos: :sequoia

    url "{macos_url}"
    sha256 "{macos_sha}"
  end"""
        )
    if linux_sha:
        blocks.append(
            f"""  on_linux do
    depends_on arch: :x86_64

    url "{linux_url}"
    sha256 "{linux_sha}"
  end"""
        )
    platform_blocks = "\n\n".join(blocks)
    return f"""class TranscribeBlood < Formula
  desc "Local speech recognition with Metal on Apple Silicon and CUDA/CPU on Linux"
  homepage "https://github.com/chocochu/transcribe.blood"
  version "{version}"
  license "MIT"

  uses_from_macos "curl"

{platform_blocks}

  def install
    bin.install "bin/transcribe"
    prefix.install "LICENSE", "licenses"
  end

  def caveats
    if OS.mac?
      <<~EOS
        Transcribe a 16 kHz mono WAV in English:
          transcribe -m parakeet recording.wav

        The CLI downloads the model on first use. To see models and sizes, run:
          transcribe models list
      EOS
    else
      <<~EOS
        Transcribe a 16 kHz mono WAV with an NVIDIA GPU (compute capability 7.5+):
          transcribe -m parakeet recording.wav

        Or on any CPU without a GPU:
          transcribe -m tinyasr-en-es-it-pt -l en recording.wav

        The CLI downloads the model on first use. To see models and sizes, run:
          transcribe models list
      EOS
    end
  end

  test do
    assert_match "16 kHz mono WAV", shell_output("#{{bin}}/transcribe --help")
    models = shell_output("#{{bin}}/transcribe models list")
    %w[parakeet parakeet-ultra qwen qwen-hk cohere-nano cohere tinyasr-yue tinyasr-en-ru-uk tinyasr-en-es-it-pt silero-vad].each do |name|
      assert_match(/^#{{name}}\\s/, models)
    end
    system "/usr/bin/codesign", "--verify", "--strict", bin/"transcribe" if OS.mac?
  end
end
"""


def homebrew_readme():
    return """# transcribe.blood for Homebrew

Install the [transcribe.blood](https://github.com/chocochu/transcribe.blood) CLI with [Homebrew](https://brew.sh/) on:

- **Apple Silicon Macs** (macOS 15+, Metal 3.2)
- **Linux x86-64** (NVIDIA CUDA compute capability 7.5+ for GPU models, or CPU-only for TinyASR and Silero VAD)

```sh
brew install chocochu/tap/transcribe-blood
```

Transcribe a 16 kHz mono WAV in English on Apple Silicon or Linux with an NVIDIA GPU:

```sh
transcribe -m parakeet recording.wav
```

Or on any CPU without a GPU:

```sh
transcribe -m tinyasr-en-es-it-pt -l en recording.wav
```

Homebrew installs the CLI only. On first use, `transcribe` downloads the selected model from Hugging Face and verifies its SHA-256 checksum. Later runs work offline. Your audio stays on your machine.

## Choose a model

| Name | Model | Download |
| --- | --- | ---: |
| `parakeet` | [Parakeet Unified English 0.6B](https://huggingface.co/handy-computer/parakeet-unified-en-0.6b-gguf) *(GPU)* | 731 MB |
| `qwen` | [Qwen3-ASR 1.7B multilingual](https://huggingface.co/handy-computer/Qwen3-ASR-1.7B-gguf) *(GPU)* | 2.19 GB |
| `qwen-hk` | [Koelony Qwen3-ASR Cantonese HK v2.1](https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK-GGUF) *(GPU)* | 2.19 GB |
| `parakeet-ultra` | [Parakeet Ultra 0.6B](https://huggingface.co/handy-computer/parakeet-ultra-gguf), 25 European languages *(GPU)* | 740 MB |
| `cohere-nano` | [Cohere Transcribe 2 Nano](https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf), 14 languages *(GPU)* | 528 MB |
| `cohere` | [Cohere Transcribe 2](https://huggingface.co/handy-computer/cohere-transcribe-2.0-gguf), 14 languages *(GPU)* | 2.35 GB |
| `tinyasr-yue` | [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) Cantonese *(CPU)* | 41 MB |
| `tinyasr-en-ru-uk` | [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) English, Russian, Ukrainian *(CPU)* | 35 MB |
| `tinyasr-en-es-it-pt` | [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) English, Spanish, Italian, Portuguese *(CPU)* | 33 MB |
| `silero-vad` | [Silero VAD v6.2](https://huggingface.co/handy-computer/silero-vad-v6.2-gguf) voice detector *(CPU)* | 1 MB |

## Manage downloads

```sh
transcribe models list
transcribe models pull qwen
transcribe models remove qwen
```

Use `pull` to prepare for offline use. Homebrew upgrades and uninstalls leave cached models in `~/Library/Application Support/transcribe.blood/models` (macOS) or `$XDG_DATA_HOME/transcribe.blood/models` / `~/.local/share/transcribe.blood/models` (Linux).

The [MIT license](LICENSE) covers this tap. Each model has its own terms.
"""


def scoop_manifest(version, repo, win_url, win_sha):
    return (
        json.dumps(
            {
                "version": version,
                "description": "Local speech recognition CLI (TinyASR and Silero VAD on Windows CPU)",
                "homepage": f"https://github.com/{repo}",
                "license": "MIT",
                "architecture": {
                    "64bit": {
                        "url": win_url,
                        "hash": win_sha,
                    }
                },
                "extract_dir": "transcribe-blood",
                "bin": "bin\\transcribe.exe",
                "notes": [
                    "Transcribe a 16 kHz mono WAV on CPU:",
                    "  transcribe -m tinyasr-en-es-it-pt -l en recording.wav",
                    "To list available models:",
                    "  transcribe models list",
                    "Cached models stay in %LOCALAPPDATA%\\transcribe.blood\\models.",
                ],
                "checkver": "github",
                "autoupdate": {
                    "architecture": {
                        "64bit": {
                            "url": f"https://github.com/{repo}/releases/download/v$version/transcribe-blood-$version-x86_64-windows.zip"
                        }
                    },
                    "hash": {
                        "url": "$baseurl/SHA256SUMS",
                    },
                },
            },
            indent=2,
        )
        + "\n"
    )


def winget_manifests(version, repo, win_url, win_sha):
    version_yaml = f"""# yaml-language-server: $schema=https://aka.ms/winget-manifest.version.{WINGET_SCHEMA_VERSION}.schema.json
PackageIdentifier: {WINGET_ID}
PackageVersion: {version}
DefaultLocale: en-US
ManifestType: version
ManifestVersion: {WINGET_SCHEMA_VERSION}
"""
    installer_yaml = f"""# yaml-language-server: $schema=https://aka.ms/winget-manifest.installer.{WINGET_SCHEMA_VERSION}.schema.json
PackageIdentifier: {WINGET_ID}
PackageVersion: {version}
InstallerLocale: en-US
InstallerType: zip
Installers:
  - Architecture: x64
    NestedInstallerType: portable
    NestedInstallerFiles:
      - RelativeFilePath: transcribe-blood\\bin\\transcribe.exe
        PortableCommandAlias: transcribe
    InstallerUrl: {win_url}
    InstallerSha256: {win_sha.upper()}
ManifestType: installer
ManifestVersion: {WINGET_SCHEMA_VERSION}
"""
    locale_yaml = f"""# yaml-language-server: $schema=https://aka.ms/winget-manifest.defaultLocale.{WINGET_SCHEMA_VERSION}.schema.json
PackageIdentifier: {WINGET_ID}
PackageVersion: {version}
PackageLocale: en-US
Publisher: chocochu
PublisherUrl: https://github.com/chocochu
PublisherSupportUrl: https://github.com/{repo}/issues
PackageName: transcribe.blood
PackageUrl: https://github.com/{repo}
License: MIT
LicenseUrl: https://github.com/{repo}/blob/v{version}/LICENSE
ShortDescription: Local speech recognition CLI built in Blood (CPU models on Windows).
Description: >-
  Local speech-to-text CLI rebuilt from scratch in Blood. On Windows x86-64, runs CPU
  models (TinyASR and Silero VAD) offline after downloading and SHA-256-verifying the
  selected model on first use.
Moniker: transcribe-blood
Tags:
  - asr
  - cli
  - offline
  - speech-to-text
  - transcription
ReleaseNotesUrl: https://github.com/{repo}/releases/tag/v{version}
ManifestType: defaultLocale
ManifestVersion: {WINGET_SCHEMA_VERSION}
"""
    return {
        f"{WINGET_ID}.yaml": version_yaml,
        f"{WINGET_ID}.installer.yaml": installer_yaml,
        f"{WINGET_ID}.locale.en-US.yaml": locale_yaml,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="release version without leading v (e.g. 0.3.0)")
    parser.add_argument("--repo", default="chocochu/transcribe.blood", help="GitHub repository owner/name")
    parser.add_argument(
        "--release-base-url",
        default=None,
        help="base URL for release downloads (default: https://github.com/<repo>/releases/download/v<version>)",
    )
    parser.add_argument(
        "--homebrew-macos-base-url",
        default=None,
        help="optional base URL override for the macOS Homebrew archive (default: --release-base-url)",
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="allow generating manifests when only a subset of platform archives is present",
    )
    parser.add_argument("checksums", type=Path, help="path to release SHA256SUMS")
    parser.add_argument("destination", type=Path, help="output directory for generated manifests")
    args = parser.parse_args()

    version = args.version.lstrip("v")
    require(SEMVER.fullmatch(version), f"Expected semantic version like 0.3.0, got {args.version!r}")
    sums = parse_sums(args.checksums)
    release_base = (args.release_base_url or f"https://github.com/{args.repo}/releases/download/v{version}").rstrip("/")
    hb_macos_base = (args.homebrew_macos_base_url or release_base).rstrip("/")

    macos_asset = f"transcribe-blood-{version}-arm64-macos.tar.gz"
    linux_asset = f"transcribe-blood-{version}-x86_64-linux.tar.gz"
    win_asset = f"transcribe-blood-{version}-x86_64-windows.zip"

    macos_sha = sums.get(macos_asset)
    linux_sha = sums.get(linux_asset)
    win_sha = sums.get(win_asset)

    if not args.allow_partial:
        missing = [a for a, s in ((macos_asset, macos_sha), (linux_asset, linux_sha), (win_asset, win_sha)) if not s]
        require(not missing, f"Missing CLI archive checksums in {args.checksums}: {', '.join(missing)}")

    dest = args.destination.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    written = []

    if macos_sha or linux_sha:
        hb_formula = dest / "homebrew/Formula/transcribe-blood.rb"
        hb_formula.parent.mkdir(parents=True, exist_ok=True)
        hb_formula.write_text(
            homebrew_formula(
                version,
                f"{hb_macos_base}/{macos_asset}",
                macos_sha,
                f"{release_base}/{linux_asset}",
                linux_sha,
            ),
            encoding="utf-8",
        )
        written.append(hb_formula)
        hb_readme = dest / "homebrew/README.md"
        hb_readme.write_text(homebrew_readme(), encoding="utf-8")
        written.append(hb_readme)

    if win_sha:
        win_url = f"{release_base}/{win_asset}"
        scoop_path = dest / "scoop/bucket/transcribe-blood.json"
        scoop_path.parent.mkdir(parents=True, exist_ok=True)
        scoop_path.write_text(scoop_manifest(version, args.repo, win_url, win_sha), encoding="utf-8")
        written.append(scoop_path)

        winget_dir = dest / "winget/manifests/c/chocochu/transcribe-blood" / version
        winget_dir.mkdir(parents=True, exist_ok=True)
        for filename, content in winget_manifests(version, args.repo, win_url, win_sha).items():
            path = winget_dir / filename
            path.write_text(content, encoding="utf-8")
            written.append(path)

    require(written, f"No recognized CLI archives found in {args.checksums}")
    for path in written:
        print(path)


if __name__ == "__main__":
    main()
