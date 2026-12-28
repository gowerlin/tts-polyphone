---
title: 升級與移除
description: tts-polyphone 與讀音校正的升級、退回舊版與移除；共用區（詞表、金鑰、模型）在每種情況下怎麼處理。
---

# 升級與移除

**這頁幫你做到**：換成新版、需要時退回舊版，或完整移除，而且不弄丟你的詞表、金鑰與模型。

先記住一件事：**你的資料都在共用區**（`~/.tts-polyphone/`，Windows `%USERPROFILE%\.tts-polyphone\`）：累積詞表、自訂詞彙表、Azure 金鑰、g2pW 模型。升級、退回、移除 skill 或讀音校正，都不會動共用區。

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

- 執行中的服務會先結束，程式換成新版。
- 各工作資料夾的校正進度（`state\`）與 `config.json` 的其他設定（例如指定的 g2pW 模型資料夾）都保留。
- skill 還是 1.2.0 時也能裝讀音校正 1.2.1，只是單句重合成沒有配速；skill 還是 1.1.x 時另外「Azure…」與 Azure 的整支重配音灰掉；skill 還是 1.0.0 時安裝程式會停下並提示，不寫任何檔。

## 退回舊版

| 要退回 | 做法 | 注意 |
|---|---|---|
| skill | 把兩端的 `tts-polyphone/` 移走，放回備份（或解開舊版 zip） | **macOS 已經搬進鑰匙圈的金鑰，1.1.x 讀不到**（1.1.x 只讀明碼檔）：退回前先記下金鑰，退回後用舊版的 `set-azure-key.sh` 重輸，或用環境變數 `AZURE_SPEECH_KEY`。Windows 的金鑰舊版照樣讀得到 |
| 讀音校正 | 執行舊版安裝包的安裝程式 | 同樣換掉程式、保留進度與設定；進度檔格式相同 |

- 讀音校正 1.2.1 搭 skill 1.1.x、1.2.0 照常可用，所以只退 skill 也可以。- 退回 1.1.0 以前的 skill 後，已經下載到共用區的 g2pW 模型要用 `--model` 或 `TTS_POLYPHONE_G2PW_MODEL` 指定。

## 移除

### skill

刪掉兩端的 `tts-polyphone/` 資料夾即可。**不會刪**共用區的詞表、Azure 金鑰（macOS 鑰匙圈裡的也不會）與 g2pW 模型。

- 要一起刪 Azure 金鑰：移除**前**先執行 `polyphone.py azure remove`（或在讀音校正按「Azure…」→「刪除…」）。
- 要刪 g2pW 模型：刪掉共用區裡的 `models/G2PWModel/`（約 606 MB）。要不要刪由你決定。

### 讀音校正

- **Windows**：執行安裝包裡的 `uninstall.cmd`；安裝包已經刪掉時，對 `%LOCALAPPDATA%\tts-polyphone-proofread\uninstall.ps1` 按右鍵 →「用 PowerShell 執行」（加 `-Quiet` 不詢問）。
- **macOS**：在安裝包裡的 `uninstall.command` 上按右鍵 →「打開」，或執行 `bash ~/Library/Application\ Support/tts-polyphone-proofread/uninstall.sh`。

移除程式會停止執行中的服務，刪除程式、設定與右鍵「傳送到」（macOS 是 `.app`），並問要不要刪除校正進度（含重合成的音檔與匯入前的備份；**預設保留**）。共用區、tts-polyphone skill 與各工作資料夾的檔案都**不會刪**。

## 工作資料夾裡的檔

tts-polyphone 在工作資料夾裡建的 `.tts-polyphone/`（報告、快取、中間檔）與 `fixed/`（影片的輸出）是你的檔案，移除程式不會動。不需要時自己刪除；用 git 管理稿件時，記得把 `.tts-polyphone/` 加進 `.gitignore`。
