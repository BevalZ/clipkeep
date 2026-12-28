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


def run(probe_path):
    user = c.windll.user32
    sequence = user.GetClipboardSequenceNumber
    sequence.restype = c.c_uint
    user.GetForegroundWindow.restype = user.GetClipboardOwner.restype = c.c_void_p
    user.GetClipboardData.restype = c.c_void_p
    png = user.RegisterClipboardFormatW("PNG")
    assert png
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(os.environ.get("CLIPKEEP_QA_CDP", "http://127.0.0.1:9224"))
        page = next(page for ctx in browser.contexts for page in ctx.pages if page.url == "http://localhost:1420/")
        page.evaluate('async () => { window.api = (await import("/src/api.ts")).api }')
        view = page.evaluate("api.getSettings()")
        assert Path(view["dataDir"]).name == "com.clipkeep.clipboard.focus-qa"
        settings = view["settings"]
        assert settings["hotkey"] == "ctrl+alt+v" and not settings["keepOnBlur"]
        assert settings["captureImages"]
        page.evaluate("api.hideWindow().catch(() => {})")
        target = Probe(probe_path, "--target")
        keys = Probe(probe_path)
        marker = "拾贴🚢" + uuid.uuid4().hex[:12]
        image_query = "api.listClips('all', null, '/img', 0, 20)"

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
                     timeout=False, file=None, caret=None):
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
            assert keys.call("modifier", down=True)
            try:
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
                if replace is not None:
                    assert keys.call("clipboard", text=replace)
                    assert sequence() != selected
                held = sequence()
                if timeout:
                    time.sleep(.65)
            finally:
                assert keys.call("modifier", down=False)
            result = page.evaluate("pasteResult")
            if replace is None:
                assert result == "ok", (name, result)
                wait_for("missing Ctrl+V", lambda: target.call("paste-count") == count + 1)
                if text is not None:
                    wait_text(target, index, "左" + text + "右")
                if caret is not None:
                    wait_for("template caret", lambda: target.call("selection", index=index) == [caret, caret])
                if file is not None:
                    verify_file(owner, file)
            else:
                assert "剪贴板已变化" in result and "手动粘贴" not in result, (name, result)
                time.sleep(.15)  # Let the target process any incorrectly queued input.
                assert target.call("paste-count") == count
                assert target.call("selection", index=index) == [1, 1]
                assert target.call("text") == before
            assert sequence() == held, "Unexpected second clipboard write"
            assert target.call("text")[1-index] == before[1-index]
            print("PASS", name, "cancelled" if replace is not None else "sent", flush=True)

        try:
            keys.call("clipboard", text=marker)
            clip = wait_for("text not captured", lambda: matches(marker))[0]["id"]
            old = {row["id"] for row in page.evaluate(image_query)}
            set_test_image()
            image = wait_for("image not captured", lambda: next(
                (row["id"] for row in page.evaluate(image_query) if row["id"] not in old
                 and (row["width"], row["height"]) == (768, 192)), None))
            source = Path(page.evaluate("id => api.getClipImagePath(id)", image)).read_bytes()
            other = "External" + marker[-6:]
            exercise("text", 0, "pasteClip", [clip], text=marker, formats=[13])
            exercise("text", 1, "pasteClip", [clip], replace=other)
            exercise("same text copied again", 0, "pasteClip", [clip], replace=marker)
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
                page.evaluate("flag => api.updateSettings({pasteImageAsFile:flag})", settings["pasteImageAsFile"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", required=True, type=Path)
    run(parser.parse_args().probe.resolve())
