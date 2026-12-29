# edge-tts（完整範例）

edge-tts 是 Microsoft Edge 朗讀服務的免費用戶端（`uv tool install edge-tts`），台灣華語聲音有 `zh-TW-HsiaoChenNeural`、`zh-TW-HsiaoYuNeural`、`zh-TW-YunJheNeural`。

## 四題

| 問題 | 答案 |
|---|---|
| 讀音怎麼指定 | **只能同音字替換**（`apply --mode substitute`）。edge-tts 不收 SSML：送 `<phoneme>`、`<sub>`、連 `<break>` 都回 `NoAudioReceived`；加引號、標點、寫注音、換 zh-TW 聲音都無效 |
| 字幕從哪來 | edge-tts 依輸入文字產 srt（`--write-subtitles`）：送的是替換稿，字幕就帶著替換字 → **一定要 `restore-subs`**。實測字幕條目都是輸入文字的原樣子字串（空白、標點都不改），所以字串定位就能還原 |
| 有沒有字級時間戳 | 有（WordBoundary）→ `verify` 可用 |
| 輸出是否確定 | 是（同文字同聲音每次一樣）→ exact／clear 門檻可沿用（只對 `zh-TW-HsiaoChenNeural`、`+0%` 校準過） |

## 範例腳本 `adapters/edge-tts/tts-edge.sh`

```bash
bash "$SKILL/adapters/edge-tts/tts-edge.sh" text/ out/ [voice] [rate]
```

每份稿件：`apply`（替換稿）→ edge-tts 合成 → `restore-subs` → `check` → 截短偵測。輸出 `out/<name>.mp3`、`out/<name>.srt`（已還原）、`out/durations.tsv`。
環境變數（`TTS_POLYPHONE=0` 關閉破音字處理、`TTS_LEXICON` 專案詞表、`TTS_SCOPE` 適用過濾、`TTS_READINGS=1` 套 AI 標註、`TTS_SPEED_CHECK=0` 關截短偵測、
`TTS_WAV=1` 轉 48 kHz wav…）與 exit code 見腳本開頭。詞表或還原出錯 exit 4（不要重試）。

預設 `TTS_SCOPE=edge-tts:<voice>`：只用「適用」欄含這個聲音的詞條。起始詞表全部是 `zh-TW-HsiaoChenNeural` 實測的結果，**換聲音時起始詞表不會套用**——
換聲音要重新驗證（`verify --voice <聲音>`），確認後把詞條的「適用」加上新聲音（寫在自訂詞彙表）。要暫時照套，設 `TTS_SCOPE=`（空字串）。

## 截短偵測（預設開）

edge-tts 偶發回傳被截短的音訊而且 exit 0（實例：773 字只有 0.36 秒；或字幕完整到 149 秒、音訊只有 103 秒）。`speed-check.py` 每份合成後檢查三項，
異常就刪檔、退避後重試（`TTS_RETRIES` 次，預設 3；退避 5、10、20 秒），仍異常 exit 3：

- 語速：去空白字數 ÷ 音訊秒數，超出 4.0～9.0 字／秒（下限只看 40 字以上）
- 字幕涵蓋率：字幕文字對原文 < 0.98
- 時間軸：字幕末時間戳 > 音訊長度＋0.5 秒，或音訊 < 字幕末 × 0.9

**門檻的校準條件**：`zh-TW-HsiaoChenNeural`、語速 `+0%`，約 800 份中文旁白實測正常語速 4.5～7.8 字／秒。換聲音、語速或語言要重新量正常範圍，
用 `TTS_SPEED_MAX`、`TTS_SPEED_MIN` 等環境變數調（見 `speed-check.py` 開頭）。不需要時 `TTS_SPEED_CHECK=0` 關掉（也就不需要 ffprobe）。
截短與破音字無關，但用 edge-tts 照範例跑就會遇到，所以放在範例裡。避免並行大量合成（同時跑多批時截短較常發生）。

## 配速（1.2.1）

edge-tts 是非官方用戶端，微軟沒有公開限速規則，所以 skill 的所有 edge-tts 請求都走同一個配速層（`polyphone.py` 的 `EdgePace`）：
`verify`、`media voice`、`media verify`、`media fix --mode c`、`adapters/edge-tts/tts-edge.sh`（經 `polyphone.py edge-pace`），
以及讀音校正工具 1.2.1 的單句重合成。

| 規則 | 預設 | 命令列 | 環境變數 |
|---|---|---|---|
| 同時請求數上限 | 2 | `--jobs`（`verify`、`media voice／verify／fix`） | `TTS_POLYPHONE_EDGE_JOBS` |
| 相鄰兩次請求開始的最短間隔 | 0.5 秒 | `--edge-gap` | `TTS_POLYPHONE_EDGE_GAP` |
| 連續幾句（各自重試後）都失敗就停下 | 6 | `--edge-stop` | `TTS_POLYPHONE_EDGE_STOP` |

- **失敗自動放慢**：每句最多送 4 次，同一句的重試另外退避 1、2、4 秒（只等這一句）；一句第一次失敗（`NoAudioReceived`、連線被拒、逾時、沒有音訊）間隔就改成 max(間隔, 1 秒) × 放慢倍數，
  倍數每有一句失敗就加倍（最多 8 倍；同一句的重試不再疊加），連續成功 3 次減半，直到回到原本的間隔。
  `NoAudioReceived` 只在上一句也失敗到底時才放慢：失敗句與成功句交錯時，實測多半是這個聲音給不出那幾句（句子內容），不是限速；連著好幾句失敗、連線錯誤、逾時才放慢。放慢到上限（8 倍）時送一句對照（預設聲音 `+0%`）：對照有音訊＝服務沒有在擋，間隔恢復原值。
- **連續失敗先對照、再決定停不停**：連續 6 句都失敗時，先用預設聲音 `+0%` 送一句對照。對照也失敗＝服務暫時擋下或網路不穩 → 停下，
  寫「稍後重跑會接著做」；對照有音訊＝服務正常，是這個聲音給不出這些句子 → 不停下、間隔恢復原值，那些句子算合成失敗（`media verify` 列試聽）。
  同一個指令裡已經失敗到底的句子不再重送。已合成的都在快取裡（快取鍵＝聲音＋語速＋文字），重跑只送沒有的；`verify` 加 `--resume` 也會略過已驗的位置。
  `tts-edge.sh` 停下時 exit 3（重跑會重做全部稿件；殼層腳本沒有對照句，連續失敗達門檻就停）。
- **進度**：合成時至少每 15 秒印一行：完成／總數、失敗數、每分鐘幾句、預估剩餘時間、目前的同時數與間隔（放慢時另寫倍數）。
- **沒有可唸的字不送**：只有標點、空白、破折號、符號的文字，edge-tts 一律回 `NoAudioReceived`（實測），所以不送、直接算失敗；沒有音訊的結果不寫進快取。
- **什麼時候調慢**：執行紀錄一直出現「失敗後放慢」、或停下說服務暫時擋下時，把間隔調大（例 `TTS_POLYPHONE_EDGE_GAP=2`）或同時數改 1；
  公司網路、VPN、同一台機器同時跑好幾批時也建議調慢。調快（間隔 0、同時 6）只在自己量過不會失敗時用。
- **預設值的依據**：見〈配速的量測〉。

### 聲音不給非預設語速（服務端的限制）

實測（edge-tts 7.3.1）：`zh-TW-YunJheNeural` 只要語速、音高或音量不是預設值，服務端幾乎都回 `NoAudioReceived`（`+7%`、`-12%`、`+3%` 12 次中 12 次；
每 30 秒送一次也 5 次全失敗；偶爾某一次成功）；`HsiaoChen`、`HsiaoYu` 任何語速都正常。這不是限速：同時間其他聲音照常。
YunJhe 連 `+0%` 都有一部分句子**依內容固定**沒有音訊（同一句 3 次都失敗、另一句 3 次都成功；自製 120 句的影片裡約一半的比對句是這樣），
這些句子在 `media voice` 算這個候選合成失敗、在 `media verify` 列試聽。skill 的處理：

- 合成時某句非預設語速重試後仍是 `NoAudioReceived`，就同一句改用 `+0%` 試一次；`+0%` 有音訊＝這個聲音不給這個語速 → 停下這一批（不再空送）。
- `media voice`：這個候選改用 `+0%` 的比對結果再判（結果寫 `rate_unsupported`）。原片語速不是 `+0%` 時距離會變大、通常比對不到（L3）；
  比對得到時 `media verify` 仍逐句檢查「同一段音」，對不上的句子列試聽。
- `media verify`：比對結果是舊版留下的非預設語速（例 1.2.0 比對到 YunJhe `+6%`）→ 後面的句子全部列試聽、標「參考音合成失敗」，並提示重跑 `media voice`。
- `verify`、`media fix --mode c`、`tts-edge.sh`：停下並寫原因；改用 `--rate +0%` 或換聲音。

### 配速的量測

同一支自製影片（120 句、約 8 分鐘、HsiaoChen `+6%` 合成、每 6 句一段）、edge-tts 7.3.1、同一台機器同一天，`media voice` → `media verify` 整條、空快取：

| | 1.2.0（同時 6、沒有間隔） | 1.2.1 預設（同時 2、間隔 0.5 秒） |
|---|---|---|
| `media voice` | 421 秒、新合成 143 次；YunJhe 候選整個略過（合成失敗） | 344 秒、送出 206 次（失敗 52 次，全是 YunJhe）；YunJhe 有合成到的句子照樣比對 |
| `media verify` | 613 秒、新合成 1,283 次、失敗 0 | 865 秒、新合成 1,283 次、失敗 0、沒有放慢 |
| 結果 | 比對到 HsiaoChen `+6%`；L1 280 處、L3 80 處 | 同左；360 處的判讀讀音 359 處相同 |

這個量下 1.2.0 不配速也沒有被擋（0 失敗），所以預設值取「保守、慢約四成」：同時 2 個（1.2.0 的三分之一；被擋的門檻沒有刻意去量）、
間隔 0.5 秒（短句每分鐘約 110 句）。被擋的情境（連續失敗、間歇失敗、`Retry-After`）只用替身測，沒有把真的服務打到被擋。

## 注意

- 替換字可能改變斷詞（例「蟲要」被併成一個詞）：替換後要整句試聽。
- 字幕檢查抓得到「還原失敗」，語速／涵蓋率抓不到（涵蓋率照樣很高），所以 `check` 不能省。
- edge-tts 是非官方用戶端，服務端行為可能改變；版本更新後先跑一次端到端（合成 → 還原 → check → verify 幾處）。
