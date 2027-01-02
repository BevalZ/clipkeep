"""Real, offline SDK + desktop. Run only through mcp-client-smoke.sh."""
import asyncio
from contextlib import asynccontextmanager, closing, contextmanager
from datetime import timedelta
from importlib.metadata import version
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time

import gi
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi

ROOT = Path.home()
DATA = ROOT / "data/com.clipkeep.clipboard"
SOCKET = DATA / "mcp/clipferry.sock"
DB = DATA / "clipkeep.db"
SETTINGS = DATA / "settings.json"
TOOL = "history_read_selected"
TEXT = 'Offline sample "alpha"'
OTHER = "Unselected example"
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


def snapshot():
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT * FROM clips ORDER BY id").fetchall()


async def select_text():
    row = await until(lambda: control(TEXT), "synthetic row")
    box = row.get_extents(Atspi.CoordType.SCREEN)
    assert box.width > 100 and box.height > 20
    subprocess.run(["xdotool", "keydown", "ctrl", "mousemove", str(box.x + 65),
                    str(box.y + box.height // 2), "click", "1", "keyup", "ctrl"],
                   timeout=3, check=True)
    await activate("提供给本机 MCP")
    await activate("取消多选 (Esc)")


@asynccontextmanager
async def connect(bridge):
    params = StdioServerParameters(command=str(bridge), args=["--stdio", "--socket", str(SOCKET)])
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        init = await asyncio.wait_for(client.initialize(), 5)
        assert init.protocolVersion == "2025-11-25" and init.capabilities.tools
        found = await asyncio.wait_for(client.list_tools(), 5)
        assert [t.name for t in found.tools] == [TOOL] and not found.nextCursor
        tool = found.tools[0]
        assert tool.annotations.readOnlyHint and tool.outputSchema
        assert tool.inputSchema["properties"]["limit"]["maximum"] == 10
        print("PASS initialize", init.protocolVersion, "initialized + tools/list", TOOL)
        yield client


def frames(messages):
    return b"".join(json.dumps({"jsonrpc": "2.0", **m}).encode() + b"\n" for m in messages)


def check_handshake(bridge, protocol):
    params = {"protocolVersion": protocol, "capabilities": {},
              "clientInfo": {"name": "offline", "version": "1"}}
    messages = [
        {"id": 1, "method": "initialize", "params": params},
        {"id": 2, "method": "tools/list"},
        {"method": "notifications/initialized"},
        {"id": 3, "method": "tools/list"},
    ]
    result = subprocess.run([bridge, "--stdio", "--socket", SOCKET], input=frames(messages),
                            capture_output=True, check=True, timeout=5)
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3]
    assert replies[0]["result"]["protocolVersion"] == protocol
    error = replies[1]["error"]
    assert (error["code"], error["message"]) == (-32000, "not_initialized")
    tool, = replies[2]["result"]["tools"]
    assert tool["name"] == TOOL and tool["inputSchema"] and tool["outputSchema"]
    print("PASS", protocol, "notification required, no reply, only read tool")


async def check_legacy(bridge):
    messages = [
        {"id": 1, "method": "initialize", "params": {}},
        {"id": 2, "method": "tools/call", "params": {"name": TOOL}},
    ]
    with subprocess.Popen([bridge, "--stdio", "--socket", SOCKET],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as client:
        try:
            client.stdin.write(frames(messages))
            client.stdin.flush()
            await activate("仅允许这一次")
            out, _ = client.communicate(timeout=5)
            assert client.returncode == 0
        finally:
            if client.poll() is None:
                client.kill()
    init, call = map(json.loads, out.splitlines())
    assert init["result"]["protocolVersion"] == "2026-07-28"
    item, = call["result"]["items"]
    assert set(item) == {"itemRef", "text"} and item["text"] == TEXT
    print("PASS legacy initialize, separate approval, result.items")


async def expect_error(request, code, message):
    try:
        await asyncio.wait_for(request, 5)
    except McpError as error:
        assert (error.error.code, error.error.message) == (code, message)
    else:
        raise AssertionError("expected protocol error")


async def read(client, decision=None):
    start = time.monotonic()
    call = asyncio.create_task(client.call_tool(
        TOOL, {"limit": 1}, read_timeout_seconds=timedelta(seconds=67)))
    if decision:
        await until(lambda: control("仅允许这一次"), "confirmation")
        assert not call.done()
        if decision != "timeout":
            await activate(decision)
    result = await asyncio.wait_for(call, 68 if decision == "timeout" else 5)
    elapsed = time.monotonic() - start
    assert len(result.content) == 1 and result.content[0].type == "text"
    if decision == "仅允许这一次":
        assert not result.isError and result.structuredContent == json.loads(result.content[0].text)
        item, = result.structuredContent["items"]
        assert set(item) == {"itemRef", "text"} and item["text"] == TEXT
        assert item["itemRef"].startswith("item-")
        print("PASS approved once, structured and text results match, selected row only")
        return item["itemRef"]
    assert result.isError and result.structuredContent is None
    assert result.content[0].text == "mcp_unavailable"
    print("PASS", decision or "empty selection", f"{elapsed:.2f}s", "isError mcp_unavailable")
    if decision == "timeout":
        assert 59.9 <= elapsed < 67
        await until(lambda: not control("仅允许这一次"), "stale confirmation after timeout", 2)


def offline(bridge):
    stopped = subprocess.run([bridge, "--stdio", "--socket", SOCKET], capture_output=True, timeout=3)
    assert stopped.returncode == 3 and not stopped.stdout
    assert stopped.stderr == b"clipferry-mcp: ClipFerry MCP is unavailable\n"
    print("PASS disabled, bridge exit 3")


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


async def run(app):
    DATA.mkdir(parents=True)
    # Capture two synthetic rows from the private X server, never from the host.
    SETTINGS.write_text(json.dumps({"checkUpdateOnStart": False, "linuxLocalCapture": True}))
    async with launch(app, "还没有记录") as bridge:
        assert not SOCKET.exists() and not snapshot()
        offline(bridge)
        await toggle(True)
        for protocol in ("2025-06-18", "2025-11-25"):
            check_handshake(bridge, protocol)
        async with connect(bridge) as client:
            await read(client)
            await expect_error(client.call_tool("history_search", {"query": "fixture"}), -32602, "invalid_params")
            await expect_error(client.call_tool(TOOL, {"approved": True}), -32602, "invalid_params")
            print("PASS unsupported tool and extra argument -32602, same session")
            for text in [OTHER, TEXT]:
                subprocess.run(["xclip", "-selection", "clipboard", "-in"],
                               input=text.encode(), check=True, timeout=3)
                await until(lambda: control(text), "capture synthetic text")
            before = snapshot()
            assert len(before) == 2
            await select_text()
            first = await read(client, "仅允许这一次")
            await read(client, "拒绝")
            await read(client, "timeout")
            assert first != await read(client, "仅允许这一次")
            await toggle(False)
            offline(bridge)
            await expect_error(client.list_tools(), -32000, "mcp_unavailable")
            await toggle(True)
            await expect_error(client.call_tool(TOOL, {}), -32000, "mcp_unavailable")
            print("PASS revoked session -32000 before and after re-enable")
        async with connect(bridge) as fresh:
            await read(fresh)
            await select_text()
            await read(fresh, "仅允许这一次")
        await check_legacy(bridge)
        assert snapshot() == before
    async with launch(app, TEXT) as bridge:
        async with connect(bridge) as restarted:
            await read(restarted)
        assert snapshot() == before
        print("PASS restart keeps preference and data, forgets selection and approvals")
        await toggle(False)
        offline(bridge)
    assert snapshot() == before


async def reinstalled(app):
    before = snapshot()
    assert len(before) == 2 and json.loads(SETTINGS.read_text())["mcpEnabled"] is False
    async with launch(app, TEXT) as bridge:
        assert control(OTHER) and not SOCKET.exists()
        offline(bridge)
        await toggle(True)
        async with connect(bridge) as client:
            await read(client)
            await select_text()
            await read(client, "拒绝")
        await toggle(False)
        offline(bridge)
    assert snapshot() == before
    print("PASS reinstall keeps data and disabled setting, no selection or approval reused")


if __name__ == "__main__":
    check_isolation()
    registry = next(p for p in (Path(d) / "at-spi2-registryd" for d in
                    ["/usr/lib", "/usr/libexec", "/usr/lib/at-spi2-core"]) if p.is_file())
    print("MCP Python SDK", version("mcp"), "isolated X11, network namespace,", sys.argv[2])
    with process(registry), process("xfwm4", "--compositor=off"):
        time.sleep(.85)
        operation = run if sys.argv[2] == "installed" else reinstalled
        asyncio.run(operation(Path(sys.argv[1])))
    assert not SOCKET.exists() and json.loads(SETTINGS.read_text())["mcpEnabled"] is False
