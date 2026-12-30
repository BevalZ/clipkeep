"""Run public NSIS and portable upgrades with synthetic history on a disposable runner."""
import os
import sys

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import shutil
import tempfile
import time
import winreg

import psutil
import pywintypes
import win32api
import win32clipboard

from public_assets import check, digest, public_exe, runner_temp

tmp = runner_temp()
mode, = sys.argv[1:]
assert mode in ("installer", "portable")
portable = mode == "portable"
# SHA-256 of clipkeep.exe extracted with 7z x -so from each pinned NSIS setup.
INSTALLED = {
    "0.20.0": "ee5678aac7183be1703cfa5284c1c84d0e1aea61494b2f3d27adeaa2ae5f1edf",
    "0.21.0": "ca004962f7d02d146ec6c4ef5f0bd6d8c895f43346ace55b27e053c78fdcdef9",
}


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


def read(db, sql, *args):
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
    assert exe.is_file()
    if portable:
        assert (dest / "portable.flag").is_file()
        assert not (dest / "uninstall.exe").exists()
        check(exe, version, f"clipkeep-{version}-windows-x64-portable.exe")
    else:
        assert (dest / "uninstall.exe").is_file()
        assert digest(exe) == INSTALLED[version]
        print("PASS installed executable matches NSIS payload", INSTALLED[version])
    info = win32api.GetFileVersionInfo(str(exe), "\\")
    ms, ls = info["ProductVersionMS"], info["ProductVersionLS"]
    assert f"{ms >> 16}.{ms & 65535}.{ls >> 16}" == version
    if portable:
        return
    key, = uninstall_keys()
    return key


def capture(version, index, exe, history, data):
    db = data / "clipkeep.db"
    log = data / "hotkey-diagnostics.log"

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
        marker = f"ClipFerry {mode} #{index} v{version} 保留历史"
        def open_clipboard():
            try:
                win32clipboard.OpenClipboard()
                return True
            except pywintypes.error:
                return False
        wait("clipboard", open_clipboard, 5)
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(marker, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        sql = "SELECT id,content,created_at,updated_at FROM clips WHERE delete_at IS NULL AND content=?"
        row, = wait("new capture", lambda: read(db, sql, marker))
        assert row[0] not in {old[0] for old in history}
        history.append(row)
        for item in history:
            assert read(db, sql, item[1]) == [item]
        assert read(db, "PRAGMA user_version") == [(6,)]
        assert read(db, "PRAGMA integrity_check") == [("ok",)]
        assert read(db, "PRAGMA foreign_key_check") == []
        assert read(db, "SELECT count(*) FROM image_ocr") == [(0,)]
        assert read(db, "SELECT count(*) FROM clips WHERE delete_at IS NULL") == [(len(history),)]
        print("PASS", mode, version, "preserved content, IDs and timestamps", [h[0] for h in history],
              "schema 6, OCR table, foreign_key_check empty, integrity_check ok")
    finally:
        proc.terminate()
        proc.wait(10)


def run(root):
    dest = root / "app"
    data = dest / "data" if portable else Path(os.environ["APPDATA"]) / "com.clipkeep.clipboard"
    assert not data.exists()
    if not portable:
        assert not uninstall_keys()
    data.mkdir(parents=True)
    if portable:
        (dest / "portable.flag").touch()
    (data / "hotkey-diagnostics.enabled").write_text("enabled")
    (data / "settings.json").write_text(json.dumps(dict(hotkey="ctrl+alt+v", checkUpdateOnStart=False)))
    exe = dest / "clipkeep.exe"
    history = []
    for i, version in enumerate(["0.20.0", "0.21.0", "0.20.0", "0.21.0"]):
        (data / "hotkey-diagnostics.log").unlink(missing_ok=True)
        phase = ["initial", "upgrade", "rollback", "re-upgrade"][i]
        print("START", mode, phase, version)
        if portable:
            shutil.copyfile(public_exe(version, "portable"), exe)
            installed(dest, version)
        else:
            setup = public_exe(version, "setup")
            args = ["/P", "/R"] if i else ["/S", f"/D={dest}"]
            print("NSIS", version, args)
            subprocess.run([str(setup), *args], check=True, timeout=90)
            key = installed(dest, version)
            if not i:
                identity = key
                (dest / "autostart.pending").unlink(missing_ok=True)
            assert key == identity
            print("PASS product version, path and single uninstall entry", version, key)
        # The updater flags must restart the installed app without our help.
        manual = subprocess.Popen([str(exe), "--minimized"]) if portable or not i else None
        capture(version, i, exe, history, data)
        if manual:
            manual.wait(timeout=10)
        time.sleep(1)
    print("PASS", mode, "0.20.0 -> 0.21.0 -> 0.20.0 -> 0.21.0")


with tempfile.TemporaryDirectory(prefix="public-" + mode + "-", dir=tmp) as folder:
    run(Path(folder).resolve())
