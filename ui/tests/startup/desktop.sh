#!/bin/sh
# Only send synthetic keys to a private X11 server and private DBus session.
set -eu
scratch=$(mktemp -d "$1/profile.XXXXXXXX")
export HOME="$scratch" P2_ISOLATED=1
# Keep the isolated profile with the raw samples for inspection.
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" XDG_RUNTIME_DIR="$HOME/run"
mkdir -m700 "$XDG_RUNTIME_DIR"
unset WAYLAND_DISPLAY SESSION_MANAGER DBUS_SESSION_BUS_ADDRESS
export GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 NO_AT_BRIDGE=1 WEBKIT_DISABLE_DMABUF_RENDERER=1
dbus-run-session -- xvfb-run -a -s '-screen 0 1280x800x24 -dpi 96 -nolisten tcp' \
    /usr/bin/python3 -Bu "$(dirname "$0")/desktop.py" "$@"
