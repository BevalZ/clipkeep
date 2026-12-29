"""Exercise the real Windows paste path on an isolated focus-qa desktop."""
import argparse
import ctypes as c
import os
from pathlib import Path
import time
import uuid

from playwright.sync_api import expect, sync_playwright

from focus_regression import Probe, wait_text
from ocr_app_regression import set_test_image


def wait_for(label, read, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = read()
        if value:
            return value
        time.sleep(.01)
    raise AssertionError(label)


def qa_page(playwright):
    if not __debug__:
        raise RuntimeError("Run QA with Python assertions enabled")
    browser = playwright.chromium.connect_over_cdp(os.environ.get("CLIPKEEP_QA_CDP", "http://127.0.0.1:9224"))
    pages = [page for ctx in browser.contexts for page in ctx.pages if page.url == "http://localhost:1420/"]
    if len(pages) != 1:
        raise RuntimeError("Expected one QA WebView2 page at http://localhost:1420/")
    page = pages[0]
    page.evaluate('async () => { window.api = (await import("/src/api.ts")).api }')
    view = page.evaluate("api.getSettings()")
    expected = Path(os.environ["APPDATA"]) / "com.clipkeep.clipboard.focus-qa"
    if Path(view["dataDir"]).resolve() != expected.resolve() or view["portableData"]:
        raise RuntimeError("Refusing to operate outside the isolated QA profile")
    settings = view["settings"]
    assert settings["hotkeyEnabled"] and settings["hotkey"] == "ctrl+alt+v"
    assert not settings["keepOnBlur"] and not page.evaluate("api.getCapturePaused()")
    if page.evaluate("api.isMainVisible()"):
        page.evaluate("api.hideWindow().catch(() => {})")
    wait_for("QA panel did not hide", lambda: not page.evaluate("api.isMainVisible()"), timeout=4)
    return page, settings


def run(probe_path, *, text_only=False):
    user = c.windll.user32
    sequence = user.GetClipboardSequenceNumber
    sequence.restype = c.c_uint
    user.GetForegroundWindow.restype = user.GetClipboardOwner.restype = c.c_void_p
    user.GetClipboardData.restype = c.c_void_p
    png = user.RegisterClipboardFormatW("PNG")
    assert png
    with sync_playwright() as p:
        page, settings = qa_page(p)
        assert text_only or settings["captureImages"]
        target = Probe(probe_path, "--target")
        keys = Probe(probe_path)
        marker = "拾贴🚢" + uuid.uuid4().hex[:12]
        image_query = "api.listClips('all', null, '/img', 0, 20)"
        checks = []

        def matches(text):
            return page.evaluate("text => api.listClips('all', null, text, 0, 20)", text)

        def verify_file(owner, expected):
            wait_for("open test clipboard", lambda: user.OpenClipboard(None))
            try:
                assert user.GetClipboardOwner() == owner
                handle = c.c_void_p(user.GetClipboardData(15))
                query = c.windll.shell32.DragQueryFileW
                assert handle and query(handle, 0xffffffff, None, 0) == 1
                path = c.create_unicode_buffer(32768)
                assert query(handle, 0, path, len(path))
            finally:
                user.CloseClipboard()
            offered = Path(path.value).resolve()
            assert offered.parents[1].name == "clipkeep-bevalz-paste"
            assert offered.parent.name.startswith("paste-")
            assert offered.suffix == (".png" if expected.startswith(b"\x89PNG") else ".txt")
            assert offered.read_bytes() == expected

        def exercise(name, index, method, args, *, text=None, formats=(), replace=None,
                     timeout=False, file=None, caret=None, switch_field=False):
            target.call("focus", index=index)
            before = target.call("text")
            count = target.call("paste-count")
            assert target.call("selection", index=index) == [1, 1]
            time.sleep(.15)
            previous = user.GetForegroundWindow()
            assert target.call("hotkey")
            # The WebView can prepare its input before the native window is
            # active. Sample the owner only once the panel is actually shown.
            page.wait_for_function('document.hasFocus() && !!document.querySelector(".list")')
            expect(page.locator(".search input")).to_be_focused()
            owner = user.GetForegroundWindow()
            assert owner and owner != previous
            if method == "transferOcrText":
                draft = page.evaluate("id => api.ocrImageText(id)", args[0])
                assert "128" in draft["text"]
                args = [args[0], {**draft, "text": text}, True]
            original = sequence()
            started = time.monotonic()
            try:
                assert keys.call("modifier", down=True)
                # The IPC must stay in flight while the user holds Ctrl.
                page.evaluate("""([method, args]) => {
                    window.pasteResult = api[method](...args).then(() => "ok", String)
                }""", [method, args])
                wait_for("focus was not restored for " + name, lambda: sequence() != original and
                         target.call("status") == {"foreground": True, "field": index})
                assert user.GetAsyncKeyState(17) & 0x8000
                assert target.call("text") == before and target.call("paste-count") == count
                assert user.GetClipboardOwner() == owner
                assert all(user.IsClipboardFormatAvailable(fmt) for fmt in formats)
                selected = sequence()
                assert selected != 0
                if replace is not None:
                    assert keys.call("clipboard", text=replace)
                    assert sequence() != selected
                if switch_field:
                    # Change only the child EDIT while the original target waits for Ctrl up.
                    target.call("focus", index=1-index, text=before[1-index])
                    assert target.call("status") == {"foreground": True, "field": 1-index}
                    assert sequence() == selected and user.GetClipboardOwner() == owner
                held = sequence()
                if text_only:
                    # A delayed Ctrl release on its own can cause the same timeout as
                    # switching EDITs. Reject a sample that missed focus::WAIT_LIMIT.
                    assert user.GetAsyncKeyState(17) & 0x8000
                if timeout:
                    time.sleep(.65)
            finally:
                assert keys.call("modifier", down=False)
            held_ms = (time.monotonic() - started) * 1000
            if text_only:
                assert held_ms < 500, f"{name}: Ctrl release missed the 500 ms window"
            result = page.evaluate("pasteResult")
            cancelled = replace is not None or switch_field
            if not cancelled:
                assert result == "ok", (name, result)
                wait_for("missing Ctrl+V", lambda: target.call("paste-count") == count + 1)
                if text is not None:
                    wait_text(target, index, "左" + text + "右")
                if caret is not None:
                    wait_for("template caret", lambda: target.call("selection", index=index) == [caret, caret])
                if file is not None:
                    verify_file(owner, file)
            else:
                if switch_field:
                    assert "原输入框" in result and "焦点" in result, (name, result)
                    assert target.call("status") == {"foreground": True, "field": 1-index}
                else:
                    assert "剪贴板已变化" in result and "手动粘贴" not in result, (name, result)
                time.sleep(.15)  # Let the target process any incorrectly queued input.
                assert target.call("paste-count") == count
                assert target.call("selection", index=index) == [1, 1]
                assert target.call("text") == before
            assert sequence() == held, "Unexpected second clipboard write"
            assert target.call("text")[1-index] == before[1-index]
            delta = target.call("paste-count") - count
            assert delta == (0 if cancelled else 1)
            checks.append({"case": name, "field": index, "sequenceChanged": selected != held,
                           "focusSwitched": switch_field, "ctrlVReceived": delta,
                           "ctrlHoldMs": round(held_ms, 2)})
            print("PASS", name, "cancelled" if cancelled else "sent", flush=True)

        try:
            keys.call("clipboard", text=marker)
            clip = wait_for("text not captured", lambda: matches(marker))[0]["id"]
            other = "External" + marker[-6:]
            if not text_only:
                old = {row["id"] for row in page.evaluate(image_query)}
                set_test_image()
                image = wait_for("image not captured", lambda: next(
                    (row["id"] for row in page.evaluate(image_query) if row["id"] not in old
                     and (row["width"], row["height"]) == (768, 192)), None))
                source = Path(page.evaluate("id => api.getClipImagePath(id)", image)).read_bytes()
            exercise("text", 0, "pasteClip", [clip], text=marker, formats=[13])
            exercise("text", 1, "pasteClip", [clip], replace=other)
            exercise("same text copied again", 0, "pasteClip", [clip], replace=marker)
            if text_only:
                exercise("focus moved", 1, "pasteClip", [clip], switch_field=True)
                return checks
            exercise("modifier timeout", 1, "pasteClip", [clip], replace=other, timeout=True)
            exercise("transformed text", 0, "pasteClip", [clip, marker.upper()], replace=other)
            prefix = "Template" + marker[-6:]
            keys.call("clipboard", text=prefix + "{{cursor}}end")
            template = wait_for("template not captured", lambda: matches(prefix))[0]["id"]
            page.evaluate("id => api.setDetails(id, '', true)", template)
            for replace in (other, None):
                exercise("template cursor", 0, "pasteClip", [template], text=prefix + "end",
                         replace=replace, caret=1 + len(prefix))
                exercise("OCR", 1, "transferOcrText", [image], text="Draft" + marker,
                         formats=[13], replace=replace)
                exercise("TXT", 0, "pasteTextFile", [clip], formats=[15], replace=replace, file=marker.encode())
                for with_file in (False, True):
                    page.evaluate("flag => api.updateSettings({pasteImageAsFile:flag})", with_file)
                    exercise("PNG + DIBV5" + (" + file" if with_file else ""), 1, "pasteClip", [image],
                             formats=[png, 17] + ([15] if with_file else []), replace=replace,
                             file=source if with_file else None)
            assert not matches("Draft" + marker), "OCR draft leaked into history"
            exercise("paste and delete", 1, "pasteAndDelete", [clip], replace=other)
            assert matches(marker)[0]["id"] == clip, "Cancelled paste removed its source"
            exercise("retry paste and delete", 0, "pasteAndDelete", [clip], text=marker)
            assert not matches(marker), "Successful paste did not delete its source"
        finally:
            try:
                keys.call("restore-clipboard")
            finally:
                target.close()
                keys.close()
                if not text_only:
                    page.evaluate("flag => api.updateSettings({pasteImageAsFile:flag})", settings["pasteImageAsFile"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", required=True, type=Path)
    run(parser.parse_args().probe.resolve())
