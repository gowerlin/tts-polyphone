---
title: 安裝 skill
description: 下載 tts-polyphone 的 zip，解開後放到 Claude Code 或 Codex 的 skills 資料夾；安裝不寫入共用區。
---

# 安裝 skill

**這頁幫你做到**：把 tts-polyphone 裝進 Claude Code 或 Codex，開新的 session 就能用。

**skill** 是放在固定資料夾裡、讓 AI 照著做的說明與腳本。tts-polyphone 的核心只用 Python 標準函式庫，安裝時不必多裝套件；進階的偵測與驗證才要臨時套件（第一次用到時由 `uv` 自動下載，見[文稿配音](/usage/script#advanced)）。

<ReleaseDownload product="skill" />

## 需要什麼

| 項目 | 說明 |
|---|---|
| Claude Code 或 Codex | 兩個都裝也可以，各放一份 skill |
| Python | 3.9 以上。Windows 從 python.org 安裝；macOS 用內建的 `python3` 或 python.org 的版本 |
| 你選的 TTS 引擎 | edge-tts（免費）：`uv tool install edge-tts`；Azure（付費）：Speech 資源的金鑰與區域（[Azure 設定](/install/azure)） |
| ffmpeg、uv（選用） | 處理現成影片、偵測與驗證才要。Windows `winget install Gyan.FFmpeg`、`winget install astral-sh.uv`；macOS `brew install ffmpeg uv` |

## 安裝步驟

1. 下載上面的 skill zip（另下載 `.sha256` 可以核對，見下一節）。
2. 解開 zip，會得到一個 `tts-polyphone/` 資料夾。
3. 把整個 `tts-polyphone/` 放到下面的位置（已經有同名資料夾時，先把舊的移到別處備份）：

   | 工具 | 位置 |
   |---|---|
   | Claude Code | `~/.claude/skills/tts-polyphone/`（Windows：`%USERPROFILE%\.claude\skills\tts-polyphone\`） |
   | Codex | `~/.codex/skills/tts-polyphone/`（Windows：`%USERPROFILE%\.codex\skills\tts-polyphone\`） |

4. 開一個**新的** Claude Code 或 Codex session。skill 清單裡會出現 `tts-polyphone`；`SKILL.md` 開頭的版本註解寫著版號 <TpVersion />。

::: tip 不要轉碼
skill 裡的 PowerShell 腳本（`.ps1`）是 UTF-8 帶 BOM，Windows PowerShell 5.1 才讀得對中文。解開後直接複製，不要用編輯器另存。
:::

## 核對下載的檔案

`.sha256` 檔裡是 zip 的 SHA-256 與檔名。兩個檔放在同一個資料夾，執行：

```bash
sha256sum -c tts-polyphone-v<版號>.zip.sha256      # macOS：shasum -a 256 -c …
```

Windows PowerShell 也可以算出來，和下載區顯示的值比對：

```powershell
Get-FileHash .\tts-polyphone-v<版號>.zip -Algorithm SHA256
```

## 安裝不會動到的東西：共用區

**共用區**是 tts-polyphone 在使用者層的資料夾：`~/.tts-polyphone/`（Windows `%USERPROFILE%\.tts-polyphone\`），放你的累積詞表、自訂詞彙表、Azure 金鑰、g2pW 模型（`models/`）與教育部辭典（`moe/`），Claude Code、Codex 與讀音校正共用。

- 安裝、更新、重裝 skill 都**不寫入、不刪除**共用區。
- skill 資料夾裡的 `data/` 是固定詞表，**會**隨版本更新被覆蓋：要改讀音，請改共用區的自訂詞彙表（見[詞表與讀音標準](/features/lexicon)）。
- 只有你自己下載 g2pW 模型或教育部辭典、設定或刪除 Azure 金鑰時，才會改共用區。
- 想換位置：設環境變數 `TTS_POLYPHONE_HOME`。共用區不能放在 skill 資料夾或 git repo 裡。

## 接下來

- 要找出會唸錯的字並自動檢查：[下載 g2pW 模型](/install/g2pw)（約 562 MB，選用）
- 要用 `moe-strict`（只認教育部讀音）：[下載教育部辭典](/install/moe)（約 37 MB，選用）
- 要用 Azure：[Azure 設定](/install/azure)
- 想在瀏覽器裡逐處確認讀音：[安裝讀音校正工具](/install/proofread)
- 開始用：[使用方式](/usage/)
