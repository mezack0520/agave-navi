# event-monitor 2026-12-13

- audit.py: 悪化なし。urgent 0件(手元。daily 取り込み後に再実行)
- data-integrity-check.py: 916件、errors 0 / warnings 0
- 直したもの
  - botanical-marche-kanazawa-2026(終了回): organizerIg・organizer を同じシリーズに合わせて補完(series_organizer_ig_missing)
- 確かめて据え置いたもの
  - togetoshika-grand-open-kanuma-2026-12: 主催 DgqrI1_g59m の 12/17 は定休日の臨時営業で、グランドオープンは 12/16(organizer_post_span_differs)
  - organizer_unlisted_dates: TaiShoDo 歳末セールは見送りに記録(priceAndPrizeOnly)。@yurinoki_succulent の 12/26 はタニトピア序章の中止連絡日
- pending-judgments: 追加・解消なし
- audit.py への検査の追加: なし(今日の不整合はいずれも既存の検査で出たもの)
- 工程4 site-health-check: 前回 12/07 から6日・月曜でないため実施せず
- 日次メールの合図: request-run.py mail を実行して push
