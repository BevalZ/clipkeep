"""Check the public and candidate NSIS installers on a separate disposable runner."""
import os
import sys

if (not __debug__ or sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true"
        or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"):
    raise SystemExit("Only run the installer drill on a disposable GitHub-hosted Windows runner")

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import winreg

import psutil
import win32api
import win32clipboard

from assets import download

data = Path(os.environ["APPDATA"]) / "com.clipkeep.clipboard"
db = data / "clipkeep.db"
log = data / "hotkey-diagnostics.log"


def wait(title, fn, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            value = fn()
            if value:
                return value
        except (FileNotFoundError, sqlite3.OperationalError, psutil.NoSuchProcess):
            pass
        time.sleep(.2)
    raise TimeoutError(title)


def read(sql, *args):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        return conn.execute(sql, args).fetchall()


def uninstall_keys():
    keys = []
    path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        return []  # A fresh user may have no per-user installations at all.
    with root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            subkey = winreg.EnumKey(root, i)
            with winreg.OpenKey(root, subkey) as entry:
                try:
                    name = winreg.QueryValueEx(entry, "DisplayName")[0]
                except FileNotFoundError:
                    continue
                if "ClipFerry" in name or "clipkeep" in name.lower():
                    assert name == "拾贴 ClipFerry"
                    keys.append(subkey)
    return keys


def installed(dest, version):
    exe = dest / "clipkeep.exe"
    assert exe.is_file() and (dest / "uninstall.exe").is_file()
    info = win32api.GetFileVersionInfo(str(exe), "\\")
    ms, ls = info["ProductVersionMS"], info["ProductVersionLS"]
    assert f"{ms >> 16}.{ms & 65535}.{ls >> 16}" == version
    key, = uninstall_keys()
    return key


def capture(version, index, exe, history):
    def ready():
        if b"hook-installed" not in log.read_bytes() or not db.is_file():
            return
        matching = [p for p in psutil.process_iter(["name", "exe"])
                    if p.info["name"] == exe.name and p.info["exe"] and Path(p.info["exe"]) == exe]
        if len(matching) == 1:
            return matching[0]

    proc = wait("application startup", ready, 80)
    print("START", index, version, proc.pid)
    try:
        time.sleep(1)
        marker = f"ClipFerry C6 #{index} v{version} 保留历史"
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(marker, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        sql = "SELECT id,content,created_at,updated_at FROM clips WHERE delete_at IS NULL AND content=?"
        row, = wait("new capture", lambda: read(sql, marker))
        assert row[0] not in {old[0] for old in history}
        history.append(row)
        for item in history:
            assert read(sql, item[1]) == [item]
        assert read("PRAGMA user_version") == [(6,)]
        assert read("PRAGMA integrity_check") == [("ok",)]
        assert read("PRAGMA foreign_key_check") == []
        assert read("SELECT count(*) FROM image_ocr") == [(0,)]
        print("PASS NSIS", version, "original content, IDs and timestamps for", len(history),
              "captures, schema 6, OCR table and SQLite integrity")
    finally:
        proc.terminate()
        proc.wait(10)


def run(root):
    assert not data.exists() and not uninstall_keys()
    download(root)
    data.mkdir()
    (data / "hotkey-diagnostics.enabled").write_text("enabled")
    (data / "settings.json").write_text(json.dumps(dict(hotkey="ctrl+alt+v", checkUpdateOnStart=False)))
    dest = root / "app"
    exe = dest / "clipkeep.exe"
    history = []
    for i, version in enumerate(["0.19.1", "0.19.2", "0.19.1", "0.19.2"]):
        log.unlink(missing_ok=True)
        setup = root / ("v" + version) / f"clipkeep-{version}-windows-x64-setup.exe"
        args = ["/P", "/R"] if i else ["/S", f"/D={dest}"]
        print("INSTALL", version, args)
        subprocess.run([str(setup), *args], check=True, timeout=90)
        key = installed(dest, version)
        print("PASS product version, install path and single uninstall entry", key)
        if i == 0:
            identity = key
            (dest / "autostart.pending").unlink(missing_ok=True)
            initial = subprocess.Popen([str(exe), "--minimized"])
        else:
            assert key == identity
        capture(version, i, exe, history)
        if not i:
            initial.wait(timeout=10)
    print("PASS candidate installer upgrade, downgrade and re-upgrade with automatic restarts")


with tempfile.TemporaryDirectory(prefix="c6-nsis-", dir=os.environ["RUNNER_TEMP"]) as tmp:
    run(Path(tmp).resolve())
