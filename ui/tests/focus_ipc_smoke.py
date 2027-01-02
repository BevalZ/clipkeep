"""Frontend concurrency/error regression. Native HWND/SendInput is tested separately."""
import json
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

MOCK = r'''
import {mockIPC, mockWindows} from '/node_modules/@tauri-apps/api/mocks.js';
import {emit} from '/node_modules/@tauri-apps/api/event.js';
mockWindows('main');
window.qaCalls=[];
window.qaPending=[];
mockIPC(async (cmd,args={}) => {
  window.qaCalls.push({cmd,args});
  if(cmd==='plugin:window|is_visible') {
    if(location.search.includes('holdVisibility')) return new Promise(resolve=>window.finishVisibility=resolve);
    return true;
  }
  if(cmd==='list_groups') return [];
  if(cmd==='list_clips') return [{id:1,kind:'text',contentType:'text',preview:'焦点回归测试记录',size:24,
    truncated:false,width:null,height:null,favorite:false,pinned:false,updatedAt:Date.now(),source:null,groupId:null,thumb:null}];
  if(cmd==='get_settings') return {settings:{theme:'light',keepOnBlur:false}};
  if(cmd==='get_capture_paused') return false;
  if(cmd==='get_rename_safe_mode') return false;
  if(cmd==='get_update_state') return {kind:'idle'};
  if(cmd==='plugin:app|version') return '0.2.1';
  if(cmd==='paste_clip'||cmd==='copy_clip') return new Promise((resolve,reject)=>window.qaPending.push({resolve,reject}));
  if(cmd==='hide_window') { await emit('window-hidden'); return; }
  return null;
},{shouldMockEvents:true});
if (location.search.includes('holdListeners')) {
  // Hold independent acknowledgements after native registration. A show can
  // arrive between registration and the final subscription acknowledgement.
  const send = window.__TAURI_INTERNALS__.invoke;
  window.subs = {started:[], off:[], pending:{}};
  window.__TAURI_INTERNALS__.invoke = async (cmd, args) => {
    if (cmd === 'plugin:event|unlisten') subs.off.push(args.event);
    if (cmd !== 'plugin:event|listen' || args.event === 'update-state') return send(cmd, args);
    const name = args.event;
    subs.started.push(name);
    if (name === 'settings-changed' && location.search.includes('fail')) {
      return new Promise((_, reject) => { subs.fail = () => reject('registration failed'); });
    }
    const id = await send(cmd, args);
    if (['clips-changed', 'settings-changed'].includes(name)) {
      await new Promise(resolve => { subs.pending[name] = resolve; });
    }
    return id;
  };
}
'''

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, executable_path=os.environ.get('CLIPKEEP_QA_BROWSER_EXE'))
    page = browser.new_page(viewport={'width': 400, 'height': 600},user_agent='Windows NT 10.0')
    errors=[]
    page.on('pageerror', lambda error: errors.append(str(error)))
    def intercept(route):
        response=route.fetch()
        route.fulfill(response=response, body=MOCK+'\n'+response.text())
    page.route('**/src/main.ts*', intercept)
    page.goto('http://127.0.0.1:1420/')
    item=page.get_by_text('焦点回归测试记录', exact=True)
    expect(item).to_be_visible()
    def count(command):
        return page.evaluate('(cmd)=>qaCalls.filter(c=>c.cmd===cmd).length',command)
    def event(name,payload=None):
        page.evaluate('async ([name,payload])=>(await import("/node_modules/@tauri-apps/api/event.js")).emit(name,payload)',[name,payload])

    item.click()
    expect(page.get_by_role('status')).to_have_text('正在准备内容…')
    item.click()
    page.keyboard.press('Enter')
    page.keyboard.press('Control+1')
    assert count('paste_clip')==1
    failure = '准备失败，请重试 ' + 'x' * 512 + '.png'
    page.evaluate('message=>qaPending[0].reject(message)', failure)
    status = page.get_by_role('status')
    expect(status).to_have_text(failure)
    assert status.evaluate('el=>el.scrollWidth<=el.clientWidth && el.scrollHeight>el.clientHeight')
    expect(item).to_be_in_viewport(ratio=1)
    # Retry works once the failed request is finished.
    item.click()
    assert count('paste_clip')==2
    event('window-hidden')
    page.evaluate('qaPending[1].reject("原输入框已失效，请手动粘贴")')
    event('window-shown')
    expect(page.get_by_role('status')).to_have_text('原输入框已失效，请手动粘贴')

    # Clipboard contention after focus restoration is reported on the next show.
    # Never instruct the user to paste the other application's clipboard contents.
    item.click()
    event('window-hidden')
    page.evaluate('qaPending[2].reject("剪贴板已变化，已取消自动粘贴，请重新选择")')
    event('window-shown')
    expect(page.get_by_role('status')).to_have_text('剪贴板已变化，已取消自动粘贴，请重新选择')

    # A late result from an older show must not clear the new request's busy guard.
    item.click()
    assert count('paste_clip')==4
    event('window-hidden')
    event('window-shown')
    item.click()
    assert count('paste_clip')==5
    page.evaluate('qaPending[3].reject("旧会话失败")')
    page.keyboard.press('Enter')
    assert count('paste_clip')==5
    expect(page.get_by_role('status')).to_have_text('正在准备内容…')
    page.evaluate('qaPending[4].resolve()')
    expect(page.get_by_text('正在准备内容…',exact=True)).to_have_count(0)

    page.keyboard.press('Shift+Enter')
    assert count('copy_clip')==1
    event('window-hidden')
    page.evaluate('qaPending[5].resolve()')
    event('window-shown')

    # Existing Escape behavior: clear search first, dismiss second; menus back out first.
    search=page.locator('.search input')
    search.fill('焦点')
    page.keyboard.press('Escape')
    expect(search).to_have_value('')
    assert count('hide_window')==0
    page.get_by_role('button',name='选择分组',exact=True).click()
    page.keyboard.press('Escape')
    expect(page.locator('.directory')).to_have_count(0)
    expect(page.locator('nav.tabs .primary-tab.active')).to_have_text('剪贴板')
    assert count('hide_window')==0
    page.keyboard.press('Escape')
    assert count('hide_window')==1
    event('focus-error','焦点恢复失败，内容已复制')
    event('window-shown')
    expect(page.get_by_role('status')).to_have_text('焦点恢复失败，内容已复制')

    # Explorer inline rename keeps the OS keyboard focus; search remains inert until normal mode.
    event('window-shown',True)
    expect(search).to_be_disabled()
    expect(page.get_by_role('status')).to_contain_text('资源管理器正在重命名')
    event('window-shown',False)
    expect(search).to_be_enabled()
    expect(search).to_be_focused()
    out=Path('docs/focus-qa')
    out.mkdir(parents=True,exist_ok=True)
    page.screenshot(path=str(out/'focus-error-ui.png'))
    assert not errors, errors

    # Native activation and the final window-shown notification can straddle
    # the first few keystrokes. Never read history or act on it until shown.
    event('window-hidden')
    page.evaluate("""() => {
        localStorage.setItem('clipkeep.ui', JSON.stringify({scrollTop: 36000}));
        qaCalls.length=0;
    }""")
    expect(search).to_be_focused()
    expect(page.locator('.list, .topbar')).to_have_count(0)
    page.keyboard.type('/img')
    page.keyboard.press('ArrowLeft')
    page.keyboard.press('Control+1')
    event('clips-changed')
    event('groups-changed')
    assert count('list_clips')==count('list_groups')==count('paste_clip')==0
    event('window-shown',False)
    expect(search).to_have_value('/img')
    expect(search).to_be_focused()
    assert search.evaluate('el=>el.selectionStart')==3
    expect(item).to_be_visible()
    assert page.evaluate('qaCalls.filter(c=>c.cmd==="list_clips").map(c=>[c.args.query,c.args.offset])')==[['/img',0]]

    # A slash typed during activation opens suggestions without querying
    # partial text or letting Ctrl+number paste from the previous list.
    event('window-hidden')
    expect(search).to_be_focused()
    page.keyboard.type('/')
    event('window-shown',False)
    expect(page.get_by_role('listbox',name='搜索指令')).to_be_visible()
    page.keyboard.press('Control+1')
    assert count('list_clips')==1 and count('paste_clip')==0
    page.keyboard.type('img')
    expect(item).to_be_visible()
    assert count('list_clips')==2

    # If WebView2 initially focuses the page, let the browser edit the
    # actual input. Manually appending the key bypasses beforeinput and undo.
    event('window-hidden')
    search.evaluate("""el => {
        window.inserted=[];
        el.addEventListener('beforeinput',e=>inserted.push(e.data));
        el.blur();
    }""")
    page.keyboard.press('Control+1')
    assert page.evaluate('document.activeElement===document.body')
    page.keyboard.type('/img')
    expect(search).to_have_value('/img')
    assert page.evaluate('inserted')==['/','i','m','g']
    expect(page.locator('.shell button, .shell [role="listbox"]')).to_have_count(0)
    search.evaluate("el => { el.setSelectionRange(1,3); el.blur(); }")
    page.keyboard.type('z')
    expect(search).to_have_value('/zg')
    page.keyboard.press('Control+z')
    expect(search).to_have_value('/img')
    event('window-shown',False)
    expect(item).to_be_visible()
    assert page.evaluate('qaCalls.filter(c=>c.cmd==="list_clips").at(-1).args.query') == '/img'

    # Keep an active IME composition on the same input across activation.
    event('window-hidden')
    expect(search).to_be_focused()
    session=page.context.new_cdp_session(page)
    session.send('Input.imeSetComposition',{'text':'shi','selectionStart':3,'selectionEnd':3})
    expect(search).to_have_value('shi')
    event('window-shown',False)
    expect(search).to_have_value('shi')
    session.send('Input.insertText',{'text':'拾'})
    session.detach()
    expect(search).to_have_value('拾')
    page.wait_for_function('qaCalls.some(c=>c.cmd==="list_clips" && c.args.query==="拾")')
    assert not page.evaluate('qaCalls.some(c=>c.cmd==="list_clips" && c.args.query==="shi")')

    # A cancelled show drops all early text. A rename must never adopt it.
    event('window-hidden')
    expect(search).to_be_focused()
    page.keyboard.type('cancelled')
    expect(search).to_have_value('cancelled')
    event('window-hidden')
    expect(search).to_have_value('')
    expect(page.locator('.list, .topbar')).to_have_count(0)
    page.keyboard.press('Control+z')
    expect(search).to_have_value('')
    page.keyboard.type('discard')
    expect(search).to_have_value('discard')
    event('window-shown',True)
    expect(search).to_be_disabled()
    expect(search).to_have_value('')

    # Direct launch can show the native window before subscriptions exist.
    page.goto('http://127.0.0.1:1420/?holdVisibility')
    page.wait_for_function('!!window.finishVisibility')
    expect(search).to_be_focused()
    page.keyboard.type('ferry')
    assert count('list_clips')==0
    page.evaluate('finishVisibility(true)')
    expect(item).to_be_visible()
    expect(search).to_have_value('ferry')
    assert count('list_clips')==1

    # Window events can arrive while the initial visibility request is still in flight.
    for scenario in ('typed', 'hidden', 'rename'):
        page.goto('http://127.0.0.1:1420/?holdVisibility')
        page.wait_for_function('!!window.finishVisibility')
        event('window-shown', scenario=='rename')
        expect(item).to_be_visible()
        if scenario=='typed':
            expect(search).to_be_focused()
            page.keyboard.type('/img')
            expect(search).to_have_value('/img')
            page.wait_for_function('qaCalls.some(c=>c.cmd==="list_clips" && c.args.query==="/img")')
        elif scenario=='hidden':
            event('window-hidden')
            expect(item).to_have_count(0)
        else:
            expect(search).to_be_disabled()
        before=count('list_clips')
        page.evaluate('finishVisibility(true)')
        page.wait_for_function('qaCalls.some(c=>c.cmd==="get_settings")')
        if scenario=='typed':
            expect(search).to_have_value('/img')
            expect(search).to_be_focused()
        elif scenario=='hidden':
            expect(item).to_have_count(0)
        else:
            expect(search).to_be_disabled()
        assert count('list_clips')==before
    # No visibility snapshot until every listener is ready. In-flight callbacks
    # and the fallback must not reset the same prepared input or repeat onShown.
    def held(extra=""):
        page.goto("http://127.0.0.1:1420/?holdListeners" + extra)
        page.wait_for_function("subs.started.length === 11 && !!subs.pending['clips-changed'] && !!(subs.fail || subs.pending['settings-changed'])")
        assert len(set(page.evaluate("subs.started"))) == 11
        assert count("plugin:window|is_visible") == count("get_rename_safe_mode") == 0

    held()
    expect(search).to_be_focused()
    page.keyboard.type("first")
    event("window-shown", False)
    expect(item).to_be_visible()
    assert count("list_clips") == 1
    page.evaluate("subs.pending['settings-changed']()")
    assert count("plugin:window|is_visible") == 0
    page.evaluate("subs.pending['clips-changed']()")
    page.wait_for_function("qaCalls.some(c=>c.cmd==='get_settings')")
    expect(search).to_have_value("first")
    expect(search).to_be_focused()
    assert count("list_clips") == count("plugin:window|is_visible") == 1

    # A hide during registration wins over a stale visible snapshot.
    held()
    event("window-shown", False)
    expect(item).to_be_visible()
    event("window-hidden")
    page.evaluate("Object.values(subs.pending).forEach(resolve=>resolve())")
    page.wait_for_function("qaCalls.some(c=>c.cmd==='get_settings')")
    expect(item).to_have_count(0)
    assert count("list_clips") == count("plugin:window|is_visible") == 1

    for scenario in ("fail", "unmount"):
        held("&" + scenario)
        failed = scenario == "fail"
        if failed:
            page.evaluate("subs.fail()")
        else:
            page.evaluate("document.querySelector('#app').__vue_app__.unmount()")
        page.wait_for_function("subs.off.filter(n=>n!=='update-state').length === 9")
        event("window-shown", False)
        page.evaluate("Object.values(subs.pending).forEach(resolve=>resolve())")
        page.wait_for_function("subs.off.length === subs.started.length + (subs.fail ? -1 : 1)")
        off = page.evaluate("subs.off.filter(n=>n!=='update-state')")
        assert len(set(off)) == len(off) == (10 if failed else 11), off
        assert count("list_clips") == count("plugin:window|is_visible") == 0
        assert count("get_settings") == count("get_rename_safe_mode") == 0

    held("&fail")
    event("window-shown", False)
    expect(item).to_be_visible()
    page.evaluate("subs.fail(); subs.pending['clips-changed']()")
    page.wait_for_function("subs.off.length === 10")
    expect(item).to_have_count(0)
    event("window-shown", False)
    assert count("list_clips") == 1 and count("plugin:window|is_visible") == 0

    # Even a completed registration set must not resume an unmounted app.
    held("&holdVisibility")
    page.evaluate("Object.values(subs.pending).forEach(resolve=>resolve())")
    page.wait_for_function("!!window.finishVisibility")
    page.evaluate("document.querySelector('#app').__vue_app__.unmount(); finishVisibility(true)")
    page.wait_for_function("subs.off.length === 12")
    assert count("list_clips") == count("get_settings") == 0
    assert not errors, errors
    report={'result':'PASS','checks':['duplicate click/Enter/Ctrl+number suppressed','failure retry','hidden error shown next time','clipboard changed warning on reopen',
       'stale request cannot release new busy guard','Shift+Enter copy-only','Escape clears search before hide',
       'Escape closes submenu before hide','native close error visible on next show',
       'rename-safe mode disables search and leaves normal-mode autofocus intact',
       'early search preserves text, caret and IME without reading hidden history',
       'cancelled activation and Explorer rename discard early text',
       'late startup visibility cannot clear input, reload hidden history or exit rename mode',
       'parallel registration preserves early input and releases pending or failed subscriptions'],'pageErrors':errors}
    (out/'focus-ipc-smoke.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
    browser.close()
