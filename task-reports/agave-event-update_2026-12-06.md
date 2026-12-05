# agave-event-update 2026-12-06(日)

## 掲載(new-events → sync-events で取り込み済み。Added 5、enrich の書き戻しなし)
- platycerium-exhibition-2nd-osaka-2027-03: 主催 @platycerium_exhibition / @baby_face_1107 DgkAFe9zHv7(LEAFLA の切り詰め見出し)
- kashiwaya-shoten-farm-sale-takagi-2026-12: 主催 @kashiwaya_shoten Dgj4_axn9gD(LEAFLA topics7599)。2日だけの農場直売会で企画あり(producerHouseMonthly に当たらない)
- iggy-popup-daidara-plants-fukui-2026-12: 主催 @daidara.plants Dgg5Wqkz-Hd(LEAFLA topics7585)。外部生産者の POP UP
- natural-finkees-2nd-kitakyushu-2026-12: 保留から掲載。@ozco_event と共同の告知 DgcYydmTBNJ で会場(北九州市立総合農事センター)が出た(vendorRunMarket)
- cosmo-fes-3rd-kobayashi-2027-02: 保留から掲載。出店者一覧 DgZ1-XcJpA9 が公開、約40組中約25組が多肉・塊根(breakdownPublished)

## 見送り
- ペットみたいに可愛い植物展(胡蝶蘭・観葉、coverage_gaps)、クリスマスナイトガーデン(イルミネーションが主題、coverage_gaps)
- TaiShoDoの初売り 2027(priceAndPrizeOnly)、ロビンガーデン門松教室(workshopOnly)… organizer_unlisted_dates
- 最終的にサボテン 5周年: 保留を確定(20%OFF・くじのみ)
- keen-plants: 開催日経過で revisit=false(rejected_revisit_expired)

## 日次メールの項目
- 手元の build-health-mail の項目は rejected_revisit_expired 1件のみ → 直した
- coverage_gaps 2件、organizer_unlisted_dates 2件 → 上記。log-fix 11件
- needs_browser の open: 0
- アイキャッチ候補6件は agave-navi-eyecatch に任せた

## Step0
- coverage-gaps: 2件。errors 0。truncatedUnresolved のうち Platycerium Exhibition を当てて掲載
- LEAFLA 記事番号: 7580〜7630 を一覧の JSON-LD と個別取得で見た。右端 7630
- scan-organizer-posts: 144投稿を読んだ。新規は上記のみ
- Google 検索 7本(qdr:w2)。中止・延期の検索で該当なし。syurea522(多肉と雑貨のマルシェ 2027・日付未発表)を watch-seeds に追加
- search-demand の agave-event-update 向け指示: 0件

## watch-sources 巡回(日曜)
- 保留の reason の personal / 未登録 handle 9件: saishuusaboten, cosmo_fes_official, ozco70, ozco_event, sumori_634, mo_chi930, midorino_marche, riverportpark, housecraft.jp
- 次回待ちの personal 4件: tanikudayo.zeninsyuugou, plants_dive, wi_wibotanical, plat_1205(次回告知なし)
- personal ローテ 6件: kumagaya_taniku_fes(消滅), green_breeze_fes(消滅), yamaguchi.plants.market, cocoetnico_aya, maebashi_park, kominkasaboten, spice_cafe_titanota。消滅2件は watch-seeds の deadHandles へ

## 恒久化
- coverage-sweep.py: 見出しが自分の開催日を書いているとき、終了日の無い見送りに31日の幅を取らないよう修正。iggy POP UP(12/12)が 11/23 の VESSEL meets だいだら植物店の見送りに店名で当たり、取りこぼし候補から消えていた。自己テスト2件追加、45日の巡回を回して新たな誤検知 0 件を確認
- 柏屋商店の LEAFLA 見出しはジャンル語を持たず in_scope で落ちる(LEAFLA の前段は外せない)。今回は記事番号の巡回で拾った

clone 削除済み
