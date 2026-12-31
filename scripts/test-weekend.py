#!/usr/bin/env python3
"""test-weekend.py — 今週末・来週末の範囲(sitelib.weekend_blocks)、季節の一覧の期間、題名の年、直近の回の検算。

週末は土日と、それに続く祝日のひとまとまり。トップの日程チップ、/this-weekend/、
日次メール、Instagram の週末投稿が同じ関数を読むので、ここが崩れると全部が同時にずれる。
日曜・連休の最終日・祝日の金曜・大型連休を、暦で確かめた答えと突き合わせる。

    python3 scripts/test-weekend.py
"""
import importlib.util
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402

# 今日 → (今週末, 来週末)
WEEKEND_CASES = {
    '2026-11-16': (('2026-11-21', '2026-11-23'), ('2026-11-28', '2026-11-29')),  # 月曜。次の週末は勤労感謝の日まで
    '2026-11-22': (('2026-11-21', '2026-11-23'), ('2026-11-28', '2026-11-29')),  # 日曜はその週末
    '2026-11-23': (('2026-11-21', '2026-11-23'), ('2026-11-28', '2026-11-29')),  # 連休の最終日もその週末
    '2026-11-24': (('2026-11-28', '2026-11-29'), ('2026-12-05', '2026-12-06')),
    '2026-12-31': (('2027-01-01', '2027-01-03'), ('2027-01-09', '2027-01-11')),  # 元日(金)から。成人の日まで
    '2027-04-26': (('2027-05-01', '2027-05-05'), ('2027-05-08', '2027-05-09')),  # 4/29(木)だけの祝日は週末にしない
    '2026-09-18': (('2026-09-19', '2026-09-23'), ('2026-09-26', '2026-09-27')),  # 国民の休日を挟む5連休
}

WEEKEND_LABELS = {
    ('2026-11-21', '2026-11-23', False): '11/21-23',
    ('2026-11-21', '2026-11-23', True): '11/21(土)〜23(月・祝)',
    ('2026-11-28', '2026-11-29', True): '11/28(土)・29(日)',
    ('2027-01-01', '2027-01-03', True): '1/1(金・祝)〜3(日)',
    ('2026-12-26', '2027-01-03', False): '12/26-1/3',
}

# 季節の一覧(/season/)の期間。連休は続く土日祝まで広げる
SEASON_SPANS = {
    ('hatsuuri', 2027): ('2026-12-26', '2027-01-31'),
    ('golden-week', 2026): ('2026-04-29', '2026-05-06'),   # 5/6 は振替休日
    ('golden-week', 2027): ('2027-04-29', '2027-05-05'),
    ('golden-week', 2028): ('2028-04-29', '2028-05-07'),   # 5/5(金)に土日が続く
    ('silver-week', 2026): ('2026-09-19', '2026-09-23'),
    ('silver-week', 2027): ('2027-09-18', '2027-09-23'),
}


def _ev(d, **k):
    return {'slug': d, 'name': 'x', 'date': d, 'dateEnd': d, **k}


# (今日, 回, 期待する年)。予定の無い頁が、年の明けた日に新しい年だけを名乗らないこと
YEAR_LABELS = [
    ('2026-12-30', [_ev('2026-11-08')], '2026'),
    ('2027-01-01', [_ev('2026-11-08')], '2026-2027'),
    ('2027-01-01', [_ev('2026-11-08'), _ev('2026-12-01', eventStatus='cancelled')], '2026-2027'),
    ('2026-12-30', [_ev('2026-11-08'), _ev('2027-02-01')], '2026-2027'),
    ('2027-01-05', [_ev('2026-11-08'), _ev('2027-02-01')], '2027'),
    ('2027-01-05', [], '2027'),
]

_GW = [_ev(f'2027-05-0{i}') for i in range(1, 6)]
# (今日, 回, 頁を出す季節の年)。5件に届かない季節は頁を作らず、終わった季節は次の年の回がそろうまで残す
SEASON_PICKS = [
    ('2027-03-01', _GW, {'golden-week': 2027}),
    ('2027-05-10', _GW, {'golden-week': 2027}),
    ('2027-03-01', _GW[:4], {}),
    ('2028-04-01', _GW + [_ev(f'2028-05-0{i}') for i in range(1, 6)], {'golden-week': 2028}),
]


def _landing():
    """generate-landing-pages.py(名前にハイフンがあるので import 文では読めない)"""
    if 'landing' not in sys.modules:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'generate-landing-pages.py')
        spec = importlib.util.spec_from_file_location('landing', path)
        sys.modules['landing'] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules['landing'])
    return sys.modules['landing']


# 一覧の冒頭に出す「直近の回」。開催の当日に、きょうの回を抜かさない
_A = _ev('2027-01-01', name='A')
_B = _ev('2027-01-01', dateEnd='2027-01-02', name='B')
_C = _ev('2027-01-03', dateEnd='2027-01-04', name='C')
_LONG = _ev('2026-12-01', dateEnd='2027-01-31', name='長')
NEXT_FACTS = [
    ('2026-12-31', [_A, _C], '直近は1月1日(金)の「A」です。'),
    ('2027-01-01', [_A, _C], '1月1日(金)は「A」の開催日です。次は1月3日(日)・4日(月)の「C」です。'),
    ('2027-01-01', [_B, _C], '「B」を1月2日(土)まで開催中です。次は1月3日(日)・4日(月)の「C」です。'),
    ('2027-01-01', [_A, _B, _C], '1月1日(金)は「A」など2件の開催日です。次は1月3日(日)・4日(月)の「C」です。'),
    ('2027-01-02', [_B], '1月2日(土)は「B」の開催日です。'),
    ('2027-01-01', [_LONG, _C], '直近は1月3日(日)・4日(月)の「C」です。'),
    ('2027-01-01', [_LONG], '「長」を1月31日(日)まで開催中です。'),
]


def main():
    bad = []
    for (slug, y), want in SEASON_SPANS.items():
        got = tuple(d.isoformat() for d in sitelib.SEASONS[slug]['span'](y))
        if got != want:
            bad.append(f'季節 {slug} {y}: {got} (期待 {want})')
    for today, evs, want in YEAR_LABELS:
        got = sitelib.year_label(evs, today)
        if got != want:
            bad.append(f'year_label {today} {[e["date"] for e in evs]}: {got} (期待 {want})')
    for today, evs, want in SEASON_PICKS:
        got = {x['slug']: x['year'] for x in sitelib.seasons_now(evs, today)}
        if got != want:
            bad.append(f'seasons_now {today} {len(evs)}件: {got} (期待 {want})')
    for today, evs, want in NEXT_FACTS:
        got = _landing().next_fact(evs, today)
        if got != want:
            bad.append(f'next_fact {today}: {got} (期待 {want})')
    for today, want in WEEKEND_CASES.items():
        got = tuple((s.isoformat(), e.isoformat()) for s, e in sitelib.weekend_blocks(today, 2))
        if got != want:
            bad.append(f'{today}: {got} (期待 {want})')
        if sitelib.weekend_span(today, 1) != sitelib.weekend_blocks(today, 2)[1]:
            bad.append(f'{today}: weekend_span と weekend_blocks が食い違う')
    for (s, e, dow), want in WEEKEND_LABELS.items():
        got = sitelib.span_md(s, e, dow=dow)
        if got != want:
            bad.append(f'span_md({s}, {e}, dow={dow}) = {got} (期待 {want})')
    if bad:
        print('test-weekend: NG')
        for b in bad:
            print('  ' + b)
        sys.exit(1)
    print(f'test-weekend: OK ({len(WEEKEND_CASES)}日・表記{len(WEEKEND_LABELS)}件・季節{len(SEASON_SPANS) + len(SEASON_PICKS)}件・年{len(YEAR_LABELS)}件・直近の回{len(NEXT_FACTS)}件)')


if __name__ == '__main__':
    main()
