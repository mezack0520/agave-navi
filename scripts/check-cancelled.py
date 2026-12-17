#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""開催予定の回について、主催者の出典に中止・延期の兆候が出ていないか毎日見る。

coverage-sweep.py の逆。あちらは「他所にあってこちらに無い回」を探し、
こちらは「こちらにあって、もう開催されない回」を探す。

## なぜ要るか

2026-09-08まで、掲載は追加の一方通行だった。Collect Plants Vol.3 は
2026-07-28 の令和8年熊本地震を受けて 08-12 に中止が告知されていたが、
当サイトは 09-08 まで27日間「開催予定」として載せ続けた。気づいたのは
主催者からフォームで削除依頼が来たからで、こちらからは何も見ていなかった。

## 2つの信号を使う

1. **文言**: ページの本文・title・og・画像のalt・画像のファイル名から
   「中止」「延期」等を探す。安いが、取りこぼす。
2. **変化**: 本文と画像URLの集合のハッシュを前回と比べる。開催が近い回の
   公式ページが動いたら、それだけで人が見る理由になる。

3. **日付**: 頁が散文で日付を名乗っているのに、そこに**この回の開催日が
   一度も出てこない**なら、その出典はこの回を裏付けていない。同じシリーズの
   前回の記事を出典にしている型と、名前が同じだけの無関係な頁を掴んでいる型を
   拾う(2026-09-08 に2件検出。Wi-Wi BOTANICAL Vol.2 は6月開催回のニュース記事、
   ONE LOVE 佐野は同名のアイドルグループのライブ日程頁だった)。
   `url` は「在るか」しか見られていないので、中身が別の回でも薄頁判定を外れ、
   詳細頁は「裏取り済み」の顔で出る。判定は audit.source_page_wrong_edition。

**2 が要るのは、日本の主催者が告知を画像で出すから。** collect-plants.com は
トップのメインビジュアルに「開催中止のお知らせ」と大書していたが、
HTMLの文字列には一言も無く、1 では絶対に見つからない。
画像の中の文字はOCRなしには読めないので、ここは「変わった」ことだけを見て
人に回す。ノイズは出る。出ないようにすると今回の型を落とす。

## 使い方

    python3 scripts/check-cancelled.py            # 巡回して cancel-watch.json を更新
    python3 scripts/check-cancelled.py --self-test  # 判定だけ検証(通信なし)
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)
import sitelib                                            # noqa: E402
from sitelib import (today_jst, is_cancelled, event_span,   # noqa: E402
                     find_month_days, event_month_days)

WATCH_JSON = os.path.join(REPO, 'cancel-watch.json')
UA = sitelib.BROWSER_UA

# 開催まで何日先まで見るか。過ぎた回と遠い回は毎日取りに行っても意味が薄い
HORIZON_DAYS = 60

# 中止・延期を示す語。「順延」は雨天順延の告知でも出るので単独では弱いが、
# 人が見る材料としては拾ってよい
CANCEL_WORDS = (
    '開催中止', '中止のお知らせ', '中止となりました', '中止いたします',
    '中止させていただ', '開催を中止', '中止が決定',
    '延期のお知らせ', '延期となりました', '延期させていただ', '開催を延期',
    '開催見合わせ', '見合わせとなりました', '開催を見送',
)
# 「中止」単独は「雨天中止」「中止の場合は」など条件付きの文でも出る。
# 単独語は弱い信号として別に数える
WEAK_WORDS = ('中止', '延期', '見合わせ', 'キャンセル')

# 出典がSNSのものは本文が取れないので巡回しない(ログインが要る)
SKIP_DOMAINS = ('instagram.com', 'twitter.com', 'x.com', 'facebook.com',
                'tiktok.com', 'peatix.com')


def norm(s):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', s or '')).strip()


def strip_html(html):
    """本文のテキスト。script/style/noscript は落とす"""
    h = re.sub(r'(?is)<(script|style|noscript)\b.*?</\1>', ' ', html or '')
    h = re.sub(r'(?s)<!--.*?-->', ' ', h)
    h = re.sub(r'<[^>]+>', ' ', h)
    return norm(h)


# 画像URLの末尾のキャッシュ避け(?1795648812 や ?ver=1.2)。取得のたびに値が変わり、
# 画像は同じでも署名が動く(hanatomofesta.com)。差し替えはパスの変化で拾う。
_CACHEBUST = re.compile(r'\?(?:\d+|v(?:er)?=[\w.-]+)$', re.I)
# 画像の署名の作り方の版。変えた初回は画像を比べない(全頁が「画像が変わった」で鳴るため)。
IMG_RULE = 1


def image_src(url):
    return _CACHEBUST.sub('', norm(url))


def image_tokens(html):
    """画像のURLとalt。告知が画像のとき、ファイル名やaltに手がかりが残る"""
    out = []
    for m in re.finditer(r'(?is)<img\b[^>]*>', html or ''):
        tag = m.group(0)
        src = (re.search(r'(?i)\bsrc\s*=\s*["\']([^"\']+)', tag) or [None, ''])[1]
        alt = (re.search(r'(?i)\balt\s*=\s*["\']([^"\']*)', tag) or [None, ''])[1]
        if src:
            out.append(image_src(src))
        if alt:
            out.append(norm(alt))
    for m in re.finditer(r'(?i)<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', html or ''):
        out.append(image_src(m.group(1)))
    return out


def meta_texts(html):
    out = []
    t = re.search(r'(?is)<title[^>]*>(.*?)</title>', html or '')
    if t:
        out.append(norm(re.sub(r'<[^>]+>', ' ', t.group(1))))
    for prop in ('og:title', 'og:description', 'description'):
        for m in re.finditer(
                r'(?i)<meta[^>]+(?:property|name)=["\']' + re.escape(prop)
                + r'["\'][^>]+content=["\']([^"\']*)', html or ''):
            out.append(norm(m.group(1)))
    return out


# 天候の条件を述べているだけの言い回し。**告知ではない。**
# 「※雨天時は中止となる場合があります」で毎日鳴っていた
# (GreenSnap Marche 横浜。中止したのはイベントではなく、
#  雨のときのマスコットのグリーティング。2026-09-09 確認)。
#
# 「場合」「際」「とき」が付く条件文と、雨天中止・荒天中止の熟語だけを
# 落とす。「悪天候のため中止しました」は残す。過去形で言い切っている
# ものは本物の告知なので、消してはいけない。
CONDITIONAL_CANCEL = (
    r'[雨荒悪][天候][時中]?[はの]?(?:場合|際|とき)?[はに]?(?:中止|順延|延期)',
    r'(?:中止|順延|延期)(?:と)?(?:なる|する|の)?(?:場合|際|とき)',
    r'雨天中止',
    r'荒天中止',
    # 「荒天の場合はインスタグラムにて中止のお知らせを致します」。条件と語の間に
    # 手段や経路が挟まる形。福岡グリーンパーティー第7回の注意事項が
    # organizer_cancel_signal(urgent) で鳴った(2026-09-23、ig-organizer-watch の初回)
    r'(?:雨天|荒天|悪天候|台風)(?:の)?(?:場合|際|時|とき)[^。\n]{0,30}?(?:中止|延期|順延)(?:の(?:お知らせ|ご連絡|告知))?',
    # これから知らせるという予告。まだ中止していない
    r'(?:中止|延期)(?:の)?(?:お知らせ|ご連絡|告知)を(?:致|いた)?します',
    # 「掲載イベントは状況により変更・中止されることもございます」。施設の月間チラシ・
    # 広報誌の定型の断り書き。可能性を述べているだけで告知ではない
    # (みずの森の月間チラシ PDF、2026-10-04)
    r'(?:変更|延期|中止)[・、]?(?:変更|延期|中止)?(?:される|となる|になる|する)(?:こと|場合)(?:も|が)(?:ございます|あります|あり得ます|ありえます)',
)


# 中止しているのがイベントではなく**出展者1組**である言い回し。
# 「9月19日(土)、20日(日)に出展予定のkuwa.botanicalさんは都合により
#  出展中止となりました。予めご了承ください。」(しまね花の郷『俺の！
#  プランツ・コレクション！！』2026-09-14 確認)。
# これは条件文ではなく言い切りなので CONDITIONAL_CANCEL では落ちず、
# CANCEL_WORDS の「中止となりました」に当たって urgent で鳴っていた。
# 会場が出展者の入れ替わりを本文に書き続ける頁では毎日鳴る。
#
# **主語が出展・出店・出品・参加であるときだけ落とす。**
# 「開催中止」「イベント中止」は主語が違うので残る。
VENDOR_CANCEL = (
    r'(?:出展|出店|出品|参加)(?:を)?(?:中止|取り止め|取りやめ|辞退)'
    r'(?:と)?(?:なりました|なります|いたします|します|させていただ\w*)?',
)


# 中止しているのがイベント本体ではなく**同じ主催の別の催し**である言い回し。
# 京都カクタスクラブの頁(第51回 日本シャボテン大会の出典)は過去の年間予定を
# 載せ続けていて、「( 1月、2月、5月の例会は開催が中止となりました )」(2021年)
# が CANCEL_WORDS に当たる。主語が例会・講習会・福引など本体以外の企画のときだけ落とす。
SUBPROGRAM_CANCEL = (
    r'(?:例会|講習会|教室|ワークショップ|体験会|福引き?|抽選会?|ガチャ)(?:は|が|を|の)?(?:開催(?:が|を)?)?'
    r'(?:中止|延期|見送)(?:と)?(?:なりました|なります|いたします|します|させていただ\w*)?',
    # 近くで開かれる別の催し(会場の隣の蚤の市など)。「多肉蚤の市」のような植物の催しの名前は残す
    r'(?<!多肉)(?<!植物)(?<!ボタニカル)(?<!グリーン)蚤の市(?:は|が)?(?:開催(?:が|を)?)?'
    r'(?:中止|延期|見送)(?:と)?(?:なりました|なります|いたします|します|させていただ\w*)?',
)


# キャンセルしているのがイベントではなく**通販の注文**である言い回し。
# FIGURE HANARE の入店抽選は 0円の商品を注文させて応募を受け付ける仕組みで、
# 頁に「ご注文は自動的にキャンセルされます」「キャンセル完了までにお時間」が並ぶ。
# 弱い語「キャンセル」に当たり、SPICY GEM feat. KAKUSEN-EN の回が
# 「弱い語(キャンセル)＋ページが変わった」で鳴った(2026-10-01 確認。会期は変わっていない)。
# 主語が注文のもの、手続きの名詞(完了・料・待ちなど)が続くものだけ落とす。
# 「イベントはキャンセルとなりました」は残る。
ORDER_CANCEL = (
    r'(?:ご)?注文(?:は|が|を|の)?(?:自動(?:的)?(?:に|で)?)?[「『]?キャンセル',
    r'キャンセル(?:完了|処理|料|待ち|規定|ポリシー|について)',
    # 否定形は中止の告知にならない(「※キャンセルされていない場合は」)
    r'キャンセルされ(?:てい)?ない',
)


# 止まっているのがイベントではなく**施設の利用**である言い回し。
# 須磨離宮公園の頁は全頁の共通欄に施設の状況を出していて、
# 「駐車場 空いています … 子供の森 利用中止」が弱い語「中止」に当たり、
# サボテン・多肉植物展示会(10/16-18)が「弱い語(中止)＋ページが変わった」で
# 鳴った(2026-10-05 確認。告知本文は会期も内容も変わっていない)。
# 催しの中止は「開催中止」「中止となりました」と書く。「利用」「使用」が
# 主語の側に付く中止は、施設・設備の話なので落とす。
FACILITY_CANCEL = (
    r'(?:利用|使用|ご利用)(?:を)?(?:中止|休止|停止)(?:中)?',
)


# 過去の回の中止告知が頁に残る型(2026-11-03)。
# isij.net/event は「東京例会 中止のお知らせ ［日時］2024年8月25日」を過去の回の欄に
# 残したままで、2026-12-20 の回が毎巡回「中止のお知らせ」で鳴っていた(10-28 に目視で
# 「2024年の回の文言」と確認済みでも、記録は「その巡回ぶん」しか黙らせず翌日また鳴った)。
# 告知の見出しの直後に出る日付が今年より前の年なら、過去の回の話なので落とす。
PAST_NOTICE = re.compile(
    r'(?:中止|延期|開催見合わせ)(?:の)?お知らせ[\s\S]{0,40}?(20\d\d)\s*年')


def drop_past_notice(text, year=None):
    y = year or int(str(today_jst())[:4])
    return PAST_NOTICE.sub(
        lambda m: ' ' if int(m.group(1)) < y else m.group(0), text)


def _self_test_past_notice():
    """過去年の告知を落とし、今年の告知は落とさない。失敗は文のリストで返す"""
    bad = []
    old = '東京例会 中止のお知らせ ［ 日 時 ］ 2024 年8月25日（日）急な中止となり'
    if '中止のお知らせ' in drop_past_notice(old, 2026):
        bad.append('2024年の中止のお知らせを落とせていない')
    now = '東京例会 中止のお知らせ ［日時］2026年12月20日（日）'
    if '中止のお知らせ' not in drop_past_notice(now, 2026):
        bad.append('2026年の中止のお知らせまで落としている')
    return bad


def drop_conditional(text):
    """イベントの中止を指していない言い回しを落とす。判定に使う前に通す。

    落とすのは5種類。(1) 天候の条件文 (2) 主語が出展者1組の取り止め
    (3) 主語が例会・講習会など同じ主催の別の催し (4) 通販の注文のキャンセル
    (5) 施設・設備の利用の中止。
    どちらも「イベントが中止になったか」とは別のことを言っている。
    """
    out = drop_past_notice(text)
    for pat in (CONDITIONAL_CANCEL + VENDOR_CANCEL + SUBPROGRAM_CANCEL
                + ORDER_CANCEL + FACILITY_CANCEL):
        out = re.sub(pat, ' ', out)
    return out


def find_words(texts):
    """強い語と弱い語をそれぞれ拾う。条件文は数えない"""
    blob = drop_conditional(' '.join(texts))
    strong = sorted({w for w in CANCEL_WORDS if w in blob})
    weak = sorted({w for w in WEAK_WORDS if w in blob})
    return strong, weak


def drop_today(text, today=None):
    """今日の日付を落とす。

    「本日の開園時間 2026.09.09 9:30〜17:00」のような表示を持つ頁があり、
    本文が毎日変わる。**未来のイベントが中止かどうかと、頁に今日の日付が
    出ていることは何の関係もない**(しまね花の郷で2件が毎日鳴っていた。
    2026-09-09 確認)。署名を作る前にこれだけ落とす。
    イベントの日付は落とさない。日程変更は拾いたい信号なので。
    """
    d = today or today_jst()
    if isinstance(d, str):
        # sitelib.today_jst() は文字列を返す。date に揃える
        d = date.fromisoformat(d[:10])
    pats = [
        f'{d.year}.{d.month:02d}.{d.day:02d}', f'{d.year}.{d.month}.{d.day}',
        f'{d.year}/{d.month:02d}/{d.day:02d}', f'{d.year}/{d.month}/{d.day}',
        f'{d.year}-{d.month:02d}-{d.day:02d}',
        f'{d.year}年{d.month}月{d.day}日',
    ]
    out = text
    for x in pats:
        out = out.replace(x, ' ')
    return out


# 施設の「今の状況」欄の語(2026-10-06)。
# 公園・植物園の頁は全頁共通の欄に「駐車場 空いています」「子供の森 利用可能」の
# ような現在の状態を出し、日によって「利用中止」「満車」に入れ替わる。
# 神戸市立須磨離宮公園の告知頁は 10-05 に「子供の森 利用中止」、10-06 に
# 「利用可能」で、記事は1字も変わらないまま本文が 1403→1423字(+20字)になり
# 2日続けて「公式ページが変わった」で鳴った。頁に <article> が無いので
# main_entry では絞れない。**未来の回が中止かどうかと、今日の駐車場の空き具合は
# 何の関係もない。**署名からだけ落とす。中止の語は analyze が頁全体から拾うので、
# ここで落としても「◯◯展 中止」は鳴る。
LIVE_STATUS = re.compile(
    r'空いています|やや混雑|大変混雑|混雑(?:しています|しております|中)'
    r'|満車(?:です)?|空車|利用(?:可能|不可)'
    r'|(?:利用|使用|ご利用)(?:を)?(?:中止|休止|停止)(?:中)?'
    r'|営業中|開園中|閉園中|休園中|本日休園日?|本日休館日?')

# 署名の作り方の版。変えたら上げる。前回の記録がこの版でなければ、
# 前回と同じ作り方(live_status=False)で今回の頁を署名し直して比べる。
# 作り方を変えた初回に、全頁が「本文が変わった」で鳴らないため。
SIG_RULE = 2


def drop_live_status(text):
    return re.sub(r'\s+', ' ', LIVE_STATUS.sub(' ', text)).strip()


def og_images(html):
    return [image_src(m.group(1)) for m in re.finditer(
        r'(?i)<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
        html or '')]


def main_entry(html, event=None):
    """頁の主たる記事。署名をこの範囲に絞ってよいときだけ HTML 片を返す。

    WordPress の単独記事頁は、本文の `<article>` の外に「新着のお知らせ」の
    抜粋とサムネイルを並べる。新しいお知らせが1本出るたびに本文と画像が
    **同時に**変わるので、本文だけ・画像だけの変化を数えない規則
    (textOnlyChanges / imageOnlyChanges)にも掛からず、毎回
    「公式ページが変わった(本文・画像)」で鳴る。ROOTS MARKET の頁
    (sunsetbeachpark.jp)は 09-24 から 10-05 までに5回鳴り、5回とも
    告知本文は1字も変わっていなかった(2026-10-05)。

    絞るのは次の2つを両方満たすときだけ。
    - `<article>` が頁にちょうど1つ(一覧頁は記事が並ぶので絞らない)
    - その中にこの回の開催日が出ている(記事が別物なら絞ると見えなくなる)
    実測(2026-10-05 の巡回対象25件): 当たるのは3件(ROOTS MARKET と
    GreenSnap Marche 2件)。`<article>` が1つでも開催日が無い3件
    (weekend.osaka・咲くやこの花館・FIGURE HANARE)は絞らない。

    中止の語は従来どおり頁全体から拾う(analyze)。新着欄に
    「◯◯中止のお知らせ」が出れば強い語で鳴る。絞るのは署名だけ。

    (2026-10-11) `<article>` が2つ以上でも、**この回の開始日を含む `<article>` が
    ちょうど1つ**ならその記事に絞る。伊豆シャボテン動物公園のプレスリリース頁
    (shaboten.co.jp/press/7561/)は本文の記事の下に関連記事3本を `<article>` で並べ、
    新しいお知らせが出るたびに本文が +40字動いて「公式ページが変わった」で鳴った
    (第13回 おもしろサボテン品評会。会期 10/10〜11/23 の2日目)。会期の範囲で選ぶと、
    関連記事の日付(10/19 オープン・11/6 スタート)が45日の会期に入って絞れないので、
    開始日で選ぶ。開始日を含む記事が2つ以上(同じ日に始まる回が並ぶ一覧)なら絞らない。
    """
    if event is None:
        return None
    span = event_month_days(event)
    if not span:
        return None
    frags = []
    for m0 in re.finditer(r'(?i)<article\b', html or ''):
        m = re.search(r'(?i)</article\s*>', html[m0.start():])
        if m:
            frags.append(html[m0.start():m0.start() + m.end()])
    if len(frags) == 1:
        _named, found = page_dates(frags[0])
        return frags[0] if (span & found) else None
    if not frags:
        return entry_container(html, span) or repeated_block(html, event)
    # 記事が複数(本文 + 関連記事)の頁は、この回の開始日を含む記事がちょうど1つのときだけ
    # その記事に絞る。会期の範囲で選ぶと、会期の長い回では関連記事の日付が範囲に入る
    try:
        sd = date.fromisoformat(event_span(event)[0])
    except ValueError:
        return None
    hits = [f for f in frags if (sd.month, sd.day) in page_dates(f)[1]]
    return hits[0] if len(hits) == 1 else None


# 本文の入れ物の class / id。`<article>` を使わない頁(手書きの HTML や古い CMS)の本文を探す。
# 2026-10-16。久屋大通庭園フラリエの告知頁(flarie.jp/news/succulents-xmas.html・多肉X'mas)は
# `<article>` が無く、本文 `<div class="news_box">` の横に「Recent Topics」欄を出す。新しいお知らせが
# 1本載るたびに本文が動き、10-13 と 10-16 に「公式ページが変わった」で鳴った(記事は1字も変わっていない)。
# 会期 12/5 まで、お知らせが出るたびに鳴り続ける形(10-05 の ROOTS MARKET・10-11 の伊豆シャボテンと同じ型)。
ENTRY_CONTAINER = re.compile(
    r'(?i)<(div|section|main)\b[^>]*\b(?:class|id)\s*=\s*["\'][^"\']*?'
    r'(?<![\w-])(entry-content|entry_content|entry-body|entry_body|post-content|post_content|'
    r'post-body|post_body|single-content|article-body|article_body|news_box|news-box|'
    r'news-body|news_body|news-detail|news_detail|blog-body|blog_body)(?![\w-])[^"\']*["\'][^>]*>')


def element_fragment(html, start, tag):
    """html[start:] の `<tag ...>` から対応する閉じタグまで。同名タグの入れ子を数える。"""
    depth = 0
    for m in re.finditer(r'(?i)<(/?)%s\b[^>]*>' % re.escape(tag), html[start:]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return html[start:start + m.end()]
    return None


def entry_container(html, span):
    """`<article>` の無い頁で、本文の入れ物がこの回の開催日を含むならそれを返す。

    絞るのは、開催日を含む入れ物がちょうど1つのときだけ(入れ子は内側を採る)。
    一覧の頁は同じ入れ物が並ぶので2つ以上になり、絞らない。
    中止の語は従来どおり頁全体から拾う(analyze)。絞るのは署名だけ。
    """
    if not span:
        return None
    hits = []
    for m in ENTRY_CONTAINER.finditer(html or ''):
        f = element_fragment(html, m.start(), m.group(1))
        if f and span & page_dates(f)[1]:
            hits.append(f)
    inner = [f for f in hits if not any(g is not f and g in f for g in hits)]
    return inner[0] if len(inner) == 1 else None


# 催しを同じ class の入れ物で縦に並べる一覧頁(施設の「展示会情報」など)。
# 前の催しが終わって消え、次の催しが足されるたびに頁全体の本文と画像が動く。
# 井頭公園グリーンサロンの展示会情報(<div class="kouza">)で14日に3回空振りした。
REPEATED_OPEN = re.compile(
    r'(?i)<(div|li|section|tr)\b[^>]*\bclass\s*=\s*["\']([^"\']+)["\'][^>]*>')


def repeated_block(html, event):
    """同じ tag と class の入れ物が2つ以上並び、この回の開始日を含むものがちょうど1つならそれを返す。

    入れ子(kouza > kouza-inner)は内側を採る。開始日を含む入れ物が2つ以上なら絞らない。
    """
    try:
        sd = date.fromisoformat(event_span(event)[0])
    except (ValueError, TypeError, IndexError):
        return None
    groups = {}
    for m in REPEATED_OPEN.finditer(html or ''):
        groups.setdefault((m.group(1).lower(), m.group(2).strip()), []).append(m)
    hits = []
    for (tag, _cls), ms in groups.items():
        if len(ms) < 2:
            continue
        frs = [element_fragment(html, m.start(), tag) for m in ms]
        frs = [f for f in frs if f]
        hit = [f for f in frs if (sd.month, sd.day) in page_dates(f)[1]]
        if len(hit) > 1:
            return None
        hits += hit
    inner = [f for f in hits if not any(g is not f and g in f for g in hits)]
    return inner[0] if len(inner) == 1 else None


def page_signature(html, today=None, scope=None, live_status=True):
    """本文と画像の集合から署名を作る。

    画像の中の文字は読めないので、URLの集合が変わったことをもって
    「差し替わった」と見る。メインビジュアルが告知画像に変わる型を拾うため。
    `scope` (main_entry の返り値)があれば本文と画像はその範囲だけを見る。
    og:image は頁の `<head>` にあり記事の外なので、頁全体から足す
    (告知画像を「中止」の絵に差し替えた回は og:image で拾う)。
    """
    src = scope if scope else html
    body = drop_today(strip_html(src), today)
    if live_status:
        body = drop_live_status(body)
    imgs = image_tokens(src)
    if scope:
        imgs = imgs + og_images(html)
    imgs = sorted(set(imgs))
    return {
        'text': hashlib.sha256(body.encode('utf-8')).hexdigest()[:16],
        'images': hashlib.sha256('\n'.join(imgs).encode('utf-8')).hexdigest()[:16],
        'textLen': len(body),
        'imageCount': len(imgs),
    }


# 頁が名乗っている日付の規則は sitelib.page_dates が単一情報源
# (2026-09-10)。ここにしか無かったので、url を**書く側**の
# enrich_events.py は同じ判定を持たず、別の回の記事を掴んだ2件を
# 本番に出した。見張る側と書く側で同じ関数を呼ぶ。
page_dates = sitelib.page_dates


# 更新日・投稿日として名乗られた日付。**単一情報源は sitelib**
# (2026-09-13 に移管)。ここが持っていた間、書く側の
# check_date_updates.py は同じ判定を持たず、頁の更新日を開始日として
# 書き戻していた。見張る側と書く側で同じ関数を呼ぶ。
meta_dates = sitelib.meta_dates


def analyze(html, event=None):
    texts = [strip_html(html)] + meta_texts(html) + image_tokens(html)
    strong, weak = find_words(texts)
    scope = main_entry(html, event)
    sig = page_signature(html, scope=scope)
    named, found = page_dates(html)
    out = {'strong': strong, 'weak': weak, 'signature': sig,
           'datesNamed': named, 'sigScope': 'article' if scope else 'page'}
    if event is not None:
        span = event_month_days(event)
        out['eventDateSeen'] = bool(span & found) if span else None
        # 会期の開始日が、頁の**更新日・投稿日**と同じでないか。
        # audit の event_start_is_page_meta が読む(2026-09-12)。
        # 道の駅仁保の郷の回は、告知が開催日を「9月19日（土）」1つしか
        # 書いていないのに events.json が date=2026-09-02(頁の更新日) 〜
        # dateEnd=2026-09-19 になっており、単日の回が18日間「開催中」で出ていた。
        # 更新日も「◯月◯日」なので find_month_days には入る。つまり
        # 「開始日が頁に無い」では落ちない。**日付の在処ではなく肩書を見る。**
        start, _end = event_span(event)
        sm = None
        if start:
            try:
                _d = date.fromisoformat(start)
                sm = (_d.month, _d.day) in meta_dates(html)
            except ValueError:
                sm = None
        out['startDateIsPageMeta'] = sm
        # 頁が別の県だけを名乗っているか。audit.source_page_wrong_place が読む。
        # 日付を散文で書かない別サイトは eventDateSeen では落ちない。
        out['wrongPlace'] = sitelib.page_is_wrong_place(html, event)
        out['pagePrefs'] = sorted(sitelib.page_prefectures(html))
    return out


def fetch(url, timeout=20, retries=2, wait=3.0):
    """取得。**接続系の失敗は retries 回まで待って引き直す(2026-09-12)。**

    errors に載ると audit.cancel_watch_unreachable が鳴るが、CI の
    取りこぼしは一過性で、失敗する先が日替わりになる:
    09-10 は sakuya-green-jam / kourep / souransai / jurian の4件、
    09-11 は jurian の1件、09-12 は isij / ontheplants / bookkasama の3件。
    09-12 にこの3件を同じ UA で手元から引くと3件とも200で返った。
    **落ちているのは相手ではなく、その回の接続。**引き直さずに記録すると
    「巡回が失敗している」という本物の警告が、毎日入れ替わる雑音に埋まる。

    **2026-09-17 訂正: 「HTTPError は相手の返事なので引き直さない」は
    503 では誤り。**503/502/504/429 は「今は無理、あとで来い」という返事で、
    引き直すべき側にある。404/403 とは意味が違う。同じ日に coverage-sweep が
    LEAFLA の 503 を2枚拾って urgent を鳴らし、手元から引くと200で返った。
    引き直す status の一覧と実装は sitelib.fetch_text が単一情報源。
    **同じ判断を2本の巡回スクリプトが別々に持っていたので寄せた。**
    """
    return sitelib.fetch_text(url, timeout=timeout, retries=retries,
                              wait=wait, ua=UA)


def watch_targets(events, today, horizon=HORIZON_DAYS):
    """巡回対象。開催予定で、出典が取れるURLを持つ回だけ"""
    t = date.fromisoformat(today)
    out = []
    for e in events:
        if is_cancelled(e):
            continue
        d, de = event_span(e)
        if not d:
            continue
        try:
            end = date.fromisoformat(de or d)
            start = date.fromisoformat(d)
        except ValueError:
            continue
        if end < t or (start - t).days > horizon:
            continue
        url = (e.get('url') or e.get('sourceUrl') or '').strip()
        if not url or url == '#':
            continue
        if any(dom in url for dom in SKIP_DOMAINS):
            continue
        out.append((e, url))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--sleep', type=float, default=0.8)
    ap.add_argument('--horizon', type=int, default=HORIZON_DAYS)
    args = ap.parse_args()
    if args.self_test:
        return self_test()

    # 判定が壊れたまま巡回すると、もっともらしい「兆候なし」が書き込まれ、
    # 読む側からは正常と区別が付かない。coverage-sweep が 2026-09-01 に
    # 同じ穴(どのCIからも呼ばれない自己テスト)を塞いだのに、こちらは
    # 外れたままだった(2026-09-08)。daily の push を巻き込みたくないので
    # ジョブは止めず、logicErrors に積んで audit の
    # cancel_watch_broken(urgent) に出す。
    logic_errors = []
    if self_test(verbose=False) != 0:
        logic_errors.append('自己テストが失敗した。判定ロジックが壊れている。'
                            'suspects と eventDateSeen は当てにならない'
                            '(python3 scripts/check-cancelled.py --self-test)')

    with open(os.path.join(REPO, 'events.json'), encoding='utf-8') as f:
        events = json.load(f)
    try:
        with open(WATCH_JSON, encoding='utf-8') as f:
            prev = json.load(f)
    except (OSError, ValueError):
        prev = {}
    prev_pages = (prev.get('pages') or {})

    today = today_jst()
    targets = watch_targets(events, today, args.horizon)
    pages, suspects, errors = {}, [], []
    stats = {'targets': len(targets), 'fetched': 0}

    for e, url in targets:
        slug = e.get('slug') or ''
        try:
            html = fetch(url)
            stats['fetched'] += 1
        except urllib.error.HTTPError as err:
            errors.append(f'{slug}: HTTP {err.code} {url}')
            continue
        except Exception as err:                      # noqa: BLE001
            errors.append(f'{slug}: {type(err).__name__} {url}')
            continue

        res = analyze(html, e)
        before = prev_pages.get(slug) or {}
        bsig = before.get('signature') or {}
        sig = res['signature']
        changed = []
        # 化けた字(U+FFFD)の数。audit.cancel_watch_undecodable が読む(2026-09-30)。
        # 文字コードを読み違えた頁は、語も日付も拾えないまま「見張っている」ことになる。
        bad_chars = html.count('\ufffd')
        # UTF-8 以外の頁は 2026-09-30 に読み方を直したので、直した後の初回だけ
        # 本文の署名が変わる。中身の変化ではないので、その回は本文の変化に数えない。
        reread = ('badChars' not in before and bool(bsig) and bool(re.search(
            r'charset=["\']?\s*(?:shift_jis|shift-jis|sjis|windows-31j|euc-jp|iso-2022-jp)',
            html[:4096], re.I)))
        # 前回まで化けていた頁が読めるようになった回も同じ(2026-10-04)。
        # PDF の出典を UTF-8 で読んでいた回は署名が化けた字のハッシュなので、
        # 読めるようになった初回に「本文が変わった」を中止の兆候として鳴らしてしまう。
        if (isinstance(before.get('badChars'), int) and before['badChars'] >= 20
                and bad_chars < 20):
            reread = True
        # 署名の範囲(頁全体 / 主たる記事)が前回と変わった回は、本文も画像も
        # 範囲が違うものどうしの比較になる。中身の変化ではないので数えない
        # (2026-10-05 に main_entry を入れた。前回の記録に範囲が無ければ頁全体)。
        rescoped = bool(bsig) and (before.get('sigScope') or 'page') != res['sigScope']
        # 前回の署名が古い作り方なら、今回の頁も古い作り方で署名し直して比べる。
        cmp_sig = sig
        if bsig and before.get('sigRule') != SIG_RULE:
            cmp_sig = page_signature(html, scope=main_entry(html, e), live_status=False)
        if bsig and not rescoped:
            if bsig.get('text') != cmp_sig['text'] and not reread:
                changed.append('本文')
            if bsig.get('images') != sig['images'] and before.get('imgRule') == IMG_RULE:
                changed.append('画像')

        # 前回の本文の長さを持ち回る(2026-09-15)。**署名はハッシュなので、
        # 「増えたのか減ったのか」が分からない。**告知が足された回と、
        # 告知が消えた/差し替わった回が、同じ「本文が変わった」1行になる。
        # 監査側 audit.cancel_watch_body_shrunk が この差を読む。
        pages[slug] = {
            'url': url, 'checkedOn': today, 'signature': sig,
            # 読み方か範囲が変わった回の前回の字数は、別の物差しで測った値。
            # 比べると audit.cancel_watch_body_shrunk が鳴る。みずの森の PDF は
            # 化けた生バイト 660406字 → 本文 1642字で -100% と出た(2026-10-05)。
            'prevTextLen': (None if (reread or rescoped) else bsig.get('textLen')),
            'sigScope': res['sigScope'], 'sigRule': SIG_RULE, 'imgRule': IMG_RULE,
            # 署名の範囲か作り方が変わった日。audit.cancel_review_repeated はこの日より
            # 前の「開催予定のまま」を数えない。範囲を直す前の空振りで、直した後の
            # 本物の変化まで「規則が直っていない」と鳴らさないため。
            'scopeSince': (today if (bsig and (rescoped or before.get('sigRule') != SIG_RULE))
                           else before.get('scopeSince')),
            'strong': res['strong'], 'weak': res['weak'],
            # 出典がこの回を裏付けているか。audit.source_page_wrong_edition が読む。
            # CI から頁を取れるのはこのスクリプトだけなので、判定材料を
            # ここに置かないと監査側からは見えない
            'datesNamed': res['datesNamed'],
            'eventDateSeen': res.get('eventDateSeen'),
            'startDateIsPageMeta': res.get('startDateIsPageMeta'),
            'wrongPlace': res.get('wrongPlace'),
            'pagePrefs': res.get('pagePrefs'),
            'firstSeenOn': before.get('firstSeenOn') or today,
            'badChars': bad_chars,
        }

        # 「本文だけ毎回変わる」ページがある。Wix や WordPress の一部は
        # 日付・カウンタ・ランダムなIDを埋め込むので、中止と無関係に
        # 署名が動く。同じ回で本文だけの変化が続いたら数えない。
        # 毎日鳴る指摘は読まれなくなり、本物の変化を埋める(2026-09-08)。
        noisy = int(before.get('textOnlyChanges') or 0)
        text_only = (changed == ['本文'])
        if text_only:
            noisy += 1
        elif changed:
            noisy = 0
        pages[slug]['textOnlyChanges'] = noisy

        # 画像だけの変化にも同じ扱いを当てる(2026-09-29)。ROOTS MARKET の頁
        # (sunsetbeachpark.jp、画像45枚)は本文が1字も変わらないまま、横の
        # 新着記事のサムネイルが入れ替わるたびに「公式ページが変わった(画像)」で
        # 毎日鳴り、確認して cancel-reviewed.json に書いても翌日また鳴った。
        # 告知画像の差し替えは一度きりの変化なので、続けて起きる画像の変化は数えない。
        img_noisy = int(before.get('imageOnlyChanges') or 0)
        image_only = (changed == ['画像'])
        if image_only:
            img_noisy += 1
        elif changed:
            img_noisy = 0
        pages[slug]['imageOnlyChanges'] = img_noisy

        _b_len, _a_len = bsig.get('textLen'), cmp_sig.get('textLen')
        grown_only = body_change_benign(changed, res, _b_len, _a_len,
                                        bsig.get('imageCount'), sig.get('imageCount'))
        if grown_only:
            stats['grownSkipped'] = stats.get('grownSkipped', 0) + 1
            stats.setdefault('grownSkippedSlugs', []).append(slug)
        why = []
        if res['strong']:
            why.append('中止・延期の語: ' + ' / '.join(res['strong']))
        elif grown_only:
            pass
        elif res['weak'] and changed:
            why.append('弱い語(' + ' / '.join(res['weak']) + ')＋ページが変わった')
        elif '画像' in changed and not (image_only and img_noisy > 2):
            why.append('公式ページが変わった(' + '・'.join(changed) + ')')
        elif text_only and before and noisy <= 2:
            # 字数の増減を添える。**「変わった」だけでは、足されたのか
            # 消えたのかが読めず、一次情報を開くまで軽重が分からない。**
            # 2026-09-15 の食虫植物祭は 3041→1334字(-56%)で、
            # 文面は「チケット販売のお知らせが増えた」形に見えていた。
            _b, _a = bsig.get('textLen'), cmp_sig.get('textLen')
            if isinstance(_b, int) and isinstance(_a, int) and _b:
                why.append('公式ページが変わった(本文: '
                           f'{_b}→{_a}字 {(_a - _b) * 100 // _b:+d}%)')
            else:
                why.append('公式ページが変わった(本文)')
        if why:
            suspects.append({
                'slug': slug, 'name': e.get('name') or '',
                'date': e.get('date') or '', 'url': url,
                'why': ' / '.join(why),
                'changed': changed,
            })
        time.sleep(args.sleep)

    out = {
        '_note': ('開催予定の回について、主催者の出典に中止・延期の兆候が出ていないかを'
                  '毎日見た結果。scripts/check-cancelled.py が書く。'
                  'suspects は「人が見る理由がある」だけで、中止の証拠ではない。'
                  '一次情報を確認して、中止なら events.json の eventStatus を '
                  'cancelled にする(削除しない)。'
                  '**画像の中の文字は読めない。**主催者が告知を画像で出す型は '
                  'signature の変化でしか拾えないので、ノイズは織り込んでいる。'
                  'errors が空でないときは巡回そのものが失敗しているので、'
                  'suspects が0件でも「兆候なし」とは言えない。'),
        'sweptOn': today, 'stats': stats, 'errors': errors,
        'logicErrors': logic_errors,
        'suspects': sorted(suspects, key=lambda x: x['date']),
        'pages': pages,
    }
    with open(WATCH_JSON, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write('\n')

    print(f"巡回対象 {stats['targets']} 件 / 取得できた {stats['fetched']} 件")
    print(f"★ 中止の疑い: {len(suspects)}件")
    if stats.get('grownSkipped'):
        print(f"  本文の追記だけで数えなかった: {stats['grownSkipped']}件 "
              + ', '.join(stats.get('grownSkippedSlugs', [])))
    for s in suspects:
        print(f"    {s['date']} {s['name'][:34]} — {s['why']}")
    if errors:
        print(f"⚠ 取得できなかった: {len(errors)}件")
        for e in errors[:10]:
            print('    ' + e)
    return 0


SMALL_SHRINK_CHARS = 20
SMALL_SHRINK_PCT = 2
ROLLOFF_SHRINK_PCT = 10


def body_change_benign(changed, res, b_len, a_len, b_imgs=None, a_imgs=None):
    """本文の変化を「公式ページが変わった」に数えないか。
    この回の開催日がまだ頁に出ていて、中止の語も弱い語も無いことが前提。
    - 本文が増えた: 告知の追記(出演・体験・地図・タイムテーブル)。画像が一緒に変わってもよい
    - 本文だけが20字か2%以内で減った: 記事の外の新着欄・メニューの揺れ。
      中止の告知は語で拾う(strong / weak)ので、語の無い小さな減りは中止の証拠にならない
    - 本文が10%以内で減り、画像の枚数も減った: 新着欄の記事がサムネイルごと1件押し出された形。
      新しい画像が足されていないので、画像だけの中止告知も入っていない"""
    if not changed or '本文' not in changed or res.get('strong') or res.get('weak'):
        return False
    if res.get('eventDateSeen') is not True:
        return False
    if not isinstance(b_len, int) or not isinstance(a_len, int):
        return False
    if a_len >= b_len:
        return True
    if (isinstance(b_imgs, int) and isinstance(a_imgs, int) and a_imgs < b_imgs
            and b_len - a_len <= b_len * ROLLOFF_SHRINK_PCT // 100):
        return True
    return (changed == ['本文']
            and b_len - a_len <= max(SMALL_SHRINK_CHARS, b_len * SMALL_SHRINK_PCT // 100))


# ---------------------------------------------------------------- self-test
FIX_TEXT_NOTICE = '''<html><head><title>◯◯フェス</title></head><body>
<h1>◯◯フェス</h1><p>このたびの台風の影響により、開催中止のお知らせを申し上げます。</p>
<img src="/img/key.jpg" alt="キービジュアル"></body></html>'''

FIX_IMAGE_NOTICE_BEFORE = '''<html><head><title>コレクトプランツ</title></head><body>
<img src="/uploads/2025/06/collectplants_mv2_pc.png" alt="">
<p>熊本最大級の植物イベント</p></body></html>'''

FIX_IMAGE_NOTICE_AFTER = '''<html><head><title>コレクトプランツ</title></head><body>
<img src="/uploads/2026/08/cancel_mv.png" alt="">
<p>熊本最大級の植物イベント</p></body></html>'''

FIX_WEAK = '''<html><head><title>△△マルシェ</title></head><body>
<p>雨天中止の場合はInstagramでお知らせします。</p>
<img src="/img/a.jpg" alt=""></body></html>'''

FIX_PLAIN = '''<html><head><title>□□植物祭</title></head><body>
<p>今年も開催します。出店者を募集中です。</p>
<img src="/img/b.jpg" alt=""></body></html>'''

# 出典が「同じ名前の前回の回」を指している型。頁は日付を名乗っているのに、
# それは6月開催回のもの(2026-09-08 の wi-wi-botanical-minokamo-2026-09)
FIX_WRONG_EDITION = '''<html><head><title>【美濃加茂市】「Wi-Wi BOTANICAL」開催</title></head><body>
<p>2026年6月7日（日）、リバーポートパーク美濃加茂にて開催されます。</p>
<p>関連記事 8月30日のマルシェ / 9月28日で休業</p></body></html>'''

# 出典は正しいが、日付は画像の中にしか無い公式トップ頁。
# ここで鳴らすと、告知を画像で出す主催が全部誤検知になる
FIX_DATE_IN_IMAGE = '''<html><head><title>【公式】On the Plants</title></head><body>
<p>九州最大級の複合販売イベント。出店者を募集しています。</p>
<img src="/wp-content/uploads/2026/09/keyvisual.jpg" alt=""></body></html>'''

# 日付を「2026.10.10」形式だけで書く頁。名乗りの数は0でも、
# この回の日付は拾えていなければならない
FIX_DOT_DATE = '''<html><head><title>◇◇サボテン展</title></head><body>
<p>会期 2026.10.10 - 2026.10.11 / 入場無料</p></body></html>'''


FIX_COND = """<html><body><h1>◯◯マルシェ</h1>
<p>2026年10月10日(土) 開催します。</p>
<p>※雨天時は中止となる場合があります。最新情報はSNSでご確認ください。</p>
</body></html>"""

FIX_REAL_WEATHER = """<html><body><h1>◯◯マルシェ</h1>
<p>悪天候のため中止しました。ご来場を予定されていた皆様にお詫び申し上げます。</p>
</body></html>"""

# 出展者1組が降りただけの頁。イベントは開催される(2026-09-14)
FIX_VENDOR_CANCEL = """<html><body><h1>俺の！プランツ・コレクション！！</h1>
<p>9月19日（土）、20日（日）に出展予定のkuwa.botanicalさん（展示物：アガベなど）は
都合により出展中止となりました。予めご了承ください。</p>
<p>開催期間 2026/09/19 〜 2026/09/21</p></body></html>"""

# 「本日の開園時間」を持つ頁。中身は同じで日付だけが違う
FIX_TODAY_A = """<html><body><p>本日の開園時間 2026.09.09 9:30〜17:00</p>
<h1>サボテン・多肉植物展</h1><p>開催期間 2026/10/10 〜 2026/10/12</p>
</body></html>"""

FIX_TODAY_B = """<html><body><p>本日の開園時間 2026.09.10 9:30〜17:00</p>
<h1>サボテン・多肉植物展</h1><p>開催期間 2026/10/10 〜 2026/10/12</p>
</body></html>"""

FIX_DATE_CHANGED = """<html><body><p>本日の開園時間 2026.09.09 9:30〜17:00</p>
<h1>サボテン・多肉植物展</h1><p>開催期間 2026/10/17 〜 2026/10/19</p>
</body></html>"""



# 単日の告知。開催日は「9月19日（土）」しか書いていない。
# 頁の更新日を開始日に拾った事故の再現に使う(2026-09-12)
FIX_ONE_DAY_PAGE = """<html><body>
<p>更新日：9月2日</p>
<h1>第1回「緑と多肉を楽しむマルシェ」開催</h1>
<p>【開催日時】9月19日（土）　9:00〜15:00　雨天中止</p>
</body></html>"""

# 会期を省略形で書く告知。開始日は全形で出るが終了日は数字だけ
FIX_SPAN_PAGE = """<html><body>
<h1>SPECIAL EVENT</h1>
<p>9月20日（日）から3日間。9/20-22 の開催です。</p>
</body></html>"""


def _tiny_pdf(text):
    """自己テスト用の1頁の PDF(ASCII 本文)を組み立てる"""
    objs = [b'<</Type/Catalog/Pages 2 0 R>>', b'<</Type/Pages/Kids[3 0 R]/Count 1>>',
            b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R'
            b'/Resources<</Font<</F1 5 0 R>>>>>>', None,
            b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
    st = b'BT /F1 12 Tf 10 100 Td (' + text.encode('ascii') + b') Tj ET'
    objs[3] = b'<</Length %d>>stream\n' % len(st) + st + b'\nendstream'
    out, offs = bytearray(b'%PDF-1.4\n'), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b'%d 0 obj' % i + o + b'endobj\n'
    x = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)
    for o in offs:
        out += b'%010d 00000 n \n' % o
    out += b'trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % (len(objs) + 1, x)
    return bytes(out)


# WordPress の単独記事頁。本文の <article> の外に新着のお知らせが並ぶ(2026-10-05)
FIX_WP_ENTRY = '''<html><head><title>ROOTS MARKET開催決定</title>
<meta property="og:image" content="https://x.jp/uploads/2026/09/roots_market.png"></head><body>
<main><article class="post-7291 post type-post">
<h1>10月25日(日)にROOTS MARKET開催決定</h1>
<img src="https://x.jp/uploads/2026/09/roots_market.png" alt="">
<p>開催日 2026年10月25日(日) 時間 10:00~16:00 場所 時計台広場</p>
</article></main>
<aside><section class="c-entry-summary"><img src="https://x.jp/uploads/2026/09/{news}.jpg" alt="">
<h3>{news}のお知らせ</h3><p>{news}についてお知らせいたします。</p></section></aside>
</body></html>'''


# 2026-10-16。`<article>` の無い頁(久屋大通庭園フラリエのお知らせ頁の形)。本文の入れ物
# `<div class="news_box">` の横に「Recent Topics」欄がある。{news} を差し替えて新着の入れ替わりを作る
FIX_NEWS_BOX = '''<html><head><title>【出展者募集】多肉X'mas 12月5日(土)～6日(日)</title></head><body>
<div id="ContBox"><div id="CenterBox"><h3 class="news01">【出展者募集】多肉X'mas 12月5日(土)～6日(日)</h3>
<div class="date_area">2026/09/07 庭園事務所</div>
<div class="news_box ClearFix"><p><big>2026年12月5日(土)～6日(日)</big></p>
<p><big>多肉X'masを開催します！</big></p><div class="inner"><p>開催にあたり出店者を募集しています。</p></div>
<p><img src="https://example.jp/wp/wp-content/uploads/2026/09/xmas.png"></p></div></div>
<div id="RightBox"><h3>Recent Topics</h3><ul><li><a href="/a">{news}</a></li>
<li><a href="/b">第11回 フラリエ 花さんぽマルシェ 10月24日(土)</a></li></ul></div></div>
</body></html>'''


FIX_PRESS_RELATED = '''<html><head><title>第13回 おもしろサボテン品評会</title></head><body>
<article><h1>「第13回 おもしろサボテン品評会」2026年10月10日（土）～開催</h1>
<p>2026年10月10日（土）～11月23日（月・祝）まで第5温室メキシコ館内にて開催いたします。</p></article>
<section class="related">
<article><a href="/press/1/">屋内型ふれあい動物園 2026年10月19日(月)OPEN</a><p>2026.10.06</p></article>
<article><a href="/press/2/">{news}</a><p>2026.09.18</p></article>
<article><a href="/press/3/">伊豆高原グランイルミ 2026年11月6日(金)スタート</a><p>2026.09.17</p></article>
</section></body></html>'''


def self_test(verbose=True):
    ok = True

    def chk(label, got, want):
        nonlocal ok
        mark = 'OK ' if got == want else '★NG'
        if got != want:
            ok = False
        if verbose or got != want:
            print(f'  {mark} {label}: {got!r} 期待={want!r}')

    def say(msg):
        if verbose:
            print(msg)

    say('--- PDF の出典 (2026-10-04) ---')
    # PDF の生バイトを UTF-8 で読むと U+FFFD だらけになり、語も日付も拾えない
    try:
        _pt = sitelib.decode_html(_tiny_pdf('Closed 10/23-25'), 'application/pdf')
    except sitelib.UnreadableDocument:
        _pt = None   # 読む手段が無い環境。本番では errors に積まれ urgent で出る
    if _pt is not None:
        chk('PDF の本文を文字にできる', 'Closed 10/23-25' in _pt, True)
        chk('PDF を読んで化けた字が出ない', _pt.count('\ufffd'), 0)
    chk('PDF の判定(先頭バイト)', sitelib.is_pdf(b'%PDF-1.4\n'), True)
    chk('HTML は PDF と判定しない', sitelib.is_pdf(b'<html>', 'text/html'), False)

    say('--- 文言の検出 ---')
    _disc = analyze('<html><body><p>※掲載イベントは状況により変更・中止されることもございます。</p></body></html>')
    chk('施設チラシの断り書き(変更・中止されることも) → 数えない',
        bool(_disc['strong'] or _disc['weak']), False)
    a = analyze(FIX_TEXT_NOTICE)
    chk('本文に中止告知 → 強い語', bool(a['strong']), True)
    b = analyze(FIX_WEAK)
    chk('雨天中止 → 強い語ではない', bool(b['strong']), False)
    # 2026-09-09 に方針を変えた。天候の条件文は数えない。
    # 「※雨天時は中止となる場合があります」で毎日鳴っていた
    chk('雨天中止は条件文なので弱い語でも数えない', bool(b['weak']), False)
    d = analyze(FIX_COND)
    chk('雨天時は中止となる場合 → 数えない', bool(d['strong'] or d['weak']), False)
    e = analyze(FIX_REAL_WEATHER)
    chk('悪天候のため中止しました → 拾う', bool(e['strong'] or e['weak']), True)
    f = analyze(FIX_VENDOR_CANCEL)
    chk('出展者1組の出展中止 → 数えない', bool(f['strong'] or f['weak']), False)
    c = analyze(FIX_PLAIN)
    chk('平常のページ → どちらも出ない', bool(c['strong'] or c['weak']), False)

    say('')
    say('--- 今日の日付は署名に入れない ---')
    import datetime as _dt
    _t = _dt.date(2026, 9, 9)
    # 実際の巡回は「その日の頁をその日の today で署名する」。
    # 昨日は昨日の日付が、今日は今日の日付が落ちるので署名は揃う。
    # 同じ today で別の日の頁を比べても意味がない(最初そう書いて外した)
    s1 = page_signature(FIX_TODAY_A, today=_t)
    s2 = page_signature(FIX_TODAY_B, today=_dt.date(2026, 9, 10))
    chk('今日の日付を出す頁 → 日をまたいでも署名は同じ', s1['text'], s2['text'])
    s3 = page_signature(FIX_DATE_CHANGED, today=_t)
    chk('開催日が変わった頁 → 署名は変わる', s1['text'] != s3['text'], True)

    say('\n--- 別の催し(例会など)の中止 ---')
    s1, _w1 = find_words(['( 1月、2月、5月の例会は開催が中止となりました )'])
    chk('例会の中止は強い語に数えない', s1, [])
    _s7, _w7 = find_words(['なのでここ数回福引開催を見送って他の催しをしていたんですね'])
    chk('福引の開催見送りは強い語に数えない', _s7, [])
    _s8, _w8 = find_words(['今回のイベントは開催を見送ることにしました'])
    chk('本体の開催見送りは拾う', bool(_s8), True)
    _s9, _w9 = find_words(['20日は雨予報のため蚤の市は中止となりました。駐車場はひとまず安心'])
    chk('近くの蚤の市の中止は強い語に数えない', _s9, [])
    _s10, _w10 = find_words(['多肉蚤の市は中止となりました'])
    chk('植物の蚤の市の中止は拾う', bool(_s10), True)
    s2, _w2 = find_words(['第51回 日本シャボテン大会は開催を中止いたします'])
    chk('大会本体の中止は拾う', bool(s2), True)

    say('\n--- 施設の利用中止 (2026-10-05) ---')
    _s5, w5 = find_words(['駐車場 空いています ※休園日は利用不可 子供の森 利用中止 詳しくみる'])
    chk('施設の状況欄の「利用中止」は弱い語に数えない', w5, [])
    _s6, w6 = find_words(['サボテン・多肉植物展示会は中止します'])
    chk('催しの中止は弱い語で拾う', w6, ['中止'])

    say('\n--- 施設の状況欄は署名に入れない (2026-10-06) ---')
    _lv1 = page_signature('<p>10月16日 展示会</p><p>駐車場 空いています 子供の森 利用中止</p>')
    _lv2 = page_signature('<p>10月16日 展示会</p><p>駐車場 満車 子供の森 利用可能</p>')
    chk('状況欄だけが変わっても本文の署名は同じ', _lv1['text'] == _lv2['text'], True)
    _lv3 = page_signature('<p>10月17日 展示会</p><p>駐車場 空いています 子供の森 利用中止</p>')
    chk('開催日が変われば本文の署名は変わる', _lv1['text'] != _lv3['text'], True)
    _lv4 = analyze('<p>10月16日 展示会は中止します</p><p>駐車場 空いています</p>')
    chk('状況欄を落としても催しの中止の語は拾う', bool(_lv4['strong'] or _lv4['weak']), True)
    _lv5 = page_signature('<p>10月16日 展示会</p><p>駐車場 空いています</p>', live_status=False)
    chk('旧い作り方の署名は状況欄を含む', _lv5['text'] != page_signature(
        '<p>10月16日 展示会</p><p>駐車場 満車</p>', live_status=False)['text'], True)

    say('\n--- 署名を主たる記事に絞る (2026-10-05) ---')
    _ev = {'slug': 'r', 'date': '2026-10-25', 'dateEnd': '2026-10-25'}
    _a1 = analyze(FIX_WP_ENTRY.replace('{news}', 'TALK OVER COFFEE FES'), _ev)
    _a2 = analyze(FIX_WP_ENTRY.replace('{news}', 'BOTANICA 10月営業時間変更'), _ev)
    chk('単独記事に開催日 → 記事に絞る', _a1['sigScope'], 'article')
    chk('新着欄の本文が変わっても本文の署名は同じ',
        _a1['signature']['text'] == _a2['signature']['text'], True)
    chk('新着欄のサムネイルが変わっても画像の署名は同じ',
        _a1['signature']['images'] == _a2['signature']['images'], True)
    _a3 = analyze(FIX_WP_ENTRY.replace('{news}', 'TALK OVER COFFEE FES')
                  .replace('10:00~16:00', '中止となりました'), _ev)
    chk('記事の本文が変われば本文の署名は変わる',
        _a1['signature']['text'] != _a3['signature']['text'], True)
    chk('記事の本文の中止は強い語で拾う', bool(_a3['strong']), True)
    _a4 = analyze(FIX_WP_ENTRY.replace('{news}', 'TALK OVER COFFEE FES')
                  .replace('roots_market.png"></head>', 'roots_cancel.png"></head>'), _ev)
    chk('og:image の差し替えは画像の署名に出る',
        _a1['signature']['images'] != _a4['signature']['images'], True)
    _cb1 = page_signature('<p>x</p><img src="/files/a.png?1795648812"><img src="/b.jpg?ver=6.1">')
    _cb2 = page_signature('<p>x</p><img src="/files/a.png?1795648813"><img src="/b.jpg?ver=6.2">')
    _cb3 = page_signature('<p>x</p><img src="/files/cancel.png?1795648813"><img src="/b.jpg?ver=6.2">')
    chk('キャッシュ避けのクエリだけが変わっても画像の署名は同じ', _cb1['images'] == _cb2['images'], True)
    chk('パスが変われば画像の署名は変わる', _cb1['images'] != _cb3['images'], True)
    _a5 = analyze(FIX_WP_ENTRY.replace('{news}', 'ROOTS MARKET 中止'), _ev)
    chk('新着欄に出た中止の告知も語は拾う', bool(_a5['strong'] or _a5['weak']), True)
    _two = FIX_WP_ENTRY.replace('{news}', 'X').replace(
        '<aside>', '<article><p>別の記事 2026年10月25日</p></article><aside>')
    chk('記事が2つ以上の頁(一覧) → 絞らない', analyze(_two, _ev)['sigScope'], 'page')
    chk('記事に開催日が無い → 絞らない',
        analyze(FIX_WP_ENTRY.replace('{news}', 'X'),
                {'slug': 'q', 'date': '2026-11-03', 'dateEnd': '2026-11-03'})['sigScope'], 'page')
    chk('回が渡されない → 絞らない',
        analyze(FIX_WP_ENTRY.replace('{news}', 'X'))['sigScope'], 'page')

    say('\n--- 本文 + 関連記事の頁は開始日を含む記事に絞る (2026-10-11) ---')
    _evl = {'slug': 'i', 'date': '2026-10-10', 'dateEnd': '2026-11-23'}
    _p1 = analyze(FIX_PRESS_RELATED.replace('{news}', 'みなとみらい リニューアル'), _evl)
    _p2 = analyze(FIX_PRESS_RELATED.replace('{news}', '吉祥寺 新規オープン 10月19日 カピバラの岩風呂'), _evl)
    chk('関連記事が並んでも開始日を含む記事が1つ → 絞る', _p1['sigScope'], 'article')
    chk('関連記事が変わっても本文の署名は同じ',
        _p1['signature']['text'] == _p2['signature']['text'], True)
    _p3 = analyze(FIX_PRESS_RELATED.replace('{news}', 'X').replace('11月23日', '中止となりました'), _evl)
    chk('記事の本文の中止は強い語で拾う(絞っても)', bool(_p3['strong']), True)
    chk('開始日を含む記事が2つ → 絞らない',
        analyze(FIX_PRESS_RELATED.replace('{news}', '2026年10月10日 別の催し'), _evl)['sigScope'], 'page')
    chk('開始日を含む記事が無い → 絞らない',
        analyze(FIX_PRESS_RELATED.replace('{news}', 'X'),
                {'slug': 'j', 'date': '2026-10-12', 'dateEnd': '2026-11-23'})['sigScope'], 'page')

    say('\n--- <article> の無い頁は本文の入れ物に絞る (2026-10-16) ---')
    _evx = {'slug': 'x', 'date': '2026-12-05', 'dateEnd': '2026-12-06'}
    _x1 = analyze(FIX_NEWS_BOX.replace('{news}', '『花 Night YOGA』10月28日(水)'), _evx)
    _x2 = analyze(FIX_NEWS_BOX.replace('{news}', 'クリスマスリース教室 12月12日'), _evx)
    chk('本文の入れ物に開催日 → 絞る', _x1['sigScope'], 'article')
    chk('Recent Topics が変わっても本文の署名は同じ',
        _x1['signature']['text'] == _x2['signature']['text'], True)
    _x3 = analyze(FIX_NEWS_BOX.replace('{news}', 'X').replace('開催にあたり出店者を募集しています。',
                                                               '開催を中止いたします。'), _evx)
    chk('入れ物の本文が変われば本文の署名は変わる',
        _x1['signature']['text'] != _x3['signature']['text'], True)
    chk('入れ物の本文の中止は強い語で拾う', bool(_x3['strong']), True)
    _x4 = analyze(FIX_NEWS_BOX.replace('{news}', '多肉X\'mas 中止のお知らせ'), _evx)
    chk('Recent Topics に出た中止の告知も語は拾う', bool(_x4['strong'] or _x4['weak']), True)
    chk('入れ物に開催日が無い → 絞らない',
        analyze(FIX_NEWS_BOX.replace('{news}', 'X'),
                {'slug': 'y', 'date': '2026-11-03', 'dateEnd': '2026-11-03'})['sigScope'], 'page')
    _two_box = FIX_NEWS_BOX.replace('{news}', 'X').replace(
        '<div id="RightBox">', '<div class="news_box"><p>別の催し 2026年12月5日</p></div><div id="RightBox">')
    chk('開催日を含む入れ物が2つ(一覧) → 絞らない', analyze(_two_box, _evx)['sigScope'], 'page')
    _nest = FIX_NEWS_BOX.replace('{news}', 'X').replace('<div class="inner">', '<div class="entry-content">')
    _nest = _nest.replace('開催にあたり', '2026年12月5日 開催にあたり')
    chk('入れ子の入れ物 → 内側に絞る', analyze(_nest, _evx)['sigScope'], 'article')
    chk('class 名の一部だけの一致(my-news_boxes)は入れ物に数えない',
        analyze(FIX_NEWS_BOX.replace('{news}', 'X').replace('news_box ClearFix', 'my-news_boxes'), _evx)['sigScope'],
        'page')

    say('\n--- 同じ入れ物が並ぶ催しの一覧は、その回の入れ物に絞る (2026-11-12) ---')
    _ka = ('<html><body><h2>展示会情報</h2>'
           '<div class="kouza"><div class="kouza-inner"><div class="flt">【展示】{prev}</div>'
           '<img src="/a{prev_img}.jpg"><table><tr><td>2026年11月12日(木)～11月16日(月)</td></tr></table></div></div>'
           '<div class="kouza"><div class="kouza-inner"><div class="flt">【展示】多肉植物とサボテンの展示会</div>'
           '<img src="/b.jpg"><p>{body}</p><table><tr><td>2026年11月19日（木）~11月22日（日）</td></tr></table></div></div>'
           '</body></html>')
    _evk = {'slug': 'k', 'date': '2026-11-19', 'dateEnd': '2026-11-22'}
    _k1 = analyze(_ka.format(prev='写真展', prev_img='1', body='即売も行います。'), _evk)
    _k2 = analyze(_ka.format(prev='俳句展ほか', prev_img='2', body='即売も行います。'), _evk)
    _k3 = analyze(_ka.format(prev='写真展', prev_img='1', body='中止いたします。'), _evk)
    chk('並んだ入れ物の1つに開始日 → 絞る', _k1['sigScope'], 'article')
    chk('隣の催しが入れ替わっても署名は同じ', _k1['signature'] == _k2['signature'], True)
    chk('この回の入れ物の本文が変われば署名は変わる', _k1['signature']['text'] != _k3['signature']['text'], True)
    chk('開始日を含む入れ物が2つ → 絞らない',
        analyze(_ka.format(prev='写真展', prev_img='1', body='即売も行います。').replace(
            '2026年11月12日(木)', '2026年11月19日(木)'), _evk)['sigScope'], 'page')

    say('\n--- 通販の注文のキャンセル ---')
    _s3, w3 = find_words(['エントリー受付後、ご注文は自動的にキャンセルされます。'
                          '※ご注文のキャンセルをもって、エントリー完了となります。'
                          '※キャンセル完了までにお時間(5分程度)'
                          '対象注文が「キャンセル」となっていることをご確認ください。'
                          '※キャンセルされていない場合は'])
    chk('入店抽選の注文キャンセルは弱い語に数えない', w3, [])
    _s4, w4 = find_words(['本イベントはキャンセルとなりました'])
    chk('イベント本体のキャンセルは弱い語で拾う', w4, ['キャンセル'])

    say('\n--- 画像だけの告知(文言では拾えないことの確認) ---')
    before = analyze(FIX_IMAGE_NOTICE_BEFORE)
    after = analyze(FIX_IMAGE_NOTICE_AFTER)
    chk('画像差し替えでは強い語は出ない', bool(after['strong']), False)
    chk('画像の署名は変わる',
        before['signature']['images'] != after['signature']['images'], True)
    chk('本文の署名は変わらない',
        before['signature']['text'] == after['signature']['text'], True)

    say('\n--- 出典がこの回を裏付けているか ---')
    ev_sep = {'slug': 'x', 'date': '2026-09-20', 'dateEnd': '2026-09-20'}
    w = analyze(FIX_WRONG_EDITION, ev_sep)
    chk('別の回の記事 → 開催日が出てこない', w['eventDateSeen'], False)
    chk('別の回の記事 → 散文で日付は名乗っている', w['datesNamed'] > 0, True)
    i = analyze(FIX_DATE_IN_IMAGE, ev_sep)
    chk('日付が画像の中だけ → 名乗り0(判定しない)', i['datesNamed'], 0)
    d = analyze(FIX_DOT_DATE, {'slug': 'y', 'date': '2026-10-10',
                               'dateEnd': '2026-10-11'})
    chk('2026.10.10 形式でも開催日は拾う', d['eventDateSeen'], True)
    chk('2026.10.10 形式は名乗りには数えない', d['datesNamed'], 0)
    # 2026-09-30: 魚町みらい広場の頁は数字と 年/月/日 を別々の span で
    # 装飾していて、タグを空白にすると「10 月 17 日」になり日付0件に見えていた
    sp = analyze('<p>日程：<span>2026</span><span>年</span><span>10</span>'
                 '<span>月</span><span>17</span><span>日（土）</span></p>',
                 {'slug': 'u', 'date': '2026-10-17', 'dateEnd': '2026-10-18'})
    chk('数字と月日が別の span でも開催日を拾う', sp['eventDateSeen'], True)
    chk('数字と月日が別の span でも名乗りに数える', sp['datesNamed'], 1)
    _pl = analyze('<html><head><title>GREEN FLASH FES</title></head><body>'
                  '<p>福井県坂井市の音楽フェス</p></body></html>',
                  {'slug': 'p', 'date': '2026-05-31', 'prefecture': '和歌山'})
    chk('別の県だけを名乗る頁 → wrongPlace', _pl['wrongPlace'], True)
    _pl2 = analyze('<p>和歌山市 本町公園で開催</p>',
                   {'slug': 'p', 'date': '2026-05-31', 'prefecture': '和歌山'})
    chk('その回の県を名乗る頁 → wrongPlace でない', _pl2['wrongPlace'], False)
    _pl3 = analyze('<p>本町公園で開催</p>',
                   {'slug': 'p', 'date': '2026-05-31', 'prefecture': '和歌山'})
    chk('県を名乗らない頁は判定しない', _pl3['wrongPlace'], False)

    say('\n--- 開始日が頁の更新日から来ていないか ---')
    # 2026-09-12: 道の駅仁保の郷の告知は開催日を「9月19日（土）」1つしか
    # 書いていないのに、events.json は date=2026-09-02(頁の更新日) 〜
    # dateEnd=2026-09-19 の18日間になっていた。単日の回が18日間
    # 「開催中」として出ていた。9/19 は頁にあるので eventDateSeen は True になり、
    # source_page_wrong_edition では落ちない。更新日も「◯月◯日」なので
    # 「開始日が頁に無いか」でも落ちない。肩書を見るしかない。
    chk('更新日を拾う', meta_dates(FIX_ONE_DAY_PAGE), {(9, 2)})
    bad = analyze(FIX_ONE_DAY_PAGE, {'slug': 'z', 'date': '2026-09-02',
                                     'dateEnd': '2026-09-19'})
    chk('開始日が更新日と同じ → True', bad['startDateIsPageMeta'], True)
    chk('会期のどこかは出ている → eventDateSeen は True',
        bad['eventDateSeen'], True)
    good = analyze(FIX_ONE_DAY_PAGE, {'slug': 'z', 'date': '2026-09-19',
                                      'dateEnd': '2026-09-19'})
    chk('直した後 → False', good['startDateIsPageMeta'], False)
    span = analyze(FIX_SPAN_PAGE, {'slug': 'w', 'date': '2026-09-20',
                                   'dateEnd': '2026-09-22'})
    chk('更新日を持たない頁では鳴らない', span['startDateIsPageMeta'], False)
    g = analyze(FIX_WRONG_EDITION, {'slug': 'z', 'date': '2026-06-07',
                                    'dateEnd': '2026-06-07'})
    chk('同じ頁でも6月開催の回なら裏付けになる', g['eventDateSeen'], True)

    say('\n--- 巡回対象の絞り込み ---')
    today = '2026-09-08'
    evs = [
        {'slug': 'near', 'date': '2026-09-22', 'url': 'https://example.com/'},
        {'slug': 'past', 'date': '2026-09-01', 'url': 'https://example.com/'},
        {'slug': 'far', 'date': '2027-03-01', 'url': 'https://example.com/'},
        {'slug': 'ig', 'date': '2026-09-22',
         'url': 'https://www.instagram.com/p/xxx/'},
        {'slug': 'nourl', 'date': '2026-09-22', 'url': ''},
        {'slug': 'done', 'date': '2026-09-22', 'url': 'https://example.com/',
         'eventStatus': 'cancelled'},
    ]
    got = sorted(e.get('slug') for e, _ in watch_targets(evs, today))
    chk('対象は開催前・出典あり・SNS以外・未中止だけ', got, ['near'])

    say('\n--- 本文の変化を数えないか ---')
    _ok = {'strong': [], 'weak': [], 'eventDateSeen': True}
    chk('増えた → 数えない', body_change_benign(['本文', '画像'], _ok, 1131, 1277), True)
    chk('2字減った(BSJ 1346→1344) → 数えない', body_change_benign(['本文'], _ok, 1346, 1344), True)
    chk('2%減った(2396→2385) → 数えない', body_change_benign(['本文'], _ok, 2396, 2385), True)
    chk('大きく減った(3041→1334) → 数える', body_change_benign(['本文'], _ok, 3041, 1334), False)
    chk('画像も変わって減った → 数える', body_change_benign(['本文', '画像'], _ok, 1346, 1344), False)
    chk('新着欄が画像ごと押し出された(花友 1229→1109字・44→43枚) → 数えない',
        body_change_benign(['本文', '画像'], _ok, 1229, 1109, 44, 43), True)
    chk('画像が減っても本文が大きく減った → 数える',
        body_change_benign(['本文', '画像'], _ok, 1229, 900, 44, 43), False)
    chk('画像が同じ枚数で差し替わって減った → 数える',
        body_change_benign(['本文', '画像'], _ok, 1229, 1109, 44, 44), False)
    chk('開催日が消えた → 数える', body_change_benign(
        ['本文'], dict(_ok, eventDateSeen=False), 1346, 1344), False)
    chk('弱い語がある → 数える', body_change_benign(
        ['本文'], dict(_ok, weak=['中止']), 1346, 1344), False)

    say('\n結果: ' + ('すべて通過' if ok else '★失敗あり'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
