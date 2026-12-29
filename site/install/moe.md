---
title: 教育部辭典下載
description: 讀音標準 moe-strict 要用的教育部辭典：一行指令或讀音校正的按鈕從教育部官方網站下載並建索引（先預覽來源、授權、出處、大小與位置）；也可以手動下載。辭典與索引不在 skill 與 repo 裡。
---

# 教育部辭典下載

**這頁幫你做到**：下載讀音標準 `moe-strict`（只認教育部讀音）要用的兩部教育部辭典，在你的電腦上建好索引。

不用 `moe-strict` 的話不必下載：預設的讀音標準 `common` 不需要教育部辭典。

- **資料**：《重編國語辭典修訂本》（約 29 MB）、《國語辭典簡編本》（約 7 MB），各附一份使用說明 PDF。
- **來源**：教育部「國語辭典公眾授權網」（只從這裡下載）：https://language.moe.gov.tw/001/Upload/Files/site_content/M0001/respub/index.html
- **授權**：創用 CC 姓名標示－禁止改作 3.0 臺灣：允許重製、散布（包括商業性利用），要標示出處、不得修改條目、完整保留使用說明。
- **出處**：使用說明要求的寫法是「中華民國教育部（Ministry of Education, R.O.C.）。《重編國語辭典修訂本》（版本編號：…）網址：`http://dict.revised.moe.edu.tw/`」，簡編本同樣格式；版本編號寫在檔名裡。
- **放到哪裡**：共用區的 `moe/`（`raw/` 放原始檔、`index.json` 是索引；Claude Code、Codex 與讀音校正共用）。
- **不得散布**：原始檔與索引只放在你的電腦，不要放進任何 repo、網站或發行檔。tts-polyphone 不散布，由你的電腦從教育部網站下載。
- **需要**：tts-polyphone 1.2.6 以上（`moe download`）；讀音校正的按鈕要讀音校正 1.2.8 以上。建索引要 [uv](/install/#需要什麼)（臨時套件 openpyxl）。

網站不需要勾選同意、登入或驗證（2026-12-30 查證）。檔名帶版本編號，教育部約每年換一次版本，舊檔會刪掉；所以工具每次先讀官方下載頁找目前的檔名，不寫死網址。

## 方法一：一行指令 {#command}

```bash
P="python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py"
$P moe download          # 預覽：來源、授權與原文連結、出處、檔名、大小、放哪裡、不得散布（不下載）
$P moe download --yes    # 下載 → 核對 → 解出 Excel、連同使用說明放好 → 自動建索引
$P moe status            # 索引在哪裡、版本、建立時間；detect 會用哪一份
```

- 在 Claude Code 或 Codex 裡請 AI 處理也可以：AI 會先執行預覽、把來源與授權給你看，**你同意後**才加 `--yes`。
- 建索引要 uv；沒有 uv 時檔案照樣放好，裝好 uv 再執行一次 `--yes` 只建索引。
- 中斷了再執行同一個指令會續傳；已是最新版本時不會重新下載。教育部換版時下載新版，新版放好、核對通過之後才刪舊版。
- 公司網路擋下載時：用瀏覽器下載（方法三），再 `$P moe download --from <放 zip 的資料夾> --yes`。

## 方法二：讀音校正的按鈕 {#in-tool}

![讀音校正的「教育部辭典」對話框：索引「還沒有」、下載後放在 ~/.tts-polyphone/moe（共用區）、這份 moe-strict 還不能用、授權（創用 CC 姓名標示－禁止改作 3.0 臺灣）與原文連結、審訂表只給 Internet Archive 保存檔的連結，下方是「關閉」「已經自己下載了：選資料夾…」「下載教育部辭典…」三個按鈕](/images/proofread/moe-dialog.png)

<p class="tp-caption">「教育部辭典」對話框：先寫狀態，按「下載教育部辭典…」才看確認畫面</p>

頂端「教育部辭典…」（窄畫面在「更多…」裡；首頁右上也有）→「下載教育部辭典…」→ 看確認畫面（來源、授權、出處、檔名、大小、位置、磁碟空間、不得散布）→「同意並下載」。

- 下載在背景進行，可以取消；再按會續傳。完成後自動建索引。
- 之前匯入的影片按「用教育部索引重算…」（沿用原本的 g2pW 結果，幾秒就好），之後讀音標準就能選 `moe-strict`；之後匯入的影片自動用教育部索引。
- 自己下載好的檔：「已經自己下載了：選資料夾…」（不連網、不改那個資料夾）。
- 讀音標準選 `moe-strict` 但還沒有辭典時，這個對話框會直接打開。

## 方法三：手動下載 {#manual}

1. 打開國語辭典公眾授權網。在《重編國語辭典修訂本》下方「使用說明：pdf版、odt版與資料下載」按「pdf版」存下使用說明；按「資料下載」，
   在 **`dict_revised_<版本編號>`「文字資料庫」** 那一列按「下載」。不要下載「字圖資料」。
2. 《國語辭典簡編本》同樣：「pdf版」存使用說明；「資料下載」頁在 **`dict_concised_<版本編號>`「文字資料庫」** 按「下載」。不要下載圖片檔、聲音檔。
3. 把兩個 zip 裡的 `.xlsx` 解到下表的資料夾（不要多一層資料夾），使用說明也放進去：

   | | 共用區（建議） | 專案（只給這個專案） |
   |---|---|---|
   | Windows | `%USERPROFILE%\.tts-polyphone\moe\raw\` | `<專案>\.tts-polyphone\moe\raw\` |
   | macOS／Linux | `~/.tts-polyphone/moe/raw/` | `<專案>/.tts-polyphone/moe/raw/` |

   ```text
   ~/.tts-polyphone/moe/
   ├── raw/
   │   ├── dict_revised_<版本編號>.xlsx
   │   ├── dict_revised_<版本編號>_欄位說明.xlsx
   │   ├── dict_concised_<版本編號>.xlsx
   │   ├── reviseddict_10312.pdf
   │   └── conciseddict_10312.pdf
   └── index.json            ← 下一步建出來
   ```

4. 建索引：`uv run --no-project --python 3.12 --with openpyxl python -X utf8 -I -B <skill 資料夾>/scripts/polyphone.py moe-build`
   （不想解壓縮：`$P moe download --from <放 zip 的資料夾> --yes`）。
5. 確認：`$P moe status` 最後一行寫「detect 會用：…；讀音標準 moe-strict 可以用」。

換版、刪除、常見錯誤（放錯位置、多一層資料夾、版本不對、記憶體不夠）的處理，見 skill 的 `references/detect-data.md`。

## 審訂表（選用） {#review}

《國語一字多音審訂表》初稿只給連結，**工具不代為下載**：公告頁沒有載明授權條款，原址也已失效，只能從 [Internet Archive 的保存檔](https://web.archive.org/web/20131008162637/http://www.edu.tw:80/FileUpload/3692-16373/Documents/polyphone10112_1020207updatemail.pdf)取得。
要用的話自己下載，放進 `raw/` 再建索引（加 `--with pymupdf==1.24.14`）；它只供參考、不決定預期讀音，沒有它也能用 `moe-strict`。

## 刪除

刪掉共用區（或專案）的 `moe/` 資料夾即可。移除 skill 或讀音校正都**不會刪**辭典。
