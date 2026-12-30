#!/usr/bin/env python3
"""indexnow.py — 変わった頁を IndexNow で Bing などに知らせる(2026-12-30)。

    python3 scripts/indexnow.py             # 昨日から変わった回と、その回が載る一覧を送る
    python3 scripts/indexnow.py --dry-run   # 送る URL を出すだけ
    python3 scripts/indexnow.py --self-test

なぜ要るか: 30日で Bing から390、ChatGPT から436のセッションが来ている(GA4、2026-12-29)。開催が近い回は
載せてから見に来るまでの日数がそのまま損になるが、Google の sitemap のように取りに来る頻度が
高くない。IndexNow は変わった URL をこちらから渡す仕組みで、登録も鍵の申請も要らない。

鍵は公開情報。サイトの根に置いた <鍵>.txt の中身と一致することが、このサイトからの通知の証明になる。
送るのは中身が変わった頁だけ。毎日ぜんぶ送ると、送り先が通知を当てにしなくなる。
health.yml が朝の作業の最後に1日1回呼ぶ(その日の掲載と修正が本番に出たあと)。
"""
import argparse
import json
import os
import re
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = '0f48de1de2c33257fee6ca73d1901753'
ENDPOINT = 'https://api.indexnow.org/indexnow'
HOST = sitelib.DOMAIN.split('//', 1)[1]
MAX_URLS = 500


def changed_urls(events, today, in_sitemap, guide_dates):
    """昨日から掲載・修正した回の頁と、その回が載る一覧。sitemap に載っている(検索に出す)URL だけ"""
    since = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    evs = [e for e in events if max(str(e.get('addedDate') or ''), str(e.get('updatedAt') or ''))[:10] >= since]
    paths = ['/', '/today/', '/this-weekend/', '/this-month/']
    paths += [x['url'] for x in sitelib.seasons_now(events, today) if sitelib.season_is_near(x, today)]
    if evs:
        paths.append('/new/')
    for e in evs:
        paths.append(f"/events/{e['slug']}.html")
        if e.get('region'):
            paths.append(f"/region/{sitelib.region_slug(e['region'])}/")
        if e.get('prefecture'):
            paths.append(f"/pref/{sitelib.pref_slug(e['prefecture'])}/")
        if e.get('date'):
            paths.append(f"/archive/{e['date'][:7]}/")
        h = sitelib.organizer_key(e)
        if h:
            paths.append(sitelib.organizer_page_url(h))
    paths += [p for p, d in guide_dates.items() if d >= since]
    out = []
    for p in paths:
        u = sitelib.DOMAIN + p
        if u in in_sitemap and u not in out:
            out.append(u)
    return out[:MAX_URLS]


def _changed_urls_test():
    ev = [{'slug': 'a', 'addedDate': '2026-12-30', 'region': '関東', 'prefecture': '東京', 'date': '2027-01-10'},
          {'slug': 'b', 'addedDate': '2026-10-01', 'updatedAt': '2026-10-02', 'region': '関西',
           'prefecture': '大阪', 'date': '2027-01-10'},
          {'slug': 'c', 'updatedAt': '2026-12-29', 'date': '2026-11-01'}]
    sm = {sitelib.DOMAIN + p for p in ('/', '/today/', '/events/a.html', '/events/b.html', '/region/kanto/',
                                       '/pref/tokyo/', '/pref/osaka/', '/guides/x.html', '/guides/y.html')}
    got = changed_urls(ev, '2026-12-30', sm, {'/guides/x.html': '2026-12-30', '/guides/y.html': '2026-11-01'})
    want = [sitelib.DOMAIN + p for p in ('/', '/today/', '/events/a.html', '/region/kanto/', '/pref/tokyo/',
                                         '/guides/x.html')]
    return [] if got == want else [('変わった回とその一覧だけ。sitemap に無い頁は送らない', got)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    bad = _changed_urls_test()
    if bad or args.self_test:
        for b in bad:
            print('self-test FAIL:', b, file=sys.stderr)
        print('self-test:', 'OK' if not bad else 'NG')
        return 1 if bad else 0

    key_file = os.path.join(ROOT, KEY + '.txt')
    if not os.path.exists(key_file) or open(key_file, encoding='utf-8').read().strip() != KEY:
        print(f'::warning::indexnow: 鍵のファイル {KEY}.txt が無いか中身が違う。送らない')
        return 1
    with open(os.path.join(ROOT, 'sitemap.xml'), encoding='utf-8') as f:
        in_sitemap = set(re.findall(r'<loc>([^<]+)</loc>', f.read()))
    with open(os.path.join(ROOT, 'scripts', 'sitemap-lastmod.json'), encoding='utf-8') as f:
        pages = json.load(f).get('pages') or {}
    guides = {u[len(sitelib.DOMAIN):]: v.get('date') or '' for u, v in pages.items() if '/guides/' in u}
    urls = changed_urls(sitelib.load_events(), sitelib.today_jst(), in_sitemap, guides)
    print(f'indexnow: {len(urls)}件')
    if args.dry_run or not urls:
        print('\n'.join(urls))
        return 0

    import requests
    r = requests.post(ENDPOINT, json={'host': HOST, 'key': KEY, 'keyLocation': f'{sitelib.DOMAIN}/{KEY}.txt',
                                      'urlList': urls}, timeout=60)
    # 200 は受理、202 は受理して鍵の確認待ち。それ以外は送れていない
    print(f'indexnow: HTTP {r.status_code}')
    if r.status_code not in (200, 202):
        print(f'::warning::indexnow: 送れなかった(HTTP {r.status_code}): {r.text[:200]}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
