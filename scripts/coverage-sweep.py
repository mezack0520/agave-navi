#!/usr/bin/env python3
"""coverage-sweep.py — 他所に載っていて当サイトに無いイベントを毎日検出する。

## なぜあるか

2026-08-27、「今週末の関東のイベントは？」に答えられなかった。
掲載2件に対して実際は関東で10件以上開催されており、9月も関東で10件、
全国では42件の未掲載が見つかった。中には60店舗超の大型イベントもあった。

このとき audit は urgent 0 / info 0 だった。**手元のデータの整合性は完璧で、
外の世界に対して欠けていることを誰も見ていなかった。**
イベント掲載サイトにとって、これがいちばん重い欠陥。

巡回はキーワード検索と主催者アカウントのローテーションだけで、
「その日に何があるか」を機械的に列挙する経路が無かったのが原因。

## 何をするか

アグリゲータの一覧ページを巡回し、そこに出ているイベント名を
events.json と rejected-events.json に突き合わせて、
**どちらにも無いものを「取りこぼし候補」として書き出す。**

見る先は `listing-policy.json` の `coverageSources` が単一情報源。

  leafla      … 日付別ページ（1日1ページ・全国）を先の日付ぶん
  nextmeet    … 月別ページ（1ページに全国の会期）を先の月ぶん
  matome-blog … もすレコ。の「開催予定の園芸イベントまとめ」記事（埼玉・北関東が厚い）
  organizer-index … 掲載済みシリーズの主催公式サイトの「イベント一覧」(頁の一覧は
                listing-policy.json の coverageSources に持つ。次の回は主催の一覧にだけ先に出る)
  pukubook    … PUKUBOOK の全国イベント一覧と地域別の頁(中国地方が厚い)

**1社では取りこぼす。**2026-09-06 と 09-10、LEAFLA 由来の巡回が
errors 0 / gaps 0 でいちばん健全に見えている裏で、NextMeet の月別を
手で開くと未掲載が15件・17件出た。プレイブック §3 は前から
「3社は互いに取りこぼす」と書いていたが、機械化されていたのは1社だけで、
**散文で「両方見ろ」と書いても、片方しか実装されていないことに
気づける仕組みが無かった**(2026-09-10 に2社目を機械化)。

到達できなかった情報源は `errors` ではなく `sweptSources` に落とす。
`errors` は「巡回そのものが壊れている」の意味で使っていて、
`coverage_sweep_broken`(urgent) が毎日鳴ると読まれなくなる。
巡回できなかった情報源は `audit.py` の `coverage_source_missing` が、
手動巡回の台帳(`manual-sweeps.json`)でも埋まっていない場合だけ鳴らす。

出力: coverage-gaps.json
  audit.py が読んで件数を報告し、健全性メールに出る。
  日次タスクはこの候補を一次情報で裏取りして、掲載するか rejected に落とす。

## 誤検知を抑える設計

LEAFLA は植物全般を扱うので、当サイトの対象外（ダリア園・盆栽・薬用植物の
観察会・ポトスの育成企画など）が大量に混ざる。全部を候補に出すと一覧が埋まり、
**今日いちばん学んだ「対応不要なものを並べると一覧ごと無視される」を繰り返す。**
そこで対象キーワードを含むものだけを候補にする。

取得に失敗した日は「候補ゼロ」ではなく `errors` に積む。
黙って0件になるのが最悪なので、区別できるようにしておく。

Usage:
  python3 scripts/coverage-sweep.py                # 先45日
  python3 scripts/coverage-sweep.py --days 60
  python3 scripts/coverage-sweep.py --self-test    # 判定ロジックだけ検証(通信なし)
"""

import argparse
import html as htmllib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib                 # noqa: E402  取得の引き直し規則は sitelib が単一情報源
from sitelib import today_jst   # noqa: E402  「今日」は sitelib が単一情報源

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, 'coverage-gaps.json')

# 日付別ページ。1日1ページで全国のその日のイベントが並ぶ。
# 先の日付は404になる(2026-08-27時点で約2か月先まで)。404は異常として扱わない。
BASE = 'https://leaf-laboratory.com/blogs/media/event-list-'

# 月別ページ。1ページに全国のその月の会期が並ぶ。
NEXTMEET = 'https://nextmeet.app/plants/monthly/'
NEXTMEET_MIN_MONTHS = 6   # 当月を含む
# もすレコ。の期間まとめ記事(2026-10-25 に手巡回から機械化)。記事は半期ごとに作り直され、
# URL が変わるので、カテゴリ一覧から「開催予定」「まとめ」を題に持つ記事を探して読む。
# 手巡回は agave-event-update の担当だったが、10-23〜25 の3日続けて「未実施」で
# 期限(14日)を切らした。見出しが「2026/10/24,25：<名前>（<所在地>）」の決まった形なので機械で読める
MATOME_INDEX = 'https://mostgreenrecords.com/category/go_place/'
UA = sitelib.BROWSER_UA

# 当サイトの対象。これを含まない候補は範囲外として捨てる。
# LEAFLA は植物全般を載せるので、この絞りが無いと候補の大半がノイズになる
# (実測: 2026-09-06 の44件のうち対象は6件だった)。
IN_SCOPE = (
    'アガベ', 'agave', '多肉', 'サボテン', 'カクタス', 'cactus',
    '塊根', 'コーデックス', 'caudex', 'パキポ', 'グラキリス',
    'ビカクシダ', '麋角', 'platycerium', 'ビザール', 'bizarre',
    '珍奇', 'エケベリア', 'ハオルチア', 'ユーフォルビア',
    'チランジア', 'ティランジア', 'ブロメリア', 'ディッキア',
    'アデニウム', 'ステファニア', 'ユッカ', 'アロエ', 'メセン',
    # ジャンル語を1つも名乗らない回を落とさないための総称。
    # 2026-09-16 に「植物天国『植と食』のマーケット in 白山市場」
    # (9/20-21・新潟・観葉植物の展示即売会・植物ブース11店)を
    # 45日の窓の中で取りこぼしていたのが分かった。LEAFLA の見出しは
    # 「植物天国『植と食』のマーケット…」で、当サイトの対象ジャンル語が
    # 1語も出てこない。2026-09-15 に NextMeet で直したのと同じ穴が
    # LEAFLA 側にも残っていた(あちらは prescoped で前段ごと外した)。
    # ここは前段を外せない(LEAFLA は植物全般を載せる)ので、総称を足して
    # OUT_OF_SCOPE で絞る。実測: in_scope 42→94件、gaps 0→13件、
    # うち一次情報で裏取りして掲載3件・見送り3件。
    '植物', 'ボタニカル', 'botanical', '観葉', 'plants', 'plant',
    # 植木市は掲載対象(listing-policy の outOfScopeGenres.plantFairs)。
    # 「秋の大植木市」のような名前は、上のどの語も持たない
    '植木市',
)

# 対象キーワードを含んでいても、これらが主題なら範囲外。
# listing-policy.json の outOfScopeGenres.genres に対応する。
# **あちらは散文なので機械で読めない。** 写しであることを承知で置いており、
# 片方を足したらもう片方も足す。
#
# NextMeet のように prescoped で通す情報源では、**ここが唯一の関門**になる。
# IN_SCOPE が前段にあるうちは「洋ラン展」も「メダカフェス」も
# 対象語を持たないので自然に落ちていたが、前段を外すと素通りする。
# 2026-09-15 に洋ラン・メダカ・山野草・造園・有用植物を追加した。
OUT_OF_SCOPE = (
    'ダリア', '盆栽', 'ボンサイ', '観察会', '講座', 'ポトス',
    '苔テラリウム', 'テラリウムのみ', '援農', '商談会', '卸し',
    '洋ラン', '洋らん', '東洋蘭', '富貴蘭', '万年青',
    '山野草', '山草', '野草',
    'メダカ', 'めだか', '熱帯魚', 'アクアリウム',
    # 2026-10-05。英字の名前は仮名の語に当たらない。LEAFLA の
    # 「Tailors Market on MEDAKA & Water Plant」(熱帯魚店のメダカ・水草市)が
    # 'plant' で範囲内に入り、'メダカ' をすり抜けて取りこぼし候補に出た。
    # 対象外ジャンルの語は英字の綴りも併せて持つ。
    'medaka', 'aquarium', '水草', 'waterplant',
    '造園', 'ガーデニングショー', '有用植物', 'ハーブ',
    # 2026-09-16 に IN_SCOPE へ総称('植物'など)を足したぶん、
    # LEAFLA が載せる植物世界の残りがここへ流れ込む。実測した雑音だけを足す。
    'バラ展', 'ばら展', 'バラフェス', '薔薇', 'シンポジウム', '苔玉',
    '夜間開園', '絵画', '彫刻', '写真展', '標本', '生け花', 'いけばな',
    'フラワーアレンジ', '寄せ植え', '寄植え', '多年草', 'ラン科', '菊花', '朝顔',
    '角鉢展', '器展', 'うつわ展',
    # 2026-09-21: artworkShows を『売るか』から『主題か』へ改めたので、
    # **対象植物そのものを描いた作品展は掲載対象になった。**
    # だが主題は語では決まらない。ここは候補を絞る粗い網のままにしてあり、
    # '絵画' 等で落ちた候補が掲載相当のことがある。網を緩めると
    # ボタニカルアート・花の絵画が大量に流れ込むので緩めない。
    # **この網に当たったからという理由で見送りを決めないこと。**
    # 落ちるのは候補の発見であって、判断ではない。
)


# 照合の役に立たない共通語。この分野の名前に頻出するので、
# 1語当たっただけでは別イベントを同一と誤認する。
# 実例: 「GREEN HOLIC in KARIYA」の green だけで
# 「Sakuya Green Jam」に一致してしまった(2026-08-27の自己テストで検出)。
# 迷ったら generic に入れる。取りこぼしを見逃すより、
# 候補に多めに出して裏取りで落とすほうが安全。
GENERIC = {
    'vol', 'the', 'and', 'plants', 'plant', 'event', 'events', 'in', 'of',
    'green', 'greens', 'garden', 'gardens', 'botanical', 'botanic',
    'flower', 'flowers', 'market', 'marche', 'market', 'festa', 'fest',
    'festival', 'show', 'jam', 'fes', 'shop', 'store', 'popup', 'pop',
    'sale', 'expo', 'club', 'works', 'factory', 'nursery', 'farm',
    'tokyo', 'japan', 'autumn', 'spring', 'summer', 'winter',
    'day', 'days', 'park', 'base', 'house', 'life', 'style', 'world',
    'イベント', '開催', '販売', '販売会', '即売', '即売会', '出店',
    'マルシェ', '展示', '展示会', 'フェス', 'フェスタ', '第', '記念',
    'プランツ',
    # 2026-10-15。英字の botanical / market / green / garden は前から共通語なのに、
    # 仮名の書き方だけ特徴語として残っていた。見送り「トハメルカド境赤レンガ倉庫
    # 第15回 ボタニカル × オータムフェス」の『ボタニカル』が、NextMeet の
    # 「魚町ボタニカルマーケット」「ボタニカルモンスターズ2027」に、見送り
    # 「風の森マーケット2026」の『マーケット』が「みどりマーケット 2026」に当たり、
    # 見送りの照合(開催日で絞らない)が別の回を「見送り済み」に落としていた
    'ボタニカル', 'マーケット', 'グリーン', 'ガーデン',
    '2026', '2027', '2025',
}

# 共通語だけを詰めて書いた英字の語(greenmarche・plantsmarket など)。
# 2026-10-15。見送り「芝の香り×エケベリア＆アガベ Greenmarche」の特徴語
# greenmarche が、NextMeet の「NOHARA green marche vol.10」の正規化
# (noharagreenmarchevol10)の中に入って当たり、掲載相当の回が
# known_rejected に落ちて候補に出なかった(NextMeet の目視で見つけた)。
# 1語ずつなら GENERIC で落ちる語が、詰めて書くと特徴語に化ける。
_GENERIC_ASCII = sorted((g for g in GENERIC if re.fullmatch(r'[a-z]+', g)),
                        key=len, reverse=True)


def _generic_compound(low):
    """英字の語が GENERIC の英字の語だけで出来ているか(2語以上の連結)。"""
    if not re.fullmatch(r'[a-z]+', low or ''):
        return False
    n = len(low)
    ok = [False] * (n + 1)
    ok[0] = True
    for i in range(n):
        if not ok[i]:
            continue
        for g in _GENERIC_ASCII:
            if low.startswith(g, i):
                ok[i + len(g)] = True
    return ok[n]


def norm(s):
    """比較用に正規化する。全角半角・記号・空白の揺れを潰す。"""
    s = unicodedata.normalize('NFKC', s or '').lower()
    return re.sub(r'[^0-9a-z぀-ヿ㐀-鿿]', '', s)


_TOKEN_RE = re.compile(r'[㐀-鿿]{2,}|[぀-ヿ]{3,}|[A-Za-z0-9]{3,}')
# 日本語のイベント名は漢字・カタカナ・ひらがなが混ざる。上の正規表現は
# 文字クラスごとに切るので、**混ざった3文字の固有名がどのクラスにも
# 届かず、丸ごと消える**。「植ノ宴」は 植(漢1)・ノ(カナ1)・宴(漢1) に
# 割れて照合語が1つも残らず、LEAFLA の
# 「植ノ宴 in KUMAMOTO2026が熊本で開催、…」が掲載済みの
# 「植ノ宴 -4- in 熊本」に当たらなかった(2026-09-17)。
# bare 側には数字を落として包含を見る逃げ道があるが、
# LEAFLA は文なので包含では拾えない。
# 混在の連なりを別に拾う。クラス別の語と併せて集合にするので、
# 既存の語が減ることはない。
_TOKEN_MIXED_RE = re.compile(r'[㐀-鿿぀-ヿ]{3,}')


def _raw_tokens(n):
    """照合語の素の切り出し。クラス別 + 漢字仮名の混在。

    順序は出現順のまま。重複は呼び出し側が集合で潰す。
    """
    out = _TOKEN_RE.findall(n)
    for t in _TOKEN_MIXED_RE.findall(n):
        if t not in out:
            out.append(t)
    # 助詞で区切った語も足す。混在の連なりは助詞ごと1語に取り込むので、
    # 「秋のアガベ食堂」が「のアガベ」「秋のアガベ食堂」になり、LEAFLA の
    # 「内田農園がアガベ食堂2026を開催」(こちらは「がアガベ」)と噛み合わず、
    # 掲載済みの回が取りこぼし候補に出た(2026-09-24)。
    # 前後が仮名以外の1文字の助詞だけを切る。「まるっと」のような
    # ひらがなの固有名の中の「と」は、前後がひらがななので切らない。
    split = _PARTICLE_RE.sub(' ', n)
    if split != n:
        for t in _TOKEN_RE.findall(split) + _TOKEN_MIXED_RE.findall(split):
            if t not in out:
                out.append(t)
    return out


_PARTICLE_RE = re.compile(r'(?<=[㐀-鿿゠-ヿA-Za-z0-9])[のがをでとやにへ](?=[㐀-鿿゠-ヿA-Za-z0-9])')


def tokens(name):
    """イベント名から照合用の特徴語を取る。

    3文字以上の連続した仮名・漢字・英数のかたまり。
    「第1回」「2026」「vol」のような共通語は照合の役に立たないので落とす。
    """
    n = unicodedata.normalize('NFKC', name or '')
    raw = _raw_tokens(n)
    out = []
    for t in raw:
        low = t.lower()
        if re.fullmatch(r'\d+', t):
            continue
        # 「5th」「2nd」「ver」は回数・版数の印で、名前の中身ではない。
        # 純数字と同じ理由で落とす。落とさないと『植縁祭 5th』と
        # 『THE BOTANICAL SHOW 5th』が 5th だけで一致する
        if re.fullmatch(r'\d+(?:st|nd|rd|th)|ver', low):
            continue
        if low in GENERIC or _generic_compound(low):
            continue
        out.append(low)
    return out


def in_scope(title, prescoped=False):
    """この見出しが当サイトの対象ジャンルにあたるか。

    `prescoped` は「その情報源が既に植物イベントだけを並べている」の意。
    IN_SCOPE の語を要求するのは、LEAFLA のように
    「<会場>で<名前>を開催、アガベや塊根植物を展開」という**文**が来る
    情報源に対してだけ有効な絞り込みで、NextMeet の月別ページのように
    **イベント名そのもの**が来る情報源に当てると、名前にジャンル語を
    持たない回（「緑楽宴」「植祭」「BOTANICBOMB vol.11」）が全部落ちる。
    その場合は OUT_OF_SCOPE だけを当てる。
    """
    n = norm(title)
    if not prescoped and not any(norm(k) in n for k in IN_SCOPE):
        return False
    if any(norm(k) in n for k in OUT_OF_SCOPE):
        return False
    return True


def fetch(url, timeout=20):
    """取得。引き直しの規則は sitelib.fetch_text が単一情報源(2026-09-17)。

    2026-09-17 に LEAFLA の日付ページ2枚が 503 で落ち、
    `coverage_sweep_broken`(urgent) が鳴った。手元から引くと200で返る。
    503 は「あとで来い」という返事なので引き直す。404/403 は引き直さない。
    """
    return sitelib.fetch_text(url, timeout=timeout, ua=UA)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_NO_REDIRECT = urllib.request.build_opener(_NoRedirect)
# 日付頁の無い日(LEAFLA の掲載範囲より先)は 301 で月別頁へ飛ばされる。飛び先を読むと
# 月の全件をその日の回として照合し、掲載済みの回が日付違いで取りこぼし候補に出る(2026-11-11 に15件)。
DAY_PAGE_MISSING = (301, 302, 303, 307, 308, 404)


def fetch_day(url, timeout=20, retries=2, wait=3.0):
    """LEAFLA の日付頁。リダイレクトを追わず HTTPError で返す。引き直しの規則は fetch_text と同じ"""
    req = urllib.request.Request(sitelib.request_url(url),
                                 headers={'Accept-Language': 'ja', 'User-Agent': UA})
    for attempt in range(retries + 1):
        try:
            with _NO_REDIRECT.open(req, timeout=timeout) as r:
                return sitelib.decode_html(r.read(), r.headers.get('Content-Type'))
        except urllib.error.HTTPError as ex:
            if not sitelib.should_retry_status(ex.code) or attempt == retries:
                raise
            time.sleep(wait)
        except Exception:                             # noqa: BLE001
            if attempt == retries:
                raise
            time.sleep(wait)


def pref_short(p):
    """都道府県を「東京」「京都」「北海道」の形にする。都道府県でなければ空"""
    p = (p or '').strip()
    if p in sitelib.PREF_TO_REGION:
        return p
    if p[-1:] in ('都', '道', '府', '県') and p[:-1] in sitelib.PREF_TO_REGION:
        return p[:-1]
    return ''


# 都道府県の接尾辞つきの形(「東京都」「京都府」「北海道」「茨城県」)
PREF_FULL = sitelib.PREF_FULL
_PREF_FULL_RE = re.compile('|'.join(sorted(map(re.escape, PREF_FULL.values()), key=len, reverse=True)))
# 都道府県の直後の市区町村。句読点・空白・数字・括弧の手前まで、9字以内
_MUNI_RE = re.compile(r'[^\s\d()（）/／|｜・,、。:：〒]{1,9}?[市区町村]')
_GUN_RE = re.compile(r'^[^\s\d()（）/／|｜・,、。:：〒市区町村郡]{1,5}郡')


def pref_in_text(text):
    """文に「東京都」「茨城県」の形(接尾辞つき)で出る都道府県が1つだけならその短い形。0か2つ以上なら空。
    接尾辞の無い「京都」は数えない(「京都みどりのマルシェ ベンケイソウ」は大阪で開かれる)。
    「東京都府中市」は東京と京都の2つに読めるので空になり、照合を絞らない側に倒れる"""
    t = unicodedata.normalize('NFKC', text or '')
    found = {p for p, full in PREF_FULL.items() if full in t}
    return found.pop() if len(found) == 1 else ''


def muni_of(text):
    """住所の市区町村(「東京都江東区豊洲3丁目」→「江東区」)。都道府県を接尾辞つきで書いた直後だけを読み、読めなければ空。
    政令市は市まで(「大阪府大阪市住之江区」→「大阪市」)、郡は落とす(「愛知県西春日井郡豊山町」→「豊山町」)。
    「兵庫県立フラワーセンター / 兵庫県加西市…」のように施設名が県名で始まるときは、市区町村が続く方を採る"""
    t = unicodedata.normalize('NFKC', text or '')
    for m in _PREF_FULL_RE.finditer(t):
        rest = _GUN_RE.sub('', t[m.end():].lstrip())
        mm = _MUNI_RE.match(rest)
        if mm and len(mm.group(0)) >= 2:
            return mm.group(0)
    return ''


def munis_of(text):
    """文に並べて書かれた市区町村をすべて(「福岡県春日市・福岡市西区」→ [春日市, 福岡市])。
    2か所の会場で開く回は、場所の文に市区町村を「・」で並べる。muni_of は最初の1つしか読まないので、
    2か所目で開く日の掲載済みの回が場所の照合で外れ、取りこぼしに残った(2026-11-22 ハートンフェス。
    名前は当たっていたので、記録どおり aliases を足しても消えなかった)。
    県を書いた直後から読み、区切り(・、,/)の後に市区町村が続く限り読む。政令市は市まで"""
    t = unicodedata.normalize('NFKC', text or '')
    out = []
    for m in _PREF_FULL_RE.finditer(t):
        rest = _GUN_RE.sub('', t[m.end():].lstrip())
        while True:
            mm = _MUNI_RE.match(rest)
            if not (mm and len(mm.group(0)) >= 2):
                break
            out.append(mm.group(0))
            rest = rest[mm.end():]
            ward = _WARD_RE.match(rest) if mm.group(0).endswith('市') else None
            if ward:
                rest = rest[ward.end():]
            if rest[:1] not in ('・', '、', ',', '/', '／'):
                break
            rest = _GUN_RE.sub('', rest[1:].lstrip())
    return list(dict.fromkeys(out))


# 政令市の後ろの区(「福岡市西区」の「西区」)。munis_of が次の区切りまで読み飛ばす
_WARD_RE = re.compile(r'[^\s\d()（）/／|｜・,、。:：〒市区町村]{1,4}区')


def keep_title(by_day, extra, day, title, **hints):
    """(日付, 見出し) を積む。同じ日の同じ見出しは1回だけ。hints(alts・span・pref・place)は照合(judge)に渡す"""
    if title in by_day.setdefault(day, []):
        return False
    by_day[day].append(title)
    hints = {k: v for k, v in hints.items() if v}
    if hints:
        extra[(day, title)] = hints
    return True


def extract_titles(html):
    """記事リンクのテキストを重複なしで取る。

    LEAFLA の日付別ページは、その日のイベントを /blogs/media/topics… への
    リンクで並べている。リンク文字列に「イベント名＋会場」が入る。
    """
    titles = []
    seen = set()
    for m in re.finditer(
            r'<a\b[^>]*href="[^"]*/blogs/media/topics[^"]*"[^>]*>(.*?)</a>',
            html, re.S | re.I):
        txt = re.sub(r'<[^>]+>', ' ', m.group(1))
        # &amp; を戻さないと「PLANT &amp; POT」が norm で "plantamppot" になり、
        # 掲載済みの「PLANT & POT」と一致しない(2026-08-31に取りこぼしを誤検知)
        txt = htmllib.unescape(txt)
        txt = re.sub(r'\s+', ' ', txt).strip()
        if txt and txt not in seen:
            seen.add(txt)
            titles.append(txt)
    return titles


def _ld_events(node):
    if isinstance(node, dict):
        if node.get('@type') == 'Event':
            yield node
        for v in node.values():
            yield from _ld_events(v)
    elif isinstance(node, list):
        for v in node:
            yield from _ld_events(v)


def extract_leafla_events(html):
    """日付頁の構造化データから {催しの名前: 手がかり(span・pref・place・org・desc)} を取る。

    リンクの文字列は名前だけで、どこの誰の催しかが分からない。名前だけで当てると、同じ日の別の回の名前に当たって
    取りこぼしが消え、名前に植物の語が無い催しは見もしない。頁の先頭から20件までしか入っていないので、
    無い見出しは従来どおり名前だけで見る。開始日の欄には頁の日付が入っているので、span は頁の日から最終日まで"""
    out = {}
    for m in re.finditer(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            doc = json.loads(m.group(1))
        except ValueError:
            continue
        for x in _ld_events(doc):
            name = re.sub(r'\s+', ' ', str(x.get('name') or '')).strip()
            loc = x.get('location') if isinstance(x.get('location'), dict) else {}
            adr = loc.get('address') if isinstance(loc.get('address'), dict) else {}
            street = str(adr.get('streetAddress') or '')
            ig = re.search(r'instagram\.com/([\w.]+)', str((x.get('organizer') or {}).get('url') or ''))
            days = []
            try:
                a = date.fromisoformat(str(x.get('startDate'))[:10])
                b = date.fromisoformat(str(x.get('endDate') or x.get('startDate'))[:10])
                days = [(a + timedelta(days=i)).isoformat() for i in range(min((b - a).days, 400) + 1)]
            except ValueError:
                pass
            if name:
                out[name] = {k: v for k, v in (
                    ('span', days), ('pref', pref_in_text(street)), ('place', f"{loc.get('name') or ''} / {street}"),
                    ('org', ig.group(1).lower() if ig else ''), ('desc', str(x.get('description') or ''))) if v}
    return out


def extract_nextmeet(html):
    """月別ページから (開催日, イベント名, 県, 場所) を取る。

    日付行 `2026/9/13(日)` が h3 の**直前**に出る。位置順に並べて、
    直近の日付行を持ち越す。最初の h3（「この月に見つかりやすい植物・雑貨」）は
    日付行より前にあるので、日付が無いものを捨てれば自然に落ちる。
    県は日付と h3 の間にある「<県>の植物イベントを見る」のリンク(2026-11-05)。次の h3 だけが使う。
    場所は h3 の後ろの「会場 / 住所」の行(2026-11-06)。直前の h3 の札のもの。照合(judge)が市区町村を読む
    """
    marks = []
    for m in re.finditer(r'(20\d\d)/(\d{1,2})/(\d{1,2})\([日月火水木金土]\)', html):
        marks.append((m.start(), 'd',
                      f'{int(m.group(1)):04d}-{int(m.group(2)):02d}-'
                      f'{int(m.group(3)):02d}'))
    for m in re.finditer(r'aria-label="([^"]+?)の植物イベントを見る"', html):
        marks.append((m.start(), 'p', pref_short(m.group(1))))
    for m in re.finditer(r'<h3\b[^>]*>(.*?)</h3>', html, re.S | re.I):
        txt = re.sub(r'<[^>]+>', ' ', m.group(1))
        txt = htmllib.unescape(txt)
        txt = re.sub(r'\s+', ' ', txt).strip()
        if txt:
            marks.append((m.start(), 'h', txt))
    for m in re.finditer(r'<p class="min-w-0 text-xs text-slate-500[^"]*">(.*?)</p>', html, re.S | re.I):
        marks.append((m.start(), 'v', _plain(m.group(1))))
    marks.sort()
    out, day, pref = [], None, ''
    for _pos, kind, val in marks:
        if kind == 'd':
            day = val
        elif kind == 'p':
            pref = val
        elif kind == 'v':
            if out and not out[-1][3]:
                out[-1][3] = val
        else:
            if day:
                out.append([day, val, pref, ''])
            pref = ''
    return [tuple(x) for x in out]


def sweep_nextmeet(days, sleep=0.7):
    """月別ページを先 days 日ぶんが収まる月数だけ取る。

    返すのは LEAFLA と同じ (日付, [イベント名]) の並びと、照合に渡す県(extra)。
    到達できなかった場合は理由を返す。errors には積まない。
    """
    today = date.fromisoformat(today_jst())
    last = today + timedelta(days=days)
    months, y, m = [], today.year, today.month
    while (y, m) <= (last.year, last.month) and len(months) < 12:
        months.append(f'{y:04d}-{m:02d}')
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    # 日数の窓に足りなくても当月+5か月は必ず見る。大型の回と主催の年間予定は
    # 4〜5か月前に出る(BTS 2nd・HORTISAN・THE BOTANICAL WORLD vol.4 は11〜12月に翌4〜5月の回を告知)。
    # 上の while を抜けた時点で (y, m) はまだ取っていない次の月を指す。先に進めてから足すと1か月飛ばす。
    while len(months) < NEXTMEET_MIN_MONTHS:
        months.append(f'{y:04d}-{m:02d}')
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)

    by_day, extra, fetched, notes = {}, {}, 0, []
    for ym in months:
        try:
            html = fetch(NEXTMEET + ym)
        except Exception as e:                      # noqa: BLE001
            notes.append(f'{ym}: {type(e).__name__} {e}')
            continue
        rows = extract_nextmeet(html)
        if not rows:
            notes.append(f'{ym}: 見出しを1件も抽出できなかった'
                         f'(ページ構造が変わった可能性 / {len(html)}バイト)')
            continue
        fetched += 1
        for day, title, pref, place in rows:
            # 上は切らない。取った月のぶんは全部見る(上のコメント)
            if day < today.isoformat():
                continue
            keep_title(by_day, extra, day, title, pref=pref, place=place)
        time.sleep(sleep)

    pages = [(k, by_day[k]) for k in sorted(by_day)]
    return pages, extra, fetched, notes


_MATOME_LINK = re.compile(r'<a\b[^>]*href="(https://mostgreenrecords\.com/go_place/\d+/)"[^>]*>(.*?)</a>',
                          re.S | re.I)
_MATOME_H2 = re.compile(r'<h2\b[^>]*class="wp-block-heading"[^>]*>(.*?)</h2>', re.S | re.I)
# NFKC 後の形: 「2026/10/24,25:秋の多肉植物・サボテン展示会(埼玉県川口市)」「2026/9/19~21:…」
_MATOME_HEAD = re.compile(r'^(20\d\d)/(\d{1,2})/(\d{1,2})[^:]{0,12}:\s*(.+?)\s*(?:\(([^()]*)\))?\s*$')


def _plain(fragment):
    t = htmllib.unescape(re.sub(r'<[^>]+>', ' ', fragment))
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', t)).strip()


def extract_matome_articles(html):
    """カテゴリ一覧から「開催予定の…まとめ」記事の URL(並び順・重複なし)"""
    out = []
    for m in _MATOME_LINK.finditer(html):
        t = _plain(m.group(2))
        if 'まとめ' in t and '開催予定' in t and m.group(1) not in out:
            out.append(m.group(1))
    return out


def extract_matome(html):
    """まとめ記事から (開始日, イベント名, 県, 所在地) を取る。見出しの末尾の(所在地)は名前から外す"""
    out = []
    for m in _MATOME_H2.finditer(html):
        h = _MATOME_HEAD.match(_plain(m.group(1)))
        if not h:
            continue                                  # 「引き続き追記予定」など
        y, mo, d, name = int(h.group(1)), int(h.group(2)), int(h.group(3)), h.group(4)
        try:
            day = date(y, mo, d).isoformat()
        except ValueError:
            continue
        out.append((day, name, pref_in_text(h.group(5) or ''), h.group(5) or ''))
    return out


def sweep_matome(sleep=0.7):
    """もすレコ。のまとめ記事から (日付, [イベント名]) の並びと、照合に渡す県(extra)を取る。窓では切らない
    (記事は先の半期ぶんしか載せない)。到達できなかった理由は notes に返す。errors には積まない"""
    today = today_jst()
    try:
        idx = fetch(MATOME_INDEX)
    except Exception as e:                          # noqa: BLE001
        return [], {}, 0, [f'一覧: {type(e).__name__} {e}']
    urls = extract_matome_articles(idx)[:3]
    if not urls:
        return [], {}, 0, ['一覧に「開催予定…まとめ」の記事が見つからない'
                           f'(ページ構造が変わった可能性 / {len(idx)}バイト)']
    by_day, extra, fetched, notes = {}, {}, 0, []
    for u in urls:
        try:
            html = fetch(u)
        except Exception as e:                      # noqa: BLE001
            notes.append(f'{u}: {type(e).__name__} {e}')
            continue
        rows = extract_matome(html)
        if not rows:
            notes.append(f'{u}: 見出しを1件も抽出できなかった(ページ構造が変わった可能性 / {len(html)}バイト)')
            continue
        fetched += 1
        for day, name, pref, place in rows:
            if day < today:
                continue
            keep_title(by_day, extra, day, name, pref=pref, place=place)
        time.sleep(sleep)
    return [(k, by_day[k]) for k in sorted(by_day)], extra, fetched, notes


# 4つ目。掲載済みシリーズの主催が自分のサイトに並べている「イベント一覧」(2026-10-29 に手巡回から機械化)。
# 台帳 organizer-official-index(staleDays 14)は 10-14 を最後に15日回らず期限を切らした。
# event-monitor は「ブラウザ要」と書いて回さなかったが、描画の要る頁はフラリエの1枚だけで、
# 残りは curl で読める。見る頁は listing-policy.json の coverageSources.required['organizer-index'].pages
ORG_INDEX_HORIZON = 180   # 主催は3か月以上前から一覧に出す(GreenSnap の11月回は9月に出ていた)
_ORG_FULL_DATE = re.compile(r'(20\d\d)\s*[年./-]\s*(\d{1,2})\s*[月./-]\s*(\d{1,2})')
_ORG_MD_DATE = re.compile(r'(?<![\d./])(\d{1,2})\s*[月/]\s*(\d{1,2})(?!\d)')
# 日付の前後に催しの語が無ければ候補にしない(ナビの行や放送日の行を拾わない)
_ORG_EVENT_WORDS = ('開催', '即売', '販売会', 'マルシェ', 'フェス', '祭', '展示', 'フェア',
                    'イベント', 'ポップアップ', 'marche', 'market', 'fes', 'fair', 'expo',
                    'pop up', 'popup', 'event')
# 日付の行そのものがこれを言っていれば、催しの日ではない(セールの期限・締切・発売日・休業日)
_ORG_NOT_EVENT = ('セール', 'sale', '%off', '割引', 'クーポン', '締切', '締め切り', '〆切',
                  '放送', '掲載', '発売', 'release', '入荷', '発送', '休業', '定休', '休園', '営業')


def org_page_lines(html):
    """HTML を見たままの行に分ける(script/style を落とし、ブロック要素の終わりで改行)"""
    s = re.sub(r'<(script|style|noscript)\b[^>]*>.*?</\1\s*>', ' ', html, flags=re.S | re.I)
    s = re.sub(r'<br\s*/?>|</(?:p|div|li|h[1-6]|tr|td|th|dt|dd|section|article|a)\s*>', '\n',
               s, flags=re.I)
    out = []
    for line in htmllib.unescape(re.sub(r'<[^>]+>', ' ', s)).splitlines():
        line = re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', line)).strip()
        if line:
            out.append(line)
    return out


def org_line_dates(line, today, horizon=ORG_INDEX_HORIZON, anchor=None):
    """行に書かれた日付(年まで書いた日付があればそれだけ。同じ行の「11月1日」は会期の続き)。
    年の無い日付は、anchor(直前に年まで書いた日付)があればその日以降でいちばん近い年、
    無ければ今年か来年のうち今日から horizon 日以内に入るほうと読む。
    終わった回の「3月14日」を来年の3月と読まないため(2026-10-29 の Jolie Nursery の終了欄)。
    返すのは今日から horizon 日以内の日付だけ。年まで書いた日付は2つ目に返す(過去でも)"""
    out, full_dates = [], []
    full = _ORG_FULL_DATE.findall(line)
    if full:
        for y, m, d in full:
            try:
                full_dates.append(date(int(y), int(m), int(d)))
            except ValueError:
                pass
        out = list(full_dates)
    else:
        for m, d in _ORG_MD_DATE.findall(line):
            base = anchor - timedelta(days=1) if anchor else today
            for y in (base.year, base.year + 1):
                try:
                    x = date(y, int(m), int(d))
                except ValueError:
                    continue
                if x >= base and (anchor or (x - today).days <= horizon):
                    out.append(x)
                    break
    return [x for x in out if 0 <= (x - today).days <= horizon], full_dates


def org_dated_items(lines, today, horizon=ORG_INDEX_HORIZON, event_words=True):
    """一覧の行から (開始日, 見出し) を取る。先の日付を書いた行ごとに、前1行と後ろ4行を見出しにする
    (一覧は「日付→場所→名前」とも「名前→日付」とも並ぶ)。同じ回の2日目や時刻の行
    (直前の候補から8行以内で3日以内)は畳む。event_words=False は回の個別頁を読むとき
    (頁そのものが1つの回なので、日付の前後に催しの語を求めない)"""
    items, last_i, last_d = [], -99, None
    anchor, anchor_i = None, -99
    for i, line in enumerate(lines):
        in_anchor = i - anchor_i <= 8
        ds, full = org_line_dates(line, today, horizon,
                                  anchor=anchor if in_anchor else None)
        if full:
            anchor, anchor_i = min(full), i
        if not ds or any(w in line.lower() for w in _ORG_NOT_EVENT):
            continue
        d0 = min(ds)
        if last_d is not None and i - last_i <= 8 and abs((d0 - last_d).days) <= 3:
            continue
        # 年の無い日付が直前の年月日の見出しの続き(会期中で初日が過ぎた回の「2日目」の行)なら、
        # 見出しは年月日の行から取る。日時の行から取ると名前の無い見出しになる(春日店・小戸店の行)
        start = anchor_i if (not full and in_anchor) else i
        ctx = ' '.join(lines[max(0, start - 1): start + 5])[:240]
        if event_words and not any(w in ctx.lower() for w in _ORG_EVENT_WORDS):
            continue
        items.append((d0.isoformat(), ctx))
        last_i, last_d = i, d0
    return items


def org_link_targets(html, base, pattern):
    """一覧から個別頁へのリンク(pattern に当たる URL)を、出てきた順に重複なしで取る"""
    from urllib.parse import urljoin
    out = []
    for m in re.finditer(r'<a\b[^>]*\bhref="([^"#]+)"', html, re.I):
        u = urljoin(base, htmllib.unescape(m.group(1)))
        if re.search(pattern, u) and u not in out:
            out.append(u)
    return out


def org_page_title(html):
    """頁の題から回の名前を取る(「回の名前 – サイト名」のサイト名を落とす)"""
    m = re.search(r'<title[^>]*>(.*?)</title>', html, re.S | re.I)
    t = _plain(m.group(1)) if m else ''
    return re.split(r'\s+[–|-]\s+', t)[0].strip()


def sweep_organizer_index(sleep=0.7):
    """主催公式の一覧から (日付, [見出し]) と、照合に渡す県(extra)を取る。
    follow のある頁は一覧が名前だけなので、当たる個別頁を開いて日時を読み、見出しは頁の題にする。
    genreWord の頁(服の店のお知らせ欄など)は、見出しにジャンル語がある項目だけ残す。
    1枚でも読めなければ notes に残す。呼び出し側は全部読めた日だけ ok にし、
    読めなかった日は台帳 organizer-official-index が代わる"""
    spec = ((load_json('listing-policy.json', {}).get('coverageSources') or {})
            .get('required') or {}).get('organizer-index') or {}
    pages_cfg = spec.get('pages') or []
    today = date.fromisoformat(today_jst())
    by_day, extra, fetched, notes = {}, {}, 0, []
    if not pages_cfg:
        notes.append('listing-policy.json の coverageSources.required.organizer-index.pages が空')

    def keep(day, title, need_genre, pref='', place=''):
        if need_genre and not in_scope(title):
            return
        keep_title(by_day, extra, day, title, pref=pref, place=place)

    for pc in pages_cfg:
        url = pc.get('url') or ''
        try:
            html = fetch(url)
        except Exception as e:                      # noqa: BLE001
            notes.append(f'{url}: {type(e).__name__} {e}')
            continue
        need_genre = bool(pc.get('genreWord'))
        if pc.get('follow'):
            targets = org_link_targets(html, url, pc['follow'])
            if not targets:
                notes.append(f'{url}: 個別頁へのリンクが1件も無い(頁の作りが変わった可能性 / {len(html)}バイト)')
                continue
            failed = False
            for t in targets[:12]:
                time.sleep(sleep)
                try:
                    sub = fetch(t)
                except Exception as e:              # noqa: BLE001
                    notes.append(f'{t}: {type(e).__name__} {e}')
                    failed = True
                    continue
                items = org_dated_items(org_page_lines(sub), today, event_words=False)
                if items:
                    keep(items[0][0], org_page_title(sub) or items[0][1], need_genre)
            if failed:
                continue
        else:
            lines = org_page_lines(html)
            if len(lines) < 5:
                notes.append(f'{url}: 本文が読めない(描画の要る頁の可能性 / {len(html)}バイト)')
                continue
            # 見出しは日付の前後の行なので、場所の行(「茨城県水戸市|…」)が入っていれば県が読める
            for day, title in org_dated_items(lines, today):
                keep(day, title, need_genre, pref_in_text(title), title)
        fetched += 1
        time.sleep(sleep)
    return [(k, by_day[k]) for k in sorted(by_day)], extra, fetched, len(pages_cfg), notes


# 5つ目。PUKUBOOK の全国イベント一覧(2026-11-05 に手巡回から機械化)。
# 台帳 pukubook-events(staleDays 7)は 10-28 を最後に8日回らず期限を切らした。
# 「自動で読めない情報源」として台帳に置いていたが、頁は静的な HTML で curl で読める。
# トップ(/events/)は近い日付の20件ほどしか並べない(2026-09-17)ので、トップから辿れる
# 地域別の頁(/events/area/<地域>。各20件)も読む。手巡回はトップだけを見ていた。
# 地域別の頁には「12月」「毎年4月ごろ」のような日付の無い札(予測)も並ぶ。年月日のある札だけを見る
PUKUBOOK = 'https://pukubook.jp/events/'
# 先の回には過去の開催からの予測が混ざる(PUKUBOOK 自身がそう書いている)。主催公式の一覧と同じ窓にする
PUKUBOOK_HORIZON = ORG_INDEX_HORIZON
_PK_CARD = re.compile(r'<p class="date">(.*?)</p>\s*<h3>\s*<a\b[^>]*>(.*?)</a>\s*'
                      r'(?:<span>(.*?)</span>)?\s*</h3>(?:\s*<p class="spotName">(.*?)</p>)?',
                      re.S | re.I)
_PK_START = re.compile(r'^(20\d\d)年(\d{1,2})月(\d{1,2})日')
# NFKC の後なので「～」は「~」になっている。終わりは「~8日」「~9月26日」「~2027年1月3日」
_PK_END = re.compile(r'^[^~]*~\s*(?:(20\d\d)年)?(?:(\d{1,2})月)?(\d{1,2})日')


def extract_pukubook(html):
    """一覧の札から (開始日, 終了日, 名前, 英名, 県, 県と会場) を取る。年月日の無い札は捨てる"""
    out = []
    for m in _PK_CARD.finditer(html):
        d = _plain(m.group(1))
        s = _PK_START.match(d)
        if not s:
            continue
        try:
            start = date(int(s.group(1)), int(s.group(2)), int(s.group(3)))
        except ValueError:
            continue
        end = start
        e = _PK_END.match(d[s.end():])
        if e:
            y, mo, dd = int(e.group(1) or start.year), int(e.group(2) or start.month), int(e.group(3))
            for yy in (y, y + 1):           # 年をまたぐ会期(12月30日~1月3日)は翌年
                try:
                    x = date(yy, mo, dd)
                except ValueError:
                    break
                if x >= start:
                    end = x
                    break
        spot = _plain(m.group(4) or '')
        pref = spot.split('/')[0].strip() if '/' in spot else ''
        out.append((start, end, _plain(m.group(2)), _plain(m.group(3) or ''), pref, spot))
    return out


def sweep_pukubook(sleep=0.7):
    """トップと地域別の頁から (日付, [名前]) を取る。日付は開始日(始まっていれば今日)。
    extra は (日付, 名前) → {'alts': [英名], 'span': [会期の日付], 'pref': 県}。照合(judge)が使う。
    全部の頁を読めた日だけ呼び出し側が ok にし、読めない日は台帳 pukubook-events が代わる"""
    today = date.fromisoformat(today_jst())
    last = today + timedelta(days=PUKUBOOK_HORIZON)
    try:
        top = fetch(PUKUBOOK)
    except Exception as e:                          # noqa: BLE001
        return [], {}, 0, 1, [f'{PUKUBOOK}: {type(e).__name__} {e}']
    urls = [PUKUBOOK] + org_link_targets(top, PUKUBOOK, r'/events/area/[^/?#]+$')
    by_day, extra, fetched, notes = {}, {}, 0, []
    if len(urls) == 1:
        notes.append('トップに地域別の頁へのリンクが無い(頁の作りが変わった可能性)')
    for i, u in enumerate(urls):
        html = top
        if i:
            time.sleep(sleep)
            try:
                html = fetch(u)
            except Exception as e:                  # noqa: BLE001
                notes.append(f'{u}: {type(e).__name__} {e}')
                continue
        cards = extract_pukubook(html)
        if not cards:
            # 地方の頁は札が全部「3月」「仮予定」のような日付の無い予測のことがある(甲信越 2026-12)。
            # 札そのものが読めていれば頁は壊れていない
            raw = len(_PK_CARD.findall(html))
            if raw:
                print(f'  pukubook: {u}: 札 {raw} 件はどれも年月日が無い(予測のみ)', file=sys.stderr)
                fetched += 1
                continue
            notes.append(f'{u}: 札を1件も抽出できなかった(頁の作りが変わった可能性 / {len(html)}バイト)')
            continue
        fetched += 1
        for start, end, name, en, pref, spot in cards:
            if end < today or start > last:
                continue
            day = max(start, today)
            # トップと地域別の頁に同じ札が出るので、同じ日の同じ名前は1回
            keep_title(by_day, extra, day.isoformat(), name,
                       alts=[en] if en and en != name else [],
                       span=[(day + timedelta(days=k)).isoformat()
                             for k in range(min((end - day).days, 30) + 1)],
                       pref=pref, place=spot)
    return [(k, by_day[k]) for k in sorted(by_day)], extra, fetched, len(urls), notes


def load_json(path, default):
    try:
        with open(os.path.join(REPO, path), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def build_index():
    """掲載済み・見送り済みの照合表を作る。

    掲載済みは「その日に会期がかかっているもの」だけを見る。
    同名のシリーズが別の日にあるとき、別回を掲載済みと誤認しないため。
    """
    d = load_json('events.json', [])
    evs = d['events'] if isinstance(d, dict) else d
    by_day = {}
    for e in evs:
        s = (e.get('date') or '')[:10]
        t = (e.get('dateEnd') or e.get('date') or '')[:10]
        if not s:
            continue
        try:
            ds = datetime.strptime(s, '%Y-%m-%d').date()
            de = datetime.strptime(t or s, '%Y-%m-%d').date()
        except ValueError:
            continue
        cur = ds
        while cur <= de and (cur - ds).days <= 400:
            by_day.setdefault(cur.isoformat(), []).append(e)
            cur += timedelta(days=1)

    rej = load_json('rejected-events.json', {})
    # 見送りの記録は名前に加えて aliases も照合に使う。英語名で記録した回が
    # 日本語の見出しで出ると一致しない(sumori open garden 対 スモリオープンガーデン)
    # 見送りは (名前, 開催日, 終了日) で持つ。日付で絞らないと、共通語の多い名前が
    # 別の日の見送りに当たって取りこぼしが消える(rejected_date_ok)
    rejected = []
    for i in (rej.get('items') or []):
        # (名前, 開始, 終了, 場所の書いてある記録の名前)。
        # seriesWide: 毎月の交換会のように、同じ型で回を重ねるシリーズを1件で見送る記録。日付で絞らないので、
        # 語の一致(matches)ではなく sitelib.series_rejected で当てる
        if i.get('seriesWide') is True:
            rejected.append((i, None, None, i.get('name') or ''))
            continue
        d0 = str(i.get('eventDate') or '')[:10] or None
        d1 = str(i.get('eventDateEnd') or '')[:10] or None
        for n in [i.get('name') or ''] + [a for a in (i.get('aliases') or []) if a]:
            rejected.append((n, d0, d1, i.get('name') or ''))
    return by_day, rejected


# 見送りの記録と候補を同じ回とみなす日付の幅。見送りは開始日(eventDate)しか
# 持たないことが多いので、会期の途中の日のページ(LEAFLA は1日1ページ)でも当たるよう、
# 開始の前日から REJECTED_SPAN_DAYS 日後までを同じ回とみなす。eventDateEnd が
# あればそちらを使う。2026-10-26 の目視照合で、日付を見ずに当たっていた見送りが
# 3件の取りこぼしを隠していた(11/8 道の駅 仁保の郷の「多肉植物販売会」が 9/27 の
# にしかたの見送りに、12/6 の「Green marché 花の湯」が 9/24 の博多阪急の見送りに、
# 11/28 の「晩秋の古典園芸植物展」が 9/26 の秋の展に当たっていた)
REJECTED_SPAN_DAYS = 31


def rejected_date_ok(start, end, days, stated=False):
    """見送りの記録(開始日 start・終了日 end)が、候補の日付 days のどれかと同じ回になりうるか。
    日付の無い記録は従来どおり名前だけで当てる。
    stated は days が見出し自身の書いた開催日のとき。終了日の無い記録にも REJECTED_SPAN_DAYS の幅を
    取らず、開始日の前後1日だけで当てる。幅を取ると、同じ店の別の回の見送りに店名で当たって消える
    (12/12 の『だいだら植物店がiggy pop upを12月12日に開催』が 11/23 の VESSEL meets だいだら植物店に)"""
    if not start:
        return True
    try:
        s0 = date.fromisoformat(start)
        s1 = date.fromisoformat(end) if end else (s0 if stated else s0 + timedelta(days=REJECTED_SPAN_DAYS))
    except ValueError:
        return True
    for k in days:
        try:
            d = date.fromisoformat(k)
        except ValueError:
            continue
        if s0 - timedelta(days=1) <= d <= s1 + timedelta(days=1):
            return True
    return False


DATE_IN_TITLE = re.compile(r'(\d{1,2})\s*[月/]\s*(\d{1,2})\s*日?')
ADDED_PREFIX = re.compile(r'^\s*\d{1,2}\s*/\s*\d{1,2}\s*追加\s*')


def dates_in_title(title, page_day, horizon=400):
    """本文に書かれた開催日を拾う。

    LEAFLA の「08/28 追加 …が9月27日に開催」のような新着告知は、
    その日のイベントではないのに45日ぶんの日付ページすべてに出る。
    ページの日付だけで照合すると毎日「取りこぼし」に出続けるので、
    文中の日付でも掲載済みかどうかを見る。
    """
    out = set()
    base = date.fromisoformat(page_day)
    t = unicodedata.normalize('NFKC', title)
    # 先頭の「08/28 追加」はLEAFLA側の掲載日。開催日と読むと翌年に化ける
    t = re.sub(r'^\s*\d{1,2}\s*/\s*\d{1,2}\s*追加\s*', '', t)
    for mm, dd in DATE_IN_TITLE.findall(t):
        mm, dd = int(mm), int(dd)
        if not (1 <= mm <= 12 and 1 <= dd <= 31):
            continue
        for y in (base.year, base.year + 1):
            try:
                d = date(y, mm, dd)
            except ValueError:
                continue
            if 0 <= (d - base).days <= horizon:
                out.add(d.isoformat())
                break
    return out


PAREN_SUFFIX_RE = re.compile(r'\s*[（(][^（）()]*[）)]\s*$')


# この数以上の主催が催しの名前に使う語は、それだけでは同じ回の証拠にならない(「初売り」「ビカクシダ」「多肉植物展」)
COMMON_WORD_ORGS = 4
_common = None


def common_words():
    """events.json の名前と別名から数える。手で並べた GENERIC は、載せる催しが増えるほど足りなくなる"""
    global _common
    if _common is None:
        d = load_json('events.json', [])
        orgs = {}
        for e in (d['events'] if isinstance(d, dict) else d):
            who = (e.get('organizerIg') or e.get('organizer') or e.get('slug') or '').lower()
            for n in [e.get('name') or ''] + list(e.get('aliases') or []):
                for t in tokens(n):
                    orgs.setdefault(t, set()).add(who)
        _common = {t for t, v in orgs.items() if len(v) >= COMMON_WORD_ORGS}
    return _common


def matches(title, name, bare=False):
    """候補のリンク文字列が、こちらのイベント名を指しているか。

    LEAFLA の文字列は「<会場>で<イベント名>を開催、…」のような文なので、
    こちらの名前の特徴語がその中に出てくるかで見る。
    2語以上一致、または5文字以上の語が1つ一致したら同じとみなす。

    `bare` は「候補が文ではなくイベント名そのもの」の意(NextMeet の月別)。
    **この関数は全体が「長い文の中に短い名前が出るか」を見る向きに
    できていて、同値の検査が1つも無い。**文どうしを比べている限り
    それで足りていたが、名前どうしを比べると
    「ナゴリバ」対「ナゴリバ」が一致しない(4文字なので包含の下限6にも
    特徴語の下限5にも届かない)。2026-09-15 に NextMeet の見出しを
    素通しにしたところ、掲載済みの回が10件中5件、取りこぼしとして出た。
    """
    n = norm(title)
    if bare:
        # 名前どうしなので、短いほうが長いほうに入っていれば同じ回とみなす。
        # 候補は既に開催日で絞ってあるので、3文字でも別の回を巻き込まない。
        nn0 = norm(name)
        if n and nn0 and min(len(n), len(nn0)) >= 3 and (n in nn0 or nn0 in n):
            return True
        # 回数が名前の**途中**に入る形("植ノ宴 -4- in 熊本" 対 "植ノ宴 in 熊本")は
        # 包含にならない。数字を落としてから見る。数字は元から照合に
        # 使っていない(tokens が純数字を捨て、GENERIC に年が入っている)ので、
        # ここだけ特別な扱いをしているわけではない
        a, b = re.sub(r'\d+', '', n), re.sub(r'\d+', '', nn0)
        if a and b and min(len(a), len(b)) >= 3 and (a in b or b in a):
            return True
        # 同じ回を、向こうは短い通称・こちらは正式名で書いていることがある
        # (「KKT vol.6」対「KKT多肉FES vol.6」、「植祭」対
        #  「植祭 植物で暮らしを楽しくする（2026年11月）」)。
        # 文字列としては包含にならないが、**短いほうの特徴語が
        # 長いほうに全部入っている**。候補は開催日で絞ってあるので、
        # これで別の回を巻き込むかを実データで数えた: events.json の
        # 同日の別イベント全ペアで誤一致は1組(「サボテン・多肉植物展」と
        # 同名に会場を足した回)だけで、どちらも掲載済みなので害がない
        ta = {norm(x) for x in tokens(title)} - {''}
        tb = {norm(x) for x in tokens(name)} - {''}
        if ta and tb:
            short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
            if short <= long_:
                return True
    # 正規化した名前がそのまま本文に出るなら同じ回とみなす。
    # 「PLANT & POT Vol.15」は特徴語が pot しか残らず語の数では拾えない。
    nn = norm(name)
    if len(nn) >= 6 and nn in n:
        return True
    # こちらは一般名の回に会場名を括弧で足して区別している
    # (「多肉植物『The販売会』（農マル園芸吉備路農園）」)。
    # 向こうは括弧を付けない素の名前で出すので、上の包含は
    # 「長いほうが短いほうに入るか」を見ていて必ず外れる。
    # 括弧を外した側でもう一度見る。括弧の中はこちらが足した注記で、
    # 相手がそれを書いていないことは不一致の証拠にならない。
    base = norm(PAREN_SUFFIX_RE.sub('', name))
    if len(base) >= 6 and base in n:
        return True
    ts = tokens(name)
    if not ts:
        # 名前が共通語だけで出来ていると、特徴語が1つも残らない。
        # 掲載435件のうち16件がこれ(「BOTANICAL LIFE 2026」
        # 「PLANTS FES vol.4」「On the Plants Vol.09」など)。
        # 普段は上の `nn in n` が拾うが、**向こうが名前の途中に
        # 通称を挟むと包含が外れる**。2026-09-16 実測:
        # 「On the PlantsオンプラVol.09が…」は掲載済みなのに
        # 取りこぼし候補として出た。
        # 共通語のまま、**全部が・その順で**出ることを求める。
        # 誤って「掲載済み」に倒すと本物の取りこぼしが消えるので、
        # 語数3以上・合計10文字以上と併せて厳しい側に置く。
        # 検算(2026-09-16): events.json の同日ペア全件で誤一致0組、
        # その日の取りこぼし候補13件のうち当たったのは On the Plants の1件だけ。
        return generic_only_match(n, name)
    hit = [t for t in ts if norm(t) and norm(t) in n and not _inside_generic_word(t, title)]
    # tokens は同じ語を長短で2つ返す(「初売」と「初売り」)。2語と数えると、名前の違う初売りがどれも当たる
    _keys = {norm(t) for t in hit}
    hit = [t for t in hit if not any(norm(t) != k and norm(t) in k for k in _keys)]
    if not any(t not in common_words() for t in hit):
        return False
    if len({norm(t) for t in hit}) >= 2:
        return True
    return any(len(t) >= 5 for t in hit)


_ASCII_RUN_RE = re.compile(r'[a-z0-9]+')


def _inside_generic_word(token, title):
    """英字の特徴語が、見出しの中では共通語の一部としてしか出ていないか。

    見送りの「BOTANICA COFFEE FES」「BOTANICA MUSEUM」(千葉の施設名)の特徴語
    botanica は、「Botanical ◯◯」と書く見出しすべての botanical の中に入る。
    見送りの照合は開催日で絞らない(全件に当てる)ので、Botanical を名乗る
    新しい回が全部「見送り済み」に落ちて候補に出なかった(2026-10-11 に
    第2回 Botanical Autumn で気付いた)。

    見出しの英数の連なりのうち、特徴語を含むものが**すべて** GENERIC の語
    (またはその複数形・数字付き)なら、当たりに数えない。
    「GREENHOLICinKARIYA2026」のように語を詰めて書く見出しの中の kariya は、
    連なり全体が共通語ではないので従来どおり当たる。
    """
    if not re.fullmatch(r'[a-z0-9]+', token or ''):
        return False
    low = unicodedata.normalize('NFKC', title or '').lower()
    runs = [r for r in _ASCII_RUN_RE.findall(low) if token in r]
    if not runs:
        return False
    return all(r != token and re.sub(r'\d+$', '', r) in GENERIC for r in runs)


def tokens_keep_generic(name):
    """tokens() と同じ切り方で、GENERIC を落とさずに返す。"""
    nm = unicodedata.normalize('NFKC', name or '')
    raw = _raw_tokens(nm)
    out = []
    for t in raw:
        low = t.lower()
        if re.fullmatch(r'\d+', t):
            continue
        if re.fullmatch(r'\d+(?:st|nd|rd|th)|ver', low):
            continue
        out.append(low)
    return out


def generic_only_match(normed_title, name):
    """特徴語がゼロの名前を、共通語の並びで照合する。

    tokens() が空を返す名前だけに使う。単独では使わないこと。
    """
    if tokens(name):
        return False
    ts = tokens_keep_generic(name)
    if len(ts) < 3 or sum(len(t) for t in ts) < 10:
        return False
    pos = 0
    for t in ts:
        nt = norm(t)
        if not nt:
            return False
        i = normed_title.find(nt, pos)
        if i < 0:
            return False
        pos = i + len(nt)
    return True


TRUNCATED_RE = re.compile(r'(?:\.{2,}|…)\s*$')


def is_truncated(title):
    """見出しが途中で切れているか。

    LEAFLA の各ページ下部にある「最近追加されたイベント」は、記事の見出しを
    途中で切って `…` を付けたリンクを並べる。この枠はページの日付とは無関係に
    全ページへ同じ内容で出る。
    """
    return bool(TRUNCATED_RE.search(unicodedata.normalize('NFKC', title or '')))


def truncated_stem(title):
    """切り詰め見出しから、完全版と突き合わせるための前半部分を取る。"""
    t = unicodedata.normalize('NFKC', title or '')
    t = ADDED_PREFIX.sub('', t)
    t = TRUNCATED_RE.sub('', t)
    return norm(t)


def resolve_truncated(title, full_titles, min_stem=8):
    """切り詰め見出しを、同じ巡回で見えた完全版の見出しに戻す。

    戻せなければ None。**戻せない見出しは判定に使わない。**
    途中で切れた文字列は in_scope も matches も狂わせる(下の理由)ので、
    そのまま候補に出すと毎日消えない誤検知になる。
    """
    stem = truncated_stem(title)
    if len(stem) < min_stem:
        return None
    hits = [f for f in full_titles if norm(f).startswith(stem)]
    if not hits:
        hits = [f for f in full_titles if stem in norm(f)]
    # 前半が同じ完全版が複数あることがある(会場違いの同名ワークショップなど)。
    # どれを指しているかは決まらないが、**どれも自分の開催日のページで
    # 判定済み**なので、枠の複製を捨ててよい判断には足りる
    return hits[0] if hits else None


# 名前そのものが来る情報源。見出しにジャンル語を要求せず(in_scope の prescoped)、名前どうしで照合する
NAMED_SOURCES = ('nextmeet', 'matome-blog', 'organizer-index', 'pukubook')
# 取りこぼし候補に残す照合の手がかり。監査が judge で引き直すときに同じものを渡す
GAP_HINTS = ('pref', 'alts', 'place', 'span', 'org')


def venue_of_place(place):
    """場所の文(「県 / 会場」か「会場 / 住所」)の会場名(NFKC)。4字未満と、住所(数字か県市区町村の語を含む)は返さない"""
    if '/' not in (place or ''):
        return ''
    for part in place.split('/'):
        v = unicodedata.normalize('NFKC', part).strip()
        if len(v) >= 4 and not re.search(r'[0-9〒]|[都道府県]|[市区町村]$', v):
            return v
    return ''


def judge(t, key, source, by_day, rejected, days, ex=None):
    """見出し1件を (判定, 当たった相手) にする。判定は 掲載済み / 見送り / 取りこぼし。
    ex は情報源が見出しの外に持つ手がかり(2026-11-05)。
      alts … 別の名前(PUKUBOOK の英名)。「プランツパニック vol.11」は英名でしか「第11回 PLANTS PANIC!!」に当たらない
      span … 会期の日付(PUKUBOOK)。初日がこちらと1日ずれても当たる
      pref … 県(PUKUBOOK・NextMeet・まとめ記事・主催公式の一覧)。県が食い違う回には当てない。
             名前の照合は5文字以上の語1つで当たるので、同じ週末の別の県の回に当たって取りこぼしが消える。
             11-05 に主催公式の一覧の「JUNGLE TO YOU」(東京・豊洲)が大阪の URBAN JUNGLE WEEKS に、
             「Jolie Selected Aroids 即売会」(茨城・水戸)が群馬の JSS秋の多肉市に当たって消えていた
      place … 場所の文(NextMeet の「会場 / 住所」、まとめ記事の所在地、主催公式の一覧の見出し、PUKUBOOK の「県 / 会場」)。
             こちらの location(見送りは名前の注記)と市区町村が両方読めるなら、一致を求める(2026-11-06)"""
    ex = ex or {}
    bare = source in NAMED_SOURCES
    names = [t] + [a for a in (ex.get('alts') or []) if a and a != t]
    look = [key] + sorted((dates_in_title(t, key, horizon=days) | set(ex.get('span') or ())) - {key})
    cand = [e for k in look for e in by_day.get(k, [])]
    # 「08/28 追加」で始まる新着告知は、その日のイベントではなく
    # 45日ぶんの日付ページすべてに出る。本文に開催日が書かれていない
    # (あるいは見出しが途中で切れている)ものは日付で絞れないので、
    # この形の見出しに限り全期間から探す
    if ADDED_PREFIX.match(unicodedata.normalize('NFKC', t)):
        cand = [e for v in by_day.values() for e in v]
    tp = pref_short(ex.get('pref'))
    if tp:
        # 向こうの県が誤っていても、会場名(「県 / 会場」の会場、4字以上)がこちらの location か venue に
        # そのまま出る回は同じ場所とみなす。PUKUBOOK は糸島市の志摩中央公園を「三重」と書く(2026-11-25)
        vn = venue_of_place(ex.get('place') or '')
        cand = [e for e in cand if pref_short(e.get('prefecture')) in ('', tp)
                or (vn and vn in unicodedata.normalize('NFKC', f"{e.get('location') or ''} {e.get('venue') or ''}"))]
    # 場所の裏付け(2026-11-06)。向こうの場所とこちらの location の市区町村が両方読めるなら、一致を求める。
    # NextMeet の月別の目視照合(nextmeet-monthly-check)が回るたびに見つけていた「同じ日の別の回に当たって
    # 取りこぼしが消える」を、目で見る代わりに機械で止める。どちらかが読めない当たりは従来どおり名前だけで決める。
    # 名前が同じでも場所が違えば当てない(「多肉植物販売会」のような一般名の回は、同じ週末に別の町でも開かれる)
    # 向こうの場所は会場が2か所なら市区町村が2つある(munis_of)。どれかに合えば同じ場所とみなす
    cms = munis_of(ex.get('place') or '')

    def place_ok(*where):
        om = next((m for m in map(muni_of, where) if m), '')
        if not cms or not om or om in cms:
            return True
        for cm in cms:
            # 政令市の区を、向こうは県の直後に書く(NextMeet「広島県佐伯区」)。こちらの muni_of は市まで読む(広島市)。
            # 区が相手の住所に出れば同じ場所とみなす
            if cm.endswith('区') and om.endswith('市') and any(
                    cm in unicodedata.normalize('NFKC', w or '') for w in where):
                return True
            if om.endswith('区') and cm.endswith('市') and cm + om in unicodedata.normalize('NFKC', ex.get('place') or ''):
                return True
        return False

    # aliases は他所での呼び名。主催の表記(PLNTS RIDE)とアグリゲータの
    # 表記(Plants Ride)が違う回がある(2026-09-24)
    org = (ex.get('org') or '').lower()
    hit = next((e for e in cand if org and (e.get('organizerIg') or '').lower() == org
                and place_ok(e.get('location'), e.get('mapQuery'), e.get('venue'))), None)
    hit = hit or next((e for e in cand if any(
        matches(x, e.get('name', ''), bare=bare) or
        matches(x, e.get('venue') or e.get('location') or '', bare=bare) or
        any(matches(x, a, bare=bare) for a in (e.get('aliases') or []))
        for x in names) and place_ok(e.get('location'), e.get('mapQuery'), e.get('venue'))), None)
    if hit is not None:
        return '掲載済み', hit.get('slug', '')
    # 見送りの名前の末尾の(日付 会場・所在地)はこちらの注記なので照合に使わない(2026-11-05)。
    # 所在地の語「東京都江東区」が、主催公式の一覧の見出しの所在地に当たり、
    # 豊洲の「JUNGLE TO YOU」が夢の島公園の植物交換会の見送りに落ちていた。
    # 注記は場所の裏付けにだけ使う
    series_hit = next((r for r, *_ in rejected if isinstance(r, dict)
                 and any(sitelib.series_rejected(x, r) for x in names)), None)
    if series_hit is not None:
        return '見送り', series_hit.get('name') or series_hit.get('key') or ''
    # 見出しが書いた開催日、構造化データの会期、名前で並ぶ一覧の日付は、その回の開催日と分かっている
    stated = sorted(set(dates_in_title(t, key, horizon=days)) | set(ex.get('span') or ())) or ([key] if bare else [])

    def rejected_place_ok(where):
        # 向こうの住所が誤っていても(主催の会社の住所など)、会場名が記録にそのまま出れば同じ場所
        vn = venue_of_place(ex.get('place') or '')
        if vn and vn in unicodedata.normalize('NFKC', where):
            return True
        rp = pref_in_text(where)
        return place_ok(where) and (not tp or not rp or tp == rp)

    rhit = next((r[0] for r in rejected if not isinstance(r[0], dict)
                 and (rejected_date_ok(r[1], r[2], stated, stated=True) if stated else rejected_date_ok(r[1], r[2], look))
                 and any(matches(x, PAREN_SUFFIX_RE.sub('', r[0]).strip() or r[0], bare=bare) for x in names)
                 and rejected_place_ok(r[3] if len(r) > 3 else r[0])), None)
    if rhit is not None:
        return '見送り', rhit
    return '取りこぼし', ''


def sweep(days, sleep=0.7, explain=None):
    """explain に list を渡すと、名前そのものが来る情報源(NAMED_SOURCES)の見出しごとに
    (情報源, 日付, 見出し, 判定, 当たった相手) を積む。当たり先を目で確かめたいときに使う(ブラウザは要らない)。
    定期の目視(nextmeet-monthly-check)は 2026-11-06 に judge の場所の裏付けへ置き換えた"""
    by_day, rejected = build_index()
    gaps, errors, stats = [], [], {'fetched': 0, 'candidates': 0,
                                   'in_scope': 0, 'covered': 0,
                                   'known_rejected': 0,
                                   'truncated_resolved': 0,
                                   'truncated_unresolved': 0}
    today = date.fromisoformat(today_jst())
    pages, lf_extra = [], {}
    for i in range(days):
        d = today + timedelta(days=i)
        key = d.isoformat()
        url = BASE + key
        try:
            html = fetch_day(url)
            stats['fetched'] += 1
        except urllib.error.HTTPError as e:
            # 先の日付はページが無い(404 か月別頁への転送)。異常ではない
            if e.code in DAY_PAGE_MISSING:
                stats['day_page_missing'] = stats.get('day_page_missing', 0) + 1
            else:
                errors.append(f'{key}: HTTP {e.code}')
            continue
        except Exception as e:                      # noqa: BLE001
            errors.append(f'{key}: {type(e).__name__} {e}')
            continue

        titles = extract_titles(html)
        if not titles:
            errors.append(f'{key}: リンクを1件も抽出できなかった'
                          f'(ページ構造が変わった可能性 / {len(html)}バイト)')
            continue
        stats['candidates'] += len(titles)
        pages.append((key, titles, 'leafla'))
        lf_extra.update({(key, n): x for n, x in extract_leafla_events(html).items()})
        time.sleep(sleep)

    sources = {'leafla': {'ok': stats['fetched'] > 0,
                          'fetched': stats['fetched'],
                          'unit': 'day'}}

    # 2社目。**片方が健全でも取りこぼす**ので、両方が同じ経路を通る。
    # 情報源が見出しの外に持つ手がかり(県・英名・会期)。(情報源, 日付, 見出し) → judge の ex
    extra = {}

    def add_extra(source, ex):
        extra.update({(source,) + k: v for k, v in ex.items()})

    add_extra('leafla', lf_extra)
    stats['leafla_described'] = len(lf_extra)
    if stats['fetched'] and not lf_extra:
        errors.append('LEAFLA の構造化データを1件も読めない(頁の作りが変わった可能性)。場所と主催で当てられず、同じ日の別の回の名前に当たって取りこぼしが消える')
    nm_pages, nm_extra, nm_fetched, nm_notes = sweep_nextmeet(days, sleep)
    add_extra('nextmeet', nm_extra)
    stats['fetched_nextmeet'] = nm_fetched
    stats['candidates'] += sum(len(t) for _, t in nm_pages)
    # NextMeet は /plants/ 配下の植物イベント専用インデックスなので、
    # 見出しにジャンル語を要求しない(in_scope の prescoped)
    pages.extend((k, t, 'nextmeet') for k, t in nm_pages)
    sources['nextmeet'] = {'ok': nm_fetched > 0, 'fetched': nm_fetched,
                           'unit': 'month'}
    if nm_notes:
        sources['nextmeet']['notes'] = nm_notes[:10]

    # 3つ目。もすレコ。のまとめ記事。NextMeet と同じく名前そのものが来る
    mt_pages, mt_extra, mt_fetched, mt_notes = sweep_matome(sleep)
    add_extra('matome-blog', mt_extra)
    stats['fetched_matome'] = mt_fetched
    stats['candidates'] += sum(len(t) for _, t in mt_pages)
    pages.extend((k, t, 'matome-blog') for k, t in mt_pages)
    sources['matome-blog'] = {'ok': mt_fetched > 0, 'fetched': mt_fetched, 'unit': 'article'}
    if mt_notes:
        sources['matome-blog']['notes'] = mt_notes[:10]

    # 4つ目。主催公式の一覧。回の名前(個別頁の題)か、一覧の日付の前後の行が来る。
    # 全部の頁を読めた日だけ ok にする。1枚でも読めない日は台帳 organizer-official-index が代わる
    oi_pages, oi_extra, oi_fetched, oi_total, oi_notes = sweep_organizer_index(sleep)
    add_extra('organizer-index', oi_extra)
    stats['fetched_organizer_index'] = oi_fetched
    stats['candidates'] += sum(len(t) for _, t in oi_pages)
    pages.extend((k, t, 'organizer-index') for k, t in oi_pages)
    sources['organizer-index'] = {'ok': oi_total > 0 and oi_fetched == oi_total,
                                  'fetched': oi_fetched, 'unit': 'page'}
    if oi_notes:
        sources['organizer-index']['notes'] = oi_notes[:10]

    # 5つ目。PUKUBOOK。名前そのものが来るうえ、英名・会期・県も読めるので照合に渡す(extra)
    pk_pages, pk_extra, pk_fetched, pk_total, pk_notes = sweep_pukubook(sleep)
    stats['fetched_pukubook'] = pk_fetched
    stats['candidates'] += sum(len(t) for _, t in pk_pages)
    pages.extend((k, t, 'pukubook') for k, t in pk_pages)
    add_extra('pukubook', pk_extra)
    sources['pukubook'] = {'ok': pk_total > 1 and pk_fetched == pk_total,
                           'fetched': pk_fetched, 'unit': 'page'}
    if pk_notes:
        sources['pukubook']['notes'] = pk_notes[:10]

    # 切り詰め見出しは、全ページを取り終えてから完全版と突き合わせる。
    # 完全版は自分の開催日のページに出ているので、1パス目を終えないと揃わない。
    full_titles = list(dict.fromkeys(
        t for _k, ts, _src in pages for t in ts if not is_truncated(t)))
    unresolved = []

    for key, titles, source in pages:
        for t in titles:
            if is_truncated(t):
                # 完全版が同じ巡回で見えているなら、そちらが自分の開催日の
                # ページで判定されている。枠の複製をもう一度判定しない
                # (ページの日付は枠の中身と無関係なので、判定すると
                #  開催日の1日ずれで誤検知する)
                if resolve_truncated(t, full_titles) is not None:
                    stats['truncated_resolved'] += 1   # こちらは延べ(中身を出さない)
                    continue
                # 「最近追加されたイベント」枠は45ページ全部に同じ内容で出る。
                # 延べで数えると、実体1件が45件に見える(2026-09-16 実測:
                # truncated_unresolved=45 に対し truncatedUnresolved は1件)。
                # **件数は中身の配列と同じ数え方にする。**読む側は件数しか見ない。
                # 延べは巡回の重さを見る値なので、別の名前で残す。
                stats['truncated_unresolved_hits'] = (
                    stats.get('truncated_unresolved_hits', 0) + 1)
                if t not in unresolved:
                    unresolved.append(t[:180])
                    stats['truncated_unresolved'] += 1
                continue
            # 名前そのものが来る情報源(NAMED_SOURCES)は、見出しにジャンル語を
            # 要求しない。主催公式の一覧のうち植物以外も並ぶ頁は sweep_organizer_index が先に絞っている
            named = source in NAMED_SOURCES
            ex = extra.get((source, key, t)) or {}
            # 名前に植物の語が無い催し(SUNDAY FARMSTAND など)は、1行の説明で対象かを見る
            if not in_scope(t, prescoped=named) and not (ex.get('desc') and in_scope(f"{t} {ex['desc']}")):
                continue
            stats['in_scope'] += 1
            stats['in_scope_' + source] = stats.get('in_scope_' + source, 0) + 1
            verdict, target = judge(t, key, source, by_day, rejected, days, ex)
            if explain is not None and named:
                explain.append((source, key, t, verdict, target))
            if verdict == '掲載済み':
                stats['covered'] += 1
            elif verdict == '見送り':
                stats['known_rejected'] += 1
            else:
                # 県・別名・場所は候補に残す(GAP_HINTS)。監査(coverage_gap_stale)が巡回の後の掲載と
                # 引き直すときに同じ judge に渡す(渡さないと、別の県の回に当てて候補を消す)
                gaps.append({'date': key, 'title': t[:180], 'source': source,
                             **{k: ex[k] for k in GAP_HINTS if ex.get(k)}})

    # 同じイベントを日数ぶん重ねない。会期の長い回（店舗のセールや常設展示）が
    # 45日ぶん並ぶと件数が膨らんで、一覧として読めなくなる
    # (実測 2026-08-27: 素の82件のうち、重複を畳むと大幅に減った)。
    # 1イベント1行にして、いつからいつまで出ていたかを添える。
    folded = {}
    for g in gaps:
        k = norm(g['title'])
        if k in folded:
            folded[k]['lastSeen'] = g['date']
            folded[k]['days'] += 1
        else:
            folded[k] = {'date': g['date'], 'lastSeen': g['date'],
                         'days': 1, 'title': g['title'], 'source': g['source'],
                         **{h: g[h] for h in GAP_HINTS if g.get(h)}}
    out = sorted(folded.values(), key=lambda x: (x['date'], x['title']))
    for o in out:
        if o['days'] == 1:
            o.pop('lastSeen', None)
            o.pop('days', None)
    stats['gaps_raw'] = len(gaps)
    return out, errors, stats, unresolved, sources


# ---- 自己テスト（通信しない。判定ロジックだけ確かめる） -------------------
SELFTEST_TITLES = [
    'GREENHOLICinKARIYA2026が刈谷市で開催、アガベや塊根植物と園芸用品を販売',
    'Sakuya Green Jam 5が植物販売会を開催、観葉植物や多肉植物などが咲くやこの花館に集結',
    'コーナンgardensumekitaが2周年イベント2026を開催、三浦園芸とカクト・ロコが珍奇植物を即売',
    '多肉渡来記近江・竜王の章2026が開催、苗や作品の出店者がアグリパーク竜王に集結',
    'ワイルドプランツ路地裏のギボウシが第1回ボタニカルX2026を開催、珍しい植物と手作り作品を坂東市で販売',
    '長野大岡ひなたダリア園2026が開園、800株のダリアが咲く天空の花園を公開',
    'My Bonsai, My Care2026がgarage TOYOHASHIで開催、ミニ盆栽作りと持ち込みのお手入れ講座を実施',
    'THEポトスチャレンジ2026がSputterで開催、ゴールデンポトスの葉っぱの大きさを競う育成企画',
    '第52回薬用植物観察会2026秋の観察会を富山大学薬学部附属薬用植物園が開催、園内観察ツアーと特設展示を実施予定',
    '毎週末のプチ援農2026があんばい農園で開催、自然栽培落花生畑の草取り参加者を募集',
    'ちびさぼ卸し商談会2026年8月と9月に開催、たまちゃんず農園で仕入れを直接相談',
    'Jolie Nurseryが長野初上陸、ホームセンタームサシ須坂店でインドアプランツ即売会を開催',
    '花と獣いろとかたち2026が札幌芸術の森で開催、動植物を主題にした絵画彫刻写真を展示',
]
# 「第1回 ボタニカルX」(5件目)は 2026-09-16 に False → True へ直した。
# 掲載済み(botanical-x-vol1-2026・ワイルドプランツ路地裏のギボウシ)なので、
# 範囲外であるはずがない。総称('ボタニカル')を IN_SCOPE に持っていなかった
# ころの挙動をそのまま期待値にしていたもので、**取りこぼしを正常として
# 固定していた**。期待値は「当サイトがその回を載せるか」で決める。
SELFTEST_EXPECT_SCOPE = [
    True, True, True, True, True,
    False, False, False, False, False, False, False, False,
]


def self_test(verbose=True):
    """判定ロジックだけ検証する(通信しない)。

    main() から毎回呼ぶ。壊れたまま巡回すると coverage-gaps.json に
    もっともらしい0件が入り、読む側からは区別が付かない。
    """
    # 多くの主催が使う語(common_words)は載せている催しで変わるので、確かめる間は固定する
    global _common
    _saved, _common = _common, set()
    try:
        return _self_test_cases(verbose)
    finally:
        _common = _saved


def _self_test_cases(verbose):
    global _common

    def _p(*a):
        if verbose:
            print(*a)

    ok = True
    _p('--- 対象判定（範囲内/範囲外） ---')
    for t, want in zip(SELFTEST_TITLES, SELFTEST_EXPECT_SCOPE):
        got = in_scope(t)
        mark = 'OK ' if got == want else '★NG'
        if got != want:
            ok = False
        _p(f'  {mark} 範囲内={got!s:5} 期待={want!s:5} {t[:52]}')

    _p('\n--- 情報源ごとの対象判定 ---')
    # NextMeet の月別は「イベント名そのもの」が来るので、ジャンル語を
    # 要求すると名前にそれを持たない回が全部落ちる。2026-09-15 の実測で
    # 取得86件のうち通っていたのは16件だけだった(ぶらりぷらんつ /
    # さんたあな植物園 / 緑楽宴 / 植祭 / BOTANICBOMB が落ちていた)。
    pcases = [
        ('ぶらりぷらんつ vol.3 × feel 15th Anniversary', False, True),
        ('緑楽宴', False, True),
        ('BOTANICBOMB vol.11', False, True),
        # prescoped でも対象外ジャンルは落とす
        ('秋の洋ラン展', False, False),
        ('にしかたメダカフェス', False, False),
        # 2026-10-05。英字の名前。'plant' で範囲内に入り、仮名の 'メダカ' に当たらなかった
        ('Tailors Market on MEDAKA & Water Plant', True, False),
        ('Tailors Market on MEDAKA & Water Plant', False, False),
        # LEAFLA 側(文が来る)は今までどおりジャンル語を要求する
        ('ぶらりぷらんつ vol.3 × feel 15th Anniversary', True, False),
        # 2026-09-16。LEAFLA の見出しがジャンル語を1つも名乗らない回。
        # 総称('植物')を足すまで、45日の窓の中にいるのに落ちていた
        ('植物天国『植と食』のマーケット in 白山市場 2026を開催、'
         '9月20日と21日に白山市場で実施', True, True),
        # 植木市は掲載対象。LEAFLA の見出しに来ても範囲内
        ('沖縄市 秋の大植木市が2026年10月16日に開催', True, True),
        # 総称を足したぶん流れ込む雑音は OUT_OF_SCOPE で落とす
        ('神代植物公園「秋のバラフェスタ」2026年開催、'
         '早朝開園や秋のバラ展など多彩な企画を実施', True, False),
        ('2026年苔玉ワークショップを開催、観葉植物で小ぶりな苔玉作りを体験',
         True, False),
        ('第18回みんなで守ろう日本の野生ランシンポジウム2026を開催、'
         'ウイルス対策やラン科植物の保全を紹介', True, False),
    ]
    for t, plain, want in pcases:
        got = in_scope(t, prescoped=not plain)
        mark = 'OK ' if got == want else '★NG'
        if got != want:
            ok = False
        _p(f'  {mark} 対象={got!s:5} 期待={want!s:5} '
           f'prescoped={not plain!s:5} {t[:40]}')

    _p('\n--- 本文中の開催日の抽出 ---')
    dcases = [
        ('08/28 追加 妙高多肉市場 vol.15が9月27日に開催、', '2026-08-31', ['2026-09-27']),
        ('狂植祭 Vol.7が2026年10月10日に開催', '2026-08-31', ['2026-10-10']),
        ('会期の書いていない告知', '2026-08-31', []),
    ]
    for t, day, want in dcases:
        got = sorted(dates_in_title(t, day, horizon=60))
        mark = 'OK ' if got == want else '★NG'
        if got != want:
            ok = False
        _p(f'  {mark} {got} 期待={want} {t[:34]}')

    _p('\n--- 掲載済みとの照合 ---')
    cases = [
        ('GREENHOLICinKARIYA2026が刈谷市で開催、アガベや塊根植物と園芸用品を販売',
         'GREEN HOLIC in KARIYA 2026', True),
        ('ワイルドプランツ路地裏のギボウシが第1回ボタニカルX2026を開催',
         '第1回 ボタニカルX', True),
        ('多肉渡来記近江・竜王の章2026が開催、アグリパーク竜王に集結',
         '多肉渡来記 近江・竜王の章', True),
        ('Sakuya Green Jam 5が植物販売会を開催、咲くやこの花館に集結',
         'GREEN HOLIC in KARIYA 2026', False),
        ('コーナンgardensumekitaが2周年イベント2026を開催',
         '第1回 ボタニカルX', False),
        # 2026-08-31 の取りこぼし誤検知3件。原因はそれぞれ別
        # (1) &amp; を戻していなかった + 特徴語が pot しか残らなかった
        ('PLANT & POT Vol.15にCOOL CACTUSが9月13日出展、造形のサボテンと鉢を紹介',
         'PLANT & POT Vol.15', True),
        # (2) 漢字2文字を照合語から落としていたので照合語が空だった
        ('樹祭一宮2026Autumnが尾張一宮駅前で開催、珍奇植物と音楽が秋の2日間を彩る',
         '樹祭 一宮 2026 Autumn', True),
        # (3) 新着告知はページの日付と開催日が違う
        ('08/28 追加 妙高多肉市場 vol.15が9月27日に開催、',
         '妙高多肉市場 vol.15', True),
        # 2026-09-15 の誤検知。こちらは一般名に会場名を括弧で足して区別し、
        # 向こうは素の名前で出す。長いほうが短いほうに入るかを見ていたので
        # 必ず外れ、掲載した翌日から毎日「取りこぼし」として出ていた
        ('多肉植物『The販売会』', '多肉植物『The販売会』（農マル園芸吉備路農園）', True),
        # 括弧を外したせいで別の回に当たらないこと
        ('狂植祭 Vol.7が2026年10月10日に開催', '多肉植物『The販売会』（農マル園芸吉備路農園）', False),
        # 名前が似ていない回を巻き込まないこと
        ('GREEN HOLIC in KARIYA 2026が刈谷市で開催', 'Sakuya Green Jam 5', False),
        ('狂植祭 Vol.7が2026年10月10日に開催、奈良で実施', '狂仙会 2026', False),
        # 2026-09-16。名前が共通語だけで出来ている回は特徴語が空になる。
        # 向こうが名前の**途中**に通称を挟むと `nn in n` も外れ、
        # 掲載済みなのに毎日「取りこぼし」として出ていた
        ('On the PlantsオンプラVol.09が2026年に福岡で開催、'
         '植物と爬虫類昆虫とアート作品が交差する複合展示販売イベント',
         'On the Plants Vol.09', True),
        # 共通語の並びが崩れていたら当てない(順序を見ている)
        ('Vol.09 the Plants on 2026', 'On the Plants Vol.09', False),
        # 共通語だけの別イベントを巻き込まないこと
        ('American and Plants2026が佐野市で開催、'
         '植物とアメリカンカルチャーとフードが集まる祭典',
         'On the Plants Vol.09', False),
        ('American and Plants2026が佐野市で開催', 'PLANTS PLANTS PLANTS', False),
        # 2026-09-17。漢字・仮名が混ざった3文字の固有名は、文字クラスごとに
        # 切ると照合語が1つも残らない。「植ノ宴」は 植/ノ/宴 に割れていた。
        # bare 側には数字を落として包含を見る逃げ道があるが、LEAFLA は文なので
        # 包含では拾えず、掲載済みの回が毎日「取りこぼし」として出ていた
        ('植ノ宴 in KUMAMOTO2026が熊本で開催、植物と雑貨を楽しむ2日間のマーケット',
         '植ノ宴 -4- in 熊本', True),
        # 同じ日に開催された別の回(グランメッセ熊本)を巻き込まないこと。
        # 「熊本」だけでは当たらない
        ('植ノ宴 in KUMAMOTO2026が熊本で開催、植物と雑貨を楽しむ2日間のマーケット',
         'Collect Plants Vol.3（コレクトプランツ）', False),
        # 会場側も同じ理由で外れていた。こちらは会場名に館内スポットを
        # 足しているので包含にならず、照合語も「仁保」しか当たらなかった
        ('植物販売会(仮) in仁保の郷が道の駅仁保の郷で開催、植物関連商品を扱う販売会を実施予定',
         '道の駅 仁保の郷 屋外 青空デッキ', True),
        # 2026-09-24。混在の連なりが助詞ごと1語になり「のアガベ」「がアガベ」で
        # 噛み合わず、掲載済みの「秋のアガベ食堂」が取りこぼし候補に出た
        ('内田農園がアガベ食堂2026を開催、実生株と輸入株の特別価格販売やアガベ企画を実施',
         '秋のアガベ食堂', True),
        # 助詞で切っても、別の回を巻き込まないこと
        ('内田農園がアガベ食堂2026を開催、実生株と輸入株の特別価格販売やアガベ企画を実施',
         '秋のアガベ祭り', False),
        # 2026-10-11。英字の特徴語が見出しの共通語(botanical)の一部としてしか出ないときは当てない
        ('the Farm UNIVERSAL OSAKAでBOTANICAL DISPLAY 2026が開催、スタッフ作品が園内各所に登場',
         'Bouquet - BOTANICA COFFEE FES', False),
        # 語を詰めて書く見出しの中の固有の語は従来どおり当たる
        ('GREENHOLICinKARIYA2026が刈谷市で開催、アガベや塊根植物と園芸用品を販売',
         'GREENHOLIC in KARIYA 2026', True),
    ]
    for title, name, want in cases:
        got = matches(title, name)
        mark = 'OK ' if got == want else '★NG'
        if got != want:
            ok = False
        _p(f'  {mark} 一致={got!s:5} 期待={want!s:5} {name[:28]}')

    _p('\n--- 名前どうしの照合(NextMeet の月別) ---')
    # 2026-09-15。NextMeet の見出しは文ではなく名前そのもの。
    # 文向きの照合しか無かったので、同じ名前が一致しなかった。
    bcases = [
        ('ナゴリバ', 'ナゴリバ', True),
        ('神結び', '神結び 第一章', True),
        ('GREEN BASE MARKET', 'GREEN BASE MARKET vol.1', True),
        ('BOTANICAL LIFE', 'BOTANICAL LIFE 2026', True),
        ('園芸楽', '園芸楽 2026', True),
        ('植ノ宴 in 熊本', '植ノ宴 -4- in 熊本', True),
        # 別の回を巻き込まないこと
        ('GOLDEN TIME vol.8', 'ナゴリバ', False),
        ('神結び', 'サボテン・多肉植物展（広島市植物公園）', False),
        # 「植祭」対「第3回 植祭り」のような、実在しない名前を仮に置いた
        # 検査はしない。特徴語の包含で拾うのが正しいか判断できないうえ、
        # **仮の期待値は実データで測った安全性と食い違ったときに、
        # 測ったほうを疑わせる。** 誤一致の risk は下の実測で見ている
        # (events.json の同日ペア全件で bare の追加誤一致は0組)
        # 向こうが短い通称、こちらが正式名。特徴語の包含で拾う
        ('KKT vol.6', 'KKT多肉FES vol.6', True),
        ('植祭', '植祭 植物で暮らしを楽しくする（2026年11月）', True),
        # 特徴語が全部は入らない組は拾わない
        ('第四回 珍奇植物フェア', '珍奇植物フリーマーケット', False),
        # 回数・版数の印だけで一致しないこと
        ('植縁祭 5th', 'THE BOTANICAL SHOW 5th', False),
        # 2026-10-11。見送りの「BOTANICA COFFEE FES」の特徴語 botanica が
        # Botanical を名乗る見出しの botanical の中に入り、全部「見送り済み」に落ちていた
        # (BOTANICAL DISPLAY 2026 が24日ぶん候補に出ていなかった)
        ('BOTANICAL DISPLAY 2026', 'BOTANICA COFFEE FES', False),
        ('第2回 Botanical Autumn', 'BOTANICA DÍA DE LOS MUERTOS (2026-10-31 BOTANICA MUSEUM・千葉市美浜区)', False),
        # 同じ語が見出しに単独で出るなら従来どおり当たる
        ('BOTANICA COFFEE FES', 'BOTANICA COFFEE FES (2026-11-21 BOTANICA MUSEUM・千葉市美浜区)', True),
        # 2026-10-15。共通語を詰めて書いた語(greenmarche)と、仮名の共通語
        # (ボタニカル・マーケット)で、見送りの別の回に当たっていた
        ('NOHARA green marche vol.10',
         '芝の香り×エケベリア＆アガベ Greenmarche (2026-12-13 道の駅たかねざわ 元気あっぷむら・栃木県高根沢町)', False),
        ('魚町ボタニカルマーケット',
         'トハメルカド境赤レンガ倉庫 第15回 ボタニカル × オータムフェス (2026-09-26 境赤レンガ倉庫・茨城県猿島郡境町)', False),
        ('ボタニカルモンスターズ2027',
         'トハメルカド境赤レンガ倉庫 第15回 ボタニカル × オータムフェス (2026-09-26 境赤レンガ倉庫・茨城県猿島郡境町)', False),
        ('みどりマーケット 2026', '風の森マーケット2026 (2026-10-10 風の森・佐賀県)', False),
        # 同じ回は従来どおり当たる
        ('芝の香り×エケベリア&アガベGreenmarche',
         '芝の香り×エケベリア＆アガベ Greenmarche (2026-12-13 道の駅たかねざわ 元気あっぷむら・栃木県高根沢町)', True),
        ('風の森マーケット2026', '風の森マーケット2026 (2026-10-10 風の森・佐賀県)', True),
        ('みどりマーケット 2026', 'みどりマーケット 2026 (2026-10-25 アイランドシティ中央公園・福岡市)', True),
        ('第13回「多肉とみどりのマルシェ in なばなの里」', '多肉とみどりのマルシェ in なばなの里 (第13回・秋)', True),
    ]
    for title, name, want in bcases:
        got = matches(title, name, bare=True)
        mark = 'OK ' if got == want else '★NG'
        if got != want:
            ok = False
        _p(f'  {mark} 一致={got!s:5} 期待={want!s:5} {title[:20]} / {name[:26]}')

    _p('\n--- 切り詰め見出しの復元 ---')
    # 2026-09-01 の誤検知。ページ下部の「最近追加されたイベント」は
    # 見出しを途中で切って全ページに出す。この切り詰めが判定を2重に狂わせた。
    #  (1) 完全版は「…琉球盆栽などを展開」で、盆栽=OUT_OF_SCOPE なので範囲外。
    #      切ると盆栽が消えて範囲内になる
    #  (2) 完全版のリンク文字列には会場名(📍LIMACOFFEE…)が付くので
    #      掲載済みの location と照合できるが、切ると会場が落ちて照合できない
    # 結果、掲載済み(青坊主 鹿児島ポップアップ 9/6-7)を45日ぶん
    # 「取りこぼし」として出し続けていた。
    _full = 'Lima2026が鹿児島で開催、塊根植物や琉球盆栽などを展開'
    _cut = '08/28 追加 Lima2026が鹿児島で開催、塊根植物や琉球...'
    tcases = [
        (_cut, True), (_full, False),
        ('妙高多肉市場 vol.15が9月27日に開催、多肉植物やアガベなど…', True),
    ]
    for t, want in tcases:
        got = is_truncated(t)
        mark = 'OK ' if got == want else '★NG'
        if got != want:
            ok = False
        _p(f'  {mark} 切り詰め={got!s:5} 期待={want!s:5} {t[:40]}')

    if in_scope(_cut) is not True or in_scope(_full) is not False:
        ok = False
        _p('  ★NG 切り詰めで範囲判定が変わる前提が崩れた')
    else:
        _p('  OK  切り詰めると範囲外の語(盆栽)が落ちて範囲内に化ける')

    rcases = [
        (_cut, [_full, '別のイベント2026が開催'], _full),
        ('08/28 追加 どこにも完全版が無い見出し...', [_full], None),
        ('...', [_full], None),
        # 前半が同じ完全版が複数あっても「見えている」ことは決まる
        ('08/28 追加 都市型標本生活ワークショップvol.1がペット...',
         ['都市型標本生活ワークショップvol.1がペットエコ本店で9月21日に開催',
          '都市型標本生活ワークショップvol.1がペットエコ多摩本店で9月20日に開催'],
         '都市型標本生活ワークショップvol.1がペットエコ本店で9月21日に開催'),
    ]
    for t, pool, want in rcases:
        got = resolve_truncated(t, pool)
        mark = 'OK ' if got == want else '★NG'
        if got != want:
            ok = False
        _p(f'  {mark} 復元={str(got)[:34]!s:36} 期待={str(want)[:20]}')

    _p('\n--- 取得の引き直し規則(sitelib.should_retry_status) ---')
    # 2026-09-17。「HTTPError は相手の返事なので引き直さない」と書いてあったが、
    # 503 は「今は無理、あとで来い」という返事で、引き直すべき側にある。
    # 同日 LEAFLA の日付ページ2枚が 503 で落ち、手元から引くと200で返った。
    for code, want in ((503, True), (502, True), (504, True), (429, True),
                       (500, True), (404, False), (403, False), (200, False)):
        got = sitelib.should_retry_status(code)
        mark = 'OK ' if got == want else '★NG'
        if got != want:
            ok = False
        _p(f'  {mark} {code} 引き直す={got!s:5} 期待={want!s:5}')

    _p('\n--- リンク抽出 ---')
    html = ('<a href="/blogs/media/topics1">アガベ即売会2026を開催</a>'
            '<a href="/blogs/media/topics2"><span>多肉</span>マルシェ</a>'
            '<a href="/other">対象外リンク</a>'
            '<a href="/blogs/media/topics1">アガベ即売会2026を開催</a>')
    got = extract_titles(html)
    want = ['アガベ即売会2026を開催', '多肉 マルシェ']
    mark = 'OK ' if got == want else '★NG'
    if got != want:
        ok = False
    _p(f'  {mark} {got}')

    _p('\n--- 見送りの日付の幅(rejected_date_ok) ---')
    for name, args, want in [
        ('42日前に始まった見送りは別の回', ('2026-09-27', None, ['2026-11-08']), False),
        ('前日始まりの見送りは同じ回', ('2026-11-07', None, ['2026-11-08']), True),
        ('会期の終了日まで当たる', ('2026-10-01', '2026-11-30', ['2026-11-20']), True),
        ('終了日の2日後は別の回', ('2026-10-01', '2026-10-05', ['2026-10-07']), False),
        ('日付の無い見送りは名前だけで当てる', (None, None, ['2026-11-08']), True),
        ('本文の日付のどれかが入れば当たる', ('2026-12-06', None, ['2026-10-26', '2026-12-06']), True),
        ('見出しが書いた日付は終了日の無い見送りに幅を取らない', ('2026-11-23', None, ['2026-12-12'], True), False),
        ('見出しが書いた日付が開始日なら当たる', ('2026-11-23', None, ['2026-11-23'], True), True),
    ]:
        got = rejected_date_ok(*args)
        if got != want:
            ok = False
        _p(f"  {'OK ' if got == want else '★NG'} {name}: {got}")

    _p('\n--- まとめ記事(もすレコ。) ---')
    idx = ('<a href="https://mostgreenrecords.com/go_place/22492/"><span>行ってみた！</span>'
           '2026秋冬に開催予定の園芸イベントまとめ。主に埼玉</a>'
           '<a href="https://mostgreenrecords.com/go_place/24258/">花郷園秋の芸術植物祭りに初訪問！！</a>')
    got = extract_matome_articles(idx)
    want = ['https://mostgreenrecords.com/go_place/22492/']
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 記事 {got}")
    art = ('<h2 class="wp-block-heading">2026/10/24,25：秋の多肉植物・サボテン展示会（埼玉県川口市）</h2>'
           '<h2 class="wp-block-heading">2026/9/19～21：オキボタMAX with 緑の風（東京都豊島区）</h2>'
           '<h2 class="wp-block-heading">2026/9/6：ボタニカルフェスタ「ハオルチア界隈」（埼玉県熊谷市）</h2>'
           '<h2 class="wp-block-heading">引き続き追記予定</h2>')
    got = extract_matome(art)
    want = [('2026-10-24', '秋の多肉植物・サボテン展示会', '埼玉', '埼玉県川口市'),
            ('2026-09-19', 'オキボタMAX with 緑の風', '東京', '東京都豊島区'),
            ('2026-09-06', 'ボタニカルフェスタ「ハオルチア界隈」', '埼玉', '埼玉県熊谷市')]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 見出し {got}")

    _p('\n--- 主催公式の一覧(organizer-index) ---')
    t0 = date(2026, 10, 29)
    # Jolie Nursery の /pages/events の作り(2026-10-29)。日付の行の後ろに場所と名前が来る。
    # 先頭のセールの期限(〜11/3まで)、終わった回、同じ回の「開催日時」の行は候補にしない
    jolie = ('<div>コンテンツに進む</div><div>秋の感謝セール 全品10%OFF｜〜11/3まで・自動適用</div>'
             '<div>イベント情報</div><div>開催予定</div><div>2026年10月24日（土）・25日（日）</div>'
             '<div>埼玉県三郷市｜武蔵乃葉品店 三郷店</div><div>Jolie Nursery Selected Aroids 即売会</div>'
             '<div>開催予定</div><div>2026年11月21日（土）・22日（日）</div>'
             '<div>福岡県春日市・福岡市西区｜平田ナーセリー 春日店・小戸店</div>'
             '<div>第4回 ハートンフェス FES2026</div><div>開催日時</div>'
             '<div>11月21日（土）10:00〜16:00｜春日店</div><div>11月22日（日）10:00〜16:00｜小戸店</div>'
             '<div>開催予定</div><div>2026年12月19日（土）</div><div>大阪府大阪市｜インテックス大阪</div>'
             '<div>第9回 花友フェスタ in 大阪</div>'
             # 終了欄。年の無い「3月14日」を来年3月と読まない(直前の 2026年3月14日 に揃える)
             '<div>終了</div><div>2026年3月14日（土）</div><div>東京都西多摩郡瑞穂町</div>'
             '<div>植フェス GLOBAL PLANTS MARKET</div><div>開催日時</div><div>3月14日（土）9:30〜15:00</div>')
    got = [(d, ('ハートンフェス' in t, '花友フェスタ' in t))
           for d, t in org_dated_items(org_page_lines(jolie), t0)]
    want = [('2026-11-21', (True, False)), ('2026-12-19', (False, True))]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 日付の行と前後の行 {got}")
    # 会期中で初日が過ぎた日は、2日目の「開催日時」の行から見出しを取らず、年月日の行から取る
    got = [(d, 'ハートンフェス' in t) for d, t in org_dated_items(org_page_lines(jolie), date(2026, 11, 22))]
    want = [('2026-11-22', True), ('2026-12-19', False)]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 会期中の2日目の見出し {got}")
    # 年の無い日付(花郷園の 11/7)と、放送日・発売日の行
    kagoen = ('<p>毎年春と秋に、珍奇植物を扱う生産者が一堂に会するイベントを開催。</p>'
              '<p>農場オープンデイ</p><p>11/7(土)・11/8(日) 10:00-16:00</p><p>駐車場:5台まで</p>'
              '<p>2026年6月6日(土)夜9時00分放送</p><p>2026.11.20(FRI) RELEASE</p>')
    got = org_dated_items(org_page_lines(kagoen), t0)
    # 11/7 の農場オープンデイ(直売日)は、日付の前1行と後ろ4行に催しの語が無いので候補にしない
    want = []
    if [d for d, _ in got] != want:
        ok = False
    _p(f"  {'OK ' if [d for d, _ in got] == want else '★NG'} 年の無い日付・放送日・発売日 {[d for d, _ in got]}")
    gs = ('<a href="https://greensnap.jp/event/events/">一覧</a>'
          '<a href="https://greensnap.jp/event/events/greensnap-marche-odaiba-2026/">お台場</a>'
          '<a href="/event/events/kadanfes2026autumn/">カダンフェス</a>'
          '<a href="https://greensnap.jp/event/events/greensnap-marche-odaiba-2026/">重複</a>')
    got = org_link_targets(gs, 'https://greensnap.jp/event/', r'/event/events/[^/]+/?$')
    want = ['https://greensnap.jp/event/events/greensnap-marche-odaiba-2026/',
            'https://greensnap.jp/event/events/kadanfes2026autumn/']
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 個別頁へのリンク {got}")
    # 回の個別頁(GreenSnap)は「日時」の下に日付だけが並び、前後に催しの語が無い
    detail = ('<div>日時</div><div>2026年11月21日（土）10:00〜16:00</div>'
              '<div>2026年11月22日（日）10:00〜16:00</div><div>アクセス</div><div>〒192-0034 東京都八王子市</div>')
    got = ([d for d, _ in org_dated_items(org_page_lines(detail), t0, event_words=False)],
           [d for d, _ in org_dated_items(org_page_lines(detail), t0)])
    want = (['2026-11-21'], [])
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 個別頁の日時 {got}")
    got = org_page_title('<title>GreenSnapMarche ABCハウジング八王子住宅公園 &#8211; GreenSnapMarche</title>')
    want = 'GreenSnapMarche ABCハウジング八王子住宅公園'
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 頁の題 {got}")

    _p('\n--- PUKUBOOK ---')
    # 一覧の札の作り(2026-11-05)。会期の終わりは「～8日」「～9月26日」、日付の無い札は予測
    pk = ('<li><p class="date">2026年11月7日<span class="eventDate__weekday">土</span>～8日'
          '<span class="eventDate__weekday eventDate__sunday">日</span></p>\n'
          '<h3><a href="https://pukubook.jp/events/plantspanic-2026">プランツパニック vol.11</a>'
          '<span>Plants Panic Vol.11</span></h3>\n<p class="spotName">福岡 / 平田ナーセリー久留米本店</p></li>'
          '<li><p class="date">2027年3月19日<span>金</span>～9月26日<span>日</span></p>'
          '<h3><a href="#">GREEN✕EXPO2027 横浜花博</a><span>EXPO2027 Yokohama</span></h3>'
          '<p class="spotName">神奈川 / 旧上瀬谷通信施設</p></li>'
          '<li><p class="date">2026年12月30日<span>水</span>～1月3日<span>日</span></p>'
          '<h3><a href="#">年越し市</a><span>New Year Market</span></h3></li>'
          '<li><p class="date">12月</p><h3><a href="#">多肉植物マーケット</a><span>Succulent Market</span></h3>'
          '<p class="spotName">静岡 / 未定</p></li>')
    got = [(s.isoformat(), e.isoformat(), n, a, p) for s, e, n, a, p, _spot in extract_pukubook(pk)]
    want = [('2026-11-07', '2026-11-08', 'プランツパニック vol.11', 'Plants Panic Vol.11', '福岡'),
            ('2027-03-19', '2027-09-26', 'GREEN✕EXPO2027 横浜花博', 'EXPO2027 Yokohama', '神奈川'),
            ('2026-12-30', '2027-01-03', '年越し市', 'New Year Market', '')]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 札 {got}")
    got = [pref_short(x) for x in ('東京都', '京都府', '京都', '北海道', '神奈川県', 'オンライン', '')]
    want = ['東京', '京都', '京都', '北海道', '神奈川', '', '']
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 県の形 {got}")
    # 照合。英名でしか当たらない回と、県で外す回(2026-11-05 の実データ)
    panic = {'slug': 'panic', 'name': '第11回 PLANTS PANIC!!', 'prefecture': '福岡'}
    bbb = {'slug': 'bbb', 'name': 'Bizarre Botanicals Bazaar in Snow Peak MIYAKONOJO Campfield',
           'prefecture': '宮崎'}
    idx = {'2026-11-07': [panic], '2026-11-08': [panic], '2026-11-28': [bbb], '2026-11-29': [bbb]}
    got = [judge('プランツパニック vol.11', '2026-11-07', 'pukubook', idx, [], 45,
                 {'alts': ['Plants Panic Vol.11'], 'span': ['2026-11-07', '2026-11-08'], 'pref': '福岡'}),
           judge('プランツパニック vol.11', '2026-11-07', 'pukubook', idx, [], 45),
           judge("bizarre Park monthly LOCAL MARKET'11", '2026-11-28', 'pukubook', idx, [], 45,
                 {'span': ['2026-11-28', '2026-11-29'], 'pref': '埼玉'}),
           judge("bizarre Park monthly LOCAL MARKET'11", '2026-11-28', 'pukubook', idx, [], 45)]
    want = [('掲載済み', 'panic'), ('取りこぼし', ''), ('取りこぼし', ''), ('掲載済み', 'bbb')]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 英名・県での照合 {got}")
    # 向こうの県が誤っていても会場名が location に出れば当てる。会場名が違えば従来どおり県で外す(2026-11-25)
    bari = {'slug': 'bari', 'name': '第7回 糸島ばりよか多肉市', 'prefecture': '福岡',
            'location': '志摩中央公園（福岡県糸島市志摩初）'}
    bidx = {'2026-12-06': [bari]}
    got = [judge('第7回 糸島ばりよか多肉市', '2026-12-06', 'pukubook', bidx, [], 45,
                 {'pref': '三重', 'place': '三重 / 志摩中央公園'}),
           judge('第7回 糸島ばりよか多肉市', '2026-12-06', 'pukubook', bidx, [], 45,
                 {'pref': '三重', 'place': '三重 / 伊勢市観光文化会館'})]
    want = [('掲載済み', 'bari'), ('取りこぼし', '')]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 県が誤った札を会場名で当てる {got}")

    _p('\n--- 県の読み取り(NextMeet・主催公式の一覧) ---')
    # NextMeet の月別の札(2026-11-05)。日付 → 県のリンク → h3 の順。県のリンクが無い札は空
    nm = ('<h3>この月に見つかりやすい植物</h3>'
          '<span>2026/11/21(土)</span><a aria-label="京都府の植物イベントを見る" href="/plants/kyoto">京都府</a>'
          '<h3>京都シャボテンクラブ11月例会・交換会</h3><p class="line-clamp-3 text-xs">説明</p>'
          '<p class="min-w-0 text-xs text-slate-500 md:text-sm">六孫王会館 1F / 〒601-8471 京都府京都市南区八条町509</p>'
          '<span>2026/11/22(日)</span><h3>県の無い札</h3>')
    got = extract_nextmeet(nm)
    want = [('2026-11-21', '京都シャボテンクラブ11月例会・交換会', '京都', '六孫王会館 1F / 〒601-8471 京都府京都市南区八条町509'),
            ('2026-11-22', '県の無い札', '', '')]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} NextMeet の札 {got}")
    got = [pref_in_text(x) for x in ('2026年11月7日(土)・8日(日) 東京都江東区|スーパービバホーム豊洲店',
                                     '福岡県春日市・福岡市西区|平田ナーセリー', '京都みどりのマルシェ ベンケイソウ',
                                     '東京都府中市', '北海道札幌市', '')]
    want = ['東京', '福岡', '', '', '北海道', '']
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 文中の県 {got}")
    # 主催公式の一覧の見出しの県で、同じ日の別の県の回に当てない(11-05 の Jolie Nursery)
    uj = {'slug': 'urban-jungle', 'name': 'URBAN JUNGLE WEEKS', 'prefecture': '大阪'}
    jt = '開催予定 2026年11月7日(土)・8日(日) 東京都江東区|スーパービバホーム豊洲店 JUNGLE TO YOU'
    got = [judge(jt, '2026-11-07', 'organizer-index', {'2026-11-07': [uj]}, [], 45),
           judge(jt, '2026-11-07', 'organizer-index', {'2026-11-07': [uj]}, [], 45, {'pref': pref_in_text(jt)})]
    want = [('掲載済み', 'urban-jungle'), ('取りこぼし', '')]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 県での照合(主催公式の一覧) {got}")

    _p('\n--- 同じ語の長短と、シリーズ全体の見送り ---')
    _common = {'ビカクシダ', '多肉植物展'}
    got = [matches('ビカクシダ販売会を1月10日に開催', 'ビカクシダ展 in 京都'),
           matches('BORDER BREAKの多肉植物展', 'BORDER BREAK 多肉植物展')]
    want = [False, True]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 多くの主催が使う語だけでは当てない {got}")
    _common = set()
    got = [matches('グランカクタス 2027年 初売り', '3店舗合同の初売り'),
           matches('niwanosoの初売り・植物と鉢の福袋', 'ピクニックガーデン 初売り in せんだい農業園芸センター'),
           matches('ピクニックガーデンの初売りが1月10日に開催', 'ピクニックガーデン 初売り in せんだい農業園芸センター')]
    want = [False, False, True]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 同じ語を2語と数えない {got}")
    mon = ({'key': 'mon', 'name': 'はっぺの多肉 多肉植物の販売日 (毎月第1日曜)', 'aliases': ['はっぺの多肉 + 販売日']}, None, None)
    got = [judge('第44回 サボテン・多肉植物交換会 信濃路交流会', '2027-04-11', 'nextmeet', {}, [mon], 45)[0],
           judge('はっぺの多肉 2月の販売日', '2027-02-07', 'nextmeet', {}, [mon], 45)[0]]
    want = ['取りこぼし', '見送り']
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} シリーズ全体の見送りは語の一部で当てない {got}")

    _p('\n--- LEAFLA の構造化データ ---')
    page = ('<script type="application/ld+json">' + json.dumps({'@type': 'CollectionPage', 'mainEntity': {
        '@type': 'ItemList', 'itemListElement': [{'@type': 'ListItem', 'item': {
            '@type': 'Event', 'name': 'SUNDAY FARMSTAND vol.10', 'startDate': '2027-01-10', 'endDate': '2027-01-11',
            'organizer': {'url': 'https://www.instagram.com/Farm_Stand/'},
            'location': {'name': '農園', 'address': {'streetAddress': '愛知県豊橋市曙町1'}},
            'description': '多肉植物と塊根植物の即売会'}}]}}) + '</script><script type="application/ld+json">{壊れた</script>')
    got = extract_leafla_events(page)
    want = {'SUNDAY FARMSTAND vol.10': {'span': ['2027-01-10', '2027-01-11'], 'pref': '愛知', 'place': '農園 / 愛知県豊橋市曙町1',
                                        'org': 'farm_stand', 'desc': '多肉植物と塊根植物の即売会'}}
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 名前・会期・場所・主催 {got}")
    ex = want['SUNDAY FARMSTAND vol.10']
    fs = {'slug': 'farmstand', 'name': '日曜の農園市', 'organizerIg': 'farm_stand', 'prefecture': '愛知', 'location': '農園(愛知県豊橋市曙町1)'}
    oth = dict(fs, slug='other-city', location='別の会場(愛知県岡崎市1)')
    rj = [('SUNDAY FARMSTAND', '2026-12-20', None, 'SUNDAY FARMSTAND (2026-12-20 農園・愛知県豊橋市)')]
    rk = [('SUNDAY FARMSTAND', '2027-01-10', None, 'SUNDAY FARMSTAND (2027-01-10 広場・大阪府堺市)')]
    got = [judge('SUNDAY FARMSTAND vol.10', '2027-01-10', 'leafla', {'2027-01-10': [e]}, r, 45, ex)[0]
           for e, r in ((fs, []), (oth, []), ({'slug': 'x'}, rj), ({'slug': 'x'}, rk))]
    want = ['掲載済み', '取りこぼし', '取りこぼし', '取りこぼし']
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 主催と場所で当て、前の回や別の県の見送りには当てない {got}")

    _p('\n--- 場所の裏付け(2026-11-06) ---')
    got = [muni_of(x) for x in ('AKOMEYA TOKYO in la kagū / 東京都新宿区矢来町67番地',
                                '兵庫県立フラワーセンター / 兵庫県加西市豊倉町飯森1282-1',
                                'インテックス大阪6号館A / 〒559-0034 大阪府大阪市住之江区南港北1丁',
                                '愛知県西春日井郡豊山町大字豊場', '東京都町田市', '千葉県市川市', '東京都府中市',
                                '平田ナーセリー本城店温室 / 北九州市八幡西区本城3451-2')]
    want = ['新宿区', '加西市', '大阪市', '豊山町', '町田市', '市川市', '府中市', '']
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 市区町村 {got}")
    # 同じ県・同じ日の回でも、市区町村が両方読めて違えば当てない。読めなければ名前だけで決める
    jss = {'slug': 'jss', 'name': 'JSS秋の多肉市', 'prefecture': '群馬',
           'location': 'ヤマダデンキLABI1 LIFE SELECT高崎(群馬県高崎市栄町1-1)'}
    oth = {'slug': 'same-name', 'name': 'Selected Aroids', 'prefecture': '群馬',
           'location': '別の会場(群馬県前橋市)'}
    idx = {'2026-11-14': [jss]}
    t = 'Selected Aroids 即売会'
    got = [judge(t, '2026-11-14', 'nextmeet', idx, [], 45, {'place': '山新 / 群馬県伊勢崎市'}),
           judge(t, '2026-11-14', 'nextmeet', idx, [], 45, {'place': '山新 / 群馬県高崎市'}),
           judge(t, '2026-11-14', 'nextmeet', idx, [], 45, {'place': '会場未定'}),
           judge(t, '2026-11-14', 'nextmeet', {'2026-11-14': [oth]}, [], 45, {'place': '山新 / 群馬県伊勢崎市'}),
           judge(t, '2026-11-14', 'nextmeet', {'2026-11-14': [oth]}, [], 45, {'place': '別の会場 / 群馬県前橋市'})]
    want = [('取りこぼし', ''), ('掲載済み', 'jss'), ('掲載済み', 'jss'), ('取りこぼし', ''), ('掲載済み', 'same-name')]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 場所での照合 {got}")
    # 政令市の区だけを書く相手(NextMeet「広島県佐伯区」)。こちらは市と区
    paf = {'slug': 'paf', 'name': 'P•A•F 〜Plant addict Festa', 'prefecture': '広島',
           'location': '石内ペノン（広島県広島市佐伯区五日市町石内6500-1）'}
    idx = {'2026-11-21': [paf]}
    got = [judge('P•A•F〜Plant addict Festa', '2026-11-21', 'nextmeet', idx, [], 45, {'place': '石内ぺノン / 広島県佐伯区'}),
           judge('P•A•F〜Plant addict Festa', '2026-11-21', 'nextmeet', idx, [], 45, {'place': '別会場 / 広島県安佐南区'})]
    want = [('掲載済み', 'paf'), ('取りこぼし', '')]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 政令市の区での照合 {got}")
    # 会場が2か所の回(2026-11-22 ハートンフェス)。場所の文に市区町村が2つ並ぶ。2つ目で開く日の回にも当てる
    got = [munis_of(x) for x in ('福岡県春日市・福岡市西区|平田ナーセリー 春日店・小戸店',
                                 '大阪府大阪市住之江区南港北1丁目', '東京都江東区豊洲3丁目・夢の島', '会場未定')]
    want = [['春日市', '福岡市'], ['大阪市'], ['江東区'], []]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 並べて書いた市区町村 {got}")
    odo = {'slug': 'odo', 'name': '第4回 ハートンフェス（平田ナーセリー小戸店）', 'prefecture': '福岡',
           'location': '平田ナーセリー小戸店（福岡県福岡市西区）'}
    ht = ('開催予定 2026年11月21日(土)・22日(日) 福岡県春日市・福岡市西区|平田ナーセリー 春日店・小戸店 '
          '第4回 ハートンフェス FES2026 開催日時 11月21日(土)10:00〜16:00|春日店')
    got = [judge(ht, '2026-11-22', 'organizer-index', {'2026-11-22': [odo]}, [], 45,
                 {'pref': '福岡', 'place': ht}),
           judge(ht, '2026-11-22', 'organizer-index', {'2026-11-22': [dict(odo, location='別の店（福岡県久留米市）')]},
                 [], 45, {'pref': '福岡', 'place': ht})]
    want = [('掲載済み', 'odo'), ('取りこぼし', '')]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 会場が2か所の回 {got}")
    # 見送りの注記の所在地も裏付けに使う
    rej = [('多肉植物販売会 (2026-11-08 道の駅 仁保の郷・山口県山口市)', '2026-11-08', None)]
    got = [judge('道の駅の多肉植物販売会 第2回', '2026-11-08', 'nextmeet', {}, rej, 45, {'place': '道の駅 / 山口県下関市'}),
           judge('道の駅の多肉植物販売会 第2回', '2026-11-08', 'nextmeet', {}, rej, 45, {'place': '仁保の郷 / 山口県山口市仁保'})]
    want = [('取りこぼし', ''), ('見送り', rej[0][0])]
    if got != want:
        ok = False
    _p(f"  {'OK ' if got == want else '★NG'} 見送りの場所 {got}")

    _p('\n結果:', 'すべて通過' if ok else '★失敗あり')
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=45)
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--sleep', type=float, default=0.7)
    ap.add_argument('--explain', action='store_true',
                    help='NextMeet・まとめ記事・主催公式の一覧・PUKUBOOK の見出しごとに、当たった掲載済みの回・見送りを出す。'
                         'coverage-gaps.json は書かない(手の照合用)')
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    if args.explain:
        rows = []
        sweep(args.days, args.sleep, explain=rows)
        for src, day, title, verdict, target in sorted(rows):
            print(f"{src}\t{day}\t{verdict}\t{title[:80]}\t→ {str(target)[:80]}")
        print(f"計 {len(rows)} 件(掲載済み {sum(r[3] == '掲載済み' for r in rows)} / "
              f"見送り {sum(r[3] == '見送り' for r in rows)} / 取りこぼし {sum(r[3] == '取りこぼし' for r in rows)})")
        return 0

    # 判定ロジックが壊れたまま巡回すると、もっともらしい0件が書き込まれ、
    # 読む側からは「取りこぼしなし」と区別が付かない。daily の push を
    # 巻き込みたくないのでジョブは止めず、errors に積んで
    # audit の coverage_sweep_broken(urgent) に出す。
    logic_errors = []
    if self_test(verbose=False) != 0:
        logic_errors.append('自己テストが失敗した。判定ロジックが壊れている。'
                            'gaps は当てにならない'
                            '(python3 scripts/coverage-sweep.py --self-test)')

    gaps, errors, stats, unresolved, sources = sweep(args.days, args.sleep)
    errors = logic_errors + errors
    payload = {
        '_note': ('他所のアグリゲータに出ていて当サイトに無いイベントの候補。'
                  'scripts/coverage-sweep.py が毎日書き出す。'
                  '一次情報で裏取りして、掲載するか rejected-events.json に落とす。'
                  'errors が空でないときは巡回そのものが失敗しているので、'
                  'gaps が0件でも「取りこぼしなし」とは言えない。'),
        'sweptOn': today_jst(),
        # 何を見たか。**見ていない情報源があることを、読む側から見えるようにする。**
        # audit.py の coverage_source_missing が listing-policy.json の
        # coverageSources と突き合わせる。
        'sweptSources': sources,
        'daysAhead': args.days,
        'stats': stats,
        'errors': errors,
        'truncatedUnresolved': unresolved,
        'gaps': gaps,
    }
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write('\n')

    print(f"取得できた日: {stats['fetched']} "
          f"/ NextMeetの月: {stats.get('fetched_nextmeet', 0)} "
          f"/ まとめ記事: {stats.get('fetched_matome', 0)} "
          f"/ 主催公式の一覧: {stats.get('fetched_organizer_index', 0)} "
          f"/ PUKUBOOK: {stats.get('fetched_pukubook', 0)} "
          f"/ 候補 {stats['candidates']}件")
    print(f"  うち対象: {stats['in_scope']}件 "
          f"(掲載済み {stats['covered']} / 見送り済み {stats['known_rejected']})")
    print(f"★ 取りこぼし候補: {len(gaps)}件")
    for g in gaps[:20]:
        print(f"    {g['date']} {g['title'][:70]}")
    if unresolved:
        print(f"⚠ 完全版に戻せなかった切り詰め見出し: {len(unresolved)}件"
              f"(判定に使っていない)")
        for u in unresolved[:10]:
            print(f"    {u[:70]}")
    for _sid, _sv in sources.items():
        if not _sv.get('ok'):
            print(f"⚠ 巡回できなかった情報源: {_sid}")
            for _n in _sv.get('notes') or []:
                print(f"    {_n}")
    if errors:
        print(f"⚠ 巡回できなかった日: {len(errors)}")
        for e in errors[:10]:
            print(f"    {e}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
