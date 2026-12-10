# agave-event-update 2026-12-11(金)

daily(06:32〜06:43)の完了を待ってから作業した。金曜なので watch-sources の巡回はしない。

## 掲載(new-events.json → sync-events。2回に分けて push)
- minori-kaboku-cactus-agave-2027-01 / -2027-03 / -2027-06 / -2027-08: 主催 @minori_kaboku_interpark DgwsgxNGGTl。1/10 の展示即売会(18出店者・オークション・入場無料)と、同じ投稿の2027年間スケジュール。1頁に複数の回なので autoDateUpdate=false。秋の陣「10月24日(土)25日(日)」は2027年の暦と曜日が合わない(10/24は日曜)ため載せていない
- mokopuyu-marche-sanyoonoda-2026-12: coverage_gaps。出店者自身が開く販売会 @plants_ring2980 DgvvOY0z0Ff(vendorRunMarket)。enrich の画像は関門が拒否(IMG-REJECTED)
- pakipo-ten-3rd-koyuradou-motomachi-2026-12: LEAFLA 7779。主催 @inaho_plants Dgunik6k1vm。600株以上のパキポディウム展
- berlin-agave-bareroot-green-picnic-itoshima-2026-12: LEAFLA 7767。主催 @d.i.p.fukuoka DguNQ_5E0EL
- bb30c-kumamoto-popup-baumkuchen-2026-12: @d.i.p.fukuoka のグリッドから。主催 @bb30c_official の告知 DfwaOpoCK3O
- 合流前に複製の clone で merge と audit を回し、duplicate_event_entry / same_name_upcoming は0件

## 見送り(rejected-events)5件、既存2件の再確認
- coverage_gaps: TILLANDSIA FAIR(値引きだけ)、植物を使ったミニツリー(WS単独)
- organizer_unlisted_dates(CI): 富山県中央植物園 散らない桜カード配布 Dgq9LoXhE-c
- scan-organizer-posts: edamame園芸 723 出店(2027-01-31)
- LEAFLA: プランツリトリート(申込制ツアー)
- 既存の見送りに shortcode を追記: 和歌山シャボテンクラブ新年会 DgoiZgVNYNr、花郷園オープンデイ DgaGWqBRpG0 ほか

## 日次メールの項目
- 手元の build-health-mail(作業前): 0件(send=False)
- needs_browser の open: 0件
- coverage_gaps 3件: 処理して log-fix に記録
- organizer_post_span_differs(info) togetoshika-grand-open-kanuma-2026-12: DgqrI1_g59m の 12/17 は定休日に営業する案内。グランドオープンは 12/16 のままで正しい(reviewed)

## Step0
- coverage-gaps: errors 0、gaps 3(上記)、truncatedUnresolved 3(豊明花き 花苗直売会=対象外、多肉寄せ植えWS=WS単独、30代農家の寄り合い=対象外)
- LEAFLA 記事番号: 前回の右端 7758。一覧に出た 7764〜7814 の19件を読んで照合。右端 7814
- scan-organizer-posts: 138投稿。みのり花木センターの1/10 を掲載、ほかは対象外
- Google 検索 4本(チランジアフェア、ミニツリー、もこぷゆマルシェ×2、中止・延期 12月)。中止の新しい告知なし
- search-demand(agave-event-update 向け): 0件
- 開催直前で主催を API で読めない回: grateful-days-11th-arakawa-engeiten-2026-12(@arakawa_plants)、ehime-taniku-shokubutsu-zakka-hanbaikai-2nd-2026-12(@namba_plants)。最新投稿に中止・時短なし
