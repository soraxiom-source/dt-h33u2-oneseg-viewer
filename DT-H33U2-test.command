#!/bin/bash
set -euo pipefail
umask 077

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tools="$root/work/dth-2.0.0-aarch64-apple-darwin"
dll="$root/work/pcast-dll/app/Cobalt/CoBDACom.dll"
vlc="$root/work/player/VLC.app"
channel="${1:-}"
program="${2:-first}"

if [[ "$channel" == --help ]]; then
    printf '使用方法: %s [UHF物理チャンネル 13〜62] [サービスID]\n省略時は受信局を自動検索して15秒録画します。\n' "$0"
    exit 0
fi

fail() { printf '%s\n' "$*" >&2; exit 1; }
if [[ -n "$channel" ]] && ! [[ "$channel" =~ ^(1[3-9]|[2-5][0-9]|6[0-2])$ ]]; then
    fail 'チャンネルはリモコン番号ではなく、13〜62のUHF物理チャンネルで指定してください。'
fi
if [[ "$program" != first ]] && ! [[ "$program" =~ ^[0-9]+$ ]]; then
    fail 'サービスIDは10進数で指定してください。'
fi
[[ -x "$tools/dth" && -x "$tools/dth10-diag" && -f "$dll" ]] ||
    fail '作業フォルダにMac用ドライバまたは純正DLLが見つかりません。'

serial="$(/usr/sbin/ioreg -r -n 'DT-H33/U2' -d 1 -w0 |
    /usr/bin/awk -F '"' '$2 == "kUSBSerialNumberString" { print $4 }')"
[[ -n "$serial" ]] || fail 'DT-H33/U2が見つかりません。USBを接続して再実行してください。'
[[ "$serial" != *$'\n'* ]] || fail 'DT-H33/U2が複数台見つかりました。試す1台だけを接続してください。'

runs="$root/outputs/DT-H33U2-tests"
/bin/mkdir -p "$runs"
run="$(/usr/bin/mktemp -d "$runs/試験-XXXXXX")"
printf 'ログと録画の保存先: %s\n' "$run"

if [[ -z "$channel" ]]; then
    printf '地デジの物理チャンネル13〜52を検索します。1〜2分かかります。\n'
    "$tools/dth10-diag" --serial "$serial" scan --first 13 --last 52 --wait-ms 1800 \
        2>&1 | /usr/bin/tee "$run/scan.log"
    channel="$(/usr/bin/awk '
        $1 == "ch" && $5 == "lock" && $7 == "sync" && $8 >= 9 {
            if (!found || $10 > best) { found = 1; best = $10; channel = $2 }
        }
        END { if (found) print channel }
    ' "$run/scan.log")"
    [[ -n "$channel" ]] || fail '放送波にロックできませんでした。地デジのアンテナ線とscan.logを確認してください。'
fi

recording="$run/ch${channel}.ts"
printf '物理 %sch を通常モードで15秒録画します。\n' "$channel"
if ! "$tools/dth" tune --serial "$serial" --channel "$channel" --mode device \
        --program "$program" --app-keys "$dll" --no-state --duration 15 \
        --output "$recording" -v 2>&1 | /usr/bin/tee "$run/tune.log"; then
    fail "録画コマンドが失敗しました。詳細: $run/tune.log"
fi
[[ -s "$recording" ]] ||
    fail "0バイトでした。B-CASの有無と認証・受信状態を確認できるログ: $run/tune.log"

# A regular TS sync byte across six 188-byte packets distinguishes TS from
# empty output and unrelated data. Successful audio/video decoding is separate.
if ! /usr/bin/perl -e '
    open my $file, "<:raw", $ARGV[0] or exit 1;
    my $data = "";
    read($file, $data, 188 * 7) >= 188 * 6 or exit 1;
    for my $offset (0 .. 187) {
        next if $offset + 188 * 5 >= length($data);
        my $valid = 1;
        for my $packet (0 .. 5) {
            $valid = 0 if substr($data, $offset + 188 * $packet, 1) ne "\x47";
        }
        exit 0 if $valid;
    }
    exit 1;
' "$recording"; then
    fail "出力はありましたが、先頭でMPEG-TSの同期を確認できませんでした: $recording"
fi
printf 'MPEG-TSを取得しました（%sバイト）。映像と音声はプレーヤーで確認してください。\n%s\n' \
    "$(/usr/bin/stat -f '%z' "$recording")" "$recording"
if [[ -d "$vlc" ]]; then
    /usr/bin/open -a "$vlc" "$recording"
elif [[ -d /Applications/VLC.app ]]; then
    /usr/bin/open -a /Applications/VLC.app "$recording"
else
    printf 'VLCが見つかりません。上のTSファイルを対応プレーヤーで開いてください。\n'
fi
