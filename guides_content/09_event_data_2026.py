"""データで見る植物イベント — events.json からビルド時に集計する。文中の数もすべてここで数える。

見出しには数を入れない(見出しの id が変わると、検索結果に出る見出しへのリンクが切れる)。
年が終わったら日付を書かない。毎日「今日時点」と書くと、中身が変わらないのに毎日更新になる。"""
import json
import os
import re
from collections import Counter
from datetime import date, timedelta

import sitelib

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(_ROOT, 'events.json'), encoding='utf-8') as _f:
    _EVS = json.load(_f)

_Y = 2026
_today = sitelib.today_jst()
_closed = _today > f'{_Y}-12-31'
_all = [e for e in _EVS if (e.get('date') or '').startswith(str(_Y))]
_off = [e for e in _all if sitelib.is_cancelled(e)]
_yr = [e for e in _all if not sitelib.is_cancelled(e)]
_N = len(_all)


def _span(e):
    return date.fromisoformat(e['date']), date.fromisoformat(e.get('dateEnd') or e['date'])


def _pct(n, of):
    return round(100 * n / of) if of else 0


def _bars(pairs, unit='件'):
    return '\n'.join(f'%% {label} | {n} | {n}{unit}' for label, n in pairs)


# 月
_by_m = Counter(_span(e)[0].month for e in _yr)
_peak_m = max(_by_m, key=_by_m.get)
_early = sum(_by_m[m] for m in (1, 2, 3))

# 都道府県と地方
_by_p = Counter(e['prefecture'] for e in _yr if e.get('prefecture'))
_by_r = Counter(e['region'] for e in _yr if e.get('region'))
_top_r = _by_r.most_common(1)[0]
_pref_rows = [(f'[{p}](/pref/{sitelib.pref_slug(p)}/)', n) for p, n in _by_p.most_common(10)]

# 曜日と会期
_days = Counter()
_weekend = 0
_we = Counter()      # 土曜の日付 → その週末に開いていた回の数
for _e in _yr:
    _s, _t = _span(_e)
    _n = (_t - _s).days + 1
    _days[min(_n, 3)] += 1
    _sats = {d - timedelta(days=d.weekday() - 5) for d in (_s + timedelta(days=i) for i in range(_n)) if d.weekday() >= 5}
    _weekend += bool(_sats)
    _we.update(_sats)
# 主催者の告知を毎日読むようにした9月下旬より後の、年内の週末
_weeks = [(d, _we[d]) for d in sorted(_we) if date(_Y, 10, 10) <= d <= date(_Y, 12, 26)]
_avg = round(sum(n for _, n in _weeks) / len(_weeks))
_lo, _hi = min(n for _, n in _weeks), max(n for _, n in _weeks)
_week_rows = [(sitelib.span_ja(d.isoformat(), (d + timedelta(days=1)).isoformat(), year=False), n) for d, n in _weeks]
_top_week = max(_weeks, key=lambda x: x[1])[0]

# 開始時刻
_hour = Counter()
for _e in _yr:
    _m = re.search(r'(\d{1,2}):\d{2}', _e.get('time') or '')
    if _m:
        _hour[int(_m.group(1))] += 1
_h_all = sum(_hour.values())
_h10 = sum(n for h, n in _hour.items() if h <= 10)
_hour_rows = [('9時台まで', sum(n for h, n in _hour.items() if h <= 9)), ('10時台', _hour[10]), ('11時台', _hour[11]),
              ('12時台', _hour[12]), ('13時以降', sum(n for h, n in _hour.items() if h >= 13))]

# 入場料
_adm = [e['admission'] for e in _yr if (e.get('admission') or '').strip()]
_free = [a for a in _adm if '無料' in a]

# 形式
_kinds = [(t, sum(1 for e in _yr if t in (e.get('tags') or []))) for t in ('即売会', 'マルシェ', '大型', '展示会')]

# 繰り返し
_series = Counter()
for _e in _all:
    _k = sitelib.normalize_series_name(_e.get('name'))
    if len(_k) >= 4:
        _series[_k] += 1
_n_series = sum(1 for n in _series.values() if n >= 2)

# 中止と日程変更
_moved = sum(1 for e in _yr if e.get('eventStatus') == 'rescheduled')
_off_rows = '\n'.join(f"- {_span(e)[0].month}月{_span(e)[0].day}日 [{e['name']}](/events/{e['slug']}.html)"
                      for e in sorted(_off, key=lambda e: e['date']))

_when = (f'{_Y}年に開かれた回として掲載したのは' if _closed
         else f'{_Y}年に開かれる回として掲載したのは、{int(_today[5:7])}月{int(_today[8:10])}日の時点で')
_where = '47都道府県のすべてで' if len(_by_p) == 47 else f'{len(_by_p)}の都道府県で'

META = {
    'slug': 'event-data-2026',
    'title': f'データで見る{_Y}年の植物イベント: 開催数・地域・入場料の傾向',
    'description': f'当サイトに掲載した{_Y}年のアガベ・塊根植物・多肉植物イベント{_N}件を集計しました。月別と週末ごとの件数、都道府県、開始時刻、入場料、会期、中止の件数が分かります。',
    'keywords': f'植物イベント,{_Y},統計,開催数,アガベ,即売会,データ',
    'category': 'イベント',
    'read_min': 5,
    'basis': 'アガベイベントナビに掲載したイベントのデータを集計しました。',
    'lead': f'当サイトに掲載した{_Y}年開催の植物イベント{_N}件を集計しました。いつ、どこで、何時から、いくらで開かれているのかを数で確かめられます。',
}
RELATED = [
    (f'{_Y}年の植物イベント一覧', f'/archive/{_Y}/'),
    ('開催予定のイベント一覧', '/'),
    ('今月のイベント', '/this-month/'),
    ('植物イベントの種類と選び方', '/guides/event-types-guide.html'),
]
CONTENT = f"""
## 掲載したイベント

{_when}**{_N}件**です。{_where}開かれています。

- 10月中旬から年末までは、週末ごとに平均**{_avg}件**
- 10時台までに始まる回が**{_pct(_h10, _h_all)}%**
- 入場料を告知していた回の**{_pct(len(_free), len(_adm))}%**が入場無料
- 1日だけの回が**{_pct(_days[1], len(_yr))}%**

このうち{len(_off)}件は中止になりました。以下は、中止を除いた{len(_yr)}件の集計です。

対象は、アガベ・塊根植物・多肉植物・ビザールプランツが主役の即売会、マルシェ、展示会です。園芸全般のフェアやクラフト市は、原則として入れていません([掲載の基準](/about.html))。

## 月別の開催数

{_bars([(f'{m}月', _by_m[m]) for m in range(1, 13)])}

件数がもっとも多いのは{_peak_m}月です。ただし、月どうしの単純な比較はできません。掲載を始めたのは3月下旬で、1月から3月に開かれた回は{_early}件しか入っていません。主催者の Instagram を毎日読むようにした9月下旬より前の月も、実際より少なく出ています。

## 週末ごとの開催数

{_bars(_week_rows)}

漏れが少なくなった10月中旬から年末までで見ると、土日に開いている回は週末ごとに{_lo}件から{_hi}件、平均で**{_avg}件**です。もっとも重なったのは{_top_week.month}月{_top_week.day}日の週末でした。行ける範囲の回は[今週末の一覧](/this-weekend/)と[カレンダー](/calendar.html)で探せます。

## 地域分布

{_bars(_pref_rows)}

多い順に10都道府県を並べました。地方別では{_top_r[0]}が{_top_r[1]}件で、全体の{_pct(_top_r[1], len(_yr))}%です。残りの都道府県は[都道府県別の一覧](/pref/)から見られます。

## 開催曜日と会期

- 土日のどちらかに開いている回: **{_pct(_weekend, len(_yr))}%**
- 1日だけの回: **{_days[1]}件({_pct(_days[1], len(_yr))}%)**
- 2日間の回: **{_days[2]}件({_pct(_days[2], len(_yr))}%)**
- 3日以上の回: **{_days[3]}件({_pct(_days[3], len(_yr))}%)**

3日以上の回は、商業施設や園芸店でのポップアップと、植物園の展示が中心です。

## 開始時刻

{_bars(_hour_rows)}

開始時刻が分かる{_h_all}件の内訳です。10時台までに始まる回が{_pct(_h10, _h_all)}%を占めます。

## 入場料

主催者が入場料を告知していた{len(_adm)}件のうち、**{_pct(len(_free), len(_adm))}%が入場無料**でした。有料の回は、500円のところと、1,000円から2,500円のところに分かれます。植物園や動物園の中で開かれる回は、催しが無料でも入園料がかかります。

一般入場が無料でも、開場前に入れる先行入場だけ有料にしている回があります。

## 形式別の内訳

{_bars(_kinds)}

1つの回が2つの形式に当たることがあります。形式ごとの違いは[植物イベントの種類と選び方](/guides/event-types-guide.html)にまとめています。

## 繰り返し開かれるイベント

同じ名前の催しが2回以上載っているものは**{_n_series}シリーズ**あります。回の頁の「このイベントの開催履歴・関連回」に、前の回と次の回が並びます。

## 中止と日程変更

掲載した{_N}件のうち、中止になったのは{len(_off)}件、日程が変わったのは{_moved}件です。中止になった回の頁は消さずに残し、中止と書いています。

{_off_rows}

## この集計について

- 数えたのは当サイトに掲載した回で、日本全国のすべてのイベントではありません
- 数はイベントのデータから自動で数え直しています。データは [CSV](/events.csv) と [JSON](/events.json) でも公開しています
"""
