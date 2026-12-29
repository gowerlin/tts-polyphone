#!/usr/bin/env node
// 匯出 tts-polyphone 公開 repo 的內容。零依賴（以 meeting-minutes Portal 的 export-public-repo.mjs 為底改寫）。
//
//   node scripts/export-public-repo.mjs --out <staging 目錄> [--terms <私有詞表>] [--allow <允許清單>]
//   node scripts/export-public-repo.mjs --dry-run                     # 只列清單與換行檢查，不寫檔、不掃描
//
//   --ref <git ref>   從這個 commit 匯出（預設 HEAD）：有未 commit 的改動時，匯出的是已 commit 的版本
//   --worktree        改從工作目錄匯出（本機試跑用；推送一律用 --ref）
//
// 來源根目錄是 site/ 的上一層（本機的 tts-polyphone 專案目錄）。公開 repo 的目錄和來源一對一（tools/make_dist.py 以 tools/ 的上一層為根，
// 版本目錄放在根目錄下，所以在公開 repo 的 clone 裡不改任何程式就能重打出 Release 的 zip）：
//
//   tts-polyphone-v<最新>/**            → 同路徑（skill 最新版）
//   tts-polyphone-proofread-v<最新>/**  → 同路徑（讀音校正最新版，含它的 .gitattributes 與 tests/）
//   tools/*.py                          → tools/
//   tests/**                            → tests/（不含課程回歸 regress_course.py、測試輸出、音檔與影片）
//   site/repo-root/**                   → 根目錄（README.md、LICENSE、THIRD-PARTY-NOTICES.md、.gitignore、.gitattributes、
//                                         .github/workflows/pages.yml）
//   site/**（SITE_ALLOW 列出的）         → site/**
//
// 1. 允許清單式複製：只帶上面對應得到的檔案；DENY 一律不帶（DENY 優先）；兩邊都沒列的也不帶，列在「未列入」（必須 0 才匯出）
// 2. 「最新」＝來源裡版號最高的版本目錄；要和 site/.vitepress/tp-release.json 的 skillVersion、proofreadVersion 相同，
//    EXPECTED 列出的檔案也都要在。--dry-run 只把缺項列出來；正式匯出有缺項就停止
// 3. 換行：git 裡的 blob 一律是 LF；寫進 staging 的是 checkout 後的樣子（.gitattributes 寫 eol=crlf 的檔，例如讀音校正的 .cmd，轉成 CRLF）。
//    來源 blob 有 CRLF、或和 .gitattributes 不一致就停止（公開 repo 會出現假差異）
// 4. --out 不得在本 repo 內；已存在時必須是空目錄，或是公開 repo 的 clone（有 .git：除了 .git 全部換成這次匯出的內容）。
//    新目錄與空目錄會 git init（不設遠端）；clone 與新目錄都自動設定 core.autocrlf false
// 5. 寫完後在 staging 裡 git add（只暫存、不 commit），照來源設好可執行位元（100755），再用 git ls-files --eol 與 -s 核對：
//    換行與 .gitattributes 不一致、可執行位元和來源不同就停止。clone 裡既有 commit 的 blob 不一致（例 CRLF blob）也會列出並停止
// 6. 對 staging 跑 deid-scan.mjs --internal-ids（必須 0；zip 解開掃）。deid-scan 不收的非二進位檔複製成 .txt 補掃
//
// 私有詞表與允許清單以參數或環境變數 TTS_DEID_TERMS／TTS_DEID_ALLOW 傳入（參數優先），不複製進 staging，路徑也不印出。

import { execFileSync, spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { isScannable } from './deid-scan.mjs'

const SITE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const ROOT = path.dirname(SITE)

const SKILL_PREFIX = 'tts-polyphone-v'
const TOOL_PREFIX = 'tts-polyphone-proofread-v'

// site/ 底下要帶的：確切檔案、目錄（結尾 /）；頁面 .md 另由 isSitePage 判斷
const SITE_ALLOW_FILES = [
  '.vitepress/config.mts',
  '.vitepress/tp-release.json',
  'scripts/deid-scan.mjs',
  'scripts/export-public-repo.mjs',
  'package.json',
  'package-lock.json',
  '.gitignore',
  'lychee.toml'
]
const SITE_ALLOW_DIRS = ['.vitepress/theme/', 'public/']
const SITE_PAGE_DIRS = ['install/', 'usage/', 'features/', 'engines/']

// 一律不帶（來源路徑，相對於來源根目錄；比允許清單優先）。理由寫在清單輸出裡
const DENY = [
  ['README.md', '本機產品 README（版本表列了舊版目錄）；公開 README 另寫在 site/repo-root/'],
  ['tests/regress_course.py', '課程詞表回歸（讀課程檔，課程不公開）'],
  ['site/PORTAL-PLAN.md', '規劃文件，不公開'],
  ['site/node_modules/', '依賴'],
  ['site/.vitepress/cache/', '建置快取'],
  ['site/.vitepress/dist/', '建置產物'],
  ['_ct' + '-workorders/', '內部工單（字串拆開寫：這支腳本本身也會被去識別掃描）']
]
const DENY_ANY_DIR = ['__pycache__/', '.sonar/', 'node_modules/', '_out/', 'venv/', '.venv/', '.tts-polyphone/', 'fixed/']
const DENY_EXT = new Set(['.wav', '.mp3', '.mp4', '.m4a', '.aac', '.opus', '.flac', '.ogg', '.mkv', '.mov', '.webm', '.avi', '.7z', '.zip', '.sha256', '.onnx'])

// 必須帶到的檔（公開 repo 的路徑）。{SKILL}、{PROOF} 換成 tp-release.json 的版號
const EXPECTED = [
  ['README.md', '公開 README'],
  ['LICENSE', '授權（MIT）'],
  ['THIRD-PARTY-NOTICES.md', '第三方元件'],
  ['.gitignore', 'repo 根目錄'],
  ['.gitattributes', '換行規則'],
  ['.github/workflows/pages.yml', 'Pages 部署'],
  [SKILL_PREFIX + '{SKILL}/SKILL.md', 'skill 本體'],
  [SKILL_PREFIX + '{SKILL}/LICENSE', 'skill 授權（進 zip）'],
  [SKILL_PREFIX + '{SKILL}/scripts/polyphone.py', 'skill 核心'],
  [SKILL_PREFIX + '{SKILL}/scripts/azure_tts.py', 'skill Azure（1.2.0）'],
  [TOOL_PREFIX + '{PROOF}/install.cmd', '讀音校正（Windows 入口，CRLF）'],
  [TOOL_PREFIX + '{PROOF}/install.ps1', '讀音校正（Windows 安裝）'],
  [TOOL_PREFIX + '{PROOF}/install.sh', '讀音校正（macOS 安裝）'],
  [TOOL_PREFIX + '{PROOF}/install.command', '讀音校正（macOS 入口）'],
  [TOOL_PREFIX + '{PROOF}/uninstall.cmd', '讀音校正（Windows 移除）'],
  [TOOL_PREFIX + '{PROOF}/README.md', '讀音校正（說明）'],
  [TOOL_PREFIX + '{PROOF}/LICENSE', '讀音校正（授權）'],
  [TOOL_PREFIX + '{PROOF}/.gitattributes', '讀音校正（.cmd 的 CRLF）'],
  [TOOL_PREFIX + '{PROOF}/payload/app/ttsproof_server.py', '讀音校正（服務）'],
  [TOOL_PREFIX + '{PROOF}/tests/test_units.py', '讀音校正（測試）'],
  [TOOL_PREFIX + '{PROOF}/tests/moe_check.mjs', '讀音校正（教育部辭典的瀏覽器測試，1.2.8）'],
  [TOOL_PREFIX + '{PROOF}/tests/nonhan_check.mjs', '讀音校正（沒有漢字的條目的瀏覽器測試，1.2.9）'],
  ['tools/make_dist.py', '打包工具'],
  ['tests/test_core.py', 'skill 測試（核心）'],
  ['tests/test_moe.py', 'skill 測試（教育部辭典下載，本機假網站）'],
  ['tests/azure/test_azure.py', 'skill 測試（Azure 假伺服器）'],
  ['tests/media/test_media_nonhan.py', 'skill 測試（沒有漢字的條目）'],
  ['tests/media/make_nonhan_fixture.py', 'skill 測試素材（沒有漢字的條目）'],
  ['site/package.json', '網站'],
  ['site/index.md', '網站首頁'],
  ['site/install/moe.md', '網站：教育部辭典下載'],
  ['site/.vitepress/tp-release.json', '網站版本資料'],
  ['site/public/images/proofread/main.png', '網站截圖']
]

// deid-scan.mjs 不收的檔案（isScannable 為 false）裡，這些副檔名是二進位，不補掃
const BINARY_EXT = new Set(['.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.woff', '.woff2', '.zip', '.onnx', '.bin'])

function fail(message) {
  console.error(`[export-public-repo] 錯誤：${message}`)
  process.exit(1)
}

function usage(message) {
  if (message) console.error(`export-public-repo: ${message}`)
  console.error('用法：node scripts/export-public-repo.mjs --out <staging 目錄> [--terms <私有詞表>] [--allow <允許清單>] [--ref <git ref> | --worktree] [--dry-run]')
  process.exit(2)
}

function parseArgs(argv) {
  const env = name => process.env[name] || null
  const out = { out: null, terms: env('TTS_DEID_TERMS'), allow: env('TTS_DEID_ALLOW'), ref: 'HEAD', worktree: false, dryRun: false }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--out') out.out = argv[++i]
    else if (a === '--terms') out.terms = argv[++i]
    else if (a === '--allow') out.allow = argv[++i]
    else if (a === '--ref') out.ref = argv[++i]
    else if (a === '--worktree') out.worktree = true
    else if (a === '--dry-run') out.dryRun = true
    else usage(`不認得的參數 ${a}`)
  }
  if (!out.dryRun && !out.out) usage('--out 要給（--dry-run 可省略）')
  if (!out.dryRun && (!out.terms || !out.allow)) usage('不是 --dry-run 時要有私有詞表與允許清單（--terms／--allow 或 TTS_DEID_TERMS／TTS_DEID_ALLOW；匯出後必須掃描）')
  if (!out.ref) usage('--ref 要給 git ref')
  return out
}

const git = (args, opts = {}) => execFileSync('git', ['-C', ROOT, ...args], { maxBuffer: 256 * 1024 * 1024, ...opts })
const gitOut = (dir, args, opts = {}) => execFileSync('git', ['-C', dir, ...args], { maxBuffer: 256 * 1024 * 1024, ...opts })

// ---------- 來源 ----------

function lsTreeModes(sha) {
  const modes = new Map()
  for (const rec of git(['ls-tree', '-r', '-z', sha, '--', '.'], { encoding: 'utf8' }).split('\0').filter(Boolean)) {
    const [meta, p] = rec.split('\t')
    modes.set(p, meta.split(' ')[0])
  }
  return modes
}

function sourceFromRef(ref) {
  const sha = git(['rev-parse', '--verify', `${ref}^{commit}`], { encoding: 'utf8' }).trim()
  const modes = lsTreeModes(sha)
  const paths = [...modes.keys()]
  const dirty = new Set(git(['diff', '--name-only', '--relative', sha, '--', '.'], { encoding: 'utf8' }).split('\n').filter(Boolean))
  return { label: `git ${ref}（${sha}）`, sha, paths, modes, dirty, blob: true, read: p => git(['show', `${sha}:./${p}`]) }
}

function sourceFromWorktree() {
  const paths = []
  const walk = rel => {
    for (const entry of fs.readdirSync(path.join(ROOT, rel), { withFileTypes: true })) {
      const p = rel + entry.name
      if (entry.isDirectory()) {
        // 一律不帶的目錄不往下走（node_modules、dist 很大）；清單裡記成一筆
        if (entry.name === '.git' || isDenied(p + '/')) paths.push(p + '/')
        else walk(p + '/')
      } else if (entry.isFile()) paths.push(p)
    }
  }
  walk('')
  // 可執行位元：工作目錄（Windows）看不出來，沿用 HEAD 記錄的
  const modes = lsTreeModes(git(['rev-parse', 'HEAD'], { encoding: 'utf8' }).trim())
  return { label: '工作目錄', sha: null, paths, modes, dirty: new Set(), blob: false, read: p => fs.readFileSync(path.join(ROOT, p)) }
}

// 每個檔的 text／eol／binary 屬性（--ref 時用那個 commit 的 .gitattributes）
function readAttrs(paths, sha) {
  const attrs = new Map()
  if (!paths.length) return attrs
  const args = ['check-attr', '-z', '--stdin', ...(sha ? ['--source', sha] : []), 'text', 'eol', 'binary']
  const raw = git(args, { input: paths.join('\0') + '\0', encoding: 'utf8' }).split('\0')
  for (let i = 0; i + 2 < raw.length; i += 3) {
    const [p, name, value] = [raw[i], raw[i + 1], raw[i + 2]]
    if (!attrs.has(p)) attrs.set(p, {})
    attrs.get(p)[name] = value
  }
  return attrs
}

const isBinaryAttr = a => a.binary === 'set' || a.text === 'unset'

// ---------- 分類 ----------

function denyReason(p) {
  const hit = DENY.find(([d]) => (d.endsWith('/') ? p.startsWith(d) : p === d))
  if (hit) return hit[1]
  const dir = DENY_ANY_DIR.find(d => p.startsWith(d) || p.includes('/' + d))
  if (dir) return `本機產物（${dir}）`
  if (DENY_EXT.has(path.extname(p).toLowerCase())) return '音檔、影片、模型、封存檔或打包產物'
  return null
}
const isDenied = p => denyReason(p) !== null

const versionOf = name => name.match(/^(\d+)\.(\d+)\.(\d+)$/)?.slice(1).map(Number) ?? null
const cmpVersion = (a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]

// 前綴後面要接版號，所以 tts-polyphone-v 不會誤中 tts-polyphone-proofread-v（同 make_dist.py 的判斷）
function versionDirs(paths, prefix) {
  const seen = new Map()
  for (const p of paths) {
    const top = p.split('/')[0]
    if (!top.startsWith(prefix) || !p.includes('/')) continue
    const v = versionOf(top.slice(prefix.length))
    if (v) seen.set(top, v)
  }
  return [...seen].sort((a, b) => cmpVersion(a[1], b[1])).map(([dir]) => dir)
}

function isSitePage(rel) {
  if (!rel.endsWith('.md') || rel === 'README.md') return false
  return !rel.includes('/') || SITE_PAGE_DIRS.some(d => rel.startsWith(d) && !rel.slice(d.length).includes('/'))
}

// 傳回 { kind: 'allow', dest } ／ { kind: 'deny', reason } ／ { kind: 'unlisted' }
function makeClassifier(latestSkill, oldSkill, latestTool, oldTool) {
  return p => {
    const reason = denyReason(p)
    if (reason) return { kind: 'deny', reason }
    const top = p.split('/')[0]
    if (latestSkill && top === latestSkill) return { kind: 'allow', dest: p }
    if (latestTool && top === latestTool) return { kind: 'allow', dest: p }
    if (oldSkill.includes(top) || oldTool.includes(top)) return { kind: 'deny', reason: '舊版目錄（只帶最新版，重點寫在更版紀錄）' }
    if (/^tools\/[^/]+\.py$/.test(p)) return { kind: 'allow', dest: p }
    if (p.startsWith('tests/')) return { kind: 'allow', dest: p }
    if (p.startsWith('site/repo-root/')) return { kind: 'allow', dest: p.slice('site/repo-root/'.length) }
    if (p.startsWith('site/')) {
      const rel = p.slice('site/'.length)
      if (SITE_ALLOW_FILES.includes(rel) || SITE_ALLOW_DIRS.some(d => rel.startsWith(d)) || isSitePage(rel)) return { kind: 'allow', dest: p }
    }
    return { kind: 'unlisted' }
  }
}

// ---------- 換行 ----------

const hasCRLF = buf => buf.includes('\r\n')
const hasLoneLF = buf => {
  for (let i = 0; i < buf.length; i++) if (buf[i] === 0x0a && (i === 0 || buf[i - 1] !== 0x0d)) return true
  return false
}
const looksBinary = buf => buf.subarray(0, 8192).includes(0)

// 寫進 staging 的內容＝checkout 後的樣子；回傳 { data, problem }
function toCheckout(src, attrs, fromBlob) {
  if (isBinaryAttr(attrs) || looksBinary(src)) return { data: src, problem: null }
  if (attrs.eol === 'crlf') {
    if (fromBlob && hasCRLF(src)) return { data: src, problem: 'blob 已經是 CRLF，但 .gitattributes 是 eol=crlf（git 存的應該是 LF；公開 repo 會出現假差異）' }
    const lf = Buffer.from(src.toString('latin1').replace(/\r\n/g, '\n'), 'latin1')
    return { data: Buffer.from(lf.toString('latin1').replace(/\n/g, '\r\n'), 'latin1'), problem: null }
  }
  if (hasCRLF(src)) return { data: src, problem: `${fromBlob ? 'blob' : '工作目錄的檔'}有 CRLF，但 .gitattributes 是 ${attrs.text === 'auto' ? 'text=auto' : 'text'}${attrs.eol && attrs.eol !== 'unspecified' ? ' eol=' + attrs.eol : ''}（應為 LF）` }
  return { data: src, problem: null }
}

// git ls-files --eol 的一列：i/<index> w/<工作目錄> attr/<屬性>\t<路徑>
function lsFilesEol(dir, extra = []) {
  const rows = []
  for (const rec of gitOut(dir, ['ls-files', '--eol', '-z', ...extra], { encoding: 'utf8' }).split('\0').filter(Boolean)) {
    const tab = rec.indexOf('\t')
    const m = rec.slice(0, tab).match(/^i\/(\S*)\s+w\/(\S*)\s+attr\/(.*?)\s*$/)
    if (m) rows.push({ i: m[1], w: m[2], attr: m[3], p: rec.slice(tab + 1) })
  }
  return rows
}

function eolProblem(r) {
  const a = r.attr
  if (/(^|\s)-text\b|\bbinary\b/.test(a) || r.i === '-text' || r.i === 'none' && r.w === 'none') return null
  if (/\beol=crlf\b/.test(a)) {
    if (r.i === 'crlf' || r.i === 'mixed') return `index 是 ${r.i}（eol=crlf 的檔，git 裡應為 LF）`
    if (r.w && r.w !== 'crlf' && r.w !== 'none' && r.w !== '-text') return `工作目錄是 ${r.w}（eol=crlf 應為 CRLF）`
    return null
  }
  if (r.i === 'crlf' || r.i === 'mixed') return `index 是 ${r.i}（${a || '沒有屬性'}，應為 LF）`
  if (/\btext\b/.test(a) && (r.w === 'crlf' || r.w === 'mixed')) return `工作目錄是 ${r.w}（${a}，應為 LF）`
  return null
}

// ---------- 輸出目錄 ----------

function isInside(child, parent) {
  const rel = path.relative(parent, child)
  return rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel))
}

function prepareOut(out) {
  const repoRoot = git(['rev-parse', '--show-toplevel'], { encoding: 'utf8' }).trim()
  if (isInside(out, path.resolve(repoRoot))) fail('--out 不得在本 repo 內；請用 repo 外的暫存目錄')
  let mode
  if (!fs.existsSync(out)) {
    fs.mkdirSync(out, { recursive: true })
    mode = 'new'
  } else {
    const entries = fs.readdirSync(out)
    if (!entries.length) mode = 'empty'
    else if (!entries.includes('.git')) fail('--out 已存在且不是空目錄，也不是 git clone；不覆寫')
    else {
      mode = 'clone'
      for (const name of entries) {
        if (name !== '.git') fs.rmSync(path.join(out, name), { recursive: true, force: true })
      }
    }
  }
  if (mode !== 'clone') {
    // 新目錄：建成本機 git repo（不設遠端），staging 才能 git add、核對換行與可執行位元，tools/make_dist.py 也要用 git ls-files
    gitOut(out, ['init', '-q', '-b', 'main'])
  }
  // 全域 core.autocrlf=true 時，git add 會把 CRLF 轉掉或出警告；匯出檔已照 .gitattributes 寫好，固定在 staging 自己的設定關掉
  gitOut(out, ['config', 'core.autocrlf', 'false'])
  console.log(`--out：${mode === 'clone' ? '既有 clone' : '新的本機 git repo（沒有遠端）'}；已設定 core.autocrlf false`)
  return mode
}

function walkFiles(dir, rel = '') {
  const out = []
  for (const entry of fs.readdirSync(path.join(dir, rel), { withFileTypes: true })) {
    if (entry.name === '.git' && !rel) continue
    const p = rel + entry.name
    if (entry.isDirectory()) out.push(...walkFiles(dir, p + '/'))
    else out.push(p)
  }
  return out
}

const kb = n => `${(n / 1024).toFixed(1)} KB`
const area = dest => (dest.includes('/') ? dest.split('/')[0] : '（根目錄）')

function runScan(args, targets, label) {
  const scan = spawnSync(
    process.execPath,
    [path.join(SITE, 'scripts', 'deid-scan.mjs'), '--terms', path.resolve(args.terms), '--allow', path.resolve(args.allow), '--internal-ids', ...targets],
    { stdio: 'inherit' }
  )
  if (scan.status !== 0) fail(`${label}沒有通過（exit ${scan.status}）；不要推送，修正來源後重新匯出`)
}

function main() {
  const args = parseArgs(process.argv.slice(2))
  const source = args.worktree ? sourceFromWorktree() : sourceFromRef(args.ref)

  const skillDirs = versionDirs(source.paths, SKILL_PREFIX)
  const toolDirs = versionDirs(source.paths, TOOL_PREFIX)
  const latestSkill = skillDirs.at(-1) ?? null
  const latestTool = toolDirs.at(-1) ?? null
  const classify = makeClassifier(latestSkill, skillDirs.slice(0, -1), latestTool, toolDirs.slice(0, -1))

  const release = JSON.parse(source.read('site/.vitepress/tp-release.json').toString('utf8'))
  const problems = []
  if (latestSkill !== SKILL_PREFIX + release.skillVersion) problems.push(`skill 最新版目錄是 ${latestSkill ?? '（沒有）'}，tp-release.json 是 ${release.skillVersion}`)
  if (latestTool !== TOOL_PREFIX + release.proofreadVersion) problems.push(`讀音校正最新版目錄是 ${latestTool ?? '（沒有）'}，tp-release.json 是 ${release.proofreadVersion}`)

  const groups = { allow: [], deny: [], unlisted: [] }
  for (const p of source.paths) {
    const c = classify(p)
    groups[c.kind].push({ p, ...c })
  }
  for (const g of Object.values(groups)) g.sort((a, b) => (a.dest ?? a.p).localeCompare(b.dest ?? b.p))

  const dests = new Set(groups.allow.map(f => f.dest))
  const missing = EXPECTED.map(([d, owner]) => [d.replace('{SKILL}', release.skillVersion).replace('{PROOF}', release.proofreadVersion), owner]).filter(([d]) => !dests.has(d))
  for (const [d, owner] of missing) problems.push(`缺 ${d}（預期路徑；${owner}）`)
  if (groups.unlisted.length) problems.push(`有 ${groups.unlisted.length} 個檔既不在允許清單也不在 DENY（見「未列入」）；先決定帶或不帶`)

  console.log(`來源：${source.label}；來源根目錄 = site/ 的上一層`)
  console.log(`skill 版本目錄：${skillDirs.join('、') || '（沒有）'} → 帶 ${latestSkill ?? '（沒有）'}`)
  console.log(`讀音校正版本目錄：${toolDirs.join('、') || '（沒有）'} → 帶 ${latestTool ?? '（沒有）'}`)

  const attrs = readAttrs(groups.allow.map(f => f.p), source.sha)
  const eolIssues = []
  console.log(`\n帶（${groups.allow.length}）：`)
  let total = 0
  const files = groups.allow.map(f => {
    const raw = source.read(f.p)
    const a = attrs.get(f.p) ?? {}
    const { data, problem } = toCheckout(raw, a, source.blob)
    if (problem) eolIssues.push(`${f.p}：${problem}`)
    total += data.length
    const mode = source.modes.get(f.p) ?? '100644'
    const notes = [
      f.dest !== f.p ? `← ${f.p}` : '',
      mode === '100755' ? '（755）' : '',
      data.length !== raw.length ? '（CRLF）' : '',
      source.dirty.has(f.p) ? '（工作目錄有未 commit 改動，用已 commit 版本）' : ''
    ].filter(Boolean).join('  ')
    console.log(`  ${f.dest}  ${data.length}${notes ? '  ' + notes : ''}`)
    return { src: f.p, dest: f.dest, data, mode }
  })
  const byArea = new Map()
  for (const f of files) {
    const a = area(f.dest)
    const cur = byArea.get(a) ?? { n: 0, size: 0 }
    byArea.set(a, { n: cur.n + 1, size: cur.size + f.data.length })
  }
  console.log('\n各區小計：')
  for (const [a, { n, size }] of [...byArea].sort()) console.log(`  ${a}：${n} 檔，${kb(size)}`)

  // 一律排除的依目錄收合成一行（逐檔列出太長）
  const denySummary = new Map()
  for (const f of groups.deny) {
    const denyDir = DENY.find(([d]) => d.endsWith('/') && f.p.startsWith(d))?.[0]
    const key = f.p.endsWith('/') ? f.p : denyDir ?? (f.reason.startsWith('舊版') ? f.p.split('/')[0] + '/' : f.p)
    const cur = denySummary.get(key) ?? { reason: f.reason, n: 0 }
    denySummary.set(key, { reason: cur.reason, n: cur.n + 1 })
  }
  console.log(`\n不帶，一律排除（${groups.deny.length}）：`)
  for (const [k, { reason, n }] of [...denySummary].sort()) console.log(`  ${k}${n > 1 ? `（${n} 檔）` : ''}：${reason}`)
  console.log(`\n不帶，未列入允許清單（${groups.unlisted.length}）：`)
  for (const f of groups.unlisted) console.log(`  ${f.p}`)
  console.log(`\n合計：${files.length} 個檔案，${total} bytes（${kb(total)}）；可執行（755）${files.filter(f => f.mode === '100755').length} 個；寫成 CRLF ${files.filter(f => f.data.length !== source.read(f.src).length).length} 個`)

  console.log(`\n換行（來源與 .gitattributes）：${eolIssues.length ? '' : '一致'}`)
  for (const m of eolIssues) console.log(`  ⚠ ${m}`)
  for (const m of eolIssues) problems.push(`換行不一致：${m}`)

  if (problems.length) {
    console.log(`\n缺項與不一致（${problems.length}）：`)
    for (const m of problems) console.log(`  ⚠ ${m}`)
  } else console.log('\n缺項與不一致：無')

  if (args.dryRun) {
    console.log('\n--dry-run：沒有寫檔，也沒有跑去識別掃描')
    if (problems.length) process.exitCode = 1
    return
  }
  if (problems.length) fail(`有 ${problems.length} 個缺項或不一致（見上）；補齊後重新匯出`)

  const out = path.resolve(args.out)
  const mode = prepareOut(out)

  // clone：既有 commit 的 blob 先核對（例：舊 commit 存了 CRLF 的 .cmd，checkout 後 git 會一直顯示有改動）
  if (mode === 'clone') {
    const old = lsFilesEol(out).map(r => ({ ...r, why: eolProblem(r) })).filter(r => r.why && r.why.startsWith('index'))
    if (old.length) {
      for (const r of old) console.log(`  ⚠ 既有 commit：${r.p}：${r.why}`)
      fail(`clone 裡既有 commit 的 ${old.length} 個檔換行與 .gitattributes 不一致；先在 clone 裡 git add --renormalize 這些檔並 commit，再重新匯出`)
    }
  }

  for (const { dest, data } of files) {
    const target = path.join(out, ...dest.split('/'))
    fs.mkdirSync(path.dirname(target), { recursive: true })
    fs.writeFileSync(target, data)
  }

  // 寫完再核一次：staging 的檔案清單必須剛好等於「帶」的清單
  const written = walkFiles(out).sort()
  const extra = written.filter(p => !dests.has(p))
  if (extra.length || written.length !== files.length) {
    fail(`staging 的檔案清單與允許清單不符：多出 ${extra.join('、') || '（無）'}；寫入 ${written.length}，應為 ${files.length}`)
  }
  const size = written.reduce((n, p) => n + fs.statSync(path.join(out, ...p.split('/'))).size, 0)
  console.log(`\nstaging：${mode === 'clone' ? '既有 clone，已換成這次匯出的內容' : '新目錄'}；寫入 ${written.length} 個檔案，${size} bytes（${kb(size)}）`)

  // git add（只暫存、不 commit）→ 可執行位元 → ls-files --eol 與 -s 核對
  gitOut(out, ['add', '-A', '--', '.'])
  const exec = files.filter(f => f.mode === '100755').map(f => f.dest)
  if (exec.length) gitOut(out, ['update-index', '--chmod=+x', '--', ...exec])
  const staged = new Map(
    gitOut(out, ['ls-files', '-s', '-z'], { encoding: 'utf8' }).split('\0').filter(Boolean).map(rec => {
      const [meta, p] = rec.split('\t')
      return [p, meta.split(' ')[0]]
    })
  )
  const modeIssues = files.filter(f => staged.get(f.dest) !== f.mode).map(f => `${f.dest}：staging ${staged.get(f.dest) ?? '（沒有）'}，來源 ${f.mode}`)
  const eolRows = lsFilesEol(out)
  const eolAfter = eolRows.map(r => ({ ...r, why: eolProblem(r) })).filter(r => r.why)
  const crlfFiles = eolRows.filter(r => r.w === 'crlf').map(r => r.p)
  console.log(`\nstaging 核對（git add 後，未 commit）：index ${staged.size} 個；可執行 ${[...staged.values()].filter(m => m === '100755').length} 個；工作目錄 CRLF ${crlfFiles.length} 個（${crlfFiles.join('、') || '無'}）`)
  for (const m of modeIssues) console.log(`  ⚠ 可執行位元：${m}`)
  for (const r of eolAfter) console.log(`  ⚠ 換行：${r.p}：${r.why}（attr/${r.attr}）`)
  if (staged.size !== files.length) fail(`staging 的 index 有 ${staged.size} 個檔，應為 ${files.length}`)
  if (modeIssues.length || eolAfter.length) fail(`staging 的可執行位元或換行與來源／.gitattributes 不一致（${modeIssues.length + eolAfter.length} 處）；不要推送`)
  console.log('  換行與 .gitattributes 一致；可執行位元與來源相同')

  console.log('\n去識別掃描（含內部編號；zip 解開掃）：')
  runScan(args, fs.readdirSync(out).filter(n => n !== '.git').map(n => path.join(out, n)), 'staging 去識別掃描')

  const uncovered = written.filter(p => !isScannable(p) && !BINARY_EXT.has(path.extname(p).toLowerCase()))
  if (uncovered.length) {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'tp-portal-deid-'))
    try {
      for (const p of uncovered) {
        const target = path.join(tmp, ...p.split('/')) + '.txt'
        fs.mkdirSync(path.dirname(target), { recursive: true })
        fs.copyFileSync(path.join(out, ...p.split('/')), target)
      }
      console.log(`\n補掃 deid-scan 不收的檔案（${uncovered.join('、')}）：`)
      runScan(args, [tmp], '補掃')
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true })
    }
  }
  console.log(`\n完成：${written.length} 個檔案、${kb(size)}、換行與可執行位元一致、去識別掃描 0${source.sha ? `；來源 commit ${source.sha}` : ''}（已 git add，未 commit）`)
}

main()
