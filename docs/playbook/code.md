# サイトとスクリプトを直す

## 3.11 サイトの作りを変えるとき

- CSS は `style.src.css` を直す。配信用の `style.css` は `scripts/build-css.py` がコメントを落として作る生成物で、直接直すと次のビルドで消える(`css_source_drift`)。
- JS と CSS の中身を変えたら `scripts/sitelib.py` の `JS_VERSION` と `CSS_VERSION` を上げ、`bash scripts/build-all.sh` を通す。
  上げ忘れると CDN と閲覧者のブラウザが旧版を配り続け、検査では見つからない(`css_version_drift`、`js_version_drift` が見るのは頁の参照だけ)。
- 「今日」は `sitelib.today_jst()` と `status-auto.js` の `AEN_TIME` だけで決める。
  JS は `new Date(Date.now() + 9*3600000)` に `getUTC*()` を使い、`getTimezoneOffset()` は使わない(`js_local_timezone_math`)。
- 開催中の回は本体の一覧に混ぜ、件数で節を出し分けない。絞り込みのたびに変わる数を、読み込み時に1回だけ決める分岐の条件にしない。
- スラッグは `sitelib` の `*_slug()`、会場の束ねは `sitelib.venue_key()`、都道府県と地域は `PREF_TO_REGION`、会場が未定かは `is_vague_venue()`、
  画像が汎用かは `is_generic_image_url()`、休日かは `is_rest_day`(祝日を含む)、今週末・来週末は `weekend_span`(土日と続く祝日)で決める。写しを持たない。
- 挿入系のスクリプトは冪等(除去してから挿入)にする。
- 本番を組み込みブラウザで見るとき、ペインが隠れていると `innerWidth` が0、`document.hidden` が true で、
  scroll イベント、IntersectionObserver、CSS トランジションが動かない。
  `resize_window` で 375x812 にし、`scrollTo({top: …, behavior: 'instant'})` のあと `window.dispatchEvent(new Event('scroll'))` を足して見る。
  トップは `localStorage.removeItem('aen_region')` をしてから見る。終わったら desktop に戻してタブを閉じる。
- アフィリエイトの正常な形。`.aff-shop-btn` は Amazon(`tag=aganavi-22`)と Yahoo!ショッピング。楽天の商品が取れず `.rk-card` の無い行だけ楽天もボタンで出る。旧ID `agavenavi-22` が出たら旧版を疑う(`affiliate_dead_tag`)。
  `.aff-mercari` は詳細、タグ、ガイドの枠の先頭(`affiliate-links.json` のリンクはダッシュボードで作ったものをそのまま使う)。
  `.aff-bar` はスマホ幅だけに出て、デスクトップ幅では DOM に無いのが正常。

## 3.12 監査と指標の読み方

- severity は3段階。urgent は壊れている(0が正常)、info は直せる負債、metric は構造上0にならない観測値。
- metric は急に動いたときだけ `metric_moved` で鳴る。直近の中央値から相対30%以上かつ絶対10件以上。
  `upcoming_no_image` と `eyecatch_backlog` は、前回からの新規掲載と外した画像を差し引いた残りで鳴る。新しく載せた回は必ず画像なしで入るため。
- リンク切れは URL 単位で数える。statusCode -1(DNS、タイムアウト、TLS)はリンク切れではない。
- `task_run_gap` の前に `task_run_never_recorded` を引く。動いたかどうかは成果物で見る。`last_run` の SUCCEEDED は会話が終わったことしか示さない。
  台帳に抜けがあれば、`task-reports/<taskId>_<日付>.md`、`git log` の成果物のコミット、`list_triggers` の順に見る。
  レポートがあれば記録の問題、コミットがあれば動いている、どちらも無ければタスクが止まっている。
  全工程が同じ日に揃って抜けたのは、タスクが起動しなかった日(PC 側の停止かスケジューラ)で、repo にもタスクにも原因は無い(監査 `pc_tasks_all_stopped`)。
  ある工程から後ろが揃って抜けたら、その回が途中で落ちている。`task-runs.json` の印が running のまま残る。
  1工程だけの抜けを追う。
- 推移が何週も動かない項目は、担当スクリプトのスキップ条件を先に読む。手が足りないのではなく、手が届く前に return していることがある。

## audit.py に検査を足すとき

```python
add('key_name', '日本語のタイトル', items, note='対処のヒント', severity='urgent')
```

- 直し方は note に書く。項目が出た回だけ、`audit.py` の出力の「直し方」に出る。手順書には写さない。
- urgent は日次メールに出る。0件が正常なものだけにする。常に0にならないものは info か metric にし、metric にするときは0にできない理由を note に書く。
- health.yml は触らなくてよい。メールは severity を見て出す。
- 監査を回せない回は検査を足さない。観測していない不整合への検査は、誤検知でその後の判断を汚す。
- 足したら1回実行して誤検知が無いことを確かめる。直す前のデータにも当て、狙った件数が出ることを確かめる。0件を返す検査は、壊れていても0件を返す。
- 誤検知が止まらない検査は消す。

## コードを直すときの原則

- 規則やデータの語彙を書いたら、それを読む側を同じコミットで足す。テストを足したら、それを呼ぶ側も同じコミットで足す。
- 検出だけを足すと、値を書く側が翌日に戻す。書く側を先に直す。
  書く側に関門を足したら、関門が無かった期間に書かれた値を、開催済みの回も含めて洗う。
- 1つの穴を塞いだら、同じ穴が他の経路に無いかをその日のうちに数える。
- 黙って抜ける分岐(`return ''`、`continue`、当たらない `str.replace`、条件付きの表示)を書いたら、抜けた件数を出力する。
- 同じ列挙や定数を2か所に書かない。`sitelib` に寄せる。
- 検査の母集団から何かを外すときは、外した先を見る検査を同じコミットで足す。
  メールや一覧から節を外すときは、その節だけが読んでいた値を grep して、読む側を移してから外す。
- 同じ項目を2日続けて reviewed や「開催予定のまま」で流したら、記録ではなく規則を疑う。
