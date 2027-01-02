"""Search actions in populated, empty and delayed views using the app's mock IPC."""
import os
from playwright.sync_api import expect, sync_playwright

MOCK = r'''
import {mockIPC, mockWindows} from '/node_modules/@tauri-apps/api/mocks.js';
import {emit} from '/node_modules/@tauri-apps/api/event.js';
mockWindows('main');
window.qa = {emit, calls: [], theme: 'light'};
const row = id => ({id, kind:'text', preview:'记录-' + id, favorite:false, pinned:false,
    note:id===1?'#项目 #标签1 #标签2 #标签3 #标签4 #标签5 #标签6 #标签7 #标签8 #' + '超长标题'.repeat(15):null,
    size:100, updatedAt:Date.now(), groupId:null, truncated:false});
mockIPC(async (cmd,args={}) => {
  qa.calls.push({cmd,args});
  if(cmd==='plugin:window|is_visible') return true;
  if(cmd==='list_groups') return [{id:9, name:'工作',sortOrder:0}];
  if(cmd==='get_settings') return {settings:{theme:qa.theme,material:qa.material,panelOpacity:qa.opacity,density:'standard'},hotkeys:[]};
  if(cmd==='get_update_state') return {kind:'idle'};
  if(cmd==='get_capture_paused') return 0;
  if(cmd==='preview_duplicates') {
    if(qa.holdReview) return new Promise(resolve=>qa.finishReview=resolve);
    if(qa.scanFails) throw '无法检查';
    const item=(id,preview)=>({id,preview,bytes:32,favorite:id===1,hasNote:id===2,groupIds:id===2?[9]:[],updatedAt:id});
    return qa.noDuplicates ? {revision:'empty',deleteCount:0,groups:[]} : {
      revision:qa.fresh?'new':'review',deleteCount:3,groups:[
        {keep:item(1,'保留内容'),remove:[item(2,'重复内容'),item(3,'重复内容')],groupIds:[8,9]},
        {keep:item(5,'很长的预览'.repeat(24)),remove:[item(4,'敏感内容 · 已遮罩')],groupIds:[]}
      ]
    };
  }
  if(cmd==='clear_duplicates') {
    if(qa.deleteFails) throw '写入失败';
    if(qa.stale) { qa.stale=false; qa.fresh=true; return null; }
    return new Promise(resolve=>qa.finishClear=resolve);
  }
  if(cmd==='preview_clean_clips') {
    if(args.query==='/ocr clean') return {rows:[row(1)],preview:{
      count:1,imageCount:1,totalBytes:100,protectedCount:0,revision:'original'}};
    return {rows:[],preview:{count:0,protectedCount:2}};
  }
  if(cmd==='list_clips') {
    const {scope,groupId,query,offset,limit}=args;
    if(limit===1 && qa.hold) return new Promise(resolve=>qa.resolve=()=>resolve([row(77)]));
    if(query==='等一下') return new Promise(resolve=>qa.resume=()=>resolve([]));
    if(query.endsWith('暂时失败') && !qa.fixed) throw qa.readError || '磁盘暂不可用';
    if(qa.empty || query==='零命中' || (scope!=='all' && query!=='长列表')) return [];
    const base = query==='/unfav /grouped 长列表' ? 4000
      : query==='长列表' ? (scope==='group' && groupId===9 ? 3000 : scope==='fav' ? 2000 : 1000) : 0;
    const count = base ? 1210 : 9;
    return Array.from({length:Math.min(limit,Math.max(0,count-offset))},(_,i)=>row(base+offset+i+1));
  }
  return false;
},{shouldMockEvents:true});
'''

def check_duplicates(page, search, button):
    press = page.keyboard.press
    dialog = page.get_by_role('dialog', name='一键清除重复')
    review = dialog.locator('.review')
    confirm = dialog.get_by_role('button', name='确认清理全部')

    def confirmations():
        return page.evaluate('qa.calls.filter(c=>c.cmd==="clear_duplicates").map(c=>c.args.revision)')

    page.evaluate('qa.calls=[]')
    for query in ('//dedup', '/freq /dedup', '/img /dedup', '搜索 /dedup'):
        search.fill(query)
        expect(page.locator('.command-palette')).to_have_count(0)
    assert not page.evaluate('qa.calls.some(c=>c.cmd==="preview_duplicates")')
    search.fill('/dedup')
    expect(page.locator('.palette-row')).to_have_count(1)
    press('Enter')
    expect(dialog).to_contain_text('2 组重复，将永久删除 3 条')
    cards = dialog.locator('article')
    expect(cards).to_have_count(2)
    expect(cards.first).to_contain_text('保留 #1')
    expect(cards.first).to_contain_text('删除 2 条')
    expect(cards.first).to_contain_text('保留内容')
    expect(cards.first).to_contain_text('删除 #2 · 有备注 · 工作')
    expect(cards.last).to_contain_text('敏感内容 · 已遮罩')
    expect(dialog).to_contain_text('信息最全')
    expect(dialog).to_contain_text('备份仅含主分组')
    assert dialog.evaluate("""el => {
        const rect = el.getBoundingClientRect();
        const list = el.querySelector('.review');
        const footer = el.querySelector('footer').getBoundingClientRect();
        return rect.x>=0 && rect.y>=0 && rect.right<=innerWidth && rect.bottom<=innerHeight &&
            footer.bottom<=innerHeight && list.scrollHeight>list.clientHeight &&
            list.clientHeight>60 && list.scrollWidth===list.clientWidth;
    }""")
    press('Control+Enter')
    expect(confirm).to_be_enabled()
    # The neutral hover background would leave the confirmation text almost invisible.
    dialog.get_by_role('button', name='取消').hover()
    fill = confirm.evaluate('el=>getComputedStyle(el).backgroundColor')
    confirm.hover()
    expect(confirm).to_have_css('background-color', fill)
    expect(review).to_be_focused()
    # A focused confirmation must ignore modified Enter/Space and key repeats.
    confirm.focus()
    for key in ('Alt', 'F2', 'F4', 'Alt+Enter', 'Control+Enter', 'Shift+Enter',
                'Alt+Space', 'Control+Space', 'Shift+Space', 'Control+d', 'Delete'):
        press(key)
        assert confirmations() == [], key
        expect(confirm).to_be_focused()
        expect(page.locator('.preview-panel')).to_have_count(0)
    for key in ('Enter', ' '):
        for flags in ({'repeat': True}, {'isComposing': True}, {'keyCode': 229}):
            assert not confirm.evaluate("""(button, props) => button.dispatchEvent(
                new KeyboardEvent('keydown', {bubbles:true, cancelable:true, ...props}))""",
                {'key': key, **flags})
    press('Escape')
    expect(dialog).to_have_count(0)
    expect(search).to_be_focused()
    assert confirmations() == []

    # The settings entry shares the same preview, including a harmless empty state.
    page.evaluate('qa.noDuplicates=true')
    button('设置').click()
    trigger = button('一键清除重复')
    trigger.click()
    expect(dialog).to_contain_text('没有可清理的重复记录')
    expect(confirm).to_have_count(0)
    dialog.get_by_role('button', name='关闭').click()
    expect(trigger).to_be_focused()
    assert confirmations() == []
    page.evaluate('qa.noDuplicates=false;qa.stale=true')
    trigger.click()
    expect(confirm).to_be_enabled()
    assert review.evaluate('el=>{el.scrollTop=el.scrollHeight; return el.scrollTop>0}')
    confirm.press('Enter')
    expect(dialog).to_contain_text('记录已变化，未删除')
    expect(confirm).to_be_enabled()
    expect(review).to_be_focused()
    expect(review.get_by_role('alert')).to_be_in_viewport(ratio=1)
    assert review.evaluate('el=>el.scrollTop') == 0
    assert confirmations() == ['review']
    confirm.press('Space')
    expect(dialog.get_by_role('button', name='清理中…')).to_be_disabled()
    expect(review).to_be_focused()
    press('Escape')
    expect(dialog).to_be_visible()
    page.evaluate('qa.finishClear(2)')
    expect(dialog).to_contain_text('已删除 2 条重复记录')
    expect(review).to_be_focused()
    expect(confirm).to_have_count(0)
    assert confirmations() == ['review','new']
    press('Escape')
    expect(dialog).to_have_count(0)
    press('Escape')
    expect(search).to_be_visible()

    # Failed operations and cancelled scans cannot leave a valid confirmation around.
    page.evaluate('qa.deleteFails=true')
    search.fill('/DEDUP ')
    press('Enter')
    confirm.click()
    expect(dialog).to_contain_text('写入失败')
    expect(review).to_be_focused()
    expect(confirm).to_have_count(0)
    press('Escape')
    expect(dialog).to_have_count(0)
    page.evaluate('qa.scanFails=true')
    search.fill('/ded')
    page.locator('.palette-row').filter(has_text='/dedup').click()
    expect(dialog).to_contain_text('无法检查')
    expect(confirm).to_have_count(0)
    page.evaluate('qa.scanFails=false;qa.holdReview=true')
    dialog.get_by_role('button', name='重新预览').click()
    page.wait_for_function('!!qa.finishReview')
    expect(review).to_be_focused()
    page.evaluate('qa.emit("window-hidden")')
    expect(dialog).to_have_count(0)
    page.evaluate('qa.finishReview({groups:[],deleteCount:0});qa.emit("window-shown",false)')
    expect(search).to_be_visible()
    expect(dialog).to_have_count(0)
    assert page.evaluate('qa.calls.some(c=>c.cmd==="cancel_history_read" && c.args.request.startsWith("dedup-"))')
    assert confirmations() == ['review','new','new']
    assert not page.evaluate('qa.calls.some(c=>["paste_clip","clean_clips","delete_clip"].includes(c.cmd))')


def check_scroll_work(page):
    # Count only card height reads and localized dates during controlled
    # scrolling. Playwright geometry assertions run outside this interval.
    first, repeat, resized = page.evaluate("""async () => {
        const list = document.querySelector('.list');
        const rect = Element.prototype.getBoundingClientRect;
        const format = Date.prototype.toLocaleString;
        let reads = [], formats = 0;
        Element.prototype.getBoundingClientRect = function() {
            if (this.classList.contains('text-card')) reads.push(this.dataset.id);
            return rect.call(this);
        };
        Date.prototype.toLocaleString = function(...args) {
            if (args[0] === 'zh-CN') formats++;
            return format.apply(this, args);
        };
        const settle = () => new Promise(resolve =>
            requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
        const scroll = async top => { list.scrollTop = top; await settle(); };
        try {
            // Initial measurements shift the scroll anchor. Re-apply the
            // destination once with the actual heights before comparing.
            await scroll(1200);
            await scroll(1200);
            const first = [reads, formats];
            reads = []; formats = 0;
            for (const [material,theme,opacity] of [
                ['mist','light',88], ['mist','light',82], ['mist','dark',82],
                ['pure','dark',82], ['classic','light',88]
            ]) {
                Object.assign(qa, {material,theme,opacity});
                await qa.emit('settings-changed');
                await settle();
                const root = document.documentElement;
                if (root.dataset.material !== material || root.dataset.theme !== theme ||
                    root.style.getPropertyValue('--panel-alpha') !== opacity + '%') {
                    throw new Error('Appearance change did not take effect');
                }
                await scroll(0);
                await scroll(1200);
            }
            await scroll(0);
            const repeat = [reads, formats];
            reads = [];
            list.style.width = '90%';
            await settle();
            return [first, repeat, reads];
        } finally {
            list.style.width = '';
            Element.prototype.getBoundingClientRect = rect;
            Date.prototype.toLocaleString = format;
        }
    }""")
    ids, formatted = first
    assert ids and len(ids) == len(set(ids)) and formatted == len(ids), first
    assert repeat == [[], 0], repeat
    assert resized, 'Width changes must remeasure even known cards'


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
    search = page.get_by_role('combobox', name='搜索内容或备注')
    rows = page.locator('.item')
    press = page.keyboard.press

    expect(page.get_by_role('button', name='暂停记录')).to_have_attribute('aria-haspopup', 'menu')
    expect(page.get_by_role('button', name='固定窗口')).to_have_attribute('aria-pressed', 'false')
    expect(page.get_by_role('button', name='隐藏窗口')).to_be_visible()
    expect(page.locator('nav.tabs button[aria-label="剪贴板"]')).to_have_attribute('aria-current', 'page')
    expect(page.locator('nav.tabs button[aria-label="收藏"]')).not_to_have_attribute('aria-current', 'page')
    rows.first.hover()
    expect(rows.first.get_by_role('button', name='查看全文 / 编辑 (Space)')).to_be_visible()

    def cycle_scope(back=False):
        # Tab in the search area now follows its native controls. Focus a tab
        # before invoking the app's scope shortcut so this check stays isolated
        # from the search-control focus chain.
        page.locator('nav.tabs button[aria-label="剪贴板"]').focus()
        press('Shift+Tab' if back else 'Tab')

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
    search.focus()
    pause = page.get_by_role('button', name='暂停记录')
    menu = page.get_by_role('menu', name='暂停记录')
    choices = menu.get_by_role('menuitem')
    for name in ('隐藏窗口', '设置', '固定窗口', '暂停记录'):
        press('Shift+Tab')
        expect(page.get_by_role('button', name=name)).to_be_focused()
    press('Enter')
    expect(choices.first).to_be_focused()
    expect(pause).to_have_attribute('aria-controls', menu.get_attribute('id'))
    for key, choice in [('ArrowUp', choices.last), ('ArrowDown', choices.first),
                        ('End', choices.last), ('Home', choices.first), ('ArrowDown', choices.nth(1))]:
        press(key)
        expect(choice).to_be_focused()
        expect(choice).to_be_in_viewport(ratio=1)
    for key in ('Control+Enter', 'Shift+Space', 'Delete', 'Control+1'):
        press(key)
        expect(choices.nth(1)).to_be_focused()
    press('Escape')
    expect(search).to_be_focused()
    expect(pause).to_have_attribute('aria-expanded', 'false')
    pause.press('Space')
    expect(choices.first).to_be_focused()
    press('Tab')
    expect(menu).to_have_count(0)
    expect(search).to_be_focused()
    assert not page.evaluate('qa.calls.some(c=>["set_capture_pause","delete_clip","paste_clip"].includes(c.cmd))')
    pause.press('Enter')
    press('ArrowDown')
    press('Enter')
    expect(menu).to_have_count(0)
    expect(search).to_be_focused()
    page.evaluate('qa.emit("capture-paused-changed", -1)')
    page.get_by_role('button', name='调整暂停时间').press('Enter')
    expect(menu.get_by_role('menuitem', name='恢复记录')).to_be_focused()
    page.evaluate('qa.emit("capture-paused-changed", 0)')
    expect(menu.get_by_role('menuitem', name='忽略下一次复制')).to_be_focused()
    press('ArrowDown')
    page.evaluate('qa.emit("capture-paused-changed", -1)')
    expect(menu.get_by_role('menuitem', name='暂停 5 分钟')).to_be_focused()
    press('Escape')
    page.locator('.pause-banner').focus()
    page.evaluate('qa.emit("capture-paused-changed", 0)')
    expect(search).to_be_focused()
    pause.click()
    rows.first.click(position={'x': 12, 'y': 12})
    expect(menu).to_have_count(0)
    expect(search).to_be_focused()
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="set_capture_pause").map(c=>c.args.minutes)') == [5]
    press('Shift+Tab')
    expect(page.get_by_role('button', name='隐藏窗口')).to_be_focused()
    press('Enter')
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="hide_window").length') == 1
    assert not pastes()
    clear = page.get_by_role('button', name='清除搜索')
    for action in ('click', 'Enter', 'Space', 'Escape'):
        search.fill('收据')
        if action == 'click':
            clear.click()
        else:
            press('Tab')
            expect(clear).to_be_focused()
            press(action)
        expect(search).to_have_value('')
        expect(search).to_be_focused()
        page.keyboard.insert_text('发票')
        expect(search).to_have_value('发票')
    assert not pastes()
    search.fill('长列表')
    expect(rows.first).to_contain_text('记录-1001')
    expect(page.get_by_role('button', name='清除搜索')).to_be_visible()
    check_scroll_work(page)
    for _ in range(12):
        press('ArrowDown')
    selected = page.locator('.item.selected')
    expect(selected).to_have_attribute('data-id', '1013')
    history = page.locator('.list')
    top = history.evaluate('el=>el.scrollTop')
    assert top > 0
    search.evaluate('el=>{qa.input=el;qa.calls=[]}')
    geometry = selected.bounding_box()
    for material, opacity in [('mist', 82), ('mist', 100), ('pure', 82), ('classic', 82)]:
        page.evaluate('v=>{[qa.material,qa.opacity]=v;return qa.emit("settings-changed")}', [material, opacity])
        expect(page.locator('html')).to_have_attribute('data-material', material)
        if material == 'mist':
            color = 'rgba(246, 248, 252, 0.82)' if opacity == 82 else 'rgb(246, 248, 252)'
            expect(page.locator('.shell')).to_have_css('background-color', color)
        if material == 'pure':
            expect(page.locator('.search')).to_have_css('border-radius', '999px')
            expect(page.locator('.shell')).to_have_css('background-color', 'rgb(242, 242, 247)')
        assert selected.bounding_box() == geometry
        expect(search).to_have_value('长列表')
        assert search.evaluate('el=>el===qa.input && el===document.activeElement')
        assert history.evaluate('el=>el.scrollTop') == top
        expect(selected).to_have_attribute('data-id', '1013')
        assert not page.evaluate('qa.calls.some(c=>c.cmd==="list_clips")')
    history.evaluate('el=>el.scrollTop=0')
    for base in (1000, 2000, 3000):
        if base == 2000:
            page.locator('nav.tabs button[aria-label="收藏"]').click()
            expect(page.locator('nav.tabs button[aria-label="收藏"]')).to_have_attribute('aria-current', 'page')
        elif base == 3000:
            page.locator('nav.tabs button[aria-label="选择分组"]').click()
            page.get_by_role('button', name='打开分组 工作', exact=True).click()
            expect(page.locator('nav.tabs button[aria-label="选择分组"]')).to_have_attribute('aria-current', 'page')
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
    cycle_scope()
    expect(empty).to_contain_text('还没有收藏')
    button('查看全部记录').click()
    expect(rows.first).to_be_visible()
    cycle_scope(back=True)
    expect(empty).to_contain_text('这个分组是空的')
    search.fill('等一下')
    page.wait_for_function('!!qa.resume')
    expect(empty).to_contain_text('正在查找')
    expect(empty.locator('button')).to_have_count(0)
    page.evaluate('qa.resume()')
    expect(empty).to_contain_text('当前分组没有匹配')
    button('清空搜索').press('Enter')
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
    page.evaluate('qa.readError="读取失败 "+"x".repeat(1200)+".db"')
    failed_query = '/fav /pin /14d /app:edge /large /note 暂时失败'
    search.fill(failed_query)
    error = empty.get_by_role('status').locator('p')
    expect(error).to_contain_text('.db')
    assert error.evaluate('el=>el.scrollHeight>el.clientHeight && el.clientHeight>40 && el.scrollWidth===el.clientWidth')
    expect(button('重试读取')).to_be_in_viewport(ratio=1)
    assert history.evaluate('el=>el.scrollHeight===el.clientHeight')
    page.locator('.filter-chip-remove').last.focus()
    press('Tab')
    expect(error).to_be_focused()
    press('PageDown')
    page.wait_for_function('document.activeElement.scrollTop > 0')
    press('Tab')
    expect(button('重试读取')).to_be_focused()
    press('Shift+Tab')
    expect(error).to_be_focused()
    press('Tab')
    expect(button('重试读取')).to_be_focused()
    page.evaluate('qa.fixed=true')
    press('Enter')
    expect(search).to_have_value(failed_query)
    expect(rows.first).to_be_visible()
    expect(search).to_be_focused()
    page.evaluate('qa.empty=true')
    search.fill('')
    expect(empty).to_contain_text('还没有记录')
    page.evaluate('qa.emit("capture-paused-changed", -1)')
    expect(empty).to_contain_text('记录已暂停')
    page.evaluate('qa.emit("capture-paused-changed", 0)')
    cycle_scope()
    search.fill('/img clean')
    expect(empty).to_contain_text('受保护')
    expect(empty.locator('button')).to_have_count(0)
    press('Control+Enter')
    assert not page.evaluate('qa.calls.some(c=>c.cmd==="clean_clips")')
    assert pastes() == []
    # Never turn a reviewed clean preview or an ordinary word into a new cleanup.
    trigger = button('快速筛选')
    panel = page.get_by_role('dialog', name='快速筛选')
    shortcut = 'Control+Shift+f'

    def option(name):
        return panel.get_by_role('button', name=name, exact=True)

    def check_closed(value):
        expect(panel).to_have_count(0)
        expect(trigger).to_have_attribute('aria-expanded', 'false')
        expect(search).to_be_focused()
        expect(search).to_have_value(value)

    expect(trigger).to_be_disabled()
    press(shortcut)
    check_closed('/img clean')
    press('Escape')
    expect(search).to_have_value('/img')
    button('剪贴板').click()
    search.fill('/ocr clean')
    expect(page.locator('.clean-confirm')).to_be_enabled()
    page.locator('.clean-confirm').press('Enter')
    assert not page.evaluate('qa.calls.some(c=>c.cmd==="clean_clips")')
    search.focus()
    expect(trigger).to_be_disabled()
    press(shortcut)
    check_closed('/ocr clean')
    press('Escape')
    expect(search).to_have_value('/ocr')
    assert not page.evaluate('qa.calls.some(c=>c.cmd==="clean_clips")')
    page.evaluate('qa.calls=[]; qa.hold=false; qa.empty=false')
    for literal in ('clean', ' /CLEAN', '发票  /Clean ', '发票　clean', '/clean /fav 票',
                    '/freq clean', '/old /CLEAN 票', '/large 发票 /clean', '票\u0085clean'):
        search.fill(literal)
        expect(trigger).to_be_disabled()
        press(shortcut)
        check_closed(literal)
        expect(page.locator('.clean-banner')).to_have_count(0)
    for literal in ('//img -草稿', '//clean', '//ocr clean', '"clean"', 'clean.png', '票 -clean', '/api/v1'):
        search.fill(literal)
        trigger.click()
        option('图片').click()
        check_closed('/img ' + literal)
        expect(page.locator('.filter-chip')).to_have_count(1)
        trigger.click()
        expect(option('图片')).to_have_attribute('aria-pressed', 'true')
        option('图片').click()
        check_closed(literal)
    assert not page.evaluate('qa.calls.some(c=>c.cmd.includes("clean_clips"))')

    # Keep the original spelling, whitespace, quoted terms, exclusions, scope and sort.
    phrase = '/STAR  /app:Edge /size>1kb /14d /large "车 票" -退票 =编号'
    search.fill(phrase)
    cycle_scope(back=True)
    expect(empty).to_contain_text('当前分组没有匹配')
    search.evaluate('el=>el.setSelectionRange(4,7)')
    backgrounds = set()
    for theme in ('light', 'dark'):
        page.evaluate('t=>{qa.theme=t;qa.emit("settings-changed")}', theme)
        expect(page.locator('html')).to_have_attribute('data-theme', theme)
        press(shortcut)
        expect(trigger).to_have_attribute('aria-expanded', 'true')
        expect(option('图片')).to_be_focused()
        expect(option('收藏')).to_have_attribute('aria-pressed', 'true')
        backgrounds.add(panel.evaluate('el=>getComputedStyle(el).backgroundColor'))
        assert panel.evaluate('''el=>[el,...el.querySelectorAll("button")].every(node=>{
          const r=node.getBoundingClientRect();
          return r.left>=0 && r.top>=0 && r.right<=innerWidth && r.bottom<=innerHeight &&
            node.scrollWidth<=node.clientWidth && node.scrollHeight<=node.clientHeight;
        })''')
        assert search.evaluate('el=>el.clientWidth >= 100')
        press('ArrowRight')
        expect(option('图片文字')).to_be_focused()
        press('ArrowUp')
        expect(option('未分组')).to_be_focused()
        press('ArrowDown')
        expect(option('图片文字')).to_be_focused()
        press('ArrowDown')
        expect(option('备注')).to_be_focused()
        press('Shift+Tab')
        expect(option('文本')).to_be_focused()
        press('End')
        press('Tab')
        expect(option('图片')).to_be_focused()
        press('Escape' if theme == 'light' else shortcut)
        check_closed(phrase)
        assert search.evaluate('el=>[el.selectionStart,el.selectionEnd]') == [4,7]
    assert len(backgrounds) == 2
    page.evaluate('qa.calls=[]')
    press(shortcut)
    press('ArrowRight')
    press('Control+Enter')
    press('Control+1')
    press('Delete')
    expect(option('图片文字')).to_be_focused()
    press('Enter')
    check_closed('/ocr ' + phrase)
    expect(empty).to_contain_text('当前分组没有匹配')
    assert page.evaluate('''qa.calls.filter(c=>c.cmd==="list_clips").map(c=>
        [c.args.scope,c.args.groupId,c.args.query,c.args.offset])''') == [['group',9,'/ocr '+phrase,0]]

    trigger.click()
    for name in ('文本','链接','文本模板','备注'):
        expect(option(name)).to_be_disabled()
    option('备注').focus()
    press('Enter')
    expect(panel).to_contain_text('与 /ocr 冲突')
    expect(search).to_have_value('/ocr ' + phrase)
    option('图片').click()
    check_closed('/img /ocr ' + phrase)
    trigger.click()
    option('图片文字').click()
    check_closed('/img ' + phrase)
    trigger.click()
    option('备注').click()
    check_closed('/note /img ' + phrase)
    trigger.click()
    expect(option('图片文字')).to_be_disabled()
    option('收藏').click()
    check_closed('/note /img ' + phrase.split('  ',1)[1])
    for prefix in ('/txt', '/url', '/hex', '/template', '/json'):
        search.fill(prefix + ' 词')
        trigger.click()
        expect(option('图片')).to_be_disabled()
        expect(option('图片文字')).to_be_disabled()
        expect(option('文本')).to_be_focused()
        press('Escape')
        check_closed(prefix + ' 词')
    search.fill('/IMAGE /pin /img //img  -旧')
    press(shortcut)
    press('Space')
    check_closed('/pin //img  -旧')

    button('剪贴板').click()
    search.fill('/unf')
    press('Tab')
    check_closed('/unfav ')
    page.keyboard.insert_text('/gro')
    press('Enter')
    check_closed('/unfav /grouped ')
    page.keyboard.insert_text('长列表')
    expect(page.locator('.filter-chip')).to_have_text(['未收藏', '已分组'])
    expect(page.locator('.search-count')).to_have_text('80+ 条')
    deep(4000)
    expect(page.locator('.search-count')).to_have_text('1210 条')
    trigger.click()
    expect(option('收藏')).to_be_disabled()
    expect(option('未分组')).to_be_disabled()
    option('已分组').click()
    check_closed('/unfav 长列表')
    expect(page.locator('.search-count')).to_have_text('9 条')
    trigger.click()
    option('未分组').click()
    check_closed('/ungrouped /unfav 长列表')
    trigger.click()
    expect(option('已分组')).to_be_disabled()
    press('Escape')
    search.fill('/STAR /favorite /ungroup //unfav')
    trigger.click()
    expect(option('未收藏')).to_be_disabled()
    expect(option('未分组')).to_have_attribute('aria-pressed', 'true')
    option('收藏').click()
    check_closed('/ungroup //unfav')
    expect(page.locator('.filter-chip')).to_have_text(['未分组'])
    button('清除搜索').click()
    check_closed('')
    expect(page.locator('.filter-chip')).to_have_count(0)
    assert not page.evaluate('qa.calls.some(c=>["toggle_favorite","move_clip","batch_update","clean_clips","paste_clip"].includes(c.cmd))')

    # The menu must not compete with slash/tag completion or perform a row action.
    search.fill('/img /fav 票')
    expect(page.locator('.item.selected')).to_be_visible()
    trigger.focus()
    press('Tab')
    expect(button('移除 /img')).to_be_focused()
    press('Tab')
    expect(button('移除 /fav')).to_be_focused()
    press('Shift+Tab')
    expect(button('移除 /img')).to_be_focused()
    press('Enter')
    check_closed('/fav 票')
    expect(page.locator('.item.selected')).to_be_visible()
    trigger.focus()
    press('Tab')
    expect(button('移除 /fav')).to_be_focused()
    press('Space')
    check_closed('票')
    expect(page.locator('.preview-panel')).to_have_count(0)
    assert not pastes()

    # Removing the only chip should trigger just the empty query's own reload.
    search.fill('/img ')
    expect(rows.first).to_be_visible()
    page.evaluate('qa.calls=[]')
    button('移除 /img').press('Enter')
    check_closed('')
    expect(rows.first).to_be_visible()
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="list_clips").map(c=>c.args.query)') == ['']

    # Wrapped filters leave less room for suggestions in the minimum-size panel.
    for suffix, name in [('/', '搜索指令'), ('#标签', '标签建议')]:
        search.fill('/fav /pin /14d /app:edge /large /note ' + suffix)
        suggestions = page.get_by_role('listbox', name=name)
        expect(suggestions).to_be_in_viewport(ratio=1)
        expect(search).to_have_attribute('aria-expanded', 'true')
        expect(search).to_have_attribute('aria-controls', suggestions.get_attribute('id'))
        options = suggestions.get_by_role('option')
        for key, target in [('ArrowUp', options.last), ('ArrowDown', options.first)]:
            press(key)
            expect(target).to_have_attribute('aria-selected', 'true')
            expect(search).to_have_attribute('aria-activedescendant', target.get_attribute('id'))
            expect(target).to_be_in_viewport(ratio=1)
            expect(page.locator('.topbar')).to_be_in_viewport(ratio=1)
            expect(search).to_be_focused()
    search.fill('/oc')
    expect(trigger).to_be_disabled()
    press(shortcut)
    expect(page.get_by_role('listbox', name='搜索指令')).to_be_visible()
    press('Tab')
    expect(search).to_have_value('/ocr ')
    expect(search).to_have_attribute('aria-expanded', 'false')
    assert search.get_attribute('aria-controls') is None
    assert search.get_attribute('aria-activedescendant') is None
    expect(rows.first).to_be_visible()
    search.fill('#项')
    tags = page.get_by_role('listbox', name='标签建议')
    expect(tags).to_be_visible()
    press(shortcut)
    expect(tags).to_have_count(0)
    option('备注').click()
    check_closed('/note #项')
    expect(tags).to_be_visible()
    press('Enter')
    check_closed('/note #项目 ')
    long_tag = '#' + '超长标题' * 15
    search.fill('#超')
    expect(tags.get_by_role('option', name=long_tag, exact=True)).to_have_attribute('title', long_tag)
    assert tags.evaluate('el => el.scrollWidth === el.clientWidth')
    press('Enter')
    check_closed(long_tag + ' ')
    search.fill('票')
    expect(rows.first).to_be_visible()
    trigger.focus()
    press('Enter')
    expect(option('图片')).to_be_focused()
    trigger.click()
    check_closed('票')
    press(shortcut)
    page.keyboard.down('Enter')
    expect(rows.first).to_be_visible()
    page.keyboard.down('Enter')
    page.keyboard.up('Enter')
    check_closed('/img 票')
    assert not pastes()
    press(shortcut)
    page.keyboard.down('Escape')
    page.keyboard.down('Escape')
    page.keyboard.up('Escape')
    check_closed('/img 票')
    trigger.click()
    page.locator('.search-count').click()
    check_closed('/img 票')
    search.fill('票')
    expect(rows.first).to_be_visible()
    press(shortcut)
    press('Control+f')
    check_closed('票')
    assert search.evaluate('el=>[el.selectionStart,el.selectionEnd]') == [0,1]
    trigger.click()
    # The bottom card extends below the popover in the minimum-size panel.
    page.mouse.click(80, 345)
    check_closed('票')
    assert not page.evaluate('qa.calls.some(c=>["paste_clip","copy_clip","delete_clip","clean_clips"].includes(c.cmd))')
    rows.first.click(modifiers=['Control'])
    expect(trigger).to_be_disabled()
    press(shortcut)
    expect(panel).to_have_count(0)
    press('Escape')
    search.fill('')

    # Both WebView IME event conventions, plus an actual Chromium composition.
    for flags in ({'isComposing': True}, {'keyCode': 229}):
        assert search.evaluate('''(el,flags)=>el.dispatchEvent(new KeyboardEvent('keydown',
          {key:'F',ctrlKey:true,shiftKey:true,bubbles:true,cancelable:true,...flags}))''', flags)
        check_closed('')
    session = page.context.new_cdp_session(page)
    session.send('Input.imeSetComposition', {'text':'piao','selectionStart':4,'selectionEnd':4})
    expect(trigger).to_be_disabled()
    # Send a real pointer click despite the disabled state. Losing focus on
    # pointerdown would commit the unfinished syllable and re-enable the click.
    trigger.click(force=True)
    press(shortcut)
    check_closed('piao')
    session.send('Input.insertText', {'text':'票'})
    session.detach()
    expect(trigger).to_be_enabled()
    press(shortcut)
    press('Enter')
    check_closed('/img 票')
    press(shortcut)
    page.evaluate('qa.emit("window-hidden")')
    expect(panel).to_have_count(0)
    expect(trigger).to_have_count(0)
    page.evaluate('qa.emit("window-shown",true)')
    expect(trigger).to_be_disabled()
    press(shortcut)
    expect(panel).to_have_count(0)
    page.evaluate('qa.emit("window-shown",false)')
    check_closed('')
    trigger.click()
    option('图片文字').click()
    check_closed('/ocr ')
    page.keyboard.insert_text('发票')
    check_closed('/ocr 发票')
    assert not page.evaluate('qa.calls.some(c=>c.cmd.includes("clean_clips"))')
    page.set_viewport_size({'width':340,'height':380})
    check_duplicates(page, search, button)
    assert not errors, errors
    print('PASS: scoped shortcuts, empty states, retry, quick filters, focus, themes, IME, cleanup and duplicate review safety')
    browser.close()
