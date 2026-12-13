# site-health-check 2026-12-14

- 構造: 詳細2(chroma-agave-fair-saginuma-2026-12 / kodo-vol5-motoshima-2026-11)・トップ・ガイド(agave-winter-hardiness)・ランディング(pref/toyama)を ?cb 付きで確認。event-hero / eh-spec あり、canonical 正常。JSON-LD は詳細 Event+BreadcrumbList(+FAQPage。鼓動は startDate 2027-04-10 に更新済み)、トップ WebSite+Organization+BreadcrumbList+ItemList、ガイド Article+BreadcrumbList、pref CollectionPage+BreadcrumbList。壊れた画像 0、375幅で横はみ出しなし
- アフィリエイト: tag=aganavi-22 のみ。.aff-shop-btn は詳細6、.rk-card は詳細3・ガイド3、.aff-mercari は詳細・ガイドに1(pref は無しで仕様どおり)。.aff-bar は 375幅のガイドで is-shown、デスクトップ幅の詳細では DOM に無い
- コンソール: エラー 0
- Actions: 12-06 以降の100件で failure 0。cancelled は pages build のみ(後続 push による取り消し)
- audit: urgent 0(12-07〜12-14 ずっと0)。info は coverage_gap_stale 3(巡回の後に掲載・見送り済み)、organizer_unlisted_dates 1(タニトピア序章の来場案内。掲載済み)、organizer_post_span_differs 1(棘ト鹿。reviewed 済み、12/16 で消える)
- 修正(search-demand の site-health-check 分、上位3件):
  - /archive/2026/(植物イベント 2026): 年別アーカイブの題名・description・h1 を「植物イベント」と年で始まる形にし、件数と開催予定数を書いた(generate-landing-pages.py。archive/<年>/ 全頁)
  - /organizer/picnic.king.plants/(キングプランツ): 題名・h1・description がすでに名前と次回で始まっているので --no-change
  - agave-coffee-tokidoki-watashi-fujioka-2026-12(アガベ): 一般語で回の別名ではないので --no-change
- キュー: pending-judgments 0件

## 週次の自己点検
1. 直近7日のレポート(12-08〜12-13 は毎日4本そろう): 2回以上出た失敗なし
2. audit-history: urgent 0 が継続。upcoming は 156〜184 で推移(今日 158 は daily 前の手元値ではなく CI の値)
3. search-demand: 上記3件を --log で記録。evaluations の revert 対象なし
4. pending-judgments: 0件
5. task_run_gap 0、task_run_never_recorded 0。task-runs-unpushed.json の runs は空。work\_transfer.patch(12-07 の「朝1本にまとめる」変更。反映済み)を _to_delete\ に移した
6. プレイブック: 70.8KB(上限72KB。先週 68KB)。日付の付いた行は11か所。来週も増えたら §3 の経緯の行を縮める
