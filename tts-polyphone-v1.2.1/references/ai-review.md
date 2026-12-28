# AI 讀音校對

由**執行 skill 的 AI**（Claude Code、Codex）判斷讀音，腳本只做準備、把關與套用：**腳本不呼叫任何 LLM、不接 API、不需要金鑰或費用**。
Codex 照同一流程（讀本檔與 `SKILL.md`）。

## 原則

- 讀的是**送 TTS 的原文稿**，不是字幕檔。**原文稿與字幕檔都不改**；AI 的判斷寫在另一份「讀音標註檔」，只用在產生送 TTS 的輸入。
- AI 也會判錯：標註一定要經 `review check` 對照，意見不同或信心 low 的位置要人耳試聽。
- **不自動學習**：標註不寫進任何詞表。使用者試聽確認後，才用 `learn add` 記進累積詞表（或 `learn promote` 到自訂詞彙表）。
- **詞表優先**：已確認的詞表（四層任一層命中）＞ AI 標註。

## 步驟

1. **準備**：`$P review prepare 稿.txt [--scope risk,refs,lexicon] [--chars 行長] [--chunk 40]` → `稿.readings.tsv`。
   列出要判斷的位置：預設是高風險字（`data/risk-chars.txt`）＋同音字參考表的字（`data/refs.tsv`）；每處附前後文；長稿每 40 處一段（`# 段 N` 註解）。
2. **AI 填**：逐段讀前後文，每列只填三欄：
   - `建議讀音`：**這一個字**的注音，含聲調（一聲不標、輕聲 `˙` 寫在前面；`ㄉㄤ`、`ㄏㄤˊ`、`˙ㄌㄜ`）
   - `信心`：`high`（確定）／`medium`（大致確定）／`low`（不確定，會進試聽清單、不會自動處理）
   - `理由`：一句話（例「『分五步』：動詞，分成」）
   「位置」「字」「前後文」不要改。「詞表」欄有值的位置，套用時以詞表為準，仍請填你的判斷（不同時會列成衝突）。
3. **檢查**：`$P review check 稿.txt 稿.readings.tsv [--detect <同一份稿件的 detect.tsv>] [--moe <index.json>]`
   - **擋下**（exit 1、`ERR` 逐筆列出）：表頭少欄、位置不是整數或超出原文、原文該位置不是那個字（位置對不上）、位置重複、讀音沒填或不是合法的注音音節、信心不是 high／medium／low。
   - **對照**（不擋，寫進 `稿.readings.listen.md` 的試聽清單）：與詞表讀音不同（另列「衝突」）、與教育部讀音不同（有索引時）、與 g2pW 不同（有 `--detect` 時）、
     與政策表預期不同、`moe-strict` 下與教育部不同、信心 low。`common` 下政策表 `accept` 的讀法不算不同。
   - `moe-strict` 要 `--moe` 或用教育部索引產生的 `--detect`；沒有時 exit 3。
4. **套用**：`$P apply --mode ssml-sapi --readings 稿.readings.tsv 稿.txt 稿.ssml`（Azure）或 `$P apply --readings 稿.readings.tsv 稿.txt 稿.tts.txt`（edge-tts）。
   範例腳本：`tts-azure.ps1 -UseReadings`、`TTS_READINGS=1 tts-edge.sh`（讀稿件旁的 `<name>.readings.tsv`）。
5. **試聽、記錄**：照試聽清單聽；確認後要長期用的才 `learn add`。

## 套用規則

| | Azure（`ssml-sapi`） | edge-tts（`substitute`） |
|---|---|---|
| 詞表命中的位置 | 詞表的 phoneme（整詞） | 詞表的替換字 |
| 其他有標註的位置 | **逐處**包 `<phoneme alphabet="sapi" ph="注音">字</phoneme>`（每個位置各自判斷，比詞表比對更精確） | 從 `data/refs.tsv` 挑該讀音的同音字（等長、讀音單一、稿件裡沒出現過、也不是已用掉的替換字）；找不到就不換、印 `LISTEN` |
| 信心 low | 照標註（SSML 指定讀音沒有副作用；仍列在試聽清單） | 不換（`--readings-confidence` 可改門檻，預設 medium） |
| 詞表與標註讀音不同 | 以詞表為準，stderr 印 `CONFLICT`，讓使用者決定要不要改詞表 | 同左 |
| 字幕 | REST 不回字幕：用原文另產 | 照現有流程 `restore-subs` 還原成原文（位置對位置還原，AI 換的字也會還原） |

## 限制

- edge-tts 的逐處替換會換掉很多字（例「要求」→「腰求」），可能改變斷詞與語調；替換字越多，越要整句試聽。建議 edge-tts 只在詞表沒涵蓋、
  而且確定唸錯的位置用（或把標註檔裡不需要處理的列刪掉）；要逐處精確請用 Azure。
- `refs.tsv` 只收常見破音字的常用讀音；收不到的讀音（輕聲「了」、「更」ㄍㄥ 等）在 edge-tts 下不能替換，只能試聽。
- `review check` 的「一致」只代表沒有別的資料來源反對，不代表一定唸對：TTS 實際怎麼唸要靠 `verify`（edge-tts）或人耳。
