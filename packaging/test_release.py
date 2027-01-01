"""Exercise release boundaries without a GitHub token or Apple credentials."""

import base64
import json
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import package
import release
import sign_macos
import update_manifest

REPO = "chocochu/transcribe.blood"


def pull_request(branch="0.4.0", repo=REPO, base="main", action="closed", merged=True, draft=False):
    return {"action": action, "pull_request": {
        "head": {"ref": branch, "repo": {"full_name": repo}}, "base": {"ref": base},
        "merged": merged, "draft": draft, "merge_commit_sha": "a" * 40,
    }}


class ReleaseTests(unittest.TestCase):
    def test_release_events(self):
        for event in [pull_request(), pull_request(action="opened", merged=False)]:
            self.assertEqual(release.release_tag("pull_request", event, REPO), "v0.4.0")
        for event in [
            pull_request(repo="other/fork"), pull_request(base="other"), pull_request(merged=False),
            pull_request(draft=True), pull_request("v0.4.0"), pull_request("00.4.0"),
            pull_request("release/0.4.0"), pull_request("0.4.0-rc.1"), pull_request("0.4.0\nextra=x"),
        ]:
            self.assertIsNone(release.release_tag("pull_request", event, REPO), event)
        dispatch = {"inputs": {"dry_run_tag": "v0.0.0"}}
        self.assertEqual(release.release_tag("workflow_dispatch", dispatch, REPO), "v0.0.0")
        push = {"ref": "refs/tags/v1.2.3", "created": True, "deleted": False}
        self.assertEqual(release.release_tag("push", push, REPO), "v1.2.3")
        self.assertIsNone(release.release_tag("push", dict(push, deleted=True), REPO))

    def test_only_the_actual_merged_commit_can_publish(self):
        tag = "v0.4.0"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "event.json"
            env = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_EVENT_PATH": str(path),
                   "GITHUB_REPOSITORY": REPO, "RELEASE_TAG": tag}
            with (patch.dict(os.environ, env), patch("sys.argv", ["release.py", "--publish"]),
                  patch.object(release, "check_version"), patch.object(release, "publish") as publish,
                  patch.object(release, "output", side_effect=["b" * 40, "a" * 40, "v0.3.0"])):
                for event in [pull_request(action="opened", merged=False), pull_request(merged=False), pull_request()]:
                    path.write_text(json.dumps(event))
                    with self.assertRaises(SystemExit):
                        release.main()
                publish.assert_not_called()
                release.main()
                publish.assert_called_once_with(REPO, tag, "a" * 40)

    def test_existing_versions_do_not_move_backwards(self):
        release.check_new_tag("v0.10.0", ["v0.9.0", "unrelated"])
        for tag in ["v0.10.0", "v1.0.0"]:
            with self.assertRaises(SystemExit):
                release.check_new_tag("v0.10.0", [tag])

    def test_scoop_must_wait_for_the_completed_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "RELEASE_NOTES.md").write_text("# transcribe.blood 0.4.0\n")
            (root / "bucket").mkdir()
            (root / "bucket/transcribe-blood.json").write_text('{"version":"0.4.0"}')
            with self.assertRaisesRegex(SystemExit, "Refusing to release"):
                release.check_version("v0.4.0", root)

    def test_notarization_is_required_before_replacing_the_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "macos.tar.gz"
            files = {"bin/transcribe": b"original", "LICENSE": b"license"}
            package.write_archive(archive, "transcribe-blood", files)
            original = archive.read_bytes()
            with (patch.object(sign_macos, "sign", lambda cli: cli.write_bytes(b"signed")),
                  patch("subprocess.run"), patch("subprocess.check_output") as submit):
                submit.return_value = b'{"id":"test","status":"Invalid"}'
                with self.assertRaises(SystemExit):
                    sign_macos.sign_archive(archive)
                args = submit.call_args.args[0]
                self.assertEqual(args[args.index("--keychain-profile") + 1], "transcribe-blood")
                self.assertEqual(archive.read_bytes(), original)
                submit.return_value = b'{"id":"test","status":"Accepted"}'
                sign_macos.sign_archive(archive)
            with tarfile.open(archive) as signed:
                self.assertEqual(signed.extractfile("transcribe-blood/bin/transcribe").read(), b"signed")
                self.assertEqual(signed.extractfile("transcribe-blood/LICENSE").read(), b"license")

    def test_updates_are_conditional_and_safe_to_retry(self):
        new = b'{"version":"0.4.0","hash":"new"}'
        with (patch("pathlib.Path.read_bytes", return_value=new), patch.dict(os.environ, GITHUB_REPOSITORY=REPO),
              patch.object(update_manifest, "output") as get, patch("subprocess.run") as put):
            for old in [b'{"version":"0.3.0"}', new, b'{"version":"0.4.0","hash":"other"}']:
                get.return_value = json.dumps({"sha": "original", "content": base64.b64encode(old).decode()})
                if b"other" in old:
                    with self.assertRaises(SystemExit):
                        update_manifest.update("scoop", "v0.4.0")
                else:
                    update_manifest.update("scoop", "v0.4.0")
            put.assert_called_once()
            body = json.loads(put.call_args.kwargs["input"])
            self.assertEqual((body["branch"], body["sha"]), ("main", "original"))
            self.assertEqual(base64.b64decode(body["content"]), new)
