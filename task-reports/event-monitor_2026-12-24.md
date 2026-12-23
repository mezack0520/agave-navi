# event-monitor 2026-12-24

- data-integrity-check: events 1019、errors 0、warnings 0
- audit: urgent 0。悪化なし。解消は cancel_watch_undecodable 1件(矢吹町の広報誌 PDF)
- 機械的に直した不整合: venue_key_split 3件、venue_slug_romaji_candidates 3件、series_organizer_ig_missing 1件(green-base-awaji-2026)、organizer_unlisted_dates 1件(ISHECOLLE の休業案内)
- 足した検査: organizer_reschedule_unapplied。直す前のデータで Collect Plants の1件だけが出て、直した後は0件
- 開催直前で主催を API で読めない回: @ku.t.m.23(12/25)と @plants_ring2980(12/26)のプロフィールに中止・時短の告知なし。organizerIg の無い IIMONO REVOLUTION は開催中
- site-health-check: 対象日でない(前回 12-21)
- pending-judgments: 0件
- 日次メールの合図: request-run.py mail を実行して push
- メールに出た公式リンク切れ1件(GreenSnapMarche YOKOHAMA 2027、403): 手元の HEAD・GET は 200。CI からだけの 403 なので掲載はそのまま
- メール送信を確認(lastMailedOn 2026-12-24)。clone 削除済み
