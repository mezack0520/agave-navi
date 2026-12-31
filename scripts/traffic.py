#!/usr/bin/env python3
"""traffic.py — GA4 から、表示と訪問、来た道、押された場所の数を取る(2026-12-31)。

    python3 scripts/traffic.py              # 取得して traffic.json を書く(Secret GSC_SA_KEY が要る)
    python3 scripts/traffic.py --self-test  # 期間の切り方と集計だけを合成データで確かめる

なぜ要るか: 広告の収益は表示の数で決まるのに、表示の数は GA4 の画面でしか見えなかった。頁や並びを足しても
効き目を数で確かめられず、広告掲載のご案内の数字も手で書いていた。

出すもの。期間は直近28日とその前の28日で、終わりは3日前(search-demand.json と揃える):
  totals     表示・訪問・人
  month      28日以上そろった最も新しい月の、表示と訪問。広告掲載のご案内が読む
  daily      日ごとの [表示, 訪問]。頁や並びを足した日の前後を比べる
  pageTypes  頁の種類ごとの表示と、その種類の頁から始まった訪問
  channels   来た道ごとの訪問
  clicks     押された場所ごとの回数 {GA4 のイベント名: {role: [直近, その前]}}
  shops      アフィリエイトの店ごとの回数

週1回、Search Console の取り込みと同じ Actions・同じ Secret で回る(設定は docs/search-console.md)。
公開リポジトリに置くので、集計した数だけを書く。頁ごとの数は書かない。
"""
import argparse
import json
import os
import re
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sitelib import google_session, page_type, today_jst  # noqa: E402

TRAFFIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'traffic.json')
GA4_REPORT = 'https://analyticsdata.googleapis.com/v1beta/properties/529850118:runReport'   # agave-navi.com、日本時間
GA4_SCOPE = 'https://www.googleapis.com/auth/analytics.readonly'
VIEWS, VISITS = 'screenPageViews', 'sessions'
# サイトが送っているイベント。outbound.js / affiliate.js / winter-tool.js / top-filter.js
CLICK_EVENTS = ('internal_click', 'outbound_click', 'affiliate_click', 'winter_tool',
                'filter_region', 'filter_pref', 'filter_date', 'search')


def periods(end):
    """直近28日と、その前の28日"""
    a = end - timedelta(days=27)
    return [(a, end), (a - timedelta(days=28), a - timedelta(days=1))]


def latest_month(end):
    """28日以上そろった最も新しい月 (始まり, 取れている最後の日)"""
    last = end if end.day >= 28 else end.replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last


def report(s, spans, metrics, dims=(), only=None):
    """GA4 の表を [(分けた値の組, 期間の番号, [数, ...])] で返す。only は (項目, 値の一覧) の絞り込み"""
    body = {'dateRanges': [{'startDate': a.isoformat(), 'endDate': b.isoformat(), 'name': str(i)}
                           for i, (a, b) in enumerate(spans)],
            'dimensions': [{'name': d} for d in dims], 'metrics': [{'name': m} for m in metrics], 'limit': 100000}
    if only:
        body['dimensionFilter'] = {'filter': {'fieldName': only[0], 'inListFilter': {'values': list(only[1])}}}
    r = s.post(GA4_REPORT, json=body, timeout=120)
    if r.status_code != 200:
        raise SystemExit(f'GA4 が {r.status_code} を返した: {r.text[:400]}')
    return rows_of(r.json(), len(spans))


def rows_of(doc, n_spans):
    """応答の行。期間が2つ以上のときだけ、分けた値の最後に期間の名前が付く"""
    out = []
    for row in doc.get('rows') or []:
        vals = [v.get('value') or '' for v in row.get('dimensionValues') or []]
        i = int(vals.pop()) if n_spans > 1 else 0
        out.append((tuple(vals), i, [int(float(v.get('value') or 0)) for v in row['metricValues']]))
    return out


def tally(rows, key, col=0):
    """rows を key(分けた値の組) ごとに足した {key: [直近, その前]}。多い順"""
    out = {}
    for vals, i, nums in rows:
        k = key(vals)
        if k:
            out.setdefault(k, [0, 0])[i] += nums[col]
    return dict(sorted(out.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0])))


def traffic_doc(get, end):
    """get(spans, metrics, dims, only) から traffic.json の中身を作る"""
    spans = periods(end)
    month = latest_month(end)
    totals = {name: [0, 0] for name in ('views', 'visits', 'users')}
    for _, i, nums in get(spans, [VIEWS, VISITS, 'activeUsers']):
        for name, n in zip(totals, nums):
            totals[name][i] = n
    m = get([month], [VIEWS, VISITS])
    types = {}
    for name, rows in (('views', get(spans, [VIEWS], ['pagePath'])), ('visits', get(spans, [VISITS], ['landingPage']))):
        for t, n in tally(rows, lambda v: page_type(v[0]) if v[0].startswith('/') else '').items():
            types.setdefault(t, {'views': [0, 0], 'visits': [0, 0]})[name] = n
    clicks = {}
    for (ev, role), n in tally(get(spans, ['eventCount'], ['eventName', 'customEvent:role'], ('eventName', CLICK_EVENTS)),
                               lambda v: v).items():
        clicks.setdefault(ev, {})[role if role != '(not set)' else ''] = n
    return {'range': [d.isoformat() for d in spans[0]], 'totals': totals,
            'month': {'month': month[0].isoformat()[:7], 'views': m[0][2][0], 'visits': m[0][2][1]} if m else None,
            'pageTypes': types,
            'channels': tally(get(spans, [VISITS], ['sessionDefaultChannelGroup']), lambda v: v[0]),
            'clicks': clicks,
            'shops': tally(get(spans, ['eventCount'], ['customEvent:dest'], ('eventName', ['affiliate_click'])), lambda v: v[0]),
            'daily': {f'{d[:4]}-{d[4:6]}-{d[6:]}': nums for (d,), _, nums in
                      sorted(get([(spans[1][0], end)], [VIEWS, VISITS], ['date']))}}


def self_test():
    bad = []

    def eq(what, got, want):
        if got != want:
            bad.append(f'{what}: {got!r} ≠ {want!r}')
    eq('期間', periods(date(2026, 12, 28)), [(date(2026, 12, 1), date(2026, 12, 28)), (date(2026, 11, 3), date(2026, 11, 30))])
    eq('28日そろえばその月', latest_month(date(2026, 12, 28)), (date(2026, 12, 1), date(2026, 12, 28)))
    eq('そろわなければ前の月', latest_month(date(2027, 1, 27)), (date(2026, 12, 1), date(2026, 12, 31)))
    eq('2月', latest_month(date(2027, 2, 28)), (date(2027, 2, 1), date(2027, 2, 28)))

    def doc(*rows):
        return {'rows': [{'dimensionValues': [{'value': x} for x in d], 'metricValues': [{'value': str(x)} for x in m]} for d, m in rows]}
    eq('期間1つ', rows_of(doc((['20261201'], [5, 2])), 1), [(('20261201',), 0, [5, 2])])
    eq('期間2つ', rows_of(doc((['/', '1'], [5])), 2), [(('/',), 1, [5])])
    eq('行が無い', rows_of({}, 2), [])

    def get(spans, metrics, dims=(), only=None):
        k = (tuple(dims), tuple(metrics), len(spans))
        return rows_of({((), (VIEWS, VISITS, 'activeUsers'), 2): doc((['0'], [30, 10, 8]), (['1'], [20, 9, 7])),
                        ((), (VIEWS, VISITS), 1): doc(([], [28, 9])),
                        (('pagePath',), (VIEWS,), 2): doc((['/', '0'], [10]), (['/events/a.html', '0'], [12]), (['/events/b.html', '0'], [6]),
                                                          (['/events/a.html', '1'], [20]), (['/contact.html', '0'], [2])),
                        (('landingPage',), (VISITS,), 2): doc((['/events/a.html', '0'], [7]), (['(not set)', '0'], [3])),
                        (('eventName', 'customEvent:role'), ('eventCount',), 2):
                            doc((['internal_click', 'near_rail', '0'], [4]), (['search', '(not set)', '0'], [3])),
                        (('sessionDefaultChannelGroup',), (VISITS,), 2): doc((['Direct', '0'], [3]), (['Organic Search', '0'], [7])),
                        (('customEvent:dest',), ('eventCount',), 2): doc((['amazon', '1'], [1])),
                        (('date',), (VIEWS, VISITS), 1): doc((['20261202'], [6, 2]), (['20261201'], [5, 2]))}[k], len(spans))
    d = traffic_doc(get, date(2026, 12, 28))
    eq('合計', d['totals'], {'views': [30, 20], 'visits': [10, 9], 'users': [8, 7]})
    eq('月', d['month'], {'month': '2026-12', 'views': 28, 'visits': 9})
    eq('頁の種類', d['pageTypes'], {'events': {'views': [18, 20], 'visits': [7, 0]}, 'top': {'views': [10, 0], 'visits': [0, 0]},
                                'other': {'views': [2, 0], 'visits': [0, 0]}})
    eq('来た道', d['channels'], {'Organic Search': [7, 0], 'Direct': [3, 0]})
    eq('押された場所', d['clicks'], {'internal_click': {'near_rail': [4, 0]}, 'search': {'': [3, 0]}})
    eq('日ごと', d['daily'], {'2026-12-01': [5, 2], '2026-12-02': [6, 2]})
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    bad = self_test()
    if bad or args.self_test:
        print('\n'.join(['traffic self-test: ' + ('OK' if not bad else 'NG')] + bad))
        return 1 if bad else 0
    key = os.environ.get('GSC_SA_KEY', '').strip()
    if not key:
        print('traffic: Secret GSC_SA_KEY が無いので取得しない(手順は docs/search-console.md)')
        return 0
    s = google_session(key, GA4_SCOPE)
    today = today_jst()
    doc = {'_note': 'GA4 の数字。scripts/traffic.py が週1回作る。[直近28日, その前の28日]。集計だけで、頁ごとの数は書かない',
           'generatedOn': today,
           **traffic_doc(lambda *a: report(s, *a), date.fromisoformat(today) - timedelta(days=3))}
    if not doc['totals']['views'][0] or not doc['month']:
        raise SystemExit('traffic: GA4 の表示が0。計測のタグか、サービスアカウントの権限を見る。前回の traffic.json は残す')
    with open(TRAFFIC, 'w', encoding='utf-8') as f:
        # 数の組は1行にまとめる
        f.write(re.sub(r'\[\s+(\d+),\s+(\d+)\s+\]', r'[\1, \2]', json.dumps(doc, ensure_ascii=False, indent=1)) + '\n')
    t = doc['totals']
    print(f"traffic: {'〜'.join(doc['range'])} 表示{t['views']} 訪問{t['visits']} 人{t['users']} / {doc['month']} / {doc['clicks']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
