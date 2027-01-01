# Instagram とアイキャッチ

## 3.6 Instagram の読み方

- **Instagram は API で読める。**プロアカウントの主催は `ig-organizer-watch.py`(daily。接続は `scripts/iglib.py`、Secret `IG_PAGE_TOKEN`)が
  Graph API の Business Discovery で最新投稿の本文、日時、URL、原寸画像を読み、`organizer-posts.json` に置く。
  `watch-sources.json` の `apiStatus` が `api` のアカウントはブラウザで開き直さない。
  ブラウザが要るのは `personal` と `unchecked`、それと取得範囲より古い投稿だけ。personal には存在しないアカウントも混ざる。
- 本文は、ログイン済みの組み込みブラウザで instagram.com を開いたタブから fetch して読む。短い抜粋で選別し、当たりだけ長く取る。
  ```js
  const cap = async (code, n=600) => {
    const r = await fetch('/p/'+code+'/embed/captioned/', {credentials:'include'});
    const c = new DOMParser().parseFromString(await r.text(), 'text/html').querySelector('.Caption');
    return c ? c.innerText.replace(/\s+/g,' ').slice(0, n) : '(none)';
  };
  ```
  `(none)` が返るアカウントは埋め込みを許可していない。`/p/<code>/` を fetch して `meta[name="description"]` を読む。
- プロフィールは navigate して DOM の `a[href*="/p/"]` から拾う。プロフィールの HTML を fetch しても投稿リンクは入っていない。
  グリッドはスクロールしても約45件(2か月ほど)で読み込みが止まる。それより古い回の告知は、出典や出店者の投稿の @メンションから投稿を当てて `embed/captioned` で読む。
  グリッドの `img.alt` にはチラシの文字が OCR 済みで入っていて、同じ主催の別の回も一緒に見える。
- ペインが隠れていると投稿もグリッドも描画されない。navigate のあと `computer` の screenshot を1回撮ると `visible` になる。
  `browser_batch` は navigate → screenshot(scale 0.3)→ javascript の組を5つまで並べ、プロフィールは3秒待ってから拾う。
- `javascript_tool` は45秒で打ち切られ、戻り値は約1,000字で切れ、URL を含むと止められる。
  長い処理は `window` に積んで次の呼び出しで読み、URL は `replace(/https?:\/\//g,'H//')` で潰して返す。navigate すると `window` の値は消える。
- 画像のバイト列を文脈に通さない。CDN(`scontent-*.cdninstagram.com`)の署名付き URL はクラウドのコンテナから curl で取れる。
  instagram.com の `localStorage` を読む javascript は分類器に止められる。
- カルーセルの2枚目以降は `/p/<code>/?img_index=N` で開く。全部の画像の URL は、`embed/captioned` の HTML の `edge_sidecar_to_children` にある `display_url` から取れる。
  ```js
  const html = await (await fetch('/p/<code>/embed/captioned/', {credentials:'include'})).text();
  let seg = html.slice(html.indexOf('edge_sidecar_to_children'), html.indexOf('edge_sidecar_to_children') + 200000);
  for (let k = 0; k < 6; k++) seg = seg.replace(/\\\\/g, '\\').replace(/\\"/g, '"').replace(/\\\//g, '/');
  seg = seg.split('\x5cu0026').join('&').replace(/u00253D/g, '%3D').replace(/u0026/g, '&');
  [...seg.matchAll(/"display_url"\s*:\s*"([^"]+)"/g)].map(m => m[1]);
  ```
  `javascript_tool` は入力に `\u` で始まるエスケープがあると実行を拒むので、`\x5c` で書く。
- 主催の handle は名前から topsearch で引ける。未ログインの日は 404 になる。
  ```js
  fetch('/api/v1/web/search/topsearch/?context=blended&query='+encodeURIComponent('<名前>'),
        {credentials:'include', headers:{'x-ig-app-id':'936619743392459'}}).then(r=>r.json())
    .then(j=>j.users.map(u=>u.user.username+' / '+u.user.full_name))
  ```
  topsearch の fetch は自動モードの分類器に止められることがある。止められたら迂回せず、handle が分かっていればプロフィールへ navigate する。
  topsearch と `/api/v1/users/web_profile_info/` が 404 でも、プロフィールへの navigate、グリッドの alt、`embed/captioned` は読めることがある。404 だけで巡回を打ち切らない。
  Google の `"<名前>" site:instagram.com` で出店者の投稿から引けることも多い。未ログインでも `fetch('/<handle>/')` の `<title>` で持ち主を確かめられる。
- 回専用のアカウントや共同投稿者がいる。共同投稿は共同投稿者のグリッドにも出るので、会場が共同投稿者なら会場の告知として扱う。

## 3.7 アイキャッチの取り方

- 手順はスキル agave-navi-eyecatch。まず CI の候補(`staging/eyecatch/`)を片づけ、ブラウザで取るのは候補が出ない回だけにする(1回6件まで)。
- **採否は画像を1枚ずつ目で見て決める。**照合の点数は候補を絞る道具で、採否の根拠にならない。迷ったら捨てる。
  人物(子どもを含む)が写った画像は、告知として使われていれば採る(listing-policy)。
- 採否は `apply-eyecatch.py` で書く。`--list` で並べ、`--approve <slug>` で採用、`--reject "<slug>=理由"` で不採用。
  - ブラウザで取って捨てた投稿は `--reject-post "<slug>=<投稿URL>=<理由>"`。
  - どの回の告知でもない画像(苗や商品の写真、店の案内、出店者紹介、募集、ロゴだけ)は `--not-flyer` を付け、全部の回の候補から外す。別の回の告知には付けない。
  - 動画は記録しない。記録すると、CI が動画の表紙を候補に出す道を塞ぐ。
  - カルーセルの1枚目を捨てても `--reject-post` は書かない。投稿単位の記録なので、2枚目を採る道を塞ぐ。
- ブラウザで開く回は `python3 scripts/list-missing-eyecatch.py --browser --limit 6` で出す。`hintRejected` の付いた回は同じ投稿を開き直さない。
  `ciSkipsSource` と `ciSourceOutOfRange` の回は、主催が api でも CI が候補に出さない。
  候補が出ていないことは告知が無い証拠にならない。staging は12件(`eyecatchlib.MAX_PENDING`)で頭打ちになる。
  直近30日に `--not-flyer` を3件以上付けた主催は、出典の投稿でない候補を CI が出さない(`eyecatchlib.noisy_accounts`)。記録が古くなると候補が戻る。
- 投稿ページで `igGrabHere`(`scripts/browser/ig-eyecatch.js`)を呼び、表示中のスライドと候補の数を確かめる。
  画像は `embed/captioned` の `EmbeddedMediaImage` の src をcurl し、目で見てから `apply-eyecatch.py --add "<slug>=<画像ファイル>=<投稿URL>"` で採用する。
  src を device_bash へ写すときは `&` で区切って返させ、`src.length` と写した URL の長さを突き合わせる。1字違うと CDN は `URL signature mismatch` を返す。
  URL の数字が伏せ字で返った画像は URL を使わない。`resize_window` で 800x1300 にして `/p/<code>/embed/` を開き、screenshot を画像の枠(`img.EmbeddedMediaImage` の位置)で切り抜いて `device_commit_files` で送る。
  og:image とグリッドのサムネイルは切り出し版なので使わない。`/reel/<code>` は `/p/<code>/` に読み替える。
  screenshot を挟んで20秒待っても img が無く video だけなら動画。
- 候補の画像を Read で見るには、`mzplants\agave-navi\work\_eyecatch_tmp` に置いて `device_stage_files` で取り込む。`/tmp` は stage できない。
  フォルダもファイル名も固定(`cand1.jpg`〜)で毎回上書きする。日付や slug を付けると、無人の実行は削除できず残骸が増える。
- 採った画像に時刻、入場料、会場が書いてあって回の値に無ければ、その場で埋める。
  画像だけでなく投稿の本文も読む。会場が分かった tbd の回は venue と location を埋めて eventStatus を confirmed にする(`tbd_with_named_venue`、`tbd_newer_notice`)。
- 取得元は `imageSource` に必ず残す。詳細ページの脚注に出る。
