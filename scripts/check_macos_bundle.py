"""Offline preflight for the internal build. No identity, keychain or network access."""
import json
from pathlib import Path
import plistlib
import sys

NATIVE = Path(__file__).resolve().parents[1] / "native"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_config(common, override):
    require(common["identifier"] == "com.clipkeep.clipboard", "Unexpected application identifier")
    require(not common["app"].get("macOSPrivateApi"), "Review private API usage")
    require(override["bundle"]["targets"] == ["dmg"], "Expected a DMG target")
    mac = {**common["bundle"].get("macOS", {}), **override["bundle"]["macOS"]}
    require(mac.get("hardenedRuntime") is True, "Hardened Runtime must be configured")
    require(mac.get("minimumSystemVersion") == "12.0", "Deployment target changed")
    require(not mac.get("entitlements"), "Review entitlement changes before signing")
    require(not mac.get("signingIdentity"), "Do not configure an identity for internal CI")


def check_app(app, common):
    contents = app / "Contents"
    with (contents / "Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    require(info["CFBundleIdentifier"] == common["identifier"], "Bundle identity mismatch")
    require(info["CFBundleShortVersionString"] == common["version"], "Version mismatch")
    require(info["LSMinimumSystemVersion"] == "12.0", "Bundle deployment target mismatch")
    main = contents / "MacOS" / info["CFBundleExecutable"]
    require(main.is_file() and main.parent == contents / "MacOS", "Missing main executable")
    bridge = contents / "MacOS" / "clipferry-mcp"
    for entry in contents.rglob("*"):
        require(not entry.is_symlink(), "Review nested symbolic links")
        require(entry.name != "portable.flag", "Portable mode must not travel in the app")
        require(entry.suffix.lower() not in {".app", ".xpc", ".appex", ".framework", ".dylib", ".bundle"},
                "Review nested code and signing order")
        if entry.is_file() and entry not in (main, bridge):
            require(not entry.stat().st_mode & 0o111, "Review additional executable files")


if __name__ == "__main__":
    common = json.loads((NATIVE / "tauri.conf.json").read_text(encoding="utf-8"))
    override = json.loads((NATIVE / "tauri.macos.conf.json").read_text(encoding="utf-8"))
    check_config(common, override)
    if len(sys.argv) == 2:
        check_app(Path(sys.argv[1]), common)
        print("MAC-6 | bundle metadata and nested code checks 2/2 | signing and notarization 0")
    elif len(sys.argv) != 1:
        raise SystemExit("Usage: check_macos_bundle.py [internal.app]")
    print("MAC-6 | static configuration 7/7 | 0 steps remaining")
