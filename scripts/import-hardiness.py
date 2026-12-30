#!/usr/bin/env python3
"""import-hardiness.py — 耐寒リスト(スプレッドシート)を、ガイドが読む形にして書き出す。

使い方:
  python3 scripts/import-hardiness.py <Agave耐寒リスト!A1:U のファイル> <植物耐寒リスト!A1:U のファイル>

読むファイルは Google Sheets コネクタの get_values が保存したもの(JSON)。
出すのは guides_content/agave_hardiness.json と guides_content/plants_hardiness.json。公開してよい列だけを写す。
入手先・購入日・写真・メモ・枯死の記録は写さない(このリポジトリは公開)。

行のまとめ方: 属(アガベは群)と、置き場・温度・雨などの値がすべて同じ品種は1行にまとめ、名前を並べる。
"""
import json
import os
import re
import sys
from collections import OrderedDict

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINTER = ('屋外余裕', '屋外不織布', '屋外軒下', '室内')
# アガベの群の代表が表に無いか、名前だけでは種が分からない群に付ける見出し
SPECIES = {'titanota': 'チタノタ・オテロイ', 'desmettiana': 'デスメティアナ', 'utahensis': 'ユタエンシス',
           'lophantha': 'ロファンサ', 'ferox': 'サルミアナ', 'parryi': 'パリー'}
ESTIMATED = re.compile(r'推定|継承|出典なし|一般園芸|準拠')
NUM = re.compile(r'-?\d+(\.\d+)?')


def read_sheet(path):
    d = json.load(open(path, encoding='utf-8'))
    if isinstance(d, list):
        d = json.loads(d[0]['text'])
    v = d['values']
    rows = [dict(zip(v[0], r + [''] * (len(v[0]) - len(r)))) for r in v[1:]]
    keys = ('園芸名', '和名', '群', '科', '属', 'USDA帯', '耐寒性(℃)', '耐雨性', '耐暑性', '湿度耐性', '耐寒性の出典', '生育型', '管理レベル')
    col = {k: next((h for h in v[0] if h.startswith(k)), None) for k in keys}
    return [{k: (x[h].strip() if h else '') for k, h in col.items()} for x in rows]


def shown(g):
    """園芸名(和名)。和名が無いか園芸名と同じなら園芸名だけ"""
    jn = re.split(r'[（(／/]', g['和名'])[0].strip()
    same = jn in ('', '-') or jn == g['園芸名'] or jn in g['園芸名']
    return g['園芸名'] if same else f"{g['園芸名']}({jn})"


def collect(rows, group, extra):
    """値がすべて同じ品種を1行に。group は行の見出しになる列、extra は一緒に写す列"""
    got, skipped = OrderedDict(), []
    for g in rows:
        if g['管理レベル'] not in WINTER or not NUM.fullmatch(g['耐寒性(℃)']):
            skipped.append(g['園芸名'])
            continue
        got.setdefault((g[group], g['管理レベル'], float(g['耐寒性(℃)'])) + tuple(g[k] for k in extra.values()), []).append(g)
    out = []
    for (label, w, c, *vals), gs in got.items():
        out.append({'group': label, 'winter': w, 'c': c, 'zone': gs[0]['USDA帯'], **dict(zip(extra, vals)),
                    'names': [shown(g) for g in gs], 'estimated': all(ESTIMATED.search(g['耐寒性の出典']) for g in gs),
                    **({'family': gs[0]['科']} if gs[0]['科'] else {})})
    out.sort(key=lambda r: (WINTER.index(r['winter']), r['c'], r['names'][0]))
    return out, skipped


def write(name, rows, skipped):
    n = sum(len(r['names']) for r in rows)
    with open(os.path.join(REPO, 'guides_content', name), 'w', encoding='utf-8') as f:
        json.dump({'_note': 'scripts/import-hardiness.py が耐寒リストのスプレッドシートから書き出す。手で直さない',
                   'count': n, 'rows': rows}, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print(f'{name}: {n}品種を{len(rows)}行に' + (f'。写さなかった行: {", ".join(skipped)}' if skipped else ''))


def main():
    rows, skipped = collect(read_sheet(sys.argv[1]), '群', {'rain': '耐雨性', 'heat': '耐暑性', 'humid': '湿度耐性'})
    for r in rows:
        label = SPECIES.get(r.pop('group'), '')
        r['species'] = '' if label and label.split('・')[0] in r['names'][0] else label
    write('agave_hardiness.json', rows, skipped)
    rows, skipped = collect(read_sheet(sys.argv[2]), '属', {'type': '生育型', 'rain': '耐雨性'})
    for r in rows:
        r['genus'] = re.sub(r'属$', '', r.pop('group'))
    write('plants_hardiness.json', rows, skipped)


if __name__ == '__main__':
    main()
