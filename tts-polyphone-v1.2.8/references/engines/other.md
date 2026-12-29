# 其他引擎

新引擎先回答四題，再決定用哪種輸出（沒有查證過的能力不要寫成「支援」）：

| 問題 | 怎麼查 | 決定 |
|---|---|---|
| 1. 讀音怎麼指定？ | 文件有沒有 SSML `<phoneme>`、自訂詞典、注音或拼音輸入；實際送一句試 | 有注音 `sapi` 類 → `ssml-sapi`（Azure 同家族）；有別的音標（IPA、拼音）→ 自己把詞表讀音轉過去；都沒有 → `substitute` |
| 2. 字幕從哪來？ | 引擎回不回字幕／時間戳；字幕文字是不是輸入的原樣子字串 | 依替換稿產生 → `restore-subs`；不回 → `subs` 用原文另產；會改寫文字（數字轉讀法等）→ 還原會有 WARN，要先處理稿件 |
| 3. 有沒有字級時間戳？ | 串流事件、SDK 的 word boundary | 有 → 可以寫 `verify` 轉接；沒有 → `verify --engine <名稱>` 只出試聽清單 |
| 4. 輸出是否確定？ | 同一句合成兩次比對 | 確定 → exact 有意義；不確定 → 重新校準門檻（[../verify-method.md](../verify-method.md)） |

## 寫一個 `verify` 轉接

在 `scripts/polyphone.py` 的 `ENGINES` 加一個函式（同 `synth_edge` 的介面）：

```python
def synth_myengine(texts, voice, rate, cache, jobs):
    """→ ({句子: (音檔路徑, [(起點秒, 長度秒, 文字), …])}, 新合成數, 失敗的句子清單)"""
```

音檔要 ffmpeg 讀得到；字級時間戳的「文字」要是輸入句子裡依序找得到的片段。同文字同聲音快取一次（`cache_key`）。加完先用人耳已確認對錯的位置校準門檻。
1.2.1 起 `verify` 傳進來的 `jobs` 是配速層物件（`Pace`）：送每個請求前呼叫 `pace.slot()`（同步）或 `await pace.aslot(lock)`（非同步），
同時數用 `pace.sem`（或 `pace.jobs` 建自己的 semaphore），成功呼叫 `pace.ok()`、失敗 `pace.bad(等幾秒)`；做法照 `synth_edge`。
新服務要自己的預設值時，照 `EdgePace`／`AzurePace` 寫一個子類別（名稱、環境變數前綴、預設的同時數／間隔／停下門檻）。

## 不適用

沒有文字層的語音產生工具（例 NotebookLM 的語音摘要、影片摘要）：不走 TTS 稿，沒有地方指定讀音。只能在提示裡寫念法（「BMad 唸 B-Mad」），產出後抽聽。
