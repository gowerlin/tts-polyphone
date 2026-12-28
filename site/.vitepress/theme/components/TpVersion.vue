<script setup lang="ts">
import { computed } from 'vue'
import { useData } from 'vitepress'
import type { ThemeConfig } from '../../config.mjs'

// 行內版號：讀 .vitepress/tp-release.json
//   <TpVersion />＝skill 版號、product="proofread"＝讀音校正、product="proofread-min-skill"＝讀音校正需要的 skill 最低版本、
//   product="skill-released"／"proofread-released"＝發布日（還沒發布時寫「待發布」）
type Product = 'skill' | 'proofread' | 'proofread-min-skill' | 'skill-released' | 'proofread-released'
const props = withDefaults(defineProps<{ product?: Product }>(), { product: 'skill' })
const { theme } = useData<ThemeConfig>()
const version = computed(() => {
  const r = theme.value.tpRelease
  switch (props.product) {
    case 'proofread': return r.proofreadVersion
    case 'proofread-min-skill': return r.proofreadMinSkill
    case 'skill-released': return r.skillReleasedAt ? `${r.skillReleasedAt} 發布` : '待發布'
    case 'proofread-released': return r.proofreadReleasedAt ? `${r.proofreadReleasedAt} 發布` : '待發布'
    default: return r.skillVersion
  }
})
</script>

<template><span class="tp-version">{{ version }}</span></template>
