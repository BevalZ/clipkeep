"""Exercise desktop clipboard actions against mock Tauri IPC in a minimum-size panel."""
import os
from playwright.sync_api import expect, sync_playwright

MOCK = r'''
import {mockIPC, mockWindows} from '/node_modules/@tauri-apps/api/mocks.js';
import {emit} from '/node_modules/@tauri-apps/api/event.js';
mockWindows('main');
window.qa = {calls: [], emit, text: '甲\r\n乙\r\n甲', peers: [
  {address:'a', name:'手机'}, {address:'b', name:'电脑'}
]};
mockIPC(async (cmd, args = {}) => {
  qa.calls.push({cmd, args});
  if (cmd === 'plugin:window|is_visible') return true;
  if (cmd === 'list_groups') return [];
  if (cmd === 'list_clips') return ['甲', '乙', '丙', '图片'].map((preview, i) => ({
    preview, id:i+1, kind:i === 3 ? 'image' : 'text', size:2048, updatedAt:Date.now()
  }));
  if (cmd === 'get_settings') return {settings:{theme:'light', hotkeyEnabled:true, hotkey:'v'},
    hotkeys:[{id:'v',label:'Win+V'}]};
  if (cmd === 'get_update_state') return {kind:'idle'};
  if (cmd === 'get_capture_paused') return 0;
  if (cmd === 'set_capture_pause') return emit('capture-paused-changed', args.minutes > 0 ? Date.now()+500 : args.minutes);
  if (cmd === 'get_clip_text') return qa.text;
  if (cmd === 'paste_clip' && qa.hold) return new Promise((resolve,reject) => {qa.reject = reject;});
  if (cmd === 'get_lan_state') return {peers:qa.peers, lastSent:qa.lastSent};
  if (cmd === 'preview_clean_clips') return {count:1,imageCount:0,totalBytes:2048,protectedCount:0};
  return false;
}, {shouldMockEvents:true});
'''

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.environ.get('CLIPKEEP_QA_BROWSER_EXE'))
    page = browser.new_page(viewport={'width': 340, 'height': 380}, user_agent='Windows NT 10.0')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def intercept(route):
        response = route.fetch()
        route.fulfill(response=response, body=MOCK + '\n' + response.text())

    def calls(cmd):
        return page.evaluate('cmd => qa.calls.filter(c => c.cmd === cmd).map(c => c.args)', cmd)

    page.route('**/src/main.ts*', intercept)
    page.goto('http://127.0.0.1:1420/')
    rows = page.locator('.item')
    batch = page.locator('.batch')
    rows.nth(0).click(modifiers=['Control'])
    rows.nth(2).click(modifiers=['Shift'])
    expect(batch).to_contain_text('已选 3')
    page.keyboard.press('Delete')
    page.keyboard.press('Enter')
    assert not calls('delete_clip') and not calls('paste_clip')
    batch.get_by_text('反序').click()
    batch.locator('select').select_option('custom')
    batch.locator('input').fill('、')
    batch.get_by_text('合并复制').click()
    assert calls('merge_clips') == [{'ids': [3, 2, 1], 'separator': '、'}]

    rows.nth(3).click(modifiers=['Control'])
    rows.nth(1).click()
    expect(batch.locator('.merge')).to_have_count(0)
    batch.get_by_text('顺序粘贴').click()
    expect(batch).to_contain_text('2 / 2')
    page.evaluate('qa.hold = true')
    page.evaluate('qa.emit("sequence-next")')
    page.evaluate('qa.emit("sequence-next")')
    page.evaluate('qa.hold = false; qa.reject("重试")')
    expect(page.get_by_role('status')).to_have_text('重试')
    page.evaluate('qa.emit("sequence-next")')
    expect(batch).to_have_count(0)
    page.evaluate('qa.emit("sequence-next")')
    assert [p['id'] for p in calls('paste_clip')] == [4, 2, 2]
    assert calls('set_paste_sequence') == [{'active': True}, {'active': False}]

    rows.first.click(button='right')
    page.get_by_text('智能粘贴', exact=True).click()
    page.get_by_text('去重复行', exact=True).click()
    assert calls('paste_clip')[-1] == {'id': 1, 'replacement': '甲\r\n乙'}
    assert not calls('update_clip_text')
    page.evaluate('qa.text = "%xx"')
    rows.first.click(button='right')
    page.get_by_text('智能粘贴', exact=True).click()
    page.get_by_text('URL 解码', exact=True).click()
    expect(page.get_by_role('status')).to_have_text('URL 编码无效')
    assert len(calls('paste_clip')) == 4

    page.get_by_title('暂停记录', exact=True).click()
    page.get_by_text('暂停 5 分钟', exact=True).click()
    expect(page.locator('.pause-banner')).to_be_visible()
    expect(page.locator('.pause-banner')).to_have_count(0)
    assert calls('set_capture_pause') == [{'minutes': 5}]

    page.keyboard.press('Control+e')
    expect(page.locator('.send-menu')).to_be_visible()
    assert not calls('send_clip_to_peer')
    page.keyboard.press('Escape')
    page.evaluate('qa.lastSent = "b"')
    page.keyboard.press('Control+e')
    expect(page.get_by_role('status')).to_contain_text('已发送到 电脑')
    assert calls('send_clip_to_peer')[-1]['address'] == 'b'

    search = page.locator('.search input')
    search.fill('/size>1kb clean')
    expect(page.locator('.clean-confirm')).to_be_visible()
    expect(page.locator('.filter-chip')).to_contain_text('> 1 KB')
    search.fill('/size>2mb clean')
    page.keyboard.press('Control+Enter')
    assert not calls('clean_clips')
    assert not errors, errors
    browser.close()
    print('PASS: merge, sequence retry, smart paste, timed pause, quick send, size preview')
