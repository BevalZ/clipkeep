"""One real-window round trip on the private display created by linux-smoke.sh."""
import json
import os
import sqlite3
from pathlib import Path
import subprocess
import sys
import time


def until(probe, label, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if probe():
            return
        time.sleep(.07)
    raise AssertionError(label)


def xdo(*args):
    return subprocess.run(["xdotool", *args], timeout=2, check=True, capture_output=True).stdout


def visible():
    return subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "ClipFerry"],
                          stdout=subprocess.DEVNULL, timeout=2).returncode == 0


def stop(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=3)


def main(binary, mode):
    root = Path.home()
    assert os.environ["XDG_RUNTIME_DIR"] == str(root / "run")
    assert os.environ["XDG_DATA_HOME"] == str(root / "data")
    assert os.environ["GDK_BACKEND"] == "x11" and not os.getenv("WAYLAND_DISPLAY")
    assert mode in ("default", "software", "wayland")
    if mode != "default":
        os.environ.update(LIBGL_ALWAYS_SOFTWARE="1", WEBKIT_DISABLE_DMABUF_RENDERER="1")
    data = root / "data/com.clipkeep.clipboard"
    data.mkdir(parents=True)
    (data / "settings.json").write_text(json.dumps({"checkUpdateOnStart": False, "linuxLocalCapture": True}))
    wm = subprocess.Popen(["xfwm4", "--compositor=off"])
    try:
        until(lambda: b"window id" in subprocess.check_output(
            ["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"]), "window manager")
        if mode == "software":
            from linux_tray import Tray
            tray = Tray()
            until(tray.pump, "watcher")
        app = subprocess.Popen([binary])
        try:
            until(visible, "first show", 10)
            if mode == "software":
                until(tray.ready, "StatusNotifier registration")
            window = xdo("search", "--onlyvisible", "--name", "ClipFerry").splitlines()[0]
            until(lambda: xdo("getwindowfocus").strip() == window, "first focus")
            renderer = subprocess.check_output(["glxinfo", "-B"]).decode().split("OpenGL renderer string: ")[-1]
            print(f"probe X11 {mode} renderer={renderer.splitlines()[0]}")
            time.sleep(.6)
            xdo("key", "ctrl+f")
            xdo("type", "--delay", "15", "linprobe")
            xdo("key", "ctrl+a", "ctrl+c")
            until(lambda: subprocess.run(["xclip", "-selection", "clipboard", "-out"],
                                         timeout=2, capture_output=True).stdout == b"linprobe",
                  "focused search field")
            xdo("key", "ctrl+a", "BackSpace", "Escape")
            until(lambda: not visible(), "hide")
            time.sleep(.25)
            subprocess.run(["xclip", "-selection", "clipboard", "-in"], input=b"external-x11", check=True)
            with sqlite3.connect(data / "clipkeep.db") as db:
                until(lambda: db.execute(
                    "SELECT COUNT(*) FROM clips WHERE content='external-x11'").fetchone()[0] == 1,
                      "CLIPBOARD monitor")
            if mode == "wayland":
                stop(app)
                from linux_wayland import check_wayland
                check_wayland(binary, data, xdo, until, stop)
                return
            xdo("key", "ctrl+shift+v")
            until(visible, "reopen by global shortcut")
            assert app.poll() is None
            time.sleep(.3)
            xdo("key", "Return")
            until(lambda: not visible(), "copy and hide")
            until(lambda: subprocess.run(["xclip", "-selection", "clipboard", "-out"],
                                         timeout=2, capture_output=True).stdout == b"external-x11",
                  "copy from history")
            time.sleep(.25)
            with sqlite3.connect(data / "clipkeep.db") as db:
                until(lambda: db.execute("SELECT use_count FROM clips WHERE content='external-x11'").fetchall() == [(2,)],
                      "one use and no text echo")
            print("PASS text round trip without duplicate or deletion")
            if mode == "software":
                tray.read_menu()
                from linux_selection import check_selection
                check_selection(data, tray, xdo, visible, until)
                tray.click("打开拾贴")
                until(visible, "show via D-Bus menu")
                tray.click("退出拾贴")
                assert app.wait(timeout=4) == 0
                print("PASS native menu show quit")
            else:
                subprocess.run([binary], timeout=5, check=True)
                until(visible, "reopen via launcher without tray")
                print("PASS no-host launcher")
            print(f"PASS X11 xfwm4 {mode}: open search hide hotkey")
        finally:
            stop(app)
    finally:
        stop(wm)


if __name__ == "__main__":
    main(*sys.argv[1:])
