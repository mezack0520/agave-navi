# event-monitor 2026-11-29

## 監査
- 悪化: duplicate_venue_date 0→1。当日の agave-event-update が載せた `shumatsu-botanical-shizuoka-2026-12` が既存 `nbgarden-festa-shizuoka-2026-12` と同日・同会場・同じ出典頁(sbs-mhc.co.jp/e-event/42570)。既存の aliases に同名「週末ボタニカル in 静岡展示場」があった。
- data-integrity-check: errors 0 / warnings 0。

## 直したこと
- 二重掲載: 新しい回を削除。呼び名2件と塊根植物タグを既存の回へ統合。新しい回の画像は 2025-12-21 浜松展示場の og:image(前の回・別会場)なので持ち込まず、image-rejected.json に記録。
- 原因の恒久対策: `sanity-check-new-events.py` に重複判定を追加。呼び名(name+aliases)の一致+同日、出典頁+同日+同会場。既存 848 件の相互照合で誤検知 0(巡業の joyfulak 2会場は会場で分かれる)、今回の回は両方の判定で落ちることを確認。プレイブック §3.2 に1行。
- series_organizer_ig_missing: `taniku-midori-marche-nabana-2026-10` に organizerIg nagashima_marche。
- 生成物の食い違い(削除した回の頁・カード・フィード)は events.json の push で daily が作り直す。

## 未対応・メモ
- 会場頁は出展情報の窓口を @shizuoka.botanical と書く。既存の回の organizer は NBgarden(@nb_garden2015)。主催の表記は朝のタスクが告知で確かめる余地あり。
- 要判断: ときめきマルシェ(県未発表の tbd)1件はキューのまま。
- mail-request.json を push(日次メールの合図)。
