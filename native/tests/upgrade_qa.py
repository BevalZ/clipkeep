"""P3. Run only with pinned public releases on the designated hosted Windows desktop."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import winreg

import psutil
import pywintypes
import win32api
import win32clipboard

from public_assets import INSTALLED, check, digest, public_exe, runner_temp

tmp = runner_temp()
mode, = sys.argv[1:]
assert mode in ('installer', 'portable')
old, new = '0.21.0', '0.22.0'
scenario = os.environ.get('P3_SCENARIO', 'updater')
evidence = tmp / 'p3-evidence'
evidence.mkdir(exist_ok=True)


def record(event, **fields):
    entry = dict(event=event, scenario=scenario, time=time.time(), **fields)
    line = json.dumps(entry, ensure_ascii=False)
    print('P3', line)
    with (evidence / 'checks.jsonl').open('a', encoding='utf-8') as stream:
        print(line, file=stream)


def version_of(exe):
    info = win32api.GetFileVersionInfo(str(exe), chr(92))
    ms, ls = info['ProductVersionMS'], info['ProductVersionLS']
    return f'{ms >> 16}.{ms & 65535}.{ls >> 16}'


def uninstall_keys():
    path = r'Software\Microsoft\Windows\CurrentVersion\Uninstall'
    entries = []
    # The per-user Uninstall key is shared between views. Check both machine views too.
    for label, hive, view in [('HKCU', winreg.HKEY_CURRENT_USER, 0),
                              ('HKLM64', winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
                              ('HKLM32', winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY)]:
        try:
            parent = winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view)
        except FileNotFoundError:
            continue
        with parent:
            for i in range(winreg.QueryInfoKey(parent)[0]):
                sub = winreg.EnumKey(parent, i)
                with winreg.OpenKey(parent, sub, 0, winreg.KEY_READ | view) as key:
                    def field(name):
                        try:
                            return winreg.QueryValueEx(key, name)[0]
                        except FileNotFoundError:
                            return ''
                    name = field('DisplayName')
                    if any(tag in (sub + ' ' + name).lower() for tag in ('clipferry', 'clipkeep')):
                        entries.append(dict(key=label + chr(92) + sub, name=name,
                                            version=field('DisplayVersion'), path=field('InstallLocation'),
                                            uninstall=field('UninstallString')))
    return entries


def processes():
    return [p for p in psutil.process_iter(['name', 'exe'])
            if (p.info['name'] or '').lower() == 'clipkeep.exe']


class Installer:
    def __init__(self):
        assert not uninstall_keys() and not processes()
        self.manual = None
        self.identity = None
        self.proc = None
        self.history = History(record)
        self.original = {v: public_exe(v, 'setup') for v in (old, new)}
        for v, setup in self.original.items():
            record('public', version=v, file=setup.name, size=setup.stat().st_size, sha256=digest(setup))

    def verify_install(self, phase, version):
        app, = processes()
        assert self.proc.is_running() and app == self.proc
        assert Path(app.exe()) == ui.exe and version_of(ui.exe) == version
        assert digest(ui.exe) == INSTALLED[version]
        uninstaller = ui.dest / 'uninstall.exe'
        assert uninstaller.is_file() and not (ui.dest / 'portable.flag').exists()
        entries = uninstall_keys()
        record('installation', phase=phase, pid=app.pid, version=version, path=app.exe(),
               sha256=digest(ui.exe), uninstall=entries)
        entry, = entries
        assert entry['key'].startswith('HKCU') and entry['name'] == '拾贴 ClipFerry'
        assert entry['version'] == version
        assert Path(entry['uninstall'].strip('"')) == uninstaller
        if entry['path']:
            assert Path(entry['path'].strip('"')) == ui.dest
        if self.identity is None:
            self.identity = entry['key']
        assert entry['key'] == self.identity

    def attach(self, phase, version, *, manual=False, previous=None):
        # Only the initial launch and explicit same-version restarts are manual.
        launched = None
        if manual:
            assert not processes() and digest(ui.exe) == INSTALLED[version]
            launched = subprocess.Popen([str(ui.exe), '--minimized'],
                                        env=dict(os.environ, TEMP=str(ui.downloads), TMP=str(ui.downloads)))

        self.manual = launched

        def ready():
            proc = ui.process()
            if proc and proc.pid != previous and digest(ui.exe) == INSTALLED[version]:
                return proc

        ui.app = self.proc = ui.wait('application ' + phase, ready, 90)
        if manual:
            assert self.proc.pid == launched.pid
        record('start', phase=phase, pid=self.proc.pid, previous=previous,
               version=version, launch='manual' if manual else 'NSIS')
        time.sleep(3)
        self.verify_install(phase, version)
        if not ui.active():
            ui.show()

    def stop(self, phase):
        if self.proc and self.proc.is_running():
            assert Path(self.proc.exe()) == ui.exe
            self.proc.terminate()
            self.proc.wait(15)
            record('test-stop', phase=phase, pid=self.proc.pid)
            time.sleep(2)

    def install_initial(self, version):
        assert not ui.dest.exists()
        subprocess.run([str(self.original[version]), '/S', f'/D={ui.dest}'], check=True, timeout=90)
        (ui.dest / 'autostart.pending').unlink(missing_ok=True)
        self.attach('initial', version, manual=True)
        ui.search()
        ui.screenshot('initial')
        self.history.check('empty')

    def direct(self, phase, version):
        self.verify_install('before-' + phase, old if version == new else new)
        before = self.proc
        setup = public_exe(version, 'setup')
        assert before.is_running() and ui.active()
        record('running-before-setup', phase=phase, pid=before.pid, file=setup.name, flags=['/P', '/R'])
        installer = subprocess.Popen([str(setup), '/P', '/R'])
        result = before.wait(timeout=80)
        assert not before.is_running()
        assert installer.wait(timeout=90) == 0
        record('exited', phase=phase, pid=before.pid, exit_code=result, installer_pid=installer.pid)
        self.attach(phase, version, previous=before.pid)

    def available(self):
        ui.settings('检查更新')
        ui.click('检查更新')
        ui.wait('download offered', lambda: ui.find('下载安装包'), 45)
        assert not list(ui.downloads.glob('clipkeep-bevalz-update-*'))
        ui.screenshot('available')
        record('available', pid=self.proc.pid, version=old)

    def download(self):
        ui.click('下载安装包')
        ui.wait('ready to install', lambda: ui.find('立即安装'), 90)
        path, = ui.downloads.glob('clipkeep-bevalz-update-*/*.exe')
        original = self.original[new]
        assert path.name == original.name and path.read_bytes() == original.read_bytes()
        check(path, new, original.name)
        record('download', pid=self.proc.pid, file=path.name, size=path.stat().st_size,
               sha256=digest(path), byte_equal=True)
        ui.screenshot('ready')
        return path

    def update(self):
        self.available()
        self.download()
        self.verify_install('before-click', old)
        before = self.proc
        ui.click('立即安装')
        assert self.manual.pid == before.pid
        result = self.manual.wait(timeout=60)
        assert result == 0 and not before.is_running()
        record('exited', phase='settings', pid=before.pid, exit_code=result)
        self.attach('settings', new, previous=before.pid)

    def cancel(self):
        # The public download can finish faster than a normal screenshot. Invoke
        # the two real WebView2 buttons as soon as the cancel control is exposed.
        def invoke(button):
            action = button.GetCurrentPattern(10000).QueryInterface(ui.uia.IUIAutomationInvokePattern)
            assert ui.active() and button.CurrentIsEnabled and not button.CurrentIsOffscreen
            action.Invoke()

        self.available()
        assert not ui.find('取消')
        invoke(ui.find('下载安装包'))
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            cancel = ui.find('取消')
            if cancel and cancel.CurrentIsEnabled and not cancel.CurrentIsOffscreen:
                invoke(cancel)
                break
            time.sleep(.005)
        else:
            raise AssertionError('Cancel control not observed during the real download')
        ui.wait('cancel returned to available', lambda: ui.find('下载安装包'), 45)
        assert not ui.find('取消') and not ui.find('立即安装')
        assert not list(ui.downloads.glob('clipkeep-bevalz-update-*'))
        ui.screenshot('cancelled')
        record('cancelled', pid=self.proc.pid, actions=['下载安装包', '取消', '下载安装包'],
               pending_files=0)

    def bad_checksum(self):
        self.available()
        staged = self.download()
        # Simulate local file corruption after the successful download. Use inert
        # bytes in the private temporary copy only, leaving every public input intact.
        assert staged.resolve().parent.parent == ui.downloads.resolve()
        assert staged.stat().st_nlink == 1 and not staged.is_symlink()
        original = self.original[new]
        staged.write_bytes(bytes(original.stat().st_size))
        assert staged.stat().st_size == original.stat().st_size and digest(staged) != digest(original)
        ui.click('立即安装')
        message = '安装失败：v0.22.0 安装包校验失败，请重新下载'
        ui.user32.mouse_event(0x800, 0, 0, 12000, 0)
        ui.wait('failed verification error', lambda: ui.text_present(message))
        time.sleep(.4)
        ui.screenshot('checksum-failed')
        check(original, new, original.name)
        record('checksum-rejected', pid=self.proc.pid, message=message, size=staged.stat().st_size,
               expected=digest(original), actual=digest(staged))

    def negative(self):
        before = self.proc
        if scenario == 'cancel':
            self.cancel()
        else:
            self.bad_checksum()
        ui.submit('escape')
        ui.search()
        self.verify_install('failure-retained', old)
        assert before == self.proc and before.is_running()
        self.history.check('failure-retained')
        self.history.capture_text('after-' + scenario)
        self.history.search(scenario)
        self.verify_install('still-usable', old)
        record('usable', pid=before.pid, version=old, new_capture=True, saved_text_read=True)

    def restart(self, label, version):
        self.stop('before-' + label)
        self.attach(label, version, manual=True)
        ui.search()
        ui.screenshot(label)
        self.history.check(label)
        record('silent', phase=label, pid=self.proc.pid)

    def check_notes(self):
        ui.notes()
        ui.screenshot('upgrade')
        ui.submit('escape')
        ui.search()
        ui.submit('escape')
        ui.wait('panel hidden', lambda: not ui.active())
        ui.show()
        ui.search()
        ui.screenshot('reopen')
        record('notes', pid=self.proc.pid, first=True, reopened=False)

    def run(self):
        self.install_initial(new if scenario == 'clean' else old)
        if scenario == 'clean':
            self.restart('clean-restart', new)
            ui.replay()
            record('clean', initial=False, restart=False, manual_replay=True)
            return

        self.history.seed()
        if scenario in ('cancel', 'checksum'):
            self.negative()
            return
        self.history.search('baseline', both=True)
        if scenario == 'updater':
            self.update()
        else:
            self.direct('overwrite', new)
        self.check_notes()
        self.history.check('upgraded')
        self.history.capture_text('new-version')
        self.history.search('upgraded', both=True)
        self.restart('restart', new)
        self.direct('rollback', old)
        ui.search()
        ui.screenshot('rollback')
        self.history.check('rollback')
        self.history.capture_text('rollback')
        self.history.search('rollback', both=True)
        self.direct('re-upgrade', new)
        ui.search()
        ui.screenshot('re-upgrade')
        self.history.check('re-upgrade')
        self.history.capture_text('re-upgrade')
        self.history.search('re-upgrade', both=True)
        record('silent', phase='re-upgrade', pid=self.proc.pid)


def test_installer():
    assert scenario in ('updater', 'overwrite', 'cancel', 'checksum', 'clean')
    fixture = Path(__file__).parent / 'window-fixture/target/debug/focus_probe.exe'
    with ui.session('installer', fixture, evidence.name):
        test = Installer()
        try:
            test.run()
            record('pass')
        except Exception:
            if test.proc and test.proc.is_running() and ui.active():
                ui.screenshot('failure')
                items = ui.desktop().FindAll(4, ui.client.CreateTrueCondition())
                for i in range(min(150, items.Length)):
                    item = items.GetElement(i)
                    if not item.CurrentIsOffscreen:
                        print('UI', item.CurrentControlType, item.CurrentName[:80],
                              item.CurrentHasKeyboardFocus)
            raise
        finally:
            test.stop('cleanup')


def wait(title, fn, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            value = fn()
            if value:
                return value
        except (FileNotFoundError, sqlite3.OperationalError, psutil.NoSuchProcess):
            pass
        time.sleep(.2)
    raise TimeoutError(title)


def read(db, sql, *args):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        return conn.execute(sql, args).fetchall()


def capture(version, index, exe, history, data):
    db = data / "clipkeep.db"
    log = data / "hotkey-diagnostics.log"

    def ready():
        if b"hook-installed" not in log.read_bytes() or not db.is_file():
            return
        matching = [p for p in psutil.process_iter(["name", "exe"])
                    if p.info["name"] == exe.name and p.info["exe"] and Path(p.info["exe"]) == exe]
        if len(matching) == 1:
            return matching[0]

    proc = wait("application startup", ready, 80)
    print("START", index, version, proc.pid)
    try:
        time.sleep(1)
        marker = f"ClipFerry {mode} #{index} v{version} 保留历史"
        def open_clipboard():
            try:
                win32clipboard.OpenClipboard()
                return True
            except pywintypes.error:
                return False
        wait("clipboard", open_clipboard, 5)
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(marker, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        sql = "SELECT id,content,created_at,updated_at FROM clips WHERE delete_at IS NULL AND content=?"
        row, = wait("new capture", lambda: read(db, sql, marker))
        assert row[0] not in {old[0] for old in history}
        history.append(row)
        for item in history:
            assert read(db, sql, item[1]) == [item]
        assert read(db, "PRAGMA user_version") == [(6,)]
        assert read(db, "PRAGMA integrity_check") == [("ok",)]
        assert read(db, "PRAGMA foreign_key_check") == []
        assert read(db, "SELECT count(*) FROM image_ocr") == [(0,)]
        assert read(db, "SELECT count(*) FROM clips WHERE delete_at IS NULL") == [(len(history),)]
        print("PASS", mode, version, "preserved content, IDs and timestamps", [h[0] for h in history],
              "schema 6, OCR table, foreign_key_check empty, integrity_check ok")
    finally:
        proc.terminate()
        proc.wait(10)


def test_portable(root):
    dest = root / "app"
    data = dest / "data"
    assert not data.exists()
    data.mkdir(parents=True)
    (dest / "portable.flag").touch()
    (data / "hotkey-diagnostics.enabled").write_text("enabled")
    (data / "settings.json").write_text(json.dumps(dict(hotkey="ctrl+alt+v", checkUpdateOnStart=False)))
    exe = dest / "clipkeep.exe"
    history = []
    for i, version in enumerate([old, new, old, new]):
        (data / "hotkey-diagnostics.log").unlink(missing_ok=True)
        shutil.copyfile(public_exe(version, "portable"), exe)
        check(exe, version, f"clipkeep-{version}-windows-x64-portable.exe")
        assert version_of(exe) == version
        assert (dest / "portable.flag").is_file() and not (dest / "uninstall.exe").exists()
        manual = subprocess.Popen([str(exe), "--minimized"])
        capture(version, i, exe, history, data)
        manual.wait(timeout=10)
        time.sleep(1)
    print("PASS", mode, old, new, old, new)


if __name__ == '__main__':
    if mode == 'installer':
        import notes_qa as ui
        from upgrade_history import History
        test_installer()
    else:
        with tempfile.TemporaryDirectory(prefix='public-portable-', dir=tmp) as folder:
            test_portable(Path(folder).resolve())
