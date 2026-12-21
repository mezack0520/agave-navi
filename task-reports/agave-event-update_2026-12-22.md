# agave-event-update 2026-12-22(火)

daily(06:32〜06:42)の完了を待ってから作業した。

## 掲載 8件(new-events.json)
- 多肉狩りフェスタ 第3弾(1/24 近江八幡市): 主催 @kawashimasyubyou DhMJE6ziANb。coverage_gaps から
- LOVE BOTANICALS 〜多肉植物の世界〜(2/13〜14 フラワーパーク江南): 主催 @sorairo_labo DhNxDrZk71y。Google 検索から
- あさみやin多肉祭(2/21 東海村): 会場 @asamiya.hiromi DhKh1evEkMM。coverage_gaps から
- GreenSnapMarche YOKOHAMA 2027(5/1〜2 山下公園): 主催公式の頁。coverage_gaps から
- オキボタの2027年の年間予定(主催 @okibota_2021 DhNeNbKgi7j)から4件: 有楽町マルイ(6/25〜28)、ど真ん中宴 Vol.4(7/10〜11 名古屋)、MAX 2027(9/3〜5)、December 2027(12/3〜5)

## 既存の回の修正
- bota-para-sapporo-2027-04: 主催の日程変更 DhNmP85t3N7 で 4/10〜11 → 4/11 の1日開催(rescheduled)。時刻、入場料、出典、画像を差し替え
- hatake-to-atelier-taniku-marche-utsunomiya-2026-12: 出店者一覧(DgaHbOAySGZ、DhK-m6lE7zJ)が出たので説明文を更新。LEAFLA の呼び名を aliases に追加
- vandaka-plants-christmas-popup-ebisu-2026-12: 告知の見出しの表記を aliases に追加(時刻は 10:00〜20:00 のまま)

## 見送り 1件
- bizarrePark Monthly LOCAL MARKET(鴻巣市、月例): ジャンルを問わないマーケットで内訳は非公開。seriesWide

## コードの修正
- sitelib.event_section: 主催名だけが当たる店の見出しでなく、いちばん長く一致した見出しの節を読む
- sitelib.organizer_post_span_drift: 日程変更の告知の「変更前」の会期を数えない
- sitelib.announced_dated_hours: 月を省いた日は、同じ行の前にある月の日として読む
- 会場 山下公園おまつり広場 が3件になったので、ローマ字の URL と旧 URL の転送を追加

## Step0
- coverage-gaps: errors 0、gaps 3 → 掲載3。truncatedUnresolved 6件(多肉狩りフェスタは掲載、残りは WS・対象外)
- scan-organizer-posts: 115投稿の一覧を読んだ
- LEAFLA 記事番号: 前回の右端 8153。一覧にある 8158〜8178 の6件を読んで照合。右端 8178。残りは寄せ植え教室と総合マーケット
- Google 検索 4本: 中止・延期 1月(該当なし)、アガベ 1〜2月(掲載済みのみ)、多肉 2〜3月(LOVE BOTANICALS)、LOVE BOTANICALS の裏取り
- search-demand: 東海オキボタの次の回は年間予定に無く、記録のみ
- 保留: 矢吹町 KOKOTTO 多肉植物展(12/27〜)は町の公式サイトのイベント一覧に告知が見つからず、保留のまま
- watch-sources 巡回: 日曜のみ

## 追記(sync-events の後)
- okibota-with-hachikurasai-okayama-2027-02: 主催の年間予定で開場時間と入場料を記入
- 終わった回の organizerIg を補完: greensnap-marche-yokohama-2026、同 autumn、okibota-max-2026-sunshine
