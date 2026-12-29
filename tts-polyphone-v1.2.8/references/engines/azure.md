# Azure AI Speech（SSML 專屬轉接）

> 狀態：SSML 產生、PLS 產生、金鑰儲存、連線檢查與合成的離線行為都測過。1.2.0 用真的 Azure 實測過一次：自製的 132 字素材、一個聲音（`zh-TW-HsiaoChenNeural`），整支重配音（C）送了 31 次請求，自驗判出讀音的 15 處都和預期讀音相同。**Azure 的 clear 門檻沒有校準**（自驗的 clear 一律降為試聽、只有 exact 照判）；其他聲音、長稿與 `Retry-After` 只用本機假伺服器驗過。下文標「已知未驗」的格式細節，以實測為準。

## 四題

| 問題 | 答案 |
|---|---|
| 讀音怎麼指定 | SSML `<phoneme alphabet="sapi" ph="注音">原詞</phoneme>`（`apply --mode ssml-sapi`），不必換字；或自訂詞典 PLS（全域、要公開網址） |
| 字幕從哪來 | REST 不回字幕：用**原文**另產（`polyphone.py subs`，依字數比例估時間），不必還原。精確字幕要用 Speech SDK 的 word boundary 事件 |
| 有沒有字級時間戳 | REST 沒有；SDK 有（本 skill 沒有實作 SDK 轉接）→ `verify` 只出試聽清單 |
| 輸出是否確定 | 未驗：要用 SSML 精確指定讀音，就不靠參考音比對判讀 |

## 什麼時候選 Azure

需要台灣口音，**而且**要逐字指定讀音與聲調：教材、朗讀、新聞類（常搭配 `--standard moe-strict`）、專有名詞多、或做了 AI 讀音校對要逐處套用時。
一般影片用 edge-tts 的同音字替換通常就夠。與 edge-tts 的差異：讀音逐處精確（含聲調）、不換字、字幕不必還原；但要付費（依字元數計費，免費層每月有額度）、要金鑰。

## zh-TW 的 sapi 注音格式

依 Azure 官方〈SSML phonetic sets〉的 zh-TW 段（Bopomofo）：

| 項目 | 寫法 | 本 skill |
|---|---|---|
| 符號 | 注音（ㄅㄆㄇ…） | 詞表讀音直接用 |
| 一聲 | 不標，或 `ˉ`（可省） | 不標 |
| 二、三、四聲 | `ˊ` `ˇ` `ˋ` | 照寫 |
| 輕聲 | `˙` 寫在**音節後面**（例「吧」`ㄅㄚ˙`） | 詞表寫在前面（`˙ㄇㄜ`），產 SSML 時自動移到後面 |
| 多字詞 | 音節以空白分隔（官方例 `<phoneme alphabet="sapi" ph="ㄋㄧˇ ㄏㄠˇ">你好</phoneme>`） | 照寫；音節數必須等於原詞的漢字數，否則 ERR |
| 拼音 | **不要用**：zh-TW 送拼音會 HTTP 400（社群回報）；`alphabet` 要小寫 `sapi` | 只產注音 |

已知未驗：輕聲放在音節後面（官方表格寫法）與「一聲寫不寫 `ˉ`」對合成結果有沒有差；PLS（`x-microsoft-sapi`）裡 zh-TW 多音節的分隔符號
（官方只有 en-US 用 ` - ` 分音節的例子，本 skill 先用空白）。以真金鑰實測時確認。

## 產生 SSML

```bash
$P apply --mode ssml-sapi 稿.txt 稿.ssml [--voice zh-TW-YunJheNeural] [--rate=-5%] [--pitch=+2st] [--sentence-break 300ms] [--lexicon-uri https://…/lexicon.pls]
```

- 命中處包 phoneme，其餘文字 XML 跳脫（`& < >`）；`--rate`、`--pitch` 包 `<prosody>`（負值要寫 `--rate=-5%`）；`--sentence-break` 在 。！？ 後插 `<break time>`。
- 範例：`adapters/azure/examples/walkthrough.txt` → `walkthrough.ssml`（含「行號」「第一行」「重試」）、`walkthrough-prosody.ssml`（語速 −5%、句末停 300ms）。
- `--readings <標註檔>`：AI 讀音校對的結果逐處包 phoneme（[../ai-review.md](../ai-review.md)）。

## 自訂詞典（PLS）

```bash
$P pls --out lexicon.pls     # alphabet="x-microsoft-sapi"、xml:lang="zh-TW"
```

- **什麼時候用**：同一批詞在大量稿件、甚至別的工具裡都要唸同一個讀音（全域）。SSML 用 `<lexicon uri="…"/>`（`--lexicon-uri`）引用。
- **限制**：URI 要公開可讀（例 Azure Blob；非公開可用 SAS 網址）；檔案 ≤ 100 KB（超過要拆）；以 URI 快取最多 15 分鐘（改了不會馬上生效）；
  一份詞典只能一個語言；Long Audio API 不支援。
- 詞典是**全域**套用：有上下文條件的詞條、單字詞條、同原詞多讀音的詞條不能放進詞典（`pls` 自動略過並列 WARN）。這些用 SSML phoneme。
- 有人回報詞典沒生效：先用 Azure 官方的詞典驗證工具（Azure-Samples 的 Cognitive-Speech-TTS 裡的 `CustomLexiconValidation`）檢查，再看 15 分鐘快取。

## 共用區與金鑰

**共用區**＝使用者層、與 skill 安裝位置無關、Claude Code 與 Codex 兩邊安裝共用的設定目錄：預設 `~/.tts-polyphone/`（Windows `%USERPROFILE%\.tts-polyphone\`），
環境變數 `TTS_POLYPHONE_HOME` 可改。理由：skill 會裝在兩個地方（`~/.claude/skills/`、`~/.codex/skills/`），金鑰放在安裝目錄裡會被重裝覆蓋、打包時可能被帶出去；
放在 repo 裡會進版控。腳本會拒絕在 skill 安裝目錄或 git repo 裡的共用區。共用區也放詞表的累積層與自訂層（[../lexicon-format.md](../lexicon-format.md)）。

| 檔 | 內容 |
|---|---|
| `azure-speech.key.dpapi` | Windows：金鑰以 **DPAPI（CurrentUser）加密**（`ConvertFrom-SecureString` 不帶 `-Key`：UTF-16LE 明文的 DPAPI blob，存成十六進位文字）；只有同一台機器、同一個 Windows 使用者解得開；PowerShell 5.1、7 與 Python（`scripts/azure_tts.py`，ctypes 呼叫 `crypt32`）讀寫同一個檔 |
| （macOS 鑰匙圈） | macOS（1.2.0）：系統鑰匙圈的 generic password，服務名 `tts-polyphone-azure-speech`、帳號＝登入名稱；用 `security` 指令讀寫，金鑰經 stdin 給 `security -i`，不出現在命令列參數 |
| `azure-speech.key` | Linux：明碼、權限 600（**沒有加密**，只有自己的帳號讀得到）。macOS 1.1.x 也存這個檔：1.2.0 第一次讀到時提示搬進鑰匙圈，使用者同意才搬，搬完刪掉 |
| `azure-speech.region` | 區域（明碼） |
| `azure-speech.voice` | 預設聲音（1.2.0，選用；明碼）：`media fix --engine azure` 沒給 `--voice` 時用 |

**讀取順序**：環境變數 `AZURE_SPEECH_KEY`／`AZURE_SPEECH_REGION` → 共用區 → 互動輸入。互動輸入：金鑰不顯示、區域有預設值（Enter＝`eastasia` 或上次存的），
接著問「**1 儲存／2 僅此次使用（不寫任何檔）**」，預設 2，輸入其他值就再問一次。共用區已有金鑰時不問。
**非互動**（stdin 不是終端機：agent 的工具呼叫、CI、管線）找不到金鑰 → 立刻 **exit 5**，印「找不到 Azure 金鑰：請在自己的終端機執行 set-azure-key（或直接執行合成腳本）輸入；不要把金鑰貼進對話」。

金鑰只在記憶體裡（SecureString；送 HTTP 標頭時才短暫解出），不寫進 log、暫存檔或命令列參數。bash 版用 `curl --config -`（從 stdin 給標頭），金鑰不出現在行程參數。

```powershell
# 設定（使用者在自己的終端機）
powershell -ExecutionPolicy Bypass -File "$SKILL\scripts\set-azure-key.ps1"           # 輸入金鑰與區域
powershell -ExecutionPolicy Bypass -File "$SKILL\scripts\set-azure-key.ps1" -Status   # 只回 已設定／未設定
powershell -ExecutionPolicy Bypass -File "$SKILL\scripts\set-azure-key.ps1" -Remove   # 刪除
```

macOS／Linux：`bash "$SKILL/scripts/set-azure-key.sh" [--status | --remove | --migrate]`（`--migrate`：macOS 把 1.1.x 的明碼檔搬進鑰匙圈）。

三平台都可以用 Python 版（1.2.0；先檢查連線，**通過才存，不通過舊的不動**；任何輸出都不含金鑰）：

```bash
P="python -X utf8 -I -B $SKILL/scripts/polyphone.py"
$P azure set                                   # 輸入金鑰（不顯示）與區域 → 檢查 → 存（Windows DPAPI／macOS 鑰匙圈／Linux 600 檔）
$P azure set --keep-key --region japaneast     # 不重輸金鑰，只改區域（或 --voice 預設聲音）：用已存的金鑰檢查通過才改
$P azure status                                # 已設定／未設定、來源（環境變數／DPAPI／鑰匙圈／檔案）、區域、預設聲音（不解密）
$P azure check                                 # 換權杖＋聲音清單（不合成、不花錢）；只顯示區域、金鑰來源、結果
$P azure voices                                # zh-TW 神經語音清單（取不到用內建的 3 個）
$P azure remove                                # 刪除金鑰（三種存法都清）、區域、預設聲音
$P azure migrate                               # macOS：明碼舊檔 → 鑰匙圈
```

讀音校正工具（1.2.0）的「設定 Azure…」用的是同一套（網頁輸入，經本機服務檢查後交給這個模組存）。
`azure set` exit：0 已存；1 連線檢查不通過（印原因：401 金鑰錯或與區域不符、403 沒有權限、區域不對、連不上、逾時）；2 格式錯或存不了；5 非互動。

刪除與移除：刪除金鑰用 `azure remove`（或 `set-azure-key -Remove`／`--remove`）；移除 skill 或讀音校正**不會**刪共用區的金鑰。

**agent 遇到沒有金鑰時**：不得請使用者把金鑰貼進對話、不得把金鑰當命令列參數或寫進檔；請使用者在自己的終端機執行上面的指令
（Claude Code 可提示使用者在本 session 用 `!` 開頭執行），輸入並選擇是否儲存。

## 合成

```powershell
powershell -ExecutionPolicy Bypass -File "$SKILL\adapters\azure\tts-azure.ps1" -Source text\ -OutDir out\ -DryRun   # 先看：不連網、不讀金鑰
powershell -ExecutionPolicy Bypass -File "$SKILL\adapters\azure\tts-azure.ps1" -Source text\ -OutDir out\ [-Voice zh-TW-YunJheNeural] [-Rate -5%] [-UseReadings]
```

- 端點：`POST https://<區域>.tts.speech.microsoft.com/cognitiveservices/v1`；標頭 `Ocp-Apim-Subscription-Key`、`Content-Type: application/ssml+xml`、
  `X-Microsoft-OutputFormat`（預設 `riff-24khz-16bit-mono-pcm`；也可 `riff-48khz-16bit-mono-pcm`、`audio-24khz-48kbitrate-mono-mp3`…）、`User-Agent`。`-Endpoint` 可改（自訂網域）。
- 輸出 `<name>.ssml`、`<name>.wav`、`<name>.srt`（估計時間）；stdout 每份一行 `<name><TAB><秒數>`。單次合成音訊超過 10 分鐘會被截斷：長稿要拆。
- exit：0 成功；2 用法錯誤；3 HTTP 錯誤（印狀態碼與原因，不留半個 wav）；4 產 SSML 失敗；5 找不到金鑰且非互動。
- bash 版 `adapters/azure/tts-azure.sh`（選用）：同樣流程，選項用環境變數（見腳本開頭）。

## 檢查 Azure 是否可用

輸入金鑰後先跑檢查（讀金鑰的方式同合成腳本，含互動輸入）。三平台：`polyphone.py azure check`（①②）。Windows 另有 PowerShell 版（可加 ③）：

```powershell
powershell -ExecutionPolicy Bypass -File "$SKILL\adapters\azure\check-azure.ps1"            # ①② 不產生合成費用
powershell -ExecutionPolicy Bypass -File "$SKILL\adapters\azure\check-azure.ps1" -Synth     # 加 ③：合成一句（少量費用）
powershell -ExecutionPolicy Bypass -File "$SKILL\adapters\azure\check-azure.ps1" -DryRun    # 只印會呼叫的端點
```

逐項印 `PASS`／`FAIL`／`SKIP` 與 HTTP 狀態碼，最後一行 `RESULT: PASS`／`FAIL`（exit 0／1）：

1. 金鑰與區域能換到存取權杖：`POST https://<區域>.api.cognitive.microsoft.com/sts/v1.0/issueToken`（權杖不印）
2. 語音清單 `GET https://<區域>.tts.speech.microsoft.com/cognitiveservices/voices/list` 回 200，且有 zh-TW 聲音（列出名稱，例 HsiaoChen、YunJhe、HsiaoYu）
3. `-Synth`：合成 `<phoneme alphabet="sapi" ph="ㄉㄧˋ ㄧ ㄏㄤˊ">第一行</phoneme>`，回 200 且有音訊

| 狀態碼 | 原因 | 怎麼修 |
|---|---|---|
| 連不上 | 區域名稱錯（主機不存在）、網路或 proxy | 核對區域拼字（例 `eastasia`）、網路 |
| 400 | SSML 不合法（zh-TW phoneme 用了拼音）或標頭太長 | 用注音；看 `-DryRun` 的 SSML |
| 401 | 金鑰錯，或金鑰與區域不符 | 入口網站 Speech 資源「金鑰與端點」核對，重跑 `set-azure-key` |
| 403 | 沒有權限：資源停用、訂用帳戶限制、區域與資源不符 | 確認資源狀態與區域 |
| 404 | 端點不存在：區域名稱錯或該區域沒有此服務 | 改區域 |
| 429 | 額度或速率超過（免費層每月額度用完、呼叫太快） | 等一下再試或升級定價層 |
| 5xx | 服務端錯誤 | 稍後再試 |

任何輸出都不含金鑰。`-TokenEndpoint`／`-TtsEndpoint` 可改端點（主權雲、自訂網域）。

## 現成影片的整支重配音（1.2.0）

`media fix <影片> --mode c --engine azure`：段落 SSML（命中處 phoneme）送上面的合成端點（Python 標準函式庫，不經 PowerShell）。

- 單次請求：SSML 超過 6,000 字元的段依句子拆成幾次送、音訊接起來（Azure 即時合成一次最多 10 分鐘音訊）。
- **語速（1.2.2）**：每條字幕起點不動（預設）時，整支的語速用 `media rate --engine azure` 量（樣本在 `+0%` 下送 Azure，200 字以內、會計費；`--dry-run` 列字數與預估費用），
  結果寫成 SSML `<prosody rate="-4%">`；`--rate` 可覆寫。實際的語速效果以 Azure 的實際輸出為準（測試只用本機假伺服器）。
- **句中的條目界加 break（1.2.5）**：每條字幕起點不動時，同一句裡兩條字幕之間沒有標點的地方，SSML 加 `<break time="150ms"/>`（文字不變），
  合成出來那裡有停頓、估計的字界對得到，段音才切得準（[existing-media.md](../existing-media.md)〈時間排法〉）。break 不算文字字數；SSML 字元數每處多 21 字元。
- 重試：429、5xx、逾時最多重試 4 次；400／401／403 不重試。1.2.1 起等待由配速層決定（下一節）。
- **配速（1.2.1）**：Azure 的合成（C 的段與自驗參考音、讀音校正的單句重合成）與 edge-tts 走同一個配速層（`polyphone.py` 的 `Pace`），預設依定價層：

  | 定價層 | 官方限制（即時 TTS） | 預設配速 |
  |---|---|---|
  | 免費 F0（預設） | 每 60 秒 20 次請求，不可調 | 一次 1 個、每次間隔 3.2 秒（每分鐘最多 18 次） |
  | 標準 S0 | 預設每秒 30 次（可申請調高到 1,000） | 同時 4 個、間隔 0.05 秒 |

  來源：Microsoft Learn〈Speech service quotas and limits〉
  https://learn.microsoft.com/en-us/azure/ai-services/speech-service/speech-services-quotas-and-limits （頁面更新 2026-12-15，2026-12-28 查證）；
  頁面沒有寫並行數上限，也沒有提到 `Retry-After`（F0 的「一次 1 個」是保守值）。頁面另寫：標準聲音的 HTTP 429 多半是那個區域的那個聲音後端容量不夠，
  不是額度問題。指定定價層：`--azure-plan f0|s0` 或環境變數 `TTS_POLYPHONE_AZURE_PLAN`；直接覆寫：`TTS_POLYPHONE_AZURE_JOBS`、`TTS_POLYPHONE_AZURE_GAP`、
  `TTS_POLYPHONE_AZURE_STOP`。失敗一次間隔放慢一倍（最多 8 倍）、連續成功 3 次減半；**有 `Retry-After` 就至少等那麼久（最多 60 秒）**。
  預覽寫出定價層、配速與「送完至少要多久」。
- **每月免費額度提醒（F0）**：預覽時若這次預估的計費字元（上限）到每月免費額度（50 萬字元）的 80% 以上，預覽與讀音校正的畫面會提醒（只提醒、不擋）。
  額度是整個月、所有用量合計，本工具不知道這個月已經用了多少；超過時 Azure 回 429、合成停下，已完成的段在快取裡。官方額度改了時可用環境變數 `TTS_POLYPHONE_AZURE_FREE_CHARS` 指定。
- 快取：`<媒體所在資料夾>/.tts-polyphone/cache/azure/<鍵>.wav＋.json`（鍵＝聲音＋語速＋SSML）：改詞表後只重送有變的段；中途失敗（exit 3）或取消後重跑從已完成的接著做。
- 字的時間：REST 不回字級時間，段內每個字的時間依音訊能量（停頓 ≥ 120 ms）對到稿子的標點、停頓之間平均分（估計），新字幕與自驗的時間窗都用它。
  1.2.7：對齊時看相鄰兩個錨點之間每字的語音框數是否合理（長段不再把十幾個字擠進零點幾秒），錨點之間依語音框分字；估計長度仍不合理的條目標「字界估計可疑」、
  和前後條併成一片。快取的 `est` 改成 3，舊快取在本機重估、不重送（[existing-media.md](../existing-media.md)〈時間排法〉）。
- 自驗：參考音＝同一個 Azure 聲音、同一句、只把這個字的 phoneme 換成各讀音（會多送一些字；預覽列出）；門檻沒有對 Azure 校準：clear 一律降為試聽。
- 預覽（`--dry-run`）不連網、不讀金鑰：要送的請求數、文字字數、SSML 字元數、自驗參考音、預估費用。
- 預估費用（**估計**）：以神經語音即時合成的公開單價 US$15／100 萬字元計，計費字元取「要唸的文字字數」～「整份 SSML 字元×2」的範圍
  （Azure 的計費字元規則與中文字算法以官方定價頁為準：https://azure.microsoft.com/pricing/details/speech/ ；免費層 F0 每月 50 萬字元）。
- `--azure-max-chars N`：這次要送的字數超過 N 就不送（exit 2）；`--azure-key-stdin`：金鑰從 stdin 第一行讀（讀音校正的「只這次用」）；`--region` 指定區域。
- exit：0 完成；1 完成但自驗有唸錯／字幕 check 有命中／放不下；2 用法或資料錯；3 Azure 回報錯誤（已完成的在快取裡）；5 找不到金鑰且非互動。

已知問題：從 PowerShell 7 啟動 Windows PowerShell 5.1（`powershell.exe`）時，若繼承了 7 的 `PSModulePath`，5.1 可能載不到 `ConvertTo-SecureString`；
直接在 5.1 的視窗執行，或啟動前清掉 `PSModulePath`。
