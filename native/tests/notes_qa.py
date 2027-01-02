"""Run only on the isolated Windows QA desktop. All screenshots use synthetic content."""
import ctypes as c
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

import psutil
import win32api
import win32gui
from comtypes import COMError
from comtypes.client import GetModule, CreateObject
from PIL import ImageGrab

from focus_regression import Probe
from public_assets import runner_temp, public_exe, check, digest, INSTALLED

mode, fixture = sys.argv[1:]
assert mode in ('installer', 'portable', 'clean', 'updater')
portable = mode in ('portable', 'clean')
root = runner_temp() / 'notes-check'
downloads = root / 'downloads'
downloads.mkdir(parents=True)
dest = root / 'app'
exe = dest / 'clipkeep.exe'
data = dest / 'data' if portable else Path(os.environ['APPDATA']) / 'com.clipkeep.clipboard'
db = data / 'clipkeep.db'
log = data / 'hotkey-diagnostics.log'
assert not data.exists() and not dest.exists()
data.mkdir(parents=True)
if portable:
    (dest / 'portable.flag').touch()
(data / 'hotkey-diagnostics.enabled').write_text('enabled')
(data / 'settings.json').write_text(json.dumps(dict(hotkey="ctrl+alt+v", checkUpdateOnStart=False, confirmDelete=mode != "portable")))
uia = GetModule('UIAutomationCore.dll')
client = CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
user32 = c.windll.user32
user32.SetProcessDPIAware()
user32.GetForegroundWindow.restype = c.c_void_p
marker = 'ClipFerry 更新说明测试'
old, new = '0.23.0', '0.24.0'


def wait(label, fn, timeout=18):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            value = fn()
            if value:
                return value
        except (COMError, sqlite3.OperationalError, OSError, psutil.NoSuchProcess) as err:
            last = err
        time.sleep(.15)
    raise AssertionError((label, last))


def history():
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as con:
        assert con.execute('PRAGMA user_version').fetchone() == (6,)
        assert con.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        return con.execute('SELECT id,content,created_at,updated_at FROM clips WHERE delete_at IS NULL').fetchall()


def active():
    return keys.call('foreground-process') == app.pid


def desktop():
    assert active()
    return client.ElementFromHandle(user32.GetForegroundWindow())


def find(name=None, kind=50000, focus=False):
    cond = client.CreatePropertyCondition(30003, kind)
    for prop, value in [(30005, name), (30008, True if focus else None)]:
        if value is not None:
            cond = client.CreateAndCondition(cond, client.CreatePropertyCondition(prop, value))
    return desktop().FindFirst(4, cond)


def screenshot(label):
    hwnd = user32.GetForegroundWindow()
    assert active()
    image = ImageGrab.grab(bbox=win32gui.GetWindowRect(hwnd), all_screens=True)
    assert active() and hwnd == user32.GetForegroundWindow()
    folder = runner_temp() / 'groups-evidence'
    folder.mkdir(exist_ok=True)
    image.save(folder / (label + '.png'))


def click(name):
    def visible():
        elem = find(name)
        return elem if elem and elem.CurrentIsEnabled and not elem.CurrentIsOffscreen else None
    rect = wait('clickable ' + name, visible).CurrentBoundingRectangle
    x, y = (rect.left + rect.right)//2, (rect.top + rect.bottom)//2
    assert active() and user32.SetCursorPos(x, y)
    time.sleep(.2)
    assert active() and user32.GetAncestor(win32gui.WindowFromPoint((x,y)), 2) == user32.GetForegroundWindow()
    user32.mouse_event(2, 0, 0, 0, 0)
    time.sleep(.07)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(.3)


def submit(method):
    assert active() and keys.call('submit', method=method)
    time.sleep(.3)


def search():
    if running_version in (old, new):
        wait('search combobox focus', lambda: find('搜索内容或备注', kind=50003, focus=True))
    else:
        wait('search edit focus', lambda: find(kind=50004, focus=True))
    assert not find('知道了')
    print('PASS search focused, no modal')


def show():
    target.call('focus', index=0)
    time.sleep(.3)
    assert target.call('status') == {'foreground': True, 'field': 0}
    assert target.call('hotkey')
    wait('foreground panel', active)
    time.sleep(.4)


def text_present(text):
    return desktop().FindFirst(4, client.CreatePropertyCondition(30005, text))


def notes():
    wait('default dialog action focused', lambda: find('知道了', focus=True))
    assert find('关闭更新说明') and find('完整说明')
    assert text_present('v0.24.0') and text_present('展开目录，拖动卡片归组') and text_present('在 Combo 的每个位置插入不同内容')
    print('PASS v0.24.0 modal displayed, headline, controls and focus')


def settings(action):
    click('设置')
    wait('settings loaded', lambda: find(action))
    left, top, right, bottom = win32gui.GetWindowRect(user32.GetForegroundWindow())
    assert user32.SetCursorPos((left+right)//2, (top+bottom)//2)
    for _ in range(8):
        assert active()
        user32.mouse_event(0x800, 0, 0, -1200, 0)
        time.sleep(.15)
        button = find(action)
        if button and not button.CurrentIsOffscreen:
            break
    time.sleep(.3)


def replay():
    settings('更新说明')
    screenshot('settings')
    click('更新说明')
    notes()
    screenshot('replay')
    click('知道了')
    wait('return to settings', lambda: find('更新说明', focus=True))
    submit('escape')
    search()
    print('PASS settings replay, close and return to search')


def process():
    if not db.is_file() or b'hook-installed' not in log.read_bytes():
        return
    matches = [p for p in psutil.process_iter(['name', 'exe'])
               if p.info['name'] == exe.name and p.info['exe'] and Path(p.info['exe']) == exe]
    if len(matches) == 1:
        return matches[0]


@contextmanager
def launch(version, install=True, restarted=False):
    global app, running_version
    running_version = version
    if not restarted:
        log.unlink(missing_ok=True)
    auto = restarted
    if install:
        if portable:
            shutil.copyfile(public_exe(version, 'portable'), exe)
        else:
            auto = version == new and exe.exists()
            args = ['/P', '/R'] if auto else ['/S', f'/D={dest}']
            subprocess.run([str(public_exe(version, 'setup')), *args], check=True, timeout=90)
            (dest / 'autostart.pending').unlink(missing_ok=True)
    if portable:
        check(exe, version, f'clipkeep-{version}-windows-x64-portable.exe')
    else:
        assert digest(exe) == INSTALLED[version]
    info = win32api.GetFileVersionInfo(str(exe), chr(92))
    ms, ls = info['ProductVersionMS'], info['ProductVersionLS']
    assert f'{ms >> 16}.{ms & 65535}.{ls >> 16}' == version
    manual = None if auto else subprocess.Popen(
        [str(exe), '--minimized'], env=dict(os.environ, TEMP=str(downloads), TMP=str(downloads)))
    app = wait('verified application ready', process, 60)
    print('Started', mode, version, app.pid, 'NSIS automatic restart' if auto else 'minimized')
    try:
        time.sleep(3)
        if not auto:
            assert not active()
        if not active():
            show()
        yield manual
    except Exception:
        if active():
            screenshot('failure')
            items = desktop().FindAll(4, client.CreateTrueCondition())
            for n in range(min(70,items.Length)):
                child = items.GetElement(n)
                print('UI',child.CurrentControlType,child.CurrentName[:44],child.CurrentHasKeyboardFocus,child.CurrentIsOffscreen)
        raise
    finally:
        if app.is_running():
            app.terminate()
            app.wait(10)
        if manual:
            manual.wait(timeout=10)
        time.sleep(2)


def update_from_settings(old_process):
    settings('检查更新')
    click('检查更新')
    wait('new version available', lambda: find('下载安装包'), 45)
    screenshot('update-available')
    click('下载安装包')
    wait('ready for confirmation', lambda: find('立即安装'), 90)
    original = public_exe(new, 'setup')
    downloaded, = downloads.glob('clipkeep-bevalz-update-*/*.exe')
    assert downloaded.name == original.name and downloaded.read_bytes() == original.read_bytes()
    screenshot('update-ready')
    print('PASS in-app download equals the independently pinned public installer')
    old_pid = app.pid
    click('立即安装')
    assert old_process.pid == old_pid and old_process.wait(timeout=50) == 0
    print('PASS former process exited normally', old_pid)
    def restarted():
        result = process()
        return result if result and result.pid != old_pid and digest(exe) == INSTALLED[new] else None
    next_app = wait('new version started by installer', restarted, 90)
    print('PASS verified new process in original folder', next_app.pid)


def select_row(text, modifier=None):
    row = wait("synthetic row " + text, lambda: text_present(text))
    assert not row.CurrentIsOffscreen
    rect = row.CurrentBoundingRectangle
    x, y = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
    assert active() and user32.SetCursorPos(x, y)
    time.sleep(.2)
    assert active() and user32.GetAncestor(win32gui.WindowFromPoint((x, y)), 2) == user32.GetForegroundWindow()
    if modifier:
        win32api.keybd_event(modifier, 0, 0, 0)
    try:
        down, up = (2, 4) if modifier else (8, 16)
        user32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(.07)
        user32.mouse_event(up, 0, 0, 0, 0)
    finally:
        if modifier:
            win32api.keybd_event(modifier, 0, 2, 0)
    time.sleep(.35)
    assert active()


def select_option(name, *codes):
    control = wait("combo box " + name, lambda: find(name, kind=50003))
    control.SetFocus()
    wait("focused " + name, lambda: find(name, kind=50003, focus=True))
    for code in codes:
        assert active()
        win32api.keybd_event(code, 0, 0, 0)
        win32api.keybd_event(code, 0, 2, 0)
        time.sleep(.18)


def public_interactions():
    first, middle, last = "QA Charlie", "QA Bravo", marker
    for sample in (middle, first):
        keys.call("clipboard", text=sample)
        wait("capture " + sample, lambda: any(row[1] == sample for row in history()))
        time.sleep(.5)
    original = sorted(history())
    assert [row[1] for row in original] == [last, middle, first]
    submit("escape")
    wait("back to fixture", lambda: not active())
    show()
    search()
    select_row(first, 0x10)
    select_row(last, 0x10)
    wait("range of three", lambda: text_present("已选 3"))
    screenshot("shift")
    submit("delete")
    if mode == "installer":
        wait("batch confirmation", lambda: find("确认删除"))
        submit("escape")
        assert text_present("已选 3") and sorted(history()) == original
        submit("delete")
        click("确认删除")
        print("PASS cancel preserved all three selected records")
    wait("range deleted", lambda: not history(), 3)
    submit("undo")
    wait("range restored", lambda: sorted(history()) == original, 3)
    print("PASS Shift selected the inclusive range, Delete and Ctrl+Z restored all three records")
    if mode == "portable":
        select_row(first, 0x12)
        select_row(last, 0x12)
        wait("two disjoint picks", lambda: text_present("已选 2"))
        submit("delete")
        wait("middle record retained", lambda: history() == [original[1]], 3)
        submit("undo")
        wait("all three rows restored", lambda: sorted(history()) == original, 3)
        print("PASS Alt picked only endpoints, Delete and Ctrl+Z restored the pair")
        select_row(middle)
        wait("context menu", lambda: find("粘贴并删除"))
        submit("delete")
        wait("context row removed", lambda: sorted(history()) == [original[0], original[2]], 3)
        submit("undo")
        wait("context undo", lambda: sorted(history()) == original, 3)
        print("PASS right-click, immediate Delete and Ctrl+Z restored only the middle row")
    click("粘贴 Combo")
    for text in (middle, first, last):
        click(text)
    click("上移第 2 条")
    assert find("确认组合").CurrentIsEnabled
    if mode == "installer":
        click("第 1、2 条之间插入：Tab · 下一格")
        select_option("插入方式", 0x23)
        click("、")
        click("应用")
        click("第 2、3 条之间插入：Tab · 下一格")
        select_option("插入方式", 0x24, 0x28, 0x28, 0x28)
        click("应用")
        assert find("第 2、3 条之间插入：Enter · 回车")
        expected = ["左" + first + "、" + middle + "右", "左" + last + "右", "左右"]
    else:
        select_option("切换键", 0x23)
        click(",")
        click("应用")
        expected = ["左" + ",".join((first, middle, last)) + "右", "左右", "左右"]
    screenshot("combo")
    click("确认组合")
    # Focus the intended application just as a user does after confirmation.
    # A foreground PID alone cannot demonstrate whether a Combo is armed.
    time.sleep(.6)
    if active():
        screenshot("after-confirm")
        items = desktop().FindAll(4, client.CreateTrueCondition())
        print("AFTER CONFIRM", items.Length, [items.GetElement(i).CurrentName[:160] for i in range(min(65, items.Length))][-15:])
    else:
        print("PANEL left foreground")
    for index in (2, 1, 0):
        target.call("focus", index=index)
    assert target.call("status3") == {"foreground": True, "field": 0}
    assert target.call("double_v")

    time.sleep(1.7)
    actual = target.call("all_text")
    assert actual == expected, (actual, expected)
    time.sleep(.5)
    assert target.call("status3") == {"foreground": True, "field": 1 if mode == "installer" else 0}
    target.call("focus", index=0)
    assert target.call("single_v")
    wait("ordinary Ctrl+V after consumption", lambda: target.call("all_text")[0] == "左" + last + "右", 3)
    print("PASS reordered Combo", mode, "mixed Chinese delimiter + Enter" if mode == "installer" else "default comma twice", "no trailing separator, one-shot consumption")


def run():
    if mode == 'clean':
        with launch(new):
            search()
            screenshot('clean')
            replay()
        with launch(new, install=False):
            search()
        print('PASS fresh install silent, manual replay and silent restart')
        return
    with launch(old) as old_process:
        search()
        keys.call('clipboard', text=marker)
        saved = wait('synthetic capture', history)
        assert len(saved)==1 and saved[0][1] == marker
        if mode == 'updater':
            update_from_settings(old_process)
        else:
            submit('escape')
            wait('original edit', lambda: target.call('status') == {'foreground': True, 'field': 0})
            time.sleep(1)
    with launch(new, install=mode != 'updater', restarted=mode == 'updater'):
        notes()
        screenshot('upgrade')
        before=target.call('text')
        submit('ctrl-number')
        notes()
        assert target.call('text') == before and history() == saved
        submit('escape')
        search()
        assert history() == saved
        submit('escape')
        wait('hidden', lambda: not active())
        show()
        search()
        replay()
        time.sleep(1)
    with launch(new, install=False):
        search()
        screenshot('restart')
        assert history() == saved
        if mode in ('portable', 'installer'):
            public_interactions()
    print('PASS',mode,'0.23.0 -> 0.24.0, one automatic display, Ctrl+1 isolated, Esc, reopen, manual replay, restart and history')


def exercise(test):
    global target, keys
    target = Probe(fixture, '--target')
    keys = Probe(fixture)
    try:
        test()
    finally:
        try:
            if mode != 'clean':
                keys.call('restore-clipboard')
        finally:
            keys.close()
            target.close()


if __name__ == '__main__':
    exercise(run)
