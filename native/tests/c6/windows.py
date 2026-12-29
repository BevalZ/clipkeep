"""Exercise genuine portable releases on a disposable GitHub-hosted Windows runner."""
import os
import sys

if __name__ == "__main__" and (
    not __debug__ or sys.platform != "win32"
    or os.getenv("GITHUB_ACTIONS") != "true"
    or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
):
    raise SystemExit("Refusing to run outside an isolated GitHub-hosted Windows runner")

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import win32con
import win32gui
import win32process
from playwright.sync_api import expect, sync_playwright

from assets import download, sha
from fixtures import check_db, fixture, read_export, snapshot

OLD, NEW, LEGACY = "0.19.0", "0.19.1", "0.17.0"
SETTINGS = dict(hotkeyEnabled=False, captureImages=False, checkUpdateOnStart=False,
                keepOnBlur=True, maxStorageMb=0, retentionDays=0)


def choose_file(pid, path):
    """Address only the file-name edit and OK button in this process's dialog."""
    end = time.monotonic() + 20
    while time.monotonic() < end:
        dialogs = []

        def collect(hwnd, _):
            if (win32process.GetWindowThreadProcessId(hwnd)[1] == pid
                    and win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == "#32770"):
                dialogs.append(hwnd)
            return True

        win32gui.EnumWindows(collect, None)
        if len(dialogs) == 1:
            dialog, = dialogs
            edits = []

            def child(hwnd, _):
                if win32gui.GetClassName(hwnd) == "Edit" and win32gui.IsWindowVisible(hwnd):
                    parent = win32gui.GetParent(hwnd)
                    if win32gui.GetDlgCtrlID(parent) == 1148 or win32gui.GetDlgCtrlID(hwnd) == 1152:
                        edits.append(hwnd)
                return True

            win32gui.EnumChildWindows(dialog, child, None)
            if len(edits) == 1:
                field, = edits
                button = win32gui.GetDlgItem(dialog, win32con.IDOK)
                assert win32gui.SendMessage(field, win32con.WM_SETTEXT, 0, str(path))
                win32gui.PostMessage(button, win32con.BM_CLICK, 0, 0)
                return
        time.sleep(.1)
    raise TimeoutError(f"Expected one native file picker for {pid}, found {len(dialogs)}")


def invoke(page, command, **args):
    return page.evaluate("([cmd, args]) => window.__TAURI_INTERNALS__.invoke(cmd, args)", [command, args])


def attach(pw, proc, webview):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        assert proc.poll() is None, f"App exited early with {proc.returncode}"
        active = webview / "EBWebView" / "DevToolsActivePort"
        if active.is_file():
            lines = active.read_text(encoding="ascii").splitlines()
            if len(lines) == 2 and lines[1].startswith("/devtools/browser/"):
                break
        time.sleep(.15)
    else:
        raise TimeoutError("WebView2 did not create a debug endpoint in the test profile")
    browser = pw.chromium.connect_over_cdp(
        f"ws://127.0.0.1:{int(lines[0])}{lines[1]}", timeout=15000, no_defaults=True)
    print("WebView2", browser.version)
    while time.monotonic() < deadline:
        pages = [p for ctx in browser.contexts for p in ctx.pages
                 if p.url in ("http://tauri.localhost/", "https://tauri.localhost/")]
        if len(pages) == 1:
            page, = pages
            page.wait_for_function("!!window.__TAURI_INTERNALS__", timeout=10000)
            return page
        time.sleep(.1)
    raise TimeoutError(f"Expected a local ClipFerry page, got {[p.url for c in browser.contexts for p in c.pages]}")


@contextmanager
def launch(binary, folder):
    exe = folder / "clipkeep.exe"
    shutil.copyfile(binary, exe)
    assert sha(exe.read_bytes()) == sha(binary.read_bytes())
    assert (folder / "portable.flag").is_file()
    # Let WebView2 allocate the port, scoped to a fresh user data folder per launch.
    webview = Path(tempfile.mkdtemp(prefix="webview-", dir=folder.parent))
    env = dict(os.environ, WEBVIEW2_USER_DATA_FOLDER=str(webview),
               WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=0")
    with sync_playwright() as pw:
        proc = subprocess.Popen([str(exe)], cwd=folder, env=env)
        try:
            page = attach(pw, proc, webview)
            view = invoke(page, "get_settings")
            assert view["portableData"] and Path(view["dataDir"]).samefile(folder / "data")
            assert all(view["settings"][key] == value for key, value in SETTINGS.items())
            invoke(page, "set_capture_pause", minutes=-1)
            assert invoke(page, "get_capture_paused") == -1
            page.get_by_title("设置", exact=True).click(timeout=10000)
            expect(page.get_by_text("便携数据目录", exact=True)).to_be_visible()
            yield page, proc.pid
            page.evaluate("() => { setTimeout(() => window.__TAURI_INTERNALS__.invoke('tray_menu_action', {action:'quit'}), 50) }")
            assert proc.wait(timeout=20) == 0
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
            # Edge subprocesses can hold the profile open briefly after app exit.
            for attempt in range(50):
                try:
                    shutil.rmtree(webview)
                    break
                except PermissionError:
                    if attempt == 49:
                        raise
                    time.sleep(.2)


def select(page, pid, button, path):
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(choose_file, pid, path)
        page.get_by_role("button", name=button, exact=True).click(timeout=10000)
        task.result()


def import_backup(page, pid, file, ocr, duplicates):
    before = sha(file.read_bytes())
    select(page, pid, "选择备份", file)
    dialog = page.get_by_role("dialog", name="备份导入预览")
    expect(dialog).to_contain_text("260 条记录，130 张图片，1 个分组", timeout=15000)
    expect(dialog).to_contain_text(f"其中 {duplicates} 条已存在")
    if ocr:
        expect(dialog).to_contain_text("其中 65 张图片带有可搜索的文字")
        expect(dialog).to_contain_text("已有图片文字优先保留")
    else:
        expect(dialog).not_to_contain_text("带有可搜索的文字")
    print("PREVIEW", dialog.inner_text().replace("\n", " "))
    dialog.get_by_text("确认合并导入").click()
    expect(dialog).to_have_count(0, timeout=15000)
    expect(page.locator(".settings .banner.notice")).to_contain_text("已导入 260 条")
    assert sha(file.read_bytes()) == before


def profile(root, label):
    folder = root / label
    (folder / "data").mkdir(parents=True)
    (folder / "portable.flag").touch()
    (folder / "data/settings.json").write_text(json.dumps(SETTINGS), encoding="utf-8")
    return folder


def run(root):
    bins = download(root)
    data = fixture()
    seed = root / "seed.ckbak"
    seed.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    initial = root / "baseline.ckbak"

    def step(version, folder, label, expected, source=None, *, edit=None, duplicates=0,
             repeat=False, first=False):
        print("STEP", label, version, folder.name)
        out = root / (label + ".ckbak")
        assert not out.exists()
        count = sum("ocrText" in c["meta"] for c in expected["clips"])
        with launch(bins[version], folder) as (page, pid):
            if version != LEGACY:
                expect(page.get_by_text("导出备份", exact=True).locator("..")).to_contain_text(
                    "图片文字会写入明文 .ckbak")
            if source:
                import_backup(page, pid, source, count, duplicates)
                if repeat:
                    import_backup(page, pid, source, count, 260)
            if edit:
                index, note = edit
                invoke(page, "set_details", id=index, note=note, template=False)
                expected["clips"][index - 1]["meta"]["note"] = note
            if version != LEGACY:
                for query, total in (("/ocr 车票", count), ("/ocr 车票 -退票", 52 if count else 0)):
                    hits = invoke(page, "list_clips", scope="all", groupId=None, query=query,
                                  offset=0, limit=100, request=None)
                    assert len(hits) == total
            select(page, pid, "导出", out)
            expect(page.locator(".settings .banner.notice")).to_contain_text("已导出 260 条", timeout=15000)
        read_export(out, expected, first=first)
        check_db(folder, expected)
        return out

    shared = profile(root, "shared")
    with snapshot(shared):
        step(OLD, shared, "baseline", data, seed, first=True)
        original = sha(initial.read_bytes())
        with snapshot(shared):
            upgraded = deepcopy(data)
            step(NEW, shared, "upgrade", upgraded, edit=(1, "升级后保留 Δ"))
            with snapshot(shared):
                rolled = deepcopy(upgraded)
                step(OLD, shared, "rollback", rolled, edit=(3, "回滚后保留 🚢"))
                step(NEW, shared, "reupgrade", rolled)
            check_db(shared, upgraded)
        check_db(shared, data)
        step(OLD, shared, "restored", data)

    def restore(version, label, source, expected):
        dest = profile(root, label)
        with snapshot(dest):
            return step(version, dest, label, expected, source, repeat=True)

    current = restore(NEW, "current", initial, data)
    previous = restore(OLD, "previous", current, data)
    restore(NEW, "returned", previous, data)
    without = deepcopy(data)
    for clip in without["clips"]:
        clip["meta"].pop("ocrText", None)
    print("WARNING v0.17.0 ignores meta.ocrText. Keep the original backup before re-export.")
    lost = restore(LEGACY, "legacy", current, without)
    dest = profile(root, "repair")
    with snapshot(dest):
        step(NEW, dest, "loss-confirmed", without, lost)
        step(NEW, dest, "recovered", data, current, duplicates=260)
    assert sha(initial.read_bytes()) == original
    print("PASS version round trips, backup round trips, legacy loss 65 -> 0 and recovery 0 -> 65")


if __name__ == "__main__":
    for name in ("APPDATA", "LOCALAPPDATA"):
        if (Path(os.environ[name]) / "com.clipkeep.clipboard").exists():
            raise SystemExit("Refusing to touch a pre-existing application profile")
    with tempfile.TemporaryDirectory(prefix="clipferry-c6-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        run(Path(tmp).resolve())
