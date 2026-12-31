#!/usr/bin/env python3
"""import-photo.py — ガイドに載せる株の写真を取り込む(2026-12-31)。

    python3 scripts/import-photo.py <画像> --name truncata --alt "岩を組んだ庭に植えたトランカータ" \\
        --on 2025-09-21 --src https://www.instagram.com/p/DO2MfvhgXDl/ [--focus 0.5,0.45] [--crop-top 0.1]

載せてよいのは、運営者が Instagram @m.z.plants に公開した写真だけ(2026-12-31 決定)。耐寒リストの写真は載せない。
--src に公開した投稿を必ず書く。説明(alt と原稿のキャプション)に書けるのも、その投稿か公開中のガイドにある事実だけ。

作るもの(images/plants/):
  <name>.jpg       横1200px まで。構造化データと、WebP を読めない相手用。撮影場所などの情報(EXIF)は落とす
  <name>.webp      横1000px まで。頁に出すのはこれ
  <name>-wide.jpg  1200×675。LINE・X・Google のおすすめに出る横長。--focus を中心に切る
  <name>-wide.webp 同じ大きさ。題名の下に出すのはこれ
原稿では、1行に `{{photo:name|説明}}` と書く。2行続けると横に2枚並ぶ。
題名の下に出すときは META に 'photo': 'name' と 'photo_note': '説明' を足す(共有の画像も同じ写真になる)。
"""
import argparse
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.join(REPO, 'images', 'plants')
BOOK = os.path.join(REPO, 'guides_content', 'photos.json')


def shrink(im, width):
    from PIL import Image
    return im if im.width <= width else im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)


def main():
    from PIL import Image, ImageOps
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('--name', required=True)
    ap.add_argument('--alt', required=True)
    ap.add_argument('--on', required=True, help='公開した日 YYYY-MM-DD')
    ap.add_argument('--src', required=True, help='公開した投稿の URL')
    ap.add_argument('--focus', default='0.5,0.5', help='横長に切るときの中心(左からの割合,上からの割合)')
    ap.add_argument('--crop', default='0,0,0,0', help='切り落とす割合。左,上,右,下(文字を載せた投稿、値札など)')
    a = ap.parse_args()
    if not re.fullmatch(r'[a-z0-9-]+', a.name) or not re.match(r'https://www\.instagram\.com/(?:p|reel)/', a.src):
        sys.exit('--name は英小文字・数字・ハイフン、--src は公開した投稿の URL')
    im = ImageOps.exif_transpose(Image.open(a.image)).convert('RGB')
    cl, ct, cr, cb = (float(x) for x in a.crop.split(','))
    if cl or ct or cr or cb:
        im = im.crop((round(im.width * cl), round(im.height * ct),
                      round(im.width * (1 - cr)), round(im.height * (1 - cb))))
    os.makedirs(DEST, exist_ok=True)
    full = shrink(im, 1200)
    full.save(os.path.join(DEST, a.name + '.jpg'), 'JPEG', quality=80, optimize=True, progressive=True)
    shrink(im, 1000).save(os.path.join(DEST, a.name + '.webp'), 'WEBP', quality=72, method=6)
    fx, fy = (float(x) for x in a.focus.split(','))
    h = round(im.width * 9 / 16)
    if h <= im.height:
        y = min(max(round(im.height * fy - h / 2), 0), im.height - h)
        box = (0, y, im.width, y + h)
    else:
        w = round(im.height * 16 / 9)
        x = min(max(round(im.width * fx - w / 2), 0), im.width - w)
        box = (x, 0, x + w, im.height)
    wide = im.crop(box).resize((1200, 675), Image.LANCZOS)
    wide.save(os.path.join(DEST, a.name + '-wide.jpg'), 'JPEG', quality=80, optimize=True, progressive=True)
    wide.save(os.path.join(DEST, a.name + '-wide.webp'), 'WEBP', quality=72, method=6)
    book = json.load(open(BOOK, encoding='utf-8')) if os.path.exists(BOOK) else {
        '_note': 'scripts/import-photo.py が書く。ガイドに載せる株の写真。載せてよいのは運営者が @m.z.plants に公開したものだけ', 'photos': {}}
    book['photos'][a.name] = {'alt': a.alt, 'w': full.width, 'h': full.height,
                              'focus': [round(fx * 100), round(fy * 100)], 'on': a.on, 'src': a.src}
    book['photos'] = dict(sorted(book['photos'].items()))
    with open(BOOK, 'w', encoding='utf-8') as f:
        json.dump(book, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print(a.name, full.size, [os.path.getsize(os.path.join(DEST, a.name + x)) // 1024 for x in ('.jpg', '.webp', '-wide.jpg', '-wide.webp')], 'KB')


if __name__ == '__main__':
    main()
