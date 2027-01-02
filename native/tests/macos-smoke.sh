#!/bin/bash
# Only run on an ephemeral GitHub macOS runner, never on a developer desktop.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${RUNNER_OS:-} == macOS ]]
[[ ( $# == 1 || $# == 2 ) && -d $1 ]]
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

# Test the running app, not just NSPasteboard access in a library test.
offer="$RUNNER_TEMP/offer"
[[ -x $offer ]]
rows() { sqlite3 -readonly -cmd '.timeout 1000' "$db" "SELECT count(*) FROM clips WHERE $1"; }
expect_copy() {
  for i in {1..25}; do
    if [[ $(rows "$1") == 1 ]]; then return; fi
    sleep 0.1
  done
  echo "Expected synthetic clipboard record was not captured" >&2
  exit 1
}
printf '%s' 'fixture-before-opt-in' | pbcopy
sleep 0.6
[[ $(rows '1') == 0 ]]
stop_app
settings="${db%/*}/settings.json"
printf '%s' '{"macLocalCapture":true,"captureImages":true,"checkUpdateOnStart":false}' > "$settings"
start_app
sleep 0.5
"$offer" protected
sleep 0.6
[[ $(rows '1') == 0 ]]
if [[ $("$offer" check) == legacy ]]; then
  printf '%s' '拾贴 CI example' | LC_ALL=en_US.UTF-8 pbcopy
  expect_copy "kind='text' AND content='拾贴 CI example' AND use_count=1"
  "$offer" png
  expect_copy "kind='image' AND width=32 AND height=32 AND use_count=1"
  [[ $(rows '1') == 2 ]]
  echo 'MAC-2 | opt-out, protected copy, external text and PNG 4/4 | 4 remaining'
else
  echo 'MAC-2 | opt-out and protected copy 2/2 | per-app consent pending on hardware'
fi
stop_app
printf '%s' '{"macLocalCapture":false,"checkUpdateOnStart":false}' > "$settings"

# Same-version replacement and rollback. Use the fresh runner profile exclusively.
work=$(mktemp -d "$RUNNER_TEMP/clipferry.XXXXXXXX")
mkdir "$work/Applications" "$work/mount"
app=$1
original_exe=$exe
installed="$work/Applications/${app##*/}"
images=${2:-"$work/internal"}
bash scripts/package-macos.sh "$app" "$images"
hdiutil attach -quiet -readonly -nobrowse -mountpoint "$work/mount" "$images"/*.dmg
trap 'stop_app; hdiutil detach -quiet "$work/mount"' EXIT
[[ $(readlink "$work/mount/Applications") == /Applications ]]
ditto "$work/mount/${app##*/}" "$installed"
if [[ $# == 2 ]]; then
  codesign --verify --deep --strict --verbose=2 "$installed"
fi
hdiutil detach -quiet "$work/mount"
trap stop_app EXIT
exe="$installed/Contents/MacOS/$(read_key CFBundleExecutable)"
cmp "$original_exe" "$exe"

# Preserve a pinned text, a grouped PNG and its searchable text across both paths.
data=${db%/*}
hash=$(printf 'a%.0s' {1..64})
mkdir -p "$data/images/aa"
cp native/icons/32x32.png "$data/images/aa/$hash.png"
sqlite3 -bail "$db" <<SQL
INSERT INTO clipboard_groups(id,name,created_at) VALUES(41,'CI group',1);
INSERT INTO clips(id,kind,content,hash,created_at,updated_at,pinned,pinned_at)
VALUES(42,'text','CI text','mock-text',1,1,1,1);
INSERT INTO clips(id,kind,content,hash,created_at,updated_at,group_id,width,height,size)
VALUES(43,'image','$hash.png','$hash',2,2,41,32,32,1024);
INSERT INTO image_ocr(clip_id,body) VALUES(43,'CI OCR');
SQL
check_history() {
  [[ $(sqlite3 -readonly "$db" "SELECT content FROM clips WHERE id=42 AND pinned=1") == 'CI text' ]]
  [[ $(sqlite3 -readonly "$db" "SELECT body FROM clips JOIN image_ocr ON clip_id=clips.id JOIN clipboard_groups g ON g.id=group_id WHERE clips.id=43 AND g.name='CI group'") == 'CI OCR' ]]
  cmp native/icons/32x32.png "$data/images/aa/$hash.png"
}
start_app
stop_app
check_history
mv "$installed" "$work/previous.app"
ditto "$app" "$installed"
start_app
stop_app
check_history
mv "$installed" "$work/replacement.app"
mv "$work/previous.app" "$installed"
start_app
stop_app
check_history
rm -rf "$installed"
check_history
echo 'MAC-5 | verify, mount and copy, installed launch, replacement, rollback, uninstall retention 6/6 | 1 remaining'
