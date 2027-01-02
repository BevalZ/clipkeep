"""Signed APK upgrade and group UI regression. Ephemeral GitHub Android emulator only."""
from pathlib import Path
import os, time, re, subprocess, hashlib
import xml.etree.ElementTree as ET
assert os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
def run(*args, timeout=35):
    return subprocess.check_output(args, text=True, timeout=timeout).strip()
def shell(*args):
    return run("adb", "shell", *args)
assert shell('getprop','ro.kernel.qemu') == '1'
pkg='com.clipkeep.android'
output = Path('evidence')
output.mkdir()
def dump():
    run('adb','shell','uiautomator','dump','/sdcard/qa.xml',timeout=18)
    return ET.fromstring(run('adb','exec-out','cat','/sdcard/qa.xml'))
def snapshot(step):
    (output/(step+'.png')).write_bytes(subprocess.check_output(['adb','exec-out','screencap','-p'],timeout=15))
    print('PASS', step,flush=True)
def find(text=None):
    for attempt in range(6):
        try:
            root=dump()
            nodes=list(root.iter('node'))
            for node in nodes:
                if (node.get('text')==text if text is not None else node.get('class')=='android.widget.EditText'):
                    return node
        except (subprocess.CalledProcessError, ET.ParseError):
            pass
        time.sleep(.5)
    raise AssertionError(('missing',text))
def tap(text, hold=False):
    node=find(text)
    x0,y0,x1,y1=map(int,re.findall(r'\d+',node.get('bounds')))
    x,y=str((x0+x1)//2),str((y0+y1)//2)
    if hold: shell('input','swipe',x,y,x,y,'800')
    else: shell('input','tap',x,y)
    time.sleep(.45)
def type_in(value):
    tap(None)
    shell('input','text',value)
    time.sleep(.6)
    if 'mInputShown=true' in shell('dumpsys','input_method'):
        shell('input','keyevent','KEYCODE_BACK')
        time.sleep(.5)
    find(value)
def absent(*names):
    texts={node.get('text') for node in dump().iter('node')}
    assert not texts.intersection(names),(texts,names)
def launch(text=None):
    args=['am','start','-W','-n',pkg+'/.MainActivity']
    if text: args.extend(['-a','android.intent.action.SEND','-t','text/plain','--es','android.intent.extra.TEXT',text])
    shell(*args)
    if text:
        find(text)
        tap('保存')
        find(text)
def install(version,code,expected):
    name=f'clipkeep-{version}-android.apk'
    url=f'https://github.com/BevalZ/clipkeep/releases/download/v{version}/'
    if code == 11:
        for f in (name,'SHA256SUMS'):
            run('curl','-q','-fsSL','--retry','3','--proto','=https',url+f,'-o',f,timeout=100)
        assert f'{expected}  {name}' in Path('SHA256SUMS').read_text().splitlines()
    else:
        name='release-android/'+name
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==expected
    sig=run(os.environ['ANDROID_HOME']+'/build-tools/35.0.0/apksigner','verify','--print-certs',name)
    assert '1acac42eccdc8cd63b98d86a4fb5831e6637fbeabd71c81d8fecf6442c1385ee' in sig
    assert 'Success' in run('adb','install','-r',name,timeout=60)
    info=shell('dumpsys','package',pkg)
    assert f'versionName={version}' in info and f'versionCode={code} ' in info
    print('PASS signed install',name,expected,flush=True)
try:
    install('0.15.0',11,'8d45fec6bc5c8cf52124e0136a427e6513612596fcdbe69a651668771bd0ec9d')
    launch('LegacyBookmark')
    tap('LegacyBookmark',True)
    tap('收藏')
    launch('AtlasTarget')
    launch('AtlasOther')
    find('LegacyBookmark')
    find('AtlasTarget')
    snapshot('01-legacy')
    shell('am','force-stop',pkg)
    install('0.24.1',12,'6963895c7f8a4d8bfacc4ba1959bd004dfcf4ea757f044fdf5c6ec0390a43f32')
    launch()
    find('AtlasTarget')
    find('AtlasOther')
    find('LegacyBookmark')
    snapshot('02-upgrade')
    tap('AtlasTarget',True)
    tap('移动到分组')
    tap('＋ 新建分组并移入')
    type_in('Project')
    tap('保存')
    find('AtlasTarget')
    tap('分组')
    tap('Project')
    find('AtlasTarget')
    absent('AtlasOther','LegacyBookmark')
    snapshot('03-inline')
    type_in('Atlas')
    find('AtlasTarget')
    absent('AtlasOther')
    snapshot('04-search')
    tap('AtlasTarget',True)
    tap('定位到历史记录')
    find('返回搜索结果')
    find('AtlasOther')
    snapshot('05-history')
    tap('返回搜索结果')
    find('Atlas')
    find('AtlasTarget')
    absent('AtlasOther')
    snapshot('06-return')
    tap('历史')
    tap('清理普通历史')
    tap('清理')
    time.sleep(.6)
    shell('am','force-stop',pkg)
    launch()
    find('LegacyBookmark')
    find('AtlasTarget')
    absent('AtlasOther')
    snapshot('07-clean-and-restart')
    tap('分组')
    tap('Project')
    find('AtlasTarget')
    snapshot('08-persistent-group')
except Exception:
    try:
        (output/'diagnostic.png').write_bytes(subprocess.check_output(['adb','exec-out','screencap','-p'],timeout=15))
        print('Visible UI:',[node.get('text','')[:100] for node in dump().iter('node') if node.get('text')],flush=True)
    finally: raise
