---
title: 安裝讀音校正工具
description: 讀音校正（tts-polyphone 的附屬工具）的需求、Windows 與 macOS 的安裝方式、裝到哪裡；安裝不寫共用區、不改 skill。
---

# 安裝讀音校正工具

**這頁幫你做到**：裝好讀音校正，之後對工作資料夾按右鍵（Windows）或拖到 `.app`（macOS）就能開。

讀音校正**不是 skill**：它是在你的電腦上執行的小工具，用電腦上的 Python 3 開一個只有本機能連的服務，以預設瀏覽器開啟，再找已安裝的 tts-polyphone 來用。用法見[讀音校正工具怎麼用](/usage/proofread)。

<ReleaseDownload product="proofread" />

## 需要什麼

| 項目 | 說明 |
|---|---|
| tts-polyphone | **<TpVersion product="proofread-min-skill" /> 以上**，裝在 Claude Code 或 Codex（[安裝 skill](/install/)）。下載 g2pW 模型要 1.1.1、設定 Azure 與 Azure 的整支重配音要 1.2.0、單句重合成的配速要 1.2.1 |
| Python | 3.9 以上（只用標準函式庫，不多裝任何套件） |
| 作業系統 | Windows 10／11；macOS（`.app` 尚未在真機實測，見〈已知限制〉） |
| 瀏覽器 | 預設瀏覽器（Chrome、Edge、Safari、Firefox 的近期版本） |
| edge-tts（選用） | 只有「單句重合成」與「產生參考音」要用。`uv tool install edge-tts`；安裝程式不會自動裝 |
| ffmpeg、uv、g2pW 模型（影片用） | 只有現成影片＋字幕的資料夾才要。g2pW 模型可以在工具裡一鍵下載（[g2pW 模型下載](/install/g2pw)） |

## 安裝

1. 下載安裝包並**完整解壓縮**。
2. 執行解開後資料夾裡的安裝程式：
   - **Windows**：雙擊 `install.cmd`（不需要系統管理員；結束前會等你按一個鍵）。
   - **macOS**：在 `install.command` 上按右鍵 →「打開」（第一次會被 Gatekeeper 擋，用右鍵開啟即可）。
3. 安裝程式會：
   - 檢查 Python 與 tts-polyphone 的位置、版本與會用到的介面。沒有或太舊時會停下並說明，**不寫任何檔案**。
   - 把程式複製到工具自己的資料夾：Windows `%LOCALAPPDATA%\tts-polyphone-proofread\`；macOS `~/Library/Application Support/tts-polyphone-proofread/`。
   - Windows：建立右鍵「傳送到 → 讀音校正」（只寫目前使用者的「傳送到」資料夾）。macOS：建立 `~/Applications/讀音校正.app`。
   - **不寫**共用區（你的詞表、金鑰與模型），也不改 tts-polyphone 的任何檔。

不想停下等按鍵時，改在 PowerShell 執行 `install.ps1`：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "<解開的資料夾>\install.ps1"
```

- Claude Code 與 Codex 兩邊都裝了 skill 時，用 Claude Code 那一份；要指定時加 `-Skill <skill 資料夾>`（macOS：`install.sh --skill <資料夾>`），或設環境變數 `TTS_POLYPHONE_SKILL`。
- tts-polyphone 升級後**不必重裝**讀音校正：每次開啟都會重新檢查相容性。skill 搬到別的位置時才要重新執行安裝程式。

## 版本相容

| 組合 | 結果 |
|---|---|
| tts-polyphone 1.2.1＋讀音校正 1.2.1 | ✅ 全部功能（配速、「參考音合成失敗」標示） |
| tts-polyphone 1.2.0＋讀音校正 1.2.1 | ✅ 照常可用；單句重合成照 1.2.0 送一次（沒有配速） |
| tts-polyphone 1.1.x＋讀音校正 1.2.1 | ✅ 照常可用；只有「Azure…」設定與 Azure 的整支重配音灰掉，並寫「要先把 tts-polyphone skill 更新到 1.2.0」 |
| tts-polyphone 1.2.1＋讀音校正 1.2.0 | ✅ 照常可用；合成不到參考音的地方顯示為「原片只供試聽（L3）」，原因寫「參考音合成失敗」 |
| tts-polyphone 1.0.0＋讀音校正 1.2.1 | ❌ 安裝程式與每次開啟都會拒絕，提示先把 tts-polyphone 更新 |
| `set-azure-key` 先前存的金鑰、舊版做的工作資料夾與進度 | ✅ 照舊能用；金鑰顯示「已設定（來源：DPAPI）」 |

升級、退回與移除見[升級與移除](/install/upgrade)。

## 已知限制

- macOS 的 `.app`、移除程式與影片功能只驗證過腳本內容，**還沒有在真的 Mac 上實測**（流程與 Windows 相同）。
- Windows 上「傳送到」捷徑的實際右鍵操作，開發時以檔案層級核對，沒有逐一在檔案總管裡點過每個版本。
