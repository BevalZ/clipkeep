"""Test the public v0.21.0 portable EXE with Windows UI Automation in a clean CI desktop."""
import os
import shutil
import win32clipboard
import win32gui
import pywintypes
from PIL import ImageGrab
from public_assets import runner_temp, public_exe, check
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


exe = runner_temp() / 'preview-check' / 'clipkeep.exe'
probe = Path(sys.argv[1]).resolve()
assert not exe.exists() and (exe.parent / 'portable.flag').exists()
public = public_exe('0.21.0', 'portable')
shutil.copyfile(public, exe)
check(exe, '0.21.0', public.name)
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

GUI_SYSTEMMENUMODE = 0x08
MENU_FLAGS = 0x04 | GUI_SYSTEMMENUMODE | 0x10

def menu_mode(label=None):
    # GUITHREADINFO with six window handles and the caret rectangle.
    class Gui(c.Structure):
        _fields_ = [('cbSize', c.c_uint), ('flags', c.c_uint),
                    ('handles', c.c_void_p * 6), ('caret', c.c_long * 4)]
    assert foreground()
    g=Gui()
    g.cbSize=c.sizeof(Gui)
    assert user32.GetGUIThreadInfo(0, c.byref(g))
    if label:
        print(label,'flags',hex(g.flags),'focus',g.handles[1],'menu owner',g.handles[3])
    return g.flags & MENU_FLAGS

def send(events):
    assert foreground()
    inputs = (Input*len(events))(*[Input(1,Keyboard(vk,scan,flags,0,0),0) for vk,scan,flags in events])
    assert user32.SendInput(len(inputs),inputs,40) == len(inputs)
    time.sleep(.14)

def press(*codes):
    send([(key,0,0) for key in codes] + [(key,0,2) for key in reversed(codes)])

def read_copy():
    try:
        win32clipboard.OpenClipboard()
    except pywintypes.error:
        return None
    try:
        if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
            return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()


def alt_space(context):
    # The first Esc can close the dropdown but leave Windows in system menu
    # mode. Never send a blind second Esc to the app (it would close the UI).
    hwnd = user32.GetForegroundWindow()
    assert not menu_mode(context+' before Alt+Space')
    press(18, 32)
    for attempt in (1, 2):
        state = menu_mode(context+' Alt+Space')
        if not state:
            break
        assert state & GUI_SYSTEMMENUMODE and user32.GetForegroundWindow() == hwnd, context
        print(context, 'dismissing Windows system menu, Esc', attempt)
        press(27)
        deadline = time.monotonic() + (0.5 if attempt == 1 else 2)
        while menu_mode() and time.monotonic() < deadline:
            time.sleep(.05)
    assert not menu_mode(context+' after Alt+Space cleanup'), context
    assert user32.GetForegroundWindow() == hwnd, context


def screenshot(name, *, edit=False):
    # Only the synthetic foreground window on the disposable desktop.
    pid = target.process.pid if edit else app.pid
    hwnd = user32.GetForegroundWindow()
    assert keys.call('foreground-process') == pid
    image = ImageGrab.grab(bbox=win32gui.GetWindowRect(hwnd), all_screens=True)
    assert user32.GetForegroundWindow() == hwnd
    folder = runner_temp() / 'preview-evidence'
    folder.mkdir(exist_ok=True)
    image.save(folder / (name + '.png'))
    print('Screenshot', name + '.png')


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
        print('PASS portable app ready, PID',app.pid,'on isolated data')
        assert rows('PRAGMA user_version')==[(6,)]
        print('PASS schema 6')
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
    if db.exists():
        print('DB id,kind,size,favorite,pending', rows(
            'SELECT id,kind,size,favorite,delete_at IS NOT NULL FROM clips ORDER BY id'))
    if foreground():
        screenshot('failure')
        if menu_mode('failure'):
            return  # UI Automation may block while a native menu is active.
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
    print('PASS original foreground EDIT',index,'before',before[index],'after',after[index],
          'other control unchanged')
    time.sleep(.4)
    assert rows('SELECT content FROM clips WHERE delete_at IS NULL')==[(source,)]

def picker():
    wait('fragment picker',lambda: find(50000,'仅复制第 2 项手机'))
    assert find(50000,'仅复制第 3 项地址')
    assert find(50000,'仅复制第 4 项密钥')
    assert find(50000,'仅复制第 5 项网址')

def verify_filters():
    import struct
    import zlib

    def chunk(tag, payload):
        return (struct.pack('>I',len(payload)) + tag + payload +
                struct.pack('>I', zlib.crc32(tag + payload)))
    def png(edge, color):
        ihdr=struct.pack('>2I5B',edge,edge,8,2,0,0,0)
        rgb=(b'\0'+bytes(color)*edge)*edge
        return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',ihdr) +
                chunk(b'IDAT',zlib.compress(rgb,0))+chunk(b'IEND',b''))
    def type_text(text):
        send([(0,ord(ch),flag) for ch in text for flag in (4,6)])
    def favorites():
        return rows('SELECT id FROM clips WHERE favorite=1 ORDER BY id')
    assert exe.parent.parent == Path(os.environ['RUNNER_TEMP']).resolve()
    assert rows('SELECT COUNT(*) FROM clips WHERE delete_at IS NULL')==[(2,)]
    now=int(time.time()*1000)
    with closing(sqlite3.connect(db)) as conn:
        for i, edge, color in ((11,700,(25,90,165)),(12,180,(65,175,122))):
            payload=png(edge,color)
            assert (len(payload)>1024**2)==(i==11)
            tag=str(i)*32
            name=tag+'.png'
            for store, data in [('images', payload), ('thumbs', png(90,color))]:
                shard = db.parent / store / tag[:2]
                shard.mkdir(exist_ok=True)
                (shard/name).write_bytes(data)
            conn.execute("""INSERT INTO clips(id,kind,content,source,hash,size,width,height,created_at,updated_at)
                VALUES(?1,'image',?2,?3,?4,?5,?6,?6,?7,?7)""",(i,name,'sample'+str(i)+'.png',tag,len(payload),edge,now+i))
            print('Image',i,len(payload),'bytes')
        body='sample text'+'z'*1048576
        conn.execute("""INSERT INTO clips(id,kind,content,preview,hash,size,created_at,updated_at)
            VALUES(13,'text',?1,'large text','sample-text',?2,?3,?3)""",(body,len(body),now+13))
        conn.commit()
    assert not favorites()
    def query_for(first, second, count):
        press(17,70)
        press(17,65)
        type_text(first)
        time.sleep(.45)
        press(16,32)
        type_text(second)
        query=first+' '+second
        wait('full query '+query,lambda: (ed:=find(50004,focused=True)) and value(ed)==query)
        for token in [first, second]:
            wait('active filter '+token, lambda: find(50000, '移除 '+token))
        time.sleep(.55)
        def results():
            action = client.CreateAndCondition(client.CreatePropertyCondition(30003,50000),
                                               client.CreatePropertyCondition(30005,'查看大图 (Space)'))
            return (desktop().FindAll(4,action).Length == count
                    and not find(50000,'查看全文 / 编辑 (Space)'))
        wait('image count '+query, results)
        print('PASS full query',query,'active chips=2, images=',count,'texts=0')

    def select(label, wanted):
        press(17,83)
        wait('expected favorite record for '+label,lambda: favorites()==wanted)
        time.sleep(.45)
        assert favorites()==wanted
        print('PASS Ctrl+S',label,'favorite ids',favorites())

    for label, first, second, wanted in [
            ('large', '/img', '/size>1MB', [(11,)]),
            ('reverse', '/size>1MiB', '/img', []),
            ('small', '/img', '/size<1MB', [(12,)])]:
        query_for(first,second,1)
        select(first+' '+second,wanted)
        screenshot('filter-' + label)

    query_for('/img','/size>1KB',2)
    press(40)
    select('Down to large image #11',[(11,), (12,)])
    screenshot('filter-down')
    press(38)
    select('Up to small image #12',[(11,)])
    screenshot('filter-up')
    assert rows('SELECT COUNT(*) FROM clips WHERE delete_at IS NULL')==[(5,)]
    assert rows('PRAGMA quick_check')==[('ok',)]
    print('PASS combined image and size filters, both orders, large text excluded')


def run():
    with launch():
        keys.call('clipboard',text=source)
        wait('insert',lambda: rows('SELECT content FROM clips WHERE delete_at IS NULL')==[(source,)])
        before=show(0)
        seq=user32.GetClipboardSequenceNumber()
        original=rows('SELECT * FROM clips ORDER BY id')
        press(18,13)
        assert not menu_mode('list after Alt+Enter')
        press(17,18,68)
        alt_space('list')
        assert foreground() and find(50004, focused=True)
        assert not find(50000,'拆分')
        assert target.call('text')==before
        assert rows('SELECT * FROM clips ORDER BY id')==original
        print('PASS list Alt+Enter, Ctrl+Alt+D and Alt+Space, no paste, delete or preview')
        press(32)
        wait('text preview',lambda: find(50000,'拆分'))
        for combo in [(18,37),(18,13),(17,18,68)]:
            press(*combo)
            assert find(50000,'拆分'), combo
        alt_space('preview')
        assert find(50000,'拆分')
        assert target.call('text')==before and user32.GetClipboardSequenceNumber()==seq
        assert rows('SELECT * FROM clips ORDER BY id')==original
        print('PASS preview Alt+Left, Alt+Enter, Ctrl+Alt+D, Alt+Space, no split')
        press(18)
        picker()
        print('PASS single Alt opened the picker in WebView2')
        screenshot('split')
        press(46)
        press(17,68)
        press(17,13)
        press(17,49)
        picker()
        assert user32.GetClipboardSequenceNumber()==seq
        assert target.call('text')==before
        assert rows('SELECT * FROM clips ORDER BY id')==original
        print('PASS picker Delete, Ctrl+D, Ctrl+Enter, Ctrl+1, clipboard, target and record unchanged')
        press(40)
        press(17,67)
        wait('copy',lambda: user32.GetClipboardSequenceNumber()!=seq)
        wait('copied phone',lambda: read_copy()==phone)
        assert target.call('text')==before
        picker()
        press(18)
        wait('back to source',lambda: find(50000,'拆分'))
        press(18)
        picker()
        press(50)
        check_paste(0,before,phone)
        screenshot('phone-caret', edit=True)
        print('PASS copy kept the picker open and 2 pasted only the phone at the caret')
        before=show(1)
        press(115)
        picker()
        press(40)
        press(40)
        press(13)
        check_paste(1,before,address)
        screenshot('address-caret', edit=True)
        print('PASS F4, Down, Down and Enter pasted only the address into the other control')
        before=show(0)
        press(113)
        wait('editor',lambda:find(50004,'编辑文本',True))
        assert not menu_mode('before Alt in editor')
        press(18)
        assert not menu_mode('after Alt in editor'), 'Alt took focus from editor'
        press(35)
        press(88)
        wait('editing after Alt', lambda: (ed:=find(50004,'编辑文本',True)) and
             value(ed).lower().endswith('x'))
        print('PASS single Alt preserved editing focus and typing')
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
        assert find(50000,'确认清理全部',True).CurrentIsEnabled
        saved=rows('SELECT * FROM clips ORDER BY id')
        assert len(saved)==2
        for name, combo in [('Alt',(18,)), ('Shift+Enter',(16,13)), ('Ctrl+Enter',(17,13)),
                            ('Alt+Enter',(18,13)), ('Ctrl+Space',(17,32)), ('Shift+Space',(16,32)),
                            ('Alt+Space',(18,32)), ('F4',(115,)), ('Delete',(46,)), ('Ctrl+D',(17,68))]:
            if name=='Alt+Space':
                alt_space('dedup')
            else:
                press(*combo)
            assert not menu_mode('after '+name)
            assert find(50000,'确认清理全部',True).CurrentIsEnabled,name
            assert rows('SELECT * FROM clips ORDER BY id')==saved,name
            print('PASS focused dedup confirmation',name,'both rows unchanged')
        screenshot('dedup')
        press(27)
        wait('return to search',lambda: find(50004,focused=True))
        assert rows('SELECT * FROM clips ORDER BY id')==saved
        print('PASS /dedup Esc, two complete records intact')
        assert foreground() and user32.SetCursorPos(1,1)
        verify_filters()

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
