# event-monitor 2026-12-19

- audit.py: urgent の悪化なし。メールに出る「残っていること」0件(time_vs_organizer_post 1件は agave-event-update が修正済み)
- data-integrity-check.py: events 937 / errors 0 / warnings 0
- 開催が前日〜2日後で主催を API で読めない回 7件: 6件は主催のプロフィールと最新投稿で開催予定のままを確認(ナチュラルフィンキーズ、山ルシェ、Nフェス、路地裏ボタニカル、草納め忘年会、多肉ビバマルシェ)。iimono-revolution は organizerIg なし
- 新しい不整合の類型なし(audit.py への追加なし)
- pending-judgments.json: 積み増し・消し込みなし
- request-run.py mail で mail-request.json を書いて push
