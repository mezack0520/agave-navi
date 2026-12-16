# agave-event-update 2026-12-17(木)

daily(06:32〜06:40)の完了を待ってから作業した。

## 掲載 6件(new-events.json、sync-events で取り込み済み・enrich の書き戻しなし)
- キセロフェスティバル & CONTAINER ポップアップストア(12/20 平田ナーセリー小戸店): 主催 @hirata_ns.odo Dg7LnPmkQOU / DhAd4_btCGK。エアープランツ天狗堂のキセログラフィカ販売(チランジアの販売会は PINE APPLES・スピーシーズナーサリーと同じ扱い)
- 年忘れみるくクリスマス的オープンアジト(12/19〜20 牛乳植物研究所・広島): 主催 @milksun99 Dgm1ZlhPnDe。外部出店(ビカクシダ)と広島アガベ王決定戦があり storeSale.include
- GREEN HEADS NURSERY POPUP MARKET(2027/1/11 LILWA・静岡市清水区): 主催 @lilwalilwa Dgw6erpoJ_a
- エアプランツとその仲間展(2027/1/23〜2/14 手柄山温室植物園): 主催 @tegara_shokubutsuen Dg1Fyo6Ebeh。1/23〜24 に3組の展示販売
- 第3回 花＆緑＆雑貨Marche(2027/4/11 THE PARK aikawa): 主催 @hana_midori_marche Dg9s52sAoOh。主催が「植物メインイベント」と明示(undisclosedBreakdown.include)。出店者一覧が出たら数え直す
- AICHI植宴 Vol.02(2027/4/17〜18 すいとぴあ江南): 主催 @aichishokuen2027.4.17.18 Dg-OsmFSiyB。多肉・塊根・ビカクシダを含む(食虫植物祭と同じ扱い)

## 見送り 1件
- clan merché(2027/1/30 ヒュッゲヴィレッジ・茨城県常総市): 出店13組のうち植物は2組ほど(policy / compositeEvents)

## 既存の回の修正(events.json)
- cham-plants-hanbaikai-protoleaf-yumegaoka-2026-12: aliases に「CHAM アガベ即売会」(coverage_gaps、LEAFLA topics7998 と照合)
- bota-para-sapporo-2027-04: 主催 @frontierplants Dgz5PcUko8J で time 10:00〜16:00、admission、aliases「ボタパラ Vol.5」、説明文を更新。sourceUrl を同投稿に

## 日次メールの項目
- 手元の build-health-mail: 残る項目は上の coverage_gaps 1件のみ。直した
- needs_browser の open: 0件

## Step0
- coverage-gaps: errors 0、gaps 1 → 別名1。truncatedUnresolved 6件(対象外)
- scan-organizer-posts: 124投稿を読んだ。新規はキセロフェスティバル。THE YEAR・和歌山サボテンクラブ・東海オキボタほかは記録済み
- LEAFLA 記事番号: 前回の右端 7814。一覧に出た 7816〜8003 の65件の見出しを読んで照合。右端 8003
- Google 検索 4本: 中止・延期 12月(新規なし。糸島ばりよか多肉市は反映済み)、アガベ 販売会 2027年1月、塊根植物 イベント 1月 開催決定、多肉植物 即売会 2月 2027
- search-demand(by agave-event-update): 0件
- 開催直前で主催を API で読めない回: 2件(イイモノレボリューション、NATURAL FINKEES)。下の event-monitor で見る
- watch-sources 巡回: 日曜のみ
