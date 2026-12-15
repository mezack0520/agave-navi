# event-monitor 2026-12-16

- audit.py: urgent の増減なし。差分は coverage_gap_stale 0→5(今朝の巡回の候補5件を掲載・別名で片づけた分。次の巡回で消える)と、新規掲載4件による upcoming_no_image / eyecatch_backlog の増加のみ
- data-integrity-check.py: 925件、errors 0 / warnings 0
- 機械的に直した不整合: なし(agave-event-update で time_vs_organizer_post 1件を修正済み)
- pending-judgments.json: 0件のまま
- 恒久化: claim のコミットに skip ci を付けて daily が起きなかった件。プレイブック §1 の 5 に規則を足し、request-run.py が合図を書くたびに同じ注意を出すようにした
- 日次メールの合図: request-run.py mail を押した
