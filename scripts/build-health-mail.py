#!/usr/bin/env python3
"""build-health-mail.py — 日次メールの本文を組む。

**2026-09-30 に作り直した。**目崎の指摘は「これもあんまり意味ないな」。
その日のメールは900行あり、目崎が読んで何かする必要のある行は無かった。
並んでいたのは、朝のタスクが既に直した結果、スクリプトの関数名の重複や
タスク台帳の抜けといった仕組み側の話、主催の発表待ちの詳細未定10件、
開催予定168件の全件一覧。件名の【異常1件】は、ログを grep で数えた値だった。

**メールは運営者(目崎)が読むもの。**載せるのは次の3つだけにする。
  1. あなたの判断が必要なこと(pending-judgments.json)
  2. サイトに反映したこと。掲載は過去24時間に events.json に入った回
     (new-events-added.json。タスクの記録の書き忘れに左右されない)、
     修正は朝のタスクの修正記録(auto-fix-log.json の fixed。仕組み側の修正は除く)
  3. タスクが直せずに残っていること。監査の urgent と、健全性チェック
     (データ整合性・外部リンク切れ・SSL)の検出。監査は health.yml が送る直前に
     作り直して回し直したもの(2026-10-20)。本来は朝のタスクが直すので、
     残っているのはタスクが止まっているか直し方が決まっていない兆候。
     合図の後に初めて出た項目は、まだ誰も見ていないので載せない(sitelib.seen_before_mail)
どれも無い日は送らない(GITHUB_OUTPUT の send=false)。
詳細未定・今後の一覧・見送り・直せなかった理由などは、直す担当(朝のタスク)が
監査・check-results.json・auto-fix-log.json から直接読む。人に送る理由が無い。

出力:
  email-body.txt                メール本文
  GITHUB_OUTPUT の subject / send
  標準出力にも本文を出す(ローカルで確認できるように)
"""
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib  # noqa: E402


def _load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _env_int(k, d=0):
    try:
        return int(os.environ.get(k) or d)
    except ValueError:
        return d


def _hits(path, needles, n=5):
    """ログから該当行だけを出す。末尾を出すと集計行しか載らず、
    どのリンクが切れたのかが分からなかった(2026-10-06 のメール)"""
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return [l.strip().lstrip('- ').replace('**', '').replace('`', '')
                    for l in f if any(k in l for k in needles)][:n]
    except OSError:
        return []


def _tail(path, n=3):
    """落ちたコマンドのログの末尾。set -e で止まるので、最後の行が落ちた理由"""
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return [l.strip() for l in f if l.strip()][-n:]
    except OSError:
        return []


data = _load('check-results.json', {})
_added_doc = _load('new-events-added.json', {}) or {}
added = _added_doc.get('events') or []
_queue = _load('pending-judgments.json', {}).get('items', []) or []
# 承認済み(approvedOn)の項目は目崎の判断待ちではない。定期実行が当てて resolved に移す。
# showFrom(YYYY-MM-DD)のある項目は、その日になるまで出さない(2026-12-31。待ってから聞くと決めたこと用)
judgments = [j for j in _queue if not j.get('approvedOn') and str(j.get('showFrom') or '') <= sitelib.today_jst()]
_approved = [j for j in _queue if j.get('approvedOn')]
audit = _load('audit-results.json', {})
fixlog = _load('auto-fix-log.json', {'items': []})
now = sitelib.now_jst()
today = now.strftime('%Y/%m/%d')
today_iso = now.strftime('%Y-%m-%d')

# 読者に見えない修正(仕組み側)。メールの「サイトに反映したこと」には出さない
_ENGINEERING_KINDS = {
    'cross_script_duplicate', 'cancel_watch', 'cancel_watch_unreachable', 'task_run_gap',
    'task_run_never_recorded', 'orphan_outputs', 'unreferenced_scripts', 'ci_push_bypassed',
    'rejected_revisit_expired', 'health_mail',
}
unsent = [i for i in fixlog.get('items') or [] if not i.get('mailedOn')]
site_fixes = [i for i in unsent
              if i.get('action') == 'fixed' and i.get('kind') not in _ENGINEERING_KINDS]

# 手元で回すときは、タスクが直す項目の一覧として使うので絞らない
_requested_at = (_load('mail-request.json', {}).get('requestedAt') or '') if os.environ.get('GITHUB_OUTPUT') else ''
_since = _load('audit-history.json', {}).get('since') or {}

# タスクが直せずに残っていること
residual = []
_unseen = []
# 送る前の作り直し(health.yml の 3)が落ちた回(2026-10-20)。下の監査は作り直す前の頁を
# 見ており、daily が作り直せば消える不一致も混じる。だから先頭に置く
if os.environ.get('BUILD_RESULT') == 'failure':
    residual.append(('サイトの作り直し(build-all.sh)が落ちた。下の監査は作り直す前の頁のもの',
                     _tail('/tmp/build.log')))
for k, v in (audit.get('findings') or {}).items():
    if v.get('severity', 'urgent') == 'urgent' and v.get('count'):
        if sitelib.seen_before_mail(_since.get(k), _requested_at, today_iso):
            residual.append((f"{v.get('title', k)}: {v.get('count')}件", (v.get('items') or [])[:3]))
        else:
            _unseen.append(f"{v.get('title', k)}: {v.get('count')}件")
_ie, _ssl = _env_int('INTEGRITY_ERR'), _env_int('SSL_DAYS', 999)
# リンク切れは check_events.py の dead_links(終わっていない回の url / sourceUrl)。
# 2026-10-06 まで check-links.sh が終わった回まで叩き、主催が消した過去の告知頁を
# 「要確認」として出していた(その日の4件は全部終了済み)。check-links.sh は廃止
_dead = data.get('dead_links') or []
# 死活を見るのはメールを送るこの回なので、今日から切れたものはタスクが見ていない
if not sitelib.seen_before_mail(now.isoformat(), _requested_at, today_iso):
    _unseen += [f"リンク切れ {d.get('name')}" for d in _dead if (d.get('failingSince') or today_iso) >= today_iso]
    _dead = [d for d in _dead if (d.get('failingSince') or today_iso) < today_iso]
if _ie:
    residual.append((f'データ整合性エラー: {_ie}件', _hits('/tmp/integrity.log', ('ERROR', 'FAIL'))))
if _dead:
    residual.append((f'開催前の回の公式リンク切れ: {len(_dead)}件',
                     [f"{d.get('name')} {d.get('field')}: {d.get('sourceUrl')} ({d.get('statusCode')}"
                      + (f"、{d['failingSince']}から" if (d.get('failingSince') or today_iso) < today_iso else '')
                      + ')'
                      for d in _dead[:5]]))
if _ssl < 30:
    residual.append((f'SSL証明書の残り: {_ssl}日', []))
# check_events.status_is_alive の自己テスト(2026-10-15)。崩れるとリンク切れの判定ごと信用できない
if data.get('selfTestErrors'):
    residual.append(('リンクの死活判定の自己テストが失敗', list(data['selfTestErrors'])[:3]))
# 掲載の一覧を git の差分で取れなかった回(2026-10-09)。detect-added-events.py が addedDate で
# 代用した印。10-07・10-09 は比較元が取れず掲載0件になり、載せるものが無くてメールが出なかった
if _added_doc.get('fallback'):
    residual.append(('掲載の一覧を git の差分で取れず、addedDate(今日)で代用した',
                     [str(_added_doc.get('fallbackReason') or '')[:160]]))

lines = [f'【アガベイベントナビ】{today}', '']

if judgments:
    lines.append(f'━━━ 🙋 あなたの判断が必要です（{len(judgments)}件）━━━')
    for j in judgments:
        _h, _d, _body, _why = sitelib.judgment_fields(j)
        lines.append(f"■ {_h}" + (f"（{_d}）" if _d else ''))
        for _b in _body:
            lines.append(f"  {_b}")
        if _why:
            lines.append(f"  判断が要る理由: {_why}")
        _prop = ' '.join(sitelib.str_list(j.get('proposal'))).strip()
        if _prop:
            lines.append(f"  → 提案: {_prop}")
    lines.append('Cowork で Claude に指示してください（例:「キューの◯◯を承認」）。')
    lines.append('')

# 承認済みのプロンプト変更(docs/playbook/chat-session.md)。定期実行は update_scheduled_task を
# 承認者不在で自動拒否され、拒否まで約2時間止まった(2026-10-16)。定期タスクは 10-18 からクラウドの trigger。
# PC が要るタスクなので、update_trigger は PC 4750GE がリンクされた会話からだけ通る。
# リンクされていない呼び出しは needs_device_approval で何も変わらない。2026-11-11 はリンク後に5本とも通った
if _approved:
    lines.append(f'━━━ 🖥 承認済みのプロンプト変更（{len(_approved)}件）━━━')
    lines.append('4750GE のデスクトップアプリで会話を開き、「承認済みのプロンプト変更を当てて」と頼んでください。'
                 'Claude が書き換え、確かめて片づけます'
                 '(docs/playbook/chat-session.md)。')
    for j in _approved:
        lines.append(f"・[{j.get('id')}] {' '.join(sitelib.str_list(j.get('proposal')))}")
    lines.append('')

if added or site_fixes:
    lines.append(f'━━━ 🛠 サイトに反映したこと（{len(added) + len(site_fixes)}件）━━━')
    for e in added:
        _end = f"〜{e['dateEnd']}" if e.get('dateEnd') and e['dateEnd'] != e.get('date') else ''
        lines.append(f"・[掲載] {e.get('date', '')}{_end} {e.get('name', '')}（{e.get('prefecture', '')}）")
        lines.append(f"    {sitelib.DOMAIN}/events/{e.get('slug')}.html")
    for i in site_fixes:
        lines.append(f"・[修正] {i.get('target')}")
        if i.get('detail'):
            lines.append(f"    {i['detail']}")
    lines.append('')

if residual:
    lines.append(f'━━━ ⚠️ タスクが直せずに残っていること（{len(residual)}件）━━━')
    lines.append('朝のタスクが止まっているか、直し方が決まっていない項目です。')
    for head, items in residual:
        lines.append(f'・{head}')
        for it in items:
            lines.append(f'    - {str(it)[:160]}')
    lines.append('')

send = bool(judgments or _approved or added or site_fixes or residual)

# 1日1通(2026-10-06)。メールは朝の最後のタスク(event-monitor)が終わったところで
# mail-request.json を push して起こす(scripts/request-run.py。タスクの PAT は Actions 権限が無く dispatch は 403)。
# GitHub の schedule は遅れも抜けもあり(03:00 指定が18時台に、10/5・10/6 は1回も
# 走らなかった)、時刻を当てにできない。schedule は合図が来なかった日の保険。
# 手動の Run workflow 以外は、その日に送り済みなら送らない。
# MAIL_RUN: health.yml の mode。schedule / dispatch / mail-request.json の push で true
_event = os.environ.get('GITHUB_EVENT_NAME') or ''
_mail_run = os.environ.get('MAIL_RUN') == 'true'
_state = _load('mail-state.json', {})
if send and _event != 'workflow_dispatch' and _state.get('lastMailedOn') == today_iso:
    send = False

# 数字は1行。一覧は載せない(サイトを見れば分かる)
_up = data.get('upcoming_events') or []
# 週末の範囲は /this-weekend/ と同じ sitelib.weekend_span(土日+続く祝日)
_ws, _we = sitelib.weekend_span(now.date())


def _on_weekend(e):
    try:
        a = datetime.strptime(e.get('date', ''), '%Y-%m-%d').date()
        b = datetime.strptime(e.get('dateEnd') or e.get('date', ''), '%Y-%m-%d').date()
    except ValueError:
        return False
    return a <= _we and b >= _ws


if send:
    lines.append(f"開催予定 {len(_up)}件 / 今週末（{sitelib.span_md(_ws, _we)}）"
                 f"{sum(1 for e in _up if _on_weekend(e))}件")
    lines.append(f'{sitelib.DOMAIN}/this-weekend/')

body = '\n'.join(lines).rstrip() + '\n'
with open('email-body.txt', 'w', encoding='utf-8') as f:
    f.write(body)

if judgments:
    subject = f'【要判断{len(judgments)}件】アガベイベントナビ {today}'
elif residual or _approved:
    subject = f'【要確認】アガベイベントナビ {today}'
else:
    subject = f'アガベイベントナビ 今日の反映{len(added) + len(site_fixes)}件 {today}'

# 送る回だけ mailedOn を付ける。events.json だけの push で走る回は送らないので付けない
if send and unsent and os.environ.get('GITHUB_OUTPUT') and _mail_run:
    for i in unsent:
        i['mailedOn'] = today_iso
    with open('auto-fix-log.json', 'w', encoding='utf-8') as f:
        json.dump(fixlog, f, ensure_ascii=False, indent=1)
        f.write('\n')

if send and os.environ.get('GITHUB_OUTPUT') and _mail_run:
    with open('mail-state.json', 'w', encoding='utf-8') as f:
        json.dump({'_note': '日次メールを送った日。build-health-mail.py が書き、同じ日の2通目を止める',
                   'lastMailedOn': today_iso}, f, ensure_ascii=False, indent=1)
        f.write('\n')

_out = os.environ.get('GITHUB_OUTPUT')
if _out:
    with open(_out, 'a') as f:
        f.write(f'subject={subject}\n')
        f.write(f"send={'true' if send else 'false'}\n")
else:
    print(f'(subject={subject} / send={send})')
if _unseen:
    print('合図の後に出たので載せない項目(翌朝のタスクが見る): ' + ' / '.join(_unseen))
print(body)
