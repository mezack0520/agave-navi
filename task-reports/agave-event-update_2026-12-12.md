# agave-event-update 2026-12-12(土)

daily(06:32〜)の完了を待ってから作業した。土曜なので watch-sources の巡回はしない。

## 掲載(new-events.json → sync-events)
- odaengei-shinnen-hatsuuri-kaisei-2027-01: coverage_gaps(NextMeet)。主催 @yu_taniku_ の告知 Dgruuxlgrkw。出店8組の合同初売り(storeSale の外部出店者あり)。住所は会場 @odaengei の自己紹介(金井島2088)
- otsujiya-popup-engeiya-tanaka-2026-12: scan-organizer-posts。主催 @engeiyatanaka DgucA7aCQP8(12/27 10-16時)
- taniku-no-matsuri-manyo-2027-04: scan-organizer-posts。主催 @d.plants.s DgztfCLICHP(第11回 4/18)
- 園芸屋たなかが掲載3件目になるため sitelib の _VENUE_ROMAJI_RAW(engeiya-tanaka)と _VENUE_REDIRECTS_RAW(v-5336d26b)を足した
- 合流前に複製の clone で merge と audit を回し、duplicate_event_entry / same_name_upcoming は0件

## 見送り(rejected-events)1件
- キムタロウ さくら植物園店 12/12 の有人販売 DgzxmMwH7R6(recurringShopHours)

## 日次メールの項目
- 手元の build-health-mail(作業前): 0件(send=False)
- needs_browser の open: 0件
- coverage_gaps 1件: 掲載して log-fix に記録

## Step0
- coverage-gaps: errors 0、gaps 1(上記)、truncatedUnresolved 3(前日と同じ3件。いずれも対象外)
- LEAFLA 記事番号: 一覧の右端 7814(前回と同じ)。7815〜7840 は全て 404。右端 7814
- scan-organizer-posts: 145投稿。上記2件を掲載、1件を見送り、ほかは対象外
- Google 検索 2本(中止・延期 12月、12月の販売会)。中止の新しい告知なし(糸島ばりよか多肉市は中止で反映済み)、ほかは掲載済み
- search-demand(agave-event-update 向け): 0件
- rejected_revisit_due / stale: 0件
- 開催直前で主催を API で読めない回: grateful-days-11th-arakawa-engeiten-2026-12(@arakawa_plants)、ehime-taniku-shokubutsu-zakka-hanbaikai-2nd-2026-12(@namba_plants)。最新投稿に中止・時短なし
