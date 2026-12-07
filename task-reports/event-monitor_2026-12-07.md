# event-monitor 2026-12-07

- 起動は 10:42 JST。5タスクが同時に起動し、record-run の push が4回衝突した(crawl-request.json は event-listing-review の版を採用)。同じ event-monitor がもう1本並走しており、アイキャッチ候補2件と hanatomofesta-2026 の中止の兆候はそちらが処理した。
- 監査: daily(10:51)取り込み後に再実行。悪化なし。urgent 0。data-integrity-check: errors 0 / warnings 0(878件)。daily 前の悪化(status_date_mismatch 26 ほか)は暦の更新待ちで、daily で解消。
- 日次メールの残り: coverage_gaps・organizer_unlisted_dates は agave-event-update が処理済み。build-health-mail は残り0件。
- 監査の拡張: `past_tbd_status`(info)。終わった回が eventStatus=tbd のまま残っていれば出す。当日1件(plant-freaks-4th-2026。会場「東京」のみ、出典はプロフィール)。機械では開催の有無を決められないので needs_browser で agave-event-update に渡した。
- 見た類型(異常なし): dateEnd<date、coexistsWith の参照先、cancel 系項目と eventStatus、organizerIgNone と organizerIg の併存、location・mapQuery の県、別シリーズに跨る aliases、previousStartDate。
- pending-judgments: items 0。
- 日次メールの合図(mail-request.json)を push。clone 削除済み。
