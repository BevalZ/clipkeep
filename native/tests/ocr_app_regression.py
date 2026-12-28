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
            # Give each run its own image even if this QA directory is reused.
            $bitmap.SetPixel(0, 0, [Drawing.Color]::FromArgb(255, (Get-Random -Maximum 256), (Get-Random -Maximum 256), (Get-Random -Maximum 256)))
            [Windows.Forms.Clipboard]::SetImage($bitmap)
        } finally {
            $graphics.Dispose()
            $font.Dispose()
            $bitmap.Dispose()
        }
    """], check=True, creationflags=subprocess.CREATE_NO_WINDOW)


def clipboard_text():
    return subprocess.check_output(['powershell.exe', '-NoProfile', '-STA', '-Command',
                                    'Get-Clipboard -Raw'], creationflags=subprocess.CREATE_NO_WINDOW).strip()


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
            row = page.locator(f'.item[data-id="{fixture_id}"]')
            row.hover()
            row.get_by_role('button', name='查看大图 (Space)').click()
            panel.get_by_role('button', name='识别文字').click()
            expect(editor.or_(panel.get_by_role('alert'))).to_be_visible(timeout=20000)
            assert editor.is_visible(), panel.inner_text()
            assert '128' in editor.input_value(), 'OCR did not recognize the fixture digits'
            assert 'corrected' not in editor.input_value(), 'A stale draft was restored'
            editor.fill(marker)

        try:
            clipboard.call('clipboard', text='ClipFerry isolated test')
            image_query = "api.listClips('all', null, '/img', 0, 10)"
            old_ids = {row['id'] for row in page.evaluate(image_query)}
            set_test_image()
            # Await each IPC response. The WebView may still be saving the bitmap.
            until = time.monotonic() + 15
            while time.monotonic() < until:
                matches = [row['id'] for row in page.evaluate(image_query)
                           if row['width'] == 768 and row['height'] == 192 and row['id'] not in old_ids]
                if matches:
                    fixture_id, = matches
                    break
                time.sleep(.1)
            else:
                raise AssertionError('The test image was not captured')
            open_editor()
            before = target.call('text')
            page.keyboard.press('Escape')
            page.keyboard.press('Control+Enter')
            panel.get_by_role('button', name='继续编辑').click()
            expect(editor).to_have_value(marker)
            assert not clipboard_text(), 'Recognition or comparison wrote to the clipboard'
            editor.evaluate('el => el.setSelectionRange(10, 19)')
            page.keyboard.press('Control+c')
            expect(panel.get_by_role('status')).to_have_text('已复制选区')
            assert clipboard_text() == b'corrected'
            page.keyboard.press('Control+x')
            expect(editor).to_have_value(marker.replace('corrected', ''))
            assert clipboard_text() == b'corrected'
            editor.fill(marker)
            panel.get_by_role('button', name='仅复制', exact=True).click()
            expect(panel.get_by_role('status')).to_have_text('已复制 OCR 结果')
            assert target.call('text') == before
            assert clipboard_text() == marker.encode()
            page.keyboard.press('Control+Enter')
            after = wait_text(target, 0, '左' + marker + '右')
            assert after[1] == before[1]
            expect(panel).to_have_count(0)
            print('PASS: Windows OCR, comparison, copy/cut selection, copy all and paste at original caret', flush=True)

            open_editor()
            before = target.call('text')
            recovery = marker + ' recovery'
            editor.fill(recovery)
            deadline = page.evaluate('id => api.deleteClip(id)', fixture_id)
            try:
                page.keyboard.press('Control+Enter')
                expect(panel.get_by_role('alert')).to_contain_text('原图片记录已失效')
                expect(editor).to_have_value(recovery)
                assert target.call('text') == before
                assert clipboard_text() == marker.encode()
                panel.get_by_role('button', name='仅复制', exact=True).click()
                expect(panel.get_by_role('status')).to_have_text('已复制 OCR 结果')
            finally:
                assert page.evaluate('deadline => api.undoDelete(deadline)', deadline) == 1
            assert clipboard_text() == recovery.encode()
            target.call('focus', index=1)
            expect(panel).to_have_count(0)
            assert target.call('text') == before
            print('PASS: missing source blocked paste, copy recovered draft, unpinned blur closed preview', flush=True)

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
                assert clipboard_text() == recovery.encode()
                assert not page.evaluate("""async () =>
                    (await api.listClips('all', null, 'corrected', 0, 10)).length""")
                print('PASS: target changed, both controls untouched, draft retained, no history entry')
            finally:
                page.evaluate('api.toggleKeepOnBlur()')

            # Exercise real Tauri IPC and the WAL reader without transferring
            # any of the saved text to the clipboard or the target controls.
            page.evaluate('api.hideWindow()')
            expect(panel).to_have_count(0)
            open_editor()
            before = target.call('text')
            previous_clipboard = clipboard_text()

            def hits(query):
                rows = page.evaluate("q => api.listClips('all', null, q, 0, 80)", query)
                assert all('ocrText' not in row and marker not in row['preview'] for row in rows)
                return [row['id'] for row in rows if row.get('hasOcr')]

            assert fixture_id not in hits('/ocr')
            panel.get_by_role('button', name='加入搜索', exact=True).click()
            expect(panel.get_by_role('status')).to_have_text('已加入搜索')
            assert hits('/ocr corrected') == hits('corrected') == [fixture_id]
            editor.fill('Draft only')
            panel.get_by_title('关闭', exact=True).click()
            search = page.locator('.search input')
            search.fill('/ocr corrected')
            row = page.locator(f'.item[data-id="{fixture_id}"]')
            expect(row.locator('.ocr-flag')).to_be_visible()
            row.hover()
            row.get_by_role('button', name='查看大图 (Space)').click()
            panel.get_by_role('button', name='查看文字').click()
            expect(editor).to_have_value(marker)
            editor.fill('ClipFerry receipt 302')
            panel.get_by_role('button', name='更新文字').click()
            expect(panel.get_by_role('status')).to_have_text('已更新文字')
            expect(row).to_have_count(0)
            assert not hits('/ocr corrected')
            assert hits('/ocr receipt') == [fixture_id]
            panel.get_by_role('button', name='移出搜索').click()
            expect(panel.get_by_role('status')).to_have_text('已移出搜索')
            assert fixture_id not in hits('/ocr')
            assert not page.evaluate("api.listClips('all', null, 'receipt 302', 0, 80)")
            assert any(c['id'] == fixture_id for c in page.evaluate(image_query))
            assert clipboard_text() == previous_clipboard
            assert target.call('text') == before
            print('PASS: explicit save, search, reopen, update and remove without clipboard changes', flush=True)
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
