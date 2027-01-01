"""Sign and notarize only the standalone CLI, keeping the verified SDK and full archive intact."""

import base64
import json
import os
import secrets
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from package import require, write_archive


def sign(cli):
    # Never print a failed security invocation. Its arguments can include passwords.
    def security(*args):
        result = subprocess.run(["security", *args], check=False, stdout=subprocess.DEVNULL)
        require(result.returncode == 0, f"security {args[0]} failed")

    keychain = cli.parent / "signing.keychain-db"
    cert = cli.parent / "certificate.p12"
    cert.write_bytes(base64.b64decode(os.environ["MACOS_CERTIFICATE_P12"]))
    password = secrets.token_hex(32)
    security("create-keychain", "-p", password, keychain)
    try:
        security("unlock-keychain", "-p", password, keychain)
        security("import", cert, "-k", keychain, "-P", os.environ["MACOS_CERTIFICATE_PASSWORD"],
                 "-f", "pkcs12", "-T", "/usr/bin/codesign")
        security("set-key-partition-list", "-S", "apple-tool:,apple:,codesign:", "-s", "-k", password, keychain)
        subprocess.run([
            "codesign", "--force", "--sign", "Developer ID Application", "--keychain", keychain,
            "--options", "runtime", "--timestamp", "--identifier", "blood.transcribe.cli", cli,
        ], check=True)
    finally:
        security("delete-keychain", keychain)
    subprocess.run(["codesign", "--verify", "--strict", cli], check=True)


def notarize(cli):
    key = cli.parent / "AuthKey.p8"
    key.write_bytes(base64.b64decode(os.environ["APPLE_API_KEY_P8"]))
    upload = cli.parent / "transcribe.zip"
    subprocess.run(["ditto", "-c", "-k", "--norsrc", "--keepParent", cli, upload], check=True)
    response = subprocess.check_output([
        "xcrun", "notarytool", "submit", upload, "--key", key,
        "--key-id", os.environ["APPLE_API_KEY_ID"], "--issuer", os.environ["APPLE_API_ISSUER_ID"],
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
    required = ("MACOS_CERTIFICATE_P12", "MACOS_CERTIFICATE_PASSWORD", "APPLE_API_KEY_P8",
                "APPLE_API_KEY_ID", "APPLE_API_ISSUER_ID")
    missing = [name for name in required if not os.environ.get(name)]
    require(not missing, f"Missing release secrets: {', '.join(missing)}")
    sign_archive(Path(sys.argv[1]))
