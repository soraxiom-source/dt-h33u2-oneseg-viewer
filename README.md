# DT-H33/U2 One-Seg Viewer for Mac

Windows 専用の USB 地デジチューナー BUFFALO DT-H33/U2 を Apple Silicon の Mac につないで、ワンセグを見るための小さなアプリと、調べるときに使ったスクリプトです。

- 記事: [Windows専用チューナーDT-H33/U2のために、Mac用のワンセグ視聴アプリを作った](https://hack.soraxiom.com/dt-h33u2-oneseg-viewer-app/) ほか、SORAXIOM HACK の DT-H33/U2 の連載
- B-CAS カードは使いません。スクランブルのかかっていないワンセグ（部分受信）だけを扱います。

## 中身

| パス | 内容 |
|---|---|
| `work/viewer.m` | 視聴アプリ本体（Objective-C、libVLC で TS を再生）。チャンネル検索・局名・番組名の表示 |
| `work/guide.py` | チャンネル検索と、TS の SDT・EIT から局名と番組名を読む補助 |
| `work/usb-descriptors.c` | USB の記述子を読む調査用ツール |
| `DT-H33U2-test.command` | 受信局を探して15秒録画する試験スクリプト |
| `build.sh` | `outputs/ワンセグ視聴.app` を作る |
| `research/` | USB・UART を調べたときの Python スクリプト（Pico を使ったものを含む） |

## このリポジトリに含めていないもの

次のものは著作権・ライセンスの都合で含めていません。各自で入手して `work/` に置いてください。

| 置き場所 | 入手先 |
|---|---|
| `work/dth-2.0.0-aarch64-apple-darwin/` | [i4M1k0SU/DTH10-series-driver](https://github.com/i4M1k0SU/DTH10-series-driver)（MIT）の macOS 版リリース。チューナーを動かすユーザーモードのドライバー |
| `work/pcast-dll/app/Cobalt/CoBDACom.dll` | BUFFALO 公式の PCastTV3 インストーラー（BUFFALO のサポートページ）から取り出す。ドライバーが鍵として読み込む。**再配布はしないでください** |
| `work/player/VLC.app` | [VLC](https://www.videolan.org/vlc/) 3.0.x（arm64） |
| `work/ariblib/` | [youzaka/ariblib](https://github.com/youzaka/ariblib)（MIT） |

録画した TS（放送の中身）、受信できた局の一覧（住んでいる地域が分かる）、チューナーのシリアル番号も含めていません。シリアル番号は接続中の機器から自動で読みます。

## 作り方

```bash
./build.sh
open outputs/ワンセグ視聴.app
```

## 検証の状況

筆者の環境（MacBook Pro M2、簡易アンテナ）で、受信できた2局の表示と、局名・番組名の表示を確かめただけです。ほかの Mac・地域・アンテナでは確かめていません。作業フォルダの構成に依存していて、ほかの Mac へそのまま持っていく作りにはなっていません。

## ライセンス

MIT License（このリポジトリのコードのみ）。BUFFALO・DT-H33/U2 は各社の商標です。このリポジトリは BUFFALO とは関係ありません。
