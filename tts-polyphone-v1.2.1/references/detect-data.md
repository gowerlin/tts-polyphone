# 偵測用的資料：g2pW 模型與教育部讀音

這些資料**不在 skill 裡、也不得放進任何 repo、zip 或網站**（授權與大小）：由使用者自己的電腦從官方來源取得。
g2pW 模型用 `model download` 一行指令下載到共用區（1.1.1）；教育部資料請使用者自己下載到工作目錄的 `<workdir>/moe/raw/`（加進 `.gitignore`）。

## g2pW（台灣華語破音字模型）

- 套件：`g2pw==0.1.2`（臨時：`uv run --no-project --python 3.12 --with g2pw==0.1.2 --with "transformers<5" --with onnxruntime --with torch …`）。
- 模型：`G2PWModel-v2-onnx.zip`（589,075,404 bytes，約 562 MB；解開後 5 個檔約 606 MB），g2pW 作者在 Hugging Face 發布的 `YC-Chen/g2pW`。
- **授權**：Apache License 2.0（[模型頁](https://huggingface.co/YC-Chen/g2pW)的 `license: apache-2.0`、[GitHub `GitYCC/g2pW` 的 LICENCE](https://github.com/GitYCC/g2pW/blob/master/LICENCE)）：
  允許下載、使用（含商業用途）；散布時要附授權全文與聲明。skill 不散布模型，只由使用者自己的電腦從作者發布的位置下載。

### 一行指令下載（建議）

```bash
P="python -X utf8 -I -B $SKILL/scripts/polyphone.py"    # 只用標準函式庫，不必裝套件
$P model download           # 預覽：來源、授權、大小、放哪裡、需要與可用的磁碟空間；不下載
$P model download --yes     # 下載 → 核對大小與 SHA-256 → 解壓、檢查必要檔 → 放到預設位置
$P model check              # 模型在哪裡、完不完整（detect 會用哪一份）
```

- **來源只有一個**：`https://huggingface.co/YC-Chen/g2pW/resolve/main/G2PWModel-v2-onnx.zip`（g2pw 0.1.2 自己用的網址）；預期大小與 SHA-256
  （`699f3c1fd7fb0e2c2d49ed2486826fd5bff233fee7759350a91c3b49aedc4ed2`，取自 Hugging Face 的 LFS 資訊，模型頁的檔案表也列了同一個值）寫在程式裡。
- **預設位置**：共用區的 `models/G2PWModel/`（`~/.tts-polyphone/models/G2PWModel/`；`TTS_POLYPHONE_HOME` 可改；Claude Code 與 Codex 共用、skill 重裝不會動）。
  `--dest <目錄>` 可改位置（之後 detect 要加 `--model`，或設 `TTS_POLYPHONE_G2PW_MODEL`）。目的地已有完整模型 → 不重下、直接回報已存在。
- **磁碟空間**：下載前先查目的地所在的磁碟——zip（還沒下載的部分）＋解開後約 606 MB＋64 MB 餘裕，全新下載約 1.2 GB；不夠就停下（exit 2）並寫可用與需要多少。完成後刪掉 zip，只留模型。
- **中斷與續傳**：下載到一半的檔在目的地旁邊的 `.G2PWModel.download/`；網路中斷、逾時、按 Ctrl+C 後再執行同一個指令，用 HTTP Range 從斷點續傳
  （伺服器不支援續傳時從頭下載）。
- **核對**：大小與 SHA-256 都對才解壓；解壓先到暫存資料夾，必要檔（`version`、`g2pw.onnx`、`config.py`、`POLYPHONIC_CHARS.txt`、`MONOPHONIC_CHARS.txt`）
  都在才一次搬到目的地，不留半套模型；不對就刪掉暫存檔、停下寫原因（exit 6）。
- **網路**：照系統的代理設定（`HTTPS_PROXY` 等環境變數；Windows 也讀網際網路選項）；連不上、逾時（`--timeout`，預設 60 秒）、HTTP 錯誤都寫原因、exit 4。
- **tokenizer**：`bert-base-chinese` 的 tokenizer（不到 1 MB）在第一次 detect 時由 Hugging Face 快取自動下載（`HF_HOME` 可改位置）；
  在有 `transformers` 的 Python（例如 uv 的臨時套件環境）執行 `model download` 時會一併先抓。
- exit：0 完成、已存在或預覽；2 用法、磁碟空間不夠、目的地有不完整的東西；4 網路（已下載的保留，再執行會續傳）；6 大小、SHA-256 或 zip 內容不對（暫存檔已刪）；130 中斷。

### 找模型的順序（`detect`）

`--model` → 環境變數 `TTS_POLYPHONE_G2PW_MODEL` → `<workdir>/models/G2PWModel`（1.1.0 以前的位置，有完整模型才用）→ 預設位置（共用區 `models/G2PWModel`）。
明確指定的（`--model`、環境變數）不完整時直接停下回報，不悄悄改用別處。用 `model download` 下載到預設位置後，`detect` 不必另外設定。
1.1.1 起 `detect` 會先確認必要檔都在（g2pw 0.1.2 在模型目錄缺 `version` 時會自己把整包下載到記憶體，不核對、不續傳）。

### 手動下載（備援：例如公司網路擋 Python 下載時）

1. 用瀏覽器下載 `https://huggingface.co/YC-Chen/g2pW/resolve/main/G2PWModel-v2-onnx.zip`。
2. 核對 SHA-256（Windows：`Get-FileHash G2PWModel-v2-onnx.zip`；macOS／Linux：`shasum -a 256 G2PWModel-v2-onnx.zip`）＝上面的值。
3. 解開後得到 `G2PWModel/` 資料夾，整個放到預設位置的 `models/` 底下（或任何位置，再用 `--model`／`TTS_POLYPHONE_G2PW_MODEL` 指定）。
4. `model check` 確認完整。

### 其他

- `detect` 只叫 g2pW 查高風險字（`data/risk-chars.txt`，可增刪）：查全部破音字很慢（每個破音字跑一次 BERT）。
- Windows 上 DataLoader 要 `num_workers=0`，否則卡住（腳本已處理）。

## 教育部讀音（選用；`moe-strict` 必要）

| 資料 | 取得 | 授權 |
|---|---|---|
| 《重編國語辭典修訂本》（Excel） | 教育部「國語辭典公眾授權網」→ 資料下載（`dict_revised_<版本編號>.zip`） | 創用 CC 姓名標示－禁止改作 3.0 臺灣 |
| 《國語辭典簡編本》（Excel） | 同上（`dict_concised_<版本編號>.zip`） | 同上 |
| 《國語一字多音審訂表》初稿（PDF，`polyphone10112*.pdf`） | 教育部公告檔；原址失效時可由 Internet Archive 取回 | 頁面沒有載明授權條款：只在本機查詢 |

- 解壓後放 `<workdir>/moe/raw/`，執行 `moe-build`（臨時套件 `openpyxl`、`pymupdf==1.24.14`；新版 pymupdf 的表格偵測在記憶體有限時會漏頁）→ `<workdir>/moe/index.json`。
- 教育部資料沒有一鍵下載（1.1.1 只做 g2pW 模型）：照上表自己下載。
- **授權注意**：辭典允許重製、散布，但不得修改條目，使用時要保留使用說明並標示出處。本工具只在本機查詢、不散布；**原始資料與 `index.json` 不得放進任何 repo、網站或發行檔**。
  詞表、報告寫的是查到的個別讀音，不是資料庫本身。
- 教育部約每年換一次版本編號；換版後重跑 `moe-build`，再 `detect --g2pw-from …`、`crosscheck` 看差異。
- 現行正式規範是 88 年公告版（掃描圖、抽不出文字）；索引用 101 年初稿。審訂表只填 `moe_review` 欄供參考，不直接決定預期讀音。

## `detect` 的分層

1. 在修訂本＋簡編本找**包含該字的最長詞條**（2～8 字，前後各延伸）；同長的有好幾個時讀音合併。
2. 該字在詞條裡只有一種讀音 → 依下表決定要不要採用；多讀音或查不到 → g2pW。
3. 再套政策表 `override`（優先於辭典）與詞表讀音（最優先）。

| `base` | 條件 | 預期讀音 |
|---|---|---|
| `moe-dict` | 辭典一讀且與 g2pW 相同，或 3 字以上詞條、沒有競爭詞條 | 教育部讀音 |
| `g2pw:conflict` | 辭典 **2 字**詞條一讀、與 g2pW 不同 | g2pW |
| `g2pw:contested` | 3 字以上詞條與 g2pW 不同，但另有包含該字、伸出最長詞條範圍的詞條給別的讀音 | g2pW |
| `g2pw` | 辭典多讀音，或查不到 | g2pW |

**為什麼 2 字詞衝突不採用辭典**：最長匹配不斷詞，2 字詞條常跨詞誤配——「找得到」配到「得到」（ㄉㄜˊ）、「其中的」配到「中的」（ㄓㄨㄥˋ）、
「也不重編」配到「不重」、「說明了」配到「明了」（ㄌㄧㄠˇ）；實測這類衝突幾乎都是 g2pW 才對。這是比對準確度的防護，`moe-strict` 下照樣適用。
`crosscheck` 會把所有衝突列出來，人看過再用政策表 `override` 收。
