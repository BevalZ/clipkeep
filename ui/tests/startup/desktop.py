"""Run exported builds on a disposable X11 desktop with a separate input window."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time

import psutil

CAPTURE = "ClipFerry hidden capture test"


def editor():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk, GLib
    win = Gtk.Window(title="P2 editor")
    entry = Gtk.Entry()
    win.add(entry)
    blurs = 0

    def blur(*_):
        nonlocal blurs
        blurs += 1

    entry.connect("focus-out-event", blur)
    win.show_all()
    entry.grab_focus()

    def check(*_):
        line = sys.stdin.readline()
        if not line:
            Gtk.main_quit()
            return False
        if line.strip() == "copy":
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(CAPTURE, -1)
        if line.strip() == "blurs":
            print(blurs, flush=True)
        else:
            print("focus" if entry.has_focus() else "blur", flush=True)
        return True

    GLib.io_add_watch(sys.stdin, GLib.IO_IN, check)
    Gtk.main()


def xdo(*args):
    return subprocess.check_output(["xdotool", *args], timeout=10, text=True).strip()


def wait_focus(editor):
    target, process = editor
    for _ in range(100):
        try:
            if xdo("getactivewindow") == target:
                process.stdin.write("check\n")
                process.stdin.flush()
                if process.stdout.readline().strip() == "focus":
                    return
        except subprocess.CalledProcessError:
            pass
        time.sleep(.02)
    raise AssertionError(f"Original editor did not regain focus: {target}")


def monitor(proc, samples, stop, children):
    root = psutil.Process(proc.pid)
    # Reading smaps_rollup serially for 100+ cached WebKit workers takes
    # longer than a sampling period. Snapshot RSS first, then read USS in parallel.
    with ThreadPoolExecutor(max_workers=8) as pool:
        while not stop.is_set():
            tick = time.monotonic()
            try:
                tree = [root] + root.children(recursive=True)
                children.update(tree[1:])
                rss = [p.memory_info().rss / 2**20 for p in tree]
                stamp = time.time()
                uss = list(pool.map(lambda p: p.memory_full_info().uss / 2**20, tree))
                samples.append([stamp, len(tree), rss[0], sum(rss[1:]), sum(rss),
                                uss[0], sum(uss[1:]), sum(uss)])
            except psutil.NoSuchProcess:
                if proc.poll() is not None:
                    return
            stop.wait(max(0, tick + .05 - time.monotonic()))


def segment(samples, start, end):
    rows = [s for s in samples if start <= s[0] < end]
    if len(rows) < 5:
        raise AssertionError(f"Only {len(rows)} samples")
    return [statistics.median(col) for col in zip(*rows)][1:]


def events(stream, messages):
    for line in stream:
        if line.startswith("P2 "):
            _, label, value = line.split(" ", 2)
            if label == "show":
                # Tao maps the initially unfocused window before accepting focus.
                # Simulate a desktop activation once, never on hotkey or hide.
                window = xdo("search", "--sync", "--onlyvisible", "--name", "ClipFerry").splitlines()[0]
                time.sleep(.08)
                xdo("windowactivate", window)
            messages.put((label, json.loads(value)))
    messages.put(("exit", None))


def secondary_launch(folder, target, env):
    # A hidden primary must still capture, and a secondary invocation should
    # only show the primary. In particular it must not initialize its own DB.
    editor = target[1]
    editor.stdin.write("copy\n")
    editor.stdin.flush()
    assert editor.stdout.readline().strip() == "focus"
    db = sqlite3.connect((folder / "data/clipkeep.db").as_uri() + "?mode=ro", uri=True)
    try:
        for _ in range(100):
            if db.execute("SELECT content FROM clips WHERE id > 100000").fetchall() == [(CAPTURE,)]:
                break
            time.sleep(.05)
        else:
            raise AssertionError("Hidden primary did not capture the synthetic clipboard")
    finally:
        db.close()
    wait_focus(target)
    with tempfile.TemporaryDirectory(dir=folder) as other:
        second = Path(other)
        shutil.copy2(folder / "clipkeep", second)
        (second / "portable.flag").touch()
        result = subprocess.run([second / "clipkeep"], env=env, timeout=15, check=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        assert b"P2 " not in result.stdout and not (second / "data").exists(), result.stdout


def minimized_launch(folder, target):
    """No initial activation helper. Even a transient editor blur fails this check."""
    editor = target[1]

    def blur_count():
        wait_focus(target)
        editor.stdin.write("blurs\n")
        editor.stdin.flush()
        return int(editor.stdout.readline())

    before = blur_count()
    proc = subprocess.Popen([folder / "clipkeep", "--minimized"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, env=dict(os.environ, P2_SCENE="guard"))
    try:
        time.sleep(3)
        output, _ = proc.communicate("windows\nexit\n", timeout=15)
        assert proc.returncode == 0 and "P2 windows 1" in output and "P2 expiry " in output, output
        assert not any("P2 " + name + " " in output for name in ("show", "read", "ready", "failed")), output
        assert before == blur_count(), "A minimized startup took focus"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def guard(work, build, target):
    # Only mutate the extra disposable copy. Never mix this sample with timings.
    with tempfile.TemporaryDirectory(dir=work) as scratch:
        folder = Path(scratch)
        for name in ("clipkeep", "revision", "portable.flag"):
            shutil.copy2(work / build / name, folder)
        data = folder / "data"
        shutil.copytree(work / "seed", data)
        db = sqlite3.connect(data / "clipkeep.db")
        try:
            name, = db.execute("SELECT content FROM clips WHERE id=11 AND kind='image'").fetchone()
            db.execute("UPDATE clips SET delete_at=? WHERE id=11", (int(time.time()*1000) + 600000,))
            db.commit()
        finally:
            db.close()
        protected = [data / kind / name[:2] / name for kind in ("images", "thumbs")]
        orphans = [p.with_name("f"*64 + ".png") for p in protected]
        for p in orphans:
            with p.open("xb") as f:
                f.write(b"orphan")
        result = run(folder, target, "guard", "classic", 1)
        assert all(p.is_file() for p in protected) and not any(p.exists() for p in orphans)
        minimized_launch(folder, target)
        return result


def run(folder, target, scene, material, cycles, shared=None):
    settings = {"theme": "light", "material": material, "panelOpacity": 88,
                "checkUpdateOnStart": False, "density": "standard"}
    portable = shared or folder
    exe = folder / "clipkeep"
    assert (portable / "portable.flag").exists() and (folder / "revision").is_file()
    if shared and shared != folder:
        # Keep one real data directory and WAL. Link only the executable.
        linked = shared / ("clipkeep-" + folder.name)
        if not linked.exists():
            linked.hardlink_to(exe)
        assert not linked.is_symlink() and linked.samefile(exe)
        exe = linked
    (portable / "data/settings.json").write_text(json.dumps(settings))
    samples, children, messages = [], set(), queue.Queue()
    result = {"revision": (folder / "revision").read_text().strip(), "material": material,
              "scene": scene, "native": {}, "native_reads": [], "db_reads": [],
              "samples": samples, "hidden": [], "ready": []}
    if shared:
        database = portable / "data/clipkeep.db"
        identity = database.stat()
        result["shared_db"] = f"{identity.st_dev}:{identity.st_ino}"
    stop = threading.Event()
    wait_focus(target)
    # Do not use a different material's cached appearance during a warm start.
    env = dict(os.environ, P2_SCENE=scene, XDG_DATA_HOME=str(Path.home() / (folder.name + "-" + material)))
    start = time.time()
    proc = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, env=env)
    watcher = threading.Thread(target=monitor, args=(proc, samples, stop, children))
    watcher.start()
    threading.Thread(target=events, args=(proc.stdout, messages), daemon=True).start()

    def send(cmd):
        proc.stdin.write(cmd + "\n")
        proc.stdin.flush()

    def expect(name):
        while True:
            label, data = messages.get(timeout=30)
            if label == name:
                return data
            if label == "read":
                result["native_reads"].append(data)
            elif label == "db":
                result["db_reads"].append(data)
            elif isinstance(data, (float, int)) and label not in ("menu", "windows"):
                result["native"][label] = data
            else:
                raise AssertionError((name, label, data, result["native"]))

    try:
        for i in range(cycles + 1):
            if i and scene == "guard":
                secondary_launch(folder, target, env)
            elif i:
                start = time.time()
                xdo("key", "--delay", "2", "ctrl+shift+v")
            event = expect("ready")
            data = event["data"]
            expected_windows = 1 if not i or scene != "tray" else window_count
            assert data["shows"] == i+1 and event["windows"] == expected_windows, event
            assert (data["width"], data["height"], data["listeners"]) == (400, 600, 12), event
            assert data["dpr"] == 1 and (not i or data["material"] == material), event
            data["elapsed"] = (event["stamp"] / 1e6 - start) * 1000
            result["ready"].append(data)
            if i and scene == "full":
                result["results"] = expect("results")["data"]
            hidden = expect("hidden")
            state = hidden["data"]
            assert not (state["preview"] or state["rows"] or state["nodes"]), hidden
            assert state["listeners"] == 12 and hidden["windows"] == expected_windows, hidden
            window_count = hidden["windows"]
            mark = hidden["stamp"] / 1e6
            wait_focus(target)
            if scene == "tray":
                tray_start = time.time()
                send("tray")
                tray = expect("trayReady")
                data["tray_ms"] = (tray["stamp"] / 1e6 - tray_start) * 1000
                assert tray["windows"] == 2 and tray["data"]["listeners"] == 5, tray
                expect("menu")
                time.sleep(.08)
                assert xdo("getactivewindow") != target[0]
                xdo("key", "Escape")
                wait_focus(target)
                mark = time.time()
                time.sleep(.08)
                send("windows")
                window_count = expect("windows")
                assert window_count in (1, 2)
                if window_count == 2:
                    assert subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "ClipFerry"]).returncode == 1
                    state["listeners"] += tray["data"]["listeners"]
            if (scene == "full" and i) or (scene not in ("full", "quick", "guard") and i % 10 == 0):
                time.sleep(max(0, mark + 10.1 - time.time()))
                wait_focus(target)
                result["hidden"].append(dict(cycle=i, stamp=mark, windows=window_count, **state,
                                             early=segment(samples, mark+2, mark+3),
                                             late=segment(samples, mark+9, mark+10)))
                if cycles > 1:
                    print(scene, folder.name, i, result["hidden"][-1]["late"])
            else:
                time.sleep(.08)
        assert len(result["ready"]) == cycles + 1
        result["peak"] = max(row[4] for row in samples)
        result["peak_uss"] = max(row[7] for row in samples)
    finally:
        stop.set()
        watcher.join()
        if proc.poll() is None:
            send("exit")
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
        assert proc.returncode == 0, proc.returncode
        _, alive = psutil.wait_procs(list(children), timeout=3)
        assert not [p for p in alive if p.status() != psutil.STATUS_ZOMBIE], alive
    wait_focus(target)
    if shared:
        assert os.path.samestat(identity, database.stat())
    return result


def main():
    if os.getenv("P2_ISOLATED") != "1":
        sys.exit("Run via desktop.sh to isolate synthetic input")
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("out")
    parser.add_argument("builds", nargs="+")
    parser.add_argument("--scenes", nargs="+", default=["quick"],
                        choices=("quick", "full", "text", "image", "ocr", "settings", "tray", "guard"))
    parser.add_argument("--rounds", type=int, default=0)
    parser.add_argument("--start-run", type=int, default=0,
                        help="first round to collect after an interruption (use a new output directory)")
    parser.add_argument("--cycles", type=int, default=100)
    parser.add_argument("--shared-data", metavar="BUILD",
                        help="run full comparisons beside one build's portable database on the same filesystem")
    args = parser.parse_args()
    if not 0 <= args.start_run <= args.rounds:
        parser.error("start-run must be between zero and rounds")
    args.work = args.work.resolve()
    if args.shared_data is not None and (args.scenes != ["full"] or not args.shared_data.isalnum()
                                         or args.shared_data not in args.builds):
        parser.error("--shared-data requires a listed build and --scenes full")
    shared = args.work / args.shared_data if args.shared_data else None
    dest = args.work / args.out
    dest.mkdir()
    wm = subprocess.Popen(["xfwm4", "--compositor=off"])
    time.sleep(.6)
    edit = subprocess.Popen([sys.executable, "-B", __file__, "--editor"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        time.sleep(.5)
        target = xdo("search", "--sync", "--onlyvisible", "--name", "^P2 editor$").splitlines()[0]
        xdo("windowactivate", "--sync", target)
        for scene in args.scenes:
            cycles = 1 if scene in ("quick", "full") else args.cycles
            for n in range(args.start_run, args.rounds + 1):
                for variant in (args.builds if n % 2 else args.builds[::-1]):
                    build, _, theme = variant.partition("-")
                    assert build.isalnum() and theme in ("", "classic", "mist", "pure")
                    if scene == "guard":
                        data = guard(args.work, build, (target, edit))
                    else:
                        data = run(args.work / build, (target, edit), scene, theme or "classic", cycles, shared)
                    path = dest / f"{scene}_{n:02}_{variant}.json"
                    path.write_text(json.dumps(data, ensure_ascii=False))
                    if scene == "guard":
                        print(path.name, "PASS: capture, secondary launch, cleanup and minimized focus")
                        continue
                    print(path.name, data["native"], data["ready"][0],
                          "wake", data["ready"][1]["elapsed"], "peak", data["peak"])
    finally:
        for process in (edit, wm):
            process.terminate()
            process.wait(timeout=5)


if __name__ == "__main__":
    if sys.argv[1:] == ["--editor"]:
        editor()
    else:
        main()
