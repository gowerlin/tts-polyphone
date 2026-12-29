// 讀音校正：瀏覽器實測（Playwright＋本機 Chrome，獨立的暫存設定，不碰使用者的瀏覽器）。
//   NODE_PATH="$(npm root -g)" node browser_check.mjs --skill <tts-polyphone 版本目錄> --fixture <工作資料夾> --tmp <暫存> [--chrome <chrome.exe>]
//       [--media-fixture <tts-polyphone 的 make_media_fixture.py 素材目錄> --model <g2pW 模型目錄>]
// 檢查：外部請求 0、CSP 違規 0、相鄰元素不相貼、沒有橫向捲動、畫面文字不含內部編號與本機路徑；寬（1440）窄（390）× 深淺各截一張，
// 另截首頁、匯入對話框；操作：選讀音、確認、自動存檔、重新整理後接續、播放（音檔請求 200／206）。
// --media-fixture（1.1.0）：只有影片＋字幕的資料夾，寬窄 × 深淺各一輪：開啟提示、匯入並檢查對話框、進度（執行中）、L3 標示、輸出面板、
// 預覽（C＋Azure 沒有金鑰時灰掉並寫「要先設定」；A 預覽後執行）、結果；另有沒有 ffmpeg 時的輸出面板與匯入對話框（灰掉並寫原因）。detect 要 uv 與 g2pW 模型。
// g2pW 模型（1.1.1，--media-fixture 時）：本機的假下載來源，寬窄 × 深淺各一輪：缺模型提醒＋兩個按鈕、匯入對話框裡的按鈕、下載確認、
// 進度、取消、續傳後核對失敗（原因、重試）、完成（不重開就變可用）、指定現有資料夾（缺必要檔、選資料夾＝測試替身）；
// --skill-110 <tts-polyphone 1.1.0 版本目錄>：skill 1.1.0 時下載按鈕灰掉並寫原因。
// Azure（1.2.0，--azure-fixture <fx-base.mp4／.srt＋fx-base.detect.tsv>）：本機假 Azure 伺服器（tests/azure/fake_azure.py），寬窄 × 深淺各一輪：
// 已有金鑰＋檢查失敗（深色兩輪先用 set-azure-key 的程式存一把會回 401 的金鑰）、設定畫面、金鑰錯、已儲存、輸出 C 選 Azure、預覽（費用）、進度、完成；
// 假金鑰不出現在畫面與工具資料夾。
// 捲動（1.2.2）：左側清單、右側明細各先捲到中段以下，逐一做每種點選與快捷鍵（選讀音、替換字、播放、備註、單句重合成、確認／略過／之後再看、
// 上一處／下一處、點左側換項目、工具列選單與對話框；「輸出…」在影片段落量），捲動位置前後差 ≤ 1 px；上一處／下一處換到畫面外時只做最小捲動；篩選例外（回到頂端）。寬窄 × 深淺各一輪。
import { execFileSync } from 'node:child_process'
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const APP = path.join(HERE, '..', 'payload', 'app')
const { chromium } = createRequire(path.join(process.env.NODE_PATH || HERE, 'noop.js'))('playwright')
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d }
const SKILL = arg('--skill'); const FIX = arg('--fixture'); const TMP = arg('--tmp')
const CHROME = arg('--chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe')
const MEDIA = arg('--media-fixture', ''); const SKILL121 = arg('--skill-121', ''); const MODEL = arg('--model', process.env.TTS_POLYPHONE_G2PW_MODEL || '')
const PY = process.env.PYTHON || 'python'
const results = []
function rec (name, ok, detail = '') { results.push({ name, ok: !!ok, detail }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '：' + detail : '')) }

fs.rmSync(TMP, { recursive: true, force: true })
const work = path.join(TMP, 'work', 'lesson'); const home = path.join(TMP, 'home'); const shared = path.join(TMP, 'shared'); const shots = path.join(TMP, 'shots')
fs.mkdirSync(shared, { recursive: true }); fs.mkdirSync(home, { recursive: true }); fs.mkdirSync(shots, { recursive: true })
fs.cpSync(FIX, work, { recursive: true })
const env = { ...process.env, TTS_POLYPHONE_HOME: shared, TTS_POLYPHONE_SKILL: SKILL, TTS_POLYPHONE_PROOFREAD_HOME: home, PYTHONDONTWRITEBYTECODE: '1' }
if (MODEL) env.TTS_POLYPHONE_G2PW_MODEL = MODEL
delete env.AZURE_SPEECH_KEY
function openUrl (target, envX = env, homeX = home) {
  const uf = path.join(TMP, `url-${Date.now()}.txt`)
  execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', homeX, '--no-browser', '--url-file', uf, '--idle', '600', ...(target ? [target] : ['--home-page'])], { env: envX })
  const u = fs.readFileSync(uf, 'utf8').split('\n').filter(Boolean); fs.rmSync(uf)
  return u[0]
}

const GAP_CHECK = () => {
  const sel = ['.top > *', '.top > .tg > *', '.filters > *', '.list > .it', '.main > section', '.cands > .cand', '.cand > *', '.chips > *', '.decide > *', '.repl > *',
    '.row > *', '.navs > *', '.head > *', '.actions > *', '.cards > *', '.opts > *',
    '.media-note > *', '.form > *', '.steps > li', '.steps li > *', '.files > li', '.reasons > li', '#prepare-panel > *', '#output-dialog > *',
    '#prepare-dialog > *', '#job-dialog > *', '.prog > *']
  const bad = []
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.position !== 'absolute' && s.position !== 'sticky' }
  const parents = new Set()
  sel.forEach((s) => document.querySelectorAll(s).forEach((e) => parents.add(e.parentElement)))
  parents.forEach((p) => {
    const kids = Array.from(p.children).filter(vis)
    for (let i = 0; i < kids.length; i++) {
      for (let j = i + 1; j < kids.length; j++) {
        const a = kids[i].getBoundingClientRect(); const b = kids[j].getBoundingClientRect()
        const dx = Math.max(b.left - a.right, a.left - b.right); const dy = Math.max(b.top - a.bottom, a.top - b.bottom)
        if (dx < 2 && dy < 2) bad.push(`${p.className || p.tagName} > ${kids[i].className || kids[i].tagName}｜${kids[j].className || kids[j].tagName}（dx ${dx.toFixed(1)}, dy ${dy.toFixed(1)}）`)
      }
    }
  })
  return { bad: bad.slice(0, 10), n: bad.length, overflow: document.documentElement.scrollWidth - window.innerWidth }
}

process.on('exit', () => {   // 中途出錯也要讓每個服務結束（home、home-model、home-skill110…；不留背景行程）
  for (const d of fs.existsSync(TMP) ? fs.readdirSync(TMP).filter((x) => x.startsWith('home')) : []) {
    try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', path.join(TMP, d), '--shutdown'], { env }) } catch (e) {}
  }
})
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const external = []; const csp = []; const media = []; const jsErr = []
async function newPage (vp, theme) {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1 })
  await ctx.addInitScript((t) => { try { localStorage.setItem('ttsproof-theme', t) } catch (e) {} document.addEventListener('securitypolicyviolation', (e) => { (window.__csp = window.__csp || []).push(e.violatedDirective) }) }, theme)
  const page = await ctx.newPage()
  page.on('request', (r) => { const u = r.url(); if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+\//.test(u) && !u.startsWith('data:')) external.push(u) })
  page.on('response', (r) => { if (r.url().includes('/audio/')) media.push(r.status()) })
  page.on('console', (m) => { if (/Content Security Policy/i.test(m.text())) csp.push(m.text()) })
  page.on('pageerror', (e) => { jsErr.push(String(e)); console.log('PAGEERROR ' + e) })
  return { ctx, page }
}
function textCheck (t) {
  const ids = t.match(/\b(T0\d{3}|D\d{3,4}|PLAN-\d+|BUG-\d+)\b/g) || []
  const paths = t.match(/(?<![A-Za-z])[A-Za-z]:[\\/][^\s」]+|\/Users\/[^\s]+|\\Users\\[^\s]+/g) || []
  return { ids, paths }
}

const VIEWS = [['wide', { width: 1440, height: 900 }], ['narrow', { width: 390, height: 844 }]]
const allText = []
for (const [vn, vp] of VIEWS) {
  for (const theme of ['dark', 'light']) {
    const { ctx, page } = await newPage(vp, theme)
    await page.goto(openUrl(work))
    await page.waitForSelector('.cand')
    await page.waitForTimeout(300)
    const g = await page.evaluate(GAP_CHECK)
    rec(`版面（${vn}・${theme}）：相鄰元素不相貼、沒有橫向捲動`, g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : `overflow ${g.overflow}`)
    const th = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
    rec(`主題（${vn}・${theme}）`, th === theme)
    await page.screenshot({ path: path.join(shots, `doc-${vn}-${theme}.png`), fullPage: vn === 'wide' })
    allText.push(await page.evaluate(() => document.body.innerText))
    // 選了讀音之後：替換字、重合成前寫明會送出的句子
    await page.click('.cand >> nth=1')
    await page.waitForSelector('#send, .privacy')
    const gp = await page.evaluate(GAP_CHECK)
    const send = await page.$eval('.privacy', (e) => e.textContent)
    rec(`選讀音後（${vn}・${theme}）：相鄰元素不相貼；重合成前寫明會送出的句子`, gp.n === 0 && gp.overflow <= 0 && /會把這一句送到/.test(send) && /「.+」/.test(send),
      gp.n ? gp.bad.join('；') : send.slice(0, 60))
    await page.locator('#resynth').scrollIntoViewIfNeeded()
    await page.screenshot({ path: path.join(shots, `picked-${vn}-${theme}.png`), fullPage: vn === 'wide' })
    allText.push(await page.evaluate(() => document.body.innerText))
    await page.reload(); await page.waitForSelector('.cand')
    if (vn === 'wide' && theme === 'dark') {
      // 操作：第 1 處選讀音 → 確認 → 自動存檔 → 重新整理接續
      const first = await page.$eval('.main h1', (e) => e.textContent)
      await page.click('.cand >> nth=0')
      await page.click('.decide .btn.primary')
      await page.waitForFunction(() => /已儲存/.test(document.getElementById('save').textContent), null, { timeout: 10000 })
      const saved = await page.$eval('#save', (e) => e.textContent)
      await page.reload(); await page.waitForSelector('.cand')
      const st = await page.$$eval('.it .meta', (es) => es.map((e) => e.textContent))
      rec('瀏覽器：選讀音 → 確認 → 自動存檔 → 重新整理後接續', /已儲存/.test(saved) && st.some((x) => x.startsWith('已確認')), `${first}；${saved}；${st[0]}`)
      // 播放
      // 1.2.3：這句和別的句子在同一條字幕裡時，按鈕叫「稿件音檔的這一條字幕」（兩個按鈕都播整條字幕）
      const btn = page.locator('button').filter({ hasText: /稿件音檔的這一(句|條字幕)/ }).first()
      if (await btn.count()) { await btn.click(); await page.waitForTimeout(800) }
      rec('瀏覽器：播放這一句（音檔以 Range 讀取）', media.some((s) => s === 206), JSON.stringify(media.slice(0, 4)))
      // 匯入對話框（只預覽、按取消）
      await page.click('button:has-text("匯入詞表")')
      await page.waitForSelector('.dialog table.grid')
      const gd = await page.evaluate(GAP_CHECK)
      rec('匯入對話框：相鄰元素不相貼', gd.n === 0, gd.bad.join('；'))
      await page.screenshot({ path: path.join(shots, 'import-wide-dark.png') })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.click('button:has-text("取消")')
      rec('匯入對話框：取消後不寫入（沒有累積詞表）', !fs.existsSync(path.join(shared, 'lexicon-learned.tsv')))
    }
    if (vn === 'narrow' && theme === 'light') {
      await page.click('button:has-text("匯入詞表")')
      await page.waitForSelector('.dialog')
      const gd = await page.evaluate(GAP_CHECK)
      rec('匯入對話框（narrow・light）：相鄰元素不相貼、沒有橫向捲動', gd.n === 0 && gd.overflow <= 0, gd.bad.join('；') || `overflow ${gd.overflow}`)
      await page.screenshot({ path: path.join(shots, 'import-narrow-light.png') })
    }
    await ctx.close()
  }
}
// ---- 1.2.1：參考音合成失敗的地方 → 清單與詳情標「參考音合成失敗」（不當判讀結果）；寬窄 × 深淺各一輪
{
  const wf = path.join(TMP, 'work', 'synthfail'); fs.cpSync(FIX, wf, { recursive: true })
  const findV = (d) => { for (const n of fs.readdirSync(d, { withFileTypes: true })) { const q = path.join(d, n.name); if (n.isDirectory()) { const r = findV(q); if (r) return r } else if (n.name === 'verify.tsv') return q } return null }
  const vp = findV(wf); const ls = fs.readFileSync(vp, 'utf8').split('\n'); const hd = ls[0].split('\t')
  for (let k = 1; k < ls.length; k++) { const c = ls[k].split('\t'); if (c.length === hd.length && c[hd.indexOf('page')] === 'p10' && c[hd.indexOf('page_pos')] === '408') { c[hd.indexOf('tier')] = 'fail'; c[hd.indexOf('pred')] = '-'; ls[k] = c.join('\t') } }
  fs.writeFileSync(vp, ls.join('\n'))
  for (const [vn, vp2] of VIEWS) {
    for (const theme of ['dark', 'light']) {
      const tag = `${vn}・${theme}`
      const { ctx, page } = await newPage(vp2, theme)
      await page.goto(openUrl(wf))
      await page.waitForSelector('.cand')
      const it = page.locator('.list .it', { hasText: '參考音合成失敗' })
      const n = await it.count()
      if (n) { await it.first().click(); await page.waitForTimeout(300) }
      const chip = await page.$$eval('.chip.k-synth-fail', (es) => es.map((e) => e.textContent))
      const why = await page.$eval('#main', (e) => e.innerText)
      const g = await page.evaluate(GAP_CHECK)
      rec(`參考音合成失敗（${tag}）：清單與詳情標「參考音合成失敗」、寫「沒有自動判讀，請試聽」；相鄰不相貼、沒有橫向捲動`,
        n >= 1 && chip.includes('參考音合成失敗') && /沒有自動判讀，請試聽/.test(why) && g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : `清單 ${n} 處、overflow ${g.overflow}`)
      await page.screenshot({ path: path.join(shots, `synthfail-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(await page.evaluate(() => document.body.innerText))
      await ctx.close()
    }
  }
}
// ---- 影片＋字幕（1.1.0）：開啟提示、匯入並檢查、進度、L3 標示、輸出面板（預覽、灰掉與原因、結果）；寬窄 × 深淺各一輪
if (MEDIA) {
  const vids = [['srt', '第1課-srt'], ['vtt', '第2課-vtt']]
  let prepared = null
  for (const [vn, vp] of VIEWS) {
    for (const theme of ['dark', 'light']) {
      const tag = `${vn}・${theme}`
      const mdir = path.join(TMP, 'work', `影片-${vn}-${theme}`)
      fs.mkdirSync(mdir, { recursive: true })
      for (const [ext, stem] of vids) {
        fs.copyFileSync(path.join(MEDIA, 'fx-base.mp4'), path.join(mdir, `${stem}.mp4`))
        fs.copyFileSync(path.join(MEDIA, `fx-base.${ext}`), path.join(mdir, `${stem}.${ext}`))
      }
      const { ctx, page } = await newPage(vp, theme)
      await page.goto(openUrl(mdir))
      await page.waitForSelector('#prepare-panel')
      let g = await page.evaluate(GAP_CHECK)
      const panel = await page.$eval('#prepare-panel', (e) => e.textContent)
      rec(`開啟提示（${tag}）：只有影片＋字幕 → 提示要先匯入；相鄰不相貼、沒有橫向捲動`, /要先匯入/.test(panel) && /原影片、原字幕不會被修改/.test(panel) && g.n === 0 && g.overflow <= 0,
        g.n ? g.bad.join('；') : `overflow ${g.overflow}`)
      await page.screenshot({ path: path.join(shots, `media-open-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.click('#btn-prepare')
      await page.waitForSelector('#prepare-dialog .steps-plan')
      await page.waitForSelector('#btn-prepare-go:not([disabled])')
      g = await page.evaluate(GAP_CHECK)
      rec(`匯入並檢查對話框（${tag}）：檢查方式、要執行的步驟、寫入位置；相鄰不相貼`, g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : `overflow ${g.overflow}`)
      await page.screenshot({ path: path.join(shots, `media-prepare-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.click('#btn-prepare-go')
      await page.waitForSelector('#job-dialog .steps')
      await page.waitForTimeout(1500)
      const running = await page.$$eval('#job-dialog .steps li', (es) => es.map((e) => e.className))
      g = await page.evaluate(GAP_CHECK)
      const prog = await page.$eval('#job-prog', (e) => e.textContent)
      rec(`進度（${tag}）：步驟狀態、第幾步、秒數、執行紀錄；相鄰不相貼`, /第 \d／\d 步/.test(prog) && running.length === 3 && g.n === 0 && g.overflow <= 0,
        `${prog}｜${running.join(',')}${g.n ? '｜' + g.bad.join('；') : ''}`)
      await page.screenshot({ path: path.join(shots, `media-job-${vn}-${theme}.png`) })
      await page.waitForFunction(() => { const b = document.getElementById('btn-job-close'); return b && b.textContent === '關閉' }, null, { timeout: 300000 })
      allText.push(await page.evaluate(() => document.body.innerText))
      const okMsg = await page.$eval('#job-dialog', (e) => e.textContent)
      rec(`匯入並檢查完成（${tag}）`, /完成。要確認的地方已列在左邊/.test(okMsg), okMsg.slice(-80))
      if (vn === 'wide' && theme === 'dark') await page.screenshot({ path: path.join(shots, 'media-job-done-wide-dark.png') })
      await page.click('#btn-job-close')
      await page.waitForSelector('.cand')
      await page.waitForSelector('#l3-note')
      const facts = await page.$eval('.facts', (e) => e.textContent)
      const mainText = await page.$eval('#main', (e) => e.innerText)
      const judged = await page.$$eval('.facts, .chips, .why, .it .meta', (es) => es.map((e) => e.textContent).join(' '))
      g = await page.evaluate(GAP_CHECK)
      rec(`L3 標示（${tag}）：寫明只供試聽、不是同一個聲音；不顯示 exact／clear／unsure；相鄰不相貼`, /只供試聽、不是同一個聲音/.test(mainText) && /沒有自動判讀/.test(facts)
        && !/exact|clear|unsure/.test(judged) && g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : `overflow ${g.overflow}`)
      await page.screenshot({ path: path.join(shots, `media-l3-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(await page.evaluate(() => document.body.innerText))
      if (vn === 'wide' && theme === 'dark') {
        const n0 = media.length
        await page.click('button:has-text("影片的這一句")')
        await page.waitForTimeout(800)
        rec('播放：影片的這一句（匯入的 wav，以 Range 讀取）', media.slice(n0).some((s) => s === 200 || s === 206), JSON.stringify(media.slice(n0, n0 + 3)))
      }
      // 1.2.2：「輸出…」開啟後取消 → 左右兩邊的捲動位置不變（畫面高度暫時調低，讓兩邊捲得動）
      {
        await page.setViewportSize({ width: vp.width, height: 420 }); await page.waitForTimeout(150)
        const setPos = () => { const L = document.querySelector('.list'); const M = document.getElementById('main')
          for (const c of [L, M]) c.scrollTop = Math.round((c.scrollHeight - c.clientHeight) * 0.6)
          return { l: L.scrollTop, m: M.scrollTop } }
        const getPos = () => ({ l: document.querySelector('.list').scrollTop, m: document.getElementById('main').scrollTop })
        const a = await page.evaluate(setPos)
        await page.click('#btn-output'); await page.waitForSelector('#output-dialog .actions .btn'); await page.waitForTimeout(300)
        await page.locator('#output-dialog .actions .btn', { hasText: '取消' }).first().click(); await page.waitForTimeout(600)
        const b = await page.evaluate(getPos)
        rec(`捲動（${tag}）：工具列「輸出…」開啟後取消 → 清單、明細的捲動位置不變`, a.m >= 30 && Math.abs(b.m - a.m) <= 1 && Math.abs(b.l - a.l) <= 1, `清單 ${a.l}→${b.l}、明細 ${a.m}→${b.m}`)
        await page.setViewportSize(vp); await page.waitForTimeout(150)
      }
      // 輸出面板
      await page.click('#btn-output')
      await page.waitForSelector('#output-dialog')
      g = await page.evaluate(GAP_CHECK)
      rec(`輸出面板（${tag}）：A／C、引擎、聲音、不准延長畫面、只輸出新旁白；相鄰不相貼`, g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : `overflow ${g.overflow}`)
      await page.screenshot({ path: path.join(shots, `media-output-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.check('#output-dialog input[name="md"][value="c"]')
      await page.selectOption('#out-engine', 'azure')
      await page.click('#btn-preview')
      await page.waitForSelector('#preview', { state: 'attached' })   // 1.2.5：每條字幕起點不動時全文在收合的〈完整預覽文字〉裡
      const runDis = await page.$eval('#btn-run', (e) => e.disabled)
      const rs = await page.$$eval('#output-dialog .reasons li', (es) => es.map((e) => e.textContent).join('｜'))
      g = await page.evaluate(GAP_CHECK)
      const azb = await page.$('#out-az-setup')
      rec(`預覽（${tag}）：C＋Azure 沒有金鑰 →「確定執行」灰掉並寫「要先設定」、面板有「設定 Azure…」；相鄰不相貼`, runDis && /設定 Azure/.test(rs) && azb && g.n === 0 && g.overflow <= 0,
        `${rs.slice(0, 80)}${g.n ? '｜' + g.bad.join('；') : ''}`)
      await page.screenshot({ path: path.join(shots, `media-preview-azure-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      // 1.2.5（skill 1.2.2）：C 的「每條字幕起點不動」——對齊方式、引擎語速、量測語速（先寫要送的字數）、每條字幕的預覽表（表頭固定、表格本身可以橫向捲動、頁面不橫向捲動）
      if (await page.$('#out-align')) {
        await page.selectOption('#out-engine', 'edge-tts')
        await page.waitForSelector('#out-rate')
        const al = await page.$eval('#out-align', (e) => e.value)
        const noext = await page.$('#out-noext'); const noextCue = await page.$('#out-noext-cue')
        g = await page.evaluate(GAP_CHECK)
        rec(`C 每條字幕起點不動（${tag}）：預設「每條字幕起點不動」、有引擎語速與「量測語速…」、不顯示「不准延長畫面」（改寫一律不延長）；相鄰不相貼`,
          al === 'cue' && !noext && noextCue && (await page.$('#btn-measure')) && g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : `overflow ${g.overflow}`)
        await page.click('#btn-measure')
        await page.waitForSelector('#out-measure-plan')
        const mp = await page.$eval('#out-measure-plan', (e) => e.textContent)
        const mn = Number((mp.match(/量測會把 (\d+) 字/) || [])[1] || 0)
        g = await page.evaluate(GAP_CHECK)
        rec(`量測語速（${tag}）：先寫要送幾個字（≤ 200）、送到哪裡，按「送出量測」才送；相鄰不相貼`, mn > 0 && mn <= 200 && /edge-tts/.test(mp) && (await page.$('#btn-measure-go:not([disabled])'))
          && g.n === 0 && g.overflow <= 0, `${mp.slice(0, 70)}${g.n ? '｜' + g.bad.join('；') : ''}`)
        await page.screenshot({ path: path.join(shots, `media-measure-${vn}-${theme}.png`) })
        allText.push(await page.evaluate(() => document.body.innerText))
        await page.locator('#out-measure-plan button', { hasText: '不量了' }).click()
        await page.click('#btn-preview')
        await page.waitForSelector('#pv-cues')
        const cueInfo = await page.evaluate(() => {
          const w = document.getElementById('pv-cues-wrap'); const t = document.getElementById('pv-cues')
          const ths = Array.from(t.querySelectorAll('thead th')).map((e) => e.textContent)
          const rows = t.querySelectorAll('tbody tr').length
          w.scrollIntoView({ block: 'start' })
          const before = t.querySelector('thead th').getBoundingClientRect().top - w.getBoundingClientRect().top
          w.scrollTop = 120
          const after = t.querySelector('thead th').getBoundingClientRect().top - w.getBoundingClientRect().top
          w.scrollTop = 0
          const thRects = Array.from(t.querySelectorAll('thead th')).map((e) => e.getBoundingClientRect())
          const tight = thRects.some((r, i) => i && r.left < thRects[i - 1].right - 0.5)
          return { ths, rows, before, after, tight, wrapScroll: w.scrollWidth > w.clientWidth, page: document.documentElement.scrollWidth - window.innerWidth,
            dlg: document.getElementById('output-dialog').scrollWidth - document.getElementById('output-dialog').clientWidth,
            rate: document.getElementById('pv-rate').textContent, run: !document.getElementById('btn-run').disabled,
            auto: (document.getElementById('pv-auto-measure') || {}).textContent || '' }
        })
        g = await page.evaluate(GAP_CHECK)
        rec(`C 預覽（${tag}）：每條字幕一列（16 條）、表頭（條目、字數、原長、可用、新長、新長來源、變速、放得下、文字）捲動時固定；欄位不相疊；未量測寫明「假設和原片一樣快」、執行時會先自動量測`,
          cueInfo.rows === 16 && cueInfo.ths.length === 9 && /條目/.test(cueInfo.ths[0]) && /放得下/.test(cueInfo.ths[7]) && Math.abs(cueInfo.after - cueInfo.before) <= 1.5
          && !cueInfo.tight && /未量測/.test(cueInfo.rate) && /一樣快/.test(cueInfo.rate) && cueInfo.run && /先送約 \d+ 字/.test(cueInfo.auto),
          JSON.stringify({ rows: cueInfo.rows, ths: cueInfo.ths.length, sticky: [cueInfo.before, cueInfo.after], tight: cueInfo.tight }))
        rec(`C 預覽（${tag}）：頁面與對話框沒有橫向捲動（表格本身可以橫向捲動${vn === 'narrow' ? '：窄畫面有' : ''}）；相鄰不相貼`, cueInfo.page <= 0 && cueInfo.dlg <= 0 && g.n === 0
          && (vn !== 'narrow' || cueInfo.wrapScroll), `頁面 ${cueInfo.page}、對話框 ${cueInfo.dlg}、表格可橫捲 ${cueInfo.wrapScroll}${g.n ? '｜' + g.bad.join('；') : ''}`)
        await page.screenshot({ path: path.join(shots, `media-preview-cue-${vn}-${theme}.png`) })
        allText.push(await page.evaluate(() => document.body.innerText))
        await page.selectOption('#out-rate-mode', 'manual')
        await page.fill('#out-rate-val', '-4%'); await page.press('#out-rate-val', 'Tab')
        await page.click('#btn-preview')
        await page.waitForSelector('#pv-cues')
        const mr = await page.$eval('#pv-rate', (e) => e.textContent)
        rec(`手動語速（${tag}）：-4% → 預覽寫「手動指定 -4%：不量測」、量測按鈕不顯示`, /手動指定 -4%/.test(mr) && !(await page.$('#btn-measure')), mr.slice(0, 40))
        await page.selectOption('#out-rate-mode', 'auto')
        await page.selectOption('#out-align', 'segment')
        await page.waitForSelector('#out-noext')
        rec(`舊的段對齊（${tag}）：選了才出現「不准延長畫面」、引擎語速區不顯示`, !(await page.$('#out-rate')) && !(await page.$('#out-noext-cue')))
        await page.selectOption('#out-align', 'cue')
      }
      await page.check('#output-dialog input[name="md"][value="a"]')
      await page.selectOption('#out-engine', 'edge-tts')
      await page.click('#btn-preview')
      await page.waitForSelector('#preview')
      await page.waitForSelector('#btn-run:not([disabled])')
      const pvText = await page.$eval('#preview', (e) => e.textContent)
      await page.screenshot({ path: path.join(shots, `media-preview-a-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.click('#btn-run')
      await page.waitForSelector('#job-dialog')
      await page.waitForFunction(() => { const b = document.getElementById('btn-job-close'); return b && b.textContent === '關閉' }, null, { timeout: 120000 })
      const res = await page.$eval('#job-dialog', (e) => e.textContent)
      g = await page.evaluate(GAP_CHECK)
      rec(`輸出結果（${tag}）：先預覽（dry-run）→ 確定執行 → 完成、列出 fixed/ 的新檔；相鄰不相貼`, /dry-run/.test(pvText) && /exit 0/.test(res) && /\.tts\.txt/.test(res)
        && g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : res.slice(0, 60))
      await page.screenshot({ path: path.join(shots, `media-result-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.click('#btn-job-close')
      await ctx.close()
      prepared = prepared || mdir
    }
  }
  // 沒有 ffmpeg：不能用的選項灰掉並寫原因（另一個服務、另一份本工具資料夾）
  const home2 = path.join(TMP, 'home-noff'); const empty = path.join(TMP, 'empty-bin')
  fs.mkdirSync(home2, { recursive: true }); fs.mkdirSync(empty, { recursive: true })
  const envNo = { ...env, TTS_POLYPHONE_PROOFREAD_HOME: home2, TTS_POLYPHONE_FFMPEG: empty,
    PATH: (process.env.PATH || '').split(path.delimiter).filter((d) => !['ffmpeg.exe', 'ffprobe.exe', 'ffmpeg', 'ffprobe'].some((n) => fs.existsSync(path.join(d, n)))).join(path.delimiter) }
  const pend = path.join(TMP, 'work', '影片-沒有ffmpeg')
  fs.mkdirSync(pend, { recursive: true })
  fs.copyFileSync(path.join(MEDIA, 'fx-base.mp4'), path.join(pend, 'x.mp4')); fs.copyFileSync(path.join(MEDIA, 'fx-base.srt'), path.join(pend, 'x.srt'))
  for (const [vn, vp, theme] of [['wide', VIEWS[0][1], 'light'], ['narrow', VIEWS[1][1], 'dark']]) {
    const { ctx, page } = await newPage(vp, theme)
    await page.goto(openUrl(prepared, envNo, home2))
    await page.waitForSelector('.cand')
    await page.click('#btn-output')
    await page.waitForSelector('#output-dialog .reasons')
    const dis = await page.$$eval('#output-dialog input[name="md"]', (es) => es.map((e) => e.disabled))
    const rs = await page.$$eval('#output-dialog .reasons li', (es) => es.map((e) => e.textContent).join('｜'))
    const pvDis = await page.$eval('#btn-preview', (e) => e.disabled)
    let g = await page.evaluate(GAP_CHECK)
    rec(`沒有 ffmpeg（${vn}・${theme}）：A、C 都灰掉並寫原因（含安裝方式）、預覽鍵灰掉；相鄰不相貼`, dis.every(Boolean) && /ffmpeg/.test(rs) && /winget|brew|apt/.test(rs) && pvDis
      && g.n === 0 && g.overflow <= 0, `${rs.slice(0, 80)}${g.n ? '｜' + g.bad.join('；') : ''}`)
    await page.screenshot({ path: path.join(shots, `media-noffmpeg-output-${vn}-${theme}.png`) })
    allText.push(await page.evaluate(() => document.body.innerText))
    await ctx.close()
    const p2 = await newPage(vp, theme)
    await p2.page.goto(openUrl(pend, envNo, home2))
    await p2.page.click('#btn-prepare')
    await p2.page.waitForSelector('#prepare-dialog .reasons')
    const goDis = await p2.page.$eval('#btn-prepare-go', (e) => e.disabled)
    const rs2 = await p2.page.$$eval('#prepare-dialog .reasons li', (es) => es.map((e) => e.textContent).join('｜'))
    g = await p2.page.evaluate(GAP_CHECK)
    rec(`沒有 ffmpeg（${vn}・${theme}）：匯入並檢查的「開始」灰掉並寫原因；相鄰不相貼`, goDis && /ffmpeg/.test(rs2) && g.n === 0 && g.overflow <= 0, `${rs2.slice(0, 60)}${g.n ? '｜' + g.bad.join('；') : ''}`)
    await p2.page.screenshot({ path: path.join(shots, `media-noffmpeg-prepare-${vn}-${theme}.png`) })
    allText.push(await p2.page.evaluate(() => document.body.innerText))
    await p2.ctx.close()
  }
  try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', home2, '--shutdown'], { env: envNo }) } catch (e) {}
  // 工具 1.2.5＋skill 1.2.1：「每條字幕起點不動」與量測語速不顯示、寫「要 1.2.2」；舊流程照常（段對齊的預覽）
  if (SKILL121) {
    const home3 = path.join(TMP, 'home-skill121')
    fs.mkdirSync(home3, { recursive: true })
    const env121 = { ...env, TTS_POLYPHONE_SKILL: SKILL121, TTS_POLYPHONE_PROOFREAD_HOME: home3 }
    for (const [vn, vp, theme] of [['wide', VIEWS[0][1], 'dark'], ['narrow', VIEWS[1][1], 'light']]) {
      const { ctx, page } = await newPage(vp, theme)
      await page.goto(openUrl(prepared, env121, home3))
      await page.waitForSelector('.cand')
      await page.click('#btn-output')
      await page.waitForSelector('#output-dialog')
      await page.check('#output-dialog input[name="md"][value="c"]')
      await page.waitForSelector('#out-cue-old')
      const old = await page.$eval('#out-cue-old', (e) => e.textContent)
      const hidden = !(await page.$('#out-align')) && !(await page.$('#out-rate')) && !!(await page.$('#out-noext'))
      await page.click('#btn-preview')
      await page.waitForSelector('#preview')
      const pv = await page.$eval('#preview', (e) => e.textContent)
      const g = await page.evaluate(GAP_CHECK)
      rec(`skill 1.2.1（${vn}・${theme}）：C 寫「要 tts-polyphone 1.2.2」、對齊方式與引擎語速不顯示、「不准延長畫面」照舊；預覽照舊（段對齊）；相鄰不相貼`,
        /1\.2\.2/.test(old) && hidden && /\| 段 \|/.test(pv) && !(await page.$('#pv-cues')) && g.n === 0 && g.overflow <= 0, `${old.slice(0, 50)}${g.n ? '｜' + g.bad.join('；') : ''}`)
      await page.screenshot({ path: path.join(shots, `media-skill121-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await ctx.close()
    }
    try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', home3, '--shutdown'], { env: env121 }) } catch (e) {}
  }
}
// ---- g2pW 模型（1.1.1）：缺模型提醒＋兩個按鈕、下載確認、進度、取消、失敗、完成、指定資料夾；寬窄 × 深淺各一輪（本機的假下載來源）
if (MEDIA) {
  const mhome = path.join(TMP, 'home-model'); const mshared = path.join(TMP, 'shared-model'); const fakeDir = path.join(TMP, 'fake-models', 'G2PWModel')
  fs.mkdirSync(mhome, { recursive: true }); fs.mkdirSync(mshared, { recursive: true }); fs.mkdirSync(fakeDir, { recursive: true })
  for (const f of ['version', 'g2pw.onnx', 'config.py', 'POLYPHONIC_CHARS.txt', 'MONOPHONIC_CHARS.txt']) fs.writeFileSync(path.join(fakeDir, f), 'x')
  const halfDir = path.join(TMP, 'fake-models', 'half'); fs.mkdirSync(halfDir, { recursive: true }); fs.writeFileSync(path.join(halfDir, 'g2pw.onnx'), 'x')
  const zpath = path.join(TMP, 'fake-model.zip')
  execFileSync(PY, ['-X', 'utf8', '-I', '-B', '-c', [
    'import io, os, sys, zipfile',
    'b = io.BytesIO()',
    'z = zipfile.ZipFile(b, "w", zipfile.ZIP_STORED)',
    'for f in ("version", "g2pw.onnx", "config.py", "POLYPHONIC_CHARS.txt", "MONOPHONIC_CHARS.txt"):',
    '    z.writestr("G2PWModel/" + f, os.urandom(900000) if f == "g2pw.onnx" else b"x")',
    'z.close()',
    'open(sys.argv[1], "wb").write(b.getvalue())'].join('\n'), zpath])
  const zdata = fs.readFileSync(zpath)
  const http = await import('node:http'); const crypto = await import('node:crypto')
  const srvState = { slow: 0, corrupt: false }
  const srv = http.createServer((req, res) => {
    let body = zdata
    if (srvState.corrupt) { body = Buffer.from(zdata); body[body.length - 30] ^= 0xff }
    let start = 0
    const m = /^bytes=(\d+)-/.exec(req.headers.range || '')
    if (m) { start = +m[1]; res.writeHead(206, { 'Content-Range': `bytes ${start}-${body.length - 1}/${body.length}`, 'Content-Length': body.length - start }) }
    else res.writeHead(200, { 'Content-Length': body.length })
    let i = start
    const step = () => {
      if (i >= body.length) { res.end(); return }
      const ok = res.write(body.subarray(i, i + 8192)); i += 8192
      if (srvState.slow) setTimeout(step, srvState.slow); else if (ok) step(); else res.once('drain', step)
    }
    req.on('close', () => { i = body.length + 1 })
    step()
  })
  await new Promise((r) => srv.listen(0, '127.0.0.1', r))
  const testSrc = JSON.stringify({ url: `http://127.0.0.1:${srv.address().port}/G2PWModel-test.zip`, sha256: crypto.createHash('sha256').update(zdata).digest('hex'),
    size: zdata.length, unpacked: 900000 + 4 * 1, timeout: 10 })
  const envM = { ...env, TTS_POLYPHONE_PROOFREAD_HOME: mhome, TTS_POLYPHONE_HOME: mshared, TTSPROOF_MODEL_TEST: testSrc, TTSPROOF_PICK_FOLDER: fakeDir,
    NO_PROXY: '127.0.0.1,localhost', no_proxy: '127.0.0.1,localhost' }
  delete envM.TTS_POLYPHONE_G2PW_MODEL
  const dest = path.join(mshared, 'models', 'G2PWModel')
  const vdir = path.join(TMP, 'work', '影片-模型')
  fs.mkdirSync(vdir, { recursive: true })
  fs.copyFileSync(path.join(MEDIA, 'fx-base.mp4'), path.join(vdir, '第5課.mp4')); fs.copyFileSync(path.join(MEDIA, 'fx-base.srt'), path.join(vdir, '第5課.srt'))
  const gapOk = (g) => g.n === 0 && g.overflow <= 0
  const gapTxt = (g) => g.n ? g.bad.join('；') : `overflow ${g.overflow}`
  const MGAP = '#model-dialog > *, #folder-dialog > *, #model-box > *, #model-box .row > *, #model-preview > *'
  const MGAP_CHECK = (sel) => {        // 模型相關的容器（GAP_CHECK 的選擇器以外）也逐一檢查相鄰元素不相貼
    const bad = []
    const vis = (e) => { const b = e.getBoundingClientRect(); const s = getComputedStyle(e); return b.width > 0 && b.height > 0 && s.display !== 'none' && s.position !== 'absolute' && s.position !== 'sticky' }
    const parents = new Set(); document.querySelectorAll(sel).forEach((e) => parents.add(e.parentElement))
    parents.forEach((p) => {
      const kids = Array.from(p.children).filter(vis)
      for (let i = 0; i < kids.length; i++) for (let j = i + 1; j < kids.length; j++) {
        const a = kids[i].getBoundingClientRect(); const b = kids[j].getBoundingClientRect()
        const dx = Math.max(b.left - a.right, a.left - b.right); const dy = Math.max(b.top - a.bottom, a.top - b.bottom)
        if (dx < 2 && dy < 2) bad.push(`${p.id || p.className || p.tagName} > ${kids[i].tagName}｜${kids[j].tagName}（dx ${dx.toFixed(1)}, dy ${dy.toFixed(1)}）`)
      }
    })
    document.querySelectorAll('#model-dialog .msg, #folder-dialog .msg, #model-box, #model-box > *, #model-preview dd, #model-dialog pre').forEach((e) => {   // 內容超出自己的框（長的 SHA-256、網址）
      if (e.scrollWidth > e.clientWidth + 1) bad.push(`${e.id || e.className || e.tagName} 內容超出框（${e.scrollWidth}>${e.clientWidth}）`)
    })
    return bad
  }
  const gapM = async (page) => {
    const r = await page.evaluate(GAP_CHECK); const extra = await page.evaluate(MGAP_CHECK, MGAP)
    return { bad: r.bad.concat(extra).slice(0, 10), n: r.n + extra.length, overflow: r.overflow }
  }
  for (const [vn, vp] of VIEWS) {
    for (const theme of ['dark', 'light']) {
      const tag = `${vn}・${theme}`
      fs.rmSync(dest, { recursive: true, force: true }); fs.rmSync(path.join(mshared, 'models', '.G2PWModel.download'), { recursive: true, force: true })
      fs.writeFileSync(path.join(mhome, 'config.json'), JSON.stringify({ idle_seconds: 600 }))
      const { ctx, page } = await newPage(vp, theme)
      await page.goto(openUrl(vdir, envM, mhome))
      await page.waitForSelector('#prepare-panel #model-box')
      let g = await gapM(page)
      const box = await page.$eval('#model-box', (e) => e.textContent)
      rec(`模型：缺模型提醒旁有「下載 g2pW 模型」「指定現有模型資料夾」（${tag}）；相鄰不相貼`, /下載 g2pW 模型/.test(box) && /指定現有模型資料夾/.test(box) && gapOk(g), gapTxt(g))
      await page.locator('#model-box').scrollIntoViewIfNeeded()
      await page.screenshot({ path: path.join(shots, `model-missing-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(await page.evaluate(() => document.body.innerText))
      await Promise.all([page.waitForResponse((r) => r.url().includes('/prepare')), page.click('#btn-prepare')])   // 等預覽（dry-run）回來
      await page.waitForSelector('#prepare-dialog #model-box')
      await page.waitForTimeout(200)
      const goDis = await page.$eval('#btn-prepare-go', (e) => e.disabled)
      const dup = await page.$('#prepare-dialog .msg.err')
      g = await gapM(page)
      rec(`模型：匯入並檢查對話框裡也有兩個按鈕、「開始」灰掉、缺模型的說明不重複（${tag}）；相鄰不相貼`, goDis && !dup && gapOk(g), gapTxt(g))
      await page.screenshot({ path: path.join(shots, `model-prepare-${vn}-${theme}.png`) })
      // 下載：確認畫面
      await page.click('#prepare-dialog #btn-model-download')
      await page.waitForSelector('#model-preview')
      const pv = await page.$eval('#model-dialog', (e) => e.innerText)
      g = await gapM(page)
      rec(`模型：下載前的確認（來源、授權、大小、放到、磁碟空間）（${tag}）；相鄰不相貼`, /來源/.test(pv) && /Apache-2\.0/.test(pv) && /大小/.test(pv) && /放到/.test(pv) && /磁碟空間/.test(pv)
        && gapOk(g), gapTxt(g))
      await page.screenshot({ path: path.join(shots, `model-confirm-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      // 進度 → 取消
      srvState.slow = 40
      await page.click('#btn-model-go')
      await page.waitForFunction(() => { const e = document.getElementById('model-prog'); return e && /下載中・[1-9]/.test(e.textContent) }, null, { timeout: 30000 })
      g = await gapM(page)
      const pt = await page.$eval('#model-dialog', (e) => e.innerText)
      rec(`模型：背景下載、進度（百分比、已下載／總大小）、可取消（${tag}）；相鄰不相貼`, /已下載 .+／/.test(pt) && /取消下載/.test(pt) && gapOk(g), gapTxt(g))
      await page.screenshot({ path: path.join(shots, `model-progress-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.click('#btn-model-cancel')
      await page.waitForSelector('#model-cancelled', { timeout: 30000 })
      g = await gapM(page)
      rec(`模型：取消 → 寫明已下載的留著、再按會續傳（${tag}）；相鄰不相貼`, gapOk(g), gapTxt(g))
      await page.screenshot({ path: path.join(shots, `model-cancelled-${vn}-${theme}.png`) })
      // 失敗（SHA 不符）→ 原因、重試
      srvState.slow = 0; srvState.corrupt = true
      await page.click('#btn-model-retry')
      await page.waitForSelector('#model-preview')
      const have = await page.$eval('#model-dialog', (e) => e.innerText)
      await page.click('#btn-model-go')
      await page.waitForSelector('#model-failed', { timeout: 30000 })
      const ft = await page.$eval('#model-failed', (e) => e.textContent)
      g = await gapM(page)
      const barCol = await page.$eval('#model-prog .bar > i', (e) => getComputedStyle(e).backgroundColor)
      const okCol = await page.evaluate(() => { const i = document.createElement('i'); i.style.color = 'var(--ok)'; document.body.appendChild(i); const c = getComputedStyle(i).color; i.remove(); return c })
      rec(`模型：續傳後核對失敗 → 寫原因（SHA-256）、可重試、進度條不是「完成」的顏色（${tag}）；相鄰不相貼、內容不超出框`, /已下載/.test(have) && /續傳/.test(have) && /SHA-256/.test(ft)
        && barCol !== okCol && gapOk(g), `${ft.slice(0, 50)}｜${gapTxt(g)}`)
      await page.screenshot({ path: path.join(shots, `model-failed-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      // 重試 → 完成 → 不重開就變可用
      srvState.corrupt = false
      await page.click('#btn-model-retry')
      await page.waitForSelector('#model-preview')
      await page.click('#btn-model-go')
      await page.waitForSelector('#model-done', { timeout: 30000 })
      g = await gapM(page)
      rec(`模型：完成（${tag}）；相鄰不相貼`, fs.existsSync(path.join(dest, 'g2pw.onnx')) && gapOk(g), gapTxt(g))
      await page.screenshot({ path: path.join(shots, `model-done-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.click('#btn-model-close')
      await page.waitForSelector('#prepare-dialog .steps-plan')
      await page.waitForSelector('#btn-prepare-go:not([disabled])')
      const still = await page.$('#prepare-dialog #model-box')
      rec(`模型：完成後不用重開，「匯入並檢查」的「開始」變可用、提醒拿掉（${tag}）`, !still)
      await page.click('#prepare-dialog .actions .btn:not(.primary)')
      // 指定現有資料夾：錯誤 → 選資料夾（測試替身）→ 完成
      fs.rmSync(dest, { recursive: true, force: true })
      await page.reload(); await page.waitForSelector('#prepare-panel #model-box')
      await page.click('#prepare-panel #btn-model-folder')
      await page.waitForSelector('#folder-dialog #model-path')
      g = await gapM(page)
      rec(`模型：指定現有模型資料夾的對話框（${tag}）；相鄰不相貼`, gapOk(g), gapTxt(g))
      await page.screenshot({ path: path.join(shots, `model-folder-${vn}-${theme}.png`) })
      await page.fill('#model-path', halfDir)
      await page.click('#btn-use')
      await page.waitForSelector('#folder-msg.err')
      const fe = await page.$eval('#folder-msg', (e) => e.textContent)
      await page.screenshot({ path: path.join(shots, `model-folder-error-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.click('#btn-pick')
      await page.waitForSelector('#folder-msg.ok')
      const fo = await page.$eval('#folder-msg', (e) => e.textContent)
      g = await gapM(page)
      const cfg = JSON.parse(fs.readFileSync(path.join(mhome, 'config.json'), 'utf8'))
      rec(`模型：指定資料夾——缺必要檔寫原因；選資料夾 → 寫進設定、其他設定照舊（${tag}）；相鄰不相貼`, /缺/.test(fe) && /已設定/.test(fo) && cfg.g2pw_model && cfg.idle_seconds === 600 && gapOk(g),
        `${fe.slice(0, 40)}｜${fo.slice(0, 40)}`)
      await page.screenshot({ path: path.join(shots, `model-folder-done-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await page.click('#folder-dialog .actions .btn')
      await page.waitForFunction(() => !document.querySelector('#model-box'), null, { timeout: 10000 })
      rec(`模型：指定資料夾後不用重開就變可用（${tag}）`, true)
      await ctx.close()
    }
  }
  try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', mhome, '--shutdown'], { env: envM }) } catch (e) {}
  srv.close()
  // skill 1.1.0＋工具 1.1.1：下載按鈕灰掉並寫原因
  const S110 = arg('--skill-110', '')
  if (S110) {
    const h3 = path.join(TMP, 'home-skill110'); const s3 = path.join(TMP, 'shared-skill110')
    fs.mkdirSync(h3, { recursive: true }); fs.mkdirSync(s3, { recursive: true })
    const env3 = { ...env, TTS_POLYPHONE_SKILL: S110, TTS_POLYPHONE_PROOFREAD_HOME: h3, TTS_POLYPHONE_HOME: s3 }
    delete env3.TTS_POLYPHONE_G2PW_MODEL
    for (const [vn, vp, theme] of [['wide', VIEWS[0][1], 'dark'], ['narrow', VIEWS[1][1], 'light']]) {
      const { ctx, page } = await newPage(vp, theme)
      await page.goto(openUrl(vdir, env3, h3))
      await page.waitForSelector('#prepare-panel #model-box')
      const dis = await page.$eval('#btn-model-download', (e) => e.disabled)
      const rs = await page.$eval('#model-box', (e) => e.textContent)
      const g = await gapM(page)
      await page.locator('#model-box').scrollIntoViewIfNeeded()
      rec(`skill 1.1.0＋工具 1.1.1（${vn}・${theme}）：下載按鈕灰掉並寫「要先把 skill 更新到 1.1.1」；指定資料夾可按；相鄰不相貼`, dis && /1\.1\.1/.test(rs)
        && !(await page.$eval('#btn-model-folder', (e) => e.disabled)) && gapOk(g), gapTxt(g))
      await page.screenshot({ path: path.join(shots, `model-skill110-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(await page.evaluate(() => document.body.innerText))
      await ctx.close()
    }
    try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', h3, '--shutdown'], { env: env3 }) } catch (e) {}
  }
}
// ---- Azure（1.2.0，--azure-fixture）：設定 Azure（已有金鑰＋檢查失敗、更換、金鑰錯、儲存）、輸出 C 選 Azure 的預覽與費用、進度；寬窄 × 深淺各一輪
const AZFX = arg('--azure-fixture', '')
const FAKE = arg('--fake-azure', path.join(HERE, '..', '..', 'tests', 'azure', 'fake_azure.py'))
if (AZFX) {
  const { spawn } = await import('node:child_process')
  const K_OLD = 'OLDKEY0000aaaa1111bbbb2222cccc33'; const K_BAD = 'BADKEY0000aaaa1111bbbb2222cccc44'; const K_GOOD = 'GOODKEY000dddd4444eeee5555ffff66'
  const uf = path.join(TMP, 'fake-azure-url.txt')
  const fake = spawn(PY, ['-X', 'utf8', '-I', '-B', FAKE, '--key', K_GOOD, '--url-file', uf, '--delay', '0.15', '--defaults', '{"行":"ㄒㄧㄥˊ"}'], { stdio: 'ignore' })
  for (let i = 0; i < 100 && !fs.existsSync(uf); i++) await new Promise((r) => setTimeout(r, 100))
  const furl = fs.readFileSync(uf, 'utf8').trim()
  const core = path.join(SKILL, 'scripts', 'polyphone.py')
  const keyHit = (t) => [K_OLD, K_BAD, K_GOOD].some((k) => t.includes(k))
  let leak = false
  const gapA = async (page) => page.evaluate(() => {
    const bad = []; const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.position !== 'absolute' && s.position !== 'sticky' }
    const parents = new Set(); document.querySelectorAll('#azure-dialog > *, #azure-dialog .actions > *, #azure-dialog .form > *, #azure-dialog .opts > *, #azure-dialog .row > *, #azure-dialog .facts dd > *, #out-az > *, #out-az .row > *, #output-dialog > *, #output-dialog .form > *, #job-dialog > *, .prog > *, .actions > *').forEach((e) => parents.add(e.parentElement))
    parents.forEach((p) => { const k = Array.from(p.children).filter(vis); for (let i = 0; i < k.length; i++) for (let j = i + 1; j < k.length; j++) { const a = k[i].getBoundingClientRect(); const b = k[j].getBoundingClientRect(); const dx = Math.max(b.left - a.right, a.left - b.right); const dy = Math.max(b.top - a.bottom, a.top - b.bottom); if (dx < 2 && dy < 2) bad.push(`${p.id || p.className} > ${k[i].id || k[i].className}｜${k[j].id || k[j].className}`) } })
    const over = []; document.querySelectorAll('#azure-dialog *, #output-dialog *, #job-dialog *').forEach((e) => { if (e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).overflowX === 'visible' && e.clientWidth > 0 && !['PRE', 'SELECT', 'INPUT'].includes(e.tagName)) over.push(e.id || e.className || e.tagName) })
    return { bad: bad.slice(0, 6), n: bad.length, overflow: document.documentElement.scrollWidth - window.innerWidth, over: over.slice(0, 4) }
  })
  const okG = (g) => g.n === 0 && g.overflow <= 0 && !g.over.length
  const txtG = (g) => g.n ? g.bad.join('；') : (g.over.length ? 'overflow in ' + g.over.join(',') : `overflow ${g.overflow}`)
  for (const [vn, vp] of VIEWS) {
    for (const theme of ['dark', 'light']) {
      const tag = `${vn}・${theme}`
      const hA = path.join(TMP, `home-az-${vn}-${theme}`); const sA = path.join(TMP, `shared-az-${vn}-${theme}`)
      fs.mkdirSync(hA, { recursive: true }); fs.mkdirSync(sA, { recursive: true })
      const envA = { ...env, TTS_POLYPHONE_PROOFREAD_HOME: hA, TTS_POLYPHONE_HOME: sA, TTS_POLYPHONE_AZURE_ENDPOINT: furl, TTS_POLYPHONE_AZURE_BACKOFF: '0.05',
        TTS_POLYPHONE_AZURE_GAP: '0.05' }   // 1.2.1：F0 預設每次間隔 3.2 秒，畫面測試縮短（預覽仍顯示方案 F0）
      if (theme === 'light') envA.TTS_POLYPHONE_AZURE_FREE_CHARS = '1500'   // 淺色兩輪：把每月免費額度設小，看得到「接近／超過每月額度」的提醒
      delete envA.TTSPROOF_AZURE_DRYRUN; delete envA.AZURE_SPEECH_KEY
      const dir = path.join(TMP, 'work', `azure-${vn}-${theme}`); fs.mkdirSync(dir, { recursive: true })
      for (const n of ['fx-base.mp4', 'fx-base.srt']) fs.copyFileSync(path.join(AZFX, n), path.join(dir, n))
      execFileSync(PY, ['-X', 'utf8', '-I', '-B', core, 'media', 'import', path.join(dir, 'fx-base.mp4')], { env: envA })
      const rep = path.join(dir, '.tts-polyphone', 'media', 'fx-base', 'report'); fs.mkdirSync(rep, { recursive: true })
      fs.copyFileSync(path.join(AZFX, 'fx-base.detect.tsv'), path.join(rep, 'detect.tsv'))
      execFileSync(PY, ['-X', 'utf8', '-I', '-B', core, 'media', 'verify', path.join(dir, 'fx-base.mp4'), '--level', 'L3'], { env: envA })
      const preKey = theme === 'dark'      // 深色兩輪：先前用 set-azure-key 存了一把（會回 401 的）金鑰；淺色兩輪：還沒有金鑰
      if (preKey) {
        execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', `. '${path.join(SKILL, 'scripts', 'azure-key-store.ps1')}'; Save-TtsAzureKey -Key (ConvertTo-SecureString $env:TTS_T_K -AsPlainText -Force) -Region 'eastasia'`],
          { env: { ...envA, TTS_T_K: K_OLD } })
      }
      const { ctx, page } = await newPage(vp, theme)
      await page.goto(openUrl(dir, envA, hA))
      await page.waitForSelector('.cand')
      await page.click('#btn-azure')
      await page.waitForSelector('#azure-dialog h2')
      if (preKey) {
        await page.waitForSelector('#az-check-fail')
        const t = await page.$eval('#azure-dialog', (e) => e.innerText)
        const first = await page.$eval('#azure-dialog .actions', (e) => Array.from(e.querySelectorAll('button.primary')).map((b) => b.id).join(','))
        const g = await gapA(page)
        rec(`Azure 已設定＋檢查失敗（${tag}）：顯示已設定（區域、來源 DPAPI）、「檢查失敗」與原因、「更換」最明顯；不顯示金鑰；相鄰不相貼`, /已設定/.test(t) && /DPAPI/.test(t) && /eastasia/.test(t)
          && /檢查失敗/.test(t) && /401/.test(t) && first === 'az-change' && !keyHit(t) && okG(g), txtG(g))
        await page.screenshot({ path: path.join(shots, `azure-fail-${vn}-${theme}.png`), fullPage: vn === 'wide' })
        allText.push(t)
        await page.click('#az-change')
      }
      await page.waitForSelector('#az-key')
      const ac = await page.$eval('#az-key', (e) => [e.type, e.getAttribute('autocomplete')].join(','))
      let g = await gapA(page)
      let t = await page.$eval('#azure-dialog', (e) => e.innerText)
      rec(`Azure 設定畫面（${tag}）：金鑰是密碼欄、不自動完成；區域、預設聲音、存起來／只這次用、存法說明${preKey ? '、留空＝沿用已存的' : ''}；相鄰不相貼`, ac === 'password,off'
        && /存起來/.test(t) && /只這次用/.test(t) && /DPAPI/.test(t) && await page.$('#az-region') && await page.$('#az-voice') && okG(g), txtG(g))
      await page.screenshot({ path: path.join(shots, `azure-form-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(t)
      await page.fill('#az-key', K_BAD)
      await page.click('#az-save')
      await page.waitForSelector('#az-msg.err')
      t = await page.$eval('#azure-dialog', (e) => e.innerText)
      g = await gapA(page)
      rec(`Azure 金鑰錯（${tag}）：檢查不通過寫原因（401）、沒有儲存${preKey ? '（原本的金鑰沒有動）' : ''}；相鄰不相貼`, /沒有/.test(t) && /401/.test(t) && !keyHit(t) && okG(g), txtG(g))
      await page.screenshot({ path: path.join(shots, `azure-error-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(t)
      await page.fill('#az-key', K_GOOD)
      await page.click('#az-save')
      await page.waitForSelector('#az-status')
      await page.waitForSelector('#az-msg.ok')
      t = await page.$eval('#azure-dialog', (e) => e.innerText)
      g = await gapA(page)
      const keyVal = await page.evaluate(() => (document.getElementById('az-key') || {}).value || '')
      rec(`Azure 已儲存（${tag}）：「已儲存（來源：DPAPI）」、已設定、連線正常；輸入框已清空、不顯示金鑰；相鄰不相貼`, /已儲存（來源：DPAPI）/.test(t) && /已設定/.test(t)
        && !/檢查失敗/.test(t) && keyVal === '' && !keyHit(t) && okG(g), txtG(g))
      await page.screenshot({ path: path.join(shots, `azure-saved-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(t)
      await page.click('#az-close')
      await page.waitForSelector('#btn-output')
      await page.click('#btn-output')
      await page.waitForSelector('#output-dialog')
      await page.check('#output-dialog input[name="md"][value="c"]')
      await page.selectOption('#out-engine', 'azure')
      await page.waitForSelector('#out-az-line')
      t = await page.$eval('#output-dialog', (e) => e.innerText)
      g = await gapA(page)
      rec(`輸出 C 選 Azure（${tag}）：寫「Azure：已設定（區域、來源）」與設定按鈕、聲音清單；相鄰不相貼`, /Azure：已設定/.test(t) && await page.$('#out-az-setup') && okG(g), txtG(g))
      await page.screenshot({ path: path.join(shots, `azure-output-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(t)
      await page.click('#btn-preview')
      await page.waitForSelector('#pv-azure')
      await page.waitForSelector('#btn-run:not([disabled])')
      t = await page.$eval('#output-dialog', (e) => e.innerText)
      g = await gapA(page)
      rec(`預覽 C（Azure、${tag}）：請求次數、字數、預估費用（US$、估計）、金鑰來源；可以執行；相鄰不相貼`, /US\$/.test(t) && /估計/.test(t) && /次請求/.test(t) && /SSML/.test(t)
        && /Azure AI Speech/.test(t) && okG(g), txtG(g))
      const pace = await page.$eval('#pv-az-pace', (e) => e.textContent).catch(() => '')
      const quota = await page.$('#pv-az-quota')
      rec(`預覽 C（Azure、${tag}）：配速寫定價層（F0）、同時數、間隔、至少要多久；${theme === 'light' ? '額度設小時有「每月免費額度」提醒' : '額度足夠時沒有提醒'}`,
        /免費層（F0）/.test(pace) && /同時 1 個/.test(pace) && /至少約 \d+ 秒/.test(pace)
        && (theme === 'light' ? !!quota && /每月免費額度/.test(await quota.textContent()) && /(接近|已超過)每月額度/.test(await quota.textContent()) : !quota), pace)
      await page.locator('#pv-azure').scrollIntoViewIfNeeded()
      await page.screenshot({ path: path.join(shots, `azure-preview-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(t)
      await page.click('#btn-run')
      await page.waitForSelector('#job-az-prog', { timeout: 120000 })
      g = await gapA(page)
      const pt = await page.$eval('#job-az-prog', (e) => e.textContent)
      const cancel = await page.$('#btn-job-cancel')
      rec(`進度（Azure、${tag}）：Azure 合成 已完成／總數、取消按鈕；相鄰不相貼`, /Azure 合成 \d+／\d+/.test(pt) && cancel && okG(g), `${pt}｜${txtG(g)}`)
      await page.screenshot({ path: path.join(shots, `azure-progress-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      await page.waitForFunction(() => { const b = document.getElementById('btn-job-close'); return b && b.textContent === '關閉' }, null, { timeout: 600000 })
      t = await page.$eval('#job-dialog', (e) => e.innerText)
      g = await gapA(page)
      rec(`完成（Azure、${tag}）：exit 與說明、Azure 請求與費用、新增到 fixed/ 的檔；相鄰不相貼`, /exit [01]/.test(t) && /Azure：請求/.test(t) && /fx-base\.mp4/.test(t) && okG(g), `${t.slice(-120)}｜${txtG(g)}`)
      await page.screenshot({ path: path.join(shots, `azure-done-${vn}-${theme}.png`), fullPage: vn === 'wide' })
      allText.push(t)
      for (const p of fs.readdirSync(hA, { recursive: true })) {
        const f = path.join(hA, String(p))
        if (fs.statSync(f).isFile() && keyHit(fs.readFileSync(f, 'latin1') + fs.readFileSync(f, 'utf16le'))) leak = true
      }
      await ctx.close()
      try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', hA, '--shutdown'], { env: envA }) } catch (e) {}
    }
  }
  rec('Azure 畫面：畫面文字與工具資料夾（設定、進度、日誌）都沒有出現假金鑰', !leak && !keyHit(allText.join('\n')))
  fake.kill()
}
// ---- 1.2.2：點選不改變捲動位置。左側清單、右側明細各先捲到中段以下，逐一做每種點選與快捷鍵，前後差 ≤ 1 px；
// 上一處／下一處換到清單畫面外的項目時只做最小捲動（那一項完整可見、不回到頂端）；工具列對話框開關後兩邊不變；篩選是唯一的例外（回到頂端）。
// 寬窄 × 深淺各一輪。單句重合成用 Azure 測試模式（TTSPROOF_AZURE_DRYRUN：只產 SSML、不連網）。畫面高度調低，讓兩邊都捲得動。
{
  const SV = [['wide', { width: 1440, height: 640 }], ['narrow', { width: 390, height: 844 }]]
  const homeS = path.join(TMP, 'home-scroll'); fs.mkdirSync(homeS, { recursive: true })
  const envS = { ...env, TTSPROOF_AZURE_DRYRUN: '1' }
  const POS = () => {
    const L = document.querySelector('.list'); const M = document.getElementById('main')
    const its = Array.from(document.querySelectorAll('.list .it')); const s = document.querySelector('.list .it.sel')
    let selVis = false; let edge = null
    if (s) {
      const lr = L.getBoundingClientRect(); const r = s.getBoundingClientRect(); const t = lr.top + L.clientTop; const b = t + L.clientHeight
      selVis = r.top >= t - 0.5 && r.bottom <= b + 0.5; edge = Math.min(Math.abs(r.top - t), Math.abs(b - r.bottom))
    }
    return { l: L.scrollTop, m: M.scrollTop, lMax: L.scrollHeight - L.clientHeight, mMax: M.scrollHeight - M.clientHeight, sel: its.indexOf(s), selVis, edge, h1: (M.querySelector('h1') || {}).textContent || '', at: ((M.querySelector('.navs') || {}).textContent || '').replace(/^.*第 (\d+)／.*$/, '$1') }
  }
  // 把目標元素所在的容器捲到「目標貼近上緣、位置盡量往下」，另一邊捲到 60%；回傳目標中心點（之後用滑鼠點，不讓測試工具自己捲動）
  const PLACE = ([sel, nth, txt]) => {
    const all = Array.from(document.querySelectorAll(sel)).filter((e) => !txt || e.textContent.indexOf(txt) >= 0)
    const el = all[nth || 0]; if (!el) return null
    const L = document.querySelector('.list'); const M = document.getElementById('main')
    const C = el.closest('.list, #main'); const other = C === L ? M : L
    if (C) {
      const top = el.getBoundingClientRect().top - C.getBoundingClientRect().top + C.scrollTop
      C.scrollTop = Math.min(C.scrollHeight - C.clientHeight, Math.max(0, top - 60))
    } else M.scrollTop = Math.round((M.scrollHeight - M.clientHeight) * 0.6)
    for (const o of C ? [other] : [L]) o.scrollTop = Math.round((o.scrollHeight - o.clientHeight) * 0.6)
    const r = el.getBoundingClientRect()
    return { x: r.left + r.width / 2, y: r.top + Math.min(r.height / 2, 12) }
  }
  for (const [vn, vp] of SV) {
    for (const theme of ['dark', 'light']) {
      const tag = `${vn}・${theme}`
      const wd = path.join(TMP, 'work', `scroll-${vn}-${theme}`); fs.cpSync(FIX, wd, { recursive: true })
      const { ctx, page } = await newPage(vp, theme)
      await page.goto(openUrl(wd, envS, homeS))
      await page.waitForSelector('.cand')
      await page.waitForTimeout(200)
      const p0 = await page.evaluate(POS)
      rec(`捲動（${tag}）：左側清單與右側明細都捲得動（測試前提）`, p0.lMax > 120 && p0.mMax > 120, `清單可捲 ${p0.lMax}px、明細可捲 ${p0.mMax}px`)
      const settle = async () => { await page.waitForTimeout(250); await page.evaluate(() => { if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur() }) }
      // 做一個動作，量兩邊的捲動。how：click＝滑鼠點目標中心；key＝先把位置擺好再按鍵；step＝上一處／下一處（清單允許最小捲動）
      const act = async (name, o) => {
        if (o.pre) { await o.pre(); await settle() }
        const pt = await page.evaluate(PLACE, [o.sel, o.nth || 0, o.txt || ''])
        if (!pt) { rec(`捲動（${tag}）：${name}`, false, `找不到 ${o.sel}${o.txt ? '「' + o.txt + '」' : ''}`); return null }
        await page.waitForTimeout(80)
        const a = await page.evaluate(POS)
        if (o.key) await page.keyboard.press(o.key)
        else if (!o.noClick) { await page.mouse.click(pt.x, pt.y); if (o.type) await page.keyboard.type(o.type) }
        if (o.after) await o.after()
        await settle()
        const b = await page.evaluate(POS)
        const ovl = await page.evaluate(() => { const o = document.querySelector('.overlay'); return o ? o.innerText.slice(0, 60) : '' })
        const dl = Math.abs(b.l - a.l); const dm = Math.abs(b.m - a.m)
        const mOk = dm <= 1 || (b.mMax < a.m && b.m >= b.mMax - 1)   // 新內容比較短：停在最下方
        const lOk = o.step ? (dl <= 1 ? b.selVis || !a.selVis : (b.selVis && b.l > 0 && b.edge <= 6)) : dl <= 1
        const moved = o.changes ? b.at !== a.at : b.at === a.at   // 換項目的動作要換到別處；其他動作不得換項目
        rec(`捲動（${tag}）：${name} → 清單 ${o.step ? '不動或最小捲動' : '不動'}、明細不動`, a.m >= 30 && a.l >= 30 && mOk && lOk && moved && !ovl,
          `清單 ${a.l}→${b.l}、明細 ${a.m}→${b.m}（可捲 ${b.mMax}）${o.step ? `、選到第 ${b.sel + 1} 項${b.selVis ? '完整可見' : '看不到'}` : ''}${moved ? '' : o.changes ? '、沒有換項目' : '、不該換項目卻換了'}${ovl ? '、對話框沒關：' + ovl : ''}`)
        return { a, b }
      }
      await act('點第 2 個候選讀音', { sel: '.cand', nth: 1 })
      await act('數字鍵 1 選讀音', { sel: '.decide', key: '1' })
      if (await page.$('.repl .btn')) await act('點替換字「原字（不換）」', { sel: '.repl .btn', nth: 0 })
      await act('點「▶」播放', { sel: '#main .row .btn', txt: '▶' })
      await act('P 播放這句', { sel: '.decide', key: 'p' })
      await act('在備註欄打字', { sel: '.decide input[type="text"]', type: '備註測試' })
      await act('引擎改 Azure（工具列）', { sel: '.decide', noClick: true, after: async () => { await page.selectOption('select[aria-label="重合成的引擎"]', 'azure'); await page.waitForTimeout(400) } })
      await act('單句重合成', { sel: '#resynth', after: async () => { await page.waitForSelector('#main .ssml', { timeout: 10000 }) } })
      const voices = await page.$$eval('select[aria-label="聲音"] option', (es) => es.map((e) => [e.value, e.selected]))
      const v2 = (voices.find((v) => !v[1]) || voices[0])[0]
      await act('聲音改成另一個（工具列）', { sel: '.decide', noClick: true, after: async () => { await page.selectOption('select[aria-label="聲音"]', v2); await page.waitForTimeout(500) } })
      // 讀音標準改 moe-strict：素材沒有教育部資料 → 1.2.8 起跳出「教育部辭典」對話框（1.2.7 以前是說明，按「好」），按「關閉」關掉；
      // 有教育部資料時就是重新載入，再改回 common
      await act('讀音標準改 moe-strict（工具列；跳出教育部辭典時按「關閉」）', { sel: '.decide', noClick: true, after: async () => {
        await page.selectOption('#std', 'moe-strict'); await page.waitForTimeout(500)
        await page.waitForSelector('#moe-dialog .actions .btn', { timeout: 8000 }).catch(() => {})
        const moe = page.locator('#moe-dialog .actions .btn', { hasText: '關閉' })
        const ok = page.locator('.overlay .actions .btn', { hasText: '好' })
        if (await moe.count()) { await moe.first().click(); await page.waitForTimeout(200) }
        else if (await ok.count()) { await ok.first().click(); await page.waitForTimeout(200) }
        else { await page.selectOption('#std', 'common'); await page.waitForTimeout(500) }
      } })
      await act('按「✓ 確認」（換到下一處）', { sel: '.decide .btn.primary', changes: true })
      await act('C 確認（換到下一處）', { sel: '.decide', key: 'c', changes: true, pre: async () => page.keyboard.press('1') })
      await act('按「− 略過」（換到下一處）', { sel: '.decide .btn', txt: '略過', changes: true })
      await act('S 略過（換到下一處）', { sel: '.decide', key: 's', changes: true })
      await act('按「↷ 之後再看」（換到下一處）', { sel: '.decide .btn', txt: '之後再看', changes: true })
      await act('L 之後再看（換到下一處）', { sel: '.decide', key: 'l', changes: true })
      await act('按「← 上一處」', { sel: '.navs .btn', txt: '上一處', changes: true, step: true })
      if (await page.$('.decide .btn:has-text("清除決定")')) await act('按「清除決定」', { sel: '.decide .btn', txt: '清除決定' })
      await act('按「下一處 →」', { sel: '.navs .btn', txt: '下一處', changes: true, step: true })
      await act('K 上一處', { sel: '.navs', key: 'k', changes: true, step: true })
      await act('J 下一處', { sel: '.navs', key: 'j', changes: true, step: true })
      // 左側清單：點清單中段的一項 → 清單不動、明細保持位置
      const n = await page.$$eval('.list .it', (es) => es.length)
      await act('點左側清單中段的一項', { sel: '.list .it', nth: Math.floor(n * 0.6), changes: true })
      await act('點左側清單的另一項', { sel: '.list .it', nth: Math.floor(n * 0.6) + 1, changes: true })
      // 上一處／下一處換到清單畫面外：只捲到剛好看得到，不回到頂端（往下、往上各一次）
      // 先選一項（往下：選在清單下段、捲到它在畫面下方外；往上：選在上段、捲到它在畫面上方外），再按 J／K
      const hide = async (dir) => page.evaluate((d) => {
        const L = document.querySelector('.list'); const its = Array.from(L.querySelectorAll('.it')); const max = L.scrollHeight - L.clientHeight
        const top = (e) => e.getBoundingClientRect().top - L.getBoundingClientRect().top + L.scrollTop
        const i = d > 0 ? its.findIndex((e, k) => k < its.length - 1 && top(e) - L.clientHeight - 120 >= 40)
          : its.map((e, k) => k).filter((k) => k > 0 && top(its[k]) + its[k].offsetHeight + 120 <= max).pop()
        if (i === undefined || i < 0) return null
        its[i].click()
        const s = L.querySelector('.it.sel')
        L.scrollTop = d > 0 ? top(s) - L.clientHeight - 120 : top(s) + s.offsetHeight + 120
        return L.scrollTop
      }, dir)
      for (const [dir, key, label] of [[1, 'j', '下一處（J）換到清單下方畫面外'], [-1, 'k', '上一處（K）換到清單上方畫面外']]) {
        const before = await hide(dir); await page.waitForTimeout(150)
        const a = await page.evaluate(POS)
        await page.keyboard.press(key); await settle()
        const b = await page.evaluate(POS)
        rec(`捲動（${tag}）：${label} → 只捲到剛好看得到那一項（完整可見、貼齊邊緣）、沒有回到頂端；明細不動`,
          before !== null && !a.selVis && b.selVis && b.l > 0 && b.edge <= 6 && b.sel === a.sel + dir && Math.abs(b.m - a.m) <= 1 + (b.mMax < a.m ? a.m - b.mMax : 0),
          `清單 ${before}→${b.l}、第 ${a.sel + 1} 項→第 ${b.sel + 1} 項、離邊緣 ${b.edge === null ? '—' : b.edge.toFixed(1)}px；明細 ${a.m}→${b.m}`)
      }
      // 工具列：儲存、深淺、Azure…、匯入詞表… 開關之後，兩邊位置不變
      await act('工具列「儲存」', { sel: '.top .btn', txt: '儲存' })
      // 1.2.7：640 px 以下「深淺」收進「更多…」：先打開
      const more = async () => { if (await page.locator('#btn-more').isVisible()) { await page.click('#btn-more'); await page.waitForTimeout(150) } }
      await act('工具列「深淺」（切兩次）', { sel: '.top .btn', txt: '深淺', pre: more, after: async () => { await more(); await page.click('.top .btn:has-text("深淺")') } })
      await act('工具列「Azure…」開啟後關閉', { sel: '.top .btn', txt: 'Azure', after: async () => {
        await page.waitForSelector('.overlay .actions .btn'); await page.waitForTimeout(300)
        await page.locator('.overlay .actions .btn').filter({ hasText: /^(關閉|取消)$/ }).first().click(); await page.waitForTimeout(500)
      } })
      await act('工具列「匯入詞表…」開啟後取消', { sel: '.top .btn', txt: '匯入詞表', after: async () => {
        await page.waitForSelector('.overlay .actions .btn'); await page.waitForTimeout(300)
        await page.locator('.overlay .actions .btn').filter({ hasText: /^(取消（不寫入）|關閉)$/ }).first().click(); await page.waitForTimeout(500)
      } })
      // 篩選：唯一的例外（清單內容換了，可以回到頂端）；明細不動
      {
        await page.evaluate(PLACE, ['.decide', 0, ''])
        const a = await page.evaluate(POS)
        await page.click('.filters .btn:has-text("待確認")'); await settle()
        const b = await page.evaluate(POS)
        await page.click('.filters .btn:has-text("全部")'); await settle()
        rec(`捲動（${tag}）：篩選換成「待確認」→ 清單回到頂端（例外）、明細不動`, a.l > 0 && b.l === 0 && Math.abs(b.m - a.m) <= 1 + (b.mMax < a.m ? a.m - b.mMax : 0), `清單 ${a.l}→${b.l}、明細 ${a.m}→${b.m}`)
      }
      await page.screenshot({ path: path.join(shots, `scroll-${vn}-${theme}.png`) })
      allText.push(await page.evaluate(() => document.body.innerText))
      await ctx.close()
    }
  }
  try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', homeS, '--shutdown'], { env: envS }) } catch (e) {}
}
for (const theme of ['light', 'dark']) {
  const { ctx, page } = await newPage({ width: 1100, height: 700 }, theme)
  await page.goto(openUrl(null)); await page.waitForSelector('.card')
  const g = await page.evaluate(GAP_CHECK)
  rec(`首頁（${theme}）：相鄰元素不相貼`, g.n === 0 && g.overflow <= 0, g.bad.join('；'))
  await page.screenshot({ path: path.join(shots, `home-${theme}.png`) })
  allText.push(await page.evaluate(() => document.body.innerText))
  await ctx.close()
}
const tc = textCheck(allText.join('\n'))
rec('畫面文字：內部編號 0、本機路徑 0', !tc.ids.length && !tc.paths.length, JSON.stringify(tc).slice(0, 200))
rec('外部請求 0（只連本機服務）', external.length === 0, external.slice(0, 3).join(' '))
rec('CSP 違規 0', csp.length === 0, csp.slice(0, 2).join(' '))
rec('JavaScript 錯誤 0', jsErr.length === 0, jsErr.slice(0, 2).join(' '))
await browser.close()
execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', home, '--shutdown'], { env })
fs.writeFileSync(path.join(TMP, 'browser.json'), JSON.stringify(results, null, 1))
const f = results.filter((r) => !r.ok).length
console.log(`RESULT: ${results.length - f} PASS / ${f} FAIL；截圖在 ${shots}`)
process.exit(f ? 1 : 0)
