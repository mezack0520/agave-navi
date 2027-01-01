# タスク運用プレイブック

定期タスクと会話のセッションが共通で使う運用手順。
タスクは自分のプロンプトを編集できないので、運用の知識はプロンプトではなく、このファイルと `docs/playbook/` に書く。
**タスク自身が更新してよい。**書き方は §4 に従う。

このファイルには、どの工程でも要ることだけを置く。作業ごとの規則は `docs/playbook/` に話題で分けてあり、工程を始めるときに §3 の表で読む。

2026-11-08 より前の全文と経緯は `git show 79e146e491f1:docs/task-playbook.md` で読める。

---

## 1. 起動時の手順

1. **実行環境。**定期タスクはクラウドのスケジュール済みタスクで、PC の device_bash と組み込みブラウザを使う。
   フォルダ mzplants はタスクに付けてある(device_bash では `$HOME/mnt/mzplants`)。
   見えない回は `device_request_folder_access` を1回だけ試し、通らなければその旨をレポートに書いて終える。
   ブラウザは組み込みブラウザ(`mcp__remote-devices__Claude_Browser__*`)だけを使い、Claude in Chrome は使わない。
   Chrome は2台つながっていて、無人の実行では選べない。
   git の clone、commit、push は device_bash で行う。クラウドのコンテナからの push は 403 になる。

2. **clone 先は毎回一意なディレクトリにする。**
   ```
   D=$(mktemp -d -p /tmp) && git clone --filter=blob:none https://github.com/mezack0520/agave-navi.git "$D/agave-navi"
   ```
   - 公開リポジトリなので clone に PAT は要らない。PAT を使うのは push だけ。
   - `--filter=blob:none` は過去の版のファイルの中身を、要るときに取りに行く clone。全部取ると 289MB・33秒、これで 150MB・11秒。
     `git log` や `git show <sha>:<path>` はそのまま使える。
   - 名義は `mezack0520 <88774621+mezack0520@users.noreply.github.com>`。
     手順5の `record-run.py` が repo に設定するので、それより前にコミットしない。
   - `/tmp` 直下の固定名(`/tmp/agave-navi`、`/tmp/audit_out.txt` など)は前のセッションの残骸で書けないことがある。
     作業ファイルも `$D` の中に置く。
   - PAT(`agave-navi\github.pat`)を読む操作は、自動モードの分類器に止められることがある。
     止められたら別の読み方を試さない。push の要らない作業(監査、レポート)は最後までやり、
     変更は `git diff` で `work\<taskId>_<日付>.patch` に残し、レポートの先頭に「push できず。PAT の使用を止められた」と書く。
     会話のセッションがそのパッチを当てて push する。
   - 終わったら clone を消す。push が通ったこと(`git fetch` 後の `git status -sb` が ahead 0)を確かめてから、
     clone したときに出たパスをそのまま書いて `cd / && rm -rf /tmp/tmp.XXXXXXXX` を実行し、`ls` で消えたのを確かめる。
     シェルの変数は次の呼び出しに残らないので、`rm -rf "$D"` は何も消さずに終わる。
     レポートに「clone 削除済み」と書く。push できなかった回は消さず、パスと理由をレポートに書く。

3. このファイル、`listing-policy.json`、`docs/architecture-2026-07.md` を読む。経緯は `docs/history.md` にあり、要るときだけ読む。
   `docs/playbook/` は、工程を始めるときにその工程の分を読む(§3 の表)。

4. プロンプトとプレイブック(このファイルと `docs/playbook/`)が食い違えば、プレイブックが正。

5. **起動直後に、同じ回が2本走っていないかを確かめてから、起動記録を書いて push する。**
   ```
   python3 scripts/record-run.py --claim agave-navi-morning
   python3 scripts/record-run.py event-listing-review
   ```
   - `--claim` は `task-runs.json` の `locks` に、起動時刻と回の印(clone の場所から作る)を書く。
     終了コード 3 は、別の回が4時間以内に起動してまだ終わっていない印。何も push せずに clone を消して終える。
     スケジューラは1回の予定で2本起こすことがある。
   - この push のコミットメッセージに `[skip ci]` を付けない。付けると crawl-request.json の合図が daily を起こさない。コミットメッセージの本文に説明として書いた文字列でも効く。`[skip ci]` は合図ファイルを含まないコミットにだけ付ける。
   - 2つの変更を一緒に push する。**拒否されたら rebase しない。**`git fetch` と `git reset --hard origin/main` で合わせ直し、`--claim` からやり直す。
     先に通った回の印が見えれば 3 で終わる。CI のコミットに先を越されただけなら印は無いので、そのまま押し直せる。
     rebase で衝突を解くと、相手の印を自分の印で上書きして2本とも走る。
   - 工程2からは、工程を始める前に `python3 scripts/record-run.py <taskId>` を実行する。`<taskId>` は工程の名前で、
     `event-listing-review`、`agave-event-update`、`agave-navi-eyecatch`、`site-health-check`、`event-monitor`。
     出力の「読む」の行のファイルを読んでから始める。同じ回で一度読んだファイルは読み直さない。
   - 台帳には工程ごとに起動日(JST)が入る。台帳は `task-runs.json`、event-listing-review だけは `new-inquiries.json` の `reviewedOn` と `reviewedHistory`。冪等なので何度呼んでもよい。
   - 終わりではなく最初に書く。成果物が無い回は push されないので、終わりに書く設計だと記録だけが落ちる。
     完走したかどうかは成果物とレポートで分かる。
   - 実行レポートは工程ごとに、record-run.py が出す行(`実行レポート: task-reports/<taskId>_<日付>.md`)の名前のまま保存して push する。
     日付は JST。実行環境の `date` は UTC なので、朝9時前は前日になる。
   - 最後に `python3 scripts/record-run.py --release agave-navi-morning` で印を done にして push する。
     落ちて release できなかった回の印は4時間で無視される。人が見ていて、前の回が落ちたと分かっているときだけ `--claim agave-navi-morning --force` で取り上げてよい。
   - プロンプトにはこの3つ(`--claim`、工程ごとの record-run.py、レポートの保存)が要る。record-run.py を呼ばない工程は監査 `task_run_never_recorded` に出る。

6. **shell が起動しない回は、起動記録を `work\task-runs-unpushed.json` に残す。**
   形は `{"runs": [{"taskId": ..., "date": ...}]}`。次に push できた回が最初に流し込む。
   ```
   python3 scripts/record-run.py --flush-worklog "<mzplants>/agave-navi/work/task-runs-unpushed.json"
   ```
   台帳に入った項目だけが `runs` から消える。転記の漏れを探すときは `task-reports/` のファイル名を起点にする。

7. **定期実行はプロンプトを書き換えない。**
   変えたいプロンプトは `pending-judgments.json` に提案として積む(対象のタスクと、置換前 → 置換後)。
   台帳に taskId を足したら、同じ回にそのタスクのプロンプトへ record-run.py の行を入れる提案を積む。
   当てるのは会話のセッション(`docs/playbook/chat-session.md`)。

8. **日次メールに出る項目は、報告する前に直す。**手順は `docs/playbook/mail-items.md`。

置き場(mzplants は `C:\Users\yujim\iCloudDrive\Claude\Projects\mzplants`):
- PAT: `mzplants\agave-navi\github.pat`
- 受け渡し(repo の外): `mzplants\agave-navi\work\`
- 実行レポート: repo の `task-reports/<taskId>_YYYY-MM-DD.md`

---

## 1.5 どこから何に届くか

| | device_bash(PC) | クラウドのコンテナ |
|---|---|---|
| github.com | clone、push とも通る。push は PAT | clone は通る。push は 403(プロキシ) |
| api.github.com | 通る。ジョブのログは PAT 付きで取る | 不通 |
| agave-navi.com | 通る | 通る |
| Instagram の画像(CDN の署名付き URL) | curl で取れる | curl で取れる |
| 画像や PDF を目で見る(Read) | できない | `device_stage_files` で取り込めばできる |

Instagram の本文とプロフィールは組み込みブラウザで読む(§3.6)。
到達性は変わる。「不通」と書いてあっても、まず1回叩いて確かめる。

---

## 2. 書き込み手順

- push は PAT(`mzplants\agave-navi\github.pat`)で行う。PAT の値は出力、ログ、レポートに残さない。
  401 なら再発行が要る旨を `pending-judgments.json` に積んで終える。PAT は `.github/workflows/` も push できる。
- ワークフローは push で起こす。`workflow_dispatch` と `repository_dispatch` は PAT でも 403。
  朝の巡回(`crawl-request.json`)と日次メール(`mail-request.json`)の合図は `scripts/request-run.py` が書き、
  週次エンリッチは `enrich-request.json` の push で起きる。
  CI が `GITHUB_TOKEN` で押したコミットはワークフローを起こさないので、ループしない。
- 新しい回は `new-events.json` に書き、sync-events が取り込む。既存の回は `events.json` を直接直す。
  `new-events.json` に既存の slug を入れると sanity-check が黙って落とし、ワークフローは成功で終わる。
- `events.json` と `new-events.json` を同じ push に入れない。`scripts/`(sitelib.py の会場ローマ字など)も daily を起こすので同じ。daily と sync-events が同時に走り、片方が cancelled になるか衝突する。
  押す前に、データを書くワークフロー(daily、sync-events、health)が走っていないことを確かめる。
  events.json の push は daily を起こす(約8分。`daily.yml` の paths)。続けて new-events.json を押すなら、その daily が終わるのを待つ。
  daily、health、週次は同じ concurrency group で、待ちは1本しか置けない。
- 生成物(`scripts/ci-generated-paths.txt` に並ぶもの)の中身は手で直さず、`bash scripts/build-all.sh` で作り直す。
  rebase で衝突したら、衝突したのが生成物だけかを `git diff --name-only --diff-filter=U` で確かめてから、生成物は捨てて作り直す。
  ソースが衝突していたら中身を見て解く。
  `git pull --rebase` のあとは、コミットや push を続ける前に終了コードと `git status` で rebase が終わっているのを確かめる。`;` でつなぐと、衝突の印が入った JSON がそのまま push される。
- repo は public で、監査結果も公開される。氏名、メールアドレス、トークンは repo、レポート、戻り値に書かない。
- JSON はファイルごとにインデント(1か2)と末尾改行が違う。元の書式で書き戻し、`git diff --stat` で差分が自分の変更だけかを見る。
- 手元で `audit.py` を回したら、`audit-results.json` と `audit-history.json` を `git checkout` で戻してからコミットする。結果は CI が書く。
  その日の daily(status の更新と再生成)が入る前に回すと、暦で決まる検査(`status_date_mismatch`、`index_card_drift` など)が
  前日に終わった回の数だけ出る。結果は daily を pull してから読む。
- 押したら結果を確かめる。CI は device_bash から api.github.com で見る。一覧とジョブ一覧は無認証、ログは PAT 付き。
  ```
  curl -s "https://api.github.com/repos/mezack0520/agave-navi/actions/runs?per_page=20"
  curl -s "https://api.github.com/repos/mezack0520/agave-navi/actions/runs/<id>/jobs"
  curl -s -L -H "Authorization: Bearer $PAT" "https://api.github.com/repos/mezack0520/agave-navi/actions/jobs/<id>/logs"
  ```
  本番は `agave-navi.com` に一意なクエリ(`?cb=<日付>`)を付けて読む。
  `raw.githubusercontent.com` と web_fetch は URL ごとに古い版を返すことがある。

---

## 3. 作業ごとの規則

工程を始めるとき、その工程の行のファイルを読む。`python3 scripts/record-run.py <taskId>` がこの表から読むファイルを出す。

| ファイル | 中身 | 読む工程 |
|---|---|---|
| `docs/playbook/inquiry.md` | §3.9 問い合わせフォーム | `event-listing-review` |
| `docs/playbook/sweep.md` | §3.1 取りこぼしを探す(Step0) | `agave-event-update` |
| `docs/playbook/listing.md` | §3.2 載せる前の照合、§3.3 載せるかの判断、§3.4 一次情報の読み方、§3.5 項目の書き方、§3.8 中止と日程変更の見張り、§3.10 CI と自動処理の癖 | `agave-event-update`、`event-listing-review`(掲載リクエストか訂正依頼のある回) |
| `docs/playbook/instagram.md` | §3.6 Instagram の読み方、§3.7 アイキャッチの取り方 | `agave-event-update`、`agave-navi-eyecatch` |
| `docs/playbook/mail-items.md` | 日次メールの項目は、報告する前に直す | `agave-event-update`、`event-monitor` |
| `docs/playbook/code.md` | §3.11 サイトの作りを変えるとき、§3.12 監査と指標の読み方、検査の足し方、コードを直すときの原則 | `site-health-check`、`event-monitor` |
| `docs/playbook/weekly.md` | §6 週次の自己点検 | `site-health-check` |
| `docs/playbook/chat-session.md` | push の手順、プロンプトの当て方 | 会話のセッション |

---

## 4. 自己改善のやり方

気づいたことは repo に残す。置き場は上から順に選ぶ。

| 気づいたこと | 置き場 |
|---|---|
| 機械で止められる誤り | コード。監査の検査、取り込みの入口、生成器 |
| 掲載の判断の基準 | `listing-policy.json` |
| 作業の手順と注意 | このファイルか `docs/playbook/` の該当する節。1〜3行 |
| 何が起きたか、いつ何を変えたか | コミットメッセージと `docs/history.md` |

手順書の書き方:
- 規則は今の形だけを書く。日付の付いた経緯、「追記」の節、点検の記録を足さない。経緯はコミットメッセージに書く。
- 古くなった行は書き換えるか消す。「※訂正」を重ねない。
- 1つの規則は1か所にだけ書く。同じ話題の行があれば、足さずにその行を直す。
- コードや listing-policy に入った規則は、ここではその場所を指すだけにする。
- コードのコメントも同じ。今の理由を短く書き、何が起きたかはコミットメッセージに書く。`audit.py` には5行以上のコメントが150か所ほど残っていて、多くは経緯。直すついでに縮める。
- どの工程でも要ることだけをこのファイルに書く。1つの作業でしか使わない規則は `docs/playbook/` に書く。
- 1つの文書には上限がある(`scripts/playbook.py`。大きさは `python3 scripts/playbook.py --sizes`)。上限を超えるコミットと、9割を超えた文書に足すコミットは止まる。
  止まったら、数バイト削って収めずに8割まで縮める。コードや listing-policy に移した規則と古くなった行を消すか、話題で分けて `docs/playbook/` に新しいファイルを作り、§3 の表に1行足す。

---

## 5. 自分を疑うこと

- 存在ではなく機能を確かめる。枠があるかではなく見える位置にあるか、生成されたかではなく全件載っているかを見る。
  見た目の変更は、スクリーンショットを見るまで完了と言わない。
- スクリプトは成功件数だけでなく、除外と欠落も出す。
- 検算は、増えたかではなく減っていないかを見る。
- push と本番の確認に `raw.githubusercontent.com` や素の URL の web_fetch を使わない。古い版が返ると、直したのに直っていないと読むことも、消したのに残っていると読むこともある。
- 前回より悪化していたら、まず自分の変更を疑う(`audit-history.json`)。
- レポートに書く件数は前回のレポートから写さず、数え直す。
