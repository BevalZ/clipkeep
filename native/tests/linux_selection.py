"""External selection owners and two editor windows on the private X server."""
import ctypes as c
import sqlite3
import subprocess
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk


def pump(seconds=.25):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while GLib.MainContext.default().iteration(False):
            pass
        time.sleep(.01)


def protected(clipboard):
    # GtkClipboard.set_with_data is not introspectable. Offer a genuine UTF8_STRING
    # next to the password manager hint, and count any requests for its body.
    class Target(c.Structure):
        _fields_ = [("target", c.c_char_p), ("flags", c.c_uint), ("info", c.c_uint)]

    gtk = c.CDLL("libgtk-3.so.0")
    requests = []
    get = c.CFUNCTYPE(None, c.c_void_p, c.c_void_p, c.c_uint, c.c_void_p)
    clear = c.CFUNCTYPE(None, c.c_void_p, c.c_void_p)
    getter = get(lambda _cb, _selection, info, _data: requests.append(info))
    release = clear(lambda *_: None)
    targets = (Target * 2)(Target(b"UTF8_STRING", 0, 1), Target(b"x-kde-passwordManagerHint", 0, 2))
    gtk.gtk_clipboard_set_with_data.argtypes = [c.c_void_p, c.POINTER(Target), c.c_uint, get, clear, c.c_void_p]
    assert gtk.gtk_clipboard_set_with_data(hash(clipboard), targets, 2, getter, release, None)
    pump()
    clipboard.clear()
    assert not requests, "protected content requested"


def check_selection(data, tray, xdo, visible, until):
    editors = [Gtk.Window(title=f"LIN editor {i}") for i in range(2)]
    for editor in editors:
        editor.add(Gtk.Entry())
        editor.show_all()
    pump()
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    with sqlite3.connect(data / "clipkeep.db") as db:
        def count():
            return db.execute("SELECT count(*) FROM clips").fetchone()[0]

        before = count()
        subprocess.run(["xclip", "-selection", "primary", "-in"], input=b"primary-only", check=True)
        pump()
        protected(clipboard)
        tray.click("暂停 / 恢复记录")
        pump()
        clipboard.set_text("paused-example", -1)
        pump()
        tray.click("暂停 / 恢复记录")
        pump()
        assert count() == before, "PRIMARY, protected or paused data stored"
        print("PASS PRIMARY, protected, pause")
        image = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 12, 8)
        image.fill(0x305090ff)
        clipboard.set_image(image)
        pump(.45)
        until(lambda: count() == before + 1, "image capture")
        editors[0].present()
        pump()
        tray.click("打开拾贴")
        until(visible, "open image list")
        pump(.35)
        # Keep servicing the external GTK owner while the app changes selection.
        assert b"ClipFerry" in xdo("getwindowfocus", "getwindowname"), "tray focus"
        xdo("key", "Home", "ctrl+1")
        pump(.5)
        until(lambda: not visible(), "copy image")
        editors[1].present()
        pump()
        copied = clipboard.wait_for_image()
        assert copied and copied.get_pixels() == image.get_pixels()
        assert db.execute("SELECT use_count FROM clips WHERE kind='image'").fetchall() == [(2,)]
        assert not any(editor.get_child().get_text() for editor in editors)
        print("PASS PNG round trip, two editors unchanged")
    for editor in editors:
        editor.destroy()
