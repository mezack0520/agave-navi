# agave-event-update 2027-01-01(金)

daily(06:32〜06:41)の完了を待ってから反映した。

## 掲載 8件(new-events.json)
- 多肉植物のちんまいマルシェ(1/11 香川県高松市): 主催 @ginrinya_bicycle DhTyW5ouuPv。Google 検索で見つけた。coverage-sweep には出ていない
- 山奥屋の多肉 単独販売会 in 堺(2/14): 主催 @yamaokuya_ta29 DhmgC2VN_0N
- 植祭 GLOBAL BOTANICAL JAM 2027(3/13〜14 静岡県浜松市): 主催 @global_botanical_jam のプロフィールの開催スケジュール。きっかけは @en_joy_unite_69 Dhnf-NYo6mB
- まちの駅 笠間宿 多肉祭 6/6・7/4・10/24・11/14・12/5: 主催 @minicar_ya_san の年間予定 DfMvZT6v994。4月までしか載せていなかった

## 修正
- GREEN HEADS NURSERY POPUP(1/11 静岡市): 時間を 10:00〜16:00 にし、出典・説明文・駐車場の案内を直した
- 植祭 2026夏に organizerIg を入れた
- 浜松市総合産業展示館の会場の表記を2回で揃えた

## 見送り 4件
- lien succulent のワークショップ(1/23)、中山園芸の寄せ植えWS(1/16)、PLANTS2306 新春SALE(1/4〜31)、伊豆高原クラフト展(3/28)

## Step0
- coverage-gaps: errors 0、候補 1件(掲載)。truncatedUnresolved 6件は対象外か見送り済み(TaiShoDo の初売り)
- scan-organizer-posts: 202投稿を読んだ
- LEAFLA 記事番号: 一覧の右端は 8524 で前日から動いていない
- Google 検索 23本: 中止・延期 1月と2月ほか。掲載済みの回の中止は無い
- 千葉県柏市の多肉イベント(1/9〜11)は取り下げ名簿の主催の告知なので扱わない
- 主催を API で読めない直前の回: @nb_garden2015、@ta2qlo、@yu_taniku_、@sekaijunosizuku の最新の告知は開催の案内。@artplantswork の投稿一覧に中止の告知は見当たらない。矢吹町の多肉植物展は主催の IG が無く確かめていない
- search-demand: 「カワシマ種苗 イベント」1件。次の回は掲載済みなので変更なし

## コード
- recruitlib: 「出店者募集はしておりません」を募集の投稿と読む誤検知を直した(petit to Wonder Market)
