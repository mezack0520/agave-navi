#!/usr/bin/env python3
"""extract-vendors.py — 主催の投稿から、回ごとの出店者を読み取って event-vendors.json に貯める。

使い方:
  python3 scripts/extract-vendors.py              # organizer-posts.json を読んで貯める(build-all.sh)
  python3 scripts/extract-vendors.py --posts F    # 別の投稿の束を読む(過去分の種まき)
  python3 scripts/extract-vendors.py --self-test

何のためか(2026-12-30):
  主催は出店者の一覧を Instagram の本文に「店名と handle」で書く。organizer-posts.json は
  毎朝それを取っているが、残るのは主催ごとに最新12件で、流れた一覧は消えていた。
  回ごとに貯めておくと、回の頁に出店者が出せて、店の側から「次にどこに出るか」も引ける。

どの投稿がどの回のものか:
  回が出典・画像に使っている投稿か、その回の主催の投稿で会期の日付を書いているもの。
  同じ主催の別の回の日付も書いてある投稿は、どちらの一覧か決められないので採らない。

何を出店者とみなすか:
  1つの投稿に handle が LIST_MIN 件以上並んでいるときだけ、その並びを一覧とみなす。
  出店者を1店ずつ紹介する投稿(出店者紹介)は1件から採る。
  主催・会場・協賛・問い合わせの行、その回の主催の handle、会場の名前と重なる行は外す。

出すもの: event-vendors.json
  events[slug] = {src: 一覧が載っていた最新の投稿, on: その投稿の日, shops: {handle: 店名}}
  店名が読めなければ空文字。読む側は sitelib.event_vendors()
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, 'event-vendors.json')


def _watch():
    """主催の見張り。本文の日付の読み方と、本文を切る長さはここが正"""
    spec = importlib.util.spec_from_file_location('igw', os.path.join(REPO, 'scripts', 'ig-organizer-watch.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


IGW = _watch()

LIST_MIN = 5          # これ以上並んでいれば一覧とみなす
LOOKBACK_DAYS = 200   # 会期よりこれより前の投稿は、前の回のものとみなす
KEEP_AFTER_DAYS = 7   # 終わって何日までは読み足すか

HANDLE = r'[a-z0-9_](?:[a-z0-9_.]{1,28})[a-z0-9_]'
_EMOJI = re.compile('[\U0001F000-\U0001FAFF\u2190-\u21FF\u2300-\u23FF\u2460-\u24FF\u2500-\u27BF\u2B00-\u2BFF'
                    '\u3013\uFE00-\uFE0F\u200b-\u200f\u2028-\u202f\u2060-\u206F\u20E3\U000E0000-\U000E007F]')
_EDGE = re.compile(r'^[\s・･•●■◆○◯〇▪▫◇□★☆※*:：|｜.,、。/／~〜=+＋\-‐–—]+|[\s・･•|｜:：,、/／~〜=\-–—]+$')
_ONLY = re.compile(rf'^@?({HANDLE})$')
_PAREN = re.compile(rf'^(.*?\S)\s*[(（\[【「｢<〈{{]\s*@?({HANDLE})\s*[)）\]】」｣>〉}}]$')
_TAIL = re.compile(rf'^(.*?\S)\s*(?:\s@?|@|[:：/／→]\s*@?)({HANDLE})$')
# 1行に handle が2つ並ぶ行の、前のほうを取り出す
_TAIL2 = re.compile(rf'^(.*?\S)?\s+@?({HANDLE})\s*(?:[&＆/／・,、x×]|\s)\s*@?({HANDLE})$')
_NOT_HANDLE = re.compile(r'^(?:vol\.?\d*|v\d+|ver\.?\d*|20\d\d(?:[._]\d+)*|\d+(?:st|nd|rd|th)?|\d+[.]\d+(?:[.]\d+)*|'
                         r'\d+(?:am|pm)|no\.?\d+|p\d+|b?\d+f|\d+cm|\d+mm|\d+kg)$')
_WORDS = frozenset((
    'information instagram profile special thanks product products plants plant succulent succulents cactus agave '
    'garden gardens nursery factory store shop shops works studio company botanical botanicals green market marche '
    'coffee cafe kitchen pottery tillandsia caudex nature smile flower flowers design designs original official '
    'friends member members staff event events open close start vendor vendors artist guest food drink music '
    'workshop pop-up popup limited edition collection world japan tokyo osaka nagoya kyoto fukuoka').split())
# 行がこの語を含めば、その handle は店ではなく主催や会場の案内
_ROLE = re.compile(r'主催|共催|協賛|協力|後援|会場|場所|運営|問い?合わ?せ|お問合|企画|撮影|デザイン|制作|司会|音楽|'
                   r'公式|アカウント|詳細|チケット|住所|電話|駐車|定休|営業|開催|日時|時間|入場|予約|募集|応募|申し?込|'
                   r'フォロー|プロフィール|\bDJ\b|\bLIVE\b|\bMC\b|\bDM\b|\bTEL\b|\bTHANKS\b|〒|follow|organi[sz]|sponsor|presented|produced', re.I)
# 店名として採らない行(見出し・文・案内・品目)
_NOT_NAME = re.compile(r'[。!?！？…、※#]|出店|出展|INSTAGRAM|SHOP\s*(?:NAME|LIST)|VENDOR|店舗名|ショップ名|屋号|ブース|からの|SNS|最新情報|'
                       r'販売$|各種$|エリア$|ゾーン$|事務局|FRIENDS$|\bby$|(?:ます|です|ください)$|^in(?![a-z])|\d+月\d+日|\d+/\d+|'
                       r'[都道府県市区町村].*\d+-\d+|\d+円|委託|作出|限定|紹介|一覧|\bwith\b|順不同|敬称略|LIMITED|SPECIAL|のみ$', re.I)
_GENERIC = frozenset(('IG 飲食 雑貨 植物 多肉 花 鉢 植木鉢 陶器鉢 作家鉢 多肉植物 塊根植物 観葉植物 サボテン アガベ エアプランツ キッチンカー フード ドリンク '
                      'ワークショップ ハンドメイド ハンドメイド雑貨 WORKSHOP PLANTS POT GREEN 外構 肥料 用土 資材 珈琲 焼菓子 布小物 粘土雑貨 育成 胞子培養 代表 '
                      '古着 書籍 衣類 アパレル 陶器 陶芸 ガラス 木工 革小物 アクセサリー ドライフラワー 生花 苔 盆栽 爬虫類 メダカ 昆虫 占い 似顔絵 文字書き '
                      'オリジナル 出現メンバー').split())
# 愛好会の催しは会員の名字で並ぶ。人の名前は載せず、handle だけを残す
_SURNAMES = frozenset((
    '佐藤 鈴木 高橋 田中 伊藤 渡辺 渡邊 渡邉 山本 中村 小林 加藤 吉田 山田 佐々木 山口 松本 井上 木村 林 斎藤 斉藤 齋藤 清水 山崎 森 池田 橋本 阿部 '
    '石川 山下 中島 石井 小川 前田 岡田 長谷川 藤田 後藤 近藤 村上 遠藤 青木 坂本 福田 太田 西村 藤井 金子 岡本 藤原 中野 三浦 原田 中川 松田 竹内 小野 '
    '田村 中山 和田 石田 森田 上田 原 内田 柴田 酒井 宮崎 横山 高木 安藤 宮本 大野 小島 谷口 今井 工藤 高田 増田 丸山 杉山 村田 大塚 新井 小山 平野 藤本 '
    '河野 上野 野口 武田 松井 千葉 菅原 岩崎 久保 木下 佐野 野村 松尾 菊地 菊池 杉本 市川 古川 大西 島田 水野 桜井 高野 吉川 山内 西田 飯田 西川 小松 北村 '
    '安田 五十嵐 川口 平田 関 中田 久保田 服部 東 岩田 土屋 川崎 福島 本田 辻 樋口 秋山 田口 永井 山中 中西 吉村 川上 石原 大橋 松岡 浜田 馬場 森本 矢野 '
    '浅野 松下 星野 大久保 吉岡 小池 野田 荒木 熊谷 松浦 大谷 内藤 黒田 尾崎 川村 永田 望月 松村 堀 菅野 田辺 荒井 大島 平井 早川 片山 市原 大河原 東海林 '
    '小倉 寺町 井ノ上 阿萬 水上 石橋 坂田 芹沢 芹澤 山川 明賀 古谷').split())
# 漢字4字で、屋号に使う字が無く、名に多い字で終わるものは人の名前とみなす
_FULLNAME = re.compile(r'(?![一-龥]*[園屋店堂工房鉢植物苗木肉製造商産業会所舎庵窯亭家花草林農栽緑蘭酒処界星風月福芸藝畑森組社部研])'
                       r'[一-龥々]{3}[章郎男夫子美樹哉也介輔司人之明雄彦太志行平治正弘博文和幸香恵奈菜里理沙紀貴佳]')
_INTRO = re.compile(r'(?:出店|出展)(?:者|店)?(?:様|さま|さん)?の?ご?紹介|SHOP\s*紹介|VENDOR\s*(?:紹介|INTRO)|(?:店舗|ショップ)様?の?ご?紹介', re.I)
_L_NAME = re.compile(r'^\W*(?:SHOP\s*NAME|店名|屋号|店舗名|ショップ名|出店者名|出店名)\W*$', re.I)
_L_IG = re.compile(r'^\W*(?:INSTAGRAM|インスタ(?:グラム)?|IG|アカウント)\W*$', re.I)


def lines_of(caption):
    """本文を行に割り、飾りを落とす。空行は残す(店ごとの区切りになる)"""
    t = _EMOJI.sub(' ', unicodedata.normalize('NFKC', caption or ''))
    out = []
    for raw in t.split('\n'):
        l, prev = re.sub(r'\s+', ' ', raw).strip(), None
        while prev != l:
            prev = l
            l = _EDGE.sub('', l).strip()
        out.append(l)
    return out


def is_handle(h, known=frozenset(), alone=False):
    """handle らしい語か。known は他の主催の投稿にも出てくる語。alone は1行にそれだけの語"""
    if _NOT_HANDLE.match(h) or h in _WORDS or '..' in h:
        return False
    if re.search(r'\.(?:com|jp|net|html?|app|shop|info|org)$', h):
        return False
    if h in known:
        return True
    if re.search(r'[_.]', h) or (re.search(r'\d', h) and re.search(r'[a-z]', h)):
        return len(h) >= 4
    return alone and len(h) >= 6


def clean_name(s):
    """店名の飾りを落とす。店名と呼べなければ空"""
    n = re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', s or '')).strip()
    n = re.sub(r'^[【\[「『｢〈<]\s*(.+?)\s*[】\]」』｣〉>].*$', r'\1', n)
    n = re.sub(r'\s*[(（【\[「『｢〈<].*$', '', n)
    n = re.split(r'\s*[/／|｜]\s*|\.{3}', n.lstrip('|｜/／ '))[0]
    n = re.sub(r'^\d+日のみ', '', n)
    n = re.sub(r'\s*(?:さん|様|さま)(?:苗.*)?$', '', n).strip(' @&＆・,、/／:：-‐–—.*')
    if (not 2 <= len(n) <= 32 or n in _GENERIC or n.upper() in _GENERIC or n in _SURNAMES
            or _FULLNAME.fullmatch(n) or re.search(r'(?:会長|代表|店長|主宰)$', n)
            or re.match(r'(?:Mr|Mrs|Ms)\b', n) or _NOT_NAME.search(n) or _ROLE.search(n) or re.fullmatch(r'[\W\d_]+', n)):
        return ''
    ws = n.split()
    if any(is_handle(w) for w in ws[1:]):   # 店名の後ろに別の handle が残っている
        n = ' '.join(w for i, w in enumerate(ws) if i == 0 or not is_handle(w))
    return n if len(n) >= 2 else ''


def _reversed_pairs(ls):
    """「handle の次の行に店名」の並びか。空行で区切られた2行の組で数える"""
    fwd = rev = 0
    block = []
    for l in ls + ['']:
        if l:
            block.append(l)
            continue
        if len(block) == 2:
            a, b = bool(_ONLY.match(block[0])), bool(_ONLY.match(block[1]))
            rev += a and not b
            fwd += b and not a
        block = []
    return rev >= 3 and rev > fwd


def _strip_numbers(rows):
    """番号つきの一覧(1多肉… 2にじいろ…)なら番号を落とす。4dori のような店名は残す"""
    nums = [int(m.group(1)) for r in rows if (m := re.match(r'^(\d{1,3})(?!\d)', r['name']))]
    if len(nums) >= LIST_MIN and sum(b > a for a, b in zip(nums, nums[1:])) >= 0.8 * (len(nums) - 1):
        for r in rows:
            r['name'] = re.sub(r'^\d{1,3}[\s.)、:]*', '', r['name'])
    return rows


def read_shops(caption, known=frozenset()):
    """本文に並ぶ店を [{handle, name, role}] で返す。role は主催・会場などの行にあったもの"""
    ls = lines_of(caption)
    back = _reversed_pairs(ls)
    rows = []
    for i, l in enumerate(ls):
        if not l or len(l) > 80 or l.startswith('#') or 'http' in l:
            continue
        m = _ONLY.match(l)
        if m:
            h = m.group(1)
            if not is_handle(h, known, alone=True):
                continue
            j = i + 1 if back else i - 1
            step = 1 if back else -1
            while 0 <= j < len(ls) and not ls[j] and abs(j - i) < 3:
                j += step
            near = ls[j] if 0 <= j < len(ls) else ''
            if _ONLY.match(near) and is_handle(near.lstrip('@'), known, alone=True):
                near = ''
            role = bool(near and len(near) <= 24 and _ROLE.search(near) and not _L_IG.match(near))
            if _L_IG.match(near):   # 【SHOP NAME】店名 … 【Instagram】handle
                k = next((k for k in range(i, -1, -1) if _L_NAME.match(ls[k])), None)
                near = ls[k + 1] if k is not None and k + 1 < i else ''
            rows.append({'handle': h, 'name': near, 'role': role})
            continue
        m = _PAREN.match(l) or _TAIL.match(l)
        if not m or not is_handle(m.group(2), known):
            continue
        name, h = m.group(1), m.group(2)
        role = bool(_ROLE.search(name)) and len(name) <= 24
        m2 = _TAIL2.match(l)
        if m2 and is_handle(m2.group(2), known) and is_handle(m2.group(3), known):
            rows.append({'handle': m2.group(2), 'name': m2.group(1) or '', 'role': role})
            name = ''
        rows.append({'handle': h, 'name': name, 'role': role})
    for r in _strip_numbers(rows):
        r['name'] = clean_name(r['name'])
    return rows


_DOTTED = re.compile(r'(?<![\d.])(?:20\d\d\s*[./]\s*)?(1[0-2]|0?[1-9])\s*\.\s*(3[01]|[12]\d|0?[1-9])(?![\d.]*\d)')


def said_days(caption):
    """本文に出てくる (月, 日)。見張りの読み方に、題字でよく使う「2027.1.24」「1.24」を足す"""
    t = IGW.norm(caption)
    return IGW.month_days(t) | {(int(m.group(1)), int(m.group(2))) for m in _DOTTED.finditer(t)}


def _span_md(e):
    """会期に入る (月, 日)"""
    a, b = sitelib.event_span(e)
    d, end, out = date.fromisoformat(a), date.fromisoformat(b), set()
    while d <= end and len(out) < 5:
        out.add((d.month, d.day))
        d += timedelta(days=1)
    return out


def known_handles(posts):
    """2つ以上の主催の投稿に出てくる handle と、巡回している主催の handle"""
    by = defaultdict(set)
    for p in posts:
        for r in read_shops(p['caption']):
            by[r['handle']].add(p['h'])
    return frozenset(h for h, s in by.items() if len(s) >= 2) | frozenset(p['h'] for p in posts)


def posts_for(e, by_handle, by_code, events_by_handle):
    """この回の投稿。(投稿, 別の回の日付も書いてあるか)"""
    a, b = sitelib.event_span(e)
    own = [h.lower() for h in sitelib.organizer_ig_handles(e)]
    mine = _span_md(e)
    picks = {}
    for f in ('instagramPostId', 'imageSource', 'instagramUrl', 'sourceUrl', 'url'):
        c = sitelib.ig_post_code(e.get(f) or '')
        if c in by_code:
            picks[c] = by_code[c]
    for h in own:
        for p in by_handle.get(h, ()):
            on = sitelib.jst_day(p['timestamp'])
            if on > b or (date.fromisoformat(a) - date.fromisoformat(on)).days > LOOKBACK_DAYS:
                continue
            if p['days'] & mine:
                picks.setdefault(sitelib.ig_post_code(p['permalink']), p)
    out = []
    for p in picks.values():
        said = p['days']
        others = {x.get('slug') for h in own for x in events_by_handle.get(h, ())
                  if x.get('slug') != e.get('slug') and not _span_md(x) & mine and _span_md(x) & said
                  and abs((date.fromisoformat(x['date']) - date.fromisoformat(sitelib.jst_day(p['timestamp']))).days) <= LOOKBACK_DAYS}
        out.append((p, bool(others)))
    return own, out


def _venue_overlap(name, e):
    """店名と読んだ語が会場の名前か"""
    n = sitelib.name_key_text(name)
    v = sitelib.name_key_text(f"{e.get('venue') or ''} {e.get('location') or ''}")
    return len(n) >= 4 and n in v


def vendors_of(e, own, picks, known, cut):
    """{handle: 店名} と、一覧が載っていた最新の投稿"""
    shops, src = {}, None
    for p, mixed in sorted(picks, key=lambda x: x[0]['timestamp']):
        if mixed:
            continue
        rows = [r for r in read_shops(p['caption'], known) if r['handle'] not in own]
        if len(p['caption']) >= cut and rows:   # 本文の上限で切れた最後の1件は handle が欠けている
            rows = rows[:-1]
        rows = [r for r in rows if not r['role'] and not (r['name'] and _venue_overlap(r['name'], e))]
        n = len({r['handle'] for r in rows})
        if n < LIST_MIN and not (n and n <= 3 and _INTRO.search(p['caption'])):
            continue
        for r in rows:
            if r['name'] or r['handle'] not in shops:
                shops[r['handle']] = r['name'] or shops.get(r['handle'], '')
        src = p
    return shops, src


def run(events, posts, store, today, cut):
    by_handle, by_code, events_by_handle = defaultdict(list), {}, defaultdict(list)
    for p in posts:
        p['days'] = said_days(p['caption'])
        by_handle[p['h']].append(p)
        by_code[sitelib.ig_post_code(p['permalink'])] = p
    live = [e for e in events if e.get('date') and not sitelib.is_cancelled(e)]
    for e in live:
        for h in sitelib.organizer_ig_handles(e):
            events_by_handle[h.lower()].append(e)
    known = known_handles(posts)
    got = store.setdefault('events', {})
    slugs = {e['slug'] for e in live}
    for s in [s for s in got if s not in slugs]:   # 中止・取り下げの回は持たない
        del got[s]
    added = 0
    for e in live:
        if today and (date.fromisoformat(today) - date.fromisoformat(sitelib.event_span(e)[1])).days > KEEP_AFTER_DAYS:
            continue
        own, picks = posts_for(e, by_handle, by_code, events_by_handle)
        shops, src = vendors_of(e, own, picks, known, cut)
        if not shops:
            continue
        cur = got.setdefault(e['slug'], {'src': '', 'on': '', 'shops': {}})
        for h, n in shops.items():
            if h not in cur['shops']:
                added += 1
            if n or h not in cur['shops']:
                cur['shops'][h] = n
        on = sitelib.jst_day(src['timestamp'])
        if on >= cur['on']:
            cur['on'], cur['src'] = on, src['permalink']
    store['events'] = {k: got[k] for k in sorted(got)}
    return added


NOTE = ('主催の Instagram の投稿から読んだ、回ごとの出店者(scripts/extract-vendors.py が build-all.sh の中で貯める)。'
        '手で直さない。載せないでほしいと言われた店は listing-policy.json の vendorOptOut に handle を足す')


def load_posts(path):
    d = json.load(open(path, encoding='utf-8'))
    if isinstance(d, list):
        return [{'h': p['h'].lower(), 'timestamp': p.get('timestamp') or p['ts'], 'permalink': p['permalink'],
                 'caption': p.get('caption') or ''} for p in d]
    return [{'h': h.lower(), 'timestamp': p['timestamp'], 'permalink': p['permalink'], 'caption': p.get('caption') or ''}
            for h, r in (d.get('results') or {}).items() for p in r.get('posts') or [] if p.get('timestamp') and p.get('permalink')]


def self_test():
    f = lambda c, k=frozenset(): [(r['handle'], r['name']) for r in read_shops(c, k) if not r['role']]
    cases = [
        ('人の名前と品目は店名にしない', '田村 takataka_2287\nMr. Sakata sakata_x1\n山野秀章 yamano_h1\nキッチンカー food_car1\nSNSなど最新情報 foo_bar1',
         [('takataka_2287', ''), ('sakata_x1', ''), ('yamano_h1', ''), ('food_car1', ''), ('foo_bar1', '')]),
        ('品目の注記', 'OCOGI/観葉植物、多肉 ocogi_1\n多肉と雑貨 トレペ〈初〉 torepe_art', [('ocogi_1', 'OCOGI'), ('torepe_art', '多肉と雑貨 トレペ')]),
        ('下線で始まる handle', 'Plants Heaven _plantsheaven_\nコキリノさん苗 koki_rino', [('_plantsheaven_', 'Plants Heaven'), ('koki_rino', 'コキリノ')]),
        ('店名と同じ行', '高見澤園芸 gaku_ambient\n・瑞豊（koukai168）\nBlue Ocean：bo_plants',
         [('gaku_ambient', '高見澤園芸'), ('koukai168', '瑞豊'), ('bo_plants', 'Blue Ocean')]),
        ('次の行に handle', '🌵たにくの一歩\n@taniku_ippo\n\n契Plants\nchigiriplants0940',
         [('taniku_ippo', 'たにくの一歩'), ('chigiriplants0940', '契Plants')]),
        ('先に handle', 'aaa_plants\n青い店\n\nbbb_plants\n赤い店\n\nccc_plants\n白い店',
         [('aaa_plants', '青い店'), ('bbb_plants', '赤い店'), ('ccc_plants', '白い店')]),
        ('紹介の型', '出店者紹介\n【SHOP NAME】\nMOMOLAND\n【所在地】\n愛知県\n【Instagram】\nmomoland.momo',
         [('momoland.momo', 'MOMOLAND')]),
        ('店名が英語で終わる', 'Succulent Factory\nsucculentfactory_12', [('succulentfactory_12', 'Succulent Factory')]),
        ('主催と会場は外す', '主催 en_joy_unite_69\n会場：anforet_info\nお問い合わせ\nfoo_bar.x', []),
        ('数や版は handle ではない', '周年祭 vol.21\nNEW YEAR PARTY 2027\n〒890-0051', []),
        ('地域と品目の注記', 'Niche Plants（岩手） niche_plants\nEARTHWALK PLANTS /アガベ earthwalk_plants',
         [('niche_plants', 'Niche Plants'), ('earthwalk_plants', 'EARTHWALK PLANTS')]),
        ('番号つき', '1多肉A aa_1\n2多肉B bb_2\n3多肉C cc_3\n4dori dd_4\n5多肉E ee_5\n6多肉F ff_6',
         [('aa_1', '多肉A'), ('bb_2', '多肉B'), ('cc_3', '多肉C'), ('dd_4', 'dori'), ('ee_5', '多肉E'), ('ff_6', '多肉F')]),
    ]
    bad = 0
    for name, cap, want in cases:
        got = f(cap)
        if got != want:
            bad += 1
            print(f'NG {name}: {got} != {want}')
    ev = [{'slug': 'a', 'name': 'A市', 'date': '2027-01-24', 'organizerIg': 'org_a', 'venue': '花の広場', 'location': '花の広場'},
          {'slug': 'b', 'name': 'A市 春', 'date': '2027-03-14', 'organizerIg': 'org_a', 'venue': 'x', 'location': 'x'}]
    lst = '\n'.join(f'店{i} shop_{i}' for i in range(6))
    ps = [{'h': 'org_a', 'timestamp': '2026-12-20T00:00:00+0000', 'permalink': 'https://www.instagram.com/p/AAAAAAAAAAA/',
           'caption': f'1月24日 A市\n{lst}\n花の広場 hana_hiroba'},
          {'h': 'org_a', 'timestamp': '2026-12-21T00:00:00+0000', 'permalink': 'https://www.instagram.com/p/BBBBBBBBBBB/',
           'caption': f'1月24日と3月14日の出店者\n{lst.replace("shop_", "mix_")}'},
          {'h': 'org_a', 'timestamp': '2026-12-22T00:00:00+0000', 'permalink': 'https://www.instagram.com/p/CCCCCCCCCCC/',
           'caption': '3月14日 A市 春\n出店者紹介\n赤い店 red_shop1'}]
    st = {}
    run(ev, ps, st, '2026-12-30', 2200)
    a = set(st['events'].get('a', {}).get('shops', {}))
    b = set(st['events'].get('b', {}).get('shops', {}))
    if a != {f'shop_{i}' for i in range(6)}:
        bad += 1
        print('NG 回と投稿の対応', a)
    if b != {'red_shop1'}:
        bad += 1
        print('NG 紹介の投稿', b)
    before = json.dumps(st, sort_keys=True)
    run(ev, ps, st, '2026-12-30', 2200)
    if json.dumps(st, sort_keys=True) != before:
        bad += 1
        print('NG 2回回すと変わる')
    print('self-test:', 'OK' if not bad else f'{bad}件NG')
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--posts', default=os.path.join(REPO, 'organizer-posts.json'))
    ap.add_argument('--all', action='store_true', help='終わった回も読む(過去分の種まき)')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(1 if self_test() else 0)
    events = json.load(open(os.path.join(REPO, 'events.json'), encoding='utf-8'))
    try:
        store = json.load(open(OUT, encoding='utf-8'))
    except (OSError, ValueError):
        store = {}
    n = run(events, load_posts(a.posts), store, None if a.all else sitelib.today_jst(), IGW.CAPTION_MAX)
    store = {'_note': NOTE, 'events': store['events']}
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(store, f, ensure_ascii=False, indent=1)
        f.write('\n')
    shops = Counter(h for v in store['events'].values() for h in v['shops'])
    print(f"extract-vendors: {len(store['events'])}回 / {len(shops)}店(2回以上 {sum(c >= 2 for c in shops.values())}店)。今回足した出店 {n}件")


if __name__ == '__main__':
    main()
