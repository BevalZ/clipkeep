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
    for f in (name,'SHA256SUMS'):
        run('curl','-q','-fsSL','--retry','3','--proto','=https',url+f,'-o',f,timeout=100)
    assert f'{expected}  {name}' in Path('SHA256SUMS').read_text().splitlines()
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==expected
    sig=run(os.environ['ANDROID_HOME']+'/build-tools/35.0.0/apksigner','verify','--print-certs',name)
    assert '1acac42eccdc8cd63b98d86a4fb5831e6637fbeabd71c81d8fecf6442c1385ee' in sig
    assert 'Success' in run('adb','install','-r',name,timeout=60)
    info=shell('dumpsys','package',pkg)
    assert f'versionName={version}' in info and f'versionCode={code} ' in info
    print('PASS signed install',name,expected,flush=True)
ALL = ('AtlasTravel', 'AtlasEvent', 'AtlasRoad', 'AtlasOther')
def expect(query, *matches):
    for _ in range(6):
        nodes=list(dump().iter('node'))
        texts={node.get('text') for node in nodes}
        visible = set(ALL).intersection(texts)
        if (visible == set(matches) and (not query or query in texts)
                and (matches or '没有匹配的记录' in texts)):
            print('PASS filtered', repr(query),sorted(visible),flush=True)
            return
        time.sleep(.45)
    raise AssertionError((query, matches, visible, texts))

def search(label, query, *matches):
    tap(None)
    shell('input','keyevent','KEYCODE_MOVE_END')
    shell('input','keycombination','KEYCODE_CTRL_LEFT','KEYCODE_A')
    shell('input','keyevent','KEYCODE_DEL')
    if query:
        shell('input','text',query.replace(' ', '%s'))
    time.sleep(.6)
    if 'mInputShown=true' in shell('dumpsys','input_method'):
        shell('input','keyevent','KEYCODE_BACK')
        time.sleep(.5)
    expect(query,*matches)
    snapshot(label)

try:
    install('0.24.1',12,'6963895c7f8a4d8bfacc4ba1959bd004dfcf4ea757f044fdf5c6ec0390a43f32')
    for name in ALL:
        launch(name)
    for name in ALL[:2]:
        tap(name,True)
        tap('收藏')
    tap(ALL[0],True)
    tap('移动到分组')
    tap('＋ 新建分组并移入')
    type_in('Project')
    tap('保存')
    tap(ALL[2],True)
    tap('移动到分组')
    tap('Project')
    expect('', *ALL)
    snapshot('01-before-upgrade')
    shell('am','force-stop',pkg)
    install('0.25.0',13,'0cf3411fd14eb1d50ee0440a300fef2ae91caa5556881ff313c40c1f69f3ca93')
    launch()
    expect('', *ALL)
    snapshot('02-after-upgrade')
    search('03-fav-grouped','/fav /grouped',ALL[0])
    search('04-fav-ungrouped','/fav /ungrouped',ALL[1])
    search('05-unfav-ungrouped','/unfav /ungrouped',ALL[3])
    search('06-unfav-grouped','/unfav /grouped Atlas',ALL[2])
    tap(ALL[2],True)
    tap('定位到历史记录')
    find('返回搜索结果')
    expect('', *ALL)
    snapshot('07-history')
    tap('返回搜索结果')
    expect('/unfav /grouped Atlas', ALL[2])
    snapshot('08-back')
    search('09-alias','/group /favorite Trav',ALL[0])
    search('10-negative','/fav /unfav')
    search('11-keyword','/ungrouped Event',ALL[1])
    search('12-reset','',*ALL)
    tap('分组')
    tap('Project')
    expect('', ALL[0], ALL[2])
    search('13-in-group','/unfav',ALL[2])
    tap('历史')
    shell('am','force-stop',pkg)
    launch()
    expect('', *ALL)
    search('14-restart','/unfavorite /ungroup',ALL[3])
except Exception:
    try:
        (output/'diagnostic.png').write_bytes(subprocess.check_output(['adb','exec-out','screencap','-p'],timeout=15))
        print('Visible UI:',[node.get('text','')[:100] for node in dump().iter('node') if node.get('text')],flush=True)
    finally: raise
