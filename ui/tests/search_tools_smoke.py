"""Search actions in populated, empty and delayed views using the app's mock IPC."""
import os
from playwright.sync_api import expect, sync_playwright

MOCK = r'''
import {mockIPC, mockWindows} from '/node_modules/@tauri-apps/api/mocks.js';
import {emit} from '/node_modules/@tauri-apps/api/event.js';
mockWindows('main');
window.qa = {emit, calls: [], theme: 'light'};
const row = id => ({id, kind:'text', preview:'记录-' + id, favorite:false, pinned:false,
    size:100, updatedAt:Date.now(), groupId:null, truncated:false});
mockIPC(async (cmd,args={}) => {
  qa.calls.push({cmd,args});
  if(cmd==='plugin:window|is_visible') return true;
  if(cmd==='list_groups') return [{id:9, name:'工作',sortOrder:0}];
  if(cmd==='get_settings') return {settings:{theme:qa.theme,density:'standard'},hotkeys:[]};
  if(cmd==='get_update_state') return {kind:'idle'};
  if(cmd==='get_capture_paused') return 0;
  if(cmd==='list_clips') {
    const {scope,groupId,query,offset,limit}=args;
    if(limit===1 && qa.hold) return new Promise(resolve=>qa.resolve=()=>resolve([row(77)]));
    const base = query==='长列表' ? (scope==='group' && groupId===9 ? 3000 : scope==='fav' ? 2000 : 1000) : 0;
    const count = base ? 1210 : 9;
    return Array.from({length:Math.min(limit,Math.max(0,count-offset))},(_,i)=>row(base+offset+i+1));
  }
  return false;
},{shouldMockEvents:true});
'''

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CLIPKEEP_QA_BROWSER_EXE'))
    page = browser.new_page(viewport={'width':340,'height':380}, user_agent='Windows NT 10.0')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def intercept(route):
        response = route.fetch()
        route.fulfill(response=response, body=MOCK + '\n' + response.text())

    page.route('**/src/main.ts*', intercept)
    page.goto('http://127.0.0.1:1420/')
    search = page.locator('.search input')
    rows = page.locator('.item')
    press = page.keyboard.press

    def pastes():
        return page.evaluate('qa.calls.filter(c=>c.cmd==="paste_clip").map(c=>c.args.id)')

    def deep(base):
        expect(rows.first).to_contain_text(f'记录-{base+1}')
        for _ in range(24):
            page.locator('.list').evaluate('el => el.scrollTop = el.scrollHeight')
            page.wait_for_timeout(65)
            if rows.count() and str(base+1210) in rows.last.inner_text():
                break
        expect(rows.last).to_contain_text(f'记录-{base+1210}')
        expect(page.locator('.shortcut-badge')).to_have_count(0)

    expect(rows.first).to_contain_text('记录-1')
    search.fill('长列表')
    for base in (1000, 2000, 3000):
        if base != 1000:
            press('Tab')
        deep(base)
        page.evaluate('qa.calls=[]')
        press('Control+3')
        page.wait_for_function('qa.calls.some(c=>c.cmd==="paste_clip")')
        assert pastes() == [base+3], (base, pastes())

    page.evaluate('qa.hold=true; qa.calls=[]')
    press('Control+9')
    page.wait_for_function('!!qa.resolve')
    press('Control+9')
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="list_clips" && c.args.limit===1).length') == 1
    search.evaluate('el=>el.blur()')
    press('Control+f')
    expect(search).to_be_focused()
    assert search.evaluate('el=>[el.selectionStart,el.selectionEnd]') == [0,3]
    page.keyboard.insert_text('新词')
    expect(search).to_have_value('新词')
    page.evaluate('qa.resolve()')
    expect(rows.first).to_contain_text('记录-1')
    assert pastes() == []
    assert not errors, errors
    print('PASS: deep scoped number shortcuts, delayed results, keyboard refocus')
    browser.close()
