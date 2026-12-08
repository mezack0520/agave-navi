# agave-event-update 2026-12-09(水)

daily(06:32〜06:41)の完了を待ってから作業した。水曜なので watch-sources の巡回はしない。

## 掲載(new-events.json → sync-events)
- itoshima-bariyoka-taniku-ichi-7th-2027-01: 12/6 に悪天候で中止した第7回の振り替え開催 2027-01-17。主催 @itoshima.bariyoka_tanikuichi DgrLPIuzKPI(Google の中止・延期検索で発見)
- succulent-party-vol6-yamaharu-hamamatsu-2027-01: 主催 @yamaharu_engei Dgm5xktGFta。会場はやまはる園芸 展示栽培温室(浜松市浜名区新原5118)。時刻と入場料は今回の告知に無いので空
- sumori-open-garden-natori-2026-12: 保留(rejected_revisit_due)。主催 @sumori_634 Dgq0te4E7Zs が 12/19 10:00〜18:00 を告知。出店13組中植物4組(約31%)で compositeEvents を満たす
- iimono-revolution-26winter-1st/2nd/3rd: 保留(rejected_revisit_due)だった Yubisakino Jyunin の冬イベント。主催ブログ entry-12985701779 で3ステージ(12/19〜28、1/9〜18、1/23〜25)と出品ジャンル(サボテン・塊根・アガベ・輸入ソテツ、非売の親株と希少株の期間限定放出)が出たので storeSale include。IG は公式サイトとブログに無く organizerIgNone

## 既存の回の修正(events.json)
- botanical-style-fukuoka-minato-2026-12(tbd_start_near): @botanical_style_ Df1nNbEH3oT で会場 URBAN PORT SQUARE(福岡市中央区港2丁目17-9)、時刻、出店4店を埋めて confirmed

## 見送り(rejected-events)
- Style du nature 駅ビルPOPUP販売(相模大野ほか、seriesWide): 観葉中心の植物店の駅ビル巡回販売
- Fan Fan Festival そらのまちマルシェ(郡山): ハンドメイド総合マルシェの1区画
- 日本ライン花木センター 年末売り尽くし赤札セール: 値引きだけ

## 日次メールの項目
- 手元の build-health-mail(作業前): tbd_start_near 1件、rejected_revisit_due 2件、new-events 未取り込み2件(sync-events 待ちの一時的なもの)→ すべて処理
- needs_browser の open: 0件

## Step0
- coverage-gaps: errors 0、gaps 0、truncatedUnresolved 3(Coconimo SAIDAIJI マルシェ=見送り済み、農花 多肉植物販売会=掲載済み、2nd BASE=見送り済み。どれも 12-08 に処理した回)
- LEAFLA 記事番号: 一覧の右端 7710。7711〜7735 を順に引いて新着なし。右端 7710
- scan-organizer-posts: 129投稿。新規の主催告知は Succulent Party(Google 経由)と sumori のみ。ほかは営業案内・WS・掲載済み・出店者の出店告知
- Google 検索 7本(12月・1月の多肉/アガベ、塊根 即売会、中止・延期、FanFanFestival、Succulent Party、よってって、神戸)。中止・延期の検索で糸島のリベンジ開催を発見
- search-demand(agave-event-update 向け)2件: よってって南紀の台、神戸植物イベント → どちらも掲載済みで no-change

## 取り込み後の確認
- sync-events: REJECT なし。enrich が iimono 3回に主催ブログの og:image(2026-07 の店内写真、stat.ameba.jp のホットリンク)を書いたので外し、scripts/image-rejected.json に記録
- sumori-open-garden-natori-2026-12 は画像なし(主催の告知画像は次回のアイキャッチで取る)
