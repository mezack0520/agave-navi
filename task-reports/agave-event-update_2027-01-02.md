# agave-event-update 2027-01-02(土)

daily(06:32〜06:40)の完了を待ってから反映した。

## 掲載 12件(new-events.json)
- RAINBOW PLANTS 新春初売り＋プレオープンセール(1/3〜5 仙台市): 主催 @rainbow_plants2024 DhnmeigzFvy。値引きが中心だが、移転先の店を初めて開ける回なので storeSale.include のグランドオープンとして載せた
- 多肉植物販売会 in PREMIUM MARKET(1/11 福田屋宇都宮店): 主催 @tochitani2027 Dgn61OeSfoA
- 植物販売会 H&M GARDEN(3/6 宇都宮市): 主催 @bears_palm Dhjzd6UMpaA
- 多肉と雑貨のときめきマルシェ 3/14 古代蓮の里・3/21 群馬県庁前: 主催 @tokimeki_marche の自己紹介欄。保留の記録を消した
- marché de parterre vol.1(3/21 宇都宮市): 主催 @marche_de_perterre DhnOhDhsllo。LEAFLA topics8545 から。11店のうち6店が多肉植物の店
- 多肉と雑貨のマルシェ 2027(3/28 鹿児島県、会場は未発表): 主催 @syurea522 DhnQKuFJZ9d
- 植フェス 千葉ニュータウン店(4/3〜4): 主催 @gardencenter_joyfulhonda DhhmRR0Mnvp
- 栃木多肉フェス in ゆうがおパーク(4/17〜18 下野市): 主催 @tochitani2027 Dfx1FKLScK2。出店者 @viverohiro の年間予定で見つけた
- LAST BBA(4/24〜25 倉敷市): 主催 @bba_e.w Dhorukqol3O
- konan Green labo 2027(5/22 江南市): 主催 @bonikai2024 DhcwUrUj7-r
- BINGO BOTANICAL BASE vol.2(6/6 福山市): 主催 @bingo_botanical_base_official DhmTQrJCNHv

## 修正
- BOTANICAL MONSTERS 2027: 出店者数を28店にし、雨天の扱いと飲食の店数を当日の案内に入れた
- BINGO BOTANICAL BASE vol.1: 主催の IG と会場の住所を入れた
- 布袋駅東駅前広場の地図の位置を駅の東側に直した
- ジョイフル本田 千葉ニュータウン店の会場の頁をローマ字の URL にした

## 見送り 23件
- 値引き・くじ・景品だけの店頭企画、会員の総会、対象外のジャンル、総合の催し
- 保留: 植フェス 守谷店と瑞穂店(出店者未発表)、ナゴリバ 山口(4/3)と農マルシェ 岡山(4/11)は出店者の予定だけで主催の告知が無い
- 浦部陽向園 西宮阪急(1/12〜19)は催しの名前と主催が出ておらず保留を続ける

## Step0
- coverage-gaps: errors 0、候補 5件(すべて見送り)。truncatedUnresolved 7件は対象外のジャンルか初売りセール
- scan-organizer-posts: 260投稿のうち、12/31 以降の投稿と、開催日が 1/23 以降の投稿を読んだ。12/30 以前に投稿された 1/22 までの分は前日の回が読んでいるので読み直していない
- LEAFLA 記事番号: 右端は 8610。8525〜8610 を読んだ
- Google 検索 22本: 中止・延期 1月と2月ほか。掲載済みの回の中止は見当たらない
- 主催を API で読めない直前の回: @ta2qlo、@yu_taniku_、@sekaijunosizuku の最新の告知は開催の案内。@artplantswork と @nb_garden2015 の投稿一覧に中止の告知は見当たらない。矢吹町の多肉植物展は主催の IG が無く確かめていない
- search-demand: 担当の指示は0件

## 手順書
- listing.md: 保留の見直しで主催の自己紹介欄を「続きを読む」まで読むことを足した
