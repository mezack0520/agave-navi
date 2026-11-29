# event-monitor 2026-11-30

- 監査: urgent 0件。悪化なし、解消 updates_section_drift。data-integrity-check: errors 0 / warnings 0
- 中止の兆候(cancel_suspects 2件)
  - 第9回 花友フェスタ: hanatomofesta.com は 12/19 インテックス大阪のまま。新着欄の記事が画像ごと押し出された変化(1229→1109字・44→43枚)で4回目の誤検知。記録ではなく `check-cancelled.py` の `body_change_benign` を直した(本文10%以内の減り＋画像枚数の減りは数えない)。自己テスト3件追加、全件通過。プレイブック §3.8 を更新
  - ボタニカルガーデン in ホコテン！: 岡山市の頁に 12/13 の日程が残り中止の語なし。cancel-reviewed.json に記録
- 主催の未掲載日付(organizer_unlisted_dates 2件)
  - @greenfarmkanazawa 葉牡丹の迎春ハンギング教室 12/11: workshopOnly で見送り記録
  - @plants2306.fe 12月のお知らせの 12/13 暮らしを彩るマルシェ(鈴鹿): 主催 housecraft.jp・出店者の告知のみ。unverified・revisit=true で記録
- pending-judgments: 積み増し・消し込みなし(items 0件)
- 監査の拡張: 今回の類型は監査ではなく出所(check-cancelled.py の判定)で止めた。新規検査なし
- 日次メールの合図: request-run.py mail を push
