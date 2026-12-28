// 讀音校正 1.2.1 前端。只連本機服務（CSP connect-src 'self'），不載入任何外部資源。
// 所有文字都用 textContent 放進頁面（不拼 innerHTML），稿件裡的 <…> 不會被當成 HTML。
'use strict';
(function () {
  var THEME_KEY = 'ttsproof-theme';
  var ICON = { pending: '●', confirmed: '✓', skipped: '−', later: '↷' };
  var STATE_LABEL = { pending: '待確認', confirmed: '已確認', skipped: '已略過', later: '之後再看' };
  var FILTERS = [['all', '全部'], ['pending', '待確認'], ['later', '之後再看'], ['confirmed', '已確認'], ['skipped', '已略過']];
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
      else if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? '' : v);
    });
    for (var i = 2; i < arguments.length; i++) add(el, arguments[i]);
    return el;
  }
  function add(el, kid) {
    if (kid === null || kid === undefined || kid === false) return;
    if (Array.isArray(kid)) { kid.forEach(function (k) { add(el, k); }); return; }
    el.appendChild(typeof kid === 'string' ? document.createTextNode(kid) : kid);
  }
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); }
  function api(method, url, body) {
    var opt = { method: method, credentials: 'same-origin', headers: { 'X-TPP': '1' } };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    return fetch(url, opt).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (j) { return { status: r.status, ok: r.ok, data: j }; });
    }).catch(function () { return { status: 0, ok: false, data: null }; });
  }
  function why(r, fallback) {
    if (r.status === 0) return '連不上讀音校正（服務可能已結束，請從右鍵重新開啟這份）';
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
  var playing = null;
  function stopAudio() { try { player.pause(); } catch (e) { /* 忽略 */ } playing = null; }
  function play(url, start, end, onEnd) {
    stopAudio();
    player.src = url;
    var tag = {};
    playing = tag;
    player.onloadedmetadata = function () { if (start) { try { player.currentTime = start; } catch (e) { /* 忽略 */ } } };
    player.ontimeupdate = function () { if (end && player.currentTime >= end && playing === tag) { player.pause(); if (onEnd) onEnd(); } };
    player.onended = function () { if (onEnd) onEnd(); };
    var p = player.play();
    if (p && p.catch) p.catch(function () { /* 使用者沒有互動前瀏覽器可能拒絕播放 */ });
  }
  function audioUrl(key) { return '/api/doc/' + S.id + '/audio/' + key; }
  function playBtn(label, key, start, end, title) {
    if (!key) return null;
    return h('button', { class: 'btn tiny', type: 'button', title: title || label, onclick: function () { play(audioUrl(key), start, end); } }, '▶ ' + label);
  }

  // ---------------------------------------------------------------- 首頁
  function homePage() {
    clear(app);
    document.title = '讀音校正';
    var box = h('main', { class: 'home' });
    add(app, box);
    add(box, h('div', { class: 'row' }, h('h1', { text: '讀音校正' }), h('span', { class: 'muted', text: 'tts-polyphone 的附屬工具' }), h('span', { class: 'grow' }), themeBtn()));
    api('GET', '/api/docs').then(function (r) {
      if (!r.ok) { add(box, h('p', { class: 'msg err', text: why(r) })); return; }
      var d = r.data;
      add(box, h('h2', { text: '開著的工作資料夾' }));
      add(box, d.open.length ? h('div', { class: 'cards' }, d.open.map(function (o) {
        return h('div', { class: 'card' }, h('div', { class: 'name', text: o.name }),
          h('div', { class: 'row' }, h('a', { class: 'btn primary', href: '/d/' + o.id, text: '開啟' })));
      })) : h('p', { class: 'empty', text: '沒有。對工作資料夾按右鍵 → 傳送到 → 讀音校正（macOS：拖到「讀音校正.app」上）。' }));
      add(box, h('h2', { text: '最近的工作資料夾' }));
      add(box, d.recent.length ? h('div', { class: 'cards' }, d.recent.map(function (o) {
        var pg = o.progress;
        return h('div', { class: 'card' }, h('div', { class: 'name', text: o.name }),
          h('div', { class: 'muted small', text: '上次儲存 ' + (ymdhm(o.saved_at) || '—') + (pg ? '・已處理 ' + pg.done + '／' + pg.total : '') }),
          h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: function () {
            api('POST', '/api/docs/' + o.id + '/reopen', {}).then(function (x) {
              if (x.ok) location.href = '/d/' + o.id; else alertBox(why(x));
            });
          } }, '接續')));
      })) : h('p', { class: 'empty', text: '還沒有。' }));
      add(box, h('p', { class: 'note', text: '讀音校正 ' + d.version + '（搭配 tts-polyphone ' + d.skill_version + '）。所有分頁都關掉約 ' +
        Math.round(d.idle_seconds / 60) + ' 分鐘後，服務會自動結束。' }));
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

  function load(id) {
    clear(app);
    add(app, h('p', { class: 'home muted', text: '載入中…' }));
    return api('GET', '/api/doc/' + id + '/data').then(function (r) {
      if (!r.ok) { clear(app); add(app, h('main', { class: 'home' }, h('h1', { text: '讀音校正' }), h('p', { class: 'msg err', text: why(r) }),
        h('p', {}, h('a', { href: '/', text: '回首頁' })))); return; }
      S = r.data;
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
    });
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
      } else {
        saveState = 'err'; saveErr = why(r); paintSave();
        if (r.status !== 409 && r.status !== 400) retryTimer = setTimeout(doSave, 5000);
      }
    });
  }
  function paintSave() {
    var el = document.getElementById('save');
    if (el) { el.textContent = saveLabel(); el.className = 'save s-' + saveState; }
  }
  function paintProgress() {
    var el = document.getElementById('prog');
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
      alertBox(why(r)); if (onFail) onFail();
    });
  }

  function render() {
    clear(app);
    document.title = S.name + '｜讀音校正';
    var shell = h('div', { class: 'shell' });
    add(app, shell);
    var stdSel = h('select', { id: 'std', 'aria-label': '讀音標準', onchange: function () {
      var v = stdSel.value; setting({ standard: v }, function () { stdSel.value = S.standard; });
    } }, [['common', 'common（接受常用讀法）'], ['moe-strict', 'moe-strict（只認教育部）']].map(function (o) {
      var op = h('option', { value: o[0], text: o[1] }); if (o[0] === S.standard) op.selected = true; return op;
    }));
    var engSel = h('select', { 'aria-label': '重合成的引擎', onchange: function () { setting({ engine: engSel.value }); } },
      [['edge-tts', 'edge-tts'], ['azure', 'Azure（SSML 注音）']].map(function (o) {
        var op = h('option', { value: o[0], text: o[1] });
        if (o[0] === 'azure' && !S.engines.azure.available) { op.disabled = true; op.textContent = 'Azure（要先設定：按「Azure…」）'; }
        if (o[0] === S.engine.name) op.selected = true; return op;
      }));
    var voiceSel = h('select', { 'aria-label': '聲音', onchange: function () { setting({ voice: voiceSel.value }); } }, S.voices.map(function (v) {
      var op = h('option', { value: v, text: v.replace('zh-TW-', '').replace('Neural', '') }); if (v === S.engine.voice) op.selected = true; return op;
    }));
    add(shell, h('header', { class: 'top' },
      h('a', { class: 'brand', href: '/', title: '回首頁' }, '讀音校正'),
      h('span', { class: 'title', title: S.name, text: S.name }),
      h('span', { class: 'grow' }),
      h('label', {}, '讀音標準', stdSel),
      h('label', {}, '引擎', engSel),
      h('label', {}, '聲音', voiceSel),
      h('span', { id: 'prog', class: 'prog' }),
      h('span', { id: 'save', class: 'save', role: 'status' }),
      h('button', { class: 'btn tiny', type: 'button', title: '立刻儲存（Ctrl+S）', onclick: function () { doSave(true); } }, '儲存'),
      h('button', { class: 'btn tiny', type: 'button', id: 'btn-azure', title: 'Azure 的金鑰與區域：設定、更換、刪除、檢查連線', onclick: function () { openAzure(function () { load(S.id); }); } }, 'Azure…'),
      h('button', { class: 'btn tiny primary', type: 'button', onclick: openImport }, '匯入詞表…'),
      S.media && S.media.imports.length ? h('button', { class: 'btn tiny', type: 'button', id: 'btn-output', title: '影片：A 修正稿、C 整支重配音（先預覽再執行）', onclick: function () { openOutput(); } }, '輸出…') : null,
      themeBtn()));
    var body = h('div', { class: 'body' });
    add(shell, body);
    add(body, renderList());
    add(body, renderMain());
    paintSave(); paintProgress();
  }

  function renderList() {
    var box = h('nav', { class: 'list', 'aria-label': '要確認的地方' });
    add(box, h('div', { class: 'filters', role: 'group', 'aria-label': '篩選' }, FILTERS.map(function (f) {
      var n = f[0] === 'all' ? S.items.length : S.items.filter(function (it) { return stateOf(it) === f[0]; }).length;
      return h('button', { class: 'btn tiny' + (filter === f[0] ? ' on' : ''), type: 'button', 'aria-pressed': filter === f[0] ? 'true' : 'false',
        onclick: function () { filter = f[0]; render(); } }, f[1] + ' ' + n);
    })));
    if (S.problems.length) add(box, S.problems.map(function (p) { return h('p', { class: 'msg warn small', text: p }); }));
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
    var main = h('main', { class: 'main', id: 'main' });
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
        segLabel(it) + '」用耳朵判斷。參考音若是另外合成的，和原片不是同一個聲音，只供對照讀音。') : null,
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
        it.audio.sentence ? playBtn('這句目前的合成', it.audio.sentence, 0, 0, '驗證時合成的這一句（P）') : null,
        it.audio.segment ? playBtn(segLabel(it), it.audio.segment.key, it.audio.segment.start, it.audio.segment.end,
          it.media ? '匯入的聲音、匯入時校正過的句子時間（前後各補 0.4 秒）' : '從整份音檔播這一句（依字幕估計時間）') : null,
        it.audio.c_segment ? playBtn('重配音的這一段', it.audio.c_segment, 0, 0, 'C 整支重配音實際送出、自驗用的這一段') : null,
        !it.audio.sentence && !it.audio.segment ? h('span', { class: 'muted small', text: it.media ? '找不到這句的聲音（匯入目錄沒有 .audio.wav，請重新匯入）。' : '找不到這句的音檔（工作資料夾裡沒有同名的 mp3／wav 與字幕）。' }) : null)));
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
          ref ? playBtn('參考音（' + ref.char + '）', ref.key, 0, 0, '把這個字換成「' + ref.char + '」的合成（verify 的參考音）') :
            genKey ? playBtn(l3 ? '參考音（不是同一個聲音）' : '參考音', genKey, 0, 0, l3 ? '另外合成的參考音，和原片不是同一個聲音，只供對照讀音' : null) :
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
        last ? playBtn('重合成的結果（' + last.reading + (last.repl ? '，換「' + last.repl + '」' : '') + '）', last.key, 0, 0, '送出的：' + last.text) : null,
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
      h('p', { class: 'muted small', text: '確認的讀音只記在這份的進度裡；要變成詞表請按上方「匯入詞表…」。字幕與原文稿不會被修改。' }),
      h('div', { class: 'navs' },
        h('button', { class: 'btn', type: 'button', onclick: function () { step(-1); } }, '← 上一處', h('span', { class: 'kbd', text: 'K' })),
        h('span', { class: 'muted small', text: '第 ' + (cur + 1) + '／' + S.items.length + ' 處・數字鍵選讀音・P 播放這句' }),
        h('button', { class: 'btn', type: 'button', onclick: function () { step(1); } }, '下一處 →', h('span', { class: 'kbd', text: 'J' })))));
    return main;
  }

  function step(n) {
    var vis = visible();
    if (!vis.length) return;
    var k = vis.indexOf(cur);
    k = k < 0 ? 0 : Math.min(Math.max(k + n, 0), vis.length - 1);
    cur = vis[k]; render();
  }

  function synth(it, reading, repl, purpose) {
    var id = purpose === 'ref' ? it.id + '|ref|' + reading : it.id;
    synthMsg[it.id] = { text: purpose === 'ref' ? '產生參考音中…（送出這一句到 ' + S.engine.name + '）' : '重合成中…（送出這一句到 ' + S.engine.name + '）' };
    render();
    api('POST', '/api/doc/' + S.id + '/synth', { item: it.id, reading: reading, repl: repl || '', purpose: purpose }).then(function (r) {
      if (!r.ok) { synthMsg[it.id] = { err: true, text: why(r), ssml: r.data && r.data.ssml }; render(); return; }
      if (r.data.dry_run) { synthMsg[it.id] = { text: '測試模式：只產生 SSML、沒有連網。', ssml: r.data.ssml }; render(); return; }
      if (purpose === 'ref') {
        synthMsg[id] = { key: r.data.key };
        synthMsg[it.id] = { text: '參考音好了：' + r.data.text };
      } else {
        S.session.synth[it.id] = { key: r.data.key, engine: r.data.engine, voice: r.data.voice, reading: r.data.reading, repl: r.data.repl, text: r.data.text, at: r.data.at };
        S.session.rev = r.data.rev;
        synthMsg[it.id] = { text: '送出的是：「' + r.data.text + '」' };
      }
      render();
      play(audioUrl(r.data.key));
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
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '背景工作' });
    var dlg = h('div', { class: 'dialog narrow', id: 'job-dialog' });
    add(ov, dlg);
    var timer = null;
    function close() { clearTimeout(timer); ov.remove(); load(S.id); }
    function paint(j) {
      clear(dlg);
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
        if (res && res.new_files) {
          add(dlg, h('p', { class: 'msg ' + (j.exit === 0 ? 'ok' : j.exit === 1 ? 'warn' : 'err'), text: 'exit ' + j.exit + '：' + res.meaning }));
          if (res.summary) add(dlg, h('p', { class: 'small', text: res.summary }));
          add(dlg, res.new_files.length ? h('div', {}, h('p', { class: 'small muted', text: '新增到 fixed/ 的檔：' }),
            h('ul', { class: 'files' }, res.new_files.map(function (f) { return h('li', { class: 'mono small', text: f.name + '（' + Math.round(f.size / 1024) + ' KB）' }); })))
            : h('p', { class: 'small muted', text: 'fixed/ 沒有新增檔案。' }));
          if (res.azure) add(dlg, h('p', { class: 'small', id: 'job-az-sum', text: 'Azure：' + res.azure }));
          if (res.mode === 'c' && res.new_files.length) add(dlg, h('p', { class: 'small', text: '重配音的自驗結果（唸錯、無法確定）已回到左邊的確認清單（標「重配音自驗」）。確認讀音並匯入詞表後再輸出一次 C，只會重產有變的段。' }));
        } else if (j.state === 'done') {
          add(dlg, h('p', { class: 'msg ok', text: '完成。要確認的地方已列在左邊。' }));
        } else {
          add(dlg, h('p', { class: 'msg err', text: '沒有完成：看上面的執行紀錄（最後一個失敗的步驟）。修正後可以再按一次。' }));
        }
      }
      var resume = j.state !== 'running' && j.result && j.result.resume;
      add(dlg, h('div', { class: 'actions' },
        j.can_cancel ? h('button', { class: 'btn', type: 'button', id: 'btn-job-cancel', onclick: function () {
          api('POST', '/api/doc/' + S.id + '/cancel', {}).then(function () { clearTimeout(timer); poll(); });
        } }, '取消') : null,
        resume ? h('button', { class: 'btn primary', type: 'button', id: 'btn-job-resume', title: '已完成的段在快取裡，不會重送', onclick: function () {
          clearTimeout(timer); ov.remove(); load(S.id).then(function () { openOutput(resume); });
        } }, '接著做…') : null,
        h('button', { class: j.state === 'running' || resume ? 'btn' : 'btn primary', type: 'button', id: 'btn-job-close', onclick: close },
          j.state === 'running' ? '在背景繼續（關閉這個視窗）' : '關閉')));
    }
    function poll() {
      api('GET', '/api/doc/' + S.id + '/job').then(function (r) {
        var j = r.ok ? r.data.job : null;
        S.job = j;
        if (!document.body.contains(ov)) return;
        paint(j);
        if (j && j.state === 'running') timer = setTimeout(poll, 1000);
        else if (onDone) onDone(j);
      });
    }
    paint(S.job);
    document.body.appendChild(ov);
    poll();
  }

  function openOutput(preset) {
    var imps = S.media.imports;
    var o = preset ? Object.assign({}, preset) : { stem: (imps.find(function (m) { return m.checked; }) || imps[0]).stem, mode: 'a', engine: 'edge-tts', voice: '', no_extend: false, narration_only: false };
    var pv = null, pvErr = '', az = null;
    function loadAz() {
      return api('GET', '/api/azure?auto=1').then(function (r) { az = r.ok ? r.data : { supported: false, why: why(r) }; paint(); });
    }
    var ov = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': '輸出' });
    var dlg = h('div', { class: 'dialog', id: 'output-dialog' });
    add(ov, dlg);
    function close() { ov.remove(); }
    function reset() { pv = null; pvErr = ''; paint(); }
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
        h('label', { class: 'chk' + (o.mode !== 'c' ? ' dis' : '') }, h('input', { type: 'checkbox', id: 'out-noext', disabled: o.mode !== 'c', checked: o.no_extend, onchange: function (e) { o.no_extend = e.target.checked; reset(); } }),
          h('span', { text: '不准延長畫面（放不下的段列出來、不產出）' })),
        h('label', { class: 'chk' + (o.mode !== 'c' ? ' dis' : '') }, h('input', { type: 'checkbox', id: 'out-narr', disabled: o.mode !== 'c', checked: o.narration_only, onchange: function (e) { o.narration_only = e.target.checked; reset(); } }),
          h('span', { text: '只輸出新旁白音軌（不組回影片；原片有背景音樂時建議）' })),
        o.mode !== 'c' ? h('p', { class: 'muted small', text: '聲音、不准延長畫面、只輸出新旁白只對 C 有用。' }) : null));
      if (m && m.background && o.mode === 'c') add(dlg, h('p', { class: 'msg warn', text: '這支偵測到背景聲：C 會換掉整條音軌，原片的音樂與音效也會不見；建議勾「只輸出新旁白音軌」自己混音。' }));
      if (m && m.plan && m.plan.stale) add(dlg, h('p', { class: 'msg warn', id: 'plan-stale', text: m.plan.why + '：這次輸出會重算修正計畫；C 只會重產有變的段（其他段用上次的合成）。' }));
      if (m && m.fixed.length) add(dlg, h('p', { class: 'small muted', text: 'fixed/ 已有：' + m.fixed.map(function (f) { return f.name; }).join('、') + '（同名的不會被覆蓋，這次會改用 -2、-3…）' }));
      if (pvErr) add(dlg, h('p', { class: 'msg err', text: pvErr }));
      if (pv) {
        add(dlg, h('h3', { text: '預覽（media fix --dry-run：不合成、不連網）' }));
        if (!pv.ok) add(dlg, h('p', { class: 'msg err', text: 'exit ' + pv.exit + '：預覽沒有產生' }), h('pre', { class: 'log', text: pv.stdout }));
        else add(dlg, h('pre', { class: 'preview', id: 'preview', text: pv.preview || pv.stdout }));
        if (pv.azure) {
          var e = pv.azure.estimate || {};
          add(dlg, h('dl', { class: 'facts', id: 'pv-azure' },
            h('dt', { text: '要送的' }), h('dd', { text: pv.azure.requests + ' 次請求：段 ' + pv.azure.segments + ' 段（快取 ' + pv.azure.cached_segments + '）、自驗參考音 ' + pv.azure.verify_refs + ' 句（快取 ' + pv.azure.verify_refs_cached + '）' }),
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
      }
      add(dlg, h('div', { class: 'actions' },
        h('button', { class: 'btn', type: 'button', onclick: close }, '取消'),
        h('button', { class: 'btn', type: 'button', id: 'btn-preview', disabled: (o.mode === 'a' && aNo.length > 0) || (o.mode === 'c' && cNo.length > 0),
          title: (o.mode === 'a' && aNo.length) || (o.mode === 'c' && cNo.length) ? '缺少需要的程式（見上方原因）' : '', onclick: preview }, pv ? '重新預覽' : '預覽'),
        h('button', { class: 'btn primary', type: 'button', id: 'btn-run', disabled: !(pv && pv.can_run), title: !pv ? '先按「預覽」' : (pv.can_run ? '' : pv.why), onclick: run }, '確定執行')));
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
    var dlg = h('div', { class: 'dialog' });
    add(ov, dlg);
    function close() { ov.remove(); }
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
      var hasErr = rows.some(function (r) { return r.error && !r.skip; });
      add(dlg, h('div', { class: 'actions' },
        h('button', { class: 'btn', type: 'button', onclick: close }, '取消（不寫入）'),
        h('button', { class: 'btn', type: 'button', onclick: function () { recheck(); } }, '重新檢查'),
        h('button', { class: 'btn primary', type: 'button', disabled: hasErr, title: hasErr ? '有格式不對的列：修正或取消勾選後重新檢查' : '', onclick: commit }, '確定寫入')));
    }
    function recheck() {
      return api('POST', '/api/doc/' + S.id + '/import', { dry_run: true, rows: rows }).then(function (r) {
        if (!r.ok) { alertBox(why(r)); return false; }
        rows = r.data.rows.map(function (x, i) { return Object.assign(x, { skip: rows[i].skip, target: rows[i].target, on_conflict: rows[i].on_conflict }); });
        paint(); return true;
      });
    }
    function commit() {
      var go = rows.some(function (r) { return r._dirty; }) ? recheck() : Promise.resolve(true);
      go.then(function (ok) {
        if (!ok || rows.some(function (r) { return r.error && !r.skip; })) return;
        api('POST', '/api/doc/' + S.id + '/import', { dry_run: false, rows: rows, base_rev: S.session.rev }).then(function (r) {
          if (!r.ok && r.status !== 207) { alertBox(why(r)); return; }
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
      if (it.audio.sentence) play(audioUrl(it.audio.sentence));
      else if (it.audio.segment) play(audioUrl(it.audio.segment.key), it.audio.segment.start, it.audio.segment.end);
    } else if (/^[1-9]$/.test(k) && it.candidates[+k - 1]) {
      pick[it.id].reading = it.candidates[+k - 1].reading; pick[it.id].repl = null; render();
    } else return;
    e.preventDefault();
  });

  // ---------------------------------------------------------------- 進入點
  var m = location.pathname.match(/^\/d\/([0-9a-f]{12})$/);
  if (m) load(m[1]); else homePage();
})();
