#!/usr/bin/env python3
"""
venue-geo.py — 会場の場所と最寄り駅の台帳 scripts/venue-geo.json を作る

  python3 scripts/venue-geo.py                     足りない会場だけ調べる(build-all.sh から毎回)
  python3 scripts/venue-geo.py --all               1回の上限なしで調べる
  python3 scripts/venue-geo.py --all --retry       代表点しか分からなかった会場を、日数を待たずに引き直す
  python3 scripts/venue-geo.py --stations <N02 zip>  駅の表 scripts/stations.json を作り直す
  python3 scripts/venue-geo.py --self-test

2026-12-31 まで会場の場所を持っていなかった。マップは全部の回を県庁所在地のまわりにばらまいていて、
回の頁のアクセスの欄は、これからの247回のうち1回にしか無かった。

場所の決め方(level):
  hand   人が確かめて書いた値。上書きしない
  block  番地まである住所を国土地理院の住所検索で引き、番地まで合ったもの
  place  会場の名前を OpenStreetMap(Nominatim)で引き、同じ市にあって名前が合ったもの
  chome / town / city  丁目・町・市の代表点。マップには「およその位置」として出し、駅までの距離には使わない
どれも決まらない会場は載せない(次のビルドでまた引く)。回線が無いときは何も変えずに終わる。

最寄り駅は、国土数値情報(鉄道データ N02。CC BY 4.0)の駅から直線距離を計算する。
出典は about.html(掲載の考え方)とマップの頁に書いてある。
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVENTS = os.path.join(ROOT, 'events.json')
OUT = os.path.join(ROOT, 'scripts', 'venue-geo.json')
STATIONS = os.path.join(ROOT, 'scripts', 'stations.json')
GEO_NOTE = ('会場の場所と最寄り駅。scripts/venue-geo.py がビルドのたびに足りない会場だけ調べて足す。'
        '間違いを直すときは lat / lng を書き、level を hand にする(上書きされない)')
UA = {'User-Agent': 'agave-navi.com venue lookup (https://agave-navi.com/contact.html)'}
MAX_LOOKUPS = 40      # 1回のビルドで引く会場の数。普段の新しい会場は1日10か所ほど
RETRY_DAYS = 45       # 代表点しか分からなかった会場を、また引くまでの日数
RECENT_DAYS = 60        # 終わった回の会場を新しく引くのは、この日数まで
EXACT = ('hand', 'block', 'place')
LEVELS = EXACT + ('chome', 'town', 'city')
STATION_KM = 10       # これより遠い駅は書かない(離島や、車でしか行かない場所)

_PREF = r'(?:北海道|東京都|京都府|大阪府|[^\s\d]{2,3}県)'
_KANJI = {c: i for i, c in enumerate('〇一二三四五六七八九')}
# 会場の中の部屋や階。施設の名前だけにして引く
_ROOM = re.compile(r'(?:第?\d+\s*(?:階|F|会議室|展示場|展示室|展示館)|[大中小]ホール|イベントホール|展示ホール|総合展示館|'
                   r'小展示場|特設会場|[A-Z]?駐車場|[東西南北]館|正面玄関|屋上|芝生広場|イベント広場).*$')
# 名前が合っていても会場そのものではない物。ほかに無ければ使う(会場の前にある)
_BESIDE = {'bus_stop', 'bicycle_rental', 'motorway_junction', 'parking', 'taxi', 'platform'}


# ---- 住所 ----

def _digits(s):
    """丁目・条などの漢数字を数字にする。「七丁目」「第十地割」"""
    def f(m):
        t = m.group(1)
        if '十' in t:
            a, b = t.split('十', 1)
            n = (_KANJI.get(a, 1) if a else 1) * 10 + (_KANJI.get(b, 0) if b else 0)
        else:
            n = int(''.join(str(_KANJI[c]) for c in t))
        return f'{n}{m.group(2)}'
    return re.sub(r'([〇一二三四五六七八九十]+)(丁目|条|番地|番|号|地割)', f, s)


def norm_addr(s):
    """住所の比べ方。郡・大字・「ケ」と「ヶ」・番地の書き方の違いを消す"""
    s = _digits(unicodedata.normalize('NFKC', s or ''))
    s = re.sub(r'〒?\d{3}-\d{4}|\s+', '', s)
    s = re.sub(rf'^({_PREF})[^市区町村\d]{{1,5}}郡', r'\1', s)
    s = re.sub(r'大字|字', '', s)
    s = re.sub(r'[ケヶがガヵ]', 'ヶ', s)
    s = re.sub(r'[ノ之の]', 'ノ', s)
    s = re.sub(r'丁目|番地|番|号|第|地割|[-−ー‐–ノ](?=\d)', '-', s)
    return re.sub(r'-+', '-', s).rstrip('-')


def pick_address(addr, found):
    """住所検索の答えから (level, 緯度, 経度, 題)。found は [(題, 緯度, 経度)]。合わなければ None"""
    a = norm_addr(re.split(r'[ \u3000]', addr)[0])
    best = None
    for title, la, lo in found:
        n = norm_addr(title)
        if not re.match(_PREF, a):           # 「大阪市中央区…」のように県の無い住所
            n = re.sub(rf'^{_PREF}', '', n)
        numbered = bool(re.search(r'番|号', title))
        if not (a == n or a.startswith(n + '-') or (not numbered and a.startswith(n))):
            continue
        if numbered:
            lv = 'block'
        elif '丁目' in title:
            lv = 'chome'
        else:
            rest = re.sub(rf'^{_PREF}', '', n)
            rest = re.sub(r'^[^市区町村]+[市区町村](?:[^市区町村]{1,4}区)?', '', rest, count=1)
            lv = 'town' if rest else 'city'
        if best is None or LEVELS.index(lv) < LEVELS.index(best[0]):
            best = (lv, la, lo, title)
    return best


def city_of(addr):
    """住所の市・区・町・村。「広島県福山市御幸町…」→ 福山市。県だけなら空"""
    s = re.sub(rf'^{_PREF}', '', unicodedata.normalize('NFKC', addr or '').strip())
    s = re.sub(r'^[^市区町村\d]{1,5}郡', '', s)
    m = re.match(r'([^\s\d]{1,6}?[市区町村])', s)
    return m.group(1) if m else ''


# ---- 名前 ----

def _name(s):
    return re.sub(r'[\s・（）()「」『』!！&＆\-ー]', '', unicodedata.normalize('NFKC', s or '')).lower()


def name_queries(venue, addr=''):
    """会場の名前から、引く言葉を広い順に。部屋や階を落とし、後ろの言葉から1つずつ外す"""
    base = unicodedata.normalize('NFKC', venue)
    inner = re.findall(r'\(([^()]+)\)', base)
    words = re.sub(r'\([^()]*\)', ' ', base).split()
    out = [' '.join(words[:n]) for n in range(len(words), 0, -1)] + inner
    out += [_ROOM.sub('', w).strip() for w in list(out)]
    city = city_of(addr)
    out += [w[len(city):] for w in list(out) if city and w.startswith(city)]
    seen, res = set(), []
    for w in out:
        if len(_name(w)) >= 4 and w not in seen and w != city:
            seen.add(w)
            res.append(w)
    return res[:5]


def pick_place(query, addr, pref, found):
    """名前で引いた答えから (緯度, 経度, 名前)。found は [(名前, 種類, 住所の並び, 緯度, 経度)]。
    同じ市(市が分からなければ同じ県)にあり、名前が合うものだけ"""
    q, city = _name(query), city_of(addr)
    beside = None
    for name, kind, where, la, lo in found:
        n = _name(name)
        if not n or not (n == q or q in n or (n in q and len(n) >= 4 and len(n) * 2 >= len(q))):
            continue
        if (city and city not in where) or (not city and pref and pref not in where):
            continue
        if kind not in _BESIDE:
            return (la, lo, name)
        beside = beside or (la, lo, name)
    return beside


# ---- 駅 ----

def km(la1, lo1, la2, lo2):
    return sitelib.km_between({'lat': la1, 'lng': lo1}, {'lat': la2, 'lng': lo2})


def near_stations(la, lo, rows):
    """近い駅を2つまで [[名前, km, 路面電車か]]。2つ目は歩ける近さの鉄道の駅で、路線の多い駅を少し優先する。
    サンシャインシティなら、すぐ隣の停留場ではなく池袋駅"""
    near = sorted((km(la, lo, r[1], r[2]), r[0], r[3], r[4]) for r in rows
                  if abs(r[1] - la) < 0.2 and abs(r[2] - lo) < 0.25)
    near = [x for x in near if x[0] <= STATION_KM]
    if not near:
        return []
    first = near[0]
    # 駅のすぐ前の会場に、1駅先を並べない(町田パリオに相模大野駅)
    limit = 0 if first[0] > 2 else 1.5 if first[2] else min(max(0.9, first[0] * 2.2), first[0] + 0.8)
    second = min((x for x in near[1:] if x[1] != first[1] and x[0] <= limit and not x[2]),
                 key=lambda x: x[0] - 0.15 * min(x[3] - 1, 4), default=None)
    return [[x[1], round(x[0], 2), x[2]] for x in ([first, second] if second else [first])]


def build_stations(path):
    """国土数値情報の鉄道データ(N02)から、同じ駅のまとまりごとに1行。ケーブルカーは入れない"""
    import zipfile
    z = zipfile.ZipFile(path)
    name = next(n for n in z.namelist() if n.startswith('UTF-8/') and n.endswith('_Station.geojson'))
    tram_ops = ('とさでん交通', '阪堺電気軌道', '東京都', '長崎電気軌道', '広島電鉄', '宇都宮ライトレール', '万葉線',
                '函館市', '鹿児島市', '富山地方鉄道', '豊橋鉄道', '伊予鉄道', '一般社団法人札幌市交通事業振興公社',
                '岡山電気軌道', '熊本市', '福井鉄道')
    groups = {}
    for f in json.loads(z.read(name))['features']:
        p = f['properties']
        if p['N02_001'] == '13':
            continue
        c = f['geometry']['coordinates']
        g = groups.setdefault((p['N02_005'], p['N02_005g']), {'pts': [], 'tram': True, 'lines': set()})
        g['lines'].add((p['N02_004'], p['N02_003']))
        g['pts'].append((sum(x[1] for x in c) / len(c), sum(x[0] for x in c) / len(c)))
        g['tram'] = g['tram'] and p['N02_001'] == '21' and p['N02_004'] in tram_ops
    rows = sorted([n, round(sum(a for a, _ in g['pts']) / len(g['pts']), 5),
                   round(sum(b for _, b in g['pts']) / len(g['pts']), 5), int(g['tram']), len(g['lines'])]
                  for (n, _), g in groups.items())
    with open(STATIONS, 'w', encoding='utf-8') as f:
        f.write('{"_note": "駅の場所。[名前, 緯度, 経度, 路面電車か, 路線の数]。「国土数値情報(鉄道データ)」(国土交通省、CC BY 4.0)を'
                '加工して作成。scripts/venue-geo.py --stations で作り直す",\n "source": "%s",\n "rows": [\n' % os.path.basename(name))
        f.write(',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in rows))
        f.write('\n]}\n')
    print(f'stations.json: {len(rows)}駅')


# ---- 調べる ----

def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.loads(r.read())


def ask_address(addr):
    q = re.split(r'[ \u3000]', addr)[0]
    d = _get('https://msearch.gsi.go.jp/address-search/AddressSearch?q=' + urllib.parse.quote(q))
    time.sleep(0.3)
    return [(x['properties']['title'], x['geometry']['coordinates'][1], x['geometry']['coordinates'][0]) for x in d[:6]]


def ask_name(name, pref):
    d = _get('https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(
        {'q': f'{name} {pref}'.strip(), 'format': 'jsonv2', 'countrycodes': 'jp', 'accept-language': 'ja', 'limit': 5}))
    time.sleep(1.2)
    return [(x.get('name') or '', x.get('type') or '', x['display_name'], float(x['lat']), float(x['lon'])) for x in d]


def look_up(venue, addr, pref):
    """会場1つの場所 {'level', 'lat', 'lng', 'as'}。as は合った住所か施設の名前。決まらなければ None"""
    keys = ('level', 'lat', 'lng', 'as')
    rough = None
    if re.search(r'\d|丁目', addr):
        got = pick_address(addr, ask_address(addr))
        if got and got[0] == 'block':
            return dict(zip(keys, got))
        rough = got
    # 市の名前を添えて引き、駄目なら県で引く(「明石公園 兵庫」では公園の中の図書館しか出ない)
    names, city = name_queries(venue, addr), city_of(addr)
    for q, near in [(n, city or pref) for n in names] + ([(names[-1], pref)] if city and names else []):
        got = pick_place(q, addr, pref, ask_name(q, near))
        if got:
            return dict(zip(keys, ('place',) + got))
    if not rough and addr:
        rough = pick_address(addr, ask_address(addr))
    return dict(zip(keys, rough)) if rough else None


def wanted(events, today):
    """調べる会場 {鍵: (名前, 住所, 県)}。これからの回・終わって間もない回・2回以上使われた会場"""
    from datetime import date, timedelta
    since = (date.fromisoformat(today) - timedelta(days=RECENT_DAYS)).isoformat()
    book = {}
    for ev in events:
        venue, addr = sitelib.split_venue(ev)
        if not venue or sitelib.is_vague_venue(venue) or sitelib.is_cancelled(ev):
            continue
        r = book.setdefault(sitelib.venue_id(ev, venue), {'venue': venue, 'addr': '', 'pref': ev.get('prefecture') or '',
                                                          'n': 0, 'last': ''})
        r['n'] += 1
        r['last'] = max(r['last'], ev.get('dateEnd') or ev.get('date') or '')
        if (bool(re.search(r'\d', addr)), len(addr)) > (bool(re.search(r'\d', r['addr'])), len(r['addr'])):
            r['addr'] = addr
        if len(venue) < len(r['venue']):
            r['venue'] = venue
    out = {k: r for k, r in book.items() if r['last'] >= since or r['n'] >= 2}
    return dict(sorted(out.items(), key=lambda kv: kv[1]['last'], reverse=True)), book


def stale(rec, want, today):
    """引き直すか。住所が変わった、または代表点のまま日が経った"""
    from datetime import date
    if rec is None:
        return True
    if rec.get('level') == 'hand':
        return False
    if rec.get('addr') != want['addr']:
        return True
    if rec.get('level') in EXACT:
        return False
    return (date.fromisoformat(today) - date.fromisoformat(rec.get('triedOn') or '2026-01-01')).days >= RETRY_DAYS


def main():
    if '--self-test' in sys.argv:
        return check_rules()
    if '--stations' in sys.argv:
        return build_stations(sys.argv[sys.argv.index('--stations') + 1])
    with open(EVENTS, encoding='utf-8') as f:
        events = json.load(f)
    sitelib.load_venue_addresses(events)
    today = sitelib.today_jst()
    old = sitelib.venue_geo()
    before = json.dumps(old, ensure_ascii=False, sort_keys=True)
    want, known = wanted(events, today)
    # 回が1つも無くなった会場は消す
    book = {k: v for k, v in old.items() if k in known}
    retry = '--retry' in sys.argv
    todo = [k for k in want if stale(book.get(k), want[k], today) or (retry and book[k]['level'] not in EXACT)]
    limit = len(todo) if '--all' in sys.argv else MAX_LOOKUPS
    done = failed = 0
    for k in todo[:limit]:
        w = want[k]
        try:
            got = look_up(w['venue'], w['addr'], w['pref'])
        except Exception as e:      # 回線が無い・相手が落ちている。次のビルドでまた引く
            failed += 1
            print(f'venue-geo: {k}: {type(e).__name__} {str(e)[:80]}', file=sys.stderr)
            if failed >= 3:
                break
            continue
        rec = {'addr': w['addr'], 'level': 'none', 'triedOn': today}
        if got and not (k in book and book[k].get('addr') == w['addr'] and book[k].get('lat')
                        and LEVELS.index(got['level']) > LEVELS.index(book[k]['level'])):
            rec.update(level=got['level'], lat=round(got['lat'], 5), lng=round(got['lng'], 5))
            rec['as'] = got['as']
        book[k] = rec
        done += 1
    with open(STATIONS, encoding='utf-8') as f:
        stations = json.load(f)
    for rec in book.values():
        near = (near_stations(rec['lat'], rec['lng'], stations['rows'])
                if rec.get('level') in EXACT and rec.get('lat') else [])
        rec.pop('st', None)
        if near:
            rec['st'] = near
    if json.dumps(book, ensure_ascii=False, sort_keys=True) != before:
        with open(OUT, 'w', encoding='utf-8') as f:
            f.write('{"_note": %s,\n "venues": {\n' % json.dumps(GEO_NOTE, ensure_ascii=False))
            f.write(',\n'.join(f'  {json.dumps(k, ensure_ascii=False)}: {json.dumps(book[k], ensure_ascii=False)}'
                               for k in sorted(book)))
            f.write('\n}}\n')
    from collections import Counter
    c = Counter(r.get('level') for r in book.values())
    print(f'venue-geo: 会場 {len(book)} ({", ".join(f"{k} {n}" for k, n in c.most_common())}) '
          f'今回引いた {done} / 残り {max(0, len(todo) - done)}')


def check_rules():
    bad = []

    def eq(what, got, want):
        if got != want:
            bad.append((what, got, want))
    eq('漢数字', norm_addr('東京都品川区西五反田七丁目２２番１７号'), norm_addr('東京都品川区西五反田7-22-17'))
    eq('郡と大字', norm_addr('群馬県中之条町西中之条１３５番地'), norm_addr('群馬県吾妻郡中之条町大字西中之条135'))
    p = lambda a, *t: (pick_address(a, [(x, 1.0, 2.0) for x in t]) or ('',))[0]   # noqa: E731
    eq('番地まで', p('愛知県刈谷市相生町1丁目1番地6', '愛知県刈谷市相生町一丁目１番地'), 'block')
    eq('号まで', p('大阪市中央区久太郎町1-2-27', '大阪府大阪市中央区久太郎町一丁目２番２７号'), 'block')
    eq('番地が違う', p('愛媛県新居浜市船木甲5434-1', '愛媛県新居浜市船木甲２９７１番地'), '')
    eq('番地の頭だけ同じ', p('愛媛県新居浜市船木29710', '愛媛県新居浜市船木２９７１番地'), '')
    eq('町まで', p('大分県大分市本神崎1204', '大分県大分市本神崎'), 'town')
    eq('別の町', p('滋賀県近江八幡市西ノ庄町1246-1', '滋賀県近江八幡市西元町'), '')
    eq('市だけ', p('長野県諏訪郡原村17217-118', '長野県諏訪郡原村'), 'city')
    eq('政令市の区だけ', p('東京都港区 ガーデンプラザA', '東京都港区'), 'city')
    eq('市', [city_of(x) for x in ('広島県福山市御幸町1', '奈良県北葛城郡広陵町', '東京都港区', '広島県', '大阪市鶴見区')],
       ['福山市', '広陵町', '港区', '', '大阪市'])
    eq('引く言葉', name_queries('長崎新聞文化ホール アストピア 展示ホール', '長崎県長崎市')[:3],
       ['長崎新聞文化ホール アストピア 展示ホール', '長崎新聞文化ホール アストピア', '長崎新聞文化ホール'])
    eq('市の名前を外す', '亀城プラザ' in name_queries('土浦市亀城プラザ', '茨城県土浦市'), True)
    f = [('前橋公園', 'bus_stop', '前橋公園, 前橋市, 群馬県', 1, 1), ('前橋公園', 'park', '前橋公園, 前橋市, 群馬県', 2, 2)]
    eq('会場そのものを先に', pick_place('前橋公園', '群馬県前橋市', '群馬', f)[:2], (2, 2))
    eq('ほかに無ければ前の停留所', pick_place('前橋公園', '群馬県前橋市', '群馬', f[:1])[:2], (1, 1))
    eq('別の市', pick_place('イズミヤ広陵', '奈良県北葛城郡広陵町', '奈良', [('イズミヤ広陵', 'shop', '大和高田市, 奈良県', 1, 1)]), None)
    eq('別の施設', pick_place('啓芳園', '', '静岡', [('御前崎市消防本部', 'fire_station', '牧之原市, 静岡県', 1, 1)]), None)
    eq('距離', round(km(35.6812, 139.7671, 35.6896, 139.7006), 1), 6.1)       # 東京駅と新宿駅
    rows = [['五反田', 35.6262, 139.7236, 0, 3], ['大崎広小路', 35.6243, 139.7219, 0, 1], ['遠い', 35.70, 139.72, 0, 9]]
    eq('近い駅', [s[0] for s in near_stations(35.6214, 139.7196, rows)], ['大崎広小路', '五反田'])
    eq('路面電車の次は鉄道', [s[0] for s in near_stations(35.0, 135.0, [['停A', 35.001, 135.0, 1, 1], ['停B', 35.002, 135.0, 1, 1],
                                                          ['駅C', 35.009, 135.0, 0, 1]])], ['停A', '駅C'])
    eq('すぐ前の駅だけ', [s[0] for s in near_stations(35.0, 135.0, [['前', 35.001, 135.0, 0, 1], ['隣', 35.012, 135.0, 0, 3]])], ['前'])
    eq('大きい駅を少し優先', [s[0] for s in near_stations(35.0, 135.0, [['A', 35.001, 135.0, 0, 1], ['B', 35.005, 135.0, 0, 1],
                                                          ['大', 35.007, 135.0, 0, 6]])], ['A', '大'])
    eq('離島', near_stations(24.34, 124.15, rows), [])
    if bad:
        for b in bad:
            print('NG', b)
        raise SystemExit(1)
    print('venue-geo: self-test ok')


if __name__ == '__main__':
    main()
