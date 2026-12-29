"""Observe real startup, clipboard capture, and data continuity during an NSIS upgrade."""
import os
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

assert os.environ.get('GITHUB_ACTIONS') == 'true'
assert os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
db = Path(os.environ['TEST_DB']).resolve()
assert db.parent == Path(os.environ['APPDATA']).resolve()/'com.clipkeep.clipboard'
log = db.with_name('hotkey-diagnostics.log')
marker = 'ClipFerry isolated upgrade marker'
second = 'ClipFerry verified after upgrade'
before = Path(os.environ['RUNNER_TEMP'])/'upgrade'/'record-before.txt'


def wait(label, fn, seconds):
    start = time.monotonic()
    last = None
    while time.monotonic()-start < seconds:
        try:
            result = fn()
            if result:
                print(f'PASS {label}, waited {time.monotonic()-start:.2f}s')
                return result
        except (OSError,sqlite3.OperationalError) as exc:
            last = exc
        time.sleep(.2)
    raise AssertionError((label, last, db.exists(), log.exists()))


def read(sql, *args):
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=1)) as con:
        return con.execute(sql, args).fetchall()


def ready():
    return (db.is_file() and log.is_file() and b'hook-installed' in log.read_bytes()
            and read("SELECT name FROM sqlite_master WHERE name='image_ocr'")==[('image_ocr',)])


def records(text):
    return read('SELECT id,content,updated_at FROM clips WHERE content=? AND delete_at IS NULL', text)


mode = sys.argv[1]
if mode == 'ready':
    wait('application started with database and hotkey hook', ready, 80)
    time.sleep(1)
elif mode == 'before':
    previous, = wait('previous release captured the test text', lambda: records(marker), 20)
    before.write_text(repr(previous), encoding='utf-8')
elif mode == 'after':
    updated, = wait('new release captured the test text', lambda: records(second), 20)
    previous, = records(marker)
    assert repr(previous) == before.read_text(encoding='utf-8')
    assert previous[0] != updated[0]
    assert read('SELECT count(*) FROM image_ocr') == [(0,)]
    assert read('PRAGMA integrity_check') == [('ok',)]
    print('PASS automatic restart, original ID, text and timestamp intact, distinct new capture, OCR table and SQLite integrity OK')
else:
    raise AssertionError(mode)
