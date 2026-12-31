/**
 * winter-tool.js — 「地植えできる地域と品種」の頁の道具。
 *
 * 地域を選ぶと品種の置き場を、品種を選ぶと全国の地図を描き直す。
 * 最初の表示は scripts/wintertool.py が HTML に書いている。分け方(place)と地図の座標(xy)は
 * 向こうにも同じものがあり、wintertool.py --self-test が2つを突き合わせる。
 */
(function () {
  'use strict';

  var SCALE = 25.6;
  function r1(n) { return Math.round(n * 10) / 10; }
  function xy(lat, lng) {
    if (lat < 30 && lng < 132) return [r1(8 + (lng - 122.8) * 0.89 * 21.5), r1(10 + (30 - lat) * 21.5)];
    if (lat < 30) return null;
    return [r1(4 + (lng - 128.5) * 0.793 * SCALE), r1(4 + (45.7 - lat) * SCALE)];
  }
  // 温度はどれも10倍の整数。cls は練馬での置き場(0 雨ざらし・1 不織布・2 軒下・3 室内)
  function place(c, cls, rainOk, avg, low, homeAvg, homeLow) {
    var warm = low >= homeLow && avg >= homeAvg;
    if (cls === 3) {
      c += 28;
      return c <= low ? (rainOk ? 'out' : 'eave') : c <= avg ? 'cover' : 'in';
    }
    if (cls === 1) return low >= -30 ? 'out' : warm || c <= avg ? 'cover' : 'in';
    if (warm || c <= low) return cls === 0 ? 'out' : 'eave';
    return c <= avg ? 'cover' : 'in';
  }
  window.WT = { xy: xy, place: place };

  var $ = function (id) { return document.getElementById(id); };
  var src = $('wt-data');
  if (!src || !$('wt')) return;
  var D = JSON.parse(src.textContent);
  var NAMES = { out: '地植えできる', eave: '軒下なら外に置ける', cover: '寒い夜だけ覆う', in: '冬は室内に入れる' };
  var KEYS = ['out', 'eave', 'cover', 'in'];
  var KEY = 'aen_winter_area';
  var kind = 'a', at = D.home, row = +$('wt-var').value;

  var HOME = D.s[D.home];
  function at_(v, s) { return place(v[1], v[2], v[3], s[4], s[5], HOME[4], HOME[5]); }
  function deg(t) { return (t < 0 ? '−' : '') + (Math.abs(t) / 10).toFixed(1) + '℃'; }
  function el(tag, text, cls) {
    var e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }

  function fillStations(pref) {
    var sel = $('wt-st'), box = sel, area = null;
    sel.textContent = '';
    D.s.forEach(function (s, i) {
      if (s[1] !== pref) return;
      if (s[7] != null && s[7] !== area) {
        area = s[7];
        box = el('optgroup');
        box.label = D.ar[area];
        sel.appendChild(box);
      }
      var o = el('option', s[0]);
      o.value = i;
      box.appendChild(o);
    });
  }

  function drawGroups() {
    var s = D.s[at], box = $('wt-gs');
    var opened = {};
    box.querySelectorAll('details').forEach(function (d, i) { opened[KEYS[i]] = d.open; });
    box.textContent = '';
    KEYS.forEach(function (k) {
      var n = 0, by = {};
      D.v[kind].forEach(function (v) {
        if (at_(v, s) !== k) return;
        n += v[4];
        (by[v[1]] = by[v[1]] || []).push(v[0]);
      });
      var d = el('details', null, 'wt-g wt-' + k), h = el('summary');
      d.open = !!opened[k];
      h.appendChild(el('b', NAMES[k]));
      h.appendChild(el('span', n + '品種'));
      d.appendChild(h);
      if (n) {
        var dl = el('dl');
        Object.keys(by).map(Number).sort(function (a, b) { return a - b; }).forEach(function (c) {
          var line = el('div');
          line.appendChild(el('dt', deg(c)));
          line.appendChild(el('dd', by[c].join('、')));
          dl.appendChild(line);
        });
        d.appendChild(dl);
      } else {
        d.appendChild(el('p', '当てはまる品種はありません'));
      }
      box.appendChild(d);
    });
  }

  function drawMap() {
    var v = D.v.a[row], d = { out: '', eave: '', cover: '', in: '' }, n = { out: 0, eave: 0, cover: 0, in: 0 };
    D.s.forEach(function (s) {
      var k = at_(v, s), p = xy(s[2] / 100, s[3] / 100);
      n[k]++;
      if (p) d[k] += 'M' + p[0] + ' ' + p[1] + 'h0';
    });
    KEYS.forEach(function (k) {
      document.querySelector('#wt-map path.wt-' + k).setAttribute('d', d[k]);
      $('wt-n-' + k).textContent = n[k] + '地点';
      $('wt-n-' + k).parentNode.hidden = !n[k];
    });
    drawHere();
  }

  function drawHere() {
    var s = D.s[at], p = xy(s[2] / 100, s[3] / 100), h = $('wt-here'), sel = $('wt-var');
    h.style.display = p ? '' : 'none';
    if (p) { h.setAttribute('cx', p[0]); h.setAttribute('cy', p[1]); }
    var v = D.v.a[row], name = sel.options[sel.selectedIndex].text;
    $('wt-say').textContent = name + '(' + deg(v[1]) + ')は、' + s[0] + 'では「' + NAMES[at_(v, s)] + '」';
  }

  function drawArea() {
    var s = D.s[at], p = D.p[s[1]];
    $('wt-low').textContent = deg(s[5]);
    $('wt-year').textContent = (2000 + s[6]) + '年';
    $('wt-avg').textContent = deg(s[4]);
    $('wt-ev').textContent = p[0] + 'の植物イベント';
    $('wt-ev').href = '/pref/' + p[1] + '/';
    drawGroups();
    drawHere();
    week();
  }

  function choose(i, keep) {
    at = i;
    var s = D.s[i];
    if ($('wt-pref').selectedIndex !== order.indexOf(s[1])) $('wt-pref').selectedIndex = order.indexOf(s[1]);
    fillStations(s[1]);
    $('wt-st').value = i;
    if (keep) { try { localStorage.setItem(KEY, p0(i)); } catch (e) { /* 保存できない環境では毎回選ぶ */ } }
    drawArea();
  }
  function p0(i) { return D.p[D.s[i][1]][0] + ' ' + D.s[i][0]; }

  // 県の並びは、観測所のある県だけ(HTML の select と同じ)
  var order = [];
  D.p.forEach(function (p, i) { if (D.s.some(function (s) { return s[1] === i; })) order.push(i); });
  // 県を選んだときに最初に出す観測所。県庁所在地の気象台
  function firstOf(pref) {
    var name = D.cap[pref], hit = -1;
    D.s.forEach(function (s, i) { if (s[1] === pref && (hit < 0 || s[0] === name)) hit = (s[0] === name || hit < 0) ? i : hit; });
    return hit;
  }

  function near(lat, lng) {
    var best = 0, d = 1e9, k = Math.cos(lat * Math.PI / 180);
    D.s.forEach(function (s, i) {
      var a = s[2] / 100 - lat, b = (s[3] / 100 - lng) * k, q = a * a + b * b;
      if (q < d) { d = q; best = i; }
    });
    return best;
  }

  // 気象庁の予報(7日ぶんの最低気温)。読めないときは何も出さない
  var cache = {}, asked = 0;
  function week() {
    var box = $('wt-week'), s = D.s[at], pts = D.f.filter(function (f) { return f[5] === s[1]; });
    if (!pts.length) { box.hidden = true; return; }
    var dist = function (f) { var a = f[3] - s[2], b = (f[4] - s[3]) * 0.8; return a * a + b * b; };
    pts.sort(function (a, b) { return dist(a) - dist(b); });
    var file = pts[0][0], my = ++asked;
    var got = cache[file] || (cache[file] = fetch('https://www.jma.go.jp/bosai/forecast/data/forecast/' + file + '.json')
      .then(function (r) { if (!r.ok) throw 0; return r.json(); }));
    got.then(function (j) {
      if (my !== asked) return;
      var mins = {}, name = '';
      var pick = function (areas) {
        for (var i = 0; i < pts.length; i++) {
          for (var k = 0; k < areas.length; k++) if (areas[k].area.code === pts[i][1]) return areas[k];
        }
        return null;
      };
      var w = j[1].timeSeries[1], a = pick(w.areas);
      if (!a) { box.hidden = true; return; }
      name = a.area.name;
      w.timeDefines.forEach(function (t, i) { mins[t.slice(0, 10)] = a.tempsMin[i]; });
      var t3 = j[0].timeSeries[2], b = t3 && t3.areas.filter(function (x) { return x.area.code === a.area.code; })[0];
      if (b) t3.timeDefines.forEach(function (t, i) { if (t.slice(11, 13) === '00' && mins[t.slice(0, 10)] === '') mins[t.slice(0, 10)] = b.temps[i]; });
      var days = Object.keys(mins).sort().filter(function (k) { return mins[k] !== '' && mins[k] != null; });
      if (!days.length) { box.hidden = true; return; }
      box.textContent = '';
      box.appendChild(el('p', 'この先の最低気温の予報(' + name + '、気象庁 ' + (+j[0].reportDatetime.slice(5, 7)) + '月' + (+j[0].reportDatetime.slice(8, 10)) + '日' + (+j[0].reportDatetime.slice(11, 13)) + '時発表)'));
      var ol = el('ol');
      days.forEach(function (k) {
        var li = el('li', (+k.slice(5, 7)) + '/' + (+k.slice(8, 10)));
        li.appendChild(el('b', String(mins[k]).replace('-', '−') + '°'));
        ol.appendChild(li);
      });
      box.appendChild(ol);
      box.hidden = false;
    }).catch(function () { if (my === asked) box.hidden = true; });
  }

  // 品種の選択肢を全部に広げる
  (function () {
    var sel = $('wt-var');
    var opts = D.n.map(function (x) { return [x[0], x[1]]; });
    opts.sort(function (a, b) { return a[0].localeCompare(b[0], 'ja'); });
    opts.forEach(function (o) { var e = el('option', o[0]); e.value = o[1]; sel.appendChild(e); });
    sel.addEventListener('change', function () { row = +sel.value; drawMap(); track('variety', sel.options[sel.selectedIndex].text); });
  })();

  function track(what, value) {
    if (typeof window.gtag === 'function') window.gtag('event', 'winter_tool', { role: what, dest: value });
  }

  $('wt-pref').addEventListener('change', function () { choose(firstOf(order[this.selectedIndex]), true); track('area', D.p[D.s[at][1]][0]); });
  $('wt-st').addEventListener('change', function () { choose(+this.value, true); track('area', D.p[D.s[at][1]][0]); });
  document.querySelectorAll('.wt-tabs button').forEach(function (b) {
    b.addEventListener('click', function () {
      kind = b.dataset.kind;
      document.querySelectorAll('.wt-tabs button').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
      drawGroups();
    });
  });
  if (navigator.geolocation) {
    $('wt-geo').hidden = false;
    $('wt-geo').addEventListener('click', function () {
      navigator.geolocation.getCurrentPosition(function (g) { choose(near(g.coords.latitude, g.coords.longitude), true); track('area', '現在地'); });
    });
  }
  $('wt-map').querySelector('svg').addEventListener('click', function (e) {
    var b = this.getBoundingClientRect(), k = 360 / b.width, x = (e.clientX - b.left) * k, y = (e.clientY - b.top) * k, best = -1, d = 144;
    D.s.forEach(function (s, i) {
      var p = xy(s[2] / 100, s[3] / 100);
      if (!p) return;
      var q = (p[0] - x) * (p[0] - x) + (p[1] - y) * (p[1] - y);
      if (q < d) { d = q; best = i; }
    });
    if (best >= 0) choose(best, true);
  });

  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) { /* 読めなければ練馬のまま */ }
  var start = D.home;
  if (saved) D.s.some(function (s, i) { if (p0(i) === saved) { start = i; return true; } return false; });
  if (start !== D.home) choose(start, false); else { fillStations(D.s[at][1]); $('wt-st').value = at; week(); }
})();
