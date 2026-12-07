# event-monitor 2026-12-07

- 起動は 10:42 JST。5タスクが同時に起動し、record-run の push が4回衝突した(crawl-request.json は event-listing-review の版を採用)。同じ event-monitor がもう1本並走しており、アイキャッチ候補2件と hanatomofesta-2026 の中止の兆候はそちらが処理した。
- 監査: daily(10:51)取り込み後に再実行。悪化なし。urgent 0。data-integrity-check: errors 0 / warnings 0(878件)。daily 前の悪化(status_date_mismatch 26 ほか)は暦の更新待ちで、daily で解消。
- 日次メールの残り: coverage_gaps・organizer_unlisted_dates は agave-event-update が処理済み。build-health-mail は残り0件。
- 監査の拡張: `past_tbd_status`(info)。終わった回が eventStatus=tbd のまま残っていれば出す。当日1件(plant-freaks-4th-2026。会場「東京」のみ、出典はプロフィール)。機械では開催の有無を決められないので needs_browser で agave-event-update に渡した。
- 見た類型(異常なし): dateEnd<date、coexistsWith の参照先、cancel 系項目と eventStatus、organizerIgNone と organizerIg の併存、location・mapQuery の県、別シリーズに跨る aliases、previousStartDate。
- pending-judgments: items 0。
- 日次メールの合図(mail-request.json)を push。clone 削除済み。

## 並走したもう1本(clone /tmp/tmp.sR1GMdjG2I)

- アイキャッチ候補2件(heartplants-backplain77-toyonaka-2027-02、roots-market-inage-2027-03)はどちらもリールの表紙で告知ではないので `--not-flyer` で不採用。hanatomofesta-2026 の兆候は足された画像がステージスケジュールで、本文は不変。開催のまま `cancel-reviewed.json` に記録。
- 悪化: `required_field_empty` 0→6。今日の新規6件(手書きの new-events.json)に dateDisplay が無かった。6件を compact_date で埋め、`merge-new-events.py` が新規で dateDisplay を埋めるようにした(self-test 追加・通過)。
- 監査の拡張: `series_organizer_ig_conflict`(info)。`series_organizer_ig_missing` が件数だけ出して外していた「出典が別の handle の回」を一覧で出す。初回5件(いばたま vol.9 の @ibatama.ta29 と vol.10 の @tanical2929 など)。どちらが主催のアカウントかはブラウザ要。
- clone 削除済み。
- health(10:59)はメールを送った後、auto-fix-log.json の衝突で push に失敗し、mail-state と mailedOn が残らなかった。送った17件に mailedOn、mail-state に今日を手で入れた。合図はもう1本が push 済みで、2通目は出さない。
