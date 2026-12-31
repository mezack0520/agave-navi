#!/usr/bin/env python3
"""recruitlib.py — 出店者の募集。events.json の recruit の読み方と、主催の投稿からの拾い方。

    python3 scripts/recruitlib.py --self-test

recruit に書くもの(どれも主催の募集に書いてあることだけ):
  url      募集の投稿か頁(必須)
  checked  募集していると確かめた日(必須)
  due      締切の日
  early    早割の期限の日
  fee      出店料。「3,000円」「1日5,000円、両日8,000円」
  who      募集しているもの、条件。「多肉植物、雑貨、飲食」「趣味で育てている人に限る」
  closed   true なら募集は終わっている、または別の催しの募集だった。一覧に出さず、候補にも出さない(新しい投稿が出るまで)
使う所: 出店者募集の一覧(build-recruit.py)、回の頁の「出店」の行(build-detail-pages.py)、
朝の点検(scan-organizer-posts.py の最後に、書き足す候補と締め切った疑いを出す)。
"""
import re
import sys
import unicodedata
from datetime import date, timedelta

import sitelib

FIELDS = {'url', 'checked', 'due', 'early', 'fee', 'who', 'closed'}
# 締切の書いていない募集は、確かめた日からこの日数で一覧から外れる
OPEN_DAYS = 45
LOOK_DAYS = 45

_WANTED = re.compile(
    r'出[店展]者?(?:様|さま|さん|希望者)?\s*(?:を|の)?\s*(?:追加|二次|再|大)?\s*募集|募集.{0,6}出[店展]者|'
    r'出[店展](?:の)?(?:申(?:し)?込(?:み)?|エントリー)(?:は|フォーム|も|受付)|VENDOR WANTED', re.I)
_OVER = re.compile(
    r'募集(?:は|を|が)?\s*(?:締め?切り?(?:ました|まして|ってます|っております|のお知らせ)|終了|停止)|'
    r'受付(?:を|は)?\s*(?:終了|締め?切り?ました)|募集はありません|募集は(?:ござい)?ません|募集(?:は|を)?\s*(?:して|行って)(?:い|おり)ません|募集(?:枠|は)?.{0,6}(?:満員|定員に達し)')
_DAY = r'(?:(20\d\d)\s*[年./]\s*)?(\d{1,2})\s*[月/.]\s*(\d{1,2})'
_DUE_AFTER = re.compile(r'(?:締め?切り?日?|応募期限|申込期限|〆切)[^\d\n]{0,12}\n?\s*' + _DAY)
_DUE_BEFORE = re.compile(_DAY + r'\s*日?\s*(?:[(（][^)）\n]{1,6}[)）])?\s*(?:\d{1,2}[:時]\d{0,2}分?)?\s*(?:まで|締め?切|〆)')
_PERIOD = re.compile(r'(?:応募|募集|申込|受付)期間[^〜~～\-]{0,40}[〜~～\-]\s*' + _DAY)
_EARLY = re.compile(r'早割|早期|特典|割引|オフ|OFF', re.I)
_FEE = re.compile(r'(?:出店料|出展料|出店費用)[^\d\n]{0,14}([\d,]{3,7})\s*円')


def norm_text(s):
    return unicodedata.normalize('NFKC', s or '')


def _iso(m, posted):
    y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
    base = date.fromisoformat(posted)
    try:
        t = date(int(y) if y else base.year, mo, d)
        if not y and t < base:
            t = date(base.year + 1, mo, d)
    except ValueError:
        return ''
    return t.isoformat()


def read_post(caption, posted):
    """募集の投稿なら {'due','early','fee'} (読めたものだけ)。募集の投稿でなければ None、締め切りの知らせなら 'over'"""
    cap = norm_text(caption)
    if _OVER.search(cap):
        return 'over'
    if not _WANTED.search(cap):
        return None
    out = {}
    for m in [*_PERIOD.finditer(cap), *_DUE_AFTER.finditer(cap), *_DUE_BEFORE.finditer(cap)]:
        iso = _iso(m, posted)
        if iso:
            out.setdefault('early' if _EARLY.search(cap[max(0, m.start() - 24):m.end() + 40]) else 'due', iso)
    m = _FEE.search(cap)
    if m:
        out['fee'] = m.group(1) + '円'
    return out


def recruit_of(ev, today=None):
    """いま出店者を募集していれば recruit を返す。締切を過ぎた回、始まった回、確かめてから日の経った回は None"""
    t = today or sitelib.today_jst()
    r = ev.get('recruit') or {}
    if not r.get('url') or not r.get('checked') or r.get('closed') or sitelib.is_cancelled(ev) or (ev.get('date') or '') <= t:
        return None
    if r.get('due'):
        return r if r['due'] >= t else None
    return r if date.fromisoformat(r['checked']) + timedelta(days=OPEN_DAYS) >= date.fromisoformat(t) else None


def invalid(ev):
    """recruit の書き方の誤り。空なら正しい"""
    r = ev.get('recruit')
    if r is None:
        return ''
    if not isinstance(r, dict) or set(r) - FIELDS:
        return f'使えない項目: {sorted(set(r) - FIELDS) if isinstance(r, dict) else type(r).__name__}'
    if not str(r.get('url') or '').startswith('https://') or not r.get('checked'):
        return 'url(https)と checked は必須'
    for k in ('checked', 'due', 'early'):
        if r.get(k) and not re.fullmatch(r'20\d\d-\d\d-\d\d', r[k]):
            return f'{k} は YYYY-MM-DD で書く: {r[k]}'
    for k in ('due', 'early'):
        if r.get(k) and r[k] > ev['date']:
            return f'{k} が開催日より後: {r[k]}'
    return ''


def candidates(events, results, today=None):
    """(書き足す候補, 締め切った疑い)。候補は (slug, 投稿, 投稿日, 読めた項目, 抜粋)、疑いは (slug, 投稿, 投稿日, 抜粋)"""
    t = today or sitelib.today_jst()
    since = (date.fromisoformat(t) - timedelta(days=LOOK_DAYS)).isoformat()
    by = {}
    for e in events:
        if (e.get('date') or '') > t and not sitelib.is_cancelled(e):
            for h in [e.get('organizerIg')] + list(e.get('coOrganizerIg') or []):
                if h:
                    by.setdefault(str(h).lower().lstrip('@'), []).append(e)
    new, over = [], []
    for handle, r in results.items():
        evs = by.get(handle.lower())
        for p in (r.get('posts') or []) if evs else ():
            posted = sitelib.jst_day(p.get('timestamp'))
            if posted < since:
                continue
            got = read_post(p.get('caption'), posted)
            if got is None:
                continue
            cap = norm_text(p.get('caption'))
            for e in evs:
                mo, d = int(e['date'][5:7]), int(e['date'][8:10])
                hit = re.search(rf'(?<!\d)0?{mo}\s*[月/.]\s*0?{d}(?!\d)', cap)
                if not hit:
                    continue
                have = e.get('recruit') or {}
                m = (_OVER if got == 'over' else _WANTED).search(cap)
                text = re.sub(r'\s+', ' ', cap[max(0, m.start() - 30):m.end() + 60])
                if got == 'over':
                    if recruit_of(e, t) and posted >= have['checked']:
                        over.append((e['slug'], p.get('permalink'), posted, text))
                elif posted > (have.get('checked') or '') and not (got.get('due') and got['due'] < t):
                    new.append((e['slug'], p.get('permalink'), posted, got, text))
    best = {}
    for x in sorted(new, key=lambda x: x[2]):
        best[x[0]] = x
    return sorted(best.values()), sorted(set(over))


def _self_test_recruit():
    bad = []
    for cap, posted, want in (
            ('ーーー出店募集ーーー\n【募集締切日】\n1月15日\n※応募者多数の際は早めに締め切ります。\n出店者募集\n出店料 3,000円', '2026-12-27', {'due': '2027-01-15', 'fee': '3,000円'}),
            ('マルシェ出店者様 大募集!\n🎁 早割キャンペーン実施中!\n2027年1月31日(日)までのご応募で、\n出店料が10%OFFに!', '2026-12-21', {'early': '2027-01-31'}),
            ('出店者募集 のお知らせ\n【応募期間】\n\n2026年11月27日(金)~12月6日(日)', '2026-11-25', {'due': '2026-12-06'}),
            ('出店者様募集\n🔥 募集締切:2026年12月31日(木)まで', '2026-12-17', {'due': '2026-12-31'}),
            ('出店者募集!!\n4月17日(土)・18日(日)', '2026-12-21', {}),
            ('出店募集は締め切ってます', '2026-12-20', 'over'),
            ('出店募集締め切りのお知らせ', '2026-11-21', 'over'),
            ('今回は出店募集はありません', '2026-12-11', 'over'),
            ('【出店者募集はしておりません】', '2026-12-17', 'over'),
            ('出店者の一般募集は行っておりません', '2026-12-17', 'over'),
            ('冬の新作が入荷しました', '2026-12-11', None)):
        got = read_post(cap, posted)
        if got != want:
            bad.append((cap[:20], got, want))
    ev = {'slug': 'a', 'date': '2027-03-07', 'organizerIg': 'x', 'recruit': {'url': 'https://a/', 'checked': '2026-12-31', 'due': '2027-01-15'}}
    for t, want in (('2027-01-15', True), ('2027-01-16', False)):
        if bool(recruit_of(ev, t)) != want:
            bad.append(('締切', t))
    nodue = {**ev, 'recruit': {'url': 'https://a/', 'checked': '2026-12-31'}}
    for t, want in (('2027-02-14', True), ('2027-02-15', False), ('2027-03-07', False)):
        if bool(recruit_of(nodue, t)) != want:
            bad.append(('締切の無い募集', t))
    if recruit_of({**ev, 'recruit': {'url': 'https://a/', 'checked': '2026-12-31', 'closed': True}}, '2027-01-01'):
        bad.append('終わった募集が残る')
    if invalid(ev) or not invalid({**ev, 'recruit': {'url': 'http://a/', 'checked': '2026-12-31'}}) \
            or not invalid({**ev, 'recruit': {'url': 'https://a/', 'checked': '2026-12-31', 'due': '2027-04-01'}}) \
            or not invalid({**ev, 'recruit': {'url': 'https://a/', 'checked': '2026-12-31', 'deadline': 'x'}}):
        bad.append('書き方の検査')
    posts = {'X': {'posts': [{'timestamp': '2027-01-02T00:00:00', 'permalink': 'https://p/1', 'caption': '3月7日の出店者募集 締切 1月20日'},
                             {'timestamp': '2027-01-10T00:00:00', 'permalink': 'https://p/2', 'caption': '3/7 出店募集は終了しました'}]}}
    new, over = candidates([ev], posts, '2027-01-12')
    if [x[1] for x in new] != ['https://p/1'] or [x[1] for x in over] != ['https://p/2']:
        bad.append(('候補', new, over))
    return bad


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        b = _self_test_recruit()
        print('OK' if not b else b)
        sys.exit(1 if b else 0)
