# agave-event-update 2026-11-30(月)

## 掲載(new-events.json → sync-events)
- 山奥屋の多肉 単独販売会 in 埼玉 2026-12-20 わぴあ(和光市)。organizer_unlisted_dates。主催 @yamaokuya_ta29 DgTrnyVAZoa
- SPECIES NURSERY × Yocto plants スペシャル販売イベント 2026-12-19〜20 ザ・ガーデン港北NT店。coverage_gaps。主催 @thegarden_kouhoku.nt DgCsMXbB9G3
- KISARAZU C&S FAIR 10th Special Edition 2027-04-29 かずさアカデミアホール。organizer_unlisted_dates。@sabosabostore.jp DgT-LezSmg6(organizerIg は既存回と同じ kisarazu_c_and_s)
- chie gotoh 多肉植物寄せ植え＆植木鉢 販売会 2026-12-19 shironeko(鎌倉)。Google 検索。主催 @shironekokamakura Df0xvMAGHyI
- 最初の3件は sync-events 成功、time / admission の書き戻しなし。4件目は push 済み

## 見送り(rejected-events.json)
- アガベ好きの集い(@welcome_showhey、春日井、第39回 12/13)。closedGatherings.openMeetupPrecedent。seriesWide
- leaf+ 12月の催し(@leafplus114 DgTzXqgkT2c)。WS とフリマだけ(workshopOnly)
- 再評価待ちの期限切れ2件(LaLa Botaniq 第二回、肉niku PALETTE FESTIVAL)を revisit=false で確定

## Step0
- coverage-sweep: errors 0、gap 1件(SPECIES×Yocto)→掲載。truncatedUnresolved の「第39回アガベ好きの集い」→見送り
- scan-organizer-posts 107件を目視。CI 信号4件を処理(掲載2、reviewed 1、ガーデン系 WS 1は対象外)
- Google 検索 4本(中止・延期1本を含む)。中止・延期に該当なし
- search-demand: agave-event-update 宛て 0件
- watch-sources 巡回: 日曜のみ

## 日次メール
- updates_section_drift: 11/29 に event-monitor が既存回へ統合して消した shumatsu-botanical-shizuoka-2026-12 の「掲載」記録が更新欄の先頭に残っていた。site-updates.json から外した
- rejected_revisit_expired 2件: 上記のとおり確定
- needs_browser の未処理 0件

## 恒久化
- scripts/track-updates.py: 消えた slug の name が残った回の name / aliases にあれば merged とし、その slug の記録を更新欄から外す。自己テストを追加

clone 削除済み
