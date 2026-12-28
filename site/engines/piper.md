---
title: piper
description: 本機離線的 piper：只能同音字替換、不產字幕、沒有台灣華語的聲音；不建議用於台灣華語配音，仍要用時的做法。
---

# piper

**這頁幫你做到**：知道 piper（本機、離線的 TTS）能不能用在台灣華語配音，以及仍要用時怎麼接。

## 四題

| 問題 | 答案 |
|---|---|
| 讀音怎麼指定 | 只能同音字替換（`apply --mode substitute`）：命令列沒有音素或注音輸入 |
| 字幕從哪來 | 不產字幕 → 用原文另外產生（`polyphone.py subs`，估計時間），不必還原 |
| 有沒有字級時間戳 | 沒有 → `verify --engine piper` 只寫試聽清單 |
| 輸出是否確定 | 沒有驗證過 |

## 限制

- 官方語音庫**沒有 zh-TW**，只有 `zh_CN-huayan`：口音是中國大陸普通話，很多詞的讀音與台灣華語不同（例如「垃圾」「企業」的聲調），而 tts-polyphone 的破音字詞表是依台灣華語寫的。**不建議用於台灣華語配音。**
- 起始詞表的「適用」是 edge-tts 實測的聲音，piper 不會套用；要用就自己驗證後，在自訂詞彙表加 `piper` 的詞條。

## 做法（若仍要用）

```bash
P="python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py"
$P apply --engine piper 稿.txt 稿.tts.txt              # 只套「適用」含 piper（或 *）的詞條
piper -m <model.onnx> -f 稿.wav < 稿.tts.txt
$P subs 稿.txt --duration <秒數> --out 稿.srt           # 字幕用原文
$P apply --mode plain 稿.txt                           # 命中清單當試聽清單
```
