"""Synthetic history for the disposable P3 installer desktop."""
from contextlib import closing
import ctypes as c
import io
import sqlite3
import time

from PIL import Image
import pywintypes
import win32clipboard

import notes_qa as ui
from public_assets import digest


class Keyboard(c.Structure):
    _fields_ = [('vk', c.c_ushort), ('scan', c.c_ushort), ('flags', c.c_uint),
                ('time', c.c_uint), ('info', c.c_size_t)]


class Input(c.Structure):
    _fields_ = [('kind', c.c_uint), ('keyboard', Keyboard), ('padding', c.c_uint64)]


def send(events):
    assert ui.active() and c.sizeof(Input) == 40
    inputs = (Input * len(events))(*[Input(1, Keyboard(*e, 0, 0), 0) for e in events])
    assert ui.user32.SendInput(len(inputs), inputs, 40) == len(inputs)
    time.sleep(.15)


def press(*codes):
    send([(key, 0, 0) for key in codes] + [(key, 0, 2) for key in reversed(codes)])


def value(control):
    pattern = control.GetCurrentPattern(10002).QueryInterface(ui.uia.IUIAutomationValuePattern)
    return pattern.CurrentValue.replace('\r\n', '\n')


def check_search(term, body, label):
    query = '/ocr ' + term
    press(17, 70)
    press(17, 65)
    send([(0, ord(ch), flag) for ch in query for flag in (4, 6)])
    ui.wait('full query ' + query,
            lambda: (field := ui.find(kind=50004, focus=True)) and value(field) == query)
    ui.wait('OCR filter', lambda: ui.find('移除 /ocr'))
    time.sleep(.6)

    def images():
        action = ui.client.CreatePropertyCondition(30005, '查看大图 (Space)')
        return (ui.desktop().FindAll(4, action).Length == 1
                and not ui.find('查看全文 / 编辑 (Space)'))

    ui.wait('single image in ' + query, images)
    # With a keyword in the focused query, Space continues text entry.
    ui.click('查看大图 (Space)')
    ui.click('查看文字')
    editor = ui.wait('saved OCR editor', lambda: ui.find('OCR 识别结果', kind=50004))
    actual = value(editor)
    assert actual == body, (actual, body)
    ui.screenshot(label + '-ocr')
    ui.submit('escape')
    ui.wait('image preview', lambda: ui.find('返回 (Esc / Space)'))
    ui.submit('escape')
    ui.search()
    if value(ui.find(kind=50004, focus=True)):
        ui.submit('escape')
    ui.search()
    assert not value(ui.find(kind=50004, focus=True))
    print('PASS', label, query, 'one image, exact saved text including whitespace')


def set_bitmap(color):
    buf = io.BytesIO()
    Image.new('RGB', (800, 300), color).save(buf, 'BMP')

    def opened():
        try:
            win32clipboard.OpenClipboard()
            return True
        except pywintypes.error:
            return False

    ui.wait('clipboard', opened)
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, buf.getvalue()[14:])
    finally:
        win32clipboard.CloseClipboard()


def read(sql, *args):
    with closing(sqlite3.connect(ui.db.as_uri() + '?mode=ro', uri=True, timeout=2)) as con:
        return con.execute(sql, args).fetchall()


class History:
    def __init__(self, record):
        self.record = record
        self.rows = []
        self.images = {}
        self.bodies = {}

    def capture_text(self, label):
        marker = 'ClipFerry P3 ' + label + ' 文字保留'
        ui.keys.call('clipboard', text=marker)
        ui.wait('new clipboard capture', lambda: read(
            "SELECT id FROM clips WHERE kind='text' AND content=?", marker))
        self.check(label, extra_text=marker)

    def seed(self):
        self.capture_text('initial')
        for i, body in enumerate(['  校正 50%_A\n票据 1708  ', '回退后补录的文字'], 1):
            color = (i, 120, 210)
            set_bitmap(color)

            def captured():
                rows = read("SELECT id,content FROM clips WHERE kind='image' ORDER BY id")
                return rows[-1] if len(rows) == i else None

            clip, name = ui.wait('captured bitmap', captured)
            assert clip not in self.images
            # The public EXE creates the image, thumbnail and history row. Seed only
            # saved OCR metadata and the favorite flag, without using an OCR engine.
            with closing(sqlite3.connect(ui.db.as_uri() + '?mode=rw', uri=True)) as con:
                with con:
                    if i == 1:
                        con.execute("UPDATE clips SET favorite=1,fav_at=updated_at WHERE id=?", (clip,))
                    con.execute('INSERT INTO image_ocr(clip_id,body) VALUES (?,?)', (clip, body))
            self.bodies[clip] = body
            self.images[clip] = self.files(name, color)
            self.check('seed-image-' + str(i), extra_image=clip)

    @staticmethod
    def files(name, color):
        assert len(name) == 68 and name.endswith('.png') and name[:-4].isalnum()
        files = {}
        for folder, size in [('images', (800, 300)), ('thumbs', (640, 240))]:
            path = ui.data / folder / name[:2] / name
            with Image.open(path) as im:
                assert im.format == 'PNG' and im.size == size
                assert im.convert('RGBA').tobytes() == bytes((*color, 255)) * (size[0] * size[1])
            files[folder] = [path.stat().st_size, digest(path)]
        return files

    def check(self, label, *, extra_text=None, extra_image=None):
        with closing(sqlite3.connect(ui.db.as_uri() + '?mode=ro', uri=True)) as con:
            con.execute('BEGIN')
            assert con.execute('PRAGMA user_version').fetchone() == (6,)
            assert con.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
            assert not con.execute('PRAGMA foreign_key_check').fetchall()
            rows = con.execute('''SELECT id,kind,content,hash,width,height,size,favorite,fav_at,
                created_at,updated_at,use_count,source,delete_at FROM clips ORDER BY id''').fetchall()
            bodies = dict(con.execute('SELECT clip_id,body FROM image_ocr'))
            totals, = con.execute('SELECT ordinary_bytes,protected_bytes FROM storage_totals')
        assert bodies == self.bodies, (label, bodies)
        assert rows[:len(self.rows)] == self.rows, (label, self.rows, rows)
        assert len(rows) == len(self.rows) + int(extra_text is not None or extra_image is not None)
        if extra_text is not None:
            assert rows[-1][1:3] == ('text', extra_text)
        if extra_image is not None:
            assert rows[-1][:2] == (extra_image, 'image')
        assert [r[0] for r in rows if r[1] == 'image'] == list(self.images)
        sizes = [0, 0]
        for row in rows:
            clip, kind, content, key, w, h, size, favorite = row[:8]
            assert row[-1] is None
            if kind == 'image':
                i = list(self.images).index(clip) + 1
                assert (w, h, favorite, content) == (800, 300, int(i == 1), key + '.png')
                files = self.files(content, (i, 120, 210))
                assert files == self.images[clip]
                assert size == files['images'][0] + len(bodies[clip].encode())
            else:
                assert kind == 'text' and size == len(content.encode())
            sizes[favorite] += size
        assert totals == tuple(sizes), (totals, sizes)
        self.rows = rows
        self.record('database', phase=label, ids=[r[0] for r in rows], rows=rows, images=self.images,
                    saved_ocr=bodies, ordinary=sizes[0], protected=sizes[1], schema=6,
                    foreign_key_check=[], integrity_check='ok')

    def search(self, label, both=False):
        for (clip, body), term in zip(self.bodies.items(), ('1708', '补录'), strict=True):
            check_search(term, body, label + '-' + str(clip))
            self.record('search', phase=label, clip=clip, query='/ocr ' + term, exact=True)
            if not both:
                break
        self.check(label + '-after-search')
