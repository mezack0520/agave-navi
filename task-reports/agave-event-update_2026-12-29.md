# agave-event-update 2026-12-29(火)

daily(06:32〜06:41)の完了を待ってから反映した。

## 掲載 7件(new-events.json)
- 世界樹の雫 大宮マルイ(1/3〜5 さいたま市): @sekaijunosizuku Dhb8QHCkUqC。時刻は告知に無いので入れていない
- 園芸屋たなか 新春初売り(1/3 尼崎市): @engeiyatanaka DhfTy0uSlVK。交配家 miya の苗と新しい命名株を売る企画があるので storeSale.include
- 山奥屋の多肉 単独販売会 あきる野(2/28)・半田(3/14)・二本松(4/11): @yamaokuya_ta29 DhU5T92BYPd。会場ごとに1件
- 伊勢志摩キャラバン(3/21 伊勢市): @kumakiri55 Dg9I3dth51J
- GREEN FIELD BOTANICAL FESTIVAL in GREEN PARK(5/29〜30 北九州市): @earthwalk_plants・@greenfield_botanicalfes DhdMkTyHXX_

## 見送り 8件
- 値引き・福袋・ガチャだけの店頭企画: マルニガーデン、SiLO BOTANICAL LiFE、PLUMP PLANTS、t_plants_labo
- 主題が対象外: ヨコヤマコーデックスアートギャラリーの鉢の福箱、Patina の生花の出店、スマイルぷちマルシェ
- 保留: 浦部陽向園 西宮阪急イベント(1/12〜19)。告知の曜日が暦と合わず、催しの名前も主催も分からない

## 保留の見直し 3件
- ICHIGOの植物市(1/10 倉敷市): 主催の告知は見つからない。継続
- charm 新春初売り直売会(1/9〜10): 品目は未発表。継続
- POP UP STORE at ひの芽(1/10〜11): 品目はストーリーでしか出ないので、見送りで確定

## Step0
- coverage-gaps: errors 0、候補 1件(掲載)。truncatedUnresolved 6件は山野草・食用・盆栽・観葉・ダリア・冬牡丹で対象外
- scan-organizer-posts: 167投稿の一覧を読んだ
- LEAFLA 記事番号: 前回の右端 8404。8405〜8475 を見た。右端 8446
- Google 検索 14本: 中止・延期 1月ほか。掲載済みの回の中止は無い
- search-demand: agave-event-update の指示は0件

## 直したこと
- 山奥屋の3会場は 12/24 の投稿の末尾にあり、scan-organizer-posts.py の一覧が冒頭140字しか出さないため4日見落としていた。冒頭に入らない日付は前後の文を続けて出すようにした。直す前のデータで3会場の文が出るのを確かめた。
