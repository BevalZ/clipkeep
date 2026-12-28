"""Windows OCR integration test. Only use a disposable focus-qa desktop and data directory."""
import argparse
import os
from pathlib import Path
import subprocess
import time

from playwright.sync_api import expect, sync_playwright
from focus_regression import Probe, wait_text


def set_test_image():
    # The clipboard probe snapshots the original contents before this runs.
    subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", r"""
        $ErrorActionPreference = 'Stop'
        Add-Type -AssemblyName System.Drawing,System.Windows.Forms
        $bitmap = [Drawing.Bitmap]::new(768, 192)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        $font = [Drawing.Font]::new("Arial", 56)
        try {
            $graphics.Clear([Drawing.Color]::White)
            $graphics.DrawString("TOTAL 128.00", $font, [Drawing.Brushes]::Black, 32, 32)
            [Windows.Forms.Clipboard]::SetImage($bitmap)
        } finally {
            $graphics.Dispose()
            $font.Dispose()
            $bitmap.Dispose()
        }
    """], check=True, creationflags=subprocess.CREATE_NO_WINDOW)


def run(probe_path):
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(
            os.environ.get("CLIPKEEP_QA_CDP", "http://127.0.0.1:9224"))
        page = next(page for c in browser.contexts for page in c.pages if page.url == "http://localhost:1420/")
        page.evaluate('''async () => { window.api = (await import("/src/api.ts")).api }''')
        settings = page.evaluate('api.getSettings()')
        assert Path(settings['dataDir']).name == 'com.clipkeep.clipboard.focus-qa', 'Expected isolated QA data'
        assert settings['settings']['hotkey'] == 'ctrl+alt+v'
        assert not settings['settings']['keepOnBlur']
        page.evaluate('api.hideWindow().catch(()=>{})')
        target = Probe(probe_path, '--target')
        clipboard = Probe(probe_path)
        editor = page.get_by_role('textbox', name='OCR 识别结果')
        panel = page.locator('.preview-panel')
        marker = 'ClipFerry corrected 128.00'

        def open_editor():
            target.call('focus', index=0)
            assert target.call('hotkey')
            search = page.locator('.search input')
            expect(search).to_be_focused()
            search.fill('/img')
            row = page.locator('.item').filter(has=page.locator('.image-summary')).first
            row.hover()
            row.get_by_role('button', name='查看大图 (Space)').click()
            panel.get_by_role('button', name='识别文字').click()
            expect(editor.or_(panel.get_by_role('alert'))).to_be_visible(timeout=20000)
            assert editor.is_visible(), panel.inner_text()
            assert '128' in editor.input_value(), 'OCR did not recognize the fixture digits'
            editor.fill(marker)

        try:
            clipboard.call('clipboard', text='ClipFerry isolated test')
            set_test_image()
            page.wait_for_function('''async () => (await api.listClips('all', null, '/img', 0, 10))
                .some(c => c.width === 768 && c.height === 192)''', timeout=15000)
            open_editor()
            before = target.call('text')
            panel.get_by_role('button', name='仅复制', exact=True).click()
            expect(panel.get_by_role('status')).to_have_text('已复制 OCR 结果')
            assert target.call('text') == before
            copied = subprocess.check_output(['powershell.exe', '-NoProfile', '-STA', '-Command',
                                              'Get-Clipboard -Raw'], creationflags=subprocess.CREATE_NO_WINDOW)
            assert copied.strip() == marker.encode()
            page.keyboard.press('Control+Enter')
            after = wait_text(target, 0, '左' + marker + '右')
            assert after[1] == before[1]
            expect(panel).to_have_count(0)
            print('PASS: Windows OCR, edit, clipboard-only and paste at original caret', flush=True)

            open_editor()
            assert page.evaluate('api.toggleKeepOnBlur()')
            try:
                target.call('focus', index=1)
                time.sleep(.2)  # Allow the native foreground and control events to arrive.
                before = target.call('text')
                page.bring_to_front()
                panel.get_by_role('button', name='粘贴', exact=True).click()
                expect(panel.get_by_role('alert')).to_contain_text('输入位置已变化')
                expect(editor).to_have_value(marker)
                assert target.call('text') == before
                assert not page.evaluate('''async marker =>
                    (await api.listClips('all', null, marker, 0, 10)).length''', marker)
                print('PASS: target changed, both controls untouched, draft retained, no history entry')
            finally:
                page.evaluate('api.toggleKeepOnBlur()')
        finally:
            page.evaluate('api.hideWindow().catch(()=>{})')
            try:
                clipboard.call('restore-clipboard')
            finally:
                target.close()
                clipboard.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe', required=True, type=Path)
    run(parser.parse_args().probe.resolve())
