"""Exercise the real, local SDK against a disposable ClipFerry desktop."""
import asyncio
from contextlib import asynccontextmanager, closing
from datetime import timedelta
from importlib.metadata import version
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

if not __debug__ or len(sys.argv) != 3:
    raise SystemExit("Run an isolated MCP smoke launcher with assertions enabled")

# -I omits the script directory. Import only the adjacent platform adapter.
sys.path.insert(0, str(Path(__file__).resolve().parent))
if sys.platform == "win32":
    import mcp_desktop_windows as desktop
elif sys.platform == "linux":
    import mcp_desktop_x11 as desktop
else:
    raise SystemExit("No isolated desktop adapter for this platform")
DATA = desktop.DATA
DB = DATA / "clipkeep.db"
SETTINGS = DATA / "settings.json"
TOOL = "history_read_selected"
TEXT = 'Offline sample "alpha"'
OTHER = "Unselected example"


def snapshot():
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT * FROM clips ORDER BY id").fetchall()


@asynccontextmanager
async def connect(bridge):
    params = StdioServerParameters(command=str(bridge), args=list(map(str, desktop.command(bridge)[1:])))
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
    result = subprocess.run(desktop.command(bridge), input=frames(messages),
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
    with subprocess.Popen(desktop.command(bridge),
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as client:
        try:
            client.stdin.write(frames(messages))
            client.stdin.flush()
            await desktop.activate("仅允许这一次")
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
        await desktop.until(lambda: desktop.control("仅允许这一次"), "confirmation")
        assert not call.done()
        if decision != "timeout":
            await desktop.activate(decision)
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
        await desktop.until(lambda: not desktop.control("仅允许这一次"), "stale confirmation after timeout", 2)


def offline(bridge):
    stopped = subprocess.run(desktop.command(bridge), capture_output=True, timeout=3)
    assert stopped.returncode == 3 and not stopped.stdout
    assert stopped.stderr.splitlines() == [b"clipferry-mcp: ClipFerry MCP is unavailable"]
    print("PASS disabled, bridge exit 3")


async def run(app):
    DATA.mkdir(parents=True)
    SETTINGS.write_text(json.dumps({"checkUpdateOnStart": False, "linuxLocalCapture": True}))
    async with desktop.launch(app, "还没有记录") as bridge:
        assert not desktop.endpoint() and not snapshot()
        offline(bridge)
        await desktop.toggle(True)
        for protocol in ("2025-06-18", "2025-11-25"):
            check_handshake(bridge, protocol)
        async with connect(bridge) as client:
            await read(client)
            await expect_error(client.call_tool("history_search", {"query": "fixture"}), -32602, "invalid_params")
            await expect_error(client.call_tool(TOOL, {"approved": True}), -32602, "invalid_params")
            print("PASS unsupported tool and extra argument -32602, same session")
            for text in [OTHER, TEXT]:
                desktop.capture(text)
                await desktop.until(lambda: desktop.control(text), "capture synthetic text")
            before = snapshot()
            assert len(before) == 2
            await desktop.select_text(TEXT)
            first = await read(client, "仅允许这一次")
            await read(client, "拒绝")
            await read(client, "timeout")
            assert first != await read(client, "仅允许这一次")
            await desktop.toggle(False)
            offline(bridge)
            await expect_error(client.list_tools(), -32000, "mcp_unavailable")
            await desktop.toggle(True)
            await expect_error(client.call_tool(TOOL, {}), -32000, "mcp_unavailable")
            print("PASS revoked session -32000 before and after re-enable")
        async with connect(bridge) as fresh:
            await read(fresh)
            await desktop.select_text(TEXT)
            await read(fresh, "仅允许这一次")
        await check_legacy(bridge)
        assert snapshot() == before
    async with desktop.launch(app, TEXT) as bridge:
        async with connect(bridge) as restarted:
            await read(restarted)
        assert snapshot() == before
        print("PASS restart keeps preference and data, forgets selection and approvals")
        await desktop.toggle(False)
        offline(bridge)
    assert snapshot() == before


async def reinstalled(app):
    before = snapshot()
    assert len(before) == 2 and json.loads(SETTINGS.read_text())["mcpEnabled"] is False
    async with desktop.launch(app, TEXT) as bridge:
        assert desktop.control(OTHER) and not desktop.endpoint()
        offline(bridge)
        await desktop.toggle(True)
        async with connect(bridge) as client:
            await read(client)
            await desktop.select_text(TEXT)
            await read(client, "拒绝")
        await desktop.toggle(False)
        offline(bridge)
    assert snapshot() == before
    print("PASS reinstall keeps data and disabled setting, no selection or approval reused")


if __name__ == "__main__":
    print("MCP Python SDK", version("mcp"))
    desktop.main(run if sys.argv[2] == "installed" else reinstalled)
    assert not desktop.endpoint() and json.loads(SETTINGS.read_text())["mcpEnabled"] is False
