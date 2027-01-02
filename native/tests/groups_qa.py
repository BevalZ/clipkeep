"""Drive the unmodified public app on a fresh GitHub-hosted Windows desktop."""
from contextlib import closing
import json
import os
import platform
import sqlite3
import time

import win32api
import win32gui

import notes_qa as qa
from notes_qa import (active, click, client, desktop, find, history, screenshot,
                      submit, text_present, user32, wait)

SOURCE, DEST = 'inbox', 'project'
MOVE, KEEP, OTHER, LOOSE = 'orbit atlas', 'cedar beacon', 'orbit cobalt', 'orbit dune'
ALL = (MOVE, KEEP, OTHER, LOOSE)
folder = qa.runner_temp() / 'groups-evidence'
folder.mkdir()
report = dict(mode=qa.mode, version=qa.new, system=platform.platform(),
              commit=os.environ['GITHUB_SHA'], run=os.environ['GITHUB_RUN_ID'], steps=[])
expected = dict.fromkeys(ALL)


def state():
    with closing(sqlite3.connect(qa.db.as_uri() + '?mode=ro', uri=True)) as conn:
        groups = dict(conn.execute('SELECT id,name FROM clipboard_groups'))
        rows = conn.execute('SELECT id,content,group_id,delete_at,use_count,favorite,fav_at,pinned FROM clips ORDER BY id').fetchall()
        extras = conn.execute('SELECT clip_id,group_id FROM clip_extra_groups').fetchall()
    assert len(rows) == len(ALL) and sorted(r[1] for r in rows) == sorted(ALL)
    assert not extras and all(r[3] is None and r[4] == 1 for r in rows), (rows, extras)
    assigned = {text: groups[gid] if gid is not None else None for _, text, gid, *_ in rows}
    return dict(groups=groups, rows=rows, extra=extras, assigned=assigned)


def window():
    assert active()
    return win32gui.GetWindowRect(user32.GetForegroundWindow())


def bounds(elem):
    l, t, _, _ = window()
    r = elem.CurrentBoundingRectangle
    return [r.left-l, r.top-t, r.right-l, r.bottom-t]


def controls(root, kind):
    items = root.FindAll(4, client.CreatePropertyCondition(30003, kind))
    return [items.GetElement(i) for i in range(items.Length)]


def card_boxes():
    # WebView2 splits highlighted words across static text nodes.
    result = {}
    for item in controls(desktop(), 50007):
        words = ''.join(n.CurrentName for n in controls(item, 50020)).replace(' ', '')
        matches = [name for name in ALL if name.replace(' ', '') in words]
        if matches:
            name, = matches
            assert name not in result and not item.CurrentIsOffscreen, (name, words)
            result[name] = bounds(item)
    return result


def cards(*names):
    def read():
        boxes = card_boxes()
        return (boxes,) if set(boxes) == set(names) else None
    return wait('visible cards ' + repr(names), read, 8)[0]


def record(label, **detail):
    observed = state()
    assert observed['assigned'] == expected, (label, observed, expected)
    assert sorted(history()) == baseline
    assert qa.target.call('paste-count') == 0 and qa.target.call('all_text') == receiver
    assert user32.GetClipboardSequenceNumber() == clipboard
    screenshot(label)
    entry = dict(label=label, sqlite=observed, paste_count=0, clipboard_unchanged=True, **detail)
    report['steps'].append(entry)
    (folder / 'observations.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print('PASS', label, observed['assigned'], detail)


def type_word(word, name=None):
    assert word.isascii() and word.islower() and all(c.isalpha() or c in '/ ' for c in word)
    kind = 50003 if name else 50004
    wait('input focus ' + str(name), lambda: find(name, kind=kind, focus=True))
    for char in word:
        assert active()
        key = 0xbf if char=='/' else ord(char.upper())
        win32api.keybd_event(key, 0, 0, 0)
        win32api.keybd_event(key, 0, 2, 0)
        time.sleep(.06)
    time.sleep(.35)
    field = wait('field after input', lambda: find(name, kind=kind, focus=True))
    assert field.GetCurrentPropertyValue(30045) == word, field.GetCurrentPropertyValue(30045)


def directory():
    click('选择分组')
    wait('directory root', lambda: find('搜索分组', kind=50003, focus=True))
    assert not find('收起分组 ' + SOURCE) and not find('收起分组 ' + DEST)
    cards()


def create(name):
    click('新建分组')
    type_word(name)
    click('创建')
    wait('new folder', lambda: find('收起分组 ' + name))
    wait('empty folder', lambda: text_present('这个分组是空的'))
    click('收起分组 ' + name)
    wait('collapsed', lambda: find('打开分组 ' + name))


def expand(group, *names):
    click('打开分组 ' + group)
    button = wait('expanded folder', lambda: find('收起分组 ' + group))
    other = SOURCE if group == DEST else DEST
    assert find('打开分组 ' + other) and not find('收起分组 ' + other)
    wait('group search focus', lambda: find('搜索内容或备注', kind=50003, focus=True))
    boxes = cards(*names)
    row = bounds(button)
    l, t, r, b = window()
    assert 0 <= row[0] < row[2] <= r-l and 0 <= row[1] < row[3] <= b-t, row
    for x1, y1, x2, y2 in sorted(boxes.values(), key=lambda x: x[1]):
        assert row[0] < x1 < x2 <= r-l and row[3] < y1 < y2 <= b-t, (row, boxes)
    return dict(group=group, button=row, cards=boxes, indent={k:v[0]-row[0] for k,v in boxes.items()})


def rail_row(name):
    if not text_present('拖到分组'):
        return
    l, t, r, b = window()
    matches = desktop().FindAll(4, client.CreatePropertyCondition(30005, name))
    for i in range(matches.Length):
        elem = matches.GetElement(i)
        x1, y1, x2, y2 = bounds(elem)
        if (x1 > (r-l)//2 and x1 < x2 < r-l and 0 < y1 < y2 < (b-t)//2
                and not elem.CurrentIsOffscreen):
            return [x1, y1, x2, y2]


def drag(label, text, group, action='drop'):
    assert action in ('drop', 'esc', 'outside')
    assert not text_present('拖到分组')
    before = state()
    assert before['assigned'] == expected and expected[text] != group
    box = card_boxes()[text]
    l, t, r, b = window()
    path = []
    def move(x, y, steps):
        a, c = win32api.GetCursorPos()
        assert active() and 0 < x < r-l and 0 < y < b-t
        for index in range(1, steps+1):
            assert user32.SetCursorPos(a+(x+l-a)*index//steps, c+(y+t-c)*index//steps)
            time.sleep(.028)
        path.append([x, y])
    x, y = box[0]+48, box[1]+18
    move(x, y, 1)
    time.sleep(.18)
    assert user32.GetAncestor(win32gui.WindowFromPoint((l+x,t+y)), 2) == user32.GetForegroundWindow()
    user32.mouse_event(2, 0, 0, 0, 0)
    try:
        time.sleep(.1)
        move(x+46, y+6, 10)
        target = wait('drag rail ' + group, lambda: rail_row(group), 6)
        move((target[0]+target[2])//2, (target[1]+target[3])//2, 18)
        time.sleep(.35)
        assert user32.GetAsyncKeyState(1) & 0x8000 and rail_row(group) and state() == before
        record(label + '-held', drag=text, destination=group, target=target, path=list(path))
        if action == 'esc':
            submit('escape')
            wait('rail gone before button up', lambda: not text_present('拖到分组'), 4)
            assert user32.GetAsyncKeyState(1) & 0x8000 and state() == before
        if action == 'outside':
            move(86, b-t-55, 18)
            time.sleep(.25)
            assert rail_row(group) and state() == before
            screenshot(label + '-outside')
    finally:
        user32.mouse_event(4, 0, 0, 0, 0)
    wait('drag complete', lambda: not text_present('拖到分组'), 5)
    if action == 'drop':
        expected[text] = group
        wait('only one change in storage', lambda: state()['assigned'] == expected, 5)
        wait('move confirmation', lambda: text_present('已移到「' + group + '」'), 4)
    else:
        time.sleep(.8)
        assert state() == before and not text_present('已移到「' + group + '」')
    time.sleep(.35)
    record(label, drag=text, destination=group, action=action, path=path)
    if action == 'drop':
        wait('notice cleared, stable card coordinates',
             lambda: not text_present('已移到「' + group + '」'), 7)
        time.sleep(.25)


def favorite(word, selected):
    type_word(word, '搜索内容或备注')
    cards(selected)
    assert active()
    win32api.keybd_event(0x11, 0, 0, 0)
    try:
        win32api.keybd_event(0x53, 0, 0, 0)
        win32api.keybd_event(0x53, 0, 2, 0)
    finally:
        win32api.keybd_event(0x11, 0, 2, 0)
    wait('favorite ' + word, lambda: any(r[1]==selected and r[5] for r in state()['rows']))
    click('清除搜索')
    cards(*ALL)


def check_query(label, query, *names):
    assert state() == reference
    type_word(query, '搜索内容或备注')
    wait('result count', lambda: text_present(f'{len(names)} 条'))
    if not names:
        wait('no matches', lambda: text_present('没有匹配的记录'))
    record(label, query=query, cards=cards(*names))
    click('清除搜索')
    cards(*ALL)
    assert state() == reference
    assert find('搜索内容或备注', kind=50003).GetCurrentPropertyValue(30045) == ''


def run():
    global baseline, clipboard, receiver, reference
    assert qa.mode in ('installer', 'portable') and qa.new == '0.25.0'
    with qa.launch(qa.new):
        qa.search()
        report['executable'] = qa.digest(qa.exe)
        assert not history()
        for name in reversed(ALL):
            assert qa.keys.call('clipboard', text=name)
            wait('capture', lambda: any(row[1] == name for row in history()))
            time.sleep(.4)
        submit('escape')
        wait('panel hidden', lambda: not active())
        qa.show()
        qa.search()
        baseline = sorted(history())
        receiver = qa.target.call('all_text')
        clipboard = user32.GetClipboardSequenceNumber()
        assert receiver == ['左右']*3 and not state()['groups']
        record('01-captured', cards=cards(*ALL))
        directory()
        create(SOURCE)
        create(DEST)
        src, dst = (bounds(find('打开分组 ' + g)) for g in (SOURCE, DEST))
        assert src[3] < dst[1] and src[0] == dst[0]
        record('02-directory', rows=[src, dst], cards=cards())
        click('剪贴板')
        cards(*ALL)
        drag('03-inbox', MOVE, SOURCE)
        drag('04-project', KEEP, DEST)
        favorite('atlas', MOVE)
        favorite('cobalt', OTHER)
        reference = state()
        assert {r[1] for r in reference['rows'] if r[5]} == {MOVE, OTHER}
        assert all(r[7] == 0 for r in reference['rows'])
        record('05-four-states', cards=cards(*ALL))
        check_query('06-fav-grouped', '/fav /grouped', MOVE)
        check_query('07-fav-ungrouped', '/fav /ungrouped', OTHER)
        check_query('08-unfav-grouped', '/unfav /grouped', KEEP)
        check_query('09-unfav-ungrouped', '/unfav /ungrouped', LOOSE)
        check_query('10-keyword', '/grouped orbit', MOVE)
        check_query('11-exclusion', '/ungrouped orbit -dune', OTHER)
        check_query('12-alias', '/group /unfavorite cedar', KEEP)
        check_query('13-contradiction', '/fav /unfav')
        check_query('14-empty', '/unfav /ungrouped atlas')
        check_query('15-escaped', '//grouped')
        record('16-reset', cards=cards(*ALL))
        submit('escape')
        wait('panel hidden for restart', lambda: not active())
    with qa.launch(qa.new, install=False):
        qa.search()
        assert state() == reference and qa.digest(qa.exe) == report['executable']
        check_query('17-restart', '/ungroup /favorite cobalt', OTHER)
        record('18-retained', cards=cards(*ALL))
    print('PASS public', qa.mode, 'v0.25.0 status, intersections, keywords, aliases, empty, reset and restart')


if __name__ == '__main__':
    qa.exercise(run)
