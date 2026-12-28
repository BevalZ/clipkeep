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

        def exercise(name, index, method, args, *, text=None, formats=(), replace=None, timeout=False):
            target.call("focus", index=index)
            before = target.call("text")
            count = target.call("paste-count")
            time.sleep(.15)
            assert target.call("hotkey")
            expect(page.locator(".search input")).to_be_focused()
            owner = user.GetForegroundWindow()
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
            else:
                assert "剪贴板已变化" in result and "手动粘贴" not in result, (name, result)
                time.sleep(.15)  # Let the target process any incorrectly queued input.
                assert target.call("paste-count") == count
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
            other = "External" + marker[-6:]
            exercise("text", 0, "pasteClip", [clip], text=marker, formats=[13])
            exercise("text", 1, "pasteClip", [clip], replace=other)
            exercise("same text copied again", 0, "pasteClip", [clip], replace=marker)
            exercise("modifier timeout", 1, "pasteClip", [clip], replace=other, timeout=True)
            exercise("transformed text", 0, "pasteClip", [clip, marker.upper()], replace=other)
            for replace in (other, None):
                exercise("OCR", 1, "transferOcrText", [image], text="Draft" + marker,
                         formats=[13], replace=replace)
                exercise("TXT", 0, "pasteTextFile", [clip], formats=[15], replace=replace)
                for with_file in (False, True):
                    page.evaluate("flag => api.updateSettings({pasteImageAsFile:flag})", with_file)
                    exercise("PNG + DIBV5" + (" + file" if with_file else ""), 1, "pasteClip", [image],
                             formats=[png, 17] + ([15] if with_file else []), replace=replace)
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
