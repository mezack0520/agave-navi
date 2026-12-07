# agave-event-update 2026-12-07(月)

起動が遅れた(PC 側。全タスクが10:4x JST に起動)。daily(10:42〜)の完了を待ってから作業した。

## 掲載(sync-events で取り込み済み)
- mt-fuji-plants-5th-anniversary-chapter1-kofu-2027-01 / chapter2-…-2027-01: 主催 @mt.fuji_plants(甲府のビザールプランツ専門店)の5周年祭。DglMdEdTnQB(licence plants)、Dglufu8Ta6W(KANIK)。storeSale include(外部の植物販売者)
- smokeywood-azito-nakayama-plants-higashiosaka-2026-12: ビカクシダ専門店 @driftwood.smokeywood の azito 営業日に NAKAYAMA PLANTS が加わる回。Dgl425tz-CK(LEAFLA topics7635)
- ibatama-vol10-2027-02: 主催 @tanical2929 DghiNzBk8L4(coverage_gaps の NextMeet 候補)
- jss-taniku-ichi-takasaki-2027-04: 主催 @jss_event_info Dgl_Tt9xnft(scan-organizer-posts の CI 行)
- mellow-new-year-popup-toon-2027-01: 主催 @mellow_plants_coffee DgjL9Y9vTlj。アガベ販売者3組が日替わり

## 既存の回の修正(events.json)
- 第7回 糸島ばりよか多肉市(12/6): 主催 DglYb7ZzVae が当日に中止を告知 → cancelled。中止・延期の検索で拾った
- いばたま vol.9: organizerIg tanical2929 を追加

## 見送り(rejected-events)
- Mt.Fuji Plants 5周年祭 CHAPTER 3(陶芸家のみ)、FLEA MARKET KESHIKI studio(衣類のフリマ・植物1組)、Cold Moon August POP-UP(園芸道具)、スフェラベルデの忘年会(雑貨・ガラポン)、PASSAGE MARKET Vol.2、庭人ブリーダーズコレクション(パンジー)、アール・ド・ヴィーヴル展、base plantz クーポン
- 青坊主 THE YEAR: 既存の見送りに投稿 Dgj0QJXk-fz を追記(CI 行を止める)

## 日次メールの項目
- 手元の build-health-mail: 自分の未取り込み new-events のみ(取り込み後に解消)
- needs_browser の open: 0
- coverage_gaps 3件(base plantz、AZITO、いばたま vol.10)と truncatedUnresolved 5件を処理。log-fix 記録済み

## Step0
- coverage-gaps: errors 0、gaps 3
- LEAFLA 記事番号: 7631〜7675。右端 7675
- scan-organizer-posts: 147投稿。新規は JSS・MELLOW のみ
- Google 検索 10本(qdr:w2)。中止・延期の検索で糸島ばりよか多肉市の中止を検出
- search-demand(agave-event-update 向け)3件: オキボタ・坪井健樹園 樹祭は次回掲載済み(no-change)、グランテラス筑西は主催の次回が笠間宿 多肉祭で掲載済み、茨城の回として いばたま vol.10 を掲載

## 恒久化
- scan-organizer-posts.py: 開催が前日〜2日後で主催を API で読めない(personal 等)回を末尾に出す。糸島ばりよか多肉市の当日中止は主催が personal で、organizer-posts にも自動中止にも出なかった。プレイブック §3.8 に1行

clone 削除済み
