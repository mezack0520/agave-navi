# agave-event-update 2026-12-19(土)

daily(06:32〜06:47)の完了を待ってから作業した。

## 掲載 2件(new-events.json、sync-events で取り込み済み・REJECT なし)
- district A Jingumae 移転オープン・特別販売(12/19 渋谷区神宮前): 主催 @alterplantz DhEZGOeTa1s。移転オープン初日にゲスト2者の特別販売(storeSale.include)。LEAFLA topics8059 から
- Eastern Kyushu(2027/1/30〜31 日向市美々津): 主催 @ilinobe_club DhAhTNHTiAN(会場 @mimitsuplaza と共同投稿)。KOBE AGAVE SHOP・PLANTS DEALER・HEARTS PLANT ほか植物専門店3者以上(compositeEvents)。LEAFLA topics8072 から

## 見送り 5件(rejected-events.json)
- 観葉倉庫 年末特別企画 30%OFF(12/19〜29 熊本): 値引きだけ(storeSale.exclude)
- 岡山サボテン同好会 例会(月例・赤磐市): 公式 okasabo.com に「会員のみ参加可能」。交換会のみ(closedGatherings、seriesWide)
- 土木土木展 -DOKIDOKITEN-(12/26〜27 芽の巣山): 植木鉢と木の台座の作品展(potteryAndVesselShows)
- 神代植物公園「正月開園と新春の催し」(1/2〜): 冬牡丹・新春コンサート(outOfScopeGenres)
- boo.ta29 ハウス販売(12/20 京都): 定例のハウス販売(producerHouseMonthly)

## 日次メールの項目
- time_vs_organizer_post 1件(plants-dealer-hatsuuri-2027-oita): 主催 DhFa4y3RYPk の 1/1 7:00〜15:00頃・1/2 8:00〜15:00頃 に直し、sourceUrl を同投稿に替えた(fixed)
- coverage_gaps 4件: 上の見送り4件(rejected)
- needs_browser の open: 0件

## Step0
- coverage-gaps: errors 0、gaps 4 → 見送り4。truncatedUnresolved 6件(中身は LEAFLA 連番で照合)
- scan-organizer-posts: 127投稿を読んだ。新規は boo.ta29 ハウス販売(見送り)。@king.plants.slugger が 12/26〜27 夢メッセの販売会が開催されない見込みと投稿(当サイト未掲載の回)
- LEAFLA 記事番号: 前回の右端 8029。8040〜8072 の9件を読んで照合。右端 8072。掲載2、残りは値引きセール・園芸店のセール・フォトコンテスト
- Google 検索 6本: 中止・延期 1月(新規なし)、土木土木展、岡山サボテン同好会、神代植物公園、観葉倉庫の裏取り
- search-demand(by agave-event-update): 0件
- watch-sources 巡回: 日曜のみ
