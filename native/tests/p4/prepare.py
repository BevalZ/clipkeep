"""Select only the two P4 commits and apply identical, test-only observers."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

QA = Path(__file__).resolve().parent
VERSIONS = {"before": "59eb49a4ca46381d5168189a900a6a08f32c6820",
            "after": "f9aed53fcd53d3b44d5a88186c8c5d021260d397"}
PRODUCT = ["native/src", "native/Cargo.toml", "native/Cargo.lock", "native/build.rs",
           "native/tauri.conf.json", "native/tauri.windows.conf.json", "native/examples", "ui"]


def git(*args):
    return subprocess.check_output(["git", *args])


def inject(root):
    path = root / "native/src/lib.rs"
    lib = path.read_text(encoding="utf-8")
    handler = ".invoke_handler(tauri::generate_handler!["
    entry = "pub fn run() {"
    assert lib.count(handler) == lib.count(entry) == 1
    lib = lib.replace(handler, handler + "\n            p4_report,")
    lib = lib.replace(entry, entry + """
    if let Some(seed) = std::env::var_os("P4_SEED") {
        assert_eq!(std::env::var("RUNNER_ENVIRONMENT").unwrap(), "github-hosted");
        p4_seed(Path::new(&seed));
        return;
    }""")
    path.write_text(lib + "\n" + (QA / "probe.rs").read_text(encoding="utf-8"), encoding="utf-8")
    main = root / "ui/src/main.ts"
    shutil.copyfile(QA / "probe.ts", main.with_name("p4_probe.ts"))
    main.write_text('import "./p4_probe";\n' + main.read_text(encoding="utf-8"), encoding="utf-8")


if __name__ == "__main__":
    assert os.environ["RUNNER_ENVIRONMENT"] == "github-hosted"
    assert os.environ["GITHUB_REF"] == "refs/heads/qa/p4-windows-0zyugr0s"
    assert not git("diff", "--name-only", "HEAD", VERSIONS["after"], "--", *PRODUCT)
    sha = VERSIONS[sys.argv[1]]
    git("restore", "--source", sha, "--worktree", "--", *PRODUCT)
    assert not git("diff", "--name-only", sha, "--", *PRODUCT)
    inject(Path("."))
    print("Instrumented", sha)
