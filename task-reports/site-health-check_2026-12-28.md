# site-health-check 2026-12-28

- 構造: 詳細(ozman-shinshun-hatsuuri-bikaku-kaitai-2027-01)・トップ・ガイド2(agave-winter-hardiness、agave-titanota-care)・ランディング(pref/tokyo、this-weekend)を ?cb 付きで確認。詳細に event-hero / eh-spec / status-auto.js あり、canonical 正常(詳細・トップ・ガイド)。JSON-LD は詳細 Event+BreadcrumbList+FAQPage、トップ WebSite+Organization+BreadcrumbList+ItemList、ガイド Article+BreadcrumbList、ランディング CollectionPage+BreadcrumbList。壊れた画像 0、横はみ出しなし
- アフィリエイト: tag=aganavi-22 のみ。詳細とガイドは .aff-shop-btn 6・.rk-card 3・.aff-mercari 1。.aff-bar はデスクトップ幅の詳細で DOM に無く、375幅のガイドで is-shown
- コンソール: ガイド2頁でエラー 0
- Actions: 12-21 以降の169件で failure 0。cancelled 20 は pages build のみ
- audit: urgent は time_vs_organizer_post 1件(珍奇植物フリーマーケット、直した)。data-integrity-check は errors 0・warnings 0
- 検査を1つ足した: tbd_newer_notice。詳細未定の回の画像が出典より新しい告知から採られていると鳴る。直す前のデータで1件、直した後で0件
- search-demand:
  - revert 1件: agave-winter-hardiness の題名と description を 11-23 より前の文言に戻した(クリック率 5.0% → 1.3%、順位 3.7 → 7.4)。冒頭の耐寒温度の表は残した
  - event_page:shikokuzouen-taniku-hatsuuri-2027-01: 説明文の書き出しに「四国造園のイベント」を入れた。aliases には足していない(一般語で、以後の四国造園の回を重複として落とすため)
  - series_page:yubisakinojyunin: 主催に Instagram が無く主催の頁が立たない(--no-change)
  - event_page:agave-meeting-2027-utsunomiya: 今日載せた回の説明文の書き出しに「アガベミーティングの2027年の回」を入れた
- キュー: pending-judgments 0件

## 週次の自己点検
1. 直近7日のレポート(12-21〜12-27、4〜5本ずつそろう): 画像 URL の伏せ字で取れない失敗が3回。embed の頁の screenshot で取る手順に変え、プレイブック §3.7 に書いた
2. audit-history: urgent と info に、何週も動かない項目は無い。upcoming_no_image は 57 → 126。Lier. の巡業など新規掲載が先の回に集中したため
3. search-demand: 上記4件を記録
4. pending-judgments: 0件
5. task-runs-unpushed.json の runs は空。work\ に patch の残りなし
6. プレイブック: 72,101 byte になったので重複した行を削り、71,960 byte(上限 72,000)
