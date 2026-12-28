"""Test the public Windows v0.18.2 portable EXE with Windows UI Automation in a clean CI desktop."""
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
        from ctypes import wintypes as wt
        current = user32.GetForegroundWindow()
        cls = c.create_unicode_buffer(120)
        user32.GetClassNameW(wt.HWND(current), cls, len(cls))
        print('No longer in foreground', cls.value, 'pid', keys.call('foreground-process'))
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

def image_card():
    item = find(50007)
    return item and dims in (item.CurrentName or '').replace(' ', '') and find(50000, '查看大图 (Space)')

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

def text_rows():
    return rows("SELECT id,content,delete_at FROM clips WHERE content LIKE 'CheckClipFerry172%'")

def rapid_search(page, delays=(0,0,5,5,15,15,30,30,60,60,120,120,240,240,0,0,0,0,1,1,2,2,3,3,4,4,5,5,0,0,0,0), offset=0, *, check_enter=False):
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
    # Keep the comparison above identical to the old version. Only after
    # the final cold start, exercise an extra end-to-end search and Enter.
    if check_enter and not failures:
        older = 'quartz earlier 旧记录'
        wanted = 'quartz first 新记录'
        unrelated = 'unfiltered most recent 无关记录'
        # PageDown moves eight rows. Position the other match at index 16.
        for entry in [older, *[f'scroll row {n}' for n in range(14)], wanted, unrelated]:
            assert keys.call('clipboard', text=entry)
            def captured():
                with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as con:
                    return con.execute('SELECT 1 FROM clips WHERE content=? AND delete_at IS NULL', (entry,)).fetchone()
            wait('history capture for ' + entry, captured)
            time.sleep(.05)
        ordered = [row[0] for row in rows('SELECT content FROM clips WHERE delete_at IS NULL ORDER BY pinned DESC, pinned_at DESC, updated_at DESC, id ASC')]
        assert (ordered[0], ordered[1], ordered[16]) == (unrelated, wanted, older)
        assert user32.GetForegroundWindow() == browser
        seq = user32.GetClipboardSequenceNumber()
        assert toggle()
        wait('panel for scrolling', panel)
        wait('unfiltered history', lambda: (item:=find(50004,focused=True)) and value(item)=='' and find(50007))
        press(34)
        press(34)
        wait('history scrolled', lambda: find(50000, '回到列表顶部'))
        press(27)
        wait('original browser', lambda: user32.GetForegroundWindow() == browser)
        assert user32.GetClipboardSequenceNumber() == seq
        page.wait_for_function("document.hasFocus() && document.activeElement.id==='src'")
        assert page.evaluate("() => {const field=document.getElementById('src'); return [field.value,field.selectionStart,field.selectionEnd,window.pastes]}") == ['左右',1,1,0]
        time.sleep(.2)
        codes = [user32.MapVirtualKeyW(ord(ch), 0) for ch in 'QUARTZ']
        assert all(0 < code < 128 for code in codes)
        events = [Input(1, Keyboard(0, code, flag, 0, 0), 0) for code in codes for flag in (8, 10)]
        batch = (Input * len(events))(*events)
        start = time.perf_counter()
        assert toggle()
        while not panel():
            assert time.perf_counter()-start < 4
            time.sleep(.001)
        assert panel() and user32.SendInput(len(batch), batch, 40) == len(batch)
        wait('two fresh matches', lambda: (box:=find(50004,focused=True)) and value(box)=='quartz' and find(name='2 条') and find(50007))
        wait('scrolled to first result',lambda: not find(50000, '回到列表顶部'))
        assert user32.GetClipboardSequenceNumber() == seq
        press(13)
        wait('browser after Enter', lambda: user32.GetForegroundWindow() == browser)
        page.wait_for_function("document.hasFocus() && document.activeElement.id==='src' && window.pastes>0")
        page.wait_for_timeout(350)
        result = page.evaluate("() => {const field=document.getElementById('src'); return [field.value,field.selectionStart,field.selectionEnd,window.pastes]}")
        assert result == ['左'+wanted+'右',1+len(wanted),1+len(wanted),1], result
        print('PASS: Win+V after scrolling, two matches, Enter pasted first match once at original caret', channel, file_mode)
    return failures


def run_search_checks():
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
                losses+=rapid_search(page,(0,),i,check_enter=(i==5))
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
    run_search_checks()
finally:
    try:
        keys.call('restore-clipboard')
    finally:
        keys.close()
