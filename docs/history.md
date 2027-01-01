# agave-navi の変更履歴

何が起きて、いつ何を変えたか。新しい項目は末尾に足す。
タスクが起動時に読む文書ではない。経緯を調べるときに grep する。
2026-11-09 までは docs/architecture-2026-07.md の §8 にあった。

- 2026-08-20(event-monitor): URLスラッグの単一情報源化と、生成物の掃除・導線の穴を塞いだ。
  audit.py に検査4本を追加(`sitelib_rule_duplicated` / `landing_slug_collision` /
  `feed_slug_drift` / `dead_internal_link`)。
  (1) `generate-rss.py` が `TAG_ROMAJI` と `safe_slug` を自前で持っており、
  sitelib に後から足した6タグを知らずに `feeds/tag-tag-<md5>.xml` を吐いていた。
  タグ頁の `/tag/aroid/` とフィードのURLが一致していなかったので sitelib に寄せた。
  (2) `generate-rss.py` に孤児フィードの掃除が無く、対象が消えた9本が公開され続けていた。
  (3) `safe_slug` の残渣が `/venue/4/`(町田パリオ 4階)・`/venue/1028-2/`(住所の一部)のような
  URLを作り、6組が別会場と衝突していた。英字3文字未満はハッシュに、非ASCII名は残渣+ハッシュに。
  (4) 会場ページのキーを `venue_key()`(住所の括弧書き除去・空白除去)に統一。
  同じ会場が表記違いで割れていた10組を統合し、会場頁は12→22に。
  (5) `is_vague_venue()` に `_AREA_ONLY`(「岐阜県内」等)を移した。
  audit.py だけが持っていたため、`Place.name: "岐阜県内"` が5件そのまま出ていた。
  (6) タグ頁・地域頁に自分のフィードへの `<link rel="alternate">` を追加。
  23本が生成されるだけでどこからも辿れなかった。
- 2026-08-18(2回目): 「今」の定義の割れと、イベント画像に化けたサイトロゴを潰し、
  audit.py に検査4本を追加した。
  (1) 会期を持つイベントの扱いが枠ごとに違っていた。`status` と `this-weekend` は
  `dateEnd` を見るのに、`/this-month/`・`this-month.ics` は `date.startswith(今月)`、
  `upcoming.ics` は `date >= today` で開始日基準だった。先月に始まって今月まで続く展示
  (`mollis-exhibit-kinto-2026` 7/10-8/27、`shokuchu-tokubetsu-tenji-flowercenter-2026-07`
  7/18-8/25)が、開催中にもかかわらず今月の一覧と配布フィードから消えていた。
  会期の重なりで採るように統一。`/this-month/` 48→51件、`this-month.ics` 48→51件、
  `upcoming.ics` 83→85件(= `status=upcoming` の85件と一致)。
  `/archive/{ym}/` は月の恒久URLなので開始月固定のまま。
  (2) `imageUrl` の13件がイベント画像ではなくサイトのロゴ・OGP既定画像だった
  (`themes/theme_rakuza/common/images/facebook.png` など)。enrich が og:image を
  素通しで採るため、告知ページに固有画像が無いサイトでロゴが入る。
  露出は カード / og:image / twitter:image / JSON-LD image / sitemap の `image:image`
  の5箇所で、sitemap にはイベント名が `image:title` として付いていた。キーごと削除。
  副作用として `upcoming_no_image` 68→71、`thin_fixable` 37→38(ロゴが薄さを隠していた分)。
  追加した検査: `ongoing_event_dropped` / `generic_image_asset` /
  `slug_date_mismatch` / `duplicate_image_url`(info)。
- 2026-08-18: 重複コンテンツと空値の類型を潰し、audit.py に検査5本を追加した。
  (1) `/pref/hokkaido/` と `/region/hokkaido/` が同title・同一掲載8件で両方index対象だった。
  北海道は PREF_TO_REGION 上1県=1地方なので構造的に必ずこうなる。`render()` に
  `canonical_of` を足し、掲載が1県に閉じている地域の正規URLを県頁へ寄せた。
  noindexにはせずcanonicalだけ寄せ、`landing-meta.json` の `canonicalized` 経由で
  sitemapから外す(自分を指さないcanonicalとsitemap掲載は矛盾するため)。sitemap 242→241。
  (2) `/this-month/` のtitleが `{年}年{月}月のアガベ・植物イベント` で
  `/archive/{ym}/` と毎月必ず衝突していた。常設URLなので「今月の」で固定。
  (3) `fujiyama-days-little-green-park-2026` の `description` が空文字で、
  meta description / og:description / JSON-LD description が空のまま出ていた。
  同じ回の `url` は2024年開催の別回(LIFE STYLE FESTA)についての協賛企業の告知で
  この回を裏付けていなかったので外した。`has_src` はURLの有無しか見ないため、
  中身が別イベントでも薄頁判定を外れる。
  (4) `code-tokyo-popup-2026-08` の `imageUrl` が `http://` で、
  混在コンテンツとして止まり og:image / twitter:image / JSON-LD image / `<img>` の
  4箇所が同時に落ちていた。
  (5) 「値が無い」が `null`(28) と空文字(36) で混在していたのでキーごと削除して統一。
  追加した検査: `required_field_empty` / `blank_optional_fields`(info) /
  `insecure_image_url` / `unknown_event_status` / `duplicate_indexable_title`
- 2026-08-18: 作業フォルダが OneDrive から iCloud Drive へ移行していた。
  正しいパスは C:\Users\yujim\iCloudDrive\Claude\Projects\mzplants。
  スケジュールタスク4本のプロンプトとプレイブックが旧パス(OneDrive)を指していたため、
  接続に失敗して以後の実行が全て止まる状態だった。両方を更新。
  タスクの保存先も iCloudDrive\Claude\Scheduled に移っている

- 2026-08-13: 監査の検出3件を解消。多肉すきじゃけん市は出典の投稿が削除されていて主催を
  特定できなかったが、イベント公式アカウント(@ta29sukijaken_ichi)が別に存在したので出典ごと
  差し替え、会場・時間・説明文も補完。plant to new home は venue が郵便番号付き住所だったため
  会場名(久屋大通庭園フラリエ)に直し住所は mapQuery へ。これで venue_location_disagree も解消。
  あわせて日次メールの文言を修正。「0件が正常」は0件が正常なのか0件でも正常なのか読めないため、
  見出しを「整合監査：要修正」「整合監査：異常なし」「毎日の自動チェック」に変更し、
  info項目は「積み残し（急がないが減らしたい）」として見出し付きで並べるようにした

- 2026-08-13: venue/location不一致2件を一次情報で確定。どちらも venue が誤りだった。
  蝙蝠蘭の市は出典URLが別イベント(第4回オギボン祭り・荻窪)のページで、venue をそこから
  拾っていた。「第4回」だけが一致した誤り。実際は福島県三春町のSPROUT BRITOMART店で、
  prefecture=東京/region=関東 も誤りだったため福島/東北に訂正し出典を主催(@sprout_2010817・
  sprout.bz)に差し替えた。自由草市は venue が大津市の施設だったが実際は彦根市の
  BORN FREE MEGA STORE 本店。いずれも location 側が正しかった。
  あわせて会場不明18件の扱いを決定: JSON-LDのPlace.nameに都道府県名や「調整中」を入れない
  (Place.nameは会場名を指すフィールドで地域名を入れるのは誤り)。スペック表は
  「会場未定/記録なし」にし、代わりに地域の行を新設して地理情報が消えないようにした

- 2026-08-12: 会場フィールドの不整合17件を修正し、audit.py に検査2本を追加した。`venue` は
  `location` より優先して スペック表・JSON-LD の `Place.name`・埋め込み地図に入るのに、
  `venue`=`mapQuery`=「愛知県」のように都道府県名だけの回が9件、`venue`=「6月10日（水）～」と
  日付を貼った回が1件、建物名を欠く館内スポットだけの回が2件あり、地図が県全体や日付文字列を
  検索していた。会場名は `location` 側にあったので `venue`/`mapQuery` を削除して
  フォールバックさせた(館内スポットの2件は「建物名 区画」に統合)。あわせて
  `sitelib.VAGUE_VENUES` に全都道府県名を追加した。従来は東京・大阪・名古屋だけの列挙で、
  `venue`=「岩手」「広島」「和歌山」の回が会場名として扱われていた。
  追加した検査は `place_field_not_a_venue`(urgent・修正前32件→0件)と
  `venue_location_disagree`(info・修正前7件→2件)。後者の残り2件は
  venue と location が別事業者名を名乗っており一次情報が要るためキューに積んだ
- 2026-08-10: 要判断キュー7件を一括処理し、同じ類型が再び上がらないよう listing-policy に
  4項目を追加(venueRecord / descriptionFreshness / descriptionProvenance /
  compositeEvents.undisclosedBreakdown)。データ側は二重掲載1件の統合、前年告知の使い回し1件の
  書き直し、協賛企業の告知文1件の削除、裏取り不能な開催時間1件の削除、location欠落6件の補完。
  終了済みで会場不明な回の表示を「会場未定」から「記録なし」に変更(未定はこれから決まるの意味で
  終わった回には当てはまらない)。audit.py の duplicate_venue_date が同一建物内の別ホールを
  誤検知していたため下位区画(ホール/館/階/催事場等)を除外。真陽性は合成データで検出を確認済み。
  季節連動は育成LEDを9月開始から10月開始に変更(9月は関東ではまだ屋外最盛期)、遮光ネットを追加、
  オルトランを4〜10月に設定。全12か月で3枠が埋まることを検算済み

- 2026-08-10: 運用の総点検。(1)health.yml が監査項目名をハードコードしていたため、audit.py に
  検査を追加するたびワークフロー編集が必要だった。重要度(severity)を audit.py 側に持たせ
  health.yml は動的に全項目を読むよう変更。以後は audit.py だけ直せば日次メールに反映される。
  常時0にならない項目(薄い判定・説明文70字未満・secrets)は info に落として参考行にまとめた。
  毎日叫ぶ項目が混ざると監査全体が無視されるため。
  (2)統合済みで放置されていたワークフロー13本を削除(21→8本)。すべて統合先ヘッダに「統合元」と
  明記済み。とくに auto-status-update.yml は build-all.sh を使わず9ステップを個別列挙しており、
  sync-footers(CSS/JS版数とロゴの正規化)・build-guides・generate-watchlist・audit が抜けた
  古い生成手順のままで、誤実行すると不整合な生成物が出る状態だった

- 2026-08-10: PATでワークフローファイルをpushできることを実測で確認した。docs §7 とキュー項目は『contents権限のみ、ワークフローは触れない』と記録していたが誤りで、notify-inquiry.yml の差し替えはそのままpushできた。この誤記のせいで7/31以降の通知経路の断絶とhealth.ymlの未反映検査がユーザー作業待ちのまま滞留していた。Actions API(workflow_dispatch)が403なのは事実なので、ワークフローの起動はpushトリガのみという運用は変えない
- 2026-08-10: 問い合わせの即時メール経路を push に移した。7/31に dispatch を廃止したとき notify-inquiry.yml だけ切り替え漏れがあり、発火条件が repository_dispatch のみのまま10日間 通知手段が存在しない状態になっていた(新着ゼロで実害はなし)。new-inquiries.json を新設し、event-listing-review が新着要約を書いてpushするとメールが飛ぶ。items空のpushでは送らないので消し込みで空メールは出ない。client_payload経路も互換で残してある。当初『ワークフローはPATでpushできない』と書いていたが誤りで、同日タスク側からpushして反映済み
- 2026-08-10: daily.yml から2ステップを削除した。UTC判定の Auto status update は 8/3 に scripts/auto-status-jst.py へ移管済みで冗長だった。eventCountバッジ更新は build-all.sh より前に走るため status 更新前の値を数えており、さらに sync-events / weekly-enrichment 経由のビルドでは誰も更新していなかった。sync-index-cards.py に移して build-all.sh を通る全経路で揃うようにした。あわせて health.yml の image health が events.json を書き換えたときに generate_sitemap.py を回すようにした(終了30日超で noindex になった回が翌朝まで sitemap に残っていた)
- 2026-07-27: ClaudeをTeamプランへ移行(個人→Team組織)。Coworkスケジュールタスクは移行対象外で消失したため、
  4本(agave-event-update / event-listing-review / agave-navi-event-monitor / agave-navi-site-health-check)を
  本書§2・§3の仕様どおり同日再作成。スケジュール・フローの変更なし
- 2026-07-27: 要判断4件を処理。enrich_events.pyを「開催予定×説明文70字未満」優先処理に変更、
  健全性メールに同件数の計測を追加、フェルム・ド・フェスVol.29とLOCALGREEN FESTIVAL'26は
  掲載見送り(rejected-events.json新設)、タスクの書き込みは.agave-naviフォルダ接続方式で復旧
- 2026-07-31: repository_dispatch への依存を廃止。Chrome経由でAuthorizationヘッダ付きfetchを送ると
  Chromeツール側で遮断されPromiseが解決しなくなったため(SW干渉ではなくツール側の挙動)。
  代わりに daily.yml と sync-events.yml に on.push(paths: events.json / new-events.json)を追加し、
  pushだけで再生成と取り込みが走るようにした。pushトリガ時は外部サイトのスクレイプをスキップする。
  GITHUB_TOKENのpushはワークフローを再起動しない仕様なので自己ループしない
- 2026-07-31: 都道府県→地域の定義を scripts/sitelib.py の PREF_TO_REGION に統合。沖縄が
  九州(5件)と沖縄(2件)に割れ、山梨・長野も北陸と中部で食い違い、REGION_ROMAJIに無い地域名が
  /region/region-b2e5cfe1/ というハッシュURLの頁を生んでいた。沖縄は九州に寄せ、
  data-integrity-check.py / build-static-html.py / issue-to-shops.py / generate-rss.py の
  独自定義を撤去して sitelib 参照に統一。audit.py に region_mismatch 検査を追加し日次メールにも出す
- 2026-07-31: 作業ファイルの置き場を mzplants 配下に集約。従来の C:\Users\yujim\.agave-navi は空にした。
  新配置は mzplants\agave-navi\ 配下で github.pat / task-reports\ / work\。スケジュールタスク4本の
  プロンプトも接続先とレポート出力先を更新済み。PATはOneDrive同期される点をユーザーが承知のうえ移動
- 2026-07-30: AdSenseの利用を断念し関連を全撤去。GSC実測でガイド21本の流入が90日クリック40件
  (全体の1.0%、うち34件が agave-winter-hardiness の1本)しかなく、審査対策として作った資産が
  機能していないことが確定したため。撤去内容: adsbygoogle.jsの読み込み(408頁)、
  google-adsense-accountメタ(408頁)、ads.txt、ads.js(AdSense初期化のみのため削除。
  サイドバー制御は affiliate.js へ移設)。sync-footers.py に撤去処理を入れ再混入を防ぐ。
  あわせて薄い判定の回にもアフィリエイト枠を出すよう条件を緩めた(出典があれば出す)。
  枠のある詳細ページが171→221件。天下一植物界(90日194クリック)など流入がありながら
  枠ゼロだったページを回収した。ガイドは削除せず追加投資もしない方針を維持
- 2026-07-30: JS参照に版数を導入。affiliate.js と ads.js に ?v= が付いておらず(status-auto.js だけ
  付いていた)、JSの変更が閲覧者のキャッシュを越えず届いていなかった。楽天カードが本番で
  出なかった直接の原因。sync-footers.py でCSSと同様に正規化し、audit.py に乖離検査を追加、
  日次メールの通知対象にも入れた
- 2026-07-30: 楽天商品カードをブラウザ側取得に切り替えて稼働開始。サーバー側(GitHub Actions)からは
  403 REQUEST_CONTEXT_BODY_HTTP_REFERRER_MISSING で拒否される(アプリ種別 Web Application の
  リファラ制限。Refererヘッダを付けても通らない)。accessKeyは pk_ 始まりの publishable key で
  クライアント公開が前提の設計。affiliate.js から都度取得し localStorage に24時間キャッシュ、
  レート制限に配慮して直列取得する。先にテキストで描画し取得後に差し替えるため表示は遅れない。
  rakuten-products.yml の定期実行は停止(手動/dispatchのみ残置)、product-cache.json は削除
  → 2026-08-24に rakuten-products.yml と fetch-rakuten-products.py を削除。
    scheduleもpushトリガーも無く、dispatchは送れないため実行経路が存在せず、
    出力(product-cache.json)を読むコードも無かった。楽天は affiliate.js が
    ブラウザから直接APIを叩く方式に移っている
- 2026-07-30: 楽天アフィリエイトIDをコンソール表示値(0e86e911…)に差し替え。設定値は
  5251fbf3… だった。楽天アフィリエイトIDはアカウント単位で1つ発行され(サイト登録一覧に
  サイト別IDの表示はない)、正値は楽天ウェブサービスのアプリ管理画面が示すもの。
  旧値が誤っていた場合それまでのクリックと購入は成果計上されていない
- 2026-07-30: 説明文不足の扱いを方針化。開催予定で説明文が短い回はキューに積まず
  週次エンリッチに任せる。主催者が詳細未発表なのが原因で、推測で埋めれば7/26に削除した
  自動生成文と同じものになる。listing-policy.json の shortDescriptions に doNotEscalate で記載
- 2026-07-30: 楽天ウェブサービスにアプリ登録(アガベイベントナビ/Web Application/agave-navi.com)。
  API仕様が2026-07-01版に変わっており、エンドポイントが openapi.rakuten.co.jp/ichibams/... へ移行、
  accessKey が applicationId と併用で必須になっていた。旧エンドポイントは新規発行のUUID形式
  applicationId を受け付けない。accessKeyは秘密情報のためクライアント側からは呼べず、
  ビルド時にサーバーから取得する設計が前提となる。secretsに RAKUTEN_APP_ID と
  RAKUTEN_ACCESS_KEY の2つが必要
- 2026-07-30: 監査の初回棚卸しを実施。IGハンドル未解決14→1件(投稿URLから告知アカウントを特定)、
  ウォッチ対象122→134アカウント、開催予定の薄い10→4件(公式プロフィールの事実で加筆)、
  未参照スクリプト1→0件(add-from-instagram.py削除)。薄い判定は「直せる」「アーカイブ許容」
  「開催予定で出典なし」に分類し、終了済み・出典なしの49件は対処不要と定義した
- 2026-07-30: scripts/audit.py を新設し build-all.sh の最後に組み込んだ。各スクリプトが
  成功件数だけを出力し除外・欠落・孤児を黙っていたため、問題が指摘されるまで表面化しなかった。
  slug重複/同名同日の二重掲載/孤児・欠落ページ/sitemapの死活/見送りと掲載の矛盾/
  status矛盾/フィード件数/ガイドリンク死活/CSS版数乖離/未参照スクリプト/楽天キャッシュ網羅率を
  毎回検査し、重要項目は日次メールに出す。初回検査で二重掲載1件(春のサボテン多肉植物フェア)を検出
- 2026-08-20: 画像の「イベント固有か」判定を `sitelib.is_generic_image_url()` に集約。
  08-18に `themes/` 配下・`common/images/` 配下のサイト共通アセット13件を消したが、
  規則を書いた先が `audit.py` だけで、`enrich_events.py` / `backfill-images.py` の
  `is_quality_image_url()` はファイル名しか見ない正規表現のままだった。
  08-20の weekly-enrichment が同じ2件を書き戻し、`generic_image_asset` が 0→2 に戻った。
  検出側1本と書き込み側2本が同じ関数を見るようにした
- 2026-08-20: 監査に `duplicate_event_entry` を追加(urgent)。同じ回が別slugで
  二重登録されているのを検査する。`sanity-check-new-events.py` の重複検出は
  `new-events.json` 経由の流入しか見ないため、それ以前に入った重複と
  `events.json` 直接編集で入った重複を誰も見ていなかった。2組を検出・統合(317→315件)
- 2026-09-01: `templates/detail.html` を `templates/detail.html.tmpl` に改名。
  GitHub Pages はリポジトリの中身をそのまま配信するので、未展開のテンプレートが
  `https://agave-navi.com/templates/detail.html` として index 対象で生きていた
  (title が `{{name}} | アガベイベントナビ`、canonical が存在しない
  `/events/{{slug}}.html`、robots が置換前の `{{robotsMeta}}`)。
  頁の各検査は templates/staging/guides_content を母集団から外していたので、
  除外した先だけ誰も見ていなかった。検査は `unrendered_template_published`
- 2026-09-01: 画像消失の検出を `upcoming_with_image` の急変から
  `events_with_image` の実数差(`event_image_lost`)に移した。
  開催予定に限った件数は暦で毎日減るので「減ったら消失」が成り立たない
  (08-30→08-31 の 33→30 は削除ゼロ、そのまま先送りすると 10/26 に 4 まで落ちる)。
  あわせて開催予定を数える参考値の母数を全件から開催予定件数に変え、
  履歴に `upcoming` を残すようにした
- 2026-09-01: 監査に `published_pii` を追加。リポジトリは public で
  GitHub Pages がそのまま配信するため、`new-inquiries.json` を通る
  申請者の氏名・メールが公開URLと公開履歴に出る。恒久対処は
  `pending-judgments.json`(event-monitor:inquiry-pii-in-public-repo)
- 2026-08-18: 週次エンリッチメントが短文イベントに手を付けられていなかったのを解消。
  `enrich_events.py` の `_priority` は説明文70字未満の開催予定を処理順の先頭に並べるが、
  `process_event` の `needs_update` にはテンプレ概要文・OGP画像なし・プレースホルダーしか
  条件が無く、詳細ページが整っている短文イベント5件が毎週 `Already enriched, skipping` で
  落ちていた。監査の `short_descriptions` が9週間18のまま動かなかった原因。
  `needs_update` に「開催予定かつ70字未満」を追加(18件中の未処理を5→0)。
  あわせて、差し替えなかった理由(quality check / 候補が現状と同一 / 伸び幅不足)を
  `DESC_SKIPS` に集めて週次Issueの表に出すようにした。ログにしか出ないと翌週も原因を推測し直すため
- 2026-08-18: 監査に `upcoming_no_image` を追加(info)。開催予定77件のうち61件が
  `imageUrl` を持たず、トップと一覧のカードが「NO IMAGE」で並んでいる。
  backfill-images.py が効いているかを件数の推移でしか判定できなかったため、推移を残す
- 2026-07-30: 掲載基準を listing-policy.json に機械可読化。同じ類型の掲載可否を毎回人間に
  問い直していたため、一次情報の要件・複合イベントの閾値(植物出店3割以上または著名店3者以上)・
  会場未発表時のTBD掲載・矛盾データの削除を明文化した。rejected-events に reasonType を導入し
  「方針として載せない(policy)」と「一次情報待ち(unverified/revisit)」を区別
- 2026-07-30: 孤児ページの掃除を詳細ページにも追加。events.jsonから削除した回のHTMLが
  本番に残りsitemapに載り続けていた(二子玉川の削除で発覚)。ランディング側と同じ穴
- 2026-07-30: 自己拡張ループの穴を塞いだ。裸の投稿URL(instagram.com/p/XXXX/)しか持たない回は
  IGハンドルが取れずウォッチ対象から静かに漏れていた(16件)。organizerIg フィールドの明示指定に
  対応し、未解決件数を watch-sources.json の stats・ビルドログ・日次メールに出すようにした。
  sanity-check も新規追加時に警告する
- 2026-07-29: アフィリエイト導線を再設計。affiliate.js + amazon-links.json に一本化し
  (ads.jsの画像URL/価格べた書き実装151行は廃止)、ランディング系・ガイド21本・イベント詳細171件に
  .affiliate-section を設置。ガイドは記事別キーワード(育成ライト/温室/薬剤等の高単価帯)を文脈連動。
  薄い判定のページには枠を出さない。AFFILIATE_ENABLED=true。AdSenseは未申請
- 2026-07-28: sync-eventsに多重dispatch安全化(checkout後にorigin/mainへreset)。同日の4重dispatchで
  余剰Runが古いSHAを再処理しpush競合失敗した件の恒久対応。dispatchは204空応答が正常・再送禁止
- 2026-10-06: watch-seeds.json に deadHandles を追加。generate-watchlist.py が実在しない IG handle を apiStatus=dead にして
  igNeedsBrowser(ブラウザのローテ対象)から外す。Business Discovery は個人と不在を同じ code 110 で返すため
- 2026-10-07: ci-push.sh が push 衝突の作り直しで巡回結果(cancel-watch.json / coverage-gaps.json)を捨てていたのを直した。scripts/ci-snapshot-paths.txt のパスは差分から外したまま「この回の版」を置き直す。監査 ci_snapshot_paths_unpaired
- 2026-10-07(event-monitor): check_events.py の内容妥当性の規則を sitelib.content_implausible_issues に移し、audit.content_implausible(urgent)で events.json に当てる(09-30 のメール作り直しで読む側が消えていた)。audit.time_vs_organizer_post(time と主催の告知本文の時刻の照合。sitelib.time_ranges / announced_hours)を追加し、time_implausible に6時前の開始を足した
- 2026-10-08(event-monitor): audit.time_vs_organizer_post を、紐づいた投稿に加えて主催の投稿のうち名前と会期の全日を書いたものの日付つきの開催時間で照合するようにした(sitelib.organizer_post_hours_missing。time が空の回も対象)。audit.time_vs_description(説明文の開催時間と time。sitelib.description_hours_missing)を追加。ig-organizer-watch.name_key を sitelib.name_key_text に寄せた(文字クラスで v・o・l を名前の途中から落としていた)
- 2026-10-09(event-monitor): 会場ページを施設で束ね直した。location に区画(部屋・階・棟・広場)まで書いた回が施設ごとに割れていた(28組)のを検出する audit.venue_key_split(urgent・sitelib.venue_split_groups)を足し、45件の location を施設名(＋住所)に揃えて区画は venue へ。会場ページ 50→72、旧slug5本は中継頁。詳細頁の「同会場の他イベント」を生の location ではなく venue_key で束ね、見出しは venue_display(audit.venue_history_drift)。track-updates は区画の足し引きを会場変更にしない
- 2026-10-09(event-monitor): detect-added-events.py は浅い clone を深くする fetch が落ちたら引き直し(--deepen / --unshallow)、それでも比較元が取れなければ addedDate(今日)で代用して fallback を出力する。build-health-mail.py は代用した回を「残っていること」に出す(10-07・10-09 は掲載0件扱いでメールが出なかった)
- 2026-10-10(event-monitor): audit.desc_span_mismatch(urgent・sitelib.description_span_mismatches)を追加。説明文の「N日間」・会期の隣の日と date〜dateEnd を突き合わせる。daily の date verification が関門を足す前に書いた開始日の誤り3件(開催済み)を直した。track-updates.py は開催を終えた回の日程・会場の訂正を更新欄とフィードに積まない
- 2026-10-10(event-monitor): ig-organizer-watch.umbrella_days が範囲の年を、掲載済みの回を含む年から選ぶようにした(上位の催しの会期の途中に読むと翌年として外れ、会期の端が当サイトに無い日付として出ていた)
- 2026-10-11(event-monitor): audit.desc_venue_other_prefecture(urgent・sitelib.description_venue_place_mismatches)を追加。説明文が会場名に付けた所在地(直前の「◯◯県◯◯市の」・直後の括弧書き)と prefecture を突き合わせる。開催済みで time が空の29回を説明文の開催時間で埋めた
- 2026-10-11(event-monitor): build-detail-pages.make_instagram_section は「Instagramで見る」を埋め込んだ投稿から組む(instagramUrl が別の投稿のときは使わない)。audit.instagram_embed_link_mismatch(urgent)が生成した頁で埋め込みとリンクの投稿IDを比べる
- 2026-10-12(agave-event-update): sitelib.og_image_is_site_default を追加。出典の頁の og:image がトップ頁と同じ(サイト共通の既定画像)なら enrich_events / backfill-images が imageUrl に採らない。audit の metric_moved は ongoing_events を判定から外した(_METRIC_NO_ALARM。暦で決まる値で、3連休最終日に誤検知)
- 2026-10-12(event-monitor): sitelib.ig_post_time(Instagram の投稿IDから投稿日時)を追加。audit.instagram_post_predates_edition(urgent)が埋め込み・アイキャッチの投稿が開催の365日より前のもの(前の回の告知)を出し、enrich_events は検索で当たった IG の投稿がそれに当たれば頁の値を書かない
- 2026-10-12(site-health-check): enrich_events は説明文も出典の頁(url/sourceUrl/organizerUrl と同じホスト)からだけ採る(_desc_decision)。見つからなかった回を events.json から消すのは --remove のときだけにした。アイキャッチの不採用に notFlyer を足し、eyecatchlib.rejected_posts_for が全部の回の候補から外す(apply-eyecatch.py --not-flyer)。log-fix.py --open で skipped の持ち越しを次の担当へ渡す(needs_browser)
- 2026-10-13(agave-event-update): sitelib.announced_dated_hours が place(venue・location・name)を受け、同じ日に複数の会場の時刻を並べた投稿からその回の会場の行だけを採る(organizer_post_hours_missing が渡す)。自己テスト _self_test_dated_hours_place を audit.time_vs_organizer_post が毎回走らせる。ジョイフルエーケー3店のアガベ展示即売会の告知で、大曲店の回が大麻店の時刻で鳴るところだった
- 2026-10-13(event-monitor): audit.series_name_variant(urgent・sitelib.series_name_variants / series_name_loose_key)を追加。同じシリーズの名前が仮名の書き分け(小書き・ひらがな/カタカナ・長音・ヴ)で割れ、normalize_series_name のキーが分かれた組を出す(多肉だョ！全員集合 は 10-10〜12 に開催履歴から開催予定の2回が消えていた)
- 2026-10-14(agave-event-update): ig-organizer-watch.month_days が休館日・定休日・臨時休業の日付を落とす(_CLOSED_BEFORE / _CLOSED_AFTER。自己テスト3件)。scan-organizer-posts.py の一覧に施設の署名欄の「【休館日】1月1日」が投稿の数だけ並んでいた。organizer-posts.json の3,121投稿で差は休館・定休の15件だけ。
- 2026-10-14(event-monitor): audit.desc_claims_unannounced(urgent・sitelib.description_claims_unannounced)を追加。audit.time_vs_description は日を名乗らない範囲も比べ(description_hours_missing(e, undated=True))、time が入っている回は開催済みも見る。enrich_events._time_for_event が、出典の頁が別の回の時刻を並べる一覧のとき、この回の日付に紐づく時刻だけを採る(2時間未満の範囲も採らない)。audit.image_host_unrelated は image-rejected.json の accepted から「頁のホスト → 画像のホスト」の組を作り、同じ組の回を黙らせる。開催済みの回に残っていた出典でない頁の time/admission と画像(24回。image-rejected.json に記録)を洗った(Jolie 新潟・PICNIC GARDEN vol.23・富士多肉ほか)。
- 2026-10-15(agave-event-update): coverage-sweep.GENERIC に仮名の共通語(ボタニカル・マーケット・グリーン・ガーデン)を足し、tokens() が共通語だけを連結した英字の語(_generic_compound。greenmarche 等)を落とす。見送りの照合が別の回を known_rejected に落としていた(NOHARA green marche vol.10 が候補に出なかった)。enrich_events._time_for_event が施設の営業時間・開園時間の行の時刻を採らない(_facility_hour_ranges)。sitelib に会場のローマ字2件(sendai-nogyo-engei-center・michinoeki-ichigonosato-yoshimi)
- 2026-10-15(event-monitor): audit.past_placeholder_value(urgent・sitelib.past_placeholder_values)を追加。終わった回の time / admission / access に「未定」などの仮置きの値が残っていれば出す(会場は build-detail-pages._venue_placeholder が「記録なし」に落とす)。仮置きの値の集合を sitelib.PLACEHOLDER_VALUES に寄せ、enrich_events.py と data-integrity-check.py の写しを参照に替えた
- 2026-10-15(event-monitor): check_events.status_is_alive を追加(docstring どおり 2xx/3xx を生存。204 をリンク切れに数えていた)。自己テストの失敗は check-results.json の selfTestErrors から build-health-mail の「残っていること」に出す
- 2026-10-16(event-monitor): sitelib.announced_month_days(月を省いた2日目「10月24日(土)・25日(日)」と範囲の間の日)を追加し、organizer_post_hours_missing の「会期の全日を書いた投稿」と announced_dated_hours の日付の解決に使う。2日を並べた見出しの下の時刻は全部の日に、日だけの見出し(「▶︎ 5日(土) 17:00-22:00」)はその日に紐づける。ANNOUNCED_SUBEVENT_WORDS にオープニング・前夜祭・レセプションを足し、時刻の行の直後の短い見出しも見る。自己テスト _self_test_dated_hours_multi を audit.time_vs_organizer_post が毎回走らせる。enrich_events._time_for_event も同じ日付の解決を使う
- 2026-10-16(event-monitor): audit.organizer_post_span_differs(info・sitelib.organizer_post_span_drift / announced_ranges)を追加。主催の最新の告知が掲載と1〜3日ずれた会期を書いていれば出す(上位の催しの語と、同じ主催の別の回で埋まる日は除く)。ig-organizer-watch.staff_work_days: ボランティア・スタッフ募集の投稿に並ぶ、掲載済みの開催日の前日・翌日を未掲載の日付から落とす
- 2026-10-16(agave-event-update): check-cancelled.entry_container を追加。`<article>` の無い頁でも、本文の入れ物(ENTRY_CONTAINER: entry-content・news_box など)が開催日を含むならそこに署名を絞る。フラリエの告知頁が Recent Topics 欄の入れ替わりで「公式ページが変わった」と鳴り続ける形を止めた(巡回対象29頁で範囲が変わるのは1頁)
- 2026-10-20: health.yml はメールを組む前に build-all.sh で作り直して監査し直す。合図の push に載る audit-results.json はタスクが生成物を作り直す前に回したもので、event-monitor が説明文を直した king-plants が index_card_body_drift としてメールに出た(直後の daily の作り直しで解消済み)。image health の部分的な作り直しはこれに置き換えた。作り直しが落ちた回はメールの「残っていること」の先頭に出る
- 2026-10-20: 広告枠を足した。(1) メルカリアンバサダーの行を枠の先頭に置く(イベント詳細・タグ頁・品種ガイド。開催前の回は売り切れで相場、終わった回とタグ・ガイドは出品中)。リンクはダッシュボードで生成した27本を affiliate-links.json にそのまま持つ(規約でURLの変更・自作は禁止)。ヤフオクは報酬が出品者のアフィリエイトオプション付きの落札に限られるので入れず、未使用だった設定とコードを消した。(2) スマホの固定バーを楽天の実商品から Amazon の検索リンクに替えた。Amazon の商品画像・価格は Creators API(過去30日に適格販売10件が条件)からしか出せないので、届くまでは文字とアイコン。(3) 運営規約第5条の「Amazonのアソシエイトとして…」の表記が全頁に無かったのでフッターに入れ、プライバシーポリシーの広告の節を実際の参加プログラムに合わせた。(4) 設定ファイルを amazon-links.json から affiliate-links.json に改名(楽天・Yahoo!・メルカリも持っているため)。(5) daily.yml の push の paths に scripts/**・templates/**・guides_content/**・build-detail-pages.py・affiliate-links.json を足した。生成スクリプトやガイド原稿を直しても、次に events.json が動くまで本番に出なかった。(6) audit の unreferenced_scripts は import されているライブラリも使われているものとして数える
- 2026-10-22: 公式リンクと画像の死活を sitelib.probe_status に寄せた(HEAD→GET、429/5xx は引き直す)。check_events と image-health-check が自前で取っていて、引き直しの規則(RETRY_HTTP_STATUS)の外にいた。10-22 の日次メールに bookkasama.com の 502 が「公式リンク切れ」で出た(前16回はすべて 200)。公式リンクは 429/5xx が3日続いたときだけリンク切れに数える(link_state。初日は check-results.json の failingSince)。画像は 429/5xx と接続できない回では events.json から消さない(ほぼ毎回1件ずつ外部の画像を消していた)。ブラウザの UA を写して持っていた7本は sitelib.BROWSER_UA に寄せた
- 2026-10-24: ROOTS MARKET(10/25 稲毛)を中止にした。主催 @vivi_succulent が前日に強風の予報で中止を告知していたが、出典が公園の告知頁で organizerIg が無く、中止の見張りが拾えなかった(目崎が出店者の投稿を見せて判明)。主催のハンドルの引き方を sitelib.organizer_ig_handles に寄せ、中止の見張り(upcoming_by_org)も url / sourceUrl のプロフィールを主催として読むようにした(それまで未掲載の日付だけが読んでいた。見張る主催 149→155)。7日以内に開かれるのに主催の IG が分からない回を監査 organizer_ig_unknown_soon(urgent)に出す。無いと確かめた回は organizerIgNone: true。あわせて説明文の ** が頁に記号のまま出ていたのを消し(one-love-sano-2026 と今回の ROOTS MARKET)、監査 markdown_in_event_text を足した
- 2026-10-25: まとめブログ(もすレコ。の「開催予定の園芸イベントまとめ」)を coverage-sweep.py の3つ目の情報源にした(matome-blog)。手巡回の担当 agave-event-update が 10-23〜25 の3日続けて未実施にし、manual_sweep_stale が日次メールに出た。記事の見出しは「2026/10/24,25：名前（所在地）」の決まった形で、カテゴリ一覧から題に「開催予定」「まとめ」を持つ記事を探して読む。台帳は自動で読めなかった日の代わりとして残し、自動で読めた日は manual_sweep_stale が見ない。取りこぼし候補(gaps)に情報源(source)を持たせた。当日の手巡回は24件すべて掲載済みか見送り済み
- 2026-10-25: 日程を変えた回の書き方を決めた。slug(URL)は変えず、eventStatus を rescheduled、previousStartDate に当初の開始日を書く。詳細頁に「日程が変わりました」の告知、JSON-LD に EventRescheduled と previousStartDate が出る。slug_date_mismatch・desc_date_mismatch は当初の日付を外し、previous_start_date_invalid が rescheduled でない回の値を拾う(Bota Bro Garden 10/25→11/1 が2件の urgent になっていた)。eventStatus → schema.org の対応表を sitelib.SCHEMA_EVENT_STATUS に移し、トップ・地図・カレンダーの ItemList も引く(それまで EventScheduled の決め打ち)。ガーデンプラザ華 福島店を3件でローマ字URLにした
- 2026-10-25: organizer_ig_unknown_soon の6件を埋めた(I.S.I.J. は @isij_taniku を開催予定の9回に、GreenSnap Marche・オザキフラワーパーク・富山県中央植物園は公式頁のリンクから。埼玉多肉・サボテン友の会と滋賀サボテンサークルは IG が無いので organizerIgNone)。organizerIgNone の読み手が監査だけで、監査は自分を読み手と数えないため、初めて値を書いた日に event_field_unread が鳴った。判定を sitelib.organizer_ig_resolved に移した。sitelib に organizer_ig_handles と同じことをする event_ig_accounts と2つ目の _IG_PROFILE_RE が残っていたので消した(全713件で結果が同じことを確かめた)。みずの森の秋のサボテン展の出典を 503 の PDF から草津市の頁に替えた
- 2026-10-25: スケジュール済みタスクの「フォルダが接続されていないのでできません」「ブラウザが2つつながっていてできません」の原因を突き止めた。タスクは「このPCが必要」で動いているが、フォルダが付いておらず、実行のたびに接続を求めて PC の確認画面に答える人がいない回で止まっていた。フォルダはデスクトップアプリのタスク編集でしか付けられない(会話からの update_trigger は不可、プロンプト変更も PC 上の承認が要る)。定期タスクは Claude in Chrome を使わず組み込みブラウザだけを使う(手順書 §1。Chrome は Mac と Windows の2台がつながっていて無人では選べない)。event-listing-review は定期実行で Apps Script のトリガー画面を開かない(毎回「未確認」と書くだけだった)
- 2026-10-26: coverage-sweep.py の見送りの照合を開催日で絞った(rejected_date_ok。eventDate の前日〜31日後、eventDateEnd があればそこまで)。名前だけで当てていたため、共通語の多い見出しが別の日の見送りに当たり、取りこぼしが消えていた(仁保の郷 11/8・花の湯 12/6)。`--explain` を足し、NextMeet・まとめ記事の見出しごとの当たり先を出せるようにした(手の目視照合はこれを見るだけ。ブラウザ不要)。record-run.py が実行レポートの名前(JST の日付)も出す。10-26 の event-monitor が UTC の日付で名前を付け、前日のレポートを上書きした。富山のサボテン展の時刻を日ごとの値に直した(10/30・31 は17時、11/1 は16時まで)
- 2026-10-26: ガイド「第四種郵便で植物を送る」(fourth-class-mail-plants)を足した。料金と条件は日本郵便の料金表・比較表・お届け日数の頁と内国郵便約款(第10条・第15条・第33条・第40条)で確かめた。ガイドの原稿に表(| 見出し | の行、2行目は |---|、:で寄せ)を書けるようにした。列の数が合わない表はビルドで止める。詳細頁の関連ガイドを guides_content の META から作るようにした(sitelib.guide_modules。build-guides も同じものを読む)。手で写した表は題名がずれ(pest-treatment)、用語集・年間カレンダーが載っておらず、塊根の分類が「コーデックス」でタグ(塊根植物)と一致せず加点が効いていなかった。即売会の記事は META の detail_cat で「購入」として扱い、それまでの関連付けを保った
- 2026-10-29: 主催公式サイトの一覧を coverage-sweep.py の4つ目の情報源にした(organizer-index。頁は listing-policy.json の coverageSources)。手巡回の台帳 organizer-official-index は 10-14 を最後に15日回らず、event-monitor は「ブラウザ要」と書いて回さなかった。描画の要る頁は6枚のうちフラリエだけで、残りは curl で読める。一覧の日付の行と前後の行を候補にし、年の無い日付は直前の年まで書いた日付に揃える(終わった回の「3月14日」を来年と読まない)。GreenSnap は一覧が名前だけなので個別頁の日時を読む。全部の頁を読めた日だけ ok で、読めない日は台帳が代わる。多肉X'mas の公式頁(flarie.jp)はサイト全体が 10-27 から一時休止(503)で、url を主催の Instagram に替え organizerIg を入れた。その Instagram は個人アカウントで Business Discovery では読めず、watch-sources の apiStatus=personal としてブラウザのローテに入る。sitelib.request_url を足し、fetch_text と probe_status が日本語を含む URL を送れるようにした。urllib が UnicodeEncodeError で落ち、草木日和の画像が毎回「判定できない(-1)」になっていた
- 2026-10-31: 監査 organizer_ig_unknown_soon(7日以内に始まる回だけ)を organizer_ig_unknown(開催前の回すべて)にした。7日の窓だと掲載から開催の1週間前まで誰も主催を調べず、ブラウザの要る調べものが直前に1件ずつ回ってきた(第10回 ボタニカルライフは 9-12 に載せた回)。開いていた11件を埋めた: Book KASAMA(主催を笠間工芸の丘から直した。工芸の丘は共催)、井頭公園、GreenSnap、穂ノ花、オキボタ3回、花友フェスタ、ちびGO、変態植物倶楽部、BORDER BREAK!!(BBB の @borderbreakbeyond)。BORDER BREAK!! 11th は会場が HDC神戸・時刻が決まっていたので、調整中から書き直して tbd を外した
- 2026-11-05: 監査 metric_moved の upcoming_no_image / eyecatch_backlog を、中央値と開催予定の件数での換算から、前回の監査との差を addedDate(新規掲載)と image-rejected.json(人が外した画像)の実数で引く読み方に替えた。換算は 08-28・09-01・10-10 と直したが、17件を足した日に「64 → 79(換算 60)」で鳴った(画像付きの回がまとめて終わって開催予定が減っていた)。2つの指標は同じ集合なので定義を1つにし、鳴るときも1行にした。PUKUBOOK を coverage-sweep.py の5つ目の情報源にした(トップと地域別の頁12枚。台帳 pukubook-events が8日回らず期限切れ)。照合を judge() に切り出し、情報源が持つ県・英名・会期を渡す。県の食い違う回に当てないことで、主催公式の一覧で消えていた Jolie Nursery の2回(豊洲・水戸)が出た。見送りの名前の末尾の注記は照合に使わない。監査 coverage_gap_stale の引き直しも同じ judge にした。取り込んだ水戸の回に enrich が一覧の頁の別の回(三郷)の時刻を書いたので、sitelib.announced_dated_hours が同じ行の2つ目からの範囲も前の範囲と同じ日に紐づけるようにした
- 2026-11-06: NextMeet の定期の目視照合(manual-sweeps.json の nextmeet-monthly-check)を外し、coverage-sweep.py の照合(judge)に場所の裏付けを入れた。相手の場所(NextMeet の「会場 / 住所」、まとめ記事の所在地、主催公式の一覧の見出し)とこちらの location・mapQuery(見送りは名前の注記)の市区町村(muni_of)が両方読めるとき、一致を求める。目視は回るたびに「同じ日の別の回に当たって取りこぼしが消える」を見つけ、その都度その型だけを直していた。台帳は 10-24・10-26・11-06 と期限を切らし、event-monitor は2度「ブラウザが要る」と書いて回さなかった。11-06 の NextMeet 108件で判定の変化は0
- 2026-11-07: 監査 rejected_revisit_due を足した。再評価待ちの見送りで、開催の10日前から開催日までに一度も見ていない回を urgent で出す(それまでは最終評価から30日の info と、開催日を過ぎた後の expired しか無かった)。desc_date_mismatch の言い訳の語に「に続いて・に続き・以来」を足した(前の回の日付を続きの言い方で名指しする説明文が鳴っていた)
- 2026-11-08: プレイブック(docs/task-playbook.md)を話題別に書き直した(474KB・5,128行 → 57KB)。日付つきの節を足し続けて、訂正が元の記述の後ろに重なり、古い規則と新しい規則が並んでいた(listing-policy で決着した子どもの写真の扱いが「採らない」のまま残っていた)。§1〜§6 の番号と、コードが参照する節の名前は残した。整理前の全文は `git show 79e146e491f1:docs/task-playbook.md`。書き方の規則を §4 に置き、監査 playbook_oversize(72KB)で上限を見張る。この文書の §7 にあった運用の注意はプレイブックと重複し、古くなった記述もあったので、プレイブックに寄せた。
- 2026-11-09: 日次メールの判断の根拠が「・t ・a ・s ・k …」と1文字1行で届いた。site-health-check が pending-judgments.json の facts を文字列で積み、sitelib.judgment_fields がそれを配列として回していた。読む側は文字列を1行として扱い(sitelib.str_list)、監査 json_field_shape(urgent)で、タスクが手で書く JSON の配列の項目(events の aliases / tags、見送りの aliases、facts、台帳の history など17か所)に別の型が入ったら出す。あわせて whyHuman(人の判断が要る理由)をメールに出す。読む側が無く、判断の材料が届いていなかった。
- 2026-11-09: 肥大化の整理。(1) カードの「行きたい」のハートを、1枚に2〜3個埋めていた SVG からフッターの symbol の参照に変えた。トップ 484KB→404KB、即売会タグと2026年のアーカイブは約1MB→約0.9MB。見た目は17頁×PC/スマホの全頁の画面で前後一致を確かめた。監査 page_weight_over(gzip 150KB・要素2万個)を足した。(2) style.css から、どこからも参照の無いクラス68個の規則(セレクタ157個)を消し、コメント付きの原本を style.src.css に分けた。配信用の style.css は build-css.py がコメントを落として作る(css_source_drift が直接の編集を出す)。配信の CSS は gzip 26KB→13KB。(3) architecture の §8 の履歴をこのファイルに移した(59KB→9KB)。起動時に読む文書の上限を startup_doc_oversize で見る。(4) タスクの clone を --filter=blob:none に(289MB・33秒→150MB・11秒)。5本のプロンプトの正本を docs/task-prompts.md に置いた。
- 2026-11-09: 主催別の頁を足した(/organizer/<handle>/ と一覧 /organizer/)。掲載2件以上の主催80件、3件未満は noindex。回の頁に「主催」の行を足し、主催の頁があればそこへ渡す。対象は sitelib.organizer_pages が決める。同じく Search Console の取り込み(scripts/search-demand.py、週1回)を足した。Secret GSC_SA_KEY の設定待ち。
- 2026-11-11: 承認済みのプロンプト変更(conversation:task-prompts-2026-11)を、PC 4750GE につながった会話から update_trigger で5本に当てた。戻りは「prompt re-signed by 4750GE」で、フォルダ・承認の設定・実行の履歴は残った。同じ会話でも、リンクされる前に呼んだ1回目は needs_device_approval で変わらなかった。10-25 と 11-09 の「会話からの update_trigger は不可」がリンク前の呼び出しだったかは確かめていない。プレイブック §1 の 7、task-prompts.md、日次メールの文面、audit.py の注記を「4750GE につながった会話が当てる」に直した
- 2026-11-16: トップに日程の絞り込み(全日程・今週末・来週末・今月)を足した。地域・県・検索と掛け合わせ、URL の when= に残す。固定の帯は狭い画面で1段に収める決まり(09-08)なので、チップは一覧の見出しの下に置いた。0件のときは「条件に合う開催予定のイベントはありません」と、日程を外す導線を出す。週末の範囲を sitelib.weekend_span(土日と続く祝日)に一本化した。/this-weekend/・日次メール・Instagram の週末投稿が土日だけをそれぞれ別に計算していて、日次メールは日曜に翌週末を数えていた。今週は 11/23(月・祝)の3件が今週末に入る。GA4 に filter_region / filter_pref / filter_date(filter_value)と search(search_term)を送る。押したときだけで、URL や localStorage からの復元は送らない。あわせて、押すUIが無くなった処理を消した: top-filter.js のタグ絞り込み・行きたいモード・?tag=(これが nav.js の行きたい件数の受け口を上書きしていて、トップで押してもヘッダーの数が増えなかった)、status-auto.js の並び順選択(09-08 撤去)と開催中の節(09-18 撤去)の分岐、詳細頁で data-date-end が空の10頁が毎回 events.json(約1MB)を同期取得していた処理、affiliate.js の .detail-sidebar 制御、それらだけが生かしていた CSS(.filter-tab、.detail-sidebar、.detail-meta-item)
- 2026-11-17: Search Console の取り込みを動かした(Secret GSC_SA_KEY。設定は docs/search-console.md の「今の設定」)。初回の search-demand.json で、回の頁に着地した語句(富士山フェスタ・あさみやマルシェ など)を未掲載の手がかりに、名前を含まない語句(植物イベント 関東 2026・多肉植物イベント 静岡 など)を特定の回・シリーズに数えていた。前者は別名「丸十家具 植物イベント」のような回に当たっていた。search-demand.py は、種類・植物・地域・県・日付の語を除いて何も残らない語を照合に使わず、回の頁に着地した語句は候補から外す。self-test に実データの3つの型を足した
- 2026-11-17: Search Console で手直しの輪を回すようにした(docs/search-console.md の「手直しの輪」)。search-demand.py が4つの一覧を頁・回ごとの指示(actions)にまとめ、直すタスクを付ける。頁の文言・回の頁・主催の頁は週次点検が週3件、未掲載の催しと終わった回の次の回は毎朝のタスクが1日3件。記録は search-demand.py --log で search-actions.json に書き、その push で取り込みが回り直す。測定は手直しの語句のクリック率の前後28日比較。頁ごとのクリック数で比べる案は、開催が過ぎた回の頁が何をしても下がって見え、戻すべきでない別名まで戻すことになるのでやめた。型ごとの成績が priority に掛かり、頁の文言の worse だけを戻す。監査 search_actions_idle・search_action_worse を足した。初回の指示で、終わった回の頁の伸びしろ(ボタジャム 2026 など)と、回より先の年の語句(アガベ ミーティング 2027)を回の頁の手直しにしていたのは、次の回の告知探しに回した。「ボタニカルイベント」のように名前の部分が一般語の語句は未掲載の手がかりから外した
- 2026-11-18: 地域・県・会場・今週末・今月の頁へ、トップと回の頁からリンクを張った。回の頁のパンくずと「◯◯の他のイベントを見る」はトップの絞り込み(/?region=)を指していて、canonical がトップなので評価がどこにも渡っていなかった。トップの地域チップと「今週末」「今月」のチップは頁への a にし、押したときはその場で絞る動きを残した。09-10 に県の頁が袋小路と指摘された点は、地域・県の頁のパンくずに県のチップを置いて解消した。回の頁の会場の節に会場の頁へのリンクを足した(会場の頁107件は会場別の索引からしかたどれなかった)。監査 hub_unlinked・param_url_link を足した。あわせてトップの見出しから件数を出して日程のチップの段に移し、見出しを 360px まで1行に収めた。畳んだ検索の丸にプレースホルダの1文字目が覗いていたのを消した
- 2026-11-22: 取りこぼし候補の照合で、会場が2か所の回を場所で外していたのを直した。平田ナーセリーの一覧の「福岡県春日市・福岡市西区」から市区町村を1つ目(春日市)しか読まず、11/22 の小戸店(福岡市西区)の掲載済みの回が場所の照合で外れていた。名前は当たっていたので、日次メールの「aliases を足す」では直らなかった。munis_of で並べて書いた市区町村を全部読み、どれかに合えば当てる。coverage_gap_logged_but_open は、名前・県・場所のどこで外れているかを行ごとに出す
- 2026-11-30: 主催から取り下げの依頼が来た(問い合わせフォーム「記事の削除」。許可なく載せた、アガベのイベントではない、が理由)。依頼の頁だけでなく、同じ主催の掲載7回と画像、主催の頁、見張り(watch-sources・organizer-posts・crawl-sources)から外した。掲載基準に organizerOptOut を足し、取り下げを求めた主催の回は sanity-check-new-events が新しく入れず、監査 optout_organizer_listed が載ってしまった回を出し、track-updates が更新のお知らせに名前を出さない。rejected-events に語彙 optout と seriesWide の見送りを足した。about.html に取り下げに応じることを書いた。コードの注記と自己テストに残っていた主催の名前と告知文は、一般の書き方に置き換えた。対象の範囲(多肉の催事を載せる)は変えていない
- 2026-12-07(event-monitor): 監査 past_tbd_status(info)を足した。終わった回が eventStatus=tbd のまま残っていれば出す。tbd は開催前の印で、終わった回では開催も会場も確かめていないことを示す。当日のデータで1件(plant-freaks-4th-2026)
- 2026-12-07(event-monitor): 新規の取り込み(merge-new-events.py)で dateDisplay が無ければ会期から埋めるようにした。手書きの new-events.json 6件が dateDisplay 無しで入り、required_field_empty が 0→6 になっていた。6件は events.json を直した。あわせて監査 series_organizer_ig_conflict(info)を足した。series_organizer_ig_missing が「出典が別の handle」として件数だけ出して外していた回(シリーズの主催の handle が回ごとに割れている)を一覧で出す。初回5件(いばたま vol.9 の @ibatama.ta29 と vol.10 の @tanical2929 など)。
- 2026-12-07: agave の定期タスク5本を「agave-navi 朝」1本にまとめた(目崎の指示)。PC が 10:41 までつながらなかった日に5本が一斉に起動し、同じ repo への push が4回衝突し、同じ event-monitor が2本並走し、日次メールを送った記録が push の衝突で残らなかった。工程は event-listing-review → agave-event-update → agave-navi-eyecatch → site-health-check(月曜と、前回から7日以上たった日)→ event-monitor の順で、工程の名前を taskId としてそのまま使う(台帳とレポートの名前は変わらない)。2本目を止める印を `record-run.py --claim / --release` に足した。印は task-runs.json の locks に書いて push し、push の原子性で先に通った1本だけが走る。負けた回は rebase せず origin に合わせ直して claim をやり直す。event-listing-review の trigger を名前とプロンプトを変えて引き継ぎ、残り4本の trigger は消した。event-monitor は同じ回の中なので組み込みブラウザを使える。手順書を読むのも1日1回になった。
- 2026-12-30: 検索結果に出る題名と説明を、頁の種類ごとに来ている語句に合わせて作り直した(型と根拠は docs/search-console.md の「題名の型」)。回の頁の題名は名前だけで、「花友フェスタ 2027」に出ていた頁に 2027 も日付も無かった。地域の頁は年が明けるまで「(2026年)」のまま、県の頁の見出しは「大阪のイベント」だった。年は `sitelib.year_label` が開催予定から決めるので、書き換えは要らない。あわせて (1) 今日・明日の頁 /today/ を足した。(2) index する頁の robots に max-image-preview:large を付けた(`sitelib.robots_content`)。(3) 予定が無く掲載2件だけの会場53頁と、中身が閲覧者の手元にしか無い行きたいリスト、404 を noindex にし、種類のタグ4つの canonical を /category/ に向けた。sitemap は739→682。(4) 詳細頁の JSON-LD が主催名に回の名前を入れていたのを直し、開催時間が1つの回は開始・終了の時刻も入れた。(5) `scripts/indexnow.py` を足し、health.yml の最後で変わった頁を Bing などに知らせる。(6) search-demand.py が頁の種類ごとの成績(pageTypes)を出し、`--log-type` で記録した型の手直しを種類全体の率で測る。変更前の28日は、回 2,160クリック・表示3.21万・率6.7%・6.9位、地域 270・5,690・4.7%・7.1位、県 402・7,522・5.3%。
- 2026-12-30(3回目): 主催の投稿に入場料が出ているのに空のままの回を、監査 `admission_in_organizer_post` で拾うようにした。
  載せたあとの投稿で入場料が出ても読み直す工程が無く、開催予定243件のうち入場料があるのは32件だった。手元の投稿に書いてあった5件と、
  出典に料金が出ていた樹祭を埋めた。`affiliate_click` には GA4 に登録済みの dest と role を足し、置き場所ごとのクリックを数えられるようにした
  (shop と placement は GA4 に登録が無く、2026-08-24 から件数しか出ていなかった)。
- 2026-12-30(4回目): 回の頁の並びを変え、出店者一覧と店の頁を足した。
  きっかけは AdSense の不承認(2026-09-27「有用性の低いコンテンツ」)と、PV を伸ばす相談。
  index 対象の回の頁365件で本文を測ると、その頁にしか無い文は約2割、5%以上の頁に出てくる文が57%だった。
  (1) 「よくある質問」「はじめての◯◯ガイド」「会期の言い直し」「編集方針の断り書き」を外した。どれも表の言い直しか共通の文。
  FAQPage の構造化データも外した(Google はこの種の頁の FAQ を検索結果に出していない)。
  (2) 近い日程・地域のイベントを、頁の下(スマホで約3,300px)の文字の一覧から、概要の下の画像つきの帯に移した。
  (3) アフィリエイトの枠を縦積みから横送りの札にし、近い日程のイベントの下に置いた。スマホで約1,200px あった。
  (4) 主催の投稿の本文から出店者を読む `extract-vendors.py` を作った。organizer-posts.json は主催ごとに最新12件しか残らないので、
  git の履歴の166版(2026-09-23〜)から投稿17,585件を集めて種にし、226回・2,818店を読めた。2回以上出ている店は790。
  (5) `/shop/`(お店から探す)と店の頁を作った。主催の頁を持つ店はそちらに「ほかのイベントへの出店」を続ける。
  「キングプランツ」「カトーエンゲー東京」のような店の名前の検索で、頁が無いのに90日で約1,300回表示されていた(語句が見える分だけの数)。
  店の頁は AdSense の審査が通るまで noindex(`sitelib.SHOP_IN_SEARCH`)。一覧だけの頁をまとめて増やさないため。
- 2026-12-30(5回目): 耐寒性ガイド(/guides/agave-winter-hardiness.html)の表を9行から167品種にした。目崎の耐寒リスト(スプレッドシート)から
  `import-hardiness.py` で書き出した `guides_content/agave_hardiness.json` で組む。写すのは名前・温度・雨・暑さ・蒸れ・置き場だけ。
  きっかけは検索の語句。「アガベ 耐寒性」とその仲間で90日に2万回以上表示され、「アガベ レオポルディ 耐寒性」のように品種の名前で来る人が多いのに、
  頁にその品種が無かった。それまでの表は耐寒リストを直す前の値で、エボリスピナ、ハバディアーナ、アスペリーマなどの温度が食い違っていた。
- 2026-12-30(6回目): 目崎の判断で、耐寒リストのアガベ以外283種も公開した(/guides/succulent-hardiness.html。`import-hardiness.py` が2枚のシートを読む)。
  冬越し・チタノタ・塊根植物・グラキリスのガイドにあった温度と置き場も、耐寒リストに揃えた。
  植木市は掲載対象(目崎、2026-09)なのに listing-policy に書いておらず、11月と12月の2件を見送っていたので規則に入れた
  (`outOfScopeGenres.plantFairs`)。取りこぼし探しの語にも足し、終わっていない1件(麻布台植木市2027)を掲載した。
  らん展・クリスマスローズ展・花の展覧会までは広げない(目崎、2026-12-30)。
- 2026-12-30(7回目): 季節の一覧(/season/)を作った。きっかけは検索の語句で、「アガベ 福袋 2027」「塊根植物 福袋」など16の語句で90日に77回表示・8クリックあり、
  出ていたのは福袋を扱う回の頁1つだけだった。初売りと新春の回は26件載っていて、福袋・福箱が出る回はそのうち10件。
  どの季節をどの年で出すかは `sitelib.SEASONS` と `seasons_now` が決める(福袋・初売り、ゴールデンウィーク、お盆、シルバーウィーク。5件そろった季節だけ頁を作る)。
  福袋の頁だけ、アフィリエイトの枠を一覧の前に置き、中身を通販の福袋にした(`affiliate-links.json` の guides の `season-hatsuuri`)。
  あわせて、年が明けた日に、去年の回しか無い頁が「2027」だけを名乗る不具合を直した(`year_label`。1月1日の日付で全部作って確かめたところ141頁)。
  予定の無い主催・会場・店・県の頁には、前回の日付と名前を書くようにした。それまでは件数だけだった。
- 2026-12-31: 画像を軽くした。`build-thumbs.py` が `thumb/` に WebP を作り、一覧の札には長辺480px(平均119KB→32KB)、回の頁の大きい画像には
  元と同じ大きさの WebP(平均115KB→60KB。終わって14日を過ぎた回のぶんは消す)を出す。og:image と構造化データは元の JPEG のまま。
  遅い回線を模した計測で、検索から来る人の65%が着く回の頁は、大きい画像が出るまで4.4秒のうち3.7秒が画像の読み込みだった。
  関東の頁は、最後まで送ると画像だけで18MB あった(今は4.8MB)。GitHub Pages の転送量の目安(月100GB)にも余裕ができる。
  回の頁は画像が届いたときに日時と会場の表が下へ飛んでいた(CLS 0.23)ので、先に場所を取るようにした(0)。
- 2026-12-31(2回目): 回の頁に、その月の一覧へのリンクを足した。月別の頁へは月別の索引からしかリンクが無く、2026年10月・11月の頁は
  Google が一度も見に来ていなかった(Search Console の「検出 - インデックス未登録」)。月別の頁どうしも前後の月でつないだ。
  出店者一覧の店の数は、概要に主催の言う数がある回では出さない。handle ごとに数えるので主催の数と合わない(サンタフェ 82店舗と101)。
- 2026-12-31(3回目): 季節の一覧への帯をトップの一覧の上に出す(目崎の判断。`sitelib.season_bar_html`)。出るのは季節の始まりの45日前から、
  予定の回が残っているあいだだけ。福袋の頁は公開した翌朝に Google に登録されていた。
- 2026-12-31(4回目): LINE・X・Google のおすすめに出る画像を、告知画像の全体に日付・名前・会場を添えた横長(1200×675)にした(目崎の判断)。
  `build-og.py` が `og/` に作り、og:image・twitter:image・構造化データの先頭に出す。それまでは正方形の800pxで、横長に切られて題字や日付が落ちていた。
  Google のおすすめは3か月で11,700回表示・219クリック、うち1つの回の頁だけで8,079回・170クリック(Search Console の Discover)。
  大きく出る条件が横1,200px 以上。告知画像の無い回は日付と名前だけの画像、他所のサイトの画像を使う4件は今のまま。終わって14日で消す。
- 2026-12-31(5回目): ガイド11本に運営者の株の写真を載せた(目崎の判断。Instagram @m.z.plants に公開済みのものだけ)。取り込みは `scripts/import-photo.py`、
  原稿では `{{photo:名前|説明}}`、題名の下と共有の画像は META の `photo`・`photo_note`。1枚も写真が無く、共有の画像も全部が共通の1枚だった。
  発根の記録(炭の粒で1週間)、札の読みの違い、モンスト・綴化の説明も足した。書いたのは公開済みの投稿と耐寒の一覧にある事実だけ。
- 2026-12-31(5回目・日付): ガイドの「最終更新」と公開日が毎日その日になっていたのを、原稿の中身が変わった日に直した(`scripts/guide-dates.json`。公開日は git の最初のコミット)。
  IndexNow にもガイド全部を毎日「変わった」と送っていた。sitemap の lastmod も中身だけで決める(`generate_sitemap.page_fingerprint`)。回の頁の下の
  「これから開かれるイベント」が入れ替わるだけで、12-26 から 12-27 に599枚が「更新」になっていた。同じ2日を新しい見方で比べると15枚。
  監査 `sitemap_lastmod_churn`(半分より多くが同じ日に更新)と `guide_photo_missing` を足した。
- 2026-12-31(5回目・当日の回): 一覧の冒頭の文に、きょう開かれている回を先に書く(`next_fact`)。それまで次に始まる回だけで、
  元日に大分の頁を開くと、開催中の初売りではなく3月の回が「直近」と出るところだった。
- 2026-12-31(6回目): 耐寒性ガイドの見出しと文章を 11-22 以前の形に戻し、167品種の表は後ろに移した。11-23 の手直し(題名・冒頭の表)の翌日から
  検索の来訪が1日9人から1〜2人に落ち、12-30 の作り直しでも元の見出しを消していた。温度は耐寒リストの値、チタノタの節を足した。
  同じことを防ぐために、人が来ている頁の文言を手直しの指示に出さない(`protected`)、急に減った頁を週1回の取り込みで拾う
  (`drops`、監査 `search_page_drop`)、消えた見出しを知らせる(監査 `guide_heading_lost`)を足した。経緯は docs/search-console.md。
- 2026-12-31(6回目・集計の記事): `/guides/event-data-2026.html` を書き直した。「春と秋に集中する」「真夏も屋内で続く」は集計から言えないので消し、
  月の件数は掲載を始めた時期の影響を受けていると書いた。週末ごとの件数、開始時刻、中止を足し、棒グラフ(原稿の `%% 名前 | 数 | 文字`)で出す。
  年が明けたら日付を書かないので、中身が変わらない日は更新にならない。
- 2026-12-31(6回目・計測): ガイドの本文中の広告リンクも `affiliate_click` で数える(role は guide_text)。それまでは outbound_click に混ざっていた。
- 2026-12-31(7回目・住所): 頁に出している会場の住所を、検索に渡す構造化データにも入れた。venue を会場名だけにした 2026-09 から、住所が location にしか無い回で抜けていて、
  検索に出る368枚のうち320枚に無かった。地図にだけ入っていた住所は頁にも出し(`split_venue`)、番地の無い回は同じ会場の別の回の住所を使う(`sitelib.load_venue_addresses`)。
  五反田TOCビル・久屋大通庭園フラリエ・町田パリオ・刈谷市産業振興センター・なばなの里は公式の案内と主催の告知で確かめて mapQuery に書いた。会場ごとに1回書けば足りる。
  スモリの家(2026-07)の地図は会社の本社を指していたので、会場の住所(名取市愛島郷)に直した。監査 `jsonld_address_missing`。
- 2026-12-31(7回目・文字): 構造化データに HTML 用に直した文字が入っていて、名前が「Plant &amp; Pot」になっていた(49枚)。`sitelib.json_text` を通す。
  店の頁のパンくずは二重に直していて、画面にも「&amp;」と出ていた(14枚)。監査 `jsonld_html_entity` と `html_escaped_twice`。一覧の構造化データに、会場の名前として「調整中」を出すのもやめた。
- 2026-12-31(7回目・順位の見張り): 急に減った頁の見張り(`search_page_drop`)は、順位が1つ以上下がったか、表示が3分の1ほどに落ちたときだけ鳴らす。
  茨城の頁は1日2.0→0.3クリックで鳴ったが、順位は4.9のままで、探す人が減っただけだった。
- 2026-12-31(8回目・会場の場所): 会場の場所と最寄り駅の台帳 `scripts/venue-geo.json` を足した。それまで会場の場所を持っておらず、マップは全部の回を
  県庁所在地のまわりに乱数で散らしていた。回の頁のアクセスの行も、これからの247回のうち1回にしか無かった。
  場所は国土地理院の住所検索(番地まで合ったものだけ)と、OpenStreetMap の施設名(同じ市で名前が合うものだけ)で決める。これからの247回のうち198回は会場そのものの位置、
  26回は市区町村までのおよその位置、21回は会場が未定。新しい会場はビルドのたびに引く。駅は国土数値情報の鉄道データで、直線距離を出す。主催の案内(`access`)があればそちらを出す。
  使う所: マップ(会場ごとに印1つ。押すとその会場の回が並ぶ)、回の頁のアクセスの行、会場の頁の住所と最寄り駅、構造化データの `geo`、
  「近くの回」の並び(日程の近さに会場の近さを足す。地方をまたいでも60km以内なら拾う。丸亀の回に倉敷と徳島が並ぶ)。
  出典の表記は about.html とマップ。監査 `venue_geo_missing` `geo_credit_missing`、マップの中身は `embedded_event_set_drift`。
- 2026-12-31(8回目・重さ): カレンダーとマップに events.json の全項目を埋め込んでいたのを、使う項目だけにした(430KB → 173KB)。
- 2026-12-31(9回目・取りこぼし): 主催がもう告知している回が6つ抜けていた。第11回 花友フェスタ(11/6 ポートメッセなごや)、THE BOTANICAL SHOW 8TH(11/13-14 茅ヶ崎)、
  愛珍植祭 広島(9/25-26)、多肉とみどりのマルシェ フラリエ(3/20-22)、第4回 タイガープランツハンダーズ(4/25 北名古屋)、ボタニカルライフ 春(3/6-7 笠間)。
  見張りの2つの窓の隙間に落ちていた。(1) 出店者募集の投稿は出店側の言い回しとして丸ごと捨てていたが、来年の回はまず募集で告知される。
  (2) 投稿から14日・先150日までしか見ないので、半年より先の回の告知は遠いうちは対象外で、近づいたころには投稿が古く、一度も候補にならない。
  年まで書いた先の日付は、募集・振り返りの投稿からも120日前まで拾う(`ig-organizer-watch.stated_dates`)。`scan-organizer-posts.py` の一覧にも出る。
  この日の約4,500投稿に当てて出たのは9件で、載せるもの5件、別名を足して消えたもの1件、見送りに記録したもの3件。日程変更の告知に書かれた変更前の日は出さない。
- 2026-12-31(10回目・地植えの頁): `/guides/agave-outdoor-map.html`「アガベを地植えできる地域と品種」を足した(目崎の判断)。
  地域を選ぶと品種の置き場が、品種を選ぶと全国の地図が出る。気温は気象庁の観測所908地点の年最低気温(2016〜2025年)、品種は耐寒リスト。
  分け方は練馬での実際の置き場が土台で、練馬より寒い地点では耐寒温度で決める(`wintertool.place`。`winter-tool.js` にも同じ規則があり、自己テストが突き合わせる)。
  選んだ地域に近い地点の7日間の最低気温は、頁を開いた端末が気象庁の予報を直接読む。「現在地から選ぶ」の位置は端末の外に出さない(privacy.html)。
  ガイドは28日で18,227回表示されて105クリック。Google の AI の回答が一般論に答えてしまうので、地域ごとの答えを頁に置いた。既存の耐寒性ガイドとは題名の語を分けた(地植え)。
  監査 `winter_tool_broken` `winter_lows_stale`。
- 2026-12-31(10回目・大型の並び): トップの一覧の下に「これからの大型イベント」を出した(目崎の判断。`sitelib.big_rail_html`)。タグ「大型」の回を、9日先から日付順に10件。
  一覧は日付順に10件ずつなので、数か月先の大きい回に気づけなかった。クリックは GA4 の `internal_click`(role: big_rail・season_bar・near_rail)で数える。
- 2026-12-31(11回目・出店者募集): 出店者を募集している回の一覧 `/recruit/` を足した(目崎の判断)。元は events.json の `recruit`(締切・早割の期限・出店料・募集しているもの・募集の投稿)。
  募集している回の頁には「出店」の行が出る。締切を過ぎるか、締切の無い募集は確かめてから45日で消える。書き方と拾い方は `scripts/recruitlib.py`。
  朝のタスクは `scan-organizer-posts.py` の最後の節に出る候補を読んで書く。4日書かれないと監査 `recruit_unread` が知らせる。
- 2026-12-31(11回目・メニュー): 手書きの13頁(トップ・カレンダー・マップなど)が自前のメニューを持っていて、「お店から探す」がトップのメニューに無かった。
  `sitelib.nav_overlay_html` を唯一の元にし、`sync-footers.py` が入れる。
- 2026-12-31(11回目・sitemap): 足した頁が sitemap から漏れても気づけなかったので、監査 `sitemap_page_missing` を足した。
- 2026-12-31(12回目・広告の案内): `/sponsor.html`「広告掲載のご案内」を足した(目崎の判断。料金は載せない)。鉢・用土・育成ライトのメーカーと植物を扱う店が対象。
  申し込みはお問い合わせフォームの「ご意見・ご要望」。枠の実装は、申し込みが来てから作る。
- 2026-12-31(12回目・メニュー): 「植物ガイド」をメニューに足した(目崎の判断)。それまではフッターからしか行けなかった。
- 2026-12-31(13回目・表示の数字): GA4 の表示・訪問・来た道・押された場所を、Search Console と同じ週1回の Actions で `traffic.json` に取り込む(目崎の判断。`scripts/traffic.py`、docs/search-console.md)。
  広告掲載のご案内の数字は手で書いていたのをここから出す。監査 `traffic_tag_lost`。
- 2026-12-31(14回目・当日の案内): 開催予定の回の頁に「当日の案内」(入場・支払い・駐車場・飲食・体験・雨天・ペット・持ち物)と、概要の2段落目を足した(目崎の判断)。
  元は events.json の `visit` と `detail`。書き方と拾い方は `scripts/visitlib.py`。開催予定の全件の主催の投稿と、告知画像119枚を読んで書いた。
  説明文にあった駐車場・雨天・整理券の文は `visit` に移した。検索結果の説明文にも「整理券・駐車場の案内あり。」と出す。
  回の頁は、Google の AI の回答から来るクリックの8割近くを受けている(docs/search-console.md)。
  朝のタスクは `scan-organizer-posts.py` の最後の節に出る投稿(開催45日前から)を読んで書く。4日書かれないと監査 `visit_unread`、書き方の誤りは `visit_invalid`。
  画像にしか書いていない事実もあるので、`apply-eyecatch.py` は採用のたびに、その回にまだ無い項目を出す。
  読み直しで直した誤り: 花友フェスタ2027「初めて幕張メッセで開く」(第8回も同じ会場)、愛珍植祭の先行入場は現金のみ、オキボタ March の3/19の閉場時刻と入場料。
- 2026-12-31(14回目・関連する回): 同じ催しの別の回が無い74頁に「同じ主催のイベント」を出した(目崎の判断。`build-detail-pages.series_events`)。
  並びは日付の遅い順で、全国を回る催しの1月の頁に5月の回だけが並んでいた。その回に日が近い順に選び、日付順に並べる。
  会場が毎回同じ催しでは、開催履歴と同じ会場の一覧に同じ回が並んでいたので、上の節に出した回は下から除く。監査 `venue_history_drift` もこの決まりで見る。
- 2026-12-31(15回目・当日の案内の書き漏れ): 書いた案内を元の投稿の行と突き合わせ、四国造園の支払い、珍奇植物フリーマーケットの駐車場と支払いなど、書き漏れていた項目を足した。
  以後は `visitlib.gaps` が、読んだ投稿に行があるのに書いていない項目を朝の点検と監査 `visit_gap` に出す。
  正月の回は API で読めない主催のプロフィールも開き、NBgarden の時間と臨時駐車場、小田園芸のセリ会などを足した。
- 2026-12-31(15回目・投稿の日付): 「主催の◯月◯日の投稿」が、朝9時までの投稿で1日前になっていた。API の時刻は UTC で、頭の10字をそのまま日付にしていた。
  `sitelib.jst_day` に寄せ、出店者の台帳33回と当日の案内20回の日付を直した。
- 2026-12-31(16回目・待ってから聞くこと): `pending-judgments.json` の項目に `showFrom` を付けると、その日から日次メールに出る。
  AdSense の再審査は、直した頁を Google が読み直すのを待って 2027-01-14 から聞く。
- 2027-01-01(手順書の分割): `docs/task-playbook.md` が上限(72KB)に張り付き、日次メールに出た。数バイト削って収めるのを12月から4回繰り返していた。
  全工程が1つの文書を読み、気づいたことを全部そこに足していたのが原因。どの工程でも要ることだけを残し、作業ごとの規則は `docs/playbook/` の8ファイルに文を変えずに移した。
  工程ごとに読むファイルは §3 の表だけに書き、`record-run.py` が工程の始めに出す。日次メールの項目の直し方の表は監査の note と重なっていたので、note に寄せ、項目が出た回だけ `audit.py` の出力に出す。
  上限は1ファイル 24KB。上限を超えるコミットと、9割を超えた文書に足すコミットは `scripts/githooks/pre-commit` が止める(8割まで縮めるか話題で分ける)。監査 `startup_doc_oversize` `playbook_index_broken`。
- 2027-01-01(掲載基準): `listing-policy.json` も上限の84%だった。前例 62件(23KB)はどれも `rejected-events.json` か `events.json` に同じ記録があったので外し、前例の形でしか書いていなかった規則は規則として書き直した(68KB → 45KB)。
  「以後の回も同じ判断」と書いてあった15シリーズは、見送りの記録に `seriesWide` を付けて機械が当てる。
- 2027-01-01(日次メール): 「直せずに残っていること」は、合図を押す前の監査に出ていた項目だけにした(`sitelib.seen_before_mail`。初めて出た時刻は `audit-history.json` の `since`)。
  10-24 からの20件に当てると、外れるのは最後の push で生まれた4件(11-29・12-25・12-27・2027-01-01)だけで、タスクが見て残した16件は変わらず載る。
- 2027-01-01(取りこぼしの照合): 無関係の回の名前に当たって、よそに出ている回が候補に出ないまま消えていた。8月以降の回887件を1件ずつ外して、よその一覧に出た回として当てると、195件(22%)が別の回か見送りに当たった。直した後は15件(1.7%)。
  緩すぎる側のバグは候補が減るだけで見えないので、この数え方を観測値 `coverage_hidden_by_match` として毎回の監査に入れた(急に増えると `metric_moved` が鳴る)。
  - `seriesWide` の見送りを語の一部で当てていて、「多肉植物の販売日」の記録が多肉植物と書いた見出しに、「MS_kyoto_plants」が京都の催しに当たっていた。名前か別名がそのまま出たときだけ当てる
    (`sitelib.series_rejected`。別名は「店の名 + 型」とも書ける)。監査 `series_rejection_broad`。
  - 照合の語が「初売」と「初売り」を2語と数えていた。また、4つ以上の主催が名前に使う語(`common_words`。events.json から数える)だけでは同じ回と言わない。
  - LEAFLA の頁の構造化データから、主催の IG、会場と住所、会期、1行の説明を読む(`extract_leafla_events`)。場所と主催で当て、名前に植物の語が無い催しも説明で見る。見る見出しは延べ58件から190件に増えた。
  この日の全部の情報源に当て直して新しく候補に出たのは14件で、どれも福袋・値引き・教室・らん展・花の展示・会費制の交換会だった。見送りに記録した。
