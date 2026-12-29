"""Drive only a GitHub-hosted desktop with native keys and generated content."""
from contextlib import closing
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import platform
import sys
import time
import traceback
import uuid
from datetime import datetime, timezone

from windows_interaction_regression import (
    GuiThreadInfo, Probe, check_ime, check_paste, explorer_editor, expect, qa_page, sync_playwright, wait_for,
)

if not (__debug__ and os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"):
    raise SystemExit("Use a disposable Windows runner")
app_pid = int(sys.argv[1])
probe = Path(sys.argv[2]).resolve(strict=True)
root = Path(os.environ["RUNNER_TEMP"])
out = root/"c4-report"
out.mkdir()
user = c.windll.user32
user.GetShellWindow.restype = user.GetForegroundWindow.restype = w.HWND
user.GetKeyboardLayout.restype = c.c_void_p
user.GetClipboardSequenceNumber.restype = w.DWORD
user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
user.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
report = {"commit": os.environ["GITHUB_SHA"], "platform": platform.platform(),
          "ime": "Microsoft Pinyin " + os.environ["PINYIN_VERSION"],
          "started": datetime.now(timezone.utc).isoformat(), "result":"INCOMPLETE"}

class Keyboard(c.Structure):
    _fields_ = [('vk', c.c_ushort), ('scan', c.c_ushort), ('flags', c.c_uint),
                ('time', c.c_uint), ('info', c.c_size_t)]

class Input(c.Structure):
    _fields_ = [('kind', c.c_uint), ('keyboard', Keyboard), ('padding', c.c_uint64)]

def keys(*codes):
    assert c.sizeof(Input)==40
    events = [(vk,0) for vk in codes]+[(vk,2) for vk in reversed(codes)]
    items = (Input * len(events))(*(Input(1,Keyboard(key,user.MapVirtualKeyW(key,0),flags)) for key,flags in events))
    assert user.SendInput(len(items),items,40)==len(items)

def pid(window):
    n=w.DWORD()
    user.GetWindowThreadProcessId(window,c.byref(n))
    return n.value

def current_language():
    thread=user.GetWindowThreadProcessId(user.GetForegroundWindow(),None)
    return user.GetKeyboardLayout(thread) & 0xffff

def caption(window, fn):
    value=c.create_unicode_buffer(512)
    fn(window,value,len(value))
    return value.value

ole=c.windll.ole32
assert ole.CoInitialize(None) in (0,1)
def select_in_explorer(file, edit=False):
    shell=c.windll.shell32
    item=c.c_void_p()
    assert shell.SHParseDisplayName(str(file),None,c.byref(item),0,None)==0
    try:
        assert shell.SHOpenFolderAndSelectItems(item,0,None,int(edit))==0
    finally:
        ole.CoTaskMemFree(item)

def activate_pinyin():
    def guid(value):
        return c.create_string_buffer(uuid.UUID(value).bytes_le)
    profiles=guid("33c53a50-f456-4884-b049-85fd643ecfed")
    iid=guid("71c6e74c-0f28-11d8-a82a-00065b84435c")
    mgr=c.c_void_p()
    assert ole.CoCreateInstance(profiles,None,1,iid,c.byref(mgr))==0
    methods=c.cast(mgr,c.POINTER(c.POINTER(c.c_void_p))).contents
    try:
        # ITfInputProcessorProfileMgr::ActivateProfile with the installed
        # Microsoft Pinyin TIP and TF_IPPMF_FORSESSION | ENABLEPROFILE.
        activate=c.WINFUNCTYPE(c.c_long,c.c_void_p,w.DWORD,w.WORD,c.c_void_p,c.c_void_p,
                               c.c_void_p,w.DWORD)(methods[3])
        tip=guid('81D4E9C9-1D3B-41BC-9E6C-4B40BF79E35E')
        profile=guid('FA550B04-5AD7-411F-A5AC-CA038EC515D7')
        print("Pinyin activation HRESULT",hex(activate(mgr,1,0x804,tip,profile,None,0x20000001)&0xffffffff))
    finally:
        c.WINFUNCTYPE(w.DWORD,c.c_void_p)(methods[2])(mgr)

def verify_explorer(page):
    # Playwright enables focus emulation for Chromium pages. This test
    # observes a non-activating panel, so use the real focus state.
    cdp=page.context.new_cdp_session(page)
    cdp.send("Emulation.setFocusEmulationEnabled", {"enabled": False})
    directory=root/'ClipFerry-C4-Explorer'
    directory.mkdir()
    sample=directory/'ClipFerry-rename-test.txt'
    sample.write_text('temporary',encoding='utf-8')
    shell=pid(user.GetShellWindow())
    assert shell
    print("Desktop shell PID",shell)
    def active():
        fg=user.GetForegroundWindow()
        return fg if fg and pid(fg)==shell and directory.name in caption(fg,user.GetWindowTextW) else None
    select_in_explorer(sample)
    time.sleep(2)
    @c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    def inspect(hwnd,_):
        if user.IsWindowVisible(w.HWND(hwnd)):
            name=caption(hwnd,user.GetClassNameW)
            match=directory.name in caption(hwnd,user.GetWindowTextW)
            if match and pid(hwnd)==shell and name=="CabinetWClass" and not active():
                # As in win::force_foreground, only for the generated test folder.
                fg=user.GetForegroundWindow()
                thread=user.GetWindowThreadProcessId(fg,None)
                me=c.windll.kernel32.GetCurrentThreadId()
                attached=thread and user.AttachThreadInput(me,thread,1)
                try:
                    user.BringWindowToTop(w.HWND(hwnd))
                    user.SetForegroundWindow(w.HWND(hwnd))
                finally:
                    if attached: user.AttachThreadInput(me,thread,0)
                if not active():
                    keys(0x12)
                    time.sleep(.2)
                    user.SetForegroundWindow(w.HWND(hwnd))
                print("Folder activation",name,attached,active())
        return True
    user.EnumWindows(inspect,0)
    window=wait_for("test folder",active,timeout=20)
    time.sleep(1)
    assert window==active() and not page.evaluate("api.isMainVisible()")
    def inspect_focus(stage):
        info=GuiThreadInfo(cbSize=c.sizeof(GuiThreadInfo))
        assert user.GetGUIThreadInfo(0,c.byref(info))
        print(stage,[(pid(h),caption(h,user.GetClassNameW)) if h else None
                      for h in (info.active,info.focus,info.caret)])
    # Explorer can open in the background without transferring keyboard
    # focus to the item. Select the only file again after activation.
    inspect_focus('Before selection')
    assert window==active()
    keys(0x11,0x41)
    time.sleep(.45)
    inspect_focus('Before F2')
    assert window==active()
    keys(0x71)
    time.sleep(.8)
    inspect_focus('After F2')
    method='F2'
    if not explorer_editor(user):
        assert window==active()
        method='SHOpenFolderAndSelectItems OFASI_EDIT'
        select_in_explorer(sample,edit=True)
        time.sleep(1)
        inspect_focus(method)
    editor=wait_for('native file name Edit', lambda:explorer_editor(user),timeout=8)
    assert editor[0]==window
    def edit():
        assert explorer_editor(user)==editor
        value = c.create_unicode_buffer(256)
        user.SendMessageW(w.HWND(editor[1]),13,len(value),c.byref(value))
        start,end=w.DWORD(),w.DWORD()
        user.SendMessageW(w.HWND(editor[1]),0xb0,c.byref(start),c.byref(end))
        assert value.value in (sample.stem,sample.name), 'unexpected synthetic filename'
        return [start.value,end.value]
    sel=edit()
    assert sel[1]>sel[0]
    seq=user.GetClipboardSequenceNumber()
    assert seq
    print('Explorer PID, root class, edit class, selection',shell,caption(window,user.GetClassNameW),caption(editor[1],user.GetClassNameW),sel)
    with closing(Probe(probe)) as action:
        assert edit()==sel
        assert action.call("hotkey")
        wait_for('panel over edit',lambda:page.evaluate('api.isMainVisible()'))
        expect(page.locator('.search input')).to_be_disabled()
        expect(page.get_by_role('status')).to_contain_text("资源管理器正在重命名")
        assert page.evaluate('api.getRenameSafeMode()')
        inspect_focus('Shown')
        print('WebView reports focus',page.evaluate('document.hasFocus()'))
        assert edit()==sel
        for _ in range(15):
            assert sel==edit()
            time.sleep(.05)
        web_focus=page.evaluate('document.hasFocus()')
        print('Settled WebView focus',web_focus)
        assert action.call("hotkey")
        wait_for('panel dismissed',lambda:not page.evaluate('api.isMainVisible()'))
        time.sleep(.2)
        assert sel==edit() and seq==user.GetClipboardSequenceNumber()
        # Show a second time. A native Home keystroke must reach the same
        # filename editor, without editing the sample or entering a search.
        assert action.call("hotkey")
        wait_for('panel over edit again',lambda:page.evaluate('api.isMainVisible()'))
        expect(page.locator('.search input')).to_be_disabled()
        assert page.evaluate('api.getRenameSafeMode()') and sel==edit()
        keys(0x24)
        wait_for('Home collapsed the selection',lambda:edit()==[0,0])
        assert page.locator('.search input').input_value()==''
        assert action.call("hotkey")
        wait_for('panel dismissed again',lambda:not page.evaluate('api.isMainVisible()'))
        time.sleep(.2)
        assert edit()==[0,0] and seq==user.GetClipboardSequenceNumber()
        keys(27)
        wait_for('F2 canceled',lambda: explorer_editor(user) is None)
        assert sample.read_text()=='temporary'
    user.PostMessageW(w.HWND(window),0x10,0,0)
    return dict(shellPID=shell,method=method,webFocus=web_focus,homeReceived=True,selection=sel,editPreserved=True,searchDisabled=True,
                sequenceUnchanged=True,renameCanceled=True)

def pinyin(page):
    def type_pinyin():
        assert pid(user.GetForegroundWindow())==app_pid
        print("Current input language",hex(current_language()))
        if current_language()!=0x804:
            activate_pinyin()
            time.sleep(1)
        if current_language()!=0x804:
            keys(0x12,0x10)
            time.sleep(1)
        if current_language()!=0x804:
            keys(0x5b,0x20)
            time.sleep(1.5)
        lang=current_language()
        print("Selected input language",hex(lang))
        assert lang==0x804 and pid(user.GetForegroundWindow())==app_pid
        search=page.locator('.search input')
        search.evaluate("""el => {
            el.c4.nativeUpdates = 0;
            el.addEventListener("input", e => {
                if (e.isTrusted && e.isComposing) el.c4.nativeUpdates++;
            });
        }""")
        expect(search).to_be_focused()
        def enter_word():
            for char in 'PIAO':
                assert pid(user.GetForegroundWindow())==app_pid
                keys(ord(char))
                time.sleep(.15)
            time.sleep(1)
            print('Physical key result',search.evaluate('el=>[el.value,el.c4]'))
        enter_word()
        if not search.evaluate('el=>el.c4.started') and search.input_value()=='piao':
            for _ in range(4): keys(8)
            keys(0x10)
            time.sleep(.4)
            enter_word()
        assert search.evaluate('el=>el.c4.updated && el.c4.filterBlocked && !el.c4.ended')
        assert pid(user.GetForegroundWindow())==app_pid
        keys(0x31)
        time.sleep(.5)
        print('After selecting first candidate',search.evaluate('el=>[el.value,el.c4]'))
        assert search.input_value()=='票'
    with closing(Probe(probe,'--target')) as target:
        try:
            result=check_ime(page,target,user,drive=type_pinyin)
            # Report compositionend.isTrusted separately as in the guided check.
            # Require trusted native composition updates and the committed candidate.
            assert result['started'] and result['updated'] and result['ended']
            assert result['nativeUpdates']>0
            result.update(language='0x804',keys='piao + 1',candidate='票')
            return result
        finally:
            target.call('restore-clipboard')

def attempt(name,fn):
    try:
        value=fn()
        print('PASS',name,value)
        report[name]=value
    except Exception as exc:
        report[name]={"failure":type(exc).__name__}
        traceback.print_exc()
        failed.append(name)
    finally:
        save()

def save():
    (out/'c4.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')

failed=[]
attempt('paste',lambda: check_paste(probe,text_only=True))
for name,fn in [('explorer',verify_explorer),('composition',pinyin)]:
    with sync_playwright() as p:
        page,_=qa_page(p)
        report['webview']=page.evaluate('navigator.userAgent')
        report['version']=page.evaluate("async () => (await import('/node_modules/@tauri-apps/api/app.js')).getVersion()")
        attempt(name,lambda:fn(page))
report['finished']=datetime.now(timezone.utc).isoformat()
report['result']='INCOMPLETE' if failed else 'PASS'
save()
assert not failed,failed
