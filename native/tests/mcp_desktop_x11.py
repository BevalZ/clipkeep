"""X11 controls for the offline MCP SDK checks."""
import asyncio
from contextlib import asynccontextmanager, contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi

ROOT = Path.home()
DATA = ROOT / "data/com.clipkeep.clipboard"
SOCKET = DATA / "mcp/clipferry.sock"
SWITCH = "本机 AI 接入（MCP）"


@contextmanager
def process(*args):
    child = subprocess.Popen(args)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=4)


async def until(probe, label, seconds=6):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := probe():
            return value
        await asyncio.sleep(.08)
    raise AssertionError(label)


def walk(node):
    if node is not None:
        yield node
        for i in range(node.get_child_count()):
            yield from walk(node.get_child_at_index(i))


def control(label):
    return next((node for node in walk(Atspi.get_desktop(0))
                 if (node.get_name() or "").startswith(label)), None)


async def activate(label):
    node = await until(lambda: control(label), "missing control: " + label)
    assert node.do_action(0), label
    await asyncio.sleep(.15)


async def toggle(enabled):
    await activate("设置")
    await activate(SWITCH)
    await until(lambda: SOCKET.is_socket() == enabled, "toggle endpoint")
    await activate("返回 (Esc)")
    if enabled:
        assert SOCKET.stat().st_uid == SOCKET.parent.stat().st_uid == os.getuid()
        assert SOCKET.stat().st_mode & 0o777 == 0o600
        assert SOCKET.parent.stat().st_mode & 0o777 == 0o700
    else:
        assert not SOCKET.exists()


async def select_text(text):
    row = await until(lambda: control(text), "synthetic row")
    box = row.get_extents(Atspi.CoordType.SCREEN)
    assert box.width > 100 and box.height > 20
    subprocess.run(["xdotool", "keydown", "ctrl", "mousemove", str(box.x + 65),
                    str(box.y + box.height // 2), "click", "1", "keyup", "ctrl"],
                   timeout=3, check=True)
    await activate("提供给本机 MCP")
    await activate("取消多选 (Esc)")


def check_isolation():
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Run mcp-client-smoke.sh with assertions enabled")
    assert ROOT.parent == Path("/tmp") and ROOT.name.startswith("clipferry-mcp.")
    assert os.environ["XDG_DATA_HOME"] == str(ROOT / "data")
    assert os.environ["XDG_RUNTIME_DIR"] == str(ROOT / "run")
    assert os.environ["GDK_BACKEND"] == "x11" and not os.getenv("WAYLAND_DISPLAY")
    assert [name for _, name in socket.if_nameindex()] == ["lo"]
    assert ROOT.stat().st_uid == os.getuid() and ROOT.stat().st_mode & 0o777 == 0o700
    assert sys.argv[2] in ("installed", "reinstalled")
    assert DATA.exists() == (sys.argv[2] == "reinstalled")


@asynccontextmanager
async def launch(app, label):
    with process(app) as desktop:
        await until(lambda: control(label), label, 18)
        proc = Path("/proc") / str(desktop.pid)
        executable = (proc / "exe").resolve(strict=True)
        if app.suffix == ".AppImage":
            env = (proc / "environ").read_bytes().split(b"\0")
            assert os.fsencode(f"APPIMAGE={app}") in env
            mount = executable.parents[2]
            assert os.fsencode(f"APPDIR={mount}") in env and mount.is_mount()
            assert executable == mount / "usr/bin/clipkeep"
            print("PASS AppImage launcher, mounted usr/bin/clipkeep + sibling bridge")
        else:
            assert executable == app
        bridge = executable.with_name("clipferry-mcp")
        assert bridge.resolve(strict=True) == bridge and os.access(bridge, os.X_OK)
        assert not executable.with_name("portable.flag").exists()
        yield bridge
        await activate("设置")
        await activate("退出拾贴")
        assert desktop.wait(timeout=8) == 0
        if app.suffix == ".AppImage":
            await until(lambda: not mount.is_mount(), "AppImage still mounted")
    await until(lambda: not control(label), "stale desktop")



def endpoint():
    return SOCKET.exists()


def command(bridge):
    return [bridge, "--stdio", "--socket", SOCKET]


def capture(text):
    subprocess.run(["xclip", "-selection", "clipboard", "-in"],
                   input=text.encode(), check=True, timeout=3)


def main(operation):
    check_isolation()
    registry = next(p for p in (Path(d) / "at-spi2-registryd" for d in
                    ["/usr/lib", "/usr/libexec", "/usr/lib/at-spi2-core"]) if p.is_file())
    print("isolated X11, network namespace,", sys.argv[2])
    with process(registry), process("xfwm4", "--compositor=off"):
        time.sleep(.85)
        asyncio.run(operation(Path(sys.argv[1])))
