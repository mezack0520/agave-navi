# agave-event-update 2026-12-13(日)

daily(06:32〜06:41)の完了を待ってから作業した。

## 掲載(new-events.json → sync-events。2回とも Added 1、enrich の書き戻しなし)
- botanical-marche-kanazawa-2027-04: Google 検索で発見。主催 @hokuriku.saboten.club のリール DgUSssVxVUc(4/25 10-16時、金沢流通会館、大人300円)。住所は施設情報で確認
- kyoto-midorino-marche-bangaihen-2027-05: 日曜巡回で発見。主催 @midorino_marche の出店者一覧 Dgr8wqPpYU9(位置情報 TauT阪急洛西口、17組)。時刻は未発表

## 見送り 4件
- サニードロップ出店 園芸屋たなか 1/10、多肉屋豆屋 1/24: 出店者 @_sunnydrop_ の予定表だけ(unverified / revisit)。@engeiyatanaka のグリッドに 1/10 の告知なし。多肉屋豆屋の主催は topsearch 不可で未特定
- Green nuts market 12/27: 出店はアパレル・雑貨中心(compositeEvents)
- 塊根リーダーズ LEADERS SELECT BOX: 店舗の約7週間の販売企画(storeSale。LEAFLA の切り詰め見出し)

## 既存の回の修正(events.json)
- necomoss-bikakushida-protoleaf-futako-2026-12: time 10:00〜16:00(主催 Dg1cYI2EZ8c)、sourceUrl を同投稿に
- tanitopia-joshou-tatebayashi-2026-12: admission 入場無料(主催の来場案内 DgtJgNTSE6_)
- 京都みどりのマルシェ 番外編 vol.9 / vol.10(終了回): organizerIg・organizer を補完

## 日次メールの項目
- 手元の build-health-mail(作業中): new-events の取り込み待ち1件(その後取り込み済み)、time_vs_organizer_post 2件
- necomoss: fixed。vandaka POP-UP: 投稿の 11-17時は京都店の営業時間で POP-UP は 10-20時 → time-reviewed.json に記録し reviewed
- needs_browser の open: 0件

## Step0
- coverage-gaps: errors 0、gaps 0。truncatedUnresolved 5件(やちむん結×うさと=陶器と観葉・パン、豊明花き 花苗直売、ジョイフル本田の寄せ植えWS は対象外。塊根リーダーズは上記で見送り)
- scan-organizer-posts: 135投稿を読んだ。CI 信号2件(TaiShoDo 歳末セール=セールのみ、タニトピア序章=掲載済みの回の来場案内)。新規の掲載候補なし
- 開催直前で主催を API で読めない回: arakawa_plants(12/12 終了)、namba_plants(12/13)。前日に中止・時短なし確認済み
- Google 検索 6本(qdr:w2): 多肉 1月、アガベ販売会 1月、塊根 12月、中止・延期 12月、ボタニカルマルシェ 2027、金沢流通会館。上記1件以外は掲載済みか見送り済み。中止の新しい告知なし
- search-demand(agave-event-update 向け): 0件
- rejected_revisit_due / stale: 0件

## watch-sources 巡回(日曜)
- 保留の handle 4件: housecraft.jp(開催当日まで告知なし → 見送り確定 revisit=false)、mo_chi930・midorino_marche・riverportpark(継続、revisitedOn 更新)
- 次回待ちの personal 4件: succulent_wonderland__、tanikudayo.zeninsyuugou、plants_dive、wi_wibotanical(次回告知なし)
- personal ローテ: tunpuku(次回告知なし)、engeiyatanaka(1/3 初売りは店の営業、44周年祭は見送り済み)
