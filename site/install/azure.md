---
title: Azure 設定
description: Azure AI Speech 的金鑰與區域：在讀音校正網頁或終端機輸入、三個平台各存在哪裡（Windows DPAPI、macOS 鑰匙圈、Linux 權限 600）、檢查與刪除、費用提醒，以及依定價層（F0／S0）的配速。
---

# Azure 設定

**這頁幫你做到**：把 Azure AI Speech 的金鑰與區域存好，讓 tts-polyphone 與讀音校正可以用 Azure 合成。

只有選用 **Azure**（付費、讀音逐字精確）時才要設定；用 edge-tts 的人可以跳過這頁。要先在 Azure 入口網站建立 **Speech 資源**，金鑰與區域在資源的「金鑰與端點」頁。

::: warning 金鑰由你自己輸入
不要把金鑰貼進 Claude Code 或 Codex 的對話。AI 遇到沒有金鑰時，會請你在自己的終端機或讀音校正的網頁輸入；它不解密、不讀出、不複製金鑰，要知道狀態只用 `azure status`（不解密）與 `azure check`（只顯示區域、金鑰來源、結果）。
:::

## 三種輸入方式（存的是同一份）

### 1. 讀音校正的網頁（建議）

要讀音校正 1.2.0 以上、tts-polyphone 1.2.0 以上。開啟讀音校正後按頂端的「**Azure…**」，或在「輸出」選 Azure 時按面板上的按鈕：

![讀音校正的「設定 Azure」對話框：金鑰欄（密碼欄，輸入時不顯示）、區域下拉選單、預設聲音、存起來或只這次用兩個選項，以及「取消」「檢查並儲存」按鈕](/images/proofread/azure-setup.png)

<p class="tp-caption">「Azure…」對話框：還沒有金鑰時的畫面（已經有金鑰時按「更換」，畫面相同，金鑰欄留空表示沿用已存的）</p>

- 輸入金鑰（密碼欄、不自動完成）、區域（下拉，或「其他」自己填）、預設聲音（選填），選「**存起來**」或「**只這次用**」，按「**檢查並儲存**」。
- **先檢查連線、通過才存**（換存取權杖、讀聲音清單；不合成、不收費）。金鑰錯或與區域不符（401）、沒有權限（403）、區域不對、連不上，各自寫原因，**不存檔**。
- 已經有金鑰時（包括先前用 `set-azure-key` 存的），畫面顯示「已設定（區域、來源）」與「更換」「刪除」「檢查連線」，**不顯示金鑰任何字元**。「更換」可以只改區域或預設聲音；新的組合檢查不通過時，舊金鑰保留不動。
- 「只這次用」只放在讀音校正的記憶體裡，關掉工具就沒有，不寫任何檔。
- 金鑰只送到你電腦上的讀音校正服務：不進網址、不進服務日誌、不寫進工具的設定檔或進度檔，也不回傳給瀏覽器。

### 2. 終端機（tts-polyphone 1.2.0）

```bash
python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py azure set                       # 輸入時不顯示；先檢查、通過才存
python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py azure set --keep-key --region <區域>   # 只改區域
```

在 Claude Code 裡，可以在本 session 用 `!` 開頭自己執行，例如 `! python -X utf8 -I -B "<skill 資料夾>/scripts/polyphone.py" azure set`。

### 3. 終端機（舊方式，照舊可用）

Windows `scripts/set-azure-key.ps1`；macOS、Linux `scripts/set-azure-key.sh`。

## 存在哪裡

存在共用區 `~/.tts-polyphone/`（Windows `%USERPROFILE%\.tts-polyphone\`）。Claude Code、Codex 裡的 tts-polyphone 與讀音校正用同一份。

| 平台 | 存法 | 加密 |
|---|---|---|
| Windows | `azure-speech.key.dpapi`（DPAPI，目前使用者） | ✅ 只有這台電腦、這個 Windows 使用者解得開；PowerShell 與 Python 讀寫同一個檔 |
| macOS | 系統鑰匙圈（服務名 `tts-polyphone-azure-speech`） | ✅ 系統保管。1.1.x 存的明碼檔第一次讀到時會提示搬進鑰匙圈，你同意才搬，搬完刪舊檔 |
| Linux | `azure-speech.key`，權限 600 | ❌ **沒有加密**（只有你的帳號讀得到） |

- 區域（`azure-speech.region`）與預設聲音（`azure-speech.voice`）不是祕密，存成明碼。
- **讀取順序**：環境變數 `AZURE_SPEECH_KEY`／`AZURE_SPEECH_REGION` → 共用區 → 互動輸入。環境變數有設時，共用區存的值會被蓋過；讀音校正的畫面會寫明這一點。
- macOS 與 Linux 的存法還**沒有在真機上驗證**（開發時用模擬的系統指令測過）。

## 檢查與刪除

```bash
P="python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py"
$P azure status    # 有沒有存、存在哪、區域（不解密）
$P azure check     # 連線檢查：只顯示區域、金鑰來源、結果；不合成、不收費
$P azure voices    # zh-TW 神經語音清單（取不到時用內建的 3 個）
$P azure remove    # 刪除：金鑰、區域與預設聲音一起清
```

也可以在讀音校正的「Azure…」按「刪除…」（按兩次確認），或用 `set-azure-key -Remove`／`--remove`。移除 skill 或讀音校正**不會**刪金鑰。

## 費用提醒 {#cost}

- Azure 依**送出的字元數**計費；免費層（F0）每月有一定的免費額度。**單價與免費額度以 [Azure 語音服務定價頁](https://azure.microsoft.com/pricing/details/speech/)為準**。
- 檢查連線不收費；合成才收費。
- 現成影片的整支重配音（C）會送整支字幕原文，另外送自驗用的參考音。執行前的**預覽**（`media fix --dry-run`，或讀音校正的「預覽」）會列出要送的請求數、字數與**預估費用**。預估費用是 tts-polyphone 依公開單價算出的估計值，範圍從「要唸的文字字數」到「整份 SSML 字元 ×2」；實際金額以 Azure 帳單與定價頁為準。
- 取消或失敗後重跑，已完成的段在快取裡，不會重送、不會重複計費。
- 文稿配音用 `adapters/azure/tts-azure.ps1` 時，先加 `-DryRun` 看要送的內容（不連網、不讀金鑰）。
- **每月免費額度提醒**（1.2.1，免費層 F0）：預覽時這次預估的計費字元到每月免費額度的 80% 以上，預覽與讀音校正的畫面會提醒（只提醒、不擋）。額度是整個月所有用量合計，tts-polyphone 不知道這個月已經用了多少；超過時 Azure 回 429、合成停下，已完成的段在快取裡。官方額度改了時可以用環境變數 `TTS_POLYPHONE_AZURE_FREE_CHARS` 指定。

## 配速（定價層 F0／S0） {#pace}

1.2.1 起，Azure 的合成（整支重配音 C 的段與自驗參考音、讀音校正的單句重合成）和 edge-tts 走同一套配速，預設依**定價層**：

| 定價層 | 官方限制（即時 TTS） | 預設配速 |
|---|---|---|
| 免費 F0（預設） | 每 60 秒 20 次請求，不可調 | 一次 1 個、每次間隔 3.2 秒（每分鐘最多 18 次） |
| 標準 S0 | 預設每秒 30 次（可以申請調高） | 同時 4 個、間隔 0.05 秒 |

- 官方限制的來源：Microsoft Learn〈[Speech service quotas and limits](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/speech-services-quotas-and-limits)〉。頁面沒有寫並行數上限，F0 的「一次 1 個」是保守值。
- tts-polyphone 不知道你的資源是哪個定價層，**預設當 F0**（慢但不會超過限制）。資源是 S0 時，指定 `--azure-plan s0`，或設環境變數 `TTS_POLYPHONE_AZURE_PLAN=s0`（讀音校正也讀這個環境變數）；否則整支重配音會比需要的慢很多。
- 要直接覆寫時：`TTS_POLYPHONE_AZURE_JOBS`（同時數）、`TTS_POLYPHONE_AZURE_GAP`（間隔秒數）、`TTS_POLYPHONE_AZURE_STOP`（連續幾次失敗就停下）。
- 429、5xx、逾時最多重試 4 次；失敗一次間隔放慢一倍（最多 8 倍），連續成功 3 次減半。**Azure 回 `Retry-After` 時至少等那麼久**（最多 60 秒）。400／401／403 不重試。
- 預覽（`media fix --dry-run` 或讀音校正的「預覽」）會寫出定價層、配速與「送完至少要多久」。

## 已知限制 {#limits}

- 開發時用真實 Azure 實測的只有一段短素材、一個聲音（HsiaoChen）；長稿、其他聲音、`Retry-After`、配速與單次請求拆送只用本機的假 Azure 伺服器驗證過。
- Azure 的 REST 不回字級時間：整支重配音時，段內每個字的時間依音訊能量與標點估計，長句沒有停頓時字幕切換點可能差幾百毫秒。
- 自驗的判讀門檻沒有對 Azure 校準：判得「明確」的一律降為試聽，只有「完全相同」照判。
