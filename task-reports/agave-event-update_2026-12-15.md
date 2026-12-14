# agave-event-update 2026-12-15(火)

daily(06:32〜06:41)の完了を待ってから作業した。

## 掲載
- なし

## 見送り 1件
- KIBAKO - 27 Strange Boxes -(27 GALLERY TOKYO 12/11〜1/10): 主催 @27_gallery_tokyo DgfLPWOEvXq。箱と作品の企画展で植物が主題でない(policy)。出展作家紹介の投稿4件も reason に書き、一覧から外れるようにした

## 既存の回の修正
- minori-kaboku-cactus-agave-2026-06: organizerIg(minori_kaboku_interpark)を補完、updatedAt 今日

## 日次メールの項目
- 手元の build-health-mail: 「直せずに残っている」1件 = organizer_cancel_signal 鼓動 vol.5 の延期告知2件(11/24・12/13)。12/14 に rescheduled で反映済みなのに信号が残っていた
  - audit.py の organizer_cancel_signal に「rescheduled・previousStartDate あり・updatedAt が投稿日以後なら対応済み」を足した。updatedAt を 12/01 にした場合に 12/13 の投稿が鳴ることも確かめた
- needs_browser の open: 0件

## Step0
- coverage-gaps: errors 0、gaps 0。truncatedUnresolved 5件(前日と同じ。いずれも対象外)
- scan-organizer-posts: 122投稿を読んだ。新規はKIBAKOのみ。タニトピア序章・GREEN GATHER vol.3・東海オキボタ・MELLOW NEW YEAR POP UP・あさみや Xmas は掲載済み
- Google 検索 4本(qdr:w2): 多肉 1月 2027、アガベ販売会 開催決定、塊根 2月 2027、中止・延期 12月。ヒット(PLANT FREAKS 12月・いばたま vol.10・COSMOフェス・Collectors' Plant Fair・BOTANICAL MONSTERS)はすべて掲載済み、狂人会新年総会は見送り済み
- search-demand(by agave-event-update)2件: tokidoki の次回告知なし、みのりインターパークは掲載済み → どちらも --no-change で記録
- 開催直前で主催を API で読めない回: 0件
