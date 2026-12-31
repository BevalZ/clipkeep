"""Run the real stdio bridge against a synthetic, same-user Unix socket."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile


def frame(value):
    return json.dumps(value, separators=(",", ":")).encode() + b"\n"


def request(number, method, **params):
    return frame({"jsonrpc": "2.0", "id": number, "method": method, "params": params})


def exercise(command, listener, messages, replies=(), ready=True):
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env={}) as bridge:
        try:
            peer, _ = listener.accept()
            with peer, peer.makefile("rb") as source:
                peer.settimeout(3)
                peer.sendall(frame({"kind": "challenge", "challenge": "synthetic"}))
                assert json.loads(source.readline()) == {"kind": "auth", "challenge": "synthetic"}
                peer.sendall(frame({"kind": "ready", "ok": ready}))
                bridge.stdin.write(b"".join(messages))
                bridge.stdin.flush()
                for message, reply in zip(messages, replies):
                    assert source.readline() == message
                    peer.sendall(reply)
                output, errors = bridge.communicate(timeout=3)
                assert source.read(1) == b""  # rejected messages never reach the socket
                assert output == b"".join(replies)
                if not ready:
                    assert bridge.returncode == 3 and errors == b"clipferry-mcp: authentication failed\n"
                elif len(replies) < len(messages):
                    assert bridge.returncode == 2 and errors == b"clipferry-mcp: invalid message\n"
                else:
                    assert bridge.returncode == 0 and not errors
        finally:
            if bridge.poll() is None:
                bridge.kill()


def main(executable):
    with tempfile.TemporaryDirectory() as directory, socket.socket(socket.AF_UNIX) as listener:
        path = str(Path(directory) / "clipferry.sock")
        command = [executable, "--stdio", "--socket", path]
        missing = subprocess.run(command, capture_output=True, timeout=3, env={})
        assert missing.returncode == 3 and not missing.stdout
        assert missing.stderr == b"clipferry-mcp: ClipFerry MCP is unavailable\n"
        listener.bind(path)
        os.chmod(path, 0o600)
        listener.listen(1)
        listener.settimeout(3)
        messages = [
            request(1, "initialize"), request(2, "tools/list"),
            request(3, "tools/call", name="history_read_selected", arguments={"limit": 1}),
        ]
        replies = [
            frame({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2026-07-28"}}),
            frame({"jsonrpc": "2.0", "id": 2, "result": {"tools": [{"name": "history_read_selected"}]}}),
            frame({"jsonrpc": "2.0", "id": 3, "error": {"code": -32000, "message": "mcp_unavailable"}}),
        ]
        exercise(command, listener, messages, replies)
        exercise(command, listener, [], ready=False)
        for rejected in [
            request(4, "copy_clip", id=1),
            request(5, "tools/call", name="clipboard_write_text", arguments={"text": "private marker"}),
            request(6, "tools/call", name="history_read_selected", arguments={"approved": True}),
            b"x" * (64 * 1024 + 1) + b"\n",
        ]:
            exercise(command, listener, [rejected])
    print("MCP stdio smoke passed (7 cases)")


if __name__ == "__main__":
    main(sys.argv[1])
