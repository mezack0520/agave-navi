#!/usr/bin/env python3
"""playbook.py — 手順書の目次と大きさ。

    python3 scripts/playbook.py --for <taskId>   その工程で読むファイル(record-run.py も同じものを出す)
    python3 scripts/playbook.py --sizes          タスクが読む文書の大きさと上限
    python3 scripts/playbook.py --staged         コミットしてよい大きさか(scripts/githooks/pre-commit)
    python3 scripts/playbook.py --self-test

手順書は docs/task-playbook.md(どの工程でも要ること)と docs/playbook/(作業ごとの規則)。
どの工程で何を読むかは docs/task-playbook.md §3 の表が唯一の元で、ここはそれを読むだけ。

手順書の上限は、1回の cat で全部読める大きさ。上限だけだと、足した回が数バイト削って収めることを繰り返し、
文書は上限に張り付いたままになる。9割を超えた文書には、8割まで縮めるまで足せない。
"""
import glob
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAYBOOK_DOC = 'docs/task-playbook.md'
STAGE_DOCS = 'docs/playbook'
STAGE_DOC_MAX = 24_000
# 毎回読む文書。docs/playbook/ のファイルはどれも STAGE_DOC_MAX
STARTUP_DOC_MAX = {
    PLAYBOOK_DOC: 24_000,
    'docs/architecture-2026-07.md': 16_000,
    'listing-policy.json': 60_000,
}
DOC_FULL, DOC_ROOM = 0.9, 0.8
# 縮め方。手順書は話題で分けられる。掲載基準は分けられないので、前例を記録の側に置く
_SHRINK = {
    'listing-policy.json': '前例と経緯は rejected-events.json の reason に置き、規則だけを残す',
    'docs/architecture-2026-07.md': '経緯は docs/history.md へ、手順は docs/playbook/ へ移す',
}
_SHRINK_PLAYBOOK = (f'コードに移した規則と古くなった行を消すか、話題で分けて {STAGE_DOCS}/ に新しいファイルを作り、'
                    f'{PLAYBOOK_DOC} §3 の表に1行足す')

_ROW = re.compile(r'^\|\s*`(docs/playbook/[\w.-]+\.md)`\s*\|([^|]*)\|([^|]*)\|\s*$', re.M)
_SECTION = re.compile(r'^#+\s+(\d+(?:\.\d+)?)[.\s]', re.M)


def doc_text(rel, repo=REPO):
    try:
        with open(os.path.join(repo, rel), encoding='utf-8') as f:
            return f.read()
    except OSError:
        return ''


def doc_max(rel):
    """その文書の上限(バイト)。上限の無い文書は None"""
    if rel in STARTUP_DOC_MAX:
        return STARTUP_DOC_MAX[rel]
    if os.path.dirname(rel) == STAGE_DOCS and rel.endswith('.md'):
        return STAGE_DOC_MAX
    return None


def doc_sizes(repo=REPO):
    """[(文書, 大きさ, 上限)]。無い文書の大きさは None"""
    rels = list(STARTUP_DOC_MAX) + sorted(
        f'{STAGE_DOCS}/{os.path.basename(p)}' for p in glob.glob(os.path.join(repo, STAGE_DOCS, '*.md')))
    out = []
    for rel in rels:
        p = os.path.join(repo, rel)
        out.append((rel, os.path.getsize(p) if os.path.exists(p) else None, doc_max(rel)))
    return out


def size_refusal(old, new, limit):
    """この大きさの変更を止める理由。通してよければ空。縮む変更はいつも通す"""
    if new <= old:
        return ''
    if new > limit:
        return f'{new:,} バイトで、上限 {limit:,} を超える'
    if old > limit * DOC_FULL and new > limit * DOC_ROOM:
        return f'{old:,} バイトで、上限 {limit:,} の9割を超えている'
    return ''


def index_rows(text):
    """§3 の表の行 [(ファイル, 中身, 読む工程)]"""
    return [(m.group(1), m.group(2).strip(), m.group(3).strip()) for m in _ROW.finditer(text)]


def stage_docs(task_id, text=None):
    """その工程で読むファイル [(ファイル, 条件)]。条件は「掲載リクエストのある回」など。無条件なら空"""
    out = []
    for path, _, stages in index_rows(doc_text(PLAYBOOK_DOC) if text is None else text):
        m = re.search(r'`' + re.escape(task_id) + r'`(?:\(([^)]*)\))?', stages)
        if m:
            out.append((path, m.group(1) or ''))
    return out


def stage_docs_line(task_id):
    """「読む: …」の1行。読むものが無ければ空"""
    docs = stage_docs(task_id)
    return '読む: ' + '、'.join(p + (f'({c})' if c else '') for p, c in docs) if docs else ''


def index_problems(task_ids, repo=REPO):
    """目次・ファイル・§ の参照の食い違い。分けたり移したりしたときに、読まれない規則と行き先の無い参照が出る"""
    bad = []
    top = doc_text(PLAYBOOK_DOC, repo)
    rows = index_rows(top)
    files = {f'{STAGE_DOCS}/{os.path.basename(p)}' for p in glob.glob(os.path.join(repo, STAGE_DOCS, '*.md'))}
    listed = [r[0] for r in rows]
    bad += [f'{f}: {PLAYBOOK_DOC} §3 の表に無い(どの工程も読まない)' for f in sorted(files - set(listed))]
    bad += [f'{f}: §3 の表にあるがファイルが無い' for f in sorted(set(listed) - files)]
    bad += [f'{f}: §3 の表に2行ある' for f in sorted({x for x in listed if listed.count(x) > 1})]
    for t in sorted(task_ids):
        if not stage_docs(t, top):
            bad.append(f'{t}: §3 の表に、この工程で読むファイルが無い')
    for t in sorted({x for r in rows for x in re.findall(r'`([\w-]+)`', r[2])} - set(task_ids)):
        bad.append(f'{t}: §3 の表にあるが、台帳に無い工程')
    have = set(_SECTION.findall(top))
    for path, what, _ in rows:
        own = set(_SECTION.findall(doc_text(path, repo)))
        have |= own
        bad += [f'{path}: 表は §{n} と書くが、ファイルに無い' for n in re.findall(r'§(\d+(?:\.\d+)?)', what) if n not in own]
    # 手順書の中の § と、ほかの場所の「プレイブック §…」。architecture の § は別の文書
    refs = [(f, r'(?<!architecture )§(\d+(?:\.\d+)?)') for f in [PLAYBOOK_DOC, *sorted(files)]]
    others = (glob.glob(os.path.join(repo, 'scripts', '*.py')) + glob.glob(os.path.join(repo, 'scripts', '*.sh'))
              + glob.glob(os.path.join(repo, 'scripts', 'browser', '*.js')) + glob.glob(os.path.join(repo, '*.py'))
              + glob.glob(os.path.join(repo, '.github', 'workflows', '*.yml')) + glob.glob(os.path.join(repo, 'docs', '*.md')))
    for p in sorted(others):
        rel = os.path.relpath(p, repo).replace(os.sep, '/')
        if rel not in (PLAYBOOK_DOC, 'docs/history.md', 'scripts/playbook.py'):
            refs.append((rel, r'(?:プレイブック|playbook(?:\.md)?)\s*§(\d+(?:\.\d+)?)'))
    for rel, pat in refs:
        bad += [f'{rel}: §{n} という節が無い' for n in sorted(set(re.findall(pat, doc_text(rel, repo))) - have)]
    return bad


def _git_out(*args):
    r = subprocess.run(['git', '-C', REPO, *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ''


def staged_refusals():
    """コミットしようとしている文書のうち、止めるもの [(文書, 理由, 上限)]"""
    out = []
    for rel in _git_out('diff', '--cached', '--name-only', '--diff-filter=ACMR').splitlines():
        limit = doc_max(rel)
        if limit is None:
            continue
        why = size_refusal(int(_git_out('cat-file', '-s', f'HEAD:{rel}') or 0),
                           int(_git_out('cat-file', '-s', f':{rel}') or 0), limit)
        if why:
            out.append((rel, why, limit))
    return out


def playbook_self_test():
    """失敗の一覧。空なら成功"""
    bad = []
    for label, old, new, want_stop in (
            ('足しても上限の下', 500, 600, False),
            ('9割をまたぐ', 890, 910, False),
            ('9割を超えた文書に足す', 910, 920, True),
            ('9割を超えた文書を少し縮める', 910, 905, False),
            ('9割を超えた文書を8割まで縮める', 910, 800, False),
            ('上限を超える', 890, 1001, True),
            ('上限を超えた文書を縮める', 1100, 1050, False),
            ('新しい文書', 0, 850, False),
            ('大きすぎる新しい文書', 0, 1001, True)):
        if bool(size_refusal(old, new, 1000)) != want_stop:
            bad.append(f'{label}({old}→{new}): 止める={not want_stop}(期待 {want_stop})')
    t = ('| ファイル | 中身 | 読む工程 |\n|---|---|---|\n'
         '| `docs/playbook/a.md` | §3.1 あ | `x-task` |\n'
         '| `docs/playbook/b.md` | §3.2 い、§3.3 う | `x-task`(依頼のある回)、`y-task` |\n')
    for task, want in (('x-task', [('docs/playbook/a.md', ''), ('docs/playbook/b.md', '依頼のある回')]),
                       ('y-task', [('docs/playbook/b.md', '')]), ('task', [])):
        if stage_docs(task, t) != want:
            bad.append(f'{task}: 読むファイル {stage_docs(task, t)}(期待 {want})')
    return bad


def main():
    a = sys.argv[1:]
    if len(a) == 2 and a[0] == '--for':
        print(stage_docs_line(a[1]) or f'{a[1]}: {PLAYBOOK_DOC} §3 の表に無い')
        return 0
    if a == ['--sizes']:
        for rel, size, limit in doc_sizes():
            n = size or 0
            mark = '足せない' if n > limit * DOC_FULL else ''
            print(f'{n:>7,} / {limit:,} ({n * 100 // limit:>3}%) {rel} {mark}'.rstrip())
        return 0
    if a == ['--staged']:
        stop = staged_refusals()
        for rel, why, limit in stop:
            print(f'文書の大きさ: {rel} は {why}。{int(limit * DOC_ROOM):,} バイトまで縮めてからコミットする。'
                  f'数バイト削って収めない。{_SHRINK.get(rel, _SHRINK_PLAYBOOK)}', file=sys.stderr)
        return 1 if stop else 0
    if a == ['--self-test']:
        bad = playbook_self_test()
        for b in bad:
            print(f'NG {b}', file=sys.stderr)
        print(f'playbook: 自己テスト {"失敗" if bad else "成功"}')
        return 1 if bad else 0
    print(__doc__.split('\n\n')[1], file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main())
