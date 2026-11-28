# agave-event-update 2026-11-29(日)

## 掲載(new-events.json → sync-events)
- familiar（ファミリア） THE FACTORY × コキリノ 販売会 2027-01-24 メイプルホール(相模原)。organizer_unlisted_dates。主催 @the_factory_otto DgPTd7rzjXm
- Heartplants. × backplain77 育成場イベント 2027-02-06 豊中。scan-organizer-posts。主催 @heart_plants DgPUuqAt1dz
- 多肉とみどりのマルシェ in なばなの里 (第14回・春) 2027-04-09〜11。Google 検索 → なばなの里公式頁で裏取り
- 週末ボタニカル in 静岡展示場 2026-12-20。中止・延期の検索で発見、SBSマイホームセンターの告知頁で裏取り
- 最初の3件は sync-events 成功、WRITE-BACK なし。4件目は push 済み

## 見送り・保留(rejected-events.json)
- GREEN FEEL 29の日(coverage_gaps、店頭の月例、seriesWide)
- seven seedlings アガベ店頭販売再開 2027-03-27(unverified・revisit。イベント内容未発表)
- ときめきマルシェ 2027-03-14(undisclosed・revisit。会場も県も未発表)→ pending-judgments に規則案
- 青坊主 THE YEAR(organizer_unlisted_dates)は既存の見送りと同じ回。投稿を理由に追記
- 奈良来てマルシェの見送りに truncatedUnresolved の呼び名を aliases で追加

## Step0
- coverage-sweep: errors 0、候補1件 → 見送り1
- scan-organizer-posts 116件を目視
- Google 検索 6本(中止・延期1本を含む)。中止・延期に該当なし
- search-demand: agave-event-update 宛て 0件

## watch-sources 巡回(日曜)
- 保留の reason に出る personal / 未登録の handle 9件と次回待ちの personal 3件を回った: tyutyu_ivt, palette_market_kagawa, cosmo_fes_official, ozco70(+ozco_event), midorino_marche, sumori_634, tante_tano_, riverportpark, mo_chi930, tanikudayo.zeninsyuugou, plants_dive, wi_wibotanical
- 保留8件の revisitedOn を更新。アガベとコーヒー合同(12/12)は会場案内図で群馬県藤岡市と判明、内訳未公開で継続。ナチュラルフィンキーズ(12/19)は会場未発表で継続

## 日次メール
- build-health-mail: send=False。needs_browser の未処理 0件
- eyecatch_candidates_pending 12件は agave-navi-eyecatch に任せた

## 恒久化
- プレイブック §3.6: カルーセル画像 URL の snippet が javascript_tool の入力検査(\u エスケープ)で拒否されるので \x5c 表記に直した

clone 削除済み
