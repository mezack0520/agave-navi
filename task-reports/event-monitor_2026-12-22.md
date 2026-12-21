# event-monitor 2026-12-22

- data-integrity-check: events 949、errors 0、warnings 0
- audit: urgent は time_vs_organizer_post 2件(ボタパラの日程変更、vandaka の店の営業時間)を工程2で直して 0
- 機械的に直した不整合: series_organizer_ig_missing 3件(organizerIg を補完)
- 検査の修正: 時刻と会期の照合の誤読3種を sitelib で直し、自己テストを追加(内容は agave-event-update のレポート)
- organizer_unlisted_dates 1件: @ishecolle_shop の休業案内。見送りに記録
- pending-judgments: 0件
- 日次メールの合図: request-run.py mail を実行して push
