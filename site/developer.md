---
title: 給開發者
description: 公開 repo 的結構、怎麼跑 skill 與讀音校正的測試（不碰真實共用區、不連真的 Azure）、用 make_dist.py 打包出和 Release 相同的 zip，以及網站與去識別掃描。
---

# 給開發者

**這頁幫你做到**：從 repo 跑測試、自己打包出和 Release 相同的 zip。一般使用者不需要這頁。

## repo 結構

```text
tts-polyphone/
├─ README.md、LICENSE、THIRD-PARTY-NOTICES.md
├─ tts-polyphone-v<版號>/              ← skill 最新版（SKILL.md、references/、scripts/、adapters/、data/、LICENSE）
├─ tts-polyphone-proofread-v<版號>/    ← 讀音校正最新版（install.*、uninstall.*、payload/、tests/、README.md、LICENSE）
├─ tools/make_dist.py                  ← 打包工具（只用標準函式庫）
├─ tests/                              ← skill 的測試（核心、字幕、模型下載、Azure、影片）
├─ site/                               ← 這個網站（VitePress）
└─ .github/workflows/pages.yml         ← 建站與部署
```

- 只放**最新版**的目錄。目錄名保留版號，因為打包工具與測試從目錄名讀版號；每次發版 git 會看到一次目錄改名。
- g2pW 模型、教育部資料、測試產生的音檔與影片都**不在** repo 裡。

## 跑測試

全部只用暫存目錄與暫存的 `TTS_POLYPHONE_HOME`，**不碰真實共用區**；Azure 一律用本機的假伺服器（`tests/azure/fake_azure.py`），**不連真的 Azure**。在 repo 根目錄執行，`<版本目錄>` 換成最新版的 skill 目錄：

```bash
python -X utf8 -I -B tests/test_core.py --skill <版本目錄> --tmp <暫存>                  # 核心單元測試（標準函式庫）
python -X utf8 -I -B tests/test_subs.py --skill <版本目錄> --tmp <暫存>                  # 6 種字幕的讀寫（原樣寫回逐位元組相同）
python -X utf8 -I -B tests/test_model.py --skill <版本目錄> --tmp <暫存>                 # model download／check（本機 HTTP 伺服器，不連外網）
python -X utf8 -I -B tests/test_moe.py --skill <版本目錄> --tmp <暫存>                   # moe download／status（本機的假教育部網站，不連外網；建索引那幾項要 uv）
python -X utf8 -I -B tests/test_pace.py --skill <版本目錄>                              # edge-tts 配速層（假 edge_tts，不連網）
python -X utf8 -I -B tests/azure/test_azure.py --skill <版本目錄> --tmp <暫存>           # Azure 金鑰三平台、連線檢查、重試（假伺服器＋假金鑰）
python -X utf8 -I -B tests/azure/test_azure_pace.py --skill <版本目錄>                  # Azure 配速（假伺服器）
bash tests/test-edge-adapter.sh <暫存> [<版本目錄>]                                     # edge-tts 範例流程（假 edge-tts，不連網；要 ffmpeg）
pwsh -NoProfile -File tests/test-azure-keys.ps1 -Skill <版本目錄> -Tmp <暫存>            # Azure 金鑰與腳本的離線行為（PowerShell 5.1 與 7）
```

- `test_core.py` 與 `test-edge-adapter.sh` 不指定 skill 版本目錄時，用 `tests/` 旁邊版號最高的 `tts-polyphone-v<版號>/`。
- `test_core.py` 裡有一項測舊的 7 欄詞表，要用環境變數 `TTS_POLYPHONE_COURSE_LEX` 指定一份舊格式詞表的路徑；沒設或檔案不在時這一項會**略過並印出原因**。
- 影片的測試要先自製素材（自己寫的稿件，用 edge-tts 與 ffmpeg 產生，會連網；產物不進 repo）：

  ```bash
  python -X utf8 -I -B tests/media/make_media_fixture.py --out <素材>
  python -X utf8 -I -B tests/media/test_media.py --skill <版本目錄> --fixture <素材> --tmp <暫存>
  python -X utf8 -I -B tests/media/test_media_fix.py --skill <版本目錄> --fixture <素材> --tmp <暫存>
  ```

- C（每條字幕起點不動）的各項測試各有自己的素材產生器（`tests/media/make_*_fixture.py`）與測試（`test_media_cue.py` 量測語速與每條起點、`test_media_confirmed.py` 確認的讀音、`test_media_tail.py` 尾字檢查、`test_media_span.py`／`test_media_azest.py` Azure 字界、`test_media_valley.py` 能量谷與併片、`test_media_snap.py` 條目起點、`test_media_nonhan.py` 沒有漢字的條目、`test_media_pace.py` 配速），用法寫在各檔開頭。其中有些會連 edge-tts 合成（各檔開頭寫明；有的要加 `--net` 才連網）；Azure 一律用假伺服器。
- 讀音校正的測試在它的版本目錄 `tests/`（`test_units.py`、`test_server.py`、`test_confirmed.py`、`test-install.ps1`、`test-install.sh`，以及瀏覽器測試 `browser_check.mjs`、`alive_check.mjs`、`range_check.mjs`、`confirm_check.mjs`、`upgrade_check.mjs`、`moe_check.mjs`、`nonhan_check.mjs`），用法寫在讀音校正的 `README.md` 與各測試檔開頭。瀏覽器測試要 Playwright 與本機的 Chrome。
- `tests/media/subs/case.*` 是手寫的邊界字幕（6 種格式，內容故意寫成替換字），給字幕格式層的測試用。

### 測試素材 {#test-media}

測試的稿件與字幕都是自己寫的虛構內容（MIT）。合成出來的音檔與影片能不能轉散布沒有評估過，所以 repo 不放，由你用 `make_media_fixture.py` 自己重建。

## 打包

```bash
python -X utf8 -I -B tools/make_dist.py --out-dir <輸出資料夾>      # skill 與讀音校正一起打包（各取版號最高的版本目錄）
python -X utf8 -I -B tools/make_dist.py --only skill               # 只打包 skill（--only tool：只打包讀音校正）
```

| 產出 | 根目錄 | 內容 |
|---|---|---|
| `tts-polyphone-v<版號>.zip`＋`.sha256` | `tts-polyphone/` | skill 版本目錄（不含 `tests/`） |
| `tts-polyphone-proofread-v<版號>-installer.zip`＋`.sha256` | `tts-polyphone-proofread-v<版號>/` | 讀音校正安裝包（不含 `tests/`、`.gitattributes`） |

- 打包前先檢查：版號一致、檔案清單與預期相同、`.cmd` 是 CRLF 而且只有 ASCII、`.ps1` 是 UTF-8 帶 BOM、其他檔 LF、讀音校正只有本機網址、每個檔都已經 `git add`。任何一項不符就 exit 2，**兩個 zip 都不產生**。
- zip 裡 `.sh`／`.command` 與 git 記成可執行的檔是 755，其餘 644；產出後再把 zip 打開逐檔核對一次。
- **和 Release 的 zip 內容相同**：在 repo 的 clone 裡照上面打包，zip 裡每個檔的內容、檔名順序與權限都和 Release 附件相同；但 zip 記錄的是每個檔的修改時間，clone 出來的時間和發版時不同，所以**整個 zip 的 SHA-256 會不一樣**。要核對時，比 zip 裡逐檔的內容（例如解開後比對），不要比整個 zip 的 SHA-256。clone 時加 `-c core.autocrlf=false`，`.cmd` 才會照 `.gitattributes` 是 CRLF、其他檔是 LF。

## 網站

網站原始碼在 `site/`（VitePress 1.6.4＋版型套件 vitepress-portal-layout）。

```bash
cd site
npm ci
PORTAL_BASE=/tts-polyphone/ npm run build       # Git Bash 加 MSYS_NO_PATHCONV=1
npm run deid:repo                               # 去識別掃描（要私有詞表，見下）
```

- 版號、Release tag、附件名與 SHA-256 都只寫在 `site/.vitepress/tp-release.json`；`config.mts` 會檢查 tag 與版號一致，不一致就建站失敗。頁面一律透過元件讀，不手寫版號與網址。
- **去識別掃描**（`site/scripts/deid-scan.mjs`）：內部編號、本機絕對路徑、信箱、權杖、私有詞。私有詞表與允許清單不在 repo 裡，以環境變數 `TTS_DEID_TERMS`／`TTS_DEID_ALLOW` 傳入；沒給就停下（exit 2），不會略過掃描。zip 會在記憶體裡解開再掃。
- 推送到 `main` 後由 `.github/workflows/pages.yml` 建站與部署；外部連結由 lychee 檢查（只警告、不擋部署）。
