#!/bin/bash
# Create a read-only Apple Silicon disk image from the finished app bundle.
set -euo pipefail
[[ $# == 2 && -d "$1/Contents/MacOS" && $1 == *.app && $(uname -m) == arm64 ]]
app=$1
dest=$2
plist="$app/Contents/Info.plist"
key() { /usr/libexec/PlistBuddy -c "Print :$1" "$plist"; }
version=$(key CFBundleShortVersionString)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && $(key CFBundleIdentifier) == com.clipkeep.clipboard ]]
[[ $(key LSMinimumSystemVersion) == 12.0 && ! -e "$app/Contents/MacOS/portable.flag" ]]
[[ $(lipo -archs "$app/Contents/MacOS/$(key CFBundleExecutable)") == arm64 ]]
mkdir "$dest"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
ditto "$app" "$stage/${app##*/}"
ln -s /Applications "$stage/Applications"
name="clipkeep-$version-macos-arm64.dmg"
hdiutil create -quiet -volname ClipFerry -srcfolder "$stage" -fs HFS+ -format UDZO "$dest/$name"
(
  cd "$dest"
  hdiutil verify -quiet "$name"
  shasum -a 256 "$name" > SHA256SUMS
  shasum -a 256 -c SHA256SUMS
  printf 'arm64 %s bytes ' "$(stat -f %z "$name")"
  cat SHA256SUMS
)
