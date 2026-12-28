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

def keyboard_search(page):
    """After the search box reports focus, type without first clicking it."""
    page.set_content('<meta charset="utf-8"><input id="source" value="左右">')
    page.bring_to_front()
    page.evaluate('''() => {
        const field = document.getElementById("source");
        field.focus();
        field.setSelectionRange(1, 1);
        window.pastes = 0;
        document.addEventListener("paste", () => window.pastes++);
    }''')
    page.wait_for_function("document.hasFocus()")
    # Wait for the newly launched browser to settle on its offline test
    # page before any shortcut. Keep all post-hotkey timing unchanged.
    from ctypes import wintypes as wt
    def browser_handle():
        current = user32.GetForegroundWindow()
        cls = c.create_unicode_buffer(120)
        if not current or foreground():
            return None
        user32.GetClassNameW(wt.HWND(current), cls, len(cls))
        return current if cls.value.startswith('Chrome_WidgetWin') else None
    browser_hwnd = wait('test browser foreground', browser_handle)
    page.wait_for_timeout(1200)
    assert browser_handle() == browser_hwnd
    assert page.evaluate("document.hasFocus() && document.activeElement.id==='source'")
    seq = user32.GetClipboardSequenceNumber()
    # Reproduce the previous Ctrl+A / Unicode path as well as ordinary scancodes.
    # Each method takes the first opening of two clean portable instances.
    modes = ['scancodes', 'select-unicode']
    if file_mode == 'on':
        modes.reverse()
    for attempt in range(8):
        mode = modes[attempt % 2]
        query = '/img' if attempt % 4 < 2 else 'ferry172'
        assert user32.GetForegroundWindow() == browser_hwnd
        time.sleep(.3)
        start = time.monotonic()
        assert keys.call('hotkey')
        wait('panel foreground', foreground)
        wait('focused search', search_box)
        if mode == 'select-unicode':
            press(17, 65)
            events = [(0, ord(char), flag) for char in query for flag in (4, 6)]
        else:
            scans = [user32.MapVirtualKeyW(191 if ch == '/' else ord(ch.upper()), 0) for ch in query]
            assert all(0 < code < 128 for code in scans)
            events = [(0, code, flag) for code in scans for flag in (8, 10)]
        delay = round(1000 * (time.monotonic() - start))
        print('Keyboard search start', channel, file_mode, attempt, mode, query, delay, 'ms')
        send(events)
        wait('exact keyboard search ' + query,
             lambda: (item := find(50004, focused=True)) and value(item) == query)
        wait('one keyboard match', lambda: find(name='1 条') and find(50007))
        if query == '/img':
            wait('keyboard image', image_card)
        else:
            wait('keyboard text', lambda: find(50000, '查看全文 / 编辑 (Space)'))
        press(27)
        wait('query cleared', lambda: (item := find(50004, focused=True)) and value(item) == '')
        press(27)
        wait('same browser foreground', lambda: user32.GetForegroundWindow() == browser_hwnd)
        page.wait_for_function("document.hasFocus() && document.activeElement.id==='source'")
        assert page.evaluate('''() => {
            const s = document.activeElement;
            return [s.value, s.selectionStart, s.selectionEnd, window.pastes];
        }''') == ['左右', 1, 1, 0]
        assert user32.GetClipboardSequenceNumber() == seq
        print('PASS: keyboard-only search and return', channel, file_mode, attempt, mode, query)


def browser_cases(page, rgba, stored, with_file, source):
    import base64,io
    from PIL import Image
    page.set_content("""<!doctype html><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:; form-action 'none'">
    <title>ClipFerry offline clipboard test</title>
    <style>body{font:24px sans-serif}input,div{display:block;border:1px solid #000;padding:1em;margin:1em;width:440px;}</style>
    <input id="field" value="左右"><div id="drop" contenteditable="true">本地粘贴区</div>
    <input id="other" value="未修改"><textarea id="multi">头部替换尾部</textarea>""")
    page.evaluate("""() => {
        document.addEventListener('keydown', e=>{
            // SendInput supplies VK_V but no physical scan code. Observe the logical
            // shortcut in this page and exclude the Ctrl+Alt+V application hotkey.
            if (e.isTrusted && e.ctrlKey && !e.altKey && !e.shiftKey &&
                (e.key.toLowerCase()==='v' || e.code==='KeyV')) {
                window.pasteKeys.push({key:e.key,code:e.code,to:e.target.id});
            }
        },true);
        document.addEventListener('paste', e=>{
            const f=e.clipboardData.files[0];
            const record={to:e.target.id,trusted:e.isTrusted,types:[...e.clipboardData.types],
                          count:e.clipboardData.files.length,text:e.clipboardData.getData('text/plain')};
            events.push(record);
            if (e.target.id==='drop') e.preventDefault();
            if (f) {
                record.name=f.name;
                record.mime=f.type;
                const reader=new FileReader();
                reader.onload=()=>record.payload=reader.result.split(',')[1];
                reader.onerror=()=>record.error='read failed';
                reader.readAsDataURL(f);
            }
        });
    }""")
    kinds=['image','TXT','delete'] if with_file else ['image','text','same-text']
    for kind in kinds:
        menu={'TXT':'粘贴为 TXT 文件', 'delete':'粘贴并删除'}.get(kind)
        dst={'text':'field','same-text':'multi','delete':'field'}.get(kind,'drop')
        replacement=marker if kind=='same-text' else 'Replacement'+kind
        for replace in (True,False):
            page.bring_to_front()
            page.evaluate("""dst=>{
                window.events=[];
                window.pasteKeys=[];
                const field=document.getElementById('field');
                field.value='左右';
                document.getElementById(dst).focus();
                if(dst==='field') field.setSelectionRange(1,1);
                if(dst==='multi') document.getElementById(dst).setSelectionRange(2,4);
            }""", dst)
            page.wait_for_function("document.hasFocus()")
            window=user32.GetForegroundWindow()
            assert window and not foreground()
            select_item('/img' if kind=='image' else 'CheckClipFerry172',
                        menu, after_cancel=not replace)
            assert foreground()
            seq=user32.GetClipboardSequenceNumber()
            assert keys.call('modifier',down=True)
            try:
                started=time.monotonic()
                if menu:
                    user32.mouse_event(2,0,0,0,0)
                    time.sleep(.05)
                    user32.mouse_event(4,0,0,0,0)
                else:
                    assert keys.call('submit',method='enter')
                while user32.GetClipboardSequenceNumber()==seq or user32.GetForegroundWindow()!=window:
                    assert time.monotonic()-started<2, 'browser was not restored'
                    time.sleep(.005)
                assert user32.GetAsyncKeyState(17)&0x8000
                if kind=='image':
                    assert user32.IsClipboardFormatAvailable(user32.RegisterClipboardFormatW('PNG'))
                    assert user32.IsClipboardFormatAvailable(17)
                    assert bool(user32.IsClipboardFormatAvailable(15))==with_file
                elif kind=='TXT':
                    assert user32.IsClipboardFormatAvailable(15)
                else:
                    assert user32.IsClipboardFormatAvailable(13)
                seq=user32.GetClipboardSequenceNumber()
                if replace:
                    assert keys.call('clipboard',text=replacement)
                    assert user32.GetClipboardSequenceNumber()!=seq
                assert time.monotonic()-started<.44
                held=user32.GetClipboardSequenceNumber()
            finally:
                assert keys.call('modifier',down=False)
            page.wait_for_timeout(900)
            assert user32.GetForegroundWindow()==window
            assert page.evaluate('document.hasFocus() && document.activeElement.id')==dst
            assert page.locator('#other').input_value()=='未修改'
            assert user32.GetClipboardSequenceNumber()==held
            shortcuts,events=page.evaluate('[window.pasteKeys,events.length]')
            print('Browser shortcut details',shortcuts)
            observed=[len(shortcuts),events]
            print('Browser keys and events',kind,with_file,replace,observed)
            assert observed==([0,0] if replace else [1,1])
            if not replace:
                assert shortcuts[0]['to']==dst
            assert page.locator('#drop').text_content()=='本地粘贴区'
            if dst!='multi' or replace:
                assert page.locator('#multi').input_value()=='头部替换尾部'
            if dst!='field' or replace:
                assert page.locator('#field').input_value()=='左右'
            if kind!='delete' or replace:
                assert text_rows()==source, 'original record changed'
            if replace:
                if dst=='field':
                    assert page.locator('#field').evaluate('e=>[e.selectionStart,e.selectionEnd]')==[1,1]
                if dst=='multi':
                    assert page.locator('#multi').evaluate('e=>[e.selectionStart,e.selectionEnd]')==[2,4]
                    print('PASS: copying identical text kept the textarea selection intact')
                if kind=='delete':
                    print('PASS: cancelling paste and delete retained the original ID and text')
                check_clipboard(replacement)
                print('PASS: browser received no paste and replacement preserved',kind,with_file)
                continue
            info=page.evaluate("events.map(({payload,...rest})=>rest)")
            print('Browser observed',kind,with_file,info)
            record,=info
            assert record['trusted'] and record['to']==dst
            if dst!='drop':
                assert record['text']==marker and record['count']==0 and 'text/plain' in record['types']
                if dst=='multi':
                    assert page.locator('#multi').input_value()=='头部'+marker+'尾部'
                    print('PASS: retry replaced only the selected text in the textarea')
                else:
                    assert page.locator('#field').input_value()=='左'+marker+'右'
                    print('PASS: browser input received exact text at the original caret')
                if kind=='delete':
                    wait('original deleted after retry',lambda:not text_rows())
                    print('PASS: paste and delete retry delivered the text and removed the original')
            else:
                assert 'Files' in record['types'] and record['count']==1 and page.locator('#field').input_value()=='左右'
                page.wait_for_function('Boolean(events[0].payload)',timeout=5000)
                data=base64.b64decode(page.evaluate('events[0].payload'),validate=True)
                if kind=='TXT':
                    assert record['name'].endswith('.txt') and data==marker.encode('utf-8')
                    print('PASS: browser paste event included the exact TXT file')
                else:
                    img=Image.open(io.BytesIO(data)).convert('RGBA')
                    assert img.size==(257,113)
                    actual=img.tobytes()
                    print('Browser image byte identity',data==stored,'RGBA identity',actual==rgba)
                    assert record['mime']=='image/png' and actual==rgba
                    if with_file:
                        assert record['name']==fixture.name and data==stored
                    print('PASS: browser paste received the original pixels, file mode',with_file)
    assert not page.evaluate('performance.getEntriesByType("resource").length')
    print('PASS: no external page resources')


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
                keyboard_search(page)
                browser_cases(page,rgba,stored,cfg['pasteImageAsFile'],source)
            finally:
                browser.close()
        assert text_rows()==([] if cfg['pasteImageAsFile'] else source)
        assert image()==[orig] and png.read_bytes()==stored
        assert rows('PRAGMA integrity_check')==[('ok',)]
        print('PASS: original stored PNG unchanged, database integrity OK')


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
