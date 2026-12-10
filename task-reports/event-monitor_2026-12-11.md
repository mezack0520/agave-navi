# event-monitor 2026-12-11

- data-integrity-check: events 911、errors 0、warnings 0
- audit(daily 取り込み後、作業前の朝の監査と比較): 悪化なし
  - 解消: coverage_gaps 3→0(掲載1・見送り2。巡回の後に処理した3件は coverage_gap_stale に移った)、organizer_unlisted_dates 1→0、eyecatch_candidates_pending 1→0
  - 開催予定で画像なし 71→76 は新規掲載8件(画像なしで入る)と今朝付けた3件の差し引き
  - organizer_post_span_differs(info)togetoshika は reviewed 済み。投稿が最新12件から外れるか会期を過ぎれば消える
- 手元の build-health-mail: 残っている項目なし(send=False。反映件数は health.yml が数える)
- pending-judgments: 0件
- 機械的に直した不整合: なし
- site-health-check: 前回 2026-12-07 から4日のため今日は実施なし
- 合図: request-run.py mail を push
