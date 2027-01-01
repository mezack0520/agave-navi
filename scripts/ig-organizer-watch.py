#!/usr/bin/env python3
"""ig-organizer-watch.py — 主催者の Instagram の最新投稿を Business Discovery で取る。

使い方:
  IG_PAGE_TOKEN=... python3 scripts/ig-organizer-watch.py [--limit N]
  python3 scripts/ig-organizer-watch.py --self-test

何のためか(2026-09-23):
  当サイトの出典は大半が主催の Instagram だが、Instagram は未ログインだと
  本文が取れず、check-cancelled.py は SKIP_DOMAINS で最初から見ていない。
  つまり**Instagram で告知された回は、中止になっても誰も気づかない。**
  ブラウザで embed/captioned を叩く経路は人が居る時しか動かず、
  web_profile_info は 429 で止まる。
  Business Discovery は @agave_navi(プロアカウント)の権限で、相手がプロ
  アカウントならユーザー名だけで最新投稿の本文・日時・URLを返す。フォロー不要。

見張る主催(2026-09-23 に拡大):
  開催予定の回の主催と watch-sources.json の全IGアカウント(次回待ちのシリーズ・
  watch-seeds)。呼び出し上限に収めるため plan_fetch() の周期で分けて取る。
  以前は agave-event-update タスクが組み込みブラウザで同じアカウントを回っていた。

出すもの: organizer-posts.json
  results[username] = {ok, error, code, checkedOn, posts:[{timestamp, permalink, caption}]}
                      今回取らなかった主催は前回の結果を持ち越す
  signals.cancel    = 開催予定の回に対して、その主催の最近の投稿に中止・延期の
                      言い切りがあり、かつ投稿がその回を指している(日付か名前)もの
  signals.unlisted  = 主催の最近の投稿に先の日付が出ているのに、その主催の
                      掲載済みの回のどれとも日付が合わないもの(取りこぼし候補)
                      auto_cancel_ok() を満たす信号は events.json を中止にして
                      applied に反映日を書く(2026-09-26〜)。残りは人が判断する
  errors            = 取れなかった主催(個人アカウント・非公開・名前違い)
  同じ呼び出しの原寸画像から、アイキャッチの候補を staging/eyecatch/ に置く
  (eyecatchlib.py。採否は人が apply-eyecatch.py で書く)

判定の語彙は check-cancelled.py と共有する(CANCEL_WORDS / drop_conditional)。
写しを置かない。雨天中止の条件文や出展者1組の取り止めで鳴らないための
除外規則は向こうで育っている。
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402
import iglib  # noqa: E402
from eyecatchlib import post_code  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, 'organizer-posts.json')

WATCH_HORIZON_DAYS = 120      # これより先の回の主催は見ない
POSTS_PER_USER = 12
CANCEL_LOOKBACK = 45    # 中止の言い切りを探す投稿の古さ
UNLISTED_LOOKBACK = 14  # 取りこぼし候補を探す投稿の古さ
UNLISTED_AHEAD = 150    # 投稿に出た日付が今日から何日先までなら候補にするか
# 年まで書いた先の日付は、古い投稿でも遠い日付でも候補にする(stated_dates)。上の2つの窓だけだと、
# 半年先の回の告知は遠いうちは対象外で、150日前に入ったころには投稿が14日より古く、一度も候補にならない
STATED_LOOKBACK = 120
STATED_AHEAD = 450
# 1回の実行で叩く上限。アプリの呼び出し上限(ほぼ200回/時)の内側に置く
BUDGET = 180
# これより古い持ち越し結果からは信号を出さない
FRESH_DAYS = 3


def _load_cancel_rules():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'check-cancelled.py')
    spec = importlib.util.spec_from_file_location('check_cancelled', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.CANCEL_WORDS, m.drop_conditional


CANCEL_WORDS, drop_conditional = _load_cancel_rules()


def norm(s):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', s or '')).strip()


_MD = re.compile(r'(?<!\d)(\d{1,2})\s*(?:月\s*(\d{1,2})\s*日?|/\s*(\d{1,2})(?!\d))')


_DEADLINE = re.compile(r'締め?切|〆切|まで(?:募集|受付|応募)|応募')
# 締切の見出しが日付の前に付く形「☑️予約締切：10月13日まで」(2026-10-04)。
# 後ろだけを見ていたので、プロトリーフゆめが丘のWS告知で 10/13 が
# 「当サイトに無い先の日付」として出た
_DEADLINE_BEFORE = re.compile(r'(?:締め?切り?|〆切|申込期限|受付期限|予約期限)(?:日)?\s*(?:[：:]|は)?\s*$')
# 搬入・設営・撤収の日も開催日ではない(2026-10-10)。BOTAJAM(11/7-8)のボランティア募集
# 「11/6の前日搬入・設営、11/7・8の運営」の 11/6 が「当サイトに無い先の日付」として
# 10-07 から毎朝出ていた。締切と同じく、日付の直後(同じ行)と直前の見出しで落とす
_SETUP_AFTER = re.compile(r'^\s*(?:[（(][^)）]{1,4}[)）])?\s*(?:の|は)?\s*(?:前日|翌日)?\s*(?:の)?\s*'
                          r'(?:搬入|設営|搬出|撤収|撤去|設置作業|リハーサル)')
_SETUP_BEFORE = re.compile(r'(?:搬入|設営|搬出|撤収)(?:日|作業)?\s*(?:[：:]|は)?\s*$')
# チケットの販売開始日も開催日ではない(2026-10-10)。BOTANICAL BOTANICAL OSAKA(10/31-11/1)の告知
# 「🎫オンラインチケット販売開始\n10月17日(土)20:00〜」の 10/17 が当サイトに無い日付として出た。
# 見出しは日付の前の行に来るので、前の24字(改行を含む)を見る。「販売開始」だけでは
# 当日の苗の販売開始と区別できないので、チケット・前売・整理券・入場券の語があるときだけ
_TICKET_BEFORE = re.compile(r'(?:チケット|前売り?券?|整理券|入場券)[^\n]{0,14}(?:販売|発売|受付|予約)(?:開始)?(?:日)?\s*[：:]?\s*$')
# 休館日・定休日の日付も開催日ではない(2026-10-14)。道の駅やまがた蔵王(@m_yzao)は全投稿の末尾の
# 施設情報に「【休館日】1月1日」を貼っており、scan-organizer-posts.py の一覧に 01-01 が毎朝14行並んでいた。
# 締切・搬入と同じく、日付の直前(同じ行)の見出しと、直後(同じ行)の「は休館」「定休日」で落とす
_CLOSED_BEFORE = re.compile(r'(?:休館日?|休園日?|定休日|店休日?|休業日?|休業期間|臨時休業)\s*[】\]］」)）]?\s*(?:[：:]|は)?\s*$')
_CLOSED_AFTER = re.compile(r'^\s*(?:[（(][^)）]{1,4}[)）])?\s*(?:は|も)?\s*(?:臨時)?(?:休館|休園|定休|店休|休業)')
# 受付・予約・申込の期間の日付も開催日ではない。本文は norm() で改行が空白になっているので、
# 見出しの直後(飾りの記号まで)に来た日付だけを落とす
# (ノトルアトリエ「▪️受付期間:11/15(日)まで」、goodthings.jp「販売期間 11/15(日)21:00 〜 11/23」)。
# 「販売期間」は即売会の会期のこともあるので、チケット・前売の語がある投稿でだけ落とす
# 「募集期間は只今より、12月20日まで」(@vivi_succulent の出店者募集)の「は只今より」も見出しの続きとして読む
_PERIOD_BEFORE = re.compile(r'(?:受付|予約|申込|申し込み|応募|募集)期間\s*[】\]］」：:]?\s*'
                            r'(?:は\s*)?(?:(?:只今|ただいま|現在|本日|今)\s*(?:より|から)\s*)?$')
_SALE_PERIOD_BEFORE = re.compile(r'(?:販売|発売)期間\s*[】\]］」：:]?\s*$')
_TICKET_CTX = re.compile(r'チケット|前売|入場券|整理券')
# 「11/15(日)21:00より 前売りオンラインチケットを発売」「前売り券:11月15日販売」
_TICKET_AFTER = re.compile(r'^\s*(?:[（(][^)）]{1,4}[)）])?\s*(?:\d{1,2}[:：]\d{2})?\s*'
                           r'(?:(?:より|から)?\s*(?:販売|発売)|(?:より|から)\s*[^\s]{0,20}(?:チケット|前売|入場券|整理券)[^\s]{0,14}(?:販売|発売))')
# 整理券・チケットの「前日販売」「先行販売」の見出し(当日販売の日付は開催日なので残す)に続く日付(愛珍植祭 DgJGT6XkxJS の前日販売 1/23)
_TICKET_DAYSALE_BEFORE = re.compile(r'(?:前日|先行)販売\s*[：:]?\s*(?:\d{4}\s*年)?\s*$')
_TICKET_LABEL_BEFORE = re.compile(r'(?:チケット|前売り?券?|整理券|入場券)(?:販売|発売)?(?:日)?\s*[：:]\s*$')
# 前売りの販売の終わり「前売りチケットは11/23(月)24時まで」も開催日ではない(goodthings.jp BIZARRE PLANTS NIGHT)
_TICKET_UNTIL_PRE = re.compile(r'(?:チケット|前売り?券?|整理券|入場券)[^\n。]{0,8}$')
_TICKET_UNTIL_AFTER = re.compile(r'^\s*(?:[（(][^)）]{1,4}[)）])?\s*(?:\d{1,2}(?:[:：]\d{2}|時))?\s*まで')
# 落とした日付から「〜」でつながる会期の終わりも同じ扱い(受付期間 11/1〜11/15 の 11/15)
_RANGE_CONT = re.compile(r'\s*(?:[（(][^)）]{1,4}[)）])?\s*(?:\d{1,2}[:：]\d{2})?\s*[〜~\-–—ー]\s*')


# ボランティア・スタッフの募集の投稿は、開催日の前日・翌日(会場の設営・撤収)を作業日として並べる(2026-10-16)。
# ときめきマルシェ(@tokimeki_marche)の「❤︎ボランティアスタッフ大募集❤︎ / ◆11/28(土) / ◆11/29(日) /
# イベント会場を作る・整備する体験をしてみたい!」は、群馬会場(11/29・掲載済み)の前日の 11/28 を
# 「当サイトに無い先の日付」として出した。搬入・設営の語は日付と別の段落にあり _SETUP_AFTER では落ちない。
# 募集の投稿で、同じ投稿に並べた掲載済みの開催日の前日・翌日だけを落とす(開催日そのものの取りこぼしは残る)
_STAFF_CALL = re.compile(r'(?:ボランティア|スタッフ|お手伝い)[^\n。]{0,8}募集|募集[^\n。]{0,6}(?:ボランティア|スタッフ)')


def staff_work_days(cap, mds, known_md, today):
    """スタッフ募集の投稿に並ぶ、掲載済みの開催日(同じ投稿に書かれたもの)の前日・翌日。{(月, 日)}"""
    if not _STAFF_CALL.search(cap or ''):
        return set()
    anchor = mds & known_md
    out = set()
    for (mo, d) in mds - known_md:
        y = today.year if (mo, d) >= (today.month, today.day) else today.year + 1
        try:
            c = datetime(y, mo, d)
        except ValueError:
            continue
        for n in (-1, 1):
            x = c + timedelta(days=n)
            if (x.month, x.day) in anchor:
                out.add((mo, d))
    return out


# 中止のお知らせの末尾に書く次回の日付は、中止された回ではない。
# 「10月25日のホコテンは中止いたします。次回は12月13日(日)に開催予定です」で 12/13 の回が鳴った
_NEXT_DATE = re.compile(r'次回[^。]{0,15}?(?<!\d)\d{1,2}\s*(?:月\s*\d{1,2}\s*日?|/\s*\d{1,2}(?!\d))')


def cancel_month_days(text):
    """中止の照合に使う (月, 日)。『次回は◯月◯日』の日付を除く"""
    return month_days(_NEXT_DATE.sub(' ', text))


def month_days(text):
    """本文に出る (月, 日)。『9月26日』『9/26』。年やURLの数字は拾わない"""
    out = set()
    ticket_ctx = bool(_TICKET_CTX.search(text))
    last_drop = -1
    for m in _MD.finditer(text):
        if last_drop >= 0 and _RANGE_CONT.fullmatch(text[last_drop:m.start()]):
            last_drop = m.end()
            continue
        _pre = re.sub(r'[^\w\s：:】\]］」]+\s*$', '', text[max(0, m.start() - 16):m.start()])  # 「▪️」などの飾りを除く
        if _PERIOD_BEFORE.search(_pre) or (
                ticket_ctx and (_SALE_PERIOD_BEFORE.search(_pre)
                                or _TICKET_AFTER.search(text[m.end():m.end() + 50])
                                or _TICKET_LABEL_BEFORE.search(text[max(0, m.start() - 12):m.start()])
                                or _TICKET_DAYSALE_BEFORE.search(_pre)
                                or (_TICKET_UNTIL_PRE.search(text[max(0, m.start() - 16):m.start()])
                                    and _TICKET_UNTIL_AFTER.search(text[m.end():m.end() + 16])))):
            last_drop = m.end()
            continue
        # 「募集は9月30日で締め切ります」のような締切日は開催日ではない
        # 後ろは同じ行の中だけを見る。次の行の「予約締切」で開催日まで落としていた(2026-10-04)
        if _DEADLINE.search(text[m.end():m.end() + 12].split('\n')[0]):
            continue
        if _DEADLINE_BEFORE.search(text[max(0, m.start() - 10):m.start()]):
            continue
        if _SETUP_AFTER.search(text[m.end():m.end() + 14].split('\n')[0]):
            continue
        if _SETUP_BEFORE.search(text[max(0, m.start() - 8):m.start()]):
            continue
        if _TICKET_BEFORE.search(text[max(0, m.start() - 24):m.start()]):
            continue
        if _CLOSED_BEFORE.search(text[max(0, m.start() - 12):m.start()].split('\n')[-1]):
            continue
        if _CLOSED_AFTER.search(text[m.end():m.end() + 12].split('\n')[0]):
            continue
        if _NOTICE_AFTER.search(text[m.end():m.end() + 20].split('\n')[0]):
            continue
        mo = int(m.group(1))
        d = int(m.group(2) or m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            out.add((mo, d))
    return out


# 中止・変更を知らせる日も開催日ではない。「中止の場合は、前日(12月26日)にお知らせいたします」(タニトピア DgtJgNTSE6_)
_NOTICE_AFTER = re.compile(r'^\s*[)）]?\s*(?:[（(][^)）]{1,4}[)）])?\s*(?:の?\s*\d{1,2}(?:[:：]\d{2}|時)\s*)?(?:まで|頃)?\s*に\s*'
                           r'(?:お知らせ|告知|ご案内|ご連絡|連絡|判断|決定|発表|公表)')


# 会期の範囲「10月8日(木)~11日(日)」「10/8〜10/11」「10/8~11」
_RANGE = re.compile(
    r'(?<!\d)(\d{1,2})\s*(?:月\s*(\d{1,2})\s*日?|/\s*(\d{1,2}))\s*(?:\([^)]{1,4}\))?\s*'
    r'[〜~\-–—ー]\s*(?:(\d{1,2})\s*(?:月|/)\s*)?(\d{1,2})(?!\d)\s*日?')


def md_ranges(text):
    """本文に出る会期の範囲 [((月,日),(月,日))]。終わりの月が省かれていれば始まりの月"""
    out = []
    for m in _RANGE.finditer(text):
        mo1, d1 = int(m.group(1)), int(m.group(2) or m.group(3))
        mo2 = int(m.group(4) or mo1)
        d2 = int(m.group(5))
        if 1 <= mo1 <= 12 and 1 <= mo2 <= 12 and 1 <= d1 <= 31 and 1 <= d2 <= 31:
            out.append(((mo1, d1), (mo2, d2)))
    return out


def umbrella_days(text, org_events, today):
    """掲載済みの回を内に含む、より長い会期の日(月,日)。

    主催が「本イベントは 10月8日(木)~11日(日) に開かれる DESIGN WEEKEND OSAKA の
    枠組で開催」と書くと、その上位の催しの会期の端が当サイトに無い日付として出た
    (2026-10-03 ミドリアン 10/9-10 に対し 10/8)。掲載済みの回を丸ごと含む範囲は
    上位の会期であって別の回ではない。範囲の始まりと終わりの両方が掲載済みの回の
    外にあるとは限らないので、範囲内の日をすべて既知にする。

    範囲の年は、掲載済みの回を含む年を前年・今年・翌年から探す(2026-10-10)。
    以前は「始まりが今日より前なら翌年」と決めていたので、上位の会期の途中
    (10/9 以降)に読むと範囲が 2027-10-08〜11 になり、2026年の回を含まず、
    会期末の 10/11 が 10-09・10-10 と2日続けて当サイトに無い日付として出た。
    """
    days = set()
    for (a, b) in md_ranges(text):
        for ya in (today.year, today.year + 1, today.year - 1):
            yb = ya if b >= a else ya + 1
            try:
                da, db = datetime(ya, *a), datetime(yb, *b)
            except ValueError:
                break
            if not (0 < (db - da).days <= 62):
                break
            hit = False
            for e in org_events:
                try:
                    ea = datetime.strptime(e['date'], '%Y-%m-%d')
                    eb = datetime.strptime(e.get('dateEnd') or e['date'], '%Y-%m-%d')
                except (KeyError, ValueError):
                    continue
                if da <= ea and eb <= db and (eb - ea) < (db - da):
                    d = da
                    while d <= db:
                        days.add((d.month, d.day))
                        d += timedelta(days=1)
                    hit = True
                    break
            if hit:
                break
    return days


def event_md(e):
    s = set()
    for k in ('date', 'dateEnd'):
        v = e.get(k) or ''
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
            s.add((int(v[5:7]), int(v[8:10])))
    return s


def name_key(e):
    """投稿がその回を名前で指しているかを見る鍵。数字・記号・「vol.◯」を落とした先頭6字(小文字)。
    本文の側も sitelib.name_key_text に通してから当てる。

    2026-10-08 まで、落とす文字を文字クラス [0-9第回vol.Vol...] で書いていたので、
    v・o・l を名前の途中からも落としていた(「Plant Freaks」→「PantFr」、
    「AGAVE MEETING」→「AGAEME」)。掲載575件のうち57件の鍵が本文に当たらない形で、
    名前で指した中止の告知・出店者の投稿の既知判定が、その回だけ効いていなかった。
    規則は sitelib.name_key_text(監査 time_vs_organizer_post も同じ鍵で投稿を引く)。"""
    return sitelib.name_key_text(e.get('name') or '')[:6]


def upcoming_by_org(events, today):
    """開催予定の回を主催ごとに束ねる(中止の見張り)。主催の引き方は sitelib.organizer_ig_handles"""
    lim = (today + timedelta(days=WATCH_HORIZON_DAYS)).strftime('%Y-%m-%d')
    t = today.strftime('%Y-%m-%d')
    by = {}
    for e in events:
        if sitelib.is_cancelled(e):
            continue
        end = e.get('dateEnd') or e.get('date') or ''
        if not end or end < t or (e.get('date') or '') > lim:
            continue
        for u in sitelib.organizer_ig_handles(e):
            by.setdefault(u, []).append(e)
    return by


def all_by_org(events):
    """主催ごとの回。organizerIg に加えて、出典URLがその人のプロフィールの回も含める。

    organizerIg が空で url だけがプロフィールを指す回が多い
    (plant to new home は url=@bwoocraftplants / organizerIg 無し)。
    organizerIg だけで束ねると、その人の投稿に出る掲載済みの日付が
    「当サイトに無い日付」として出た(2026-09-24)。
    """
    by = {}
    for e in events:
        for h in sitelib.organizer_ig_handles(e):
            by.setdefault(h, []).append(e)
    return by


# 名前の先頭の語だけで当てるとき、語そのものが一般名なら当てない(「多肉 マルシェ」の「多肉」)
_GENERIC_HEAD = {'多肉', '多肉植物', '植物', '塊根', 'アガベ', 'サボテン', '園芸', 'グリーン', 'ボタニカル',
                 'マルシェ', 'フェス', 'イベント', '即売会', '販売会', 'plants', 'plant', 'botanical',
                 'green', 'market', 'the', '縁日', '植物と', '植物販売会', '店頭即売会', 'プレミアム',
                 # 英語の一般語と地名(本文に別の意味で出る)
                 'agave', 'american', 'anthurium', 'back', 'bikaku', 'bizarre', 'border', 'bota', 'botanic',
                 'bromeliad', 'camp', 'coco', 'code', 'collect', 'collection', 'cross', 'deep', 'direct',
                 'dyckia', 'enjoy', 'eternal', 'exploring', 'flex', 'from', 'fuji', 'garden', 'gardens', 'good',
                 'grace', 'grow', 'gunma', 'happy', 'hello', 'joyful', 'jungle', 'kagoshima', 'kisarazu',
                 'kitakyushu', 'kyoto', 'life', 'little', 'love', 'mine', 'must', 'nagasaki', 'ordinary',
                 'paradise', 'petit', 'picnic', 'piece', 'pine', 'plump', 'rare', 'roots', 'spicy', 'spine',
                 'succulents', 'sunny', 'taniku', 'team', 'tiger', 'tottori', 'urban', 'walk', 'wild', 'wonder',
                 'yamaguchi', 'yell'}
# 同じ日に複数の催しがあり得る大都市は、市名だけでは当てない
_BIG_CITIES = {'札幌市', '仙台市', 'さいたま市', '千葉市', '横浜市', '川崎市', '相模原市', '新潟市', '静岡市',
               '浜松市', '名古屋市', '京都市', '大阪市', '堺市', '神戸市', '岡山市', '広島市', '北九州市',
               '福岡市', '熊本市'}


def name_head(e):
    """名前の先頭の語(「HAZE -various genres marche-」→ haze、「植祭 植物で…」→ 植祭)。
    name_key は先頭6字なので、短い名前に副題が続くと本文の「HAZE(茨城)」「植祭(静岡 つま恋)」に当たらない。
    回数(第17回)と一般名は返さない"""
    for t in re.split(r'[\s　（(【\[「『・/|~〜\-—–!！?？]+', norm(e.get('name') or '')):
        t = t.strip().lower()
        if not t or re.fullmatch(r'第?[\d一二三四五六七八九十壱弐参肆伍]+回?|vol\.?\d*|\d{4}年?', t):
            continue
        if (t in _GENERIC_HEAD or len(t) < 2 or (t.isascii() and len(t) < 4)
                or (len(t) == 2 and not re.fullmatch(r'[一-龠]{2}', t))):
            return ''
        return t
    return ''


def date_windows(cap, iso):
    """本文のうち、iso の日付(同じ月の±3日。「11/21.22」の2日目を含める)を書いた箇所の前後。小文字・空白なし"""
    try:
        mo, d = int(iso[5:7]), int(iso[8:10])
    except ValueError:
        return ''
    t = norm(cap)
    out = []
    for m in _MD.finditer(t):
        try:
            mm, dd = int(m.group(1)), int(m.group(2) or m.group(3))
        except (TypeError, ValueError):
            continue
        if mm == mo and abs(dd - d) <= 3:
            out.append(t[max(0, m.start() - 12):m.end() + 24])
    return ' / '.join(out).lower()


def location_city(e):
    """location の「◯◯県◯◯市」の市。大都市と東京23区は返さない"""
    for _p, c in sitelib._PLACE_ADDR_CITY_RE.findall(norm(e.get('location') or '')):
        if c.endswith('市') and len(c) >= 3 and c not in _BIG_CITIES:
            return c
    return ''


def known_elsewhere(cap, iso, day_index, rejected_by_day, code=''):
    """その日付の話が、別の主催で掲載済みの回か、見送り済みの回を指しているか。

    出店者やコラボ相手の投稿には、主催が別の回の日付が出る(叢宴の出店者が
    書いた10/3は、ぼっち植堂主催の回として掲載済みだった)。
    その日の回の名前か会場が本文に出ていれば既知とみなす。
    """
    c = norm(cap).replace(' ', '').lower()
    cn = sitelib.name_key_text(cap)
    for e in day_index.get(iso, []):
        k = name_key(e)
        v = norm(e.get('venue') or '').replace(' ', '').lower()
        if (k and len(k) >= 3 and k in cn) or (v and len(v) >= 4 and v[:8] in c):
            return True
        # 長い別名(「変態植物倶楽部FES」)は本文のどこにあっても当てる。短い略称は下で日付の近くだけを見る
        if any(len(a) >= 6 and a in c for a in (norm(x).replace(' ', '').lower() for x in e.get('aliases') or [])):
            return True
        # 出店者の予定表は短い名前か開催地の市だけを書く(「11/21.22 HAZE(茨城)」「11/21 岡山県津山市」)。
        # 語が短いので、その日付の前後(同じ予定の行)に出たときだけ当てる
        near = date_windows(cap, iso)
        # 略称は aliases に置く(「花友フェスタ」を予定表は「12/19 花友(大阪)」と書く)
        for h in {name_head(x) for x in [e] + [{'name': a} for a in (e.get('aliases') or [])]}:
            if h and near and (re.search(r'(?<![a-z])' + re.escape(h) + r'(?![a-z])', near)
                               if h.isascii() else h in near.replace(' ', '')):
                return True
        city = location_city(e)
        if city and city in near.replace(' ', ''):
            return True
        # 主催のアカウントに触れていれば、その主催の回の話(叢宴の出店者は
        # 「主催のぼっちさん @bocchi_syokudou」と書き、会場名は表記が揺れていた)
        # Graph API の本文はメンションの @ が落ちて届く(「主催のぼっちさん bocchi_syokudou」)。
        # @ を要求せず、ハンドルが語として出ているかで見る
        org = (e.get('organizerIg') or '').strip().lstrip('@').lower()
        if org and len(org) >= 4 and re.search(r'(?<![a-z0-9_.])' + re.escape(org) + r'(?![a-z0-9_])',
                                               norm(cap).lower()):
            return True
    # 見送りの記録がこの投稿を出典に挙げていれば、投稿のどの日付も既知(名前が本文に出ない回。和歌山サボテンクラブの新年会)。
    # 見送りの会期の外の日付(本文のスタンプラリーの期限など)も同じ投稿の話なので、日付で絞らない
    if code and len(code) >= 8:
        for rs in rejected_by_day.values():
            if any(code in json.dumps(r, ensure_ascii=False) for r in rs):
                return True
    # seriesWide の見送り(毎月の交換会など)は日付で絞らない(day_indexes の '*')。名前の先頭だけでは当てない
    if any(sitelib.series_rejected(cap, r) for r in rejected_by_day.get('*', [])):
        return True
    for r in rejected_by_day.get(iso, []):
        for nm in [r.get('name') or ''] + list(r.get('aliases') or []):
            k = norm(re.sub(r'\s*\(.*$', '', nm)).replace(' ', '').lower()[:6]
            if k and len(k) >= 3 and k in c:
                return True
    return False


def day_indexes(events, rejected_items):
    """日付 → その日にかかる回 / 見送り"""
    di, ri = {}, {}
    for e in events:
        try:
            a = datetime.strptime(e['date'], '%Y-%m-%d')
            b = datetime.strptime(e.get('dateEnd') or e['date'], '%Y-%m-%d')
        except (KeyError, ValueError):
            continue
        d = a
        while d <= b and (d - a).days <= 62:
            di.setdefault(d.strftime('%Y-%m-%d'), []).append(e)
            d += timedelta(days=1)
    # 見送りは会期の全日で引く(2日開催の2日目が残り続けた。sitelib.rejected_days)
    for r in rejected_items:
        if r.get('seriesWide') is True:
            ri.setdefault('*', []).append(r)
            continue
        for iso in sitelib.rejected_days(r):
            ri.setdefault(iso, []).append(r)
    return di, ri


def analyze_posts(username, posts, org_events, all_org_events, today, day_index=None, rejected_by_day=None):
    """(cancel信号, unlisted候補) を返す"""
    cancel, unlisted = [], []
    own_iso = own_days(all_org_events)
    # 日程を変える前の日も既知(own_days が入れる)。変更の告知は変更前の日も書く
    known_md = {(int(d[5:7]), int(d[8:10])) for d in own_iso}
    for e in all_org_events:
        known_md |= event_md(e)
        # 会期の途中の日も既知として扱う(長期開催の「本日も開催」で鳴らさない)
        try:
            a = datetime.strptime(e['date'], '%Y-%m-%d')
            b = datetime.strptime(e.get('dateEnd') or e['date'], '%Y-%m-%d')
            if (b - a).days <= 62:
                d = a
                while d <= b:
                    known_md.add((d.month, d.day))
                    d += timedelta(days=1)
        except (KeyError, ValueError):
            pass
    for p in posts:
        ts = p.get('timestamp') or ''
        try:
            pdt = datetime.strptime(ts[:10], '%Y-%m-%d')
        except ValueError:
            continue
        age = (today - pdt).days
        cap = norm(p.get('caption'))
        if not cap:
            continue
        mds = month_days(cap)
        if age <= CANCEL_LOOKBACK:
            blob = drop_conditional(cap)
            words = sorted({w for w in CANCEL_WORDS if w in blob})
            if words:
                cmds = cancel_month_days(cap)
                for e in org_events:
                    hit_date = bool(event_md(e) & cmds)
                    k = name_key(e)
                    hit_name = bool(k) and k in sitelib.name_key_text(cap)
                    # 投稿がこの回を指していると言えるときだけ鳴らす。
                    # 主催が年に何度も開く場合、別の回の中止で全回が鳴るのを防ぐ
                    if hit_date or hit_name:
                        cancel.append({'slug': e['slug'], 'date': e['date'],
                                       'username': username, 'words': words,
                                       'permalink': p.get('permalink'),
                                       'postedOn': ts[:10],
                                       'by': 'date' if hit_date else 'name'})
        if age <= UNLISTED_LOOKBACK and _looks_like_own_announcement(cap):
            fut = []
            for (mo, d) in sorted(mds - known_md - umbrella_days(cap, all_org_events, today)
                                  - staff_work_days(cap, mds, known_md, today)):
                y = today.year if (mo, d) >= (today.month, today.day) else today.year + 1
                try:
                    cand = datetime(y, mo, d)
                except ValueError:
                    continue
                if 0 <= (cand - today).days <= UNLISTED_AHEAD:
                    iso = cand.strftime('%Y-%m-%d')
                    if known_elsewhere(cap, iso, day_index or {}, rejected_by_day or {},
                                       post_code(p.get('permalink'))):
                        continue
                    fut.append(iso)
            if fut:
                unlisted.append({'username': username, 'dates': fut,
                                 'permalink': p.get('permalink'),
                                 'postedOn': ts[:10],
                                 'excerpt': cap[:120]})
        if age <= STATED_LOOKBACK:
            # 日程変更の告知は変更前の日も書く。掲載済みの回の前後3日は同じ回の話とみなす
            moved = {(datetime.strptime(x, '%Y-%m-%d') + timedelta(days=i)).strftime('%Y-%m-%d')
                     for x in own_iso for i in range(-3, 4)} if '変更' in cap else own_iso
            far = [iso for iso in stated_dates(cap, today) if iso not in moved
                   and not known_elsewhere(cap, iso, day_index or {}, rejected_by_day or {},
                                           post_code(p.get('permalink')))]
            if far:
                unlisted.append({'username': username, 'dates': far, 'permalink': p.get('permalink'),
                                 'postedOn': ts[:10], 'excerpt': cap[:120]})
    # 取りこぼし候補は主催ごとに1件へ畳む(同じ日付を何投稿も繰り返すため)
    if unlisted:
        dates = sorted({d for u in unlisted for d in u['dates']})
        first = unlisted[0]
        unlisted = [{'username': username, 'dates': dates,
                     'permalink': first['permalink'], 'postedOn': first['postedOn'],
                     'excerpt': first['excerpt']}]
    # 同じ回に同じ投稿で複数回鳴らさない
    seen, uniq = set(), []
    for c in cancel:
        k = (c['slug'], c['permalink'])
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return uniq, unlisted


# 取りこぼし候補は「主催が自分の催しを告知している投稿」に限る。
# 初回(2026-09-23)は40件出て、大半が別イベントへの出店告知・ワークショップ・
# 株の紹介文・リポストだった。出店側の言い回しを先に落とし、開催の名乗りを要る
_VENDOR_SIDE = ('出店のお知らせ', 'に出店', '出店します', '出店させて', '出店致します',
                '出店いたします', '参加させて', '参加します', '出店イベント', '出展します',
                '次の出店', '出店は', 'Repost', 'repost', 'リポスト', '出店者様募集', '出店者募集', '出展者募集')
_OWN_EVENT = ('開催', '日時', '日程', '会場')
# 主催が工務店や商業施設だと植物と無関係の催し(住宅展示会など)も拾うため
_PLANT_WORDS = ('植物', 'アガベ', '塊根', '多肉', 'サボテン', '園芸', '植木', 'グリーン',
                'ボタニカル', 'プランツ', 'plant', 'Plant', 'PLANT', '観葉', '盆栽', '苗')


_STATED = re.compile(r'(20\d\d)\s*[年./]\s*(\d{1,2})\s*[月./]\s*(\d{1,2})(?!\d)')
_STATED_NEAR = ('開催', '日時', '日程', '会場', '場所', '会期', 'お会い', '会える', '📅', '🗓', '📍', '📆',
                '公園', '広場', 'ホール', 'メッセ', '会館', 'ドーム')
# その日付が、募集の締め切り・発送・休み・教室など、催しの日ではないことを示す語
_STATED_NOT = ('締切', '締め切', '〆切', '期限', '応募', '申込', '申し込', '受付', '予約', '発送', '休業', '休み', '休館',
               '営業', '販売日時', '前日販売', '有効', 'ワークショップ', '講座', '教室', '体験', '抽選', '福袋', '出展期間',
               '早割', '早期', '入荷', '更新')


def stated_dates(cap, today):
    """本文に年まで書いてある先の日付のうち、催しの日と読めるもの(ISO)。

    2026-12-31 に、出店者募集で先に告知された回が4つ抜けていた(愛珍植祭 広島 9/25、多肉とみどりのマルシェ
    3/20、タイガープランツハンダーズ 4/25 など)。募集の投稿は出店側の言い回し(_VENDOR_SIDE)で丸ごと落ち、
    年末の振り返りに書かれた次の次の回(花友フェスタ 名古屋 11/6、THE BOTANICAL SHOW 8th)は遠すぎて落ちていた。
    """
    if not any(w in cap for w in _PLANT_WORDS):
        return []
    out = set()
    for m in _STATED.finditer(cap):
        try:
            d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if not 0 <= (d - today).days <= STATED_AHEAD:
            continue
        before, after = cap[max(0, m.start() - 60):m.start()], cap[m.end():m.end() + 60]
        if any(w in before[-22:] for w in _STATED_NOT) or re.match(r'[^\n。]{0,12}(?:まで|以降|より|から順次|スタート|締)', after):
            continue
        if any(w in before + after for w in _STATED_NEAR):
            out.add(d.strftime('%Y-%m-%d'))
    return sorted(out)


def own_days(org_events):
    """その主催の回の会期の全日と、日程を変える前の初日(ISO)"""
    days = set()
    for e in org_events:
        try:
            a = datetime.strptime(e['date'], '%Y-%m-%d')
            b = datetime.strptime(e.get('dateEnd') or e['date'], '%Y-%m-%d')
        except (KeyError, ValueError):
            continue
        for i in range(min((b - a).days, 62) + 1):
            days.add((a + timedelta(days=i)).strftime('%Y-%m-%d'))
        prev = sitelib.previous_start_date(e)
        if prev:
            for i in range((b - a).days + 1):
                days.add((datetime.strptime(prev, '%Y-%m-%d') + timedelta(days=i)).strftime('%Y-%m-%d'))
    return days


def _looks_like_own_announcement(cap):
    if any(w in cap for w in _VENDOR_SIDE):
        return False
    if not any(w in cap for w in _PLANT_WORDS):
        return False
    return sum(1 for w in _OWN_EVENT if w in cap) >= 2




CAPTION_MAX = 2200


def fetch_posts(ig_id, username, token):
    """最新投稿。image は原寸画像のURL(署名付きで期限があるので保存しない)"""
    bd, err = iglib.business_discovery(
        ig_id, username, token,
        f'username,media.limit({POSTS_PER_USER})'
        '{caption,timestamp,permalink,media_type,media_url,thumbnail_url}')
    if err:
        return None, err
    media = (bd.get('media') or {}).get('data') or []
    posts = [{'timestamp': m.get('timestamp'), 'permalink': m.get('permalink'),
              # 本文は切らない(Instagram の上限は 2,200字)。800字で切っていた間は、450件ほどの投稿で
              # 後半に書かれた回の日付と時刻が落ち、time_vs_organizer_post が前半の別の催しの時刻で鳴った
              'caption': (m.get('caption') or '')[:CAPTION_MAX],
              'image': (m.get('thumbnail_url') if m.get('media_type') == 'VIDEO'
                        else m.get('media_url'))} for m in media]
    return posts, None


def _days(a, b):
    try:
        return (datetime.strptime(a, '%Y-%m-%d') - datetime.strptime(b, '%Y-%m-%d')).days
    except (TypeError, ValueError):
        return 10 ** 6


def is_personal(r):
    """Business Discovery で読めない相手(個人アカウント・名前違い)。毎日叩いても変わらない"""
    if not r or r.get('ok'):
        return False
    msg = r.get('error') or ''
    return r.get('code') == 110 or '見つかりません' in msg or 'Cannot find User' in msg


def plan_fetch(tg, watch_handles, prev, today_s, budget):
    """今回取る主催を決める。(今回取る, 見張り対象の全体)。

    見張り対象は開催予定の回の主催(tg)と watch-sources.json の全IGアカウント。
    1回の呼び出し上限(ほぼ200回/時)に収めるため、全部を毎日は取らない。
      開催予定の回の主催  毎日(中止の見張り)
      それ以外            2日に1回(次回開催の告知待ち)
      読めない相手        7日に1回(プロアカウントに切り替わることがある)
    """
    accounts = set(tg) | set(watch_handles)
    due = []
    for u in accounts:
        r = prev.get(u)
        age = _days(today_s, (r or {}).get('checkedOn'))
        need = 7 if is_personal(r) else (1 if u in tg else 2)
        if age >= need:
            due.append((0 if u in tg else 1, -min(age, 999), u))
    due.sort()
    return [u for _, _, u in due][:budget], accounts


# 人を待たずに中止にしてよい信号(2026-09-26)。
# 第二回アガベースは主催が前日昼に「開催中止」と告知し、翌朝の巡回で
# organizer_cancel_signal(urgent) まで出ていたのに、人が言うまで開催予定の
# まま載っていた。当日の朝に中止の回を「開催予定」と出すのが一番まずい。
# 誤って中止にするほうも同じくらいまずいので、条件は狭く取る:
#   - 語は「開催中止」「開催を中止」だけ。「中止のお知らせ」「中止となりました」は
#     ワークショップやくじ等の一部企画の取り止めでも使われる
#   - 延期・順延・見合わせの語が本文にあれば人に回す(日程変更の可能性)
#   - 投稿がその回の日付を指している(名前だけの一致では反映しない)
#   - 投稿がその回を掲載した日以降、開催日以前
# 出展者1組の取り止めと天候の条件文は drop_conditional が先に落としている。
AUTO_CANCEL_WORDS = ('開催中止', '開催を中止')
_NOT_AUTO = ('延期', '順延', '見合わせ', '見送', '日程変更', '振替')


def auto_cancel_ok(sig, ev, caption, reviewed=None):
    # 人が一次情報を見て記録した回(cancel-reviewed.json)は、記録より古い投稿では動かさない。
    # 自動の中止を人が戻したとき、翌日また中止にしないため
    if (reviewed or {}).get(sig.get('slug'), '') >= (sig.get('postedOn') or '~'):
        return False
    if sig.get('by') != 'date':
        return False
    if not any(w in AUTO_CANCEL_WORDS for w in sig.get('words') or []):
        return False
    if any(w in (caption or '') for w in _NOT_AUTO):
        return False
    posted = sig.get('postedOn') or ''
    if posted < (ev.get('addedDate') or '') or posted > (ev.get('date') or ''):
        return False
    return not sitelib.is_cancelled(ev)


def load_reviewed():
    try:
        with open(os.path.join(REPO, 'scripts', 'cancel-reviewed.json'), encoding='utf-8') as f:
            items = json.load(f).get('items') or []
    except (OSError, ValueError):
        items = []
    out = {}
    for r in items:
        sl, on = r.get('slug'), str(r.get('checkedOn') or '')
        if sl and on > out.get(sl, ''):
            out[sl] = on
    return out


def apply_auto_cancels(signals, events, captions, today_s, reviewed=None):
    """auto_cancel_ok を満たす信号で events を中止にする。反映した slug を返す"""
    by = {e.get('slug'): e for e in events}
    done = []
    for sig in signals:
        ev = by.get(sig.get('slug'))
        if not ev or not auto_cancel_ok(sig, ev, captions.get(sig.get('permalink'), ''), reviewed):
            continue
        ev['eventStatus'] = 'cancelled'
        ev['cancelledOn'] = sig['postedOn']
        ev.setdefault('cancelReason', '主催がInstagramで開催中止を告知')
        ev['cancelNoticeUrl'] = sig['permalink']
        ev['updatedAt'] = today_s
        sig['applied'] = today_s
        done.append(ev['slug'])
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0, help='今回取る主催の数を絞る(試験用)')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)

    token = os.environ.get('IG_PAGE_TOKEN', '').strip()
    if not token:
        sys.exit('IG_PAGE_TOKEN が無い')
    today = datetime.strptime(sitelib.today_jst(), '%Y-%m-%d')
    today_s = today.strftime('%Y-%m-%d')
    with open(os.path.join(REPO, 'events.json'), encoding='utf-8') as f:
        events = json.load(f)
    tg = upcoming_by_org(events, today)
    allorg = all_by_org(events)
    try:
        with open(os.path.join(REPO, 'rejected-events.json'), encoding='utf-8') as f:
            _rej = json.load(f).get('items') or []
    except (OSError, ValueError):
        _rej = []
    day_index, rejected_by_day = day_indexes(events, _rej)
    try:
        with open(os.path.join(REPO, 'watch-sources.json'), encoding='utf-8') as f:
            watch = [x['handle'] for x in json.load(f).get('igAccounts') or [] if x.get('handle')]
    except (OSError, ValueError, KeyError):
        watch = []
    try:
        with open(OUT, encoding='utf-8') as f:
            prev = json.load(f).get('results') or {}
    except (OSError, ValueError):
        prev = {}
    names, accounts = plan_fetch(tg, watch, prev, today_s, a.limit or BUDGET)

    out = {'_note': ('主催者の Instagram の最新投稿。scripts/ig-organizer-watch.py が毎日書く。'
                     '全アカウントを毎日は取らない(plan_fetch() の周期)。今回取らなかった主催は'
                     '前回の結果を checkedOn つきで持ち越す。signals は取得から'
                     f'{FRESH_DAYS}日以内の結果で出す。errors の多くは相手が個人アカウントで、異常ではない'),
           'checkedOn': today_s,
           'stats': {'accounts': len(accounts), 'targets': len(names), 'fetched': 0},
           'results': {u: r for u, r in prev.items() if u in accounts},
           'signals': {'cancel': [], 'unlisted': []}, 'errors': []}

    me, err = iglib.call('GET', 'me', token, fields='instagram_business_account')
    ig_id = ((me or {}).get('instagram_business_account') or {}).get('id')
    if not ig_id:
        out['fatal'] = f'Instagram アカウントを解決できない: {err}'
        _write(out)
        sys.exit(out['fatal'])

    stopped = None
    fresh = {}
    fresh_err10 = 0
    for i, u in enumerate(names):
        posts, err = fetch_posts(ig_id, u, token)
        if err:
            code = err.get('code')
            msg = (err.get('error_user_msg') or err.get('message') or '')[:160]
            if code in iglib.RATE_CODES:
                stopped = f'{u} でレート制限({code})。残り {len(names) - i} 件は次回'
                break
            # 権限不足(#10)は相手によらず全件で同じ結果になる。最初の3件が
            # そろって #10 なら打ち切って fatal にする。2026-09-23 の初回は
            # instagram_manage_insights が無く、102件すべて #10 で回り切っていた
            if code == 10:
                fresh_err10 += 1
                if i == 2 and fresh_err10 == 3:
                    out['fatal'] = ('権限不足(#10)。Business Discovery には '
                                    'instagram_basic / instagram_manage_insights / '
                                    'pages_read_engagement を付けたトークンが要る: ' + msg)
                    break
            out['results'][u] = {'ok': False, 'error': msg, 'code': code, 'checkedOn': today_s}
        else:
            fresh[u] = posts
            out['results'][u] = {'ok': True, 'checkedOn': today_s,
                                 'posts': [{k: p[k] for k in ('timestamp', 'permalink', 'caption')}
                                           for p in posts]}
            out['stats']['fetched'] += 1
        time.sleep(1.0)
    if stopped:
        out['stopped'] = stopped

    ok_recent = 0
    for u, r in sorted(out['results'].items()):
        if not r.get('ok'):
            if not is_personal(r) or r.get('checkedOn') == today_s:
                out['errors'].append(f'@{u}: {r.get("error")}')
            continue
        if _days(today_s, r.get('checkedOn')) > FRESH_DAYS:
            continue
        ok_recent += 1
        c, n = analyze_posts(u, r['posts'], tg.get(u, []), allorg.get(u.lower(), []), today,
                       day_index, rejected_by_day)
        out['signals']['cancel'] += c
        out['signals']['unlisted'] += n
    out['stats']['readable'] = ok_recent

    caps = {p.get('permalink'): norm(p.get('caption'))
            for r in out['results'].values() if r.get('ok') for p in r.get('posts') or []}
    auto = apply_auto_cancels(out['signals']['cancel'], events, caps, today_s, load_reviewed())
    if auto:
        ev_path = os.path.join(REPO, 'events.json')
        with open(ev_path, encoding='utf-8') as f:
            _raw = f.read()
        _txt = json.dumps(events, ensure_ascii=False, indent=2)
        with open(ev_path, 'w', encoding='utf-8') as f:
            f.write(_txt + ('\n' if _raw.endswith('\n') else ''))
        print(f'主催の告知で中止にした回: {", ".join(auto)}')
    out['stats']['autoCancelled'] = len(auto)
    out['stats']['personal'] = sum(1 for r in out['results'].values() if is_personal(r))
    out['stats']['neverChecked'] = len(accounts - set(out['results']))

    # 同じ呼び出しで取れた原寸画像から、アイキャッチの候補を staging に置く
    try:
        import eyecatchlib
        out['stats']['eyecatchStaged'] = eyecatchlib.stage_candidates(events, fresh, today_s)
    except Exception as ex:  # noqa: BLE001  候補作りの失敗で見張りを止めない
        out['eyecatchError'] = f'{type(ex).__name__}: {ex}'[:200]

    _write(out)
    s = out['stats']
    print(f'見張り {s["accounts"]} 件 / 今回 {s["targets"]} 件中 {s["fetched"]} 件取得 / '
          f'読める {s["readable"]} / 個人 {s["personal"]} / 未取得 {s["neverChecked"]} / '
          f'中止の兆候 {len(out["signals"]["cancel"])} / '
          f'未掲載の日付 {len(out["signals"]["unlisted"])} / '
          f'アイキャッチ候補 +{s.get("eyecatchStaged", 0)}'
          + (f' / {stopped}' if stopped else ''))


def _write(out):
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


def self_test():
    ok = True

    def chk(label, got, want):
        nonlocal ok
        if got != want:
            ok = False
            print(f'NG {label}: {got!r} != {want!r}')

    today = datetime(2026, 9, 23)
    ev = {'slug': 'x-2026-10', 'name': '第3回 テストプランツ市', 'date': '2026-10-18',
          'dateEnd': '2026-10-18'}
    other = {'slug': 'y-2026-12', 'name': '冬のテスト市', 'date': '2026-12-06',
             'dateEnd': '2026-12-06'}
    # 名前の鍵は v・o・l を名前の途中から落とさない(2026-10-08)
    chk('鍵 Plant Freaks', name_key({'name': 'Plant Freaks in オリナス錦糸町 2026（10月）'}), 'plantf')
    chk('鍵 Vol.03 は落とす', name_key({'name': 'KITAKYUSHU BOTANICAL MARKET Vol.03'}), 'kitaky')
    chk('鍵 VOL.6 は落とす', name_key({'name': '金鯱祭 VOL.6'}), '金鯱祭')
    chk('鍵 Revolution は残す', name_key({'name': 'Revolution vol.3'}), 'revolu')
    chk('鍵 第3回', name_key(ev), 'テストプラン')
    chk('月日 9月26日', month_days('9月26日(土)開催'), {(9, 26)})
    chk('月日 10/18', month_days('10/18 10:00〜'), {(10, 18)})
    chk('月日 年は拾わない', month_days('2026年'), set())
    # 日付で指した中止は鳴る
    p = [{'timestamp': '2026-09-20T01:00:00+0000', 'permalink': 'u1',
          'caption': '10月18日のテストプランツ市は台風のため開催中止となりました'}]
    c, _ = analyze_posts('org', p, [ev, other], [ev, other], today)
    chk('日付で指した中止', [x['slug'] for x in c], ['x-2026-10'])
    # 年まで書いた先の日付は、募集の投稿・古い投稿・遠い日付でも候補になる(2026-12-31)
    dec = datetime(2026, 12, 31)
    chk('年つきの日付: 募集の投稿', stated_dates(
        '多肉植物の出店者さまを募集中です! 2027.3/20(土)-3/22(月・祝) 久屋大通庭園フラリエ ※会場は屋外', dec), ['2027-03-20'])
    chk('年つきの日付: 次の次の回', stated_dates(
        '植物の皆さまへ 第11回は名古屋へ帰ります 2027年11月6日ポートメッセなごやでお会いしましょう', dec), ['2027-11-06'])
    chk('年つきの日付: 締め切り・発送・休み', stated_dates(
        '植物の会場より 募集締切:2027年1月15日(金)まで 発送は2027年1月8日から順次 年末年始の休業 2027年1月4日 '
        '早割は2027年1月31日まで', dec), [])
    chk('年つきの日付: 植物の話でない投稿', stated_dates('古道具市の開催日 2027年3月6日 会場は公園', dec), [])
    p = [{'timestamp': '2026-11-14T01:00:00+0000', 'permalink': 'u9',
          'caption': '多肉のマルシェ 出店者募集 開催日 2027年3月20日(土) 会場 テスト庭園'}]
    _, u = analyze_posts('org', p, [], [], dec)
    chk('年つきの日付: 47日前の募集', [x['dates'] for x in u], [['2027-03-20']])
    own = {'slug': 'z-2027-03', 'name': '多肉のマルシェ', 'date': '2027-03-20', 'dateEnd': '2027-03-22'}
    _, u = analyze_posts('org', p, [own], [own], dec)
    chk('年つきの日付: 掲載済み', u, [])
    # 名前で指した中止は、ラテン文字の名前でも鳴る(鍵が v・o・l を落としていて鳴らなかった)
    ev_l = {'slug': 'pf-2026-10', 'name': 'Plant Freaks in オリナス錦糸町', 'date': '2026-10-18',
            'dateEnd': '2026-10-18'}
    p = [{'timestamp': '2026-09-20T01:00:00+0000', 'permalink': 'u1l',
          'caption': 'plant freaks in 錦糸町は都合により開催中止となりました'}]
    c, _ = analyze_posts('org', p, [ev_l], [ev_l], today)
    chk('名前で指した中止(ラテン文字)', [(x['slug'], x['by']) for x in c], [('pf-2026-10', 'name')])
    # 自動で中止にしてよいのは「開催中止」を日付で指した投稿だけ
    ev_a = dict(ev, addedDate='2026-09-01')
    sig = {'slug': 'x-2026-10', 'by': 'date', 'words': ['開催中止'], 'postedOn': '2026-09-20',
           'permalink': 'u1'}
    chk('自動中止: 開催中止を日付で', auto_cancel_ok(sig, ev_a, '10月18日は開催中止'), True)
    chk('自動中止: 名前だけ', auto_cancel_ok(dict(sig, by='name'), ev_a, '開催中止'), False)
    chk('自動中止: 一部企画の取り止め語', auto_cancel_ok(dict(sig, words=['中止のお知らせ']), ev_a,
                                              '10/18 くじ引き中止のお知らせ'), False)
    chk('自動中止: 延期を含む', auto_cancel_ok(sig, ev_a, '10/18は開催中止し11/1に延期します'), False)
    chk('自動中止: 掲載前の投稿', auto_cancel_ok(dict(sig, postedOn='2026-08-20'), ev_a, '開催中止'), False)
    chk('自動中止: 中止済み', auto_cancel_ok(sig, dict(ev_a, eventStatus='cancelled'), '開催中止'), False)
    # 中止の見張りは url だけがプロフィールの回も主催の回に数える(2026-10-24)
    ev_u = dict(ev, url='https://www.instagram.com/test_org/')
    chk('見張り: url がプロフィールの回', [e['slug'] for e in upcoming_by_org([ev_u], today).get('test_org', [])],
        ['x-2026-10'])
    chk('見張り: 投稿URLは主催に数えない', upcoming_by_org([dict(ev, url='https://www.instagram.com/p/AbC/')], today), {})
    chk('自動中止: 人が確認済み', auto_cancel_ok(sig, ev_a, '開催中止', {'x-2026-10': '2026-09-22'}), False)
    _evs = [dict(ev_a)]
    chk('自動中止: 反映', apply_auto_cancels([dict(sig)], _evs, {'u1': '10/18 開催中止'}, '2026-09-21'),
        ['x-2026-10'])
    chk('自動中止: 項目', (_evs[0]['eventStatus'], _evs[0]['cancelledOn'], _evs[0]['cancelNoticeUrl']),
        ('cancelled', '2026-09-20', 'u1'))
    # 雨天中止の条件文は鳴らない
    p = [{'timestamp': '2026-09-20T01:00:00+0000', 'permalink': 'u2',
          'caption': '10/18開催。雨天中止となる場合があります'}]
    c, _ = analyze_posts('org', p, [ev], [ev], today)
    chk('条件文は鳴らない', c, [])
    # 別の回を指した中止は、この回では鳴らない
    p = [{'timestamp': '2026-09-20T01:00:00+0000', 'permalink': 'u3',
          'caption': '11月3日のマルシェは中止となりました'}]
    c, _ = analyze_posts('org', p, [ev], [ev], today)
    chk('別の回の中止', c, [])
    # 荒天時の連絡手段を述べた注意書きは鳴らない(福岡グリーンパーティー第7回)
    p = [{'timestamp': '2026-09-20T01:00:00+0000', 'permalink': 'u2b',
          'caption': '10月18日。雨天でも開催致します。(荒天の場合はインスタグラムにて中止のお知らせを致します)'}]
    c, _ = analyze_posts('org', p, [ev], [ev], today)
    chk('荒天時の予告は鳴らない', c, [])
    chk('中止を知らせる日は数えない',
        month_days('開催日：2026年12月27日（日）雨天開催・荒天中止中止の場合は、前日(12月26日)にお知らせいたします。'), {(12, 27)})
    chk('締切日は日付に数えない', month_days('募集は9月30日で締め切ります。12/26開催'), {(12, 26)})
    chk('前置きの締切も日付に数えない', month_days('① 10月18日（日）\n☑️予約締切：10月13日まで'), {(10, 18)})
    chk('「締切は」の後の日付も数えない', month_days('募集締切は10月18日(日)!\n応募ご希望の方は'), set())
    chk('前日搬入・設営の日は数えない',
        month_days('11/7・8開催のBOTAJAMを支えてくれる仲間を募集します。11/6の前日搬入・設営、11/7・8の運営'),
        {(11, 7)})   # 「・8」は月の無い日なので元から読まない(既存の挙動)
    chk('設営日の見出しの後の日付も数えない', month_days('設営日：10月30日\n開催 10月31日(土)'), {(10, 31)})
    chk('開催日の後の設営以外の語は落とさない', month_days('10月31日(土)開催 11月1日(日)も開催'), {(10, 31), (11, 1)})
    # ボランティア募集の投稿に並ぶ、掲載済みの開催日の前日は候補にしない(2026-10-16 ときめきマルシェ)
    ev_g = {'slug': 'g-2026-11', 'name': '多肉と雑貨のときめきマルシェ（群馬県庁前）', 'date': '2026-11-29',
            'dateEnd': '2026-11-29'}
    _cap_v = ('❤︎ボランティアスタッフ大募集❤︎\n\n◆11/28(土)\n◆11/29(日)\n\nイベント会場を作る・整備する体験をしてみたい!\n'
              '↓協力依頼イベント詳細↓\n🌸群馬会場\n日程:2026.11.29(SUN)\n場所:群馬県庁県民広場\n時間:10:00~16:00\n#多肉')
    p = [{'timestamp': '2026-10-15T12:17:12+0000', 'permalink': 'uv', 'caption': _cap_v}]
    _, n = analyze_posts('org', p, [ev_g], [ev_g], datetime(2026, 10, 16))
    chk('ボランティア募集の前日は候補にしない', n, [])
    # 募集の投稿でも、掲載済みの日と隣り合わない日は候補のまま
    p = [{'timestamp': '2026-10-15T12:17:12+0000', 'permalink': 'uv2',
          'caption': _cap_v.replace('◆11/28(土)', '◆11/21(土)')}]
    _, n = analyze_posts('org', p, [ev_g], [ev_g], datetime(2026, 10, 16))
    chk('募集の投稿でも隣り合わない日は候補', [x['dates'] for x in n], [['2026-11-21']])
    # 募集の投稿でなければ、掲載済みの日の前日も候補のまま(2日開催の片日落ちを隠さない)
    p = [{'timestamp': '2026-10-15T12:17:12+0000', 'permalink': 'uv3',
          'caption': '【多肉マルシェ開催】日程 ◆11/28(土) ◆11/29(日) 会場 群馬県庁県民広場'}]
    _, n = analyze_posts('org', p, [ev_g], [ev_g], datetime(2026, 10, 16))
    chk('募集でなければ前日も候補', [x['dates'] for x in n], [['2026-11-28']])
    chk('チケットの販売開始日は数えない',
        month_days('ABENO HARUKAS 10/31(SAT)-11/1(SUN)\n🎫オンラインチケット販売開始\n10月17日(土)20:00〜'),
        {(10, 31), (11, 1)})
    chk('苗の販売開始の時刻は落とさない', month_days('販売開始\n10月18日(日)9:30〜'), {(10, 18)})
    chk('受付期間の日付は数えない',
        month_days(norm('11/21(土)〜23(月・祝)に開催される\n【ご予約について】\n▪️受付期間：11/15(日)まで\n▪️お渡し：11/21(土)〜23(月・祝)')),
        {(11, 21)})
    _cap_t = ('TICKETS！\n＼前売りチケット／\n\n11/15(日)21:00より\n前売りオンラインチケットを発売します！\n'
              '🎫優先入場券12/5(土)\u3000100枚限定\n販売期間\n11/15(日)21:00 〜 11/23(月•祝)24:00\n'
              '日時：2026年12月5日・6日\n入場料：¥500\n前売り券：11月15日販売')
    chk('チケットの販売日と販売期間は数えない', month_days(norm(_cap_t)), {(12, 5)})
    chk('前売りの販売の終わりは数えない',
        month_days(norm('📅 12/5(土) 17:00〜22:00 📅 12/6(日) 11:00〜16:00 ▼ 前売りチケットは11/23(月)24時まで')), {(12, 5), (12, 6)})
    chk('前売りの語の無い「まで」の会期は落とさない', month_days(norm('チケット不要 多肉の販売会 11/21〜11/23まで')), {(11, 21), (11, 23)})
    chk('チケットの無い投稿の販売期間は落とさない', month_days(norm('多肉の販売会\n販売期間：11/21〜11/23')), {(11, 21), (11, 23)})
    chk('「募集期間は只今より、◯月◯日まで」は数えない',
        month_days(norm('2027年3月21日にリベンジ開催決定\n先行募集は30店舗を予定しております。募集期間は只今より、12月20日まで✨')), {(3, 21)})
    chk('受付期間の後の行の開催日は落とさない', month_days(norm('受付期間：11/1〜11/15\n開催 11/21(土)')), {(11, 21)})
    chk('開催日の後のチケットの見出しで開催日を落とさない',
        month_days(norm('ABENO HARUKAS 10/31(SAT)-11/1(SUN)\n🎫オンラインチケット販売開始\n10月17日(土)20:00〜')), {(10, 31), (11, 1)})
    chk('休館日の見出しの後の日付は数えない',
        month_days('【日にち】2026/10/31（土）・11/1（日）\n【休館日】1月1日'), {(10, 31), (11, 1)})
    chk('「は定休日」の前の日付は数えない', month_days('10月14日(水)は定休日です。10月18日(日)開催'), {(10, 18)})
    chk('休業の語が別の行なら開催日は落とさない', month_days('11月3日(火)開催\n翌日は臨時休業'), {(11, 3)})
    # 別イベントへの出店告知は取りこぼし候補にしない
    p = [{'timestamp': '2026-09-21T01:00:00+0000', 'permalink': 'u4b',
          'caption': 'イベント出店のお知らせ 11/22 開催 会場はどこそこ'}]
    _, n = analyze_posts('org', p, [ev], [ev], today)
    chk('出店告知は候補にしない', n, [])
    # 掲載済みの日付は取りこぼし候補にしない。未掲載の先の日付は候補
    p = [{'timestamp': '2026-09-21T01:00:00+0000', 'permalink': 'u4',
          'caption': '【植物市 開催決定】日程 10/18と11/22 会場 市民ホール'}]
    _, n = analyze_posts('org', p, [ev], [ev], today)
    chk('未掲載の日付', [x['dates'] for x in n], [['2026-11-22']])
    # 掲載済みの回を含む上位の催しの会期は候補にしない(ミドリアン 2026-10-03)
    p = [{'timestamp': '2026-09-21T01:00:00+0000', 'permalink': 'u4c',
          'caption': '【植物市 開催決定】開催日時: 10月18日(日) 会場 市民ホール。'
                     '本イベントは10月16日(金)~ 19日(月)の期間開催されるデザイン週間の枠組で開催します'}]
    _, n = analyze_posts('org', p, [ev], [ev], today)
    chk('上位の会期は候補にしない', n, [])
    # 上位の会期の途中に読んでも同じ(2026-10-10 ミドリアン。会期 10/8〜11 の 10/10 に読んで 10/11 が出た)
    _cap_u = ('【植物市】開催日時: 10月18日(日) 会場 市民ホール。本イベントは'
              '10月16（金）〜10月19日（月）の期間中、各所で行われるデザイン週間の関連イベントです')
    for _td in (datetime(2026, 10, 1), datetime(2026, 10, 17), datetime(2026, 10, 18)):
        p = [{'timestamp': (_td - timedelta(days=1)).strftime('%Y-%m-%dT01:00:00+0000'),
              'permalink': 'u4u', 'caption': _cap_u}]
        _, n = analyze_posts('org', p, [ev], [ev], _td)
        chk(f'上位の会期の途中に読んでも候補にしない({_td:%m-%d})', n, [])
    chk('範囲 10/16~19', md_ranges('10月16日(金)~ 19日(月)'), [((10, 16), (10, 19))])
    chk('範囲 10/8〜10/11', md_ranges('10/8〜10/11'), [((10, 8), (10, 11))])
    # 掲載済みの回を含まない範囲は従来どおり候補
    p = [{'timestamp': '2026-09-21T01:00:00+0000', 'permalink': 'u4d',
          'caption': '【植物市 開催決定】日程 10/18 と 11月21日~22日 会場 市民ホール'}]
    _, n = analyze_posts('org', p, [ev], [ev], today)
    chk('別の会期は候補', [x['dates'] for x in n], [['2026-11-21']])
    # 古い投稿は取りこぼし候補にしない
    p = [{'timestamp': '2026-08-01T01:00:00+0000', 'permalink': 'u5',
          'caption': '【植物市 開催決定】日程 11/22 会場 市民ホール'}]
    _, n = analyze_posts('org', p, [ev], [ev], today)
    chk('古い投稿', n, [])

    # 別の主催で掲載済みの回の日付は、名前か会場か主催アカウントが出ていれば候補にしない
    di = {'2026-10-03': [{'slug': 'b', 'name': '秋のボタニカルマーケット', 'venue': '富士中央公園 芝生広場',
                          'organizerIg': 'bocchi_syokudou', 'date': '2026-10-03'}]}
    chk('主催アカウントで既知', known_elsewhere('来月10/3に開催 主催のぼっちさん @bocchi_syokudou', '2026-10-03', di, {}), True)
    chk('@の落ちたメンションでも既知', known_elsewhere('主催のぼっちさん bocchi_syokudou 10/3', '2026-10-03', di, {}), True)
    chk('無関係なら未知', known_elsewhere('10/3に別の催し', '2026-10-03', di, {}), False)
    di2 = {'2026-11-21': [{'slug': 'h', 'name': 'HAZE -various genres marche-（2026年11月）',
                           'venue': '歩崎公園', 'location': '歩崎公園（茨城県かすみがうら市坂4784番地地先）'},
                          {'slug': 't', 'name': '第17回 多肉だョ！全員集合 in 津山',
                           'location': 'グリーンヒルズ津山リージョンセンター（岡山県津山市大田920）'}],
           '2026-11-28': [{'slug': 's', 'name': '植祭 植物で暮らしを楽しくする（2026年11月）',
                           'location': 'つま恋リゾート 彩の郷（静岡県掛川市満水2000）'},
                          {'slug': 'g', 'name': '多肉 マルシェ', 'location': '市民ホール（大阪府大阪市北区1）'}]}
    chk('名前の先頭の語で既知', known_elsewhere('【今後のスケジュール】 ･11/21.22 HAZE(茨城)', '2026-11-21', di2, {}), True)
    chk('2字の名前でも既知', known_elsewhere('･11/28 植祭(静岡 つま恋)', '2026-11-28', di2, {}), True)
    _di3 = {'2026-12-19': [{'slug': 'hf', 'name': '第9回 花友フェスタ', 'aliases': ['花友'], 'location': 'インテックス大阪'}]}
    chk('略称の aliases で既知', known_elsewhere('【今後のスケジュール】 ･12/19 花友(大阪)', '2026-12-19', _di3, {}), True)
    chk('開催地の市で既知', known_elsewhere('第4弾 11/21 岡山県津山市', '2026-11-21', di2, {}), True)
    chk('一般名の先頭語では当てない', known_elsewhere('多肉の即売会 11/28', '2026-11-28', di2, {}), False)
    chk('日付から離れた語では当てない', known_elsewhere('11/21 新作入荷。' + 'あ' * 40 + ' 先月は HAZE に出店', '2026-11-21', di2, {}), False)
    _rj = {'2026-12-04': [{'name': 'HAMACHO MIDORI MARKET', 'reason': '主催の告知 Df9SGPjGY97 も同じ回'}]}
    chk('見送りが挙げた投稿は会期の外の日付も既知', known_elsewhere('スタンプラリーは12/4〜12/31', '2026-12-31', {}, _rj, code='Df9SGPjGY97'), True)
    chk('見送りが挙げていない投稿は会期の外で当てない', known_elsewhere('12/31 年越し市', '2026-12-31', {}, _rj, code='Dxxxxxxxxxx'), False)
    chk('大都市の市名では当てない', known_elsewhere('11/28 大阪市で開催', '2026-11-28', di2, {}), False)
    _rj = {'2027-01-17': [{'name': '和歌山サボテンクラブ 新年会・総会', 'reason': '主催 (DfOzDMFBQbI) の新年会'}]}
    chk('見送りが同じ投稿を挙げていれば既知', known_elsewhere('新年会・総会は1/17(日)', '2027-01-17', {}, _rj, 'DfOzDMFBQbI'), True)
    chk('別の投稿なら名前で見る', known_elsewhere('新年会・総会は1/17(日)', '2027-01-17', {}, _rj, 'Xxxxxxxxxxx'), False)
    chk('見送り済みは既知', known_elsewhere('花と緑のフラワーオークション 9/27', '2026-09-27', {},
                                     {'2026-09-27': [{'name': '花と緑のフラワーオークション (2026-09-27・福岡)'}]}), True)
    _, ri = day_indexes([], [{'name': 'じゃんけん大会 (2026-10-03〜04 さくら植物園・千葉県)', 'eventDate': '2026-10-03'}])
    chk('見送りは会期の2日目も既知', known_elsewhere('じゃんけん大会開催します 10月4日', '2026-10-04', {}, ri), True)
    _, ri = day_indexes([], [{'name': '群馬第4交換会 2026年9月場所 (2026-09-27 JA前橋市荒砥支所 倉庫前・群馬県前橋市)',
                              'aliases': ['群馬第4交換会'], 'eventDate': '2026-09-27', 'seriesWide': True}])
    chk('seriesWide の見送りは別の月の回も既知', known_elsewhere('【開催告知】群馬第4交換会 11月場所 11/22', '2026-11-22', {}, ri), True)
    chk('seriesWide でも名前が無ければ未知', known_elsewhere('植物市 11/22', '2026-11-22', {}, ri), False)
    chk('月またぎの会期', sitelib.rejected_days({'name': 'X (2026-09-29〜10-01 会場)', 'eventDate': '2026-09-29'}),
        ['2026-09-29', '2026-09-30', '2026-10-01'])
    chk('eventDate と name が食い違えば eventDate だけ',
        sitelib.rejected_days({'name': 'X (2026-09-22〜29 会場)', 'eventDate': '2026-09-24'}), ['2026-09-24'])
    # 周期: 開催予定の主催は毎日、他は2日、読めない相手は7日
    prev = {'up': {'ok': True, 'checkedOn': '2026-09-22'},
            'other1': {'ok': True, 'checkedOn': '2026-09-22'},
            'other2': {'ok': True, 'checkedOn': '2026-09-21'},
            'priv': {'ok': False, 'error': 'ユーザーネームがprivのユーザーが見つかりません',
                     'checkedOn': '2026-09-20'},
            'gone': {'ok': True, 'checkedOn': '2026-09-01'}}
    names, accts = plan_fetch({'up': [ev]}, ['other1', 'other2', 'priv', 'new'], prev, '2026-09-23', 50)
    chk('今回取る主催', names, ['up', 'new', 'other2'])
    chk('見張り対象から外れた主催は持たない', 'gone' in accts, False)
    names, _ = plan_fetch({'up': [ev]}, ['other1', 'new'], prev, '2026-09-23', 1)
    chk('上限では開催予定の主催が先', names, ['up'])

    # アイキャッチ候補の投稿選び
    import eyecatchlib as ec
    e2 = {'slug': 's', 'name': '第3回 テストプランツ市', 'date': '2026-10-18'}
    posts = [{'permalink': 'https://www.instagram.com/p/A1/', 'timestamp': '2026-09-20',
              'caption': '出店者募集 テストプランツ市 10/18', 'image': 'x'},
             {'permalink': 'https://www.instagram.com/p/B2/', 'timestamp': '2026-09-19',
              'caption': '今日の植物', 'image': 'x'},
             {'permalink': 'https://www.instagram.com/p/C3/', 'timestamp': '2026-09-18',
              'caption': 'テストプランツ市 10月18日 開催', 'image': 'x'}]
    got, why = ec.pick_post(e2, posts)
    chk('募集投稿を避けて告知を採る', (got or {}).get('permalink'), 'https://www.instagram.com/p/C3/')
    got, _ = ec.pick_post(e2, posts, ['https://www.instagram.com/p/C3/'])
    chk('不採用にした投稿は出さない', got, None)
    got, why = ec.pick_post(dict(e2, url='https://www.instagram.com/p/B2/'), posts)
    chk('出典の投稿があればそれ', ((got or {}).get('permalink'), (why or {}).get('by')),
        ('https://www.instagram.com/p/B2/', 'sourcePost'))
    got, _ = ec.pick_post(dict(e2, date='2026-09-01'), posts)
    chk('会期後の投稿は採らない', got, None)
    # どの回の告知でもない投稿(notFlyer)は、別の回で捨てたものでも出さない(2026-10-12)。
    # 別回の告知として捨てた投稿(印なし)は、その回では出す
    c3 = 'https://www.instagram.com/p/C3/'
    rej = {'other-slug': [{'post': c3, 'reason': '苗の写真', 'notFlyer': True}]}
    got, _ = ec.pick_post(e2, posts, ec.rejected_posts_for(rej, 's'))
    chk('notFlyer は全部の回で外す', got, None)
    rej = {'other-slug': [{'post': c3, 'reason': '別回の告知'}]}
    got, _ = ec.pick_post(e2, posts, ec.rejected_posts_for(rej, 's'))
    chk('印の無い不採用はその回だけ', (got or {}).get('permalink'), c3)
    evs = [{'slug': 'a', 'organizerIg': '@Shop'}, {'slug': 'b', 'organizerIg': 'shop'},
           {'slug': 'c', 'organizerIg': 'other'}]
    rej = {'a': [{'post': f'https://www.instagram.com/p/N{i}/', 'notFlyer': True, 'on': '2026-12-01'}
                 for i in range(2)],
           'b': [{'post': 'https://www.instagram.com/p/N9/', 'notFlyer': True, 'on': '2026-12-02'}],
           'c': [{'post': f'https://www.instagram.com/p/M{i}/', 'notFlyer': True, 'on': '2026-10-01'}
                 for i in range(5)]}
    chk('告知でない投稿が続く主催(古い記録は数えない)', ec.noisy_accounts(rej, evs, '2026-12-07'), {'shop'})
    print('self-test', 'OK' if ok else 'NG')
    return ok


if __name__ == '__main__':
    main()
