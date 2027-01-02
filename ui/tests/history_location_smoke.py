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
    if (query === '/img ') {
      const images = Array.from({length:limit}, (_, i) => ({
        ...historyRows[1], id:99991 - 10 * (offset+i), kind:'image', preview:'', source:'图片.png'
      }));
      if (offset === 640) return new Promise(resolve => { qa.finishPage = () => resolve(images); });
      return images;
    }
    if (query === '持续刷新') return new Promise(resolve => {
      qa.wake ??= [];
      const index = qa.snapshots = (qa.snapshots || 0) + 1;
      qa.wake.push(() => resolve([{...qa.historyRows[0], preview:'快照-' + index}]));
    });
    if (query === '大量') {
      const rows = (qa.matches ?? qa.historyRows).slice(offset, offset + limit);
      if (limit === 1000 && offset === qa.holdOffset) {
        qa.holdOffset = null;
        qa.heldRequest = args.request;
        return new Promise(resolve => { qa.release = () => resolve(rows); });
      }
      return rows;
    }
    if (query === '延迟') return new Promise(resolve => { qa.finish = () => resolve([qa.historyRows[500]]); });
    if (query === '失败') throw '无法读取';
    const rows = query === '早期' ? qa.historyRows.filter(c => [5200,5101].includes(c.id))
      : query === '末尾' ? [qa.historyRows.at(-1)] : query === '开头' ? [qa.historyRows[0]]
      : scope === 'group' ? [qa.historyRows[320]]
      : scope === 'fav' || query ? [qa.historyRows[160]] : qa.historyRows;
    return rows.slice(offset, offset + limit);
  }
  if (cmd === 'locate_clip') {
    const index = qa.historyRows.findIndex(c => c.id === args.id);
    if (qa.missing || index < 0) return null;
    const offset = Math.max(0, index - Math.floor(args.limit / 2));
    const result = {offset, rows:qa.historyRows.slice(offset, offset + args.limit)};
    if (qa.hold) return new Promise(resolve => { qa.resume = () => resolve(result); });
    return result;
  }
  return false;
}, {shouldMockEvents:true});
'''


def check_neighbor_reads(page, search, rows):
    """A cancelled read can still resolve. Count every list call with its old request ID."""
    chosen = page.locator('.item.selected')
    unexpected = []
    page.mouse.move(1, 1)
    for action, offset in [('hide', 0), ('reopen', 0), ('search', 0), ('search', 920), ('resume', 0)]:
        search.fill('大量')
        expect(chosen).to_have_attribute('data-id', '7000')
        page.keyboard.press('Control+j')
        expect(page.locator('.item.located')).to_have_attribute('data-id', '7000')
        # The original match is now outside both the first page and the first
        # 1000-row neighborhood. Also cover a miss in the second one.
        page.evaluate("""offset => {
            qa.matches = Array.from({length:offset === 920 ? 2005 : 1005}, (_, i) => ({
                ...qa.historyRows[0], id:10000+i, preview:'新增-' + i
            })).concat(qa.historyRows);
            qa.holdOffset = offset;
            qa.release = null;
            qa.calls = [];
        }""", offset)
        page.keyboard.press('Alt+ArrowLeft')
        page.wait_for_function('!!qa.release')
        if action in ('hide', 'reopen'):
            page.evaluate('qa.emit("window-hidden")')
            expect(rows).to_have_count(0)
            if action == 'reopen':
                # A new list and keyboard target already exist when the old IPC resolves.
                page.evaluate('qa.emit("window-shown")')
                expect(chosen).to_have_attribute('data-id', '7000')
                page.keyboard.press('ArrowDown')
                expect(chosen).to_have_attribute('data-id', '6999')
        elif action == 'search':
            search.fill('早期')
            expect(rows).to_have_count(2)
            page.keyboard.press('ArrowDown')
            expect(chosen).to_have_attribute('data-id', '5101')

        # Drain the resolved IPC, Vue patch and any synchronous follow-up calls.
        page.evaluate("""() => {
            qa.release();
            return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        }""")
        if action == 'hide':
            expect(rows).to_have_count(0)
            page.evaluate('qa.emit("window-shown")')
            expect(chosen).to_have_attribute('data-id', '7000')
            page.keyboard.press('ArrowDown')
        expected = {'hide': ('', 6999), 'reopen': ('', 6999),
                    'search': ('早期', 5101), 'resume': ('大量', 7000)}
        query, target = expected[action]
        expect(search).to_have_value(query)
        expect(search).to_be_focused()
        expect(chosen).to_have_attribute('data-id', str(target))
        page.keyboard.press('Enter')
        assert page.evaluate('qa.calls.filter(c=>c.cmd==="paste_clip").map(c=>c.args.id)') == [target]
        reads, cancels = page.evaluate("""() => {
            const calls = qa.calls.filter(c => c.args.request === qa.heldRequest);
            return [calls.filter(c => c.cmd==='list_clips').map(({args:a}) => [a.query,a.offset,a.limit]),
                    calls.filter(c => c.cmd==='cancel_history_read').length];
        }""")
        expected_reads = [['大量', 0, 81], ['大量', 0, 1000]]
        if action == 'resume' or offset == 920:
            expected_reads.append(['大量', 920, 1000])
        assert cancels == int(action != 'resume')
        # Run all five cases on the old build too, including the uncancelled control.
        print(f'Neighbor reads {action} at {offset}: {len(reads)}')
        if reads != expected_reads:
            unexpected.append((action, offset, reads))
        page.evaluate('qa.matches = null; qa.release = null')
        if query:
            search.fill('')
        expect(rows.first).to_have_attribute('data-id', '7000')
    page.evaluate('qa.calls=[]')
    assert not unexpected, unexpected


def check_cancelled_image_page(page, search, history):
    """A delayed eighth page must not append to a replacement query."""
    page.mouse.move(1, 1)
    page.evaluate('qa.calls=[]')
    search.fill('/img ')
    for count in range(80, 641, 80):
        expect(page.locator('.search-count')).to_have_text(f'{count}+ 条')
        history.evaluate('list => list.scrollTop = list.scrollHeight')
    page.wait_for_function('!!qa.finishPage')
    search.fill('早期')
    rows = page.locator('.item')
    expect(rows).to_have_count(2)
    *pages, cancel, replacement = page.evaluate(
        'qa.calls.filter(c => ["list_clips", "cancel_history_read"].includes(c.cmd))')
    assert all(c['cmd'] == 'list_clips' and c['args']['query'] == '/img ' for c in pages)
    assert [(c['args']['offset'], c['args']['limit']) for c in pages] == [(i, 81) for i in range(0, 641, 80)]
    assert cancel['cmd'] == 'cancel_history_read' and cancel['args']['request'] == pages[-1]['args']['request']
    assert replacement['cmd'] == 'list_clips' and replacement['args']['query'] == '早期'
    assert len({c['args']['request'] for c in [*pages, replacement]}) == len(pages) + 1
    page.keyboard.press('ArrowDown')
    expect(page.locator('.item.selected')).to_have_attribute('data-id', '5101')
    page.evaluate('''() => {
        qa.finishPage();
        return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }''')
    assert rows.evaluate_all('items => items.map(el => el.dataset.id)') == ['5200', '5101']
    expect(search).to_have_value('早期')
    expect(page.locator('.search-count')).to_have_text('2 条')
    expect(page.locator('.item.selected')).to_have_attribute('data-id', '5101')
    expect(search).to_be_focused()
    search.fill('')
    expect(page.locator('.item').first).to_have_attribute('data-id', '7000')
    page.evaluate('qa.calls=[]')


def check_hint_and_reflow(page, search, rows):
    # Reuse the same row instance and ID, but change the date, note and index.
    # A cached full title would retain the original shortcut and private note.
    page.evaluate("""() => {
        qa.originalRows = qa.historyRows;
        qa.historyRows = qa.historyRows.map((r,i) => i ? r : {
            ...r, updatedAt: Date.UTC(2024,1,29,1,2,3), note:'旧备注', preview:'大量'
        });
        return qa.emit('clips-changed');
    }""")
    card = page.locator('.item[data-id="7000"]')

    def expected_title(index, note):
        stamp = page.evaluate("i => new Date(qa.historyRows[i].updatedAt).toLocaleString('zh-CN')", index)
        return f'记录于 {stamp} · {note} · Ctrl+{index+1} 快速粘贴 · Space 预览 · F4 拆分 · F2 编辑 · Ctrl+点击多选 · Shift+点击连选'

    def next_gap():
        # The text itself can reflow even if the virtual list still uses its old height.
        return card.evaluate('el => el.nextElementSibling.getBoundingClientRect().top - el.getBoundingClientRect().bottom')

    expect(card).to_have_attribute('title', expected_title(0, '旧备注'))
    height = card.bounding_box()['height']
    page.evaluate(r"""() => {
        Object.assign(qa.historyRows[0], {updatedAt:0, note:'新备注', preview:'大量\n第二行'});
        qa.historyRows.unshift({...qa.historyRows[1],id:9001});
        return qa.emit('clips-changed');
    }""")
    expect(card).to_have_attribute('title', expected_title(1, '新备注'))
    assert card.bounding_box()['height'] > height
    assert abs(next_gap() - 6) < 1
    search.fill('大量')
    expect(card.locator('mark.hl')).to_have_text('大量')
    expect(card).to_have_attribute('title', expected_title(1, '新备注'))
    assert abs(next_gap() - 6) < 1
    page.evaluate('qa.historyRows=qa.originalRows')
    search.fill('')
    expect(rows.first).to_contain_text('记录-0')


def check_card_layout(page, history, rows):
    # Use real wrapping and line clamping. A fixed-size mock cannot detect
    # gaps, overlapping footers or a jump after rows above us are measured.
    def settle():
        history.evaluate('''() => new Promise(resolve =>
            requestAnimationFrame(() => requestAnimationFrame(resolve)))''')

    def geometry():
        settle()
        cards = history.evaluate('''list => [...list.querySelectorAll(".item")].map(el => {
            const card = el.getBoundingClientRect();
            const footer = el.querySelector(".item-footer").getBoundingClientRect();
            return {id: el.dataset.id, top: card.top - list.getBoundingClientRect().top,
                    height: card.height, footerInset: card.bottom - footer.bottom};
        })''')
        assert 1 <= len(cards) < 24
        for card in cards:
            assert card['footerInset'] >= 0, card
        for a, b in zip(cards, cards[1:]):
            assert abs(b['top'] - a['top'] - a['height'] - 6) < 1, (a, b)
        return cards

    def first_visible():
        return next(c for c in geometry() if c['top'] + c['height'] > 0)

    expect(rows.first).to_contain_text('记录-0')
    page.mouse.move(1, 1)
    page.set_viewport_size({'width': 340, 'height': 950})
    page.evaluate(r'''() => {
        qa.original = qa.historyRows;
        qa.historyRows = qa.original.map((row, i) => {
            const variations = [
                {preview:'单行'}, {preview:'第一行\n第二行'},
                {preview:'x'.repeat(500), truncated:true},
                {preview:'短句', note:'备注 #工作', template:true},
                {preview:'1234567890'.repeat(5)}, {preview:'#123456',color:'#123456'},
                {kind:'image',source:'示例.png',width:640,height:480,hasOcr:true},
                {preview:'敏感内容 · 按空格查看',masked:true},
                {preview:'一\n二\n三\n四\n五',note:'长文 #工作'}
            ];
            return {...row, ...variations[i % variations.length]};
        });
        return qa.emit('clips-changed');
    }''')
    expect(rows.first).to_contain_text('单行')
    for density, short, line, maximum in [('standard', 70, 21, 112),
                                           ('comfortable', 80, 24, 152),
                                           ('compact', 68, 0, 68)]:
        page.evaluate('d => {qa.density = d; return qa.emit("settings-changed")}', density)
        expect(page.locator('.shell')).to_have_class(f'shell {density}')
        heights = [c['height'] for c in geometry()]
        assert heights[:3] == [short, short + line, maximum], (density, heights)
        assert heights[3] == short + (20 if line else 0)
        assert heights[5:8] == [maximum, maximum, short]
        assert max(heights) <= maximum
        if line:
            page.set_viewport_size({'width': 750, 'height': 950})
            assert geometry()[4]['height'] == short < heights[4]
            page.set_viewport_size({'width': 340, 'height': 950})
            assert geometry()[4]['height'] == heights[4]

    page.evaluate('qa.density="comfortable"; qa.emit("settings-changed")')
    page.set_viewport_size({'width': 400, 'height': 600})
    settle()
    history.evaluate('el => el.scrollTop = 4821')
    anchor = first_visible()
    assert int(anchor['id']) < 6980
    page.set_viewport_size({'width': 750, 'height': 600})
    wide = first_visible()
    assert wide['id'] == anchor['id'] and wide['top'] == anchor['top'], (anchor, wide)
    page.evaluate('qa.emit("window-hidden")')
    expect(rows).to_have_count(0)
    page.evaluate('qa.emit("window-shown")')
    expect(rows.first).to_be_visible()
    assert first_visible() == wide
    for _ in range(16):
        page.keyboard.press('ArrowDown')
    chosen = page.locator('.item.selected')
    saved_id = chosen.get_attribute('data-id')
    saved_top = next(c['top'] for c in geometry() if c['id'] == saved_id)
    page.evaluate('qa.emit("window-hidden")')
    expect(rows).to_have_count(0)
    page.evaluate('qa.emit("window-shown")')
    expect(chosen).to_have_attribute('data-id', saved_id)
    new_top = next(c['top'] for c in geometry() if c['id'] == saved_id)
    assert abs(new_top - saved_top) <= 1, (saved_id, saved_top, new_top)
    page.keyboard.press('Enter')
    assert page.evaluate('qa.calls.filter(c => c.cmd === "paste_clip").at(-1).args.id') == int(saved_id)
    page.evaluate('qa.historyRows=qa.original; qa.density="standard"; qa.calls=[]; qa.emit("settings-changed")')
    # Read positions saved by fixed-height releases, even when the old
    # pixel inset is larger than the entire new single-line card.
    page.evaluate('qa.emit("window-hidden")')
    expect(rows).to_have_count(0)
    page.evaluate("""() => {
        localStorage.setItem('clipkeep.ui', JSON.stringify({scrollTop: 1510*118+108}));
        return qa.emit('window-shown');
    }""")
    expect(rows.first).to_be_visible()
    assert first_visible()['id'] == str(7000 - 1510)
    page.set_viewport_size({'width': 400, 'height': 600})
    page.get_by_role('button', name='回到列表顶部').click()
    assert page.evaluate('window.layoutErrors') == []


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CLIPKEEP_QA_BROWSER_EXE'))
    page = browser.new_page(viewport={'width': 400, 'height': 600}, user_agent='Windows NT 10.0')
    errors = []
    page.add_init_script("""window.layoutErrors = [];
        window.addEventListener('error', e => window.layoutErrors.push(e.message));""")
    page.on('pageerror', lambda error: errors.append(str(error)))

    def intercept(route):
        response = route.fetch()
        route.fulfill(response=response, body=MOCK + '\n' + response.text())

    page.route('**/src/main.ts*', intercept)
    page.goto('http://127.0.0.1:1420/')
    search = page.locator('.search input')
    rows = page.locator('.item')
    history = page.locator('.list')

    def check_position(text):
        expect(search).to_have_value('')
        target = page.locator('.item.located')
        expect(target).to_contain_text(text)
        target.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        above, below = target.evaluate('''el => {
            const card = el.getBoundingClientRect(), list = el.parentElement.getBoundingClientRect();
            return [card.top - list.top, list.bottom - card.bottom];
        }''')
        if text == '记录-0':
            assert abs(above) <= 1, (text, above)
        elif text == '记录-2499':
            assert abs(below) <= 1, (text, below)
        else:
            assert abs(above - below) <= 2, (text, above, below)
        assert rows.count() < 24

    check_neighbor_reads(page, search, rows)
    check_cancelled_image_page(page, search, history)
    check_hint_and_reflow(page, search, rows)
    check_card_layout(page, history, rows)
    expect(rows.first).to_contain_text('记录-0')
    search.fill('早期')
    expect(rows).to_have_count(2)
    rows.last.click(button='right')
    page.locator('.clip-menu').get_by_text('定位到历史记录').click()
    check_position('记录-1899')
    expect(history).to_contain_text('记录-1898')
    expect(history).to_contain_text('记录-1900')
    page.keyboard.press('ArrowDown')
    expect(page.locator('.item.selected')).to_contain_text('记录-1900')

    # Return to the chosen match by ID, not to its neighbor or a cached row.
    page.mouse.move(1, 1)
    go_back = page.get_by_role('button', name='返回搜索结果')
    go_back.press('Enter')
    expect(search).to_have_value('早期')
    expect(page.locator('.item.selected')).to_contain_text('记录-1899')
    expect(go_back).to_have_count(0)
    page.keyboard.press('Control+j')
    check_position('记录-1899')
    assert not page.evaluate('JSON.stringify(localStorage).includes("早期")')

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
    rows.first.get_by_role('button', name='定位到历史记录').press('Space')
    check_position('草图.png')
    expect(page.locator('.primary-tab.active')).to_have_text('剪贴板')
    expect(page.locator('.filter-chip')).to_have_count(0)
    expect(history).to_contain_text('记录-159')
    expect(history).to_contain_text('记录-161')
    page.set_viewport_size({'width':480, 'height':800})
    check_position('草图.png')

    page.keyboard.press('Alt+ArrowLeft')
    expect(search).to_have_value('/img 草图')
    expect(page.locator('.primary-tab.active')).to_have_text('收藏')
    expect(page.locator('.item.selected')).to_contain_text('草图.png')
    expect(page.locator('.filter-chip')).to_have_count(1)
    search.fill('/fav /ungrouped /img 草图')
    expect(page.locator('.search-count')).to_have_text('1 条')
    page.keyboard.press('Control+j')
    check_position('草图.png')
    go_back.click()
    expect(search).to_have_value('/fav /ungrouped /img 草图')
    expect(page.locator('.filter-chip')).to_have_text(['收藏', '未分组', '图片'])
    expect(page.locator('.search-count')).to_have_text('1 条')
    expect(page.locator('.item.selected')).to_contain_text('草图.png')
    search.fill('')
    page.get_by_role('button', name='选择分组').click()
    page.get_by_role('button', name='打开分组 测试分组').click()
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text('记录-320')
    page.keyboard.press('Control+j')
    check_position('记录-320')
    # A new entry arriving while we read must not displace the located card.
    page.evaluate('''() => {
        qa.historyRows.unshift({...qa.historyRows[0], id:9999, preview:'新记录'});
        return qa.emit("clips-changed");
    }''')
    check_position('记录-320')
    page.evaluate('qa.historyRows.shift()')
    go_back.click()
    expect(page.locator('.group-trigger.active')).to_contain_text('测试分组')
    expect(page.locator('.item.selected')).to_contain_text('记录-320')
    page.get_by_role('button', name='剪贴板', exact=True).click()

    for density, height, query, text in [('compact', 769, '开头', '记录-0'), ('comfortable', 380, '末尾', '记录-2499')]:
        page.set_viewport_size({'width':340, 'height':height})
        page.evaluate('d => {qa.density = d; return qa.emit("settings-changed")}', density)
        search.fill(query)
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text(text)
        page.keyboard.press('Control+j')
        check_position(text)
        first = query == '开头'
        for key in (['ArrowUp', 'PageUp'] if first else ['ArrowDown', 'PageDown']):
            page.keyboard.press(key)
            check_position(text)
        history.hover()
        page.mouse.wheel(0, -4000 if first else 4000)
        check_position(text)
        assert history.evaluate("el => getComputedStyle(el).overscrollBehaviorY") == 'none'
        page.mouse.move(1, 1)

    search.fill('早期')
    expect(rows).to_have_count(2)
    page.keyboard.press('Control+Space')
    page.locator('.preview-head').get_by_role('button', name='定位到历史记录').click()
    expect(page.locator('.preview-panel')).to_have_count(0)
    check_position('记录-1800')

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
    expect(rows.first).to_contain_text('记录-2499')
    assert page.evaluate('''() => {
        const request = qa.calls.filter(c=>c.cmd==="locate_clip").at(-1).args.request;
        return !!request && qa.calls.some(c=>c.cmd==="cancel_history_read" && c.args.request===request);
    }''')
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

    # Supersession cannot wait for an unresponsive worker. Ordinary captures
    # must allow the current snapshot to paint and queue only one more read.
    page.evaluate('qa.finish=null; qa.calls=[]')
    search.fill('延迟')
    page.wait_for_function('!!qa.finish')
    search.fill('持续刷新')
    page.wait_for_function('qa.snapshots===1')
    page.evaluate('''async () => {
        qa.finish();
        for(let i=0; i<12; i++) await qa.emit('clips-changed');
    }''')
    assert page.evaluate('qa.snapshots') == 1
    assert page.evaluate('''qa.calls.filter(c=>c.cmd==="cancel_history_read").map(c=>c.args.request)''') == [
        page.evaluate('qa.calls.find(c=>c.cmd==="list_clips" && c.args.query==="延迟").args.request')]
    page.evaluate('qa.wake.shift()()')
    expect(rows.first).to_contain_text('快照-1')
    page.wait_for_function('qa.snapshots===2')
    page.evaluate('qa.wake.shift()()')
    expect(rows.first).to_contain_text('快照-2')
    assert page.evaluate('qa.snapshots') == 2
    page.evaluate('qa.emit("clips-changed")')
    page.wait_for_function('qa.snapshots===3')
    page.evaluate('qa.emit("clips-changed", "privacy")')
    expect(rows).to_have_count(0)
    page.wait_for_function('qa.snapshots===4')
    page.evaluate('qa.wake.shift()();qa.wake.shift()()')
    expect(rows.first).to_contain_text('快照-4')

    # Unfiltered and filtered history slide past the old 1000-row boundary
    # both ways.
    search.fill('')
    expect(rows.first).to_contain_text('记录-0')
    def scroll_until(edge, expected):
        for _ in range(40):
            history.evaluate('el => el.scrollTop = ' + ('el.scrollHeight' if edge == 'bottom' else '0'))
            page.wait_for_timeout(60)
            row = rows.last if edge == 'bottom' else rows.first
            if row.count() and expected in row.inner_text():
                break
            assert rows.count() < 24
        expect(row).to_contain_text(expected)
        gap = row.evaluate('''(el,edge) => {
            const list = el.parentElement.getBoundingClientRect();
            return el.getBoundingClientRect()[edge] - list[edge];
        }''', edge)
        assert abs(gap) <= 1, (edge, expected, gap)
    scroll_until('bottom', '记录-2499')
    scroll_until('top', '记录-0')
    search.fill('大量')
    expect(rows.first).to_contain_text('记录-0')
    page.keyboard.press('Control+j')
    check_position('记录-0')
    # Enough matching captures to move the old first hit past the first page.
    page.evaluate('''qa.historyRows.unshift(...Array.from({length:87}, (_, i) => ({
        ...qa.historyRows[0], id:9000+i, preview:'新增-' + i
    })))''')
    go_back.click()
    expect(page.locator('.item.selected')).to_contain_text('记录-0')
    page.evaluate('qa.historyRows.splice(0,87);qa.emit("clips-changed")')
    if page.get_by_role('button', name='回到列表顶部').count():
        page.get_by_role('button', name='回到列表顶部').click()
    expect(rows.first).to_contain_text('记录-0')
    scroll_until('bottom', '记录-2499')
    rows.last.hover()
    page.keyboard.press('Control+j')
    check_position('记录-2499')
    go_back.click()
    expect(search).to_have_value('大量')
    expect(page.locator('.item.selected')).to_contain_text('记录-2499')
    page.mouse.move(1,1)
    # If the match went away while browsing, do not act on another card.
    search.fill('早期')
    expect(rows).to_have_count(2)
    page.keyboard.press('ArrowDown')
    page.keyboard.press('Control+j')
    check_position('记录-1899')
    page.evaluate('qa.removed=qa.historyRows.splice(1899,1)[0];qa.calls=[]')
    go_back.click()
    expect(page.get_by_role('status')).to_contain_text('重新选择')
    expect(page.locator('.item.selected')).to_have_count(0)
    page.keyboard.press('Enter')
    assert not page.evaluate('qa.calls.some(c=>c.cmd==="paste_clip")')
    page.evaluate('qa.historyRows.splice(1899,0,qa.removed)')
    search.fill('')
    expect(rows.first).to_contain_text('记录-0')

    # Search results use the same bounded sliding window as ordinary history.
    # A new match above the window keeps the selected record by ID, and a
    # removed record clears the selection instead of acting on a neighbor.
    search.fill('大量')
    expect(rows.first).to_contain_text('记录-0')
    scroll_until('bottom', '记录-2499')
    rows.last.hover()
    selected_text = '记录-2499'
    expect(page.locator('.item.selected')).to_contain_text(selected_text)
    page.evaluate('''() => {
        qa.historyRows.unshift({...qa.historyRows[0], id:9998, preview:'新增大量'});
        qa.emit('clips-changed');
    }''')
    expect(page.locator('.item.selected')).to_contain_text(selected_text)
    page.evaluate('''() => {
        const id = document.querySelector('.item.selected')?.dataset.id;
        qa.historyRows = qa.historyRows.filter(row => String(row.id) !== id);
        qa.emit('clips-changed');
    }''')
    expect(page.get_by_role('status')).to_contain_text('原记录已变化，请重新选择')
    expect(page.locator('.item.selected')).to_have_count(0)

    # Reopen the deep history window. Both highlight and keyboard target must
    # follow the reviewed ID, including changes above it while hidden.
    for density in ['standard', 'compact', 'comfortable']:
        page.evaluate('d => {qa.density = d; return qa.emit("settings-changed")}', density)
        search.fill('早期')
        expect(rows).to_have_count(2)
        page.keyboard.press('ArrowDown')
        page.keyboard.press('Control+j')
        check_position('记录-1899')
        page.evaluate('() => qa.emit("window-hidden")')
        expect(rows).to_have_count(0)
        page.evaluate('qa.historyRows.unshift({...qa.historyRows[0],id:9999,preview:"新记录"})')
        page.evaluate('() => qa.emit("window-shown")')
        expect(go_back).to_have_count(0)
        check_position('记录-1899')
        expect(page.locator('.item.selected')).to_contain_text('记录-1899')
        page.evaluate('qa.calls=[]')
        page.keyboard.press('Enter')
        assert page.evaluate('qa.calls.filter(c=>c.cmd==="paste_clip").map(c=>c.args.id)') == [5101]
        page.evaluate('qa.historyRows.shift()')

    # Typing before the show completes supersedes the previous card as well
    # as its deep scroll offset. Enter must act on the new match.
    page.evaluate('() => qa.emit("window-hidden")')
    first = page.evaluate('() => { qa.calls=[]; return qa.historyRows[0]; }')
    expect(search).to_be_focused()
    page.keyboard.insert_text('开头')
    page.evaluate('() => qa.emit("window-shown")')
    expect(page.locator('.item.selected')).to_contain_text(first['preview'])
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="list_clips").map(c=>[c.args.query,c.args.offset])') == [['开头',0]]
    page.keyboard.press('Enter')
    assert page.evaluate('qa.calls.filter(c=>c.cmd==="paste_clip").map(c=>c.args.id)') == [first['id']]

    search.fill('早期')
    expect(rows).to_have_count(2)
    page.keyboard.press('ArrowDown')
    page.keyboard.press('Control+j')
    check_position('记录-1899')
    page.evaluate('() => qa.emit("window-hidden")')
    page.evaluate('qa.historyRows = qa.historyRows.filter(row => row.id !== 5101); qa.calls=[]')
    page.evaluate('() => qa.emit("window-shown")')
    expect(page.get_by_role('status')).to_contain_text('重新选择')
    page.keyboard.press('Enter')
    page.keyboard.press('Control+d')
    assert not page.evaluate('qa.calls.some(c => ["paste_clip","delete_clip"].includes(c.cmd))')
    assert page.evaluate('window.layoutErrors') == []
    assert not errors, errors
    browser.close()
    print('PASS: variable card heights, history location, paging, density, boundaries, preview, stale responses')
