"""Version checks, artifact collection, and publication for the remote release workflow."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "release-assets"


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


def collect(target, platform, windows_only=False):
    build = ROOT / "native/target" / target / "release"
    ASSETS.mkdir(exist_ok=True)
    assert platform == "windows-x64", "Only Windows desktop releases are enabled"
    matches = list((build / "bundle" / "nsis").glob("*.exe"))
    assert len(matches) == 1, f"Expected one NSIS installer, found {matches}"
    value = version(windows_only=windows_only)
    shutil.copy2(matches[0], ASSETS / f"clipkeep-{value}-windows-x64-setup.exe")
    shutil.copy2(build / "clipkeep.exe", ASSETS / f"clipkeep-{value}-windows-x64-portable.exe")


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True).strip()


def publish(windows_only=False):
    value = version(windows_only=windows_only)
    tag = f"v{value}"
    expected = ["windows-x64-setup.exe", "windows-x64-portable.exe"]
    allowed = {f"clipkeep-{value}-{name}" for name in expected} | {"SHA256SUMS"}
    if not windows_only:
        expected.extend(["android.apk", "android.aab"])
        allowed |= {f"clipkeep-{value}-android.apk", f"clipkeep-{value}-android.aab", "android-signature.txt"}
    assert all(p.name in allowed for p in ASSETS.iterdir()), "Unexpected release artifact"
    for name in expected:
        path = ASSETS / f"clipkeep-{value}-{name}"
        assert path.is_file() and path.stat().st_size > 0, f"Missing {path}"
    checksums = []
    for path in sorted(ASSETS.iterdir()):
        if path.name != "SHA256SUMS":
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            checksums.append(f"{digest}  {path.name}\n")
    (ASSETS / "SHA256SUMS").write_text("".join(checksums))
    # Refuse to replace an already published version or move an existing tag.
    releases = json.loads(gh("api", "repos/{owner}/{repo}/releases", "--paginate"))
    assert not any(r["tag_name"] == tag for r in releases), f"Release {tag} already exists"
    refs = json.loads(gh("api", f"repos/{{owner}}/{{repo}}/git/matching-refs/tags/{tag}"))
    sha = os.environ["GITHUB_SHA"]
    for ref in refs:
        if ref["ref"] == f"refs/tags/{tag}":
            assert ref["object"]["sha"] == sha, "Existing tag points to a different commit"
    if not any(ref["ref"] == f"refs/tags/{tag}" for ref in refs):
        gh("api", "repos/{owner}/{repo}/git/refs", "-f", f"ref=refs/tags/{tag}", "-f", f"sha={sha}")
    gh("release", "create", tag, "--verify-tag", "--draft", "--title", f"拾贴 ClipFerry {tag}",
       "--notes-file", str(ROOT / "RELEASE_NOTES.md"), *[str(p) for p in sorted(ASSETS.iterdir())])
    # Upload succeeds before making the release public.
    gh("release", "edit", tag, "--draft=false", "--latest")
    print(gh("release", "view", tag, "--json", "url", "--jq", ".url"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["version", "collect", "publish"])
    parser.add_argument("--target")
    parser.add_argument("--platform")
    parser.add_argument("--windows-only", action="store_true")
    args = parser.parse_args()
    if args.command == "version":
        print(f"version={version(windows_only=args.windows_only)}")
    elif args.command == "collect":
        collect(args.target, args.platform, windows_only=args.windows_only)
    else:
        publish(windows_only=args.windows_only)
