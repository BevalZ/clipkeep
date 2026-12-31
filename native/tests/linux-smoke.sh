#!/bin/sh
# Never send keys or clipboard data to the caller's desktop.
set -eu
binary=$(realpath "${1:?pass an uninstrumented ClipFerry executable}")
test -x "$binary"
test ! -f "$(dirname "$binary")/portable.flag"
root=$(mktemp -d)
trap 'rm -rf "$root" 2>/dev/null || { sleep .3; rm -rf "$root"; }' EXIT
mkdir -m 700 "$root/run"
env -i HOME="$root" PATH="$PATH" LANG=C.UTF-8 LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}" \
    XDG_CONFIG_HOME="$root/config" XDG_DATA_HOME="$root/data" XDG_CACHE_HOME="$root/cache" \
    XDG_RUNTIME_DIR="$root/run" XDG_SESSION_TYPE=x11 GDK_BACKEND=x11 NO_AT_BRIDGE=1 \
    WESTON_MODULE_MAP="${WESTON_MODULE_MAP:-}" WESTON_DATA_DIR="${WESTON_DATA_DIR:-/usr/share/weston}" \
    GIO_USE_VFS=local GTK_USE_PORTAL=0 xvfb-run -a -s '-screen 0 1280x800x24 -nolisten tcp' \
    dbus-run-session -- /usr/bin/python3 -Bu "$(dirname "$0")/linux_smoke.py" "$binary" "${2:-default}"
