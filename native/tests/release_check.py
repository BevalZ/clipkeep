"""Test the Windows candidate with Windows UI Automation in a clean CI desktop."""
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
dims = '257×113'
channel=os.environ['TEST_BROWSER']
file_mode=os.environ['TEST_FILE_MODE']
assert channel in ('chromium','msedge') and file_mode in ('off','on')
print('Browser channel:',channel)
print('Offer image file:',file_mode=='on')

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
    return rows("SELECT id,size,content FROM clips WHERE kind='image' AND width=257 AND height=113 AND delete_at IS NULL")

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
    # The WebView can report focus before its search field accepts input.
    # Wait for the history to render and click inside the actual search field.
    def ready():
        item=find(50004,focused=True)
        if (item and '空格组合关键词' in (item.CurrentName or '') and item.CurrentIsEnabled
                and not item.CurrentIsOffscreen and find(50007)):
            return item
    box=wait('rendered search and history',ready).CurrentBoundingRectangle
    assert box.right>box.left and box.bottom>box.top
    assert foreground() and user32.SetCursorPos((box.left+box.right)//2,(box.top+box.bottom)//2)
    time.sleep(.1)
    assert foreground()
    user32.mouse_event(2,0,0,0,0)
    time.sleep(.05)
    user32.mouse_event(4,0,0,0,0)
    wait('empty focused search',lambda: (item:=ready()) and value(item)=='')
    send([(0,ord(char),flag) for char in content for flag in (4,6)])
    print('Checking input', content)
    wait('entered '+content,lambda: (item:=find(50004,focused=True)) and value(item)==content)

def image_card():
    item = find(50007)
    return item and dims in (item.CurrentName or '').replace(' ', '') and find(50000, '查看大图 (Space)')

def wait_card():
    wait('image card for '+dims, image_card)
    print('PASS: expected dimensions on the image history card')

def search_box():
    item = find(50004,focused=True)
    return item and '空格组合关键词' in (item.CurrentName or '') and not find(50026,'OCR 文字预览') and not find(50026,'图片预览')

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


def select_item(query, menu=None, *, after_cancel):
    time.sleep(.3)
    assert keys.call('hotkey')
    wait('application foreground', foreground)
    if after_cancel:
        wait('guard warning',lambda:find(name='剪贴板已变化，已取消自动粘贴，请重新选择'))
        print('PASS: guard warning on reopen')
    wait('search field', search_box)
    fill(query)
    wait('one match', lambda: find(name='1 条') and find(50007))
    if query=='/img':
        wait_card()
    else:
        # The list item is named by its tooltip. WebView2 reports the highlighted
        # query and the rest of the text as separate text descendants.
        def text_row():
            row=find(50007)
            if not row:
                return False
            texts=row.FindAll(4,client.CreatePropertyCondition(30003,50020))
            label=''.join(texts.GetElement(i).CurrentName or '' for i in range(texts.Length))
            return marker.replace(' ', '') in label.replace(' ', '')
        wait('row with complete test text', text_row)
    if not menu:
        return
    # Right click the actual result, then use a real left click while holding Ctrl.
    rect=find(50007).CurrentBoundingRectangle
    assert foreground() and user32.SetCursorPos(rect.left+35, rect.top+15)
    time.sleep(.15)
    user32.mouse_event(8,0,0,0,0)
    user32.mouse_event(16,0,0,0,0)
    button=wait(menu, lambda:find(50000,menu))
    rect=button.CurrentBoundingRectangle
    assert button.CurrentIsEnabled and not button.CurrentIsOffscreen
    assert user32.SetCursorPos((rect.left+rect.right)//2,(rect.top+rect.bottom)//2)
    time.sleep(.2)
    assert foreground()

def text_rows():
    return rows("SELECT id,content,delete_at FROM clips WHERE content LIKE 'CheckClipFerry172%'")

def rapid_search(page, delays=(0,0,5,5,15,15,30,30,60,60,120,120,240,240,0,0,0,0,1,1,2,2,3,3,4,4,5,5,0,0,0,0), offset=0):
    """Type once the visible panel owns foreground, without polling the WebView."""
    from ctypes import wintypes as wt
    class GUI(c.Structure):
        _fields_ = [('size',wt.DWORD),('flags',wt.DWORD),('active',wt.HWND),
                    ('focus',wt.HWND),('others',wt.HWND*4),('rect',wt.RECT)]
    user32.IsWindowVisible.argtypes=[wt.HWND]
    user32.GetWindowThreadProcessId.argtypes=[wt.HWND,c.POINTER(wt.DWORD)]
    user32.GetClassNameW.argtypes=[wt.HWND,wt.LPWSTR,c.c_int]
    def panel():
        h=user32.GetForegroundWindow()
        pid=wt.DWORD()
        return (h and user32.IsWindowVisible(h) and
                user32.GetWindowThreadProcessId(h,c.byref(pid)) and pid.value==app.pid)
    def control():
        gui=GUI()
        gui.size=c.sizeof(gui)
        cls=c.create_unicode_buffer(120)
        if user32.GetGUIThreadInfo(0,c.byref(gui)) and gui.focus:
            user32.GetClassNameW(gui.focus,cls,120)
        return cls.value or 'none'
    page.set_content('<meta charset="utf-8"><input id="src" value="左右">')
    page.bring_to_front()
    page.evaluate('''() => {
        const field=document.getElementById('src');
        field.focus();
        field.setSelectionRange(1, 1);
        window.pastes=0;
        document.addEventListener('paste', () => window.pastes++);
    }''')
    page.wait_for_function("document.hasFocus()")
    def browser_active():
        h=user32.GetForegroundWindow()
        cls=c.create_unicode_buffer(120)
        if not h or foreground(): return False
        user32.GetClassNameW(h,cls,120)
        return h if cls.value.startswith('Chrome_WidgetWin') else False
    browser=wait('actual browser foreground',browser_active)
    assert browser and not foreground()
    seq=user32.GetClipboardSequenceNumber()
    def toggle():
        # Exercise Windows default Win+V with the foreground browser or app only.
        assert panel() or user32.GetForegroundWindow()==browser
        keys=[(0x5b,1), (0x56,0), (0x56,2), (0x5b,3)]
        inputs=(Input*len(keys))(*[Input(1,Keyboard(vk,0,flags,0,0),0) for vk,flags in keys])
        return user32.SendInput(len(inputs),inputs,40)==len(inputs)
    failures=0
    # Two fresh profiles per browser. Use realistic inter-key gaps in one
    # and send whole bursts in the other. Synthetic page, no real documents.
    gap=0.035 if file_mode=='off' else 0
    for i,delay in enumerate(delays):
        query='/img' if (i+offset)%2==0 else 'ferry172'
        scans=[user32.MapVirtualKeyW(191 if ch=='/' else ord(ch.upper()),0) for ch in query]
        assert all(0<code<128 for code in scans)
        pairs=[[(0,s,flag) for flag in (8,10)] for s in scans]
        batches=pairs if gap else [sum(pairs,[])]
        prepared=[(Input*len(events))(*[Input(1,Keyboard(vk,scan,flags,0,0),0)
                                         for vk,scan,flags in events]) for events in batches]
        time.sleep(.2)
        assert user32.GetForegroundWindow()==browser
        start=time.perf_counter()
        assert toggle()
        while not panel():
            assert time.perf_counter()-start<4
            time.sleep(.001)
        shown=time.perf_counter()
        if delay:
            time.sleep(delay/1000)
        cls=control()
        first=time.perf_counter()
        for j,batch in enumerate(prepared):
            if j: time.sleep(gap)
            assert panel()
            assert user32.SendInput(len(batch),batch,40)==len(batch)
        time.sleep(.38)
        wait('visible search',lambda:find(50004))
        box=find(50004)
        actual=value(box)
        focused=bool(box.CurrentHasKeyboardFocus)
        print('RAPID',channel,int(gap*1000),i,delay,query,repr(actual),
              'focus',focused,'native',cls,'show',round(1000*(shown-start),2),
              'delay',round(1000*(first-shown),2))
        if actual==query and focused:
            wait('one matching record',lambda: find(name='1 条') and find(50007))
            if query=='/img': wait('image',image_card)
            else: wait('text row',lambda:find(50000,'查看全文 / 编辑 (Space)'))
        else:
            failures+=1
        if actual==query and focused and i%4 in (0,1):
            press(27)
            wait('clear search without hiding', lambda: (field:=find(50004,focused=True)) and value(field)=='')
            assert panel()
            press(27)
        else:
            assert panel() and toggle()
        wait('same browser foreground',lambda:user32.GetForegroundWindow()==browser)
        page.wait_for_function("document.hasFocus() && document.activeElement.id==='src'")
        assert page.evaluate('''() => {
            const s=document.activeElement;
            return [s.value,s.selectionStart,s.selectionEnd,window.pastes];
        }''')==['左右',1,1,0]
        assert user32.GetClipboardSequenceNumber()==seq
    print('RAPID SUMMARY', channel, int(gap*1000),len(delays)-failures,'correct of',len(delays),'original caret and clipboard intact')
    return failures


def formats():
    from PIL import Image
    import json
    settings=db.parent/'settings.json'
    cfg=json.loads(settings.read_text(encoding='utf-8-sig'))
    cfg['pasteImageAsFile']=file_mode=='on'
    settings.write_text(json.dumps(cfg), encoding='utf-8')
    assert keys.call('clipboard',text='ClipFerry synthetic image test')
    with launch():
        rgba=bytes(byte for y in range(113) for x in range(257)
                   for byte in (x%256,(y*7)%256,(x*3+y*5)%256,(x+y)%256))
        Image.frombytes('RGBA',(257,113),rgba).save(fixture)
        assert keys.call('png-file',path=str(fixture))
        assert user32.IsClipboardFormatAvailable(15)
        orig,=wait('original captured',image)
        png,=(db.parent/'images').rglob(orig[2])
        stored=png.read_bytes()
        assert Image.open(png).convert('RGBA').tobytes()==rgba
        assert keys.call('clipboard',text=marker)
        source=wait('synthetic text captured',text_rows)
        assert len(source)==1 and source[0][1:]==(marker,None)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='msedge' if channel=='msedge' else None,
                                      headless=False,args=['--no-first-run','--disable-background-networking'])
            try:
                ctx=browser.new_context(offline=True)
                page=ctx.new_page()
                assert ('Edg/' in page.evaluate('navigator.userAgent'))==(channel=='msedge')
                print('Edge' if channel=='msedge' else 'Chromium', browser.version)
                page.set_default_timeout(8000)
                losses=rapid_search(page)
            finally:
                browser.close()
        assert text_rows()==source
        assert image()==[orig] and png.read_bytes()==stored
        assert rows('PRAGMA integrity_check')==[('ok',)]
    for i in range(6):
        print('Cold restart',i+1,channel,file_mode)
        with launch(), sync_playwright() as p:
            # Start a fresh browser after the hidden app just as in the first
            # activation. WebView2 creation itself can change foreground.
            browser=p.chromium.launch(channel='msedge' if channel=='msedge' else None,
                                      headless=False,args=['--no-first-run','--disable-background-networking'])
            try:
                ctx=browser.new_context(offline=True)
                page=ctx.new_page()
                assert ('Edg/' in page.evaluate('navigator.userAgent'))==(channel=='msedge')
                page.set_default_timeout(8000)
                losses+=rapid_search(page,(0,),i)
            finally:
                browser.close()
    assert text_rows()==source and image()==[orig] and png.read_bytes()==stored
    assert rows('PRAGMA integrity_check')==[('ok',)]
    print('PASS: original stored PNG unchanged, database integrity OK')
    print('RESULT',channel,file_mode,38-losses,'of 38 queries intact including 7 first activations')
    if losses: sys.exit(5)



fixture=exe.parent/'拾贴 色板🚢.png'
marker='CheckClipFerry172 中文 🚢'
keys = Probe(probe)
try:
    formats()
finally:
    try:
        keys.call('restore-clipboard')
    finally:
        keys.close()
