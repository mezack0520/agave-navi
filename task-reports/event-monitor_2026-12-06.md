# event-monitor 2026-12-06

- 監査: urgent 0、info 0。CI の結果と手元の再実行で件数差なし(悪化・解消なし)。data-integrity-check: errors 0 / warnings 0(878件)。
- 日次メールの残り: build-health-mail は反映0件・残り0件(send=False)。直す項目なし。
- 修正: collect-plants-2027-04 の admission が空で、説明文にだけ入場料(当日券500円・先行プレミアム入場1,000円)があった。主催の告知 DeRq2TYhsce で裏取りして admission に入れ、updatedAt を今日にした。log-fix fixed。
- 監査の拡張: `admission_in_desc_only`(info)。開催前の回で説明文が入場料(金額か入場無料)を書いているのに admission が空の回を出す。修正前1件、修正後0件。終わった回にも同じ型が24件あるが説明文に出ているので対象外。プレイブック §3.5 の time の行に admission を足した。
- 見た類型(異常なし): 名称・説明文の回数と slug、名称の年月と日付、time/admission の日付と会期、cancelled/rescheduled の付随項目、IG 投稿IDと出典。
- pending-judgments: items 0。needs_browser の未処理 0。11-10 の coverage_gaps skipped 1件(ハッピーグリーンDays ほか)が open のまま。
- 日次メールの合図(mail-request.json)を push。
