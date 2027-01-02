#!/bin/bash
# Use a dedicated Python environment with the MCP SDK and system PyGObject.
set -euo pipefail
app=$(realpath "${1:?pass the ClipFerry binary with its sibling clipferry-mcp}")
bridge=$(dirname "$app")/clipferry-mcp
test -x "$app" && test -x "$bridge" || exit 1
test ! -e "$(dirname "$app")/portable.flag"
python=$(command -v python3)
testfile=$(realpath "$(dirname "$0")/mcp_client_smoke.py")
root=$(mktemp -d /tmp/clipferry-mcp.XXXXXXXX)
trap 'rm -rf "$root"' EXIT
mkdir -m 700 "$root/run"
# Do not inherit the current display, bus, clipboard, home, credentials or proxy.
env -i HOME="$root" PATH="$PATH" LANG=C.UTF-8 \
    XDG_CONFIG_HOME="$root/config" XDG_DATA_HOME="$root/data" XDG_CACHE_HOME="$root/cache" \
    XDG_RUNTIME_DIR="$root/run" XDG_SESSION_TYPE=x11 GDK_BACKEND=x11 GIO_USE_VFS=local GTK_USE_PORTAL=0 \
    LIBGL_ALWAYS_SOFTWARE=1 WEBKIT_DISABLE_DMABUF_RENDERER=1 \
    unshare --user --map-current-user --net xvfb-run -a -s '-screen 0 1280x800x24 -nolisten tcp' \
    dbus-run-session -- "$python" -Iu "$testfile" "$app" "$bridge"
