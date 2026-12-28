"""Measure Windows clipboard sequence at set, close, and read using synthetic fixtures only."""
import ctypes as c
import os
import struct
import time

assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
u=c.windll.user32
k=c.windll.kernel32
ptr=c.c_void_p
u.CreateWindowExW.restype=ptr
u.GetClipboardSequenceNumber.restype=c.c_uint
u.GetClipboardOwner.restype=ptr
u.GetClipboardData.restype=ptr
u.SetClipboardData.restype=ptr
k.GlobalAlloc.restype=ptr
k.GlobalLock.restype=ptr
win=ptr(u.CreateWindowExW(0,'STATIC','Sequence probe',0,0,0,1,1,None,None,None,None))
assert win
seq=u.GetClipboardSequenceNumber
def op():
    for _ in range(50):
        if u.OpenClipboard(win): return
        time.sleep(.01)
    raise AssertionError('clipboard unavailable')
def put(f,b):
    mem=ptr(k.GlobalAlloc(2,len(b)))
    dst=k.GlobalLock(mem)
    assert dst
    c.memmove(dst,b,len(b))
    k.GlobalUnlock(mem)
    assert u.SetClipboardData(f,mem)
def test(parts):
    op()
    assert u.EmptyClipboard()
    events=[seq()]
    for f,b in parts:
        put(f,b)
        events.append(seq())
    assert u.GetClipboardOwner()==win.value
    assert u.CloseClipboard()
    events.append(seq())
    time.sleep(.05)
    op()
    events.append(seq())
    for f,b in parts:
        assert u.GetClipboardData(f)
    events.append(seq())
    assert u.CloseClipboard()
    events.append(seq())
    print([f for f,_ in parts], 'empty, set(s), close, reopen, read, close:',events)
text=13,'测试\0'.encode('utf-16le')
loc=16,struct.pack('<I',1033)
file=15,struct.pack('<5I',20,0,0,0,1)+'C:\\test.txt\0\0'.encode('utf-16le')
bitmap=17,struct.pack('<IIIHHII16x5I64x4B',124,1,1,1,32,3,4,0xff0000,0xff00,0xff,0xff000000,0x73524742,1,2,3,255)
for data in ([text],[text,loc],[file],[bitmap],[bitmap,file]):
    test(data)
assert u.DestroyWindow(win)
