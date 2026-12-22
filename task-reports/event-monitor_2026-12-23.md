# event-monitor 2026-12-23

- data-integrity-check: events 956、errors 0、warnings 0
- audit: urgent 0。途中で出た desc_stale_year 1件(中止にした回の説明文に次回の年を書いた)は、その場で直した
- 機械的に直した不整合: series_organizer_ig_missing 1件、venue_key_split 1件(岐阜みどりのマルシェ 第2回)、tag_slug_romaji_candidates 1件
- 検査の修正: organizer_unlisted_dates が日程変更の告知の変更前の日を数えないようにした
- 手順の追加: 会場と個人が共催する回は、共催者も watch-seeds に足す(プレイブック §3.8)
- site-health-check: 対象日でない(前回 12-21)
- pending-judgments: 0件
- 日次メールの合図: request-run.py mail を実行して push
