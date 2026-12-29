---
title: AI 讀音校對
description: 由執行 skill 的 AI（Claude Code、Codex）在對話裡逐處判斷讀音、腳本把關；腳本與讀音校正工具都不呼叫任何 LLM、不需要金鑰。標註檔、對照規則、套用方式與限制。
---

# AI 讀音校對

**這頁幫你做到**：讓執行 skill 的 AI 逐處判斷詞表沒涵蓋的讀音，再由腳本把關、列出要你聽的地方。

- **誰判斷**：執行 skill 的 AI 本身（Claude Code、Codex）。**腳本不呼叫任何 LLM、不需要金鑰**；AI 讀稿件、填標註檔，腳本負責檢查格式與對照。
- **在哪裡做**：在 Claude Code 或 Codex 的對話裡（tts-polyphone skill 裝在 skills 資料夾）。首頁說的「Claude Code、Codex 都能用」指的就是 skill。**讀音校正工具不做 AI 校對**：它不需要、也不呼叫任何 AI，只讀 AI 在這裡填好的標註檔。
- **原文稿與字幕都不改**：標註檔 `<稿>.readings.tsv` 是另外產生的。
- **什麼時候值得做**：新稿件、詞表沒涵蓋的領域（專有名詞多）；選 Azure 時建議做。

## 步驟

<StepFlow :steps="[
  { title: '產生標註檔', text: 'review prepare 列出要判斷的位置、前後文、詞表已涵蓋的讀音；長稿分段。' },
  { title: 'AI 逐處判斷', text: '填建議讀音（注音含聲調）、信心（high／medium／low）、理由；不確定就填 low。' },
  { title: '腳本把關', text: 'review check 擋格式、注音、位置錯，並和詞表、教育部、g2pW、讀音標準對照。' },
  { title: '套用', text: 'apply --readings：Azure 逐處包注音；edge-tts 用同音字逐處替換。' },
  { title: '試聽確認', text: '意見不同或信心低的列進試聽清單；確認後要記成詞表才用 learn。' }
]" />

```bash
P="python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py"
$P review prepare 稿.txt                         # → 稿.readings.tsv（要判斷的位置、前後文）
#   （AI 逐列填「建議讀音」「信心」「理由」）
$P review check 稿.txt 稿.readings.tsv            # 不合格 exit 1：修標註檔再跑
$P apply --mode ssml-sapi --readings 稿.readings.tsv 稿.txt 稿.ssml   # Azure
$P apply --readings 稿.readings.tsv 稿.txt 稿.tts.txt                 # edge-tts（同音字替換）
```

## 對照規則

- 要判斷的位置：高風險字與同音字參考表裡的字（`--scope`、`--chars` 可改）。
- `review check` 把 AI 的讀音和四層詞表、教育部讀音、g2pW、讀音標準對照，**意見不同或信心 low 的列進試聽清單**。
- **詞表優先**：AI 與詞表讀音不同時以詞表為準，並列出衝突，讓你決定要不要改詞表。

## 套用方式

| 引擎 | 怎麼套 | 注意 |
|---|---|---|
| Azure（`ssml-sapi`） | 逐處包 `<phoneme alphabet="sapi">` 注音 | 最準 |
| edge-tts（`substitute`） | 用同音字參考表逐處替換 | 會換掉很多字、可能改變斷詞語調；找不到合適的字就不換、列進試聽清單。只在需要時用 |

## 限制

- **AI 也會判錯**：一定要對照與試聽，不要直接相信標註檔。
- 校對結果**不自動寫入詞表**：確認後才用 `learn` 記錄（[詞表與讀音標準](/features/lexicon#add)）。
- 讀音校正工具會列出 AI 信心低、意見不同、與詞表衝突的位置，可以在瀏覽器裡逐處確認（[讀音校正工具](/usage/proofread)）。明細的「AI 建議」只來自工作資料夾裡的 `<稿>.readings.tsv`；只有影片＋字幕、用「匯入並檢查」開的資料夾沒有這一步，所以顯示「—」。
