#!/usr/bin/env python3
"""import-winter-lows.py — 気象庁の「過去の気象データ検索」から、観測所ごとの10年間の最低気温を集める。

    python3 scripts/import-winter-lows.py            # 集めて guides_content/winter_lows.json を書く(約920地点・30分ほど)
    python3 scripts/import-winter-lows.py --self-test

年に1度、.github/workflows/yearly-winter-lows.yml が1月下旬に走らせる。1秒に1件より速くしない。
途中で止まっても、作業用のフォルダの winter-lows.jsonl の続きから拾う。

avg は10年の年最低気温の平均、low はその10年でいちばん低い値、year はその年(同じ値なら新しい年)。
値が7年ぶんに満たない観測所(新設・欠測)と、人の住まない富士山・南鳥島は入れない。
値の後ろの「]」は資料不足の印なので使わない。「)」は準正常値で、使ってよい。
forecast は気象庁の予報(bosai)で気温を出している地点。頁の道具が、選んだ観測所にいちばん近い地点の7日間の予報を出すのに使う。
利用規約: 公共データ利用規約(第1.0版)。出典と加工した旨は頁に書いてある。
"""
import html
import json
import os
import re
import sys
import tempfile
import time
import urllib.request
from datetime import date

import sitelib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, 'guides_content', 'winter_lows.json')
CACHE = os.path.join(tempfile.gettempdir(), 'winter-lows.jsonl')
ETRN = 'https://www.data.jma.go.jp/stats/etrn'
BOSAI = 'https://www.jma.go.jp/bosai'
UA = {'User-Agent': 'Mozilla/5.0 (agave-navi.com; yearly minimum temperatures, once a year)'}
WAIT, YEARS, NEED = 1.1, 10, 7
SKIP = {'富士山', '南鳥島'}
# 北海道は地方ごとの頁に分かれている。頁の選択肢に並べる順
HOKKAIDO = ('石狩地方 空知地方 後志地方 渡島地方 檜山地方 胆振地方 日高地方 上川地方 留萌地方 宗谷地方 '
            '網走・北見・紋別地方 十勝地方 釧路地方 根室地方').split()
# 予報のファイルが別の区域にまとめられているもの(十勝は釧路・根室と、奄美は鹿児島と同じファイル)
MERGED = {'014030': '014100', '460040': '460100'}


def get(url):
    err = None
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:  # noqa: BLE001  通信の失敗は種類を問わず待って繰り返す
            err = e
            time.sleep(5 * (k + 1))
    raise err


def degmin(d, m):
    return round(int(d) + float(m) / 60, 4)


def parse_stations(page, prec, area):
    """地点の一覧の頁 → 気温を観測している現役の地点。同じ地点が2度ずつ書いてある"""
    out = {}
    for m in re.finditer(r"viewPoint\('([^)]*)'\)", page):
        a = m.group(1).split("','")
        if len(a) < 18 or a[11] == '0' or a[15] != '9999' or a[2] in SKIP:
            continue
        out[(a[0], a[1])] = {'kind': a[0], 'block': a[1], 'prec': prec, 'area': area, 'name': a[2], 'kana': a[3],
                             'lat': degmin(a[4], a[5]), 'lng': degmin(a[6], a[7])}
    return list(out.values())


def parse_years(page, kind):
    """年ごとの値の頁 → {年: 最低気温の欄の文字}。気象台(s)は気圧の列があるので2つ後ろ"""
    m = re.search(r'<table id="tablefix1".*?</table>', page, re.S)
    out = {}
    for r in re.findall(r'<tr.*?</tr>', m.group(0) if m else '', re.S):
        c = [html.unescape(re.sub(r'<[^>]+>', '', t)).strip() for t in re.findall(r'<td.*?</td>', r, re.S)]
        if len(c) > 11 and re.fullmatch(r'\d{4}', c[0]):
            out[c[0]] = c[11] if kind == 's' else c[9]
    return out


def value(s):
    m = re.fullmatch(r'(-?\d+(?:\.\d+)?)\s*\)?', (s or '').strip())
    return float(m.group(1)) if m else None


def summary(mins, last):
    v = {y: value(mins.get(str(y))) for y in range(last - YEARS + 1, last + 1)}
    v = {y: x for y, x in v.items() if x is not None}
    if len(v) < NEED:
        return None
    low = min(v.values())
    return {'avg': round(sum(v.values()) / len(v), 1), 'low': low, 'year': max(y for y, x in v.items() if x == low)}


def forecast_points(areas, table):
    prefs = list(sitelib.PREF_TO_REGION)
    out = []
    for office, xs in areas.items():
        for x in xs:
            for code in x['amedas']:
                t = table.get(code)
                if t:
                    out.append([MERGED.get(office, office), code, t['kjName'], round(degmin(*t['lat']) * 100),
                                round(degmin(*t['lon']) * 100), prefs[int(office[:2]) - 1]])
    return out


def write_lows(rows, points, last):
    prefs = list(sitelib.PREF_TO_REGION)
    short = {sitelib.PREF_FULL[p]: p for p in prefs}
    st = []
    for r in rows:
        s = summary(r['min'], last)
        if not s:
            continue
        hok = r['area'] in HOKKAIDO
        st.append((prefs.index('北海道' if hok else short[r['area']]), HOKKAIDO.index(r['area']) if hok else -1, r['kana'],
                   {'pref': '北海道' if hok else short[r['area']], **({'area': r['area']} if hok else {}), 'name': r['name'],
                    'lat': round(r['lat'], 2), 'lng': round(r['lng'], 2), **s}))
    st.sort(key=lambda x: x[:3])
    head = {'_note': '気象庁「過去の気象データ検索」の年ごとの最低気温から作った。avg は10年の平均、low は10年でいちばん低い値、year はその年。'
                     'scripts/import-winter-lows.py が書く。手で直さない',
            'source': ETRN + '/index.php', 'years': [last - YEARS + 1, last]}
    line = lambda xs: ',\n'.join('  ' + json.dumps(x, ensure_ascii=False) for x in xs)  # noqa: E731
    with open(OUT, 'w', encoding='utf-8') as f:
        f.write(json.dumps(head, ensure_ascii=False, indent=1)[:-2]
                + ',\n "stations": [\n' + line(x[3] for x in st) + '\n ],\n "forecast": [\n' + line(points) + '\n ]\n}\n')
    print(f'winter_lows.json: {len(st)}地点({len(rows) - len(st)}地点は{NEED}年ぶんに満たない)、予報の地点{len(points)}')


def main():
    last = date.fromisoformat(sitelib.today_jst()).year - 1
    top = get(ETRN + '/select/prefecture00.php')
    precs = dict((b, a) for a, b in re.findall(r'<area[^>]*alt="([^"]+)"[^>]*href="[^"]*prec_no=(\d+)', top))
    todo = []
    for no, area in precs.items():
        if no != '99':   # 南極
            todo += parse_stations(get(f'{ETRN}/select/prefecture.php?prec_no={no}&block_no=&year=&month=&day=&view='), no, area)
            time.sleep(WAIT)
    print(f'気温の観測所 {len(todo)}', flush=True)
    done = {}
    if os.path.exists(CACHE):
        with open(CACHE, encoding='utf-8') as f:
            done = {(d['prec'], d['block']): d for d in map(json.loads, f)}
    with open(CACHE, 'a', encoding='utf-8') as f:
        for n, x in enumerate(todo):
            if (x['prec'], x['block']) in done:
                continue
            page = get(f"{ETRN}/view/annually_{x['kind']}.php?prec_no={x['prec']}&block_no={x['block']}&year=&month=&day=&view=")
            d = {**x, 'min': parse_years(page, x['kind'])}
            done[(x['prec'], x['block'])] = d
            f.write(json.dumps(d, ensure_ascii=False) + '\n')
            f.flush()
            if n % 100 == 0:
                print(n, x['area'], x['name'], flush=True)
            time.sleep(WAIT)
    points = forecast_points(json.loads(get(BOSAI + '/forecast/const/forecast_area.json')),
                             json.loads(get(BOSAI + '/amedas/const/amedastable.json')))
    write_lows([done[(x['prec'], x['block'])] for x in todo], points, last)


def _self_test_lows():
    bad = []
    p = ("viewPoint('a','1002','練馬','ネリマ','35','44.3','139','35.5','50','1','1','1','2','0','1','9999','99','99','','','','','')"
         "viewPoint('a','0367','調布','チョウフ','35','40.1','139','31.8','41','1','0','0','0','0','0','1976','12','13','','','','','')"
         "viewPoint('s','47639','富士山','フジサン','35','21.6','138','43.6','3775.1','1','1','1','1','1','1','9999','99','99','','','','','')")
    got = parse_stations(p + p, '44', '東京都')
    if [g['name'] for g in got] != ['練馬'] or got[0]['lat'] != 35.7383:
        bad.append(('観測所', got))
    row = lambda y, n, v: '<tr><td>%s</td>%s<td>%s</td><td>x</td><td>x</td></tr>' % (y, '<td>1</td>' * n, v)  # noqa: E731
    a = parse_years('<table id="tablefix1" class="data2_s">' + row(2018, 8, '-7.0') + '</table>', 'a')
    s = parse_years('<table id="tablefix1" class="data2_s">' + row(2018, 10, '-4.0') + '</table>', 's')
    if a != {'2018': '-7.0'} or s != {'2018': '-4.0'}:
        bad.append(('年の値', a, s))
    for v, want in (('-7.0', -7.0), ('-4.8 ]', None), ('-3.2 )', -3.2), ('///', None), ('', None), ('0.5', .5)):
        if value(v) != want:
            bad.append(('値', v, value(v)))
    ten = {str(y): v for y, v in zip(range(2016, 2026), ('-4.2 -4.7 -7.0 -2.5 -3.4 -4.3 -4.7 -5.6 -3.4 -3.8').split())}
    if summary(ten, 2025) != {'avg': -4.4, 'low': -7.0, 'year': 2018}:
        bad.append(('まとめ', summary(ten, 2025)))
    if summary({k: v for k, v in ten.items() if k > '2019'}, 2025) is not None:
        bad.append('7年に満たない観測所が残った')
    return bad


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        b = _self_test_lows()
        print('OK' if not b else b)
        sys.exit(1 if b else 0)
    main()
