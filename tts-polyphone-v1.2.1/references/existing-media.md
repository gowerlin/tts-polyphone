# 只有現成影片（或音檔）＋字幕時

稿件早就做成影片、手上只剩影片（mp4 等）或音檔（mp3／wav／m4a）和字幕，想知道**影片裡哪裡唸錯**、之後怎麼改
（A 修正稿交回原流程，或 C 整支重配音出新影片＋新字幕：下方〈修正：media fix〉）。
`P="python -X utf8 -I -B $SKILL/scripts/polyphone.py"`；`UV` 是〈偵測與驗證〉的臨時套件指令（[workflow.md](workflow.md)）。

## 流程

```bash
# 1. 匯入（只要 ffmpeg；不呼叫 TTS；原檔不動）。資料夾：每個媒體檔配同名字幕；單一檔案可用 --subs 指定
$P media import 課程/第1章.mp4                       # 找 課程/第1章.{srt,vtt,ass,ssa,sbv,lrc}
$P media import 課程/                                # 整個資料夾
#    → 課程/.tts-polyphone/media/第1章/：第1章.txt（原文稿）、.cues.tsv、.sentences.tsv、.audio.wav（16 kHz）、media.json；media/manifest.json
# 2. 偵測（同 detect；稿件就是匯入產生的原文稿）
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py detect 課程/.tts-polyphone/media/第1章/第1章.txt \
    --out 課程/.tts-polyphone/media/第1章/report/detect.tsv --moe none      # 模型不在預設位置時加 --model <G2PWModel 目錄>
# 3. 比對原聲音（edge-tts，免費、要連網）
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media voice 課程/第1章.mp4
# 4. 原片讀音檢查：比對到就 L1，比對不到就 L3（試聽清單＋影片片段）；最後寫報告（同 report）
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media verify 課程/第1章.mp4
#    只要試聽清單、不呼叫 TTS：$P media verify 課程/第1章.mp4 --level L3（不必跑第 3 步，也不要臨時套件）
# 5. 修正（下方〈修正：media fix〉）：先看預覽，再出 A 或 C；輸出只新增到 課程/fixed/
$P media fix 課程/第1章.mp4 --mode c --dry-run                 # 修正計畫＋預覽（字數、各段長度差、借空檔／加速／延長畫面）；不合成、不連網
$P media fix 課程/第1章.mp4 --mode a                           # A：替換稿＋條目對照（--engine azure：SSML）；只要標準函式庫
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py media fix 課程/第1章.mp4 --mode c   # C：整支重配音＋自驗＋新影片＋新字幕
```

報告在 `.tts-polyphone/media/<檔名>/report/`，格式同 `verify`／`report`（`verify.tsv` 多了 `level`、`media`、`media_time`、`media_pos`、`same_dist`、`media_note`、
`tts_unit`、`unit_pos` 欄；`verify-meta.json` 多了 `media`），讀音校正工具與 `report` 照舊讀得了。`summary.md` 開頭有〈原片檢查〉寫明用了哪一級。

ffmpeg 找法：環境變數 `TTS_POLYPHONE_FFMPEG`（放 ffmpeg／ffprobe 的目錄）→ `PATH`；找不到就 exit 2 並印安裝方式
（Windows `winget install Gyan.FFmpeg`、macOS `brew install ffmpeg`、Debian／Ubuntu `sudo apt install ffmpeg`）。ffmpeg 不打包進 skill。

## 匯入做了什麼

- **字幕**：SRT、VTT、ASS、SSA、SBV、LRC（格式細節見下方）。編碼：UTF-8、UTF-8 BOM、UTF-16（看 BOM）自動；Big5／cp950 等沒有 BOM 的舊檔要 `--encoding big5`，
  沒給就明確失敗（exit 2），不猜。**只取含漢字的行**（雙語字幕的外語行原樣保留、不檢查，印 WARN 行數）；**同時間同文字只算一次**（描邊、陰影疊層）；
  ASS／SSA 可用 `--style ZH,Default` 只取某些樣式（例如排除畫面標題、歌詞樣式）。
- **原文稿**：條目文字依序相接（中文不加分隔；前後都是英數字時補空白），句子照 `detect` 的規則（`。！？；`）切；一句跨多條、一條多句都可以。
  字幕沒有句號類標點時整段會變成一句：可以跑，但比對與試聽的單位會很長。
- **音軌**：預設音軌（`--audio-stream N` 選第幾條，從 0 起），抽成 16 kHz 單聲道 wav（分析用）。
- **句子時間**：字幕時間只拿來定位。每句以字幕時間為準，在前後 ±1.0 秒內找最近的靜音邊界（靜音門檻依這支音訊的雜訊底與語音位準自動決定、50 ms 平滑；
  較長的靜音優先一點），找到 → `snapped`；找不到就字幕時間前後各補 300 ms → `subtitle`（句子邊界落在條目中間、依字數估的 → `estimated`）。
  自製素材實測：字幕整體偏 ±300 ms 時校正後與「聽得到的起點」誤差 ≤ 55 ms。
- **背景聲**：0.3 秒以上靜音段的能量中位數（句間雜訊底）高於 −50 dBFS → `media.json` 標「有背景聲」（找不到靜音段也算有）。
- 寫 `media.json`（影片路徑、大小、SHA-256、時長、音軌、字幕格式與編碼、略過的行數、背景聲、聲音比對結果）與 `media/manifest.json`。

## 三種做法（不知道當初用哪個聲音時）

| 做法 | 怎麼做 | 好處 | 限制 | 什麼時候用 |
|---|---|---|---|---|
| ① 比對原聲音再檢查原片（**L1**） | `media voice` 在 edge-tts zh-TW 聲音裡比對；通過就在同聲音的合成音上跑 `verify` | 原片可以自動檢查、不必重產 | 只對 edge-tts 這種可重現的 TTS 有效；真人、其他引擎、有背景音樂或後製重的影片比對不到 | 影片推測是 edge-tts 產的 |
| ② 換指定引擎／聲音整支重產（C） | 依字幕原文、套詞表用指定的引擎與聲音重產，再用同一個聲音自驗 | 任何來源都能用 | 聲音會和原片不同；字幕時間要重排 | ① 比對不到、或想換聲音：`media fix --mode c`（下方〈修正：media fix〉） |
| ③ 只出試聽清單（**L3**） | `detect`（＋選用 `review`）＋每處影片片段 | 不需要 TTS、不改影片 | 全靠人耳 | 只想先知道問題在哪 |

**推薦**：匯入 → `detect` → `media voice`（免費）→ 通過：`media verify` 出原片檢查結果；不通過：`media verify` 會自動走 L3，
之後選 ② 或 ③。**不要自己指定一個聲音硬套三級門檻**：不同聲音時音色差異會蓋過讀音差異，數字沒有意義，硬套會產生看起來確定、其實沒有根據的判定。
`media voice --voice X --rate R` 可以跳過比對，但 `media verify` 仍逐句檢查「同一段音」，對不上的句子一律 L3（實測指定錯的聲音時全部 L3）。

## L1 與 L3

- **L1**：聲音比對通過，而且影片這一句和同聲音合成的原文或替換稿（套了起始詞表等四層詞表的 `confirmed-wrong`，`--status` 可改）是「同一段音」
  → 在乾淨的合成音上跑 `verify`（有字級時間、門檻已校準），再逐處把關（影片在這一處要最接近同一個讀音）→ exact／clear／unsure 照舊。
  合成單位取「單句」與「所在段落（長停頓切段）整段合成」較像影片的那個：影片常是一段一段（一張投影片一段講稿）合成的。門檻與量測：[verify-method.md](verify-method.md)〈L1〉。
- **L3**：比對不到原聲音、使用者指定 `--level L3`、或某一句不是同一段音／字幕與語音不符／分不出原文或替換稿／逐處把關沒過 → 只列試聽：
  每處附**影片片段**（原檔的聲音，前後補 0.4 秒，`report/clips/`、報告的 `listen/`），`tier` 是 `listen`，**不給** exact／clear／unsure。
- **參考音合成失敗**（1.2.1）：L1 要的參考音 edge-tts 合成不到（服務端沒有回音訊）的句子，一律照 L3 列試聽，`media_note` 寫「參考音合成失敗」，
  完成訊息另列處數，讀音校正標「參考音合成失敗」——不會當成判讀結果。edge-tts 連續失敗而且對照句也失敗（服務暫時擋下）時 `media verify` 停下、
  不寫 `verify.tsv`，寫明「稍後重跑會接著做」：已合成的參考音在快取裡，重跑只送沒有的。只是某個聲音給不出某些句子（對照句正常）時不停下，那些句子列試聽。
  合成有配速（同時 2、間隔 0.5 秒、失敗自動放慢），每 15 秒印一次進度與預估剩餘時間：[engines/edge-tts.md](engines/edge-tts.md)〈配速〉。
- 報告的唸錯清單、試聽清單、詞表建議（`suggestions.tsv`）、`learn` 都和一般 `verify` 一樣；改正要走 A（修正稿，交回原流程）或 C（整支重配音），見下一節。
  L1 判出的唸錯處（exact／clear）會自動併進修正計畫，詞表還沒涵蓋也一樣（之後要記進詞表仍要使用者確認後 `learn`）。

## 修正：media fix（A 修正稿、C 整支重配音）

```bash
$P media fix <影片 | 匯入目錄> --mode a|c [--engine edge-tts|azure] [--voice V] [--rate R] [--dry-run] [--no-extend] [--narration-only] [--force]
```

- `--mode a`：修正稿（只要標準函式庫）。`--mode c`：整支重配音（`c` 先做 `a`；要 edge-tts、librosa、ffmpeg，用 `$UV`）。
- `--mode b`（只換改過的句子）1.1.0 **不提供**：印說明、exit 2（理由見〈限制〉）。
- `--dry-run`：只寫修正計畫與預覽 `<匯入目錄>/<檔名>.fix-preview.md`（Azure 另寫 `.fix-preview.ssml`）：要送的字數（Azure 加 SSML 字元數）、
  各段預估長度差、哪些段要借空檔／加速／延長畫面、要用的引擎與聲音。**不合成、不連網**（已在快取的段用快取的實際長度，其他段依原片語速估）。
- 原影片、原字幕、匯入的原文稿一律不動。

### 修正計畫 `<檔名>.fix.tsv`（A、C 共用；讀音校正工具讀它）

每次 `media fix` 都重算，寫在 `<匯入目錄>/<檔名>.fix.tsv`（輸出時也複製一份到 `fixed/`）。UTF-8、LF、TAB 分隔；`#` 開頭的是檔頭：

| 檔頭 | 意思 |
|---|---|
| `# lexicon_sha256: <hex>` | 算計畫時用到的詞表與政策表（四層，依層的順序：每層 `<種類>:<層>\n`＋檔案內容）的 SHA-256 |
| `# text_sha256: <hex>` | 匯入的原文稿 `<檔名>.txt` 的 SHA-256（UTF-8） |
| `# created_at`、`# status`、`# layers`、`# sources`、`# verify`、`# readings` | 產生時間、套用的 status 與詞表層、各來源的處數、用到的 verify／標註檔與其雜湊前 16 碼 |

| 欄 | 內容 |
|---|---|
| `sent` | 句號（同 `detect`：以 `。！？；` 切，從 0 起） |
| `pos`、`sent_pos`、`len` | 在原文稿的字位置（從 0 起）、在句子裡的位置、原詞字數 |
| `src`、`reading`、`dst` | 原字（詞）、該唸的讀音（注音，音節以空白分隔）、同音替換字（等長；沒有＝`-`） |
| `fix` | `both`（替換字與注音都有）、`substitute`（只給 edge-tts 這類換字的引擎）、`phoneme`（只有注音：只能給 Azure，edge-tts 改不了、列試聽） |
| `source` | `lexicon:<層>`（四層詞表，status＝`--status`，同 `apply`）、`verify:<級>:<判定>`（`media verify` 判唸錯、詞表沒涵蓋的位置；替換字取 `verify` 的建議替換字或 `refs.tsv` 的同音字，不能出現在原文裡）、`readings:<信心>`（讀音標註檔 `<匯入目錄>/<檔名>.readings.tsv` 或 `--readings`，同 `apply --readings`：詞表命中以外、信心 `--readings-confidence` 以上） |
| `note` | 詞表的檔名與行號、verify 的判讀等說明 |

- 來源的優先：詞表 ＞ verify ＞ 標註檔；同一個字位置只出現一次。詞表命中處 `media verify` 也判唸錯時，只在 `note` 補記（影片已用替換字仍唸錯 → 提醒改詞表的替換字）。
- **詞表改了**：下一次 `media fix` 比對上一份計畫的 `lexicon_sha256`／`text_sha256`，不同就印 `NOTE 詞表在上一次計畫…之後改過…：修正計畫已重算，新增 N 處、拿掉 M 處`。
  讀音校正工具要判斷計畫是不是過期：用同一個算法算目前詞表的雜湊，和檔頭比。
- 詞表本來就有的檢查照舊：替換字已出現在原文 → `ERR`、exit 1（同 `apply`）；替換稿一定等長。

### A：修正稿（`fixed/`）

| 檔 | 內容 |
|---|---|
| `<檔名>.tts.txt`（edge-tts） | 同音字替換稿＝原文稿套計畫裡有替換字的位置（只有詞表時與 `apply` 的輸出逐字相同） |
| `<檔名>.ssml`（`--engine azure`） | zh-TW SSML：每段前 `<!-- cue 12-14 -->`（這段對應的字幕條目）、句子包 `<s>`、命中處 `<phoneme alphabet="sapi" ph="注音">`（同 `apply --mode ssml-sapi` 的注音轉換） |
| `<檔名>.fix-cues.tsv` | 照原字幕條目：`cue`、`start`、`end`、`text`（原文）、`send`（送引擎的文字；Azure 寫成「原詞〔注音〕」）、`changed`（0／1） |
| `<檔名>.fix-sentences.tsv` | 只列改過的句子：句號、字範圍、條目、時間、原文、送引擎的文字、改了哪些（`位置:原詞→替換`） |
| `<檔名>.fix.tsv` | 修正計畫（同上） |

原流程是「一張投影片一段講稿」或「一條字幕一段」都能照 `fix-cues.tsv`／`fix-sentences.tsv` 對回去；貼回原流程要使用者自己做。

### C：整支重配音（edge-tts）

1. **聲音**：`--voice` ＞ `media voice` 比對到的原聲音與語速 ＞ `zh-TW-HsiaoChenNeural` `+0%`。`--rate` 只改語速。
2. **依段合成**：段＝`chunk_groups()` 以長停頓切的段（同 L1；一張投影片一段講稿時就是一段），送出的是替換稿的那一段。
   快取在 `<媒體所在資料夾>/.tts-polyphone/cache/`（和 `media voice`／`media verify` 共用；`--cache` 可改；只放 edge-tts），**鍵＝聲音＋語速＋送出的文字**：
   改詞表後重跑，只有文字變了的段重新合成，其他段用快取（`fix-segments.tsv` 的 `synth` 欄是 `new`／`cache`）。
   edge-tts 同文字每次合成不是逐位元組相同，所以「沒改的段」一律用快取裡同一份音檔，不重合成。
3. **重產後自驗**：對 `detect` 列出的每一處，在**送出的段音**上跑 `verify`（參考句＝把該字換成各讀音同音字的整段，同一個聲音），結果寫 `<匯入目錄>/fix/report/`
   （`verify.tsv`、`summary.md`、試聽檔；`level`＝`C`）。唸錯或 unsure 列進報告與試聽清單；改詞表後再跑 `media fix --mode c`，只會重產有變的段。
   - **HsiaoChen `+0%`**（門檻校準過的組合）：exact／clear／unsure 照舊。
   - **其他聲音或語速（未校準）**：exact 照判、**clear 一律降為試聽**；報告標「未校準」。理由（實測，[verify-method.md](verify-method.md)〈C 的自驗〉）：
     exact 是 TTS 對兩段文字產生幾乎相同的聲音（最近 < 1.0，實測多半 0.00），代表讀音相同，與哪個聲音無關；clear 的距離門檻只對 HsiaoChen +0% 量過。
   - 需要 `detect` 的結果（預設 `<匯入目錄>/report/detect.tsv`，`--detect` 可改）；沒有就 exit 2 並印 detect 指令。
4. **時間排法**（新旁白和原片長度不同時；每段的語音起點放在原片該段的語音起點，用匯入時靜音校正過的時間）：
   1. **整體比例** R＝新旁白各段語音長度總和 ÷ 原片各段語音長度總和；0.92 ≤ R ≤ 1.08（而且和 1 差 1% 以上）時整支 `atempo` 到 R，超出就不做整體調整。
      不改引擎的語速參數（自驗驗的是 `atempo` 前的段音）。
   2. **對齊畫面**：新段比原段短 → 後面補靜音；長 → **借空檔**（借到下一段起點前，至少留 150 ms）；還不夠 → **單段加速**（`atempo`，每段的總速度不超過 1.08 倍）。
   3. **延長畫面**：加速到 1.08 倍仍放不下 → 在這段原本的語音結尾凍結前一格延長（以影格為單位），後面的畫面、聲音、字幕整體往後移。
      影片會重新編碼，**只適合靜態畫面**（投影片、圖卡）；動態影片看得出停格。`--no-extend`：不准延長，列出放不下的段（句、條目、要延長幾秒）、不產出、exit 1。
5. **組回**：沒有延長 → 影片串流 `-c:v copy`（逐框與原檔相同）、只換那條音軌（編碼器、取樣率、聲道、位元率照原檔），其他音軌、字幕軌、章節、中繼資料照搬；
   有延長 → 影片在凍結點重新編碼（編碼器、像素格式、位元率照原片），其他音軌插入同樣長的靜音、章節依延長量平移；**內嵌字幕軌沒辦法平移、不搬**（印 WARN，請用輸出的外掛字幕）。
   新旁白的音量對齊原片的語音位準（`media.json` 的 `levels.speech_db`），峰值限在 −1 dBFS。**只有音檔＋字幕**時輸出同格式的音檔（不是 mp4）。
6. **新字幕**：條目切法、條數、文字、樣式都照原字幕，**只重算時間**：每條的起訖＝該條第一個字與最後一個字在新旁白裡的時間（edge-tts 替換稿的字級時間戳，換算 `atempo` 與延長）；
   原字幕相接的條目新字幕也相接；沒用到的條目（雙語字幕的外語行、描邊疊層、畫面標題、LRC 的結束標記）照時間對應平移。
   用匯入時的字幕格式層寫回**原格式**（編碼、BOM、換行、標籤、樣式照原檔），最後一律 `check`（命中 → exit 1）。
7. **背景聲**：`media.json` 標「有背景聲」時印 WARN、報告註明「整條音軌換掉、原片的音樂與音效不見」，建議 `--narration-only`：
   只輸出新旁白音軌 `<檔名>.narration.wav`（原取樣率與聲道）＋新字幕＋修正稿，不組回影片，背景聲要自己混；這時放不下的段不能延長（同 `--no-extend`）。
8. **成品 L1 抽驗**：成品是已知聲音 → 每句（新字幕時間）和送出的段音比「同一段音」（< 7.0）、每處做 L1 的逐處把關，結果寫進報告。

C 的輸出（`fixed/`）：A 的四個檔＋`<檔名>.mp4`（或原副檔名；只有音檔時是音檔）、`<檔名>.<原字幕副檔名>`、
`<檔名>.fix-segments.tsv`（每段：句、條目、字數、原起訖與長度、新長度、速度、排法、可用空間、延長量、放置點、凍結點、`synth` new／cache、快取鍵、送出的文字）、
`<檔名>.fix-report.md`（聲音與決定方式、修正計畫、段落與排法、自驗、成品 L1 抽驗、新字幕、背景聲提示）。

exit：0 完成；1 原文已含詞表的替換字（同 `apply`）、自驗有唸錯（成品照樣寫出、報告列出）、新字幕 `check` 有命中、`--no-extend`／`--narration-only` 時有段放不下（沒有產出）；
2 用法或資料錯（含 `--mode b`、C 用 Azure 卻不是 `--dry-run`、沒有 detect、原檔改過要重新匯入、合成失敗）。

### `fixed/` 規則

- 預設寫到 **`<媒體所在資料夾>/fixed/`**（`--out` 可改）。**只新增、不覆蓋**：同名檔已存在 → 整組改用 `<檔名>-2.*`、`-3.*`…（印 INFO）；`--force` 才覆蓋。
- 先寫到 `fixed/.<檔名>.part/`，全部成功才搬進 `fixed/`：中途失敗不會留下半套檔。
- 輸出路徑會蓋到原影片、原字幕或匯入的原文稿時 exit 2。

### Azure

- A：`--mode a --engine azure` 寫 SSML（不連網、不讀金鑰）。
- C（1.2.0）：`--mode c --engine azure` 整支重配音——段落 SSML（命中處 `<phoneme alphabet="sapi">`）送 Azure REST，其他步驟（排時間、不准延長畫面、
  `--narration-only`、組回影片、新字幕、成品 L1 抽驗）同 edge-tts。差別：字的時間是依音訊能量估的（REST 不回字級時間）；自驗的參考音是同一個 Azure 聲音、
  同一句、這個字換成各讀音的 phoneme；門檻沒有對 Azure 校準（clear 降為試聽）；快取在 `cache/azure/`。`--dry-run` 另列要送的請求數、字數與預估費用（估計）。
  金鑰：環境變數 → `--azure-key-stdin` → 共用區（`polyphone.py azure set`、`set-azure-key`、讀音校正的「設定 Azure」）；非互動找不到 exit 5；Azure 回報錯誤 exit 3。
  細節：[engines/azure.md](engines/azure.md)〈現成影片的整支重配音〉。

## 字幕格式細節

| 格式 | 文字 | 時間 | 略過或特別處理 | 寫回 |
|---|---|---|---|---|
| SRT | 時間行之後到空行；多行中文直接接、英數之間補空白 | `HH:MM:SS,mmm --> …` | HTML 標籤 `<i> <b> <u> <font …>`、`{\an8}` 這類 ASS 標籤；序號可不連續 | 標籤留原位，只換字與時間 |
| VTT | 同上 | `[HH:]MM:SS.mmm --> …`（後面的 cue 設定原樣） | 檔頭 `WEBVTT…`、`NOTE`、`STYLE`、`REGION` 區塊；`<v>`、`<c.x>`、`<i>`、`<lang>`、卡拉 OK 時間標籤；**`<ruby>…<rt>注音</rt></ruby>` 的 `<rt>` 內容丟掉**；實體 `&amp; &lt; &gt; &nbsp; &lrm; &rlm;` 解碼後比對、寫回時重新編碼 | cue 識別碼、設定、區塊原樣 |
| ASS／SSA | `[Events]` 的 `Dialogue:`；欄位順序看 `Format:`，文字是最後一欄、可以含逗號 | `H:MM:SS.cc`（百分之一秒） | `Comment:` 不算；`{\…}` 覆寫標籤與 `{註解}` 去掉；`\N` 換行、`\n` 只有 `WrapStyle: 2` 才換行、`\h` 硬空白；SSA 第一欄是 `Marked=`；事件不照時間排也可以 | 只改 Start／End 與 `{}` 外的字；時間寫回四捨五入到 10 ms |
| SBV | 時間行之後到空行 | `H:MM:SS.mmm,H:MM:SS.mmm` | — | 原樣 |
| LRC | `[mm:ss.xx]文字` | 只有開始時間：迄＝下一個時間（最後一行到影片結尾） | `[ti:] [ar:] [al:] [by:] [length:]` 略過；**`[offset:±毫秒]` 套上**（實際＝標記−offset）；一行多個時間展開成多條；只有時間沒有文字＝上一行的結束；增強型的字級時間 `<mm:ss.xx>` 去掉 | 中繼標籤原樣；時間精度照原檔 |

`restore-subs`、`check` 也用同一套解析（1.1.0 起 5 種格式都支援；`check <目錄>` 會查 `*.srt *.vtt *.ass *.ssa *.sbv *.lrc`）。

## 限制

- **Azure 不支援 `media verify`**（原片的聲音比對只對 edge-tts；Azure REST 不回字級時間戳）。Azure 做的影片只能 L3；但可以用 Azure 整支重配音（C）。
- **L2 不做**（影片片段直接和參考音比、給弱判定）；**B（只換改過的句子、出新影片）不做**（`--mode b` exit 2）：能用 B 的影片（原聲音可重現）用 C 以原聲音整支重產
  幾乎可以取代，B 獨有的接縫、響度對齊、聲音比對誤判時的混聲風險最高，有背景音樂時也不能做。比對不到原聲音時改走 C。
- **Azure 的 C**：字的時間是估計值（停頓對標點）；長句沒有停頓時，句內的字平均分時間，新字幕條目的切換點可能差幾百毫秒。自驗門檻沒有對 Azure 校準。
- **C 的背景聲**：C 換掉整條音軌，原片的音樂與音效會不見 → 用 `--narration-only` 自己混。有背景聲的影片 L1 會比對不到（距離 8～10），檢查原片只能 L3。
- C 換了聲音觀眾聽得出來；延長畫面只適合靜態畫面；延長時影片重新編碼（凍結的格和前一格幾乎相同但不是逐位元組相同，實測 PSNR 71～87 dB）、內嵌字幕軌不搬。
- C 的自驗只驗得到 `detect` 列出的位置；HsiaoChen +0% 以外的聲音 clear 一律降為試聽，試聽清單會比較長。
- 只對可重現的 edge-tts 有效；真人、其他引擎、後製（音樂、殘響、變速）重的影片會比對不到 → L3。**有背景聲時距離會變大，目前多半走 L3**。
- edge-tts 同文字的輸出不是逐位元組相同，而且隔一段時間可能變（實測），所以「同一段音」是門檻判斷，不是比對相同；門檻只用一份自製素材校準過。
- verify 的三級門檻只對 HsiaoChen +0% 校準過：比對到其他聲音或語速時報告標「未校準」，L1 的判讀請多試聽。
- `media voice` 要呼叫 edge-tts（每個候選聲音 6～10 句，估語速時多合成一兩輪）；`media verify` 的 L1 每處要合成參考句（同 verify）。
- 中間檔放在媒體所在資料夾的 `.tts-polyphone/`（`--workdir` 指定時改到 `<workdir>/media/`），記得加進 `.gitignore`；原影片、原字幕一律不動。
- 修正輸出（A、C）只新增到 `fixed/`（見〈`fixed/` 規則〉）；中間檔（修正計畫、預覽、自驗報告、新旁白 wav）在匯入目錄。
