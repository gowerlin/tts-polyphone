// 讀音校正 1.2.9：「輸出」C 的預覽列出沒有漢字的條目（skill 1.2.8）的瀏覽器實測（Playwright＋本機 Chrome，獨立的暫存設定），寬（1440）窄（390）× 深淺各一輪。
//   NODE_PATH="$(npm root -g)" node nonhan_check.mjs --skill <tts-polyphone 1.2.8 以後> --fixture <skill 的 tests/media/make_nonhan_fixture.py 產生的素材>
//       --tmp <暫存> [--skill-old <tts-polyphone 1.2.7>] [--chrome <chrome.exe>]
// 檢查：
// - C（edge-tts、每條字幕起點不動）的預覽有〈沒有漢字的條目〉方塊：配音 6 條（OK、2026、50%、Python、AI、A+B）、沒有配音 7 條與原因
//   （沒有人聲、相鄰條目的語音拖進來、音效標籤、網址、檔案路徑、只有符號）；每條字幕的預覽表把配音的 6 條標「（非漢字）」
// - 相鄰元素不相貼、頁面沒有橫向捲動；畫面上沒有本機的完整路徑
// - 搭 skill 1.2.7（--skill-old）：沒有這個方塊、表格沒有標示，其他照常
// 不連網（預覽不合成）；外部請求 0。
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
const SKILL = arg('--skill'); const FX = arg('--fixture'); const TMP = arg('--tmp'); const OLD = arg('--skill-old', '')
const CHROME = arg('--chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe')
const PY = process.env.PYTHON || 'python'
const STEM = 'fx-nonhan'
const DUB = ['OK', '2026', '50%', 'Python', 'AI', 'A+B']
const SKIP = { 'Thank you': '沒有人聲', 'Bye': '拖進這條的字幕時間', '[Music]': '音效標籤', '(laughs)': '音效標籤', 'www.example.com': '網址', 'setup/config.json': '檔案路徑', '...': '只有符號' }
const results = []
function rec (name, ok, detail = '') { results.push({ name, ok: !!ok }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '：' + detail : '')) }

fs.rmSync(TMP, { recursive: true, force: true }); fs.mkdirSync(TMP, { recursive: true })
const shots = path.join(TMP, 'shots'); fs.mkdirSync(shots)
const env0 = { ...process.env, PYTHONDONTWRITEBYTECODE: '1' }
delete env0.AZURE_SPEECH_KEY; delete env0.TTSPROOF_AZURE_DRYRUN
const homes = []
process.on('exit', () => { for (const h of homes) { try { execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', h, '--shutdown'], { env: env0 }) } catch (e) {} } })

function detect (txt) {      // 原文稿 4 個多音字的 detect 列（同 skill 的 test_media_nonhan.py）
  const words = [['重點', 0, 'ㄓㄨㄥˋ'], ['銀行', 1, 'ㄏㄤˊ'], ['重要', 0, 'ㄓㄨㄥˋ'], ['還是', 0, 'ㄏㄞˊ']]
  const sents = []; let at = 0
  for (const s of txt.split(/(?<=[。！？；])/)) { if (s.trim()) sents.push([sents.length, at, s]); at += s.length }
  const head = ['unit', 'page', 'sent', 'pos', 'page_pos', 'char', 'g2pw', 'expected', 'source', 'accept', 'lex', 'lex_status', 'lex_char', 'lex_reading', 'sentence', 'base', 'moe_word', 'moe', 'moe_review']
  const rows = words.map(([w, k, rd]) => {
    const p = txt.indexOf(w) + k
    const [n, a, s] = sents.find(([, a_, s_]) => a_ <= p && p < a_ + s_.length)
    return [STEM, STEM, n, p - a, p, txt[p], rd, rd, 'g2pw', '-', '-', '-', '-', '-', s.trim(), 'g2pw', '-', '-', '-'].join('\t')
  })
  return [head.join('\t'), '# detect-moe none', '# detect-standard common', ...rows].join('\n') + '\n'
}

function prepare (tag, skill) {
  const home = path.join(TMP, 'home-' + tag); const shared = path.join(TMP, 'shared-' + tag)
  fs.mkdirSync(home, { recursive: true }); fs.mkdirSync(shared, { recursive: true }); homes.push(home)
  const env = { ...env0, TTS_POLYPHONE_SKILL: skill, TTS_POLYPHONE_PROOFREAD_HOME: home, TTS_POLYPHONE_HOME: shared }
  const core = path.join(skill, 'scripts', 'polyphone.py')
  const dir = path.join(TMP, 'work', 'v-' + tag); fs.mkdirSync(dir, { recursive: true })
  for (const n of [STEM + '.mp4', STEM + '.srt']) fs.copyFileSync(path.join(FX, n), path.join(dir, n))
  execFileSync(PY, ['-X', 'utf8', '-I', '-B', core, 'media', 'import', path.join(dir, STEM + '.mp4')], { env, stdio: 'pipe' })
  const md = path.join(dir, '.tts-polyphone', 'media', STEM)
  fs.mkdirSync(path.join(md, 'report'), { recursive: true })
  fs.writeFileSync(path.join(md, 'report', 'detect.tsv'), detect(fs.readFileSync(path.join(md, STEM + '.txt'), 'utf8')))
  execFileSync(PY, ['-X', 'utf8', '-I', '-B', core, 'media', 'verify', path.join(dir, STEM + '.mp4'), '--level', 'L3'], { env, stdio: 'pipe' })
  const uf = path.join(TMP, `url-${Date.now()}.txt`)
  execFileSync(PY, ['-B', path.join(APP, 'ttsproof_launcher.py'), '--home', home, '--no-browser', '--url-file', uf, '--idle', '600', path.join(dir, STEM + '.mp4')], { env })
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

async function preview (page) {
  await page.click('#btn-output'); await page.waitForSelector('#output-dialog')
  await page.check('#output-dialog input[name="md"][value="c"]')
  await page.waitForSelector('#out-rate-mode')
  await page.selectOption('#out-rate-mode', 'manual')
  await page.fill('#out-rate-val', '-4%'); await page.press('#out-rate-val', 'Tab')
  await page.click('#btn-preview')
  await page.waitForSelector('#pv-cues', { timeout: 60000 })
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const external = []
const VIEWS = [['wide', { width: 1440, height: 900 }], ['narrow', { width: 390, height: 844 }]]
for (const [vn, vp] of VIEWS) {
  for (const theme of ['dark', 'light']) {
    const tag = `${vn}-${theme}`; const T = `${vn}・${theme}`
    const P = prepare(tag, SKILL)
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1 })
    await ctx.addInitScript((t) => { try { localStorage.setItem('ttsproof-theme', t) } catch (e) {} }, theme)
    const page = await ctx.newPage()
    page.on('request', (r) => { const u = r.url(); if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+\//.test(u) && !u.startsWith('data:') && !u.startsWith('blob:')) external.push(u) })
    await page.goto(P.url)
    await page.waitForSelector('.it')
    await preview(page)
    await page.waitForSelector('#pv-nonhan', { timeout: 5000 }).catch(() => {})
    const box = await page.$('#pv-nonhan')
    const head = box ? await page.$eval('#pv-nonhan-n', (e) => e.textContent) : ''
    const dub = box ? await page.$$eval('#pv-nonhan-dub li', (es) => es.map((e) => e.textContent)) : []
    const skp = box ? await page.$$eval('#pv-nonhan-skip li', (es) => es.map((e) => e.textContent)) : []
    rec(`預覽（${T}）：〈沒有漢字的條目〉配音 6 條、沒有配音 7 條`, box && /配音 6 條、沒有配音 7 條/.test(head), head)
    rec(`預覽（${T}）：配音的 6 條依序列出（${DUB.join('、')}）`, dub.length === 6 && DUB.every((t, k) => dub[k].includes('「' + t + '」')), dub.join('｜'))
    const bad = Object.entries(SKIP).filter(([t, w]) => !skp.some((x) => x.includes('「' + t + '」') && x.includes(w)))
    rec(`預覽（${T}）：沒有配音的 7 條都寫原因（沒有人聲、拖進來、音效標籤、網址、檔案路徑、只有符號）`, skp.length === 7 && bad.length === 0, bad.map((x) => x[0]).join('、') || skp.join('｜').slice(0, 120))
    const tab = await page.$$eval('#pv-cues tbody tr', (es) => es.map((e) => [e.children[0].textContent, e.children[8].textContent]))
    const marked = tab.filter((r) => r[0].endsWith('（非漢字）')).map((r) => r[1])
    rec(`預覽表（${T}）：配音的 6 條標「（非漢字）」，其他列沒有標`, marked.length === 6 && DUB.every((t) => marked.includes(t)), marked.join('、'))
    const g = await page.evaluate(GAP, '#output-dialog')
    const txt = await page.evaluate(() => document.getElementById('output-dialog').innerText)
    rec(`預覽（${T}）：相鄰元素不相貼、沒有橫向捲動；畫面上沒有本機的完整路徑`, g.n === 0 && g.overflow <= 0 && !txt.includes(TMP) && !txt.includes(TMP.replace(/\//g, '\\')),
      g.n ? g.bad.join('；') : `overflow ${g.overflow}`)
    await page.$eval('#pv-nonhan', (e) => e.scrollIntoView({ block: 'center' })).catch(() => {})
    await page.screenshot({ path: path.join(shots, `nonhan-${tag}.png`) })
    await ctx.close()
  }
}
if (OLD) {
  const P = prepare('old', OLD)
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 })
  const page = await ctx.newPage()
  page.on('request', (r) => { const u = r.url(); if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+\//.test(u) && !u.startsWith('data:') && !u.startsWith('blob:')) external.push(u) })
  await page.goto(P.url); await page.waitForSelector('.it')
  await preview(page)
  const box = await page.$('#pv-nonhan')
  const n = await page.$$eval('#pv-cues tbody tr', (es) => es.length)
  const marked = await page.$$eval('#pv-cues tbody tr', (es) => es.filter((e) => e.children[0].textContent.endsWith('（非漢字）')).length)
  rec(`搭 skill 1.2.7：沒有〈沒有漢字的條目〉方塊、表格沒有標示，預覽照常（每條字幕一列，${n} 列）`, !box && marked === 0 && n === 26, `box ${!!box}、標示 ${marked}`)
  await ctx.close()
}
rec('外部請求 0', external.length === 0, external.slice(0, 3).join(', '))
await browser.close()
const fails = results.filter((r) => !r.ok)
console.log(`RESULT: ${results.length - fails.length} PASS / ${fails.length} FAIL`)
process.exit(fails.length ? 1 : 0)
