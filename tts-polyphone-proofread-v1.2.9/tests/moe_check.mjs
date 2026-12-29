// 讀音校正 1.2.8：教育部辭典（下載、確認畫面、進度、取消與續傳、用教育部索引重算、moe-strict 可選）的瀏覽器實測
//   NODE_PATH="$(npm root -g)" node moe_check.mjs --skill <tts-polyphone 1.2.6 版本目錄> --azure-fixture <Azure 素材> --tmp <暫存>
//       [--skill-old <tts-polyphone 1.2.5 以前的版本目錄>] [--chrome <chrome.exe>]
// Playwright＋本機 Chrome（獨立的暫存設定），寬（1440）窄（390）× 深淺各一輪；共用區 TTS_POLYPHONE_HOME 每輪一個暫存目錄。
// 教育部的網站換成本機的假網站（TTSPROOF_MOE_TEST 的 base_url；skill 只接受 127.0.0.1／localhost）：首頁、兩個下載頁、
// 兩個辭典 zip（裡面是用 openpyxl 做的小 xlsx；要 uv）、使用說明 PDF。不連教育部、不連網；瀏覽器的外部請求 0。
// 檢查：
// - 選 moe-strict 但沒有辭典 → 直接開「教育部辭典」對話框（不是只有錯誤訊息）；狀態、授權、審訂表只給連結
// - 確認畫面：來源、授權（原文連結）、出處（含版本編號）、檔名與大小、放哪裡、不得散布、審訂表「只供參考，請自行下載；工具不代為下載」
// - 按「同意並下載」才下載（之前假網站只被讀了網頁與 HEAD）；進度；取消 → 已下載的留著 → 再按會續傳（Range）；完成後自動建索引
// - 之前匯入的影片 → 「用教育部索引重算…」→ moe-strict 可以選、「教育部讀音」出現；首頁的「教育部辭典…」顯示已有
// - 相鄰元素不相貼、沒有橫向捲動（寬窄深淺）；畫面上沒有本機的完整路徑
// - API：沒看確認畫面就下載 → 409；--from 路徑不是完整路徑 → 400；skill 1.2.5 以前 → 不能下載（寫原因）
import { execFileSync } from 'node:child_process'
import { createRequire } from 'node:module'
import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const APP = path.join(HERE, '..', 'payload', 'app')
const require_ = createRequire(path.join(process.env.NODE_PATH || HERE, 'noop.js'))
const { chromium } = require_('playwright')
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d }
const SKILL = arg('--skill'); const AZFX = arg('--azure-fixture'); const TMP = arg('--tmp'); const OLD = arg('--skill-old', '')
const CHROME = arg('--chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe')
const PY = process.env.PYTHON || 'python'
const core = path.join(SKILL, 'scripts', 'polyphone.py')
const results = []
const conds = (o) => { const bad = Object.keys(o).filter((k) => !o[k]); return { ok: bad.length === 0, why: bad.join('、') } }
function recC (name, o, extra = '') { const c = conds(o); rec(name, c.ok, c.ok ? '' : '不成立：' + c.why + (extra ? '｜' + extra : '')) }
function rec (name, ok, detail = '') { results.push({ name, ok: !!ok }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '：' + detail : '')) }

fs.rmSync(TMP, { recursive: true, force: true }); fs.mkdirSync(TMP, { recursive: true })
const shots = path.join(TMP, 'shots'); fs.mkdirSync(shots)
const env0 = { ...process.env, TTS_POLYPHONE_SKILL: SKILL, PYTHONDONTWRITEBYTECODE: '1', NO_PROXY: '127.0.0.1,localhost', no_proxy: '127.0.0.1,localhost' }
delete env0.AZURE_SPEECH_KEY; delete env0.TTSPROOF_AZURE_DRYRUN; delete env0.HTTP_PROXY; delete env0.http_proxy
const homes = []
process.on('exit', () => { for (const h of homes) { try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', h, '--shutdown'], { env: env0 }) } catch (e) {} } })

// ---- 假的「國語辭典公眾授權網」（版本編號是測試用的，不是教育部真的版本）
const REV = '2015_20991231'; const CON = '2014_20991231'
const site = path.join(TMP, 'site'); fs.mkdirSync(path.join(site, 'download'), { recursive: true })
const gen = path.join(TMP, 'gen.py')
fs.writeFileSync(gen, [
  'import io, os, sys, zipfile, openpyxl',
  'site, rev, con = sys.argv[1:4]',
  "rows = {'revised': [('銀行', 'ㄧㄣˊ　ㄏㄤˊ'), ('行為', 'ㄒㄧㄥˊ　ㄨㄟˊ'), ('長大', 'ㄓㄤˇ　ㄉㄚˋ'), ('重要', 'ㄓㄨㄥˋ　ㄧㄠˋ')], 'concised': [('銀行', 'ㄧㄣˊ　ㄏㄤˊ')]}",
  "for kind, ver in (('revised', rev), ('concised', con)):",
  '    wb = openpyxl.Workbook(); ws = wb.active',
  "    ws.append(['字詞名', '字詞號', '注音一式', '變體類型', '變體注音', '釋義'])",
  "    for w, z in rows[kind]: ws.append([w, '1', z, '', '', '1.測試用的釋義'])",
  '    b = io.BytesIO(); wb.save(b)',
  "    with zipfile.ZipFile(os.path.join(site, 'download', 'dict_%s_%s.zip' % (kind, ver)), 'w', zipfile.ZIP_STORED) as z:",
  "        z.writestr('dict_%s_%s.xlsx' % (kind, ver), b.getvalue())",
  "        z.writestr('padding.bin', os.urandom(2 << 20))   # 大一點：進度與取消看得到",
  "pdf = b'%PDF-1.4\\n% fake usage\\n' + b'x' * 4000",
  "for n in ('reviseddict_10312.pdf', 'conciseddict_10312.pdf'): open(os.path.join(site, n), 'wb').write(pdf)",
  "open(os.path.join(site, 'index.html'), 'w', encoding='utf-8').write('<a href=\"reviseddict_10312.pdf\">pdf</a><a href=\"conciseddict_10312.pdf\">pdf</a>')",
  "open(os.path.join(site, 'dict_reviseddict_download.html'), 'w', encoding='utf-8').write('<a href=\"download/dict_revised_2015_20250627.zip\">舊</a><a href=\"download/dict_revised_%s.zip\">下載</a>' % rev)",
  "open(os.path.join(site, 'dict_concised_download.html'), 'w', encoding='utf-8').write('<a href=\"download/dict_concised_%s.zip\">下載</a>' % con)"].join('\n'), 'utf8')
execFileSync('uv', ['run', '--no-project', '--python', '3.12', '--with', 'openpyxl', 'python', '-X', 'utf8', '-I', '-B', gen, site, REV, CON], { env: env0, stdio: 'pipe' })
const hits = []; let trickle = 0
const srv = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, 'http://x').pathname).replace(/^\/respub\//, '')
  hits.push({ m: req.method, p: u, range: req.headers.range || null })
  const f = path.join(site, u)
  if (!u || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404, { 'Content-Length': 0 }); return res.end() }
  const data = fs.readFileSync(f); let start = 0
  const m = /^bytes=(\d+)-/.exec(req.headers.range || '')
  if (m && req.method === 'GET') {
    start = +m[1]
    res.writeHead(206, { 'Content-Range': `bytes ${start}-${data.length - 1}/${data.length}`, 'Content-Length': data.length - start, 'Accept-Ranges': 'bytes' })
  } else res.writeHead(200, { 'Content-Length': data.length, 'Accept-Ranges': 'bytes', 'Content-Type': u.endsWith('.html') ? 'text/html' : 'application/octet-stream' })
  if (req.method === 'HEAD') return res.end()
  const body = data.subarray(start)
  if (!trickle || !u.endsWith('.zip')) return res.end(body)
  let i = 0
  const tick = () => { if (res.destroyed) return; if (i >= body.length) return res.end(); res.write(body.subarray(i, i + 16384)); i += 16384; setTimeout(tick, trickle) }
  res.on('close', () => { i = body.length + 1 })
  tick()
})
await new Promise((r) => srv.listen(0, '127.0.0.1', r))
const BASE = `http://127.0.0.1:${srv.address().port}/respub/`
const zipGets = () => hits.filter((x) => x.m === 'GET' && x.p.endsWith('.zip'))

function prepare (tag, skill = SKILL) {
  const home = path.join(TMP, 'home-' + tag); const shared = path.join(TMP, 'shared-' + tag)
  fs.mkdirSync(home, { recursive: true }); fs.mkdirSync(shared, { recursive: true }); homes.push(home)
  const env = { ...env0, TTS_POLYPHONE_SKILL: skill, TTS_POLYPHONE_PROOFREAD_HOME: home, TTS_POLYPHONE_HOME: shared, TTSPROOF_MOE_TEST: JSON.stringify({ base_url: BASE, timeout: 10 }) }
  const dir = path.join(TMP, 'work', 'v-' + tag); fs.mkdirSync(dir, { recursive: true })
  for (const n of ['fx-base.mp4', 'fx-base.srt']) fs.copyFileSync(path.join(AZFX, n), path.join(dir, n))
  const sc = path.join(skill, 'scripts', 'polyphone.py')
  execFileSync(PY, ['-X', 'utf8', '-I', '-B', sc, 'media', 'import', path.join(dir, 'fx-base.mp4')], { env })
  const rep = path.join(dir, '.tts-polyphone', 'media', 'fx-base', 'report'); fs.mkdirSync(rep, { recursive: true })
  fs.copyFileSync(path.join(AZFX, 'fx-base.detect.tsv'), path.join(rep, 'detect.tsv'))     // 1.2.7 以前匯入的：detect 是 --moe none
  execFileSync(PY, ['-X', 'utf8', '-I', '-B', sc, 'media', 'verify', path.join(dir, 'fx-base.mp4'), '--level', 'L3'], { env })
  const uf = path.join(TMP, `url-${Date.now()}.txt`)
  execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', home, '--no-browser', '--url-file', uf, '--idle', '600', path.join(dir, 'fx-base.mp4')], { env })
  const url = fs.readFileSync(uf, 'utf8').split('\n').filter(Boolean)[0]; fs.rmSync(uf)
  return { home, shared, dir, url, rep }
}
const GAP = (rootSel) => {
  const root = document.querySelector(rootSel) || document.body
  const bad = []
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.position !== 'absolute' && s.position !== 'sticky' && s.position !== 'fixed' }
  const parents = new Set([root, ...root.querySelectorAll('*')].filter((e) => e.children.length > 1 && !['TABLE', 'THEAD', 'TBODY', 'TR', 'SELECT', 'PRE', 'SPAN', 'LABEL', 'B', 'P', 'DD', 'DT', 'DL', 'TD', 'TH', 'A'].includes(e.tagName)))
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
  const dlg = document.querySelector('.dialog')
  return { bad: bad.slice(0, 6), n: bad.length, overflow: document.documentElement.scrollWidth - window.innerWidth,
    dlgOverflow: dlg ? dlg.scrollWidth - dlg.clientWidth : 0 }
}
const gapOk = (g) => g.n === 0 && g.overflow <= 0 && g.dlgOverflow <= 0
const NOPATH = (txt) => !/(^|[^A-Za-z])[A-Za-z]:[\\/]|\\Users\\|(^|[^~])\/Users\//.test(txt)   // 家目錄底下寫成 ~/…（path_label），其他只留最後三層；http:// 不算
const api = (page, method, url, body) => page.evaluate(async ([m, u, b]) => {
  const r = await fetch(u, { method: m, headers: { 'X-TPP': '1', 'Content-Type': 'application/json' }, body: b === undefined ? undefined : JSON.stringify(b) })
  let d = null; try { d = await r.json() } catch (e) {}
  return { status: r.status, data: d }
}, [method, url, body])
async function moreOpen (page) {   // 窄畫面：「教育部辭典…」在「更多…」裡
  if (await page.isVisible('#btn-more')) { await page.click('#btn-more'); await page.waitForSelector('#more-menu #btn-moe', { state: 'visible' }) }   // 用選擇器點：工具列可能剛重畫
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const external = []
const VIEWS = [['wide', { width: 1440, height: 900 }], ['narrow', { width: 390, height: 844 }]]
let first = true
for (const [vn, vp] of VIEWS) {
  for (const theme of ['dark', 'light']) {
    const tag = `${vn}-${theme}`; const T = `${vn}・${theme}`
    const P = prepare(tag)
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1 })
    await ctx.addInitScript((t) => { try { localStorage.setItem('ttsproof-theme', t) } catch (e) {} }, theme)
    const page = await ctx.newPage()
    page.on('request', (r) => { const u = r.url(); if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+\//.test(u) && !u.startsWith('data:') && !u.startsWith('blob:')) external.push(u) })
    await page.goto(P.url)
    await page.waitForSelector('.it')
    const did = await page.evaluate(() => location.pathname.split('/').pop())
    const DOC = new URL('/d/' + did, P.url).href      // P.url 是一次性的登入網址：之後重新整理用這個
    // ---- 選 moe-strict（沒有辭典）→ 直接開對話框
    hits.length = 0
    await page.selectOption('#std', 'moe-strict')
    await page.waitForSelector('#moe-dialog #moe-status')
    let st = await page.$eval('#moe-dialog', (e) => e.innerText)
    const stdNow = await page.$eval('#std', (e) => e.value)
    let g = await page.evaluate(GAP, '#moe-dialog')
    await page.screenshot({ path: path.join(shots, `status-${tag}.png`) })
    recC(`選 moe-strict、沒有辭典（${T}）：開「教育部辭典」對話框（原因、還沒有、授權、審訂表只給連結）、讀音標準留在 common；不相貼`,
      { 原因: /沒有教育部資料/.test(st), 還沒有: /還沒有/.test(st), 授權: /BY-ND 3\.0 TW/.test(st), 審訂表: /請自行下載，工具不代為下載/.test(st), common: stdNow === 'common',
        連結: !!await page.$('#moe-review a[href*="web.archive.org"]'), 按鈕: !!await page.$('#btn-moe-download'), 不相貼: gapOk(g), 沒有完整路徑: NOPATH(st) }, g.bad.join('；'))
    // ---- 確認畫面：只讀網頁、不下載
    await page.click('#btn-moe-download')
    await page.waitForSelector('#moe-preview')
    const pv = await page.$eval('#moe-dialog', (e) => e.innerText)
    g = await page.evaluate(GAP, '#moe-dialog')
    await page.screenshot({ path: path.join(shots, `preview-${tag}.png`), fullPage: true })
    recC(`確認畫面（${T}）：來源、授權（原文連結）、出處含版本編號、4 個檔與大小、放哪裡、不得散布、審訂表只給連結；還沒下載資料檔；不相貼`,
      { 來源: /國語辭典公眾授權網/.test(pv), 出處: /中華民國教育部（Ministry of Education, R\.O\.C\.）。《重編國語辭典修訂本》（版本編號：2015_20991231）/.test(pv),
        修訂本: /dict_revised_2015_20991231\.zip/.test(pv), 簡編本: /dict_concised_2014_20991231\.zip/.test(pv), 使用說明: /使用說明：reviseddict_10312\.pdf/.test(pv),
        不得散布: /不得放進任何 repo/.test(pv), 審訂表: /工具不代為下載/.test(pv), 同意: /同意並下載/.test(pv), 原文連結: !!await page.$('#moe-preview a[href*="by-nd/3.0/tw/legalcode"]'),
        沒下載: !zipGets().length, 不相貼: gapOk(g), 沒有完整路徑: NOPATH(pv) }, g.bad.join('；') + JSON.stringify(zipGets()))
    if (first) {   // ---- 取消與續傳（寬・深這一輪）；API 的錯誤情境
      first = false
      let r = await api(page, 'POST', '/api/moe/preview', { from: 'relative/dir' })
      rec('API：--from 不是完整路徑 → 400', r.status === 400, r.status)
      trickle = 40
      await page.click('#btn-moe-go')
      await page.waitForSelector('#moe-prog')
      const t0 = Date.now()
      while (Date.now() - t0 < 30000) { const x = await page.$eval('#moe-bytes', (e) => e.textContent).catch(() => ''); if (/已下載 [1-9]/.test(x) && !/已下載 0\.0 MB/.test(x)) break; await page.waitForTimeout(200) }
      await page.screenshot({ path: path.join(shots, `progress-${tag}.png`) })
      g = await page.evaluate(GAP, '#moe-dialog')
      rec(`下載中（${T}）：進度條、已下載 bytes、取消與「在背景繼續」；不相貼`, await page.$('#btn-moe-cancel') && await page.$('#btn-moe-bg') && gapOk(g), g.bad.join('；'))
      await page.click('#btn-moe-cancel')
      await page.waitForSelector('#moe-cancelled', { timeout: 20000 })
      const cz = fs.existsSync(path.join(P.shared, 'moe', '.download')) ? fs.readdirSync(path.join(P.shared, 'moe', '.download')).filter((n) => n.endsWith('.part')) : []
      rec('取消：已下載的部分留著、還沒有索引', cz.length > 0 && !fs.existsSync(path.join(P.shared, 'moe', 'index.json')), cz.join('、'))
      trickle = 0
      r = await api(page, 'POST', '/api/moe/download', {})
      rec('API：沒看確認畫面就下載 → 409（need_preview）', r.status === 409 && r.data && r.data.error === 'need_preview', r.status)
      await page.click('#btn-moe-retry')
      await page.waitForSelector('#moe-preview')
      const pv2 = await page.$eval('#moe-files', (e) => e.innerText)
      rec('再按：確認畫面寫「已下載 …，會續傳」、按鈕「同意並繼續下載」', /會續傳/.test(pv2) && await page.$('#btn-moe-go:has-text("同意並繼續下載")'), pv2.slice(0, 80))
      hits.length = 0
    }
    await page.click('#btn-moe-go')
    await page.waitForSelector('#moe-done', { timeout: 180000 })
    const resumed = zipGets().some((x) => x.range)
    if (tag === 'wide-dark') rec('續傳：用 Range 從斷點接著下載', resumed, JSON.stringify(zipGets()))
    await page.waitForSelector('#btn-moe-redo', { timeout: 20000 })
    const dn = await page.$eval('#moe-dialog', (e) => e.innerText)
    g = await page.evaluate(GAP, '#moe-dialog')
    await page.screenshot({ path: path.join(shots, `done-${tag}.png`) })
    const raw = path.join(P.shared, 'moe', 'raw')
    rec(`完成（${T}）：索引建好（共用區 moe/index.json、raw/ 有 xlsx 與使用說明）、提示這份要重算、有「用教育部索引重算…」；不相貼`,
      /索引已建好/.test(dn) && /用教育部索引重算/.test(dn) && fs.existsSync(path.join(P.shared, 'moe', 'index.json'))
      && fs.existsSync(path.join(raw, `dict_revised_${REV}.xlsx`)) && fs.existsSync(path.join(raw, 'reviseddict_10312.pdf')) && gapOk(g) && NOPATH(dn), g.n ? g.bad.join('；') : dn.slice(0, 80))
    // ---- 用教育部索引重算 → moe-strict
    await page.click('#btn-moe-redo')
    await page.waitForSelector('#moe-redo-plan')
    const plan = await page.$eval('#moe-dialog', (e) => e.innerText)
    g = await page.evaluate(GAP, '#moe-dialog')
    await page.screenshot({ path: path.join(shots, `redo-${tag}.png`) })
    rec(`重算的確認畫面（${T}）：影片、索引版本、會寫什麼、影響（common 也參考教育部）、不跑 g2pW、不連網；不相貼`,
      /fx-base/.test(plan) && /2015_20991231/.test(plan) && /detect\.tsv/.test(plan) && /common 與 moe-strict/.test(plan) && /不重跑 g2pW/.test(plan) && gapOk(g) && NOPATH(plan), g.n ? g.bad.join('；') : plan.slice(0, 60))
    hits.length = 0
    await page.click('#btn-moe-redo-go')
    let jb = null
    for (let k = 0; k < 120; k++) { jb = await api(page, 'GET', '/api/doc/' + did + '/job'); if (jb.data && jb.data.job && jb.data.job.state !== 'running') break; await page.waitForTimeout(500) }
    const det = fs.readFileSync(path.join(P.rep, 'detect.tsv'), 'utf8')
    rec(`重算（${T}）：工作完成、detect.tsv 改成用教育部索引（# detect-moe index.json、列數不變）、沒有連網`,
      jb.data.job.state === 'done' && /# detect-moe index\.json/.test(det) && det.split('\n').filter((l) => l && !l.startsWith('#')).length === fs.readFileSync(path.join(AZFX, 'fx-base.detect.tsv'), 'utf8').split('\n').filter((l) => l && !l.startsWith('#')).length && !hits.length,
      jb.data.job.state + ' ' + (jb.data.job.error || ''))
    await page.keyboard.press('Escape').catch(() => {})
    await page.goto(DOC); await page.waitForSelector('.it')
    await page.selectOption('#std', 'moe-strict')
    await page.waitForFunction(() => { const s = document.querySelector('#std'); return s && s.value === 'moe-strict' && !document.querySelector('#moe-dialog') }, null, { timeout: 15000 }).catch(() => {})
    const after = await page.evaluate(() => ({ std: document.querySelector('#std').value, dlg: !!document.querySelector('#moe-dialog'), note: !!document.querySelector('#moe-note') }))
    const d2 = await api(page, 'GET', '/api/doc/' + did + '/data')
    const grades = JSON.stringify(d2.data.items.map((it) => it.candidates.map((c) => c.grade)))
    await page.screenshot({ path: path.join(shots, `strict-${tag}.png`) })
    rec(`moe-strict 可以選了（${T}）：設定成功、沒有對話框與提醒、資料標「教育部讀音」`, after.std === 'moe-strict' && !after.dlg && !after.note && d2.data.standard === 'moe-strict'
      && d2.data.moe.available === true && /教育部讀音/.test(grades), JSON.stringify(after))
    // ---- 工具列的「教育部辭典…」：狀態寫已有、這份 moe-strict 可以用
    await moreOpen(page)
    await page.click('#btn-moe')
    await page.waitForSelector('#moe-status')
    const st2 = await page.$eval('#moe-dialog', (e) => e.innerText)
    g = await page.evaluate(GAP, '#moe-dialog')
    await page.screenshot({ path: path.join(shots, `status-ready-${tag}.png`) })
    recC(`工具列「教育部辭典…」（${T}）：已有（版本、建立時間、位置 ~/…）、這份 moe-strict 可以用、「檢查新版本…」；不相貼`,
      { 已有: /已有：修訂本 2015_20991231、簡編本 2014_20991231/.test(st2), 可以用: /moe-strict 可以用/.test(st2), 檢查新版本: /檢查新版本/.test(st2), 不相貼: gapOk(g), 沒有完整路徑: NOPATH(st2) },
      g.bad.join('；') + ' ' + st2.replace(/\s+/g, ' ').slice(0, 300))
    hits.length = 0
    await page.click('#btn-moe-download')
    await page.waitForSelector('#moe-exists')
    rec(`檢查新版本（${T}）：已是最新、不下載`, !zipGets().length, JSON.stringify(zipGets()))
    await page.click('#moe-dialog button:has-text("關閉")')
    // ---- 首頁
    await page.goto(new URL('/', DOC).href)
    await page.waitForSelector('#btn-moe')
    await page.click('#btn-moe')
    await page.waitForSelector('#moe-status')
    const st3 = await page.$eval('#moe-dialog', (e) => e.innerText)
    g = await page.evaluate(GAP, '#moe-dialog')
    await page.screenshot({ path: path.join(shots, `home-${tag}.png`) })
    recC(`首頁「教育部辭典…」（${T}）：已有；不相貼`, { 已有: /已有：/.test(st3), 不相貼: gapOk(g) }, g.bad.join('；') + ' overflow ' + g.overflow + '/' + g.dlgOverflow)
    await ctx.close()
  }
}
// ---- 自己用瀏覽器下載的檔（--from）：API 走一次（選資料夾的視窗由 TTSPROOF_PICK_FOLDER 以外的情境另測）
{
  const P = prepare('from')
  const mine = path.join(TMP, 'mine'); fs.mkdirSync(mine)
  for (const n of [`download/dict_revised_${REV}.zip`, `download/dict_concised_${CON}.zip`, 'reviseddict_10312.pdf', 'conciseddict_10312.pdf']) fs.copyFileSync(path.join(site, n), path.join(mine, path.basename(n)))
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await ctx.newPage()
  await page.goto(P.url); await page.waitForSelector('.it')
  hits.length = 0
  let r = await api(page, 'POST', '/api/moe/preview', { from: mine })
  const pv = r.data && r.data.preview
  recC('自己下載的資料夾：確認畫面（local、4 個檔、不列本機路徑）、沒有連教育部網站', { 狀態: r.status === 200, local: !!(pv && pv.local), 檔數: !!(pv && pv.files.length === 4),
    不列網址: !!(pv && pv.files.every((f) => !f.url)), 沒連網: !hits.length, 位置: !!(pv && /^~\//.test(pv.from_label || '')) }, JSON.stringify(r.data).slice(0, 200))
  r = await api(page, 'POST', '/api/moe/download', {})
  let j = null
  for (let k = 0; k < 240; k++) { const x = await api(page, 'GET', '/api/moe'); j = x.data.job; if (j && j.state !== 'running') break; await page.waitForTimeout(500) }
  recC('自己下載的資料夾：核對、放好、建索引；沒有連網；使用者的資料夾不動', { 開始: r.status === 202, 完成: !!(j && j.state === 'done'), 索引: fs.existsSync(path.join(P.shared, 'moe', 'index.json')),
    沒連網: !hits.length, 資料夾不動: fs.readdirSync(mine).length === 4 }, j ? j.state + ' ' + (j.error || '') : '')
  await ctx.close()
}
// ---- skill 1.2.5 以前（沒有 moe download）：寫原因、不能按
if (OLD) {
  const P = prepare('old', OLD)
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await ctx.newPage()
  await page.goto(P.url); await page.waitForSelector('.it')
  await page.selectOption('#std', 'moe-strict')
  await page.waitForSelector('#moe-status')
  const t = await page.$eval('#moe-dialog', (e) => e.innerText)
  const dis = await page.$eval('#btn-moe-download', (e) => e.disabled)
  rec('skill 1.2.5 以前：對話框寫「要先把 tts-polyphone skill 更新到 1.2.6 以上」、下載按鈕停用', /1\.2\.6 以上/.test(t) && dis, t.slice(0, 80))
  await ctx.close()
}
await browser.close()
srv.close()
rec('瀏覽器沒有任何外部請求（教育部的網站只由服務連；這裡是本機假網站）', external.length === 0, external.slice(0, 3).join(' '))
const bad = results.filter((r) => !r.ok)
console.log(`\n${results.length - bad.length}／${results.length} PASS`)
process.exit(bad.length ? 1 : 0)
