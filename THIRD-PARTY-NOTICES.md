# tts-polyphone 第三方元件與授權聲明

本 repo 包含 tts-polyphone（skill）與附屬工具「讀音校正」（tts-polyphone-proofread）。兩者本身只包含腳本、說明、起始詞表與安裝程式，
以 MIT License 授權（見 [`LICENSE`](LICENSE)）。

下列資料、模型、套件與服務都**不包含**在 repo 與發行檔（skill 的 zip、讀音校正的安裝包）內：模型與資料由使用者的電腦從各自的官方來源下載，
Python 套件在用到時由 uv 從 PyPI 臨時下載，FFmpeg、uv、edge-tts 由使用者另行安裝。各元件的授權以其官方來源公布的條款為準，本文件只是摘要。

## 資料與模型（不散布）

| 元件 | 用途 | 來源 | 授權 |
|---|---|---|---|
| g2pW 模型（`G2PWModel-v2-onnx.zip`，SHA-256 `699f3c1fd7fb0e2c2d49ed2486826fd5bff233fee7759350a91c3b49aedc4ed2`） | 破音字偵測（`detect`） | https://huggingface.co/YC-Chen/g2pW （程式：https://github.com/GitYCC/g2pW ） | Apache License 2.0 |
| bert-base-chinese 的 tokenizer | g2pW 執行時用（第一次 `detect` 時由 Hugging Face 快取自動下載） | https://huggingface.co/google-bert/bert-base-chinese | Apache License 2.0 |
| 教育部《重編國語辭典修訂本》、《國語辭典簡編本》 | `moe-strict` 讀音標準與辭典比對（選用） | 教育部「國語辭典公眾授權網」 https://language.moe.gov.tw/001/Upload/Files/site_content/M0001/respub/index.html | 創用 CC 姓名標示－禁止改作 3.0 臺灣（CC BY-ND 3.0 TW），原文 http://creativecommons.org/licenses/by-nd/3.0/tw/legalcode |
| 教育部《國語一字多音審訂表》初稿 | 讀音參考（選用） | 原址已失效；Internet Archive 保存檔 https://web.archive.org/web/20131008162637/http://www.edu.tw:80/FileUpload/3692-16373/Documents/polyphone10112_1020207updatemail.pdf | 公告頁面沒有載明授權條款 |

- **g2pW 模型**：允許下載、使用（含商業用途）；散布時要附授權全文與聲明。本專案**不散布**模型，`model download` 只從作者發布的位置下載到使用者的電腦，並核對大小與 SHA-256。
- **教育部辭典資料**：允許重製、散布（包括商業性利用），但不得修改條目，無論再散布與否都要完整保留使用說明，並標示出處。
  本專案**不散布**，也不包含在 repo 與發行檔內：`moe download`（或讀音校正的「教育部辭典…」）在使用者同意後，由**使用者的電腦**從上面的官方網站下載兩部辭典與使用說明 PDF，
  連同使用說明放在使用者的共用區 `moe/raw/`，在本機建索引、只在本機查詢。原始資料與它產生的索引（`index.json`）不得放進任何 repo、網站或發行檔。
  詞表與報告寫的是查到的個別讀音，不是資料庫本身。
  出處（使用說明要求的寫法，版本編號以下載的檔名為準）：中華民國教育部（Ministry of Education, R.O.C.）。《重編國語辭典修訂本》（版本編號：…）網址：http://dict.revised.moe.edu.tw/ ；
  中華民國教育部（Ministry of Education, R.O.C.）。《國語辭典簡編本》（版本編號：…）網址：http://dict.concised.moe.edu.tw/ 。
- **一字多音審訂表**：本專案**不代為下載**，只提供上面的保存檔連結；使用者自己下載的只在使用者的電腦上查詢、不散布。

## Python 套件（臨時下載，不散布）

| 元件 | 用途 | 來源 | 授權 |
|---|---|---|---|
| g2pw 0.1.2 | 破音字偵測 | https://pypi.org/project/g2pw/ | Apache License 2.0 |
| Transformers | g2pW 的 tokenizer | https://github.com/huggingface/transformers | Apache License 2.0 |
| ONNX Runtime | 執行 g2pW 模型 | https://github.com/microsoft/onnxruntime | MIT |
| PyTorch | g2pW 的相依套件 | https://github.com/pytorch/pytorch | BSD-3-Clause（另含其他寬鬆授權的元件，見其 LICENSE） |
| librosa | 驗證時計算聲學特徵（MFCC） | https://github.com/librosa/librosa | ISC |
| openpyxl | 讀教育部的 Excel（建教育部索引時由 uv 臨時安裝） | https://pypi.org/project/openpyxl/ | MIT |
| PyMuPDF 1.24.14 | 讀審訂表的 PDF（只在使用者自己放了審訂表時用） | https://github.com/pymupdf/PyMuPDF | GNU AGPL-3.0 或 Artifex 商業授權（只在使用者的電腦上暫用；本專案不散布、不連結進發行檔） |

## 工具（使用者另行安裝）

| 元件 | 用途 | 來源 | 授權 |
|---|---|---|---|
| FFmpeg | 音訊與影片處理 | https://ffmpeg.org/ | LGPL／GPL（依編譯選項） |
| uv | 下載與執行臨時套件 | https://github.com/astral-sh/uv | Apache License 2.0 或 MIT |

## TTS 引擎與服務

| 元件 | 說明 | 來源 | 授權與條款 |
|---|---|---|---|
| edge-tts | Microsoft Edge 朗讀服務的非官方用戶端（使用者另行安裝；本專案以命令列或匯入呼叫，不修改、不散布） | https://github.com/rany2/edge-tts | GNU LGPL-3.0（其中 `src/edge_tts/srt.py` 為 MIT），依其 `LICENSE` |
| Microsoft Edge 朗讀服務 | edge-tts 連線的線上服務 | — | 使用時適用 Microsoft 的服務條款。合成音訊能不能轉散布沒有評估過，本 repo 與說明網站不放合成的音檔 |
| Azure AI Speech | 選用的付費 TTS（使用者自己的 Azure 訂用帳戶；本專案以標準函式庫呼叫 REST，不散布 SDK） | https://learn.microsoft.com/azure/ai-services/speech-service/ | 依 Microsoft 的條款與定價（https://azure.microsoft.com/pricing/details/speech/ ） |
| piper | 選用的本機 TTS | https://github.com/rhasspy/piper | 依 piper 與各語音模型的授權；本專案不散布 |

## AI 服務

AI 讀音校對由使用者自己執行的 Claude Code 或 Codex 判斷；本專案的腳本不呼叫任何 LLM，讀音校正工具也不需要、不呼叫任何 AI。使用時適用各自的服務條款。

## 說明網站

說明網站（`site/`）以 VitePress（MIT，https://github.com/vuejs/vitepress ）建置，相依套件見 `site/package-lock.json`；不包含在發行檔內。

## 測試素材

`tests/` 與讀音校正 `tests/` 的稿件、字幕是自己寫的虛構內容，以本專案相同的 MIT License 提供。測試產生的音檔與影片不在 repo 裡，由使用者自己重建。
