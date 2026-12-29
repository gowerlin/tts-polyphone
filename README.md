# tts-polyphone

中文（台灣華語）TTS 配音的**破音字處理** skill：找出會唸錯的地方（「行號」唸成 ㄒㄧㄥˊ、「重試」唸成 ㄓㄨㄥˋ），依 TTS 引擎的能力轉成**同音字替換稿**（字幕自動還原成原字）或 **SSML 注音**（Azure），再用字幕檢查、同音字參考音比對與試聽清單確認唸對。skill 在 Claude Code 與 Codex 都能用。

📖 **說明網站**：<https://gowerlin.github.io/tts-polyphone/>

## 兩個產品

| | skill `tts-polyphone` | 附屬工具「讀音校正」`tts-polyphone-proofread` |
|---|---|---|
| 是什麼 | 給 Claude Code、Codex 用的 skill：裝進 skills 資料夾，在對話裡請 AI 處理（腳本只用 Python 標準函式庫） | 在瀏覽器裡逐處確認讀音的本機小工具（Windows 右鍵「傳送到」、macOS 拖放）；直接執行 skill 的腳本，**不需要、也不呼叫任何 AI** |
| 做什麼 | 套詞表產生替換稿或 SSML、字幕還原與檢查、驗證與試聽清單、AI 讀音校對、現成影片的檢查與整支重配音、教育部辭典下載 | 逐處聽、逐處決定、單句重合成、自動存檔；影片的輸出直接套用確認的讀音，也可以寫進詞表；在網頁裡設定 Azure 金鑰、下載教育部辭典 |
| 下載 | [Releases（skill-v…，Latest）](https://github.com/gowerlin/tts-polyphone/releases/latest) | [Releases（proofread-v…）](https://github.com/gowerlin/tts-polyphone/releases) |
| 說明 | [安裝 skill](https://gowerlin.github.io/tts-polyphone/install/) | [安裝讀音校正](https://gowerlin.github.io/tts-polyphone/install/proofread) |

讀音校正需要先裝好 skill。

**AI 在哪裡**：AI 讀音校對是在 Claude Code 或 Codex 的對話裡做的（AI 讀稿件、填 `<稿>.readings.tsv`）。讀音校正明細的「AI 建議」只來自工作資料夾裡 AI 填好的這個檔；影片的「匯入並檢查」沒有這一步，所以顯示「—」。

## 快速開始

1. 到 [Releases](https://github.com/gowerlin/tts-polyphone/releases/latest) 下載 `tts-polyphone-v<版號>.zip`（另有 `.sha256` 可以核對）。
2. 解開後把 `tts-polyphone/` 放到 `~/.claude/skills/`（Claude Code）或 `~/.codex/skills/`（Codex）。
3. 開新的 session，跟 AI 說：「這份稿要用 edge-tts 配音，先處理破音字。」

詳細步驟與兩種情境（有文稿、只有影片＋字幕）：[使用方式](https://gowerlin.github.io/tts-polyphone/usage/)。

## 隱私

- skill 的腳本在你的電腦上跑；只有你選的 TTS 引擎（edge-tts、Azure）會收到要合成的文字。腳本不呼叫任何 LLM。
- Azure 金鑰由你自己輸入，存在使用者層的共用區（Windows DPAPI 加密、macOS 鑰匙圈、Linux 權限 600 不加密）；不進對話、命令列、repo。
- 讀音校正只接受這部電腦本身的連線；只有你按「重合成」、選 L1、量測語速、輸出整支重配音、設定 Azure、下載模型或教育部辭典時才連外，畫面都會先寫明。

## 這個 repo

```text
tts-polyphone-v<版號>/              skill 最新版
tts-polyphone-proofread-v<版號>/    讀音校正最新版
tools/make_dist.py                  打包工具（在 clone 裡執行，產出和 Release 相同的 zip）
tests/                              skill 的測試
site/                               說明網站（VitePress）
```

只放最新版；每一版的重點在[更版紀錄](https://gowerlin.github.io/tts-polyphone/releases)。跑測試與打包見[給開發者](https://gowerlin.github.io/tts-polyphone/developer)。

## 授權

MIT（見 [`LICENSE`](LICENSE)）。g2pW 模型（Apache-2.0）與教育部辭典資料（CC BY-ND 3.0 TW）**不包含**在 repo 與發行檔內：由使用者的電腦從官方來源下載（`model download`、`moe download`，[教育部辭典下載](https://gowerlin.github.io/tts-polyphone/install/moe)），教育部辭典連同使用說明保留、照使用說明標示出處（含版本編號）；《國語一字多音審訂表》只給連結、不代為下載。第三方元件見 [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md)。
