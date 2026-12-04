# agave-event-update 2026-12-05(土)

## 掲載(new-events → sync-events で取り込み済み)
- garden-marche-4th-succulents-plant-niihama-2026-12: 主催 @garden_marche.succupla DgWm3FIE1FI(coverage_gaps / NextMeet)
- necomoss-bikakushida-protoleaf-futako-2026-12: プロトリーフ公式 ?p=24527(Google 検索。ゆめが丘回のみ掲載済みだった)
- botanical-market-bampaku-2027-04: 公式 botanicalmarket.net と @botanicalmarket_bampaku。名称と主催説明が植物特化(undisclosedBreakdown.include)。出店者一覧が出たら数え直す
- sync-events: Added 3。enrich が necomoss 二子玉川に protoleaf の汎用バナー(日付なし)を imageUrl に書いた。目視で問題なし

## 見送り(rejected-events 10件)
リース作り(workshopOnly)、クリスマスローズの世界展2027、原種シクラメン販売会、STRATA(盆栽)、BULAGARDEN 寄せ植え大会、MY FAVORITE PLACE MEJIRO、つながるマーケット(岐阜)、organizer_unlisted_dates の非植物3件(AIコンペ・寄せ植え写真コンテスト・作陶展。投稿コード付き)

## 日次メールの項目
- time_vs_organizer_post(vandaka plants POP-UP): 掲載値は告知どおり。監査が同じ投稿の京都・東京店の営業時間を読んでいた → sitelib.event_section が「▪️ 名前 ▪️」のような同じ記号で挟んだ見出しも節に分けるよう修正、自己テスト追加。手元の監査で消えた
- 開催前のリンク切れ(NBgardenフェスタ 42570): sourceUrl は前日に一覧頁(200)へ差し替え済み。check-results が差し替え前の値。log-fix fixed
- needs_browser の open: 0

## Step0
- coverage-gaps: 3件(上記)。errors 0。truncatedUnresolved 8件は全部当てた(試食会・ビーズは植物外)
- scan-organizer-posts: 162投稿を読んだ。新規なし(nanayon・アガベとコーヒー・農マルシェ等は掲載済み)
- LEAFLA 記事番号: topics7575〜7579 の4件を読んだ。右端 7579。すべて対象外
- Google 検索 9本(qdr:w2)。中止・延期の検索で該当なし
- watch-sources 巡回: 日曜のみ

clone 削除済み
