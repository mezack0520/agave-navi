# agave-event-update 2026-12-23(水)

daily(06:32〜06:40)の完了を待ってから作業した。

## 掲載 7件(new-events.json)
- THE LAST POP-UP OF THE YEAR(12/26 植物天國・熊本市): 主催 @_plantsheaven_ DhARFGUEZXe。LEAFLA の新着から
- もっと小さな植物展(12/25〜26 高松市): 主催 @ku.t.m.23 DhPccRHy-ap。LEAFLA の新着から
- 第3回 ハッピーグリーンDays(3/14 宇都宮市): 主催者 @rinarina__3 DhMZ6TLi0Xc。LEAFLA の新着から
- NEW YEAR SALE FOR AGAVE LOVERS(1/2〜3 直方市): 主催 @earthwalk_plants DhQYbZ6HdAF。organizer_unlisted_dates から
- FUJIYAMA DAYS LITTLE GREEN PARK 2027春(4/17〜18 富士市): 主催 @fujiyama_days DhNdUa_P9tx。organizer_unlisted_dates から
- 第3回 岐阜みどりのマルシェ(3/27 大野町): 主催 @gifumdrnmarche Dg9DYpmT93p。出店者の予定表から
- 多肉植物展(12/27〜1/24 矢吹町 KOKOTTO): 広報やぶき 12月号の PDF に会期と会場が出たので、保留から掲載

## 既存の回の修正
- happy-green-days-minaterrace-tochigi-2026-12: 中止に変更。告知は @rinarina__3 DhIFMs-SFch(12/19)で、会場のアカウントには出ていない
- gifu-midori-marche-2nd-2026-09: 主催名、organizerIg、会場の表記を記入
- monster-plants-2nd-marugame-2026: 主催を記入

## 見送り
- TOKIWA 推し植物ショー、garage TOYOHASHI クラフト教室、ボタらいふ 年始初売り
- 保留: のう緑マルシェ(2/7 うちだ農園)。出店者の予定表だけ
- 保留の見直し: モンスタープランツ(主催 @aim.craftgarden)、タニクCAMP(主催 @000mai000)。主催が分かり見張りに追加。どちらも告知はまだ無い

## 見張りの追加(watch-seeds.json)
- aim.craftgarden、000mai000、rinarina__3、lia_kumamoto

## コードの修正
- audit.organizer_unlisted_dates: 日程変更の告知に書かれた変更前の日(previousStartDate)を未掲載と数えない
- タグ ユーフォルビア が3件になったので、ローマ字の URL と旧 URL の転送を追加

## Step0
- coverage-gaps: errors 0、gaps 2 → 見送り2。truncatedUnresolved 6件は対象外
- scan-organizer-posts: 112投稿の一覧を読んだ
- LEAFLA 記事番号: 前回の右端 8178。一覧にある 8185〜8221 の10件を読んで照合。右端 8221
- Google 検索 10本: 中止・延期 1月(該当なし)、アガベ 1月、多肉 3〜4月、ビバモール本庄、保留の裏取り
- search-demand: ビバモール本庄は掲載済みの3回で足りており、記録のみ
- watch-sources 巡回: 日曜のみ
