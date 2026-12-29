// 讀音校正 1.2.6：新畫面的瀏覽器實測（Playwright＋本機 Chrome，獨立的暫存設定），寬（1440）窄（390）× 深淺各一輪。
//   NODE_PATH="$(npm root -g)" node confirm_check.mjs --skill <tts-polyphone 1.2.3 版本目錄> --azure-fixture <Azure 素材> --tmp <暫存> [--chrome <chrome.exe>]
// 檢查：
// - 輸出對話框寫「套用已確認的讀音 N 處」與「還沒匯入詞表」的提示；預覽後照樣寫；相鄰元素不相貼、沒有橫向捲動
// - 匯入詞表：按「確定寫入」立刻變「寫入中…」、按鈕停用（連按不會再送）、完成顯示結果；原詞改成空白直接按 → 對話框裡寫原因（不靜默）
// - 匯出診斷資料：先顯示要存的內容、存成 zip 的內容和畫面相同；詳細記錄的開關與刪除
// - 前端錯誤、按鈕沒回應、服務連不上時先留著、連上後再送：都寫進服務的診斷記錄（標 client）
// 不連網（edge-tts、Azure 都不呼叫）；外部請求 0。
import { execFileSync } from 'node:child_process'
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const APP = path.join(HERE, '..', 'payload', 'app')
const require_ = createRequire(path.join(process.env.NODE_PATH || HERE, 'noop.js'))
const { chromium } = require_('playwright')
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d }
const SKILL = arg('--skill'); const AZFX = arg('--azure-fixture'); const TMP = arg('--tmp')
const CHROME = arg('--chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe')
const PY = process.env.PYTHON || 'python'
const core = path.join(SKILL, 'scripts', 'polyphone.py')
const results = []
function rec (name, ok, detail = '') { results.push({ name, ok: !!ok }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '：' + detail : '')) }

fs.rmSync(TMP, { recursive: true, force: true }); fs.mkdirSync(TMP, { recursive: true })
const shots = path.join(TMP, 'shots'); fs.mkdirSync(shots)
const env0 = { ...process.env, TTS_POLYPHONE_SKILL: SKILL, PYTHONDONTWRITEBYTECODE: '1' }
delete env0.AZURE_SPEECH_KEY; delete env0.TTSPROOF_AZURE_DRYRUN
const homes = []
process.on('exit', () => { for (const h of homes) { try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', h, '--shutdown'], { env: env0 }) } catch (e) {} } })

function prepare (tag) {
  const home = path.join(TMP, 'home-' + tag); const shared = path.join(TMP, 'shared-' + tag)
  fs.mkdirSync(home, { recursive: true }); fs.mkdirSync(shared, { recursive: true }); homes.push(home)
  const env = { ...env0, TTS_POLYPHONE_PROOFREAD_HOME: home, TTS_POLYPHONE_HOME: shared }
  const dir = path.join(TMP, 'work', 'v-' + tag); fs.mkdirSync(dir, { recursive: true })
  for (const n of ['fx-base.mp4', 'fx-base.srt']) fs.copyFileSync(path.join(AZFX, n), path.join(dir, n))
  execFileSync(PY, ['-X', 'utf8', '-I', '-B', core, 'media', 'import', path.join(dir, 'fx-base.mp4')], { env })
  const rep = path.join(dir, '.tts-polyphone', 'media', 'fx-base', 'report'); fs.mkdirSync(rep, { recursive: true })
  fs.copyFileSync(path.join(AZFX, 'fx-base.detect.tsv'), path.join(rep, 'detect.tsv'))
  execFileSync(PY, ['-X', 'utf8', '-I', '-B', core, 'media', 'verify', path.join(dir, 'fx-base.mp4'), '--level', 'L3'], { env })
  const uf = path.join(TMP, `url-${Date.now()}.txt`)
  execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', home, '--no-browser', '--url-file', uf, '--idle', '600', path.join(dir, 'fx-base.mp4')], { env })
  const url = fs.readFileSync(uf, 'utf8').split('\n').filter(Boolean)[0]; fs.rmSync(uf)
  return { home, shared, dir, url }
}
const GAP = (rootSel) => {
  const root = document.querySelector(rootSel) || document.body
  const bad = []
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.position !== 'absolute' && s.position !== 'sticky' && s.position !== 'fixed' }
  const parents = new Set([root, ...root.querySelectorAll('*')].filter((e) => e.children.length > 1 && !['TABLE', 'THEAD', 'TBODY', 'TR', 'SELECT', 'PRE', 'SPAN', 'LABEL', 'B', 'P', 'DD', 'DT', 'DL', 'TD', 'TH'].includes(e.tagName)))
  parents.forEach((p) => {
    const kids = Array.from(p.children).filter(vis)
    for (let i = 0; i < kids.length; i++) {
      for (let j = i + 1; j < kids.length; j++) {
        const a = kids[i].getBoundingClientRect(); const b = kids[j].getBoundingClientRect()
        const dx = Math.max(b.left - a.right, a.left - b.right); const dy = Math.max(b.top - a.bottom, a.top - b.bottom)
        if (dx < 2 && dy < 2) bad.push(`${p.id || p.className || p.tagName} > ${kids[i].id || kids[i].className || kids[i].tagName}｜${kids[j].id || kids[j].className || kids[j].tagName}`)
      }
    }
  })
  return { bad: bad.slice(0, 6), n: bad.length, overflow: document.documentElement.scrollWidth - window.innerWidth }
}
const diagLines = (home) => {
  const out = []
  const d = path.join(home, 'logs')
  for (const f of fs.existsSync(d) ? fs.readdirSync(d).filter((x) => x.startsWith('diag.log')) : []) {
    for (const ln of fs.readFileSync(path.join(d, f), 'utf8').split('\n').filter(Boolean)) { try { out.push(JSON.parse(ln)) } catch (e) {} }
  }
  return out
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const external = []
const VIEWS = [['wide', { width: 1440, height: 900 }], ['narrow', { width: 390, height: 844 }]]
for (const [vn, vp] of VIEWS) {
  for (const theme of ['dark', 'light']) {
    const tag = `${vn}-${theme}`; const T = `${vn}・${theme}`
    const P = prepare(tag)
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, acceptDownloads: true })
    await ctx.addInitScript((t) => { try { localStorage.setItem('ttsproof-theme', t) } catch (e) {} window.__ttsproofStuckMs = 1500 }, theme)
    const page = await ctx.newPage()
    page.on('request', (r) => { const u = r.url(); if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+\//.test(u) && !u.startsWith('data:') && !u.startsWith('blob:')) external.push(u) })
    await page.goto(P.url)
    await page.waitForSelector('.it')
    // 確認 4 處（走 API，同按「確認」）、之後再看 1 處
    await page.evaluate(async () => {
      const did = location.pathname.split('/').pop()
      const d = await (await fetch('/api/doc/' + did + '/data', { headers: { 'X-TPP': '1' } })).json()
      const decs = { 'fx-base@54': ['confirmed', 'ㄔㄤˊ', '常'], 'fx-base@39': ['confirmed', 'ㄔㄨㄥˊ', '蟲'], 'fx-base@12': ['confirmed', 'ㄏㄤˊ', ''], 'fx-base@51': ['confirmed', 'ㄏㄨㄟˇ', ''], 'fx-base@40': ['later', 'ㄧㄠ', ''] }
      const body = { base_rev: d.session.rev, decisions: Object.fromEntries(Object.entries(decs).map(([k, v]) => [k, { state: v[0], reading: v[1], repl: v[2] }])) }
      await fetch('/api/doc/' + did + '/session', { method: 'POST', headers: { 'X-TPP': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    })
    await page.reload(); await page.waitForSelector('.it')
    // ---- 輸出對話框：套用已確認的讀音 N 處＋還沒匯入的提示
    await page.click('#btn-output'); await page.waitForSelector('#out-confirmed')
    let t = await page.$eval('#out-confirmed', (e) => e.innerText)
    let imp = await page.$('#out-confirmed-imp')
    await page.click('#btn-preview'); await page.waitForSelector('#btn-run:not([disabled])', { timeout: 60000 })
    const t2 = await page.$eval('#out-confirmed', (e) => e.innerText)
    let g = await page.evaluate(GAP, '#output-dialog')
    await page.screenshot({ path: path.join(shots, `output-${tag}.png`) })
    rec(`輸出對話框（${T}）：寫「套用已確認的讀音 4 處」與還沒匯入詞表的提示；預覽後照樣寫（照舊 1 處）；不相貼、沒有橫向捲動`,
      /套用已確認的讀音 4 處/.test(t) && imp && /其中 4 處還沒匯入詞表/.test(t2) && /照舊/.test(t2) && g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : t2.slice(0, 80))
    await page.click('#output-dialog button:has-text("取消")')
    // ---- 匯入詞表：寫入中、防連按、結果
    await page.click('button:has-text("匯入詞表")'); await page.waitForSelector('#import-dialog table.grid')
    let sent = 0
    page.on('request', (r) => { if (r.url().endsWith('/import') && (r.postData() || '').includes('"dry_run":false')) sent++ })
    await page.click('#btn-import-go')
    const busyTxt = await page.$eval('#btn-import-go', (e) => [e.textContent, e.disabled]).catch(() => null)
    await page.click('#btn-import-go', { timeout: 500 }).catch(() => {})
    await page.waitForSelector('#import-dialog h2:has-text("匯入結果")', { timeout: 60000 })
    const res = await page.$eval('#import-dialog', (e) => ({ rows: e.querySelectorAll('tbody tr').length, btns: Array.from(e.querySelectorAll('button')).map((b) => b.textContent) }))
    g = await page.evaluate(GAP, '#import-dialog')
    await page.screenshot({ path: path.join(shots, `import-done-${tag}.png`) })
    rec(`匯入詞表（${T}）：按下立刻「寫入中…」並停用、連按只送一次；結果畫面有每列的結果、「復原這次匯入」「完成」（1.2.5 以前只剩標題）；不相貼`, busyTxt && busyTxt[0] === '寫入中…' && busyTxt[1] === true && sent === 1
      && res.rows >= 3 && res.btns.includes('復原這次匯入') && res.btns.includes('完成') && g.n === 0 && g.overflow <= 0, JSON.stringify({ busyTxt, sent, res, gap: g.bad }))
    await page.click('#import-dialog button:has-text("完成")', { timeout: 10000 })
    await page.waitForSelector('.it')
    await page.click('button:has-text("匯入詞表")'); await page.waitForSelector('#import-dialog table.grid')
    await page.locator('#import-dialog input[aria-label="原詞"]').first().fill('')
    await page.click('#btn-import-go')
    await page.waitForSelector('#imp-note', { timeout: 20000 })
    const note = await page.$eval('#imp-note', (e) => e.textContent)
    g = await page.evaluate(GAP, '#import-dialog')
    await page.screenshot({ path: path.join(shots, `import-err-${tag}.png`) })
    rec(`匯入詞表（${T}）：原詞改空白直接按「確定寫入」→ 對話框寫「沒有寫入」與原因；不相貼`, /沒有寫入/.test(note) && /格式不對/.test(note) && g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : note.slice(0, 60))
    await page.click('#import-dialog button:has-text("取消")')
    // ---- 前端錯誤、按鈕沒回應、連不上先留著
    await page.evaluate(() => { setTimeout(() => { throw new Error('cc-test-error') }, 0); Promise.reject(new Error('cc-test-reject')) })
    await page.evaluate(() => { const b = document.createElement('button'); b.id = 'cc-dummy'; b.type = 'button'; b.textContent = 'x'; b.style.cssText = 'position:fixed;left:0;bottom:0;opacity:0.01'; document.body.appendChild(b) })
    await page.waitForTimeout(300)
    await page.click('#cc-dummy')
    await page.waitForTimeout(2500)
    await page.route('**/api/client-log', (r) => r.abort())
    await page.evaluate(() => { setTimeout(() => { throw new Error('cc-offline-error') }, 0) })
    await page.waitForTimeout(800)
    const q = await page.evaluate(() => window.__ttsproofDiag())
    await page.unroute('**/api/client-log')
    await page.waitForTimeout(6500)
    const L = diagLines(P.home)
    const cl = L.filter((x) => x.src === 'client')
    rec(`前端回報（${T}）：錯誤、未處理的 rejection、按鈕約 10 秒（測試 1.5 秒）沒回應、連不上時留著（${q.queued} 筆）連上後再送：都在診斷記錄`,
      cl.some((x) => x.kind === 'client-error' && /cc-test-error/.test(x.text)) && cl.some((x) => x.kind === 'client-rejection' && /cc-test-reject/.test(x.text)) &&
      cl.some((x) => x.kind === 'client-stuck' && /cc-dummy/.test(x.where || '')) && q.queued >= 1 && cl.some((x) => x.kind === 'client-error' && /cc-offline-error/.test(x.text)),
      cl.map((x) => x.kind).join(','))
    // ---- 匯出診斷資料：先看內容、存成 zip、詳細記錄
    if (await page.locator('#btn-more').isVisible()) await page.click('#btn-more')     // 1.2.7：窄畫面收在「更多…」
    await page.click('#btn-diag'); await page.waitForSelector('#diag-dialog h2')
    await page.click('#diag-preview'); await page.waitForSelector('pre.diag-pv')
    const pvText = await page.$$eval('pre.diag-pv', (es) => es.map((e) => e.textContent))
    const [dl] = await Promise.all([page.waitForEvent('download'), page.click('#diag-save')])
    const zp = path.join(TMP, `diag-${tag}.zip`); await dl.saveAs(zp)
    const zbuf = fs.readFileSync(zp)
    g = await page.evaluate(GAP, '#diag-dialog')
    await page.screenshot({ path: path.join(shots, `diag-${tag}.png`) })
    rec(`匯出診斷資料（${T}）：先顯示內容（diag-info.json、diag.log）、存成 zip（PK 開頭、和預覽的大小相近）；不相貼、沒有橫向捲動`, pvText.length === 2 && /tool_version/.test(pvText[0]) &&
      zbuf.slice(0, 2).toString() === 'PK' && zbuf.length > 200 && g.n === 0 && g.overflow <= 0, g.n ? g.bad.join('；') : `${zbuf.length} bytes`)
    await page.click('#diag-detail-on'); await page.waitForTimeout(600)
    const on = fs.existsSync(path.join(P.home, 'config.json')) && JSON.parse(fs.readFileSync(path.join(P.home, 'config.json'), 'utf8')).diag_detail === true
    await page.click('#diag-detail-on'); await page.waitForTimeout(600)
    const delBtn = await page.$('#diag-detail-del')
    if (delBtn) { await delBtn.click(); await page.waitForTimeout(600) }
    const left = fs.existsSync(path.join(P.home, 'logs')) ? fs.readdirSync(path.join(P.home, 'logs')).filter((x) => x.startsWith('diag-detail')) : []
    rec(`詳細記錄（${T}）：打開寫進設定、關掉後可以刪除`, on && left.length === 0, JSON.stringify({ on, left }))
    await ctx.close()
  }
}
rec('外部請求 0', external.length === 0, external.slice(0, 3).join(', '))
await browser.close()
const fails = results.filter((r) => !r.ok)
console.log(`RESULT: ${results.length - fails.length} PASS / ${fails.length} FAIL`)
process.exit(fails.length ? 1 : 0)
