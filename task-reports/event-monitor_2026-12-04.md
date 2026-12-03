# event-monitor 2026-12-04

## 監査
- audit.py: urgent 0(前回 12-03 も 0)。info は coverage_gap_stale 1→5(巡回の後に掲載・見送りにした5回。次の巡回で消える)。悪化なし、解消なし。
- data-integrity-check.py: errors 0 / warnings 0(870件)。
- build-health-mail.py: 反映2件(PUKUBOOK 巡回の修正)。残っている項目なし。
- needs_browser の未処理 0。pending-judgments.json の items 0(積み・消し込みなし)。

## 直したこと
- events.json: url/sourceUrl が IG 投稿なのに instagramPostId が無く、詳細頁に埋め込みが出ていなかった57回(開催予定17回)に投稿IDを入れた。
  docs/event-data-prompt.md の規則「instagramPostId は必ず抽出する」の入れ忘れ。log-fix fixed 記録。
- 恒久化: 写す処理を sitelib.ig_post_id_to_sync に寄せ、sync-instagram-ids.py(build-all)が imageSource に無ければ出典(instagramUrl → url → sourceUrl)から写すようにした。
  出典は固定投稿のことがあるので、開催の1年以上前の投稿は写さない(yurutto-taniku-marche-3rd-2027-01 を除外)。eyecatch-review.json の10回は従来どおり除外。self-test 追加・通過。

## 監査の拡張
- instagram_id_unsynced を出典の投稿にも広げた(sitelib.ig_post_id_to_sync を読む)。直す前のデータで57件、直した後0件。
  build-all 後に instagram_embed_missing 0、instagram_post_predates_edition 0 を確認。
- プレイブック §3.5 に instagramPostId は sync-instagram-ids.py が埋める旨を1行。

## 日次メール
- `request-run.py mail --task event-monitor` で mail-request.json を書いて push。
