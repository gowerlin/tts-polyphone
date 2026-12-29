import fs from 'node:fs'
import { defineConfigWithTheme, type DefaultTheme, type HeadConfig } from 'vitepress'
import { layoutHeadScript } from './theme/portal-layout/layout-state'

// tts-polyphone Portal 的 VitePress 設定。
// 公開網址（repo、Releases）只寫在這個檔的常數裡；頁面一律透過元件（ReleaseDownload、RepoLink…）讀 themeConfig，
// 內文不手寫網址與版號（去識別掃描會擋網址；版號一律讀 tp-release.json）。

export interface ReleaseAsset {
  name: string
  /** 檔案大小（bytes） */
  size: number
  /** SHA-256（64 碼 hex） */
  sha256: string
}

export interface TpRelease {
  /** skill tts-polyphone 的版號、Release tag、發布日（YYYY-MM-DD；還沒發布是 null） */
  skillVersion: string
  skillTag: string
  skillReleasedAt: string | null
  /** 附屬工具「讀音校正」（tts-polyphone-proofread）的版號、tag、需要的 skill 最低版本、發布日 */
  proofreadVersion: string
  proofreadTag: string
  proofreadMinSkill: string
  proofreadReleasedAt: string | null
  /** 每個 Release 的附件：zip 與它的 .sha256 */
  assets: { skill: ReleaseAsset[]; proofread: ReleaseAsset[] }
}

export interface ThemeConfig extends DefaultTheme.Config {
  /** .vitepress/tp-release.json */
  tpRelease: TpRelease
  /** 公開 repo 網址（結尾沒有 /） */
  repoUrl: string
  /** GitHub Releases 網址（結尾有 /）；下載連結＝releasesUrl＋download/<tag>/<檔名> */
  releasesUrl: string
  /** 開發方式：協作開發用的兩個工具的 Portal（首頁「開發方式」與頁尾用） */
  devTools: { bat: string; ct: string }
}

// ---------- 設定值 ----------

// 公開 repo：只能寫在 .vitepress/ 的設定裡（帳號名由 repo 外的允許清單豁免去識別掃描）
const TP_REPO = 'gowerlin/tts-polyphone'
const TP_REPO_URL = `https://github.com/${TP_REPO}`
// Releases 網址前綴：tag 規則 skill-v<skill 版號>、proofread-v<讀音校正版號>，新 tag 不必改這裡
const TP_RELEASES_URL = `${TP_REPO_URL}/releases/`
// 開發方式：本產品用 Better Agent Terminal（BAT）＋ Control Tower（CT）協作開發；兩個工具各自的 Portal
const BAT_PORTAL_URL = 'https://gowerlin.github.io/better-agent-terminal/'
const CT_PORTAL_URL = 'https://gowerlin.github.io/Control-Tower/'

const BASE = withSlashes(process.env.PORTAL_BASE || '/')
const SITE_URL = withTrailingSlash(process.env.PORTAL_SITE_URL || '')

const SITE_TITLE = 'tts-polyphone'
const SITE_DESCRIPTION =
  '中文（台灣華語）TTS 配音的破音字處理：找出會唸錯的地方，轉成同音字替換稿或 SSML 注音，字幕還原成原字，再確認唸對。Claude Code 與 Codex 的 skill，附讀音校正工具。'
const NOT_FOUND_DESCRIPTION = '找不到這個頁面，網址可能已經移除或改名。請回首頁，或從上方選單找你要的內容。'

function withSlashes(value: string): string {
  let v = value.trim()
  if (!v.startsWith('/')) v = '/' + v
  if (!v.endsWith('/')) v += '/'
  return v
}

function withTrailingSlash(value: string): string {
  const v = value.trim()
  if (!v) return ''
  return v.endsWith('/') ? v : v + '/'
}

const SEMVER = /^\d+\.\d+\.\d+$/
const DATE = /^\d{4}-\d{2}-\d{2}$/
const SHA256 = /^[0-9a-f]{64}$/

// 版本資料有錯就建站失敗：頁面上的版號、下載連結、SHA-256 與相容說明都讀這個檔
function readRelease(): TpRelease {
  const file = new URL('./tp-release.json', import.meta.url)
  if (!fs.existsSync(file)) throw new Error('[config] 找不到 .vitepress/tp-release.json')
  const r = JSON.parse(fs.readFileSync(file, 'utf8')) as TpRelease
  const fail = (msg: string): never => {
    throw new Error(`[config] tp-release.json：${msg}`)
  }
  for (const k of ['skillVersion', 'proofreadVersion', 'proofreadMinSkill'] as const) {
    if (!SEMVER.test(r[k] ?? '')) fail(`${k} 要是 <主>.<次>.<修> 的版號`)
  }
  if (r.skillTag !== 'skill-v' + r.skillVersion) fail('skillTag 與 skillVersion 不一致（應為 skill-v<版號>）')
  if (r.proofreadTag !== 'proofread-v' + r.proofreadVersion) fail('proofreadTag 與 proofreadVersion 不一致（應為 proofread-v<版號>）')
  for (const k of ['skillReleasedAt', 'proofreadReleasedAt'] as const) {
    if (r[k] !== null && !DATE.test(r[k] ?? '')) fail(`${k} 要是 YYYY-MM-DD 或 null（還沒發布）`)
  }
  const expect: Record<'skill' | 'proofread', string> = {
    skill: `tts-polyphone-v${r.skillVersion}.zip`,
    proofread: `tts-polyphone-proofread-v${r.proofreadVersion}-installer.zip`
  }
  for (const p of ['skill', 'proofread'] as const) {
    const list = r.assets?.[p]
    if (!Array.isArray(list) || list.length !== 2) fail(`assets.${p} 要剛好 2 個附件（zip 與 .sha256）`)
    const names = list.map(a => a.name).sort()
    if (names[0] !== expect[p] || names[1] !== expect[p] + '.sha256') fail(`assets.${p} 的檔名應為 ${expect[p]} 與 ${expect[p]}.sha256`)
    for (const a of list) {
      if (!SHA256.test(a.sha256 ?? '')) fail(`${a.name} 的 sha256 要是 64 碼小寫 hex`)
      if (!Number.isInteger(a.size) || a.size <= 0) fail(`${a.name} 的 size 要是正整數`)
    }
  }
  return r
}

// cleanUrls：faq.md → faq、install/index.md → install/、index.md → 首頁
function pageUrl(relativePath: string): string {
  return SITE_URL + relativePath.replace(/(^|\/)index\.md$/, '$1').replace(/\.md$/, '')
}

if (!SITE_URL) {
  console.warn('\n[config] WARNING: 沒有設定 PORTAL_SITE_URL；不輸出 sitemap 與 og:url\n')
}

// ---------- nav 與 sidebar ----------

const nav: DefaultTheme.NavItem[] = [
  { text: '首頁', link: '/' },
  { text: '安裝', link: '/install/', activeMatch: '^/install/' },
  { text: '使用方式', link: '/usage/', activeMatch: '^/usage/' },
  { text: '功能', link: '/features/', activeMatch: '^/features/' },
  { text: 'TTS 引擎', link: '/engines/', activeMatch: '^/engines/' },
  { text: '常見問題', link: '/faq' },
  { text: '更版紀錄', link: '/releases' },
  { text: '授權', link: '/license' }
]

const sidebar: DefaultTheme.Sidebar = {
  '/install/': [
    {
      text: '安裝',
      items: [
        { text: '安裝 skill', link: '/install/' },
        { text: '讀音校正工具', link: '/install/proofread' },
        { text: 'g2pW 模型下載', link: '/install/g2pw' },
        { text: '教育部辭典下載', link: '/install/moe' },
        { text: 'Azure 設定', link: '/install/azure' },
        { text: '升級與移除', link: '/install/upgrade' }
      ]
    }
  ],
  '/usage/': [
    {
      text: '使用方式',
      items: [
        { text: '總覽', link: '/usage/' },
        { text: '文稿配音', link: '/usage/script' },
        { text: '只有影片＋字幕', link: '/usage/existing-media' },
        { text: '讀音校正工具', link: '/usage/proofread' }
      ]
    }
  ],
  '/features/': [
    {
      text: '功能',
      items: [
        { text: '總覽', link: '/features/' },
        { text: '詞表與讀音標準', link: '/features/lexicon' },
        { text: '怎麼確認唸對', link: '/features/verify' },
        { text: 'AI 讀音校對', link: '/features/ai-review' }
      ]
    }
  ],
  '/engines/': [
    {
      text: 'TTS 引擎',
      items: [
        { text: '引擎對照', link: '/engines/' },
        { text: 'edge-tts', link: '/engines/edge-tts' },
        { text: 'Azure AI Speech', link: '/engines/azure' },
        { text: 'piper', link: '/engines/piper' },
        { text: '其他引擎', link: '/engines/other' }
      ]
    }
  ]
}

// local search 的繁中翻譯（沿用 meeting-minutes Portal）
const search: DefaultTheme.Config['search'] = {
  provider: 'local',
  options: {
    translations: {
      button: { buttonText: '搜尋', buttonAriaLabel: '搜尋' },
      modal: {
        displayDetails: '顯示詳細清單',
        resetButtonTitle: '清除搜尋',
        backButtonTitle: '關閉搜尋',
        noResultsText: '找不到相關結果',
        footer: {
          selectText: '選擇',
          selectKeyAriaLabel: 'Enter',
          navigateText: '切換',
          navigateUpKeyAriaLabel: '向上',
          navigateDownKeyAriaLabel: '向下',
          closeText: '關閉',
          closeKeyAriaLabel: 'Esc'
        }
      }
    }
  }
}

export default () => {
  const tpRelease = readRelease()

  const head: HeadConfig[] = [
    ['link', { rel: 'icon', type: 'image/svg+xml', href: `${BASE}favicon.svg` }],
    ['meta', { name: 'theme-color', content: '#2b2f77' }],
    ['meta', { property: 'og:type', content: 'website' }],
    ['meta', { property: 'og:site_name', content: SITE_TITLE }],
    ['meta', { property: 'og:locale', content: 'zh_TW' }],
    // vitepress-portal-layout：首屏繪製前依 localStorage 套用左右功能表的收合狀態（GitHub Pages 沒有 CSP，不必算雜湊）
    ['script', {}, layoutHeadScript]
  ]

  return defineConfigWithTheme<ThemeConfig>({
    base: BASE,
    lang: 'zh-TW',
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
    cleanUrls: true,
    lastUpdated: false,

    // 不是頁面的檔：公開 repo 根目錄檔的來源、工具
    srcExclude: ['repo-root/**', 'scripts/**', 'README.md'],

    ...(SITE_URL ? { sitemap: { hostname: SITE_URL } } : {}),

    head,

    transformHead({ pageData, title, description }) {
      const pageDescription = pageData.isNotFound ? NOT_FOUND_DESCRIPTION : description
      const tags: HeadConfig[] = [
        ['meta', { property: 'og:title', content: title }],
        ['meta', { property: 'og:description', content: pageDescription }]
      ]
      if (pageData.isNotFound) tags.push(['meta', { name: 'description', content: NOT_FOUND_DESCRIPTION }])
      else if (SITE_URL) tags.push(['meta', { property: 'og:url', content: pageUrl(pageData.relativePath) }])
      return tags
    },

    themeConfig: {
      tpRelease,
      repoUrl: TP_REPO_URL,
      releasesUrl: TP_RELEASES_URL,
      devTools: { bat: BAT_PORTAL_URL, ct: CT_PORTAL_URL },

      logo: { src: '/logo.svg', alt: '' },
      siteTitle: 'tts-polyphone',

      nav,
      sidebar,

      socialLinks: [{ icon: 'github', link: TP_REPO_URL, ariaLabel: 'GitHub' }],

      footer: {
        message:
          `內容基準：tts-polyphone ${tpRelease.skillVersion}、讀音校正 ${tpRelease.proofreadVersion}<br>` +
          `以 <a href="${BAT_PORTAL_URL}" target="_blank" rel="noreferrer">Better Agent Terminal</a> ＋ ` +
          `<a href="${CT_PORTAL_URL}" target="_blank" rel="noreferrer">Control Tower</a> 協作開發`,
        copyright: 'MIT License'
      },

      search,

      outline: { level: [2, 3], label: '本頁目錄' },
      docFooter: { prev: '上一頁', next: '下一頁' },
      notFound: {
        title: '找不到頁面',
        quote: '這個網址沒有對應的頁面，可能已經移除或改名。',
        linkLabel: '回首頁',
        linkText: '回首頁'
      },
      darkModeSwitchLabel: '外觀',
      lightModeSwitchTitle: '切換為淺色',
      darkModeSwitchTitle: '切換為深色',
      sidebarMenuLabel: '選單',
      returnToTopLabel: '回到頂端',
      langMenuLabel: '切換語言',
      skipToContentLabel: '跳至內容',
      externalLinkIcon: true
    }
  })
}
