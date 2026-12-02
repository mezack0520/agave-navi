# event-monitor 2026-12-03

## 監査
- audit.py: urgent 0(前回 12-02 も 0)。info は coverage_gap_stale 1(はみもろ 12/13、掲載済みで次の巡回で消える)。悪化なし、解消なし。
- data-integrity-check.py: errors 0 / warnings 0(862件)。
- build-health-mail.py: 反映2件(PUKUBOOK 巡回の修正。agave-event-update が記録済み)。残っている項目なし。
- needs_browser の未処理 0。pending-judgments.json の items 0。

## 直したこと
- events.json の修正なし(機械的に確定できる不整合なし)。

## 監査の拡張
- `tbd_start_near`(urgent)を追加。詳細未定(tbd)のまま開催10日前を切り、updatedAt と auto-fix-log の両方で7日以上見ていない回。
  詳細未定は日次メールに出ないため、会場の発表を見る契機が無かった。
  過去のデータで 2026-09-28 に botanical-botanical-fukuoka-2026-10(9/08 から手つかず)、
  2026-10-31 に masappe-taniku-2nd-anniversary-2026-11(10/10 から手つかず、会場は当日に埋まった)を検出。今日は0件。
  AUDIT_TODAY=2026-12-10 で botanical-style-fukuoka-minato-2026-12(10/08 から手つかず)が出る。12/09 から鳴る見込み。
- プレイブックの表の「詳細未定(TBD)」行を tbd_start_near の直し方に書き換えた。

## 日次メール
- `request-run.py mail --task event-monitor` で mail-request.json を書いて push。
