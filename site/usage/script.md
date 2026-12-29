---
title: 文稿配音
description: 有文稿時的完整流程：盤點稿件、選引擎與讀音標準、套詞表產生替換稿或 SSML、合成、字幕還原與檢查、驗證、試聽、把確認的讀音記進詞表。
---

# 文稿配音

**這頁幫你做到**：從一份要送 TTS 的文稿開始，產生唸對破音字的配音與字幕。

下面用 `$P` 代表 `python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py`（macOS、Linux 可以用 `python3`）。在 Claude Code 或 Codex 裡請 AI 處理時，它會替你執行這些指令。

<StepFlow :steps="[
  { title: '盤點稿件', text: '一份稿件一個 UTF-8 的 .txt。原文稿不改。' },
  { title: '選引擎與讀音標準', text: 'edge-tts 或 Azure；common（預設）或 moe-strict。' },
  { title: '套詞表', text: 'apply 產生替換稿（edge-tts）或 SSML（Azure）。' },
  { title: '合成', text: '用 skill 附的轉接腳本。' },
  { title: '字幕還原與檢查', text: 'restore-subs 把替換字改回原字，check 再確認一次。' },
  { title: '試聽與記錄', text: '人耳聽試聽清單；確認的讀音用 learn 記進詞表。' }
]" />

## 1. 盤點稿件

- 送 TTS 的文字檔，UTF-8，一份稿件一個 `.txt`。
- **原文稿不改**：送進引擎的是另外產生的替換稿或 SSML。
- 工作目錄 `--workdir`（預設是目前目錄下的 `.tts-polyphone/`）放報告、快取與索引；用 git 管理稿件時把它加進 `.gitignore`。

## 2. 選引擎與讀音標準

- **引擎**：見 [TTS 引擎對照](/engines/)。edge-tts 免費、有完整範例；Azure 讀音逐字精確，但要付費與金鑰。
- **讀音標準**：`common`（預設，接受台灣常用讀法）或 `moe-strict`（只認教育部讀音，適合教材、新聞、朗讀比賽類）。見[詞表與讀音標準](/features/lexicon#standard)。

## 3. 套詞表

```bash
$P apply 稿.txt 稿.tts.txt                     # 同音字替換稿（edge-tts 等不收 SSML 的引擎）
$P apply --mode ssml-sapi 稿.txt 稿.ssml       # Azure SSML：命中處包 <phoneme alphabet="sapi" ph="注音">
$P apply --mode plain 稿.txt                   # 不改字、只列命中（給沒有讀音控制的引擎當試聽清單）
```

- 替換字一定和原詞**等長、不同**，也不能本來就出現在稿件裡（`apply` 會擋下並停止），字幕才能逐字還原。
- `--engine edge-tts:<聲音>` 只套用「適用」欄含這個聲音的詞條。
- 新稿件、詞表沒涵蓋的領域（專有名詞多的稿件）可以先做 [AI 讀音校對](/features/ai-review)，再加 `--readings` 套用。

## 4. 合成

| 引擎 | 轉接腳本 | 說明 |
|---|---|---|
| edge-tts | `adapters/edge-tts/tts-edge.sh text/ out/ [聲音] [語速]` | 每份稿件：套詞表 → 合成 → 字幕還原 → 檢查 → 截短偵測，一次做完 |
| Azure | `adapters/azure/tts-azure.ps1 -Source 稿件目錄 -OutDir 輸出` | 先加 `-DryRun` 看要送的內容（不連網、不讀金鑰）；字幕用原文另外產生 |

edge-tts 的範例腳本輸出：

```text
out/<稿件>.mp3          合成的音檔
out/<稿件>.srt          已經還原成原字的字幕
out/durations.tsv      每份的長度（截短偵測用）
```

**截短偵測**：edge-tts 偶爾會回傳被截短的音訊卻沒有報錯。範例腳本每份合成後檢查語速、字幕涵蓋率與時間軸，異常就重試。細節見 [edge-tts](/engines/edge-tts#truncation)。

## 5. 字幕還原與檢查 {#subs}

用替換稿合成時，引擎產生的字幕帶著替換字（例如「航號」），要還原成原字（「行號」）：

```bash
$P restore-subs 稿.srt 稿.txt 稿.tts.txt      # 支援 srt vtt ass ssa sbv lrc；不是 UTF-8 時加 --encoding
$P check 字幕目錄/                            # 字幕不得含替換字詞；有命中 exit 1
```

- 還原保留原本的編碼、BOM 與換行；沒有漢字的行（雙語字幕的外語行）不處理。
- **`check` 不能省**：語速與涵蓋率抓不到「還原失敗」，只有 `check` 抓得到。
- Azure 的 SSML 不換字，字幕用原文另外產生，不必還原（照樣可以 `check`）。

## 6. 進階：偵測與驗證 {#advanced}

選用。想自動知道「引擎實際唸成什麼」時才做，要臨時套件（g2pW、edge-tts、librosa…，由 `uv` 臨時下載）與 [g2pW 模型](/install/g2pw)。

```bash
UV="uv run --no-project --python 3.12 --with g2pw==0.1.2 --with transformers<5 --with onnxruntime --with torch --with edge-tts==7.3.1 --with librosa"
S=<skill 資料夾>; W=.tts-polyphone
$UV python -X utf8 -I -B $S/scripts/polyphone.py --workdir $W detect text/                # 找出破音字與預期讀音 → $W/report/detect.tsv
$UV python -X utf8 -I -B $S/scripts/polyphone.py --workdir $W verify $W/report/detect.tsv  # 同音字參考音比對
python -X utf8 -I -B $S/scripts/polyphone.py --workdir $W report                         # 依讀音標準分類：唸對、唸錯、試聽…（不重新合成）
```

- 臨時套件第一次執行時由 `uv` 下載；指令與更多選項在 skill 的 `references/workflow.md`。
- 讀音標準用 `moe-strict` 時，`detect` 要教育部索引：`$P moe download`（預覽）→ `$P moe download --yes`（下載並建索引）→ `$P moe status`（看 detect 會用哪一份）。見[教育部辭典下載](/install/moe)。
- `report` 寫在 `<工作目錄>/report/`：每份稿件的報告、總表、試聽音檔，以及機器可讀的詞表建議 `suggestions.tsv`（**不自動寫入**詞表）。
- `verify` 怎麼判斷唸對，見[怎麼確認唸對](/features/verify)。

## 7. 試聽

**自動判讀約三成是「無法確定」，一定要人耳聽試聽清單。** 想逐處聽、逐處決定時，用[讀音校正工具](/usage/proofread)：每處可以播這一句目前的合成與各讀音的參考音。

## 8. 記錄

試聽或驗證確認某個詞在某個上下文唸錯、用什麼修好之後，**先決定要不要記錄**（AI 會先問你，不會自動記）：

```bash
$P learn add --src 量好 --dst 良好 --reading "ㄌㄧㄤˊ ㄏㄠˇ" --engine edge-tts:zh-TW-HsiaoChenNeural --method listen
```

- 每筆帶證據：聲音、判定方式（`exact`／`clear`／`listen`）、日期、讀音標準、範例句。專案專用的加 `--local`。
- 衝突（同原詞、同上下文，讀音或替換不同）會列出來、不覆蓋；你選定後才加 `--replace`。
- **改了詞表，就對全部稿件重跑**：`apply` → 重新合成 → `check`。

## 常見的 exit code

| exit | 意思 |
|---|---|
| 0 | 正常 |
| 1 | 原文已含替換字、字幕還原後仍含替換字、`check` 有命中、AI 標註檔不合格 |
| 2 | 用法或資料錯（含找不到 ffmpeg、字幕不是 UTF-8 又沒給 `--encoding`、找不到 g2pW 模型） |
| 3 | `moe-strict` 但沒有教育部資料 → `moe download --yes`（見[教育部辭典下載](/install/moe)） |
