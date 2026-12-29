"""Read-only C6 gate. Fetch published releases and the CI candidate into a fresh directory."""
import hashlib
import os
import shutil
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from release_assets import asset_names, manifest, verify_public

# Pin the published manifest independently of the files returned by the download.
MANIFESTS = {
    "0.17.0": "5517cc262687d7c6470179e0008685ffb629a857264ce5834fef6d2973015fbf",
    "0.19.1": "805aec14da9e39bb0270ce16487de3dcfb7ed562f86cbc7038eb9f22a4f28ee2",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def download(root):
    """Do not return any executable until all three releases have passed."""
    verified = {}
    for version, expected_digest in MANIFESTS.items():
        folder = root / ("v" + version)
        verify_public("BevalZ/clipkeep", version, True, expected_digest, folder)
        verified[version] = folder / f"clipkeep-{version}-windows-x64-portable.exe"
    candidate = "0.19.2"
    folder = root / ("v" + candidate)
    shutil.copytree("candidate-assets", folder)
    sums = manifest(folder, asset_names(candidate, True))
    assert sha(sums) == os.environ["EXPECTED_MANIFEST"]
    print("PASS candidate", candidate, sha(sums), sums.decode())
    verified[candidate] = folder / f"clipkeep-{candidate}-windows-x64-portable.exe"
    return verified


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="clipferry-c6-") as temp:
        download(Path(temp))
