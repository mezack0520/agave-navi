#!/usr/bin/env python3
"""
SEOランディングページ一括生成
- /tag/<slug>/        - タグ別アーカイブ
- /pref/<romaji>/     - 都道府県別アーカイブ
- /region/<slug>/     - 地域別アーカイブ
- /archive/YYYY-MM/   - 月別アーカイブ
- /archive/YYYY/      - 年別アーカイブ
- /today/             - 今日・明日のイベント
- /this-weekend/      - 今週末のイベント
- /this-month/        - 今月のイベント
- /venue/<slug>/      - 会場別(2件以上)
- /season/<slug>/     - 福袋・初売り、ゴールデンウィークなど季節の一覧

題名は 地域・種類 + 植物イベント + 年 + 扱う植物 の順に組む(2026-12-30。根拠は sitelib の
「検索結果に出る題名・説明・robots」)。日ごとに中身が変わる頁(今日・週末・今月)は、
題名と説明に日付を書かない。検索結果に残った古い日付が、終わった頁に見えるため。
"""
import os, re, json
from datetime import datetime, timedelta
from collections import Counter, defaultdict

import recruitlib
import sitelib
from sitelib import (
    JST, DOMAIN, html_escape, pref_slug, region_slug, tag_slug, venue_slug,
    PREF_ROMAJI, REGION_ROMAJI, TAG_ROMAJI, VENUE_ROMAJI, VAGUE_VENUES, safe_slug,
    is_upcoming, is_ongoing, list_sort_key, split_ongoing,
    is_vague_venue, venue_key, venue_display, VENUE_SLUG_REDIRECTS,
    event_card_html, event_grid_html, section_heading_html, past_range_label,
    event_span, LONG_RUN_DAYS, CARDS_PER_PAGE, PAST_CARDS_INIT,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVENTS_JSON = os.path.join(REPO_ROOT, 'events.json')

# <head> の冒頭は sitelib.head_open が唯一の持ち主。ここは続きだけ持つ
HEAD = sitelib.head_open('website') + '''  <script type="application/ld+json">
  {{"@context":"https://schema.org","@type":"CollectionPage","name":"{title_ld}","description":"{description_ld}","url":"{canonical}","isPartOf":{{"@type":"WebSite","name":"アガベイベントナビ","url":"https://agave-navi.com/"}}}}
  </script>
{breadcrumb_jsonld}
  <script src="{root}list-ui.js?v=''' + sitelib.JS_VERSION + '''"></script>
</head>'''

def head_tag(**kw):
    """<head>。題名と説明は HTML 用に直した形で来るので、構造化データには元の文字で渡す"""
    return HEAD.format(title_ld=sitelib.json_text(kw['title']), description_ld=sitelib.json_text(kw['description']), **kw)


HEADER = sitelib.site_header()
FOOTER = sitelib.site_footer()

# --- ページ固有の解説文 (boilerplate化を避けるため種別ごとに手書き) ---
TAG_INTROS = {
    '即売会': '生産者・専門店が会場に集まり、その場で植物を購入できる形式です。一点物の選抜株に出会えるのが最大の魅力で、人気イベントでは開場前から整理券や行列が発生します。',
    'マルシェ': '飲食・雑貨と併催されるカジュアルな植物イベントです。専門イベントより敷居が低く、入門向けの小苗から愛好家向けの株まで価格帯が広いのが特徴です。',
    '大型': '出店者数・来場者数とも最大級のイベントです。広域から生産者が集まるため品揃えの幅が広く、複数日会期や数万人規模の来場となる回もあります。',
    '展示会': '愛好家・団体による銘品株の展示が中心のイベントです。即売が併設される場合もありますが、観賞と情報交換が主目的になります。',
    'アガベ': 'ロゼット状の葉と鋸歯(きょし)が魅力のリュウゼツラン属。チタノタ/オテロイ系を中心に近年人気が高く、専門イベントも開催されています。',
    '塊根植物': 'パキポディウムやアデニウムなど、肥大した幹・根を楽しむ植物群(コーデックス)。実生株から現地球まで流通形態が幅広いジャンルです。',
    '多肉植物': 'エケベリアやハオルチアをはじめ、水分を蓄える厚い葉・茎を持つ植物の総称です。初心者でも始めやすく、イベントでも最も裾野の広いジャンルです。',
    '珍奇植物': 'ビザールプランツとも呼ばれる、姿かたちの個性的な植物群の総称です。塊根植物・アガベ・蟻植物・食虫植物など幅広いジャンルを横断します。',
    'サボテン': 'トゲ座(刺座)を持つサボテン科の植物。多肉植物と並んで歴史の長い愛好分野で、専門業者による即売・展示の伝統があります。',
    'ブロメリア': 'パイナップル科の植物群。チランジア(エアプランツ)やネオレゲリアなどを含み、専門イベントが定期開催されています。',
    'ビカクシダ': 'コウモリラン(プラティセリウム)とも呼ばれる着生シダ。板付け・苔玉などの仕立てで人気があり、専門の即売イベントも生まれています。',
    'アロイド': 'サトイモ科(モンステラ・フィロデンドロン・アンスリウム等)の植物群。斑入り品種を中心に近年注目度が高いジャンルです。',
    '着生植物': '土に根を張らず樹木や岩に着生して育つ植物の総称。チランジア・ビカクシダ・着生ランなどが含まれます。',
}

# 開催の形ごとの頁。/tag/ の同じ種類と中身が同じなので、タグの側の canonical をここへ向ける。
# (ファイル名, タグ, 見出し, 題名の頭)
CATEGORY_PAGES = [
    ('sokubai.html', '即売会', '植物の即売会', '植物の即売会'),
    ('marche.html', 'マルシェ', '植物マルシェ', '植物マルシェ・多肉マルシェ'),
    ('exhibition.html', '展示会', '植物の展示会', '植物の展示会'),
    ('large.html', '大型', '大型の植物イベント・フェス', '植物フェス・大型の植物イベント'),
]
CATEGORY_OF_TAG = {tag: fname for fname, tag, _h, _t in CATEGORY_PAGES}

REGION_DESCS = {
    '関東': '東京・神奈川・埼玉・千葉を中心に、全国で最も植物イベントの開催数が多いエリアです。都市型の大型即売会から神社・公園でのマルシェまで形式も多彩で、週末に複数イベントが重なることも珍しくありません。',
    '関西': '大阪市内の大型会場を中心に、京都・兵庫・奈良・和歌山の地域マルシェまで層の厚いエリアです。関東と並ぶ二大開催地域で、大型フェスの定期開催も定着しています。',
    '東海': '名古屋を中心に、愛知・岐阜・三重・静岡で定期イベントが定着しているエリアです。園芸生産の盛んな地域でもあり、生産者の直接出店が多いのが特徴です。',
    '九州': '福岡を中心に、熊本・大分・鹿児島など各県でイベントが開催されています。温暖な気候を背景に屋外マルシェ型の開催が多いエリアです。',
    '北海道': '札幌近郊を中心に、雪解け後の春〜秋に開催が集中するエリアです。本州よりイベント数は少なめですが、その分1回ごとの注目度が高い傾向があります。',
    '東北': '仙台を中心に、春から秋にかけての開催が中心のエリアです。',
    '北陸': '金沢・富山・福井などで、春と秋を中心にイベントが開催されるエリアです。',
    '中国': '広島・岡山を中心としたエリアです。関西圏からの出店者の参加も多く見られます。',
    '四国': '愛媛・香川・高知・徳島の地域密着型マルシェが中心のエリアです。',
}

# パンくずは sitelib が唯一の組み立て。詳細・地域・県・タグ・ガイドで
# 別々に組んでいたため、文字の大きさが 0.66〜0.75rem に散り、
# 根っこの呼び名も「ホーム」と「全国」で割れていた(2026-09-08 指摘)。
def bc_jsonld(items):
    return sitelib.crumb_jsonld(items)


def bc_html(items):
    return sitelib.breadcrumb_html(items)


# イベントカードは sitelib.event_card_html が単一情報源。
# ここに独自実装(landing-card)を持っていたため、106ページで画像・ステータス
# バッジ・行きたいが出ず、status-auto.js も効かなかった(2026-08-20に統合)。
# .landing-card は /tag/ /pref/ /region/ の索引ページのリンクタイル専用に残す。

def redirect_page(dest, label, root='../../'):
    """旧URL用の中継頁。noindex + canonical で宛先に寄せる。

    JSを切っている閲覧者とクローラのために本文にもリンクを置く。
    """
    esc = html_escape(label)
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <meta name="robots" content="noindex,follow">
  <meta http-equiv="refresh" content="0;url={dest}">
  <link rel="canonical" href="{DOMAIN}{dest}">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>移転しました | アガベイベントナビ</title>
  <link rel="stylesheet" href="{root}style.css?v={sitelib.CSS_VERSION}">
</head>
<body>
{HEADER}
  <main>
  <section class="landing-hero">
    <h1>ページは移転しました</h1>
    <p class="lead">このURLは <a href="{dest}">{esc}</a> に移動しました。
    自動で転送されない場合はリンクから移動してください。</p>
  </section>
  </main>
{FOOTER}
</body>
</html>
"""


def load_more_wrap(wrap_id, fn, show):
    style = '' if show else ' style="display:none"'
    return (f'<div class="load-more-wrap" id="{wrap_id}"{style}>'
            f'<button class="load-more-btn" onclick="{fn}()"><span>もっと見る</span>'
            f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round">'
            f'<polyline points="6 9 12 15 18 9"></polyline></svg></button></div>')


def event_sections(evs, today_str):
    """開催中 / これから開催 / 終了 の3節。空の節は見出しごと出さない。

    idは index.html と同じ。list-ui.js の「もっと見る」と
    status-auto.js のステータス付与・振り分けがそのまま効く。
    終了は打ち切らない。ランディングは地域の開催実績も情報なので、
    トップの PAST_KEEP_DAYS(過去14日)は適用しない。
    その意思は past グリッドに data-past-keep-days を付けないことで示す。
    """
    up = [e for e in evs if is_upcoming(e, today_str)]
    past = [e for e in evs if not is_upcoming(e, today_str)]
    # 開催中の回も本体の一覧に混ぜる(2026-09-18)。専用の節を立てると
    # 該当1件の県で4カラムの行がほぼ空になる。カードの「開催中 〜9/22」
    # バッジで区別でき、list_sort_key が開催中を「今日」の位置に置くので
    # 会期の長さで先頭に居座ることもない。判断は status-auto.js と揃える。
    coming = sorted(up, key=lambda e: list_sort_key(e, today_str))
    past.sort(key=lambda e: (event_span(e)[1] or '', e.get('name') or ''), reverse=True)
    parts = [
        section_heading_html('これから開催' if coming else '', f'{len(coming)}件',
                             'h2', 'upcomingHeading'),
        event_grid_html(coming, 'eventsGrid', eager_first=True, today=today_str),
        load_more_wrap('loadMoreWrap', 'loadMoreEvents', len(coming) > CARDS_PER_PAGE),
        section_heading_html('終了したイベント' if past else '', past_range_label(past),
                             'h3', 'pastEventsHeading'),
        event_grid_html(past, 'pastEventsGrid', extra_class='past-events',
                        today=today_str, compact=True),
        load_more_wrap('pastLoadMoreWrap', 'loadMorePastEvents', len(past) > PAST_CARDS_INIT),
    ]
    return '\n  '.join(parts)

NOINDEX_PATHS = []  # sitemap除外用(リポジトリ相対パス)。main()終了時にmanifest出力。
CANONICALIZED_PATHS = []  # canonicalを他URLに向けた頁。noindexではないがsitemapには載せない。

def render(title, desc, kw, canon, bc, h1, lead, evs, root='../../',
           noindex=False, intro_html='', fallback_evs=None, rel_path=None,
           canonical_of=None, feed_href=None,
           upd_region=None, upd_prefecture=None, aff_tags='', aff_mercari=False,
           crumb_html=None, head_html='', tail_html='', aff_guide=None):
    # head_html: 一覧の前に置く節。tail_html: 一覧の後に続ける節
    # aff_guide: (affiliate-links.json の guides の名前, 枠の見出し)。買う物を探して来る頁で、枠を一覧の前に置く
    # canonical_of: 別URLと内容が完全に重複する頁で、正規URLをそちらに寄せる。
    # noindexにはしない(利用者には見える・リンクも辿らせる)が、
    # 自分自身を指さないcanonicalとsitemap掲載は矛盾するのでsitemapからは外す。
    if canonical_of:
        canon = canonical_of
        if rel_path:
            CANONICALIZED_PATHS.append(rel_path)
    robots_meta = sitelib.robots_meta(noindex)
    if noindex and rel_path:
        NOINDEX_PATHS.append(rel_path)
    head = head_tag(title=title, description=desc, keywords=kw, canonical=canon,
                    root=root, breadcrumb_jsonld=bc_jsonld(bc), robots_meta=robots_meta,
                    adsense_head=sitelib.adsense_head(noindex))
    if feed_href:
        # generate-rss.py が吐くタグ別・地域別フィードへの導線。
        # 貼らないと、生成しているだけでどこからも辿れないファイルになる
        # (2026-08-20まで23本が未参照だった)。
        head = head.replace(
            '<link rel="stylesheet"',
            f'<link rel="alternate" type="application/rss+xml" '
            f'title="{html_escape(h1)}" href="{feed_href}">\n  <link rel="stylesheet"', 1)
    # 構造化データは bc から、表示は渡されたものを使う。地域・県の頁は県のチップを足す
    bch = crumb_html or bc_html(bc)
    today_str = datetime.now(JST).strftime('%Y-%m-%d')
    if evs:
        # 件数は各節の見出しに出るので「該当イベント: N件」の行は持たない。
        # h1・lead・intro・stats で同じことを4回言っていた(2026-08-20)。
        grid = '  ' + event_sections(evs, today_str) + tail_html
    else:
        fb = ''
        if fallback_evs:
            fb = ('\n  <h2 class="section-heading section-heading--sub">'
                  '全国の直近開催予定</h2>\n  '
                  + event_grid_html(fallback_evs, 'eventsGrid',
                                    eager_first=True, today=today_str))
        grid = ('  <div class="landing-empty">現在このページに該当するイベント情報はありません。'
                '<a href="/">ホーム</a>から最新の一覧を確認できます。</div>' + fb)
    intro = f'\n  <section class="landing-intro">{intro_html}</section>' if intro_html else ''
    # 更新のお知らせ。**そのページの範囲に絞ったものだけ**を出す。
    # 東海のページには愛知と三重の更新が出て、熊本の更新は出ない。
    # 関係ない更新が並ぶと読む理由が無くなる(2026-09-08 指摘)。
    # RSSは全国のフィードしか無いので、絞ったページには導線を出さない。
    upd = ''
    if not noindex and (upd_region or upd_prefecture):
        upd = sitelib.updates_section_html(
            sitelib.load_updates(), region=upd_region,
            prefecture=upd_prefecture, show_feed=False, root=root)
        if upd:
            upd = '\n  ' + upd
    aff, aff_js = aff_block(root, noindex=noindex, tags=aff_tags, mercari=aff_mercari, guide=aff_guide)
    listing = head_html + (f'{aff}\n{grid}' if aff_guide else f'\n{grid}{aff}')
    body = (f'<body>\n{HEADER}\n{bch}\n  <main>\n  <section class="landing-hero"><h1>{h1}</h1>'
            f'<p class="lead">{lead}</p></section>{intro}{listing}\n  </main>\n{upd}\n{FOOTER}\n'
            f'{aff_js}  <script src="{root}status-auto.js?v={sitelib.JS_VERSION}"></script>\n'
            f'</body>\n</html>\n')
    return head + '\n' + body

def aff_block(root, noindex=False, tags='', mercari=False, guide=None):
    """アフィリエイト枠。noindexの薄いページには出さない(薄頁×広告を避ける)。
    mercari: メルカリで株を見る1行を出す頁(タグ頁だけ。2026-10-20 目崎指定)。
    どの検索を出すかは affiliate.js が data-tags と affiliate-links.json で決める"""
    if noindex:
        return '', ''
    attr = ((f' data-guide="{guide[0]}" data-heading="{html_escape(guide[1])}"' if guide else '')
            + (f' data-tags="{tags}"' if tags else '') + (' data-mercari' if mercari else ''))
    return (f'\n  <section class="affiliate-section"{attr}></section>',
            f'  <script src="{root}affiliate.js?v={sitelib.JS_VERSION}"></script>\n')

GENERATED_PAGES = set()

def write_page(path, html):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path,'w',encoding='utf-8') as f: f.write(html)
    GENERATED_PAGES.add(os.path.abspath(path))

# このスクリプトが所有するディレクトリ。ここ配下の index.html は毎回生成される前提。
OWNED_DIRS = ['tag', 'pref', 'region', 'archive', 'venue', 'organizer', 'shop', 'recruit', 'category', 'season',
              'today', 'this-weekend', 'this-month', 'new']


def cleanup_orphans():
    """今回生成されなかった配下ページを削除する。
    対象が減った(該当イベントが0件になった等)ときに空ページが残り、
    sitemapに載り続けるのを防ぐ。安全弁として、生成数が極端に少ない場合は何もしない。"""
    if len(GENERATED_PAGES) < 20:
        print('  cleanup: 生成数が少ないためスキップ(異常終了の可能性)')
        return []
    removed = []
    for d in OWNED_DIRS:
        root = os.path.join(REPO_ROOT, d)
        if not os.path.isdir(root):
            continue
        for cur, _dirs, files in os.walk(root):
            for fn in files:
                if not fn.endswith('.html'):
                    continue
                fp = os.path.abspath(os.path.join(cur, fn))
                if fp in GENERATED_PAGES:
                    continue
                os.remove(fp)
                removed.append(os.path.relpath(fp, REPO_ROOT))
        # 空になったディレクトリを畳む
        for cur, dirs, files in os.walk(root, topdown=False):
            if cur != root and not os.listdir(cur):
                os.rmdir(cur)
    return sorted(removed)


def listed(evs, today_str):
    """一覧に出す順に並べる。開催中の長期開催を先頭、以降は sitelib の並び順。"""
    ongoing, rest = split_ongoing(evs, today_str)
    return ongoing + rest


def upcoming_then_past(evs):
    """開催予定(開催中を含む) → 終了 の順。判定と並びは sitelib が単一情報源。

    date >= today で切っていたため、開催中の長期イベントが終了側に落ちていた
    (2026-08-20)。開催予定/終了の別は必ず dateEnd で判定する。
    """
    today=datetime.now(JST).strftime('%Y-%m-%d')
    ongoing, rest = split_ongoing([e for e in evs if is_upcoming(e, today)], today)
    past=sorted([e for e in evs if not is_upcoming(e, today)],
                key=lambda e:e.get('date',''), reverse=True)
    return ongoing + rest + past

def index_page(out_path, title, desc, kw, canon, h1, lead, items, crumb, root='../'):
    """items: list of (name, url, count)。crumb はパンくずに出すこの頁の名前"""
    cards = ''.join(f'<article class="landing-card"><a href="{u}"><h2 class="lc-name">{n}</h2><div class="lc-meta">{c}件</div></a></article>' for n,u,c in items)  # 索引のリンクタイル(イベントカードではない)
    grid = f'  <div class="landing-grid">\n{cards}\n  </div>'
    bc = [sitelib.CRUMB_ROOT, (crumb, None)]
    head = head_tag(title=title, description=desc, keywords=kw, canonical=canon, root=root, breadcrumb_jsonld=bc_jsonld(bc), robots_meta=sitelib.robots_meta(),
                       adsense_head=sitelib.adsense_head(False))
    bch = bc_html(bc)
    aff, aff_js = aff_block(root)
    body = (f'<body>\n{HEADER}\n{bch}\n  <main>\n  <section class="landing-hero"><h1>{h1}</h1>'
            f'<p class="lead">{lead}</p></section>\n{grid}{aff}\n  </main>\n{FOOTER}\n'
            f'{aff_js}</body>\n</html>\n')
    write_page(out_path, head + '\n' + body)

THIN_THRESHOLD = sitelib.LANDING_INDEX_MIN  # 掲載イベントがこの件数未満のタグ/都道府県ページはnoindex

def shop_index(path, shops, today_str):
    """お店から探す。次の出店が決まっている店、続けてほかの店。どちらも出店の多い順。shops: [(店名, handle, url, 回, 同じ名前の店があるか)]"""
    soon, rest = [], []
    for name, h, url, evs, twin in shops:
        up = sorted((e for e in evs if is_upcoming(e, today_str)), key=lambda e: list_sort_key(e, today_str))
        n = f'<span class="shop-n">{len(evs)}回{" @" + h if twin else ""}</span>'
        find = html_escape(f'{name} {h}'.lower())
        if up:
            e = up[0]
            nxt = (f'<span class="shop-next">{sitelib.span_md(*event_span(e), dow=True)} '
                   f'{html_escape(e.get("prefecture") or e.get("region") or "")} {html_escape(e.get("name") or "")}</span>')
            soon.append((-len(evs), name.lower(), f'<li data-q="{find}"><a href="{url}"><b>{html_escape(name)}</b>{n}{nxt}</a></li>'))
        else:
            rest.append((-len(evs), name.lower(), f'<li data-q="{find}"><a href="{url}"><b>{html_escape(name)}</b>{n}</a></li>'))
    soon.sort()
    rest.sort()
    title = 'お店から探す｜植物イベントの出店予定とこれまでの出店'
    desc = (f'アガベ・多肉植物・塊根植物の店{len(shops)}店の、次の出店イベントとこれまでの出店を探せます。'
            f'次の出店が決まっている店は{len(soon)}店。主催者の告知から毎朝更新しています。')
    canon, bc = f'{DOMAIN}/shop/', [sitelib.CRUMB_ROOT, ('お店から探す', None)]
    head = head_tag(title=title, description=desc, keywords='植物,ショップ,出店,イベント,アガベ,多肉植物', canonical=canon, root='../',
                       breadcrumb_jsonld=bc_jsonld(bc), robots_meta=sitelib.robots_meta(), adsense_head=sitelib.adsense_head(False))
    aff, aff_js = aff_block('../')
    parts = [f'{section_heading_html("次の出店が決まっている店", f"{len(soon)}店")}\n  <ul class="shop-list shop-list--next">{"".join(x[2] for x in soon)}</ul>' if soon else '',
             f'{section_heading_html("ほかの店", f"{len(rest)}店")}\n  <ul class="shop-list">{"".join(x[2] for x in rest)}</ul>' if rest else '']
    write_page(path, head + '\n' + (
        f'<body>\n{HEADER}\n{bc_html(bc)}\n  <main>\n  <section class="landing-hero"><h1>お店から探す</h1>'
        f'<p class="lead">植物イベントに2回以上出ている{len(shops)}店の、次の出店とこれまでの出店。主催者の告知から毎朝更新しています。</p></section>\n'
        '  <div class="shop-find"><input type="search" id="shopFind" placeholder="店の名前" aria-label="店の名前で絞り込む" autocomplete="off">'
        '<p id="shopNone" hidden>見つかりませんでした。</p></div>\n  '
        + '\n  '.join(p for p in parts if p) + f'{aff}\n  </main>\n{FOOTER}\n{aff_js}'
        '  <script>(function(){var q=document.getElementById("shopFind"),li=[].slice.call(document.querySelectorAll(".shop-list li")),'
        'none=document.getElementById("shopNone");q.addEventListener("input",function(){var k=q.value.normalize("NFKC").toLowerCase().trim(),n=0;'
        'li.forEach(function(x){var hit=!k||x.getAttribute("data-q").indexOf(k)>=0;x.hidden=!hit;if(hit)n++;});none.hidden=n>0;});})();</script>\n'
        '</body>\n</html>\n'))


def recruit_page(path, events, today_str):
    """出店者を募集している回の一覧(/recruit/)。締切のある募集を先に、締切の近い順。募集の中身は events.json の recruit"""
    evs = [e for e in events if recruitlib.recruit_of(e, today_str)]
    dated = sorted((e for e in evs if e['recruit'].get('due')), key=lambda e: (e['recruit']['due'], e['date']))
    rest = sorted((e for e in evs if not e['recruit'].get('due')), key=lambda e: (e['recruit'].get('early') or '9', e['date']))
    soon = (datetime.strptime(today_str, '%Y-%m-%d') + timedelta(days=7)).strftime('%Y-%m-%d')

    def item(e):
        r = e['recruit']
        by = r.get('due') or (r.get('early') if (r.get('early') or '') >= today_str else '')
        mark = (f'<b>{int(by[5:7])}/{int(by[8:])}</b><small>{"締切" if r.get("due") else "早割まで"}</small>' if by else '<b>受付中</b>')
        cond = '。'.join(x for x in (f'出店料 {r["fee"]}' if r.get('fee') else '', r.get('who') or '') if x)
        venue = '' if sitelib.is_vague_venue(sitelib.split_venue(e)[0]) else ' ' + html_escape(sitelib.place_name(e))
        return (f'<li{" class=is-near" if r.get("due") and r["due"] <= soon else ""}><div class="rc-due">{mark}</div><div>'
                f'<a class="rc-name" href="/events/{e["slug"]}.html">{html_escape(e["name"])}</a>'
                f'<p class="rc-when">{sitelib.span_md(*event_span(e), dow=True)} {html_escape(e.get("prefecture") or "")}{venue}</p>'
                + (f'<p class="rc-cond">{html_escape(cond)}</p>' if cond else '')
                + f'<p class="rc-post">{sitelib.ext_link(r["url"], "主催の募集を見る")}</p></div></li>')

    year = sitelib.year_label(evs, today_str)
    title = f'出店者募集中の植物イベント {year}｜{PLANTS}の即売会とマルシェ'
    desc = (f'出店者を募集している{PLANTS}の即売会とマルシェ{len(evs)}件。締切、出店料、募集しているもの、申込先をまとめています。'
            '主催者の告知を毎朝確かめています。')
    canon, bc = f'{DOMAIN}/recruit/', [sitelib.CRUMB_ROOT, ('出店者募集', None)]
    if not evs:
        NOINDEX_PATHS.append('recruit/index.html')
    head = head_tag(title=title, description=desc, keywords='出店者募集,植物イベント,マルシェ,即売会,アガベ,多肉植物', canonical=canon, root='../',
                    breadcrumb_jsonld=bc_jsonld(bc), robots_meta=sitelib.robots_meta(not evs), adsense_head=sitelib.adsense_head(not evs))
    parts = ''.join(f'  {section_heading_html(name, f"{len(xs)}件")}\n  <ul class="rc-list">{"".join(map(item, xs))}</ul>\n'
                    for name, xs in (('締切のある募集', dated), ('受付中の募集', rest)) if xs)
    lead = (f'{PLANTS}の即売会とマルシェのうち、出店者を募集している{len(evs)}件。申込は主催者へ。' if evs
            else 'いま募集中のイベントはありません。')
    write_page(path, head + '\n' + (
        f'<body>\n{HEADER}\n{bc_html(bc)}\n  <main class="rc">\n  <section class="landing-hero"><h1>出店者募集中のイベント</h1>'
        f'<p class="lead">{lead}</p></section>\n{parts}'
        '  <p class="rc-note">募集の状況は主催者の投稿で確かめてください。募集を載せたい主催者の方は'
        '<a href="/contact.html">お問い合わせ</a>からお知らせください。掲載は無料です。</p>\n'
        f'  </main>\n{FOOTER}\n</body>\n</html>\n'))
    return len(evs)


def sponsor_numbers():
    """広告の案内に出す、見ている人の数 [(名前, 数, 期間)]。GA4(traffic.json)と Search Console(search-demand.json)から
    毎週入れ替わる。どちらも読めなければその行を出さない"""
    def read(name):
        try:
            with open(os.path.join(REPO_ROOT, name), encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def about(n):
        return f'約{round(n, -2):,}回' if n >= 1000 else f'{n:,}回'
    rows, m, d = [], read('traffic.json').get('month'), read('search-demand.json')
    if m:
        when = f"{int(m['month'][:4])}年{int(m['month'][5:])}月"
        rows += [('1か月の表示', about(m['views']), when), ('1か月の訪問', about(m['visits']), when)]
    if d.get('pageTypes') and d.get('range'):
        a, b = d['range']
        clicks = sum((t.get('last28') or {}).get('clicks') or 0 for t in d['pageTypes'].values())
        rows.append(('Google からの来訪', f'{clicks:,}回', f'{int(a[:4])}年{int(a[5:7])}月{int(a[8:])}日〜'
                     + ('' if a[:7] == b[:7] else f'{int(b[5:7])}月') + f'{int(b[8:])}日'))
    return rows


def sponsor_page(path, events, today_str):
    """広告掲載のご案内(目崎の判断、2026-12-31。料金は載せない)"""
    n_up = sum(1 for e in events if is_upcoming(e, today_str) and not sitelib.is_cancelled(e))
    rows = sponsor_numbers()
    rows.append(('掲載している開催予定', f'{n_up}件', '全国'))
    table = ''.join(f'<tr><th scope="row">{k}</th><td><b>{v}</b></td><td>{n}</td></tr>' for k, v, n in rows)
    bc = [sitelib.CRUMB_HOME, ('広告掲載のご案内', None)]
    head = head_tag(title='広告掲載のご案内',
                    description='アガベイベントナビの広告掲載のご案内。アガベ・多肉植物・塊根植物の即売会へ行く人が見るサイトに、鉢・用土・育成ライトのメーカーや植物を扱うお店の広告を出せます。',
                    keywords='広告掲載,植物,アガベ,多肉植物,園芸', canonical=f'{DOMAIN}/sponsor.html', root='', breadcrumb_jsonld=bc_jsonld(bc),
                    robots_meta=sitelib.robots_meta(), adsense_head=sitelib.adsense_head(False))
    write_page(path, head + '\n' + f'''<body>
{HEADER}
{bc_html(bc)}
  <main class="container">
    <div class="listing-content">
      <h1>広告掲載のご案内</h1>
      <p>鉢・用土・育成ライトなどのメーカーと、植物を扱うお店の広告をお受けしています。{PLANTS}の即売会へ行く方が、日程と会場を確かめに来るサイトです。</p>

      <h2>ご覧いただいている方</h2>
      <table class="sp-table"><tbody>{table}</tbody></table>
      <p>検索では「アガベ イベント」「植物イベント 関東」のように、これから行くイベントを探す言葉で来ていただいています。</p>

      <h2>広告を出せる場所</h2>
      <ul>
        <li><strong>トップと、地域・県の一覧</strong> — イベントの一覧の途中</li>
        <li><strong>イベントのページ</strong> — 日程と会場の下</li>
        <li><strong>植物ガイド</strong> — 耐寒性や発根管理などの記事の中</li>
      </ul>
      <p>画像1枚と短い文、リンク先の形で掲載します。</p>

      <h2>お受けできるもの</h2>
      <p>鉢、用土、肥料、育成ライト、温室などの園芸用品、植物を扱うお店、即売会とマルシェの広告です。植物と関係のない商品はお受けしていません。</p>

      <h2>掲載の決まり</h2>
      <ul>
        <li>広告には「広告」と表示します</li>
        <li>広告の有無で、イベントの掲載や並び順、ガイドの内容を変えることはありません</li>
      </ul>

      <h2>料金とお申し込み</h2>
      <p>料金は場所と期間に合わせてお見積りします。<a href="/contact.html">お問い合わせ</a>の「ご意見・ご要望」から、商品かお店のURLと、ご希望の場所・期間をお送りください。お返事には数日いただくことがあります。</p>
    </div>
  </main>
{FOOTER}
</body>
</html>
''')


# 検索結果の説明文の結び。どの一覧でも同じ約束なので1か所に置く
DESC_TAIL = '会場・開催時間・入場料を主催者の告知で確かめ、毎朝更新しています。'
PLANTS = 'アガベ・多肉植物・塊根植物'


def plan_summary(evs, today_str, months=3):
    """'開催予定は77件(1月32件・2月14件・3月13件)' 予定が無ければ空"""
    n = sum(1 for e in evs if is_upcoming(e, today_str))
    if not n:
        return ''
    by_month = sitelib.month_counts(evs, today_str, months)
    return f'開催予定は{n}件' + (f'({by_month})' if by_month else '')


def next_fact(evs, today_str):
    """きょう開かれている回と、次に始まる回を1〜2文で。

    2026-12-31 まで次に始まる回だけを書いていて、開催の当日に来た人には、きょうの回が無いように読めた。
    何週間も続く展示は、ほかに予定が無いときだけ書く。"""
    ongoing, rest = split_ongoing([e for e in evs if is_upcoming(e, today_str)], today_str)
    rest = [e for e in rest if e.get('date')]
    now = [e for e in rest if is_ongoing(e, today_str)]
    nxt = next((e for e in rest if not is_ongoing(e, today_str)), None)

    def called(e):
        return f"「{html_escape(e.get('name') or '')}」"

    def until(e):
        return f"{called(e)}を{sitelib.span_ja(e.get('dateEnd') or e['date'], year=False)}まで開催中です。"
    if len(now) == 1 and (now[0].get('dateEnd') or now[0]['date']) > today_str:
        head = until(now[0])
    elif now:
        many = f'など{len(now)}件' if len(now) > 1 else ''
        head = f'{sitelib.span_ja(today_str, year=False)}は{called(now[0])}{many}の開催日です。'
    else:
        head = ''
    if nxt:
        return (f"{head}{'次' if head else '直近'}は{sitelib.span_ja(nxt['date'], nxt.get('dateEnd'), year=False)}の"
                f"{called(nxt)}です。")
    if head:
        return head
    cur = next((e for e in ongoing if e.get('date')), None)
    if cur:
        return until(cur)
    prev = prev_fact(evs, today_str)
    return f'次の日程はまだ確認できていません。{prev}。' if prev else ''


def prev_fact(evs, today_str):
    """予定が1件も無い頁で、最後に開かれた回を1文で(句点なし)。予定があれば空。

    「前回はいつどこで」は、次の日程が出ていない催しを検索した人がいちばん知りたいこと。
    それまでは件数しか書いておらず、開いて一覧まで見ないと分からなかった(2026-12-30)。
    """
    if any(is_upcoming(e, today_str) for e in evs):
        return ''
    held = [e for e in evs if e.get('date') and not sitelib.is_cancelled(e)]
    if not held:
        return ''
    e = max(held, key=lambda x: (event_span(x)[1], event_span(x)[0]))
    return (f"前回は{sitelib.span_ja(e['date'], e.get('dateEnd'))}の"
            f"「{html_escape(e.get('name') or '')}」")


def held_tail(evs, today_str, what='開催'):
    """件数の1文。予定が無い頁に「過去の開催とあわせて」と書かない"""
    if any(is_upcoming(e, today_str) for e in evs):
        head = '過去の開催' if what == '開催' else f'これまでの{what}'
        return f'{head}とあわせて{len(evs)}件を掲載しています。'
    return f'これまでの{what}{len(evs)}件を掲載しています。'


def main():
    with open(EVENTS_JSON, encoding='utf-8') as f:
        events = json.load(f)
    sitelib.load_venue_addresses(events)
    today = datetime.now(JST)
    today_str = today.strftime('%Y-%m-%d')
    _up_ongoing, _up_rest = split_ongoing([e for e in events if is_upcoming(e, today_str)], today_str)
    upcoming_all = _up_ongoing + _up_rest
    fallback5 = upcoming_all[:5]
    counters = defaultdict(int)

    # 季節の一覧(2026-12-30)。どの季節をどの年で出すかは sitelib.seasons_now だけが決める
    seasons = sitelib.seasons_now(events, today_str)
    near_links = '、'.join(sitelib.season_link_html(x, today_str) for x in seasons if sitelib.season_is_near(x, today_str))
    for x in seasons:
        c, y = sitelib.SEASONS[x['slug']], x['year']
        evs, hi = x['events'], [e for e in x['highlight'] if is_upcoming(e, today_str)] or x['highlight']
        # 前の年までの回も続けて載せる。毎年開く店は、日程が出る前でも前の年の回から見当がつく
        older = [e for yy in range(int(min(e['date'] for e in events if e.get('date'))[:4]), y)
                 for e in sitelib.season_events(x['slug'], events, yy)]
        s_ja = sitelib.span_ja(x['start'], x['end'], year=False)
        coming = [e for e in evs if is_upcoming(e, today_str)]
        by_area = '・'.join(f'{sitelib.REGION_TITLE.get(r, r)}{n}件' for r, n in
                            Counter(e.get('region') for e in coming or evs if e.get('region')).most_common(4))
        lead = (f'開催予定は{len(coming)}件({by_area})。' if coming else f'{y}年は{len(evs)}件が開かれました({by_area})。')
        desc = f'{c["name"]} {y}。' + ('' if c.get('words') else f'{s_ja}に全国で開かれる即売会、マルシェ、展示会。') + lead
        hi_name = (c['highlight'][0] if coming else c['highlight'][0].replace('出る', '出た')) if hi else ''
        if hi:
            lead += f'{hi_name}は{len(hi)}件です。'
            names = '、'.join(f"{e.get('venue') or e['name']}({e.get('prefecture')})" for e in
                              sorted(hi, key=lambda e: list_sort_key(e, today_str))[:4])
            desc += f'{hi_name}は{names}{"など" if len(hi) > 4 else ""}{len(hi)}件。'
        rail = ('\n  <section class="landing-rail">' + section_heading_html(hi_name, f'{len(hi)}件') + '\n  '
                + sitelib.event_rail_html(sorted(hi, key=lambda e: list_sort_key(e, today_str)), today_str)
                + '</section>') if hi else ''
        write_page(os.path.join(REPO_ROOT, 'season', x['slug'], 'index.html'),
            render(c['title'].format(year=y),
                   html_escape(desc) + DESC_TAIL,
                   c['keywords'], f'{DOMAIN}/season/{x["slug"]}/',
                   [sitelib.CRUMB_ROOT, (c['name'], None)],
                   f'{c["name"]} {y}', lead, upcoming_then_past(evs + [e for e in older if e not in evs]), '../../',
                   intro_html=f'<p>{c.get("intro") or f"{y}年は{s_ja}に開かれるイベントです。"}</p>', head_html=rail,
                   rel_path=f'season/{x["slug"]}/index.html',
                   # 季節の品の枠は、季節が近いあいだだけ。過ぎたら他の一覧と同じ資材の枠
                   aff_guide=c.get('aff') if sitelib.season_is_near(x, today_str) else None))
        counters['season'] += 1

    # Tag pages
    by_tag = defaultdict(list)
    for e in events:
        for t in e.get('tags', []): by_tag[t].append(e)
    for t, evs in by_tag.items():
        sl = tag_slug(t)
        intro = TAG_INTROS.get(t, '')
        facts = next_fact(evs, today_str)
        intro_html = f'<p>{intro}</p>' if intro else ''
        if facts:
            intro_html += f'<p>{facts}</p>'
        plan = plan_summary(evs, today_str)
        write_page(os.path.join(REPO_ROOT, 'tag', sl, 'index.html'),
            render(f'{t}のイベント {sitelib.year_label(evs, today_str)}｜全国の即売会・展示会の日程一覧',
                   f'{t}のイベントを全国から{len(evs)}件掲載。' + (f'{plan}。' if plan else '') + DESC_TAIL,
                   f'{t},アガベ,多肉植物,イベント,即売会', f'{DOMAIN}/tag/{sl}/',
                   [sitelib.CRUMB_ROOT,('タグ別','/tag/'),(t,None)],
                   f'{t}のイベント', (f'{plan}。' if plan else '') + held_tail(evs, today_str),
                   upcoming_then_past(evs), '../../',
                   noindex=(len(evs) < THIN_THRESHOLD), intro_html=intro_html,
                   fallback_evs=fallback5, rel_path=f'tag/{sl}/index.html',
                   # 種類のタグは /category/ と中身が同じ。検索に出すのは /category/ の側
                   canonical_of=(f'{DOMAIN}/category/{CATEGORY_OF_TAG[t]}' if t in CATEGORY_OF_TAG else None),
                   feed_href=f'/feeds/tag-{sl}.xml', aff_tags=t, aff_mercari=True))
        counters['tag']+=1

    # Pref pages
    def pref_crumb(pref, region):
        """県ページのパンくず。全国 > 地域 > 県。

        以前は 全国 > 都道府県別 > 東京 だった。**`/pref/` は索引であって
        階層ではない。**詳細ページが 全国 > 関東 > 東京 > イベント名 と
        出すので、同じ県ページの親が来た経路で2通りになっていた
        (2026-09-10 指摘)。イベントの範囲は 全国 > 地域 > 県 の1本。
        `/pref/` と `/region/` の索引そのものは、その頁自身のパンくずで
        「都道府県別」「地域別」を名乗る。
        """
        r = region or sitelib.pref_to_region(pref)
        items = [sitelib.CRUMB_ROOT]
        if r:
            items.append((r, f'/region/{region_slug(r)}/'))
        items.append((pref, None))
        return items

    by_pref = defaultdict(list)
    for e in events:
        if e.get('prefecture'): by_pref[e['prefecture']].append(e)
    # 県のチップに出す、その地域で頁がある県
    prefs_of = defaultdict(set)
    for p, evs in by_pref.items():
        r = next((e.get('region') for e in evs if e.get('region')), None) or sitelib.pref_to_region(p)
        if r:
            prefs_of[r].add(p)
    for p, evs in by_pref.items():
        sl = pref_slug(p)
        region = next((e.get('region') for e in evs if e.get('region')), None)
        # 前置きは lead と intro の2つに畳む。h1・lead・intro・stats で
        # 同じことを言い直して画面の1/4を使っていた(2026-08-20)。
        full = sitelib.PREF_FULL.get(p, p)
        plan = plan_summary(evs, today_str)
        rg = region or sitelib.pref_to_region(p)
        intro_html = f'<p>{next_fact(evs, today_str)}'
        if rg and rg in REGION_ROMAJI:
            intro_html += (f'近くの県は<a href="/region/{REGION_ROMAJI[rg]}/">'
                           f'{sitelib.REGION_TITLE.get(rg, rg)}の植物イベント</a>で探せます。')
        intro_html += '</p>'
        write_page(os.path.join(REPO_ROOT, 'pref', sl, 'index.html'),
            render(f'{p}の植物イベント {sitelib.year_label(evs, today_str)}｜{PLANTS}の即売会',
                   f'{full}で開かれる植物イベントの日程一覧。{PLANTS}・観葉植物の即売会、マルシェ、展示会。'
                   + (f'{plan}。' if plan else f'{prev_fact(evs, today_str)}。これまでの開催{len(evs)}件を掲載。') + DESC_TAIL,
                   f'{p},{full},植物イベント,アガベ,多肉植物,即売会', f'{DOMAIN}/pref/{sl}/',
                   pref_crumb(p, region),
                   f'{p}の植物イベント',
                   f'{full}で開かれる{PLANTS}のイベント。' + (f'{plan}。' if plan else ''),
                   upcoming_then_past(evs), '../../',
                   noindex=(len(evs) < THIN_THRESHOLD), intro_html=intro_html,
                   fallback_evs=fallback5, rel_path=f'pref/{sl}/index.html',
                   upd_prefecture=p,
                   crumb_html=sitelib.area_crumb_html(rg, prefs_of[rg], pref=p) if rg else None))
        counters['pref']+=1

    # Region pages
    by_region = defaultdict(list)
    for e in events:
        if e.get('region'): by_region[e['region']].append(e)
    for r, evs in by_region.items():
        sl = region_slug(r)
        desc_txt = REGION_DESCS.get(r, '')
        _order = {pp: i for i, pp in enumerate(sitelib.PREF_TO_REGION)}
        prefs_in = sorted({e.get('prefecture') for e in evs if e.get('prefecture')},
                          key=lambda pp: _order.get(pp, 99))
        # 県へのリンクはパンくずのチップにあるので、本文では繰り返さない
        intro_html = f'<p>{next_fact(evs, today_str)}{desc_txt}</p>'
        rt = sitelib.REGION_TITLE.get(r, r)
        plan = plan_summary(evs, today_str)
        # 掲載イベントが1県に閉じている地域は /pref/<県>/ と掲載内容もtitleも完全に一致する。
        # 北海道は PREF_TO_REGION 上そもそも1県=1地方なので構造的に必ずこうなる。
        # 両方をindexさせると同一内容の2URLが競合するため、正規URLを県頁に寄せる。
        canonical_of = None
        if len(prefs_in) == 1:
            canonical_of = f'{DOMAIN}/pref/{pref_slug(prefs_in[0])}/'
        write_page(os.path.join(REPO_ROOT, 'region', sl, 'index.html'),
            render(f'{rt}の植物イベント {sitelib.year_label(evs, today_str)}｜{PLANTS}の即売会',
                   f"{rt}{'(' + '・'.join(prefs_in) + ')' if len(prefs_in) > 1 else ''}で開かれる植物イベントの日程一覧。{PLANTS}・観葉植物の即売会、マルシェ、展示会。"
                   + (f'{plan}。' if plan else '') + DESC_TAIL,
                   f'{r},植物イベント,多肉植物,アガベ,即売会', f'{DOMAIN}/region/{sl}/',
                   [sitelib.CRUMB_ROOT, (r, None)],
                   f'{rt}の植物イベント', (f'{plan}。' if plan else f'{rt}で開かれる植物イベントの一覧です。'),
                   upcoming_then_past(evs), '../../',
                   noindex=(len(evs) < THIN_THRESHOLD), intro_html=intro_html,
                   fallback_evs=fallback5, rel_path=f'region/{sl}/index.html',
                   canonical_of=canonical_of, feed_href=f'/feeds/region-{sl}.xml',
                   upd_region=r, crumb_html=sitelib.area_crumb_html(r, prefs_of[r])))
        counters['region']+=1

    # Archive YM
    by_ym = defaultdict(list)
    for e in events:
        d = e.get('date','')
        if len(d)>=7: by_ym[d[:7]].append(e)
    cur_ym_str = today.strftime('%Y-%m')
    yms = sorted(by_ym)

    def near_months(ym):
        """前の月と次の月の頁"""
        i = yms.index(ym)
        return '、'.join(f'<a href="/archive/{x}/">{int(x[:4])}年{int(x[5:7])}月</a>'
                        for x in (yms[i - 1] if i else '', yms[i + 1] if i + 1 < len(yms) else '') if x)
    for ym, evs in by_ym.items():
        y, m = ym.split('-'); m_int=int(m)
        is_future = ym > cur_ym_str
        _rc = Counter(e.get('region') for e in evs if e.get('region')).most_common(4)
        by_area = '、'.join(f'{sitelib.REGION_TITLE.get(r, r)}{n}件' for r, n in _rc)
        label = '開かれる' if is_future or ym == cur_ym_str else '開かれた'
        in_month = {e['slug'] for e in evs}
        s_links = '、'.join(sitelib.season_link_html(x, today_str) for x in seasons
                           if sum(e['slug'] in in_month for e in x['events']) * 2 >= len(x['events']))
        write_page(os.path.join(REPO_ROOT, 'archive', ym, 'index.html'),
            render(f'{y}年{m_int}月の植物イベント 全国{len(evs)}件｜{PLANTS}の即売会',
                   f'{y}年{m_int}月に全国で{label}植物イベント{len(evs)}件の日程一覧({by_area})。'
                   f'{PLANTS}・観葉植物の即売会、マルシェ、展示会を開催日順に載せています。',
                   f'{y}年{m_int}月,植物イベント,アガベ,多肉植物', f'{DOMAIN}/archive/{ym}/',
                   [sitelib.CRUMB_ROOT,('アーカイブ','/archive/'),(f'{y}年{m_int}月',None)],
                   f'{y}年{m_int}月の植物イベント', f'全国で{label}{len(evs)}件を開催日順に載せています({by_area})。',
                   sorted(evs, key=lambda e:e.get('date','')), '../../',  # start-date-ok: 月別アーカイブは開始日の時系列
                   noindex=(len(evs) < 2), rel_path=f'archive/{ym}/index.html',
                   intro_html=f'<p>{"、".join(x for x in (near_months(ym), s_links) if x)}</p>'))
        counters['archive_ym']+=1

    # Archive Y
    by_y = defaultdict(list)
    for e in events:
        d = e.get('date','')
        if len(d)>=4: by_y[d[:4]].append(e)
    for y, evs in by_y.items():
        _up_y = sum(1 for e in evs if e.get('status') == 'upcoming')
        _up_txt = f'これから開催の{_up_y}件も載せています。' if _up_y else ''
        write_page(os.path.join(REPO_ROOT, 'archive', y, 'index.html'),
            render(f'{y}年の植物イベント 全国{len(evs)}件まとめ｜{PLANTS}',
                   f'{y}年に全国で開かれる植物イベント{len(evs)}件を開催日順にまとめています。'
                   f'{PLANTS}・観葉植物の即売会、展示会、マルシェ。{_up_txt}',
                   f'{y}年,アガベ,イベント,まとめ', f'{DOMAIN}/archive/{y}/',
                   [sitelib.CRUMB_ROOT,('アーカイブ','/archive/'),(f'{y}年',None)],
                   f'{y}年の植物イベントまとめ', f'{y}年に全国で開かれるアガベ・多肉植物・塊根植物の植物イベント{len(evs)}件。{_up_txt}',
                   sorted(evs, key=lambda e:e.get('date','')), '../../'))  # start-date-ok: 年別アーカイブは開始日の時系列
        counters['archive_y']+=1

    # this-weekend。週末の範囲(土日+続く祝日)は sitelib.weekend_span だけが決める。
    # トップの日程チップ・日次メール・Instagram の週末投稿と同じ範囲になる
    ws, wend = sitelib.weekend_span(today)
    ws_d = ws.strftime('%Y-%m-%d'); wend_d = wend.strftime('%Y-%m-%d')
    we = []
    for e in events:
        d=e.get('date',''); de=e.get('dateEnd') or d
        if d and de and d <= wend_d and de >= ws_d: we.append(e)
    label = sitelib.span_md(ws, wend, dow=True)

    # 今日・明日(2026-12-30)。「多肉植物イベント 今日」「植物イベント 明日」のような語句が
    # 28日で40種・表示593回あり、応える頁が無くてトップが4〜5位に出ていた。
    # 平日は0件の日もあるので、週末の回と、その先の予定まで続けて載せる。index は毎日変えない
    td, tm = today.date(), (today + timedelta(days=1)).date()
    on = [e for e in events if e.get('date') and is_upcoming(e, today_str)
          and e['date'] <= tm.isoformat() and (e.get('dateEnd') or e['date']) >= today_str]
    n_td = sum(1 for e in on if e['date'] <= today_str)
    n_tm = sum(1 for e in on if (e.get('dateEnd') or e['date']) >= tm.isoformat())
    soon = [e for e in upcoming_all if e.get('date') and e not in on][:24]
    dates_nav = ('<p><a href="/this-weekend/">今週末のイベント</a>、<a href="/this-month/">今月のイベント</a>、'
                 '<a href="/">地域と県で絞り込む</a>' + (f'、{near_links}' if near_links else '') + '</p>')
    write_page(os.path.join(REPO_ROOT, 'today', 'index.html'),
        render(f'今日・明日の植物イベント｜全国の{PLANTS}の即売会・マルシェ',
               f'今日と明日に開かれている植物イベントを全国から。{PLANTS}・観葉植物の即売会、マルシェ、展示会。'
               '当日の開場時間・会場・入場料も確かめられます。毎朝更新。',
               '今日,明日,植物イベント,多肉植物,アガベ', f'{DOMAIN}/today/',
               [sitelib.CRUMB_ROOT, ('今日・明日', None)],
               '今日・明日の植物イベント',
               f'今日{td.month}月{td.day}日({sitelib.WEEKDAYS_JA[td.weekday()]})は{n_td}件、'
               f'明日{tm.month}月{tm.day}日({sitelib.WEEKDAYS_JA[tm.weekday()]})は{n_tm}件。続けて、この先の予定を日付順に載せています。',
               listed(on, today_str) + soon, '../', intro_html=dates_nav, rel_path='today/index.html'))
    counters['today'] += 1

    write_page(os.path.join(REPO_ROOT, 'this-weekend', 'index.html'),
        render(f'今週末の植物イベント｜全国の{PLANTS}の即売会・マルシェ',
               f'今週末に開かれる植物イベントを全国から。{PLANTS}・観葉植物の即売会、マルシェ、展示会。'
               '開場時間・会場・入場料も確かめられます。毎朝更新。',
               '今週末,植物イベント,多肉植物,アガベ', f'{DOMAIN}/this-weekend/',
               [sitelib.CRUMB_ROOT,('今週末',None)],
               '今週末の植物イベント', f'{label}に開かれる{len(we)}件を載せています。',
               listed(we, today_str), '../',
               intro_html=('<p><a href="/today/">今日・明日のイベント</a>、<a href="/this-month/">今月のイベント</a>'
                           + (f'、{near_links}' if near_links else '') + '</p>'),
               noindex=(len(we) == 0), fallback_evs=fallback5, rel_path='this-weekend/index.html'))
    counters['this_weekend']+=1

    # this-month
    cur_ym = today.strftime('%Y-%m')
    nm = (today.replace(day=1) + timedelta(days=32)).strftime('%Y-%m')
    # 開始日ではなく「会期が今月に掛かるか」で採る。
    # 先月に始まって今月まで続く展示(会期39〜49日の回が実在する)が
    # startswith(cur_ym) だと落ち、今行ける催しが今月の一覧から消える。
    # status(auto-status-jst.py) と this-weekend は既に dateEnd を見ており、
    # ここだけ開始日基準で「今」の定義が3通りに割れていた(2026-08-18に検出)。
    me = [e for e in events
          if e.get('date','')[:7] <= cur_ym <= (e.get('dateEnd') or e.get('date',''))[:7]
          and e.get('date','')]
    # titleは常設URL向けに「今月の」で固定する。
    # 「{年}年{月}月のアガベ・植物イベント」にすると /archive/{ym}/ と毎月必ず
    # 同titleになり、同一内容のindex対象URLが2つ並ぶ(2026-08-18に検出)。
    # アーカイブ側はその月の恒久URL、こちらは毎月中身が入れ替わる常設URLで役割が違う。
    write_page(os.path.join(REPO_ROOT, 'this-month', 'index.html'),
        render(f'今月の植物イベント｜全国の{PLANTS}の即売会・マルシェ',
               f'今月開かれる植物イベントを全国から。{PLANTS}・観葉植物の即売会、マルシェ、展示会を日付順に。'
               '開場時間・会場・入場料も確かめられます。毎朝更新。',
               '今月,植物イベント,多肉植物,アガベ', f'{DOMAIN}/this-month/',
               [sitelib.CRUMB_ROOT,(f'{today.year}年{today.month}月',None)],
               f'今月の植物イベント({today.year}年{today.month}月)', f'{len(me)}件を載せています。',
               listed(me, today_str), '../',
               intro_html=('<p><a href="/today/">今日・明日のイベント</a>、<a href="/this-weekend/">今週末のイベント</a>'
                           + (f'、<a href="/archive/{nm}/">来月({int(nm[5:7])}月)のイベント</a>' if nm in by_ym else '')
                           + (f'、{near_links}' if near_links else '')
                           + '</p>'),
               noindex=(len(me) == 0), fallback_evs=fallback5, rel_path='this-month/index.html'))
    counters['this_month']+=1

    # Venue (2件以上のみ)
    # 束ねるキーは venue_key()。生の location で束ねると、住所の括弧書きの
    # 有無や空白の入れ方だけで同じ会場が別ページに割れる。
    # 未定判定は is_vague_venue() を使う(VAGUE_VENUES への完全一致だけだと
    # 「金沢（会場未確定）」のような値を会場名として扱ってしまう)。
    by_venue = defaultdict(list)
    venue_label = {}
    for e in events:
        raw = (e.get('location') or '').strip()
        if not raw or is_vague_venue(raw):
            continue
        k = venue_key(raw)
        by_venue[k].append(e)
        disp = venue_display(raw)
        if k not in venue_label or len(disp) < len(venue_label[k]):
            venue_label[k] = disp
    for k, evs in by_venue.items():
        if len(evs) < 2: continue
        v = venue_label[k]
        sl = venue_slug(k)
        pref_v = next((e.get('prefecture') for e in evs if e.get('prefecture')), '')
        facts = next_fact(evs, today_str)
        n_up = sum(1 for e in evs if is_upcoming(e, today_str))
        plan = plan_summary(evs, today_str)
        prev = prev_fact(evs, today_str)
        # 住所と最寄り駅(2026-12-31)。番地まである回のものを採る
        addr = max((sitelib.split_venue(e)[1] for e in evs), key=lambda a: (any(c.isdigit() for c in a), len(a)))
        here = f'住所は{html_escape(addr)}。' if addr else ''
        near = next((t for t in map(sitelib.station_text, evs) if t), '')
        facts += here + (f'{near}。' if near else '')
        write_page(os.path.join(REPO_ROOT, 'venue', sl, 'index.html'),
            render(f'{v}の植物イベント {sitelib.year_label(evs, today_str)}｜日程と過去の開催',
                   f'{v}({pref_v})で開かれる植物イベントの日程。' + (f'{plan}。' if plan else f'{prev}。' if prev else '')
                   + held_tail(evs, today_str) + here,
                   f'{v},植物イベント,アガベ,多肉植物', f'{DOMAIN}/venue/{sl}/',
                   [sitelib.CRUMB_ROOT,('会場別','/venue/'),(v,None)],
                   v, f'{v}({pref_v})で開かれる植物イベント。' + held_tail(evs, today_str),
                   upcoming_then_past(evs), '../../',
                   # 2件だけで予定も無い会場は、どちらも終わった回の札が2枚並ぶだけの頁になる。
                   # 回の頁からのたどり先としては残し、検索と広告の対象からは外す(2026-12-30。106頁のうち53頁)
                   noindex=(not n_up and len(evs) < sitelib.VENUE_INDEX_MIN),
                   intro_html=f'<p>{facts}</p>' if facts else '', rel_path=f'venue/{sl}/index.html'))
        counters['venue']+=1

    # 主催(2件以上。2026-11-09)。主催の名前で探す人に、予定と実績をまとめて見せる。
    # 相手は sitelib.organizer_pages が決める(回の頁からの導線と同じ集合)
    orgs = sitelib.organizer_pages(events)
    book = sitelib.shop_book(events)
    for h, o in orgs.items():
        evs, nm = o['events'], o['name']
        # 主催しながら、ほかの催しに店としても出る相手(2026-12-30)。店の頁は別に作らず、ここに続ける
        away = upcoming_then_past([e for e in (book.get(h) or {}).get('events') or [] if sitelib.organizer_key(e) != h])
        away_html = ('\n  ' + section_heading_html('ほかのイベントへの出店', f'{len(away)}件') + '\n  '
                     + event_grid_html(away, 'shopEventsGrid', today=today_str, compact=True)) if away else ''
        # 探す人が打つのは主催の名前より催しの名前(「オキボタ 2027」「プラントフリークス」)。
        # 回の名前に共通する頭を催しの名前とみなし、題名と見出しに出す(2026-12-30)
        brand = sitelib.organizer_brand(nm, evs)
        facts = next_fact(evs, today_str)
        plan = plan_summary(evs, today_str)
        intro_html = (f'<p>{facts}最新の告知は主催の Instagram '
                      f'{sitelib.ext_link("https://www.instagram.com/" + h + "/", "@" + h)} で確かめられます。</p>')
        # 主催の名前で検索する人は次回の日付と場所を探している。description の書き出しで答える
        _on, _rest = split_ongoing([e for e in evs if is_upcoming(e, today_str)], today_str)
        nxt = (_on + _rest)[0] if (_on or _rest) else None
        desc = (f'{brand}の日程。主催は{nm}。' if brand else f'{nm}が主催する植物イベントの日程。')
        if nxt:
            where = nxt.get('venue') or nxt.get('prefecture') or ''
            when = (sitelib.span_ja(nxt['date'], nxt.get('dateEnd')) if nxt.get('date')
                    else nxt.get('dateDisplay') or '')
            desc += (f"次回は{when}の「{nxt.get('name', '')}」"
                     + (f'({where})' if where else '') + '。')
            desc += f'開催予定と過去の回を会場つきで{len(evs)}件まとめています。'
        else:
            prev = prev_fact(evs, today_str)
            desc += (f'{prev}。' if prev else '') + f'これまでの開催{len(evs)}件を会場つきでまとめています。'
        write_page(os.path.join(REPO_ROOT, 'organizer', h, 'index.html'),
            render((f'{brand}の日程 {sitelib.year_label(evs, today_str)}｜{nm}' if brand
                    else f'{nm}のイベント日程 {sitelib.year_label(evs, today_str)}'), desc,
                   ','.join(x for x in (brand, nm, '植物イベント', '日程') if x), f'{DOMAIN}/organizer/{h}/',
                   [sitelib.CRUMB_ROOT, ('主催別', '/organizer/'), (nm, None)],
                   f'{brand}の日程' if brand else f'{nm}のイベント',
                   (f'主催は{nm}。' if brand else '')
                   + (f'{plan}。' if plan else '') + held_tail(evs, today_str),
                   upcoming_then_past(evs), '../../',
                   noindex=len(evs) < sitelib.ORGANIZER_INDEX_MIN,
                   intro_html=intro_html, rel_path=f'organizer/{h}/index.html', tail_html=away_html))
        counters['organizer'] += 1

    # 店(2026-12-30)。主催の告知に出ている出店者のうち、2回以上出ていて店名の分かる店。
    # 店の名前で探す人(「キングプランツ」「カトーエンゲー東京」)と、回の頁から店をたどる人に、次の出店を見せる
    shop_rows = []
    for h, o in book.items():
        url = sitelib.shop_url(h, book, orgs)
        if not url:
            continue
        nm, evs = o['title'] or orgs[h]['name'], o['events']
        shop_rows.append((o['name'] or nm, h, url, evs, o['title'] != o['name']))
        if url.startswith('/organizer/'):
            continue
        n_up = sum(1 for e in evs if is_upcoming(e, today_str))
        plan = f'出店予定は{n_up}件({sitelib.month_counts(evs, today_str)})' if n_up else ''
        prev = prev_fact(evs, today_str)
        ig = sitelib.ext_link('https://www.instagram.com/' + h + '/', '@' + h)
        nm_h = html_escape(nm)
        write_page(os.path.join(REPO_ROOT, 'shop', h, 'index.html'),
            render(f'{nm_h}の出店イベント {sitelib.year_label(evs, today_str)}｜出店予定とこれまでの出店',
                   f'{nm_h}(@{h})が出店する植物イベントの日程。' + (f'{plan}。' if plan else f'{prev}。' if prev else '')
                   + held_tail(evs, today_str, '出店'),
                   f'{nm_h},出店,イベント,植物イベント', f'{DOMAIN}/shop/{h}/',
                   [sitelib.CRUMB_ROOT, ('お店から探す', '/shop/'), (nm, None)],
                   f'{nm_h}の出店', (f'{plan}。' if plan else '') + held_tail(evs, today_str, '出店'),
                   upcoming_then_past(evs), '../../', noindex=not sitelib.shop_indexable(evs),
                   intro_html=f'<p>{next_fact(evs, today_str)}品揃えや当日の変更は店の Instagram {ig} で確かめられます。</p>',
                   rel_path=f'shop/{h}/index.html'))
        counters['shop'] += 1
    if shop_rows:
        shop_index(os.path.join(REPO_ROOT, 'shop', 'index.html'), shop_rows, today_str)
        counters['index'] += 1
    counters['recruit'] = recruit_page(os.path.join(REPO_ROOT, 'recruit', 'index.html'), events, today_str)
    sponsor_page(os.path.join(REPO_ROOT, 'sponsor.html'), events, today_str)

    # タグの旧URL(ローマ字を足す前のハッシュの slug)。宛先は sitelib.TAG_SLUG_REDIRECTS
    live_tag_slugs = {tag_slug(t) for t in by_tag}
    for old_slug, dest_tag in sitelib.TAG_SLUG_REDIRECTS.items():
        if old_slug in live_tag_slugs:
            continue
        rel = f'tag/{old_slug}/index.html'
        write_page(os.path.join(REPO_ROOT, 'tag', old_slug, 'index.html'),
                   redirect_page(f'/tag/{tag_slug(dest_tag)}/', f'{dest_tag}のイベント一覧', root='../../'))
        NOINDEX_PATHS.append(rel)
        counters['tag_redirect'] += 1

    # 旧URLからの中継頁。GitHub Pages はサーバ側リダイレクトを持てないので
    # meta refresh + canonical + noindex の頁を置く。宛先は sitelib の
    # VENUE_SLUG_REDIRECTS が単一情報源で、宛先スラッグが将来変わっても追随する。
    # 現役のスラッグと同名になる旧slugは飛ばす(自分自身への転送を防ぐ)。
    live_venue_slugs = {venue_slug(k) for k, evs in by_venue.items() if len(evs) >= 2}
    for old_slug, dest_key in VENUE_SLUG_REDIRECTS.items():
        if old_slug in live_venue_slugs:
            continue
        dest = f'/venue/{venue_slug(dest_key)}/' if dest_key else '/venue/'
        label = venue_label.get(dest_key) or (dest_key or '会場別イベント一覧')
        rel = f'venue/{old_slug}/index.html'
        write_page(os.path.join(REPO_ROOT, 'venue', old_slug, 'index.html'),
                   redirect_page(dest, label, root='../../'))
        NOINDEX_PATHS.append(rel)
        counters['venue_redirect'] += 1

    # カテゴリページ /category/*.html (旧・手作り静的ページを日次生成に置換。URL維持)
    for fname, tag_name, page_h1, title_head in CATEGORY_PAGES:
        evs = by_tag.get(tag_name, [])
        intro = TAG_INTROS.get(tag_name, '')
        facts = next_fact(evs, today_str)
        plan = plan_summary(evs, today_str)
        intro_html = (f'<p>{intro}</p>' if intro else '') + (f'<p>{facts}</p>' if facts else '')
        write_page(os.path.join(REPO_ROOT, 'category', fname),
            render(f'{title_head} {sitelib.year_label(evs, today_str)}｜{PLANTS}の全国日程',
                   f'全国で開かれる{page_h1}の日程一覧。{PLANTS}・観葉植物。' + (f'{plan}。' if plan else '') + DESC_TAIL,
                   f'{tag_name},植物イベント,アガベ,多肉植物', f'{DOMAIN}/category/{fname}',
                   [sitelib.CRUMB_ROOT,('カテゴリ',None),(tag_name,None)],
                   page_h1, (f'{plan}。' if plan else '') + held_tail(evs, today_str),
                   upcoming_then_past(evs), '../',
                   noindex=(len(evs) < THIN_THRESHOLD), intro_html=intro_html,
                   fallback_evs=fallback5, rel_path=f'category/{fname}'))
        counters['category'] += 1

    # 新着イベントページ /new/
    added = [e for e in events if e.get('addedDate')]
    added.sort(key=lambda e: (e.get('addedDate',''), e.get('slug','')), reverse=True)
    recent = added[:30]
    # カードは sitelib.event_card_html。ここにも独自実装があり、
    # NEWバッジと(終了)注記を手で組んでいた。どちらも status-auto.js が
    # data-added-date / data-date-end から出すので二重だった(2026-08-20)。
    # 並びは掲載日順なので3節に分けず1グリッド。
    n_cards = [event_card_html(
        e, today=today_str,
        extra_meta=f'<span class="event-added">掲載: {(e.get("addedDate") or "").replace("-", ".")}</span>')
        for e in recent]
    n_grid = ('  <div class="events-grid" id="eventsGrid">' + ''.join(n_cards) + '</div>\n  '
              + load_more_wrap('loadMoreWrap', 'loadMoreEvents', len(recent) > CARDS_PER_PAGE))
    n_bc = [sitelib.CRUMB_ROOT, ('新着', None)]
    n_head = head_tag(
        title='新着の植物イベント｜最近告知されたアガベ・多肉植物の即売会', description='最近掲載した植物イベント30件を、掲載日の新しい順に。アガベ・塊根植物・多肉植物・観葉植物の即売会、マルシェ、展示会。毎朝更新。',
        keywords='新着,植物イベント,アガベ,即売会', canonical=f'{DOMAIN}/new/', root='../',
        breadcrumb_jsonld=bc_jsonld(n_bc), robots_meta=sitelib.robots_meta(),
        adsense_head=sitelib.adsense_head(False))
    n_style = ''   # スタイルは style.css(.event-added)。インライン<style>は持たない
    n_intro = ('<p>当サイトのデータベースに最近追加されたイベント30件を、掲載日の新しい順に並べています。'
               '毎日の自動収集と手動確認で随時追加しているため、定期的にチェックすると新しいイベントをいち早く見つけられます。'
               '開催日順に探す場合は<a href="/">イベント一覧</a>、購読型で受け取りたい場合は<a href="/calendar.html">カレンダー(iCal対応)</a>や<a href="/rss.xml">RSS</a>もご利用ください。</p>')
    n_body = (f'<body>\n{HEADER}\n{bc_html(n_bc)}\n  <main>\n'
              f'  <section class="landing-hero"><h1>新着掲載イベント</h1>'
              f'<p class="lead">最近サイトに追加されたイベント{len(recent)}件を掲載日の新しい順に並べています。</p></section>'
              f'\n  <section class="landing-intro">{n_intro}</section>'
              f'\n{n_grid}{aff_block("../")[0]}\n  </main>\n{FOOTER}\n'
              f'{aff_block("../")[1]}'
              f'  <script src="../status-auto.js?v={sitelib.JS_VERSION}"></script>\n'
              f'</body>\n</html>\n')
    write_page(os.path.join(REPO_ROOT, 'new', 'index.html'), n_head + n_style + '\n' + n_body)
    counters['new'] += 1

    # Index pages
    yl = sitelib.year_label(events, today_str)
    index_page(os.path.join(REPO_ROOT,'tag','index.html'),
        '植物の種類で探すイベント一覧｜アガベ・塊根植物・ビカクシダ', 'アガベ・塊根植物・多肉植物・ビカクシダ・サボテンなど、植物の種類や催しの形から全国のイベントを探せます。',
        'タグ別,植物イベント,アガベ', f'{DOMAIN}/tag/', '種類で探す植物イベント', '植物の種類や催しの形で絞り込めます。',
        [(t,f'/tag/{tag_slug(t)}/',len(by_tag[t])) for t in sorted(by_tag,key=lambda t:-len(by_tag[t]))], 'タグ')
    counters['index']+=1

    index_page(os.path.join(REPO_ROOT,'pref','index.html'),
        f'都道府県別の植物イベント一覧 {yl}｜{PLANTS}', f'{PLANTS}の即売会・マルシェ・展示会を都道府県から探せます。{len(by_pref)}都道府県の開催予定と過去の開催を掲載。',
        '都道府県別,植物イベント,アガベ', f'{DOMAIN}/pref/', '都道府県別の植物イベント', 'お住まいの都道府県から探せます。',
        [(p,f'/pref/{pref_slug(p)}/',len(by_pref[p])) for p in sorted(by_pref,key=lambda p:-len(by_pref[p]))], '都道府県')
    counters['index']+=1

    index_page(os.path.join(REPO_ROOT,'region','index.html'),
        f'地域別の植物イベント一覧 {yl}｜{PLANTS}', f'{PLANTS}の即売会・マルシェ・展示会を全国{len(by_region)}地域から探せます。',
        '地域別,植物イベント,関東,関西', f'{DOMAIN}/region/', '地域別の植物イベント', f'全国{len(by_region)}地域から探せます。',
        [(sitelib.REGION_TITLE.get(r, r),f'/region/{region_slug(r)}/',len(by_region[r])) for r in sorted(by_region,key=lambda r:-len(by_region[r]))], '地域')
    counters['index']+=1

    # Archive index (years + months)
    items = []
    for y in sorted(by_y, reverse=True):
        items.append((f'{y}年', f'/archive/{y}/', len(by_y[y])))
    for ym in sorted(by_ym, reverse=True):
        y,m=ym.split('-')
        items.append((f'{y}年{int(m)}月', f'/archive/{ym}/', len(by_ym[ym])))
    index_page(os.path.join(REPO_ROOT,'archive','index.html'),
        '年別・月別の植物イベント一覧｜開催予定と過去の開催', f'植物イベント{len(events)}件を年別・月別にまとめています。開催予定の月も、過去の開催も探せます。',
        '植物イベント,月別,年別,過去の開催', f'{DOMAIN}/archive/', '年別・月別の植物イベント', '開催予定の月と、過去の開催を探せます。',
        items, 'イベントアーカイブ')
    counters['index']+=1

    # 主催の一覧
    oi = sorted([(o['name'], f'/organizer/{h}/', len(o['events'])) for h, o in orgs.items()],
                key=lambda x: (-x[2], x[0]))
    index_page(os.path.join(REPO_ROOT, 'organizer', 'index.html'),
        '主催別の植物イベント一覧｜次回の日程と過去の開催', f'植物イベントを開く主催{len(oi)}組の、次回の日程と過去の開催を探せます。',
        '主催,植物イベント,アガベ', f'{DOMAIN}/organizer/', '主催別の植物イベント', '2回以上の開催を掲載している主催です。',
        oi, '主催イベント')
    counters['index'] += 1

    # Venue index
    vi = sorted([(venue_label[k],f'/venue/{venue_slug(k)}/',len(by_venue[k])) for k in by_venue if len(by_venue[k])>=2], key=lambda x:-x[2])
    index_page(os.path.join(REPO_ROOT,'venue','index.html'),
        '会場別の植物イベント一覧｜次回の日程と過去の開催', f'植物イベントが2回以上開かれた会場{len(vi)}か所の、次回の日程と過去の開催を探せます。',
        '会場別,植物イベント,アガベ', f'{DOMAIN}/venue/', '会場別の植物イベント', '2回以上の開催を掲載している会場です。',
        vi, '会場イベント')
    counters['index']+=1

    # sitemap 除外用 manifest
    with open(os.path.join(REPO_ROOT, 'scripts', 'landing-meta.json'), 'w', encoding='utf-8') as f:
        json.dump({'noindex': sorted(NOINDEX_PATHS),
                   'canonicalized': sorted(CANONICALIZED_PATHS)}, f, ensure_ascii=False, indent=1)

    removed = cleanup_orphans()

    print('=== ランディングページ生成完了 ===')
    print(f'  noindex: {len(NOINDEX_PATHS)} pages')
    for k,v in sorted(counters.items()):
        print(f'  {k}: {v} pages')
    if removed:
        print(f'  孤児ページ削除: {len(removed)}件 — ' + ', '.join(removed))

if __name__ == '__main__':
    main()
