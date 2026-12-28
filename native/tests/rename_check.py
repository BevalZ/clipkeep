"""Check Win+V in disposable native edits with Explorer's rename window classes."""
import ctypes as c
from ctypes import wintypes as wt
import os
from pathlib import Path
import sys
import time
from focus_regression import Probe, wait_text

assert os.environ.get('GITHUB_ACTIONS') == 'true'
assert os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
pid = int(sys.argv[1])
probe = Path(sys.argv[2]).resolve()
api = c.windll.user32
api.FindWindowW.restype = wt.HWND
api.FindWindowW.argtypes = [wt.LPCWSTR,wt.LPCWSTR]
api.IsWindowVisible.argtypes = [wt.HWND]
api.GetWindowThreadProcessId.argtypes = [wt.HWND,c.POINTER(wt.DWORD)]
api.GetClipboardSequenceNumber.restype = wt.DWORD
window = api.FindWindowW(None, '拾贴 ClipFerry')
owner = wt.DWORD()
assert window and api.GetWindowThreadProcessId(window,c.byref(owner)) and owner.value == pid

def wait_visibility(visible):
    until = time.monotonic()+6
    while bool(api.IsWindowVisible(window)) != visible:
        assert time.monotonic()<until, ('panel visibility',visible)
        time.sleep(.01)
    assert api.GetWindowThreadProcessId(window,c.byref(owner)) and owner.value == pid

class Keyboard(c.Structure):
    _fields_ = [('vk',wt.WORD),('scan',wt.WORD),('flags',wt.DWORD),('time',wt.DWORD),('extra',c.c_size_t)]

class Input(c.Structure):
    _fields_ = [('kind',wt.DWORD),('keyboard',Keyboard),('padding',c.c_uint64)]

assert c.sizeof(Input)==40

def send(keys, index):
    batch = (Input*len(keys))(*[Input(1,Keyboard(key,0,flags,0,0),0) for key,flags in keys])
    assert fixture.call('status') == {'foreground': True, 'field': index}
    assert api.SendInput(len(batch), batch, 40)==len(batch)

hotkey = [(0x5b,1),(0x56,0),(0x56,2),(0x5b,3)]
fixture = Probe(probe,'--explorer-target')
try:
    for index in range(2):
        wait_visibility(False)
        assert fixture.call('focus',index=index)
        before = fixture.call('text')
        seq = api.GetClipboardSequenceNumber()
        time.sleep(.3)
        send(hotkey,index)
        wait_visibility(True)
        send([(0x58,0),(0x58,2)],index)
        after = wait_text(fixture,index,'左x右')
        assert after[1-index] == before[1-index]
        time.sleep(.5)
        wait_visibility(True)
        send(hotkey,index)
        wait_visibility(False)
        time.sleep(.3)
        assert fixture.call('status') == {'foreground': True, 'field': index}
        assert fixture.call('text') == after
        assert api.GetClipboardSequenceNumber() == seq
        print('PASS: Win+V retained simulated Explorer rename focus, typed into correct field, no paste',index)
finally:
    fixture.close()
