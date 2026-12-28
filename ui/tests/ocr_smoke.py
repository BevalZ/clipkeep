"""Windows OCR preview with mocked IPC. No system clipboard or user images."""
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
window.qa = {emit, calls:[], transfers:[], reads:0, settings:{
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
  if (cmd === 'get_settings') return {settings:structuredClone(qa.settings), hotkeys:[], dataDir:'mock'};
  if (cmd === 'list_clips') return [image];
  if (cmd === 'locate_clip') return qa.missing ? null : {offset:0, rows:[image]};
  if (cmd === 'get_clip_image_path') return '/mock-image.svg';
  if (cmd === 'ocr_image_text') {
    qa.reads++;
    if (qa.error) throw qa.error;
    const draft = {text:'总计 128.00\n已付款', session:qa.reads, imageKey:'receipt.png'};
    if (qa.hold) return new Promise(resolve=>{qa.finish=()=>resolve(draft)});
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

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CLIPKEEP_QA_BROWSER_EXE'), headless=True)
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

    open_image()
    page.evaluate('qa.error="没有识别到文字"')
    read.click()
    expect(alert).to_have_text("没有识别到文字")
    expect(image).to_be_visible()
    page.evaluate('qa.error=null')
    recognize()
    assert page.evaluate('qa.transfers.length') == 0
    editor.fill("  已核对\n金额 128.00  ")
    copy.click()
    expect(panel.get_by_role('status')).to_have_text('已复制 OCR 结果')
    expected = {'id': 42, 'paste': False, 'draft': {
        'text': '  已核对\n金额 128.00  ', 'session': 2, 'imageKey': 'receipt.png'}}
    assert page.evaluate('qa.transfers') == [expected]

    # Compare with the image, then resume the same edit without running OCR again.
    page.keyboard.press('Escape')
    page.keyboard.press('Control+Enter')
    expect(image).to_be_visible()
    paste.focus()
    page.keyboard.press('Control+Enter')
    expect(image).to_be_visible()
    assert 'paste_clip' not in page.evaluate('qa.calls')
    image.get_by_role('button', name='继续编辑').click()
    expect(editor).to_have_value(expected['draft']['text'])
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
    editor.dispatch_event('keydown', {'key':'Enter', 'ctrlKey':True, 'isComposing':True})
    editor.dispatch_event('keydown', {'key':'Enter', 'ctrlKey':True, 'repeat':True})
    assert page.evaluate('qa.transfers.length') == 1
    page.evaluate('qa.error="原图片记录已失效"')
    paste.click()
    expect(alert).to_have_text('原图片记录已失效')
    expect(editor).to_have_value(expected['draft']['text'])
    page.evaluate('qa.error=null; qa.hold=true')
    page.keyboard.press('Control+Enter')
    page.wait_for_function('!!qa.sent')
    expect(paste).to_be_disabled()
    expect(editor).not_to_be_editable()
    page.keyboard.press('Control+Enter')
    expected['paste'] = True
    assert page.evaluate('qa.transfers.slice(1)') == [expected, expected]
    page.evaluate('qa.sent(); qa.hold=false')
    expect(panel).to_have_count(0)

    # Late results must not repopulate the next session, even for the same image ID.
    open_image()
    page.evaluate('qa.hold=true')
    read.click()
    page.wait_for_function('!!qa.finish')
    page.keyboard.press('Enter')
    expect(image).to_be_visible()
    await_hide = """async () => {await qa.emit('window-hidden'); await qa.emit('window-shown')}"""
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
    page.evaluate('qa.error=null')
    page.keyboard.press('Control+x')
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
    assert not errors, errors
    browser.close()
    print('PASS: OCR edit, compare, copy/cut, bounds, retry, stale replies, location and one-click paste')
