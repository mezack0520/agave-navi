#!/usr/bin/env bash
# build-all.sh — 全静的ファイルの再生成チェーン(単一情報源)。
# 各workflowはこのスクリプトを呼ぶ。順序に意味がある:
#   detail/guides → static/index系 → landing(noindex manifest出力) → sitemap(manifest参照)
set -euo pipefail
cd "$(dirname "$0")/.."

# status を JST 基準で確定させてから生成する。UTCのまま生成すると
# 終了翌日の丸一日、ランディング頁とフィードに終了済みが開催予定として載る。
# events.json の差分を更新履歴に積む。**生成より前に置く。**
# 直前のコミットとの差を見るので、auto-status-jst が status を書き換える前に
# 走らせないと、upcoming→past の書き換えが差分に混ざる余地ができる。
# (混ざらないよう track-updates 側でも status は無視しているが、順序でも守る)
python3 scripts/track-updates.py || echo "::warning::track-updates.py が失敗しました"

python3 scripts/auto-status-jst.py

# 配信用の style.css を style.src.css から作る(コメントを落とすだけ。2026-11-09)。
# 直すのは style.src.css。style.css を直接直すと次のビルドで消える
python3 scripts/build-css.py

# 開催バッジの日付境界テスト。0時直後・早朝・深夜を4タイムゾーンで検証する。
# 2026-08-29 に todayJST() の時差計算が誤っていて、JSTの閲覧者に
# 0:00〜9:00 のあいだ「本日開催」が「明日開催」と出ていた。
# 生成物を見ても分からない類の不具合なので、生成前に落とす。
if command -v node >/dev/null 2>&1; then
  node scripts/test-date-boundary.js
else
  echo "::warning::node が無いため test-date-boundary.js をスキップしました"
fi

# 時間軸の規則が Python と JS でずれていないか。
# status-auto.js は sitelib の event_phase / list_sort_key を書き直した
# 別実装で、上の日付境界テストは JS 側だけを見る。**両者のずれは
# どちらのテストも見ていなかった。**生成前に落とす。
python3 scripts/test-time-parity.py

# 今週末・来週末の範囲(土日+続く祝日)。トップの日程チップ、/this-weekend/、
# 日次メール、Instagram の週末投稿が sitelib.weekend_blocks を共有する。生成前に落とす
python3 scripts/test-weekend.py

# imageSource に残った Instagram 投稿IDを instagramPostId に写す。
# **生成より前。** 写さないと詳細頁の埋め込みが出ず、
# audit.instagram_embed_missing は「IGの値がある回」しか見ないので、
# 写していない回は監視下にすら入らない(2026-09-20 時点で95件あった)。
python3 scripts/sync-instagram-ids.py

python3 scripts/extract-vendors.py || echo "::warning::extract-vendors.py が失敗しました"

# 一覧の札に出す小さい画像。頁を書く前に作る(作れなければ元の画像のまま出る)
python3 scripts/build-thumbs.py || echo "::warning::build-thumbs.py が失敗しました"
# LINE・X・Google のおすすめに出る横長の画像。作れなければ告知画像のまま
python3 scripts/build-og.py || echo "::warning::build-og.py が失敗しました"

# 会場の場所と最寄り駅の台帳。新しい会場だけ外の住所検索で引く。引けなくても頁は作れる
python3 scripts/venue-geo.py || echo "::warning::venue-geo.py が失敗しました"

python3 build-detail-pages.py
python3 scripts/build-guides.py
python3 scripts/build-static-html.py
python3 scripts/sync-index-cards.py
python3 scripts/generate-rss.py
python3 scripts/generate-itemlist-jsonld.py
python3 scripts/generate-landing-pages.py
python3 scripts/generate-ical.py
python3 scripts/generate-csv.py
python3 scripts/generate-watchlist.py
python3 scripts/sync-footers.py
python3 scripts/generate_sitemap.py

# 整合監査(読み取り専用)。除外・欠落・孤児を毎回出力し、黙って落ちるのを防ぐ。
python3 scripts/audit.py || echo "::warning::audit.py が失敗しました"

echo "build-all: done"
