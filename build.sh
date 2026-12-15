#!/bin/bash
# ワンセグ視聴.app を outputs/ に作る。必要なもの（このリポジトリには含めていません）:
#   work/player/VLC.app                         … VLC 3.0.x（arm64）。公式の dmg から取り出す
#   work/dth-2.0.0-aarch64-apple-darwin/        … i4M1k0SU/DTH10-series-driver の macOS 版リリース
#   work/pcast-dll/app/Cobalt/CoBDACom.dll      … BUFFALO 公式の PCastTV3 インストーラーから各自で取り出す
#   work/ariblib/                               … youzaka/ariblib（MIT）
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd)"
vlc="$root/work/player/VLC.app/Contents/MacOS"
app="$root/outputs/ワンセグ視聴.app"
[[ -d "$vlc/include" ]] || { echo "work/player/VLC.app が見つかりません" >&2; exit 1; }
mkdir -p "$app/Contents/MacOS"
cp "$root/work/Viewer-Info.plist" "$app/Contents/Info.plist"
clang -fobjc-arc -O2 -framework Cocoa -framework QuartzCore -I"$vlc/include" -L"$vlc/lib" -lvlc \
    -Wl,-rpath,"$vlc/lib" "$root/work/viewer.m" -o "$app/Contents/MacOS/OneSegViewer"
codesign --force --sign - "$app"
echo "作成しました: $app"
