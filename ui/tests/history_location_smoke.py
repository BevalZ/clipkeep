"""Jump from filtered results to the exact card in virtualized, unfiltered history."""
import os
from playwright.sync_api import expect, sync_playwright

MOCK = r'''
import {mockIPC, mockWindows} from '/node_modules/@tauri-apps/api/mocks.js';
import {emit} from '/node_modules/@tauri-apps/api/event.js';
mockWindows('main');
const historyRows = Array.from({length: 2500}, (_, i) => ({
  id: 7000 - i, kind: i === 160 ? 'image' : 'text', source: i === 160 ? '草图.png' : null,
  preview: '记录-' + i, favorite: i === 160, pinned: i === 0, size: 100,
  updatedAt: 10000000 - i, groupId: null
}));
window.qa = {emit, calls: [], density:'standard', historyRows};
mockIPC(async (cmd, args={}) => {
  qa.calls.push({cmd, args});
  if (cmd === 'plugin:window|is_visible') return true;
  if (cmd === 'list_groups') return [{id:9,name:'测试分组',sortOrder:0}];
  if (cmd === 'get_settings') return {settings:{theme:'light', density:qa.density}, hotkeys:[]};
  if (cmd === 'get_update_state') return {kind:'idle'};
  if (cmd === 'get_capture_paused') return 0;
  if (cmd === 'get_clip_text') return '文本全文';
  if (cmd === 'list_clips') {
    const {query, scope, offset, limit} = args;
    if (query === '延迟') return new Promise(resolve => { qa.finish = () => resolve([historyRows[500]]); });
    if (query === '失败') throw '无法读取';
    const rows = query === '早期' ? [historyRows[1800], historyRows[1899]]
      : query === '末尾' ? [historyRows.at(-1)] : query === '开头' ? [historyRows[0]]
      : scope === 'group' ? [historyRows[320]]
      : scope === 'fav' || query ? [historyRows[160]] : historyRows;
    return rows.slice(offset, offset + limit);
  }
  if (cmd === 'locate_clip') {
    const index = historyRows.findIndex(c => c.id === args.id);
    if (qa.missing || index < 0) return null;
    const offset = Math.max(0, index - Math.floor(args.limit / 2));
    const result = {offset, rows:historyRows.slice(offset, offset + args.limit)};
    if (qa.hold) return new Promise(resolve => { qa.resume = () => resolve(result); });
    return result;
  }
  return false;
}, {shouldMockEvents:true});
'''

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CLIPKEEP_QA_BROWSER_EXE'))
    page = browser.new_page(viewport={'width': 400, 'height': 600}, user_agent='Windows NT 10.0')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def intercept(route):
        response = route.fetch()
        route.fulfill(response=response, body=MOCK + '\n' + response.text())

    page.route('**/src/main.ts*', intercept)
    page.goto('http://127.0.0.1:1420/')
    search = page.locator('.search input')
    rows = page.locator('.item')
    history = page.locator('.list')

    def centered(text):
        expect(search).to_have_value('')
        target = page.locator('.item.located')
        expect(target).to_contain_text(text)
        target.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        delta = target.evaluate('''el => {
            const card = el.getBoundingClientRect(), list = el.parentElement.getBoundingClientRect();
            return card.y + card.height/2 - list.y - list.height/2;
        }''')
        assert abs(delta) <= 1, (text, delta)
        assert rows.count() < 24

    expect(rows.first).to_contain_text('记录-0')
    search.fill('早期')
    expect(rows).to_have_count(2)
    rows.last.click(button='right')
    page.locator('.clip-menu').get_by_text('定位到历史记录').click()
    centered('记录-1899')
    expect(history).to_contain_text('记录-1898')
    expect(history).to_contain_text('记录-1900')
    page.keyboard.press('ArrowDown')
    expect(page.locator('.item.selected')).to_contain_text('记录-1900')

    # Load both sides of the initial window. Prepending must preserve the visible row.
    history.evaluate('el => el.scrollTop = 0')
    page.wait_for_function('document.querySelector(".list").scrollTop > 5000')
    expect(history).to_contain_text('记录-1818')
    history.evaluate('el => el.scrollTop = el.scrollHeight')
    page.wait_for_function('''() => {
        const el = document.querySelector(".list");
        return el.scrollTop + el.clientHeight < el.scrollHeight - 5000;
    }''')
    expect(history).to_contain_text('记录-1979')
    page.get_by_role('button', name='回到列表顶部').click()
    expect(rows.first).to_contain_text('记录-0')

    page.get_by_role('button', name='收藏', exact=True).first.click()
    search.fill('/img 草图')
    expect(rows).to_have_count(1)
    expect(page.locator('.filter-chip')).to_have_count(1)
    rows.first.hover()
    rows.first.get_by_role('button', name='定位到历史记录').click()
    centered('草图.png')
    expect(page.locator('.primary-tab.active')).to_have_text('剪贴板')
    expect(page.locator('.filter-chip')).to_have_count(0)
    expect(history).to_contain_text('记录-159')
    expect(history).to_contain_text('记录-161')
    page.set_viewport_size({'width':480, 'height':800})
    centered('草图.png')

    page.get_by_role('button', name='选择分组').click()
    page.get_by_role('button', name='打开分组 测试分组').click()
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text('记录-320')
    page.keyboard.press('Control+j')
    centered('记录-320')
    # A new entry arriving while we read must not displace the located card.
    page.evaluate('''() => {
        qa.historyRows.unshift({...qa.historyRows[0], id:9999, preview:'新记录'});
        return qa.emit("clips-changed");
    }''')
    centered('记录-320')
    page.evaluate('qa.historyRows.shift()')

    for density, height, query, text in [('compact', 769, '开头', '记录-0'), ('comfortable', 380, '末尾', '记录-2499')]:
        page.set_viewport_size({'width':340, 'height':height})
        page.evaluate('d => {qa.density = d; return qa.emit("settings-changed")}', density)
        search.fill(query)
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text(text)
        page.keyboard.press('Control+j')
        centered(text)

    search.fill('早期')
    expect(rows).to_have_count(2)
    page.keyboard.press('Control+Space')
    page.locator('.preview-head').get_by_role('button', name='定位到历史记录').click()
    expect(page.locator('.preview-panel')).to_have_count(0)
    centered('记录-1800')

    # A deleted match or late response must not replace a more recent view.
    search.fill('开头')
    expect(rows).to_have_count(1)
    page.evaluate('qa.missing = true')
    page.keyboard.press('Control+j')
    expect(page.get_by_role('status')).to_contain_text('已不存在')
    expect(search).to_have_value('开头')
    page.evaluate('qa.missing = false; qa.hold = true')
    page.keyboard.press('Control+j')
    page.wait_for_function('!!qa.resume')
    search.fill('末尾')
    page.evaluate('qa.resume(); qa.resume = null')
    expect(rows.first).to_contain_text('记录-2499')
    expect(search).to_have_value('末尾')
    page.keyboard.press('Control+j')
    page.wait_for_function('!!qa.resume')
    page.evaluate('async () => {await qa.emit("window-hidden"); qa.resume()}')
    expect(rows).to_have_count(0)
    assert not page.evaluate('qa.calls.some(c => ["paste_clip","copy_clip","delete_clip","clean_clips"].includes(c.cmd))')
    # Each new query must invalidate old actions during debounce, IPC and failure.
    page.mouse.move(1, 1)
    page.evaluate('qa.hold=false; qa.calls=[]; qa.emit("window-shown")')
    expect(rows.first).to_be_visible()
    search.fill('早期')
    expect(rows).to_have_count(2)
    search.fill('延迟')
    page.keyboard.press('Enter')
    page.wait_for_function('!!qa.finish')
    expect(rows).to_have_count(0)
    for key in ['Control+d', 'Shift+Enter', 'Control+1', 'Control+j', 'Control+e', 'Enter']:
        page.keyboard.press(key)
    page.evaluate('qa.finish()')
    expect(rows.first).to_contain_text('记录-500')
    search.fill('失败')
    expect(page.get_by_role('status')).to_contain_text('无法读取')
    page.keyboard.press('Enter')
    assert not page.evaluate('qa.calls.some(c => ["paste_clip", "copy_clip", "delete_clip", "locate_clip", "send_clip_to_peer"].includes(c.cmd))')

    # Reopen the deep history window. Both highlight and keyboard target must
    # follow the reviewed ID, including changes above it while hidden.
    for density in ['standard', 'compact', 'comfortable']:
        page.evaluate('d => {qa.density = d; return qa.emit("settings-changed")}', density)
        search.fill('早期')
        expect(rows).to_have_count(2)
        page.keyboard.press('ArrowDown')
        page.keyboard.press('Control+j')
        centered('记录-1899')
        page.evaluate('() => qa.emit("window-hidden")')
        expect(rows).to_have_count(0)
        page.evaluate('qa.historyRows.unshift({...qa.historyRows[0],id:9999,preview:"新记录"})')
        page.evaluate('() => qa.emit("window-shown")')
        centered('记录-1899')
        expect(page.locator('.item.selected')).to_contain_text('记录-1899')
        page.evaluate('qa.calls=[]')
        page.keyboard.press('Enter')
        assert page.evaluate('qa.calls.filter(c=>c.cmd==="paste_clip").map(c=>c.args.id)') == [5101]
        page.evaluate('qa.historyRows.shift()')

    page.evaluate('() => qa.emit("window-hidden")')
    page.evaluate('qa.historyRows.splice(1899,1); qa.calls=[]')
    page.evaluate('() => qa.emit("window-shown")')
    expect(page.get_by_role('status')).to_contain_text('重新选择')
    page.keyboard.press('Enter')
    page.keyboard.press('Control+d')
    assert not page.evaluate('qa.calls.some(c => ["paste_clip","delete_clip"].includes(c.cmd))')
    assert not errors, errors
    browser.close()
    print('PASS: history location, paging, density, boundaries, preview, stale responses')
