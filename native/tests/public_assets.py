"""Verify every public input against HANDOFF.md at 82a5492 before starting either drill."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from release_assets import asset_names, digest, fetch, manifest

# Names, byte counts, and SHA-256 come from the recorded release checks.
FILES = {
    "0.21.0": {
        "SHA256SUMS": (
            211, "df0b273783a8417a8afbce98b79c1ae2bb31c32d4043400bf12a3f36b2e03f08"),
        "clipkeep-0.21.0-windows-x64-portable.exe": (
            8_633_856, "2e7fb30dea21c55c4543d7afbbc15b188aa35a88a39cf0c693399f43554c3656"),
        "clipkeep-0.21.0-windows-x64-setup.exe": (
            3_026_843, "dc0689af57641b5cc80c0318811a3fb585dedcac67b16647bc09b25a35729319"),
    },
    "0.20.0": {
        "SHA256SUMS": (
            211, "106811c31cb348ea6e28b5332c3961e2a4699c58a5ecf1734c991138e0a41cb1"),
        "clipkeep-0.20.0-windows-x64-portable.exe": (
            8_630_272, "49cd58828fc71cdc812f2630e906af2fcb07df4de3500342096f4c860d084e46"),
        "clipkeep-0.20.0-windows-x64-setup.exe": (
            3_022_739, "7773dd8bbc786ba66fee4fabc4013eca8c64f7f8fc41b2a0e852a446c9e8f351"),
    },
}


def runner_temp():
    if (not __debug__ or sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("GITHUB_REF") != "refs/heads/qa/preview-021-cj6u9t6s"):
        raise SystemExit("Only run on the designated disposable Windows QA desktop")
    return Path(os.environ["RUNNER_TEMP"]).resolve()


def check(path, version, name):
    size, expected = FILES[version][name]
    actual = digest(path)
    if (path.stat().st_size, actual) != (size, expected):
        raise SystemExit(f"STOP unexpected bytes for {version}/{name}: {path.stat().st_size} {actual}")
    print("Verified", version, path.name, size, actual)


def public_exe(version, kind):
    name = f"clipkeep-{version}-windows-x64-{kind}.exe"
    path = runner_temp() / "public-windows" / version / name
    check(path, version, name)
    return path


def verify_all(folder):
    folder.mkdir()
    for version, assets in FILES.items():
        dest = folder / version
        dest.mkdir()
        for name, (size, _) in assets.items():
            url = f"https://github.com/BevalZ/clipkeep/releases/download/v{version}/{name}"
            fetch(url, dest / name, size + 1)
            check(dest / name, version, name)
        assert manifest(dest, asset_names(version, True)) == (dest / "SHA256SUMS").read_bytes()
        print("PASS anonymous downloads and exact SHA256SUMS", version)


if __name__ == "__main__":
    verify_all(runner_temp() / "public-windows")
