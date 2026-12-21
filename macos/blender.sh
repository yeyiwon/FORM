#!/bin/bash
# Print only the selected application bundle to stdout. No system install.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
root="$HOME/Library/Application Support/FORM"
name=blender-5.2.6-macos-arm64
expected=443a85db32d012141f7420a656f6eea6199a93e29fa32d306de087bb4b48abde
valid() {
  [[ -x "$1/Contents/MacOS/Blender" && -x "$1/Contents/Resources/5.2/python/bin/python3.13" ]] &&
  /usr/bin/codesign --verify --strict --deep -R='anchor apple generic and identifier "org.blenderfoundation.blender" and certificate leaf[subject.OU] = "68UA947AUU"' "$1" 2>/dev/null
}
for app in "$root/$name/Blender.app" /Applications/Blender.app "$HOME/Applications/Blender.app"; do
  if valid "$app"; then printf '%s\n' "$app"; exit 0; fi
done
if [[ -e "$root/$name" ]]; then echo 'FORM_BLENDER_DAMAGED' >&2; exit 1; fi
mkdir -p "$root"
disk="$root/$name.dmg"
digest() { [[ -f "$disk" ]] && [[ "$(shasum -a 256 "$disk" | cut -d ' ' -f 1)" == "$expected" ]]; }
if ! digest; then
  echo FORM_BLENDER_DOWNLOAD >&2
  url="https://download.blender.org/release/Blender5.2/$name.dmg"
  download() {
    curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 30 --max-time 1500 "$@" -o "$disk.partial" "$url"
  }
  if [[ -s "$disk.partial" ]]; then download -C - || download; else download; fi
  if [[ "$(shasum -a 256 "$disk.partial" | cut -d ' ' -f 1)" != "$expected" ]]; then
    mv "$disk.partial" "$disk.invalid.$(uuidgen)"
    echo FORM_CHECKSUM_ERROR >&2; exit 1
  fi
  if [[ -e "$disk" ]]; then mv "$disk" "$disk.invalid.$(uuidgen)"; fi
  mv "$disk.partial" "$disk"
fi
echo FORM_BLENDER_INSTALL >&2
work=$(mktemp -d "$root/unpack.XXXXXXXX")
mount="$work/volume"
mkdir "$mount" "$work/engine"
attached=no
cleanup() {
  if [[ "$attached" == yes ]]; then hdiutil detach "$mount" -quiet || return; fi
  rmdir "$mount" "$work" 2>/dev/null || true
}
trap cleanup EXIT
hdiutil attach -readonly -nobrowse -noautoopen -mountpoint "$mount" "$disk" -quiet
attached=yes
valid "$mount/Blender.app" || { echo FORM_BLENDER_SIGNATURE >&2; exit 1; }
ditto "$mount/Blender.app" "$work/engine/Blender.app"
valid "$work/engine/Blender.app" || { echo FORM_BLENDER_SIGNATURE >&2; exit 1; }
mv "$work/engine" "$root/$name"
printf '%s\n' "$root/$name/Blender.app"
