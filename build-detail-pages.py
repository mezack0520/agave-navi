#!/usr/bin/env python3
"""
build-detail-pages.py
events.json + templates/detail.html.tmpl → events/*.html

Usage:
  python3 build-detail-pages.py                 # Generate all pages
  python3 build-detail-pages.py --slug foo-2026  # Generate one page
  python3 build-detail-pages.py --dry-run        # Preview without writing
"""

import json
import os
import re
import sys
import argparse
import unicodedata
from datetime import datetime, timedelta
from urllib.parse import quote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scripts'))
import recruitlib
import visitlib
import sitelib
from sitelib import (
    html_escape, compact_date as make_compact_date, normalize_series_name,
    is_vague_venue as _is_vague, WEEKDAYS_JA, slug_hash as _slug_hash,
    date_to_japanese, is_upcoming, list_sort_key, split_ongoing,
    DESC_MIN_CHARS,
)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
EVENTS_JSON = os.path.join(SCRIPT_DIR, 'events.json')
# 拡張子は .tmpl。.html のままだと GitHub Pages がリポジトリごと配信するので、
# 未展開のテンプレートが公開URL(/templates/detail.html)として
# index 対象で生き続ける(2026-09-01に是正)。
TEMPLATE_FILE = os.path.join(SCRIPT_DIR, 'templates', 'detail.html.tmpl')
OUTPUT_DIR = os.path.join(SCRIPT_DIR, 'events')
CSS_VERSION = sitelib.CSS_VERSION
JS_VERSION = sitelib.JS_VERSION

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



def make_date_display_full(ev):
    """sidebar用のフル日時表示を生成"""
    date_str = ev.get('date', '')
    date_end = ev.get('dateEnd', '')
    time_str = ev.get('time', '')

    if not date_str:
        return ev.get('dateDisplay', '未定')

    start_ja = date_to_japanese(date_str)

    if date_end and date_end != date_str:
        try:
            end_dt = datetime.strptime(date_end, '%Y-%m-%d')
            wd = WEEKDAYS_JA[end_dt.weekday()]
            end_display = f'{end_dt.month}月{end_dt.day}日（{wd}）'
            display = f'{start_ja} 〜 {end_display}'
        except ValueError:
            display = start_ja
    else:
        display = start_ja

    if time_str:
        display += f' {time_str}'

    return display


def make_gcal_url(ev):
    """Google Calendar追加URL"""
    name = ev.get('name', '')
    date_str = ev.get('date', '')
    date_end = ev.get('dateEnd', date_str)
    venue = ev.get('venue') or ev.get('location') or ''

    if not date_str:
        return '#'

    start = date_str.replace('-', '')
    # Google Calendar uses exclusive end date
    try:
        end_dt = datetime.strptime(date_end or date_str, '%Y-%m-%d') + timedelta(days=1)
        end = end_dt.strftime('%Y%m%d')
    except ValueError:
        end = start

    name_enc = quote(name)
    venue_enc = quote(venue)
    return f'https://calendar.google.com/calendar/render?action=TEMPLATE&text={name_enc}&dates={start}%2F{end}&location={venue_enc}'

# 「9:00〜16:00」のように1つの時間帯だけを書いた time。日ごとに違う回は当たらない
_ONE_SPAN = re.compile(r'^(\d{1,2}):(\d{2})\s*[〜~\-–]\s*(\d{1,2}):(\d{2})$')


def _name_key(s):
    return re.sub(r'[\s　・（）()「」]+', '', unicodedata.normalize('NFKC', s or '')).lower()


# 説明文に主催の言う店の数がある回。一覧は handle ごとに数えるので、1店で2つ持つ店や2日間の入れ替わりで
# 主催の数と合わない(サンタフェ 82店舗と101)。同じ頁に2つの数を出さない
_SHOP_COUNT = re.compile(r'\d+\s*(?:店舗?|組|社|軒|ブース)')


def make_page_title(ev):
    """検索結果と共有カードに出す題名。名前に会期と場所を足す(2026-12-30)。

    題名は名前だけだった。「花友フェスタ 2027」(28日で表示1,385回・クリック12)に出ていた頁の題名は
    「第10回 花友フェスタ in 幕張メッセ」で、年も日付も無かった。名前にある年・会場・県は繰り返さない。
    """
    name = (ev.get('name') or '').strip()
    label = sitelib.cancel_label(ev)
    if label:
        name = f'【{label}】{name}'
    d = ev.get('date') or ''
    if not d:
        return name
    nk = _name_key(name)
    when = sitelib.span_ja(d, ev.get('dateEnd') or d, year=d[:4] not in nk)
    venue, _addr = sitelib.split_venue(ev)
    pref = (ev.get('prefecture') or '').strip()
    if (not venue or _is_vague(venue) or len(venue) > 18 or _name_key(venue) in nk
            or venue.rstrip('都道府県') in sitelib.PREF_TO_REGION):
        venue = ''
    place = venue
    if pref and pref not in name and pref not in venue:
        place = f'{venue}({pref})' if venue else pref
    return f'{name}｜{when}' + (f' {place}' if place else '')


def make_plain_description(ev):
    """説明文だけ。構造化データの description に入れる"""
    desc = (ev.get('description') or '') + (ev.get('detail') or '')
    return desc[:157] + '...' if len(desc) > 160 else desc


def make_meta_description(ev, shops=0):
    """検索結果と共有カードの説明文。探す人が先に知りたい会期・会場・入場料を頭に置き、説明文を続ける"""
    d = ev.get('date') or ''
    head = ''
    if d and not sitelib.is_cancelled(ev):
        end = ev.get('dateEnd') or d
        when = sitelib.span_ja(d, end)
        time_str = (ev.get('time') or '').strip()
        if _ONE_SPAN.match(time_str):
            when += f' {time_str}'
        venue, _addr = sitelib.split_venue(ev)
        pref = (ev.get('prefecture') or '').strip()
        if not venue or _is_vague(venue):
            place = pref
        else:
            place = venue if not pref or pref in venue else f'{venue}({pref})'
        verb = '開催されました' if end < sitelib.today_jst() else '開催'
        head = f'{when}、{place}で{verb}。' if place else f'{when}に{verb}。'
        admission = (ev.get('admission') or '').strip()
        if sitelib.admission_is_free(admission):
            head += '入場無料。'
        elif admission and len(admission) <= 14:
            head += f'入場料は{admission}。'
        if shops >= VENDOR_MIN:   # 「花友フェスタ 出店者 一覧」のように、出る店を調べる人がいる
            head += f'出店者{shops}店の一覧つき。' if not _SHOP_COUNT.search(ev.get('description') or '') else '出店者の一覧つき。'
        if end >= sitelib.today_jst():   # 整理券や駐車場を調べて来る人に、頁に書いてあると伝える(2026-12-31)
            told = visitlib.topics(ev)
            head += f'{"・".join(told)}の案内あり。' if told else ''
    elif d:
        head = f'{sitelib.span_ja(d, ev.get("dateEnd") or d)}の回は{sitelib.cancel_label(ev)}になりました。'
    text = head + (ev.get('description') or '')
    return text[:157] + '...' if len(text) > 160 else text

def make_instagram_section(ev):
    """Instagram embed section (if instagramPostId exists)"""
    post_id = ev.get('instagramPostId', '')
    ig_url = ev.get('instagramUrl', '')
    if not post_id and not ig_url:
        return ''

    if not post_id and ig_url:
        # 投稿IDをURLから取る。リール(/reel/)とIGTV(/tv/)も投稿として埋め込める。
        # 2026-08-27まで /p/ しか見ておらず、リールのURLだけを持つ回は
        # 埋め込みごと消えていた(plants-garage-market-2026-spring)。
        # return '' で静かに消えるため、頁を見るまで気づけない経路だった。
        import re
        m = re.search(r'/(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)', ig_url)
        if m:
            post_id = m.group(1)
        else:
            return ''

    # 「Instagramで見る」は埋め込んだ投稿へ飛ばす。instagramUrl が別の投稿を指していても使わない。
    # アメプラ(american-and-plants-sano-2026-10)は instagramUrl が出店者募集終了の投稿のまま、
    # アイキャッチの採用で instagramPostId がチラシの投稿になり、埋め込みはチラシ・リンクは募集終了の投稿を
    # 指していた(2026-09-23〜10-11)。監査 instagram_embed_link_mismatch が頁で見る。
    import re
    _m = re.search(r'/(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)', ig_url or '')
    if not ig_url or (_m and _m.group(1) != post_id):
        ig_url = f'https://www.instagram.com/p/{post_id}/'

    return f'''        <div class="detail-section detail-instagram-embed">
          <h2 class="detail-section-title" data-kicker="SNS">Instagram投稿</h2>
          <div class="instagram-embed-wrap">
            <iframe src="https://www.instagram.com/p/{post_id}/embed/" loading="lazy" frameborder="0" scrolling="no" allowtransparency="true" allowfullscreen></iframe>
          </div>
          <p class="instagram-embed-link">{sitelib.ext_link(ig_url, 'Instagramで見る')}</p>
        </div>
'''

_BARE_ADDR = re.compile(r'[市区町村郡][^\s]*?\d+[-−ー]\d+|丁目|番地|字')


def _split_place(raw):
    """JSON-LD の Place 用に (会場名, 住所) へ分ける。

    split_venue と同じ規則(括弧の中が都道府県名で始まるものだけ住所)に
    従う。加えて、残った名前が番地だけの住所だったときは会場名として
    出さず住所側へ回す。「読谷村字上地101-1」を Place.name にすると、
    構造化データが施設名の無い会場を主張することになる。
    """
    raw = (raw or '').strip()
    if not raw:
        return ('', '')
    name, addr = raw, ''
    m = re.search(r'[（(]([^（()）]+)[)）]\s*$', raw)
    if m and any(m.group(1).strip().startswith(p)
                 for p in sitelib.PREF_TO_REGION):
        name, addr = raw[:m.start()].strip(), m.group(1).strip()
    if name and _BARE_ADDR.search(name):
        addr = f'{name} {addr}'.strip() if addr else name
        name = ''
    return (name, addr)


def make_venue_value(ev):
    """スペック表の会場欄。会場名と住所を2行に分ける。"""
    name, addr = sitelib.split_venue(ev)
    if not name or _is_vague(name):
        return _venue_placeholder(ev)
    out = html_escape(name)
    if addr:
        out += f'<span class="venue-addr">{html_escape(addr)}</span>'
    return out


def make_venue_map(ev):
    """会場の地図。**会場欄のすぐ下に置く。**

    以前はページの下のほうに ACCESS の節として置いていた。
    会場名を読んだ人がいちばん知りたいのは「どこ」なので、
    その場で見せる(2026-09-08 指摘)。

    mapQuery が無ければ 会場名+都道府県 で引く。収集で入った回は
    mapQuery を持たないことが多く、それで地図が消えていた。
    """
    map_query = (ev.get('mapQuery') or '').strip()
    venue_name = (ev.get('location') or ev.get('venue') or '').strip()
    pref = (ev.get('prefecture') or '').strip()
    if not map_query and venue_name and not _is_vague(venue_name):
        map_query = f'{venue_name} {pref}'.strip()
    if not map_query:
        return ''

    # 所在を地図の上に文字でも出していたが、会場欄に住所が入っている回では
    # 同じ住所が2行に並んだ(2026-09-08 指摘)。会場欄と地図で足りている。
    q = quote(map_query)
    where = ''
    # 「マップで開く」は埋め込み自身が左上に出すので足さない。
    # 二重に出しても行き先は同じ(2026-08 の判断を踏襲)。
    return f'''          <div class="venue-map">
            {where}<iframe src="https://www.google.com/maps?q={q}&output=embed" width="100%" height="300" style="border:0;" allowfullscreen="" loading="lazy" referrerpolicy="no-referrer-when-downgrade" title="会場の地図"></iframe>
          </div>
'''


def make_hero_section(ev):
    """Hero: imageUrl があれば画像、無ければ日付タイポグラフィのヒーロー(モノクロ)。"""
    img = ev.get('imageUrl', '')
    if not img:
        return ''
    name = ev.get('name', '')
    alt = html_escape(name) if name else ''
    # 自サイトに置いた画像は正方形にそろえてある(eyecatchlib.save_image)。先に場所を取っておかないと、
    # 画像が届いたときに日時と会場の表が下へ飛ぶ(スマホで測って CLS 0.23。2026-12-31)
    box = ' style="aspect-ratio:1/1"' if img.startswith('https://agave-navi.com/images/events/') else ''
    light = sitelib.thumb_url(img, large=True)
    src = f'<source type="image/webp" srcset="{light}">' if light != img else ''
    return f'''    <div class="detail-hero">
      <picture>{src}<img src="{img}" alt="{alt}" class="detail-hero-img"{box} fetchpriority="high" decoding="async" referrerpolicy="no-referrer" onerror="this.closest('.detail-hero').style.display='none'"></picture>
    </div>
'''



def make_access_row(ev):
    """アクセスの行。主催の案内があればそれ、無ければ会場の台帳から最寄り駅までの直線距離(2026-12-31)"""
    access = (ev.get('access') or '').strip() or sitelib.station_text(ev)
    if not access:
        return ''
    return f'''          <div class="info-row">
            <span class="info-label">{icon('train')}アクセス</span>
            <span class="info-value">{html_escape(access)}</span>
          </div>'''


def make_og_image(ev):
    """og:image。横長の画像(build-og.py)があればそれ、無ければ告知画像、それも無ければサイト共通"""
    return sitelib.og_url(ev) or ev.get('imageUrl') or 'https://agave-navi.com/images/ogp-default.jpg'


def make_og_size(ev):
    """横長の画像の大きさ。書いておくと、初めて共有された投稿でも大きく出る"""
    return ('  <meta property="og:image:width" content="1200">\n'
            '  <meta property="og:image:height" content="675">\n') if sitelib.og_url(ev) else ''


def make_share_section(ev):
    """リンクのコピー。

    X と LINE のボタンは外した(2026-09-08)。**押された回数は
    測っていないので「使われていない」とは言えない。**
    分かっているのは、5つ並べるとスマホで1行に収まらないこと。
    リンクをコピーできれば貼り先は本人が選べるので、
    行きたい・カレンダー・コピーの3つに絞った。
    必要になったらここに戻す。
    """
    slug = ev.get('slug', '') or ''
    page_url = f'https://agave-navi.com/events/{slug}.html'
    return f'''        <div class="detail-share">
          <button class="share-btn share-copy" type="button" onclick="(function(b){{const u='{page_url}';navigator.clipboard.writeText(u).then(()=>{{const o=b.querySelector('span').textContent;b.querySelector('span').textContent='コピー済';setTimeout(()=>b.querySelector('span').textContent=o,1500);}});}})(this);" aria-label="リンクをコピー">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
            <span>コピー</span>
          </button>
        </div>
'''


def make_tags_csv(ev):
    return ','.join(ev.get('tags', []) or [])


NOINDEX_EVENT_SLUGS = []  # フルビルド時に収集し sitemap 用 manifest に出力


def _is_thin_event(ev):
    """有用性の低い(薄い)イベント判定: 出典(url/sourceUrl)無し、または出典があっても
    実質情報(time / imageUrl / 説明が sitelib.DESC_MIN_CHARS 字以上)が無いものは
    noindex 対象(AdSense低品質対策)。閾値は audit.py の is_thin と同じ定数を見る。"""
    desc = ev.get('description') or ''
    has_src = bool((ev.get('url') or '').strip()) or bool((ev.get('sourceUrl') or '').strip())
    has_substance = (bool((ev.get('time') or '').strip())
                     or bool((ev.get('imageUrl') or '').strip())
                     or len(desc) >= DESC_MIN_CHARS)
    return not (has_src and has_substance)


def make_prefecture_row(ev):
    """会場名が出せない回に都道府県の行を足す。
    スペック表には都道府県の行が無いため、会場欄を「記録なし」にすると
    地理情報が完全に消えてしまう(2026-08-13)。"""
    venue = (ev.get('venue') or ev.get('location') or '').strip()
    if venue and not _is_vague(venue):
        return ''
    pref = (ev.get('prefecture') or '').strip() or (ev.get('region') or '').strip()
    if not pref:
        return ''
    return ('\n          <div class="info-row">'
            '\n            <span class="info-label">地域</span>'
            f'\n            <span class="info-value">{html_escape(pref)}</span>'
            '\n          </div>')


def _venue_placeholder(ev):
    """会場が無いときの表示。終了済みに「会場未定」は誤り(未定=これから決まる)。
    終わった回で会場が分からないものは記録が無いだけなので「記録なし」と出す。"""
    end = (ev.get('dateEnd') or ev.get('date') or '')
    today = sitelib.today_jst()
    if end and end < today:
        return '記録なし'
    return '会場未定'


def make_cancel_notice(ev):
    """中止・延期の告知。概要より前に置く。

    削除ではなく中止として残す方針(listing-policy.json の cancelledOrPostponed)。
    消すとURLが404になり、共有リンクやブックマークを踏んだ人には何も伝わらない。
    「◯◯ 中止」で検索して来た人に答えるのが一覧サイトの役目。
    """
    if not sitelib.is_cancelled(ev):
        return ''
    label = sitelib.cancel_label(ev)
    reason = (ev.get('cancelReason') or '').strip()
    on = (ev.get('cancelledOn') or '').strip()
    notice = (ev.get('cancelNoticeUrl') or ev.get('sourceUrl')
              or ev.get('url') or '').strip()
    lines = [f'<span class="notice-head">この回は{html_escape(label)}になりました</span>']
    body = []
    if reason:
        body.append(f'理由: {html_escape(reason)}')
    if on:
        body.append(f'主催者の告知: {html_escape(sitelib.date_to_japanese(on))}')
    if body:
        lines.append('<p>' + ' / '.join(body) + '</p>')
    if notice:
        lines.append('<p>'
                     + sitelib.ext_link(notice, '主催者の告知を見る')
                     + '</p>')
    lines.append('<p>最新の情報は主催者の発表をご確認ください。</p>')
    return ('        <div class="event-notice-cancelled">\n          '
            + '\n          '.join(lines) + '\n        </div>')


def make_reschedule_notice(ev):
    """日程を変えた回の告知。中止の告知と同じ位置(概要より前)に置く(2026-10-25)。

    URL は変えないので、当初の日付で共有されたリンクやブックマークから来る人がいる。
    説明文の中ほどに「当初10月25日の予定だったが」と書くだけでは見落とす。
    """
    prev = sitelib.previous_start_date(ev)
    if not prev or sitelib.is_cancelled(ev):
        return ''
    new = date_to_japanese(ev.get('date', ''))
    end = ev.get('dateEnd') or ''
    if end and end != ev.get('date'):
        new += ' 〜 ' + date_to_japanese(end)
    notice = (ev.get('sourceUrl') or ev.get('url') or '').strip()
    lines = ['<span class="notice-head">日程が変わりました</span>',
             f'<p>当初 {html_escape(date_to_japanese(prev))} → {html_escape(new)}</p>']
    if notice:
        lines.append('<p>' + sitelib.ext_link(notice, '主催者の告知を見る') + '</p>')
    return ('        <div class="event-notice-rescheduled">\n          '
            + '\n          '.join(lines) + '\n        </div>')


def make_affiliate_block(ev):
    """アフィリエイト枠。出典(url/sourceUrl)がある回には出す。

    中止の回には出さない。中止の告知のすぐ下に買い物の導線があるのは
    体裁が悪いし、来場を前提にした「当日の持ち物」の枠なので文脈も合わない。

    2026-07-30まではAdSense審査を意識して「薄い」判定の回を除外していたが、
    審査を断念したため条件を緩めた。出典があれば実在が確認できたイベントであり、
    説明文の長さで収益動線を落とす理由はない。
    出典がまったく無い回(アーカイブの49件)だけ除外する。

    植物の即売が無い回(plantSale=False)にも出さない。枠の見出しが
    「株を持ち帰る前に揃えるもの」で、鉢・用土・その月の管理用品を並べる。
    **株を持ち帰らない回に出すと、書いてあることが嘘になる。**
    2026-09-21 に artworkShows を『売るか』から『主題か』へ改め、
    植物を売らない作品展が載るようになったので必要になった
    (植トゥザ・フューチャー2026 が初例)。"""
    if sitelib.is_cancelled(ev):
        return ''
    if ev.get('plantSale') is False:
        return ''
    if not ((ev.get('url') or '').strip() or (ev.get('sourceUrl') or '').strip()):
        return ''
    tags = make_tags_csv(ev)
    return (f'        <section class="affiliate-section" data-tags="{tags}"></section>')


def make_robots_meta(ev):
    """終了30日超 または 有用性の低い(薄い)イベントには noindex を付与。"""
    from datetime import datetime, timedelta
    noindex = False
    end = ev.get('dateEnd') or ev.get('date') or ''
    if end:
        try:
            if datetime.strptime(end, '%Y-%m-%d') < datetime.strptime(
                    sitelib.today_jst(), '%Y-%m-%d') - timedelta(days=30):
                noindex = True
        except ValueError:
            pass
    if _is_thin_event(ev):
        noindex = True
    if noindex:
        slug = ev.get('slug')
        if slug and slug not in NOINDEX_EVENT_SLUGS:
            NOINDEX_EVENT_SLUGS.append(slug)
        return sitelib.robots_content(noindex=True)
    return sitelib.robots_content()


def breadcrumb_items(ev):
    """パンくずの項目。表示とJSON-LDの両方がここから作られる。

    以前は表示用・LD用・位置番号用の3関数に分かれていて、
    片方だけ直すと食い違った。根っこの呼び名も「ホーム」のままで、
    トップの絞り込みの現在地「全国」と割れていた(2026-09-08 指摘)。
    """
    items = [sitelib.CRUMB_ROOT]
    region = (ev.get('region') or '').strip()
    pref = (ev.get('prefecture') or '').strip()
    # 表示も構造化データも実在する地域・県の頁。県の頁には隣の県へ移るチップがある
    # (sitelib.area_crumb_html)。09-10〜11-18 は表示だけトップの絞り込みに向けていて、
    # 評価が地域・県の頁に渡っていなかった(sitelib.crumb_parts)。
    # 47県・9地域とも generate-landing-pages.py が全イベントから作るので、
    # 詳細ページがある回の県・地域の頁は必ず存在する。
    if region:
        items.append((region, f'/region/{sitelib.region_slug(region)}/'))
    if pref:
        items.append((pref, f'/pref/{sitelib.pref_slug(pref)}/'))
    items.append((ev.get('name') or '', None))
    return items


def make_event_jsonld(ev):
    """schema.org Event JSON-LD. Skip entirely if no date (avoid invalid empty startDate)."""
    if not ev.get('date'):
        return ''
    from datetime import datetime, timedelta
    text = sitelib.json_text
    name = text(ev.get('name', ''))
    date = ev.get('date', '')
    end = ev.get('dateEnd') or date
    _raw_venue = (ev.get('venue') or ev.get('location') or '').strip()
    # 都道府県名・「調整中」等は会場名ではない。Place.name に入れると
    # 構造化データが誤った施設を指すため、その場合は名前を持たせない。
    _raw_venue = _raw_venue if not _is_vague(_raw_venue) else ''
    # Place.name は会場の名前であって住所ではない。住所は PostalAddress 側に
    # 置き場がある。events.json の location は「会場名（都道府県…住所）」の形で
    # 住所を括弧に入れて1つの文字列で持つので、生のまま入れると
    # リッチリザルトの会場欄が括弧ごと出る。表示側(make_venue_value)は
    # split_venue で既に分けており、ここだけ分けていなかった(2026-09-14)。
    _vname, _vaddr = _split_place(_raw_venue)
    # venue を会場名だけにした回(2026-09 以降の形)は、住所が location にしか無い。表に出している住所を渡す。
    # 2026-12-31 まで検索に出る368枚のうち320枚で、頁には出ている住所が抜けていた
    _vaddr = sitelib.split_venue(ev)[1] or _vaddr
    venue = text(_vname)
    # 空文字の name を出すと、構造化データ上「名前が空の会場」を主張することになる。
    # 会場が分からない回はキーごと省く。
    venue_name_field = f'\n      "name": "{venue}",' if venue else ''
    street_field = (f'\n        "streetAddress": "{text(_vaddr)}",'
                    if _vaddr else '')
    _g = sitelib.geo_of(ev)
    geo_field = (f',\n      "geo": {{\n        "@type": "GeoCoordinates",\n        "latitude": {_g["lat"]},\n'
                 f'        "longitude": {_g["lng"]}\n      }}' if _g else '')
    pref = ev.get('prefecture', '') or ev.get('region', '')
    desc = text(make_plain_description(ev))
    # 横長の画像と告知画像の両方を渡す。Google は出す場所の形に合うほうを選ぶ
    images = [u.replace('"', '&quot;') for u in (sitelib.og_url(ev), ev.get('imageUrl') or '') if u]
    image_field = f',\n    "image": {json.dumps(images[0] if len(images) == 1 else images)}' if images else ''
    # eventStatus の対応表は sitelib が単一情報源(一覧の ItemList と同じ表)
    schema_status = sitelib.schema_event_status(ev)
    # 日程を変えた回は当初の開始日も出す。Google は EventRescheduled とだけ組ませる
    prev_start = sitelib.previous_start_date(ev)
    prev_field = f',\n    "previousStartDate": "{prev_start}"' if prev_start else ''
    # 開場と終了の時刻。1つの時間帯だけが書かれた回に限る(日ごとに違う回で初日の時刻を全日の時刻にしない)
    _t = _ONE_SPAN.match((ev.get('time') or '').strip())
    t_from = f'T{int(_t.group(1)):02d}:{_t.group(2)}:00+09:00' if _t else ''
    t_to = f'T{int(_t.group(3)):02d}:{_t.group(4)}:00+09:00' if _t else ''
    # 主催。2026-12-30 まで回の名前を主催名として入れていた(全頁)。分からない回はキーごと省く
    _oh = sitelib.organizer_key(ev)
    _on = str(ev.get('organizer') or '').strip()
    if not _on and _oh in ORGANIZER_PAGES:
        _on = ORGANIZER_PAGES[_oh]['name']
    organizer_field = ''
    if _on and not _on.startswith('@'):
        _ou = f',\n      "url": "https://www.instagram.com/{_oh}/"' if _oh else ''
        organizer_field = (f',\n    "organizer": {{\n      "@type": "Organization",\n'
                           f'      "name": "{text(_on)}"{_ou}\n    }}')
    # offers (admission)
    admission = (ev.get('admission') or '').strip()
    offers_field = ''
    if admission:
        # 但し書きの「無料」に引っかからせない。判定は sitelib が単一情報源。
        # 素の `'無料' in admission` だと「一般入場無料(先行入場はチケット制)」が
        # price="0" の Offer になり、リッチリザルトが「無料」と申告する(2026-09-05)。
        is_free = sitelib.admission_is_free(admission)
        # 価格抽出 (例: '500円', '1,000円', '前売¥1,600')
        import re as _re
        price_match = _re.search(r'(\d{1,3}(?:,\d{3})*|\d+)\s*円', admission)
        price = price_match.group(1).replace(',', '') if price_match else ('0' if is_free else '')
        if price or is_free:
            avail_url = f'https://agave-navi.com/events/{ev.get("slug","")}.html'
            offers_field = (
                f',\n    "offers": {{\n'
                f'      "@type": "Offer",\n'
                f'      "price": "{price or 0}",\n'
                f'      "priceCurrency": "JPY",\n'
                f'      "availability": "https://schema.org/InStock",\n'
                f'      "url": "{avail_url}"\n'
                f'    }}'
            )
    return f'''  <script type="application/ld+json">
  {{
    "@context": "https://schema.org",
    "@type": "Event",
    "name": "{name}",
    "startDate": "{date}{t_from}",
    "endDate": "{end}{t_to}"{prev_field}{image_field},
    "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
    "eventStatus": "https://schema.org/{schema_status}",
    "location": {{
      "@type": "Place",{venue_name_field}
      "address": {{
        "@type": "PostalAddress",{street_field}
        "addressRegion": "{pref}",
        "addressCountry": "JP"
      }}{geo_field}
    }}{offers_field},
    "description": "{desc}"{organizer_field}
  }}
  </script>'''

def official_link_items(ev):
    """公式情報の行に出す (URL, 種別, 表示文字)。

    脚注の「出典」もこれを見て、行に出したURLは繰り返さない。
    同じリンクが同じページに2回出ていた(2026-09-08 指摘)。
    """
    items, seen_kinds, seen_urls = [], set(), set()
    has_ig_embed = bool(ev.get('instagramPostId') or ev.get('instagramUrl'))

    def add(url, field):
        u = (url or '').strip()
        if not u or u in seen_urls:
            return
        kind, text = sitelib.link_kind(u, field)
        if not kind or kind in seen_kinds:
            return
        # 本文にInstagramの埋め込みが出る回は、同じ投稿への行を重ねない
        if kind == 'Instagram' and has_ig_embed and text == 'この回の告知':
            return
        seen_urls.add(u)
        seen_kinds.add(kind)
        items.append((u, kind, text))

    add(ev.get('url'), 'url')
    add(ev.get('sourceUrl'), 'sourceUrl')
    add(ev.get('instagramUrl'), 'instagramUrl')

    if not items and not has_ig_embed:
        name = ev.get('name', '')
        if name:
            venue = ev.get('venue') or ev.get('location') or ''
            q = quote(f'{name} {venue} 2026'.strip())
            items.append((f'https://www.google.com/search?q={q}', '検索',
                          'Googleで探す'))
    return items


ORGANIZER_PAGES = {}   # main() が sitelib.organizer_pages で埋める


def make_official_links_rows(ev):
    """公式情報の行。ラベルに種別、値に行き先を出す。

    以前は全部の行のラベルが「リンク」で、値のほうに
    「Instagram投稿」「関連サイト」と書いていた。読む順が逆だった。
    「関連サイト」は関係が曖昧で何も伝わらないのでやめた
    (2026-09-08 指摘)。種別と文字は sitelib.link_kind が唯一の持ち主。
    """
    rows = []
    # 主催の行(2026-11-09)。掲載が2件以上の主催は、主催の頁へ内部リンクで渡す
    _oh = sitelib.organizer_key(ev)
    _on = str(ev.get('organizer') or '').strip()
    if _oh in ORGANIZER_PAGES:
        _label = html_escape(ORGANIZER_PAGES[_oh]['name'])
        rows.append(
            f'          <div class="info-row">\n'
            f'            <span class="info-label">主催</span>\n'
            f'            <span class="info-value"><a href="{sitelib.organizer_page_url(_oh)}">'
            f'{_label}の開催一覧({len(ORGANIZER_PAGES[_oh]["events"])}件)</a></span>\n'
            f'          </div>')
    elif _on:
        rows.append(
            f'          <div class="info-row">\n'
            f'            <span class="info-label">主催</span>\n'
            f'            <span class="info-value">{html_escape(_on)}</span>\n'
            f'          </div>')
    # 出店者を募集しているあいだだけ出す(2026-12-31)。締切を過ぎると翌朝のビルドで消える
    _rc = recruitlib.recruit_of(ev)
    if _rc:
        _by = _rc.get('due')
        rows.append(
            '          <div class="info-row">\n'
            '            <span class="info-label">出店</span>\n'
            '            <span class="info-value">出店者を募集中'
            + (f'(締切 {int(_by[5:7])}月{int(_by[8:])}日)' if _by else '')
            + f'<br>{sitelib.ext_link(_rc["url"], "主催の募集を見る")}<br><a href="/recruit/">募集中のイベント一覧</a></span>\n'
            '          </div>')
    for u, kind, text in official_link_items(ev):
        rows.append(
            f'          <div class="info-row">\n'
            f'            <span class="info-label">{html_escape(kind)}</span>\n'
            f'            <span class="info-value">'
            f'{sitelib.ext_link(u, text)}</span>\n'
            f'          </div>'
        )
    return '\n'.join(rows)


def make_admission_row(ev):
    """Admission info row"""
    admission = ev.get('admission', '')
    if not admission:
        return ''
    return f'''          <div class="info-row">
            <span class="info-label">{icon('ticket')}入場料</span>
            <span class="info-value">{admission}</span>
          </div>'''

def make_time_row(ev):
    """Time info row。日時行(dateDisplayFull)に時間が含まれるケースでは重複するため出さない。"""
    time_str = ev.get('time', '')
    if not time_str:
        return ''
    if ev.get('date'):
        return ''  # dateがあればmake_date_display_fullがtimeを含む
    return f'''          <div class="info-row">
            <span class="info-label">{icon('clock')}時間</span>
            <span class="info-value">{time_str}</span>
          </div>'''



# ---------------------------------------------------------------------------
# Main build
# ---------------------------------------------------------------------------

def build_page(template, ev, ctx):
    """Generate one detail page from template + event data"""
    slug = ev.get('slug', '')
    name = ev.get('name', '')
    date = ev.get('date', '')
    date_end = ev.get('dateEnd', '')
    region = ev.get('region', '')
    prefecture = ev.get('prefecture', region)
    venue = ev.get('venue') or ev.get('location') or ''
    # 1回だけ呼ぶ。NOINDEX_EVENT_SLUGS に積む副作用があるので二度呼ばない。
    # 広告のタグもこの判定に従う(noindex の頁には出さない)。
    robots = make_robots_meta(ev)

    replacements = {
        '{{slug}}': slug,
        '{{name}}': html_escape(name),
        '{{date}}': date,
        '{{dateEnd}}': date_end,
        '{{dateDisplayFull}}': make_date_display_full(ev),
        '{{regionTitle}}': html_escape(sitelib.REGION_TITLE.get(region, region)),
        '{{regionUrl}}': f'/region/{sitelib.region_slug(region)}/' if region else '/',
        '{{venue}}': make_venue_value(ev),
        '{{prefectureRow}}': make_prefecture_row(ev),
        '{{description}}': html_escape(ev.get('description', '')),
        '{{detailText}}': f"          <p>{html_escape(ev['detail'])}</p>" if ev.get('detail') else '',
        '{{visitSection}}': make_visit_section(ev, ctx),
        '{{metaDescription}}': html_escape(make_meta_description(ev, len((ctx['vendors'].get(slug) or {}).get('shops') or ()))),
        '{{pageTitle}}': html_escape(make_page_title(ev)),
        # gcalUrl は {{gcalButton}} に取り込んだ(2026-09-08)。
        # 中止の回はカウントダウンを出さない。「あと14日」は開催を約束する表示。
        # カレンダー登録も出さない。中止の予定を人の予定表に入れさせない
        '{{cancelledAttr}}': (' data-cancelled="1"' if sitelib.is_cancelled(ev) else ''),
        '{{gcalButton}}': ('' if sitelib.is_cancelled(ev) else
                           f'        <a href="{make_gcal_url(ev)}" target="_blank"'
                           f' rel="noopener" class="gcal-btn">'
                           f'<svg viewBox="0 0 24 24" fill="none"'
                           f' stroke="currentColor" stroke-width="2">'
                           f'<rect x="3" y="4" width="18" height="18" rx="2"/>'
                           f'<line x1="3" y1="10" x2="21" y2="10"/>'
                           f'<line x1="8" y1="2" x2="8" y2="6"/>'
                           f'<line x1="16" y1="2" x2="16" y2="6"/></svg>'
                           f'カレンダー</a>'),
        '{{cssVersion}}': CSS_VERSION,
        '{{jsVersion}}': JS_VERSION,
        '{{heroSection}}': make_hero_section(ev),
        '{{eventJsonLd}}': make_event_jsonld(ev),
        '{{accessRow}}': make_access_row(ev),
        '{{robotsMeta}}': robots,
        '{{officialLinksRows}}': make_official_links_rows(ev),
        '{{ogImage}}': make_og_image(ev),
        '{{ogImageSize}}': make_og_size(ev),
        '{{shareSection}}': make_share_section(ev),
        '{{instagramSection}}': make_instagram_section(ev),
        '{{venueMap}}': make_venue_map(ev),
        '{{admissionRow}}': make_admission_row(ev),
        '{{timeRow}}': make_time_row(ev),
        '{{vendorSection}}': make_vendor_section(ev, ctx),
        '{{nearbyEvents}}': make_nearby_events(ev, ctx),
        '{{enrichedContent}}': make_enriched_content(ev, ctx),
        '{{relatedGuides}}': make_related_guides(ev),
        '{{siteHeader}}': sitelib.site_header(),
        '{{correctionNote}}': sitelib.correction_note('/'),
        '{{breadcrumb}}': sitelib.breadcrumb_html(breadcrumb_items(ev)),
        '{{breadcrumbJsonLd}}': sitelib.crumb_jsonld(breadcrumb_items(ev)),
        '{{affiliateBlock}}': make_affiliate_block(ev),
        '{{cancelNotice}}': make_cancel_notice(ev) or make_reschedule_notice(ev),
        '{{heroMetaNote}}': make_hero_meta_note(ev),
        '{{primaryCategory}}': html_escape(detect_primary_category(ev)),
        '{{weatherRow}}': make_weather_row(ev, ctx),
        '{{siteFooter}}': sitelib.site_footer(),
        '{{analyticsHead}}': sitelib.analytics_head('noindex' in robots),
    }

    html = template
    for key, value in replacements.items():
        html = html.replace(key, value)

    return html




def make_hero_meta_note(ev):
    """最終更新と出典を脚注1行にまとめる。about.html で参照元と最終更新日の明記を
    掲載方針としているため、表から外しても情報自体は必ず残す。
    片方が欠けても区切り文字が浮かないよう、ここで組み立てる。"""
    parts = []

    last = ev.get('updatedAt') or ev.get('enrichedAt') or ev.get('addedDate')
    if last:
        try:
            from datetime import datetime as _dt
            dt = _dt.strptime(last[:10], '%Y-%m-%d')
            disp = f'{dt.year}年{dt.month}月{dt.day}日'
        except (ValueError, TypeError):
            disp = str(last)
        parts.append(f'最終更新 {html_escape(disp)}')

    # 出典の優先順は url → dataSource → 主催者のSNS → スタッフ収集情報。
    # 2026-09-07 に dataSource を読むようにしたが、見ていたのはそこまでで、
    # **sourceUrl / instagramUrl しか持たない回は素通しだった**(2026-09-08)。
    # 主催者本人の投稿を同じ頁に埋め込んでおきながら、脚注は
    # 「出典 スタッフ収集情報」と名乗っていた回が24件あった。
    # 09-07 に直したのと同じ嘘で、経路が違うだけ。
    # 検査は audit.source_label_understated。
    url = (ev.get('url') or '').strip()
    src_text = (ev.get('dataSource') or '').strip()
    if not url and not src_text:
        # 投稿URL(その回の告知)をアカウントURLより先に採る
        url = ((ev.get('instagramUrl') or '').strip()
               or (ev.get('sourceUrl') or '').strip())
    if url:
        # 表の行に同じURLが出ているなら繰り返さない。
        # 「Instagram この回の告知」の下に「出典 Instagram」が続いていた
        # (2026-09-08 指摘)。脚注に残す値打ちがあるのは最終更新と、
        # 画像を自分のドメインから配っているときの画像の出どころ。
        _shown = {u for u, _k, _t in official_link_items(ev)}
        if url not in _shown:
            # 表記は sitelib.link_kind が唯一の持ち主。ここで
            # 「公式Instagram」と別名を作ると、表の行と脚注で呼び名が割れる
            kind, _t = sitelib.link_kind(url, 'url' if ev.get('url') else None)
            parts.append('出典 ' + sitelib.ext_link(url, kind))
    else:
        # dataSource は出所を人間語で持つ(例: 主催者からの掲載申請)。
        # url が無い回をすべて「スタッフ収集情報」と名乗ると、
        # 主催者本人から受け取った回まで自社収集だと偽ることになる。
        # 2026-09-07 まで実際にそうなっていた(agave-popup-market-nagoya-2026-07)。
        parts.append('出典 ' + html_escape(src_text) if src_text
                     else '出典 スタッフ収集情報')

    # 自サイトに置いたアイキャッチは、取得元を明示する。
    # 他人の告知画像を複製して自分のドメインから配っているので、
    # どこから来たかを黙っておくのは筋が通らない(2026-09-08)。
    isrc = (ev.get('imageSource') or '').strip()
    if isrc and (ev.get('imageUrl') or '').startswith('https://agave-navi.com/images/events/'):
        parts.append('画像 ' + sitelib.ext_link(isrc, '主催者の告知より'))

    if not parts:
        return ''
    return ('<p class="eh-meta-note">' + '<span class="ehm-sep">/</span>'.join(parts)
            + '</p>')


# ---------------------------------------------------------------------------
# 本文の下に続く節
# ---------------------------------------------------------------------------
# 設計方針 (2026-12-30 改修): どの頁でも同じ文を置かない。節は events.json の実データから作る
# 近くのイベント・開催履歴・同じ会場の回と、ガイドへのリンクだけ。


# 詳細頁から貼るガイド。題名と分類は guides_content の META から取る(2026-10-26)。
# 手で写した表だったころ、題名がずれ(pest-treatment)、後から足したガイドが
# 載らず(用語集・年間カレンダー)、塊根の分類名が events.json のタグ(塊根植物)と違う
# 「コーデックス」だったため、タグの一致による加点が一度も効いていなかった。
# detail_cat は詳細頁の関連付けにだけ使う分類で、無ければ category。
GUIDE_LINKS = [(m.META['slug'] + '.html', m.META['title'],
                m.META.get('detail_cat') or m.META['category'])
               for m in sitelib.guide_modules()]

def detect_primary_category(ev):
    """tags から催しの形を1つ決める。見出しの上の札に出す"""
    tags = ev.get('tags') or []
    priority = [
        ('大型イベント', '大型イベント'), ('大型', '大型イベント'),
        ('展示販売会', '展示販売会'), ('展示会', '展示会'),
        ('講演', '講演'), ('マルシェ', 'マルシェ'), ('即売会', '即売会'),
    ]
    for tag, key in priority:
        if tag in tags:
            return key
    return '即売会'


# --- シリーズ開催履歴 (同名イベントの過去回・別回) ---




def make_chip_date(e, today):
    """カードの日付列(HTML)。範囲は2行に整形して中途半端な折返しを防ぐ。
    当年: "7.12" / "7.25(–26)" 、他年: 年を1行目に。"""
    d = e.get('date') or ''
    if not d:
        return '未定'
    de = e.get('dateEnd') or d
    cur_year = today[:4]
    lines = []
    if d[:4] != cur_year:
        lines.append(d[:4])
    main = f"{int(d[5:7])}.{int(d[8:10])}"
    if de and de != d:
        to = f"–{int(de[8:10])}" if de[5:7] == d[5:7] else f"–{int(de[5:7])}.{int(de[8:10])}"
        lines.append(main)
        lines.append(f'<span class="mc-to">{to}</span>')
    else:
        lines.append(main)
    return '<span class="mc-l">' + '</span><span class="mc-l">'.join(lines) + '</span>' 

def make_mini_card(e, today, show_place=True):
    """開催の記録に出す、文字だけの行。show_place=False は会場の節(どの行も同じ会場)で使う"""
    dd = make_chip_date(e, today)
    place = e.get('prefecture') or e.get('region') or ''
    venue = e.get('location') or e.get('venue') or ''
    venue = '' if _is_vague(venue) or venue == place else sitelib.venue_display(venue)
    meta = ' / '.join(x for x in [place, venue] if x) if show_place else ''
    d_end = e.get('dateEnd') or e.get('date') or ''
    ended = bool(d_end) and d_end < today
    state = '<span class="mc-state">終了</span>' if ended else ''
    meta_html = f'<span class="mc-meta">{html_escape(meta)}</span>' if meta else ''
    return (f'<a class="mini-card{" is-ended" if ended else ""}" href="/events/{e["slug"]}.html">'
            f'<span class="mc-date">{dd}</span>'
            f'<span class="mc-body"><span class="mc-name">{html_escape(e.get("name",""))}</span>{meta_html}</span>'
            f'{state}</a>')

SERIES_MAX = 6
VENUE_MAX = 5


def series_picks(ev, siblings, today, limit=SERIES_MAX):
    """同じシリーズ・同じ会場の回から出す分。これからの回はこの回に日が近いものを日付順に、終わった回は新しい順に(2026-12-31)。

    それまでは日付の遅い順で切っていて、全国を回る催し(多肉フェスティバルは70件超)の1月の頁に5月の回だけが並んでいた"""
    from datetime import date as _d
    base = _d.fromisoformat(max(ev.get('date') or today, today))
    dated = [e for e in siblings if e.get('date')]
    up = sorted((e for e in dated if (e.get('dateEnd') or e['date']) >= today),
                key=lambda e: (abs((_d.fromisoformat(e['date']) - base).days), e['date']))
    past = sorted((e for e in dated if (e.get('dateEnd') or e['date']) < today), key=lambda e: e['date'], reverse=True)
    up = sorted(up[:limit - min(len(past), 2)], key=lambda e: e['date'])
    return up + past[:limit - len(up)]


def series_events(ev, ctx):
    """(見出し, 英字, 回)。名前で束ねられなければ、同じ主催の別の回にする(2026-12-31)"""
    key = normalize_series_name(ev.get('name'))
    same = [e for e in ctx['series'].get(key, []) if e['slug'] != ev.get('slug')] if len(key) >= 4 else []
    if same:
        return 'このイベントの開催履歴・関連回', 'SERIES', series_picks(ev, same, ctx['today'])
    same = [e for e in (ORGANIZER_PAGES.get(sitelib.organizer_key(ev)) or {}).get('events') or ()
            if e['slug'] != ev.get('slug') and not sitelib.is_cancelled(e)]
    return '同じ主催のイベント', 'ORGANIZER', series_picks(ev, same, ctx['today'])


def mini_section(title, kicker, events, today, tail='', show_place=True):
    cards = ''.join(make_mini_card(e, today, show_place=show_place) for e in events)
    return (
        f'        <div class="detail-section">\n'
        f'          <h2 class="detail-section-title" data-kicker="{kicker}">{html_escape(title)}</h2>\n'
        f'          <div class="mini-grid">{cards}</div>\n'
        f'{tail}'
        f'        </div>\n'
    )


# --- 当日の案内 ---

def make_visit_section(ev, ctx):
    """入場・支払い・駐車場・雨天など、主催の告知にある当日のこと(2026-12-31)。書き方は visitlib.py"""
    rows = visitlib.rows(ev)
    if not rows or sitelib.is_cancelled(ev):
        return ''
    v = ev['visit']
    on = v.get('on') or ''
    when = f'{int(on[5:7])}月{int(on[8:10])}日の投稿' if on else '告知'
    ended = (ev.get('dateEnd') or ev.get('date') or '') < ctx['today']
    body = ''.join(f'<div class="info-row"><span class="info-label">{k}</span><span class="info-value">{html_escape(t)}</span></div>'
                   for k, t in rows)
    return ('        <div class="detail-section">\n'
            '          <h2 class="detail-section-title" data-kicker="VISIT">当日の案内</h2>\n'
            f'          <div class="eh-spec eh-visit">{body}</div>\n'
            f'          <p class="shop-note">主催の{sitelib.ext_link(v["src"], when)}から。'
            + ('' if ended else '当日までに変わることがあります。') + '</p>\n'
            '        </div>\n')


# --- 出店者 ---

VENDOR_MIN = 3     # これ未満なら節を出さない(主催が一覧を出す前の、紹介が1〜2店だけの段階)
VENDOR_OPEN = 24   # 開いて見せる店の数。残りは折りたたむ(HTML には全部入れる)


def make_vendor_section(ev, ctx):
    """主催の告知に出ている店。店の頁があればそこへ、無ければ店の Instagram へ(2026-12-30)"""
    v = ctx['vendors'].get(ev.get('slug')) or {}
    shops = v.get('shops') or {}
    if len(shops) < VENDOR_MIN:
        return ''
    rows = []
    for i, (h, n) in enumerate(shops.items()):
        o = ctx['shops'].get(h) or {}
        name = html_escape(o.get('name') or n or '@' + h)
        url, times = sitelib.shop_url(h, ctx['shops'], ctx['orgs']), len(o.get('events') or ())
        if url:
            li = f'<li><a href="{url}">{name}<span class="shop-n">{times}回</span></a></li>'
        else:
            li = (f'<li><a class="is-out" href="https://www.instagram.com/{h}/" target="_blank" rel="noopener nofollow">'
                  f'{name}</a></li>')
        rows.append(((not url, -times, i), li))
    lis = [li for _k, li in sorted(rows, key=lambda x: x[0])]
    head, rest = lis[:VENDOR_OPEN], lis[VENDOR_OPEN:]
    said = _SHOP_COUNT.search(ev.get('description') or '')   # 主催の言う数が概要にある
    more = (f'          <details class="shop-more"><summary>残り{"の" if said else len(rest)}店を見る</summary>'
            f'<ul class="shop-list">{"".join(rest)}</ul></details>\n' if rest else '')
    on = v.get('on') or ''
    when = f'{int(on[5:7])}月{int(on[8:10])}日' if len(on) == 10 else ''
    ended = (ev.get('dateEnd') or ev.get('date') or '') < ctx['today']
    note = (f'主催の{sitelib.ext_link(v.get("src") or "", when + "の投稿")}から。'
            + ('' if ended else '当日までに変わることがあります。'))
    return ('        <div class="detail-section">\n'
            f'          <h2 class="detail-section-title" data-kicker="SHOPS">出店者一覧{"" if said else f"({len(lis)}店)"}</h2>\n'
            f'          <ul class="shop-list">{"".join(head)}</ul>\n{more}'
            f'          <p class="shop-note">{note}<a href="/shop/">お店から探す</a></p>\n'
            '        </div>\n')


# --- 近い日程・近い場所のイベント (静的リンク。クローラからも見える) ---

RAIL_MAX = 8          # 札の枚数。広い画面で4列2段
RAIL_NEAR_DAYS = 10   # 「同じ時期」と呼ぶ範囲。前後の週末まで
NEAR_KM = 60          # 地方をまたいで拾う会場の間の直線距離
CLOSE_KM = 130        # 地方をまたいだ並びに「近く」と書くときの、いちばん遠い会場


def _span_gap(a, b):
    """2つの会期のあいだの日数。重なれば0"""
    from datetime import date as _d
    (s1, e1), (s2, e2) = a, b
    if s1 <= e2 and s2 <= e1:
        return 0
    x, y = (e1, s2) if e1 < s2 else (e2, s1)
    return (_d.fromisoformat(y) - _d.fromisoformat(x)).days


def make_nearby_events(ev, ctx):
    """近くで、この回に日程が近いイベント。概要のすぐ下に置く(2026-12-30)。

    同じ地方の回と、地方をまたいでも会場が NEAR_KM 以内の回(下関と北九州、熱海と小田原)から選ぶ。
    並びは日程の近さと会場の近さで決め、20km の差を1日の差とみなす(2026-12-31)。

    それまでは頁の下のほう(スマホで約3,300px)に文字だけの一覧で置いていた。検索から来る人の
    65%がこの頁に着き、読むのは14〜30秒なので、ほとんどの人の目に入っていなかった。
    終わった回では、これから開かれるものを日付の近い順に出す。
    """
    today = ctx['today']
    pref, region = ev.get('prefecture') or '', ev.get('region') or ''
    skey = normalize_series_name(ev.get('name'))
    pool = [e for e in ctx['events']
            if e.get('slug') != ev.get('slug') and e.get('date') and is_upcoming(e, today)
            and not (len(skey) >= 4 and normalize_series_name(e.get('name')) == skey)]
    me = sitelib.event_span(ev)
    upcoming = bool(me[1]) and me[1] >= today and not sitelib.is_cancelled(ev)
    base = me if upcoming else (today, today)

    here = sitelib.geo_of(ev)

    def far(e):
        there = sitelib.geo_of(e) if here else {}
        if there:
            return sitelib.km_between(here, there)
        return 40 if e.get('prefecture') == pref else 120 if e.get('region') == region else 400

    def rank(e):
        return (_span_gap(base, sitelib.event_span(e)) + far(e) / 20, list_sort_key(e, today))
    area = sorted((e for e in pool if e.get('region') == region or far(e) <= NEAR_KM), key=rank)
    if any(e.get('region') != region for e in area[:RAIL_MAX]):
        # 「近く」と書くなら、同じ地方でも遠い回(甲府から新潟)は並べない
        close = [e for e in area if far(e) <= CLOSE_KM]
        area = close if len(close) >= 3 else [e for e in area if e.get('region') == region]
    picks = area[:RAIL_MAX]
    near = [e for e in picks if _span_gap(base, sitelib.event_span(e)) <= RAIL_NEAR_DAYS]
    rt = sitelib.REGION_TITLE.get(region, region)
    if upcoming and len(near) >= 4:
        picks = near
        title = '同じ時期に%sで開かれるイベント'
    elif len(picks) >= 2:
        title = '%sでこれから開かれるイベント'
    if len(picks) >= 2:
        title %= rt if all(e.get('region') == region for e in picks) else '近く'
    else:
        picks = sorted(pool, key=rank)[:RAIL_MAX]
        title = '同じ時期に全国で開かれるイベント' if upcoming else 'これから開かれるイベント'
    if not picks:
        return ''
    n = ctx['upcoming_counts']
    more = []
    if pref and n.get(('pref', pref)):
        more.append(f'<a href="/pref/{sitelib.pref_slug(pref)}/">{html_escape(pref)}の植物イベント({n[("pref", pref)]}件)</a>')
    if region and region != pref and n.get(('region', region)):
        more.append(f'<a href="/region/{sitelib.region_slug(region)}/">{html_escape(rt)}の植物イベント({n[("region", region)]}件)</a>')
    # 札は横に送るので、いちばん関係の深い季節の一覧(福袋・初売りなど)を先頭に置く
    more = [sitelib.season_link_html(x, today) for x in ctx['seasons']
            if any(e.get('slug') == ev.get('slug') for e in x['events'])] + more
    # その月の一覧。月別の頁へは月別の索引からしかリンクが無く、Google が一度も見に来ていない月があった(2026-12-31)
    ym = (ev.get('date') or '')[:7]
    if ctx['by_month'].get(ym, 0) >= 2:
        more.append(f'<a href="/archive/{ym}/">{int(ym[:4])}年{int(ym[5:7])}月の植物イベント({ctx["by_month"][ym]}件)</a>')
    if not more:
        more.append('<a href="/">全国の植物イベント</a>')
    return (
        '        <div class="detail-section">\n'
        f'          <h2 class="detail-section-title" data-kicker="NEARBY">{html_escape(title)}</h2>\n'
        f'          {sitelib.event_rail_html(picks, today)}\n'
        f'          <p class="rail-more">{"".join(more)}</p>\n'
        '        </div>\n'
    )


# --- 同会場の他イベント ---


def venue_group(ev, ctx):
    """(会場名, 同じ会場のほかの回, 会場の頁へのリンク)。無ければ (名前, [], '')"""
    # 束ねるキーは会場ページと同じ sitelib.venue_key(2026-10-09)。
    # 生の location で束ねていたので、住所の括弧書きの有無だけで同じ会場の回が
    # この節から落ち(80頁)、見出しに住所の括弧書きまで出ていた。audit venue_history_drift
    v = (ev.get('location') or '').strip()
    k = '' if _is_vague(v) else sitelib.venue_key(v)
    group = ctx['venues'].get(k, []) if k else []
    others = [e for e in group if e.get('slug') != ev.get('slug')]
    if not others:
        return '', [], ''
    label = ctx['venue_labels'].get(k) or sitelib.venue_display(v)
    # 同じ会場の回が2件以上なら会場の頁がある(generate-landing-pages と同じ束ね方)。
    # 会場の頁へは回の頁からのリンクが無く、会場別の索引からしかたどれなかった(2026-11-18)
    return label, others, (f'          <p class="section-more"><a href="/venue/{sitelib.venue_slug(k)}/">'
                           f'{html_escape(label)}のイベントをすべて見る({len(group)}件)</a></p>\n')


def make_related_guides(ev):
    """この回に近いガイドを3本。タグと名前で近い2本と、全記事に順に回す1本。"""
    tags = ev.get('tags') or []
    name = ev.get('name', '')

    scored = []
    for path, title, gcat in GUIDE_LINKS:
        score = 0
        if gcat in tags:
            score += 10
        if 'アガベ' in name and gcat == 'アガベ':
            score += 5
        if ('パキポ' in name or 'グラキリス' in name) and 'パキポ' in title:
            score += 8
        if 'アデニウム' in name and 'アデニウム' in title:
            score += 8
        if ('コーデックス' in name or '塊根' in name) and gcat == '塊根植物':
            score += 5
        if '即売' in name and gcat == '購入':
            score += 6
        scored.append((score, path, title))
    scored.sort(reverse=True)
    top = [(p, t) for sc, p, t in scored[:2] if sc > 0]
    offset = _slug_hash(ev.get('slug', '')) % len(GUIDE_LINKS)
    for p, t, _ in GUIDE_LINKS[offset:] + GUIDE_LINKS[:offset]:
        if len(top) >= 3:
            break
        if p not in {x for x, _t in top}:
            top.append((p, t))
    items = '\n'.join(f'            <li><a href="/guides/{p}">{html_escape(t)}</a></li>' for p, t in top)
    return (
        f'        <div class="detail-section">\n'
        f'          <h2 class="detail-section-title" data-kicker="GUIDE">栽培ガイド</h2>\n'
        f'          <ul class="related-guides-list">\n{items}\n          </ul>\n'
        f'          <p class="related-guides-more"><a href="/guides/">ガイドの一覧 →</a></p>\n'
        f'        </div>\n'
    )

def make_enriched_content(ev, ctx):
    """この主催・この会場の開催の記録。

    2026-12-30 まで「よくある質問」「はじめての◯◯ガイド」「会期の言い直し」「編集方針の断り書き」を
    全頁に付けていた。どれも上の表の言い直しか、どの頁でも同じ文で、頁ごとに違う文は全体の約2割しか
    無かった(AdSense は 2026-09-27 に「有用性の低いコンテンツ」で不承認)。この回にしか無いものだけを残す。
    """
    today = ctx['today']
    title, kicker, series = series_events(ev, ctx)
    label, others, venue_link = venue_group(ev, ctx)
    # 会場が毎回同じ催しでは、同じ回が2つの節に並んでいた(ビッグバザールは5件とも同じ)。上の節に出した回は除く(2026-12-31)
    shown = {e['slug'] for e in series}
    rest = series_picks(ev, [e for e in others if e['slug'] not in shown], today, VENUE_MAX)
    out = ''
    if series:
        ended = [(e.get('dateEnd') or e.get('date') or '9999') < today for e in [ev] + series]
        watch = ('          <p class="series-watch-note">次回の開催は未発表です。告知が出しだい'
                 '<a href="/new/">新着</a>に載せます。</p>\n') if all(ended) and ev.get('date') else ''
        out += mini_section(title, kicker, series, today, watch + ('' if rest else venue_link))
    if rest:
        out += mini_section(f'{label}で開催される他のイベント', 'VENUE', rest, today, venue_link, show_place=False)
    return out

def build_context(events):
    """全イベント横断の事前計算: シリーズ・会場・地域ごとの開催予定の数。"""
    from collections import Counter
    today = sitelib.today_jst()
    series, venues, venue_labels = {}, {}, {}
    counts = Counter()
    for e in events:
        k = normalize_series_name(e.get('name'))
        if len(k) >= 4:
            series.setdefault(k, []).append(e)
        v = (e.get('location') or '').strip()
        if v and not _is_vague(v):
            # 会場ページ(generate-landing-pages)と同じ束ね方・同じ表示名(いちばん短い名前)
            vk = sitelib.venue_key(v)
            venues.setdefault(vk, []).append(e)
            vd = sitelib.venue_display(v)
            if vk not in venue_labels or len(vd) < len(venue_labels[vk]):
                venue_labels[vk] = vd
        if is_upcoming(e, today):
            counts[('pref', e.get('prefecture') or '')] += 1
            counts[('region', e.get('region') or '')] += 1
    return {'events': events, 'today': today, 'series': series, 'venues': venues,
            'venue_labels': venue_labels, 'upcoming_counts': counts,
            'vendors': sitelib.event_vendors(), 'shops': sitelib.shop_book(events), 'orgs': sitelib.organizer_pages(events),
            'seasons': sitelib.seasons_now(events, today),
            'by_month': Counter((e.get('date') or '')[:7] for e in events if e.get('date'))}


# --- インラインSVGアイコン (モノクロ・16px・currentColor) ---
_ICONS = {
    'calendar': '<svg class="i" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>',
    'pin': '<svg class="i" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>',
    'ticket': '<svg class="i" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 9a3 3 0 0 1 0 6v3a1 1 0 0 0 1 1h18a1 1 0 0 0 1-1v-3a3 3 0 0 1 0-6V6a1 1 0 0 0-1-1H3a1 1 0 0 0-1 1z"/><line x1="13" y1="5" x2="13" y2="19" stroke-dasharray="2 3"/></svg>',
    'clock': '<svg class="i" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>',
    'train': '<svg class="i" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="3" width="16" height="14" rx="2"/><line x1="4" y1="11" x2="20" y2="11"/><circle cx="8.5" cy="14.5" r="0.5"/><circle cx="15.5" cy="14.5" r="0.5"/><path d="M8 19l-2 3M16 19l2 3"/></svg>',
    'link': '<svg class="i" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>',
    'weather': '<svg class="i" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M17.5 19a4.5 4.5 0 1 0 0-9h-1.8A7 7 0 1 0 4 14.9"/></svg>',
    'update': '<svg class="i" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>',
    'source': '<svg class="i" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><circle cx="12" cy="8" r="0.5"/></svg>',
}

def icon(name):
    return _ICONS.get(name, '')

def make_weather_row(ev, ctx):
    """天気行は撤去した(2026-07-30)。
    Google検索に送り出すだけで、収益も回遊も生まないうえ検索結果で競合サイトに
    出会わせる離脱動線になっていた。天気は読者が自分で見る。"""
    return ''


def main():
    parser = argparse.ArgumentParser(description='Build detail pages from events.json')
    parser.add_argument('--slug', help='Generate only this slug')
    parser.add_argument('--dry-run', action='store_true', help='Preview without writing files')
    parser.add_argument('--events', default=EVENTS_JSON, help='Path to events.json')
    args = parser.parse_args()

    # Load template
    with open(TEMPLATE_FILE, 'r', encoding='utf-8') as f:
        template = f.read()

    # Load events
    with open(args.events, 'r', encoding='utf-8') as f:
        events = json.load(f)

    # 全イベント横断コンテキスト(シリーズ/会場/統計)は必ず全件で構築する
    ctx = build_context(events)
    # 主催の頁がある主催(2件以上)。回の頁の「主催」の行から渡す
    ORGANIZER_PAGES.clear()
    ORGANIZER_PAGES.update(sitelib.organizer_pages(events))
    sitelib.load_venue_addresses(events)

    # Filter if slug specified
    if args.slug:
        events = [e for e in events if e['slug'] == args.slug]
        if not events:
            print(f'Error: slug "{args.slug}" not found in events.json')
            sys.exit(1)

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    generated = 0
    skipped = 0
    for ev in events:
        slug = ev.get('slug', '')
        if not slug:
            skipped += 1
            continue

        # Note: events without date are still built (with dateDisplay fallback);
        # JSON-LD Event schema is omitted in that case (see make_event_jsonld).

        html = build_page(template, ev, ctx)
        output_path = os.path.join(OUTPUT_DIR, f'{slug}.html')

        if args.dry_run:
            print(f'  DRY-RUN: {slug}.html ({len(html)} bytes)')
        else:
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(html)
            print(f'  Generated: {slug}.html')

        generated += 1

    print(f'\nDone: {generated} generated, {skipped} skipped')

    if not args.slug and not args.dry_run:
        import json as _meta_json
        meta_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scripts', 'events-meta.json')
        with open(meta_path, 'w', encoding='utf-8') as f:
            _meta_json.dump({'noindex': sorted(set(NOINDEX_EVENT_SLUGS))}, f, ensure_ascii=False, indent=2)
        print(f'noindex events: {len(set(NOINDEX_EVENT_SLUGS))} -> scripts/events-meta.json')

        # events.json から消えたイベントの詳細ページを掃除する。
        # 残しておくと本番に生き続け sitemap にも載り続ける(2026-07-30に発覚)。
        # 生成数が極端に少ない場合は異常終了とみなし何もしない。
        if generated >= 20:
            import glob as _glob
            live = {e.get('slug') for e in events}
            removed = []
            for fp in _glob.glob(os.path.join(OUTPUT_DIR, "*.html")):
                slug_f = os.path.basename(fp)[:-5]
                if slug_f not in live:
                    os.remove(fp)
                    removed.append(slug_f)
            if removed:
                print(f'孤児ページ削除: {len(removed)}件 — ' + ', '.join(sorted(removed)))
        else:
            print('孤児ページ掃除: 生成数が少ないためスキップ(異常終了の可能性)')


if __name__ == '__main__':
    main()
