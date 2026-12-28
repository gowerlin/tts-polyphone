<script setup lang="ts">
// 首頁 hero 右側的示意動畫：文稿 → 找出會唸錯的破音字 → 換同音字（edge-tts）或 SSML 注音（Azure）→ 合成 → 字幕還原成原字 → 確認唸對。
// 內容全部虛構（三句通用的旁白稿）。只用 Vue、CSS 與內嵌 SVG，不載入外部資源，也沒有音檔。
// - 版面不跳動：三個面板（文稿、合成、字幕）的內容一開始就畫好，只切換透明度；面板疊在同一格，高度從 SSR 起就固定
// - SSR、還沒開始播放、系統設定減少動態（prefers-reduced-motion）時，顯示完成畫面
// - 捲出畫面或切到別的分頁時暫停；可以自己按「暫停動畫」
// - 根元素的 data-no-zoom：動畫不加放大檢視鈕
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

// 各階段開始的時間（毫秒）
const AT_FIND = 1600
const AT_CONVERT = 5000
const AT_AZURE = 7200
const AT_SYNTH = 9200
const SYNTH_END = 12000
const AT_RESTORE = 12600
const AT_CONFIRM = 16000
const AT_DONE = 18200
const LOOP_MS = 23500
// 靜止畫面＝完成畫面；開始播放時先停在這裡，播完這一格再從頭
const STILL_MS = AT_DONE + 400

const STEPS = ['文稿', '找破音字', '轉換', '合成', '字幕還原', '確認唸對']

interface Hit {
  word: string
  swap: string
  reading: string
  /** 找到、換字、字幕還原、確認的時間 */
  findAt: number
  swapAt: number
  restoreAt: number
  okAt: number
}
interface Line {
  before: string
  hit: Hit
  after: string
  time: string
}

const LINES: Line[] = [
  { before: '新的', hit: { word: '行號', swap: '航號', reading: 'ㄏㄤˊ ㄏㄠˋ', findAt: 2200, swapAt: 5500, restoreAt: 13600, okAt: 16400 }, after: '已經登記。', time: '00:00:00,400' },
  { before: '失敗時，按', hit: { word: '重試', swap: '蟲試', reading: 'ㄔㄨㄥˊ ㄕˋ', findAt: 2900, swapAt: 6000, restoreAt: 14200, okAt: 16900 }, after: '。', time: '00:00:02,350' },
  { before: '先', hit: { word: '量好', swap: '良好', reading: 'ㄌㄧㄤˊ ㄏㄠˇ', findAt: 3600, swapAt: 6500, restoreAt: 14800, okAt: 17400 }, after: '尺寸再訂。', time: '00:00:04,100' }
]

// 狀態列：每一段一句；轉換的那一段前半說 edge-tts、後半說 Azure
const STATUS: { from: number; text: string }[] = [
  { from: 0, text: '原文稿不改：送進 TTS 的是另外產生的稿子' },
  { from: AT_FIND, text: '用讀音詞表與上下文規則，找出會唸錯的地方' },
  { from: AT_CONVERT, text: 'edge-tts 不收 SSML：換成讀音相同的字' },
  { from: AT_AZURE, text: 'Azure：原字不換，改送 SSML 注音（含聲調）' },
  { from: AT_SYNTH, text: '照你選的引擎與聲音合成' },
  { from: AT_RESTORE, text: '字幕還原：替換字改回原字，再檢查一次' },
  { from: AT_CONFIRM, text: '比對參考音、列出試聽清單，確認唸對' }
]

// 合成的波形：固定的高度（0～1），每次建置都一樣
const BARS = Array.from({ length: 34 }, (_, i) => {
  const v = Math.abs(Math.sin(i * 0.9 + 0.4) * 0.55 + Math.sin(i * 0.31) * 0.45)
  return 0.16 + v * 0.84
})
const BAR_W = 4
const BAR_GAP = 3
const WAVE_W = BARS.length * (BAR_W + BAR_GAP) - BAR_GAP
const WAVE_H = 34

const elapsed = ref(STILL_MS)
const playing = ref(false)
const userPaused = ref(false)
const reducedMotion = ref(false)
const root = ref<HTMLElement | null>(null)

let frame = 0
let lastTick = 0
let inView = false
let observer: IntersectionObserver | null = null
let motionQuery: MediaQueryList | null = null

const t = computed(() => elapsed.value % LOOP_MS)

// 0 文稿、1 找破音字、2 轉換、3 合成、4 字幕還原、5 確認
const stage = computed(() => {
  const v = t.value
  if (v >= AT_CONFIRM) return 5
  if (v >= AT_RESTORE) return 4
  if (v >= AT_SYNTH) return 3
  if (v >= AT_CONVERT) return 2
  if (v >= AT_FIND) return 1
  return 0
})
const view = computed(() => (stage.value <= 2 ? 'script' : stage.value === 3 ? 'synth' : 'subs'))
const azure = computed(() => t.value >= AT_AZURE && t.value < AT_SYNTH)

const steps = computed(() =>
  STEPS.map((label, i) => ({ label, state: stage.value > i || t.value >= AT_DONE ? 'done' : stage.value === i ? 'current' : 'todo' }))
)

const lines = computed(() =>
  LINES.map((l) => ({
    ...l,
    found: t.value >= l.hit.findAt,
    // edge-tts 那半段換字；Azure 那半段不換字（改加注音框）
    swapped: t.value >= l.hit.swapAt && t.value < AT_AZURE,
    restored: t.value >= l.hit.restoreAt,
    ok: t.value >= l.hit.okAt
  }))
)
const foundCount = computed(() => lines.value.filter((l) => l.found).length)
const okCount = computed(() => lines.value.filter((l) => l.ok).length)
const statusIndex = computed(() => {
  let idx = 0
  STATUS.forEach((s, i) => { if (t.value >= s.from) idx = i })
  return idx
})
const done = computed(() => t.value >= AT_DONE)

const progress = computed(() => {
  if (t.value <= AT_SYNTH) return 0
  return Math.min(1, (t.value - AT_SYNTH) / (SYNTH_END - AT_SYNTH))
})
const bars = computed(() =>
  BARS.map((v, i) => {
    const h = Math.max(2, v * WAVE_H)
    return { x: i * (BAR_W + BAR_GAP), y: (WAVE_H - h) / 2, h, done: (i + 1) / BARS.length <= progress.value + 0.0001 }
  })
)
const synthClock = computed(() => {
  const s = Math.round(progress.value * 6)
  return `00:0${s}`
})

function tick(now: number) {
  if (!playing.value) return
  if (lastTick) elapsed.value += Math.min(now - lastTick, 100)
  lastTick = now
  frame = requestAnimationFrame(tick)
}

function updatePlayback() {
  const shouldPlay = inView && !userPaused.value && !reducedMotion.value && document.visibilityState === 'visible'
  if (shouldPlay === playing.value) return
  playing.value = shouldPlay
  if (shouldPlay) {
    lastTick = 0
    frame = requestAnimationFrame(tick)
  } else {
    cancelAnimationFrame(frame)
  }
}

function togglePause() {
  userPaused.value = !userPaused.value
  updatePlayback()
}

function onMotionChange() {
  reducedMotion.value = !!motionQuery?.matches
  if (reducedMotion.value) elapsed.value = STILL_MS
  updatePlayback()
}

onMounted(() => {
  motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
  reducedMotion.value = motionQuery.matches
  motionQuery.addEventListener('change', onMotionChange)
  document.addEventListener('visibilitychange', updatePlayback)
  observer = new IntersectionObserver(
    (entries) => {
      inView = entries.some((e) => e.isIntersecting)
      updatePlayback()
    },
    { threshold: 0.15 }
  )
  if (root.value) observer.observe(root.value)
})

onBeforeUnmount(() => {
  cancelAnimationFrame(frame)
  observer?.disconnect()
  motionQuery?.removeEventListener('change', onMotionChange)
  document.removeEventListener('visibilitychange', updatePlayback)
})
</script>

<template>
  <figure ref="root" class="tp-demo" :class="[`is-stage-${stage}`, { 'is-done': done }]" aria-labelledby="tp-demo-desc" data-no-zoom>
    <figcaption id="tp-demo-desc" class="tp-demo-sr">
      示意動畫：一份虛構的三句旁白稿「旁白.txt」。先找出會唸錯的破音字「行號」「重試」「量好」，標上該唸的注音；
      接著依引擎轉換：edge-tts 換成讀音相同的字（航號、蟲試、良好），Azure 則不換字、改送 SSML 注音。
      合成後，字幕裡的替換字還原成原字；最後比對參考音、確認三處都唸對。原文稿從頭到尾不改。
    </figcaption>

    <div class="tp-demo-card" aria-hidden="true">
      <div class="tp-demo-head">
        <svg class="tp-demo-icon" viewBox="0 0 16 16"><path d="M4 1.5h5.4L13 5.1V13a1.5 1.5 0 0 1-1.5 1.5h-7A1.5 1.5 0 0 1 3 13V3a1.5 1.5 0 0 1 1-1.5Zm5 1.3V5.5h2.7L9 2.8ZM5.5 8a.6.6 0 0 0 0 1.2h5a.6.6 0 0 0 0-1.2h-5Zm0 2.4a.6.6 0 0 0 0 1.2h3.4a.6.6 0 0 0 0-1.2H5.5Z" /></svg>
        <span class="tp-demo-file">旁白.txt</span>
        <span class="tp-demo-meta">3 句</span>
        <span class="tp-demo-tag">台灣華語</span>
      </div>

      <ol class="tp-demo-track">
        <li v-for="(s, i) in steps" :key="s.label" :class="`is-${s.state}`">
          <span class="tp-demo-dot">
            <svg v-if="s.state === 'done'" viewBox="0 0 16 16"><path d="M6.4 11.2 3.2 8l1.1-1.1 2.1 2.1 5.3-5.3 1.1 1.1z" /></svg>
            <template v-else>{{ i + 1 }}</template>
          </span>
          <span class="tp-demo-step">{{ s.label }}</span>
        </li>
      </ol>

      <div class="tp-demo-stack tp-demo-panel-title">
        <span :class="{ 'is-on': view === 'script' && stage === 0 }">原文稿</span>
        <span :class="{ 'is-on': view === 'script' && stage === 1 }">原文稿<em>找到 {{ foundCount }} 處</em></span>
        <span :class="{ 'is-on': view === 'script' && stage === 2 && !azure }">送進 edge-tts 的稿子<em class="is-alt">同音字替換</em></span>
        <span :class="{ 'is-on': view === 'script' && azure }">送進 Azure 的稿子<em class="is-alt">SSML 注音</em></span>
        <span :class="{ 'is-on': view === 'synth' }">合成</span>
        <span :class="{ 'is-on': view === 'subs' && stage === 4 }">字幕（旁白.srt）</span>
        <span :class="{ 'is-on': view === 'subs' && stage === 5 }">字幕（旁白.srt）<em>唸對 {{ okCount }}／3</em></span>
      </div>

      <div class="tp-demo-stack tp-demo-panel">
        <!-- 文稿：破音字標注音；edge-tts 換字、Azure 不換字但加注音框 -->
        <ul class="tp-demo-lines" :class="{ 'is-on': view === 'script', 'is-azure': azure }">
          <li v-for="(l, i) in lines" :key="i">
            <span class="tp-demo-no">{{ i + 1 }}</span>
            <span class="tp-demo-text">{{ l.before }}<span class="tp-demo-hit" :class="{ 'is-found': l.found, 'is-swapped': l.swapped }"><span class="tp-demo-word"><span class="tp-demo-orig">{{ l.hit.word }}</span><span class="tp-demo-swap">{{ l.hit.swap }}</span></span><span class="tp-demo-read">{{ l.hit.reading }}</span></span>{{ l.after }}</span>
          </li>
        </ul>

        <!-- 合成：波形與進度 -->
        <div class="tp-demo-synth" :class="{ 'is-on': view === 'synth' }">
          <div class="tp-demo-synth-row">
            <span class="tp-demo-chip">edge-tts</span>
            <span class="tp-demo-voice">zh-TW 聲音</span>
            <span class="tp-demo-clock">{{ synthClock }}</span>
          </div>
          <svg class="tp-demo-wave" :viewBox="`0 0 ${WAVE_W} ${WAVE_H}`" preserveAspectRatio="none">
            <rect v-for="(b, i) in bars" :key="i" :x="b.x" :y="b.y" :width="BAR_W" :height="b.h" rx="2" :class="{ 'is-done': b.done }" />
          </svg>
          <div class="tp-demo-synth-out">
            <span>旁白.mp3</span><span>旁白.srt</span>
          </div>
        </div>

        <!-- 字幕：先帶著替換字，再還原成原字，最後確認唸對 -->
        <ul class="tp-demo-subs" :class="{ 'is-on': view === 'subs' }">
          <li v-for="(l, i) in lines" :key="i" :class="{ 'is-ok': l.ok }">
            <span class="tp-demo-time">{{ l.time }}</span>
            <span class="tp-demo-text">{{ l.before }}<span class="tp-demo-fix" :class="{ 'is-restored': l.restored }"><span class="tp-demo-orig">{{ l.hit.word }}</span><span class="tp-demo-swap">{{ l.hit.swap }}</span></span>{{ l.after }}</span>
            <span class="tp-demo-ok">
              <svg viewBox="0 0 16 16"><path d="M6.4 11.2 3.2 8l1.1-1.1 2.1 2.1 5.3-5.3 1.1 1.1z" /></svg>
              {{ l.hit.reading.split(' ')[0] }}
            </span>
          </li>
        </ul>
      </div>

      <div class="tp-demo-stack tp-demo-status">
        <span v-for="(s, i) in STATUS" :key="s.text" :class="{ 'is-on': !done && statusIndex === i }">{{ s.text }}</span>
        <span class="tp-demo-final" :class="{ 'is-on': done }">
          <svg class="tp-demo-icon" viewBox="0 0 16 16"><path d="M6.4 11.2 3.2 8l1.1-1.1 2.1 2.1 5.3-5.3 1.1 1.1z" /></svg>
          <strong>3 處都唸對</strong><span>字幕是原字，原文稿沒改</span>
        </span>
      </div>
    </div>

    <div class="tp-demo-controls">
      <button v-if="!reducedMotion" type="button" class="tp-demo-pause" :aria-pressed="userPaused" @click="togglePause">
        {{ userPaused ? '繼續播放' : '暫停動畫' }}
      </button>
      <span v-else class="tp-demo-still-note">已依你的系統設定停止動畫</span>
    </div>
  </figure>
</template>
