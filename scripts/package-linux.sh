#!/bin/sh
# Run from a Linux x64 host with UI dependencies installed.
set -eu
cd "$(dirname "$0")/../native"
umask 022
cli=../ui/node_modules/@tauri-apps/cli/tauri.js
node "$cli" build --no-bundle --ci "$@" -- --locked
# Debian requires an ASCII package name. Keep the app and launcher names localized.
node "$cli" bundle --ci "$@" --bundles deb \
    --config '{"productName":"clipkeep","bundle":{"linux":{"deb":{"desktopTemplate":"clipkeep.desktop"}}}}'
node "$cli" bundle --ci "$@" --bundles appimage
