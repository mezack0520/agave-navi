#!/usr/bin/env python3
"""scan-organizer-posts.py — 主催の最近の投稿に出る「当サイトに無い先の日付」を、CI の信号より広く並べる。

    python3 scripts/scan-organizer-posts.py            # 投稿から14日以内・先150日以内
    python3 scripts/scan-organizer-posts.py --days 21

なぜあるか(2026-10-07):
  ig-organizer-watch.py の signals.unlisted は「主催が自分の催しを告知している投稿」だけを数える
  (_looks_like_own_announcement: 植物の語があり、開催/日時/日程/会場 のうち2語以上を含み、
  出店側の言い回しを含まない)。初回(2026-09-23)の40件の雑音を落とすための絞りで、
  10-07 の signals.unlisted は0件だった。ところが同じ organizer-posts.json を絞らずに読むと、
  掲載相当が10件出た。
    - 「告知になります」「場所」で書く主催(和〜なごみ〜 のナゴリバ舞鶴・The販売会 秋の部)
    - 日付を「2026.11.29」と書く主催(GREEN SANTA のサンタフェ vol.20)。month_days はこの形を読まない
    - 出店者一覧と【場所】だけの告知(ピクニックガーデン vol.26)
  CI の絞りを広げると、毎朝の候補にワークショップや店頭フェアが混ざる(10-07 に測った:
  _OWN_EVENT に「場所」を足すと新しく出る6件のうち4件がワークショップ・値引きフェア)。
  そこで CI は狭いまま、朝のタスク(agave-event-update)がこの一覧を目で読む。

出すもの:
  投稿から --days 日以内、出店側の言い回し(ig-organizer-watch._VENDOR_SIDE)を含まない投稿の、
  今日から --ahead 日以内の日付のうち、その主催の掲載済みの回の会期にも、
  同じ日の掲載・見送り(ig-organizer-watch.known_elsewhere)にも当たらないもの。
  CI の信号に既に出ているもの(_looks_like_own_announcement を通るもの)は「CI」と印を付ける。
読み方:
  冒頭の抜粋に入らない日付は、その前後の文を「 … 」で続けて出す。
  1行ずつ本文の抜粋を見て、主催の告知なら一次情報として裏取りに進む。ワークショップ単独・値引きだけ・
  店の営業日案内は listing-policy の規則で見送る(多ければ rejected-events.json に記録して翌日から消す)。
最後の2節は出店者の募集(2026-12-31)。掲載中の回の募集の投稿を events.json の recruit に書くと、/recruit/ と回の頁に出る。
"""
import argparse
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timedelta

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'scripts'))
import recruitlib  # noqa: E402
import sitelib  # noqa: E402
import visitlib  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'igwatch', os.path.join(REPO, 'scripts', 'ig-organizer-watch.py'))
w = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w)

# 年つきの点区切り「2026.11.29」。年が付かない「11.29」は鉢のサイズ(3.5号)や
# 小数と区別できないので読まない
_DOT_YMD = re.compile(r'(?<!\d)20\d\d\s*[.．]\s*(\d{1,2})\s*[.．]\s*(\d{1,2})(?!\d)')


def month_days_wide(text):
    out = set(w.month_days(text))
    for m in _DOT_YMD.finditer(text):
        if w._DEADLINE.search(text[m.end():m.end() + 12].split('\n')[0]):
            continue
        if w._DEADLINE_BEFORE.search(text[max(0, m.start() - 10):m.start()]):
            continue
        mo, d = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            out.add((mo, d))
    return out


def around_dates(cap, dates, head=140, limit=4):
    """冒頭の抜粋に入らない日付の前後の文。投稿の末尾に並べた販売会の予定は、冒頭だけでは読めない。"""
    out = []
    for iso in dates:
        mo, d = int(iso[5:7]), int(iso[8:10])
        m = re.search(rf'(?<!\d)0?{mo}\s*(?:月|/|\.)\s*0?{d}(?!\d)', cap)
        if not m or m.start() < head:
            continue
        out.append(cap[max(0, m.start() - 20):m.end() + 45])
        if len(out) == limit:
            break
    return ''.join(f' … {x}' for x in out)


def known_days(org_events):
    days = set()
    for e in org_events:
        days |= w.event_md(e)
        try:
            a = datetime.strptime(e['date'], '%Y-%m-%d')
            b = datetime.strptime(e.get('dateEnd') or e['date'], '%Y-%m-%d')
        except (KeyError, ValueError):
            continue
        if (b - a).days <= 62:
            d = a
            while d <= b:
                days.add((d.month, d.day))
                d += timedelta(days=1)
    return days


def scan(days_back, ahead):
    with open(os.path.join(REPO, 'organizer-posts.json'), encoding='utf-8') as f:
        results = json.load(f).get('results') or {}
    with open(os.path.join(REPO, 'events.json'), encoding='utf-8') as f:
        events = json.load(f)
    with open(os.path.join(REPO, 'rejected-events.json'), encoding='utf-8') as f:
        rejected = json.load(f).get('items') or []
    today = datetime.strptime(sitelib.today_jst(), '%Y-%m-%d')
    allorg = w.all_by_org(events)
    day_index, rejected_by_day = w.day_indexes(events, rejected)
    rows = []
    for user, r in sorted(results.items()):
        if not r.get('ok'):
            continue
        known = known_days(allorg.get(user.lower(), []))
        own = w.own_days(allorg.get(user.lower(), []))
        for p in r.get('posts') or []:
            try:
                posted = datetime.strptime((p.get('timestamp') or '')[:10], '%Y-%m-%d')
            except ValueError:
                continue
            age = (today - posted).days
            if age > max(days_back, w.STATED_LOOKBACK):
                continue
            cap = w.norm(p.get('caption'))
            if not cap:
                continue
            # 年まで書いてある日付は、古い投稿・募集の投稿からも拾う(ig-organizer-watch.stated_dates)
            future = [iso for iso in w.stated_dates(cap, today) if iso not in own
                      and not w.known_elsewhere(cap, iso, day_index, rejected_by_day, w.post_code(p.get('permalink')))]
            near_post = age <= days_back and not any(v in cap for v in w._VENDOR_SIDE)
            for (mo, d) in sorted(month_days_wide(cap) - known) if near_post else ():
                y = today.year if (mo, d) >= (today.month, today.day) else today.year + 1
                try:
                    cand = datetime(y, mo, d)
                except ValueError:
                    continue
                if 0 <= (cand - today).days <= ahead:
                    iso = cand.strftime('%Y-%m-%d')
                    if iso not in future and not w.known_elsewhere(cap, iso, day_index, rejected_by_day,
                                             w.post_code(p.get('permalink'))):
                        future.append(iso)
            if future:
                future.sort()
                code = (re.search(r'/(?:p|reel)/([A-Za-z0-9_-]+)', p.get('permalink') or '') or [None, ''])[1]
                flat = re.sub(r'\s+', ' ', cap)
                rows.append((future[0], future, user, code, posted.strftime('%Y-%m-%d'),
                             'CI' if w._looks_like_own_announcement(cap) else '  ',
                             flat[:140] + around_dates(flat, future)))
    return sorted(rows)


def unwatched_near(back=1, ahead=2):
    """開催が前日〜2日後で、主催の投稿を API で読めない回。

    当日の中止は personal の主催だと organizer-posts.json に入らず、自動中止も信号も出ない
    (第7回 糸島ばりよか多肉市は 12/6 当日の中止告知を翌日の検索で拾った)。
    朝のタスクがこの回の主催のプロフィールを開いて中止・時短を見る。
    """
    today = datetime.strptime(sitelib.today_jst(), '%Y-%m-%d').date()
    lo, hi = str(today - timedelta(days=back)), str(today + timedelta(days=ahead))
    with open(os.path.join(REPO, 'watch-sources.json'), encoding='utf-8') as f:
        ws = json.dumps(json.load(f), ensure_ascii=False)
    api = set(re.findall(r'"handle": "([^"]+)"[^{}]*?"apiStatus": "api"', ws))
    with open(os.path.join(REPO, 'events.json'), encoding='utf-8') as f:
        events = json.load(f)
    out = []
    for e in events:
        if e.get('eventStatus') in ('cancelled', 'postponed'):
            continue
        s, t = e.get('date') or '', e.get('dateEnd') or e.get('date') or ''
        if not s or t < lo or s > hi:
            continue
        ig = e.get('organizerIg') or ''
        if ig in api:
            continue
        out.append((s, e['slug'], ig or '(organizerIg なし)'))
    return sorted(out)


def recruiting(events, results):
    """出店者の募集。書き方は recruitlib.py の冒頭"""
    new, over = recruitlib.candidates(events, results)
    print(f'\n# 出店者を募集している投稿({len(new)}件): 本文を読み、events.json のその回に '
          'recruit {url, checked: 今日, due 締切, early 早割の期限, fee 出店料, who 募集しているもの} を書く。'
          '終わっている・別の催しの募集なら {url, checked, closed: true}')
    for slug, url, posted, got, text in new:
        print(f'{slug} {url} ({posted}) {json.dumps(got, ensure_ascii=False)} | {text}')
    print(f'\n# 募集を締め切った疑い({len(over)}件): 投稿を読み、recruit に closed: true を足して checked を今日にする')
    for slug, url, posted, text in over:
        print(f'{slug} {url} ({posted}) | {text}')


def visiting(events, results):
    """当日の案内。書き方は visitlib.py の冒頭"""
    rows = visitlib.unread(events, results)
    print(f'\n# 当日の案内をまだ読んでいない投稿({len(rows)}件): 本文を読み、events.json のその回に '
          'visit {entry 入場, pay 支払い, parking 駐車場, food, workshop, rain, pets, bring, note, src 投稿, on 投稿の日, checked: 今日} を書く。'
          '書くことが無ければ {src, checked}。企画や出店者の具体は detail に')
    for day, slug, url, on, text in rows:
        print(f'{day} {slug} {url} ({on}) | {text}')
    miss = visitlib.gaps(events, results)
    print(f'\n# 読んだ投稿に行があるのに visit に無い項目({len(miss)}件): 同じ投稿を見て足す')
    for day, slug, m in miss:
        print(f'{day} {slug} | ' + ' / '.join(f'{k}: {line}' for k, line in m.items()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=14, help='投稿から何日以内を読むか')
    ap.add_argument('--ahead', type=int, default=150, help='今日から何日先までの日付を出すか')
    a = ap.parse_args()
    rows = scan(a.days, a.ahead)
    for first, dates, user, code, posted, ci, excerpt in rows:
        print(f'{first} {ci} @{user} {code} ({posted}) {",".join(d[5:] for d in dates)} | {excerpt}')
    print(f'scan-organizer-posts: {len(rows)} 投稿(うち CI の信号の対象 '
          f'{sum(1 for r in rows if r[5] == "CI")})', file=sys.stderr)
    near = unwatched_near()
    print(f'\n# 開催が前日〜2日後で主催を API で読めない回({len(near)}件): プロフィールで中止・時短を見る')
    for s, slug, ig in near:
        print(f'{s} @{ig} {slug}')
    with open(os.path.join(REPO, 'organizer-posts.json'), encoding='utf-8') as f:
        results = json.load(f).get('results') or {}
    events = sitelib.load_events()
    recruiting(events, results)
    visiting(events, results)


if __name__ == '__main__':
    main()
