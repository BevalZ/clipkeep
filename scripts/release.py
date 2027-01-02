"""Version checks, artifact collection, publication and public download verification."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib

from release_assets import asset_names, manifest, verify_public

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "release-assets"


def release_notes(value):
    # The repository retains the full history. GitHub shows only this release.
    text = (ROOT / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    heading, _, body = text.partition("\n---\n")[0].partition("\n")
    prefix = f"## 拾贴 ClipFerry v{value}"
    if (not re.match(re.escape(prefix) + r"(?: |（|$)", heading) or not body.strip()
            or re.search(r"^## 拾贴 ClipFerry v", body, re.MULTILINE)):
        raise ValueError(f"Missing release notes for v{value} at the top of RELEASE_NOTES.md")
    notes = json.loads((ROOT / "ui/src/releaseNotes.json").read_text(encoding="utf-8"))
    highlights = notes.get("highlights") if isinstance(notes, dict) else None
    if not isinstance(highlights, list) or not highlights or notes.get("version") != value or not all(
        isinstance(item, dict) and isinstance(item.get(key), str) and item[key].strip()
        for item in highlights for key in ("title", "body")
    ):
        raise ValueError(f"Update the in-app release notes for v{value}")
    return heading.removeprefix("## "), body.strip()


def version(windows_only=False):
    value = json.loads((ROOT / "native/tauri.conf.json").read_text(encoding="utf-8"))["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", value), "Invalid release version"
    cargo = tomllib.loads((ROOT / "native/Cargo.toml").read_text(encoding="utf-8"))["package"]
    assert cargo["version"] == value, "native/Cargo.toml version differs"
    locked = tomllib.loads((ROOT / "native/Cargo.lock").read_text(encoding="utf-8"))["package"]
    assert any(p["name"] == cargo["name"] and p["version"] == value and "source" not in p
               for p in locked), "Update native/Cargo.lock before building with --locked"
    ui = json.loads((ROOT / "ui/package.json").read_text(encoding="utf-8"))
    assert ui["version"] == value, "ui/package.json version differs"
    lock = json.loads((ROOT / "ui/package-lock.json").read_text(encoding="utf-8"))
    assert lock["version"] == lock["packages"][""]["version"] == value, "ui/package-lock.json version differs"
    if not windows_only:
        android = (ROOT / "android/app/build.gradle").read_text(encoding="utf-8")
        assert f"versionName '{value}'" in android, "Android version differs"
    return value


def collect(target, platform, windows_only=False, include_linux=False):
    build = ROOT / "native/target" / target / "release"
    ASSETS.mkdir(exist_ok=True)
    value = version(windows_only=windows_only)
    if platform == "windows-x64":
        matches = list((build / "bundle" / "nsis").glob("*.exe"))
        assert len(matches) == 1, f"Expected one NSIS installer, found {matches}"
        shutil.copy2(matches[0], ASSETS / f"clipkeep-{value}-windows-x64-setup.exe")
        shutil.copy2(build / "clipkeep.exe", ASSETS / f"clipkeep-{value}-windows-x64-portable.exe")
    elif platform == "linux-x64":
        if not include_linux:
            raise ValueError("Linux collection requires --include-linux")
        deb = list((build / "bundle" / "deb").glob("*.deb"))
        appimage = list((build / "bundle" / "appimage").glob("*.AppImage"))
        assert len(deb) == 1, f"Expected one deb package, found {deb}"
        assert len(appimage) == 1, f"Expected one AppImage package, found {appimage}"
        shutil.copy2(deb[0], ASSETS / f"clipkeep-{value}-linux-x64.deb")
        shutil.copy2(appimage[0], ASSETS / f"clipkeep-{value}-linux-x64.AppImage")
    else:
        raise ValueError(f"Unsupported desktop platform: {platform}")


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True).strip()


def publish(windows_only=False, include_linux=False, include_macos=False):
    value = version(windows_only=windows_only)
    title, notes = release_notes(value)
    tag = f"v{value}"
    checksums = manifest(ASSETS, asset_names(value, windows_only, include_linux, include_macos))
    # Refuse to replace an already published version or move an existing tag.
    releases = gh("api", "repos/{owner}/{repo}/releases", "--paginate", "--jq", ".[].tag_name")
    if tag in releases.splitlines():
        raise ValueError(f"Release {tag} already exists")
    refs = json.loads(gh("api", f"repos/{{owner}}/{{repo}}/git/matching-refs/tags/{tag}"))
    sha = os.environ["GITHUB_SHA"]
    existing = next((ref for ref in refs if ref["ref"] == f"refs/tags/{tag}"), None)
    if existing and existing["object"]["sha"] != sha:
        raise ValueError("Existing tag points to a different commit")
    # Generate the manifest here, never accept or overwrite one supplied by a build.
    with (ASSETS / "SHA256SUMS").open("xb") as stream:
        stream.write(checksums)
    if not existing:
        gh("api", "repos/{owner}/{repo}/git/refs", "-f", f"ref=refs/tags/{tag}", "-f", f"sha={sha}")
    gh("release", "create", tag, "--verify-tag", "--draft", "--title", title,
       "--notes", notes, *[str(p) for p in sorted(ASSETS.iterdir())])
    # Upload succeeds before making the release public.
    print(gh("release", "edit", tag, "--draft=false", "--latest"))


def verify(windows_only=False, include_linux=False, include_macos=False):
    value = version(windows_only=windows_only)
    checksums = manifest(ASSETS, asset_names(value, windows_only, include_linux, include_macos))
    repo = os.environ["GITHUB_REPOSITORY"]
    # Shared runners may exhaust GitHub's anonymous API quota. Only metadata needs gh.
    info = json.loads(gh("api", f"repos/{repo}/releases/tags/v{value}")) if os.getenv("GH_TOKEN") else None
    with tempfile.TemporaryDirectory(prefix="clipferry-verify-") as tmp:
        verify_public(repo, value, windows_only, hashlib.sha256(checksums).hexdigest(),
                      Path(tmp) / "public", info=info, include_linux=include_linux, include_macos=include_macos)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["version", "collect", "publish", "verify"])
    parser.add_argument("--target")
    parser.add_argument("--platform")
    parser.add_argument("--windows-only", action="store_true")
    parser.add_argument("--include-linux", action="store_true")
    parser.add_argument("--include-macos", action="store_true")
    args = parser.parse_args()
    if args.command == "version":
        value = version(windows_only=args.windows_only)
        release_notes(value)
        print(f"version={value}")
    elif args.command == "collect":
        collect(args.target, args.platform, windows_only=args.windows_only,
                include_linux=args.include_linux)
    elif args.command == "publish":
        publish(args.windows_only, args.include_linux, args.include_macos)
    else:
        verify(args.windows_only, args.include_linux, args.include_macos)
