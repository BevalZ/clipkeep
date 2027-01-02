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
        assert SOCKET.stat().st_mode & 0o777 == 0o600
        assert SOCKET.parent.stat().st_mode & 0o777 == 0o700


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
    params = StdioServerParameters(command=bridge, args=["--stdio", "--socket", str(SOCKET)])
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
    assert not DATA.exists()


async def run(app, bridge):
    DATA.mkdir(parents=True)
    # Capture two synthetic rows from the private X server, never from the host.
    (DATA / "settings.json").write_text(json.dumps({"checkUpdateOnStart": False, "linuxLocalCapture": True}))
    print("MCP Python SDK", version("mcp"), "isolated X11, network namespace, fresh profile")
    with process(app) as desktop:
        await until(lambda: control("还没有记录"), "empty history", 12)
        assert not SOCKET.exists() and not snapshot()
        offline(bridge)
        await toggle(True)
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
        assert snapshot() == before
        await activate("设置")
        await activate("退出拾贴")
        assert desktop.wait(timeout=5) == 0
    with process(app):
        await until(lambda: control(TEXT), "restarted panel", 12)
        async with connect(bridge) as restarted:
            await read(restarted)
        assert snapshot() == before
        print("PASS restart keeps preference and data, forgets selection and approvals")
        await toggle(False)
        offline(bridge)


if __name__ == "__main__":
    check_isolation()
    with process("/usr/lib/at-spi2-registryd"), process("xfwm4", "--compositor=off"):
        time.sleep(.85)
        asyncio.run(run(*sys.argv[1:]))
