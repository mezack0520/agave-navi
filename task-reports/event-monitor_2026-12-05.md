# event-monitor 2026-12-05

- 監査: urgent 0。CI の結果と手元の再実行で件数差なし(悪化・解消なし)。data-integrity-check: errors 0 / warnings 0。
- 日次メールの残り: NBgardenフェスタのリンク切れは 12/4 に sourceUrl 差し替え済み(dd98716a)。check-results が差し替え前の値で、health の再チェックで消える見込み。
- 修正: nbgarden-festa-shizuoka-2026-12 の updatedAt を 2026-11-29 → 2026-12-04(sourceUrl 差し替えの日)。
- 監査の拡張: `updated_at_not_bumped`(info)。手元の履歴にある直近10件の events.json のコミットのうち人のコミットが既存の回の中身を変えたのに、updatedAt が直した日より前の回を出す。修正前のデータで1件(上記)、修正後0件を確認。プレイブック §3.5 に検査名を追記。
- pending-judgments: 0件。needs_browser の未処理: 0件。
- 日次メールの合図(mail-request.json)を push。
- clone 削除済み。
