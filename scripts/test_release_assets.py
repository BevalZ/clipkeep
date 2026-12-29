"""Exercise the release gate without uploading or contacting GitHub."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import release_assets as release


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ReleaseAssetsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "build"
        self.output.mkdir()
        self.repo = "example/project"
        self.version = "1.2.3"
        self.tag = "v" + self.version
        self.url = f"https://github.com/{self.repo}/releases/download/{self.tag}/"
        self.build(True)

    def build(self, windows_only):
        self.windows_only = windows_only
        self.names = release.asset_names(self.version, windows_only)
        self.files = {name: name.encode() for name in self.names}
        for name, data in self.files.items():
            (self.output / name).write_bytes(data)
        self.files["SHA256SUMS"] = release.manifest(self.output, self.names)
        self.expected = sha(self.files["SHA256SUMS"])
        self.published = {
            "tag_name": self.tag, "draft": False, "prerelease": False,
            "assets": [{"name": name, "state": "uploaded", "size": len(data),
                        "browser_download_url": self.url + name, "digest": "sha256:" + sha(data)}
                       for name, data in self.files.items()],
        }

    def fetch(self, url, path, limit):
        if url == f"https://api.github.com/repos/{self.repo}/releases/tags/{self.tag}":
            path.write_bytes(json.dumps(self.published).encode())
        else:
            self.assertEqual(url, self.url + path.name)
            path.write_bytes(self.files[path.name])

    def verify(self):
        with (TemporaryDirectory(dir=self.root) as directory,
              patch.object(release, "fetch", self.fetch), redirect_stdout(StringIO())):
            dest = Path(directory) / "public"
            release.verify_public(self.repo, self.version, self.windows_only, self.expected, dest)
            self.assertEqual({p.name: p.read_bytes() for p in dest.iterdir()}, self.files)

    def test_windows_and_combined(self):
        self.assertEqual(len(self.names), 2)
        self.verify()
        self.build(False)
        self.assertEqual(len(self.names), 5)
        self.assertIn("android-signature.txt", self.names)
        self.verify()

    def test_download_failure_stops_verification(self):
        calls = []

        def fail_on_manifest(url, path, limit):
            calls.append(path.name)
            if path.name == "SHA256SUMS":
                raise TimeoutError("unavailable")
            self.fetch(url, path, limit)

        with patch.object(release, "fetch", fail_on_manifest), self.assertRaises(TimeoutError):
            release.verify_public(self.repo, self.version, True, self.expected, self.root / "public")
        self.assertEqual(calls, ["release.json", "SHA256SUMS"])

    def test_public_download_has_no_api_credentials(self):
        with (patch.dict(os.environ, {"GH_TOKEN": "test", "GITHUB_TOKEN": "test"}),
              patch.object(release.subprocess, "run") as run):
            release.fetch(self.url + "SHA256SUMS", self.root / "SHA256SUMS", 1024)
            command, = run.call_args.args
            self.assertEqual(command[:2], ["curl", "-q"])
            self.assertEqual(command[-1], self.url + "SHA256SUMS")
            self.assertNotIn("GH_TOKEN", run.call_args.kwargs["env"])
            self.assertNotIn("GITHUB_TOKEN", run.call_args.kwargs["env"])

    def test_incomplete_or_unexpected_build(self):
        self.build(False)
        signature = self.output / "android-signature.txt"
        for data in (b"", None):
            if data is None:
                signature.unlink()
            else:
                signature.write_bytes(data)
            with self.assertRaises(ValueError):
                release.manifest(self.output, self.names)
        signature.write_bytes(b"restored")
        (self.output / "extra").touch()
        with self.assertRaises(ValueError):
            release.manifest(self.output, self.names)

    def test_stable_release_only(self):
        for key, value in (("draft", True), ("prerelease", True), ("tag_name", "v9.9.9")):
            with self.subTest(key=key), patch.dict(self.published, {key: value}):
                with self.assertRaisesRegex(ValueError, "stable release"):
                    self.verify()

    def test_asset_set_and_metadata(self):
        assets = self.published["assets"]
        for invalid in (assets[:-1], assets + [assets[0]], assets + [{"name": "../unexpected"}]):
            with patch.dict(self.published, {"assets": invalid}):
                with self.assertRaisesRegex(ValueError, "published assets"):
                    self.verify()
        for key, value in (("state", "new"), ("size", 0), ("size", 10), ("digest", None),
                           ("browser_download_url", "https://example.com/wrong")):
            with self.subTest(key=key), patch.dict(assets[0], {key: value}):
                with self.assertRaises(ValueError):
                    self.verify()

    def test_changed_download_even_with_matching_github_metadata(self):
        asset = self.published["assets"][0]
        self.files[asset["name"]] = b"x" * asset["size"]
        with self.assertRaisesRegex(ValueError, "metadata"):
            self.verify()
        asset["digest"] = "sha256:" + sha(self.files[asset["name"]])
        with self.assertRaisesRegex(ValueError, "do not match SHA256SUMS"):
            self.verify()

    def test_replaced_or_malformed_manifest(self):
        asset = self.published["assets"][-1]
        self.assertEqual(asset["name"], "SHA256SUMS")
        lines = self.files["SHA256SUMS"].splitlines(keepends=True)
        expected = self.expected
        for data in (lines[0], lines[0] * 2, lines[0] + lines[1] + b"foreign\n"):
            self.files["SHA256SUMS"] = data
            asset.update(size=len(data), digest="sha256:" + sha(data))
            self.expected = expected
            with self.assertRaisesRegex(ValueError, "differs from the build"):
                self.verify()
            self.expected = sha(data)
            with self.assertRaisesRegex(ValueError, "do not match SHA256SUMS"):
                self.verify()


if __name__ == "__main__":
    unittest.main()
