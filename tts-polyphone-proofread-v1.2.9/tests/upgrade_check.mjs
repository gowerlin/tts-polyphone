// 讀音校正 1.2.7：升級路徑、頂端與對話框的每個按鈕、背景工作的指示與完成通知（Playwright＋本機 Chrome，獨立的暫存設定，不碰使用者的瀏覽器）。
//   NODE_PATH="$(npm root -g)" node upgrade_check.mjs --tool-121 <讀音校正 1.2.1 目錄> --tool-125 <讀音校正 1.2.5 目錄> \
//       --skill-121 <tts-polyphone 1.2.1> --skill-122 <tts-polyphone 1.2.2> --skill <tts-polyphone 1.2.3> \
//       --fixture <make_fixture.py 的輸出（稿件＋音檔）> --azure-fixture <fx-base.mp4／.srt＋fx-base.detect.tsv> --tmp <暫存> [--chrome <chrome.exe>]
// 全部在暫存的工具資料夾（install.ps1 -TestRoot）與暫存共用區（TTS_POLYPHONE_HOME）裡；不連網（edge-tts、Azure 都不呼叫）。
// 一、升級路徑：同一個瀏覽器設定（快取、localStorage 一路沿用）依序裝 1.2.1 → 1.2.5 → 本版；舊版建立進度（兩份工作資料夾、已確認的處、
//     匯入過詞表、開過輸出 C 的預覽、A 輸出），舊版的分頁開著直接升級。升級後：進度還在、畫面與記錄的版號、靜態檔帶版號且不快取。
// 二、每個頂端按鈕與對話框按鈕都按過、確認有反應（請求送出、對話框開關、畫面改變、提示）：寬度 1920、1440、1280、1024、800、600，
//     顯示縮放 125%（1536 × 1.25）、150%（1280 × 1.5），深淺各一輪；頂端每一格完整可見、可點、不重疊、有間距、沒有橫向捲動、
//     下方內容與進度視窗不被頂端蓋住。第一輪另外把每個對話框裡的每個按鈕都按一次。
// 三、背景工作（TTSPROOF_TEST_JOB_SLEEP 讓工作變慢）：進度視窗開著時頂端照常可按、點到遮罩有提示、停用的按鈕寫原因；收到背景後頂端指示、
//     重新載入、首頁卡片、完成通知（長連線推送與斷線時的輪詢）、分頁標題、失敗、取消、分頁全關時完成、服務重新啟動後；記錄的進度行。
// 四、初始化某一步失敗、按鈕的動作丟例外、網頁與服務版號不同、吃到舊的 app.js：其他按鈕照常、畫面上方提示、寫進診斷記錄。
// 五、匯入詞表：寫入中 N／M 列、同一次匯入裡相同的列只跑一次；手動儲存的提示。
import { execFileSync, spawnSync } from 'node:child_process'
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const TOOL = path.join(HERE, '..')
const { chromium } = createRequire(path.join(process.env.NODE_PATH || HERE, 'noop.js'))('playwright')
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d }
const T121 = arg('--tool-121'); const T125 = arg('--tool-125')
const S121 = arg('--skill-121'); const S122 = arg('--skill-122'); const SKILL = arg('--skill')
const FIX = arg('--fixture'); const AZFX = arg('--azure-fixture'); const TMP = arg('--tmp')
const CHROME = arg('--chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe')
const PY = process.env.PYTHON || 'python'
const VER = fs.readFileSync(path.join(TOOL, 'payload', 'app', 'ttsproof_skill.py'), 'utf8').match(/^TOOL_VERSION = "([^"]+)"/m)[1]
const results = []
function rec (name, ok, detail = '') { results.push({ name, ok: !!ok }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '：' + detail : '')) }
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

fs.rmSync(TMP, { recursive: true, force: true }); fs.mkdirSync(TMP, { recursive: true })
const shared = path.join(TMP, 'shared'); fs.mkdirSync(shared)
const env0 = { ...process.env, TTS_POLYPHONE_HOME: shared, PYTHONDONTWRITEBYTECODE: '1' }
for (const k of ['AZURE_SPEECH_KEY', 'AZURE_SPEECH_REGION', 'TTSPROOF_AZURE_DRYRUN', 'TTS_POLYPHONE_PROOFREAD_HOME', 'TTSPROOF_TEST_JOB_SLEEP', 'TTSPROOF_TEST_JOB_FAIL']) delete env0[k]
const homes = []
function shutdown (home, app) { try { execFileSync(PY, ['-B', path.join(app, 'ttsproof_launcher.py'), '--home', home, '--shutdown'], { env: env0, timeout: 30000 }) } catch (e) {} }
process.on('exit', () => { for (const [h, a] of homes) shutdown(h, a) })

// ---------------------------------------------------------------- 素材
const work = path.join(TMP, 'work'); fs.mkdirSync(work)
const textDoc = path.join(work, 'lesson'); fs.cpSync(FIX, textDoc, { recursive: true })
const mediaDir = path.join(work, 'video'); fs.mkdirSync(mediaDir)
for (const n of ['fx-base.mp4', 'fx-base.srt']) fs.copyFileSync(path.join(AZFX, n), path.join(mediaDir, n))
function prepMedia (dir, skill) {
  const core = path.join(skill, 'scripts', 'polyphone.py')
  const env = { ...env0, TTS_POLYPHONE_SKILL: skill }
  execFileSync(PY, ['-X', 'utf8', '-I', '-B', core, 'media', 'import', path.join(dir, 'fx-base.mp4')], { env })
  const rep = path.join(dir, '.tts-polyphone', 'media', 'fx-base', 'report'); fs.mkdirSync(rep, { recursive: true })
  fs.copyFileSync(path.join(AZFX, 'fx-base.detect.tsv'), path.join(rep, 'detect.tsv'))
  execFileSync(PY, ['-X', 'utf8', '-I', '-B', core, 'media', 'verify', path.join(dir, 'fx-base.mp4'), '--level', 'L3'], { env })
}
prepMedia(mediaDir, S121)      // 舊版 skill 產生的 .tts-polyphone/（升級後沿用）

// ---------------------------------------------------------------- 安裝與開啟
const root = path.join(TMP, 'root'); const home = path.join(root, 'home'); const app = path.join(home, 'app')
function install (verDir, skill) {
  const r = spawnSync('pwsh', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', path.join(verDir, 'install.ps1'), '-TestRoot', root, '-Skill', skill],
    { env: env0, encoding: 'utf8', timeout: 180000 })
  return { code: r.status, out: (r.stdout || '') + (r.stderr || '') }
}
function openUrl (target, skill, extraEnv = {}, homeX = home, appX = app) {
  const uf = path.join(TMP, `url-${Date.now()}-${Math.random().toString(36).slice(2)}.txt`)
  execFileSync(PY, ['-B', path.join(appX, 'ttsproof_launcher.py'), '--home', homeX, '--no-browser', '--url-file', uf, '--idle', '600', ...(target ? [target] : ['--home-page'])],
    { env: { ...env0, TTS_POLYPHONE_SKILL: skill, ...extraEnv }, timeout: 60000 })
  const u = fs.readFileSync(uf, 'utf8').split('\n').filter(Boolean); fs.rmSync(uf)
  return u[0]
}
const diagLines = (h) => {
  const out = []; const d = path.join(h, 'logs')
  for (const f of fs.existsSync(d) ? fs.readdirSync(d).filter((x) => x.startsWith('diag.log')) : []) {
    for (const ln of fs.readFileSync(path.join(d, f), 'utf8').split('\n').filter(Boolean)) { try { out.push(JSON.parse(ln)) } catch (e) {} }
  }
  return out
}
const decisionsOf = (h) => {      // 每份的已確認處數（從進度檔數；只數狀態，不看內容）
  const out = {}; const d = path.join(h, 'state', 'docs')
  for (const id of fs.existsSync(d) ? fs.readdirSync(d) : []) {
    const p = path.join(d, id, 'session.json')
    if (fs.existsSync(p)) { const s = JSON.parse(fs.readFileSync(p, 'utf8')); out[id] = Object.values(s.decisions || {}).filter((x) => x.state === 'confirmed').length }
  }
  return out
}

const profile = path.join(TMP, 'profile')       // 同一個瀏覽器設定一路沿用（快取、localStorage）
let ctx = await chromium.launchPersistentContext(profile, { executablePath: CHROME, headless: true, viewport: { width: 1440, height: 900 } })
const pageErrors = []; const external = []
function watch (page, tag) {
  page.on('pageerror', (e) => pageErrors.push(tag + '：' + e.message))
  page.on('request', (r) => { const u = r.url(); if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+\//.test(u) && !u.startsWith('data:') && !u.startsWith('blob:')) external.push(u) })
  return page
}
async function confirmSome (page, n) {      // 選第一個候選讀音再確認（1／c）
  for (let i = 0; i < n; i++) {
    await page.keyboard.press('1'); await sleep(250); await page.keyboard.press('c'); await sleep(600)
  }
}
async function closeOverlays (page) { await page.evaluate(() => document.querySelectorAll('.overlay').forEach((o) => o.remove())) }

// ---- 1.2.1
homes.push([home, app])      // 中途出錯也要讓安裝版的服務結束
let r = install(T121, S121)
rec('升級路徑：裝 1.2.1', r.code === 0, 'exit ' + r.code)
let pText = watch(await ctx.newPage(), '1.2.1')
await pText.goto(openUrl(textDoc, S121)); await pText.waitForSelector('.top .brand')
await confirmSome(pText, 2)
await pText.locator('.top button', { hasText: '儲存' }).click(); await sleep(800)
await pText.locator('.top button', { hasText: '匯入詞表…' }).click()
await pText.waitForSelector('.overlay[aria-label="匯入詞表"] .actions')     // 1.2.5 以前的對話框沒有 id
const goOld = pText.locator('.overlay[aria-label="匯入詞表"] .actions .btn.primary').last()
await goOld.click(); await sleep(4000); await closeOverlays(pText)
let pMedia = watch(await ctx.newPage(), '1.2.1')
await pMedia.goto(openUrl(mediaDir, S121)); await pMedia.waitForSelector('.top .brand')
await confirmSome(pMedia, 1)
await pMedia.locator('.top button', { hasText: '儲存' }).click(); await sleep(800)
if (await pMedia.locator('#btn-output').count()) {
  await pMedia.click('#btn-output'); await pMedia.waitForSelector('#output-dialog')
  const c = pMedia.locator('#output-dialog input[name=md][value=c]')
  if (await c.count() && await c.isEnabled()) { await c.check(); await sleep(300); await pMedia.click('#btn-preview'); await sleep(5000) }
  await closeOverlays(pMedia)
}
const dec121 = decisionsOf(home)
rec('升級路徑：1.2.1 建立進度（兩份、已確認的處）', Object.keys(dec121).length === 2 && Object.values(dec121).every((n) => n >= 1), JSON.stringify(Object.values(dec121)))

// ---- 1.2.5（1.2.1 的分頁開著直接升級）
r = install(T125, S122)
rec('升級路徑：1.2.1 → 1.2.5（舊分頁開著）', r.code === 0, 'exit ' + r.code)
await pText.goto(openUrl(textDoc, S122)); await pText.waitForSelector('.top .brand')
await confirmSome(pText, 1)
await pText.locator('.top button', { hasText: '儲存' }).click(); await sleep(800)
await pMedia.goto(openUrl(mediaDir, S122)); await pMedia.waitForSelector('.top .brand')
if (await pMedia.locator('#btn-output').count()) {
  await pMedia.click('#btn-output'); await pMedia.waitForSelector('#output-dialog')
  await pMedia.click('#btn-preview'); await pMedia.waitForFunction(() => { const b = document.getElementById('btn-run'); return b && !b.disabled }, null, { timeout: 30000 }).catch(() => {})
  if (await pMedia.locator('#btn-run:not([disabled])').count()) { await pMedia.click('#btn-run'); await pMedia.waitForSelector('#job-dialog'); await sleep(3000) }
  await closeOverlays(pMedia)
}
const dec125 = decisionsOf(home)

// ---- 本版（1.2.5 的兩個分頁開著直接升級；同一個瀏覽器設定）
r = install(TOOL, SKILL)
rec('升級路徑：1.2.5 → ' + VER + '（舊分頁開著）', r.code === 0 && /已升級/.test(r.out), 'exit ' + r.code)
const vj = JSON.parse(fs.readFileSync(path.join(home, 'version.json'), 'utf8'))
rec('升級後 version.json 是 ' + VER, vj.version === VER)
await sleep(1500)
const oldBanner = await pMedia.evaluate(() => { const c = document.getElementById('conn'); return c ? c.className : '' })
rec('舊版的分頁：服務關閉時畫面上方寫原因（不是沒反應）', /warn|err/.test(oldBanner), oldBanner)
const staticRes = []
pText.on('response', (x) => { const u = new URL(x.url()); if (u.pathname.startsWith('/static/')) staticRes.push([u.pathname + u.search, x.status(), x.headers()['cache-control'] || '']) })
await pText.goto(openUrl(textDoc, SKILL)); await pText.waitForSelector('#ver')
await pMedia.goto(openUrl(mediaDir, SKILL)); await pMedia.waitForSelector('#ver')
rec('靜態檔的網址帶版號（吃不到舊版快取）、不快取（no-store）', staticRes.some((x) => x[0] === '/static/app.js?v=' + VER) && staticRes.some((x) => x[0] === '/static/app.css?v=' + VER) &&
  staticRes.every((x) => x[1] === 200 && /no-store/.test(x[2])), JSON.stringify(staticRes.slice(0, 4)))
const decNow = decisionsOf(home)
rec('升級後進度保留（每份已確認的處數不變）', JSON.stringify(decNow) === JSON.stringify(dec125), JSON.stringify(Object.values(decNow)))
const verTxt = await pText.locator('#ver').textContent()
rec('畫面頂端寫版號「' + VER + ' · skill …」', verTxt.startsWith(VER + ' · skill '), verTxt)
const alertsNow = await pText.evaluate(() => window.__ttsproofAlerts())
rec('升級後沒有初始化錯誤或版號不同的提示', alertsNow.length === 0, JSON.stringify(alertsNow))
const dl0 = diagLines(home)
rec('診斷記錄每一筆都帶版號 v', dl0.length > 0 && dl0.every((x) => typeof x.v === 'string'), dl0.length + ' 筆')

// ---------------------------------------------------------------- 二、每個按鈕（寬度 × 縮放 × 深淺）
const TOP_CHECK = () => {
  const top = document.querySelector('.shell > .top'); const bad = []
  const iw = window.innerWidth
  const vis = (e) => {
    const s = getComputedStyle(e); const r = e.getBoundingClientRect()
    const pop = e.parentElement && e.parentElement.classList.contains('more-menu') && getComputedStyle(e.parentElement).position === 'absolute'
    return s.display !== 'none' && s.display !== 'contents' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0 && !e.classList.contains('grow') && !pop
  }
  const sib = Array.from(top.querySelectorAll('.tg > *, .more-menu > *, .more > .more-tog')).filter(vis)
  const items = sib.concat(Array.from(top.querySelectorAll('.job-chip > span > *')).filter(vis))
  for (const e of items) {
    const r = e.getBoundingClientRect()
    if (r.left < -0.5 || r.right > iw + 0.5) bad.push('超出畫面：' + (e.id || e.className || e.tagName))
    if (e.scrollWidth > e.clientWidth + 1 && !e.classList.contains('title') && getComputedStyle(e).overflow === 'hidden') bad.push('被截掉：' + (e.id || e.className))
  }
  for (let i = 0; i < sib.length; i++) {
    for (let j = i + 1; j < sib.length; j++) {
      if (sib[i].contains(sib[j]) || sib[j].contains(sib[i])) continue
      const a = sib[i].getBoundingClientRect(); const b = sib[j].getBoundingClientRect()
      const dx = Math.max(b.left - a.right, a.left - b.right); const dy = Math.max(b.top - a.bottom, a.top - b.bottom)
      if (dx < 2 && dy < 2) bad.push('相貼或重疊：' + (sib[i].id || sib[i].className || sib[i].tagName) + '｜' + (sib[j].id || sib[j].className || sib[j].tagName))
    }
  }
  const tb = top.getBoundingClientRect(); const body = document.querySelector('.shell > .body').getBoundingClientRect()
  if (body.top < tb.bottom - 0.5) bad.push('下方內容被頂端蓋住')
  return { bad: bad.slice(0, 8), n: bad.length, overflow: document.documentElement.scrollWidth - iw, rows: new Set(items.map((e) => Math.round(e.getBoundingClientRect().top / 6))).size }
}
// 按一下，看 3 秒內有沒有反應：送出請求、畫面改變（對話框開關、文字、屬性）、提示
async function reacts (page, loc, name, reqs) {
  const n0 = reqs.length
  await page.evaluate(() => { window.__chg = 0; window.__mo = new MutationObserver(() => { window.__chg++ }); window.__mo.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true }) })
  let clicked = true
  await loc.click({ timeout: 4000 }).catch((e) => { clicked = false; console.log('  （' + name + ' 按不到：' + e.message.split('\n')[0] + '）') })
  await sleep(1200)
  const chg = await page.evaluate(() => { window.__mo.disconnect(); return window.__chg })
  return clicked && (reqs.length > n0 || chg > 0)
}
async function openMore (page) {
  const t = page.locator('#btn-more')
  if (await t.isVisible()) { await t.click(); await sleep(200) }
}
const VIEWS = [['1920', { width: 1920, height: 1080 }, 1], ['1440', { width: 1440, height: 900 }, 1], ['1280', { width: 1280, height: 800 }, 1], ['1024', { width: 1024, height: 768 }, 1],
  ['800', { width: 800, height: 900 }, 1], ['600', { width: 600, height: 900 }, 1], ['125%', { width: 1536, height: 816 }, 1.25], ['150%', { width: 1280, height: 680 }, 1.5]]
await ctx.close()
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
let deep = true
for (const [vn, vp, dsf] of VIEWS) {
  for (const theme of ['dark', 'light']) {
    const T = `${vn}・${theme}`
    const c2 = await browser.newContext({ viewport: vp, deviceScaleFactor: dsf })
    await c2.addInitScript((t) => { try { localStorage.setItem('ttsproof-theme', t) } catch (e) {} }, theme)
    const page = watch(await c2.newPage(), T)
    const reqs = []
    page.on('request', (x) => { const u = new URL(x.url()); if (u.pathname.startsWith('/api/') && !u.pathname.endsWith('/client-log')) reqs.push(x.method() + ' ' + u.pathname) })
    await page.goto(openUrl(mediaDir, SKILL)); await page.waitForSelector('#ver'); await sleep(600)
    const tc = await page.evaluate(TOP_CHECK)
    rec(`${T}：頂端每一格完整可見、不重疊、有間距、沒有橫向捲動、下方內容沒被蓋住（${tc.rows} 列）`, tc.n === 0 && tc.overflow <= 0, tc.bad.join('；') + (tc.overflow > 0 ? '；橫向捲動 ' + tc.overflow : ''))
    if (vn === '600') {
      const mv = await page.locator('#btn-more').isVisible(); const dv = await page.locator('#btn-diag').isVisible()
      rec(`${T}：窄畫面「匯出診斷資料…」「深淺」收進「更多…」`, mv && !dv)
      await page.click('#btn-more'); await sleep(200)
      const opened = await page.locator('#btn-diag').isVisible(); const exp = await page.getAttribute('#btn-more', 'aria-expanded')
      await page.keyboard.press('Escape'); await sleep(150)
      const closed = !(await page.locator('#btn-diag').isVisible())
      rec(`${T}：「更多…」打開（aria-expanded）、Esc 關閉`, opened && exp === 'true' && closed)
    }
    // 頂端：儲存
    const saveOk = await reacts(page, page.locator('#btn-save'), '儲存', reqs)
    const toastTxt = await page.locator('#toast').textContent().catch(() => '')
    rec(`${T}：「儲存」送出並顯示「✓ 已儲存」提示`, saveOk && reqs.some((x) => x.endsWith('/session')) && /已儲存/.test(toastTxt), toastTxt)
    // 頂端：對話框
    for (const [name, sel, dlg] of [['Azure…', '#btn-azure', '#azure-dialog'], ['匯入詞表…', '#btn-import', '#import-dialog'], ['輸出…', '#btn-output', '#output-dialog'], ['匯出診斷資料…', '#btn-diag', '#diag-dialog']]) {
      if (sel === '#btn-diag') await openMore(page)
      const ok = await reacts(page, page.locator(sel), name, reqs)
      const shown = await page.waitForSelector(dlg, { timeout: 8000 }).then(() => true, () => false)
      rec(`${T}：頂端「${name}」打開對話框`, ok && shown)
      if (shown && !deep) {
        const tcd = await page.evaluate((d) => { const e = document.querySelector(d); const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, w: innerWidth, ov: document.documentElement.scrollWidth - innerWidth } }, dlg)
        rec(`${T}：「${name}」對話框在畫面內、沒有橫向捲動`, tcd.l >= -0.5 && tcd.r <= tcd.w + 0.5 && tcd.ov <= 0)
      }
      if (shown && deep) {     // 第一輪：對話框裡的每個按鈕都按一次（每按一個就重新打開）
        const labels = await page.$$eval(dlg + ' button:not([disabled])', (bs) => bs.map((b) => b.textContent.trim()).filter(Boolean))
        let all = true; const miss = []
        for (const lb of labels) {
          await closeOverlays(page)
          if (sel === '#btn-diag') await openMore(page)
          await page.click(sel); await page.waitForSelector(dlg, { timeout: 8000 }).catch(() => {})
          await sleep(500)
          const b = page.locator(dlg + ' button:not([disabled])', { hasText: lb }).first()
          if (!(await b.count())) continue
          const ok2 = await reacts(page, b, name + '／' + lb, reqs)
          if (!ok2) { all = false; miss.push(lb) }
          await sleep(300)
        }
        rec(`${T}：「${name}」對話框裡的每個按鈕都有反應（${labels.length} 個）`, all && labels.length > 0, miss.join('、'))
      }
      await closeOverlays(page)
    }
    // 頂端：深淺、選單
    if (await page.locator('#btn-more').isVisible()) await openMore(page)
    const before = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
    await page.locator('.top button', { hasText: '深淺' }).click()
    const after = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
    if (await page.locator('#btn-more').isVisible()) await openMore(page)
    await page.locator('.top button', { hasText: '深淺' }).click()
    rec(`${T}：頂端「深淺」切換`, before !== after)
    const n0 = reqs.length
    await page.selectOption('#std', 'moe-strict').catch(() => {}); await sleep(1500)
    rec(`${T}：頂端「讀音標準」送出設定`, reqs.slice(n0).some((x) => x.endsWith('/settings')))
    await closeOverlays(page)
    await page.selectOption('#std', 'common').catch(() => {}); await sleep(1200); await closeOverlays(page)
    // 左側篩選
    const fl = await page.$$eval('.filters button', (bs) => bs.length)
    let fok = true
    for (let i = 0; i < fl; i++) {
      await page.locator('.filters button').nth(i).click(); await sleep(150)
      fok = fok && (await page.locator('.filters button').nth(i).getAttribute('aria-pressed')) === 'true'
    }
    await page.locator('.filters button').first().click()
    rec(`${T}：左側每個篩選按鈕都有反應（${fl} 個）`, fok && fl === 5)
    const al = await page.evaluate(() => window.__ttsproofAlerts())
    rec(`${T}：整輪沒有錯誤提示`, al.length === 0, JSON.stringify(al))
    deep = false
    await c2.close()
  }
}

// ---------------------------------------------------------------- 三、背景工作（另一個暫存工具資料夾，直接用本版的程式）
const APPV = path.join(TOOL, 'payload', 'app')
const jh = path.join(TMP, 'home-job'); fs.mkdirSync(jh); homes.push([jh, APPV])
const jmedia = path.join(work, 'video-job'); fs.mkdirSync(jmedia)
for (const n of ['fx-base.mp4', 'fx-base.srt']) fs.copyFileSync(path.join(AZFX, n), path.join(jmedia, n))
prepMedia(jmedia, SKILL)
const slowEnv = { TTSPROOF_TEST_JOB_SLEEP: '15', TTSPROOF_TEST_PROGRESS_S: '0' }
const jurl = () => openUrl(jmedia, SKILL, slowEnv, jh, APPV)
const jc = await browser.newContext({ viewport: { width: 1280, height: 800 } })
const jp = watch(await jc.newPage(), 'job')
const jreqs = []
jp.on('request', (x) => { const u = new URL(x.url()); if (u.pathname.startsWith('/api/')) jreqs.push([Date.now(), x.method() + ' ' + u.pathname]) })
await jp.goto(jurl()); await jp.waitForSelector('#ver')
async function startA (page) {
  await page.click('#btn-output'); await page.waitForSelector('#output-dialog')
  await page.locator('#output-dialog input[name=md][value=a]').check(); await sleep(200)
  // 停用的按鈕：寫原因
  const rb = await page.locator('#btn-run').boundingBox()
  await page.mouse.click(rb.x + rb.width / 2, rb.y + rb.height / 2); await sleep(300)
  const tt = await page.locator('#toast').textContent().catch(() => '')
  await page.click('#btn-preview')
  await page.waitForFunction(() => { const b = document.getElementById('btn-run'); return b && !b.disabled }, null, { timeout: 30000 })
  await page.click('#btn-run'); await page.waitForSelector('#job-dialog')
  return tt
}
const disTxt = await startA(jp)
rec('停用的按鈕（還沒預覽的「確定執行」）：按了寫出原因', /預覽/.test(disTxt), disTxt)
// 進度視窗開著：頂端照常可按
const hit = await jp.evaluate(() => { const b = document.getElementById('btn-save').getBoundingClientRect(); const e = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2); return e && e.id })
rec('進度視窗開著：頂端的按鈕沒有被遮罩蓋住', hit === 'btn-save', hit)
let n1 = jreqs.length
await jp.click('#btn-save'); await sleep(800)
rec('進度視窗開著：「儲存」照常存', jreqs.slice(n1).some((x) => x[1].endsWith('/session')))
await jp.click('#btn-output'); await sleep(300)
const busyTxt = await jp.locator('#toast').textContent()
rec('進度視窗開著：「輸出…」寫出原因（背景工作進行中、完成後再按）', /背景工作進行中/.test(busyTxt) && (await jp.locator('#output-dialog').count()) === 0, busyTxt)
await jp.click('#btn-azure'); const azOn = await jp.waitForSelector('#azure-dialog', { timeout: 8000 }).then(() => true, () => false)
await jp.locator('#azure-dialog .actions .btn').first().click(); await sleep(400)
rec('進度視窗開著：「Azure…」照常打開、關掉後進度視窗還在', azOn && (await jp.locator('#job-dialog').count()) === 1)
await jp.evaluate(() => { window.__closeBtn = document.getElementById('btn-job-close') }); await sleep(2500)
rec('進度視窗每秒更新時按鈕不換（按下去的那一刻不會剛好被換掉）', await jp.evaluate(() => document.getElementById('btn-job-close') === window.__closeBtn && document.body.contains(window.__closeBtn)))
const ovb = await jp.locator('#job-ov').boundingBox()
await jp.mouse.click(ovb.x + 8, ovb.y + ovb.height - 8); await sleep(400)
const blkTxt = await jp.locator('#toast').textContent()
rec('點到進度視窗外面（遮罩）：提示「在背景繼續」', /在背景繼續/.test(blkTxt), blkTxt)
const chip0 = await jp.locator('#job-chip-text').textContent().catch(() => '')
rec('工作中：頂端寫「… 進行中」', /進行中/.test(chip0), chip0)
await jp.click('#btn-job-close'); await sleep(300)
const chip1 = await jp.locator('#job-chip-text').textContent().catch(() => '')
rec('收到背景：頂端常駐「… 進行中〔看進度〕」', /進行中/.test(chip1) && await jp.locator('#btn-job').isVisible(), chip1)
await jp.reload(); await jp.waitForSelector('#ver'); await sleep(800)
const chip2 = await jp.locator('#job-chip-text').textContent().catch(() => '')
const t2 = await jp.locator('#toast').textContent().catch(() => '')
rec('重新載入：頂端照樣寫「進行中」並提示', /進行中/.test(chip2) && /背景工作進行中/.test(t2), chip2 + '｜' + t2)
const hp = watch(await jc.newPage(), 'home')
await hp.goto(openUrl(null, SKILL, slowEnv, jh, APPV)); await hp.waitForSelector('.card'); await sleep(500)
const card0 = await hp.locator('.card-job').first().textContent()
rec('首頁卡片：寫「… 進行中」', /進行中/.test(card0), card0)
// 分頁在背景時完成：標題加 ✓
await jp.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }); document.dispatchEvent(new Event('visibilitychange')) })
const tDone = Date.now()
await jp.waitForFunction(() => /已完成/.test((document.getElementById('job-chip-text') || {}).textContent || ''), null, { timeout: 60000 }).catch(() => {})
const chip3 = await jp.locator('#job-chip-text').textContent().catch(() => '')
const title3 = await jp.title()
rec('完成（長連線推送）：頂端「✓ … 已完成〔看結果〕」', /✓.*已完成/.test(chip3) && (await jp.locator('#btn-job').textContent()) === '看結果', chip3)
rec('完成時分頁在背景：分頁標題前加 ✓', title3.startsWith('✓ '), title3)
await sleep(1500)
rec('完成後自動重新讀進度（/data）', jreqs.some((x) => x[0] > tDone && x[1].endsWith('/data')))
await jp.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => false }); document.dispatchEvent(new Event('visibilitychange')) })
rec('切回分頁：標題恢復', !(await jp.title()).startsWith('✓'))
await hp.waitForFunction(() => /已完成/.test((document.querySelector('.card-job') || {}).textContent || ''), null, { timeout: 10000 }).catch(() => {})
const card1 = await hp.locator('.card-job').first().textContent().catch(() => '')
rec('首頁卡片：收到推送後寫「✓ … 已完成 HH:MM」', /✓.*已完成 \d\d:\d\d/.test(card1), card1)
await jp.click('#btn-job'); await jp.waitForSelector('#job-dialog'); await sleep(800)
await jp.click('#btn-job-close'); await sleep(500)
await hp.reload(); await hp.waitForSelector('.card'); await sleep(500)
const card2 = await hp.locator('.card-job').first().textContent().catch(() => '')
const chip4 = await jp.locator('#job-chip-text').count()
rec('看過結果：頂端與首頁不再寫「已完成」', card2 === '' && chip4 === 0, card2)
const dlj = diagLines(jh)
rec('記錄：長步驟的進度行 job-progress（只有數字）', dlj.some((x) => x.kind === 'job-progress' && typeof x.s === 'number' && typeof x.lines === 'number'))
// 長連線斷了：每 5 秒輪詢
const jp2 = watch(await jc.newPage(), 'job-nows')
await jp2.addInitScript(() => { window.WebSocket = function () { throw new Error('blocked for test') } })
await jp2.goto(jurl()); await jp2.waitForSelector('#ver')
await startA(jp2); await jp2.click('#btn-job-close'); await sleep(300)
await jp2.waitForFunction(() => /已完成/.test((document.getElementById('job-chip-text') || {}).textContent || ''), null, { timeout: 60000 }).catch(() => {})
rec('長連線連不上：每 5 秒問一次，照樣通知完成', /已完成/.test(await jp2.locator('#job-chip-text').textContent().catch(() => '')))
await jp2.close()
// 取消
await startA(jp); await sleep(500)
await jp.click('#btn-job-cancel'); await sleep(1500)
const cprog = await jp.locator('#job-prog').textContent().catch(() => '')
const ct = await jp.locator('#toast').textContent().catch(() => '')
rec('取消：進度視窗寫「已取消」、畫面下方提示「已取消」', /已取消/.test(cprog) && /已取消/.test(ct), cprog + '｜' + ct)
await jp.click('#btn-job-close'); await sleep(800)
// 分頁全關時完成，下次打開（服務也重新啟動過）
await startA(jp); await jp.click('#btn-job-close')
await jp.close(); await hp.close()
await sleep(22000)
shutdown(jh, APPV); await sleep(1500)
const hp2 = watch(await jc.newPage(), 'home2')
await hp2.goto(openUrl(null, SKILL, {}, jh, APPV)); await hp2.waitForSelector('.card'); await sleep(500)
const card3 = await hp2.locator('.card-job').first().textContent().catch(() => '')
rec('分頁全關時完成、服務也重新啟動過：首頁卡片寫「✓ … 已完成 HH:MM（打開這份看結果）」', /✓.*已完成 \d\d:\d\d/.test(card3), card3)
const jp3 = watch(await jc.newPage(), 'job3')
await jp3.goto(openUrl(jmedia, SKILL, {}, jh, APPV)); await jp3.waitForSelector('#ver'); await sleep(500)
const chip6 = await jp3.locator('#job-chip-text').textContent().catch(() => '')
rec('再打開那一份：頂端寫「✓ 上次的… 已在 HH:MM 完成〔看結果〕」', /上次的.*已在 \d\d:\d\d 完成/.test(chip6), chip6)
await jp3.click('#btn-job'); await jp3.waitForSelector('#job-dialog')
const last = await jp3.locator('#job-last').textContent().catch(() => '')
rec('按「看結果」：服務重新啟動過也寫出上次的結果', /上次的工作在/.test(last), last)
await jp3.click('#btn-job-close'); await sleep(500)
// 失敗
shutdown(jh, APPV); await sleep(1500)
await jp3.goto(openUrl(jmedia, SKILL, { TTSPROOF_TEST_JOB_SLEEP: '2', TTSPROOF_TEST_JOB_FAIL: '1' }, jh, APPV)); await jp3.waitForSelector('#ver')
await startA(jp3); await jp3.click('#btn-job-close')
await jp3.waitForFunction(() => /沒有完成/.test((document.getElementById('job-chip-text') || {}).textContent || ''), null, { timeout: 30000 }).catch(() => {})
const chip7 = await jp3.locator('#job-chip-text').textContent().catch(() => '')
const t7 = await jp3.locator('#toast').textContent().catch(() => '')
rec('失敗：頂端「✕ … 沒有完成〔看原因〕」並提示', /✕.*沒有完成/.test(chip7) && /沒有完成/.test(t7), chip7)

// ---------------------------------------------------------------- 四、初始化失敗、例外、版號不同、舊的 app.js
shutdown(jh, APPV); await sleep(1500)
const fc = await browser.newContext({ viewport: { width: 1280, height: 800 } })
await fc.addInitScript(() => { window.__ttsproofFail = ['azure-btn'] })
const fp = watch(await fc.newPage(), 'fault')
await fp.goto(openUrl(jmedia, SKILL, {}, jh, APPV)); await fp.waitForSelector('#ver'); await sleep(800)
const fa = await fp.evaluate(() => window.__ttsproofAlerts())
const faTxt = await fp.locator('#alerts').textContent().catch(() => '')
let nf = jreqs.length
const fpReq = []; fp.on('request', (x) => fpReq.push(new URL(x.url()).pathname))
await fp.click('#btn-save'); await sleep(800)
const importOk = await reacts(fp, fp.locator('#btn-import'), '匯入詞表…', fpReq)
rec('工具列的某一格建不起來：畫面上方寫出是哪一格，其他按鈕照常', fa.includes('init-azure-btn') && /Azure/.test(faTxt) && (await fp.locator('#btn-azure').count()) === 0 &&
  fpReq.some((x) => x.endsWith('/session')) && importOk, faTxt.slice(0, 80))
await closeOverlays(fp)
await fp.evaluate(() => { window.__realFetch = window.fetch; window.fetch = function () { throw new TypeError('test: fetch broken') } })
await fp.click('#btn-save'); await sleep(500)
await fp.evaluate(() => { window.fetch = window.__realFetch })
const ha = await fp.evaluate(() => window.__ttsproofAlerts())
rec('按鈕的動作丟例外：畫面上方寫出來（不靜默）', ha.some((k) => k.startsWith('handler-')), JSON.stringify(ha))
await sleep(6000)       // 前端回報每 5 秒送一次
const dlf = diagLines(jh)
rec('診斷記錄：初始化失敗（client-init，step）、按鈕例外（client-handler）都帶網頁程式的版號', dlf.some((x) => x.src === 'client' && x.kind === 'client-init' && x.step === 'azure-btn' && x.appv === VER) &&
  dlf.some((x) => x.src === 'client' && x.kind === 'client-handler' && x.appv === VER))
rec('診斷記錄：點到遮罩、停用的按鈕（client-blocked）', dlf.some((x) => x.kind === 'client-blocked'))
await fc.close()
// 網頁與服務的版號不同 → 提示重新整理
const vc = await browser.newContext({ viewport: { width: 1280, height: 800 } })
const vp_ = watch(await vc.newPage(), 'ver')
await vp_.route(/\/api\/doc\/[0-9a-f]{12}\/data$/, async (route) => { const resp = await route.fetch(); const j = await resp.json(); j.tool_version = '9.9.9'; await route.fulfill({ response: resp, json: j }) })
await vp_.goto(openUrl(jmedia, SKILL, {}, jh, APPV)); await vp_.waitForSelector('.top .brand'); await sleep(800)
const vtxt = await vp_.locator('#alerts').textContent().catch(() => '')
rec('網頁程式和服務的版號不同：畫面上方提示「請重新整理（Ctrl+F5）」', /9\.9\.9/.test(vtxt) && /Ctrl\+F5/.test(vtxt), vtxt.slice(0, 80))
await vp_.click('#btn-more').catch(() => {}); await vp_.click('#btn-diag'); await vp_.waitForSelector('#diag-ver')
const dv = await vp_.locator('#diag-ver').textContent()
rec('「匯出診斷資料…」寫兩邊的版號', dv.includes(VER) && /網頁程式/.test(dv), dv)
await vc.close()
// 吃到舊的 app.js（1.2.6 以前沒有版號）：服務記一筆 client-version
const oc = await browser.newContext({ viewport: { width: 1280, height: 800 } })
const op = watch(await oc.newPage(), 'oldjs')
const oldJs = fs.readFileSync(path.join(T125, 'payload', 'app', 'static', 'app.js'))
await op.route(/\/static\/app\.js/, (route) => route.fulfill({ status: 200, contentType: 'text/javascript; charset=utf-8', body: oldJs }))
await op.goto(openUrl(jmedia, SKILL, {}, jh, APPV)); await op.waitForSelector('.top .brand'); await sleep(1000)
const dlo = diagLines(jh)
rec('吃到舊的 app.js：服務的記錄寫「client-version」（網頁沒有帶版號）', dlo.some((x) => x.kind === 'client-version' && x.old === true))
await oc.close()

// ---------------------------------------------------------------- 五、匯入詞表：寫入中 N／M、相同的列只跑一次
const ic = await browser.newContext({ viewport: { width: 1280, height: 800 } })
const ip = watch(await ic.newPage(), 'import')
await ip.goto(openUrl(textDoc, SKILL, {}, jh, APPV)); await ip.waitForSelector('#ver')
await confirmSome(ip, 3)
await ip.click('#btn-save'); await sleep(600)
await ip.click('#btn-import'); await ip.waitForSelector('#btn-import-go')
const seen = []
await ip.evaluate(() => { window.__imp = []; new MutationObserver(() => { const e = document.getElementById('imp-busy'); if (e) window.__imp.push(e.textContent) }).observe(document.body, { subtree: true, childList: true, characterData: true }) })
await ip.click('#btn-import-go')
await ip.waitForFunction(() => /匯入結果/.test(document.querySelector('#import-dialog h2') ? document.querySelector('#import-dialog h2').textContent : ''), null, { timeout: 60000 }).catch(() => {})
seen.push(...await ip.evaluate(() => window.__imp))
rec('匯入詞表：寫入中顯示「寫入中 N／M 列」', seen.some((x) => /寫入中 \d+／\d+ 列/.test(x)), [...new Set(seen)].slice(0, 3).join('｜'))
const dup = await ip.evaluate(async () => {
  const id = location.pathname.split('/').pop()
  const h = { 'X-TPP': '1', 'Content-Type': 'application/json' }
  const d = await (await fetch('/api/doc/' + id + '/data', { headers: h })).json()
  const dry = await (await fetch('/api/doc/' + id + '/import', { method: 'POST', headers: h, body: JSON.stringify({ dry_run: true }) })).json()
  const one = dry.rows[0]
  const rows = [0, 1, 2, 3, 4, 5].map((i) => Object.assign({}, one, { id: one.id + '#' + i, on_conflict: 'replace' }))
  const t0 = performance.now()
  const res = await (await fetch('/api/doc/' + id + '/import', { method: 'POST', headers: h, body: JSON.stringify({ dry_run: false, rows: rows, base_rev: d.session.rev }) })).json()
  return { ms: Math.round(performance.now() - t0), st: res.results.map((x) => x.status), det: res.results.map((x) => x.detail) }
})
rec('匯入詞表：同一次匯入裡相同的列只跑一次（其餘寫「和同一次匯入的前一列相同」）', dup.st.length === 6 && dup.st.slice(1).every((s) => s === 'same') && dup.det.slice(1).every((x) => /前一列相同/.test(x)), JSON.stringify(dup.st) + ' ' + dup.ms + ' ms')
await ic.close()

rec('外部請求 0', external.length === 0, external.slice(0, 3).join(' '))
rec('頁面錯誤 0（pageerror）', pageErrors.length === 0, pageErrors.slice(0, 3).join('｜'))
await browser.close()
const nFail = results.filter((x) => !x.ok).length
console.log(`RESULT ${results.length - nFail}/${results.length}`)
process.exit(nFail ? 1 : 0)
