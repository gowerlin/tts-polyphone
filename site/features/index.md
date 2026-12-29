---
title: 功能總覽
description: tts-polyphone 的功能一覽：找出會唸錯的破音字、同音字替換稿與 SSML 注音、字幕還原與檢查、驗證與試聽、詞表四層、AI 讀音校對、現成影片的檢查與修正、讀音校正工具。
---

# 功能總覽

**這頁幫你做到**：一次看完 tts-polyphone 能做什麼，再點進你要的細節。

讀音是語言的事實、與引擎無關；「怎麼讓引擎唸對」才因引擎而異。所以 tts-polyphone 分兩半：**核心**只管「哪裡、該唸什麼」（詞表、比對、字幕），**轉接**管「怎麼送進引擎、字幕怎麼回來、能不能驗證」。

## 核心功能

| 功能 | 一句話 | 細節 |
|---|---|---|
| 找出會唸錯的地方 | 讀音詞表與上下文規則找出破音字；進階的 `detect` 再用 g2pW 模型與教育部辭典給每處預期讀音 | [詞表與讀音標準](/features/lexicon) |
| 同音字替換稿 | 不收 SSML 的引擎（edge-tts），把破音字換成讀音相同、等長的字送出 | [文稿配音](/usage/script) |
| SSML 注音 | Azure 逐處送 `<phoneme alphabet="sapi">` 注音（含聲調），不必換字 | [Azure AI Speech](/engines/azure) |
| 字幕還原與檢查 | 替換稿產生的字幕自動還原成原字；`check` 確認字幕裡沒有替換字。6 種字幕格式 | [文稿配音 › 字幕](/usage/script#subs) |
| 確認唸對 | 同音字參考音比對（三級門檻）＋試聽清單＋人耳試聽 | [怎麼確認唸對](/features/verify) |
| 詞表四層 | 固定詞表 → 累積詞表 → 自訂詞彙表 → 專案詞表；你改的讀音不會被 skill 更新覆蓋 | [詞表與讀音標準](/features/lexicon) |
| 讀音標準 | `common`（接受台灣常用讀法，預設）或 `moe-strict`（只認教育部讀音） | [詞表與讀音標準](/features/lexicon#standard) |
| AI 讀音校對 | 執行 skill 的 AI 逐處判斷讀音，腳本把關；腳本不呼叫任何 LLM | [AI 讀音校對](/features/ai-review) |

## 只有影片＋字幕時（1.1.0 起）

| 功能 | 一句話 |
|---|---|
| 匯入 | 字幕當原稿，抽出音軌、校正句子時間，原檔不動 |
| 檢查原片讀音 | 比對到原 edge-tts 聲音就自動檢查（L1），比對不到只出試聽清單附影片片段（L3） |
| A 修正稿 | 替換稿或 SSML＋照字幕條目的對照表，交回原流程重產 |
| C 整支重配音 | 依段合成、自驗，每條字幕起點不動（字幕沿用原檔、影片不延長）、量測語速，產生新影片；沒有漢字的條目也配音；edge-tts 或 Azure |

說明見[只有影片＋字幕](/usage/existing-media)。

## 引擎與設定

| 功能 | 一句話 | 細節 |
|---|---|---|
| edge-tts 完整範例 | 套詞表 → 合成 → 字幕還原 → 檢查 → 截短偵測，一支腳本做完 | [edge-tts](/engines/edge-tts) |
| Azure | SSML 轉接、金鑰儲存三平台（Windows DPAPI、macOS 鑰匙圈、Linux 權限 600）、服務檢查 | [Azure 設定](/install/azure) |
| g2pW 模型一行下載 | 先預覽來源、授權、大小、位置，你同意才下載；可續傳、核對 SHA-256 | [g2pW 模型下載](/install/g2pw) |
| 其他引擎 | piper 與其他有文字輸入的引擎：四題檢查清單決定怎麼接 | [其他引擎](/engines/other) |

## 讀音校正（附屬工具）

在瀏覽器裡逐處確認讀音、單句重合成再聽、自動存檔與接續；影片的輸出直接套用確認的讀音，也可以把確認的讀音寫進詞表；只有影片＋字幕的資料夾也能開，可以在網頁裡設定 Azure 金鑰、下載教育部辭典。讀音校正不需要、也不呼叫任何 AI（AI 讀音校對在 Claude Code 或 Codex 的對話裡做）。見[讀音校正工具怎麼用](/usage/proofread)。

## 需要什麼才能用

- **核心**（`apply`、`restore-subs`、`check`、`subs`、`review`、`learn`、`lexicon`、`model`、`azure`、`moe download`／`moe status`）只用 Python 標準函式庫（教育部辭典建索引時另由 `uv` 臨時下載 openpyxl）。
- **偵測與驗證**（`detect`、`verify`）與影片功能要臨時套件（g2pW、edge-tts、librosa…，由 `uv` 臨時下載）與 ffmpeg。
- g2pW 模型與教育部辭典資料**不在 skill 裡**：模型由你的電腦從作者發布的位置下載；教育部資料由你的電腦從教育部網站下載（一行指令或讀音校正的按鈕，見[教育部辭典下載](/install/moe)），只在本機查詢。
