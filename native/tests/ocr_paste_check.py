"""Test the v0.18.2 portable EXE with Windows UI Automation in a clean CI desktop."""
import os
from pathlib import Path
from contextlib import closing, contextmanager
import ctypes as c
import sqlite3
import subprocess
import sys
import time
from comtypes.client import GetModule, CreateObject
from comtypes import COMError
from focus_regression import Probe
from ocr_app_regression import set_test_image


assert os.environ.get('GITHUB_ACTIONS') == 'true' and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
exe = Path(sys.argv[1]).resolve()
assert exe.parent.parent == Path(os.environ['RUNNER_TEMP']).resolve()
probe = Path(sys.argv[2]).resolve()
db = exe.parent / 'data' / 'clipkeep.db'
log = db.with_name('hotkey-diagnostics.log')
uia = GetModule('UIAutomationCore.dll')
client = CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
user32 = c.windll.user32
user32.SetProcessDPIAware()
user32.GetForegroundWindow.restype = c.c_void_p
user32.GetClipboardSequenceNumber.restype = c.c_uint
dims = '768×192'
mode = os.environ.get('TEST_INPUT','keyboard')
assert mode in ('keyboard','mouse')
print('Preview navigation mode:',mode)

class Keyboard(c.Structure):
    _fields_ = [('vk', c.c_ushort), ('scan', c.c_ushort), ('flags', c.c_uint),
                ('time', c.c_uint), ('info', c.c_size_t)]

class Input(c.Structure):
    _fields_ = [('kind', c.c_uint), ('keyboard', Keyboard), ('padding', c.c_uint64)]

assert c.sizeof(Input) == 40

def wait(label, condition, timeout=12):
    until = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < until:
        try:
            result = condition()
            if result:
                return result
        except (COMError, sqlite3.OperationalError, OSError) as err:
            last_error = err
        time.sleep(.15)
    raise AssertionError((label, last_error))

def rows(sql):
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as con:
        return con.execute(sql).fetchall()

def image():
    return rows("SELECT id,size,content FROM clips WHERE kind='image' AND width=768 AND height=192 AND delete_at IS NULL")

def body():
    return rows('SELECT clip_id,body FROM image_ocr')

def foreground():
    return keys.call('foreground-process') == app.pid

def desktop():
    assert foreground(), 'Only inspect the tested application'
    return client.ElementFromHandle(user32.GetForegroundWindow())

def find(kind=None, name=None, focused=False):
    terms = []
    if name:
        terms.append(client.CreatePropertyCondition(30005, name))
    if kind:
        terms.append(client.CreatePropertyCondition(30003, kind))
    if focused:
        terms.append(client.CreatePropertyCondition(30008, True))
    cond = terms[0]
    for term in terms[1:]:
        cond = client.CreateAndCondition(cond, term)
    return desktop().FindFirst(4, cond)

def diagnose():
    print('Test image and OCR data:',image(),body())
    if not foreground():
        print('No longer in foreground')
        return
    children = desktop().FindAll(4, client.CreateTrueCondition())
    for i in range(min(90, children.Length)):
        item = children.GetElement(i)
        if item.CurrentControlType == 50004:
            try:
                print('Field',value(item))
            except COMError:
                pass
        if item.CurrentName or item.CurrentHasKeyboardFocus:
            print(item.CurrentControlType, (item.CurrentName or '')[:90], 'focused' if item.CurrentHasKeyboardFocus else '')

def send(events):
    assert foreground()
    inputs = (Input*len(events))(*[Input(1,Keyboard(vk,scan,flags,0,0),0) for vk,scan,flags in events])
    assert user32.SendInput(len(inputs),inputs,40) == len(inputs)
    time.sleep(.14)

def press(*codes):
    send([(key,0,0) for key in codes] + [(key,0,2) for key in reversed(codes)])

def value(control):
    return control.GetCurrentPattern(10002).QueryInterface(uia.IUIAutomationValuePattern).CurrentValue

def fill(content):
    wait('focused edit field',lambda: find(50004,focused=True))
    press(17,65)
    send([(0,ord(char),flag) for char in content for flag in (4,6)])
    print('Checking input', content)
    wait('entered '+content,lambda: (item:=find(50004,focused=True)) and value(item)==content)

def activate(name):
    wait('available button '+name, lambda: (item:=find(50000,name)) and item.CurrentIsEnabled)
    if mode=='mouse':
        click(name)
        return
    for _ in range(12):
        if find(50000,name,True):
            print('Keyboard activate',name)
            press(13)
            return
        press(9)
    raise AssertionError('Tab did not reach '+name)

def click(name):
    def enabled():
        item=find(50000,name)
        return item if item and item.CurrentIsEnabled and not item.CurrentIsOffscreen else None
    item=wait('mouse target '+name,enabled)
    rect=item.CurrentBoundingRectangle
    x=(rect.left+rect.right)//2
    y=(rect.top+rect.bottom)//2
    assert foreground()
    print('Physical click',name,x,y)
    assert user32.SetCursorPos(x,y)
    time.sleep(.18)
    assert foreground()
    user32.mouse_event(2,0,0,0,0)
    time.sleep(.07)
    user32.mouse_event(4,0,0,0,0)
    time.sleep(.3)

def image_card():
    item = find(50007)
    return item and dims in (item.CurrentName or '').replace(' ', '') and find(50000, '查看大图 (Space)')

def wait_card():
    wait('image card for '+dims, image_card)
    print('PASS: expected dimensions on the image history card')

def search_box():
    item = find(50004,focused=True)
    return item and '空格组合关键词' in (item.CurrentName or '') and not find(50026,'OCR 文字预览') and not find(50026,'图片预览')

def editor():
    return find(50004,'OCR 识别结果',True)

@contextmanager
def launch():
    global app
    log.unlink(missing_ok=True)
    print('Launch portable')
    app = subprocess.Popen([str(exe),'--minimized'])
    try:
        def ready():
            if app.poll() is not None:
                raise RuntimeError('Portable process exited prematurely')
            return db.exists() and b'hook-installed' in log.read_bytes()
        wait('portable app ready', ready,30)
        time.sleep(2)
        yield
    except Exception:
        try:
            diagnose()
        except Exception as err:
            print('UI Automation diagnostic error',err)
        raise
    finally:
        if log.exists():
            for line in log.read_text().splitlines()[-20:]:
                if 'hook-events=' not in line: print('App log',line)
        if app.poll() is None:
            app.terminate()
        app.wait(timeout=10)
        time.sleep(1)

def check_clipboard(expected):
    # Only sample CF_UNICODETEXT from this disposable desktop after our write.
    kernel = c.windll.kernel32
    user32.GetClipboardData.restype = c.c_void_p
    kernel.GlobalLock.restype = c.c_void_p
    wait('clipboard read', lambda: user32.OpenClipboard(None))
    try:
        handle = c.c_void_p(user32.GetClipboardData(13))
        assert handle
        data = kernel.GlobalLock(handle)
        assert data
        try:
            assert c.wstring_at(data) == expected, 'unexpected clipboard text'
        finally:
            kernel.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def restore_wait(index, when, expected, replacement):
    assert target.call('selection', index=index) == [1, 1]
    before=target.call('text')
    received=target.call('paste-count')
    seq=user32.GetClipboardSequenceNumber()
    assert keys.call('modifier',down=True)
    try:
        started=time.monotonic()
        assert keys.call('submit',method='enter')
        until=started+2
        while time.monotonic()<until:
            if user32.GetClipboardSequenceNumber()!=seq and target.call('status')=={'foreground':True,'field':index}:
                break
            time.sleep(.004)
        else:
            raise AssertionError('No foreground return for '+when)
        assert user32.GetAsyncKeyState(17) & 0x8000
        assert target.call('text')==before
        after_write=user32.GetClipboardSequenceNumber()
        if replacement:
            keys.call('clipboard',text=replacement)
            assert user32.GetClipboardSequenceNumber()!=after_write
        elapsed=round(1000*(time.monotonic()-started))
        assert elapsed<440,elapsed
        held_seq = user32.GetClipboardSequenceNumber()
    finally:
        assert keys.call('modifier',down=False)
    time.sleep(.8)
    after=target.call('text')
    assert user32.GetClipboardSequenceNumber()==held_seq
    assert target.call('status')=={'foreground':True,'field':index}
    check_clipboard(replacement or expected)
    assert after[1-index]==before[1-index]
    outcome=('unchanged' if after==before else 'substituted' if replacement and after[index]=='左'+replacement+'右' else 'selected' if after[index]=='左'+expected+'右' else 'other')
    print('PROBE',when, 'field',index,'replacement',bool(replacement),'held ms',elapsed,'result',outcome,flush=True)
    if replacement:
        assert outcome=='unchanged'
        assert target.call('paste-count') == received
        assert target.call('selection',index=index) == [1,1]
        assert target.call('hotkey')
        wait('app displaying cancellation', foreground)
        wait('cancelled warning',lambda:find(name='剪贴板已变化，已取消自动粘贴，请重新选择'))
        print('PASS: guard warning on reopen, no Ctrl+V and replacement preserved',flush=True)
        press(27)
        wait('original control',lambda:target.call('status')=={'foreground':True,'field':index})
    else:
        assert outcome=='selected'
        assert target.call('paste-count') == received+1

def run():
    keys.call('clipboard',text='ClipFerry QA')
    with launch():
        for attempt in range(3):
            try:
                set_test_image()
                break
            except subprocess.CalledProcessError:
                if attempt == 2:
                    raise
                print('Retrying the synthetic image fixture',flush=True)
                time.sleep(1)
        wait('image persisted',image)
        marker='ClipFerrySample284'
        keys.call('clipboard',text=marker)
        wait('text persisted',lambda:rows("SELECT id FROM clips WHERE content='ClipFerrySample284'"))
        for index, replacement in ((0, None), (1, 'ExternalNewText1'), (0, marker), (1, None)):
            target.call('focus',index=index)
            time.sleep(.3)
            assert target.call('hotkey')
            wait('app', foreground)
            wait('search',search_box)
            fill(marker)
            wait('one row',lambda:find(name='1 条') and find(name=marker))
            restore_wait(index,'same-text' if replacement==marker else 'text',marker,replacement)
        for index, replacement in ((0, 'ExternalOCR0'), (1, None), (1, 'ExternalOCR1'), (0, None)):
            target.call('focus',index=index)
            time.sleep(.3)
            assert target.call('hotkey')
            wait('app', foreground)
            wait('search',search_box)
            fill('/img')
            wait_card()
            press(17,32)
            activate('识别文字')
            assert '128' in value(wait('editor',editor,25))
            text='ClipFerryOCR'+str(index)
            fill(text)
            restore_wait(index,'OCR',text,replacement)
        assert not rows("SELECT id FROM clips WHERE kind='text' AND content LIKE 'ClipFerryOCR%'")
        assert body()==[], 'OCR draft was saved'
        assert rows('PRAGMA integrity_check')==[('ok',)]
        print('PASS: paired control and replacement cases, no captured OCR')

target = Probe(probe, '--target')
keys = Probe(probe)
try:
    run()
finally:
    try:
        keys.call('restore-clipboard')
    finally:
        target.close()
        keys.close()
