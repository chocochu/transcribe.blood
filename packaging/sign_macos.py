"""Sign and notarize only the standalone CLI, keeping the verified SDK and full archive intact."""

import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from package import require, write_archive


def sign(cli):
    subprocess.run([
        "codesign", "--force", "--sign", "Developer ID Application",
        "--options", "runtime", "--timestamp", "--identifier", "blood.transcribe.cli", cli,
    ], check=True)
    subprocess.run(["codesign", "--verify", "--strict", cli], check=True)


def notarize(cli):
    upload = cli.parent / "transcribe.zip"
    subprocess.run(["ditto", "-c", "-k", "--norsrc", "--keepParent", cli, upload], check=True)
    response = subprocess.check_output([
        "xcrun", "notarytool", "submit", upload, "--keychain-profile", "transcribe-blood",
        "--wait", "--timeout", "30m", "--output-format", "json",
    ])
    result = json.loads(response)
    print(f"Apple notarization {result['id']}: {result['status']}")
    require(result["status"] == "Accepted", "Apple did not accept the macOS CLI")


def sign_archive(archive):
    files = {}
    with tarfile.open(archive, "r:gz") as source:
        for entry in source:
            prefix = "transcribe-blood/"
            require(entry.isfile() and entry.name.startswith(prefix), f"Unexpected entry {entry.name}")
            files[entry.name.removeprefix(prefix)] = source.extractfile(entry).read()

    with tempfile.TemporaryDirectory() as scratch:
        cli = Path(scratch) / "transcribe"
        cli.write_bytes(files["bin/transcribe"])
        cli.chmod(0o755)
        sign(cli)
        notarize(cli)
        files["bin/transcribe"] = cli.read_bytes()

    signed = archive.with_suffix(".signed")
    write_archive(signed, "transcribe-blood", files)
    signed.replace(archive)


if __name__ == "__main__":
    sign_archive(Path(sys.argv[1]))
