# 日次メールの項目は、報告する前に直す

目崎の指示(2026-09-29)は「積み残し、異常あり、他所に出ていて当サイトに無いイベントは、報告だけでなくそのまま直して、その結果を報告する」。
メールは「判断が必要なこと」「サイトに反映したこと」「タスクが直せずに残っていること」だけを載せ、どれも無い日は送らない(`build-health-mail.py` の冒頭)。
掲載は events.json の差分から出るが、修正は `log-fix.py` の記録からしか出ない。

## 誰がいつ

- 時刻は architecture §2。メールは9時までに届く。
- **工程2 `agave-event-update` が主担当。**本業(巡回と掲載)の後に、次の節のとおり直す。
  その日の巡回結果は、工程1の起動記録が出す合図(`crawl-request.json`)で 06:3x に出ている。
- 工程5 `event-monitor` は残りを拾う。工程2が届かなかった分と、そのあとに出た分。
- **メールは `event-monitor` の最後に送る。**直し終えたら `python3 scripts/request-run.py mail --task event-monitor` で
  `mail-request.json` を書き、他の変更と一緒に push する。health.yml が作り直して監査し直し、メールを送る(約10分)。
  忘れるとその日のメールは昼の保険(schedule)まで出ない。
- event-monitor は同じ回の中なので組み込みブラウザを使える。ブラウザが要る項目はその場で片づける。
  片づかないものだけ `log-fix.py --kind needs_browser --action skipped` で翌朝に渡す。
  `--detail` は「ブラウザ要: 何をどこで確かめるか」。agave-event-update は本業の前に
  `python3 scripts/log-fix.py --open --kind needs_browser` を見て拾い、片づけたら同じ kind と target で fixed か reviewed を書く。
  event-monitor のレポートの「未対応」は翌朝のタスクに届かない。

## 何をどう直すか

- 始める前に `python3 scripts/audit.py` と `python3 scripts/build-health-mail.py` を回し、⚠ の項目を上から片づける。
  直し方は項目の下の「直し方」に出る。ここに写さない。直し方を足すときは `audit.py` のその検査の note に書く。
  手元の audit に出る生成物の古さ(直した回の `index_card_body_drift` など)はメールに出ない。
- 直した1件ごとに `log-fix.py` で記録する。`--kind` は項目の末尾の [ ] の中、`--action` の使い分けは `log-fix.py` の冒頭。
  ```
  python3 scripts/log-fix.py --task agave-event-update --kind coverage_gaps \
      --target "ボタの市 meets ビカク横丁 (2026-10-25)" --action listed \
      --detail "主催 @botanoichi の告知 Dds5U7DN2Vf で裏取り"
  ```
- リンク切れ(開催前の回。`build-health-mail.py` の出力に出る)は、まず手元から HEAD と GET で引き直す。CI にだけ 204 や 429 を返す相手があり、生きていれば reviewed。
  切れていれば主催の新しい告知 URL に差し替える。サイトのトップも休止やメンテナンスの頁なら、主催の Instagram を url と organizerIg に入れ、
  画像がその告知頁のものなら告知頁を imageSource に残す。見つからなければ skipped に理由。
- 直せなかった項目は `skipped` に理由を書く。メールには出ないが、翌日のタスクが同じ調べ直しをしないための記録になる。
- メールの「直せずに残っていること」に出るのは、合図を押す前の監査に出ていて残った項目だけ(`build-health-mail.py`)。合図の後に出た項目は翌朝に直す。
- `pending-judgments.json` に積むのは、listing-policy に規則が無い類型に出会ったときだけ。`doNotEscalate` の項目は積まない。
- `auto-fix-log.json` は CI が運ぶデータ(`audit._CI_CARRY_DATA`)。`log-fix.py` の変更も push に含める。push しない記録はメールに届かない。
- 合図を押した後は、health のログの `New events added` と本文を見る。`send=False` で終わっても workflow は緑になる。
  `mail-state.json` の `lastMailedOn` が今日でなければ送っていないので、その日に限り `mail-request.json` を押し直す。
