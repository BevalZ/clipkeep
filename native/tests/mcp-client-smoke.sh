#!/bin/bash
# Use a dedicated Python environment with the MCP SDK and system PyGObject.
set -euo pipefail
app=$(realpath "${1:?pass clipkeep or a ClipFerry AppImage}")
test -x "$app"
if [[ "$app" != *.AppImage ]]; then
    test -x "$(dirname "$app")/clipferry-mcp"
    test ! -e "$(dirname "$app")/portable.flag"
fi
python=$(command -v python3)
testfile=$(realpath "$(dirname "$0")/mcp_client_smoke.py")
if (( $# == 1 )); then
    root=$(mktemp -d /tmp/clipferry-mcp.XXXXXXXX)
    trap 'rm -rf "$root"' EXIT
    phase=installed
    isolate=(unshare --user --map-current-user --net)
else
    # The disposable package runner provides a network namespace before dropping
    # privileges, so FUSE can mount the AppImage without a nested user namespace.
    [[ $# == 3 && ($2 == installed || $2 == reinstalled) ]]
    phase=$2
    root=$(realpath "$3")
    [[ "$root" =~ ^/tmp/clipferry-mcp\.[[:alnum:]]{8}$ && -O "$root" && -d "$root" ]]
    "$python" -I -c 'import socket, sys; sys.exit([n for _, n in socket.if_nameindex()] != ["lo"])'
    isolate=()
fi
[[ -d "$root/run" ]] || mkdir -m 700 "$root/run"
# Do not inherit the current display, bus, clipboard, home, credentials or proxy.
env -i HOME="$root" PATH="$PATH" LANG=C.UTF-8 \
    XDG_CONFIG_HOME="$root/config" XDG_DATA_HOME="$root/data" XDG_CACHE_HOME="$root/cache" \
    XDG_RUNTIME_DIR="$root/run" XDG_SESSION_TYPE=x11 GDK_BACKEND=x11 GIO_USE_VFS=local GTK_USE_PORTAL=0 \
    LIBGL_ALWAYS_SOFTWARE=1 WEBKIT_DISABLE_DMABUF_RENDERER=1 \
    "${isolate[@]}" xvfb-run -a -s '-screen 0 1280x800x24 -nolisten tcp' \
    dbus-run-session -- "$python" -Iu "$testfile" "$app" "$phase"
