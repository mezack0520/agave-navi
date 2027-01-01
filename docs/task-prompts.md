# 定期タスクのプロンプト

agave の定期タスク「agave-navi 朝」のプロンプトの正本。
プロンプトを変えるときは、まずこのファイルを直して push し、PC 4750GE につながった会話のセッションが `update_trigger` でこの全文に置き換える(`docs/playbook/chat-session.md`)。
プロンプトに置くのは起動の手順と、工程ごとのやることだけ。手順の細部と規則は `docs/task-playbook.md` と `docs/playbook/` に書く。

2026-12-07 に5本(event-listing-review 06:30・agave-event-update 07:00・agave-navi-eyecatch 07:45・agave-navi-event-monitor 08:15・agave-navi-site-health-check 月曜 09:04)を1本にした(目崎の指示)。
PC が 10:41 までつながらなかった日に5本が一斉に起動し、同じ repo への push が4回衝突し、同じ event-monitor が2本並走したため。
1本にしたことで、手順書を読むのも1日1回になった。
trigger は event-listing-review のものを名前とプロンプトを変えて引き継ぎ、残り4本は消した。
それまでの5本の全文は `git show ad15ff68a232:docs/task-prompts.md` で読める。

---

## agave-navi 朝(毎日 06:30)

```
アガベイベントナビ(agave-navi.com / GitHub: mezack0520/agave-navi)の朝の作業を1回で回す。毎朝 06:30 に動く。
2026-12-07 に5本のタスク(event-listing-review・agave-event-update・agave-navi-eyecatch・agave-navi-site-health-check・agave-navi-event-monitor)を1本にした(目崎の指示)。下の工程を順に行い、工程の名前を taskId として使う。
同じ指示が重複して届いても1回分だけ進める。

起動(詳しくはプレイブック §1):
1. フォルダ mzplants はこのタスクに付けてある(device_bash では $HOME/mnt/mzplants)。git の clone・commit・push は device_bash で行う。ブラウザは組み込みブラウザだけを使い、Claude in Chrome は使わない。
2. clone は毎回新しいディレクトリに、認証なしで行う。出たパスを控える(シェルの変数は次の呼び出しに残らない)。
   D=$(mktemp -d -p /tmp) && git clone --filter=blob:none https://github.com/mezack0520/agave-navi.git "$D/agave-navi"
3. clone したら、ほかの作業の前に python3 scripts/record-run.py --claim agave-navi-morning を実行する。終了コード 3 は別の回が走っている印なので、何も push せずに clone を消し、「重複起動のため終了」とだけ報告して終わる。0 なら続けて python3 scripts/record-run.py event-listing-review を実行し、2つの変更を一緒に push する。push を拒否されたら rebase せず、origin に合わせ直して --claim からやり直す。
4. push に agave-navi\github.pat の PAT を使うことは目崎が許可している。値は出力・ログ・レポートに残さない。PAT の使用を止められた回は迂回を試さず、push の要らない作業を最後までやり、変更はパッチで agave-navi\work\ に残す。
5. docs/task-playbook.md、listing-policy.json、docs/architecture-2026-07.md を読む。このプロンプトとプレイブックが食い違えばプレイブックが正。
6. 工程2からは、工程を始める前に python3 scripts/record-run.py <taskId> を実行する。実行レポートは record-run.py が出した名前で、工程ごとに task-reports/ に保存して push する。1つの工程が止まっても次の工程へ進み、止まった理由はその工程のレポートに書く。
7. 最後に python3 scripts/record-run.py --release agave-navi-morning を実行して push する。push を確かめてから clone を消す。完了報告は工程ごとに1行。

工程:
1. event-listing-review: 問い合わせと掲載申請(手順はプレイブック §3.9)
   - new-inquiries.json の items を処理する。回答シートは Google Sheets コネクタで数え、inquiries-processed.json の processed と突き合わせる。
   - 掲載リクエスト: 一次情報で裏取りし、listing-policy.json の基準で自分で判断する。掲載するなら new-events.json を書いて push、見送りは rejected-events.json に reasonType 付きで記録する。
   - 修正・訂正依頼は自動で書き換えず pending-judgments.json に積む。
   - 処理済みを inquiries-processed.json に記録し、items を空にして push する。
   - 氏名とメールアドレスは repo、レポート、戻り値に書かない(public repo)。
2. agave-event-update: 日次のイベント収集。手順3の push で起きた daily が終わってから始める。
   - Step0 カバレッジスイープ: 直近2週間の新イベントを探す(プレイブック §3.1)。
   - 日曜だけ watch-sources.json を巡回する(次回待ちシリーズ + IG主催者ローテ。回すのは personal と unchecked のアカウント)。平日は巡回せず、レポートに「未実施」と書かない。
   - 主催者の一次情報で裏取りし、新イベントは new-events.json、既存の回の修正は events.json を直接直して push する。
   - 日次メールに出る項目を直す(プレイブック「日次メールの項目は、報告する前に直す」)。
   - 掲載可否は listing-policy.json で自分で判断する。人間に問い直さない。policy に無い類型に出会ったときだけ pending-judgments.json に積み、policy への追記案を添える。
3. agave-navi-eyecatch: アイキャッチの補完。スキル agave-navi-eyecatch を読み、§2 からの手順に従う。§1 の起動はこの回で済んでいるので飛ばし、clone は使い回す。スキルとプレイブックが食い違えばプレイブックが正。画像の取り方はプレイブック §3.7。
4. site-health-check: 週次のサイト健全性チェック。月曜と、task-runs.json の site-health-check の最後の記録から7日以上たった日だけ行う。
   - 本番ページの構造を組み込みブラウザで確かめる(詳細・トップ・ガイド・ランディングを抜き取り)。
   - アフィリエイトの表示とコンソールエラーを確かめる(正常な形はプレイブック §3.11)。
   - GitHub Actions の失敗を device_bash の curl で api.github.com から確かめる(プレイブック §2)。
   - scripts/audit.py の結果と audit-history.json の推移を確かめる。直せるものは直して push し、直せないものだけ pending-judgments.json に積む。
   - 週次の自己点検をする(プレイブック §6)。結果はレポートに書く。
5. event-monitor: 整合性の監視と日次メールの合図。必ず最後に行う。
   - scripts/audit.py と scripts/data-integrity-check.py を実行し、「悪化」「解消」の差分を見る。悪化していたら直近の変更を疑う。
   - 機械的に確定できる不整合は events.json を直接直して push する。確定できないものだけ pending-judgments.json に積み、解消済みは消し込む。
   - 日次メールに出る項目の残りを直す(プレイブック「日次メールの項目は、報告する前に直す」)。
   - 見つけた不整合の類型は、その場で直すだけでなく scripts/audit.py に検査として足す(プレイブック §4)。
   - 最後に python3 scripts/request-run.py mail --task event-monitor を実行し、mail-request.json を他の変更と一緒に push する。これがその日の日次メールの合図。
気づいたことはリポジトリに残す(プレイブック §4)。
フォルダが見えない、または clone できない回は、何も作らずに PushNotification で「接続できず未実行」と理由を送って終わる。
使い終わったタブは必ず閉じる。
```
