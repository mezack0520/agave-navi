# event-monitor 2026-12-08

- audit.py: 悪化 venue_slug_romaji_candidates 0→2(ビバモール本庄、ボタらいふ)。原因は同じ回の agave-event-update の掲載で会場が3件目になったこと(§3.2・§3.5 の手順を飛ばした)
  → sitelib の _VENUE_ROMAJI_RAW に viva-mall-honjo・botalife、旧 slug を _VENUE_REDIRECTS_RAW に足し、build-all で再生成。venue_redirect 46頁
- data-integrity-check.py: errors 0 / warnings 0
- 終わった回が tbd のまま(past_tbd_status): agave-event-update で plant-freaks-4th-2026 を直して 0
- build-health-mail: 「判断が必要」「残っていること」なし。反映5件
- pending-judgments: 追加・解消なし
- request-run.py mail で mail-request.json を push(日次メールの合図)
