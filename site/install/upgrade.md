---
title: 升級與移除
description: tts-polyphone 與讀音校正的升級、退回舊版與移除；共用區（詞表、金鑰、模型）在每種情況下怎麼處理。
---

# 升級與移除

**這頁幫你做到**：換成新版、需要時退回舊版，或完整移除，而且不弄丟你的詞表、金鑰與模型。

先記住一件事：**你的資料都在共用區**（`~/.tts-polyphone/`，Windows `%USERPROFILE%\.tts-polyphone\`）：累積詞表、自訂詞彙表、Azure 金鑰、g2pW 模型、教育部辭典。升級、退回、移除 skill 或讀音校正，都不會動共用區。

從 1.2.1 直接升到最新版：見[從 1.2.1 升級到最新版](#from-1-2-1)。

## 升級 skill

1. 把 Claude Code（`~/.claude/skills/tts-polyphone/`）與 Codex（`~/.codex/skills/tts-polyphone/`）現有的 `tts-polyphone/` **整個移到別處備份**。
2. 放上新版 zip 解開的 `tts-polyphone/`。目錄裡只留新版的檔，**不要把新檔蓋在舊目錄上**（舊版多出來的檔會留著）。
3. 開一個新的 session。

- 先前存的 Azure 金鑰照舊能用（Windows 的 DPAPI 檔格式沒變）。
- macOS：1.1.x 的明碼金鑰檔在第一次讀到時會提示搬進鑰匙圈（`polyphone.py azure migrate` 或 `set-azure-key.sh --migrate`），你同意才搬。
- skill 資料夾裡的固定詞表會換成新版；你自己改的讀音在共用區的自訂詞彙表，不受影響。
- 從 1.2.0 升級到 1.2.1：工作資料夾與合成快取照舊能用；1.2.0 留下的空音檔快取會自動重新合成。

## 升級讀音校正

**先升級 skill**，再執行新版安裝包裡的安裝程式（Windows `install.cmd`，macOS `install.command`）。

- 安裝前先在讀音校正按「儲存」（或 Ctrl+S），再**關掉讀音校正的分頁**：安裝程式會先結束執行中的服務，開著的分頁會寫「讀音校正正在關閉」。
- 程式換成新版；各工作資料夾的校正進度（`state\`）與 `config.json` 的其他設定（例如指定的 g2pW 模型資料夾）都保留。
- 安裝後重新從右鍵「傳送到 → 讀音校正」（macOS 拖到 `.app`）開啟。頂端提示「網頁程式和服務的版號不同」時按 Ctrl+F5 重新整理。
- skill 舊一點也能裝新版讀音校正，要新 skill 的功能會灰掉並寫出要哪一版（見[版本相容](/install/proofread#compat)）；skill 還是 1.0.0 時安裝程式會停下並提示，不寫任何檔。

## 從 1.2.1 升級到最新版（skill <TpVersion />、讀音校正 <TpVersion product="proofread" />） {#from-1-2-1}

1.2.1 之後的版本（skill 1.2.2～1.2.7、讀音校正 1.2.2～1.2.8）沒有另發 Release，直接從 1.2.1 升到最新版即可，不必逐版升。

1. **先存檔、關掉分頁**：讀音校正按「儲存」，關掉所有讀音校正的分頁；有背景工作（輸出、匯入並檢查、下載）在跑的話等它做完。
2. **升級 skill**：照上面〈升級 skill〉，Claude Code 與 Codex 兩端都換成 <TpVersion />。
3. **升級讀音校正**：執行新版安裝包的安裝程式。進度、設定、共用區的詞表與金鑰都保留，影片**不必重新匯入**。
4. **開一個新的 Claude Code／Codex session**，讀音校正從右鍵（macOS 拖放）重新開啟；頂端應寫「<TpVersion product="proofread" /> · skill <TpVersion />」。

升級後第一次做現成影片的整支重配音（C）時：

- **快取在本機重算，不連網**：條目起點的快取（`<檔名>.cue-times.json`）重算；Azure 舊快取的字級時間用快取的音檔重估，**不重送 Azure**。
- **部分段會重新合成**，其他段用快取：
  - 用 Azure、一句話跨好幾條字幕（句中的條目界加了停頓）的段；
  - 原片在條目界停了、新聲音卻連著唸（送出的文字加了逗號）的段；
  - 有「OK」「2026」這類沒有漢字、要配音的條目的段。

  這幾段送出的內容變了，所以要重新合成；**用 Azure 時這幾段會重新計費**（預覽會列出要送的字數與預估費用，先看過再執行）。edge-tts 免費，只是要多花一點時間。
- 每條字幕起點不動是 C 的新預設：字幕檔沿用原檔、影片不延長。想照 1.2.1 的段對齊做，選「舊的段對齊」（指令是 `--align segment`）。
- 條目起點可能和以前差一點（不再被吸到前一條的逗號），同一支影片的尾字檢查也可能多列出幾條：照試聽清單聽過即可。
- 已確認的讀音在下一次輸出就會直接套用，不必先匯入詞表。
- 要用讀音標準 `moe-strict`：照[教育部辭典下載](/install/moe)下載辭典；之前匯入的影片在讀音校正按「用教育部索引重算…」。

## 退回舊版

| 要退回 | 做法 | 注意 |
|---|---|---|
| skill | 把兩端的 `tts-polyphone/` 移走，放回備份（或解開舊版 zip） | **macOS 已經搬進鑰匙圈的金鑰，1.1.x 讀不到**（1.1.x 只讀明碼檔）：退回前先記下金鑰，退回後用舊版的 `set-azure-key.sh` 重輸，或用環境變數 `AZURE_SPEECH_KEY`。Windows 的金鑰舊版照樣讀得到 |
| 讀音校正 | 執行舊版安裝包的安裝程式 | 同樣換掉程式、保留進度與設定；進度檔格式相同 |

- 新版讀音校正搭舊一點的 skill 照常可用（新功能灰掉），所以只退 skill 也可以。
- 退回 1.1.0 以前的 skill 後，已經下載到共用區的 g2pW 模型要用 `--model` 或 `TTS_POLYPHONE_G2PW_MODEL` 指定。
- 退回 1.2.5 以前的 skill 後，共用區的教育部索引（`moe/index.json`）不會被自動找到，要用 `--moe` 指定；專案裡的 `moe/index.json` 照舊有效。

## 移除

### skill

刪掉兩端的 `tts-polyphone/` 資料夾即可。**不會刪**共用區的詞表、Azure 金鑰（macOS 鑰匙圈裡的也不會）與 g2pW 模型。

- 要一起刪 Azure 金鑰：移除**前**先執行 `polyphone.py azure remove`（或在讀音校正按「Azure…」→「刪除…」）。
- 要刪 g2pW 模型：刪掉共用區裡的 `models/G2PWModel/`（約 606 MB）。要不要刪由你決定。
- 要刪教育部辭典：刪掉共用區裡的 `moe/`（原始檔與索引）。

### 讀音校正

- **Windows**：執行安裝包裡的 `uninstall.cmd`；安裝包已經刪掉時，對 `%LOCALAPPDATA%\tts-polyphone-proofread\uninstall.ps1` 按右鍵 →「用 PowerShell 執行」（加 `-Quiet` 不詢問）。
- **macOS**：在安裝包裡的 `uninstall.command` 上按右鍵 →「打開」，或執行 `bash ~/Library/Application\ Support/tts-polyphone-proofread/uninstall.sh`。

移除程式會停止執行中的服務，刪除程式、設定與右鍵「傳送到」（macOS 是 `.app`），並問要不要刪除校正進度（含重合成的音檔與匯入前的備份；**預設保留**）。共用區、tts-polyphone skill 與各工作資料夾的檔案都**不會刪**。

## 工作資料夾裡的檔

tts-polyphone 在工作資料夾裡建的 `.tts-polyphone/`（報告、快取、中間檔）與 `fixed/`（影片的輸出）是你的檔案，移除程式不會動。不需要時自己刪除；用 git 管理稿件時，記得把 `.tts-polyphone/` 加進 `.gitignore`。
