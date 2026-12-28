<script setup lang="ts">
import { computed } from 'vue'
import { useData } from 'vitepress'
import type { ThemeConfig } from '../../config.mjs'

// 下載區：版號、tag、附件、大小與 SHA-256 讀 .vitepress/tp-release.json，網址前綴讀 themeConfig.releasesUrl。
// product：skill（tts-polyphone）／proofread（讀音校正）；compact：只顯示按鈕（首頁用）
type Product = 'skill' | 'proofread'
const props = withDefaults(defineProps<{ product?: Product; compact?: boolean }>(), { product: 'skill', compact: false })
const { theme } = useData<ThemeConfig>()

const TITLES: Record<Product, string> = {
  skill: 'tts-polyphone（skill）',
  proofread: '讀音校正（附屬工具）'
}

const kb = (n: number) => `${Math.round(n / 1024).toLocaleString('en-US')} KB`

const info = computed(() => {
  const r = theme.value.tpRelease
  const p = props.product
  const tag = p === 'skill' ? r.skillTag : r.proofreadTag
  const list = p === 'skill' ? r.assets.skill : r.assets.proofread
  const assets = list.map(a => ({
    ...a,
    url: `${theme.value.releasesUrl}download/${tag}/${a.name}`,
    checksum: a.name.endsWith('.sha256'),
    sizeText: a.size >= 1024 ? kb(a.size) : `${a.size} bytes`
  }))
  return {
    title: TITLES[p],
    version: p === 'skill' ? r.skillVersion : r.proofreadVersion,
    releasedAt: p === 'skill' ? r.skillReleasedAt : r.proofreadReleasedAt,
    releaseUrl: `${theme.value.releasesUrl}tag/${tag}`,
    zip: assets.find(a => !a.checksum)!,
    sum: assets.find(a => a.checksum)!,
    skill: p === 'skill',
    minSkill: r.proofreadMinSkill
  }
})
</script>

<template>
  <div class="tp-download" :class="{ compact }">
    <div class="tp-download-head">
      <strong>{{ info.title }}</strong>
      <span class="tp-download-ver">版本 {{ info.version }}</span>
      <span class="tp-download-date">{{ info.releasedAt ? `${info.releasedAt} 發布` : '待發布' }}</span>
    </div>
    <p v-if="!info.skill && !compact" class="tp-download-note">需要 tts-polyphone {{ info.minSkill }} 以上（設定 Azure 與 Azure 的整支重配音要 1.2.0）。</p>
    <div class="tp-download-actions">
      <a class="tp-btn brand" :href="info.zip.url">下載 {{ info.skill ? 'skill' : '安裝包' }}（{{ info.zip.sizeText }}）</a>
      <a v-if="!compact" class="tp-btn alt" :href="info.sum.url">下載 .sha256</a>
      <a class="tp-btn alt" :href="info.releaseUrl" target="_blank" rel="noreferrer">Release 頁面</a>
    </div>
    <table v-if="!compact" class="tp-download-table">
      <thead>
        <tr><th>檔案</th><th>用途</th><th>大小</th></tr>
      </thead>
      <tbody>
        <tr>
          <td><a :href="info.zip.url"><code>{{ info.zip.name }}</code></a></td>
          <td v-if="info.skill">解開後把 <code>tts-polyphone/</code> 放到 Claude Code 或 Codex 的 skills 資料夾</td>
          <td v-else>解開後執行 <code>install.cmd</code>（Windows）或 <code>install.command</code>（macOS）</td>
          <td>{{ info.zip.sizeText }}</td>
        </tr>
        <tr>
          <td><a :href="info.sum.url"><code>{{ info.sum.name }}</code></a></td>
          <td>下載後核對 zip 沒有損壞或被改過（用法見下方）</td>
          <td>{{ info.sum.sizeText }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="!compact" class="tp-download-sha">SHA-256：<code class="tp-sha">{{ info.zip.sha256 }}</code></p>
  </div>
</template>
