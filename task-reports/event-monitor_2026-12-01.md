# event-monitor 2026-12-01

## 監査
- audit.py: urgent 0。info は前日比で organizer_unlisted_dates 1、organizer_unlisted_rejected_post 1、coverage_gap_stale 2 が新規。
- data-integrity-check.py: events 850、errors 0、warnings 0。
- coverage_gap_stale 2(オキボタ with 緑ノ風 2027、PLANTS FES vol.5)は朝の回が掲載済み。次の巡回で消える。

## 直したこと
- @greensnap.jp DgW9RZ0EwK9(HAMACHO MIDORI MARKET 12/5)が取りこぼし候補に残っていた。
  原因: 朝の回が見送り hamacho-midori-market-2026-12 の理由に 12/01 の見直しと投稿を書き足したが、decided/revisitedOn が古く、監査が「写しより前の見送り」と判定していた。
  - rejected-events.json: hamacho-midori-market-2026-12 の revisitedOn を 2026-12-01、gunma-dai4-koukankai-2026-09 に revisitedOn 2026-11-16(理由に書いた見直し日)。
  - audit.py: 写しの前後判定を max(decided, revisitedOn) に変更。
  - 検査追加 `rejected_touch_undated`(info): 理由に「YYYY-MM-DD に」と書き足した見直し日が decided/revisitedOn より新しい見送り。修正前データで2件、修正後0件を確認。
  - プレイブック §3.3 見送りの記録に1行追加。
- log-fix に fixed で記録。

## 未対応
- なし。needs_browser の未処理 0。pending-judgments の追加なし。

## 終了
- mail-request.json を push(日次メールの合図)。
