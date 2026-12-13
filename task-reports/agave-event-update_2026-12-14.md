# agave-event-update 2026-12-14(月)

daily(06:32〜06:45)の完了を待ってから作業した。

## 掲載(new-events.json → sync-events。Added 2、enrich の書き戻しなし)
- chroma-agave-fair-saginuma-2026-12: coverage_gaps(LEAFLA topics7820)。主催 CHROMA @flowervillage_saginuma DgxNG9IEwbe(12/19〜27、ベアルート株・台湾ハイブリッド新品種の一斉放出 = storeSale.include)
- sogawa-street-spine-2027-06: Google 検索で発見。主催 @sogawa_street_spine DgzzT_AAgH-(2027/6/19-20、総曲輪BASE、10-16時・入場無料はいずれも予定)

## 見送り 2件(どちらも revisit)
- ICHIGOの植物市 1/10 倉敷: ゲスト出店者 @b.freakfactry の告知だけ(unverified)。主催 ICHIGO の告知は Google でも見つからない
- POP UP STORE at ひの芽 1/10-11 みどり市: 主催 @calm__lifewithplants Dg2Izp6ymJU。名称中立でラインナップ未発表(undisclosed)

## 既存の回の修正(events.json)
- kodo-vol5-motoshima-2026-11: 主催 @kodo_haru Dg4kLV-Tnfv の延期開催日告知で 2027/4/10-11 に。rescheduled、previousStartDate 2026-11-28、中止欄を外し sourceUrl を同投稿に
- sogawa-street-spine-2026-06: organizer / organizerIg を補完、location を新しい回と同じ表記に

## 日次メールの項目
- 手元の build-health-mail: 反映1件(鼓動)。残りは取り込み前・再生成前の生成物の差だけ
- organizer_post_span_differs(info) 棘ト鹿: 12/11・12/13 に reviewed 済み。12/16 の開催で消えるので記録を足さない
- needs_browser の open: 0件

## Step0
- coverage-gaps: errors 0、gaps 3(上記)。truncatedUnresolved 5件(世界のらん展・ランとアジアンフード・小品盆栽 雅風展・正月飾り即売会・にしきの園 WINTER SALE。いずれも対象外)
- scan-organizer-posts: 130投稿を読んだ。新規は鼓動 vol.5 の延期日のみ。多肉のまつり in 万葉公園は 4/18 で掲載済み、青坊主のグループ展は見送り済み
- Google 検索 7本(qdr:w2): 多肉 1月、アガベ販売会 2027、塊根 12月、中止・延期 12月、多肉マルシェ 2月 2027、塊根アガベ 開催決定、"ICHIGOの植物市"。糸島ばりよか多肉市のリベンジ開催(1/17)は掲載済み
- 開催直前で主催を API で読めない回: arakawa_plants(12/12)、namba_plants(12/13)とも終了済み
- watch-sources 巡回: 日曜のみ(今日は対象外)
