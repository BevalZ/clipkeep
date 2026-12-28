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
  if(cmd==='preview_clean_clips') return {rows:[],preview:{count:0,protectedCount:2}};
  if(cmd==='list_clips') {
    const {scope,groupId,query,offset,limit}=args;
    if(limit===1 && qa.hold) return new Promise(resolve=>qa.resolve=()=>resolve([row(77)]));
    if(query==='等一下') return new Promise(resolve=>qa.resume=()=>resolve([]));
    if(query==='暂时失败' && !qa.fixed) throw '磁盘暂不可用';
    if(qa.empty || query==='零命中' || (scope!=='all' && query!=='长列表')) return [];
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
    assert pastes() == []
    empty = page.locator('.list .empty')
    def button(name):
        return page.get_by_role('button',name=name, exact=True)

    expect(empty).to_contain_text('当前分组没有匹配')
    button('在全部记录中查找').click()
    expect(search).to_have_value('新词')
    expect(search).to_be_focused()
    expect(rows.first).to_contain_text('记录-1')
    search.fill('')
    press('Tab')
    expect(empty).to_contain_text('还没有收藏')
    button('查看全部记录').click()
    expect(rows.first).to_be_visible()
    press('Shift+Tab')
    expect(empty).to_contain_text('这个分组是空的')
    search.fill('等一下')
    page.wait_for_function('!!qa.resume')
    expect(empty).to_contain_text('正在查找')
    expect(empty.locator('button')).to_have_count(0)
    page.evaluate('qa.resume()')
    expect(empty).to_contain_text('当前分组没有匹配')
    button('清空搜索').click()
    expect(search).to_be_focused()
    expect(search).to_have_value('')
    expect(empty).to_contain_text('这个分组是空的')
    button('查看全部记录').click()
    search.fill('零命中')
    expect(empty).to_contain_text('没有匹配的记录')
    expect(button('在全部记录中查找')).to_have_count(0)
    search.fill('暂时失败')
    expect(empty).to_contain_text('磁盘暂不可用')
    expect(page.locator('.search-count')).to_have_count(0)
    expect(button('清空搜索')).to_have_count(0)
    page.evaluate('qa.fixed=true')
    button('重试读取').click()
    expect(search).to_have_value('暂时失败')
    expect(rows.first).to_be_visible()
    expect(search).to_be_focused()
    page.evaluate('qa.empty=true')
    search.fill('')
    expect(empty).to_contain_text('还没有记录')
    page.evaluate('qa.emit("capture-paused-changed", -1)')
    expect(empty).to_contain_text('记录已暂停')
    page.evaluate('qa.emit("capture-paused-changed", 0)')
    press('Tab')
    search.fill('/img clean')
    expect(empty).to_contain_text('受保护')
    expect(empty.locator('button')).to_have_count(0)
    press('Control+Enter')
    assert not page.evaluate('qa.calls.some(c=>c.cmd==="clean_clips")')
    assert pastes() == []
    assert not errors, errors
    print('PASS: deep scoped number shortcuts, delayed results, keyboard refocus, empty states and retry')
    browser.close()
