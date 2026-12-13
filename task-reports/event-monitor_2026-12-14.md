# event-monitor 2026-12-14

- audit(sync-events 後): urgent 0。悪化なし。info は series_organizer_ig_conflict 4(終了済みの回)、coverage_gap_stale 3、organizer_unlisted_dates 1(タニトピア序章の来場案内。掲載済み)、organizer_post_span_differs 1(棘ト鹿。reviewed 済み)
- data-integrity-check: errors 0 / warnings 0(921件)
- 掲載: picnic-garden-plaza-hana-fukushima-2027-06 / -10 / -12。主催 @picnic.king.plants Dg3XrvdE9-Q の2027年開催予定6回のうち未掲載の3回(new-events.json → sync-events Added 3)
- 恒久化: 延期後に日程が決まった回のアイキャッチの扱いをプレイブック §3.8 に1行(鼓動 vol.5 で延期前の会期のフライヤーが残っていた)
- pending-judgments: 0件(積み・消し込みなし)
- 手元の build-health-mail: 反映3件(鼓動の延期日・アイキャッチ2件)、残っていること 0件。新規掲載は CI が events.json の差分から出す
- 日次メールの合図: request-run.py mail を push
