---
title: 授權與第三方
description: tts-polyphone 與讀音校正的授權（MIT）、不在發行檔裡的資料與模型（g2pW Apache-2.0、教育部辭典 CC BY-ND 3.0 TW）、臨時套件與 TTS 服務的授權。
---

# 授權與第三方

**這頁幫你做到**：知道 tts-polyphone 本身怎麼授權、用到的資料與套件各是什麼授權，以及哪些東西**不在**發行檔裡。

## 本程式的授權

tts-polyphone（skill）與讀音校正（附屬工具）以 **MIT License** 授權（`Copyright (c) 2026 gowerlin`），全文見 repo 的 <RepoLink path="LICENSE">LICENSE</RepoLink>；skill 與讀音校正的版本目錄也各附一份。第三方元件的完整清單與標示見 <RepoLink path="THIRD-PARTY-NOTICES.md">THIRD-PARTY-NOTICES.md</RepoLink>。

兩個發行檔（skill 的 zip、讀音校正的安裝包）**只有** tts-polyphone 自己的腳本、說明與起始詞表。下面的資料、模型與套件**都不包含在發行檔與 repo 裡**：模型與資料由你的電腦從官方來源下載，Python 套件在用到時由 `uv` 從 PyPI 臨時下載，ffmpeg 與 edge-tts 由你另外安裝。各元件的授權以其官方來源公布的條款為準，這頁只是摘要。

## 資料與模型（不散布）

| 元件 | 用途 | 授權 | 怎麼取得 |
|---|---|---|---|
| [g2pW 模型](https://huggingface.co/YC-Chen/g2pW)（`G2PWModel-v2-onnx.zip`） | 找破音字（`detect`） | Apache-2.0 | 你的電腦從作者發布的位置下載（[g2pW 模型下載](/install/g2pw)）；tts-polyphone 不散布 |
| [bert-base-chinese](https://huggingface.co/google-bert/bert-base-chinese) 的 tokenizer | g2pW 執行時用 | Apache-2.0 | 第一次 `detect` 時由 Hugging Face 快取自動下載 |
| 教育部《重編國語辭典修訂本》《國語辭典簡編本》 | `moe-strict` 讀音標準、`detect` 的辭典比對（選用） | 創用 CC 姓名標示－禁止改作 3.0 臺灣（CC BY-ND 3.0 TW） | **由你的電腦從教育部「國語辭典公眾授權網」下載**（`moe download` 或讀音校正的「教育部辭典…」，見[教育部辭典下載](/install/moe)），放在共用區 `moe/`；連同使用說明一起保留、照使用說明標示出處（含版本編號）。只在你的電腦上查詢；原始資料與產生的索引**不在 repo 與發行檔裡，也不得放進任何 repo、網站或發行檔** |
| 教育部《國語一字多音審訂表》初稿 | 讀音參考（選用） | 公告頁面沒有載明授權條款 | **工具不代為下載**，只給 Internet Archive 保存檔的連結；要用的話自己下載，只在本機查詢、不散布 |

詞表與報告寫的是查到的個別讀音，不是資料庫本身。出處寫法：中華民國教育部（Ministry of Education, R.O.C.）。《重編國語辭典修訂本》（版本編號：…）、《國語辭典簡編本》（版本編號：…）；版本編號以你下載的檔名為準。

## 臨時套件與工具（使用者另外取得）

| 元件 | 用途 | 授權 |
|---|---|---|
| [g2pw](https://github.com/GitYCC/g2pW)（Python 套件） | 找破音字 | Apache-2.0 |
| [Transformers](https://github.com/huggingface/transformers) | g2pW 的 tokenizer | Apache-2.0 |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | 執行 g2pW 模型 | MIT |
| [PyTorch](https://github.com/pytorch/pytorch) | g2pW 的相依套件 | BSD-3-Clause（含其他寬鬆授權的元件） |
| [librosa](https://github.com/librosa/librosa) | 驗證時算聲學特徵 | ISC |
| [openpyxl](https://pypi.org/project/openpyxl/) | 讀教育部的 Excel（建教育部索引時由 `uv` 臨時安裝） | MIT |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | 讀審訂表的 PDF（只在你自己放了審訂表時用） | AGPL-3.0 或 Artifex 商業授權；只在你的電腦上暫用，tts-polyphone 不散布、不連結 |
| [FFmpeg](https://ffmpeg.org/) | 音訊與影片處理（另行安裝） | LGPL／GPL（依編譯選項） |
| [uv](https://github.com/astral-sh/uv) | 下載與執行臨時套件（另行安裝） | Apache-2.0 或 MIT |

## TTS 引擎與服務 {#services}

| 元件 | 說明 | 授權與條款 |
|---|---|---|
| [edge-tts](https://github.com/rany2/edge-tts)（Python 套件） | Microsoft Edge 朗讀服務的**非官方**用戶端，由你另外安裝 | **LGPL-3.0**（其中 `srt.py` 一個檔是 MIT）；tts-polyphone 不散布、不修改，只用命令列或匯入呼叫 |
| Microsoft Edge 朗讀服務 | edge-tts 連線的線上服務 | 使用時適用 Microsoft 的服務條款；合成出來的音訊能不能轉散布沒有評估過，所以這個網站**不放試聽音檔** |
| [Azure AI Speech](https://learn.microsoft.com/azure/ai-services/speech-service/) | 選用的付費 TTS | 你自己的 Azure 訂用帳戶，適用 Microsoft 的條款與定價；tts-polyphone 用標準函式庫呼叫 REST，不散布 Azure SDK |
| piper | 選用的本機 TTS | 依 piper 與各語音模型的授權；tts-polyphone 不散布 |

## AI 服務

AI 讀音校對由你自己執行的 Claude Code 或 Codex 判斷，tts-polyphone 的腳本**不呼叫任何 LLM**；讀音校正工具也不需要、不呼叫任何 AI。使用時適用各自的服務條款。

## 測試素材

repo 的測試素材（稿件、手寫的邊界字幕）是自己寫的虛構內容，以本程式相同的 MIT License 提供。測試產生的音檔與影片不在 repo 裡，由使用者自己重建（見[給開發者](/developer#test-media)）。
