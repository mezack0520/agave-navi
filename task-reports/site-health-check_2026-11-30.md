# site-health-check 2026-11-30

- 構造: 詳細2(bizarre-plants-night-day-2026-12 / okibota-december-2026-sunshine)・トップ・ガイド(agave-winter-hardiness)・ランディング(tag/cactus・pref/osaka)を ?cb 付きで確認。canonical 正常、JSON-LD は詳細 Event+BreadcrumbList+FAQPage、トップ WebSite+Organization+BreadcrumbList+ItemList、ガイド Article+BreadcrumbList、ランディング CollectionPage+BreadcrumbList。壊れた画像 0、375幅で横スクロールなし、サイトの資源の 404 なし
- アフィリエイト: tag=aganavi-22 のみ、旧ID agavenavi-22 なし。.aff-shop-btn は Amazon と Yahoo!(valuecommerce)。.rk-card は詳細3・ガイド3。.aff-mercari は詳細・タグ・ガイドで枠の先頭、pref は無しで仕様どおり。.aff-bar は 375幅で is-shown、1280幅で DOM に無し。コンソールエラー 0
- Actions: 11-23 以降の240件で failure 0。cancelled は pages build 29件(後続 push による取り消し)
- audit: urgent 0(11-29 の updates_section_drift 1 は翌日に解消)。info は eyecatch_candidates_pending 1(chie-gotoh-…-kamakura-2026-12。アイキャッチのタスクが拾う)
- 修正(search-demand の site-health-check 分):
  - /guides/adenium-wintering.html: 題名を「アデニウムの耐寒温度は10℃: 砂漠の薔薇の種類別の冬越しと温度管理」に、description・lead の書き出しを耐寒温度に、見出し「種類別の耐寒下限」→「種類別の耐寒温度」
  - /region/*/: h1 を「{地方}地方の植物イベント」に。題名と description は 11-23 の変更を評価中なので触らず
  - midorigakuen-mini-akashi-2027-05: description の書き出しを「緑楽宴miniは、…植物イベント「緑楽宴」の小規模版」に
  - search-demand.py: /organizer/ を一覧扱いして、主催の頁に着地している語句を series_page に出していた。seriesLanded の3件(多肉園おひさま・平田ナーセリー・山奥屋)はすべてこの誤り。主催の頁を除き、自己テストに1行足した(修正前のコードで落ちることを確認)。多肉園おひさまは --no-change で記録
- キュー: pending-judgments 0件

## 週次の自己点検
1. 直近7日のレポート28件: 2回以上出た失敗なし。未対応は 11-29 の1件(ときめきマルシェ tbd のキュー)のみ
2. audit-history: urgent 0 が継続。task_run_gap と inquiry_review_gap は 11-29 から0。何週も動かない項目なし
3. search-demand: 上記の4件を --log で記録。evaluations の revert 対象なし
4. pending-judgments: 0件
5. task_run_gap 0。task-runs-unpushed.json の runs は空。work\: 先週 _to_delete\ に移した event-monitor_2026-11-07.patch が1週間残っていたので、残りの patch・bundle・候補 json・new-events* の37件を _to_delete\ に移した。work\ に残したのは _eyecatch_tmp・_transfer.patch/.bundle・task-prompts.md・task-runs-unpushed.json。_to_delete\ の削除は目崎が行う
6. プレイブック: 67KB(上限72KB)。日付の付いた行は8か所で増減なし、経緯の追記の節は無し

clone 削除済み
