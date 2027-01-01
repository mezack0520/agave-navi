# 取りこぼしを探す

## 3.1 取りこぼしを探す(Step0)

- 機械の巡回は `scripts/coverage-sweep.py`(daily)。LEAFLA の日付別(先45日)、NextMeet の月別、まとめブログ、主催公式の一覧、PUKUBOOK を読み、
  events.json と rejected-events.json のどちらにも無い回を `coverage-gaps.json` に出す(日次メールの `coverage_gaps`)。
  `coverage_sweep_broken` が出ている日は、候補が0件でも取りこぼしなしの証拠にならない。巡回を先に直す。
  候補が出た理由や当たった相手は `python3 scripts/coverage-sweep.py --explain --days 1` で見られる。
  LEAFLA の候補には主催の IG(`org`)、会場と住所(`place`)、会期(`span`)が付く。裏取りは `org` の投稿から始める。
- アグリゲータ3社(LEAFLA、NextMeet、PUKUBOOK)は互いに取りこぼす。
  会場公式のカレンダーにしか出ない大型の回もある(なばなの里、富山県中央植物園、京都パルスプラザの日本シャボテン大会)。
- `coverage-gaps.json` は巡回した時点の写しで、その後に載せた回と見送りを記録した回は `coverage_gap_stale` に分かれる。
  掲載済みの回が候補に残り続けるなら、アグリゲータ側の呼び名を該当の回の `aliases` に足す。
  auto-fix-log に書くだけでは消えない(`coverage_gap_logged_but_open`)。
- `truncatedUnresolved`(途中で切れた見出し)は毎日1件ずつ既存に当てる。切れた見出しは範囲の判定にも同一の判定にも使えない。
- `manual-sweeps.json` は、自動巡回が読めなかった日に手で回した記録。回った日に `lastSweptOn`、`lastScope`、`history` を更新し、
  回れなかった日は進めない(`manual_sweep_stale`)。
- 主催の投稿は `ig-organizer-watch.py`(daily)が読み、`organizer-posts.json` に置く。
  CI の信号(`organizer_unlisted_dates`)は主催の告知と、年まで書いた先の日付(募集や振り返りの投稿も、120日前まで)だけなので、
  **朝のタスクは `python3 scripts/scan-organizer-posts.py` の一覧(約130行)を目で読み、末尾の募集は `recruit`、当日の案内は `visit` に書く。**
  主催の告知と読めた行だけ開いて裏取りし、ワークショップ単独、値引きだけ、営業日の案内は見送りに記録する。見送りの reason に投稿のショートコードを書くと、その投稿の日付は翌日から一覧にも信号にも出ない。
- LEAFLA の新着は記事番号(`/blogs/media/topics<番号>`)で引く。番号は飛び番で、404 が10件以上続いた先に記事がある。
  leaf-laboratory.com のタブで `/blogs/media/event-list` を fetch し、本文の `topics<番号>` のうち前回の右端より大きいものだけを1件ずつ fetch する。並列にすると 429 で塞がる。
  h1、開催情報の表、参考サイト欄の IG 投稿を抜けば開かずに選別できる。見た右端をレポートに書く。
- Google 検索は、タブを `https://www.google.com/search?hl=ja&tbs=qdr:w2&num=20&q=...` へ navigate し、javascript で `a h3` を拾う。
  タブからの fetch は JS 必須のリダイレクト頁(「数秒たってもリダイレクトされない場合は」)しか返さず、`a h3` が0件になる。
  1回の起動で30本前後が上限(間隔1.5〜2秒)。空の頁や CAPTCHA が出たら、解かずに打ち切る。その日は主催公式のニュース頁(curl)と LEAFLA の連番で代える。
  Instagram のタブからは google.com を fetch できない(CORS)。WebSearch では Instagram の告知はほぼ拾えない。
- 検索のスニペットは、別の投稿のキャプションや別の出店者の予定表を混ぜて出す。知識パネルの入場料と営業情報は出典にしない。
- watch-sources の巡回(次回待ちのシリーズと、主催の IG のローテ)は日曜だけ行う。目崎の決定。
  平日は Step0 の検索と coverage-gaps の照合だけにし、レポートに巡回の「未実施」を書かない。
  ローテはブラウザで回り(§3.6)、回すのは `apiStatus` が personal と unchecked のアカウントだけ。
  順番は前回のレポートから決めず、`revisit=true` の見送りの reason と name に出る handle のうち、personal のものと watch-sources に居ないものを先に回す。
- 主催公式サイトの「イベント一覧」と、生産者が投稿の末尾に貼る「出店・販売会予定」は、1回で巡業ぶんが取れる。
  取りこぼしを裏取りするときは、会場のイベント一覧まで開く。
- NextMeet の月別は coverage-sweep が当月から5か月先まで見る。大型の回と主催の年間予定はそのくらい前に出る。
- 主催の年間予定の投稿は本文を最後まで読み、出ている回を全部載せる。次の回をプロフィールの自己紹介欄にだけ出す主催もある。
- 掲載済みの回の延期は、新しい回を探す検索語では拾えない。毎回1回 `多肉植物 OR アガベ イベント "中止" OR "延期" <対象月>` を検索する。
  主催の投稿に出たものは `organizer_post_span_differs` と `organizer_unlisted_dates` に出る。
- アグリゲータとまとめブログは出典に使えない(`blockedUrlDomains`)。拾ったら主催の告知で裏取りする。
  アグリゲータは中止や休会を反映せず、一行要約は参加条件(「即売会はありません」など)を落とす。
  LEAFLA の参考サイト欄の IG 投稿は、別のイベントを指していることがある。見出しの催し名が同じ出店者の別の催しの名前のこともあり、名前は主催の告知から付け、アグリゲータの見出しは aliases に残す。
- 一度も掲載したことのない主催は watch-sources に入らない。主催だと分かった handle は `watch-seeds.json` に足す(出店者の handle は足さない)。
  開いて存在しなかった handle は同じファイルの `deadHandles` に `checkedOn` 付きで足す。
- `search-demand.json` の `actions` のうち `by` が `agave-event-update` のものは、検索されているのに載っていない催しの手がかり。`priority` の高い順に1日3件まで、その語句で検索して裏取りする。
  `events` があるものは終わった回の名前で検索されている。その次の回の告知を主催の一次情報で探す。
  見つかれば載せる。掲載済みの回の呼び名なら aliases に足す。どの場合も `python3 scripts/search-demand.py --log <id> --change '<したこと>'` で記録する。
  載せなかった(告知が無い、催しでない)ときは `--no-change` を付ける。記録した指示は8週出ない。
