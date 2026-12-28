---
title: Azure AI Speech
description: Azure AI Speech 用 SSML 注音逐處指定讀音（含聲調）、不必換字；zh-TW 的 sapi 注音格式、產生 SSML、自訂詞典、合成與服務檢查、錯誤碼。
---

# Azure AI Speech

**這頁幫你做到**：用 Azure 逐字指定讀音與聲調，不必換字、字幕也不必還原。

金鑰與區域的設定、費用提醒見 [Azure 設定](/install/azure)。

## 四題

| 問題 | 答案 |
|---|---|
| 讀音怎麼指定 | SSML `<phoneme alphabet="sapi" ph="注音">原詞</phoneme>`（`apply --mode ssml-sapi`），不必換字；或自訂詞典（PLS） |
| 字幕從哪來 | REST 不回字幕：用**原文**另外產生（依字數比例估時間），不必還原 |
| 有沒有字級時間戳 | REST 沒有 → 稿件的驗證只出試聽清單 |
| 輸出是否確定 | 沒有驗證過：用 SSML 精確指定讀音，就不靠參考音比對判讀 |

## 什麼時候選 Azure

需要台灣口音，**而且**要逐字指定讀音與聲調：教材、朗讀、新聞類（常搭配 `moe-strict`）、專有名詞多，或做了 [AI 讀音校對](/features/ai-review)要逐處套用時。一般影片用 edge-tts 的同音字替換通常就夠。

## zh-TW 的注音格式

| 項目 | 寫法 |
|---|---|
| 符號 | 注音（ㄅㄆㄇ…）；詞表讀音直接用 |
| 一聲 | 不標 |
| 二、三、四聲 | `ˊ` `ˇ` `ˋ` |
| 輕聲 | `˙` 寫在**音節後面**（詞表寫在前面，產 SSML 時自動移到後面） |
| 多字詞 | 音節以空白分隔，例 `<phoneme alphabet="sapi" ph="ㄏㄤˊ ㄏㄠˋ">行號</phoneme>`；音節數必須等於原詞的漢字數 |
| 拼音 | **不要用**：zh-TW 送拼音會回 HTTP 400 |

## 產生 SSML

```bash
P="python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py"
$P apply --mode ssml-sapi 稿.txt 稿.ssml [--voice zh-TW-YunJheNeural] [--rate=-5%] [--sentence-break 300ms]
$P apply --mode ssml-sapi --readings 稿.readings.tsv 稿.txt 稿.ssml     # 套用 AI 讀音校對的結果
```

- 命中處包 phoneme，其餘文字做 XML 跳脫；`--rate`、`--pitch` 包 `<prosody>`（負值寫 `--rate=-5%`）；`--sentence-break` 在句末插停頓。
- 範例在 skill 的 `adapters/azure/examples/`（含「行號」「第一行」「重試」）。

## 自訂詞典（PLS）

```bash
$P pls --out lexicon.pls
```

- 同一批詞在大量稿件裡都要唸同一個讀音時用（全域套用），SSML 用 `<lexicon uri="…"/>` 引用。
- 限制：網址要公開可讀；檔案 ≤ 100 KB；Azure 以網址快取最多 15 分鐘；有上下文條件、單字、同詞多讀音的詞條不能放進詞典（自動略過並列警告，這些用 SSML phoneme）。

## 合成（文稿）

```powershell
powershell -ExecutionPolicy Bypass -File "<skill 資料夾>\adapters\azure\tts-azure.ps1" -Source text\ -OutDir out\ -DryRun   # 先看：不連網、不讀金鑰
powershell -ExecutionPolicy Bypass -File "<skill 資料夾>\adapters\azure\tts-azure.ps1" -Source text\ -OutDir out\ [-Voice zh-TW-YunJheNeural] [-UseReadings]
```

- 輸出 `<稿件>.ssml`、`.wav`、`.srt`（估計的時間）。單次合成超過 10 分鐘的音訊會被截斷：長稿要拆。
- 由 AI 的工具呼叫執行時是非互動：找不到金鑰會立刻 exit 5 並印提示，不會卡住。
- macOS、Linux 有 bash 版 `adapters/azure/tts-azure.sh`（選項用環境變數）。

現成影片的整支重配音用 `media fix --mode c --engine azure`（[只有影片＋字幕](/usage/existing-media#fix)）。

## 檢查服務 {#check}

```bash
$P azure check        # 三平台：換存取權杖 → 讀語音清單（要有 zh-TW 聲音）；不合成、不收費
```

Windows 另有 `adapters/azure/check-azure.ps1`（加 `-Synth` 合成一句，會產生少量費用）。

| 狀態 | 原因 | 怎麼修 |
|---|---|---|
| 連不上 | 區域名稱錯、網路或 proxy | 核對區域拼字（例 `eastasia`）與網路 |
| 400 | SSML 不合法（zh-TW 用了拼音） | 改用注音 |
| 401 | 金鑰錯，或金鑰與區域不符 | 在入口網站「金鑰與端點」核對後重新設定 |
| 403 | 沒有權限：資源停用、訂用帳戶限制 | 確認資源狀態與區域 |
| 404 | 區域名稱錯，或該區域沒有這個服務 | 改區域 |
| 429 | 額度或速率超過（免費層額度用完、呼叫太快）；標準聲音也可能是那個區域的聲音後端容量不夠 | 等一下再試或升級定價層；1.2.1 起依定價層配速、照 `Retry-After` 等（[Azure 設定 › 配速](/install/azure#pace)） |
| 5xx | 服務端錯誤 | 稍後再試 |

任何輸出都不含金鑰。

## 已知限制

- 輕聲的位置、一聲要不要寫 `ˉ`、自訂詞典裡多音節的分隔符號，對合成結果有沒有差異還沒有逐一實測。
- 真實 Azure 只用一段短素材、一個聲音實測過；其他見 [Azure 設定 › 已知限制](/install/azure#limits)。
