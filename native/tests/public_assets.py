"""Verify the public v0.21.0 and v0.22.0 inputs before any Windows test."""
import os
import json
import shutil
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
}


PINNED = json.loads(Path(__file__).with_name('notes_inputs.json').read_text(encoding='utf-8'))
FILES['0.22.0'] = PINNED['assets']
INSTALLED = PINNED['installed']


def runner_temp():
    if (not __debug__ or sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("GITHUB_REF") != "refs/heads/qa/notes-022-ohk9gq6x"):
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
            if version == '0.22.0' and PINNED['candidate']:
                if name == 'SHA256SUMS':
                    continue
                shutil.copyfile(runner_temp() / 'candidate' / name, dest / name)
            else:
                fetch(url, dest / name, size + 1)
            check(dest / name, version, name)
        if version == '0.22.0' and PINNED['candidate']:
            (dest / 'SHA256SUMS').write_bytes(manifest(dest, asset_names(version, True)))
            check(dest / 'SHA256SUMS', version, 'SHA256SUMS')
        assert manifest(dest, asset_names(version, True)) == (dest / "SHA256SUMS").read_bytes()
        print("PASS pinned executables and exact SHA256SUMS", version)


if __name__ == "__main__":
    verify_all(runner_temp() / "public-windows")
