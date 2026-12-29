// 讀音校正 1.2.7 前端。只連本機服務（CSP connect-src 'self' 與同一個服務的 ws://），不載入任何外部資源。
// 所有文字都用 textContent 放進頁面（不拼 innerHTML），稿件裡的 <…> 不會被當成 HTML。
'use strict';
(function () {
  var THEME_KEY = 'ttsproof-theme';
  var ICON = { pending: '●', confirmed: '✓', skipped: '−', later: '↷' };
  var STATE_LABEL = { pending: '待確認', confirmed: '已確認', skipped: '已略過', later: '之後再看' };
  var FILTERS = [['all', '全部'], ['pending', '待確認'], ['later', '之後再看'], ['confirmed', '已確認'], ['skipped', '已略過']];
  var APP_V = '1.2.9';         // 1.2.7：網頁程式（app.js）自己的版號；和服務的不同＝吃到舊的檔或分頁從舊版開到現在 → 提示重新整理
  var SERVER_V = null, SKILL_V = null;
  var app = document.getElementById('app');
  var player = document.getElementById('player');

  // ---------------------------------------------------------------- 工具
  function h(tag, attrs) {
    var el = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), guarded(v, k));
      else el.setAttribute(k, v === true ? '' : v);
    });
    for (var i = 2; i < arguments.length; i++) add(el, arguments[i]);
    return el;
  }
  // 1.2.6：可以一次放好幾個（add(el, a, b, c)）。1.2.5 以前只放第一個，其餘悄悄丟掉——匯入詞表的結果畫面只剩標題、沒有「完成」
  function add(el) {
    for (var i = 1; i < arguments.length; i++) {
      var kid = arguments[i];
      if (kid === null || kid === undefined || kid === false) continue;
      if (Array.isArray(kid)) { kid.forEach(function (k) { add(el, k); }); continue; }
      el.appendChild(typeof kid === 'string' ? document.createTextNode(kid) : kid);
    }
  }
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); }
  // ---------------------------------------------------------------- 1.2.7：提示、例外不靜默
  // 短暫提示（畫面下方、約 5 秒、不擋按鈕）與常駐提示（畫面上方、按 ✕ 才關：初始化失敗、按鈕的動作丟例外、版號不同）
  var toastTimer = null, alerts = {};
  function box(id, cls) { var b = document.getElementById(id); if (!b) { b = document.createElement('div'); b.id = id; b.className = cls; document.body.appendChild(b); } return b; }
  function toast(text, cls, ms) {
    try {
      var b = box('toast', 'toast');
      clear(b); b.className = 'toast ' + (cls || 'info'); b.setAttribute('role', cls === 'err' ? 'alert' : 'status');
      b.appendChild(document.createTextNode(text)); b.hidden = false;
      clearTimeout(toastTimer); toastTimer = setTimeout(function () { b.hidden = true; }, ms || 5000);
    } catch (e) { /* 提示本身失敗：不再往外丟 */ }
  }
  function alertTop(key, text, cls) {
    try {
      var b = box('alerts', 'alerts');
      if (alerts[key]) alerts[key].remove();
      var row = document.createElement('div'); row.className = 'alert ' + (cls || 'err'); row.setAttribute('role', 'alert'); row.setAttribute('data-key', key);
      var sp = document.createElement('span'); sp.textContent = text; row.appendChild(sp);
      var x = document.createElement('button'); x.type = 'button'; x.className = 'btn tiny'; x.setAttribute('aria-label', '關閉這個提示'); x.textContent = '✕';
      x.addEventListener('click', function () { row.remove(); delete alerts[key]; });
      row.appendChild(x); b.appendChild(row); alerts[key] = row;
    } catch (e) { /* 忽略 */ }
  }
  window.__ttsproofAlerts = function () { return Object.keys(alerts); };     // 測試用：只讀
  // kind：init（畫面的某一部分沒載入）或 handler（按鈕的動作丟例外）；id 是固定的英文名稱（寫進記錄），label 是畫面上的名稱
  function failed(kind, id, label, err, el) {
    var type = (err && err.name) || 'Error';
    try {
      diag({ kind: kind, step: id, where: el && el.tagName ? whereOf(el) : '', msg: String(err && err.message || err).slice(0, 300),
        stack: err && err.stack ? String(err.stack).slice(0, 1500) : '' });
    } catch (e) { /* 忽略 */ }
    alertTop(kind + '-' + id, kind === 'init'
      ? '畫面的「' + label + '」沒有正常載入（' + type + '）：其他按鈕仍可以用。已寫進診斷記錄；請重新整理（Ctrl+F5），還是一樣請按「匯出診斷資料…」。'
      : '剛才按的「' + label + '」沒有完成（程式錯誤 ' + type + '）：其他按鈕仍可以用。已寫進診斷記錄；請重新整理（Ctrl+F5）後再試，還是一樣請按「匯出診斷資料…」。');
  }
  function guarded(fn, ev) {
    return function () {
      try { return fn.apply(this, arguments); } catch (err) {
        var lb = this && this.textContent ? String(this.textContent).trim().slice(0, 20) : ev;
        failed('handler', ev.slice(2), lb || ev, err, this);
      }
    };
  }
  // 畫面的一部分：失敗只少這一塊（寫出原因、寫進記錄），其他照常（1.2.6 以前工具列只要一個選單出錯就整排沒有）
  function part(id, label, fn) {
    try {
      if (window.__ttsproofFail && window.__ttsproofFail.indexOf(id) >= 0) throw new Error('test fault ' + id);    // 測試用：模擬某一步失敗
      return fn();
    } catch (err) { failed('init', id, label, err); return null; }
  }
  function checkVersion(v, skill) {
    if (skill) SKILL_V = skill;
    if (!v) return;
    SERVER_V = v;
    if (v === APP_V || alerts.version) return;
    alertTop('version', '網頁程式（app.js）是 ' + APP_V + '，讀音校正服務是 ' + v + '：畫面可能是舊的。請重新整理（Ctrl+F5）。', 'warn');
    try { diag({ kind: 'version', msg: 'app ' + APP_V + ' server ' + v }); } catch (e) { /* 忽略 */ }
  }
  // 把 from 的子節點一次換進 el（el 本身留著）。拿掉與放入在同一個動作裡、中間不排版，捲動容器的位置就不會被歸零；
  // 新內容比較短時，瀏覽器自己把位置夾在最下方。
  function swapKids(el, from) {
    var f = document.createDocumentFragment();
    while (from.firstChild) f.appendChild(from.firstChild);
    if (el.replaceChildren) el.replaceChildren(f); else { clear(el); el.appendChild(f); }
  }
  // ---------------------------------------------------------------- 診斷回報（1.2.6）
  // 前端的錯誤、請求失敗（不是 2xx）、按鈕按下後約 10 秒畫面都沒有變化 → POST /api/client-log，寫進讀音校正的診斷記錄（標 client）。
  // 一次最多 20 筆、每分鐘最多 30 筆；服務連不上時先留在這個頁面（最多 50 筆），重新連上後再送。不送句子以外的內容也會在服務端遮掉。
  var diagQ = [], diagBusy = false, diagTimes = [];
  var STUCK_MS = window.__ttsproofStuckMs || 10000;
  var rawFetch = window.fetch.bind(window);
  function pathOf(u) { try { return new URL(u, location.href).pathname; } catch (e) { return String(u).slice(0, 100); } }
  function diag(ev) {
    var now = Date.now();
    diagTimes = diagTimes.filter(function (t) { return now - t < 60000; });
    if (diagTimes.length >= 30) return;
    diagTimes.push(now);
    ev.at = new Date().toISOString(); ev.page = location.pathname; ev.appv = APP_V;
    diagQ.push(ev);
    if (diagQ.length > 50) diagQ.splice(0, diagQ.length - 50);
    flushDiag();
  }
  function flushDiag() {
    if (diagBusy || !diagQ.length) return;
    var batch = diagQ.splice(0, 20);
    diagBusy = true;
    rawFetch('/api/client-log', { method: 'POST', credentials: 'same-origin', headers: { 'X-TPP': '1', 'X-TPP-V': APP_V, 'Content-Type': 'application/json' }, body: JSON.stringify({ events: batch }) })
      .then(function (r) { diagBusy = false; if (r.status === 0 || r.status >= 500) diagQ = batch.concat(diagQ).slice(-50); else if (diagQ.length) flushDiag(); })
      .catch(function () { diagBusy = false; diagQ = batch.concat(diagQ).slice(-50); });     // 連不上：留著，下次再送
  }
  setInterval(flushDiag, 5000);
  window.fetch = function (u, o) {
    var p = pathOf(u), m = (o && o.method) || 'GET', t0 = Date.now();
    return rawFetch(u, o).then(function (r) {
      if (!r.ok && p !== '/api/client-log') diag({ kind: 'fetch', method: m, url: p, status: r.status, ms: Date.now() - t0 });
      return r;
    }, function (e) {
      if (p !== '/api/client-log') diag({ kind: 'fetch', method: m, url: p, status: 0, ms: Date.now() - t0, msg: String(e && e.message || e).slice(0, 200) });
      throw e;
    });
  };
  window.addEventListener('error', function (e) {
    diag({ kind: 'error', msg: String(e.message || '').slice(0, 300), src: pathOf(e.filename || ''), line: e.lineno || 0, col: e.colno || 0,
      stack: e.error && e.error.stack ? String(e.error.stack).slice(0, 1500) : '' });
  });
  window.addEventListener('unhandledrejection', function (e) {
    var r = e.reason;
    diag({ kind: 'rejection', msg: String(r && r.message || r).slice(0, 300), stack: r && r.stack ? String(r.stack).slice(0, 1500) : '' });
  });
  function whereOf(el) {         // 按鈕在哪（只用 id、class、第幾個：不送畫面文字到預設記錄）
    var parts = [], x = el;
    for (var i = 0; x && x !== document.body && i < 4; i++, x = x.parentElement) {
      parts.unshift(x.tagName.toLowerCase() + (x.id ? '#' + x.id : '') + (x.className && typeof x.className === 'string' ? '.' + x.className.trim().split(/\s+/).slice(0, 2).join('.') : ''));
    }
    return parts.join('>').slice(0, 200);
  }
  function blockedClick(ov) {
    var job = ov.id === 'job-ov';
    toast(job ? '進度視窗開著：要回到校正畫面請按「在背景繼續（關閉這個視窗）」，工作不會中斷；頂端的按鈕照常可以按。'
      : '對話框開著：先按對話框裡的按鈕（例如「取消」「關閉」），再按後面的畫面。', 'warn');
    var dlg = ov.querySelector('.dialog');
    if (dlg) { dlg.classList.remove('nudge'); void dlg.offsetWidth; dlg.classList.add('nudge'); }
    diag({ kind: 'blocked', where: job ? 'job-ov' : (ov.getAttribute('aria-label') ? 'overlay' : 'alert'), msg: 'click outside dialog' });
  }
  document.addEventListener('pointerup', function (e) {      // 停用的按鈕：瀏覽器不送 click，這裡寫出原因（按鈕的說明）
    var b = e.target && e.target.closest ? e.target.closest('button') : null;
    if (!b || !b.disabled) return;
    toast((b.title ? b.title : '這個按鈕現在不能按') + '。', 'warn');
    diag({ kind: 'blocked', where: whereOf(b), msg: 'disabled button' });
  }, true);
  document.addEventListener('click', function (e) {     // 按鈕按下後約 10 秒畫面都沒有變化：記一筆（例：按了「確定寫入」沒反應）
    if (e.target && e.target.classList && e.target.classList.contains('overlay')) { blockedClick(e.target); return; }
    var btn = e.target && e.target.closest ? e.target.closest('button') : null;
    if (!btn || btn.disabled || !window.MutationObserver) return;
    var changed = false, t0 = Date.now();
    var mo = new MutationObserver(function () { changed = true; mo.disconnect(); });
    mo.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
    setTimeout(function () {
      mo.disconnect();
      if (!changed && document.body.contains(btn)) diag({ kind: 'stuck', where: whereOf(btn), ms: Date.now() - t0, text: (btn.textContent || '').slice(0, 40) });
    }, STUCK_MS);
  }, true);
  window.__ttsproofDiag = function () { return { queued: diagQ.length, busy: diagBusy }; };   // 測試用：只讀

  function api(method, url, body) {
    var opt = { method: method, credentials: 'same-origin', headers: { 'X-TPP': '1', 'X-TPP-V': APP_V } };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    return fetch(url, opt).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (j) { return { status: r.status, ok: r.ok, data: j }; });
    }).catch(function () { return { status: 0, ok: false, data: null }; });
  }
  function why(r, fallback) {
    if (r.status === 0) { live.check(); return '連不上讀音校正（服務可能已結束：按畫面上方的「重新連線」，或從右鍵重新開啟這份）'; }
    return (r.data && (r.data.message || r.data.error)) || fallback || ('HTTP ' + r.status);
  }
  function hhmmss(iso) { return iso ? iso.slice(11, 19) : ''; }
  function ymdhm(iso) { return iso ? iso.slice(0, 16).replace('T', ' ') : ''; }
  function initTheme() {
    var t = null;
    if (/#(light|dark)/.test(location.hash)) t = location.hash.match(/#(light|dark)/)[1];
    else { try { t = localStorage.getItem(THEME_KEY); } catch (e) { /* 沒有儲存空間：用預設深色 */ } }
    if (t === 'light' || t === 'dark') document.documentElement.setAttribute('data-theme', t);
  }
  function toggleTheme() {
    var t = document.documentElement.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', t);
    try { localStorage.setItem(THEME_KEY, t); } catch (e) { /* 忽略 */ }
  }
  function themeBtn() {
    return h('button', { class: 'btn tiny', type: 'button', title: '切換深色／淺色', 'aria-label': '切換深色／淺色', onclick: toggleTheme }, '◐ 深淺');
  }
  initTheme();

  // ---------------------------------------------------------------- 播放
  // 1.2.3：先跳到範圍開頭（seeked）才開始播；播到範圍結尾就停：每一幀檢查（requestAnimationFrame），
  // 分頁在背景時另有計時器與 timeupdate。nowPlay＝正在播的是哪一段文字（畫面下方的播放列）。
  var playing = null, nowPlay = null, rafId = 0, stopTimer = null;
  var END_EPS = 0.004;
  function clearWatch() {
    if (rafId) cancelAnimationFrame(rafId);
    if (stopTimer) clearTimeout(stopTimer);
    rafId = 0; stopTimer = null;
  }
  function stopAudio() { clearWatch(); try { player.pause(); } catch (e) { /* 忽略 */ } playing = null; setNow(null); }
  function play(url, start, end, onEnd, info) {
    stopAudio();
    var tag = {};
    playing = tag;
    start = start || 0; end = end || 0;
    if (info && info.refine) {     // 合成音、稿件音檔：時間戳／字幕時間前後常有靜音 → 用聲音的能量收到文字前後 30 ms
      setNow({ label: info.label, text: info.text, k: info.k, start: start, end: end });
      refine(url, start, end).then(function (r) {
        if (playing !== tag) return;
        playing = null;
        play(url, r[0], r[1], onEnd, { label: info.label, text: info.text, k: info.k });
      });
      return;
    }
    var done = function () {
      if (playing !== tag) return;
      clearWatch();
      try { player.pause(); } catch (e) { /* 忽略 */ }
      playing = null; setNow(null);
      if (onEnd) onEnd();
    };
    var reached = function () { return end && player.currentTime >= end - END_EPS; };
    var frame = function () { if (playing !== tag) return; if (reached()) { done(); return; } rafId = requestAnimationFrame(frame); };
    var tick = function () {
      if (playing !== tag) return;
      var left = end - player.currentTime;
      if (left <= END_EPS) { done(); return; }
      stopTimer = setTimeout(tick, Math.max(4, Math.min(left * 1000 / (player.playbackRate || 1) - 8, 200)));
    };
    var go = function () {
      if (playing !== tag) return;
      var p = player.play();
      if (p && p.catch) p.catch(function () { /* 使用者沒有互動前瀏覽器可能拒絕播放 */ });
    };
    player.onplaying = function () { if (playing !== tag || !end) return; clearWatch(); rafId = requestAnimationFrame(frame); tick(); };
    player.ontimeupdate = function () { if (playing === tag && reached()) done(); };
    player.onended = function () { if (playing === tag) done(); };
    player.onseeked = null;
    player.onloadedmetadata = function () {
      if (playing !== tag) return;
      if (start > 0) {
        player.onseeked = function () { player.onseeked = null; go(); };
        try { player.currentTime = start; } catch (e) { player.onseeked = null; go(); }
      } else go();
    };
    player.preload = 'auto';
    player.src = url;
    setNow(info ? { label: info.label, text: info.text, k: info.k, start: start, end: end } : null);
  }
  function audioUrl(key) { return '/api/doc/' + S.id + '/audio/' + key; }
  // 1.2.3：聲音的能量（10 ms 一框，dB）。在瀏覽器裡解碼（Web Audio），只對合成音與稿件音檔用；同一個檔只解一次。
  var energyCache = {}, energyKeys = [];
  function energyOf(url) {
    if (energyCache[url]) return energyCache[url];
    var OAC = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    var pr = !OAC ? Promise.reject(new Error('no web audio')) : fetch(url, { credentials: 'same-origin', headers: { 'X-TPP': '1', 'X-TPP-V': APP_V } }).then(function (r) {
      if (!r.ok) throw new Error('http ' + r.status);
      return r.arrayBuffer();
    }).then(function (buf) {
      return new Promise(function (ok, bad) { var p = new OAC(1, 16000, 16000).decodeAudioData(buf, ok, bad); if (p && p.catch) p.catch(bad); });
    }).then(function (ab) {
      var x = ab.getChannelData(0), hop = Math.max(1, Math.round(ab.sampleRate / 100)), n = Math.floor(x.length / hop), db = new Float32Array(n);
      for (var i = 0; i < n; i++) { var e = 0; for (var j = i * hop; j < (i + 1) * hop; j++) e += x[j] * x[j]; db[i] = 10 * Math.log10(e / hop + 1e-10); }
      var srt = Array.prototype.slice.call(db).sort(function (a, b) { return a - b; });
      var pct = function (q) { return srt[Math.min(srt.length - 1, Math.floor(q * srt.length))]; };
      var thr = Math.max(pct(0.1) + 8, pct(0.9) - 35), runs = [], s0 = -1;
      for (var k = 0; k <= n; k++) {
        if (k < n && db[k] >= thr) { if (s0 < 0) s0 = k; } else if (s0 >= 0) { runs.push([s0 / 100, k / 100]); s0 = -1; }
      }
      var merged = [];      // 中間不到 0.2 秒的停頓併成一段
      runs.forEach(function (r) { var l = merged[merged.length - 1]; if (l && r[0] - l[1] < 0.2) l[1] = r[1]; else merged.push(r); });
      return { runs: merged.filter(function (r) { return r[1] - r[0] >= 0.03; }), dur: n / 100 };
    });
    energyCache[url] = pr;
    energyKeys.push(url);
    if (energyKeys.length > 12) delete energyCache[energyKeys.shift()];
    return pr;
  }
  // 範圍 [start, end]（end＝0：到檔尾）→ 收到這段文字的語音前後 30 ms；和範圍重疊太少的語音段（前後句）不算；看起來不對就照原範圍
  function refine(url, start, end) {
    return energyOf(url).then(function (E) {
      var a = start, b = end > 0 ? end : E.dur;
      var hit = E.runs.filter(function (r) { var ov = Math.min(r[1], b) - Math.max(r[0], a); return ov >= Math.min(0.2, 0.5 * (r[1] - r[0])); });
      if (!hit.length) return [start, end];
      var on = hit[0][0], off = hit[hit.length - 1][1];
      if (on < a - 0.4 || on > a + 1.5 || off > b + 0.4 || off < b - 2.5 || off <= on) return [start, end];
      return [Math.max(0, on - 0.03), Math.min(E.dur, off + 0.03)];
    }).catch(function () { return [start, end]; });
  }
  // info：{label, text（這次播的文字）, k（這個字在 text 裡的位置）, refine（用能量收邊）}
  function playBtn(label, key, start, end, title, info) {
    if (!key) return null;
    var inf = info ? { label: label, text: info.text, k: info.k, refine: info.refine !== false } : null;
    return h('button', { class: 'btn tiny', type: 'button', title: title || label, 'data-play': label,
      onclick: function () { play(audioUrl(key), start, end, null, inf); } }, '▶ ' + label);
  }
  function secs(t) { return (Math.round(t * 100) / 100).toFixed(2); }
  // 播的文字：太長就只留這個字前後各 20 字（破音字一定看得到）
  function rangeNodes(text, k) {
    text = text || '';
    if (k === null || k === undefined || k < 0 || k >= text.length) return [text.length > 44 ? text.slice(0, 42) + '…' : text];
    var a = Math.max(0, k - 20), b = Math.min(text.length, k + 21);
    return [(a > 0 ? '…' : '') + text.slice(a, k), h('mark', { text: text.charAt(k) }), text.slice(k + 1, b) + (b < text.length ? '…' : '')];
  }
  function setNow(x) { nowPlay = x; paintNow(); }
  function paintNow() {
    var bar = document.getElementById('now-playing');
    if (!bar) return;
    clear(bar);
    bar.hidden = !nowPlay;
    if (!nowPlay) return;
    add(bar, [h('span', { class: 'lbl', text: '▶ 正在播：' + nowPlay.label }),
      nowPlay.text ? h('span', { class: 'txt' }, '「', rangeNodes(nowPlay.text, nowPlay.k), '」') : null,
      nowPlay.end ? h('span', { class: 'muted', text: secs(nowPlay.start) + '–' + secs(nowPlay.end) + ' 秒' }) : null,
      h('button', { class: 'btn tiny', type: 'button', onclick: function () { stopAudio(); } }, '■ 停止')]);
  }

  // ---------------------------------------------------------------- 和服務的連線（1.2.4）
  // 分頁開著就和服務保持一條長連線（WebSocket /api/live）：服務看「還有沒有分頁連著」決定要不要結束，
  // 不靠會被瀏覽器降頻、凍結的計時器。連線斷了自動重連；真的連不上時畫面上方寫原因，按「重新連線」再試。
  // 長連線連不上、但一般請求可以時（例如被防毒或代理擋下），改成每 30 秒送一次 /api/ping，並且每隔一段時間再試長連線。
  var live = (function () {
    var ws = null, doc = null, tries = 0, timer = null, hb = null, state = null, closing = false, leaving = false, lostAt = 0;
    var tabs = 0, tabsOk = 0, opened = 0;
    function wsUrl() { return (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/api/live' + (doc ? '?doc=' + doc : ''); }
    function start(id) {
      doc = id || null;
      connect();
      document.addEventListener('visibilitychange', function () { if (!document.hidden) wake(); });
      window.addEventListener('focus', wake);
      window.addEventListener('online', wake);
      window.addEventListener('pagehide', function () { leaving = true; });
      window.addEventListener('pageshow', function (e) { leaving = false; if (e.persisted) wake(); });
    }
    function wake() { if (!ws && state !== 'login') { tries = 0; connect(); } }
    function connect() {
      clearTimeout(timer); timer = null;
      if (ws) return;
      var s;
      try { s = new WebSocket(wsUrl()); } catch (e) { lost(); return; }
      ws = s;
      // 連不上的端點，瀏覽器會把之後的連線越拖越久（Chrome 實測）：5 秒還沒連上就當成失敗
      var guard = setTimeout(function () { if (s.readyState === 0) { s.onclose = null; try { s.close(); } catch (e) { /* 忽略 */ } if (ws === s) ws = null; lost(); } }, 5000);
      s.onopen = function () {
        clearTimeout(guard); opened++;
        if (opened > 1) diag({ kind: 'live', msg: 'reconnected', n: opened, ms: lostAt ? Date.now() - lostAt : 0 });
        lostAt = 0; tries = 0; closing = false; stopHb(); show(null); flushDiag();
      };
      s.onmessage = function (e) {
        var x = null;
        try { x = JSON.parse(e.data); } catch (err) { return; }
        if (!x) return;
        if (x.closing) closing = true;
        if (typeof x.doc_tabs === 'number') { tabs = x.doc_tabs; paint(); }
        if (x.version) checkVersion(x.version);
        if (x.job !== undefined && S) onJobPush(x.job, 'live');      // 1.2.7：背景工作的狀態（開始、進度、完成、失敗、取消）
        if (x.doc_job && !S) onHomeJob(x.doc_job);                  // 首頁：哪一份的工作
      };
      s.onclose = function () { clearTimeout(guard); if (ws === s) ws = null; if (!leaving) lost(); };
    }
    function lost() {
      tries++;
      if (!lostAt) lostAt = Date.now();
      api('POST', '/api/ping', {}).then(function (r) {
        if (ws && ws.readyState === 1) return;          // 這段時間已經重新連上
        if (r.ok && r.data && !r.data.closing) {         // 服務在，只是長連線不通：改用一般請求保持連著
          startHb(); show(null); retry(Math.min(60000, 2000 * tries)); return;
        }
        if (r.ok || closing) { show('closing'); return; }
        if (r.status === 401 || r.status === 403) { show('login'); return; }
        if (tries <= 3) { show('retry'); retry(1000 * tries); } else show('lost');
      });
    }
    function retry(ms) { clearTimeout(timer); timer = setTimeout(connect, ms); }
    function startHb() { if (!hb) hb = setInterval(function () { api('POST', '/api/ping', {}); }, 30000); }
    function stopHb() { if (hb) clearInterval(hb); hb = null; }
    // 使用者按的「重新連線」：先用一般請求問服務在不在（快）；在才連長連線，不在就直接回到原提示
    function again() {
      tries = 3; closing = false; show('retry');
      api('POST', '/api/ping', {}).then(function (r) {
        if (r.ok && r.data && !r.data.closing) { connect(); return; }
        tries = 4;
        show(r.ok ? 'closing' : (r.status === 401 || r.status === 403) ? 'login' : 'lost');
      });
    }
    function check() { if (!ws || ws.readyState > 1) { if (ws) ws = null; if (state !== 'retry') { tries = Math.max(tries, 3); lost(); } } }
    function show(st) { state = st; paint(); }
    function paint() {
      var bar = document.getElementById('conn');
      var many = !state && tabs > 1 && tabs !== tabsOk;
      if (!state && !many) { if (bar) bar.remove(); return; }
      if (!bar) { bar = h('div', { id: 'conn', class: 'conn', role: 'alert' }); document.body.appendChild(bar); }
      clear(bar);
      var reopen = '要重新開啟：在工作資料夾按右鍵「傳送到 → 讀音校正」（macOS：拖到「讀音校正.app」上）。';
      if (state === 'retry') {
        bar.className = 'conn warn';
        add(bar, h('span', { text: '和讀音校正的連線中斷，正在重新連線…' }));
      } else if (state === 'lost') {
        bar.className = 'conn err';
        add(bar, [h('span', { text: '連不上讀音校正：服務已經結束。已經存好的進度不會不見。' }),
          h('button', { class: 'btn tiny primary', type: 'button', onclick: again }, '重新連線'),
          h('span', { class: 'small', text: reopen })]);
      } else if (state === 'closing') {
        bar.className = 'conn warn';
        add(bar, [h('span', { text: '讀音校正正在關閉（例如正在升級或移除）。' }),
          h('button', { class: 'btn tiny', type: 'button', onclick: again }, '重新連線'),
          h('span', { class: 'small', text: reopen })]);
      } else if (state === 'login') {
        bar.className = 'conn err';
        add(bar, [h('span', { text: '這個分頁和目前的讀音校正服務對不上（服務重新啟動過）。' }), h('span', { class: 'small', text: reopen })]);
      } else {
        bar.className = 'conn info';
        add(bar, [h('span', { text: '這份也開在別的分頁（共 ' + tabs + ' 個）。請只在一個分頁修改：另一個分頁的存檔會被擋下。' }),
          h('button', { class: 'btn tiny', type: 'button', onclick: function () { tabsOk = tabs; paint(); } }, '知道了')]);
      }
    }
    return { start: start, check: check, again: again, state: function () { return { state: state, open: !!(ws && ws.readyState === 1), opened: opened, tabs: tabs, hb: !!hb }; } };
  })();
  window.__ttsproofLive = live.state;      // 測試用：只讀連線狀態

  // ---------------------------------------------------------------- 首頁
  function homePage() {
    clear(app);
    document.title = '讀音校正';
    var box = h('main', { class: 'home' });
    add(app, box);
    add(box, h('div', { class: 'row' }, h('h1', { text: '讀音校正' }), h('span', { class: 'muted', text: 'tts-polyphone 的附屬工具' }), h('span', { class: 'grow' }),
      h('button', { class: 'btn tiny', type: 'button', id: 'btn-moe', title: '教育部辭典（moe-strict 用）：下載、狀態', onclick: function () { openMoe({}); } }, '教育部辭典…'),
      h('button', { class: 'btn tiny', type: 'button', id: 'btn-diag', title: '診斷記錄：匯出給別人看（先看內容）、詳細記錄的開關', onclick: openDiag }, '匯出診斷資料…'), themeBtn()));
    api('GET', '/api/docs').then(function (r) {
      if (!r.ok) { add(box, h('p', { class: 'msg err', text: why(r) })); return; }
      var d = r.data;
      checkVersion(d.version, d.skill_version);
      add(box, h('h2', { text: '開著的工作資料夾' }));
      add(box, d.open.length ? h('div', { class: 'cards' }, d.open.map(function (o) {
        return h('div', { class: 'card' }, h('div', { class: 'name', text: o.name }), cardJob(o),
          h('div', { class: 'row' }, h('a', { class: 'btn primary', href: '/d/' + o.id, text: '開啟' })));
      })) : h('p', { class: 'empty', text: '沒有。對工作資料夾按右鍵 → 傳送到 → 讀音校正（macOS：拖到「讀音校正.app」上）。' }));
      add(box, h('h2', { text: '最近的工作資料夾' }));
      add(box, d.recent.length ? h('div', { class: 'cards' }, d.recent.map(function (o) {
        var pg = o.progress;
        return h('div', { class: 'card' }, h('div', { class: 'name', text: o.name }),
          h('div', { class: 'muted small', text: '上次儲存 ' + (ymdhm(o.saved_at) || '—') + (pg ? '・已處理 ' + pg.done + '／' + pg.total : '') }), cardJob(o),
          h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: function () {
            api('POST', '/api/docs/' + o.id + '/reopen', {}).then(function (x) {
              if (x.ok) location.href = '/d/' + o.id; else alertBox(why(x));
            });
          } }, '接續')));
      })) : h('p', { class: 'empty', text: '還沒有。' }));
      add(box, h('p', { class: 'note', id: 'home-ver', text: '讀音校正 ' + d.version + '（網頁程式 ' + APP_V + '；搭配 tts-polyphone ' + d.skill_version + '）。所有工作資料夾共用這一個服務；' +
        '每個分頁都關掉、背景工作也做完之後，約 ' + Math.round(d.idle_seconds / 60) + ' 分鐘服務會自動結束（分頁開著就不會結束）。' }));
    });
  }
  // 1.2.7：首頁卡片上的背景工作（進行中、沒看過的完成／失敗）
  function cardJobText(j, lj) {
    if (j && j.state === 'running') return { cls: 'run', text: '⟳ ' + (j.name || JOB_KIND[j.kind] || '背景工作') + ' 進行中' + (j.total ? ' ' + j.done + '/' + j.total : '') };
    if (lj) return { cls: lj.state === 'done' ? 'ok' : 'bad', text: (lj.state === 'done' ? '✓ ' : lj.state === 'cancelled' ? '■ ' : '✕ ') + lj.name +
      (lj.state === 'done' ? ' 已完成 ' : lj.state === 'cancelled' ? ' 已取消 ' : ' 沒有完成 ') + hhmm(lj.ended_at) + '（打開這份看結果）' };
    return null;
  }
  function cardJob(o) {
    var c = cardJobText(o.job, o.last_job);
    return h('div', { class: 'card-job job-chip', 'data-job': o.id }, c ? h('span', { class: 'jc ' + c.cls, role: 'status', text: c.text }) : null);
  }
  function onHomeJob(x) {
    if (!x || !x.id) return;
    if (x.job && x.job.state !== 'running') { homePage(); return; }      // 完成、失敗、取消：重新讀首頁（卡片寫「已完成 HH:MM」）
    var c = cardJobText(x.job, null);
    Array.prototype.forEach.call(document.querySelectorAll('.card-job[data-job="' + x.id + '"]'), function (el) {
      clear(el); if (c) add(el, h('span', { class: 'jc ' + c.cls, role: 'status', text: c.text }));
    });
  }
  function alertBox(text) {
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true' },
      h('div', { class: 'dialog' }, h('p', { text: text }), h('div', { class: 'actions' },
        h('button', { class: 'btn primary', type: 'button', onclick: function () { ov.remove(); } }, '好'))));
    document.body.appendChild(ov);
  }

  // ---------------------------------------------------------------- 校正畫面
  var S = null;           // 伺服器回的資料
  var dec = {};           // 決定（本機的工作副本）
  var cur = 0;            // 目前選的項目 index
  var filter = 'all';
  var pick = {};          // 每處選的讀音、替換字（還沒確認也記著）
  var saveState = 'saved', saveTimer = null, retryTimer = null, saveErr = '';
  var synthMsg = {};

  var view = null;        // 校正畫面固定的外框：工具列、左側清單、右側明細（重畫時只換裡面的內容，捲動位置跟著容器留下）
  function load(id) {
    // 同一份重新載入（改設定、關掉對話框之後）：畫面留著，資料回來再換內容；只有第一次開才先顯示「載入中…」
    if (!(view && S && S.id === id && app.contains(view.shell))) {
      view = null;
      clear(app);
      add(app, h('p', { class: 'home muted', text: '載入中…' }));
    }
    return api('GET', '/api/doc/' + id + '/data').then(function (r) {
      if (!r.ok) { view = null; clear(app); add(app, h('main', { class: 'home' }, h('h1', { text: '讀音校正' }), h('p', { class: 'msg err', text: why(r) }),
        h('p', {}, h('a', { href: '/', text: '回首頁' })))); return; }
      try { loaded(r.data); } catch (err) { failed('init', 'data', '這份的進度', err); }
    });
  }
  function loaded(data) {
      S = data;
      checkVersion(S.tool_version, S.skill_version);
      lastJob = S.last_job || null;
      syncJob(S.job, 'data');
      dec = JSON.parse(JSON.stringify(S.session.decisions || {}));
      S.items.forEach(function (it) {
        var d = dec[it.id];
        pick[it.id] = pick[it.id] || { reading: d && d.reading ? d.reading : '', repl: d ? d.repl || '' : null };
      });
      if (cur >= S.items.length) cur = 0;
      var firstPending = S.items.findIndex(function (it) { return !dec[it.id]; });
      if (firstPending >= 0 && !render.done) cur = firstPending;
      render.done = true;
      render();
  }
  function stateOf(it) { var d = dec[it.id]; return d ? d.state : 'pending'; }
  function visible() {
    return S.items.map(function (it, i) { return i; }).filter(function (i) { return filter === 'all' || stateOf(S.items[i]) === filter; });
  }
  function pg() {
    var c = { total: S.items.length, done: 0 };
    S.items.forEach(function (it) { var s = stateOf(it); if (s === 'confirmed' || s === 'skipped') c.done++; });
    return c;
  }

  function saveLabel() {
    if (saveState === 'saving') return '儲存中…';
    if (saveState === 'dirty') return '● 有未儲存的變更';
    if (saveState === 'err') return '✕ 儲存失敗：' + saveErr + '（每 5 秒重試）';
    return '✓ 已儲存 ' + hhmmss(S.session.saved_at);
  }
  function markDirty() {
    saveState = 'dirty';
    paintSave();
    clearTimeout(saveTimer);
    saveTimer = setTimeout(doSave, 800);
  }
  function doSave(manual) {
    clearTimeout(saveTimer); clearTimeout(retryTimer);
    saveState = 'saving'; paintSave();
    return api('POST', '/api/doc/' + S.id + '/session', { base_rev: S.session.rev, decisions: dec, manual_save: !!manual }).then(function (r) {
      if (r.ok) {
        S.session.rev = r.data.rev; S.session.saved_at = r.data.saved_at;
        saveState = 'saved'; paintSave(); paintProgress();
        if (manual) {
          toast('✓ 已儲存（' + hhmmss(r.data.saved_at) + '）', 'ok', 2500);
          var el = document.getElementById('save');
          if (el) { el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); }
        }
      } else {
        saveState = 'err'; saveErr = why(r); paintSave();
        if (manual) toast('✕ 儲存失敗：' + saveErr, 'err', 8000);
        if (r.status !== 409 && r.status !== 400) retryTimer = setTimeout(doSave, 5000);
      }
    });
  }
  // el：還沒放進畫面的工具列裡的那一格（render() 先填好再換進去）；不給就找畫面上的
  function paintSave(el) {
    el = el || document.getElementById('save');
    if (el) { el.textContent = saveLabel(); el.className = 'save s-' + saveState; }
  }
  function paintProgress(el) {
    el = el || document.getElementById('prog');
    if (!el) return;
    var c = pg();
    clear(el);
    add(el, [h('span', { class: 'bar', 'aria-hidden': 'true' }, (function () { var i = h('i'); i.style.width = (c.total ? 100 * c.done / c.total : 0) + '%'; return i; })()),
      h('span', { text: '已處理 ' + c.done + '／' + c.total })]);
  }
  window.addEventListener('beforeunload', function (e) {
    if (S && (saveState === 'dirty' || saveState === 'saving' || saveState === 'err')) { e.preventDefault(); e.returnValue = ''; }
  });

  function setting(body, onFail) {
    body.base_rev = S.session.rev;
    return api('POST', '/api/doc/' + S.id + '/settings', body).then(function (r) {
      if (r.ok) { S.session.rev = r.data.rev; S.session.saved_at = r.data.saved_at; return load(S.id); }
      if (onFail) onFail();
      if (r.status === 409 && r.data && r.data.error === 'no_moe') { openMoe({ doc: S.id, reason: r.data.message }); return; }   // 1.2.8：直接給下一步
      alertBox(why(r));
    });
  }

  function render() {
    document.title = titleMark + S.name + '｜讀音校正';
    if (!view || !app.contains(view.shell)) {   // 第一次：建外框。之後每次重畫都沿用同一組元素（1.2.1 以前整個 #app 清掉重建，左右兩邊都捲回頂端）
      clear(app);
      view = { shell: h('div', { class: 'shell' }), top: h('header', { class: 'top' }), body: h('div', { class: 'body' }),
        list: h('nav', { class: 'list', 'aria-label': '要確認的地方' }), main: h('main', { class: 'main', id: 'main' }) };
      add(view.body, [view.list, view.main]);
      add(view.shell, [view.top, view.body]);
      add(app, view.shell);
    }
    // 1.2.7：工具列每一格各自建（part）：某一格出錯只少那一格、畫面上方寫原因、寫進診斷記錄；其他按鈕照常
    var stdSel = part('std', '讀音標準', function () {
      var sel = h('select', { id: 'std', 'aria-label': '讀音標準', onchange: function () {
        var v = sel.value; setting({ standard: v }, function () { sel.value = S.standard; });
      } }, [['common', 'common（接受常用讀法）'], ['moe-strict', 'moe-strict（只認教育部）']].map(function (o) {
        var op = h('option', { value: o[0], text: o[1] }); if (o[0] === S.standard) op.selected = true; return op;
      }));
      return h('label', {}, '讀音標準', sel);
    });
    var engSel = part('engine', '引擎', function () {
      var sel = h('select', { 'aria-label': '重合成的引擎', onchange: function () { setting({ engine: sel.value }); } },
        [['edge-tts', 'edge-tts'], ['azure', 'Azure（SSML 注音）']].map(function (o) {
          var op = h('option', { value: o[0], text: o[1] });
          if (o[0] === 'azure' && !S.engines.azure.available) { op.disabled = true; op.textContent = 'Azure（要先設定：按「Azure…」）'; }
          if (o[0] === S.engine.name) op.selected = true; return op;
        }));
      return h('label', {}, '引擎', sel);
    });
    var voiceSel = part('voice', '聲音', function () {
      var sel = h('select', { 'aria-label': '聲音', onchange: function () { setting({ voice: sel.value }); } }, S.voices.map(function (v) {
        var op = h('option', { value: v, text: v.replace('zh-TW-', '').replace('Neural', '') }); if (v === S.engine.voice) op.selected = true; return op;
      }));
      return h('label', {}, '聲音', sel);
    });
    var prog = part('prog', '進度', function () { var e = h('span', { id: 'prog', class: 'prog' }); paintProgress(e); return e; });
    var save = part('save', '存檔狀態', function () { var e = h('span', { id: 'save', class: 'save', role: 'status' }); paintSave(e); return e; });
    // 換進畫面前先填好：空的時候工具列會短一截（寬畫面兩行變一行），右側明細跟著位移
    // 1.2.7（補充 #7）：分兩組——狀態（名稱、版號、背景工作、進度、存檔）與設定＋按鈕。寬畫面一列；不夠寬時第二組自動排到下一列；
    // 640 px 以下「教育部辭典…」（1.2.8）「匯出診斷資料…」「深淺」收進「更多…」。
    part('top', '頂端工具列', function () {
      swapKids(view.top, h('header', {},
        h('div', { class: 'tg tg-a' },
          part('brand', '回首頁', function () { return h('a', { class: 'brand', href: '/', title: '回首頁' }, '讀音校正'); }),
          part('ver', '版號', function () {
            return h('span', { class: 'ver', id: 'ver', title: '讀音校正 ' + S.tool_version + '（網頁程式 ' + APP_V + '）・tts-polyphone ' + S.skill_version,
              text: S.tool_version + ' · skill ' + S.skill_version });
          }),
          part('title', '名稱', function () { return h('span', { class: 'title', title: S.name, text: S.name }); }),
          h('span', { class: 'grow' }),
          part('job', '背景工作', function () { return h('span', { id: 'job-chip', class: 'job-chip' }, jobChipKids()); }),
          prog, save),
        h('div', { class: 'tg tg-b' },
          stdSel, engSel, voiceSel,
          part('save-btn', '儲存', function () { return h('button', { class: 'btn tiny', type: 'button', id: 'btn-save', title: '立刻儲存（Ctrl+S）', onclick: function () { doSave(true); } }, '儲存'); }),
          part('azure-btn', 'Azure…', function () { return h('button', { class: 'btn tiny', type: 'button', id: 'btn-azure', title: 'Azure 的金鑰與區域：設定、更換、刪除、檢查連線', onclick: function () { openAzure(function () { load(S.id); }); } }, 'Azure…'); }),
          part('import-btn', '匯入詞表…', function () { return h('button', { class: 'btn tiny primary', type: 'button', id: 'btn-import', onclick: openImport }, '匯入詞表…'); }),
          part('output-btn', '輸出…', function () { return S.media && S.media.imports.length ? h('button', { class: 'btn tiny', type: 'button', id: 'btn-output', title: '影片：A 修正稿、C 整支重配音（先預覽再執行）', onclick: function () { openOutput(); } }, '輸出…') : null; }),
          part('more', '更多…', function () {
            return moreMenu([part('moe-btn', '教育部辭典…', function () { return h('button', { class: 'btn tiny', type: 'button', id: 'btn-moe', title: '教育部辭典（moe-strict 用）：下載、狀態、用教育部索引重算', onclick: function () { openMoe({ doc: S.id }); } }, '教育部辭典…'); }),
              part('diag-btn', '匯出診斷資料…', function () { return h('button', { class: 'btn tiny', type: 'button', id: 'btn-diag', title: '診斷記錄：匯出給別人看（先看內容）、詳細記錄的開關', onclick: openDiag }, '匯出診斷資料…'); }),
              part('theme-btn', '深淺', themeBtn)]);
          }))));
    });
    part('list', '左側清單', function () { swapKids(view.list, renderList()); });
    part('main', '右側明細', function () { swapKids(view.main, renderMain()); });
    paintNow();
    fitJobOv();
  }
  // 上一處／下一處（按鈕或 J／K）換到清單畫面外的項目：只捲到剛好看得到那一項（最小捲動，不跳回頂端）；其他點選都不捲清單
  function revealSel() {
    var L = view && view.list, el = L && L.querySelector('.it.sel');
    if (!el) return;
    var lr = L.getBoundingClientRect(), r = el.getBoundingClientRect(), pad = 4;
    var top = lr.top + L.clientTop + pad, bottom = lr.top + L.clientTop + L.clientHeight - pad;
    if (r.top < top) L.scrollTop -= top - r.top;
    else if (r.bottom > bottom) L.scrollTop += Math.min(r.bottom - bottom, r.top - top);
  }

  function renderList() {
    var box = h('nav', {});   // 暫時的容器：內容由 render() 換進固定的左側清單
    add(box, h('div', { class: 'filters', role: 'group', 'aria-label': '篩選' }, FILTERS.map(function (f) {
      var n = f[0] === 'all' ? S.items.length : S.items.filter(function (it) { return stateOf(it) === f[0]; }).length;
      return h('button', { class: 'btn tiny' + (filter === f[0] ? ' on' : ''), type: 'button', 'aria-pressed': filter === f[0] ? 'true' : 'false',
        onclick: function () { filter = f[0]; render(); view.list.scrollTop = 0; } }, f[1] + ' ' + n);   // 唯一的例外：換了篩選＝清單內容換了，回到頂端
    })));
    if (S.problems.length) add(box, S.problems.map(function (p) { return h('p', { class: 'msg warn small', text: p }); }));
    if (S.moe_fallback) add(box, h('div', { class: 'msg small media-note', id: 'moe-note' }, h('span', { text: 'moe-strict 要教育部辭典。' }),
      h('button', { class: 'btn tiny primary', type: 'button', id: 'btn-moe-note', onclick: function () { openMoe({ doc: S.id }); } },
        S.moe && S.moe.index && S.moe.recompute.length ? '用教育部索引重算…' : '教育部辭典…')));
    if (S.notice) add(box, h('p', { class: 'msg warn small', text: S.notice }));
    if (S.changed.length) add(box, h('p', { class: 'msg warn small', text: '稿件在上次存檔後改過：' + S.changed.join('、') + '。位置可能對不上，請確認後再匯入。' }));
    var todo = mediaTodo();
    if (S.job && S.job.state === 'running') add(box, h('div', { class: 'msg small media-note' }, h('span', { text: '背景工作進行中：' + S.job.title }),
      h('button', { class: 'btn tiny', type: 'button', onclick: function () { jobDialog(); } }, '看進度')));
    else if (todo.length) add(box, h('div', { class: 'msg warn small media-note' },
      h('span', { text: '有 ' + todo.length + ' 支影片／音檔還沒匯入或還沒檢查（' + todo.map(function (x) { return x.name; }).join('、') + '）。' }),
      h('button', { class: 'btn tiny primary', type: 'button', onclick: function () { openPrepare(); } }, '匯入並檢查…')));
    if (!S.items.length) { add(box, h('p', { class: 'empty', text: todo.length ? '匯入並檢查之後，要確認的地方會列在這裡。' : '沒有要確認的地方：AI 標註與自動判讀都一致。' })); return box; }
    var last = null;
    visible().forEach(function (i) {
      var it = S.items[i], sc = S.scripts[it.script], st = stateOf(it);
      if (last !== it.script) { add(box, h('div', { class: 'group', text: sc.name })); last = it.script; }
      var a = Math.max(0, it.k - 8), ctx = it.sentence.slice(a, it.k), aft = it.sentence.slice(it.k + 1, it.k + 9);
      add(box, h('button', { class: 'it' + (i === cur ? ' sel' : ''), type: 'button', 'aria-current': i === cur ? 'true' : null,
        onclick: function () { cur = i; render(); } },
        h('span', { class: 'st s-' + st, title: STATE_LABEL[st], 'aria-label': STATE_LABEL[st] }, ICON[st]),
        h('span', { class: 'ctx' }, (a > 0 ? '…' : '') + ctx, h('mark', { text: it.char }), aft + '…'),
        h('span', { class: 'meta', text: STATE_LABEL[st] + '・' + it.kind_labels.join('、') + (dec[it.id] && dec[it.id].reading ? '・' + dec[it.id].reading : '') })));
    });
    if (!visible().length) add(box, h('p', { class: 'empty', text: '這個篩選沒有項目。' }));
    return box;
  }

  function candOf(it, rd) { return it.candidates.find(function (c) { return c.reading === rd; }); }

  function renderMain() {
    var main = h('main', {});   // 暫時的容器：內容由 render() 換進固定的右側明細（#main）
    if (!S.items.length) {
      var todo = mediaTodo();
      if (todo.length) { add(main, preparePanel(todo)); return main; }
      add(main, h('div', { class: 'panel' }, h('h1', { text: '沒有要確認的地方' }),
        h('p', { class: 'muted', text: '這份的 AI 標註（review check）與自動判讀（verify）都沒有意見不同或無法確定的地方。' })));
      return main;
    }
    var it = S.items[cur], sc = S.scripts[it.script], st = stateOf(it), p = pick[it.id];
    if (!p.reading) p.reading = (dec[it.id] && dec[it.id].reading) || '';
    var l3 = it.level === 'L3';
    // 這一處
    add(main, h('section', { class: 'panel', 'aria-label': '這一處' },
      h('div', { class: 'head' }, h('span', { class: 'st s-' + st, 'aria-label': STATE_LABEL[st] }, ICON[st]),
        h('h1', {}, '「' + it.char + '」'), h('span', { class: 'muted', text: sc.name + '・第 ' + it.pos + ' 字・' + STATE_LABEL[st] }),
        h('span', { class: 'chips' }, it.kinds.map(function (k, j) { return h('span', { class: 'chip k-' + k, text: it.kind_labels[j] }); }))),
      l3 ? h('div', { class: 'msg l3', role: 'note', id: 'l3-note' }, h('b', { text: 'L3：只供試聽、不是同一個聲音。' }),
        ' 這支' + (it.audio.segment && it.audio.segment.from === 'audio' ? '音檔' : '影片') + '比對不到原聲音（或選了只出試聽清單），這一處沒有自動判讀，不顯示 exact／clear／unsure；請播「' +
        (segPlay(it) ? segPlay(it).label : segLabel(it)) + '」用耳朵判斷。參考音若是另外合成的，和原片不是同一個聲音，只供對照讀音。') : null,
      it.why.length ? h('ul', { class: 'why' }, it.why.map(function (w) { return h('li', { text: w }); })) : null,
      h('div', { class: 'sent' },
        it.prev ? h('div', { class: 'side', text: it.prev.trim() }) : null,
        h('div', {}, it.sentence.slice(0, it.k).replace(/^\s+/, ''), h('mark', { text: it.char }), it.sentence.slice(it.k + 1).replace(/\s+$/, '')),
        it.next ? h('div', { class: 'side', text: it.next.trim() }) : null),
      h('dl', { class: 'facts' },
        h('dt', { text: '目前送出的讀音' }), h('dd', {}, it.current ? h('span', { class: 'zy', text: it.current }) : null, ' ', h('span', { class: 'muted', text: it.current_src })),
        h('dt', { text: '使用的詞表' }), h('dd', { text: it.lexicon ? it.lexicon.word + ' ' + it.lexicon.reading + (it.lexicon.dst ? '（替換 ' + it.lexicon.dst + '）' : '（只給讀音）') + '・' + it.lexicon.layer_name + (it.lexicon.ctx !== '-' ? '・上下文 ' + it.lexicon.ctx : '') : '沒有詞條（四層詞表都沒有涵蓋這個位置）' }),
        h('dt', { text: 'AI 建議' }), h('dd', { text: it.ai ? it.ai.reading + '（信心 ' + it.ai.conf + '）' + (it.ai.why ? '：' + it.ai.why : '') : '—' }),
        h('dt', { text: '自動判讀' }), h('dd', { text: l3 ? '沒有自動判讀（L3：只供試聽）' : it.verify ? 'TTS 唸成 ' + (it.verify.pred || '—') + '（' + it.verify.tier + '）' +
          (it.verify.level === 'L1' ? '・L1：在比對到的原聲音的合成上判讀' : '') : '沒有 verify 結果' }),
        it.c_verify ? h('dt', { text: '重配音自驗' }) : null,
        it.c_verify ? h('dd', { text: (it.c_verify.res === 'wrong' ? '唸錯：' : it.c_verify.res === 'ok' || it.c_verify.res === 'ok-accept' ? '唸對：' : '無法確定：') +
          'TTS 唸成 ' + (it.c_verify.pred || '—') + '（' + it.c_verify.tier + '）' + (it.c_verify.voice ? '・' + it.c_verify.voice.replace('zh-TW-', '').replace('Neural', '') + ' ' + (it.c_verify.rate || '') : '') +
          (it.c_verify.note ? '・' + it.c_verify.note : '') }) : null,
        h('dt', { text: '預期讀音' }), h('dd', { text: it.expected + '（讀音標準 ' + S.standard + (it.accept.length > 1 ? '；接受 ' + it.accept.join('／') : '') + '）' })),
      h('div', { class: 'row' },
        synPlay(it) ? playBtn(synPlay(it).label, synPlay(it).key, synPlay(it).start, synPlay(it).end, synPlay(it).title, synPlay(it)) : null,
        !synPlay(it) && it.audio.cue_synth ? cueSynthBtn(it) : null,
        segPlay(it) ? playBtn(segPlay(it).label, segPlay(it).key, segPlay(it).start, segPlay(it).end, segPlay(it).title, segPlay(it)) : null,
        it.audio.c_segment ? playBtn('重配音的這一段', it.audio.c_segment, 0, 0, 'C 整支重配音實際送出、自驗用的這一段', { text: it.audio.c_text || '' }) : null,
        !it.audio.sentence && !it.audio.segment && !it.audio.cue_synth ? h('span', { class: 'muted small', text: it.media ? '找不到這句的聲音（匯入目錄沒有 .audio.wav，請重新匯入）。' : '找不到這句的音檔（工作資料夾裡沒有同名的 mp3／wav 與字幕）。' }) : null),
      rangeLine(it)));
    // 候選讀音
    var cands = h('div', { class: 'cands', role: 'radiogroup', 'aria-label': '候選讀音' });
    it.candidates.forEach(function (c, j) {
      var on = p.reading === c.reading;
      var ref = it.audio.refs[c.reading];
      var genKey = (synthMsg[it.id + '|ref|' + c.reading] || {}).key;
      add(cands, h('label', { class: 'cand' + (on ? ' on' : '') },
        h('input', { type: 'radio', name: 'cand', value: c.reading, checked: on, onchange: function () {
          p.reading = c.reading; p.repl = null; render();
        } }),
        h('span', { class: 'zy', text: c.reading }),
        h('span', { class: 'chips' }, h('span', { class: 'chip grade', text: c.grade }), c.labels.map(function (l) { return h('span', { class: 'chip', text: l }); }),
          j < 9 ? h('span', { class: 'key', text: '鍵 ' + (j + 1) }) : null),
        h('span', { class: 'row' },
          ref ? playBtn('參考音（' + ref.char + '）', ref.key, ref.span ? ref.span[0] : 0, ref.span ? ref.span[1] : 0, '把這個字換成「' + ref.char + '」的合成（verify 的參考音）',
            { text: ref.text, k: ref.k }) :
            genKey ? playBtn(l3 ? '參考音（不是同一個聲音）' : '參考音', genKey, 0, 0, l3 ? '另外合成的參考音，和原片不是同一個聲音，只供對照讀音' : null,
              { text: (synthMsg[it.id + '|ref|' + c.reading] || {}).text || '', k: null }) :
            (c.free_homophones.length && S.engine.name === 'edge-tts' ? h('button', { class: 'btn tiny', type: 'button',
              title: '會把這一句（這個字換成「' + c.free_homophones[0] + '」）送到 edge-tts', onclick: function (ev) { ev.preventDefault(); synth(it, c.reading, c.free_homophones[0], 'ref'); } },
              '產生參考音') : h('span', { class: 'muted small', text: c.homophones.length ? '' : '沒有同音參考字' })))));
    });
    add(main, h('section', { class: 'panel', 'aria-label': '候選讀音' }, h('h2', { text: '候選讀音（分類依讀音標準 ' + S.standard + '）' }),
      l3 ? h('p', { class: 'muted small', text: '參考音是用 ' + S.engine.name + ' 另外合成的，不是原片的聲音（只供對照，不能拿來判斷原片唸得對不對）。' }) : null, cands));
    // 重合成
    var c0 = candOf(it, p.reading);
    var sm = synthMsg[it.id];
    var last = S.session.synth[it.id];
    var sec = h('section', { class: 'panel', 'aria-label': '單句重合成' }, h('h2', { text: '單句重合成再聽' }));
    if (!p.reading) add(sec, h('p', { class: 'muted', text: '先在上面選一個讀音。' }));
    else if (S.engine.name === 'azure') {
      add(sec, h('p', { class: 'privacy' }, '按「重合成」會把這一句送到 ', h('b', { text: 'Azure AI Speech（微軟的付費雲端服務，依字元數計費）' }),
        '，這個字以 SSML 注音 ', h('b', { text: p.reading }), ' 指定：「', h('b', { text: it.sentence.trim() }), '」。其他內容都不會送出；金鑰由 tts-polyphone 讀，不經過這個頁面。'));
    } else if (!S.engines['edge-tts'].available) {
      add(sec, h('p', { class: 'msg warn', text: S.engines['edge-tts'].hint }));
    } else {
      var reps = c0 ? c0.homophones : [];
      if (p.repl === null) {     // 預設：讀音跟目前送出的一樣 → 目前用的替換字（詞表的）；不一樣 → 第一個稿件裡沒出現過的同音字
        var sentNow = it.tts_sentence.charAt(it.k);
        p.repl = p.reading === it.current ? (sentNow !== it.char ? sentNow : '') : (c0 && c0.free_homophones.length ? c0.free_homophones[0] : '');
      }
      var free = h('input', { type: 'text', maxlength: '1', 'aria-label': '自己輸入替換字', value: reps.indexOf(p.repl) < 0 && p.repl ? p.repl : '',
        oninput: function () { p.repl = free.value.slice(0, 1); paintSend(); } });
      add(sec, h('div', { class: 'repl' }, h('span', { class: 'muted small', text: 'edge-tts 不收 SSML，用同音字替換指定讀音：' }),
        h('button', { class: 'btn tiny' + (!p.repl ? ' on' : ''), type: 'button', onclick: function () { p.repl = ''; render(); } }, '原字（不換）'),
        reps.map(function (x) {
          return h('button', { class: 'btn tiny' + (p.repl === x ? ' on' : ''), type: 'button', title: it.sentence.indexOf(x) >= 0 ? '這個字已出現在句子裡，字幕還原時會分不出來' : '',
            onclick: function () { p.repl = x; render(); } }, x);
        }), h('span', { class: 'muted small', text: '或自己輸入：' }), free));
      var sendBox = h('p', { class: 'privacy', id: 'send' });
      add(sec, sendBox);
      var paintSend = function () {
        clear(sendBox);
        var t = it.tts_sentence.slice(0, it.k) + (p.repl || it.char) + it.tts_sentence.slice(it.k + 1);
        add(sendBox, ['按「重合成」會把這一句送到 ', h('b', { text: 'edge-tts（微軟的線上語音服務）' }), '：「', h('b', { text: t.trim() }), '」。其他內容都不會送出。']);
      };
      paintSend();
    }
    if (p.reading && (S.engine.name !== 'edge-tts' || S.engines['edge-tts'].available)) {
      add(sec, h('div', { class: 'row' },
        h('button', { class: 'btn primary', type: 'button', id: 'resynth', onclick: function () { synth(it, p.reading, p.repl, 'synth'); } }, '重合成這一句'),
        last ? playBtn('重合成的結果（' + last.reading + (last.repl ? '，換「' + last.repl + '」' : '') + '）', last.key, 0, 0, '送出的：' + last.text,
          { text: last.text, k: resynthK(it, last) }) : null,
        last ? h('span', { class: 'muted small', text: last.engine + '・' + ymdhm(last.at) }) : null));
    }
    if (sm && sm.text) add(sec, h('p', { class: 'msg ' + (sm.err ? 'err' : 'ok'), text: sm.text }));
    if (sm && sm.ssml) add(sec, h('pre', { class: 'ssml', text: sm.ssml }));
    add(main, sec);
    // 決定
    var d = dec[it.id] || {};
    var note = h('input', { type: 'text', 'aria-label': '備註', placeholder: '備註（選填）', value: d.note || '' });
    function decide(state) {
      if (state === 'confirmed' && !p.reading) { alertBox('確認前先選一個讀音。'); return; }
      dec[it.id] = { state: state, reading: p.reading || '', repl: p.repl || '', note: note.value, at: new Date().toISOString() };
      markDirty();
      var vis = visible(), k = vis.indexOf(cur);
      var nextIdx = S.items.findIndex(function (x, i) { return i > cur && !dec[x.id]; });
      if (nextIdx < 0) nextIdx = S.items.findIndex(function (x) { return !dec[x.id]; });
      cur = nextIdx >= 0 ? nextIdx : (vis[k + 1] !== undefined ? vis[k + 1] : cur);
      render();
    }
    add(main, h('section', { class: 'panel', 'aria-label': '決定' }, h('h2', { text: '決定' }),
      h('div', { class: 'decide' },
        h('button', { class: 'btn primary', type: 'button', onclick: function () { decide('confirmed'); } }, '✓ 確認' + (p.reading ? ' ' + p.reading : ''), h('span', { class: 'kbd', text: 'C' })),
        h('button', { class: 'btn', type: 'button', onclick: function () { decide('skipped'); } }, '− 略過', h('span', { class: 'kbd', text: 'S' })),
        h('button', { class: 'btn', type: 'button', onclick: function () { decide('later'); } }, '↷ 之後再看', h('span', { class: 'kbd', text: 'L' })),
        d.state ? h('button', { class: 'btn tiny', type: 'button', onclick: function () { delete dec[it.id]; markDirty(); render(); } }, '清除決定') : null,
        note),
      h('p', { class: 'muted small', text: '確認的讀音記在這份的進度裡，「輸出…」A／C 時直接套用（要 tts-polyphone 1.2.3）；要讓之後的影片也唸對，請按上方「匯入詞表…」。字幕與原文稿不會被修改。' }),
      h('div', { class: 'navs' },
        h('button', { class: 'btn', type: 'button', onclick: function () { step(-1); } }, '← 上一處', h('span', { class: 'kbd', text: 'K' })),
        h('span', { class: 'muted small', text: '第 ' + (cur + 1) + '／' + S.items.length + ' 處・數字鍵選讀音・P 播放這句' }),
        h('button', { class: 'btn', type: 'button', onclick: function () { step(1); } }, '下一處 →', h('span', { class: 'kbd', text: 'J' })))));
    add(main, h('div', { class: 'now-playing', id: 'now-playing', role: 'status', 'aria-live': 'polite', hidden: true }));
    return main;
  }

  // ---------------------------------------------------------------- 播放範圍（1.2.3）
  // 「這句目前的合成」「影片／音檔／稿件音檔的這一句」播同一段文字（伺服器的 audio.range）；P 鍵播第一個。
  function rangeOf(it) { return it.audio.range || null; }
  function synPlay(it) {
    var rg = rangeOf(it), whole = rg && rg.basis === 'cues';
    if (it.audio.sentence) {
      var sp = it.audio.sentence_span;
      return { label: '這句目前的合成', key: it.audio.sentence, start: sp ? sp[0] : 0, end: sp ? sp[1] : 0, title: '驗證時合成的這一句（P）',
        text: rg ? rg.text : it.sentence.trim(), k: rg ? rg.k : it.k - (it.sentence.length - it.sentence.replace(/^\s+/, '').length) };
    }
    var cs = it.audio.cue_synth, key = cs && (cs.key || cueKeys[it.id]);
    if (key && whole) return { label: '這條字幕目前的合成', key: key, start: 0, end: 0, title: '用驗證的聲音（' + cs.voice + ' ' + cs.rate + '）合成的整條字幕（P）', text: rg.text, k: rg.k };
    return null;
  }
  function segPlay(it) {
    var sg = it.audio.segment, rg = rangeOf(it);
    if (!sg) return null;
    var whole = rg && rg.basis === 'cues';
    var src = sg.from === 'audio' ? '音檔' : sg.from === 'video' ? '影片' : '稿件音檔';
    return { label: src + (whole ? '的這一條字幕' : '的這一句'), key: sg.key, start: sg.start, end: sg.end, refine: sg.from === 'script',
      title: (rg ? rg.note : '') + '（' + secs(sg.start) + '–' + secs(sg.end) + ' 秒）', text: rg ? rg.text : '', k: rg ? rg.k : null };
  }
  function playFirst(it) {
    var x = synPlay(it) || segPlay(it);
    if (x) play(audioUrl(x.key), x.start, x.end, null, { label: x.label, text: x.text, k: x.k, refine: x.refine !== false });
  }
  function resynthK(it, last) {
    var t = it.tts_sentence.slice(0, it.k) + (last.repl || it.char) + it.tts_sentence.slice(it.k + 1);
    return it.k - (t.length - t.replace(/^\s+/, '').length);
  }
  var cueKeys = {};
  function cueSynthBtn(it) {
    var cs = it.audio.cue_synth;
    if (!S.engines['edge-tts'].available) return h('span', { class: 'muted small', text: S.engines['edge-tts'].hint });
    return h('button', { class: 'btn tiny', type: 'button', id: 'cue-synth', title: '會把這條字幕（已套詞表）送到 edge-tts：「' + cs.text + '」',
      onclick: function () {
        synthMsg[it.id] = { text: '合成這條字幕中…（送出這條字幕到 edge-tts）' };
        render();
        api('POST', '/api/doc/' + S.id + '/synth', { item: it.id, purpose: 'cue' }).then(function (r) {
          if (!r.ok) { synthMsg[it.id] = { err: true, text: why(r) }; render(); return; }
          cueKeys[it.id] = r.data.key;
          synthMsg[it.id] = { text: '這條字幕的合成好了：「' + r.data.text + '」' };
          render();
          playFirst(it);
        });
      } }, '合成這條字幕再聽');
  }
  function rangeLine(it) {
    var rg = rangeOf(it);
    if (!rg) return null;
    var two = !!(synPlay(it) || it.audio.cue_synth) && !!it.audio.segment;
    var sg = it.audio.segment;
    return h('div', { class: 'range small', id: 'play-range' },
      h('span', { class: 'lbl', text: two ? '兩個按鈕都播：' : '播放範圍：' }),
      h('span', { class: 'txt' }, '「', rangeNodes(rg.text, rg.k), '」'),
      h('span', { class: 'muted', text: rg.note + (sg ? '（' + (sg.from === 'script' ? '音檔' : sg.from === 'audio' ? '音檔' : '影片') + ' ' + secs(sg.start) + '–' + secs(sg.end) + ' 秒）' : '') }),
      !synPlay(it) && it.audio.cue_synth && S.engines['edge-tts'].available ?
        h('span', { class: 'muted', text: '「這條字幕目前的合成」要先按「合成這條字幕再聽」：會把這條字幕（已套詞表）送到 edge-tts（微軟的線上語音服務），其他內容都不會送出。' }) : null);
  }

  function step(n) {
    var vis = visible();
    if (!vis.length) return;
    var k = vis.indexOf(cur);
    k = k < 0 ? 0 : Math.min(Math.max(k + n, 0), vis.length - 1);
    cur = vis[k]; render(); revealSel();
  }

  function synth(it, reading, repl, purpose) {
    var id = purpose === 'ref' ? it.id + '|ref|' + reading : it.id;
    synthMsg[it.id] = { text: purpose === 'ref' ? '產生參考音中…（送出這一句到 ' + S.engine.name + '）' : '重合成中…（送出這一句到 ' + S.engine.name + '）' };
    render();
    api('POST', '/api/doc/' + S.id + '/synth', { item: it.id, reading: reading, repl: repl || '', purpose: purpose }).then(function (r) {
      if (!r.ok) { synthMsg[it.id] = { err: true, text: why(r), ssml: r.data && r.data.ssml }; render(); return; }
      if (r.data.dry_run) { synthMsg[it.id] = { text: '測試模式：只產生 SSML、沒有連網。', ssml: r.data.ssml }; render(); return; }
      if (purpose === 'ref') {
        synthMsg[id] = { key: r.data.key, text: r.data.text };
        synthMsg[it.id] = { text: '參考音好了：' + r.data.text };
      } else {
        S.session.synth[it.id] = { key: r.data.key, engine: r.data.engine, voice: r.data.voice, reading: r.data.reading, repl: r.data.repl, text: r.data.text, at: r.data.at };
        S.session.rev = r.data.rev;
        synthMsg[it.id] = { text: '送出的是：「' + r.data.text + '」' };
      }
      render();
      play(audioUrl(r.data.key), 0, 0, null, { label: purpose === 'ref' ? '參考音' : '重合成的結果', text: r.data.text, refine: true,
        k: purpose === 'ref' || !S.session.synth[it.id] ? null : resynthK(it, S.session.synth[it.id]) });
    });
  }

  // ---------------------------------------------------------------- 影片＋字幕（匯入並檢查、背景工作、輸出）
  function mediaTodo() {
    if (!S || !S.media) return [];
    return S.media.pending.map(function (p) { return { stem: p.stem, name: p.media, subs: p.subs, why: p.why, imported: false }; })
      .concat(S.media.imports.filter(function (m) { return !m.checked; }).map(function (m) {
        return { stem: m.stem, name: m.media, subs: m.subs, why: '匯入了、還沒檢查', imported: true };
      }));
  }
  function segLabel(it) {
    if (!it.media) return '稿件音檔的這一句';
    return it.audio.segment && it.audio.segment.from === 'audio' ? '音檔的這一句' : '影片的這一句';
  }
  function capList(keys) {      // 不能用的原因（灰掉的選項旁邊寫出來）
    var c = S.media.caps, out = [];
    keys.forEach(function (k) { if (c[k] && !c[k].ok) out.push(c[k].hint); });
    return out;
  }
  function reasons(list) {
    return list.length ? h('ul', { class: 'reasons' }, list.map(function (t) { return h('li', { text: t }); })) : null;
  }
  function preparePanel(todo) {
    return h('section', { class: 'panel', 'aria-label': '要先匯入', id: 'prepare-panel' },
      h('h1', { text: '這個資料夾只有影片／音檔＋字幕：要先匯入' }),
      h('p', { text: '第一次開啟要先「匯入並檢查」：用 tts-polyphone 把字幕轉成原文稿、從影片抽出聲音並校正句子時間（media import），' +
        '找出破音字（detect），再檢查原片的讀音（media verify）。完成後要確認的地方會列在左邊。' }),
      h('table', { class: 'grid' }, h('thead', {}, h('tr', {}, ['影片／音檔', '字幕', '狀態'].map(function (x) { return h('th', { text: x }); }))),
        h('tbody', {}, todo.map(function (x) {
          return h('tr', {}, h('td', { 'data-h': '影片／音檔', text: x.name }), h('td', { 'data-h': '字幕', text: x.subs }), h('td', { 'data-h': '狀態', text: x.why }));
        }))),
      h('p', { class: 'privacy' }, '中間檔、報告寫在這個資料夾的 ', h('b', { text: '.tts-polyphone/' }), '；', h('b', { text: '原影片、原字幕不會被修改' }), '。'),
      modelBox(null),
      h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button', id: 'btn-prepare', onclick: function () { openPrepare(); } }, '匯入並檢查…')));
  }

  function openPrepare() {
    if (busyJob('匯入並檢查…')) return;
    var level = 'L3';
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '匯入並檢查' });
    var dlg = h('div', { class: 'dialog narrow', id: 'prepare-dialog' });
    add(ov, dlg);
    function close() { ov.remove(); }
    function paint(plan, err) {
      clear(dlg);
      var todo = mediaTodo();
      add(dlg, h('h2', { text: '匯入並檢查（' + todo.length + ' 支）' }));
      add(dlg, h('ul', { class: 'files' }, todo.map(function (x) { return h('li', {}, h('b', { text: x.name }), '＋' + x.subs + '・' + x.why); })));
      var needDetect = todo.length > 0;
      var noImport = capList(['ffmpeg']), noDetect = needDetect ? capList(['uv', 'model']) : [], noL1 = capList(['uv']);
      var l1Dis = noL1.length > 0;
      if (l1Dis && level === 'L1') level = 'L3';
      add(dlg, h('div', { class: 'opts big', role: 'radiogroup', 'aria-label': '檢查方式' },
        h('label', {}, h('input', { type: 'radio', name: 'lv', value: 'L3', checked: level === 'L3', onchange: function () { level = 'L3'; dry(); } }),
          h('span', {}, h('b', { text: '只出試聽清單（L3）' }), '：不呼叫 TTS、不自動判讀；每處附影片的這一句，用耳朵確認。')),
        h('label', { class: l1Dis ? 'dis' : null }, h('input', { type: 'radio', name: 'lv', value: 'L1', disabled: l1Dis, checked: level === 'L1', onchange: function () { level = 'L1'; dry(); } }),
          h('span', {}, h('b', { text: '比對原聲音再檢查（L1）' }), '：用 edge-tts 合成幾句和影片比對（免費、要連網、會把字幕原文送到微軟的線上語音服務）；比對到就自動判讀，比對不到的照樣走 L3。'))));
      add(dlg, reasons(noImport.concat(needDetect ? capList(['uv']) : []).concat(l1Dis ? ['L1 不能選：' + noL1[0]] : [])));
      if (needDetect) add(dlg, modelBox(dry));      // 缺 g2pW 模型：提醒＋「下載 g2pW 模型」「指定現有模型資料夾」（1.1.1）
      if (plan) add(dlg, h('div', {}, h('p', { class: 'small muted', text: '會依序執行：' }),
        h('ol', { class: 'steps-plan' }, plan.steps.map(function (s) { return h('li', { text: s }); })),
        h('p', { class: 'privacy' }, '寫到這個資料夾的 ', h('b', { text: '.tts-polyphone/' }), '（中間檔、報告、快取）；', h('b', { text: plan.untouched }), '。' +
          (plan.net ? '這次會連 edge-tts（線上服務）。' : '這次不會連任何線上服務（第一次執行 detect 時 uv 可能下載套件）。'))));
      if (err) add(dlg, h('p', { class: 'msg err', text: err }));
      var blocked = noImport.length || noDetect.length || !plan;
      add(dlg, h('div', { class: 'actions' },
        h('button', { class: 'btn', type: 'button', onclick: close }, '取消'),
        h('button', { class: 'btn primary', type: 'button', id: 'btn-prepare-go', disabled: !!blocked, title: blocked ? '缺少需要的程式或資料（見上方原因）' : '', onclick: go }, '開始')));
    }
    function dry() {
      api('POST', '/api/doc/' + S.id + '/prepare', { dry_run: true, level: level }).then(function (r) {
        var noModel = r.status === 409 && r.data && r.data.error === 'no_model';   // 缺模型：上面的提醒與兩個按鈕已經寫了，不再重複
        paint(r.ok ? r.data : null, r.ok || noModel ? '' : why(r));
      });
    }
    function go() {
      api('POST', '/api/doc/' + S.id + '/prepare', { dry_run: false, level: level }).then(function (r) {
        if (!r.ok) { paint(null, why(r)); return; }
        S.job = r.data.job;
        close(); jobDialog();
      });
    }
    paint(null, '');
    document.body.appendChild(ov);
    dry();
  }

  var JOB_ICON = { pending: '○', running: '⟳', done: '✓', failed: '✕', skipped: '−' };
  var JOB_STATE = { pending: '等待', running: '進行中', done: '完成', failed: '失敗', skipped: '略過' };
  function jobDialog(onDone) {
    var old = document.getElementById('job-ov');
    if (old) old.remove();        // 同時只開一個進度視窗
    var lastShown = lastJob;
    if (!jobRunning()) markSeen();      // 打開看過了：頂端與首頁的「已完成〔看結果〕」收起來
    // 1.2.7：從頂端工具列下面開始蓋（1.1.0～1.2.6 蓋住整個畫面：頂端的按鈕看得到卻按不到，按了沒有任何反應）
    var ov = h('div', { class: 'overlay job-ov', id: 'job-ov', role: 'dialog', 'aria-modal': 'false', 'aria-label': '背景工作' });
    var dlg = h('div', { class: 'dialog narrow', id: 'job-dialog' });
    add(ov, dlg);
    var timer = null;
    function close() { clearTimeout(timer); ov.remove(); load(S.id); }
    // 1.2.7：每秒更新時先畫在暫時的容器，下方按鈕列沒變就沿用原本的按鈕（1.1.0～1.2.6 每秒整個重建：按下去的那一刻剛好重畫，按鈕就沒有反應）
    function actSig(el) { return Array.prototype.map.call(el.querySelectorAll('button'), function (b) { return b.id + '|' + b.textContent + '|' + b.className + '|' + b.disabled; }).join(';'); }
    function paint(j) {
      var real = dlg, keep = null;
      for (var c = real.firstChild; c; c = c.nextSibling) if (c.classList && c.classList.contains('actions')) keep = c;
      dlg = document.createElement('div');
      try { paintInto(j); } finally {
        var f = dlg, na = null; dlg = real;
        for (var k = f.firstChild; k; k = k.nextSibling) if (k.classList && k.classList.contains('actions')) na = k;
        if (keep && na && actSig(keep) === actSig(na)) f.replaceChild(keep, na);
        swapKids(dlg, f);
      }
    }
    function paintInto(j) {
      clear(dlg);
      if (!j && lastShown) {        // 服務重新啟動過：工作的細節不在了，寫上次的結果
        add(dlg, h('h2', { text: lastShown.name }),
          h('p', { class: 'msg ' + (lastShown.state === 'done' ? 'ok' : 'warn'), id: 'job-last', text: '上次的工作在 ' + ymdhm(lastShown.ended_at) + (lastShown.state === 'done' ? ' 完成' : lastShown.state === 'cancelled' ? ' 取消' : ' 沒有完成') +
            '（exit ' + lastShown.exit + '，用了 ' + Math.round((lastShown.seconds || 0) / 60) + ' 分鐘）。' }),
          h('p', { class: 'small', text: '輸出的檔在影片資料夾的 fixed/；C 的自驗結果（唸錯、無法確定）已回到左邊的確認清單。執行紀錄的細節在服務重新啟動後就不在了。' }),
          h('div', { class: 'actions' }, h('button', { class: 'btn primary', type: 'button', id: 'btn-job-close', onclick: close }, '關閉')));
        return;
      }
      if (!j) { add(dlg, h('p', { text: '沒有背景工作。' }), h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', onclick: close }, '關閉'))); return; }
      add(dlg, h('h2', { text: j.title }));
      var done = j.steps.filter(function (s) { return s.state === 'done'; }).length;
      add(dlg, h('div', { class: 'prog', role: 'status', id: 'job-prog' },
        h('span', { class: 'bar', 'aria-hidden': 'true' }, (function () { var i = h('i'); i.style.width = (j.steps.length ? 100 * done / j.steps.length : 0) + '%'; return i; })()),
        h('span', { text: (j.state === 'running' ? '進行中' : j.state === 'done' ? '完成' : j.state === 'cancelled' ? '已取消' : '沒有完成') + '・第 ' + Math.min(done + (j.state === 'running' ? 1 : 0), j.steps.length) + '／' + j.steps.length + ' 步・' + Math.round(j.elapsed) + ' 秒' })));
      if (j.progress && j.progress.total) {
        var pp = Math.min(100, 100 * j.progress.done / j.progress.total);
        add(dlg, h('div', { class: 'prog big' + (j.state === 'cancelled' ? ' paused' : j.state === 'failed' ? ' failed' : ''), role: 'status', id: 'job-az-prog' },
          h('span', { class: 'bar', 'aria-hidden': 'true' }, (function () { var i = h('i'); i.style.width = pp + '%'; return i; })()),
          h('span', { text: 'Azure 合成 ' + j.progress.done + '／' + j.progress.total + '（' + Math.round(pp) + '%）' + (j.progress.what ? '・' + j.progress.what : '') })));
      }
      add(dlg, h('ol', { class: 'steps' }, j.steps.map(function (s) {
        return h('li', { class: 'js-' + s.state }, h('span', { class: 'ji', 'aria-hidden': 'true', text: JOB_ICON[s.state] }), h('span', { text: s.label }), h('span', { class: 'chip', text: JOB_STATE[s.state] }));
      })));
      add(dlg, h('pre', { class: 'log', 'aria-label': '執行紀錄（最後幾行）', text: j.log.slice(-14).join('\n') || '…' }));
      if (j.state !== 'running') {
        if (j.error) add(dlg, h('p', { class: 'msg err', text: j.error }));
        var res = j.result;
        if (res && res.kind === 'rate') {
          add(dlg, h('p', { class: 'msg ' + (res.rate ? 'ok' : 'err'), id: 'job-rate', text: res.rate ? '量測結果：引擎語速 ' + res.rate.rate + '（原片每秒 ' + res.rate.orig_cps + ' 字、新聲音 +0% 每秒 ' +
            res.rate.new_cps_at_0 + ' 字）。回到輸出按「預覽」就會用這個語速。' : 'exit ' + j.exit + '：' + res.meaning + '（看上面的執行紀錄）' }));
          if (res.summary) add(dlg, h('p', { class: 'small', text: res.summary }));
        } else if (res && res.new_files) {
          add(dlg, h('p', { class: 'msg ' + (j.exit === 0 ? 'ok' : j.exit === 1 ? 'warn' : 'err'), text: 'exit ' + j.exit + '：' + res.meaning }));
          if (res.summary) add(dlg, h('p', { class: 'small', text: res.summary }));
          add(dlg, res.new_files.length ? h('div', {}, h('p', { class: 'small muted', text: '新增到 fixed/ 的檔：' }),
            h('ul', { class: 'files' }, res.new_files.map(function (f) { return h('li', { class: 'mono small', text: f.name + '（' + Math.round(f.size / 1024) + ' KB）' }); })))
            : h('p', { class: 'small muted', text: 'fixed/ 沒有新增檔案。' }));
          if (res.azure) add(dlg, h('p', { class: 'small', id: 'job-az-sum', text: 'Azure：' + res.azure }));
          if (res.nofit && res.nofit.length) add(dlg, h('div', { class: 'msg warn', id: 'job-nofit' }, h('p', { text: res.nofit.length + ' 條字幕放不下（加速到 1.15 倍仍超過可用時間），所以沒有產出：' }),
            h('ul', { class: 'files' }, res.nofit.map(function (n) { return h('li', { text: '條目 ' + n.cue + '「' + n.text + '」要多 ' + Number(n.over).toFixed(2) + ' 秒' }); })),
            h('p', { class: 'small', text: '改稿縮短這幾條或改詞表後再輸出；也可以手動指定語速，或改用舊的段對齊（可延長畫面）。' })));
          if (res.mode === 'c' && res.new_files.length) add(dlg, h('p', { class: 'small', text: '重配音的自驗結果（唸錯、無法確定）已回到左邊的確認清單（標「重配音自驗」）。確認讀音後再輸出一次 C（直接套用已確認的讀音），只會重產有變的段。' }));
        } else if (j.state === 'done') {
          add(dlg, h('p', { class: 'msg ok', text: '完成。要確認的地方已列在左邊。' }));
        } else {
          add(dlg, h('p', { class: 'msg err', text: '沒有完成：看上面的執行紀錄（最後一個失敗的步驟）。修正後可以再按一次。' }));
        }
      }
      var resume = j.state !== 'running' && j.result && j.result.resume;
      var reopen = !resume && j.state !== 'running' && j.result && j.result.reopen;
      add(dlg, h('div', { class: 'actions' },
        j.can_cancel ? h('button', { class: 'btn', type: 'button', id: 'btn-job-cancel', onclick: function () {
          api('POST', '/api/doc/' + S.id + '/cancel', {}).then(function () { clearTimeout(timer); poll(); });
        } }, '取消') : null,
        resume ? h('button', { class: 'btn primary', type: 'button', id: 'btn-job-resume', title: '已完成的段在快取裡，不會重送', onclick: function () {
          clearTimeout(timer); ov.remove(); load(S.id).then(function () { openOutput(resume); });
        } }, '接著做…') : null,
        reopen ? h('button', { class: 'btn primary', type: 'button', id: 'btn-job-reopen', onclick: function () {
          clearTimeout(timer); ov.remove(); load(S.id).then(function () { openOutput(reopen); });
        } }, '回到輸出…') : null,
        h('button', { class: j.state === 'running' || resume || reopen ? 'btn' : 'btn primary', type: 'button', id: 'btn-job-close', onclick: close },
          j.state === 'running' ? '在背景繼續（關閉這個視窗）' : '關閉')));
    }
    function poll() {
      api('GET', '/api/doc/' + S.id + '/job').then(function (r) {
        var j = r.ok ? r.data.job : null;
        S.job = j;
        syncJob(j, 'dialog');
        if (!document.body.contains(ov)) return;
        if (j && j.state !== 'running') markSeen();      // 視窗開著看到完成：算看過
        paint(j);
        if (j && j.state === 'running') timer = setTimeout(poll, 1000);
        else if (onDone) onDone(j);
      });
    }
    paint(S.job);
    document.body.appendChild(ov);
    fitJobOv();
    poll();
  }
  function fitJobOv() {
    var o = document.getElementById('job-ov');
    if (!o) return;
    var tb = view && view.top && app.contains(view.top) ? view.top.getBoundingClientRect() : null;
    o.style.top = (tb ? Math.max(0, Math.round(tb.bottom)) : 0) + 'px';
  }
  window.addEventListener('resize', fitJobOv);
  if (window.ResizeObserver) new ResizeObserver(function () { fitJobOv(); }).observe(document.body);

  // 「更多…」（640 px 以下才出現；寬的時候裡面的按鈕直接排在工具列上）
  var moreOpen = false;
  function moreMenu(kids) {
    var wrap = h('span', { class: 'more' + (moreOpen ? ' open' : ''), id: 'more' });
    var menu = h('span', { class: 'more-menu', id: 'more-menu', role: 'group', 'aria-label': '更多' }, kids);
    var tog = h('button', { class: 'btn tiny more-tog', type: 'button', id: 'btn-more', 'aria-haspopup': 'true', 'aria-expanded': moreOpen ? 'true' : 'false',
      'aria-controls': 'more-menu', title: '教育部辭典、匯出診斷資料、深淺', onclick: function () { setMore(!moreOpen); } }, '更多…');
    menu.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('button')) setTimeout(function () { setMore(false); }, 0); });
    add(wrap, tog, menu);
    return wrap;
  }
  function setMore(on) {
    moreOpen = !!on;
    var w = document.getElementById('more'), t = document.getElementById('btn-more'), mm = document.getElementById('more-menu');
    if (!w) return;
    w.classList.toggle('open', moreOpen);
    if (t) t.setAttribute('aria-expanded', moreOpen ? 'true' : 'false');
    if (mm) {
      mm.style.left = ''; mm.style.right = '';
      if (moreOpen) { var r = mm.getBoundingClientRect(); if (r.left < 8) { mm.style.left = '0'; mm.style.right = 'auto'; } var f = mm.querySelector('button'); if (f && t && getComputedStyle(t).display !== 'none') f.focus(); }
    }
  }
  document.addEventListener('click', function (e) { if (moreOpen && !(e.target.closest && e.target.closest('#more'))) setMore(false); });
  document.addEventListener('keydown', function (e) { if (moreOpen && e.key === 'Escape') { setMore(false); var t = document.getElementById('btn-more'); if (t) t.focus(); } });

  // ---------------------------------------------------------------- 背景工作的頂端指示與完成通知（1.2.7）
  // 狀態來自三處：長連線推送（開始、進度、完成…）、讀進度（/data）、進度視窗的輪詢。長連線斷了時每 5 秒問一次 /job。
  var jobNow = null, jobSeen = false, titleMark = '', lastJob = null;
  var JOB_KIND = { fix: '輸出', rate: '量測語速', prepare: '匯入並檢查', moe: '用教育部索引重算' };
  function jobName() {
    var t = S && S.job && S.job.title ? String(S.job.title).split('（')[0].split('、')[0] : '';
    return t || (jobNow && (jobNow.name || JOB_KIND[jobNow.kind])) || (lastJob && lastJob.name) || '背景工作';
  }
  function briefOf(j) {          // /job、/data 的完整格式 → 和長連線推送的一樣
    if (!j) return null;
    if (j.steps && typeof j.steps === 'object') {
      var pr = j.progress || j.count;
      return { kind: j.kind, state: j.state, exit: j.exit, elapsed: j.elapsed, steps: j.steps.length,
        step: j.steps.filter(function (s) { return s.state === 'done' || s.state === 'skipped' || s.state === 'failed'; }).length,
        done: pr ? pr.done : null, total: pr ? pr.total : null, cancelled: !!j.cancelled };
    }
    return j;
  }
  function syncJob(j, from) { onJobPush(briefOf(j), from); }
  function onJobPush(b, from) {
    var prev = jobNow;
    jobNow = b || null;
    if (b && b.state === 'running') {
      if (!prev || prev.state !== 'running') {
        jobSeen = true;
        if (from !== 'dialog' && !document.getElementById('job-ov') && from === 'data' && !onJobPush.told) {
          onJobPush.told = true;
          toast('背景工作進行中：' + jobName() + '。頂端可以看進度，完成時會通知。', 'info', 6000);
        }
      }
      if (S && S.job && S.job.state !== 'running') S.job.state = 'running';
    } else if (prev && prev.state === 'running' && b && b.state !== 'running') {
      jobFinished(b, from);
    }
    paintJobChip();
  }
  function jobFinished(b, from) {
    var ok = b.state === 'done', mark = ok ? '✓ ' : '✕ ';
    var name = jobName();
    if (document.hidden) { titleMark = mark; if (S) document.title = titleMark + S.name + '｜讀音校正'; }
    toast(ok ? '✓ ' + name + ' 已完成：按頂端的「看結果」。' : (b.cancelled || b.state === 'cancelled' ? '■ ' + name + ' 已取消。' : '✕ ' + name + ' 沒有完成：按頂端的「看原因」。'), ok ? 'ok' : 'warn', 10000);
    if (from !== 'dialog' && from !== 'data' && S) {     // 長連線或輪詢先知道：重新讀進度（左邊的自驗結果、存檔狀態），進度視窗開著就讓它自己更新
      var id = S.id;
      api('GET', '/api/doc/' + id + '/job').then(function (r) {
        if (r.ok && S && S.id === id) S.job = r.data.job;
        if (!document.getElementById('job-ov') && S && S.id === id) load(id);
        else paintJobChip();
      });
    }
  }
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden && titleMark) { titleMark = ''; if (S) document.title = S.name + '｜讀音校正'; }
  });
  function hhmm(iso) { return iso ? iso.slice(11, 16) : ''; }
  function markSeen() {          // 看過最後一次工作的結果：首頁與頂端不再顯示「已完成〔看結果〕」
    if (!S || (!lastJob && !jobSeen)) return;
    lastJob = null; jobSeen = false; paintJobChip();
    api('POST', '/api/doc/' + S.id + '/jobseen', {});
  }
  function jobChipKids() {
    var b = jobNow;
    if ((!b || b.state !== 'running') && !jobSeen && lastJob) {      // 分頁都關著的時候完成的：下次打開這份就看得到
      var lj = lastJob, okj = lj.state === 'done';
      return [h('span', { class: 'jc ' + (okj ? 'ok' : 'bad'), id: 'job-chip-text', role: 'status',
        text: (okj ? '✓ 上次的' : lj.state === 'cancelled' ? '■ 上次的' : '✕ 上次的') + lj.name + (okj ? ' 已在 ' : lj.state === 'cancelled' ? ' 在 ' : ' 在 ') + hhmm(lj.ended_at) + (okj ? ' 完成' : lj.state === 'cancelled' ? ' 取消' : ' 沒有完成') }),
        h('button', { class: 'btn tiny', type: 'button', id: 'btn-job', onclick: function () { jobDialog(); } }, okj ? '看結果' : '看原因')];
    }
    if (!b || (b.state !== 'running' && !jobSeen)) return [];
    var name = jobName();
    var n = b.total ? ' ' + b.done + '/' + b.total : (b.steps > 1 ? ' 第 ' + Math.min(b.step + 1, b.steps) + '／' + b.steps + ' 步' : '');
    var txt = b.state === 'running' ? '⟳ ' + name + ' 進行中' + n : b.state === 'done' ? '✓ ' + name + ' 已完成' : b.state === 'cancelled' ? '■ ' + name + ' 已取消' : '✕ ' + name + ' 沒有完成';
    var cls = b.state === 'running' ? 'run' : b.state === 'done' ? 'ok' : 'bad';
    return [h('span', { class: 'jc ' + cls, id: 'job-chip-text', role: 'status', text: txt }),
      h('button', { class: 'btn tiny', type: 'button', id: 'btn-job', onclick: function () { jobDialog(); } }, b.state === 'running' ? '看進度' : b.state === 'done' ? '看結果' : '看原因')];
  }
  function paintJobChip() {
    var el = document.getElementById('job-chip');
    if (!el) return;
    var f = document.createElement('span');
    add(f, jobChipKids());
    swapKids(el, f);
    fitJobOv();
  }
  function jobRunning() { return !!((jobNow && jobNow.state === 'running') || (S && S.job && S.job.state === 'running')); }
  function busyJob(what) {     // 背景工作進行中不能開始另一個：寫出原因（不靜默）
    if (!jobRunning()) return false;
    toast('背景工作進行中（' + jobName() + '）：完成後再按「' + what + '」。要看進度請按頂端的「看進度」。', 'warn', 7000);
    return true;
  }
  setInterval(function () {      // 長連線斷了：每 5 秒問一次工作狀態（連著的時候由服務推送）
    if (!S || !jobNow || jobNow.state !== 'running' || document.getElementById('job-ov')) return;
    if (live.state().open) return;
    var id = S.id;
    api('GET', '/api/doc/' + id + '/job').then(function (r) { if (r.ok && S && S.id === id) { var j = r.data.job; if (j && j.state !== 'running') S.job = j; syncJob(j, 'poll'); } });
  }, 5000);

  function openOutput(preset) {
    if (busyJob('輸出…')) return;
    var imps = S.media.imports;
    var o = preset ? Object.assign({}, preset) : { stem: (imps.find(function (m) { return m.checked; }) || imps[0]).stem, mode: 'a', engine: 'edge-tts', voice: '', no_extend: false, narration_only: false };
    var cueOk = !!(S.media.cue && S.media.cue.ok);      // skill 1.2.2：每條字幕起點不動、量測語速
    if (o.align === undefined) o.align = cueOk ? 'cue' : '';
    if (o.rate === undefined) o.rate = '';
    var rateManual = !!o.rate, mplan = null, mErr = '';
    var pv = null, pvErr = '', az = null;
    function loadAz() {
      return api('GET', '/api/azure?auto=1').then(function (r) { az = r.ok ? r.data : { supported: false, why: why(r) }; paint(); });
    }
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '輸出' });
    var dlg = h('div', { class: 'dialog', id: 'output-dialog' });
    add(ov, dlg);
    function close() { ov.remove(); }
    function reset() { pv = null; pvErr = ''; mplan = null; mErr = ''; paint(); }
    function isCue() { return o.mode === 'c' && cueOk && o.align === 'cue'; }
    function paint() {
      clear(dlg);
      var m = imps.find(function (x) { return x.stem === o.stem; });
      var cNo = capList(['ffmpeg', 'uv']);
      var aNo = m && m.a_block ? [m.a_block] : [];
      if (o.mode === 'c' && cNo.length) o.mode = 'a';
      if (o.mode === 'a' && aNo.length && !cNo.length) o.mode = 'c';
      add(dlg, h('h2', { text: '輸出（只新增到 fixed/，不覆蓋、原檔不動）' }));
      add(dlg, h('div', { class: 'form' },
        h('label', {}, '影片', h('select', { 'aria-label': '影片', id: 'out-stem', onchange: function (e) { o.stem = e.target.value; reset(); } }, imps.map(function (x) {
          var op = h('option', { value: x.stem, text: x.media + (x.checked ? '' : '（還沒檢查）') }); if (!x.checked) op.disabled = true; if (x.stem === o.stem) op.selected = true; return op;
        }))),
        h('div', { class: 'opts big', role: 'radiogroup', 'aria-label': '輸出' },
          h('label', { class: aNo.length ? 'dis' : null }, h('input', { type: 'radio', name: 'md', value: 'a', disabled: aNo.length > 0, checked: o.mode === 'a', onchange: function () { o.mode = 'a'; reset(); } }),
            h('span', {}, h('b', { text: 'A 修正稿' }), '：同音字替換稿（edge-tts 用）或 SSML（Azure）＋照字幕條目分段的對照表；不合成、不連網。交回原本的流程重產。')),
          h('label', { class: cNo.length ? 'dis' : null }, h('input', { type: 'radio', name: 'md', value: 'c', disabled: cNo.length > 0, checked: o.mode === 'c', onchange: function () { o.mode = 'c'; reset(); } }),
            h('span', {}, h('b', { text: 'C 整支重配音' }), '：依字幕原文套詞表整支重產、用同一個聲音自驗、組回新影片＋新字幕（要連網，送字幕原文到 ' + (o.engine === 'azure' ? 'Azure，依字元數計費' : 'edge-tts') + '）。'))),
        reasons(aNo.map(function (t) { return 'A 不能用：' + t; }).concat(cNo.map(function (t) { return 'C 不能用：' + t; }))),
        h('label', {}, '引擎', h('select', { 'aria-label': '引擎', id: 'out-engine', onchange: function (e) { o.engine = e.target.value; o.voice = ''; reset(); if (o.engine === 'azure' && !az) loadAz(); } },
          [['edge-tts', 'edge-tts'], ['azure', 'Azure（SSML 注音）']].map(function (x) { var op = h('option', { value: x[0], text: x[1] }); if (x[0] === o.engine) op.selected = true; return op; }))),
        o.engine === 'azure' ? azBox() : null,
        h('label', { class: o.mode !== 'c' ? 'dis' : null }, '聲音', h('select', { 'aria-label': '聲音', id: 'out-voice', disabled: o.mode !== 'c',
          onchange: function (e) { o.voice = e.target.value; reset(); } }, (o.engine === 'azure' ?
            [['', '設定的預設聲音（沒有就 ' + ((az && az.voice) || 'HsiaoChen').replace('zh-TW-', '').replace('Neural', '') + '）']].concat(((az && az.voices) || []).map(function (v) { return [v.name, v.label + ' ' + v.name.replace('zh-TW-', '')]; })) :
            [['', '比對到的原聲音（沒有就 HsiaoChen +0%）']].concat(S.media.voices.map(function (v) { return [v, v.replace('zh-TW-', '').replace('Neural', '')]; }))).map(function (x) {
          var op = h('option', { value: x[0], text: x[1] }); if (x[0] === o.voice) op.selected = true; return op;
        }))),
        o.mode === 'c' && cueOk ? h('label', {}, '對齊方式', h('select', { 'aria-label': '對齊方式', id: 'out-align', onchange: function (e) { o.align = e.target.value; o.no_extend = false; reset(); } },
          [['cue', '每條字幕起點不動（字幕檔與影片都不變）'], ['segment', '舊的段對齊（可延長畫面、重算字幕時間）']].map(function (x) {
            var op = h('option', { value: x[0], text: x[1] }); if (x[0] === o.align) op.selected = true; return op; }))) : null,
        o.mode === 'c' && !cueOk ? h('p', { class: 'msg warn small', id: 'out-cue-old', text: (S.media.cue && S.media.cue.why) || '要 tts-polyphone 1.2.2 以上才有「每條字幕起點不動」。' }) : null,
        isCue() ? rateBox() : null,
        isCue() ? h('p', { class: 'small muted', id: 'out-noext-cue', text: '這個方式一律不延長影片：每條字幕的新語音從原片這條字幕的語音起點開始，每條最多加快或放慢 15%；放不下的條目會列出來、不產出。' }) :
        h('label', { class: 'chk' + (o.mode !== 'c' ? ' dis' : '') }, h('input', { type: 'checkbox', id: 'out-noext', disabled: o.mode !== 'c', checked: o.no_extend, onchange: function (e) { o.no_extend = e.target.checked; reset(); } }),
          h('span', { text: '不准延長畫面（放不下的段列出來、不產出）' })),
        h('label', { class: 'chk' + (o.mode !== 'c' ? ' dis' : '') }, h('input', { type: 'checkbox', id: 'out-narr', disabled: o.mode !== 'c', checked: o.narration_only, onchange: function (e) { o.narration_only = e.target.checked; reset(); } }),
          h('span', { text: '只輸出新旁白音軌（不組回影片；原片有背景音樂時建議）' })),
        o.mode !== 'c' ? h('p', { class: 'muted small', text: '聲音、不准延長畫面、只輸出新旁白只對 C 有用。' }) : null));
      add(dlg, confBox(m));
      if (m && m.background && o.mode === 'c') add(dlg, h('p', { class: 'msg warn', text: '這支偵測到背景聲：C 會換掉整條音軌，原片的音樂與音效也會不見；建議勾「只輸出新旁白音軌」自己混音。' }));
      if (m && m.plan && m.plan.stale) add(dlg, h('p', { class: 'msg warn', id: 'plan-stale', text: m.plan.why + '：這次輸出會重算修正計畫；C 只會重產有變的段（其他段用上次的合成）。' }));
      if (m && m.fixed.length) add(dlg, h('p', { class: 'small muted', text: 'fixed/ 已有：' + m.fixed.map(function (f) { return f.name; }).join('、') + '（同名的不會被覆蓋，這次會改用 -2、-3…）' }));
      if (pvErr) add(dlg, h('p', { class: 'msg err', text: pvErr }));
      if (pv) {
        add(dlg, h('h3', { text: '預覽（media fix --dry-run：不合成、不連網）' }));
        if (!pv.ok) add(dlg, h('p', { class: 'msg err', text: 'exit ' + pv.exit + '：預覽沒有產生' }), h('pre', { class: 'log', text: pv.stdout }));
        else if (pv.cue) cuePreview(pv.cue);
        else add(dlg, h('pre', { class: 'preview', id: 'preview', text: pv.preview || pv.stdout }));
        if (pv.azure) {
          var e = pv.azure.estimate || {};
          add(dlg, h('dl', { class: 'facts', id: 'pv-azure' },
            h('dt', { text: '要送的' }), h('dd', { text: pv.azure.requests + ' 次請求：段 ' + pv.azure.segments + ' 段（快取 ' + pv.azure.cached_segments + '）、自驗參考音 ' + pv.azure.verify_refs + ' 句（快取 ' + pv.azure.verify_refs_cached + '）' +
              (pv.azure.rate_measure ? '、執行前先量測語速 ' + pv.azure.rate_measure.requests + ' 次（' + pv.azure.rate_measure.text_chars + ' 字）' : '') }),
            h('dt', { text: '字數' }), h('dd', { id: 'pv-az-chars', text: '文字 ' + pv.azure.send_text_chars.toLocaleString() + ' 字、SSML ' + pv.azure.send_ssml_chars.toLocaleString() + ' 字元（快取裡的不再送）' }),
            h('dt', { text: '預估費用' }), h('dd', {}, h('b', { id: 'pv-az-cost', text: '約 US$' + Number(e.usd_low).toFixed(4) + '～' + Number(e.usd_high).toFixed(4) }),
              h('div', { class: 'muted small', text: '計費字元約 ' + Number(e.billable_low).toLocaleString() + '～' + Number(e.billable_high).toLocaleString() + '（文字字數～SSML 字元×2）。' + (e.note || '') })),
            h('dt', { text: '金鑰' }), h('dd', { text: pv.azure.key && pv.azure.key.set ? '已設定（來源：' + pv.azure.key.source + '，區域 ' + pv.azure.key.region + '）；預覽沒有讀金鑰、沒有連網' : '還沒設定' }),
            pv.azure.plan ? h('dt', { text: '配速' }) : null,
            pv.azure.plan ? h('dd', { id: 'pv-az-pace', text: (pv.azure.plan === 'f0' ? '免費層（F0）' : '標準層（S0）') + '：同時 ' + pv.azure.pace.jobs + ' 個、每次間隔 ' +
              Number(pv.azure.pace.gap).toFixed(2) + ' 秒 → 送完至少約 ' + pv.azure.min_seconds + ' 秒' +
              (pv.azure.plan === 'f0' ? '（F0 每 60 秒最多 20 次；付費層請設環境變數 TTS_POLYPHONE_AZURE_PLAN=s0）' : '') }) : null));
          if (pv.azure.free_note) add(dlg, h('p', { class: 'msg warn small', id: 'pv-az-quota', text: '每月免費額度：' + pv.azure.free_note }));
          if (!pv.azure.have_detect) add(dlg, h('p', { class: 'msg warn small', text: '還沒有 detect 結果：自驗參考音的數量要等「匯入並檢查」之後才算得出來。' }));
        }
        if (pv.ssml) add(dlg, h('pre', { class: 'ssml', text: pv.ssml }));
        if (!pv.can_run && pv.why) add(dlg, reasons(['不能執行：' + pv.why]));
        if (pv.can_run) add(dlg, h('p', { class: 'privacy', text: o.mode === 'c' ? (o.engine === 'azure' ?
          '按「確定執行」會在背景整支重配音：把字幕原文逐段（命中處加注音 phoneme）送到 Azure AI Speech（微軟的付費雲端服務，依字元數計費），自驗的參考音也會送；完成後寫進 fixed/。可以取消，再執行會從已完成的段接著做。' :
          '按「確定執行」會在背景整支重配音：把替換稿逐段送到 edge-tts（微軟的線上語音服務），完成後寫進 fixed/。') :
          '按「確定執行」會把修正稿寫進 fixed/（不連網）。' }));
        if (pv.can_run && pv.cue && pv.cue.rate_info && pv.cue.rate_info.status === 'unmeasured') add(dlg, h('p', { class: 'privacy', id: 'pv-auto-measure', text: '還沒有量測語速：執行時會先送約 ' +
          ((pv.cue.rate_info.plan && pv.cue.rate_info.plan.send_chars) || 0) + ' 字到' + (o.engine === 'azure' ? ' Azure（依字元數計費）' : ' edge-tts ') + '量測，再用量到的語速整支重配音。' }));
      }
      add(dlg, h('div', { class: 'actions' },
        h('button', { class: 'btn', type: 'button', onclick: close }, '取消'),
        h('button', { class: 'btn', type: 'button', id: 'btn-preview', disabled: (o.mode === 'a' && aNo.length > 0) || (o.mode === 'c' && cNo.length > 0),
          title: (o.mode === 'a' && aNo.length) || (o.mode === 'c' && cNo.length) ? '缺少需要的程式（見上方原因）' : '', onclick: preview }, pv ? '重新預覽' : '預覽'),
        h('button', { class: 'btn primary', type: 'button', id: 'btn-run', disabled: !(pv && pv.can_run), title: !pv ? '先按「預覽」' : (pv.can_run ? '' : pv.why), onclick: run }, '確定執行')));
    }
    function confCount() {     // 這支已確認的讀音（state＝confirmed、有讀音）；略過、之後再看、待確認不算
      var n = 0; var dd = (S.session && S.session.decisions) || {}; var pre = o.stem + '@';
      Object.keys(dd).forEach(function (k) { var x = dd[k]; if (k.slice(0, pre.length) === pre && /^\d+$/.test(k.slice(pre.length)) && x && x.state === 'confirmed' && x.reading) n++; });
      return n;
    }
    function confBox(m) {     // 1.2.6：輸出直接套用這份已確認的讀音（skill 1.2.3 的 --confirmed）
      var can = (S.media && S.media.confirmed) || { ok: false, why: '' };
      var c = pv && pv.confirmed; var n = c ? c.n : confCount();
      var ni = c ? c.not_imported : (m && m.confirmed ? Math.min(m.confirmed.not_imported, n) : 0);
      if (!n) return h('p', { class: 'small muted', id: 'out-confirmed', text: '這支還沒有已確認的讀音：輸出照詞表。' });
      if (!can.ok) return h('p', { class: 'msg warn small', id: 'out-confirmed', text: '已確認的讀音 ' + n + ' 處：' + can.why });
      var ap = c && c.applied;
      return h('div', { class: 'model-box', id: 'out-confirmed' },
        h('p', { class: 'small', id: 'out-confirmed-n' }, h('b', { text: '套用已確認的讀音 ' + n + ' 處' }),
          '（' + (o.engine === 'azure' ? 'Azure：在那一處包注音 phoneme' : 'edge-tts：用確認時選的替換字，選「原字」就不換') + '；同一處詞表也有時以確認的為準' +
          (ap && ap.same ? '；其中 ' + ap.same + ' 處和詞表原本的讀音相同，照舊' : '') + '）'),
        ni ? h('p', { class: 'msg warn small', id: 'out-confirmed-imp', text: '其中 ' + ni + ' 處還沒匯入詞表：只用在這份，要讓之後的影片也唸對請按「匯入詞表…」。' }) : null);
    }
    function preview() {
      pvErr = ''; pv = null;
      clear(dlg); add(dlg, h('p', { class: 'muted', text: '產生預覽中…（media fix --dry-run）' }));
      api('POST', '/api/doc/' + S.id + '/fix', Object.assign({ dry_run: true }, o)).then(function (r) {
        if (!r.ok) pvErr = why(r); else pv = r.data;
        paint();
      });
    }
    function run() {
      api('POST', '/api/doc/' + S.id + '/fix', Object.assign({ dry_run: false }, o)).then(function (r) {
        if (!r.ok) { pvErr = why(r); pv = null; paint(); return; }
        S.job = r.data.job; close(); jobDialog();
      });
    }
    function rateLine() {      // 引擎語速的狀態（預覽有結果就用預覽的；否則用匯入目錄的量測結果）
      if (o.rate) return '手動指定 ' + o.rate + '：不量測。';
      var ri = pv && pv.cue && pv.cue.rate_info;
      if (ri) {
        var mv = ri.media_voice;
        var ref = mv ? '；media voice 比對到原片 ' + (mv.voice || '').replace('zh-TW-', '').replace('Neural', '') + ' ' + mv.rate + (mv.diff !== null && mv.diff !== undefined ? '（差 ' + (mv.diff > 0 ? '+' : '') + mv.diff + ' 個百分點）' : '') : '';
        if (ri.status === 'measured' && ri.measured) return '量測結果：' + ri.measured.rate + '（原片每秒 ' + ri.measured.orig_cps + ' 字、新聲音 +0% 每秒 ' + ri.measured.new_cps_at_0 + ' 字；' + ri.measured.measured_at.slice(0, 16).replace('T', ' ') + '）' + ref;
        return '未量測（預覽假設新聲音和原片一樣快）：' + ri.why + '。按「確定執行」時會先自動量測（送約 ' + ((ri.plan && ri.plan.send_chars) || 0) + ' 字）' + ref;
      }
      var m = imps.find(function (x) { return x.stem === o.stem; });
      var r = m && m.rate;
      return r ? '已有量測結果：' + (r.engine === 'azure' ? 'Azure ' : 'edge-tts ') + (r.voice || '').replace('zh-TW-', '').replace('Neural', '') + ' ' + r.rate +
        '（' + String(r.measured_at || '').slice(0, 16).replace('T', ' ') + '）；換了引擎或聲音要重新量測。按「預覽」看這次能不能用。' : '還沒有量測：按「量測語速…」先量，或直接預覽（預覽會假設新聲音和原片一樣快）。';
    }
    function rateBox() {
      var box = h('div', { class: 'model-box', id: 'out-rate' },
        h('div', { class: 'row' }, h('label', {}, '引擎語速 ', h('select', { 'aria-label': '引擎語速', id: 'out-rate-mode', onchange: function (e) {
          rateManual = e.target.value === 'manual'; if (!rateManual) o.rate = ''; reset(); } },
          [['auto', '自動（量測新聲音的語速）'], ['manual', '手動指定']].map(function (x) { var op = h('option', { value: x[0], text: x[1] }); if ((x[0] === 'manual') === rateManual) op.selected = true; return op; }))),
          rateManual ? h('label', {}, h('input', { type: 'text', id: 'out-rate-val', 'aria-label': '手動語速', value: o.rate, placeholder: '例 -4%', inputmode: 'numeric',
            onchange: function (e) { o.rate = e.target.value.trim(); pv = null; pvErr = ''; paint(); } }), h('span', { class: 'muted small', text: '−30%～+30%' })) : null,
          !rateManual ? h('button', { class: 'btn', type: 'button', id: 'btn-measure', onclick: measurePlan }, '量測語速…') : null),
        h('p', { class: 'small', id: 'out-rate-line', text: rateLine() }));
      if (mErr) add(box, h('p', { class: 'msg err small', text: mErr }));
      if (mplan) {
        var p = mplan.plan || {};
        var az_ = o.engine === 'azure';
        add(box, h('div', { class: 'msg warn small', id: 'out-measure-plan' },
          h('p', { text: '量測會把 ' + p.send_chars + ' 字（' + p.samples + ' 組相連的句子、' + p.requests + ' 次請求' + (p.cached ? '；快取 ' + p.cached + ' 組不必送' : '') + '）送到 ' +
            (az_ ? 'Azure AI Speech（依字元數計費' + (p.estimate ? '，約 US$' + Number(p.estimate.usd_low).toFixed(4) + '～' + Number(p.estimate.usd_high).toFixed(4) : '') + '）' : 'edge-tts（微軟的線上語音服務）') +
            '，用 +0% 合成後和原片比，算出整支的引擎語速。' }),
          mplan.can_run ? null : reasons(['不能量測：' + (mplan.why || ('exit ' + mplan.exit))]),
          h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button', id: 'btn-measure-go', disabled: !mplan.can_run, onclick: measureGo }, '送出量測'),
            h('button', { class: 'btn', type: 'button', onclick: function () { mplan = null; paint(); } }, '不量了'))));
      }
      return box;
    }
    function measurePlan() {
      mErr = ''; mplan = null;
      api('POST', '/api/doc/' + S.id + '/rate', Object.assign({ dry_run: true }, o)).then(function (r) {
        if (!r.ok) mErr = why(r); else if (!r.data.ok) mErr = 'exit ' + r.data.exit + '：' + (r.data.stdout || '').slice(-200); else mplan = r.data;
        paint();
      });
    }
    function measureGo() {
      api('POST', '/api/doc/' + S.id + '/rate', Object.assign({ dry_run: false }, o)).then(function (r) {
        if (!r.ok) { mErr = why(r); mplan = null; paint(); return; }
        S.job = r.data.job; close(); jobDialog();
      });
    }
    function cuePreview(c) {      // skill 1.2.2：每條字幕一列（表頭固定、表格本身可以橫向捲動）
      var nf = c.nofit || [];
      add(dlg, h('dl', { class: 'facts', id: 'pv-cue' },
        h('dt', { text: '對齊' }), h('dd', { text: '每條字幕起點不動（字幕檔沿用原檔、影片不延長、影片串流不重新編碼）' }),
        h('dt', { text: '引擎語速' }), h('dd', { id: 'pv-rate', text: rateLine() }),
        h('dt', { text: '每條微調' }), h('dd', { text: '0.87～1.15 倍；放不下＝加速到 1.15 倍仍超過可用時間（到下一條起點前留 0.15 秒）' }),
        h('dt', { text: '放不下' }), h('dd', { id: 'pv-nofit-n', text: nf.length ? nf.length + ' 條' : '沒有' })));
      if (nf.length) add(dlg, h('div', { class: 'msg warn', id: 'pv-nofit' }, h('p', { text: '這幾條放不下（照這個語速會不產出）：改稿縮短、改詞表，或改用手動語速、舊的段對齊。' }),
        h('ul', { class: 'files' }, nf.map(function (n) { return h('li', { text: '條目 ' + n.cue + '「' + n.text + '」要多 ' + Number(n.over).toFixed(2) + ' 秒' }); }))));
      // 1.2.9（skill 1.2.8）：沒有漢字的條目（OK、2026…）：原片有人聲、可以唸的有配音；其他的列出原因（新影片在那段時間沒有聲音）
      var nh = c.nonhan, dub = (nh && nh.dubbed) || [], skp = (nh && nh.skipped) || [];
      if (dub.length || skp.length || (nh && nh.note)) add(dlg, h('div', { class: 'msg', id: 'pv-nonhan' },
        h('p', { id: 'pv-nonhan-n' }, h('b', { text: '沒有漢字的條目：配音 ' + dub.length + ' 條、沒有配音 ' + skp.length + ' 條' })),
        h('p', { class: 'small', text: '配音的照字幕原文送出、沒有讀音檢查（數字、縮寫照引擎預設的唸法），執行後列在試聽清單；要改唸法就改稿，或在詞表加替換。沒有配音的，新影片在那段時間沒有聲音。' }),
        nh && nh.note ? h('p', { class: 'msg warn small', id: 'pv-nonhan-note', text: nh.note }) : null,
        dub.length ? h('ul', { class: 'files', id: 'pv-nonhan-dub' }, dub.map(function (x) { return h('li', { text: '條目 ' + x.cue + '「' + x.text + '」：配音' }); })) : null,
        skp.length ? h('ul', { class: 'files', id: 'pv-nonhan-skip' }, skp.map(function (x) { return h('li', { text: '條目 ' + x.cue + '「' + x.text + '」：沒有配音（' + x.why + '）' }); })) : null));
      var cols = [['條目', ''], ['字數', ''], ['原長', '秒'], ['可用', '秒'], ['新長', '秒'], ['新長來源', ''], ['變速', '倍'], ['放得下', ''], ['文字', '']];
      add(dlg, h('div', { class: 'tbl-scroll', id: 'pv-cues-wrap', tabindex: '0', role: 'region', 'aria-label': '每條字幕的預覽（可捲動）' },
        h('table', { class: 'cuetab', id: 'pv-cues' },
          h('thead', {}, h('tr', {}, cols.map(function (x, i) { return h('th', { class: i === 8 ? 'tx' : (i === 5 || i === 7 ? 'lb' : null), scope: 'col', text: x[0] + (x[1] ? '（' + x[1] + '）' : '') }); }))),
          h('tbody', {}, (c.cues || []).map(function (r) {
            return h('tr', { class: r.fit ? null : 'bad' },
              h('td', { text: r.cue + (r.kind === 'latin' ? '（非漢字）' : '') }), h('td', { text: String(r.chars) }), h('td', { text: Number(r.orig).toFixed(2) }), h('td', { text: Number(r.avail).toFixed(2) }),
              h('td', { text: Number(r.new).toFixed(2) }), h('td', { class: 'lb', text: r.new_src }), h('td', { text: Number(r.tempo).toFixed(3) }),
              h('td', { class: 'lb', text: r.fit ? '是' : '否（多 ' + Number(r.over).toFixed(2) + ' 秒）' }), h('td', { class: 'tx', text: r.text }));
          })))));
      add(dlg, h('details', { class: 'small' }, h('summary', { text: '完整預覽文字（media fix --dry-run）' }), h('pre', { class: 'preview', id: 'preview', text: pv.preview || pv.stdout })));
    }
    function azBox() {      // 選 Azure 時：已設定／還沒設定／skill 太舊，與「設定 Azure…」按鈕
      if (!az) return h('p', { class: 'muted small', id: 'out-az', text: '讀取 Azure 設定…' });
      if (!az.supported) return h('div', { id: 'out-az' }, reasons([az.why]));
      var failed = az.check && az.check.ok === false;
      return h('div', { class: 'model-box', id: 'out-az' },
        h('p', { class: 'small', id: 'out-az-line', text: azLine(az) + (o.mode === 'a' ? '。A 只產生 SSML（不連網、不用金鑰）。' : '') }),
        failed ? h('p', { class: 'msg err small', id: 'out-az-fail', text: '檢查失敗：' + az.check.reason }) : null,
        az.env_key ? h('p', { class: 'msg warn small', text: '目前用的是環境變數 AZURE_SPEECH_KEY（網頁存的值會被蓋過）。' }) : null,
        h('div', { class: 'row' }, h('button', { class: (!az.key_set || failed) ? 'btn primary' : 'btn', type: 'button', id: 'out-az-setup', onclick: function () {
          openAzure(function (i) { if (i) az = i; load(S.id).then(function () { pv = null; paint(); }); }, failed);
        } }, az.key_set ? (failed ? '更換金鑰…' : 'Azure 設定…') : '設定 Azure…')));
    }
    paint();
    document.body.appendChild(ov);
    if (o.engine === 'azure') loadAz();
    if (preset) preview();
  }

  // ---------------------------------------------------------------- Azure（1.2.0）：設定金鑰與區域（網頁輸入）、已設定、更換、刪除、檢查連線
  // 金鑰只放在 POST /api/azure/save 的本文：本機服務先檢查連線，通過才交給 tts-polyphone 存（Windows DPAPI／macOS 鑰匙圈／Linux 檔案）。
  // 金鑰不進網址、不存在這個頁面的任何地方（送出後清掉輸入框）、服務也不回傳。
  var AZ_SRC = { env: '環境變數', dpapi: 'DPAPI', keychain: '鑰匙圈', file: '檔案', session: '只這次用' };
  function azLine(i) {
    if (!i) return '';
    if (!i.supported) return 'Azure：' + (i.why || '要先把 tts-polyphone 更新到 1.2.0');
    if (!i.key_set) return 'Azure：還沒設定金鑰';
    return 'Azure：已設定（區域 ' + i.region + '，來源：' + (AZ_SRC[i.source] || i.source_label) + '）';
  }
  function azCheckMsg(c) {
    if (!c) return null;
    return c.ok ? h('p', { class: 'msg ok small', id: 'az-check-ok', text: '連線檢查：正常（區域 ' + c.region + '，' + hhmmss(c.at) + '）' })
      : h('p', { class: 'msg err', id: 'az-check-fail', text: '檢查失敗：' + c.reason });
  }
  function openAzure(onChange, startForm) {
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '設定 Azure' });
    var dlg = h('div', { class: 'dialog narrow', id: 'azure-dialog' });
    add(ov, dlg);
    var info = null, form = !!startForm, msg = null, busy = false, delAsk = false;
    var f = { region: '', other: '', voice: '', mode: 'save' };
    var keyInp = h('input', { type: 'password', id: 'az-key', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', 'data-lpignore': 'true',
      'aria-label': 'Azure Speech 金鑰', name: 'az-k-' + Math.random().toString(36).slice(2) });
    function close() { keyInp.value = ''; ov.remove(); if (onChange) onChange(info); }
    function actions(btns) { add(dlg, h('div', { class: 'actions' }, btns)); }
    function post(op, body) {
      busy = true; paint();
      return api('POST', '/api/azure/' + op, body || {}).then(function (r) {
        busy = false;
        if (r.ok) { info = r.data; msg = info.message ? { cls: (info.check && info.check.ok === false) ? 'err' : 'ok', text: info.message } : null; }
        else msg = { cls: 'err', text: why(r) };
        return r;
      });
    }
    function regionVal() { return f.region === '__other' ? f.other.trim().toLowerCase() : f.region; }
    function paintForm() {
      var replacing = info.key_set && info.stored;
      add(dlg, h('h2', { text: replacing ? '更換 Azure 設定' : '設定 Azure' }));
      add(dlg, h('p', { class: 'small', text: '輸入 Azure AI Speech 資源的金鑰與區域（Azure 入口網站 → Speech 資源 →「金鑰與端點」）。' +
        '金鑰只送到這台電腦上的讀音校正服務；存檔前先檢查一次連線，通過才存。' }));
      add(dlg, h('p', { class: 'small muted', id: 'az-store-note', text: '存法：' + info.store_note + '。' }));
      if (!info.encrypted) add(dlg, h('p', { class: 'msg warn', id: 'az-noenc', text: '這個系統（Linux）的金鑰存成權限 600 的檔案，沒有加密：只有你的帳號讀得到，但不是加密。' }));
      if (info.env_key) add(dlg, h('p', { class: 'msg warn', id: 'az-env', text: '目前用的是環境變數 AZURE_SPEECH_KEY，網頁存的值會被環境變數蓋過：仍可以存，但要先移除環境變數才會生效。' }));
      var regSel = h('select', { id: 'az-region', 'aria-label': '區域', onchange: function (e) { f.region = e.target.value; paint(); } },
        info.regions.map(function (x) { var op = h('option', { value: x, text: x }); if (x === f.region) op.selected = true; return op; })
          .concat([(function () { var op = h('option', { value: '__other', text: '其他（自己填）' }); if (f.region === '__other') op.selected = true; return op; })()]));
      var voiceSel = h('select', { id: 'az-voice', 'aria-label': '預設聲音', onchange: function (e) { f.voice = e.target.value; } },
        [['', '不指定（' + (info.default_voice || '').replace('zh-TW-', '').replace('Neural', '') + '）']].concat(info.voices.map(function (v) { return [v.name, v.label + ' ' + v.name.replace('zh-TW-', '')]; })).map(function (x) {
          var op = h('option', { value: x[0], text: x[1] }); if (x[0] === f.voice) op.selected = true; return op;
        }));
      keyInp.placeholder = replacing ? '留空＝沿用已存的金鑰（只改區域或預設聲音）' : '貼上金鑰（輸入時不顯示）';
      add(dlg, h('div', { class: 'form' },
        h('label', { class: 'field' }, h('span', { class: 'small', text: '金鑰' + (replacing ? '（選填）' : '') }), keyInp),
        h('label', {}, '區域', regSel),
        f.region === '__other' ? h('label', { class: 'field' }, h('span', { class: 'small', text: '區域名稱（小寫英文與數字，例 eastasia）' }),
          h('input', { type: 'text', id: 'az-region-other', value: f.other, autocomplete: 'off', 'aria-label': '自己填的區域', oninput: function (e) { f.other = e.target.value; } })) : null,
        h('label', {}, '預設聲音（選填）', voiceSel),
        h('div', { class: 'opts', role: 'radiogroup', 'aria-label': '怎麼用這把金鑰' },
          h('label', {}, h('input', { type: 'radio', name: 'az-mode', id: 'az-mode-save', checked: f.mode === 'save', onchange: function () { f.mode = 'save'; } }),
            h('span', { text: '存起來（' + info.store_label + '；下次開工具、Claude Code、Codex 都用這把）' })),
          h('label', {}, h('input', { type: 'radio', name: 'az-mode', id: 'az-mode-session', checked: f.mode === 'session', onchange: function () { f.mode = 'session'; } }),
            h('span', { text: '只這次用（只放在讀音校正的記憶體裡，關掉工具就沒有；不寫任何檔）' })))));
      add(dlg, h('p', { class: 'privacy', text: '檢查連線只換存取權杖、讀聲音清單，不合成、不收費。之後用 Azure 合成會依字元數計費（免費層每月有額度），執行前的預覽會列出字數與預估費用。' }));
      if (msg) add(dlg, h('p', { class: 'msg ' + msg.cls, id: 'az-msg', text: msg.text }));
      actions([h('button', { class: 'btn', type: 'button', onclick: function () { if (info.key_set) { form = false; msg = null; paint(); } else close(); } }, info.key_set ? '返回' : '取消'),
        h('button', { class: 'btn primary', type: 'button', id: 'az-save', disabled: busy, onclick: save }, busy ? '檢查中…' : (f.mode === 'session' ? '檢查並使用' : '檢查並儲存'))]);
    }
    function save() {
      var key = keyInp.value.trim();
      var reg = regionVal();
      if (!reg) { msg = { cls: 'err', text: '請選或填區域' }; paint(); return; }
      if (!key && (f.mode === 'session' || !(info.key_set && info.stored))) { msg = { cls: 'err', text: '請輸入金鑰' }; paint(); return; }
      var body = { region: reg, voice: f.voice, mode: f.mode };
      if (key) body.key = key;
      post('save', body).then(function (r) {
        body.key = null; key = null;
        if (r.ok) { keyInp.value = ''; form = false; delAsk = false; if (onChange) onChange(info); }
        paint();
      });
    }
    function paintView() {
      add(dlg, h('h2', { text: 'Azure 設定' }));
      var failed = info.check && info.check.ok === false;
      add(dlg, h('dl', { class: 'facts', id: 'az-status' },
        h('dt', { text: '狀態' }), h('dd', {}, h('span', { class: 'chip', id: 'az-state', text: '已設定' }), failed ? h('span', { class: 'chip bad', id: 'az-fail-chip', text: '檢查失敗' }) : null),
        h('dt', { text: '區域' }), h('dd', { id: 'az-region-now', text: info.region }),
        h('dt', { text: '來源' }), h('dd', { id: 'az-source', text: AZ_SRC[info.source] || info.source_label }),
        h('dt', { text: '存法' }), h('dd', { class: 'small', text: info.store_note }),
        h('dt', { text: '預設聲音' }), h('dd', { text: info.voice || '不指定（' + info.default_voice + '）' }),
        h('dt', { text: '金鑰' }), h('dd', { class: 'small muted', text: '不顯示（任何字元都不顯示）' })));
      if (failed) add(dlg, azCheckMsg(info.check));
      if (info.env_key) add(dlg, h('p', { class: 'msg warn', id: 'az-env', text: '目前用的是環境變數 AZURE_SPEECH_KEY，網頁存的值會被環境變數蓋過；要先移除環境變數才會生效。' }));
      if (info.session) add(dlg, h('p', { class: 'msg warn small', id: 'az-session', text: '目前用的是「只這次用」的金鑰（只在記憶體裡，關掉工具就沒有）。' }));
      if (!info.encrypted && info.stored) add(dlg, h('p', { class: 'msg warn small', id: 'az-noenc', text: '這台電腦的金鑰存成權限 600 的檔案，沒有加密。' }));
      if (info.migrate) add(dlg, h('div', { class: 'row' }, h('p', { class: 'msg warn small', text: '共用區還有 1.1.x 存的明碼金鑰檔：建議搬進 macOS 鑰匙圈（搬完刪舊檔）。' }),
        h('button', { class: 'btn', type: 'button', id: 'az-migrate', onclick: function () { post('migrate').then(paint); } }, '搬進鑰匙圈')));
      if (info.error) add(dlg, h('p', { class: 'msg err', text: info.error }));
      if (msg) add(dlg, h('p', { class: 'msg ' + msg.cls, id: 'az-msg', text: msg.text }));
      else if (!failed && info.check) add(dlg, azCheckMsg(info.check));
      var change = h('button', { class: failed ? 'btn primary' : 'btn', type: 'button', id: 'az-change', onclick: function () {
        form = true; msg = null; f.region = info.regions.indexOf(info.region) >= 0 ? info.region : '__other'; f.other = f.region === '__other' ? info.region : '';
        f.voice = info.voice || ''; f.mode = 'save'; paint();
      } }, '更換…');
      var check = h('button', { class: 'btn', type: 'button', id: 'az-check', disabled: busy, onclick: function () { post('check').then(paint); } }, busy ? '檢查中…' : '檢查連線');
      var del = delAsk ? [h('span', { class: 'small', id: 'az-del-ask', text: info.env_key && !info.stored ? '共用區沒有存的金鑰（用的是環境變數）。' : '刪除共用區存的金鑰、區域與預設聲音？' }),
        h('button', { class: 'btn warn', type: 'button', id: 'az-del-yes', onclick: function () { delAsk = false; post('remove').then(function () { paint(); if (onChange) onChange(info); }); } }, '確定刪除'),
        h('button', { class: 'btn', type: 'button', onclick: function () { delAsk = false; paint(); } }, '不刪')]
        : [h('button', { class: 'btn', type: 'button', id: 'az-del', disabled: !info.stored, title: info.stored ? '' : '共用區沒有存的金鑰', onclick: function () { delAsk = true; paint(); } }, '刪除…')];
      var row = failed ? [change, check] : [check, change];
      if (info.session) row.push(h('button', { class: 'btn', type: 'button', id: 'az-forget', onclick: function () { post('forget').then(paint); } }, '清掉只這次用的金鑰'));
      actions([h('button', { class: 'btn', type: 'button', id: 'az-close', onclick: close }, '關閉')].concat(del, row));
    }
    function paint() {
      clear(dlg);
      if (!info) { add(dlg, h('h2', { text: 'Azure 設定' }), h('p', { class: 'muted', text: '讀取中…（打開時會檢查一次連線）' })); return; }
      if (!info.supported) {
        add(dlg, h('h2', { text: 'Azure 設定' }), reasons([info.why]),
          info.key_set ? h('p', { class: 'small', text: '目前：' + (info.source_label || '已設定') + '（skill 1.1.x 的單句重合成照常可用）' }) : null);
        actions([h('button', { class: 'btn primary', type: 'button', onclick: close }, '關閉')]);
        return;
      }
      if (form || !info.key_set) paintForm(); else paintView();
    }
    paint();
    document.body.appendChild(ov);
    api('GET', '/api/azure?auto=1').then(function (r) {
      if (!r.ok) { info = null; clear(dlg); add(dlg, h('p', { class: 'msg err', text: why(r) })); actions([h('button', { class: 'btn', type: 'button', onclick: close }, '關閉')]); return; }
      info = r.data;
      f.region = info.regions.indexOf(info.region) >= 0 ? info.region : (info.region ? '__other' : 'eastasia');
      f.other = f.region === '__other' ? info.region : '';
      f.voice = info.voice || '';
      paint();
    });
  }

  // ---------------------------------------------------------------- 教育部辭典（1.2.8）：下載（skill 的 moe download）、自己下載的資料夾、用教育部索引重算
  // 網址、授權、審訂表的連結都由服務從 tts-polyphone 取得（本工具的檔案裡不寫外部網址）
  function kbmb(n) { return n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' KB' : mb(n); }   // 使用說明 PDF 只有 100 KB 左右
  function moeLink(href, text) { return href ? h('a', { href: href, target: '_blank', rel: 'noopener noreferrer', text: text || href }) : null; }
  function openMoe(opts) {
    opts = opts || {};
    var doc = opts.doc || null;
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '教育部辭典' });
    var dlg = h('div', { class: 'dialog narrow', id: 'moe-dialog' });
    add(ov, dlg);
    var timer = null, closed = false, info = null, pv = null, err = '', warn = opts.reason || '', changed = false;
    function close() { closed = true; clearTimeout(timer); ov.remove(); if (changed && doc) load(doc); else if (changed && !doc && opts.onDone) opts.onDone(); }
    function actions(btns) { add(dlg, h('div', { class: 'actions' }, btns)); }
    function head(sub) {
      clear(dlg);
      add(dlg, h('h2', { text: sub ? '教育部辭典：' + sub : '教育部辭典' }));
      if (warn) add(dlg, h('p', { class: 'msg warn', id: 'moe-warn', text: warn }));
      if (err) add(dlg, h('p', { class: 'msg err', id: 'moe-err', text: err }));
    }
    function reviewNote(rv) {
      if (!rv) return null;
      return h('div', { class: 'small', id: 'moe-review' }, h('b', { text: '審訂表（只供參考）：' }),
        '《' + (rv.title || '國語一字多音審訂表') + '》請自行下載，工具不代為下載——公告頁沒有載明授權條款、原址已失效。要用的話下載後放進 raw/ 再建索引；沒有它也能用 moe-strict。',
        h('div', { class: 'mono small' }, moeLink(rv.archive, 'Internet Archive 的保存檔')), h('div', { class: 'muted small', text: '原址（已失效）：' + (rv.original || '') }));
    }
    function verText(v) { v = v || {}; return '修訂本 ' + (v.dict || '?') + '、簡編本 ' + (v.concised || '?'); }
    function paintStatus() {
      head();
      if (!info) { actions([h('button', { class: 'btn', type: 'button', onclick: close }, '關閉')]); return; }
      var dd = info.doc, can = info.download || {};
      add(dlg, h('p', { class: 'small', text: '讀音標準 moe-strict（只認教育部讀音）要用教育部的《重編國語辭典修訂本》與《國語辭典簡編本》。辭典由這台電腦從教育部「國語辭典公眾授權網」下載、在本機建索引，只在這台電腦查詢。' }));
      add(dlg, h('dl', { class: 'facts', id: 'moe-status' },
        h('dt', { text: '索引' }), h('dd', { id: 'moe-state', class: info.ok ? null : 'bad' }, info.ok ? h('span', { text: '已有：' + verText(info.versions) + '（建立 ' + (ymdhm(info.built_at) || info.built_at || '—') + '）' }) : h('span', { text: '還沒有' }),
          info.ok ? h('div', { class: 'mono small', text: info.label }) : (info.default ? h('div', { class: 'muted small', text: '下載後放在 ' + info.default + '（共用區：Claude Code、Codex 與本工具共用）' }) : null)),
        dd ? h('dt', { text: '這份' }) : null,
        dd ? h('dd', { id: 'moe-doc' }, h('span', { text: dd.available ? 'moe-strict 可以用' : dd.index ? (dd.recompute.length ? dd.recompute.length + ' 支影片的 detect 是在有索引之前做的：重算後 moe-strict 才能用' : '這份的 detect 不是用教育部索引做的（' + (dd.other.join('、') || '—') + '）：用 tts-polyphone 的 detect --moe 重跑') : 'moe-strict 還不能用（沒有教育部索引）' }),
          dd.index && dd.label && dd.label !== info.label ? h('div', { class: 'mono small', text: '這份用的索引：' + dd.label }) : null) : null,
        info.license ? h('dt', { text: '授權' }) : null, info.license ? h('dd', {}, h('b', { text: info.license.name }), h('div', { class: 'mono small' }, moeLink(info.license.url, '授權條款原文'), '　', moeLink(info.portal, '國語辭典公眾授權網'))) : null));
      add(dlg, reviewNote(info.review));
      if (!can.ok) add(dlg, reasons(['不能從這裡下載：' + can.why]));
      var j = info.job && info.job.state === 'running' ? info.job : null;
      var btns = [h('button', { class: 'btn', type: 'button', onclick: close }, '關閉')];
      if (dd && dd.index && dd.recompute.length) btns.push(h('button', { class: 'btn primary', type: 'button', id: 'btn-moe-redo', onclick: redoPlan }, '用教育部索引重算…'));
      btns.push(h('button', { class: 'btn', type: 'button', id: 'btn-moe-pick', disabled: !can.ok || !!j, title: can.ok ? '已經用瀏覽器下載了：選放 zip（或解開的 xlsx）的資料夾' : can.why, onclick: pick }, '已經自己下載了：選資料夾…'));
      btns.push(h('button', { class: 'btn' + (dd && dd.recompute.length && dd.index ? '' : ' primary'), type: 'button', id: 'btn-moe-download', disabled: !can.ok, title: can.ok ? '' : can.why,
        onclick: function () { if (j) poll(); else preview(null); } }, j ? '下載中 ' + Math.floor(j.percent) + '%（看進度）' : info.ok ? '檢查新版本…' : '下載教育部辭典…'));
      actions(btns);
    }
    function paintPreview() {
      head(pv && pv.local ? '用自己下載的檔' : '下載');
      if (!pv) { actions([h('button', { class: 'btn', type: 'button', onclick: paintStatus }, '返回')]); return; }
      add(dlg, h('p', { class: 'small', text: pv.local ? '從你選的資料夾（' + (pv.from_label || '') + '）核對後放進共用區、建索引；不連網、不改那個資料夾。請確認：' : '下載前請確認（這一步只讀了教育部的下載頁，還沒有下載）：' }));
      var kind = { zip: '資料檔', xlsx: '資料檔', usage: '使用說明', review: '審訂表' };
      add(dlg, h('dl', { class: 'facts', id: 'moe-preview' },
        pv.local ? null : h('dt', { text: '來源' }), pv.local ? null : h('dd', {}, h('span', { class: 'mono small', text: pv.source || '' }), pv.test_source ? h('span', { class: 'chip', text: '測試用的本機來源' }) : null,
          h('div', { class: 'muted small', text: '教育部「國語辭典公眾授權網」。只從這裡下載。' })),
        h('dt', { text: '授權' }), h('dd', {}, h('b', { text: (pv.license || {}).name || '—' }), h('div', { class: 'muted small', text: (pv.license || {}).note || '' }),
          h('div', { class: 'mono small' }, moeLink((pv.license || {}).url, '授權條款原文'))),
        h('dt', { text: '出處' }), h('dd', { id: 'moe-attr' }, (pv.attribution || []).map(function (t) { return h('div', { class: 'small', text: t }); }),
          h('div', { class: 'muted small', text: '辭典附的使用說明（PDF）會一起放好、完整保留。' })),
        h('dt', { text: '檔案' }), h('dd', { id: 'moe-files' }, pv.build_only ? h('div', { class: 'small', text: '目前的版本已經下載了，只要建索引（' + verText(pv.versions) + '）' }) : null,
          (pv.files || []).map(function (f) {
            return h('div', { class: 'small', text: (kind[f.kind] || f.kind) + '：' + f.name + '（' + (f.size != null ? kbmb(f.size) : '大小不明') +
              (f.have ? '，已下載 ' + kbmb(f.have) + '，會續傳' : '') + '）' });
          }),
          (pv.replace || []).map(function (r) { return h('div', { class: 'small msg warn', text: '換版：《' + r.title + '》' + r.old + ' → ' + r.new + '（新版核對通過、放好之後才刪舊版）' }); })),
        h('dt', { text: '放到' }), h('dd', {}, h('span', { class: 'mono small', text: pv.raw || '' }), h('div', { class: 'muted small', text: '索引：' + (pv.index || '') + '。tts-polyphone 的預設位置：Claude Code、Codex 與本工具共用。' })),
        h('dt', { text: '磁碟空間' }), h('dd', { class: pv.enough ? null : 'bad', text: '需要約 ' + mb(pv.need) + '・可用 ' + mb(pv.free) + (pv.enough ? '' : '——不夠，請先清出空間') }),
        h('dt', { text: '不得散布' }), h('dd', { class: 'small', id: 'moe-nodist', text: pv.no_distribute || '' })));
      add(dlg, reviewNote(pv.review));
      var go = pv.local ? '同意並放進來' : (pv.have ? '同意並繼續下載' : '同意並下載');
      add(dlg, h('p', { class: 'privacy', text: '按「' + go + '」' + (pv.local ? '會在背景核對、放好、建索引。' : '會在背景從上面的來源下載（要連網，約 ' + mb(Math.max(0, (pv.size || 0) - (pv.have || 0))) + '），完成後自動建索引。可以取消，之後再按會續傳。') +
        '除了這些檔，不會送出或下載其他東西。' }));
      actions([h('button', { class: 'btn', type: 'button', onclick: paintStatus }, '取消'),
        h('button', { class: 'btn primary', type: 'button', id: 'btn-moe-go', disabled: !pv.enough, title: pv.enough ? '' : '磁碟空間不夠', onclick: start }, go)]);
    }
    function paintJob(j) {
      head('下載');
      var pct = j.total ? Math.min(100, j.percent) : (j.state === 'done' ? 100 : 0);
      var lab = j.state === 'running' ? j.phase_label : j.state === 'done' ? '完成' : j.state === 'cancelled' ? '已取消' : '沒有完成';
      add(dlg, h('div', { class: 'prog big' + (j.state === 'failed' ? ' failed' : j.state === 'cancelled' ? ' paused' : ''), role: 'status', id: 'moe-prog' },
        h('span', { class: 'bar', 'aria-hidden': 'true' }, (function () { var i = h('i'); i.style.width = pct + '%'; return i; })()),
        h('span', { text: lab + '・' + pct.toFixed(1) + '%' })));
      add(dlg, h('p', { class: 'small', id: 'moe-bytes', text: (j.total ? '已下載 ' + mb(j.done) + '／' + mb(j.total) + (j.rate ? '・' + mb(j.rate) + '/秒' : '') + '・' : '') +
        Math.round(j.elapsed) + ' 秒' + (j.resumed ? '・從上次中斷的地方續傳' : '') + (j.phase === 'build' ? '・建索引中（第一次會由 uv 下載臨時套件 openpyxl）' : '') }));
      if (j.state === 'running') {
        actions([h('button', { class: 'btn', type: 'button', id: 'btn-moe-cancel', onclick: cancel }, '取消'),
          h('button', { class: 'btn', type: 'button', id: 'btn-moe-bg', onclick: close }, '在背景繼續（關閉這個視窗）')]);
        return;
      }
      if (j.state === 'done') {
        changed = true;
        var r = j.result || {}, dd = null;
        add(dlg, h('p', { class: 'msg ok', id: 'moe-done', text: '完成：教育部辭典已放好、索引已建好（' + verText(r.versions) + '，' + (r.label || '共用區') + '）。已重新檢查。' }));
        var slot = h('div', { id: 'moe-done-doc' });        // 這份接下來要做什麼（讀完狀態再填；放在按鈕上面）
        add(dlg, slot);
        actions([h('button', { class: 'btn', type: 'button', id: 'btn-moe-close', onclick: close }, '關閉')]);
        refreshDoc(function (x) {
          dd = x && x.doc;
          if (closed) return;
          if (!dd) { add(slot, h('p', { class: 'small', text: '打開工作資料夾後，讀音標準就能選 moe-strict（之後匯入的影片會自動用教育部索引）。' })); return; }
          if (dd.available) add(slot, h('p', { class: 'small', id: 'moe-ready', text: '這份的讀音標準 moe-strict 可以選了。' }));
          else if (dd.recompute.length) add(slot, h('p', { class: 'small', id: 'moe-need-redo', text: '這份有 ' + dd.recompute.length + ' 支影片的 detect 是在下載之前做的：按「用教育部索引重算…」之後 moe-strict 才能用（之後匯入的影片會自動用教育部索引）。' }));
          var b = dlg.querySelector('.actions');
          if (b && dd.recompute.length) add(b, h('button', { class: 'btn primary', type: 'button', id: 'btn-moe-redo', onclick: redoPlan }, '用教育部索引重算…'));
        });
        return;
      }
      if (j.state === 'cancelled') add(dlg, h('p', { class: 'msg warn', id: 'moe-cancelled', text: '已取消：已下載 ' + mb(j.done) + '，留在這台電腦上。再按「繼續下載」會從斷點續傳。' }));
      else {
        add(dlg, h('p', { class: 'msg err', id: 'moe-failed', text: '沒有完成：' + (j.error || '原因不明') }));
        if (j.log && j.log.length) add(dlg, h('pre', { class: 'log', text: j.log.slice(-6).join('\n') }));
      }
      actions([h('button', { class: 'btn', type: 'button', onclick: close }, '關閉'),
        h('button', { class: 'btn', type: 'button', id: 'btn-moe-pick2', onclick: pick }, '改用自己下載的檔…'),
        h('button', { class: 'btn primary', type: 'button', id: 'btn-moe-retry', onclick: function () { preview(null); } }, j.state === 'cancelled' ? '繼續下載…' : '重試…')]);
    }
    function refreshDoc(cb) {
      api('GET', '/api/moe' + (doc ? '?doc=' + doc : '')).then(function (r) { if (r.ok) info = r.data; cb(r.ok ? r.data : null); });
    }
    function status() {
      head(); add(dlg, h('p', { class: 'muted', text: '讀取狀態…' }));
      refreshDoc(function () { if (!closed) paintStatus(); });
    }
    function poll() {
      api('GET', '/api/moe').then(function (r) {
        if (closed) return;
        var j = r.ok ? r.data.job : null;
        if (!j) { err = why(r, '讀不到下載進度'); pv = null; paintPreview(); return; }
        paintJob(j);
        if (j.state === 'running') timer = setTimeout(poll, 700);
      });
    }
    function preview(from) {
      err = ''; warn = ''; head('下載'); add(dlg, h('p', { class: 'muted', text: from ? '讀取資料夾裡的檔…' : '讀取教育部的下載頁，找目前的檔名與大小…（還沒有下載）' }));
      api('POST', '/api/moe/preview', from ? { from: from } : {}).then(function (r) { gotPreview(r); });
    }
    function gotPreview(r) {
      if (closed) return;
      if (r.ok && r.data.running) { poll(); return; }
      if (r.ok && r.data.exists) {
        changed = true; err = ''; warn = '';
        refreshDoc(function () {
          if (closed) return;
          paintStatus();
          var p = h('p', { class: 'msg ok', id: 'moe-exists', text: '已經是最新的版本（' + verText(r.data.versions) + '），不用下載。已重新檢查。' });
          dlg.insertBefore(p, dlg.children[1] || null);
        });
        return;
      }
      pv = r.ok ? r.data.preview : null; err = r.ok ? '' : why(r);
      if (!pv) { paintStatus(); return; }
      paintPreview();
    }
    function pick() {
      err = ''; warn = ''; head('用自己下載的檔');
      add(dlg, h('p', { class: 'small', text: '用瀏覽器下載好的檔：選放 dict_revised_….zip、dict_concised_….zip（或解開後的 .xlsx）與使用說明 PDF 的資料夾。工具核對後放進共用區、建索引，不連網、不改那個資料夾。' }));
      var inp = h('input', { type: 'text', id: 'moe-path', 'aria-label': '資料夾的路徑', placeholder: '或貼上資料夾的路徑' });
      add(dlg, h('div', { class: 'row' }, inp, h('button', { class: 'btn', type: 'button', id: 'btn-moe-path', onclick: function () { if (inp.value.trim()) preview(inp.value.trim()); } }, '用這個資料夾')));
      var wait = h('p', { class: 'muted small', id: 'moe-pick-wait', text: '正在開「選資料夾」視窗…（也可以直接在上面貼上路徑）' });
      add(dlg, wait);
      actions([h('button', { class: 'btn', type: 'button', onclick: paintStatus }, '返回')]);
      api('POST', '/api/moe/pick', {}).then(function (r) {
        if (closed || !dlg.contains(wait)) return;
        if (r.ok && r.data.ok === false) {      // 取消、叫不出視窗：留在這個畫面，可以貼路徑
          wait.textContent = r.data.status === 'cancel' ? '沒有選資料夾：可以在上面貼上路徑，或按「返回」。' : (r.data.message || '');
          return;
        }
        gotPreview(r);
      });
    }
    function start() {
      api('POST', '/api/moe/download', {}).then(function (r) {
        if (!r.ok) { err = why(r); paintPreview(); return; }
        paintJob(r.data.job); timer = setTimeout(poll, 500);
      });
    }
    function cancel() { api('POST', '/api/moe/cancel', {}).then(function () { clearTimeout(timer); poll(); }); }
    function redoPlan() {
      if (!doc) return;
      warn = '';
      api('POST', '/api/doc/' + doc + '/moe', { dry_run: true }).then(function (r) {
        if (closed) return;
        head('用教育部索引重算');
        if (!r.ok) { add(dlg, h('p', { class: 'msg err', text: why(r) })); actions([h('button', { class: 'btn', type: 'button', onclick: status }, '返回')]); return; }
        var pl = r.data;
        add(dlg, h('dl', { class: 'facts', id: 'moe-redo-plan' },
          h('dt', { text: '影片' }), h('dd', { text: pl.stems.join('、') }),
          h('dt', { text: '索引' }), h('dd', {}, h('span', { text: verText(pl.versions) }), h('div', { class: 'mono small', text: pl.index })),
          h('dt', { text: '會寫' }), h('dd', { class: 'small', text: pl.writes.join('；') }),
          h('dt', { text: '影響' }), h('dd', { class: 'small', text: pl.effect })));
        if (pl.other && pl.other.length) add(dlg, h('p', { class: 'small msg warn', text: '這些稿件的 detect 是用 tts-polyphone 指令做的，這裡不重算：' + pl.other.join('、') + '（用 detect --moe 重跑）' }));
        add(dlg, h('p', { class: 'privacy', text: '沿用原本的 g2pW 結果（不重跑 g2pW、不用 uv、不連網），幾秒就好。原影片、原字幕、已確認的決定都不變。' }));
        actions([h('button', { class: 'btn', type: 'button', onclick: status }, '返回'),
          h('button', { class: 'btn primary', type: 'button', id: 'btn-moe-redo-go', onclick: function () {
            api('POST', '/api/doc/' + doc + '/moe', {}).then(function (x) {
              if (!x.ok) { alertBox(why(x)); return; }
              closed = true; clearTimeout(timer); ov.remove();
              load(doc).then(function () { jobDialog(); });
            });
          } }, '重算')]);
      });
    }
    document.body.appendChild(ov);
    if (opts.job) poll(); else status();
  }

  // ---------------------------------------------------------------- g2pW 模型（1.1.1）：下載、指定現有資料夾
  function mb(n) { return n >= 1073741824 ? (n / 1073741824).toFixed(2) + ' GB' : (n / 1048576).toFixed(1) + ' MB'; }
  function modelCaps() { return (S && S.media && S.media.caps && S.media.caps.model) || null; }
  function afterModel(refresh) {    // 模型好了：重新載入這份（灰掉的功能重新判斷），再叫開著的對話框重畫
    return load(S.id).then(function () { if (refresh) refresh(); });
  }
  function modelBox(refresh) {      // 缺模型時，提醒旁的兩個按鈕（下載、指定現有資料夾）
    var m = modelCaps();
    if (!m || m.ok) return null;
    var j = m.job && m.job.state === 'running' ? m.job : null;
    var dl = m.download || {};
    return h('div', { class: 'model-box', id: 'model-box' },
      h('p', { class: 'small', text: m.hint }),
      (m.notes || []).map(function (t) { return h('p', { class: 'small msg warn', text: t }); }),
      h('div', { class: 'row' },
        h('button', { class: 'btn primary', type: 'button', id: 'btn-model-download', disabled: !dl.ok, title: dl.ok ? '' : dl.why,
          onclick: function () { openModelDownload(refresh); } }, j ? '下載中 ' + Math.floor(j.percent) + '%（看進度）' : '下載 g2pW 模型…'),
        h('button', { class: 'btn', type: 'button', id: 'btn-model-folder', onclick: function () { openModelFolder(refresh); } }, '指定現有模型資料夾…')),
      dl.ok ? null : reasons(['不能從這裡下載：' + dl.why]));
  }

  function openModelDownload(refresh) {
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '下載 g2pW 模型' });
    var dlg = h('div', { class: 'dialog narrow', id: 'model-dialog' });
    add(ov, dlg);
    var timer = null, pv = null, err = '', closed = false;
    function close() { closed = true; clearTimeout(timer); ov.remove(); }
    function actions(btns) { add(dlg, h('div', { class: 'actions' }, btns)); }
    function paintPreview() {
      clear(dlg);
      add(dlg, h('h2', { text: '下載 g2pW 模型' }));
      if (err) { add(dlg, h('p', { class: 'msg err', id: 'model-err', text: err })); }
      if (!pv) { actions([h('button', { class: 'btn', type: 'button', onclick: close }, '關閉')]); return; }
      add(dlg, h('p', { class: 'small', text: 'detect（找出破音字）要用 g2pW 模型。下載前請確認：' }));
      add(dlg, h('dl', { class: 'facts', id: 'model-preview' },
        h('dt', { text: '來源' }), h('dd', {}, h('span', { class: 'mono small', text: pv.source }), pv.test_source ? h('span', { class: 'chip', text: '測試用的本機來源' }) : null,
          h('div', { class: 'muted small', text: 'g2pW 作者在 Hugging Face 發布（' + (pv.page || '') + '）。只從這裡下載。' })),
        h('dt', { text: '授權' }), h('dd', {}, h('b', { text: pv.license || '—' }), h('div', { class: 'muted small', text: pv.license_note || '' }),
          h('div', { class: 'mono small', text: (pv.license_urls || []).join('　') })),
        h('dt', { text: '大小' }), h('dd', { text: 'zip ' + mb(pv.size) + '（' + pv.size.toLocaleString() + ' bytes），解開後約 ' + mb(pv.unpacked) + '；下載完核對 SHA-256 才解壓' }),
        h('dt', { text: '放到' }), h('dd', {}, h('span', { class: 'mono small', text: pv.dest }), h('div', { class: 'muted small', text: 'tts-polyphone 的預設位置：下載完不用另外設定，Claude Code 與 Codex 共用。' })),
        h('dt', { text: '磁碟空間' }), h('dd', { class: pv.enough ? null : 'bad', text: '需要 ' + mb(pv.need) + '（zip 與解開的模型同時要放；完成後刪掉 zip）・可用 ' + mb(pv.free) + (pv.enough ? '' : '——不夠，請先清出空間') }),
        pv.have ? h('dt', { text: '已下載' }) : null, pv.have ? h('dd', { text: mb(pv.have) + '（上次中斷的部分：會從這裡續傳）' }) : null,
        h('dt', { text: 'tokenizer' }), h('dd', { class: 'small', text: pv.tokenizer || '' })));
      add(dlg, h('p', { class: 'privacy', text: '按「' + (pv.have ? '繼續下載' : '開始下載') + '」會在背景從上面的來源下載（要連網，約 ' + mb(pv.size - (pv.have || 0)) + '）。可以取消，之後再按會續傳。除了這個模型，不會送出或下載其他東西。' }));
      actions([h('button', { class: 'btn', type: 'button', onclick: close }, '取消'),
        h('button', { class: 'btn primary', type: 'button', id: 'btn-model-go', disabled: !pv.enough, title: pv.enough ? '' : '磁碟空間不夠', onclick: start }, pv.have ? '繼續下載' : '開始下載')]);
    }
    function paintJob(j) {
      clear(dlg);
      add(dlg, h('h2', { text: '下載 g2pW 模型' }));
      var pct = j.total ? Math.min(100, j.percent) : 0;
      var lab = j.state === 'running' ? j.phase_label : j.state === 'done' ? '完成' : j.state === 'cancelled' ? '已取消' : '沒有完成';
      add(dlg, h('div', { class: 'prog big' + (j.state === 'failed' ? ' failed' : j.state === 'cancelled' ? ' paused' : ''), role: 'status', id: 'model-prog' },
        h('span', { class: 'bar', 'aria-hidden': 'true' }, (function () { var i = h('i'); i.style.width = pct + '%'; return i; })()),
        h('span', { text: lab + '・' + pct.toFixed(1) + '%' })));
      add(dlg, h('p', { class: 'small', id: 'model-bytes', text: '已下載 ' + mb(j.done) + '／' + mb(j.total || 0) + (j.rate ? '・' + mb(j.rate) + '/秒' : '') +
        '・' + Math.round(j.elapsed) + ' 秒' + (j.resumed ? '・從上次中斷的地方續傳' : '') }));
      if (j.state === 'running') {
        actions([h('button', { class: 'btn', type: 'button', id: 'btn-model-cancel', onclick: cancel }, '取消下載'),
          h('button', { class: 'btn', type: 'button', id: 'btn-model-bg', onclick: function () { close(); afterModel(refresh); } }, '在背景繼續（關閉這個視窗）')]);
        return;
      }
      if (j.state === 'done') {
        add(dlg, h('p', { class: 'msg ok', id: 'model-done', text: '完成：模型已放到 ' + ((j.result && j.result.label) || '預設位置') + '。已重新檢查，「匯入並檢查」可以用了（不用重開）。' }));
        actions([h('button', { class: 'btn primary', type: 'button', id: 'btn-model-close', onclick: close }, '關閉')]);
        return;
      }
      if (j.state === 'cancelled') {
        add(dlg, h('p', { class: 'msg warn', id: 'model-cancelled', text: '已取消：已下載 ' + mb(j.done) + '，留在這台電腦上。再按「繼續下載」會從斷點續傳。' }));
      } else {
        add(dlg, h('p', { class: 'msg err', id: 'model-failed', text: '沒有完成：' + (j.error || '原因不明') }));
        if (j.log && j.log.length) add(dlg, h('pre', { class: 'log', text: j.log.slice(-6).join('\n') }));
      }
      actions([h('button', { class: 'btn', type: 'button', onclick: close }, '關閉'),
        h('button', { class: 'btn primary', type: 'button', id: 'btn-model-retry', onclick: preview }, j.state === 'cancelled' ? '繼續下載…' : '重試…')]);
    }
    function poll() {
      api('GET', '/api/model').then(function (r) {
        if (closed) return;
        var j = r.ok ? r.data.job : null;
        if (!j) { err = why(r, '讀不到下載進度'); pv = null; paintPreview(); return; }
        paintJob(j);
        if (j.state === 'running') timer = setTimeout(poll, 700);
        else if (j.state === 'done') afterModel(refresh);
      });
    }
    function preview() {
      clear(dlg); add(dlg, h('h2', { text: '下載 g2pW 模型' }), h('p', { class: 'muted', text: '讀取下載前的資訊…（不會下載）' }));
      api('POST', '/api/model/preview', {}).then(function (r) {
        if (closed) return;
        if (r.ok && r.data.running) { poll(); return; }
        if (r.ok && r.data.exists) {
          clear(dlg); add(dlg, h('h2', { text: '下載 g2pW 模型' }), h('p', { class: 'msg ok', id: 'model-exists', text: '已經有完整的模型（' + r.data.dest + '），不用下載。已重新檢查。' }));
          actions([h('button', { class: 'btn primary', type: 'button', onclick: close }, '關閉')]);
          afterModel(refresh); return;
        }
        pv = r.ok ? r.data.preview : null; err = r.ok ? '' : why(r); paintPreview();
      });
    }
    function start() {
      api('POST', '/api/model/download', {}).then(function (r) {
        if (!r.ok) { err = why(r); paintPreview(); return; }
        paintJob(r.data.job); timer = setTimeout(poll, 500);
      });
    }
    function cancel() {
      api('POST', '/api/model/cancel', {}).then(function () { clearTimeout(timer); poll(); });
    }
    document.body.appendChild(ov);
    var m = modelCaps();
    if (m && m.job && m.job.state === 'running') poll(); else preview();
  }

  function openModelFolder(refresh) {
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '指定現有模型資料夾' });
    var dlg = h('div', { class: 'dialog narrow', id: 'folder-dialog' });
    add(ov, dlg);
    var msg = null, ok = false;
    function close() { ov.remove(); }
    var inp = h('input', { type: 'text', id: 'model-path', 'aria-label': '模型資料夾的路徑', placeholder: '例：…/G2PWModel（解開後的資料夾）' });
    function done(r) {
      if (r.ok && r.data.saved) { ok = true; msg = { cls: 'ok', text: r.data.message + '。已重新檢查，「匯入並檢查」可以用了。' }; afterModel(refresh); }
      else if (r.ok) msg = { cls: 'warn', text: r.data.message };
      else msg = { cls: 'err', text: why(r) };
      paint();
    }
    function paint() {
      var v = inp.value;
      clear(dlg);
      add(dlg, h('h2', { text: '指定現有模型資料夾' }));
      add(dlg, h('p', { class: 'small', text: '已經有 g2pW 模型（解開後的 G2PWModel 資料夾，裡面有 g2pw.onnx、version、config.py、POLYPHONIC_CHARS.txt、MONOPHONIC_CHARS.txt）時用這個。' +
        '檢查必要檔都在之後，寫進本工具的設定（g2pw_model）；不會複製或修改那個資料夾。' }));
      if (!ok) {
        add(dlg, h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', id: 'btn-pick', onclick: function () {
          msg = { cls: 'muted', text: '已開啟「選資料夾」視窗（可能在瀏覽器後面）…' }; paint();
          api('POST', '/api/model/pick', {}).then(done);
        } }, '選資料夾…')));
        inp.value = v;
        add(dlg, h('label', { class: 'field' }, h('span', { class: 'small', text: '或貼上資料夾路徑' }), inp));
      }
      if (msg) add(dlg, h('p', { class: 'msg ' + msg.cls, id: 'folder-msg', text: msg.text }));
      add(dlg, h('div', { class: 'actions' }, h('button', { class: ok ? 'btn primary' : 'btn', type: 'button', onclick: close }, ok ? '關閉' : '取消'),
        ok ? null : h('button', { class: 'btn primary', type: 'button', id: 'btn-use', onclick: function () {
          api('POST', '/api/model/use', { path: inp.value }).then(done);
        } }, '使用這個資料夾')));
    }
    paint();
    document.body.appendChild(ov);
  }

  // ---------------------------------------------------------------- 匯出診斷資料（1.2.6）
  function openDiag() {
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '匯出診斷資料' });
    var dlg = h('div', { class: 'dialog', id: 'diag-dialog' });
    add(ov, dlg);
    var st = null, pv = null, msg = '', busy = false;
    function close() { ov.remove(); }
    function paint() {
      clear(dlg);
      add(dlg, h('h2', { text: '匯出診斷資料' }));
      add(dlg, h('p', { class: 'small', id: 'diag-ver', text: '版號：讀音校正服務 ' + (SERVER_V || '?') + '、網頁程式（app.js）' + APP_V + '、tts-polyphone ' + (SKILL_V || '?') +
        (SERVER_V && SERVER_V !== APP_V ? '（兩者不同：請重新整理，Ctrl+F5）' : '') }));
      add(dlg, h('p', { class: 'small', text: '讀音校正把每個請求、錯誤、執行的 tts-polyphone 指令與服務的開關記在讀音校正資料夾的 logs/（diag.log，每份 1 MB、最多 5 份，舊的自動刪）。' +
        '預設的記錄不含句子與字幕文字、詞彙、注音、替換字（中文換成「〔中文 N 字〕」），工作資料夾、檔名與路徑換成代號（doc#1、file#1、<HOME>），' +
        '也不記 Azure 金鑰、登入權杖與 cookie。匯出只打包這份預設記錄，加上版本、作業系統、瀏覽器、Python、ffmpeg 與設定的名稱（不含值）。' }));
      if (msg) add(dlg, h('p', { class: 'msg err', id: 'diag-msg', role: 'alert', text: msg }));
      if (pv) {
        add(dlg, h('h3', { text: '要存的內容（' + pv.name + '，' + Math.ceil(pv.bytes / 1024) + ' KB）' }));
        pv.files.forEach(function (f) {
          add(dlg, h('p', { class: 'small muted', text: f.name + '（' + Math.ceil(f.bytes / 1024) + ' KB）' }), h('pre', { class: 'log diag-pv', tabindex: '0', text: f.text || '（空的）' }));
        });
      }
      var detailOn = st && st.detail;
      add(dlg, h('div', { class: 'model-box', id: 'diag-detail' },
        h('label', { class: 'chk' }, h('input', { type: 'checkbox', id: 'diag-detail-on', checked: !!detailOn, disabled: busy || !st, onchange: function (e) { setDetail(e.target.checked); } }),
          h('span', { text: '詳細記錄（預設關）：另外寫 logs/diag-detail.log，含句子、詞彙、注音與指令的完整輸出，只給你自己看，不會放進匯出的檔' })),
        st && !detailOn && st.detail_bytes ? h('button', { class: 'btn tiny warn', type: 'button', id: 'diag-detail-del', disabled: busy, onclick: delDetail }, '刪除詳細記錄（' + Math.ceil(st.detail_bytes / 1024) + ' KB）') : null,
        st && detailOn ? h('p', { class: 'small muted', text: '關掉之後就不再寫；要刪除已經寫的，關掉後按「刪除詳細記錄」。' }) : null));
      add(dlg, h('div', { class: 'actions' },
        h('button', { class: 'btn', type: 'button', onclick: close }, '關閉'),
        h('button', { class: 'btn', type: 'button', id: 'diag-preview', disabled: busy, onclick: preview }, pv ? '重新整理內容' : '看要存的內容'),
        h('button', { class: 'btn primary', type: 'button', id: 'diag-save', disabled: busy || !pv, title: pv ? '' : '先按「看要存的內容」', onclick: save }, '存成 zip…')));
    }
    function status() { api('GET', '/api/diag').then(function (r) { if (r.ok) st = r.data; else msg = why(r); paint(); }); }
    function setDetail(on) {
      busy = true; paint();
      api('POST', '/api/diag/detail', { on: on }).then(function (r) { busy = false; if (r.ok) st = r.data; else msg = why(r); paint(); });
    }
    function delDetail() {
      busy = true; paint();
      api('POST', '/api/diag/delete-detail', {}).then(function (r) { busy = false; if (r.ok) st = r.data; else msg = why(r); paint(); });
    }
    function preview() {
      busy = true; msg = ''; paint();
      api('POST', '/api/diag/preview', { ua: navigator.userAgent, appv: APP_V }).then(function (r) { busy = false; if (r.ok) pv = r.data; else msg = why(r); paint(); });
    }
    function save() {
      if (!pv) return;
      var a = h('a', { href: '/api/diag/export/' + pv.id, download: pv.name });
      document.body.appendChild(a); a.click(); a.remove();
    }
    paint(); status();
    document.body.appendChild(ov);
  }

  // ---------------------------------------------------------------- 匯入詞表
  function openImport() {
    var flush = saveState === 'saved' ? Promise.resolve() : doSave();
    flush.then(function () { return api('POST', '/api/doc/' + S.id + '/import', { dry_run: true }); }).then(function (r) {
      if (!r.ok) { alertBox(why(r)); return; }
      importDialog(r.data.rows, r.data.files);
    });
  }
  function importDialog(rows, files) {
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '匯入詞表' });
    var dlg = h('div', { class: 'dialog', id: 'import-dialog' });
    add(ov, dlg);
    var busy = '', note = '';     // 1.2.6：寫入中（按鈕停用、寫出在做什麼）；note＝沒有寫入時的原因與下一步（寫在按鈕上方，不另開視窗）
    function close() { if (!busy) ov.remove(); }
    function errCount() { return rows.filter(function (r) { return r.error && !r.skip; }).length; }
    function paint() {
      clear(dlg);
      add(dlg, h('h2', { text: '匯入詞表（寫進共用區）' }));
      if (!rows.length) {
        add(dlg, h('p', { text: '還沒有「已確認」的地方。先在左邊逐處確認讀音，再回來匯入。' }),
          h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button', onclick: close }, '關閉')));
        return;
      }
      add(dlg, h('p', { class: 'muted small', text: '預設寫進「自訂詞彙表」（' + files['lexicon-custom.tsv'] + '：你親手確認的，下一次執行就生效）；也可以改寫進「累積詞表」（' +
        files['lexicon-learned.tsv'] + '）。都經 tts-polyphone 的 learn 寫入與檢查衝突；寫入前先備份。字幕與原文稿不會被修改。' }));
      var tb = h('tbody');
      rows.forEach(function (r) {
        function inp(k, label, w) {
          var e = h('input', { type: 'text', value: r[k] || '', 'aria-label': label, oninput: function () { r[k] = e.value; r._dirty = true; } });
          if (w) e.style.minWidth = w;
          return e;
        }
        var conf = r.conflicts && r.conflicts.length;
        add(tb, h('tr', {},
          h('td', { 'data-h': '匯入' }, h('input', { type: 'checkbox', 'aria-label': '匯入這一列', checked: !r.skip, onchange: function (e) { r.skip = !e.target.checked; } })),
          h('td', { 'data-h': '原詞' }, inp('src', '原詞', '4em')),
          h('td', { 'data-h': '讀音（整詞）' }, inp('reading', '讀音', '7em')),
          h('td', { 'data-h': '替換（edge-tts）' }, inp('dst', '替換', '4em')),
          h('td', { 'data-h': '上下文條件' }, inp('ctx', '上下文條件', '6em')),
          h('td', { 'data-h': '寫到' }, h('div', { class: 'opts' },
            h('label', {}, h('input', { type: 'radio', name: 'tg-' + r.id, checked: r.target !== 'learned', onchange: function () { r.target = 'custom'; } }), '自訂詞彙表'),
            h('label', {}, h('input', { type: 'radio', name: 'tg-' + r.id, checked: r.target === 'learned', onchange: function () { r.target = 'learned'; } }), '累積詞表'),
            h('label', {}, h('input', { type: 'checkbox', checked: !!r.local, onchange: function (e) { r.local = e.target.checked; } }), '專案專用'))),
          h('td', { 'data-h': '檢查' },
            r.error ? h('div', { class: 'conf', text: '✕ ' + r.error }) : null,
            conf ? h('div', {}, h('div', { class: 'conf', text: '⚠ 與既有詞條不同：' + r.conflicts.map(function (c) { return c.layer_name + ' 讀音 ' + c.reading + '、替換 ' + c.dst; }).join('；') }),
              h('div', { class: 'opts' },
                h('label', {}, h('input', { type: 'radio', name: 'cf-' + r.id, checked: r.on_conflict !== 'replace', onchange: function () { r.on_conflict = 'keep'; } }), '保留既有的（不寫這筆）'),
                h('label', {}, h('input', { type: 'radio', name: 'cf-' + r.id, checked: r.on_conflict === 'replace', onchange: function () { r.on_conflict = 'replace'; } }), '用新的（取代）'))) : null,
            !r.error && !conf && r.same && r.same.length ? h('div', { class: 'muted small', text: '已有相同詞條（' + r.same.join('、') + '），不會重複寫' }) : null,
            !r.error && !conf && !(r.same && r.same.length) ? h('div', { class: 'small', text: '✓ 可以寫入' }) : null,
            h('div', { class: 'muted small', text: r.engine + '・人耳試聽・例：' + (r.example || '').slice(0, 30) }))));
      });
      add(dlg, h('table', { class: 'grid' }, h('thead', {}, h('tr', {}, ['匯入', '原詞', '讀音（整詞）', '替換（edge-tts）', '上下文條件', '寫到', '檢查'].map(function (x) { return h('th', { text: x }); }))), tb));
      var nErr = errCount();
      if (busy) add(dlg, h('p', { class: 'msg', id: 'imp-busy', role: 'status', text: busy }));
      else if (note) add(dlg, h('p', { class: 'msg err', id: 'imp-note', role: 'alert', text: note }));
      else if (nErr) add(dlg, h('p', { class: 'msg warn', id: 'imp-note', role: 'alert', text: '有 ' + nErr + ' 列格式不對（「檢查」欄的 ✕）：修正後按「重新檢查」，或取消勾選那幾列，才能寫入。' }));
      add(dlg, h('div', { class: 'actions' },
        h('button', { class: 'btn', type: 'button', disabled: !!busy, onclick: close }, '取消（不寫入）'),
        h('button', { class: 'btn', type: 'button', disabled: !!busy, onclick: function () { note = ''; recheck(); } }, '重新檢查'),
        h('button', { class: 'btn primary', type: 'button', id: 'btn-import-go', disabled: !!busy, 'aria-busy': busy ? 'true' : 'false', onclick: commit }, busy ? '寫入中…' : '確定寫入')));
      var ne = document.getElementById('imp-note') || document.getElementById('imp-busy');
      if (ne && ne.scrollIntoView) ne.scrollIntoView({ block: 'nearest' });
    }
    function recheck() {
      return api('POST', '/api/doc/' + S.id + '/import', { dry_run: true, rows: rows }).then(function (r) {
        if (!r.ok) { note = '重新檢查沒有完成：' + why(r); paint(); return false; }
        rows = r.data.rows.map(function (x, i) { return Object.assign(x, { skip: rows[i].skip, target: rows[i].target, on_conflict: rows[i].on_conflict }); });
        paint(); return true;
      });
    }
    function commit() {
      if (busy) return;                 // 防連按：一次只送一個
      var todo = rows.filter(function (r) { return !r.skip; }).length;
      note = '';
      if (!todo) { note = '沒有勾選要匯入的列：在「匯入」欄勾選後再按「確定寫入」。'; paint(); return; }
      var dirty = rows.some(function (r) { return r._dirty; });
      busy = dirty ? '表格改過：先重新檢查…' : '寫入中（' + todo + ' 列，逐列經 tts-polyphone 的 learn 寫入與檢查衝突，每列約半秒）…';
      paint();
      var go = dirty ? recheck() : Promise.resolve(true);
      go.then(function (ok) {
        if (!ok) { busy = ''; paint(); return; }
        var nErr = errCount();
        if (nErr) { busy = ''; note = '沒有寫入：有 ' + nErr + ' 列格式不對（「檢查」欄的 ✕）。修正後按「重新檢查」，或取消勾選那幾列，再按「確定寫入」。'; paint(); return; }
        busy = '寫入中 0／' + todo + ' 列（逐列經 tts-polyphone 的 learn 寫入與檢查衝突）…'; paint();
        var pt = setInterval(function () {      // 1.2.7：寫入中的進度（N／M 列），每 0.7 秒問一次
          api('GET', '/api/doc/' + S.id + '/importing').then(function (q) {
            var x = q.ok && q.data && q.data.importing;
            if (!x || !busy) return;
            busy = x.phase === 'layers' ? '寫入完成（' + x.total + ' 列），正在整理結果…' : '寫入中 ' + x.done + '／' + x.total + ' 列（逐列經 tts-polyphone 的 learn 寫入與檢查衝突）…';
            var el = document.getElementById('imp-busy'); if (el) el.textContent = busy;
          });
        }, 700);
        api('POST', '/api/doc/' + S.id + '/import', { dry_run: false, rows: rows, base_rev: S.session.rev }).then(function (r) {
          clearInterval(pt);
          busy = '';
          if (!r.ok && r.status !== 207) {
            note = '沒有寫入：' + why(r) + (r.status === 409 ? '' : (r.status >= 500 ? '（寫入前的詞表已備份；排除原因後再按「確定寫入」，或按「取消」）' : ''));
            if (r.data && r.data.rows) rows = r.data.rows.map(function (x, i) { return Object.assign(x, { skip: rows[i].skip, target: rows[i].target, on_conflict: rows[i].on_conflict }); });
            paint(); return;
          }
          S.session.rev = r.data.rev; S.session.saved_at = r.data.saved_at; paintSave();
          resultView(r.data);
        });
      });
    }
    function resultView(res) {
      var NAME = { custom: '已寫進自訂詞彙表', learned: '已寫進累積詞表', same: '已有相同詞條', kept: '保留既有（沒寫）', error: '失敗', skipped: '沒有勾選' };
      clear(dlg);
      add(dlg, h('h2', { text: '匯入結果' }),
        h('p', { class: 'small', text: '自訂詞彙表 ' + res.counts.custom + '、累積詞表 ' + res.counts.learned + '、相同 ' + res.counts.same + '、保留既有 ' + res.counts.kept + '、失敗 ' + res.counts.error }),
        h('table', { class: 'grid' }, h('thead', {}, h('tr', {}, ['原詞', '上下文', '結果', '說明', '現在採用'].map(function (x) { return h('th', { text: x }); }))),
          h('tbody', {}, res.results.map(function (x) {
            return h('tr', {}, h('td', { 'data-h': '原詞', text: x.src }), h('td', { 'data-h': '上下文', text: x.ctx || '-' }), h('td', { 'data-h': '結果', text: NAME[x.status] || x.status }),
              h('td', { 'data-h': '說明', text: x.detail || '' }), h('td', { 'data-h': '現在採用', class: 'small mono', text: x.layers || '' }));
          }))),
        h('div', { class: 'actions' },
          h('button', { class: 'btn warn', type: 'button', onclick: undo }, '復原這次匯入'),
          h('button', { class: 'btn primary', type: 'button', onclick: function () { close(); load(S.id); } }, '完成')));
    }
    function undo() {
      api('POST', '/api/doc/' + S.id + '/undo', { dry_run: false }).then(function (r) {
        if (!r.ok) { alertBox(why(r)); return; }
        close(); load(S.id); alertBox('已還原成匯入前的詞表。');
      });
    }
    paint();
    document.body.appendChild(ov);
  }

  // ---------------------------------------------------------------- 鍵盤
  document.addEventListener('keydown', function (e) {
    if (!S || document.querySelector('.overlay')) return;
    var t = e.target && e.target.tagName;
    if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'S')) { e.preventDefault(); doSave(true); return; }
    if (t === 'INPUT' || t === 'SELECT' || t === 'TEXTAREA' || e.ctrlKey || e.metaKey || e.altKey) return;
    var it = S.items[cur];
    if (!it) return;
    var k = e.key.toLowerCase();
    if (k === 'j') step(1);
    else if (k === 'k') step(-1);
    else if (k === 'c' || k === 's' || k === 'l') {
      var b = Array.prototype.find.call(document.querySelectorAll('.decide .btn'), function (x) { return x.textContent.indexOf({ c: '確認', s: '略過', l: '之後再看' }[k]) >= 0; });
      if (b) b.click();
    } else if (k === 'p') {
      playFirst(it);
    } else if (/^[1-9]$/.test(k) && it.candidates[+k - 1]) {
      pick[it.id].reading = it.candidates[+k - 1].reading; pick[it.id].repl = null; render();
    } else return;
    e.preventDefault();
  });

  // ---------------------------------------------------------------- 進入點
  var m = location.pathname.match(/^\/d\/([0-9a-f]{12})$/);
  part('live', '和服務的連線', function () { live.start(m ? m[1] : null); });
  part('page', m ? '校正畫面' : '首頁', function () { if (m) load(m[1]); else homePage(); });
})();
