import json
import plistlib
import tempfile
import unittest
from pathlib import Path

from check_macos_bundle import NATIVE, check_app, check_config


class Preflight(unittest.TestCase):
    def setUp(self):
        self.common = json.loads((NATIVE / "tauri.conf.json").read_text(encoding="utf-8"))
        self.override = json.loads((NATIVE / "tauri.macos.conf.json").read_text(encoding="utf-8"))

    def test_minimal_configuration(self):
        check_config(self.common, self.override)
        for key, value in [("hardenedRuntime", False), ("entitlements", "unexpected.plist"),
                           ("minimumSystemVersion", "10.13")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_config(self.common, {"bundle": {"targets": ["dmg"], "macOS": {
                    **self.override["bundle"]["macOS"], key: value}}})

    def test_app_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Test.app"
            contents = app / "Contents"
            binary = contents / "MacOS" / "clipkeep"
            binary.parent.mkdir(parents=True)
            binary.touch()
            (contents / "Info.plist").write_bytes(plistlib.dumps({
                "CFBundleIdentifier": self.common["identifier"],
                "CFBundleExecutable": "clipkeep",
                "CFBundleShortVersionString": self.common["version"],
                "LSMinimumSystemVersion": "12.0",
            }))
            check_app(app, self.common)
            bridge = binary.with_name("clipferry-mcp")
            bridge.touch()
            bridge.chmod(0o755)
            check_app(app, self.common)
            for extra in ["portable.flag", "More.app", "Library.dylib", "helper"]:
                item = binary.with_name(extra)
                item.touch()
                if extra == "helper":
                    item.chmod(0o755)
                with self.subTest(extra=extra), self.assertRaises(ValueError):
                    check_app(app, self.common)
                item.unlink()
            misplaced = contents / "Resources" / bridge.name
            misplaced.parent.mkdir()
            bridge.rename(misplaced)
            with self.assertRaisesRegex(ValueError, "additional executable"):
                check_app(app, self.common)
            misplaced.unlink()
            bridge.symlink_to(binary)
            with self.assertRaisesRegex(ValueError, "symbolic links"):
                check_app(app, self.common)


if __name__ == "__main__":
    unittest.main()
