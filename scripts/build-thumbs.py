#!/usr/bin/env python3
"""build-thumbs.py — 表示用に軽くした画像を作る(2026-12-31)。

    python3 scripts/build-thumbs.py

images/events/ の画像(800px の JPEG、平均119KB)から、thumb/ に WebP を2種類作る。

- 一覧の札: 長辺480px、平均32KB。札はスマホで幅170px、PC で290px なのに元の画像をそのまま読ませていて、
  関東の頁は全部で18MB あった
- 回の頁の大きい画像: 元と同じ大きさで平均60KB。検索から来る人の65%が着く頁で、遅い回線では
  この画像が出るまでに4.4秒かかっていた。終わって LARGE_KEEP_DAYS 日を過ぎた回のぶんは消す

名前は `<slug>-<元の画像の中身から作った8桁>.webp`、大きいほうは末尾に -l。画像を差し替えると名前が変わるので、
古い画像がブラウザに残らない。名前の決め方と URL は sitelib.thumb_name / thumb_url だけが持つ。
Pillow の無い環境では何もしない。軽くした画像の無い回は、thumb_url が元の画像を返す。
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402

QUALITY = {False: 70, True: 68}     # 一覧の札 / 回の頁の大きい画像
LARGE_KEEP_DAYS = 14


def main():
    src, out = sitelib.EVENT_IMG_DIR, sitelib.THUMB_PATH
    since = (date.fromisoformat(sitelib.today_jst()) - timedelta(days=LARGE_KEEP_DAYS)).isoformat()
    live = {os.path.basename(e.get('imageUrl') or '') for e in sitelib.load_events()
            if (sitelib.event_span(e)[1] or since) >= since}
    want = {}
    for f in sorted(os.listdir(src)):
        for large in (False, True) if f in live else (False,):
            n = sitelib.thumb_name(os.path.join(src, f), large)
            if n:
                want[n] = (os.path.join(src, f), large)
    have = set(os.listdir(out)) if os.path.isdir(out) else set()
    todo = [n for n in want if n not in have]
    made, bad = 0, []
    if todo:
        try:
            from PIL import Image
        except ImportError:
            print(f'::warning::build-thumbs: Pillow が無い。{len(todo)}件は元の画像のまま出す')
            return 0
        os.makedirs(out, exist_ok=True)
        for n in todo:
            try:
                path, large = want[n]
                im = Image.open(path).convert('RGB')
                if not large:
                    im.thumbnail((sitelib.THUMB_EDGE, sitelib.THUMB_EDGE), Image.LANCZOS)
                im.save(os.path.join(out, n), 'WEBP', quality=QUALITY[large], method=6)
                made += 1
            except OSError as e:
                bad.append(f'{os.path.basename(want[n][0])}: {e}')
    gone = sorted(have - set(want))
    for n in gone:
        os.remove(os.path.join(out, n))
    print(f'build-thumbs: {len(want)}件(新しく {made}件、消した {len(gone)}件)')
    for b in bad:
        print(f'::warning::build-thumbs: 読めない画像 {b}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
