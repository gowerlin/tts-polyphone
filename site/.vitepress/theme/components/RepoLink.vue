<script setup lang="ts">
import { computed } from 'vue'
import { useData } from 'vitepress'
import type { ThemeConfig } from '../../config.mjs'

// 連到公開 repo 的檔案或目錄：<RepoLink path="tools/make_dist.py" />（結尾 / 或 tree 屬性＝目錄）。
// path 空白＝repo 首頁；版本目錄寫成 {skill}、{proofread}（換成 tp-release.json 的版號），網址由 themeConfig.repoUrl 組出
const props = withDefaults(defineProps<{ path?: string; tree?: boolean }>(), { path: '', tree: false })
const { theme } = useData<ThemeConfig>()
const resolved = computed(() =>
  props.path
    .replace('{skill}', `tts-polyphone-v${theme.value.tpRelease.skillVersion}`)
    .replace('{proofread}', `tts-polyphone-proofread-v${theme.value.tpRelease.proofreadVersion}`)
)
const href = computed(() => {
  if (!resolved.value) return theme.value.repoUrl
  const kind = props.tree || resolved.value.endsWith('/') ? 'tree' : 'blob'
  return `${theme.value.repoUrl}/${kind}/main/${resolved.value.replace(/\/$/, '')}`
})
</script>

<template>
  <a :href="href" target="_blank" rel="noreferrer"><slot>{{ resolved || 'GitHub repo' }}</slot></a>
</template>
