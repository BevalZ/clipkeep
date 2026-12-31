#!/bin/bash
# Only run on an ephemeral GitHub macOS runner, never on a developer desktop.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${RUNNER_OS:-} == macOS ]]
[[ $# == 1 && -d $1 ]]
plist="$1/Contents/Info.plist"
read_key() { /usr/libexec/PlistBuddy -c "Print :$1" "$plist"; }
[[ $(read_key CFBundleIdentifier) == com.clipkeep.clipboard ]]
[[ $(read_key LSMinimumSystemVersion) == 12.0 ]]
exe="$1/Contents/MacOS/$(read_key CFBundleExecutable)"
[[ -x $exe && ! -e ${exe%/*}/portable.flag && $(lipo -archs "$exe") == arm64 ]]
xcrun vtool -show-build "$exe" | grep -E 'minos 12\.0([.]0)?$'
swiftc native/tests/macos-window.swift -o "$RUNNER_TEMP/check-window"
db="$HOME/Library/Application Support/com.clipkeep.clipboard/clipkeep.db"
[[ ! -e $db ]]
pid=
stop_app() {
  if [[ -n $pid ]]; then
    kill "$pid" 2>/dev/null || true
    wait "$pid" || true
    pid=
  fi
}
trap stop_app EXIT
start_app() {
  "$exe" "$@" &
  pid=$!
  "$RUNNER_TEMP/check-window" "$pid" visible
  [[ -s $db ]]
}
start_app
stop_app
"$exe" --minimized &
pid=$!
sleep 2
"$RUNNER_TEMP/check-window" "$pid" hidden
"$exe" &
second=$!
for i in {1..50}; do
  kill -0 "$second" 2>/dev/null || break
  sleep 0.1
done
if kill -0 "$second" 2>/dev/null; then
  kill "$second"
  echo "A second process stayed alive" >&2
  exit 1
fi
wait "$second"
"$RUNNER_TEMP/check-window" "$pid" visible
stop_app
start_app
echo 'MAC-1/3 | arm64 app, initial panel, minimized login, single instance reopen, restart 5/5 | 3 remaining'
