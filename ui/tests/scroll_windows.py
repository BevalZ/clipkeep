"""QA branch only. Real portable Tauri processes and seeded history on a disposable desktop."""
from pathlib import Path
from time import monotonic, sleep
import os, subprocess, json, sqlite3, shutil, hashlib, platform
import psutil
from playwright.sync_api import sync_playwright, expect
from scroll_probe import instrument, sample, brief

BASE='db337a4bfefb34650db77aa7e928fca351d739e0'
SEED='56bc765ca658475159419a6e61df6f125e26cf53'
SOURCES={'base':BASE}
ROUNDS=0

def source(commit,file):
    return subprocess.check_output(['git','show',commit+':'+file])

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def build(work):
    for key,rev in SOURCES.items():
        for f in ('ui/src/App.vue','ui/src/cardLayout.ts'):
            Path(f).write_bytes(source(rev,f))
        instrument(Path('ui/src'))
        config=json.loads(Path('native/tauri.conf.json').read_text(encoding='utf-8'))
        config['identifier']='com.clipkeep.clipboard.scrollqa'
        config['app']['windows'][0]['additionalBrowserArgs']='--remote-debugging-port=9224'
        conf=work/'qa-config.json'
        conf.write_text(json.dumps({'identifier':config['identifier'],'app':{'windows':config['app']['windows']}}),encoding='utf-8')
        subprocess.run(['node','../ui/node_modules/@tauri-apps/cli/tauri.js','build','--no-bundle',
                        '--config',str(conf),'--','--locked'],cwd='native',check=True)
        shutil.copyfile('native/target/release/clipkeep.exe',work/(key+'.exe'))

def seed(data):
    # Compile a temporary fixture in this disposable checkout, without changing database code.
    folder=Path('native/core-tests/src/bin')
    perf=(folder/'storage_perf.rs').read_text(encoding='utf-8')
    search=(folder/'storage_perf/search.rs').read_text(encoding='utf-8')
    body=perf[perf.index('fn body('):perf.index('fn main(')]
    body=body.replace('    // Shared', '''    if index % 3 == 0 { return format!("单行-{index:08}") }
    if index % 3 == 1 { return format!("双行-{index:08}\\n第二行") }
    // Shared''')
    fixture=search[search.index('fn fixture('):search.index('// Fixed plain terms')]
    program=source(SEED,'native/tests/n3/seed.rs').decode()
    (folder/'scroll_seed.rs').write_text(program+'\n'+body+fixture,encoding='utf-8')
    subprocess.run(['cargo','run','--release','--locked','--manifest-path','native/core-tests/Cargo.toml',
                    '--bin','scroll_seed','--',str(data)],check=True)

def connect(p,proc):
    until=monotonic()+20
    while monotonic()<until:
        assert proc.poll() is None,proc.returncode
        try:
            browser=p.chromium.connect_over_cdp('http://127.0.0.1:9224',timeout=2500)
            break
        except Exception as exc:
            err=exc
            sleep(.1)
    else:raise err
    for _ in range(100):
        for ctx in browser.contexts:
            for page in ctx.pages:
                if 'tauri.localhost' in page.url:
                    return browser,page
        sleep(.1)
    raise RuntimeError([x.url for ctx in browser.contexts for x in ctx.pages])

def collect(p,work,variant,material,index):
    data=work/'data'
    path=data/'clipkeep.db'
    for ext in ('-wal','-shm'):
        Path(str(path)+ext).unlink(missing_ok=True)
    shutil.copyfile(data/'seed.db',path)
    settings={'hotkeyEnabled':False,'captureImages':False,'checkUpdateOnStart':False,'keepOnBlur':True,
              'retentionDays':0,'maxStorageMb':0,'theme':'light','density':'standard',
              'material':material,'panelOpacity':88}
    (data/'settings.json').write_text(json.dumps(settings))
    profile=work/f'profile-{variant}-{material}-{index}'
    proc=subprocess.Popen([str(work/(variant+'.exe'))],cwd=work,
        env={**os.environ,'WEBVIEW2_USER_DATA_FOLDER':str(profile)})
    root=psutil.Process(proc.pid)
    try:
        browser,page=connect(p,proc)
        errors=[]
        page.on('pageerror',lambda err: errors.append(str(err)))
        page.set_default_timeout(10000)
        page.wait_for_selector('.item.selected')
        actual=page.evaluate("async()=> (await window.__TAURI_INTERNALS__.invoke('get_settings')).dataDir")
        assert Path(actual).resolve()==data.resolve()
        expect(page.locator('.item.selected')).to_have_attribute('data-id','99002')
        out=sample(page,material)
        out['version']=browser.version
        out['round']=index
        out['variant']=variant
        out['commit']=SOURCES[variant]
        assert out['focused']
        assert [r[:2] for r in out['reads']]==[[i,81] for i in range(80,len(out['reads'])*80+1,80)]
        assert len(out['reads'])>=3
        # Exclude these correctness and latency checks from the scroll trace.
        search=page.locator('.search input')
        out['queries']={}
        for query,first in [('00000017',18),('/img ',99991),('/ocr 票据',99991)]:
            page.evaluate('window.__scroll.reads=[]')
            page.evaluate("""q=>{
                window.queryStart=performance.now();
                const el=document.querySelector('.search input');
                el.value=q;
                el.dispatchEvent(new Event('input',{bubbles:true}));
            }""",query)
            expect(search).to_have_value(query)
            page.wait_for_function('id=>window.__scroll.reads.length && Number(document.querySelector(".item.selected")?.dataset.id)===id',arg=first)
            out['queries'][query]=page.evaluate('[performance.now()-window.queryStart,window.__scroll.reads]')
        for i in range(1,9):
            page.eval_on_selector('.list','el=>el.scrollTop=el.scrollHeight')
            page.wait_for_function("i=>window.__scroll.reads.length===i+1",arg=i)
            page.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r())))')
        reads=page.evaluate('window.__scroll.reads')
        for i,row in enumerate(reads):
            assert row[:3]==[i*80,81,99991-i*800],row
        out['paging']=reads
        assert not errors,errors
        children=root.children(recursive=True)
        page.evaluate("""()=>{localStorage.removeItem('clipkeep.ui');
            void window.__TAURI_INTERNALS__.invoke('tray_menu_action',{action:'quit'})}""")
        assert proc.wait(timeout=12)==0
        browser.close()
        _,alive=psutil.wait_procs(children,timeout=10)
        assert not alive,alive
        with sqlite3.connect(path) as db:
            assert db.execute("select count(*),sum(kind='image'),count(delete_at) from clips").fetchone()==(100000,10000,0)
            assert db.execute('select count(*) from image_ocr').fetchone()==(10000,)
        db.close()
        return out
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        if profile.exists():shutil.rmtree(profile,ignore_errors=True)

def main():
    assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
    assert os.environ.get('GITHUB_REF')=='refs/heads/qa/scroll-db337a4'
    assert not (Path(os.environ['APPDATA'])/'com.clipkeep.clipboard.scrollqa').exists()
    work=Path(os.environ['RUNNER_TEMP'])/'scroll'
    output=work.with_name('scroll-results')
    work.mkdir()
    output.mkdir()
    (work/'portable.flag').touch()
    build(work)
    seed(work/'data')
    env={'system':platform.platform(),'cpu':os.environ['PROCESSOR_IDENTIFIER'],
         'threads':os.cpu_count(),'seed':digest(work/'data'/'seed.db'),'sources':SOURCES,
         'run':os.environ['GITHUB_RUN_ID'],'qa':os.environ['GITHUB_SHA'],
         'exe':{key:digest(work/(key+'.exe')) for key in SOURCES}}
    print(env)
    (output/'environment.json').write_text(json.dumps(env))
    materials=['classic','mist','pure']
    with sync_playwright() as p:
        for i in range(ROUNDS+1):
            for m in materials[i%3:]+materials[:i%3]:
                for k in list(SOURCES) if i%2 else list(SOURCES)[::-1]:
                    name=f'{k}-{m}-{i:02}'
                    print('Starting',name,flush=True)
                    s=collect(p,work,k,m,i)
                    (output/(name+'.json')).write_text(json.dumps(s))
                    print(name,s['env'],brief(s),flush=True)

if __name__=='__main__':
    main()
