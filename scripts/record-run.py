#!/usr/bin/env python3
"""record-run.py — スケジュールタスクの実行日を台帳に記録する。

    python3 scripts/record-run.py <taskId>
    python3 scripts/record-run.py --flush-worklog <path>
    python3 scripts/record-run.py --claim <回の名前> [--force]   # 起動直後。0 なら走る、3 なら別の回が走っている
    python3 scripts/record-run.py --release <回の名前>           # 終わる前
    python3 scripts/record-run.py --self-test

**起動直後に一度だけ呼ぶ。** 終わりに呼ぶ設計にしていたが、
成果物が無い回はそもそも push されず、記録だけが落ちた。
2026-09-02 に台帳を見たら、agave-event-update は3日連続で走っていたのに
history が空、event-monitor は3回中1回しか書けていなかった。
「動かなかった日」と「動いたが書けなかった日」が区別できず、
監査 task_run_gap が実際には走っていた日を抜けとして出していた。

記録するのは「起動した日」であって「完走した日」ではない。
監査が知りたいのは『そもそも動いたのか』なので、それで足りる。
完走の有無は成果物とレポートで分かる。

event-listing-review だけは new-inquiries.json の reviewedOn /
reviewedHistory が同じ役目を持つので、そちらへ書く。
二重に持つと必ず片方だけ更新されて食い違う。

台帳への書き込みは push に乗っている。つまり **shell が落ちた日は
「起動した日を記録する」が原理的に守れない**(2026-09-09 と 09-10 に
agave-event-update / event-monitor / event-listing-review が2日連続で
これに当たった)。その日は repo の外(Coworkのプロジェクトフォルダ)に
起動記録を残しておき、次に push できた回が --flush-worklog で流し込む。
**単一障害点に乗った記録は、障害の日にちょうど落ちる。**

worklog の形:

    {"runs": [{"taskId": "...", "date": "YYYY-MM-DD"}, ...]}

冪等。同じ日に何度呼んでも履歴は増えない。

--claim と --release は、同じ回が2本同時に走らないようにする印(2026-12-07)。
説明は claim_lock の上。
"""
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'scripts'))
from playbook import stage_docs_line
from sitelib import now_jst, today_jst, json_indent   # 「今日」の定義は sitelib が単一情報源

KEEP = 14

TASK_RUNS = os.path.join(REPO, 'task-runs.json')
INQUIRIES = os.path.join(REPO, 'new-inquiries.json')
INQUIRY_TASK = 'event-listing-review'


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _file_indent(path):
    # 元の字下げを保つ。new-inquiries.json は GAS が indent 2 で書くので、1 で書き戻すと全行が差分になる
    try:
        with open(path, encoding='utf-8') as f:
            return json_indent(f.read(), default=1)
    except OSError:
        return 1


def save(path, data):
    ind = _file_indent(path)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=ind)
        f.write('\n')


def record_inquiry(day):
    d = load(INQUIRIES)
    hist = [x for x in d.get('reviewedHistory', []) if x]
    changed = False
    if day not in hist:
        hist.append(day)
        changed = True
    d['reviewedHistory'] = sorted(set(hist))[-KEEP:]
    # reviewedOn は前へしか進めない。--flush-worklog で過去の回を
    # 流し込むときに後ろへ戻すと、監査 inquiry_check_stale が
    # 「止まっている」と誤って鳴る。履歴のほうが抜けを持っている
    if day > (d.get('reviewedOn') or ''):
        d['reviewedOn'] = day
        changed = True
    save(INQUIRIES, d)
    return changed


def record_task(task_id, day):
    d = load(TASK_RUNS)
    tasks = d.setdefault('tasks', {})
    if task_id not in tasks:
        print(f'record-run: 未登録の taskId「{task_id}」。'
              f'登録済み: {", ".join(sorted(tasks))}', file=sys.stderr)
        return False
    t = tasks[task_id]
    hist = [x for x in t.get('history', []) if x]
    changed = day not in hist
    if changed:
        hist.append(day)
    t['history'] = sorted(set(hist))[-KEEP:]
    save(TASK_RUNS, d)
    return changed


def record(task_id, day):
    """taskId と日付を、その taskId の記録先へ書く。書き先は1つだけ。"""
    if task_id == INQUIRY_TASK:
        return record_inquiry(day), 'new-inquiries.json (reviewedOn / reviewedHistory)'
    return record_task(task_id, day), 'task-runs.json'


def flush_worklog(path):
    """push できなかった回の起動記録を台帳へ流し込む。

    台帳に入った項目だけ worklog から消す。**弾かれた項目は残す。**
    消し込みで起動記録が落ちるほうが、二重に流し込むより痛い(冪等なので
    二重に流し込んでも履歴は増えない)。
    """
    if not os.path.exists(path):
        print(f'record-run: worklog が無い: {path}', file=sys.stderr)
        return 1
    d = load(path)
    runs = d.get('runs') or []
    if not runs:
        print(f'record-run: worklog は空: {path}')
        return 0
    added, known, left = 0, 0, []
    for r in runs:
        task_id = (r.get('taskId') or '').strip()
        day = (r.get('date') or '').strip()
        if not task_id or not day:
            print(f'record-run: taskId か date が無い項目を残した: {r}',
                  file=sys.stderr)
            left.append(r)
            continue
        if (task_id != INQUIRY_TASK
                and task_id not in load(TASK_RUNS).get('tasks', {})):
            print(f'record-run: 未登録の taskId「{task_id}」を残した。'
                  f'task-runs.json に登録してから流し込むこと', file=sys.stderr)
            left.append(r)
            continue
        changed, where = record(task_id, day)
        if changed:
            added += 1
        else:
            known += 1
        print(f'  {task_id} {day} → {where} '
              f'({"追記" if changed else "既に記録済み"})')
    # **台帳に入ったものだけ消す。**全部消すと、弾かれた項目の起動記録が
    # 消し込みと一緒に落ちる。実際 agave-navi-eyecatch は未登録のままで、
    # 登録が1日遅れていれば 09-09 の起動が黙って消えていた
    # (2026-09-10 の event-monitor が同じ型を指摘している)。
    d['runs'] = left
    d['_flushedOn'] = today_jst()
    try:
        save(path, d)
    except OSError as e:
        print(f'record-run: worklog を空にできなかった({e})。手で消すこと。',
              file=sys.stderr)
    print(f'record-run: worklog を流し込んだ 追記{added} / 既知{known}')
    print('  この変更を含めて push すること。push しないと台帳は残らない。')
    return 0


# コミットの名義(docs/task-playbook.md §2)。起動記録のコミットは §2 を読む前に
# 作られるので、各タスクが git config を設定する前に別名義で入り続けた
# (10-06 の起動記録だけで Claude / agave-bot / event-monitor の3通り)。
# プレイブック §1 に手順を書いても、プロンプトの順序が「clone → これ」なので効かない。
# 台帳を書くこのスクリプトは全タスクが最初のコミットの前に必ず呼ぶので、ここで揃える。
GIT_NAME = 'mezack0520'
GIT_EMAIL = '88774621+mezack0520@users.noreply.github.com'


# 手順書を上限に張り付かせない関門(scripts/githooks/pre-commit → playbook.py)も、同じ理由でここで入れる
GIT_HOOKS = 'scripts/githooks'


def ensure_git_setup():
    """repo ローカルの名義とフックを揃える。git が無ければ何もしない"""
    try:
        for key, want in (('user.name', GIT_NAME), ('user.email', GIT_EMAIL), ('core.hooksPath', GIT_HOOKS)):
            cur = subprocess.run(['git', '-C', REPO, 'config', key],
                                 capture_output=True, text=True).stdout.strip()
            if cur != want:
                subprocess.run(['git', '-C', REPO, 'config', key, want], check=True)
                print(f'record-run: git {key} を {cur or "(未設定)"} → {want} に直した')
    except (OSError, subprocess.CalledProcessError) as err:
        print(f'record-run: git の設定ができなかった: {err}', file=sys.stderr)


def request_crawl_once(task_id, day):
    """その日最初に起動したタスクが、朝の巡回(daily.yml)の合図を書く(2026-10-06)。
    daily の schedule(06:00 JST 指定)は実測 08:50〜10:40 に走り、朝のタスクより後になる。
    起動記録と一緒に push されるので、どのタスクが最初でも、手順を読み落としても巡回が起きる。"""
    path = os.path.join(REPO, 'crawl-request.json')
    try:
        if load(path).get('requestedAt', '')[:10] == day:
            return
    except (OSError, ValueError):
        pass
    subprocess.run([sys.executable, os.path.join(REPO, 'scripts', 'request-run.py'),
                    'crawl', '--task', task_id], check=False)


# --- 同じ回を2本走らせない(2026-12-07) -------------------------------------
# PC が朝 10:41 までつながらず、待たされていた朝のタスクが一斉に起動した日に、
# 同じ event-monitor が2本並走し、同じ repo への push が4回衝突し、日次メールを
# 送った記録が push の衝突で残らなかった。スケジューラは1回の予定で2本起こすことがある
# (朝ルーティンのプロンプトにも「同じ指示が重複して届いても1回分だけ」とある)。
# 同じ日に agave の5本を1本(agave-navi 朝)にまとめ、2本目を止める印をここに置いた。
# プロンプトの注意書きでは止まらない。2本とも同じ注意書きを読んで走る。
#
# 印は task-runs.json の locks.<回の名前>。起動直後に書いて push する。
# 同じ土台から押した2本のうち、通るのは先の1本だけ(リモートの更新は原子的)。
# 負けた回は rebase せずに origin に合わせ直して --claim をやり直し、勝った回の印を見て 3 で終わる。
# **rebase で衝突を解いてはいけない。**相手の印を自分の印で上書きして、2本とも走る。
# 印は --release で done にする。落ちて release できなかった回の印は LOCK_STALE_HOURS で無視する。
# 朝の回は1時間前後で終わり、月曜(健全性チェックが入る)でも2時間に収まる。
LOCK_STALE_HOURS = 4
LOCK_BUSY = 3


def lock_run_id(repo=REPO):
    """回の印。clone の場所から作るので、同じ clone で --claim をやり直しても同じ値になる。
    push が通ったか分からないまま合わせ直した回が、自分の印に止められないため"""
    return hashlib.sha1(os.path.realpath(repo).encode('utf-8')).hexdigest()[:12]


def lock_decision(lock, now, me, stale_hours=LOCK_STALE_HOURS):
    """(走ってよいか, 理由)。now はタイムゾーン付きの datetime"""
    if not isinstance(lock, dict) or lock.get('state') != 'running':
        return True, '空き'
    if lock.get('runId') == me:
        return True, '自分の印'
    started_s = str(lock.get('startedAt') or '')
    try:
        started = datetime.fromisoformat(started_s)
    except ValueError:
        started = None
    if started is None or started.tzinfo is None:
        return True, f'印の時刻が読めない({started_s!r})'
    age = now - started
    # 時計のずれではなく書き損じ。待たせ続けると、その時刻を過ぎるまで1本も走らない
    if age < -timedelta(minutes=10):
        return True, f'印の時刻が未来({started_s})'
    if age >= timedelta(hours=stale_hours):
        return True, f'{started_s} の回の印は {stale_hours} 時間を過ぎた(落ちた回とみなす)'
    return False, f'{started_s} に起動した回(印 {lock.get("runId")})がまだ終わっていない'


def claim_lock(name, now=None, me=None, path=TASK_RUNS, force=False):
    now = now or now_jst()
    me = me or lock_run_id()
    d = load(path)
    locks = d.setdefault('locks', {})
    go, why = lock_decision(locks.get(name), now, me)
    if not go and not force:
        print(f'record-run: {name} は {why}。この回は何も push せずに終える', file=sys.stderr)
        return LOCK_BUSY
    if not go:
        why = f'--force で取り上げた。{why}'
    locks[name] = {'state': 'running',
                   'startedAt': now.isoformat(timespec='seconds'),
                   'runId': me}
    save(path, d)
    print(f'record-run: {name} の印を書いた({why})。この変更を push する。'
          f'拒否されたら rebase せず origin に合わせ直して --claim からやり直す')
    return 0


def release_lock(name, now=None, me=None, path=TASK_RUNS):
    now = now or now_jst()
    me = me or lock_run_id()
    d = load(path)
    lock = (d.get('locks') or {}).get(name)
    if not isinstance(lock, dict) or lock.get('runId') != me:
        # 自分の印でなければ触らない。4時間を過ぎて別の回に取り上げられた印を消すと、
        # その回の印が無くなる
        print(f'record-run: {name} の印はこの回のものではない。触らない', file=sys.stderr)
        return 0
    lock['state'] = 'done'
    lock['finishedAt'] = now.isoformat(timespec='seconds')
    save(path, d)
    print(f'record-run: {name} の印を done にした。この変更を push する')
    return 0


def self_test():
    """印の判定と、claim / release の往復。失敗の一覧を返す(空なら成功)"""
    bad = []
    now = datetime(2026, 12, 8, 6, 31, tzinfo=timezone(timedelta(hours=9)))
    me, other = 'aaaaaaaaaaaa', 'bbbbbbbbbbbb'

    def mk(state, hours_ago, rid):
        return {'state': state, 'runId': rid,
                'startedAt': (now - timedelta(hours=hours_ago)).isoformat(timespec='seconds')}
    cases = (
        ('印なし', None, True),
        ('別の回が1時間前から走っている', mk('running', 1, other), False),
        ('別の回が3時間59分前から走っている', mk('running', 3.98, other), False),
        ('別の回の印が4時間を過ぎた', mk('running', 4, other), True),
        ('自分の印', mk('running', 0.1, me), True),
        ('別の回が終わっている', mk('done', 0.5, other), True),
        ('時刻が壊れている', {'state': 'running', 'startedAt': 'x', 'runId': other}, True),
        ('時刻にタイムゾーンが無い', {'state': 'running', 'startedAt': '2026-12-08T06:00:00', 'runId': other}, True),
        ('時刻が未来', mk('running', -2, other), True),
    )
    for label, lock, want in cases:
        got, why = lock_decision(lock, now, me)
        if got != want:
            bad.append(f'{label}: 走ってよい={got}(期待 {want}) {why}')
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, 'task-runs.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump({'tasks': {}}, f, indent=1)
            f.write('\n')
        m = timedelta(minutes=1)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            steps = (
                ('空きで claim', claim_lock('x', now, me, p), 0),
                ('走っている回があるのに2本目が claim', claim_lock('x', now + m, other, p), LOCK_BUSY),
                ('同じ clone のやり直し', claim_lock('x', now + 2 * m, me, p), 0),
            )
            release_lock('x', now + 30 * m, other, p)
            still = load(p)['locks']['x']['state']
            release_lock('x', now + 60 * m, me, p)
            done = load(p)['locks']['x']['state']
            steps += (
                ('終わった後の回が claim', claim_lock('x', now + 61 * m, other, p), 0),
                ('走っている回があるのに claim', claim_lock('x', now + 62 * m, me, p), LOCK_BUSY),
                ('--force で取り上げ', claim_lock('x', now + 63 * m, me, p, force=True), 0),
            )
        for label, got, want in steps:
            if got != want:
                bad.append(f'{label}: 終了コード {got}(期待 {want})')
        if still != 'running':
            bad.append(f'別の回の release で印が外れた(state={still})')
        if done != 'done':
            bad.append(f'release で印が外れない(state={done})')
    return bad


def main():
    ensure_git_setup()
    args = sys.argv[1:]
    if args == ['--self-test']:
        bad = self_test()
        for b in bad:
            print(f'NG {b}', file=sys.stderr)
        print(f'record-run: 自己テスト {"失敗" if bad else "成功"}')
        return 1 if bad else 0
    if args[:1] in (['--claim'], ['--release']) and len(args) in (2, 3):
        force = args[2:] == ['--force']
        if len(args) == 3 and not (force and args[0] == '--claim'):
            print(__doc__.strip().splitlines()[4].strip(), file=sys.stderr)
            return 2
        if args[0] == '--claim':
            return claim_lock(args[1], force=force)
        return release_lock(args[1])
    if len(sys.argv) == 3 and sys.argv[1] == '--flush-worklog':
        return flush_worklog(sys.argv[2])
    if len(sys.argv) != 2 or sys.argv[1].startswith('-'):
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    task_id = sys.argv[1]
    day = today_jst()
    changed, where = record(task_id, day)
    if (task_id != INQUIRY_TASK and changed is False
            and task_id not in load(TASK_RUNS).get('tasks', {})):
        return 1
    request_crawl_once(task_id, day)
    print(f'record-run: {task_id} {day} → {where} '
          f'({"追記" if changed else "既に記録済み"})')
    print('  この変更を含めて push すること。push しないと台帳は残らない。')
    # レポートの名前もここで渡す(2026-10-26)。日付は JST。実行環境の date は UTC で、
    # 朝9時前は前日になる。10-26 08:15 の event-monitor が UTC の日付で名前を付け、
    # 前日のレポートを上書きした
    print(f'  実行レポート: task-reports/{task_id}_{day}.md(この名前のまま使う。日付は JST)')
    # 作業ごとの規則は工程を始めるときに読む。どのファイルかは docs/task-playbook.md §3 の表
    _docs = stage_docs_line(task_id)
    if _docs:
        print(f'  {_docs}(始める前に。この回で一度読んだファイルは読み直さない)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
