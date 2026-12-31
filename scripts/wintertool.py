#!/usr/bin/env python3
"""wintertool.py — 「地植えできる地域と品種」の頁の道具。地域を選ぶと品種が、品種を選ぶと地域が分かれて出る。

元の数字:
  guides_content/winter_lows.json    全国の観測所の、10年間の最低気温(import-winter-lows.py が気象庁の値から作る)
  guides_content/*_hardiness.json    耐寒リスト(import-hardiness.py が書く)。winter は練馬での実際の置き場

分け方(place)。土台は練馬での実際の置き場で、練馬より暖かい地点ではそれをそのまま使い、寒い地点では耐寒温度で決める。
  out    地植えできる           練馬で雨ざらしの品種。耐寒温度が、10年でいちばん冷えた夜の気温以下
  eave   軒下なら外に置ける     練馬で軒下の品種と、室内の品種のうち雨に弱いもの。温度の決め方は同じ
  cover  寒い夜だけ覆う         例年の一番の冷え込みには耐えるが、10年でいちばん冷えた夜には足りない。
                                練馬で不織布をかけている品種は、最低気温が -3度を下回る地点ではここ
  in     冬は室内に入れる       例年の一番の冷え込みに耐えない
練馬で室内に入れている品種は、枯れる温度より手前で葉が傷むので、耐寒温度の1段(2.8度)上を境にする
(チタノタは -6.7度の品種だが、-5度を下回ると葉の縁が焼ける)。

共有に出す横長の画像は --share で作る(images/agave-outdoor-map.jpg)。

既定の表示(練馬とチタノタ)は HTML に書いておき、選び直した分だけ winter-tool.js が同じ規則で描き直す。
分け方と地図の座標は、このファイルと winter-tool.js の両方にある。--self-test が2つを突き合わせる。
"""
import json
import os
import subprocess
import sys

import sitelib
from sitelib import html_escape

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(REPO, 'guides_content')
JS_FILE = os.path.join(REPO, 'winter-tool.js')

HOME = ('東京', '練馬')
FIRST = 'チタノタ・オテロイ'
PLACES = (('out', '地植えできる'), ('eave', '軒下なら外に置ける'), ('cover', '寒い夜だけ覆う'), ('in', '冬は室内に入れる'))
SHARE = '/images/agave-outdoor-map.jpg'
CLASS = {'屋外余裕': 0, '屋外不織布': 1, '屋外軒下': 2, '室内': 3}
STEP, CLOTH_AT = 2.8, -3.0
LISTS = (('a', 'アガベ', 'agave_hardiness'), ('b', '多肉・塊根・サボテン', 'plants_hardiness'))
CAPITALS = ('札幌 青森 盛岡 仙台 秋田 山形 福島 水戸 宇都宮 前橋 さいたま 千葉 東京 横浜 新潟 富山 金沢 福井 甲府 長野 岐阜 静岡 '
            '名古屋 津 大津 京都 大阪 神戸 奈良 和歌山 鳥取 松江 岡山 広島 山口 徳島 高松 松山 高知 福岡 佐賀 長崎 熊本 大分 '
            '宮崎 鹿児島 那覇').split()

# 地図の座標。南西諸島は左上の枠に置く。小笠原は地図に出さない
W, H = 360, 400
SCALE = 25.6


def xy(lat, lng):
    if lat < 30 and lng < 132:
        return round(8 + (lng - 122.8) * 0.89 * 21.5, 1), round(10 + (30 - lat) * 21.5, 1)
    if lat < 30:
        return None
    return round(4 + (lng - 128.5) * 0.793 * SCALE, 1), round(4 + (45.7 - lat) * SCALE, 1)


def place(c, cls, rain_ok, s, home):
    warm = s['low'] >= home['low'] and s['avg'] >= home['avg']
    if cls == 3:
        lim = round(c + STEP, 1)
        return ('out' if rain_ok else 'eave') if lim <= s['low'] else 'cover' if lim <= s['avg'] else 'in'
    if cls == 1:
        return 'out' if s['low'] >= CLOTH_AT else 'cover' if warm or c <= s['avg'] else 'in'
    if warm or c <= s['low']:
        return 'out' if cls == 0 else 'eave'
    return 'cover' if c <= s['avg'] else 'in'


def place_row(r, s, home):
    return place(r['c'], CLASS[r['winter']], r['rain'] in ('〇', '◎'), s, home)


def content_json(name):
    with open(os.path.join(CONTENT, name + '.json'), encoding='utf-8') as f:
        return json.load(f)


def deg(c):
    return ('−' if c < 0 else '') + f'{abs(c):.1f}℃'


def label(r):
    names = r['names']
    if r.get('species') and len(names) > 3:
        return f"{r['species']}({len(names)}品種)"
    return '、'.join(names)


def tables():
    st = content_json('winter_lows')['stations']
    kinds = {k: content_json(f)['rows'] for k, _, f in LISTS}
    return st, kinds


def counts(rows, s, home):
    n = {k: 0 for k, _ in PLACES}
    for r in rows:
        n[place_row(r, s, home)] += len(r['names'])
    return n


def groups_html(rows, s, home):
    """置き場ごとに、耐寒温度の低い順。同じ温度の品種は1行に並べる"""
    out = []
    n = counts(rows, s, home)
    for key, name in PLACES:
        by = {}
        for r in rows:
            if place_row(r, s, home) == key:
                by.setdefault(r['c'], []).append(html_escape(label(r)))
        lines = ''.join(f'<div><dt>{deg(c)}</dt><dd>{"、".join(by[c])}</dd></div>' for c in sorted(by))
        out.append(f'<details class="wt-g wt-{key}"{" open" if key == "out" else ""}><summary><b>{name}</b>'
                   f'<span>{n[key]}品種</span></summary>'
                   + (f'<dl>{lines}</dl>' if lines else '<p>当てはまる品種はありません</p>') + '</details>')
    return ''.join(out)


def dots(st, r, home):
    d = {k: [] for k, _ in PLACES}
    for s in st:
        p = xy(s['lat'], s['lng'])
        if p:
            d[place_row(r, s, home)].append(f'M{p[0]:g} {p[1]:g}h0')
    return {k: ''.join(v) for k, v in d.items()}


def outline():
    out = []
    for ring in content_json('japan_outline')['rings']:
        south = sum(y for _, y in ring) / len(ring) < 30
        pts = []
        for lng, lat in ring:
            if south != (lat < 30 and lng < 132):
                continue
            pts.append(xy(lat, lng))
        if len(pts) > 3:
            out.append('M' + 'L'.join(f'{x:g} {y:g}' for x, y in pts) + 'Z')
    return ''.join(out)


def find(st, pref, name):
    return next(s for s in st if s['pref'] == pref and s['name'] == name)


def data_json(st, kinds):
    prefs = list(sitelib.PREF_TO_REGION)
    areas = []
    for s in st:
        if s.get('area') and s['area'] not in areas:
            areas.append(s['area'])
    names = []
    for i, r in enumerate(kinds['a']):
        names += [[n, i] for n in r['names']]
    d = {'p': [[sitelib.PREF_FULL[p], sitelib.pref_slug(p)] for p in prefs], 'ar': areas,
         's': [[s['name'], prefs.index(s['pref']), round(s['lat'] * 100), round(s['lng'] * 100),
                round(s['avg'] * 10), round(s['low'] * 10), s['year'] - 2000]
               + ([areas.index(s['area'])] if s.get('area') else []) for s in st],
         'v': {k: [[label(r), round(r['c'] * 10), CLASS[r['winter']], 1 if r['rain'] in ('〇', '◎') else 0, len(r['names'])]
                   for r in rows] for k, rows in kinds.items()},
         'n': names, 'home': st.index(find(st, *HOME)), 'cap': CAPITALS,
         'f': [f[:5] + [prefs.index(f[5])] for f in content_json('winter_lows')['forecast']]}
    return json.dumps(d, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')


def picker_html():
    st, kinds = tables()
    s = find(st, *HOME)
    prefs = [p for p in sitelib.PREF_TO_REGION if any(x['pref'] == p for x in st)]
    popt = ''.join(f'<option{" selected" if p == HOME[0] else ""}>{sitelib.PREF_FULL[p]}</option>' for p in prefs)
    sopt = ''.join(f'<option{" selected" if x is s else ""}>{html_escape(x["name"])}</option>'
                   for x in st if x['pref'] == HOME[0])
    tabs = ''.join(f'<button type="button" data-kind="{k}" aria-pressed="{"true" if k == "a" else "false"}">{n}</button>'
                   for k, n, _ in LISTS)
    return (f'<div class="wt" id="wt">'
            f'<div class="wt-pick"><label>都道府県<select id="wt-pref">{popt}</select></label>'
            f'<label>観測所<select id="wt-st">{sopt}</select></label>'
            f'<button type="button" id="wt-geo" hidden>現在地から選ぶ</button></div>'
            f'<dl class="wt-nums"><div><dt>10年でいちばん冷えた夜<small id="wt-year">{s["year"]}年</small></dt>'
            f'<dd id="wt-low">{deg(s["low"])}</dd></div>'
            f'<div><dt>例年の一番の冷え込み</dt><dd id="wt-avg">{deg(s["avg"])}</dd></div></dl>'
            f'<div class="wt-week" id="wt-week" hidden></div>'
            f'<div class="wt-tabs">{tabs}</div>'
            f'<div id="wt-gs">{groups_html(kinds["a"], s, s)}</div>'
            f'<a class="wt-ev" id="wt-ev" href="/pref/{sitelib.pref_slug(HOME[0])}/">{sitelib.PREF_FULL[HOME[0]]}の植物イベント</a>'
            f'</div>')


def map_html():
    st, kinds = tables()
    first = next(r for r in kinds['a'] if r.get('species') == FIRST)
    home = find(st, *HOME)
    d = dots(st, first, home)
    n = {k: sum(1 for s in st if place_row(first, s, home) == k) for k, _ in PLACES}
    opts = f'<option value="{kinds["a"].index(first)}">{FIRST}</option>'
    paths = ''.join(f'<path class="wt-d wt-{k}" d="{d[k]}"/>' for k in ('in', 'cover', 'eave', 'out'))
    legend = ''.join(f'<li class="wt-{k}"{"" if n[k] else " hidden"}><b>{name}</b><span id="wt-n-{k}">{n[k]}地点</span></li>'
                     for k, name in PLACES)
    hx, hy = xy(home['lat'], home['lng'])
    here = dict(PLACES)[place_row(first, home, home)]
    return (f'<div class="wt" id="wt-map"><label class="wt-one">品種<select id="wt-var">{opts}</select></label>'
            f'<p class="wt-say" id="wt-say">{FIRST}({deg(first["c"])})は、練馬では「{here}」</p>'
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="全国の観測所を、冬の置き場ごとに色分けした地図">'
            f'<path class="wt-land" d="{outline()}"/><path class="wt-inset" d="M0 146H176L196 126V0"/>{paths}'
            f'<circle class="wt-here" id="wt-here" cx="{hx:g}" cy="{hy:g}" r="6"/></svg>'
            f'<ul class="wt-legend">{legend}</ul></div>'
            f'<script type="application/json" id="wt-data">{data_json(st, kinds)}</script>'
            f'<script src="../winter-tool.js?v={sitelib.JS_VERSION}" defer></script>')


TOOL_CSS = '''
.wt{border:1px solid #e3e3df;border-radius:10px;padding:1rem;margin:1rem 0 1.4rem;font-size:.95rem;line-height:1.6}
.wt select,.wt button{font:inherit;color:#1a1a1a;background:#fff;border:1px solid #c9c9c4;border-radius:8px;min-height:44px}
.wt select{display:block;width:100%;padding:0 .7rem;margin-top:.2rem;font-size:16px}
.wt select:focus-visible,.wt button:focus-visible,.wt summary:focus-visible{outline:2px solid #111;outline-offset:2px}
.wt label{font-size:.8rem;color:#666;font-weight:600}
.wt-pick{display:grid;grid-template-columns:1fr 1fr;gap:.7rem}
.wt-pick button{grid-column:1/-1;font-size:.9rem;font-weight:600}
.wt .wt-nums{display:grid;grid-template-columns:1fr 1fr;gap:.7rem;margin:1.1rem 0 .4rem}
.wt-nums div{display:flex;flex-direction:column;justify-content:space-between}
.wt-nums dt{font-size:.8rem;color:#555;line-height:1.45;min-height:2.9em}
.wt-nums small{display:block;color:#888;font-size:.76rem}
.wt-nums dd{margin:.1rem 0 0;font-size:1.9rem;font-weight:800;letter-spacing:-.02em;font-variant-numeric:tabular-nums;color:#111}
.wt-tabs{display:flex;gap:.5rem;margin:1rem 0 .2rem;flex-wrap:wrap}
.wt-tabs button{border-radius:999px;padding:0 1rem;min-height:40px;font-size:.88rem;font-weight:600}
.wt-tabs button[aria-pressed=true]{background:#111;border-color:#111;color:#fff}
.wt-g{border-top:1px solid #e8e8e4;padding:.2rem 0}
.wt-g summary{display:flex;align-items:center;gap:.6rem;min-height:48px;cursor:pointer;list-style:none}
.wt-g summary::-webkit-details-marker{display:none}
.wt-g summary::after{content:"";width:8px;height:8px;border-right:2px solid #888;border-bottom:2px solid #888;transform:rotate(45deg) translate(-2px,-2px);margin-left:.2rem}
.wt-g[open] summary::after{transform:rotate(225deg) translate(-2px,-2px)}
.wt-g summary b::before,.wt-legend b::before{content:"";display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:.5rem;vertical-align:-1px;background:var(--wt)}
.wt-g summary span{margin-left:auto;font-weight:700;font-variant-numeric:tabular-nums}
.wt-g dl{margin:0 0 .9rem}
.wt-g dl div{display:grid;grid-template-columns:4.3rem 1fr;gap:.6rem;padding:.42rem 0;border-top:1px dotted #e3e3df}
.wt-g dl div:first-child{border-top:0}
.wt-g dt{font-weight:700;color:#555;font-variant-numeric:tabular-nums;white-space:nowrap;text-align:right}
.wt-g dd{margin:0;line-height:1.65}
.wt-g p{margin:0 0 .9rem;color:#777}
.wt-out,.wt-eave{--wt:#1f7a55}.wt-cover{--wt:#e39a22}.wt-in{--wt:#b7c0c8}
.wt-g.wt-eave summary b::before{background:#fff;box-shadow:inset 0 0 0 3px var(--wt)}
.wt-legend li[hidden]{display:none!important}
.wt-ev{display:flex;align-items:center;justify-content:space-between;min-height:48px;border-top:1px solid #e8e8e4;color:#111;font-weight:700;text-decoration:none}
.wt-ev::after{content:"›";font-size:1.2rem;color:#888}
.guide-body .wt-say{margin:.8rem 0 .2rem;font-weight:700}
#wt-map svg{display:block;width:100%;max-width:520px;margin:.4rem auto;height:auto}
.wt-land{fill:#f3f3ef;stroke:#d9d9d2;stroke-width:.7}
.wt-inset{fill:none;stroke:#dcdcd6;stroke-width:1}
.wt-d{fill:none;stroke:var(--wt);stroke-width:4.4;stroke-linecap:round}
.wt-here{fill:none;stroke:#111;stroke-width:2.2}
.guide-body .wt-legend{list-style:none;margin:.4rem 0 0;padding:0}
.guide-body .wt-legend li{display:flex;justify-content:space-between;border-top:1px solid #e8e8e4;margin:0;padding:.5rem 0}
.wt-legend span{font-weight:700;font-variant-numeric:tabular-nums}
.wt-week{border-top:1px solid #e8e8e4;margin-top:.8rem;padding-top:.7rem}
.wt-week p{margin:0 0 .4rem;font-size:.8rem;color:#666}
.wt-week ol{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;list-style:none;margin:0;padding:0;text-align:center;line-height:1.35}
.guide-body .wt-week ol{padding:0;margin:0;line-height:1.35}
.guide-body .wt-week li{margin:0;background:#f5f5f2;border-radius:6px;padding:.35rem 0;font-size:.74rem;color:#666}
.wt-nb{white-space:nowrap}
.wt-week b{display:block;font-size:1.02rem;color:#111;font-variant-numeric:tabular-nums}
@media(min-width:640px){.wt-pick{grid-template-columns:1fr 1fr auto;align-items:end}.wt-pick button{grid-column:auto;padding:0 1rem}.wt-nums dt{min-height:0}}
'''


def pref_table():
    """県庁所在地の早見表(原稿に差し込む Markdown の行)"""
    st, kinds = tables()
    home = find(st, *HOME)
    out = ['| 都市 | 例年℃ | 最低℃ | 地植え | 軒下 | 覆う |', '|---|---:|---:|---:|---:|---:|']
    for p, cap in zip(sitelib.PREF_TO_REGION, CAPITALS):
        s = next((x for x in st if x['pref'] == p and x['name'] == cap), None)
        if not s:
            continue
        n = counts(kinds['a'], s, home)
        out.append(f"| <span class='wt-nb'>{cap}</span> | {deg(s['avg'])[:-1]} | {deg(s['low'])[:-1]} | " + ' | '.join(str(n[k]) for k, _ in PLACES[:3]) + ' |')
    return '\n'.join(out)


def draw_share():
    """共有とおすすめに出る横長の画像。winter_lows.json か耐寒リストを差し替えたら作り直す(Pillow が要る)"""
    import importlib.util

    from PIL import Image, ImageDraw
    spec = importlib.util.spec_from_file_location('build_og', os.path.join(REPO, 'scripts', 'build-og.py'))
    og = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(og)
    st, kinds = tables()
    home = find(st, *HOME)
    first = next(r for r in kinds['a'] if r.get('species') == FIRST)
    ss = 2
    im = Image.new('RGB', (og.W * ss, og.H * ss), og.BLACK)
    d = ImageDraw.Draw(im)
    k, ox, oy = 1.62 * ss, (og.W - W * 1.62 - 14) * ss, 14 * ss
    for ring in content_json('japan_outline')['rings']:
        south = sum(y for _, y in ring) / len(ring) < 30
        pts = [xy(lat, lng) for lng, lat in ring if south == (lat < 30 and lng < 132)]
        if len(pts) > 3:
            d.polygon([(ox + x * k, oy + y * k) for x, y in pts], fill=(34, 35, 34))
    color = {'out': (70, 196, 142), 'eave': (70, 196, 142), 'cover': (245, 172, 62), 'in': (92, 100, 108)}
    r = 2.35 * k
    for key in ('in', 'cover', 'eave', 'out'):
        for s in st:
            p = xy(s['lat'], s['lng'])
            if p and place_row(first, s, home) == key:
                d.ellipse((ox + p[0] * k - r, oy + p[1] * k - r, ox + p[0] * k + r, oy + p[1] * k + r), fill=color[key])
    logo = Image.open(og.LOGO).convert('RGBA')
    logo = logo.resize((int(logo.width * 40 * ss / logo.height), 40 * ss), Image.LANCZOS)
    im.paste(logo, (60 * ss, 48 * ss), logo)

    def text(x, y, t, size, fill):
        d.text((x * ss, y * ss), t, font=og._face(size * ss), fill=fill)

    for i, t in enumerate(('アガベを', '地植えできる', '地域と品種')):
        text(60, 118 + 94 * i, t, 74, og.WHITE)
    text(62, 420, f'全国{len(st)}地点の最低気温から調べる', 28, og.IVORY)
    text(62, 492, f'{FIRST}の冬の置き場', 23, og.DIM)
    names = dict(PLACES)
    for i, key in enumerate((place_row(first, max(st, key=lambda s: s['low']), home), 'cover', 'in')):
        y = 534 + 40 * i
        d.ellipse((62 * ss, (y + 6) * ss, 82 * ss, (y + 26) * ss), fill=color[key])
        text(96, y, names[key], 24, og.IVORY)
    im.resize((og.W, og.H), Image.LANCZOS).save(os.path.join(REPO, SHARE.lstrip('/')), quality=88, optimize=True)


def _self_test_tool():
    bad = []
    st, kinds = tables()
    home = find(st, *HOME)
    # 練馬では、耐寒リストの置き場がそのまま出る
    for rows in kinds.values():
        for r in rows:
            want = ('out', 'cover', 'eave', None)[CLASS[r['winter']]]
            if want and place_row(r, home, home) != want:
                bad.append(('練馬の置き場と違う', label(r), place_row(r, home, home)))
    # 暖かくなって置き場が悪くなることはない
    rank = {k: i for i, k in enumerate(('out', 'eave', 'cover', 'in'))}
    line = [{'avg': a / 10, 'low': a / 10 - 2.6} for a in range(-300, 100, 7)]
    for r in kinds['a'] + kinds['b']:
        got = [rank[place_row(r, s, home)] for s in line]
        if any(b > a for a, b in zip(got, got[1:])):
            bad.append(('暖かいほうが悪い', label(r)))
    probe = ("const vm=require('vm');const w={};vm.runInNewContext(require('fs').readFileSync(process.argv[1],'utf8'),"
             "{window:w,document:{getElementById:()=>null}});const q=JSON.parse(process.argv[2]);"
             "console.log(JSON.stringify([q.p.map(a=>w.WT.xy(a[0],a[1])),q.c.map(a=>w.WT.place.apply(null,a))]))")
    pts = [[s['lat'], s['lng']] for s in st[::29]] + [[27.09, 142.19], [26.2, 127.7]]
    cs = [[round(r['c'] * 10), CLASS[r['winter']], 1 if r['rain'] in ('〇', '◎') else 0, round(s['avg'] * 10), round(s['low'] * 10),
           round(home['avg'] * 10), round(home['low'] * 10)] for r in kinds['a'][::3] + kinds['b'][::5] for s in st[::37]]
    r = subprocess.run(['node', '-e', probe, JS_FILE, json.dumps({'p': pts, 'c': cs})], capture_output=True, text=True)
    if r.returncode:
        return bad + ['winter-tool.js が動かない: ' + r.stderr[-300:]]
    gx, gp = json.loads(r.stdout)
    for (lat, lng), g in zip(pts, gx):
        want = xy(lat, lng)
        if (want is None) != (g is None) or (want and any(abs(a - b) > .11 for a, b in zip(want, g))):
            bad.append(('座標が2つのファイルで違う', lat, lng, want, g))
    for a, g in zip(cs, gp):
        want = place(a[0] / 10, a[1], bool(a[2]), {'avg': a[3] / 10, 'low': a[4] / 10}, home)
        if want != g:
            bad.append(('分け方が2つのファイルで違う', a, want, g))
    return bad


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        b = _self_test_tool()
        print('OK' if not b else b)
        sys.exit(1 if b else 0)
    if '--share' in sys.argv:
        draw_share()
