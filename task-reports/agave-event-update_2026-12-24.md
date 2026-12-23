# agave-event-update 2026-12-24(木)

daily(06:32〜06:41)の完了を待ってから反映した。

## 掲載 63件(new-events.json)
- Lier.多肉フェスティバル 2〜5月の巡業ほか 42件: 主催 @lier_succulent の日程表 DhSlCMnEtdi(会場は画像の一覧で確認)。会場の決まった28回、県だけ決まった12回(tbd)、栃木 大正堂、魁！多肉祭！
- 鴻巣クリスマスマーケット(12/26〜27): 主催 @landz_old_land DgXcEdAzpUD。40店のうち植物10店と作家鉢2店
- 山城愛仙園 新春展示即売会(1/2〜11): @aisenen_togeya DhMKvrcTMqj と公式サイト
- ISHECOLLE 新春福ガチャ(1/2〜3): @ishecolle_shop DhSVSfRkZNl
- 桃色マルシェ vol.1(1/17 福島市): @momoiro_tani_club DgtmbGYn-lM
- 花土有楽 あかぎ園芸 多肉植物販売会(1/24・2/6 伊勢崎市): @rinarina__3 DgyMYhUyiGG。本文の曜日が逆だったので画像の日付と曜日で確定
- 多肉屋豆屋(1/24 岡山市): DhNiA7CzFvG。保留から掲載
- AGAVE TRAIVE(2/21 松阪市)、Bizarre plants outlet ver.6(4/4 津市): 主催 @kaikon_ningen Dg40dnnukrB
- LOCAL PLANTS MARKET(3/13〜14 大分市): @_plants_dealer_ DhIC-L3x6iW
- ミニ植物フリマ(3/14 久喜市): @kei_s_pavone DhKWxI1E0hC
- BTS 2nd(4/10 大分市): @bepputanikushow DfzM-RbprWs
- HORTISAN 第2回(4/25 渋谷): @hortisan_ DfMO24dkhUe
- タニフェス Vol.7(4/29 旭川市): @tanifes_asahikawa DgCPxqTmkPE
- ピクニックガーデン 5回(4/29・5/1・6/13・8/1・9/12): @picnic.king.plants DOVkkAvk_hK
- GREEN BASE AWAJI(5/9 洲本市): @green_base_awaji DgAFzhLyxI2
- THE BOTANICAL WORLD vol.4(5/15〜16 糸島市): @the_botanical_world_fukuoka De6Rg5Otzuw
- がまごおり多肉フェスタ in 三重(5/16 四日市市): @gamagori_taniku_festa DfDqGgAAVkC

## 既存の回の修正
- collect-plants-2027-04: 4/24〜25 → 5/8〜9 に変更。主催が 11/3 に告知していた(DfSaDYijwMc)
- santafe-shunensai-2027-02: 会場・時間・出店数を記入して tbd を解除
- shokubutsu-chudoku-vol3-2027-02: 別の書き方を aliases に追加
- 会場の表記を揃えた: ビッグルーフ滝沢、はら笑楽交、四季の里

## 見送り
- マルシェ000(真岡 12/26、植物は約2割)、関東東海花の展覧会、板橋マルシェ、神栖のメダカ販売会、つながるマルシェ in ミナテラス、はっぺの多肉、姫路カクタス 1/3、リエールハウス 2月・4月
- 保留: Lier. 関西方面(3/21)と宮城または岩手(4/3)、ボタニカル横丁 4/18、MEDAKA × PLANT 5/3
- 保留の見直し: サニードロップ(会場側の告知なし)

## コードの修正
- coverage-sweep: NextMeet を当月から5か月先まで見る。入れた日の巡回で、4〜5月の未掲載が8件と Collect Plants の日程変更が出た
- audit.organizer_reschedule_unapplied: 主催が告知した変更後の日を持つ回が無ければ鳴らす
- audit.duplicate_event_same_source: 巡業の日程表から立てた県の違う回を数えない
- sitelib.pdf_to_text: 1頁の失敗で全体を捨てず、#page の頁だけを読む。daily に poppler-utils を追加
- 会場3件(アンフォーレ、ツインメッセ静岡、マルタス)のローマ字 URL と転送を追加

## Step0
- coverage-gaps: errors 0。1件 → 掲載。巡回を広げた後の9件も掲載か修正
- scan-organizer-posts: 130投稿の一覧を読んだ
- LEAFLA 記事番号: 前回の右端 8221。8224〜8261 の12件を読んで照合。右端 8261
- Google 検索: 中止・延期 1月ほか。掲載済みの回の中止は無い
- search-demand: agave-event-update の指示は無い
- watch-sources 巡回: 日曜のみ
