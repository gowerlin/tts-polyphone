# 端到端流程

`P="python -X utf8 -I -B $SKILL/scripts/polyphone.py"`（`$SKILL`＝skill 目錄）。

## 順序

1. **稿件**：每份送 TTS 的文字一個 UTF-8 `.txt`（例 `text/p01.txt`、`p02.txt`）。原文稿是字幕與備忘稿的來源，**不改**。
2. **（選用）偵測**：新稿件、或換聲音時，先 `detect` → `verify` → `report` 找出會唸錯的地方，補詞表（見下方〈偵測與驗證〉）。
3. **（選用）AI 讀音校對**：詞表沒涵蓋的領域、或選 Azure 時（[ai-review.md](ai-review.md)）。
4. **套詞表＋合成**：edge-tts 用 `adapters/edge-tts/tts-edge.sh text/ out/`（apply → 合成 → 還原字幕 → check → 截短偵測）；
   Azure 用 `adapters/azure/tts-azure.ps1 -Source text\ -OutDir out\`（先 `-DryRun`）。其他引擎：`apply` 產替換稿或 SSML，自己送。
5. **字幕檢查**：`$P check out/`——必須 0 命中。接進自己的 QA（見下方）。
6. **試聽**：`verify` 的 unsure 約三成，`report` 的試聽清單要人耳聽。
7. **記錄**：使用者確認後 `learn add`（[lexicon-format.md](lexicon-format.md)）。

**改了詞表之後**：對全部稿件重跑 `apply`（看替換處、有沒有 ERR）→ 重新合成有變的稿件 → `check`。

**手上只有做好的影片或音檔＋字幕**（沒有原稿、不知道當初用哪個聲音）：從 `media import` 開始（匯入 → `detect` → `media voice` → `media verify` → `media fix`），
見 [existing-media.md](existing-media.md)。`media import` 只要 ffmpeg；`media voice`、`media verify`（L1）、`media rate`（1.2.2）、`media fix --mode c` 要下方的臨時套件；
`media verify --level L3`、`media fix --mode a`、`media fix --dry-run`、`media rate --dry-run` 不用。

## 偵測與驗證（進階、選用）

要臨時套件，不必全域安裝（`uv` 範例；`--python 3.12`）：

```bash
UV="uv run --no-project --python 3.12 --with g2pw==0.1.2 --with transformers<5 --with onnxruntime --with torch --with edge-tts==7.3.1 --with librosa"
W=.tts-polyphone                                   # 工作目錄（加進 .gitignore）
# 0. g2pW 模型（第一次；約 562 MB，只用標準函式庫）：先看來源、授權、大小，再加 --yes 下載到預設位置
python -X utf8 -I -B $SKILL/scripts/polyphone.py model download
python -X utf8 -I -B $SKILL/scripts/polyphone.py model download --yes
# 1. detect：高風險字的預期讀音（教育部辭典 → g2pW → 政策表 → 詞表）；沒有教育部索引時 --moe none（有索引時拿掉 --moe none 就會用；模型在預設位置時不用 --model）
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py --workdir $W detect text/ --moe none
# 2. verify：同音字參考音比對（要 ffmpeg）；--full 行重 ＝這些字全量驗、其他字每（字, 預期讀音）抽 6 處
$UV python -X utf8 -I -B $SKILL/scripts/polyphone.py --workdir $W verify $W/report/detect.tsv --full 行重長量
# 3. report：改了政策表或讀音標準後重寫報告（不重新合成）
python -X utf8 -I -B $SKILL/scripts/polyphone.py --workdir $W report
# 教育部索引（選用；moe-strict 必要）：一行指令下載並建索引（1.2.6；先預覽，使用者同意才加 --yes；放共用區 moe/，所有專案共用）
python -X utf8 -I -B $SKILL/scripts/polyphone.py moe download
python -X utf8 -I -B $SKILL/scripts/polyphone.py moe download --yes
python -X utf8 -I -B $SKILL/scripts/polyphone.py --workdir $W moe status          # detect 會用哪一份索引（專案 $W/moe/index.json 優先，再來共用區）
#   手動下載放進專案 $W/moe/raw/ 時（references/detect-data.md）：自己建索引（有審訂表才要 pymupdf）
uv run --no-project --python 3.12 --with openpyxl --with pymupdf==1.24.14 python -X utf8 -I -B $SKILL/scripts/polyphone.py --workdir $W moe-build
# crosscheck（只用標準函式庫）
python -X utf8 -I -B $SKILL/scripts/polyphone.py --workdir $W crosscheck
# 稿件沒改、只改了詞表或政策表：沿用 g2pW 結果重算預期讀音（很快）
python -X utf8 -I -B $SKILL/scripts/polyphone.py --workdir $W detect text/ --g2pw-from $W/report/detect.tsv --out $W/report/detect-new.tsv
```

- g2pW 模型與教育部資料的取得：[detect-data.md](detect-data.md)（模型：`model download` 一行指令；找模型的順序 `--model` → `TTS_POLYPHONE_G2PW_MODEL` → `<workdir>/models/G2PWModel` → 預設位置）。Windows 上 g2pW 要 `num_workers=0`（腳本已處理）。
- `detect` 輸入：稿件文字檔或含 `*.txt` 的目錄（可多個）；單元＝所在目錄名、頁＝檔名。輸出 TSV 每處一列。
- `verify` 只有 edge-tts 有合成轉接；`--engine piper`、`--engine azure` 等只寫試聽清單（`listen-list.md`），不合成、不判讀、exit 0。
- `report` 寫 `<workdir>/report/`：每單元 `<單元>.md`、`summary.md`、`listen/` 試聽音檔、`suggestions.tsv`（機器可讀的詞表建議，**不自動寫入**）。
- 耗時參考（本機 CPU）：`detect` 約 2 萬處 10 分鐘；`verify` 每處約 1.6 秒（快取命中更快）。全部字全量很慢，所以預設只全量指定的字、其他抽樣。

## 接進自己的 QA

- 每次重出後：`$P check <字幕目錄>`，exit 1 就是字幕裡留著替換字（還原失敗或漏了還原）。1.1.0 起目錄裡的 `*.ass *.ssa *.sbv *.lrc` 也會查。
- 語速與截短（edge-tts）：`python -X utf8 -I -B $SKILL/adapters/edge-tts/speed-check.py tsv <稿件目錄> <輸出>/durations.tsv`。
- 詞表或還原出錯時（exit 4）不要重試：重試結果一樣，要修詞表或稿件。

## 字幕

- 替換稿送 TTS 時（`substitute`），引擎依替換稿產生的字幕會帶著替換字：一定要 `restore-subs <字幕> <原文> <替換稿>`（srt、vtt、ass、ssa、sbv、lrc 都可；
  預設原地改寫、時間戳與標籤不動、編碼與換行照原檔；沒有 BOM 又不是 UTF-8 的字幕加 `--encoding big5` 之類）。
  前提：字幕文字是輸入文字的原樣子字串（edge-tts 是；會改寫文字的引擎——數字轉讀法等——會掉進 WARN，找不到的條目不還原）。
- 不回字幕的引擎（Azure REST、piper）：字幕用原文另產，`$P subs 稿.txt --duration <秒數> --out 稿.srt` 依字數比例估時間（估計值；精確字幕要字級時間戳）。
