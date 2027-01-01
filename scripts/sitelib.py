#!/usr/bin/env python3
"""sitelib.py — サイト共通ユーティリティ(単一情報源)。

全ジェネレータ(build-detail-pages / generate-landing-pages / build-guides /
generate_sitemap / guides_content の動的記事)がここを import する。
ヘッダー・フッター・スラッグ・日付整形・エスケープを一元化し、
ページ間の不一致(過去に404フッター乖離で発生)を構造的に防ぐ。
"""
import math
import re
import unicodedata
import hashlib
from datetime import datetime, date, timezone, timedelta
import os
import json
from html import unescape as _unescape

# --- 定数 ---
DOMAIN = 'https://agave-navi.com'
DOMAIN_HOST = 'agave-navi.com'      # スキーム無しが要る場所(iCal の UID 等)
JST = timezone(timedelta(hours=9))
CSS_VERSION = '20261231f'
JS_VERSION = '20261231b'
ADSENSE_CLIENT = 'ca-pub-0790348660030345'
GA_ID = 'G-NKY8V1H8HY'

WEEKDAYS_JA = ['月', '火', '水', '木', '金', '土', '日']

# --- 日本の祝日 (単一情報源・2026-10-03) ---
# 一日だけのイベントは土日だけでなく祝日にも集まる。曜日だけで休日を決めると
# シルバーウィーク(2026-09-21〜23)の開催中件数 17/17/10 が平日の基準(中央値2)と
# 比べられ、audit の metric_moved が 09-21・09-22 に誤検知した。
# 祝日法の規則で計算する(外部ライブラリ・手書きの日付表を持たない)。
# 春分・秋分は 1980〜2099 年に有効な近似式。官報公示と食い違う年は
# _JP_HOLIDAY_OVERRIDES に書く。
_JP_HOLIDAY_OVERRIDES = {}   # {'YYYY-MM-DD': True/False}

def _nth_monday(y, m, n):
    d = date(y, m, 1)
    d += timedelta(days=(7 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)

def _equinoxes(y):
    """春分の日と秋分の日"""
    k = y - 1980
    return (date(y, 3, int(20.8431 + 0.242194 * k - k // 4)),
            date(y, 9, int(23.2488 + 0.242194 * k - k // 4)))

def _jp_base_holidays(y):
    vernal, autumnal = _equinoxes(y)
    hs = {date(y, 1, 1), date(y, 2, 11), date(y, 2, 23), vernal,
          date(y, 4, 29), date(y, 5, 3), date(y, 5, 4), date(y, 5, 5),
          date(y, 8, 11), autumnal, date(y, 11, 3), date(y, 11, 23),
          _nth_monday(y, 1, 2), _nth_monday(y, 7, 3),
          _nth_monday(y, 9, 3), _nth_monday(y, 10, 2)}
    return hs

def jp_holidays(y):
    """その年の祝日・振替休日・国民の休日の集合(date)。"""
    base = _jp_base_holidays(y)
    out = set(base)
    # 国民の休日: 前日と翌日が祝日の平日
    for d in sorted(base):
        mid = d + timedelta(days=1)
        if mid not in base and (mid + timedelta(days=1)) in base and mid.weekday() != 6:
            out.add(mid)
    # 振替休日: 日曜の祝日の後、最初の祝日でない日
    for d in sorted(base):
        if d.weekday() == 6:
            n = d + timedelta(days=1)
            while n in out:
                n += timedelta(days=1)
            out.add(n)
    for ds, flag in _JP_HOLIDAY_OVERRIDES.items():
        dd = date.fromisoformat(ds)
        if dd.year == y:
            (out.add if flag else out.discard)(dd)
    return out

def is_rest_day(d):
    """土日または日本の祝日。d は date か 'YYYY-MM-DD'。"""
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    return d.weekday() >= 5 or d in jp_holidays(d.year)


def _as_date(d):
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, str):
        return date.fromisoformat(d[:10])
    return d


def weekend_blocks(since, count):
    """since の日以降に終わる週末を、近い順に count 個 (始まり, 終わり) の date で返す。

    週末は土日と、それに続く祝日のひとまとまり(2026-11-21 土〜23 月・祝)。
    今週末・来週末の定義はここだけが持つ。トップの日程チップ、/this-weekend/、
    日次メール、Instagram の週末投稿が読む。
    """
    since = _as_date(since)
    out = []
    sat = since + timedelta(days=5 - since.weekday() - 7)   # 前の週の土曜から見る
    while len(out) < count:
        if not out or sat > out[-1][1]:
            s, e = sat, sat + timedelta(days=1)
            while is_rest_day(s - timedelta(days=1)):
                s -= timedelta(days=1)
            while is_rest_day(e + timedelta(days=1)):
                e += timedelta(days=1)
            if e >= since:
                out.append((s, e))
        sat += timedelta(days=7)
    return out


def weekend_span(today, nth=0):
    """今週末(nth=0)・来週末(nth=1)の (始まり, 終わり)。日曜や連休の最終日は、その日に終わる週末が今週末。"""
    return weekend_blocks(today, nth + 1)[nth]


def span_md(start, end, dow=False):
    """日の範囲の短い表記。'11/21-23'、月をまたぐと '12/31-1/3'(カードの会期と同じ区切り)。

    dow=True は曜日を付ける。2日なら '11/28(土)・29(日)'、3日以上は '11/21(土)〜23(月・祝)'。
    """
    start, end = _as_date(start), _as_date(end)

    def one(d, with_month):
        s = f'{d.month}/{d.day}' if with_month else str(d.day)
        if dow:
            s += '(' + WEEKDAYS_JA[d.weekday()] + ('・祝' if d in jp_holidays(d.year) else '') + ')'
        return s
    if start == end:
        return one(start, True)
    sep = ('・' if (end - start).days == 1 else '〜') if dow else '-'
    return one(start, True) + sep + one(end, end.month != start.month)


def span_ja(start, end=None, year=True):
    """題名と説明文に出す会期。'2027年2月27日(土)・28日(日)'、3日以上は '3月19日(金)〜21日(日)'。

    year=False は年を省く(名前に年が入っている回)。年をまたぐ会期は終わりの年も書く。
    """
    s, e = _as_date(start), _as_date(end or start)

    def one(d, y, m):
        return ((f'{d.year}年' if y else '') + (f'{d.month}月' if m else '')
                + f'{d.day}日({WEEKDAYS_JA[d.weekday()]})')
    head = one(s, year, True)
    if e <= s:
        return head
    return (head + ('・' if (e - s).days == 1 else '〜')
            + one(e, year and e.year != s.year, (e.year, e.month) != (s.year, s.month)))


# トップの日程チップ。キーは URL の when= にも使う。
WHEN_CHOICES = (('all', '全日程'), ('this-weekend', '今週末'),
                ('next-weekend', '来週末'), ('this-month', '今月'))
# 日程のチップのうち、同じ範囲の頁があるもの。チップをその頁へのリンクにする(2026-11-18)
WHEN_PAGES = {'this-weekend': '/this-weekend/', 'this-month': '/this-month/'}


def inplace_onclick(js):
    """リンクのチップを押したとき、その場で絞る。Ctrl・Cmd・Shift を押しながらなら頁を開く"""
    return f"if(!(event.ctrlKey||event.metaKey||event.shiftKey)){{{js};return false}}"


def date_filter_html(today=None, weeks=12):
    """トップの日程チップ。地域・検索と掛け合わせて一覧を絞る(top-filter.js)。

    週末の範囲は weekend_blocks から作り、data-weekends に先の分まで持たせる。
    ビルドから日が経って閲覧されても、JS が閲覧日で今週末を選び直せる。
    """
    t = _as_date(today or today_jst())
    blocks = [[s.isoformat(), e.isoformat(), span_md(s, e)]
              for s, e in weekend_blocks(t, weeks)]
    sub = {'this-weekend': blocks[0][2], 'next-weekend': blocks[1][2]}
    chips = []
    for key, name in WHEN_CHOICES:
        on = key == 'all'
        dates = f'<span class="when-dates">{html_escape(sub[key])}</span>' if key in sub else ''
        attrs = (f' class="when-chip{" active" if on else ""}" data-when="{key}"'
                 f' aria-pressed="{"true" if on else "false"}"')
        js = f"selectWhen('{key}')"
        # 頁がある範囲はリンクにする。押すとその場で絞り、検索エンジンには頁へのリンクとして見せる
        if key in WHEN_PAGES:
            chips.append(f'<a href="{WHEN_PAGES[key]}" role="button"{attrs}'
                         f' onclick="{_attr(inplace_onclick(js))}">{html_escape(name)}{dates}</a>')
        else:
            chips.append(f'<button type="button"{attrs} onclick="{_attr(js)}">{html_escape(name)}{dates}</button>')
    return ('<div class="when-filter" id="whenFilter" role="group" aria-label="日程で絞り込み"'
            f' data-weekends="{_attr(json.dumps(blocks, ensure_ascii=False, separators=(",", ":")))}">'
            + ''.join(chips) + '</div>')

# Instagram の投稿URL。1グループ目が投稿ID。
# fetch-event-images と list-missing-eyecatch が別々に持っていて、
# 片方は ID を取らない版だった(2026-09-10 に統合)。
IG_POST_RE = re.compile(
    r'https?://(?:www\.)?instagram\.com/(?:p|reel|tv)/([A-Za-z0-9_-]+)')

# --- Instagram の投稿IDは投稿日時を持っている (2026-10-12) ---
# 投稿ID(shortcode)はメディアIDを64文字の英数記号で書いたもので、メディアIDの
# 上位ビットは 2011-08-24 起点のミリ秒。organizer-posts.json の 3,045 投稿の
# timestamp と照合して、差は中央値1秒・最大5.4日(予約投稿)だった。
# つまり **投稿を開かなくても、いつの投稿かは分かる。**
#
# 第6回 KA78企画祭(2026-11-22)の詳細頁は 2025-05-21 の投稿を埋め込んでいた。
# sync-events の enrich が検索で当たった投稿を instagramPostId に書いたもので、
# Instagram の頁はログイン壁で中身が読めないため page_is_wrong_edition が判定を降り、
# そのまま入った(09-29〜10-12)。
# **画像は投稿の後から差し替えられない。**開催の1年以上前の投稿の絵は、
# 前年以前の回の告知である。本文は編集できるので、出典(url/sourceUrl)に
# 主催の固定投稿を採る回は判定しない(ゆるっと多肉マルシェ 第2回・第3回の 2026-01 の固定投稿)。
# eyecatchlib.MAX_LEAD_DAYS(150日)は自動で候補を選ぶ側の上限で、ここは
# 「別の回だと言い切れる」側の線。150〜365日には主催が早く告知した正しい回が混ざる
# (BOTA☆MAGIC 第2回は 2027-04 の回を 2026-07 に告知している)。
_IG_SHORTCODE_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
_IG_ID_EPOCH_MS = 1314220021721
IG_POST_MAX_LEAD_DAYS = 365
# 埋め込み・アイキャッチとして頁に「この回の投稿」と出る値。url/sourceUrl は出典で、固定投稿がある
IG_EDITION_FIELDS = ('instagramPostId', 'instagramUrl', 'imageSource')


def ig_post_time(code):
    """投稿ID(shortcode)から投稿日時(UTC の datetime)。読めない形は None。

    非公開投稿の共有URLのような長いIDは日時を持たないので None。
    """
    code = (code or '').strip()
    if not 1 <= len(code) <= 12:
        return None
    n = 0
    for ch in code:
        i = _IG_SHORTCODE_ALPHABET.find(ch)
        if i < 0:
            return None
        n = n * 64 + i
    try:
        t = datetime.fromtimestamp(((n >> 23) + _IG_ID_EPOCH_MS) / 1000, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if t.year < 2011 or t > datetime.now(timezone.utc) + timedelta(days=2):
        return None
    return t


def jst_day(ts):
    """Instagram の API の時刻(UTC。2026-12-27T22:41:03+0000)の、日本での日付。

    頭の10字をそのまま使うと、朝9時までの投稿が前の日になる。出店者一覧と当日の案内の「◯月◯日の投稿」が
    1日ずれていた(2026-12-31)"""
    m = re.fullmatch(r'(\d{4}-\d\d-\d\d)T(\d\d):\d\d:\d\d(?:\+00:?00|Z)?', ts or '')
    if not m or int(m.group(2)) < 15:
        return (ts or '')[:10]
    return (date.fromisoformat(m.group(1)) + timedelta(days=1)).isoformat()


def ig_post_code(value):
    """投稿URLか投稿IDから投稿ID。プロフィールURLなどは None。"""
    v = (value or '').strip()
    if not v:
        return None
    m = IG_POST_RE.search(v)
    if m:
        return m.group(1)
    return v if re.fullmatch(r'[A-Za-z0-9_-]{6,12}', v) else None


def ig_post_lead_days(code, e):
    """投稿から開催初日までの日数(JST の暦日)。日時の読めない投稿・日付の無い回は None。"""
    t = ig_post_time(code)
    try:
        start = date.fromisoformat((e.get('date') or '')[:10])
    except ValueError:
        return None
    if not t:
        return None
    return (start - t.astimezone(JST).date()).days


def ig_post_predates_edition(code, e, max_lead=IG_POST_MAX_LEAD_DAYS):
    """その投稿が開催の max_lead 日より前に出ているか(前年以前の回の告知)。"""
    lead = ig_post_lead_days(code, e)
    return lead is not None and lead > max_lead


def ig_posts_predating_edition(events, max_lead=IG_POST_MAX_LEAD_DAYS):
    """埋め込み・アイキャッチの投稿が開催の1年以上前のもの。[(slug, 項目, 投稿ID, 投稿日, 日数)]

    同じ投稿を別の回も使っていて、その回が投稿から max_lead 日以内なら除く。
    1本の投稿で年間の日程をまとめて告知している形(botanical X / 路地裏ボタニカル)で、
    遠い回の値も同じ告知から来ている。
    """
    users = {}
    for e in events:
        for f in IG_EDITION_FIELDS + ('url', 'sourceUrl'):
            c = ig_post_code(e.get(f))
            if c:
                users.setdefault(c, set()).add(e.get('slug'))
    by_slug = {e.get('slug'): e for e in events}
    out = []
    for e in events:
        seen = set()
        for f in IG_EDITION_FIELDS:
            c = ig_post_code(e.get(f))
            if not c or c in seen:
                continue
            seen.add(c)
            lead = ig_post_lead_days(c, e)
            if lead is None or lead <= max_lead:
                continue
            near = [s for s in users.get(c, ()) if s != e.get('slug') and s in by_slug
                    and (ig_post_lead_days(c, by_slug[s]) or 10 ** 6) <= max_lead]
            if near:
                continue
            t = ig_post_time(c).astimezone(JST).date().isoformat()
            out.append((e.get('slug'), f, c, t, lead))
    return out


# 埋め込みの投稿IDを写す元。imageSource、無ければ出典(instagramUrl → url → sourceUrl)。
# 出典の投稿を instagramPostId に入れるのが規則(docs/event-data-prompt.md)だが、
# 手で足した回は入れ忘れ、開催予定の24回で詳細頁に埋め込みが出ていなかった。
# 出典は固定投稿のことがあるので、開催の1年以上前の投稿は写さない。
IG_ID_SOURCE_FIELDS = ('instagramUrl', 'url', 'sourceUrl')


def ig_post_id_to_sync(e):
    """instagramPostId が空の回に写す投稿ID。写すものが無ければ None。"""
    if (e.get('instagramPostId') or '').strip():
        return None
    m = IG_POST_RE.search(e.get('imageSource') or '')
    if m:
        return m.group(1)
    for f in IG_ID_SOURCE_FIELDS:
        m = IG_POST_RE.search(e.get(f) or '')
        if m:
            return None if ig_post_predates_edition(m.group(1), e) else m.group(1)
    return None


def _self_test_ig_post_time():
    """投稿IDの日時と、前の回の投稿の判定。ネットワークは張らない。"""
    bad = []
    # organizer-posts.json の実測(permalink → timestamp)
    for code, want in (('Dd8rprAS7MB', '2026-10-01'), ('DJ6gP1RS1ye', '2025-05-21'),
                       ('DTVOyauEvE8', '2026-01-10')):
        t = ig_post_time(code)
        if not t or t.astimezone(JST).date().isoformat() != want:
            bad.append((code, want, t))
    for ts, want in (('2026-12-27T22:41:03+0000', '2026-12-28'), ('2026-12-31T14:59:59+0000', '2026-12-31'),
                     ('2026-12-31T15:00:00+0000', '2027-01-01'), ('2026-12-27', '2026-12-27'), (None, '')):
        if jst_day(ts) != want:
            bad.append(('日本の日付', ts, jst_day(ts)))
    for v in ('', 'x' * 30, 'Dd8rp@AS7MB', None):
        if ig_post_time(v) is not None:
            bad.append(('不正な形', v))
    ev = {'slug': 'a', 'date': '2026-11-22', 'dateEnd': '2026-11-22'}
    cases = [('https://www.instagram.com/p/DJ6gP1RS1ye/', True),     # 2025-05-21 の投稿
             ('DJ6gP1RS1ye', True),
             ('https://www.instagram.com/reel/Dd8rprAS7MB/', False),  # 2026-10-01 の投稿
             ('https://www.instagram.com/someshop/', False),          # プロフィール
             ('', False)]
    for v, want in cases:
        c = ig_post_code(v)
        if bool(c and ig_post_predates_edition(c, ev)) != want:
            bad.append(('predates', v, want))
    evs = [dict(ev, instagramPostId='DJ6gP1RS1ye'),                                     # 出る
           {'slug': 'b', 'date': '2027-01-16', 'url': 'https://www.instagram.com/p/DTVOyauEvE8/'},  # 出典は見ない
           {'slug': 'c', 'date': '2027-06-01', 'imageSource': 'https://www.instagram.com/p/DTVOyauEvE8/'},
           {'slug': 'd', 'date': '2026-10-03', 'instagramPostId': 'DTVOyauEvE8'}]           # c と同じ投稿・1年以内
    got = [(s, f) for s, f, *_ in ig_posts_predating_edition(evs)]
    if got != [('a', 'instagramPostId')]:
        bad.append(('predating_edition', got))
    for e, want in (({'imageSource': 'https://www.instagram.com/p/AAA/', 'url': 'https://www.instagram.com/p/BBB/'}, 'AAA'),
                    ({'date': '2026-11-01', 'url': 'https://www.instagram.com/p/Dd8rprAS7MB/'}, 'Dd8rprAS7MB'),
                    ({'date': '2026-11-22', 'sourceUrl': 'https://www.instagram.com/p/DJ6gP1RS1ye/'}, None),
                    ({'url': 'https://www.instagram.com/p/X/', 'instagramPostId': 'Y'}, None),
                    ({'url': 'https://www.instagram.com/someshop/'}, None)):
        if ig_post_id_to_sync(e) != want:
            bad.append(('ig_post_id_to_sync', e, want))
    return bad

# 「会場」として意味をなさない曖昧値(venueページ・同会場セクションの対象外)
# 都道府県名そのものは会場名ではないので全県ぶんを下で追加する(2026-08-12)。
# 従来は東京・大阪・名古屋だけを列挙しており、venue="岩手"/"広島"/"和歌山" の回が
# 会場名として扱われ、地図が県全体を指し JSON-LD の Place.name も県名になっていた。
VAGUE_VENUES = {'東京', '東京都内', '都内', '大阪', '名古屋', '会場未定', '未定', '調整中'}

PREF_ROMAJI = {
    '北海道':'hokkaido','青森':'aomori','岩手':'iwate','宮城':'miyagi','秋田':'akita',
    '山形':'yamagata','福島':'fukushima','茨城':'ibaraki','栃木':'tochigi','群馬':'gunma',
    '埼玉':'saitama','千葉':'chiba','東京':'tokyo','神奈川':'kanagawa',
    '新潟':'niigata','富山':'toyama','石川':'ishikawa','福井':'fukui',
    '山梨':'yamanashi','長野':'nagano','岐阜':'gifu','静岡':'shizuoka','愛知':'aichi','三重':'mie',
    '滋賀':'shiga','京都':'kyoto','大阪':'osaka','兵庫':'hyogo','奈良':'nara','和歌山':'wakayama',
    '鳥取':'tottori','島根':'shimane','岡山':'okayama','広島':'hiroshima','山口':'yamaguchi',
    '徳島':'tokushima','香川':'kagawa','愛媛':'ehime','高知':'kochi',
    '福岡':'fukuoka','佐賀':'saga','長崎':'nagasaki','熊本':'kumamoto',
    '大分':'oita','宮崎':'miyazaki','鹿児島':'kagoshima','沖縄':'okinawa',
}
REGION_ROMAJI = {'北海道':'hokkaido','東北':'tohoku','関東':'kanto','北陸':'hokuriku',
                 '東海':'tokai','関西':'kansai','中国':'chugoku','四国':'shikoku','九州':'kyushu'}

# 都道府県 → 地域。サイトの地域分類の単一情報源。
# 各スクリプトが独自に持っていたため沖縄(九州/沖縄)と山梨・長野(北陸/中部)で定義が割れ、
# REGION_ROMAJI に無い地域名がハッシュURLの頁を生む事故が起きた(2026-07-31に統合)。
# 沖縄は九州に含める。中部は使わない(山梨・長野は北陸)。
PREF_TO_REGION = {
    '北海道': '北海道',
    '青森': '東北', '岩手': '東北', '宮城': '東北', '秋田': '東北', '山形': '東北', '福島': '東北',
    '茨城': '関東', '栃木': '関東', '群馬': '関東', '埼玉': '関東', '千葉': '関東',
    '東京': '関東', '神奈川': '関東',
    '新潟': '北陸', '富山': '北陸', '石川': '北陸', '福井': '北陸', '山梨': '北陸', '長野': '北陸',
    '岐阜': '東海', '静岡': '東海', '愛知': '東海', '三重': '東海',
    '滋賀': '関西', '京都': '関西', '大阪': '関西', '兵庫': '関西', '奈良': '関西', '和歌山': '関西',
    '鳥取': '中国', '島根': '中国', '岡山': '中国', '広島': '中国', '山口': '中国',
    '徳島': '四国', '香川': '四国', '愛媛': '四国', '高知': '四国',
    '福岡': '九州', '佐賀': '九州', '長崎': '九州', '熊本': '九州', '大分': '九州',
    '宮崎': '九州', '鹿児島': '九州', '沖縄': '九州',
}


# 都道府県名そのもの(短縮形・接尾辞付きの両方)を曖昧値に加える。
# PREF_ROMAJI が定義済みの位置でないと組み立てられないためここで足す。
VAGUE_VENUES |= set(PREF_ROMAJI)
VAGUE_VENUES |= {p if p == '北海道'
                 else p + '都' if p == '東京'
                 else p + '府' if p in ('大阪', '京都')
                 else p + '県'
                 for p in PREF_ROMAJI}


# 接尾辞つきの呼び名(大阪府・茨城県)。住所の読み取り(coverage-sweep)と、県の頁の説明文が使う
PREF_FULL = {p: (p if p == '北海道' else p + ('都' if p == '東京' else '府' if p in ('大阪', '京都') else '県'))
             for p in PREF_TO_REGION}
# 地域の頁の題名と、文の中で地域を呼ぶ名前。北陸の枠に新潟・山梨・長野、九州の枠に沖縄を入れているので、
# 中身と題名を合わせる。「中国の植物イベント」は国の中国に読める(絞り込みのチップは短い名前のまま)
REGION_TITLE = {'北陸': '北陸・甲信越', '九州': '九州・沖縄', '中国': '中国地方'}


def pref_to_region(pref):
    """都道府県名から地域を返す。「京都府」「東京都」等の接尾辞も受ける。"""
    p = (pref or '').strip()
    if p in PREF_TO_REGION:
        return PREF_TO_REGION[p]
    for suf in ('都', '道', '府', '県'):
        if p.endswith(suf) and p[:-1] in PREF_TO_REGION:
            return PREF_TO_REGION[p[:-1]]
    return None
TAG_ROMAJI = {'即売会':'sokubaikai','マルシェ':'marche','大型':'big','展示会':'tenjikai',
              'ブロメリア':'bromelia','珍奇植物':'chinki','多肉':'tanniku',
              'コーデックス':'caudex','アガベ':'agave',
              '塊根植物':'kaikon','多肉植物':'succulent','サボテン':'cactus',
              'ビカクシダ':'platycerium','アロイド':'aroid','着生植物':'epiphyte',
              'ナイトマーケット':'night-market','ポップアップ':'popup',
              'ビザールプランツ':'bizarre','観葉植物':'houseplant',
              'ユーフォルビア':'euphorbia'}
# タグ・県の一覧頁は掲載 LANDING_INDEX_MIN 件以上で index 対象になる(generate-landing-pages)。
# index 対象になったタグにはローマ字を足し、足す前のハッシュの slug は TAG_SLUG_REDIRECTS に残す
# (generate-landing-pages が中継頁を置く。audit tag_slug_romaji_candidates)。
LANDING_INDEX_MIN = 3
TAG_SLUG_REDIRECTS = {'tag-22145fa5': 'ポップアップ', 'tag-26e09946': 'ビザールプランツ',
                      'tag-970617a1': '観葉植物', 'tag-f09fb005': 'ユーフォルビア'}
# キーは venue_key() を通した形(NFKC・末尾の括弧書き除去・空白除去)で持つ。
# 生の表記で持つと、同じ会場でも空白や住所の有無で引けなくなる。
# 正規化は _VENUE_ROMAJI_RAW の定義直後にまとめてかける。
# 'サンシャインシティ' は削除(2026-08-21)。実データの location は
# 「サンシャインシティ文化会館ビル 2階 展示ホールD-1〜4」等で、この完全一致キーに
# 当たる回が無く、頁が立たない死んだ対応だった(audit venue_romaji_unused が検出)。
_VENUE_ROMAJI_RAW = {'ジョイフル本田 千葉ニュータウン店':'joyfulhonda-chiba-newtown','ガーデンメッセ八王子店':'garden-messe-hachioji','山下公園おまつり広場':'yamashita-park-omatsuri-hiroba',
                'アンフォーレ':'anforet','ツインメッセ静岡':'twin-messe-shizuoka','丸亀市市民交流活動センター マルタス':'marutasu',
                'キヤッセ羽生':'kiyasse-hanyu',   # 2026-12-18 petit to Wonder Market 第2回で3件
                '平田ナーセリー小戸店':'hirata-nursery-odo',   # 2026-12-17 キセロフェスティバルで4件
                'ときわミュージアム':'tokiwa-museum',   # 2026-12-17 ときわ公園表記の回を揃えて3件
                '農マル園芸 吉備路農園':'noumaru-kibiji-noen',   # 3件(なごみ多肉の販売会・ノウマルシェ)
                'キラメキテラス':'kirameki-terrace',   # 2026-12-27 PLANTS HUB vol.14 で3件
                '園芸屋たなか':'engeiya-tanaka',   # 2026-12-12 大辻屋さん出張販売会(12月)で3件
                '鶴仙園池袋店':'kakusen-en-ikebukuro',   # 2026-12-10 O’plants POP UP で3件
                'ビバモール本庄':'viva-mall-honjo','ボタらいふ':'botalife',   # 2026-12-08 ビバマルシェ3回・Euphorbia Fair 第2弾で3件
                '深谷グリーンパーク':'fukaya-green-park',   # 2026-11-27 タニトピア第一章で3件
                'オザキフラワーパーク':'ozaki-flower-park','プロトリーフ ゆめが丘ソラトス店':'protoleaf-yumegaoka-soratos',   # 3件
                'まちの駅 笠間宿':'machinoeki-kasamajuku','南国ちゃたん たにくった':'nangoku-chatan-tanikutta','富嶽温泉 花の湯':'fugaku-onsen-hana-no-yu',   # 2026-11-05 3件以上でハッシュのままだった3会場(花の湯は location から区画「1Fエントランス」を外した。venue に残す)
                '阪急うめだ本店':'hankyu-umeda-honten',   # 2026-11-02 location を区画なしに揃えて4件(GREEN AGE・コトコトステージ81・9階祝祭広場は venue)
                'ガーデンプラザ華 福島店':'garden-plaza-hana-fukushima',   # 2026-10-25 ピクニックガーデン vol.27 で3件(読みは店の IG @gardenplazahana)
                'グランメッセ熊本':'grandmesse-kumamoto',   # 2026-10-23 Collect Plants 2027-04 の回で3件
                '兵庫県立フラワーセンター':'hyogo-flower-center',   # 加西Plants Market で3件
                'せんだい農業園芸センター みどりの杜':'sendai-nogyo-engei-center',   # 2026-10-15 ピクニックガーデン11月の回で3件
                '道の駅いちごの里よしみ':'michinoeki-ichigonosato-yoshimi',   # 2026-10-15 bizarrefarm SPRING FES 10th で3件
                '五反田TOCビル':'gotanda-toc',   # 2026-10-08 キーを建物に(フロアは回ごとに変わる。旧キーは「五反田TOCビル 13階」)
                '久屋大通庭園フラリエ':'flarie','研究学園駅前公園（つくば市）':'kenkyu-gakuen-park',
                '千住本氷川神社':'senju-hikawa-jinja',
                # 掲載3件以上の会場だけローマ字URLにする(2026-08-20)。
                # ここに足すと既存URLが変わるので、2件の会場は据え置く。
                # 2件は増減しやすく、増えるたびにURLが変わるのを避ける。
                'オリナス錦糸町':'olinas-kinshicho',
                'さくら植物園':'sakura-shokubutsuen',
                'フィールド妙高':'field-myoko',
                # 2026-09-14 第10回の掲載で3件になった
                '町田パリオ 4階':'machida-palio',
                # 2026-09-15 enjoy place 番外編の掲載で3件になった
                # 2026-10-09 キーを施設に(区画は回ごとに違う。旧キーは「シマムラ園芸 第2ハウス」。URLは不変)
                'シマムラ園芸':'shimamura-engei',
                # 2026-09-17 鹿鳥風月(ゆくはし植物園 会場)の掲載で3件になった
                'ゆくはし植物園':'yukuhashi-shokubutsuen',
                # 2026-09-17 ボタニックフロントフェスの掲載で3件になった
                '四国造園':'shikoku-zouen',
                # 2026-09-23 虫を食べる植物展2026の掲載で3件になった
                '咲くやこの花館':'sakuya-konohana',
                # 2026-10-03 X-PLANTS 即売会(10/10)の掲載で3件になった
                'プロトリーフ二子玉川本店':'protoleaf-futakotamagawa',
                # 2026-10-04 Direct U.S. Style POP UP(10/17)の掲載で3件になった
                'カトーエンゲー東京':'kato-engei-tokyo',
                # 2026-10-08 あさみやin多肉祭 Xmasマーケット(12/20)の掲載で3件になった
                '雑貨のお店 あさみや':'zakka-asamiya',
                # 2026-10-09 秋の展示即売会(10/24-25)の掲載で3件になった
                'みのり花木センター インターパーク店':'minori-kaboku-interpark',
                # 2026-10-09 ボタニカルX 2027年3月・9月の掲載で3件になった
                'ヨークタウン坂東':'yorktown-bando',
                # 2026-10-09 路地裏ボタニカル 2027年8月の掲載で3件になった
                'ワイルドプランツ路地裏のギボウシ':'rojiura-no-gibousi',
                # 2026-10-09 Lier.多肉フェスティバル in 刈谷(12/10)の掲載で3件になった
                '刈谷市産業振興センター あいおいホール':'kariya-aioi-hall',
                # 2026-10-09 location の区画を落として施設で束ね直した(audit venue_key_split)結果、3件以上になった
                '志摩中央公園':'shima-chuo-koen',
                '道の駅北はりまエコミュージアム':'michinoeki-kitaharima',
                'サンシャインシティ':'sunshine-city',
                '産直市場よってって南紀の台店':'yotte-nankinodai',
                'いくとぴあ食花':'ikutopia-shokka',
                '木更津市金田地域交流センター きさてらす':'kisarazu-kisaterasu',
                '道の駅 富士川楽座':'michinoeki-fujikawa-rakuza',
                # 2026-10-10 叢宴 春の陣(2027/3)の掲載で3件になった
                '富士中央公園':'fuji-chuo-koen',
                # 2026-10-10 ビザールプランツ 名古屋ノ陣・DYCKIA EVENT NEEDLES(11/1)の掲載で3件になった
                '坪井健樹園':'tsuboi-kenjuen',
                # 2026-10-11 第18回 多肉だョ！全員集合 in 福山(11/22)の掲載で3件になった
                'ふくやま産業交流館 ビッグ・ローズ':'fukuyama-big-rose',
                # 2026-10-13 Lier.多肉フェスティバル in 岡山(10/25)の会場を「サウスヴィレッジホール」から同定して3件になった
                '岡山市サウスヴィレッジ':'okayama-south-village',
                # 2026-10-14 京都みどりのマルシェ BENKEISOU(11/8)の会場が主催の告知画像に出て3件になった
                'いばらきスカイパレット':'ibaraki-sky-palette'}

# ローマ字URLに切り替える掲載件数のしきい値。audit がこの値で候補を出す。
VENUE_ROMAJI_MIN_EVENTS = 3

# 会場ページの旧URL → 宛先の会場名。スラッグを変えたら必ずここに残す。
# 値は会場名。宛先のスラッグが将来また変わっても venue_slug() で追随する。
# None は宛先なし(曖昧な会場名で頁が立つべきでなかったもの)で /venue/ へ送る。
# GitHub Pages はサーバ側リダイレクトを持てないので、
# generate-landing-pages.py が meta refresh + canonical の中継頁を出す。
_VENUE_REDIRECTS_RAW = {
    'v-8408efbd': 'ジョイフル本田 千葉ニュータウン店',
    'v-1808e102': 'ガーデンメッセ八王子店',
    'v-20f46a58': 'アンフォーレ',
    'v-e4b9e109': 'ツインメッセ静岡',
    'v-001d0935': '丸亀市市民交流活動センター マルタス',
    'v-d5bc5822': '山下公園おまつり広場',
    'v-20967642': 'キヤッセ羽生',
    'v-a9fd2df4': '平田ナーセリー小戸店',
    'v-17453b26': 'ときわミュージアム',
    'v-2aea4e06': 'キラメキテラス',   # 2026-12-27 2件で立っていたハッシュの頁
    'v-5336d26b': '園芸屋たなか',
    'v-fb6f3f31': '鶴仙園池袋店',
    'v-14dd80a8': 'ビバモール本庄',
    'v-593fce51': 'ボタらいふ',
    'v-ff75db2f': '深谷グリーンパーク',
    'v-22c46406': '兵庫県立フラワーセンター',
    'v-b6ec7b13': 'オザキフラワーパーク',
    'v-06d2243a': 'プロトリーフ ゆめが丘ソラトス店',
    'v-f2260e2c': '農マル園芸 吉備路農園',
    # 2026-11-05 笠間宿・南国ちゃたん たにくった・富嶽温泉 花の湯がローマ字へ(ハッシュで立っていた頁)
    'v-ce02f6af': 'まちの駅 笠間宿',
    'v-bf5a617f': '南国ちゃたん たにくった',
    'v-86f4ffea': '富嶽温泉 花の湯',
    # 2026-10-25 ガーデンプラザ華 福島店が3件になりローマ字へ(2件で立っていたハッシュの頁)
    'v-115659ad': 'ガーデンプラザ華 福島店',
    # 2026-10-23 グランメッセ熊本が3件になりローマ字へ(2件で立っていたハッシュの頁)
    'v-cc3defb5': 'グランメッセ熊本',
    # 2026-10-15 せんだい農業園芸センター・道の駅いちごの里よしみが3件になりローマ字へ(2件で立っていたハッシュの頁)
    'v-4c816a50': 'せんだい農業園芸センター みどりの杜',
    'v-037377ac': '道の駅いちごの里よしみ',
    # 2026-10-14 いばらきスカイパレットが3件になりローマ字へ(2件で立っていたハッシュの頁)
    'v-b9c479a2': 'いばらきスカイパレット',
    # 2026-10-13 岡山市サウスヴィレッジが3件になりローマ字へ(2件で立っていたハッシュの頁)
    'v-ff6d6682': '岡山市サウスヴィレッジ',
    # 2026-10-09 location の区画を落として施設で束ね直した(audit venue_key_split)。
    # 区画ごとに立っていた頁と、3件以上になってローマ字に移ったハッシュの頁
    'v-becb83de': '志摩中央公園',
    'v-3908bd09': '志摩中央公園',   # 「志摩中央公園 屋根付きプロムナード」の2件で立っていた頁
    'v-23f823ff': '道の駅北はりまエコミュージアム',
    'v-e79f4b8c': '道の駅北はりまエコミュージアム',   # 「…周辺」の2件で立っていた頁
    'v-99111871': '産直市場よってって南紀の台店',
    # 2026-08-20 ハッシュ → ローマ字
    'v-0d40a798': 'みのり花木センター インターパーク店',   # 2026-10-09
    'v-934512a0': 'ヨークタウン坂東',   # 2026-10-09 (ハッシュURLは同日の取り込みで数分だけ公開)
    'v-e7039b8b': 'ワイルドプランツ路地裏のギボウシ',   # 2026-10-09
    'v-94908e1a': '刈谷市産業振興センター あいおいホール',   # 2026-10-09
    'v-12bff723': '富士中央公園',   # 2026-10-10 (2件で立っていたハッシュの頁)
    'v-45f979be': 'ふくやま産業交流館 ビッグ・ローズ',   # 2026-10-11 (Lier.多肉フェスティバル 福山の2件で立っていたハッシュの頁)
    'v-05cef6bf': '雑貨のお店 あさみや',   # 2026-10-08
    'toc-8c00': '五反田TOCビル',   # 2026-10-08 ISIJ 2027年の回だけが別キーで頁を立てた分(数分だけ公開)
    'v-aafb626c': 'カトーエンゲー東京',   # 2026-10-04
    'v-e5cca93b': 'プロトリーフ二子玉川本店',   # 2026-10-03
    'v-6d3a4d6d': '咲くやこの花館',     # 2026-09-23
    'v-fe00aeb0': 'ゆくはし植物園',   # 2026-09-17
    'v-ec95bf25': '四国造園',          # 2026-09-17
    'v-b6e1de21': 'シマムラ園芸',   # 2026-09-15(宛先は 2026-10-09 に施設のキーへ)
    'v-1324528c': '町田パリオ 4階',   # 2026-09-14
    'v-5d0f0de9': 'オリナス錦糸町',
    'v-98e5c913': 'さくら植物園',
    'v-d7fa600c': 'フィールド妙高',
    # 2026-08-20 スラッグ衝突の解消で消えた旧URL
    'v-0992a535': 'フィールド妙高',
    '4':          '町田パリオ 4階',
    # 2026-09-22: 多肉ワンダーランド第2回の会場を主催告知どおり埼玉・ウニクス上里に
    # 直した結果、館林の会場は開催1件になり、会場ページ(2件以上で生成)が消えた。
    # 宛先が無くなったので None にする。中継先を残すと /venue/ の404を指す。
    '1028-2':     None,
    # 曖昧な会場名で立っていた頁(宛先なし)
    'v-4f33267b': None,
    'v-5abbdd6f': None,
    'v-707ba17c': None,
    'v-af503a5c': None,
}

# このファイルを直した push は daily.yml を発火させる(2026-09-17 に追加)。
# sitelib は生成物すべての単一情報源なので、再生成が走らないと
# 本番は翌朝まで旧版のままになる。

# --- 外部ページの取得 (単一情報源) ---
# 巡回スクリプトは2本とも自前の fetch() を持っており、引き直しの規則が
# 片方にしか無かった。2026-09-12 に check-cancelled.py へ
# 「接続系の失敗だけ引き直す。HTTPError は相手の返事なので引き直さない」を
# 入れたが、**503 は『今は無理、あとで来い』という返事**で、引き直すべき側。
# 2026-09-17 の coverage-sweep は LEAFLA の日付ページ2枚が 503 で落ち、
# `coverage_sweep_broken`(urgent) が鳴った。手元から同じURLを引くと200だった。
# 落ちているのは相手ではなくその回の応答で、引き直さずに記録すると
# 「巡回が壊れている」という本物の警告が毎日入れ替わる雑音に埋まる。
# 引き直す status は「あとで来い」を意味するものだけ。404/403 は引き直さない。
RETRY_HTTP_STATUS = frozenset({429, 500, 502, 503, 504})

# 外部の頁を取るときの User-Agent。素の urllib / requests の UA を弾く相手が多いので
# ブラウザに寄せる。7本のスクリプトが同じ文字列を写して持っていた(2026-10-22 に集約)
BROWSER_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')


def should_retry_status(code):
    """この HTTP status は引き直してよいか。

    判定を関数にしてあるのは、**ネットワークを張らずに検査できるように**
    するため。fetch_text 全体を試すには urlopen を差し替えるしかなく、
    CI から呼ぶ自己テストでそれをやると差し替えが漏れたときに巡回が壊れる。
    """
    return code in RETRY_HTTP_STATUS


_CHARSET_RE = re.compile(rb'''<meta[^>]+charset=["\']?\s*([A-Za-z0-9_\-]+)''', re.I)


class UnreadableDocument(Exception):
    """取得はできたが本文を文字にできない(PDF を読む手段が無い等)。

    引き直しても結果は変わらないので fetch_text は再試行しない。
    check-cancelled.py は errors に型名ごと積み、audit.cancel_watch_undecodable
    (urgent) がこの型名を拾う。info の cancel_watch_unreachable に混ぜると、
    「相手が落ちていた」と「こちらが読めない」が区別できなくなる(2026-10-04)。
    """


_RESCHED_MARK_RE = re.compile(r'変更後|延期後|振替(?:開催)?日|新(?:しい)?(?:開催)?日程')
_RESCHED_DATE_RE = re.compile(r'(?:(20\d\d)\s*[年./]\s*)?(\d{1,2})\s*[月./]\s*(\d{1,2})(?!\s*[:：\d])')


def rescheduled_dates(caption, posted_on):
    """日程変更の告知から「変更後」の開催日(YYYY-MM-DD)を取る。年が無ければ投稿日より後の最初のその日。

    読むのは「変更後」などの見出しから次の空き行の塊まで(120字)。変更前の日は数えない。"""
    import datetime as _dt
    text = unicodedata.normalize('NFKC', caption or '')
    if not re.search(r'変更|延期|振替', text) or not re.match(r'\d{4}-\d\d-\d\d$', posted_on or ''):
        return []
    out = []
    for m in _RESCHED_MARK_RE.finditer(text):
        for d in _RESCHED_DATE_RE.finditer(text[m.end():m.end() + 120]):
            y, mo, da = d.group(1), int(d.group(2)), int(d.group(3))
            try:
                v = _dt.date(int(y or posted_on[:4]), mo, da).isoformat()
                if not y and v < posted_on:
                    v = _dt.date(int(posted_on[:4]) + 1, mo, da).isoformat()
            except ValueError:
                continue
            if v not in out:
                out.append(v)
    return out


def _self_test_rescheduled_dates():
    cases = [
        ('【変更後の開催日程】\n2027年5月8日（土）10:00〜16:00\n2027年5月9日（日）10:00〜15:00', '2026-11-03',
         ['2027-05-08', '2027-05-09']),
        ('■ 変更前\n4月10日(土)・11日(日)\n■ 変更後\n4月11日(日)（1日開催）', '2026-12-21', ['2027-04-11']),
        ('営業時間を変更します。5月8日は休み', '2026-11-03', []),
    ]
    return [f'{c[:20]!r}: 期待 {w} / 実際 {rescheduled_dates(c, p)}'
            for c, p, w in cases if rescheduled_dates(c, p) != w]


def pdf_page_of(url):
    """URL の #page=N(広報誌の PDF など、その回が載る頁)。無ければ None"""
    m = re.search(r'#(?:.*&)?page=(\d+)', url or '')
    return int(m.group(1)) if m else None


def pdf_to_text(raw, page=None):
    """PDF の bytes から本文を取る。pypdf で読めない頁があれば pdftotext で読む。

    page を渡すとその頁だけを読む。広報誌は他の催しの「中止」や日付を何十頁も持つ。
    1頁の失敗(飾りの多い表紙で LimitReachedError など)で全体を捨てない。
    どの頁も読めなければ UnreadableDocument。
    """
    import io as _io
    import shutil as _sh
    import subprocess as _sp
    why = 'pypdf も pdftotext も無い'
    texts, failed = [], 0
    try:
        import pypdf as _pypdf
        pages = _pypdf.PdfReader(_io.BytesIO(raw)).pages
        targets = [pages[page - 1]] if page and 0 < page <= len(pages) else list(pages)
        for pg in targets:
            try:
                texts.append(pg.extract_text() or '')
            except Exception as ex:                   # noqa: BLE001
                failed += 1
                why = type(ex).__name__
        if texts and not failed:
            return '\n'.join(texts)
    except ImportError:
        pass
    except Exception as ex:                           # noqa: BLE001
        why = type(ex).__name__
    if _sh.which('pdftotext'):
        rng = ['-f', str(page), '-l', str(page)] if page else []
        p = _sp.run(['pdftotext', '-layout', *rng, '-', '-'], input=raw,
                    capture_output=True, timeout=60)
        if p.returncode == 0:
            return p.stdout.decode('utf-8', 'replace')
        why += f' / pdftotext rc={p.returncode}'
    if texts:
        print(f'  ⚠ PDF の {failed} 頁を読めず飛ばした({why})')
        return '\n'.join(texts)
    raise UnreadableDocument(f'PDF を読めない: {why}')


def is_pdf(raw, content_type=None):
    return (raw[:5] == b'%PDF-'
            or 'application/pdf' in (content_type or '').lower())


def decode_html(raw, content_type=None, page=None):
    """bytes を文字列にする。応答ヘッダ → meta の charset → UTF-8 の順に見る。
    PDF は pdf_to_text で本文を取る(2026-10-04)。

    **UTF-8 決め打ちで読んでいた(〜2026-09-30)。**isij.net(ビッグバザール
    6回ぶんの出典)は Shift_JIS で、本文が化けたまま中止の語も開催日も
    1つも拾えず、cancel-watch.json に datesNamed=0 / eventDateSeen=False と
    書かれていた。見張っているように見えて、何も読めていなかった。
    """
    if is_pdf(raw, content_type):
        return pdf_to_text(raw, page)
    cs = None
    m = re.search(r'charset=["\']?([A-Za-z0-9_\-]+)', content_type or '', re.I)
    if m:
        cs = m.group(1)
    if not cs:
        m = _CHARSET_RE.search(raw[:4096] or b'')
        if m:
            cs = m.group(1).decode('ascii', 'ignore')
    cs = (cs or 'utf-8').lower()
    if cs in ('shift_jis', 'shift-jis', 'sjis', 'x-sjis', 'windows-31j'):
        cs = 'cp932'   # 機種依存文字(①・㈱)で落ちないよう上位集合で読む
    try:
        return raw.decode(cs, 'replace')
    except LookupError:
        return raw.decode('utf-8', 'replace')


def request_url(url):
    """日本語のパスやホストを含む URL を、urllib が送れる形(パーセント符号化・IDNA)にする。

    urllib は非ASCIIの URL を送れず UnicodeEncodeError になる。probe_status はそれを
    「接続できない(-1)」と返し、画像の死活も公式リンクの死活も判定できないまま残っていた
    (2026-10-29。草木日和の画像 .../20261107.08草木日和.jpg はブラウザでも curl でも 200)。
    requests は自分で符号化するので、urllib を使う fetch_text と probe_status だけが落ちていた。
    符号化済みの %XX は二重にしない。"""
    from urllib.parse import urlsplit, urlunsplit, quote
    url = (url or '').strip()
    if not re.search(r'[^\x21-\x7e]', url):
        return url
    p = urlsplit(url)
    netloc = p.netloc
    if re.search(r'[^\x00-\x7f]', netloc):
        userinfo, at, hostport = netloc.rpartition('@')
        host, colon, port = hostport.partition(':')
        try:
            host = host.encode('idna').decode('ascii')
        except UnicodeError:
            pass
        netloc = userinfo + at + host + colon + port
    safe = "/%:@!$&'()*+,;=-._~"
    return urlunsplit((p.scheme, netloc, quote(p.path, safe=safe),
                       quote(p.query, safe=safe + '?'), quote(p.fragment, safe=safe + '?')))


def _self_test_request_url():
    """request_url の自己テスト。check_events.py が毎回呼び、失敗は selfTestErrors に残る"""
    cases = [
        ('https://bloomgarden.jp/wp-content/uploads/2026/10/20261107.08草木日和.jpg',
         'https://bloomgarden.jp/wp-content/uploads/2026/10/20261107.08%E8%8D%89%E6%9C%A8%E6%97%A5%E5%92%8C.jpg'),
        ('https://greensnap.jp/event/events/greensnap-marche-%e8%b1%8a%e6%b4%b2-2026-autumn/',
         'https://greensnap.jp/event/events/greensnap-marche-%e8%b1%8a%e6%b4%b2-2026-autumn/'),
        ('https://例え.jp/a b?q=多肉&x=1', 'https://xn--r8jz45g.jp/a%20b?q=%E5%A4%9A%E8%82%89&x=1'),
        ('https://example.com/p?a=1#frag', 'https://example.com/p?a=1#frag'),
    ]
    return [f'request_url({u!r}): 期待 {w!r} / 実際 {request_url(u)!r}'
            for u, w in cases if request_url(u) != w]


def fetch_text(url, timeout=20, retries=2, wait=3.0, ua=None, headers=None):
    """外部ページを取って文字列で返す。接続系の失敗と RETRY_HTTP_STATUS を引き直す。

    引き直しても駄目なら最後の例外をそのまま上げる。呼び出し側が
    errors に積むかどうかを決める。URL は request_url を通す(日本語のパスで落ちない)。
    """
    import time as _time
    import urllib.request as _ureq
    import urllib.error as _uerr
    h = {'Accept-Language': 'ja'}
    if ua:
        h['User-Agent'] = ua
    if headers:
        h.update(headers)
    req = _ureq.Request(request_url(url), headers=h)
    for attempt in range(retries + 1):
        try:
            with _ureq.urlopen(req, timeout=timeout) as r:
                return decode_html(r.read(), r.headers.get('Content-Type'), pdf_page_of(url))
        except UnreadableDocument:
            raise                                     # 引き直しても同じ
        except _uerr.HTTPError as ex:
            if not should_retry_status(ex.code) or attempt == retries:
                raise
            _time.sleep(wait)
        except Exception:                             # noqa: BLE001
            if attempt == retries:
                raise
            _time.sleep(wait)


def probe_status(url, timeout=15, retries=2, wait=3.0):
    """URL の HTTP status を返す。接続できなければ -1。本文は使わない死活の確認用。

    check_events(公式リンク)と image-health-check(画像)が使う(2026-10-22)。それまで
    両方が自前で取っていて、fetch_text の引き直しの規則の外にいた。10-22 は bookkasama.com が
    10-06〜10-21 の16回すべて 200 のあと1回だけ 502 を返し、日次メールに「公式リンク切れ」で出た。
    画像は 5xx・タイムアウトの1回で events.json から imageUrl を消していた。
      - HEAD を拒むサーバ(403/405/501・接続断)があるので、HEAD が駄目なら GET で引き直す
      - RETRY_HTTP_STATUS(429/5xx)は「今は無理、あとで来い」なので待って引き直す
      - 接続できない(-1)は引き直さない。待っても変わらないことが多く、1回で最大30秒かかる
      - URL は request_url を通す。日本語のパスのまま渡すと送る前に落ち、-1 になっていた(2026-10-29)
    """
    import time as _time
    import urllib.request as _ureq
    import urllib.error as _uerr

    def once(method):
        req = _ureq.Request(request_url(url), method=method, headers={'User-Agent': BROWSER_UA})
        try:
            with _ureq.urlopen(req, timeout=timeout) as r:
                return r.getcode()
        except _uerr.HTTPError as ex:
            return ex.code
        except Exception:                             # noqa: BLE001
            return -1

    code = -1
    for attempt in range(retries + 1):
        code = once('HEAD')
        if code == -1 or code >= 400:
            code = once('GET')
        if not should_retry_status(code) or attempt == retries:
            return code
        _time.sleep(wait)
    return code


# --- 基本ユーティリティ ---

def now_jst():
    return datetime.now(JST)

def today_jst():
    """YYYY-MM-DD (JST)"""
    return now_jst().strftime('%Y-%m-%d')

def json_indent(text, default=1):
    """JSON の文字列の2行目から字下げの幅を読む。手で書く JSON はファイルごとに 1 と 2 が混ざっていて、
    違う幅で書き戻すと全行が差分になる。字下げが無い(1行の JSON)ときは default"""
    for line in text.splitlines()[1:2]:
        n = len(line) - len(line.lstrip(' '))
        if n:
            return n
    return default

def html_escape(text):
    return ((text or '')
            .replace('&', '&amp;')
            .replace('<', '&lt;')
            .replace('>', '&gt;')
            .replace('"', '&quot;'))

def json_text(text):
    """構造化データに入れる文字列の中身。HTML 用に直した「&amp;」は元へ戻す。

    HTML 用のまま入れると、会や店の名前が「Plant &amp; Pot」になる。2026-12-31 まで49枚がそうだった
    """
    return json.dumps(_unescape(text or ''), ensure_ascii=False)[1:-1].replace('</', '<\\/')


def slug_hash(slug):
    """slugから安定したハッシュ値(バリアント分散用)"""
    return sum(ord(c) for c in (slug or ''))

def safe_slug(s, kind='gen'):
    """日本語名から URL スラッグを作る。

    NFKD は日本語をほぼ全部落とすので、残るのは名前に紛れていた
    半角英数字だけになる。「町田パリオ 4階」→ 4、
    「…（群馬県館林市野辺町1028-2）」→ 1028-2 のような残渣は、
    (1) URL として何も意味を伝えず、
    (2) 別の会場と衝突して片方のページを黙って上書きする
    (2026-08-20 時点で 1 / 1f / 2 / 2f / i / taut の6組が衝突していた)。
    英字3文字以上の連なりが無い残渣は名前として使えないと見なし、
    元文字列のハッシュに落として一意性を優先する。
    """
    if not s: return ''
    nfkd = unicodedata.normalize('NFKD', s).encode('ascii','ignore').decode('ascii').lower()
    slug = re.sub(r'[^a-z0-9]+', '-', nfkd).strip('-')[:50]
    h = hashlib.md5(s.encode('utf-8')).hexdigest()
    if not slug or not re.search(r'[a-z]{3}', slug):
        return f'{kind}-{h[:8]}'
    if re.search(r'[^\x00-\x7f]', s):
        # 残渣は元の名前の一部でしかない。「ABCハウジングウェルビーみのお」→ abc、
        # 「セラミックパークMINO」→ mino のように、無関係な会場と同じ綴りになる。
        # ハッシュを足して、別の名前が同じURLに書かれないようにする。
        return f'{slug}-{h[:4]}'
    return slug

def pref_slug(p): return PREF_ROMAJI.get(p) or safe_slug(p, 'pref')
def region_slug(r): return REGION_ROMAJI.get(r) or safe_slug(r, 'region')
def tag_slug(t): return TAG_ROMAJI.get(t) or safe_slug(t, 'tag')
def venue_slug(v):
    v = venue_key(v)
    return VENUE_ROMAJI.get(v) or safe_slug(v, 'v')


_VENUE_PAREN = re.compile(r'[（(][^（()）]*[)）]\s*$')


def venue_display(v):
    """会場ページに出す表示名。住所の括弧書きだけを落とす。"""
    v = (v or '').strip()
    return _VENUE_PAREN.sub('', v).strip() or v


_ADDRESS = re.compile(r'(?:^|\s)((?:北海道|東京都|京都府|大阪府|[^\s\d]{2,3}県)\S.*)$')
_COMMON_VENUE = re.compile(r'(?:中央|市民|県民|町民|駅前|総合|文化|運動|本町)*(?:公園|広場|会館|体育館|公民館|ホール|センター|駐車場)')
VENUE_ADDRESS = {}   # 会場(venue_id) → 番地まである住所。load_venue_addresses が全部の回から作る


def venue_id(ev, venue=None):
    """会場の台帳(venue-geo.json)と VENUE_ADDRESS の鍵。同じ名前の会場が別の県にもあるので県を付ける"""
    v = split_venue(ev)[0] if venue is None else venue
    return f'{(ev.get("prefecture") or "").strip()}|{venue_key(v)}'


def load_venue_addresses(events):
    """同じ会場の別の回から、番地まである住所を集める。住所の無い回に使う。

    「五反田TOCビル」は10回とも会場名だけで、頁にも構造化データにも住所が無かった(2026-12-31)。
    「中央公園」のように同じ県に2つあり得る名前は使わない。書き方が割れている会場は、回の多いほうを採る。
    """
    seen = {}
    VENUE_ADDRESS.clear()
    for ev in events:
        venue, addr = split_venue(ev)
        if venue and re.search(r'\d', addr) and not _COMMON_VENUE.fullmatch(venue):
            c = seen.setdefault(venue_id(ev, venue), {})
            c[addr] = c.get(addr, 0) + 1
    VENUE_ADDRESS.update({k: max(c, key=c.get) for k, c in seen.items()})


_VENUE_GEO = {}


def venue_geo():
    """会場の場所と最寄り駅 {会場: {lat, lng, level, st}}。scripts/venue-geo.py が作る。無ければ空"""
    if not _VENUE_GEO:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'venue-geo.json'), encoding='utf-8') as f:
                _VENUE_GEO.update(json.load(f)['venues'])
        except (OSError, ValueError, KeyError):
            pass
    return _VENUE_GEO


def geo_of(ev, exact=True):
    """回の会場の場所。exact なら、会場そのものの位置が分かっているものだけ(町や市の代表点は返さない)"""
    g = venue_geo().get(venue_id(ev)) or {}
    return g if g.get('lat') and (not exact or g['level'] in ('hand', 'block', 'place')) else {}


def km_between(a, b):
    """2つの場所 {lat, lng} の直線距離(km)"""
    p = math.pi / 180
    h = (math.sin((b['lat'] - a['lat']) * p / 2) ** 2
         + math.cos(a['lat'] * p) * math.cos(b['lat'] * p) * math.sin((b['lng'] - a['lng']) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


def km_text(d):
    """直線距離の書き方。1km までは100m きざみ"""
    return f'約{max(1, round(d * 10)) * 100}m' if d < 0.95 else f'約{d:.1f}km' if d < 9.95 else f'約{round(d)}km'


def station_text(ev):
    """「大崎広小路駅から約300m、不動前駅から約500m（直線距離）」。場所が分からない回・駅が遠すぎる回は空"""
    st = geo_of(ev).get('st') or []
    parts = [f'{n if n.endswith("駅") else n + ("停留場" if tram else "駅")}から{km_text(d)}' for n, d, tram in st]
    return '、'.join(parts) + '（直線距離）' if parts else ''


def split_venue(ev):
    """会場名と住所に分ける。頁の会場欄、題名、構造化データ、地図が使う。

    events.json の location は「有楽町阪急メンズ東京 1階 メインベース（東京都千代田区有楽町2-5-1）」のように
    住所を括弧に入れて1つの文字列で持っている。括弧書きは読みにくいので、表示のときに分ける
    (2026-09-08 指摘)。データ側は触らない。括弧の中が都道府県名で始まるものだけ住所とみなす。
    「（雨天中止）」のような但し書きを住所の行に落とさないため。
    番地が無ければ、地図に渡している「会場名 都道府県…」の後ろ半分、同じ会場の別の回の住所の順に補う。
    町の名前が食い違うときは、その回に書いてあるほうを残す。
    """
    venue, addr = (ev.get('location') or ev.get('venue') or '').strip(), ''
    if not venue:
        return ('', '')
    m = re.search(r'[（(]([^（()）]+)[)）]\s*$', venue)
    if m and any(m.group(1).strip().startswith(p) for p in PREF_TO_REGION):
        venue, addr = venue[:m.start()].strip(), m.group(1).strip()
    on_map = None if _ADDRESS.search(venue) else _ADDRESS.search((ev.get('mapQuery') or '').strip())
    for more in (on_map.group(1) if on_map else '', VENUE_ADDRESS.get(venue_id(ev, venue), '')):
        if not re.search(r'\d', addr) and addr in more:
            addr = more
    head, _, tail = addr.replace('\u3000', ' ').rpartition(' ')
    while tail and tail in venue:   # 「…上座50 さくら植物園」の後ろは会場名の繰り返し
        addr = head
        head, _, tail = addr.rpartition(' ')
    return (venue, addr)


def place_name(ev):
    """一覧の構造化データに出す会場の名前。「調整中」や県名だけなど、会場として使えない値は空"""
    v = venue_display(ev.get('venue') or ev.get('location'))
    return '' if is_vague_venue(v) else v


def venue_key(v):
    """会場ページを束ねるキー。表記の揺れで同じ会場が割れるのを防ぐ。

    events.json の location は、新しく足した回ほど
    「会場名（都道府県…住所）」の形で住所を括弧書きしている。
    生の文字列でキーにすると、同じ会場でも住所の有無・空白の入れ方の
    違いだけで別ページに割れ、「複数回開催実績のある会場のみ」という
    会場ページの前提そのものが崩れる(2026-08-20 に9組の分裂を確認)。

    グルーピングのキーとスラッグの元は必ず同じ値にすること。
    別々にすると、キーは2つでスラッグは1つになり、
    後から書いたほうが前のページを黙って上書きする。
    """
    v = unicodedata.normalize('NFKC', (v or '')).strip()
    v = _VENUE_PAREN.sub('', v)
    return re.sub(r'\s+', '', v)


VENUE_ROMAJI = {venue_key(k): v for k, v in _VENUE_ROMAJI_RAW.items()}
VENUE_SLUG_REDIRECTS = {k: (venue_key(v) if v else None)
                        for k, v in _VENUE_REDIRECTS_RAW.items()}


# --- 同じ施設が会場ページで割れていないか (2026-10-09) ---
# location に区画(部屋・階・棟・広場)まで書くと、venue_key が区画ごとに別の値になり、
# 同じ施設の回が別々の会場ページに割れる。どちらも1件なら頁そのものが立たない。
# 2026-10-09 に29組を確認した。志摩中央公園は「屋根付きプロムナード」の2件だけで
# 別の頁が立ち、オキボタ(サンシャインシティ)は4回とも区画が違って頁が無く、
# Lier.多肉フェスティバルの福山2回は「小ホールE」「小ホールF」で割れていた。
# 約束は「location は施設名(＋住所の括弧書き)、区画は venue に書く」。
# audit venue_location_disagree の note と、10-08 に ISIJ(五反田TOCビル)で揃えた形と同じ。
# 末尾の語がこれで終わるものを区画とみなす。「館」は美術館・博物館を拾わないよう方角・本別新旧だけ
VENUE_SUBAREA_RE = re.compile(
    r'(?:室|棟|B?\d+F|\d+階|[本別新旧東西南北中]館|展示館|\d+号館|ホール[A-Z0-9]*|'
    r'広場|エリア|スペース|テラス|アトリウム|温室|ハウス内?|ギャラリー[A-Z0-9]*|'
    r'ルーム|ラウンジ|ロビー|ステージ|展示場|駐車場|プロムナード|特設会場|側|周辺|内|高架下|屋上)$')
_VENUE_GENERIC_HEAD = re.compile(r'^道の駅')

# 区画ではなく別の施設だと一次情報で確かめた組。{(短いほうのキー, 長いほうのキー): 理由}
# キーは venue_key() の値(空白なし・住所の括弧なし)。
VENUE_SPLIT_OK = {}


def _venue_norm(k):
    return _VENUE_GENERIC_HEAD.sub('', k)


def venue_split_groups(events):
    """同じ施設なのに venue_key が割れている組。[(県, 施設のキー, [割れているキー...])]

    次の3つの形を拾う(県が違えば別の施設。「市民会館」のような一般名は全国にある)。
    (a) 片方のキーがもう片方の先頭にある(4字以上): 志摩中央公園 / 志摩中央公園屋根付きプロムナード
    (b) 空白で区切った末尾の語だけが違い、両方の末尾が区画の語(VENUE_SUBAREA_RE):
        ビッグ・ローズ 小ホールE / ビッグ・ローズ 小ホールF。片方だけが区画の語なら拾わない
        (「大阪南港 ATCホール」と「大阪南港 インテックス」は別の施設)
    (c) 先頭の「道の駅」の有無だけが違う: 道の駅 富士川楽座 / 富士川楽座
    """
    seen = {}
    by_norm = {}
    by_base = {}
    for e in events:
        loc = (e.get('location') or '').strip()
        if is_vague_venue(loc):
            continue
        pref = e.get('prefecture') or ''
        k = venue_key(loc)
        n = _venue_norm(k)
        by_norm.setdefault((pref, n), set()).add(k)
        toks = unicodedata.normalize('NFKC', venue_display(loc)).split()
        if len(toks) >= 2:
            base = _venue_norm(''.join(toks[:-1]))
            if len(base) >= 4:
                by_base.setdefault((pref, base), set()).add((n, toks[-1]))
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    norms = sorted(by_norm)
    for pref, a in norms:
        if len(a) < 4:
            continue
        for pref2, b in norms:
            if pref2 == pref and b != a and b.startswith(a):
                union((pref, a), (pref, b))
    for (pref, base), ents in by_base.items():
        ns = sorted({n for n, _ in ents})
        if len(ns) >= 2 and all(VENUE_SUBAREA_RE.search(t) for _, t in ents):
            for n in ns[1:]:
                union((pref, ns[0]), (pref, n))
    groups = {}
    for node in norms:
        groups.setdefault(find(node), []).append(node)
    out = []
    for members in groups.values():
        keys = sorted({k for m in members for k in by_norm[m]}, key=lambda x: (len(x), x))
        if len(keys) < 2:
            continue
        short = keys[0]
        if all((short, k) in VENUE_SPLIT_OK for k in keys[1:]):
            continue
        out.append((members[0][0], short, keys))
    return sorted(out)

# --- 日付整形 ---

def date_to_japanese(date_str):
    """2026-05-03 → 2026年5月3日（日）"""
    if not date_str:
        return ''
    try:
        dt = datetime.strptime(date_str, '%Y-%m-%d')
        wd = WEEKDAYS_JA[dt.weekday()]
        return f'{dt.year}年{dt.month}月{dt.day}日（{wd}）'
    except ValueError:
        return date_str

def compact_date(e):
    """一覧用の YYYY.MM.DD(-DD / -MM.DD)。dateが無ければdateDisplayへフォールバック。"""
    d = e.get('date') or ''
    if not d:
        return e.get('dateDisplay') or '開催日未発表'
    de = e.get('dateEnd') or d
    s = f"{d[:4]}.{d[5:7]}.{d[8:10]}"
    if de and de != d:
        s += f"-{de[8:10]}" if de[5:7] == d[5:7] else f"-{de[5:7]}.{de[8:10]}"
    return s

# --- 本文に書かれた日付 (単一情報源) ---
# 「その文章はこの回の日付を名指ししているか」は、少なくとも2か所で要る。
#   1. 説明文が別の回の日付を書いていないか (audit.desc_date_mismatch)
#   2. 出典の頁がこの回の日付を書いているか (check-cancelled → audit)
# 2 を足すときに 1 の正規表現を写すところだった。写すと片方だけ賢くなるので
# ここに置く(sitelib_rule_duplicated が写しを止める)。
#
# 年は持たない。告知は「9月20日(日)」と書くほうが多く、年まで書く頁のほうが
# 少ない。年の食い違いは find_year_month_days() が別に見る。
# 数字と 年/月/日 の間の空白も許す(2026-09-30)。page_text_blob はタグを空白に
# 置き換えるので、WordPress のエディタが「<span>10</span><span>月</span>」と
# 1字ずつ装飾した頁は「10 月 17 日」になり、1つも日付を名乗らない頁に見えていた
# (魚町みらい広場。datesNamed=0 で出典の検査を素通りし、eventDateSeen=False)。
_MD_KANJI = re.compile(r'(\d{1,2})\s*月\s*(\d{1,2})\s*日')
# 「6/1(土)」形式。前年告知の貼り付けを実際に取り逃がしたので拾う
# (fujiyama-days-little-green-park-2026)。時刻 9:30 と比を巻き込まないよう
# 前後に数字・コロン・スラッシュが来る形は外す。
_MD_SLASH = re.compile(r'(?<![\d:/])(\d{1,2})/(\d{1,2})(?![\d/])')
# 「2026.10.10」「2026-10-10」「2026/10/10」形式
_YMD_SEP = re.compile(r'(\d{4})[./-](\d{1,2})[./-](\d{1,2})')
_YMD_KANJI = re.compile(r'(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日')


def _md_ok(m, d):
    return 1 <= m <= 12 and 1 <= d <= 31


def find_month_days(text, kanji_only=False):
    """本文から (月, 日) の集合を拾う。

    kanji_only=True は「◯月◯日」だけを見る。散文で日付を名乗っている頁か
    どうかの判定に使う。スラッシュ形は画像パス(/2026/09/)やページ送りにも
    現れるので、「日付が書いてある」ことの根拠には弱い。
    """
    t = text or ''
    out = {(int(a), int(b)) for a, b in _MD_KANJI.findall(t) if _md_ok(int(a), int(b))}
    if kanji_only:
        return out
    out |= {(int(a), int(b)) for a, b in _MD_SLASH.findall(t) if _md_ok(int(a), int(b))}
    out |= {(int(a), int(b)) for _y, a, b in _YMD_SEP.findall(t) if _md_ok(int(a), int(b))}
    return out


def find_year_month_days(text):
    """本文から (年, 月, 日) を拾う。年を名乗っている形だけ。"""
    out = set()
    for y, m, d in _YMD_KANJI.findall(text or ''):
        if _md_ok(int(m), int(d)):
            out.add((int(y), int(m), int(d)))
    for y, m, d in _YMD_SEP.findall(text or ''):
        if _md_ok(int(m), int(d)):
            out.add((int(y), int(m), int(d)))
    return out


def event_month_days(e, max_days=400):
    """会期の全日を (月, 日) の集合で返す。単日なら1要素。"""
    d, de = event_span(e)
    if not d:
        return set()
    try:
        cur = date.fromisoformat(d)
        end = date.fromisoformat(de or d)
    except ValueError:
        return set()
    out = set()
    while cur <= end and (end - cur).days < max_days:
        out.add((cur.month, cur.day))
        cur += timedelta(days=1)
    return out


# --- 時間軸 (単一情報源) ---
# 一覧の並び順と「開催予定」の判定に開始日だけを使うと、同じ原因から
# 逆向きの事故が2つ出る。
#   1. 会期の長い回が開始日の古さで一覧の先頭に居座る
#      (MOLLIS EXHIBIT 2026 は会期49日、トップ一覧の1位を1か月以上占有)
#   2. date >= today を外れるので、開催中の回がランディングで終了扱いに落ちる
#      (/pref/tokyo/ で開催中の MOLLIS が終了済みの回に混ざり23番目)
# this-month が 2026-08-18 に同じ型の不具合で dateEnd 基準へ直されたが、
# 規則が各ジェネレータとフロントに散っていたため他が直らなかった。
# 「今」の定義はここだけに置く。ジェネレータもフロント(status-auto.js)も従う。

LONG_RUN_DAYS = 4      # 会期がこの日数以上を「長期開催」とみなす
FAR_FUTURE = '9999-12-31'

# 説明文の下限字数。「短い説明文」の単一情報源。
# 2026-08-24 に 70字→50字へ揃えたとき、同じ数字が
#   audit.py の is_thin / short_descriptions、check_events.py、
#   enrich_events.py の _quality_ok、listing-policy.json の shortDescriptions.threshold
# の5か所にリテラルで散っていた。以前この不一致(thin=50 / check=70 / enrich=120)が
# 「短い回を優先処理しているのに 'too short' で捨てる」という取りこぼしを生んでいる。
# 数字ではなくこの定数を参照する。audit.py の desc_min_chars_drift が写しを検出する。
DESC_MIN_CHARS = 50

# 人が裏取りして書いた説明文を、週次エンリッチのスクレイプで上書きしない期間。
# 2026-08-27 に enrich_events.py へ入れたが、目印が updatedAt だけだったため
# 新規登録で入れ忘れると保護が一切効かなかった(2026-08-28 に30件が無防備で発覚。
# 週次エンリッチの2日前だった)。
# 「入れ忘れない」は運用で守れないので、addedDate でも守れるようにする。
# ただし addedDate 側は実体のある本文に限る。短いスタブを保護すると、
# いちばん埋めてほしい回を14日間エンリッチの対象外にしてしまう。
DESC_PROTECT_DAYS = 14


def desc_is_protected(e, today=None):
    """説明文をスクレイプで上書きしてはならない回か。

    enrich_events.py(書き込み側)と audit.py(検出側)の単一情報源。
    どちらか片方に書くと、翌週の巡回が同じ本文を書き戻す。
    """
    ref = today or today_jst()
    try:
        ref = date.fromisoformat(str(ref)[:10])
    except ValueError:
        return False
    limit = ref - timedelta(days=DESC_PROTECT_DAYS)

    def _within(v):
        v = (v or '').strip()[:10]
        if len(v) < 10:
            return False
        try:
            return date.fromisoformat(v) >= limit
        except ValueError:
            return False

    if _within(e.get('updatedAt')):
        return True
    return (_within(e.get('addedDate'))
            and len((e.get('description') or '').strip()) >= DESC_MIN_CHARS)


# 終了イベントを一覧に残す期間。「いつまで見せるか」の単一情報源。
# 従来は status-auto.js の HIDE_AFTER_DAYS=14(display:none)と
# sync-index-cards.py の KEEP_PAST=12(HTMLから物理削除)に別々の単位で置かれ、
# 全日程の26%で両者が食い違っていた(2026-08-20に統合)。
# display:none はDOMもHTMLの重さも減らさないので、肥大化を止めるのは物理削除の側。
# 日数を主にし、件数は異常時の安全弁として上限だけ持つ。
# 実測: ある日から見て直近14日に終わった回は中央値1件・最大34件(2026-08-03)。
# 一覧の初期表示は list-ui.js が「段数×列数」で決める(PC 3段 / SP 5段)。
# 列数は画面幅で変わるので、いちばん少なくなる組み合わせ(SP 2列×5段=10)を
# ここでの下限とする。「もっと見る」ボタンを出すかどうかの判定にだけ使う。
# 12固定にすると、11件のときSPでは10件しか出ないのにボタンが無くなる。
CARDS_PER_PAGE = 10
PAST_CARDS_INIT = 4    # 終了セクションの初期表示件数。list-ui.js と同値
PAST_KEEP_DAYS = 14
PAST_KEEP_MAX = 40     # 上限。実測最大34件を通し、暴走だけ止める
PAST_KEEP_LABEL = f'過去{PAST_KEEP_DAYS}日以内'


def event_span(e):
    """(開始日, 終了日) を ISO 文字列で返す。開始日が無ければ ('', '')。"""
    d = (e.get('date') or '').strip()
    if not d:
        return '', ''
    return d, ((e.get('dateEnd') or '').strip() or d)


def event_days(e):
    """会期日数。開始日が無い / 日付が壊れている回は None。"""
    d, de = event_span(e)
    if not d:
        return None
    try:
        return (date.fromisoformat(de) - date.fromisoformat(d)).days + 1
    except ValueError:
        return None


def is_long_run(e, threshold=LONG_RUN_DAYS):
    """長期開催か。2〜3日の週末開催は一覧本体に混ぜるので長期に含めない。"""
    n = event_days(e)
    return n is not None and n >= threshold


CANCELLED_STATUSES = ('cancelled', 'postponed')


_IG_PROFILE_RE = re.compile(r'instagram\.com/([A-Za-z0-9_.]+)/?(?:$|[?#])')
_IG_NON_HANDLES = frozenset({'p', 'reel', 'reels', 'tv', 'explore', 'stories', 'accounts'})


ORGANIZER_PAGE_MIN = 2   # 主催の頁を作る掲載件数の下限。会場の頁と同じ
ORGANIZER_INDEX_MIN = 3  # これ未満の主催の頁は noindex(薄い頁にしない)
VENUE_INDEX_MIN = 3      # 予定が無く、掲載がこれ未満の会場の頁は noindex(同じ理由)


def organizer_key(e):
    """主催の頁の鍵。organizerIg の handle(小文字)。形が崩れていれば空(audit.organizer_ig_format が出す)"""
    h = str(e.get('organizerIg') or '').strip().lstrip('@').lower()
    return h if re.fullmatch(r'[a-z0-9._]{1,30}', h) else ''


def organizer_pages(events):
    """主催の頁を作る相手。{handle: {'name': 表示名, 'events': [回...]}}(2026-11-09)。

    主催の名前で探す人に、その主催の予定と実績をまとめて見せる。掲載が2件以上の主催だけ。
    表示名は回の organizer で最も多い書き方(同数なら短いほう)。無ければ @handle。
    generate-landing-pages.py(頁)と build-detail-pages.py(回の頁からの導線)が同じ結果を使う。
    """
    from collections import Counter
    by = {}
    for e in events:
        k = organizer_key(e)
        if k:
            by.setdefault(k, []).append(e)
    out = {}
    for k, evs in by.items():
        if len(evs) < ORGANIZER_PAGE_MIN:
            continue
        names = Counter(str(e.get('organizer') or '').strip() for e in evs)
        names.pop('', None)
        if names:
            top = max(names.values())
            name = min((n for n, c in names.items() if c == top), key=len)
        else:
            name = '@' + k
        out[k] = {'name': name, 'events': evs}
    # 別の handle が同じ名前を名乗る主催は、題名が重複しないよう handle を添える
    seen = Counter(o['name'] for o in out.values())
    for k, o in out.items():
        if seen[o['name']] > 1:
            o['name'] = f"{o['name']}(@{k})"
    return out


# --- 出店者 (2026-12-30) ---
# 主催の投稿から読んだ、回ごとの出店者(scripts/extract-vendors.py が event-vendors.json に貯める)。
# 回の頁の「出店者」と、店の頁(/shop/<handle>/)が同じ台帳を使う。
SHOP_PAGE_MIN = 2    # 店の頁を作る出店の回数
SHOP_INDEX_MIN = 4   # これ未満の店の頁は noindex(薄い頁にしない)
# 店の頁を検索に出すか。AdSense の審査が「有用性の低いコンテンツ」で通っていないあいだは、一覧だけの頁を
# まとめて増やさない。審査が通ったら True にする(サイト内の導線と店の索引は、False でも働く)
SHOP_IN_SEARCH = False


def shop_indexable(evs):
    return SHOP_IN_SEARCH and len(evs) >= SHOP_INDEX_MIN


def event_vendors(path=None):
    """{slug: {'src': 投稿, 'on': 投稿の日, 'shops': {handle: 店名}}}。載せない約束の店は外す"""
    try:
        with open(path or os.path.join(_REPO, 'event-vendors.json'), encoding='utf-8') as f:
            got = json.load(f).get('events') or {}
    except (OSError, ValueError):
        return {}
    out = set((listing_policy().get('vendorOptOut') or {}).get('handles') or [])
    out |= {(o.get('ig') or '').lower() for o in optout_organizers()}
    return {s: {**v, 'shops': {h: n for h, n in v['shops'].items() if h not in out}} for s, v in got.items()}


def shop_book(events, vendors=None):
    """店の台帳。{handle: {'name': 店名, 'title': 題名に使う店名, 'events': [出店した回...]}}

    店名は、主催ごとに書き方が違う(BLUE OCEAN / Blue Ocean)。記号と大文字を落として同じになる書き方を
    1つに数え、最も多い組の最も多い書き方を採る。どの投稿にも店名が無ければ空(頁は作らない)。
    """
    from collections import Counter, defaultdict
    by_slug = {e.get('slug'): e for e in events}
    names, evs = defaultdict(lambda: defaultdict(Counter)), defaultdict(list)
    vendors = event_vendors() if vendors is None else vendors
    all_handles = {h for v in vendors.values() for h in v['shops']}
    for slug, v in vendors.items():
        e = by_slug.get(slug)
        if not e or is_cancelled(e):
            continue
        for h, n in v['shops'].items():
            evs[h].append(e)
            # 別の店の handle が店名の位置に入っていることがある(2つの店を1行に書いた一覧)
            if n and (n.lower() == h or n.lower() not in all_handles) and not re.fullmatch(r'[a-z0-9]*[_.0-9][a-z0-9_.]*', n):
                names[h][name_key_text(n)][n] += 1
    out = {}
    for h, es in evs.items():
        name = ''
        if names[h]:
            group = max(names[h].values(), key=lambda c: (sum(c.values()), max(map(len, c))))
            name = max(group.items(), key=lambda x: (x[1], x[0]))[0]
        out[h] = {'name': name, 'events': es}
    seen = Counter(o['name'] for o in out.values() if len(o['events']) >= SHOP_PAGE_MIN)
    for h, o in out.items():
        # 同じ名前の店が2つあれば、題名が重ならないよう handle を添える
        o['title'] = f"{o['name']}(@{h})" if o['name'] and seen[o['name']] > 1 else o['name']
    return out


def shop_url(handle, book, orgs):
    """店の頁。主催の頁を持つ店はそちらに寄せる(同じ相手の頁を2つ作らない)。頁が無ければ空。

    店名の分からない相手の頁は作らない。愛好会の催しには、個人の出品者が handle だけで並ぶ。
    """
    if handle in orgs:
        return f'/organizer/{handle}/'
    o = book.get(handle) or {}
    return f'/shop/{handle}/' if o.get('name') and len(o.get('events') or ()) >= SHOP_PAGE_MIN else ''


def _brand_head(name):
    """回の名前から、回ごとに変わる部分(回数・年月・会場・括弧書き)を落とした頭"""
    n = re.sub(r'^\s*第\s*[0-9０-９]+\s*回\s*', '', str(name or '').strip())
    n = re.split(r'\s+in\s+|\s+at\s+|\s+IN\s+|[（(【「]|\s*[-－–—]\s*|\s+vol\.?|\s+ver\.?|\s*(?:19|20)\d\d', n, maxsplit=1,
                 flags=re.I)[0]
    return re.sub(r'\s*\d+(?:st|nd|rd|th)?\s*$', '', n).strip(' 　・,、')


def organizer_brand(name, evs):
    """主催の回に共通する催しの名前。無いか、主催名と同じなら空(2026-12-30)。

    「オキボタ MAX 2027 in …」「オキボタ 有楽町マルイ」→ オキボタ。半分以上の回(3回以上)の名前が
    同じ語で始まるとき、その語までを催しの名前とみなす。表記(大文字・空白)は多い書き方を採る。
    """
    from collections import Counter
    heads = [h for h in (_brand_head(e.get('name')) for e in evs) if h]
    need = max(3, -(-len(evs) // 2))
    c, label = Counter(), {}
    for h in heads:
        words = h.split()
        seen = set()
        for i in range(1, len(words) + 1):
            head = ' '.join(words[:i])
            k = name_key_text(head)
            if len(k) >= 3 and k not in seen:
                seen.add(k)
                c[k] += 1
                label.setdefault(k, Counter())[head] += 1
    ok = [k for k, n in c.items() if n >= need]
    if not ok:
        return ''
    # 同じ数だけ共通するなら長いほう(Lier.多肉フェスティバル)。数が違えば、主催名と重ならない長いものから
    k = max(ok, key=lambda x: (c[x], len(x)))
    nk = name_key_text(re.sub(r'[（(]?@[\w.]+[)）]?', '', name))
    # 主催名が催しの名前そのものか、その頭なら、主催名だけで足りる。「ボタニカル横丁実行委員会」のように
    # 主催名のほうが長いときは、探す人が打つ催しの名前を出す
    if nk and (nk in k or (k in nk and '実行委員会' not in name)):
        return ''
    return label[k].most_common(1)[0][0]


def _organizer_name_forms(name):
    """主催名の比べ方。記号と空白を落とした全体、括弧を除いた部分、括弧の中身"""
    import unicodedata
    n = unicodedata.normalize('NFKC', str(name or '')).lower()
    key = lambda s: re.sub(r'[^\w]|_', '', s)
    full = key(n)
    forms = {full}
    m = re.fullmatch(r'\s*(.+?)\s*\((.+?)\)\s*', n)
    if m:
        forms |= {key(m.group(1)), key(m.group(2))}
    forms.discard('')
    return full, forms


def organizer_name_variants(events):
    """同じ organizerIg の回で、主催名が記号・空白・括弧の併記だけ違う組。

    返り値: [(handle, {表記: [slug, ...]}), ...]
    主催の頁の題名は最多の表記を採るので、割れていると題名が回によって変わり、回の頁の主催欄も揃わない。
    店舗名の付け足し(「プロトリーフ」と「プロトリーフ二子玉川本店」)や共催の併記は別の表記として数えない。
    """
    by = {}
    for e in events or []:
        k = organizer_key(e)
        nm = str(e.get('organizer') or '').strip()
        if k and nm:
            by.setdefault(k, {}).setdefault(nm, []).append(e.get('slug'))
    out = []
    for k, names in by.items():
        if len(names) < 2:
            continue
        info = {nm: _organizer_name_forms(nm) for nm in names}
        hit = {}
        lst = sorted(names)
        for i, a in enumerate(lst):
            for b in lst[i + 1:]:
                fa, sa = info[a]
                fb, sb = info[b]
                if fa == fb or fa in sb or fb in sa:
                    hit[a] = names[a]
                    hit[b] = names[b]
        if hit:
            out.append((k, hit))
    return sorted(out)


def _self_test_organizer_name_variants():
    """organizer_name_variants の自己テスト。audit.organizer_name_variant が毎回呼ぶ。"""
    bad = []
    def ev(slug, org, ig='x'):
        return {'slug': slug, 'organizer': org, 'organizerIg': ig}
    cases = [
        ('末尾の記号だけ違う', [ev('a', 'Heartplants'), ev('b', 'Heartplants.')], 1),
        ('括弧の併記と中身だけ', [ev('a', 'temo（てものね）'), ev('b', 'てものね')], 1),
        ('括弧の併記と外側だけ', [ev('a', 'temo（てものね）'), ev('b', 'temo')], 1),
        ('空白だけ違う', [ev('a', 'Lier succulent'), ev('b', 'Lier.succulent')], 1),
        ('店舗名の付け足しは数えない', [ev('a', 'プロトリーフ'), ev('b', 'プロトリーフ二子玉川本店')], 0),
        ('共催の併記は数えない', [ev('a', 'ナガサコファーム'), ev('b', 'ナガサコファーム × n2_plants')], 0),
        ('別の handle は数えない', [ev('a', 'Heartplants', 'x'), ev('b', 'Heartplants.', 'y')], 0),
        ('同じ表記は数えない', [ev('a', 'てものね'), ev('b', 'てものね')], 0),
    ]
    for label, evs, want in cases:
        got = len(organizer_name_variants(evs))
        if got != want:
            bad.append(f'{label}: 期待 {want}組 / 実際 {got}組')
    return bad


def organizer_page_url(handle):
    return f'/organizer/{handle}/'


def organizer_ig_handles(e):
    """その回の主催の Instagram ハンドル(小文字の集合)。organizerIg と、url / sourceUrl が
    プロフィールを指すときのハンドル。

    中止の見張り(ig-organizer-watch.upcoming_by_org)・未掲載の日付(all_by_org)・
    監査 organizer_ig_unknown と、主催の投稿の時間・会期の照合が同じ規則で引く(2026-10-24)。
    2026-10-25 に同じことをしていた event_ig_accounts と2つ目の _IG_PROFILE_RE を消した
    (後に定義した正規表現がこちらの名前を上書きしていた)。それまで中止の見張りは
    organizerIg しか見ておらず、url だけがプロフィールの回(garden link festa・
    なばなの里の多肉マルシェ)は、未掲載の日付は見ているのに中止の告知は見ていなかった。
    """
    hs = set()
    u = (e.get('organizerIg') or '').strip().lstrip('@').lower()
    if u:
        hs.add(u)
    for k in ('url', 'sourceUrl'):
        m = _IG_PROFILE_RE.search(e.get(k) or '')
        if m and m.group(1).lower() not in _IG_NON_HANDLES:
            hs.add(m.group(1).lower())
    return hs


def organizer_ig_resolved(e):
    """主催の Instagram が分かっているか、無いと確かめた回か(監査 organizer_ig_unknown)。

    organizerIgNone: true は「主催の IG は無い」と確かめた印(2026-10-24)。読み手は監査だけだったが、
    監査は自分を読み手と数えない(event_field_unread)ので、初めて値を書いた 10-25 に
    「どのスクリプトも読んでいない」と鳴った。判定はここに置く。
    """
    return bool(organizer_ig_handles(e)) or e.get('organizerIgNone') is True


def is_cancelled(e):
    """開催されないことが確定した回。

    削除ではなく中止として残す。消すと URL が 404 になり、共有された
    リンクやブックマークを踏んだ人に何も伝わらないまま当日を迎える。
    「◯◯ 中止」で検索して来た人に答えるのも一覧サイトの仕事。
    """
    return str(e.get('eventStatus') or '').lower() in CANCELLED_STATUSES


def cancel_label(e):
    st = str(e.get('eventStatus') or '').lower()
    return {'cancelled': '中止', 'postponed': '延期'}.get(st, '')


# events.json の eventStatus → schema.org の eventStatus(2026-10-25 に1か所へ)。
# 詳細頁の JSON-LD だけがこの表を持ち、トップ・地図・カレンダーの ItemList は
# EventScheduled を書き込んでいた。tbd は会場未定の回でサイト独自の値(EventScheduled)。
SCHEMA_EVENT_STATUS = {
    'confirmed': 'EventScheduled',
    'tbd': 'EventScheduled',
    'cancelled': 'EventCancelled',
    'postponed': 'EventPostponed',
    'rescheduled': 'EventRescheduled',
    'movedonline': 'EventMovedOnline',
}


def schema_event_status(e):
    """schema.org の eventStatus の名前。知らない値は EventScheduled(監査 unknown_event_status が拾う)"""
    return SCHEMA_EVENT_STATUS.get(str(e.get('eventStatus') or 'confirmed').lower(), 'EventScheduled')


def previous_start_date(e):
    """日程を変えた回の当初の開始日(YYYY-MM-DD)。無ければ ''。

    台風などで別の日へ移した回は、slug(URL)を変えずに eventStatus を rescheduled、
    previousStartDate に当初の開始日を書く(2026-10-25 Bota Bro Garden 10/25→11/1)。
    Google は previousStartDate を EventRescheduled とだけ組ませるので、
    rescheduled でない回の値は使わない(監査 previous_start_date_invalid が拾う)。
    """
    v = str(e.get('previousStartDate') or '').strip()
    if (re.fullmatch(r'\d{4}-\d{2}-\d{2}', v)
            and str(e.get('eventStatus') or '').lower() == 'rescheduled'):
        return v
    return ''


def _self_test_rescheduled():
    """schema_event_status / previous_start_date の自己テスト。失敗の説明のリスト(空なら通過)"""
    cases = [
        ('rescheduled', schema_event_status({'eventStatus': 'rescheduled'}), 'EventRescheduled'),
        ('未記入は予定どおり', schema_event_status({}), 'EventScheduled'),
        ('tbd は予定どおり', schema_event_status({'eventStatus': 'tbd'}), 'EventScheduled'),
        ('大文字の中止', schema_event_status({'eventStatus': 'Cancelled'}), 'EventCancelled'),
        ('当初の開始日', previous_start_date({'eventStatus': 'rescheduled', 'previousStartDate': '2026-10-25'}),
         '2026-10-25'),
        ('rescheduled でなければ使わない', previous_start_date({'previousStartDate': '2026-10-25'}), ''),
        ('日付の形でなければ使わない',
         previous_start_date({'eventStatus': 'rescheduled', 'previousStartDate': '10/25'}), ''),
    ]
    return [f'{name}: {got!r} != {want!r}' for name, got, want in cases if got != want]


def event_phase(e, today=None):
    """'past' | 'ongoing' | 'upcoming' | 'undated'

    終了日で判定する。開始日で判定すると開催中の回が終了扱いになる。
    """
    d, de = event_span(e)
    if not d:
        return 'undated'
    t = today or today_jst()
    if de < t:
        return 'past'
    if d <= t:
        return 'ongoing'
    return 'upcoming'


def is_upcoming(e, today=None):
    """一覧・フィード・ランディングの「開催予定」側に出すか。開催中を含む。

    中止・延期の回は外す。詳細ページは残すが、予定として数えない。
    件数バッジ・カレンダー・iCal・RSS がすべてここを見ているので、
    1か所で外せば全部に効く。
    """
    if is_cancelled(e):
        return False
    return event_phase(e, today) in ('ongoing', 'upcoming', 'undated')


def is_ongoing(e, today=None):
    return event_phase(e, today) == 'ongoing'


def is_long_ongoing(e, today=None, threshold=LONG_RUN_DAYS):
    """一覧本体から外して「開催中」の枠に出す回。"""
    return event_phase(e, today) == 'ongoing' and is_long_run(e, threshold)


def is_recent_past(e, today=None, keep_days=None):
    """終了しているが一覧に残す範囲か。会期の終わりからの経過日数で判定する。

    開始日で数えると、会期の長い回が終わった直後から消える。
    """
    d, de = event_span(e)
    if not d:
        return False
    t = today or today_jst()
    if de >= t:
        return False
    try:
        gone = (date.fromisoformat(t) - date.fromisoformat(de)).days
    except ValueError:
        return False
    return gone <= (keep_days if keep_days is not None else PAST_KEEP_DAYS)


def list_sort_key(e, today=None):
    """一覧の並び順(昇順)の単一情報源。

    開催中の回は「今日始まる回」と同じ位置に置く。開始日のままだと
    会期の長さに比例して先頭へ寄り、会期のあいだ居座る。
    同じ日付では今日始まる回を先に、会期の途中の回を後ろに置く。
    """
    t = today or today_jst()
    d, de = event_span(e)
    name = e.get('name') or ''
    if not d:
        return (FAR_FUTURE, 2, FAR_FUTURE, name)
    if de < t:
        return (d, 0, d, name)          # past はここでは順序を変えない
    return ((d if d > t else t), (1 if d < t else 0), d, name)


def ongoing_sort_key(e, today=None):
    """「開催中」枠の並び順。会期の終わりが近い回を先に出す。"""
    d, de = event_span(e)
    return (de or FAR_FUTURE, d or FAR_FUTURE, e.get('name') or '')


def split_ongoing(evs, today=None, threshold=LONG_RUN_DAYS):
    """(開催中の長期, 一覧本体) に分ける。どちらも規定の順に並べて返す。"""
    t = today or today_jst()
    ong = [e for e in evs if is_long_ongoing(e, t, threshold)]
    rest = [e for e in evs if not is_long_ongoing(e, t, threshold)]
    ong.sort(key=lambda e: ongoing_sort_key(e, t))
    rest.sort(key=lambda e: list_sort_key(e, t))
    return ong, rest


# --- シリーズ名正規化 (開催履歴の同名イベント束ね) ---

_SEASON_WORDS = r'(spring|summer|autumn|fall|winter|春|夏|秋|冬|new\s*year)'

def normalize_series_name(name):
    """イベント名からシリーズ判定用キーを作る。回数・年・季節・開催地表記を除去。"""
    s = unicodedata.normalize('NFKC', (name or '')).lower()
    s = re.sub(r'vol\.?\s*\d+', ' ', s)
    s = re.sub(r'第\s*\d+\s*回', ' ', s)
    s = re.sub(r'\d+(st|nd|rd|th)\b', ' ', s)
    s = re.sub(r'(19|20)\d{2}', ' ', s)
    s = re.sub(_SEASON_WORDS, ' ', s)
    s = re.sub(r'\bin\s+\S+', ' ', s)
    s = re.sub(r'[#＃]?\d+', ' ', s)
    s = re.sub(r'[^0-9a-zぁ-んァ-ヶ一-龠ー]+', '', s)
    return s


# --- シリーズ名の表記の割れ (2026-10-13) ---
# 多肉だョ！全員集合 は 10-10〜12 の3日間、とっとり花回廊・第15回 金沢が「だヨ」、第17回 津山・第18回 福山が「だョ」で
# 載っていた。NFKC は小書きの仮名を畳まないので normalize_series_name のキーが2つに割れ、詳細頁の
# 「このイベントの開催履歴・関連回」(build-detail-pages.series_events)は とっとり花回廊 に 金沢 しか出さず、
# 開催予定の 津山・福山 が消えていた(10-12 の版の頁で確認)。同じキーで束ねる make_nearby_events の同シリーズ除外と
# generate-watchlist の「次回開催待ちシリーズ」も割れる。どの検査も名前の書き分けを見ていなかった。
# 仮名の書き分けだけを畳んだキーで束ね、元のキーが2つ以上あれば割れとみなす。
# 束ねる幅は小書き/並字・ひらがな/カタカナ・長音の有無・ヴ行/バ行まで。漢字の異体字や英字の綴りは見ない。
_SERIES_SMALL_KANA = str.maketrans('ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎ',
                                   'アイウエオツヤユヨワカケあいうえおつやゆよわ')
_SERIES_VU_ROW = (('ヴァ', 'バ'), ('ヴィ', 'ビ'), ('ヴェ', 'ベ'), ('ヴォ', 'ボ'), ('ヴ', 'ブ'))


def series_name_loose_key(name):
    """normalize_series_name のキーを、仮名の書き分け(小書き・ひらがな/カタカナ・長音・ヴ)で畳んだもの。"""
    s = normalize_series_name(name).translate(_SERIES_SMALL_KANA)
    s = ''.join(chr(ord(c) + 0x60) if 'ぁ' <= c <= 'ゖ' else c for c in s)
    for a, b in _SERIES_VU_ROW:
        s = s.replace(a, b)
    return s.replace('ー', '')


def series_name_variants(events, min_len=4):
    """同じシリーズなのに normalize_series_name が別のキーを返す名前の組。

    返り値: [(畳んだキー, {元のキー: [(slug, name), ...]}), ...]
    min_len は series_events・generate-watchlist が束ねる下限(4字)に合わせる(それより短いキーは束ねられない)。
    organizerIg が両方にあって違う組は数えない(別の主催がたまたま似た一般語の名前を使う場合)。
    片方に organizerIg が無い組は数える(第15回 金沢は organizerIg が無かった)。
    """
    groups = {}
    for e in events or []:
        name = e.get('name') or ''
        k = normalize_series_name(name)
        if len(k) < min_len:
            continue
        groups.setdefault(series_name_loose_key(name), {}).setdefault(k, []).append(e)
    out = []
    for lk, by_key in groups.items():
        if len(by_key) < 2:
            continue
        keys = sorted(by_key)
        linked = False
        for i, ka in enumerate(keys):
            for kb in keys[i + 1:]:
                for a in by_key[ka]:
                    ia = (a.get('organizerIg') or '').strip().lower()
                    for b in by_key[kb]:
                        ib = (b.get('organizerIg') or '').strip().lower()
                        if not ia or not ib or ia == ib:
                            linked = True
                            break
                    if linked:
                        break
                if linked:
                    break
            if linked:
                break
        if linked:
            out.append((lk, {k: [(e.get('slug'), e.get('name') or '') for e in by_key[k]] for k in keys}))
    return sorted(out)


def _self_test_series_name_variants():
    """series_name_variants の自己テスト。audit.series_name_variant が毎回呼び、失敗を同じ検査の行に出す。"""
    bad = []
    def ev(slug, name, ig=None):
        return {'slug': slug, 'name': name, 'organizerIg': ig}
    cases = [
        ('小書きと並字(10-10〜12 の実例)', [ev('a', '多肉だヨ！全員集合 in とっとり花回廊', 'x'),
                                         ev('b', '第17回 多肉だョ！全員集合 in 津山', 'x')], 1),
        ('片方に organizerIg が無い', [ev('a', '第15回 多肉だヨ！全員集合 in 金沢'),
                                     ev('b', '第18回 多肉だョ！全員集合 in 福山', 'x')], 1),
        ('ひらがなとカタカナ', [ev('a', 'たにくまーけっと vol.2', 'x'), ev('b', 'タニクマーケット vol.3', 'x')], 1),
        ('長音の有無', [ev('a', 'ボタニカルマーケット', 'x'), ev('b', 'ボタニカルマケット', 'x')], 1),
        ('別の主催の似た名前は数えない', [ev('a', 'グリーンマーケット', 'x'), ev('b', 'グリーンマーケツト', 'y')], 0),
        ('同じ表記は数えない', [ev('a', '第17回 多肉だョ！全員集合 in 津山', 'x'),
                              ev('b', '第18回 多肉だョ！全員集合 in 福山', 'x')], 0),
        ('束ねる下限(4字)より短いキーは見ない', [ev('a', 'たにく', 'x'), ev('b', 'タニク', 'x')], 0),
    ]
    for label, evs, want in cases:
        got = len(series_name_variants(evs))
        if got != want:
            bad.append(f'{label}: 期待 {want}組 / 実際 {got}組')
    return bad

# --- 共通HTMLフラグメント (単一情報源) ---

# AdSense。2026-07-30 に撤去したが 2026-09-16 に再申請を決めて戻した。
# **定義だけあって誰も使っていない状態が撤去後もずっと続いていた**ので、
# 今回は head_open / detail.html.tmpl / sync-footers の3経路すべてを
# この定数に向け、監査 adsense_tag_missing が全頁の実在を見る。
ADSENSE_HEAD = (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js'
                f'?client={ADSENSE_CLIENT}" crossorigin="anonymous"></script>\n'
                f'  <meta name="google-adsense-account" content="{ADSENSE_CLIENT}">')

GTAG_HEAD = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>\n'
             f"  <script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}"
             f"gtag('js',new Date());gtag('config','{GA_ID}');</script>")

# 計測タグの唯一の持ち主。detail.html.tmpl は {{analyticsHead}} で受け取り、
# head_open は直に埋め、root直下の手書きHTMLは sync-footers が正規化する。
# 2026-09-16 までは同じ gtag が3箇所に直書きされていた。
ANALYTICS_HEAD = GTAG_HEAD + '\n  ' + ADSENSE_HEAD


def adsense_head(noindex=False):
    """noindex の頁には広告のタグを出さない。**この判断はサイトの既存方針。**

    generate-landing-pages.aff_block が 2026-07-30 から
    「noindexの薄いページには出さない(薄頁×広告を避ける)」でアフィリ枠を
    外している。2026-09-16 に AdSense を戻したとき全頁に入れてしまい、
    自分の方針を破っていた。AdSense の Valuable Inventory は
    「広告だけで中身の無い頁に広告を出すな」と言っており、
    終了30日超のアーカイブ219頁はまさにそれに当たる。

    GA は全頁に残す。見たいのは広告の有無と関係ない。
    """
    return '' if noindex else '  ' + ADSENSE_HEAD + '\n'


def analytics_head(noindex=False):
    """detail.html.tmpl の {{analyticsHead}} に入る一式。"""
    return GTAG_HEAD + ('\n  ' + ADSENSE_HEAD if not noindex else '')

# ナビの行き先。ヘッダーのメニューはこれを唯一の元にする。
NAV_LINKS = (
    ('/', 'ホーム'),
    ('/calendar.html', 'カレンダー'),
    ('/map.html', 'マップ'),
    ('/shop/', 'お店から探す'),
    ('/guides/', '植物ガイド'),
    ('/about.html', 'サイトについて'),
    ('/contact.html', 'お問い合わせ'),
    ('/listing.html', '掲載申請'),
    ('/recruit/', '出店者募集'),
    ('/category/sokubai.html', '即売会一覧'),
    ('/category/marche.html', 'マルシェ一覧'),
    ('/category/large.html', '大型イベント一覧'),
    ('/category/exhibition.html', '展示会一覧'),
)

IKITAI_HEART_SVG = ('<svg class="ikitai-heart" viewBox="0 0 24 24">'
                    '<path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06'
                    'a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06'
                    'a5.5 5.5 0 0 0 0-7.78z"/></svg>')


def nav_overlay_html():
    """SPのメニューの中身。手書きの頁(トップ・カレンダー・マップなど)には sync-footers.py が同じものを入れる。

    2026-12-31 まで手書きの13頁は自前のメニューを持っていて、12-30 に足した「お店から探す」が
    いちばん見られるトップのメニューに無かった。"""
    links = ''.join('\n      <a href="%s">%s</a>' % (u, html_escape(n)) for u, n in NAV_LINKS)
    return (
        '  <nav class="nav-overlay" id="navOverlay">\n'
        '    <div class="nav-overlay-inner">' + links + '\n'
        # サイト公式のIG。2026-09-22 まで運営者の個人アカウント
        # @m.z.plants を指していた。公式 @agave_navi の開設にあわせて
        # 張り替えた。**個人アカウントは運営者情報ページにだけ残す。**
        # メニューの INSTAGRAM は「このサイトの発信」を期待して押される
        '      <a href="https://www.instagram.com/agave_navi/" target="_blank"'
        ' rel="noopener">INSTAGRAM</a>\n'
        '      <a href="/ikitai.html" class="nav-ikitai-link">'
        + IKITAI_HEART_SVG + ' 行きたいリスト</a>\n'
        '    </div>\n'
        '  </nav>')


def site_nav():
    """SPのメニュー。ヘッダーのハンバーガーで開く。

    以前は site_header() にこれが入っておらず、生成ページ全部
    (詳細145・地域/県/タグ/カテゴリ106・ガイド)にナビが無かった。
    SPで詳細を開くと、トップに戻る導線がロゴだけだった(2026-09-08 指摘)。
    開閉の実装は nav.js が唯一の持ち主。
    """
    return (
        nav_overlay_html() + '\n'
        '  <script src="/nav.js?v=' + JS_VERSION + '" defer></script>\n'
        # 外部リンクの送客計測。ナビと同じ場所で読むので全頁に乗る。
        # 頁ごとに足す作りにすると、足し忘れた頁だけ黙って数が落ちる。
        '  <script src="/outbound.js?v=' + JS_VERSION + '" defer></script>')


# ヘッダーのロゴ。**ここが唯一の定義。**
# sync-footers.py も手書き頁の正規化にこれを読む。以前は向こうが同じ文字列を
# 直書きしていて、ここだけ直しても build-all の最後で元に戻っていた(2026-09-22)。
LOGO_HTML = ('<a href="/" class="logo">'
             '<img class="logo-img" src="/images/brand/logo-header.png"'
             ' alt="AGA NAVI" width="118" height="26">'
             '<span class="logo-jp">アガベイベントナビ</span></a>')


def site_header(root=''):
    """共通ヘッダー。リンクは絶対パスなので root は使わない(互換で残す)。"""
    return (
        '  <header class="header">\n'
        '    <div class="header-inner">\n'
        '      ' + LOGO_HTML + '\n'
        '      <div class="header-actions">\n'
        '        <a href="/ikitai.html" class="ikitai-blob-btn">'
        '<span class="blob-bg"></span>\n'
        '          ' + IKITAI_HEART_SVG + '\n'
        '          <span class="ikitai-label">行きたい</span>\n'
        '          <span class="ikitai-badge" id="ikitaiBadge"></span></a>\n'
        '        <button class="menu-toggle" id="menuToggle" aria-label="メニュー"'
        ' aria-expanded="false">\n'
        '          <span></span><span></span><span></span>\n'
        '        </button>\n'
        '      </div>\n'
        '    </div>\n'
        '  </header>\n' + site_nav())


UPDATE_KIND = {
    'listed':    ('掲載', 'upd-listed'),
    'cancelled': ('中止', 'upd-cancelled'),
    'postponed': ('延期', 'upd-cancelled'),
    'removed':   ('取り消し', 'upd-removed'),
    'date':      ('日程変更', 'upd-changed'),
    'venue':     ('会場変更', 'upd-changed'),
}
UPDATES_MAX = 10


def load_updates(root_path=None):
    """site-updates.json の items。新しい順。"""
    p = root_path or os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'site-updates.json')
    try:
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
        return d.get('items') or []
    except (OSError, ValueError):
        return []


# 掲載以外は「開催されなくなった/条件が変わった」の知らせで、
# 掲載より届ける価値が高い。掲載が大量に出た日に埋もれさせない。
UPDATE_IMPORTANT = ('cancelled', 'postponed', 'removed', 'date', 'venue')
UPDATE_IMPORTANT_DAYS = 60


def pick_updates(items, limit, today=None):
    """新しい順に切り出すが、中止系は枠を確保して落とさない。

    2026-09-08、掲載が50件並んだ日にコレクトプランツの中止が
    フィードから消えた。**いちばん届けたいものが埋もれるのは設計ミス。**
    掲載はサイトを見れば分かるが、中止は知らせが届かないと分からない。
    """
    # 呼び出し側の並びに依存しない。新しい順に揃えてから絞る。
    # 入力が新しい順である前提を置くと、古い中止が先頭にあるだけで
    # 埋め合わせに拾われる（2026-09-08 の自己テストで踏んだ）。
    items = sorted(list(items or []),
                   key=lambda x: ((x.get('on') or ''), (x.get('slug') or '')),
                   reverse=True)
    if len(items) <= limit:
        return items
    t = today or today_jst()
    try:
        cut = (date.fromisoformat(t)
               - timedelta(days=UPDATE_IMPORTANT_DAYS)).isoformat()
    except ValueError:
        cut = ''
    keep, rest = [], []
    for it in items:
        kind = str(it.get('kind') or '')
        on = (it.get('on') or '')[:10]
        if kind in UPDATE_IMPORTANT and on >= cut:
            keep.append(it)
        else:
            rest.append(it)
    keep = keep[:limit]
    out = keep + rest[:max(0, limit - len(keep))]
    # 元の並び（新しい順）に戻す
    order = {id(x): i for i, x in enumerate(items)}
    return sorted(out, key=lambda x: order[id(x)])


def filter_updates(items, region=None, prefecture=None):
    """地域・県で絞る。

    地域ページには**その地域の県の更新だけ**を出す。東海のページに
    愛知と三重の更新が出て、熊本の更新は出ない。県ページはその県だけ。
    そのページと関係ない更新が並ぶと読む理由が無くなる(2026-09-08 指摘)。
    """
    out = []
    for it in (items or []):
        pref = (it.get('prefecture') or '').strip()
        if prefecture:
            if pref == prefecture:
                out.append(it)
            continue
        if region:
            if pref and pref_to_region(pref) == region:
                out.append(it)
            continue
        out.append(it)
    return out


# パンくずの根っこは2種類ある。**混ぜてはいけない**(2026-09-09 指摘)。
#
# CRUMB_ROOT「全国」… イベント一覧の範囲。全国 > 関東 > 埼玉 > イベント名。
#   地域・県・タグ・アーカイブも全国一覧を絞ったものなのでこちら。
#   トップの絞り込みの現在地が「全国」なので、呼び名を揃えてある。
#
# CRUMB_HOME「ホーム」… サイトの案内頁。about / 規約 / お問い合わせ /
#   掲載申請 / 運営者情報 / カレンダー / マップ / 行きたいリスト /
#   植物ガイド / 404。これらは全国一覧を絞ったものではないので、
#   根っこに「全国」を置くと階層が嘘になる。
CRUMB_ROOT = ('全国', '/')
CRUMB_HOME = ('ホーム', '/')


# 外部リンクの表記。**ここが唯一の組み立て。**
#
# 2026-09-08 時点で「Instagram投稿 ↗」「関連サイト ↗」「Instagramで見る ↗」
# 「Googleマップで開く ↗」「公式Instagram」がページの中に混在していた。
# 同じ「外に出る」動作が5通りの言い方をしていた。
#
# 「関連サイト」はやめた。関係が曖昧で、読んだ人に何も伝わらない。
# 出るのはたいてい公式サイトか Instagram なので、そう書く。
#
# 印は「↗」だけだと外部だと気づかれないので、枠を付けて
# 読み上げ用に「外部サイト」を隠し文字で添える。
EXT_MARK = ('<span class="ext-mark" aria-hidden="true">↗</span>'
            '<span class="sr-only">（外部サイトを新しいタブで開く）</span>')


def link_kind(url, field=None):
    """URLの種別と、リンクに出す文字を返す。

    field は events.json のどの項目から来たか。
    'url' は掲載方針で「その回の公式ページ」と決めているので公式サイトと呼ぶ。
    それ以外の素のURLは公式と言い切れないので「出典」にする。
    """
    u = (url or '')
    ul = u.lower()
    if not ul:
        return ('', '')
    if 'instagram.com' in ul:
        handle = ''
        m = re.search(r'instagram\.com/([A-Za-z0-9._]+)', u)
        if m and m.group(1) not in ('p', 'reel', 'tv', 'explore'):
            handle = '@' + m.group(1)
        if '/p/' in ul or '/reel/' in ul or '/tv/' in ul:
            return ('Instagram', handle or 'この回の告知')
        return ('Instagram', handle or 'instagram.com')
    if 'facebook.com' in ul:
        return ('Facebook', 'facebook.com')
    if 'twitter.com' in ul or '://x.com/' in ul:
        m = re.search(r'(?:twitter|x)\.com/([A-Za-z0-9_]+)', u)
        return ('X', ('@' + m.group(1)) if m else 'x.com')
    if 'google.com/search' in ul:
        return ('検索', 'Googleで探す')
    host = re.sub(r'^www\.', '', re.sub(r'^https?://', '', u).split('/')[0])
    return ('公式サイト' if field == 'url' else '出典', host or u)


def ext_link(url, text, cls=''):
    """外部リンク1本。印と rel はここでしか付けない。"""
    c = ('ext ' + cls).strip()
    return (f'<a class="{c}" href="{_attr(url)}" target="_blank"'
            f' rel="noopener">{html_escape(text)}{EXT_MARK}</a>')


# 訂正の受け口。**言い方をここに固定する。**
# 「万が一誤りがある場合は申し訳ございません」と謝る文だった時期があり、
# それを直したときは「誤りがあれば教えてください」と口語に振れた。
# 立ち位置は「主催者の発表を確認して作っている。それでも誤りがあれば
# 知らせてほしい」(2026-09-09 指摘)。謝る場所でも、砕ける場所でもない。
CORRECTION_LEAD = '掲載内容は主催者の発表を確認して作成しています。'
CORRECTION_ASK = ('万一誤りがありましたら、{link}からお知らせください。'
                  '確認のうえ修正します。')


def correction_note(root='', lead=True, here=False):
    """訂正のお願い1文。

    lead=False で前置きを省く。
    here=True はお問い合わせ頁自身で使う。同じ頁へのリンクを出さない。
    """
    if here:
        link = '上のフォーム'
    else:
        link = f'<a href="{root}contact.html">お問い合わせ</a>'
    body = CORRECTION_ASK.replace('{link}', link)
    return (CORRECTION_LEAD + body) if lead else body


CRUMB_SEP = '<span class="pref-sep" aria-hidden="true">&gt;</span>'


def crumb_search_html(live=False):
    """パンくずの右端に置く検索。トップと同じ見た目にする。

    トップは入力しながら絞るので live=True。他の頁は絞る対象が
    無いので `/?q=` に飛ばす。トップ側が q を読んで絞る。
    JSを足さずに form の GET で済ませる。
    """
    if live:
        # トップだけ入力しながら絞る。id と oninput は top-filter.js が見る
        return ('<div class="search-field">'
                '<input type="text" id="searchInput"'
                ' placeholder="イベント名・会場で検索"'
                ' aria-label="イベントを検索"'
                ' oninput="searchEvents(this.value)"></div>')
    return ('<form class="search-field" action="/" method="get" role="search">'
            '<input type="search" name="q" placeholder="イベント名・会場で検索"'
            ' aria-label="イベントを検索"></form>')


def crumb_link(name, url):
    """上位。押すと1段上がる。"""
    return f'<a href="{_attr(url)}">{html_escape(name)}</a>'


def crumb_here(name):
    """現在地。**クラスで示す。**素の span を現在地の印にすると
    区切りの span まで黒く塗られる(2026-09-08 本番で発生)。"""
    return f'<span class="crumb-current">{html_escape(name)}</span>'


def crumb_button(name, onclick, *, active=False, node_id='', cls='pref-crumb',
                 data='', href=''):
    """押して絞る段。トップのエリア絞り込みが使う。

    見た目は上位・現在地と同じ部品を使う。ここを div や span で作ると、
    同じ形のものが別のCSSを持つ(それが .crumb-row / .region-tabs / .pref-row だった)。

    href があれば a にする。押すとその場で絞り(JS)、検索エンジンと
    新しいタブで開く人には実在する頁へのリンクとして見せる(2026-11-18)。
    button のままだと、トップから地域の頁へリンクが1本も無かった。
    """
    if href:
        return (f'<a href="{_attr(href)}" class="' + cls + (' active' if active else '') + '"'
                + (f' id="{node_id}"' if node_id else '')
                + ((' ' + data) if data else '')
                + f' onclick="{_attr(inplace_onclick(onclick))}">{html_escape(name)}</a>')
    return ('<button class="' + cls + (' active' if active else '') + '"'
            + (f' id="{node_id}"' if node_id else '')
            + ((' ' + data) if data else '')
            + f' onclick="{_attr(onclick)}">{html_escape(name)}</button>')


def crumb_nav(nodes, label='パンくずリスト', node_id='', hidden=False):
    """パンくず1段。**区切りを入れるのはここだけ。**

    label はトップのエリア絞り込みだけ変える。見た目は同じでも
    あちらは階層ではなく絞り込みなので、読み上げでパンくずと
    名乗らせない。sync-footers.py が作り直す対象の目印も兼ねる。
    """
    return ('<nav class="breadcrumb"'
            + (f' id="{node_id}"' if node_id else '')
            + f' aria-label="{_attr(label)}"'
            + (' style="display:none"' if hidden else '')
            + '>' + CRUMB_SEP.join(nodes) + '</nav>')


def crumb_bar_html(navs, search=True, live=False):
    """パンくずの帯。navs は crumb_nav の並び。**帯の唯一の組み立て。**

    詳細・地域・県・タグ・ガイドは .crumb-bar、トップだけ
    .filter-bar > .area-filter-bar > .area-drilldown > .crumb-row という
    別の作りで、同じ「全国 > 関東 > 埼玉」を4通りの器で出していた。
    固定する位置もトップだけ手打ちの 40px で、実測 50.8px の
    ヘッダーの下に約11px潜り込んでいた(2026-09-10 実測)。
    """
    rows = ['    ' + n + '\n' for n in navs]
    if search:
        rows.append('    ' + crumb_search_html(live) + '\n')
    return '  <div class="crumb-bar">\n' + ''.join(rows) + '  </div>'


def crumb_parts(item):
    """パンくず1項目を (表示名, リンク先, 構造化データのURL) に開く。

    2026-09-10 から 11-18 まで、詳細・県の頁の上位は、表示はトップの絞り込み
    (`/?region=関東&pref=東京`)、構造化データは `/pref/tokyo/` と2通りに出していた。
    県の頁にチップが無く、隣の県へ移れなかったため(09-10 指摘)。その間、
    回の頁・トップから地域・県の頁へのリンクが無く、絞り込みのURLは canonical が
    トップなので評価がどこにも渡っていなかった。県・地域の頁に area_crumb_html の
    チップを置き、どちらも実在する頁を指すようにした。

    **items は1つ。**表示用とLD用でリストを別に組むと、片方だけ直る。
    """
    name, url = item
    return name, url, url


def breadcrumb_html(items, search=True):
    """いちばん普通の1段のパンくず。items は [(表示名, リンク先 or None)]。

    最後が現在地。途中でリンク先が無いものも現在地として塗る
    (カテゴリ頁の「全国 > カテゴリ > 即売会」がこれに当たる)。
    """
    n = len(items)
    nodes = []
    for i, item in enumerate(items):
        name, url, _ld = crumb_parts(item)
        last = (i == n - 1)
        nodes.append(crumb_link(name, url) if (url and not last)
                     else crumb_here(name))
    return crumb_bar_html([crumb_nav(nodes)], search=search)


def crumb_jsonld(items, domain=None):
    """パンくずの構造化データ。表示と同じ items から作る。

    表示とJSON-LDを別々に書いていたので、片方だけ「ホーム」が残る。
    項目が3つ組なら、URLは3つ目(LD用)を使う。crumb_parts を見ること。
    """
    d = domain or DOMAIN
    els = []
    n = len(items)
    for i, item in enumerate(items):
        name, _url, ld = crumb_parts(item)
        e = {'@type': 'ListItem', 'position': i + 1, 'name': name}
        # 現在地(最後)はURLを持たない。表示と同じ規則で切る
        if ld and i != n - 1:
            e['item'] = ld if ld.startswith('http') else d + ld
        els.append(e)
    return ('  <script type="application/ld+json">\n  '
            + json.dumps({'@context': 'https://schema.org',
                          '@type': 'BreadcrumbList',
                          'itemListElement': els}, ensure_ascii=False)
            + '\n  </script>')


def region_prefs():
    """地域 -> 都道府県。PREF_TO_REGION の並び(北→南)を保つ。"""
    out = {}
    for p, r in PREF_TO_REGION.items():
        out.setdefault(r, []).append(p)
    return out


def time_consts_js():
    """status-auto.js の時間軸の定数。**数値を2か所に書かない。**

    ブラウザ側は event_phase / list_sort_key を自前で持たざるを得ないが、
    定数まで写すと片方だけ変えたときに黙ってずれる。ここから貼る。
    挙動そのものの一致は scripts/test-time-parity.py が毎ビルド見る。
    """
    return (f'    var LONG_RUN_DAYS = {LONG_RUN_DAYS};\n'
            f'    var PAST_KEEP_DAYS = {PAST_KEEP_DAYS};')


def region_map_js():
    """トップの絞り込みが使う地域表。PREF_TO_REGION から作る。

    以前は index.html に手書きの表があり、北海道・東北・四国が
    丸ごと抜けていた。その3地域はチップも無いので、載っている
    イベントに一生たどり着けなかった。山梨・長野も北陸から
    漏れていた(2026-09-08 に発見)。表を2箇所に置くと必ずこうなる。
    """
    return ('const regionMap = '
            + json.dumps(region_prefs(), ensure_ascii=False)
            + ';')


def area_filter_html(events=None):
    """トップのエリア絞り込み。全国 > 地域 > 県 のパンくず。

    下層ページのパンくずと同じ器(.crumb-bar > nav.breadcrumb)で出す。
    現在地を黒、選択肢を白のチップで出す。「すべて」チップは置かない。
    地域名自体が現在地になる。

    events を渡すと、載っている回がある地域だけを出す。
    空振りするチップを並べても押す意味が無い。
    """
    have = None
    if events is not None:
        have = set()
        for e in events:
            if not (is_upcoming(e) or is_cancelled(e)):
                continue
            r = pref_to_region((e.get('prefecture') or '').strip())
            if r:
                have.add(r)
    chips = []
    for r in region_prefs():
        if have is not None and r not in have:
            continue
        chips.append(crumb_button(r, f"selectRegion('{r}')", cls='region-tab',
                                  data=f'data-region="{_attr(r)}"',
                                  href=f'/region/{region_slug(r)}/'))
    region_nav = crumb_nav(
        [crumb_button('全国', "selectRegion('all')", active=True),
         '<div class="pref-chips" id="regionChips">' + ''.join(chips) + '</div>'],
        label='エリア絞り込み', node_id='regionTabs')
    pref_nav = crumb_nav(
        [crumb_button('全国', "selectRegion('all')"),
         crumb_button('', "selectPref('all')", node_id='prefRegionCrumb'),
         '<div class="pref-chips" id="prefChips"></div>'],
        label='エリア絞り込み', node_id='prefRow', hidden=True)
    return crumb_bar_html([region_nav, pref_nav], live=True)


def area_crumb_html(region, prefs, pref=None):
    """地域・県の頁のパンくず。全国 > 地域 > 県のチップ(2026-11-18)。

    トップの絞り込みと同じ並びを、実在する頁へのリンクで出す。回の頁のパンくずは
    これらの頁を指すので、ここで隣の県へ移れないと袋小路になる(2026-09-10 指摘)。
    prefs はその地域で頁がある県。並びは PREF_TO_REGION(北→南)。
    県の頁では今の県を先頭に置く。帯は横に送る作りなので、並びのままだと
    狭い画面で現在地が画面の外に出る(東京は関東の6番目)。
    """
    order = {p: i for i, p in enumerate(PREF_TO_REGION)}
    nodes = [crumb_link(*CRUMB_ROOT),
             crumb_link(region, f'/region/{region_slug(region)}/') if pref else crumb_here(region)]
    chips = [f'<span class="pref-chip active" aria-current="page">{html_escape(p)}</span>' if p == pref
             else f'<a class="pref-chip" href="/pref/{pref_slug(p)}/">{html_escape(p)}</a>'
             for p in sorted(set(prefs), key=lambda p: (p != pref, order.get(p, 99)))]
    if chips:
        nodes.append('<div class="pref-chips">' + ''.join(chips) + '</div>')
    return crumb_bar_html([crumb_nav(nodes)])


# sitelib はどのスクリプトからも import されるので、リポジトリの根は
# 自分の位置から引く。呼び出し側の cwd に頼ると daily と手元で挙動が変わる。
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def update_rows(picked, root=''):
    """更新のお知らせの行。1行1件。

    節の組み立てと範囲別の差し替え用の両方がここを通る。
    同じ行を2箇所で組むと、片方だけ列が増えて必ずずれる。
    """
    rows = []
    for it in picked:
        kind = str(it.get('kind') or '')
        label, cls = UPDATE_KIND.get(kind, (kind, 'upd-changed'))
        slug = (it.get('slug') or '').strip()
        name = it.get('name') or slug
        on = (it.get('on') or '')[:10]
        on_disp = on[5:].replace('-', '.') if len(on) == 10 else on
        pref = (it.get('prefecture') or '').strip()
        detail = (it.get('detail') or '').strip()
        # 取り消した回は詳細ページが無いのでリンクしない。
        # **掲載後に基準違反で削除した回も同じ。**kind は 'listed' のまま
        # 履歴に残るが、頁はもう無い。2026-09-21 に UndergrounD を削除して
        # pref/saitama から死んだリンクが出た(audit.dead_internal_link)。
        # 履歴の行そのものは残す。消すと「載っていた事実」まで消える。
        if kind == 'removed' or not slug or not os.path.exists(
                os.path.join(_REPO, 'events', f'{slug}.html')):
            title = html_escape(name)
        else:
            title = (f'<a href="{root}events/{_attr(slug)}.html">'
                     f'{html_escape(name)}</a>')
        side = ' / '.join(x for x in [pref, detail] if x)
        rows.append(
            f'<li class="upd-item">'
            f'<span class="upd-date">{html_escape(on_disp)}</span>'
            f'<span class="upd-kind {cls}">{html_escape(label)}</span>'
            f'<span class="upd-title">{title}</span>'
            + (f'<span class="upd-meta">{html_escape(side)}</span>' if side else '')
            + '</li>')
    return rows


def updates_section_html(items, limit=UPDATES_MAX, region=None, prefecture=None,
                         show_feed=True, root=''):
    """更新のお知らせ。追加と中止をここで受け取らせる。

    一覧サイトの値打ちは「いまの状態が正しいこと」だが、変わったことは
    どこにも出ていなかった。カードの新着バッジは7日で消えるだけで、
    中止に至っては受け取り手がいない。詳細ページに中止と出しても、
    2週間前に見た人はそのページに戻ってこない(2026-09-08)。

    region / prefecture を渡すとその範囲に絞る。トップは全国で出し、
    地域チップで絞られたときは updates_scopes が作った範囲別の行に
    JS側が差し替える。
    """
    rows = update_rows(pick_updates(filter_updates(items, region, prefecture),
                                    limit), root)
    if not rows:
        return ''
    scope = prefecture or region or ''
    note = f'{scope}の掲載・中止・日程変更' if scope else '掲載・中止・日程変更'
    feed = (f'<a class="updates-feed" href="{root}feeds/updates.xml">'
            f'RSSで受け取る</a>' if show_feed else '')
    return (
        '<section class="updates-section" id="updates" aria-labelledby="updatesHeading">'
        '<div class="updates-head">'
        '<h2 class="updates-title" id="updatesHeading">更新のお知らせ'
        f'<span class="updates-note">{html_escape(note)}</span></h2>'
        + feed +
        '</div>'
        '<ul class="updates-list">' + ''.join(rows) + '</ul>'
        '</section>')


def updates_scopes(items, limit=UPDATES_MAX, root=''):
    """範囲別の行をまとめて返す。キーは all / region:関東 / pref:愛知。

    トップに埋まっているのは全国の最新10件なので、関東で絞ると
    0件になることがあった。関東の更新自体はあるのに「無い」と出る
    (2026-09-08 本番で確認)。範囲ごとの行を作っておいてJS側で
    差し替える。取り出しと組み立てはここを通るので、地域ページと
    同じ並び・同じ行になる。
    """
    out = {}
    rows = update_rows(pick_updates(items, limit), root)
    if rows:
        out['all'] = ''.join(rows)
    regions, prefs = set(), set()
    for it in (items or []):
        pf = (it.get('prefecture') or '').strip()
        if not pf:
            continue
        prefs.add(pf)
        rg = pref_to_region(pf)
        if rg:
            regions.add(rg)
    for rg in sorted(regions):
        r = update_rows(pick_updates(filter_updates(items, region=rg), limit), root)
        if r:
            out['region:' + rg] = ''.join(r)
    for pf in sorted(prefs):
        r = update_rows(pick_updates(filter_updates(items, prefecture=pf), limit),
                        root)
        if r:
            out['pref:' + pf] = ''.join(r)
    return out


_AFFILIATE_CONFIG = None


def affiliate_config():
    """affiliate-links.json(アフィリエイトの設定の単一情報源)。affiliate.js も同じものを読む。"""
    global _AFFILIATE_CONFIG
    if _AFFILIATE_CONFIG is None:
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(repo, 'affiliate-links.json'), encoding='utf-8') as f:
            _AFFILIATE_CONFIG = json.load(f)
    return _AFFILIATE_CONFIG


_GUIDE_MODULES = None


def guide_modules():
    """guides_content/NN_*.py(ガイド記事の単一情報源)をファイル名順に読んだモジュールの列。

    build-guides.py が頁を作り、build-detail-pages.py が詳細頁の関連ガイドを選ぶ。
    2026-10-26 まで詳細頁側は題名と分類を手で写した表を持っていて、題名がずれ
    (pest-treatment)、後から足したガイド(用語集・年間カレンダー)が載っていなかった。"""
    global _GUIDE_MODULES
    if _GUIDE_MODULES is None:
        import glob
        import importlib.util
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        mods = []
        for fp in sorted(glob.glob(os.path.join(repo, 'guides_content', '*.py'))):
            name = 'guide_' + os.path.splitext(os.path.basename(fp))[0]
            spec = importlib.util.spec_from_file_location(name, fp)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mods.append(mod)
        _GUIDE_MODULES = mods
    return _GUIDE_MODULES


def amazon_disclosure_html():
    """Amazon アソシエイトの表記。運営規約第5条で、サイトに目立つように出すことが求められる。
    2026-10-20 まで全頁のどこにも無かった(枠の注記の「Amazon.co.jpアソシエイト」は規約の文言ではない)。
    tag が空(アソシエイト停止中)のときは事実と違うので出さない。"""
    if not ((affiliate_config().get('asp') or {}).get('amazon') or {}).get('tag'):
        return ''
    return ('      <p class="footer-aff">Amazonのアソシエイトとして、'
            'アガベイベントナビは適格販売により収入を得ています。</p>\n')


def site_footer():
    """正規フッター(全ページ共通・単一情報源)。404含む全静的ページは sync-footers.py で同期。"""
    year = now_jst().year
    return f"""  <footer class="footer">
    <div class="footer-inner">
      <div class="footer-logo">
        <span class="logo-en">AGAVE EVENT NAVI</span>
      </div>
      <nav class="footer-nav">
        <!-- 「イベント一覧」と呼んでいたが、行き先はメニューの「ホーム」・
             ロゴ・パンくずの「全国」と同じ / だった。同じ場所を4つの名前で
             呼んでいて、どれを押しても同じところに着く(2026-09-09 指摘)。
             ナビでの呼び名は「ホーム」に統一する。
             「全国」はイベントの範囲を指す言葉なので、パンくずだけで使う -->
        <a href="/">ホーム</a>
        <a href="/new/">新着</a>
        <a href="/today/">今日・明日</a>
        <a href="/calendar.html">カレンダー</a>
        <a href="/map.html">マップ</a>
        <a href="/shop/">お店から探す</a>
        <a href="/ikitai.html">行きたいリスト</a>
        <a href="/guides/">植物ガイド</a>
        <a href="/about.html">サイトについて</a>
        <a href="/contact.html">お問い合わせ</a>
      </nav>
      <nav class="footer-nav footer-nav-tertiary">
        <a href="/listing.html">掲載申請</a>
        <a href="/recruit/">出店者募集</a>
        <a href="/sponsor.html">広告掲載</a>
        <a href="/operator.html">運営者情報</a>
        <a href="/privacy.html">プライバシー</a>
        <a href="/terms.html">利用規約</a>
        <a href="/disclaimer.html">免責事項</a>
      </nav>
{amazon_disclosure_html()}      <p class="footer-copy">&copy; 2025-{year} アガベイベントナビ</p>
    </div>
    {HEART_SPRITE}
  </footer>"""


_VAGUE_MARKER = re.compile(r'(未定|未確定|調整中)')
# 「岐阜県内」「別府市内」「茨城県内会場」のような広域指定。会場名ではない。
# 2026-08-20まで audit.py だけがこの規則を持っていて sitelib は知らなかったため、
# 検出はできるのに地図・JSON-LD・会場ページ側は素通しという食い違いがあった。
_AREA_ONLY = re.compile(r'(都|道|府|県|市|区|町|村)内(会場)?$')


# venue に会場名ではなく郵便番号付きの住所が入る事故。
# venue は build-detail-pages で location より優先され、スペック表・FAQ・
# JSON-LD の Place.name にそのまま出るので、住所が入ると会場名が住所になる。
# **2026-09-16 まで、この規則は audit.venue_postal_address(見張る側)だけが
# 持っていて、書く側の enrich_events.py は何も見ていなかった。**
# 実際 2026-09-16 に掲載した「第肆回 草力祭 in 奥州市江刺」へ、CI の
# エンリッチが会場と無関係な**奥州市役所の住所**
# (〒023-8501 岩手県奥州市水沢大手町1丁目1番地)を venue として書き込んだ。
# 検出側だけに規則があると、消して回っても書く側が翌週また戻す。
_POSTAL_VENUE = re.compile(r'^(〒|\d{3}-\d{4})')


def venue_is_postal_address(v):
    """venue の値が会場名ではなく郵便番号付き住所か。

    書く側(enrich_events.py)と見張る側(audit.py)の両方がこれを呼ぶ。
    """
    return bool(_POSTAL_VENUE.match((v or '').strip()))


# venue に「会場名＋住所」を丸ごと貼った事故。_POSTAL_VENUE は 〒 か 3桁-4桁で
# **始まる**値しか見ないので、施設名の後ろに括弧書きで住所を足した形は素通りする。
# 2026-09-17 に okibota-spring-2026-sunshine で検出:
#   venue="サンシャインシティ 展示ホールA（東京都豊島区東池袋3-1）" / location="サンシャインシティ"
# 住所と会場名が venue と location で逆に入っていた。venue は location より
# 優先されるので、build 側が括弧を落とす処理を持っていなければ
# スペック表と JSON-LD の Place.name に住所がそのまま出る。
# 判定は「都道府県名 → 市/郡/区 → 数字」が1つの値の中で揃うこと。
# 「埼玉県営和光樹林公園」「東京都立小台橋高等学校」「やまぎん県民ホール」は
# 市区郡＋数字が続かないので掛からない(2026-09-17 に全451件で実測。venue は1件のみ)。
_VENUE_EMBEDDED_ADDRESS = re.compile(
    r'(北海道|東京都|京都府|大阪府|[^\s（）()]{2,3}県)[^\s]{0,12}?(市|郡|区)[^\s]{0,20}?[0-9０-９]')


def venue_has_embedded_address(v):
    """venue の値に住所が丸ごと埋め込まれているか。

    住所は mapQuery と location の括弧書きの役割。venue は会場名だけにする。
    書く側(enrich_events.py)と見張る側(audit.py)の両方がこれを呼ぶ。
    """
    return bool(_VENUE_EMBEDDED_ADDRESS.search((v or '').strip()))


# 値の先頭に項目名のラベルが残っている事故(「入場料: 無料」「日時：… 会場：…」)。
# スクレイプした行を項目に振り分けるとき、ラベルを剥がし忘れるとこうなる。
# 詳細頁のスペック表は項目名を自前で描くので、「入場料 / 入場料: 無料」と二重に出る。
# 2026-09-17 に2件検出(admission 1件・description 1件)。
# enrich_events.py は venue についてだけ同じ剥がし処理を自前で持っていた
# (scripts/enrich_events.py:949)。**検出側と書く側で別々に持つと必ず片方が遅れる**ので、
# 規則はここに一本化して両方から呼ぶ。
# 先頭だけを見る。「主催: gunma.parryi_freaks。」のように本文の途中に出る
# ラベルは読める日本語なので対象外(途中まで見ると誤検知が止まらない)。
_FIELD_LABELS = ('開催日時', '開催時間', '開催場所', '開催日', '日時', '時間',
                 '会場', '場所', '住所', 'アクセス', '入場料', '料金',
                 '参加費', '費用', '主催', '入場')
FIELD_LABEL_PREFIX_RE = re.compile(
    r'^\s*(' + '|'.join(_FIELD_LABELS) + r')\s*[:：]\s*')


def has_field_label_prefix(v):
    """値の先頭に項目名のラベルが貼り付いたままか。"""
    return bool(FIELD_LABEL_PREFIX_RE.match(v or ''))


def strip_field_label(v):
    """値の先頭に残った項目名のラベルを剥がす。"""
    return FIELD_LABEL_PREFIX_RE.sub('', (v or '')).strip()


# --- 会場・地図の値に残った URL 符号化の残骸 --------------------------------
# mapQuery は build-detail-pages.make_venue_map が quote() して
# `https://www.google.com/maps?q=<値>&output=embed` にそのまま入れる。
# 値に `+` が空白の代わりに入っていると quote() が `%2B` に変えるので、
# Google Maps は空白ではなく**リテラルの `+`** として読む。
# 2026-09-18 に `okibota-spring-2026-sunshine` の
# 「サンシャインシティ+展示ホールA」で検出。テンプレート化した
# 650baa5(2026-07) から一度も直っておらず、地図は 2か月以上ずれた場所を出していた。
# `%XX` のほうは二重符号化(quote 済みの値をもう一度 quote する)の痕。
# **どちらも「地図が出ている」ことは確認できるので、存在確認では捕まらない。**
_ENCODING_RESIDUE = re.compile(
    r'%[0-9A-Fa-f]{2}'                      # 二重符号化
    r'|(?<=[^\sA-Za-z0-9&])\+(?=[^\s0-9])'  # 空白の代わりの `+`
)


def has_encoding_residue(v):
    """値に URL クエリの符号化残骸(`+` が空白の代わり / `%XX`)が残っているか。

    書く側(enrich_events.py)と見張る側(audit.py)の両方がこれを呼ぶ。
    `A+B` のような英数だけの並びは型番・商品名で正当なので見ない。
    `令和+年` のような和文の間に来た `+` だけを空白の代わりと読む。
    """
    return bool(_ENCODING_RESIDUE.search((v or '').strip()))


def strip_encoding_residue(v):
    """符号化残骸のうち、空白の代わりの `+` を空白に戻す。

    `%XX` は元の文字が分からないので触らない(検出だけする)。
    """
    v = (v or '').strip()
    return re.sub(r'(?<=[^\sA-Za-z0-9&])\+(?=[^\s0-9])', ' ', v)


# --- access に混じる、駅名として成立しない形 --------------------------------
# enrich_events.extract_info の access 正規表現は
# `(?:JR|地下鉄|…)[^改行]{5,80}徒歩<数字>[分秒]` で1行を丸ごと取る。
# 出典側が「JR大阪 中央北出口 より徒歩9分」を字詰めの都合で
# 「JR大阪中央北出口駅より徒歩9分」と書いていると、そのまま値に入る。
# 2026-09-18 に `gardens-umekita-2nd-anniv-2026-09` で検出(出典は会場公式)。
# 「出口 / 方角+口」の直後に「駅」が来る駅名は日本に無い。
# 「川口駅」「山口駅」のような本物は方角でも出口でもないので掛からない。
_MALFORMED_STATION = re.compile(r'(出口|改札口|[東西南北中央]{1,2}口)駅')


def access_has_malformed_station(v):
    """access の値に、駅名として成立しない「〜口駅」が入っているか。

    出典が一次情報でも、こちらの項目に入れる形としては誤り。
    裏取りできない出口名は落として駅名だけ残す(プレイブック §3.5)。
    """
    return bool(_MALFORMED_STATION.search(v or ''))


def is_vague_venue(v):
    """会場として使えない値か。

    完全一致の VAGUE_VENUES だけでは「金沢（会場未確定）」のように
    未定であることを括弧書きで補った値を取りこぼす。
    地図・JSON-LDのPlace・FAQに、会場名として出してはいけない値を1か所で判定する。
    """
    v = (v or '').strip()
    if not v:
        return True
    return (v in VAGUE_VENUES or bool(_VAGUE_MARKER.search(v))
            or bool(_AREA_ONLY.search(v)))


# --- imageUrl がイベント固有画像か ------------------------------------------
# WordPress のアップロード先は wp-content/uploads なので、themes/ 配下や
# common/images/ 配下はテーマ同梱のアセットで、イベント固有画像になり得ない。
# ファイル名だけを見る判定(/logo.png 等)では
# /wp-content/themes/theme_rakuza/common/images/facebook.png を通してしまう。
# 2026-08-18に13件を削除したが、2026-08-20の weekly-enrichment が
# 同じ2件を書き戻した。検出(audit)側だけに規則があり、
# 書き込み(enrich / backfill)側に無かったのが原因。ここを単一情報源にする。
GENERIC_IMAGE_RE = re.compile(
    r'(/wp-content/themes?/|/theme/[^/]+/assets/|/common/images?/'
    r'|/images?/common/|/shared/images?/|web_clip|apple-touch|favicon'
    r'|logo[_-]?ogp|ogp[_-]?logo|ogp[_-]?img|og_?_?images?\.|ogImg'
    r'|opengraph-image|site_config|/og\.(png|jpe?g|gif|webp)'
    r'|no[-_]?image|placeholder|/logo\.|logo_[a-z]+\.svg'
    # 区切りの直後に来る ogp（going_under_ground-ogp.png のような接頭辞付き）と、
    # themes/ 配下に無い素のSNSシェアアイコン。どちらも2026-08-20に素通りした
    r'|[-_]ogp\.(png|jpe?g|gif|webp)'
    r'|/(facebook|twitter|instagram)\.(png|jpe?g|gif|webp))', re.I)



# 入場料の文字列が「無条件に無料」を意味するかの単一情報源。
# 素の `'無料' in admission` で判定すると、有料イベントの但し書きに引っかかる。
# 2026-09-05 の実測で「入園料 大人250円・小中高130円・未就学児無料」
# 「500円（高校生以下は無料）」「前売600円／当日800円（中学生以下無料）」など
# 8件の有料イベントの詳細頁が本文で「入場は無料です。」と名乗っていた。
# スペック表には正しい金額が出ているので、同じ頁の中で矛盾していた。
# 判定: 「無料」を含み、かつ金額・チケット制・有料を示す語を一切含まないこと。
# 但し書きに金額が1つでも出るなら、要約で言い切らずに原文をそのまま出す。
_ADMISSION_PAID_HINT = re.compile(r'[0-9０-９]|円|チケット|有料|別途|要予約|前売')


def admission_is_free(admission):
    """admission が無条件に無料を意味するなら True。"""
    a = (admission or '').strip()
    if '無料' not in a:
        return False
    return not _ADMISSION_PAID_HINT.search(a)


# 「入場無料」の前に条件が付いている行(2026-10-09)。enrich_events.py は頁の本文から
# 素の「入場無料」を拾って admission に書いていたので、オキボタ March 2027 の公式頁の
# 「最終日は入場無料」から、3日間とも無料の回として admission=入場無料 が入った
# (MAX の回は 9/19・9/20 が有料)。同じ形は「12:00以降：入場無料」(先行入場が有料)・
# 「中学生以下は入場無料」でも起きる。条件の語が同じ行の手前にあれば素の値として採らない。
_FREE_CONDITION_RE = re.compile(
    r'最終日|初日|[0-9０-９]+\s*日\s*[（(]?[月火水木金土日]?[)）]?\s*(?:は|のみ|だけ|限定)'
    r'|以降|以下|未満|未就学|[小中高]学生|大学生|学生|歳|先着|当日|前売|時から|時以降|のみ|限り|午後|午前')


def free_admission_is_conditional(text, pos):
    """text の pos にある「入場無料」が、同じ行の手前に条件を伴っていれば True。

    素の「入場無料」を admission に採るかどうかの判定。True の行からは採らない
    (欠けているほうが、条件付きの無料を全日無料と書くよりよい)。"""
    start = text.rfind('\n', 0, pos) + 1
    before = text[start:pos]
    end = text.find('\n', pos)
    after = text[pos:end if end >= 0 else len(text)]
    if _FREE_CONDITION_RE.search(before):
        return True
    # 「入場無料（3/21のみ）」「入場無料は日曜だけ」のように後ろに付く条件
    return bool(re.match(r'入場無料\s*[（(]?[^。\n]{0,12}(?:のみ|だけ|限定|以降)', after))


# 掲載値が「機構は正常・中身が異常」になっていないかの単一情報源(2026-10-07 に
# check_events.py から移した)。規則そのものは 2026-07-13 の check_events.py のまま。
# 入場料33,000円(アパレル価格の混入)・別イベントの説明文混入・日付なしの upcoming を
# 毎日拾うために置いたもので、結果は check-results.json の implausible に出て日次メールの
# 「内容の異常」節が読んでいた。**2026-09-30 のメール作り直しでその節が落ち、書く側だけが
# 残った。**10-04 に weekly-enrichment が GREEN CHAMPUROO の admission に 5,000円 を
# 書き戻し(09-28 に目崎が出店料として消した値)、10-04 には麋角植物作業室にも貸しスペースの
# 利用料 5,000円 が入ったが、check-results.json に出たまま3日間だれも読まなかった。
# audit.py の content_implausible(urgent) が同じ関数を events.json に当てる。
ADMISSION_IMPLAUSIBLE_YEN = 5000
_IMPLAUSIBLE_DESC_WORDS = ('新作コレクション', 'アパレル販売', 'フィギュア', 'ワンマンライブ',
                           'チケット絶賛', 'コスメ')
# 直前に植物の語が掛かっている形(「植物モチーフのフィギュア」「ボタニカルコスメ」)は
# 植物イベントの物販なので数えない(2026-09-30)。BOTANICAL BOTANICAL FUKUOKA の主催告知
# どおりの説明文が「別イベント文の混入」として日次メールに出ていた。
_IMPLAUSIBLE_PLANT_QUALIFIERS = ('植物', '多肉', 'サボテン', 'ボタニカル', 'アガベ', '塊根', 'グリーン')
_UNRELATED_EVENT_DOMAINS = ('goodsmile', 'comiket', 'wonfes', 'designfesta')


def content_implausible_issues(ev):
    """その回の値のうち、植物イベントの値としてありえないものの説明のリスト。空なら正常。"""
    issues = []
    adm = ev.get('admission') or ''
    m = re.search(r'(\d{1,3}(?:,\d{3})+|\d{4,})', adm.replace('￥', '').replace('¥', ''))
    if m and int(m.group(1).replace(',', '')) >= ADMISSION_IMPLAUSIBLE_YEN:
        issues.append(f'入場料が異常に高い({adm}) — 別商品の価格混入の疑い')
    desc = ev.get('description') or ''
    for kw in _IMPLAUSIBLE_DESC_WORDS:
        if any(not any(q in desc[max(0, mk.start() - 10):mk.start()]
                       for q in _IMPLAUSIBLE_PLANT_QUALIFIERS)
               for mk in re.finditer(re.escape(kw), desc)):
            issues.append(f'説明文に植物イベントらしくない語({kw}) — 別イベント文の混入の疑い')
            break
    if not ev.get('date'):
        issues.append('開催日なしのupcoming — 日付の裏取りが必要')
    u = ((ev.get('url') or '') + (ev.get('sourceUrl') or '')).lower()
    if u and any(x in u for x in _UNRELATED_EVENT_DOMAINS):
        issues.append('URLが植物と無関係の有名イベントドメイン')
    return issues

def is_generic_image_url(u):
    """サイト共通アセット(ロゴ・OGP既定・ファビコン・テーマ内画像)なら True。

    True の値を imageUrl に入れてはいけない。露出は5箇所
    (カード / og:image / twitter:image / JSON-LD image / sitemap の image:image)。
    """
    return bool(u) and bool(GENERIC_IMAGE_RE.search(u))


# --- 時刻の範囲 (単一情報源) ------------------------------------------------
# 告知本文と events.json の time を同じ物差しで読むためのもの(2026-10-07)。
# 生産者の巡業の回(商業施設・10/17-18)の time に、sync-events の enrich が
# 施設の頁から営業時間 10:00〜21:00 を書き、主催の告知
# 「⏰ 10:00〜18:00（2日目17:00終了）」と食い違ったまま載っていた。同じ回の告知本文は
# organizer-posts.json に入っていたので、照合すれば機械で分かった。
# 書き方の揺れを全部ここで吸う: 全角(NFKC)・「10時半」「10時〜16時」・「から」・
# ‐ – — ー などの区切り・午前/午後/AM/PM。「11:00〜1時間程度」は範囲ではない(時間の長さ)。
_TR_AMPM = r'(?:(午前|午後|AM|PM|am|pm)\s*)?'
_TR_CLOCK_A = _TR_AMPM + r'(\d{1,2})\s*(?::\s*(\d{2})|時\s*(半|\d{1,2}\s*分)?)'
_TR_CLOCK_B = _TR_AMPM + r'(\d{1,2})\s*(?::\s*(\d{2})|時(?!間)\s*(半|\d{1,2}\s*分)?)'
_TR_SEP = r'(?:[~\-〜‐‑–—―ーｰ−]+|から)'
TIME_RANGE_RE = re.compile(r'(?<![\d:])' + _TR_CLOCK_A + r'\s*' + _TR_SEP + r'\s*' + _TR_CLOCK_B)
_TR_SEP_START_RE = re.compile(r'[ \t]*' + _TR_SEP)


def time_range_matches(text):
    """TIME_RANGE_RE の一致のうち、時刻の範囲として読めるもの。
    「11時〜 18時〜」のように後ろの時刻にも区切りが続くのは開始時刻の列で、範囲ではない。"""
    return [m for m in TIME_RANGE_RE.finditer(text or '') if not _TR_SEP_START_RE.match(text, m.end())]
# 告知に並ぶが、その回の開催時間ではない時刻の行(会場の店の営業時間)。
# Bizarre Plants Maniax の告知は「10:00‐15:00」と会場の「営業時間9:00～18:00」を両方書く
ANNOUNCED_HOURS_SKIP = ('営業時間',)


def _tr_minutes(ampm, h, mm, jp):
    h = int(h)
    m = int(mm) if mm else 0
    if jp:
        m = 30 if jp == '半' else int(re.sub(r'\D', '', jp) or 0)
    if ampm and ampm.upper() in ('午後', 'PM') and h < 12:
        h += 12
    return h, m


def time_ranges(text):
    """文字列に出てくる時刻の範囲を [(開始の分, 終了の分)] で返す。0時起点の分。

    終了が開始以前で、終了が12時前なら午後の書き落としとみなす(「PM1:00-5:00」)。
    それでも逆転する範囲(日付またぎ)は捨てる。植物の催しに深夜をまたぐ回は無い。
    """
    t = unicodedata.normalize('NFKC', text or '')
    out = []
    for m in time_range_matches(t):
        a = _tr_minutes(m.group(1), m.group(2), m.group(3), m.group(4))
        b = _tr_minutes(m.group(5), m.group(6), m.group(7), m.group(8))
        if not (a[0] <= 24 and b[0] <= 24 and a[1] < 60 and b[1] < 60):
            continue
        s, e = a[0] * 60 + a[1], b[0] * 60 + b[1]
        if e <= s and b[0] < 12:
            e += 12 * 60
        if e > s:
            out.append((s, e))
    return out


def announced_hours(caption, min_minutes=120):
    """告知本文から、開催時間とみなせる範囲だけを返す。

    2時間未満の範囲(先行入場・ワークショップの枠・トーク)と、
    ANNOUNCED_HOURS_SKIP の語を含む行(会場の店の営業時間)は数えない。
    """
    out = []
    for line in unicodedata.normalize('NFKC', caption or '').splitlines():
        if any(w in line for w in ANNOUNCED_HOURS_SKIP):
            continue
        out += [r for r in time_ranges(line) if r[1] - r[0] >= min_minutes]
    return out


def format_time_range(r):
    return f'{r[0] // 60}:{r[0] % 60:02d}〜{r[1] // 60}:{r[1] % 60:02d}'


# --- 日ごとの開催時間 (2026-10-08) -------------------------------------------
# time 欄は日ごとの違いを「10:00〜17:00（8日は16:00まで）」の形で持つ。範囲(time_ranges)を
# 比べるだけでは「その日の終わりの時刻を書いているか」が分からないので、時刻の「点」で比べる。
# NIGHTWALKER(10/31-11/1)は主催の告知が「10月31日（土）14:00〜20:00 / 11月1日（日）10:00〜15:00」、
# 説明文にも「11月1日は10時から15時まで」とあるのに、time は 14:00〜20:00 だけだった。
# 出典が主催のプロフィールで投稿に紐づいておらず、time_vs_organizer_post の照合の外に居た。
# JSS秋の多肉市は紐づいた投稿が6月の速報「10:00〜16:00(仮)」で、9月の確定の告知「10:00～15:30」を
# 誰も照合していなかった。
# 催しの中の企画の時刻(キャンドルナイト・オークション等)を開催時間と読まないための語。
# 見出しの行か同じ行にあれば、その行の時刻は数えない
# 協賛・ゲストの「来店予定」の時刻は、その回の開催時間ではない(2026-10-24)。
# RARE PLANTS COLLECTION(阪急うめだ)の協賛投稿は「■来店予定 / 2026年11月18日（水） / 10:00〜12:00予定」と
# 担当者の来店枠を書き、time が空の会期7日の回が「告知に 11/18 10:00〜12:00 がある」で鳴った。
# 見出しは時刻の行の2〜3行上(日付の行をはさむ)にあり、_head の1行では届かない。時刻の行から
# 上へ3行(空行を除く)までに下の語があれば、その行の時刻は数えない
ANNOUNCED_GUEST_WORDS = ('来店予定', '来場予定', '来店します', '来場します')


def _guest_visit_context(lines, i):
    seen = 0
    for j in range(i, -1, -1):
        if not lines[j].strip():
            continue
        if any(w in lines[j] for w in ANNOUNCED_GUEST_WORDS):
            return True
        seen += 1
        if seen >= 4:
            break
    return False


ANNOUNCED_SUBEVENT_WORDS = ('キャンドル', 'ワークショップ', 'オークション', 'セリ', '競り', '先行',
                            '整理券', 'トーク', 'ライブ', '抽選', '講習', '教室', '説明会',
                            'セミナー', '搬入', '設営', '搬出',
                            # 会期の中の1晩だけの企画(2026-10-16)。hugcoffee 南町店の PLANTS and COFFEE
                            # (10/24-11/1)は「🌙 OPENING EVENT / 10月24日(土) 19:00–22:00」を書く
                            'オープニング', 'OPENING', 'Opening', '前夜祭', 'レセプション')
# 出店者の募集の投稿。書いてある時刻は出店者の搬入・営業の時刻で、来場の時刻ではない
# (富士山フェスタの二次募集は「時間 8:30～15:30」、来場の告知は 9:15〜)
ANNOUNCED_RECRUIT_WORDS = ('出店者募集', '出店募集', '出店者様募集', '出店者さま募集', '募集要項',
                           '出店料', '出展料', '出店費')


def clock_minutes(text):
    """文字列に出てくる時刻の集合(0時起点の分)。範囲の両端も「16:00まで」の単独の時刻も拾う"""
    t = unicodedata.normalize('NFKC', text or '')
    out = set()
    for m in re.finditer(_TR_CLOCK_A, t):
        h, mm = _tr_minutes(m.group(1), m.group(2), m.group(3), m.group(4))
        if h <= 24 and mm < 60:
            out.add(h * 60 + mm)
    return out


def _single_month_day(text):
    ds = find_month_days(text)
    return next(iter(ds)) if len(ds) == 1 else None


# --- 告知の日付の行の、月を省いた2日目以降 (2026-10-16) ------------------------
# 告知の日付の行は「📅 10月24日(土)・25日(日)」のように2日目以降の月を省く。find_month_days は
# 月の無い「25日」を拾わないので、生産者の巡業の2回(10/24-25・10/17-18)の
# 告知は「会期の全日を書いた投稿」に入らず、organizer_post_hours_missing の照合の外に居た。
# また日付の行に2日を並べ、その下の行に「⏰ 10:00〜17:00」を1つだけ書く形(イオンモール日吉津
# 10/31-11/1)は、見出しの日付が1つに決まらないので時刻がどの日にも紐づかなかった。
# 2回とも time が空のまま、主催の告知に時刻があった。
# 続きの日は「・、,&と」で繋いだ日、範囲は「〜」で繋いだ会期の間の日。昇順でない続き・時刻
# (「・10:00」)・別の月の日付(「・11月1日」は find_month_days が拾う)は続きに数えない。
_ANN_WD = r'(?:\s*[(（][^)）\d]{1,6}[)）])?'
_ANN_FULL = re.compile(r'(?<![\d/:.])(?:\d{4}\s*[./-]\s*(?P<ym>\d{1,2})\s*[./-]\s*(?P<yd>\d{1,2})(?![\d/:.])'
                       r'|(?P<m>\d{1,2})\s*(?:月\s*(?P<kd>\d{1,2})\s*日|/\s*(?P<sd>\d{1,2})(?![\d/:])))' + _ANN_WD)
_ANN_CONT = re.compile(r'\s*[・、,&＆と]\s*(\d{1,2})\s*日?(?!\s*(?:[/月:.\d]|時))' + _ANN_WD)
_ANN_RANGE = re.compile(r'\s*[〜~～\-–—]\s*(?:(\d{1,2})\s*[月/]\s*)?(\d{1,2})\s*日?(?!\s*(?:[/月:.\d]|時))' + _ANN_WD)


def announced_month_days(text):
    """告知の本文から (月, 日) の集合を拾う。find_month_days に、月を省いた続きの日
    (「10月24日(土)・25日(日)」の25日)と、範囲の間の日(「10月30日(金)〜11月1日(日)」の31日)を足す。
    範囲は62日まで。年をまたぐ範囲は数えない。"""
    t = unicodedata.normalize('NFKC', text or '')
    out = set(find_month_days(t))
    for m in _ANN_FULL.finditer(t):
        mo = int(m.group('ym') or m.group('m'))
        d = int(m.group('yd') or m.group('kd') or m.group('sd'))
        if not _md_ok(mo, d):
            continue
        out.add((mo, d))
        pos, last = m.end(), d
        while True:
            c = _ANN_CONT.match(t, pos)
            if not c:
                break
            d2 = int(c.group(1))
            if not (last < d2 <= 31) or not _md_ok(mo, d2):
                break
            out.add((mo, d2))
            pos, last = c.end(), d2
        r = _ANN_RANGE.match(t, pos)
        if not r:
            continue
        mo2 = int(r.group(1)) if r.group(1) else mo
        d2 = int(r.group(2))
        if not _md_ok(mo2, d2) or mo2 < mo:
            continue
        try:
            a = date(2000, mo, last)
            b = date(2000, mo2, d2)
        except ValueError:
            continue
        if not (a < b and (b - a).days <= 62):
            continue
        x = a
        while x <= b:
            out.add((x.month, x.day))
            x += timedelta(days=1)
    return out


# 月を書かずに日だけで指す見出し(「▶︎ 5日(土) 17:00-22:00」)。日数・何日目・前後は日付ではない
_DAY_ONLY = re.compile(r'(?<![\d/月.])(\d{1,2})\s*日(?!\s*(?:間|目|前|後|以|頃|ごろ))')


def _day_only_days(text, month_days):
    """日だけで指した日を month_days の中から引く。どれか1つでも引けない・2つに当たる日があれば空。

    goodthings.jp のビザールプランツナイト(&デイ)の告知は「日程：2026年12月5日・6日 /
    ▶︎ 5日(土) 17:00-22:00 / ▶︎ 6日(日) 11:00-16:00」と書く。見出しの2日に時刻を紐づけると
    5日の時刻が6日にも付くので、行が日だけで名乗っていればそちらを使う。"""
    out = set()
    for m in _DAY_ONLY.finditer(unicodedata.normalize('NFKC', text or '')):
        n = int(m.group(1))
        hit = [md for md in (month_days or ()) if md[1] == n]
        if len(hit) != 1:
            return set()
        out.add(hit[0])
    return out


def _dated_days(text, month_days):
    """行(またはその見出しの行)が名乗る日のうち、時刻を紐づけてよい日。

    1日だけならその日(会期の外なら空)。2日以上を並べた行は、どれも month_days に入るときだけ
    全部の日に紐づける(「📅 10月31日(土)・11月1日(日)」の下の「⏰ 10:00〜17:00」)。
    1つでも外の日を含む行は、別の回の日付を並べた行かもしれないので紐づけない。"""
    ds = announced_month_days(text)
    if len(ds) == 1:
        return ds & set(month_days or ())
    if len(ds) >= 2 and ds <= set(month_days or ()):
        return ds
    return set()


def announced_dated_hours(caption, month_days, min_minutes=120, place=None):
    """告知本文から「会期内の1日 → その日の開催時間」を拾う。{(月, 日): {(開始の分, 終了の分)}}

    日付は、その範囲の前(同じ行で、前の範囲より後ろ)か、範囲を持たない直前の行(空行は飛ばす)から取る。
    1つの日付に決まらない行・会期の外の日付・2時間未満の範囲・営業時間の行・
    企画の見出し(ANNOUNCED_SUBEVENT_WORDS)の下の行は数えない。

    place(その回の venue・location・name を繋いだ文字列)を渡すと、同じ日に別の会場の時刻を並べた
    投稿から、この回の会場の行だけを採る(2026-10-13)。ジョイフルエーケーの告知(DeXyEGuE0J-)は
    「⚫︎大曲店10/17(土)10:00〜12:00 ⚫︎大麻店10/17(土)14:00〜16:00 ⚫︎屯田店10/18(日)10:00〜12:00」と
    3店を1投稿に並べ、大曲店の回が大麻店の時刻を「告知にあるのに time に無い」で鳴らした。
    行の日付の前の語(会場の見出し)を _dated_place_label で取り、同じ日に2つ以上の見出しがあって
    そのうち place に入っているものがあれば、その見出しの行と見出しの無い行だけを残す。
    どの見出しも place に無ければ従来どおり全部を採る(会場の書き方が違うだけで時刻を落とさない)。
    """
    out = {}
    labeled = {}
    lines = unicodedata.normalize('NFKC', caption or '').splitlines()
    for i, ln in enumerate(lines):
        if any(w in ln for w in ANNOUNCED_HOURS_SKIP):
            continue
        ms = time_range_matches(ln)
        if not ms:
            continue
        head = ''
        for j in range(i - 1, max(-1, i - 4), -1):
            if lines[j].strip():
                if not time_range_matches(lines[j]):
                    head = lines[j]
                break
        # 企画の見出しは時刻の行の下に来ることもある(「10/24 19:00 - 22:00 / OPENING EVENT」)。
        # 直後の行が数字を持たない短い見出しなら、その語も見る(2026-10-16)
        tail = ''
        for j in range(i + 1, min(len(lines), i + 3)):
            if lines[j].strip():
                if len(lines[j].strip()) <= 20 and not re.search(r'\d', lines[j]):
                    tail = lines[j]
                break
        if any(w in ln or w in head or w in tail for w in ANNOUNCED_SUBEVENT_WORDS):
            continue
        if _guest_visit_context(lines, i):
            continue
        prev_end = 0
        line_ds = set()
        for k, m in enumerate(ms):
            rr = time_ranges(m.group(0))
            seg = ln[prev_end:m.start()]
            before = ln[:prev_end]
            prev_end = m.end()
            if not rr or rr[0][1] - rr[0][0] < min_minutes:
                continue
            ds = _dated_days(seg, month_days)
            if not ds and not announced_month_days(seg):
                # 月を書かずに日だけで指す行「▶︎ 5日(土) 17:00-22:00」(2026-10-16)
                # 同じ行の前に月つきの日付があれば、その月(日が戻っていれば翌月)の日として読む。
                # 年間予定の「2月27日(土)9:00〜16:30・28日(日)9:00〜15:00」の28日は6月の回の28日ではない
                prior = announced_month_days(before)
                ds = _day_only_days(seg, [md for md in (month_days or ()) if not prior or any(
                    md[0] == pm or (md[0] == pm % 12 + 1 and md[1] < pd) for pm, pd in prior)])
                if not ds and k == 0 and head and not _DAY_ONLY.search(seg):
                    ds = _dated_days(head, month_days)
                # 同じ行の2つ目からの範囲で自分の日付を持たないものは、前の範囲と同じ日(2026-11-05)。
                # 「9:00〜12:00/13:00〜17:00(両日共通)」の 13:00〜17:00 がどの日付にも紐づかない時刻になり、
                # 主催の一覧の頁(Jolie Nursery)にある終わった三郷の回の時刻を、時刻未定の水戸の回の time に書いた
                if not ds and k > 0:
                    ds = set(line_ds)
            if ds:
                line_ds = set(ds)
            for d in sorted(ds):
                out.setdefault(d, set()).add(rr[0])
                labeled.setdefault(d, []).append((_dated_place_label(seg), rr[0]))
    if place:
        pk = _dated_place_norm(place)
        for d, xs in labeled.items():
            labels = {lb for lb, _ in xs if lb}
            mine = {lb for lb in labels if lb in pk}
            if len(labels) >= 2 and mine:
                out[d] = {r for lb, r in xs if not lb or lb in mine}
    return out


# 行の日付の前に書いた会場の見出しを取るときに落とす語(日時・場所などの項目名と曜日・記号)
_PLACE_LABEL_DROP = re.compile(r'(?:日時|日程|開催日|開催時間|開催|時間|場所|会場|営業|予定|毎週|\d+|[月日年]'
                               r'|[(（][^)）]{0,4}[)）]|[^\w])')


def _dated_place_norm(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', s or ''))


def _dated_place_label(seg):
    """「⚫︎大曲店10/17(土)」の日付より前の語(大曲店)。会場名とみなせる2字以上の語が無ければ空"""
    t = unicodedata.normalize('NFKC', seg or '')
    m = re.search(r'\d{1,2}\s*(?:/|月)\s*\d{1,2}', t)
    t = t[:m.start()] if m else ''
    t = _PLACE_LABEL_DROP.sub('', t)
    return t if len(t) >= 2 else ''


def _self_test_dated_hours_place():
    """同じ日に複数の会場の時刻を並べた投稿の照合(2026-10-13)。返り値は食い違いの一覧(空なら合格)"""
    cap = ('🪴アガベ展示即売会 開催！🪴\n⚫︎大曲店10/17(土)10:00〜12:00\n'
           '⚫︎大麻店10/17(土)14:00〜16:00\n⚫︎屯田店10/18(日)10:00〜12:00')
    bad = []
    cases = [
        ('大曲の回', {(10, 17)}, 'ジョイフルエーケー大曲店 アガベ展示即売会', {(10, 17): {(600, 720)}}),
        ('大麻の回', {(10, 17)}, 'ジョイフルエーケー大麻店（北海道江別市大麻198-3）', {(10, 17): {(840, 960)}}),
        ('屯田の回(その日は1店だけ)', {(10, 18)}, 'ジョイフルエーケー屯田店', {(10, 18): {(600, 720)}}),
        ('会場の書き方が違えば全部', {(10, 17)}, '別の店', {(10, 17): {(600, 720), (840, 960)}}),
        ('place なしは従来どおり', {(10, 17)}, None, {(10, 17): {(600, 720), (840, 960)}}),
    ]
    for label, md, place, want in cases:
        got = announced_dated_hours(cap, md, place=place)
        if got != want:
            bad.append((label, got, want))
    # 見出しが項目名だけの行は会場の見出しにならない
    one = '日時：10月31日（土）14:00〜20:00\n日時：11月1日（日）10:00〜15:00'
    got = announced_dated_hours(one, {(10, 31), (11, 1)}, place='NIGHTWALKER 堀江')
    if got != {(10, 31): {(840, 1200)}, (11, 1): {(600, 900)}}:
        bad.append(('項目名だけの見出し', got))
    return bad


def _self_test_dated_hours_multi():
    """日付の行に2日を並べる告知・月を省いた2日目・日だけの見出し・会期の中の企画(2026-10-16)。
    返り値は食い違いの一覧(空なら合格)。audit.time_vs_organizer_post が毎回呼ぶ"""
    bad = []
    md_cases = [
        ('📅 10月24日(土)・25日(日)', {(10, 24), (10, 25)}),
        ('📅 10月31日(土)・11月1日(日)', {(10, 31), (11, 1)}),
        ('10月30日(金)〜11月1日(日)', {(10, 30), (10, 31), (11, 1)}),
        ('2026.10/10(土)〜10/12(月)', {(10, 10), (10, 11), (10, 12)}),
        ('10/3（土）・4（日）・24（土）・25（日）', {(10, 3), (10, 4), (10, 24), (10, 25)}),
        ('10月24日(土) 10:00〜18:00', {(10, 24)}),
        ('10/24(土)・10:00〜', {(10, 24)}),
        ('10月25日(日)・24日(土)', {(10, 25)}),
        ('12月30日〜1月3日', {(12, 30), (1, 3)}),
    ]
    for text, want in md_cases:
        got = announced_month_days(text)
        if got != want:
            bad.append(('announced_month_days', text, got, want))
    hours_cases = [
        ('月を省いた2日目(アピタ足利)', '📅 10月24日(土)・25日(日)\n⏰ 10:00〜18:00（2日目17:00終了）\n📍 アピタ足利',
         {(10, 24), (10, 25)}, {(10, 24): {(600, 1080)}, (10, 25): {(600, 1080)}}),
        ('2日を並べた見出し(イオンモール日吉津)', '📅 10月31日(土)・11月1日(日)\n⏰ 10:00〜17:00',
         {(10, 31), (11, 1)}, {(10, 31): {(600, 1020)}, (11, 1): {(600, 1020)}}),
        ('日だけの見出し(ビザールプランツナイト)',
         '日程：2026年12月5日・6日\n▶︎ 5日(土) 17:00-22:00\n▶︎ 6日(日) 11:00-16:00',
         {(12, 5), (12, 6)}, {(12, 5): {(1020, 1320)}, (12, 6): {(660, 960)}}),
        ('同じ行の前に別の月の日付(オキボタの年間予定)', '2月27日(土)9:00〜16:30・28日(日)9:00〜15:00\n6月25日(金)〜28日(月)',
         {(6, 25), (6, 26), (6, 27), (6, 28)}, {}),
        ('同じ行の前と同じ月の2日目', '2月27日(土)9:00〜16:30・28日(日)9:00〜15:00',
         {(2, 27), (2, 28)}, {(2, 27): {(540, 990)}, (2, 28): {(540, 900)}}),
        ('企画の見出しが上', '🌵 POP UP\n10月23日(金)〜11月1日(日)\n\n🌙 OPENING EVENT\n10月24日(土) 19:00–22:00',
         {(10, 24)}, {}),
        ('企画の見出しが下', '10/24(SAT) - 11/1(SAT)\n\n10/24 19:00 - 22:00\nOPENING EVENT', {(10, 24)}, {}),
        ('見出しに会期の外の日がある', '10/17(土)・10/18(日)\n10:00〜16:00', {(10, 17)}, {}),
        ('1日だけの見出しは従来どおり', '10月18日(日)\n開催時間 10:00〜16:00', {(10, 18)}, {(10, 18): {(600, 960)}}),
        # 2026-11-05。同じ行の2つ目の範囲も見出しの日に紐づく(Jolie Nursery の一覧の三郷の回)
        ('同じ行の2つ目の範囲', '開催日時\n10月24日(土)・25日(日)\n9:00〜12:00/13:00〜17:00(両日共通)',
         {(10, 24), (10, 25)}, {(10, 24): {(540, 720), (780, 1020)}, (10, 25): {(540, 720), (780, 1020)}}),
    ]
    for label, cap, md, want in hours_cases:
        got = announced_dated_hours(cap, md)
        if got != want:
            bad.append((label, got, want))
    ev = {'slug': 't', 'name': '生産者A 多肉イベント in アピタ足利店', 'date': '2026-10-24',
          'dateEnd': '2026-10-25', 'organizerIg': 'grower_a'}
    posts = {'grower_a': [{'timestamp': '2026-10-15T16:11:15+0000', 'permalink': 'u1',
                           'caption': '生産者A 多肉イベント開催 10月24日(土)・25日(日) 栃木県足利市\n\n'
                                      '📅 10月24日(土)・25日(日)\n⏰ 10:00〜18:00（2日目17:00終了）\n📍 アピタ足利'}]}
    if len(organizer_post_hours_missing(ev, posts)) != 2:
        bad.append(('time が空なら両日を出す', organizer_post_hours_missing(ev, posts)))
    ev2 = dict(ev, time='10:00〜18:00（最終日は17:00まで）')
    if organizer_post_hours_missing(ev2, posts):
        bad.append(('time が告知どおりなら出さない', organizer_post_hours_missing(ev2, posts)))
    return bad


def coexisting_pairs(events):
    """同じ会場・同じ日に並べて開く別の回の組。{frozenset((slug, slug))}(2026-10-10)

    events.json の回に coexistsWith=<相手のslug>(文字列か配列)を書いたものだけ。
    audit.duplicate_venue_date が二重掲載の疑いから外すのに使う。
    坪井健樹園の 11/1 は FELICITA の『ビザールプランツ 名古屋ノ陣』と、隣の屋外駐車場で
    ディッキアの『DYCKIA EVENT NEEDLES』が主催も告知も別に開かれる。
    """
    out = set()
    for e in events:
        cw = e.get('coexistsWith') or []
        for o in ([cw] if isinstance(cw, str) else cw):
            if o and o != e.get('slug'):
                out.add(frozenset((e.get('slug'), o)))
    return out


def announced_hours_for_event(caption, event_days, min_minutes=120):
    """告知本文の開催時間(announced_hours)のうち、この回の会期の外の日付にだけ紐づくものを除く(2026-10-10)。

    Lier.succulent の巡業日程の投稿(DdszFGQBiY-)は冒頭に『第9回花友フェスタin大阪 12/19(土)9:00~16:00』を
    書き、その下に各会場の日付だけを並べる。高知 蔦屋書店回(10/18・time 11:00〜16:00)は sourceUrl が
    この投稿なので、time_vs_organizer_post が 12/19 の 9:00〜16:00 を「告知の時刻」と読んで食い違いを出した。
    日付に紐づいた範囲(announced_dated_hours)は、会期の日に紐づくものだけを比べる。
    日付に紐づかない範囲は従来どおり比べる(日付を見出しに書かない告知が多いので落とさない)。
    event_days は event_month_days(e) の (月, 日) の集合。
    """
    all_r = announced_hours(caption, min_minutes)
    dated = announced_dated_hours(caption, announced_month_days(caption or ''), min_minutes)
    mine, other = set(), set()
    for d, rs in dated.items():
        (mine if d in (event_days or set()) else other).update(rs)
    return [r for r in all_r if r in mine or r not in other]


# 複数の催しを見出しで並べた投稿(出店予定の一覧)で、見出しにする行。【名前】か、絵文字で挟んだ「名前」
_SECTION_HEAD = re.compile(r'^\W{0,4}[【「『][^】」』\n]{2,60}[】」』]\W{0,4}$')
# 同じ記号で両端を挟んだ見出し(▪️ 名前 ▪️、🌹名前🌹)
_SECTION_HEAD_MARK = re.compile(r'^(?P<m>[^\w\s【「『(（]{1,3})\s*[^\n]{2,60}?\s*(?P=m)$')


def _is_section_head(t):
    return bool(_SECTION_HEAD.match(t) or _SECTION_HEAD_MARK.match(t)) and not _SECTION_RULE.match(t)
# 節の区切り行(⭐︎⭐︎⭐︎…、━━━、-——— など同じ記号の並び)
_SECTION_RULE = re.compile(r'^[\s⭐︎☆★＊*━─\-—–=_~〜・]{5,}$')


def event_section(caption, e):
    """本文が見出しで2つ以上の催しを並べ、その1つがこの回の名前なら、その見出しから次の見出しか区切り行までを返す。
    当たらなければ本文をそのまま返す。

    浦部陽向園の告知(De5creYzXjg)は【金岡みどりのマルシェ】の節に時刻を書かず、下の節に
    靱公園植木市 9時〜17時・甲子園口バル&マルシェ 10:00〜17:00 を並べる。本文全体を読むと
    金岡の回(9:00〜15:00)が time_vs_organizer_post で鳴った(2026-11-17)。"""
    cap = caption or ''
    lines = cap.split('\n')
    heads = [i for i, l in enumerate(lines) if _is_section_head(l.strip())]
    if len(heads) < 2:
        return cap
    keys = event_name_keys(e)
    if not keys:
        return cap
    # 主催名で始まる回は、店の営業案内の見出しにも先頭の数文字が当たる。いちばん長く一致した見出しを採る
    fulls = [name_key_text(n) for n in [e.get('name') or ''] + list(e.get('aliases') or [])]
    best, best_len = None, 0
    for i in heads:
        h = name_key_text(lines[i])
        if not any(k in h for k in keys):
            continue
        n = max((len(os.path.commonprefix([f, h[j:]])) for f in fulls for j in range(len(h))), default=0)
        if n > best_len:
            best, best_len = i, n
    if best is None:
        return cap
    out = [lines[best]]
    for l in lines[best + 1:]:
        t = l.strip()
        if _is_section_head(t) or _SECTION_RULE.match(t):
            break
        out.append(l)
    return '\n'.join(out)


def _self_test_start_time_list():
    """開始時刻を並べた「11時〜 18時〜」を開催時間の範囲と読まない(2026-11-21、緑楽宴 Df9HaBuGAYX)。
    返り値は食い違いの一覧(空なら合格)。audit.time_vs_organizer_post が毎回呼ぶ"""
    bad = []
    acc = 'honoka.kakogawa'
    cap = '11月22日\u3000緑楽宴イベント\n11時〜\u300018時〜\n数量限定ビカクシダのドワーフ特売'
    ev = {'slug': 'mg', 'name': '緑楽宴', 'date': '2026-11-22', 'organizerIg': acc,
          'time': '1部 10:00〜16:00／2部 17:00〜21:00'}
    posts = {acc: [{'timestamp': '2026-11-20T07:26:18+0000', 'permalink': 'u1', 'caption': cap}]}
    got = organizer_post_hours_missing(ev, posts)
    if got:
        bad.append(('開始時刻の列は範囲にしない', got))
    posts2 = {acc: [{'timestamp': '2026-11-20T07:26:18+0000', 'permalink': 'u1',
                     'caption': cap.replace('11時〜\u300018時〜', '11時〜18時')}]}
    if not organizer_post_hours_missing(ev, posts2):
        bad.append(('11時〜18時は従来どおり出る(検査が空振りしていない)',))
    if time_ranges('9:00〜15:00\n-——') != [(540, 900)]:
        bad.append(('次の行の区切り線で範囲を落とさない',))
    return bad


def _self_test_event_section():
    """見出しで並べた投稿は、この回の節の時刻だけを読む(2026-11-17)。
    返り値は食い違いの一覧(空なら合格)。audit.time_vs_organizer_post が毎回呼ぶ"""
    bad = []
    ev = {'name': '金岡みどりのマルシェ（2026年11月）', 'aliases': ['金岡みどりのマルシェ']}
    cap = ('【金岡みどりのマルシェ】\n\n11月25日(水)〜30日(月)に開催いたします\n\n⭐︎⭐︎⭐︎⭐︎⭐︎⭐︎\n\n'
           '🌹靱公園植木市🌹\n11月7日（土）〜11月23日(月)\n🕘9時〜17時まで🕘\n\n'
           '🥘「第13回甲子園口バル&マルシェ」🥘\n11月14.15日(土日)\n10:00〜17:00\n\n'
           '🍊「モロモロプランツ」🍊\n11月21日.22日(土日)\n両日10:00〜16:00')
    if announced_hours(event_section(cap, ev)):
        bad.append(('別の節の時刻を読んだ', announced_hours(event_section(cap, ev))))
    # 同じ投稿で別の節の催しが会期中の日付と時刻を持っても、この回の欠けにしない(2026-11-25、DgHGff2zZ2g)
    acc = 'yokoen_tk'
    cap3 = ('【靱公園植木市終了いたしました】\n明日25日(水)からは、金岡みどりのマルシェ開催です\n\n'
            '🟢「金岡みどりのマルシェ」🟢\n\n11月25日（水）〜30日（月）\n\n期間中の平日\n25日〜27日、30日\n9:00〜15:00\n'
            '-——————\n28.29日（土日）のみ9:00〜16:00\n\n'
            '🪴「第4回珍奇植物フェア」🪴\n\n11月29日(日)\n10:00〜15:00\n名古屋ハウジングセンター春日井会場')
    ev3 = {'slug': 'km', 'name': '金岡みどりのマルシェ（2026年11月）', 'aliases': ['金岡みどりのマルシェ'],
           'date': '2026-11-25', 'dateEnd': '2026-11-30', 'organizerIg': acc,
           'time': '9:00〜15:00（11/28・11/29は16:00まで）'}
    got = organizer_post_hours_missing(ev3, {acc: [{'timestamp': '2026-11-24T10:00:00+0000', 'permalink': 'u3', 'caption': cap3}]})
    if got:
        bad.append(('別の節の催しの日付つき時刻を欠けにした', got))
    ev2 = {'name': 'モロモロプランツ'}
    if not announced_hours(event_section(cap, ev2)):
        bad.append(('自分の節の時刻を落とした(検査が空振りする)',))
    # 記号で挟んだ見出しも節に分ける。店の営業時間の節を読まない(2026-12-05、vandaka plants Dge3cqJzafh)
    ev4 = {'name': 'vandaka plants CHRISTMAS POP-UP（恵比寿ガーデンプレイス）'}
    cap4 = ('▪️ vandaka plants CHRISTMAS POP-UP ▪️\n\n会期：2026年12月11日(金)〜12月27日(日)\n時間：10:00〜20:00\n\n'
            '▪️vandaka plants KYOTO▪️\n12/13(日)11:00-17:00\n\n▪️ vandaka plants TOKYO ▪️\n平日13:00-20:00\n土日祝11:00-19:00')
    sec4 = event_section(cap4, ev4)
    if 'KYOTO' in sec4 or 'TOKYO' in sec4 or '10:00〜20:00' not in sec4:
        bad.append(('記号で挟んだ見出しで節に分けていない', sec4[:80]))
    # 催しの見出しに主催名が無く、店の見出しが先に並ぶ投稿(DhNdRbaOc4M)
    ev5 = dict(ev4, aliases=['CHRISTMAS POP-UP in Yebisu Garden Place'])
    cap5 = ('▪️vandaka plants KYOTO▪️\n12/13(日)11:00-17:00\n\n▪️ CHRISTMAS POP-UP in Yebisu Garden Place▪️\n'
            '会期：2026年12月11日(金)〜12月27日(日)\n時間：10:00〜20:00\n\n▪️ vandaka plants TOKYO ▪️\n平日13:00-20:00')
    sec5 = event_section(cap5, ev5)
    if 'KYOTO' in sec5 or '10:00〜20:00' not in sec5:
        bad.append(('主催名だけが当たる店の見出しを採った', sec5[:80]))
    one = '【金岡みどりのマルシェ】\n11月25日\n9:00〜15:00\n⭐︎⭐︎⭐︎⭐︎⭐︎\n10:00〜17:00'
    if event_section(one, ev) != one:
        bad.append(('見出しが1つの投稿は本文全体を読む',))
    return bad


# 投稿の本文がその回を名前で指しているかを見る鍵。数字・記号・「第◯回」「vol.◯」を落とした先頭6字。
# ig-organizer-watch.name_key は文字クラス [vol.Vol] で v・o・l を名前の途中からも落としており
# (「Plant Freaks」→「PantFr」)、ラテン文字の名前の1割が本文に当たらなかった(2026-10-08)。
_NAME_KEY_VOL = re.compile(r'(?i)(?<![a-z])vol\.?(?=\s*\d)')
_NAME_KEY_DROP = re.compile(r'[0-9第回\s()（）【】「」『』・･.\-–—!！?？#＃]+')


def name_key_text(s):
    """name_key の比べる形。本文の側もこれに通してから `in` で当てる"""
    t = unicodedata.normalize('NFKC', s or '')
    return _NAME_KEY_DROP.sub('', _NAME_KEY_VOL.sub('', t)).lower()


def event_name_keys(e, width=6):
    """name と aliases から作る鍵の一覧。3字に満たない鍵は一般語に当たるので使わない"""
    out = []
    for n in [e.get('name') or ''] + list(e.get('aliases') or []):
        k = name_key_text(n)[:width]
        if len(k) >= 3 and k not in out:
            out.append(k)
    return out


def organizer_post_hours_missing(e, posts_by_account, org_events=()):
    """主催の投稿に書かれた日付つきの開催時間のうち、time に無いもの。[(月日, 範囲, permalink, 投稿日)]

    見る投稿は、その回の名前(event_name_keys)と会期の全日を書いている主催の投稿だけ。
    出店者の募集の投稿は見ない。同じ日を書いた投稿が複数あれば新しいほうだけを見る
    (6月の速報「10:00〜16:00(仮)」を、9月の確定の告知「10:00～15:30」が上書きする)。
    time 側は時刻の点(clock_minutes)で比べるので「（27日は16:00まで）」の形も通る。

    同じ主催の別の回(org_events)が、その日にその時刻を time に持っていれば、その時刻は
    別の回のものとして数えない(2026-10-17)。ジョイフルエーケーは同じ日に大曲店 10:00〜12:00・
    大麻店 14:00〜16:00 を開き、大麻店だけを書いた告知(DejLwSkkyGQ)の 14:00〜16:00 で
    大曲店の回が鳴った。投稿が店名を見出しにしていない文中の書き方だと、place では切れない。
    """
    md = event_month_days(e)
    if not md:
        return []
    keys = event_name_keys(e)
    have = clock_minutes(e.get('time') or '')
    latest = {}
    for acc in organizer_ig_handles(e):
        for p in posts_by_account.get(acc) or []:
            cap = p.get('caption') or ''
            if any(w in cap for w in ANNOUNCED_RECRUIT_WORDS):
                continue
            if not md <= announced_month_days(cap):
                continue
            if keys and not any(k in name_key_text(cap) for k in keys):
                continue
            ts = p.get('timestamp') or ''
            place = ' '.join(str(e.get(k) or '') for k in ('venue', 'location', 'name'))
            # 見出しで複数の催しを並べた投稿は、この回の節だけを読む
            for d, rs in announced_dated_hours(event_section(cap, e), md, place=place).items():
                if d not in latest or ts > latest[d][0]:
                    latest[d] = (ts, rs, p.get('permalink') or '')
    sibling = {}
    for o in org_events or ():
        if o is e or (o.get('slug') and o.get('slug') == e.get('slug')) or is_cancelled(o):
            continue
        o_have = clock_minutes(o.get('time') or '')
        for d in event_month_days(o):
            sibling.setdefault(d, set()).update(o_have)
    out = []
    for d, (ts, rs, link) in sorted(latest.items()):
        for r in sorted(rs):
            if not {r[0], r[1]} <= have and not {r[0], r[1]} <= sibling.get(d, set()):
                out.append((d, r, link, ts[:10]))
    return out


_ADMISSION_LINE = re.compile(r'(?:入場|入園|入館|観覧)無料|入場(?:料|券)[^。]{0,24}?\d[\d,]*\s*円|'
                             r'(?:前売|当日券|先行入場|一般入場)[^。]{0,24}?\d[\d,]*\s*円')


def organizer_post_admission(e, posts_by_account):
    """主催の投稿に書かれた、この回の入場料の行。新しい投稿から [(行, permalink, 投稿日)](2026-12-30)

    見る投稿は、会期の全日を書いていて、回の名前(event_name_keys)があるもの。行の中に別の日付があれば
    その行は採らない(Lier の巡業の投稿は、回の日程の下に直売所の「12/26・27 入場無料」を書いている)。
    """
    md = event_month_days(e)
    if not md:
        return []
    keys, out = event_name_keys(e), []
    for acc in organizer_ig_handles(e):
        for p in posts_by_account.get(acc) or []:
            cap = p.get('caption') or ''
            if not md <= announced_month_days(cap) or (keys and not any(k in name_key_text(cap) for k in keys)):
                continue
            for line in unicodedata.normalize('NFKC', event_section(cap, e)).split('\n'):
                # 「27日:先行入場…」は月が前の行にある。別の回の日付も書いた投稿では、どの回の27日か決められない
                days = {int(d) for d in re.findall(r'(?<![\d月/])(\d{1,2})日', line)}
                if (_ADMISSION_LINE.search(line) and not announced_month_days(line) - md
                        and days <= {d for _m, d in md} and not (days and announced_month_days(cap) - md)):
                    out.append((line.strip()[:60], p.get('permalink') or '', (p.get('timestamp') or '')[:10]))
    return sorted(out, key=lambda x: x[2], reverse=True)


def _self_test_organizer_post_admission():
    """返り値は食い違いの一覧(空なら合格)。audit.admission_in_organizer_post が毎回呼ぶ"""
    ev = {'slug': 'a', 'name': '春の植物市', 'date': '2027-04-03', 'dateEnd': '2027-04-04', 'organizerIg': 'org'}
    def got(cap):
        return bool(organizer_post_admission(ev, {'org': [{'timestamp': '2026-12-01T00:00:00+0000', 'permalink': 'u', 'caption': cap}]}))
    cases = [('入場無料', '春の植物市\n2027年4月3日(土)・4日(日)\n入場無料', True),
             ('前売と当日', '春の植物市\n4月3日・4月4日\n前売り券 700円、当日券 1,000円', True),
             ('別の日の催し', '春の植物市 4月3日・4月4日\n直売所 12/26(土) 10時〜17時・入場無料', False),
             ('年間日程の中の別の回', '春の植物市 4月3日・4月4日 / 冬の植物市 2月27日・28日\n27日:先行入場 1,000円', False),
             ('日が同じで月の違う回', '春の植物市 4月3日・4月4日 / 冬の植物市 2月3日\n3日:先行入場 1,000円', False),
             ('別の催しの投稿', '秋の植物市 4月3日・4月4日 会場\n入場無料', False),
             ('出店料', '春の植物市 4月3日・4月4日\n出店料 5,000円', False)]
    return [n for n, cap, want in cases if got(cap) != want]


def _self_test_guest_visit_hours():
    """協賛・ゲストの来店枠の時刻を、開催時間の欠けとして出さない(2026-10-24)。
    返り値は食い違いの一覧(空なら合格)。audit.time_vs_organizer_post が毎回呼ぶ"""
    bad = []
    acc = 'rareplantsjapan2025'
    cap = ('Senが RARE PLANTS COLLECTION に協賛します。\n\n11月18日（水）は担当者が会場に来店予定。\n\n■来店予定\n\n'
           '2026年11月18日（水）\n10:00〜12:00予定\n\n■開催期間\n\n2026年11月18日（水）〜11月24日（火）')
    posts = {acc: [{'timestamp': '2026-10-23T10:03:19+0000', 'permalink': 'u1', 'caption': cap}]}
    ev = {'slug': 'rp', 'name': 'RARE PLANTS COLLECTION', 'date': '2026-11-18', 'dateEnd': '2026-11-24',
          'venue': '阪急うめだ本店', 'organizerIg': acc}
    got = organizer_post_hours_missing(ev, posts)
    if got:
        bad.append(('来店予定の時刻は開催時間の欠けにしない', got))
    cap2 = cap.replace('■来店予定', '■開催時間').replace('来店予定', '参加')
    posts2 = {acc: [{'timestamp': '2026-10-23T10:03:19+0000', 'permalink': 'u1', 'caption': cap2}]}
    if not organizer_post_hours_missing(ev, posts2):
        bad.append(('見出しが来店予定でなければ従来どおり出る(検査が空振りしていない)',))
    return bad


def _self_test_hours_sibling():
    """同じ主催・同じ日の別の回の時刻を、この回の欠けとして出さない(2026-10-17)。
    返り値は食い違いの一覧(空なら合格)。audit.time_vs_organizer_post が毎回呼ぶ"""
    bad = []
    acc = 'joyfulak_gardencenter'
    posts = {acc: [{'timestamp': '2026-10-16T09:12:39+0000', 'permalink': 'u1',
                    'caption': 'アガベ展示即売会、いよいよ明日！\nジョイフルエーケー大麻店です！\n'
                               '大麻店は明日10/17(土)14:00〜16:00開催\nぜひお越しください！'}]}
    omagari = {'slug': 'om', 'name': 'アガベ展示即売会（ジョイフルエーケー大曲店）', 'date': '2026-10-17',
               'time': '10:00〜12:00', 'venue': 'ジョイフルエーケー大曲店', 'organizerIg': acc}
    ooasa = {'slug': 'oo', 'name': 'アガベ展示即売会（ジョイフルエーケー大麻店）', 'date': '2026-10-17',
             'time': '14:00〜16:00', 'venue': 'ジョイフルエーケー大麻店', 'organizerIg': acc}
    if not organizer_post_hours_missing(omagari, posts):
        bad.append(('別の回を渡さなければ従来どおり出る(検査が空振りしていない)',))
    got = organizer_post_hours_missing(omagari, posts, [omagari, ooasa])
    if got:
        bad.append(('別の回の時刻は出さない', got))
    if organizer_post_hours_missing(ooasa, posts, [omagari, ooasa]):
        bad.append(('時刻を持つ回は出ない', organizer_post_hours_missing(ooasa, posts, [omagari, ooasa])))
    other_day = dict(ooasa, slug='od', date='2026-10-18')
    if not organizer_post_hours_missing(omagari, posts, [omagari, other_day]):
        bad.append(('別の日の回の時刻では消さない',))
    return bad


# --- 主催の最新の告知が書く会期と、掲載の会期のずれ (2026-10-16) ------------------------
# hugcoffee 南町店の PLANTS and COFFEE は 09-20・10-07 の投稿が「10/24〜11/1」、10-15 の投稿が
# 「🌵 CHAM POP UP 10月23日(金)〜11月1日(日)」で、掲載は 10/24 からのままだった。主催が後から
# 会期を動かしても、どの検査も見ていなかった(organizer_unlisted_dates は 10/23 を「掲載済みの回を
# 含む上位の会期」として黙らせる)。範囲の端が会期の端から3日以内でずれている投稿だけを出す。
# 上位の催しの会期(デザイン週間・フェアの期間)と、同じ主催の別の回で埋まる日(巡業)は除く。
SPAN_UMBRELLA_WORDS = ('期間', '枠組', 'フェア', '週間', 'ウィーク', 'WEEK', 'Week', 'week', '会期中', '開催中')


def announced_ranges(text, year):
    """告知本文の会期の範囲 [(開始日, 終了日, 範囲の前後の文)]。「〜」で繋いだ範囲と、
    続きの日で連続する2日以上(「10月24日(土)・25日(日)」)。年は year(年をまたぐ範囲は数えない)"""
    t = unicodedata.normalize('NFKC', text or '')
    out = []
    for m in _ANN_FULL.finditer(t):
        mo = int(m.group('ym') or m.group('m'))
        d = int(m.group('yd') or m.group('kd') or m.group('sd'))
        pos, last, contiguous = m.end(), d, True
        while True:
            c = _ANN_CONT.match(t, pos)
            if not c:
                break
            d2 = int(c.group(1))
            if not (last < d2 <= 31):
                break
            contiguous = contiguous and d2 == last + 1
            pos, last = c.end(), d2
        r = _ANN_RANGE.match(t, pos)
        try:
            a = date(year, mo, d)
            if r:
                b = date(year, int(r.group(1)) if r.group(1) else mo, int(r.group(2)))
                tail = r.end()
            elif last != d and contiguous:
                b = date(year, mo, last)
                tail = pos
            else:
                continue
        except ValueError:
            continue
        if a < b and (b - a).days <= 62:
            out.append((a, b, t[max(0, m.start() - 30):tail + 30]))
    return out


def organizer_post_span_drift(e, posts_by_account, org_events=(), max_shift=3):
    """主催の最新の告知(名前の鍵を書き、会期と重なる範囲を持つ投稿のうち一番新しいもの)が、
    掲載と1〜max_shift 日ずれた会期を書いていれば [(開始日, 終了日, permalink, 投稿日)]。

    その投稿が掲載どおりの範囲も書いていれば出さない。範囲の前後の文に上位の催しの語
    (SPAN_UMBRELLA_WORDS)がある範囲と、ずれた日が同じ主催の別の回(org_events)の会期に
    入る範囲(巡業の日程を並べた投稿)は数えない。"""
    d0, d1 = event_span(e)
    try:
        a, b = date.fromisoformat(d0), date.fromisoformat(d1)
    except (TypeError, ValueError):
        return []
    keys = event_name_keys(e)
    other_days = set()
    for o in org_events or ():
        if o.get('slug') == e.get('slug') or is_cancelled(o):
            continue
        try:
            oa, ob = date.fromisoformat(event_span(o)[0]), date.fromisoformat(event_span(o)[1])
        except (TypeError, ValueError):
            continue
        x = oa
        while x <= ob and (x - oa).days <= 62:
            other_days.add(x)
            x += timedelta(days=1)
    best = None
    for acc in organizer_ig_handles(e):
        for p in posts_by_account.get(acc) or []:
            cap = p.get('caption') or ''
            if any(w in cap for w in ANNOUNCED_RECRUIT_WORDS):
                continue
            if keys and not any(k in name_key_text(cap) for k in keys):
                continue
            rs = [(x, y, ctx) for x, y, ctx in announced_ranges(cap, a.year) if x <= b and y >= a]
            if not rs:
                continue
            ts = p.get('timestamp') or ''
            if best is None or ts > best[0]:
                best = (ts, p.get('permalink') or '', rs)
    if not best:
        return []
    ts, link, rs = best
    if any((x, y) == (a, b) for x, y, _ in rs):
        return []
    out = []
    for x, y, ctx in rs:
        if abs((x - a).days) > max_shift or abs((y - b).days) > max_shift:
            continue
        if any(w in ctx for w in SPAN_UMBRELLA_WORDS):
            continue
        # 日程変更の告知が並べる「変更前」の会期。掲載は変更後に直してある
        if '変更前' in ctx and x.isoformat() == e.get('previousStartDate'):
            continue
        extra = set()
        z = x
        while z <= y:
            if not (a <= z <= b):
                extra.add(z)
            z += timedelta(days=1)
        if extra and extra <= other_days:
            continue
        out.append((x.isoformat(), y.isoformat(), link, ts[:10]))
    return out


def _self_test_organizer_post_span():
    """organizer_post_span_drift の規則(2026-10-16)。返り値は食い違いの一覧(空なら合格)"""
    bad = []
    ev = {'slug': 'pc', 'name': 'PLANTS and COFFEE（CHAM × hugcoffee 南町店）', 'date': '2026-10-24',
          'dateEnd': '2026-11-01', 'organizerIg': 'hugcoffee_minamicho'}
    def posts(*caps):
        return {'hugcoffee_minamicho': [{'timestamp': f'2026-10-{10 + i:02d}T00:00:00+0000', 'permalink': f'u{i}',
                                         'caption': c} for i, c in enumerate(caps)]}
    new = 'PLANTS and COFFEE\n🌵 CHAM POP UP\n10月23日(金)〜11月1日(日)\n\n🌙 OPENING EVENT\n10月24日(土) 19:00–22:00'
    old = 'PLANTS and COFFEE\n10/24(SAT) - 11/1(SAT)'
    cases = [
        ('最新の告知が開始日を1日前に', posts(old, new), [], [('2026-10-23', '2026-11-01', 'u1', '2026-10-11')]),
        ('最新の告知が掲載どおり', posts(new, old), [], []),
        ('上位の会期の語', posts('PLANTS and COFFEE は 10月23日(金)〜11月1日(日)の期間に開かれる週間の企画'), [], []),
        ('ずれた日が同じ主催の別の回', posts(new),
         [{'slug': 'x', 'date': '2026-10-23', 'dateEnd': '2026-10-23'}], []),
        ('4日以上のずれは出さない', posts('PLANTS and COFFEE 10月17日(土)〜11月1日(日)'), [], []),
        ('名前の無い投稿は見ない', posts('🌵 CHAM POP UP\n10月23日(金)〜11月1日(日)'), [], []),
    ]
    for label, pba, others, want in cases:
        got = organizer_post_span_drift(ev, pba, others)
        if got != want:
            bad.append((label, got, want))
    one = {'slug': 'b', 'name': 'BOTANICAL STYLE -Beppu Oita-', 'date': '2026-10-10', 'dateEnd': '2026-10-10',
           'organizerIg': 'earthwalk_plants'}
    pba = {'earthwalk_plants': [{'timestamp': '2026-09-28T01:06:40+0000', 'permalink': 'e1',
                                 'caption': '10/10-11\nBOTANICAL STYLE-Beppu Oita-\n大分県別府市 別府駅市場'}]}
    if organizer_post_span_drift(one, pba) != [('2026-10-10', '2026-10-11', 'e1', '2026-09-28')]:
        bad.append(('1日の回に2日の範囲', organizer_post_span_drift(one, pba)))
    moved = {'slug': 'bp', 'name': 'ボタパラ Vol.5', 'date': '2027-04-11', 'dateEnd': '2027-04-11',
             'organizerIg': 'bp'}
    pbm = {'bp': [{'timestamp': '2026-12-21T13:40:14+0000', 'permalink': 'm1',
                   'caption': 'ボタパラ Vol.5\n■ 変更前\n4月10日(土)・11日(日)（2日間開催）\n■ 変更後\n4月11日(日)（1日開催）'}]}
    if organizer_post_span_drift(dict(moved, previousStartDate='2027-04-10'), pbm):
        bad.append(('日程変更の告知の「変更前」を会期と読んだ',))
    if not organizer_post_span_drift(moved, pbm):
        bad.append(('変更を反映していない回は従来どおり出る(検査が空振りしていない)',))
    if announced_ranges('10/3（土）・4（日）・24（土）・25（日）', 2026):
        bad.append(('連続しない続きの日は範囲にしない', announced_ranges('10/3（土）・4（日）・24（土）・25（日）', 2026)))
    if [(x.isoformat(), y.isoformat()) for x, y, _ in announced_ranges('📅 10月24日(土)・25日(日)', 2026)] != [
            ('2026-10-24', '2026-10-25')]:
        bad.append(('連続する続きの日は範囲', announced_ranges('📅 10月24日(土)・25日(日)', 2026)))
    return bad


# 説明文が名乗る「その日」。「11月1日は」「27日は」「9/26」「初日」「最終日」「2日目」
_DESC_DAYREF = re.compile(r'(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*日(?!間|目)|(\d{1,2})/(\d{1,2})'
                          r'|(初日|最終日)|([2-9])日目')
# 説明文の時刻のうち、催しの開催時間ではないもの(常設の店の営業時間・企画の時刻・問い合わせ窓口の受付時間)。
# 問い合わせ窓口は 2026-10-14 に足した。植祭 Global Botanical Jam 2026夏 の説明文
# 「問い合わせは静岡第一テレビ事業部が平日10時から17時まで受け付けている」を開催時間と読んだ
_DESC_NOT_HOURS = ANNOUNCED_SUBEVENT_WORDS + ('営業', '問い合わせ', '問合せ', '受け付け', '受付', '窓口')


def description_hours_missing(e, undated=False):
    """説明文に書いた開催時間が time に無い。[(会期内の日 or None, 範囲)]

    説明文は告知を読んで書いているので、そこに出た開催時間は time にも入っているはず。
    time が空なのに説明文が「10時から16時」と書く回(7〜9月に30件)と、
    説明文の「11月1日は10時から15時まで」が time に無い回を出す。2時間未満の範囲と、
    同じ文に企画・営業・問い合わせの語がある範囲は数えない。
    time が空の回は [(None, 範囲)] の1件だけを返す。

    undated=True なら、日を名乗らない範囲(「10時から16時まで開く」)も time と比べる(2026-10-14)。
    これまでは time が入っている回だと日を名乗る範囲しか比べず、1日だけの回の説明文の
    「11時から16時まで」と time の 7:00〜16:00 が食い違っても通っていた(PICNIC GARDEN vol.23。
    enrich が施設のイベント一覧の頁から別の催しの時刻を書いた)。日を名乗らない範囲は会期の
    全日に掛かるとみなし、範囲の両端が time の時刻に無ければ (None, 範囲) で返す。
    呼ぶ側は time が空かどうかを e で見ること(None だけでは区別しない)。
    """
    d0, d1 = event_span(e)
    try:
        a = date.fromisoformat(d0)
        b = date.fromisoformat(d1 or d0)
    except (TypeError, ValueError):
        return []
    days = [a + timedelta(n) for n in range(min((b - a).days, 62) + 1)]
    ds = unicodedata.normalize('NFKC', e.get('description') or '')
    t = e.get('time') or ''
    have = clock_minutes(t)
    out = []
    for m in time_range_matches(ds):
        rr = time_ranges(m.group(0))
        if not rr or rr[0][1] - rr[0][0] < 120:
            continue
        pre = ds[ds.rfind('。', 0, m.start()) + 1:m.start()]
        if any(w in pre or w in ds[m.end():m.end() + 12] for w in _DESC_NOT_HOURS):
            continue
        if not t.strip():
            return [(None, rr[0])]
        refs = list(_DESC_DAYREF.finditer(pre[-16:]))
        if not refs:
            if undated and not {rr[0][0], rr[0][1]} <= have:
                out.append((None, rr[0]))
            continue
        g = refs[-1].groups()
        day = None
        if g[4] == '初日' and len(days) > 1:
            day = days[0]
        elif g[4] == '最終日' and len(days) > 1:
            day = days[-1]
        elif g[5]:
            day = days[int(g[5]) - 1] if len(days) >= int(g[5]) else None
        elif g[1] or g[3]:
            mo = int(g[2]) if g[2] else (int(g[0]) if g[0] else None)
            dd = int(g[3]) if g[3] else int(g[1])
            day = next((x for x in days if x.day == dd and (mo is None or x.month == mo)), None)
        if day is not None and not {rr[0][0], rr[0][1]} <= have:
            out.append((day, rr[0]))
    return out


def _self_test_description_hours():
    """description_hours_missing の自己テスト(2026-10-14)。audit.time_vs_description が毎回呼び、失敗を同じ検査の行に出す"""
    def ev(t, d, a='2026-08-02', b=None):
        return {'slug': 'x', 'date': a, 'dateEnd': b or a, 'time': t, 'description': d}
    cases = [
        ('日を名乗らない範囲が time と違う(PICNIC GARDEN vol.23)',
         ev('7:00〜16:00', 'ビッグルーフ滝沢小ホールに10店舗が出店し、11時から16時まで多肉植物と関連物販を行う。'),
         True, [(None, (660, 960))]),
        ('undated=False なら従来どおり見ない',
         ev('7:00〜16:00', '11時から16時まで多肉植物と関連物販を行う。'), False, []),
        ('一致していれば出さない', ev('11:00〜16:00', '11時から16時まで開く。'), True, []),
        ('問い合わせ窓口の受付時間は開催時間ではない(植祭 Global Botanical Jam)',
         ev('10:00〜16:00（最終入場15:30）', '2日間、いずれも10時から16時まで。問い合わせは静岡第一テレビ事業部が'
            '平日10時から17時まで受け付けている。', '2026-08-15', '2026-08-16'), True, []),
        ('最終日の時刻を括弧で持つ time', ev('10:00〜16:00（18日は15:00まで）', '10時から16時(18日は15時まで)開く。',
                                          '2026-10-17', '2026-10-18'), True, []),
        ('販売と競りの時刻を持つ time(富士多肉 8/29)',
         ev('10:00〜14:00（14:00から競り）', '10時から14時まで多肉植物とサボテンを販売し、14時からは競りを行う。',
            '2026-08-29'), True, []),
        ('time が空なら1件だけ', ev('', '10時から16時まで開く。'), True, [(None, (600, 960))]),
    ]
    bad = []
    for label, e, und, want in cases:
        got = description_hours_missing(e, undated=und)
        if got != want:
            bad.append(f'{label}: 期待 {want} / 実際 {got}')
    return bad


# --- 説明文が「未発表」と書く項目に値が入っている (2026-10-14) ---
# Jolie Nursery の新潟の回(10/10-11)は、掲載時の説明文が「開始時刻は主催の告知待ち。」で time は空だった。
# 同じ朝の sync-events の enrich が、出典の一覧頁(jolienursery.co.jp/pages/events)に並ぶ別の回
# (茨木 9/19 の 9:00〜16:00)の時刻を time に書き、説明文と time が食い違ったまま会期を過ぎた。
# time と説明文の時刻の照合(description_hours_missing)は、説明文に時刻が無いので働かない。
# 値を埋める側(enrich・アイキャッチの回・手の修正)が説明文の「未発表」の一文を消し忘れても同じ形になる。
# 文ごとに「◯◯は未発表/告知待ち/告知に無い/後日…」の主題(は・と・・・や の前の語)を取り、
# その項目に値が入っていれば出す。
_UNANN_NEG = re.compile(
    r'(?:未発表|未定|未公表|告知(?:時点)?に(?:は)?(?:まだ)?(?:無|な)(?:い|く|かった)|告知されていな|'
    r'発表されていな|公表されていな|明らかにされていな|決まっていな|出ていな|書かれていな|載っていな|'
    r'(?:後日|追って)(?:の)?(?:告知|発表|案内|お知らせ|知らせ)|決まり(?:しだい|次第)|告知待ち|発表待ち)')
# (項目の別名, 主題の語)。出店時間・配布時間・受付時間などは回の開催時間ではないので、
# 直前の語(_UNANN_NOT_EVENT_TIME)で外す
_UNANN_SUBJ = (
    ('time_end', r'終了(?:の)?(?:時刻|時間)'),
    ('time', r'(?:開催時間|開催時刻|開始・終了の時刻|開始・終了時刻|開始時刻|開始時間|販売の時間帯|時間帯|時刻|時間)'),
    ('venue', r'(?:会場|開催場所)'),
    ('admission', r'(?:入場料|入場の料金|料金|参加費)'),
)
_UNANN_FIELD = {'time_end': 'time', 'time': 'time', 'venue': 'venue', 'admission': 'admission'}
_UNANN_NOT_EVENT_TIME = ('終了', '配布', '受付', '受け付け', '抽選', '整理券', '入場', '出店', '営業', '集合', '搬入',
                         '設営', '撤収', 'ワークショップ', '体験', '講習', 'セリ', '競り', 'オークション', '先行')
_UNANN_TOPIC = r'(?=\s*(?:は|も|と|・|、|や|が|および|及び))'
_UNANN_EMPTY = ('', '調整中', '記録なし', '未定')


def description_claims_unannounced(e):
    """説明文が「未発表・告知待ち」と書く項目(time / venue / admission)に値が入っている。[(項目, 文)]

    「開催時間はこの会場の告知が出ていない」の「会場」は主題ではない(後ろが「の」)ので venue には数えない。
    「終了時刻は告知に無い」は終わりの無い time(「9:00〜」)とは両立するので、終わりのある time だけを数える。
    """
    out = []
    d = unicodedata.normalize('NFKC', e.get('description') or '')
    for sent in re.split(r'(?<=。)', d):
        for nm in _UNANN_NEG.finditer(sent):
            head = sent[:nm.start()][-60:]
            seen = set()
            for f, sp in _UNANN_SUBJ:
                if f in seen or _UNANN_FIELD[f] in seen:
                    continue
                for sm in re.finditer(sp + _UNANN_TOPIC, head):
                    if f == 'time' and head[:sm.start()].rstrip('の').endswith(_UNANN_NOT_EVENT_TIME):
                        continue
                    seen.add(f)
                    v = str(e.get(_UNANN_FIELD[f]) or '').strip()
                    if v in _UNANN_EMPTY:
                        break
                    if f == 'time_end' and not re.search(r'[〜~～\-－–]\s*\d', v):
                        break
                    item = (_UNANN_FIELD[f], sent.strip())
                    if item not in out:
                        out.append(item)
                    break
    return out


def _self_test_description_claims_unannounced():
    """description_claims_unannounced の自己テスト。audit.desc_claims_unannounced が毎回呼び、失敗を同じ検査の行に出す"""
    cases = [
        ('Jolie 新潟(10-14 の実例)', {'time': '9:00〜16:00', 'description': '観葉植物まで持ち込む。開始時刻は主催の告知待ち。'},
         ['time']),
        ('time が空なら一致', {'description': '開始時刻は主催の告知待ち。'}, []),
        ('「この会場の告知」の会場は主題でない', {'venue': '北条市民会館', 'description': '開催時間はこの会場の告知が出ていない。'}, []),
        ('会場と時間を並べた主題', {'venue': 'いばらきスカイパレット', 'time': '10:00〜15:00',
                                    'description': '会場と時間は主催の告知にまだ無い。'}, ['venue', 'time']),
        ('出店時間は回の時間ではない(PLANTS SHOW 桐生)', {'time': '10:00〜16:00',
                                                         'description': '出店場所・出店時間・駐車場等の詳細は追って告知してまいります。'}, []),
        ('配布時間は回の時間ではない', {'time': '9:45〜16:30', 'description': '整理券の配布時間は未定。'}, []),
        ('終了時刻だけが未発表で time に終わりが無い', {'time': '9:00〜', 'description': '終了時刻は告知に無い。'}, []),
        ('終了時刻が未発表なのに time に終わりがある', {'time': '9:00〜16:00', 'description': '終了時刻は告知に無い。'}, ['time']),
        ('入場料', {'admission': '入場無料', 'description': '入場料は未発表。'}, ['admission']),
        ('会場が調整中なら一致', {'venue': '調整中', 'description': '会場は未発表。'}, []),
        ('詳細は後日、だけでは項目を名乗らない', {'time': '10:00〜16:00', 'description': '詳細は追って案内される。'}, []),
    ]
    bad = []
    for label, e, want in cases:
        got = sorted(f for f, _ in description_claims_unannounced(e))
        if got != sorted(want):
            bad.append(f'{label}: 期待 {want} / 実際 {got}')
    return bad


# --- 仮置きの値と、終わった回に残った仮置き (2026-10-15) ---
# 「調整中」「未定」などは値ではなく「まだ決まっていない」の印。enrich_events.py(上書きしてよい値)と
# data-integrity-check.py(地域の照合から外す値)が同じ集合をそれぞれ写して持っていたので、ここを唯一の持ち主にした。
PLACEHOLDER_VALUES = frozenset({'', '調整中', '未定', 'TBD', 'TBA', '-', '−', '—', '?', '？', '不明', '未発表'})


def is_placeholder_value(v):
    """値が仮置き(未定・調整中など)か。None と空文字も仮置きに数える。"""
    if v is None:
        return True
    return isinstance(v, str) and v.strip() in PLACEHOLDER_VALUES


# 終わった回の頁にそのまま出る項目。time は日時の行、admission はスペック表と FAQ と準備リスト、
# access はスペック表に生の値で出る。venue / location は build-detail-pages._venue_placeholder が
# 終わった回を「記録なし」に落とすので数えない(listing-policy venueRecord.unknownVenue)。
PAST_PLACEHOLDER_FIELDS = ('time', 'admission', 'access')


def past_placeholder_values(events, today=None):
    """終了した回に仮置きの値が残っている項目。[(slug, 項目, 値)]

    「未定」は「これから決まる」の意味で、終わった回には当てはまらない(venueRecord.unknownVenue と同じ理屈)。
    2026-04 の取り込みで入った プランツジャンキー 12th(4/5)と 多肉もろもろ市場 2026春(4/15)が
    admission「未定」のまま半年残り、頁は「入場料 未定」「入場料は『未定』です。…主催者の公式案内をご確認ください」と
    出していた。値の無い項目と同じく、キーごと消す。空の値は blank_optional_fields が見るので数えない。
    """
    out = []
    for e in events:
        if is_cancelled(e) or event_phase(e, today) != 'past':
            continue
        for f in PAST_PLACEHOLDER_FIELDS:
            v = e.get(f)
            if isinstance(v, str) and v.strip() and is_placeholder_value(v):
                out.append((e.get('slug'), f, v))
    return out


def _self_test_past_placeholder_values():
    """past_placeholder_values の自己テスト。audit.past_placeholder_value が毎回呼び、失敗を同じ検査の行に出す"""
    today = '2026-10-15'
    cases = [
        ('終わった回の入場料「未定」(10-15 の実例)', {'slug': 'a', 'date': '2026-04-05', 'admission': '未定'}, [('a', 'admission')]),
        ('前後の空白があっても仮置き', {'slug': 'b', 'date': '2026-04-15', 'time': ' 調整中 '}, [('b', 'time')]),
        ('開催前の「未定」は今の告知どおり', {'slug': 'c', 'date': '2026-11-01', 'admission': '未定'}, []),
        ('開催中は終わっていない', {'slug': 'd', 'date': '2026-10-10', 'dateEnd': '2026-10-18', 'time': '未定'}, []),
        ('会期の最終日が昨日なら終わった回', {'slug': 'e', 'date': '2026-10-10', 'dateEnd': '2026-10-14', 'access': '不明'}, [('e', 'access')]),
        ('値の入った入場料は数えない', {'slug': 'f', 'date': '2026-04-05', 'admission': '入場無料'}, []),
        ('「未定」を含むだけの文は値', {'slug': 'g', 'date': '2026-04-05', 'admission': '前売りの有無は未定・当日500円'}, []),
        ('会場は「記録なし」表示に任せる', {'slug': 'h', 'date': '2026-04-05', 'venue': '調整中', 'location': '調整中'}, []),
        ('空文字は blank_optional_fields の担当', {'slug': 'i', 'date': '2026-04-05', 'time': ''}, []),
        ('中止の回は数えない', {'slug': 'j', 'date': '2026-04-05', 'eventStatus': 'cancelled', 'admission': '未定'}, []),
    ]
    bad = []
    for label, e, want in cases:
        got = [(s, f) for s, f, _ in past_placeholder_values([e], today)]
        if got != want:
            bad.append(f'{label}: 期待 {want} / 実際 {got}')
    if is_placeholder_value('入場無料') or not is_placeholder_value('未定') or not is_placeholder_value(None):
        bad.append('is_placeholder_value の判定が崩れている')
    return bad


# --- 説明文が書く会期の長さ・日と date〜dateEnd の食い違い (2026-10-10) ---
# 説明文は告知を読んで人が書くので「2日間」「3日間」「15日は…16日は…」が正しく残り、
# 日付欄だけが後から書き換えられると食い違う。実例はすべて check_date_updates.py が
# 開始日を頁の別の日付(記事の公開日・前の記事の日付)に書き換えたもので、
# 関門(会期物は開始日を動かさない・今の開催日が頁に残っていれば動かさない)を足す前の
# 書き込みが3件、開催日を過ぎても残っていた(三浦園芸 9/19→9/04、俺のプランツ・
# コレクション 9/19→9/14、BOTANICAL EVENING MARCHE 8/15→8/16)。
# 05-01〜10-10 の events.json 135日分に当てて、出たのはこの3件と、人が直した2件
# (東海オキボタ 07-30・プレミアム ロックガーデン フェスタ 09-18)だけ。誤検知0。
_SPAN_NUM = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}
# 「N日間」「N日限り」。「18日のみ」「24日だけ」は日付(その日だけ出る出店者)なので数えない
_DESC_SPAN_RE = re.compile(r'(?<![\d月/.])(\d{1,2}|[一二三四五六七八九十]{1,2})\s*日\s*(?:間|限り)')
# 同じ文の手前にあれば、その長さは今回の会期ではない(前回・例年・通常)
_DESC_SPAN_OTHER_EDITION = re.compile(
    r'(前回|前年|昨年|去年|例年|過去|これまで|通常は|普段は|いつもは|初回|第\s*1\s*回は)')
# 会期より短い長さが、会期の中の一部分を指す語(「期間中の土日2日間」「最後の2日間」)
_DESC_SPAN_SUBPERIOD = re.compile(
    r'(期間中|会期中|会期の|開催期間の|土日|週末|最終|最後|初日|前半|後半|祝日|連休中)')
# 会期の隣の日を名乗る「15日は」「16日も」。搬入・前日・チケット発売などの日は会期外で当然
_DESC_ADJ_DAY_RE = re.compile(r'(?<![\d月/.年])(\d{1,2})日(?:\s*\([^)]{1,4}\))?\s*(?:は|も)')
_DESC_ADJ_DAY_EXCUSE = re.compile(
    r'(予備日|延期|順延|前回|昨年|去年|翌年|来年|次回|チケット|受付|発売|販売開始|予約|申込|'
    r'申し込み|エントリー|募集|締切|抽選|休業|休み|定休|休館|準備|搬入|搬出|設営|撤収|前日|翌|'
    r'前夜|内覧|先行|プレ)')


def _span_num(tok):
    if tok.isdigit():
        return int(tok)
    if tok in _SPAN_NUM:
        return _SPAN_NUM[tok]
    if len(tok) == 2 and tok[0] == '十':
        return 10 + _SPAN_NUM.get(tok[1], 0)
    return None


def description_span_mismatches(events):
    """説明文の「N日間」・会期の隣の日が date〜dateEnd と食い違う回。[(slug, 説明)]

    - 「N日間」「N日限り」の N が会期の日数と違う。同じ主催の別の回と合わせて
      N日になるなら(会場ごとに分けた回の「2日間のうち春日店の回」)数えない。
    - 「15日は…」の15日が、会期の外で会期の隣(前後2日以内)にある。
    中止・延期の回は数えない(説明文が予定の会期を書くため)。
    """
    spans = {}
    by_org = {}
    for e in events:
        d0, d1 = event_span(e)
        try:
            a, b = date.fromisoformat(d0), date.fromisoformat(d1 or d0)
        except (TypeError, ValueError):
            continue
        spans[id(e)] = (a, b)
        key = (e.get('organizerIg') or e.get('organizer') or '').strip().lower()
        if key:
            by_org.setdefault(key, []).append(e)
    out = []
    for e in events:
        if id(e) not in spans or is_cancelled(e):
            continue
        a, b = spans[id(e)]
        n_days = (b - a).days + 1
        desc = unicodedata.normalize('NFKC', e.get('description') or '')
        if not desc:
            continue
        key = (e.get('organizerIg') or e.get('organizer') or '').strip().lower()
        for sent in re.split(r'(?<=。)', desc):
            for m in _DESC_SPAN_RE.finditer(sent):
                n = _span_num(m.group(1))
                if not n or n == n_days:
                    continue
                before = sent[:m.start()]
                if _DESC_SPAN_OTHER_EDITION.search(before):
                    continue
                if sent[m.end():m.end() + 3].startswith(('のうち', 'うち')):
                    continue
                if n < n_days and _DESC_SPAN_SUBPERIOD.search(sent[max(0, m.start() - 12):m.start()]):
                    continue
                days = {a + timedelta(i) for i in range(n_days)}
                for o in by_org.get(key, ()) if key else ():
                    if o is e or id(o) not in spans:
                        continue
                    oa, ob = spans[id(o)]
                    if abs((oa - a).days) <= n and abs((ob - b).days) <= n:
                        days |= {oa + timedelta(i) for i in range((ob - oa).days + 1)}
                if len(days) == n and (max(days) - min(days)).days + 1 == n:
                    continue        # 会場ごとに分けた回が揃って N日
                ctx = sent[max(0, m.start() - 16):m.end() + 8].strip()
                out.append((e.get('slug'), f'説明文「…{ctx}…」は{n}日 / 会期 {a}〜{b} は{n_days}日'))
        edge = {a - timedelta(1), a - timedelta(2), b + timedelta(1), b + timedelta(2)}
        inside = {(a + timedelta(i)).day for i in range(n_days)}
        for m in _DESC_ADJ_DAY_RE.finditer(desc):
            dd = int(m.group(1))
            if dd in inside or not any(x.day == dd for x in edge):
                continue
            near = desc[max(0, m.start() - 20):m.end() + 20]
            if _DESC_ADJ_DAY_EXCUSE.search(near):
                continue
            out.append((e.get('slug'), f'説明文「…{near.strip()}…」の{dd}日が会期 {a}〜{b} の外(隣の日)'))
    return out


# --- 説明文が会場を別の県の施設として書いている (2026-10-11) ---
# 第28回 花宇宙ドリームガーデン(兵庫県川西市の花宇宙・10/9〜11)の説明文が
# 「香川県三豊市の花宇宙が開く展示即売会」になっていた。09-22 に説明文を書き足したときに入り、
# 開催の最終日まで本番に出ていた。主催の告知は「場所:兵庫県川西市絹延町3-10」で、
# location / prefecture は正しかった。日付・時刻・会期の長さの検査は所在地を見ないので素通りした。
# 説明文が他県の生産者・出店者の拠点を書くのは普通(「大分市の多肉植物の生産者 Lier.succulent」)なので、
# 県名が出ること自体は数えない。**会場名そのものに付いた所在地**(「◯◯県◯◯市の<会場名>」
# 「<会場名>（◯◯市…）」)だけを見る。市の県は events.json の住所(location / mapQuery / venue / access
# の「◯◯県◯◯市」)から引き、2つ以上の県にある市名と区は使わない(府中市・北区・中央区)。
# 04-07〜10-11 の events.json 157日分に当てて、出たのはこの1件だけ(誤検知0)。
_PLACE_PREF_ALT = '|'.join(sorted(PREF_TO_REGION, key=len, reverse=True))
_PLACE_ADDR_CITY_RE = re.compile(
    r'(' + _PLACE_PREF_ALT + r')(?:都|道|府|県)\s*([一-龠ぁ-んァ-ヶヵ]{1,6}?(?:市|郡))')
_PLACE_QUAL_BEFORE_RE = re.compile(
    r'(?<![一-龠])(?:(' + _PLACE_PREF_ALT + r')(?:都|道|府|県)?)?'
    r'([一-龠ぁ-んァ-ヶヵ]{1,6}?(?:市|町|村))?\s*の\s*$')
_PLACE_QUAL_AFTER_RE = re.compile(
    r'^\s*[(（]\s*(?:(' + _PLACE_PREF_ALT + r')(?:都|道|府|県)?)?([一-龠ぁ-んァ-ヶヵ]{1,6}?(?:市|町|村))?')
# 同じ文の手前にあれば、その所在地は今回の会場ではない(前回・別の会場の話)
_PLACE_OTHER_EDITION = re.compile(
    r'(前回|前年|昨年|去年|例年|過去|これまで|初回|第\s*1\s*回は|に続|移転前|旧店舗)')


def _pref_of_city_map(events):
    """events.json の住所に出る「◯◯県◯◯市」から {市: 県}。2つ以上の県に出る市は入れない"""
    seen = {}
    for e in events:
        for f in ('location', 'mapQuery', 'venue', 'access'):
            for p, c in _PLACE_ADDR_CITY_RE.findall(unicodedata.normalize('NFKC', e.get(f) or '')):
                seen.setdefault(c, set()).add(p)
    return {c: next(iter(ps)) for c, ps in seen.items() if len(ps) == 1}



# --- 曜日付きの日付が暦と合っているか ---
# 説明文や time の「11/8(土)」「2026年11月8日(土)」「22日(日)」は、日付か曜日の片方が誤り。
# 年の無い「月/日」は開催日に最も近い年で読み、月の無い「日」は会期の中の日として読む(会期に無ければ数えない)。
_WEEKDAY_JA = '月火水木金土日'
_WEEKDAY_DATE_RE = re.compile(
    r'(?:(?P<y>\d{4})\s*[年/.]\s*)?(?:(?P<m>\d{1,2})\s*[月/.]\s*)?(?<![\d/.])'
    r'(?P<d>\d{1,2})\s*日?\s*[（(]\s*(?P<w>[月火水木金土日])')


def event_weekday_mismatches(events, fields=('description', 'time')):
    """[(slug, 説明)] 曜日付きの日付のうち、暦の曜日と食い違うもの。"""
    out = []
    for e in events:
        try:
            d0 = date.fromisoformat(e['date'])
            d1 = date.fromisoformat(e.get('dateEnd') or e['date'])
        except (KeyError, ValueError, TypeError):
            continue
        span = [d0 + timedelta(days=i) for i in range(max((d1 - d0).days, 0) + 1)]
        for f in fields:
            for m in _WEEKDAY_DATE_RE.finditer(e.get(f) or ''):
                d = int(m.group('d'))
                if m.group('m'):
                    years = [int(m.group('y'))] if m.group('y') else [d0.year - 1, d0.year, d0.year + 1]
                    cands = []
                    for y in years:
                        try:
                            cands.append(date(y, int(m.group('m')), d))
                        except ValueError:
                            pass
                    if not cands:
                        continue
                    day = min(cands, key=lambda x: abs((x - d0).days))
                else:
                    hit = [x for x in span if x.day == d]
                    if len(hit) != 1:
                        continue
                    day = hit[0]
                wd = _WEEKDAY_JA[day.weekday()]
                if wd != m.group('w'):
                    out.append((e.get('slug'), f'{f} 「{m.group(0)}」は {day.isoformat()}({wd})'))
    return out

def description_venue_place_mismatches(events):
    """説明文が会場名に付けた所在地が、その回の prefecture と別の県。[(slug, 説明)]

    「香川県三豊市の花宇宙」「とっとり花回廊（島根県…）」のように、会場名の直前の「◯◯県◯◯市の」と
    直後の括弧書きだけを見る。中止・延期の回と、県が決まっていない回は数えない。
    """
    city_pref = _pref_of_city_map(events)
    out = []
    for e in events:
        if is_cancelled(e):
            continue
        pref = (e.get('prefecture') or '').strip()
        if pref not in PREF_TO_REGION:
            pref = pref[:-1] if pref[-1:] in ('都', '道', '府', '県') else pref
        if pref not in PREF_TO_REGION:
            continue
        desc = unicodedata.normalize('NFKC', e.get('description') or '')
        if not desc:
            continue
        names = set()
        for v in (e.get('venue'), e.get('location')):
            n = unicodedata.normalize('NFKC', venue_display(v or '')).strip()
            if len(n) >= 2 and not is_vague_venue(n):
                names.add(n)
        hits = set()
        for n in sorted(names, key=len, reverse=True):
            start = 0
            while True:
                i = desc.find(n, start)
                if i < 0:
                    break
                start = i + 1
                head = desc[desc.rfind('。', 0, i) + 1:i]
                if _PLACE_OTHER_EDITION.search(head):
                    continue
                for m in (_PLACE_QUAL_BEFORE_RE.search(desc[max(0, i - 16):i]),
                          _PLACE_QUAL_AFTER_RE.match(desc[i + len(n):i + len(n) + 16])):
                    if not m or not (m.group(1) or m.group(2)):
                        continue
                    named = m.group(1) or city_pref.get(m.group(2) or '')
                    if not named or named == pref:
                        continue
                    ctx = desc[max(0, i - 16):i + len(n) + 8].strip()
                    hits.add(f'説明文「…{ctx}…」は会場「{n}」を{named}の施設として書いている / prefecture={pref}')
        out.extend((e.get('slug'), h) for h in sorted(hits))
    return out



# --- 出典ドメインと画像URLの受け入れ (単一情報源) ---------------------------
# アグリゲータの一覧は listing-policy.json の blockedUrlDomains が正。
#
# 2026-09-10 まで、**同じ一覧が6スクリプトに写してあり**、判定関数も
# is_aggregator / is_aggregator_url / _url_contains_aggregator の3通りに
# 割れていた。しかも写しの側だけが agavemaniacs.com を持ち、
# listing-policy.json には入っていなかった。
# 「単一情報源」と名乗りながら、**実際にそれを読むコードが1つも無かった。**
# 画像の受け入れ判定も backfill と enrich に別々にあり、片方だけに
# http:// を弾く行があって 2026-09-08 に事故を出している。ここに寄せる。

# 見送り記録(rejected-events.json の items)の会期 (2026-10-02)。
# 見送りは eventDate を1日しか持たないが、name は「名称 (2026-10-03〜04 会場…)」の
# 形で会期を書く約束になっている。ig-organizer-watch の「見送り済みは既知」は
# eventDate の1日だけを引いていたため、2日開催の回を見送っても2日目の日付が
# 毎日「当サイトに無い先の日付」として出続けた。会期は name から読む。
_REJ_RANGE_RE = re.compile(
    r'[(（](\d{4})-(\d{2})-(\d{2})(?:\s*[〜~]\s*(?:(\d{4})-)?(?:(\d{2})-)?(\d{2}))?')


def rejected_name_range(item):
    """見送り記録の name に書かれた会期 (開始, 終了) を ISO 文字列で返す。読めなければ None。"""
    m = _REJ_RANGE_RE.search((item or {}).get('name') or '')
    if not m:
        return None
    y, mo, d, ey, emo, ed = m.groups()
    try:
        a = date(int(y), int(mo), int(d))
        b = a
        if ed:
            b = date(int(ey or y), int(emo or mo), int(ed))
            if b < a and not ey:
                b = date(b.year + 1, b.month, b.day)
    except ValueError:
        return None
    return a.isoformat(), b.isoformat()


def rejected_days(item, cap_days=62):
    """見送り記録がかかる日付(ISO)の一覧。name の会期を優先し、無ければ eventDate の1日。"""
    rng = rejected_name_range(item)
    ed = (item or {}).get('eventDate')
    if rng and (not ed or ed == rng[0]):
        a = date.fromisoformat(rng[0])
        b = date.fromisoformat(rng[1])
        n = min((b - a).days, cap_days)
        return [(a + timedelta(days=i)).isoformat() for i in range(max(n, 0) + 1)]
    return [ed] if ed else []


def str_list(value):
    """配列のはずの値を文字列の配列にして返す(2026-11-09)。

    手で書く JSON の配列の項目に文字列が入ると、for が1文字ずつ回る。例外は出ない。
    pending-judgments.json の facts が文字列で積まれ、日次メールの判断の根拠が
    「・t ・a ・s ・k …」と1文字1行で届いた。文字列は1つの要素として扱い、None は空にする。
    型の崩れそのものは audit.json_field_shape が出す。
    """
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v is not None]
    return [str(value)]


def _series_text(s):
    return re.sub(r'[^0-9a-z\u3040-\u30ff\u3400-\u9fff]', '', unicodedata.normalize('NFKC', s or '').lower())


def series_rejected(text, rec):
    """seriesWide の見送り(同じ型で回を重ねるシリーズを1件で見送る記録)が、この文に当たるか。

    日付で絞らない記録なので、語の一部では当てない。名前(末尾の括弧は注記なので除く)か別名が、そのまま出るときだけ当てる。
    語で当てると「多肉植物の販売日」の記録が、多肉植物と書いた見出しを全部落とす。
    名前だけでは広いときは、別名を「店の名 + 型」と書く。+ の両側が出るときだけ当たる"""
    t = _series_text(text)
    for nm in [re.sub(r'\s*[（(][^（）()]*[）)]\s*$', '', str(rec.get('name') or ''))] + str_list(rec.get('aliases')):
        parts = [_series_text(x) for x in re.split(r'\s+[+＋]\s+', nm)]
        if sum(map(len, parts)) >= 4 and all(x and x in t for x in parts):
            return True
    return False


def _self_test_series_rejected():
    """audit.series_rejection_broad が毎回呼ぶ。返り値は失敗の一覧"""
    mon = {'name': 'はっぺの多肉 多肉植物の販売日 (毎月第1日曜・自宅の販売場)'}
    swap = {'name': '群馬第4交換会 2026年9月場所 (2026-09-27 JA前橋市荒砥支所・群馬県前橋市)', 'aliases': ['群馬第4交換会']}
    shop = {'name': 'vandaka plants KYOTO 不定期営業日 (京都店)', 'aliases': ['vandaka + 営業日']}
    cases = (
        ('サボテン・多肉植物ビッグバザール', mon, False),
        ('はっぺの多肉「多肉植物の販売日」2月', mon, True),
        ('群馬第4交換会（2027年1月）', swap, True),
        ('JA前橋市荒砥支所で多肉植物の販売会', swap, False),
        ('vandaka plants KYOTO 12月の営業日', shop, True),
        ('ばんだか植物動物園 vandaka plants KYOTO', shop, False),
        ('KYOTO MIDORI NO MARCHE', shop, False),
    )
    return [f'{t}: 当たる={not want}(期待 {want})' for t, r, want in cases if series_rejected(t, r) != want]


def seen_before_mail(since, requested_at, today):
    """日次メールの項目を、朝のタスクが見る機会があったか。since は初めて監査に出た時刻、requested_at は合図の時刻。

    合図は最後のタスクが直し終えてから押す。その後に初めて出た項目(最後の push で増えたものなど)は誰も見ておらず、
    「直せずに残っている」ではない。翌朝のタスクが直し、残れば次のメールに出る。
    今日の合図が無い日(PC が止まり、保険の schedule が送る)は、全部載せる"""
    try:
        req = datetime.fromisoformat(requested_at)
        return req.strftime('%Y-%m-%d') != today or not since or datetime.fromisoformat(since) < req
    except (TypeError, ValueError):
        return True


def _self_test_seen_before_mail():
    """audit.mail_leftover_rule が毎回呼ぶ。返り値は失敗の一覧"""
    sig, day = '2027-01-01T06:53:58+09:00', '2027-01-01'
    cases = (
        ('合図の2分後に初めて出た', '2027-01-01T06:56:10+09:00', sig, day, False),
        ('朝の巡回の監査に出ていて残った', '2027-01-01T06:42:00+09:00', sig, day, True),
        ('前日から出ている', '2026-12-31T06:56:00+09:00', sig, day, True),
        ('今日の合図が無い', '2027-01-02T11:20:00+09:00', sig, '2027-01-02', True),
        ('合図のファイルが読めない', '2027-01-01T06:56:10+09:00', '', day, True),
        ('出た時刻の記録が無い', None, sig, day, True),
    )
    return [f'{label}: 載せる={not want}(期待 {want})' for label, since, req, today, want in cases
            if seen_before_mail(since, req, today) != want]


def judgment_fields(item):
    """pending-judgments.json の1項目から、日次メールに出す (見出し, 日付, 本文の行, 判断が要る理由) を返す。

    キューを書く側(各タスク)は question / facts / addedOn を書き、
    メール(build-health-mail.py)は title / date / detail だけを読んでいた。
    そのため**判断を求める行が「■ （）」になり、問いも根拠も届いていなかった**
    (2026-10-01 発見。09-30 の作り直しより前の版も同じキーを読んでいた)。
    読む側と書く側で別々にキー名を持つと食い違うので、ここに寄せる。
    audit.pending_judgment_policy も同じ関数で見出しの有無を見る。
    whyHuman(なぜ人の判断が要るか)は判断の材料なのに、メールが読んでいなかった(2026-11-09)。
    """
    item = item or {}
    head = str(item.get('title') or item.get('question') or '').strip()
    date = str(item.get('date') or item.get('eventDate') or '').strip()
    if not date and item.get('addedOn'):
        date = f"{item['addedOn']} に積んだ"
    body = []
    if str(item.get('detail') or '').strip():
        body.append(str(item['detail']).strip())
    for f in str_list(item.get('facts')):
        if f.strip():
            body.append(f'・{f.strip()}')
    why = str(item.get('whyHuman') or '').strip()
    return head, date, body, why


def _self_test_judgment_fields():
    """judgment_fields の自己テスト(2026-11-09)。audit.pending_judgment_policy が毎回呼ぶ。返り値は失敗の一覧"""
    bad = []
    got = judgment_fields({'question': 'q', 'facts': '未実施が22回。理由は時間配分'})[2]
    if got != ['・未実施が22回。理由は時間配分']:
        bad.append(('facts が文字列でも1文字ずつにせず1行で返す', got))
    got = judgment_fields({'question': 'q', 'facts': ['a', '', 'b'], 'whyHuman': 'w'})
    if got[2] != ['・a', '・b'] or got[3] != 'w':
        bad.append(('facts の配列は1要素1行、whyHuman は理由として返す', got))
    return bad


def listing_policy():
    """listing-policy.json。壊れていたら黙って通さず落とす。

    出典の判定が空で通ると、アグリゲータのURLが素通りする。
    **黙って0件になるのが最悪**なので、ここは握りつぶさない。
    """
    global _LISTING_POLICY
    if _LISTING_POLICY is None:
        p = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), 'listing-policy.json')
        with open(p, encoding='utf-8') as f:
            _LISTING_POLICY = json.load(f)
    return _LISTING_POLICY


def optout_organizers():
    """掲載の取り下げを求めた主催(listing-policy.organizerOptOut.organizers)。[{ig, names, since, request}]"""
    return (listing_policy().get('organizerOptOut') or {}).get('organizers') or []


def is_optout_event(ev):
    """取り下げを求めた主催の回か(2026-11-30)。主催の IG が名簿にあるか、主催名・回の名前・会場に
    名簿の呼び名が入っていれば当てる。新しい回を止める sanity-check-new-events、載ってしまった回を
    出す監査 optout_organizer_listed、更新のお知らせから名前を外す track-updates が同じ判定を使う"""
    orgs = optout_organizers()
    igs = {str(o.get('ig') or '').strip().lower() for o in orgs} - {''}
    if str(ev.get('organizerIg') or '').strip().lstrip('@').lower() in igs:
        return True
    # 会場も見る。主催の店・ハウスを借りて別の主催が開く回(「◯◯ハウスオープン」)も、主催の場所の回
    text = name_key_text(' '.join(str(ev.get(k) or '') for k in ('organizer', 'name', 'venue', 'location')))
    return any(k and k in text for k in (name_key_text(n) for o in orgs for n in (o.get('names') or [])))


_LISTING_POLICY = None

AGGREGATOR_DOMAINS = tuple(
    listing_policy().get('blockedUrlDomains', {}).get('domains') or ())
if not AGGREGATOR_DOMAINS:
    raise RuntimeError(
        'listing-policy.json の blockedUrlDomains.domains が空。'
        'アグリゲータ判定が効かなくなるので落とす')

# イベントとは無関係だが og:image に出てくる先。画像だけで弾く。
UNRELATED_IMAGE_DOMAINS = ('jleague.jp', 'static.cdninstagram.com', 'mercari')

# ファイル名で見る共通アセット。GENERIC_IMAGE_RE はパスで見るので両方要る。
# backfill 側だけが sitelogo / noimage / placeholder / cropped- を持っていて、
# enrich 側はそれらを通していた(2026-09-10 に統合。広いほうを採る)。
GENERIC_IMAGE_NAME_RE = re.compile(
    r'/(ogp|ogimage|og_image|og-image|default|logo|sitelogo|share|thumb|main'
    r'|noimage|placeholder)\.(png|jpg|jpeg|webp|gif)(\?|$)'
    r'|/cropped-',  # WordPressサイトアイコン(favicon)へのフォールバック
    re.I)


def is_aggregator_url(url):
    """ホストでもパスでもアグリゲータ名を含んだら True。

    ホストだけを見ると、CDN 経由でパスに入る形を取りこぼす。
    """
    return bool(url) and any(a in url.lower() for a in AGGREGATOR_DOMAINS)


# 人が見て外した imageUrl (2026-09-29)。scripts/image-rejected.json が正。
# 外しただけだと、enrich は「imageUrl が空」の回に同じ検索結果の og:image を
# 翌週また書く。外した事実を書き込む側の関門(is_quality_image_url)に持たせる。
_REJECTED_IMAGES = None


def rejected_images():
    """{slug: [{imageUrl, reason, on}]}。ファイルが無ければ空。"""
    global _REJECTED_IMAGES
    if _REJECTED_IMAGES is None:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         'image-rejected.json')
        try:
            with open(p, encoding='utf-8') as f:
                _REJECTED_IMAGES = json.load(f).get('items') or {}
        except FileNotFoundError:
            _REJECTED_IMAGES = {}
    return _REJECTED_IMAGES


def rejected_image_urls():
    return {r.get('imageUrl') for rs in rejected_images().values() for r in rs
            if r.get('imageUrl')}


def is_quality_image_url(img_url):
    """imageUrl として受け入れてよいか。書き込む側は必ずここを通す。"""
    if not img_url:
        return False
    if img_url in rejected_image_urls():
        return False
    # 混在コンテンツ防止。サイトは https なので http の画像は落とされるか警告になる
    if img_url.startswith('http://'):
        return False
    if is_aggregator_url(img_url):
        return False
    if GENERIC_IMAGE_NAME_RE.search(img_url):
        return False
    if is_generic_image_url(img_url):
        return False
    u = img_url.lower()
    return not any(d in u for d in UNRELATED_IMAGE_DOMAINS)


# --- 一覧カード (単一情報源) -------------------------------------------------
# トップ(index.html)・行きたい・ランディング全ページで同じ .event-card を使う。
# 以前はランディング106枚だけ landing-card という別実装で、画像・ステータス
# バッジ・行きたいボタンが無く、status-auto.js も効かなかった。生成もCSSも
# 別だったため片方を直しても他方に効かない状態だった(2026-08-20に統合)。
# 会場は is_vague_venue を通す。通さないと「東京 / 東京」「東京 / 調整中」が出る。

HEART_PATH = ('M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 '
              '7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z')
# カードの「行きたい」のハートは、フッターに1回だけ置いた symbol を参照する(2026-11-09)。
# 1枚に2〜3個の同じ path を埋めていて、トップの 484KB のうち 115KB、タグやアーカイブの頁では
# 240KB 前後がこの繰り返しだった。fill / stroke は外側の svg に当たる CSS がそのまま継承されるので、
# 見た目は変わらない。symbol は site_footer() にある(フッターの無い頁では描かれない)
HEART_SVG = '<svg viewBox="0 0 24 24"><use href="#i-heart"/></svg>'
HEART_SPRITE = (f'<svg class="svg-sprite" width="0" height="0" aria-hidden="true" '
                f'style="position:absolute;overflow:hidden"><symbol id="i-heart" viewBox="0 0 24 24">'
                f'<path d="{HEART_PATH}"/></symbol></svg>')
_INLINE_HEART_RE = re.compile(
    r'<svg viewBox="0 0 24 24">\s*<path d="' + re.escape(HEART_PATH) + r'"\s*(?:/>|>\s*</path>)\s*</svg>')


def use_heart_sprite(html):
    """埋め込みのハートを symbol の参照に置き換える(手書きのカードが残る index.html 用)。冪等"""
    return _INLINE_HEART_RE.sub(HEART_SVG, html)


_OG_IMAGE_KEYS = ('og:image:secure_url', 'og:image:url', 'og:image',
                  'twitter:image')


def extract_og_image(html, base_url=None):
    """ページのHTMLから代表画像のURLを取る。優先順は _OG_IMAGE_KEYS。

    backfill-images.py が BeautifulSoup 版、fetch-event-images.py が
    正規表現版を別々に持っていて、拾う対象が違った(2026-09-10 に統合)。
    正規表現版は og:image しか見ず、secure_url / twitter:image を落とす。
    **同じ「代表画像を取る」という規則が、取る対象の違う2実装だった。**

    sitelib は bs4 に依存させない(全ジェネレータが import するため)ので、
    属性の順序を問わない正規表現で書く。base_url を渡すと相対URLを解決する。
    """
    if not html:
        return None
    for key in _OG_IMAGE_KEYS:
        pat = re.compile(
            r'<meta\b(?=[^>]*\b(?:property|name)\s*=\s*["\']'
            + re.escape(key) + r'["\'])'
            r'[^>]*\bcontent\s*=\s*["\']([^"\']+)["\']',
            re.I)
        for m in pat.finditer(html):
            # &amp; を戻す。戻さないと ?a=1&amp;b=2 のURLをそのまま取りに行く
            import html as _htmllib
            u = _htmllib.unescape(m.group(1).strip())
            if not u:
                continue          # 空の og:image で打ち切らない。次を見る
            if base_url:
                from urllib.parse import urljoin
                return urljoin(base_url, u)
            return u if u.startswith('http') else ''
    return None


_SITE_DEFAULT_OG = {}


def site_default_og_image(page_url, fetch=None):
    """page_url のサイトのトップ頁(scheme://host/)が出す og:image。取れなければ None。

    ホストごとに1回だけ取りに行く(同じ巡回の中で同じサイトの回が並んでも1回)。
    fetch は (url) -> html。既定は fetch_text。自己テストは偽の fetch を渡す。
    """
    from urllib.parse import urlsplit
    sp = urlsplit(page_url or '')
    if not sp.scheme or not sp.netloc:
        return None
    root = f'{sp.scheme}://{sp.netloc}/'
    if root not in _SITE_DEFAULT_OG:
        try:
            html = (fetch or fetch_text)(root)
        except Exception:
            html = None
        _SITE_DEFAULT_OG[root] = extract_og_image(html, root) if html else None
    return _SITE_DEFAULT_OG[root]


def og_image_is_site_default(page_url, img, fetch=None):
    """個別頁の og:image が、サイトのトップ頁と同じ既定画像か(2026-10-12)。

    樹祭の2027年の2回は出典が jusai.link/news(SPA。サーバが返すのは全頁共通の枠)で、
    enrich がその og:image(サイト共通の既定画像)を imageUrl に入れた。出典と同じホストなので
    _same_host_as_event も、画像の規則(is_quality_image_url)も通る。**同じ画像を全頁が出している**
    ことはトップ頁と比べないと分からない。
    トップ頁そのものを出典にしている回は判定しない。1回きりの催しの公式サイトは
    トップの画像がその回のチラシで、比べると自分自身と一致して必ず捨てることになる。
    """
    from urllib.parse import urlsplit
    if not img or not page_url:
        return False
    sp = urlsplit(page_url)
    if (sp.path or '/') in ('/', '/index.html', '/index.php') and not sp.query:
        return False
    d = site_default_og_image(page_url, fetch)
    if not d:
        return False
    strip = lambda u: urlsplit(u)._replace(query='', fragment='').geturl()
    return img == d or strip(img) == strip(d)


def _self_test_site_default_og():
    """偽の fetch で当てる。ネットワークは張らない。"""
    pages = {'https://ex.example/': '<meta property="og:image" content="https://cdn.example/site.jpg?v=1">',
             'https://one.example/': '<meta property="og:image" content="https://one.example/flyer.jpg">'}
    f = lambda u: pages.get(u)
    _SITE_DEFAULT_OG.clear()
    cases = [
        (('https://ex.example/news', 'https://cdn.example/site.jpg?v=1'), True),    # 一覧頁が既定画像
        (('https://ex.example/news', 'https://cdn.example/site.jpg?v=2'), True),    # 版数の付け替えだけ
        (('https://ex.example/event/1', 'https://cdn.example/ev1.jpg'), False),     # 個別頁が自分の画像
        (('https://one.example/', 'https://one.example/flyer.jpg'), False),         # トップ頁が出典
        (('https://nosite.example/a', 'https://nosite.example/a.jpg'), False),      # トップが取れない
    ]
    bad = [args for args, want in cases if og_image_is_site_default(*args, fetch=f) != want]
    _SITE_DEFAULT_OG.clear()
    return bad


def page_text_blob(html):
    """頁の散文。本文 + title/og:title/og:description/description。

    出典が「その回の頁か」を見るための素材。check-cancelled.py が
    strip_html + meta_texts で持っていたものを sitelib に寄せた
    (2026-09-10)。enrich_events.py が **同じ判定を持たないまま** url を
    書いていたため、別の回の記事(4月開催)と無関係のサイトを掴んだ
    2件が本番に出た。書く側と見張る側で規則が違うと、
    書いた直後に監査が鳴るだけで、事故は止まらない。
    """
    h = re.sub(r'(?is)<(script|style|noscript)\b.*?</\1>', ' ', html or '')
    h = re.sub(r'(?s)<!--.*?-->', ' ', h)
    body = re.sub(r'<[^>]+>', ' ', h)
    parts = [body]
    t = re.search(r'(?is)<title[^>]*>(.*?)</title>', html or '')
    if t:
        parts.append(re.sub(r'<[^>]+>', ' ', t.group(1)))
    for prop in ('og:title', 'og:description', 'description'):
        for m in re.finditer(
                r'(?i)<meta[^>]+(?:property|name)=["\']' + re.escape(prop)
                + r'["\'][^>]+content=["\']([^"\']*)', html or ''):
            parts.append(m.group(1))
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', ' '.join(parts))).strip()


# 頁が「更新日」「投稿日」として名乗っている日付。**肩書のほうを見る。**
# 本文中のどこに日付が在るかでは、更新日と開催日を区別できない(2026-09-12)。
# 2026-09-13 に check-cancelled.py から sitelib へ移した。見張る側だけが
# 持っていたため、**書く側(check_date_updates.py)が同じ日付を開始日として
# 書き戻し、前日の手修正を CI が巻き戻した。**
_META_DATE_RE = re.compile(
    r'(?:最終更新|更新日|投稿日|公開日|掲載日|登録日)[^0-9]{0,8}'
    r'(?:\d{4}[./年-][^0-9]{0,2})?(\d{1,2})\s*[月./-]\s*(\d{1,2})')


# 頁が「開催期間」「会期」などの肩書を付けて名乗った開始日。
# 肩書の無い裸の日付より**強い**。投稿日が肩書無しで題のそばに出る作りだと、
# 名前との近さで並べる extract_dates はそちらを先頭にしてしまう。
# 2026-09-23、プレミアム ロックガーデン フェスタ2026 の公式頁は題の直後に
# 「2026年9月9日 / 2026年9月16日」(投稿日と更新日、肩書なし)を出し、
# 本文の「開催期間：2026年9月19日（土）～ 9月27日（日）」より近かったため、
# CI が開始日を 09-19 から 09-09 へ書き換えていた。meta_dates は肩書を見るので
# この頁では効かない。肩書のある側を拾って、あればそちらだけを候補にする。
_PERIOD_LABEL_RE = re.compile(
    r'(?:開催期間|開催日時|開催日程|開催日|会期|日程|日時)[^0-9]{0,4}'
    r'(?:(\d{4})\s*年[^0-9]{0,2})?(\d{1,2})\s*[月/.]\s*(\d{1,2})')


def stated_period_dates(html):
    """肩書付きで名乗られた開始日の (月, 日) の集合。空なら肩書が無い頁。"""
    blob = page_text_blob(html)
    return {(int(m), int(d)) for _y, m, d in _PERIOD_LABEL_RE.findall(blob)
            if 1 <= int(m) <= 12 and 1 <= int(d) <= 31}


def meta_dates(html):
    """(月, 日) の集合。更新日・投稿日として書かれているものだけ。"""
    blob = page_text_blob(html)
    return {(int(m), int(d)) for m, d in _META_DATE_RE.findall(blob)
            if 1 <= int(m) <= 12 and 1 <= int(d) <= 31}


def page_dates(html):
    """(散文で名乗った日付の数, 全書式で拾った (月,日) の集合)

    **判定は非対称にする。** 「日付を名乗っている頁か」は「◯月◯日」だけで
    見る(スラッシュ形は画像パス /2026/09/ やページ送りにも出るので
    名乗りの根拠にならない)。「この回の日付が出ているか」は全書式で見る。
    鳴りにくく・消えやすい側に倒れる。実測(2026-09-08・巡回23件)で
    非対称なら誤検知0、両方を狭い側で見ると 2026.10.10 表記の回が、
    両方を広い側で見ると公式トップ頁が誤検知になった。
    """
    blob = page_text_blob(html)
    return len(find_month_days(blob, kanji_only=True)), find_month_days(blob)


def page_matches_event(html, event):
    """出典の頁にその回の開催日が出てくるか。(datesNamed, eventDateSeen)

    eventDateSeen が None は「会期が分からないので判定しない」。
    **名乗り数での足切りはここでやらない。** 呼ぶ側の判断
    (page_is_wrong_edition / 監査)に残す。check-cancelled.py が
    cancel-watch.json に書く値と同じ意味にしておく。
    """
    named, found = page_dates(html)
    span = event_month_days(event) if event is not None else set()
    return named, (bool(span & found) if span else None)


def page_is_wrong_edition(html, event):
    """**url や imageUrl を書く前に呼ぶ。** 別の回・無関係の頁なら True。

    頁が散文で日付を1つも名乗っていない(告知が画像だけ)回は判定しない。
    鳴りにくく・消えやすい側に倒す。監査 source_page_wrong_edition と同じ条件。
    """
    named, seen = page_matches_event(html, event)
    return named >= 1 and seen is False


def page_prefectures(html):
    """頁の散文が名乗っている都道府県の集合。接尾辞の有無は問わない。"""
    blob = page_text_blob(html)
    return {p for p in PREF_TO_REGION if p in blob}


def page_is_wrong_place(html, event):
    """**頁から admission / access / time / venue を採る前に呼ぶ。** 別の土地の頁なら True。

    頁が都道府県を1つも名乗っていない回は判定しない(False)。
    page_is_wrong_edition と同じ形で、鳴りにくい側に倒す。

    日付の検査だけでは足りない。名前が一般的な回は、**日付を散文で
    名乗っていない別サイト**を掴むと page_is_wrong_edition が
    datesNamed=0 で判定を降り、素通りする。2026-09-12、徳島の
    「Plants marché」に andplants.jp(東京・中目黒のマルシェ)の
    入場料 3,300円 と「東京メトロ 中目黒駅隣接」が入った。
    検索の再試行が `<名称> 公式` まで文脈を捨てるので、
    一般名の回では土地だけが唯一の手掛かりになる。
    """
    pref = (event or {}).get('prefecture') or ''
    pref = pref.rstrip('都道府県') if pref not in PREF_TO_REGION else pref
    if not pref or pref not in PREF_TO_REGION:
        return False
    named = page_prefectures(html)
    return bool(named) and pref not in named


# --- 検索結果に出る題名・説明・robots (2026-12-30) ---
# 28日の検索語句を頁の種類ごとに見て決めた。地域・県の頁に来る語句は「植物イベント 2026 関東」
# 「大阪 植物 イベント」「多肉植物イベント 兵庫」で、地域・県・年・植物イベントの4つが要る。
# 県の頁の見出しは「大阪のイベント」、地域の頁の題名は年が明けるまで「(2026年)」で、
# 来年の回を探す「植物イベント 2027 関東」に応えていなかった。

def robots_content(noindex=False):
    """robots の値の単一情報源。index する頁は大きい画像の表示を許す。

    Google の Discover は max-image-preview:large の無い頁を小さいサムネイルでしか出さない。
    """
    return 'noindex,follow' if noindex else 'index,follow,max-image-preview:large'


def robots_meta(noindex=False):
    return f'<meta name="robots" content="{robots_content(noindex)}">'


def year_label(evs, today=None):
    """題名に出す年。今年と、開催予定がある年まで。'2026-2027'、年が明けて来年の回が無ければ '2027'。

    予定が1件も無い頁は、最後に開かれた年から今年まで。そうしないと年が明けた日に、去年の回しか
    載っていない頁(2027-01-01 の時点で141頁)が「2027」だけを名乗る。
    """
    t = today or today_jst()
    ys = {(e.get('date') or t)[:4] for e in evs if is_upcoming(e, t)}
    if not ys:
        ys = {max((event_span(e)[1][:4] for e in evs if e.get('date') and not is_cancelled(e)), default=t[:4])}
    else:
        ys = {y for y in ys if y >= t[:4]}
    ys = sorted(ys | {t[:4]})
    return ys[0] if len(ys) == 1 else f'{ys[0]}-{ys[-1]}'


# --- 季節の一覧 /season/ (2026-12-30) ---
# 毎年同じ時期に探される言葉を、年をまたいで同じ URL の頁で受ける。きっかけは福袋。「アガベ 福袋 2027」
# 「塊根植物 福袋」など16の語句で90日に77回表示され8回クリックされていたのに、出ていたのは福袋を扱う
# 回の頁が1つだけだった。
# 頁を作るのは、今か次の季節の回が SEASON_MIN 件そろってから。季節が終わっても、次の年の回がそろうまでは
# 前の年のまま残す(URL を消すと、翌年また一から拾われ直す)。
SEASON_MIN = 5
SEASON_NEAR_DAYS = 45     # 今日・今週末・今月の頁から案内を出すのは、始まりの何日前からか


def rest_run(start, end):
    """始まりと終わりを、続いている土日・祝日まで広げる"""
    while is_rest_day(start - timedelta(days=1)):
        start -= timedelta(days=1)
    while is_rest_day(end + timedelta(days=1)):
        end += timedelta(days=1)
    return start, end


# slug: 頁の URL。since: この年の季節から頁を作る。span: その年の季節の (始まり, 終わり)。
# words: 名前・説明・別名に要る語(無ければ会期だけで決める)。highlight: 先に見せる回の見出しと、その回を選ぶ語
SEASONS = {
    'hatsuuri': {
        'name': '植物の福袋・初売り', 'since': 2027,
        'title': '植物の福袋・初売り {year}｜アガベ・多肉植物・塊根植物の新春イベント一覧',
        'span': lambda y: (date(y - 1, 12, 26), date(y, 1, 31)),
        'words': re.compile(r'初売|福袋|福箱|福ガチャ|新春|初商|元旦|お年玉|お正月|新年|NEW ?YEAR', re.I),
        'highlight': ('福袋・福箱が出る回', re.compile(r'福袋|福箱|福ガチャ')),
        'intro': 'アガベ・塊根植物・多肉植物を扱う店の初売りと、新春のイベントを日付順に載せています。',
        'keywords': '福袋,初売り,植物,アガベ,多肉植物,塊根植物',
        'aff': ('season-hatsuuri', '通販で買える福袋'),
    },
    'golden-week': {
        'name': 'ゴールデンウィークの植物イベント', 'since': 2027,
        'title': 'ゴールデンウィークの植物イベント {year}｜アガベ・多肉植物・塊根植物の即売会',
        'span': lambda y: rest_run(date(y, 4, 29), date(y, 5, 5)),
        'keywords': 'ゴールデンウィーク,GW,植物イベント,多肉植物,アガベ',
    },
    'obon': {
        'name': 'お盆の植物イベント', 'since': 2027,
        'title': 'お盆の植物イベント {year}｜アガベ・多肉植物・塊根植物の即売会',
        'span': lambda y: rest_run(date(y, 8, 11), date(y, 8, 16)),
        'keywords': 'お盆,夏休み,植物イベント,多肉植物,アガベ',
    },
    'silver-week': {
        'name': 'シルバーウィークの植物イベント', 'since': 2027,
        'title': 'シルバーウィークの植物イベント {year}｜アガベ・多肉植物・塊根植物の即売会',
        'span': lambda y: rest_run(_nth_monday(y, 9, 3) - timedelta(days=2), _equinoxes(y)[1]),
        'keywords': 'シルバーウィーク,連休,植物イベント,多肉植物,アガベ',
    },
}


def _season_text(e):
    return ' '.join([e.get('name') or '', e.get('description') or '', *(e.get('aliases') or [])])


def season_events(slug, events, year):
    """その年の季節に会期が掛かる回。中止の回は入れない"""
    c = SEASONS[slug]
    s, t = (d.isoformat() for d in c['span'](year))
    words = c.get('words')
    out = []
    for e in events:
        a, b = event_span(e)
        if a and a <= t and b >= s and not is_cancelled(e) and (not words or words.search(_season_text(e))):
            out.append(e)
    return out


def seasons_now(events, today=None):
    """頁を出す季節。[{slug, name, year, start, end, events, highlight}]。

    今か次の季節に SEASON_MIN 件あればその年。無ければ、直近に終わった季節の年をそのまま出す。
    """
    t = today or today_jst()
    y0 = int(t[:4])
    out = []
    for slug, c in SEASONS.items():
        nxt = next(y for y in range(y0, y0 + 3) if c['span'](y)[1].isoformat() >= t)
        for y in (nxt, nxt - 1):
            evs = season_events(slug, events, y) if y >= c['since'] else []
            if len(evs) >= SEASON_MIN:
                s, e = c['span'](y)
                hi = c.get('highlight')
                out.append({'slug': slug, 'name': c['name'], 'year': y, 'start': s.isoformat(), 'end': e.isoformat(),
                            'events': evs, 'url': f'/season/{slug}/',
                            'highlight': [x for x in evs if hi and hi[1].search(_season_text(x))]})
                break
    return out


def season_link_html(season, today=None):
    """季節の一覧への案内。予定が残っているあいだは件数を付ける"""
    n = sum(1 for e in season['events'] if is_upcoming(e, today))
    return (f'<a href="{season["url"]}">{html_escape(season["name"])} {season["year"]}'
            + (f'({n}件)' if n else '') + '</a>')


def season_is_near(season, today=None):
    """案内を出す時期か。始まりの SEASON_NEAR_DAYS 日前から、予定の回が残っているあいだ"""
    t = today or today_jst()
    from_day = (date.fromisoformat(season['start']) - timedelta(days=SEASON_NEAR_DAYS)).isoformat()
    return from_day <= t <= season['end'] and any(is_upcoming(e, t) for e in season['events'])


def season_bar_html(events, today=None):
    """トップの一覧の上に出す、季節の一覧への帯(目崎、2026-12-31)。季節が近いあいだだけ。無ければ空"""
    t = today or today_jst()
    out = []
    for x in seasons_now(events, t):
        if season_is_near(x, t):
            n = sum(1 for e in x['events'] if is_upcoming(e, t))
            out.append(f'<a class="season-bar" href="{x["url"]}"><span>{html_escape(x["name"])} {x["year"]}</span>'
                       f'<span class="season-bar-n">{n}件</span></a>')
    return ''.join(out)


BIG_RAIL_FROM_DAYS, BIG_RAIL_N = 9, 10


def big_rail_html(events, today=None):
    """トップの一覧の下に出す、先の大型イベント。一覧は日付順に10件ずつなので、数か月先の大きい回に気づけない"""
    t = today or today_jst()
    from_day = (date.fromisoformat(t) + timedelta(days=BIG_RAIL_FROM_DAYS)).isoformat()
    evs = sorted((e for e in events if '大型' in (e.get('tags') or []) and e['date'] >= from_day and not is_cancelled(e)),
                 key=lambda e: e['date'])[:BIG_RAIL_N]
    if len(evs) < 4:
        return ''
    return ('<section class="landing-rail big-rail">' + section_heading_html('これからの大型イベント') + event_rail_html(evs, t)
            + '<p class="section-more"><a href="/category/large.html">大型イベント一覧</a></p></section>')


def month_counts(evs, today=None, months=3):
    """開催予定の月ごとの件数。'1月32件・2月14件・3月13件'。始まっている回は今月に数える"""
    from collections import Counter
    t = today or today_jst()
    c = Counter(max(e['date'][:7], t[:7]) for e in evs if e.get('date') and is_upcoming(e, t))
    return '・'.join(f'{int(ym[5:7])}月{n}件' for ym, n in sorted(c.items())[:months])


def top_title(events, today=None):
    """トップの題名。サイト名は検索結果で別に出るので、植物イベントと年を先に置く"""
    return (f'植物イベント {year_label(events, today)} 全国の日程一覧｜'
            'アガベ・多肉植物・塊根植物 - アガベイベントナビ')


def head_open(og_type='website', og_image=DOMAIN + '/images/ogp-default.jpg'):
    """全ページ共通の <head> 冒頭を返す。**まだ format されていない雛形。**

    og_image は共有に出す画像。頁ごとに変えるなら '{og_image}' を渡して format で埋める。
    プレースホルダは {title} {description} {keywords} {canonical}
    {root} {robots_meta}。呼び出し側が自分の残り(JSON-LD・ページ固有CSS・
    追加のscript)を継ぎ足して format する。

    build-guides.py と generate-landing-pages.py が同じ24行を別々に持ち、
    ガイド側は root を `../` で直書き、CSS版数はどちらも
    `20260611a` と書いてから文字列置換で差し替えていた
    (2026-09-10 に統合)。**版数のような「必ず変わる値」を雛形に
    直書きすると、置換を忘れた側が古い版で出る。**ここでは直に埋める。
    """
    return (
        '<!DOCTYPE html>\n'
        '<html lang="ja">\n'
        '<head>\n'
        '  <script async src="https://www.googletagmanager.com/gtag/js?id='
        + GA_ID + '"></script>\n'
        '  <script>window.dataLayer=window.dataLayer||[];'
        'function gtag(){{dataLayer.push(arguments);}}'
        "gtag('js',new Date());gtag('config','" + GA_ID + "');</script>\n"
        '{adsense_head}'
        '  <meta charset="UTF-8">\n'
        '  {robots_meta}\n'
        '  <link rel="canonical" href="{canonical}">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        '  <title>{title} | アガベイベントナビ</title>\n'
        '  <meta name="description" content="{description}">\n'
        '  <meta name="keywords" content="{keywords}">\n'
        '  <meta property="og:title" content="{title} | アガベイベントナビ">\n'
        '  <meta property="og:description" content="{description}">\n'
        '  <meta property="og:type" content="' + og_type + '">\n'
        '  <meta property="og:url" content="{canonical}">\n'
        # 既定のOG画像。**1200x630 でなければならない。**
        # 2026-09-22 まで og-image.png(512x512) を指しており、
        # イベント画像を持たない162頁が正方形のカードで共有されていた。
        # twitter:card は summary_large_image のままなので、
        # 「大きいカードを宣言して正方形の絵を渡す」食い違いになっていた。
        '  <meta property="og:image" content="' + og_image + '">\n'
        '  <meta name="twitter:card" content="summary_large_image">\n'
        '  <link rel="icon" type="image/svg+xml" href="{root}favicon.svg?v=3">\n'
        '  <link rel="icon" type="image/x-icon" href="{root}favicon.ico?v=3">\n'
        '  <link rel="apple-touch-icon" sizes="180x180" href="{root}apple-touch-icon.png?v=3">\n'
        '  <link rel="manifest" href="{root}manifest.webmanifest?v=3">\n'
        '  <meta name="theme-color" content="#0b0b0b">\n'
        '  <link rel="alternate" type="application/rss+xml" '
        'title="アガベイベントナビ" href="{root}rss.xml">\n'
        '  <link rel="stylesheet" href="{root}style.css?v=' + CSS_VERSION + '">\n')


def _attr(s):
    return html_escape(s)


# --- 表示用に軽くした画像(2026-12-31) ---
# 作るのは build-thumbs.py。一覧の札には長辺480px、回の頁の大きい画像には元と同じ大きさの WebP を出す。
# og:image と構造化データは元の画像(JPEG)のまま
EVENT_IMG_DIR = os.path.join(_REPO, 'images', 'events')
THUMB_PATH = os.path.join(_REPO, 'thumb')
THUMB_EDGE = 480


_IMG_HASH = {}


def thumb_name(path, large=False):
    """元の画像の中身から決まる、軽くした画像の名前。読めなければ空"""
    if path not in _IMG_HASH:
        try:
            with open(path, 'rb') as f:
                _IMG_HASH[path] = hashlib.sha1(f.read()).hexdigest()[:8]
        except OSError:
            _IMG_HASH[path] = ''
    h = _IMG_HASH[path]
    return f'{os.path.splitext(os.path.basename(path))[0]}-{h}{"-l" if large else ""}.webp' if h else ''


def thumb_url(img, large=False):
    """軽くした画像の URL。無ければ(他所の画像、まだ作っていない回)渡された URL のまま。

    large は回の頁の大きい画像。終わった回のぶんは持たない(build-thumbs.py)
    """
    head = DOMAIN + '/images/events/'
    if not (img or '').startswith(head):
        return img
    n = thumb_name(os.path.join(EVENT_IMG_DIR, img[len(head):]), large)
    return f'{DOMAIN}/thumb/{n}' if n and os.path.exists(os.path.join(THUMB_PATH, n)) else img


# --- LINE・X・Google のおすすめに出る横長の画像(2026-12-31) ---
# 作るのは build-og.py
OG_PATH = os.path.join(_REPO, 'og')
OG_DESIGN = '1'     # 見た目を変えたら進める。名前に入るので全部作り直しになる


def own_event_image(e):
    """自サイトに置いた告知画像のファイル。無ければ空"""
    head = DOMAIN + '/images/events/'
    img = e.get('imageUrl') or ''
    p = os.path.join(EVENT_IMG_DIR, img[len(head):]) if img.startswith(head) else ''
    return p if p and os.path.exists(p) else ''


def og_name(e):
    """横長の画像の名前。画像・日付・名前・会場から決まるので、変わると URL も変わる。作らない回は空。

    中止の回と、告知画像が他所のサイトにある回は作らない(今の画像のまま出す)
    """
    own = own_event_image(e)
    if not e.get('slug') or not e.get('date') or is_cancelled(e) or (e.get('imageUrl') and not own):
        return ''
    key = '|'.join([OG_DESIGN, thumb_name(own) if own else '', *event_span(e), e.get('name') or '',
                    e.get('prefecture') or '', e.get('location') or ''])
    return f"{e['slug']}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:8]}.jpg"


def og_url(e):
    """横長の画像の URL。まだ無ければ空"""
    n = og_name(e)
    return f'{DOMAIN}/og/{n}' if n and os.path.exists(os.path.join(OG_PATH, n)) else ''


def event_card_html(e, heading='h3', eager=False, today=None, compact=False,
                    extra_meta=''):
    """一覧カード1枚のHTML。

    heading: カード見出しのタグ。1ページに何十枚も並ぶので既定は h3。
    eager:   先頭カード(LCP候補)だけ True。画像を遅延させない。
    compact: 説明文を省く。終了イベントの節は既定で折り畳まれており、
             説明文がページ重量の大半を占めるため(region/kanto は73件)。
    extra_meta: メタ行に足すHTML。/new/ の「掲載: 2026.08.10」等。
    """
    slug = e.get('slug') or ''
    if not slug:
        return ''
    name = e.get('name') or slug
    pref = e.get('prefecture') or ''
    region = e.get('region') or pref_to_region(pref) or ''
    tags = ','.join(e.get('tags') or [])
    d, de = event_span(e)
    img = e.get('imageUrl') or ''
    if img and (not img.startswith('https://') or is_generic_image_url(img)):
        img = ''   # 混在コンテンツとサイト共通アセットはカードに出さない

    if img:
        perf = ('decoding="async" fetchpriority="high"' if eager
                else 'loading="lazy" decoding="async"')
        thumb = (f'<div class="event-thumb"><img src="{_attr(thumb_url(img))}" alt="{_attr(name)}" '
                 f'width="640" height="640" {perf} referrerpolicy="no-referrer" '
                 f'onerror="this.parentElement.classList.add(\'event-no-image\');this.remove();">'
                 f'</div>')
    else:
        thumb = no_image_thumb(e)

    desc = '' if compact else (e.get('description') or '').strip()
    desc_html = f'<p class="event-description">{html_escape(desc)}</p>' if desc else ''

    # 会場名は venue_display で住所の括弧書きを落とす。生の location だと
    # 「TITANOTA BASE（埼玉県草加市西町1270-3）」がカードに丸ごと出る。
    venue = (e.get('location') or '').strip()
    meta = f'<span class="event-region">{html_escape(pref or region)}</span>'
    if not is_vague_venue(venue):
        meta += f'<span class="event-venue">{html_escape(venue_display(venue))}</span>'
    meta += extra_meta

    status = 'past' if event_phase(e, today) == 'past' else 'upcoming'
    cancel = cancel_label(e)
    cancel_cls = ' event-cancelled' if cancel else ''
    cancel_badge = (f'<span class="event-cancel-badge">{html_escape(cancel)}</span>'
                    if cancel else '')
    return (
        f'<div class="event-card{cancel_cls}" data-tags="{_attr(tags)}" data-status="{status}"'
        f' data-region="{_attr(region)}" data-pref="{_attr(pref)}" data-slug="{_attr(slug)}"'
        f' data-date="{_attr(d)}" data-date-end="{_attr(de if de != d else "")}"'
        f' data-added-date="{_attr(e.get("addedDate") or "")}">'
        f'{thumb}'
        f'<button class="fav-btn" onclick="toggleFav(event,\'{_attr(slug)}\')" aria-label="行きたい">'
        f'{HEART_SVG}</button>'
        f'<div class="event-card-body">'
        f'<div class="event-header"><span class="event-date">{html_escape(compact_date(e))}</span>'
        f'{cancel_badge}<span class="event-status"></span></div>'
        f'<{heading} class="event-title"><a class="event-title-link" href="/events/{_attr(slug)}.html">'
        f'{html_escape(name)}</a></{heading}>'
        f'{desc_html}'
        f'<div class="event-meta-row">{meta}</div>'
        f'</div>'
        f'<div class="card-fav-bar" onclick="event.stopPropagation()">{HEART_SVG}'
        f'<span>行きたい</span></div>'
        f'</div>'
    )


def event_grid_html(evs, grid_id, extra_class='', grid_attrs='',
                    heading='h3', eager_first=False, today=None, compact=False):
    """カードのグリッド1つ。空でも要素は出す(status-auto.js が振り分け先に使う)。"""
    cards = ''.join(event_card_html(e, heading=heading, compact=compact,
                                    eager=(eager_first and i == 0), today=today)
                    for i, e in enumerate(evs))
    cls = f'events-grid {extra_class}'.strip()
    hidden = '' if evs else ' style="display:none"'
    return f'<div class="{cls}" id="{grid_id}"{grid_attrs}{hidden}>{cards}</div>'


def event_rail_html(evs, today=None):
    """近い日程・近い場所のイベントの札(詳細頁)。画像・日付・名前・場所だけ(2026-12-30)。

    一覧の札(event_card_html)は「行きたい」と状態の印を list-ui.js / status-auto.js が動かす。
    詳細頁には自分の回の行きたいボタンがあり、同じ関数名で別の回を動かすことになるので使わない。
    """
    t = today or today_jst()
    out = []
    for e in evs:
        slug, d, de = e.get('slug') or '', *event_span(e)
        if not slug or not d:
            continue
        img = e.get('imageUrl') or ''
        if img and (not img.startswith('https://') or is_generic_image_url(img)):
            img = ''
        thumb = (f'<span class="event-thumb"><img src="{_attr(thumb_url(img))}" alt="" width="300" height="300" loading="lazy"'
                 f' decoding="async" referrerpolicy="no-referrer"'
                 f' onerror="this.parentElement.classList.add(\'event-no-image\');this.remove();"></span>'
                 if img else no_image_thumb(e).replace('<div', '<span', 1).replace('</div>', '</span>'))
        venue = (e.get('location') or '').strip()
        place = ' / '.join(x for x in (e.get('prefecture') or e.get('region') or '',
                                       '' if is_vague_venue(venue) else venue_display(venue)) if x)
        when = f'{int(d[:4])}年' if d[:4] != t[:4] and d[:4] != str(int(t[:4]) + 1) else ''
        out.append(f'<a class="rail-card" href="/events/{_attr(slug)}.html">{thumb}'
                   f'<span class="rail-date">{when}{span_md(d, de, dow=True)}</span>'
                   f'<span class="rail-name">{html_escape(e.get("name") or slug)}</span>'
                   f'<span class="rail-place">{html_escape(place)}</span></a>')
    return f'<div class="event-rail">{"".join(out)}</div>' if out else ''


def section_heading_html(text, note='', tag='h2', el_id=''):
    """節の見出し。その節に何が載っているかを見出し自身に書く。"""
    note_html = (f'<span class="section-heading-note">{html_escape(note)}</span>'
                 if (note and text) else '')
    id_attr = f' id="{el_id}"' if el_id else ''
    hidden = '' if text else ' style="display:none"'
    return (f'<{tag} class="section-heading section-heading--sub"{id_attr}{hidden}>'
            f'{html_escape(text)}{note_html}</{tag}>')


def past_range_label(evs):
    """終了イベント群の範囲。「2026年2月〜8月・31件」の形。"""
    ends = sorted((event_span(e)[1] for e in evs if event_span(e)[1]))
    if not ends:
        return ''
    a, b = ends[0], ends[-1]
    if a[:4] == b[:4]:
        span = (f'{int(a[:4])}年{int(a[5:7])}月' if a[:7] == b[:7]
                else f'{int(a[:4])}年{int(a[5:7])}月〜{int(b[5:7])}月')
    else:
        span = f'{int(a[:4])}年{int(a[5:7])}月〜{int(b[:4])}年{int(b[5:7])}月'
    return f'{span}・{len(evs)}件'


def no_image_thumb(e):
    """画像が無い回のサムネ枠。

    以前は「NO IMAGE」と出していたが、これは訪問者には壊れて見えるだけで
    何の情報も無い。imageUrl が無い開催予定は常時60〜80件あり、
    新規イベントは必ず画像なしで入るので件数はゼロにならない。
    件数を追うのをやめて、枠のほうを情報として成立させる。
    県名と日付はカードのデータに既にあるので、それを大きく置く。
    """
    pref = (e.get('prefecture') or '').strip()
    if not pref:
        pref = (pref_to_region(e.get('prefecture') or '') or e.get('region') or '').strip()
    d = (e.get('date') or '').strip()
    label = ''
    if len(d) >= 10:
        label = f'{int(d[5:7])}.{int(d[8:10])}'
    parts = []
    if pref:
        # 文字数で級数を落とす。CSS は 2文字を既定にしていて、
        # 3文字(神奈川・和歌山・鹿児島・北海道)以上はそのままだと枠を割る。
        # クラス名と級数は style.css の .eni-pref.l3 / .l4 と対。
        cls = 'eni-pref'
        if len(pref) == 3:
            cls += ' l3'
        elif len(pref) >= 4:
            cls += ' l4'
        parts.append(f'<span class="{cls}">{html_escape(pref)}</span>')
    if label:
        parts.append(f'<span class="eni-date">{label}</span>')
    return f'<div class="event-thumb event-no-image">{"".join(parts)}</div>'


def load_events(path=None):
    """events.json を読む。読む場所を各スクリプトが別々に書いていた
    (ig-weekly.py と enrich_events.py に同じ名前の関数があった。2026-09-24)"""
    p = path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'events.json')
    with open(p, encoding='utf-8') as f:
        return json.load(f)


# --- 数字の取り込み(Search Console と GA4) ---
# 頁の種類と URL の頭。検索の数字(search-demand.py)と表示の数字(traffic.py)を同じ分け方で並べる。
# 'top' はトップの1頁だけ
PAGE_TYPES = {'top': '/', 'events': '/events/', 'region': '/region/', 'pref': '/pref/', 'archive': '/archive/',
              'today': '/today/', 'this': '/this-', 'category': '/category/', 'tag': '/tag/', 'venue': '/venue/',
              'organizer': '/organizer/', 'shop': '/shop/', 'season': '/season/', 'recruit': '/recruit/',
              'guides': '/guides/'}


def page_type(path):
    """頁の道の種類。どれでもない頁(お問い合わせなど)は 'other'"""
    if path in ('/', '/index.html'):
        return 'top'
    return next((t for t, prefix in PAGE_TYPES.items() if t != 'top' and path.startswith(prefix)), 'other')


def google_session(key_json, scope):
    """サービスアカウントの鍵(Secret GSC_SA_KEY の中身)で Google の API を読むセッション"""
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    return AuthorizedSession(service_account.Credentials.from_service_account_info(json.loads(key_json), scopes=[scope]))
