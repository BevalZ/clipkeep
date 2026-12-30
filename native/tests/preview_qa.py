"""Test the v0.21.0 candidate with Windows UI Automation in a clean CI desktop."""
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
from focus_regression import Probe, wait_text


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

def menu_mode(label):
    # GUITHREADINFO with six window handles and the caret rectangle.
    class Gui(c.Structure):
        _fields_ = [('cbSize', c.c_uint), ('flags', c.c_uint),
                    ('handles', c.c_void_p * 6), ('caret', c.c_long * 4)]
    assert foreground()
    g=Gui()
    g.cbSize=c.sizeof(Gui)
    assert user32.GetGUIThreadInfo(0, c.byref(g))
    print(label,'flags',hex(g.flags),'focus',g.handles[1])
    return bool(g.flags & (4 | 8 | 16))

def send(events):
    assert foreground()
    inputs = (Input*len(events))(*[Input(1,Keyboard(vk,scan,flags,0,0),0) for vk,scan,flags in events])
    assert user32.SendInput(len(inputs),inputs,40) == len(inputs)
    time.sleep(.14)

def press(*codes):
    send([(key,0,0) for key in codes] + [(key,0,2) for key in reversed(codes)])

def value(control):
    return control.GetCurrentPattern(10002).QueryInterface(uia.IUIAutomationValuePattern).CurrentValue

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

def diagnose():
    if foreground():
        items = desktop().FindAll(4, client.CreateTrueCondition())
        for n in range(min(80,items.Length)):
            child = items.GetElement(n)
            print('UI',child.CurrentControlType,child.CurrentName[:70],child.CurrentHasKeyboardFocus)

def show(index):
    target.call('focus',index=index)
    before=target.call('text')
    assert target.call('status')=={'foreground':True,'field':index}
    time.sleep(.25)
    assert target.call('hotkey')
    wait('foreground',foreground)
    wait('focused search',lambda: find(50004, focused=True))
    wait('preview action',lambda: find(50000, '查看全文 / 编辑 (Space)'))
    time.sleep(.3)
    return before

def check_paste(index, before, text):
    wait('original EDIT',lambda: target.call('status')=={'foreground':True,'field':index})
    after = wait_text(target,index,'左'+text+'右')
    assert after[1-index]==before[1-index]
    time.sleep(.4)
    assert rows('SELECT content FROM clips WHERE delete_at IS NULL')==[(source,)]

def picker():
    wait('fragment picker',lambda: find(50000,'仅复制第 2 项手机'))
    assert find(50000,'仅复制第 3 项地址')
    assert find(50000,'仅复制第 4 项密钥')
    assert find(50000,'仅复制第 5 项网址')

def run():
    with launch():
        keys.call('clipboard',text=source)
        wait('insert',lambda: rows('SELECT content FROM clips WHERE delete_at IS NULL')==[(source,)])
        before=show(0)
        seq=user32.GetClipboardSequenceNumber()
        press(18,13)
        press(17,18,68)
        assert foreground()
        press(32)
        wait('text preview',lambda: find(50000,'拆分'))
        press(18,37)
        assert find(50000,'拆分')
        press(18)
        picker()
        print('PASS single Alt opened the picker in WebView2')
        press(46)
        press(17,68)
        press(17,13)
        press(17,49)
        picker()
        assert user32.GetClipboardSequenceNumber()==seq
        assert target.call('text')==before
        print('PASS adjacent modifier chords and delete did not affect clipboard, target or record')
        press(40)
        press(17,67)
        wait('copy',lambda: user32.GetClipboardSequenceNumber()!=seq)
        assert target.call('text')==before
        picker()
        press(18)
        wait('back to source',lambda: find(50000,'拆分'))
        press(18)
        picker()
        press(50)
        check_paste(0,before,phone)
        print('PASS copy kept the picker open and 2 pasted only the phone at the caret')
        before=show(1)
        press(115)
        picker()
        press(40)
        press(40)
        press(13)
        check_paste(1,before,address)
        print('PASS F4, Down, Down and Enter pasted only the address into the other control')
        before=show(0)
        press(113)
        wait('editor',lambda:find(50004,'编辑文本',True))
        assert not menu_mode('before Alt in editor')
        press(18)
        in_menu=menu_mode('after Alt in editor')
        if in_menu:
            # Dismiss an unexpected native menu so we can test the mouse independently.
            press(27)
        assert not menu_mode('before typing in editor')
        press(35)
        press(88)
        wait('editing after Alt', lambda: (ed:=find(50004,'编辑文本',True)) and
             value(ed).lower().endswith('x'))
        print('Typing worked, native menu had to be dismissed:',in_menu)
        press(27)
        wait('text preview',lambda:find(50000,'拆分'))
        click('拆分')
        picker()
        click('仅复制第 4 项密钥')
        picker()
        assert target.call('text')==before
        # Activate the actual rendered row near the copy button.
        rect=find(50000,'仅复制第 3 项地址').CurrentBoundingRectangle
        assert user32.SetCursorPos(rect.left-50,(rect.top+rect.bottom)//2)
        time.sleep(.15)
        assert foreground()
        user32.mouse_event(2,0,0,0,0)
        time.sleep(.07)
        user32.mouse_event(4,0,0,0,0)
        check_paste(0,before,address)
        assert rows('PRAGMA quick_check')==[('ok',)]
        print('PASS F2 draft, mouse copy, click paste, history and database checks')
        assert not in_menu, 'Alt took focus from editor'
        print('PASS single Alt preserved editing focus')
        keys.call('clipboard',text=source+'   ')
        wait('second entry',lambda: rows('SELECT COUNT(*) FROM clips WHERE delete_at IS NULL')==[(2,)])
        show(0)
        press(18)
        assert not menu_mode('after Alt in search')
        press(191)
        for key in 'DEDUP':
            press(ord(key))
        wait('dedup command', lambda: (ed:=find(50004,focused=True)) and value(ed).lower()=='/dedup')
        press(13)
        wait('dedup review', lambda: find(50000,'确认清理全部'))
        for _ in range(4):
            if find(50000,'确认清理全部',True):
                break
            press(9)
        assert find(50000,'确认清理全部',True)
        for combo in [(18,), (16,13), (17,13), (17,32), (16,32), (115,), (46,)]:
            press(*combo)
            assert not menu_mode('after '+str(combo))
            assert find(50000,'确认清理全部',True),combo
            assert rows('SELECT COUNT(*) FROM clips WHERE delete_at IS NULL')==[(2,)],combo
        press(27)
        wait('return to search',lambda: find(50004,focused=True))
        assert rows('SELECT COUNT(*) FROM clips WHERE delete_at IS NULL')==[(2,)]
        print('PASS Alt did not open a system menu in Search or /dedup and modified Enter/Space did not delete records')

phone='138-0000-0000'
address='上海市浦东新区示例路 2 号'
source=f'收件人：李明 手机号：{phone} 地址：{address} 密钥：DEMO-2026-abcd-1234== 网址：https://example.org/?phone=123'
target = Probe(probe,'--target')
keys = Probe(probe)
try:
    run()
finally:
    try:
        keys.call('restore-clipboard')
    finally:
        keys.close()
        target.close()
