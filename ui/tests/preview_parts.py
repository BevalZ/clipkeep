"""Exercise the preview picker with the clipboard_actions_smoke IPC fixture."""
from playwright.sync_api import expect


def check_preview_parts(page, calls):
    press = page.keyboard.press
    panel = page.locator('.preview-panel')
    content = panel.locator('.preview-content')
    search = page.locator('.search input')
    picker = panel.get_by_role('list', name='可粘贴的片段')
    pick = picker.locator('.pick')
    editor = panel.get_by_role('textbox', name='编辑文本')
    demo = 'DEMO-2026-abcd-1234=='
    link = 'https://example.org/path(a)?phone=13900000001&key=abc%20d#one'
    source = ('收件人：李明，手机：+86 138-0000-0000 联系电话：010-55556666 转 123\r\n'
              '收货地址：上海市浦东新区示例路 2 号 801 室\n'
              f'秘钥：{demo} 网址：{link}。\n邮箱：demo@example.com\n'
              '同城，+86 138-0000-0000')
    page.evaluate('s=>{qa.text=s;qa.calls=[]}', source)

    def alt_keeps_focus(control):
        # A bare Alt reaching Windows activates the system menu, which
        # Chromium in headless mode cannot display. Check both events.
        page.evaluate("""() => {
            qa.alt = [];
            for (const type of ['keydown', 'keyup'])
                window.addEventListener(type, e=>qa.alt.push([e.key, e.defaultPrevented]), {once:true});
        }""")
        press('Alt')
        assert page.evaluate('qa.alt') == [['Alt', True], ['Alt', True]]
        expect(control).to_be_focused()

    expect(search).to_be_focused()
    alt_keeps_focus(search)
    for combo in ['Alt+Enter', 'Alt+Space', 'Control+Alt+d', 'Control+Shift+d', 'Control+Enter']:
        press(combo)
    expect(panel).to_have_count(0)
    assert not calls('paste_clip') and not calls('delete_clip')
    press('Space')
    expect(content).to_have_text(source)
    for combo in ['Alt+v', 'Alt+ArrowLeft', 'Alt+Tab', 'Alt+Space', 'Alt+Enter',
                  'Control+Alt+d', 'Alt+F4', 'Shift+Alt', 'Control+Alt', 'Shift+F4']:
        press(combo)
        expect(content).to_be_visible()
    page.keyboard.down('Alt')
    page.evaluate('window.dispatchEvent(new Event("blur"))')
    page.keyboard.up('Alt')
    expect(content).to_be_visible()
    for flags in ({'isComposing': True}, {'keyCode': 229}):
        panel.dispatch_event('keydown', {'key': 'Alt', 'altKey': True, **flags})
        panel.dispatch_event('keyup', {'key': 'Alt'})
        panel.dispatch_event('keydown', {'key': 'F4', **flags})
        expect(content).to_be_visible()
    assert not calls('delete_clip') and not calls('paste_clip') and not calls('open_external_url')
    page.keyboard.down('Alt')
    page.keyboard.down('Alt')
    expect(picker).to_have_count(0)
    page.keyboard.up('Alt')
    expect(pick).to_have_count(8)
    expect(pick.first).to_be_focused()
    assert picker.locator('.label').all_text_contents() == ['姓名', '手机', '电话', '地址', '密钥', '网址', '邮箱', '片段']
    assert picker.locator('bdi').all_text_contents() == [
        '李明', '+86 138-0000-0000', '010-55556666 转 123', '上海市浦东新区示例路 2 号 801 室',
        '•••••• 34==', link, 'demo@example.com', '同城']
    assert demo not in panel.inner_html()
    assert not calls('write_clipboard_text') and not calls('paste_clip')
    assert panel.evaluate('el=>el.scrollWidth===el.clientWidth && el.scrollHeight===el.clientHeight')
    assert picker.evaluate('el=>el.scrollWidth===el.clientWidth && el.scrollHeight>el.clientHeight')
    for combo in ['Alt+1', 'Control+1', 'Control+Enter', 'Delete', 'Control+d', '9', 'F2']:
        press(combo)
    for flags in ({'isComposing': True}, {'repeat': True}, {'keyCode': 229}):
        pick.first.dispatch_event('keydown', {'key': '1', **flags})
    assert not calls('delete_clip') and not calls('paste_clip') and not calls('copy_clip')
    press('End')
    press('ArrowDown')
    expect(pick.last).to_be_focused()
    press('Home')
    press('ArrowUp')
    expect(pick.first).to_be_focused()
    press('ArrowDown')
    press('Control+c')
    expect(panel.get_by_role('status')).to_contain_text('已复制手机')
    press('ArrowDown')
    press('Shift+Enter')
    expect(panel.get_by_role('status')).to_contain_text('已复制电话')
    picker.get_by_role('button', name='仅复制第 5 项密钥').click()
    expect(panel.get_by_role('status')).to_contain_text('已复制密钥')
    assert calls('write_clipboard_text') == [{'text': v} for v in ['+86 138-0000-0000', '010-55556666 转 123', demo]]
    press('Alt')
    expect(content).to_have_text(source)
    panel.get_by_role('button', name='拆分', exact=True).click()
    expect(pick.first).to_be_focused()
    press('Escape')
    expect(content).to_have_text(source)
    press('F4')
    page.evaluate('qa.hold=true')
    press('6')
    page.wait_for_function('!!qa.reject')
    press('3')
    press('Enter')
    press('Escape')
    expect(picker).to_be_visible()
    assert calls('paste_clip') == [{'id': 1, 'replacement': link}]
    page.evaluate("qa.hold=false; qa.reject('目标窗口已关闭')")
    expect(panel.get_by_role('alert')).to_have_text('目标窗口已关闭')
    pick.nth(3).click()
    expect(panel).to_have_count(0)
    assert calls('paste_clip')[-1] == {'id': 1, 'replacement': '上海市浦东新区示例路 2 号 801 室'}
    press('F4')
    expect(pick.first).to_be_focused()
    press('ArrowDown')
    press('Enter')
    expect(panel).to_have_count(0)
    assert calls('paste_clip')[-1] == {'id': 1, 'replacement': '+86 138-0000-0000'}
    press('F4')
    expect(pick.first).to_be_focused()
    press('5')
    expect(panel).to_have_count(0)
    assert calls('paste_clip')[-1] == {'id': 1, 'replacement': demo}
    press('F2')
    expect(editor).to_have_value(source.replace('\r\n', '\n'))
    editor.fill('未保存草稿')
    alt_keeps_focus(editor)
    press('F4')
    expect(editor).to_have_value('未保存草稿')
    press('Escape')
    press('F2')
    expect(editor).to_be_focused()
    expect(editor).to_have_css('outline-style', 'solid')
    expect(editor).to_have_css('outline-width', '2px')
    press('Escape')
    press('Escape')
    assert not calls('update_clip_text') and not calls('open_external_url')

    page.evaluate("qa.text='一段普通文字'")
    press('F4')
    expect(panel.get_by_role('status')).to_contain_text('未找到')
    press('1')
    press('Enter')
    assert len(calls('paste_clip')) == 4
    press('Escape')
    expect(content).to_have_text('一段普通文字')
    press('Escape')
    # Keep addresses intact and don't reinterpret numbers or key names inside links.
    fixtures = [
        ('收件人王女士 电话13800000000 地址广东省深圳市南山区示例路3号',
         ['姓名', '手机', '地址'], ['王女士', '13800000000', '广东省深圳市南山区示例路3号']),
        ('地址: 1600 Example St, San Francisco, CA 94103, USA',
         ['地址'], ['1600 Example St, San Francisco, CA 94103, USA']),
        ('手机号：＋８６ １３８００１３８０００；(010) 5555-6666 / 400-810-0000',
         ['手机', '电话', '电话'], ['＋８６ １３８００１３８０００', '(010) 5555-6666', '400-810-0000']),
        ('网址: example.cn/?tel=13800138000；www.example.org,网址：https://example.net/hello',
         ['网址'] * 3, ['example.cn/?tel=13800138000', 'www.example.org', 'https://example.net/hello']),
        ('https://example.org/a(b)).,https://example.net/?a=1&b=2',
         ['网址'] * 2, ['https://example.org/a(b)', 'https://example.net/?a=1&b=2']),
        ('API Key: "  SAMPLE-1234-ABCD== "，验证码：654321',
         ['密钥', '验证码'], ['•••••• CD==', '••••••']),
        ('甲----乙|丙\t丁,甲', ['片段'] * 4, ['甲', '乙', '丙', '丁']),
    ]
    for text, labels, values in fixtures:
        page.evaluate('v=>{qa.text=v}', text)
        press('F4')
        expect(pick).to_have_count(len(labels))
        assert picker.locator('.label').all_text_contents() == labels, text
        assert picker.locator('bdi').all_text_contents() == values, text
        press('Escape')
        expect(content).to_have_text(text)
        if text.startswith('https'):
            press('Control+o')
            assert calls('open_external_url') == [{'url': values[0]}]
        press('Escape')
        expect(panel).to_have_count(0)

    page.evaluate("qa.text=Array.from({length: 100}, (_,i)=>'条目'+i).join('\\n')")
    press('Space')
    expect(content).to_be_visible()
    press('PageDown')
    expect(content).to_be_focused()
    expect(content).to_have_css('outline-width', '2px')
    page.wait_for_function("document.activeElement.scrollTop > 0")
    press('Home')
    page.wait_for_function("document.activeElement.scrollTop === 0")
    press('End')
    # The penultimate animation frame can still be one pixel short of the
    # position that Alt will save. Sample only once the full scroll is complete.
    page.wait_for_function("""() => {
      const el = document.activeElement;
      return el.scrollTop + el.clientHeight >= el.scrollHeight;
    }""")
    original = content.evaluate('el=>el.scrollTop')
    press('Alt')
    expect(pick).to_have_count(80)
    expect(panel).to_contain_text('仅显示前 80 项')
    # A long paste failure leaves the last row visible, focused and usable.
    press('End')
    expect(pick.last).to_be_focused()
    page.evaluate('qa.hold=true;qa.reject=null')
    press('Enter')
    page.wait_for_function('!!qa.reject')
    page.evaluate("qa.hold=false;qa.reject('目标窗口已关闭 ' + 'x'.repeat(1200))")
    error = panel.get_by_role('alert')
    expect(error).to_contain_text('目标窗口已关闭')
    assert error.evaluate('el=>el.scrollHeight>el.clientHeight && el.scrollWidth===el.clientWidth')
    assert panel.evaluate('el=>el.scrollHeight===el.clientHeight')
    expect(pick.last).to_be_focused()
    expect(pick.last).to_be_in_viewport(ratio=1)
    press('Tab')
    press('Tab')
    expect(error).to_be_focused()
    expect(error).to_have_css('outline-width', '2px')
    press('PageDown')
    page.wait_for_function("document.activeElement.scrollTop > 0")
    before = len(calls('paste_clip'))
    for key in ['Enter', '1', 'ArrowUp']:
        press(key)
        expect(error).to_be_focused()
    assert len(calls('paste_clip')) == before
    press('Shift+Tab')
    press('Shift+Tab')
    expect(pick.last).to_be_focused()
    press('Control+c')
    expect(error).to_have_count(0)
    assert calls('write_clipboard_text')[-1] == {'text':'条目79'}
    press('Alt')
    expect(content).to_be_visible()
    restored = content.evaluate('el=>el.scrollTop')
    assert restored == original > 0, (original, restored)
    press('Alt')
    expect(pick).to_have_count(80)
    page.evaluate('qa.emit("window-hidden")')
    expect(panel).to_have_count(0)
    page.evaluate('qa.emit("window-shown")')
    expect(page.locator('.item').first).to_be_visible()
    page.evaluate(r"qa.text='甲\r\n乙\r\n甲'; qa.calls=[]")
