#!/bin/bash
# macos/build.sh macOS-CLI-ZIP fresh-output-directory
set -euo pipefail
npm run build
zip=$1
out=$2
[[ ! -e "$out" ]] || { echo "Choose a new output directory." >&2; exit 1; }
[[ "$(shasum -a 256 "$zip" | cut -d ' ' -f 1)" == 30192d692c95eb400c7c51d470151870d89b3beab979c8c601466bd61bbe0180 ]] || { echo "Expected FORM 0.4.6 macOS arm64 ZIP" >&2; exit 1; }
app="$out/FORM.app"
res="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$res" "$out/FORM.iconset"
export CLANG_MODULE_CACHE_PATH="${TMPDIR:-/tmp}/form-swift-build/ModuleCache"
swiftc -swift-version 5 -target arm64-apple-macosx14.0 -O macos/main.swift -o "$app/Contents/MacOS/FORM"
swiftc -swift-version 5 macos/Icon.swift -o "$out/DrawIcon"
"$out/DrawIcon" "$out/FORM.iconset"
iconutil -c icns "$out/FORM.iconset" -o "$res/FORM.icns"
cp macos/Info.plist "$app/Contents/"
/usr/bin/ditto -x -k "$zip" "$out/CLI"
mkdir -p "$res/Studio"
for name in vendor surfaces Three-LICENSE.txt fflate-LICENSE.txt; do
    ditto "$out/CLI/FORM/$name" "$res/Studio/$name"
done
cp View.html form_memory.py form_progress.py start.py convert.py mesh.py render.py studio.py studio_cli.py photo_worker.py preservation.py ai_worker.py ai_check.py setup_ai.py ai-files.json macos/blender.sh "$res/Studio/"
plutil -lint "$app/Contents/Info.plist"
codesign --sign - --identifier com.yeyiwon.form.studio "$app"
codesign --verify --strict --deep --verbose=1 "$app"
ditto -c -k --keepParent "$app" "$out/FORM-Setup-macOS-arm64.zip"
(cd "$out" && shasum -a 256 FORM-Setup-macOS-arm64.zip > FORM-Setup-macOS-arm64.zip.sha256)
