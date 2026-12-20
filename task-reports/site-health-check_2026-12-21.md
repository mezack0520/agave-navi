# site-health-check 2026-12-21

- 構造: 詳細2(tanitopia-joshou-tatebayashi-2026-12 / isij-big-bazaar-2027-01-10)・トップ・ガイド一覧と agave-titanota-care・ランディング(pref/aichi、this-weekend)を ?cb 付きで確認。全頁 200、event-hero / eh-spec あり、status-auto.js 参照あり、canonical 正常。JSON-LD は詳細 Event+BreadcrumbList(+FAQPage)、トップ WebSite+Organization+BreadcrumbList+ItemList、ガイド Article+BreadcrumbList、ランディング CollectionPage+BreadcrumbList。壊れた画像 0、375幅で横はみ出しなし
- アフィリエイト: tag=aganavi-22 のみ。詳細(描画後)は .aff-shop-btn 6・.rk-card 3・.aff-mercari 1、.aff-bar はデスクトップ幅で DOM に無い。ガイドは 375幅で .aff-bar is-shown、ボタン6・楽天3・メルカリ1
- コンソール: エラー 0(詳細・ガイド)
- Actions: 12-13 以降の100件で failure 0。cancelled 14 は pages build のみ(後続 push による取り消し)
- audit: urgent 0(12-12〜12-21 ずっと0)。info で10日動いていなかった2項目を直した
  - series_organizer_ig_conflict 4 → 0: 終わった4回に organizerIg を入れた。botanical-botanical-osaka は出典の @botanical_botanical__ が存在しない(deadHandles に追加)ので @botanical.botanical、enjoy-place-outside-tsukuba-2026 は outside 2nd/3rd と同じ @taniten_kengo202、しょくぶつちゅうどく vol.2 はイベント用アカウント @shokubutsuchuudoku(@501plants は淡路の生産者)、多肉とみどりのマルシェ in フラリエ は @taniku_to_midori_no_marche(なばなの里の @nagashima_marche とは別の主催)
  - cross_script_duplicate 1 → 0: JSON の字下げを読む `_indent` が merge-events-3way.py と record-run.py に2つあった。sitelib.json_indent に寄せた(self-test OK、new-inquiries.json は 1 を返す)
- search-demand(site-health-check 分 2件):
  - series_page:みのり花木センター: 主催の頁は7回を束ねていた。organizer が空の2回(2026年6月・8月)に主催名を入れてそろえた
  - series_page:plantguild: 主催の頁は立っていて表記もそろっている(--no-change)
  - evaluations の revert 対象なし
- キュー: pending-judgments 0件

## 週次の自己点検
1. 直近7日のレポート(12-15〜12-20 は毎日4本そろう): 2回以上出た失敗なし
2. audit-history: urgent 0 が継続。info の2項目(上記)が12-12 から動いていなかったので直した
3. search-demand: 上記2件を --log で記録
4. pending-judgments: 0件
5. task_run_gap 0。task-runs-unpushed.json の runs は空。work\ に patch・unpushed の残りなし
6. プレイブック: 71.4KB(上限72KB)まで増えていたので、日付付きの経緯7か所を削って 70.9KB にした
