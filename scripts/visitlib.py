#!/usr/bin/env python3
"""visitlib.py — 当日の案内。events.json の visit の書き方と、主催の投稿からの拾い方(2026-12-31)。

    python3 scripts/visitlib.py --self-test

visit に書くもの(どれも主催の告知に書いてあることだけ。短い言い切りで、1項目 MAX_LEN 字まで):
  entry     入場。整理券、抽選、先行入場、チケットの売り場
  pay       支払い
  parking   駐車場
  food      飲食
  workshop  体験。ワークショップ、講習会、トーク
  rain      雨天
  pets      ペット
  bring     持ち物
  note      そのほか。土足禁止、撮影など
  src       読んだ告知の投稿か頁(必須)
  on        その投稿の日
  checked   読んだ日(必須)。書くことが無い告知を読んだときも src と checked だけ書く。候補から外れる
日時・会場・入場料・最寄り駅は time・venue・admission・access に書く。ここには書かない。
説明文に入らない企画・出店者・値段・前回との違いは detail に書く(概要の2段落目に出る)。
使う所: 回の頁の「当日の案内」と検索結果の説明文(build-detail-pages.py)、朝の点検(scan-organizer-posts.py の最後に、
まだ読んでいない告知を出す)。
"""
import re
import sys
import unicodedata
from datetime import date, timedelta

import sitelib

LABELS = (('entry', '入場'), ('pay', '支払い'), ('parking', '駐車場'), ('food', '飲食'), ('workshop', '体験'),
          ('rain', '雨天'), ('pets', 'ペット'), ('bring', '持ち物'), ('note', 'そのほか'))
MAX_LEN = 120
AHEAD_DAYS = 45       # 開催までこの日数になった回から、告知を読む

_HINT = re.compile(r'整理券|入場順|入場方法|先行入場|優先入場|駐車場|現金のみ|現金・|キャッシュレス|PayPay|雨天|荒天|小雨|'
                   r'ペット|わんちゃん|リード|土足|持参|マイ(?:カゴ|かご|バッグ)|キッチンカー', re.I)
# 出店者に向けた投稿の駐車場・雨天・キッチンカーは、来る人への案内ではない
_FOR_VENDORS = re.compile(r'出[店展]料|出[店展]者?(?:様|さま|さん)?\s*(?:を)?\s*(?:大|再|追加|二次)?募集|搬入')


def rows(ev):
    """回の頁に出す [(名前, 本文)]"""
    v = ev.get('visit') or {}
    return [(label, v[k]) for k, label in LABELS if v.get(k)]


def topics(ev):
    """検索結果の説明文に添える名前。探す人が打つ言葉で、3つまで"""
    v = ev.get('visit') or {}
    entry = v.get('entry') or ''
    return [w for w, on in ((next((x for x in ('整理券', '抽選', 'チケット') if x in entry), '入場順'), entry),
                            ('駐車場', v.get('parking')), ('支払い', v.get('pay')), ('雨天時', v.get('rain'))) if on][:3]


def invalid_visit(ev):
    """visit と detail の書き方の誤り。空なら正しい"""
    d = ev.get('detail')
    if d is not None and (not isinstance(d, str) or not d.endswith('。')):
        return 'detail は句点で終わる文で書く'
    v = ev.get('visit')
    if v is None:
        return ''
    known = {k for k, _ in LABELS} | {'src', 'on', 'checked'}
    if not isinstance(v, dict) or set(v) - known:
        return f'使えない項目: {sorted(set(v) - known) if isinstance(v, dict) else type(v).__name__}'
    if not str(v.get('src') or '').startswith('https://') or not re.fullmatch(r'20\d\d-\d\d-\d\d', str(v.get('checked') or '')):
        return 'src(https)と checked(YYYY-MM-DD)は必須'
    for k, label in LABELS:
        s = v.get(k)
        if s is not None and (not isinstance(s, str) or not s.strip() or len(s) > MAX_LEN or s.endswith('。')):
            return f'{k}({label})は{MAX_LEN}字までの言い切りで、終わりに句点を付けない'
    return ''


def unread(events, results, today=None):
    """まだ読んでいない告知 [(開催日, slug, 投稿, 投稿日, 案内の行)]。開催が近い順"""
    t = today or sitelib.today_jst()
    last = (date.fromisoformat(t) + timedelta(days=AHEAD_DAYS)).isoformat()
    by = {}
    for e in events:
        if t <= (e.get('dateEnd') or e.get('date') or '') and (e.get('date') or '') <= last and not sitelib.is_cancelled(e):
            for h in sitelib.organizer_ig_handles(e):
                by.setdefault(h.lower(), []).append(e)
    best = {}
    for handle, r in results.items():
        for p in (r.get('posts') or []) if handle.lower() in by else ():
            cap, posted = unicodedata.normalize('NFKC', p.get('caption') or ''), (p.get('timestamp') or '')[:10]
            if _FOR_VENDORS.search(cap):
                continue
            lines = [re.sub(r'\s+', ' ', s).strip() for s in cap.split('\n') if _HINT.search(s)]
            if not lines:
                continue
            for e in by[handle.lower()]:
                mo, d = int(e['date'][5:7]), int(e['date'][8:10])
                if posted <= ((e.get('visit') or {}).get('checked') or '') \
                        or not re.search(rf'(?<!\d)0?{mo}\s*[月/.]\s*0?{d}(?!\d)', cap):
                    continue
                if posted > best.get(e['slug'], ('', '', '', ''))[3]:
                    best[e['slug']] = (e['date'], e['slug'], p.get('permalink'), posted, ' / '.join(lines)[:240])
    return sorted(best.values())


def _self_test_visit():
    bad = []
    ok = {'date': '2027-01-24', 'slug': 'a', 'organizerIg': 'X',
          'visit': {'entry': '整理券を8:30から配布', 'src': 'https://a/', 'checked': '2026-12-31'}, 'detail': '飲食は3店。'}
    if invalid_visit(ok) or rows(ok) != [('入場', '整理券を8:30から配布')] or topics(ok) != ['整理券'] or topics({}):
        bad.append('正しい書き方')
    for v in ({'entry': 'x。', 'src': 'https://a/', 'checked': '2026-12-31'}, {'entry': 'x'}, {'enter': 'x', 'src': 'https://a/', 'checked': '2026-12-31'},
              {'pay': 'あ' * (MAX_LEN + 1), 'src': 'https://a/', 'checked': '2026-12-31'}, {'src': 'a', 'checked': '2026-12-31'}):
        if not invalid_visit({**ok, 'visit': v}):
            bad.append(('誤りを通した', v))
    if not invalid_visit({**ok, 'detail': '飲食は3店'}):
        bad.append('句点の無い detail')

    def posts(*xs):
        return {'x': {'posts': [{'timestamp': d + 'T00:00:00', 'permalink': u, 'caption': c} for d, u, c in xs]}}
    got = unread([ok], posts(('2026-12-30', 'https://p/0', '1月24日 駐車場あり'), ('2027-01-05', 'https://p/1', '1/24(日)\n駐車場は8:00から\n楽しみに'),
                             ('2027-01-06', 'https://p/2', '1月24日 出店者募集 駐車場無料'), ('2027-01-07', 'https://p/3', '2月24日 駐車場あり')), '2027-01-10')
    if got != [('2027-01-24', 'a', 'https://p/1', '2027-01-05', '駐車場は8:00から')]:
        bad.append(('まだ読んでいない告知', got))
    if unread([ok], posts(('2027-01-05', 'https://p/1', '1/24 駐車場あり')), '2026-11-01') or unread([ok], posts(('2027-01-05', 'https://p/1', '1/24 駐車場あり')), '2027-01-25'):
        bad.append('遠い回と終わった回')
    return bad


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        b = _self_test_visit()
        print('OK' if not b else b)
        sys.exit(1 if b else 0)
