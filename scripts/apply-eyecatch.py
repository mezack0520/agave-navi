#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""staging/eyecatch/ のアイキャッチ候補に採否を書く。

    python3 scripts/apply-eyecatch.py --list
    python3 scripts/apply-eyecatch.py --approve slug-a slug-b
    python3 scripts/apply-eyecatch.py --add "slug-f=r1.img=https://www.instagram.com/p/XXXX/"
    python3 scripts/apply-eyecatch.py --reject "slug-c=出店者募集の投稿"
    python3 scripts/apply-eyecatch.py --reject-post "slug-d=https://www.instagram.com/p/XXXX/=出店者募集の投稿"
    python3 scripts/apply-eyecatch.py --not-flyer --reject "slug-e=苗の写真。告知ではない"

候補は CI(ig-organizer-watch.py → eyecatchlib.stage_candidates)が
Business Discovery の原寸画像から作る。**採否は画像を1枚ずつ目で見て決める。**
照合の点数は根拠にならない(eyecatchlib の冒頭)。迷ったら捨てる。

採用: 画像を images/events/<slug>.jpg に移し、imageUrl / imageSource / updatedAt を書く。
        まだ events.json に無い項目(時間・料金・最寄り駅・整理券・駐車場・雨天)も出すので、画像に書いてあれば入れる。
        本文に無く画像だけにある事実がある(2026-12-31 に119枚を読んで22回を直した。料金と閉場時刻の誤りもあった)。
--add: ブラウザ経路で取った画像を、目で見たあとで採用する。縮小と余白は save_image が行う。
不採用: scripts/eyecatch-rejected.json に投稿URLと理由を残す。
        同じ投稿は二度と候補に出ない。同じ主催の別の投稿は出る。
--not-flyer: 画像がどの回の告知でもない(苗・商品の写真、店の案内やカレンダー、出店者紹介、
        募集、ロゴだけ)ときに付ける。その投稿は**全部の回の**候補から外れる(2026-10-12)。
        付けないと、同じ主催の別の回の候補として翌日以降にまた出る(10-05〜12 に9回)。
        別回・別イベントの告知(その回には使える画像)には付けない。
--reject-post: staging に無い投稿(ブラウザ経路で取って捨てたもの)を同じ台帳に書く。
        --reject は staging の候補からしか投稿URLを引けない。ブラウザで捨てた投稿を
        書かずにいると list-missing-eyecatch.py の hintRejected が付かず、翌日以降の回が
        同じ投稿を開き直して1枠を使う(2026-10-10: 10-08 に捨てた nbgarden / spine-note が
        印なしのまま一覧に残っていた)。
"""
import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402
import eyecatchlib as ec  # noqa: E402
import visitlib  # noqa: E402

EVENTS_JSON = os.path.join(ec.REPO, 'events.json')


def to_read(ev):
    """画像に書いてあれば入れる項目。まだ events.json に無いもの"""
    v = ev.get('visit') or {}
    miss = [w for k, w in (('time', '時間 time'), ('admission', '料金 admission'), ('access', '最寄り駅 access')) if not ev.get(k)]
    miss += [f'{w} visit.{k}' for k, w in visitlib.LABELS if k in ('entry', 'parking', 'rain') and not v.get(k)]
    return f'  画像に書いてあれば events.json に入れる: {"、".join(miss)}' if miss else ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--approve', nargs='*', default=[])
    ap.add_argument('--add', nargs='*', default=[],
                    help='slug=画像ファイル=投稿URL(ブラウザ経路で取って目で見たもの)')
    ap.add_argument('--reject', nargs='*', default=[], help='slug=理由')
    ap.add_argument('--reject-post', nargs='*', default=[],
                    help='slug=投稿URL=理由(staging に無い投稿。ブラウザ経路で捨てたもの)')
    ap.add_argument('--not-flyer', action='store_true',
                    help='この呼び出しの不採用を「どの回の告知でもない」として全部の回の候補から外す')
    a = ap.parse_args()

    stage = ec.load_json(ec.STAGE_JSON, {'items': {}})
    items = stage.get('items') or {}
    if a.list or not (a.approve or a.add or a.reject or a.reject_post):
        for sl, it in sorted(items.items(), key=lambda x: x[1].get('date') or ''):
            print(json.dumps({'slug': sl, 'image': f'staging/eyecatch/{sl}.jpg', **it},
                             ensure_ascii=False))
        print(f'候補 {len(items)} 件')
        return 0

    today = sitelib.today_jst()
    with open(EVENTS_JSON, encoding='utf-8') as f:
        raw = f.read()
    events = json.loads(raw)
    by_slug = {e.get('slug'): e for e in events}
    changed = False
    for sl in a.approve:
        it = items.get(sl)
        src = os.path.join(ec.STAGE_DIR, f'{sl}.jpg')
        if not it or not os.path.exists(src) or sl not in by_slug:
            print(f'✗ {sl}: 候補が無い')
            continue
        os.makedirs(ec.IMG_DIR, exist_ok=True)
        shutil.move(src, os.path.join(ec.IMG_DIR, f'{sl}.jpg'))
        e = by_slug[sl]
        e['imageUrl'] = f'{sitelib.DOMAIN}/images/events/{sl}.jpg'
        e['imageSource'] = it['post']
        e['updatedAt'] = today
        items.pop(sl)
        changed = True
        print(f'✓ {sl}: 採用 ← {it["post"]}\n{to_read(e)}')

    for arg in a.add:
        sl, _, rest = arg.partition('=')
        path, _, post = rest.partition('=')
        if sl not in by_slug or not ec.post_code(post) or not os.path.isfile(path):
            print(f'✗ {sl}: 回か画像が無いか、投稿URLの形でない')
            continue
        os.makedirs(ec.IMG_DIR, exist_ok=True)
        with open(path, 'rb') as f:
            ec.save_image(f.read(), os.path.join(ec.IMG_DIR, f'{sl}.jpg'))
        by_slug[sl].update(imageUrl=f'{sitelib.DOMAIN}/images/events/{sl}.jpg',
                           imageSource=post, updatedAt=today)
        changed = True
        print(f'✓ {sl}: 採用 ← {post}\n{to_read(by_slug[sl])}')

    rej = ec.load_json(ec.REJECTED_JSON, {})
    rej.setdefault('_note', 'アイキャッチ候補として見て、採らなかった投稿。'
                   'eyecatchlib.stage_candidates はここにある投稿を二度と候補に出さない')
    ritems = rej.setdefault('items', {})
    for arg in a.reject:
        sl, _, reason = arg.partition('=')
        it = items.pop(sl, None)
        if not it:
            print(f'✗ {sl}: 候補が無い')
            continue
        row = {'post': it['post'], 'reason': reason or '(理由なし)', 'on': today}
        if a.not_flyer:
            row['notFlyer'] = True
        ritems.setdefault(sl, []).append(row)
        try:
            os.remove(os.path.join(ec.STAGE_DIR, f'{sl}.jpg'))
        except OSError:
            pass
        print(f'– {sl}: 不採用 {reason}')
    for arg in a.reject_post:
        sl, _, rest = arg.partition('=')
        post, _, reason = rest.partition('=')
        code = ec.post_code(post)
        if sl not in by_slug or not code:
            print(f'✗ {sl}: 回が無いか、投稿URLの形でない')
            continue
        rows = ritems.setdefault(sl, [])
        if any(ec.post_code(r.get('post')) == code for r in rows):
            print(f'– {sl}: 記録済み {post}')
            continue
        row = {'post': post, 'reason': reason or '(理由なし)', 'on': today}
        if a.not_flyer:
            row['notFlyer'] = True
        rows.append(row)
        print(f'– {sl}: 不採用 {reason} ← {post}')
    if a.reject or a.reject_post:
        ec.write_json(ec.REJECTED_JSON, rej)
    ec.write_json(ec.STAGE_JSON, stage)
    if changed:
        with open(EVENTS_JSON, 'w', encoding='utf-8') as f:
            json.dump(events, f, ensure_ascii=False, indent=2)
            # 元の末尾改行を保つ。落とすと採用のたびに末尾1行の差分が混じる(2026-10-15)
            if raw.endswith('\n'):
                f.write('\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
