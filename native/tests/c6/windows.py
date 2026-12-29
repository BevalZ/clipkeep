"""Exercise genuine portable releases on a disposable GitHub-hosted Windows runner."""
import os
import sys

if __name__ == "__main__" and (
    not __debug__ or sys.platform != "win32"
    or os.getenv("GITHUB_ACTIONS") != "true"
    or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
):
    raise SystemExit("Refusing to run outside an isolated GitHub-hosted Windows runner")

from contextlib import contextmanager
from copy import deepcopy
import ctypes
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import win32con
import win32gui
import win32process
from comtypes import COMError
from comtypes.client import CreateObject, GetModule

from assets import download, sha
from fixtures import check_db, fixture, read_export, snapshot

OLD, NEW, LEGACY = "0.19.1", "0.19.2", "0.17.0"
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
            controls = []

            def child(hwnd, _):
                if win32gui.GetClassName(hwnd) == "Edit" and win32gui.IsWindowVisible(hwnd):
                    parent = win32gui.GetParent(hwnd)
                    child_id = ctypes.windll.user32.GetDlgCtrlID(hwnd)
                    parent_id = ctypes.windll.user32.GetDlgCtrlID(parent)
                    controls.append((child_id, parent_id, win32gui.GetClassName(parent)))
                    # Save As can use different control IDs. Identify the prefilled backup name.
                    buf = ctypes.create_unicode_buffer(256)
                    win32gui.SendMessage(hwnd, win32con.WM_GETTEXT, len(buf), ctypes.addressof(buf))
                    if (parent_id == 1148 or child_id == 1152
                            or buf.value.startswith("clipferry-backup-")):
                        edits.append(hwnd)
                return True

            win32gui.EnumChildWindows(dialog, child, None)
            if len(edits) == 1:
                field, = edits
                button = win32gui.GetDlgItem(dialog, win32con.IDOK)
                time.sleep(.3)
                win32gui.SendMessage(field, win32con.EM_SETSEL, 0, -1)
                win32gui.SendMessage(field, win32con.EM_REPLACESEL, 1, str(path))
                time.sleep(.25)
                print("PICK", path.name)
                win32gui.PostMessage(button, win32con.BM_CLICK, 0, 0)
                return
        time.sleep(.1)
    if len(dialogs) == 1:
        print("File picker controls", controls)
    raise TimeoutError(f"Expected one native file picker for {pid}, found {len(dialogs)}")


ctypes.windll.user32.GetDlgCtrlID.argtypes = [ctypes.c_void_p]
ctypes.windll.user32.SetProcessDPIAware()
uia = GetModule("UIAutomationCore.dll")
client = CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)


def wait(label, check, timeout=20):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                return result
        except COMError as exc:
            last = exc
        time.sleep(.15)
    raise TimeoutError(label) from last


class Panel:
    def __init__(self, proc):
        self.proc = proc

        def window():
            assert proc.poll() is None, f"App exited early with {proc.returncode}"
            hwnd = win32gui.GetForegroundWindow()
            if hwnd and win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid:
                return client.ElementFromHandle(hwnd)

        self.root = wait("Expected the test application in the foreground", window, 30)

    def button(self, name):
        condition = client.CreateAndCondition(
            client.CreatePropertyCondition(uia.UIA_ControlTypePropertyId, uia.UIA_ButtonControlTypeId),
            client.CreatePropertyCondition(uia.UIA_NamePropertyId, name))
        return self.root.FindFirst(uia.TreeScope_Descendants, condition)

    def click(self, name):
        def enabled():
            button = self.button(name)
            return button if button and button.CurrentIsEnabled else None
        button = wait(name, enabled)
        assert self.proc.poll() is None
        print("CLICK", name)
        if name in ("暂停记录", "暂停至手动恢复", "设置"):
            # WebView2 can expose ExpandCollapse instead of Invoke for the pause menu.
            rect = button.CurrentBoundingRectangle
            assert not button.CurrentIsOffscreen
            user = ctypes.windll.user32
            assert user.SetCursorPos((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
            time.sleep(.2)
            assert win32process.GetWindowThreadProcessId(win32gui.GetForegroundWindow())[1] == self.proc.pid
            user.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            user.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        else:
            button.GetCurrentPattern(uia.UIA_InvokePatternId).QueryInterface(
                uia.IUIAutomationInvokePattern).Invoke()

    def text(self):
        items = self.root.FindAll(uia.TreeScope_Descendants, client.CreateTrueCondition())
        return " ".join(items.GetElement(i).CurrentName or "" for i in range(items.Length))

    def expect(self, text):
        def match():
            current = self.text()
            return current if text in current else None
        return wait(text, match)

    def select(self, button, path):
        self.click(button)
        choose_file(self.proc.pid, path)


@contextmanager
def launch(binary, folder):
    exe = folder / "clipkeep.exe"
    shutil.copyfile(binary, exe)
    assert sha(exe.read_bytes()) == sha(binary.read_bytes())
    assert (folder / "portable.flag").is_file()
    webview = Path(tempfile.mkdtemp(prefix="webview-", dir=folder.parent))
    env = dict(os.environ, WEBVIEW2_USER_DATA_FOLDER=str(webview))
    proc = subprocess.Popen([str(exe)], cwd=folder, env=env)
    try:
        panel = Panel(proc)
        wait("settings ready", lambda: panel.button("设置"))
        time.sleep(.7)
        panel.click("暂停记录")
        panel.click("暂停至手动恢复")
        wait("capture paused", lambda: panel.button("调整暂停时间"))
        panel.click("设置")
        panel.expect("便携数据目录")
        panel.expect(str(folder / "data"))
        yield panel
    except Exception:
        if "panel" in locals() and proc.poll() is None:
            try:
                print("Controls", [name for name in panel.text().split() if name in (
                    "设置", "暂停记录", "调整暂停时间", "暂停至手动恢复", "便携数据目录",
                    "选择备份", "确认合并导入", "导出", "导入预览已过期，请重新选择备份")])
            except COMError:
                pass
        raise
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
    settings = json.loads((folder / "data/settings.json").read_bytes())
    assert all(settings[key] == value for key, value in SETTINGS.items())


def import_backup(panel, file, ocr, duplicates, *, single=False):
    before = sha(file.read_bytes())
    panel.select("选择备份", file)
    records, images = (1, 0) if single else (260, 130)
    panel.expect(f"{records} 条记录，{images} 张图片，1 个分组")
    preview = panel.expect(f"其中 {duplicates} 条已存在")
    if ocr:
        assert "其中 65 张图片带有可搜索的文字" in preview
        assert "已有图片文字优先保留" in preview
    else:
        assert "带有可搜索的文字" not in preview
    if "请保留原始备份。" in preview:
        assert ("这份备份不含已保存的图片文字。" in preview) == bool(images and not ocr)
        if images and not ocr:
            assert "请选择含有这些文字的原始备份" in preview
            print("PASS missing OCR warning and original backup guidance")
    print("PREVIEW", records, "images", images, "OCR", ocr, "duplicates", duplicates)
    panel.click("确认合并导入")
    wait("import complete", lambda: not panel.button("确认合并导入"))
    panel.expect(f"已导入 {records} 条")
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
        with launch(bins[version], folder) as panel:
            if version != LEGACY:
                panel.expect("图片文字会写入明文 .ckbak")
            if version == NEW:
                panel.expect("请保留原始备份。")
                panel.expect("用 v0.17.0 导入再导出会丢失已保存的图片文字")
            if source:
                import_backup(panel, source, count, duplicates)
                if repeat:
                    import_backup(panel, source, count, 260)
                    if version == NEW:
                        # Duplicate images must never overwrite an existing local correction.
                        changed = deepcopy(expected)
                        changed["clips"][1]["meta"]["ocrText"] = "冲突文字"
                        conflict = root / f"{label}-conflict.ckbak"
                        conflict.write_text(json.dumps(changed), encoding="utf-8")
                        import_backup(panel, conflict, count, 260)
            if edit:
                extra = dict(expected["clips"][0], text=edit)
                addition = root / f"{label}-extra.ckbak"
                addition.write_text(json.dumps(dict(expected, clips=[extra])), encoding="utf-8")
                import_backup(panel, addition, 0, 0, single=True)
                expected["clips"].append(extra)
            panel.select("导出", out)
            prefix = f"已导出 {len(expected['clips'])} 条到 "
            panel.expect(prefix + str(out))
            assert out.is_file()
        read_export(out, expected, first=first)
        check_db(folder, expected)
        return out

    shared = profile(root, "shared")
    with snapshot(shared):
        step(OLD, shared, "baseline", data, seed, first=True)
        original = sha(initial.read_bytes())
        with snapshot(shared):
            upgraded = deepcopy(data)
            step(NEW, shared, "upgrade", upgraded, edit="升级后保留 Δ")
            with snapshot(shared):
                rolled = deepcopy(upgraded)
                step(OLD, shared, "rollback", rolled, edit="回滚后保留 🚢")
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
