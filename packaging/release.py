"""Prepare release PRs and publish only the exact merged commit."""

import json
import os
import subprocess
import sys
from pathlib import Path

from package import RELEASE_TAG, ROOT, TARGETS, output, require, verify_checksum_file


def version_tag(pr, repo):
    if pr["base"]["ref"] != "main" or pr["draft"] or (pr["head"]["repo"] or {}).get("full_name") != repo:
        return None
    tag = "v" + pr["head"]["ref"]
    return tag if RELEASE_TAG.fullmatch(tag) else None


def merged_pull(repo, commit):
    pulls = json.loads(output(
        "gh", "api", f"repos/{repo}/pulls?state=closed&base=main&sort=updated&direction=desc&per_page=100"))
    return next((pr for pr in pulls if pr["merged_at"] and pr["merge_commit_sha"] == commit), None)


def release_tag(event, payload, repo):
    if event == "workflow_dispatch":
        tag = payload["inputs"]["dry_run_tag"]
    elif event == "push":
        if not payload["created"] or payload["deleted"] or not payload["ref"].startswith("refs/tags/"):
            return None
        tag = payload["ref"].removeprefix("refs/tags/")
    elif event == "pull_request":
        pr = payload["pull_request"]
        return version_tag(pr, repo) if pr["state"] == "open" else None
    else:
        return None
    require(RELEASE_TAG.fullmatch(tag), f"Expected vMAJOR.MINOR.PATCH, got {tag!r}")
    return tag


def check_version(tag, root=ROOT):
    version = tag[1:]
    notes = (root / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    heading = f"# transcribe.blood {version}"
    require(notes.startswith(heading + "\n"), f"RELEASE_NOTES.md must start with {heading}")
    bucket = json.loads((root / "bucket/transcribe-blood.json").read_text(encoding="utf-8"))
    published = "v" + bucket["version"]
    require(RELEASE_TAG.fullmatch(published), "Invalid Scoop version")
    check_new_tag(tag, [published])
    windows = f"/releases/download/{tag}/transcribe-blood-{version}-{TARGETS['windows-x86_64']['cli_suffix']}"
    checks = {
        "packaging/INSTALL.md": [f"# Install transcribe.blood {version}\n", f"--version {version} ", windows],
        "README.md": [f'/releases/tag/{tag}"', windows, f"git clone --branch {tag} "],
        "site/content/install.md": [windows, f"/tree/{tag})"],
        "site/pages/main.blood": [f'const VERSION: str = "{version}"'],
    }
    for path, markers in checks.items():
        text = (root / path).read_text(encoding="utf-8")
        for marker in markers:
            require(marker in text, f"{path} must match the release branch. Expected {marker.strip()!r}")


def check_new_tag(tag, tags):
    def version(name):
        return tuple(map(int, name[1:].split(".")))

    for existing in tags:
        if RELEASE_TAG.fullmatch(existing):
            require(version(existing) < version(tag), f"Refusing to release {tag} over {existing}")


def publish(repo, tag, commit):
    # A different release may have landed while this one was building or waiting on Apple.
    releases = output("gh", "api", "--paginate", f"repos/{repo}/releases?per_page=100", "--jq", ".[].tag_name")
    require(tag not in releases.splitlines(), f"A draft or release already exists for {tag}")
    tags = output("gh", "api", "--paginate", f"repos/{repo}/tags?per_page=100", "--jq", ".[].name")
    check_new_tag(tag, tags.splitlines())
    dist = ROOT / "dist"
    verify_checksum_file(dist / "SHA256SUMS", dist)
    subprocess.run([
        "gh", "release", "create", tag, "--repo", repo, "--target", commit, "--latest",
        "--title", f"transcribe.blood {tag[1:]}", "--notes-file", "CHANGELOG.md",
        *sorted(p.name for p in dist.iterdir()),
    ], cwd=dist, check=True)
    actual = output("gh", "api", f"repos/{repo}/commits/refs/tags/{tag}", "--jq", ".sha")
    require(actual == commit, f"Published tag {tag} differs from the merge commit")


def main():
    event = os.environ["GITHUB_EVENT_NAME"]
    payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    repo = os.environ["GITHUB_REPOSITORY"]
    merged = None
    if event == "push" and payload["ref"] == "refs/heads/main":
        merged = merged_pull(repo, payload["after"])
        tag = version_tag(merged, repo) if merged else None
    else:
        tag = release_tag(event, payload, repo)
    publishing = sys.argv[1:] == ["--publish"]
    if publishing:
        require(merged and tag and tag == os.environ["RELEASE_TAG"], "Only a merged release PR can publish")
    if not tag:
        print("No release requested.")
        return
    commit = output("git", "rev-parse", "HEAD")
    if merged:
        require(commit == merged["merge_commit_sha"], "Checkout differs from merged PR")
    if merged or event == "pull_request":
        check_version(tag)
        check_new_tag(tag, output("git", "tag", "--list", "v*").splitlines())
    if publishing:
        publish(repo, tag, commit)
        return
    print(f"Building {tag} at {commit}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        print(f"tag={tag}\ncommit={commit}\nmerged_pr={merged['number'] if merged else ''}", file=out)


if __name__ == "__main__":
    main()
