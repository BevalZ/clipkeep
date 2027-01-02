"""Check the group page and native HTML drag events in the minimum-size panel."""
from playwright.sync_api import expect


def check_group_directory(page, calls):
    page.evaluate("""() => {
        qa.groups = [{id:7,name:'通勤'}, {id:11,name:'项目'}, {id:42,name:'出差'}];
        qa.assigned = {1:11, 3:11, 2:7};
        return qa.emit('groups-changed');
    }""")
    tree = page.locator('.directory')
    tab = page.get_by_role('button', name='选择分组')
    search = page.locator('.search input')
    cards = page.locator('.item')
    tab.click()
    expect(tree.locator('.folder-row')).to_have_count(3)
    expect(tree.locator('.folder-row').first).to_be_in_viewport()
    expect(cards).to_have_count(0)
    search.fill('项目')
    expect(tree.locator('.folder-row')).to_have_count(1)
    page.get_by_role('button', name='打开分组 项目').click()
    expect(search).to_be_focused()
    expect(search).to_have_value('')
    expect(tree.locator('.folder.expanded .item')).to_have_count(2)
    assert cards.first.bounding_box()['x'] > tree.locator('.expanded .folder-row').bounding_box()['x']
    assert cards.first.bounding_box()['y'] > tree.locator('.expanded .folder-row').bounding_box()['y']
    search.fill('丙')
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text('丙')
    assert calls('list_clips')[-1]['groupId'] == 11
    tab.click()
    expect(search).to_have_value('丙')
    expect(tree.locator('.folder-row')).to_have_count(3)
    page.get_by_role('button', name='打开分组 项目').click()
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text('丙')
    search.fill('')
    expect(cards).to_have_count(2)
    page.get_by_role('button', name='收起分组 项目').click()
    expect(cards).to_have_count(0)
    page.get_by_role('button', name='打开分组 通勤').click()
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text('乙')
    page.get_by_role('button', name='剪贴板', exact=True).click()
    expect(cards).to_have_count(4)
    rail = page.locator('.group-drop')

    def drag(cancel=False):
        box = cards.first.bounding_box()
        x, y = box['x'] + 45, box['y'] + 15
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 35, y + 6, steps=7)
        expect(rail).to_be_visible()
        if cancel:
            page.keyboard.press('Escape')
        else:
            target = rail.get_by_text('出差', exact=True).bounding_box()
            page.mouse.move(target['x'] + 4, target['y'] + 6, steps=12)
            expect(rail.locator('.target')).to_have_text('出差')
        page.mouse.up()
        expect(rail).to_have_count(0)

    drag(cancel=True)
    assert not calls('move_clip') and not calls('paste_clip')
    drag()
    assert calls('move_clip') == [{'id': 1, 'groupId': 42}]
    assert not calls('paste_clip')
    tab.click()
    page.get_by_role('button', name='打开分组 出差').click()
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text('甲')
    assert not any(c['scope'] == 'group' and c['groupId'] is None for c in calls('list_clips'))
    print('PASS group directory: open, filter, indent, search, collapse, switch, cancel and native drag to folder')
