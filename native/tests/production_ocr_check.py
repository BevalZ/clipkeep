"""Isolated, disposable Windows CI desktop. Exercise the public executable with native controls."""
from pathlib import Path
import os
import sys
import time
import sqlite3

from ready import observe, diagnose, wait_card
from focus_regression import Probe, wait_text
from ocr_app_regression import set_test_image, clipboard_text


def check(probe, app_id, database):
    assert os.environ.get('GITHUB_ACTIONS') == 'true'
    page = observe()
    fixture = Probe(probe, '--target')
    keyboard = Probe(probe)
    def key(method):
        assert keyboard.call('foreground-process') == app_id, f'Lost app focus before {method}'
        assert keyboard.call('submit', method=method)
        time.sleep(.12)

    try:
        keyboard.call('clipboard', text='Isolated OCR fixture')
        time.sleep(.3)
        set_test_image()
        end=time.monotonic()+15
        while time.monotonic()<end:
            with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as connection:
                if connection.execute("SELECT count(*) FROM clips WHERE kind='image' AND width=768 AND height=192 AND delete_at IS NULL").fetchone()[0]:
                    print("PASS: synthetic image stored before testing OCR",flush=True)
                    break
            time.sleep(.1)
        else:
            raise RuntimeError("The image was not captured")
        fixture.call('focus', index=0)
        before=fixture.call('text')
        assert fixture.call('hotkey')
        end = time.monotonic() + 5
        while keyboard.call('foreground-process') != app_id and time.monotonic() < end:
            time.sleep(.025)
        wait_card(page,'image')
        key('space')
        page.wait_for_function("document.querySelector('.preview-image')?.naturalWidth > 0",timeout=10000)
        diagnose(page,'image preview')
        for step in range(5):
            key('tab')
        key('enter')
        page.wait_for_function("document.querySelector('.preview-editor')?.value.includes('128')",timeout=18000)
        diagnose(page,'after OCR')
        end=time.monotonic()+15
        while time.monotonic()<end:
            time.sleep(.5)
            key('select')
            key('copy')
            if b'128' in clipboard_text():
                break
        else:
            raise RuntimeError('Did not copy the recognized fixture amount')
        assert fixture.call('text') == before
        print('PASS: opened production preview by keyboard and copied recognized amount without pasting',flush=True)
        key('select')
        key('x')
        key('escape')
        key('confirm')
        time.sleep(.4)
        assert fixture.call('text') == before
        for step in range(5):
            key('tab')
        key('enter')
        time.sleep(.35)
        key('confirm')
        after=wait_text(fixture,0,'左x右')
        assert after[1] == before[1]
        time.sleep(.6)
        assert database.is_file()
        with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as connection:
            assert connection.execute("SELECT count(*) FROM clips WHERE kind='image'").fetchone()[0] >= 1
            assert connection.execute("SELECT count(*) FROM clips WHERE kind='text' AND (content='x' OR content LIKE '%128%')").fetchone()[0] == 0
        print('PASS: original image stored, OCR and correction absent in the test database',flush=True)
        print('PASS: compared image, resumed correction and pasted only the correction to the original control',flush=True)
    finally:
        diagnose(page, "OCR end")
        try:
            keyboard.call('restore-clipboard')
        finally:
            fixture.close()
            keyboard.close()

if __name__=='__main__':
    check(Path(sys.argv[1]).resolve(),int(sys.argv[2]),Path(sys.argv[3]).resolve())
