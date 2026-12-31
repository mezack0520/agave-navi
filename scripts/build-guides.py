#!/usr/bin/env python3
"""
/guides/ 配下のエバーグリーン記事を生成。
各記事は guides_content/*.py からタイトル・メタ・本文(Markdown風)を読み込み
HTML化する。スタイルはサイト共通の style.css に揃える。
"""
import hashlib
import json
import os
import re
from datetime import date, timedelta

import sitelib
import wintertool
from sitelib import DOMAIN, html_escape

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(REPO_ROOT, 'guides')
# 記事ごとの {sha, published, modified}。中身が変わった日だけを「最終更新」にする
DATES_FILE = os.path.join(REPO_ROOT, 'scripts', 'guide-dates.json')
HEAD_DAYS = 14
# 株の写真。取り込みは scripts/import-photo.py
PHOTO_BOOK = os.path.join(REPO_ROOT, 'guides_content', 'photos.json')


# <head> の冒頭は sitelib.head_open が唯一の持ち主。ここは続きだけ持つ。
# ガイドは /guides/ 直下なので root は常に '../'。format 時に渡す
HEAD = sitelib.head_open('article', og_image='{og_image}') + '''  <script type="application/ld+json">
  {{"@context":"https://schema.org","@type":"Article","headline":"{title}","description":"{description}","datePublished":"{published}","dateModified":"{modified}","author":{{"@type":"Organization","name":"アガベイベントナビ","url":"https://agave-navi.com/operator.html"}},"publisher":{{"@type":"Organization","name":"アガベイベントナビ","url":"https://agave-navi.com/","logo":{{"@type":"ImageObject","url":"https://agave-navi.com/android-chrome-512x512.png"}}}},"mainEntityOfPage":{{"@type":"WebPage","@id":"{canonical}"}},"image":{images}}}
  </script>
  <script type="application/ld+json">
  {{"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[{{"@type":"ListItem","position":1,"name":"ホーム","item":"https://agave-navi.com/"}},{{"@type":"ListItem","position":2,"name":"植物ガイド","item":"https://agave-navi.com/guides/"}},{{"@type":"ListItem","position":3,"name":"{title}"}}]}}
  </script>
  <style>
    .guide-wrap{{max-width:760px;margin:0 auto;padding:0 1rem}}
    .guide-hero{{padding:1.5rem 0 .8rem;border-bottom:1px solid #e8e8e8}}
    .guide-hero h1{{font-size:1.7rem;line-height:1.35;color:#1a1a1a;margin:.4rem 0 .6rem;font-weight:900;letter-spacing:-.01em}}
    .guide-meta{{font-size:.85rem;color:#888}}
    .guide-meta .meta-cat{{background:#f3f3ee;color:#444;padding:2px 8px;border-radius:3px;font-weight:600;margin-right:.5rem;font-size:.78rem}}
    .guide-toc{{background:#fafaf7;border-left:3px solid #d0d0c8;padding:.8rem 1rem;margin:1.2rem 0;border-radius:0 4px 4px 0}}
    .guide-toc h2{{font-size:.85rem;color:#666;margin:0 0 .4rem;letter-spacing:.05em;border:none;padding:0;font-weight:700}}
    .guide-toc ol{{margin:0;padding-left:1.3rem;line-height:1.7;font-size:.9rem}}
    .guide-toc a{{color:#333;text-decoration:none}}
    .guide-toc a:hover{{text-decoration:underline;color:#000}}
    .guide-body{{font-size:1rem;line-height:1.95;color:#222}}
    .guide-body h2{{font-size:1.3rem;color:#1a1a1a;border-bottom:1px solid #e0e0e0;padding-bottom:.45rem;margin:2.2rem 0 .9rem;font-weight:800;letter-spacing:-.005em}}
    .guide-body h3{{font-size:1.05rem;color:#222;margin:1.6rem 0 .5rem;font-weight:700}}
    .guide-body p{{margin:.7rem 0}}
    .guide-body ul,.guide-body ol{{margin:.7rem 0;padding-left:1.5rem;line-height:1.85}}
    .guide-body li{{margin:.35rem 0}}
    .guide-body strong{{color:#000;font-weight:700}}
    .guide-body .callout{{background:#fafaf5;border-left:3px solid #d0c890;padding:.7rem .9rem;margin:1rem 0;border-radius:0 4px 4px 0}}
    .guide-body .callout.warning{{background:#fdf3f0;border-left-color:#d6766a}}
    .guide-body .callout.tip{{background:#f0f6f4;border-left-color:#7ab39a}}
    .guide-body .callout p{{margin:.25rem 0;font-size:.92rem;color:#444}}
    .guide-table{{overflow-x:auto;margin:1rem 0}}
    .guide-body table{{border-collapse:collapse;width:100%;font-size:.9rem;line-height:1.6}}
    .guide-body td:first-child{{overflow-wrap:anywhere}}
    .guide-body th,.guide-body td{{border:1px solid #e0e0e0;padding:.4rem .55rem;vertical-align:top;text-align:left;word-break:keep-all;overflow-wrap:break-word}}
    .guide-body th{{background:#f6f6f1;font-weight:700;white-space:nowrap}}
    .guide-body .guide-bars{{margin:1rem 0;font-size:.92rem;line-height:1.5}}
    .guide-body .guide-bars th,.guide-body .guide-bars td{{border:0;background:none;padding:.24rem .5rem .24rem 0;vertical-align:middle}}
    .guide-body .guide-bars th{{width:1%;font-weight:600;white-space:nowrap}}
    .guide-body .guide-bars td:last-child{{width:1%;padding-right:0;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}}
    .guide-bars .gb span{{display:block;height:12px;min-width:1px;background:#3e7d62;border-radius:0 4px 4px 0}}
    .guide-photo{{margin:1.3rem 0}}
    .guide-photo img{{display:block;width:100%;height:auto;border-radius:6px;background:#f3f3ee}}
    .guide-photo figcaption{{font-size:.84rem;line-height:1.7;color:#666;margin:.45rem 0 0}}
    .guide-photo--one img{{aspect-ratio:4/3;object-fit:cover}}
    .guide-photo--pair img{{aspect-ratio:1/1;object-fit:cover}}
    .guide-photos{{display:grid;grid-template-columns:1fr 1fr;gap:.8rem;margin:1.3rem 0}}
    .guide-photos .guide-photo{{margin:0}}
    .guide-related{{margin:2.5rem 0 1.5rem;padding:1.2rem;background:#fafaf7;border-radius:6px}}
    .guide-related h2{{font-size:.95rem;color:#666;margin:0 0 .8rem;border:none;padding:0}}
    .guide-related ul{{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:.5rem}}
    .guide-related li a{{display:block;padding:.6rem .8rem;background:#fff;border-radius:4px;color:#333;text-decoration:none;font-size:.9rem;border:1px solid #e8e8e8}}
    .guide-related li a:hover{{background:#f5f5f0;border-color:#999}}
    .guide-author{{margin:2rem 0 1rem;padding:1rem;background:#fafaf7;border-radius:6px;font-size:.85rem;color:#555;line-height:1.7}}
    .guide-author strong{{color:#222}}
    .guide-index-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:1rem;margin:1.5rem 0}}
    .guide-card{{background:#fff;border-radius:6px;border:1px solid #e8e8e8;overflow:hidden;transition:border-color .2s,box-shadow .2s}}
    .guide-card:hover{{border-color:#aaa;box-shadow:0 2px 8px rgba(0,0,0,.06)}}
    .guide-card a{{display:block;padding:1.1rem;color:inherit;text-decoration:none}}
    .guide-card .gc-cat{{display:inline-block;background:#f3f3ee;color:#555;font-size:.72rem;font-weight:600;padding:2px 7px;border-radius:3px;letter-spacing:.03em}}
    .guide-card .gc-title{{font-size:1.02rem;color:#1a1a1a;margin:.5rem 0 .35rem;line-height:1.45;border:none;padding:0;font-weight:700}}
    .guide-card .gc-lead{{font-size:.85rem;color:#555;line-height:1.6;margin:.25rem 0 .55rem}}
    .guide-card .gc-meta{{font-size:.75rem;color:#888}}
  </style>
</head>'''


HEADER = sitelib.site_header()


FOOTER = sitelib.site_footer()


_COUNT_TAIL = re.compile(r'\([\d,]+(?:品種|種|件)\)$')


def head_slug(text):
    """見出しの id。検索結果に見出しへのリンクが出るので、一度公開したら変えない。
    末尾の件数はデータを足すたびに動くので id に入れない"""
    return re.sub(r'[^\w\u3040-\u30ff\u4e00-\u9fff]+', '-', _COUNT_TAIL.sub('', text)).strip('-')


_TABLE_SEP = re.compile(r'^\|(\s*:?-{3,}:?\s*\|)+$')


def _table_cells(line):
    return [c.strip() for c in line.strip()[1:-1].split('|')]


def render_table(rows):
    """| 見出し | … | の表。2行目は区切り行(|---|---:|)で、:の位置で右寄せ・中央寄せ。

    原稿の誤りは黙って崩さずに止める(列の数が合わない行は、どの列がずれたか読者に分からない)。"""
    if len(rows) < 3 or not _TABLE_SEP.match(rows[1]):
        raise ValueError(f'表は見出し行・区切り行・本体の順に書く: {rows[0][:40]}')
    head = _table_cells(rows[0])
    aligns = []
    for c in _table_cells(rows[1]):
        aligns.append('center' if c.startswith(':') and c.endswith(':')
                      else 'right' if c.endswith(':') else '')
    if len(aligns) != len(head):
        raise ValueError(f'区切り行の列の数が見出しと違う: {rows[0][:40]}')

    def cells(tag, line):
        vals = _table_cells(line)
        if len(vals) != len(head):
            raise ValueError(f'列の数が見出しと違う行: {line[:40]}')
        out = []
        for v, a in zip(vals, aligns):
            style = ' style="text-align:%s"' % a if a else ''
            out.append(f'<{tag}{style}>{inline_md(v)}</{tag}>')
        return ''.join(out)

    body = '\n'.join(f'<tr>{cells("td", r)}</tr>' for r in rows[2:])
    return (f'<div class="guide-table"><table>\n<thead><tr>{cells("th", rows[0])}</tr></thead>\n'
            f'<tbody>\n{body}\n</tbody>\n</table></div>')


def render_bars(rows):
    """%% 名前 | 数 | 出す文字。数は棒の長さに使い、文字はそのまま右に出す。名前と数を持つ表なので、棒が見えなくても読める"""
    got = [[c.strip() for c in r[2:].split('|')] for r in rows]
    if any(len(g) != 3 for g in got):
        raise ValueError(f'棒グラフの行は %% 名前 | 数 | 出す文字: {rows[0][:60]}')
    top = max(float(g[1]) for g in got) or 1
    body = '\n'.join(f'<tr><th scope="row">{inline_md(label)}</th>'
                     f'<td class="gb"><span style="width:{100 * float(n) / top:.1f}%"></span></td><td>{shown}</td></tr>'
                     for label, n, shown in got)
    return f'<table class="guide-bars"><tbody>\n{body}\n</tbody></table>'


_PHOTO_LINE = re.compile(r'^\{\{photo:([a-z0-9-]+)\|([^}]+)\}\}$')
_PHOTOS = {}


def photo(name):
    if not _PHOTOS:
        with open(PHOTO_BOOK, encoding='utf-8') as f:
            _PHOTOS.update(json.load(f)['photos'])
    if name not in _PHOTOS:
        raise ValueError(f'photos.json に無い写真: {name}(scripts/import-photo.py で取り込む)')
    return _PHOTOS[name]


def photo_figure(name, caption, kind):
    """kind は lead(題名の下の横長)・one(本文に1枚)・pair(横に2枚)"""
    p = photo(name)
    if kind == 'lead':
        stem, w, h, how = f'/images/plants/{name}-wide', 1200, 675, 'fetchpriority="high"'
    else:
        stem, w, h, how = f'/images/plants/{name}', p['w'], p['h'], 'loading="lazy"'
        how += f' style="object-position:{p["focus"][0]}% {p["focus"][1]}%"'
    return (f'<figure class="guide-photo guide-photo--{kind}"><picture>'
            f'<source type="image/webp" srcset="{stem}.webp">'
            f'<img src="{stem}.jpg" alt="{html_escape(p["alt"])}" width="{w}" height="{h}" {how} decoding="async">'
            f'</picture><figcaption>{inline_md(caption)}</figcaption></figure>')


def render_photos(rows):
    """{{photo:名前|説明}} の行。1行なら1枚、2行続けば横に2枚"""
    got = [_PHOTO_LINE.match(r) for r in rows]
    if not all(got) or len(rows) > 2:
        raise ValueError(f'写真の行は {{{{photo:名前|説明}}}} の形で、続けて2行まで: {rows[0][:60]}')
    if len(rows) == 1:
        return photo_figure(*got[0].groups(), 'one')
    return '<div class="guide-photos">' + ''.join(photo_figure(*m.groups(), 'pair') for m in got) + '</div>'


# 本文に置く道具。行の全体がこの文字列のときに差し替える
TOOLS = {'{{tool:winter}}': wintertool.picker_html, '{{tool:winter-map}}': wintertool.map_html}


def render_markdown(md):
    """簡易Markdown→HTMLレンダラ。h2, h3, p, ul, ol, table, strong, callout, 写真, 棒グラフ 対応。"""
    lines = md.strip().split('\n')
    out = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line:
            i += 1; continue
        if line.startswith('## '):
            out.append(f'<h2 id="{head_slug(line[3:])}">{line[3:]}</h2>')
        elif line.startswith('### '):
            out.append(f'<h3>{line[4:]}</h3>')
        elif line.startswith('!!! '):
            # !!! tip / warning / note  + 連続段落
            kind = line[4:].strip()
            cls = {'tip':'tip','warning':'warning','note':''}.get(kind,'')
            block = []
            i += 1
            while i < len(lines) and lines[i].startswith('    '):
                block.append(lines[i][4:])
                i += 1
            out.append(f'<div class="callout {cls}">' + render_markdown('\n'.join(block)) + '</div>')
            continue
        elif line.startswith('- '):
            ul = []
            while i < len(lines) and lines[i].startswith('- '):
                ul.append('<li>' + inline_md(lines[i][2:]) + '</li>')
                i += 1
            out.append('<ul>\n' + '\n'.join(ul) + '\n</ul>')
            continue
        elif re.match(r'^\d+\. ', line):
            ol = []
            while i < len(lines) and re.match(r'^\d+\. ', lines[i]):
                ol.append('<li>' + inline_md(re.sub(r'^\d+\. ', '', lines[i])) + '</li>')
                i += 1
            out.append('<ol>\n' + '\n'.join(ol) + '\n</ol>')
            continue
        elif line.startswith('|'):
            rows = []
            while i < len(lines) and lines[i].startswith('|'):
                rows.append(lines[i].rstrip())
                i += 1
            out.append(render_table(rows))
            continue
        elif line.startswith('%% '):
            rows = []
            while i < len(lines) and lines[i].startswith('%% '):
                rows.append(lines[i].rstrip())
                i += 1
            out.append(render_bars(rows))
            continue
        elif line in TOOLS:
            out.append(TOOLS[line]())
        elif line.startswith('{{photo:'):
            rows = []
            while i < len(lines) and lines[i].startswith('{{photo:'):
                rows.append(lines[i].rstrip())
                i += 1
            out.append(render_photos(rows))
            continue
        else:
            out.append('<p>' + inline_md(line) + '</p>')
        i += 1
    return '\n'.join(out)


def aff_url(keyword):
    """文中リンクの (店, 行き先)。使えるASPを上から1つ選ぶ。

    以前は Amazon 固定だった。2026-09-23 にアソシエイトが終了し(180日以内に
    3件の販売に届かず)、固定のままだと成果の付かないリンクを本文に並べ続ける。
    tag / affiliateId が空のASPは使わない。affiliate.js の buildAspLinks と同じ規則。
    """
    from urllib.parse import quote
    asp = sitelib.affiliate_config().get('asp') or {}
    amz = asp.get('amazon') or {}
    if amz.get('tag'):
        url = amz.get('searchUrl') or 'https://www.amazon.co.jp/s?k={keyword}&tag={tag}'
        return 'amazon', url.replace('{keyword}', quote(keyword)).replace('{tag}', amz['tag'])
    rk = asp.get('rakuten') or {}
    if rk.get('affiliateId'):
        target = f'https://search.rakuten.co.jp/search/mall/{keyword}/'
        return 'rakuten', (f'https://hb.afl.rakuten.co.jp/hgc/{rk["affiliateId"]}/?pc='
                           + quote(target, safe=''))
    return '', ''


def expand_aff(s):
    """{{aff:検索語|リンク文}} → 文中アフィリエイトリンク。
    ステマ規制対応として各リンクに PR 表示を付ける。"""

    def repl(m):
        keyword, label = m.group(1), m.group(2)
        shop, url = aff_url(keyword)
        if not url:
            return label  # 使えるASPが1つも無いときはリンクにしない
        return (f'<a class="aff-inline" data-shop="{shop}" href="{url}" target="_blank" rel="noopener sponsored">'
                f'{label}<span class="aff-inline-pr">PR</span></a>')

    return re.sub(r'\{\{aff:([^|}]+)\|([^}]+)\}\}', repl, s)


def has_aff(md):
    return '{{aff:' in md


def _md_link(m):
    text, url = m.group(1), m.group(2)
    if url.startswith(('http://', 'https://')):
        # 外部リンクの印(↗)と target・rel は sitelib.ext_link だけが付ける
        return sitelib.ext_link(url, text)
    return f'<a href="{url}">{text}</a>'


def inline_md(s):
    s = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', s)
    s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', _md_link, s)
    s = expand_aff(s)
    return s


def extract_toc(md):
    """## 見出しから目次を抽出。"""
    toc = []
    for line in md.split('\n'):
        if line.startswith('## '):
            t = line[3:].strip()
            toc.append((t, head_slug(t)))
    return toc


def guide_dates(book, meta, md, today):
    """記事の {published, modified}。中身(題名・説明・導入・写真・本文)が変わった日だけ modified を進める。

    2026-12-31 まで、全記事が毎日「最終更新: 今日」と名乗り、公開日も毎日今日になっていた。
    IndexNow にも全記事を毎日「変わった」と送っていた。"""
    text = '\n'.join([meta['title'], meta['description'], meta['lead'],
                      meta.get('photo', ''), meta.get('photo_note', ''), md.strip()])
    sha = hashlib.sha1(text.encode('utf-8')).hexdigest()
    rec = book.get(meta['slug'])
    if not rec:
        rec = {'sha': sha, 'published': today, 'modified': today}
    elif rec['sha'] != sha:
        rec = {**rec, 'sha': sha, 'modified': today}
    # 検索結果には見出しへのリンクが並ぶ。14日より前からあった見出しが消えたら、14日のあいだ lost に残し、監査が知らせる
    seen = rec.get('heads') or {}
    since = (date.fromisoformat(today) - timedelta(days=HEAD_DAYS)).isoformat()
    heads = {h: seen.get(h) or (today if seen else rec['published'])
             for h in (head_slug(line[3:]) for line in md.split('\n') if line.startswith('## '))}
    lost = {**{h: today for h, d in seen.items() if d <= since}, **(rec.get('lost') or {})}
    lost = {h: d for h, d in lost.items() if h not in heads and d > since}
    rec = {k: v for k, v in {**rec, 'heads': heads, 'lost': lost}.items() if v}
    book[meta['slug']] = rec
    return rec


def share_images(meta):
    """共有に出す画像(横1200)と、構造化データに書く画像の一覧"""
    if not meta.get('photo'):
        one = DOMAIN + (meta.get('share') or '/images/ogp-default.jpg')
        return one, [one]
    photo(meta['photo'])
    stem = f"{DOMAIN}/images/plants/{meta['photo']}"
    return f'{stem}-wide.jpg', [f'{stem}-wide.jpg', f'{stem}.jpg']


def render_guide(meta, md, related, dates):
    toc = extract_toc(md)
    toc_html = ''
    if len(toc) >= 3 and not meta.get('plain_top'):  # plain_top: 道具の頁。題名のすぐ下に道具を出す
        toc_html = ('  <div class="guide-toc"><h2>目次</h2><ol>' +
                    ''.join(f'<li><a href="#{s}">{t}</a></li>' for t, s in toc) +
                    '</ol></div>')
    body = render_markdown(md)
    disclosure = ('  <p class="aff-disclosure">本記事には広告(アフィリエイトリンク)を含みます。'
                  'リンク先での購入により当サイトが紹介料を受け取る場合がありますが、'
                  '紹介料の有無で内容を変えることはしません。</p>\n') if has_aff(md) else ''
    rel_html = ''
    if related:
        items = ''.join(f'<li><a href="{u}">{n}</a></li>' for n, u in related)
        rel_html = f'  <section class="guide-related"><h2>関連ガイド・イベント</h2><ul>{items}</ul></section>'
    og_image, images = share_images(meta)
    head = HEAD.format(
        title=meta['title'], description=meta['description'],
        keywords=meta['keywords'], canonical=f"{DOMAIN}/guides/{meta['slug']}.html",
        published=dates['published'], modified=dates['modified'],
        og_image=og_image, images=json.dumps(images), root='../',
        robots_meta=sitelib.robots_meta(),
        adsense_head=sitelib.adsense_head(False),
    )
    if '{{tool:' in md:
        head = head.replace('</head>', f'<style>{wintertool.TOOL_CSS}</style>\n</head>')
    bc = sitelib.breadcrumb_html([sitelib.CRUMB_HOME,
                                 ('植物ガイド', '/guides/'),
                                 (meta['title'], None)])
    lead_photo = (photo_figure(meta['photo'], meta['photo_note'], 'lead') + '\n') if meta.get('photo') else ''
    # 何をもとに書いた記事か。栽培の記録ではない記事(集計、郵便)は META の basis に書く
    basis = meta.get('basis') or ('当サイトの<a href="/operator.html">運営者</a>が実際に管理している植物の栽培記録(関東・東京)と、'
                                  '複数の文献・公的データ(USDA耐寒帯など)を参照して作成しました。')
    if meta.get('photo') or '{{photo:' in md:
        basis += '写真は運営者が撮影したものです。'
    body_html = (f'<body>\n{HEADER}\n{bc}\n  <main>\n  <div class="guide-wrap">\n'
                 f'    <section class="guide-hero">\n'
                 f'      <div class="guide-meta"><span class="meta-cat">{meta["category"]}</span>'
                 f'最終更新: {dates["modified"]} / 読了目安: {meta["read_min"]}分</div>\n'
                 f'      <h1>{meta["title"]}</h1>\n'
                 f'      <p style="color:#555;line-height:1.7">{meta["lead"]}</p>\n'
                 f'    </section>\n{lead_photo}{disclosure}{toc_html}\n'
                 f'    <article class="guide-body">\n{body}\n    </article>\n'
                 f'    <section class="affiliate-section" data-guide="{meta["slug"]}"></section>\n'
                 f'    <section class="guide-author">'
                 f'<strong>このガイドについて</strong> — {basis}'
                 f'掲載情報に誤りや改善提案がございましたら <a href="/contact.html">お問い合わせ</a> よりご連絡ください。'
                 f'</section>\n{rel_html}\n  </div>\n  </main>\n{FOOTER}\n'
                 f'  <script src="../affiliate.js?v={sitelib.JS_VERSION}"></script>\n</body>\n</html>')
    return head + '\n' + body_html


def main():
    mods = sitelib.guide_modules()
    if not mods:
        print('No guide content files found.'); return
    os.makedirs(OUT_DIR, exist_ok=True)
    guides_meta = []
    today = sitelib.today_jst()
    book = {}
    if os.path.exists(DATES_FILE):
        with open(DATES_FILE, encoding='utf-8') as f:
            book = json.load(f)['guides']
    for mod in mods:
        meta = mod.META
        md = mod.CONTENT
        related = getattr(mod, 'RELATED', [])
        html = render_guide(meta, md, related, guide_dates(book, meta, md, today))
        out_path = os.path.join(OUT_DIR, f"{meta['slug']}.html")
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(html)
        guides_meta.append(meta)
        print(f"  → guides/{meta['slug']}.html ({len(md)} chars)")

    book = {m['slug']: book[m['slug']] for m in guides_meta}
    with open(DATES_FILE, 'w', encoding='utf-8') as f:
        json.dump({'_note': 'build-guides.py が書く。ガイドの中身のsha1と、公開日・中身が最後に変わった日(2026-12-31)',
                   'guides': dict(sorted(book.items()))}, f, ensure_ascii=False, indent=1)
        f.write('\n')

    # /guides/index.html
    cards = ''
    for m in guides_meta:
        cards += (f'<article class="guide-card"><a href="/guides/{m["slug"]}.html">'
                  f'<span class="gc-cat">{m["category"]}</span>'
                  f'<h2 class="gc-title">{m["title"]}</h2>'
                  f'<p class="gc-lead">{m["lead"]}</p>'
                  f'<span class="gc-meta">{m["read_min"]}分で読める</span>'
                  f'</a></article>')
    head = HEAD.format(title='植物ガイド一覧', description='アガベ・塊根植物・ビザールプランツの育て方や購入時のチェックポイントを解説したガイド記事一覧。',
                       keywords='植物ガイド,アガベ,塊根植物,育て方,即売会', canonical=f'{DOMAIN}/guides/',
                       published=min(r['published'] for r in book.values()),
                       modified=max(r['modified'] for r in book.values()),
                       og_image=share_images({})[0], images=json.dumps(share_images({})[1]), root='../',
                       robots_meta=sitelib.robots_meta(),
                       adsense_head=sitelib.adsense_head(False))
    index_bc = sitelib.breadcrumb_html(
        [sitelib.CRUMB_HOME, ('植物ガイド', None)])
    body_html = f'''<body>
{HEADER}
{index_bc}
  <main>
    <div class="guide-wrap" style="max-width:1200px">
      <section class="guide-hero"><h1>植物ガイド</h1>
      <p style="color:#555;line-height:1.7">アガベ・塊根植物・ビザールプランツの育て方、即売会で失敗しないコツ、品種の見分け方など、現場で得た知見をまとめています。これから始める方も、もっと深く知りたい方もどうぞ。</p>
      </section>

      <div class="guide-index-grid">{cards}</div>
    </div>
  </main>
{FOOTER}
</body>
</html>
'''
    with open(os.path.join(OUT_DIR, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(head + '\n' + body_html)
    print(f"  → guides/index.html ({len(guides_meta)} guides)")


if __name__ == '__main__':
    main()
