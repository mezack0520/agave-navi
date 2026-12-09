# event-monitor 2026-12-10

- data-integrity-check: events 903、errors 0、warnings 0
- audit(daily 取り込み後): 悪化 venue_slug_romaji_candidates 0→1(鶴仙園池袋店が今朝の O’plants POP UP で掲載3件目)。ほかの悪化なし
  - sitelib._VENUE_ROMAJI_RAW に 鶴仙園池袋店 → kakusen-en-ikebukuro、_VENUE_REDIRECTS_RAW に v-fb6f3f31 を足して build-all。再監査で 0、venue_redirect_broken 0
- 手元の build-health-mail(修正後): 残っている項目なし
- pending-judgments: 0件のまま
- 合図: request-run.py mail を push
