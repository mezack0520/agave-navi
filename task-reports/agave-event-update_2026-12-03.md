# agave-event-update 2026-12-03(木)

## 掲載(new-events.json → sync-events)
- はみもろ(2026年12月) 12-13 道の駅北はりま。rejected_revisit_due の保留を確定。主催 @taniku_moromoro_ichiba DgHl-bRoEqS(9:00頃〜15:00)、出店者一覧 DgWmZH2yrVy
- らはちゅ〜クリスマス 12-13 LahainaGarden。保留を確定。主催の12月カレンダー DgN7zTtkgiG(10:00〜14:00)
- 芝の香×アガベ＆エケベリア Green Marche 12-13 道の駅たかねざわ。保留を確定。主催 @tyutyu_ivt の12月スケジュール DgXXAUuk4I9
- 畑とアトリエ 多肉愛溢れる特別マルシェ 12-27 あぜみち中央市場(宇都宮)。同じスケジュール投稿で発見
- Grateful Days 11th 還暦祭 12-12〜13 荒川園藝店(泉大津)。LEAFLA topics7492 → @arakawa_plants DgbfBcGx3Pq。本文の曜日は暦とずれ、チラシ画像の 12/12(土)・13(日)を採用
- 多肉植物即売会・ワークショップ 12-05〜06 道の駅グランテラス筑西。LEAFLA topics7514 → @agave_adenium21 DgcgU6wE6Qr
- 2026FINAL多肉フェア 12-05〜06 ザ・ガーデン港北NT店。scan-organizer-posts → DgbxtfME_gZ(ina-hana の新着株の放出)

## 見送り(rejected-events.json)
- 姫路カクタス 即売会 12-06(producerHouseMonthly)、園芸屋たなか 44周年(値引きのみ)、US MOOD Vol.2(カーショー)、Regalo 2026(vendorBoothInHostEvent)
- Plants For KUMAMOTO By KEEN JAPAN 12-05〜06: 主催 @keen_japan の告知なし。unverified で保留
- 穂ノ花の予定表の 4/16(がまごおり多肉フェスタ in 兵庫は主催の告知で 4/18、掲載済み)
- MS_kyoto_plants SHOP OPEN DAY と vandaka plants KYOTO の営業日を seriesWide に
- 暮らしを彩るマルシェ(鈴鹿)12-13: 主催 @housecraft.jp に告知なし。revisitedOn を更新して継続

## 恒久化
- coverage-sweep.py: PUKUBOOK の地域頁が年月日の無い札だけのとき(甲信越)巡回失敗に数えていた。札が読めていれば読めた頁に数える。manual-sweeps の pukubook-events を今日の照合で更新
- audit.py: scripts/time-reviewed.json を足し、主催の投稿どうしで時刻が割れて掲載の値を残すと決めた (slug, 投稿) を time_vs_organizer_post から外す。緑楽宴mini 明石(12/01 の 10時〜20時は店の営業時間の書き写し)と らはちゅ〜クリスマス(同日の別企画 LIVE の時刻)を記録。プレイブック §3.4 に1行

## Step0
- coverage-sweep: gap 1件(MS_kyoto 12-19)→ 見送り。truncated 5件は掲載済み・ワークショップ・セール
- LEAFLA 記事番号: topics7479〜7519 を読んだ。右端 7519
- scan-organizer-posts 156件を目視
- Google 検索 4本(中止・延期1本を含む)。中止・延期の新規なし
- search-demand: agave-event-update 宛て 0件

## 日次メール
- 作業前の build-health-mail: 4項目(coverage_source_missing、time_vs_organizer_post、manual_sweep_stale、rejected_revisit_due 4件)→ すべて処理。コピーした clone の audit で該当0
- needs_browser の未処理 0件
- アイキャッチ候補5件は agave-navi-eyecatch に残す

clone 削除済み
