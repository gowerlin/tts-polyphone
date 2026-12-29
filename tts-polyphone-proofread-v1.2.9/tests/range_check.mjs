// 讀音校正 1.2.3：播放範圍的瀏覽器實測（Playwright＋本機 Chrome，獨立的暫存設定）。
//   NODE_PATH="$(npm root -g)" node range_check.mjs --skill <tts-polyphone 版本目錄> --fixture <make_range_fixture.py 的輸出> --tmp <暫存>
//       [--app <讀音校正的 payload/app；預設本版>] [--chrome <chrome.exe>] [--rounds all|wide-dark]
// 在瀏覽器裡記錄每次播放開始（playing）與停下（pause／ended）時 <audio> 的 currentTime，以及畫面寫的播放文字：
// - 「這句目前的合成」與「影片／音檔／稿件音檔的這一句（這一條字幕）」播的是同一段文字（畫面上的播放範圍、正在播的文字）；
// - 原片（影片、音檔、稿件音檔）的段落：起點不晚於文字開始、前導 ≤ 0.1 秒；停在文字結束後 0 ～ 0.15 秒；
// - 從整段合成切出的一句（合成、參考音）：同上（文字的起訖用能量偵測）；整個檔就是這一句時播到檔尾。
// 情境：一條字幕一句（L1 單句合成／整段合成）、一條字幕兩句（有 L1 句子時間）、一條字幕兩句（L3：播整條字幕）、音檔（L3）、
// 稿件＋音檔（一條字幕一句；兩句併一條 → 合成整條字幕）、P 鍵、參考音、單句重合成。寬窄 × 深淺各一輪。
// 「合成這條字幕再聽」「重合成這一句」會連 edge-tts（同一次執行、同一段文字只合成一次）。
import { execFileSync } from 'node:child_process'
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d }
const APP = arg('--app', path.join(HERE, '..', 'payload', 'app'))
const { chromium } = createRequire(path.join(process.env.NODE_PATH || HERE, 'noop.js'))('playwright')
const SKILL = arg('--skill'); const FIX = arg('--fixture'); const TMP = arg('--tmp')
const CHROME = arg('--chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe')
const ROUNDS = arg('--rounds', 'all')
const PY = process.env.PYTHON || 'python'
const FFMPEG = process.env.FFMPEG || 'ffmpeg'
const results = []; const table = []
function rec (name, ok, detail = '') { results.push({ name, ok: !!ok, detail }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '：' + detail : '')) }

fs.rmSync(TMP, { recursive: true, force: true })
const work = path.join(TMP, 'work'); const home = path.join(TMP, 'home'); const shared = path.join(TMP, 'shared'); const aud = path.join(TMP, 'audio')
for (const d of [work, home, shared, aud]) fs.mkdirSync(d, { recursive: true })
fs.cpSync(path.join(FIX, 'video'), path.join(work, 'video'), { recursive: true })
fs.cpSync(path.join(FIX, 'script'), path.join(work, 'script'), { recursive: true })
const truth = JSON.parse(fs.readFileSync(path.join(FIX, 'truth.json'), 'utf8'))
const env = { ...process.env, TTS_POLYPHONE_HOME: shared, TTS_POLYPHONE_SKILL: SKILL, TTS_POLYPHONE_PROOFREAD_HOME: home, PYTHONDONTWRITEBYTECODE: '1' }
delete env.AZURE_SPEECH_KEY
function openUrl (target) {
  const uf = path.join(TMP, `url-${Date.now()}.txt`)
  execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', home, '--no-browser', '--url-file', uf, '--idle', '900', target], { env })
  const u = fs.readFileSync(uf, 'utf8').split('\n').filter(Boolean); fs.rmSync(uf)
  return u[0]
}

// ---- 能量偵測（10 ms 一框；門檻同 skill 的 media import：max(雜訊底＋8, 語音位準－35) dB）
const pcmCache = new Map()
function speechRuns (file) {
  if (pcmCache.has(file)) return pcmCache.get(file)
  const raw = execFileSync(FFMPEG, ['-nostdin', '-v', 'error', '-i', file, '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], { maxBuffer: 1 << 29 })
  const pcm = new Int16Array(raw.buffer, raw.byteOffset, Math.floor(raw.length / 2))
  const db = []
  for (let i = 0; i + 160 <= pcm.length; i += 160) { let e = 0; for (let j = i; j < i + 160; j++) e += (pcm[j] / 32768) ** 2; db.push(10 * Math.log10(e / 160 + 1e-10)) }
  const srt = [...db].sort((a, b) => a - b); const pct = (q) => srt[Math.min(srt.length - 1, Math.floor(q * srt.length))]
  const thr = Math.max(pct(0.1) + 8, pct(0.9) - 35)
  const runs = []; let s = -1
  db.forEach((v, k) => { if (v >= thr) { if (s < 0) s = k } else if (s >= 0) { runs.push([s / 100, k / 100]); s = -1 } })
  if (s >= 0) runs.push([s / 100, db.length / 100])
  const merged = []
  for (const r of runs) { if (merged.length && r[0] - merged[merged.length - 1][1] < 0.2) merged[merged.length - 1][1] = r[1]; else merged.push([...r]) }
  const out = { runs: merged.filter((r) => r[1] - r[0] >= 0.03), dur: db.length / 100 }
  pcmCache.set(file, out); return out
}
// 播的區間 [a, b] 裡的文字起訖：和區間重疊夠多的語音段（≥ 0.2 秒或該段的一半）
function textSpan (file, a, b) {
  const { runs, dur } = speechRuns(file)
  const bb = b > 0 ? b : dur
  const hit = runs.filter((r) => { const ov = Math.min(r[1], bb) - Math.max(r[0], a); return ov >= Math.min(0.2, 0.5 * (r[1] - r[0])) })
  return hit.length ? { onset: hit[0][0], offset: hit[hit.length - 1][1] } : null
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ['--autoplay-policy=no-user-gesture-required'] })
const jsErr = []; const external = []
async function newPage (vp, theme) {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1 })
  await ctx.addInitScript((t) => {
    try { localStorage.setItem('ttsproof-theme', t) } catch (e) {}
    window.__ev = []
    document.addEventListener('DOMContentLoaded', () => {
      const p = document.getElementById('player')
      if (!p) return
      for (const ev of ['playing', 'pause', 'ended', 'seeked']) p.addEventListener(ev, () => { window.__ev.push({ ev, t: p.currentTime, src: p.currentSrc, at: performance.now() }) })
    })
  }, theme)
  const page = await ctx.newPage()
  page.on('pageerror', (e) => { jsErr.push(String(e)); console.log('PAGEERROR ' + e) })
  page.on('request', (r) => { const u = r.url(); if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+\//.test(u) && !u.startsWith('data:')) external.push(u) })
  return { ctx, page }
}

// 按下一個播放入口 → {start, stop, src, shown（播放列的文字）}
async function measure (page, clickFn, expectLen) {
  await page.evaluate(() => { const p = document.getElementById('player'); try { p.pause() } catch (e) {} window.__ev = [] })
  await page.waitForTimeout(150)
  await page.evaluate(() => { window.__ev = [] })
  await clickFn()
  await page.waitForFunction(() => window.__ev.some((e) => e.ev === 'playing'), null, { timeout: 15000 })
  const first = await page.evaluate(() => window.__ev.find((e) => e.ev === 'playing'))
  await page.waitForTimeout(300)
  const shown = await page.evaluate(() => { const b = document.getElementById('now-playing'); return b && !b.hidden ? b.innerText : '' })
  // 長的範圍：開始時間記下來之後跳到預期結尾前 1.2 秒，量停下的位置（停的判斷仍是頁面自己的）
  if (expectLen && expectLen > 4) await page.evaluate((t) => { const p = document.getElementById('player'); p.currentTime = t }, first.t + expectLen - 1.2)
  await page.waitForFunction(() => window.__ev.some((e) => e.ev === 'pause' || e.ev === 'ended'), null, { timeout: 30000 }).catch(() => {})
  await page.waitForTimeout(250)      // 播到檔尾時瀏覽器先發 pause 再發 ended
  const evs = await page.evaluate(() => window.__ev)
  const end = evs.find((e) => e.ev === 'pause' || e.ev === 'ended')
  const pos = await page.evaluate(() => document.getElementById('player').currentTime)
  return { start: first.t, stop: end ? end.t : pos, how: evs.some((e) => e.ev === 'ended') ? 'ended' : end ? end.ev : 'none', src: first.src, shown }
}
async function fetchAudio (page, src) {
  const r = await page.request.get(src, { headers: { 'X-TPP': '1' } })
  const f = path.join(aud, src.split('/').pop() + '.bin')
  if (!fs.existsSync(f)) fs.writeFileSync(f, await r.body())
  return f
}
async function items (page) {
  return page.evaluate(async () => {
    const id = location.pathname.split('/').pop()
    const r = await fetch('/api/doc/' + id + '/data', { credentials: 'same-origin', headers: { 'X-TPP': '1' } })
    return (await r.json()).items.map((x) => ({ id: x.id, char: x.char, sentence: x.sentence, audio: x.audio }))
  })
}
async function select (page, list, iid) {
  const i = list.findIndex((x) => x.id === iid)
  if (i < 0) throw new Error('沒有這一處：' + iid)
  await page.locator('.list .it').nth(i).click()
  await page.waitForFunction((c) => { const e = document.querySelector('.main h1'); return e && e.textContent.indexOf(c) >= 0 }, list[i].char)
  await page.waitForTimeout(150)
  return list[i]
}
const SYN = /這(句|條字幕)目前的合成/; const SEG = /(影片|音檔|稿件音檔)的這一(句|條字幕)/
const btn = (page, re) => page.locator('.main .panel').first().locator('button').filter({ hasText: re }).first()
const norm = (s) => (s || '').replace(/[\s「」…]/g, '')
const inner = (s) => { const m = /「([^」]*)」/.exec(s || ''); return m ? norm(m[1]) : '' }

const T = truth.sentences
const vtext = (k) => T[k].text
// 每個影片情境：這一處、預期播的文字（句子編號）、要量的入口
const CASES = [
  { tag: '一條字幕一句・L1 單句合成', folder: 'video', id: 'fx-one@12', sents: [0], syn: true },
  { tag: '一條字幕一句・L1 整段合成（切出這一句）', folder: 'video', id: 'fx-one@29', sents: [1], syn: true },
  { tag: '一條字幕兩句・L1 的句子時間（整段合成切出這一句）', folder: 'video', id: 'fx-multi@29', sents: [1], syn: true },
  { tag: '一條字幕兩句・這處 L3、同句有 L1 時間', folder: 'video', id: 'fx-multi@65', sents: [4], syn: false },
  { tag: '一條字幕兩句・L3（播整條字幕）', folder: 'video', id: 'fx-multi3@29', sents: [0, 1], syn: false },
  { tag: '音檔・一條字幕兩句・L3（播整條字幕）', folder: 'video', id: 'fx-aud@39', sents: [2, 3], syn: false, audio: true }
]
const VIEWS = [['wide', { width: 1440, height: 900 }], ['narrow', { width: 390, height: 844 }]]
const tol = { lead: 0.1, late: 0.0105, under: 0.02, over: 0.15 }
function judge (m, on, off) {
  const lead = on - m.start; const over = m.stop - off
  return { ok: lead >= -tol.late && lead <= tol.lead && over >= -tol.under && over <= tol.over, lead, over }
}
const fmt = (x) => (x === null || x === undefined || Number.isNaN(x)) ? '-' : x.toFixed(3)
for (const [vn, vp] of VIEWS) {
  for (const theme of ['dark', 'light']) {
    if (ROUNDS !== 'all' && ROUNDS !== `${vn}-${theme}`) continue
    const tag = `${vn}・${theme}`
    // ---- 影片／音檔
    {
      const { ctx, page } = await newPage(vp, theme)
      await page.goto(openUrl(path.join(work, 'video'))); await page.waitForSelector('.list .it')
      const list = await items(page)
      for (const c of CASES) {
        const it = await select(page, list, c.id)
        const on = T[c.sents[0]].onset; const off = T[c.sents[c.sents.length - 1]].offset
        const want = c.sents.map(vtext).join('')
        const rangeShown = await page.evaluate(() => { const e = document.querySelector('#play-range .txt'); return e ? e.textContent : '' })
        const mark = await page.evaluate(() => { const e = document.querySelector('#play-range mark'); return e ? e.textContent : '' })
        const segB = btn(page, SEG)
        const segLabel = (await segB.count()) ? await segB.textContent() : ''
        const ms = (await segB.count()) ? await measure(page, () => segB.click(), off - on) : null
        const js = ms ? judge(ms, on, off) : { ok: false }
        const wantLabel = c.sents.length > 1 ? /的這一條字幕/ : /的這一句/
        rec(`${c.tag}（${tag}）：${segLabel.replace('▶ ', '')} 停在文字結束後 0～0.15 秒、起點不晚於文字開始（前導 ≤ 0.1 秒）`, js.ok && ms.how === 'pause',
          ms ? `播 ${fmt(ms.start)}→${fmt(ms.stop)}（${ms.how}）、文字 ${fmt(on)}→${fmt(off)}、前導 ${fmt(js.lead)}、超出 ${fmt(js.over)}` : '沒有按鈕')
        table.push({ round: tag, case: c.tag, entry: segLabel.replace('▶ ', ''), start: ms && ms.start, stop: ms && ms.stop, on, off, text: want })
        rec(`${c.tag}（${tag}）：畫面寫出播的文字（播放範圍＝${c.sents.length > 1 ? '整條字幕' : '這一句'}、破音字標出來）、按鈕名稱`,
          norm(rangeShown).length > 0 && norm(want).indexOf(norm(rangeShown).replace(/^\.\.\./, '')) >= 0 && mark === it.char && wantLabel.test(segLabel) &&
          ms && norm(ms.shown).indexOf(norm(rangeShown)) >= 0,
          `範圍「${rangeShown.slice(0, 30)}」、標出「${mark}」、按鈕「${segLabel}」、播放列「${(ms && ms.shown || '').slice(0, 40)}」`)
        if (c.syn) {
          const synB = btn(page, SYN)
          const my = (await synB.count()) ? await measure(page, () => synB.click(), 0) : null
          let jy = { ok: false }; let sp = null
          if (my) {
            const f = await fetchAudio(page, my.src)
            const span = it.audio.sentence_span
            sp = textSpan(f, my.start, span ? my.stop : 0)
            const whole = !span
            sp = textSpan(f, my.start, my.stop)
            jy = sp ? judge(my, sp.onset, sp.offset) : { ok: false }
            const allRuns = speechRuns(f).runs
            // 切出來的一句：播的範圍裡沒有別句的語音（別句的段落跟播放區間重疊 ≤ 0.15 秒）
            const leak = !sp ? [99] : allRuns.filter((r) => !(r[0] >= sp.onset - 0.01 && r[1] <= sp.offset + 0.01)).map((r) => Math.max(0, Math.min(r[1], my.stop) - Math.max(r[0], my.start)))
            jy.leak = Math.max(0, ...leak)
            jy.ok = jy.ok && jy.leak <= tol.over && (whole || !!span)
          }
          rec(`${c.tag}（${tag}）：這句目前的合成＝同一段文字（${it.audio.sentence_span ? '從整段合成切出這一句' : '整個檔就是這一句'}）、起訖在範圍內`, jy.ok,
            my ? `播 ${fmt(my.start)}→${fmt(my.stop)}（${my.how}）、合成裡的文字 ${fmt(sp && sp.onset)}→${fmt(sp && sp.offset)}、前導 ${fmt(jy.lead)}、超出 ${fmt(jy.over)}、別句 ${fmt(jy.leak)}` : '沒有按鈕')
          table.push({ round: tag, case: c.tag, entry: '這句目前的合成', start: my && my.start, stop: my && my.stop, on: sp && sp.onset, off: sp && sp.offset, text: want, synth: true })
          rec(`${c.tag}（${tag}）：兩個按鈕的播放文字相同`, my && ms && norm(my.shown) && norm(my.shown).replace(/^▶正在播：[^「]*/, '').replace(/[0-9.–秒■停止]+$/g, '') ===
            norm(ms.shown).replace(/^▶正在播：[^「]*/, '').replace(/[0-9.–秒■停止]+$/g, ''), `合成「${(my && my.shown || '').slice(0, 50)}」／原片「${(ms && ms.shown || '').slice(0, 50)}」`)
        }
      }
      // P 鍵：播第一個按鈕（這句目前的合成）
      {
        const it = await select(page, list, 'fx-multi@100')
        await page.locator('.main h1').click()
        const mp = await measure(page, () => page.keyboard.press('p'), 0)
        const f = await fetchAudio(page, mp.src)
        const sp = textSpan(f, mp.start, mp.stop)
        const jp = sp ? judge(mp, sp.onset, sp.offset) : { ok: false }
        rec(`P 鍵（${tag}）：播「這句目前的合成」的同一段（整段合成切出這一句）`, jp.ok && mp.src.indexOf(it.audio.sentence) >= 0 && /這句目前的合成/.test(mp.shown),
          `播 ${fmt(mp.start)}→${fmt(mp.stop)}、文字 ${fmt(sp && sp.onset)}→${fmt(sp && sp.offset)}、播放列「${mp.shown.slice(0, 40)}」`)
        table.push({ round: tag, case: '一條字幕兩句・L1（P 鍵）', entry: 'P', start: mp.start, stop: mp.stop, on: sp && sp.onset, off: sp && sp.offset, synth: true })
      }
      // 參考音（同一個整段合成、只換這個字）：切同一句
      {
        const it = await select(page, list, 'fx-multi@29')
        const rb = page.locator('.cands button').filter({ hasText: /參考音（/ }).first()
        if (await rb.count()) {
          const mr = await measure(page, () => rb.click(), 0)
          const f = await fetchAudio(page, mr.src)
          const sp = textSpan(f, mr.start, mr.stop)
          const jr = sp ? judge(mr, sp.onset, sp.offset) : { ok: false }
          rec(`參考音（${tag}）：整段合成的參考音只播這一句`, jr.ok && /如果連線失敗/.test(mr.shown), `播 ${fmt(mr.start)}→${fmt(mr.stop)}、文字 ${fmt(sp && sp.onset)}→${fmt(sp && sp.offset)}、播放列「${mr.shown.slice(0, 40)}」`)
          table.push({ round: tag, case: '一條字幕兩句・L1（參考音）', entry: await rb.textContent(), start: mr.start, stop: mr.stop, on: sp && sp.onset, off: sp && sp.offset, synth: true })
        } else rec(`參考音（${tag}）`, false, '沒有參考音按鈕：' + JSON.stringify(Object.keys(it.audio.refs || {})))
      }
      // 版面：播放範圍那一行、播放列不貼著其他元素、沒有橫向捲動
      {
        await select(page, list, 'fx-multi@29')
        const synB = btn(page, SYN); await synB.click(); await page.waitForTimeout(400)
        const g = await page.evaluate(async () => {
          const bad = []
          const r = (e) => e.getBoundingClientRect()
          // 播放範圍那一行、播放列：各自的子元素不重疊（播放列浮在明細下緣，可以蓋住捲到下緣的內容）
          for (const sel of ['#play-range > *', '#now-playing > *']) {
            const boxes = Array.from(document.querySelectorAll(sel))
            for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
              const a = r(boxes[i]); const b = r(boxes[j])
              if (a.width && b.width && a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5) bad.push(sel + ' ' + i + '/' + j)
            }
          }
          const pr = document.querySelector('#play-range'); const row = pr && pr.previousElementSibling
          const gap = pr && row ? pr.getBoundingClientRect().top - row.getBoundingClientRect().bottom : -1
          const bar = document.getElementById('now-playing'); const main = document.getElementById('main') || document.querySelector('main.main') || bar.parentElement
          const mr = r(main); const br = r(bar)
          const inside = br.top >= mr.top - 0.5 && br.bottom <= mr.bottom + 0.5
          main.scrollTop = main.scrollHeight; await new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)))
          const secs = main.querySelectorAll(':scope > section'); const last = secs[secs.length - 1]
          const covered = last ? r(last).bottom - r(bar).top : 0
          return { bad, gap, inside, covered: Math.round(covered), overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth, bar: !bar.hidden }
        })
        rec(`版面（${tag}）：播放範圍與播放列的內容不重疊、和按鈕列有間距、播放列在明細裡、捲到最底不蓋住最後一區、沒有橫向捲動`,
          !g.bad.length && g.gap >= 6 && g.overflow <= 0 && g.bar && g.inside && g.covered <= -6, JSON.stringify(g))
        await page.screenshot({ path: path.join(TMP, `range-video-${vn}-${theme}.png`) })
        await page.evaluate(() => { const p = document.getElementById('player'); p.pause() })
      }
      await ctx.close()
    }
    // ---- 稿件＋音檔＋字幕
    {
      const { ctx, page } = await newPage(vp, theme)
      await page.goto(openUrl(path.join(work, 'script'))); await page.waitForSelector('.list .it')
      const list = await items(page)
      const sc = truth.script
      const cases = [
        { tag: '稿件音檔・一條字幕一句', id: 'p05@587', cue: sc.p05[8] },
        { tag: '稿件音檔・兩句併一條字幕（合成整條字幕）', id: 'p05m@627', cue: sc.p05m[4], alt: 'p05m@219', altCue: sc.p05m[1] }
      ]
      for (const c of cases) {
        for (const [iid, cue] of [[c.id, c.cue]].concat(c.alt ? [[c.alt, c.altCue]] : [])) {
          const it = await select(page, list, iid)
          const segB = btn(page, SEG)
          const segLabel = (await segB.count()) ? await segB.textContent() : ''
          const ms = (await segB.count()) ? await measure(page, () => segB.click(), cue[1] - cue[0]) : null
          let js = { ok: false }; let sp = null
          if (ms) {
            const f = await fetchAudio(page, ms.src)
            sp = textSpan(f, cue[0], cue[1])
            js = sp ? judge(ms, sp.onset, sp.offset) : { ok: false }
          }
          const whole = iid === c.alt
          rec(`${whole ? '稿件音檔・兩句併一條字幕' : c.tag}（${tag}）：${segLabel.replace('▶ ', '')} 停在文字結束後 0～0.15 秒、起點不晚於文字開始`, js.ok && ms.how === 'pause',
            ms ? `播 ${fmt(ms.start)}→${fmt(ms.stop)}、音檔裡的文字 ${fmt(sp && sp.onset)}→${fmt(sp && sp.offset)}（字幕 ${fmt(cue[0])}→${fmt(cue[1])}）、前導 ${fmt(js.lead)}、超出 ${fmt(js.over)}` : '沒有按鈕')
          table.push({ round: tag, case: whole ? '稿件音檔・兩句併一條字幕' : c.tag, entry: segLabel.replace('▶ ', ''), start: ms && ms.start, stop: ms && ms.stop, on: sp && sp.onset, off: sp && sp.offset, text: cue[2] })
          if (whole) {
            // 這句在一條有兩句的字幕裡：沒有可靠的單句時間 → 兩個按鈕都播整條字幕；合成要先按「合成這條字幕再聽」（連 edge-tts）
            const cb = page.locator('#cue-synth')
            const had = await btn(page, SYN).count()
            const note = await page.evaluate(() => { const e = document.querySelector('#play-range'); return e ? e.innerText : '' })
            rec(`稿件音檔・兩句併一條字幕（${tag}）：合成前寫明「合成這條字幕再聽」會把這條字幕送到 edge-tts`, had || (/送到 edge-tts/.test(note) && await cb.count()), note.slice(0, 80))
            if (!had && await cb.count()) {
              await page.evaluate(() => { window.__ev = [] })
              await cb.click()
              await page.waitForSelector('[data-play="這條字幕目前的合成"]', { timeout: 120000 }).catch(() => {})
              await page.waitForFunction(() => window.__ev.some((e) => e.ev === 'playing'), null, { timeout: 30000 }).catch(() => {})
              await page.evaluate(() => { const p = document.getElementById('player'); p.pause() })
            }
            const synB = btn(page, SYN)
            const lbl = (await synB.count()) ? await synB.textContent() : ''
            const my = (await synB.count()) ? await measure(page, () => synB.click(), 30) : null
            rec(`稿件音檔・兩句併一條字幕（${tag}）：「這條字幕目前的合成」播整條字幕、兩個按鈕的播放文字相同`,
              my && /這條字幕目前的合成/.test(lbl) && my.how !== 'none' && inner(my.shown) && norm(cue[2]).indexOf(inner(my.shown)) >= 0 &&
              norm(ms.shown).replace(/^▶正在播：[^「]*/, '').replace(/[0-9.–秒■停止]+$/g, '') === norm(my.shown).replace(/^▶正在播：[^「]*/, '').replace(/[0-9.–秒■停止]+$/g, ''),
              `按鈕「${lbl}」、播放列「${(my && my.shown || '').slice(0, 50)}」`)
          } else {
            const synB = btn(page, SYN)
            const my = (await synB.count()) ? await measure(page, () => synB.click(), 0) : null
            rec(`${c.tag}（${tag}）：這句目前的合成＝同一句（整個檔）、兩個按鈕的播放文字相同`,
              my && my.how !== 'none' && norm(my.shown).replace(/^▶正在播：[^「]*/, '').replace(/[0-9.–秒■停止]+$/g, '') === norm(ms.shown).replace(/^▶正在播：[^「]*/, '').replace(/[0-9.–秒■停止]+$/g, ''),
              `合成「${(my && my.shown || '').slice(0, 40)}」／音檔「${(ms && ms.shown || '').slice(0, 40)}」`)
          }
        }
      }
      // 單句重合成的試聽：播放列寫出送出的文字（第一輪才連 edge-tts，之後用同一個檔）
      {
        await select(page, list, 'p05@587')
        await page.locator('.cand').first().click(); await page.waitForSelector('#resynth')
        await page.evaluate(() => { window.__ev = [] })
        await page.click('#resynth')
        await page.waitForSelector('button:has-text("重合成的結果")', { timeout: 120000 }).catch(() => {})
        await page.waitForFunction(() => window.__ev.some((e) => e.ev === 'playing'), null, { timeout: 120000 }).catch(() => {})
        const shown = await page.evaluate(() => { const b = document.getElementById('now-playing'); return b && !b.hidden ? b.innerText : '' })
        await page.evaluate(() => { const p = document.getElementById('player'); p.pause() })
        const rb = page.locator('button').filter({ hasText: /重合成的結果/ }).first()
        const mr = (await rb.count()) ? await measure(page, () => rb.click(), 12) : null
        rec(`單句重合成（${tag}）：試聽時播放列寫出送出的這一句、播完這一句就停`, /重合成的結果/.test(shown) && /讓審查者盡.挑毛病/.test(shown) && mr && mr.how !== 'none' && /讓審查者/.test(mr.shown),
          `重合成後「${shown.slice(0, 40)}」、再按一次「${(mr && mr.shown || '').slice(0, 40)}」`)
      }
      await page.screenshot({ path: path.join(TMP, `range-script-${vn}-${theme}.png`) })
      await ctx.close()
    }
  }
}
rec('JavaScript 錯誤 0', jsErr.length === 0, jsErr.slice(0, 2).join(' '))
rec('外部請求 0（只連本機服務）', external.length === 0, external.slice(0, 3).join(' '))
await browser.close()
try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', home, '--shutdown'], { env }) } catch (e) {}
fs.writeFileSync(path.join(TMP, 'range.json'), JSON.stringify({ results, table }, null, 1))
const f = results.filter((r) => !r.ok).length
console.log(`RESULT: ${results.length - f} PASS / ${f} FAIL；量測表在 ${path.join(TMP, 'range.json')}`)
process.exit(f ? 1 : 0)
