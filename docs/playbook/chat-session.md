# 会話のセッションがやること

## push する

1. クラウドの clone でコミットし、`git format-patch -1 --stdout` を `/mnt/user-data/outputs/<毎回違う名前>.patch` に書く。
   clone したら `git config core.hooksPath scripts/githooks` を1回実行する(手順書の大きさの関門。定期タスクの clone には record-run.py が入れる)。
   `device_commit_files` は同じ `stagedPath` を2回送ると最初の中身を書くので、名前は毎回変える。
2. `device_commit_files` で `mzplants\agave-navi\work\_transfer.patch` に置き、両側の sha256 を突き合わせる。
   パッチの中身を device_bash のコマンド文字列に写さない。写すと内容が変わる。
3. device_bash で `/tmp` に新しく clone し、名義を設定して `git am --3way` で当て、PAT で push する。
   拒否されたら `git pull --rebase` して押し直す。
4. 押したら §2 のとおり CI の結果を見る。

## タスクが残したパッチを当てる

タスクが残したパッチ(`work\<taskId>_<日付>.patch`)は、作られた時点の土台の写しになっている。
`git apply --include=<手で直したソースとデータ>` で必要なファイルだけを当て、生成物と運ぶデータ(`task-runs.json`、`auto-fix-log.json`、`mail-request.json`、`audit-*.json`)は取り込まずに作り直す。
push できなかった日の起動日は、パッチを当てた回が `task-runs.json` の history に足す。

## 定期タスクとプロンプト

- 定期タスクは claude-code-remote の trigger で、`list_triggers` で一覧と最後の実行が見える。時刻は architecture §2。
- agave の定期タスクは「agave-navi 朝」の1本で、工程を順に回す。
- 「このPCが必要」で、PC 4750GE で動いている。フォルダはタスクの編集画面でしか付けられない。
- プロンプトは、4750GE がリンクされている会話のセッションが `update_trigger` で書き換える。
  結果に「prompt re-signed by 4750GE」と出れば反映済みで、フォルダ、承認の設定、スケジュール、実行の履歴はそのまま残る。
  呼ぶ前に `get_device_info` が deviceName `4750ge` を返すのを確かめ、返らないうちは呼ばない。
  リンクされていないときに呼ぶと `needs_device_approval`(no_signed_approval)が返り、何も変わらない。
  デスクトップアプリで開いた会話でも1通目ではリンクされず、2通目で `mcp__remote-devices__*` が届くことがある。
  作り直し(`create_trigger` と削除)はしない。実行の履歴と PC の紐づけが消える。
- プロンプトに置くのは起動の手順(clone の場所、record-run.py、プレイブックを読む)と、そのタスクのやることだけにする。手順と規則はプレイブックに書く。
  プロンプトの正本は `docs/task-prompts.md`。変えるときはまずそこを直して push し、それから全文を当てる。
- プロンプトの変更の提案は、定期実行が `pending-judgments.json` に積む(§1 の 7)。
  目崎が承認すると `approvedOn` が付き、日次メールの「承認済みのプロンプト変更」に出る。4750GE につながった会話のセッションが当てる。
  当てたら、戻り値か `list_triggers` の本文が `docs/task-prompts.md` と一致するのを確かめ、`resolved` に移して push する。
