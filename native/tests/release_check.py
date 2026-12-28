"""Test the v0.18.0 portable download with Windows UI Automation in a clean CI desktop."""
import os
import hashlib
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
saved = '车票 Ferryticket128'
updated = '收据 Receipt302'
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

def unchanged(original, expected):
    clip_id,size,path = original
    assert body() == ([(clip_id,expected)] if expected else []), body()
    assert image() == [(clip_id,size+len(expected.encode()),path)], image()
    assert not rows("SELECT id FROM clips WHERE kind='text' AND (content LIKE '%Ferryticket%' OR content LIKE '%Receipt302%' OR content LIKE '%128.00%' OR content LIKE '%Paste check%' OR content LIKE '%Unsaved text%')")
    assert rows('PRAGMA integrity_check') == [('ok',)]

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

def search(text, match=True):
    wait('search view before query',search_box)
    fill(text)
    time.sleep(.55)
    if match:
        wait('exactly one result',lambda: find(name='1 条'))
        wait_card()
        assert body(), 'This result should contain saved OCR text'
    else:
        # The empty-state message itself is an accessible ListItem in WebView2.
        wait('zero results', lambda: find(name='0 条') and not find(50000,'查看大图 (Space)'))
        assert not image_card()
    print('PASS: query', text, 'matched' if match else 'no matches')

def show(index=0):
    target.call('focus',index=index)
    assert target.call('status')=={'foreground':True,'field':index}
    time.sleep(.3)
    assert target.call('hotkey')
    wait('app in foreground', foreground)
    wait('search ready',search_box)
    wait_card()
    return target.call('text')

def search_box():
    item = find(50004,focused=True)
    return item and '空格组合关键词' in (item.CurrentName or '') and not find(50026,'OCR 文字预览') and not find(50026,'图片预览')

def close_editor():
    wait('editor focused before Esc',editor)
    press(27)
    wait('comparison view after Esc', lambda: find(50000,'继续编辑') and not find(50004,'OCR 识别结果'))
    press(27)
    wait('focused search field after second Esc',search_box)
    print('PASS: Esc returned to image, then search')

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

def attempt(mode, index, text, before, *, assistive_sequence=None):
    print('Attempting',mode,'to field',index)
    if mode=='keyboard':
        press(17,13)
    elif mode=='mouse':
        click('粘贴')
    else: raise AssertionError(mode)
    try:
        after = wait_text(target,index,'左'+text+'右')
    except AssertionError:
        if not foreground():
            raise
        activation_error=find(name='无法激活原输入窗口，请手动粘贴')
        changed=find(name='输入位置已变化，请仅复制文字或重新识别')
        if not activation_error and not (changed and assistive_sequence is not None):
            raise
        assert target.call('text')==before
        assert value(editor())==text
        if changed:
            assert user32.GetClipboardSequenceNumber()==assistive_sequence
            print('UIA: destination changed, both fields, clipboard and draft unchanged')
            activate('仅复制')
            wait('explicit copy of draft', lambda: find(name='已复制 OCR 结果'))
            assert user32.GetClipboardSequenceNumber()!=assistive_sequence
        cb = subprocess.check_output(['powershell.exe','-NoProfile','-STA','-Command',
            '[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); [Console]::Write((Get-Clipboard -Raw))'],creationflags=subprocess.CREATE_NO_WINDOW).decode('utf-8-sig')
        assert cb==text,repr(cb)
        assert target.call('text')==before
        if changed:
            print('UIA: explicit copy recovered draft after destination changed')
        else:
            print('UIA: unable to activate, both fields untouched, clipboard and draft retained')
        return False
    assert after[1-index]==before[1-index]
    assert target.call('status')=={'foreground':True,'field':index}
    print('PASS: paste to original caret',index,mode)
    return True

def assistive_check(orig):
    """Only the final remove action uses the UI Automation invoke pattern.
    Confirm successful paste or the explicit safe refusal + manual recovery path.
    Keyboard and mouse acceptance tests above this layer always require direct paste.
    """
    for index in (0,1):
        before=show(index)
        fill('/img')
        wait_card()
        press(17,32)
        activate('识别文字')
        wait('editor',editor,25)
        text='Paste check UIA '+str(index)+' 车票'
        fill(text)
        activate('加入搜索')
        wait('save complete',lambda: body()==[(orig[0],text)] and editor() and find(name='已加入搜索'))
        unchanged(orig,text)
        seq=user32.GetClipboardSequenceNumber()
        button=wait('enabled remove',lambda: (b:=find(50000,'移出搜索')) and b.CurrentIsEnabled and b)
        print('UI Automation invoke removal, field',index)
        button.GetCurrentPattern(10000).QueryInterface(uia.IUIAutomationInvokePattern).Invoke()
        wait('confirmed removal and focus',lambda: find(name='已移出搜索') and not body() and (el:=editor()) and value(el)==text)
        assert user32.GetClipboardSequenceNumber()==seq and target.call('text')==before
        time.sleep(.25)
        if attempt('keyboard',index,text,before,assistive_sequence=seq):
            print('UIA: direct paste to original caret after invoking remove',index)
        else:
            # The refusal checks in attempt() must first confirm all values.
            target.call('focus',index=index)
            wait('explicit focus',lambda: target.call('status')=={'foreground':True,'field':index})
            time.sleep(.55)
            assert target.call('status')=={'foreground':True,'field':index}
            cmd=[(17,0),(86,0),(86,2),(17,2)]
            inputs=(Input*4)(*[Input(1,Keyboard(key,0,flag,0,0),0) for key,flag in cmd])
            assert user32.SendInput(4,inputs,40)==4
            after=wait_text(target,index,'左'+text+'右')
            assert after[1-index]==before[1-index]
            print('UIA: safe refusal, recovered with manual Ctrl+V at intended caret',index)
        time.sleep(.65)
        unchanged(orig,'')

def run():
    keys.call('clipboard',text='ClipFerry QA')
    with launch():
        set_test_image()
        orig, = wait('image persisted', image)
        png, = (db.parent / 'images').rglob(orig[2])
        png_digest = hashlib.sha256(png.read_bytes()).digest()
        seq = user32.GetClipboardSequenceNumber()
        before = show()
        print('Opening image via Space')
        press(32)
        activate('识别文字')
        wait('OCR editor visible', lambda:find(50004,'OCR 识别结果'),25)
        wait('English OCR captured amount',lambda: (el:=editor()) and '128' in value(el),25)
        fill(saved)
        press(27)
        wait('comparison view',lambda: find(50000,'继续编辑'))
        press(17,13)
        time.sleep(.5)
        assert target.call('text')==before and user32.GetClipboardSequenceNumber()==seq
        activate('继续编辑')
        wait('recovered original draft',lambda: (el:=editor()) and value(el)==saved)
        print('PASS: Ctrl+Enter while comparing cannot paste the image, edits resumed')
        unchanged(orig,'')
        print('PASS: Windows OCR, corrections stay out of storage until opt-in')
        activate('加入搜索')
        wait('saved', lambda: body()==[(orig[0],saved)])
        unchanged(orig,saved)
        wait('editor refocused', editor)
        fill('Unsaved text')
        close_editor()
        unchanged(orig,saved)
        assert user32.GetClipboardSequenceNumber()==seq and target.call('text')==before
        print('PASS: saved opt-in text, extra draft discarded, UTF-8 quota, clipboard and controls unchanged')
    with launch():
        before = show()
        seq = user32.GetClipboardSequenceNumber()
        unchanged(orig,saved)
        search('车票')
        search('/ocr 车票')
        search('Ferryticket128')
        search('/ocr missing0777',False)
        search('/ocr Ferryticket128')
        press(17,32)
        activate('查看文字')
        wait('reopened saved text',lambda: (el:=editor()) and value(el)==saved)
        fill(updated)
        activate('更新文字')
        wait('editor refocused after update', editor)
        wait('updated', lambda: body()==[(orig[0],updated)])
        unchanged(orig,updated)
        wait('updated status',lambda: find(name='已更新文字'))
        close_editor()
        wait('old search result disappeared',lambda: not image_card())
        search('Ferryticket128',False)
        search('/ocr Receipt302')
        press(17,32)
        activate('查看文字')
        wait('reopened updated text',lambda: (el:=editor()) and value(el)==updated)
        activate('移出搜索')
        wait('removed',lambda: not body())
        unchanged(orig,'')
        assert user32.GetClipboardSequenceNumber()==seq and target.call('text')==before
        print('PASS: restart, normal and /ocr search, update and removal, image and both controls preserved')
        wait('retained local draft',lambda: (el:=editor()) and value(el)==updated)
        results=[]
        ok=attempt('keyboard',0,updated,before)
        results.append(('after remove','keyboard',ok))
        if not ok and mode=='mouse':
            ok=attempt('mouse',0,updated,before)
            results.append(('after remove','mouse',ok))
        time.sleep(.75)
        unchanged(orig,'')
        if ok:
            print('PASS: explicit paste reached original caret without creating a text history entry')
    with launch():
        show()
        unchanged(orig,'')
        search('Receipt302',False)
        search('/ocr Receipt302',False)
        fill('/img')
        wait_card()
        press(17,32)
        wait('fresh recognition offered',lambda: find(50000,'识别文字'))
        assert not find(50000,'查看文字')
        print('PASS: removed text stays absent after restart, original image still available')
        press(27)
        wait('search after original image',search_box)
        press(27)
        wait('search clear',lambda: search_box() and not value(find(50004,focused=True)))
        press(27)
        wait('target restored after dismissal',lambda: target.call('status')['foreground'])
        target.call('focus',index=0)
        time.sleep(.55)
        for index,method in [(0,'keyboard'),(1,'keyboard'),(1,'mouse'),(0,'mouse')]:
            print('New OCR, navigate via',mode,'transfer via',method)
            before=show(index)
            fill('/img')
            wait_card()
            press(17,32)
            activate('识别文字')
            wait('editor',editor,25)
            text='Paste check '+str(index)+' '+method
            fill(text)
            time.sleep(.5)
            ok=attempt(method,index,text,before)
            results.append(('fresh preview',method,ok))
            if not ok:
                close_editor()
                target.call('focus',index=index)
            time.sleep(.6)
            unchanged(orig,'')
        assert hashlib.sha256(png.read_bytes()).digest()==png_digest
        print('PASS: the original PNG bytes are unchanged')
        print('RESULTS',results)
        assert all(ok for _,_,ok in results)
        if mode=='keyboard':
            assistive_check(orig)
            assert hashlib.sha256(png.read_bytes()).digest()==png_digest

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
