"""Guided C4 checks on an isolated Windows desktop. See native/tests/README.md."""
import argparse
from contextlib import closing
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import subprocess
import time
import uuid

from playwright.sync_api import expect, sync_playwright

from focus_regression import Probe
from paste_guard_regression import qa_page, run as check_paste, wait_for


# Observe the user's IME. Do not synthesize composition, collect keystrokes or log input.
OBSERVE_COMPOSITION = """el => {
    const state = el.c4 = {started: false, updated: false, ended: false,
                           filterBlocked: false, lostFocus: false};
    el.addEventListener('blur', () => state.lostFocus = true);
    el.addEventListener('compositionstart', e => {
        if (e.isTrusted) state.started = true;
    });
    el.addEventListener('compositionupdate', e => {
        if (!e.isTrusted || !state.started) return;
        state.updated = true;
        requestAnimationFrame(() => {
            if (!state.ended && document.querySelector('.filter-trigger:disabled'))
                state.filterBlocked = true;
        });
    });
    el.addEventListener('compositionend', e => {
        // Chromium's CDP simulation can produce an untrusted end event.
        // Record the flag separately and verify the committed search results below.
        if (state.updated) {
            state.ended = true;
            state.endTrusted = e.isTrusted;
        }
    });
}"""


def check_ime(page, target, user):
    token = uuid.uuid4().hex[:12]

    def seed(text):
        assert target.call("clipboard", text=text)
        rows = wait_for("C4 text capture", lambda: page.evaluate(
            "q => api.listClips('all', null, q, 0, 10)", text))
        return page.locator(f'.item[data-id="{rows[0]["id"]}"]')

    match = seed("票C4" + token)
    other = seed("C4other" + token)
    target.call("focus", index=0)
    before = target.call("text")
    count = target.call("paste-count")
    sequence = user.GetClipboardSequenceNumber()
    assert sequence and target.call("selection", index=0) == [1, 1]
    assert target.call("hotkey")
    search = page.locator(".search input")
    expect(search).to_be_focused()
    expect(match).to_be_visible()
    expect(other).to_be_visible()
    expect(page.locator(".filter-trigger")).to_be_enabled()
    search.evaluate(OBSERVE_COMPOSITION)
    print("在搜索框中用中文输入法键入 piao，停一秒后用候选键选「票」。不要粘贴或按第二次确认。", flush=True)
    page.wait_for_function("""() => {
        const el = document.querySelector('.search input');
        return el?.c4?.ended && el.value === '票';
    }""", timeout=90000)
    expect(other).to_have_count(0)
    expect(match).to_be_visible()
    expect(page.locator(".filter-trigger")).to_be_enabled()
    expect(search).to_be_focused()
    state = search.evaluate("el => el.c4")
    assert state["filterBlocked"] and not state["lostFocus"], state
    assert search.evaluate("el => document.hasFocus() && el.selectionStart === 1 && el.selectionEnd === 1")
    assert target.call("submit", method="escape")
    expect(search).to_have_value("")
    expect(page.locator(".list")).to_be_visible()
    assert page.evaluate("document.hasFocus()") and target.call("submit", method="escape")
    wait_for("original EDIT focus", lambda: target.call("status") == {"foreground": True, "field": 0})
    wait_for("panel hidden after Esc", lambda: not page.evaluate("api.isMainVisible()"))
    time.sleep(.15)  # Keep the EDIT alive through focus stabilization and any queued input.
    assert target.call("status") == {"foreground": True, "field": 0}
    assert target.call("text") == before and target.call("selection", index=0) == [1, 1]
    assert target.call("paste-count") == count and user.GetClipboardSequenceNumber() == sequence
    return {**state, "filterApplied": True, "caretRestored": True, "ctrlVReceived": 0}


class GuiThreadInfo(c.Structure):
    _fields_ = [("cbSize", w.DWORD), ("flags", w.DWORD), ("active", w.HWND),
                ("focus", w.HWND), ("capture", w.HWND), ("menuOwner", w.HWND),
                ("moveSize", w.HWND), ("caret", w.HWND), ("rect", w.RECT)]


def explorer_editor(user):
    # A CabinetWClass simulator must not count as Explorer. Require the desktop shell PID.
    def pid(window):
        value = w.DWORD()
        user.GetWindowThreadProcessId(w.HWND(window), c.byref(value))
        return value.value

    def window_class(window):
        name = c.create_unicode_buffer(128)
        user.GetClassNameW(w.HWND(window), name, len(name))
        return name.value

    info = GuiThreadInfo(cbSize=c.sizeof(GuiThreadInfo))
    if not user.GetGUIThreadInfo(0, c.byref(info)) or not info.active or not info.focus:
        return None
    if window_class(info.active) not in {"CabinetWClass", "ExploreWClass", "ExplorerWClass"}:
        return None
    shell = pid(user.GetShellWindow())
    if shell and shell == pid(info.active) == pid(info.focus) and window_class(info.focus) == "Edit":
        return info.active, info.focus
    return None


def check_explorer(page, user):
    # CDP focus emulation can report a focused WebView even when Windows
    # sends keys to Explorer. Observe the non-activating panel as it is.
    session = page.context.new_cdp_session(page)
    session.send("Emulation.setFocusEmulationEnabled", {"enabled": False})
    print("切到资源管理器，在临时文件上按 F2。停两秒，按 Ctrl+Alt+V，看到重命名提示后再停两秒，"
          "再按 Ctrl+Alt+V 收起。先不要退出重命名。", flush=True)
    editor = wait_for("Explorer shell and inline Edit", lambda: explorer_editor(user), timeout=90)
    assert not page.evaluate("api.isMainVisible()"), "Wait in rename mode before showing the panel"
    sequence = user.GetClipboardSequenceNumber()
    assert sequence

    def panel(visible):
        assert explorer_editor(user) == editor, "Explorer lost the original Edit"
        time.sleep(.05)
        return page.evaluate("api.isMainVisible()") == visible

    wait_for("show over rename", lambda: panel(True), timeout=60)
    expect(page.locator(".search input")).to_be_disabled()
    expect(page.get_by_role("status")).to_contain_text("资源管理器正在重命名")
    assert page.evaluate("api.getRenameSafeMode()") and not page.evaluate("document.hasFocus()")
    wait_for("dismiss over rename", lambda: panel(False), timeout=60)
    assert explorer_editor(user) == editor and user.GetClipboardSequenceNumber() == sequence
    print("已确认焦点。请在资源管理器按 Esc 取消重命名。", flush=True)
    return {"shellEditPreserved": True, "searchDisabled": True, "sequenceUnchanged": True}


def run(args, report):
    user = c.windll.user32
    user.GetShellWindow.restype = w.HWND
    user.GetClipboardSequenceNumber.restype = w.DWORD
    report["stage"] = "QA profile"
    with sync_playwright() as playwright:
        page, _ = qa_page(playwright)
        report["webview"] = page.evaluate("navigator.userAgent")
        report["version"] = page.evaluate("async () => (await import('/node_modules/@tauri-apps/api/app.js')).getVersion()")
        report["stage"] = "IME and focus"
        input("确认是隔离桌面，已备好中文输入法和临时文件。按 Enter 开始组词测试。")
        with closing(Probe(args.probe, "--target")) as target:
            try:
                report["composition"] = check_ime(page, target, user)
            finally:
                target.call("restore-clipboard")
        report["stage"] = "Explorer"
        report["explorer"] = check_explorer(page, user)
    input("确认已取消重命名并切回英文输入。按 Enter 开始粘贴测试，期间请勿操作。")
    report["stage"] = "pre-send"
    report["paste"] = check_paste(args.probe, text_only=True)
    report.update(stage="complete", result="PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", required=True, type=Path)
    parser.add_argument("--ime", required=True, help="Installed IME name and version")
    parser.add_argument("--output", type=Path, default=Path("docs/focus-qa"))
    args = parser.parse_args()
    if os.name != "nt" or not __debug__:
        parser.error("Requires an interactive Windows desktop and Python with assertions enabled")
    args.probe = args.probe.resolve(strict=True)
    args.output.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    path = args.output / f"c4-{now:%Y%m%dT%H%M%S%fZ}.json"
    root = Path(__file__).resolve().parents[2]
    report = {"result": "FAIL", "stage": "preflight", "startedUtc": now.isoformat(),
              "platform": platform.platform(), "ime": args.ime, "checkout": subprocess.check_output(
                  ["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()}
    try:
        run(args, report)
    except Exception as error:
        report["failure"] = type(error).__name__
        raise
    finally:
        report["finishedUtc"] = datetime.now(timezone.utc).isoformat()
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(report["result"], report["stage"], path)


if __name__ == "__main__":
    main()
