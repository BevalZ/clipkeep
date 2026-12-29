"""Observe the real foreground on a disposable runner, without a WebView probe."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import psutil
from prepare import VERSIONS, generate_seed, git

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from focus_regression import Probe


def prepare():
    paths = ["--", "native/src", "native/Cargo.toml", "native/Cargo.lock", "native/build.rs",
             "native/tauri.conf.json", "native/tauri.windows.conf.json", "ui"]
    assert git("diff", "--name-only", *VERSIONS.values(), *paths).splitlines() == [b"native/src/db.rs"]
    assert not git("diff", "--name-only", VERSIONS["after"], *paths)
    generate_seed()
    # A configuration-only control for the hidden WebView's initial focus.
    # Copy the full windows list because config overrides replace arrays.
    windows = json.loads(Path("native/tauri.conf.json").read_text(encoding="utf-8"))["app"]["windows"]
    assert windows[0]["label"] == "main" and not windows[0]["visible"]
    windows[0]["focus"] = False
    config = {"identifier": "com.clipkeep.clipboard.n3-qa", "productName": "拾贴 ClipFerry",
              "app": {"windows": windows}}
    (Path(os.environ["RUNNER_TEMP"]) / "n3/initial-focus-off.json").write_text(
        json.dumps(config, ensure_ascii=False), encoding="utf-8")


def front():
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user.IsWindowVisible.argtypes = (wintypes.HWND,)
    window = user.GetForegroundWindow()
    pid = wintypes.DWORD()
    if window:
        user.GetWindowThreadProcessId(window, ctypes.byref(pid))
    return pid.value, bool(window and user.IsWindowVisible(window))


def observe(work, target, variant, minimized, field):
    data = work / "data"
    log = data / "hotkey-diagnostics.log"
    log.unlink(missing_ok=True)
    (data / "hotkey-diagnostics.enabled").write_text("enabled", encoding="utf-8")
    (data / "settings.json").write_text(json.dumps({
        "hotkeyEnabled": True, "hotkey": "ctrl+alt+v", "captureImages": False, "checkUpdateOnStart": False,
        "keepOnBlur": False, "retentionDays": 0, "maxStorageMb": 0,
    }), encoding="utf-8")
    for suffix in ("", "-wal", "-shm"):
        (data / ("clipkeep.db" + suffix)).unlink(missing_ok=True)
    shutil.copyfile(data / "seed.db", data / "clipkeep.db")

    def select(index):
        target.call("focus", index=index)
        assert target.call("status") == {"field": index, "foreground": True}

    def diagnostics():
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    select(field)
    started = time.time()
    proc = subprocess.Popen([str(work / (variant + ".exe"))] + (["--minimized"] if minimized else []), cwd=work)
    root = psutil.Process(proc.pid)
    reports = []
    changes = []
    try:
        until = time.monotonic() + 60
        while time.monotonic() < until:
            assert proc.poll() is None
            pid, visible = front()
            which = {target.process.pid: "target", proc.pid: "app", 0: "none"}.get(pid, "other")
            if not changes or changes[-1][1:] != [which, visible]:
                changes.append([round((time.time() - started) * 1000), which, visible])
            if minimized:
                if any("hook-installed" in line for line in diagnostics()):
                    break
            elif pid == proc.pid and visible:
                break
            time.sleep(.005)
        else:
            raise TimeoutError((variant, changes, diagnostics()))
        time.sleep(1.5)
        entry = target.call("status")
        print(variant, "minimized" if minimized else "direct", "timeline (ms)", changes, "target", entry)

        def dismiss(source, index):
            deadline = time.monotonic() + 6
            while front() != (proc.pid, True) and time.monotonic() < deadline:
                time.sleep(.01)
            time.sleep(.35)
            assert front() == (proc.pid, True), (source, front(), diagnostics())
            assert target.call("submit", method="escape")
            deadline = time.monotonic() + 4
            while front()[0] == proc.pid and time.monotonic() < deadline:
                time.sleep(.01)
            time.sleep(.65)
            status = target.call("status")
            assert target.call("text") == ["左右", "左右"]
            print(variant, source, "expected EDIT", index, "observed", status)
            reports.append({"source": source, "expected": index, "status": status})
            assert front()[0] != proc.pid, diagnostics()

        if not minimized:
            dismiss("direct", field)
        for index in (0, 1):
            select(index)
            assert target.call("hotkey")
            dismiss("hotkey", index)
        trace = [line for line in diagnostics() if any(
            key in line for key in ("started", "hook-installed", "show-main", "hide-main", "restore-focus"))]
        print(variant, "diagnostics", trace)
        return {"variant": variant, "minimized": minimized, "field": field, "start_ms": round(started * 1000),
                "timeline": changes, "entry": entry, "events": reports, "diagnostics": trace}
    finally:
        kids = root.children(recursive=True) if proc.poll() is None else []
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=8)
        _, remaining = psutil.wait_procs(kids, timeout=10)
        assert not remaining, remaining


if __name__ == "__main__":
    assert sys.platform == "win32" and os.environ["RUNNER_ENVIRONMENT"] == "github-hosted"
    assert os.environ["GITHUB_REF"] == "refs/heads/qa/n3-windows-04bf679"
    if sys.argv[1] == "prepare":
        prepare()
    else:
        root = Path(os.environ["RUNNER_TEMP"]).resolve()
        work = root / "n3"
        assert (work / "portable.flag").is_file() and (work / "data/seed.db").is_file()
        output = root / "n3-activation"
        output.mkdir(exist_ok=False)
        fixture = Probe(Path("native/target/release/examples/focus_probe.exe").resolve(), "--target")
        try:
            for variant in ("before", "after", "initial-focus-off"):
                for mode, field in (("direct", 0), ("direct", 1), ("minimized", 1)):
                    result = observe(work, fixture, variant, mode == "minimized", field)
                    (output / f"{variant}-{mode}-{field}.json").write_text(
                        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            fixture.close()
