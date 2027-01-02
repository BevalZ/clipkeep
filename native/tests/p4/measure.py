"""Short, alternating Windows WebView2 comparison on one disposable desktop."""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
from statistics import median
import subprocess
import sys
import time

import psutil
from prepare import VERSIONS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from focus_regression import Probe

USER = ctypes.WinDLL("user32", use_last_error=True)
USER.IsWindowVisible.argtypes = (wintypes.HWND,)
USER.GetForegroundWindow.restype = wintypes.HWND
USER.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
ORDER = [("before", "after"), ("after", "before"), ("before", "after"),
         ("after", "before"), ("before", "after")]
STAGES = ("ready", "settings", "hidden", "awake", "done")
SETTINGS = {"hotkeyEnabled": True, "hotkey": "ctrl+alt+v", "captureImages": False,
            "checkUpdateOnStart": False, "keepOnBlur": False, "theme": "light",
            "material": "classic", "density": "standard", "retentionDays": 0, "maxStorageMb": 0}


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def save(path, info):
    path.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")


def check_db(path):
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (6,)
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert db.execute("SELECT count(*),count(delete_at),sum(kind='text') FROM clips").fetchone() == (240, 0, 240)
        rows = db.execute("SELECT id,hash,updated_at,content FROM clips ORDER BY id").fetchall()
    db.close()
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def sample(root, start):
    host = root.memory_info()
    count = ws = private = 0
    for child in root.children(recursive=True):
        try:
            if child.name().lower() == "msedgewebview2.exe":
                mem = child.memory_info()
                count += 1
                ws += mem.rss
                private += mem.private
        except psutil.NoSuchProcess:
            continue
    return {"ms": (time.perf_counter() - start) * 1000, "children": count,
            "host_ws": host.rss, "webview_ws": ws, "tree_ws": host.rss + ws,
            "host_private": host.private, "webview_private": private,
            "tree_private": host.private + private}


def check_window(event, stage, pid, target, field):
    hwnd = event["hwnd"]
    owner = wintypes.DWORD()
    USER.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    assert owner.value == pid == event["pid"]
    shown = stage in ("ready", "settings", "awake")
    visible = bool(USER.IsWindowVisible(hwnd))
    foreground = USER.GetForegroundWindow() == hwnd
    assert foreground == visible == shown == event["visible"], (stage, visible, foreground, event)
    event.update(hwnd_visible=visible, foreground=foreground)
    if not shown:
        assert event["result"] == {"hidden": True, "unmounted": True}
        event["target"] = target.call("status")
        assert event["target"] == {"foreground": True, "field": field}, event
    if stage == "awake":
        assert event["result"] == {"focused": True, "first": "240"}
    if stage == "settings":
        assert event["result"] == {"opened": 3, "returned": 2}


def one(work, output, target, variant, index, position, digest):
    label = f"{index:02}-{variant}"
    folder = work / label
    data = folder / "data"
    data.mkdir(parents=True)
    profile = folder / "webview"
    (folder / "portable.flag").touch()
    exe = folder / "clipkeep.exe"
    shutil.copyfile(work / (variant + ".exe"), exe)
    db = data / "clipkeep.db"
    shutil.copyfile(work / "seed.db", db)
    assert sha(db) == sha(work / "seed.db") and sha(exe) == sha(work / (variant + ".exe"))
    save(data / "settings.json", SETTINGS)
    (data / "hotkey-diagnostics.enabled").write_text("enabled", encoding="utf-8")
    field = index % 2
    target.call("focus", index=field)
    expected = {"foreground": True, "field": field}
    assert target.call("status") == expected
    events, samples = {}, []
    hotkey = None
    env = {**os.environ, "P4_DESKTOP_QA": "1", "WEBVIEW2_USER_DATA_FOLDER": str(profile)}
    print("Starting", label)
    start = time.perf_counter()
    start_us = time.time_ns() // 1000
    proc = subprocess.Popen([str(exe)], cwd=folder, env=env)
    root = psutil.Process(proc.pid)
    try:
        while "done" not in events:
            assert proc.poll() is None, ("Early exit", proc.returncode)
            failed = data / "p4-failed.json"
            if failed.exists():
                raise RuntimeError(failed.read_text(encoding="utf-8"))
            stage = STAGES[len(events)]
            path = data / f"p4-{stage}.json"
            if path.exists():
                event = json.loads(path.read_text(encoding="utf-8"))
                check_window(event, stage, proc.pid, target, field)
                events[stage] = event
                print(label, stage, (event["time_us"] - start_us) / 1000, event["result"])
            point = sample(root, start)
            samples.append(point)
            if "hidden" in events and hotkey is None:
                since = point["ms"] - (events["hidden"]["time_us"] - start_us) / 1000
                assert not USER.IsWindowVisible(events["hidden"]["hwnd"])
                if since >= 10050:
                    events["hidden"]["late_target"] = target.call("status")
                    assert events["hidden"]["late_target"] == expected
                    hotkey = time.time_ns() // 1000
                    assert target.call("hotkey")
            if point["ms"] > 35000:
                raise TimeoutError((label, stage, point))
            time.sleep(.025)

        drift = abs(time.time_ns() // 1000 - start_us - (time.perf_counter() - start) * 1e6)
        assert drift < 5000, drift
        children = root.children(recursive=True)
        assert proc.wait(timeout=8) == 0
        assert not psutil.wait_procs(children, timeout=8)[1]
        assert any(p.is_dir() for p in profile.rglob("Default"))
        after_exit = target.call("status")
        assert after_exit == expected and target.call("text") == ["左右", "左右"]
        assert check_db(db) == digest
        settings = json.loads((data / "settings.json").read_text(encoding="utf-8"))
        assert all(settings[k] == v for k, v in SETTINGS.items())
        assert not (data / "settings.json.bad").exists()
        log = (data / "hotkey-diagnostics.log").read_text(encoding="utf-8")
        assert not any(error in log for error in ("set-memory-level-failed", "restore-focus-failed", "hide-main-failed"))
        stamps = [(events[name]["time_us"] - start_us) / 1000 for name in STAGES]
        startup, _, hidden, awake, _ = stamps
        wake = (events["awake"]["time_us"] - hotkey) / 1000
        assert 0 < startup < hidden < awake - wake < awake and wake > 0
        metrics = {"startup_ms": startup, "wake_ms": wake}
        for name, second in (("early", 2), ("late", 9)):
            window = [s for s in samples if 1000 * second <= s["ms"] - hidden < 1000 * (second + 1)]
            assert len(window) >= 10 and min(s["children"] for s in window) >= 2
            for metric in ("tree_ws", "tree_private"):
                metrics[name + "_" + metric] = median(s[metric] for s in window)
        for metric in ("tree_ws", "tree_private"):
            metrics["peak_" + metric] = max(s[metric] for s in samples if s["ms"] < hidden + 10000)
        save(output / (label + ".json"), {
            "round": index, "position": position, "variant": variant, "sha": VERSIONS[variant],
            "pid": proc.pid, "start_us": start_us, "hotkey_us": hotkey, "drift_us": drift,
            "events": events, "after_exit": after_exit, "db_digest": digest,
            "metrics": metrics, "samples": samples,
        })
        print(label, "PASS", len(samples), "sweeps", metrics)
    except Exception:
        print("Failed", label, list(events), "sample count", len(samples))
        diag = data / "hotkey-diagnostics.log"
        if diag.exists():
            print([line for line in diag.read_text(encoding="utf-8").splitlines()
                   if any(key in line for key in ("hook-installed", "show-main", "hide-main", "restore-focus", "memory-level"))][-20:])
        raise
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=8)


def main():
    assert sys.platform == "win32" and os.environ["RUNNER_ENVIRONMENT"] == "github-hosted"
    assert os.environ["GITHUB_REF"] == "refs/heads/qa/p4-windows-0zyugr0s"
    tmp = Path(os.environ["RUNNER_TEMP"]).resolve()
    work, output = tmp / "p4", tmp / "p4-results"
    output.mkdir()
    seed = work / "seed.db"
    subprocess.run([str(work / "before.exe")], cwd=work, check=True, timeout=20,
                   env={**os.environ, "P4_SEED": str(seed)})
    digest = check_db(seed)
    files = [seed, work / "before.exe", work / "after.exe"]
    hashes = {f.name: sha(f) for f in files}
    assert hashes["before.exe"] != hashes["after.exe"]
    meta = {"platform": platform.platform(), "cpu": platform.processor(), "threads": os.cpu_count(),
            "memory": psutil.virtual_memory().total, "python": sys.version, "psutil": psutil.__version__,
            "sha256": hashes, "db_digest": digest, "versions": VERSIONS, "qa": os.environ["GITHUB_SHA"],
            "run": os.environ["GITHUB_RUN_ID"], "order": ORDER, "settings": SETTINGS}
    print(meta)
    save(output / "environment.json", meta)
    target = Probe(Path("native/target/release/examples/focus_probe.exe").resolve(), "--target")
    try:
        for index, pair in enumerate(ORDER):
            for position, variant in enumerate(pair, 1):
                one(work, output, target, variant, index, position, digest)
    finally:
        target.close()
    assert hashes == {f.name: sha(f) for f in files}
    print("PASS 2 warmups + 4 pairs, 30 settings visits, 10 hotkey wakes and 20 dismissals")


if __name__ == "__main__":
    main()
