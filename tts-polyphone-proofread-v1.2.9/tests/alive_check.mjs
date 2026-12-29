// 讀音校正 1.2.4：服務存活測試（Playwright＋本機 Chrome，獨立的暫存設定；服務用暫存的工具資料夾、作業系統挑的連接埠，不碰使用者的服務）。
//   NODE_PATH="$(npm root -g)" node alive_check.mjs --skill <tts-polyphone 版本目錄> --fixture <工作資料夾（稿件）> --tmp <暫存>
//       [--media-fixture <fx-base.mp4＋.srt 所在的素材目錄> --model <g2pW 模型目錄>] [--idle 20] [--app <payload/app 目錄>] [--chrome <chrome.exe>] [--only a,b]
// 閒置秒數用啟動器的 --idle 縮短（測試用，預設 180 秒；判斷邏輯與預設時相同）。--app 指到舊版的 payload/app 可以拿同一份情境重現舊版的行為。
// 情境（每個都從一個新的服務開始）：
//   fg      分頁開著、不操作：超過閒置秒數兩倍以上服務還在
//   frozen  分頁在背景、被凍結（CDP Page.setWebLifecycleState frozen＋Debugger.pause，分頁的 JavaScript 完全停住）：服務還在；解凍後連線還在、可以存檔
//   dialog  對話框開著、不操作：服務還在
//   job     長時間工作（匯入並檢查 L3）中把分頁凍結：工作中與做完之後服務都還在；另一份在工作中關掉分頁：做完之後約閒置秒數才結束
//   multi   兩份同時開、關掉其中一份：服務還在，另一份照常；服務在跑時再「傳送到」同一份與另一份：同一個服務（pid、連接埠不變），已開的分頁不必重連
//   close   全部關掉：約閒置秒數後結束
//   cancel  倒數中又有分頁連上：取消倒數；之後再關掉：約閒置秒數後結束
//   sleep   服務程序暫停（模擬電腦睡眠）超過閒置秒數再繼續：分頁開著就不結束
//   busy    服務連得上但沒有回應（假的服務）：啟動器說「正忙」，不刪 instance.json、不另起第二個服務
//   banner  服務被結束時畫面上方寫原因與「重新連線」；同一份開在兩個分頁時提醒（寬窄 × 深淺）
// 全程：外部請求 0、CSP 違規 0、JavaScript 錯誤 0、畫面文字沒有內部編號與本機路徑。
import { execFileSync, spawnSync } from 'node:child_process'
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d }
const APP = path.resolve(arg('--app', path.join(HERE, '..', 'payload', 'app')))
const { chromium } = createRequire(path.join(process.env.NODE_PATH || HERE, 'noop.js'))('playwright')
const SKILL = arg('--skill'); const FIX = arg('--fixture'); const TMP = arg('--tmp')
const MEDIA = arg('--media-fixture', ''); const MODEL = arg('--model', process.env.TTS_POLYPHONE_G2PW_MODEL || '')
const CHROME = arg('--chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe')
const IDLE = +arg('--idle', '20')
const ONLY = (arg('--only', '') || '').split(',').filter(Boolean)
const PY = process.env.PYTHON || 'python'
const LAUNCHER = path.join(APP, 'ttsproof_launcher.py')
const results = []
function rec (name, ok, detail = '') { results.push({ name, ok: !!ok, detail }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '：' + detail : '')) }
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const now = () => Date.now() / 1000
const f1 = (x) => (x === null || x === undefined) ? '—' : x.toFixed(1)
const want = (k) => !ONLY.length || ONLY.includes(k)

fs.rmSync(TMP, { recursive: true, force: true })
const home = path.join(TMP, 'home'); const shared = path.join(TMP, 'shared'); const shots = path.join(TMP, 'shots'); const work = path.join(TMP, 'work')
for (const d of [home, shared, shots, work]) fs.mkdirSync(d, { recursive: true })
for (const n of ['a', 'b', 'c']) fs.cpSync(FIX, path.join(work, n), { recursive: true })
if (MEDIA) {
  for (const n of ['m1', 'm2']) {
    fs.mkdirSync(path.join(work, n), { recursive: true })
    for (const f of ['fx-base.mp4', 'fx-base.srt']) fs.copyFileSync(path.join(MEDIA, f), path.join(work, n, f))
  }
}
const env = { ...process.env, TTS_POLYPHONE_HOME: shared, TTS_POLYPHONE_SKILL: SKILL, TTS_POLYPHONE_PROOFREAD_HOME: home, PYTHONDONTWRITEBYTECODE: '1' }
if (MODEL) env.TTS_POLYPHONE_G2PW_MODEL = MODEL
delete env.AZURE_SPEECH_KEY

// ---------------------------------------------------------------- 服務
function inst () { try { return JSON.parse(fs.readFileSync(path.join(home, 'state', 'instance.json'), 'utf8')) } catch (e) { return null } }
function pidAlive (pid) { if (!pid) return false; try { process.kill(pid, 0); return true } catch (e) { return e.code === 'EPERM' } }
function launch (targets) {
  const uf = path.join(TMP, `url-${Date.now()}.txt`)
  const p = spawnSync(PY, ['-B', LAUNCHER, '--home', home, '--no-browser', '--url-file', uf, '--idle', String(IDLE), ...(targets.length ? targets : ['--home-page'])], { env, encoding: 'utf8' })
  const urls = fs.existsSync(uf) ? fs.readFileSync(uf, 'utf8').split('\n').filter(Boolean) : []
  if (fs.existsSync(uf)) fs.rmSync(uf)
  return { code: p.status, urls, inst: inst() }
}
function shutdownSvc () { try { execFileSync(PY, ['-B', LAUNCHER, '--home', home, '--shutdown'], { env }) } catch (e) {} }
async function fresh () {   // 前一個情境的服務結束後再開新的
  const i = inst()
  shutdownSvc()
  if (i) for (let k = 0; k < 60 && pidAlive(i.pid); k++) await sleep(250)
}
async function watchGone (pid, sec) { // → 結束的時間（秒）或 null（這段時間內一直在）
  const t0 = now()
  while (now() - t0 < sec) { if (!pidAlive(pid)) return now(); await sleep(250) }
  return null
}
function killSvc (pid) {
  if (process.platform === 'win32') spawnSync('taskkill', ['/F', '/PID', String(pid)])
  else { try { process.kill(pid, 'SIGKILL') } catch (e) {} }
}
const SUSPEND_PY = `import ctypes, sys, time
pid, secs = int(sys.argv[1]), float(sys.argv[2])
if sys.platform == "win32":
    k = ctypes.windll.kernel32; nt = ctypes.windll.ntdll
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x0800, False, pid)
    if not h:
        sys.exit(3)
    nt.NtSuspendProcess(ctypes.c_void_p(h)); time.sleep(secs); nt.NtResumeProcess(ctypes.c_void_p(h)); k.CloseHandle(ctypes.c_void_p(h))
else:
    import os, signal
    os.kill(pid, signal.SIGSTOP); time.sleep(secs); os.kill(pid, signal.SIGCONT)
`
const suspendPy = path.join(TMP, 'suspend.py'); fs.writeFileSync(suspendPy, SUSPEND_PY)
function jobDone (did) { // 背景工作做完時服務把「匯入並檢查（完成）／（沒有完成）」寫進進度檔
  try {
    const s = JSON.parse(fs.readFileSync(path.join(home, 'state', 'docs', did, 'session.json'), 'utf8'))
    const x = (s.log || []).filter((l) => /^匯入並檢查（/.test(l.action || ''))
    return x.length ? x[x.length - 1].action : null
  } catch (e) { return null }
}

process.on('exit', () => { shutdownSvc() })

// ---------------------------------------------------------------- 瀏覽器
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const external = []; const csp = []; const jsErr = []; const allText = []
async function newCtx (vp = { width: 1440, height: 900 }, theme = 'dark') {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1 })
  await ctx.addInitScript((t) => { try { localStorage.setItem('ttsproof-theme', t) } catch (e) {} }, theme)
  return ctx
}
async function newPage (ctx) {
  const page = await ctx.newPage()
  page.__ws = 0
  page.on('websocket', () => { page.__ws++ })
  page.on('request', (r) => { const u = r.url(); if (!/^(http|ws):\/\/(127\.0\.0\.1|localhost):\d+\//.test(u) && !u.startsWith('data:')) external.push(u) })
  page.on('console', (m) => { if (/Content Security Policy/i.test(m.text())) csp.push(m.text()) })
  page.on('pageerror', (e) => { jsErr.push(String(e)); console.log('PAGEERROR ' + e) })
  return page
}
async function openDoc (ctx, url) {
  const page = await newPage(ctx)
  await page.goto(url)
  await page.waitForSelector('.cand, .media-note, .home h2, .msg', { timeout: 30000 })
  await waitLive(page, 5000)
  return page
}
async function liveState (page) { try { return await page.evaluate(() => window.__ttsproofLive ? window.__ttsproofLive() : null) } catch (e) { return null } }
async function waitLive (page, ms) { const t0 = Date.now(); while (Date.now() - t0 < ms) { const s = await liveState(page); if (s && s.open) return s; await sleep(100) } return liveState(page) }
function docId (page) { const m = page.url().match(/\/d\/([0-9a-f]{12})/); return m ? m[1] : null }
async function apiFetch (page, method, url, body) {
  return page.evaluate(async ([m, u, b]) => {
    const r = await fetch(u, { method: m, credentials: 'same-origin', headers: { 'X-TPP': '1', 'Content-Type': 'application/json' }, body: b === undefined ? undefined : JSON.stringify(b) })
    let j = null; try { j = await r.json() } catch (e) {}
    return { status: r.status, data: j }
  }, [method, url, body])
}
async function saveWorks (page) { // 選讀音 → 確認 → 自動存檔
  await page.click('.cand >> nth=0'); await page.click('.decide .btn.primary')
  try { await page.waitForFunction(() => /已儲存/.test(document.getElementById('save').textContent), null, { timeout: 10000 }); return true } catch (e) { return false }
}
// 凍結：CDP Page.setWebLifecycleState frozen（headless 的 Chrome 實測計時器照跑），再用 Debugger.pause 讓這個分頁的 JavaScript 完全停住
// （計時器、輪詢、重新連線都不會跑，比背景分頁的降頻更嚴格）；網路連線由瀏覽器維持。解凍＝Debugger.resume＋active。
async function freeze (page) {
  const c = await page.context().newCDPSession(page); const how = []
  await c.send('Emulation.setFocusEmulationEnabled', { enabled: false }).catch(() => {})
  try { await c.send('Page.setWebLifecycleState', { state: 'frozen' }); how.push('lifecycle frozen') } catch (e) { how.push('lifecycle 失敗：' + String(e.message || e).slice(0, 60)) }
  try { await c.send('Debugger.enable'); await c.send('Debugger.pause'); how.push('JavaScript 暫停') } catch (e) { how.push('暫停失敗：' + String(e.message || e).slice(0, 60)) }
  return { c, how: how.join('＋'), ok: how.length === 2 && !/失敗/.test(how.join('')) }
}
async function thaw (f) {
  await f.c.send('Debugger.resume').catch(() => {}); await f.c.send('Debugger.disable').catch(() => {})
  await f.c.send('Page.setWebLifecycleState', { state: 'active' }).catch(() => {}); await f.c.detach().catch(() => {})
}
const GAP = () => {
  const bar = document.getElementById('conn')
  if (!bar) return null
  const kids = Array.from(bar.children).filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 })
  const bad = []
  for (let i = 0; i < kids.length; i++) {
    for (let j = i + 1; j < kids.length; j++) {
      const a = kids[i].getBoundingClientRect(); const b = kids[j].getBoundingClientRect()
      const dx = Math.max(b.left - a.right, a.left - b.right); const dy = Math.max(b.top - a.bottom, a.top - b.bottom)
      if (dx < 2 && dy < 2) bad.push(`${kids[i].tagName}｜${kids[j].tagName}（dx ${dx.toFixed(1)}, dy ${dy.toFixed(1)}）`)
    }
  }
  const r = bar.getBoundingClientRect()
  return { bad, cls: bar.className, text: bar.innerText, inView: r.left >= 0 && r.right <= window.innerWidth && r.top >= 0, overflow: document.documentElement.scrollWidth - window.innerWidth,
    buttons: Array.from(bar.querySelectorAll('button')).map((b) => b.textContent) }
}
function textCheck (t) {
  const ids = t.match(/\b(T0\d{3}|D\d{3,4}|(?:PLAN|BUG)-\d+)\b/g) || []
  const paths = t.match(/(?<![A-Za-z])[A-Za-z]:[\\/][^\s」]+|\/Users\/[^\s]+|\\Users\\[^\s]+/g) || []
  return { ids, paths }
}
const HOLD = 2 * IDLE + 5     // 「服務還在」的觀察時間：閒置秒數的兩倍多

// ---------------------------------------------------------------- fg／frozen／dialog
if (want('fg') || want('frozen') || want('dialog')) {
  await fresh()
  let L = launch([path.join(work, 'a')]); let ctx = await newCtx(); let page = await openDoc(ctx, L.urls[0])
  const restart = async () => { await ctx.close(); await fresh(); L = launch([path.join(work, 'a')]); ctx = await newCtx(); page = await openDoc(ctx, L.urls[0]) }
  if (want('fg')) {
    const t0 = now(); const gone = await watchGone(L.inst.pid, HOLD)
    rec(`fg：分頁開著、不操作 ${HOLD} 秒（閒置 ${IDLE} 秒），服務還在`, gone === null, gone ? `開啟後 ${f1(gone - t0)} 秒服務就結束了` : `連線 ${JSON.stringify(await liveState(page))}`)
    if (gone) await restart()
  }
  if (want('frozen')) {
    await page.evaluate(() => { window.__tk = 0; setInterval(() => { window.__tk++ }, 1000) })
    const fr = await freeze(page)
    const t0 = now(); const gone = await watchGone(L.inst.pid, HOLD)
    await thaw(fr)
    const tk = await page.evaluate(() => window.__tk).catch(() => null)
    rec(`frozen：分頁凍結 ${HOLD} 秒（${fr.how}；凍結期間計時器跑了 ${tk} 次），服務還在`, gone === null && fr.ok && tk !== null && tk <= 2, gone ? `凍結後 ${f1(gone - t0)} 秒服務就結束了` : '')
    if (!gone) {
      const st = await waitLive(page, 5000)
      rec('frozen：解凍後連線還在、可以存檔', st && st.open && await saveWorks(page), JSON.stringify(st))
    } else await restart()
  }
  if (want('dialog')) {
    await page.click('button:has-text("匯入詞表")'); await page.waitForSelector('.overlay .dialog')
    const t0 = now(); const gone = await watchGone(L.inst.pid, HOLD)
    rec(`dialog：對話框開著、不操作 ${HOLD} 秒，服務還在`, gone === null, gone ? `開對話框後 ${f1(gone - t0)} 秒服務就結束了` : '')
    if (!gone) await page.click('button:has-text("取消")')
  }
  allText.push(await page.evaluate(() => document.body.innerText).catch(() => ''))
  await ctx.close()
}

// ---------------------------------------------------------------- job
if (want('job') && MEDIA) {
  await fresh()
  const L = launch([path.join(work, 'm1'), path.join(work, 'm2')])
  const pid = L.inst.pid
  const ctx1 = await newCtx(); const p1 = await openDoc(ctx1, L.urls[0]); const d1 = docId(p1)
  const r1 = await apiFetch(p1, 'POST', `/api/doc/${d1}/prepare`, { dry_run: false, level: 'L3' })
  const frz = await freeze(p1); const fr = frz.how
  const t0 = now(); let end = null; let goneDuring = null
  while (now() - t0 < 900) {
    if (jobDone(d1)) { end = now(); break }
    if (!pidAlive(pid)) { goneDuring = now(); break }
    await sleep(500)
  }
  rec(`job：工作在跑時分頁凍結（${fr}），工作做完前服務沒有結束`, r1.status === 202 && end !== null && goneDuring === null,
    `開始 ${r1.status}；${end ? `工作 ${f1(end - t0)} 秒做完（${jobDone(d1)}）` : goneDuring ? `工作沒做完服務就結束（${f1(goneDuring - t0)} 秒）` : '逾時'}`)
  let gone = end ? await watchGone(pid, HOLD) : 'skip'
  rec(`job：工作做完後分頁還開著（凍結），${HOLD} 秒服務還在`, gone === null, gone === 'skip' ? '前一項沒過' : gone ? `做完後 ${f1(gone - end)} 秒服務就結束了` : '')
  await thaw(frz)
  if (gone === null) {
    const st = await waitLive(p1, 5000)
    const j = await apiFetch(p1, 'GET', `/api/doc/${d1}/job`)
    rec('job：解凍後連線還在、看得到工作結果', st && st.open && j.status === 200 && j.data && j.data.job && j.data.job.state !== 'running', `${JSON.stringify(st)}；${j.data && j.data.job && j.data.job.state}`)
  }
  // 另一份：工作中把分頁都關掉 → 做完之後才開始倒數（前面的服務若已結束，這裡會啟動一個新的）
  await ctx1.close()
  const L2 = launch([path.join(work, 'm2')]); const pid2 = L2.inst.pid
  const ctx2 = await newCtx(); const p2 = await openDoc(ctx2, L2.urls[0]); const d2 = docId(p2)
  const r2 = await apiFetch(p2, 'POST', `/api/doc/${d2}/prepare`, { dry_run: false, level: 'L3' })
  await ctx2.close()
  const t1 = now(); let end2 = null; let gone2 = null
  while (now() - t1 < 900) {
    if (jobDone(d2)) { end2 = now(); break }
    if (!pidAlive(pid2)) { gone2 = now(); break }
    await sleep(250)
  }
  rec('job：工作中把分頁都關掉，工作做完前服務沒有結束', r2.status === 202 && end2 !== null, end2 ? `工作 ${f1(end2 - t1)} 秒做完（${jobDone(d2)}）` : gone2 ? `分頁關掉後 ${f1(gone2 - t1)} 秒服務就結束，工作沒做完` : '逾時')
  if (end2) {
    gone = await watchGone(pid2, IDLE + 15)
    const dt = gone ? gone - end2 : null
    rec(`job：做完之後約閒置秒數（${IDLE}）才結束`, dt !== null && dt >= IDLE - 1 && dt <= IDLE + 5, `做完後 ${f1(dt)} 秒結束`)
  }
}

// ---------------------------------------------------------------- multi／close
if (want('multi') || want('close')) {
  await fresh()
  const L = launch([path.join(work, 'a'), path.join(work, 'b')])
  const pid = L.inst.pid; const port = L.inst.port
  const ca = await newCtx(); const pa = await openDoc(ca, L.urls[0])
  const cb = await newCtx(); const pb = await openDoc(cb, L.urls[1])
  const wsB = pb.__ws; const stB0 = await liveState(pb)
  // 服務在跑時再「傳送到」同一份與另一份
  const L2 = launch([path.join(work, 'a'), path.join(work, 'c')])
  const samePort = L2.urls.every((u) => new URL(u).port === String(port))
  rec('multi：服務在跑時再啟動（同一份＋另一份）→ 同一個服務（pid、連接埠不變）、兩份都給了網址', L2.code === 0 && L2.inst && L2.inst.pid === pid && L2.inst.port === port && samePort && L2.urls.length === 2,
    `pid ${L2.inst && L2.inst.pid === pid ? '同' : '不同'}、連接埠 ${samePort ? '同' : '不同'}、網址 ${L2.urls.length}`)
  const cc = await newCtx(); const pc = await openDoc(cc, L2.urls[1])
  const ca2 = await newCtx(); const pa2 = await openDoc(ca2, L2.urls[0])
  const stB1 = await liveState(pb)
  rec('multi：再啟動不影響已開的分頁（不必重連）', pb.__ws === wsB && stB1 && stB1.open && stB1.opened === (stB0 && stB0.opened), `B 的連線次數 ${stB0 && stB0.opened}→${stB1 && stB1.opened}`)
  const stA2 = await liveState(pa2)
  rec('multi：同一份開在兩個分頁時，兩邊都提醒「也開在別的分頁」', stA2 && stA2.tabs === 2 && /也開在別的分頁/.test(await pa.evaluate(() => (document.getElementById('conn') || {}).innerText || '')), JSON.stringify(stA2))
  await ca.close(); await ca2.close()
  const t0 = now(); const gone = await watchGone(pid, HOLD)
  const sb = gone ? null : await liveState(pb); const sc = gone ? null : await liveState(pc)
  rec(`multi：關掉其中一份（兩個分頁），${HOLD} 秒服務還在；另外兩份照常連著、可以存檔`, gone === null && sb && sb.open && sc && sc.open && await saveWorks(pb),
    gone ? `關掉後 ${f1(gone - t0)} 秒服務就結束了` : `B ${JSON.stringify(sb)}；C ${JSON.stringify(sc)}`)
  allText.push(await pb.evaluate(() => document.body.innerText).catch(() => ''))
  if (want('close') && pidAlive(pid)) {
    await cb.close(); await cc.close()
    const t1 = now(); const g = await watchGone(pid, IDLE + 15)
    const dt = g ? g - t1 : null
    rec(`close：全部分頁關掉後約閒置秒數（${IDLE}）結束`, dt !== null && dt >= IDLE - 1 && dt <= IDLE + 5, `關掉後 ${f1(dt)} 秒結束`)
  } else { await cb.close().catch(() => {}); await cc.close().catch(() => {}) }
}

// ---------------------------------------------------------------- cancel
if (want('cancel')) {
  await fresh()
  const L = launch([path.join(work, 'a')]); const pid = L.inst.pid
  const ctx = await newCtx(); const p1 = await openDoc(ctx, L.urls[0]); const back = p1.url()
  await p1.close()                                  // 只關分頁，登入的 cookie 留在這個瀏覽器設定裡
  const t0 = now()
  await sleep(IDLE * 500)
  const p2 = await newPage(ctx); await p2.goto(back); await p2.waitForSelector('.cand', { timeout: 15000 }).catch(() => {})
  const st = await waitLive(p2, 5000)
  const t1 = now()
  // 1.2.4 只要分頁連著就不結束；舊版看最後一個請求（重新開啟的請求也算），所以觀察到最後一個請求之後閒置秒數兩倍多
  const gone = await watchGone(pid, HOLD)
  rec(`cancel：倒數 ${f1(t1 - t0)} 秒時重新連上，倒數取消（之後 ${HOLD} 秒服務還在）`, gone === null && st && st.open, gone ? `重新連上後 ${f1(gone - t1)} 秒服務就結束了` : JSON.stringify(st))
  if (!gone) {
    await p2.close(); const t2 = now(); const g = await watchGone(pid, IDLE + 15); const dt = g ? g - t2 : null
    rec('cancel：之後再關掉，約閒置秒數後結束', dt !== null && dt >= IDLE - 1 && dt <= IDLE + 5, `關掉後 ${f1(dt)} 秒結束`)
  }
  await ctx.close()
}

// ---------------------------------------------------------------- sleep
if (want('sleep')) {
  await fresh()
  const L = launch([path.join(work, 'a')]); const pid = L.inst.pid
  const ctx = await newCtx(); const page = await openDoc(ctx, L.urls[0]); const st0 = await liveState(page)
  const secs = IDLE + 10
  const sp = spawnSync(PY, ['-B', suspendPy, String(pid), String(secs)], { encoding: 'utf8' })
  const t0 = now(); const gone = await watchGone(pid, IDLE + 5)
  const st = gone ? null : await waitLive(page, 5000)
  rec(`sleep：服務程序暫停 ${secs} 秒（模擬睡眠）後繼續，分頁開著服務就不結束`, sp.status === 0 && gone === null && st && st.open,
    sp.status !== 0 ? `暫停失敗 exit ${sp.status}` : gone ? `繼續後 ${f1(gone - t0)} 秒服務就結束了` : `連線次數 ${st0 && st0.opened}→${st && st.opened}`)
  if (!gone) rec('sleep：回來後可以存檔', await saveWorks(page))
  await ctx.close()
}

// ---------------------------------------------------------------- busy：服務連得上但沒有回應時，啟動器不另起第二個服務
if (want('busy')) {
  const net = await import('node:net')
  const held = []
  const srv = net.createServer((s) => { held.push(s) })             // 收下連線、永遠不回應
  await new Promise((resolve) => srv.listen(0, '127.0.0.1', resolve))
  const hb = path.join(TMP, 'home-busy'); fs.mkdirSync(path.join(hb, 'state'), { recursive: true })
  const ver = (fs.readFileSync(path.join(APP, 'ttsproof_skill.py'), 'utf8').match(/^TOOL_VERSION = "([^"]+)"/m) || [])[1]
  const fake = { pid: process.pid, port: srv.address().port, secret: 'x'.repeat(43), version: ver, started_at: new Date().toISOString() }
  fs.writeFileSync(path.join(hb, 'state', 'instance.json'), JSON.stringify(fake))
  const envB = { ...env, TTS_POLYPHONE_PROOFREAD_HOME: hb }
  const t0 = now()
  const p = spawnSync(PY, ['-B', LAUNCHER, '--home', hb, '--no-browser', '--idle', String(IDLE), path.join(work, 'a')], { env: envB, encoding: 'utf8', timeout: 120000 })
  let after = null; try { after = JSON.parse(fs.readFileSync(path.join(hb, 'state', 'instance.json'), 'utf8')) } catch (e) {}
  const out = (p.stdout || '').trim().split('\n').pop() || ''
  rec('busy：服務連得上但沒有回應 → 啟動器寫「正忙、請稍後再試」，不刪 instance.json、不另起一個服務',
    p.status === 1 && /"busy"/.test(out) && after && after.port === fake.port && /沒有回應/.test(p.stderr || ''), `exit ${p.status}；${out}；${f1(now() - t0)} 秒；instance.json ${after ? (after.port === fake.port ? '原樣' : '換成新的服務') : '被刪掉'}`)
  if (after && after.port !== fake.port && after.pid) { try { execFileSync(PY, ['-B', LAUNCHER, '--home', hb, '--shutdown'], { env: envB }) } catch (e) {} }
  held.forEach((s) => s.destroy()); srv.close()
}

// ---------------------------------------------------------------- banner（寬窄 × 深淺）
if (want('banner')) {
  for (const [vn, vp] of [['wide', { width: 1440, height: 900 }], ['narrow', { width: 390, height: 844 }]]) {
    for (const theme of ['dark', 'light']) {
      await fresh()
      const L = launch([path.join(work, 'a')])
      const ctx = await newCtx(vp, theme); const p1 = await openDoc(ctx, L.urls[0]); const p2 = await openDoc(ctx, L.urls[0].replace(/\/login\?.*/, '/d/' + docId(p1)))
      await sleep(500)
      const gt = await p1.evaluate(GAP)
      rec(`banner（${vn}・${theme}）：同一份開在兩個分頁時提醒，相鄰不相貼、在畫面內、沒有橫向捲動`, gt && /也開在別的分頁/.test(gt.text) && !gt.bad.length && gt.inView && gt.overflow <= 0, gt ? `${gt.text.replace(/\n/g, ' ')}；${gt.bad.join('；')}` : '沒有提醒')
      await p1.screenshot({ path: path.join(shots, `tabs-${vn}-${theme}.png`) })
      if (gt) allText.push(gt.text)
      await p2.close(); await sleep(800)
      const gone1 = await p1.evaluate(() => !document.getElementById('conn'))
      rec(`banner（${vn}・${theme}）：另一個分頁關掉後提醒消失`, gone1)
      killSvc(L.inst.pid)
      let g = null; const t0 = Date.now()
      while (Date.now() - t0 < 20000) { g = await p1.evaluate(GAP); if (g && /服務已經結束/.test(g.text)) break; await sleep(250) }
      rec(`banner（${vn}・${theme}）：服務被結束 → 上方寫「連不上讀音校正：服務已經結束」、有「重新連線」、寫怎麼重新開啟；相鄰不相貼、在畫面內`,
        g && /服務已經結束/.test(g.text) && g.buttons.includes('重新連線') && /傳送到/.test(g.text) && !g.bad.length && g.inView && g.overflow <= 0,
        g ? `${((Date.now() - t0) / 1000).toFixed(1)} 秒；${g.text.replace(/\n/g, ' ')}；${g.bad.join('；')}` : '沒有提示')
      await p1.screenshot({ path: path.join(shots, `lost-${vn}-${theme}.png`) })
      if (g) allText.push(g.text)
      if (g && g.buttons.includes('重新連線')) {
        await p1.click('#conn button:has-text("重新連線")')
        const a = await p1.evaluate(GAP)
        let b = null; const t1 = Date.now()
        while (Date.now() - t1 < 20000) { b = await p1.evaluate(GAP); if (b && /服務已經結束/.test(b.text)) break; await sleep(250) }
        rec(`banner（${vn}・${theme}）：按「重新連線」先顯示「正在重新連線」，還是連不上就回到原提示`, a && /正在重新連線/.test(a.text) && b && /服務已經結束/.test(b.text), a ? a.text.replace(/\n/g, ' ') : '')
      }
      // 操作失敗時的訊息也指到上方的「重新連線」
      const btn = p1.locator('.decide .btn.primary')
      if (await btn.count()) {
        await p1.click('.cand >> nth=0'); await btn.click()
        await p1.waitForFunction(() => /儲存失敗/.test(document.getElementById('save').textContent), null, { timeout: 10000 }).catch(() => {})
        const sv = await p1.$eval('#save', (e) => e.textContent)
        rec(`banner（${vn}・${theme}）：存檔失敗的訊息指到「重新連線」`, /重新連線/.test(sv), sv.slice(0, 80))
      }
      await ctx.close()
    }
  }
}

await browser.close()
const tc = textCheck(allText.join('\n'))
rec('畫面文字不含內部編號與本機路徑', !tc.ids.length && !tc.paths.length, [...tc.ids, ...tc.paths].slice(0, 5).join(' '))
rec('外部請求 0', external.length === 0, external.slice(0, 3).join(' '))
rec('CSP 違規 0', csp.length === 0, csp.slice(0, 2).join(' '))
rec('JavaScript 錯誤 0', jsErr.length === 0, jsErr.slice(0, 2).join(' '))
const bad = results.filter((r) => !r.ok)
console.log(`RESULT ${results.length - bad.length}/${results.length}`)
process.exitCode = bad.length ? 1 : 0
