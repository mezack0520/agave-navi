# event-monitor 2026-12-27

- data-integrity-check: events 1048、errors 0、warnings 0
- audit: urgent 0件。coverage_gaps 4件、organizer_unlisted_dates 3件、eyecatch_candidates_pending 5件、rejected_revisit_stale 1件は 0 になった
- 大辻屋さん 出張販売会(12/27 園芸屋たなか): 主催が DhZqlnkxReD で、雪により中止の可能性が高いと告知し、最終判断を当日7時頃に投稿するとしている。説明文の先頭に書き、url をその投稿に替えた。その後 DhbbK-YT9uA で予定どおりの決行が告知され、8:30 に説明文と url を直した
- 新しい不整合の類型: 開催直前の「中止の可能性」の予告は、言い切りでないため中止の見張りに入らなかった。監査 organizer_cancel_tentative を足した。直す前のデータで1件、直した後で0件、全主催の4,526投稿で当たったのはこの1件だけ
- 開催直前で主催を API で読めない回: @homwaka_pappa、@seedling_laboratory、@youme_ta29_youme に中止・時短の告知なし。organizerIg の無い IIMONO REVOLUTION と矢吹町の多肉植物展は確かめていない
- site-health-check: 対象日でない(前回 12-21)
- pending-judgments: 0件
- 日次メール: 合図を push し、送信を確認(lastMailedOn 2026-12-27)
- clone は release の push を確かめてから削除
