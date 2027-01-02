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

import release as cli
import release_assets as release


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ReleaseAssetsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = "example/project"
        self.version = "1.2.3"
        self.tag = "v" + self.version
        self.heading = f"拾贴 ClipFerry {self.tag} · 本次更新（Windows x64）"
        self.notes = self.root / "RELEASE_NOTES.md"
        self.notes.write_text(f"## {self.heading}\n\n本次内容\n\n---\n\n旧版说明", encoding="utf-8")
        self.summary = self.root / "ui/src/releaseNotes.json"
        self.summary.parent.mkdir(parents=True)
        self.summary.write_text(json.dumps({
            "version": self.version, "highlights": [{"title": "功能", "body": "摘要"}]
        }), encoding="utf-8")
        self.url = f"https://github.com/{self.repo}/releases/download/{self.tag}/"
        self.build(True)

    def build(self, windows_only, include_linux=False, include_macos=False):
        self.windows_only = windows_only
        self.include_linux = include_linux
        self.include_macos = include_macos
        self.output = self.root / f"build-{windows_only}-{include_linux}-{include_macos}"
        self.output.mkdir()
        self.names = release.asset_names(self.version, windows_only, include_linux, include_macos)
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
            release.verify_public(self.repo, self.version, self.windows_only, self.expected, dest,
                                  include_linux=self.include_linux, include_macos=self.include_macos)
            self.assertEqual({p.name: p.read_bytes() for p in dest.iterdir()}, self.files)

    def test_windows_and_combined(self):
        self.assertEqual(len(self.names), 2)
        self.verify()
        self.build(False)
        self.assertEqual(len(self.names), 5)
        self.assertIn("android-signature.txt", self.names)
        self.verify()
        self.build(True, include_linux=True)
        self.assertEqual(len(self.names), 4)
        self.assertIn("clipkeep-1.2.3-linux-x64.deb", self.names)
        self.assertIn("clipkeep-1.2.3-linux-x64.AppImage", self.names)
        self.verify()
        self.build(False, include_linux=True)
        self.assertEqual(len(self.names), 7)
        self.assertIn("android-signature.txt", self.names)
        self.assertIn("clipkeep-1.2.3-linux-x64.AppImage", self.names)
        self.verify()

    def test_macos_is_explicit_and_included_in_the_full_manifest(self):
        self.build(True, include_macos=True)
        dmg = "clipkeep-1.2.3-macos-arm64.dmg"
        self.assertEqual(len(self.names), 3)
        self.assertIn(dmg, self.names)
        self.verify()
        self.build(False, include_linux=True, include_macos=True)
        self.assertEqual(len(self.names), 8)
        self.assertIn(dmg, self.names)
        self.verify()
        with (patch.object(cli, "ASSETS", self.output), patch.object(cli, "ROOT", self.root),
              patch.object(cli, "version", return_value=self.version),
              patch.dict(os.environ, {"GITHUB_SHA": "a" * 40, "GITHUB_REPOSITORY": self.repo, "GH_TOKEN": ""}),
              patch.object(release, "fetch", self.fetch), redirect_stdout(StringIO()),
              patch("release.gh", side_effect=["", "[]", "", "", ""]) as gh):
            with self.assertRaisesRegex(ValueError, "Unexpected or missing"):
                cli.publish(include_linux=True)
            gh.assert_not_called()
            cli.verify(include_linux=True, include_macos=True)
            cli.publish(include_linux=True, include_macos=True)
            self.assertIn(str(self.output / dmg), gh.call_args_list[3].args)
            self.assertEqual((self.output / "SHA256SUMS").read_bytes(), self.files["SHA256SUMS"])

    def test_missing_dmg_blocks_publication_before_writes(self):
        self.build(False, include_linux=True)
        with (patch.object(cli, "ASSETS", self.output), patch.object(cli, "ROOT", self.root),
              patch.object(cli, "version", return_value=self.version), patch("release.gh") as gh):
            with self.assertRaisesRegex(ValueError, "macos-arm64"):
                cli.publish(include_linux=True, include_macos=True)
            gh.assert_not_called()

    def test_collect_linux_renames_tauri_packages(self):
        target = "x86_64-unknown-linux-gnu"
        build = self.root / "native/target" / target / "release/bundle"
        (build / "deb").mkdir(parents=True)
        (build / "appimage").mkdir(parents=True)
        (build / "deb/拾贴 ClipFerry_1.2.3_amd64.deb").write_bytes(b"deb")
        (build / "appimage/拾贴_ClipFerry-x86_64.AppImage").write_bytes(b"appimage")
        assets = self.root / "release-assets"
        with (patch.object(cli, "ROOT", self.root), patch.object(cli, "ASSETS", assets),
              patch.object(cli, "version", return_value=self.version)):
            with self.assertRaisesRegex(ValueError, "--include-linux"):
                cli.collect(target, "linux-x64", windows_only=True)
            cli.collect(target, "linux-x64", windows_only=True, include_linux=True)
        self.assertEqual((assets / "clipkeep-1.2.3-linux-x64.deb").read_bytes(), b"deb")
        self.assertEqual((assets / "clipkeep-1.2.3-linux-x64.AppImage").read_bytes(), b"appimage")

    def publish(self, include_linux=False):
        with (patch.object(cli, "ASSETS", self.output),
              patch.object(cli, "ROOT", self.root),
              patch.object(cli, "version", return_value=self.version),
              patch.dict(os.environ, {"GITHUB_SHA": "a" * 40}), redirect_stdout(StringIO())):
            cli.publish(windows_only=True, include_linux=include_linux)

    def test_linux_publish_and_verify_require_opt_in(self):
        self.build(True, include_linux=True)
        with patch("release.gh", side_effect=["", "[]", "", "", ""]) as gh:
            with self.assertRaisesRegex(ValueError, "Unexpected or missing"):
                self.publish()
            gh.assert_not_called()
            self.publish(include_linux=True)
            self.assertEqual(gh.call_args_list[3].args[-5:],
                             tuple(str(self.output / name) for name in sorted(self.files)))
        with (patch.object(cli, "ASSETS", self.output),
              patch.object(cli, "version", return_value=self.version),
              patch.dict(os.environ, {"GITHUB_REPOSITORY": self.repo, "GH_TOKEN": ""}),
              patch.object(release, "fetch", self.fetch), redirect_stdout(StringIO())):
            with self.assertRaisesRegex(ValueError, "Unexpected or missing"):
                cli.verify(windows_only=True)
            cli.verify(windows_only=True, include_linux=True)

    def test_stale_notes_stop_before_creating_a_tag(self):
        with patch("release.gh") as gh:
            for version, highlights in [
                ("1.2.2", [{"title": "标题", "body": "旧版"}]),
                (self.version, []),
                (self.version, [{"title": "标题", "body": " "}]),
                (self.version, ["无标题"]),
            ]:
                self.summary.write_text(json.dumps({"version": version, "highlights": highlights}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "in-app"):
                    self.publish()
            self.notes.write_text("## 拾贴 ClipFerry v1.2.30\n内容", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "RELEASE_NOTES"):
                self.publish()
            gh.assert_not_called()
            self.assertFalse((self.output / "SHA256SUMS").exists())

    def test_missing_separator_cannot_publish_the_entire_history(self):
        self.notes.write_text(f"## {self.heading}\n新版本\n\n## 拾贴 ClipFerry v1.2.2\n旧版本", encoding="utf-8")
        with patch("release.gh") as gh, self.assertRaisesRegex(ValueError, "RELEASE_NOTES"):
            self.publish()
        gh.assert_not_called()

    def test_publish_stops_before_writes_for_existing_release_or_wrong_tag(self):
        ref = {"ref": "refs/tags/" + self.tag, "object": {"sha": "b" * 40}}
        for results, error in [
            (["v1.2.30\nv1.2.3\nv1.2.2"], "already exists"),
            (["", json.dumps([ref])], "different commit"),
        ]:
            with self.subTest(error=error), patch("release.gh", side_effect=results) as gh:
                with self.assertRaisesRegex(ValueError, error):
                    self.publish()
                self.assertEqual(gh.call_count, len(results))
                self.assertFalse((self.output / "SHA256SUMS").exists())

    def test_publish_refuses_a_manifest_from_the_build(self):
        path = self.output / "SHA256SUMS"
        path.write_bytes(b"stale")
        with patch("release.gh", side_effect=["", "[]"]):
            with self.assertRaises(FileExistsError):
                self.publish()
            self.assertEqual(path.read_bytes(), b"stale")

    def test_publish_prepares_exact_assets_before_going_public(self):
        # A tag with the same prefix must not prevent creation of our exact tag.
        other = {"ref": "refs/tags/" + self.tag + "0", "object": {"sha": "b" * 40}}
        with patch("release.gh", side_effect=["v1.2.30", json.dumps([other]), "", "", ""]) as gh:
            self.publish()
            calls = [call.args for call in gh.call_args_list]
        self.assertIn("ref=refs/tags/" + self.tag, calls[2])
        self.assertEqual(calls[3][:5], ("release", "create", self.tag, "--verify-tag", "--draft"))
        self.assertEqual(calls[3][5:9], ("--title", self.heading, "--notes", "本次内容"))
        self.assertEqual(calls[3][-3:], tuple(str(self.output / name) for name in sorted(self.files)))
        self.assertEqual((self.output / "SHA256SUMS").read_bytes(), self.files["SHA256SUMS"])
        self.assertEqual(calls[4], ("release", "edit", self.tag, "--draft=false", "--latest"))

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
