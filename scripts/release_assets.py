"""Check release files against the build and the anonymous GitHub download links."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


def asset_names(version, windows_only, include_linux=False, include_macos=False):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid release version")
    names = {f"clipkeep-{version}-windows-x64-{kind}.exe" for kind in ("portable", "setup")}
    if include_linux:
        names.update({f"clipkeep-{version}-linux-x64.deb",
                      f"clipkeep-{version}-linux-x64.AppImage"})
    if include_macos:
        names.add(f"clipkeep-{version}-macos-arm64.dmg")
    if not windows_only:
        names.update({f"clipkeep-{version}-android.apk", f"clipkeep-{version}-android.aab",
                      "android-signature.txt"})
    return names


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def manifest(folder, names):
    actual = {path.name for path in folder.iterdir()} - {"SHA256SUMS"}
    if actual != names:
        raise ValueError(f"Unexpected or missing release files: {sorted(actual ^ names)}")
    lines = []
    for name in sorted(names):
        path = folder / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Expected a non-empty release file: {name}")
        lines.append(f"{digest(path)}  {name}\n")
    return "".join(lines).encode("ascii")


def fetch(url, path, limit):
    # No GH_TOKEN or curl configuration. Retry while newly published links propagate.
    subprocess.run([
        "curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
        "--connect-timeout", "20", "--max-time", "150", "--retry", "2",
        "--speed-time", "30", "--speed-limit", "1",
        "--retry-all-errors", "--retry-delay", "5", "--max-filesize", str(limit),
        "--output", str(path), url,
    ], check=True, env={k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")})


def verify_public(repo, version, windows_only, expected_digest, folder: Path, *, info=None,
                  include_linux=False, include_macos=False):
    """Verify a fresh download. The expected manifest digest must come from outside this download."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Expected owner/repository")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
        raise ValueError("Missing or invalid build manifest digest")
    names = asset_names(version, windows_only, include_linux, include_macos)
    tag = f"v{version}"
    folder.mkdir()
    if info is None:
        metadata = folder / "release.json"
        fetch(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", metadata, 2**20)
        info = json.loads(metadata.read_bytes())
        metadata.unlink()
    if info["tag_name"] != tag or info["draft"] or info["prerelease"]:
        raise ValueError(f"{tag}: expected a public stable release")
    assets = {item["name"]: item for item in info["assets"]}
    if len(assets) != len(info["assets"]) or set(assets) != names | {"SHA256SUMS"}:
        raise ValueError(f"{tag}: missing, duplicate or unexpected published assets")
    for name in ["SHA256SUMS", *sorted(names)]:
        asset = assets[name]
        url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
        if (asset["state"] != "uploaded" or asset["size"] <= 0
                or asset["browser_download_url"] != url):
            raise ValueError(f"{tag}: invalid published asset {name}")
        path = folder / name
        fetch(url, path, asset["size"])
        actual = digest(path)
        if path.stat().st_size != asset["size"] or asset["digest"] != "sha256:" + actual:
            raise ValueError(f"{tag}: download disagrees with GitHub metadata for {name}")
        if name == "SHA256SUMS" and actual != expected_digest:
            raise ValueError(f"{tag}: published SHA256SUMS differs from the build")
        print(tag, name, asset["size"], actual, flush=True)
    if (folder / "SHA256SUMS").read_bytes() != manifest(folder, names):
        raise ValueError(f"{tag}: downloaded files do not match SHA256SUMS")
    print(f"PASS {tag}: all public downloads match the expected manifest")
