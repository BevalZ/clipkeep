"""Appearance, updater, colour preview, delayed responses and tray readiness with mock IPC."""
import json
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

MOCK = r'''
import {mockIPC, mockWindows} from '/node_modules/@tauri-apps/api/mocks.js';
import {emit} from '/node_modules/@tauri-apps/api/event.js';
mockWindows(location.search.includes('tray') ? 'tray_menu' : 'main');
window.qa = {calls:[], holdRead:location.search.includes('holdRead'), settings:{theme:'light',keepOnBlur:false,captureImages:true,
  checkUpdateOnStart:true,pasteImageAsFile:false,maxStorageMb:500,hotkeyEnabled:true,hotkey:'win+v'},
  update:{kind:'idle'}, holdGroups:false, holdUpdate:true, groupReplies:[], updateReplies:[]};
mockIPC(async (cmd,args={}) => {
  qa.calls.push({cmd,args});
  if(cmd==='plugin:window|is_visible') return !location.search.includes('hidden');
  if(cmd==='open_external_url' && qa.failLink) throw 'offline';
  if(cmd==='plugin:app|version') return '0.4.2';
  if(cmd==='list_groups') {
    if(qa.holdGroups) return new Promise(resolve=>qa.groupReplies.push(resolve));
    return [];
  }
  if(cmd==='list_clips') return [{id:1,kind:'text',preview:'#1234',color:'#1234',size:5,
    truncated:false,favorite:false,pinned:false,updatedAt:Date.now(),source:null,groupId:null,thumb:null}];
  if(cmd==='get_settings') {
    const view = {settings:structuredClone(qa.settings),hotkeys:[],dataDir:'mock'};
    if(qa.holdRead) {
      qa.holdRead=false;
      await new Promise(resolve=>qa.releaseRead=resolve);
    }
    if(qa.failRead) throw '读取设置失败';
    return view;
  }
  if(cmd==='update_settings') {
    if(qa.holdWrite) {
      qa.holdWrite=false;
      await new Promise(resolve=>qa.releaseWrite=resolve);
    }
    if(qa.failWrite) { qa.failWrite=false; throw '保存外观失败'; }
    Object.assign(qa.settings,args.patch);
    void emit('settings-changed');
    return structuredClone(qa.settings);
  }
  if(cmd==='get_update_state') {
    if(qa.holdUpdate) return new Promise(resolve=>qa.updateReplies.push(resolve));
    return structuredClone(qa.update);
  }
  if(cmd==='check_update') { qa.update={kind:'available',version:'0.4.3',size:123,portable:false}; await emit('update-state',qa.update); }
  if(cmd==='download_update') { qa.update={kind:'downloading',version:'0.4.3',received:50,total:100}; await emit('update-state',qa.update); }
  if(cmd==='cancel_update') { qa.update={kind:'available',version:'0.4.3',size:123,portable:false}; await emit('update-state',qa.update); }
  if(cmd==='get_lan_state') return {receiveEnabled:false,peers:[],localCodes:[]};
  if(cmd==='get_storage_usage') return {ordinaryBytes:0,protectedBytes:0,databaseBytes:0};
  return false;
},{shouldMockEvents:true});
'''


def check_material(page, event):
    root = page.locator('html')
    group = page.get_by_role('group', name='界面材质')
    classic = group.get_by_role('button', name='经典')
    mist = group.get_by_role('button', name='轻透')
    pure = group.get_by_role('button', name='苹果风')
    shell = page.locator('.shell')
    slider = page.get_by_role('slider', name='背景不透明度')

    def selected(value):
        expect(root).to_have_attribute('data-material', value)
        expect(classic).to_have_attribute('aria-pressed', str(value == 'classic').lower())
        expect(mist).to_have_attribute('aria-pressed', str(value == 'mist').lower())
        expect(pure).to_have_attribute('aria-pressed', str(value == 'pure').lower())
        expect(slider).to_have_count(int(value == 'mist'))

    def cached(value):
        page.wait_for_function("v=>JSON.parse(localStorage.getItem('clipferry.appearance'))?.material===v", arg=value)

    selected('classic')  # The old settings fixture has no material.
    expect(group.get_by_role('button')).to_have_count(3)
    page.set_viewport_size({'width': 340, 'height': 380})
    assert group.evaluate("el=>el.getBoundingClientRect().right<=innerWidth && el.scrollWidth<=el.clientWidth")
    page.evaluate('qa.holdRead=true')
    event('settings-changed')
    page.wait_for_function('!!qa.releaseRead')
    page.evaluate('qa.holdWrite=true')
    classic.focus()
    page.keyboard.press('Tab')
    expect(mist).to_be_focused()
    assert mist.evaluate("b=>b.matches(':focus-visible') && getComputedStyle(b).outlineStyle!='none'")
    page.keyboard.press('Space')
    selected('mist')
    expect(shell).to_have_css('background-color', 'rgba(246, 248, 252, 0.88)')
    expect(slider).to_have_value('88')
    expect(shell).to_have_css('opacity', '1')
    cached('classic')  # Preview only, persistence is deliberately blocked.
    page.evaluate('qa.releaseWrite()')
    cached('mist')
    page.evaluate('qa.releaseRead()')  # Pre-preview snapshot arrives last.
    page.wait_for_function('qa.settings.material==="mist"')
    selected('mist')
    cached('mist')
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="update_settings").map(c=>c.args.patch)') == [{'material': 'mist'}]

    # A succeeds after B has been chosen. B fails, so A must remain saved.
    page.evaluate('qa.holdWrite=true; qa.releaseWrite=null')
    classic.press('Enter')
    selected('classic')
    mist.click()
    selected('mist')
    page.evaluate('qa.holdWrite=true; qa.releaseWrite(); qa.releaseWrite=null')
    page.wait_for_function('!!qa.releaseWrite')
    cached('classic')
    selected('mist')
    page.evaluate('qa.failWrite=true; qa.releaseWrite()')
    expect(page.locator('.banner.error')).to_contain_text('保存外观失败')
    selected('classic')
    cached('classic')

    # A failure from a superseded choice must not leave an error on the winner.
    page.evaluate('qa.holdWrite=qa.failWrite=true; qa.releaseWrite=null')
    mist.click()
    selected('mist')
    classic.click()
    selected('classic')
    page.evaluate('qa.releaseWrite()')
    page.wait_for_function('qa.calls.filter(c=>c.cmd==="update_settings").length===5')
    expect(page.locator('.banner.error')).to_have_count(0)
    selected('classic')

    # A failed reread cannot leave a rejected preview selected.
    page.evaluate('qa.failWrite=qa.failRead=true')
    mist.click()
    expect(page.locator('.banner.error')).to_contain_text('重新读取设置失败')
    selected('classic')
    page.evaluate('qa.failRead=false')
    mist.click()
    cached('mist')
    page.get_by_role('button', name='跟随系统', exact=True).click()
    page.emulate_media(color_scheme='dark')
    expect(root).to_have_attribute('data-theme', 'dark')
    expect(shell).to_have_css('background-color', 'rgba(30, 32, 37, 0.88)')
    selected('mist')
    page.emulate_media(forced_colors='active')
    assert shell.evaluate("el=>getComputedStyle(el).backgroundColor.startsWith('rgb(')")
    page.emulate_media(forced_colors='none', color_scheme='light')
    expect(root).to_have_attribute('data-theme', 'light')
    selected('mist')
    page.get_by_role('button', name='浅色', exact=True).click()
    page.wait_for_function("qa.settings.theme==='light'")
    density = page.get_by_role('group', name='列表密度')
    for label, value in [('紧凑', 'compact'), ('舒适', 'comfortable'), ('标准', 'standard')]:
        density.get_by_role('button', name=label).click()
        expect(shell).to_have_class(f'shell {value}')
        assert page.evaluate('qa.calls.filter(c=>c.cmd==="update_settings").at(-1).args.patch') == {'density': value}
        selected('mist')
    # Out-of-order settings snapshots must not reset the list density or the colour mode.
    page.evaluate('qa.releaseRead=null; qa.holdRead=true')
    event('settings-changed')
    page.wait_for_function('!!qa.releaseRead')
    density.get_by_role('button', name='紧凑').click()
    expect(shell).to_have_class('shell compact')
    page.get_by_role('button', name='深色', exact=True).click()
    expect(root).to_have_attribute('data-theme', 'dark')
    page.evaluate('qa.releaseRead()')
    expect(shell).to_have_class('shell compact')
    expect(root).to_have_attribute('data-theme', 'dark')
    selected('mist')
    density.get_by_role('button', name='标准').click()
    page.get_by_role('button', name='浅色', exact=True).click()
    expect(root).to_have_attribute('data-theme', 'light')
    expect(shell).to_have_class('shell standard')
    check_opacity(page, event, slider, selected, cached)
    page.set_viewport_size({'width': 400, 'height': 600})


def check_opacity(page, event, slider, selected, cached):
    shell = page.locator('.shell')
    row = page.locator('.opacity-row')
    expect(slider).to_have_attribute('min', '82')
    expect(slider).to_have_attribute('max', '100')
    assert row.evaluate('el=>el.scrollWidth<=el.clientWidth && el.getBoundingClientRect().right<=innerWidth')

    def writes():
        return page.evaluate('qa.calls.filter(c=>c.args.patch?.panelOpacity!==undefined).map(c=>c.args.patch)')

    def shown(n):
        expect(slider).to_have_value(str(n))
        expect(slider).to_have_attribute('aria-valuetext', f'{n}%')
        expect(row.locator('span')).to_have_text(f'{n}%')
        expect(shell).to_have_css('opacity', '1')
        color = 'rgb(246, 248, 252)' if n == 100 else f'rgba(246, 248, 252, {n / 100})'
        expect(shell).to_have_css('background-color', color)

    def persisted(n):
        page.wait_for_function("""n=>JSON.parse(localStorage.getItem('clipferry.appearance')).panelOpacity===n""", arg=n)

    def drag(n):
        slider.evaluate("""(el,n)=>{
            for(let i=0;i<50;i++) {
                el.value=i===49?n:82+i%19;
                el.dispatchEvent(new Event('input'));
            }
        }""", n)

    def release():
        slider.dispatch_event('change')

    # Input is local. A read while dragging must not replace it or update the cache.
    drag(93)
    shown(93)
    event('settings-changed')
    shown(93)
    persisted(88)
    assert not writes()
    release()
    persisted(93)
    assert writes() == [{'panelOpacity': 93}]
    drag(93)
    release()
    assert len(writes()) == 1

    # Escape cancels the drag, including input/change sent after Escape.
    drag(82)
    shown(82)
    slider.press('Escape')
    drag(97)
    release()
    shown(93)
    assert len(writes()) == 1
    slider.press('Home')
    shown(82)
    persisted(82)
    slider.press('End')
    shown(100)
    persisted(100)
    slider.press('ArrowLeft')
    shown(99)
    persisted(99)
    assert writes()[-3:] == [{'panelOpacity': n} for n in (82, 100, 99)]

    # A completed write remains the rollback target when the next write and reread fail.
    page.evaluate('qa.holdWrite=true; qa.releaseWrite=null')
    slider.press('ArrowLeft')
    page.wait_for_function('!!qa.releaseWrite')
    slider.press('ArrowLeft')
    shown(97)
    persisted(99)
    page.evaluate('qa.holdWrite=true; qa.releaseWrite(); qa.releaseWrite=null')
    page.wait_for_function('!!qa.releaseWrite')
    persisted(98)
    shown(97)
    page.evaluate('qa.failWrite=qa.failRead=true; qa.releaseWrite()')
    expect(page.locator('.banner.error')).to_contain_text('重新读取设置失败')
    shown(98)
    page.evaluate('qa.failRead=false')

    # Switching to Pure cancels only the draft. Both opaque materials remember Mist's value.
    drag(82)
    shown(82)
    page.get_by_role('button', name='苹果风').press('Enter')
    selected('pure')
    cached('pure')
    expect(shell).to_have_css('background-color', 'rgb(242, 242, 247)')
    page.get_by_role('button', name='深色', exact=True).click()
    expect(shell).to_have_css('background-color', 'rgb(25, 25, 27)')
    page.get_by_role('button', name='浅色', exact=True).click()
    page.get_by_role('button', name='经典', exact=True).click()
    selected('classic')
    cached('classic')
    page.get_by_role('button', name='轻透', exact=True).click()
    selected('mist')
    cached('mist')
    shown(98)
    persisted(98)
    assert len(writes()) == 6

    # A hidden settings view must not leak an uncommitted drag into the next session.
    slider.dispatch_event('pointerdown')
    drag(82)
    shown(82)
    event('window-hidden')
    expect(slider).to_have_count(0)
    event('window-shown')
    page.locator('.settings-btn').click()
    shown(98)
    assert len(writes()) == 6
    # Drag the native thumb. A canceled pointer can still move before release.
    slider.scroll_into_view_if_needed()
    box = slider.bounding_box()
    x, y = box['x'], box['y'] + box['height'] / 2
    for cancel in (True, False):
        page.mouse.move(x + box['width'] - 2, y)
        page.mouse.down()
        page.mouse.move(x + 2, y, steps=10)
        shown(82)
        assert len(writes()) == 6
        if cancel:
            page.keyboard.press('Escape')
            page.mouse.move(x + box['width'] / 2, y)
        page.mouse.up()
        shown(98 if cancel else 82)
    persisted(82)
    assert len(writes()) == 7
    page.emulate_media(forced_colors='active')
    assert shell.evaluate("el=>getComputedStyle(el).backgroundColor.startsWith('rgb(')")
    page.emulate_media(forced_colors='none')
    shown(82)
    # Test the least favorable flat desktop colors at the lower limit.
    for theme, desktop in [('dark', 'white'), ('light', 'black')]:
        page.evaluate('v=>qa.settings.theme=v', theme)
        event('settings-changed')
        expect(page.locator('html')).to_have_attribute('data-theme', theme)
        colors = page.evaluate("""desktop=>{
            const ctx = document.createElement('canvas').getContext('2d');
            function paint(color) {
                ctx.fillStyle = color;
                ctx.fillRect(0, 0, 1, 1);
                return Array.from(ctx.getImageData(0, 0, 1, 1).data).slice(0, 3);
            }
            paint(desktop);
            const background = paint(getComputedStyle(document.querySelector('.shell')).backgroundColor);
            const labels = document.querySelectorAll('.settings h3, .settings .foot, .settings .title');
            return [background, ...Array.from(labels, el => paint(getComputedStyle(el).color))];
        }""", desktop)
        background, *labels = map(luminance, colors)
        for text in labels:
            assert (max(background, text) + .05) / (min(background, text) + .05) >= 4.5


def luminance(rgb):
    def linear(c):
        return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4

    return sum(weight * linear(c / 255) for weight, c in zip((.2126, .7152, .0722), rgb))


def check_delete_contrast(page, event):
    page.locator('.search input').press('Delete')
    dialog = page.locator('.delete-confirm-modal')
    confirm = dialog.locator('.group-delete-confirm')
    cancel = dialog.locator('.group-cancel')
    expect(cancel).to_be_focused()

    def check(state):
        # Composite the translucent button over the dialog, including hover brightness.
        colors = confirm.evaluate("""button => {
            const ctx = new OffscreenCanvas(1, 1).getContext('2d');
            const style = getComputedStyle(button);
            function paint(color) {
                ctx.fillStyle = color;
                ctx.fillRect(0, 0, 1, 1);
                return Array.from(ctx.getImageData(0, 0, 1, 1).data).slice(0, 3);
            }
            paint(getComputedStyle(button.closest('.menu-surface')).backgroundColor);
            ctx.filter = style.filter;
            ctx.globalAlpha = Number(style.opacity);
            return [paint(style.backgroundColor), paint(style.color)];
        }""")
        low, high = sorted(map(luminance, colors))
        ratio = (high + .05) / (low + .05)
        assert ratio >= 4.5, (material, theme, state, ratio, colors)

    for material in ('classic', 'pure', 'mist'):
        for theme in ('dark', 'light'):
            page.evaluate('v => Object.assign(qa.settings, v)', dict(material=material, theme=theme))
            event('settings-changed')
            expect(page.locator('html')).to_have_attribute('data-material', material)
            expect(page.locator('html')).to_have_attribute('data-theme', theme)
            cancel.hover()
            cancel.focus()
            check('default')
            page.keyboard.press('Tab')
            expect(confirm).to_be_focused()
            expect(confirm).to_have_css('outline-style', 'solid')
            check('focus')
            page.keyboard.press('Shift+Tab')
            confirm.hover()
            check('hover')
            page.mouse.down()
            check('active')
            cancel.hover()  # Release outside the confirmation to avoid a click.
            page.mouse.up()
    page.keyboard.press('Escape')


def check_release_notes(page, event):
    version = json.loads((Path(__file__).resolve().parents[1] / 'package.json').read_text())['version']
    url = 'http://127.0.0.1:1420/'
    dialog = page.get_by_role('dialog', name='更新说明')
    done = dialog.get_by_role('button', name='知道了')
    search = page.locator('.search input')
    trigger = page.get_by_role('button', name='更新说明', exact=True)

    def stored():
        return page.evaluate("localStorage.getItem('clipferry.lastRelease')")

    # Clean installs skip the announcement. A legacy profile has UI preferences only.
    page.goto(url)
    expect(search).to_be_focused()
    expect(dialog).to_have_count(0)
    assert stored() == version
    page.evaluate("localStorage.removeItem('clipferry.lastRelease')")
    page.goto(url + '?tray=1')
    page.wait_for_function('qa.calls.some(c=>c.cmd==="tray_menu_ready")')
    assert stored() is None
    page.goto(url + '?hidden')
    page.wait_for_function('qa.calls.some(c=>c.cmd==="get_settings")')
    expect(dialog).to_have_count(0)
    assert stored() is None
    event('window-shown', True)  # Explorer rename
    expect(search).to_be_disabled()
    expect(dialog).to_have_count(0)
    event('window-hidden')
    search.fill('already typing')
    event('window-shown')
    expect(search).to_have_value('already typing')
    expect(dialog).to_have_count(0)
    assert stored() is None
    event('window-hidden')
    event('window-shown')
    expect(done).to_be_focused()
    expect(dialog).to_contain_text('v' + version)
    assert stored() == version
    assert dialog.evaluate("""el => el.matches(':modal') && el.scrollWidth <= el.clientWidth &&
        el.getBoundingClientRect().bottom <= innerHeight && el.getBoundingClientRect().top >= 0""")
    event('window-shown')  # A duplicate notification must not dismiss it.
    for key in ['Control+1', 'Delete', 'F4', 'Alt', 'Control+Enter', 'Shift+Space']:
        page.keyboard.press(key)
    expect(done).to_be_focused()
    assert not page.evaluate("""qa.calls.some(c=>['hide_window','paste_clip','delete_clip',
        'open_external_url','install_update'].includes(c.cmd))""")
    page.keyboard.press('Escape')
    expect(dialog).to_have_count(0)
    expect(search).to_be_focused()
    event('window-hidden')
    event('window-shown')
    expect(search).to_be_focused()
    page.goto(url)
    expect(search).to_be_focused()
    expect(dialog).to_have_count(0)

    # The link is pinned to the installed release even when an update is pending.
    page.get_by_role('button', name='设置', exact=True).click()
    expect(page.get_by_role('button', name='返回 (Esc)')).to_be_visible()
    trigger.click()
    event('update-state', {'kind': 'ready', 'version': '99.0.0'})
    link = dialog.get_by_role('button', name='完整说明')
    page.evaluate('qa.failLink=true')
    link.click()
    expect(dialog.get_by_role('alert')).to_be_visible()
    page.evaluate('qa.failLink=false')
    link.click()
    expect(dialog.get_by_role('alert')).to_have_count(0)
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="open_external_url").map(c=>c.args.url)') == [
        'https://github.com/BevalZ/clipkeep/releases/tag/v' + version] * 2
    page.keyboard.press('Escape')
    expect(trigger).to_be_focused()
    trigger.click()
    done.click()
    expect(page.get_by_role('button', name='立即安装')).to_be_visible()

    # A real version increment shows once. A downgrade preserves the newer marker.
    page.evaluate("localStorage.setItem('clipferry.lastRelease', '0.9.0')")
    page.reload()
    expect(done).to_be_focused()
    event('window-hidden')
    event('window-shown')
    expect(search).to_be_focused()
    assert stored() == version
    page.evaluate("localStorage.setItem('clipferry.lastRelease', '99.0.0')")
    page.reload()
    expect(search).to_be_focused()
    expect(dialog).to_have_count(0)
    assert stored() == '99.0.0'


def check_material_startup(page):
    root = page.locator('html')
    # Delay the native read to observe the first frame independently.
    page.goto('http://127.0.0.1:1420/?holdRead')
    page.wait_for_function('!!qa.releaseRead')
    expect(root).to_have_attribute('data-material', 'mist')
    expect(page.locator('.shell')).to_have_css('background-color', 'rgba(246, 248, 252, 0.82)')
    page.evaluate('qa.releaseRead()')
    expect(root).to_have_attribute('data-material', 'classic')
    page.evaluate("""localStorage.setItem('clipferry.appearance', JSON.stringify({material:'mist',panelOpacity:50}))""")
    page.reload()
    page.wait_for_function('!!qa.releaseRead')
    expect(page.locator('.shell')).to_have_css('background-color', 'rgba(246, 248, 252, 0.88)')
    page.evaluate('qa.releaseRead()')
    expect(root).to_have_attribute('data-material', 'classic')
    page.evaluate("""() => {
        localStorage.setItem('clipkeep.theme', 'dark')
        localStorage.setItem('clipferry.appearance', '{')
    }""")
    page.reload()
    page.wait_for_function('!!qa.releaseRead')
    expect(root).to_have_attribute('data-theme', 'dark')
    expect(root).to_have_attribute('data-material', 'classic')
    page.evaluate('qa.releaseRead()')
    expect(root).to_have_attribute('data-theme', 'light')
    page.add_init_script("Object.defineProperty(window, 'localStorage', {get(){throw Error('disabled')}})")
    page.goto('http://127.0.0.1:1420/')
    page.get_by_role('button', name='设置', exact=True).click()
    page.get_by_role('button', name='更新说明', exact=True).click()
    page.get_by_role('button', name='关闭更新说明').click()
    page.get_by_role('button', name='轻透').click()
    page.wait_for_function('qa.settings.material==="mist"')
    expect(root).to_have_attribute('data-material', 'mist')
    # Losing the Settings component must not lose the rollback target.
    page.evaluate('qa.holdWrite=true; qa.failWrite=true')
    page.get_by_role('button', name='经典').click()
    expect(root).to_have_attribute('data-material', 'classic')
    page.keyboard.press('Escape')
    expect(page.locator('.settings')).to_have_count(0)
    page.evaluate('qa.releaseWrite()')
    expect(root).to_have_attribute('data-material', 'mist')
    expect(page.locator('.item.selected')).to_be_visible()


with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get('CLIPKEEP_QA_BROWSER_EXE'), headless=True)
    page = browser.new_page(viewport={'width': 400, 'height': 600})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def intercept(route):
        response = route.fetch()
        route.fulfill(response=response, body=MOCK + '\n' + response.text())

    page.route('**/src/main.ts*', intercept)
    page.goto('http://127.0.0.1:1420/')
    expect(page.locator('.hex-preview')).to_have_text('#1234')
    assert page.locator('.item').evaluate('el=>el.getBoundingClientRect().height') == 112

    def event(name, payload=None):
        page.evaluate('async ([name,payload])=>(await import("/node_modules/@tauri-apps/api/event.js")).emit(name,payload)', [name, payload])

    # A delayed initial fetch must not overwrite a newer event.
    page.wait_for_function('qa.updateReplies.length===1')
    event('update-state', {'kind': 'available', 'version': '0.4.3', 'size': 123, 'portable': False})
    page.evaluate('qa.updateReplies.shift()({kind:"idle"}); qa.holdUpdate=false')
    expect(page.locator('.settings-btn .update-dot')).to_be_visible()

    page.get_by_role('button', name='设置', exact=True).click()
    expect(page.locator('.settings > .topbar')).to_have_css('background-color', 'rgb(251, 251, 252)')
    check_material(page, event)
    credits = page.locator('.row').filter(has_text='特别感谢')
    expect(page.locator('.update-row .name')).to_contain_text('拾贴 ClipFerry v0.4.2')
    expect(credits).to_contain_text('桌面端主体和界面源自 Fomovet/clipkeep')
    expect(credits).to_contain_text('Android 客户端、跨设备互传、图片文字纠错与搜索')
    expect(credits).to_contain_text('Linux.do 社区')
    for state, count in [({'kind': 'idle'}, 1), ({'kind': 'error', 'version': '0.4.3', 'message': '下载失败 ' + 'x' * 60}, 2)]:
        event('update-state', state)
        expect(page.locator('.update-actions button')).to_have_count(count)
        for width in (340, 400, 540):
            page.set_viewport_size({'width': width, 'height': 600})
            assert page.locator('.update-row').locator('..').evaluate(
                "card => [...card.querySelectorAll('.name,.desc,.label,.update-row,.update-actions')].every(el=>el.scrollWidth<=el.clientWidth+1)")
    page.set_viewport_size({'width': 400, 'height': 600})
    event('update-state', {'kind': 'idle'})
    assert not page.evaluate('qa.calls.some(c=>c.cmd==="open_external_url")')
    for link in ['Fomovet/clipkeep', 'BevalZ 维护的拾贴', 'Linux.do']:
        credits.get_by_role('button', name=link, exact=True).click()
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="open_external_url").map(c=>c.args.url)') == [
        'https://github.com/Fomovet/clipkeep', 'https://github.com/BevalZ/clipkeep', 'https://linux.do/']
    page.get_by_role('button', name='检查更新', exact=True).click()
    page.get_by_role('button', name='下载安装包', exact=True).click()
    expect(page.get_by_role('progressbar', name='下载进度')).to_have_attribute('aria-valuenow', '50')
    page.get_by_role('button', name='取消', exact=True).click()
    expect(page.get_by_role('button', name='下载安装包', exact=True)).to_be_visible()
    event('update-state', {'kind': 'ready', 'version': '0.4.3'})
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="install_update").length') == 0
    page.get_by_role('button', name='立即安装', exact=True).click()
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="install_update").length') == 1
    page.locator('label.row').filter(has_text='图片粘贴时附带文件名').locator('input').click()
    page.wait_for_function('qa.settings.pasteImageAsFile')
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="update_settings").at(-1).args.patch') == {'pasteImageAsFile': True}

    # Group/status replies from a hidden session must not repopulate its view.
    page.get_by_role('button', name='返回 (Esc)').click()
    expect(page.locator('.item.selected')).to_have_css('background-color', 'rgb(238, 243, 253)')
    page.locator('.item.selected').click(button='right')
    expect(page.locator('.clip-menu')).to_have_css('background-color', 'rgb(255, 255, 255)')
    page.keyboard.press('Escape')
    page.evaluate('qa.holdGroups=true')
    event('window-shown')
    page.wait_for_function('qa.groupReplies.length===1')
    event('window-hidden')
    page.evaluate('qa.groupReplies.shift()([{id:99,name:"stale",position:0}]);qa.holdGroups=false')
    expect(page.locator('.item')).to_have_count(0)
    event('window-shown')
    expect(page.locator('.hex-preview')).to_be_visible()
    check_delete_contrast(page, event)

    page.evaluate("localStorage.setItem('clipkeep.theme', 'dark')")
    page.goto('http://127.0.0.1:1420/?tray=1')
    page.wait_for_function('qa.calls.some(c=>c.cmd==="tray_menu_ready")')
    primary = page.get_by_role('button', name='打开主页面')
    expect(primary).to_be_visible()
    # Accent text loses contrast on the highlighted tray row.
    page.mouse.move(0, 0)
    label = primary.locator('.menu-text')
    resting_color = label.evaluate('el => getComputedStyle(el).color')
    page.keyboard.press('Tab')
    expect(primary).to_be_focused()
    expect(primary).to_have_css('outline-style', 'solid')
    expect(label).to_have_css('color', resting_color)
    page.keyboard.press('Tab')
    primary.hover()
    expect(label).to_have_css('color', resting_color)
    expect(page.locator('.tray-shell')).to_have_css('background-color', 'rgb(255, 255, 255)')
    assert page.evaluate("localStorage.getItem('clipkeep.theme')") == 'dark'
    page.evaluate("qa.settings.material='pure'")
    event('settings-changed')
    expect(page.locator('html')).to_have_attribute('data-material', 'pure')
    assert page.evaluate("JSON.parse(localStorage.getItem('clipferry.appearance')).material") == 'mist'
    page.evaluate("localStorage.setItem('clipkeep.theme', 'light')")
    calls = page.evaluate('qa.calls.map(c=>c.cmd)')
    assert calls.index('get_settings') < calls.index('tray_menu_ready')
    # A reused Linux popup waits for fresh settings before signalling readiness.
    page.evaluate("qa.holdRead = true; qa.settings.material = 'mist'")
    before = calls.count('tray_menu_ready')
    event('tray-menu-shown', True)
    page.wait_for_function("!!qa.releaseRead")
    expect(page.locator('.tray-shell')).to_have_count(0)
    assert page.evaluate("qa.calls.filter(c=>c.cmd==='tray_menu_ready').length") == before
    page.evaluate("qa.releaseRead()")
    page.wait_for_function("n => qa.calls.filter(c=>c.cmd==='tray_menu_ready').length === n+1", arg=before)
    expect(page.locator('html')).to_have_attribute('data-material', 'mist')
    expect(page.locator('.tray-shell')).to_be_visible()
    # A settings change overtaking a slow read must settle the same open once.
    page.evaluate("qa.holdRead = true; qa.releaseRead = null")
    event('tray-menu-shown', True)
    page.wait_for_function("!!qa.releaseRead")
    page.evaluate("qa.settings.material = 'pure'")
    event('settings-changed')
    expect(page.locator('html')).to_have_attribute('data-material', 'pure')
    expect(page.locator('.tray-shell')).to_be_visible()
    page.evaluate("qa.releaseRead()")
    event('tray-menu-shown')
    expect(page.locator('html')).to_have_attribute('data-material', 'pure')
    assert page.evaluate("qa.calls.filter(c=>c.cmd==='tray_menu_ready').length") == before + 2
    check_material_startup(page)
    page.close()
    page = browser.new_page(viewport={'width': 340, 'height': 380}, user_agent='Windows NT 10.0')
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.route('**/src/main.ts*', intercept)
    check_release_notes(page, event)
    print('PASS: upgrade notes, deferred first show, shortcuts, replay, offline link and downgrade')
    assert not errors, errors
    browser.close()
    print('PASS: material preview/cache/rollback, colour row, update ordering/download/cancel/install, settings patch, hidden replies, tray readiness')
