---
layout: home
title: 首頁
description: 中文 TTS 配音不再把破音字唸錯：找出會唸錯的地方，轉成同音字替換稿或 SSML 注音，字幕還原成原字，再確認唸對。

hero:
  name: 中文 TTS，不再把破音字唸錯
  text: 文稿配音前，先把讀音處理好
  tagline: 「行號」唸成 ㄒㄧㄥˊ、「重試」唸成 ㄓㄨㄥˋ？tts-polyphone 用讀音詞表與上下文規則找出會唸錯的地方，依引擎換成讀音相同的字或送 SSML 注音，字幕自動還原成原字，再用參考音比對與試聽清單確認唸對。skill 在 Claude Code 與 Codex 都能用。
  actions:
    - theme: brand
      text: 安裝 skill
      link: /install/
    - theme: alt
      text: 我該從哪開始？
      link: '#start'
    - theme: alt
      text: 常見問題
      link: /faq

features:
  - icon: 📝
    title: 同音字替換稿或 SSML 注音
    details: edge-tts 這類不收 SSML 的引擎，換成讀音相同的字送出，字幕再自動還原成原字；Azure 直接逐處送注音（含聲調），不必換字。原文稿從頭到尾不改。
    link: /usage/script
    linkText: 文稿配音怎麼做
  - icon: 🎬
    title: 只有影片＋字幕也能修
    details: 手上只剩做好的影片和字幕？匯入字幕當原稿，檢查原片哪裡唸錯，再出修正稿，或整支重新配音、對齊畫面、產生新影片與新字幕。
    link: /usage/existing-media
    linkText: 現成影片怎麼修
  - icon: 🔊
    title: 讀音校正工具
    details: 要人確認的讀音，在瀏覽器裡一處一處聽、一處一處決定；選好讀音可以單句重合成再聽，影片的輸出直接套用確認的讀音，也可以寫進詞表讓下一次就唸對。不需要 AI。
    link: /usage/proofread
    linkText: 看看怎麼確認
---

<div class="tp-home">

<div class="tp-downloads">
<ReleaseDownload product="skill" compact />
<ReleaseDownload product="proofread" compact />
</div>

## 我該從哪開始？ {#start}

| 你手上有 | 從這裡開始 | 會得到 |
|---|---|---|
| 要送 TTS 的文稿（一份稿件一個 `.txt`） | [文稿配音](/usage/script) | 送進引擎的替換稿或 SSML、還原成原字的字幕、試聽清單 |
| 已經做好的影片（或音檔）＋字幕 | [只有影片＋字幕](/usage/existing-media) | 原片哪裡唸錯的清單；修正稿，或整支重新配音的新影片與新字幕 |
| tts-polyphone 列出「要人確認」的讀音 | [讀音校正工具](/usage/proofread) | 逐處確認的讀音（影片的輸出直接套用，也可以寫進詞表） |

還沒決定用哪個 TTS 引擎：先看 [TTS 引擎對照](/engines/)。免費、有完整範例的是 edge-tts；要逐字指定聲調、台灣口音的是 Azure（付費）。

## 四個步驟

<StepFlow :steps="[
  { title: '安裝 skill', text: '下載 zip、解開，把 tts-polyphone 資料夾放進 Claude Code 或 Codex 的 skills 資料夾。' },
  { title: '請 AI 處理文稿', text: '在 Claude Code 或 Codex 裡說「這份稿要用 edge-tts 配音，先處理破音字」。skill 會盤點稿件、套詞表、產生替換稿。' },
  { title: '合成與還原字幕', text: '照範例腳本合成；字幕裡的替換字自動還原成原字，再檢查一次。' },
  { title: '確認唸對', text: '看試聽清單、聽參考音；確認的讀音記進詞表，下一份稿件就唸對。' }
]" />

**AI 在哪裡用到**：「Claude Code、Codex 都能用」指的是 **tts-polyphone skill**——把它裝進 skills 資料夾，在對話裡請 AI 處理；[AI 讀音校對](/features/ai-review)也是在這裡由 AI 做的。**[讀音校正工具](#proofread)不需要、也不呼叫任何 AI**：它在瀏覽器裡直接執行 skill 的腳本，所以畫面上沒有 AI 的設定。明細的「AI 建議」只來自工作資料夾裡 AI 填好的 `<稿>.readings.tsv`；影片的「匯入並檢查」沒有這一步，所以顯示「—」。

## 讀音校正（附屬工具） {#proofread}

<ProofreadIntro />

## 只處理台灣華語

- **讀音以台灣華語為準**：詞表、讀音標準（`common`／`moe-strict`）與同音字參考表都是依台灣華語寫的。英文或其他語言的發音、語音辨識（ASR）、聲音克隆都不在範圍內。
- **沒有文字輸入的語音產生工具不適用**（例如 NotebookLM 的語音摘要）：沒有地方指定讀音，只能在提示裡寫念法。
- **你的文稿不會被上傳到這個網站或作者**：skill 在你的電腦上跑；只有你選的 TTS 引擎（例如 edge-tts、Azure）會收到要合成的文字。詳見[常見問題](/faq#upload)。

## 開發方式 {#how-we-build}

tts-polyphone（skill 與讀音校正）是用 <DevTools /> 協作開發的：Control Tower 負責把需求拆成工單、派工，並留下每一次的驗收紀錄；Better Agent Terminal 負責同時開好幾個 AI 工作分頁，讓不同的工作並行。兩個工具都有自己的介紹網站。

</div>
