"""Build isolated, instrumented frontend copies and drive production Vue with Tauri mocks."""
from pathlib import Path
import os,json,sys,subprocess,shutil
from playwright.sync_api import sync_playwright
from scroll_probe import instrument, sample, brief

MOCK = r"""
import {mockIPC, mockWindows} from '@tauri-apps/api/mocks';
mockWindows('main');
const material = new URLSearchParams(location.search).get('material');
const rows=Array.from({length:100000},(_,i)=>{
  const image=i%10===0;
  const preview=i%3===0?'消息-'+i:i%3===1?'标题-'+i+'\n第二行':'长句编号-'+i+' 测试'.repeat(50);
  return {id:100000-i,kind:image?'image':'text',preview,source:image?'capture.png':null,appName:'Demo',
          hasOcr:image,width:image?96:null,height:image?64:null,note:i%7===0?'备注 #工作':null,
          favorite:false,pinned:false,size:100,updatedAt:1704067200000-i*1000,groupId:null,thumb:null};
});
mockIPC(async (cmd,args={})=>{
  if(cmd==='plugin:window|is_visible') return true;
  if(cmd==='list_groups') return [];
  if(cmd==='get_settings') return {settings:{theme:'light',density:'standard',material,panelOpacity:88},hotkeys:[]};
  if(cmd==='get_update_state') return {kind:'idle'};
  if(cmd==='get_capture_paused') return 0;
  if(cmd==='list_clips') return rows.slice(args.offset,args.offset+args.limit);
  return false;
},{shouldMockEvents:true});
"""
def build(root,source):
    shutil.copytree(source,root,ignore=shutil.ignore_patterns('node_modules','dist','tests','.git'))
    (root/'node_modules').symlink_to(Path('ui/node_modules').resolve(),target_is_directory=True)
    src=root/'src'
    instrument(src)
    (src/'mock.js').write_text(MOCK)
    main=src/'main.ts'
    main.write_text('import "./mock.js";\n'+main.read_text())
    subprocess.run(['npm','run','build'],cwd=root,check=True)

def run(p,root,material,duration):
    browser=p.chromium.launch()
    page=browser.new_page(viewport={'width':400,'height':600},locale='zh-CN',timezone_id='Asia/Shanghai',user_agent='Windows NT 10.0')
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def route(r):
        name=r.request.url.split('?',1)[0].split('localhost/',1)[1] or 'index.html'
        path=root/'dist'/name
        if path.is_file():r.fulfill(path=path)
        else:r.fulfill(status=404,body='missing')
    page.route('http://localhost/**',route)
    try:
        page.goto('http://localhost/?material='+material)
        stats=sample(page,material,duration)
        stats['env']['chromium']=browser.version
        assert not errors,errors
        return stats
    finally:
        if errors:print('Page errors:',errors)
        browser.close()

if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    if sys.argv[2]=='build':
        build(folder,Path(sys.argv[3]))
    else:
        variants=sys.argv[2].split(',')
        materials=sys.argv[3].split(',')
        with sync_playwright() as p:
            for i in range(int(sys.argv[4])+1):
                for material in materials[i%len(materials):]+materials[:i%len(materials)]:
                    for key in variants if i%2 else variants[::-1]:
                        name=f'{key}-{material}-{i:02}'
                        dest=folder/(name+'.json')
                        if dest.exists():continue
                        s=run(p,folder/key,material,int(sys.argv[5]))
                        dest.write_text(json.dumps(s))
                        print(name,brief(s),flush=True)
