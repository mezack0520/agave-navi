#!/usr/bin/env python3
"""build-og.py — LINE・X・Google のおすすめに出る横長の画像を作る(2026-12-31。目崎の判断)。

    python3 scripts/build-og.py              # 無いものだけ作る(build-all.sh)
    python3 scripts/build-og.py --self-test  # 折り返しの規則だけ確かめる(Pillow が要る)

それまでの og:image は正方形の告知画像(800px)で、横長に切られて題字や日付が落ちていた。Google のおすすめ
(Discover)は、大きく出す条件に横1,200px 以上を挙げている。3か月で、回の頁1つだけで8,079回出て170クリックあった。

左に告知画像の全体、右に日付・曜日・名前・会場。告知画像の無い回は日付と名前だけで組む。
作るのは開催予定の回と、終わって OG_KEEP_DAYS 日以内の回。過ぎたら消し、og:image は告知画像に戻る。
名前は中身から決まる(sitelib.og_name)ので、日程や画像が変わると URL も変わり、LINE や X に古い画像が残らない。
字は scripts/fonts/ の Noto Sans JP(OFL)。CP932 の字と欧文だけに絞ってある。
"""
import json
import os
import re
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402

W, H = 1200, 675
BLACK, IVORY, WHITE, DIM = (11, 11, 11), (243, 238, 228), (255, 255, 255), (160, 156, 148)
OG_QUALITY = 80
OG_KEEP_DAYS = 14
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts')
LOGO = os.path.join(sitelib._REPO, 'images', 'brand', 'logo-header.png')
_OPEN, _CLOSE = '（(「『【〔〈《“', '）)」』】〕〉》”、。，．・：；！？!?ー〜～…%％'
# 途中で折らないひとまとまり。「5周年祭」のような数と漢字、欧文の語、カタカナの語、漢字の語に、前の開き括弧と後ろの閉じ括弧・句読点を付けたもの
_TOKEN = re.compile(r"[%s]*(?:[0-9]+[一-龥々〆]+|[A-Za-z0-9À-ž.&'’\-/+#@®×]+|[ァ-ヺヽヾー]+|[一-龥々〆]+|.)[%s]* ?" % (re.escape(_OPEN), re.escape(_CLOSE)))


def _face(size, black=False):
    from PIL import ImageFont
    return ImageFont.truetype(os.path.join(FONTS, 'NotoSansJP-Black.digits.otf' if black else 'NotoSansJP-Bold.subset.otf'), size)


def wrap(text, width, measure):
    """幅で折り返す。語の途中では折らない。1行に入らない長い語だけ、入るところで切る"""
    lines, cur = [], ''
    for t in _TOKEN.findall(text):
        if measure((cur + t).rstrip()) <= width:
            cur += t
            continue
        if cur.strip():
            lines.append(cur.rstrip())
        cur = t
        while measure(cur.rstrip()) > width:
            n = next(k for k in range(len(cur), 0, -1) if k == 1 or measure(cur[:k]) <= width)
            lines.append(cur[:n])
            cur = cur[n:]
    return lines + ([cur.rstrip()] if cur.strip() else [])


def fit(text, width, sizes, most, face):
    """most 行に入る最大の字の大きさ。最後の行が1〜2字だけになる大きさは避ける。入らなければ末尾を…にする"""
    best = None
    for size in sizes:
        f = face(size)
        ls = wrap(text, width, f.getlength)
        if len(ls) <= most and all(f.getlength(x) <= width for x in ls):
            if len(ls) == 1 or len(ls[-1]) > 2:
                return f, size, ls
            best = best or (f, size, ls)
    if best:
        return best
    size = sizes[-1]
    f = face(size)
    ls = wrap(text, width, f.getlength)[:most]
    out = []
    for i, x in enumerate(ls):
        last = i == most - 1
        while x and f.getlength(x + ('…' if last else '')) > width:
            x = x[:-1]
        out.append(x + ('…' if last else ''))
    return f, size, out


def dates(e):
    """(大きく出す日付, 年と曜日)"""
    s, t = (date.fromisoformat(d) for d in sitelib.event_span(e))
    big = f'{s.month}.{s.day}'
    if t != s:
        big += '–' + (f'{t.month}.' if t.month != s.month else '') + str(t.day)

    def dow(q):
        return sitelib.WEEKDAYS_JA[q.weekday()] + ('・祝' if q in sitelib.jp_holidays(q.year) else '')
    plain = (t - s).days == 1 and '祝' not in dow(s) + dow(t)
    return big, f'{s.year}年 ' + (dow(s) if t == s else dow(s) + ('・' if plain else '〜') + dow(t))


def clean(s):
    """字の無い記号(絵文字、異体字の指定)を落とす"""
    return re.sub(r'\s+', ' ', re.sub('[\U0001F000-\U0001FAFF\u2600-\u2604\u2607-\u2660\u2662-\u2669\u266B-\u27BF\uFE00-\uFE0F\u200b-\u200f]', '', s or '')).strip()


def draw(e, path):
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (W, H), BLACK)
    d = ImageDraw.Draw(im)
    src = sitelib.own_event_image(e)
    left = 0
    if src:
        im.paste(Image.open(src).convert('RGB').resize((H, H), Image.LANCZOS), (0, 0))
        left = H
    pad = 46 if left else 72
    x, w = left + pad, W - left - 2 * pad
    big, sub = dates(e)
    f, size, _ls = fit(big, w, range(118 if left else 176, 60, -4), 1, lambda n: _face(n, True))
    y = 40 if left else 56
    d.text((x, y), big, font=f, fill=IVORY, anchor='lt')
    y += round(size * .74) + (26 if left else 36)
    f = _face(28 if left else 36)
    d.text((x, y), sub, font=f, fill=DIM, anchor='lt')
    y += (28 if left else 36) + (34 if left else 46)
    vf, hh = _face(26 if left else 32), 44 if left else 54
    pref = e.get('prefecture') or e.get('region') or ''
    pw = round(vf.getlength(pref)) + 32 if pref else 0
    loc = (e.get('location') or '').strip()
    venue = '' if not loc or sitelib.is_vague_venue(loc) else clean(sitelib.venue_display(loc))
    beside = vf.getlength(venue) <= w - (pw + 14 if pref else 0)   # 県の札の横に入るか。入らなければ次の行に2行まで
    vf2, vsize, vs = (None, 0, []) if beside else fit(venue, w, (26, 24, 22) if left else (32, 30, 28), 2, _face)
    foot = 14 + hh + (14 + len(vs) * round(vsize * 1.4) if vs else 0)
    floor = H - 36 - (38 if left else 46)
    # 名前は、下の会場とロゴに当たらない中でいちばん大きく
    for size in (46, 43, 40, 37, 34, 31, 28) if left else (76, 70, 64, 58, 52, 46, 40):
        room = int((floor - 14 - foot - y) // round(size * 1.34))
        f, size, ls = fit(clean(e.get('name')), w, (size,), max(1, min(room, 5 if left else 3)), _face)
        if not ls[-1].endswith('…') and (len(ls) == 1 or len(ls[-1]) > 2):
            break
    for ln in ls:
        d.text((x, y + size * .88), ln, font=f, fill=WHITE, anchor='ls')
        y += round(size * 1.34)
    y += 14
    if pref:
        d.rounded_rectangle((x, y, x + pw, y + hh), hh / 2, fill=IVORY)
        d.text((x + pw / 2, y + hh / 2), pref, font=vf, fill=BLACK, anchor='mm')
    if venue and beside:
        d.text((x + (pw + 14 if pref else 0), y + hh / 2), venue, font=vf, fill=IVORY, anchor='lm')
    y += hh + (14 if vs else 0)
    for ln in vs:
        d.text((x, y + vsize * .88), ln, font=vf2, fill=IVORY, anchor='ls')
        y += round(vsize * 1.4)
    logo = Image.open(LOGO).convert('RGBA')
    lh = 38 if left else 46
    logo = logo.resize((round(logo.width * lh / logo.height), lh), Image.LANCZOS)
    im.paste(logo, (W - 40 - logo.width, H - 36 - lh), logo)
    im.save(path, 'JPEG', quality=OG_QUALITY, optimize=True, progressive=True)
    return y, floor


def self_test():
    bad = []
    unit = lambda s: sum(2 if ord(c) > 0xff else 1 for c in s)   # noqa: E731
    for text, width, want in [
        ('第五回 珍奇植物フェア', 16, ['第五回 珍奇植物', 'フェア']),
        ('HATSUURI 2027（PLANTS DEALER・BI NOAH）', 16, ['HATSUURI 2027', '（PLANTS', 'DEALER・BI', 'NOAH）']),
        ('あいうえ、おか', 8, ['あいう', 'え、おか']),     # 読点を行頭に置かない
        ('Plants 5周年祭', 10, ['Plants', '5周年祭']),
        ('Lier.多肉フェスティバル in 大阪', 22, ['Lier.多肉', 'フェスティバル in 大阪']),
        ('フェスティバルフェスティバル', 10, ['フェスティ', 'バルフェス', 'ティバル']),   # 1行に入らない語は切る
    ]:
        got = wrap(text, width, unit)
        if got != want:
            bad.append((text, got, want))
    for b in bad:
        print('NG', b)
    print('build-og self-test:', 'NG' if bad else 'OK')
    return 1 if bad else 0


def main():
    if '--self-test' in sys.argv:
        return self_test()
    since = (date.fromisoformat(sitelib.today_jst()) - timedelta(days=OG_KEEP_DAYS)).isoformat()
    want = {}
    for e in sitelib.load_events():
        n = sitelib.og_name(e) if (sitelib.event_span(e)[1] or '') >= since else ''
        if n:
            want[n] = e
    out = sitelib.OG_PATH
    have = set(os.listdir(out)) if os.path.isdir(out) else set()
    todo = [n for n in want if n not in have]
    made, tight = 0, []
    if todo:
        try:
            import PIL  # noqa: F401
        except ImportError:
            print(f'::warning::build-og: Pillow が無い。{len(todo)}件は告知画像のまま')
            return 0
        os.makedirs(out, exist_ok=True)
        for n in todo:
            y, floor = draw(want[n], os.path.join(out, n))
            made += 1
            if y > floor:
                tight.append(f"{want[n]['slug']}(字の下端 {y}、ロゴ {floor})")
    gone = sorted(have - set(want))
    for n in gone:
        os.remove(os.path.join(out, n))
    print(f'build-og: {len(want)}件(新しく {made}件、消した {len(gone)}件)')
    for t in tight:
        print(f'::warning::build-og: 字がロゴに近い {t}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
