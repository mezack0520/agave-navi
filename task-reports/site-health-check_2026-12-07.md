# site-health-check 2026-12-07

- 起動: 全タスクが 10:41 JST にそろって起動(予定は 06:30〜08:15)。PC 側の遅れ。daily は crawl-request の push で 10:42 に走り成功
- 構造: 詳細2(lier-taniku-festival-kariya-2026-12 / vandaka-plants-christmas-popup-ebisu-2026-12)・トップ・ガイド(agave-seedling)・ランディング(pref/aichi・category/marche)を ?cb 付きで確認。canonical 正常、JSON-LD は詳細 Event+BreadcrumbList(+FAQPage)、トップ WebSite+Organization+BreadcrumbList+ItemList、ガイド Article+BreadcrumbList、pref CollectionPage+BreadcrumbList。壊れた画像 0、375幅で横はみ出しなし
- アフィリエイト: tag=aganavi-22 のみ、旧ID agavenavi-22 なし。.aff-shop-btn は Amazon と Yahoo!。.rk-card は詳細3・ガイド3。.aff-mercari は詳細・ガイドで枠の先頭、pref・category は無しで仕様どおり。.aff-bar は 375幅で本文の枠を過ぎると is-shown(translateY 0)、1024幅では DOM に無い
- コンソール: エラー 0(自分が開いた誤URLの404のみ)
- Actions: 11-30 以降の220件で failure 0。cancelled は pages build のみ(後続 push による取り消し)
- Actions(この回の push の後): Health Check 47732405975 が failure。ci-push.sh の再試行で auto-fix-log.json が remote(agave-event-update の log-fix 追記)と衝突し、生成物でないので止まった。メールは送られており、送信記録は event-monitor が fc784f850 で入れ直した。恒久化: merge-events-3way.py に --items を足し、ci-push.sh が auto-fix-log.json を (on, kind, target) の1件単位で3方向マージする。self-test 追加、実データで往復一致を確認。プレイブック §3.10 の該当行を更新
- audit: daily 後で urgent 0。daily 前の手元実行で出た status_date_mismatch 26 ほかは暦の検査で、daily 後に0。info は coverage_gaps 3・cancel_suspects 1・cancel_watch_unreachable 2・organizer_unlisted_dates 2・eyecatch_candidates_pending 2(同時に走っている朝のタスクの担当)
- 修正(search-demand の site-health-check 分、上位3件):
  - /guides/fourth-class-mail-plants.html(第四種郵便 日数): 題名の先頭を日数に、description と lead の書き出しで日数(翌々日か3日後、土日休日は配達なし)に答えた
  - hanatomofesta-10th-makuhari-2027-04(花友フェスタ 2027): aliases に「花友フェスタ2027」「花友フェスタ 2027」、description の書き出しに名称と開催日
  - /organizer/*/(多肉もろもろ市場): 主催の頁の description を次回の日付・回名・会場で始まる形に(generate-landing-pages.py。115頁)
- キュー: pending-judgments 0件

## 週次の自己点検
1. 直近7日のレポート28件: アイキャッチで同じ主催の商品写真・店の案内を毎日 --not-flyer で捨てていた(キムタロウ14件、キングプランツ10件、Lier 8件/回ほか、6日連続)。eyecatchlib.noisy_accounts を足し、直近30日に notFlyer を3件以上捨てた主催は出典の投稿でない候補を CI が出さないようにした。該当10主催。self-test 追加・通過。プレイブック §3.7 に1行
2. audit-history: urgent 0 が継続(11-29 の1件のみ)。upcoming_no_image は 68〜78 で横ばい(metric。新規掲載が画像なしで入るため)
3. search-demand: 上記3件を --log で記録。evaluations の revert 対象なし
4. pending-judgments: 0件
5. task_run_gap 0、task_run_never_recorded 0。task-runs-unpushed.json の runs は空。work\ の古い _transfer.bundle(11-03)と task-prompts.md(11-10、repo の版より古い)を _to_delete\ に移した。_to_delete\ は先週移した分を含め59件残っており、削除は目崎の手作業待ち
6. プレイブック: 68KB(上限72KB)。日付の付いた行は8か所で増減なし、経緯の追記の節は無し

clone 削除済み
