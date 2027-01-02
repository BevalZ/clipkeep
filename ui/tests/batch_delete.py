"""Exercise Windows list selection and Delete with the clipboard_actions_smoke fixture."""
from playwright.sync_api import expect


def check_batch_delete(page, calls):
    press = page.keyboard.press
    rows = page.locator('.item')
    batch = page.locator('.batch')
    prompt = page.locator('.batch-menu .group-confirm')
    single = page.locator('.delete-confirm-modal')

    def ids(locator):
        return locator.evaluate_all('items => items.map(item => Number(item.dataset.id))')

    def check_deleted(deleted):
        remaining = [i for i in (1, 2, 3, 4) if i not in deleted]
        expect(page.locator('.undo')).to_contain_text(f'已删除 {len(deleted)} 条记录')
        expect(rows).to_have_count(len(remaining))
        assert ids(rows) == remaining
        expect(batch).to_have_count(0)
        expect(page.locator('.pick-number')).to_have_count(0)
        previous_undos = len(calls('undo_delete'))
        press('Control+z')
        assert len(calls('undo_delete')) == previous_undos + 1
        expect(rows).to_have_count(4)
        assert ids(rows) == [1, 2, 3, 4]

    rows.first.click(modifiers=['Shift'])
    rows.nth(2).click(modifiers=['Shift'])
    expect(batch).to_contain_text('已选 3')
    assert ids(page.locator('.item.selected')) == [1, 2, 3]
    batch.locator('select').press('Delete')
    batch.locator('select').select_option('custom')
    separator = batch.locator('input')
    separator.fill('xy')
    press('Home')
    press('Delete')
    expect(separator).to_have_value('y')
    expect(prompt).to_have_count(0)
    page.locator('.search input').focus()
    for key in ('Shift+Delete', 'Control+Delete', 'Alt+Delete'):
        press(key)
    page.dispatch_event('body', 'keydown', {'key': 'Delete', 'repeat': True})
    expect(prompt).to_have_count(0)
    press('Delete')
    expect(prompt).to_contain_text('删除所选 3 条记录')
    expect(prompt.get_by_text('取消')).to_be_focused()
    press('Escape')
    expect(prompt).to_have_count(0)
    expect(batch).to_contain_text('已选 3')
    assert not calls('batch_update') and not calls('delete_clip')
    press('Delete')
    press('Tab')
    expect(prompt.get_by_text('确认删除')).to_be_focused()
    press('Enter')
    check_deleted([1, 2, 3])
    assert calls('batch_update') == [{'ids': [1, 2, 3], 'action': 'delete', 'groupId': None}]
    assert not calls('delete_clip')

    # A new range must not inherit the deleted selection's anchor.
    rows.nth(3).click(modifiers=['Shift'])
    expect(batch).to_contain_text('已选 1')
    press('Escape')
    rows.nth(1).hover()
    press('Delete')
    expect(single.locator('.group-cancel')).to_be_focused()
    single.get_by_role('checkbox').check()
    single.locator('.group-delete-confirm').click()
    check_deleted([2])
    assert calls('delete_clip') == [{'id': 2}]

    rows.first.click(modifiers=['Alt'])
    rows.nth(2).click(modifiers=['Alt'])
    expect(batch).to_contain_text('已选 2')
    assert ids(page.locator('.item.selected')) == [1, 3]
    assert not calls('paste_clip') and not calls('copy_clip')
    # Opting out of the Delete key prompt must not bypass menu confirmation.
    batch.get_by_text('批量操作').click()
    page.get_by_text('批量删除', exact=True).click()
    expect(prompt).to_contain_text('删除所选 2 条记录')
    prompt.get_by_text('取消').click()
    assert len(calls('batch_update')) == 1
    page.evaluate("qa.deleteError = '未能删除记录'")
    press('Delete')
    expect(page.get_by_role('status')).to_have_text('未能删除记录')
    assert ids(rows) == [1, 2, 3, 4]
    assert ids(page.locator('.item.selected')) == [1, 3]
    page.evaluate('qa.deleteError = null')
    press('Delete')
    check_deleted([1, 3])
    assert calls('batch_update')[1:] == [{'ids': [1, 3], 'action': 'delete', 'groupId': None}] * 2
    assert len(calls('delete_clip')) == 1
    print('PASS: Shift range, Alt picks, Delete guards, confirmation, single delete, opt-out, retry, reset and undo')

    # With prompts off, the dismissed context menu must not swallow Ctrl+Z.
    rows.nth(2).click(button='right')
    expect(page.locator('.clip-menu')).to_be_visible()
    press('Delete')
    check_deleted([3])
    assert calls('delete_clip') == [{'id': 2}, {'id': 3}]
    print('PASS: context menu Delete with confirmation off, then Ctrl+Z')
