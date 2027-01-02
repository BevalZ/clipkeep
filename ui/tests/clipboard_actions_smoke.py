"""Exercise desktop clipboard actions against mock Tauri IPC in a minimum-size panel."""
import os
import re
from playwright.sync_api import expect, sync_playwright
from batch_delete import check_batch_delete
from group_directory import check_group_directory
from preview_parts import check_preview_parts

MOCK = r'''
import {mockIPC, mockWindows} from '/node_modules/@tauri-apps/api/mocks.js';
import {emit} from '/node_modules/@tauri-apps/api/event.js';
mockWindows('main');
window.qa = {calls: [], emit, text: '甲\r\n乙\r\n甲', peers: [
  {address:'a', name:'手机'}, {address:'b', name:'电脑'}
]};
qa.settings = {theme:'light', hotkeyEnabled:true, hotkey:'v', ignoredApps:[], maxStorageMb:500, retentionDays:0};
qa.details = {1:{note:'客户回复 #售后 #退款'}, 2:{note:'常用地址 #售后'}, 3:{note:'物流信息 #跟进'}};
mockIPC(async (cmd, args = {}) => {
  qa.calls.push({cmd, args});
  if (cmd === 'plugin:window|is_visible') return true;
  if (cmd === 'move_clip' && qa.assigned) {
    qa.assigned[args.id] = args.groupId;
    await emit('clips-changed');
    return;
  }
  if (cmd === 'list_groups') return qa.groups ?? [];
  if (cmd === 'create_group' && qa.holdGroup) return new Promise((resolve, reject) => {
    qa.finishGroup = ok => {
      if (!ok) return reject('旧分组保存失败');
      const group = {id:qa.groups.length+1, name:args.name};
      qa.groups.push(group);
      resolve(group);
    };
  });
  if (cmd === 'create_group') throw '无法创建分组 ' + 'x'.repeat(128);
  if (cmd === 'arm_paste_combo') {
    if (qa.comboFailure) throw '组合中有记录被修改或移除，请重新选择';
    await emit('window-hidden');
    return;
  }
  if (cmd === 'list_clips') return ['甲', '乙', '丙', '图片'].map((preview, i) => ({
    ...qa.details?.[i+1], preview, id:i+1, kind:i === 3 ? 'image' : 'text', size:2048, updatedAt:Date.now(),
    pinned:qa.pins && i < 2, appName:'chrome.exe', useCount:7, masked:qa.settings.maskSensitive && i === 0
  })).filter(row => !qa.deleted?.includes(row.id) && (!qa.combo || row.preview.includes(args.query))
    && (!qa.assigned || args.scope !== 'group' ||
        (qa.assigned[row.id] === args.groupId && row.preview.includes(args.query))));
  if (cmd === 'delete_clip' || (cmd === 'batch_update' && args.action === 'delete')) {
    if (qa.deleteError) throw qa.deleteError;
    qa.deleted = cmd === 'delete_clip' ? [args.id] : args.ids;
    await emit('clips-changed');
    await new Promise(resolve => setTimeout(resolve, 50));
    return Date.now()+5000;
  }
  if (cmd === 'undo_delete') {
    const count = qa.deleted.length;
    qa.deleted = [];
    await emit('clips-changed');
    return count;
  }
  if (cmd === 'paste_text_file') return;
  if (cmd === qa.delayCommand) {
    qa.delayCommand = null;
    await new Promise(resolve => { qa.resumeCommand = resolve; });
  }
  if (cmd === 'preview_template' && qa.templateError) throw qa.templateError;
  if (cmd === 'preview_template') return {text:'您好，申请已于 2026-12-22 受理。\n'.repeat(20), cursorMoves:0, masked:false};
  if (cmd === 'get_note' && qa.noteError) throw qa.noteError;
  if (cmd === 'get_note') return qa.details?.[args.id]?.note ?? null;
  if (cmd === 'set_details') {
    if (qa.noteSaveError) throw qa.noteSaveError;
    qa.details ??= {};
    qa.details[args.id] = args;
    return emit('clips-changed');
  }
  if (qa.diskError && (cmd === 'get_storage_usage' || cmd === 'preview_expiry')) throw qa.diskError;
  if (cmd === 'get_storage_usage') return {ordinaryBytes:0,protectedBytes:0,databaseBytes:0};
  if (cmd === 'preview_expiry') return {count:3,imageCount:1,totalBytes:4096};
  if (cmd === 'save_selection') return true;
  if (cmd === 'get_settings') return {mcpSupported:qa.mcpSupported, settings:structuredClone(qa.settings),
    hotkeys:[{id:'v',label:'Win+V'}]};
  if (cmd === 'update_settings') {
    Object.assign(qa.settings, args.patch);
    await emit('settings-changed');
    return structuredClone(qa.settings);
  }
  if (cmd === 'get_update_state') return {kind:'idle'};
  if (cmd === 'get_capture_paused') return 0;
  if (cmd === 'set_capture_pause') return emit('capture-paused-changed', args.minutes > 0 ? Date.now()+500 : args.minutes);
  if (cmd === 'get_clip_text') {
    if (qa.readError) throw qa.readError;
    return qa.text;
  }
  if (cmd === 'update_clip_text') {
    if (qa.writeError) throw '保存文本失败';
    qa.text = args.text;
    return;
  }
  if (cmd === 'paste_clip' && qa.hold) return new Promise((resolve,reject) => {qa.reject = reject;});
  if (cmd === 'get_lan_state') return {peers:qa.peers, lastSent:qa.lastSent, localCodes:[]};
  if (cmd === 'send_clip_to_peer' && args.id === qa.failId) throw '设备离线';
  if (cmd === 'preview_clean_clips') return {
    rows:[{preview:'待清理',id:1,kind:'text',size:2048,updatedAt:Date.now()}],
    preview:{count:1,imageCount:0,totalBytes:2048,protectedCount:0,revision:qa.review ?? 'original'}
  };
  if (cmd === 'clean_clips') {
    if (args.revision === 'original') { qa.review='revised'; return null; }
    return {deletedCount:1,imageCount:0,freedBytes:2048,protectedCount:0};
  }
  if (cmd === 'preview_import') {
    if (qa.invalidBackup) throw '无法读取备份';
    return {count:12,imageCount:3,ocrCount:2,duplicateCount:4,groupCount:2,...qa.backup};
  }
  if (cmd === 'confirm_import') return '已导入 8 条记录';
  if (cmd === 'cancel_import') return;
  return false;
}, {shouldMockEvents:true});
'''

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.environ.get('CLIPKEEP_QA_BROWSER_EXE'))
    errors = []

    def intercept(route):
        response = route.fetch()
        route.fulfill(response=response, body=MOCK + '\n' + response.text())

    def open_panel():
        panel = browser.new_page(viewport={'width': 340, 'height': 380}, user_agent='Windows NT 10.0')
        panel.on('pageerror', lambda error: errors.append(str(error)))
        panel.route('**/src/main.ts*', intercept)
        panel.goto('http://127.0.0.1:1420/')
        return panel

    def calls(cmd):
        return page.evaluate('cmd => qa.calls.filter(c => c.cmd === cmd).map(c => c.args)', cmd)

    page = open_panel()
    check_group_directory(page, calls)
    page.close()

    page = open_panel()
    check_batch_delete(page, calls)
    page.close()

    page = open_panel()
    rows = page.locator('.item')
    expect(rows.first).to_be_visible()
    page.evaluate('qa.combo = true')
    page.get_by_role("button", name="粘贴 Combo").click()
    combo = page.locator(".combo")
    search = combo.get_by_role("textbox")
    expect(search).to_be_focused()
    expect(combo.get_by_role("button", name="确认组合")).to_be_disabled()
    for text in ["丙", "甲", "乙"]:
        search.fill(text)
        expect(combo.locator(".candidate")).to_have_count(1)
        expect(combo.locator(".candidate .name")).to_have_text(text)
        combo.locator(".candidate").click()
    order = combo.locator("ol .name")
    expect(order).to_have_text(["丙", "甲", "乙"])
    combo.locator("ol li").first.drag_to(combo.locator("ol li").nth(1))
    expect(order).to_have_text(["甲", "丙", "乙"])
    combo.get_by_role("button", name="上移第 3 条").click()
    expect(order).to_have_text(["甲", "乙", "丙"])
    combo.get_by_role("button", name="移除第 2 条").click()
    expect(order).to_have_text(["甲", "丙"])
    assert combo.evaluate("el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight")
    combo.locator("select").select_option("space")
    page.evaluate("qa.comboFailure = true")
    combo.get_by_role("button", name="确认组合").click()
    expect(combo.get_by_role("alert")).to_contain_text("重新选择")
    expect(order).to_have_text(["甲", "丙"])
    page.evaluate("qa.comboFailure = false")
    combo.get_by_role("button", name="确认组合").click()
    expect(combo).to_have_count(0)
    request = calls("arm_paste_combo")[-1]
    assert request["separators"] == ["space"] and [p["id"] for p in request["picks"]] == [1, 3]
    assert all(set(p) == {"id", "updatedAt"} for p in request["picks"])
    assert not calls("paste_clip")
    page.evaluate('qa.combo = false; qa.emit("window-shown", false)')
    expect(rows.first).to_be_visible()
    page.get_by_role("button", name="粘贴 Combo").click()
    expect(search).to_be_focused()
    expect(order).to_have_count(0)
    page.keyboard.press("Escape")
    expect(page.locator(".search input")).to_be_focused()
    print("PASS Combo: search, order, drag, move, remove, stale, confirm, clear, Escape")

    page.get_by_role("button", name="粘贴 Combo").click()
    for i in range(4):
        combo.locator(".candidate").nth(i).click()
    gaps = combo.locator(".gap button")
    default = combo.get_by_role("combobox", name="切换键")
    dialog = combo.get_by_role("dialog")
    choice = dialog.get_by_role("combobox", name="插入方式")
    literal = dialog.get_by_role("textbox", name="插入文字")
    apply = dialog.get_by_role("button", name="应用")
    expect(gaps).to_have_count(3)
    expect(default).to_have_value("tab")
    default.select_option("text")
    expect(apply).to_be_disabled()
    literal.fill("a" * 129)
    expect(apply).to_be_disabled()
    literal.fill("a\tb")
    expect(apply).to_be_disabled()
    literal.fill(", ")
    apply.click()
    expect(gaps).to_have_text(["「, 」"] * 3)
    combo.get_by_role("button", name="编辑默认文字").click()
    literal.fill("取消编辑")
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()
    expect(gaps.first).to_have_text("「, 」")
    gaps.nth(0).click()
    choice.select_option("text")
    dialog.get_by_role("button", name="、", exact=True).click()
    apply.click()
    gaps.nth(1).click()
    choice.select_option("enter")
    apply.click()
    expect(combo.locator(".hint")).to_contain_text("提交表单")
    default.select_option("none")
    expect(gaps).to_have_text(["「、」", "Enter · 回车", "不插入"])
    gaps.nth(2).click()
    choice.select_option("text")
    literal.fill("🧭" * 128)
    expect(apply).to_be_enabled()
    assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().bottom <= innerHeight")
    apply.click()
    assert combo.locator("ol").evaluate("el => el.scrollWidth <= el.clientWidth")
    gaps.nth(2).click()
    choice.select_option("inherit")
    apply.click()
    default.select_option("text")
    literal.fill(", ")
    apply.click()
    combo.get_by_role("button", name="上移第 2 条").click()
    expect(order).to_have_text(["乙", "甲", "丙", "图片"])
    expect(gaps).to_have_text(["「、」", "Enter · 回车", "「, 」"])
    assert combo.evaluate("el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight")
    page.evaluate("qa.comboFailure = true")
    combo.get_by_role("button", name="确认组合").click()
    expect(combo.get_by_role("alert")).to_contain_text("重新选择")
    assert calls("arm_paste_combo")[-1]["separators"] == [{"text": "、"}, "enter", {"text": ", "}]
    combo.get_by_role("button", name="移除第 2 条").click()
    expect(gaps).to_have_text(["「、」", "「, 」"])
    combo.get_by_role("button", name="移除第 3 条").click()
    expect(gaps).to_have_count(1)
    gaps.first.click()
    choice.select_option("inherit")
    apply.click()
    default.select_option("enter")
    page.evaluate("qa.comboFailure = false")
    combo.get_by_role("button", name="确认组合").click()
    expect(combo).to_have_count(0)
    assert calls("arm_paste_combo")[-1]["separators"] == ["enter"]
    page.evaluate('qa.emit("window-shown", false)')
    expect(rows.first).to_be_visible()
    print("PASS Combo separators: custom text, mixed gaps, reset, reorder, remove, cancel, Enter and bounds")
    check_preview_parts(page, calls)

    # A focused button can receive a native click independently of list shortcuts.
    def check_delete_keys(confirm):
        confirm.focus()
        for key in ('Shift+Enter', 'Control+Enter', 'Alt+Enter', 'Shift+Space', 'Control+Space', 'Alt+Space'):
            page.keyboard.press(key)
            assert not calls('delete_clip') and not any(c['action'] == 'delete' for c in calls('batch_update')), key
            expect(confirm).to_be_focused()

    page.locator('.search input').focus()
    page.keyboard.press('Delete')
    modal = page.locator('.delete-modal')
    cancel = modal.locator('.group-cancel')
    option = modal.locator('.delete-modal-opt input')
    expect(cancel).to_be_focused()
    page.keyboard.press('Shift+Tab')
    expect(option).to_be_focused()
    page.keyboard.press('Shift+Tab')
    expect(modal.locator('.group-delete-confirm')).to_be_focused()
    page.keyboard.press('Tab')
    expect(option).to_be_focused()
    page.keyboard.press('Tab')
    expect(cancel).to_be_focused()
    check_delete_keys(modal.locator('.group-delete-confirm'))
    modal.locator('.group-cancel').press('Enter')
    expect(modal).to_have_count(0)
    expect(page.locator('.search input')).to_be_focused()
    page.keyboard.press('Space')
    preview = page.locator('.preview-panel')
    expect(preview).to_be_focused()
    page.keyboard.press('Delete')
    expect(cancel).to_be_focused()
    page.keyboard.press('Escape')
    expect(preview).to_be_focused()
    page.keyboard.press('Escape')
    expect(page.locator('.search input')).to_be_focused()
    assert not calls('delete_clip') and not calls('paste_clip')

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
    page.keyboard.press('Delete')
    expect(page.locator('.batch-menu')).to_have_count(0)
    assert not calls('batch_update')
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

    # Double-click edits the displayed full text. Keep selection across CRLFs and scrolling.
    panel = page.locator('.preview-panel')
    content = panel.locator('.preview-content')
    editor = panel.get_by_role('textbox', name='编辑文本')
    page.evaluate(r"qa.text = 'first\r\n'.repeat(30) + 'target'")
    rows.first.hover()
    page.keyboard.press('Space')
    expect(content).to_contain_text('target')
    content.click()
    expect(editor).to_have_count(0)
    top, position = content.evaluate("""el => {
        el.scrollTop = el.scrollHeight;
        const range = document.createRange();
        range.setStart(el.firstChild, el.textContent.indexOf('target'));
        range.setEnd(el.firstChild, el.textContent.length);
        const word = range.getBoundingClientRect(), box = el.getBoundingClientRect();
        return [el.scrollTop, {x:word.left - box.left + 6, y:word.top - box.top + 4}];
    }""")
    assert top > 0
    content.dblclick(position=position)
    expect(editor).to_be_focused()
    assert editor.evaluate('el=>el.value.slice(el.selectionStart,el.selectionEnd)') == 'target'
    assert abs(editor.evaluate('el=>el.scrollTop') - top) <= 1
    page.keyboard.insert_text('draft')
    page.keyboard.press('Escape')
    expect(content).to_contain_text('target')
    expect(panel).to_be_focused()
    assert abs(content.evaluate('el=>el.scrollTop') - top) <= 1
    for action in ('keyboard', 'button'):
        if action == 'keyboard':
            page.keyboard.press('F2')
        else:
            panel.get_by_text('编辑', exact=True).click()
        expect(editor).to_be_focused()
        assert abs(editor.evaluate('el=>el.scrollTop') - top) <= 1
        editor.evaluate('el=>el.scrollTop=0')
        editor.press('Escape')
        assert abs(content.evaluate('el=>el.scrollTop') - top) <= 1
    assert not calls('update_clip_text')
    content.dblclick()
    page.evaluate('qa.writeError=true')
    editor.fill('放弃这次修改')
    editor.press('Control+Enter')
    expect(panel.get_by_role('alert')).to_have_text('保存文本失败')
    editor.press('Escape')
    expect(panel).to_be_focused()
    expect(panel.get_by_role('alert')).to_have_count(0)
    expect(content).to_contain_text('target')
    expect(panel.get_by_role('button', name='拆分', exact=True)).to_be_enabled()
    page.keyboard.press('F2')
    expect(editor).to_be_focused()
    editor.fill('修改后的正文')
    page.evaluate("qa.delayCommand = 'update_clip_text'")
    panel.get_by_role('button', name='保存', exact=True).click()
    expect(panel.get_by_role('button', name='保存中…')).to_be_disabled()
    expect(editor).to_be_focused()
    expect(editor).not_to_be_editable()
    page.keyboard.insert_text('未提交的内容')
    page.keyboard.press('Control+Enter')
    page.evaluate('qa.resumeCommand()')
    expect(editor).to_have_accessible_description('保存文本失败')
    expect(editor).to_be_editable()
    expect(editor).to_be_focused()
    expect(editor).to_have_value('修改后的正文')
    page.evaluate('qa.writeError=false')
    editor.press('Control+Enter')
    expect(content).to_have_text('修改后的正文')
    expect(panel).to_be_focused()
    assert calls('update_clip_text') == [{'id': 1, 'text': '放弃这次修改'}] + [{'id': 1, 'text': '修改后的正文'}] * 2
    page.keyboard.press('Escape')
    page.evaluate('qa.text=JSON.stringify({id:42})')
    page.keyboard.press('Space')
    panel.get_by_text('格式化 JSON', exact=True).click()
    content.dblclick()
    expect(editor).to_have_value('{\n  "id": 42\n}')
    editor.press('Escape')
    panel.get_by_text('编辑', exact=True).click()
    expect(editor).to_be_focused()
    editor.press('Escape')
    page.keyboard.press('Escape')
    page.evaluate("qa.readError = '读取全文失败 ' + 'x'.repeat(512) + '.txt'")
    page.keyboard.press('Space')
    failure = panel.get_by_role('alert')
    expect(failure).to_contain_text('读取全文失败')
    expect(failure).to_contain_text('.txt')
    assert failure.evaluate('el=>el.scrollWidth<=el.clientWidth && el.scrollHeight>el.clientHeight')
    expect(panel.get_by_text('编辑', exact=True)).to_be_in_viewport(ratio=1)
    content.dblclick()
    expect(editor).to_have_count(0)
    page.keyboard.press('Escape')
    page.evaluate('qa.readError=false')
    assert len(calls('update_clip_text')) == 3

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
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text('待清理')
    assert calls('preview_clean_clips')[-1]['limit'] == 81
    assert not any(c['query'] == '/size>1kb clean' for c in calls('list_clips'))
    expect(page.locator('.filter-chip')).to_contain_text('> 1 KB')
    search.fill('/size>2mb clean')
    page.keyboard.press('Control+Enter')
    assert not calls('clean_clips')
    search.fill('/text clean')
    expect(page.locator('.clean-confirm')).to_be_enabled()
    page.keyboard.press('Control+Enter')
    expect(page.get_by_role('status')).to_contain_text('未删除')
    expect(search).to_have_value('/text clean')
    expect(page.locator('.clean-confirm')).to_be_enabled()
    assert [c['revision'] for c in calls('clean_clips')] == ['original']
    page.locator('.clean-confirm').click()
    expect(page.get_by_role('status')).to_contain_text('已清理 1 条')
    assert [c['revision'] for c in calls('clean_clips')] == ['original','revised']
    search.fill('/freq clean')
    expect(page.locator('.clean-banner')).to_have_count(0)
    search.fill('/app:chrome /freq ')
    expect(rows.first).to_contain_text('7 次')
    expect(rows.first).to_contain_text('chrome.exe')
    search.fill('')

    page.evaluate('qa.text = "链接 https://a.test/?x=%20&UTM_source=a&x=2#p，https://b.test/?fbclid=z。"')
    rows.first.click(button='right')
    page.get_by_text('智能粘贴', exact=True).click()
    page.get_by_text('清除链接追踪参数', exact=True).click()
    assert calls('paste_clip')[-1]['replacement'] == '链接 https://a.test/?x=%20&x=2#p，https://b.test/。'
    page.get_by_title('暂停记录', exact=True).click()
    page.get_by_text('忽略下一次复制', exact=True).click()
    expect(page.locator('.pause-banner')).to_contain_text('下一次复制')
    assert calls('set_capture_pause')[-1] == {'minutes': -2}
    page.evaluate('qa.emit("capture-paused-changed", 0)')
    expect(page.locator('.pause-banner')).to_have_count(0)

    rows.nth(3).click(button='right')
    page.get_by_text('另存为 PNG', exact=True).click()
    assert calls('save_selection')[-1] == {'ids': [4], 'image': True}

    def batch_action(label):
        batch.get_by_text('批量操作').click()
        page.locator('.batch-menu').get_by_text(label, exact=True).click()

    rows.nth(3).click(modifiers=['Control'])
    batch_action('反选已加载记录')
    expect(batch).to_contain_text('已选 3')
    batch_action('导出为 TXT')
    assert calls('save_selection')[-1] == {'ids': [1, 2, 3], 'image': False}
    page.evaluate('qa.failId = 2')
    batch_action('发送到设备')
    phone = page.locator('.send-menu').get_by_text('手机', exact=True)
    phone.click()
    expect(page.get_by_role('alert')).to_contain_text('已发送 1 条')
    expect(batch).to_contain_text('已选 2')
    page.evaluate('qa.failId = null')
    phone.click()
    expect(batch).to_have_count(0)
    assert [p['id'] for p in calls('send_clip_to_peer')[-4:]] == [1, 2, 2, 3]

    rows.first.click(modifiers=['Control'])
    page.keyboard.press('Control+a')
    expect(batch).to_contain_text('已选 4')
    batch_action('全部收藏')
    assert calls('batch_update')[-1] == {'ids': [1, 2, 3, 4], 'action': 'favorite', 'groupId': None}
    rows.nth(1).click(modifiers=['Control'])
    rows.nth(2).click()
    batch_action('批量删除')
    assert len(calls('batch_update')) == 1
    confirm = page.locator('.batch-menu').get_by_text('确认删除')
    check_delete_keys(confirm)
    confirm.click()
    expect(page.locator('.undo')).to_contain_text('已删除 2 条记录')
    expect(rows).to_have_count(2)
    page.evaluate('qa.emit("window-hidden")')
    reads = len(calls('list_clips'))
    page.evaluate('qa.emit("clips-changed", "capture")')
    assert len(calls('list_clips')) == reads
    page.evaluate('qa.emit("window-shown", false)')
    expect(rows).to_have_count(2)
    expect(page.locator('.undo')).to_contain_text('已删除 2 条记录')
    page.keyboard.press('Control+z')
    expect(rows).to_have_count(4)
    assert len(calls('undo_delete')) == 1
    search.fill('/note #售')
    expect(page.get_by_role('listbox', name='标签建议')).to_contain_text('#售后')
    page.keyboard.press('Enter')
    expect(search).to_have_value('/note #售后 ')
    expect(page.locator('.filter-chip')).to_contain_text('备注')
    search.fill('')
    page.evaluate("qa.noteError = 'x'.repeat(512) + '.db'")
    rows.first.click(button='right')
    page.get_by_text('备注与模板', exact=True).click()
    details = page.get_by_role('dialog', name='记录备注')
    error = details.get_by_role('alert')
    expect(error).to_contain_text('.db')
    assert error.evaluate('el=>el.scrollWidth<=el.clientWidth && el.scrollHeight>el.clientHeight')
    expect(details.get_by_text('取消', exact=True)).to_be_in_viewport(ratio=1)
    expect(details.get_by_text('取消', exact=True)).to_be_focused()
    expect(details.get_by_text('保存', exact=True)).to_be_disabled()
    page.keyboard.press('Enter')
    expect(search).to_be_focused()
    assert not calls('set_details')
    page.evaluate('qa.noteError = null')
    rows.first.click(button='right')
    page.get_by_text('备注与模板', exact=True).click()
    note = page.get_by_label('备注或别名')
    expect(note).to_be_focused()
    page.keyboard.press('Shift+Tab')
    expect(details.get_by_text('保存', exact=True)).to_be_focused()
    page.keyboard.press('Tab')
    expect(note).to_be_focused()
    page.get_by_label('备注或别名').fill('常用回复 #售后 #退款')
    page.get_by_label('作为文本模板').check()
    page.get_by_role('dialog').get_by_text('保存', exact=True).click()
    expect(search).to_be_focused()
    assert calls('set_details') == [{'id': 1, 'note': '常用回复 #售后 #退款', 'template': True}]
    rows.first.click(button='right')
    page.get_by_text('备注与模板', exact=True).click()
    expand = details.get_by_role('button', name='预览展开结果')
    expand.click()
    result = details.get_by_role('status')
    expect(result).to_contain_text('2026-12-22')
    expect(details.locator('.template-preview-label')).to_be_in_viewport(ratio=1)
    expect(note).to_be_in_viewport(ratio=1)
    expect(details.get_by_text('保存', exact=True)).to_be_in_viewport(ratio=1)
    expect(expand).to_be_focused()
    page.keyboard.press('Tab')
    expect(result).to_be_focused()
    assert details.locator('.details-body').evaluate('el=>el.scrollHeight>el.clientHeight && el.scrollWidth<=el.clientWidth')
    expect(details.get_by_text('取消', exact=True)).to_be_in_viewport(ratio=1)
    assert calls('preview_template') == [{'id': 1}]
    template = details.get_by_label('作为文本模板')
    template.uncheck()
    expect(result).to_have_count(0)
    template.check()
    expect(result).to_have_count(0)
    page.evaluate("qa.templateError = '无法展开变量'")
    expand.click()
    expect(error).to_have_text('无法展开变量')
    template.uncheck()
    expect(error).to_have_count(0)
    template.check()
    page.evaluate("qa.templateError = null; qa.delayCommand = 'preview_template'; qa.resumeCommand = null")
    expand.click()
    page.wait_for_function('!!qa.resumeCommand')
    template.uncheck()
    template.check()
    expect(expand).to_be_enabled()
    page.evaluate('''async () => {
        qa.resumeCommand();
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }''')
    expect(result).to_have_count(0)
    expect(template).to_be_focused()
    assert len(calls('preview_template')) == 3
    page.get_by_role('dialog').get_by_text('取消', exact=True).click()
    expect(search).to_be_focused()
    assert len(calls('set_details')) == 1

    # A reply from a closed dialog must not affect a new draft for the same row.
    def reopen_note():
        rows.first.click(button='right')
        page.get_by_text('备注与模板', exact=True).click()

    for command in ('get_note', 'preview_template', 'set_details'):
        page.evaluate('cmd => { qa.delayCommand = cmd; qa.resumeCommand = null; }', command)
        reopen_note()
        if command == 'preview_template':
            details.get_by_text('预览展开结果', exact=True).click()
        elif command == 'set_details':
            details.get_by_text('保存', exact=True).click()
        page.wait_for_function('!!qa.resumeCommand')
        page.keyboard.press('Escape')
        reopen_note()
        note.fill('新草稿')
        page.evaluate('''async () => {
            qa.resumeCommand();
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        }''')
        expect(note).to_have_value('新草稿')
        expect(note).to_be_focused()
        expect(details.locator('.template-preview-result')).to_have_count(0)
        page.keyboard.press('Escape')
    assert len(calls('set_details')) == 2
    before = len(calls('paste_clip'))
    rows.first.get_by_role('button', name='#售后').click()
    expect(search).to_have_value('/note #售后')
    expect(page.locator('.filter-chip')).to_contain_text('备注')
    page.wait_for_function("qa.calls.some(c => c.cmd === 'list_clips' && c.args.query === '/note #售后')")
    assert len(calls('paste_clip')) == before
    search.fill('常用 甲 -草稿')
    expect(rows.first.locator('mark')).to_have_text(['常用', '甲'])
    search.fill('')
    rows.nth(3).click(button='right')
    page.get_by_text('编辑备注', exact=True).click()
    note.fill('发票')
    page.evaluate("qa.noteSaveError = '保存备注失败'; qa.delayCommand = 'set_details'")
    details.get_by_text('保存', exact=True).click()
    expect(details.get_by_text('保存中…', exact=True)).to_be_disabled()
    expect(note).not_to_be_editable()
    expect(note).to_be_focused()
    page.evaluate('qa.resumeCommand()')
    expect(note).to_have_accessible_description('保存备注失败')
    expect(note).to_be_focused()
    expect(note).to_be_editable()
    expect(note).to_have_value('发票')
    page.evaluate('qa.noteSaveError = null')
    note.fill('发票 #报销')
    expect(error).to_have_count(0)
    note.press('Enter')
    expect(search).to_be_focused()
    expect(rows.nth(3)).to_contain_text('发票')
    assert calls('set_details')[-1] == {'id': 4, 'note': '发票 #报销', 'template': False}
    rows.first.click(button='right')
    page.get_by_text('粘贴为 TXT 文件', exact=True).click()
    page.wait_for_function("qa.calls.some(c => c.cmd === 'paste_text_file')")
    assert calls('paste_text_file') == [{'id': 1}]
    rows.nth(2).click(button='right')
    page.get_by_text('粘贴并删除', exact=True).click()
    assert calls('paste_clip')[-1] == {'id': 3, 'remove': True}

    # The last action in a tall picker opens the editor near the bottom edge.
    page.evaluate("""() => {
        qa.groups = Array.from({length:9}, (_,i)=>({id:i+1, name:'分组'+i}));
        return qa.emit('groups-changed');
    }""")
    page.get_by_title('查看分组（9）').click()
    page.get_by_role('button', name='新建分组').click()
    group_name = page.get_by_label('新建分组')
    group_name.fill('分组1')
    group_name.press('Enter')
    expect(group_name).to_have_accessible_description('已有同名分组')
    group_name.fill('出差')
    page.get_by_role('button', name='创建', exact=True).click()
    expect(page.get_by_role('alert')).to_contain_text('无法创建分组')
    expect(page.get_by_role('button', name='创建', exact=True)).to_be_in_viewport(ratio=1)
    expect(group_name).to_have_value('出差')
    expect(group_name).to_be_focused()
    expect(group_name).to_be_editable()
    page.keyboard.press('Escape')
    expect(search).to_be_focused()
    assert calls('create_group') == [{'name': '出差'}]

    # Closing a pending save and starting a second group keeps the new form independent.
    for success in (False, True):
        page.evaluate('qa.holdGroup = true; qa.finishGroup = null')
        for name in ('已提交', '新草稿'):
            page.get_by_role('button', name='选择分组').click()
            page.get_by_role('button', name='新建分组').click()
            group_name.fill(name)
            if name == '已提交':
                group_name.press('Enter')
                page.wait_for_function('!!qa.finishGroup')
                page.keyboard.press('Escape')
        page.evaluate('''async ok => {
            qa.finishGroup(ok);
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        }''', success)
        expect(group_name).to_have_value('新草稿')
        expect(group_name).to_be_focused()
        expect(group_name).to_have_attribute('aria-invalid', 'false')
        page.keyboard.press('Escape')
    page.get_by_title('查看分组（10）').click()
    page.get_by_role('button', name='新建分组').click()
    group_name.fill('项目')
    page.get_by_role('button', name='创建', exact=True).click()
    expect(group_name).to_be_focused()
    expect(group_name).not_to_be_editable()
    expect(page.get_by_role('button', name='保存中…')).to_be_disabled()
    page.keyboard.insert_text('额外输入')
    expect(group_name).to_have_value('项目')
    page.evaluate('qa.finishGroup(true)')
    expect(page.get_by_role('button', name='选择分组')).to_have_text('项目')
    expect(search).to_be_focused()
    page.get_by_role('button', name='剪贴板', exact=True).click()

    # A long file name must not push either retry action outside the storage card.
    page.evaluate("qa.diskError = 'x'.repeat(110) + '.db'")
    page.get_by_title('设置', exact=True).click()
    presets = page.get_by_role('group', name='保留天数预设')
    days = page.get_by_role('spinbutton', name='保留天数')
    expect(presets.get_by_role('button', name='不限天数', pressed=True)).to_be_visible()
    assert presets.evaluate('''el => {
        const field = el.parentElement.querySelector('input').getBoundingClientRect();
        const group = el.getBoundingClientRect();
        return group.top < field.bottom && group.right <= el.parentElement.getBoundingClientRect().right;
    }''')
    days.fill('14')
    expect(presets.get_by_role('button', pressed=True)).to_have_count(0)
    presets.get_by_role('button', name='30 天').click()
    expect(days).to_have_value('30')
    expect(presets.get_by_role('button', name='30 天')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.storage-unavailable')).to_have_count(2)
    page.evaluate('qa.diskError = null')
    for message, action in [('读取存储用量失败', '重试读取存储用量'), ('估算失败', '重试估算清理范围')]:
        failure = page.locator('.storage-unavailable').filter(has_text=message)
        expect(failure).to_contain_text('.db')
        assert failure.evaluate('el=>el.scrollWidth<=el.clientWidth')
        retry = failure.get_by_role('button', name=action)
        failure.scroll_into_view_if_needed()
        expect(retry).to_be_in_viewport(ratio=1)
        retry.click()
    expect(page.get_by_text('普通历史已用')).to_be_visible()
    expect(page.get_by_text('预计清理 3 条', exact=False)).to_be_visible()
    page.get_by_text('自动清理阈值', exact=True).click()
    capacity = page.get_by_role('spinbutton', name='自动清理阈值')
    expect(capacity).to_be_focused()
    expect(capacity).to_have_value('500')
    expect(capacity).to_have_accessible_description(re.compile(r'^MB .*不限制'))
    page.keyboard.press('Tab')
    expect(days).to_be_focused()
    expect(days).to_have_css('outline-style', 'solid')
    expect(days).to_have_css('outline-width', '2px')
    page.get_by_text('组合键', exact=True).click()
    expect(page.get_by_role('combobox', name='组合键')).to_be_focused()
    assert not calls('update_settings')
    page.get_by_label('应用程序文件名').fill(r'C:\Apps\KeePass.exe')
    page.locator('form').get_by_text('添加', exact=True).click()
    expect(page.get_by_text('KeePass.exe', exact=True)).to_be_visible()
    expect(page.get_by_role('button', name='移除 KeePass.exe')).to_be_visible()
    assert calls('preview_expiry')[-1] == {'days': 30}
    assert len(calls('update_settings')) == 1
    page.get_by_text('保存并永久删除 30 天前的普通历史').click()
    page.get_by_text('遮罩敏感内容', exact=True).click()
    page.get_by_text('紧凑', exact=True).click()
    page.keyboard.press('Escape')
    expect(page.locator('.item .masked')).to_have_count(1)
    assert [c['patch'] for c in calls('update_settings')] == [
        {'ignoredApps': ['KeePass.exe']}, {'retentionDays': 30}, {'maskSensitive': True}, {'density': 'compact'}]
    assert rows.first.evaluate('el => el.offsetHeight') == 68
    rows.nth(1).click(button='right')
    page.get_by_text('忽略来自 chrome.exe 的复制').click()
    expect(page.get_by_role('status')).to_contain_text('已忽略 chrome.exe')
    assert calls('update_settings')[-1]['patch'] == {'ignoredApps': ['KeePass.exe', 'chrome.exe']}
    page.evaluate('qa.pins = true; qa.emit("clips-changed")')
    expect(rows.first).to_have_attribute('draggable', 'true')
    rows.first.drag_to(rows.nth(1))
    assert calls('reorder_pins') == [{'ids': [2, 1]}]
    page.get_by_title('设置', exact=True).click()
    page.locator('.settings .scroll').evaluate('(el) => el.scrollTop = el.scrollHeight')
    page.get_by_text('导入备份', exact=True).scroll_into_view_if_needed()
    export_row = page.get_by_text('导出备份', exact=True).locator('..')
    expect(export_row).to_contain_text('已加入搜索的图片文字会写入明文 .ckbak')
    expect(export_row).to_contain_text('请保留原始备份。用 v0.17.0 导入再导出会丢失已保存的图片文字')
    select_backup = page.get_by_role('button', name='选择备份')
    select_backup.click()
    import_dialog = page.get_by_role('dialog', name='备份导入预览')
    missing_ocr = import_dialog.get_by_text('这份备份不含已保存的图片文字。', exact=True)
    expect(import_dialog).to_contain_text('12 条记录，3 张图片，2 个分组')
    expect(import_dialog).to_contain_text('2 张图片带有可搜索的文字')
    expect(import_dialog).to_contain_text('已有图片文字优先保留')
    expect(import_dialog).to_contain_text('4 条已存在')
    assert calls('preview_import') == [{}]
    import_dialog.get_by_text('取消', exact=True).click()
    assert calls('cancel_import') == [{}]
    # A backup re-exported by v0.17.0 has no saved OCR, even for the same images.
    page.evaluate('qa.backup = {ocrCount:0}')
    select_backup.click()
    expect(import_dialog).to_contain_text('12 条记录，3 张图片，2 个分组')
    expect(import_dialog).not_to_contain_text('带有可搜索的文字')
    expect(missing_ocr).to_be_in_viewport(ratio=0.99)
    expect(import_dialog).to_contain_text('请选择含有这些文字的原始备份')
    import_dialog.get_by_text('确认合并导入').click()
    expect(page.locator('.settings .banner.notice')).to_contain_text('已导入 8 条记录')
    assert calls('confirm_import') == [{}]
    # Selecting the original again must show the saved OCR count before merging.
    page.evaluate('qa.backup = {}')
    select_backup.click()
    expect(import_dialog).to_contain_text('2 张图片带有可搜索的文字')
    expect(import_dialog).to_contain_text('已有图片文字优先保留')
    expect(missing_ocr).to_have_count(0)
    import_dialog.get_by_text('确认合并导入').click()
    expect(import_dialog).to_have_count(0)
    assert calls('preview_import') == [{}, {}, {}]
    assert calls('confirm_import') == [{}, {}]
    # Text-only backups need no OCR warning. A failed re-selection invalidates the old preview.
    page.evaluate('qa.backup = {imageCount:0,ocrCount:0}')
    select_backup.click()
    expect(import_dialog).to_contain_text('0 张图片')
    expect(import_dialog).not_to_contain_text('图片文字')
    page.evaluate('qa.invalidBackup = true')
    select_backup.click()
    expect(page.locator('.settings .banner.error')).to_contain_text('无法读取备份')
    expect(import_dialog).to_have_count(0)
    assert calls('confirm_import') == [{}, {}]
    # A copied preference cannot expose MCP on an unsupported desktop.
    page.reload()
    expect(rows.first).to_be_visible()
    page.evaluate("qa.settings.mcpEnabled = true; qa.mcpSupported = false; qa.emit('settings-changed')")
    rows.first.click(modifiers=['Control'])
    share = page.get_by_text('提供给本机 MCP', exact=True)
    expect(share).to_have_count(0)
    page.get_by_title('设置', exact=True).click()
    expect(page.locator('.settings .scroll')).to_be_visible()
    expect(page.get_by_text('本机 AI 接入（MCP）')).to_have_count(0)
    page.keyboard.press('Escape')
    expect(rows.first).to_be_visible()
    page.evaluate("qa.mcpSupported = true; qa.emit('settings-changed')")
    rows.first.click(modifiers=['Control'])
    expect(share).to_be_enabled()
    share.click()
    assert calls('mcp_set_selection') == [{'itemIds': [1]}]
    def request(n, timeout_ms=60000):
        page.evaluate("([n, timeoutMs]) => qa.emit('mcp-confirmation-request', {requestId:'request-'+n, count:1, timeoutMs})", [n, timeout_ms])
    request(1)
    dialog = page.get_by_role('dialog', name='确认本次 MCP 读取？')
    expect(dialog.get_by_text('拒绝')).to_be_focused()
    expect(dialog).to_have_accessible_description('本机客户端申请读取你手选的 1 条文本。 拾贴只能核对本机用户。请确认客户端离线处理、不会上传内容，再允许读取。')
    expect(dialog.get_by_text('仅允许这一次')).to_be_in_viewport(ratio=1)
    page.keyboard.press('Shift+Tab')
    expect(dialog.get_by_text('仅允许这一次')).to_be_focused()
    page.keyboard.press('Tab')
    expect(dialog.get_by_text('拒绝')).to_be_focused()
    page.keyboard.press('Escape')
    expect(share).to_be_focused()
    request('expires', 500)
    expect(dialog.get_by_text('拒绝')).to_be_focused()
    expect(dialog).to_have_count(0)
    expect(page.get_by_text('本次 MCP 读取确认已超时')).to_be_visible()
    assert calls('mcp_respond_confirmation') == [{'requestId': 'request-1', 'approved': False}]
    request(2)
    dialog.get_by_text('仅允许这一次').click()
    assert calls('mcp_respond_confirmation') == [
        {'requestId': 'request-1', 'approved': False}, {'requestId': 'request-2', 'approved': True}]
    page.evaluate("qa.settings.mcpEnabled = false; qa.emit('settings-changed')")
    expect(share).to_have_count(0)
    request(3)
    expect(dialog).to_have_count(0)
    assert len(calls('mcp_respond_confirmation')) == 2
    assert not calls('paste_clip') and not calls('copy_clip')
    assert not errors, errors
    browser.close()
    print('PASS: clipboard actions, privacy, retention, export, batch management and send retry')
