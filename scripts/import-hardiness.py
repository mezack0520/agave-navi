#!/usr/bin/env python3
"""import-hardiness.py — アガベの耐寒リスト(スプレッドシート)を、ガイドが読む形にして書き出す。

使い方:
  python3 scripts/import-hardiness.py <Agave耐寒リスト!A1:U を読んだ結果のファイル>

読むファイルは Google Sheets コネクタの get_values が保存したもの(JSON)。
出すのは guides_content/agave_hardiness.json。公開してよい列だけを写す。
入手先・購入日・写真・メモ・枯死の記録は写さない(このリポジトリは公開)。

行のまとめ方: 冬の置き場・温度・雨・暑さ・蒸れ・群がすべて同じ品種は1行にまとめ、名前を並べる。
"""
import json
import os
import re
import sys
from collections import OrderedDict

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, 'guides_content', 'agave_hardiness.json')
WINTER = ('屋外余裕', '屋外不織布', '屋外軒下', '室内')
# 群の代表が表に無いか、名前だけでは種が分からない群に付ける見出し
SPECIES = {'titanota': 'チタノタ・オテロイ', 'desmettiana': 'デスメティアナ', 'utahensis': 'ユタエンシス',
           'lophantha': 'ロファンサ', 'ferox': 'サルミアナ', 'parryi': 'パリー'}


def read_sheet(path):
    d = json.load(open(path, encoding='utf-8'))
    if isinstance(d, list):
        d = json.loads(d[0]['text'])
    v = d['values']
    return [dict(zip(v[0], r + [''] * (len(v[0]) - len(r)))) for r in v[1:]]


def main():
    rows = read_sheet(sys.argv[1])
    col = {k: next(h for h in rows[0] if h.startswith(k)) for k in
           ('園芸名', '学名', '和名', '群', 'USDA帯', '耐寒性(℃)', '耐雨性', '耐暑性', '湿度耐性', '耐寒性の出典', '管理レベル')}
    groups = OrderedDict()
    skipped = []
    for x in rows:
        g = {k: x[h].strip() for k, h in col.items()}
        if g['管理レベル'] not in WINTER or not re.fullmatch(r'-?\d+(\.\d+)?', g['耐寒性(℃)']):
            skipped.append(g['園芸名'])
            continue
        key = (g['管理レベル'], float(g['耐寒性(℃)']), g['USDA帯'], g['耐雨性'], g['耐暑性'], g['湿度耐性'], g['群'])
        groups.setdefault(key, []).append(g)
    out = []
    for (w, c, z, rain, heat, humid, sp), gs in groups.items():
        names = []
        for g in gs:
            jn = re.sub(r'[（(].*$', '', g['和名'])
            names.append(g['園芸名'] + (f'({jn})' if jn not in ('', '-') and jn != g['園芸名'] else ''))
        label = SPECIES.get(sp, '')
        est = all(re.search(r'推定|継承|出典なし|一般園芸|準拠', g['耐寒性の出典']) for g in gs)
        out.append({'winter': w, 'c': c, 'zone': z, 'rain': rain, 'heat': heat, 'humid': humid,
                    'species': '' if label and any(label.split('・')[0] in n for n in names[:1]) else label,
                    'names': names, 'estimated': est})
    out.sort(key=lambda r: (WINTER.index(r['winter']), r['c'], r['names'][0]))
    n = sum(len(r['names']) for r in out)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump({'_note': 'scripts/import-hardiness.py が耐寒リストのスプレッドシートから書き出す。手で直さない',
                   'count': n, 'rows': out}, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print(f'import-hardiness: {n}品種を{len(out)}行に' + (f'。写さなかった行: {", ".join(skipped)}' if skipped else ''))


if __name__ == '__main__':
    main()
