# agave-event-update 2026-12-16(水)

daily(06:35〜06:41)の完了を待ってから作業した。claim のコミットに skip ci を付けて daily が起きなかったため、合図を押し直した(プレイブック §1 の 5 に追記)。

## 掲載 4件(new-events.json)
- 山ルシェ -YAMARCHE-(12/19〜20 MENOSYAMA): 主催 @menosyama_official Dg64byZRFYb
- 第二回 ビザールプランツ買い納め祭り(12/27 Stella Gallery Shinjuku): 主催 @felicita_plants Dg68VrCRhOX
- 四国造園 多肉初売り(2027/1/3 四国造園): 主催 @shikokuzouen Dg7Y3S5Na9E
- はみもろ(2027/3/14 道の駅北はりまエコミュージアム): 主催 @taniku_moromoro_ichiba Dg4f6l3BuU0(12/13回の御礼投稿で次回3/14を告知)

## 見送り 4件
- たにくふぁ～む ユニモールイベント(1/23〜24ほか): 出店予定表 Dg2NLTqkwtr のみ、主催が店かユニモールか不明(unverified / revisit / seriesWide)
- Valentine Market(2/6〜7 フラリエ): 庭園主催の総合マーケット、内訳未公開(undisclosed / revisit)
- 西三河カクタスクラブ 新年会・例会: 総会・品評会・交換会で年会費制(policy / seriesWide)
- 荻野善史 POP UP(1/9〜24 カトーエンゲー東京): 陶芸家の作品展(policy)

## 既存の回の修正
- gamagori-taniku-festa-7th-2027-03: 主催 Dg8oQP1Txff の改称「第7回 蒲郡多肉グルメフェスタ」に名称・説明・出典を合わせ、time 10:00〜15:00 を入れた(time_vs_organizer_post)
- cham-plants-hanbaikai-protoleaf-futako-2026-12: aliases に「CHAMアガベ販売会」(coverage_gaps)
- yamayama-menosyama-2026-08: organizerIg を補完

## 日次メールの項目
- 手元の build-health-mail: 残る項目は new-events.json の取り込み待ち(押した後に sync-events が取り込む)と上の time 1件のみ。time は直した
- needs_browser の open: 0件

## Step0
- coverage-gaps: errors 0、gaps 5 → 掲載3、別名2。truncatedUnresolved 6件(対象外。買い納め祭りは今回掲載)
- scan-organizer-posts: 133投稿を読んだ。新規は四国造園 多肉初売り、山ルシェ、はみもろ3月、荻野善史 POP UP、西三河カクタスクラブ
- Google 検索 7本: 多肉 1月 2027、アガベ販売会 開催決定、塊根 2月 2027、中止・延期 12月、ユニモール 多肉、フラリエ 多肉 2月、ビザールプランツ買い納め祭り ほか。中止の新規は無し(糸島ばりよか多肉市は反映済み)
- search-demand(by agave-event-update): 0件
- 開催直前で主催を API で読めない回: 0件
- watch-sources 巡回: 日曜のみ
