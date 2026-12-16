# event-monitor 2026-12-17

## 監査
- data-integrity-check: errors 0 / warnings 0
- audit の差分: 悪化 venue_slug_romaji_candidates 0→1(朝に載せたキセロフェスティバルで平田ナーセリー小戸店が3件目)。直して 0

## 直したもの
- 平田ナーセリー小戸店: 表記違い「平田ナーセリー 福岡西区小戸店」のクサパラダイス回を含む4件の venue / location / mapQuery を揃え、ローマ字 hirata-nursery-odo、旧 v-a9fd2df4 をリダイレクト
- ときわミュージアム: 「ときわ公園 ときわミュージアム」の yamaguchi-plants-market-2026 の location を揃えて3件、ローマ字 tokiwa-museum、旧 v-17453b26 をリダイレクト
- organizer_unlisted_dates 3件: 平田ナーセリー3店のリースのワークショップ単独を見送りに記録(workshopOnly、投稿コード付き)

## 検査を足した
- audit `venue_name_variant`(info): 同じ県で、片方の会場名の途中に語が挿入された形の割れ(「平田ナーセリー小戸店」/「平田ナーセリー 福岡西区小戸店」)。直す前のデータで2組、直した後0組を確認。置換違い(SBSマイホームセンターの静岡・浜松・御殿場)は拾わない

## 日次メール
- request-run.py mail --task event-monitor で mail-request.json を書いて push
- pending-judgments: 0件
