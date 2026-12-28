---
title: g2pW 模型下載
description: 找破音字（detect）要用的 g2pW 模型：一行指令或讀音校正的按鈕下載，先預覽來源、授權、大小與位置，核對 SHA-256；模型不在 skill 與 repo 裡。
---

# g2pW 模型下載

**這頁幫你做到**：下載「找出破音字」要用的 g2pW 模型，放到 tts-polyphone 找得到的位置。

**g2pW** 是台灣華語的破音字模型（輸入句子、判斷每個破音字的讀音）。tts-polyphone 的 `detect`（找出會唸錯的地方並給預期讀音）、讀音校正的影片「匯入並檢查」都用它。只用詞表套用替換稿（`apply`）、字幕還原與檢查時**不需要**。

| | |
|---|---|
| 檔案 | `G2PWModel-v2-onnx.zip`（約 562 MB；解開後 5 個檔約 606 MB） |
| 來源 | g2pW 作者在 Hugging Face 發布的位置（只從這裡下載，不用鏡像） |
| 授權 | Apache License 2.0：允許下載、使用（含商業用途）。tts-polyphone 不散布模型，由你的電腦從作者發布的位置下載 |
| 放到哪裡 | 共用區的 `models/G2PWModel/`（Claude Code、Codex 與讀音校正共用，skill 重裝不會動它） |
| 磁碟空間 | 下載與解壓時約 1.2 GB；完成後只留模型約 606 MB |

## 方法一：一行指令

在終端機執行（只用 Python 標準函式庫，不必先裝套件）：

```bash
P="python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py"
$P model download          # 預覽：來源、授權、大小、放哪裡、需要與可用的磁碟空間（不下載）
$P model download --yes    # 下載 → 核對大小與 SHA-256 → 解壓、檢查必要檔 → 放到預設位置
$P model check             # 模型在哪裡、完不完整（detect 會用哪一份）
```

- **先預覽、你同意才下載**：不加 `--yes` 只顯示要做什麼。在 Claude Code 或 Codex 裡請 AI 下載時，它也會先給你看預覽，等你同意才加 `--yes`。
- **可以續傳**：網路中斷、逾時或按 Ctrl+C 之後，再執行同一個指令，會從斷點接著下載。
- **不留半套**：大小與 SHA-256 都對才解壓，必要檔都在才一次搬到目的地；不對就刪掉暫存檔並寫原因。
- **代理伺服器**：照系統的代理設定（`HTTPS_PROXY` 等環境變數）。
- 想放別的位置：`--dest <資料夾>`；之後 `detect` 要加 `--model`，或設環境變數 `TTS_POLYPHONE_G2PW_MODEL`。

## 方法二：在讀音校正裡按按鈕 {#in-tool}

開一個只有影片＋字幕的資料夾，缺模型時「要先匯入」面板與「匯入並檢查」對話框的提醒旁有兩個按鈕：

- **下載 g2pW 模型…**：先顯示確認畫面（來源、授權、大小、放到哪裡、磁碟空間），按「開始下載」才在背景下載；畫面顯示百分比與速度，可以取消，再按一次會續傳。完成後自動重新檢查，不用重開工具。
- **指定現有模型資料夾…**：已經有解開的 `G2PWModel` 資料夾時用。工具只檢查必要檔在不在，不複製、不修改那個資料夾。

## 方法三：手動下載（公司網路擋下 Python 下載時）

1. 用瀏覽器下載 [G2PWModel-v2-onnx.zip](https://huggingface.co/YC-Chen/g2pW/resolve/main/G2PWModel-v2-onnx.zip)。
2. 核對 SHA-256 是 `699f3c1fd7fb0e2c2d49ed2486826fd5bff233fee7759350a91c3b49aedc4ed2`（Windows：`Get-FileHash G2PWModel-v2-onnx.zip`；macOS：`shasum -a 256 G2PWModel-v2-onnx.zip`）。
3. 解開後把 `G2PWModel/` 整個放到共用區的 `models/` 底下，或任何位置再用 `--model` 指定。
4. 執行 `model check` 確認完整。

## 找模型的順序

`detect` 依序找：`--model` → 環境變數 `TTS_POLYPHONE_G2PW_MODEL` → 工作目錄的 `models/G2PWModel` → 共用區的預設位置。明確指定的位置不完整時會直接停下，不會悄悄改用別處。

第一次執行 `detect` 時，還會從 Hugging Face 自動下載 `bert-base-chinese` 的 tokenizer（不到 1 MB）。

## 教育部讀音資料（選用） {#moe}

只認教育部讀音的標準（`moe-strict`）另外要教育部的辭典資料，**沒有一鍵下載**，要自己從教育部「國語辭典公眾授權網」下載。授權是創用 CC 姓名標示－禁止改作 3.0 臺灣：tts-polyphone 只在你的電腦上查詢、不散布，原始資料與它產生的索引**不得放進任何 repo、網站或發行檔**。做法見 skill 的 `references/detect-data.md` 與[授權與第三方](/license)。

## 移除模型

移除 skill 或讀音校正都**不會刪**模型。要刪時，刪掉共用區裡的 `models/G2PWModel/` 這個資料夾即可（其他檔案不要動）。
