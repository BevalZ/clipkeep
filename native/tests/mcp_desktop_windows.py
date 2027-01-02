"""WebView2 UI Automation for a disposable, offline GitHub Windows desktop."""
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

import win32api
import win32clipboard
import win32con
import win32file
import win32gui
import win32net
import win32netcon
import win32pipe
import win32process
import win32security
import winerror
from comtypes import COMError
from comtypes.client import CreateObject, GetModule

if not __debug__ or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
    raise SystemExit("Windows MCP checks require a disposable hosted runner")
ROOT = Path(os.environ["RUNNER_TEMP"]).resolve() / "clipferry-mcp-smoke"
DATA = ROOT / "data"
BRIDGE = ROOT / "clipferry-mcp.exe"
SWITCH = "本机 AI 接入（MCP）"
uia = GetModule("UIAutomationCore.dll")
client = CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
app_pid = None


async def until(probe, label, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if value := probe():
                return value
        except (OSError, COMError):
            pass
        await asyncio.sleep(.1)
    raise AssertionError(label)


def panel():
    hwnd = win32gui.GetForegroundWindow()
    if hwnd and win32process.GetWindowThreadProcessId(hwnd)[1] == app_pid:
        return client.ElementFromHandle(hwnd)
    return None


def control(label):
    window = panel()
    if not window:
        return None
    if label == SWITCH:
        checkboxes = window.FindAll(4, client.CreatePropertyCondition(30003, 50002))
        for idx in range(checkboxes.Length):
            item = checkboxes.GetElement(idx)
            if item.CurrentName.startswith(label):
                return item
        return None
    return window.FindFirst(4, client.CreatePropertyCondition(30005, label))


async def activate(label):
    item = await until(lambda: control(label), "waiting for " + label)
    assert item.CurrentIsEnabled
    if label == SWITCH:
        item.GetCurrentPattern(10015).QueryInterface(uia.IUIAutomationTogglePattern).Toggle()
    else:
        item.GetCurrentPattern(10000).QueryInterface(uia.IUIAutomationInvokePattern).Invoke()
    await asyncio.sleep(.3)


def endpoint():
    matches = list(DATA.glob(".clipferry-mcp-*"))
    assert len(matches) <= 1
    return bool(matches and matches[0].stat().st_size == 16)


def command(bridge):
    return [bridge, "--stdio"]


def live_pipe():
    # Use the exact live route so a missing marker cannot explain the denial.
    marker, = DATA.glob(".clipferry-mcp-*")
    key = marker.name.removeprefix(".clipferry-mcp-")
    # Like the bridge, share the desktop's pending delete-on-close operation.
    sharing = win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE
    route = win32file.CreateFile(str(marker), win32con.GENERIC_READ, sharing, None,
                                 win32con.OPEN_EXISTING, 0, None)
    try:
        status, data = win32file.ReadFile(route, 16)
        assert status == 0 and len(data) == 16
        suffix = int.from_bytes(data, "little")
    finally:
        route.Close()
    return rf"\\.\pipe\ClipFerry-{key}-{suffix:032x}"


def check_other_logon(pipe):
    account = "cf" + secrets.token_hex(6)
    password = "Aa1!" + secrets.token_urlsafe(24)
    win32net.NetUserAdd(None, 1, {
        "name": account, "password": password, "priv": win32netcon.USER_PRIV_USER,
        "flags": win32netcon.UF_SCRIPT | win32netcon.UF_NORMAL_ACCOUNT,
    })
    try:
        token = win32security.LogonUser(account, ".", password, win32con.LOGON32_LOGON_INTERACTIVE,
                                        win32con.LOGON32_PROVIDER_DEFAULT)
        try:
            win32security.ImpersonateLoggedOnUser(token)
            try:
                assert win32api.GetUserName() == account
                expect_pipe_denied(pipe)
            finally:
                win32security.RevertToSelf()
        finally:
            token.Close()
    finally:
        win32net.NetUserDel(None, account)
    print("PASS separate local user and logon denied at pipe open")


def expect_pipe_denied(pipe):
    try:
        handle = win32file.CreateFile(pipe, win32con.GENERIC_READ, 0, None,
                                      win32con.OPEN_EXISTING, win32con.SECURITY_SQOS_PRESENT, None)
    except win32file.error as exc:
        assert exc.winerror == winerror.ERROR_ACCESS_DENIED, exc.winerror
    else:
        handle.Close()
        raise AssertionError("another logon could open the live pipe")


async def check_non_bridge(pipe):
    # This process shares the desktop's user and logon, but isn't its bridge.
    # The open must succeed and the desktop must close it before any challenge.
    handle = win32file.CreateFile(pipe, win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                                  0, None, win32con.OPEN_EXISTING, win32con.SECURITY_SQOS_PRESENT, None)
    try:
        def closed():
            try:
                _, available, _ = win32pipe.PeekNamedPipe(handle, 1)
            except win32pipe.error as exc:
                assert exc.winerror in (winerror.ERROR_BROKEN_PIPE, winerror.ERROR_PIPE_NOT_CONNECTED)
                return True
            assert available == 0, "non-bridge received a challenge"
            return False

        await until(closed, "desktop must reject a non-bridge before the handshake", 3)
    finally:
        handle.Close()
    print("PASS same logon, non-bridge disconnected before challenge")


async def toggle(enabled):
    await activate("设置")
    await activate(SWITCH)
    await until(lambda: endpoint() == enabled, "endpoint toggle")
    await activate("返回 (Esc)")
    await until(lambda: control("设置"), "back to history")
    if enabled:
        pipe = live_pipe()
        check_other_logon(pipe)
        await check_non_bridge(pipe)


def capture(text):
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        if text:
            win32clipboard.SetClipboardText(text, win32con.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()


def point_to(item):
    rect = item.CurrentBoundingRectangle
    assert item.CurrentIsEnabled and not item.CurrentIsOffscreen
    assert rect.right > rect.left and rect.bottom > rect.top
    point = ((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
    assert panel() and win32gui.GetAncestor(win32gui.WindowFromPoint(point), 2) == win32gui.GetForegroundWindow()
    win32api.SetCursorPos(point)


def click():
    assert panel()
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0)


async def select_text(text):
    point_to(await until(lambda: control(text), "selected text"))
    win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
    try:
        await asyncio.sleep(.12)
        click()
    finally:
        win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
    await activate("提供给本机 MCP")
    await activate("取消多选 (Esc)")


async def quit_from_tray(process):
    # Deliver tray-icon 0.25.1's right-click notification only to the test app.
    trays = []

    def find_tray(hwnd, _):
        if (win32process.GetWindowThreadProcessId(hwnd)[1] == app_pid
                and win32gui.GetClassName(hwnd) == "tray_icon_app"):
            trays.append(hwnd)

    win32gui.EnumWindows(find_tray, None)
    tray, = trays
    win32gui.PostMessage(tray, 6002, 0, win32con.WM_RBUTTONUP)
    await until(lambda: control("退出拾贴"), "tray menu")
    await asyncio.sleep(.4)
    point_to(control("退出拾贴"))
    click()

    def exited():
        win32gui.PumpWaitingMessages()
        return process.poll() is not None

    await until(exited, "quit from tray", 12)
    assert process.returncode == 0


@asynccontextmanager
async def launch(app, label):
    global app_pid
    process = subprocess.Popen([app], cwd=ROOT)
    app_pid = process.pid
    try:
        await until(lambda: control(label), "foreground history ready", 30)
        print("PASS foreground WebView2 and isolated history")
        yield BRIDGE
        await quit_from_tray(process)
        await until(lambda: not endpoint(), "desktop exit removes marker")
        print("PASS tray exit, no endpoint")
    except BaseException:
        print("desktop status", process.poll(), "foreground", bool(panel()), "endpoint", endpoint())
        if panel():
            items = panel().FindAll(4, client.CreateTrueCondition())
            print("control types", [items.GetElement(i).CurrentControlType for i in range(min(60, items.Length))])
        raise
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
        app_pid = None


def main(operation):
    app = ROOT / "clipkeep.exe"
    assert sys.argv[2] == "installed" and Path(sys.argv[1]).resolve() == app
    assert os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("CLIPFERRY_ISOLATED") == "1"
    assert not DATA.exists() and (ROOT / "portable.flag").is_file() and BRIDGE.is_file()
    assert not (Path(os.environ["APPDATA"]) / "com.clipkeep.clipboard").exists()
    print("Windows hosted desktop, outbound block, empty profile")
    bad = subprocess.run([BRIDGE, "--stdio", "--socket", "other"], capture_output=True, timeout=5)
    assert bad.returncode == 2 and not bad.stdout
    capture(None)
    try:
        asyncio.run(operation(app))
    finally:
        capture(None)
