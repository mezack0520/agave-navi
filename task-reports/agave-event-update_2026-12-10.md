# agave-event-update 2026-12-10(木)

daily(06:32〜06:40)の完了を待ってから作業した。木曜なので watch-sources の巡回はしない。

## 掲載(new-events.json → sync-events。REJECT なし)
- moss-fes-inazawa-2027-03: 主催 @moss_moss_1105 DgsJ3q5kkvr。71店舗・100ブースの多肉植物イベント
- senju-plants-kitasenju-2027-01: 参加者 @miyaki0415 DgsOhLth9-v(出店者自身が開く新年の初売り。vendorRunMarket)。入場無料
- oplants-popup-kakusen-en-ikebukuro-2026-12: 鶴仙園池袋店 @kakusen_en_ikebukuro DgoG0PjTcnV(coverage_gaps)
- bikaku-mafia-hakata-taiwan-sale-2026-12: @bikaku_mafia_hkt DgpY7gJvXcy。ビカクシダ専門店の台湾株即売会(storeSale include)
- togetoshika-grand-open-kanuma-2026-12: @togeshika_muffin Dgq07zLgQfs。アガベ専門店のグランドオープン(storeSale include)
- collectors-plant-fair-musashino-kadan-2027-02: @_cactustar_ DgoJvDqqHe9 の出店者一覧つき告知(vendorRunMarket)。オークション併催
- sync-events の enrich: MOSSフェスと棘ト鹿で無関係頁の画像・値を sitelib の関門が拒否(IMG-REJECTED / FIELDS-REJECTED)。採られた値なし

## 見送り(rejected-events)15件
- coverage_gaps: 日本サボテン狂人会 新年総会・交換会(closedGatherings)、フェルム・ド・フェスティバル Vol.32(compositeEvents。seriesWide でシリーズごと)
- organizer_unlisted_dates(CI 信号): 平田ナーセリー クリスマスローズ＆原種シクラメン(outOfScopeGenres)
- LEAFLA 新着: 八王子収穫祭、グリーンクラフトマルシェ(出店者告知のみ)、夜アンビエン忘年会、しめ縄WS
- scan-organizer-posts: トロピカルガーデン年末お疲れ様会(producerHouseMonthly)、カトーエンゲー東京 出張プチシャニ(recurringShopHours)、Waltz Base ラストサンデー(compositeEvents)、グループ展 THE YEAR(artworkShows)
- Google: 世田谷ボロ市(seriesWide。vendorBoothInHostEvent)、恋マーケット 年初め(compositeEvents)

## 既存の回の修正(events.json)
- lahaina-rahachu-christmas-2026-12: 主催の告知画像と本文の表記に合わせて name を「らはちゅ〜Holiday」にし、旧名を aliases に残した

## 日次メールの項目
- 手元の build-health-mail(作業前): 0件(send=False)
- needs_browser の open: 0件
- coverage_gaps 4件はすべて処理し log-fix に記録

## Step0
- coverage-gaps: errors 0、gaps 4(上記)、truncatedUnresolved 6(MOSSフェス=掲載、Botanical Market 万博=掲載済み、残り4件は見送りを記録)
- LEAFLA 記事番号: 一覧の右端 7758。7711 以降で一覧に出た21件を読んで照合。右端 7758
- scan-organizer-posts: 126投稿。新規の主催告知は無し。見送り5件を記録(上記)
- Google 検索 2本(中止・延期 12月、多肉 1月)。中止の新しい告知なし
- search-demand(agave-event-update 向け): 0件
- 開催直前で主催を API で読めない回: grateful-days-11th-arakawa-engeiten-2026-12(@arakawa_plants)。最新投稿に中止・時短なし
