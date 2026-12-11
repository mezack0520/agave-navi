# event-monitor 2026-12-12

- audit.py: urgent 0。悪化なし(作業後の手元実行、daily と sync-events を pull 済み)
- data-integrity-check.py: errors 0 / warnings 0
- build-health-mail(手元): 0件(send=False)
- info: organizer_post_span_differs 1件(togetoshika。12/11 に reviewed 済み、定休日営業の案内)、series_organizer_ig_conflict 4件(いずれも終了済みの回、前日から変化なし)
- sync-events(今朝の3件): REJECT なし。enrich はアグリゲータと別頁を SKIP-ALL で弾き、値の書き換えなし
- 直した不整合: なし。pending-judgments への積み増し: なし
- 恒久化: CDN の画像 URL を写し間違えると `URL signature mismatch` になる件をプレイブック §3.7 に1行足した
- site-health-check は前回 12/07 から5日・土曜のため今回は対象外
- mail-request.json を push(日次メールの合図)
