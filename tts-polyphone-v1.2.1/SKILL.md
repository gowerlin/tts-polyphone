---
name: tts-polyphone
description: >-
  中文（台灣華語）TTS 配音的破音字、多音字讀音處理：用讀音詞表與上下文規則找出會唸錯的地方，
  依 TTS 引擎的能力轉成同音字替換稿（並把字幕還原成原字）或 SSML phoneme（Azure sapi 注音），
  再用字幕檢查、同音字參考音比對與試聽清單確認唸對；可讓執行 skill 的 AI 逐處校對讀音、把校正紀錄累積成詞表。
  edge-tts 有完整範例；Azure 有 SSML 轉接、金鑰設定（Windows DPAPI／macOS 鑰匙圈／Linux 檔案）、服務檢查與現成影片的整支重配音；piper 與其他引擎有說明與限制。
  只有現成影片（或音檔）＋字幕（SRT／VTT／ASS／SSA／SBV／LRC）時，可匯入成原文稿、比對影片的 edge-tts 原聲音，
  比對得到就自動檢查原片讀音，比對不到只出試聽清單附影片片段；再依修正計畫出修正稿（A），或用 edge-tts 整支重配音、
  自驗、對齊畫面並產生新影片與新字幕（C）。
  使用者替影片、課程、旁白、podcast 做中文 TTS 配音，提到破音字、多音字、讀音不對、TTS 唸錯、
  配音唸錯字、字幕出現奇怪的同音字、同音字替換、字幕還原、edge-tts 讀音、Azure SSML、phoneme、注音標讀音、
  讀音校對、教育部讀音、下載 g2pW 模型、檢查現成影片的讀音、影片字幕檢查時使用。觸發語例如：破音字、多音字、TTS 唸錯、配音讀音不對、「行號」唸成 ㄒㄧㄥˊ、
  字幕還原、Azure SSML 注音、Chinese TTS mispronunciation, polyphone, heteronym, edge-tts pronunciation,
  SSML phoneme zh-TW。不適用：英文或其他語言的發音、語音辨識（ASR）、聲音克隆、沒有文字輸入的語音產生工具
  （例如 NotebookLM 語音摘要只能在提示裡寫念法）。
---
<!-- tts-polyphone-version: 1.2.1 -->
<!-- written against: tts-polyphone 1.2.1：edge-tts 7.3.1（verify、media）／7.4.3（CLI）、g2pW 0.1.2、Azure AI Speech REST（cognitiveservices/v1）、ffmpeg／ffprobe（media、verify） -->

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
$P media fix 影片.mp4 --mode c --dry-run                    # 整支重配音的預覽（字數、各段長度差、借空檔／加速／延長畫面）；不合成、不連網
$P media fix 影片.mp4 --mode c --engine azure --dry-run     # Azure 版預覽：要送的段數、字數、預估費用、SSML（不連網、不讀金鑰）
$P azure status  /  azure check  /  azure set  /  azure remove   # Azure 金鑰：狀態、連線檢查、設定（先檢查、通過才存）、刪除；不顯示金鑰
$P pls --out lexicon.pls                                     # 由詞表產生 Azure 自訂詞典（PLS）
$P lexicon --show-layers --word 行號                         # 四層詞表各層檔案與筆數；某個詞採用哪一層
$P review prepare 稿.txt  /  review check 稿.txt 稿.readings.tsv   # AI 讀音校對
$P learn add --src 量好 --dst 良好 --reading "ㄌㄧㄤˊ ㄏㄠˇ" --engine edge-tts:zh-TW-HsiaoChenNeural --method listen
$P learn export                                              # 累積詞表 → 可併入下一版起始詞表的格式
$P model download                                            # g2pW 模型（detect 要用）：預覽來源、授權、大小、位置；加 --yes 才下載
$P model check                                               # 模型在哪裡、完不完整
```

全域選項（放在子指令前）：`--lexicon`（專案詞表）、`--policy`、`--layers`、`--standard`、`--workdir`。
`apply` 的 `--engine 引擎:聲音` 只用「適用」欄含它的詞條。exit：0 正常；1 原文已含替換字／字幕還原後仍含替換字／`check` 有命中／`review check` 不合格；
2 用法或資料錯（含找不到 ffmpeg、字幕不是 UTF-8 又沒給 `--encoding`、找不到 g2pW 模型）；3 `moe-strict` 沒有教育部資料。`model download` 另有 4（網路）、6（核對不過），見 [detect-data.md](references/detect-data.md)。進階子指令（`detect`、`verify`、`report`、`crosscheck`、`moe-build`、
`media voice`、`media verify`、`media fix --mode c`）要臨時套件，指令見 [references/workflow.md](references/workflow.md)。`media fix` 的 exit 另見 [existing-media.md](references/existing-media.md)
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
`moe-strict` 要教育部索引（[references/detect-data.md](references/detect-data.md)）；沒有時明確失敗（exit 3），不會悄悄退回 `common`。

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
   - **A 修正稿**：替換稿 `<檔名>.tts.txt`（edge-tts）或 SSML `<檔名>.ssml`（`--engine azure`，每段前 `<!-- cue … -->`、句子包 `<s>`）＋照原字幕條目的對照表，交回原流程重產。
   - **C 整支重配音**（edge-tts）：依段合成（段＝長停頓切的段；快取鍵＝聲音＋語速＋送出的文字，改詞表後只重產有變的段）→ 在送出的段音上自驗（`verify`）→
     排時間（整體比例 0.92～1.08 → 借空檔、單段加速 ≤ 1.08 → 延長畫面；`--no-extend` 不准延長）→ 組回影片（沒延長時影片串流不重新編碼）→
     新字幕（條目與文字照原字幕、只改時間、寫回原格式、`check`）→ 成品 L1 抽驗。聲音預設用 `media voice` 比對到的原聲音，比對不到用 HsiaoChen `+0%`；
     其他聲音沒有校準：clear 降為試聽、只有 exact 照判。只有音檔時輸出音檔。原片有背景聲會提示，`--narration-only` 只輸出新旁白音軌。
   - **C 用 Azure**（`--engine azure`，1.2.0）：同樣的流程，段落送 SSML（命中處 `<phoneme alphabet="sapi">` 注音）到 Azure REST（標準函式庫）；
     聲音用 `--voice`（zh-TW 神經語音，`azure voices` 列出）或共用區的預設聲音，否則 HsiaoChen。快取鍵＝聲音＋語速＋SSML：只重產有變的段，
     中途失敗（exit 3）或取消後重跑從已完成的段接著做；429／5xx／逾時退避重試、401／403 不重試。REST 不回字級時間：段內每個字的時間依音訊能量與標點估計。
     自驗的參考音用同一個 Azure 聲音、同一句、只把這個字的 phoneme 換成各讀音；門檻沒有對 Azure 校準：clear 一律降為試聽。`--azure-max-chars` 可設這次送出字數的上限。
   - `--dry-run`：只寫計畫與預覽，不合成、不連網（Azure 也不讀金鑰；另寫要送的請求數、字數與預估費用）。`--mode b` 不提供（exit 2）。
   - 輸出只新增到 `<影片所在資料夾>/fixed/`：同名檔已存在就改用 `<檔名>-2.*`，`--force` 才覆蓋；原影片、原字幕、原文稿一律不動。

指令、格式細節、L1／L3、修正計畫格式、時間排法、限制：[references/existing-media.md](references/existing-media.md)；L1 門檻與量測、C 的自驗規則：[references/verify-method.md](references/verify-method.md)〈L1〉〈C 的自驗〉。

`$UV`＝[references/workflow.md](references/workflow.md)〈偵測與驗證〉的臨時套件指令（g2pW、edge-tts、librosa…）。

```bash
$P media import 課程/第1章.mp4                                # → 課程/.tts-polyphone/media/第1章/
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py detect 課程/.tts-polyphone/media/第1章/第1章.txt --out 課程/.tts-polyphone/media/第1章/report/detect.tsv --moe none
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media voice 課程/第1章.mp4
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media verify 課程/第1章.mp4       # 只要試聽清單、不呼叫 TTS：$P media verify … --level L3
$P media fix 課程/第1章.mp4 --mode c --dry-run                # 預覽（不合成、不連網）
$P media fix 課程/第1章.mp4 --mode a                          # A：→ 課程/fixed/第1章.tts.txt、.fix-cues.tsv、.fix-sentences.tsv、.fix.tsv
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media fix 課程/第1章.mp4 --mode c   # C：→ 課程/fixed/第1章.mp4、.vtt（原格式）、.fix-report.md…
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
- 教育部辭典資料與 g2pW 模型**不得放進 skill 或任何 repo**（授權與大小）：g2pW 模型由使用者的電腦從官方來源下載（`model download`，先預覽、
  使用者同意才加 `--yes`）；教育部資料教使用者自己下載（[references/detect-data.md](references/detect-data.md)）。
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
| [references/detect-data.md](references/detect-data.md) | g2pW 模型（一行指令下載、找模型的順序、手動下載）、教育部資料下載與授權、分層規則 |
| [references/engines/](references/engines/) | edge-tts、Azure、piper、其他引擎 |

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
