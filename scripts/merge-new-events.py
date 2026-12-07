#!/usr/bin/env python3
"""merge-new-events.py — new-events.json を events.json に取り込む。

**2026-09-10 に sync-events.yml から出した。**取り込みの規則が
workflow の `run: |` に直書きされていて、ローカルで実行も検証もできなかった。
2026-08-31 にカード挿入の処理が同じ形で埋まっていて、手で足した回は
カードが作られず、監査の案内どおりにやっても直らない状態を作っている。
**CIでしか走らないコードは壊れても分からない。**

取り込みの規則。

- slug が無ければ追加する。**空のキーは落としてから積む**
- slug が既にあれば、**値のあるキーだけ**上書きする。空で潰さない
- imageUrl は `sitelib.is_quality_image_url` を通らなければ落とす
- 新規で status / eventStatus / addedDate / updatedAt / dateDisplay が無ければ取り込みの入口で埋める
- region は prefecture から決め直す(定義と違う手書きの値は直す)
- 並びは 開催予定を先、その中は日付昇順
- 新規の location が既存の施設名に区画を足した形なら、既存の施設名に揃える(align_new_venues)

Usage:
  python3 scripts/merge-new-events.py [--in new-events.json]
  python3 scripts/merge-new-events.py --dry-run     # 書かずに結果だけ出す
  python3 scripts/merge-new-events.py --self-test   # 判定だけ検証(ファイル不要)
"""
import argparse
import datetime
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'scripts'))
from sitelib import (is_quality_image_url, pref_to_region,   # noqa: E402
                     is_vague_venue, venue_key, venue_split_groups,
                     venue_display, VENUE_SPLIT_OK, compact_date)


def fix_region(e):
    """region は prefecture から決まる値。手書きの値が定義と違えば直す。
    直したら True。prefecture が定義に無ければ触らない。"""
    want = pref_to_region(e.get('prefecture'))
    if want and e.get('region') != want:
        e['region'] = want
        return True
    return False



def drop_blanks(d):
    """値の無いキーを落とす。null・空白だけの文字列・空配列が対象。

    `audit.blank_optional_fields` の案内(「値が無いならキーごと消す」)に合わせる。
    """
    return {k: v for k, v in d.items()
            if not (v is None
                    or (isinstance(v, str) and not v.strip())
                    or (isinstance(v, (list, dict)) and not v))}


def drop_bad_image(d):
    """掲載基準を満たさない imageUrl を落とす。

    `sitelib.is_quality_image_url` が imageUrl の唯一の規則で、
    enrich_events.py と backfill-images.py は書く前に必ず呼ぶ。
    **このスクリプトだけが呼んでいなかった**(2026-09-13)。
    取り込みは dict をまるごと積むので、new-events.json に
    http:// の画像やアグリゲータの画像が入っていれば素通りする。
    見張る側(`audit.image_not_quality`)も同じ日まで居なかったので、
    入ったら誰も鳴らさない経路だった。
    """
    u = (d.get('imageUrl') or '').strip()
    if u and not is_quality_image_url(u):
        d = {k: v for k, v in d.items() if k != 'imageUrl'}
    return d


def merge(events, new_events):
    """(結果, 追加したslug, 更新したslug)。**この関数が取り込みの規則。**"""
    existing = {e.get('slug') for e in events}
    added, updated = [], []
    for ne in new_events:
        slug = ne.get('slug')
        if slug not in existing:
            # 空のキーは持ち込まない(2026-09-12)。更新の側は既に `if v` で
            # 空を弾いているが、**新規追加だけは dict をそのまま積んでいた**
            # ので `"url": ""` が events.json に入り続けていた。09-12 時点で
            # 17件(url 空文字11 / imageUrl null 4 / imageUrl 空文字2)。
            # 「値が無い」が null と空文字の2通りで同居すると、`is None` や
            # `in e` で書いた検査が片方だけ拾って静かに漏れる。
            ne = drop_bad_image(drop_blanks(ne))
            # 登録時の本文は登録日に書いたもの。updatedAt を持たない新規は
            # addedDate を写す(2026-09-29)。09-28 に手書きの new-events.json
            # から3件が updatedAt 無しで入り、audit.updated_at_missing_on_new が
            # 鳴った。書き手ごとに付け忘れるので、取り込みの入口で埋める。
            # status / eventStatus / addedDate も同じ形で付け忘れる(2026-10-21)。
            # 10-20 に手書きの new-events.json から1件が status 無しで入り、
            # status が空のまま index.html にカードが作られず
            # audit.required_field_empty / index_card_drift が鳴った。
            today = datetime.datetime.now(
                datetime.timezone(datetime.timedelta(hours=9))).strftime('%Y-%m-%d')
            if not ne.get('status'):
                end = ne.get('dateEnd') or ne.get('date') or ''
                ne['status'] = 'past' if end and end < today else 'upcoming'
            if not ne.get('eventStatus'):
                ne['eventStatus'] = 'confirmed'
            if not ne.get('addedDate'):
                ne['addedDate'] = today
            if not ne.get('updatedAt'):
                ne['updatedAt'] = ne['addedDate']
            # dateDisplay は一覧・RSS・CSV がそのまま出す必須の項目で、書き手が付け忘れる
            if not ne.get('dateDisplay') and ne.get('date'):
                ne['dateDisplay'] = compact_date(ne)
            fix_region(ne)
            events.append(ne)
            existing.add(slug)
            added.append(slug)
            continue
        for e in events:
            if e.get('slug') != slug:
                continue
            for k, v in ne.items():
                # 空で既存を潰さない。取り込み側が持っていない項目は触らない
                if k == 'imageUrl' and v and not is_quality_image_url(v):
                    continue          # 既存の画像を粗悪なもので潰さない
                if v and v != e.get(k):
                    e[k] = v
                    if slug not in updated:
                        updated.append(slug)
            if fix_region(e) and slug not in updated:
                updated.append(slug)
            break
    events.sort(key=lambda e: (0 if e.get('status') == 'upcoming' else 1,
                               e.get('date', '')))
    return events, added, updated


def align_new_venues(events, slugs):
    """新規の回の location が既存の施設名＋区画なら既存の施設名に揃える。[(slug, 前, 後)]

    location に区画まで書くと会場ページが割れる(audit venue_key_split)。
    同じ県で、既存のキー(4字以上)が新規のキーの先頭にあり、VENUE_SPLIT_OK に無いときだけ直す。
    住所の括弧書きは新規の値から残す。
    """
    slugs = set(slugs)
    olds = {}
    for e in events:
        if e.get('slug') in slugs:
            continue
        loc = (e.get('location') or '').strip()
        if loc and not is_vague_venue(loc):
            olds.setdefault((e.get('prefecture') or '', venue_key(loc)), venue_display(loc))
    out = []
    for e in events:
        if e.get('slug') not in slugs:
            continue
        loc = (e.get('location') or '').strip()
        if not loc or is_vague_venue(loc):
            continue
        pref = e.get('prefecture') or ''
        k = venue_key(loc)
        cands = [(pk, disp) for (pp, pk), disp in olds.items()
                 if pp == pref and len(pk) >= 4 and pk != k and k.startswith(pk)
                 and (pk, k) not in VENUE_SPLIT_OK]
        if not cands:
            continue
        pk, disp = max(cands, key=lambda c: len(c[0]))
        paren = loc[len(venue_display(loc)):].strip()
        new = disp + paren
        if new != loc:
            e['location'] = new
            out.append((e.get('slug'), loc, new))
    return out


def venue_splits_by(events, slugs):
    """slugs の回が既存の回と会場ページで割れる組(audit venue_key_split と同じ判定)。"""
    slugs = set(slugs)
    keys = {}
    for e in events:
        loc = (e.get('location') or '').strip()
        if not is_vague_venue(loc):
            keys.setdefault(venue_key(loc), []).append(e.get('slug'))
    out = []
    for pref, _short, ks in venue_split_groups(events):
        if any(s in slugs for k in ks for s in keys.get(k, [])):
            out.append(f'{pref} ' + ' / '.join(f'{k}({",".join(keys.get(k, []))})' for k in ks))
    return out


def self_test():
    bad = 0

    def chk(label, got, want):
        nonlocal bad
        ok = got == want
        if not ok:
            bad += 1
        print(f'  {"OK " if ok else "NG "} {label}: {got!r} 期待={want!r}')

    ev = [{'slug': 'a', 'name': 'A', 'date': '2026-10-01', 'status': 'upcoming'}]
    out, add, upd = merge([dict(x) for x in ev],
                          [{'slug': 'b', 'name': 'B', 'date': '2026-09-01',
                            'status': 'upcoming'}])
    chk('新規は追加される', add, ['b'])
    chk('開催予定は日付順', [e['slug'] for e in out], ['b', 'a'])

    out, add, upd = merge([dict(x) for x in ev], [{'slug': 'a', 'name': ''}])
    chk('空では上書きしない', out[0]['name'], 'A')
    chk('空だけなら更新扱いにしない', upd, [])

    out, add, upd = merge([dict(x) for x in ev],
                          [{'slug': 'c', 'name': 'C', 'date': '2026-11-01',
                            'status': 'upcoming', 'url': '', 'imageUrl': None,
                            'tags': []}])
    got = sorted(k for e in out if e['slug'] == 'c' for k in e)
    chk('新規追加でも空のキーは持ち込まない', got,
        ['addedDate', 'date', 'dateDisplay', 'eventStatus', 'name', 'slug', 'status',
         'updatedAt'])
    out, add, upd = merge([dict(x) for x in ev],
                          [{'slug': 'g', 'name': 'G', 'date': '2027-01-30',
                            'dateEnd': '2027-02-01'}])
    chk('dateDisplay 無しの新規は会期から埋める',
        next(e for e in out if e['slug'] == 'g').get('dateDisplay'), '2027.01.30-02.01')
    out, add, upd = merge([dict(x) for x in ev],
                          [{'slug': 'n', 'name': 'N', 'date': '2999-01-01'}])
    chk('status 無しの新規は開催日から埋める',
        next(e for e in out if e['slug'] == 'n').get('status'), 'upcoming')
    out, add, upd = merge([dict(x) for x in ev],
                          [{'slug': 'o', 'name': 'O', 'date': '2000-01-01'}])
    chk('過去日の新規は past',
        next(e for e in out if e['slug'] == 'o').get('status'), 'past')

    out, add, upd = merge([dict(x) for x in ev],
                          [{'slug': 'd', 'name': 'D', 'date': '2026-11-02',
                            'status': 'upcoming',
                            'imageUrl': 'http://example.com/f.jpg'}])
    chk('新規追加で粗悪な画像は落とす',
        'imageUrl' in next(e for e in out if e['slug'] == 'd'), False)

    out, add, upd = merge(
        [{'slug': 'a', 'name': 'A', 'date': '2026-10-01', 'status': 'upcoming',
          'imageUrl': 'https://agave-navi.com/images/events/a.jpg'}],
        [{'slug': 'a', 'imageUrl': 'https://nextmeet.app/x.jpg'}])
    chk('更新でも粗悪な画像で既存を潰さない', out[0]['imageUrl'],
        'https://agave-navi.com/images/events/a.jpg')

    out, add, upd = merge([dict(x) for x in ev],
                          [{'slug': 'a', 'time': '10:00〜16:00'}])
    chk('値があれば足す', out[0].get('time'), '10:00〜16:00')
    chk('更新として数える', upd, ['a'])

    out, add, upd = merge([dict(x) for x in ev],
                          [{'slug': 'e', 'name': 'E', 'date': '2026-11-03',
                            'status': 'upcoming', 'addedDate': '2026-09-29'}])
    chk('新規で updatedAt が無ければ addedDate を写す',
        next(e for e in out if e['slug'] == 'e').get('updatedAt'), '2026-09-29')
    out, add, upd = merge([dict(x) for x in ev],
                          [{'slug': 'f', 'name': 'F', 'date': '2026-11-03',
                            'status': 'upcoming', 'addedDate': '2026-09-29',
                            'updatedAt': '2026-09-30'}])
    chk('新規で updatedAt があればそのまま',
        next(e for e in out if e['slug'] == 'f').get('updatedAt'), '2026-09-30')

    out, _a, _u = merge([{'slug': 'p', 'date': '2026-01-01', 'status': 'past'},
                         {'slug': 'u', 'date': '2026-12-01', 'status': 'upcoming'}],
                        [])
    rout, _a, _u = merge([], [{'slug': 'r', 'name': 'R', 'date': '2026-12-01',
                                'prefecture': '沖縄', 'region': '沖縄'}])
    chk('新規の region は prefecture から決め直す', rout[0]['region'], '九州')

    chk('終了は後ろ', [e['slug'] for e in out], ['u', 'p'])

    vev = [{'slug': 'o1', 'prefecture': '東京', 'location': 'オリナス錦糸町'},
           {'slug': 'n1', 'prefecture': '東京',
            'location': 'オリナス錦糸町 2F/3F連絡通路（東京都墨田区太平4-1-2）'},
           {'slug': 'n2', 'prefecture': '大阪', 'location': 'オリナス錦糸町 2F'}]
    got = align_new_venues(vev, ['n1', 'n2'])
    chk('新規の区画付き location を既存の施設名に揃える', vev[1]['location'],
        'オリナス錦糸町（東京都墨田区太平4-1-2）')
    chk('県が違えば揃えない', [g[0] for g in got], ['n1'])
    print('\n結果:', 'すべて通過' if not bad else f'{bad}件 失敗')
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', default='new-events.json')
    ap.add_argument('--events', default='events.json')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()

    inp = args.inp if os.path.isabs(args.inp) else os.path.join(REPO, args.inp)
    evp = args.events if os.path.isabs(args.events) else os.path.join(REPO, args.events)
    if not os.path.exists(inp):
        print('No new-events.json found. Skipping merge.')
        return 0
    with open(evp, encoding='utf-8') as f:
        events = json.load(f)
    with open(inp, encoding='utf-8') as f:
        new_events = json.load(f)

    events, added, updated = merge(events, new_events)
    for slug, old, new in align_new_venues(events, added):
        print(f'VENUE-ALIGNED: {slug}: {old} → {new}')
    if not args.dry_run:
        with open(evp, 'w', encoding='utf-8') as f:
            json.dump(events, f, indent=2, ensure_ascii=False)

    up = sum(1 for e in events if e.get('status') == 'upcoming')
    print(f'Total: {len(events)}, Upcoming: {up}')
    if added:
        print(f'Added {len(added)}: {", ".join(added)}')
    if updated:
        print(f'Updated {len(updated)}: {", ".join(updated)}')
    if not added and not updated:
        print('No changes.')
    # 載せた回の location が既存の会場と表記違いで割れたら、その場で出す(翌朝の監査を待たない)
    for s in venue_splits_by(events, added + updated):
        print(f'VENUE-SPLIT: {s} → location を同じ施設の表記に揃える(audit venue_key_split)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
