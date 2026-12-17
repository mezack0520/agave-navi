# agave-event-update 2026-12-18(金)

daily(06:32〜06:41)の完了を待ってから作業した。

## 掲載 4件(new-events.json、sync-events で取り込み済み・WRITE-BACK なし)
- Art Plants Work × AAAA BOTANICAL オープンイベント(2027/1/2〜3 那覇): 主催 @artplantswork DhCqAhOxcmp。ビカクシダ専門店のグランドオープン(storeSale.include)
- ハルプラ祭 in 吉田観賞魚(2027/1/16〜17 八王子): 主催 @hal_plants8284 DhC7c9JEobp。アグラオネマ・ピクタム中心(rareAroids、Jolie Nursery と同じ扱い)、タグ アロイド
- SUCCULENT GROOVE 2027(2027/2/28 高知・東洋電化中央公園): 主催 HANECHA GARDEN @succulent_groove DhC_Vejy-Pn。植物部門20店超
- 第2回 petit to Wonder Market(2027/5/3〜4 キヤッセ羽生): 主催 Palm Healing @_wonder_market_ DhC9FoUSRwh。Wonder Market シリーズと同じ扱い
- BIG BRIDGE 30 CLUB POP-UP KUMAMOTO は既存の bb30c-kumamoto-popup-baumkuchen-2026-12 と重複で REJECT。既存の回に LEAFLA の呼び名を aliases、タグ ビカクシダを足した

## 見送り 3件
- 植物倉庫 クリスマスSALE(12/18〜28 久留米): 値引きだけ(storeSale.exclude)
- 「クリスマスローズの世界」講習会&即売会(1/16〜17 平田ナーセリー): outOfScopeGenres
- 多肉植物展(12/27〜1/24 矢吹町KOKOTTO): 今回の会期がまとめサイトにしか無い。unverified / revisit=true

## 日次メールの項目
- organizer_cancel_signal 2件(山奥屋 和光・韮崎): 中止は会場近くの蚤の市のこと。cancel-reviewed.json に記録し、check-cancelled.py の SUBPROGRAM_CANCEL に「近くの蚤の市の中止」を足した(self_test 通過)
- time_vs_organizer_post 1件(AICHI植宴 Vol.02): 14:00〜16:00 は企画の時刻。time-reviewed.json に記録
- needs_browser の open: 0件

## Step0
- coverage-gaps: errors 0、gaps 2 → 掲載1・見送り1。truncatedUnresolved 8件のうち新しい2件(ハルプラ祭、SUCCULENT GROOVE)を掲載
- scan-organizer-posts: 128投稿を読んだ。新規は petit to Wonder Market 第2回、クリスマスローズ講習会。プロトリーフ二子玉川の AGAVE FAIR は CHAM 来店日(12/19)が掲載済みで、ほかは値引きのみ
- LEAFLA 記事番号: 前回の右端 8003。8007〜8029 の12件を読んで照合。右端 8029
- Google 検索 2本: 中止・延期 1月(新規なし)、矢吹町 多肉植物展の裏取り
- search-demand(by agave-event-update): 0件
- watch-sources 巡回: 日曜のみ
