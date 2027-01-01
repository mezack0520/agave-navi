# 載せる・直す

## 3.2 載せる前の照合

- 既存とは slug、名称、aliases に加えて、日付と会場、主催IGの±45日、日付の重なりと県で当てる。
  アグリゲータは会場名やブランド名で名前を付けるので、名前だけでは当たらない。3字以下の短い名前も名前では当たらない。
- 見送り(`rejected-events.json`)にも当てる。理由が「回が無い」「休会」の記録に当たったら、会場公式か主催の一覧で、その日付に回があるかを確かめ直す。
- 略称や別名で当たったら、既存の回の `aliases` に足す。既存の aliases に当たる呼び名、同じ出典頁・同日・同会場の回は sanity-check が重複として黙って落とす。sync-events のログに `REJECT` が出たら既存の回を直す。
- 同じ会場、同じ日に別の主催が並べて開く回は二重掲載ではない。主催と告知の投稿が別なら、併催として `coexistsWith` を書く。
- 2会場の回と巡業は、会場ごとに別の回にする。同じ name の開催予定が並ぶときは name に日か会場を足す(`same_name_upcoming`)。
- 載せたら、同じ回の見送り記録を消す(`rejected_but_listed`)。
- 載せた回の location が既存の会場と表記違い(「ESTINATE HOTEL」と「ESTINATE HOTEL NAHA」)で割れると、`merge-new-events.py` が `VENUE-SPLIT:` を出す。同じ施設なら古い回の location と mapQuery を新しい回の表記に揃える(`venue_key_split`)。
- 1投稿から複数の回を立てたときと、会場の掲載が3件目になるときは、押す前にコピーした clone で merge と audit を回し、
  `duplicate_event_entry`、`venue_slug_romaji_candidates`、`time_vs_organizer_post` を見る。

## 3.3 載せるかの判断

- 掲載基準は `listing-policy.json` が正。ここには読み方の注意だけを書く。
  前例は見送りと掲載の記録にある。迷ったら節の名前(`storeSale` など)か催し名で引く。policy に前例を書き足さない。
  ```
  python3 -c "import json,sys; [print('-',x['name'],'|',x.get('reason','')[:300]) for x in json.load(open('rejected-events.json'))['items'] if sys.argv[1] in json.dumps(x,ensure_ascii=False)]" storeSale
  ```
- 出店者の告知は「主催は誰か」を書いている。`vendorAnnouncementsOnly` は、主催が別にいて出店者だけが告知している回の規則。
  **出店者の予定表でも、書いた本人がその回の主催なら一次情報。**行ごとに主催を引き直す。
  出店者が自分たちで開く合同の販売会は、出店者の告知が主催の告知になる。会場の投稿に別の主催(「主催者さん @…」)が出ていないかで決める。
- `vendorAnnouncementsOnly` で見送る前に、主催の handle を Instagram の topsearch で1回引く(§3.6)。自己紹介欄の告知も主催の告知として扱う。
- 保留を見直すときは、最新の投稿だけでなく、主催の自己紹介欄を「続きを読む」まで開いて読む。次回の日と会場をそこにだけ書く主催がいる。
- 保留中に見張っている主催の handle に告知が出ないまま開催が近づいたら、出店者の @メンションと、Google の `"<催し名>"`、`<会場名> <市> 植物 instagram`(期間指定なし)で別のアカウントを探し、グリッドを1か月分読む。
- 主催の IG の投稿とプロフィールは、検索のスニペットで読めたものも一次情報。公式サイトが古いことを理由に unverified にしない。
- 作品展は、売るかどうかではなく、作品の主題が対象の植物そのものかで切る。
- 同じ主催が対象と対象外のジャンルの回を並行して開くことがある。「A × B」の併記は主題を言っていない。
  総合マルシェを回ごとに植物テーマで売る主催は、シリーズ単位で覚える。
- 出店者一覧が公開されていれば数える(`breakdownPublished`)。ジャンルは各出店者のプロフィールの自己紹介で数える。
  instagram.com のタブから `fetch('/<handle>/')` の `meta[name="description"]` で、1回の呼び出しで何件も読める。
- 範囲の判定に使うのは、回の主題を言っている文だけ。会場主催の頁の出店者紹介は、その店が普段扱う品目を書いていて、回の品目ではない。
- 主催の固定投稿は、投稿日が古くても本文が更新されていることがある。
- 主催が「◯/◯予定」と書いた自分の次回は、日付が出たものとして tbd で載せる。出店者の予定表に出た日付は `vendorAnnouncementsOnly` のまま。
- 搬入、設営、チケット発売、締切、ボランティアの作業日は開催日に数えない。日付の前後の見出しで、その日に何が起きるかを読む。
- 告知の日付と曜日が食い違ったら、別の投稿で突き合わせる。どちらかを推測で採らず、募集ポータルの日付でも埋めない。
- 出店者の「今後の出店予定」は前年の固定投稿のことがある。曜日で年を確かめる。
- 店の月例の案内の中に即売会の告知が紛れていることがある。個人主催のマルシェは、会場の施設の公式サイトに主催と出店者一覧が出ていることが多い。
- 見送りの記録:
  - `reasonType` は `_reasonTypes` の値(`policy`、`unverified`、`undisclosed`、`cancelled`)だけを使う。
  - name には県名まで書く。一般語1つや短い店名だと掲載済みの回と衝突する(`rejected_but_listed`)。
  - `eventDate` は開始日。決定日を入れない。会期があれば `eventDateEnd` も書く。無いと、会期の途中の日に候補へ戻る。
  - 日付が未確定で見送った回は、日付が確定した日に記録ごと消して載せる。
  - 同じ型で回を重ねるシリーズ(毎月の交換会など)と、アグリゲータが常時載せている長期の催し(PUKUBOOK の「注目イベント」)は、1件に `seriesWide: true` を付けて見送る。
    日付で絞らず、名前か aliases がそのまま出た告知に当たる。「寄せ植えワークショップ」のような一般語を aliases に置くと、ほかの主催の回まで候補から消える。
    名前だけでは広いときは「店の名 + 型」と書く(`sitelib.series_rejected`、`series_rejection_broad`)。
  - 保留(`revisit=true`)は開催10日前に一度見て、掲載か見送りを確定する(`rejected_revisit_due`)。
    決められなければ `revisitedOn` と、理由の末尾に見たことを一文書く。開催日を過ぎたら `revisit=false`(`rejected_revisit_expired`)。
  - 理由に見直しを書き足したら、revisit の有無にかかわらず `revisitedOn` をその日にする。主催の見張りの突き合わせは記録を動かした日で写しの前後を決める(`rejected_touch_undated`)。
- 規則が無い類型に出会ったら `pending-judgments.json` に積み、`listing-policy.json` への追記案を添える。同じ問いを翌日も投げないため。
  項目の形はファイルの description にある。facts は文字列の配列で、文字列1つで書くとメールに1文字ずつ出る(`json_field_shape`)。

## 3.4 一次情報の読み方

- 頁の更新日や記事の投稿日を開始日として取り込まない。開始日を含む記事(`<article>` や本文の入れ物)だけを読む。
- 時刻:
  - 同じ日に複数の会場の時刻を並べた投稿は、その回の会場の見出しの行だけを比べる。巡業の日程の投稿は冒頭に別の催しの時刻を持つ。
    見出し(【名前】や絵文字で挟んだ「名前」)で催しを並べた投稿は、監査も回の節だけを読む(`sitelib.event_section`)。
    見出しの表記が name と違って当たらないときは、`time-reviewed.json` に書く前に、その表記を aliases に足す。
  - 協賛やゲストの「来店予定」、施設の営業時間は、開催時間ではない。
  - 告知の日付の行は月を省くことがある。
  - time を直すときは、sourceUrl も時刻を書いた告知の投稿に替える。古い速報に紐づいたままだと照合が鳴り直す。
    `organizer-posts.json` は最新12件しか持たないので、時刻の食い違いは鳴った日に直す。
    主催の投稿どうしで時刻が割れ、掲載の値を残すと決めたら `scripts/time-reviewed.json` に slug と投稿コードを書く(その回とその投稿だけ照合から外れる)。
- 店や施設の投稿の末尾にある休館日や定休日の日付は、催しの日付ではない。
- 入場料: 出店料や貸しスペース料は入場料ではない。「最終日は入場無料」は入場無料ではない。
- 翌年の回に、今年の回の時間、入場料、フロアを写さない。先の回は、主催がその回について出した項目だけを書く。
- 出典を差し替えたら、time と admission を新しい出典で読み直す。
- 主催が告知を書き直していたら、最新の投稿に合わせる。
- PDF は文字にしてから読み、テキスト層が無ければ画像にして読む。日程がチラシの画像にしか無い告知は、画像を読む。
- SPA の公式サイトは curl では枠しか返らないので、web_fetch か組み込みブラウザで読む。
  Shift_JIS の頁は `iconv -f cp932 -t utf-8` で読む。証明書の中間が欠けた頁は CI からも web_fetch からも読めない(直す先は無い)。
- Threads の投稿は、組み込みブラウザで開くとタブの題名に全文が入る。

## 3.5 項目の書き方

- 項目の定義は `docs/event-data-prompt.md`。`events.json` にキーを足したら `audit.py` の `KNOWN_EVENT_FIELDS` にも足す(`unknown_event_fields`)。
  配列の項目(`aliases`、`tags` など)は文字列1つでも `["…"]` で書く。手で書く JSON の配列の項目は `audit.py` の `_SHAPES` が見る(`json_field_shape`)。
- 値が無いならキーごと消す。null や空文字を入れない。開催前の回に「未定」を値として入れない。
- `location` は施設名と住所で書き、区画(「6号館D」「◯◯公園内」)まで書かない。区画まで書くと会場の頁が割れる(`venue_key_split`)。
  会場名が無く住所しか出さない主催には `venue` を作らない。`venue` の先頭に「会場：」のようなラベルを残さない。
- 会場の掲載が3件目になったら、同じ回で `_VENUE_ROMAJI_RAW` と `_VENUE_REDIRECTS_RAW` を足す。2件まではハッシュの URL のまま(`sitelib.VENUE_ROMAJI_MIN_EVENTS`)。
  足した直後は `venue_redirect_broken` が daily の再生成まで1件出る。
- タグの頁も3件で index 対象になる。そのとき `sitelib.TAG_ROMAJI` にローマ字を足し、旧 slug を `TAG_SLUG_REDIRECTS` に残す(`tag_slug_romaji_candidates`)。
- `access` の出口名は、裏取りできなければ落として駅名だけ残す。
- `url` と `sourceUrl` はその回の告知頁にする。施設のトップ頁や一覧の頁にすると、daily の日付照合と enrich が別の回の日付や時刻を書く。
  1頁に複数の回が並ぶ頁なら `autoDateUpdate: false` を入れる(`shared_source_page_multi_date`)。
- `organizerIg` は handle だけを書く。@、URL、空白は入れない(`organizer_ig_format`)。
  **載せるときに主催の IG まで調べて入れる。**分からないと中止の告知を拾えない。無いと確かめた回は `organizerIgNone: true`(`organizer_ig_unknown`)。
  共催で施設が主催欄に並ぶ回は施設の IG を入れる。
  終わった回も同じシリーズの回と同じ handle を入れる。主催の頁は organizerIg で束ねる(`series_organizer_ig_missing`)。
- 告知か説明文に時刻や入場料があれば、載せるときに time と admission を入れる。空のまま入れると `time_vs_description` と `admission_in_desc_only` が鳴る。
- 説明文は50字以上(`sitelib.DESC_MIN_CHARS`)。字数を埋めるために日時、会場、入場料を書き足さない。スペック表に出ている。
  足すのは出店数、扱う植物のジャンル、企画。「次回開催」の年は書かない。所在地の語は location の住所から写し、会期は日付欄と揃える。
- `merge-new-events.py` が新規の status、eventStatus、addedDate、updatedAt を埋める。既存の回を直したら `updatedAt` を今日にする(`updated_at_not_bumped`)。
  updatedAt が14日以内の回は enrich が説明文を上書きしない。
- 日程が変わった回は slug を変えない。`eventStatus` を `rescheduled`、`previousStartDate` に当初の開始日を書く。
  書き忘れると `slug_date_mismatch` と `desc_date_mismatch` が鳴る。
- `instagramPostId` は build-all の `sync-instagram-ids.py` が imageSource、無ければ出典の投稿から埋める(開催の1年以上前の投稿は写さない)。手で書かなくてよい。
- アイキャッチを出典と別の投稿から採ったら、`instagramUrl` と `instagramPostId` も同じ投稿に揃えるか消す。
  前の回の投稿を入れない。投稿IDは投稿日時を持つ(`instagram_post_predates_edition`)。
- 画像を外したら `scripts/image-rejected.json` の `items` に記録する。消すだけだと翌週 enrich が書き戻す。
  確かめて正しかった別ホストの画像は同じファイルの `accepted` に入れる(`image_host_unrelated`)。

## 3.8 中止と日程変更の見張り

- 中止は条件を満たせば自動で反映される(`auto_cancel_ok`)。主催がその回の日付つきで中止を言い切り、延期などの語が無く、掲載日以降で開催日以前の投稿のとき。
  日次メールの「主催の告知で中止にした回（自動）」に出る。誤りなら eventStatus を戻し、`scripts/cancel-reviewed.json` に記録する。
- `cancel_suspects` は公式ページが変わったことで鳴る。変化は中止の証拠ではない。開催日が残り中止の語が無い変化のうち、本文が増えたもの、本文だけが20字か2%以内で減ったもの、本文が10%以内で減って画像の枚数も減ったもの(新着欄の押し出し)は `check-cancelled.py` の `body_change_benign` が数えない。
  url と sourceUrl を開いて、会期の表記、本文の中止や延期の告知、メインビジュアルの画像を見る。
  判断は `cancel-reviewed.json`(slug、checkedOn、verdict、note)に書く。書かないと毎日同じものが並び、本物の変化が埋もれる。
- 中止の語は、どの回のものかを前後の文で確かめる。過去の回の「中止のお知らせ」、同じ頁の別企画の雨天延期、出展者1組の取り止め、
  施設の「利用中止」、天候の条件文(「場合」「際」「とき」が付く)は、その回の中止ではない。
- 同じ型の誤検知が2回出たら、記録で黙らせず `check-cancelled.py` の規則を直す。同じ回を3回「開催予定のまま」と記録しそうなら、記録ではなく規則を直す。
  会期の最終日に3回目を記録しない。
- 主催の日程変更は新しい回ではない。`organizer_unlisted_dates` や `organizer_post_span_differs` に出たら、既存の回の date、dateDisplay、説明文、出典を直して `rescheduled` にする(§3.5)。
  アイキャッチが元の会期を書いたフライヤーなら外し、`apply-eyecatch.py --reject-post` で記録する。url も延期日の告知に替えると enrich が古い画像を書き戻さない。
- 主催が会期を後から動かすことがある。最新の投稿と食い違えば `organizer_post_span_differs` に出る。
- 会場と個人が共催する回は、中止の告知が個人の側にしか出ないことがある。会場を `organizerIg` に入れたら、共催者の handle を `watch-seeds.json` に足す。
- personal の主催の当日中止は、API の信号にも自動中止にも出ない。`scan-organizer-posts.py` の末尾に出る「開催が前日〜2日後で主催を API で読めない回」は、主催のプロフィールを開いて中止・時短を見る。

## 3.10 CI と自動処理の癖

- daily の日付照合(`check_date_updates.py`)は出典を毎日読んで date を書き換える。
  enrich(sync-events と週次)は出典の頁から time、admission、説明文、画像を採る。
  出典が一覧や施設の頁だと、どちらも別の回の値を書く。一般名だけの回は、enrich が別のイベントの値を入れやすい。
  載せた後は sync-events のログ(`WRITE-BACK`、`Found:`)と自分の回の値を確かめる。
- 手で直した値をその夜の CI が戻すことがある。戻されたら、値を書く側のコードを直す。
- 週次エンリッチのスケジュール実行は20件しか処理しない。
- `enrich_events.py` は既定では回を消さない。消すのは `--remove` を付けたときだけ。
- CI の push が衝突したら `ci-push.sh` が生成物を作り直し、events.json と auto-fix-log.json は `scripts/merge-events-3way.py` で1件と項目の単位で合わせる。
  巡回の結果(`scripts/ci-snapshot-paths.txt`)は作り直しで捨てない。
  daily のログに出た件数が repo のファイルに無ければ、手元で `coverage-sweep.py --days 45` と `check-cancelled.py` を回して押す。
- GitHub の schedule は時刻を当てにできない。朝の流れは合図の push で進め、schedule は保険(architecture §2)。
