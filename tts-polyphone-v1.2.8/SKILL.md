---
name: tts-polyphone
description: >-
  中文（台灣華語）TTS 配音的破音字、多音字讀音處理：用讀音詞表與上下文規則找出會唸錯的地方，
  依 TTS 引擎的能力轉成同音字替換稿（並把字幕還原成原字）或 SSML phoneme（Azure sapi 注音），
  再用字幕檢查、同音字參考音比對與試聽清單確認唸對；可讓執行 skill 的 AI 逐處校對讀音、把校正紀錄累積成詞表。
  edge-tts 有完整範例；Azure 有 SSML 轉接、金鑰設定（Windows DPAPI／macOS 鑰匙圈／Linux 檔案）、服務檢查與現成影片的整支重配音；piper 與其他引擎有說明與限制。
  只有現成影片（或音檔）＋字幕（SRT／VTT／ASS／SSA／SBV／LRC）時，可匯入成原文稿、比對影片的 edge-tts 原聲音，
  比對得到就自動檢查原片讀音，比對不到只出試聽清單附影片片段；再依修正計畫出修正稿（A），或用 edge-tts 整支重配音、
  自驗、每條字幕的起點對齊原片（自動量測語速）並產生新影片（C）。
  使用者替影片、課程、旁白、podcast 做中文 TTS 配音，提到破音字、多音字、讀音不對、TTS 唸錯、
  配音唸錯字、字幕出現奇怪的同音字、同音字替換、字幕還原、edge-tts 讀音、Azure SSML、phoneme、注音標讀音、
  讀音校對、教育部讀音、下載 g2pW 模型、下載教育部辭典、檢查現成影片的讀音、影片字幕檢查時使用。觸發語例如：破音字、多音字、TTS 唸錯、配音讀音不對、「行號」唸成 ㄒㄧㄥˊ、
  字幕還原、Azure SSML 注音、Chinese TTS mispronunciation, polyphone, heteronym, edge-tts pronunciation,
  SSML phoneme zh-TW。不適用：英文或其他語言的發音、語音辨識（ASR）、聲音克隆、沒有文字輸入的語音產生工具
  （例如 NotebookLM 語音摘要只能在提示裡寫念法）。
---
<!-- tts-polyphone-version: 1.2.8 -->
<!-- written against: tts-polyphone 1.2.8：edge-tts 7.3.1（verify、media）／7.4.3（CLI）、g2pW 0.1.2、Azure AI Speech REST（cognitiveservices/v1）、ffmpeg／ffprobe（media、verify） -->

# tts-polyphone

中文 TTS 會把破音字唸錯（「行號」唸成 ㄒㄧㄥˊ、「重試」唸成 ㄓㄨㄥˋ）。讀音是語言事實、與引擎無關；「怎麼讓引擎唸對」才因引擎而異。
所以這個 skill 分兩半：**核心**只管「哪裡、該唸什麼」（詞表、比對、字幕），**轉接**管「怎麼送進引擎、字幕怎麼回來、能不能驗證」。

## 先找到 skill 目錄

下文的 `$SKILL` 指本檔所在的目錄（Claude Code 通常是 `~/.claude/skills/tts-polyphone/`，Codex 是 `~/.codex/skills/tts-polyphone/`；
以實際讀到本檔的位置為準）。腳本都用相對 `$SKILL` 的路徑，不要假設安裝在哪一邊。

- 核心：`python -X utf8 -I -B "$SKILL/scripts/polyphone.py" …`（只用標準函式庫；macOS／Linux 可用 `python3`）
- Windows 的 Git Bash：交給 python 的路徑先 `cygpath -m` 轉成 `C:/…`
- 工作目錄 `--workdir`（預設目前目錄下 `.tts-polyphone/`）放報告、快取、模型、索引；提醒使用者加進 `.gitignore`
- `media` 子指令的中間檔預設放在媒體所在資料夾的 `.tts-polyphone/media/`（`--workdir` 指定時改在 `<workdir>/media/`）

## 流程總覽

1. **盤點稿件**：送 TTS 的文字檔（UTF-8，一份稿件一個 `.txt`）。**原文稿不改**；送引擎的是另產的替換稿或 SSML。
2. **選引擎與讀音標準**：見下方〈引擎選擇〉〈讀音標準〉。
3. **套詞表**：`apply`（`substitute`／`ssml-sapi`／`plain` 三種輸出，依引擎選）。新稿件或詞表沒涵蓋的領域，可先做〈AI 讀音校對〉。
4. **合成**：用轉接腳本（edge-tts：`adapters/edge-tts/tts-edge.sh`；Azure：`adapters/azure/tts-azure.ps1`）。
5. **字幕**：替換稿產生的字幕要 `restore-subs` 還原成原字；`check` 確認字幕不含替換字（edge-tts 範例已內建這兩步）。
6. **驗證（進階、選用）**：`detect` → `verify` → `report`：同音字參考音比對＋試聽清單。
7. **試聽**：自動判讀約三成是 unsure，一定要人耳聽試聽清單。
8. **記錄**：使用者確認後才用 `learn` 記進累積詞表（不自動記）。改了詞表就對全部稿件重跑 `apply` → 重出 → `check`。

端到端順序、何時跑 detect／verify：[references/workflow.md](references/workflow.md)。
手上只有做好的影片或音檔＋字幕：見下方〈只有現成影片＋字幕時〉。

## 指令速查

```bash
P="python -X utf8 -I -B $SKILL/scripts/polyphone.py"
$P apply 稿.txt 稿.tts.txt                                   # 同音字替換稿（edge-tts 等不收 SSML 的引擎）
$P apply --mode ssml-sapi 稿.txt 稿.ssml                     # Azure SSML：命中處包 <phoneme alphabet="sapi" ph="注音">
$P apply --mode plain 稿.txt                                 # 不改字、只列命中（給沒有讀音控制的引擎當試聽清單）
$P restore-subs 稿.srt 稿.txt 稿.tts.txt                     # 字幕還原成原字（srt vtt ass ssa sbv lrc；非 UTF-8 加 --encoding）
$P check 字幕目錄/                                           # 字幕不得含替換字詞（exit 1＝有；目錄查 6 種副檔名）
$P media import 影片.mp4                                     # 現成影片／音檔＋同名字幕 → 原文稿、句子時間、16 kHz 音軌（要 ffmpeg）
$P media fix 影片.mp4 --mode a                              # 修正計畫＋修正稿（替換稿；--engine azure 寫 SSML）→ 影片所在資料夾/fixed/
$P media fix 影片.mp4 --mode c --dry-run                    # 整支重配音的預覽（每條字幕：原長、可用時間、新長、變速、放不放得下）；不合成、不連網
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media rate 影片.mp4   # 量測新聲音的語速（送約 200 字以內；--dry-run 只列字數）→ 整支引擎語速
$P media fix 影片.mp4 --mode c --engine azure --dry-run     # Azure 版預覽：要送的段數、字數、預估費用、SSML（不連網、不讀金鑰）
$P azure status  /  azure check  /  azure set  /  azure remove   # Azure 金鑰：狀態、連線檢查、設定（先檢查、通過才存）、刪除；不顯示金鑰
$P pls --out lexicon.pls                                     # 由詞表產生 Azure 自訂詞典（PLS）
$P lexicon --show-layers --word 行號                         # 四層詞表各層檔案與筆數；某個詞採用哪一層
$P review prepare 稿.txt  /  review check 稿.txt 稿.readings.tsv   # AI 讀音校對
$P learn add --src 量好 --dst 良好 --reading "ㄌㄧㄤˊ ㄏㄠˇ" --engine edge-tts:zh-TW-HsiaoChenNeural --method listen
$P learn export                                              # 累積詞表 → 可併入下一版起始詞表的格式
$P model download                                            # g2pW 模型（detect 要用）：預覽來源、授權、大小、位置；加 --yes 才下載
$P model check                                               # 模型在哪裡、完不完整
$P moe download                                              # 教育部辭典（moe-strict 要用）：預覽來源、授權、出處、檔名、大小、位置；加 --yes 才下載並建索引
$P moe status                                                # 教育部索引在哪裡、版本、建立時間、來源（detect 會用哪一份）
```

全域選項（放在子指令前）：`--lexicon`（專案詞表）、`--policy`、`--layers`、`--standard`、`--workdir`。
`apply` 的 `--engine 引擎:聲音` 只用「適用」欄含它的詞條。exit：0 正常；1 原文已含替換字／字幕還原後仍含替換字／`check` 有命中／`review check` 不合格；
2 用法或資料錯（含找不到 ffmpeg、字幕不是 UTF-8 又沒給 `--encoding`、找不到 g2pW 模型）；3 `moe-strict` 沒有教育部資料。`model download`、`moe download` 另有 4（網路）、6（核對不過）、130（中斷），見 [detect-data.md](references/detect-data.md)。進階子指令（`detect`、`verify`、`report`、`crosscheck`、`moe-build`、
`media voice`、`media verify`、`media rate`、`media fix --mode c`）要臨時套件，指令見 [references/workflow.md](references/workflow.md)。`media fix` 的 exit 另見 [existing-media.md](references/existing-media.md)
（Azure 的 C 另有 3＝Azure 回報錯誤、5＝找不到金鑰）。`azure` 子指令：0 正常；1 連線檢查不通過；2 用法或存不了；5 非互動找不到金鑰。

## 引擎選擇

| 引擎 | 讀音怎麼指定 | 字幕 | `verify` | 說明 |
|---|---|---|---|---|
| **edge-tts**（免費、完整範例） | `substitute`：同音字替換（不收 SSML） | edge-tts 依輸入產 srt → **要還原** | ✅ | [engines/edge-tts.md](references/engines/edge-tts.md)；含截短偵測（預設開） |
| **Azure AI Speech**（付費、最準） | `ssml-sapi`：逐處 `<phoneme alphabet="sapi">` 注音（含聲調）；或 PLS 自訂詞典 | REST 不回字幕 → 用原文另產（不必還原） | 稿件：只出試聽清單；現成影片的 C：自驗（未校準，1.2.0） | [engines/azure.md](references/engines/azure.md) |
| **piper**（本機） | 只能 `substitute`；只有 zh_CN 聲音 | 不產字幕 → 原文另產 | 只出試聽清單 | [engines/piper.md](references/engines/piper.md)；不建議用於台灣華語 |
| 其他有文字輸入的引擎 | 先查有沒有 SSML phoneme 或注音／拼音輸入 | 依引擎 | 依有沒有字級時間戳 | [engines/other.md](references/engines/other.md)：四題檢查清單 |
| NotebookLM 這類沒有文字層的工具 | 無法指定 | — | — | **不適用**：只能在提示寫念法、產出後抽聽 |

## 讀音標準

| 標準 | 意思 | 什麼時候用 |
|---|---|---|
| `common`（預設） | **接受常用讀法**：教育部讀音與台灣常用讀法不同時兩讀都算對（政策表 `accept`，例「當作」ㄉㄤ／ㄉㄤˋ、「和」ㄏㄜˊ／ㄏㄢˋ） | 一般影片、課程、podcast |
| `moe-strict` | **只認教育部讀音**：忽略 `accept`；`override` 仍有效但報告標成「人工指定」；詞表讀音與教育部不同時列警告 | 教材、新聞、朗讀比賽類 |

切換：`--standard moe-strict`（命令列）＞專案 `<workdir>/config.json`＞共用區 `~/.tts-polyphone/config.json`（`{"standard": "moe-strict"}`）。
影響 `detect`、`verify`、`report`、`crosscheck`、`review check` 的判定與報告分類；`apply`、`check` 不受影響。
`moe-strict` 要教育部索引：`moe download`（先預覽，使用者同意才加 `--yes`）從教育部「國語辭典公眾授權網」下載兩部辭典到共用區 `moe/` 並建索引；
手動下載的放法與逐步說明見 [references/detect-data.md](references/detect-data.md)。沒有時明確失敗（exit 3），不會悄悄退回 `common`。
找索引的順序：`--moe` → 專案 `<workdir>/moe/index.json`（1.2.5 以前的位置，照舊有效）→ 共用區 `moe/index.json`。

## 詞表四層（後面的蓋過前面）

| 層 | 位置 | 誰改 | 會不會被 skill 更新覆蓋 |
|---|---|---|---|
| 1 固定詞表 | `$SKILL/data/lexicon-starter.tsv`、`policy-starter.tsv` | 隨 skill 版本 | **會**（不要改這裡） |
| 2 累積詞表 | 共用區 `lexicon-learned.tsv`、`policy-learned.tsv` | 只由 `learn` 寫 | 不會 |
| 3 自訂詞彙表 | 共用區 `lexicon-custom.tsv`、`policy-custom.tsv` | 使用者手改，存檔後下一次執行就生效 | 不會 |
| 4 專案本地詞表 | `--lexicon`／`--policy` | 專案自己 | 不會 |

共用區＝使用者層、與安裝位置無關、Claude Code 與 Codex 共用：預設 `~/.tts-polyphone/`（Windows `%USERPROFILE%\.tts-polyphone\`），`TTS_POLYPHONE_HOME` 可改。
skill 安裝、更新、重裝都不寫也不刪共用區。**要改讀音時，一般改自訂詞彙表**（第一次用到時自動建立只有表頭與範例的空檔）。
同（原詞, 上下文條件）只採用最優先的那層；`--layers builtin,custom` 可只用某幾層；`lexicon --show-layers --word <詞>` 看採用哪一層。
欄位與寫法：[references/lexicon-format.md](references/lexicon-format.md)。

## 校正紀錄怎麼累積、怎麼升級成 skill 內建

1. 試聽或 `verify`（exact／clear）確認某個詞在某個上下文唸錯、用什麼替換字或注音修好之後，**先問使用者要不要記錄**；不自動記。
2. 記錄：`learn add`（手動）或 `learn add --from-suggestions <report>/suggestions.tsv --ids S001`（`report` 的詞表建議要指定編號才會寫入）。
   每筆帶證據：聲音（`--engine 引擎:聲音`）、判定方式（`exact`／`clear`／`listen`）、日期、讀音標準、範例句。專案專用的加 `--local`。
3. 衝突（同原詞同上下文、讀音或替換不同）會列出、不覆蓋；使用者選定後才加 `--replace`。
4. 要自己維護某筆：`learn promote <原詞>` 搬到自訂詞彙表。
5. 升級成 skill 內建：`learn export` 產生 `lexicon-export.tsv`（格式同起始詞表、範例句與日期時間已拿掉、附「建議併入／只留本機」），
   交給 skill 維護者併入下一版 `data/lexicon-starter.tsv`。匯出不改 skill 本身。

## AI 讀音校對（選用）

執行 skill 的 AI（Claude Code、Codex）自己判斷讀音，腳本把關；**腳本不呼叫任何 LLM、不需要金鑰**。原文稿與字幕檔都不改。

1. `review prepare 稿.txt` → `稿.readings.tsv`：要判斷的位置（高風險字＋同音字參考表的字，`--scope`／`--chars` 可改）、前後文、詞表已涵蓋的讀音；長稿分段。
2. AI 逐段讀前後文，每列填「建議讀音」（注音含聲調）、「信心」（high／medium／low）、「理由」。不確定就填 low。
3. `review check 稿.txt 稿.readings.tsv [--detect …] [--moe …]`：擋格式、注音、位置錯；與四層詞表、教育部、g2pW、讀音標準對照，
   **意見不同或信心 low 的列進試聽清單**。不合格（exit 1）就修標註檔重跑。
4. 套用：`apply --readings 稿.readings.tsv`。Azure（`ssml-sapi`）逐處包 phoneme，最準；edge-tts（`substitute`）用 `data/refs.tsv` 的同音字逐處替換，
   找不到合適的字就不換、列進試聽清單。**詞表優先**：兩者讀音不同時以詞表為準並列出衝突，讓使用者決定要不要改詞表。
5. 試聽確認後要記成詞表才用 `learn`。AI 也會判錯：一定要對照與試聽。

什麼時候值得做：新稿件、詞表沒涵蓋的領域；選 Azure 時建議做。edge-tts 逐處替換會換掉很多字、可能改變斷詞語調，只在需要時用。
細節：[references/ai-review.md](references/ai-review.md)。

## 只有現成影片＋字幕時

稿件已經做成影片（或音檔），手上只剩影片和字幕，想知道影片哪裡唸錯：

1. `media import <影片或資料夾>`：字幕（SRT／VTT／ASS／SSA／SBV／LRC）→ 原文稿 `<檔名>.txt`＋條目與句子對照＋16 kHz 音軌，
   句子時間用靜音邊界校正、偵測背景聲。只要 ffmpeg，不呼叫 TTS，原檔不動。雙語字幕只取含漢字的行；ASS 可 `--style` 指定樣式。
2. `detect <匯入目錄>/<檔名>.txt --out <匯入目錄>/report/detect.tsv`（同一般稿件）。
3. `media voice <影片>`：在 edge-tts zh-TW 聲音裡比對影片的聲音與語速（免費、要連網）。
4. `media verify <影片>`：比對到原聲音、而且影片這一句和同聲音的合成是同一段音 → **L1**，在合成音上跑 `verify`（exact／clear／unsure 照舊）；
   比對不到 → **L3**，只出試聽清單，每處附影片片段，不給自動判定。輸出格式同 `verify`，`report` 與讀音校正工具照舊讀得了。
   合成不到參考音的句子不當判讀結果：列試聽、標「參考音合成失敗」。上百句的影片要合成上千個參考音，edge-tts 有配速（1.2.1，見下）。

**edge-tts 配速（1.2.1）**：所有 edge-tts 請求（`verify`、`media voice／verify／fix`、`tts-edge.sh`、讀音校正工具）走同一個配速層：
同時 2 個、相鄰請求間隔 0.5 秒、失敗自動放慢、連續 6 句失敗而且對照句也失敗（服務暫時擋下）就停下並寫「稍後重跑會接著做」（已合成的在快取裡，不重送）。
可調：`--jobs`／`--edge-gap`／`--edge-stop`，或環境變數 `TTS_POLYPHONE_EDGE_JOBS`／`TTS_POLYPHONE_EDGE_GAP`／`TTS_POLYPHONE_EDGE_STOP`。
Azure 也走同一個配速層，預設依定價層（F0 一次 1 個、每 3.2 秒一次；S0 同時 4 個；`--azure-plan` 或 `TTS_POLYPHONE_AZURE_PLAN`），有 `Retry-After` 就照等：[references/engines/azure.md](references/engines/azure.md)〈配速〉。
`zh-TW-YunJheNeural` 的非預設語速服務端不給（實測），改用 `+0%` 判。細節：[references/engines/edge-tts.md](references/engines/edge-tts.md)〈配速〉。

比對不到原聲音時有兩條路：只出試聽清單（L3），或換指定的引擎／聲音依字幕整支重產（C）。
**不要自己指定一個聲音硬套三級門檻**（不同聲音時數字沒有意義）。Azure 不支援 `media verify`（原片的聲音比對只對 edge-tts）；L2、B（只換改過的句子）不做。

5. `media fix <影片> --mode a|c`：先算**修正計畫** `<檔名>.fix.tsv`（四層詞表＋`media verify` 判出的唸錯處＋讀音標註檔；記下詞表雜湊，詞表改了會提示重算），
   `--confirmed <tsv>`（1.2.3，讀音校正工具寫的「這份已確認的讀音」）逐處最優先：蓋過詞表、verify、標註檔，一處只標一次（來源記 `confirmed`），
   - **A 修正稿**：替換稿 `<檔名>.tts.txt`（edge-tts）或 SSML `<檔名>.ssml`（`--engine azure`，每段前 `<!-- cue … -->`、句子包 `<s>`）＋照原字幕條目的對照表，交回原流程重產。
   - **C 整支重配音**（edge-tts）：依段合成（段＝長停頓切的段；快取鍵＝聲音＋語速＋送出的文字，改詞表後只重產有變的段）→ 在送出的段音上自驗（`verify`）→
     **每條字幕起點不動**（1.2.2 預設）：段音依字級時間戳切成每條字幕一片，新語音從原片這條字幕的語音起點（匯入時靜音校正過的時間，校正不到用字幕起點）開始；
     沒有漢字的條目（「OK」「2026」）原片那段有人聲、可以唸的，照字幕原文插回它所在的句子一起合成（1.2.8；沒有讀音檢查，列入試聽）；
     整支的引擎語速先量測（`media rate`：新聲音在 `+0%` 下合成約 200 字以內的樣本、和原片比 → 例 `-4%`；`--rate` 可覆寫，覆寫時不量測；
     沒有量測結果時執行前自動量測；換聲音或引擎量測就失效），剩下的差距每條用 `atempo` 微調 **1/1.15～1.15 倍**（目標是原片這條的語音長度，
     超過可用時間才再加速）；加速到 1.15 倍仍放不下 → 列出那幾條（條目、文字、要多幾秒），不產出、exit 1。**影片一律不延長**（影片串流不重新編碼、長度不變），
     **字幕沿用原檔**（條目、文字、時間都不變；仍跑 `check`）→ 成品 L1 抽驗。舊的段對齊（整體比例、借空檔、延長畫面、重算字幕時間）用 `--align segment`。
     聲音預設用 `media voice` 比對到的原聲音，比對不到用 HsiaoChen；HsiaoChen `+0%` 以外沒有校準：clear 降為試聽、只有 exact 照判。
     只有音檔時輸出音檔。原片有背景聲會提示，`--narration-only` 只輸出新旁白音軌。
   - **C 用 Azure**（`--engine azure`，1.2.0）：同樣的流程，段落送 SSML（命中處 `<phoneme alphabet="sapi">` 注音）到 Azure REST（標準函式庫）；
     聲音用 `--voice`（zh-TW 神經語音，`azure voices` 列出）或共用區的預設聲音，否則 HsiaoChen。快取鍵＝聲音＋語速＋SSML：只重產有變的段，
     中途失敗（exit 3）或取消後重跑從已完成的段接著做；429／5xx／逾時退避重試、401／403 不重試。REST 不回字級時間：段內每個字的時間依音訊能量與標點估計。
     自驗的參考音用同一個 Azure 聲音、同一句、只把這個字的 phoneme 換成各讀音；門檻沒有對 Azure 校準：clear 一律降為試聽。`--azure-max-chars` 可設這次送出字數的上限。
   - `--dry-run`：只寫計畫與預覽，不合成、不連網（Azure 也不讀金鑰；另寫要送的請求數、字數與預估費用）。沒有量測結果時，預覽的新長寫「估計（未量測）」
     （假設新聲音和原片一樣快），並列出量測要送幾個字。`--mode b` 不提供（exit 2）。
   - 輸出只新增到 `<影片所在資料夾>/fixed/`：同名檔已存在就改用 `<檔名>-2.*`，`--force` 才覆蓋；原影片、原字幕、原文稿一律不動。

指令、格式細節、L1／L3、修正計畫格式、時間排法、限制：[references/existing-media.md](references/existing-media.md)；L1 門檻與量測、C 的自驗規則：[references/verify-method.md](references/verify-method.md)〈L1〉〈C 的自驗〉。

`$UV`＝[references/workflow.md](references/workflow.md)〈偵測與驗證〉的臨時套件指令（g2pW、edge-tts、librosa…）。

```bash
$P media import 課程/第1章.mp4                                # → 課程/.tts-polyphone/media/第1章/
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py detect 課程/.tts-polyphone/media/第1章/第1章.txt --out 課程/.tts-polyphone/media/第1章/report/detect.tsv --moe none
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media voice 課程/第1章.mp4
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media verify 課程/第1章.mp4       # 只要試聽清單、不呼叫 TTS：$P media verify … --level L3
$P media fix 課程/第1章.mp4 --mode c --dry-run                # 預覽（不合成、不連網）
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media rate 課程/第1章.mp4   # 量測語速（要連網；不做的話 C 執行時會先自動量測）
$P media fix 課程/第1章.mp4 --mode a                          # A：→ 課程/fixed/第1章.tts.txt、.fix-cues.tsv、.fix-sentences.tsv、.fix.tsv
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media fix 課程/第1章.mp4 --mode c   # C：→ 課程/fixed/第1章.mp4、.vtt（原檔）、.fix-timing.tsv、.fix-report.md…
```

## 選用 Azure 時的做法

**什麼時候選 Azure**：需要台灣口音、而且要逐字指定讀音與聲調（教材、朗讀、專有名詞多的稿件）。Azure 收 SSML，
zh-TW 的 `<phoneme alphabet="sapi">` 用**注音**（含聲調；不要用拼音，zh-TW 送拼音會 HTTP 400），所以不必換字、字幕也不必還原。

步驟：
1. 使用者有 Azure Speech 資源（金鑰＋區域）。**金鑰由使用者自己輸入**（三種方式存的是同一份）：
   - 讀音校正工具的「設定 Azure…」（網頁輸入，經本機服務先檢查連線、通過才存）；
   - 終端機 `polyphone.py azure set`（輸入時不顯示；先檢查、通過才存）；
   - 終端機 `scripts/set-azure-key.ps1`（Windows）／`scripts/set-azure-key.sh`（macOS／Linux）。
   存法：**Windows DPAPI**（只有這台電腦、這個使用者解得開；PowerShell 與 Python 讀寫同一個檔）、**macOS 鑰匙圈**（1.1.x 的明碼檔第一次讀到時提示搬進鑰匙圈）、
   **Linux 權限 600 的檔（沒有加密）**。區域與預設聲音另存（不是祕密）。或直接執行合成腳本，沒有金鑰時它會請使用者輸入，再問要不要儲存，預設不存。
2. 檢查服務：`polyphone.py azure check`（三平台；換權杖、語音清單有 zh-TW 聲音；只顯示區域、金鑰來源、結果）或 `adapters/azure/check-azure.ps1`（`-Synth` 合成一句，會產生少量費用）。
3. 先看要送的內容：`adapters/azure/tts-azure.ps1 -Source 稿件目錄 -OutDir 輸出 -DryRun`（不連網、不讀金鑰）。
4. 合成：拿掉 `-DryRun`。字幕用原文另產（依字數比例估時間，精確字幕要用 SDK 的 word boundary）。
5. 詞表沒涵蓋的稿件建議先做〈AI 讀音校對〉，再 `-UseReadings`。

與 edge-tts 的差異：讀音逐處精確（含聲調）、不換字、字幕不必還原；但要付費（依字元數）、要金鑰、稿件的 `verify` 只能出試聽清單。
現成影片要整支重配音：`media fix --mode c --engine azure`（見上方〈只有現成影片＋字幕時〉）。刪除已存的金鑰：`polyphone.py azure remove`。

**agent 遇到沒有金鑰時**：
- 不得請使用者把金鑰貼進對話；不得把金鑰當命令列參數、寫進檔案或環境變數設定檔。
- 請使用者在**自己的終端機**執行 `polyphone.py azure set` 或 `set-azure-key`（或在讀音校正工具按「設定 Azure…」）輸入。Claude Code 可提示使用者在本 session 用 `!` 開頭執行，例如
  `! python -X utf8 -I -B "<skill 目錄>/scripts/polyphone.py" azure set`。
- agent 不解密、不讀出、不複製金鑰；要知道狀態用 `azure status`（不解密）、`azure check`（只顯示區域、金鑰來源、結果）。
- 由 agent 的工具呼叫執行合成腳本時是非互動：找不到金鑰會立刻 exit 5 並印提示，不會卡住。
- 費用提醒：合成依字元數計費，免費層每月有額度；先 `-DryRun`／`--dry-run`（C 的預覽列出要送的字數與預估費用；估計值，以 Azure 定價頁為準）。

細節（端點、輸出格式、PLS 詞典、注音格式、共用區、錯誤碼）：[references/engines/azure.md](references/engines/azure.md)。

## 規則

- **原文稿不改**；替換稿、SSML、標註檔都是另產的。字幕最後一定要 `check`。
- 替換字必須和原詞等長、不同，也不能本來就出現在稿件裡（`apply` 會擋）。
- 詞表的「要不要換字」是某個聲音的實測結果：換聲音要重新驗證（`--engine 引擎:聲音`、「適用」欄）。
- 校正紀錄、`report` 的詞表建議、AI 標註都**不自動寫入詞表**；使用者確認後才 `learn`。
- 金鑰不印、不進對話、不進命令列參數、不進 repo；共用區不能在 skill 安裝目錄或 git repo 裡。
- 教育部辭典資料與 g2pW 模型**不得放進 skill 或任何 repo、網站、發行檔**（授權與大小）：都由使用者的電腦從官方來源下載
  （`model download`、`moe download`，先預覽、使用者同意才加 `--yes`）；本機建的 `index.json` 也不散布。
- **agent 遇到 `moe-strict` 沒有教育部資料時**：先執行 `moe download`（不加 `--yes`）把來源網址、授權與原文連結、出處標示、檔名、大小、位置、
  「不得散布」給使用者看，使用者同意後才加 `--yes`；不從其他網站或鏡像下載。《國語一字多音審訂表》只給連結（Internet Archive 的保存檔），
  **不代為下載**（公告頁沒有載明授權條款、原址已失效）；使用者自己下載的放進 `raw/` 再 `moe-build`。
- **agent 遇到沒有 g2pW 模型時**：先執行 `model download`（不加 `--yes`）把來源、授權、大小、位置、磁碟空間給使用者看，使用者同意後才加 `--yes`；
  不從其他網站或鏡像下載。已經有模型的使用者用 `--model` 或 `TTS_POLYPHONE_G2PW_MODEL` 指定。

## 參考文件

| 文件 | 內容 |
|---|---|
| [references/workflow.md](references/workflow.md) | 端到端流程、進階子指令的臨時套件指令、接進自己的 QA |
| [references/lexicon-format.md](references/lexicon-format.md) | 詞表與政策表欄位、上下文條件、套用順序、四層、兩種讀音標準下的讀法、怎麼加詞條 |
| [references/ai-review.md](references/ai-review.md) | AI 讀音校對：標註檔格式、`review check` 對照規則、套用與限制 |
| [references/verify-method.md](references/verify-method.md) | 同音字參考音比對、三級門檻、限制、換引擎怎麼校準；L1（現成影片）的門檻與量測 |
| [references/existing-media.md](references/existing-media.md) | 只有現成影片＋字幕：匯入、三種做法、L1／L3、字幕格式細節、限制 |
| [references/detect-data.md](references/detect-data.md) | g2pW 模型（一行指令下載、找模型的順序、手動下載）、教育部辭典（一行指令下載、手動下載的逐步說明、放哪裡、建索引、換版、授權與出處、常見錯誤）、分層規則 |
| [references/engines/](references/engines/) | edge-tts、Azure、piper、其他引擎 |

## 1.2.8 更版說明

- **修正：C（每條字幕起點不動）只有「OK」「2026」這類沒有漢字的條目，原片那段有人聲時新影片那段沒有聲音**。匯入時不收沒有漢字的行（原文稿、
  讀音偵測、讀音校正的進度都不變），1.2.7 以前 C 換掉整條音軌，那段的人聲就不見了。1.2.8 的 C 重讀原字幕，沒有漢字的條目逐條判斷：
  - **配音**：有拉丁字母或數字（常見符號跟著唸，例 `50%`、`A+B`），**而且原片在那條的時間內確實有人聲**（高於語音位準 −30 dB 的聲音合計 ≥ 0.15 秒；
    條目時間頭尾各 0.1 秒不算；相鄰條目的語音拖進這條的字幕時間的部分不算）。照**字幕原文**插回它所在的句子（在兩句之間的併進時間比較近的那一句），
    和前後條一起合成；排法同一般條目（起點不動、1/1.15～1.15、NO-FIT、併片退路、加逗號、尾字檢查）。沒有讀音檢查（讀音偵測只管漢字），
    數字、縮寫照引擎預設的唸法（「2026」唸成「二〇二六」或「兩千零二十六」由引擎決定，請試聽），要改就改稿或在詞表加替換（詞表也套到這些條目）。
  - **不配音**（照舊，新影片那段沒有聲音）：只有符號或音效標籤（`♪`、`[Music]`、`(laughs)`、`...`）、網址、檔案路徑、電子郵件、
    原片那段沒有人聲。預覽、報告、`INFO` 行列出配音的與不配音的條目（含原因）；配音的列入試聽清單。
  - 輸出：`fix-timing.tsv` 新欄 `kind`（`han`／`latin`＝沒有漢字的條目）；預覽 JSON 每條多 `kind`、另有 `nonhan`（`dubbed`、`skipped`＋原因）；
    `verify-meta.json` 的 `media_fix.cues.nonhan`；摘要行「沒有漢字的條目配音 N 條（沒有配音 M 條）」。`.tts.txt`、`.ssml`、`fix-cues.tsv`、
    `fix-sentences.tsv` 是插入後的稿件（字位置照插入後的）；**自驗的 `verify.tsv` 位置照原文稿**（讀音校正讀回確認清單用），修正計畫檔 `.fix.tsv` 也照原文稿。
  - 只在 C 的「每條字幕起點不動」；A 修正稿與 `--align segment` 不變。
- **修正：C 的條目起點被吸到前一條的逗號停頓**（1.2.2 起）。條目在句中切開、前一條結尾前 1～3 個字有逗號時，在字幕起點 ±0.6 秒內找靜音結束處
  常找到那個逗號停頓的結束（後面的語音其實是前一條逗號後的字），下一條的起點被提早 0.2～0.4 秒，前一條的可用時間變短、可能被列為放不下。
  1.2.8：前一條在條目界前 1～4 個字有句內標點、條目界本身沒有標點時，只採用字幕起點前 0.10 秒以內或之後的靜音結束處；
  這一條開頭幾個字後有標點時，離「那個停頓預期結束的時間」比離字幕起點近的靜音結束處也不採用。找不到就用字幕起點（`quality` `subtitle`，同以前）。
  自製素材 28 條：1.2.7 有 5 條被提早 0.23～0.42 秒、新聲音同原片語速時 5 條 NO-FIT；1.2.8 起點誤差 ≤ 0.08 秒（字幕本身的偏差）、放得下；
  其他 22 條和 1.2.7 相同。
- 快取：條目起點的快取（`<檔名>.cue-times.json`）版本改成 2，第一次用 1.2.8 會重算（本機、不連網）；有配音的非漢字條目的段送出的文字變了，會重新合成那幾段。
- 測試用的開關（只給測試）：`TTS_POLYPHONE_TEST_127_SNAP=1`（1.2.7 的條目起點）、`TTS_POLYPHONE_TEST_127_NONHAN=1`（不插入沒有漢字的條目）；
  `TTS_POLYPHONE_TEST_126_CUT=1`、`TTS_POLYPHONE_TEST_OLD_CUT=1` 也一起重現這兩項。
- 相容：參數不變；讀音校正 1.2.9 的預覽會列出沒有漢字的條目（1.2.8 以前照常可用，只在收合的完整預覽文字裡）。

## 1.2.7 更版說明

- **修正：C（edge-tts、每條字幕起點不動）前一條最後一個字仍被截掉**（1.2.4 修過的情況還有一種沒修到）。前一條句末沒有標點、中間夾一條沒有漢字的條目時，
  新稿把兩條接成同一句、新聲音連著唸；1.2.4～1.2.6 只能切在連唸的能量谷，前一條最後一個字被縮短（和下一個字連在一起），
  又在聲音還在響的地方切斷，接著原片的停頓，聽起來就是被截掉。能量谷不明顯時（例：下一條以 ㄇ 開頭），切點還會早 40～50 ms。改成：
  - 同一句、兩條之間沒有標點，但**原片在那裡停了 ≥ 0.20 秒** → 送出的文字在那個條目界加「，」（`.tts.txt` 與 `fix-segments.tsv` 照實際送出的寫；
    **字幕檔不變**）。新聲音在那裡停一下，切在停頓，前一條最後一個字唸得完整。原片本來就連著唸的界不加（例：一個詞被切成兩條）。
    有加逗號的段送出的文字變了，第一次用 1.2.7 跑會重新合成那幾段（其他段用快取）；自驗、成品抽驗照實際送出的文字。
  - 原片連著唸的界：能量谷要比兩邊低 ≥ 8 dB、而且不在搜尋窗的邊上才切；不明顯就和下一條**併成一片**（起點差 ≤ 0.30 秒才併）；
    併不起來（起點差超過 0.30 秒或放不下）才照舊切在谷底，由尾字檢查列出。
- **尾字檢查對所有切法都有效**：1.2.4～1.2.6 只看「切點到前一字字級迄點＋0.07 秒之間」，能量谷的切點一定在這段之後，所以對 valley 永遠回 `ok`。
  1.2.7 另外檢查：**切點前 30 ms 聲音還在響、切點不是可靠的能量谷（停頓裡還有聲音、谷不明顯）、輸出裡這一片後面接著 ≥ 0.10 秒空白** → `cut N`。
  WARN、報告與試聽清單寫原因（例：「新聲音和下一條連著唸、找不到停頓，能量谷也不明顯；併成一片會讓條目 N 的起點差 −0.97 秒，超過 0.30 秒」）
  與建議做法（量測語速、或在字幕／稿件裡加標點）。exit 1、成品照樣產出（同 1.2.4）。
- **修正：C 用 Azure 時，長段的估計字界偏掉，預覽與執行出現「字少卻要多十幾秒」、併片的片長短得離譜**（1.2.5 修過的情況，長段還會發生）。兩個原因：
  - 估計字界：1.2.5 的對齊比的是每個錨點自己的位置，相鄰兩個錨點可以對到靠得很近的兩個停頓，中間十幾個字被擠進零點幾秒、下一條被拉長好幾秒。
    1.2.7 改成看**相鄰兩個錨點之間**每字的語音框數（和整段平均差幾個標準差；超出 0.45～2.2 倍不能對），break 或標點對到太短的停頓另外加代價；
    錨點之間的字依語音框平均分（沒對上的停頓不算進字的長度）。快取的字級時間版本改成 3：舊快取在本機用快取的 `.wav` 重估，**不重送 Azure**。
  - 預覽（`--dry-run`）用替換稿對 Azure 的字級時間：確認讀音換了字的地方對不上，後面整串錯位（執行用原文稿，沒有這個問題）。1.2.7 預覽也用原文稿。
  - 再加一道防護：一條（或併成的一片）估計的長度 < 字數×整段平均每字秒數×0.35，或 > ×2.5＋0.6 秒 → 標「字界估計可疑」，不在它前後切、
    和前後條併成一片（併到長度合理為止，最多整段一片）；不會因此直接 NO-FIT（實際長度用切出來的段音量）。預覽與執行同一套。
- **預覽**：寫出「句中條目界加逗號」（JSON `edge_commas`、`edge_comma_segments`）、「連著唸、能量谷不明顯又併不起來」的界（`weak_cuts`）；
  edge-tts 有快取的段，用快取的段音（本機解碼、不連網）走和執行同一套切法，併片和執行相同。
- **另外查到、沒有改**：沒有漢字的條目（例：只有「OK」「2026」）匯入時不收，原片那段時間有人聲時，C 的新影片那段時間沒有聲音（整條音軌換掉）。1.2.8 已修。
- 測試用的開關 `TTS_POLYPHONE_TEST_126_CUT=1`（重現 1.2.6 的切法：不加逗號、弱谷不併）只給測試用，文件不寫給使用者。
- 相容：參數與輸出欄位不變（預覽 JSON 多了上面三個欄位）；讀音校正 1.2.8 不必換。

## 1.2.6 更版說明

- **新增 `moe download`**（只用標準函式庫；建索引時用 uv 的臨時套件 openpyxl）：教育部《重編國語辭典修訂本》與《國語辭典簡編本》一行指令下載並建索引。
  只用教育部「國語辭典公眾授權網」（`https://language.moe.gov.tw/001/Upload/Files/site_content/M0001/respub/index.html`）。下載連結不固定
  （教育部換版時檔名的版本編號會變、舊檔會刪掉），所以先讀官方下載頁找目前的檔名，再用 HEAD 取大小。
  - 不加 `--yes` 只預覽：來源網址、授權（CC BY-ND 3.0 TW）與原文連結、使用說明要求的出處標示（含版本編號）、檔名、大小、放哪裡、
    「原始檔與索引不得放進任何 repo、網站或發行檔」、審訂表的連結（只供參考、不代為下載）。
  - `--yes`：HTTP Range 續傳 → 核對（大小、zip CRC、路徑安全、有對應版本編號的 xlsx 而且是 Excel、使用說明是 PDF）→ 解出 Excel、
    連同兩份使用說明 PDF（使用說明要求「無論再散布與否，都必須完整保留」）放到共用區 `moe/raw/`、寫來源紀錄 `moe-source.json` → 自動 `moe-build`。
  - 已是目前的版本 → 不下載（exit 0）；已下載但還沒建索引 → 只建索引；教育部換版 → 下載新版，核對通過、放好之後才刪舊版，再重建索引（舊索引在新的建好之前不動）。
  - `--from <資料夾>`：自己用瀏覽器下載的 zip（或解開的 xlsx）、使用說明、審訂表 → 不連網，核對後同樣放好、建索引。`--no-build`：只放好不建索引。`--dest`：換位置。
  - exit 同 `model download`：0、2（用法、磁碟空間、找不到 uv 不能建索引）、4（網路；已下載的保留，再執行會續傳）、6（核對不過、下載頁格式變了；暫存檔刪掉）、130。
- **新增 `moe status`**：教育部索引在哪裡、detect 會用哪一份、版本、建立時間、有沒有審訂表、來源（下載或手動）、使用說明在不在（不連網；有 exit 0、沒有 exit 1）。
- **找索引的順序**：`--moe` → 專案 `<workdir>/moe/index.json`（1.2.5 以前的做法，照舊有效、優先）→ 共用區 `moe/index.json`。`detect`、`crosscheck` 不給 `--moe` 時照這個順序；
  `moe-build` 不給 `--raw` 時，專案沒有 `moe/raw/` 就用共用區的 `moe/raw/`、寫共用區的 `index.json`。
- **`moe-build` 不必有審訂表**：工具不代為下載審訂表，所以 `raw/` 沒有 `polyphone10112*.pdf` 時照樣建索引（`moe_review` 欄為 `-`，其他不變）；
  有審訂表才需要 pymupdf。少了 openpyxl 時寫出要用的 uv 指令（1.2.5 以前會丟出 Python 錯誤）。索引的 `meta` 另記建索引的版本、下載來源與使用說明檔名。
- 相容：其他指令、參數與輸出不變；已建好的專案 `moe/index.json` 照舊使用。讀音校正 1.2.8 的「下載教育部辭典…」要 1.2.6。

## 1.2.5 更版說明

- **修正：C 用 Azure、每條字幕起點不動時，一句跨好幾條字幕會誤判放不下（NO-FIT）**（1.2.2 起）。Azure REST 不回字級時間，字的時間是依能量與標點估的；
  一句話跨好幾條、條目界在句子中間時，1.2.2～1.2.4 在估計的字界附近找短靜音切開，估計偏掉幾百毫秒、靜音又常是塞音的閉塞，切點錯好幾個字，
  一片多帶了下一條的聲音，卻照原來那一條的可用時間判斷 → 預覽說放得下、執行卻 NO-FIT（例：可用 2.90 秒、需要 6.82 秒）。改成：
  - 句中的條目界（前後沒有標點）在送出的 SSML 加 `<break time="150ms"/>`，**送出的文字逐字不變**（只在 C 的 `--align cue`；`.ssml` 與預覽的 SSML 也照實際送出的寫）。
  - 估計字界：停頓和標點／break 依先後順序對齊（1.2.4 是每個停頓各找最近的標點，可差到全長 35%），再用對上的停頓分段重估一次。
  - 只在估計字界**對到停頓**的地方切，切在停頓中點；對不到就和下一條併成一片，**可用時間算到併入的最後一條**（這一點 1.2.4 已經是這樣）。
  - **預覽和執行用同一套切法與可用時間**：預覽看得出哪幾條會併成一片（「（片 39+40）」、`piece`、`merged`）、會不會放不下。
  - 併成一片時，`INFO 併成一片`、報告〈併成一片〉、verify-meta 的 `merged` 列出每條的原片起點、新起點與差多少（第二條以後跟著第一條唸，起點和原片不同）。
  - 快取裡 1.2.4 以前估的字級時間，在本機用快取的 `.wav` 重估（不重送）。
- **併片退路**（Azure 與 edge-tts 都適用）：一條切得開、但在自己的可用時間裡放不下，而和同一句的下一條（或下幾條）併成一片放得下時，就併成一片放
  （片和片之間的停頓與 break 拿掉、只留 40 ms），**條件是第二條以後的新語音起點和原片起點差都 ≤ 0.30 秒**；超過就照 NO-FIT，訊息寫出「併成一片放得下，
  但條目 N 的起點會差多少」。只有放不下時才用；切得開又放得下的照舊各自放。輸出寫「用退路 N 處」（摘要行、`INFO`）、`fix-timing.tsv` 新欄 `fallback`（`併片`）與
  `start_dev`（起點差）、`cut`＝`fallback`、報告〈併成一片〉標「退路：併片」、試聽清單列出；預覽同一套判斷（`fix-preview.json` 的 `fallback`、每條的 `fallback`／`start_dev`，
  放不下的條目有 `fallback_rejected`）。尾字檢查照舊。其他退路（縮短停頓重合成、放寬變速）不做。
- 自製素材＋音長可控的假 Azure（每個字 0.12～0.34 秒、部分字前有塞音閉塞、句中有不在標點上的停頓）：1.2.3、1.2.4 誤判 NO-FIT，1.2.5 全部放得下，
  每個切點離真正字界的中點 ≤ 6 ms、每條起點誤差 ≤ 22 ms；真的放不下（新聲音慢 1.6 倍）照舊 NO-FIT。併片退路：條目自己放不下時併片、第二條晚 0.20 秒 → 輸出；
  要晚 0.47 秒 → NO-FIT。1.2.4 能輸出、但其實是「併片硬放」的情況（例：第二條晚約 0.5 秒），1.2.5 改成 NO-FIT 並寫出原因。沒有連真的 Azure 實測。
- 相容：指令、參數不變；`fix-timing.tsv` 多兩欄（`fallback`、`start_dev`，在最後）、`fix-preview.json` 多欄位。**有句中條目界的段，第一次用 1.2.5 跑會重新送 Azure（計費）**；edge-tts、`--align segment`、A 修正稿不受影響。

## 1.2.4 更版說明

- **修正：C「每條字幕起點不動」偶爾把一條字幕最後一個字的配音切掉**（1.2.2 起）。新稿裡兩條字幕之間沒有句末標點時（字幕本來就不打標點、
  或中間夾的條目沒有漢字而不進稿），新聲音會把兩條連著唸；1.2.2～1.2.3 在這種地方取「字級時間附近能量最低的一框」切開，
  最低點常落在前一條最後一個字自己的聲母（「的」的 ㄉ、「子」的 ㄗ），把那個字或它的韻母切到下一條的開頭。自製素材（HsiaoChen −4%、+8%）74 個界、多數連著唸，有 17 處截掉 90～190 ms。
  改成：有停頓（至少 50 ms）切在停頓中間；連著唸就只在前一條最後一個字的字級迄點 0.07 秒之後找能量谷（切點不會早於這裡）；字級時間是估計的
  （Azure）又找不到停頓 → 不切，和下一條**併成一片**放（只對齊第一條的起點），並在輸出列出。同一批素材截字 > 30 ms 只剩 1 處（60 ms，鼻音接鼻音）。
- 每片變速前先在尾端補 100 ms 靜音（ffmpeg `atempo` 放慢時輸出會少 4～18 ms，吃掉尾巴的弱音）。
- **尾字檢查**（輸出前）：切點比前一條最後一個字的聲音結束早 30 ms 以上（段音同位置有聲），或變速後片尾比預期短 30 ms 以上 → 疑似截斷。
  `fix-timing.tsv` 多 `piece`（放在哪一片）、`cut`（和下一條的切法：`pause`／`valley`／`merge`／`seg-end`）、`cut_at`（切點在段音裡的秒數）、`tail_check`（`ok`／`cut <ms>`／`short <ms>`）；
  報告的排法表多「和下一條的切法」「尾字檢查」；摘要行寫「尾字檢查：疑似截斷 N 條」。N > 0 → `WARN` 列出條目、原片時間與文字前 20 字，成品照樣產出、exit 1。
  自製素材上，用 1.2.3 的切法時這個檢查抓到全部 20 處截字、誤判 0（另 61 個沒截到的界）；用 1.2.4 的切法 0 條。
- 排法標籤照實際的變速：目標是放慢、但放慢到原長會超過可用時間時，1.2.3 寫「加快（放進可用時間）」，現在寫「放慢（放進可用時間）」。
- 預覽（`--dry-run`）多一欄「和下一條」（連著唸／停頓；只看快取裡的段）與 `fix-preview.json` 的 `joined`、每條的 `joined_next`。
- 相容：指令、參數與其他輸出格式不變；`--align segment`、A 修正稿、`media import／voice／verify／rate` 沒有改。新稿有停頓的地方切法與 1.2.3 相同。

## 1.2.3 更版說明

- **`media fix`／`media rate` 新參數 `--confirmed <tsv>`**：讀音校正工具確認過的讀音（每處一列：位置、字、讀音、替換字；格式見
  [references/existing-media.md](references/existing-media.md)〈確認的讀音〉）。在修正計畫裡**最優先**：蓋過詞表、`media verify` 的唸錯處與讀音標註檔，一處只標一次。
  Azure（A 的 SSML、C 送出的段）在那一處包 `<phoneme alphabet="sapi" ph="確認的注音">`；edge-tts 用確認時選的替換字，沒選（原字）就不換——詞表原本替換了這一字也改回原字。
  多字詞條只改那一個字的讀音與替換字，其他字照詞表。確認的讀音和計畫原本給的相同（例：詞表預設讀音）→ 照舊，修正計畫與快取都不變。
- 修正計畫的來源多 `confirmed`（新加的列）與 `<原來源>+confirmed`（改過那一字的多字詞條），檔頭記確認讀音檔的 SHA-256；`fix-preview.json` 多 `confirmed`（套用幾處、照舊幾處）。
- 快取鍵照舊（聲音＋語速＋送出的文字或 SSML）：只有確認改到的段重產。`media rate` 的樣本與 C 執行前的自動量測也照確認的結果。
- C 的自驗：確認過的地方，預期讀音＝確認的讀音（1.2.2 以前用詞表與政策表，確認了別的讀音時會把唸對的成品判成唸錯）。
- 相容：沒有 `--confirmed` 時與 1.2.2 完全相同。

## 1.2.2 更版說明

- **C 整支重配音改成「每條字幕起點不動」**（預設，`--align cue`）：每條字幕的新語音從原片這條字幕的語音起點開始；字幕檔沿用原檔（條目、文字、時間都不變）；
  影片一律不延長（影片串流 `-c:v copy`、長度不變）。合成單位仍是段、快取鍵照舊（改詞表後只重產有變的段）；合成後依字級時間戳把段音切成每條字幕一片
  （Azure 用 1.2.0 的能量與標點估計）。一條字幕好幾句、一句跨好幾條、一條字幕跨兩段都可以。舊的段對齊保留為 `--align segment`（1.2.1 的行為）。
- **自動量測語速**：`media rate`（新子指令）從原文挑幾組相連的句子（總字數 200 以內；已在快取的段先用），在 `+0%` 下合成、量出新聲音的長度，
  和原片同一段的長度比 → 整支的引擎語速（edge-tts `--rate`、Azure SSML `<prosody rate>`；整數百分比、−30%～+30%）。結果存在 `<匯入目錄>/<檔名>.rate.json`，
  引擎、聲音改了或重新匯入就失效。`media voice` 比對到原片語速時一起列出差幾個百分點。自製素材實測（HsiaoChen 已知 −4%／+8%／−12%）：量到 −4%／+8%／−12%。
- **每條微調**：引擎語速套上後，每條用 `atempo` 在 1/1.15～1.15 倍內微調（目標是原片這條的語音長度；超過可用時間——到下一條起點前留 150 ms——才再加速；
  短很多時最多慢到 1/1.15，其餘補靜音）。加速到 1.15 倍仍放不下 → `NO-FIT` 列出條目、文字前 20 字、要多幾秒，不產出、exit 1（`<檔名>.fix-nofit.json`）。
- **預覽**：每條字幕一列（條目、字數、原長、可用時間、新長〔快取／估計（已量測）／估計（未量測）〕、變速、放得下嗎）；沒有量測結果時寫「未量測（假設和原片一樣快）」
  與量測要送的字數。`--dry-run` 照舊不連網。`fix-preview.json` 多 `align`、`rate_info`、`cues`、`nofit`；`media rate --dry-run` 寫 `<檔名>.rate-plan.json`。
- C 的輸出多一個 `<檔名>.fix-timing.tsv`（每條：原起點、原長、可用、新長、變速、排法、起點依據）。自驗照舊用變速前的段音；HsiaoChen `+0%` 以外 clear 降為試聽。
- 相容：1.2.1 的指令照舊能用（`--align segment` 重現舊的時間排法；`--no-extend` 在 cue 對齊時不必加）；A 修正稿、`media import／voice／verify` 沒有改。

## 1.2.1 更版說明

- **edge-tts 配速層**（`EdgePace`）：`verify`、`media voice`、`media verify`、`media fix --mode c` 的合成，`adapters/edge-tts/tts-edge.sh`（新增
  `polyphone.py edge-pace` 子指令，狀態跨行程保留），以及讀音校正工具 1.2.1 的單句重合成，都走同一套規則：同時請求數上限（預設 2，1.2.0 是 6）、
  相鄰請求最短間隔（0.5 秒）、失敗自動放慢（加倍、最多 8 倍，連續成功後恢復）、每句最多 4 次；連續 6 句失敗時先送一句對照（預設聲音），
  對照也失敗才停下並寫原因與重跑方式（對照正常＝是這個聲音給不出這些句子，那些句子列試聽、其他照做）。
  命令列 `--jobs`、`--edge-gap`、`--edge-stop`，環境變數 `TTS_POLYPHONE_EDGE_JOBS`、`TTS_POLYPHONE_EDGE_GAP`、`TTS_POLYPHONE_EDGE_STOP`。
  合成時印目前速度與預估剩餘時間。
- **聲音不給非預設語速**：`zh-TW-YunJheNeural` 的語速／音高／音量不是預設值時服務端回 `NoAudioReceived`（實測）。合成時偵測到（同一句 `+0%` 有音訊）就停下這一批；
  `media voice` 這個候選改用 `+0%` 再判；`media verify` 遇到舊版比對結果是這種語速時，那些句子列試聽並提示重跑 `media voice`。
- **參考音合成失敗不當判讀結果**：`media verify` 合成不到參考音的句子一律列試聽，`media_note` 寫「參考音合成失敗」，完成訊息另列處數；
  報告的「合成失敗」改稱「參考音合成失敗」。整批停下時不寫 `verify.tsv`，重跑只補沒有的參考音。
- **Azure 也走配速層**：`media fix --mode c --engine azure` 的段與自驗參考音、讀音校正的單句重合成；預設依定價層（官方限制：F0 每 60 秒 20 次、S0 預設每秒 30 次），
  F0 一次 1 個、間隔 3.2 秒（預設當 F0），S0 同時 4 個、間隔 0.05 秒；`--azure-plan f0|s0`、`TTS_POLYPHONE_AZURE_PLAN`、`TTS_POLYPHONE_AZURE_JOBS／GAP／STOP`；
  有 `Retry-After` 就至少等那麼久（最多 60 秒）。預覽寫出定價層、配速與至少要多久；F0 預估字數到每月免費額度 80% 以上時提醒（只提醒、不擋）。
- 只有標點、空白、符號的文字不送 edge-tts（一律回 `NoAudioReceived`）；沒有音訊的結果不寫進快取（1.2.0 會把空的 mp3 當成功快取）。
- 相容：1.2.0 的指令、輸出格式與讀音校正工具用到的介面都保留；`--jobs` 仍可用（預設值改由配速層決定）。1.2.0 做的工作資料夾與快取照舊能用。

## 1.2.0 更版說明

- **Azure 金鑰儲存（全平台一套，`scripts/azure_tts.py`，標準函式庫）**：Windows DPAPI（與 `set-azure-key.ps1` 同一個檔、同一個格式，雙向互通）、
  macOS 改存**系統鑰匙圈**（1.1.x 的權限 600 明碼檔第一次讀到時提示搬，同意才搬、搬完刪舊檔；`set-azure-key.sh --migrate`、`azure migrate`）、
  Linux 維持權限 600 的檔（畫面與文件寫明沒有加密）。讀取順序不變：環境變數 → 共用區 → 互動輸入。預設聲音可另存。
- **新增 `azure` 子指令**：`status`（不解密）、`set`（先檢查連線，通過才存；`--keep-key` 只改區域或預設聲音；不通過舊的不動）、`remove`、`check`、`voices`、`migrate`。
- **Azure 的 C 整支重配音**：`media fix --mode c --engine azure`（見〈只有現成影片＋字幕時〉）；預覽寫要送的請求數、字數與預估費用（估計）。
- 共用區的位置檢查補上「不能在 git repo 裡」（Python 這邊；PowerShell 本來就有）。授權：skill 目錄附 `LICENSE`（MIT）。
- 相容：1.1.x 的指令、輸出格式與讀音校正工具用到的介面都保留；1.1.x 做的工作資料夾與存的金鑰照舊能用。讀音校正 1.2.0 的「設定 Azure」與 Azure 的 C 要 skill 1.2.0。

## 1.1.1 更版說明

- **新增 `model download`**（只用標準函式庫）：g2pW 模型一行指令下載。只用官方來源（g2pW 作者在 Hugging Face 發布的 `G2PWModel-v2-onnx.zip`，Apache-2.0）；
  不加 `--yes` 只預覽（來源、授權、大小、位置、磁碟空間）；下載前查磁碟空間、HTTP Range 續傳、大小與 SHA-256 都對才解壓、必要檔都在才放到目的地；
  預設放共用區 `models/G2PWModel/`。`model check` 看模型在哪裡。細節見 [references/detect-data.md](references/detect-data.md)。
- **`detect` 找模型的順序**：`--model` → `TTS_POLYPHONE_G2PW_MODEL` → `<workdir>/models/G2PWModel`（1.1.0 的預設，照舊有效）→ 預設位置（共用區）；
  下載到預設位置後不必另外設定。模型目錄缺必要檔時明確失敗（1.1.0 交給 g2pw，缺 `version` 時 g2pw 會自己下載整包）。
- 相容：1.1.0 的指令、輸出格式與讀音校正工具用到的介面都保留；1.1.0 做的工作資料夾照舊能用。讀音校正 1.1.1 的「下載 g2pW 模型」按鈕要 skill 1.1.1。

## 1.1.0 更版說明

- **新增**：字幕格式層（SRT、VTT、ASS、SSA、SBV、LRC；讀進後原樣寫回逐位元組相同，只改時間與標籤以外的字；UTF-8／BOM／UTF-16 自動，其他要 `--encoding`）；
  `media import`／`media voice`／`media verify`（現成影片或音檔＋字幕的匯入與原片讀音檢查，L1＋L3）；新增 `scripts/media.py`、`references/existing-media.md`。
- **行為變更**：`check <目錄>` 會開始檢查目錄裡的 `*.ass`、`*.ssa`、`*.sbv`、`*.lrc`（1.0.0 只查 `*.srt`、`*.vtt`）：原本 0 命中的目錄可能出現命中。
  `check` 與 `restore-subs` 比對的是**標籤以外的字**（1.0.0 連 `<i>` 這類標籤一起比），VTT 的 `<rt>` 內容不算字幕文字。
- `restore-subs` 寫回保持原編碼、BOM 與換行；沒有漢字的行（雙語字幕的外語行）不處理。
- `report` 認得 `verify.tsv` 的 `tier` = `listen`（L3，只供試聽）與 `media` 欄（影片片段）。
- **新增 `media fix`**：修正計畫 `<檔名>.fix.tsv`（格式在 `references/existing-media.md`，讀音校正工具讀它）；A 修正稿（替換稿／SSML＋條目對照）；
  C 整支重配音（edge-tts 依段合成＋快取、重產後自驗、時間排法與延長畫面、組回影片或音檔、新字幕寫回原格式、成品 L1 抽驗、背景聲提示與 `--narration-only`）；
  `--dry-run`；輸出只新增到 `fixed/`。B 不做；Azure 只有 A 的 SSML 與 C 的 `--dry-run`（1.2.0 起 C 也能用 Azure 合成）。
- L1 門檻用另一份素材、不同時段重新量過（`references/verify-method.md`〈L1〉新舊兩次並列）：複測一致，門檻不改。
- `media voice`：候選聲音有部分句子合成失敗時（edge-tts 服務端暫時拒絕），隔 8 秒補合成一次（全部失敗就不再等）；每句有單句或整段其中一種合成到就照算（更早的開發版是有一句失敗就略過整個候選）。
- 相容：1.0.0 的指令、輸出格式與讀音校正工具 1.0.0 用到的介面都保留；1.0.0 做的工作資料夾照舊能用。
