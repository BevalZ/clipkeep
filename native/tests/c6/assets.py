"""Read-only C6 gate. Fetch all three published releases into a fresh directory."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

# Pin the published manifest independently of the files returned by the download.
MANIFESTS = {
    "0.17.0": "5517cc262687d7c6470179e0008685ffb629a857264ce5834fef6d2973015fbf",
    "0.19.0": "343871e7bda2e7df1811930b5166db3b748b8f9987b82f04c4afd78c7d9a8727",
    "0.19.1": "805aec14da9e39bb0270ce16487de3dcfb7ed562f86cbc7038eb9f22a4f28ee2",
}
API = "https://api.github.com/repos/BevalZ/clipkeep/releases"


def fetch(url, binary=False):
    args = ["curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
            "--connect-timeout", "25", "--max-time", "150", "--retry", "2",
            "--max-filesize", "16777216"]
    if binary:
        args.extend(["-H", "Accept: application/octet-stream"])
    return subprocess.check_output([*args, url])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify(version, files):
    names = [f"clipkeep-{version}-windows-x64-{kind}.exe" for kind in ("portable", "setup")]
    if set(files) != {*names, "SHA256SUMS"}:
        raise ValueError(f"{version}: expected exactly the two Windows EXEs and SHA256SUMS")
    manifest = files["SHA256SUMS"]
    if sha(manifest) != MANIFESTS[version]:
        raise ValueError(f"{version}: unexpected SHA256SUMS digest")
    # Build the complete expected manifest. Reject missing, repeated and foreign paths.
    expected = "".join(f"{sha(files[name])}  {name}\n" for name in names)
    if manifest != expected.encode("ascii"):
        raise ValueError(f"{version}: EXEs do not match SHA256SUMS")
    return names[0]


def download(root):
    """Return portable paths only after every release has passed the gate."""
    verified = {}
    for version in MANIFESTS:
        tag = "v" + version
        info = json.loads(fetch(f"{API}/tags/{tag}"))
        if info["tag_name"] != tag or info["draft"] or info["prerelease"]:
            raise ValueError(f"{tag}: stable release required")
        files = {}
        for asset in info["assets"]:
            name = asset["name"]
            if name in files or asset["state"] != "uploaded":
                raise ValueError(f"{tag}: duplicate or unavailable asset")
            data = fetch(f"{API}/assets/{int(asset['id'])}", binary=True)
            if len(data) != asset["size"] or asset["digest"] != "sha256:" + sha(data):
                raise ValueError(f"{tag}: asset metadata mismatch for {name}")
            files[name] = data
        portable = verify(version, files)
        folder = root / tag
        folder.mkdir()
        for name, data in files.items():
            (folder / name).write_bytes(data)
            print(tag, name, len(data), sha(data), flush=True)
        verified[version] = folder / portable
    print("PASS all published Windows installers and portable files match the pinned manifests")
    return verified


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="clipferry-c6-") as temp:
        download(Path(temp))
