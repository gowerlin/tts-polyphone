---
title: 常見問題
description: tts-polyphone 會不會上傳、要不要付費、哪些情境不適用、模型與金鑰放哪、改了讀音沒生效、字幕出現奇怪的同音字等常見問題與疑難排解。
---

# 常見問題

**這頁幫你做到**：快速找到常見疑問的答案；找不到時到 GitHub repo 開 issue（<RepoLink>GitHub repo</RepoLink>）。

## 會不會上傳？ {#upload}

- **skill 的腳本在你的電腦上跑**，不會把文稿送到這個網站或作者那裡。
- **你選的 TTS 引擎會收到要合成的文字**：edge-tts 送到 Microsoft 的朗讀服務；Azure 送到你自己的 Azure 資源。這是合成本身的需要。
- **AI 讀音校對**由你正在用的 Claude Code 或 Codex 讀稿件判斷（適用它們各自的條款）；tts-polyphone 的腳本不呼叫任何 LLM。
- **讀音校正工具**只接受這部電腦本身的連線；只有按「重合成」、選 L1、輸出 C、設定 Azure、下載 g2pW 模型時才連外，而且畫面都會先寫明要送什麼。
- g2pW 模型下載只從作者發布的位置下載，不送出任何內容。

## 要不要付費？

tts-polyphone 與讀音校正本身免費（MIT）。用 edge-tts 合成免費；用 Azure 依字元數計費，免費層每月有一定額度（以 [Azure 定價頁](https://azure.microsoft.com/pricing/details/speech/)為準）。整支重配音的預覽會先列出預估費用（[Azure 設定 › 費用提醒](/install/azure#cost)）。

## 哪些情境不適用？

- 英文或其他語言的發音（讀音以台灣華語為準）。
- 語音辨識（ASR）、聲音克隆。
- 沒有文字輸入的語音產生工具（例如 NotebookLM 的語音摘要）：只能在提示裡寫念法。
- piper 這類沒有台灣華語聲音的引擎：可以接，但不建議（[piper](/engines/piper)）。

## 我只有影片和字幕，沒有原稿，能用嗎？

可以（1.1.0 起）：字幕當原稿匯入，檢查原片讀音，再出修正稿或整支重配音。見[只有影片＋字幕](/usage/existing-media)。

## 字幕出現「航號」「蟲試」這種奇怪的字？

那是送給 edge-tts 的**替換字**（讀音相同的字），字幕要還原成原字：`restore-subs` 之後再 `check`。用 skill 的 edge-tts 範例腳本時這兩步已經內建。還原後仍有替換字時 `check` 會 exit 1 並列出位置。

## 改了詞表，下一次還是唸錯？

- 確認改的是**共用區的自訂詞彙表**，不是 skill 資料夾裡的 `data/`（那裡會被更新覆蓋）。
- 看採用了哪一層：`polyphone.py lexicon --show-layers --word <詞>`。同一個詞與上下文只採用最優先的那層。
- 詞條的「適用」欄要含你用的聲音（例 `edge-tts:zh-TW-HsiaoChenNeural`），或寫 `*`。
- 改完要對稿件重跑 `apply` → 重新合成 → `check`。

## 換了聲音，原本修好的地方又唸錯？

詞表裡「要不要換字」是**某個聲音的實測結果**，換聲音不一定成立；起始詞表全部是 edge-tts HsiaoChen 實測的，換聲音時預設不套用。用新聲音重新驗證後，把新聲音加進詞條的「適用」欄。

## 模型、金鑰、詞表放在哪？

都在**共用區** `~/.tts-polyphone/`（Windows `%USERPROFILE%\.tts-polyphone\`），Claude Code、Codex 與讀音校正共用：

| 東西 | 位置 |
|---|---|
| 累積詞表、自訂詞彙表 | `lexicon-learned.tsv`、`lexicon-custom.tsv`（另有對應的 `policy-*.tsv`） |
| Azure 金鑰 | Windows `azure-speech.key.dpapi`；macOS 系統鑰匙圈；Linux `azure-speech.key`（權限 600，沒有加密） |
| g2pW 模型 | `models/G2PWModel/` |

安裝、更新、移除 skill 或讀音校正都不會動共用區（[升級與移除](/install/upgrade)）。

## 「找不到 g2pW 模型」？

只有偵測（`detect`）與影片的「匯入並檢查」要用模型。執行 `polyphone.py model download` 先看預覽，再加 `--yes` 下載；或在讀音校正按「下載 g2pW 模型」。已經有模型時用 `--model` 或 `TTS_POLYPHONE_G2PW_MODEL` 指定。見 [g2pW 模型下載](/install/g2pw)。

## Azure 回 401？

金鑰錯，或金鑰與區域不符。在 Azure 入口網站 Speech 資源的「金鑰與端點」核對，再用讀音校正的「Azure…」→「更換」或 `polyphone.py azure set` 重新設定（新的組合先檢查，通過才覆寫）。其他狀態碼見 [Azure AI Speech › 檢查服務](/engines/azure#check)。

## 環境變數設了 Azure 金鑰，網頁存的沒有作用？

讀取順序是環境變數 `AZURE_SPEECH_KEY`／`AZURE_SPEECH_REGION` → 共用區 → 互動輸入。環境變數有設時會蓋過共用區；讀音校正的畫面會寫明。要用網頁存的值，先移除環境變數。

## 可以請 AI 幫我輸入金鑰嗎？

不要。不要把金鑰貼進對話：請在自己的終端機執行 `polyphone.py azure set`（Claude Code 可以用 `!` 開頭在本 session 執行），或用讀音校正的「Azure…」。AI 不解密、不讀出金鑰，只用 `azure status`、`azure check` 看狀態。

## edge-tts 出現「No audio was received」？ {#no-audio}

edge-tts 的服務結束了請求卻沒有給音訊（`NoAudioReceived`）。最常見的是 `zh-TW-YunJheNeural` 用了非預設的語速、音高或音量，或某些句子這個聲音給不出來；只有標點、空白的文字也一定沒有音訊。這不是金鑰或網路設定的問題。

- 合成稿件時：改用 `+0%` 或換聲音（HsiaoChen、HsiaoYu 任何語速都正常）。1.2.1 起 skill 會自動用 `+0%` 再試一次，確認是語速的問題就停下並寫原因。
- 檢查影片時：合成不到參考音的地方標「參考音合成失敗」列試聽，請用耳朵確認。
- 換聲音也一直失敗，可能是服務暫時擋下：等一下再重跑（已合成的不會重送），或把配速調慢。細節見 [edge-tts › 拿不到音訊](/engines/edge-tts#no-audio)。

## 影片的檢查跑很久？

L1 要用 edge-tts 合成很多參考音：上百句的影片要幾分鐘到十幾分鐘。1.2.1 起合成有配速（預設同時 2 個、間隔 0.5 秒），每 15 秒印一行進度與預估剩餘時間；停下或中斷後重跑只送還沒合成的。要調整同時數與間隔，用 `--jobs`、`--edge-gap`、`--edge-stop` 或對應的環境變數（[edge-tts › 配速](/engines/edge-tts#pace)）。只要試聽清單、不想等的話，改用 L3（不呼叫 TTS）。

## Azure 的整支重配音很慢？

1.2.1 起 tts-polyphone 預設當你的 Azure 資源是免費層 F0（每 60 秒最多 20 次請求），所以一次送 1 個、間隔 3.2 秒。資源是標準層 S0 時，加 `--azure-plan s0` 或設環境變數 `TTS_POLYPHONE_AZURE_PLAN=s0`（[Azure 設定 › 配速](/install/azure#pace)）。

## 自動判讀說「無法確定」很多？

正常：自動判讀約三成是 unsure，門檻也只對 edge-tts HsiaoChen `+0%` 校準過。這些位置一定要人耳聽，用[讀音校正工具](/usage/proofread)最方便。

## 讀音校正打不開，或說 tts-polyphone 太舊？

- 讀音校正要 tts-polyphone <TpVersion product="proofread-min-skill" /> 以上；太舊時安裝程式與每次開啟都會停下並提示。
- skill 裝在別的位置：設環境變數 `TTS_POLYPHONE_SKILL`，或重新執行安裝程式加 `-Skill <資料夾>`。
- 選到的資料夾裡要有稿件與校對結果，或影片＋同名字幕；一支影片有兩個以上同名字幕時不猜，請只留一個。
- 畫面出現「連不上讀音校正：服務已經結束」：分頁開著時服務不會自己結束（1.2.4 起）；被系統或工作管理員結束時，從右鍵「傳送到 → 讀音校正」（macOS 拖到 `.app`）重新開啟，進度都在。
- 升級後頂端提示版號不同：按 Ctrl+F5 重新整理。

## 讀音校正為什麼沒有 AI 的設定？ {#proofread-ai}

因為讀音校正**不需要、也不呼叫任何 AI**：它在瀏覽器裡直接執行 tts-polyphone skill 的腳本。「Claude Code、Codex 都能用」指的是 skill——[AI 讀音校對](/features/ai-review)是在 Claude Code 或 Codex 的對話裡由 AI 做的，AI 把結果填進工作資料夾的 `<稿>.readings.tsv`。讀音校正明細的「AI 建議」只來自這個檔；只有影片＋字幕、用「匯入並檢查」開的資料夾沒有這一步，所以顯示「—」。

## 升級後第一次做整支重配音，為什麼有些段重新合成？ {#resynth}

新版改了送出的內容：用 Azure 時一句話跨好幾條字幕的段加了停頓、原片有停頓但新聲音連著唸的地方加了逗號、沒有漢字的條目（「OK」「2026」）也配音。這幾段要重新合成，**用 Azure 時會重新計費**（預覽會先列出字數與預估費用）；其他段用快取，字界與條目起點的快取在本機重算、不重送。見[升級與移除 › 從 1.2.1 升級](/install/upgrade#from-1-2-1)。

## 整支重配音說「放不下」？ {#nofit}

每條字幕起點不動時，每條最多加快 15%；加速到 1.15 倍仍超過可用時間（到下一條起點前留 0.15 秒）的條目會列出來，照這個語速不會產出。先「量測語速」（沒量測時預覽是估計）；仍放不下就改稿縮短、改詞表，或改用手動語速、舊的段對齊（`--align segment`）。

## macOS 可以用嗎？

skill 的核心是 Python 標準函式庫，macOS 照常可用；Azure 金鑰在 macOS 存進系統鑰匙圈。讀音校正有 macOS 安裝程式（`讀音校正.app`），但 `.app`、鑰匙圈與影片功能**還沒有在真的 Mac 上實測**。

## 為什麼網站上沒有試聽音檔？

edge-tts 與 Azure 合成出來的音訊能不能轉散布，還沒有評估過服務條款，所以這個網站與 repo 都不放合成的音檔。
