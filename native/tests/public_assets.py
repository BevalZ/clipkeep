"""Verify the public v0.25.0 inputs before any Windows test."""
import os
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from release_assets import asset_names, digest, fetch, manifest

# Names, byte counts, and SHA-256 come from the recorded release checks.
PINNED = json.loads(Path(__file__).with_name('notes_inputs.json').read_text(encoding='utf-8'))
FILES = PINNED['assets']
INSTALLED = PINNED['installed']
assert set(FILES) == set(INSTALLED) == {'0.25.0'}


def runner_temp():
    if (not __debug__ or sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("GITHUB_REF") != "refs/heads/qa/status-025-73fjzdzw"):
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
    for version in ("0.25.0",):
        assets = FILES[version]
        dest = folder / version
        dest.mkdir()
        for name, (size, _) in assets.items():
            url = f"https://github.com/BevalZ/clipkeep/releases/download/v{version}/{name}"
            fetch(url, dest / name, size + 1)
            check(dest / name, version, name)
        lines = (dest / "SHA256SUMS").read_text().splitlines()
        assert len(lines)==7
        for item in asset_names(version, True):
            assert f'{digest(dest/item)}  {item}' in lines
        print("PASS pinned executables and exact SHA256SUMS", version)


if __name__ == "__main__":
    verify_all(runner_temp() / "public-windows")
