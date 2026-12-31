#!/usr/bin/env python3
"""sync-footers.py — ルート直下の静的HTML(404.html含む)を sitelib の正規値に同期する。
  1. フッターを sitelib.site_footer() に合わせる(フッター乖離=過去の404バグの再発防止)
  2. style.css の版数を sitelib.CSS_VERSION に合わせる
  3. AdSense のタグと robots を sitelib に合わせる
  4. ハンバーガーのメニューを sitelib.nav_overlay_html() に合わせる

版数同期の理由(2026-07-30): 手書きの静的ページは版数がジェネレータに追随せず、
index.html だけ 20260504d のまま等の乖離が起きていた。版数が古いままだと
CSSを直しても閲覧者のキャッシュが更新されず、壊れたCSSが残り続ける。
冪等。該当箇所を置換するだけで他は触らない。
"""
import os, re, glob, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitelib

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 生成物(events/guides/landing)はジェネレータ側がsitelibを使うため対象外。
TARGETS = [f for f in glob.glob(os.path.join(REPO_ROOT, '*.html'))
           if not os.path.basename(f).startswith('google')]

# 検索に出さない手書きの頁。行きたいリストは中身が閲覧者の localStorage にしか無く、
# 検索エンジンと広告の審査からは空の頁に見える(2026-12-30)。dashboard.html は自前の noindex を持つ
NOINDEX_STATIC = {'404.html', 'ikitai.html'}

NAV_RE = re.compile(r'[ \t]*<nav class="nav-overlay" id="navOverlay">.*?</nav>', re.S)
FOOTER_RE = re.compile(r'[ \t]*<footer class="footer">.*?</footer>', re.S)
CSSVER_RE = re.compile(r'(style\.css)(\?v=[0-9a-zA-Z]*)?')
# ローカルJSも版数を付ける。付いていないと変更が閲覧者のキャッシュに届かない。
JSVER_RE = re.compile(r'((?:affiliate|status-auto|list-ui|nav|top-filter|outbound)\.js)(\?v=[0-9a-zA-Z]*)?')
# ヘッダーのロゴも正規化する。408ファイルに直書きされており手で直すと必ず乖離する。
LOGO_RE = re.compile(r'<a href="/" class="logo">.*?</a>', re.S)

def main():
    canonical = sitelib.site_footer().rstrip('\n')
    want_ver = f'?v={sitelib.CSS_VERSION}'
    changed = 0
    ver_changed = 0
    for fp in sorted(TARGETS):
        html = open(fp, encoding='utf-8').read()
        orig = html
        reasons = []

        m = FOOTER_RE.search(html)
        if m is None:
            print(f'  skip(no footer): {os.path.basename(fp)}')
        elif m.group(0) != canonical:
            html = html[:m.start()] + canonical + html[m.end():]
            reasons.append('footer')

        # メニューを正規化
        new_html, n = NAV_RE.subn(lambda _m: sitelib.nav_overlay_html(), html)
        if n and new_html != html:
            html = new_html
            reasons.append('nav')

        # CSS版数を正規化(版数なしの参照にも付ける)
        new_html, n = CSSVER_RE.subn(lambda mo: mo.group(1) + want_ver, html)
        if n and new_html != html:
            html = new_html
            reasons.append('cssver')

        # robots(2026-12-30)。index する頁は大きい画像の表示を許す(sitelib.robots_content)。
        # 手書きの頁には robots が無く、生成する頁だけに付けるとトップ・地図・カレンダーが抜ける。
        # AdSense の判定が noindex を見るので、それより前に置く
        base = os.path.basename(fp)
        if base != 'dashboard.html':
            want_rb = sitelib.robots_meta(base in NOINDEX_STATIC)
            m_rb = re.search(r'<meta name="robots"[^>]*>', html)
            if m_rb is None:
                h3, n = re.subn(r'([ \t]*)(<meta name="viewport"[^>]*>\n)',
                                lambda mo: mo.group(0) + mo.group(1) + want_rb + '\n', html, count=1)
                if n:
                    html = h3
                    reasons.append('robots')
            elif m_rb.group(0) != want_rb:
                html = html[:m_rb.start()] + want_rb + html[m_rb.end():]
                reasons.append('robots')

        # AdSense。2026-07-30 に撤去したが 2026-09-16 に再申請を決めて**注入に反転**した。
        # ここは root 直下の手書きHTML(index / calendar / map / about / 404)だけが対象。
        # 生成物は sitelib.ANALYTICS_HEAD を通る。
        # ads.js は AdSense 初期化専用だったので戻さない(サイドバー制御は affiliate.js)。
        h2 = re.sub(r'[ \t]*<script src="[^"]*ads\.js[^"]*"></script>\n', '', html)
        if 'content="noindex' in h2:
            # noindex の頁には広告のタグを出さない(sitelib.adsense_head と同じ方針)。
            # 既に入っていれば剥がす。root直下では dashboard.html が該当。
            h2 = re.sub(r'[ \t]*<script async src="https://pagead2\.googlesyndication\.com[^\n]*\n', '', h2)
            h2 = re.sub(r'[ \t]*<meta name="google-adsense-account"[^\n]*\n', '', h2)
        elif 'google-adsense-account' not in h2:
            # gtag の設定行の直後に差し込む。<head> 直下に置くのが AdSense の案内どおり
            h2, n = re.subn(r"(gtag\('config',\s*'" + re.escape(sitelib.GA_ID) + r"'\);\s*</script>\n)",
                            lambda mo: mo.group(1) + '  ' + sitelib.ADSENSE_HEAD + '\n', h2, count=1)
            if not n:
                print(f'  !! {os.path.basename(fp)}: gtag が見つからず AdSense を差せなかった',
                      file=sys.stderr)
        if h2 != html:
            html = h2
            reasons.append('adsense')

        # ヘッダーのロゴを正規化
        canon_logo = sitelib.LOGO_HTML
        new_html, n = LOGO_RE.subn(lambda _m: canon_logo, html)
        if n and new_html != html:
            html = new_html
            reasons.append('logo')

        # パンくず。sitelib.breadcrumb_html が唯一の組み立て。
        # 手書きのページは古い `<nav class="breadcrumb">` を直書きしていて、
        # 帯の見た目を .crumb-bar に移した瞬間に枠と余白が消えた
        # (2026-09-08。「取り残されてる」と言われた状態)。
        # 根っこの呼び名も「ホーム」のままで、トップの現在地「全国」と
        # 割れていた。ここで毎回作り直す。
        # aria-label で対象を絞る。トップのエリア絞り込みは同じ
        # .crumb-bar > nav.breadcrumb だが中身が button で、
        # 階層ではなく絞り込みなので「エリア絞り込み」と名乗る。
        # ここで拾うと生成物を手書き扱いで作り直してしまう。
        m_bc = re.search(r'([ \t]*)(?:<div class="crumb-bar">\s*)?'
                         r'<(nav|div) class="breadcrumb"'
                         r'(?![^>]*aria-label="エリア絞り込み")[^>]*>(.*?)</\2>'
                         r'(?:\s*<form class="search-field".*?</form>)?'
                         r'(?:\s*</div>)?', html, re.S)
        if m_bc:
            inner = m_bc.group(3)
            items, saw_current = [], False
            for mm in re.finditer(
                    r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>'
                    r'|<span([^>]*)>(.*?)</span>', inner, re.S):
                if mm.group(1) is not None:
                    label = re.sub(r'<[^>]+>', '', mm.group(2)).strip()
                    href = mm.group(1)
                    if label in ('ホーム', '全国') or href in ('/', '/index.html'):
                        # ここが扱うのはサイトの案内頁だけ。
                        # イベント一覧の範囲(地域・県・タグ)ではないので、
                        # 根っこは「ホーム」。「全国」を置くと
                        # 全国一覧を絞った頁のように読める(2026-09-09 指摘)
                        items.append(sitelib.CRUMB_HOME)
                    elif label:
                        items.append((label, href))
                    continue
                # 区切りの span は項目ではない。ここを弾かないと、
                # 一度作り直したあとの再実行で「>」を項目として拾い、
                # 走らせるほど増える(2026-09-08 に about.html で発生)
                attrs = mm.group(3) or ''
                if 'pref-sep' in attrs or 'aria-hidden' in attrs:
                    continue
                label = re.sub(r'<[^>]+>', '', mm.group(4) or '').strip()
                if label:
                    items.append((label, None))
                    saw_current = True
            # 現在地を素のテキストで書いていたページがある
            # (ikitai / calendar / map)。最後のタグの後ろの文字を拾う。
            if items and not saw_current:
                tail = re.split(r'</(?:a|span)>', inner)[-1]
                tail = re.sub(r'<[^>]+>', '', tail)
                tail = tail.replace('&gt;', '').replace('>', '').strip()
                if tail:
                    items.append((tail, None))
            if items:
                want_bc = sitelib.breadcrumb_html(items)
                if m_bc.group(0).strip() != want_bc.strip():
                    html = html[:m_bc.start()] + want_bc + html[m_bc.end():]
                    reasons.append('breadcrumb')

        # ハンバーガーの開閉スクリプト。ヘッダーがあるページには必ず読ませる。
        # 手で足すと必ず抜ける。実際、注釈だけ入れてscriptタグを入れ忘れた
        # 状態で本番に出た(2026-09-08。注釈に nav.js の文字が入っていたので
        # 「もう入っている」と判定していた)。
        if 'class="header"' in html and 'src="/nav.js' not in html:
            tag = f'    <script src="/nav.js?v={sitelib.JS_VERSION}" defer></script>\n'
            if '</head>' in html:
                html = html.replace('</head>', tag + '</head>', 1)
                reasons.append('navjs')

        # 外部リンクの送客計測。**nav.js と同じ条件で必ず読ませる。**
        # 生成ページは sitelib.nav_overlay() 経由で入るが、手書きの13ページは
        # script タグを自前で持っているので、ここで足さないとその13ページだけ
        # 数が落ちる。nav.js が同じ穴を踏んでいる(2026-09-08)ので同じ形で防ぐ。
        if 'class="header"' in html and 'src="/outbound.js' not in html:
            tag = (f'    <script src="/outbound.js?v={sitelib.JS_VERSION}"'
                   ' defer></script>\n')
            if '</head>' in html:
                html = html.replace('</head>', tag + '</head>', 1)
                reasons.append('outboundjs')

        # JS版数を正規化
        want_js = f'?v={sitelib.JS_VERSION}'
        new_html, n = JSVER_RE.subn(lambda mo: mo.group(1) + want_js, html)
        if n and new_html != html:
            html = new_html
            reasons.append('jsver')

        if html != orig:
            open(fp, 'w', encoding='utf-8').write(html)
            if 'footer' in reasons:
                changed += 1
            if [r for r in reasons if r != 'footer']:
                ver_changed += 1
            print(f'  synced({"+".join(reasons)}): {os.path.basename(fp)}')
    print(f'sync-footers: footer {changed}件 / 版数 {ver_changed}件 更新 '
          f'(CSS={sitelib.CSS_VERSION} JS={sitelib.JS_VERSION})')

if __name__ == '__main__':
    main()
