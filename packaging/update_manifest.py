"""Advance one package manager on main with a conditional GitHub Contents API update."""

import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from package import RELEASE_TAG, output, require
from release import check_new_tag


def version_of(data, channel):
    if channel == "scoop":
        version = json.loads(data)["version"]
    else:
        match = re.search(r'^  version "([^"]+)"$', data, re.MULTILINE)
        require(match, "Missing Homebrew version")
        version = match[1]
    tag = "v" + version
    require(RELEASE_TAG.fullmatch(tag), f"Invalid {channel} version {version!r}")
    return tag


def update(channel, tag):
    repo, path = {
        "homebrew": ("chocochu/homebrew-tap", "Formula/transcribe-blood.rb"),
        "scoop": (os.environ["GITHUB_REPOSITORY"], "bucket/transcribe-blood.json"),
    }[channel]
    data = (Path("manifests") / channel / path).read_bytes()
    require(version_of(data.decode(), channel) == tag, f"Generated {path} does not match {tag}")
    endpoint = f"repos/{repo}/contents/{path}"
    current = json.loads(output("gh", "api", endpoint + "?ref=main"))
    previous = base64.b64decode(current["content"])
    if data == previous:
        print(f"{repo}/{path} is already at {tag}")
        return
    check_new_tag(tag, [version_of(previous.decode(), channel)])
    body = {
        "message": f"Update transcribe.blood to {tag}",
        "branch": "main",
        "sha": current["sha"],
        "content": base64.b64encode(data).decode(),
    }
    subprocess.run(["gh", "api", "--method", "PUT", endpoint, "--input", "-", "--jq", ".commit.html_url"],
                   input=json.dumps(body), text=True, check=True)


if __name__ == "__main__":
    update(sys.argv[1], os.environ["RELEASE_TAG"])
