# 偵測用的資料：g2pW 模型與教育部辭典

這些資料**不在 skill 裡、也不得放進任何 repo、zip 或網站**（授權與大小）：由使用者自己的電腦從官方來源取得。
g2pW 模型用 `model download` 一行指令下載到共用區（1.1.1）；教育部辭典用 `moe download` 一行指令下載到共用區並建索引（1.2.6），
也可以照〈手動下載的逐步說明〉自己下載，放共用區或專案的 `<workdir>/moe/raw/`（專案的 `.tts-polyphone/` 加進 `.gitignore`）。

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

## 教育部辭典（選用；`moe-strict` 必要）

| 資料 | 取得 | 授權 |
|---|---|---|
| 《重編國語辭典修訂本》（Excel） | 教育部「國語辭典公眾授權網」→ 資料下載（`dict_revised_<版本編號>.zip`） | 創用 CC 姓名標示－禁止改作 3.0 臺灣（CC BY-ND 3.0 TW） |
| 《國語辭典簡編本》（Excel） | 同上（`dict_concised_<版本編號>.zip`） | 同上 |
| 《國語一字多音審訂表》初稿（PDF，`polyphone10112*.pdf`） | 教育部公告檔；原址已失效，Internet Archive 有保存檔 | 公告頁沒有載明授權條款：只給連結，**工具不代為下載** |

- **國語辭典公眾授權網**：<https://language.moe.gov.tw/001/Upload/Files/site_content/M0001/respub/index.html>
  - 修訂本的下載頁：<https://language.moe.gov.tw/001/Upload/Files/site_content/M0001/respub/dict_reviseddict_download.html>
  - 簡編本的下載頁：<https://language.moe.gov.tw/001/Upload/Files/site_content/M0001/respub/dict_concised_download.html>
  - 使用說明（每部辭典一份 PDF）：首頁每部辭典下方「使用說明：pdf版」（修訂本 `reviseddict_10312.pdf`、簡編本 `conciseddict_10312.pdf`，各約 107 KB）
- 網站**不需要**勾選同意、登入、註冊、驗證碼或填寫用途（2026-12-29 查證）；下載連結是直接的 zip，伺服器支援續傳。
- **連結不固定**：檔名帶版本編號（2026-12-29 是修訂本 `2015_20260929`、簡編本 `2014_20260929`），教育部換版時舊檔會刪掉
  （頁面上還留著的舊版連結 `dict_revised_2015_20250627.zip` 已經 404）。所以 `moe download` 每次先讀下載頁找目前的檔名。
- **授權與出處**：允許重製、散布、傳輸（包括商業性利用），但不得修改條目的詞目、部首、筆畫、字形、音讀、釋義，也不得轉為簡化字。
  使用說明要求：標示出處、**無論再散布與否，都必須完整保留使用說明**、確認資料版本。出處照使用說明寫：
  - 中華民國教育部（Ministry of Education, R.O.C.）。《重編國語辭典修訂本》（版本編號：`<版本編號>`）網址：http://dict.revised.moe.edu.tw/
  - 中華民國教育部（Ministry of Education, R.O.C.）。《國語辭典簡編本》（版本編號：`<版本編號>`）網址：http://dict.concised.moe.edu.tw/
- 本工具只在本機查詢、不散布：工具替使用者從**官方網址**下載到使用者自己的電腦（不是我們散布），本機建的索引也不散布。
  **原始檔與 `index.json` 不得放進任何 repo、網站或發行檔（zip）**。詞表、報告寫的是查到的個別讀音，不是資料庫本身。

### 一行指令下載（建議；1.2.6）

```bash
P="python -X utf8 -I -B $SKILL/scripts/polyphone.py"    # 下載只用標準函式庫；建索引用 uv 的臨時套件 openpyxl（找不到 uv 時寫出要怎麼做）
$P moe download             # 預覽：來源網址、授權與原文連結、出處標示、檔名、大小、放哪裡、不得散布；不下載（只讀官方下載頁）
$P moe download --yes       # 下載 → 核對 → 解出 Excel、連同使用說明放好 → 自動建索引（moe-build）
$P moe status               # 索引在哪裡、detect 會用哪一份、版本、建立時間、來源
```

- **預設位置**：共用區的 `moe/`（`~/.tts-polyphone/moe/`；`TTS_POLYPHONE_HOME` 可改；Claude Code、Codex 與讀音校正共用，skill 重裝不會動）：
  `moe/raw/` 放原始檔（兩個 xlsx、修訂本附的「欄位說明」xlsx、兩份使用說明 PDF、來源紀錄 `moe-source.json`），`moe/index.json` 是索引。
  `--dest <目錄>` 可改位置（之後 `detect` 要加 `--moe <目錄>/index.json`）。
- **核對**：大小（和下載頁 HEAD 的 Content-Length 相同）、zip 的 CRC、路徑安全、zip 裡有 `dict_revised_<版本編號>.xlsx`（版本編號和 zip 檔名相同）而且是 Excel、
  使用說明是 PDF。教育部沒有公布雜湊值，換版時大小也會變，所以不核對固定的 SHA-256；`moe-source.json` 記下實際下載的每個檔與版本。
  不對 → 刪掉暫存檔、`raw/` 與舊索引不動、停下寫原因（exit 6）。
- **中斷與續傳**：下載到一半的檔在 `moe/.download/`；網路中斷、逾時、按 Ctrl+C 後再執行同一個指令，用 HTTP Range 從斷點續傳。
- **已是目前的版本**：不下載，寫「已經是最新版本」（exit 0）。已下載但還沒建索引（例如沒有 uv）：只建索引，不重新下載。
- **`--from <資料夾>`**：公司網路擋 Python 下載時，用瀏覽器下載後指定那個資料夾（放 zip 或解開的 xlsx、使用說明 PDF；審訂表 PDF 也可以一起放）：
  不連網，核對後同樣放好、建索引；那個資料夾不會被改動。`--no-build`：只放好、不建索引。
- **網路**：照系統的代理設定（`HTTPS_PROXY` 等環境變數）；連不上、逾時（`--timeout`，預設 60 秒）、HTTP 錯誤都寫原因、exit 4。
- exit：0 完成、已是最新、預覽；2 用法、磁碟空間不夠、找不到 uv 不能建索引（檔案已放好，裝好 uv 後再執行一次只建索引）；4 網路（已下載的保留，再執行會續傳）；
  6 大小、zip 內容、使用說明不對，或下載頁的格式和預期不同（暫存檔已刪）；130 中斷。
- 實測（2026-12-29，暫存的共用區）：兩部辭典 36.0 MB 下載、核對、建索引共 11 秒；索引約 24.6 MB（修訂本 158,126 詞、簡編本 44,402 詞）。

### 找索引的順序（`detect`、`crosscheck`）

`--moe` → 專案 `<workdir>/moe/index.json`（1.2.5 以前的做法，照舊有效，而且優先）→ 共用區 `moe/index.json`。
`--moe none` 只用 g2pW。`--moe` 明確指定但不存在 → 停下回報，不悄悄改用別處。`moe status` 會列出每個位置有沒有、用哪一份。
`moe-build` 不給 `--raw` 時：專案有 `<workdir>/moe/raw/` 就用它（寫 `<workdir>/moe/index.json`）；沒有就用共用區 `moe/raw/`（寫共用區的 `index.json`）。

### 手動下載的逐步說明（不想讓工具下載，或公司網路擋 Python 下載時）

**1. 下載兩部辭典與使用說明**（瀏覽器）

1. 打開國語辭典公眾授權網 <https://language.moe.gov.tw/001/Upload/Files/site_content/M0001/respub/index.html>。
2. 《重編國語辭典修訂本》下方「使用說明：pdf版、odt版與資料下載」：
   - 按「pdf版」，存下使用說明 `reviseddict_10312.pdf`（約 107 KB）；
   - 按「資料下載」，到下載頁。在 **`dict_revised_<版本編號>`「文字資料庫」** 那一列按「下載」，存下 `dict_revised_<版本編號>.zip`（約 29 MB）。
     **不要**下載「字圖資料」（`dict_revised_pic_…`）。
3. 《國語辭典簡編本》下方同樣：「pdf版」存 `conciseddict_10312.pdf`；「資料下載」頁在 **`dict_concised_<版本編號>`「文字資料庫」** 那一列按「下載」
   （`dict_concised_<版本編號>.zip`，約 7 MB）。**不要**下載圖片檔、單字屬性聲音檔、詞目全文聲音檔（`…_pic_…`、`…_music_…`）。
4. 網站不需要勾選同意、登入或驗證；如果日後網站改成要勾選同意或登入，照網站的要求自己操作（工具不會替你跳過）。

**2. 放到哪裡**（共用區與專案兩種擇一）

| | 共用區（建議；所有專案共用，`moe download` 也放這裡） | 專案（只給這個專案用；1.2.5 以前的位置） |
|---|---|---|
| Windows | `%USERPROFILE%\.tts-polyphone\moe\raw\`（使用者資料夾底下；檔案總管的網址列直接貼上這串就能開） | `<專案>\.tts-polyphone\moe\raw\` |
| macOS | `~/.tts-polyphone/moe/raw/`（使用者資料夾底下） | `<專案>/.tts-polyphone/moe/raw/` |
| Linux | `~/.tts-polyphone/moe/raw/`（使用者資料夾底下） | `<專案>/.tts-polyphone/moe/raw/` |

- 設了 `TTS_POLYPHONE_HOME` 的話，共用區是 `<TTS_POLYPHONE_HOME>/moe/raw/`。`.tts-polyphone` 開頭是點，檔案總管／Finder 預設可能看不到：Windows 在網址列直接貼上路徑；
  macOS 在 Finder 按 ⌘⇧G 貼上路徑（或 ⌘⇧. 顯示隱藏檔）。資料夾沒有就自己建。
- 專案的 `.tts-polyphone/` 要加進 `.gitignore`（教育部資料不得進 repo）。
- **要解壓縮**：把兩個 zip 裡的 `.xlsx` 解到 `raw/` 底下（**不要**多一層資料夾）；使用說明 PDF 也放進 `raw/`。或者不解壓縮，改用第 3 步的 `--from`（工具會自己解）。

放好之後（共用區）的樣子：

```text
~/.tts-polyphone/
└── moe/
    ├── raw/
    │   ├── dict_revised_2015_20260929.xlsx            ← 修訂本（約 30 MB）
    │   ├── dict_revised_2015_20260929_欄位說明.xlsx    ← 修訂本 zip 附的欄位說明（留著）
    │   ├── dict_concised_2014_20260929.xlsx           ← 簡編本（約 7 MB）
    │   ├── reviseddict_10312.pdf                      ← 使用說明（使用說明要求完整保留）
    │   ├── conciseddict_10312.pdf
    │   └── polyphone10112_1020207updatemail.pdf       ← 審訂表（選用；自己下載的，見第 6 步）
    └── index.json                                     ← 第 3 步建出來的索引
```

**3. 建索引**

```bash
# 已經放進 raw/：建索引（openpyxl；有審訂表時另要 pymupdf==1.24.14，新版 pymupdf 的表格偵測在記憶體有限時會漏頁）
uv run --no-project --python 3.12 --with openpyxl python -X utf8 -I -B $SKILL/scripts/polyphone.py moe-build
#   專案的：在專案目錄執行（有 .tts-polyphone/moe/raw/ 就用它）；共用區的：專案沒有 moe/raw/ 時自動用共用區
#   有審訂表：再加 --with pymupdf==1.24.14
# 還沒解壓縮：放 zip 的資料夾直接交給工具（核對、解壓、放進共用區、建索引；不連網）
$P moe download --from <放 zip 的資料夾>            # 先預覽
$P moe download --from <放 zip 的資料夾> --yes
```

- 讀音校正（1.2.8）：按「教育部辭典…」→「已經自己下載了：選資料夾…」，選放 zip 的資料夾（叫不出選資料夾的視窗時，可以貼上路徑）→ 確認畫面 → 「同意並放進來」。
  瀏覽器不能把檔案直接交給本機的工具，所以用選資料夾，不支援拖曳。

**4. 怎麼確認成功**

- `$P moe status` 會看到 `OK <位置>/index.json［共用區（moe download 的預設位置）］`、`版本：修訂本 2015_20260929、簡編本 2014_20260929；建立 <時間>`，
  最後一行 `OK detect 會用：…；讀音標準 moe-strict 可以用`（exit 0）。沒有 → `MISSING`、exit 1。
- `detect` 輸出的 TSV 第二行是 `# detect-moe index.json`（不是 `none`），`base` 欄出現 `moe-dict`。
- 讀音校正：「教育部辭典…」的對話框寫「索引 已有：修訂本 …、簡編本 …」；讀音標準選 `moe-strict` 不再跳出「沒有教育部資料」。
  下載之前就匯入的影片要按「用教育部索引重算…」一次（之後匯入的會自動用）。

**5. 換新版本、刪掉舊的**

- 教育部約每年換一次版本編號。`$P moe download`（預覽）會比對：`raw/` 已是目前的版本 → 寫「已經是最新版本」；不是 → 列出「換版：<舊> → <新>」。
  `--yes` 下載新版，**新版核對通過、放好之後才刪舊版**（同一部辭典的舊 xlsx 與它的欄位說明），再重建索引（舊索引在新的建好之前不動）。
- 手動換版：新的 xlsx 放進 `raw/`、把舊的刪掉（同時有兩版時 `moe-build` 取版本編號最新的），重跑 `moe-build`。
- 換版後用 `detect --g2pw-from <舊的 detect.tsv>` 只重算預期讀音（不重跑 g2pW），再 `crosscheck` 看差異。
- 不要了：刪掉整個 `moe/` 資料夾（共用區或專案的）即可；沒有別的地方留檔。

**6. 審訂表（選用）**

- 《國語一字多音審訂表》初稿（101 年 12 月公告、102 年 2 月更新，`polyphone10112_1020207updatemail.pdf`）：
  原址 `http://www.edu.tw/FileUpload/3692-16373/Documents/polyphone10112_1020207updatemail.pdf` 已失效（2026-12-29 連不上），
  Internet Archive 的保存檔：<https://web.archive.org/web/20131008162637/http://www.edu.tw:80/FileUpload/3692-16373/Documents/polyphone10112_1020207updatemail.pdf>。
- 要用的話自己下載，放進 `raw/`，重跑 `moe-build`（要加 `--with pymupdf==1.24.14`）。`detect` 的 `moe_review` 欄會填審訂表的審定音與例詞，**只供參考，不直接決定預期讀音**；
  沒有審訂表也能建索引、用 `moe-strict`（只少了 `moe_review` 欄）。
- **為什麼工具不代為下載**：公告頁沒有載明授權條款，原址也已失效，只能從第三方的保存檔取得；所以只給連結，由使用者自己決定要不要下載。
- 現行正式規範是 88 年公告版（掃描圖、抽不出文字）；索引用 101 年初稿。

**常見錯誤**

| 狀況 | 看到什麼 | 怎麼處理 |
|---|---|---|
| 檔案放錯位置（放在 `moe/` 而不是 `moe/raw/`、放到別的專案） | `moe-build`：`…raw 找不到《重編國語辭典修訂本》` 或 `找不到教育部原始資料目錄` | 照第 2 步的表移到 `raw/`；`moe status` 確認 |
| 解壓縮成多一層資料夾（`raw/dict_revised_…/dict_revised_….xlsx`） | 同上（`moe-build` 只看 `raw/` 底下這一層） | 把 xlsx 移到 `raw/` 底下、刪掉空資料夾；或改用 `moe download --from <放 zip 的資料夾>` |
| 只下載了一部辭典、或下載成字圖／聲音檔 | `moe-build` 找不到另一部；`--from`：`少了《國語辭典簡編本》` | 回第 1 步，下載「文字資料庫」那一列 |
| 版本不對（`raw/` 和索引的版本不同、`raw/` 有兩版） | `moe status`：`raw/ 裡的版本和索引不同，重新建索引` | 刪掉舊版 xlsx、重跑 `moe-build`；或 `moe download --yes` |
| 沒有使用說明 | `moe status`：`使用說明：沒有——使用說明要求完整保留` | 從首頁「pdf版」下載兩份使用說明放進 `raw/` |
| 找不到 uv（建索引要 openpyxl） | `moe download --yes`：exit 2、`這台電腦找不到 uv`（檔案已放好） | 裝 uv（Windows `winget install astral-sh.uv`、macOS `brew install uv`）後再執行一次 `moe download --yes`（只建索引） |
| 記憶體不夠（`MemoryError`，或行程被系統結束） | `moe-build` 中途停下 | 關掉其他程式再試；記憶體很少時先不放審訂表（pymupdf 讀 PDF 最吃記憶體），pymupdf 用 1.24.14 |
| 公司網路擋下載、連不上 | `moe download`：exit 4、`連不上` 或 `逾時` | 設 `HTTPS_PROXY`，或用瀏覽器下載後 `--from` |
| 下載頁改版、找不到檔名 | exit 6、`下載頁…找不到資料檔的連結` | 照第 1 步手動下載，再 `--from` |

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
