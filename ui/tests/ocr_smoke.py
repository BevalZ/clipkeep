"""Windows recognition and macOS saved OCR preview with mocked IPC. No system clipboard or user images."""
import os
from playwright.sync_api import expect, sync_playwright

MOCK = r'''
import {mockIPC, mockWindows} from '/node_modules/@tauri-apps/api/mocks.js';
import {emit} from '/node_modules/@tauri-apps/api/event.js';
mockWindows('main');
window.__TAURI_INTERNALS__.convertFileSrc = path => path;
const image = {
  id:42, kind:'image', preview:'[图片]', source:'receipt.png', size:2048,
  width:1200, height:800, truncated:false, favorite:false, pinned:false,
  updatedAt:Date.now(), appName:null, useCount:0, groupId:null, thumb:null
};
window.qa = {emit, calls:[], transfers:[], reads:0, saves:[], saved:null, rev:null, settings:{
  theme:'light', density:'standard', keepOnBlur:false, confirmDelete:true,
  captureImages:true, pasteImageAsFile:false, checkUpdateOnStart:true,
  hotkeyEnabled:true, hotkey:'win+v', maxStorageMb:500, retentionDays:0,
  ignoredApps:[], maskSensitive:false, ignoreSensitive:false, blockSensitiveSync:false
}};
mockIPC(async (cmd, args={}) => {
  qa.calls.push(cmd);
  if (cmd === 'plugin:window|is_visible') return true;
  if (cmd === 'get_rename_safe_mode') return false;
  if (cmd === 'get_update_state') return {kind:'idle'};
  if (cmd === 'get_capture_paused') return 0;
  if (cmd === 'list_groups') return [];
  if (cmd === 'get_settings') return {macClipboardAccess:qa.access, settings:structuredClone(qa.settings), hotkeys:[], dataDir:'mock'};
  if (cmd === 'list_clips') {
    if (qa.empty) return [];
    if (args.query.startsWith('/ocr') && !qa.saved?.includes(args.query.slice(4).trim())) return [];
    if (args.query.startsWith('/img')) return [image, {...image,id:43,source:'second.png'}];
    return [{...image, hasOcr:!!qa.saved, size:image.size+(qa.saved ? new Blob([qa.saved]).size : 0)}];
  }
  if (cmd === 'locate_clip') return qa.missing ? null : {offset:0, rows:[image]};
  if (cmd === 'get_clip_image_path') {
    if (qa.fileMissing) throw '图片文件已丢失';
    if (qa.holdImage) return new Promise(resolve=>{qa.finishImage=()=>resolve('/old-preview.svg')});
    return '/mock-image.svg';
  }
  if (cmd === 'get_image_ocr') {
    if (!qa.saved) throw '图片文字已移除';
    return {text:qa.saved, imageKey:'receipt.png', revision:qa.rev, session:99};
  }
  if (cmd === 'set_image_ocr') {
    qa.saves.push(JSON.parse(JSON.stringify(args)));
    if (qa.error) throw qa.error;
    if (args.id !== image.id || args.imageKey !== 'receipt.png' || args.revision !== qa.rev)
      throw '图片文字已变化';
    if (qa.hold) await new Promise(resolve=>{qa.releaseSave=resolve});
    qa.saved = args.text;
    qa.rev = args.text === null ? null : 'r'+qa.saves.length;
    await emit('clips-changed', 'edit');
    return qa.rev;
  }
  if (cmd === 'ocr_image_text') {
    qa.reads++;
    if (qa.error) throw qa.error;
    const draft = {text:'总计 128.00\n已付款', session:qa.reads, imageKey:'receipt.png'};
    if (qa.hold) return new Promise((resolve,reject)=>{
      qa.finish=()=>resolve(draft);
      qa.failRead=reject;
    });
    return draft;
  }
  if (cmd === 'transfer_ocr_text') {
    qa.transfers.push(JSON.parse(JSON.stringify(args)));
    if (qa.error) throw qa.error;
    if (qa.hold) return new Promise(resolve=>{qa.sent=resolve});
  }
  return true;
},{shouldMockEvents:true});
'''

def check_mac_saved_text(browser):
    page = browser.new_page(viewport={'width': 400, 'height': 600}, user_agent='Macintosh')
    def intercept(route):
        response = route.fetch()
        setup = "qa.saved='已存票据';qa.rev='r0';qa.settings.macSimulatedPaste=false;qa.settings.macLocalCapture=false;"
        route.fulfill(response=response, body=MOCK + setup + response.text())
    page.route('**/src/main.ts*', intercept)
    page.route('**/mock-image.svg', lambda route: route.fulfill(
        content_type='image/svg+xml', body='<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>'))
    page.goto('http://127.0.0.1:1420/')
    item = page.locator('.item')
    expect(item).to_have_count(1)
    page.keyboard.press('Enter')
    page.wait_for_function('qa.calls.includes("copy_clip")')
    item.hover()
    item.get_by_role('button', name='查看大图 (Space)').click()
    page.get_by_role('button', name='查看文字', exact=True).click()
    editor = page.get_by_role('textbox', name='OCR 识别结果')
    expect(editor).to_have_value('已存票据')
    expect(page.locator('.preview-panel').get_by_role('button', name='粘贴', exact=True)).to_have_count(0)
    editor.fill('更正票据')
    page.get_by_role('button', name='更新文字', exact=True).click()
    expect(page.locator('.preview-panel').get_by_role('status')).to_have_text('已更新文字')
    page.keyboard.press('Control+Enter')
    expect(page.locator('.preview-panel').get_by_role('status')).to_have_text('已复制 OCR 结果')
    assert page.evaluate('qa.saved === "更正票据" && qa.transfers.length === 1 && !qa.transfers[0].paste')
    assert page.evaluate('qa.reads === 0 && !qa.calls.includes("paste_clip")')
    page.keyboard.press('Escape')
    page.keyboard.press('Escape')
    page.evaluate('async () => { qa.empty=true; await qa.emit("clips-changed", "edit"); }')
    hint = page.locator('.empty p')
    expect(hint).to_contain_text('在本机记录 macOS 剪贴板')
    page.evaluate('async () => { qa.settings.macLocalCapture=true; qa.access="denied"; await qa.emit("settings-changed"); }')
    expect(hint).to_contain_text('读取权限')
    page.evaluate('async () => { qa.settings.ignoredApps=["editor"]; await qa.emit("settings-changed"); }')
    expect(hint).to_contain_text('忽略应用')
    page.evaluate('async () => { qa.settings.ignoredApps=[]; qa.access="allowed"; await qa.emit("settings-changed"); }')
    expect(hint).to_contain_text('复制一段文字')
    print('macOS empty history: disabled, denied, exclusions, enabled 4/4')
    page.close()
    print('macOS mocked IPC: copy mode, saved OCR, edit, copy, no recognition 5/5')


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CLIPKEEP_QA_BROWSER_EXE'), headless=True)
    check_mac_saved_text(browser)
    if os.environ.get('CLIPKEEP_QA_MAC_ONLY'):
        browser.close()
        raise SystemExit(0)
    page = browser.new_page(viewport={'width': 340, 'height': 380}, user_agent='Windows NT 10.0')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def intercept(route):
        response = route.fetch()
        route.fulfill(response=response, body=MOCK + '\n' + response.text())

    page.route('**/src/main.ts*', intercept)
    page.route('**/mock-image.svg', lambda route: route.fulfill(
        content_type='image/svg+xml',
        body='<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200">'
             '<rect width="300" height="200" fill="white"/><text x="30" y="80">总计 128.00</text></svg>'))
    page.goto('http://127.0.0.1:1420/')
    item = page.locator('.item')
    panel = page.locator('.preview-panel')
    image = page.get_by_role('region', name='图片预览')
    editor = page.get_by_role('textbox', name='OCR 识别结果')
    read = image.get_by_role('button', name='识别文字')
    copy = panel.get_by_role('button', name='仅复制', exact=True)
    paste = panel.get_by_role('button', name='粘贴', exact=True)
    alert = panel.get_by_role('alert')
    search = page.locator('.search input')
    preview = image.locator('.preview-image')

    def open_image():
        item.hover()
        item.get_by_role('button', name='查看大图 (Space)').click()
        expect(read).to_be_enabled()
        assert panel.evaluate('el=>el.scrollWidth===el.clientWidth')

    def recognize():
        read.click()
        expect(editor).to_have_value('总计 128.00\n已付款')
        expect(editor).to_be_focused()
        assert panel.evaluate('el=>el.scrollWidth===el.clientWidth')

    # A filter by itself previews the visible selection even with focus in Search.
    # A held Space must not toggle the panel again, or change the query.
    def check_space(query, name='receipt.png'):
        expect(search).to_be_focused()
        before = page.evaluate('qa.calls.filter(c=>c==="list_clips").length')
        for _ in range(2):
            page.keyboard.down('Space')
            page.keyboard.down('Space')
            page.keyboard.up('Space')
            if not _:
                expect(preview).to_have_attribute('alt', name)
            else:
                expect(panel).to_have_count(0)
            expect(search).to_have_value(query)
        expect(search).to_be_focused()
        assert page.evaluate('qa.calls.filter(c=>c==="list_clips").length') == before

    search.fill('/img')
    expect(item).to_have_count(2)
    for props in ({'isComposing': True}, {'keyCode': 229}):
        assert search.evaluate("""(el, props) => el.dispatchEvent(new KeyboardEvent('keydown',
            {bubbles:true, cancelable:true, key:' ', code:'Space', ...props}))""", props)
        expect(panel).to_have_count(0)
    check_space('/img')
    search.press('Shift+Space')
    expect(search).to_have_value('/img ')
    expect(item).to_have_count(2)
    page.keyboard.insert_text('/size>1MB')
    expect(page.locator('.filter-chip')).to_have_count(2)
    expect(page.locator('.filter-chip').last).to_contain_text('> 1 MB')
    expect(panel).to_have_count(0)
    search.fill('/img ')
    expect(item).to_have_count(2)
    check_space('/img ')
    page.keyboard.insert_text('收据')
    expect(item).to_have_count(2)
    search.press('Space')
    expect(search).to_have_value('/img 收据 ')
    page.keyboard.insert_text('12')
    expect(item).to_have_count(2)
    search.press('ArrowDown')
    check_space('/img 收据 12', 'second.png')
    item.first.hover()
    check_space('/img 收据 12')
    search.click()
    search.press('End')
    search.press('Space')
    expect(search).to_have_value('/img 收据 12 ')
    search.fill('/img')
    expect(item).to_have_count(2)
    search.press('ArrowLeft')
    search.press('Space')
    expect(search).to_have_value('/im g')
    search.fill('/IMAGE ')
    expect(item).to_have_count(1)
    check_space('/IMAGE ')
    search.press('Control+a')
    search.press('Space')
    expect(search).to_have_value(' ')
    search.fill('//img')
    expect(item).to_have_count(1)
    item.hover()
    search.press('Space')
    expect(search).to_have_value('//img ')
    search.fill('')
    expect(item).to_have_count(1)
    assert not page.evaluate('qa.reads || qa.transfers.length || qa.saves.length')

    open_image()
    page.evaluate('qa.hold=true')
    preview.click()
    assert page.evaluate('qa.reads') == 0
    preview.dblclick()
    busy = image.get_by_role('button', name='识别中…')
    expect(busy).to_be_focused()
    expect(busy).to_be_disabled()
    page.keyboard.press('Enter')
    assert page.evaluate('qa.reads') == 1
    page.evaluate('qa.hold=false; qa.finish=null; qa.failRead("没有识别到文字")')
    expect(alert).to_have_text("没有识别到文字")
    expect(image).to_be_visible()
    expect(read).to_be_focused()
    expect(read).to_have_accessible_description('没有识别到文字')
    page.keyboard.press('Enter')
    expect(editor).to_have_value('总计 128.00\n已付款')
    expect(editor).to_be_focused()
    editor.press('Space')
    expect(editor).to_have_value('总计 128.00\n已付款 ')
    assert page.evaluate('qa.transfers.length') == 0
    editor.fill("  已核对\n金额 128.00  ")
    page.evaluate('qa.hold=true')
    copy.click()
    page.wait_for_function('!!qa.sent')
    expect(panel.get_by_role('status')).to_have_text('正在复制…')
    expect(editor).to_be_focused()
    expect(editor).not_to_be_editable()
    expect(copy).to_be_disabled()
    page.keyboard.press('Control+Enter')
    page.evaluate('qa.hold=false; qa.sent(); qa.sent=null')
    expect(panel.get_by_role('status')).to_have_text('已复制 OCR 结果')
    expect(editor).to_be_focused()
    expect(editor).to_be_editable()
    expected = {'id': 42, 'paste': False, 'draft': {
        'text': '  已核对\n金额 128.00  ', 'session': 2, 'imageKey': 'receipt.png'}}
    assert page.evaluate('qa.transfers') == [expected]

    # Compare with the image, then resume the same edit without running OCR again.
    long_draft = '票据核对 128.00\n' * 60
    editor.fill(long_draft)
    editor.evaluate('el=>{el.setSelectionRange(182,186,"backward");el.scrollTop=300}')
    position = 'el=>[el.selectionStart,el.selectionEnd,el.selectionDirection,el.scrollTop]'
    before_compare = editor.evaluate(position)
    assert before_compare[3] > 0
    page.keyboard.press('Escape')
    expect(editor).to_be_hidden()
    page.keyboard.press('Control+Enter')
    expect(image).to_be_visible()
    paste.focus()
    page.keyboard.press('Control+Enter')
    expect(image).to_be_visible()
    assert 'paste_clip' not in page.evaluate('qa.calls')
    preview.dblclick()
    expect(editor).to_be_focused()
    expect(editor).to_have_value(long_draft)
    assert editor.evaluate(position) == before_compare
    editor.fill(expected['draft']['text'])
    assert page.evaluate('qa.reads') == 2
    page.evaluate("qa.emit('rename-safe-mode-changed', true)")
    expect(panel.get_by_role('note')).to_contain_text('暂时只读')
    expect(editor).not_to_be_editable()
    page.keyboard.press('Control+Enter')
    assert page.evaluate('qa.transfers.length') == 1
    page.evaluate("qa.emit('rename-safe-mode-changed', false)")
    expect(editor).to_be_editable()
    editor.press('End')
    editor.press('Enter')
    assert editor.input_value().count('\n') == 2
    for invalid in ["   \n", "含\0空字符"]:
        editor.fill(invalid)
        expect(alert).to_be_visible()
        expect(editor).to_have_accessible_description(alert.inner_text())
        expect(editor).to_have_attribute('aria-invalid', 'true')
        expect(copy).to_be_disabled()
        expect(paste).to_be_disabled()
        page.keyboard.press('Control+Enter')
    # Exercise UTF-8 boundaries without sending megabytes to the test runner.
    editor.evaluate("""el => {
        el.value = '中'.repeat(699050) + 'ab';
        el.dispatchEvent(new Event('input', {bubbles:true}));
    }""")
    expect(paste).to_be_enabled()
    editor.evaluate("""el => {
        el.value += 'c';
        el.dispatchEvent(new Event('input', {bubbles:true}));
    }""")
    expect(alert).to_contain_text('2 MiB')
    expect(paste).to_be_disabled()
    page.keyboard.press('Control+Enter')
    assert page.evaluate('qa.transfers.length') == 1

    # A failed paste keeps the correction and offers an explicit retry.
    editor.fill(expected['draft']['text'])
    expect(editor).to_have_accessible_description('')
    expect(editor).to_have_attribute('aria-invalid', 'false')
    editor.dispatch_event('keydown', {'key':'Enter', 'ctrlKey':True, 'isComposing':True})
    editor.dispatch_event('keydown', {'key':'Enter', 'ctrlKey':True, 'repeat':True})
    assert page.evaluate('qa.transfers.length') == 1
    page.evaluate('qa.error="原图片记录已失效"')
    paste.click()
    expect(alert).to_have_text('原图片记录已失效')
    expect(editor).to_have_accessible_description('原图片记录已失效')
    expect(editor).to_have_attribute('aria-invalid', 'false')
    expect(editor).to_have_value(expected['draft']['text'])
    expect(editor).to_be_focused()
    expect(panel.get_by_role('status')).to_have_count(0)
    page.evaluate('qa.error=null; qa.hold=true')
    page.keyboard.press('Control+Enter')
    page.wait_for_function('!!qa.sent')
    expect(panel.get_by_role('status')).to_have_text('正在粘贴…')
    expect(editor).to_have_accessible_description('')
    expect(editor).to_be_focused()
    expect(paste).to_be_disabled()
    expect(editor).not_to_be_editable()
    page.keyboard.press('Control+Enter')
    expected['paste'] = True
    assert page.evaluate('qa.transfers.slice(1)') == [expected, expected]
    page.evaluate('qa.sent(); qa.hold=false')
    expect(panel).to_have_count(0)

    # Late results must not repopulate the next session, even for the same image ID.
    await_hide = """async () => {await qa.emit('window-hidden'); await qa.emit('window-shown')}"""
    page.evaluate('qa.holdImage=true')
    item.hover()
    item.get_by_role('button', name='查看大图 (Space)').click()
    page.wait_for_function('!!qa.finishImage')
    page.evaluate(await_hide)
    expect(panel).to_have_count(0)
    page.evaluate('qa.holdImage=false')
    open_image()
    expect(preview).to_have_attribute('src', '/mock-image.svg')
    page.evaluate('qa.finishImage()')
    expect(preview).to_have_attribute('src', '/mock-image.svg')
    page.evaluate('qa.hold=true')
    preview.dblclick()
    page.wait_for_function('!!qa.finish')
    preview.dblclick()
    assert page.evaluate('qa.reads') == 3
    page.keyboard.press('Enter')
    expect(image).to_be_visible()
    page.evaluate(await_hide)
    page.evaluate('qa.hold=false')
    open_image()
    page.evaluate('qa.finish()')
    expect(read).to_be_enabled()
    expect(editor).to_have_count(0)
    recognize()
    editor.fill('只能出现在当前预览中')
    assert not page.evaluate('JSON.stringify(localStorage).includes("只能出现在当前预览中")')
    page.evaluate('qa.missing=true')
    page.keyboard.press('Control+j')
    expect(alert).to_contain_text('已不存在')
    expect(editor).to_have_value('只能出现在当前预览中')
    page.evaluate('qa.missing=false')
    panel.get_by_role('button', name='定位到历史记录').click()
    expect(panel).to_have_count(0)
    expect(page.locator('.item.located')).to_be_visible()
    open_image()
    recognize()
    # Shortcuts for a selection use the same writeback guard as the buttons.
    editor.evaluate('el=>el.setSelectionRange(3,9)')
    page.keyboard.press('Control+c')
    expect(panel.get_by_role('status')).to_have_text('已复制选区')
    assert page.evaluate('qa.transfers.at(-1).draft.text') == '128.00'
    expect(editor).to_have_value('总计 128.00\n已付款')
    page.evaluate('qa.error="剪贴板正忙"')
    page.keyboard.press('Control+x')
    expect(alert).to_have_text('剪贴板正忙')
    expect(editor).to_have_value('总计 128.00\n已付款')
    page.evaluate('qa.error=null; qa.hold=true; qa.sent=null')
    page.keyboard.press('Control+x')
    page.wait_for_function('!!qa.sent')
    expect(panel.get_by_role('status')).to_have_text('正在剪切…')
    expect(editor).to_be_focused()
    expect(editor).to_have_value('总计 128.00\n已付款')
    page.evaluate('qa.hold=false; qa.sent()')
    expect(panel.get_by_role('status')).to_have_text('已剪切选区')
    expect(editor).to_have_value('总计 \n已付款')
    assert page.evaluate('qa.transfers.at(-1).draft.text') == '128.00'
    assert page.evaluate('qa.transfers.slice(-2).every(x=>!x.paste)')
    for _ in range(8):
        page.keyboard.press('Tab')
        assert panel.evaluate('el=>el.contains(document.activeElement)')
    for _ in range(8):
        page.keyboard.press('Shift+Tab')
        assert panel.evaluate('el=>el.contains(document.activeElement)')

    # Completing an earlier transfer must not close a newly opened editor.
    page.evaluate('qa.sent=null; qa.hold=true')
    page.keyboard.press('Control+Enter')
    page.wait_for_function('!!qa.sent')
    page.evaluate(await_hide)
    page.evaluate('qa.hold=false')
    open_image()
    recognize()
    editor.fill('新的修改稿')
    page.evaluate('qa.sent()')
    expect(editor).to_have_value('新的修改稿')
    expect(paste).to_be_enabled()
    panel.get_by_title('关闭', exact=True).click()
    expect(panel).to_have_count(0)
    assert not page.evaluate('''qa.calls.some(cmd=>[
        'paste_clip','copy_clip','ocr_and_paste_image','write_clipboard_text',
        'delete_clip','update_clip_text','clean_clips'].includes(cmd))''')
    item.click(button='right')
    page.get_by_role('button', name='识别并粘贴为文字').click()
    assert page.evaluate('qa.calls.filter(cmd=>cmd==="ocr_and_paste_image").length') == 1
    assert page.evaluate('qa.saves.length') == 0

    # Explicit opt-in is independent of copying and pasting. A failed save
    # must leave the draft in place, and a double activation must save once.
    page.evaluate(await_hide)
    open_image()
    recognize()
    save = panel.get_by_role('button', name='加入搜索', exact=True)
    update = panel.get_by_role('button', name='更新文字', exact=True)
    remove = panel.get_by_role('button', name='移出搜索', exact=True)
    view = image.get_by_role('button', name='查看文字', exact=True)
    expect(panel).to_contain_text('明文备份')
    editor.fill('  ')
    expect(save).to_be_disabled()
    editor.fill('票据号 301\n更正金额 128.50')
    failure = '保存失败 ' + 'x' * 1200
    page.evaluate('message=>{qa.error=message}', failure)
    save.click()
    expect(alert).to_have_text(failure)
    expect(editor).to_have_accessible_description(failure)
    page.keyboard.press('Shift+Tab')
    expect(alert).to_be_focused()
    page.keyboard.press('PageDown')
    page.wait_for_function("document.activeElement.scrollTop > 0")
    transfers = page.evaluate('qa.transfers.length')
    page.keyboard.press('Control+Enter')
    assert page.evaluate('qa.transfers.length') == transfers
    page.keyboard.press('Tab')
    expect(editor).to_have_value('票据号 301\n更正金额 128.50')
    expect(editor).to_be_focused()
    expect(panel.get_by_role('status')).to_have_count(0)
    page.evaluate('qa.error=null; qa.hold=true')
    editor.evaluate('el=>el.setSelectionRange(4,7)')
    save.click()
    page.wait_for_function('!!qa.releaseSave')
    expect(panel.get_by_role('status')).to_have_text('正在加入搜索…')
    expect(editor).to_be_focused()
    expect(save).to_be_disabled()
    expect(editor).not_to_be_editable()
    expect(copy).to_be_disabled()
    page.keyboard.press('Control+Enter')
    page.keyboard.press('Escape')
    page.evaluate('qa.hold=false; qa.releaseSave()')
    expect(panel.get_by_role('status')).to_have_text('已加入搜索')
    expect(editor).to_be_focused()
    assert editor.evaluate('el=>el.value.slice(el.selectionStart,el.selectionEnd)') == '301'
    expect(remove).to_be_enabled()
    expect(update).to_have_count(0)
    assert page.evaluate('qa.saves') == [{
        'id':42, 'imageKey':'receipt.png', 'text':'票据号 301\n更正金额 128.50', 'revision':None}] * 2
    reads = page.evaluate('qa.reads')
    editor.fill('不应自动写入')
    expect(panel).to_contain_text('修改未保存')
    copy.click()
    expect(panel.get_by_role('status')).to_have_text('已复制 OCR 结果')
    assert page.evaluate('qa.saves.length') == 2
    page.evaluate(await_hide)
    expect(item.locator('.ocr-flag')).to_be_visible()
    expect(item).not_to_contain_text('票据号')
    assert not page.evaluate('JSON.stringify(localStorage).includes("票据号")')
    search.fill('/ocr 票据号')
    expect(page.get_by_text('图片文字', exact=True)).to_be_visible()
    expect(item.locator('.ocr-flag')).to_be_visible()
    page.keyboard.press('Control+Space')
    expect(view).to_be_enabled()
    preview.dblclick()
    expect(editor).to_have_value('票据号 301\n更正金额 128.50')
    expect(editor).to_be_focused()
    assert page.evaluate('qa.calls.filter(c=>c==="get_image_ocr").length') == 1
    assert page.evaluate('qa.reads') == reads
    editor.fill('票据号 302')
    expect(update).to_be_enabled()
    assert panel.evaluate('el=>el.scrollWidth===el.clientWidth && el.scrollHeight===el.clientHeight')
    page.evaluate('qa.hold=true; qa.releaseSave=null')
    update.click()
    page.wait_for_function('!!qa.releaseSave')
    expect(panel.get_by_role('status')).to_have_text('正在更新文字…')
    expect(editor).to_be_focused()
    page.evaluate('qa.hold=false; qa.releaseSave()')
    expect(panel.get_by_role('status')).to_have_text('已更新文字')
    assert page.evaluate('qa.saves.at(-1).revision') == 'r2'
    assert page.evaluate('qa.saved') == '票据号 302'
    page.keyboard.press('Escape')
    image.get_by_role('button', name='继续编辑').click()
    expect(editor).to_have_value('票据号 302')
    page.evaluate('qa.error="移除失败"')
    remove.click()
    expect(alert).to_have_text('移除失败')
    expect(remove).to_be_enabled()
    page.evaluate('qa.error=null; qa.hold=true; qa.releaseSave=null')
    remove.click()
    page.wait_for_function('!!qa.releaseSave')
    expect(panel.get_by_role('status')).to_have_text('正在移出搜索…')
    expect(editor).to_be_focused()
    page.evaluate('qa.hold=false; qa.releaseSave()')
    expect(panel.get_by_role('status')).to_have_text('已移出搜索')
    expect(editor).to_have_value('票据号 302')
    expect(save).to_be_enabled()
    assert page.evaluate('qa.saves.at(-1)') == {
        'id':42, 'imageKey':'receipt.png', 'text':None, 'revision':'r3'}
    expect(item).to_have_count(0)
    panel.get_by_title('关闭', exact=True).click()
    search.fill('')
    expect(item).to_have_count(1)
    expect(item.locator('.ocr-flag')).to_have_count(0)

    # Alt reads the corrected draft, keeping native selection and session checks.
    open_image()
    press = page.keyboard.press
    reads = page.evaluate('qa.reads')
    press('Alt')
    expect(image).to_be_visible()
    assert page.evaluate('qa.reads') == reads
    recognize()
    editor.fill('姓名：李四 手机：１３８００００００００')
    editor.evaluate('el => el.setSelectionRange(3,5)')
    before = page.evaluate('qa.transfers.length')
    press('Alt')
    parts = panel.locator('.parts .pick')
    expect(parts).to_have_count(2)
    expect(editor).to_be_hidden()
    press('Control+Enter')
    assert page.evaluate('qa.transfers.length') == before
    press('ArrowDown')
    press('Control+c')
    expect(panel.get_by_role('status')).to_contain_text('已复制手机')
    expected_part = {'id':42,'paste':False,'draft':{
        'text':'１３８００００００００','session':reads+1,'imageKey':'receipt.png'}}
    assert page.evaluate('qa.transfers.at(-1)') == expected_part
    press('Escape')
    expect(editor).to_be_focused()
    assert editor.evaluate('el=>el.value.slice(el.selectionStart,el.selectionEnd)') == '李四'
    expect(editor).to_have_value('姓名：李四 手机：１３８００００００００')
    press('F4')
    expect(parts).to_have_count(2)
    press('2')
    expected_part['paste'] = True
    expect(panel).to_have_count(0)
    assert page.evaluate('qa.transfers.at(-1)') == expected_part
    assert page.evaluate('qa.saved === null && !qa.calls.includes("write_clipboard_text")')

    # A missing PNG must not prevent removal of its previously saved text.
    page.evaluate('qa.saved="遗留文字"; qa.rev="old"; qa.fileMissing=true')
    page.evaluate(await_hide)
    expect(item.locator('.ocr-flag')).to_be_visible()
    item.hover()
    item.get_by_role('button', name='查看大图 (Space)').click()
    view.click()
    expect(editor).to_have_value('遗留文字')
    expect(paste).to_be_disabled()
    expect(copy).to_be_enabled()
    remove.click()
    expect(panel.get_by_role('status')).to_have_text('已移出搜索')
    assert page.evaluate('qa.saved') is None
    assert not errors, errors
    browser.close()
    print('PASS: OCR edit, compare, copy/cut, retry, stale replies, paste, opt-in search, update and removal')
