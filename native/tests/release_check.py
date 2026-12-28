"""Test the v0.18.1 portable EXE with Windows UI Automation in a clean CI desktop."""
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
    wait('focused edit field',lambda: find(50004,focused=True))
    press(17,65)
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


def restore_wait(index, when, expected, replacement, menu):
    assert foreground()
    assert target.call('selection', index=index) == [1, 1]
    before=target.call('text')
    received=target.call('paste-count')
    seq=user32.GetClipboardSequenceNumber()
    assert keys.call('modifier',down=True)
    try:
        started=time.monotonic()
        if menu:
            user32.mouse_event(2,0,0,0,0)
            time.sleep(.04)
            user32.mouse_event(4,0,0,0,0)
        else:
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
        if when=='image':
            assert user32.IsClipboardFormatAvailable(user32.RegisterClipboardFormatW('PNG'))
            assert user32.IsClipboardFormatAvailable(17)
            assert bool(user32.IsClipboardFormatAvailable(15))==(mode=='mouse')
        elif when=='TXT':
            assert user32.IsClipboardFormatAvailable(15)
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
    if replacement or expected:
        check_clipboard(replacement or expected)
    assert after[1-index]==before[1-index]
    outcome=('unchanged' if after==before else 'substituted' if replacement and after[index]=='左'+replacement+'右' else 'selected' if expected and after[index]=='左'+expected+'右' else 'other')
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
        if expected is None:
            assert outcome=='unchanged'
        else:
            assert outcome=='selected'
        assert target.call('paste-count') == received+1
        print('PASS: exactly one Ctrl+V sent',when)

def select_item(query, index, menu=None):
    target.call('focus', index=index)
    time.sleep(.3)
    assert target.call('hotkey')
    wait('application foreground', foreground)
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

def contents(fmt):
    k=c.windll.kernel32
    k.GlobalLock.restype=c.c_void_p
    k.GlobalSize.restype=c.c_size_t
    handle=c.c_void_p(user32.GetClipboardData(fmt))
    assert handle
    n=k.GlobalSize(handle)
    assert 0<n<2**20, n
    p=k.GlobalLock(handle)
    assert p
    try:
        return c.string_at(p,n)
    finally:
        k.GlobalUnlock(handle)

def inspect_payload(kind, file_enabled, stored, rgba):
    import io,struct
    from PIL import Image
    user32.GetClipboardData.restype=c.c_void_p
    png=user32.RegisterClipboardFormatW('PNG')
    wait('clipboard available after paste',lambda:user32.OpenClipboard(None))
    try:
        if kind=='image':
            raw=contents(png)
            assert raw.startswith(stored) and not any(raw[len(stored):])
            assert Image.open(io.BytesIO(raw)).convert('RGBA').tobytes()==rgba
            dib=contents(17)
            assert struct.unpack_from('<IiiHHII',dib)==(124,257,113,1,32,3,len(rgba))
            assert struct.unpack_from('<4I',dib,40)==(0xff0000,0xff00,0xff,0xff000000)
            recovered=Image.frombytes('RGBA',(257,113),dib[124:124+len(rgba)],'raw','BGRA',0,-1)
            assert recovered.tobytes()==rgba
            print('PASS: all 29041 pixels and alpha values agree in PNG and bottom-up DIBV5')
        assert bool(user32.IsClipboardFormatAvailable(15))==file_enabled
        if file_enabled:
            path=c.create_unicode_buffer(32768)
            query=c.windll.shell32.DragQueryFileW
            handle=c.c_void_p(user32.GetClipboardData(15))
            assert handle and query(handle,0xffffffff,None,0)==1
            assert query(handle,0,path,len(path))
            f=Path(path.value).resolve()
            assert f.parents[1].name=='clipkeep-bevalz-paste' and f.parent.name.startswith('paste-')
            if kind=='image':
                assert f.name==fixture.name and f.read_bytes()==stored
            else:
                assert f.suffix=='.txt' and f.read_bytes()==marker.encode('utf-8')
            print('PASS: one verified file, original bytes and correct filename',kind)
    finally:
        user32.CloseClipboard()

def formats():
    from PIL import Image
    import json
    settings=db.parent/'settings.json'
    cfg=json.loads(settings.read_text(encoding='utf-8-sig'))
    cfg['pasteImageAsFile']=mode=='mouse'
    settings.write_text(json.dumps(cfg), encoding='utf-8')
    assert keys.call('clipboard',text='ClipFerry synthetic image test')
    with launch():
        rgba=bytes(byte for y in range(113) for x in range(257)
                   for byte in (x%256,(y*7)%256,(x*3+y*5)%256,(x+y)%256))
        Image.frombytes('RGBA',(257,113),rgba).save(fixture)
        subprocess.run(['powershell.exe','-NoProfile','-STA','-Command',r"""
            $ErrorActionPreference='Stop'
            Add-Type -AssemblyName System.Windows.Forms
            $paths=[System.Collections.Specialized.StringCollection]::new()
            [void]$paths.Add($env:QA_PNG)
            [Windows.Forms.Clipboard]::SetFileDropList($paths)
        """],env={**os.environ,'QA_PNG':str(fixture)},check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        orig,=wait('original captured',image)
        png,=(db.parent/'images').rglob(orig[2])
        stored=png.read_bytes()
        assert Image.open(png).convert('RGBA').tobytes()==rgba
        assert keys.call('clipboard',text=marker)
        def text_rows():
            return rows("SELECT id,content,delete_at FROM clips WHERE content LIKE 'CheckClipFerry172%'")
        source=wait('synthetic text captured',text_rows)
        assert len(source)==1 and source[0][1:]==(marker,None)
        cases=[('image',None)]
        if mode=='mouse':
            cases.extend([('TXT','粘贴为 TXT 文件'),('delete','粘贴并删除')])
        for kind,menu in cases:
            print('Checking',kind,'image as file enabled',cfg['pasteImageAsFile'])
            for index,replacement in ((0,'ExternalCopy'+kind),(1,None)):
                select_item('/img' if kind=='image' else 'CheckClipFerry172',index,menu)
                restore_wait(index,kind,marker if kind=='delete' else None,replacement,menu)
                if not replacement and kind!='delete':
                    inspect_payload(kind,kind=='TXT' or cfg['pasteImageAsFile'],stored,rgba)
                if kind=='delete' and not replacement:
                    assert not text_rows(), 'Successful paste should remove source'
                    print('PASS: retry via paste and delete delivered the original and deleted only that record')
                else:
                    assert text_rows()==source
                    if kind=='delete':
                        print('PASS: original ID and text still present after cancelling paste and delete')
                assert image()==[orig] and png.read_bytes()==stored
        assert rows('PRAGMA integrity_check')==[('ok',)]
        print('PASS: original stored PNG unchanged, database integrity OK')


fixture=exe.parent/'拾贴 色板🚢.png'
marker='CheckClipFerry172 中文 🚢'
target = Probe(probe, '--target')
keys = Probe(probe)
try:
    formats()
finally:
    try:
        keys.call('restore-clipboard')
    finally:
        target.close()
        keys.close()
