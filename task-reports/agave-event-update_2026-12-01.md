# agave-event-update 2026-12-01(火)

## 掲載(new-events.json → sync-events 成功、REJECT なし、書き戻しなし)
- はなみちるさんの多肉販売会(ジョイフルエーケー屯田店) 2026-12-05〜06。主催 @joyfulak_gardencenter DgWjTm8E9BK(scan-organizer-posts)
- タニトモフェス2026 2026-12-06 倉敷市民会館。出店者 @temo2929 の投稿から主催 @tanitomo2022 DfBDosFnzc8 で裏取り
- 植祭2027 新春初売り 2027-01-09〜10 DCM21浜松店。主催 @global_botanical_jam DgX5Unjy3yk
- PLANTS FES vol.5 2027-03-21〜22 ニンジニアスタジアム。coverage_gaps。主催 @plants_fes_ehime DgKRYiBN7hk
- KKT多肉FES vol.7 2027-03-28(会場未発表、tbd)。主催 @kktsucculentfes DgXwgfHzhZ8(plannedDate)

## 既存の回の修正(events.json)
- okibota-march-2027-sunshine に aliases「オキボタ with 緑ノ風 2027」「緑の風 with オキボタ MAX 2027」。coverage_gaps の候補は同日・同会場の同じ回(緑ノ風との共催)

## 見送り
- HAMACHO MIDORI MARKET: 既存の見送りどおり。organizer_unlisted_dates の新投稿3件のショートコードを reason に追記

## Step0
- coverage-sweep: errors 0、gap 2件 → 掲載1、既存に統合1
- scan-organizer-posts 120件を目視。CI 信号2件(HAMACHO)を reviewed
- Google 検索 5本(中止・延期1本を含む)。未掲載・中止の新規なし
- search-demand: agave-event-update 宛て 2件を --no-change で記録(ボタの市は2026年度終了、きさてらすは次回告知なし)
- LEAFLA の記事番号巡回は未実施
- watch-sources 巡回: 日曜のみ

## 日次メール
- build-health-mail: 送る項目なし。needs_browser の未処理 0件
- eyecatch_candidates_pending 7件は 07:45 の agave-navi-eyecatch に任せた

clone 削除済み
