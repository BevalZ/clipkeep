"""Run ClipFerry with no X11 socket variable. Only Weston sees the private Xvfb."""
import os
from pathlib import Path
import sqlite3
import subprocess
import time


def check_wayland(binary, data, xdo, until, stop):
    compositor = subprocess.Popen([
        "weston", "--backend=x11", "--renderer=pixman", "--socket=lin-wl",
        "--no-config", "--shell=kiosk-shell.so", "--idle-time=0",
    ])
    env = dict(os.environ, WAYLAND_DISPLAY="lin-wl", XDG_SESSION_TYPE="wayland",
               GDK_BACKEND="wayland", WEBKIT_DISABLE_DMABUF_RENDERER="1")
    del env["DISPLAY"]
    env.pop("XAUTHORITY", None)
    try:
        until(lambda: (Path(env["XDG_RUNTIME_DIR"]) / "lin-wl").is_socket(), "Weston")
        info = subprocess.check_output(["wayland-info"], env=env, timeout=3)
        assert b"wl_data_device_manager" in info
        print("probe Wayland DISPLAY absent, data control", b"data_control_manager" in info)
        app = subprocess.Popen([binary, "--minimized"], env=env)
        try:
            with sqlite3.connect(data / "clipkeep.db") as db:
                def uses():
                    return db.execute("SELECT use_count FROM clips WHERE content='external-x11'").fetchone()[0]

                before = uses()
                time.sleep(1.6)
                assert app.poll() is None, "native startup"
                window = xdo("getactivewindow").strip()
                assert b"Weston" in xdo("getwindowname", window)
                xdo("windowactivate", "--sync", window)
                xdo("mousemove", "--window", window, "340", "180")
                xdo("key", "ctrl+1")
                until(lambda: uses() == before + 1, "Wayland foreground copy")
                text = subprocess.run(["wl-paste", "--no-newline"], env=env, timeout=4,
                                      capture_output=True, check=True).stdout
                assert text == b"external-x11", "Wayland external readback"
                editor = subprocess.Popen(["/usr/bin/python3", "-c", """
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
w = Gtk.Window()
entry = Gtk.Entry()
entry.set_text("ignored-wayland")
w.add(entry)
w.show_all()
entry.grab_focus()
Gtk.main()
"""], env=env)
                try:
                    time.sleep(.6)
                    xdo("key", "ctrl+a", "ctrl+c")
                    external = subprocess.check_output(["wl-paste", "--no-newline"], env=env, timeout=3)
                    assert external == b"ignored-wayland"
                    time.sleep(.35)
                    assert not db.execute("SELECT 1 FROM clips WHERE content='ignored-wayland'").fetchone()
                finally:
                    stop(editor)
                print("PASS native Wayland, no DISPLAY, manual text, no background capture")
        finally:
            stop(app)
    finally:
        stop(compositor)
