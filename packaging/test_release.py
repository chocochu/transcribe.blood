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


def pull_request(branch="0.4.0", repo=REPO, base="main", state="open", draft=False):
    return {"pull_request": {
        "head": {"ref": branch, "repo": {"full_name": repo}}, "base": {"ref": base},
        "state": state, "draft": draft,
    }}


def merged_pull(branch="0.4.0", commit="a" * 40, merged_at="2027-01-01T00:00:00Z", **kwargs):
    return dict(pull_request(branch, state="closed", **kwargs)["pull_request"],
                number=7, merged_at=merged_at, merge_commit_sha=commit)


class ReleaseTests(unittest.TestCase):
    def test_release_events(self):
        self.assertEqual(release.release_tag("pull_request", pull_request(), REPO), "v0.4.0")
        for event in [
            pull_request(repo="other/fork"), pull_request(base="other"), pull_request(state="closed"),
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
            path.write_text(json.dumps({"ref": "refs/heads/main", "after": "a" * 40}))
            out = Path(tmp) / "output"
            env = {"GITHUB_EVENT_NAME": "push", "GITHUB_EVENT_PATH": str(path), "GITHUB_OUTPUT": str(out),
                   "GITHUB_REPOSITORY": REPO, "RELEASE_TAG": tag}
            with (patch.dict(os.environ, env), patch("sys.argv", ["release.py", "--publish"]),
                  patch.object(release, "check_version"), patch.object(release, "publish") as publish,
                  patch.object(release, "output") as get):
                good = json.dumps([merged_pull("0.5.0", "c" * 40), merged_pull()])
                for pulls in [[], [merged_pull(merged_at=None)], [merged_pull(commit="c" * 40)],
                              [merged_pull("fix/release")], [merged_pull(repo="other/fork")], [merged_pull("0.5.0")]]:
                    get.side_effect = [json.dumps(pulls)]
                    with self.assertRaises(SystemExit):
                        release.main()
                get.side_effect = [good, "b" * 40]
                with self.assertRaises(SystemExit):
                    release.main()
                publish.assert_not_called()
                get.side_effect = [good, "a" * 40, "v0.3.0"]
                release.main()
                publish.assert_called_once_with(REPO, tag, "a" * 40)

                with patch("sys.argv", ["release.py"]):
                    get.side_effect = [good, "a" * 40, "v0.3.0"]
                    release.main()
                    self.assertEqual(out.read_text(), f"tag={tag}\ncommit={'a' * 40}\nmerged_pr=7\n")
                    get.side_effect = ["[]"]
                    release.main()
                    self.assertEqual(out.read_text().count("tag="), 1)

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
