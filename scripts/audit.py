#!/usr/bin/env python3
"""audit.py — パイプライン全体の「黙って落ちているもの」を洗い出す。

作った目的(2026-07-30):
  各スクリプトが成功件数だけを出力し、除外・欠落・孤児を黙っていたため、
  問題が人に指摘されるまで表面化しなかった。存在確認ではなく整合確認を毎日回す。

読み取り専用。何も変更しない。検出結果を JSON とテキストで出す。
終了コードは常に0(検出は失敗ではない)。件数は日次メールに載せる。
"""
import gzip
import html as _html
import html as _htmllib
import json
import os
import re
import glob
import subprocess
import unicodedata
import sys
from collections import defaultdict

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'scripts'))
import generate_sitemap
import playbook
import recruitlib
import visitlib
import sitelib
from sitelib import (today_jst, ADSENSE_CLIENT, VAGUE_VENUES, is_generic_image_url,
                     is_quality_image_url,
                     event_phase, is_long_run, event_days, LONG_RUN_DAYS,
                     is_vague_venue, venue_key, venue_slug, venue_display,
                     venue_split_groups, VENUE_ROMAJI, VENUE_ROMAJI_MIN_EVENTS, VENUE_SLUG_REDIRECTS,
                     tag_slug, region_slug, pref_slug, DESC_MIN_CHARS,
                     is_recent_past, event_span, PAST_KEEP_MAX,
                     is_upcoming, compact_date, DESC_PROTECT_DAYS,
                     is_cancelled, find_month_days, find_year_month_days,
                     event_month_days, UPDATE_IMPORTANT,
                     UPDATE_IMPORTANT_DAYS)

# events.json で使ってよいキー。どのスクリプトも読まないキーが混ざると、
# 値が入っているのにどこにも出ない(2026-08-11に organizerUrl / urlCheckOk /
# _htmlName の3種を検出)。フィールド名の打ち間違いもここで止まる。
# 追加するときは、そのキーを読む側のコードを先に書くこと。
KNOWN_EVENT_FIELDS = {
    'slug', 'name', 'date', 'dateEnd', 'dateDisplay', 'time',
    'location', 'venue', 'mapQuery', 'access', 'prefecture', 'region',
    'description', 'tags', 'status', 'eventStatus', 'admission',
    'url', 'sourceUrl', 'imageUrl', 'instagramUrl', 'instagramPostId',
    'organizer', 'organizerIg', 'recurring', 'autoDateUpdate',
    'addedDate', 'updatedAt', 'enrichedAt', 'dataSource',
    # 中止・延期の回。読むのは sitelib.is_cancelled と
    # build-detail-pages.make_cancel_notice(2026-09-08)
    'cancelledOn', 'cancelReason', 'cancelNoticeUrl',
    # 自サイトに置いたアイキャッチの取得元(2026-09-08)。
    # 読むのは scripts/fetch-event-images.py と詳細ページの出所表示
    'imageSource',
    # その回で植物そのものを売るか(2026-09-21)。false のときだけ書く。
    # 読むのは build-detail-pages.make_affiliate_block で、
    # 「株を持ち帰る前に揃えるもの」の枠を出さないために使う。
    # artworkShows の改定で、植物を売らない作品展が載るようになった
    'plantSale',
    # 同じ会場・同じ日に並べて開く別の主催の回(2026-10-10)。読むのは
    # audit.duplicate_venue_date で、書いた組だけを二重掲載の疑いから外す
    'coexistsWith',
    # 他所での呼び名(2026-09-24)。読むのは coverage-sweep.py の照合で、
    # 主催の表記(PLNTS RIDE)とアグリゲータの表記(Plants Ride)が違う回を掲載済みと判定する
    'aliases',
    # 主催の Instagram が無いと確かめた回(2026-10-24)。true のときだけ書く。
    # 読むのは sitelib.organizer_ig_resolved で、監査 organizer_ig_unknown がその回を外す
    'organizerIgNone',
    # 日程を変えた回の当初の開始日(2026-10-25)。eventStatus=rescheduled と組で書く。
    # 読むのは sitelib.previous_start_date(詳細頁の JSON-LD previousStartDate と
    # 「日程が変わりました」の告知)と、audit の slug_date_mismatch / desc_date_mismatch
    'previousStartDate',
    # 出店者の募集(2026-12-31)。読み方と書き方は recruitlib.py。/recruit/ と回の頁の「出店」の行に出る
    'recruit',
    # 当日の案内と、概要の2段落目(2026-12-31)。書き方は visitlib.py。回の頁の「当日の案内」と概要に出る
    'visit', 'detail',
}


def rp(*a):
    return os.path.join(REPO, *a)


def _slurp(path):
    """読めなければ空文字。生成物の有無で検査が落ちないようにする。"""
    try:
        with open(path, encoding='utf-8') as _f:
            return _f.read()
    except OSError:
        return ''


def load_json(path, default=None):
    try:
        with open(rp(path), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default if default is not None else {}


def main():
    events = load_json('events.json', [])
    findings = {}

    # severity='urgent' は日次メールに出す。'info' は参考行にまとめる。
    # health.yml 側に項目名をハードコードすると、検査を追加するたびに
    # ワークフローの編集が必要になり改善が止まるため移した(2026-08-10)。
    def add(key, title, items, note='', severity='urgent'):
        """検査結果を1件登録する。

        severity の使い分け:
          urgent … 壊れている。直すまで毎日報告する
          info   … 直せる負債。減らすべきで、ゼロにできる
          metric … 観測値。構造上ゼロにならないので「減らす対象」に混ぜない
                   (新規イベントは必ず画像なしで入る、終了済みの出典なしは改善しない等)
        metric を info に混ぜると一覧が常に埋まり、読み手が一覧全体を無視するようになる。
        """
        findings[key] = {'title': title, 'count': len(items),
                         'items': items[:40], 'note': note,
                         'severity': severity}

    slugs = [e.get('slug') for e in events]
    slug_set = set(slugs)

    # 1. slug重複
    dup = sorted({s for s in slugs if slugs.count(s) > 1})
    add('duplicate_slugs', 'events.json内のslug重複', dup)

    # 2. 同名同日で別slug(実質重複掲載)
    seen = defaultdict(list)
    for e in events:
        k = ((e.get('name') or '').strip(), e.get('date') or '')
        if k[0] and k[1]:
            seen[k].append(e.get('slug'))
    add('duplicate_name_date', '同名・同日で別slug(二重掲載の疑い)',
        [f'{n} {d}: ' + ', '.join(v) for (n, d), v in seen.items() if len(v) > 1])

    # 2b. 同日・同会場で名前だけ違う二重掲載。2 の完全一致では
    #     「Plants garage market 2026」と「Plants garage market 2026 -SPRING & SUMMER-」
    #     のような表記ゆれを拾えず、同一回が2ページ生まれていた(2026-08-10に検出)。
    #     会場は記号と括弧内の地名を落として比較する。会場が同じで日付も同じなら
    #     別イベントである可能性は低い。
    def _venue_key(e):
        v = (e.get('location') or e.get('venue') or '').strip()
        v = re.sub(r'<[^>]+>', ' ', v)
        v = re.sub(r'[（(].*?[)）]', '', v)
        v = re.sub(r'[\s　・\-—〜~]', '', v)
        return v

    # 会場名の粒度が違うだけの同一回も拾う(2026-08-11に検出)。
    # 「京セラドーム大阪」と「京セラドーム大阪スカイホール」は完全一致では別会場に見える。
    # 誤検出を防ぐため、短いほう(=接頭辞側)が6文字以上で、かつ
    # 「東京都内」「岐阜県内」のような広域指定でないときだけ同一とみなす。
    _vague = is_vague_venue

    def _src_host(slug):
        for e in events:
            if e.get('slug') != slug:
                continue
            u = (e.get('sourceUrl') or e.get('url') or '').strip()
            m = re.match(r'https?://([^/]+)', u)
            return (m.group(1).lower().removeprefix('www.') if m else '')
        return ''

    def _same_source_host(slugs_a, slugs_b):
        ha = {h for h in (_src_host(s) for s in slugs_a) if h}
        hb = {h for h in (_src_host(s) for s in slugs_b) if h}
        return bool(ha & hb)

    seen_vd = defaultdict(list)
    for e in events:
        vk = _venue_key(e)
        d = e.get('date') or ''
        if vk and d and not _vague(vk):
            seen_vd[(vk, d)].append(e.get('slug'))
    # 同じ会場・同じ日に別の主催が並べて開く回(2026-10-10)。坪井健樹園の 11/1 は
    # FELICITA の『ビザールプランツ 名古屋ノ陣』と、隣の屋外駐車場でディッキアの
    # 『DYCKIA EVENT NEEDLES』が同時に開かれ、主催も告知も別。名称で区別できていても
    # この検査は (会場, 日付) で束ねるので必ず鳴る。片方の回に coexistsWith=<相手のslug>
    # (文字列か配列)を書いて明示したときだけ外す。見送り側の coexistsWith と同じ逃げ道で、
    # 書かない限り従来どおり鳴る。
    _coexist = sitelib.coexisting_pairs(events)

    def _all_coexist(_slugs):
        _ss = sorted(set(_slugs))
        return len(_ss) > 1 and all(frozenset((_ss[i], _ss[j])) in _coexist
                                    for i in range(len(_ss)) for j in range(i + 1, len(_ss)))

    dup_vd = sorted(f"{k[1]} {k[0]}: {' / '.join(sorted(v))}"
                    for k, v in seen_vd.items() if len(v) > 1 and not _all_coexist(v))

    by_date_v = defaultdict(list)
    for (vk, d), slugs_v in seen_vd.items():
        by_date_v[d].append((vk, slugs_v))
    for d, lst in by_date_v.items():
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                a, b = lst[i], lst[j]
                short, long_ = sorted((a[0], b[0]), key=len)
                # 長い側が「ホール」「館」「階」などの下位区画を足しているだけの場合は
                # 同一建物内の別会場なので二重掲載ではない(2026-08-10 誤検知対応)。
                # 例: 京セラドーム大阪 と 京セラドーム大阪スカイホール は別イベント
                suffix = long_[len(short):] if long_.startswith(short) else ''
                import re as _re_sub
                # ただし**両者の出典が同じホストなら除外しない**(2026-09-12)。
                # 下位区画の除外は「同じ建物の別ホールで別イベント」を通すため
                # だが、出典まで同じなら同じ主催の同じ告知頁を指しており、
                # 別イベントである説明が立たない。
                # 実例: border-break-6th-2026(京セラドーム大阪 スカイホール) と
                # tenkaichi-2026(京セラドーム大阪) が同日・同出典 no1plantae.com。
                # BORDER BREAK!! は 天下一植物界 に改称した同じ回で、
                # この除外に隠れて duplicate_venue_date からは見えていなかった
                # (duplicate_event_same_source だけが拾っていた)。
                if suffix and _re_sub.search(
                        r'ホール|会館|館|階|[0-9]+F|催事場|広場|会議室|展示場|棟|ルーム|コート|アリーナ',
                        suffix) and not _same_source_host(a[1], b[1]):
                    continue
                if len(short) < 6 or not long_.startswith(short):
                    continue
                if _all_coexist(a[1] + b[1]):
                    continue
                dup_vd.append(f"{d} {short} ⊂ {long_}: "
                              + ' / '.join(sorted(a[1] + b[1])))
    dup_vd = sorted(set(dup_vd))
    add('duplicate_venue_date', '同日・同会場で別slug(名称の表記ゆれによる二重掲載の疑い)',
        dup_vd,
        '同一回なら片方を削除し、残す側に一次情報を寄せる。'
        '本当に同会場で別イベントなら名称で区別できるようにする')

    # 2c. 同じシリーズの回で名称の表記が割れている(2026-10-13)。
    #     多肉だョ！全員集合 は 10-10〜12、とっとり花回廊・第15回 金沢が「だヨ」、第17回 津山・第18回 福山が「だョ」だった。
    #     NFKC は小書きの仮名を畳まないので normalize_series_name のキーが割れ、とっとり花回廊 の頁の
    #     「このイベントの開催履歴・関連回」に開催予定の 津山・福山 が出ていなかった(10-12 の版の頁で確認)。
    #     二重掲載の検査は同日・同会場の組しか見ず、名前の書き分けはどこも見ていなかった。event-monitor が
    #     目で見つけて 10-11・12 のレポートの「未対応」に書き、10-13 に agave-event-update が主催の表記に揃えた。
    #     規則は sitelib.series_name_variants(仮名の書き分けだけを畳んだキーで束ね、元のキーが2つ以上あれば出す)。
    #     03-26〜10-13 の events.json 162版に当てて、出たのはこの1組の3版だけ(誤検知0)。自己テストを毎回走らせる。
    _sv_bad = []
    for _lk, _groups in sitelib.series_name_variants(events):
        _sv_bad.append(' / '.join(sorted(_groups)) + ': ' + ' | '.join(
            f"「{_g[0][1]}」 " + ', '.join(_sl for _sl, _nm in _g)
            for _k, _g in sorted(_groups.items())))
    for _bad in sitelib._self_test_series_name_variants():
        _sv_bad.append(f'自己テスト失敗(sitelib._self_test_series_name_variants): {_bad}')
    add('series_name_variant', '同じシリーズの回で名称の表記が割れている(小書き・ひらがな/カタカナ・長音の書き分け)',
        sorted(_sv_bad),
        '主催の告知の表記に揃え、使わなくなった表記は aliases に残す。'
        '割れたままだと詳細頁の開催履歴(series_events)・近隣イベントの同シリーズ除外・'
        'watch-sources の次回待ちシリーズがキーごとに分かれる。'
        '本当に別のイベントなら名前で区別が付くようにする')

    # 2d. 同じ主催(organizerIg)の回で主催名が記号・空白・括弧の併記だけ違う。規則は sitelib.organizer_name_variants。
    _onv = [f"@{_h}: " + ' | '.join(f"「{_n}」 " + ', '.join(_sl) for _n, _sl in sorted(_g.items()))
            for _h, _g in sitelib.organizer_name_variants(events)]
    _onv += [f'自己テスト失敗(sitelib._self_test_organizer_name_variants): {_b}'
             for _b in sitelib._self_test_organizer_name_variants()]
    add('organizer_name_variant', '同じ主催の回で主催名の表記が割れている(記号・空白・括弧の併記)',
        _onv,
        '主催の告知か最新の回の表記に揃え、直した回の updatedAt を今日にする。主催の頁(/organizer/<handle>/)の題名は最多の表記を採るため、'
        '割れていると題名が回の追加で入れ替わり、回の頁の主催欄も揃わない')

    # 3. 詳細ページの孤児と欠落
    files = {os.path.basename(f)[:-5] for f in glob.glob(rp('events', '*.html'))}
    add('orphan_detail_pages', 'events.jsonに無いのに残っている詳細ページ',
        sorted(files - slug_set))
    add('missing_detail_pages', 'events.jsonにあるのに詳細ページが無い',
        sorted(slug_set - files))

    # 4. sitemapの整合
    sm = ''
    try:
        with open(rp('sitemap.xml'), encoding='utf-8') as f:
            sm = f.read()
    except OSError:
        pass
    sm_urls = re.findall(r'<loc>\s*([^<\s]+)\s*</loc>', sm)
    bad_sm = []
    for u in sm_urls:
        path = re.sub(r'^https?://[^/]+/?', '', u)
        if not path:
            continue
        local = rp(path if path.endswith('.html') else os.path.join(path, 'index.html'))
        if not os.path.exists(local):
            bad_sm.append(path)
    add('sitemap_dead_entries', 'sitemapに載っているがファイルが存在しないURL', sorted(bad_sm))

    # 4b. sitemapに noindex 頁が載っていないか(生成順の崩れの検出)。
    #     health.yml の image health ステップは build-detail-pages.py と sync-index-cards.py
    #     だけを再実行して sitemap を作り直さない。終了30日超に入った回が noindex になっても
    #     sitemap には翌朝の daily.yml まで載り続ける(2026-08-04 に4件で発生)。
    #     build-all.sh 経由なら常に0。単独実行したときだけ意味を持つ検査。
    noindexed = []
    for _m in ('events-meta.json', 'landing-meta.json'):
        _d = load_json(rp('scripts', _m), {}) or {}
        noindexed += list(_d.get('noindex') or [])
    _ni = set(noindexed)
    sm_ni = []
    for u in sm_urls:
        path = re.sub(r'^https?://[^/]+/?', '', u)
        base = os.path.basename(path)[:-5] if path.endswith('.html') else path.strip('/')
        if base in _ni or path.strip('/') in _ni:
            sm_ni.append(path)
    add('sitemap_noindex_listed', 'noindexの頁がsitemapに載っている(sitemap再生成の漏れ)',
        sorted(set(sm_ni)),
        '詳細頁を作り直したら scripts/generate_sitemap.py も回す')

    # 5. rejected-eventsとevents.jsonの矛盾。
    #     旧実装は「見送りの key が掲載 slug の部分文字列か」だけを見ていた。
    #     key は見送りを決めた日に手で付け、slug は掲載する日に別途手で付けるので、
    #     同じ回でも綴りが揃うことはまず無い。実際 2026-09-05 に見つかった3組は
    #     taniku-torai-ki-ryuo-2026-09 / taniku-toraiki-ryuoh-2026-09、
    #     gardens-umekita-2nd-anniversary-2026 / gardens-umekita-2nd-anniv-2026-09 のように
    #     どれも部分文字列にならず、**壊れていても常に0を返す検査**だった。
    #     照合は key ではなく eventDate + 名前/会場で行う。見送りの name は
    #     「イベント名 (日付 会場)」の形なので、掲載側の名前と会場のどちらかが
    #     この文字列に現れれば同じ回の疑いがある。
    #     同じ会期・同じ会場で併催される別イベント(愿 と 叢宴 のような組)は正常に出るので、
    #     見送り側に coexistsWith=<掲載slug> を書いて明示的に除外する。
    #     逃げ道があるので0にできる。よって urgent。
    rej = load_json('rejected-events.json', {})
    rej_items = rej.get('items') or []

    # この分野で誰もが使う語。最長共通部分文字列の材料から先に抜く。
    # 残すと「ガーデン」だけで名称4字・会場4字の両方が当たり、
    # 無関係な回が一致と判定される。2026-09-23 に
    # 見送り「コーナン港北インター店…ガーデンズ」と掲載「第6回 ロビン
    # ビザールガーデン(会場ロビンガーデン)」が、共通部分「ガーデン」だけで
    # 衝突扱いになっていた。閾値を上げるのではなく、一般語を先に抜く。
    # 2026-10-05: 「ファーム」を足した。見送り「キノコリウムワークショップ
    # (グリーンファーム金沢本店)」と掲載「多肉植物即売会(ポケットファームどきどき
    # 茨城町店)」が、同じ日に「ファーム」の4字だけで名称・会場の両方に当たった。
    # 掲載536件から作った見送りの自己一致は1件も落ちないことを確かめてある。
    _GENERIC_RE = re.compile(
        '多肉植物|観葉植物|塊根植物|珍奇植物|ビザールプランツ|ビザール|プランツ'
        '|ガーデンズ|ガーデン|マルシェ|フェスティバル|フェスタ|フェス'
        '|即売会|展示会|販売会|イベント|サボテン|アガベ|植物'
        '|botanical|plants|plant|garden|marche|market|popup|pop-?up|fes(?:ta|tival)?'
        '|パーク|ファーム|farm|センター|ストア|ショップ|店')

    def _rnorm(x):
        x = unicodedata.normalize('NFKC', x or '').lower()
        # 数字は落とす。見送り側の name は「(2026-09-06 会場)」の形で日付を含むので、
        # 残すと年や日付が共通部分として拾われ、無関係な回が一致してしまう
        x = re.sub(r'[0-9]+', '', x)
        x = re.sub(r'[\s\u3000!！?？「」『』()（）\"\'\-–—〜~・･./、,]+', '', x)
        return _GENERIC_RE.sub('', x)

    def _lcs_len(a, b):
        """最長共通部分列ではなく最長共通「部分文字列」の長さ。"""
        if not a or not b:
            return 0
        prev = [0] * (len(b) + 1)
        best = 0
        for ca in a:
            cur = [0] * (len(b) + 1)
            for j, cb in enumerate(b, 1):
                if ca == cb:
                    cur[j] = prev[j - 1] + 1
                    if cur[j] > best:
                        best = cur[j]
            prev = cur
        return best

    _ev_by_date = defaultdict(list)
    for _e in events:
        if _e.get('date'):
            _ev_by_date[_e['date']].append(_e)

    # 見送り側の name は「(開催日 会場・都道府県…)」の形で書く約束なので、
    # たいてい県名が入っている(2026-09-15 時点で62件中48件)。
    # **同じ日に別の県でやっている回は同じ回ではない。**
    # 下の共通部分文字列だけで見ると、この分野に頻出する語が
    # 名称と会場の両方に入っただけで一致する。実際 2026-09-15 に
    # 見送り「GOLDEN TIME vol.8 (… GREEN FEEL・福島県福島市)」が
    # 掲載「TRILLGREEN SPECIAL EVENT SILVER WEEKEND」(山形県米沢市)と
    # **green の5文字だけで**一致した。閾値を上げると本物を落とすので、
    # 語の長さではなく「開催地が違う」で外す。
    _PREF_RE = re.compile(r'(北海道|東京都|京都府|大阪府|[^\s（）()]{2,3}県)')

    def _rej_pref(name):
        m = _PREF_RE.search(name or '')
        if not m:
            return ''
        return m.group(1).replace('県', '').replace('都', '') \
                         .replace('府', '') or m.group(1)

    conflict = []
    for r in rej_items:
        d = r.get('eventDate')
        if not d:
            continue
        rn = _rnorm(r.get('name'))
        if not rn:
            continue
        rpref = _rej_pref(r.get('name'))
        ok = r.get('coexistsWith')
        ok = {ok} if isinstance(ok, str) else set(ok or [])
        for e in _ev_by_date.get(d, []):
            slug = e.get('slug') or ''
            if slug in ok:
                continue
            # 包含では照合できない。掲載側の正式名称のほうが長いことも、
            # 会場名に「道の駅」のような接頭辞が付くこともあるため、
            # どちら向きにも効く最長共通部分文字列で見る。
            # ただし閾値4の一致だけを根拠にすると、この分野の一般語
            # (植物 / 多肉植物 / プランツ / マルシェ / popup / plants / ーパーク)が
            # 必ず引っかかって誤検知だらけになる(実測で7件)。
            # そこで名称と会場の2つが同時に当たった場合か、
            # 名称だけで8字以上の共通部分がある場合に限る。
            # 開催地が分かっていて違うなら、名前が似ていても別の回
            epref = (e.get('prefecture') or '').strip()
            if rpref and epref and rpref != epref:
                continue
            ven = (e.get('venue') or '').strip()
            if not ven:
                ven = re.split(r'[（(]', e.get('location') or '')[0]
            n_lcs = _lcs_len(rn, _rnorm(e.get('name')))
            v_lcs = _lcs_len(rn, _rnorm(ven)) if ven else 0
            hit = None
            if n_lcs >= 8:
                hit = f'名称「{e.get("name")}」'
            elif n_lcs >= 4 and v_lcs >= 4:
                hit = f'名称「{e.get("name")}」と会場「{ven}」'
            if hit:
                conflict.append(
                    f"{d}: 見送り {r.get('key')} と掲載 {slug} が{hit}で一致")
    add('rejected_but_listed', '見送り記録があるのに掲載されているイベント',
        sorted(set(conflict)),
        '同じ回なら見送り記録のほうを消す(掲載が正しいと判断し直した結果なので、'
        '見送りを残すと revisit の期限切れが誤って鳴り、判断の履歴も二重になる)。'
        '同じ会期・会場で併催される別イベントなら、見送り側に '
        'coexistsWith=<掲載slug> を書いて除外する')

    # 6. ウォッチ対象に載らない回
    watch = load_json('watch-sources.json', {})
    add('unresolved_ig_handles', 'IGのURLはあるが主催者ハンドルが取れずウォッチ対象外',
        [u.get('slug') for u in (watch.get('unresolvedIgHandles') or [])],
        'organizerIg を入れれば解消する')

    # 6b. 開催前なのに主催の IG が分からない回(2026-10-24 追加、10-31 に全期間へ)。
    # 当日・前日の中止は主催の IG にしか出ないことが多いが、ig-organizer-watch が読むのは
    # organizerIg と watch-sources のアカウントだけ。出典が Web の回は organizerIg が空のまま載りやすい。
    # ROOTS MARKET(10/25 稲毛)は出典が公園の告知頁で、主催 @vivi_succulent の前日の中止告知
    # (強風)を、目崎が出店者の投稿を見せるまで拾えなかった。
    # はじめは「7日以内に始まる回」だけを見ていた。それだと掲載から開催の1週間前まで誰も主催を
    # 調べず、1件ずつ直前に鳴る(10-31 のボタニカルライフは 9-12 に載せた回で、出典頁に主催の
    # IG が無く、ブラウザの要る調べものが開催の7日前に回ってきた)。開催前の回すべてを見て、
    # 載せた翌日に鳴らす。その日に11件あったのを埋めて 0 にした
    _org_unknown = []
    for e in events:
        # 会期の長い展示(叢の個展・伊豆シャボテンの品評会など)は途中の中止がまず無いので外す
        if (sitelib.organizer_ig_resolved(e) or is_cancelled(e)
                or is_long_run(e) or event_phase(e) not in ('upcoming', 'ongoing')):
            continue
        _s6 = event_span(e)[0] or ''
        _org_unknown.append(f"{e.get('slug')} ({_s6 or '日付なし'}) 主催={e.get('organizer') or '?'}")
    # Markdown の強調がそのまま頁に出ていないか(2026-10-24 追加)。頁・JSON-LD・フィードは
    # 説明文を文字のまま出すので、** は記号のまま読者に見える。one-love-sano-2026 の
    # 中止の説明文に 09-22 から出ていて、10-24 の ROOTS MARKET はそれを手本に写した
    _md = [f"{e.get('slug')}: {k}" for e in events for k, v in e.items()
           if isinstance(v, str) and '**' in v]
    add('markdown_in_event_text', 'events.json の文に Markdown の ** が入っている(頁に記号のまま出る)',
        sorted(_md), '強調は使えない。** を消す', severity='urgent')

    add('organizer_ig_unknown', '開催前なのに主催のIGが分からない回(中止の告知を拾えない)',
        sorted(_org_unknown, key=lambda s: (s.split('(')[1] if '(' in s else '', s)),
        '主催の Instagram を調べて organizerIg を入れる(主催の名前・出店者の投稿の「主催 @…」が手がかり)。'
        '無いと確かめた回は organizerIgNone: true を書く',
        severity='urgent')

    # organizerIg の書式(2026-10-31)。ウォッチは handle だけを引く。@付き・URL・空白入りを書くと
    # 見張りが黙って外れる(ハンドルが取れず「主催のIGが分からない」とも出ない)。
    _org_ig_bad = [f"{e.get('slug')}: {e.get('organizerIg')}" for e in events
                   if e.get('organizerIg')
                   and not re.fullmatch(r'[A-Za-z0-9_.]{1,30}', str(e.get('organizerIg')))]
    add('organizer_ig_format', 'organizerIg が handle の形でない(@・URL・空白入り。見張りが外れる)',
        sorted(_org_ig_bad), '@ や https://instagram.com/ を外し、handle だけにする', severity='urgent')

    # 同じシリーズの他の回は主催の IG を持つのに、この回だけ organizerIg が無い。
    # 主催の頁(sitelib.organizer_pages)は organizerIg で束ねるので、その回が頁の実績から漏れる。
    # url / sourceUrl が別の handle のプロフィールを指す回は主催が別かもしれないので数えず、件数だけ出す
    _sib = {}
    for e in events:
        _k = sitelib.normalize_series_name(e.get('name') or '')
        if len(_k) >= 4:
            _sib.setdefault(_k, []).append(e)
    _ser_ig_miss, _ser_ig_conflict = [], []
    for _k, _evs in _sib.items():
        _hs = {sitelib.organizer_key(e) for e in _evs} - {''}
        if len(_hs) != 1:
            continue
        _h = next(iter(_hs))
        for e in _evs:
            if sitelib.organizer_key(e) or e.get('organizerIgNone') is True:
                continue
            _other = sitelib.organizer_ig_handles(e) - {_h}
            if _other:
                _ser_ig_conflict.append(f"{e.get('slug')} ({e.get('date')}): 出典は @{'/@'.join(sorted(_other))}、"
                                        f"同じシリーズの回は @{_h}")
                continue
            _ser_ig_miss.append(f"{e.get('slug')} ({e.get('date')}): 同じシリーズの回は @{_h}")
    add('series_organizer_ig_missing', '同じシリーズの他の回に主催のIGがあるのに、この回だけ organizerIg が無い(主催の頁から漏れる)',
        sorted(_ser_ig_miss), 'organizerIg にシリーズの handle を入れ、updatedAt を今日にする', severity='info')
    # 上の母集団から外した回。シリーズの主催の handle が回ごとに割れ、主催の頁と見張りが別々になる
    add('series_organizer_ig_conflict', '同じシリーズの回で、主催のIGと別の handle を出典にした回がある(主催の頁と見張りが割れる)',
        sorted(_ser_ig_conflict),
        '主催の告知でどちらが主催のアカウントかを確かめ、organizerIg を入れる。'
        '別の主催の催しなら名前で区別が付くようにする', severity='info')

    # 7. 薄い判定(noindex かつ収益枠なし)
    def is_thin(e):
        d = e.get('description') or ''
        has_src = bool((e.get('url') or '').strip()) or bool((e.get('sourceUrl') or '').strip())
        subs = (bool((e.get('time') or '').strip()) or bool((e.get('imageUrl') or '').strip())
                or len(d) >= DESC_MIN_CHARS)
        return not (has_src and subs)

    # 薄い判定を「直すべきもの」と「アーカイブとして許容するもの」に分ける。
    # 終了済みで出典もない回は、noindexで検索に出ず広告も出ないアーカイブであり、
    # 裏取りできない=誤りではない。全件を毎日警告すると監査が無視されるようになる。
    today_s = os.environ.get('AUDIT_TODAY') or today_jst()

    def has_src(e):
        return bool((e.get('url') or '').strip()) or bool((e.get('sourceUrl') or '').strip())

    def is_future(e):
        return (e.get('dateEnd') or e.get('date') or '') >= today_s

    thin_all = [e for e in events if is_thin(e)]
    # 出典ありの薄い回を、開催予定と終了済みで分ける。
    # 終了30日超は noindex で検索に出ないので、説明文を伸ばしても読む人がいない。
    # 混ぜて info にしていたため「34件の負債」に見えていたが、
    # 2026-08-24時点で34件すべてが終了30日超だった。減らす対象は開催予定だけ。
    add('thin_fixable', f'薄い判定で開催予定(出典あり・説明文を{DESC_MIN_CHARS}字以上にすれば解消)',
        sorted(f"{e['slug']}({len((e.get('description') or '').strip())}字)"
               for e in thin_all if has_src(e) and is_future(e)),
        '一次情報から出店数・扱う植物のジャンル・企画を足す。'
        '日時と会場はスペック表に出ているので説明文に繰り返さない', severity='info')
    add('thin_past_with_source', '薄い判定で終了済み(出典あり)',
        sorted(f"{e['slug']}({len((e.get('description') or '').strip())}字)"
               for e in thin_all if has_src(e) and not is_future(e)),
        '終了30日超は noindex。伸ばしても検索にも訪問者にも届かないので対応不要',
        severity='metric')
    add('thin_archived', '薄い判定のうちアーカイブ許容(終了済み・出典なし)',
        sorted(e['slug'] for e in thin_all if not has_src(e) and not is_future(e)),
        '終了済みで出典も無い回。一次情報が後から出ることはほぼ無く、'
        'noindex なので検索にも出ない。ゼロにはならない', severity='metric')
    add('thin_needs_source', '薄い判定で開催予定なのに出典がない(要対処)',
        sorted(e['slug'] for e in thin_all if not has_src(e) and is_future(e)),
        '一次情報を見つけるか、見つからなければ掲載基準により削除')

    # 8. 説明文が短い開催予定
    add('short_descriptions',
        f'開催予定で説明文{DESC_MIN_CHARS}字未満(モバイルのSERPスニペットが埋まらない)',
        sorted(f"{e['slug']}({len((e.get('description') or '').strip())}字)"
               for e in events
               if is_upcoming(e, today_s)
               and len((e.get('description') or '').strip()) < DESC_MIN_CHARS), severity='info')

    # 8b. サムネイルの無い開催予定
    # トップと一覧のカードが「NO IMAGE」になる。weekly-enrichment の
    # backfill-images.py が効いているかは、この件数が週ごとに減るかでしか分からない。
    # 常時0にはならないので info。(2026-08-18 追加。追加時 61/77件)
    # 「画像がある件数」も残す。無い件数だけを見ていると、
    # 画像が一斉に消えた(減る)のとイベントが追加された(増える)のが
    # 同じ向き・同じ大きさに見えて区別できない(2026-08-24に検証して判明)。
    # ただし **開催予定に限った「ある件数」は、減ったからといって消失ではない。**
    # 暦が進めば画像を持つ回が past に落ちるだけで減る(2026-09-01に判明)。
    # 実測: 08-30 の 33 → 08-31 の 30 は imageUrl の削除ゼロで、
    # 8/31 に終わった3件が upcoming から外れただけだった。
    # 今日の events.json をそのまま先送りすると 9/28 に 13、10/26 に 4 まで
    # 落ちる。画像は1枚も失われていない。
    # 「追加では減らない」は正しいが、「減ったら消失」は成り立たない。
    # 母数は sitelib.is_upcoming で数える。`status == 'upcoming'` を素で書くと
    # **中止の回が開催予定に混ざる**(2026-09-16 実測: collect-plants-2026-09 が
    # eventStatus=cancelled のまま status=upcoming で残っており、
    # upcoming_with_image 116 + upcoming_no_image 56 = 172 が母数 171 と1件ずれていた)。
    # js_badge_counts_cancelled が JS に対して禁じているのと同じ誤りを、
    # 監査自身がメトリクスでやっていた。単一情報源は sitelib(docstring 参照)。
    add('upcoming_with_image', '開催予定でimageUrlがある',
        sorted(e['slug'] for e in events
               if is_upcoming(e, today_s) and (e.get('imageUrl') or '').strip()),
        '開催予定の母数と一緒に暦で減る。消失の検出は event_image_lost が行う',
        severity='metric')

    # 消失を見たいなら、暦で動かない母集団で数える。
    # 全件の「imageUrl がある件数」は、追加でも暦でも減らない。
    # 減るのは (1) imageUrl を消した (2) イベントごと消した の2つだけで、
    # (2) は event_set_shrunk が別に見ている。
    add('events_with_image', 'imageUrlがある全イベント',
        sorted(e['slug'] for e in events if (e.get('imageUrl') or '').strip()),
        '暦では減らない。減ったぶんは imageUrl の削除かイベントの削除',
        severity='metric')
    # eyecatch_backlog と metric_moved も同じ集合を読む。定義はここ1か所
    _up_noimg = [e for e in events
                 if is_upcoming(e, today_s) and not (e.get('imageUrl') or '').strip()]
    add('upcoming_no_image', '開催予定でimageUrlが無い',
        sorted(e['slug'] for e in _up_noimg),
        '新規イベントは必ず画像なしで入るので、この件数はゼロにならない。'
        'カード側は県名と開催日を出す枠になっており(2026-08-24)、'
        '画像が無いこと自体は表示の不具合ではない。'
        '出典が og:image を出しているのに拾えていないなら backfill-images.py 側の問題',
        severity='metric')

    # 9. status と日付の矛盾
    today = os.environ.get('AUDIT_TODAY') or today_jst()
    mism = []
    for e in events:
        end = e.get('dateEnd') or e.get('date') or ''
        st = e.get('status')
        if not end:
            continue
        if end < today and st == 'upcoming':
            mism.append(f"{e['slug']}: 終了済みだが status=upcoming")
        if end >= today and st == 'past':
            mism.append(f"{e['slug']}: 未来だが status=past")
    add('status_date_mismatch', 'statusと日付の矛盾', sorted(mism))

    # 9b. dateDisplay の書式が sitelib.compact_date と違う
    #     (ランディング/RSSは dateDisplay をそのまま出すため書式が割れると表示が不揃いになる)
    try:
        sys.path.insert(0, rp('scripts'))
        from sitelib import compact_date as _cd
        dd_bad = []
        for e in events:
            dd = (e.get('dateDisplay') or '').strip()
            if not dd or not e.get('date'):
                continue
            exp = _cd(e)
            if dd != exp and not re.search(r'(中旬|上旬|下旬|未定|調整中|頃|予定)', dd):
                dd_bad.append(f"{e['slug']}: {dd} → {exp}")
    except ImportError:
        dd_bad = []
    add('datedisplay_format', 'dateDisplayの書式がsitelib.compact_dateと不一致',
        sorted(dd_bad), '一覧表記は sitelib.compact_date が単一情報源。曖昧表記(中旬等)は除外')

    # 9c. 説明文・timeフィールドと date/dateEnd の矛盾
    #     (自動生成ではなく人/LLMが書いた本文なので、日付欄だけ直して本文が古いまま残る事故が起きる)
    import datetime as _dt

    def _span(e):
        d = e.get('date') or ''
        if not re.match(r'^\d{4}-\d{2}-\d{2}$', d):
            return None, set()
        # 会期の (月, 日) は sitelib.event_month_days が単一情報源。
        # 同じ展開を出典の頁の照合(check-cancelled)でも使う
        return int(d[:4]), event_month_days(e)

    # 範囲外にあって当然の言及を落とす。
    # **文書単位ではなく、その日付の周辺だけを見る**(2026-09-10)。
    # 以前は説明文のどこかに1語あれば本文まるごと見逃していたので、
    # 「前回は…」と書いた回の本当の誤植が素通りしていた。逆に、
    # チケット受付開始日(ボタニカル横丁)や準備休業(ボタらいふ)のように
    # 会期外にあって当然の日付は語彙に無く、3件が urgent で鳴っていた。
    # 会期の日付そのものは告知に必ず出るので、周辺語で見るほうが precision も上がる。
    # 「10月18日に続いて再び開く」「4月5日の第1回に続き」のように、前の回の日付を続きの言い方で
    # 名指しする書き方も前回の言及(2026-11-07。MELLOW PLANTS の11月回が 10/18 の回を指していた)
    _EXCUSE_NEAR = re.compile(
        r'(予備日|延期|順延|前回|初回|第\s*1\s*回|昨年|去年|翌年|来年|同時開催|次回|に続いて|に続き|以来'
        r'|チケット|受付|発売|販売開始|予約|申込|申し込み|エントリー|募集|締切|抽選'
        r'|休業|休み|定休|臨時休|準備期間|搬入|搬出|時点|現在'
        r'|年間日程|年間予定|年間スケジュール|今後の日程|開催日程)')
    _EXCUSE_WIN = 28          # 日付の前後この文字数だけを見る
    def _date_excused(desc, md):
        """その (月,日) が本文で会期外にあって当然か。**その出現の周辺だけを見る**"""
        m, d = md
        pats = (rf'{m}\s*月\s*{d}\s*日', rf'(?<!\d){m}\s*/\s*{d}(?!\d)',
                rf'(?<!\d){m}\s*\.\s*{d}(?!\d)')
        hits = 0
        for pat in pats:
            for mt in re.finditer(pat, desc):
                hits += 1
                lo = max(0, mt.start() - _EXCUSE_WIN)
                near = desc[lo:mt.end() + _EXCUSE_WIN]
                if not _EXCUSE_NEAR.search(near):
                    return False        # 言い訳の無い出現が1つでもあれば鳴らす
        return hits > 0                 # 拾えなかった書式は従来どおり鳴らす

    desc_bad, stale_year, time_bad = [], [], []
    for e in events:
        desc = (e.get('description') or '').strip()
        year, span = _span(e)
        if not span:
            continue
        # 別年の日付を名指ししている(前年の告知文の使い回し)
        for yy, mm, dd in sorted(find_year_month_days(desc)):
            if yy != year:
                stale_year.append(f"{e['slug']}: 本文に{yy}年{mm}月{dd}日 (開催は{year}年)")
        if desc:
            # 「6月1日」「6/1(土)」「2026.6.1」を拾う。書式の一覧は
            # sitelib.find_month_days が持つ(出典頁の照合と同じ規則)
            _found = find_month_days(desc)
            # 中止の回は「8月12日に告知」のように会期外の日付を書く。
            # それを日付の誤りとして数えると、中止の説明が書けなくなる
            if is_cancelled(e):
                continue
            # 日程を変えた回は「当初10月25日の予定だったが」と当初の日付を書く(2026-10-25)。
            # 記録した当初の開始日だけを外す。記録の無い回は従来どおり鳴らし、記録を促す
            # 当初の会期は今の会期と同じ日数とみなす(延期で日数は普通変わらない)
            _prev = sitelib.previous_start_date(e)
            _span_ok = set(span)
            if _prev:
                try:
                    _n = (_dt.date.fromisoformat(e.get('dateEnd') or e['date'])
                          - _dt.date.fromisoformat(e['date'])).days
                    _pend = (_dt.date.fromisoformat(_prev) + _dt.timedelta(days=max(_n, 0))).isoformat()
                except ValueError:
                    _pend = _prev
                _span_ok |= event_month_days({'date': _prev, 'dateEnd': _pend})
            out = sorted(d for d in (_found - _span_ok) if not _date_excused(desc, d))
            if out:
                desc_bad.append(f"{e['slug']}: 本文 {'/'.join(f'{m}月{d}日' for m, d in out)} "
                                f"が {e.get('date')}〜{e.get('dateEnd') or e.get('date')} の外")
        # timeが「最終日」に言及しているのに単日
        if '最終日' in (e.get('time') or '') and (e.get('dateEnd') or e.get('date')) == e.get('date'):
            time_bad.append(f"{e['slug']}: time=\"{e.get('time')}\" だが dateEnd={e.get('dateEnd')} で単日")

    add('desc_date_mismatch', '説明文の日付が開催日の範囲外(予備日・前回言及は除外)', sorted(desc_bad),
        '本文か日付欄のどちらかが古い。一次情報で確認して直す。'
        '日程を変えた回が当初の日付を書いているなら、eventStatus を rescheduled、'
        'previousStartDate に当初の開始日を書く(その日付は外れる)')
    add('desc_stale_year', '説明文が別年の日付を名指ししている(前年の告知文の使い回し)', sorted(stale_year))
    add('time_multiday_mismatch', 'timeが複数日を示すのに dateEnd が単日', sorted(time_bad))

    # 9c-1b. 説明文が書く会期の長さ・日と date〜dateEnd が食い違う(2026-10-10)。
    #     上の desc_date_mismatch は「M月D日」が会期の外にあるかしか見ないので、
    #     日付欄の開始日だけが早められると、本文の日付は会期の中に収まったまま通る
    #     (俺のプランツ・コレクションは本文「9月19日から21日までの3日間」/ 会期 9/14〜21)。
    #     本文の「N日間」と会期の日数、「15日は…」と会期の隣の日を突き合わせる。
    #     出た5件はすべて check_date_updates.py が開始日を頁の別の日付(記事の公開日・
    #     前の記事の日付)に書き換えたもので、関門を足す前の書き込みが3件、開催日を過ぎても
    #     残っていた。規則は sitelib.description_span_mismatches。
    #     04-01〜10-10 の events.json 154日分に当てて、出たのはこの5件だけ(誤検知0)。
    _span_bad = [f'{_s}: {_m}' for _s, _m in sitelib.description_span_mismatches(events)]
    add('desc_span_mismatch', '説明文が書く会期の長さ・日と date〜dateEnd が食い違う(日付欄だけが書き換えられた疑い)',
        sorted(_span_bad),
        '出典の告知で会期を確かめ、日付欄(date / dateEnd / dateDisplay)か説明文を直す。'
        'daily の date verification が書いた日付なら、git log -G で書き換えたコミットを引いて元の値と比べる。'
        '会場ごとに分けた回は同じ organizerIg を入れれば合わせて数える')

    # 9c-1c. 説明文が会場を別の県の施設として書いている(2026-10-11)。
    #     第28回 花宇宙ドリームガーデン(兵庫県川西市・10/9〜11)の説明文が「香川県三豊市の花宇宙が開く」で、
    #     09-22 に説明文を書き足してから会期の最終日まで本番に出ていた。location / prefecture は正しく、
    #     日付・時刻・会期の長さの検査は所在地を見ないので素通りした。説明文に他県の名前が出るだけなら
    #     生産者・出店者の拠点として普通に書くので数えず、会場名に直接付いた所在地だけを見る。
    #     規則は sitelib.description_venue_place_mismatches。04-07〜10-11 の157日分で出たのはこの1件(誤検知0)。
    _vplace_bad = [f'{_s}: {_m}' for _s, _m in sitelib.description_venue_place_mismatches(events)]
    add('desc_venue_other_prefecture', '説明文が会場を別の県の施設として書いている(別の施設・別の回の所在地の混入)',
        sorted(_vplace_bad),
        '主催の告知で会場の所在地を確かめ、説明文(食い違っていれば location / prefecture)を直す。'
        '説明文を書き足すときに、名前の似た別の施設や同じ主催の別の会場の所在地を写した疑い。'
        '会場名の直前の「◯◯県◯◯市の」と直後の括弧書きだけを見るので、生産者・出店者の拠点の県はここに出ない')

    # 9c-1d. 曜日付きの日付が暦と合わない。日付か曜日のどちらかが誤り。規則は sitelib.event_weekday_mismatches
    _wd_bad = [f'{_s}: {_m}' for _s, _m in sitelib.event_weekday_mismatches(events)]
    add('weekday_mismatch', '説明文・time の曜日付きの日付が暦の曜日と食い違う',
        sorted(_wd_bad),
        '主催の告知で日付と曜日を確かめ、誤っている側を直す。日付が誤りなら date / dateEnd / dateDisplay と slug の年月も見る')

    # 9c-2. time / access のスクレイプ由来の混入。
    #       time は詳細ページ本文・FAQ・JSON-LD(構造化データ)に直行するので、
    #       誤値は検索結果にそのまま出る。access も同じ経路でFAQに入る。
    #       2026-08-04: 経路検索ウィジェットの結果が time(09:25〜09:40)と
    #       access(都営三田線 高島平…／会場は埼玉)として貼られていた事故を機に追加。
    _TIME_RANGE = re.compile(r'^\s*(\d{1,2}):(\d{2})\s*[〜~\-ー–]\s*(\d{1,2}):(\d{2})')
    time_odd = []
    for e in events:
        m = _TIME_RANGE.match(e.get('time') or '')
        if not m:
            continue
        a = int(m.group(1)) * 60 + int(m.group(2))
        b = int(m.group(3)) * 60 + int(m.group(4))
        if b < a:            # 日付をまたぐ表記(23:00〜01:00)
            b += 24 * 60
        dur = b - a
        days = 1
        if re.match(r'^\d{4}-\d{2}-\d{2}$', e.get('date') or '') and e.get('dateEnd'):
            try:
                days = (_dt.date(*map(int, e['dateEnd'].split('-')))
                        - _dt.date(*map(int, e['date'].split('-')))).days + 1
            except ValueError:
                days = 1
        if dur < 120:
            time_odd.append(f"{e['slug']}: time=\"{e.get('time')}\" は{dur}分"
                            + (f"(会期{days}日)" if days > 1 else ''))
        elif a < 6 * 60:
            # 6時前の開始(2026-10-07)。生産者の巡業の回(商業施設)に、enrich が
            # 別の商業施設の頁から 5:00〜9:00 を書いていた。
            # 幅は4時間あるので上の条件では鳴らない。掲載済み559件で6時前の開始はこの1件だけ
            time_odd.append(f"{e['slug']}: time=\"{e.get('time')}\" は{a // 60}時台の開始")
    add('time_implausible', '開催時間がありえない(幅2時間未満・6時前の開始。別データの貼り付けの疑い)',
        sorted(time_odd),
        '即売会・マルシェの実データは最短でも150分で、早い回でも7時台に始まる。'
        '経路検索・施設の営業時間の貼り付けを疑う。裏取りできなければ time を消す')

    # 9b-2. 掲載値が植物イベントの値としてありえない(入場料5,000円以上・別イベント文の混入・
    #       日付なし・無関係の有名イベントのドメイン)。規則は sitelib.content_implausible_issues。
    #       check_events.py が 2026-07-13 から check-results.json の implausible に書いていたが、
    #       読んでいたのは日次メールの「内容の異常」節だけで、09-30 のメール作り直しで節ごと
    #       落ちた。以後は**書く側だけが残り**、10-04 に入った GREEN CHAMPUROO の 5,000円
    #       (09-28 に目崎が出店料として消した値を weekly-enrichment が別の頁から戻した)と
    #       麋角植物作業室の 5,000円(貸しスペースの利用料)が3日間 check-results.json に
    #       出たまま本番に載っていた(2026-10-07 に検出)。
    #       監査に置くのは、朝のタスクが処理の入力にしているのが監査とメールだけだから。
    #       events.json に直接当てるので、直せばその場で0に戻る(check-results.json は
    #       health の回にしか作り直されない)。
    from sitelib import content_implausible_issues as _implausible
    implausible = []
    for e in events:
        _end = e.get('dateEnd') or e.get('date')
        if e.get('status') != 'upcoming' or (_end and _end < today):
            continue
        for _iss in _implausible(e):
            implausible.append(f"{e.get('slug')}: {_iss}")
    add('content_implausible', '掲載値が植物イベントの値としてありえない(別商品の価格・別イベント文の混入)',
        sorted(implausible),
        '主催の告知で確かめて直す。出典に無い値は消す(入場料の5,000円は出店料・貸しスペース料・'
        '商品価格の混入だった)。enrich が書いた値なら、出所の頁は sync-events / weekly-enrichment の'
        'ログの Found: の行で分かる')

    # 事業者・路線ごとの営業県。ここに無い事業者は判定しない(誤検出を出さないため)。
    # JRは全国なので事業者では見ず、線名だけを見る。
    _RAIL_PREFS = {
        '都営': {'東京'}, '東京メトロ': {'東京', '千葉', '埼玉'},
        '西武': {'東京', '埼玉'}, '東武': {'東京', '埼玉', '千葉', '栃木', '群馬'},
        '京王': {'東京', '神奈川'}, '小田急': {'東京', '神奈川', '静岡'},
        '東急': {'東京', '神奈川'}, '京急': {'東京', '神奈川'},
        '相鉄': {'神奈川', '東京'}, '京成': {'東京', '千葉'},
        '名鉄': {'愛知', '岐阜'}, '近鉄': {'大阪', '奈良', '京都', '三重', '愛知'},
        '南海': {'大阪', '和歌山'}, '阪急': {'大阪', '兵庫', '京都'},
        '阪神': {'大阪', '兵庫'}, '西鉄': {'福岡'},
        '東海道線': {'東京', '神奈川', '静岡', '愛知', '岐阜', '滋賀', '京都', '大阪', '兵庫'},
        '東海道本線': {'東京', '神奈川', '静岡', '愛知', '岐阜', '滋賀', '京都', '大阪', '兵庫'},
        '山手線': {'東京'}, '中央線': {'東京', '神奈川', '山梨', '長野', '岐阜', '愛知'},
        '琵琶湖線': {'滋賀'}, '環状線': {'大阪'},
    }
    access_bad = []
    for e in events:
        acc = (e.get('access') or '').strip()
        pref = (e.get('prefecture') or '').strip()
        if not acc or not pref:
            continue
        for key, prefs in _RAIL_PREFS.items():
            if key in acc and pref not in prefs:
                access_bad.append(f"{e['slug']}: access に「{key}」(営業県 "
                                  f"{'/'.join(sorted(prefs))}) だが prefecture={pref}")
    add('access_pref_mismatch', 'アクセス文の路線が開催県を通っていない(別会場の案内の貼り付け)',
        sorted(set(access_bad)),
        'access は当該会場の一次情報から書く。裏取りできなければ消す')

    # 9c-3. venue / mapQuery / location が別県の住所を名乗っていないか。
    #       venue は location より優先して詳細ページのスペック表・FAQ・JSON-LD の
    #       Place.name に入り、mapQuery は埋め込み地図の座標そのものになる。
    #       2026-08-04: 2件が同一の「岩手県花巻市松園町50」を持つなど、別ページの住所を
    #       まとめて貼った回が9件あった(静岡の道の駅に岩手の住所、北海道の回に
    #       インテックス大阪)。JSON-LD では Place.name=岩手の住所 /
    #       addressRegion=北海道 という矛盾した構造化データを出していた。
    #       「東京都府中市」から「京都府」を拾うような部分一致を避けるため、
    #       都道府県は「〜県 / 〜府 / 東京都 / 北海道」の明示形だけを見る。
    #       会場名だけの表記(インテックス大阪)は会場辞書が要るのでこの検査では拾えない。
    from sitelib import PREF_TO_REGION as _P2R
    from sitelib import VAGUE_VENUES as _VAGUE

    def _named_prefs(text):
        t = text.replace('東京都', '\x00')
        out = set()
        if '\x00' in t:
            out.add('東京')
        if '北海道' in t:
            out.add('北海道')
        for _p in _P2R:
            if _p in ('東京', '北海道'):
                continue
            if _p + '県' in t or (_p in ('大阪', '京都') and _p + '府' in t):
                out.add(_p)
        return out

    place_bad = []
    for e in events:
        pref = (e.get('prefecture') or '').strip()
        if not pref or pref == '調整中':
            continue
        for f in ('venue', 'mapQuery', 'location'):
            val = (e.get(f) or '').strip()
            if not val:
                continue
            named = _named_prefs(val)
            if named and pref not in named:
                place_bad.append(f"{e['slug']}: {f}=\"{val[:40]}\" は"
                                 f"{'/'.join(sorted(named))}の住所だが prefecture={pref}")
    add('venue_pref_mismatch', '会場・地図クエリが別県の住所になっている(別ページの貼り付け)',
        sorted(set(place_bad)),
        'venue は location より優先して表示・JSON-LDに入り、mapQuery は地図の座標になる。'
        '裏取りできなければ消して location + prefecture のフォールバックに任せる')

    # 9c-4. venue が会場名ではなく郵便番号付きの住所になっていないか。
    #       venue_pref_mismatch は県が食い違う場合しか拾えないため、同一県内で
    #       別地点の住所を貼った回(2026-08-10時点で9件)が通り抜けていた。
    #       venue は build-detail-pages.py:339 で location より優先されるので、
    #       スペック表・FAQ本文・JSON-LD の Place.name に生の住所が出る
    #       (例: code-tokyo-popup-2026-08 は大井町開催なのに「会場は東京
    #       (〒171-0022 東京都豊島区南池袋1丁目)です」と出ていた)。住所は mapQuery の役割。
    postal_venue = []
    for e in events:
        val = (e.get('venue') or '').strip()
        # 規則の本体は sitelib。書く側(enrich_events.py)も同じ関数を呼ぶ
        # (2026-09-16 まで、この検査だけが規則を持っていた)
        if sitelib.venue_is_postal_address(val):
            postal_venue.append(f"{e['slug']}: venue=\"{val[:40]}\"")
    add('venue_postal_address', 'venue が会場名でなく郵便番号付き住所(スペック表とJSON-LDに住所が出る)',
        sorted(postal_venue),
        '住所は mapQuery に置き、venue は会場名だけにする。'
        '会場名が location にあるなら venue を削除して location へフォールバックさせる')

    # 9c-4b. venue が「会場名＋住所」になっていないか。
    #        venue_postal_address は 〒 か 3桁-4桁で**始まる**値しか見ないので、
    #        施設名の後ろに括弧書きで住所を足した形は素通りしていた。
    #        2026-09-17 に okibota-spring-2026-sunshine で検出。
    #        venue="サンシャインシティ 展示ホールA（東京都豊島区東池袋3-1）" に対し
    #        location="サンシャインシティ" で、住所と会場名が逆に入っていた。
    #        venue は location より優先されるので、build 側が括弧を落とす処理を
    #        持っていなければ Place.name とスペック表に住所がそのまま出る。
    #        規則は sitelib。書く側(enrich_events.py)も同じ関数を呼ぶ。
    embedded_addr = []
    for e in events:
        val = (e.get('venue') or '').strip()
        if sitelib.venue_has_embedded_address(val):
            embedded_addr.append(f"{e['slug']}: venue=\"{val[:50]}\"")
    add('venue_embedded_address', 'venueに会場名と住所が両方入っている'
        '(JSON-LDのPlace.nameとスペック表に住所が出る)',
        sorted(embedded_addr),
        '住所は location の括弧書きと mapQuery の役割。venue は会場名だけにする')

    # 9c-4c. 値の先頭に項目名のラベルが残っている回。
    #        スクレイプした行を項目に振り分けるときラベルを剥がし忘れると、
    #        「入場料: 無料」のまま入る。詳細頁のスペック表は項目名を自前で描くので
    #        「入場料 / 入場料: 無料」と二重に出る。
    #        2026-09-17 に2件検出(gamagori… の admission、uomachi… の description)。
    #        enrich_events.py は venue についてだけ同じ剥がし処理を自前で持っていた。
    #        規則を sitelib に寄せ、書く側と見張る側が同じものを呼ぶようにした。
    #        先頭だけを見る。本文の途中の「主催: <名前>。」は読める日本語で、
    #        そこまで見ると誤検知が止まらない(2026-09-17 に実測で3件→2件に絞った)。
    label_residue = []
    for e in events:
        for f in ('name', 'description', 'venue', 'location', 'time',
                  'admission', 'access', 'organizer', 'mapQuery', 'dateDisplay'):
            val = e.get(f)
            if isinstance(val, str) and sitelib.has_field_label_prefix(val):
                label_residue.append(f"{e['slug']}: {f}=\"{val[:40]}\"")
    add('field_label_residue', '値の先頭に項目名のラベルが残っている'
        '(スペック表に項目名が二重に出る)',
        sorted(label_residue),
        'sitelib.strip_field_label で剥がす。'
        '書く側で剥がさないと、消して回っても次のエンリッチが戻す',
        severity='urgent')

    # 9c-4d. mapQuery に URL クエリの符号化残骸が残っている回。
    #        make_venue_map は mapQuery を quote() して
    #        `maps?q=<値>&output=embed` に入れる。値の `+` が空白の代わりなら
    #        quote() は `%2B` に変えるので、Google Maps はリテラルの `+` として読む。
    #        **地図の枠は出るし、何かしらの場所も出る。**存在確認では捕まらない。
    #        2026-09-18 に okibota-spring-2026-sunshine の
    #        「サンシャインシティ+展示ホールA」で検出。テンプレート化した
    #        650baa5(2026-07-xx) からずっと入っており、2か月以上ずれた地図を出していた。
    #        見るのは mapQuery だけにする。venue / name の `+` は
    #        「A+B」と読ませる書き方が正当にあり、mapQuery だけが機械の引数。
    enc_residue = []
    for e in events:
        val = (e.get('mapQuery') or '').strip()
        if val and sitelib.has_encoding_residue(val):
            enc_residue.append(f"{e['slug']}: mapQuery=\"{val[:50]}\"")
    add('map_query_encoding_residue', '地図クエリにURL符号化の残骸'
        '(+ が空白の代わり / %XX。地図が別の場所を指す)',
        sorted(enc_residue),
        'sitelib.strip_encoding_residue で空白に戻す。%XX は元の文字が分からないので'
        '出典から引き直す',
        severity='urgent')

    # 9c-4e. access に、駅名として成立しない「〜口駅」が入っている回。
    #        enrich_events の access 抽出は出典の1行を丸ごと取るので、
    #        出典が「JR大阪 中央北出口 より徒歩9分」を字詰めの都合で詰めて
    #        書いていると「JR大阪中央北出口駅より」のまま入る。
    #        2026-09-18 に gardens-umekita-2nd-anniv-2026-09 で検出。
    #        出典は会場公式(= 一次情報)で、**出典が正しいことは値が正しいことを保証しない。**
    #        「川口駅」「山口駅」は方角でも出口でもないので掛からない。
    #        「浅草駅北口から」も駅の後ろに口が来る正しい語順なので掛からない。
    bad_station = []
    for e in events:
        val = (e.get('access') or '').strip()
        if val and sitelib.access_has_malformed_station(val):
            bad_station.append(f"{e['slug']}: access=\"{val[:50]}\"")
    add('access_malformed_station', 'アクセス文の駅名が「〜口駅」になっている'
        '(出口名と駅名がつながった形。その駅は存在しない)',
        sorted(bad_station),
        '裏取りできない出口名は落として駅名だけ残す。'
        '書く側で落とさないと、消しても次のエンリッチが同じ行を戻す',
        severity='urgent')

    # 9c-5. venue / mapQuery が「会場名」として成立していないもの。
    #       venue は location より優先して スペック表・FAQ・JSON-LD の Place.name に入り、
    #       mapQuery は埋め込み地図の検索語そのものになる。したがってここに会場名以外が
    #       入ると、地図が県全体や無関係な語を指し、構造化データの Place.name が
    #       会場でなくなる。venue_postal_address は 〒 始まりしか見ないため素通りしていた。
    #       2026-08-12 に検出した実例:
    #         - venue=mapQuery="愛知県" (location に「すいとぴあ江南」があるのに未使用)。
    #           地図は県全体を指し、JSON-LD は Place.name="愛知県" を出していた。9件
    #         - venue=mapQuery="6月10日（水）～" (hankyu-green-expo-2026)。
    #           日付をスクレイプして会場欄に貼った回。地図が日付文字列を検索していた
    #         - venue=mapQuery="B1F 1番地　マルチスクエア前"。建物名を欠く館内スポットのみ
    _PREF_SUFFIXED = {p + '都' if p == '東京' else
                      p + '府' if p in ('大阪', '京都') else
                      p if p == '北海道' else p + '県'
                      for p in _P2R}
    place_bad2 = []
    for e in events:
        for f in ('venue', 'mapQuery', 'location'):
            val = (e.get(f) or '').strip()
            if not val:
                continue
            # (a) venue / mapQuery が都道府県名だけ。venue は JSON-LD の Place.name に
            #     そのまま入り、mapQuery は地図の検索語になるので、県名だけだと
            #     地図が県全体を指し構造化データの会場名が県名になる。
            #     location は会場が本当に分からない回の置き場なので対象外
            #     (sitelib.VAGUE_VENUES 側で「記録なし」表示に落ちる)。
            if f != 'location' and (val in _PREF_SUFFIXED or val in _P2R):
                place_bad2.append(
                    f"{e['slug']}: {f}=\"{val}\" は都道府県名だけで会場名がない")
            # (b) 実在する都道府県名に誤った接尾辞が付いた表記(「京都県」「大阪県」)。
            #     「やまぎん県民ホール」のような施設名を拾わないよう、
            #     実在の県名+誤接尾辞の組み合わせだけを名指しで見る
            for _wrong in ('京都県', '大阪県', '東京県', '東京府', '北海道県'):
                if _wrong in val:
                    place_bad2.append(
                        f"{e['slug']}: {f}=\"{val[:30]}\" に存在しない"
                        f"都道府県表記「{_wrong}」")
            # (c) 日付・時刻表現。会場欄に日付をスクレイプして貼った回
            if re.search(r'\d{1,2}月\d{1,2}日|\d{1,2}/\d{1,2}[^0-9]|\d{1,2}:\d{2}|'
                         r'[（(][月火水木金土日][）)]|\d{4}年', val):
                place_bad2.append(f"{e['slug']}: {f}=\"{val[:30]}\" に日付・時刻表現")
    add('place_field_not_a_venue', 'venue/mapQuery/location が会場名になっていない'
        '(地図とJSON-LDのPlace.nameが壊れる)', sorted(set(place_bad2)),
        '会場名が location にあるなら venue と mapQuery を削除して '
        'location + prefecture のフォールバックに任せる')

    # 9c-6. venue と location が一文字も共有せず、別々の施設名を名乗っている回。
    #       どちらか一方が別イベントからの貼り付けである可能性が高い。
    #       venue が優先されるので、間違っているのが venue 側だと
    #       スペック表・JSON-LD・地図の3つが揃って別会場を指す。
    #       2026-08-12 の実例: hachimon-plants-festa-5th-ueda-2026-06 は
    #       venue="B1F 1番地　マルチスクエア前"(建物名を欠く館内スポット)に対し
    #       location="カクイチA-SITE上田店" で、地図が館内スポット名を検索していた。
    #       一次情報を見ないとどちらが正しいか決まらないので info に置く。
    def _place_norm(t):
        return re.sub(r'[\s\u3000+（）()、,・]', '', t)

    def _longest_common(a, b):
        best = 0
        for i in range(len(a)):
            for j in range(i + best + 1, len(a) + 1):
                if a[i:j] in b:
                    best = j - i
                else:
                    break
        return best

    # 地名を共有していても施設が違う回(松山中央公園 / 松山城山公園)は、location の施設名と
    # venue のどちらも他方を含まず、venue の頭4字が location に無いことで拾う。
    # location の頭が住所のもの、英字とカナの書き分け、「◯◯の会場」は数えない。
    _addr_head = re.compile(r'^(?:〒|\d|(?:' + '|'.join(_P2R) + r')(?:都|道|府|県))')

    def _names_differ(venue, location):
        venue = unicodedata.normalize('NFKC', venue or '').strip()
        location = unicodedata.normalize('NFKC', location or '').strip()
        head = re.split(r'[（(]', location)[0].strip()
        nv, nh = _place_norm(venue).lower(), _place_norm(head).lower()
        if not nv or not nh or _addr_head.match(head) or venue.endswith('の会場'):
            return False
        if nv in nh or nh in nv or nv[:4] in _place_norm(location).lower():
            return False
        return bool(re.search('[a-z]', nv)) == bool(re.search('[a-z]', nh))

    disagree = []
    for e in events:
        v = _place_norm((e.get('venue') or '').strip())
        loc = _place_norm((e.get('location') or '').strip())
        if not v or not loc:
            continue
        if (e.get('venue') or '').strip() in _VAGUE or \
                (e.get('location') or '').strip() in _VAGUE:
            continue
        if _longest_common(v, loc) < 2 or _names_differ(e['venue'], e['location']):
            disagree.append(f"{e['slug']}: venue=\"{e['venue'][:28]}\" と "
                            f"location=\"{e['location'][:28]}\" が別の施設名")
    add('venue_location_disagree', 'venue と location が別々の施設名(片方が別イベントの貼り付けの疑い)',
        sorted(disagree),
        '一次情報で正しい会場を確認し、誤っている側を消す。'
        '同一建物内の区画なら venue を「建物名 区画」の形にまとめる',
        severity='info')

    # 9c-2. 詳細未定(tbd)なのに会場名が入っている(2026-10-08)
    #       tbd は listing-policy の venueUnannounced(会場未発表)の印で、
    #       venue / location は「調整中」にする約束。ISIJ ビッグバザールの2027年の6回は
    #       venue に「五反田TOCビル 13階」(2026年の回の写し)を持ったまま tbd で、
    #       会場が出ているのか、写しなのかが値から分からなくなっていた。
    #       会場が告知に出たなら tbd を外し、出ていないなら venue を調整中に戻す。
    #       修正前のデータ(78423372d)で6件、修正後0件を確認済み。
    tbd_venue = []
    for e in events:
        if e.get('eventStatus') != 'tbd' or not is_upcoming(e, today_s):
            continue
        _named = [x for x in ((e.get('venue') or '').strip(),
                              (e.get('location') or '').strip())
                  if x and not is_vague_venue(x)]
        if _named:
            tbd_venue.append(f"{e['date']} {e['slug']}: {_named[0][:30]}")
    add('tbd_with_named_venue', '詳細未定(tbd)なのに会場名が入っている',
        sorted(tbd_venue),
        '主催の告知を見て、会場が出ていれば venue/location を埋めて eventStatus を外す。'
        '出ていなければ venue と location を「調整中」にする(前の回の会場を写さない)',
        severity='urgent')

    # 9c-2b. 詳細未定(tbd)のまま開催10日前を切り、7日以上誰も見ていない
    #        詳細未定は日次メールに出さないので、会場が出たかを見る契機が無い。
    #        masappe多肉 2周年は会場が開催当日まで埋まらなかった(10/10 から 11/03 まで手つかず)。
    #        見て変わらなかった回は log-fix.py --kind tbd_start_near --target <slug> --action reviewed。
    import datetime as _dttbd
    _tbd_seen = {}
    for it in (load_json('auto-fix-log.json', {}).get('items') or []):
        if it.get('kind') == 'tbd_start_near' and it.get('on'):
            _k = str(it.get('target') or '')
            _tbd_seen[_k] = max(_tbd_seen.get(_k, ''), str(it['on'])[:10])
    _tbd_today = _dttbd.date.fromisoformat(today_s)
    tbd_near = []
    for e in events:
        if e.get('eventStatus') != 'tbd' or not is_upcoming(e, today_s):
            continue
        try:
            _left = (_dttbd.date.fromisoformat(e['date']) - _tbd_today).days
        except (KeyError, ValueError):
            continue
        if _left > 10:
            continue
        _last = max(str(e.get('updatedAt') or '')[:10], _tbd_seen.get(e['slug'], ''))
        if _last and (_tbd_today - _dttbd.date.fromisoformat(_last)).days < 7:
            continue
        tbd_near.append(f"{e['date']} {e['slug']}: あと{_left}日、最後に見たのは {_last or '記録なし'}")
    add('tbd_start_near', '詳細未定(tbd)のまま開催10日前を切り、7日以上見ていない',
        sorted(tbd_near),
        '主催の最新の告知で会場と時刻を確かめて埋め、eventStatus を外して updatedAt を今日にする。出ていなければ '
        'log-fix.py --kind tbd_start_near --target <slug> --action reviewed で見たことを残す',
        severity='urgent')

    # 9c-2d. 詳細未定(tbd)の回のアイキャッチが、出典より新しい告知から採られている。
    #        画像の告知には会場や時刻が出ているのに、値は古い出典のまま残る。
    tbd_newer = []
    for e in events:
        if e.get('eventStatus') != 'tbd' or not is_upcoming(e, today_s):
            continue
        _img = sitelib.ig_post_time(sitelib.ig_post_code(e.get('imageSource') or '') or '')
        _src = sitelib.ig_post_time(sitelib.ig_post_code(e.get('sourceUrl') or e.get('url') or '') or '')
        if _img and _src and _img > _src:
            tbd_newer.append(f"{e['date']} {e['slug']}: 出典 {_src:%Y-%m-%d} / 画像の告知 {_img:%Y-%m-%d}")
    add('tbd_newer_notice', '詳細未定(tbd)の回の画像が、出典より新しい告知から採られている',
        sorted(tbd_newer),
        'imageSource の投稿を開き、会場・時刻・入場料が出ていれば埋めて eventStatus を confirmed にする。'
        '出ていなくても sourceUrl をその投稿に替える',
        severity='urgent')

    # 9c-2c. 終わった回が詳細未定(tbd)のまま。tbd は開催前の印で、終わった回では
    #        日付も会場も確かめないまま記録に残っていることを示す(JSON-LD は EventScheduled を出す)
    past_tbd = [f"{e['date']} {e['slug']}: {(e.get('location') or '会場なし')[:20]}"
                for e in events
                if e.get('eventStatus') == 'tbd' and e.get('date') and not is_upcoming(e, today_s)]
    add('past_tbd_status', '終わった回が詳細未定(tbd)のまま(開催したかを確かめていない)',
        sorted(past_tbd),
        '主催の告知で開催を確かめ、開催していれば会場を埋めて eventStatus を confirmed にする。'
        '開催の跡が無ければ cancelled にするか、回ごと消して rejected-events.json に unverified で記録する',
        severity='info')

    # 9c-3. 終わった回に仮置きの値(未定・調整中など)が残っている(2026-10-15)
    #       プランツジャンキー 12th(4/5)と 多肉もろもろ市場 2026春(4/15)は 2026-04 の取り込みから admission「未定」のままで、
    #       頁は半年間「入場料 未定」「入場料は『未定』です。…主催者の公式案内をご確認ください」と出していた。
    #       会場は _venue_placeholder が終わった回を「記録なし」に落とすが、time / admission / access は生の値で出る。
    #       tbd_with_named_venue は開催前しか見ず、desc_claims_unannounced は「未定」を空として扱うのでどちらも黙る。
    #       規則は sitelib.past_placeholder_values。03-26〜10-15 の events.json 490版に当てて出たのはこの2件だけ(誤検知0)。
    _past_ph = [f"{e_slug}: {f}「{v}」" for e_slug, f, v in sitelib.past_placeholder_values(events, today_s)]
    for _bad in sitelib._self_test_past_placeholder_values():
        _past_ph.append(f'自己テスト失敗(sitelib._self_test_past_placeholder_values): {_bad}')
    add('past_placeholder_value', '終わった回に「未定」などの仮置きの値が残っている(頁に「これから決まる」と出る)',
        sorted(_past_ph),
        '未定は「これから決まる」の意味で、終わった回には当てはまらない。主催の告知(出典)に実際の値があれば入れ、'
        '無ければキーごと消す(値の無い項目と同じ扱い)。会場は表示側が「記録なし」に落とすので、ここでは見ない',
        severity='urgent')

    # 9d. スクレイプ結果の貼り付け残り(ページタイトル+URL、出典表記の前置き)。
    #     本文は詳細ページ本文とmeta descriptionに直行するので閲覧者と検索結果に露出する
    junk = []
    for e in events:
        desc = (e.get('description') or '').strip()
        if not desc:
            continue
        if re.search(r'https?://', desc):
            junk.append(f"{e['slug']}: 本文にURLが混入")
        if re.match(r'^(提供元|引用元|出典)\s*[:：]', desc):
            junk.append(f"{e['slug']}: 本文が出典表記で始まる(スクレイプ結果の貼り付け)")
        # リンク先を伴わない角括弧ラベルは、記事のアンカーテキストだけが
        # 残ったもの(2026-08-11に mollis-exhibit-kinto-2026 で検出)
        m = re.search(r'\[[^\]]{2,120}\]', desc)
        if m:
            junk.append(f"{e['slug']}: 本文にリンクテキストの残骸 {m.group(0)[:30]}")
    add('desc_scraped_junk', '説明文にスクレイプ由来の混入(URL・出典表記・リンク残骸)',
        sorted(junk),
        '本文はイベント説明だけにする。URLは url / sourceUrl に置く')

    # 9c. 説明文が途中で切れている。スクレイプが本文の途中で打ち切られた回は
    #     括弧が閉じないまま終わる / 句点で終わらない。閲覧者には文の欠けた
    #     案内が出る(2026-08-11に検査化。既知の2件がこれに当たる)。
    trunc = []
    for e in events:
        desc = (e.get('description') or '').strip()
        if not desc:
            continue
        for o, c in (('「', '」'), ('（', '）'), ('(', ')'), ('『', '』')):
            if desc.count(o) != desc.count(c):
                trunc.append(f"{e['slug']}: 括弧 {o}{c} が閉じていない …{desc[-24:]}")
                break
        else:
            if desc[-1] not in '。」』）)！!？?…':
                trunc.append(f"{e['slug']}: 文末が句点で終わらない …{desc[-24:]}")
    add('desc_truncated', '説明文が途中で切れている(括弧未閉じ・文末が句点でない)',
        sorted(trunc),
        '一次情報から本文を書き直す。裏取りできなければ本文を空にして週次エンリッチに回す')

    # 9f. 必須フィールドが空。値が空でもキーは在るので unknown_event_fields も
    #     data-integrity-check も通り、thin判定も time/imageUrl があれば
    #     substance 有りとみなすため素通りする。description が空だと
    #     meta description / og:description / JSON-LD description が
    #     まとめて空文字で出る(2026-08-18に fujiyama-days-little-green-park-2026 で検出。
    #     この回は終了30日超でnoindexだったためSERPには影響しなかったが、
    #     og:description はnoindexでも効くのでSNSシェアは説明なしで出ていた。
    #     開催予定の回で起きればそのままSERPのスニペットが空になる)。
    REQUIRED_EVENT_FIELDS = ('slug', 'name', 'date', 'dateDisplay',
                             'prefecture', 'region', 'status', 'description')
    empty_req = []
    for e in events:
        for k in REQUIRED_EVENT_FIELDS:
            v = e.get(k)
            if v is None or (isinstance(v, str) and not v.strip()):
                empty_req.append(f"{e.get('slug') or '(slug無し)'}: {k} が空")
    add('required_field_empty', '必須フィールドが空(キーは在るが値が無い)',
        sorted(empty_req),
        'description が空だと meta/og/JSON-LD の説明が空文字で出る。'
        '一次情報から埋める。埋められないなら出典を外して薄頁(noindex)に落とす')

    # 9g. 「値が無い」の表現が null と空文字で混在している。
    #     image-health-check.py は死んだ imageUrl を None にし、
    #     エンリッチ側は空文字を書くため2通りが同居する。
    #     読む側は (x or '') で吸収しているので今は実害が無いが、
    #     `is None` や `in e` で書かれた検査を1つ足すと片方だけ拾って静かに漏れる。
    blanks = []
    for e in events:
        for k, v in e.items():
            if k in REQUIRED_EVENT_FIELDS:
                continue
            if v is None:
                blanks.append(f"{e.get('slug')}: {k} = null")
            elif isinstance(v, str) and not v.strip():
                blanks.append(f"{e.get('slug')}: {k} = 空文字")
            elif isinstance(v, list) and not v:
                blanks.append(f"{e.get('slug')}: {k} = 空配列")
    add('blank_optional_fields', '任意フィールドが空(nullと空文字が混在)',
        sorted(blanks),
        '値が無いならキーごと消す。残すなら null に統一する',
        severity='info')

    # 9h. imageUrl が https でない。サイトはHTTPSなので http:// の画像は
    #     混在コンテンツとしてブラウザに止められ、<img> の onerror でヒーロー画像ごと
    #     消える。加えて og:image / twitter:image / JSON-LD の image にも
    #     そのまま入るので、SNSカードとリッチリザルトの画像も落ちる
    #     (2026-08-18に code-tokyo-popup-2026-08 で4箇所への露出を確認)。
    #     url / sourceUrl は外部サイトへのリンクで、http でも遷移は成立するため対象外。
    insecure = []
    for e in events:
        u = (e.get('imageUrl') or '').strip()
        if u and not u.startswith('https://'):
            insecure.append(f"{e.get('slug')}: imageUrl = {u[:60]}")
    add('insecure_image_url', 'imageUrl が https でない(混在コンテンツで画像が出ない)',
        sorted(insecure),
        'https:// で取得できるなら書き換える。取得できないなら imageUrl を消す')

    # 9j. imageUrl がイベントの画像ではなくサイト共通アセット(ロゴ・OGP既定・
    #     ファビコン・テーマ内の共通画像)を指している。enrich が og:image を
    #     そのまま採るため、告知ページに固有画像が無いサイトではサイトロゴが入る。
    #     imageUrl は カード / og:image / twitter:image / JSON-LD の image の
    #     4箇所に同じ値が出るので、1件で4箇所が別イベントの絵になる
    #     (2026-08-18に13件を検出。うち3件は開催予定)。
    #     WordPress のアップロード先は wp-content/uploads なので、
    #     themes/ 配下や common/images/ 配下はイベント固有画像になり得ない。
    #     直し方は差し替えではなく imageUrl のキー削除。無い状態が正しい。
    #     判定は sitelib.is_generic_image_url() が単一情報源。
    #     enrich_events.py / backfill-images.py も同じ関数で弾く
    #     (検出側だけに規則があった間、weekly-enrichment が削除済みの
    #      2件を2日で書き戻していた。2026-08-20)。
    generic_img = []
    for e in events:
        u = (e.get('imageUrl') or '').strip()
        if is_generic_image_url(u):
            generic_img.append(f"{e.get('slug')}: {u[:70]}")
    add('generic_image_asset', 'imageUrlがサイト共通ロゴ・OGP既定(4箇所に別物の絵が出る)',
        sorted(generic_img),
        'イベント固有の画像に差し替えるか、無ければ imageUrl をキーごと削除する')

    # 9k. 別イベントが同じ imageUrl を指している。主催者のブランド画像を
    #     シリーズで共用する正当な場合があるので info。
    #     同一シリーズでない組が出たら、片方が別イベントからの貼り付け。
    _by_img = defaultdict(list)
    for e in events:
        u = (e.get('imageUrl') or '').strip()
        if u:
            _by_img[u].append(e.get('slug'))
    def _org_keys(slug):
        """同じ主催かを見る鍵。organizerIg と、url・sourceUrl のホスト(Instagram は主催を区別しないので除く)"""
        e = next((x for x in events if x.get('slug') == slug), {})
        keys = set()
        org = (e.get('organizerIg') or '').strip().lstrip('@').lower()
        if org:
            keys.add('ig:' + org)
        for u in (e.get('sourceUrl'), e.get('url')):
            m = re.match(r'https?://([^/]+)', u or '')
            h = m.group(1).lower() if m else ''
            if h and 'instagram.com' not in h:
                keys.add(h)
        return keys

    # 主催の鍵が共通する組は同一主催のシリーズ共用。これは正当なので報告しない。
    # 出典を告知の IG 投稿に替えても(プレイブック §3.4)url のホストか organizerIg で同じ主催と分かる。
    # 鍵が共通しない組だけが「別イベントからの貼り付け」の疑い。
    dup_img = []
    for u, v in _by_img.items():
        slugs = sorted(set(v))
        if len(slugs) < 2:
            continue
        common = None
        for sl in slugs:
            k = _org_keys(sl)
            common = k if common is None else (common & k)
        if common:
            continue
        dup_img.append(f"{u[:55]} → {', '.join(slugs)}")
    add('duplicate_image_url', '同じimageUrlを複数イベントが使用', sorted(dup_img),
        '同一主催のシリーズなら許容。無関係な組なら片方が貼り付けミス',
        severity='info')

    # 9k-2. imageUrl が sitelib.is_quality_image_url を通らない。
    #     **この規則には書く側が3つあって、見張る側が1つも無かった(2026-09-13)。**
    #     enrich_events.py と backfill-images.py は書く前にこれを呼ぶが、
    #     merge-new-events.py は new-events.json の dict を
    #     `events.append(drop_blanks(ne))` でそのまま積むので通らない。
    #     つまり取り込み経由なら http:// の画像もアグリゲータの画像も素通りする。
    #     上の insecure_image_url / generic_image_asset は同関数の条件のうち
    #     2つだけを別々に書き写した形で、`is_aggregator_url` と
    #     `UNRELATED_IMAGE_DOMAINS` の2条件はどこも見ていなかった。
    #     **規則の持ち主をそのまま呼ぶ。条件を数え直さない。**
    #     2026-09-10 に一覧を sitelib へ寄せたのは「書く側どうしの割れ」の是正で、
    #     見張る側が居ないことは別の穴。
    not_quality = []
    for e in events:
        u = (e.get('imageUrl') or '').strip()
        if u and not is_quality_image_url(u):
            not_quality.append(f"{e.get('slug')}: {u[:70]}")
    add('image_not_quality', 'imageUrlが掲載基準を満たさない(sitelib.is_quality_image_url)',
        sorted(not_quality),
        'アグリゲータ・無関係ドメイン・共通ロゴ・http:// のいずれか。'
        '差し替えるか imageUrl をキーごと削除する')

    # 9k-3. 自サイトから配っているアイキャッチに取得元が無い。
    #     build-detail-pages.py は imageUrl が agave-navi.com/images/events/ で
    #     始まるときだけ脚注「画像 主催者の告知より」を出し、その条件は
    #     `if isrc and ...` なので **imageSource が無いと黙って出ない。**
    #     他人の告知画像を複製して自分のドメインから配りながら出所を伏せる形で、
    #     欠けても頁は正常に生成され、どの既存検査も鳴らない。
    #     imageSource を書くのは fetch-event-images.py だけなので、
    #     手で images/events/ に置いた回と、取り込み経由の回が落ちる。
    hosted_no_src = []
    for e in events:
        u = (e.get('imageUrl') or '').strip()
        if u.startswith('https://agave-navi.com/images/events/') \
                and not (e.get('imageSource') or '').strip():
            hosted_no_src.append(f"{e.get('slug')}: {u[:70]}")
    add('hosted_image_no_source', '自サイト配信のアイキャッチに取得元(imageSource)が無い',
        sorted(hosted_no_src),
        '取得元の投稿URLを imageSource に入れる。'
        '分からないなら画像を消す。出所を書けない画像は配らない')

    # 9k. 同じ回が別slugで二重登録されている。
    #     sanity-check-new-events.py は new-events.json 経由の流入だけを見るので、
    #     その検査より前に入った重複と、events.json を直接編集して入れた重複は
    #     どこも見ていない(2026-08-20に2組を手作業で発見)。
    #     二重登録は詳細ページ・sitemap・県頁・icsの全てで同じ回が2回出る。
    #     判定は sanity-check と同じ「同日 + 名前の正規化一致または包含」に、
    #     県の一致を足したもの。県まで一致していれば別会場の同名回ではない。
    def _norm_name(x):
        x = unicodedata.normalize('NFKC', x or '').lower()
        return re.sub(r'[\s\u3000!！?？「」『』()（）\"\'\-–—〜~・･./、,]+', '', x)

    dup_ev = []
    _seen_pair = set()
    for i, a in enumerate(events):
        for b in events[i + 1:]:
            if not a.get('date') or a.get('date') != b.get('date'):
                continue
            if a.get('prefecture') != b.get('prefecture'):
                continue
            na, nb = _norm_name(a.get('name')), _norm_name(b.get('name'))
            if not na or not nb:
                continue
            if na == nb or (min(len(na), len(nb)) >= 4 and (na in nb or nb in na)):
                key = tuple(sorted((a.get('slug') or '', b.get('slug') or '')))
                if key in _seen_pair:
                    continue
                _seen_pair.add(key)
                dup_ev.append(f"{a.get('date')} {a.get('prefecture')}: "
                              f"{a.get('slug')} ({a.get('name')}) / "
                              f"{b.get('slug')} ({b.get('name')})")
    # 9k-2. 同日 + 同じ出典URL の別slug。
    #     上の名前照合は、同じ回を別の表記体系で登録すると必ず素通りする。
    #     2026-09-05 に narabikakufes-vol2-2026(NARABIKAKUFES vol.2 / 奈良市役所 芝生広場)
    #     と nara-bikaku-fes-vol2-2026-10(ナラビカクフェス Vol.2 / 奈良市役所前 芝生広場)
    #     が同日・同県で並んでいた。ローマ字とカタカナは正規化しても一致せず、
    #     会場も「前」の1字違いで、名前照合も会場照合も同時に外れる。
    #     しかも入場料が 3,300円 と 入場無料 で食い違い、
    #     二重登録のまま両方が検索結果に出ていた。
    #     出典URLは表記体系に依存しないので、この抜け方を塞げる。
    #     同じ主催が同じ告知URL(IGプロフィール等)を複数の回に使うのは普通なので、
    #     日付まで一致した組だけを見る。
    def _norm_src(x):
        x = (x or '').strip().lower()
        x = re.sub(r'^https?://', '', x)
        x = re.sub(r'^www\.', '', x)
        return x.rstrip('/')

    dup_src = []
    _by_src = {}
    for e in events:
        for k in ('sourceUrl', 'url'):
            u = _norm_src(e.get(k))
            if u:
                _by_src.setdefault((e.get('date') or '', u), set()).add(e.get('slug') or '')
    _ev_by_slug = {e.get('slug'): e for e in events}
    for (d, u), slugs in _by_src.items():
        if d and len(slugs) > 1:
            # 1つの告知が複数店舗を回る催し(別の住所・別の時間帯)は二重登録ではない。
            # 住所と time が全組で食い違い、time が両方入っている場合だけ除く
            # (表記違いの二重登録は同じ time を持つので外れない。2026-10-20 ジョイフルエーケー3店の誤検知から)
            _es = [_ev_by_slug.get(sl) or {} for sl in slugs]
            _locs = {x.get('location') for x in _es}
            _tms = {x.get('time') for x in _es}
            if (len(_locs) == len(_es) and None not in _locs and
                    len(_tms) == len(_es) and None not in _tms and '' not in _tms):
                continue
            # 主催の巡業の日程表(1投稿)から立てた、県の違う回どうし
            _prefs = [x.get('prefecture') for x in _es]
            if all(_prefs) and len(set(_prefs)) == len(_prefs):
                continue
            dup_src.append(f"{d}: {', '.join(sorted(slugs))} が同じ出典 {u[:60]} を持つ")
    # 9k-3. 詳細頁の本文が「入場は無料です。」と言っているのに admission が有料。
    #     build-detail-pages は同じ規則を2か所に持っていて、FAQ側だけが
    #     admission == '入場無料' の完全一致に直され、本文側は素の
    #     `'無料' in admission` のまま残っていた。そのため
    #     「入園料 大人250円・小中高130円・未就学児無料」のような但し書きに
    #     引っかかり、有料の回が本文で無料を名乗っていた(2026-09-05 に8件)。
    #     スペック表には正しい金額が出るので、同じ頁の中で食い違う。
    #     値ではなく生成物を見る(機能確認)。判定は sitelib が単一情報源。
    #     2026-09-05(同日の後続実行): この検査は文言を1つ('入場は無料です。')しか
    #     見ておらず、直した2か所だけを見張っていた。build-detail-pages.py には
    #     同じ判断があと4か所あり、そのうち tips の「入場無料のイベントです」は
    #     修正後も同じ9件で出続けていた。JSON-LD の offers も素の判定で
    #     price="0" を出しており、リッチリザルトが有料の回を無料と申告していた
    #     (botanicbomb-vol11-fukuchiyama-2026-10)。
    #     **文言を1つだけ見張る検査は、その文言を直した瞬間に盲目になる。**
    #     無料を主張しうる表現を集合で持ち、価格の申告も同じ検査で見る。
    _FREE_CLAIMS = ('入場は無料です。', '入場無料のイベントです')
    from sitelib import admission_is_free as _adm_free
    free_bad = []
    for e in events:
        _adm = (e.get('admission') or '').strip()
        if not _adm or _adm_free(_adm):
            continue
        _p = rp('events', f"{e.get('slug')}.html")
        try:
            with open(_p, encoding='utf-8') as f:
                _pg = f.read()
        except OSError:
            continue
        _hit = [t for t in _FREE_CLAIMS if t in _pg]
        if _hit:
            free_bad.append(f"{e.get('slug')}: admission=「{_adm[:40]}」なのに本文が"
                            f"「{_hit[0]}」と書いている")
        _off = re.search(r'"offers":\s*\{.*?"price":\s*"([^"]*)"', _pg, re.S)
        if _off and _off.group(1) in ('0', ''):
            free_bad.append(f"{e.get('slug')}: admission=「{_adm[:40]}」なのに "
                            f'JSON-LD の offers.price が "{_off.group(1)}"')
    add('admission_free_mismatch', '詳細頁の本文と入場料の記載が食い違っている',
        sorted(free_bad),
        '判定は sitelib.admission_is_free() が単一情報源。'
        '素の「無料 in admission」で書くと有料の回の但し書きに引っかかる。'
        '本文・JSON-LDの両方を見る。検出したら build-detail-pages.py を直して再生成する')

    # 9k-3b. 説明文が入場料(金額か入場無料)を書いているのに admission が空。スペック表に入場料が出ない。
    #     開催前の回だけを見る(終わった回は説明文の写しで足りる)。「告知待ち」の類は金額も無料も書かないので当たらない。
    _ADM_IN_DESC = re.compile(r'入場(?:料|券)?(?:は|が)?[^。、]{0,12}?(?:\d[\d,]*円|無料)'
                              r'|(?:入場|入園|入館)無料')
    adm_desc_only = []
    for e in events:
        if (e.get('admission') or '').strip() or not is_upcoming(e, today_s):
            continue
        _d = unicodedata.normalize('NFKC', e.get('description') or '')
        _m = _ADM_IN_DESC.search(_d)
        if _m:
            adm_desc_only.append(f"{e.get('slug')}: 説明文「…{_d[max(0, _m.start() - 8):_m.end() + 12]}…」")
    add('admission_in_desc_only', '開催前の回で、説明文が入場料を書いているのに admission が空',
        sorted(adm_desc_only),
        '出典の告知で入場料を確かめて admission に入れる(先行入場などの条件も)。'
        '出典に無ければ説明文の一文を消す', severity='info')

    # 9k-4. 上の食い違いを生む書き方そのものを止める。
    #     sitelib に単一情報源の関数があるのに、同じ判断を素の式で書いた行を拾う。
    #     `sitelib_rule_duplicated` は「同名の def / 定数を自前で持つ」ことしか見ない。
    #     再実装が式のまま埋まっている場合(`'無料' in admission`)は名前を持たないので
    #     素通りする。実際その形で4か所に散り、2回に分けて直すことになった。
    #     文字列や註釈を拾わないよう AST の比較ノードだけを見る(naive_local_date と同じ)。
    _INLINE_RULES = {
        '無料': 'sitelib.admission_is_free()',
    }
    import ast as _ast2
    _inline_dup = []
    for _f in sorted(glob.glob(rp('scripts', '*.py')) + [rp('build-detail-pages.py')]):
        _rel = os.path.relpath(_f, REPO)
        if os.path.basename(_f) in ('sitelib.py', 'audit.py'):
            continue
        try:
            _tree = _ast2.parse(_slurp(_f))
        except SyntaxError:
            continue
        for _n in _ast2.walk(_tree):
            if not isinstance(_n, _ast2.Compare):
                continue
            if not any(isinstance(o, _ast2.In) for o in _n.ops):
                continue
            _lit = _n.left
            if not (isinstance(_lit, _ast2.Constant) and isinstance(_lit.value, str)):
                continue
            _own = _INLINE_RULES.get(_lit.value)
            if _own:
                _inline_dup.append(f"{_rel}:{_n.lineno}: '{_lit.value}' in ... "
                                   f'— 判定は {_own} が単一情報源')
    add('inline_rule_reimplementation', 'sitelib の判定を素の式で書き直している',
        sorted(_inline_dup),
        'sitelib の関数を呼ぶ。素の in 判定は但し書き(「未就学児無料」等)に引っかかり、'
        '同じ規則が複数箇所に散ると片方だけ直して残りが生き残る')

    add('duplicate_event_same_source', '同日の別slugが同じ出典URLを指している',
        sorted(set(dup_src)),
        '表記違い(ローマ字/カタカナ)や会場名の1字違いで duplicate_event_entry を'
        'すり抜けた二重登録の候補。同じ回なら情報量の多い側に寄せて片方を消す。'
        '同じ主催が同じ会場で併催する別イベントは正常に出るのでゼロにはならず info。'
        'urgent にすると併催のたびに鳴る。'
        '**「併催の実例」として第6回 天下一植物界 と BORDER BREAK!! 6th を挙げていたが、'
        'これは誤りだった(2026-09-12 訂正)。**no1plantae.com は「BORDER BREAK!! は'
        '13年を迎え」「次回イベント 第六回 天下一植物界」と書いており、改称した同じ回。'
        'border-break-6th-2026 を削除して tenkaichi-2026 に寄せた。'
        '併催と決める前に必ず出典を開くこと', severity='info')

    add('duplicate_event_entry', '同じ回が別slugで二重登録されている', sorted(dup_ev),
        '内容の濃いほうに寄せて片方を削除し、events/<slug>.html も消す。'
        '残す側は命名規約(イベント名-地名-年月)に合うほうを選ぶ')

    # 9l. slug に埋め込んだ年月が date とも dateEnd とも一致しない。
    #     日付を打ち間違えたか、slug を付け間違えた回を拾う。
    #     会期が月をまたぐ回は dateEnd 側で一致すればよい
    #     (例 myoko-taniku-oichi-2026-11 は 10/31〜11/01)。
    #     **日程を変えた回は slug を変えない**(2026-10-25)。/archive/{ym}/ の所属と
    #     パンくずは date から作るので slug の年月はずれても害が無く、URL を変えると
    #     当初の日付で共有されたリンクが切れる(GitHub Pages は 301 を持てない)。
    #     slug の年月が previousStartDate(当初の開始日)と合う回は外す。
    slug_ym = []
    for e in events:
        sl = e.get('slug') or ''
        d = e.get('date') or ''
        de = e.get('dateEnd') or d
        prev = sitelib.previous_start_date(e)
        m = re.search(r'(20\d{2})-(\d{2})(?!\d)', sl)
        if m and len(d) >= 7:
            if m.group(1) + '-' + m.group(2) not in (d[:7], de[:7], prev[:7] or d[:7]):
                slug_ym.append(f"{sl}: slug={m.group(1)}-{m.group(2)} date={d}..{de}")
            continue
        m2 = re.search(r'-(20\d{2})$', sl)
        if m2 and len(d) >= 4 and m2.group(1) not in (d[:4], de[:4], prev[:4] or d[:4]):
            slug_ym.append(f"{sl}: slug年={m2.group(1)} date={d}..{de}")
    add('slug_date_mismatch', 'slugの年月が開催日と不一致(日付の打ち間違いか、日程変更の記録漏れ)',
        sorted(slug_ym),
        '日程を変えた回なら slug はそのままにし、eventStatus を rescheduled、'
        'previousStartDate に当初の開始日を書く。そうでなければ date か slug の誤り')

    # 9i. eventStatus が sitelib.SCHEMA_EVENT_STATUS に無い値。
    #     知らない値は黙って EventScheduled にフォールバックするので、
    #     'canceled'(l1つ)のような綴り違いを書くと、中止のイベントを
    #     「開催予定」としてリッチリザルトに出す。tbd はサイト独自の値で
    #     check_events.py が別途扱う(対応表では EventScheduled)。
    KNOWN_EVENT_STATUS = set(sitelib.SCHEMA_EVENT_STATUS)
    bad_status = []
    for e in events:
        v = e.get('eventStatus')
        if v is not None and str(v).strip().lower() not in KNOWN_EVENT_STATUS:
            bad_status.append(f"{e.get('slug')}: eventStatus = {v!r}")
    add('unknown_event_status', 'eventStatusが未知の値(黙ってEventScheduledになる)',
        sorted(bad_status),
        'sitelib.SCHEMA_EVENT_STATUS にある値に直す。'
        '新しい状態を足すなら SCHEMA_EVENT_STATUS に足す(詳細頁・一覧の ItemList・この検査が同じ表を引く)')

    # 9i-2. previousStartDate の書き方。Google は EventRescheduled とだけ組ませるので、
    #     rescheduled でない回や日付の形でない値は sitelib.previous_start_date が黙って捨てる。
    #     捨てると JSON-LD にも告知にも出ず、slug/本文の日付の除外も効かない(2026-10-25)
    prev_bad = [f'自己テスト失敗(sitelib._self_test_rescheduled): {_b}'
                for _b in sitelib._self_test_rescheduled()]
    for e in events:
        v = e.get('previousStartDate')
        if v is None:
            continue
        if not sitelib.previous_start_date(e):
            prev_bad.append(f"{e.get('slug')}: previousStartDate={v!r} eventStatus={e.get('eventStatus')!r}")
        elif v == e.get('date'):
            prev_bad.append(f"{e.get('slug')}: previousStartDate が date と同じ {v}")
    add('previous_start_date_invalid',
        'previousStartDate が使われていない(rescheduled でない・日付の形でない・date と同じ)',
        sorted(prev_bad),
        '日程を変えた回は eventStatus を rescheduled、previousStartDate に当初の開始日(YYYY-MM-DD)。'
        '日程を戻したなら両方外す')

    # 9d. events.json のスキーマ外キー。読む側が無いキーは値が入っていても
    #     どこにも出ないので、入力ミスが黙って通る(2026-08-11に3種を検出)。
    unknown = []
    for e in events:
        for k in e:
            if k not in KNOWN_EVENT_FIELDS:
                unknown.append(f"{e.get('slug')}: {k} = {str(e[k])[:40]}")
    add('unknown_event_fields', 'events.jsonにスキーマ外のキー(どのスクリプトも読まない)',
        sorted(unknown),
        '既存キーに寄せるか、読む側のコードを書いて audit.py の '
        'KNOWN_EVENT_FIELDS に追加する')

    # 9e. データにHTMLタグ・実体参照が混入。build側は html_escape するので
    #     生タグは literal で表示され、JSON-LD の Place.name にも出る
    #     (2026-08-11に venue の <br> を2件検出)。
    _TAG = re.compile(r'</?[a-zA-Z][a-zA-Z0-9]*\s*/?>')
    _ENT = re.compile(r'&(?:amp|lt|gt|quot|apos|nbsp|#\d+|#x[0-9a-fA-F]+);')
    htmlish = []
    for e in events:
        for k, v in e.items():
            if not isinstance(v, str):
                continue
            if _TAG.search(v):
                htmlish.append(f"{e.get('slug')}: {k} にHTMLタグ {v[:40]}")
            elif _ENT.search(v):
                htmlish.append(f"{e.get('slug')}: {k} に実体参照 {v[:40]}")
            elif '\n' in v or '\t' in v:
                htmlish.append(f"{e.get('slug')}: {k} に改行/タブ {v[:40]!r}")
    add('html_in_data', 'events.jsonの値にHTMLタグ・実体参照・改行が混入',
        sorted(htmlish),
        'データは素のテキストで持つ。改行や強調はbuild側で付ける')

    # 10. 配布フィードの件数整合
    feed = {}
    try:
        # 行数ではなくCSVレコード数で数える(引用符内の改行で誤検知するため)
        import csv as _csv
        with open(rp('events.csv'), encoding='utf-8-sig', newline='') as f:
            feed['csv'] = max(0, sum(1 for _ in _csv.reader(f)) - 1)
    except OSError:
        pass
    try:
        with open(rp('events.ics'), encoding='utf-8') as f:
            feed['ics'] = f.read().count('BEGIN:VEVENT')
    except OSError:
        pass
    # 期待件数はフィードごとに違う。CSVは中止を落とし(転載先で開催予定として
    # 出回るため)、icsは落とさず STATUS:CANCELLED を付ける(黙って消すと
    # 購読者の予定表に開催のまま残るクライアントがある)。
    _n_cancelled = sum(1 for e in events if is_cancelled(e))
    _feed_expect = {'csv': len(events) - _n_cancelled, 'ics': len(events)}
    add('feed_count_mismatch', '配布フィードの件数がevents.jsonと不一致',
        [f'{k}: {v}件 (期待 {_feed_expect.get(k, len(events))}件'
         f' / events.json {len(events)}件・うち中止 {_n_cancelled}件)'
         for k, v in feed.items() if v != _feed_expect.get(k, len(events))])

    # 10b. 開催中(開始済み・未終了)のイベントが「今」の枠から落ちていないか。
    #      リポジトリ内には「今」の定義が4通りあり、うち this-month と
    #      配布ics の2つだけが開始日基準だった(2026-08-18に検出)。
    #        auto-status-jst.py : dateEnd or date >= today → status
    #        this-weekend       : 会期と土日の重なり
    #        this-month(頁/ics) : date.startswith(今月)   ← 開始日基準
    #        upcoming.ics       : date >= today            ← 開始日基準
    #      会期が月をまたぐ展示(39〜49日の回が実在する)は、開催中でも
    #      今月の一覧と配布フィードから消える。今まさに行ける催しが
    #      「今月のイベント」に出ないのが一番効く壊れ方なので urgent。
    _today = today_jst()
    _cur_ym = _today[:7]
    dropped = []
    _ongoing = [e for e in events
                if (e.get('date') or '') < _today
                <= (e.get('dateEnd') or e.get('date') or '')]
    for name, path, kind in (('/this-month/', 'this-month/index.html', 'html'),
                             ('this-month.ics', 'this-month.ics', 'ics'),
                             ('upcoming.ics', 'upcoming.ics', 'ics')):
        try:
            with open(rp(path), encoding='utf-8') as f:
                body = f.read()
        except OSError:
            dropped.append(f'{name}: 生成されていない')
            continue
        for e in _ongoing:
            sl = e.get('slug') or ''
            # this-month は今月に会期が掛かる回だけが対象
            if name != 'upcoming.ics' and not (
                    (e.get('date') or '')[:7] <= _cur_ym
                    <= (e.get('dateEnd') or e.get('date') or '')[:7]):
                continue
            if sl and sl not in body:
                dropped.append(f'{name}: {sl} ({e.get("date")}..{e.get("dateEnd")}) が無い')
    add('ongoing_event_dropped', '開催中のイベントが今月頁・配布フィードから落ちている',
        sorted(dropped),
        '会期の重なりで採る(date[:7] <= 今月 <= dateEnd[:7])。'
        '開始日基準にすると先月始まりの会期物が消える')

    # 10c. 一覧の札に出す小さい画像(thumb/)がそろっているか。build-thumbs.py は Pillow の無い環境では
    #      何もせず、thumb_url は無ければ元の画像を返すので、作れなくなっても頁は崩れず誰も気づかない
    _no_thumb = []
    for _f in sorted(os.listdir(sitelib.EVENT_IMG_DIR)) if os.path.isdir(sitelib.EVENT_IMG_DIR) else []:
        _n = sitelib.thumb_name(os.path.join(sitelib.EVENT_IMG_DIR, _f))
        if _n and not os.path.exists(os.path.join(sitelib.THUMB_PATH, _n)):
            _no_thumb.append(f'images/events/{_f}')
    add('thumb_missing', '一覧の札に出す小さい画像が作られていない', _no_thumb,
        'build-all.sh を回す環境に Pillow があるか見る(`pip install pillow`)。'
        '無いあいだは元の画像(1枚120KB前後)がそのまま一覧に出る')

    # 10d. 共有用の横長の画像(og/)。作れなくなっても頁は告知画像に戻るだけで、見た目では気づけない
    add('og_missing', '開催予定の回に、共有用の横長の画像が作られていない',
        [e['slug'] for e in events if is_upcoming(e) and sitelib.og_name(e) and not sitelib.og_url(e)],
        'build-og.py の出力を見る。Pillow が無いか、scripts/fonts/ の字のファイルが読めていない')

    # 10e. ガイドに載せた株の写真(images/plants/)。原稿の名前は build-guides.py が photos.json と照らして
    #      落ちるが、画像のファイルを push し忘れても落ちない
    _no_shot = set()
    for _f in glob.glob(rp('guides', '*.html')):
        with open(_f, encoding='utf-8') as _fh:
            _page = _fh.read()
        for _p in re.findall(r'/images/plants/[A-Za-z0-9._-]+', _page):
            if not os.path.exists(rp(_p.lstrip('/'))):
                _no_shot.add(f'{os.path.basename(_f)}: {_p}')
    add('guide_photo_missing', 'ガイドに載せた写真のファイルが無い', sorted(_no_shot),
        'scripts/import-photo.py で取り込み直し、images/plants/ を一緒に push する')

    # 10f. ガイドの見出し(##)が消えていないか。検索結果にはその頁の見出しへのリンクが並ぶことがあり、
    #      耐寒性ガイドでは5本が2か月で1本あたり4,500回出ていた。見出しを変えるとリンクごと消える
    _guide_book = (load_json(rp('scripts', 'guide-dates.json'), {}) or {}).get('guides') or {}
    add('guide_heading_lost', 'ガイドの見出しが消えた',
        [f'{_s}: 「{_h}」({_d})' for _s, _g in sorted(_guide_book.items()) for _h, _d in (_g.get('lost') or {}).items()],
        '元の見出しに戻す。言い換えもしない(中身は変えてよい)。分かって消したなら14日で消える')

    # 10g. 地植えできる地域と品種の頁。分け方と地図の座標が Python と JS の両方にあり、片方だけ直すと、
    #      選び直した瞬間に表示が変わる。気温は年に1度、前の年の値がそろってから取り直す
    _wt = subprocess.run([sys.executable, rp('scripts', 'wintertool.py'), '--self-test'], capture_output=True, text=True)
    _wt_bad = [(_wt.stdout or _wt.stderr).strip()[-300:]] if _wt.returncode else []
    if not os.path.exists(rp('images', 'agave-outdoor-map.jpg')):
        _wt_bad.append('images/agave-outdoor-map.jpg が無い(python3 scripts/wintertool.py --share で作る)')
    add('winter_tool_broken', '地植えできる地域と品種の頁の道具が壊れている', _wt_bad,
        'python3 scripts/wintertool.py --self-test の出力を見て、wintertool.py と winter-tool.js を同じ規則に直す')
    _wt_last = ((load_json(rp('guides_content', 'winter_lows.json'), {}) or {}).get('years') or [0, 0])[1]
    add('winter_lows_stale', '観測所の最低気温が1年より古い',
        [f'{_wt_last}年まで'] if today_s[5:] >= '02-01' and _wt_last < int(today_s[:4]) - 1 else [],
        'yearly-winter-lows.yml(1月26日)が失敗している。Actions の記録を見て、手で回すなら python3 scripts/import-winter-lows.py と python3 scripts/wintertool.py --share',
        severity='info')

    # 11. ガイド記事リンクの死活(詳細ページから貼っているガイド)。
    # 詳細頁は guides_content の全原稿から選ぶ(2026-10-26 から。それまでは
    # build-detail-pages.py の手書きの表を正規表現で拾っていた)。頁が無いのは
    # build-guides.py が途中で落ちて、原稿はあるのに頁を書いていないとき
    guide_files = {os.path.basename(f) for f in glob.glob(rp('guides', '*.html'))}
    linked = [m.META['slug'] + '.html' for m in sitelib.guide_modules()]
    add('dead_guide_links', '詳細ページから貼っているガイドが存在しない',
        sorted(set(linked) - guide_files),
        'build-guides.py を回し、落ちるならその原稿(guides_content)を直す')

    # 12. CSS版数の乖離
    # **ここで `import sitelib` と書かない(2026-09-16)。** main() の中で書くと
    # sitelib が main のローカル変数になり、**この行より前にある
    # `sitelib.xxx` が全部 UnboundLocalError になる。** モジュール先頭で
    # 既に import してあるので、ここは参照するだけでよい。
    try:
        want = sitelib.CSS_VERSION
    except Exception:
        want = None
    drift = []
    if want:
        for f in glob.glob(rp('**', '*.html'), recursive=True):
            if '/.git/' in f or '/templates/' in f:
                continue
            try:
                h = open(f, encoding='utf-8').read()
            except OSError:
                continue
            for m in re.finditer(r'style\.css(\?v=([0-9a-zA-Z]*))?', h):
                if (m.group(2) or '') != want:
                    drift.append(os.path.relpath(f, REPO))
                    break
    add('css_version_drift', f'CSS版数が正規値({want})と違うページ', sorted(set(drift)),
        'sync-footers.py が正規化する')

    # 13b. JS版数の乖離。版数が付いていないと変更が閲覧者のキャッシュに届かない。
    want_js = None
    try:
        want_js = sitelib.JS_VERSION
    except Exception:
        pass
    js_drift = []
    if want_js:
        jsre = re.compile(r'((?:affiliate|ads|status-auto|list-ui|nav|top-filter|outbound)\.js)(\?v=([0-9a-zA-Z]*))?')
        for f in glob.glob(rp('**', '*.html'), recursive=True):
            if '/.git/' in f or '/templates/' in f:
                continue
            try:
                h = open(f, encoding='utf-8').read()
            except OSError:
                continue
            for m in jsre.finditer(h):
                if (m.group(3) or '') != want_js:
                    js_drift.append(os.path.relpath(f, REPO))
                    break
    add('js_version_drift', f'JS版数が正規値({want_js})と違う/付いていないページ',
        sorted(set(js_drift)),
        '版数なしだとJSの変更がキャッシュを越えず届かない')

    # 13c. index対象の別URLが同じ <title> を持っている。
    #      同じtitleで内容も同じURLが2つあると、検索側はどちらを出すか選べず
    #      両方の評価が割れる。noindexの頁と、canonicalを他URLに向けた頁は
    #      検索対象ではないので除く。
    #      北海道は PREF_TO_REGION 上 1県=1地方なので /pref/hokkaido/ と
    #      /region/hokkaido/ が構造的に必ず同一内容になり、
    #      2026-08-18時点で両方index対象・同titleだった(掲載8件も完全一致)。
    titles = {}
    for f in glob.glob(rp('**', '*.html'), recursive=True):
        rel = os.path.relpath(f, REPO)
        if rel.startswith(('.git', 'templates', 'staging')):
            continue
        try:
            h = open(f, encoding='utf-8').read()
        except OSError:
            continue
        if re.search(r'<meta[^>]+name="robots"[^>]+noindex', h):
            continue
        m_can = re.search(r'<link rel="canonical" href="([^"]+)"', h)
        if m_can:
            # canonicalが自分自身を指していない = 検索対象は別URL
            own = '/' + rel.replace(os.sep, '/')
            if own.endswith('/index.html'):
                own = own[:-len('index.html')]
            if not m_can.group(1).endswith(own):
                continue
        m = re.search(r'<title>(.*?)</title>', h, re.S)
        if not m:
            continue
        titles.setdefault(m.group(1).strip(), []).append(rel)
    dup_titles = [f"{t[:44]} → {', '.join(sorted(v))}"
                  for t, v in titles.items() if len(v) > 1]
    add('duplicate_indexable_title', 'index対象の別URLが同じtitle(重複コンテンツ)',
        sorted(dup_titles),
        '内容も同じなら片方のcanonicalをもう片方に向ける。'
        '内容が違うなら title を書き分ける')

    # 同じ name の開催予定が複数ある(2日開催を日ごとに分けた回など)。
    # 詳細頁の title は name そのままなので、頁を作り直すまで duplicate_indexable_title は鳴らない。
    # 2026-10-30 Bizarre Plants Fair(11/1・11/8)が同名で入り、生成後に重複 title になった。
    # events.json の段階で「name に日を入れて書き分ける」ことを促す
    _nm = {}
    for e in events:
        if (e.get('dateEnd') or e.get('date') or '') >= today and not is_cancelled(e):
            _nm.setdefault((e.get('name') or '').strip(), []).append(e['slug'])
    add('same_name_upcoming', '同じ name の開催予定が複数ある(詳細頁の title が重複する)',
        sorted(f"{n} → {', '.join(v)}" for n, v in _nm.items() if n and len(v) > 1),
        'name の末尾に「(11/1)」のように日か会場を足して書き分ける')

    # 13. build-all.sh から呼ばれていないスクリプト(死んだ資産)
    try:
        with open(rp('scripts', 'build-all.sh'), encoding='utf-8') as f:
            ba = f.read()
    except OSError:
        ba = ''
    wf = ''
    for f in glob.glob(rp('.github', 'workflows', '*.yml')):
        wf += open(f, encoding='utf-8').read()
    # 手で走らせる前提のスクリプトは自動実行の対象ではない。
    # ここに足すときは、そのスクリプトの docstring に「なぜ自動化しないか」を書くこと。
    MANUAL_ONLY = {
        # Instagram には CI のIPから届かない(2026-09-08 実測で取得0件)。
        # 組み込みブラウザを持つ定期タスク agave-navi-eyecatch から走らせる
        'fetch-event-images.py',
        # 上の取得先を決めるための一覧。同じくタスク側から呼ぶ
        'list-missing-eyecatch.py',
        # CSSを機械的に書き換えるときの部品。単体では何もしない。
        # 正規表現で1行だけ消すと複数行グループの残りが宙に浮くので
        # (2026-09-08 に2箇所やった)、規則の単位で扱う道具を用意した
        'csslib.py',
        # 耐寒リスト(スプレッドシート)を直したあとに、コネクタで読んだファイルを渡して回す(2026-12-30)。
        # シートは認証が要るので CI からは読めない
        'import-hardiness.py',
        # 株の写真を取り込む道具。写真を足すときだけ手で回す(2026-12-31)
        'import-photo.py',
    }
    # スケジュールタスクが直接呼ぶスクリプトは build-all.sh にも workflow にも
    # 出てこない。呼び出し元はプレイブックなので、そこも参照元として数える
    # (2026-09-02 に record-run.py を足して判明)。
    pb = '\n'.join(playbook.doc_text(f) for f, _, _ in playbook.doc_sizes() if f.endswith('.md'))
    _scripts = {os.path.basename(f): f for f in glob.glob(rp('scripts', '*.py'))}
    _scripts['build-detail-pages.py'] = rp('build-detail-pages.py')
    _used = {bn for bn in _scripts
             if bn in ('sitelib.py', 'audit.py') or bn in MANUAL_ONLY
             or bn in ba or bn in wf or bn in pb}

    # 使われているスクリプトが import しているライブラリも使われている(2026-10-20)。
    # 名前が出てくるかだけで数えていたので、daily.yml の paths から eyecatchlib.py を
    # 外した途端に「誰も参照していない」になった。実際は ig-organizer-watch.py と
    # list-missing-eyecatch.py が import している
    def _local_imports(path):
        try:
            src = open(path, encoding='utf-8').read()
        except OSError:
            return set()
        mods = set(re.findall(r'^\s*from\s+([A-Za-z_]\w*)', src, re.M))
        for line in re.findall(r'^\s*import\s+([^\n#]+)', src, re.M):
            mods.update(x.strip().split(' ')[0].split('.')[0] for x in line.split(','))
        return {m + '.py' for m in mods if m}

    _stack = list(_used)
    while _stack:
        for _dep in _local_imports(_scripts[_stack.pop()]) & set(_scripts):
            if _dep not in _used:
                _used.add(_dep)
                _stack.append(_dep)
    unused = sorted(set(_scripts) - _used)
    add('unreferenced_scripts',
        'build-all.shもworkflowもプレイブックも参照していないスクリプト',
        unused, '使われていないか、呼び出しが失われている。'
        '手動実行が正しいものは audit.py の MANUAL_ONLY に理由つきで足す')

    # タスクが読む文書の大きさと目次。上限と、足すコミットを止める関門は scripts/playbook.py。
    # ここに出るのは、関門の入っていない clone から押した回だけ
    add('startup_doc_oversize', 'タスクが読む文書が上限を超えている',
        [f'{f}: 無い' if n is None else f'{f}: {n:,} バイト / 上限 {lim:,} バイト'
         for f, n, lim in playbook.doc_sizes() if n is None or n > lim],
        f'上限の{int(playbook.DOC_ROOM * 100)}% まで縮めるか、話題で分けて {playbook.STAGE_DOCS}/ に移す(プレイブック §4)。'
        'コードや listing-policy に移した規則と古くなった行を消し、同じ話題の行は1つにまとめ、経緯はコミットメッセージへ移す')
    add('playbook_index_broken', '手順書の目次・ファイル・§ の参照が食い違っている',
        [f'自己テスト失敗(playbook.playbook_self_test): {b}' for b in playbook.playbook_self_test()]
        + playbook.index_problems({*(load_json('task-runs.json', {}).get('tasks') or {}), 'event-listing-review'}),
        '工程は docs/task-playbook.md §3 の表のファイルしか読まない。分けたり移したりしたら表と § の参照を直す')

    # 13b. 書いているのに誰も読まない出力(昔の設計の名残)。
    # 2026-09-25 に棚卸しして、次が全部「参照はされているが出力が誰にも届かない」
    # 状態だった。13 の未参照スクリプト検査は「名前が出てくるか」しか見ないので
    # すべて素通りしていた。
    #   - crawl_events.py / discover_sources.py のレポート: 2026-08-10 の workflow
    #     統合で Issue 化の手順が落ち、6週間だれにも届いていなかった
    #   - 健全性・週次補完の Issue: 誰も読まず閉じもせず、127件溜まっていた
    #   - check_events.py / check_date_updates.py の GITHUB_OUTPUT: 読む step が無い
    # 見るのは3つ。どれも「書く側だけ残って読む側が消えた」形。
    #   (a) /tmp のファイルが1ファイルにしか出てこない(書いて終わり)
    #   (b) GITHUB_OUTPUT に書くキーを、どの workflow も steps.*.outputs.<key> で読まない
    #   (c) GitHub Issue を読み書きする。Issue はこのリポジトリで誰の受信箱でもない。
    #       人に届ける連絡は日次/週次メールに一本化している
    # 書いた直後に同じスクリプトが読む /tmp ファイル。2026-10-06 に check-links.sh を
    # 廃止して空になった
    _TMP_SELF_CONSUMED = set()
    _outs_files = (sorted(glob.glob(rp('scripts', '*.py'))) + sorted(glob.glob(rp('scripts', '*.sh')))
                   + [rp('build-detail-pages.py')]
                   + sorted(glob.glob(rp('.github', 'workflows', '*.yml'))))
    _outs_files = [f for f in _outs_files
                   if os.path.basename(f) != 'audit.py' and os.path.exists(f)]
    _tmp_occ = {}
    _orphan = []
    _wf_all = ''
    for f in _outs_files:
        if f.endswith('.yml'):
            _wf_all += open(f, encoding='utf-8').read()
    for f in _outs_files:
        body = open(f, encoding='utf-8').read()
        rel = os.path.relpath(f, rp())
        for t in set(re.findall(r'/tmp/[\w\-]+(?:\.[\w\-]+)*', body)):
            _tmp_occ.setdefault(t, set()).add(rel)
        if 'GITHUB_OUTPUT' in body:
            for k in sorted(set(re.findall(r'''(?:write\(\s*f?["']|echo\s+["']?)(\w+)=''', body))):
                if f'outputs.{k}' not in _wf_all:
                    _orphan.append(f'{rel}: GITHUB_OUTPUT の {k} を読む step が無い')
        code = '\n'.join(l for l in body.splitlines() if not l.lstrip().startswith('#'))
        if re.search(r'gh\s+issue\b|/issues\b|issues:\s*write', code):
            _orphan.append(f'{rel}: GitHub Issue を読み書きする(Issue は誰の受信箱でもない。'
                           '連絡はメールに一本化している)')
    for t, fs in sorted(_tmp_occ.items()):
        # workflow の中で書いて、同じ workflow の後の step で読むものは消費されている
        # (weekly-enrichment の /tmp/changes.txt。2026-09-30)
        if len(fs) == 1:
            _only = next(iter(fs))
            if _only.endswith('.yml') and open(rp(_only), encoding='utf-8').read().count(t) >= 2:
                continue
        if len(fs) == 1 and t not in _TMP_SELF_CONSUMED:
            _orphan.append(f'{next(iter(fs))}: {t} を書いているが読む側が無い')
    add('orphan_outputs', '書いているのに誰も読まない出力(旧設計の名残)', _orphan,
        '読む側を作る(日次/週次メールに載せる)か、書く側ごと消す。'
        '同じスクリプト内で消費しているなら _TMP_SELF_CONSUMED に理由つきで足す')

    # CI の push 経路。2026-09-04 の Daily Maintenance #160 は、生成物を含むコミットで
    # `git pull --rebase || true` を回して失敗した。生成物は remote 側も毎回書き換えるので
    # rebase は必ず衝突し、`|| true` が衝突を握り潰してリポジトリを rebase 途中の
    # detached HEAD に残す。その状態では2〜5回目の再試行が一度も成功しえない。
    # プレイブック §3 には「生成物の rebase は必ず衝突する」と 2026-08 から書いてあったが、
    # 規則は散文にしかなく、CI 側6本は全部その禁じ手を実装したままだった。
    # 復旧は scripts/ci-push.sh に集約したので、workflow が自前で push しないことを見る。
    ci_bad = []
    for f in sorted(glob.glob(rp('.github', 'workflows', '*.yml'))):
        bn = os.path.basename(f)
        body = open(f, encoding='utf-8').read()
        # コメント行は判定に使わない(この検査の説明文で自分が鳴るのを防ぐ)
        code = '\n'.join(l for l in body.splitlines()
                         if not l.lstrip().startswith('#'))
        if re.search(r'git\s+pull\s+--rebase|git\s+rebase\b', code):
            ci_bad.append(f'{bn}: 生成物を含む repo で rebase を使っている')
        if re.search(r'^\s*(if\s+)?git\s+push\b', code, re.M) \
                and 'scripts/ci-push.sh' not in code:
            ci_bad.append(f'{bn}: ci-push.sh を通さず自前で git push している')
    add('ci_push_bypassed', 'CIのpushが衝突復旧を持たない経路になっている',
        sorted(set(ci_bad)),
        'push は bash scripts/ci-push.sh "<msg>" ["<再生成コマンド>"] に寄せる。'
        'rebase は生成物で必ず衝突し、|| true で握り潰すと以後の再試行が全部死ぬ',
        severity='urgent')

    # 除外リストの実在確認。パス名を書き間違えても git の pathspec は黙って
    # 何も除外しないので、復旧が「生成物まで貼り直す」側に静かに倒れる。
    gen_list = rp('scripts', 'ci-generated-paths.txt')
    gen_missing = []
    try:
        for line in open(gen_list, encoding='utf-8'):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if not os.path.exists(rp(line.rstrip('/'))):
                gen_missing.append(line)
    except OSError:
        gen_missing.append('scripts/ci-generated-paths.txt が無い')
    # AdSense のタグが全頁に載っているか。2026-07-30 に撤去して 09-16 に戻した。
    # **撤去のときは sync-footers が毎ビルド消しており、sitelib の ADSENSE_HEAD は
    # 定義だけあって誰も使っていなかった。**入れ直したつもりで入っていない、が
    # 一番起きやすい形なので、実ファイルを数える。
    # 除外は2種類だけ。リダイレクトstub(広告を出す面ではない)と
    # Search Console の所有確認ファイル(Googleが中身を書き換えるなと言っている)。
    _ads_missing, _ads_wrong, _ads_on_noindex = [], [], []
    for _f in sorted(glob.glob(rp('*.html'))
                     + glob.glob(rp('*', '*.html'))
                     + glob.glob(rp('*', '*', 'index.html'))):
        _rel = os.path.relpath(_f, REPO)
        if os.path.basename(_f).startswith('google'):
            continue
        _h = _slurp(_f)
        if 'http-equiv="refresh"' in _h:
            continue                      # リダイレクトstub
        _m = re.search(r'<meta name="google-adsense-account" content="([^"]+)"', _h)
        _ni = 'content="noindex' in _h
        if _ni:
            # noindex の頁に広告のタグが載っていたら、それは載りすぎ。
            # AdSense の Valuable Inventory は「中身の無い頁に広告を出すな」。
            if _m or 'pagead2.googlesyndication.com' in _h:
                _ads_on_noindex.append(_rel)
            continue
        if not _m:
            _ads_missing.append(_rel)
        elif _m.group(1) != ADSENSE_CLIENT:
            _ads_wrong.append(f'{_rel}: {_m.group(1)}')
    add('adsense_tag_missing', 'AdSenseのタグが載っていない頁',
        sorted(_ads_missing)[:40],
        'sitelib.ANALYTICS_HEAD が唯一の持ち主。生成物は head_open か '
        'detail.html.tmpl の {{analyticsHead}} を通り、root直下の手書きHTMLは '
        'sync-footers が差し込む。どれかの経路から漏れている',
        severity='urgent')
    add('adsense_on_noindex', 'noindexの頁に広告のタグが載っている',
        sorted(_ads_on_noindex)[:40],
        'sitelib.adsense_head(noindex=True) は空を返す。'
        'そこを通っていない経路がある。終了30日超のアーカイブに広告を出すのは '
        'AdSense の Valuable Inventory(中身の無い頁に広告を出すな)に触れる。'
        'アフィリ枠を noindex 頁に出さない方針(2026-07-30)とも揃える',
        severity='urgent')

    add('adsense_client_mismatch', 'AdSenseのクライアントIDが違う頁',
        sorted(_ads_wrong),
        'sitelib.ADSENSE_CLIENT と一致させる。別IDが混ざると成果が別口に計上される',
        severity='urgent')

    add('ci_generated_paths_missing', '生成物リストに実在しないパスがある',
        sorted(gen_missing),
        'ci-push.sh が衝突復旧で除外する対象。綴りが合わないと除外が効かない',
        severity='urgent')

    # 巡回の観測結果(2026-10-07)。ci-push.sh は ci-snapshot-paths.txt のパスを
    # 差分から外したうえで「この回の版」を置き直す。差分から外すのは
    # ci-generated-paths.txt の役目なので、**両方に載っていないと働かない。**
    # 生成物リストにだけあると push 衝突のたびに巡回結果が黙って捨てられ
    # (2026-10-04 と 10-07 に cancel-watch.json で実際に落ちた)、
    # snapshot リストにだけあると差分にも残って同時に走った回と衝突する。
    snap_list = rp('scripts', 'ci-snapshot-paths.txt')
    _snap_bad = []
    _gen_lines = set()
    for _line in (open(gen_list, encoding='utf-8') if os.path.exists(gen_list) else []):
        _line = _line.strip()
        if _line and not _line.startswith('#'):
            _gen_lines.add(_line)
    for _line in (open(snap_list, encoding='utf-8') if os.path.exists(snap_list) else []):
        _line = _line.strip()
        if not _line or _line.startswith('#'):
            continue
        if not os.path.exists(rp(_line)):
            _snap_bad.append(f'{_line}: 実在しない')
        if _line not in _gen_lines:
            _snap_bad.append(f'{_line}: ci-generated-paths.txt に無い(差分に残って衝突する)')
    for _p in ('cancel-watch.json', 'coverage-gaps.json'):
        if _p in _gen_lines and not any(
                l.strip() == _p for l in (open(snap_list, encoding='utf-8')
                                          if os.path.exists(snap_list) else [])):
            _snap_bad.append(f'{_p}: 生成物リストにだけある(push 衝突で巡回結果が捨てられる)')
    add('ci_snapshot_paths_unpaired',
        '巡回結果の持ち越しリストと生成物リストが揃っていない',
        sorted(set(_snap_bad)),
        'scripts/ci-snapshot-paths.txt のパスは scripts/ci-generated-paths.txt にも置く。'
        'build-all.sh で作り直せない観測結果を生成物リストにだけ置くと、'
        'push が拒否された回の巡回結果を ci-push.sh が捨てる',
        severity='urgent')

    # 逆向き。**CIのコミットが触ったのに、除外リストにも「運ぶデータ」にも
    # 入っていないパス**を出す。ci-generated-paths.txt の冒頭は 2026-09-07 から
    # 「ci_generated_paths_drift が漏れを検出する」と書いていたが、
    # **その検査は書かれていなかった。**そのせいで cancel-watch.json と
    # coverage-gaps.json が毎回書き換わるのに除外リストに入らないまま残り、
    # 2026-09-15 に daily が衝突で落ちた(その回の更新は丸ごと捨てられた)。
    # 手順書が「機械が見張っている」と言っているのに見張っていないのが一番危ない。
    #
    # 運んでよいデータは明示する。ここに無いものが CI のコミットに出たら、
    # 「生成物なのか、運ぶべきデータなのか」を**その場で決めさせる**。
    _CI_CARRY_DATA = {
        'events.json', 'new-events.json', 'rejected-events.json',
        'new-inquiries.json', 'inquiries-processed.json',
        'pending-judgments.json', 'task-runs.json', 'check-results.json',
        'listing-policy.json', 'scripts/eyecatch-review.json',
        'images/',
        # 巡回結果だが build-all.sh では作り直せない(2026-09-23)。
        # organizer-posts.json は周期取得の持ち越し状態、staging/eyecatch/ は採否待ちの候補
        'organizer-posts.json', 'staging/eyecatch/', 'scripts/eyecatch-rejected.json',
        # 朝のタスクが直した記録(2026-09-29)。mailedOn はメールを送った回が付ける
        'auto-fix-log.json',
        # 日次メールを送った日(2026-10-06)。同じ日の2通目を止める
        'mail-state.json',
        # 検索の需要(2026-11-09)と表示の数字(2026-12-31)。Search Console と GA4 から週1回作る。build-all.sh では作れない
        'search-demand.json', 'traffic.json',
        # 検索の需要の手直しの記録(2026-11-17)。タスクが search-demand.py --log で足す
        'search-actions.json',
    }
    # 分け方の判定は1つ。**remote の版に乗せて build-all.sh を回し直したとき、
    # この回の情報が失われるか。**失われるなら運ぶデータ、失われないなら生成物。
    # 「毎回書き換わるか」でも「積み上げか」でもない。site-updates.json は
    # 積み上げだが track-updates.py が積み直して重複も弾くので生成物side。
    # 2026-09-17、これを確かめずに運ぶ側へ入れて daily を落とした。
    # 迷ったら実際に古い版へ戻して build-all.sh を回し、差分を見ること。
    _gen_prefixes, _gen_exact = [], set()
    for _line in (open(gen_list, encoding='utf-8') if os.path.exists(gen_list) else []):
        _line = _line.strip()
        if not _line or _line.startswith('#'):
            continue
        (_gen_prefixes.append(_line) if _line.endswith('/')
         else _gen_exact.add(_line))

    def _ci_covered(path):
        if path in _gen_exact or path in _CI_CARRY_DATA:
            return True
        return any(path.startswith(pre) for pre in
                   list(_gen_prefixes) + [d for d in _CI_CARRY_DATA if d.endswith('/')])

    _drift, _drift_seen = [], 0
    try:
        _shas = subprocess.run(
            ['git', 'log', '-5', '--format=%H',
             '--grep=^chore(daily)', '--grep=^chore(health)', '--grep=^chore(ops)'],
            cwd=REPO, capture_output=True, text=True).stdout.split()
        _shallow_skipped = 0
        for _sha in _shas:
            # **親が手元に無いコミットは判定しない(2026-09-16)。**
            # CI の checkout は fetch-depth: 10 で、CIコミットが立て込んだ日は
            # `git log -5` の後ろのほうが shallow の境界に当たる。境界の
            # コミットは親が無いので `git show` が**ツリー全体**を「変更」として
            # 並べ、`.gitignore` `CNAME` `404.html` のような手書きファイルが
            # まとめて未分類として出る。2026-09-16 の実測で 126件の urgent が
            # 出たが、完全な履歴を持つ手元で同じ監査を回すと 0件だった。
            # **毎日鳴る urgent は、そのうち中身を見ずに閉じられる。**
            # 上の except と同じで、判定できない回は鳴らさない側に倒す。
            _has_parent = subprocess.run(
                ['git', 'rev-parse', '-q', '--verify', f'{_sha}^^{{commit}}'],
                cwd=REPO, capture_output=True, text=True).returncode == 0
            if not _has_parent:
                _shallow_skipped += 1
                continue
            _files = subprocess.run(['git', 'show', '--name-only', '--format=', _sha],
                                    cwd=REPO, capture_output=True, text=True).stdout.split()
            if not _files:
                continue
            _drift_seen += 1
            for _f in _files:
                if not _ci_covered(_f):
                    _drift.append(f'{_f} ({_sha[:9]} が変更)')
    except Exception as e:                          # noqa: BLE001
        # shallow clone や git が無い環境では判定しない。鳴らさない側に倒す
        print(f'audit: ci_generated_paths_drift をたどれない: {e}', file=sys.stderr)
    # 2つのリストが食い違っていないか。**同じパスが両方に載っていたら矛盾。**
    # 2026-09-17、site-updates.json が ci-generated-paths.txt(生成物)と
    # _CI_CARRY_DATA(運ぶデータ)の両方に載った。定期タスクが前者を直したとき、
    # 後者が残っていることに誰も気づかなかった。drift 検査は
    # 「どちらかに載っているか」しか見ないので、両方に載っている状態は素通しだった。
    # **片方だけ直して終わり、を防ぐのはこの検査の役目。**
    _both = sorted((_gen_exact | {p for p in _gen_prefixes}) & _CI_CARRY_DATA)
    add('ci_path_classified_twice',
        '同じパスが生成物リストと運ぶデータの両方に載っている',
        _both,
        'どちらか一方にする。判定は「remote の版に乗せて build-all.sh を'
        '回し直したとき、この回の情報が失われるか」。失われるなら _CI_CARRY_DATA、'
        '失われないなら ci-generated-paths.txt。'
        '両方に載っていると、片方を直しても ci-push.sh の挙動が変わらない',
        severity='urgent')

    add('ci_generated_paths_drift',
        'CIのコミットが触るのに、生成物にもデータにも分類されていないパス',
        sorted(set(_drift)),
        'scripts/ci-generated-paths.txt に足す(次の巡回が上書きする観測結果なら)か、'
        'audit.py の _CI_CARRY_DATA に足す(失うと困るデータなら)。'
        'どちらにも無いと ci-push.sh が「運ぶべきデータ」と誤判定し、'
        '同時に走った回と衝突したときに daily ごと落ちる'
        + (f'。直近の CI コミット {_drift_seen} 件を見た'
           if _drift_seen else '。**CIコミットが1件も見えない'
           '(shallow clone か履歴不足)。この検査は効いていない**')
        + (f'(親が手元に無い {_shallow_skipped} 件は判定していない)'
           if _shallow_skipped else ''),
        severity='urgent')

    # workflow に直書きされたスクリプト。2026-09-10 に7本から6ブロック出した。
    # 直書きは (1) ローカルで実行できないので直す前に確かめられない、
    # (2) 自己テストを書く場所が無い、(3) 同じ処理が別の workflow にも
    # 増える、の3つを同時に起こす。実際 sync-events.yml のカード挿入は
    # 直書きだったせいでローカルのビルドから漏れ、手で足した回のカードが
    # 作られなかった(2026-08-31)。人が気づく前に鳴らす。
    inline = []
    for f in sorted(glob.glob(rp('.github', 'workflows', '*.yml'))):
        bn = os.path.basename(f)
        code = '\n'.join(l for l in open(f, encoding='utf-8').read().splitlines()
                         if not l.lstrip().startswith('#'))
        for m in re.finditer(r'^\s*(?:[\w"\$\{\}]+=\S*\s+)*'
                             r'(python3?|node|ruby|perl)\b[^\n|]*<<', code, re.M):
            inline.append(f'{bn}: {m.group(1)} のヒアドキュメント')
        for m in re.finditer(r'\b(?:cat|tee)\b[^\n]*<<[^\n]*\.(py|js|sh)\b', code):
            inline.append(f'{bn}: スクリプトファイルを YAML から書き出している')
    # CI の衛生。2026-09-10 に棚卸しして、3本に timeout が無く、
    # メール送信の第三者 action がタグ参照のままだったのを直した。
    # どちらも「事故が起きるまで誰も見ない」種類なので機械に見張らせる。
    #   timeout 無し … 既定は6時間。1本ハングすると無料枠を1日で溶かす
    #   タグ参照   … タグは動かせる。相手のリポジトリが乗っ取られた日に
    #                secrets(GMAIL_APP_PASSWORD 等)がそのまま渡る
    _TRUSTED_ACTION_OWNERS = ('actions', 'github')   # GitHub 自身のものは major タグでよい
    _ci_no_timeout, _ci_unpinned = [], []
    for f in sorted(glob.glob(rp('.github', 'workflows', '*.yml'))):
        bn = os.path.basename(f)
        _src = open(f, encoding='utf-8').read()
        # PyYAML は runner に必ずあるとは限らない。監査が依存を増やして
        # 落ちるほうが困るので、job の切れ目だけを行頭の字下げで読む
        _jobs = [(m.group(1), m.start()) for m in
                 re.finditer(r'^  ([A-Za-z0-9_-]+):\s*$', _src, re.M)]
        _jobs = [(n, o) for n, o in _jobs
                 if _src.rfind('\njobs:', 0, o) > _src.rfind('\non:', 0, o)]
        for _i, (_jn, _o) in enumerate(_jobs):
            _end = _jobs[_i + 1][1] if _i + 1 < len(_jobs) else len(_src)
            if not re.search(r'^\s*timeout-minutes:\s*\d+', _src[_o:_end], re.M):
                _ci_no_timeout.append(f'{bn}: job {_jn}')
        # `- uses:` と `  uses:` の両方。前者を落として checkout を見逃していた
        for _m in re.finditer(r'^\s*(?:-\s*)?uses:\s*([^\s#]+)', _src, re.M):
            _ref = _m.group(1)
            if _ref.startswith('.') or '@' not in _ref:
                continue
            _repo, _at = _ref.rsplit('@', 1)
            if _repo.split('/')[0] in _TRUSTED_ACTION_OWNERS:
                continue
            if not re.fullmatch(r'[0-9a-f]{40}', _at):
                _ci_unpinned.append(f'{bn}: {_ref}')
    add('ci_job_no_timeout', 'CIのjobに timeout-minutes が無い',
        sorted(set(_ci_no_timeout)),
        '既定は6時間。1本ハングすると無料枠がその日で尽きる。'
        'そのjobの実測の2倍くらいを入れる')
    add('ci_action_unpinned', '第三者のactionをタグで参照している',
        sorted(set(_ci_unpinned)),
        'タグは動かせる。40桁のcommit SHAで固定して、横にバージョンを'
        'コメントで書く。git ls-remote <repo> refs/tags/<tag> でSHAが取れる')

    add('workflow_inline_code', 'workflowにスクリプトを直書きしている',
        sorted(set(inline)),
        'scripts/ 配下の実行可能なファイルに出して run: python3 scripts/x.py で呼ぶ。'
        '直書きはローカルで実行できず、自己テストも書けない',
        severity='urgent')

    # 時間軸の規則の一貫性。開始日(date)を単一の時間キーにすると、同じ原因から
    # 逆向きの事故が2つ出る(2026-08-20に是正)。
    #   1. 会期の長い回が開始日の古さで一覧の先頭に居座る
    #   2. date >= today を外れるので、開催中の回がランディングで終了扱いに落ちる
    # 「今」の定義は sitelib(event_phase / list_sort_key)が単一情報源。
    # 規則を持ち込み直したコードを毎ビルドで拾う。
    ongoing_now = [e for e in events if event_phase(e) == 'ongoing']
    add('ongoing_events', f'現在開催中のイベント(会期{LONG_RUN_DAYS}日以上は一覧の「開催中」枠)',
        sorted(f"{e.get('slug')}({e.get('date')}〜{e.get('dateEnd') or e.get('date')}"
               f"/{event_days(e)}日{'/長期' if is_long_run(e) else ''})"
               for e in ongoing_now),
        'status は upcoming のままでよい。past にすると一覧から消える。'
        '開催期間中は必ず出るので、減らす対象ではない', severity='metric')

    add('ongoing_marked_past', '開催中なのに status が upcoming でないイベント',
        sorted(e.get('slug') or '' for e in ongoing_now
               if e.get('status') != 'upcoming'),
        'auto-status-jst.py は dateEnd で判定する。ここに出るのは手で書き換えた回')

    # 開始日を単独の時間キーにしているコードの検出。
    # sitelib の event_phase / is_upcoming / list_sort_key / split_ongoing を
    # 経由しない生の比較・ソートが入ると、上の2つの事故がまた起きる。
    START_ONLY_PATTERNS = [
        # sorted(..., key=lambda e: e.get('date'...)) のような開始日単独ソート
        (re.compile(r"key\s*=\s*lambda\s+\w+\s*:\s*\w+\.get\(\s*'date'"),
         '開始日だけでソートしている'),
        # e.get('date') >= today のような開始日での開催予定判定
        (re.compile(r"\.get\(\s*'date'\s*(?:,[^)]*)?\)\s*[<>]=?\s*today"),
         '開始日だけで開催予定を判定している'),
    ]
    # 終了側・開催履歴の降順、max/min、明示マーカーは開始日基準で正しい。
    START_ONLY_ALLOW = re.compile(r'reverse\s*=\s*True|\bmax\(|\bmin\(|start-date-ok')
    start_only = []
    for f in (sorted(glob.glob(rp('scripts', '*.py'))) + [rp('build-detail-pages.py')]):
        bn = os.path.basename(f)
        if bn in ('sitelib.py', 'audit.py'):
            continue
        try:
            src = open(f, encoding='utf-8').read()
        except OSError:
            continue
        for i, line in enumerate(src.splitlines(), 1):
            if START_ONLY_ALLOW.search(line):
                continue
            for rx, why in START_ONLY_PATTERNS:
                if rx.search(line):
                    start_only.append(f'{bn}:{i} {why}')
    # フロント側(index.html のインラインJS)にも規則を再実装させない。
    try:
        idx = open(rp('index.html'), encoding='utf-8').read()
    except OSError:
        idx = ''
    for bad, why in (('function getCardDate', 'index.html に日付解釈の再実装がある'),
                     ('function autoExpireEvents', 'index.html に終了判定の再実装がある')):
        if bad in idx:
            start_only.append(f'index.html {why}')
    # トップの絞り込みは top-filter.js に外出しした(2026-09-08)。
    # index.html だけを見ていると「使っていない」と誤検知する。
    try:
        _tf_src = open(rp('top-filter.js'), encoding='utf-8').read()
    except OSError:
        _tf_src = ''
    if idx and 'AEN_LIST' not in idx and 'AEN_LIST' not in _tf_src:
        start_only.append('トップが status-auto.js の並び替え(AEN_LIST)を使っていない')
    add('start_date_only_ordering', '開始日を単独の時間キーにしているコード',
        sorted(set(start_only)),
        'sitelib の event_phase / is_upcoming / list_sort_key / split_ongoing を使う')

    # 一覧UIの二重実装。イベントカード・行きたい・もっと見るは
    # sitelib.event_card_html と list-ui.js が単一情報源(2026-08-20に統合)。
    # 以前はランディング106枚が landing-card という別実装で、画像・ステータス
    # バッジ・行きたいが出ず、status-auto.js も効かなかった。
    dup_ui = []
    try:
        glp = open(rp('scripts', 'generate-landing-pages.py'), encoding='utf-8').read()
    except OSError:
        glp = ''
    if 'landing-card' in glp and 'event_card_html' not in glp:
        dup_ui.append('generate-landing-pages.py がイベントカードを自前で組んでいる')
    if re.search(r'\.landing-card[^\n]*\{', glp):
        dup_ui.append('generate-landing-pages.py にインラインCSSが戻っている(style.cssへ)')
    for f in ('index.html', 'ikitai.html'):
        try:
            h = open(rp(f), encoding='utf-8').read()
        except OSError:
            continue
        for fn in ('getFavs', 'toggleFav', 'syncFavUI', 'initLoadMore', 'loadMoreEvents'):
            if f'function {fn}(' in h:
                dup_ui.append(f'{f} に {fn} の再実装がある(list-ui.jsが単一実装)')
        if 'list-ui.js' not in h:
            dup_ui.append(f'{f} が list-ui.js を読んでいない')
    # ランディングがイベントカードを .landing-card で出していないか(生成物側)
    lc_event = []
    for f in glob.glob(rp('pref', '*', 'index.html')) + glob.glob(rp('region', '*', 'index.html')):
        try:
            h = open(f, encoding='utf-8').read()
        except OSError:
            continue
        if 'lc-date' in h:
            lc_event.append(os.path.relpath(f, REPO))
    add('list_ui_duplication', '一覧UIが二重実装になっている',
        sorted(set(dup_ui)) + sorted(lc_event)[:10],
        'カードは sitelib.event_card_html、行きたい/もっと見るは list-ui.js')

    # 節の見出しに、その節に何が載っているかが書かれているか。
    # 「終了したイベント」だけだと全件あるように見えるが、トップは
    # PAST_KEEP_DAYS で切った直近ぶんしか載っていない(2026-08-20)。
    note_missing = []
    for f in ([rp('index.html')] + glob.glob(rp('pref', '*', 'index.html'))
              + glob.glob(rp('region', '*', 'index.html'))):
        try:
            h = open(f, encoding='utf-8').read()
        except OSError:
            continue
        # ongoingHeading は 2026-09-18 に廃止(開催中は本体の一覧に混ぜる)
        for m in re.finditer(r'id="(pastEventsHeading|upcomingHeading)"([^>]*)>(.*?)</h[23]>',
                             h, re.S):
            body = m.group(3)
            if 'display:none' in m.group(2):
                continue          # 空の節は見出しごと非表示
            if 'section-heading-note' not in body:
                note_missing.append(f'{os.path.relpath(f, REPO)} #{m.group(1)}')
    add('section_note_missing', '節の見出しに載っている範囲が書かれていない',
        sorted(set(note_missing))[:20],
        'sitelib.section_heading_html を使う。トップは sync-index-cards.py が同期')

    # 会場URLの読みやすさ。safe_slug は日本語を落とすので VENUE_ROMAJI に
    # 無い会場はハッシュURL(/venue/v-xxxxxxxx/)になる。
    # 掲載が増えた会場を人が拾えるよう候補を出す。しきい値は sitelib。
    # ローマ字を足すと既存URLが変わるので、追加は必ず
    # VENUE_SLUG_REDIRECTS に旧slugを残してから行う。
    v_groups = defaultdict(list)
    for e in events:
        loc = (e.get('location') or '').strip()
        if is_vague_venue(loc):
            continue
        v_groups[venue_key(loc)].append(e)
    romaji_cand = []
    for k, evs in v_groups.items():
        if len(evs) < VENUE_ROMAJI_MIN_EVENTS:
            continue
        if venue_slug(k).startswith('v-'):
            romaji_cand.append(f'{venue_display(k)}({len(evs)}件) → /venue/{venue_slug(k)}/')
    add('venue_slug_romaji_candidates',
        f'掲載{VENUE_ROMAJI_MIN_EVENTS}件以上でURLがハッシュのままの会場',
        sorted(romaji_cand),
        'sitelib._VENUE_ROMAJI_RAW にローマ字を足す。旧slugは必ず '
        '_VENUE_REDIRECTS_RAW に残す(URLが変わるため)')

    # 同じ施設が会場ページで割れている(2026-10-09)。
    #     location に区画(部屋・階・棟・広場)まで書いた回は venue_key が区画ごとに
    #     別の値になり、同じ施設の回が別々の会場ページに割れる(1件ずつなら頁が立たない)。
    #     判定は sitelib.venue_split_groups が単一情報源。
    #     2026-10-09 に28組: 志摩中央公園は「屋根付きプロムナード」の2件だけで別の頁が立ち、
    #     オキボタ(サンシャインシティ)は4回とも区画違いで頁が無く、同日に足した
    #     Lier.多肉フェスティバルの福山2回は「小ホールE」「小ホールF」で割れていた。
    #     修正前のデータで28組、修正後0組を確認。区画の語を持たない愛称違い
    #     (せんだい農業園芸センター「みどりの杜」/「研修室」)は拾わない。片方だけ区画の語だと
    #     「大阪南港 ATCホール」と「大阪南港 インテックス」のような別施設を拾うため。
    split_items = []
    for _pref, _short, _keys in venue_split_groups(events):
        split_items.append(f'{_pref} ' + ' / '.join(
            f'{k}({len(v_groups.get(k, []))}件)' for k in _keys))
    add('venue_key_split', '同じ施設が会場ページで割れている(location に区画まで書いている)',
        sorted(split_items),
        'location を施設名(＋住所の括弧書き)に揃え、区画は venue に「施設名 区画」で書く'
        '(venue が無い回は旧 location の名前部分を venue に移す。消すと区画が分からなくなる)。'
        '頁が立っていた旧slugは sitelib._VENUE_REDIRECTS_RAW に残し、3件以上になった会場は '
        '_VENUE_ROMAJI_RAW に足す。別の施設なら sitelib.VENUE_SPLIT_OK に理由付きで足す')

    # 同じ施設が名前の挿入違いで会場ページに割れている。
    #     片方の名前の途中に語が挿入された形(「平田ナーセリー小戸店」と「平田ナーセリー 福岡西区小戸店」)。
    #     置換(「静岡展示場」と「浜松展示場」)は別施設なので拾わない。
    vv_by_pref = defaultdict(set)
    for e in events:
        loc = (e.get('location') or '').strip()
        if loc and not is_vague_venue(loc):
            vv_by_pref[e.get('prefecture') or ''].add(venue_key(loc))
    vv_items = []
    for _p, _ks in vv_by_pref.items():
        _ks = sorted(_ks)
        for _i, _a in enumerate(_ks):
            for _b in _ks[_i + 1:]:
                _s, _l = sorted((re.sub(r'\s+', '', _a), re.sub(r'\s+', '', _b)), key=len)
                if _s == _l or (len(_s) >= 5 and len(_l) > len(_s) and any(
                        _l.startswith(_s[:j]) and _l.endswith(_s[j:]) for j in range(3, len(_s) - 1))):
                    vv_items.append(f'{_p} {_a}({len(v_groups.get(_a, []))}件) / {_b}({len(v_groups.get(_b, []))}件)')
    add('venue_name_variant', '同じ施設の会場名が語の挿入違いで割れている',
        sorted(vv_items),
        '同じ施設なら location / venue / mapQuery を揃え、頁が立っていた旧slugは '
        'sitelib._VENUE_REDIRECTS_RAW に残す', severity='info')

    # 詳細頁の「同会場の他イベント」が会場ページの束ね方と食い違う(2026-10-09)。
    #     build-detail-pages は生の location 文字列で束ねていたので、住所の括弧書きの
    #     有無だけで同じ会場の回が節から落ち(80頁。52頁は節ごと出ていなかった)、
    #     見出しには住所の括弧書きまで出ていた
    #     (「プロトリーフ二子玉川本店（東京都世田谷区玉川3丁目17-1 …）で開催される他のイベント」)。
    #     会場ページは venue_key で束ねるので、同じサイトの中で「同じ会場」の範囲が2通りあった。
    #     生成物を見る(機能確認): 同じ会場の回が、開催履歴の節とこの節のどちらかに出ているか(2026-12-31 から
    #     2つの節に同じ回を並べない)、束の外の回が混ざっていないか、会場の頁へのリンクがあるか、
    #     見出しに住所の括弧書きが出ていないか。
    _vh_sec = re.compile(r'data-kicker="(SERIES|ORGANIZER|VENUE)">(.*?)</h2>\s*<div class="mini-grid">(.*?)</div>(.*?)</div>', re.S)
    _vh_addr = re.compile(r'[（(](?:' + '|'.join(map(re.escape, _P2R)) + ')')
    vh_bad = []
    for e in events:
        try:
            with open(rp('events', f"{e.get('slug')}.html"), encoding='utf-8') as f:
                _pg = f.read()
        except OSError:
            continue
        _sec = {k: (h, set(re.findall(r'href="/events/([^"]+)\.html"', cards)), tail)
                for k, h, cards, tail in _vh_sec.findall(_pg)}
        _h, _got, _ = _sec.get('VENUE') or ('', set(), '')
        _above = (_sec.get('SERIES') or _sec.get('ORGANIZER') or ('', set(), ''))[1]
        _loc = (e.get('location') or '').strip()
        _grp = set() if is_vague_venue(_loc) else \
            {x['slug'] for x in v_groups.get(venue_key(_loc), []) if x.get('slug') != e.get('slug')}
        if len(_got) != min(5, len(_grp - _above)) or _got - _grp or _got & _above:
            vh_bad.append(f"{e.get('slug')}: 節に{len(_got)}件(上の節と{len(_got & _above)}件重複) / 会場ページの束では{len(_grp)}件")
        elif _grp and not any('href="/venue/' in t for _, _, t in _sec.values()):
            vh_bad.append(f"{e.get('slug')}: 会場の頁へのリンクが無い")
        elif _vh_addr.search(_h):
            vh_bad.append(f"{e.get('slug')}: 見出しに住所「{_h[:40]}」")
    add('venue_history_drift', '詳細頁の「同会場の他イベント」が会場ページの束ね方と食い違う',
        sorted(vh_bad),
        'build-detail-pages.py の同会場の束ねは sitelib.venue_key、見出しは sitelib.venue_display を使う。'
        '生の location で束ねると住所の括弧書きの有無だけで同じ会場の回が落ちる')

    # VENUE_ROMAJI に書いたが頁が立たないキー(会場ページは2件以上のみ)。
    # 表記が変わって当たらなくなった項目が残ると、次に同じ会場を足すときに
    # 二重定義になる。
    unused_romaji = sorted(k for k in VENUE_ROMAJI
                           if len(v_groups.get(k, [])) < 2)
    add('venue_romaji_unused', 'VENUE_ROMAJIにあるが会場ページが立たないキー',
        unused_romaji, '会場名の表記が変わって当たらなくなった項目。消すか合わせる',
        severity='info')

    # タグも同じ。index 対象のタグ頁がハッシュの URL のまま公開されると、後でローマ字にしたとき URL が変わる
    _tag_n = defaultdict(int)
    for e in events:
        for t in set(e.get('tags') or []):
            _tag_n[t] += 1
    tag_cand = sorted(f'{t}({n}件) → /tag/{tag_slug(t)}/' for t, n in _tag_n.items()
                      if n >= sitelib.LANDING_INDEX_MIN and tag_slug(t) not in sitelib.TAG_ROMAJI.values())
    for _old, _t in sitelib.TAG_SLUG_REDIRECTS.items():
        if _t not in sitelib.TAG_ROMAJI:
            tag_cand.append(f'TAG_SLUG_REDIRECTS {_old} の宛先 {_t} が TAG_ROMAJI に無い')
        elif not os.path.isfile(rp('tag', _old, 'index.html')):
            tag_cand.append(f'{_old}: 中継頁が生成されていない')
    add('tag_slug_romaji_candidates',
        f'掲載{sitelib.LANDING_INDEX_MIN}件以上でURLがハッシュのままのタグ', tag_cand,
        'sitelib.TAG_ROMAJI にローマ字を足し、旧slugを TAG_SLUG_REDIRECTS に残す(URLが変わるため)',
        severity='info')

    # 中継頁の健全性。宛先が無い / 現役slugと衝突しているとリダイレクトが壊れる。
    rd_bad = []
    for old_slug, dest_key in VENUE_SLUG_REDIRECTS.items():
        if not os.path.isdir(rp('venue', old_slug)):
            rd_bad.append(f'{old_slug}: 中継頁が生成されていない')
            continue
        if dest_key is None:
            continue
        dest = venue_slug(dest_key)
        if dest == old_slug:
            rd_bad.append(f'{old_slug}: 宛先が自分自身')
        elif not os.path.isfile(rp('venue', dest, 'index.html')):
            rd_bad.append(f'{old_slug} → /venue/{dest}/ が存在しない')
    add('venue_redirect_broken', '会場ページの旧URL中継が壊れている', sorted(rd_bad),
        'sitelib._VENUE_REDIRECTS_RAW の宛先会場名を実データに合わせる')

    # JSでのローカルタイムゾーン依存の日付計算。
    # 「今日」はJSTで決まるので、閲覧者のタイムゾーンを混ぜてはいけない。
    # 正しい形は new Date(Date.now() + 9*3600000) + getUTC*() だけで足り、
    # getTimezoneOffset() も setHours(0,...) も要らない。出てきたら誤り。
    # 2026-08-29: getTime() に getTimezoneOffset() を足していたため
    # JSTの閲覧者だけ 0:00〜9:00 に前日と判定され、
    # 「本日開催」が「明日開催」と出ていた(status-auto.js と affiliate.js)。
    tz_bad = []
    _tz_re = re.compile(r'getTimezoneOffset|setHours\(\s*0\s*,')
    for f in sorted(glob.glob(rp('*.js'))):
        try:
            src = open(f, encoding='utf-8').read()
        except OSError:
            continue
        for i, line in enumerate(src.splitlines(), 1):
            if line.lstrip().startswith('//'):
                continue          # 注意書きは対象外
            if _tz_re.search(line):
                tz_bad.append(f'{os.path.basename(f)}:{i} {line.strip()[:70]}')
    add('js_local_timezone_math', 'JSが閲覧者のタイムゾーンで日付を計算している',
        sorted(tz_bad),
        'JSTの暦日は new Date(Date.now()+9*3600000) と getUTC*() で出す。'
        '境界は scripts/test-date-boundary.js が検証する')

    # 日付境界テストがビルドチェーンに載っているか(外されたら気づけない)
    try:
        _ba = open(rp('scripts', 'build-all.sh'), encoding='utf-8').read()
    except OSError:
        _ba = ''
    add('date_boundary_test_unwired', '日付境界テストがbuild-all.shから外れている',
        [] if 'test-date-boundary.js' in _ba else ['scripts/build-all.sh'],
        '生成物を見ても分からない不具合なので、生成前に落とす')

    # 14. workflowが参照するsecretの一覧(未設定だと黙って空になる)
    add('workflow_secrets', 'workflowが参照しているsecret',
        sorted(set(re.findall(r'secrets\.([A-Z_][A-Z0-9_]*)', wf))),
        '未設定でも多くのstepは失敗せず黙って空値で動く。'
        'これは使用中のsecretの棚卸しで、減らす対象ではない', severity='metric')

    # 地域分類の整合。events.json の region が sitelib の定義と一致しているか、
    # REGION_ROMAJI に無い地域名(=ハッシュURLの頁を生む)が混ざっていないかを見る。
    # 各スクリプトが独自定義を持っていて沖縄と山梨・長野で割れていた(2026-07-31に統合)。
    region_bad = []
    try:
        for e in events:
            pref = (e.get('prefecture') or '').strip()
            reg = (e.get('region') or '').strip()
            want = sitelib.pref_to_region(pref) if pref else None
            if want and reg and reg != want:
                region_bad.append(f"{e.get('slug')}: {pref}={reg} (定義では{want})")
            elif reg and reg not in sitelib.REGION_ROMAJI:
                region_bad.append(f"{e.get('slug')}: region={reg} はREGION_ROMAJIに無い")
    except Exception as _e:
        region_bad.append(f'検査失敗: {_e}')
    add('region_mismatch', 'regionが地域定義と不一致 / スラッグ未定義', sorted(set(region_bad)),
        '定義の単一情報源は scripts/sitelib.py の PREF_TO_REGION')

    # 15. 楽天商品キャッシュの網羅率
    links = load_json('affiliate-links.json', {})
    kws = set()
    for it in (links.get('common') or []):
        kws.add(it.get('keyword'))
    for grp in ('guides', 'categories'):
        for v in (links.get(grp) or {}).values():
            for it in v:
                kws.add(it.get('keyword'))
    # 楽天は2026-07-30からブラウザ側で都度取得+localStorageキャッシュに移行した。
    # サーバー側の事前キャッシュは403で不可のため、ここでは設定の有無だけ検査する。
    rk = (links.get('asp') or {}).get('rakuten') or {}
    missing_cfg = [k for k in ('applicationId', 'accessKey', 'apiEndpoint', 'affiliateId')
                   if not rk.get(k)]
    # 16b. index.html のカード属性が events.json と食い違っていないか。
    #      カードの data-date / data-status は status-auto.js が
    #      「開催中 / これから開催 / 終了」の振り分けに使う。古いまま残ると
    #      データは正しいのに一覧から消える。JSON-LDや詳細ページは再生成されるので
    #      他の検査は全部通り、誰も気づけない。
    #      2026-08-27に発覚: 木更津園芸市は 8/11→8/29 に直っていたのに
    #      カードが data-date="2026-08-11" data-status="past" のままで、
    #      9日間「終了したイベント」の節に隠れていた。同種が22件あった。
    #      直し方は `python3 scripts/sync-index-cards.py`。
    _card_attr_bad = []
    try:
        with open(rp('index.html'), encoding='utf-8') as f:
            _idx = f.read()
    except OSError:
        _idx = ''
    if _idx:
        _ev_by_slug = {e.get('slug'): e for e in events if e.get('slug')}
        for _tag in re.findall(r'<div class="event-card[^>]*>', _idx):
            _sm = re.search(r'data-slug="([^"]+)"', _tag)
            if not _sm:
                continue
            _e = _ev_by_slug.get(_sm.group(1))
            if not _e:
                continue
            _want = {
                'date': _e.get('date') or '',
                'date-end': _e.get('dateEnd') or _e.get('date') or '',
                'status': _e.get('status') or '',
                'prefecture': _e.get('prefecture') or '',
                'region': _e.get('region') or '',
            }
            for _k, _v in _want.items():
                _am = re.search(r'data-%s="([^"]*)"' % _k, _tag)
                _got = _am.group(1) if _am else None
                if _got != _v:
                    _card_attr_bad.append(
                        f"{_sm.group(1)}: data-{_k} 頁={_got!r} data={_v!r}")
    # 本文（日付・タイトル・説明文）も同じ理由で古いまま残る。
    # 属性より実害が直接的で、来場者が読む文字そのものが間違う。
    # 2026-08-27時点で26件（説明文22・日付5・タイトル1）。
    # 「第8回 花友フェスタ 2026」のように前回開催の名前が残っている回もあった。
    _card_body_bad = []
    if _idx:
        _chunks = re.split(r'(?=<div class="event-card" )', _idx)
        for _ch in _chunks:
            _sm = re.search(r'data-slug="([^"]+)"', _ch)
            if not _sm:
                continue
            _e = _ev_by_slug.get(_sm.group(1))
            if not _e:
                continue
            _dm = re.search(r'<span class="event-date">([^<]*)</span>', _ch)
            _tm = re.search(r'<h\d class="event-title">([^<]*)</h\d>', _ch)
            _pm = re.search(r'<p class="event-description">(.*?)</p>', _ch, re.S)
            # 頁の側は & や < がエスケープされている。戻さずに比べると
            # 名前に & を含む回が永久に不一致として出続ける
            # (2026-08-31「ビカクシダ板付け相談会 & 即売会」で検出)
            _ue = _htmllib.unescape
            if _dm and _ue(_dm.group(1)) != compact_date(_e):
                _card_body_bad.append(
                    f"{_sm.group(1)}: 日付 頁={_dm.group(1)!r} data={compact_date(_e)!r}")
            if _tm and _ue(_tm.group(1)) != (_e.get('name') or ''):
                _card_body_bad.append(
                    f"{_sm.group(1)}: 名称 頁={_tm.group(1)[:24]!r} data={(_e.get('name') or '')[:24]!r}")
            if _pm and _ue(_pm.group(1)).strip() != (_e.get('description') or '').strip():
                _card_body_bad.append(f"{_sm.group(1)}: 説明文が古い")
    add('index_card_body_drift', 'トップのカード本文がevents.jsonと不一致(古い日付・名称が出る)',
        sorted(_card_body_bad),
        '来場者が読む文字そのものが古い。scripts/sync-index-cards.py で直す')

    add('index_card_attr_drift', 'トップのカード属性がevents.jsonと不一致(一覧から消える)',
        sorted(_card_attr_bad),
        'status-auto.js がこの属性で開催中/終了を振り分けるため、'
        '古いと正しいデータでも一覧に出ない。scripts/sync-index-cards.py で直す')

    # 15e. トップの「開催予定 N件」バッジ。**中止の回を数えていないか。**
    #      status は日付だけで決まるので、中止が告知された回も開催日までは
    #      'upcoming' のまま残る。バッジがそれを直接数えていたため、
    #      collect-plants-2026-09(熊本地震で中止)を含む 162 を出していた。
    #      listing-policy の cancelledOrPostponed.afterListing は
    #      「is_cancelled が …・件数バッジから外す」と書いてあり、
    #      **規則の側では既に外れていることになっていた。**
    #      数え方が単一情報源から外れた瞬間に、規則の文面だけが正しくなる。
    _badge_bad = []
    _bm = re.search(r'<span class="event-count" id="eventCount">(\d+)件</span>',
                    _idx or '')
    if _bm:
        _want = sum(1 for _e in events if is_upcoming(_e))
        if int(_bm.group(1)) != _want:
            _badge_bad.append(
                f"トップの開催予定バッジ 頁={_bm.group(1)}件 / "
                f"sitelib.is_upcoming={_want}件")
    add('index_badge_count_drift', 'トップの開催予定バッジがis_upcomingと不一致',
        _badge_bad,
        '数え方を sitelib.is_upcoming に寄せる。中止の回を数に入れない。'
        'scripts/sync-index-cards.py で直す')

    # 15f. **そのバッジを閲覧者のブラウザが数え直している。**
    #      15e は生成された HTML の数字しか見ない。status-auto.js は
    #      読み込み後に .event-card を数えて textContent を上書きするので、
    #      HTML が正しくても本番の表示は別の数字になる。
    #      2026-09-13 に sync-index-cards.py の数え方を直したが、
    #      repo の index.html が 157 のまま本番の表示は 158 だった
    #      (中止の collect-plants-2026-09 を JS が数えていた。2026-09-14 発覚)。
    #      **生成物を見る検査は、生成物を書き換えるコードを見ていない。**
    #      JS 側の単一実装 AEN_COUNT.upcoming が中止を外していることを見る。
    _js_badge = []
    try:
        _sa = open(rp('status-auto.js'), encoding='utf-8').read()
    except OSError:
        _sa = ''
    if _sa:
        _m = re.search(r'AEN_COUNT\s*=\s*\{(.{0,400}?)\}\s*;', _sa, re.S)
        if not _m:
            _js_badge.append('status-auto.js に AEN_COUNT が無い'
                             '(バッジの数え方が単一実装から外れている)')
        elif '.event-card:not(.event-cancelled)' not in _m.group(1):
            _js_badge.append('AEN_COUNT.upcoming が中止の回を除外していない')
        # 開催中の節を廃した(2026-09-18)ので一覧は1つ。数えるのは AEN_COUNT.upcoming だけ
        if re.search(r"countBadge\.textContent", _sa) and \
           not re.search(r'=\s*AEN_COUNT\.upcoming\([^)]*\)\s*;', _sa):
            _js_badge.append('バッジの代入が AEN_COUNT.upcoming を通っていない')
    add('js_badge_counts_cancelled', 'バッジをJSが数え直すとき中止の回を含めている',
        _js_badge,
        'status-auto.js の AEN_COUNT.upcoming に寄せる。'
        'sitelib.is_upcoming と同じ集合を返すこと')

    # 16c. 他所に載っていて当サイトに無いイベント（取りこぼし）。
    #      2026-08-27、「今週末の関東は？」に答えられなかった。掲載2件に対して
    #      実際は関東で10件以上、9月は全国で42件の未掲載があった。
    #      **そのとき audit は urgent 0 / info 0 だった。**
    #      手元のデータの整合性は完璧で、外の世界に対して欠けていることを
    #      誰も見ていなかった。イベント掲載サイトにとってこれがいちばん重い。
    #      scripts/coverage-sweep.py が毎日書き出す coverage-gaps.json を読む。
    _cov = load_json('coverage-gaps.json', {})
    _cov_gaps = _cov.get('gaps') or []
    _cov_err = _cov.get('errors') or []
    _swept = str(_cov.get('sweptOn') or '')
    # 2026-10-19: coverage-gaps.json は daily の巡回時点のスナップショット。
    # 巡回の後に朝のタスクが掲載すると、載せた回が翌日まで「無い」候補に残り、
    # 次のタスクが裏取りをやり直す(agaveJAM 3rd・福山deマルシェ第8回で発生)。
    # 現在の events.json と coverage-sweep.matches で引き直し、載っていれば
    # 候補から外して coverage_gap_stale に分ける。
    _cov_stale_items, _cov_hidden, _cov_rejudge_err = [], [], ''
    try:
        import importlib.util as _ilu
        _sp = _ilu.spec_from_file_location(
            '_cov_sweep', os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       'coverage-sweep.py'))
        _csm = _ilu.module_from_spec(_sp)
        _sp.loader.exec_module(_csm)
        # 照合は巡回と同じ judge(2026-11-05)。以前は全部の候補を名前どうし(bare)で
        # 会期の掛かる全国の回に当てていたので、5文字以上の語1つで別の県の回に当たり、
        # 本物の取りこぼしを「掲載済みになった」と外していた(巡回の照合と同じ型)。
        # 県・別名・場所は coverage-gaps.json の候補が持っている(GAP_HINTS)。
        # 巡回の後に見送りを記録した回も同じく分ける(次の巡回で消える)
        _cov_by_day, _cov_rej = _csm.build_index()
        _cov_days = int(_cov.get('daysAhead') or 45)
        _keep = []
        for g in _cov_gaps:
            _gd = str(g.get('date') or '')
            _verdict, _ = _csm.judge(str(g.get('title') or ''), _gd, str(g.get('source') or ''),
                                     _cov_by_day, _cov_rej, _cov_days,
                                     {k: g[k] for k in _csm.GAP_HINTS if g.get(k)})
            if _verdict in ('掲載済み', '見送り'):
                _cov_stale_items.append(f"{_gd} {str(g.get('title'))[:90]}({_verdict})")
            else:
                _keep.append(g)
        _cov_gaps = _keep
        # 照合が緩すぎると、候補が減るだけで静かな日と区別が付かない。載せている回を1件ずつ外し、よその一覧に
        # 出た形で当てて、別の回や見送りに当たる(=載せていなければ気づけない)回を数える
        _hide_from = (_csm.date.fromisoformat(today_s) - _csm.timedelta(days=30)).isoformat()
        for _e in events:
            _ed = str(_e.get('date') or '')
            if _ed < _hide_from or not _e.get('name'):
                continue
            _others = {_ed: [_x for _x in _cov_by_day.get(_ed, []) if _x.get('slug') != _e.get('slug')]}
            _v, _w = _csm.judge(_e['name'], _ed, 'leafla', _others, _cov_rej, _cov_days, {
                'span': [_ed], 'pref': _e.get('prefecture') or '', 'org': _e.get('organizerIg') or '',
                'place': f"{_e.get('venue') or ''} / {_e.get('location') or ''}"})
            if _v != '取りこぼし':
                _cov_hidden.append(f"{_ed} {_e['name'][:40]} ← {_v} {str(_w)[:60]}")
    except Exception as _ex:                       # noqa: BLE001
        _cov_stale_items = []
        _cov_rejudge_err = f'{type(_ex).__name__}: {_ex}'
    # 2026-10-22: 裏取り済み(auto-fix-log に「掲載済み」と記録)なのに、アグリゲータ側の呼び名が
    # events.json の name/aliases と合わず候補に残り続ける型。10-20 に「監査の照合漏れ」と記録したまま
    # events.json の aliases を直さなかったため、POPUP-STORE(STAN)・COLLABORATION(PLUMP) が
    # 10-22 まで毎日候補に出て、次の回が裏取りをやり直した。記録だけでは照合は直らない。
    # 語の照合は語どうしの一致で見る。部分文字列だと COOLCACTUS の記録が
    # YOSHIMURA CACTUS の候補に当たり、本物の取りこぼしを urgent の誤報に変える。
    _COV_GENERIC = {'CACTUS', 'PLANTS', 'PLANT', 'MARKET', 'POPUP', 'STORE', 'SHOP',
                    'FESTIVAL', 'FESTA', 'BOTANICAL', 'GARDEN', 'TOKYO', 'OSAKA',
                    'マルシェ', 'イベント', '販売会', '即売会', '多肉植物', '塊根植物'}

    def _cov_tokens(t):
        return {w.upper() for w in re.split(r'[\s・/()（）「」【】|,、。~〜]+', t) if w}

    def _cov_shared_token(gap_title, target):
        tt = _cov_tokens(target)
        return any(len(w) >= 6 and w not in _COV_GENERIC and w in tt
                   for w in _cov_tokens(gap_title))

    # どこで外れているかを添える(2026-11-22)。名前は当たっているのに場所の照合で外れていた回
    # (会場2か所のハートンフェス)に「aliases を足す」とだけ出し、朝のタスクが直せずに残した
    def _cov_why(g):
        try:
            _h = {k: g[k] for k in _csm.GAP_HINTS if g.get(k)}
            _args = (str(g.get('title') or ''), str(g.get('date') or ''), str(g.get('source') or ''),
                     _cov_by_day, _cov_rej, _cov_days)
            if _csm.judge(*_args, {k: v for k, v in _h.items() if k != 'place'})[0] == '掲載済み':
                return '名前は当たる。場所の照合(coverage-sweep の judge・munis_of)で外れている'
            if _csm.judge(*_args, {k: v for k, v in _h.items() if k not in ('place', 'pref')})[0] == '掲載済み':
                return '名前は当たる。県の照合で外れている'
        except Exception:
            pass
        return '名前が合わない。aliases に他所での呼び名を足す'

    _cov_logged = []
    try:
        _fl = load_json('auto-fix-log.json', {}).get('items') or []
        for g in _cov_gaps:
            _gd = str(g.get('date') or '')
            _gt = str(g.get('title') or '')
            for it in _fl:
                if it.get('kind') != 'coverage_gaps':
                    continue
                _tg = str(it.get('target') or '')
                if _gd and _gd in _tg and (_gt in _tg or _cov_shared_token(_gt, _tg)) and (
                        it.get('action') == 'listed' or '掲載済み' in str(it.get('detail') or '')):
                    _cov_logged.append(f"{_gd} {_gt[:60]} ← {it.get('on')} に掲載済みと記録済み。{_cov_why(g)}")
                    break
    except Exception:
        _cov_logged = []
    add('coverage_gap_logged_but_open', '掲載済みと記録したのに取りこぼし候補に残っている回',
        sorted(_cov_logged),
        '各行の末尾が外れている所。名前が合わないなら該当イベントの aliases に他所での呼び名を足す'
        '(coverage-sweep.matches が name と aliases を照合する)。名前が当たるのに残るなら、照合(judge)の側を直す。'
        '記録を書くだけでは翌日も候補に出る',
        severity='urgent')
    _cov_items = [f"{g.get('date')} {str(g.get('title'))[:90]}" for g in _cov_gaps]
    add('coverage_hidden_by_match', '載せていなければ、別の回や見送りの名前に当たって取りこぼしに出ない回', sorted(_cov_hidden),
        '照合の緩さの観測値。同じ日・同じ市の似た名前は分けられないので0にはならない。'
        '急に増えたら coverage-sweep.matches / judge か、広い別名を書いた見送りを直す', severity='metric')
    add('coverage_gap_stale', '取りこぼし候補のうち、巡回の後に掲載済み・見送りになった回(次の巡回で消える)',
        sorted(_cov_stale_items),
        '対応不要。候補から外してある。常時出るなら coverage-sweep.matches の照合を見直す',
        severity='info')
    add('coverage_gaps', '他所に出ていて当サイトに無いイベント候補',
        sorted(_cov_items),
        '主催の一次情報で裏取りする。載せる回は new-events.json、載せない回は rejected-events.json(listing-policy の規則どおり)。'
        '見送ったものは rejected に入れれば翌日から候補に出なくなる',
        severity='info')

    # 巡回そのものが失敗していないか。gaps が0件でも
    # 巡回できていなければ「取りこぼしなし」とは言えない
    _cov_stale = []
    if not _cov:
        _cov_stale.append('coverage-gaps.json が無い。coverage-sweep.py が動いていない')
    else:
        if _cov_rejudge_err:
            _cov_stale.append(f'候補の引き直し(audit)が落ちた: {_cov_rejudge_err}')
        if _cov_err:
            _cov_stale.extend(f'巡回失敗: {e}' for e in _cov_err[:10])
        if not (_cov.get('stats') or {}).get('fetched'):
            _cov_stale.append('1日も取得できていない。取得元の構造が変わった可能性')
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', _swept):
            import datetime as _dtc
            try:
                _gap_d = (_dtc.date.fromisoformat(today_jst())
                          - _dtc.date.fromisoformat(_swept)).days
                if _gap_d > 3:
                    _cov_stale.append(f'最終巡回 {_swept} / {_gap_d}日前。巡回が止まっている')
            except ValueError:
                pass
    add('coverage_sweep_broken', '取りこぼし巡回が機能していない',
        sorted(_cov_stale),
        'coverage-sweep.py の取得が失敗している。'
        'この状態では coverage_gaps が0件でも取りこぼしが無い証拠にならない')

    # 16c-2. 件数の stat と、その中身を出している配列の長さが合っているか。
    #     **読む側は件数しか見ない。** 件数が延べ・配列が実体だと、
    #     1件の問題が45件に見える(2026-09-16 実測: truncated_unresolved=45 /
    #     truncatedUnresolved は1件。「最近追加されたイベント」枠が
    #     45ページ全部に同じ内容で出るため)。逆向きもあり、配列だけを
    #     上限で切って件数を延べのまま出すと、中身の無い件数が残る。
    #     どちらも「数が違う」という一つの形で出る。
    #     延べを見たいときは *_hits のように別の名前を付ける(等式の対象にしない)。
    _cov_stats = (_cov.get('stats') or {})
    _COUNT_PAIRS = [('truncated_unresolved', 'truncatedUnresolved'),
                    ('errors_count', 'errors')]
    _cnt_bad = []
    for _sk, _lk in _COUNT_PAIRS:
        if _sk not in _cov_stats or not isinstance(_cov.get(_lk), list):
            continue
        if _cov_stats[_sk] != len(_cov[_lk]):
            _cnt_bad.append(f'coverage-gaps.json: stats.{_sk}={_cov_stats[_sk]} '
                            f'だが {_lk} は {len(_cov[_lk])}件')
    add('stats_count_list_mismatch', '件数の参考値と中身の配列の長さが合わない',
        sorted(_cnt_bad),
        '同じものを数える2つの値が別の数え方をしている。'
        '件数は配列と同じ数え方にし、延べは *_hits など別の名前で残す')

    # 巡回すべき情報源のうち、どこからも見られていないものが無いか。
    # 2026-09-06 と 09-10、coverage-gaps.json は errors 0 / gaps 0 で
    # いちばん健全に見えていたのに、NextMeet の月別を手で開いたら
    # 未掲載が15件・17件出た。プレイブック §3 は前から
    # 「アグリゲータ3社は互いに取りこぼす」と書いていたが、
    # **散文で「両方見ろ」と書いても、片方しか実装されていないことに
    # 気づける仕組みが無かった。** 要求は listing-policy.json の
    # coverageSources が単一情報源で、自動巡回(coverage-gaps.sweptSources)か
    # 手動台帳(manual-sweeps.json)のどちらかで埋まっていれば通す。
    # 経路は問わない。**見ていない情報源があることだけを見る。**
    _cs = (load_json('listing-policy.json', {}).get('coverageSources')
           or {}).get('required') or {}
    _swept_src = _cov.get('sweptSources') or {}
    _ms_for_cov = load_json('manual-sweeps.json', {}).get('sweeps') or {}
    _src_missing = []
    for _sid in sorted(_cs):
        _spec = _cs[_sid] or {}
        _label = _spec.get('label') or _sid
        if (_swept_src.get(_sid) or {}).get('ok'):
            continue
        _mid = _spec.get('manualSweepId')
        _m = (_ms_for_cov.get(_mid) or {}) if _mid else {}
        _last = str(_m.get('lastSweptOn') or '').strip()
        _stale = _m.get('staleDays')
        _covered = False
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', _last) and isinstance(_stale, int):
            import datetime as _dtcs
            try:
                _covered = ((_dtcs.date.fromisoformat(today_jst())
                             - _dtcs.date.fromisoformat(_last)).days <= _stale)
            except ValueError:
                _covered = False
        if _covered:
            continue
        _why = (_swept_src.get(_sid) or {}).get('notes') or []
        _src_missing.append(
            f'{_sid}({_label}): 自動巡回に出ていない'
            + (f' / 手動台帳 {_mid} も {_last or "未記録"}' if _mid
               else ' / 手動の代替経路が定義されていない')
            + (f' / {_why[0]}' if _why else ''))
    add('coverage_source_missing', '巡回すべき情報源を誰も見ていない',
        _src_missing,
        'listing-policy.json の coverageSources が要求する情報源のうち、'
        'coverage-sweep.py の自動巡回にも manual-sweeps.json の台帳にも'
        '出ていないものがある。1社では取りこぼすので、'
        'coverage_gaps が0件でも取りこぼしが無い証拠にならない')

    # 16b. 中止・延期の見張り。掲載は長らく追加の一方通行で、
    #      Collect Plants Vol.3 は中止告知(2026-08-12)の27日後まで
    #      「開催予定」として載り続けていた。気づいたのは主催者からの
    #      削除依頼で、こちらからは何も見ていなかった(2026-09-08に検査化)。
    _cw = load_json('cancel-watch.json', {}) or {}
    # 一次情報を見て「開催予定のまま」と判断した回は、その巡回ぶんは黙る。
    # 署名の変化で鳴る検査なので、確認した事実を残さないと毎日同じものが
    # 並び、本物の変化が埋まる(2026-09-09)。
    # 記録より後の巡回で再び鳴ったら、それは新しい変化なので出す。
    _reviewed = {}
    for _r in ((load_json(os.path.join('scripts', 'cancel-reviewed.json'), {})
                or {}).get('items') or []):
        _sl = _r.get('slug')
        _on = str(_r.get('checkedOn') or '')
        if _sl and _on > _reviewed.get(_sl, ''):
            _reviewed[_sl] = _on
    _swept = str(_cw.get('sweptOn') or '')
    _cw_suspects = []
    for _s in (_cw.get('suspects') or []):
        _sl = _s.get('slug', '')
        if _swept and _reviewed.get(_sl, '') >= _swept:
            continue
        _cw_suspects.append(
            f"{_s.get('date','')} {_sl}: {_s.get('why','')}")
    # アイキャッチの積み残し。Instagram出典の回は CI から取れず、
    # 組み込みブラウザを持つ定期タスクだけが埋められる(2026-09-08)。
    # ゼロにはならないので metric。推移が見えれば十分。
    # 集合は upcoming_no_image と同じ(_up_noimg)。並びだけ開催日順にする
    add('eyecatch_backlog', '開催予定でアイキャッチが無い回',
        sorted(f"{e.get('date')} {e.get('slug')}" for e in _up_noimg),
        'scripts/list-missing-eyecatch.py で経路ごとに分かれる。'
        'igProfile は定期タスク agave-navi-eyecatch が少しずつ埋める。'
        'web は backfill-images.py が既に失敗した回なので、'
        '出典そのものを見直さないと埋まらない',
        severity='metric')

    # 更新のお知らせ。TOPに出ている内容が site-updates.json と食い違うと、
    # 「中止を記録したのにお知らせに出ていない」状態になる。
    # index.html は生成物として扱っているので、貼り替え漏れを検出する。
    _upd = (load_json('site-updates.json', {}) or {}).get('items') or []
    _upd_bad = []
    try:
        _ix = open(rp('index.html'), encoding='utf-8').read()
    except OSError:
        _ix = ''
    if _ix:
        if '<!-- UPDATES-SECTION:START' not in _ix:
            _upd_bad.append('index.html に UPDATES-SECTION の受け口が無い')
        else:
            # 要素だけを数える。素の 'upd-item' で数えると
            # JS内の querySelectorAll('.upd-item') まで拾って1件ずれる
            # (2026-09-08 に実際にずれた)
            _shown = _ix.count('class="upd-item"')
            _want = min(len(_upd), 10)
            if _shown != _want:
                _upd_bad.append(
                    f'TOPの更新欄が {_shown} 件、site-updates.json は {_want} 件'
                    '（sync-index-cards.py の貼り替え漏れ）')
            # 最新の1件が出ているか。順序が壊れていないかを見る
            if _upd and _upd[0].get('slug') and _upd[0].get('kind') != 'removed':
                if _upd[0]['slug'] not in _ix:
                    _upd_bad.append(
                        f"最新の更新 {_upd[0].get('slug')} がTOPに出ていない")
    _feed = rp('feeds', 'updates.xml')
    if _upd and not os.path.exists(_feed):
        _upd_bad.append('feeds/updates.xml が無い（generate-rss.py の失敗）')
    # 中止系が埋もれていないか。掲載が大量に出た日にいちばん届けたい
    # 知らせが落ちるのを防ぐ(2026-09-08、実際にフィードから消えた)。
    # 絞り方は sitelib.pick_updates が持つので、結果だけを見る。
    elif _upd and _ix:
        import datetime as _dtu
        try:
            _cut = (_dtu.date.fromisoformat(today_s)
                    - _dtu.timedelta(days=UPDATE_IMPORTANT_DAYS)).isoformat()
        except ValueError:
            _cut = ''
        # 期待値は表示側と同じ絞り方(sitelib.pick_updates)で出す。
        # ファイル順の先頭10件と比べていたため、重要な知らせが10件を超えた日に
        # 表示側が正しく落とした11件目を「無い」と鳴らした(2026-09-24)
        _want_imp = [i for i in sitelib.pick_updates(_upd, 10, today_s)
                     if str(i.get('kind') or '') in UPDATE_IMPORTANT
                     and (i.get('on') or '')[:10] >= _cut]
        try:
            _fx = open(_feed, encoding='utf-8').read()
        except OSError:
            _fx = ''
        for i in _want_imp[:10]:
            _sl = i.get('slug') or ''
            # removed は詳細ページが消えているので sitelib.update_rows() が
            # **リンクを張らない**。slug は頁のどこにも出ないので、slug で
            # 探すと載っているのに「無い」と出る。名前で照合する(2026-09-12)。
            # border-break-6th-2026 を消した回に実際に鳴り、行は
            # `<span class="upd-title">BORDER BREAK!! 6th</span>` として
            # index.html に出ていた。**取り消すたびに必ず鳴る形**だった。
            _mark = (i.get('name') or _sl) if i.get('kind') == 'removed' else _sl
            if _mark and _mark not in _fx:
                _upd_bad.append(
                    f"{i.get('kind')} の {_sl} が feeds/updates.xml に無い"
                    '（掲載に埋もれている）')
            if _mark and _mark not in _ix:
                _upd_bad.append(
                    f"{i.get('kind')} の {_sl} がTOPの更新欄に無い")
    # 範囲別の行。トップで地域チップを押したときにJSが読む。
    # 生成し忘れると、関東で絞ったときに黙って「更新なし」になる
    # (画面上は節が消えるだけなので、見ていて気づけない)。
    _scp = rp('site-updates-scopes.json')
    if _upd:
        if not os.path.exists(_scp):
            _upd_bad.append('site-updates-scopes.json が無い'
                            '（地域で絞ると更新欄が空になる）')
        else:
            try:
                with open(_scp, encoding='utf-8') as f:
                    _sc = (json.load(f) or {}).get('scopes') or {}
            except (OSError, ValueError):
                _sc = {}
                _upd_bad.append('site-updates-scopes.json が読めない')
            _n_all = str(_sc.get('all') or '').count('class="upd-item"')
            if _sc and _n_all != _shown:
                _upd_bad.append(
                    f'site-updates-scopes.json の all が {_n_all} 件、'
                    f'TOPの更新欄は {_shown} 件')
            # 更新のある地域は必ず範囲が立っていること
            for _rg in sorted({sitelib.pref_to_region((i.get('prefecture') or '').strip())
                               for i in _upd} - {None, ''}):
                if _sc and not _sc.get('region:' + _rg):
                    _upd_bad.append(f'{_rg} の更新があるのに範囲別の行が無い')

    # ヘッダーがあるのにメニューが無いページ。
    # sitelib.site_header() にハンバーガーが入っておらず、生成ページ
    # 全部(詳細145・地域/県/タグ/カテゴリ106・ガイド)にナビが無かった。
    # SPで詳細を開くとトップに戻る導線がロゴだけで、
    # 「なんでハンバーガー消えるん」と言われるまで誰も気づけなかった
    # (2026-09-08)。見た目が欠けるだけなので数字には出ない。
    _nav_bad = []
    for _f in sorted(glob.glob(rp('**', '*.html'), recursive=True)):
        _rel = os.path.relpath(_f, REPO)
        if _rel.startswith(('.git', 'templates', 'staging')):
            continue
        try:
            _h = open(_f, encoding='utf-8').read()
        except OSError:
            continue
        if 'class="header"' not in _h:
            continue
        # 'nav.js' を素で探すと注釈に当たる。実際それで見逃した
        # (2026-09-08、注釈だけ入って scriptタグが無い状態が本番に出た)
        _lack = [n for n, _t in (('menuToggle', 'id="menuToggle"'),
                                 ('navOverlay', 'id="navOverlay"'),
                                 ('nav.js の読み込み', 'src="/nav.js'),
                                 # 送客計測。読まない頁があるとその頁だけ
                                 # 黙って数が落ちる(2026-09-22 追加)
                                 ('outbound.js の読み込み', 'src="/outbound.js'))
                 if _t not in _h]
        if _lack:
            _nav_bad.append(f'{_rel}: {", ".join(_lack)} が無い')
    # style.css の中で同じセレクタが二度宣言されていないか。
    # 「同じ部品が2箇所にある」状態は、片方だけ直して直った気になる
    # 事故を必ず生む。2026-09-08 に実際に起きた:
    #   .detail-hero-img が3箇所で違う比率を持ち、負けている方を直して
    #   「1:1にした」と報告した(指摘されるまで気づかなかった)
    #   .share-btn が2つあり、行きたい/カレンダーと高さが揃わなかった
    #   .search-box が「入れ物」と「入力欄」の2つの意味で使われていた
    # メディアクエリの中は画面幅ごとの上書きなので対象外。
    # 基本形と変種(グループ指定 + 個別指定)も別物なので、
    # **セレクタ列がまったく同じ規則が2つある場合だけ**を鳴らす。
    _css_dups = []
    try:
        # 直す人が見る行番号に合わせて、コメント付きの原本を読む(2026-11-09 に分けた)
        _css = open(rp('style.src.css'), encoding='utf-8').read()
    except OSError:
        _css = ''
    if _css:
        _i, _n, _rules = 0, len(_css), []
        while _i < _n:
            _c = _css[_i]
            if _c in ' \n\t\r':
                _i += 1
                continue
            if _css.startswith('/*', _i):
                _e = _css.find('*/', _i)
                _i = (_e + 2) if _e >= 0 else _n
                continue
            if _c == '@':
                _b = _css.find('{', _i)
                _sc = _css.find(';', _i)
                if _b < 0 or (0 <= _sc < _b):
                    _i = (_sc + 1) if _sc >= 0 else _n
                    continue
                _d, _j = 1, _b + 1
                while _d and _j < _n:
                    if _css[_j] == '{':
                        _d += 1
                    elif _css[_j] == '}':
                        _d -= 1
                    _j += 1
                _i = _j
                continue
            _b = _css.find('{', _i)
            if _b < 0:
                break
            _sel = _css[_i:_b].strip()
            _d, _j = 1, _b + 1
            while _d and _j < _n:
                if _css[_j] == '{':
                    _d += 1
                elif _css[_j] == '}':
                    _d -= 1
                _j += 1
            _rules.append((_sel, _css[:_i].count('\n') + 1))
            _i = _j
        _seen = {}
        for _sel, _ln in _rules:
            _key = ','.join(sorted(x.strip() for x in _sel.split(',') if x.strip()))
            if not _key:
                continue
            if _key in _seen:
                _css_dups.append(f'{_key[:70]}: {_seen[_key]} 行目と {_ln} 行目')
            else:
                _seen[_key] = _ln
    # セレクタの形が壊れていないか。
    # 2026-09-08 のCSS掃除で、宣言ブロックだけ消してセレクタの行を
    # 残してしまい `.legal-content,\n.about-content,\n.legal-content h1,`
    # が宙に浮いた。次のコメントと規則を巻き込んで1つの規則になり、
    # 運営者情報ページの見出しが 400px 高さの灰色になった。
    # 括弧の数は合うので気づけない。
    _css_broken = []
    if _css:
        _i, _n = 0, len(_css)
        while _i < _n:
            _c = _css[_i]
            if _c in ' \n\t\r':
                _i += 1
                continue
            if _css.startswith('/*', _i):
                _e = _css.find('*/', _i)
                _i = (_e + 2) if _e >= 0 else _n
                continue
            if _c == '@':
                _b = _css.find('{', _i)
                _sc = _css.find(';', _i)
                if _b < 0 or (0 <= _sc < _b):
                    _i = (_sc + 1) if _sc >= 0 else _n
                    continue
                _d, _j = 1, _b + 1
                while _d and _j < _n:
                    if _css[_j] == '{':
                        _d += 1
                    elif _css[_j] == '}':
                        _d -= 1
                    _j += 1
                _i = _j
                continue
            _b = _css.find('{', _i)
            if _b < 0:
                break
            _sel = _css[_i:_b]
            _ln = _css[:_i].count('\n') + 1
            if '/*' in _sel or '*/' in _sel:
                _css_broken.append(f'{_ln} 行目: セレクタにコメントが挟まっている')
            elif not _sel.strip():
                _css_broken.append(f'{_ln} 行目: セレクタが空')
            elif _sel.strip().endswith(','):
                _css_broken.append(f'{_ln} 行目: セレクタがカンマで終わっている')
            _d, _j = 1, _b + 1
            while _d and _j < _n:
                if _css[_j] == '{':
                    _d += 1
                elif _css[_j] == '}':
                    _d -= 1
                _j += 1
            _i = _j
    add('css_broken_selector', 'style.css のセレクタの形が壊れている',
        _css_broken,
        '宣言だけ消してセレクタの行を残すと、次の規則を巻き込む。'
        '括弧の数は合うので気づけない(2026-09-08 に実際に起きた)')

    add('css_duplicate_rule', 'style.css で同じセレクタを二度宣言している',
        sorted(_css_dups),
        '1箇所にまとめる。負けている方を直しても画面は変わらない。'
        'メディアクエリ内の上書きは対象外')

    # div の開きと閉じが釣り合っているか。
    # 手書きの9ページで <div class="ad-affiliate-area"> が閉じられておらず、
    # **フッターがその中に入っていた**(2026-09-08 に発見)。
    # 幅と余白が広告枠のものになるので見た目に出るが、
    # ブラウザが黙って補完するため気づけない。
    # 過去のフッター差し替えで閉じタグが落ちたと思われる。
    _div_bad = []
    for _f in sorted(glob.glob(rp('*.html'))):
        _rel = os.path.basename(_f)
        if _rel.startswith('google'):
            continue
        try:
            _h = open(_f, encoding='utf-8').read()
        except OSError:
            continue
        _o = len(re.findall(r'<div\b', _h))
        _c = len(re.findall(r'</div>', _h))
        if _o != _c:
            _div_bad.append(f'{_rel}: <div> {_o} 個に対して </div> {_c} 個')
    add('html_div_unbalanced', 'divの開きと閉じが合っていない', _div_bad,
        '閉じ忘れると後ろの要素がその中に入る。'
        'フッターが広告枠の中に入って幅が変わっていた(2026-09-08)')

    add('nav_missing', 'ヘッダーがあるのにメニューが無い', _nav_bad,
        '共通ヘッダーは sitelib.site_header() が唯一の元。'
        '開閉は nav.js。手書きページで消えていたら貼り直す')

    add('updates_section_drift', '更新のお知らせがsite-updates.jsonと不一致',
        sorted(_upd_bad),
        'index.html の更新欄は生成物。scripts/sync-index-cards.py が'
        'site-updates.json から貼り替える。手で書かない。'
        '差分の記録は scripts/track-updates.py が build-all.sh の先頭で積む')

    add('cancel_suspects', '載せた回に中止・延期の兆候がある',
        sorted(_cw_suspects),
        '投稿と公式頁を開いて確認する(プレイブック §3.8)。中止なら events.json の eventStatus を cancelled に'
        'して cancelledOn / cancelReason を入れる。**削除しない。**'
        'URLを消すと共有リンクを踏んだ人に何も伝わらないまま当日を迎える。'
        '空振りなら scripts/cancel-reviewed.json に判断を書く',
        severity='info')

    # 16a2. 同じ回の空振りを、見張りの規則を直さずに記録し続けている(2026-10-05)。
    #       cancel-reviewed.json は「その日の巡回ぶん黙らせる」記録で、規則は直さない。
    #       ROOTS MARKET(sunsetbeachpark.jp)は 09-24・09-28・09-29・09-30 と4回
    #       「開催予定のまま」を書かれ、10-05 に5回目で鳴った。原因は記事の外の
    #       新着欄で、4回とも同じだった。**記録が増えるのは症状で、直すのは
    #       check-cancelled.py の側。**14日で3回以上記録した回が今日も鳴っていれば出す。
    import datetime as _dtrv
    _rv_cnt = {}
    try:
        _rv_from = (_dtrv.date.fromisoformat((_swept or today_jst())[:10])
                    - _dtrv.timedelta(days=14)).isoformat()
    except ValueError:
        _rv_from = ''
    # 署名の範囲を直した日(check-cancelled の scopeSince)より前の記録は数えない
    _rv_since = {_k: str(_v.get('scopeSince') or '')
                 for _k, _v in ((_cw.get('pages') or {}).items()) if isinstance(_v, dict)}
    _rv_skipped = 0
    for _r in ((load_json(os.path.join('scripts', 'cancel-reviewed.json'), {})
                or {}).get('items') or []):
        _on = str(_r.get('checkedOn') or '')
        if _on < _rv_since.get(_r.get('slug'), ''):
            _rv_skipped += 1
            continue
        if _rv_from and _on >= _rv_from:
            _rv_cnt[_r.get('slug')] = _rv_cnt.get(_r.get('slug'), 0) + 1
    if _rv_skipped:
        print(f'cancel_review_repeated: 範囲を直す前の記録 {_rv_skipped}件を数えなかった')
    _rv_repeat = []
    for _s in (_cw.get('suspects') or []):
        _sl = _s.get('slug', '')
        if _rv_cnt.get(_sl, 0) >= 3:
            _rv_repeat.append(f"{_sl}: 14日で{_rv_cnt[_sl]}回空振りを記録 / 今日も「{_s.get('why','')}」")
    add('cancel_review_repeated', '同じ回の中止の兆候が空振りを繰り返している(見張りの規則が直っていない)',
        sorted(_rv_repeat),
        '一次情報を開いて cancel-reviewed.json に書くだけでは翌日また鳴る。'
        '何が変わって鳴ったか(新着欄・施設の状況欄・日付表示など)を突き止め、'
        'check-cancelled.py の drop_* / main_entry / 自己テストで規則を直す')

    # 16b. 出典がその回を裏付けているか。
    #      `url` はこれまで「在るか」しか見られておらず、中身が別の回でも
    #      薄頁判定を外れて index 対象になり、詳細頁は「出典」の見出しで
    #      その URL を出す。**裏取り済みの顔をした未裏取り**が残る。
    #      2026-09-08 に2件見つかった。
    #        - wi-wi-botanical-minokamo-2026-09(9/20) の url は
    #          同じシリーズの **6月7日開催回** を報じたニュース記事。
    #          imageUrl も同記事の写真で、本文の説明は
    #          「2026年5月24日に開催された、みたけの森まつりで撮影した写真」。
    #          別の催しの写真が og:image / twitter:image / JSON-LD /
    #          sitemap の image:title に「Wi-Wi BOTANICAL Vol.2」として出ていた。
    #        - one-love-sano-2026(9/20) の url は
    #          **同名のアイドルグループ(ONE LOVE ONE HEART)のライブ日程頁**。
    #          名前が同じだけの無関係なサイトを出典にしていた。
    #      どちらも「頁は散文で日付を名乗っているのに、この回の開催日が
    #      一度も出てこない」で機械的に落ちる。判定材料は check-cancelled.py が
    #      書く(CI から外部の頁を取れるのはあれだけなので、監査側からは
    #      見えない。coverage-gaps や sheetRows と同じ形)。
    #      非対称にしてあるのが肝で、「名乗っているか」は「◯月◯日」だけ、
    #      「この回の日付が出ているか」は全書式で見る。鳴りにくく消えやすい側に
    #      倒す。実測(巡回23件)で誤検知0・実害2件だけが残った。
    _edition_bad = []
    _cw_ev = {e.get('slug'): e for e in events if e.get('slug')}
    for _slug, _pg in sorted((_cw.get('pages') or {}).items()):
        if not isinstance(_pg, dict):
            continue
        # 旧版の cancel-watch.json はこのキーを持たない。
        # 「無い」を False とみなすと、日次が新しい版で回るまで全件鳴る
        if 'eventDateSeen' not in _pg or _pg.get('eventDateSeen') is not False:
            continue
        if int(_pg.get('datesNamed') or 0) < 1:
            continue
        _ev = _cw_ev.get(_slug) or {}
        # 出典を外した回の見張り記録が残り続けて鳴らないようにする。
        # cancel-watch.json は check-cancelled.py が巡回したときだけ更新されるので、
        # url を消した直後は古いURLのまま残る。**今の出典と一致する記録だけ見る**
        # (2026-09-10。この検査で外した2件がそのまま鳴り続けた)
        _now_src = {(_ev.get('url') or '').strip(),
                    (_ev.get('sourceUrl') or '').strip()} - {''}
        if (_pg.get('url') or '').strip() not in _now_src:
            continue
        _edition_bad.append(
            f"{_ev.get('date', '')} {_slug}: 出典 {_pg.get('url', '')} は"
            f"日付を{_pg.get('datesNamed')}種名乗っているが、"
            f"開催日({_ev.get('date', '')}"
            f"{'〜' + _ev['dateEnd'] if _ev.get('dateEnd') and _ev.get('dateEnd') != _ev.get('date') else ''})"
            f"が1度も出てこない")
    # 16c. 詳細頁の「出典」が、持っている出典より弱く名乗っていないか。
    #      値ではなく**生成された頁を読む**(admission_free_mismatch と同じ型)。
    #      2026-09-07 に dataSource を読ませたが、見たのはそこまでで、
    #      sourceUrl / instagramUrl しか持たない回は素通しだった。
    #      主催者本人の投稿を同じ頁に埋め込みながら脚注は
    #      「出典 スタッフ収集情報」と名乗る回が24件あった(2026-09-08)。
    #      about.html は「参照元と最終更新日を明記」を掲げているので、
    #      これは掲載方針との食い違いでもある。
    _STAFF_SRC = '出典 スタッフ収集情報'
    _src_understated = []
    for _e in events:
        _slug = _e.get('slug') or ''
        _f = rp('events', f'{_slug}.html')
        if not _slug or not os.path.exists(_f):
            continue
        _have = next((v for v in (
            (_e.get('url') or '').strip(),
            (_e.get('dataSource') or '').strip(),
            (_e.get('instagramUrl') or '').strip(),
            (_e.get('sourceUrl') or '').strip()) if v), '')
        if not _have:
            continue
        if _STAFF_SRC in _slurp(_f):
            _src_understated.append(f'{_slug}: 頁は「スタッフ収集情報」だが '
                                    f'{_have} を持っている')
    add('source_label_understated', '出典を持っているのに頁が「スタッフ収集情報」と名乗る',
        sorted(_src_understated),
        'build-detail-pages.make_hero_meta_note の優先順は '
        'url → dataSource → instagramUrl / sourceUrl → スタッフ収集情報。'
        '主催者の投稿を埋め込みながら自社収集だと名乗るのは、'
        'about.html の「参照元を明記」と食い違う。'
        '出典を本当に持たない回(48件)はここに出ない')

    # 16b-2. 会期の開始日が、出典の頁の**更新日・投稿日**と同じ回。
    #        2026-09-12、道の駅仁保の郷の「第1回 緑と多肉を楽しむマルシェ」は
    #        告知が開催日を「9月19日（土）」1つしか書いていないのに、
    #        events.json は date=2026-09-02(頁の更新日) 〜 dateEnd=2026-09-19 で、
    #        **単日の回が18日間「開催中」として出ていた。**
    #        9/19 は頁にあるので eventDateSeen は True になり、
    #        source_page_wrong_edition では落ちない。更新日も「◯月◯日」なので
    #        「開始日が頁に無いか」でも落ちない。**日付の在処ではなく肩書を見る。**
    #        判定材料は check-cancelled.py が書く(監査側から外部の頁は取れない)。
    #        単日の回は開始日=開催日なので対象外。会期を名乗る回だけ見る。
    _start_meta = []
    for _slug, _pg in sorted((_cw.get('pages') or {}).items()):
        if not isinstance(_pg, dict):
            continue
        # 旧版の cancel-watch.json はこのキーを持たない
        if _pg.get('startDateIsPageMeta') is not True:
            continue
        _ev = _cw_ev.get(_slug) or {}
        _d, _de = _ev.get('date'), _ev.get('dateEnd')
        if not _d or not _de or _de == _d:
            continue
        _now_src = {(_ev.get('url') or '').strip(),
                    (_ev.get('sourceUrl') or '').strip()} - {''}
        if (_pg.get('url') or '').strip() not in _now_src:
            continue
        _start_meta.append(
            f"{_d}〜{_de} {_slug}: 出典 {_pg.get('url', '')} は "
            f"{_d[5:7]}/{_d[8:10]} を更新日・投稿日として書いている")
    # 16b-3. new-events.json が取り込まれずに残っていないか。
    #        sync-events.yml は取り込みに成功したらこのファイルを消す。
    #        つまり**残っていること自体が「取り込まれていない」の証拠**。
    #        2026-09-12、events.json と new-events.json を同じ push に入れたら
    #        daily / health / sync-events の3本が同じ concurrency group に
    #        queue され、真ん中の sync-events が cancelled になった。
    #        緑になった2本だけが見えるので、新規4件が落ちたことに
    #        本番の new-events.json を開くまで気づけなかった。
    #        リポジトリは public なので、残ったファイルは
    #        https://agave-navi.com/new-events.json として公開もされる。
    #        **取り込みが走っている最中に監査が回ると1度だけ出る。**
    #        翌日も出るなら本物。
    _unmerged = []
    _ne = rp('new-events.json')
    if os.path.exists(_ne):
        try:
            _nel = json.loads(_slurp(_ne)) or []
        except (ValueError, TypeError):
            _nel = []
            _unmerged.append('new-events.json が残っているがJSONとして読めない')
        _have = {e.get('slug') for e in events}
        for _n in (_nel if isinstance(_nel, list) else []):
            if _n.get('slug') not in _have:
                _unmerged.append(
                    f"{_n.get('date', '')} {_n.get('slug')}: "
                    f"new-events.json に残ったまま events.json に無い")
    add('new_events_unmerged', 'new-events.json が取り込まれずに残っている',
        sorted(_unmerged),
        'sync-events.yml は取り込んだらこのファイルを消す。残っているなら'
        '取り込みが走っていない。Actions で Sync New Events が cancelled に'
        'なっていないか見る。**events.json と new-events.json を同じ push に'
        '入れないこと。**再実行の手段は new-events.json を単独で push し直すこと'
        '(workflow_dispatch は PAT でも403)')

    add('event_start_is_page_meta', '会期の開始日が出典の頁の更新日と同じ',
        sorted(_start_meta),
        '頁の更新日・投稿日を開始日として取り込んだ疑い。'
        '告知の【開催日時】を読み直して date / dateEnd / dateDisplay を直す。'
        '単日の回を会期物にすると、開催日までの何日間も「開催中」として一覧に出て、'
        '本当の開催日が埋まる。単日の回(dateEnd == date)はここに出ない')

    add('source_page_wrong_edition', '出典の頁がその回の開催日を書いていない',
        sorted(_edition_bad),
        'URLを開いて、日付・イベント名・会場がその回と一致するかを見る。'
        '同じシリーズの前回の記事か、名前が同じだけの別サイトを掴んでいる。'
        '一致しないなら **url ごと外す**(残すと裏取り済みに見える)。'
        'その記事から採った imageUrl も別の回の写真なので一緒に外す。'
        '日付を画像でしか出さない頁は datesNamed=0 になり、ここには出ない')

    # 16b-3b. 出典の頁が別の県だけを名乗っている。日付を散文で書かない別サイトは
    #         source_page_wrong_edition を素通りする。和歌山の GREEN BREEZE FES の url が
    #         福井の音楽フェスの公式だった。判定材料は check-cancelled.py の wrongPlace。
    _place_bad = []
    for _slug, _pg in sorted((_cw.get('pages') or {}).items()):
        if not isinstance(_pg, dict) or _pg.get('wrongPlace') is not True:
            continue
        _ev = _cw_ev.get(_slug) or {}
        _now_src = {(_ev.get('url') or '').strip(),
                    (_ev.get('sourceUrl') or '').strip()} - {''}
        if (_pg.get('url') or '').strip() not in _now_src:
            continue
        _place_bad.append(
            f"{_ev.get('date', '')} {_slug}: 出典 {_pg.get('url', '')} は"
            f"{'・'.join(_pg.get('pagePrefs') or [])}を名乗り、{_ev.get('prefecture', '')}が出てこない")
    add('source_page_wrong_place', '出典の頁が別の県だけを名乗っている(別の催しの頁の疑い)',
        sorted(_place_bad),
        'URLを開いて、その回の告知かを見る。別の催しなら url ごと外す。'
        '主催の一覧やトップで別の回が載っているだけなら、その回の告知頁に替える',
        severity='info')

    # 16b-4. **別の土地の頁から採った値**。source_page_wrong_edition は
    #        頁が散文で日付を名乗る回しか見ないので、日付を書かない別サイトは
    #        素通りする。2026-09-12、徳島の「Plants marché」に
    #        andplants.jp(東京・中目黒のマルシェ)の入場料 3,300円 と
    #        「東京メトロ 中目黒駅隣接」が入り、本番に出た。
    #        **一般名の回は名称の一致が裏取りにならない。**
    #        こちらは外部の頁を取らずに repo だけで判定できる。
    #        書いてある県が当該県と食い違う値は、別の回のものを掴んでいる。
    _pref_mismatch = []
    for _e in events:
        _pref = (_e.get('prefecture') or '').strip()
        _pref = _pref if _pref in sitelib.PREF_TO_REGION else _pref.rstrip('都道府県')
        if _pref not in sitelib.PREF_TO_REGION:
            continue
        for _f in ('access', 'admission', 'time'):
            _v = (_e.get(_f) or '').strip()
            if not _v:
                continue
            _named = {x for x in sitelib.PREF_TO_REGION if x in _v}
            if _named and _pref not in _named:
                _pref_mismatch.append(
                    f"{_e.get('slug')}: {_f}={_v[:60]} ← {_pref}の回に"
                    f"{'・'.join(sorted(_named))}")

    add('field_names_other_prefecture', '別の県を名乗る値が入っている',
        sorted(_pref_mismatch),
        '検索で名前が似た別イベントの頁を掴み、その頁の値を書き戻した疑い。'
        '主催の一次情報で確かめ、裏が取れないなら **その項目ごと消す**'
        '(残すと裏取り済みに見える)。同じ経路で入った url / imageUrl も見る。'
        '県を名乗らない値はここに出ない')

    # 1件2件の取得失敗は「巡回が壊れた」ではない。個別のサイトが
    # ボットを弾いたり落ちていたりするだけで、他の21件は取れている。
    # check_events.py が statusCode -1 をリンク切れに数えないのと同じ理屈。
    # 全滅と部分失敗を混ぜると、毎日 urgent が鳴って読まれなくなる。
    _cw_broken, _cw_partial = [], []
    _cw_err = _cw.get('errors') or []
    _cw_on = str(_cw.get('sweptOn') or '')
    _cw_targets = int((_cw.get('stats') or {}).get('targets') or 0)
    _cw_fetched = int((_cw.get('stats') or {}).get('fetched') or 0)
    # 自己テストの失敗は「取得できなかった」とは別物。
    # errors に混ぜると1件では cancel_watch_unreachable(info)に落ちて
    # 判定が壊れていることが urgent に出ない(2026-09-08)
    for _le in (_cw.get('logicErrors') or []):
        _cw_broken.append(str(_le))
    if _cw_targets and _cw_fetched == 0:
        _cw_broken.append(f'巡回対象 {_cw_targets} 件のうち1件も取得できていない')
    elif _cw_targets and len(_cw_err) > max(2, _cw_targets * 0.3):
        _cw_broken.append(
            f'巡回対象 {_cw_targets} 件のうち {len(_cw_err)} 件が取得できていない'
            '（3割超）')
    elif _cw_err:
        _cw_partial = [f'取得できなかった: {e}' for e in _cw_err
                       if 'UnreadableDocument' not in str(e)]  # undecodable に出す
    if _cw_on and re.fullmatch(r'\d{4}-\d{2}-\d{2}', _cw_on):
        import datetime as _dtcw
        _cw_age = (_dtcw.date.fromisoformat(today_s)
                   - _dtcw.date.fromisoformat(_cw_on)).days
        if _cw_age >= 3:
            _cw_broken.append(f'最後の巡回が {_cw_on}（{_cw_age}日前）')
    elif _cw:
        _cw_broken.append('sweptOn が読めない')
    add('cancel_watch_unreachable', '中止の見張りで取得できなかった出典',
        sorted(_cw_partial),
        'そのサイトがボットを弾いているか一時的に落ちている。'
        'その回だけ文言の走査が効かないので、開催が近いなら手で見る。'
        '全体が止まっているわけではないので info',
        severity='info')

    # 16x. 出典を文字コードを読み違えたまま見張っている(2026-09-30)。
    #      sitelib.fetch_text は UTF-8 決め打ちで、Shift_JIS の isij.net と
    #      kyotocactus.syuriken.jp は本文が化けていた(U+FFFD が 3,879 / 14,383 字)。
    #      取得は成功するので cancel_watch_unreachable にも broken にも出ず、
    #      中止の語も開催日も拾えないまま「見張っている」状態が続いていた。
    #      直した後はどの頁も 0 字。0 が正常なので urgent。
    _cw_garbled = []
    for _sl, _pg in sorted((_cw.get('pages') or {}).items()):
        _bc = (_pg or {}).get('badChars')
        if isinstance(_bc, int) and _bc >= 20:
            _cw_garbled.append(f"{_sl}: 化けた字 {_bc} 字 {(_pg or {}).get('url', '')}")
    # 取得はできたが文字にできなかった出典(2026-10-04)。PDF を読む手段が
    # CI に無い等。errors に入るので放っておくと info の unreachable に混ざる。
    for _e in (_cw.get('errors') or []):
        if 'UnreadableDocument' in str(_e):
            _cw_garbled.append(f'文字にできない: {_e}')
    add('cancel_watch_undecodable', '中止の見張りが出典の文字コードを読めていない',
        _cw_garbled,
        '頁の charset を sitelib.decode_html が扱えていない。応答ヘッダと '
        '<meta charset> を見て decode_html に足す。PDF なら pdf_to_text(daily.yml の pypdf)'
        'が効いているかを見る。読めない間はその回の中止の語も開催日も拾えない')

    add('cancel_watch_broken', '中止の見張りが機能していない',
        sorted(_cw_broken),
        'check-cancelled.py の取得が失敗しているか、日次で走っていない。'
        'この状態では cancel_suspects が0件でも「中止は無い」証拠にならない')

    # 出典の本文が大きく短くなった回(2026-09-15)。
    # cancel_suspects の「公式ページが変わった(本文)」は署名(ハッシュ)の
    # 一致だけを見るので、**告知が足された回と、告知が消えた回が
    # 同じ1行になる。**足されたほうは毎日出る雑音で、消えたほうは
    # 「案内が取り下げられた」「頁が別物に差し替わった」「出典が壊れた」の
    # どれかで、必ず人が見るべきもの。この2つを字数の向きで分ける。
    # 実測(cancel-watch.json の 27 世代): 4割以上短くなった例は
    # 2026-09-15 の chuushokushobutsusai-2026(3041→1334字/-56%)だけで、
    # 増えるほうは greensnap/kourep/ore-no-plants など毎週動いている。
    # **向きを見るだけで、同じ材料から雑音と本物が分かれる。**
    # 一次情報を見て記録した回(cancel-reviewed.json)は cancel_suspects と
    # 同じ規則で黙らせる。判定を2か所に持たないため _reviewed を使い回す。
    _cw_shrunk = []
    for _sl, _pg in sorted((_cw.get('pages') or {}).items()):
        _b = (_pg or {}).get('prevTextLen')
        _a = ((_pg or {}).get('signature') or {}).get('textLen')
        if not isinstance(_b, int) or not isinstance(_a, int) or _b <= 0:
            continue
        if _a * 10 > _b * 6:          # 4割以上は減っていない
            continue
        if _swept and _reviewed.get(_sl, '') >= _swept:
            continue
        _cw_shrunk.append(
            f'{_sl}: 本文が {_b}→{_a}字（{(_a - _b) * 100 // _b:+d}%） '
            f'{(_pg or {}).get("url", "")}')
    add('cancel_watch_body_shrunk', '出典の本文が前回より4割以上短くなった',
        _cw_shrunk,
        '中止・延期の語は出ていないが、頁から中身が消えている。'
        '案内の取り下げ・別ページへの差し替え・出典の破損のどれか。'
        'JS で描く頁(Notion系など)は取得のたびに描画量が変わるので、'
        'それだけのこともある。一次情報を開いて '
        'scripts/cancel-reviewed.json に判断を書けば黙る'
        '（cancel_suspects と同じ規則）',
        severity='info')

    # 16y. 会期の始まりが、時間欄に書かれた開催日より大幅に前(2026-09-26)。
    #      Onokoro Green Festa は 9/26-27 の2日開催なのに、出典頁の公開日(9/1)を
    #      開始日に取って 2026-09-01〜27 で載っていた。時間欄は「26日 …／27日 …」と
    #      正しく2日分だけ書いていたので、両者を突き合わせれば機械で分かる。
    #      会期が7日を超え、時間欄が2日以上を日付で挙げ、そのどれもが開始日より後。
    _rng_bad = []
    for _e in events:
        _t = _e.get('time') or ''
        _ds = [int(x) for x in re.findall(r'(?<!\d)(\d{1,2})日', _t)]
        _a, _b = _e.get('date') or '', _e.get('dateEnd') or ''
        if len(set(_ds)) < 2 or not _a or not _b or _a[:7] != _b[:7]:
            continue
        try:
            _span = int(_b[8:10]) - int(_a[8:10])
        except ValueError:
            continue
        if _span > 7 and min(_ds) > int(_a[8:10]):
            _rng_bad.append(f"{_e.get('slug')}: 会期 {_a}〜{_b} / 時間欄 {_t[:40]}")
    add('date_range_vs_time', '会期の開始日が、時間欄に書かれた開催日より大幅に前',
        _rng_bad, '出典頁の公開日などを開始日に取っていないか、主催の告知で会期を確かめて '
        'date / dateDisplay を直す')

    # 16z. 主催者の Instagram(2026-09-23)。
    #      check-cancelled.py は Instagram を SKIP_DOMAINS で見ていないので、
    #      出典が Instagram の回は中止されても気づけなかった。
    #      scripts/ig-organizer-watch.py が Business Discovery で主催の最新投稿を
    #      取り、中止の言い切りがその回を指していれば signals.cancel に出す。
    #      一次情報を見て記録した回(cancel-reviewed.json)は同じ規則で黙る。
    _ow = load_json('organizer-posts.json', {}) or {}
    _ow_on = str(_ow.get('checkedOn') or '')
    _ow_cancel = []
    # organizer-posts.json は日次の巡回時点の写し。反映した後も次の巡回まで
    # 信号が残り、中止にした回で鳴り続けた(2026-09-26 アガベース)。
    # 今の events.json で中止済みなら対応済みとして黙る
    _ow_ev = {e.get('slug'): e for e in events if e.get('slug')}
    for _c in ((_ow.get('signals') or {}).get('cancel') or []):
        _sl = _c.get('slug', '')
        if _ow_on and _reviewed.get(_sl, '') >= _ow_on:
            continue
        if _sl in _ow_ev and sitelib.is_cancelled(_ow_ev[_sl]):
            continue
        # 延期を反映済み(rescheduled で、その投稿の日以後に直した回)なら黙る。後の投稿は鳴る
        _ev = _ow_ev.get(_sl) or {}
        if (_ev.get('eventStatus') == 'rescheduled' and _ev.get('previousStartDate')
                and str(_ev.get('updatedAt') or '') >= str(_c.get('postedOn') or '9999')):
            continue
        _ow_cancel.append(
            f"{_c.get('date','')} {_sl}: @{_c.get('username','')} の "
            f"{_c.get('postedOn','')} の投稿に「{'・'.join(_c.get('words') or [])}」 "
            f"{_c.get('permalink','')}")
    add('organizer_cancel_signal', '主催者のInstagramに中止・延期の告知が出ている',
        sorted(set(_ow_cancel)),
        '投稿と公式頁を開いて確認する(プレイブック §3.8)。中止なら events.json の eventStatus を cancelled に'
        'して cancelledOn / cancelReason を入れる(削除しない)。空振りなら '
        'scripts/cancel-reviewed.json に判断を書けば黙る')
    # 「中止の可能性が高い。決行は当日朝に判断」の予告は言い切りでないので signals.cancel に入らない。
    # 開催の3日前からの投稿だけを見る。その投稿を url / sourceUrl に載せるか、cancel-reviewed に書けば黙る
    _tent_re = re.compile(r'中止[^。\n]{0,12}可能性[^。\n]{0,6}(?:高|大き|あり|出て)|(?:決行|開催|中止)[^。\n]{0,12}(?:最終)?判断[^。\n]{0,20}(?:投稿|お知らせ|ご連絡)')
    _tent = []
    for _e in events:
        _d0, _d1 = str(_e.get('date') or ''), str(_e.get('dateEnd') or _e.get('date') or '')
        if not _d0 or _d1 < today or sitelib.is_cancelled(_e):
            continue
        _from = (_dt.date.fromisoformat(_d0) - _dt.timedelta(days=3)).isoformat()
        if _from > today:
            continue
        for _h in sitelib.organizer_ig_handles(_e):
            for _p in (((_ow.get('results') or {}).get(_h) or {}).get('posts') or []):
                _on, _lk = str(_p.get('timestamp') or '')[:10], _p.get('permalink') or ''
                _m = _tent_re.search(_p.get('caption') or '')
                if (not _m or '中止' not in (_p.get('caption') or '') or not _from <= _on <= _d1
                        or _lk in (_e.get('url'), _e.get('sourceUrl'))
                        or _reviewed.get(_e.get('slug'), '') >= _on):
                    continue
                _tent.append(f"{_d0} {_e.get('slug')}: @{_h} の {_on} の投稿に「{_m.group(0)}」 {_lk}")
    add('organizer_cancel_tentative', '主催が開催直前に中止の可能性を告知している', sorted(set(_tent)),
        '主催のプロフィールで決行・中止の投稿を確かめる。中止なら cancelled、未定なら説明文の先頭に書いて '
        'url をその投稿に替える。無関係なら scripts/cancel-reviewed.json に書けば黙る')

    # 信号は巡回の時点の写し。巡回の後にその投稿を出典に載せた回が会期で日付を覆っていれば対応済み
    def _ow_listed_after(_u):
        _code = (re.search(r'/(?:p|reel)/([^/?#]+)', _u.get('permalink') or '') or [None, ''])[1]
        _ds = _u.get('dates') or []
        if len(_code) < 8 or not _ds:
            return False
        for _e in events:
            if _code not in ' '.join(str(_e.get(k) or '') for k in
                                     ('url', 'sourceUrl', 'instagramPostId', 'instagramUrl', 'imageSource')):
                continue
            _a, _b = _e.get('date') or '', _e.get('dateEnd') or _e.get('date') or ''
            # 日程変更の告知は変更前の日も書く。当初の開始日は掲載済みの日として数える
            _prev = sitelib.previous_start_date(_e)
            if _a and all(_a <= d <= _b or d == _prev for d in _ds):
                return True
        return False
    # 巡回の後(decided >= 写しの checkedOn)に見送った投稿も対応済み。見張りが見送りを読めるのは次の取得から
    _rej_items = (load_json('rejected-events.json', {}) or {}).get('items') or []

    def _rej_touched(_r):
        # 見送りの記録を最後に動かした日。理由に投稿を書き足した見直しは revisitedOn に出る
        return max(str(_r.get('decided') or ''), str(_r.get('revisitedOn') or ''))

    def _ow_rejected_after(_u):
        _m = re.search(r'/(?:p|reel|tv)/([A-Za-z0-9_-]{8,})', _u.get('permalink') or '')
        return bool(_m and _ow_on) and any(
            _rej_touched(_r) >= _ow_on and _m.group(1) in json.dumps(_r, ensure_ascii=False)
            for _r in _rej_items)
    _ow_unl_all = (_ow.get('signals') or {}).get('unlisted') or []
    _ow_unl = [f"@{_u.get('username','')} {','.join(_u.get('dates') or [])}: "
               f"{_u.get('excerpt','')[:60]} {_u.get('permalink','')}"
               for _u in _ow_unl_all if not _ow_listed_after(_u) and not _ow_rejected_after(_u)]
    if len(_ow_unl) < len(_ow_unl_all):
        print(f'organizer_unlisted_dates: 巡回の後に掲載・見送りした回 {len(_ow_unl_all) - len(_ow_unl)}件を数えなかった')
    add('organizer_unlisted_dates', '主催者の最近の投稿に、当サイトに無い先の日付が出ている',
        _ow_unl,
        '次回の告知か、別イベントへの出店告知か、過去の回の振り返りか。'
        '主催の新しい回なら裏取りして掲載し、ワークショップ単独などは workshopOnly で見送る。'
        '主催の日程変更なら既存の回を直す(プレイブック §3.8)。出店告知なら何もしない',
        severity='info')
    # 見送りの記録が出典に挙げた投稿が、その日付のまま取りこぼし候補に残っている。
    # 見張りが見送りと投稿を突き合わせられていない(ig-organizer-watch.known_elsewhere)。
    # 写しより後の見送りは見張りがまだ読んでいないので数えない
    _rej_items = [_r for _r in _rej_items if not _ow_on or _rej_touched(_r) < _ow_on]
    _ow_rej_left = []
    for _u in ((_ow.get('signals') or {}).get('unlisted') or []):
        _m = re.search(r'/(?:p|reel|tv)/([A-Za-z0-9_-]{8,})', _u.get('permalink') or '')
        if not _m:
            continue
        for _r in _rej_items:
            if _m.group(1) not in json.dumps(_r, ensure_ascii=False):
                continue
            # 見送りが挙げた投稿なら、見送りの会期の外の日付(スタンプラリーの期限など)も既知
            _hit = sorted(set(_u.get('dates') or []))
            if _hit:
                _ow_rej_left.append(f"@{_u.get('username','')} {','.join(_hit)}: 見送り {_r.get('key','')} が同じ投稿 {_m.group(1)} を挙げている")
    # seriesWide の見送り(毎月の交換会)は日付を問わず名前で当たる。当たる投稿が候補に残っていれば同じ穴
    _sw = [_r for _r in _rej_items if _r.get('seriesWide') is True]
    for _u in ((_ow.get('signals') or {}).get('unlisted') or []):
        _ow_rej_left += [f"@{_u.get('username','')} {','.join(_u.get('dates') or [])}: "
                         f"seriesWide の見送り {_r.get('key','')} の名前が投稿に出ている"
                         for _r in _sw if sitelib.series_rejected(str(_u.get('excerpt') or ''), _r)]
    # seriesWide は日付で絞らないので、広い別名を1つ書くと、無関係の告知が候補に出ないまま落ちる。
    # 掲載中の回に当たる別名は広すぎる(「寄せ植えワークショップ」「SHOP OPEN DAY」)
    _sw_broad = [f'自己テスト失敗(sitelib._self_test_series_rejected): {_b}' for _b in sitelib._self_test_series_rejected()]
    for _e in events:
        _t = ' '.join([f"{_e.get('venue') or ''}で「{_e.get('name') or ''}」を開催", *map(str, _e.get('aliases') or [])])
        _sw_broad += [f"{_r.get('key','')} が掲載中の回に当たる: {_e.get('slug')}" for _r in _sw if sitelib.series_rejected(_t, _r)]
    add('series_rejection_broad', 'シリーズ全体の見送り(seriesWide)の名前が広すぎて、別の回まで落としている',
        sorted(_sw_broad),
        '別名を「店の名 + 型」の形にして狭める(rejected-events.json の _note)。掲載したシリーズなら見送りの記録を消す')
    add('organizer_unlisted_rejected_post', '見送り済みの投稿の日付が、主催の見張りの取りこぼし候補に残っている',
        sorted(set(_ow_rej_left)),
        'ig-organizer-watch.known_elsewhere が見送りと投稿を突き合わせていない。写しより前に決めた見送りだけを数える',
        severity='info')
    _ow_broken = []
    if not _ow_on:
        # 初回の巡回より前。ci-generated-paths は実在するパスしか受け付けないので
        # 空の器だけ先に置いてある
        _ow_broken.append('まだ一度も取得していない(ig-organizer-watch.py が走っていない)')
    else:
        if _ow.get('fatal'):
            _ow_broken.append(str(_ow['fatal']))
        _ow_st = _ow.get('stats') or {}
        _ow_t = int(_ow_st.get('targets') or 0)
        _ow_f = int(_ow_st.get('fetched') or 0)
        # 周期取得(2026-09-23)にしてからは、今回0件でも直近3日の結果が残っていれば
        # 見張りは生きている。同じ時間に何度も回すとアプリの呼び出し上限(#4)で
        # 1件目から止まるが、次の回に持ち越されるだけで壊れてはいない
        _ow_r = _ow_st.get('readable')
        if _ow_r is not None:
            if int(_ow_r) == 0:
                _ow_broken.append('直近3日に取得できた主催が1件も無い'
                                  + (f"（{_ow['stopped']}）" if _ow.get('stopped') else ''))
        elif _ow_t and _ow_f == 0:
            _ow_broken.append(f'主催 {_ow_t} 件のうち1件も取得できていない')
        if _ow_on and re.fullmatch(r'\d{4}-\d{2}-\d{2}', _ow_on):
            import datetime as _dtow
            _ow_age = (_dtow.date.fromisoformat(today_s)
                       - _dtow.date.fromisoformat(_ow_on)).days
            if _ow_age >= 3:
                _ow_broken.append(f'最後の取得が {_ow_on}（{_ow_age}日前）')
    add('organizer_watch_broken', '主催者のInstagramの見張りが機能していない',
        _ow_broken,
        'IG_PAGE_TOKEN の失効か、daily.yml の取得ステップが落ちている。'
        'この状態では organizer_cancel_signal が0件でも中止が無い証拠にならない',
        severity='info' if not _ow_on else 'urgent')

    # 主催の投稿から出店者を読む処理(extract-vendors.py)が止まっていないか(2026-12-30)。
    # 回の頁の出店者一覧と店の頁は、読めなくても黙って増えなくなるだけで、頁を見ても気づけない。
    # 主催の投稿は毎日取れているのに、一覧を読めた最新の投稿がこの日数より古ければ鳴らす
    import datetime as _dtv
    _vq_days = 10
    _vend = (load_json('event-vendors.json', {}) or {}).get('events') or {}
    _vend_on = max((v.get('on') or '' for v in _vend.values()), default='')
    _vend_bad = []
    if not _vend:
        _vend_bad.append('event-vendors.json が空か読めない')
    elif _ow_on and (_dtv.date.fromisoformat(_ow_on) - _dtv.date.fromisoformat(_vend_on)).days > _vq_days:
        _vend_bad.append(f'一覧を読めた最新の投稿が {_vend_on}(主催の投稿は {_ow_on} まで取れている)')
    if subprocess.run([sys.executable, rp('scripts', 'extract-vendors.py'), '--self-test'],
                 capture_output=True).returncode:
        _vend_bad.append('自己テスト失敗(extract-vendors.py --self-test)')
    add('vendor_extract_broken', '主催の投稿から出店者を読む処理が止まっている', _vend_bad,
        'python3 scripts/extract-vendors.py を手で回し、出力の回数と自己テストを見る', severity='urgent')

    # 16z1b. time が、その回の主催の告知投稿に書かれた時刻と食い違う(2026-10-07)。
    #        生産者の巡業の回(商業施設・10/17-18)の time は 10:00〜21:00 だったが、
    #        告知は「⏰ 10:00〜18:00（2日目17:00終了）」。
    #        21:00 は施設の頁の営業時間で、sync-events の enrich が書いた
    #        (10-07 に enrich は出典の頁以外から time を採らなくなったが、それ以前に
    #        書かれた値は残る)。告知本文は organizer-posts.json に入っており、照合すれば
    #        機械で分かったのに、誰も照合していなかった。
    #        照合するのは、その回の url / sourceUrl / imageSource / instagramPostId が
    #        指す投稿だけ(主催の他の投稿は別の回のことがある)。告知に開催時間らしい
    #        範囲(2時間以上・営業時間の行を除く)があり、time の範囲が1つも一致しないときに
    #        鳴る。読み方は sitelib.time_ranges / announced_hours。
    #        09-23〜10-07 の organizer-posts.json 33版に当てて、比べられた45件は全部一致、
    #        食い違いは下妻の1件だけだった。
    _posts_by_code = {}
    for _r in (_ow.get('results') or {}).values():
        for _p in (_r.get('posts') or []):
            _m = sitelib.IG_POST_RE.search(_p.get('permalink') or '')
            if _m:
                _posts_by_code[_m.group(1)] = _p
    #  2026-10-08 に照合の範囲を広げた。紐づいた投稿だけを見ていたので、
    #        (1) 出典が主催のプロフィールで投稿に紐づいていない回(NIGHTWALKER は告知の
    #            「11月1日（日）10:00〜15:00」が time に無いまま40日載っていた)と、
    #        (2) 紐づいた投稿が古い速報の回(JSS秋の多肉市は6月の「10:00〜16:00(仮)」に
    #            紐づき、9月の確定の告知「10:00～15:30」を誰も見ていなかった)が素通りした。
    #        紐づいた投稿で食い違いが無い回は、主催の投稿のうち名前と会期の全日を書いている
    #        ものの「日付つきの開催時間」(◯月◯日 10:00〜16:00)を見て、time に無い時刻を出す。
    #        time が空の回も対象(THE BOTANICAL SHOW 6th は告知に両日の時刻があるのに空だった)。
    #        同じ日を書いた投稿が複数あれば新しいほうだけ。規則は sitelib.organizer_post_hours_missing。
    #        09-23〜10-08 の日次の版に当てて、出たのは14回分ですべて実際の欠け・食い違い
    #        (開催前の7回を 10-08 に直した。残りは開催日を過ぎていた)。誤検知は0。
    _posts_by_acc = {}
    for _u, _r in (_ow.get('results') or {}).items():
        if _r.get('ok'):
            _posts_by_acc[_u.lower()] = _r.get('posts') or []
    _time_post_bad = []
    _time_post_slugs = set()
    # 同じ日に複数の会場の時刻を並べた投稿は、その回の会場の行だけを比べる(2026-10-13)。
    # 規則の自己テストを毎回走らせ、落ちたらこの検査の行として出す(呼ぶ側の無いテストにしない)
    for _bad in sitelib._self_test_dated_hours_place():
        _time_post_bad.append(f"自己テスト失敗(sitelib._self_test_dated_hours_place): {_bad}")
    # 2026-10-16。告知の日付の行の「10月24日(土)・25日(日)」(月を省いた2日目)と、2日を並べた見出しの下の
    # 「⏰ 10:00〜17:00」を読めず、生産者の巡業の2回は告知に時刻があるのに
    # time が空のまま通っていた。日だけの見出し(「▶︎ 5日(土) 17:00-22:00」)と、会期の中の1晩の企画
    # (OPENING EVENT)の時刻も同じ規則で読む。organizer-posts.json の50版(09-23〜10-16)に当てて、
    # 増えたのは5回分(開催前3・開催済み1・後で直った1)ですべて実際の欠け・食い違い。消えた行は0
    for _bad in sitelib._self_test_dated_hours_multi():
        _time_post_bad.append(f"自己テスト失敗(sitelib._self_test_dated_hours_multi): {_bad}")
    # 2026-10-17。同じ主催が同じ日に別の店で開く回(ジョイフルエーケー 大曲 10:00〜12:00・大麻 14:00〜16:00)は、
    # 1店だけを書いた告知の時刻を、もう一方の回の欠けとして出していた。同じ主催の別の回の time にある時刻は除く
    for _bad in sitelib._self_test_hours_sibling():
        _time_post_bad.append(f"自己テスト失敗(sitelib._self_test_hours_sibling): {_bad}")
    # 2026-10-24。協賛・ゲストの「来店予定 10:00〜12:00」を開催時間と読み、RARE PLANTS COLLECTION が鳴った
    for _bad in sitelib._self_test_guest_visit_hours():
        _time_post_bad.append(f"自己テスト失敗(sitelib._self_test_guest_visit_hours): {_bad}")
    for _bad in sitelib._self_test_event_section():
        _time_post_bad.append(f"自己テスト失敗(sitelib._self_test_event_section): {_bad}")
    for _bad in sitelib._self_test_start_time_list():
        _time_post_bad.append(f"自己テスト失敗(sitelib._self_test_start_time_list): {_bad}")
    # 2026-11-03。過去の回の中止告知(isij.net の2024年の例会)が頁に残り、2026-12-20 の回が毎巡回鳴った。
    # check-cancelled.drop_past_notice の自己テスト。壊れると見張りの規則が黙って戻る
    try:
        import importlib.util as _ilu2
        _sp = _ilu2.spec_from_file_location(
            '_cc_selftest', os.path.join('scripts', 'check-cancelled.py'))
        _cc = _ilu2.module_from_spec(_sp)
        _sp.loader.exec_module(_cc)
        for _bad in _cc._self_test_past_notice():
            _time_post_bad.append(f"自己テスト失敗(check-cancelled._self_test_past_notice): {_bad}")
    except Exception as _ex:
        _time_post_bad.append(f"自己テストを実行できない(check-cancelled): {_ex}")
    # 主催のアカウントごとの回(この検査と、下の会期のずれの検査が使う)
    _by_acc_ev = {}
    for e in events:
        for _acc in sitelib.organizer_ig_handles(e):
            _by_acc_ev.setdefault(_acc, []).append(e)
    # 主催の投稿どうしで時刻が割れ、一次情報を見て掲載の時刻を残すと決めた投稿(slug, 投稿コード)。
    # 投稿が最新12件から外れるまで毎日鳴るのを止める。決めた回と投稿だけに効く
    _time_rv = {(str(_r.get('slug') or ''), str(_r.get('post') or ''))
                for _r in (load_json(os.path.join('scripts', 'time-reviewed.json'), {}) or {}).get('items', [])
                if isinstance(_r, dict)}
    _time_rv_hit = 0
    for e in events:
        _t = e.get('time') or ''
        _end = e.get('dateEnd') or e.get('date')
        if (e.get('status') != 'upcoming' or sitelib.is_cancelled(e)
                or (_end and _end < today)):
            continue
        _ev_r = set(sitelib.time_ranges(_t))
        if _ev_r:
            _codes = set()
            for _k in ('url', 'sourceUrl', 'imageSource', 'instagramUrl'):
                _m = sitelib.IG_POST_RE.search(e.get(_k) or '')
                if _m:
                    _codes.add(_m.group(1))
            if e.get('instagramPostId'):
                _codes.add(e['instagramPostId'])
            _cap_r, _src = set(), []
            for _c in sorted(_codes):
                if (e.get('slug'), _c) in _time_rv:
                    _time_rv_hit += 1
                    continue
                if _c in _posts_by_code:
                    # 会期の外の日付にだけ紐づく時刻は比べない(2026-10-10。巡業日程の投稿の冒頭にある
                    # 別の催し 12/19 の時刻で、高知 10/18 の回が鳴った)。sitelib.announced_hours_for_event
                    # 見出しで複数の催しを並べた投稿は、この回の節だけを読む(sitelib.event_section)
                    _rr = sitelib.announced_hours_for_event(
                        sitelib.event_section(_posts_by_code[_c].get('caption') or '', e),
                        sitelib.event_month_days(e))
                    if _rr:
                        _cap_r |= set(_rr)
                        _src.append(_c)
            if _cap_r and not (_ev_r & _cap_r):
                _time_post_bad.append(
                    f"{e.get('slug')}: time「{_t[:40]}」/ 告知 "
                    f"{'・'.join(sitelib.format_time_range(r) for r in sorted(_cap_r))} "
                    f"({', '.join(_src)})")
                _time_post_slugs.add(e.get('slug'))
                continue
        _miss = sitelib.organizer_post_hours_missing(
            e, _posts_by_acc, [o for _acc in sitelib.organizer_ig_handles(e) for o in _by_acc_ev.get(_acc, [])])
        _miss_all = len(_miss)
        _miss = [m for m in _miss
                 if (e.get('slug'), (sitelib.IG_POST_RE.search(m[2]) or [None, m[2]])[1]) not in _time_rv]
        _time_rv_hit += _miss_all - len(_miss)
        if _miss:
            _links = sorted({(sitelib.IG_POST_RE.search(_l) or [None, _l])[1] for _, _, _l, _ in _miss})
            _time_post_bad.append(
                f"{e.get('slug')}: time「{_t[:40] or '(空)'}」/ 告知に "
                f"{'・'.join(f'{_d[0]}/{_d[1]} {sitelib.format_time_range(_r)}' for _d, _r, _, _ in _miss)}"
                f" がある ({', '.join(_links)})")
            _time_post_slugs.add(e.get('slug'))
    if _time_rv_hit:
        print(f'  time_vs_organizer_post: scripts/time-reviewed.json で外した照合 {_time_rv_hit} 件')
    add('time_vs_organizer_post', 'time が主催の告知投稿に書かれた時刻と食い違う・欠けている',
        sorted(_time_post_bad),
        '告知の時刻に直す(日ごとに違えば「10:00〜18:00（最終日は17:00まで）」の形)。'
        '告知が後から時刻を変えたなら新しいほうに合わせる。出典がプロフィールや古い速報なら、'
        '時刻を書いた告知の投稿に sourceUrl を差し替える(紐づいた投稿と食い違って鳴り直すため)。'
        'enrich が書いた値なら、出所は sync-events / weekly-enrichment のログの Found: の行で分かる。'
        '主催の投稿どうしで時刻が割れて掲載の値を残すなら、scripts/time-reviewed.json に slug と投稿コードを書く')

    # 開催前の回で、主催の投稿が入場料を書いているのに admission が空(2026-12-30)。
    # 載せたあとの投稿で入場料が出ても、読み直す工程が無かった。開催予定243件のうち入場料があるのは32件で、
    # 手元の投稿に書いてあるのに空の回が5件あった
    _adm_post = [f"{e.get('slug')}: 「{_g[0][0]}」({(sitelib.IG_POST_RE.search(_g[0][1]) or [None, _g[0][1]])[1]}, {_g[0][2]})"
                 for e in events
                 if is_upcoming(e, today_s) and not is_cancelled(e) and not (e.get('admission') or '').strip()
                 and (_g := sitelib.organizer_post_admission(e, _posts_by_acc))]
    _adm_post += [f'自己テスト失敗(sitelib._self_test_organizer_post_admission): {_b}'
                  for _b in sitelib._self_test_organizer_post_admission()]
    add('admission_in_organizer_post', '開催前の回で、主催の投稿が入場料を書いているのに admission が空',
        sorted(_adm_post),
        '投稿を開いて admission に書く。無料なら「入場無料」、日や時間帯で違えば「2/27 先行入場1,000円・一般500円、2/28 入場無料」の形。'
        '同じ投稿に開場の時刻があり time が空なら一緒に入れる', severity='urgent')

    # 16z1b. 主催の最新の告知が書く会期が、掲載の会期と1〜3日ずれている(2026-10-16)。
    #        hugcoffee 南町店の PLANTS and COFFEE は 10-15 の告知が「CHAM POP UP 10月23日(金)〜11月1日(日)」、
    #        掲載は 09-20・10-07 の投稿どおり 10/24 からのままだった。organizer_unlisted_dates は 10/23 を
    #        「掲載済みの回を含む上位の会期」とみなして黙るので、主催が会期を動かしても誰も見ていなかった。
    #        規則は sitelib.organizer_post_span_drift(名前の鍵を書いた最新の投稿・上位の催しの語と
    #        同じ主催の別の回で埋まる日は除く)。organizer-posts.json の50版(09-23〜10-16)に当てて出たのは3回:
    #        PLANTS and COFFEE(10/23 からに直した)、BOTANICAL STYLE 別府(掲載は1日・主催の年内予定の投稿は 10/10-11。
    #        開催済みで確かめていない)、ジョイフルエーケー屯田(3店を並べた投稿の 10/17-18。翌日に残り2店を掲載)。
    #        どちらの投稿が正しいかは人が決めるので info
    _span_bad = []
    for _bad in sitelib._self_test_organizer_post_span():
        _span_bad.append(f"自己テスト失敗(sitelib._self_test_organizer_post_span): {_bad}")
    for e in events:
        _end = e.get('dateEnd') or e.get('date')
        if (e.get('status') != 'upcoming' or sitelib.is_cancelled(e) or not e.get('date')
                or (_end and _end < today)):
            continue
        _others = [o for _acc in sitelib.organizer_ig_handles(e) for o in _by_acc_ev.get(_acc, [])]
        for _x, _y, _link, _ts in sitelib.organizer_post_span_drift(e, _posts_by_acc, _others):
            _code = (sitelib.IG_POST_RE.search(_link) or [None, _link])[1]
            _span_bad.append(f"{e.get('slug')}: 掲載 {e.get('date')}〜{_end} / 主催の {_ts} の告知は "
                             f"{_x}〜{_y} ({_code})")
    add('organizer_post_span_differs', '主催の最新の告知が、掲載の会期と1〜3日ずれた会期を書いている',
        sorted(_span_bad),
        '投稿を開いて、主催が会期を動かしたのか、別の回・上位の催しの会期なのかを見る。動かしたなら '
        'date / dateEnd / dateDisplay と説明文の会期を直し、出典をその投稿に替える。掲載が正しければ何もしない'
        '(投稿が最新12件から外れるか、会期を過ぎれば消える)',
        severity='info')

    # 16z1b2. 主催が日程変更を告知したのに、変更後の日を持つ回が無い。
    #         organizer_post_span_differs は1〜3日のずれしか見ず、organizer_unlisted_dates は最近の投稿しか見ない。
    #         変更後の日がまだ先なら、投稿が古くても鳴らす。
    _resched = []
    for _bad in sitelib._self_test_rescheduled_dates():
        _resched.append(f"自己テスト失敗(sitelib._self_test_rescheduled_dates): {_bad}")
    for _acc, _evs in _by_acc_ev.items():
        for _p in _posts_by_acc.get(_acc, []):
            _new = [d for d in sitelib.rescheduled_dates(_p.get('caption') or '', str(_p.get('timestamp') or '')[:10])
                    if d >= today]
            if not _new or any((_e.get('date') or '') <= d <= (_e.get('dateEnd') or _e.get('date') or '')
                               for _e in _evs for d in _new):
                continue
            _code = (sitelib.IG_POST_RE.search(_p.get('permalink') or '') or [None, _p.get('permalink')])[1]
            _resched.append(f"@{_acc}: 変更後 {', '.join(_new)} の回が無い ({_code})")
    add('organizer_reschedule_unapplied', '主催が告知した日程変更が掲載に入っていない', sorted(set(_resched)),
        '投稿を開き、該当の回の date / dateEnd / dateDisplay / 説明文 / 出典を直して rescheduled にする'
        '(プレイブック §3.8)。旧日程のフライヤーは外す。載せていない催しの日程変更なら、投稿のショートコードを見送りの理由に書く')

    # 16z1c. time が、説明文に書いた開催時間と食い違う・欠けている(2026-10-08)。
    #        説明文は告知を読んで書いているので、そこに出た開催時間は time にもあるはず。
    #        主催の投稿が読めない回(個人アカウント・Web の告知・12件より古い投稿)は上の照合が
    #        届かないので、自分の説明文と突き合わせる。7〜9月に time が空のまま説明文が
    #        「10時から16時」と書く回が30件、説明文の「27日は9時から16時」が time に無い回が
    #        2件あった(DIO PLANTS FES は time が両日とも1時間ずれたまま開催日を過ぎた)。
    #        規則は sitelib.description_hours_missing。上の検査に出た回は引く(同じ事実を2行に出さない)。
    #        07-01〜10-08 の events.json 84日分に当てて34回分が出て、誤検知は0(上の検査に出る回を除く)。
    #        2026-10-14: 日を名乗らない範囲も比べ(undated)、time が入っている回は開催済みも見る。
    #        PICNIC GARDEN vol.23(8/2)は説明文「11時から16時まで」/ time 7:00〜16:00、富士多肉(8/29)は
    #        「10時から14時まで販売」/ 10:00〜16:00 のまま会期を過ぎていた。どちらも 07-27 の enrich が
    #        出典でない一覧の頁から書いた time で、1日だけの回は日を名乗らないので、この検査は time が
    #        入っていると素通しだった(10-08 に足したときは開催前だけを見たので、それより前に終わった回も外れた)。
    #        time が空の開催済みの回は 10-11 に説明文で埋めた残り(曜日ごとの時刻で time の形にならない回)なので数えない。
    #        03-26〜10-14 の486版で、出たのは今回の2件と、後で直された4件(uomachi・NIGHTWALKER・ロビン・DIO)だけ(誤検知0)。
    #        植祭 Global Botanical Jam の「問い合わせは…10時から17時まで受け付けている」は _DESC_NOT_HOURS で外した。
    _time_desc_bad = []
    for e in events:
        _end = e.get('dateEnd') or e.get('date')
        if sitelib.is_cancelled(e) or e.get('slug') in _time_post_slugs:
            continue
        _t = e.get('time') or ''
        _ahead = e.get('status') == 'upcoming' and not (_end and _end < today)
        if not _t.strip() and not _ahead:
            continue
        _iss = sitelib.description_hours_missing(e, undated=True)
        if not _iss:
            continue
        if not _t.strip():
            _time_desc_bad.append(f"{e.get('slug')}: time が空 / 説明文に "
                                  f"{sitelib.format_time_range(_iss[0][1])}")
        else:
            _time_desc_bad.append(
                f"{e.get('slug')}: time「{_t[:40]}」/ 説明文に "
                + '・'.join((f'{_d.month}/{_d.day} ' if _d else '') + sitelib.format_time_range(_r)
                           for _d, _r in _iss))
    for _bad in sitelib._self_test_description_hours():
        _time_desc_bad.append(f'自己テスト失敗(sitelib._self_test_description_hours): {_bad}')
    add('time_vs_description', 'time が説明文に書いた開催時間と食い違う・欠けている',
        sorted(_time_desc_bad),
        '主催の告知で確かめて、time(と食い違っていれば説明文)を直す。日ごとに違えば'
        '「14:00〜20:00（11/1は10:00〜15:00）」の形。説明文の時刻が企画や常設の店の時間なら、'
        '同じ文にその語(オークション・営業 など)を書けば数えない')

    # 16z1d. 説明文が「未発表・告知待ち」と書く項目に値が入っている(2026-10-14)。
    #        Jolie Nursery の新潟の回(10/10-11)は説明文が「開始時刻は主催の告知待ち。」のまま、time に
    #        9:00〜16:00 が入って会期を過ぎていた。09-16 の sync-events の enrich が、出典の一覧頁
    #        (jolienursery.co.jp/pages/events)に並ぶ別の回(茨木 9/19)の時刻を書いたもの。説明文に
    #        時刻が無いので time_vs_description は働かない。値を埋める側(enrich・アイキャッチの回・手の修正)が
    #        「未発表」の一文を消し忘れても同じ形になる。規則は sitelib.description_claims_unannounced。
    #        03-26〜10-14 の486版で出たのはこの1件だけ(誤検知0。出店時間・配布時間は主題から外した)。
    _unann_bad = []
    for e in events:
        if sitelib.is_cancelled(e):
            continue
        for _f, _sent in sitelib.description_claims_unannounced(e):
            _unann_bad.append(f"{e.get('slug')}: {_f}「{str(e.get(_f))[:30]}」/ 説明文「{_sent[:60]}」")
    for _bad in sitelib._self_test_description_claims_unannounced():
        _unann_bad.append(f'自己テスト失敗(sitelib._self_test_description_claims_unannounced): {_bad}')
    add('desc_claims_unannounced', '説明文が「未発表・告知待ち」と書く項目に値が入っている',
        sorted(_unann_bad),
        '値の出所を確かめる。出典の告知にあれば説明文のその一文を消し、無ければ値を消す。'
        'enrich が書いた値なら sync-events / weekly-enrichment のログの Found: で頁が分かる'
        '(一覧の頁から別の回の値を拾っていないか)')

    # 16z2. アイキャッチ候補(2026-09-23)。ig-organizer-watch.py が主催の最新投稿の
    #       原寸画像から staging/eyecatch/ に置く。採否は人が画像を見て決める
    #       (機械の照合は根拠にならない)。置いたまま誰も見ないと候補が腐る
    _ec = load_json(os.path.join('staging', 'eyecatch', 'candidates.json'), {}) or {}
    _ec_items = [f"{_v.get('date','')} {_k}: {_v.get('post','')}（{(_v.get('why') or {}).get('by','')}）"
                 for _k, _v in sorted((_ec.get('items') or {}).items(),
                                      key=lambda x: x[1].get('date') or '')]
    if _ow.get('eyecatchError'):
        _ec_items.insert(0, f"候補作りが失敗している: {_ow['eyecatchError']}")
    add('eyecatch_candidates_pending', 'アイキャッチ候補が採否待ち',
        _ec_items,
        'staging/eyecatch/<slug>.jpg を1枚ずつ Read で見て(プレイブック §3.7)、来場者向けの告知なら '
        'python3 scripts/apply-eyecatch.py --approve <slug>、違えば '
        '--reject "<slug>=理由"。迷ったら捨てる',
        severity='info')

    # 17. 構造化データ。JSON-LDが壊れても画面は何も変わらないため、
    #     リッチリザルトだけが黙って落ちる。全ページのブロックをパースして、
    #     さらに Event の日付・名称が events.json と一致するかを見る。
    #     不一致は詳細ページの再生成漏れ(2026-08-11に検査化)。
    _LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
    ld_bad, ld_drift, ld_blank, ld_place, ld_addr, ld_ent, twice = [], [], [], [], [], [], []
    _LD_ENT = re.compile(r'&(?:amp|quot|lt|gt|#x?[0-9a-fA-F]+);')
    _TWICE = re.compile(r'&amp;(?:amp|quot|lt|gt|#x?[0-9a-fA-F]+);')
    _LD_PAREN = re.compile(r'[（(]([^（()）]+)[)）]\s*$')
    # 「市/区/町/村/字 + 数字-数字」または「丁目・番地・字」を含む値は
    # 施設名ではなく住所。『コロレ（横）』のような但し書きは拾わない。
    _LD_BARE_ADDR = re.compile(r'[市区町村郡][^\s]*?\d+[-−ー]\d+|丁目|番地|字')
    ev_by_slug = {e.get('slug'): e for e in events}
    for f in sorted(glob.glob(rp('**', '*.html'), recursive=True)):
        rel = os.path.relpath(f, REPO).replace(os.sep, '/')
        # templates/ は {{placeholder}} を含む素材なのでJSONにならない
        if rel.startswith(('archive/', 'staging/', 'new/', 'templates/')):
            continue
        try:
            txt = open(f, encoding='utf-8').read()
        except OSError:
            continue
        blocks = []
        for m in _LD.finditer(txt):
            try:
                blocks.append(json.loads(m.group(1)))
            except ValueError as ex:
                ld_bad.append(f'{rel}: {ex}'[:140])
        # HTML 用に直した文字が構造化データにそのまま入ると、名前が「Plant &amp; Pot」になる。
        # 二度直すと、頁の文字も「&amp;」と読める形で出る(2026-12-31 に49枚と、店の頁のパンくず14枚)
        _e = next((_LD_ENT.search(m.group(1)) for m in _LD.finditer(txt) if _LD_ENT.search(m.group(1))), None)
        if _e:
            ld_ent.append(f'{rel}: {_e.string[max(0, _e.start() - 20):_e.end() + 12]}')
        _t2 = _TWICE.search(txt)
        if _t2:
            twice.append(f'{rel}: {txt[max(0, _t2.start() - 20):_t2.end() + 12]}')
        slug = os.path.basename(rel)[:-5]
        ev = ev_by_slug.get(slug) if rel.startswith('events/') else None
        if not ev:
            continue
        node = None
        for b in blocks:
            for c in (b if isinstance(b, list) else [b]):
                if isinstance(c, dict) and c.get('@type') == 'Event':
                    node = c
        if node is None:
            ld_drift.append(f'{slug}: Event の JSON-LD が無い')
            continue
        # 空文字のキーは「値が無い」ではなく「空という値がある」と解釈される。
        # 会場不明の回は Place.name をキーごと省くのが正で、'' を出しては駄目。
        for _k, _v in (('location', node.get('location')), ('organizer', node.get('organizer'))):
            if isinstance(_v, dict):
                for _kk, _vv in _v.items():
                    if isinstance(_vv, str) and _vv.strip() == '':
                        ld_blank.append(f'{slug}: {_k}.{_kk} が空文字')

        # Place.name は「会場の名前」であって住所ではない。住所は
        # PostalAddress 側に置く場所がある。ここに住所が混ざると、
        # リッチリザルトの会場欄が「宮島口しゃもじ広場（広島県廿日市市…）」の
        # ように括弧ごと出るか、施設名を持たない番地だけの会場を主張する。
        # 表示側には既に sitelib.venue_display / split_venue があり
        # 括弧書きを落としているのに、JSON-LD だけが生の location を
        # そのまま入れていた(2026-09-14 に 17件検出)。
        _pn = ((node.get('location') or {}).get('name') or '') \
            if isinstance(node.get('location'), dict) else ''
        _pn = _html.unescape(_pn).strip()
        if _pn:
            _m = _LD_PAREN.search(_pn)
            if _m and any(_m.group(1).strip().startswith(_p) for _p in _P2R):
                ld_place.append(f'{slug}: Place.name に住所の括弧書き → {_pn[:40]}')
            elif _LD_BARE_ADDR.search(_pn):
                ld_place.append(f'{slug}: Place.name が住所そのもので施設名がない'
                                f' → {_pn[:40]}')

        # 頁に出している住所を構造化データにも渡しているか。venue を会場名だけにした 2026-09 から、
        # 住所が location にしか無い320枚で抜けていた(2026-12-31)
        _shown = re.search(r'class="venue-addr">([^<]*)<', txt)
        _street = ((node.get('location') or {}).get('address') or {}).get('streetAddress') or ''
        if _shown and _shown.group(1).strip() != _street.strip():
            ld_addr.append(f'{slug}: 頁={_html.unescape(_shown.group(1))!r} JSON-LD={_html.unescape(_street)!r}')

        want_end = ev.get('dateEnd') or ev.get('date')
        for label, got, want in (
                ('startDate', (node.get('startDate') or '')[:10], ev.get('date')),
                ('endDate', (node.get('endDate') or '')[:10], want_end),
                ('name', _html.unescape(node.get('name') or ''), ev.get('name'))):
            if label == 'endDate' and not got:
                continue
            if got != want:
                ld_drift.append(f'{slug}: {label} 頁={got!r} data={want!r}')
    add('jsonld_invalid', 'JSON-LDがJSONとして壊れているページ(リッチリザルトが落ちる)',
        sorted(ld_bad),
        'データ側にエスケープされていない引用符・制御文字が無いか見る')
    add('jsonld_data_drift', '詳細ページのJSON-LDがevents.jsonと不一致(再生成漏れ)',
        sorted(ld_drift),
        'build-detail-pages.py を回す。差分が残るならテンプレート側を疑う')
    add('html_escaped_twice', '文字の直しが二重にかかり、頁に「&amp;」や「&quot;」の字がそのまま出ている', sorted(twice),
        'html_escape を2回通している。パンくずと一覧の部品は受け取った側で直すので、元の文字で渡す')
    add('jsonld_html_entity', '構造化データの名前や説明に、HTML 用に直した文字(&amp; など)が残っている', sorted(ld_ent),
        '構造化データに入れる文字は html_escape でなく sitelib.json_text を通す')
    add('jsonld_address_missing', '頁に出している住所が、検索に渡す構造化データに入っていない',
        sorted(ld_addr), 'build-detail-pages.make_event_jsonld の住所を split_venue と同じ値にする')
    add('jsonld_blank_value', 'JSON-LDに空文字の値(値が無いのではなく空を主張してしまう)',
        sorted(ld_blank),
        '会場や主催が不明な回は、空文字を入れずキーごと省く。build-detail-pages.py のテンプレート側で分岐する')

    add('jsonld_place_name_not_venue',
        'JSON-LDのPlace.nameが会場名でなく住所(リッチリザルトの会場欄が壊れる)',
        sorted(ld_place),
        'build-detail-pages.make_event_jsonld で split_venue を通し、'
        '住所は PostalAddress.streetAddress に置く。'
        '施設名が無い回は Place.name ごと省く')

    add('rakuten_config_missing', '楽天API設定の欠落(欠けると商品画像が出ずテキスト表示になる)',
        missing_cfg, f'検索語 {len([k for k in kws if k])} 件がこの設定に依存する', severity='info')

    # 使えないトラッキングIDのリンクが頁に残っていないか(2026-09-23 追加)。
    # Amazon アソシエイトが終了して affiliate-links.json の tag を空にしても、
    # 生成し直していない頁や手書きの頁に旧ID agavenavi-22 のリンクが残ると、
    # 成果の付かない送客を続ける。設定と違う tag= を持つ Amazon リンクを全頁で探す
    _amz_tag = ((links.get('asp') or {}).get('amazon') or {}).get('tag') or ''
    _amz_dead = []
    # Amazon アソシエイトの表記(運営規約第5条。2026-10-20 追加)。「Amazonのアソシエイトとして、
    # [名称]は適格販売により収入を得ています」をサイトに目立つように出すことが求められるのに、
    # 2026-10-20 まで全頁のどこにも無かった。sitelib.site_footer が出すので、フッターを持つ頁で
    # 欠けていれば、その頁の生成経路がフッターを sitelib から取っていない
    _amz_disc_missing = []
    _AMZ_TAG_RE = re.compile(r'amazon\.co\.jp/[^"\'\s>]*[?&]tag=([A-Za-z0-9_-]+)')
    for f in sorted(glob.glob(rp('**', '*.html'), recursive=True)):
        rel = os.path.relpath(f, REPO).replace(os.sep, '/')
        if rel.startswith(('staging/', 'templates/')):
            continue
        try:
            _txt = open(f, encoding='utf-8').read()
        except OSError:
            continue
        if _amz_tag and '<footer class="footer">' in _txt and 'Amazonのアソシエイトとして' not in _txt:
            _amz_disc_missing.append(rel)
        if rel.startswith('archive/'):
            continue
        _bad = sorted({t for t in _AMZ_TAG_RE.findall(_txt) if t != _amz_tag})
        if _bad:
            _amz_dead.append(f"{rel}: tag={','.join(_bad)}")
    add('affiliate_dead_tag', '設定に無いトラッキングIDのAmazonリンクが頁に残っている',
        _amz_dead,
        'affiliate-links.json の asp.amazon.tag と違う ID。成果が付かない。'
        'ガイドは build-guides.py で作り直す。手書き頁なら直接直す')
    add('amazon_disclosure_missing', 'Amazonアソシエイトの表記がフッターに無い頁',
        _amz_disc_missing,
        '運営規約第5条の表記。無いとアカウントを止められうる。表記は sitelib.amazon_disclosure_html、'
        '全頁へは site_footer() 経由で入る(手書き頁は sync-footers.py)。build-all.sh で作り直す',
        severity='urgent')

    # メルカリのリンク(2026-10-20 追加)。asp.mercari.links はアンバサダーのダッシュボードで
    # 生成したものをそのまま持つ(規約でリンク先URLの変更・自作は禁止)。見るのは「生成した形を
    # していない」「出す先(genres・fallback・guides)の検索にリンクが無い」の2つ。
    # 無いと affiliate.js はその行を黙って出さないので、誰も気づかない
    _mer = (links.get('asp') or {}).get('mercari') or {}
    _mer_bad = []
    if _mer:
        _mer_links = _mer.get('links') or {}
        for _kw, _modes in sorted(_mer_links.items()):
            for _mode, _u in sorted((_modes or {}).items()):
                if not re.match(r'https://jp\.mercari\.com/search\?afid=\d+&', _u or ''):
                    _mer_bad.append(f'{_kw}/{_mode}: 生成したリンクの形でない({(_u or "")[:60]})')
        _need = {(g, m) for g in (_mer.get('genres') or []) + [_mer.get('fallback') or '']
                 if g for m in ('onSale', 'soldOut')}
        for _slug, _g in sorted((_mer.get('guides') or {}).items()):
            _need.add((_g.get('keyword') or '', _g.get('mode') or 'onSale'))
            if not os.path.exists(rp('guides', f'{_slug}.html')):
                _mer_bad.append(f'guides.{_slug}: そのガイドが無い')
        for _kw, _mode in sorted(_need):
            if not (_mer_links.get(_kw) or {}).get(_mode):
                _mer_bad.append(f'{_kw}/{_mode}: リンクが無い(その頁ではメルカリの行が出ない)')
    add('mercari_link_missing', 'メルカリのリンクが欠けている・生成した形でない', _mer_bad,
        'https://jp.mercari.com/ambassador/dashboard の「リンク生成」で作り、affiliate-links.json の '
        'asp.mercari.links にそのまま貼る。URLを手で組み立てない(規約違反)',
        severity='urgent')

    # 商品枠の説明文が、その品目を出す月と食い違っていないか(2026-09-14 追加)。
    # affiliate.js は affiliate-links.json の season(旬の月の配列)を見て順位を上げるが、
    # label(利用者が読む1行)は季節の語を直に書いている。season の窓と label の語が
    # ずれていると、**その季節が終わってからも同じ文が出続ける。**
    # 2026-09-14 に本番の詳細ページで「梅雨と夏の蒸れ対策に効く送風」が
    # 最上位に出ていた。9月に梅雨は終わっている。
    # season を持たない品目は通年扱いなので対象にしない(ガイドの本文が文脈を与える)。
    _SEASON_WORD_MONTHS = {
        '梅雨': {6, 7},
        '長雨': {6, 7, 9},
        '真夏': {7, 8},
        '盛夏': {7, 8},
        '残暑': {9},
        '夏': {6, 7, 8, 9},
        '秋': {9, 10, 11},
        '真冬': {1, 2},
        '越冬': {11, 12, 1, 2, 3},
        '霜': {12, 1, 2, 3},
        '冬': {12, 1, 2, 3},
        '春': {3, 4, 5},
    }
    _label_season_bad = []
    _aff_items = [('common', it) for it in (links.get('common') or [])]
    for _grp in ('guides', 'categories'):
        for _k, _v in (links.get(_grp) or {}).items():
            _aff_items += [(f'{_grp}/{_k}', it) for it in _v]
    for _where, _it in _aff_items:
        _season = _it.get('season') or []
        _label = _it.get('label') or ''
        if not _season or not _label:
            continue
        _hit = {}
        _rest = _label
        # 長い語から当てる(「真夏」を「夏」で拾わない)
        for _w in sorted(_SEASON_WORD_MONTHS, key=len, reverse=True):
            if _w in _rest:
                _hit[_w] = _SEASON_WORD_MONTHS[_w]
                _rest = _rest.replace(_w, '')
        if not _hit:
            continue
        _covered = set().union(*_hit.values())
        _out = sorted(set(_season) - _covered)
        if _out:
            _label_season_bad.append(
                f"{_where} / {_it.get('keyword')}: label「{_label}」は "
                f"{'・'.join(sorted(_hit))} を指すが season に "
                f"{'・'.join(str(m) + '月' for m in _out)} が入っている")
    add('affiliate_label_season_mismatch',
        '商品枠の説明文が、その品目を出す月と食い違っている',
        sorted(_label_season_bad),
        'label から季節の語を外して通年で読める文にするか、'
        'season をその語が指す月に狭める。'
        '放っておくと終わった季節の文が本番に出続ける', severity='urgent')

    # 掲載申請フォームの確認が止まっていないか。
    # event-listing-review は回答シートを読むたびに new-inquiries.json の
    # lastChecked を当日にして push する。新着ゼロの日でもこの値だけは動く。
    # 逆に言うと、ここが止まっていれば「申請が来ていない」ではなく
    # 「確認する側が動いていない」。2026-08-14〜17 と 08-19 に実行が抜けたが、
    # repo には痕跡が残らず、次に動いた日まで誰も気づけなかった(2026-08-20に検査を追加)。
    # 4日目から鳴らす。1日の抜けで鳴らすと、実行時刻とCIの時差だけで誤検知する。
    # 2026-08-24にGAS連携が稼働し、lastChecked はGASが「フォーム送信を受けた日」に
    # 書き換えるフィールドになった。送信が無ければ更新されないので、
    # lastChecked の古さは異常の証拠ではなくなった(そのまま監視すると必ず誤検知する)。
    # 監視対象は event-listing-review が毎回書く reviewedOn に移す。
    # こちらは「タスクが動いて処理まで到達したか」を表す。
    inq_stale = []
    _ni = load_json('new-inquiries.json', {})
    _rv = str(_ni.get('reviewedOn') or '').strip()
    import datetime as _dtm
    if not _rv:
        inq_stale.append(
            'reviewedOn が無い。event-listing-review が一度も書き込めていない')
    elif not re.fullmatch(r'\d{4}-\d{2}-\d{2}', _rv):
        inq_stale.append(f'reviewedOn が日付として読めない: {_rv!r}')
    else:
        try:
            _gap = (_dtm.date.fromisoformat(today_jst())
                    - _dtm.date.fromisoformat(_rv)).days
        except ValueError:
            _gap = None
            inq_stale.append(f'reviewedOn が日付として読めない: {_rv!r}')
        if _gap is not None and _gap > 3:
            inq_stale.append(
                f'reviewedOn={_rv} / {_gap}日前。event-listing-review が動いていない')

    # items が積まれたまま放置されていないか。GASが書き、タスクが処理して空にする。
    # 4日以上残っているなら、届いた問い合わせが誰にも処理されていない。
    _items = _ni.get('items') or []
    if _items:
        _oldest = None
        for _it in _items:
            _ts = str(_it.get('timestamp') or '')[:10].replace('/', '-')
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}', _ts):
                _oldest = _ts if _oldest is None else min(_oldest, _ts)
        if _oldest:
            try:
                _ig = (_dtm.date.fromisoformat(today_jst())
                       - _dtm.date.fromisoformat(_oldest)).days
                if _ig > 3:
                    inq_stale.append(
                        f'未処理の問い合わせが {len(_items)}件、最古 {_oldest}（{_ig}日前）')
            except ValueError:
                pass
    add('inquiry_check_stale', '掲載申請フォームの処理が止まっている',
        inq_stale,
        'reviewedOn は event-listing-review が毎回書く（タスクが動いた証拠）。'
        'lastChecked はGASが書く（フォーム送信を受けた日）ので、古くても異常ではない。'
        'items が残り続けている場合は届いた問い合わせが未処理')

    # --- 抜けた実行日そのものを数える -------------------------------------
    # inquiry_check_stale は「今どれだけ古いか」しか見ないので、
    # 1日抜けても翌日の回が成功した瞬間に痕跡が消え、事後に検出できない。
    # 実際 08-14〜17 / 08-19 / 08-21〜23 / 08-26 の抜けは、どれも
    # 次の回が reviewedOn を上書きしたことで無かったことになっていた。
    # reviewedHistory に実行日を残し、窓の中の抜けを数える。
    # 抜けが増える向きにしか動かない指標なので、放置すれば必ず表に出る。
    # 閾値を1日に下げて stale 側で鳴らす案は採らない。実行時刻とCIの時差だけで
    # 誤検知するため(だから stale は4日目から鳴らす)。日付の集合で見れば時差は影響しない。
    inq_gap = []
    _hist = [h for h in (_ni.get('reviewedHistory') or [])
             if re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(h))]
    # 履歴が浅いうちは判定しない。無い日を抜けとみなすと導入初日に必ず誤検知する。
    # reviewedSince より前も判定しない。task-runs.json と同じ扱い。
    # 記録の仕組みが働いていなかった期間を遡って「抜け」と呼ぶと、
    # 実際には毎日走っていた日が抜けとして出続ける(2026-09-02 に是正)。
    _since = str(_ni.get('reviewedSince') or '').strip()
    if len(_hist) >= 3:
        try:
            _today = _dtm.date.fromisoformat(today_jst())
            _seen = {_dtm.date.fromisoformat(h) for h in _hist}
            _start = max(min(_seen), _today - _dtm.timedelta(days=7))
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}', _since):
                _start = max(_start, _dtm.date.fromisoformat(_since))
            # 当日は監査より後に走ることがあるので窓に入れない。
            _missing = [
                (_start + _dtm.timedelta(days=i)).isoformat()
                for i in range((_today - _dtm.timedelta(days=1) - _start).days + 1)
                if (_start + _dtm.timedelta(days=i)) not in _seen
            ]
            if _missing:
                inq_gap.append(
                    'event-listing-review が動かなかった日: '
                    + ' '.join(_missing) + f'（直近7日で{len(_missing)}日）')
        except ValueError:
            pass
    # --- 回答シートの実測行数と処理済み件数の突き合わせ ---------------------
    # event-listing-review が回答シートの実測行数を new-inquiries.json に書き、ここで照合する。
    # 不変量: シートのデータ行 == 処理済み + 未処理。
    #   行 > 期待 … GASがフォーム送信を取りこぼしている(backfillFromSheet の出番)
    #   行 < 期待 … シートの読み取りに失敗している(0行や見出しだけで返る経路がある)
    # CI から Google は見られないので、値そのものはタスクしか取れない。
    # だからこの検査は「タスクが持ち帰った数字」の整合だけを見る。
    inq_sheet = []
    _rows = _ni.get('sheetRows')
    _sco = str(_ni.get('sheetCheckedOn') or '').strip()
    # キーが無い回は判定しない。導入前のデータを0とみなすと初日に必ず誤検知する。
    if isinstance(_rows, int) and not isinstance(_rows, bool):
        _pr = load_json('inquiries-processed.json', {}).get('processed') or []
        _expect = len(_pr) + len(_items)
        if _rows > _expect:
            inq_sheet.append(
                f'回答シートのデータ行 {_rows} > 処理済み {len(_pr)} + 未処理 {len(_items)}。'
                'GASがフォーム送信を取りこぼしている。backfillFromSheet を実行する')
        elif _rows < _expect:
            inq_sheet.append(
                f'回答シートのデータ行 {_rows} < 処理済み {len(_pr)} + 未処理 {len(_items)}。'
                'シートの読み取りに失敗した値を持ち帰っている')
        # 2026-08-31 に書く側が変わった。sheetRows / sheetCheckedOn は
        # GAS の onFormSubmit が countSheetRows() の結果を書く値であり、
        # タスクは書かない(組み込みブラウザは Google にログインしておらず、
        # 回答シートを読む手段がそもそも無い)。
        # ここに元々あった「sheetCheckedOn < reviewedOn なら
        # シートを見ないまま終わっている」は、タスクが自分で数えていた頃の
        # 不変量で、今は**フォーム送信が無い日は必ず成立する**。
        # つまりタスクが正常に動くほど毎日 urgent が鳴る検査になっていた
        # (2026-09-01 に検出。検出側だけ旧設計のまま残っていた)。
        #
        # 新しい設計で意味を持つのは GAS の2つの書き込みの前後関係。
        # lastChecked(送信を受けた日)より sheetCheckedOn が古いなら、
        # 送信は受けているのに行数を書いていない = countSheetRows を持たない
        # 版の GAS が動いている。これは実際に起こりうる壊れ方で、
        # 起きると sheetRows が古い値のまま照合を素通りする。
        _lc = str(_ni.get('lastChecked') or '').strip()
        if (re.fullmatch(r'\d{4}-\d{2}-\d{2}', _lc)
                and re.fullmatch(r'\d{4}-\d{2}-\d{2}', _sco) and _sco < _lc):
            inq_sheet.append(
                f'sheetCheckedOn={_sco} が lastChecked={_lc} より古い。'
                'GASはフォーム送信を受けているのに行数を書いていない'
                '(countSheetRows を持たない版が動いている可能性)')
    add('inquiry_sheet_row_mismatch', '回答シートと処理済み件数が合わない',
        inq_sheet,
        note='回答シートのデータ行数は sheetRows / sheetCheckedOn に入る。'
             '書くのは GAS の onFormSubmit(送信時)と、event-listing-review が'
             'Google Sheets コネクタで読んだ実測(毎回)。'
             '行数が処理済み+未処理と一致するのが正常。'
             '多ければGASの取りこぼし(backfillFromSheet)、少なければ読み取りか書き込みの失敗。'
             'sheetCheckedOn が lastChecked より古い回は、送信は受けているのに'
             '行数を書いていない')

    # --- 回答シートの実測が止まっていないか ---------------------------------
    # inquiry_sheet_row_mismatch は固定値でも素通りするので、値の古さを見る。
    # 読めなかった回は日付を進めない規則なので、進んでいない=測れていない。
    inq_meas = []
    if _sco:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', _sco):
            try:
                _mage = (_dtm.date.fromisoformat(today_jst())
                         - _dtm.date.fromisoformat(_sco)).days
                if _mage > 14:
                    inq_meas.append(
                        f'回答シートを最後に実測したのが {_sco}（{_mage}日前）。'
                        'sheetRows は誰も更新していない')
            except ValueError:
                inq_meas.append(f'sheetCheckedOn={_sco} が日付として読めない')
        else:
            inq_meas.append(f'sheetCheckedOn={_sco} が日付として読めない')
    add('sheet_measurement_stale', '回答シートを誰も実測していない', inq_meas,
        note='sheetRows / sheetCheckedOn は event-listing-review が '
             'Google Sheets コネクタで回答シートを読んで書く(playbook §3.9)'
             '(GASの onFormSubmit も書くが、送信が無ければ動かない)。'
             '読めなかった回は日付を進めない。'
             '14日以上動いていないなら、シートの実態をCIに持ち込む経路が切れている')

    # --- 実機の Apps Script が repo の版に追いついているか ---------------------
    # repo の scripts/google-apps-script.js を直しても、Apps Script エディタへ
    # 貼り直すまで実機の挙動は変わらない。2026-08-31 と 09-01 の2件の修正
    # (sheetRows を書く / 氏名・メールを公開経路に通さない) がどちらも
    # 貼られておらず、pending-judgments では resolved 扱いになっていた。
    # 貼っていないと、次の送信でまた氏名とメールが公開URLを通る。
    # published_pii は通った後にしか鳴らないので、その前に鳴る検査が要る。
    gas_undeployed = []
    try:
        _gsrc = open(rp('scripts/google-apps-script.js'),
                     encoding='utf-8').read()
    except OSError:
        _gsrc = ''
    _m = re.search(r"SCRIPT_VERSION\s*:\s*'([0-9-]{8,10})'", _gsrc)
    _repo_ver = _m.group(1) if _m else ''
    _live_ver = str(_ni.get('gasVersion') or '').strip()
    if _repo_ver and _live_ver and _repo_ver != _live_ver:
        gas_undeployed.append(
            f'repo の SCRIPT_VERSION={_repo_ver} に対し実機は gasVersion={_live_ver}。'
            'Apps Script エディタへの貼り直しが済んでいない')
    elif _gsrc and not _repo_ver:
        gas_undeployed.append(
            'scripts/google-apps-script.js に SCRIPT_VERSION が無い。'
            '版数が無いと貼り直しの有無を機械で見られない')
    add('gas_script_undeployed', 'Apps Script の実機が repo の版より古い',
        gas_undeployed,
        note='repo を直しただけでは実機は変わらない。'
             'script.google.com(個人アカウント yuji.mezaki@gmail.com)の'
             '「agave-navi フォーム→GitHub連携」にコードを貼り直して保存し、'
             'gasVersion が SCRIPT_VERSION に追いつくまで鳴り続ける。'
             '貼るまでは、次のフォーム送信で氏名とメールアドレスが'
             '公開URLと公開コミット履歴を通る')

    # --- 問い合わせの処理記録が、その回の依頼と対応しているか -----------------
    # inquiries-processed.json の outcomes は「処理済みにしたが実際には何も
    # 反映していない取りこぼし」を後から見つけるために置いた記録なのに、
    # 読むコードが1本も無かった(プレイブック §4 に「読むコードは無い」と
    # 明記してあった)。読まれない記録は、誤って書かれても誰にも分からない。
    #
    # 2026-09-08 に実際に起きた。09-07 18:41:52 の回は「植ノ宴 -4- を掲載して
    # ほしい」という掲載依頼で、掲載自体は 65c589a6 で済んでいたのに、
    # outcomes には action=cancelled / detail は collect-plants-2026-09 の
    # 中止処理と書かれていた。翌日 09-08 9:18:02 の別の回と一字一句同じ文で、
    # 記録の上では「掲載依頼が処理されていない」ように見える状態が残っていた。
    # 1件の送信が複数の作業を誘発したとき、誘発された側の作業を書くと起きる。
    # outcomes には**その回が何を頼んできたか**に対する処理を書く。
    #
    # 見るのは eventName と detail の指す先が同じ回かどうか。detail に出てくる
    # slug を events.json / rejected-events.json で引き、その名称と eventName に
    # 共通の2文字が1つも無ければ食い違いとみなす。
    # 引けない slug は判定しない(過去回はアーカイブで消えることがあり、
    # 消えたことを記録の誤りとして鳴らすと直しようがない)。
    # 正しく書けば必ず0にできるので urgent。
    def _onorm(x):
        x = unicodedata.normalize('NFKC', x or '').lower()
        return re.sub(r'[^0-9a-z\u3040-\u30ff\u4e00-\u9fff]', '', x)

    def _shares_bigram(a, b):
        a, b = _onorm(a), _onorm(b)
        if not a or not b:
            return True          # 比べる材料が無い回は判定しない
        if len(a) < 2 or len(b) < 2:
            return a in b or b in a
        return any(a[i:i + 2] in b for i in range(len(a) - 1))

    _name_by_slug = {}
    for _e in events:
        if _e.get('slug'):
            _name_by_slug[_e['slug']] = _e.get('name') or ''
    for _r in rej_items:
        if _r.get('key') and _r['key'] not in _name_by_slug:
            _name_by_slug[_r['key']] = _r.get('name') or ''

    inq_mismatch = []
    for _o in (load_json('inquiries-processed.json', {}).get('outcomes') or []):
        _ev = str(_o.get('eventName') or '').strip()
        _dt = str(_o.get('detail') or '')
        if not _ev or not _dt:
            continue
        _refs = [s for s in re.findall(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)+', _dt)
                 if s in _name_by_slug]
        if not _refs:
            continue
        if any(_shares_bigram(_ev, _name_by_slug[s]) for s in _refs):
            continue
        inq_mismatch.append(
            f"{_o.get('timestamp')} の記録は eventName「{_ev}」なのに、"
            f"detail が指すのは {' / '.join(_refs)}"
            f"（{' / '.join(_name_by_slug[s] for s in _refs)}）。"
            'その回が頼んできたこととは別の作業を書いている可能性')
    add('inquiry_outcome_event_mismatch', '問い合わせの処理記録が別の回を指している',
        inq_mismatch,
        note='inquiries-processed.json の outcomes には、その回が頼んできたことに'
             '対する処理を書く。1件の送信が複数の作業を誘発したとき、誘発された側の'
             '作業を書くと、頼まれたこと自体が未処理に見える'
             '(2026-09-08 に 09-07 18:41:52 の掲載依頼で発生)。'
             'eventName と detail の指す slug の名称に共通の2文字が無いと鳴る。'
             '正しい処理内容に書き直せば消える')

    add('inquiry_review_gap', 'event-listing-review の実行が抜けた日', inq_gap,
        note='reviewedHistory は起動日の記録で、scripts/record-run.py が'
             '起動直後に書く。抜けた日は、届いていた問い合わせがその日は'
             '誰にも見られていない。ただし 2026-09-02 までの空白は'
             '「走らなかった」ではなく「走ったが記録できていなかった」で、'
             'reviewedSince より前は判定しない。'
             'ゼロが続くとは限らない（Chromeの許可待ちで落ちる回がある）ため info',
        severity='info')

    # --- スケジュールタスクそのものが動いたか -------------------------------
    # reviewedHistory で event-listing-review の抜けは拾えるようになったが、
    # 同じ穴が他の3タスクに残っていた。実行の記録が repo に一切無いため、
    # 週次の site-health-check が 2026-08-25 に成果物ゼロで終わったことは
    # 今日(08-31)に task-reports のファイル名を人が並べるまで誰も知らなかった。
    # スケジュール側の lastRunAt は最新1回しか持たないので、
    # 次の回が走った時点で抜けた週は事後に判定できなくなる。
    # 対処は reviewedHistory と同じ形。タスクが実行日を台帳に書き、
    # ここで cadence から期待日を作って差を出す。
    # event-listing-review は載せない。同じ記録を2か所に持つと必ず食い違う
    # (generate-rss.py が TAG_ROMAJI の写しを持って壊れたのと同じ型)。
    # severity は info。daily のタスクは Chrome の許可待ちなどで実際に落ちる回があり、
    # 0が正常とは言えない。urgent にすると鳴りっぱなしになって読まれなくなる。
    # 成果物から起動日が分かるタスクは、台帳が空でもそれを起動の証拠にする。
    # **台帳は自己申告で、自己申告は落ちる。**agave-navi-eyecatch は
    # 2026-09-10 以降ずっと台帳に書けていないが、毎日アイキャッチを
    # 取って push している。そのぶん task_run_never_recorded が毎日出て、
    # 5日連続で目崎に転送され、5回とも同じ「SKILL.md に2行入れて」を返した。
    # **直せない指摘を出し続けるのは、検出していないのと同じ。**
    # プレイブック §3.12 が 09-16 に「動いているかどうかは成果物の
    # コミットで見る」と結論しているので、それを機械側に入れる。
    #
    # 条件は2つ揃ったときだけ。指定パスへの**追加**があり、かつ
    # コミットの件名がそのタスクのものと読めること。片方だけだと、
    # 手で画像を足した回や無関係な画像整理を起動と誤認する。
    _TASK_FOOTPRINT = {
        'agave-navi-eyecatch': {'paths': ['images/events/'],
                                'subject': r'アイキャッチ|eyecatch'},
    }

    def _footprint_days(tid, since):
        cfg = _TASK_FOOTPRINT.get(tid)
        if not cfg:
            return set()
        try:
            # 日付は JST で取る(2026-10-19)。--date=short は UTC の日付で、朝 9時前の JST のコミット
            # (07:51 のアイキャッチ)が前日に数えられ、10-18 に1本も動いていないのに動いたことになっていた
            log = subprocess.run(
                ['git', 'log', f'--since={since}', '--format=%H\t%ad\t%s',
                 '--date=format-local:%Y-%m-%d', '--'] + cfg['paths'],
                cwd=REPO, capture_output=True, text=True,
                env=dict(os.environ, TZ='Asia/Tokyo')).stdout
        except Exception:                           # noqa: BLE001
            return set()
        days, pat = set(), re.compile(cfg['subject'])
        for line in log.strip().split('\n'):
            if not line or '\t' not in line:
                continue
            sha, day, subj = line.split('\t', 2)
            if not pat.search(subj):
                continue
            try:
                names = subprocess.run(
                    ['git', 'show', '--name-only', '--format=',
                     '--diff-filter=A', sha, '--'] + cfg['paths'],
                    cwd=REPO, capture_output=True, text=True).stdout
            except Exception:                       # noqa: BLE001
                continue
            if any(n.startswith(tuple(cfg['paths'])) for n in names.split()):
                days.add(day)
        return days

    task_gap = []
    _tr = load_json('task-runs.json', {}).get('tasks') or {}
    try:
        _tday = _dtm.date.fromisoformat(today_jst())
    except ValueError:
        _tday = None
    # 「since 以降の記録が1件も無い」タスクは task_run_never_recorded が
    # 単独で出す。同じ事実を task_run_gap にも並べると、since からの日数ぶん
    # 「動かなかった日」が積み上がり、**本物の環境障害(全タスクが同じ日に
    # 揃って抜ける形)がその中に埋もれる**。プレイブック §6 に
    # 「台帳の抜けを数える前に task_run_never_recorded を先に引く」と
    # 人手の手順として書いてあったものを機械側に移す(2026-09-15)。
    # 実測: 除外前 3件(うち agave-navi-eyecatch が 09-10〜09-14 の5日)、
    # 除外後 2件(agave-event-update と event-monitor の 09-11 のみ=全タスク同日)。
    _never_tids = set()
    _footprints, _unrecorded = {}, []
    for _tid, _cfg in ((k, v or {}) for k, v in _tr.items()):
        _s = str(_cfg.get('since') or '').strip()
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', _s):
            continue
        _h = [str(x) for x in (_cfg.get('history') or [])
              if re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(x))]
        _fp = _footprint_days(_tid, _s)
        _footprints[_tid] = _fp
        if not any(x >= _s for x in _h) and not _fp:
            _never_tids.add(_tid)
        elif not any(x >= _s for x in _h):
            # 台帳は空だが成果物からは動いている。**死んでいるのではない。**
            _unrecorded.append(
                f'{_tid}: 台帳は since={_s} 以降も空だが、成果物から '
                f'{len(_fp)}日ぶんの起動が分かる'
                f'（{min(_fp)}〜{max(_fp)}）')
    for _tid in sorted(_tr):
        if _tid in _never_tids:
            continue
        _cfg = _tr[_tid] or {}
        _cad = str(_cfg.get('cadence') or '').strip()
        if _tday is None or _cad not in ('daily', 'weekly'):
            task_gap.append(f'{_tid}: cadence が daily/weekly でない({_cad!r})')
            continue
        _since_s = str(_cfg.get('since') or '').strip()
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', _since_s):
            task_gap.append(f'{_tid}: since が YYYY-MM-DD でない({_since_s!r})')
            continue
        _seen = {h for h in (_cfg.get('history') or [])
                 if re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(h))}
        # 成果物から分かる起動日も「動いた日」に数える。台帳への記録が
        # 落ちている期間を「動かなかった日」として並べない
        _seen |= _footprints.get(_tid) or set()
        _since = _dtm.date.fromisoformat(_since_s)
        # 窓は daily=7日 / weekly=28日(4回ぶん)。当日は監査より後に走ることが
        # あるので窓に入れない。since より前は台帳が無いので判定しない。
        _win = 7 if _cad == 'daily' else 28
        _start = max(_since, _tday - _dtm.timedelta(days=_win))
        _end = _tday - _dtm.timedelta(days=1)
        if _cad == 'daily':
            _miss = []
            _d = _start
            while _d <= _end:
                if _d.isoformat() not in _seen:
                    _miss.append(_d.isoformat())
                _d += _dtm.timedelta(days=1)
            if _miss:
                task_gap.append(
                    f'{_tid}(daily) が動かなかった日: ' + ' '.join(_miss)
                    + f'（直近{_win}日で{len(_miss)}日）')
        else:
            # 週次は曜日で照合しない。GitHub と同じでタスクの起動も遅れるし、
            # 実際 08-17 起動の回のレポートは 08-18 付で残っている。
            # 曜日一致にすると1日ずれただけで鳴り、鳴りっぱなしになる。
            # 見たいのは「1週まるごと抜けたか」なので、
            # 昨日から7日ずつ遡った窓のそれぞれに実行が1回あるかで見る。
            _miss = []
            for _k in range(_win // 7):
                _wend = _end - _dtm.timedelta(days=7 * _k)
                _wstart = _wend - _dtm.timedelta(days=6)
                if _wstart < _since:
                    break
                if not any(_wstart <= _dtm.date.fromisoformat(h) <= _wend
                           for h in _seen):
                    _miss.append(f'{_wstart.isoformat()}〜{_wend.isoformat()}')
            if _miss:
                task_gap.append(
                    f'{_tid}(weekly) の実行が無かった週: ' + ' '.join(_miss)
                    + f'（直近{_win // 7}週で{len(_miss)}週）')
    # 台帳に登録したのに、そのタスクが一度も自分で書いていない場合(2026-09-12)。
    # task_run_gap は「動かなかった日」として出すが、原因が違う。
    # 実際 agave-navi-eyecatch は since=2026-09-10 で登録され、
    # スケジューラの lastRunAt は毎日更新されているのに history は
    # 2026-09-09(登録前の手入力)止まりで、**タスク側が record-run.py を
    # 呼んでいない**。この形は since からの日数ぶん毎日 task_run_gap に
    # 出続けるので、「環境が落ちた日」と混ざって読めなくなる。
    # 直す先はスケジュールタスクの SKILL.md であって repo ではない。
    # 判定は上の _never_tids で済ませてある。ここは文面を作るだけ。
    # 同じ判定を2か所に持つと必ず食い違うので、条件はここに書かない。
    task_never = []
    for _tid in sorted(_never_tids):
        _cfg = _tr[_tid] or {}
        _since_s = str(_cfg.get('since') or '').strip()
        _hist = [str(h) for h in (_cfg.get('history') or [])
                 if re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(h))]
        task_never.append(
            f'{_tid}: since={_since_s} 以降の記録が1件も無い'
            f'（台帳の最終記録 {max(_hist) if _hist else "なし"}）')
    add('task_run_never_recorded', '台帳に登録したが一度も自分で書いていないタスク',
        task_never,
        note='そのタスクのプロンプトに「起動直後に '
             'python3 scripts/record-run.py <taskId> を実行して push する」と'
             '「レポートを task-reports/<taskId>_<日付>.md に保存する」を入れる'
             '(プレイブック §1 の 5)。**docs/task-prompts.md を直して push し、'
             'PC 4750GE につながった会話から update_trigger で当てる**'
             '(docs/playbook/chat-session.md)。定期実行はプロンプトを書き換えない。'
             '**動いている処理には触らない。**この検査が言っているのは'
             '「記録していない」だけで、「動いていない」ではない。'
             '2026-09-15〜16 に agave-navi-eyecatch をそう誤診して2日使った。'
             '実際は毎日走って画像を取って push までしていて、'
             '記録の2手順だけが抜けていた。'
             '**動いているかどうかは成果物のコミットで見る**'
             '(例: git log --since=... -- images/events/)。'
             '**空の結果を「無い」と読まないこと。**そのとき使ったコマンドが'
             '壊れていただけ、ということがある(実際そうだった)。'
             '既知の真なケースで問い合わせ自体を検証してから結論にする',
        severity='info')

    add('task_run_unrecorded_but_working',
        '台帳に書いていないが成果物から動いているタスク',
        sorted(_unrecorded),
        note='**死んでいない。記録だけが落ちている。**'
             'この形を task_run_never_recorded として出していたので、'
             '2026-09-10〜18 に同じ指摘が9日出続け、そのうち5回が'
             '目崎に転送され、5回とも「SKILL.md に2行入れて」と返した。'
             '直せない指摘を出し続けるのは検出していないのと同じ。'
             '記録を入れたいなら、record-run.py とレポート保存の2行を'
             'docs/task-prompts.md に足して push し、PC 4750GE につながった会話から'
             'update_trigger で当てる(docs/playbook/chat-session.md)。定期実行からは直せない。'
             '入れなくても稼働は成果物で追える',
        severity='info')

    # PC の定期タスクが前日1本も動いていない(2026-10-18)。
    # 10-16 夜に Cowork の「Delete Cowork VM Sessions and Restart」を押したあと、10-17・10-18 の朝の
    # 4本が揃って起動しなかった(/sessions に起動の跡も無い。スケジュール済みタスクごと消えたとみられ、
    # GitHub にも同じ報告がある)。1本ずつの抜けは task_run_gap(info)に出るが、全滅は環境側の停止で
    # PC で人が直すしかない。CI の保険(daily / health の schedule)で巡回とメールは続くので、
    # 日次メールに出さないと気づかない。だから urgent
    _pc_all = []
    if _tday is not None:
        _y = (_tday - _dtm.timedelta(days=1)).isoformat()
        _daily = [t for t in sorted(_tr) if t not in _never_tids
                  and str((_tr[t] or {}).get('cadence') or '').strip() == 'daily'
                  and str((_tr[t] or {}).get('since') or '') <= _y]
        _ran = [t for t in _daily
                if _y in ({str(h) for h in ((_tr[t] or {}).get('history') or [])}
                          | (_footprints.get(t) or set()))]
        _ni_hist = {str(h) for h in (load_json('new-inquiries.json', {}).get('reviewedHistory') or [])}
        # 当日に1本でも動いていれば、もう戻っているので出さない(直す作業が残っていない)
        _t = _tday.isoformat()
        _back = _t in _ni_hist or any(
            _t in ({str(h) for h in ((_tr[t] or {}).get('history') or [])} | (_footprints.get(t) or set()))
            for t in _daily)
        if _daily and not _ran and _y not in _ni_hist and not _back:
            _last = max([str(h) for t in _daily for h in ((_tr[t] or {}).get('history') or [])
                         if re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(h))] or ['なし'])
            _pc_all.append(f'{_y} に PC の定期タスクが1本も動いていない'
                           f'({"・".join(_daily)}・event-listing-review。最後の記録 {_last})')
    add('pc_tasks_all_stopped', 'PC の定期タスクが前日1本も動いていない', _pc_all,
        note='スケジューラが止まったか消えた(またはPCが前日ずっと止まっていた)。list_triggers で「agave-navi 朝」(2026-12-07 に5本をまとめた1本)が有効のまま残っているか、last_run が前日に動いたかを見る。消えていれば会話から create_trigger で作り直す(時刻は docs/architecture-2026-07.md §2)。巡回とメールは CI の保険で続くが、掲載・修正・アイキャッチ・問い合わせの処理は止まっている',
        severity='urgent')

    add('task_run_gap', 'スケジュールタスクの実行が抜けた日', task_gap,
        note='task-runs.json はタスクが毎回自分の実行日を書く台帳。'
             'スケジュール側の lastRunAt は最新1回しか持たないので、'
             '抜けた日は次の回が走った時点で検出できなくなる。'
             '成果物が無いまま終わった回もここに出ないので、'
             'この台帳が repo 側に残る唯一の生存記録になる。'
             '週次は曜日ではなく「7日の窓に1回あるか」で見る(起動の遅れで1日ずれるため)。'
             'event-listing-review は new-inquiries.json の reviewedHistory 側で見る。'
             '**複数のタスクが同じ日に抜けていたら、それはタスクごとの失敗ではなく'
             '環境側(スケジューラが起動しなかった)を疑う。**'
             '2026-09-03 と 09-04 は daily 2本と event-listing-review の3本が'
             '揃って抜けており、CI(daily.yml / health.yml)だけが走っていた。'
             'その場合ここには同じ日付が3行に分かれて出るので、'
             '3つの別々の問題に見える。'
             '**since 以降の記録が1件も無いタスクはここには出さない。**'
             'それは task_run_never_recorded が単独で出す別の問題(タスク側が'
             'record-run.py を呼んでいない)で、ここに並べると since からの'
             '日数ぶん積み上がって本物の抜けが埋もれる(2026-09-15 に分離)',
        severity='info')

    # --- 手でやる巡回が止まっていないか -------------------------------------
    # 手でやる巡回(いまは自動巡回が読めなかった日の代わりだけ)は、回ったかどうかが repo のどこにも残らない。
    # NextMeet の目視照合(nextmeet-monthly-check)は 2026-11-06 に coverage-sweep の場所の裏付けへ置き換えた。
    # (NextMeet は 2026-09-10、まとめブログは 2026-10-25、主催公式の一覧は 10-29、PUKUBOOK は 11-05 に自動へ移した)
    # 2026-09-06、coverage-gaps.json は 0件(LEAFLA 由来の自動巡回)だったのに、
    # NextMeet の月別ページを手で開いたら未掲載が15件出た。
    # 「アグリゲータ3社は互いに取りこぼす」はプレイブック §3 に前から
    # 書いてあるが、機械化されていたのは LEAFLA だけで、残り2社を回ったかは
    # 誰も見ていなかった。reviewedHistory / task-runs.json と同じ型の穴で、
    # **記録が無い手順は、やらなくても誰も気づかない。**
    # 判定は「最後に回った日からの経過日数」だけ。0が正常な検査なので urgent。
    sweep_stale = []
    _ms = load_json('manual-sweeps.json', {}).get('sweeps') or {}
    try:
        _mday = _dtm.date.fromisoformat(today_jst())
    except ValueError:
        _mday = None
    # 自動巡回が読めた情報源の台帳は見ない(2026-10-25)。台帳はその情報源を自動で読めない日の
    # 代わりで、coverageSources の manualSweepId がその対応。まとめブログを coverage-sweep.py に
    # 入れたあとも台帳が残り、手で回さなくなった日から鳴り続けるのを防ぐ(NextMeet の時は台帳ごと外した)
    _auto_ok = {(_spec or {}).get('manualSweepId') for _src, _spec in _cs.items()
                if (_swept_src.get(_src) or {}).get('ok')}
    for _sid in sorted(_ms):
        if _sid in _auto_ok:
            continue
        _sc = _ms[_sid] or {}
        _last = str(_sc.get('lastSweptOn') or '').strip()
        _stale = _sc.get('staleDays')
        if not isinstance(_stale, int) or _stale <= 0:
            sweep_stale.append(f'{_sid}: staleDays が正の整数でない({_stale!r})')
            continue
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', _last):
            sweep_stale.append(f'{_sid}: lastSweptOn が YYYY-MM-DD でない({_last!r})')
            continue
        if _mday is None:
            continue
        _age = (_mday - _dtm.date.fromisoformat(_last)).days
        if _age < 0:
            sweep_stale.append(f'{_sid}: lastSweptOn={_last} が未来日')
        elif _age > _stale:
            sweep_stale.append(
                f'{_sid}({_sc.get("label") or ""}): 最後に回ったのは {_last}'
                f'（{_age}日前 / 上限{_stale}日）')
    add('manual_sweep_stale', '手でやる巡回が止まっている', sweep_stale,
        note='その巡回をやる(プレイブック §3.1)。manual-sweeps.json は agave-event-update が毎回書く台帳。'
             '自動巡回が読めなかった日の代わり(listing-policy.json coverageSources の manualSweepId)を'
             '残せるのはこのファイルだけ。'
             'coverage-gaps.json が0件でも、ここに残る情報源は見ていない。'
             '回った日に lastSweptOn / lastScope / history を更新する。'
             '回れなかった回は進めない。進めると回った回と区別が付かなくなる')

    # --- 手で足したウォッチ対象が、生成物から落ちていないか ----------------
    # watch-sources.json は events.json からの導出なので、**一度も掲載した
    # ことがない主催は何度イベントを開いてもウォッチに入らない。**
    # 2026-09-17、アガベ専門店モンスターズハウスの4日間イベントを、
    # 終わってから coverage-gaps.json の truncatedUnresolved で知った。
    # 入口として watch-seeds.json を作り、generate-watchlist.py が
    # igAccounts へ source="seed" で混ぜる。
    # **データに書いた値は、読む側を同じコミットで足す**(blockedUrlDomains /
    # _reasonTypes と同じ型)。ここが読む側。
    # seed を書いても生成側が拾っていなければ、書いた本人以外には
    # 何も起きない。0が正常なので urgent。
    seed_dropped = []
    _seeds = load_json('watch-seeds.json', {}).get('igAccounts') or []
    _ws = load_json('watch-sources.json', {})
    _ws_handles = {str((a or {}).get('handle') or '').lower()
                   for a in (_ws.get('igAccounts') or [])}
    for _sd in _seeds:
        _h = str((_sd or {}).get('handle') or '').strip().lstrip('@').lower()
        if not _h:
            seed_dropped.append('handle が空の項目がある')
            continue
        if not re.fullmatch(r'[a-z0-9_.]+', _h):
            seed_dropped.append(f'{_h}: handle に使えない文字が入っている')
            continue
        if _ws_handles and _h not in _ws_handles:
            seed_dropped.append(
                f'{_h}({(_sd or {}).get("label") or ""}): '
                'watch-seeds.json に在るのに watch-sources.json の igAccounts に出ていない')
    add('watch_seed_dropped', '手で足したウォッチ対象が生成物に出ていない', seed_dropped,
        note='watch-seeds.json は掲載実績の無い主催をウォッチに乗せる唯一の経路。'
             'generate-watchlist.py の load_seeds() が読む。'
             'ここに出たら、生成を回していないか handle の書式が違う。'
             '掲載実績ができたら導出側が同じ handle を持つので seed は消してよい')

    # --- フィードの pubDate がビルドのたびに動いていないか ------------------
    # 2026-08-30 に sitemap の lastmod で塞いだのと同じ型。
    # generate-rss.py は addedDate が無い回に datetime.now() を入れており、
    # 毎日の再生成でその回の pubDate が「今」に更新されていた。
    # 購読側は pubDate で並べ替えと新着判定をするので、
    # 中身が変わっていない回が毎日いちばん上に新着として出ることになる。
    # 判定は時計に依存させない。同じフィードの lastBuildDate と一致する
    # pubDate は、ビルドの瞬間を発行日として名乗っているということ。
    # 実データの日付は 00:00:00 で入るので、正常な回は秒まで一致しない。
    feed_pub = []
    for _fp in sorted(glob.glob(rp('feeds', '*.xml')) + [rp('rss.xml')]):
        try:
            with open(_fp, encoding='utf-8') as f:
                _fs = f.read()
        except OSError:
            continue
        _lb = re.search(r'<lastBuildDate>(.*?)</lastBuildDate>', _fs)
        if not _lb:
            continue
        _n = sum(1 for _p in re.findall(r'<pubDate>(.*?)</pubDate>', _fs)
                 if _p == _lb.group(1))
        if _n:
            feed_pub.append(
                f'{os.path.relpath(_fp, REPO)}: {_n}件の pubDate が '
                'lastBuildDate と同時刻(ビルド時刻を発行日にしている)')
    add('feed_pubdate_unstable', 'フィードのpubDateがビルド時刻になっている',
        feed_pub,
        note='pubDate は addedDate / updatedAt / enrichedAt から作る。'
             'どれも無い回は pubDate ごと出さない(RSS 2.0 で任意)。'
             'now() を入れると再生成のたびに新着として再浮上する')

    # --- sitelib の規則を他スクリプトが写し取っていないか -------------------
    # 検出側と書き込み側に同じ規則を二重に書くと、片方だけ更新されて必ず食い違う。
    # 2026-08-20、generate-rss.py が TAG_ROMAJI と safe_slug を自前で持っており、
    # sitelib に後から足した6タグを知らないまま feeds/tag-tag-<md5>.xml を吐いていた。
    # タグ頁は /tag/aroid/ を名乗っていたので、フィードのURLと一致していなかった。
    # **値だけの定数も対象にする(2026-09-10)。**以前は「挙動を持たない」として
    # DOMAIN / JST を外していたが、generate-ical.py の DOMAIN は
    # 'agave-navi.com'(スキーム無し)で、sitelib の 'https://agave-navi.com' と
    # 値が違っていた。同じ名前で違う値のほうが、関数の重複より気づきにくい。
    # 残すのは置き場所の定数だけ。各スクリプトが自分の位置から解決するもので、
    # 共有できない。
    _SITELIB_TRIVIAL = {'REPO', 'REPO_ROOT', 'ROOT', 'SCRIPT_DIR'}
    _sitelib_src = ''
    try:
        with open(rp('scripts', 'sitelib.py'), encoding='utf-8') as f:
            _sitelib_src = f.read()
    except OSError:
        pass
    _sitelib_names = set()
    for m in re.finditer(r'^(?:def\s+(\w+)|([A-Z][A-Z0-9_]{2,})\s*=)', _sitelib_src, re.M):
        _sitelib_names.add(m.group(1) or m.group(2))
    _sitelib_names -= _SITELIB_TRIVIAL
    # 直下の build-detail-pages.py も対象。scripts/ だけ見ていたので、
    # 詳細ページの生成器はこの検査の外に居た(2026-09-10 に追加)。
    _py_files = sorted(glob.glob(rp('scripts', '*.py'))) + sorted(glob.glob(rp('*.py')))
    _defs = {}          # ファイル -> {名前: 右辺}
    for path in _py_files:
        fn = os.path.basename(path)
        if fn == 'sitelib.py':
            continue
        try:
            with open(path, encoding='utf-8') as f:
                src = f.read()
        except OSError:
            continue
        d = {}
        for m in re.finditer(
                r'^(?:def\s+(\w+)|([A-Z][A-Z0-9_]{2,})\s*=\s*([^\n]*))', src, re.M):
            d[m.group(1) or m.group(2)] = (m.group(3) or '').strip()
        _defs[fn] = d

    dupe_rule = []
    for fn, d in _defs.items():
        for name, rhs in d.items():
            if name not in _sitelib_names:
                continue
            # `X = sitelib.X` / `X = sitelib.f()` は写しではなく参照。
            # 名前を揃えているだけなので、直す先は1つのまま
            if re.match(r'sitelib\.\w+\s*(\(|$)', rhs):
                continue
            dupe_rule.append(f'{fn}: sitelib.{name} を自前で定義している')
    add('sitelib_rule_duplicated', 'sitelib の規則を他スクリプトが二重に定義',
        sorted(set(dupe_rule)),
        'sitelib から import する。写しを置くと、規則を足した日にどちらか片方だけが更新される')

    # --- sitelib を介さないスクリプト間の重複 --------------------------------
    # 上の検査は「sitelib に在るものを写したか」しか見ない。
    # **sitelib に無い規則が2つのスクリプトに割れている場合は素通りする。**
    # 2026-09-10 時点で is_quality_image_url / is_aggregator_url /
    # AGGREGATOR_DOMAINS がまさにそれで、片方だけ直して 09-08 に
    # http:// の画像を1件通していた。sitelib へ寄せて解消したが、
    # **解消しただけでは同じことがまた起きる**のでここで数える。
    #
    # 除外するのは「たまたま名前が同じだけ」のもの。役割が違うので
    # 揃える意味が無い。新しい名前は自動的に出る。
    _DUP_OK = {
        'main', 'self_test',                 # 実行の枠組み
        'check', 'esc', 'norm', 'fetch',     # 汎用ヘルパ。中身も用途も別
        'fetch_page', 'load_json', 'generate_report',
        'HEADERS',        # 取得時の名乗り。スクリプトごとに変えている(UAで弾く先がある)
        'SKIP_DOMAINS',   # 「辿らない先」。check-cancelled と enrich で対象が違う
        'KEEP',           # 履歴の保持件数。台帳と更新履歴で別の数
        'IG_HANDLE', 'OG_IMAGE', 'OG_IMAGE_ALT', 'NOT_HANDLE', 'TIMEOUT', 'UA',
        # 出力する列。detect-added-events は通知に出す6項目、generate-csv は
        # 配布CSVの全列。**中身も用途も別で、揃えると片方が壊れる**(2026-09-12)
        'FIELDS',
        # 引数も返り値も別。_load は既定値付きの読み込みと生文字列も返す読み込み、
        # diff は差分報告と更新履歴、render はメール本文と頁の HTML
        '_load', 'diff', 'render',
    }
    # 置き場所の定数は数えない。同じファイルを各スクリプトが自分の位置から
    # 解決しているだけで、規則ではない。名前ではなく**右辺の形**で判定する。
    # 名前で除外リストを作ると、増えるたびに手で足すことになる。
    _PATH_RHS = re.compile(r'os\.path\.|Path\(|rp\(|__file__'
                           r'|^[\'"](?:/|\./)')   # '/tmp/xxx-report.md' の類
    _by_name = defaultdict(set)
    for fn, d in _defs.items():
        for name, rhs in d.items():
            if name in _sitelib_names or name in _SITELIB_TRIVIAL or name in _DUP_OK:
                continue
            if rhs and _PATH_RHS.search(rhs):
                continue
            if rhs and re.match(r'sitelib\.\w+\s*(\(|$)', rhs):
                continue      # sitelib の参照。写しではない
            _by_name[name].add(fn)
    dupe_cross = [f'{k}: {", ".join(sorted(v))}'
                  for k, v in _by_name.items() if len(v) >= 2]
    # --- 同じセレクタの同じプロパティが、同じ文脈で二度書かれている -----------
    # 2026-09-08、`.detail-hero-img` が3か所にあり、直したのは詳細度の低い
    # 基底規則のほうで、実際に効いていたのは別の2つだった。**「直した」と
    # 報告したのに直っていない**という形でしか現れないので、数えておく。
    #
    # 2026-09-10 に「セレクタが2回」から「**同じプロパティが2回**」に変えた。
    # 前の形は11件出したが、実害があったのは1件(.footer-nav-tertiary)だけで、
    # 残り7件は「基底の group + そのセレクタ固有の別プロパティ」という
    # 普通の書き方だった。**消えない検出は読まれなくなる**ので、
    # 後から書いた値が前の値を実際に殺している場合だけ鳴らす。
    # 素の規則と @media の上書きは意図した重ね方なので数えない(従来どおり)。
    #
    # 意図した重ね方(基底の見た目 → 状態で塗り替え)は _CSS_LAYER_OK に置く。
    # ここに足すのは「後の規則が前を殺すのが正しい」と確認したものだけ。
    _CSS_LAYER_OK = {
        # 白いチップの基底 → 現在地だけ黒く塗る。.pref-crumb/.pref-crumb.active
        # と同じ関係だが、現在地は状態クラスを持たないので同じ名前になる
        '.breadcrumb .crumb-current',
        # 3つのボタンの基底 → 主行動の「行きたい」だけ黒く塗る
        '.eh-actions .detail-fav-btn',
        # ボタンの基底 → 共有系は主動線でないので小さく灰色にする(2026-07-30)
        '.eh-actions .share-btn',
    }
    _css_dup = []
    try:
        sys.path.insert(0, rp('scripts'))
        import csslib as _csslib
        with open(rp('style.src.css'), encoding='utf-8') as f:
            _css_src = f.read()
        _css_seen = defaultdict(list)
        _prop_re = re.compile(r'([-\w]+)\s*:')

        def _css_props(body):
            return set(_prop_re.findall(re.sub(r'/\*.*?\*/', '', body, flags=re.S)))

        def _css_scan(block, ctx):
            for kind, _a, _b, sel, bo, bc in _csslib.items(block):
                if kind == 'at':
                    _css_scan(block[bo + 1:bc - 1],
                              ctx + '|' + sel.split('{')[0].strip()[:40])
                else:
                    props = _css_props(block[bo + 1:bc - 1])
                    for one in [x.strip() for x in sel.split(',') if x.strip()]:
                        _css_seen[(ctx, one)].append(props)

        _css_scan(_css_src, '')
        for (ctx, one), plist in sorted(_css_seen.items()):
            if len(plist) < 2 or one in _CSS_LAYER_OK:
                continue
            clash = set()
            for _i in range(len(plist)):
                for _j in range(_i + 1, len(plist)):
                    clash |= plist[_i] & plist[_j]
            if clash:
                _css_dup.append(f'{one}: {", ".join(sorted(clash))} が{len(plist)}回'
                                + (f'（{ctx.strip("|")} の中）' if ctx else ''))
    except Exception as e:                          # noqa: BLE001
        _css_dup.append(f'走査できなかった: {type(e).__name__} {e}')
    add('css_selector_duplicated', '同じセレクタの同じプロパティを二度書いている',
        sorted(_css_dup),
        '1つにまとめる。分かれていると、詳細度の低いほうを直して'
        '「直した」と誤って報告する。まとめるときは表示を実際に見て確かめる',
        severity='info')

    add('cross_script_duplicate', '同じ名前が2つ以上のスクリプトにある',
        sorted(dupe_cross),
        'sitelib へ寄せるか、役割が違うなら名前を分ける。'
        '規則が2か所にあると、足した日にどちらか片方だけが更新される。'
        '揃える意味の無い汎用名は audit.py の _DUP_OK に理由付きで足す',
        severity='info')

    # --- ランディングURLの衝突・退化 ----------------------------------------
    # 別のキーが同じURLに書かれると、後から書いたほうが前のページを黙って上書きする。
    # cleanup_orphans は「生成されなかったファイル」を消すだけなので、
    # 上書きされたページは生成済み扱いになり、消えたことに誰も気づけない。
    # 2026-08-20 時点で venue に 1 / 1f / 2 / 2f / i / taut の6組の衝突があった
    # (どれも片側が1件だったので、まだページにはなっていなかった)。
    slug_owner = defaultdict(set)
    for e in events:
        for t in (e.get('tags') or []):
            slug_owner[('tag', tag_slug(t))].add(t)
        if e.get('region'):
            slug_owner[('region', region_slug(e['region']))].add(e['region'])
        if e.get('prefecture'):
            slug_owner[('pref', pref_slug(e['prefecture']))].add(e['prefecture'])
        loc = (e.get('location') or '').strip()
        if loc and not is_vague_venue(loc):
            slug_owner[('venue', venue_slug(loc))].add(venue_key(loc))
    collide = [f'/{kind}/{sl}/ に {len(names)}つの名前: ' + ' / '.join(sorted(names))
               for (kind, sl), names in slug_owner.items() if len(names) > 1]
    add('landing_slug_collision', '複数の名前が同じランディングURLに書かれる',
        sorted(collide),
        'sitelib.safe_slug が非ASCII名から作る残渣は元の名前を代表しない。'
        '衝突する側を *_ROMAJI に足すか、キーの正規化を見直す')

    # --- 配布フィードとタグ・地域の対応 --------------------------------------
    # generate-rss.py はタグ・地域ごとに feeds/*.xml を吐く。
    # 対象が消えたフィードを消す掃除が無かったため、2026-06-11の「多肉」タグと
    # 2026-07-31の沖縄地方のフィードが、その日の中身のまま公開され続けていた。
    want_feeds = {f'tag-{tag_slug(t)}.xml' for e in events for t in (e.get('tags') or [])}
    want_feeds |= {f'region-{region_slug(e["region"])}.xml'
                   for e in events if e.get('region')}
    have_feeds = {fn for fn in os.listdir(rp('feeds'))
                  if fn.endswith('.xml') and fn.startswith(('tag-', 'region-'))} \
        if os.path.isdir(rp('feeds')) else set()
    feed_drift = ([f'孤児: feeds/{fn}(対応するタグ・地域が無い)' for fn in sorted(have_feeds - want_feeds)]
                  + [f'欠落: feeds/{fn}(タグ・地域はあるがフィードが無い)' for fn in sorted(want_feeds - have_feeds)])
    add('feed_slug_drift', '配布フィードが現行のタグ・地域と一対一でない', feed_drift,
        'generate-rss.py が生成しなかった region-*/tag-*.xml を消す。'
        'スラッグは sitelib の tag_slug / region_slug が単一情報源')

    # --- サイト内リンクの参照先 ----------------------------------------------
    # sitemap_dead_entries は sitemap に載っているURLしか見ない。
    # ヘッダ・フッタ・ガイド・ランディングから貼っているリンクは対象外だった。
    _LINK = re.compile(r'(?:href|src)="([^"]+)"')
    # 同じ走査で、頁どうしのリンク(<a> だけ)も数える(2026-11-18)。下の hub_unlinked と param_url_link
    _ALINK = re.compile(r'<a\s[^>]*?href="([^"]+)"')
    _PARAM = re.compile(r'^(?:https://agave-navi\.com)?/?(?:index\.html)?\?(?:[^"]*&(?:amp;)?)?(region|pref|when|tag)=')
    dead_links = defaultdict(set)
    a_inbound = defaultdict(set)     # 頁(repo からの相対) → それへ <a> を張っている頁
    param_links = defaultdict(set)   # 絞り込みの引数 → それへ <a> を張っている頁
    for path in glob.glob(rp('**', '*.html'), recursive=True):
        rel_html = os.path.relpath(path, REPO)
        if rel_html.startswith('templates' + os.sep):
            continue  # 置換前のプレースホルダが入っている
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                body = f.read()
        except OSError:
            continue
        for href in set(_ALINK.findall(body)):
            m_p = _PARAM.match(href)
            if m_p:
                param_links[m_p.group(1)].add(rel_html)
                continue
            h = (href[len('https://agave-navi.com'):] or '/') if href.startswith('https://agave-navi.com') else href
            if h.startswith(('http', '//', 'mailto:', 'tel:', 'javascript:', '#', '?')):
                continue
            t_ = h.split('#')[0].split('?')[0]
            if not t_:
                continue
            tgt = (os.path.join(REPO, t_.lstrip('/')) if t_.startswith('/')
                   else os.path.normpath(os.path.join(os.path.dirname(path), t_)))
            if t_.endswith('/'):
                tgt = os.path.join(tgt, 'index.html')
            tgt = os.path.relpath(os.path.normpath(tgt), REPO)
            if tgt != rel_html:
                a_inbound[tgt].add(rel_html)
        for href in set(_LINK.findall(body)):
            if href.startswith(('http', '//', 'mailto:', 'tel:', 'javascript:', 'data:', '#')):
                continue
            if '${' in href or '{{' in href:
                continue  # JSのテンプレートリテラル
            target = href.split('#')[0].split('?')[0]
            if not target:
                continue
            base = (os.path.join(REPO, target.lstrip('/')) if target.startswith('/')
                    else os.path.normpath(os.path.join(os.path.dirname(path), target)))
            if target.endswith('/'):
                base = os.path.join(base, 'index.html')
            if not os.path.exists(base):
                dead_links[target].add(rel_html)
    add('dead_internal_link', 'サイト内リンクの参照先が存在しない',
        sorted(f'{k} ← {len(v)}頁 (例 {sorted(v)[0]})' for k, v in dead_links.items()),
        '生成物の消し忘れか、リンク側がスラッグの変更に追随していない')

    # --- 一覧の頁へのサイト内リンク(2026-11-18) ------------------------------
    # 地域・県・会場・主催・今週末・今月の頁は、検索で拾わせるために作っている。
    # ところが回の頁のパンくずとトップのチップはトップの絞り込み(/?region=)を指し、
    # 会場の頁へは会場別の索引からしかリンクが無かった。絞り込みのURLは canonical が
    # トップなので、そこへのリンクはこれらの頁に何も渡さない。
    # インデックスさせる頁に、トップか回の頁から1本もリンクが無ければ鳴らす
    _hub_bad = []
    for _pat in ('region/*/index.html', 'pref/*/index.html', 'venue/*/index.html',
                 'organizer/*/index.html', 'season/*/index.html',
                 'this-weekend/index.html', 'this-month/index.html'):
        for _f in sorted(glob.glob(rp(*_pat.split('/')))):
            _rel = os.path.relpath(_f, REPO)
            try:
                with open(_f, encoding='utf-8', errors='replace') as f:
                    _head = f.read(6000)
            except OSError:
                continue
            if 'noindex' in _head:
                continue
            _canon = re.search(r'<link rel="canonical" href="https://agave-navi\.com(/[^"]*)"', _head)
            if _canon and _canon.group(1) != '/' + _rel[:-len('index.html')]:
                continue  # 正規URLを別の頁に寄せた頁(1県だけの地域)
            _src = a_inbound.get(_rel, set())
            if not any(s == 'index.html' or s.startswith('events' + os.sep) for s in _src):
                _hub_bad.append(f'/{_rel[:-len("index.html")]}(リンク元 {len(_src)}頁。トップ・回の頁からは無し)')
    add('hub_unlinked', 'インデックスさせる一覧の頁に、トップと回の頁からリンクが無い', _hub_bad,
        '回の頁(build-detail-pages.py)かトップ(sitelib の絞り込みのチップ)から、その頁への <a> を張る。'
        '絞り込みのURL(/?region= など)へ張っても評価は渡らない')
    # --- 掲載の取り下げを求めた主催(2026-11-30) ----------------------------------
    # listing-policy.organizerOptOut の主催の回は載せない。新しい回は sanity-check-new-events が
    # 止めるが、タスクが events.json を直に書く経路もあるので、載ってしまった回をここで出す
    _optout_bad = [f"{e.get('slug')}: {e.get('name')}" for e in events if sitelib.is_optout_event(e)]
    add('optout_organizer_listed', '掲載の取り下げを求めた主催の回が載っている', _optout_bad,
        'events.json から消し、images/events の画像も消す(listing-policy.organizerOptOut)')

    add('param_url_link', 'サイト内リンクがトップの絞り込みのURLを指している',
        sorted(f'{k}= ← {len(v)}頁 (例 {sorted(v)[0]})' for k, v in param_links.items()),
        'canonical がトップなので、リンクの評価が地域・県・今週末の頁に渡らない。'
        '/region/ /pref/ /this-weekend/ などの頁へ張る')

    # --- 出典ドメインの禁止規則 -----------------------------------------------
    # listing-policy.json の blockedUrlDomains は「url / sourceUrl に使ってはならない
    # ドメイン」を定めているが、2026-08-24 時点でこの規則を読むコードが1本も無かった
    # (grep で blockedUrlDomains の参照は listing-policy.json 自身だけ)。
    # つまり守っているのは人の記憶だけで、crawl / enrich が拾ったアグリゲータのURLが
    # 出典として入っても誰も気づかない。アグリゲータは中止・休会・延期を反映しないため、
    # 出典にすると「裏取り済み」の見た目で誤情報が残る(2026-08-12 ISIJ東京例会 休会の例)。
    # 参照(探索の入口として読む)は禁止ではない。url / sourceUrl に入ることだけを見る。
    _policy = load_json('listing-policy.json', {})
    _blocked = [d.lower() for d in
                ((_policy.get('blockedUrlDomains') or {}).get('domains') or [])]
    blocked_src = []
    for e in events:
        for k in ('url', 'sourceUrl'):
            u = (e.get(k) or '').strip()
            m = re.match(r'https?://([^/]+)', u, re.I)
            if not m:
                continue
            host = m.group(1).lower().split(':')[0]
            if host.startswith('www.'):
                host = host[4:]
            for b in _blocked:
                if host == b or host.endswith('.' + b):
                    blocked_src.append(f"{e.get('slug')}: {k} = {b}")
    add('blocked_source_domain', '出典が掲載基準で禁止されたドメイン(アグリゲータ)',
        sorted(set(blocked_src)),
        '主催者の一次情報に差し替える。見つからないなら出典ごと外して薄頁に落とす。'
        'ドメインの一覧は listing-policy.json の blockedUrlDomains が単一情報源')

    # --- sourceUrl が url の上位階層を指している ------------------------------
    # `check_date_updates.py` は **sourceUrl を毎日読んで date を書き換える。**
    # そこが施設・主催者のトップや一覧だと、同じ頁に載っている別の回の日付を
    # 拾って上書きする。2026-09-13 に `botanical-life-kasama-2026-11` が
    # 11/07 → 10/10(同じ笠間工芸の丘の別催事) に書き換わる直前だった。
    # `listing-policy.json` の primarySource.insufficient は
    # 「施設のトップページしか出典にできない」を**掲載の根拠として**禁じているが、
    # **機械が毎日読みに行く先としての害は書いていない。**
    # トップ・一覧は中身が入れ替わるので、弱いだけでなく能動的に危ない。
    #
    # 告知頁のURLが url にあるなら sourceUrl もそちらに合わせる、が
    # 09-13 に決めた対処。**その日は直しただけで検査を足していない**ので、
    # 同じ形が他に3件残っていた(okibota 2件 / fumakilla 1件)。
    # 同一ホストで url のほうが深い場合だけを見る。ホストが違う組は
    # 「主催者の告知 + 会場の案内」という正当な並びなので数えない。
    shallow_src = []
    for e in events:
        u = (e.get('url') or '').strip()
        s = (e.get('sourceUrl') or '').strip()
        if not u or not s or u == s:
            continue
        mu = re.match(r'https?://([^/]+)(/[^?#]*)?', u, re.I)
        ms = re.match(r'https?://([^/]+)(/[^?#]*)?', s, re.I)
        if not mu or not ms:
            continue
        if mu.group(1).lower() != ms.group(1).lower():
            continue
        pu = (mu.group(2) or '').rstrip('/')
        ps = (ms.group(2) or '').rstrip('/')
        if ps == '' or pu.startswith(ps + '/'):
            shallow_src.append(f"{e.get('slug')}: sourceUrl={s[:55]} ← url={u[:55]}")
    add('source_url_shallower_than_url', '出典が告知頁ではなくその上位階層を指している',
        sorted(shallow_src),
        'sourceUrl を url と同じ告知頁に合わせる。'
        'check_date_updates.py が毎日そこを読んで date を書き換えるので、'
        'トップ・一覧のままだと別の回の日付を拾う')

    # --- 同じ頁を複数の回が出典にしていて、日付が違う -------------------------
    # 上と同じ事故のもう一つの入口。**同じ sourceUrl を読む2件に別の date が
    # 入っていると、check_date_updates.py はどちらにも同じ「最良の候補」を
    # 返すので、放っておけば必ず片方に寄る。**
    # 今は extract_dates が候補を出せない頁・page_is_wrong_place で止まる頁が
    # 多く、たまたま事故になっていないだけで、守っているのは偶然。
    # autoDateUpdate: false が入っている回は読みに行かないので数えない
    # (isij.net の定期バザールは6件全部がその形で保護済み)。
    # instagram.com は check_date_updates.py 自身が除外するので対象外。
    _by_src = defaultdict(list)
    for e in events:
        s = (e.get('sourceUrl') or '').strip()
        if not s or 'instagram.com' in s:
            continue
        _by_src[s].append(e)
    shared_src = []
    for s, group in _by_src.items():
        if len(group) < 2:
            continue
        if len({e.get('date') for e in group}) < 2:
            continue          # 同日は duplicate_event_same_source の担当
        open_ones = [e for e in group if e.get('autoDateUpdate') is not False]
        if len(open_ones) < 1:
            continue
        shared_src.append(
            f"{s[:55]} → 未保護 {', '.join(sorted(e.get('slug') for e in open_ones))}"
            f" (同じ頁を読む回 {len(group)}件)")
    add('shared_source_page_multi_date', '同じ出典頁を読む回が別の日付を持っている',
        sorted(shared_src),
        '告知頁が回ごとに分かれているなら sourceUrl をそちらへ。'
        '分かれていないなら autoDateUpdate: false を入れて自動更新から外す',
        severity='info')

    # --- index.html のカード集合 ----------------------------------------------
    # sync-index-cards.py が置換に失敗するとカードが増殖する。2026-08-24 に
    # THUMB_RE が画像なし枠の <span> に一致しなくなり 101→908 枚まで増え、
    # トップで同じカードが縦に何度も出た。件数の正常値をプレイブックに書いて
    # 人が数える運用にしていたが、それは毎回は守られない。
    # 想定集合は events.json から算出できる(未終了の全件 + 直近の終了分)。
    # 生成側と同じ sitelib の規則で数えるので、規則を変えた日も追随する。
    try:
        with open(rp('index.html'), encoding='utf-8') as f:
            _idx = f.read()
    except OSError:
        _idx = ''
    card_drift = []
    if _idx:
        card_slugs = re.findall(
            r'<div class="event-card[^"]*"[^>]*data-slug="([^"]+)"', _idx)
        _by_slug = {e.get('slug'): e for e in events if e.get('slug')}
        _not_past, _past = [], []
        for e in events:
            _end = event_span(e)[1] or e.get('date') or ''
            (_not_past if _end >= today_s else _past).append(
                (_end, e.get('slug')))
        _recent = [sl for _, sl in sorted(_past, reverse=True)
                   if is_recent_past(_by_slug.get(sl) or {}, today_s)][:PAST_KEEP_MAX]
        want_cards = {sl for _, sl in _not_past} | set(_recent)
        dup_cards = sorted({sl for sl in card_slugs if card_slugs.count(sl) > 1})
        card_drift += [f'カードが重複: {sl}({card_slugs.count(sl)}枚)' for sl in dup_cards]
        card_drift += [f'カードが無い: {sl}' for sl in sorted(want_cards - set(card_slugs))]
        card_drift += [f'余分なカード: {sl}' for sl in sorted(set(card_slugs) - want_cards)]
    add('index_card_drift', 'index.htmlのカードがevents.jsonの想定集合と不一致',
        card_drift,
        'sync-index-cards.py を再実行する。重複が出ているときは THUMB_RE が'
        'thumb の中身に一致しなくなっている(置換されず挿入だけが起きる)')

    # --- ランディング頁のイベント集合 ------------------------------------------
    # 同じ穴を塞ぐのはこれで3度目。index.html に index_card_drift を付け(2026-08-24)、
    # 同じ作り方の calendar/map を漏らして embedded_event_set_drift を足し(2026-08-27)、
    # **/tag /pref /region /archive の88頁はどちらの母集団にも入っていなかった**。
    # この88頁は掲載イベントの主要な入口(sitemap掲載・index対象)で、
    # 1頁でも集合がずれると、その県・そのタグから見た人にはイベントが存在しない。
    # 選定規則は写しではない: tag=そのタグを持つ全件 / pref=その県の全件 /
    # region=その地方の全件 / archive/YYYY-MM=開始月 / archive/YYYY=開始年、と
    # generate-landing-pages.py の分類そのものが events.json から一意に決まる。
    # 節への振り分け(開催中/これから/終了)は is_upcoming が見るのでここでは数えない。
    # 集合が一致するかだけを見る。
    _want_landing = defaultdict(set)
    for e in events:
        _sl = e.get('slug')
        if not _sl:
            continue
        for t in e.get('tags') or []:
            _want_landing[('tag', tag_slug(t))].add(_sl)
        if e.get('prefecture'):
            _want_landing[('pref', pref_slug(e['prefecture']))].add(_sl)
        if e.get('region'):
            _want_landing[('region', region_slug(e['region']))].add(_sl)
        _d = e.get('date') or ''
        if len(_d) >= 7:
            _want_landing[('archive', _d[:7])].add(_sl)
        if len(_d) >= 4:
            _want_landing[('archive', _d[:4])].add(_sl)
    landing_drift = []
    for (_kind, _sl2), _want in sorted(_want_landing.items()):
        _rel2 = f'{_kind}/{_sl2}/index.html'
        _pg2 = _slurp(rp(_kind, _sl2, 'index.html'))
        if not _pg2:
            landing_drift.append(f'{_rel2}: 頁が無い(掲載{len(_want)}件)')
            continue
        _got = set(re.findall(r'data-slug="([^"]+)"', _pg2))
        _miss = sorted(_want - _got)
        _extra = sorted(_got - _want)
        if _miss:
            landing_drift.append(f'{_rel2}: 載っていない {len(_miss)}件 (例 {_miss[0]})')
        if _extra:
            landing_drift.append(f'{_rel2}: 余分 {len(_extra)}件 (例 {_extra[0]})')
    add('landing_event_set_drift', 'ランディング頁のイベント集合がevents.jsonと不一致',
        landing_drift,
        'generate-landing-pages.py を再実行する。events.json を直して再生成しないと、'
        '県頁・タグ頁からその回が消えたまま残る')

    # --- 説明文の下限字数の写し ------------------------------------------------
    # 下限は sitelib.DESC_MIN_CHARS が単一情報源。数字を直接書くと、
    # 揃えた日から少しずつずれる。実際 2026-08-24 まで thin=50 / check_events=70 /
    # enrich=120 と3つに割れており、「短い回を優先処理しておきながら too short で捨てる」
    # 取りこぼしを9週間続けていた。listing-policy.json の閾値も同じ値を指すこと。
    _dm = str(DESC_MIN_CHARS)
    drift_dm = []
    _thr = ((_policy.get('shortDescriptions') or {}).get('threshold'))
    if _thr is not None and str(_thr) != _dm:
        drift_dm.append(f'listing-policy.json: shortDescriptions.threshold = {_thr}'
                        f'(sitelib は {_dm})')
    # 比較の左辺の書き方(len(x) < 50 / _dlen < 50 / x >= 50)は書き手によって変わるので、
    # 左辺の形ではなく「この数字と比較していること」だけを見る。
    # 2026-08-24 時点で sitelib 以外にこの数字との比較は1件も無いので、
    # ここに出るものは全部が写しか、無関係な定数の衝突のどちらか。
    # 無関係な用途でこの数字を使いたくなったら、その定数に名前を付けて sitelib へ置く。
    _DESC_LEN = re.compile(r'(?:[<>]=?\s*' + _dm + r'\b|\b' + _dm + r'\s*[<>]=?)')
    for path in sorted(glob.glob(rp('scripts', '*.py'))) + [rp('build-detail-pages.py')]:
        fn = os.path.basename(path)
        if fn == 'sitelib.py':
            continue
        try:
            with open(path, encoding='utf-8') as f:
                src = f.read()
        except OSError:
            continue
        for line in src.splitlines():
            code = line.split('#')[0]
            if not code.strip() or not _DESC_LEN.search(code):
                continue
            drift_dm.append(f'{fn}: {_dm} との比較をリテラルで書いている → '
                            f'{code.strip()[:70]}')
    add('desc_min_chars_drift', '説明文の下限字数を sitelib 以外が持っている',
        sorted(set(drift_dm)),
        'sitelib.DESC_MIN_CHARS を import する。'
        'listing-policy.json の shortDescriptions.threshold も同じ値にする')

    # --- 生成したのに辿れない頁 ------------------------------------------------
    # 「生成された」と「読者に届く」は別。タグ別・地域別フィード23本が
    # サイト内のどこからも参照されずsitemapにも無かった(2026-08-20に解消)。
    # 同じことは頁でも起きる。index対象なのに内部リンクが1本も無い頁は、
    # 検索エンジンにも読者にも事実上存在しない。
    # 404 と Search Console の所有確認ファイルは、リンクされないのが正しい。
    _EXEMPT_ORPHAN = {'404.html'}
    _link_re = re.compile(r'<a\b[^>]+href="([^"]+)"', re.I)
    _pages, _noindex_pages, inbound = [], set(), defaultdict(int)

    def _norm_target(src_rel, href):
        if href.startswith(('#', 'mailto:', 'tel:', 'javascript:', 'data:', '//')):
            return None
        if href.startswith('http'):
            if not href.startswith('https://agave-navi.com/'):
                return None
            href = href[len('https://agave-navi.com/'):] or 'index.html'
            href = '/' + href
        if '${' in href or '{{' in href:
            return None
        t = href.split('#')[0].split('?')[0]
        if not t:
            return None
        base = (t.lstrip('/') if t.startswith('/')
                else os.path.normpath(os.path.join(os.path.dirname(src_rel), t)))
        base = base.replace(os.sep, '/')
        if not base:
            # href="/" はトップへのリンク。空のままだと後段で '/index.html'
            # になり index.html と一致せず、トップが孤児に見えた
            # (2026-09-08、パンくずの根っこを絶対URLから / に変えて発覚)
            base = 'index.html'
        elif base.endswith('/'):
            base += 'index.html'
        elif os.path.isdir(rp(base)):
            base += '/index.html'
        return base

    for path in glob.glob(rp('**', '*.html'), recursive=True):
        rel = os.path.relpath(path, REPO).replace(os.sep, '/')
        if rel.split('/')[0] in ('templates', 'staging', 'guides_content'):
            continue
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                body = f.read()
        except OSError:
            continue
        _pages.append(rel)
        if re.search(r'<meta[^>]+name="robots"[^>]+noindex', body):
            _noindex_pages.add(rel)
        for href in set(_link_re.findall(body)):
            t = _norm_target(rel, href)
            if t and t.endswith('.html') and t != rel:
                inbound[t] += 1
    orphan_pages = sorted(
        f for f in _pages
        if f not in _noindex_pages and not inbound[f]
        and f not in _EXEMPT_ORPHAN
        and not re.fullmatch(r'google[0-9a-f]+\.html', f))
    add('orphan_indexable_page', 'index対象なのにサイト内のどこからも辿れない頁',
        orphan_pages,
        '一覧・ナビ・関連リンクのどこかから貼る。'
        '辿らせる先が無い頁なら noindex にして sitemap から外す')

    # --- リポジトリにある .html は全部が公開URL -------------------------------
    # GitHub Pages はリポジトリの中身をそのまま配信するので、
    # 「サイトの頁ではない」つもりで置いた .html も公開URLになる。
    # ところが上の orphan / link / title / description の各検査は
    # templates・staging・guides_content を頁の母集団から外しており、
    # **除外した先だけは誰も見ていない**状態だった。
    # 2026-09-01 実測: templates/detail.html が
    # https://agave-navi.com/templates/detail.html として配信されており、
    #   - <title> が `{{name}} | アガベイベントナビ`
    #   - canonical が存在しない `/events/{{slug}}.html`
    #   - robots が置換前の `{{robotsMeta}}` なので noindex にならない
    # という壊れた頁が index 対象のまま生きていた(.nojekyll があり
    # robots.txt も全許可)。どこからもリンクされていないので
    # orphan_indexable_page が拾うはずだったが、母集団から外れていて出ない。
    # 対処はテンプレートを .html 以外の拡張子にすること(配信されても頁にならない)。
    # 検査は2方向を見る。
    #   1. 未展開の {{placeholder}} を含む .html があるか
    #      (テンプレートの直置き、および置換漏れの生成物を同時に拾う)
    #   2. 頁の検査から外した階層に .html が残っていないか
    _PLACEHOLDER = re.compile(r'\{\{\s*[A-Za-z_]\w*\s*\}\}')
    _NON_PAGE_DIRS = ('templates', 'staging', 'guides_content')
    published_templates = []
    for path in glob.glob(rp('**', '*.html'), recursive=True):
        rel = os.path.relpath(path, REPO).replace(os.sep, '/')
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                body = f.read()
        except OSError:
            continue
        found = sorted(set(_PLACEHOLDER.findall(body)))
        if found:
            published_templates.append(
                f'{rel}: 未展開の置換子 {len(found)}種({", ".join(found[:3])}…)')
        elif rel.split('/')[0] in _NON_PAGE_DIRS:
            published_templates.append(
                f'{rel}: 頁の検査から外した階層に .html がある')
    add('unrendered_template_published', '未展開のテンプレートが公開URLになっている',
        sorted(published_templates),
        'テンプレートは .tmpl など .html 以外の拡張子にする'
        '(GitHub Pages はリポジトリを丸ごと配信するので、置き場を変えても隠れない)。'
        '生成物側に出たなら build の置換漏れ')

    # --- テンプレートの置換子と builder の受け渡しが一対一か ---------------
    # build-detail-pages.py は replacements の辞書を作って template に
    # str.replace を掛ける。**テンプレート側にその置換子が無くても、
    # replace は黙って何もしない。** そのため builder が組み立てた行が
    # まるごと捨てられていても、例外もログも出ず、生成は成功で終わる。
    # 2026-09-07、6種が捨てられていた(dataSourceRow / lastUpdatedRow /
    # dateDisplayShort / dateEndOrDate / prefecture / tagsCsv)。
    # うち dataSourceRow と lastUpdatedRow は「データソース」「最終更新」の
    # 情報行を出す実装で、403頁すべてに1行も出ていなかった
    # (heroMetaNote が同じ内容を脚注で出すよう作り替えた際の取り残し)。
    # 逆向き(テンプレートにあるのに builder が渡さない)は
    # unrendered_template_published が生成物側で拾うが、そちらは
    # 「公開されてから」気づく。ここは生成物を待たずに両方向を見る。
    _TMPL_PAIRS = (('templates/detail.html.tmpl', 'build-detail-pages.py'),)
    _KEY_IN_TMPL = re.compile(r'\{\{\s*(\w+)\s*\}\}')
    _KEY_IN_CODE = re.compile(r'["\']\{\{\s*(\w+)\s*\}\}["\']')
    tmpl_drift = []
    for _tf, _cf in _TMPL_PAIRS:
        _t, _c = _slurp(rp(*_tf.split('/'))), _slurp(rp(*_cf.split('/')))
        if not _t or not _c:
            tmpl_drift.append(_tf + ' / ' + _cf + ': どちらかが読めない(改名・移動の疑い)')
            continue
        _in_t = set(_KEY_IN_TMPL.findall(_t))
        _in_c = set(_KEY_IN_CODE.findall(_c))
        for _k in sorted(_in_c - _in_t):
            tmpl_drift.append(
                _cf + ' が {{' + _k + '}} を組み立てているが ' + _tf +
                ' に置換子が無い(出力は捨てられる)')
        for _k in sorted(_in_t - _in_c):
            tmpl_drift.append(
                _tf + ' の {{' + _k + '}} を ' + _cf +
                ' が渡していない(未展開のまま公開される)')
    add('template_placeholder_unused', 'テンプレートの置換子とbuilderの受け渡しが食い違っている',
        tmpl_drift,
        '置換子を消すときは builder 側の replacements も同じコミットで消す。'
        'str.replace は当たらなくても黙って成功するので、'
        '「組み立てたのに出ていない」は頁を開くまで分からない',
        severity='urgent')

    # --- events.json のキーを読むコードが在るか -----------------------------
    # KNOWN_EVENT_FIELDS は「使ってよいキー」の白名簿でしかない。
    # 白名簿に足しさえすれば unknown_event_fields は黙るので、
    # **読む側が無いキーは検出できない**。2026-09-07、dataSource がこれで、
    # build-detail-pages.py に make_data_source_row があるのに中身は url しか
    # 見ておらず、値(「主催者からの掲載申請」)はどこにも出ないまま、
    # 頁は逆に「出典 スタッフ収集情報」と名乗っていた。
    # 名前が似た別物(dataSourceRow)が grep に当たるので、素の語ではなく
    # **引用符で括られた完全一致**だけを読み手と見なす。
    _CODE_GLOBS = (('scripts', '*.py'), ('scripts', '*.js'), ('*.py',),
                   ('*.js',), ('templates', '*'), ('.github', 'workflows', '*.yml'))
    _corpus = []
    for _g in _CODE_GLOBS:
        for _p in sorted(glob.glob(rp(*_g))):
            if os.path.basename(_p) == 'audit.py':
                continue          # 自分の白名簿を読み手と数えない
            _corpus.append(_slurp(_p))
    _corpus = '\n'.join(_corpus)
    _used_keys = set()
    for _e in events:
        _used_keys |= set(_e.keys())
    unread_fields = []
    for _k in sorted(_used_keys):
        if re.search(r'["\']' + re.escape(_k) + r'["\']', _corpus):
            continue
        if re.search(r'\.' + re.escape(_k) + r'\b', _corpus):
            continue              # JS の属性アクセス ev.foo
        _n = sum(1 for _e in events if _k in _e)
        unread_fields.append(
            _k + ': ' + str(_n) + '件に値があるが、どのスクリプトも読んでいない')
    add('event_field_unread', 'events.jsonのキーを読むコードが無い',
        unread_fields,
        'KNOWN_EVENT_FIELDS は白名簿でしかなく、足せば unknown_event_fields は黙る。'
        'キーを増やすときは読む側を同じコミットで書く。'
        '要らなくなったキーは events.json から消す',
        severity='urgent')

    # --- Instagram埋め込みが黙って消えていないか -----------------------------
    # build-detail-pages.make_instagram_section は、投稿IDが取れないと
    # return '' で節ごと消す。例外も警告も出ないので、頁を開くまで気づけない。
    # 2026-08-27、リールのURL(/reel/<id>/)だけを持つ回で実際に消えていた
    # (extractor が /p/ しか見ていなかった)。IGは主催者の一次情報の主戦場で、
    # 埋め込みが消えると詳細頁からその回の告知への導線が無くなる。
    # ここは「値が在るか」ではなく「頁に出ているか」を見る(機能確認)。
    _IG_ID = re.compile(r'/(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)')
    _IG_SECTION = re.compile(
        r'detail-instagram-embed.*?/p/([A-Za-z0-9_-]+)/embed/.*?class="instagram-embed-link"[^>]*>\s*<a[^>]*href="([^"]*)"',
        re.S)
    ig_lost = []
    ig_link_bad = []
    for e in events:
        _sl = e.get('slug') or ''
        _pid = (e.get('instagramPostId') or '').strip()
        _iurl = (e.get('instagramUrl') or '').strip()
        if not _pid and not _iurl:
            continue
        if not _pid and not _IG_ID.search(_iurl):
            ig_lost.append(f'{_sl}: instagramUrl から投稿IDが取れない形 → {_iurl}')
            continue
        _pg = rp('events', f'{_sl}.html')
        if not os.path.exists(_pg):
            continue        # missing_detail_pages 側で鳴る
        try:
            with open(_pg, encoding='utf-8') as f:
                _h = f.read()
        except OSError:
            continue
        if 'detail-instagram-embed' not in _h:
            ig_lost.append(f'{_sl}: IGの値はあるのに埋め込み節が頁に無い')
        else:
            _want = _pid or _IG_ID.search(_iurl).group(1)
            if f'/p/{_want}/embed/' not in _h:
                ig_lost.append(f'{_sl}: 埋め込みの投稿IDが events.json と違う（期待 {_want}）')
            # 埋め込みの下の「Instagramで見る」が、埋め込んだ投稿と別の投稿を指していないか(2026-10-11)
            _sec = _IG_SECTION.search(_h)
            if _sec:
                _emb, _href = _sec.group(1), _sec.group(2)
                _hm = _IG_ID.search(_href)
                if _hm and _hm.group(1) != _emb:
                    ig_link_bad.append(f'{_sl}: 埋め込み {_emb} /「Instagramで見る」{_hm.group(1)}')
    add('instagram_embed_missing', 'IGの値があるのに詳細頁に埋め込みが出ていない',
        sorted(ig_lost),
        'make_instagram_section が投稿IDを取れずに空を返している。'
        'URLの形を増やしたら extractor の正規表現も足す。'
        '値だけ直して再生成しないと頁は変わらない')
    # 埋め込みと「Instagramで見る」が別の投稿(2026-10-11)。アメプラ(10/25)は instagramUrl が
    # 出店者募集終了の投稿のまま、アイキャッチの採用で instagramPostId がチラシの投稿になり、
    # 頁の埋め込みはチラシ・リンクは募集終了の投稿を指していた(09-23〜10-11)。
    # make_instagram_section はリンクを埋め込んだ投稿から組むようにした。ここはその機能確認で、生成物を見る。
    # 04-07〜10-11 の events.json 157日分で instagramUrl と instagramPostId が別の投稿だったのはこの1回だけ
    add('instagram_embed_link_mismatch', '詳細頁のInstagram埋め込みと「Instagramで見る」が別の投稿を指している',
        sorted(ig_link_bad),
        'build-detail-pages.make_instagram_section がリンクを埋め込みの投稿IDから組んでいるかを見る。'
        'events.json の instagramUrl と instagramPostId が別の投稿なら、どちらがその回の告知かを確かめて揃える')

    # --- imageSource の投稿IDが instagramPostId に写っているか ----------------
    # アイキャッチを取ると imageSource にその投稿URLが残る。だが
    # instagramPostId は別経路でしか入らないので、同じ投稿を指す値が
    # 片方にしか無い回が2026-09-20時点で95件あった。片方にしか無いと
    # 埋め込みが出ないうえ、上の instagram_embed_missing は
    # 「IGの値がある回」だけを見るので **その95件は監視下にすら入らない。**
    # 見えていないものは壊れても鳴らない。
    # sync-instagram-ids.py が build-all で写す。ここはその機能確認で、
    # 写せていない回が残っていたらスクリプトが黙って落ちている。
    # eyecatch-review.json の回は意図的な見送り(出所がその回の告知ではない)
    # なので除く。除外の理由はスクリプト側の docstring にある。
    try:
        with open(rp('scripts', 'eyecatch-review.json'), encoding='utf-8') as f:
            _ec_skip = {i.get('slug') for i in json.load(f).get('items', [])}
    except (OSError, ValueError):
        _ec_skip = set()
    # 出典(url/sourceUrl)だけに投稿がある回も同じ(2026-12-04。開催予定24回で埋め込みが出ていなかった)
    ig_unsynced = sorted(
        f"{e.get('slug')}: {sitelib.ig_post_id_to_sync(e)}"
        for e in events
        if e.get('slug') not in _ec_skip and sitelib.ig_post_id_to_sync(e))
    add('instagram_id_unsynced', 'imageSource・出典の投稿IDがinstagramPostIdに写っていない',
        ig_unsynced,
        'python3 scripts/sync-instagram-ids.py。'
        'build-all.sh の生成より前で呼ぶ。写さないと埋め込みが出ず、'
        'instagram_embed_missing の監視下にも入らない')

    # --- 埋め込み・アイキャッチの投稿が前の回のもの (2026-10-12) ---------------
    # 投稿IDは投稿日時を持つ(sitelib.ig_post_time)。第6回 KA78企画祭(2026-11-22)の
    # 詳細頁は 2025-05-21 の投稿を「この回のInstagram投稿」として埋め込んでいた。
    # sync-events の enrich が検索で当たった投稿を書いたもので、IG はログイン壁で
    # 頁の日付を読めず page_is_wrong_edition が判定を降りていた(09-29〜10-12)。
    # 画像は投稿後に差し替えられないので、開催の1年以上前の投稿は前の回の絵。
    # 出典(url/sourceUrl)は主催の固定投稿(本文を編集して日程を足す)があるので見ない。
    # 03-26〜10-12 の events.json 161日分で出たのはこの1件だけ。
    add('instagram_post_predates_edition',
        'Instagramの埋め込み・アイキャッチが開催の1年以上前の投稿(前の回の告知)',
        [f'{sl}: {f} {c}({t} 投稿・開催の{lead}日前)'
         for sl, f, c, t, lead in sitelib.ig_posts_predating_edition(events)],
        '前の回の投稿。instagramPostId / instagramUrl なら外す(頁の埋め込みが消える)。'
        'imageSource なら imageUrl と images/events/ の画像も外し image-rejected.json に記録。'
        'この回の告知を主催の投稿で探し直す。年間の日程を1本で告知した投稿は、'
        '同じ投稿を近い回にも当てれば出なくなる')

    # --- カレンダー・マップの埋め込み集合 -------------------------------------
    # build-static-html.py は既存HTMLへの挿入で作る。置換に失敗すると
    # 消さずに足すだけになり、過去に calendar/map が 4.2MB まで肥大した。
    # index.html には index_card_drift を付けたが、同じ作り方のこの2頁は
    # 「冪等に書くこと」という注意書きだけで、数える側が無かった。
    # 3つの表現(インラインJSON / SSRの一覧 / ItemListのJSON-LD)が同じ集合を
    # 指しているかも見る。1つだけ古いと、見る経路によって件数が違う頁になる。
    # マップは会場の場所が分かる回だけを、会場ごとにまとめて持つ(2026-12-31)
    embed_drift = []
    _want_up = {e.get('slug') for e in events
                if e.get('status') != 'past' and is_upcoming(e, today_s)}
    sitelib.load_venue_addresses(events)
    _on_map = {e.get('slug') for e in events if e.get('slug') in _want_up
               and not sitelib.is_cancelled(e) and sitelib.geo_of(e, exact=False)}
    for _f in ('calendar.html', 'map.html'):
        try:
            with open(rp(_f), encoding='utf-8') as fh:
                _h = fh.read()
        except OSError:
            embed_drift.append(f'{_f}: 読めない')
            continue
        _inline = re.findall(
            r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', _h, re.S)
        if len(_inline) != 1:
            embed_drift.append(
                f'{_f}: インラインJSONが{len(_inline)}個（1個が正常。挿入が重なっている）')
        for _b in _inline:
            try:
                _d = json.loads(_b)
            except ValueError:
                embed_drift.append(f'{_f}: インラインJSONが壊れている')
                continue
            _arr = _d if isinstance(_d, list) else (_d.get('events') or [])
            _want_in = _on_map if _f == 'map.html' else _want_up
            _got = ([x.get('s') for p in _arr for x in p.get('e') or []] if _f == 'map.html'
                    else [x.get('slug') for x in _arr if isinstance(x, dict)])
            _dupe = sorted({sl for sl in _got if _got.count(sl) > 1})
            if _dupe:
                embed_drift.append(f'{_f}: インラインJSONに重複 {_dupe[:3]}')
            for sl in sorted(_want_in - set(_got)):
                embed_drift.append(f'{_f}: インラインJSONに無い {sl}')
            for sl in sorted(set(_got) - _want_in):
                embed_drift.append(f'{_f}: インラインJSONに余分 {sl}')
        _href = re.findall(r'href="/?events/([a-z0-9\-]+)\.html"', _h)
        _hdupe = sorted({sl for sl in _href if _href.count(sl) > 1})
        if _hdupe:
            embed_drift.append(f'{_f}: SSR一覧に重複 {_hdupe[:3]}')
        for sl in sorted(_want_up - set(_href)):
            embed_drift.append(f'{_f}: SSR一覧に無い {sl}')
        for sl in sorted(set(_href) - _want_up):
            embed_drift.append(f'{_f}: SSR一覧に余分 {sl}')
    add('embedded_event_set_drift',
        'カレンダー・マップの埋め込み集合がevents.jsonと不一致',
        embed_drift,
        'scripts/build-static-html.py を再実行する。'
        '重複が出ているときは挿入前の除去が効いていない（足すだけになっている）')

    # --- 出店者の募集 (events.json の recruit。2026-12-31) -----------------------
    # 書き方を間違えた回は、一覧に出ないだけで何も起きない
    _rc_bad = [f"{e.get('slug')}: {recruitlib.invalid(e)}" for e in events if recruitlib.invalid(e)]
    if subprocess.run([sys.executable, rp('scripts', 'recruitlib.py'), '--self-test'], capture_output=True).returncode:
        _rc_bad.append('自己テスト失敗(recruitlib.py --self-test)')
    add('recruit_invalid', '出店者募集(recruit)の書き方が違う', _rc_bad, '書き方は scripts/recruitlib.py の冒頭')
    # 朝のタスクが scan-organizer-posts.py の最後の節を読まなくなると、募集が載らず、締め切った募集が残る。投稿から4日待つ
    _rc_new, _rc_over = recruitlib.candidates(events, (load_json(rp('organizer-posts.json'), {}) or {}).get('results') or {}, today_s)
    import datetime as _dtrc
    _rc_wait = str(_dtrc.date.fromisoformat(today_s) - _dtrc.timedelta(days=4))
    add('recruit_unread', '主催の投稿に出ている出店者募集を、4日たっても recruit に書いていない',
        [f'{x[0]}: {x[1]} ({x[2]})' for x in _rc_new + _rc_over if x[2] <= _rc_wait],
        'python3 scripts/scan-organizer-posts.py の最後の節のとおりに書く', severity='info')

    # --- 当日の案内 (events.json の visit と detail。2026-12-31) -----------------
    # 入場の整理券・駐車場・雨天は開催が近づいてから告知される。朝のタスクが読んで書く(scan-organizer-posts.py の最後)
    _vs_bad = [f"{e.get('slug')}: {visitlib.invalid_visit(e)}" for e in events if visitlib.invalid_visit(e)]
    if subprocess.run([sys.executable, rp('scripts', 'visitlib.py'), '--self-test'], capture_output=True).returncode:
        _vs_bad.append('自己テスト失敗(visitlib.py --self-test)')
    add('visit_invalid', '当日の案内(visit・detail)の書き方が違う', _vs_bad, '書き方は scripts/visitlib.py の冒頭')
    add('visit_unread', '主催の投稿に出ている当日の案内を、4日たっても visit に書いていない',
        [f'{slug}({day} 開催): {url}({on})' for day, slug, url, on, _ in
         visitlib.unread(events, (load_json(rp('organizer-posts.json'), {}) or {}).get('results') or {}, today_s) if on <= _rc_wait],
        '投稿を読み、入場・支払い・駐車場・雨天などを visit に書く。書くことが無ければ src と checked だけ書く(scripts/visitlib.py の冒頭)',
        severity='info')
    add('visit_gap', '読んだ告知に行があるのに、当日の案内に書いていない',
        [f'{slug}: ' + ' / '.join(f'{k}「{line}」' for k, line in miss.items()) for _, slug, miss in
         visitlib.gaps(events, (load_json(rp('organizer-posts.json'), {}) or {}).get('results') or {}, today_s)],
        '投稿(visit の src)を開いて足す。来る人への案内でなければ、visitlib.SPOT の拾い方を直す', severity='info')

    # --- 会場の場所の台帳 (scripts/venue-geo.json。2026-12-31) -------------------
    # ビルドのたびに新しい会場だけ外の住所検索で引く。引けない日が続くと、マップに出ず、
    # アクセスの行と構造化データの位置も無い頁が静かに増える。足した当日と翌日は待つ
    _geo = sitelib.venue_geo()
    import datetime as _dtg
    _geo_wait = (_dtg.date.fromisoformat(today_s) - _dtg.timedelta(days=2)).isoformat()
    add('venue_geo_missing', '会場が決まっているのに、場所の台帳に無い回(マップとアクセスの行に出ない)',
        sorted(f"{e['slug']}: {sitelib.split_venue(e)[0]}" for e in events
               if e.get('slug') in _want_up and not sitelib.is_cancelled(e)
               and not sitelib.is_vague_venue(sitelib.split_venue(e)[0])
               and sitelib.venue_id(e) not in _geo and (e.get('addedDate') or '') <= _geo_wait),
        'python3 scripts/venue-geo.py を回す。msearch.gsi.go.jp と nominatim.openstreetmap.org につながらないときは相手の側を見る')
    _credit = []
    for _f, _w in (('about.html', '国土数値情報'), ('about.html', 'OpenStreetMap'), ('map.html', '国土地理院')):
        try:
            with open(rp(_f), encoding='utf-8') as fh:
                if _w not in fh.read():
                    _credit.append(f'{_f}: 「{_w}」の表記が無い')
        except OSError:
            _credit.append(f'{_f}: 読めない')
    add('geo_credit_missing', '会場の位置と駅のデータの出典の表記が無い(利用の条件)', _credit,
        'about.html の「会場の位置と最寄り駅」と、build-static-html.rewrite_map_html の注記を戻す')

    # --- 見送り記録の語彙 -----------------------------------------------------
    # rejected-events.json は自分の中に _reasonTypes という語彙表を持っているが、
    # 2026-08-27 まで repo 全体で reasonType を読む行が1本も無かった。
    # blockedUrlDomains と同じで、書いてあるだけの規則は規則ではない。
    # 綴り違いや未定義の値を書いても誰も止めないので、
    # 「policy と unverified の件数」のような集計が黙ってずれる。
    rej_vocab = []
    _known = set((rej.get('_reasonTypes') or {}).keys())
    for _it in (rej.get('items') or []):
        _k = _it.get('key') or '(keyなし)'
        _rt = _it.get('reasonType')
        if not _rt:
            rej_vocab.append(f'{_k}: reasonType が無い')
        elif _known and _rt not in _known:
            rej_vocab.append(f'{_k}: reasonType={_rt} は _reasonTypes に無い値')
        if not (_it.get('reason') or '').strip():
            rej_vocab.append(f'{_k}: reason（見送りの理由）が空')
        _dc = str(_it.get('decided') or '')
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', _dc):
            rej_vocab.append(f'{_k}: decided の書式が不正 → {_dc!r}')
        elif _dc > today_s:
            rej_vocab.append(f'{_k}: decided が未来日 → {_dc}')
    add('rejected_reason_vocab', '見送り記録の reasonType が語彙表にない値',
        sorted(rej_vocab),
        'rejected-events.json の _reasonTypes にある値だけを使う。'
        '新しい類型なら、先に _reasonTypes と listing-policy.json に定義を足す')

    # --- 再評価待ちの見送りの期限 ---------------------------------------------
    # reasonType=unverified で revisit=true の回は「一次情報が出たら再評価する」
    # という約束で保留している。植物軸は認めた上で出典が足りないだけなので、
    # 掲載相当になる可能性が高い。ところが再評価を促す側が repo に無く、
    # reasonType 自体を読む行も1本も無かった(2026-08-27)。
    # 開催日を過ぎた保留は、再評価の機会そのものが消えている。
    # 実際 gujo-de-cactus-night-market-2026-08(2026-08-16開催)は
    # 08-12 に保留したまま開催日を11日過ぎており、誰も見に行かなかった。
    # 「後で見る」と書いた時点で、それを期限付きで表に出す側を作らないと二度と見ない。
    # 開催が近いのに保留のまま見ていない回(2026-11-07)。上の2つだけでは、再評価を促すのが
    # 「最終評価から30日」(info)と「開催日を過ぎた」(手遅れ)しか無く、出店者の一覧が出やすい
    # 開催前の数日に誰も見ない。Seedpot Autumn Fair(11/6)は 10-16 を最後に見ないまま開催日を過ぎ、
    # 同じ週の ALLEY JAM・TUIN マルシェ・ピザールプランツマーケットも 10-15〜16 から止まっていた。
    # 開催の REVISIT_DUE_DAYS 日前から開催日までに一度も再評価していない回を出す。
    # 見て決められなければ revisitedOn に実行日を書けば、その回は開催日まで黙る
    REVISIT_DUE_DAYS = 10
    rej_expired, rej_stale, rej_due = [], [], []
    for _it in (rej.get('items') or []):
        if not _it.get('revisit'):
            continue
        _ed = str(_it.get('eventDate') or '')
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', _ed) and _ed < today_s:
            rej_expired.append(
                f"{_it.get('key')}: 開催日 {_ed} を過ぎた（保留 {_it.get('decided')}）")
            continue
        # 日付未確定が保留理由そのものの回は期限を持てない。放置されないよう年齢で見る。
        _last = max(str(_it.get('revisitedOn') or ''), str(_it.get('decided') or ''))
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', _last):
            continue        # 書式は rejected_reason_vocab 側で鳴る
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', _ed):
            try:
                _open = (_dtm.date.fromisoformat(_ed)
                         - _dtm.timedelta(days=REVISIT_DUE_DAYS)).isoformat()
            except ValueError:
                _open = ''
            if _open and _open <= today_s and _last < _open:
                rej_due.append(f"{_it.get('key')}: 開催 {_ed}・最終評価 {_last}")
                continue    # 急ぐほうに出す。30日の放置(info)と二重に並べない
        try:
            _age = (_dtm.date.fromisoformat(today_s)
                    - _dtm.date.fromisoformat(_last)).days
        except ValueError:
            continue
        if _age >= 30:
            rej_stale.append(f"{_it.get('key')}: 最終評価 {_last}（{_age}日前）")
    add('rejected_revisit_expired', '再評価待ちの見送りが開催日を過ぎている',
        sorted(rej_expired),
        '開催日を過ぎた回はもう掲載できない。revisit を外して'
        'reasonType を確定させ、理由に一文足す（一次情報が出ないまま終わったなら unverified のまま revisit=false）。'
        '同じシリーズの次回が告知されていれば新規エントリとして扱う')
    add('rejected_revisit_due', f'再評価待ちの見送りが開催{REVISIT_DUE_DAYS}日前を切ったのに見ていない',
        sorted(rej_due),
        '出店者の一覧・施設の告知など、保留の理由に書いた一次情報が出ていないかを見て、掲載するか見送りを確定する。'
        '出店者の一覧が出ていれば数える(listing-policy の breakdownPublished)。'
        '決められなければ revisitedOn に実行日を書き、理由の末尾に見たことを一文足す(その回は開催日まで出ない)。'
        '開催日を過ぎると rejected_revisit_expired に移り、もう掲載できない')
    add('rejected_revisit_stale', '再評価待ちの見送りが30日以上動いていない',
        sorted(rej_stale),
        'agave-event-update が1日3件まで見る。一次情報を探し直して、掲載するか revisit を外すかを決める。'
        '今回も判断できなければ revisitedOn に実行日を書いて窓を開き直す'
        '（見たことの記録が無いと、見ていないのと区別が付かない）。'
        '日付が未確定の回はここでしか表に出ない（eventDate が無く期限を持てないため）',
        severity='info')
    # 理由に「YYYY-MM-DD に」と見直しを書き足したのに decided / revisitedOn が古いまま。
    # 主催の見張りの突き合わせ(organizer_unlisted_*)は記録を動かした日で写しの前後を決める
    rej_touch_undated = []
    for _it in (load_json('rejected-events.json', {}) or {}).get('items') or []:
        _t = max(str(_it.get('decided') or ''), str(_it.get('revisitedOn') or ''))
        _late = sorted(d for d in re.findall(r'(20\d\d-\d\d-\d\d)\s*(?:\([^)]*\))?\s*に', _it.get('reason') or '') if d > _t)
        if _late:
            rej_touch_undated.append(f"{_it.get('key')}: 理由に {_late[-1]} の見直し、decided {_it.get('decided') or '-'} / revisitedOn {_it.get('revisitedOn') or '-'}")
    add('rejected_touch_undated', '見送りの理由に書き足した見直しの日が revisitedOn に出ていない',
        sorted(rej_touch_undated),
        '理由に見直しを書き足したら revisitedOn をその日にする。古いままだと主催の見張りの突き合わせが写しの前後を取り違える',
        severity='info')

    # 見送りの eventDate が、name に書いた開始日と食い違っていないか (2026-10-02)。
    # eventDate は保留の期限(rejected_revisit_expired)と、主催IGの見張りの
    # 「見送り済みは既知」(sitelib.rejected_days)の両方が読む。決定日を入れてしまうと
    # 期限がずれ、取りこぼし候補の照合も外れる。funny plants 決算セール final は
    # name が 2026-09-22〜29 なのに eventDate が決定日の 09-24 だった。
    # name を書いた時点の日付が正なので、食い違いは0にできる。よって urgent。
    _rej_dmis = []
    for _it in (rej.get('items') or []):
        _rng = sitelib.rejected_name_range(_it)
        _ed = str(_it.get('eventDate') or '')
        if _rng and _ed and _ed != _rng[0]:
            _rej_dmis.append(f"{_it.get('key')}: eventDate {_ed} / name の開始日 {_rng[0]}")
    add('rejected_eventdate_mismatch', '見送り記録の eventDate が name の開始日と違う',
        sorted(_rej_dmis),
        'name の会期を告知で確かめ、eventDate を開始日に揃える(決定日を入れない)')

    # 説明文の上書き保護が、新規登録の回で外れていないか。
    # 保護の目印は updatedAt だが、登録時に入れ忘れるのが常態で、
    # 2026-08-28 に「直近14日に足した30件すべてが無防備」という状態で見つかった
    # (週次エンリッチの2日前だった)。書き込み側は sitelib.desc_is_protected が
    # addedDate でも守るようにしたので実害は無いが、updatedAt が無いままだと
    # 「最後に本文を書いた日」がどこにも残らず、保護の根拠が addedDate 頼みになる。
    _unmarked = []
    for e in events:
        _ad = str(e.get('addedDate') or '')[:10]
        if len(_ad) < 10 or (e.get('updatedAt') or '').strip():
            continue
        try:
            _age = (_dtm.date.fromisoformat(today_s)
                    - _dtm.date.fromisoformat(_ad)).days
        except ValueError:
            continue
        if 0 <= _age <= DESC_PROTECT_DAYS and \
                len((e.get('description') or '').strip()) >= DESC_MIN_CHARS:
            _unmarked.append(f"{e['slug']}: addedDate {_ad} / updatedAt なし")
    add('updated_at_missing_on_new', '直近に足した回に updatedAt が無い',
        sorted(_unmarked),
        '本文を書いた日を updatedAt に入れる（登録時なら addedDate と同じ値でよい）。'
        '週次エンリッチの上書き保護は sitelib.desc_is_protected が addedDate でも効かせるので'
        '本文が消える心配は無いが、以後この回を直したとき「最終更新」が動かない',
        severity='info')

    # 人が既存の回の中身を直したのに updatedAt を動かしていない(プレイブック §3.5)。
    # CI の checkout は fetch-depth: 10 なので、手元にある直近の人のコミットだけを見る。
    # 親が手元に無いコミットは判定しない(上の ci_generated_paths_drift と同じ)。
    _UPD_FIELDS = ('name', 'date', 'dateEnd', 'time', 'admission', 'venue', 'location',
                   'url', 'sourceUrl', 'description', 'organizer', 'eventStatus')
    _cur = {e.get('slug'): e for e in events}
    _stale_upd, _upd_seen, _upd_shallow = {}, 0, 0

    def _events_at(rev):
        _r = subprocess.run(['git', 'show', f'{rev}:events.json'], cwd=REPO,
                            capture_output=True, text=True)
        if _r.returncode:
            return None
        _d = json.loads(_r.stdout)
        return {x.get('slug'): x for x in (_d if isinstance(_d, list) else _d.get('events', []))}

    try:
        _log = subprocess.run(
            ['git', 'log', '-10', '--format=%H|%ae|%cd', '--date=format-local:%Y-%m-%d',
             '--', 'events.json'],
            cwd=REPO, capture_output=True, text=True, env={**os.environ, 'TZ': 'Asia/Tokyo'}
        ).stdout.split()
        for _ln in _log:
            _sha, _ae, _cd = _ln.split('|')
            if 'github-actions' in _ae:
                continue
            _a, _b = _events_at(_sha + '~1'), _events_at(_sha)
            if _a is None or _b is None:
                _upd_shallow += 1
                continue
            _upd_seen += 1
            for _sl, _e in _b.items():
                _o = _a.get(_sl)
                _now = _cur.get(_sl)
                if not _o or not _now or _sl in _stale_upd:
                    continue
                _ch = [k for k in _UPD_FIELDS if _o.get(k) != _e.get(k)]
                if _ch and str(_now.get('updatedAt') or '')[:10] < _cd:
                    _stale_upd[_sl] = (f"{_sl}: {_sha[:8]}({_cd}) が {'/'.join(_ch)} を変更、"
                                       f"updatedAt={_now.get('updatedAt') or 'なし'}")
    except Exception as _ex:                        # noqa: BLE001
        print(f'updated_at_not_bumped: 判定しない({_ex})')
    if _upd_shallow:
        print(f'updated_at_not_bumped: 親が手元に無いコミット {_upd_shallow}件を判定しなかった')
    add('updated_at_not_bumped', '既存の回の中身を人が直したのに updatedAt が直した日より前',
        sorted(_stale_upd.values()),
        '直した回の updatedAt をそのコミットの日(JST)にする。updatedAt は「最終更新」の表示と、'
        '週次エンリッチが14日間説明文を上書きしない保護の根拠。見るのは手元の履歴にある直近10件の'
        'events.json のコミットのうち github-actions 以外のもの',
        severity='info')

    # 日付の拠り所(addedDate / updatedAt / enrichedAt)が1つも無い開催予定(2026-10-21)。
    # 2026-10-20 に手書きの new-events.json から1件が status・eventStatus・addedDate・
    # updatedAt すべて無しで入った。updated_at_missing_on_new は addedDate が無い回を
    # 飛ばすので鳴らず、required_field_empty(status)だけが拾った。RSS の pubDate や
    # 説明文の上書き保護はこの3つから作るので、全部無いと根拠が残らない。
    # 取り込み側(merge-new-events.py)が入口で埋めるようにしたので、出たら取り込みを疑う。
    _no_anchor = []
    for e in events:
        if e.get('status') == 'past':
            continue          # status 無しも対象(status が無い回こそ漏れる)
        if not any(str(e.get(k) or '').strip()
                   for k in ('addedDate', 'updatedAt', 'enrichedAt')):
            _no_anchor.append(e.get('slug') or '(slug無し)')
    add('no_date_anchor_on_upcoming', '過去でない回で addedDate・updatedAt・enrichedAt が1つも無い',
        sorted(_no_anchor),
        'addedDate に登録日、updatedAt に本文を書いた日を入れる。'
        '新規なら merge-new-events.py の取り込みが埋めているはずなので、通っていない経路を探す')

    # 開催予定の imageUrl が、その回のどの頁とも関係の無いホストにある(2026-09-29)。
    # enrich は url が IG で埋まっている回にも検索結果の og:image を書いていた。
    # 頁の URL はどこにも残らないので、画像だけが出所なしで本番に出る。
    # 実例: NIGHTWALKER に dアニメストアの作品画像、グリーントレジャー 5th に
    # なにわ男子5周年のOGP、PLANTS DIVE にジモティーの共通画像。
    # 自前(agave-navi.com)・IG・url/sourceUrl/organizerUrl/imageSource と同じホストは除く。
    # 手で他所の告知画像を付けた正しい回も出るので info。見て外すなら
    # scripts/image-rejected.json に記録して imageUrl を消す。
    from urllib.parse import urlparse as _up

    def _h(u):
        _x = _up(u or '').netloc.lower()
        return _x[4:] if _x.startswith('www.') else _x
    _orphan_img = []
    _img_ok = {}
    try:
        with open(rp('scripts/image-rejected.json'), encoding='utf-8') as _f:
            _img_ok = {k: v.get('imageUrl') for k, v in
                       (json.load(_f).get('accepted') or {}).items()}
    except FileNotFoundError:
        pass
    # 人が一度認めた「頁のホスト → 画像のホスト」の組は、同じ組の別の回でも認める(2026-10-14)。
    # GreenSnap は回の頁(greensnap.jp)の og:image を自社の CloudFront(d3pbyuzcd27kd.cloudfront.net)に置く。
    # 09-29 に豊洲・お台場の2回を accepted に入れたが、回ごとの記録なので 10-14 に掲載した八王子で
    # 同じ組がまた出た(画像は頁の og:image で、トップ頁の既定画像とは別だった)。
    # 組は accepted の回の url / sourceUrl / organizerUrl のホストから作る。Instagram の頁は持ち主を表さないので使わない
    _img_pairs = set()
    _ev_by_slug_img = {e.get('slug'): e for e in events}
    for _sl, _u in _img_ok.items():
        _ae = _ev_by_slug_img.get(_sl)
        if not _ae or not _u:
            continue
        for _k in ('url', 'sourceUrl', 'organizerUrl'):
            _ph = _h(_ae.get(_k))
            if _ph and 'instagram' not in _ph and 'threads' not in _ph and _ph != _h(_u):
                _img_pairs.add((_ph, _h(_u)))
    for e in events:
        if _img_ok.get(e.get('slug')) and _img_ok[e['slug']] == e.get('imageUrl'):
            continue
        if e.get('status') != 'upcoming' or not e.get('imageUrl'):
            continue
        _ih = _h(e['imageUrl'])
        if (_ih.endswith('agave-navi.com') or 'instagram' in _ih or 'fbcdn' in _ih):
            continue
        _own = {_h(e.get(k)) for k in ('url', 'sourceUrl', 'organizerUrl', 'imageSource')}
        _own.discard('')
        # wix / wordpress 等は画像が別ホスト(static.wixstatic.com)に出る。
        # 自サイトが wixsite なら wixstatic は同じ持ち主とみなす
        if _ih in _own or ('wixstatic.com' in _ih and any('wix' in o for o in _own)):
            continue
        # note.com の記事は og:image(rectangle_large_type_2_*)を自社 CDN の assets.st-note.com に置く(2026-10-25)。
        # 自サイトが note.com なら st-note.com は同じ持ち主。曼荼羅多肉まつりで毎回 info に出ていた
        if _ih == 'assets.st-note.com' and any(o == 'note.com' or o.endswith('.note.com') for o in _own):
            continue
        # wraptas は画像を共有バケット(s3 の wraptas-prod/<サイト名>/)に置く。自サイトが wraptas で、パスのサイト名が同じなら持ち主は同じ
        if 'amazonaws.com' in _ih and '/wraptas-prod/' in e['imageUrl'] and any(o.endswith('.wraptas.site') and o.split('.')[0] in e['imageUrl'] for o in _own):
            continue
        # イオンモールの各館サイト(aeonmall.com、aeon-kyushu.info)は og:image を自社 CDN の image-cdn.aeonmall.jp に置く
        if _ih == 'image-cdn.aeonmall.jp' and any(o.endswith(('aeonmall.com', 'aeonmall.jp', 'aeon-kyushu.info')) for o in _own):
            continue
        if any((_o, _ih) in _img_pairs for _o in _own):
            continue
        _orphan_img.append(f"{e.get('date')} {e.get('slug')}: {_ih}"
                           f"（url={_h(e.get('url')) or '-'} / "
                           f"sourceUrl={_h(e.get('sourceUrl')) or '-'}）")
    add('image_host_unrelated', '開催予定の画像が、その回のどの頁とも別のホストにある',
        _orphan_img,
        '画像を開いてその回の告知かを見る。別物なら imageUrl を消し、'
        'scripts/image-rejected.json に {imageUrl, reason, on} を足す(enrich が書き戻さなくなる)。'
        '正しければそのままでよい',
        severity='info')

    # 外した画像が imageUrl に戻っていないか。0件が正常
    _rej_urls = sitelib.rejected_image_urls()
    add('rejected_image_in_use', '人が外した画像が imageUrl に戻っている',
        [f"{e.get('slug')}: {e.get('imageUrl')}" for e in events
         if e.get('imageUrl') in _rej_urls],
        'どのスクリプトが書き戻したかを git log -S で探す。書き込む側は '
        'sitelib.is_quality_image_url を通しているはず',
        severity='urgent')

    # 配布物のタイムスタンプが、同じビルドの中で食い違っていないか。
    # 2026-08-28、generate-ical.py が JST の時刻に 'Z'(=UTC)を付けており、
    # 3本の .ics すべてが DTSTAMP を9時間先に名乗っていた(RFC 5545 は UTC 必須)。
    # 購読側は DTSTAMP で版の新旧を判断するので、先の時刻を名乗ると
    # 後から出した訂正が古い版として無視されうる。
    # 「今と比べて未来か」で見ると、ビルドから9時間経てば通ってしまい検査が効かない。
    # 同じビルドが書いた2つの時刻を突き合わせれば、時計に依存せず判定できる。
    _stamps = []
    _m = re.search(r'<lastBuildDate>([^<]+)</lastBuildDate>', _slurp(rp('rss.xml')))
    if _m:
        try:
            from email.utils import parsedate_to_datetime as _p2d
            _stamps.append(('rss.xml lastBuildDate',
                            _p2d(_m.group(1)).astimezone(_dtm.timezone.utc)))
        except (TypeError, ValueError):
            pass
    for _f in sorted(glob.glob(rp('*.ics'))):
        _mm = re.search(r'^DTSTAMP:(\d{8}T\d{6}Z)', _slurp(_f), re.M)
        if not _mm:
            continue
        try:
            _stamps.append((os.path.basename(_f) + ' DTSTAMP',
                            _dtm.datetime.strptime(_mm.group(1), '%Y%m%dT%H%M%SZ')
                            .replace(tzinfo=_dtm.timezone.utc)))
        except ValueError:
            pass
    _tz_drift = []
    if len(_stamps) >= 2:
        _base_name, _base_dt = min(_stamps, key=lambda x: x[1])
        for _n, _d in _stamps:
            _gap = abs((_d - _base_dt).total_seconds())
            if _gap >= 1800:        # 30分。ビルド内の生成順の差では開かない
                _tz_drift.append(
                    f'{_n} が {_base_name} と {_gap / 3600:.1f}時間ずれている'
                    f'（{_d.isoformat()} vs {_base_dt.isoformat()}）')
    add('build_timestamp_tz_drift', '配布物のタイムスタンプが同じビルド内で食い違う',
        sorted(_tz_drift),
        'どちらかがタイムゾーンを取り違えている。'
        '.ics の DTSTAMP と RSS の lastBuildDate は同じビルドが書くので本来一致する。'
        'DTSTAMP は必ず UTC(datetime.now(timezone.utc))で作る')

    # 「今日」をランナーのタイムゾーンで決めていないか。
    # GitHub Actions は UTC で走るので、06:00 JST 起動の daily は
    # ランナー日付が前日になる。auto-status-jst.py はこの理由で作られたのに、
    # 同じ書き方が他に5か所残っていた(2026-08-28)。実害も出ていた:
    #   - audit.py が履歴のキーを UTC 日付で書き、前日の実行記録を毎朝上書きしていた
    #   - coverage-sweep.py の sweptOn が常に1日古く、巡回の鮮度検査が1日ぶん鈍っていた
    # 日付は sitelib.today_jst() が単一情報源。
    # 経過時間の計測やログ出力の now() は対象外(日付として比較・保存しないため)。
    # 文字列や docstring に書かれた説明を拾わないよう、本文の正規表現ではなく
    # AST で「実際の呼び出し」だけを見る(この検査自身の note を拾って誤検知した)。
    import ast as _ast
    _naive_date = []
    for _f in sorted(glob.glob(rp('scripts', '*.py')) + [rp('build-detail-pages.py')]):
        _rel = os.path.relpath(_f, REPO)
        try:
            _tree = _ast.parse(_slurp(_f))
        except SyntaxError:
            continue
        for _n in _ast.walk(_tree):
            if not isinstance(_n, _ast.Call) or not isinstance(_n.func, _ast.Attribute):
                continue
            # date.today() / datetime.today()
            if _n.func.attr == 'today' and not _n.args and not _n.keywords:
                _naive_date.append(f'{_rel}:{_n.lineno}: .today()')
            # datetime.now() を引数なしで呼び、その場で日付にしている
            elif (_n.func.attr in ('date', 'isoformat')
                  and isinstance(_n.func.value, _ast.Call)
                  and isinstance(_n.func.value.func, _ast.Attribute)
                  and _n.func.value.func.attr == 'now'
                  and not _n.func.value.args and not _n.func.value.keywords):
                _naive_date.append(f'{_rel}:{_n.lineno}: datetime.now().{_n.func.attr}()')
    add('naive_local_date', '「今日」をランナーのタイムゾーンで決めている',
        sorted(_naive_date),
        'date.today() はランナーの日付。GitHub Actions は UTC なので'
        'JST の午前0〜9時は前日になる。sitelib.today_jst() を使う')

    # --- sitemap の loc と頁の canonical ---------------------------------------
    # sitemap_dead_entries は「ファイルが在るか」、sitemap_noindex_listed は
    # 「noindex を載せていないか」しか見ておらず、
    # **載せたURLがその頁の正規URLと同じ形か**は誰も見ていなかった。
    # 2026-08-30 に発覚: generate_sitemap.py が末尾スラッシュ形に直す
    # ディレクトリの列挙から 'guides' だけが抜けていて、
    # `/guides/index.html` を載せていた。頁側の canonical は `/guides/` なので、
    # sitemap が自分で「正規ではないURL」を申告している状態だった。
    # 収集する側の列挙(9個)と直す側の列挙(8個)を別々に書いたことが原因。
    # canonical を他URLへ寄せた頁を sitemap から外す規則(region/hokkaido)も
    # 同じ向きの規則なので、両方をこの1本で見る。
    _canon_re = re.compile(r'<link rel="canonical" href="([^"]+)"')
    sm_canon = []
    for u in sm_urls:
        path = re.sub(r'^https?://[^/]+/?', '', u)
        local = rp(path if path.endswith('.html') else os.path.join(path, 'index.html'))
        if not os.path.exists(local):
            continue        # sitemap_dead_entries 側で鳴る
        try:
            with open(local, encoding='utf-8', errors='replace') as f:
                _b = f.read()
        except OSError:
            continue
        _m = _canon_re.search(_b)
        if not _m:
            sm_canon.append(f'{u}: 頁に canonical が無い')
        elif _m.group(1).rstrip('/') != u.rstrip('/'):
            sm_canon.append(f'{u} ← 頁の canonical は {_m.group(1)}')
    add('sitemap_canonical_mismatch', 'sitemapのURLが頁のcanonicalと違う形',
        sorted(sm_canon),
        'sitemap は正規URLだけを載せる。末尾スラッシュの有無も別URL扱いになる。'
        'canonical を他URLへ寄せた頁は landing-meta.json の canonicalized 経由で外す')

    # --- 検索に出す頁が sitemap から漏れていないか ------------------------------
    # 上の3本はどれも「載せたURL」しか見ない。頁を書くディレクトリの列挙(generate-landing-pages の OWNED_DIRS)と、
    # sitemap に集める列挙(LANDING_DIRS)が別なので、足した頁が漏れても誰も気づかない(2026-12-31、/recruit/)
    _sm_have = {u.rstrip('/') for u in sm_urls}
    _sm_lost = []
    for _f in glob.glob(rp('**', '*.html'), recursive=True):
        _rel = os.path.relpath(_f, REPO).replace(os.sep, '/')
        if _rel.startswith(('templates/', 'staging/', 'node_modules/', 'docs/')):
            continue
        with open(_f, encoding='utf-8', errors='replace') as _fh:
            _b = _fh.read(20000)
        _m = _canon_re.search(_b)
        if not _m or re.search(r'<meta name="robots" content="[^"]*noindex', _b):
            continue
        _own = sitelib.DOMAIN + '/' + re.sub(r'(^|/)index\.html$', r'\1', _rel)
        if _m.group(1).rstrip('/') == _own.rstrip('/') and _own.rstrip('/') not in _sm_have:
            _sm_lost.append(_rel)
    add('sitemap_page_missing', '検索に出す頁が sitemap に載っていない', sorted(_sm_lost),
        '頁を置くディレクトリを generate_sitemap.py の LANDING_DIRS に足す')

    # --- sitemap の lastmod が内容を追えているか -------------------------------
    # 2026-08-30 まで lastmod は os.path.getmtime だった。CI は毎回まっさらに
    # clone するので全ファイルの mtime がチェックアウト時刻になり、
    # **313件すべてが毎日「今日更新」を名乗っていた**(08-28/08-29/08-30 の
    # どの版も lastmod は全件同一日)。3月から変わっていない利用規約まで
    # 毎日更新と申告していたので、Google から見て信号として死んでいた。
    # 内容のsha1を台帳(scripts/sitemap-lastmod.json)に持ち、変わった日だけ繰り上げる。
    # 台帳をコミットし忘れる/生成の順序が崩れると静かに元へ戻るので、
    # sitemap の lastmod・台帳・実ファイルの3つが揃っていることを毎回見る。
    _lm_book = load_json(rp('scripts', 'sitemap-lastmod.json'), {}) or {}
    _lm_man = _lm_book.get('pages') or {}
    _sm_lm = dict(re.findall(
        r'<loc>\s*([^<\s]+)\s*</loc>\s*<lastmod>\s*([^<\s]+)\s*</lastmod>', sm))
    lm_bad = []
    if not _lm_man:
        lm_bad.append('scripts/sitemap-lastmod.json が無い'
                      '（mtime 基準に戻ると全URLが毎日「今日更新」になる）')
    else:
        for u in sm_urls:
            _e = _lm_man.get(u)
            if not _e:
                lm_bad.append(f'{u}: 台帳に記録が無い')
                continue
            if _sm_lm.get(u) != _e.get('date'):
                lm_bad.append(f'{u}: sitemapのlastmod {_sm_lm.get(u)} が'
                              f'台帳の {_e.get("date")} と違う')
                continue
            _path = re.sub(r'^https?://[^/]+/?', '', u)
            _local = rp(_path if _path.endswith('.html')
                        else os.path.join(_path, 'index.html'))
            if not os.path.exists(_local):
                continue        # sitemap_dead_entries 側で鳴る
            if generate_sitemap.content_sha(_local) != _e.get('sha'):
                lm_bad.append(f'{u}: 台帳のsha が実ファイルと違う'
                              '（sitemap を作り直していない）')
        for u in sorted(set(_lm_man) - set(sm_urls)):
            lm_bad.append(f'{u}: sitemap に無いURLが台帳に残っている')
    add('sitemap_lastmod_untracked', 'sitemapのlastmodが内容の変更を追えていない',
        sorted(lm_bad)[:40],
        'lastmod は「中身が最後に変わった日」。mtime は CI の clone で毎回変わるので'
        '使えない。scripts/sitemap-lastmod.json を生成物と一緒にコミットする')

    # --- 変わっていない頁まで「今日更新」になっていないか ------------------------
    # 2026-12-31 まで、回の頁の下に並ぶ「これから開かれるイベント」が入れ替わるだけで毎日500枚あまりが、
    # 日付を今日と書いていたガイドは全部が、毎日「更新」になっていた。上の検査は台帳と頁の一致しか
    # 見ないので鳴らなかった。毎日変わる文字が回の頁かガイドに入ったら、ここで鳴る
    _churn = []
    for _dir, _what in (('/events/', '回の頁'), ('/guides/', 'ガイド')):
        _ds = [v.get('date') for u, v in _lm_man.items() if _dir in u]
        _n_today = sum(d == today_jst() for d in _ds)
        if _ds and _n_today * 2 > len(_ds) and (_lm_book.get('since') or '') < today_jst():
            _churn.append(f'{_what}: {len(_ds)}枚のうち{_n_today}枚が今日更新')
    add('sitemap_lastmod_churn', '回の頁かガイドの半分より多くが、同じ日に「更新」になっている', _churn,
        '一度に直した日なら放っておいてよい。続くなら、毎日変わる文字が本文に入っている。'
        'generate_sitemap.page_fingerprint で見ない所に足すか、頁から外す')

    # --- meta description の欠落 -----------------------------------------------
    # duplicate_indexable_title は「同じ title が2つある」ことは見るが、
    # 「description that が無い」ことは誰も見ていなかった。
    # 無いと Google が本文から勝手にスニペットを作るので、
    # 規約・お問い合わせのような定型頁では見出しの羅列が出る。
    # 2026-08-30 時点で terms / contact / privacy / disclaimer / operator の
    # 5頁に無かった(どれも sitemap 掲載・index 対象)。
    # 生成物の頁はテンプレートが必ず入れるので、ここに出るのは手書きの静的頁だけ。
    _desc_re = re.compile(r'<meta[^>]+name="description"[^>]+content="([^"]*)"')
    no_desc = []
    for rel in _pages:
        if rel in _noindex_pages or rel in _EXEMPT_ORPHAN:
            continue
        if re.fullmatch(r'google[0-9a-f]+\.html', rel):
            continue
        try:
            with open(rp(rel), encoding='utf-8', errors='replace') as f:
                _b = f.read()
        except OSError:
            continue
        _m = _desc_re.search(_b)
        if not _m:
            no_desc.append(f'{rel}: description が無い')
        elif not _m.group(1).strip():
            no_desc.append(f'{rel}: description が空')
    add('meta_description_missing', 'index対象の頁に meta description が無い',
        sorted(no_desc),
        '<meta name="viewport"> の直後に1文入れる。'
        '本文の要約であって、キーワードの羅列にしない', severity='info')

    # --- .ics の行長 -----------------------------------------------------------
    # RFC 5545 §3.1 は1行75オクテット以下を求める。generate-ical.py の fold() は
    # 継続行の先頭に付くスペースを数えておらず、2026-08-30 時点で
    # events.ics の816行が76オクテットだった。ヘッダ行(PRODID / X-WR-CALNAME /
    # X-WR-CALDESC)はそもそも fold を通っていなかった。
    # 折りたたみは購読側が必ず解くので、**中身が壊れていないことは検査にならない**。
    # 行の長さそのものを見る。CRLF が LF に落ちている場合もここで出る
    # (テキストモードで書き戻すと起きる。購読側は行を切れなくなる)。
    ics_bad = []
    for _f in ('events.ics', 'this-month.ics', 'upcoming.ics'):
        _p = rp(_f)
        if not os.path.exists(_p):
            continue
        try:
            with open(_p, encoding='utf-8', errors='replace', newline='') as f:
                _raw = f.read()
        except OSError:
            continue
        _lines = _raw.split('\r\n')
        if len(_lines) < 2:
            ics_bad.append(f'{_f}: CRLF が無い(LF だけで書かれている)')
            continue
        _over = [l for l in _lines if len(l.encode('utf-8')) > 75]
        if _over:
            ics_bad.append(f'{_f}: 75オクテット超の行が{len(_over)}行'
                           f'（例 {len(_over[0].encode("utf-8"))}オクテット: {_over[0][:30]}）')
        _lone = [l for l in _lines if '\n' in l or '\r' in l]
        if _lone:
            ics_bad.append(f'{_f}: 行の途中に生の改行が{len(_lone)}箇所')
    add('ics_line_too_long', '.icsがRFC5545の行長・改行の規定から外れている',
        ics_bad,
        'scripts/generate-ical.py の fold()。継続行は先頭のスペースも75に数える。'
        'ヘッダ行も fold を通す', severity='info')

    # --- policy に書いた機械可読な値を、誰も読んでいない -------------------------
    # listing-policy.json の blockedUrlDomains は2026-08-24まで参照する行が
    # repo に1本も無く、rejected-events.json の _reasonTypes も2026-08-27まで
    # 同じ状態だった。どちらも「データに規則を書いた」だけで終わっており、
    # 守っていたのは人の記憶だけだった。同じことが起きていないかを毎回見る。
    # 散文(日本語の説明・先例)は人が読むためのものなので対象外。
    # 対象は **機械が使える形の値**、つまり真偽値・数値・ASCIIの短い語の配列だけ。
    # 2026-08-30 時点では doNotEscalate(7節に真偽値)が未参照だった。
    def _machine_usable(v):
        if isinstance(v, bool) or isinstance(v, (int, float)):
            return True
        if isinstance(v, list) and v:
            return all(isinstance(x, str) and x.isascii() and len(x) < 40
                       and ' ' not in x for x in v)
        return False

    _policy_keys = {}

    def _walk_policy(o, path=''):
        if not isinstance(o, dict):
            return
        for k, v in o.items():
            if k.startswith('_'):
                continue
            if _machine_usable(v):
                _policy_keys.setdefault(k, []).append(f'{path}{k}')
            _walk_policy(v, f'{path}{k}.')

    _walk_policy(_policy)
    # 素の部分文字列で探すと、この検査自身の note や注釈が引っかかって
    # 「読んでいる」ことになってしまう(naive_local_date で一度やった失敗)。
    # 辞書から取り出す書き方は必ずクォート付きの完全一致なので、そこだけを見る。
    # コメント行は落とす。
    _srcs = (sorted(glob.glob(rp('scripts', '*.py')))
             + sorted(glob.glob(rp('*.js'))) + [rp('build-detail-pages.py')])
    _src_blob = ''
    for _sp in _srcs:
        try:
            with open(_sp, encoding='utf-8', errors='replace') as f:
                for _ln in f:
                    _src_blob += _ln.split('#')[0] + '\n'
        except OSError:
            pass
    policy_unread = [
        f'{k}（{", ".join(v)}）' for k, v in sorted(_policy_keys.items())
        if not re.search(r'[\'"]' + re.escape(k) + r'[\'"]', _src_blob)]
    # --- 要人間判断キューが自分の規則を守っているか -----------------------------
    # pending-judgments.json は自分の description に3つの規則を書いている
    # (id は source:キー 形式 / 重複積み上げ禁止 / 解消時に自ら削除する)。
    # listing-policy.json の escalate.requirement は
    # 「積むときは policy への追記案をあわせて書く」を求め、
    # 7つの節が doNotEscalate=true で「この類型は積まない」と決めている。
    # 2026-08-30 時点でこれらを読むコードは1本も無かった。
    # 規則を守らせる側が無いと、同じ問いが翌日also積まれる。
    _pj = load_json('pending-judgments.json', {}) or {}
    _pj_items = _pj.get('items') or []
    _no_escalate = {k for k, v in (_policy or {}).items()
                    if isinstance(v, dict) and v.get('doNotEscalate') is True}
    _seen_ids = set()
    pj_bad = []
    for _it in _pj_items:
        # 手で書くファイルなので型を仮定しない。文字列のはずの値に配列が入ると .strip() で
        # 監査ごと落ち、配列の型を見る json_field_shape まで届かない(2026-11-09)
        _id = str(_it.get('id') or '').strip()
        if not _id:
            pj_bad.append(f'id が無い項目: {str(_it.get("title") or "")[:40]}')
            continue
        if not re.fullmatch(r'[a-z0-9-]+:[a-z0-9-]+', _id):
            pj_bad.append(f'{_id}: id が source:キー 形式でない')
        if _id in _seen_ids:
            pj_bad.append(f'{_id}: 同じ id が重複して積まれている')
        _seen_ids.add(_id)
        # 見出しはメールの「■」行になる。読む規則は sitelib.judgment_fields が
        # 単一情報源(2026-10-01。メールが title だけを読み、question で積んだ
        # 項目が「■ （）」で届いていた)
        _jh, _jd, _jb, _jw = sitelib.judgment_fields(_it)
        if not _jh:
            pj_bad.append(f'{_id}: 見出し(question / title)が無い。'
                          'メールの判断の行が空になる')
        if not _jb:
            pj_bad.append(f'{_id}: 根拠(facts / detail)が無い。'
                          'メールに判断材料が出ない')
        if not ' '.join(sitelib.str_list(_it.get('proposal'))).strip():
            pj_bad.append(f'{_id}: proposal が無い'
                          '（listing-policy.escalate.requirement）')
        _pol = str(_it.get('policy') or '').strip()
        if _pol:
            if _pol not in (_policy or {}):
                pj_bad.append(f'{_id}: policy="{_pol}" は listing-policy.json に無い節')
            elif _pol in _no_escalate:
                pj_bad.append(f'{_id}: policy="{_pol}" は doNotEscalate=true'
                              '（積まずに既定の対処に回す類型）')
    # --- 公開されるファイルに個人情報が入っていないか ---------------------------
    # リポジトリは public で、GitHub Pages がその中身をそのまま配信する。
    # つまり new-inquiries.json は https://agave-navi.com/new-inquiries.json
    # として誰でも読めるうえ、コミットは公開履歴に永久に残る。
    # ところがこのファイルは設計上、フォーム送信者の氏名とメールアドレスを
    # 受け渡しの箱として通す(GASが書き、notify-inquiry.yml がそれを読んで
    # メール本文を組む)。2026-08-31 の 9bf760e8 で実際に1件が
    # 12:41〜17:04 のあいだ公開URLに出ており、履歴にはいまも残っている。
    # 受け渡しが通る瞬間を無音にしないための検査。
    # 平常時は items が空なので0。送信があった日だけ鳴り、
    # 消し込みが遅れているあいだ鳴り続ける。
    # 恒久対処(PIIをrepoに通さない)は pending-judgments.json に積んである。
    _PII_KEYS = ('name', 'email', 'tel', 'phone', 'address')
    # 自由記述の欄には本人が署名や連絡先を書き込むことがある。
    # キーの有無だけを見ていると、body に書かれた連絡先はそのまま公開される
    # (listing-policy.json inquiryPii.bodyCaveat)。
    # 規則は読むコードを書くまで規則にならないので、本文も走査する。
    _FREE_KEYS = ('body', 'detail', 'note', 'reason')
    _OWN_MAIL = ('yuji.mezaki@gmail.com', 'mezaki@sterfield.co.jp')
    _RE_MAIL = re.compile(r'[\w.+-]+@[\w-]+\.[A-Za-z]{2,}')
    _RE_TEL = re.compile(r'(?<!\d)0\d{1,4}[-(]\d{1,4}[-)]?\d{3,4}(?!\d)')

    def _free_text_pii(text):
        # 自由記述の中の連絡先。URLの中の @ は拾わない
        # (images/...@2x-....png のような偽陽性を避ける)
        found = []
        for tok in str(text or '').split():
            if '/' in tok:
                continue
            _m = _RE_MAIL.search(tok)
            if _m and _m.group(0).lower() not in _OWN_MAIL:
                found.append('メールアドレス')
                break
        if _RE_TEL.search(str(text or '')):
            found.append('電話番号らしき数字')
        return found

    pii_pub = []
    for _fn, _paths in (('new-inquiries.json', (('items',),)),
                        ('inquiries-processed.json', (('items',), ('outcomes',)))):
        _doc = load_json(_fn, {}) or {}
        for _key, in _paths:
            for _i, _it in enumerate(_doc.get(_key) or []):
                if not isinstance(_it, dict):
                    continue
                _has = [k for k in _PII_KEYS if str(_it.get(k) or '').strip()]
                if _has:
                    pii_pub.append(
                        f'{_fn} の {_key}[{_i}] に {"/".join(_has)} が入っている'
                        f'（timestamp={_it.get("timestamp") or "?"}）')
                _inbody = []
                for _fk in _FREE_KEYS:
                    for _w in _free_text_pii(_it.get(_fk)):
                        _inbody.append(f'{_fk} に{_w}')
                if _inbody:
                    pii_pub.append(
                        f'{_fn} の {_key}[{_i}] の自由記述に連絡先が入っている'
                        f'（{" / ".join(sorted(set(_inbody)))} / '
                        f'timestamp={_it.get("timestamp") or "?"}）')
    add('published_pii', '公開されるファイルに個人情報が入っている',
        sorted(pii_pub),
        'リポジトリは public で、同じ内容が https://agave-navi.com/ にも出る。'
        '規則は listing-policy.json の inquiryPii。'
        'GASは連絡先を書かなくなったので、キーで出るのは古いデータか手作業の混入。'
        '自由記述で出たら、その行を落としてから記録し直す。'
        '処理したら items を空にして push する。'
        '値そのものはここに書かない（監査結果も公開ファイル）')

    add('mail_leftover_rule', '日次メールに「残っている」と載せるかの判定の自己テストが失敗している',
        sitelib._self_test_seen_before_mail(), 'sitelib.seen_before_mail を直す')
    for _bad in sitelib._self_test_judgment_fields():
        pj_bad.append(f'自己テスト失敗(sitelib._self_test_judgment_fields): {_bad}')
    add('pending_judgment_policy', '要人間判断キューが掲載基準の規則に反している',
        sorted(set(pj_bad)),
        'id は source:キー 形式。proposal(policyへの追記案)を必ず書く。'
        'doNotEscalate=true の類型は積まない。'
        '該当する節があるなら item に policy: <節名> を書くと、この検査が効く')

    # --- 配信用の style.css が原本から作ったものか(2026-11-09) -----------------------
    # style.css は style.src.css からコメントを落として作る。style.css を直接直すと、
    # 次のビルドで黙って消える。直した直後に鳴らす
    _css_drift = []
    try:
        _bc = subprocess.run([sys.executable, rp('scripts', 'build-css.py'), '--check'],
                             capture_output=True, text=True, timeout=60)
        if _bc.returncode != 0:
            _css_drift.append((_bc.stderr or _bc.stdout).strip()[:200] or 'build-css.py --check が失敗')
    except Exception as e:                          # noqa: BLE001
        _css_drift.append(f'build-css.py --check を実行できない: {e}')
    add('css_source_drift', 'style.css が style.src.css から作ったものと違う', _css_drift,
        '直すのは style.src.css。style.css に入れた変更は style.src.css に移し、'
        'python3 scripts/build-css.py を回す')

    # --- 検索の需要と表示の数字の取り込みが止まっていないか(2026-11-09、12-31) ---------
    # search-demand.json は Search Console、traffic.json は GA4 から週1回作る(.github/workflows/search-console.yml)
    _sd, _tr = load_json('search-demand.json', None), load_json('traffic.json', None)   # 無ければ {} が返る
    _sd_stale = []
    for _name, _doc in (('search-demand.json', _sd), ('traffic.json', _tr)):
        try:
            _sd_age = (_dtm.date.fromisoformat(today_jst()) - _dtm.date.fromisoformat((_doc or {}).get('generatedOn') or '')).days
        except ValueError:
            _sd_age = None
        if _sd_age is None or _sd_age > 10:
            _sd_stale.append(f"{_name} の generatedOn={(_doc or {}).get('generatedOn')!r}(10日を超えた)")
    add('search_demand_stale', '検索の需要(Search Console)か表示の数字(GA4)の取り込みが止まっている', _sd_stale,
        'Actions の Search Console の実行ログを見る。401/403 ならサービスアカウントの鍵か、'
        'Search Console と GA4 のユーザー権限を確かめる(docs/search-console.md)')

    # GA4 のタグが外れると、広告の案内の数字も、頁を足した効き目も分からなくなり、後から取り戻せない。
    # 検索から来た人は必ずその頁に着くので、着いた訪問(来た道を問わない)が検索のクリックを大きく下回る種類は数えられていない
    TAG_LOST_MIN, TAG_LOST_RATIO = 50, 0.5      # 28日のクリックがこれ未満の種類は見ない。訪問がクリックのこの割合を割ったら出す
    _tr_types = (_tr or {}).get('pageTypes') or {}
    _tag_lost = []
    for _t, _v in ((_sd or {}).get('pageTypes') or {}).items():
        _c, _n = (_v.get('last28') or {}).get('clicks') or 0, ((_tr_types.get(_t) or {}).get('visits') or [0])[0]
        if _tr_types and _c >= TAG_LOST_MIN and _n < _c * TAG_LOST_RATIO:
            _tag_lost.append(f'{sitelib.PAGE_TYPES.get(_t, _t)}: 検索から{_c}クリック、GA4 の訪問は{_n}')
    add('traffic_tag_lost', '検索から来た人が GA4 に数えられていない頁の種類', _tag_lost,
        'その種類の頁に sitelib.ANALYTICS_HEAD が入っているか、Chrome で開いて google-analytics.com への送信があるかを見る',
        severity='urgent')

    # Google の AI の回答から来た分(2026-12-31。検索から来る人の3割)。口が変わると、ほかの数字は出たままここだけ空になる
    _ai = (_sd or {}).get('ai') or {}
    add('search_ai_missing', 'Google の AI の回答から来た数が取れていない',
        [] if ((_ai.get('total') or {}).get('last28') or {}).get('impressions') else [f"search-demand.json の ai: {_ai.get('error') or '空'}"],
        'search-demand.py の fetch_pages(scope=generativeAi)。API の説明は docs/search-console.md', severity='info')

    # 手直しの輪が回っているか(2026-11-17)。search-demand.json の actions は、by のタスクが直して
    # search-actions.json に書き(週次点検は §6 の 3、毎朝の agave-event-update は §3.1)、約5週後から
    # evaluations で測る。指示が出続けているのにタスクが手を付けない・戻すべき手直しを戻さない、は輪が止まっている
    _sd_d = _sd if isinstance(_sd, dict) else {}
    _sa_items = (load_json('search-actions.json', None) or {}).get('items') or []
    _sa_idle, _sa_worse = [], []
    for _task, _q in sorted((_sd_d.get('queues') or {}).items()):
        if not _q.get('since'):
            continue
        _types = set(_q.get('types') or [])
        _last = max((str(it.get('takenOn') or '') for it in _sa_items if it.get('type') in _types), default='')
        try:
            _idle = (_dtm.date.fromisoformat(today_jst()) - _dtm.date.fromisoformat(max(str(_q['since']), _last))).days
        except ValueError:
            continue
        if _idle > int(_q.get('idleDays') or 14):
            _n = sum(1 for a in _sd_d.get('actions') or [] if a.get('type') in _types)
            _sa_idle.append(f"{_task}: 指示 {_n}件。最後の手直し {_last or 'なし'}(指示が出続けているのは {_q['since']} から)")
    for _ev in _sd_d.get('evaluations') or []:
        if not _ev.get('revert'):
            continue
        try:
            _wd = (_dtm.date.fromisoformat(today_jst())
                   - _dtm.date.fromisoformat(str(_ev.get('worseSince') or today_jst()))).days
        except ValueError:
            _wd = 0
        if _wd > 7:
            _b, _a = _ev.get('before') or {}, _ev.get('after') or {}
            _sa_worse.append(f"{_ev.get('id')} クリック率 {_b.get('ctr')}→{_a.get('ctr')}"
                             f"(悪化と測ったのは {_ev.get('worseSince')}。変更: {_ev.get('change')})")
    add('search_actions_idle', '検索の需要の手直しが止まっている', _sa_idle,
        'site-health-check はプレイブック §6 の 3、agave-event-update は §3.1 の検索の需要を行っていない。'
        'actions を priority 順に直し、scripts/search-demand.py --log で記録する', severity='urgent')
    add('search_action_worse', '悪化と測った頁の文言を戻していない', sorted(_sa_worse),
        '変更を元の文言に戻し、scripts/search-demand.py --revert <id> で記録する(プレイブック §6 の 3)',
        severity='urgent')

    # 検索から来る人が急に減った頁。手直しの判定(約5週)を待たずに、週1回の取り込みで気づく。
    # 耐寒性ガイドは 2026-11-23 の手直しの翌日に1日10人から2人へ落ち、戻したのは 12-27 だった
    add('search_page_drop', '検索から来る人が急に減った頁',
        [f"{d['page']}: 1日{d['before']}→{d['after']}人、平均順位{'→'.join(map(str, d['position']))}"
         f"(サイト全体の来訪は{round(d['site'] * 100)}%)"
         + (f"。この間の手直し: {'、'.join(d['changes'])}" if d.get('changes') else '')
         for d in (load_json(rp('search-demand.json'), {}) or {}).get('drops') or [] if d.get('position')],
        '減り始めた日の前後にその頁の題名・見出し・冒頭が変わっていないか git log で見る。変わっていたら元に戻す。'
        '変わっていなければ noindex・canonical・リンク切れと、Search Console の URL 検査を見る')

    # --- 頁の重さ(2026-11-09) ----------------------------------------------------
    # 一覧の頁はイベントの数に比例して重くなる。即売会タグと年のアーカイブは素の HTML で約1MB、
    # 要素1.4万個まで育っていた(同じハートの SVG を1枚に2〜3個埋めていた分は symbol に寄せて
    # 16%減った)。転送の重さは gzip で、描画とメモリに効く重さは要素の数で見る。
    # 上限を超えたら、頁を分けるか、終わった回の載せ方を変えるかを決める
    PAGE_GZIP_MAX = 150_000
    PAGE_ELEMENTS_MAX = 20_000
    heavy_pages = []
    for _root, _dirs, _files in os.walk(REPO):
        _dirs[:] = [d for d in _dirs if not d.startswith('.')
                    and d not in ('templates', 'staging', 'guides_content', 'scripts', 'node_modules')]
        for _fn in _files:
            if not _fn.endswith('.html'):
                continue
            _fp = os.path.join(_root, _fn)
            try:
                _raw = open(_fp, 'rb').read()
            except OSError:
                continue
            _gz = len(gzip.compress(_raw, 6))
            _el = len(re.findall(rb'<[a-zA-Z]', _raw))
            if _gz > PAGE_GZIP_MAX or _el > PAGE_ELEMENTS_MAX:
                heavy_pages.append(f'{os.path.relpath(_fp, REPO)}: gzip {_gz // 1024}KB / 要素 {_el:,}'
                                   f'(上限 {PAGE_GZIP_MAX // 1024}KB / {PAGE_ELEMENTS_MAX:,})')
    add('page_weight_over', '頁が重すぎる(転送の gzip か要素の数が上限を超えた)', sorted(heavy_pages),
        '一覧の頁なら、年や月で頁を分けるか、終わった回の載せ方を変える。どちらも見た目と導線が変わるので、'
        '案を pending-judgments.json に積んで目崎が決める')

    # --- 手で書く JSON の入れ物の型が崩れていないか(2026-11-09) ------------------
    # 配列のはずの項目に文字列が入ると、読む側の for が1文字ずつ回り、例外も出ずに壊れる。
    # site-health-check が pending-judgments.json の facts を文字列で積み、日次メールの
    # 判断の根拠が「・t ・a ・s ・k …」と1文字1行で届いた。events.json の aliases が文字列なら
    # 照合が1文字ずつになり、別名が効かないまま取りこぼし候補に残る。
    # タスクが手で書くファイルについて、読む側が配列として回す項目の型だけを見る。
    # 道筋の [] は配列の各要素、{} は辞書の各値。項目が無いのは問わない(任意の項目)
    _SHAPES = (
        ('events.json', '[].aliases', str),
        ('events.json', '[].tags', str),
        ('rejected-events.json', 'items', dict),
        ('rejected-events.json', 'items[].aliases', str),
        ('pending-judgments.json', 'items', dict),
        ('pending-judgments.json', 'items[].facts', str),
        ('inquiries-processed.json', 'processed', str),
        ('inquiries-processed.json', 'outcomes', dict),
        ('new-inquiries.json', 'items', None),
        ('new-inquiries.json', 'reviewedHistory', str),
        ('manual-sweeps.json', 'sweeps{}.history', str),
        ('task-runs.json', 'tasks{}.history', str),
        ('scripts/cancel-reviewed.json', 'items', dict),
        ('scripts/image-rejected.json', 'items{}', dict),
        ('scripts/eyecatch-rejected.json', 'items{}', dict),
        ('watch-seeds.json', 'igAccounts', dict),
        ('watch-seeds.json', 'deadHandles', dict),
    )

    def _shape_nodes(node, path, label):
        """道筋をたどって (値, 場所) を返す。途中で型が合わない枝は、その枝を見る別の行に任せる"""
        if not path:
            yield node, label
            return
        m = re.match(r'(\[\]|\{\}|[A-Za-z_]\w*)\.?', path)
        tok, rest = m.group(1), path[m.end():]
        if tok == '[]':
            if isinstance(node, list):
                for i, v in enumerate(node):
                    _n = (v.get('slug') or v.get('id') or v.get('key') or v.get('handle') or i) \
                        if isinstance(v, dict) else i
                    yield from _shape_nodes(v, rest, f'{label}[{_n}]')
        elif tok == '{}':
            if isinstance(node, dict):
                for k, v in node.items():
                    if not k.startswith('_'):
                        yield from _shape_nodes(v, rest, f'{label}.{k}')
        elif isinstance(node, dict) and tok in node:
            yield from _shape_nodes(node[tok], rest, f'{label}.{tok}' if label else tok)

    shape_bad = []
    _shape_docs = {}
    for _f, _path, _elem in _SHAPES:
        if _f not in _shape_docs:
            _shape_docs[_f] = load_json(_f, None)
        if _shape_docs[_f] is None:
            continue
        for _v, _where in _shape_nodes(_shape_docs[_f], _path, ''):
            if not isinstance(_v, list):
                shape_bad.append(f'{_f} {_where}: 配列のはずが {type(_v).__name__}'
                                 f'({str(_v)[:40]!r})')
            elif _elem is not None and any(not isinstance(x, _elem) for x in _v):
                shape_bad.append(f'{_f} {_where}: 要素が {_elem.__name__} でないものを含む')
    add('json_field_shape', '手で書く JSON の配列の項目に別の型が入っている(読む側が1文字ずつ回る)',
        shape_bad,
        '値を配列に直す。文字列1つなら ["…"] にする。どの項目が配列かは audit.py の _SHAPES')

    add('policy_machine_value_unread',
        'listing-policy.json の機械可読な値を読むコードが無い',
        policy_unread,
        'データに規則を書いただけでは規則にならない。読む側を同じコミットで足すか、'
        '機械可読な形をやめて散文にする', severity='info')

    # --- 出力 ---
    # 履歴は結果ファイルより先に読む。metric の急変検査が履歴を必要とし、
    # かつ findings に載せる必要があるため(2026-08-24: add() を書き出しの後に
    # 置いていて audit-results.json に載らなかった)。
    hist_path = rp('audit-history.json')
    try:
        with open(hist_path, encoding='utf-8') as f:
            hist = json.load(f)
    except (OSError, ValueError):
        hist = {'_note': '監査結果の推移。scripts/audit.py が追記する。'
                         '直近90件のみ保持。改善/悪化の判断に使う。', 'runs': []}
    # 履歴のキーは JST。ここだけ date.today() を使っていたため、
    # 06:00 JST 起動の daily(=前日 21:00 UTC)が『前日』のキーで書き、
    # 前日の実行記録を毎朝上書きして消していた
    # (2026-08-27 の記録が、翌朝の daily の値 367件 に置き換わっていた)。
    today_key = today_s
    _prev_runs = [r for r in (hist.get('runs') or []) if r.get('date') != today_key]

    # 0件のものも必ず入れる。0を除外すると「全部消えた」という
    # いちばん重い異常だけが比較対象から外れる(2026-08-24に検証して発覚)。
    _cur_metric = {k: v['count'] for k, v in findings.items()
                   if v.get('severity') == 'metric'}
    # metric の急変だけを拾う。
    # 値そのものは「対応不要」なので毎日メールに並べる意味が無い(2026-08-24に本文から外した)。
    # ただし急に動いたときは異常の唯一の手がかりになる。
    #   例: upcoming_no_image が 72→200 なら画像が一斉に消えている。
    #       thin_archived が急減したらイベントが消えている。
    # 直近7回の中央値と比べ、相対30%以上かつ絶対10件以上動いたときだけ鳴らす。
    # 片方だけの条件だと、小さい値の±1や大きい値の自然増で毎日鳴る。
    _hist = [r for r in _prev_runs if r.get('metric')][-7:]

    # 掲載件数に比例して動く指標は、母数の変化を割り引いてから比べる。
    # 2026-08-27 に取りこぼし52件をまとめて掲載したとき、
    # upcoming_no_image が 72→103 に増えて urgent が鳴った。増えて当然の増え方で、
    # しかも中央値が追いつくまで4日鳴り続ける。意図した掲載で毎回4日鳴る検査は、
    # そのうち中身を見ずに閉じられる。
    _METRIC_SCALES_WITH_EVENTS = {
        'thin_past_with_source', 'thin_archived',
    }
    # 開催予定で画像の無い回は、中央値と母数の換算では読めない(2026-11-05)。
    # 掲載した回はアイキャッチが付くまで必ず画像なしで入り、終わって抜ける回は
    # 画像を持つ回に偏る(アイキャッチは開催日の近い回から付く)。開催予定の件数は
    # この2つを1つの数に混ぜるので、どう換算しても片方に引きずられる。
    # 換算は 08-28(全件で比例)・09-01(開催予定で比例)・10-10(増えた分は足し算)と
    # 3回直したが、11-05 に17件を足した日に「直近中央値 64 → 79(換算 60)」で鳴った。
    # 前の週末に画像付きの回がまとめて終わって開催予定が 214→177 に減っており、
    # 中央値(206)より少ない開催予定(194)を比例で縮めた換算になった。
    # 足した回は addedDate で数えられるので、推し量らずに実数で引く(下の節)。
    # eyecatch_backlog は同じ集合(_up_noimg)なので1行にまとめる。先頭の名前で出す
    _METRIC_BY_ADDITIONS = ('upcoming_no_image', 'eyecatch_backlog')
    # その指標が「異常を示す向き」。反対向きの動きは、
    # その指標を足した理由からして異常の証拠にならない。
    _METRIC_ALARM_DIR = {'events_with_image': -1}

    # 暦だけで動く指標は、ここでは判定できない。
    # upcoming_with_image は「増えたら正常・減ったら消失」という前提で
    # 2026-08-24 に -1 を与えていたが、開催予定という母集団そのものが
    # 毎日縮むので、画像が1枚も失われなくても減り続ける(2026-09-01に判明)。
    # 統計で当てるのをやめ、消失は event_image_lost が全件の実数で見る。
    # ongoing_events も暦で決まる(2026-10-12)。その日に会期が掛かっている回の数は、
    # 平日か土日か、連休の何日目か、季節の繁閑で決まり、データの壊れ方を映さない。
    # 09-06(平日と土日)・09-21/22(祝日を平日に数えた)・10-12 と3回、暦が原因の誤検知を出した。
    # 10-12 は3連休の最終日(スポーツの日)で、土日の多い休日の中央値 20 を、遠い先の回を
    # まとめて足して膨らんだ開催予定(177→248)で換算して 28 とし、実数 17 を「急減」と読んだ。
    # 1日だけの回は土日に寄るので、祝日の月曜は土日より少ないのが平常(09-21〜23 も 17/17/10)。
    # 祝日を別区分にすると標本が3回に満たず判定できないうえ、土日だけの基準では
    # 10-03(土・11件)が新たに鳴る(audit-history の50回で再現)。
    # 会期と status の食い違いは status_date_mismatch、回の消失は event_set_shrunk が実数で見ている
    _METRIC_NO_ALARM = {'upcoming_with_image', 'ongoing_events'}

    # 週の曜日で必ず上下する指標は、直近7回の中央値と比べてはいけない。
    # 直近7回は平日5・土日2で必ず平日に寄るので、土日の値は平日の基準と比べられ、
    # **正常な週末のたびに鳴る**(2026-09-06 に発覚)。
    # 実測(08-24〜09-06): ongoing_events は平日の中央値 1.5 に対し土日は 9.5 で6倍。
    # 一日だけのイベントは土日に集中するので、これは暦がそうさせているだけで異常ではない。
    # 開催予定の件数での割り引き(2026-11-05 に廃止)でも吸収できなかった。
    # 開催予定は 132→148 とほぼ動いていないのに開催中だけが 1→15 になる量だから。
    # 対処: 同じ曜日区分(平日/土日)の履歴だけで基準を作る。窓は28回に広げる
    # (直近7回では土日が2回しか入らず、基準を作れるだけの標本が集まらない)。
    # 標本が3回に満たないうちは判定しない。混ぜた基準に戻すと元の誤検知に戻る。
    # ongoing_events は 2026-10-12 に _METRIC_NO_ALARM へ移した(上)。仕組みは次の指標のために残す
    _METRIC_WEEKLY_CYCLE = set()

    import datetime as _dtw   # 上の _dt に依存させない(この節だけで完結させる)

    # 「土日」は休日の意味で、祝日も含める(2026-10-03)。曜日だけで分けると
    # 09-21・09-22(シルバーウィーク)の開催中 17件が平日の基準(中央値2)と比べられ、
    # metric_moved が2日続けて誤検知した。祝日は sitelib.is_rest_day が単一情報源。
    def _is_weekend(_ds):
        try:
            return sitelib.is_rest_day(_dtw.date.fromisoformat(str(_ds)))
        except ValueError:
            return None

    def _date_of(_ds):
        try:
            return _dtw.date.fromisoformat(str(_ds))
        except (ValueError, TypeError):
            return None

    _today_weekend = _is_weekend(today_s)
    # 曜日区分ごとの基準を作るための広い窓。7回では土日が2回しか入らない
    _hist_wide = [r for r in _prev_runs if r.get('metric')][-28:]

    _ev_now = len(events)
    _up_now = sum(1 for e in events if is_upcoming(e))

    # 参考値どうしの整合。**同じ母集団を2つに割った値は、足すと母数に戻る。**
    # 戻らないなら、割った側と母数側が別の定義で数えている。
    # 2026-09-16 実測: upcoming_with_image 116 + upcoming_no_image 56 = 172 に対し
    # 母数 upcoming は 171。分割側が `status == 'upcoming'` を素で書いており、
    # 中止の回(collect-plants-2026-09 / eventStatus=cancelled)を開催予定に数えていた。
    # このずれは5日ぶんの履歴すべてに出ていたが、**どの検査も1件も鳴らさなかった。**
    # 個々の値は妥当な大きさで、metric_moved は前日との差しか見ないので、
    # 定義の食い違いは「毎日同じだけずれている」という形で完全に静かに在り続ける。
    # 検査は値の動きではなく、値どうしが満たすべき等式を見る。
    # 母数は sitelib.is_upcoming(単一情報源)で数え直したものを使う。
    _METRIC_PARTITIONS = [
        ('upcoming', _up_now, ('upcoming_with_image', 'upcoming_no_image')),
    ]
    _part_bad = []
    for _whole_name, _whole, _parts in _METRIC_PARTITIONS:
        if any(_p not in findings for _p in _parts):
            continue        # 検査を消したときに巻き込んで鳴らさない
        _sum = sum(findings[_p]['count'] for _p in _parts)
        if _sum != _whole:
            _part_bad.append(
                f"{_whole_name}={_whole} だが "
                + ' + '.join(f"{_p}={findings[_p]['count']}" for _p in _parts)
                + f" = {_sum}({_sum - _whole:+d})")
    add('metric_partition_mismatch', '母集団を分けた参考値の和が母数と合わない',
        _part_bad,
        '分割側と母数側が別の定義で数えている。開催予定は sitelib.is_upcoming が'
        '単一情報源で、中止・延期の回を外す。`status == \'upcoming\'` を素で書くと'
        '中止の回が混ざる',
        severity='urgent')

    metric_moves = []
    # 画像の無い開催予定は、前回の監査からの増分を実数で割り引いて読む(2026-11-05)。
    # 前回 = 前の日の最後の監査。掲載や画像の取り外しの push はその日のうちに
    # 監査を回す(daily / sync-events)ので、前回の値には前回の日付までのぶんが入っている。
    # 引くのは、addedDate が前回の日付より後の回(新しく掲載した)と、それ以前からある回で
    # 前回より後に人が画像を外した回(scripts/image-rejected.json)。
    # 残った増加は、掲載でも人の判断でもないのに画像の無い開催予定が増えたこと
    # (画像の消失・終わった回が日付の更新で開催予定に戻った 等)。
    # audit-history の72回(08-25〜11-05)を当時の events.json で照合して、鳴る回は0
    # (旧方式は 11-05 に鳴った)。残った増加の最大は +13 で、翌朝の値が前日に
    # 上書きされていた頃(08-27)の記録の食い違いだった。
    # 画像の消失そのものは event_image_lost が全件の実数で見ている。
    _k0 = _METRIC_BY_ADDITIONS[0]
    _prev_add = next((r for r in reversed(_prev_runs)
                      if isinstance((r.get('metric') or {}).get(_k0), int)
                      and r.get('date')), None)
    if _k0 in _cur_metric and _prev_add:
        _pd = str(_prev_add['date'])
        _pv = _prev_add['metric'][_k0]
        _v = _cur_metric[_k0]
        _added = sum(1 for e in _up_noimg if str(e.get('addedDate') or '') > _pd)
        _rej = sitelib.rejected_images()
        _unhooked = sum(
            1 for e in _up_noimg
            if str(e.get('addedDate') or '') <= _pd
            and any(str(r.get('on') or '') > _pd for r in _rej.get(e.get('slug'), [])))
        _delta = _v - _pv - _added - _unhooked
        if _delta >= 10 and _delta / max(_pv, 1) >= 0.30:
            metric_moves.append(
                f'{_k0}(eyecatch_backlog も同じ): 前回({_pd}) {_pv} → {_v}'
                f'（新しく掲載した{_added}件・画像を外した{_unhooked}件を除いて {_delta:+d}）')
    for _k, _v in _cur_metric.items():
        # そのキーを実際に持っている履歴だけで基準を作る。
        # 欠けている履歴を0とみなすと、検査を追加した初日に必ず誤検知する
        # (2026-08-24: upcoming_with_image を足した日に「0→13」で鳴った)。
        if _k in _METRIC_NO_ALARM:
            continue        # 暦で動くので急変を異常と読めない
        if _k in _METRIC_BY_ADDITIONS:
            continue        # 上の節で実数で読んだ
        if _k in _METRIC_WEEKLY_CYCLE:
            if _today_weekend is None:
                continue    # 今日の曜日が読めない。当てずっぽうで比べない
            _rows = [r for r in _hist_wide if _k in r.get('metric', {})
                     and _is_weekend(r.get('date')) is _today_weekend]
        else:
            _rows = [r for r in _hist if _k in r.get('metric', {})]
        if len(_rows) < 3:
            continue        # 基準を作れるだけの履歴がまだ無い
        _series = sorted(r['metric'][_k] for r in _rows)
        _base = _series[len(_series) // 2]
        _scaled = _base
        if _k in _METRIC_SCALES_WITH_EVENTS:
            # 中央値を取った回と同じ並びで母数の中央値も取る。
            _ds = sorted(r.get('events') or 0 for r in _rows)
            _d_base = _ds[len(_ds) // 2]
            if _d_base > 0 and _ev_now > 0:
                _scaled = _base * _ev_now / _d_base
        _delta = _v - _scaled
        _dir = _METRIC_ALARM_DIR.get(_k, 0)
        if _dir and (_delta > 0) != (_dir > 0):
            continue        # 異常を示さない向きの動き
        _note = '' if _scaled == _base else f'（掲載{_ev_now}件で換算 {_scaled:.0f}）'
        if _scaled > 0 and abs(_delta) >= 10 and abs(_delta) / _scaled >= 0.30:
            metric_moves.append(
                f'{_k}: 直近中央値 {_base} → {_v}{_note}（{_delta:+.0f}）')
        elif _scaled == 0 and _v >= 10:
            metric_moves.append(f'{_k}: ずっと0だったものが {_v} に増えた')
    # イベントが黙って消えていないか。
    # events.json が正なので、消えれば詳細ページも sitemap もカードも
    # 一緒に消え、整合検査は全部通る。「全部揃って無くなる」は
    # どの検査にも引っかからない唯一の壊れ方で、2026-08-28 まで見る側が無かった。
    # 削除は方針(contradictoryData)に沿った意図的なもので、履歴19回で最大1件。
    # 3件以上まとめて減ったら、意図した削除かどうかを人が見る。
    _shrunk = []
    _prev_row = next((r for r in reversed(_prev_runs) if isinstance(r.get('events'), int)), None)
    _prev_ev = _prev_row.get('events') if _prev_row else None
    # 掲載の取り下げを求めた主催の回をまとめて消したぶんは差し引く(2026-11-30)。
    # listing-policy.organizerOptOut の名簿に、消した日(since)と件数(removed)を書いてある
    _optout_removed = sum(int(o.get('removed') or 0) for o in sitelib.optout_organizers()
                          if _prev_row and str(o.get('since') or '') > str(_prev_row.get('date') or ''))
    if _prev_ev and _prev_ev - len(events) - _optout_removed >= 3:
        _shrunk.append(f'掲載イベントが {_prev_ev} → {len(events)} 件に減った'
                       f'（{len(events) - _prev_ev:+d}'
                       + (f'。取り下げた主催の {_optout_removed} 件を除いても減っている' if _optout_removed else '')
                       + '）')
    # imageUrl の消失を実数で見る。
    # metric_moved は「相対30%以上かつ絶対10件以上」でしか鳴らないので、
    # 母数が小さいと全滅しても届かない(2026-09-01 の upcoming_with_image は30。
    # 10月には4まで落ちるので、その頃には全部消えても絶対10件に届かない)。
    # events_with_image は暦では動かないから、前回との差をそのまま読める。
    # イベントごと消えたぶんだけは差し引く(それは event_set_shrunk の担当)。
    _img_lost = []
    _prev_img_row = next((r for r in reversed(_prev_runs)
                          if isinstance((r.get('metric') or {}).get(
                              'events_with_image'), int)), None)
    if _prev_img_row:
        _prev_img = _prev_img_row['metric']['events_with_image']
        _now_img = _cur_metric.get('events_with_image', 0)
        _removed = max(0, (_prev_img_row.get('events') or 0) - len(events))
        # 中止にした回は告知画像に差し替わるので imageUrl を外す。
        # これを消失として数えると、中止を記録するたびに鳴る
        _cancelled_now = sum(1 for e in events if is_cancelled(e))
        # 人が外した画像(scripts/image-rejected.json)も消失ではない(2026-09-29)。
        # 前回の監査より後に外し、今も imageUrl が空の回だけ差し引く
        _by_slug = {e.get('slug'): e for e in events}
        _unhooked = sum(
            1 for _sl, _rs in sitelib.rejected_images().items()
            if any((r.get('on') or '') > (_prev_img_row.get('date') or '') for r in _rs)
            and _sl in _by_slug and not _by_slug[_sl].get('imageUrl'))
        _drop = _prev_img - _now_img - _removed - _cancelled_now - _unhooked
        if _drop > 0:
            _img_lost.append(
                f"imageUrl のある回が {_prev_img} → {_now_img} 件"
                f"（{_prev_img_row.get('date')} 比、イベント削除ぶん{_removed}件を"
                f"差し引いて {_drop}件が消失）")
    add('event_image_lost', 'imageUrlが消えている', _img_lost,
        'サイトロゴ等を意図して消した回はこれで正しい(1日だけ鳴る)。'
        '心当たりが無ければ git diff HEAD~1 -- events.json で imageUrl を見る。'
        'カード・og:image・twitter:image・JSON-LD・sitemap の5箇所が同時に落ちる')

    add('event_set_shrunk', 'イベントがまとめて消えている', _shrunk,
        '意図した削除なら対処不要。心当たりが無ければ events.json の直前の版と'
        '差分を取る（git diff HEAD~1 -- events.json）。'
        '生成物は events.json から作り直されるので、消えたことは他の検査に出ない')

    add('metric_moved', '参考値が急に動いた(異常の可能性)', sorted(metric_moves),
        '値そのものは対応不要だが、この動き方は異常の手がかりになる。'
        '項目に出た内訳を見て、想定できる増減かを確かめる(プレイブック §3.12)。upcoming_no_image は新規掲載と外した画像を引いた残りで鳴るので、'
        'addedDate が前回より前で画像の無い開催予定を git diff で探す。画像の消失なら event_image_lost も鳴り、'
        '鳴らなければ日付の更新で戻った回', severity='urgent')

    # 週の曜日で上下する指標が、曜日を無視した基準で比べられていないか。
    # 直近7回の中央値は平日5・土日2で必ず平日に寄るので、週の周期を持つ指標を
    # そのまま当てると**正常な週末のたびに metric_moved が鳴る**。
    # 2026-09-06 に ongoing_events で実際に起きた(平日中央値1.5 / 土日中央値9.5)。
    # 気づいたのは人がカレンダーを見たからで、repo 側に見る者は居なかった。
    # 「同じ問題が二度と黙って通らないようにする」ため、
    # 指標が週の周期を持ったこと自体を検出する。
    # ここに出たら _METRIC_WEEKLY_CYCLE に足す(曜日区分ごとの基準に切り替わる)か、
    # 暦だけで動いて異常を読めないなら _METRIC_NO_ALARM に足す。
    # 平日・土日それぞれ3回以上の標本があるときだけ判定する。
    # 判定に使うのは自分の値の履歴だけなので、母数の割り引きとは独立。
    # **平日と土日の中央値をそのまま比べてはいけない(2026-09-14 是正)。**
    # 標本の途中で水準が一段上がる指標(単調増加・一括取り込み)では、
    # 平日と土日が時間軸上で別の位置に散らばるため、中央値の差が
    # 「週の周期」ではなく「途中の段差」を測ってしまう。
    # 実例: events_with_image は 09-08 の画像一括取り込みで 67→142 に上がり、
    # 平日中央値 67 / 土日中央値 149 と出て urgent が1件鳴った。
    # 値は単調増加で曜日とは無関係であり、誤検知だった。
    # そこで**各土日の値を、その前後3日の平日の中央値と比べる**(局所差)。
    # 段差は前後で打ち消し合うので消え、曜日による上下だけが残る。
    def _local_wd_median(_series, _date, _win=3):
        _d0 = _date_of(_date)
        if _d0 is None:
            return None
        _near = [v for (_ds, v) in _series
                 if _is_weekend(_ds) is False
                 and _date_of(_ds) is not None
                 and abs((_date_of(_ds) - _d0).days) <= _win]
        if not _near:
            return None
        return sorted(_near)[len(_near) // 2]

    _cycle_unmodeled = []
    for _k in sorted(set(_cur_metric) | {k for r in _hist_wide
                                         for k in (r.get('metric') or {})}):
        if _k in _METRIC_WEEKLY_CYCLE or _k in _METRIC_NO_ALARM:
            continue
        if _k in _METRIC_BY_ADDITIONS:
            continue        # 中央値と比べないので、曜日の偏りが基準に入らない
        _series = [(r.get('date'), r['metric'][_k]) for r in _hist_wide
                   if _k in (r.get('metric') or {})]
        _wd = [v for (_ds, v) in _series if _is_weekend(_ds) is False]
        _we = [(_ds, v) for (_ds, v) in _series if _is_weekend(_ds) is True]
        if len(_wd) < 3 or len(_we) < 3:
            continue        # 片側の標本が足りない。周期の有無を言えない
        _diffs = []
        for (_ds, v) in _we:
            _base = _local_wd_median(_series, _ds)
            if _base is not None:
                _diffs.append((v - _base, _base))
        if len(_diffs) < 3:
            continue        # 前後に平日が無い土日ばかりで、段差を差し引けない
        _sorted = sorted(_diffs, key=lambda t: t[0])
        _eff, _ref = _sorted[len(_sorted) // 2]
        _gap = abs(_eff)
        _ref = max(abs(_ref), 1)
        # 絶対5件以上かつ相対30%以上の差。片方だけだと小さい値の±1で鳴る
        if _gap >= 5 and _gap / _ref >= 0.30:
            _mwd = sorted(_wd)[len(_wd) // 2]
            _mwe = sorted([v for (_ds, v) in _we])[len(_we) // 2]
            _cycle_unmodeled.append(
                f'{_k}: 土日は前後の平日より中央で {_eff:+d} (n={len(_diffs)}) '
                f'— 週の周期がある(平日中央値 {_mwd} / 土日中央値 {_mwe})')
    add('metric_weekly_cycle_unmodeled',
        '参考値が曜日で上下するのに曜日を無視した基準で比べている',
        _cycle_unmodeled,
        'このままだと正常な週末のたびに metric_moved が鳴り、'
        'そのうち中身を見ずに閉じられる。audit.py の _METRIC_WEEKLY_CYCLE に足して'
        '曜日区分ごとの基準にするか、暦だけで動いて異常を読めないなら '
        '_METRIC_NO_ALARM に足す', severity='urgent')


    total = sum(v['count'] for k, v in findings.items()
                if k not in ('workflow_secrets',))
    with open(rp('audit-results.json'), 'w', encoding='utf-8') as f:
        json.dump({'total': total, 'findings': findings}, f, ensure_ascii=False, indent=2)
        f.write('\n')

    # 推移を残す。1回の値だけでは改善か悪化かが判断できない。
    entry = {'date': today_key,
             'urgent': {k: v['count'] for k, v in findings.items()
                        if v.get('severity', 'urgent') == 'urgent' and v['count']},
             'info': {k: v['count'] for k, v in findings.items()
                      if v.get('severity') == 'info' and v['count']},
             'metric': {k: v['count'] for k, v in findings.items()
                        if v.get('severity') == 'metric'},
             'events': len(events),
             'upcoming': _up_now}
    runs = list(_prev_runs)
    runs.append(entry)
    hist['runs'] = runs[-90:]
    # urgent がいつの監査から続けて出ているか。日次メールは、朝のタスクが見る前に出た項目を
    # 「直せずに残っている」と書かないためにこれを見る(build-health-mail.py)
    _since = hist.get('since') or {}
    _seen_at = sitelib.now_jst().isoformat(timespec='seconds')
    hist['since'] = {k: _since.get(k) or _seen_at for k in entry['urgent']}
    with open(hist_path, 'w', encoding='utf-8') as f:
        json.dump(hist, f, ensure_ascii=False, indent=1)
        f.write('\n')

    # 前回との差分を出す
    prev = runs[-2] if len(runs) >= 2 else None
    if prev:
        cur_u, prev_u = entry['urgent'], prev.get('urgent', {})
        worse = [f'{k} {prev_u.get(k, 0)}→{v}' for k, v in cur_u.items()
                 if v > prev_u.get(k, 0)]
        fixed = [k for k in prev_u if k not in cur_u]
        if worse:
            print('  ⚠ 悪化: ' + ', '.join(worse))
        if fixed:
            print('  ✔ 解消: ' + ', '.join(fixed))

    # ⚠ は直す項目。[ ] は log-fix.py の --kind。直し方は出た項目の分だけ、ここで読めるようにする
    # (手順書に全項目の表を置くと、毎朝全部を読むことになる)。metric は観測値なので ⚠ を付けない
    print(f'=== 監査結果: 検出 {total}件 ===')
    for k, v in findings.items():
        metric = v.get('severity') == 'metric'
        mark = '  ' if v['count'] == 0 else '・ ' if metric else '⚠ '
        print(f"{mark}{v['title']}: {v['count']}" + (f' [{k}]' if v['count'] and not metric else ''))
        if v['count'] and k != 'workflow_secrets':
            for it in v['items'][:6]:
                print(f'      - {it}')
            if v['count'] > 6:
                print(f'      … 他{v["count"] - 6}件')
            if v.get('note') and not metric:
                print(f"      直し方: {v['note']}")
        elif k == 'workflow_secrets':
            print('      ' + ', '.join(v['items']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
