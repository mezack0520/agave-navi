# event-monitor 2026-12-15

- data-integrity-check: events 921、errors 0、warnings 0
- audit(daily 取り込み後): urgent 0。悪化なし
- organizer_unlisted_dates(info)2件を処理
  - @bauhaus_plus 12/19: 住宅の完成見学会 → rejected-events に見送り(Dg4uOfRku4k・Dg2ANCDklaq)
  - @yurinoki_succulent 12/26: タニトピア序章(12/27 掲載済み)の「中止の場合は前日(12月26日)にお知らせ」。ig-organizer-watch.py の month_days に知らせる日を落とす規則(_NOTICE_AFTER)と self-test を足した。外すと NG、戻すと OK を確認。信号は次の daily で消える
- organizer_post_span_differs(info)1件: 棘ト鹿。12/11・12/13 に reviewed 済み、12/16 開催で消えるので記録を足さない
- pending-judgments: 追加なし
- 日次メールの予定: 反映1件、残り0件。mail-request.json を push
- site-health-check: 12/14(月)に実施済みのため今日は対象外
