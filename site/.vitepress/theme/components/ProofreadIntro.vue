<script setup lang="ts">
import { withBase } from 'vitepress'
import ReleaseDownload from './ReleaseDownload.vue'
import TpVersion from './TpVersion.vue'

// 首頁的「讀音校正」介紹：左文右圖（窄螢幕上下）。版號與下載讀 tp-release.json
const points = [
  { icon: '🔊', text: '一處一處聽、一處一處決定' },
  { icon: '🔁', text: '選好讀音，單句重合成再聽' },
  { icon: '🎬', text: '影片的輸出直接套用確認的讀音' },
  { icon: '📚', text: '確認的讀音寫進詞表' }
]
</script>

<template>
  <div class="tp-proofread">
    <div class="tp-proofread-text">
      <p>
        tts-polyphone 找出來「要人確認」的讀音，用讀音校正在瀏覽器裡逐處確認：看句子與前後文、聽這一句和各讀音的參考音，選定讀音後可以單句重合成再聽；自動存檔、關掉再開接著做；影片的輸出直接套用確認的讀音，也可以寫進詞表，下一次合成就唸對。只有影片＋字幕的資料夾也能開。在你的電腦上執行，不需要、也不呼叫任何 AI。
      </p>
      <ul class="tp-proofread-points">
        <li v-for="p in points" :key="p.text"><span aria-hidden="true">{{ p.icon }}</span>{{ p.text }}</li>
      </ul>
      <p class="tp-proofread-note">
        這是 tts-polyphone 的附屬工具：要先安裝 tts-polyphone <TpVersion product="proofread-min-skill" /> 以上，電腦上要有 Python 3.9 以上。
      </p>
      <ReleaseDownload product="proofread" compact />
      <div class="tp-proofread-links">
        <a class="tp-btn alt" :href="withBase('/install/proofread')">安裝</a>
        <a class="tp-btn alt" :href="withBase('/usage/proofread')">使用方法</a>
      </div>
    </div>
    <figure class="tp-proofread-shot">
      <img :src="withBase('/images/proofread/main.png')" alt="讀音校正的主畫面：左邊是要確認的地方，右邊是目前這一處的句子、候選讀音與播放按鈕" width="1440" height="900" loading="lazy" />
      <figcaption>主畫面（自己寫的示範影片與字幕）</figcaption>
    </figure>
  </div>
</template>
