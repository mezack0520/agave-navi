# event-monitor 2026-12-18

- data-integrity-check: events 935、errors 0、warnings 0
- audit: 悪化 venue_slug_romaji_candidates 0→1(キヤッセ羽生が petit to Wonder Market 第2回で3件目)。sitelib の _VENUE_ROMAJI_RAW に kiyasse-hanyu、_VENUE_REDIRECTS_RAW に v-20967642 を足した。daily の再生成まで venue_redirect_broken が1件出る見込み
- 手元の build-health-mail: 残る項目は上の1件のみ。直した
- 開催直前で主催を API で読めない回 6件のプロフィール確認: NATURAL FINKEES(@ozco_event 12/16「あと2日」)、NB GARDEN FESTA(@nb_garden2015 12/17 出店準備)、たにチュー草納め(@toningogo 12/13 開催告知)、多肉ビバマルシェ(@taniku.viva.marche 配置図)は中止・時短の告知なし。路地裏ボタニカル(@rojiuranogibousi)は最新投稿が9月で確認できず、イイモノレボリューションは organizerIg なし
- 不整合の自動修正: なし。pending-judgments: 0件(積み増しなし)
- mail-request.json を書いて push(request-run.py mail)
- site-health-check は前回 2026-12-14 から4日で、月曜でもないため今日は対象外
