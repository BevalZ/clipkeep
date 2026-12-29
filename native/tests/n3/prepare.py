"""Prepare identical QA hooks in a disposable checkout. Select db.rs and the main window focus setting from the exact commits."""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import sys

QA = Path(__file__).resolve().parent
VERSIONS = {"before": "a2a4d925aa59984d788a885feaa6449930efda1e",
            "after": "17be45c3d6932bd0e5c6eb69a3a75a0de97cc107"}


def git(*args):
    return subprocess.check_output(["git", *args])


def generate_seed():
    folder = Path("native/core-tests/src/bin")
    perf = (folder / "storage_perf.rs").read_text(encoding="utf-8")
    search = (folder / "storage_perf/search.rs").read_text(encoding="utf-8")
    body = perf[perf.index("fn body("):perf.index("fn main(")]
    fixture = search[search.index("fn fixture("):search.index("// Fixed plain terms")]
    (folder / "n3_seed.rs").write_text(
        (QA / "seed.rs").read_text(encoding="utf-8") + "\n" + body + fixture, encoding="utf-8")


def instrument():
    assert os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    assert os.environ["GITHUB_REF"] == "refs/heads/qa/n3-windows-04bf679"
    paths = ["--", "native/src", "native/Cargo.toml", "native/Cargo.lock", "native/build.rs",
             "native/tauri.conf.json", "native/tauri.windows.conf.json", "ui"]
    assert git("diff", "--name-only", *VERSIONS.values(), *paths).splitlines() == [b"native/src/db.rs", b"native/tauri.conf.json"]
    assert not git("diff", "--name-only", VERSIONS["after"], *paths)
    import json
    before, after = [json.loads(git("show", sha + ":native/tauri.conf.json")) for sha in VERSIONS.values()]
    assert after["app"]["windows"][0].pop("focus") is False and before == after
    source = Path("native/src/lib.rs")
    code = source.read_text(encoding="utf-8")
    anchor = ".invoke_handler(tauri::generate_handler!["
    assert code.count(anchor) == 1
    source.write_text(code.replace(anchor, anchor + "\n            n3_report,") +
                      "\n" + (QA / "report.rs").read_text(encoding="utf-8"), encoding="utf-8")
    entry = Path("ui/src/main.ts")
    shutil.copyfile(QA / "probe.ts", entry.with_name("n3_probe.ts"))
    entry.write_text('import "./n3_probe";\n' + entry.read_text(encoding="utf-8"), encoding="utf-8")
    generate_seed()


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        instrument()
    else:
        sha = VERSIONS[sys.argv[1]]
        source = git("show", sha + ":native/src/db.rs")
        Path("native/src/db.rs").write_bytes(source)
        print("Database source", sha, hashlib.sha256(source).hexdigest())
        config = git("show", sha + ":native/tauri.conf.json")
        Path("native/tauri.conf.json").write_bytes(config)
        print("Window configuration", sha, hashlib.sha256(config).hexdigest())
