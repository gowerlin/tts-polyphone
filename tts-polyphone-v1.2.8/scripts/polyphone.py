#!/usr/bin/env python3
"""polyphone.py —— 中文（台灣華語）TTS 破音字：讀音詞表 → 同音字替換稿／SSML phoneme／試聽清單、字幕還原與檢查、偵測與驗證

核心（只用標準函式庫，不裝套件也能跑）：
  polyphone.py [--lexicon <tsv>] apply [--mode substitute|ssml-sapi|plain] [--status <s,…>] [--engine <引擎[:聲音]>] <稿件.txt> [<輸出>]
      套詞表（原詞長的優先、上下文條件看原文）。stdout 每處一行 `<位置><TAB><原詞><TAB><替換><TAB><讀音>`（位置＝原文第幾個字，從 0 起）。
      substitute（預設）：寫出等長同音字替換稿（送給不收 SSML 的引擎，例 edge-tts）；詞表任一列的「替換」本來就出現在原文 → ERR、不寫檔、exit 1
      ssml-sapi：寫出 zh-TW SSML，命中處包 <phoneme alphabet="sapi" ph="注音">原詞</phoneme>（Azure）；選項 --voice --rate --pitch
                 --sentence-break --lexicon-uri；<輸出> 寫 - 時 SSML 印到 stdout、命中清單改印到 stderr
      plain：不改字，只列命中（第 5 欄是前後文），給沒有讀音控制手段的引擎做試聽清單；有 <輸出> 時寫出原文
      --engine：只用「適用」欄含這個引擎（與聲音）的詞條；不給＝不看「適用」欄
  polyphone.py [--lexicon <tsv>] restore-subs <字幕.srt|.vtt|.ass|.ssa|.sbv|.lrc> <稿件.txt> <替換稿.txt> [--out <檔>] [--encoding <編碼>]
      （舊名 restore-srt）把替換稿產生的字幕每條依序定位，換回原文同位置的字（標籤以外），預設原地改寫、時間戳與標籤不動、編碼與換行照原檔。
      印 `OK 還原 <條數> 條字幕（替換 <字數> 字）`；沒有替換時字幕不動。還原後仍含替換字詞 → BAD、exit 1；找不到的條目印 WARN（stderr）
  polyphone.py [--lexicon <tsv>] check <字幕檔 | 目錄>
      字幕裡出現詞表任一列的「替換」字詞就 FAIL（目錄：查其中的 *.srt *.vtt *.ass *.ssa *.sbv *.lrc，不含子目錄；1.0.0 只查 srt、vtt）。第一行 `CHECK <檔數> <字幕條數> <命中數>`
      （沒有字幕檔時 `CHECK 0 略過`），之後每個命中一行 `BAD <檔名> 第 <n> 條：…`；通過 exit 0、有命中 exit 1
  polyphone.py [--lexicon <tsv>] pls [--status <s,…>] [--engine …] [--out <檔>]
      由詞表產生 Azure 自訂詞典（PLS、alphabet="x-microsoft-sapi"、zh-TW）。有上下文條件、單字、同原詞多讀音的詞條不能全域套用 → 略過並列 WARN
  exit 2：用法錯誤、讀不到檔、詞表格式錯（不等長、regex 寫錯、注音認不得）

進階（選用；要臨時套件，指令見 references/workflow.md、detect-data.md、verify-method.md）：
  polyphone.py moe download [--yes] [--dest <目錄>] [--from <資料夾>] [--no-build] [--json]   教育部辭典（1.2.6；標準函式庫）：
      不加 --yes 只預覽：來源網址、授權與原文連結、出處標示、檔名、大小、放哪裡、不得散布；--yes 才從教育部「國語辭典公眾授權網」下載
      （先讀官方下載頁找目前的檔名；HTTP Range 續傳）→ 核對 zip 結構與必要檔 → 解出 Excel、連同使用說明放到共用區 moe/raw/ → 自動 moe-build。
      --from：自己用瀏覽器下載的檔所在的資料夾（不連網，核對後一樣放好、建索引）。exit 同 model download（0／2／4／6／130）
  polyphone.py moe status [--moe <index.json>] [--json]       有沒有索引、detect 會用哪一份、版本、建立時間、來源（exit 0 有／1 沒有）
  polyphone.py moe-build [--raw <教育部原始資料目錄>] [--out <index.json>]          教育部辭典（與選用的審訂表）→ 本機查詢索引（openpyxl；審訂表 pymupdf）
      預設：專案 <workdir>/moe/raw → index.json；專案沒有 raw/ 時用共用區 moe/raw → 共用區 moe/index.json（1.2.6）
  polyphone.py detect <稿件.txt | 目錄>… [--out <tsv>] [--model <G2PWModel>] [--moe <index.json | none>] [--engine …]
      高風險字的預期讀音分層：教育部辭典 → g2pW → 政策表 override → 詞表讀音；輸出 TSV（每處一列）（g2pw、onnxruntime、torch、transformers）
      模型：--model → 環境變數 TTS_POLYPHONE_G2PW_MODEL → <workdir>/models/G2PWModel → 預設位置 共用區/models/G2PWModel（1.1.1）
      教育部索引：--moe → 專案 <workdir>/moe/index.json → 共用區 moe/index.json（1.2.6；moe download 放這裡）
  polyphone.py model download [--yes] [--dest <目錄>] [--json]   g2pW 模型（1.1.1；標準函式庫）：不加 --yes 只預覽來源、授權、大小、
      放哪裡、磁碟空間；--yes 才下載（HTTP Range 續傳）→ 核對大小與 SHA-256 → 解壓、檢查必要檔 → 放到預設位置。
      exit：0 完成或已存在／預覽；2 用法、磁碟空間不夠、目的地有不完整的東西；4 網路（連不上、逾時、HTTP 錯誤；已下載的保留，再執行會續傳）；
      6 大小／SHA-256／zip 內容不對（暫存檔刪掉）；130 中斷（已下載的保留）
  polyphone.py model check [--model <目錄>] [--json]           模型在哪裡、完不完整（exit 0 完整／1 沒有或不完整）
  polyphone.py crosscheck [--detect <tsv>] [--verify <tsv>] [--baseline <verify.tsv>] [--out <md>]   教育部讀音與 g2pW 對照（標準函式庫）
  polyphone.py verify <detect.tsv> [--engine edge-tts] [--voice] [--rate] … 同音字參考音比對（edge-tts、librosa、ffmpeg）；
      沒有合成轉接的引擎只寫試聽清單（listen-list.md）、exit 0
  polyphone.py report [--detect <tsv>] [--verify <tsv>] [--out <報告目錄>]          依目前政策表重新分類、寫報告（不重新合成）
  工作目錄（--workdir，預設目前目錄下 .tts-polyphone/）放報告、快取、模型、教育部索引；記得加進 .gitignore

現成影片／音檔＋字幕（1.1.0；實作在 scripts/media.py，見 references/existing-media.md）：
  polyphone.py media import <影片或音檔 | 資料夾>… [--subs] [--encoding] [--style] [--audio-stream N]   只要 ffmpeg，不呼叫 TTS
  polyphone.py media voice <影片 | 匯入目錄> [--voice] [--rate]                                        比對 edge-tts 原聲音與語速
  polyphone.py media verify <影片 | 匯入目錄> [--detect <tsv>] [--level auto|L3]                       L1（同一段音→verify）／L3（試聽清單＋影片片段）
  polyphone.py media rate <影片 | 匯入目錄> [--engine edge-tts|azure] [--voice] [--dry-run]                 （1.2.2）量測新聲音的語速、和原片比
                    → 整支引擎語速（存 <匯入目錄>/<檔名>.rate.json；要連網，Azure 會計費；--dry-run 只列要送的字數）
  polyphone.py media fix <影片 | 匯入目錄> --mode a|c [--engine edge-tts|azure] [--voice] [--rate] [--dry-run] [--align cue|segment]
                    [--no-extend] [--narration-only] [--force]   A 修正稿／C 整支重配音（edge-tts 或 Azure；1.2.0 起 Azure 也能做 C）；
                    C 預設每條字幕起點不動、字幕沿用原檔、影片不延長（1.2.2）；輸出只新增到 <媒體所在資料夾>/fixed/
                    [--confirmed <tsv>]（1.2.3）讀音校正確認的讀音：逐處最優先（蓋過詞表、verify、讀音標註檔），media rate 也收
  ffmpeg：TTS_POLYPHONE_FFMPEG（目錄）→ PATH；找不到 exit 2 並印安裝方式

Azure AI Speech（1.2.0；實作在 scripts/azure_tts.py，只用標準函式庫；任何輸出都不含金鑰）：
  polyphone.py azure status|set|remove|check|voices|migrate [--json]
      金鑰存法：Windows DPAPI（與 set-azure-key.ps1 同一個檔）／macOS 鑰匙圈／Linux 權限 600 的檔（沒有加密）；
      讀取順序：環境變數 AZURE_SPEECH_KEY／AZURE_SPEECH_REGION → 共用區 → 互動輸入。set 先檢查連線，通過才存
"""
import argparse, glob, json, os, re, shutil, sys, time
from html import unescape as html_unescape
from xml.sax.saxutils import escape as xml_escape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.normpath(os.path.join(HERE, "..", "data"))
DEFAULT_LEXICON = os.path.join(DATA, "lexicon-starter.tsv")
DEFAULT_POLICY = os.path.join(DATA, "policy-starter.tsv")
DEFAULT_REFS = os.path.join(DATA, "refs.tsv")
DEFAULT_RISK = os.path.join(DATA, "risk-chars.txt")
DEFAULT_STATUS = "confirmed-wrong"
DEFAULT_WORKDIR = ".tts-polyphone"
DEFAULT_VOICE = "zh-TW-HsiaoChenNeural"
MOE_KINDS = ("又音", "語音", "讀音", "或讀")  # 辭典「變體注音」裡算另一讀的類型；「變」是連讀變調，不算
MOE_MAXLEN = 8  # 最長匹配只看 8 字以內的詞條
SUB_TIME = re.compile(r"(?:\d+:)?\d\d:\d\d[,.]\d{3}\s*-->")  # srt（時:分:秒,毫秒）與 vtt（[時:]分:秒.毫秒）
SAPI_SYL = re.compile(r"[ㄅ-ㄩㄪ-ㄭ]+[ˉˊˇˋ˙]?")
HAN1 = re.compile(r"[㐀-鿿豈-﫿\U00020000-\U0003ffff]")

EXACT, CLEAR, MARGIN = 1.0, 6.0, 1.5  # verify 判定門檻：只對 edge-tts zh-TW-HsiaoChenNeural +0% 校準過（--exact／--clear／--margin 可改）
SR = 16000
TONE = {"1": "", "2": "ˊ", "3": "ˇ", "4": "ˋ"}
DETECT_COLS = ["unit", "page", "sent", "pos", "page_pos", "char", "g2pw", "expected", "source", "accept",
               "lex", "lex_status", "lex_char", "lex_reading", "sentence",
               "base", "moe_word", "moe", "moe_review"]
DETECT_COLS_MIN = DETECT_COLS[:15]  # 沒有教育部欄的舊 TSV 也能讀
VERIFY_COLS = ["unit", "page", "sent", "pos", "page_pos", "char", "g2pw", "expected", "lex", "lex_status", "lex_char",
               "applied", "pred", "tier", "best", "other", "dists", "fix_char", "fix_pred", "fix_tier", "fix_best",
               "window", "sentence", "tts"]
# 詞表欄名（表頭以名稱對應；英文別名也可）。沒有表頭名稱可對應時，照舊版 7 欄順序讀
LEX_COLS = {"原詞": "src", "替換": "dst", "讀音": "reading", "上下文條件": "ctx", "適用": "scope", "status": "status",
            "來源": "origin", "備註": "note",
            "src": "src", "dst": "dst", "reading": "reading", "context": "ctx", "scope": "scope", "source": "origin", "note": "note"}
LEX_LEGACY = ["src", "dst", "reading", "ctx", "status", "origin", "note"]


class Bad(Exception):
    """用法或資料錯誤：印 ERR、exit 2"""


def nk(s):
    """自然排序鍵（p2 < p10）"""
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", str(s))]


def parse_ctx(ctx, where):
    """上下文條件 `前=<regex> 後=<regex>` → (before, after)；- 或空白＝不限"""
    before = after = None
    for tok in ctx.split() if ctx not in ("", "-") else []:
        key, _, rx = tok.partition("=")
        try:
            if key in ("前", "before"):
                before = re.compile("(?:%s)$" % rx)
            elif key in ("後", "after"):
                after = re.compile(rx)
            else:
                raise Bad("%s 上下文條件要寫成 前=<regex> 或 後=<regex>：%s" % (where, tok))
        except re.error as e:
            raise Bad("%s 上下文條件 regex 錯誤：%s（%s）" % (where, tok, e))
    return before, after


def table_rows(path, what, with_header=False):
    """TSV（# 註解、第一個非註解列是表頭）→ [(行號, 欄位…)]"""
    try:
        lines = open(path, encoding="utf-8-sig").read().splitlines()
    except OSError as e:
        raise Bad("讀不到%s %s：%s" % (what, path, e))
    out, header = [], None
    for no, ln in enumerate(lines, 1):
        if not ln.strip() or ln.startswith("#"):
            continue
        if header is None:
            header = ln; continue
        out.append((no, ln.split("\t")))
    if header is None:
        raise Bad("%s %s 沒有表頭" % (what, path))
    return (out, header.split("\t")) if with_header else out


def parse_scope(s):
    s = (s or "").strip()
    if s in ("", "-", "*"):
        return ["*"]
    return [x.strip() for x in s.split(",") if x.strip()] or ["*"]


def scope_ok(scope, engine):
    """「適用」是否包含 engine（`引擎` 或 `引擎:聲音`）；engine 為 None＝不看適用欄"""
    if not engine:
        return True
    e_eng, _, e_voice = engine.partition(":")
    for item in scope:
        if item == "*":
            return True
        i_eng, _, i_voice = item.partition(":")
        if i_eng == e_eng and (i_voice in ("", "*") or not e_voice or i_voice == e_voice):
            return True
    return False


CONFIDENCE_ARG = ("high", "medium", "low")
LAYERS = ("builtin", "learned", "custom", "project")  # 越後面越優先
LAYER_NAMES = {"builtin": "固定詞表（skill 內建）", "learned": "累積詞表（共用區，learn 寫）",
               "custom": "自訂詞彙表（共用區，手改）", "project": "專案本地詞表（--lexicon／--policy）"}
STANDARDS = ("common", "moe-strict")
STANDARD = "common"
SKILL_DIR = os.path.normpath(os.path.join(HERE, ".."))

LEX_HEADER = "原詞\t替換\t讀音\t上下文條件\t適用\tstatus\t來源\t備註"
POL_HEADER = "類型\t詞\t字\t上下文條件\t讀音\t來源\t備註"
CUSTOM_LEX_TEMPLATE = """# 自訂詞彙表（tts-polyphone）：你自己維護的讀音詞條。存檔後下一次執行就生效；skill 安裝、更新、重裝都不會改這個檔。
# 優先順序（後面蓋過前面）：固定詞表（skill 內建）→ 累積詞表（learn 寫）→ 本表 → 專案的 --lexicon。
# 同（原詞, 上下文條件）的詞條，本表的會蓋過固定詞表與累積詞表。欄位說明見 skill 的 references/lexicon-format.md。
# 範例（把行首的 # 拿掉就生效；欄位以 TAB 分隔）：
# 行號\t杭號\tㄏㄤˊ ㄏㄠˋ\t-\tedge-tts:zh-TW-HsiaoChenNeural\tconfirmed-wrong\t自己試聽\t程式碼行號
%s
""" % LEX_HEADER
CUSTOM_POL_TEMPLATE = """# 自訂讀音政策表（tts-polyphone）：存檔後下一次執行就生效；skill 安裝、更新、重裝都不會改這個檔。
# 優先順序同自訂詞彙表。欄位說明見 skill 的 references/lexicon-format.md。
# 範例：
# accept\t當作\t當\t-\tㄉㄤ ㄉㄤˋ\t常用讀法\t教育部 ㄉㄤˋ，常用 ㄉㄤ
%s
""" % POL_HEADER


def tts_home():
    """共用區：使用者層、與 skill 安裝位置無關（Claude Code 與 Codex 共用）。TTS_POLYPHONE_HOME 可改"""
    h = os.path.abspath(os.environ.get("TTS_POLYPHONE_HOME") or os.path.join(os.path.expanduser("~"), ".tts-polyphone"))
    if os.path.normcase(h + os.sep).startswith(os.path.normcase(SKILL_DIR + os.sep)) or os.path.normcase(h) == os.path.normcase(SKILL_DIR):
        raise Bad("共用區 %s 在 skill 安裝目錄裡：重裝會被覆蓋。TTS_POLYPHONE_HOME 改到安裝目錄以外" % h)
    return h


def shared_paths():
    h = tts_home()
    return {"learned": (os.path.join(h, "lexicon-learned.tsv"), os.path.join(h, "policy-learned.tsv")),
            "custom": (os.path.join(h, "lexicon-custom.tsv"), os.path.join(h, "policy-custom.tsv"))}


def ensure_custom():
    """第一次用到自訂詞彙表時，建立只有註解範例與表頭的空檔（已存在就不動）"""
    lex, pol = shared_paths()["custom"]
    for path, text in ((lex, CUSTOM_LEX_TEMPLATE), (pol, CUSTOM_POL_TEMPLATE)):
        if not os.path.exists(path):
            write(path, text)


def learned_paths():
    return shared_paths()["learned"]


def load_config(workdir):
    """設定檔：共用區 config.json → 專案 <workdir>/config.json（後者優先；命令列再優先）。鍵：standard、layers"""
    cfg, used = {}, []
    for p in (os.path.join(tts_home(), "config.json"), os.path.join(workdir, "config.json")):
        if os.path.isfile(p):
            try:
                d = json.load(open(p, encoding="utf-8-sig"))
            except (OSError, ValueError) as e:
                raise Bad("設定檔 %s 讀不了：%s" % (p, e))
            if not isinstance(d, dict):
                raise Bad("設定檔 %s 要是 JSON 物件" % p)
            cfg.update({k: v for k, v in d.items() if k in ("standard", "layers")})
            used.append(p)
    return cfg, used


def layer_files(a, kind):
    """→ [(層, 檔)]：kind＝lexicon 或 policy；只回傳存在的層（project 層要有 --lexicon／--policy）"""
    sp = shared_paths() if ("learned" in a.layers or "custom" in a.layers) else {"learned": ("", ""), "custom": ("", "")}
    if "custom" in a.layers:
        ensure_custom()
    k = 0 if kind == "lexicon" else 1
    files = {"builtin": DEFAULT_LEXICON if k == 0 else DEFAULT_POLICY, "learned": sp["learned"][k], "custom": sp["custom"][k],
             "project": a.lexicon if k == 0 else a.policy}
    out = []
    for layer in LAYERS:  # 合併順序固定；--layers 只決定用哪幾層
        if layer not in a.layers:
            continue
        f = files[layer]
        if not f:
            continue
        if layer == "learned" and not os.path.isfile(f):
            continue  # 還沒有累積詞表
        out.append((layer, f))
    return out


def lexicon_rows(a, engine=None):
    """三層詞表合併：同（原詞, 上下文條件）只留最優先的層；比對時原詞長的優先，等長時後面的層優先、同層檔案前面的優先"""
    merged = {}
    for rank, (layer, f) in enumerate(layer_files(a, "lexicon")):
        for r in load_lexicon(f, engine):
            r["layer"], r["rank"] = layer, LAYERS.index(layer)
            merged[(r["src"], r["ctx"])] = r
    rows = list(merged.values())
    rows.sort(key=lambda r: (-len(r["src"]), -r["rank"], r["line"]))
    return rows


def policy_rows(a):
    rows = []
    for layer, f in layer_files(a, "policy"):
        for r in load_policy(f):
            r["layer"], r["rank"] = layer, LAYERS.index(layer)
            rows.append(r)
    rows.sort(key=lambda r: (-len(r["word"]), -r["rank"], r["line"]))
    return rows


def load_lexicon(path, engine=None):
    """回傳詞條 list[dict]，依原詞長度遞減排序（等長維持檔案順序）。engine＝只留「適用」含它的列"""
    rows = []
    body, header = table_rows(path, "詞表", with_header=True)
    names = [LEX_COLS.get(h.strip()) for h in header]
    if "src" not in names:
        names = LEX_LEGACY  # 認不得表頭：照舊版 7 欄順序
    for no, cols in body:
        cols += [""] * (len(names) - len(cols))
        f = {k: c.strip() for k, c in zip(names, cols) if k}
        src, dst = f.get("src", ""), f.get("dst", "")
        where = "%s:%d" % (os.path.basename(path), no)
        if not src or (dst and (len(src) != len(dst) or src == dst)):
            raise Bad("%s 原詞與替換必須等長且不同（替換可空）：%s → %s" % (where, src, dst))
        before, after = parse_ctx(f.get("ctx", ""), where)
        scope = parse_scope(f.get("scope", ""))
        if not scope_ok(scope, engine):
            continue
        rows.append({"src": src, "dst": dst, "reading": f.get("reading", ""), "ctx": f.get("ctx") or "-", "status": f.get("status", ""),
                     "scope": scope, "before": before, "after": after, "line": no, "where": where})
    rows.sort(key=lambda r: -len(r["src"]))
    return rows


def match(rows, text):
    """[(位置, 詞條)]：從左到右掃，同位置原詞長的優先、等長時檔案前面的優先，位置不重疊；上下文一律看原文"""
    hits, i = [], 0
    while i < len(text):
        for r in rows:
            n = len(r["src"])
            if text.startswith(r["src"], i) and (r["before"] is None or r["before"].search(text, 0, i)) \
                    and (r["after"] is None or r["after"].match(text, i + n)):
                hits.append((i, r)); i += n
                break
        else:
            i += 1
    return hits


def substitute(rows, text):
    """回傳 (替換稿, [(位置, 詞條)])；只用有「替換」的列"""
    out = list(text)
    hits = match([r for r in rows if r["dst"]], text)
    for i, r in hits:
        out[i:i + len(r["src"])] = r["dst"]
    return "".join(out), hits


def tokens(rows):
    """check 用的字串：詞表所有列（不分 status）的「替換」→ 原詞"""
    return {r["dst"]: r["src"] for r in rows if r["dst"]}


def found(s, toks):
    """s 裡出現的替換字詞 [(位置, 替換)]；長的優先，被長的蓋住的短詞（第一杭裡的一杭）不重複列"""
    hits, used = [], set()
    for d in sorted(toks, key=len, reverse=True):
        for m in re.finditer(re.escape(d), s):
            span = set(range(m.start(), m.end()))
            if not span <= used:
                hits.append((m.start(), d)); used |= span
    return sorted(hits)


def read(path, **kw):
    try:
        return open(path, encoding="utf-8", newline="", **kw).read()
    except (OSError, UnicodeDecodeError) as e:
        raise Bad("讀不到 %s：%s" % (path, e))


def write(path, text):
    tmp = path + ".tmp"
    try:
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, exist_ok=True)
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError as e:
        raise Bad("寫不了 %s：%s" % (path, e))


def cues(lines):
    """srt／vtt 行（不含換行字元）→ [(序號, [行索引…])]：時間戳行之後到空行為止是字幕文字"""
    out, idx, cur, prev = [], 0, None, ""
    for k, ln in enumerate(lines):
        s = ln.strip().lstrip("\ufeff")
        if SUB_TIME.search(s):
            idx += 1
            cur = (prev if prev.isdigit() else str(idx), [])
            out.append(cur)
        elif not s:
            cur = None
        elif cur is not None:
            cur[1].append(k)
        prev = s
    return out


# ── 字幕格式層（1.1.0）：SRT／VTT／ASS／SSA／SBV／LRC 讀進成同一種條目，寫回只改時間欄位與標籤以外的字 ──
# 條目（SubCue）：序號 no、起秒 start、迄秒 end（LRC 由下一行推得：end_est）、文字 text、原檔位置 ref。
# 每條的文字拆成「片段」：text（看得到的字）、ent（實體，例 &amp;）、tag（標籤、VTT <rt> 的內容、ASS {…}）、brk（ASS \N）、hsp（ASS \h）；
# 寫回時只換有改過的片段與時間，其他位元組（換行、BOM、樣式、註解、標籤）原樣保留。編碼：UTF-8／UTF-8 BOM／UTF-16（看 BOM）自動，
# 其他（Big5、cp950…）要 --encoding；沒有 BOM 又不是 UTF-8 → 明確失敗、不猜。

SUB_FORMATS = ("srt", "vtt", "ass", "ssa", "sbv", "lrc")
SUB_EXTS = tuple("." + x for x in SUB_FORMATS)
SUB_ENC_HINT = "例 --encoding big5 或 cp950"
_T_SRT = r"(\d+):(\d\d):(\d\d)([,.])(\d{1,3})"
_T_VTT = r"(?:(\d+):)?(\d\d):(\d\d)\.(\d{3})"
SRT_LINE = re.compile(r"^(\s*)(%s)(\s*-->\s*)(%s)" % (_T_SRT, _T_SRT))
VTT_LINE = re.compile(r"^(\s*)(%s)(\s*-->\s*)(%s)" % (_T_VTT, _T_VTT))
SBV_LINE = re.compile(r"^(\s*)(\d+:\d\d:\d\d\.\d{1,3})(,)(\d+:\d\d:\d\d\.\d{1,3})\s*$")
LRC_TAG = re.compile(r"\s*\[([^\]\[]*)\]")
LRC_TIME = re.compile(r"^\s*(\d+):(\d{1,2})(?:[.:](\d{1,3}))?\s*$")
ASS_TIME = re.compile(r"^(\d+):(\d\d):(\d\d)[.:](\d{1,3})$")
SRT_TOKEN = re.compile(r"<[^<>\n]*>|\{\\[^{}]*\}")
VTT_TOKEN = re.compile(r"<[^<>\n]*>|&(?:[A-Za-z][A-Za-z0-9]*|#[0-9]+|#[xX][0-9A-Fa-f]+);")
ASS_TOKEN = re.compile(r"\{[^{}]*\}|\\[Nnh]")
SBV_TOKEN = re.compile(r"(?!x)x")  # SBV 沒有標籤
LRC_TOKEN = re.compile(r"<\d+:\d{1,2}(?:[.:]\d{1,3})?>")  # 增強型 LRC 的字級時間
ASS_DEFAULT_FORMAT = {"ass": "Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                      "ssa": "Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"}


class SubPiece:
    """字幕檔某一行裡的一段：kind＝text／ent／tag／brk／hsp／time；raw＝現在要寫出的原始字串，orig＝讀進來時的字串"""
    __slots__ = ("line", "a", "b", "kind", "raw", "orig", "plain", "fmt")

    def __init__(self, line, a, b, kind, raw, plain, fmt=None):
        self.line, self.a, self.b, self.kind, self.raw, self.orig, self.plain, self.fmt = line, a, b, kind, raw, raw, plain, fmt


class SubCue:
    """一條字幕：no＝原檔序號、start／end＝秒（end 可為 None）、end_est＝迄由下一條推得（LRC）、ref＝原檔位置、
    vlines＝畫面上的行（每行是片段 list）、tstart／tend＝時間欄位的片段（LRC 沒有 tend）、style／layer＝ASS"""
    __slots__ = ("no", "start", "end", "end_est", "ref", "vlines", "tstart", "tend", "style", "layer", "order")

    def __init__(self, no, start, end, ref, vlines, tstart, tend=None, style="", layer="", end_est=False, order=0):
        self.no, self.start, self.end, self.ref, self.vlines, self.tstart, self.tend = no, start, end, ref, vlines, tstart, tend
        self.style, self.layer, self.end_est, self.order = style, layer, end_est, order

    @property
    def lines(self):
        return [sub_plain(vl) for vl in self.vlines]

    @property
    def text(self):
        return join_lines(self.lines)


class SubDoc:
    """讀進來的字幕檔：fmt、enc（編碼）、bom、lines／eols（每行內容與原本的換行字元）、cues（依時間排序）、offset（LRC，毫秒）"""

    def __init__(self, path, fmt, enc, bom, text):
        parts = re.split(r"(\r\n|\r|\n)", text)
        self.path, self.fmt, self.enc, self.bom = path, fmt, enc, bom
        self.lines, self.eols = parts[0::2], parts[1::2] + [""]
        self.cues, self.pieces, self.offset, self.wrap = [], {}, 0, 0

    def add(self, piece):
        self.pieces.setdefault(piece.line, []).append(piece)
        return piece

    def text_out(self):
        out = []
        for k, (ln, eol) in enumerate(zip(self.lines, self.eols)):
            ps = [p for p in self.pieces.get(k, ()) if p.raw != p.orig]
            if ps:
                buf, at = [], 0
                for p in sorted(ps, key=lambda p: p.a):
                    buf.append(ln[at:p.a]); buf.append(p.raw); at = p.b
                buf.append(ln[at:])
                ln = "".join(buf)
            out.append(ln + eol)
        return "".join(out)

    def dump(self):
        """→ bytes：沒改過的檔逐位元組與原檔相同"""
        try:
            return self.bom + self.text_out().encode(self.enc)
        except UnicodeEncodeError as e:
            raise Bad("%s 寫回時有字不能用原編碼 %s 表示：%s" % (self.path, self.enc, e))

    def save(self, path=None):
        path = path or self.path
        tmp = path + ".tmp"
        try:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            with open(tmp, "wb") as f:
                f.write(self.dump())
            os.replace(tmp, path)
        except OSError as e:
            raise Bad("寫不了 %s：%s" % (path, e))


def join_lines(lines):
    """畫面上的多行 → 一段文字：中文直接接；前後都是英數字時補一個空白"""
    out = ""
    for s in lines:
        s = s.strip()
        if not s:
            continue
        if out and re.match(r"[0-9A-Za-z]", s[0]) and re.match(r"[0-9A-Za-z]", out[-1]):
            out += " "
        out += s
    return out


def sub_plain(vl, norm=True):
    """一行片段的看得到的字；norm＝不換行空白當空白、去掉 LRM／RLM（比對用）"""
    s = "".join(p.plain for p in vl).replace("\xa0", " ")  # 等長：不換行空白當空白
    if not norm:
        return s
    return s.replace("\u200e", "").replace("\u200f", "")


def sub_decode(raw, path, encoding=None):
    """bytes → (文字, 編碼, BOM)：UTF-8 BOM、UTF-16 BOM 自動；沒有 BOM 時是 UTF-8 才收，否則要 --encoding"""
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if raw.startswith(bom):
            try:
                return raw[len(bom):].decode(enc), enc, bom
            except UnicodeDecodeError as e:
                raise Bad("%s 有 %s 的 BOM 但內容解不開：%s" % (path, enc, e))
    if encoding:
        try:
            return raw.decode(encoding), encoding, b""
        except LookupError:
            raise Bad("不認得的編碼 --encoding %s" % encoding)
        except UnicodeDecodeError as e:
            raise Bad("%s 不是 %s 編碼：%s" % (path, encoding, e))
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or "\x00" in text:
        raise Bad("%s 不是 UTF-8，也沒有 UTF-8／UTF-16 的 BOM：不猜編碼，請用 --encoding 指定（%s）" % (path, SUB_ENC_HINT))
    return text, "utf-8", b""


def sub_sniff(path, text):
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if ext in SUB_FORMATS:
        return ext
    head = text.lstrip("\ufeff")[:2000]
    if head.startswith("WEBVTT"):
        return "vtt"
    if re.search(r"^\[Script Info\]", head, re.M):
        return "ssa" if re.search(r"^ScriptType:\s*v4\.00\s*$", head, re.M | re.I) else "ass"
    for ln in head.splitlines():
        if SRT_LINE.match(ln):
            return "srt"
        if SBV_LINE.match(ln):
            return "sbv"
        if LRC_TAG.match(ln.strip()) and LRC_TIME.match(LRC_TAG.match(ln.strip()).group(1)):
            return "lrc"
    raise Bad("認不出 %s 的字幕格式（支援 %s）" % (path, "、".join(SUB_FORMATS)))


def sub_load(path, encoding=None, fmt=None):
    """字幕檔 → SubDoc（cues 依時間排序；同時間依原檔順序）"""
    try:
        raw = open(path, "rb").read()
    except OSError as e:
        raise Bad("讀不到 %s：%s" % (path, e))
    text, enc, bom = sub_decode(raw, path, encoding)
    fmt = fmt or sub_sniff(path, text)
    doc = SubDoc(path, fmt, enc, bom, text)
    {"srt": _parse_srt, "vtt": _parse_vtt, "ass": _parse_ass, "ssa": _parse_ass, "sbv": _parse_sbv, "lrc": _parse_lrc}[fmt](doc)
    for k, c in enumerate(doc.cues):
        c.order = k
    doc.cues.sort(key=lambda c: (c.start, c.order))
    return doc


def _nobom(L, k):
    """第 k 行去掉開頭的 U+FEFF（BOM 被當成字元讀進來時）→ (字串, 位移)"""
    s = L[k]
    return (s[1:], 1) if k == 0 and s.startswith("\ufeff") else (s, 0)


def _pieces(doc, k, a, s, token, kinds):
    """一行裡從第 a 欄起的字串 s → 片段 list；token＝標籤的 regex；kinds(match) → (kind, plain)"""
    out, at = [], 0
    for m in token.finditer(s):
        if m.start() > at:
            out.append(doc.add(SubPiece(k, a + at, a + m.start(), "text", s[at:m.start()], s[at:m.start()])))
        kind, plain = kinds(m.group(0))
        out.append(doc.add(SubPiece(k, a + m.start(), a + m.end(), kind, m.group(0), plain)))
        at = m.end()
    if at < len(s):
        out.append(doc.add(SubPiece(k, a + at, a + len(s), "text", s[at:], s[at:])))
    return out


def _tag(_):
    return "tag", ""


def _time_piece(doc, k, m, g, fmt):
    return doc.add(SubPiece(k, m.start(g), m.end(g), "time", m.group(g), "", fmt))


def _srt_sec(s):
    h, mi, se, _, ms = re.fullmatch(_T_SRT, s).groups()
    return int(h) * 3600 + int(mi) * 60 + int(se) + int(ms.ljust(3, "0")) / 1000.0


def _vtt_sec(s):
    h, mi, se, ms = re.fullmatch(_T_VTT, s).groups()
    return int(h or 0) * 3600 + int(mi) * 60 + int(se) + int(ms) / 1000.0


def _block_text(doc, ks, token, kinds):
    return [_pieces(doc, k, 0, doc.lines[k], token, kinds) for k in ks]


def _parse_srt(doc):
    L, n, k = doc.lines, 0, 0
    while k < len(L):
        s, off = _nobom(L, k)
        m = SRT_LINE.match(s)
        if not m:
            k += 1; continue
        prev = L[k - 1].strip().lstrip("\ufeff") if k else ""
        n += 1
        no = prev if prev.isdigit() else str(n)
        t0 = doc.add(SubPiece(k, m.start(2) + off, m.end(2) + off, "time", m.group(2), "", "srt"))
        t1 = doc.add(SubPiece(k, m.start(9) + off, m.end(9) + off, "time", m.group(9), "", "srt"))
        ks, j = [], k + 1
        while j < len(L) and L[j].strip():
            if SRT_LINE.match(L[j]):
                break
            ks.append(j); j += 1
        doc.cues.append(SubCue(no, _srt_sec(m.group(2)), _srt_sec(m.group(9)), "第 %d 行" % (k + 1), _block_text(doc, ks, SRT_TOKEN, _tag), t0, t1))
        k = j


def _vtt_kind(tok):
    return ("tag", "") if tok.startswith("<") else ("ent", html_unescape(tok))


def _vtt_drop_rt(vls):
    """<ruby>…<rt>注音</rt></ruby>：<rt> 裡的字不算字幕文字（可能正是注音），改成標籤、原樣保留"""
    rt = False
    for vl in vls:
        for p in vl:
            if p.kind == "tag":
                name = re.match(r"</?([A-Za-z]+)", p.orig)
                if name and name.group(1).lower() == "rt":
                    rt = not p.orig.startswith("</")
            elif rt:
                p.kind, p.plain = "tag", ""


def _parse_vtt(doc):
    L = doc.lines
    blocks, cur = [], []
    for k, ln in enumerate(L):
        if ln.strip():
            cur.append(k)
        elif cur:
            blocks.append(cur); cur = []
    if cur:
        blocks.append(cur)
    n = 0
    for b in blocks:
        first = _nobom(L, b[0])[0]
        if first.startswith("WEBVTT") or re.match(r"(NOTE|STYLE|REGION)(\s|$)", first):
            continue
        tk = next((i for i in b[:2] if "-->" in L[i]), None)
        if tk is None:
            continue
        m = VTT_LINE.match(L[tk])
        if not m:
            continue
        n += 1
        no = L[b[0]].strip() if tk != b[0] else str(n)
        t0 = _time_piece(doc, tk, m, 2, "vtt")
        t1 = _time_piece(doc, tk, m, 8, "vtt")
        vls = [_pieces(doc, k, 0, L[k], VTT_TOKEN, _vtt_kind) for k in b[b.index(tk) + 1:]]
        _vtt_drop_rt(vls)
        doc.cues.append(SubCue(no, _vtt_sec(m.group(2)), _vtt_sec(m.group(8)), "第 %d 行" % (tk + 1), vls, t0, t1))


def _ass_sec(s):
    """H:MM:SS.cc（ASS／SSA，百分之一秒）或 H:MM:SS.mmm（SBV）→ 秒"""
    m = ASS_TIME.match(s.strip())
    if not m:
        raise ValueError(s)
    h, mi, se, frac = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(se) + int(frac) / (10 ** len(frac))


def _ass_kinds(doc):
    def kinds(tok):
        if tok == "\\N" or (tok == "\\n" and doc.wrap == 2):
            return "brk", "\n"
        if tok == "\\h":
            return "hsp", " "
        return "tag", ""
    return kinds


def _parse_ass(doc):
    L, sect, fields, ev = doc.lines, "", None, 0
    for k, ln in enumerate(L):
        s, _ = _nobom(L, k)
        st = s.strip()
        if st.startswith("[") and st.endswith("]"):
            sect = st.lower(); continue
        if sect == "[script info]":
            m = re.match(r"WrapStyle\s*:\s*(\d+)", st, re.I)
            if m:
                doc.wrap = int(m.group(1))
            continue
        if sect != "[events]":
            continue
        m = re.match(r"(\s*)([A-Za-z]+)(\s*):(.*)$", s)
        if not m:
            continue
        kind, rest_at = m.group(2).lower(), m.start(4) + (len(ln) - len(s))
        if kind == "format":
            fields = [x.strip().lower() for x in m.group(4).split(",")]
            continue
        if kind != "dialogue":
            continue  # Comment: 等：不是字幕
        ev += 1
        names = fields or [x.strip().lower() for x in ASS_DEFAULT_FORMAT[doc.fmt].split(",")]
        if "text" not in names or "start" not in names or "end" not in names:
            raise Bad("%s 第 %d 行：[Events] 的 Format 要有 Start、End、Text" % (doc.path, k + 1))
        rest = ln[rest_at:]
        spans, at = [], 0
        for i in range(len(names) - 1):
            j = rest.find(",", at)
            if j < 0:
                break
            spans.append((at, j)); at = j + 1
        if len(spans) != len(names) - 1:
            continue  # 欄數不夠：不是合法的事件，原樣保留
        spans.append((at, len(rest)))
        val = {nm: rest[a:b] for nm, (a, b) in zip(names, spans)}
        tp = []
        for nm in ("start", "end"):
            a, b = spans[names.index(nm)]
            raw = rest[a:b]
            lead = len(raw) - len(raw.lstrip())
            tok = raw.strip()
            tp.append(doc.add(SubPiece(k, rest_at + a + lead, rest_at + a + lead + len(tok), "time", tok, "", "ass")))
        try:
            t0, t1 = _ass_sec(val["start"]), _ass_sec(val["end"])
        except ValueError:
            raise Bad("%s 第 %d 行：時間格式認不得（要 H:MM:SS.cc）" % (doc.path, k + 1))
        a, b = spans[-1]
        pcs = _pieces(doc, k, rest_at + a, rest[a:b], ASS_TOKEN, _ass_kinds(doc))
        vls, cur = [], []
        for p in pcs:
            if p.kind == "brk":
                vls.append(cur); cur = []
            else:
                cur.append(p)
        vls.append(cur)
        doc.cues.append(SubCue(str(ev), t0, t1, "第 %d 行（事件 %d）" % (k + 1, ev), vls, tp[0], tp[1],
                               style=val.get("style", "").strip(), layer=val.get("layer", val.get("marked", "")).strip()))


def _parse_sbv(doc):
    L, n, k = doc.lines, 0, 0
    while k < len(L):
        s, off = _nobom(L, k)
        m = SBV_LINE.match(s)
        if not m:
            k += 1; continue
        n += 1
        t0 = doc.add(SubPiece(k, m.start(2) + off, m.end(2) + off, "time", m.group(2), "", "sbv"))
        t1 = doc.add(SubPiece(k, m.start(4) + off, m.end(4) + off, "time", m.group(4), "", "sbv"))
        ks, j = [], k + 1
        while j < len(L) and L[j].strip():
            ks.append(j); j += 1
        doc.cues.append(SubCue(str(n), _ass_sec(m.group(2)), _ass_sec(m.group(4)), "第 %d 行" % (k + 1), _block_text(doc, ks, SBV_TOKEN, _tag), t0, t1))
        k = j


def _lrc_sec(s):
    m = LRC_TIME.match(s)
    mi, se, frac = m.groups()
    return int(mi) * 60 + int(se) + (int(frac) / (10 ** len(frac)) if frac else 0.0)


def _parse_lrc(doc):
    L, events = doc.lines, []
    for k in range(len(L)):
        m = re.match(r"\s*\[offset\s*:\s*([+-]?\d+)\s*\]", _nobom(L, k)[0], re.I)
        if m:
            doc.offset = int(m.group(1))
    for k in range(len(L)):
        s, off = _nobom(L, k)
        at, times = 0, []
        while True:
            m = LRC_TAG.match(s, at)
            if not m:
                break
            if LRC_TIME.match(m.group(1)):
                times.append(doc.add(SubPiece(k, off + m.start(1), off + m.end(1), "time", m.group(1), "", "lrc")))
            elif not times:
                times = None  # 中繼標籤行（[ti:] [ar:] [offset:] …）
                break
            at = m.end()
        if not times:
            continue
        vl = _pieces(doc, k, off + at, s[at:], LRC_TOKEN, _tag)
        for tp in times:
            events.append((_lrc_sec(tp.raw) - doc.offset / 1000.0, k, tp, vl))
    events.sort(key=lambda e: (e[0], e[1]))
    n = 0
    for i, (t, k, tp, vl) in enumerate(events):
        if not sub_plain(vl).strip():
            continue  # 只有時間沒有文字：上一行的結束
        n += 1
        end = events[i + 1][0] if i + 1 < len(events) else None
        doc.cues.append(SubCue(str(n), t, end, "第 %d 行" % (k + 1), [vl], tp, None, end_est=True))


def sub_fmt_time(t, piece):
    """秒 → 原時間欄位的寫法（位數、分隔符號照原樣）"""
    t = max(0.0, t)
    old, fmt = piece.orig, piece.fmt
    if fmt == "srt":
        sep = "," if "," in old else "."
        ms = int(round(t * 1000))
        hw = len(old.split(":")[0])
        return "%0*d:%02d:%02d%s%03d" % (hw, ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, sep, ms % 1000)
    if fmt == "vtt":
        ms = int(round(t * 1000))
        if old.count(":") == 1 and ms < 3600000:
            return "%02d:%02d.%03d" % (ms // 60000, ms // 1000 % 60, ms % 1000)
        return "%02d:%02d:%02d.%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
    if fmt in ("ass", "sbv"):
        frac = len(old.rsplit(".", 1)[-1]) if "." in old else 2
        u = 10 ** frac
        v = int(round(t * u))
        return "%d:%02d:%02d.%0*d" % (v // (3600 * u), v // (60 * u) % 60, v // u % 60, frac, v % u)
    if fmt == "lrc":
        m = re.match(r"\s*(\d+):(\d{1,2})(?:([.:])(\d{1,3}))?", old)
        frac = len(m.group(4)) if m.group(4) else 0
        u = 10 ** frac
        v = int(round(t * u))
        mw = len(m.group(1))
        s = "%0*d:%02d" % (mw, v // (60 * u), v // u % 60)
        return s + ("%s%0*d" % (m.group(3), frac, v % u) if frac else "")
    raise Bad("不認得的時間欄位格式 %s" % fmt)


def sub_set_time(doc, cue, start=None, end=None):
    """只改時間欄位（其他位元組不動）；LRC 沒有迄欄位，只改起；offset 照原樣保留（寫回的標記＝實際時間＋offset）"""
    if start is not None:
        cue.tstart.raw = sub_fmt_time(start + doc.offset / 1000.0 if doc.fmt == "lrc" else start, cue.tstart)
        cue.start = start
    if end is not None and cue.tend is not None:
        cue.tend.raw = sub_fmt_time(end, cue.tend)
        cue.end = end


def sub_set_line(doc, vl, new):
    """畫面上一行的文字換成等長的 new（標籤原樣；實體依需要重新編碼）"""
    at = 0
    for p in vl:
        n = len(p.plain)
        if not n:
            continue
        seg = new[at:at + n]; at += n
        if seg == p.plain.replace("\xa0", " "):
            continue
        if p.kind == "text":
            p.raw = seg
        elif p.kind == "ent":
            p.raw = xml_escape(seg)
        else:
            continue  # brk／hsp：不是可改的字
        p.plain = seg


def sub_unique_lines(doc):
    """全部條目畫面上的行，依時間順序、每一行只出現一次（LRC 一行多時間共用同一行文字）"""
    seen, out = set(), []
    for c in doc.cues:
        for vl in c.vlines:
            if id(vl) in seen:
                continue
            seen.add(id(vl)); out.append((c, vl))
    return out


def sub_files(target):
    """字幕檔或目錄（不含子目錄）→ 字幕檔 list"""
    if os.path.isdir(target):
        return sorted(f for f in glob.glob(os.path.join(target, "*")) if f.lower().endswith(SUB_EXTS) and os.path.isfile(f))
    if os.path.isfile(target):
        return [target]
    raise Bad("找不到 %s" % target)


# ── 讀音（注音）→ Azure sapi ──

def sapi_ph(reading, src, where):
    """詞表讀音（音節以空白分隔、輕聲 ˙ 在前）→ Azure zh-TW sapi 注音（輕聲 ˙ 在音節後、音節以空白分隔）"""
    syl = reading.split()
    if not syl:
        raise Bad("%s「%s」沒有讀音，不能產 SSML phoneme" % (where, src))
    out = []
    for s in syl:
        if s.startswith("˙"):
            s = s[1:] + "˙"
        if not SAPI_SYL.fullmatch(s):
            raise Bad("%s「%s」的讀音有認不得的注音音節：%s" % (where, src, s))
        out.append(s)
    n_han = len(HAN1.findall(src))
    if n_han and len(out) != n_han:
        raise Bad("%s「%s」有 %d 個漢字、讀音有 %d 個音節：%s" % (where, src, n_han, len(out), reading))
    return " ".join(out)


def ssml_doc(text, hits, a):
    """命中處包 phoneme、其餘 XML 跳脫；可選 prosody、句末 break、lexicon"""
    parts, at = [], 0
    brk = '<break time="%s"/>' % a.sentence_break if a.sentence_break else ""

    def plain(s):
        s = xml_escape(s)
        return re.sub(r"([。！？])", r"\1" + brk, s) if brk else s
    for i, r in hits:
        parts.append(plain(text[at:i]))
        parts.append('<phoneme alphabet="sapi" ph="%s">%s</phoneme>' % (sapi_ph(r["reading"], r["src"], r["where"]), xml_escape(r["src"])))
        at = i + len(r["src"])
    parts.append(plain(text[at:]))
    body = "".join(parts).rstrip("\r\n")
    pro = []
    if a.rate:
        pro.append('rate="%s"' % xml_escape(a.rate, {'"': "&quot;"}))
    if a.pitch:
        pro.append('pitch="%s"' % xml_escape(a.pitch, {'"': "&quot;"}))
    if pro:
        body = "<prosody %s>%s</prosody>" % (" ".join(pro), body)
    lex = '<lexicon uri="%s"/>' % xml_escape(a.lexicon_uri, {'"': "&quot;"}) if a.lexicon_uri else ""
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW">'
            '<voice name="%s">%s%s</voice></speak>\n' % (xml_escape(a.voice, {'"': "&quot;"}), lex, body))


def cmd_apply(a):
    rows = lexicon_rows(a, a.engine)
    want = {s.strip() for s in a.status.split(",") if s.strip()}
    text = read(a.txt)
    use = [r for r in rows if r["status"] in want]
    a._want = want
    if a.mode == "substitute":
        if not a.out:
            raise Bad("substitute 要給輸出的替換稿路徑")
        clash = sorted({d for d in tokens(rows) if d in text})
        if clash:
            print("ERR 原文已含詞表的替換字詞（還原與 check 會分不出來；改詞表的替換字）：%s" % "、".join(clash))
            return 1
        tts, hits = substitute(use, text)
        if a.readings:
            for i, r in hits:
                print("%d\t%s\t%s\t%s" % (i, r["src"], r["dst"], r["reading"]))
            tts = apply_readings_substitute(a, text, tts, rows)
            write(a.out, tts)
            return 0
        write(a.out, tts)
        for i, r in hits:
            print("%d\t%s\t%s\t%s" % (i, r["src"], r["dst"], r["reading"]))
        return 0
    hits = match([r for r in use if r["reading"]], text)
    ai = []
    if a.readings:  # 詞表命中優先；其餘 AI 標註的位置逐字處理
        use_ai, _ = readings_plan(a, text, rows, hits)
        ai = [(i, {"src": x["字"], "dst": "", "reading": x["reading"], "where": "標註檔位置 %d" % i, "ai": True}) for i, x in use_ai]
        hits = sorted(hits + ai, key=lambda h: h[0])
    if a.mode == "ssml-sapi":
        if not a.out:
            raise Bad("ssml-sapi 要給輸出的 SSML 路徑（- ＝印到 stdout）")
        doc = ssml_doc(text, hits, a)
        log = sys.stderr if a.out == "-" else sys.stdout
        if a.out == "-":
            sys.stdout.write(doc)
        else:
            write(a.out, doc)
        for i, r in hits:
            print("%d\t%s\t-\t%s%s" % (i, r["src"], r["reading"], "\tai" if r.get("ai") else ""), file=log)
        return 0
    if a.out:  # plain
        write(a.out, text)
    for i, r in hits:
        ctx = (text[max(0, i - 10):i] + "【" + r["src"] + "】" + text[i + len(r["src"]):i + len(r["src"]) + 10]).replace("\n", " ")
        print("%d\t%s\t-\t%s\t%s" % (i, r["src"], r["reading"], ctx))
    return 0


def cmd_restore(a):
    rows = lexicon_rows(a)
    orig, tts = read(a.txt), read(a.tts)
    if len(orig) != len(tts):
        raise Bad("%s 與 %s 字數不同（%d ≠ %d）：不是同一份稿件，或不是等長替換" % (a.txt, a.tts, len(orig), len(tts)))
    diff = [i for i, (x, y) in enumerate(zip(orig, tts)) if x != y]
    out = a.out or a.subs
    doc = sub_load(a.subs, a.encoding)  # 5 種格式；編碼與換行照原檔
    if not diff:
        if out != a.subs:
            doc.save(out)
        print("OK 沒有替換，字幕不動"); return 0
    cur, done, lost = 0, 0, []
    for cue, vl in sub_unique_lines(doc):  # 每一行畫面上的字（標籤以外）依序在替換稿裡定位，換回原文同位置的字
        s = sub_plain(vl)
        if not HAN1.search(s):
            continue  # 沒有漢字的行（雙語字幕的英文行）：不會有替換字，原樣保留
        if len(s) != len(sub_plain(vl, norm=False)):
            if found(s, tokens(rows)):
                print("WARN 第 %s 條含 LRM／RLM 控制字元，不自動還原：%s" % (cue.no, s[:40]), file=sys.stderr)
            continue
        i = tts.find(s, cur)
        if i < 0:
            i = tts.find(s)
        if i < 0:
            j = orig.find(s, cur)  # 已經是原文（重跑還原）
            if j < 0:
                lost.append((cue.no, s))
            else:
                cur = j + len(s)
            continue
        new = orig[i:i + len(s)]
        if new != s:
            sub_set_line(doc, vl, new); done += 1
        cur = i + len(s)
    doc.save(out)
    left = [(c.no, d) for c in doc.cues for _, d in found(c.text, tokens(rows))]
    for no, s in lost:
        print("WARN 第 %s 條在替換稿中找不到（未還原）：%s" % (no, s[:40]), file=sys.stderr)
    if left:
        for no, d in left:
            print("BAD 第 %s 條還原後仍含替換字詞「%s」" % (no, d))
        return 1
    print("OK 還原 %d 條字幕（替換 %d 字）" % (done, len(diff)))
    return 0


def cmd_check(a):
    rows = lexicon_rows(a)
    files = sub_files(a.target)  # 1.1.0：目錄裡的 *.srt *.vtt *.ass *.ssa *.sbv *.lrc（1.0.0 只查 srt、vtt）
    if not files:
        print("CHECK 0 略過（沒有字幕檔）"); return 0
    toks, n, bad = tokens(rows), 0, []
    for f in files:
        for c in sub_load(f, a.encoding).cues:
            n += 1
            no, s = c.no, c.text
            for j, d in found(s, toks):
                bad.append("BAD %s 第 %s 條：「%s」（原詞「%s」）…%s…" % (os.path.basename(f), no, d, toks[d], s[max(0, j - 8):j + len(d) + 8]))
    print("CHECK %d %d %d" % (len(files), n, len(bad)))
    for b in bad:
        print(b)
    return 1 if bad else 0


def cmd_pls(a):
    rows = lexicon_rows(a, a.engine)
    want = {s.strip() for s in a.status.split(",") if s.strip()}
    use = [r for r in rows if r["status"] in want and r["reading"]]
    by = {}
    for r in sorted(use, key=lambda r: r["line"]):
        by.setdefault(r["src"], []).append(r)
    lex, warn = [], []
    for src, rs in by.items():
        if any(r["ctx"] != "-" for r in rs):
            warn.append("WARN %s「%s」有上下文條件：詞典會全域套用，略過（用 apply --mode ssml-sapi）" % (rs[0]["where"], src)); continue
        if len(HAN1.findall(src)) < 2:
            warn.append("WARN %s「%s」是單字：全域套用會唸錯其他用法，略過" % (rs[0]["where"], src)); continue
        phs = {sapi_ph(r["reading"], src, r["where"]) for r in rs}
        if len(phs) > 1:
            warn.append("WARN %s「%s」有 %d 種讀音：詞典只能一種，略過" % (rs[0]["where"], src, len(phs))); continue
        lex.append((src, phs.pop()))
    doc = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<lexicon version="1.0" xmlns="http://www.w3.org/2005/01/pronunciation-lexicon"'
           ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
           ' xsi:schemaLocation="http://www.w3.org/2005/01/pronunciation-lexicon http://www.w3.org/TR/2007/CR-pronunciation-lexicon-20071212/pls.xsd"'
           ' alphabet="x-microsoft-sapi" xml:lang="zh-TW">']
    for src, ph in lex:
        doc.append("  <lexeme><grapheme>%s</grapheme><phoneme>%s</phoneme></lexeme>" % (xml_escape(src), ph))
    doc.append("</lexicon>")
    text = "\n".join(doc) + "\n"
    if a.out:
        write(a.out, text)
    else:
        sys.stdout.write(text)
    for w in warn:
        print(w, file=sys.stderr)
    size = len(text.encode("utf-8"))
    print("OK PLS %d 個詞（略過 %d）、%d bytes%s" % (len(lex), len(warn), size,
                                               "；超過 100 KB 要拆成多個檔" if size > 100 * 1024 else ""), file=sys.stderr)
    return 0


def srt_time(t):
    ms = int(round(t * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def cmd_subs(a):
    """原文 → 依字數比例分配時間的 srt（給不回字幕的引擎：Azure REST、piper）；時間是估計值"""
    text = read(a.txt).strip()
    if a.duration <= 0:
        raise Bad("--duration 要是音訊秒數（> 0）")
    parts, cur = [], ""
    for ch in text:
        cur += ch
        if ch in "。！？；\n" or (ch in "，、：" and len(cur) >= a.max_chars) or len(cur) >= a.max_chars * 2:
            if cur.strip():
                parts.append(cur.strip())
            cur = ""
    if cur.strip():
        parts.append(cur.strip())
    w = [max(1, len(re.sub(r"\s", "", x))) for x in parts]
    tot, at, out = sum(w), 0.0, []
    for k, (x, n) in enumerate(zip(parts, w), 1):
        dur = a.duration * n / tot
        out += [str(k), "%s --> %s" % (srt_time(at), srt_time(at + dur)), x, ""]
        at += dur
    write(a.out, "\n".join(out))
    print("OK %s：%d 條（依字數比例估計時間，總長 %.2f 秒）" % (a.out, len(parts), a.duration))
    return 0


# ───────────────────────── 偵測與驗證（進階、選用） ─────────────────────────

def load_refs(path):
    """同音字參考表 → {字: {讀音: 同音字串}}"""
    refs = {}
    for no, cols in table_rows(path, "同音字參考表"):
        cols += [""] * (3 - len(cols))
        c, rd, hs = (x.strip() for x in cols[:3])
        if len(c) != 1 or not rd or not hs:
            raise Bad("%s:%d 每列要是 字<TAB>讀音<TAB>同音字" % (os.path.basename(path), no))
        refs.setdefault(c, {})[bopo(rd)] = hs
    return refs


def load_risk(path):
    try:
        lines = open(path, encoding="utf-8-sig").read().splitlines()
    except OSError as e:
        raise Bad("讀不到高風險字表 %s：%s" % (path, e))
    return "".join(dict.fromkeys("".join(re.sub(r"\s", "", ln) for ln in lines if not ln.startswith("#"))))


REFS, RISK = {}, ""


def bopo(s):
    """g2pW 的 `ㄏㄤ2` 或注音 `ㄏㄤˊ` → `ㄏㄤˊ`（一聲不標、輕聲前置 ˙）"""
    s = s.strip()
    if s and s[-1] in "12345":
        d, s = s[-1], s[:-1]
        return "˙" + s if d == "5" else s + TONE[d]
    return s


def load_policy(path):
    """讀音政策表 → [dict]：accept（接受多個讀音）／override（g2pW 給錯時的正確讀音）"""
    rows = []
    for no, cols in table_rows(path, "政策表"):
        cols += [""] * (7 - len(cols))
        kind, word, char, ctx, readings, origin, note = (c.strip() for c in cols[:7])
        where = "%s:%d" % (os.path.basename(path), no)
        rds = [bopo(x) for x in readings.split()]
        if kind not in ("accept", "override"):
            raise Bad("%s 類型要是 accept 或 override：%s" % (where, kind))
        if len(char) != 1 or char not in word:
            raise Bad("%s 「字」要是「詞」裡的一個字：%s／%s" % (where, char, word))
        if not rds or (kind == "override" and len(rds) != 1):
            raise Bad("%s %s 的讀音要%s：%s" % (where, kind, "剛好一個" if kind == "override" else "至少一個", readings))
        before, after = parse_ctx(ctx, where)
        rows.append({"kind": kind, "word": word, "char": char, "idx": word.index(char), "ctx": ctx or "-",
                     "readings": rds, "before": before, "after": after, "line": no, "origin": origin, "note": note})
    rows.sort(key=lambda r: -len(r["word"]))
    return rows


def policy_hits(rules, text, pos):
    """政策表裡符合 text[pos] 的規則（詞長的在前）；上下文看同一句"""
    for r in rules:
        start = pos - r["idx"]
        if text[pos] == r["char"] and start >= 0 and text.startswith(r["word"], start) \
                and (r["before"] is None or r["before"].search(text, 0, start)) \
                and (r["after"] is None or r["after"].match(text, start + len(r["word"]))):
            yield r


def judge_reading(rules, text, pos, g2pw, lex_reading="-", moe="-"):
    """→ (預期讀音, 來源, 接受的讀音 set)；詞表讀音（人訂的）＞政策表 override＞教育部辭典（該詞只有一讀）＞g2pW。
    moe＝detect 的 moe 欄（該字在辭典最長詞條裡的讀音，多個以 / 分隔；- ＝查不到）"""
    exp, src, acc = bopo(g2pw), "g2pw", set()
    if moe not in ("", "-") and "/" not in moe:
        exp, src = moe, "moe-dict"
    if lex_reading not in ("", "-"):
        exp, src = bopo(lex_reading), "lexicon"
    strict = STANDARD == "moe-strict"
    for r in policy_hits(rules, text, pos):
        if r["kind"] == "override" and src in ("g2pw", "moe-dict"):
            # moe-strict：override 仍有效，但標成人工指定（不是教育部讀音）
            exp, src = r["readings"][0], ("override-manual:%d" if strict else "override:%d") % r["line"]
        elif r["kind"] == "accept" and not strict:  # moe-strict：不接受常用讀法
            acc |= set(r["readings"])
    return exp, src, acc | {exp}


def detect_moe_used(path):
    """detect TSV 的 `# detect-moe` 註解：產生時有沒有用教育部索引"""
    for ln in read(path).splitlines():
        if ln.startswith("# detect-moe "):
            return ln.split(" ", 2)[2].strip() != "none"
    rows = tsv_rows(path, DETECT_COLS_MIN)  # 舊 TSV：看有沒有教育部欄的值
    return bool(rows) and "moe" in rows[0] and any(r.get("moe", "-") not in ("", "-") for r in rows)


def require_moe(path, what):
    if STANDARD == "moe-strict" and not (path and os.path.exists(path) and detect_moe_used(path)):
        raise NoMoe("沒有教育部資料，無法用嚴格模式（moe-strict）：%s 不是用教育部索引產生的。先照 references/detect-data.md 建索引、"
                    "detect --moe <index.json> 重跑，或改用 --standard common" % (path or what))


class NoMoe(Bad):
    """moe-strict 但沒有教育部資料：exit 3"""


def pages_of(path):
    """稿件文字檔或含 *.txt 的目錄 → [(單元, 頁, 文字)]；單元＝所在目錄名，頁＝檔名（不含 .txt）；略過 *.tts.txt"""
    if os.path.isdir(path):
        files = sorted((f for f in glob.glob(os.path.join(path, "*.txt")) if not f.endswith(".tts.txt")), key=lambda f: nk(os.path.basename(f)))
        if not files:
            raise Bad("%s 沒有 *.txt" % path)
        unit = os.path.basename(os.path.normpath(os.path.abspath(path)))
        return [(unit, os.path.basename(f)[:-4], read(f)) for f in files]
    if not os.path.isfile(path):
        raise Bad("找不到 %s" % path)
    unit = os.path.basename(os.path.dirname(os.path.abspath(path))) or "."
    return [(unit, re.sub(r"\.txt$", "", os.path.basename(path)), read(path))]


def sentences(text):
    """→ [(句號, 起點, 句子)]：以 。！？； 切、略過空白句"""
    out, at = [], 0
    for s in re.split(r"(?<=[。！？；])", text):
        if s.strip():
            out.append((len(out), at, s))
        at += len(s)
    return out


# ── g2pW 模型（1.1.1）：從官方來源下載到使用者自己的電腦、找模型的順序 ──
# 模型不放進 skill、zip 或 repo（大小與授權）；model download 由使用者自己的電腦從作者發布的位置下載。
G2PW_MODEL_URL = "https://huggingface.co/YC-Chen/g2pW/resolve/main/G2PWModel-v2-onnx.zip"   # 唯一來源（g2pw 0.1.2 的 MODEL_URL）
G2PW_MODEL_SIZE = 589075404               # bytes（Hugging Face 的 LFS 資訊）
G2PW_MODEL_SHA256 = "699f3c1fd7fb0e2c2d49ed2486826fd5bff233fee7759350a91c3b49aedc4ed2"   # 同上（模型頁也列了同一個值）
G2PW_MODEL_UNPACKED = 635436312           # 解開後的大小（實際下載量過）
G2PW_MODEL_PAGE = "https://huggingface.co/YC-Chen/g2pW"
G2PW_LICENSE = {"name": "Apache-2.0", "urls": ["https://huggingface.co/YC-Chen/g2pW", "https://github.com/GitYCC/g2pW/blob/master/LICENCE"],
                "note": "g2pW 作者（Yi-Chang Chen 等）以 Apache License 2.0 發布程式與模型；允許下載、使用（含商業用途），散布時要附授權與聲明"}
G2PW_MODEL_FILES = ("version", "g2pw.onnx", "config.py", "POLYPHONIC_CHARS.txt", "MONOPHONIC_CHARS.txt")   # g2pw 0.1.2 載入時讀的檔
G2PW_TOKENIZER = "bert-base-chinese"      # 模型的 config.py 指定的 tokenizer（第一次 detect 時由 Hugging Face 快取自動取得）
MODEL_DISK_MARGIN = 64 * 1024 * 1024      # 磁碟空間另外留的餘裕
MODEL_TIMEOUT = 60                        # 連線與每次讀取的逾時（秒）
MODEL_CHUNK = 256 * 1024
MODEL_EXIT_NET, MODEL_EXIT_CHECK, MODEL_EXIT_INTERRUPT = 4, 6, 130
SKILL_VERSION = "1.2.8"
MOE_UA = "tts-polyphone/%s (python urllib)" % SKILL_VERSION   # 下載 g2pW 模型與教育部辭典時的 User-Agent


class ModelNet(Exception):
    """下載時連不上、逾時、HTTP 錯誤：exit 4（已下載的部分保留，再執行會續傳）"""


class ModelCheck(Exception):
    """大小、SHA-256 或 zip 內容不對：exit 6（暫存檔已刪掉）"""


def model_default():
    """預設位置：共用區的 models/G2PWModel（TTS_POLYPHONE_HOME 可改；與 skill 安裝位置無關，Claude Code 與 Codex 共用）"""
    return os.path.join(tts_home(), "models", "G2PWModel")


def model_missing(d):
    return [f for f in G2PW_MODEL_FILES if not os.path.isfile(os.path.join(d, f))] if d and os.path.isdir(d) else list(G2PW_MODEL_FILES)


def model_complete(d):
    return bool(d) and os.path.isdir(d) and not model_missing(d)


def model_candidates(arg=None, workdir=None):
    """找模型的順序 → [(目錄, 來源, 是否明確指定)]：--model → 環境變數 TTS_POLYPHONE_G2PW_MODEL →（1.1.0 以前的位置）<workdir>/models/G2PWModel → 預設位置"""
    out = []
    if arg:
        out.append((os.path.abspath(arg), "--model", True))
    env = os.environ.get("TTS_POLYPHONE_G2PW_MODEL", "").strip()
    if env:
        out.append((os.path.abspath(env), "環境變數 TTS_POLYPHONE_G2PW_MODEL", True))
    if workdir:
        out.append((os.path.abspath(os.path.join(workdir, "models", "G2PWModel")), "工作目錄（1.1.0 以前的位置）", False))
    out.append((os.path.abspath(model_default()), "預設位置（共用區）", False))
    return out


def model_find(arg=None, workdir=None):
    """→ (目錄, 來源)：明確指定的（--model、環境變數）不完整就停在那裡回報，不悄悄改用別處；其他位置取第一個完整的。都沒有 → (None, None)"""
    for d, src, explicit in model_candidates(arg, workdir):
        if explicit or model_complete(d):
            return d, src
    return None, None


def model_resolve(arg=None, workdir=None):
    d, src = model_find(arg, workdir)
    if d is None:
        raise Bad("找不到 g2pW 模型（detect 要用）：預設位置 %s 沒有。下載：polyphone.py model download（先看來源、授權、大小，"
                  "加 --yes 才下載；約 %s）；已經有模型的話用 --model 或環境變數 TTS_POLYPHONE_G2PW_MODEL 指定。手動下載見 references/detect-data.md"
                  % (model_default(), human_size(G2PW_MODEL_SIZE)))
    if not model_complete(d):
        raise Bad("%s 指定的 g2pW 模型目錄 %s 不完整（缺 %s）" % (src, d, "、".join(model_missing(d))))
    return d


def human_size(n):
    n = float(n)
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "bytes" else ("%.1f %s" % (n, unit))
        n /= 1024.0


def free_bytes(path):
    p = os.path.abspath(path)
    while not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return shutil.disk_usage(p).free


def model_emit(a, event, text, **kw):
    """--json：一行一個 JSON（讀音校正工具讀）；否則印給人看的文字"""
    if a.json:
        print(json.dumps(dict(kw, event=event, message=text), ensure_ascii=False), flush=True)
    elif text:
        print(text, flush=True)


def model_source(a):
    """下載來源（只有官方位址）。--url／--sha256／--size 是測試用的隱藏參數，只接受本機的測試伺服器"""
    url = a.url or G2PW_MODEL_URL
    if a.url and not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?/", a.url):
        raise Bad("--url 只給測試用（本機的 http://127.0.0.1／localhost）：正式下載一律用官方來源 %s" % G2PW_MODEL_URL)
    return {"url": url, "size": a.size if a.size is not None else G2PW_MODEL_SIZE,
            "sha256": (a.sha256 or G2PW_MODEL_SHA256).lower(), "unpacked": a.unpacked if a.unpacked is not None else G2PW_MODEL_UNPACKED,
            "test": bool(a.url)}


def model_paths(dest):
    stage = os.path.join(os.path.dirname(dest), "." + os.path.basename(dest) + ".download")
    return {"stage": stage, "part": os.path.join(stage, "G2PWModel-v2-onnx.zip.part"), "meta": os.path.join(stage, "download.json"),
            "unpack": os.path.join(stage, "unpack")}


def model_partial(src, paths):
    """已下載的部分（同一個來源、大小、SHA-256 才算）→ bytes；來源不同或比預期大 → 刪掉、從 0 開始"""
    try:
        meta = json.load(open(paths["meta"], encoding="utf-8"))
    except (OSError, ValueError):
        meta = None
    have = os.path.getsize(paths["part"]) if os.path.isfile(paths["part"]) else 0
    same = isinstance(meta, dict) and all(meta.get(k) == src[k] for k in ("url", "size", "sha256"))
    if have and (not same or have > src["size"]):
        os.remove(paths["part"])
        have = 0
    return have


def model_preview(a, src, dest, paths):
    have = model_partial(src, paths) if os.path.isdir(paths["stage"]) else 0
    need = max(src["size"] - have, 0) + src["unpacked"] + MODEL_DISK_MARGIN
    free = a.free_bytes if a.free_bytes is not None else free_bytes(dest)   # --free-bytes：測試用（模擬空間不夠）
    return {"source": src["url"], "page": G2PW_MODEL_PAGE, "license": G2PW_LICENSE, "size": src["size"], "sha256": src["sha256"],
            "unpacked": src["unpacked"], "dest": dest, "have": have, "need": need, "free": free, "enough": free >= need,
            "tokenizer": "第一次 detect 時由 Hugging Face 自動下載 %s 的 tokenizer（不到 1 MB；HF_HOME 可改位置）" % G2PW_TOKENIZER,
            "test_source": src["test"]}


def model_preview_text(p):
    return "\n".join([
        "PREVIEW g2pW 模型（沒有下載；加 --yes 才下載）",
        "  來源：%s（g2pW 作者在 Hugging Face 發布：%s）" % (p["source"], p["page"]),
        "  授權：%s（%s）：%s" % (p["license"]["name"], "、".join(p["license"]["urls"]), p["license"]["note"]),
        "  大小：zip %s bytes（%s），解開後約 %s；核對 SHA-256 %s" % (format(p["size"], ","), human_size(p["size"]), human_size(p["unpacked"]), p["sha256"]),
        "  放到：%s" % p["dest"],
        "  需要的磁碟空間：%s（下載的 zip 與解開的模型同時要放；完成後刪掉 zip，只留模型約 %s）；目前可用 %s%s"
        % (human_size(p["need"]), human_size(p["unpacked"]), human_size(p["free"]), "" if p["enough"] else "——不夠"),
        ("  已下載：%s bytes（會從這裡續傳）" % format(p["have"], ",")) if p["have"] else "  已下載：0（從頭下載）",
        "  tokenizer：%s" % p["tokenizer"]])


def model_fetch(a, src, paths):
    """下載到 .part（HTTP Range 續傳；伺服器不支援時從頭下）。中斷、逾時、連不上 → ModelNet（已下載的保留）"""
    import urllib.error
    import urllib.request
    import socket
    os.makedirs(paths["stage"], exist_ok=True)
    have = model_partial(src, paths)
    write(paths["meta"], json.dumps({"url": src["url"], "size": src["size"], "sha256": src["sha256"]}, ensure_ascii=False) + "\n")
    total = src["size"]
    if have >= total:
        return have
    headers = {"User-Agent": MOE_UA}
    if have:
        headers["Range"] = "bytes=%d-" % have
    req = urllib.request.Request(src["url"], headers=headers)   # 代理：照系統設定（HTTPS_PROXY 等；Windows 也讀網際網路選項）
    try:
        resp = urllib.request.urlopen(req, timeout=a.timeout)
    except urllib.error.HTTPError as e:
        if e.code == 416 and have:        # Range 超出範圍：已下載的不對，從頭來
            os.remove(paths["part"])
            raise ModelNet("伺服器回 HTTP 416（續傳的位置不對）：已刪掉下載到一半的檔，再執行一次會從頭下載")
        raise ModelNet("伺服器回 HTTP %d %s（%s）" % (e.code, e.reason, src["url"]))
    except urllib.error.URLError as e:
        r = e.reason
        why = "逾時（%d 秒沒有回應）" % a.timeout if isinstance(r, (socket.timeout, TimeoutError)) else "連不上（%s）" % r
        raise ModelNet("%s：%s。檢查網路或代理設定（HTTPS_PROXY 等）後再執行一次%s" % (why, src["url"], "，會從已下載的地方續傳" if have else ""))
    except (socket.timeout, TimeoutError):
        raise ModelNet("逾時（%d 秒沒有回應）：%s" % (a.timeout, src["url"]))
    except OSError as e:
        raise ModelNet("連不上（%s）：%s" % (e, src["url"]))
    with resp:
        status = getattr(resp, "status", 200)
        mode = "ab"
        if have and status == 206:
            m = re.match(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", resp.headers.get("Content-Range", ""))
            if not m or int(m.group(1)) != have or (m.group(3) != "*" and int(m.group(3)) != total):
                resp.close()
                os.remove(paths["part"])
                raise ModelCheck("續傳的回應和已下載的部分對不上（Content-Range %s）：已刪掉暫存檔，再執行一次會從頭下載"
                                 % (resp.headers.get("Content-Range") or "沒有"))
            model_emit(a, "resume", "續傳：從 %s bytes 接著下載" % format(have, ","), done=have, total=total)
        else:
            if have:
                model_emit(a, "restart", "伺服器不支援續傳（回 HTTP %d）：從頭下載" % status, done=0, total=total)
            have, mode = 0, "wb"
            n = resp.headers.get("Content-Length")
            if n and n.isdigit() and int(n) != total:
                raise ModelCheck("伺服器說檔案是 %s bytes，和預期的 %s bytes 不同：沒有下載（來源可能換了版本）" % (format(int(n), ","), format(total, ",")))
        done, last, step = have, 0.0, max(total // 20, 1)
        mark = done // step
        try:
            with open(paths["part"], mode) as f:
                while True:
                    try:
                        chunk = resp.read(MODEL_CHUNK)
                    except (socket.timeout, TimeoutError):
                        raise ModelNet("下載中逾時（%d 秒沒有資料）：已下載 %s／%s bytes，再執行同一個指令會續傳" % (a.timeout, format(done, ","), format(total, ",")))
                    except (OSError, ValueError) as e:   # 連線中斷（ConnectionReset、IncompleteRead…）
                        raise ModelNet("下載中斷（%s）：已下載 %s／%s bytes，再執行同一個指令會續傳" % (type(e).__name__, format(done, ","), format(total, ",")))
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if done > total:
                        break
                    now = time.time()
                    if a.json and now - last >= 0.5:
                        last = now
                        model_emit(a, "progress", "", done=done, total=total)
                    elif not a.json and done // step > mark:
                        mark = done // step
                        print("下載中 %d%%（%s／%s）" % (100 * done // total, human_size(done), human_size(total)), flush=True)
                f.flush()
                os.fsync(f.fileno())
        finally:
            if a.json:
                model_emit(a, "progress", "", done=min(done, total), total=total)
        if done < total:
            raise ModelNet("下載沒有完成（伺服器只給了 %s／%s bytes）：再執行同一個指令會續傳" % (format(done, ","), format(total, ",")))
    return done


def model_verify(src, paths):
    """大小與 SHA-256 都對才解壓；不對 → 刪掉暫存檔、ModelCheck"""
    import hashlib
    size = os.path.getsize(paths["part"])
    h = hashlib.sha256()
    with open(paths["part"], "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    got = h.hexdigest()
    if size != src["size"] or got != src["sha256"]:
        shutil.rmtree(paths["stage"], ignore_errors=True)
        what = "大小不符（%s bytes，預期 %s）" % (format(size, ","), format(src["size"], ",")) if size != src["size"] else \
            "SHA-256 不符（%s，預期 %s）" % (got, src["sha256"])
        raise ModelCheck("下載的檔核對不過——%s。已刪掉暫存檔，沒有解壓。再執行一次會重新下載；一直不符的話來源可能換了版本，請回報" % what)
    return got


def model_unpack(src, paths, dest):
    """解壓到暫存資料夾 → 必要檔都在才搬到目的地（同一個磁碟，一次搬好、不留半套）；zip 與暫存資料夾刪掉"""
    import zipfile
    shutil.rmtree(paths["unpack"], ignore_errors=True)
    try:
        with zipfile.ZipFile(paths["part"]) as z:
            names = [i.filename for i in z.infolist()]
            for nm in names:
                parts = nm.replace("\\", "/").split("/")
                if nm.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", nm) or ".." in parts:
                    raise ModelCheck("zip 裡有不安全的路徑（%s）：沒有解壓" % nm)
            z.extractall(paths["unpack"])
    except zipfile.BadZipFile as e:
        shutil.rmtree(paths["stage"], ignore_errors=True)
        raise ModelCheck("下載的檔不是正確的 zip（%s）：已刪掉暫存檔" % e)
    except ModelCheck:
        shutil.rmtree(paths["stage"], ignore_errors=True)
        raise
    tops = {n.replace("\\", "/").split("/")[0] for n in names if n.replace("\\", "/").strip("/")}
    root = paths["unpack"]               # zip 只有一個最上層資料夾（官方的是 G2PWModel/）→ 用它
    if len(tops) == 1 and os.path.isdir(os.path.join(paths["unpack"], next(iter(tops)))):
        root = os.path.join(paths["unpack"], next(iter(tops)))
    miss = model_missing(root)
    if miss:
        shutil.rmtree(paths["stage"], ignore_errors=True)
        raise ModelCheck("zip 裡少了必要檔（%s）：不是完整的 g2pW 模型，已刪掉暫存檔、沒有放到 %s" % ("、".join(miss), dest))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.isdir(dest) and not os.listdir(dest):
        os.rmdir(dest)
    os.replace(root, dest)
    shutil.rmtree(paths["stage"], ignore_errors=True)


def model_tokenizer(a):
    """bert-base-chinese tokenizer：有 transformers（例如在 uv 的臨時套件環境裡執行）就先抓；沒有就留給第一次 detect"""
    if a.no_tokenizer:
        return "skip", "tokenizer：沒有預先下載（--no-tokenizer）；第一次 detect 時會自動下載（不到 1 MB）"
    try:
        from transformers import BertTokenizer   # noqa: F401  臨時套件
    except Exception:  # noqa: BLE001
        return "later", "tokenizer：這個 Python 沒有 transformers，第一次 detect 時會由 Hugging Face 自動下載 %s 的 tokenizer（不到 1 MB）" % G2PW_TOKENIZER
    try:
        BertTokenizer.from_pretrained(G2PW_TOKENIZER)
    except Exception as e:  # noqa: BLE001
        return "later", "tokenizer：預先下載沒有成功（%s），第一次 detect 時會再試" % type(e).__name__
    return "ok", "tokenizer：%s 已在 Hugging Face 快取" % G2PW_TOKENIZER


def cmd_model_download(a):
    src = model_source(a)
    dest = os.path.abspath(a.dest or model_default())
    paths = model_paths(dest)
    if model_complete(dest):
        model_emit(a, "exists", "OK model 已有完整的 g2pW 模型：%s（沒有重新下載）" % dest, dest=dest)
        return 0
    if os.path.exists(dest) and not (os.path.isdir(dest) and not os.listdir(dest)):
        raise Bad("目的地 %s 已經有東西，但不是完整的 g2pW 模型（缺 %s）：先把它移走或刪掉，或用 --dest 指定別的位置"
                  % (dest, "、".join(model_missing(dest))))
    pv = model_preview(a, src, dest, paths)
    if not a.yes:
        model_emit(a, "preview", model_preview_text(pv), **pv)
        return 0
    if not pv["enough"]:
        raise Bad("磁碟空間不夠：%s 所在的磁碟可用 %s，需要 %s（zip %s＋解開後 %s＋餘裕）。清出空間，或用 --dest 放到別的磁碟"
                  % (dest, human_size(pv["free"]), human_size(pv["need"]), human_size(max(src["size"] - pv["have"], 0)), human_size(src["unpacked"])))
    t0 = time.time()
    model_emit(a, "start", "下載 g2pW 模型：%s → %s（%s%s）" % (src["url"], dest, human_size(src["size"]),
               "，從 %s 續傳" % human_size(pv["have"]) if pv["have"] else ""), done=pv["have"], total=src["size"], dest=dest)
    try:
        model_fetch(a, src, paths)
        model_emit(a, "verify", "核對大小與 SHA-256…", done=src["size"], total=src["size"])
        sha = model_verify(src, paths)
        model_emit(a, "unpack", "核對通過（SHA-256 %s）；解壓到暫存資料夾、檢查必要檔…" % sha, sha256=sha)
        model_unpack(src, paths, dest)
    except KeyboardInterrupt:
        model_emit(a, "error", "中斷：已下載的部分保留在 %s，再執行同一個指令會續傳" % paths["stage"], code=MODEL_EXIT_INTERRUPT)
        return MODEL_EXIT_INTERRUPT
    except ModelNet as e:
        model_emit(a, "error", "ERR %s" % e, code=MODEL_EXIT_NET)
        return MODEL_EXIT_NET
    except ModelCheck as e:
        shutil.rmtree(paths["stage"], ignore_errors=True)       # 核對不過：暫存檔一律刪掉（不留半套，也不從壞檔續傳）
        model_emit(a, "error", "ERR %s" % e, code=MODEL_EXIT_CHECK)
        return MODEL_EXIT_CHECK
    except OSError as e:
        model_emit(a, "error", "ERR 寫檔失敗（%s：%s）：已下載的部分保留，處理後再執行一次會續傳" % (type(e).__name__, e), code=2)
        return 2
    tk, tk_text = model_tokenizer(a)
    model_emit(a, "done", "OK model download：g2pW 模型已放到 %s（%s，%.0f 秒）\n%s\n之後 detect 不用另外設定（找模型的順序：--model → TTS_POLYPHONE_G2PW_MODEL → 這個預設位置）"
               % (dest, human_size(src["size"]), time.time() - t0, tk_text) if dest == os.path.abspath(model_default()) else
               "OK model download：g2pW 模型已放到 %s（%s，%.0f 秒）\n%s\n這不是預設位置：detect 要加 --model \"%s\"，或設環境變數 TTS_POLYPHONE_G2PW_MODEL"
               % (dest, human_size(src["size"]), time.time() - t0, tk_text, dest),
               dest=dest, seconds=round(time.time() - t0, 1), sha256=src["sha256"], tokenizer=tk)
    return 0


def cmd_model_check(a):
    """模型在哪裡、完不完整（找模型的順序同 detect）：找到完整的 exit 0；沒有或不完整 exit 1"""
    rows = []
    for d, src, explicit in model_candidates(a.model, a.workdir):
        rows.append({"dir": d, "source": src, "explicit": explicit, "complete": model_complete(d), "exists": os.path.isdir(d),
                     "missing": [] if model_complete(d) else model_missing(d)})
    d, src = model_find(a.model, a.workdir)
    ok = d is not None and model_complete(d)
    if a.json:
        print(json.dumps({"ok": ok, "dir": d, "source": src, "default": os.path.abspath(model_default()), "candidates": rows,
                          "required": list(G2PW_MODEL_FILES), "download": True}, ensure_ascii=False))
        return 0 if ok else 1
    for r in rows:
        print("%s %s［%s］%s" % ("OK  " if r["complete"] else ("BAD " if r["exists"] else "－  "), r["dir"], r["source"],
                                "" if r["complete"] else ("：缺 " + "、".join(r["missing"]) if r["exists"] else "：沒有")))
    if ok:
        print("OK detect 會用：%s（%s）" % (d, src))
    elif d:
        print("MISSING %s 指定的 %s 不完整：detect 會停下" % (src, d))
    else:
        print("MISSING 找不到 g2pW 模型：polyphone.py model download 先看來源與大小，加 --yes 下載")
    return 0 if ok else 1


def g2pw_converter(model):
    if not model_complete(model):  # 1.1.1：先查必要檔（g2pw 0.1.2 在缺 version 時會自己把整包模型下載到記憶體）
        raise Bad("g2pW 模型目錄 %s 不完整（缺 %s）：重新下載（polyphone.py model download --yes），或用 --model 指定完整的模型目錄"
                  % (model, "、".join(model_missing(model))))
    from g2pw import G2PWConverter  # 臨時套件：uv run --no-project --with g2pw==0.1.2 …（references/detect-data.md）
    conv = G2PWConverter(model_dir=model, style="bopomofo", num_workers=0)  # num_workers>0 在 Windows 會卡住
    poly, keep, orig = sorted(set(RISK) & set(conv.chars)), conv.chars, conv._prepare_data

    def prepare(sents):  # 只查高風險字：g2pW 每個破音字跑一次 BERT，不限縮時「的」「了」占大宗
        conv.chars = poly
        try:
            return orig(sents)
        finally:
            conv.chars = keep
    conv._prepare_data = prepare
    return conv, set(poly)


def tsv_rows(path, cols=None):
    """自家 TSV（# 註解、第一列表頭）→ [dict]"""
    rows, head = [], None
    for ln in read(path).splitlines():
        if not ln or ln.startswith("#"):
            continue
        f = ln.split("\t")
        if head is None:
            head = f
            if cols and head[:len(cols)] != cols:
                raise Bad("%s 不是預期的格式（表頭 %s）" % (path, "、".join(head[:4])))
            continue
        rows.append(dict(zip(head, f)))
    return rows


def tsv_line(vals):
    return "\t".join(str(v).replace("\t", " ").replace("\r", " ").replace("\n", " ") for v in vals) + "\n"


# ── 教育部讀音資料 ──

HAN = re.compile(r"[㐀-鿿豈-﫿\U00020000-\U0003ffff]")
SYL = re.compile(r"˙?[ㄅ-ㄩ]+[ˊˇˋ]?")


def zy_norm(s):
    """審訂表 PDF 的注音：丨／｜ → ㄧ"""
    return (s or "").replace("丨", "ㄧ").replace("｜", "ㄧ")


def zy_syllables(z):
    """辭典「注音一式」→ 音節 list（全形空白分隔；標點不算）；有認不得的音節 → None"""
    out = []
    for s in re.split(r"[\s　]+", (z or "").strip()):
        if not s or not re.search(r"[ㄅ-ㄩ]", s):
            continue
        if not SYL.fullmatch(s):
            return None
        out.append(s)
    return out


def sense_of(text, n=24):
    """釋義 → 第一個義項的前 n 字（義項摘要）"""
    for ln in (text or "").replace("_x000D_", "").splitlines():
        ln = re.sub(r"^\s*\d+\.\s*", "", ln).strip()
        if ln and not ln.startswith("["):
            return ln[:n]
    return ""


def xlsx_entries(path, what):
    """辭典 Excel → ({詞（只留漢字）: [[讀音（音節以空白分隔）, 類型, 義項摘要]…]}, 略過數)；類型：本音或 MOE_KINDS"""
    import openpyxl  # 臨時套件：uv run --no-project --with openpyxl …
    try:
        wb = openpyxl.load_workbook(path, read_only=True)
    except OSError as e:
        raise Bad("讀不到%s %s：%s" % (what, path, e))
    rows = wb.worksheets[0].iter_rows(values_only=True)
    head = [str(h or "") for h in next(rows)]

    def col(name):
        for i, h in enumerate(head):
            if h.startswith(name):
                return i
        raise Bad("%s %s 沒有「%s」欄（表頭 %s）" % (what, path, name, "、".join(head[:10])))
    iw, iz, it, iv, isense = col("字詞名"), col("注音一式"), col("變體類型"), col("變體注音"), col("釋義")
    out, skipped = {}, 0
    for r in rows:
        word = "".join(HAN.findall(str(r[iw] or "")))
        if not word:
            continue
        sense = sense_of(r[isense])
        for z, kind in ((r[iz], "本音"), (r[iv], str(r[it] or "").strip())):
            if not z or (kind != "本音" and kind not in MOE_KINDS):
                continue
            syl = zy_syllables(z)
            if syl is None or len(syl) != len(word):
                skipped += kind == "本音"
                continue
            lst, rd = out.setdefault(word, []), " ".join(syl)
            if all(x[0] != rd for x in lst):
                lst.append([rd, kind, sense])
    wb.close()  # 讀完就關（行程記憶體有限時才不會爆）
    return out, skipped


def review_items(reading_cell, example_cell):
    """審訂表一列的「審定音」「詞語例或說明」→ [{r: 讀音, note: 限讀／語／讀, ex: 例詞}]"""
    s = zy_norm(reading_cell)
    chunks = [c for c in re.split(r"\d(?=[\s.]*[˙ㄅ-ㄩ])", s) if re.search(r"[ㄅ-ㄩ]", c)]
    items = []
    for c in chunks:
        b = "".join(re.findall(r"[ㄅ-ㄩ]", c))
        tone = (re.findall(r"[ˊˇˋ]", c) or [""])[0]
        items.append({"r": "˙" + b if "˙" in c else b + tone, "note": "、".join(re.findall(r"（([^）]*)）", c)), "ex": ""})
    # 例詞：去掉只有標點的行（PDF 抽出來 、。. 會跑到下一行），行首數字＝第幾個讀音
    lines = [ln.strip() for ln in zy_norm(example_cell).splitlines() if re.search(r"[^\s、，。．.「」（）《》〈〉]", ln)]
    ex = []
    for ln in lines:
        m = re.match(r"(\d)\s*[.．]?\s*(.*)", ln)
        if len(items) > 1 and m and int(m.group(1)) == len(ex) + 1:
            ex.append(m.group(2))
        elif ex:
            ex[-1] += ln
        else:
            ex.append(ln)
    for it, e in zip(items, ex if len(ex) == len(items) else ["".join(ex)] + [""] * (len(items) - 1)):
        it["ex"] = re.sub(r"(\s*、\s*|\s+)+", "、", e.strip()).strip("、")
    return items


def review_table(path):
    """《國語一字多音審訂表》初稿 PDF → ({字: [審定音…]}, {字: 附錄 2 修訂紀錄})"""
    import pymupdf  # 臨時套件：uv run --no-project --with pymupdf==1.24.14 …（新版的表格偵測在記憶體有限時會漏頁）
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise Bad("讀不到審訂表 %s：%s" % (path, e))
    rows, revs = [], {}
    for page in doc:
        head = page.get_text().strip().split("\n")[0].strip()
        if head not in ("一字多音審訂表", "附錄2：審定音修訂表"):
            continue
        found_ = page.find_tables() or page.find_tables()  # pymupdf 偶爾回 None，重試一次
        if not found_:
            print("WARN 審訂表第 %d 頁抽不到表格" % (page.number + 1), file=sys.stderr)
            continue
        for t in found_.tables:
            for r in t.extract():
                r = [c or "" for c in r]
                if head == "附錄2：審定音修訂表":
                    if len(r) >= 6 and r[0].strip().isdigit():
                        revs[r[1].strip()] = {"old": [x["r"] for x in review_items(r[3], "")],
                                              "new": [x["r"] for x in review_items(r[4], "")], "why": re.sub(r"\s+", "", r[5])[:120]}
                elif len(r) >= 5 and r[0].strip() != "流水號":
                    if r[0].strip().isdigit():
                        rows.append([r[1].strip(), r[2], r[3], r[4]])
                    elif rows and any(c.strip() for c in r[1:4]):  # 跨頁的續列
                        rows[-1] = [rows[-1][0]] + [a + "\n" + b for a, b in zip(rows[-1][1:], r[2:5])]
    doc.close()
    review = {}
    for ch, rd, ex, note in rows:
        items = review_items(rd, ex)
        if note.strip() and items:
            items[-1]["remark"] = re.sub(r"\s+", "", note)
        review[ch] = items
    return review, revs


def cmd_moe_build(a):
    import hashlib
    t0 = time.time()
    raw = a.raw

    def sha(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for blk in iter(lambda: f.read(1 << 20), b""):
                h.update(blk)
        return h.hexdigest()

    def one(pattern, what, need=True):
        fs = sorted((f for f in glob.glob(os.path.join(raw, "*")) if re.fullmatch(pattern, os.path.basename(f))), key=moe_file_key)
        if not fs and need:
            raise Bad("%s 找不到%s（%s）：一鍵下載用 moe download（先預覽，加 --yes 才下載）；手動下載見 references/detect-data.md"
                      % (raw, what, pattern))
        return fs[-1] if fs else None  # 檔名帶版本編號，取最新
    if not os.path.isdir(raw):
        raise Bad("找不到教育部原始資料目錄 %s：一鍵下載用 moe download（預設放共用區 %s）；手動下載見 references/detect-data.md"
                  % (raw, moe_dir_default()))
    f_rev = one(MOE_XLSX_RE["dict"], "《重編國語辭典修訂本》")
    f_con = one(MOE_XLSX_RE["concised"], "《國語辭典簡編本》")
    f_tab = one(r"polyphone10112.*\.pdf", "《國語一字多音審訂表》初稿", need=False)   # 1.2.6：審訂表是選用的（工具不代為下載）
    for mod, why in (("openpyxl", "讀辭典 Excel"),) + ((("pymupdf", "讀審訂表 PDF"),) if f_tab else ()):
        try:
            __import__(mod)
        except ImportError:
            raise Bad("moe-build 要臨時套件 %s（%s）：uv run --no-project --python 3.12 --with openpyxl%s python -X utf8 -I -B %s moe-build …"
                      "（或執行 moe download --yes：它會自己用 uv 建索引）" % (mod, why, " --with pymupdf==1.24.14" if f_tab else "",
                                                                   os.path.abspath(__file__)))
    meta = {"built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "maxlen": MOE_MAXLEN, "kinds": list(MOE_KINDS), "sources": {},
            "builder": "tts-polyphone %s" % SKILL_VERSION}
    src_json = os.path.join(raw, MOE_SOURCE_FILE)          # 1.2.6：moe download 寫的來源紀錄（網址、下載時間、出處標示）
    if os.path.isfile(src_json):
        try:
            s = json.load(open(src_json, encoding="utf-8"))
            meta["download"] = {k: s.get(k) for k in ("downloaded_at", "portal", "how")}
        except (OSError, ValueError):
            pass
    meta["usage"] = sorted(os.path.basename(f) for f in glob.glob(os.path.join(raw, "*.pdf")) if re.fullmatch(MOE_USAGE_RE, os.path.basename(f)))
    out = {"meta": meta}
    if f_tab:
        review, revs = review_table(f_tab)  # 先做 PDF（pymupdf 吃記憶體），再讀 Excel
        meta["sources"]["review"] = {"title": "國語一字多音審訂表（初稿）", "file": os.path.basename(f_tab), "sha256": sha(f_tab),
                                     "chars": len(review), "revisions": len(revs)}
        print("  審訂表：%d 字（附錄 2 修訂 %d 字）%.0f 秒" % (len(review), len(revs), time.time() - t0), flush=True)
    else:
        review, revs = {}, {}
        print("  審訂表：沒有（%s 裡沒有 polyphone10112*.pdf）：detect 的 moe_review 欄會是 -，其他照常。審訂表要自己下載（references/detect-data.md）" % raw,
              flush=True)
    out["review"], out["review_rev"] = review, revs
    for key, f, what in (("dict", f_rev, "重編國語辭典修訂本"), ("concised", f_con, "國語辭典簡編本")):
        d, skipped = xlsx_entries(f, what)
        out[key] = d
        meta["sources"][key] = {"title": what, "file": os.path.basename(f), "version": re.sub(r"^dict_\w+?_|\.xlsx$", "", os.path.basename(f)),
                                "sha256": sha(f), "words": len(d), "multi": sum(len(v) > 1 for v in d.values()), "skipped": skipped}
        print("  %s：%d 詞條（多讀音 %d、注音與字數對不上略過 %d）%.0f 秒" % (what, len(d), meta["sources"][key]["multi"], skipped, time.time() - t0), flush=True)
    miss = [c for c in RISK if c not in review]
    if miss and review:
        print("WARN 高風險字不在審訂表：%s" % "".join(miss), file=sys.stderr)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(a.out + ".tmp", a.out)
    print("OK %s：辭典 %d 詞、簡編本 %d 詞、審訂表 %d 字、%.0f 秒" % (a.out, len(out["dict"]), len(out["concised"]), len(review), time.time() - t0))
    return 0


# ── 教育部辭典（1.2.6）：從教育部「國語辭典公眾授權網」下載到使用者自己的電腦、建索引、找索引的順序 ──
# 原始檔與 index.json 不放進 skill、zip、repo 或網站（CC BY-ND 3.0 TW 允許重製與散布，但本工具不散布：由使用者的電腦從官方網址下載）。
# 下載頁的連結不固定（教育部換版後舊檔會刪掉、檔名帶版本編號），所以每次先讀官方下載頁找出目前的檔名，再下載。
MOE_PORTAL = "https://language.moe.gov.tw/001/Upload/Files/site_content/M0001/respub/"   # 國語辭典公眾授權網（結尾的 / 要留）
MOE_HOME = MOE_PORTAL + "index.html"
MOE_LICENSE = {"name": "創用 CC 姓名標示－禁止改作 3.0 臺灣（CC BY-ND 3.0 TW）",
               "url": "https://creativecommons.org/licenses/by-nd/3.0/tw/legalcode", "portal": MOE_HOME,
               "note": "允許重製、散布、傳輸（包括商業性利用），但不得修改條目的詞目、字形、音讀、釋義等內容；使用時要遵照「使用說明」："
                       "標示出處、完整保留使用說明、確認資料版本"}
MOE_DICTS = (   # key＝index.json 裡的鍵；usage＝使用說明 PDF（授權網首頁的連結，找不到時用這個檔名）
    {"key": "dict", "title": "重編國語辭典修訂本", "page": "dict_reviseddict_download.html", "zip": r"dict_revised_(\d+_\d+)\.zip",
     "zipname": "dict_revised_%s.zip", "prefix": "dict_revised_", "xlsx": "dict_revised_%s.xlsx", "usage": "reviseddict_10312.pdf", "usage_re": r"reviseddict_\d+\.pdf", "site": "http://dict.revised.moe.edu.tw/",
     "tested": "2015_20260929", "approx": 30615676},
    {"key": "concised", "title": "國語辭典簡編本", "page": "dict_concised_download.html", "zip": r"dict_concised_(\d+_\d+)\.zip",
     "zipname": "dict_concised_%s.zip", "prefix": "dict_concised_", "xlsx": "dict_concised_%s.xlsx", "usage": "conciseddict_10312.pdf", "usage_re": r"conciseddict_\d+\.pdf", "site": "http://dict.concised.moe.edu.tw/",
     "tested": "2014_20260929", "approx": 6940153},
)
MOE_XLSX_RE = {"dict": r"dict_revised_\d+_\d+\.xlsx", "concised": r"dict_concised_\d+_\d+\.xlsx"}
MOE_USAGE_RE = r"(?:reviseddict|conciseddict)_\d+\.pdf"
MOE_SOURCE_FILE = "moe-source.json"         # raw/ 裡的來源紀錄（moe download 寫；moe-build 抄進 index 的 meta）
MOE_INDEX_EST = 120 * 1024 * 1024          # 建索引時 index.json 的大小估計（磁碟空間用；實際約 70 MB）
MOE_REVIEW = {"title": "國語一字多音審訂表（初稿，101 年 12 月公告、102 年 2 月更新）",
              "original": "http://www.edu.tw/FileUpload/3692-16373/Documents/polyphone10112_1020207updatemail.pdf",
              "archive": "https://web.archive.org/web/20131008162637/http://www.edu.tw:80/FileUpload/3692-16373/Documents/polyphone10112_1020207updatemail.pdf",
              "note": "只供參考：工具不代為下載（公告頁沒有載明授權條款、原址已失效）。要用的話自己下載，放進 raw/ 再建索引；沒有它也能建索引（只少了 moe_review 欄）"}
MOE_NO_DIST = "教育部的原始檔與 index.json 只放在這台電腦：不得放進任何 repo、網站或發行檔（zip）"


def moe_dir_default():
    """預設位置：共用區的 moe/（raw/ 放原始檔、index.json 是索引；TTS_POLYPHONE_HOME 可改）"""
    return os.path.join(tts_home(), "moe")


def moe_file_key(f):
    """檔名裡的數字（版本編號）→ 排序用；dict_revised_2015_20260929.xlsx → (2015, 20260929)"""
    return tuple(int(x) for x in re.findall(r"\d+", os.path.basename(f))), os.path.basename(f)


def moe_attribution(d, version):
    """使用說明要求的姓名標示（照使用說明的寫法）"""
    return "中華民國教育部（Ministry of Education, R.O.C.）。《%s》（版本編號：%s）網址：%s" % (d["title"], version or "—", d["site"])


def moe_index_meta(path):
    """只讀 index.json 開頭的 meta（moe-build 一律把 meta 寫在最前面；不用把整個索引讀進記憶體）→ dict 或 None"""
    try:
        with open(path, encoding="utf-8") as f:
            head = f.read(1 << 16)
        if not head.startswith('{"meta":'):
            return None
        m, _ = json.JSONDecoder().raw_decode(head, len('{"meta":'))
        return m if isinstance(m, dict) else None
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def moe_index_versions(meta):
    s = (meta or {}).get("sources") or {}
    return {d["key"]: (s.get(d["key"]) or {}).get("version") for d in MOE_DICTS}


def moe_candidates(arg=None, workdir=None):
    """找教育部索引的順序 → [(檔, 來源, 是否明確指定)]：--moe → 專案 <workdir>/moe/index.json（1.2.5 以前的位置，照舊有效）→ 共用區 moe/index.json"""
    out = []
    if arg and arg != "none":
        out.append((os.path.abspath(arg), "--moe", True))
    if workdir:
        out.append((os.path.abspath(os.path.join(workdir, "moe", "index.json")), "專案（<workdir>/moe/index.json）", False))
    try:
        out.append((os.path.abspath(os.path.join(moe_dir_default(), "index.json")), "共用區（moe download 的預設位置）", False))
    except Bad:
        pass
    return out


def moe_find(arg=None, workdir=None):
    """→ (index.json, 來源)：--moe 明確指定的照用（不存在時讀取那裡就會報錯）；其他取第一個存在的。都沒有 → (None, None)"""
    for p, src, explicit in moe_candidates(arg, workdir):
        if explicit or os.path.isfile(p):
            return p, src
    return None, None


def moe_raw_versions(raw):
    """raw/ 裡每部辭典最新的版本編號 → {key: 版本或 None}"""
    out = {}
    for d in MOE_DICTS:
        fs = sorted((f for f in glob.glob(os.path.join(raw, "*")) if re.fullmatch(MOE_XLSX_RE[d["key"]], os.path.basename(f))), key=moe_file_key)
        out[d["key"]] = re.sub(r"^dict_\w+?_|\.xlsx$", "", os.path.basename(fs[-1])) if fs else None
    return out


def moe_source(a):
    """下載來源（只有教育部官方網址）。--base-url 是測試用的隱藏參數，只接受本機的測試伺服器"""
    if a.base_url and not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?/", a.base_url):
        raise Bad("--base-url 只給測試用（本機的 http://127.0.0.1／localhost）：正式下載一律用教育部官方網址 %s" % MOE_HOME)
    base = a.base_url or MOE_PORTAL
    return base if base.endswith("/") else base + "/", bool(a.base_url)


def moe_open(a, url, method="GET", headers=None):
    """HTTP 請求（代理照系統設定）；連不上、逾時、HTTP 錯誤 → ModelNet（exit 4）"""
    import socket
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, method=method, headers=dict({"User-Agent": MOE_UA}, **(headers or {})))
    try:
        return urllib.request.urlopen(req, timeout=a.timeout)
    except urllib.error.HTTPError as e:
        e.close()
        raise ModelNet("伺服器回 HTTP %d %s（%s）%s" % (e.code, e.reason, url, "：檔案可能已換成新版本，再執行一次預覽會重新找檔名" if e.code == 404 else ""))
    except urllib.error.URLError as e:
        r = e.reason
        why = "逾時（%d 秒沒有回應）" % a.timeout if isinstance(r, (socket.timeout, TimeoutError)) else "連不上（%s）" % r
        raise ModelNet("%s：%s。檢查網路或代理設定（HTTPS_PROXY 等）後再執行一次" % (why, url))
    except (socket.timeout, TimeoutError):
        raise ModelNet("逾時（%d 秒沒有回應）：%s" % (a.timeout, url))
    except OSError as e:
        raise ModelNet("連不上（%s）：%s" % (e, url))


def moe_page(a, url):
    import socket
    with moe_open(a, url) as r:
        try:
            b = r.read(2 << 20)
        except (socket.timeout, TimeoutError, OSError, ValueError) as e:
            raise ModelNet("讀取 %s 時中斷（%s）" % (url, type(e).__name__))
    return b.decode("utf-8", "replace")


def moe_discover(a, base):
    """讀官方下載頁 → 目前的檔：[{key, title, kind: zip|usage, name, url, size, version}]。頁面格式和預期不同 → ModelCheck（exit 6）"""
    home = moe_page(a, base + "index.html")
    files = []
    for d in MOE_DICTS:
        page = moe_page(a, base + d["page"])
        vers = sorted(set(re.findall(r'href="download/' + d["zip"] + '"', page)), key=lambda v: tuple(int(x) for x in v.split("_")))
        if not vers:
            raise ModelCheck("《%s》的下載頁（%s）找不到資料檔的連結（dict_…_<版本編號>.zip）：網站可能改版了。請照 references/detect-data.md 手動下載，"
                             "再用 moe download --from <資料夾> 建索引" % (d["title"], base + d["page"]))
        ver = vers[-1]          # 頁面上可能還留著舊版的連結（實測：舊版已刪掉、連結 404）；取版本編號最新的
        m = re.search(r'href="(' + d["usage_re"] + ')"', home)
        usage = m.group(1) if m else d["usage"]
        for kind, name, url in (("zip", d["zipname"] % ver, base + "download/" + d["zipname"] % ver), ("usage", usage, base + usage)):
            with moe_open(a, url, method="HEAD") as r:
                n = r.headers.get("Content-Length")
                ranges = (r.headers.get("Accept-Ranges") or "").lower() == "bytes"
            files.append({"key": d["key"], "title": d["title"], "kind": kind, "name": name, "url": url,
                          "size": int(n) if n and n.isdigit() else None, "version": ver, "ranges": ranges})
    return files


def moe_paths(dest):
    return {"dest": dest, "raw": os.path.join(dest, "raw"), "index": os.path.join(dest, "index.json"),
            "stage": os.path.join(dest, ".download"), "unpack": os.path.join(dest, ".download", "unpack")}


def moe_have(f, paths):
    """已下載到一半的部分（同一個網址、大小才算）→ bytes；不同或比預期大 → 刪掉、從 0 開始"""
    part = os.path.join(paths["stage"], f["name"] + ".part")
    meta = part + ".json"
    try:
        m = json.load(open(meta, encoding="utf-8"))
    except (OSError, ValueError):
        m = None
    have = os.path.getsize(part) if os.path.isfile(part) else 0
    same = isinstance(m, dict) and m.get("url") == f["url"] and m.get("size") == f["size"]
    if have and (not same or (f["size"] is not None and have > f["size"])):
        os.remove(part)
        have = 0
    return have


def moe_fetch(a, f, paths, base_done, total):
    """下載一個檔到 .download/<檔名>.part（HTTP Range 續傳；伺服器不支援時從頭下）。進度：全部檔加總的 bytes"""
    import socket
    part = os.path.join(paths["stage"], f["name"] + ".part")
    os.makedirs(paths["stage"], exist_ok=True)
    have = moe_have(f, paths)
    write(part + ".json", json.dumps({"url": f["url"], "size": f["size"]}, ensure_ascii=False) + "\n")
    size = f["size"]
    if size is not None and have >= size:
        return part
    headers = {"Range": "bytes=%d-" % have} if have else {}
    try:
        resp = moe_open(a, f["url"], headers=headers)
    except ModelNet as e:
        if have and "HTTP 416" in str(e):
            os.remove(part)
            raise ModelNet("伺服器回 HTTP 416（續傳的位置不對）：已刪掉 %s 下載到一半的檔，再執行一次會從頭下載" % f["name"])
        raise
    with resp:
        status = getattr(resp, "status", 200)
        mode = "ab"
        if have and status == 206:
            m = re.match(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", resp.headers.get("Content-Range", ""))
            if not m or int(m.group(1)) != have or (size is not None and m.group(3) != "*" and int(m.group(3)) != size):
                os.remove(part)
                raise ModelCheck("%s 續傳的回應和已下載的部分對不上（Content-Range %s）：已刪掉暫存檔，再執行一次會從頭下載"
                                 % (f["name"], resp.headers.get("Content-Range") or "沒有"))
            model_emit(a, "resume", "續傳：%s 從 %s bytes 接著下載" % (f["name"], format(have, ",")), done=base_done + have, total=total, file=f["name"])
        else:
            if have:
                model_emit(a, "restart", "伺服器不支援續傳（回 HTTP %d）：%s 從頭下載" % (status, f["name"]), done=base_done, total=total, file=f["name"])
            have, mode = 0, "wb"
            n = resp.headers.get("Content-Length")
            if n and n.isdigit() and size is not None and int(n) != size:
                raise ModelCheck("%s：伺服器現在說檔案是 %s bytes，和預覽時的 %s bytes 不同（教育部可能剛換版）：再執行一次預覽"
                                 % (f["name"], format(int(n), ","), format(size, ",")))
        done, last = have, 0.0
        try:
            with open(part, mode) as out:
                while True:
                    try:
                        chunk = resp.read(MODEL_CHUNK)
                    except (socket.timeout, TimeoutError):
                        raise ModelNet("下載中逾時（%d 秒沒有資料）：%s 已下載 %s bytes，再執行同一個指令會續傳" % (a.timeout, f["name"], format(done, ",")))
                    except (OSError, ValueError) as e:
                        raise ModelNet("下載中斷（%s）：%s 已下載 %s bytes，再執行同一個指令會續傳" % (type(e).__name__, f["name"], format(done, ",")))
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if size is not None and done > size:
                        break
                    now = time.time()
                    if a.json and now - last >= 0.5:
                        last = now
                        model_emit(a, "progress", "", done=base_done + done, total=total, file=f["name"])
                    elif not a.json and total and (base_done + done) * 10 // total > getattr(a, "_moe_mark", -1):
                        a._moe_mark = (base_done + done) * 10 // total     # 每 10% 印一行（跨檔累計，不在換檔時重印）
                        print("下載中 %d%%（%s／%s）" % (100 * (base_done + done) // total, human_size(base_done + done), human_size(total)), flush=True)
                out.flush()
                os.fsync(out.fileno())
        finally:
            if a.json:
                model_emit(a, "progress", "", done=base_done + min(done, size if size is not None else done), total=total, file=f["name"])
        if size is not None and done < size:
            raise ModelNet("%s 沒有下載完（伺服器只給了 %s／%s bytes）：再執行同一個指令會續傳" % (f["name"], format(done, ","), format(size, ",")))
    return part


def zip_name(info):
    """zip 成員的檔名：沒有 UTF-8 旗標的照 cp437 解出來是亂碼時，改用 UTF-8／cp950 解（教育部的 zip 是這種）"""
    n = info.filename
    if info.flag_bits & 0x800:
        return n
    try:
        raw = n.encode("cp437")
    except UnicodeEncodeError:
        return n
    for enc in ("utf-8", "cp950"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return n


def moe_check_zip(path, d, ver):
    """辭典 zip：能打開、CRC 都對、路徑安全、有 dict_…_<版本>.xlsx 而且它本身是 Excel（xlsx 也是 zip）→ [(成員, 檔名)]（只取 .xlsx）"""
    import zipfile
    need = d["xlsx"] % ver
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
            if bad:
                raise ModelCheck("%s 裡的 %s 核對不過（CRC 不對）：檔案壞了" % (os.path.basename(path), bad))
            out = []
            for i in z.infolist():
                nm = zip_name(i).replace("\\", "/")
                if nm.startswith("/") or re.match(r"^[A-Za-z]:", nm) or ".." in nm.split("/"):
                    raise ModelCheck("%s 裡有不安全的路徑（%s）：沒有解壓" % (os.path.basename(path), nm))
                base = nm.split("/")[-1]
                if base.lower().endswith(".xlsx") and not i.is_dir():
                    out.append((i, base))
            if need not in [b for _, b in out]:
                raise ModelCheck("%s 裡沒有 %s（有：%s）：不是《%s》的資料檔，或版本編號和檔名對不上"
                                 % (os.path.basename(path), need, "、".join(b for _, b in out) or "沒有 Excel", d["title"]))
            for i, b in out:
                if b == need:
                    with z.open(i) as x:
                        head = x.read(4)
                    if head != b"PK\x03\x04":
                        raise ModelCheck("%s 裡的 %s 不是 Excel 檔（xlsx）" % (os.path.basename(path), need))
            return out
    except zipfile.BadZipFile as e:
        raise ModelCheck("%s 不是正確的 zip（%s）" % (os.path.basename(path), e))


def moe_check_pdf(path, name):
    with open(path, "rb") as f:
        if f.read(5) != b"%PDF-":
            raise ModelCheck("%s 不是 PDF（下載到的可能是錯誤頁面）" % name)


def moe_build_cmd(raw, index):
    """建索引：這個 Python 有 openpyxl（與審訂表要的 pymupdf）→ None（直接在這裡建）；沒有 → uv 的臨時套件指令；也沒有 uv → Bad"""
    review = bool(glob.glob(os.path.join(raw, "polyphone10112*.pdf")))
    mods = ["openpyxl"] + (["pymupdf"] if review else [])
    try:
        for m in mods:
            __import__(m)
        return None
    except ImportError:
        pass
    uv = os.environ.get("TTS_POLYPHONE_UV", "").strip() or shutil.which("uv")
    if not uv or not os.path.isfile(uv) and not shutil.which(uv):
        raise Bad("建索引要臨時套件 openpyxl%s，要用 uv 執行：這台電腦找不到 uv（TTS_POLYPHONE_UV 或 PATH）。下載的檔已放好（%s）；裝 uv 後再執行一次"
                  " moe download --yes（不會重新下載，只建索引），或 uv run --no-project --python 3.12 --with openpyxl%s python -X utf8 -I -B %s moe-build --raw \"%s\" --out \"%s\""
                  % ("、pymupdf" if review else "", raw, " --with pymupdf==1.24.14" if review else "", os.path.abspath(__file__), raw, index))
    cmd = [uv, "run", "--no-project", "--python", "3.12", "--with", "openpyxl"] + (["--with", "pymupdf==1.24.14"] if review else [])
    return cmd + ["python", "-X", "utf8", "-I", "-B", os.path.abspath(__file__), "moe-build", "--raw", raw, "--out", index]


def moe_build(a, raw, index):
    """moe download 的最後一步：建索引（舊索引在新的建好之前不動：moe-build 寫到暫存檔再換上）"""
    import contextlib
    import io
    import subprocess
    cmd = moe_build_cmd(raw, index)
    model_emit(a, "build", "建索引（moe-build）：%s → %s%s" % (raw, index, "" if cmd is None else "（用 uv 的臨時套件 openpyxl；第一次會下載套件）"))
    if cmd is None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cmd_moe_build(argparse.Namespace(raw=raw, out=index))
        for ln in buf.getvalue().splitlines():
            model_emit(a, "build", ln.strip())
        return code
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             env=dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1", NO_COLOR="1"), **kw)
    except OSError as e:
        raise Bad("執行 uv 失敗（%s）：%s" % (type(e).__name__, e))
    try:
        for b in iter(p.stdout.readline, b""):
            ln = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", b.decode("utf-8", "replace")).rstrip()   # uv 的顏色碼拿掉
            if ln.strip():
                model_emit(a, "build", ln.strip())
        p.wait()
    except KeyboardInterrupt:
        p.kill()
        raise
    return p.returncode


def moe_local(a, src_dir):
    """--from：使用者自己下載的檔（zip 或解開的 xlsx、使用說明 PDF、審訂表 PDF）→ 和線上下載同樣的檔案清單（url＝本機檔）"""
    if not os.path.isdir(src_dir):
        raise Bad("--from 要是資料夾（放你下載的 dict_revised_….zip、dict_concised_….zip，或解開後的 .xlsx）：找不到 %s" % src_dir)
    names = os.listdir(src_dir)
    files, miss = [], []
    for d in MOE_DICTS:
        zips = sorted((n for n in names if re.fullmatch(d["zip"], n)), key=moe_file_key)
        xl = sorted((n for n in names if re.fullmatch(MOE_XLSX_RE[d["key"]], n)), key=moe_file_key)
        cand = [(moe_file_key(n)[0], "zip", n) for n in zips[-1:]] + [(moe_file_key(n)[0], "xlsx", n) for n in xl[-1:]]
        if not cand:
            miss.append("《%s》（%s 或解開後的 %s）" % (d["title"], d["zipname"] % "<版本編號>", d["xlsx"] % "<版本編號>"))
            continue
        _, kind, n = max(cand)
        ver = re.search(r"(\d+_\d+)", n).group(1)
        p = os.path.join(src_dir, n)
        files.append({"key": d["key"], "title": d["title"], "kind": kind, "name": n, "url": p, "size": os.path.getsize(p), "version": ver, "local": True})
        us = sorted((x for x in names if re.fullmatch(d["usage_re"], x)), key=moe_file_key)
        if us:
            p = os.path.join(src_dir, us[-1])
            files.append({"key": d["key"], "title": d["title"], "kind": "usage", "name": us[-1], "url": p, "size": os.path.getsize(p),
                          "version": ver, "local": True})
    if miss:
        raise Bad("%s 裡少了%s：從 %s 下載後放進這個資料夾（references/detect-data.md 有逐步說明）" % (src_dir, "、".join(miss), MOE_HOME))
    for n in sorted(x for x in names if re.fullmatch(r"polyphone10112.*\.pdf", x)):
        p = os.path.join(src_dir, n)
        files.append({"key": "review", "title": "國語一字多音審訂表", "kind": "review", "name": n, "url": p, "size": os.path.getsize(p), "version": None, "local": True})
    return files


def moe_preview(a, files, paths, base, test, local):
    installed = moe_raw_versions(paths["raw"]) if os.path.isdir(paths["raw"]) else {d["key"]: None for d in MOE_DICTS}
    imeta = moe_index_meta(paths["index"]) if os.path.isfile(paths["index"]) else None
    iver = moe_index_versions(imeta) if imeta else {}
    want = {f["key"]: f["version"] for f in files if f["kind"] in ("zip", "xlsx")}
    usage_have = all(os.path.isfile(os.path.join(paths["raw"], f["name"])) for f in files if f["kind"] == "usage")
    raw_current = all(installed.get(k) == v for k, v in want.items()) and (usage_have or local)
    index_current = bool(imeta) and all(iver.get(k) == v for k, v in want.items())
    todo = [f for f in files if not (raw_current and f["kind"] in ("zip", "xlsx", "usage"))] if not local else files
    for f in todo:
        f["have"] = 0 if local else (moe_have(f, paths) if os.path.isdir(paths["stage"]) else 0)
    size = sum(f["size"] or 0 for f in todo if not f.get("local"))
    have = sum(f["have"] for f in todo)
    need = max(size - have, 0) + sum(int((f["size"] or d["approx"]) * 1.1) for f in todo for d in MOE_DICTS
                                       if f["key"] == d["key"] and f["kind"] in ("zip", "xlsx")) + MOE_INDEX_EST + MODEL_DISK_MARGIN
    free = a.free_bytes if a.free_bytes is not None else free_bytes(paths["dest"])
    replace = [{"key": d["key"], "title": d["title"], "old": installed.get(d["key"]), "new": want.get(d["key"])} for d in MOE_DICTS
               if installed.get(d["key"]) and want.get(d["key"]) and installed[d["key"]] != want[d["key"]]]
    return {"source": MOE_HOME if not test else base + "index.html", "pages": [base + d["page"] for d in MOE_DICTS] if not local else [],
            "local": local, "from": a.from_dir if local else None,
            "files": [{k: f.get(k) for k in ("key", "title", "kind", "name", "url", "size", "version", "have")} for f in todo],
            "size": size, "have": have, "need": need, "free": free, "enough": free >= need, "license": MOE_LICENSE,
            "attribution": [moe_attribution(d, want.get(d["key"])) for d in MOE_DICTS], "dest": paths["dest"], "raw": paths["raw"],
            "index": paths["index"], "review": MOE_REVIEW, "no_distribute": MOE_NO_DIST, "replace": replace,
            "current": raw_current and index_current, "build_only": raw_current and not index_current, "versions": want,
            "index_versions": iver, "test_source": test}


def moe_preview_text(p):
    out = ["PREVIEW 教育部辭典（沒有下載；加 --yes 才下載）" if not p["local"] else "PREVIEW 教育部辭典（從 %s 放進來；加 --yes 才做）" % p["from"]]
    if not p["local"]:
        out.append("  來源：教育部「國語辭典公眾授權網」%s（下載頁：%s）" % (p["source"], "、".join(p["pages"])))
    out.append("  授權：%s（%s）：%s" % (p["license"]["name"], p["license"]["url"], p["license"]["note"]))
    out += ["  出處標示：%s" % x for x in p["attribution"]]
    if p["build_only"]:
        out.append("  檔案：%s 已有目前的版本（%s），只要建索引" % (p["raw"], "、".join(v for v in p["versions"].values())))
    for f in p["files"]:
        out.append("  %s：%s（%s）%s" % ({"zip": "資料檔", "xlsx": "資料檔", "usage": "使用說明", "review": "審訂表"}[f["kind"]], f["name"],
                                       human_size(f["size"]) if f["size"] is not None else "大小不明", "，已下載 %s（會續傳）" % human_size(f["have"]) if f["have"] else ""))
    for r in p["replace"]:
        out.append("  換版：《%s》%s → %s（新版核對通過、放好之後才刪舊版）" % (r["title"], r["old"], r["new"]))
    out += ["  放到：%s（原始檔）、%s（索引）" % (p["raw"], p["index"]),
            "  需要的磁碟空間：約 %s；目前可用 %s%s" % (human_size(p["need"]), human_size(p["free"]), "" if p["enough"] else "——不夠"),
            "  審訂表：%s（%s；%s）" % (p["review"]["title"], p["review"]["archive"], p["review"]["note"]),
            "  注意：%s" % p["no_distribute"]]
    return "\n".join(out)


def moe_install(a, files, parts, paths):
    """核對都通過之後：解出 xlsx → raw/（同一部辭典的舊版刪掉）、使用說明與審訂表 → raw/、寫來源紀錄；暫存資料夾刪掉"""
    import zipfile
    shutil.rmtree(paths["unpack"], ignore_errors=True)
    os.makedirs(paths["unpack"], exist_ok=True)
    staged = []                 # (暫存檔, raw 裡的檔名)
    for f in files:
        p = parts[f["name"]]
        if f["kind"] == "zip":
            d = next(x for x in MOE_DICTS if x["key"] == f["key"])
            members = moe_check_zip(p, d, f["version"])
            with zipfile.ZipFile(p) as z:
                for i, b in members:
                    t = os.path.join(paths["unpack"], b)
                    with z.open(i) as src, open(t, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
                    staged.append((t, b))
        elif f["kind"] == "xlsx":
            with open(p, "rb") as x:
                if x.read(4) != b"PK\x03\x04":
                    raise ModelCheck("%s 不是 Excel 檔（xlsx）" % f["name"])
            staged.append((p, f["name"]))
        else:
            moe_check_pdf(p, f["name"])
            staged.append((p, f["name"]))
    os.makedirs(paths["raw"], exist_ok=True)
    removed = []
    for t, b in staged:
        dst = os.path.join(paths["raw"], b)
        if os.path.abspath(t) != os.path.abspath(dst):
            if f_local(files, t):
                shutil.copy2(t, dst + ".tmp")
                os.replace(dst + ".tmp", dst)
            else:
                os.replace(t, dst)
    for f in files:
        if f["kind"] not in ("zip", "xlsx"):
            continue
        pre = next(d["prefix"] for d in MOE_DICTS if d["key"] == f["key"])
        for old in glob.glob(os.path.join(paths["raw"], "*")):     # 同一部辭典的其他版本（含它附的「欄位說明」）
            m = re.fullmatch(re.escape(pre) + r"(\d+_\d+)(?:_.*)?\.xlsx", os.path.basename(old))
            if m and m.group(1) != f["version"]:
                os.remove(old)
                removed.append(os.path.basename(old))
    rec = {"how": "moe download --from" if any(f.get("local") for f in files) else "moe download", "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "portal": MOE_HOME, "license": MOE_LICENSE["name"], "license_url": MOE_LICENSE["url"],
           "files": [{"name": f["name"], "kind": f["kind"], "version": f["version"], "size": f["size"],
                      "url": None if f.get("local") else f["url"]} for f in files],
           "attribution": [moe_attribution(d, next((f["version"] for f in files if f["key"] == d["key"]), None)) for d in MOE_DICTS],
           "note": MOE_NO_DIST}
    if os.path.isfile(os.path.join(paths["raw"], MOE_SOURCE_FILE)):
        try:
            prev = json.load(open(os.path.join(paths["raw"], MOE_SOURCE_FILE), encoding="utf-8"))
            names = {f["name"] for f in files}
            rec["files"] += [x for x in prev.get("files", []) if x.get("name") not in names and os.path.isfile(os.path.join(paths["raw"], x.get("name", "")))]
        except (OSError, ValueError, AttributeError):
            pass
    write(os.path.join(paths["raw"], MOE_SOURCE_FILE), json.dumps(rec, ensure_ascii=False, indent=1) + "\n")
    shutil.rmtree(paths["stage"], ignore_errors=True)
    return removed


def f_local(files, path):
    return any(f.get("local") and os.path.abspath(f["url"]) == os.path.abspath(path) for f in files)


def cmd_moe_download(a):
    dest = os.path.abspath(a.dest or moe_dir_default())
    paths = moe_paths(dest)
    local = bool(a.from_dir)
    if os.path.exists(dest) and not os.path.isdir(dest):
        raise Bad("目的地 %s 是檔案，不是資料夾：用 --dest 指定別的位置" % dest)
    try:
        if local:
            base, test = None, False
            files = moe_local(a, os.path.abspath(a.from_dir))
        else:
            base, test = moe_source(a)
            model_emit(a, "check", "讀教育部下載頁，找目前的檔名與大小…（只讀網頁，還沒下載）")
            files = moe_discover(a, base)
    except ModelNet as e:
        model_emit(a, "error", "ERR %s" % e, code=MODEL_EXIT_NET)
        return MODEL_EXIT_NET
    except ModelCheck as e:
        model_emit(a, "error", "ERR %s" % e, code=MODEL_EXIT_CHECK)
        return MODEL_EXIT_CHECK
    pv = moe_preview(a, files, paths, base, test, local)
    if pv["current"] and not local:
        model_emit(a, "exists", "OK moe 已經是最新版本（%s）：%s（沒有重新下載）" % ("、".join("%s %s" % (d["title"], pv["versions"][d["key"]]) for d in MOE_DICTS), paths["index"]),
                   dest=dest, index=paths["index"], versions=pv["versions"])
        return 0
    if not a.yes:
        model_emit(a, "preview", moe_preview_text(pv), **pv)
        return 0
    if not pv["enough"]:
        raise Bad("磁碟空間不夠：%s 所在的磁碟可用 %s，需要約 %s。清出空間，或用 --dest 放到別的磁碟" % (dest, human_size(pv["free"]), human_size(pv["need"])))
    t0 = time.time()
    todo = [f for f in files if any(x["name"] == f["name"] for x in pv["files"])]
    total = pv["size"]
    removed = []
    try:
        if todo:
            model_emit(a, "start", "下載教育部辭典：%s → %s（%s%s）" % (pv["source"] if not local else a.from_dir, paths["raw"], human_size(total),
                       "，從 %s 續傳" % human_size(pv["have"]) if pv["have"] else ""), done=pv["have"], total=total, dest=dest)
            parts, done = {}, 0
            for f in todo:
                if f.get("local"):
                    parts[f["name"]] = f["url"]
                    continue
                parts[f["name"]] = moe_fetch(a, f, paths, done, total)
                done += f["size"] or os.path.getsize(parts[f["name"]])
            model_emit(a, "verify", "核對 zip 結構與必要檔…", done=total, total=total)
            for f in todo:
                if f["kind"] == "zip":
                    moe_check_zip(parts[f["name"]], next(d for d in MOE_DICTS if d["key"] == f["key"]), f["version"])
                    if not f.get("local") and f["size"] is not None and os.path.getsize(parts[f["name"]]) != f["size"]:
                        raise ModelCheck("%s 大小不符（%s bytes，預期 %s）" % (f["name"], format(os.path.getsize(parts[f["name"]]), ","), format(f["size"], ",")))
                elif f["kind"] in ("usage", "review"):
                    moe_check_pdf(parts[f["name"]], f["name"])
            model_emit(a, "unpack", "核對通過；解出 Excel、放進 %s…" % paths["raw"])
            removed = moe_install(a, todo, parts, paths)
            if removed:
                model_emit(a, "unpack", "換版：已刪掉舊版 %s" % "、".join(removed), removed=removed)
    except KeyboardInterrupt:
        model_emit(a, "error", "中斷：已下載的部分保留在 %s，再執行同一個指令會續傳" % paths["stage"], code=MODEL_EXIT_INTERRUPT)
        return MODEL_EXIT_INTERRUPT
    except ModelNet as e:
        model_emit(a, "error", "ERR %s" % e, code=MODEL_EXIT_NET)
        return MODEL_EXIT_NET
    except ModelCheck as e:
        shutil.rmtree(paths["stage"], ignore_errors=True)       # 核對不過：暫存檔一律刪掉（不從壞檔續傳；raw/ 與舊索引沒動）
        model_emit(a, "error", "ERR %s。已刪掉暫存檔；raw/ 與舊的索引沒有動。再執行一次會重新下載" % e, code=MODEL_EXIT_CHECK)
        return MODEL_EXIT_CHECK
    except OSError as e:
        model_emit(a, "error", "ERR 寫檔失敗（%s：%s）：已下載的部分保留，處理後再執行一次會續傳" % (type(e).__name__, e), code=2)
        return 2
    if a.no_build:
        model_emit(a, "done", "OK moe download：檔案已放到 %s（沒有建索引：--no-build）。建索引：moe-build --raw \"%s\" --out \"%s\"" % (paths["raw"], paths["raw"], paths["index"]),
                   dest=dest, index=None, raw=paths["raw"], versions=pv["versions"], seconds=round(time.time() - t0, 1))
        return 0
    try:
        code = moe_build(a, paths["raw"], paths["index"])
    except KeyboardInterrupt:
        model_emit(a, "error", "中斷：檔案已放到 %s；再執行同一個指令會直接建索引（不重新下載）" % paths["raw"], code=MODEL_EXIT_INTERRUPT)
        return MODEL_EXIT_INTERRUPT
    except Bad as e:
        model_emit(a, "error", "ERR %s" % e, code=2)
        return 2
    if code != 0:
        model_emit(a, "error", "ERR 建索引沒有成功（moe-build exit %s）：檔案已放到 %s，舊的索引沒有動。看上面的訊息處理後，再執行一次 moe download --yes（不重新下載）"
                   % (code, paths["raw"]), code=2)
        return 2
    default = os.path.abspath(dest) == os.path.abspath(moe_dir_default())
    model_emit(a, "done", "OK moe download：教育部辭典 %s，索引 %s（%.0f 秒）\n%s" % (
        "、".join("%s %s" % (d["title"], pv["versions"][d["key"]]) for d in MOE_DICTS), paths["index"], time.time() - t0,
        "之後 detect 不用另外設定（找索引的順序：--moe → 專案 <workdir>/moe/index.json → 這個共用區的索引）；讀音標準 moe-strict 可以用了" if default else
        "這不是預設位置：detect 要加 --moe \"%s\"" % paths["index"]),
        dest=dest, index=paths["index"], raw=paths["raw"], versions=pv["versions"], removed=removed, seconds=round(time.time() - t0, 1))
    return 0


def cmd_moe_status(a):
    """有沒有教育部索引、哪一份會被用、版本、建立時間、來源（不連網）：找到 exit 0、沒有 exit 1"""
    rows = []
    for p, src, explicit in moe_candidates(a.moe, a.workdir):
        meta = moe_index_meta(p) if os.path.isfile(p) else None
        raw = os.path.join(os.path.dirname(p), "raw")
        rv = moe_raw_versions(raw) if os.path.isdir(raw) else {}
        usage = sorted(n for n in os.listdir(raw) if re.fullmatch(MOE_USAGE_RE, n)) if os.path.isdir(raw) else []
        s = (meta or {}).get("sources") or {}
        rows.append({"index": p, "source": src, "explicit": explicit, "exists": os.path.isfile(p), "readable": meta is not None,
                     "built_at": (meta or {}).get("built_at"), "versions": moe_index_versions(meta) if meta else {},
                     "words": {k: (s.get(k) or {}).get("words") for k in ("dict", "concised")} if meta else {},
                     "review": bool((s.get("review") or {}).get("file")) if meta else False,
                     "download": (meta or {}).get("download"), "raw": raw if os.path.isdir(raw) else None, "raw_versions": rv, "usage": usage})
    p, src = moe_find(a.moe, a.workdir)
    use = next((r for r in rows if r["index"] == p), None)
    ok = bool(use and use["exists"] and use["readable"])
    if a.json:
        print(json.dumps({"ok": ok, "index": p if ok else None, "source": src if ok else None, "candidates": rows,
                          "default": os.path.join(moe_dir_default(), "index.json"), "download": True, "portal": MOE_HOME,
                          "license": MOE_LICENSE, "review": MOE_REVIEW}, ensure_ascii=False))
        return 0 if ok else 1
    for r in rows:
        if not r["exists"]:
            print("－   %s［%s］：沒有" % (r["index"], r["source"]))
            continue
        if not r["readable"]:
            print("BAD %s［%s］：讀不懂（不是 moe-build 產生的索引，或檔案壞了）：重新建索引" % (r["index"], r["source"]))
            continue
        v = r["versions"]
        print("OK  %s［%s］" % (r["index"], r["source"]))
        print("      版本：修訂本 %s、簡編本 %s；建立 %s；審訂表 %s；%s" % (
            v.get("dict") or "?", v.get("concised") or "?", r["built_at"] or "?", "有" if r["review"] else "沒有（moe_review 欄為 -）",
            "來源 %s（%s 下載）" % (r["download"].get("how"), r["download"].get("downloaded_at")) if r["download"] else "來源：手動放的檔（moe-build）"))
        if r["raw"]:
            diff = [k for k in v if r["raw_versions"].get(k) and r["raw_versions"][k] != v[k]]
            print("      原始檔：%s（使用說明：%s）%s" % (r["raw"], "、".join(r["usage"]) or "沒有——使用說明要求完整保留，請一併放進來",
                                            "；raw/ 裡的版本和索引不同，重新建索引：moe-build" if diff else ""))
    if ok:
        print("OK detect 會用：%s（%s）；讀音標準 moe-strict 可以用。教育部有沒有新版本：moe download（預覽會比對版本）" % (p, src))
    elif p:
        print("MISSING %s 指定的 %s %s：detect 會停下" % (src, p, "不存在" if not os.path.isfile(p) else "讀不懂"))
    else:
        print("MISSING 找不到教育部索引：polyphone.py moe download 先看來源、授權、大小，加 --yes 下載並建索引（手動下載見 references/detect-data.md）")
    return 0 if ok else 1


def load_moe(path):
    """教育部索引（moe-build 產生）→ dict；path 為 none → None（只用 g2pW）"""
    if path in ("", "none"):
        return None
    try:
        return json.load(open(path, encoding="utf-8"))
    except OSError as e:
        raise Bad("讀不到教育部索引 %s（%s）：一鍵下載並建索引用 moe download（先預覽，加 --yes 才下載）、手動下載後用 moe-build"
                  "（references/detect-data.md），或 --moe none 只用 g2pW" % (path, e))


def moe_lookup(moe, s, k):
    """辭典（修訂本＋簡編本）裡包含 s[k] 的最長詞條（2 字以上）→ (詞（同長多個以 / 分隔）, 該字讀音 sorted list, 競爭讀音 set)；
    查不到 → ("-", [], set())。競爭讀音＝其他包含 s[k]、但伸出最長詞條範圍的較短詞條給的讀音（例「不能為了」：最長「不能為」，「為了」伸出去）"""
    D, C = moe["dict"], moe["concised"]
    best, other = None, set()
    for L in range(min(MOE_MAXLEN, len(s)), 1, -1):
        hits = []
        for st in range(max(0, k - L + 1), min(k, len(s) - L) + 1):
            ents = D.get(s[st:st + L], []) + C.get(s[st:st + L], [])
            if ents:
                hits.append((st, {e[0].split(" ")[k - st] for e in ents}))
        if not hits:
            continue
        if best is None:
            best = (L, hits)
        else:
            lo, hi = min(st for st, _ in best[1]), max(st for st, _ in best[1]) + best[0]
            for st, rds in hits:
                if st < lo or st + L > hi:
                    other |= rds
    if best is None:
        return "-", [], set()
    L, hits = best
    rds = set().union(*(r for _, r in hits))
    return "/".join(s[st:st + L] for st, _ in hits), sorted(rds), other - rds


def moe_base(word, readings, contested, g2pw):
    """→ 預期讀音那一層：moe-dict（採用教育部讀音）或 g2pw[:原因]。
    只看最長匹配、不斷詞，2 字詞常跨詞誤配（「找得到」配到「得到」、「其中的」配到「中的」）：2 字詞與 g2pW 不同時不採用（g2pw:conflict）；
    3 字以上但有競爭讀音時也不採用（g2pw:contested）。一讀且與 g2pW 相同 → moe-dict（教育部確認）"""
    if len(readings) != 1:
        return "g2pw"
    if readings[0] == bopo(g2pw):
        return "moe-dict"
    if len(word.split("/")[0]) < 3:
        return "g2pw:conflict"
    return "g2pw:contested" if contested else "moe-dict"


def moe_used(r):
    """detect 列 → judge_reading 的 moe 參數（只有 base＝moe-dict 才用教育部讀音）"""
    return r.get("moe", "-") if r.get("base") == "moe-dict" else "-"


def moe_review(moe, c, n=3):
    """審訂表對 c 的規範 → `讀音（例詞…）／…`"""
    items = moe.get("review", {}).get(c)
    if not items:
        return "-"
    return "／".join("%s%s（%s）" % (x["r"], "［%s］" % x["note"] if x["note"] else "", "、".join(x["ex"].split("、")[:n]) or "-") for x in items)


def cmd_detect(a):
    t0 = time.time()
    rules, lex = policy_rows(a), lexicon_rows(a, a.engine)
    default = [r for r in lex if r["status"] == DEFAULT_STATUS]
    pages = [p for path in a.inputs for p in pages_of(path)]
    moe = load_moe(a.moe)
    if STANDARD == "moe-strict" and moe is None:
        raise NoMoe("沒有教育部資料，無法用嚴格模式（moe-strict）：--moe none。先照 references/detect-data.md 建索引，或改用 --standard common")
    if a.g2pw_from:  # 沿用既有 detect TSV 的 g2pW 結果（稿件沒改、只重算預期讀音時；省掉 g2pW 的時間）
        old = {}
        for r in tsv_rows(a.g2pw_from, DETECT_COLS_MIN):
            old.setdefault((r["unit"], r["page"], int(r["sent"])), [r["sentence"], {}])[1][int(r["pos"])] = r["g2pw"]
        poly = set(RISK)

        def conv(batch_keys):
            out = []
            for unit, page, n, s in batch_keys:
                o = old.get((unit, page, n), [s, {}])
                if o[0] != s.replace("\n", " ").replace("\r", " ").replace("\t", " "):
                    raise Bad("%s %s 第 %d 句與 %s 不同（稿件改過）：不能沿用 g2pW，拿掉 --g2pw-from 重跑" % (unit, page, n, a.g2pw_from))
                out.append([o[1].get(k) for k in range(len(s))])
            return out
    else:
        g2p, poly = g2pw_converter(model_resolve(a.model, a.workdir))

        def conv(batch_keys):
            return g2p([x[3] for x in batch_keys])
    sents = []  # (unit, page, 句號, 句起點, 句子, 該頁詞表覆蓋 {頁位置: (詞條, 替換字, 讀音)})
    for unit, page, text in pages:
        cover = {}
        for rows in (default, lex):  # 先記預設會套的；其他 status 的列只補沒被覆蓋的位置
            for i, r in substitute(rows, text)[1]:
                rd = r["reading"].split()
                for k, (x, y) in enumerate(zip(r["src"], r["dst"])):
                    if x != y and i + k not in cover:
                        cover[i + k] = (r, y, rd[k] if len(rd) == len(r["src"]) else "-")
        for n, at, s in sentences(text):
            if any(c in poly for c in s):
                sents.append((unit, page, n, at, s, cover))
    print("detect：%d 頁、%d 句含高風險字（%s）" % (len(pages), len(sents), "、".join(sorted({p[0] for p in pages}))[:200]), flush=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    n_pos = n_cov = n_moe = 0
    seen = set()
    with open(a.out + ".tmp", "w", encoding="utf-8", newline="") as w:
        w.write(tsv_line(DETECT_COLS))
        w.write("# detect-moe %s\n" % (os.path.basename(a.moe) if moe else "none"))
        w.write("# detect-standard %s\n" % STANDARD)
        n_lexwarn = 0
        for b in range(0, len(sents), 200):
            chunk = sents[b:b + 200]
            for (unit, page, n, at, s, cover), res in zip(chunk, conv([(x[0], x[1], x[2], x[4]) for x in chunk])):
                for k, c in enumerate(s):
                    if c not in poly or not res[k]:
                        continue
                    r, y, rd = cover.get(at + k, (None, "-", "-"))
                    mw, mr, other = moe_lookup(moe, s, k) if moe else ("-", [], set())
                    mrs = "/".join(mr) or "-"
                    base = moe_base(mw, mr, other, res[k])
                    exp, src, acc = judge_reading(rules, s, k, res[k], rd, mrs if base == "moe-dict" else "-")
                    lexs = "%s→%s" % (r["src"], r["dst"]) if r else "-"
                    if STANDARD == "moe-strict" and rd not in ("", "-") and len(mr) == 1 and bopo(rd) != mr[0]:
                        n_lexwarn += 1  # 嚴格模式：詞表讀音與教育部不同
                        print("WARN 嚴格模式：%s %s「%s」詞表讀音 %s 與教育部（%s）%s 不同" % (unit, page, mark(s, k)[:40], rd, mw, mr[0]), file=sys.stderr)
                    w.write(tsv_line([unit, page, n, k, at + k, c, bopo(res[k]), exp, src, "/".join(sorted(acc - {exp})) or "-",
                                      lexs, r["status"] if r else "-", y, rd, s,
                                      base, mw, mrs, moe_review(moe, c) if moe else "-"]))
                    n_pos += 1; n_cov += bool(r); n_moe += base == "moe-dict"; seen.add((unit, page, at + k))
            print("  %d/%d 句 %d 秒" % (b + len(chunk), len(sents), time.time() - t0), flush=True)
        w.write("# detect %s：%d 頁、%d 句、%d 處（詞表覆蓋 %d；預期讀音 moe-dict %d、g2pw %d）、%.0f 秒%s\n" % (
            time.strftime("%Y-%m-%dT%H:%M:%S%z"), len(pages), len(sents), n_pos, n_cov, n_moe, n_pos - n_moe, time.time() - t0,
            "；g2pW 沿用 %s" % os.path.basename(a.g2pw_from) if a.g2pw_from else ""))
    os.replace(a.out + ".tmp", a.out)
    for unit, page, text in pages:  # 詞表替換到的字 g2pW 沒標（不在高風險字表或 g2pW 不當破音字）→ verify 驗不到
        for i, r in substitute(lex, text)[1]:
            for k, (x, y) in enumerate(zip(r["src"], r["dst"])):
                if x != y and (unit, page, i + k) not in seen:
                    print("WARN %s %s 第 %d 字「%s」在詞表（%s）但 detect 沒列：verify 驗不到" % (unit, page, i + k, x, r["src"]), file=sys.stderr)
    print("OK %s：%d 處（詞表覆蓋 %d；預期讀音 moe-dict %d、g2pw %d）、讀音標準 %s%s、%.0f 秒" % (
        a.out, n_pos, n_cov, n_moe, n_pos - n_moe, STANDARD, "（詞表讀音與教育部不同 %d 處）" % n_lexwarn if STANDARD == "moe-strict" else "", time.time() - t0))
    return 0


# ── 配速層（1.2.1）：所有 TTS 服務的合成請求都走這裡（同一個類別 Pace，各服務一組預設）——
#    edge-tts：verify、media voice／verify、C 重配音（synth_edge），adapters/edge-tts/tts-edge.sh（edge-pace 子指令）、
#              讀音校正工具的單句重合成（edge_cli_run）。edge-tts 是非官方客戶端，微軟沒有公開限速規則；預設值是實測
#              （references/engines/edge-tts.md〈配速〉）。
#    Azure：azure_tts.synth（C 整支重配音、自驗參考音、讀音校正的單句重合成）；預設值依方案（F0／S0，官方限制，見 AZURE_PLANS） ──
EDGE_JOBS = 2          # 同時請求數上限                         --jobs       TTS_POLYPHONE_EDGE_JOBS
EDGE_GAP = 0.5         # 相鄰兩次請求開始的最短間隔（秒）         --edge-gap   TTS_POLYPHONE_EDGE_GAP
EDGE_STOP = 6          # 連續幾句（各自重試後）都失敗就停下         --edge-stop  TTS_POLYPHONE_EDGE_STOP
EDGE_TRIES = 4         # 每句最多送幾次（失敗後的等待由配速層決定；同一句的重試不疊加放慢）
EDGE_SLOW_BASE = 1.0   # 放慢時的間隔基準（秒）：max(間隔, 這個值) × 放慢倍數
EDGE_SLOW_MAX = 8      # 放慢倍數上限（每失敗一次加倍）；實測：上限 32 時一個一直失敗的聲音會把整批拖到每 32 秒一次
EDGE_RECOVER = 3       # 連續成功幾次後放慢倍數減半
EDGE_TIMEOUT = 60      # 每次請求的讀取逾時（秒）
EDGE_REPORT = 15.0     # 進度至少隔幾秒印一次
EDGE_CONTROL = "測試一下。"   # 連續失敗時的對照句（DEFAULT_VOICE、+0%）：對照有音訊＝服務正常，是這個聲音／這些句子給不出音訊
EDGE_UNSUPPORTED = {}  # {聲音: 不給的語速}：本行程內實測到「非預設語速沒有音訊、+0% 有」的聲音
EDGE_FAILED = set()    # 本行程內已經重試到底仍失敗的 (聲音, 語速, 文字)：同一個指令裡不再重送（下次執行會再試）
# Azure 方案別預設（同時數, 最短間隔秒, 連續失敗停下）。來源：Microsoft Learn〈Speech service quotas and limits〉
#   https://learn.microsoft.com/en-us/azure/ai-services/speech-service/speech-services-quotas-and-limits
#   （頁面 updated_at 2026-12-15，2026-12-28 查證）：即時 TTS——F0「20 transactions per 60 seconds」（不可調）；
#   S0「30 transactions per second (TPS) (default value)」（可調到 1,000）；頁面沒有寫並行數上限與 Retry-After。
#   F0 取每 3.2 秒一次（略低於每 3 秒）、一次一個；S0 取同時 4、間隔 0.05 秒（每秒最多 20 次，低於預設 30）。
AZURE_PLANS = {"f0": (1, 3.2, 3), "s0": (4, 0.05, 3)}
AZURE_PLAN = "f0"      # 預設當免費層（保守）；付費層用 --azure-plan s0 或 TTS_POLYPHONE_AZURE_PLAN=s0
AZURE_RETRY_AFTER_MAX = 60.0   # Retry-After 最多照等這麼久（秒）


class EdgeStop(Exception):
    """合成停下。kind：blocked＝連續失敗而且對照也失敗（服務暫時擋下或網路）；unsupported＝這個聲音不給這個語速（+0% 才有音訊）。
    已合成的都在快取裡，重跑只補沒有的"""

    def __init__(self, msg, kind, voice=None, rate=None):
        super().__init__(msg)
        self.kind, self.voice, self.rate = kind, voice, rate


def speakable(t):
    """有沒有可以唸的字（文字、數字）。只有標點、空白、符號的句子 edge-tts 一律回 NoAudioReceived，不送"""
    return any(c.isalnum() for c in t)


def _pace_num(v, env, cast, lo, default, what):
    if v is None:
        s = os.environ.get(env, "").strip()
        if not s:
            return default
        v, what = s, "環境變數 %s" % env
    try:
        x = cast(v)
    except (TypeError, ValueError):
        raise Bad("%s 要是數字：%s" % (what, v))
    if x < lo:
        raise Bad("%s 不能小於 %s：%s" % (what, lo, v))
    return x


class Pace:
    """配速：同時請求數上限、相鄰請求最短間隔；失敗一次放慢一倍（上限 EDGE_SLOW_MAX），連續成功 EDGE_RECOVER 次減半；
    服務要求等（Retry-After）就照等；連續 stop 句（各自重試後）都失敗 → EdgeStop(blocked)。參數 → 環境變數 → 預設"""

    def __init__(self, name, env, defaults, jobs=None, gap=None, stop=None, clock=None, sleep=None, out=None, names=None):
        n = names or ("--jobs", "--edge-gap", "--edge-stop")
        self.name = name
        self.jobs = _pace_num(jobs, env + "_JOBS", int, 1, defaults[0], n[0])
        self.gap = _pace_num(gap, env + "_GAP", float, 0.0, defaults[1], n[1])
        self.stop = _pace_num(stop, env + "_STOP", int, 1, defaults[2], n[2])
        self.clock, self.sleep = clock or time.monotonic, sleep or time.sleep
        self.out = out if out is not None else sys.stderr
        self.slow, self.ok_run, self.fail_run, self.next_at = 1.0, 0, 0, 0.0
        self.sent = self.req_fail = self.slowed = 0
        self.t0 = self.clock()
        self.last_report = None
        import threading
        self._tlock = threading.Lock()
        self.sem = threading.BoundedSemaphore(self.jobs)  # 同步呼叫（Azure、edge-tts CLI）的同時數上限；非同步的 synth_edge 另用 asyncio.Semaphore

    def interval(self):
        return self.gap if self.slow <= 1 else max(self.gap, EDGE_SLOW_BASE) * self.slow

    def _take(self):
        """→ 要等幾秒；同時把下一個請求可以開始的時間往後推"""
        now = self.clock()
        start = max(now, self.next_at)
        self.next_at = start + self.interval()
        self.sent += 1
        return start - now

    def slot(self):
        """同步版：等到可以送下一個請求"""
        with self._tlock:
            w = self._take()
        if w > 0:
            self.sleep(w)

    async def aslot(self, lock):
        import asyncio
        async with lock:
            w = self._take()
            if w > 0:
                await asyncio.sleep(w)

    def ok(self):
        self.ok_run += 1
        if self.slow > 1 and self.ok_run >= EDGE_RECOVER:
            self.slow, self.ok_run = max(1.0, self.slow / 2), 0

    def bad(self, wait=None, double=True):
        """一次請求失敗：放慢一倍（double＝False：同一句的重試，不再疊加）；wait＝服務要求等的秒數（Retry-After），有就至少等這麼久"""
        self.req_fail += 1
        self.ok_run = 0
        if double and self.slow < EDGE_SLOW_MAX:
            self.slowed += 1
        if double:
            self.slow = min(self.slow * 2, EDGE_SLOW_MAX)
        self.next_at = max(self.next_at, self.clock() + self.interval())
        if wait:
            self.next_at = max(self.next_at, self.clock() + min(float(wait), AZURE_RETRY_AFTER_MAX))

    def text_ok(self):
        self.fail_run = 0

    def text_failed(self, voice=None, rate=None):
        self.fail_run += 1
        if self.fail_run >= self.stop:
            raise EdgeStop("%s 連續 %d 句合成失敗（每句重試 %d 次、已自動放慢到每 %.0f 秒一次）：服務暫時擋下或網路不穩，已停下。"
                           "已合成的都在快取裡，稍後重跑會接著做（只補沒有的）；一直這樣就把間隔調大（%s）"
                           % (self.name, self.fail_run, EDGE_TRIES, self.interval(),
                              "--edge-gap 或 TTS_POLYPHONE_EDGE_GAP" if self.name == "edge-tts" else "TTS_POLYPHONE_AZURE_GAP"),
                           "blocked", voice, rate)

    def report(self, done, total, failed, t_start=None, force=False):
        """進度：這一批的完成數、目前速度與預估剩餘時間（至少隔 EDGE_REPORT 秒一行；t_start＝這一批開始的時間）"""
        now = self.clock()
        if not force and (self.last_report is not None and now - self.last_report < EDGE_REPORT):
            return
        if self.last_report is None and not force and now - (t_start if t_start is not None else self.t0) < EDGE_REPORT:
            return
        self.last_report = now
        el = max(now - (t_start if t_start is not None else self.t0), 1e-6)
        speed = done / el * 60
        left = (total - done) / (done / el) if done else None
        print("  %s：%d/%d 句（失敗 %d）、%.0f 秒、每分鐘 %.1f 句、剩約 %s；同時 %d、間隔 %.1f 秒%s" % (
            self.name, done, total, failed, el, speed, "-" if left is None else ("%.0f 分" % (left / 60) if left >= 90 else "%.0f 秒" % left),
            self.jobs, self.interval(), "（失敗後放慢 ×%g）" % self.slow if self.slow > 1 else ""), file=self.out, flush=True)

    def summary(self):
        return {"service": self.name, "jobs": self.jobs, "gap": self.gap, "stop": self.stop, "requests": self.sent, "request_fail": self.req_fail,
                "slowed": self.slowed, "seconds": round(self.clock() - self.t0, 1)}

    # 跨行程（tts-edge.sh 每頁呼叫一次 edge-pace）：狀態寫在檔案裡，時間用牆上時鐘
    def load(self, path):
        try:
            st = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            return self
        self.slow = float(st.get("slow", 1.0)); self.ok_run = int(st.get("ok_run", 0)); self.fail_run = int(st.get("fail_run", 0))
        self.next_at = float(st.get("next_at", 0.0)); self.sent = int(st.get("sent", 0)); self.req_fail = int(st.get("request_fail", 0))
        return self

    def save(self, path):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"slow": self.slow, "ok_run": self.ok_run, "fail_run": self.fail_run, "next_at": self.next_at,
                       "sent": self.sent, "request_fail": self.req_fail}, f)
        os.replace(tmp, path)


class EdgePace(Pace):
    """edge-tts 的配速（--jobs／--edge-gap／--edge-stop → TTS_POLYPHONE_EDGE_* → EDGE_JOBS／EDGE_GAP／EDGE_STOP）"""

    def __init__(self, jobs=None, gap=None, stop=None, **kw):
        super().__init__("edge-tts", "TTS_POLYPHONE_EDGE", (EDGE_JOBS, EDGE_GAP, EDGE_STOP), jobs, gap, stop, **kw)


def azure_plan(plan=None):
    """Azure 方案：--azure-plan → TTS_POLYPHONE_AZURE_PLAN → f0（保守）"""
    v = (plan or os.environ.get("TTS_POLYPHONE_AZURE_PLAN", "") or AZURE_PLAN).strip().lower()
    if v not in AZURE_PLANS:
        raise Bad("Azure 方案要寫 f0（免費）或 s0（標準）：%s" % v)
    return v


class AzurePace(Pace):
    """Azure 的配速：預設依方案（AZURE_PLANS）；TTS_POLYPHONE_AZURE_JOBS／_GAP／_STOP 可直接覆寫"""

    def __init__(self, plan=None, jobs=None, gap=None, stop=None, **kw):
        self.plan = azure_plan(plan)
        super().__init__("Azure", "TTS_POLYPHONE_AZURE", AZURE_PLANS[self.plan], jobs, gap, stop,
                         names=("TTS_POLYPHONE_AZURE_JOBS", "TTS_POLYPHONE_AZURE_GAP", "TTS_POLYPHONE_AZURE_STOP"), **kw)

    def summary(self):
        return dict(super().summary(), plan=self.plan)


PACE = None     # 本行程共用的 edge-tts 配速（讀音校正工具的單句重合成）
AZ_PACE = None  # 本行程共用的 Azure 配速（azure_tts.synth 沒拿到 pace 時用它；讀音校正工具的單句重合成）


def edge_pace(jobs=None, gap=None, stop=None):
    """本行程共用的 edge-tts 配速層（第一次呼叫時依參數 → 環境變數 → 預設建立）"""
    global PACE
    if PACE is None:
        PACE = EdgePace(jobs, gap, stop)
    return PACE


def azure_pace(plan=None):
    """本行程共用的 Azure 配速層（同上；方案 --azure-plan → TTS_POLYPHONE_AZURE_PLAN → f0）"""
    global AZ_PACE
    if AZ_PACE is None or (plan and azure_plan(plan) != AZ_PACE.plan):
        AZ_PACE = AzurePace(plan)
    return AZ_PACE


def edge_cli_run(cmd, out, timeout=90, pace=None, **kw):
    """用 edge-tts CLI（或 python -m edge_tts）合成一個檔，走配速層：最多 EDGE_TRIES 次，失敗就放慢 → (成功?, 最後的錯誤訊息)。
    cmd 不含 --write-media；out 是要寫的 mp3（失敗時刪掉）"""
    import subprocess
    pace = pace or edge_pace()
    msg = ""
    for attempt in range(EDGE_TRIES):
        try:
            with pace.sem:
                pace.slot()
                p = subprocess.run(list(cmd) + ["--write-media", str(out)], capture_output=True, timeout=timeout, **kw)
            if p.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 0:
                pace.ok(); pace.text_ok()
                return True, ""
            lines = p.stderr.decode("utf-8", "replace").strip().splitlines()
            msg = "edge-tts 失敗（exit %d）：%s" % (p.returncode, lines[-1] if lines else "沒有音訊")
        except (OSError, subprocess.TimeoutExpired) as ex:
            msg = "edge-tts 沒有完成（%s）" % type(ex).__name__
        pace.bad(double=attempt == 0)
        try:
            os.remove(out)
        except OSError:
            pass
    try:
        pace.text_failed()
    except EdgeStop as e:
        msg = "%s（%s）" % (msg, e)
    return False, msg


def cmd_edge_pace(a):
    """tts-edge.sh 用：wait＝等到可以送下一個請求；ok／fail＝回報這次的結果（fail 連續達門檻 → exit 75）"""
    pace = EdgePace(a.jobs, a.edge_gap, a.edge_stop, clock=time.time).load(a.state)
    rc = 0
    if a.pace_cmd == "wait":
        pace.slot()
    elif a.pace_cmd == "ok":
        pace.ok(); pace.text_ok()
    else:
        pace.bad()
        try:
            pace.text_failed()
        except EdgeStop as e:
            print("ERR %s" % e, file=sys.stderr)
            rc = 75
    pace.save(a.state)
    return rc


# ── 合成轉接（verify 用）：每個引擎提供「合成一句＋字級時間戳」 ──

def cache_key(voice, rate, text):
    import hashlib
    s = "%s\n%s" % (voice, text) if rate == "+0%" else "%s\n%s\n%s" % (voice, rate, text)
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def synth_edge(texts, voice, rate, cache, jobs=None, pace=None):
    """edge-tts 合成（含 WordBoundary），同文字同聲音只合成一次 → ({text: (mp3, words)}, 新合成數, 失敗 [text])；
    words＝[(起點秒, 長度秒, 文字)]。走配速層（pace；沒給就用 jobs 建一個，jobs 也可以直接是 EdgePace）。
    沒有可以唸的字的句子不送、算失敗；沒有音訊不寫快取。停下（EdgeStop）時已合成的都在快取裡"""
    import asyncio
    import edge_tts
    if pace is None:
        pace = jobs if isinstance(jobs, EdgePace) else EdgePace(jobs)
    os.makedirs(cache, exist_ok=True)

    def have(t, r):
        k = cache_key(voice, r, t)
        mp3 = os.path.join(cache, k + ".mp3")  # 1.2.0 可能把空的 mp3 當成功快取：空的不算，重新合成
        return os.path.exists(mp3) and os.path.getsize(mp3) > 0 and os.path.exists(os.path.join(cache, k + ".json"))
    todo = [t for t in dict.fromkeys(texts) if not have(t, rate)]
    fail = [t for t in todo if not speakable(t)]
    for t in fail:
        print("FAIL 合成：%s（沒有可以唸的字，不送 edge-tts）" % t[:40], file=sys.stderr)
    again = [t for t in todo if speakable(t) and (voice, rate, t) in EDGE_FAILED]  # 這個指令裡已經失敗到底的：不重送
    fail += again
    todo = [t for t in todo if speakable(t) and (voice, rate, t) not in EDGE_FAILED]
    st = {"done": 0, "stop": None, "t0": pace.clock(), "flaky": 0, "probing": False}

    async def control():
        com = edge_tts.Communicate(EDGE_CONTROL, DEFAULT_VOICE, rate="+0%", receive_timeout=EDGE_TIMEOUT)
        got = False
        async for ch in com.stream():
            got = got or (ch["type"] == "audio" and bool(ch["data"]))
        if not got:
            raise RuntimeError("對照沒有音訊")

    async def once(t, r):
        com = edge_tts.Communicate(t, voice, rate=r, boundary="WordBoundary", receive_timeout=EDGE_TIMEOUT)
        audio, words = bytearray(), []
        async for ch in com.stream():
            if ch["type"] == "audio":
                audio += ch["data"]
            elif ch["type"] == "WordBoundary":
                words.append((ch["offset"] / 1e7, ch["duration"] / 1e7, ch["text"]))
        if not audio:
            raise RuntimeError("沒有音訊")
        k = cache_key(voice, r, t)
        open(os.path.join(cache, k + ".mp3.tmp"), "wb").write(audio)
        os.replace(os.path.join(cache, k + ".mp3.tmp"), os.path.join(cache, k + ".mp3"))
        with open(os.path.join(cache, k + ".json"), "w", encoding="utf-8") as f:
            json.dump({"voice": voice, "rate": r, "text": t, "words": words}, f, ensure_ascii=False)

    async def one(t, sem, lock):
        async with sem:
            err = None
            for attempt in range(EDGE_TRIES):
                if st["stop"]:
                    return
                await pace.aslot(lock)
                try:
                    await once(t, rate)
                    pace.ok(); pace.text_ok()
                    st["done"] += 1
                    pace.report(st["done"] + len(fail), len(todo) + len(fail), len(fail), st["t0"])
                    return
                except Exception as e:  # 服務端拒絕、沒有音訊、逾時、網路
                    err = e
                    # 放慢：每句只在第一次失敗時加倍；NoAudioReceived 只在上一句也失敗到底時才放慢——失敗句與成功句交錯＝
                    # 這個聲音給不出某些句子（實測，句子內容決定），不是限速；連著好幾句失敗、連線錯誤、逾時才放慢
                    pace.bad(double=attempt == 0 and (type(e).__name__ != "NoAudioReceived" or pace.fail_run >= 1))
                    if attempt + 1 < EDGE_TRIES:  # 同一句的重試另外退避（1、2、4 秒；只等這一句，不拖慢其他句）
                        await asyncio.sleep(EDGE_SLOW_BASE * (2 ** attempt))
            if st["stop"]:
                return
            if rate != "+0%" and type(err).__name__ == "NoAudioReceived" and voice not in EDGE_UNSUPPORTED:
                await pace.aslot(lock)  # 同一句改用 +0% 試一次：有音訊＝這個聲音不給這個語速（服務端的限制，不是限速）
                try:
                    await once(t, "+0%")
                    pace.ok()
                    EDGE_UNSUPPORTED[voice] = rate
                    st["stop"] = EdgeStop("edge-tts 不給 %s %s：同一句非預設語速沒有音訊、+0%% 有（服務端對這個聲音的限制）" % (voice, rate),
                                          "unsupported", voice, rate)
                    return
                except Exception:
                    pace.bad()
            elif rate != "+0%" and EDGE_UNSUPPORTED.get(voice) == rate:
                st["stop"] = EdgeStop("edge-tts 不給 %s %s（服務端對這個聲音的限制）" % (voice, rate), "unsupported", voice, rate)
                return
            fail.append(t)
            EDGE_FAILED.add((voice, rate, t))
            print("FAIL 合成：%s（%s %s；%s：%s）" % (t[:40], voice, rate, type(err).__name__, err), file=sys.stderr)
            if pace.slow >= EDGE_SLOW_MAX and not st["probing"]:
                # 已經放慢到上限：送一句對照確認服務有沒有在擋。對照有音訊＝服務正常 → 恢復原本的間隔（失敗是這個聲音／這些句子的問題）
                st["probing"] = True
                await pace.aslot(lock)
                try:
                    await control()
                    pace.ok(); pace.slow, pace.ok_run = 1.0, 0
                except Exception:
                    pace.bad(double=False)
                st["probing"] = False
            try:
                pace.text_failed(voice, rate)
            except EdgeStop as e:
                # 連續失敗：先送一句對照（預設聲音、+0%）。對照有音訊＝服務正常，是這個聲音／這些句子給不出音訊（實測 YunJhe
                # 有些句子連 +0% 都一律沒有音訊）→ 不停下，這些句子算失敗（呼叫端列試聽），繼續做；對照也失敗才停下
                if st["stop"]:
                    return
                await pace.aslot(lock)
                try:
                    await control()
                    pace.ok(); pace.fail_run = 0
                    pace.slow, pace.ok_run = 1.0, 0   # 服務正常：恢復原本的間隔（失敗是這個聲音／這些句子的問題，不是限速）
                    st["flaky"] += 1
                    if st["flaky"] == 1:
                        print("WARN %s %s 連續 %d 句沒有音訊，但對照（%s +0%%）有：服務正常，是這個聲音給不出這些句子的音訊；"
                              "這些句子算合成失敗（列試聽），其他照做" % (voice, rate, pace.stop, DEFAULT_VOICE), file=sys.stderr, flush=True)
                except Exception:
                    pace.bad()
                    st["stop"] = e

    async def run():
        sem, lock = asyncio.Semaphore(pace.jobs), asyncio.Lock()
        await asyncio.gather(*(one(t, sem, lock) for t in todo))
    if todo:
        asyncio.run(run())
        if len(todo) >= 10 or pace.clock() - st["t0"] >= EDGE_REPORT:  # 小批（media verify 逐句的參考音）不另印，由呼叫端印整體進度
            pace.report(st["done"] + len(fail), len(todo) + len(fail), len(fail), st["t0"], force=True)
    if st["stop"]:
        raise st["stop"]
    out = {}
    for t in dict.fromkeys(texts):
        k = cache_key(voice, rate, t)
        js = os.path.join(cache, k + ".json")
        if t not in fail and os.path.exists(js):
            out[t] = (os.path.join(cache, k + ".mp3"), json.load(open(js, encoding="utf-8"))["words"])
    return out, st["done"], fail


ENGINES = {"edge-tts": synth_edge}  # 新引擎：寫一個同介面的函式加進來（references/engines/other.md）


def load_audio(mp3):
    import subprocess
    import numpy as np
    raw = subprocess.run([ffmpeg_bin(), "-nostdin", "-v", "error", "-i", mp3, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def window(words, text, pos, pad=0.6):
    """字級時間戳 → 第 pos 字的時間窗（前後各多 0.6 字）；找不到 → None"""
    spans, cur = [], 0
    for st, du, w in words:
        i = text.find(w, cur)
        if i >= 0:
            spans.append((i, i + len(w), st, du)); cur = i + len(w)
    hit = [s for s in spans if s[0] < pos + 1 and pos < s[1]]
    if not hit:
        return None
    a, b, st, du = hit[0]
    t0 = st + (pos - a - pad) * du / (b - a)
    a2, b2, st2, du2 = hit[-1]
    t1 = st2 + (pos + 1 - a2 + pad) * du2 / (b2 - a2)
    return max(t0, st - 0.08), min(t1, st2 + du2 + 0.08)


def mfcc(y):
    import librosa
    m = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=14, n_fft=512, hop_length=160)[1:]
    return m - m.mean(axis=1, keepdims=True)  # 去 c0、逐段 CMN


def dist(ma, mb):
    import numpy as np
    import librosa
    cost = np.linalg.norm(ma[:, :, None] - mb[:, None, :], axis=0) / np.sqrt(ma.shape[0])
    _, path = librosa.sequence.dtw(C=cost)
    return float(np.mean([cost[i, j] for i, j in path]))


def decide(per):
    """讀音 → 最近距離 → (pred, tier, best, other)"""
    s = sorted(per, key=per.get)
    best, other = per[s[0]], per[s[1]]
    if best < EXACT:
        tier = "exact"
    elif best < CLEAR and other / max(best, 1e-9) >= MARGIN:
        tier = "clear"
    else:
        tier = "unsure"
    return s[0], tier, best, other


def variants(tts, pos, char, skip):
    """[(讀音, 同音字, 句子)]：把 tts[pos] 換成各讀音的同音字；skip＝已套詞表的替換字（不拿自己驗自己）"""
    return [(rd, h, tts[:pos] + h + tts[pos + 1:]) for rd, hs in REFS[char].items() for h in hs if h != skip]


def verdict(row, tts, audio, feats, waves):
    """一處的判讀 → dict（各讀音取最近，三級判定；fix＝建議替換字當輸入時的 leave-one-out）"""
    import numpy as np
    pos, char = int(row["pos"]), row["char"]
    skip = row["lex_char"] if row["applied"] == "1" else None

    def feat(text):
        if (text, pos) not in feats:
            mp3, words = audio[text]
            if mp3 not in waves:
                waves[mp3] = load_audio(mp3)
            y, w = waves[mp3], window(words, text, pos)
            seg = y if w is None else y[max(int(w[0] * SR), 0):max(int(w[1] * SR), int(w[0] * SR) + 1)]
            feats[(text, pos)] = (mfcc(seg if len(seg) >= 512 else np.pad(seg, (0, 512 - len(seg)))), w)
        return feats[(text, pos)]
    vs = variants(tts, pos, char, skip)
    if tts not in audio or any(t not in audio for _, _, t in vs):
        return None
    fo, w = feat(tts)
    per, D = {}, {}
    for rd, h, t in vs:
        D[t] = dist(fo, feat(t)[0])
        per[rd] = min(per.get(rd, 1e9), D[t])
    if len(per) < 2:
        return None
    pred, tier, best, other = decide(per)
    out = {"pred": pred, "tier": tier, "best": "%.2f" % best, "other": "%.2f" % other,
           "dists": ",".join("%s=%.2f" % (k, v) for k, v in sorted(per.items(), key=lambda x: x[1])),
           "window": "-" if w is None else "%.2f-%.2f" % w, "fix_char": "-", "fix_pred": "-", "fix_tier": "-", "fix_best": "-"}
    exp = row["expected"]
    fix = [(h, t) for rd, h, t in vs if rd == exp]
    best_fix = None  # 建議替換字：預期讀音的各同音字，把它的句子當輸入、用其他參考判讀；判回預期讀音（exact／clear）且最近的那個
    for h, t in fix:
        p2 = {}
        for rd, h2, t2 in vs:
            if t2 != t:
                p2[rd] = min(p2.get(rd, 1e9), dist(feat(t)[0], feat(t2)[0]))
        if len(p2) >= 2:
            fp, ft, fb, _ = decide(p2)
            score = (not (fp == exp and ft != "unsure"), fb)
            if best_fix is None or score < best_fix[0]:
                best_fix = (score, dict(fix_char=h, fix_pred=fp, fix_tier=ft, fix_best="%.2f" % fb))
    if best_fix:
        out.update(best_fix[1])
    return out


def eligible(row, rules):
    """→ None（可驗）或略過原因：no-ref＝預期讀音或第二讀音沒有同音字；all-accepted＝表上讀音都被政策接受"""
    refs = REFS.get(row["char"], {})
    exp, _, acc = judge_reading(rules, row["sentence"], int(row["pos"]), row["g2pw"], row.get("lex_reading", "-"), moe_used(row))
    if len(refs) < 2 or exp not in refs:
        return "no-ref"
    if all(r in acc for r in refs):
        return "all-accepted"
    return None


def mark(s, pos):
    return "%s【%s】%s" % (s[:pos], s[pos], s[pos + 1:])


def listen_only(a, rows, rules):
    """沒有合成轉接的引擎：只寫試聽清單（不合成、不判讀）"""
    os.makedirs(a.out, exist_ok=True)
    want = {s.strip() for s in a.status.split(",") if s.strip() and s.strip() != "none"}
    tts_of = {}
    for r in rows:
        k = (r["unit"], r["page"], r["sent"])
        s = tts_of.get(k, r["sentence"])
        if r["lex_status"] in want and r["lex_char"] != "-":
            p = int(r["pos"]); s = s[:p] + r["lex_char"] + s[p + 1:]
        tts_of[k] = s
    chars = set(a.chars) if a.chars else None
    pick = [r for r in rows if (not chars or r["char"] in chars)]
    md = ["# 試聽清單（%s）" % a.engine, "",
          "> 引擎 `%s` 沒有提供「合成一句＋字級時間戳」的轉接，`verify` 不能自動判讀，只列出要人耳確認的位置。" % a.engine,
          "> 用這個引擎合成整份稿件後，逐處聽【】裡的字是不是「預期讀音」。「送出的句子」是套了詞表（status：%s）之後的文字。" % ("、".join(sorted(want)) or "無"), "",
          md_table(["#", "單元", "頁", "字", "預期讀音", "接受", "詞表", "送出的句子", "你聽到的"],
                   [[k, r["unit"], r["page"], r["char"], r["expected"], r.get("accept", "-"),
                     r["lex"] if r["lex"] != "-" else "-", mark(tts_of[(r["unit"], r["page"], r["sent"])], int(r["pos"])), ""]
                    for k, r in enumerate(pick, 1)]) if pick else "（無）", ""]
    out = os.path.join(a.out, "listen-list.md")
    write(out, "\n".join(md))
    print("ONLY-LISTEN 引擎 %s 沒有合成轉接（目前有：%s）：只寫試聽清單 %s（%d 處），不合成、不判讀" % (
        a.engine, "、".join(sorted(ENGINES)), out, len(pick)))
    return 0


def cmd_verify(a):
    import random
    global EXACT, CLEAR, MARGIN
    t0 = time.time()
    rules = policy_rows(a)
    require_moe(a.detect, "detect TSV")
    rows = tsv_rows(a.detect, DETECT_COLS_MIN)
    if a.engine not in ENGINES:
        return listen_only(a, rows, rules)
    EXACT, CLEAR, MARGIN = a.exact, a.clear, a.margin
    want = {s.strip() for s in a.status.split(",") if s.strip() and s.strip() != "none"}
    for r in rows:
        r["applied"] = "1" if r["lex_status"] in want and r["lex_char"] != "-" else "0"
    chars = set(a.chars) if a.chars else None
    full = set(RISK) if a.full == "all" else set(a.full)
    pool, groups = [], {}
    for r in rows:
        if chars and r["char"] not in chars:
            continue
        r["skip"] = eligible(r, rules)
        if r["skip"] is None:
            pool.append(r)
    pick = [r for r in pool if r["char"] in full]
    rng = random.Random(a.seed)
    for r in pool:
        if r["char"] not in full:
            groups.setdefault((r["char"], r["expected"]), []).append(r)
    for key in sorted(groups):
        g = groups[key]
        pick += g if a.sample < 0 else rng.sample(g, min(a.sample, len(g)))
    order = {id(r): k for k, r in enumerate(rows)}
    pick.sort(key=lambda r: order[id(r)])
    os.makedirs(a.out, exist_ok=True)
    out = os.path.join(a.out, "verify.tsv")
    done = set()
    if a.resume and os.path.exists(out):
        done = {(r["unit"], r["page"], r["sent"], r["pos"]) for r in tsv_rows(out, VERIFY_COLS)}
    else:
        with open(out, "w", encoding="utf-8", newline="") as w:
            w.write(tsv_line(VERIFY_COLS))
    pick = [r for r in pick if (r["unit"], r["page"], r["sent"], r["pos"]) not in done]
    if a.limit:
        pick = pick[:a.limit]
    # 替換稿：同一句裡所有「套用」的位置都換成詞表替換字（送 TTS 的就是這個）
    tts_of = {}
    for r in rows:
        k = (r["unit"], r["page"], r["sent"])
        s = tts_of.get(k, r["sentence"])
        if r["applied"] == "1":
            p = int(r["pos"]); s = s[:p] + r["lex_char"] + s[p + 1:]
        tts_of[k] = s
    print("verify：%d 處可驗、本次 %d 處（全量字：%s；其他字每組抽 %s；已完成 %d）、%s %s %s" % (
        len(pool), len(pick), "".join(sorted(full & set(RISK))) or "-", "全部" if a.sample < 0 else a.sample, len(done),
        a.engine, a.voice, a.rate), flush=True)
    stats = {"synth_new": 0, "synth_fail": 0, "judged": 0}
    synth = ENGINES[a.engine]
    pace = EdgePace(a.jobs, a.edge_gap, a.edge_stop) if a.engine == "edge-tts" else a.jobs  # 1.2.1：整次 verify 共用一個配速層
    B = a.batch
    for b in range(0, len(pick), B):
        chunk = pick[b:b + B]
        texts = []
        for r in chunk:
            tts = tts_of[(r["unit"], r["page"], r["sent"])]
            r["tts"] = tts
            texts += [tts] + [t for _, _, t in variants(tts, int(r["pos"]), r["char"], r["lex_char"] if r["applied"] == "1" else None)]
        try:
            audio, new, fail = synth(texts, a.voice, a.rate, a.cache, pace)
        except EdgeStop as e:  # 停下：已寫出的批次留在 verify.tsv，參考音在快取裡 → --resume 接著做
            raise Bad("%s\n  已完成 %d/%d 處（寫在 %s）；%s" % (
                e, b, len(pick), out, "改用 --rate +0%%（或換聲音）再跑" if e.kind == "unsupported" else "稍後加 --resume 重跑會接著做"))
        stats["synth_new"] += new; stats["synth_fail"] += len(fail)
        feats, waves = {}, {}
        with open(out, "a", encoding="utf-8", newline="") as w:
            for r in chunk:
                v = verdict(r, r["tts"], audio, feats, waves) or {"pred": "-", "tier": "fail"}
                r.update({k: v.get(k, "-") for k in VERIFY_COLS if k not in r or k in v})
                w.write(tsv_line([r.get(k, "-") for k in VERIFY_COLS]))
                stats["judged"] += 1
        el = time.time() - t0
        print("  %d/%d 處 %.0f 秒（新合成 %d、失敗 %d；剩約 %.0f 分）" % (
            b + len(chunk), len(pick), el, stats["synth_new"], stats["synth_fail"], el / (b + len(chunk)) * (len(pick) - b - len(chunk)) / 60), flush=True)
    meta_path = os.path.join(a.out, "verify-meta.json")
    meta = json.load(open(meta_path, encoding="utf-8")) if a.resume and os.path.exists(meta_path) else {"runs": []}
    meta.update(engine=a.engine, voice=a.voice, rate=a.rate, cache=os.path.abspath(a.cache), detect=os.path.abspath(a.detect),
                full="".join(sorted(full & set(RISK))), sample=a.sample, seed=a.seed, status=sorted(want),
                thresholds={"exact": EXACT, "clear": CLEAR, "margin": MARGIN}, standard=STANDARD)
    meta["runs"].append({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seconds": round(time.time() - t0), "positions": len(pick),
                         "pool": len(pool), **stats})
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print("OK %s：%d 處、新合成 %d 句、失敗 %d、%.0f 秒" % (out, stats["judged"], stats["synth_new"], stats["synth_fail"], time.time() - t0))
    if a.no_report:
        return 0
    a.verify = out
    return cmd_report(a)


# ── 報告 ──

def han(c):
    return "一" <= c <= "鿿"


def classify(r, rules):
    """依目前政策表 → (結果, 預期, 接受的讀音)；結果：ok／ok-accept／wrong／listen／fail"""
    exp, _, acc = judge_reading(rules, r["sentence"], int(r["pos"]), r["g2pw"], r.get("lex_reading", "-"), moe_used(r))
    if r["tier"] == "fail":
        return "fail", exp, acc
    if r["tier"] in ("unsure", "listen"):  # listen＝media verify 的 L3：只供試聽，不自動判讀
        return "listen", exp, acc
    if r["pred"] == exp:
        return "ok", exp, acc
    return ("ok-accept" if r["pred"] in acc else "wrong"), exp, acc


def grams(s, pos):
    """候選詞 [(詞, 破音字在詞裡的位置)]：前一字＋本字、本字＋後一字、前後各一字（只取漢字）"""
    L = pos > 0 and han(s[pos - 1])
    R = pos + 1 < len(s) and han(s[pos + 1])
    out = []
    if L:
        out.append((s[pos - 1:pos + 1], 1))
    if R:
        out.append((s[pos:pos + 2], 0))
    if L and R:
        out.append((s[pos - 1:pos + 2], 1))
    return out or [(s[pos], 0)]


def unsure_lean(r):
    """unsure 的傾向：次近／最近 ≥ MARGIN 時 → 最近的讀音，否則 None"""
    try:
        b, o = float(r["best"]), float(r["other"])
    except ValueError:
        return None
    return r["pred"] if r["tier"] == "unsure" and o / max(b, 1e-9) >= MARGIN else None


def hang_pattern(s, pos):
    """「行」ㄏㄤˊ 的用法分類"""
    L = s[max(0, pos - 4):pos]
    num = "[0-9０-９一二兩三四五六七八九十百千幾多數]"
    if s[pos:pos + 2] == "行號":
        return "行號"
    if re.search("第%s+$" % num, L):
        return "第 N 行"
    if re.search("[前後頭末最]%s+$" % num, L):
        return "前／後 N 行"
    if re.search("[每那這哪]%s?$" % "[一]", L):
        return "每／那／這一行"
    if re.search("%s$" % num, L):
        return "N 行"
    return "其他"


def md_table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |" for r in rows]
    return "\n".join(out)


def pkey(r):
    return (nk(r["page"]), int(r["page_pos"]))


def cmd_report(a):
    import shutil
    global EXACT, CLEAR, MARGIN
    rules = policy_rows(a)
    vrows = tsv_rows(a.verify, VERIFY_COLS)
    meta_path = os.path.join(os.path.dirname(os.path.abspath(a.verify)), "verify-meta.json")
    meta = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else {"runs": []}
    th = meta.get("thresholds", {})
    EXACT, CLEAR, MARGIN = th.get("exact", EXACT), th.get("clear", CLEAR), th.get("margin", MARGIN)
    detect = a.detect or meta.get("detect")
    require_moe(detect, "detect TSV（report 要 --detect 或 verify-meta.json 記的那份）")
    drows = tsv_rows(detect, DETECT_COLS_MIN) if detect and os.path.exists(detect) else []
    dline = [ln for ln in read(detect).splitlines() if ln.startswith("# detect")] if drows else []
    engine = meta.get("engine", "edge-tts")
    voice, rate, cache = meta.get("voice", DEFAULT_VOICE), meta.get("rate", "+0%"), meta.get("cache", os.path.join(a.workdir, "cache"))
    os.makedirs(a.out, exist_ok=True)
    vkey = {(r["unit"], r["page"], r["sent"], r["pos"]): r for r in vrows}
    dkey = {(r["unit"], r["page"], r["sent"], r["pos"]): r for r in drows}
    for r in vrows:
        d = dkey.get((r["unit"], r["page"], r["sent"], r["pos"]), {})
        r["lex_reading"], r["moe"], r["base"] = d.get("lex_reading", "-"), d.get("moe", "-"), d.get("base", "g2pw")
        r["res"], r["exp"], r["acc"] = classify(r, rules)
    units = sorted({r["unit"] for r in drows} | {r["unit"] for r in vrows}, key=nk)
    per = []  # 每處的狀態（detect 全部；沒驗的記原因）
    for r in drows:
        v = vkey.get((r["unit"], r["page"], r["sent"], r["pos"]))
        per.append((r, v["res"] if v else (eligible(r, rules) or "not-sampled")))
    if not drows:
        per = [(r, r["res"]) for r in vrows]
    listen_id = {}
    for k, r in enumerate([r for r in vrows if r["res"] == "listen"], 1):
        listen_id[id(r)] = "L%04d" % k

    def mp3_of(text):
        return os.path.join(cache, cache_key(voice, rate, text) + ".mp3")

    def stem(u):
        return re.sub(r"[\\/:*?\"<>|]", "-", u)

    # 詞表建議：唸錯處依（字, 預期, 候選詞）歸併。候選詞取全部稿件 g2pW 預期讀音一致（整詞替換不會換錯）且出現最多的那個
    idx = {}
    for r, res in per:
        r["_exp"] = judge_reading(rules, r["sentence"], int(r["pos"]), r["g2pw"], r.get("lex_reading", "-"), moe_used(r))[0]
        for w, k in grams(r["sentence"], int(r["pos"])):
            idx.setdefault((r["char"], w, k), []).append((r, res))
    wrong = [r for r in vrows if r["res"] == "wrong"]
    hits = {}  # 候選詞 → 涵蓋幾個唸錯處
    for r in wrong:
        for w, k in grams(r["sentence"], int(r["pos"])):
            hits[(r["char"], w, k)] = hits.get((r["char"], w, k), 0) + 1
    sugg = {}
    for r in wrong:  # 涵蓋最多唸錯處的優先；同數時出現較少（較不會換到別的用法）的優先
        cand = grams(r["sentence"], int(r["pos"]))
        ok = [(hits[(r["char"], w, k)], -len(idx.get((r["char"], w, k), [])), w, k) for w, k in cand
              if all(x["_exp"] == r["exp"] for x, _ in idx.get((r["char"], w, k), []))]
        _, _, w, k = max(ok) if ok else (0, 0) + cand[-1]
        sugg.setdefault((r["char"], r["exp"], w, k), []).append(r)
    corpus = {(r["unit"], r["page"], r["sent"]): r["sentence"] for r in (drows or vrows)}
    S = []
    for (c, exp, w, k), rs in sorted(sugg.items(), key=lambda x: -len(x[1])):
        homs = REFS.get(c, {}).get(exp) or "-"  # verify 時的預期讀音可能已被政策表／詞表改掉：只採用現在預期讀音的同音字
        fixc = next((r["fix_char"] for r in rs if r["fix_char"] in homs), homs[0])
        dst = w[:k] + fixc + w[k + 1:]
        same = idx.get((c, w, k)) or [(r, r["res"]) for r in rs]
        exps = sorted({r["_exp"] if "_exp" in r else r["exp"] for r, _ in same})
        fx = [r for r in rs if r["fix_char"] == fixc]
        fok = sum(r["fix_pred"] == exp and r["fix_tier"] in ("exact", "clear") for r in fx)
        clash = sum(dst in s for s in corpus.values())
        lexed = sorted({r["lex"] for r in rs if r["lex"] != "-"})
        S.append({"char": c, "exp": exp, "word": w, "dst": dst, "n": len(rs), "units": sorted({r["unit"] for r in rs}),
                  "tiers": "exact %d／clear %d" % (sum(r["tier"] == "exact" for r in rs), sum(r["tier"] == "clear" for r in rs)),
                  "pred": "／".join(sorted({r["pred"] for r in rs})),
                  "all": len(same), "res": {x: sum(res == x for _, res in same) for x in ("ok", "ok-accept", "wrong", "listen", "not-sampled")},
                  "exps": "／".join(exps), "fix": "%d/%d" % (fok, len(fx)) if fx else "-", "clash": clash, "lex": "、".join(lexed) or "-",
                  "ex": rs[0]})

    def sugg_rows(lst):
        return [[s["word"], s["dst"], s["exp"], s["pred"], s["n"], s["tiers"], s["fix"],
                 "%d（對 %d、接受 %d、錯 %d、試聽 %d、未驗 %d）" % (s["all"], s["res"]["ok"], s["res"]["ok-accept"], s["res"]["wrong"], s["res"]["listen"], s["res"]["not-sampled"]),
                 s["exps"], "⚠️ %d 句已含" % s["clash"] if s["clash"] else "無", s["lex"], mark(s["ex"]["sentence"], int(s["ex"]["pos"]))[:80]] for s in lst]
    SUGG_HEAD = ["候選原詞", "替換", "預期", "TTS 唸成", "唸錯處", "判定", "替換後驗證", "同詞所有位置（verify 結果）", "g2pW 對同詞的讀音", "替換字衝突", "詞表現況", "例句"]

    def wrong_rows(lst):
        return [[r["page"], r["char"], r["exp"], r["pred"], r["tier"], "%s／%s" % (r["best"], r["other"]),
                 ("%s（%s）" % (r["lex"], r["lex_status"])) if r["lex"] != "-" else "-", mark(r["sentence"], int(r["pos"]))] for r in lst]

    vdir = os.path.dirname(os.path.abspath(a.verify))

    def listen_rows(lst, u):
        out, d = [], os.path.join(a.out, "listen", stem(u))
        for r in lst:
            i = listen_id[id(r)]
            os.makedirs(d, exist_ok=True)
            files = []
            clip = os.path.join(vdir, r.get("media", "-")) if r.get("media", "-") not in ("", "-") else ""
            if clip and os.path.exists(clip):  # media verify：影片的這一句（前後補 0.4 秒）
                fn = "%s-%s-影片.wav" % (i, r["char"])
                shutil.copyfile(clip, os.path.join(d, fn)); files.append("`listen/%s/%s`（影片 %s s）" % (stem(u), fn, r.get("media_time", "-")))
            if r.get("level") == "L3":
                out.append([i, files[0] if files else "-", mark(r["tts"], int(r["pos"])),
                            "%s：%s" % (r["char"], r["exp"]) + ("（接受 %s）" % "／".join(sorted(r["acc"] - {r["exp"]})) if len(r["acc"]) > 1 else ""),
                            "-", "L3 只供試聽、不自動判讀（%s）" % (r.get("media_note") or "比對不到原聲音"), "-", ""])
                continue
            ut, up = r["tts"], int(r["pos"])  # media verify 用整段合成時，音檔的快取鍵是那一段（tts_unit／unit_pos）
            if r.get("tts_unit", "-") not in ("", "-") and r.get("unit_pos", "-") not in ("", "-"):
                ut, up = r["tts_unit"], int(r["unit_pos"])
            src = mp3_of(ut)
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(d, "%s-%s-原句.mp3" % (i, r["char"])))
            skip = r["lex_char"] if r["applied"] == "1" else None
            for rd, hs in REFS.get(r["char"], {}).items():
                h = next((x for x in hs if x != skip), None)
                if h:
                    src = mp3_of(ut[:up] + h + ut[up + 1:])
                    if os.path.exists(src):
                        fn = "%s-%s-參考-%s.mp3" % (i, r["char"], rd)
                        shutil.copyfile(src, os.path.join(d, fn)); files.append("`listen/%s/%s`" % (stem(u), fn))
            out.append([i, "`listen/%s/%s-%s-原句.mp3`" % (stem(u), i, r["char"]), mark(r["tts"], int(r["pos"])),
                        "%s：%s" % (r["char"], r["exp"]) + ("（接受 %s）" % "／".join(sorted(r["acc"] - {r["exp"]})) if len(r["acc"]) > 1 else ""),
                        ("%s s" % r["window"].replace("-", "–")) if r["window"] != "-" else "-",
                        "%s（unsure；%s）" % (("偏 " + r["pred"]) if unsure_lean(r) else "無法判定", r["dists"]), " / ".join(files), ""])
        return out
    LISTEN_HEAD = ["ID", "原句檔", "句子（TTS 實際送出的）", "預期讀音", "要聽的位置", "自動判讀", "參考音", "你聽到的"]

    def counts(lst):
        c = {}
        for _, res in lst:
            c[res] = c.get(res, 0) + 1
        return c
    KEYS = ["ok", "ok-accept", "wrong", "listen", "fail", "no-ref", "all-accepted", "not-sampled"]
    NAMES = {"ok": "唸對", "ok-accept": "接受讀法", "wrong": "唸錯", "listen": "試聽", "fail": "參考音合成失敗", "no-ref": "無參考音",
             "all-accepted": "政策全接受", "not-sampled": "未抽到"}
    std = {"common": "common（接受常用讀法：政策表 accept 有效）", "moe-strict": "moe-strict（只認教育部讀音：忽略 accept；override 標成人工指定）"}[STANDARD]
    how = "讀音標準 " + std + "。引擎 `%s`、聲音 `%s`、語速 `%s`。判讀：同音字參考音比對（MFCC＋DTW；exact < %.1f、clear < %.1f 且次近／最近 ≥ %.1f）。" % (
        engine, voice, rate, EXACT, CLEAR, MARGIN)
    unit_info = []
    for u in units:
        ur = [r for r in vrows if r["unit"] == u]
        wr = sorted([r for r in ur if r["res"] == "wrong"], key=pkey)
        lr = sorted([r for r in ur if r["res"] == "listen"], key=pkey)
        c = counts([(r, res) for r, res in per if r["unit"] == u])
        pages = sorted({r["page"] for r in wr}, key=nk)
        unit_info.append((u, c, wr, lr, pages))
        lx = [r for r in ur if r["lex"] != "-"]
        md = ["# 破音字報告：%s" % u, "",
              "> 產生：`polyphone.py report`。" + how,
              "> 預期讀音＝教育部辭典（包含該字的最長詞條只有一讀時）或 g2pW，再經政策表覆寫；「接受讀法」＝政策表 `accept` 允許的另一讀。音檔在本目錄 `listen/`。", "",
              "## 統計", "", md_table(["偵測", *[NAMES[k] for k in KEYS]], [[sum(c.values()), *[c.get(k, 0) for k in KEYS]]]), "",
              "唸錯頁：%s" % ("、".join(pages) or "無"), "",
              "## 唸錯清單（exact／clear 判定與預期不同，且不在 accept）", "",
              md_table(["頁", "字", "預期", "TTS 唸成", "判定", "最近／次近", "詞表", "句子"], wrong_rows(wr)) if wr else "（無）", "",
              "## 試聽清單（unsure）", "", "請在「你聽到的」欄填注音，或寫「對／錯」。", "",
              md_table(LISTEN_HEAD, listen_rows(lr, u)) if lr else "（無）", "",
              "## 詞表位置", "", "套用＝合成時送替換稿（`--status`，預設 `confirmed-wrong`）；未套＝`needs-listen` 等，驗的是原文。", "",
              md_table(["頁", "詞條", "status", "套用", "預期", "判讀", "判定", "句子（TTS 實際送出的）"],
                       [[r["page"], r["lex"], r["lex_status"], "是" if r["applied"] == "1" else "否", r["exp"], r["pred"], r["tier"],
                         mark(r["tts"], int(r["pos"]))] for r in lx]) if lx else "（無）", "",
              "## 詞表建議（本單元的唸錯處；彙整與證據見 `summary.md`）", "",
              md_table(SUGG_HEAD[:5], [s[:5] for s in sugg_rows([s for s in S if u in s["units"]])]) if any(u in s["units"] for s in S) else "（無）", "",
              "## 附錄：每處判定", "", "<details><summary>本單元已驗的 %d 處（依頁、句、位置）</summary>" % len(ur), "",
              md_table(["頁", "句", "字", "預期", "判讀", "判定", "結果", "距離", "詞表", "句子（TTS 實際送出的）"],
                       [[r["page"], r["sent"], r["char"], r["exp"], r["pred"], r["tier"], NAMES.get(r["res"], r["res"]), r["dists"],
                         ("%s（%s）" % (r["lex"], "套" if r["applied"] == "1" else r["lex_status"])) if r["lex"] != "-" else "-",
                         mark(r["tts"], int(r["pos"]))] for r in sorted(ur, key=pkey)]) if ur else "（無）",
              "", "</details>", ""]
        write(os.path.join(a.out, "%s.md" % stem(u)), "\n".join(md))
    tot = counts(per)
    runs = meta.get("runs", [])
    vsec = sum(x["seconds"] for x in runs)
    vpos = sum(x["positions"] for x in runs)
    pool = sum(1 for r, res in per if res not in ("no-ref", "all-accepted"))
    chars = {}
    for r, res in per:
        chars.setdefault(r["char"], []).append((r, res))
    applied = [r for r in vrows if r["applied"] == "1"]
    nl = {}
    for r in vrows:
        if r["lex"] != "-" and r["applied"] != "1":
            nl.setdefault((r["lex"], r["lex_status"]), []).append(r)
    md = ["# 破音字報告：summary", "",
          "> 產生：`polyphone.py report`，%s。%s全量字 `%s`、其他字每（字, 預期讀音）抽 %s 處（seed %s）；套用的詞表 status：%s。" % (
              time.strftime("%Y-%m-%d %H:%M"), how, meta.get("full", "?") or "-", meta.get("sample", "?"), meta.get("seed", "?"), "、".join(meta.get("status", [])) or "無"),
          "> 每單元明細在同目錄 `<單元>.md`；試聽音檔在 `listen/`。", "",
          "## 總覽", "",
          md_table(["項目", "數值"], [
              ["detect", (dline[0][2:] if dline else "-")],
              ["verify 耗時", "%d 次執行、%d 處、%.0f 分（新合成 %d 句、失敗 %d）" % (len(runs), vpos, vsec / 60, sum(x["synth_new"] for x in runs), sum(x["synth_fail"] for x in runs))],
              ["可驗（有參考音、非全接受）", pool],
              ["全量估算", ("約 %.1f 小時（以本次每處 %.2f 秒外推 %d 處；快取命中會更快）" % (vsec / vpos * pool / 3600, vsec / vpos, pool)) if vpos else "-"],
              *[[NAMES[k], tot.get(k, 0)] for k in KEYS]]), "",
          "## 各單元", "",
          md_table(["單元", "偵測", "已驗", "唸錯", "試聽", "唸錯頁"],
                   [[u, sum(c.values()), sum(c.get(k, 0) for k in ("ok", "ok-accept", "wrong", "listen", "fail")), c.get("wrong", 0), c.get("listen", 0),
                     "、".join(pages) or "-"] for u, c, wr, lr, pages in unit_info]), "",
          "## 各字統計", "",
          md_table(["字", "偵測", *[NAMES[k] for k in KEYS], "唸錯率（已判定）"],
                   [[c, len(lst), *[counts(lst).get(k, 0) for k in KEYS],
                     ("%.0f%%" % (100 * counts(lst).get("wrong", 0) / max(1, sum(counts(lst).get(k, 0) for k in ("ok", "ok-accept", "wrong")))))
                     if sum(counts(lst).get(k, 0) for k in ("ok", "ok-accept", "wrong")) else "-"]
                    for c, lst in sorted(chars.items(), key=lambda x: -len(x[1]))]), ""]
    mm = meta.get("media")
    if mm:  # media verify 的輸出：寫清楚用了哪一級
        cn = mm.get("counts", {})
        vv = mm.get("voice") or {}
        k = md.index("## 各單元")
        md[k:k] = ["## 原片檢查（media verify）", "",
                   md_table(["項目", "內容"], [
                       ["影片／音檔", "%s（字幕 %s）" % (mm.get("media", "-"), mm.get("subs", "-"))],
                       ["級別", "%s：L1 %d 處、L3 %d 處" % (mm.get("level", "-"), cn.get("L1", 0), cn.get("L3", 0))],
                       ["聲音", ("%s %s（%s）" % (vv.get("voice"), vv.get("rate"), {"matched": "比對", "user": "使用者指定"}.get(vv.get("method"), "-")))
                        if vv.get("passed") else "比對不到原聲音" if vv else "沒有跑 media voice"],
                       ["L1 門檻", "同一段音 < %.2f；字幕與語音不符 ≥ %.2f" % (mm.get("same", 0), mm.get("mismatch", 0))],
                       ["L3 原因", mm.get("l3_reason") or ("字幕與語音不符 %d 句、不是同一段音 %d 句、分不出原文或替換稿 %d 處" % (
                           cn.get("mismatch", 0), cn.get("not_same", 0), cn.get("ambiguous", 0)))]]), "",
                   "L1＝比對到原聲音，而且影片這一句和同聲音合成的原文或替換稿是同一段音：判讀在乾淨的合成音上做，結果視為影片的結果。"
                   "L3＝只供試聽（每處附影片片段，前後補 %.1f 秒），**不給** exact／clear／unsure 判定。%s" % (
                       mm.get("clip_pad", 0.4), "⚠️ verify 的三級門檻只對 %s +0%% 校準過，這次的聲音／語速沒有校準，L1 判讀請多試聽。" % DEFAULT_VOICE
                       if mm.get("uncalibrated") else ""), ""]
    if drows and "base" in drows[0]:
        k = md.index("## 各單元")
        md[k:k] = ["## 預期讀音來源（教育部辭典 → g2pW → 政策表／詞表）", "", source_table(drows, rules, meta.get("full", "")), ""]
    hang = [(r, res) for r, res in per if r["char"] == "行" and r.get("_exp", r.get("exp")) == "ㄏㄤˊ"]
    if hang:
        pat = {}
        for r, res in hang:
            pat.setdefault(hang_pattern(r["sentence"], int(r["pos"])), []).append((r, res))
        md += ["## 「行」ㄏㄤˊ 的用法", "",
               md_table(["用法", "處", "唸對", "唸錯", "試聽", "其他", "詞表套用"],
                        [[p, len(lst), counts(lst).get("ok", 0), counts(lst).get("wrong", 0), counts(lst).get("listen", 0),
                          len(lst) - sum(counts(lst).get(k, 0) for k in ("ok", "wrong", "listen")), sum(r.get("lex_status") == DEFAULT_STATUS for r, _ in lst)]
                         for p, lst in sorted(pat.items(), key=lambda x: -len(x[1]))]), ""]
    chong = [r for r in vrows if r["char"] == "重" and r["exp"] == "ㄔㄨㄥˊ"]
    if chong:  # 實測：「重」ㄔㄨㄥˊ 的 unsure 人耳複聽多半是唸錯 → 單獨列
        g = {}
        for r in chong:
            s, p = r["sentence"], int(r["pos"])
            g.setdefault(s[p:p + 2] if p + 1 < len(s) and han(s[p + 1]) else "重", []).append(r)
        un = [r for r in chong if r["res"] == "listen"]
        md += ["## 「重」ㄔㄨㄥˊ（unsure 多半是唸錯，要人耳確認）", "",
               "已驗 %d 處：唸對 %d、唸錯 %d、unsure %d（偏 ㄓㄨㄥˋ %d、偏 ㄔㄨㄥˊ %d、無法判定 %d）。" % (
                   len(chong), sum(r["res"] == "ok" for r in chong), sum(r["res"] == "wrong" for r in chong), len(un),
                   sum(unsure_lean(r) == "ㄓㄨㄥˋ" for r in un), sum(unsure_lean(r) == "ㄔㄨㄥˊ" for r in un), sum(unsure_lean(r) is None for r in un)), "",
               md_table(["詞", "處", "唸對", "唸錯", "unsure（偏 ㄓㄨㄥˋ／偏 ㄔㄨㄥˊ／無法判定）", "替換後驗證（替換字當輸入，exact／clear 判回 ㄔㄨㄥˊ）", "例句（unsure 優先）"],
                        [[w, len(rs), sum(r["res"] == "ok" for r in rs), sum(r["res"] == "wrong" for r in rs),
                          "%d（%d／%d／%d）" % (sum(r["res"] == "listen" for r in rs), sum(r["res"] == "listen" and unsure_lean(r) == "ㄓㄨㄥˋ" for r in rs),
                                              sum(r["res"] == "listen" and unsure_lean(r) == "ㄔㄨㄥˊ" for r in rs), sum(r["res"] == "listen" and unsure_lean(r) is None for r in rs)),
                          "%d/%d（%s）" % (sum(r["fix_pred"] == "ㄔㄨㄥˊ" and r["fix_tier"] in ("exact", "clear") for r in rs), sum(r["fix_char"] != "-" for r in rs),
                                          "、".join(sorted({r["fix_char"] for r in rs if r["fix_char"] != "-"})) or "-"),
                          mark(next((r for r in rs if r["res"] == "listen"), rs[0])["tts"], int(next((r for r in rs if r["res"] == "listen"), rs[0])["pos"]))[:70]]
                         for w, rs in sorted(g.items(), key=lambda x: -len(x[1]))]), ""]
    md += ["## 已套詞表的位置（替換是否有效）", "",
           "替換稿合成後，用**另一個**同音字當參考判讀（不拿替換字自己比）。", "",
           md_table(["詞條", "處", "判為預期讀音（exact／clear）", "unsure", "判為其他讀音"],
                    [[lx, len(rs), sum(r["pred"] == r["exp"] and r["tier"] != "unsure" for r in rs), sum(r["tier"] == "unsure" for r in rs),
                      sum(r["pred"] != r["exp"] and r["tier"] != "unsure" for r in rs)]
                     for lx, rs in sorted({r["lex"]: [x for x in applied if x["lex"] == r["lex"]] for r in applied}.items())]) if applied else "（無）", "",
           "## `needs-listen` 詞條（沒套，驗的是原文）", "",
           md_table(["詞條", "status", "處", "唸對", "唸錯", "試聽", "結論"],
                    [[lx, st, len(rs), sum(r["res"] in ("ok", "ok-accept") for r in rs), sum(r["res"] == "wrong" for r in rs), sum(r["res"] == "listen" for r in rs),
                      "有唸錯 → 建議套（或限縮上下文後套）" if any(r["res"] == "wrong" for r in rs) else
                      ("全部唸對 → 不套" if all(r["res"] in ("ok", "ok-accept") for r in rs) else "唸對＋試聽 → 暫不套，聽試聽清單")]
                     for (lx, st), rs in sorted(nl.items())]) if nl else "（無）", "",
           "## 詞表建議（不自動寫入詞表）", "",
           "依唸錯處的前後一字歸併；「替換」用預期讀音的第一個同音字。**替換後驗證**＝把替換句當輸入、用其他參考音判讀為預期讀音的比例（exact／clear）。",
           "「同詞所有位置」＝detect 裡同一個候選詞的所有位置（整詞替換會影響到的範圍）；g2pW 對同詞給兩種讀音時不能整詞替換，要加上下文條件。", "",
           md_table(SUGG_HEAD, sugg_rows(S)) if S else "（無）", "",
           "## 讀音政策表", "",
           md_table(["類型", "詞", "字", "上下文", "讀音", "來源", "備註"],
                    [[r["kind"], r["word"], r["char"], r["ctx"], " ".join(r["readings"]), r["origin"], r["note"]] for r in sorted(rules, key=lambda r: r["line"])]), "",
           "政策接受的另一讀（`ok-accept`）：%d 處。" % tot.get("ok-accept", 0), ""]
    if STANDARD == "moe-strict":
        lw = [r for r in drows if r.get("lex_reading", "-") not in ("", "-") and moe_one(r) and bopo(r["lex_reading"]) != r["moe"]]
        md += ["## 嚴格模式：詞表讀音與教育部不同（%d 處）" % len(lw), "",
               "moe-strict 只認教育部讀音；下列位置的預期讀音仍取詞表（人訂的），請確認要不要改詞表。", "",
               md_table(["位置", "詞條", "詞表讀音", "教育部（詞條）", "句子"],
                        [["%s %s" % (r["unit"], r["page"]), r["lex"], r["lex_reading"], "%s（%s）" % (r["moe"], r["moe_word"]), mark(r["sentence"], int(r["pos"]))[:70]]
                         for r in lw]) if lw else "（無）", ""]
        ov = [r for r in rules if r["kind"] == "override"]
        md += ["moe-strict 下 `override` 仍有效、來源標成 `override-manual`（人工指定，不是教育部讀音）：%d 條。" % len(ov), ""]
    write(os.path.join(a.out, "summary.md"), "\n".join(md))
    # 機器可讀的詞表建議：learn add --from-suggestions 要指定編號才會寫入（不自動寫入）
    sg = ["# 詞表建議（polyphone.py report 產生；不自動寫入詞表）。確認後：polyphone.py learn add --from-suggestions <本檔> --ids S001,S003",
          "\t".join(["id", "原詞", "替換", "讀音", "字", "唸錯處", "判定", "替換後驗證", "替換字衝突", "引擎", "聲音", "讀音標準", "範例句"])]
    for k, x in enumerate(S, 1):
        sg.append(tsv_line(["S%03d" % k, x["word"], x["dst"], x["exp"], x["char"], x["n"], x["tiers"], x["fix"], x["clash"],
                            engine, voice, STANDARD, x["ex"]["sentence"]]).rstrip("\n"))
    write(os.path.join(a.out, "suggestions.tsv"), "\n".join(sg) + "\n")
    print("OK 報告 %s：%d 單元、唸錯 %d、試聽 %d、詞表建議 %d 條（suggestions.tsv；讀音標準 %s）" % (
        a.out, len(units), tot.get("wrong", 0), tot.get("listen", 0), len(S), STANDARD))
    return 0


# ── 教育部讀音對照 ──

def moe_one(r):
    """辭典對該位置只有一種讀音"""
    return r.get("moe", "-") not in ("", "-") and "/" not in r["moe"]


def source_table(drows, rules, full=""):
    """預期讀音來源統計（base＝辭典／g2pW 那一層；最終＝套政策表、詞表後）→ markdown"""
    n = len(drows)
    pct = lambda x: "%d（%.1f%%）" % (x, 100.0 * x / max(n, 1))
    cnt = lambda f: sum(1 for r in drows if f(r))
    final = {}
    for r in drows:
        src = judge_reading(rules, r["sentence"], int(r["pos"]), r["g2pw"], r["lex_reading"], moe_used(r))[1].split(":")[0]
        final[src] = final.get(src, 0) + 1
    out = [md_table(["層", "處（占全部 %d 處）" % n], [
        ["moe-dict：辭典一讀、與 g2pW 相同（教育部確認）", pct(cnt(lambda r: r["base"] == "moe-dict" and r["moe"] == r["g2pw"]))],
        ["moe-dict：辭典一讀（3 字以上詞條、無競爭詞）、與 g2pW 不同 → 改用教育部讀音", pct(cnt(lambda r: r["base"] == "moe-dict" and r["moe"] != r["g2pw"]))],
        ["g2pw:conflict：辭典 2 字詞條一讀、與 g2pW 不同（多為跨詞誤配，不採用）", pct(cnt(lambda r: r["base"] == "g2pw:conflict"))],
        ["g2pw:contested：辭典 3 字以上詞條與 g2pW 不同、但有伸出去的競爭詞條", pct(cnt(lambda r: r["base"] == "g2pw:contested"))],
        ["g2pw：辭典詞條有多讀音", pct(cnt(lambda r: r["base"] == "g2pw" and "/" in r["moe"]))],
        ["g2pw：辭典查不到包含該字的詞（2 字以上）", pct(cnt(lambda r: r["moe"] == "-"))]]), "",
        "最終預期讀音來源（套政策表 `override`、詞表讀音之後）：" + "、".join("%s %s" % (k, pct(v)) for k, v in sorted(final.items(), key=lambda x: -x[1])), "",
        "各字（處數多的前 25 字＋全量字）：", ""]
    chars = {}
    for r in drows:
        chars.setdefault(r["char"], []).append(r)
    top = sorted(chars, key=lambda c: -len(chars[c]))
    keep = top[:25] + [c for c in full if c in chars and c not in top[:25]]
    out.append(md_table(["字", "處", "moe-dict", "辭典一讀但不採用（conflict／contested）", "辭典多讀音", "查不到"],
                        [[c, len(chars[c]), sum(r["base"] == "moe-dict" for r in chars[c]),
                          sum(r["base"].startswith("g2pw:") for r in chars[c]),
                          sum(r["base"] == "g2pw" and "/" in r["moe"] for r in chars[c]), sum(r["moe"] == "-" for r in chars[c])] for c in keep]))
    return "\n".join(out)


def cmd_crosscheck(a):
    rules = policy_rows(a)
    require_moe(a.detect, "detect TSV")
    drows = tsv_rows(a.detect, DETECT_COLS_MIN)
    if not drows or "base" not in drows[0]:
        raise Bad("%s 沒有教育部欄：用 detect --moe <index.json> 重跑" % a.detect)
    key = lambda r: (r["unit"], r["page"], r["sent"], r["pos"])
    dkey = {key(r): r for r in drows}

    def load_v(path):
        rows = tsv_rows(path, VERIFY_COLS) if path and os.path.exists(path) else []
        for r in rows:
            d = dkey.get(key(r), {})
            r["lex_reading"], r["moe"], r["base"] = d.get("lex_reading", "-"), d.get("moe", "-"), d.get("base", "g2pw")
        return rows
    vrows, brows = load_v(a.verify), load_v(a.baseline)
    vk, bk = {key(r): r for r in vrows}, {key(r): r for r in brows}
    pg = lambda r: "%s %s" % (r["unit"], r["page"])
    md = ["# 教育部讀音對照（moe-crosscheck）", "",
          "> 產生：`polyphone.py crosscheck`，%s。detect `%s`；verify `%s`；baseline `%s`。" % (
              time.strftime("%Y-%m-%d %H:%M"), os.path.basename(a.detect), os.path.basename(a.verify) if vrows else "-",
              os.path.basename(a.baseline) if brows else "-"),
          "> 教育部讀音＝《重編國語辭典修訂本》＋《國語辭典簡編本》裡包含該字的最長詞條（2～%d 字）；只有一讀才採用（moe-dict），多讀或查不到用 g2pW。" % MOE_MAXLEN,
          "> 審訂表＝《國語一字多音審訂表》初稿對該字的審定音與例詞，只供參考、不直接決定預期讀音。讀音標準：%s。" % STANDARD, "",
          "## 1. 預期讀音來源", "", source_table(drows, rules), ""]
    dis = [r for r in drows if moe_one(r) and r["moe"] != r["g2pw"]]
    grp = {}
    for r in dis:
        grp.setdefault((r["char"], r["g2pw"], r["moe"], r["moe_word"], r["base"]), []).append(r)
    byc = {}
    for r in dis:
        byc.setdefault((r["char"], r["g2pw"], r["moe"]), []).append(r)

    def final(r):
        e, s, _ = judge_reading(rules, r["sentence"], int(r["pos"]), r["g2pw"], r["lex_reading"], moe_used(r))
        return "%s（%s）" % (e, s.split(":")[0]) if s != "moe-dict" else e

    def tts(r):
        v = bk.get(key(r)) or vk.get(key(r))
        return "%s %s" % (v["pred"], v["tier"]) if v and v.get("tier") not in (None, "fail") else "-"
    moe = load_moe(a.moe) or {}
    review, dict_, con_ = moe.get("review", {}), moe.get("dict", {}), moe.get("concised", {})

    def rev(c):
        return {x["r"] for x in review.get(c, [])}
    md += ["## 2. g2pW 與教育部讀音不一致（%d 處）" % len(dis), "",
           "辭典對該位置只有一讀、但與 g2pW 不同的全部位置。「採用」＝分層結果：moe-dict 改用教育部讀音；g2pw:conflict（2 字詞條）／g2pw:contested（有競爭詞條）仍用 g2pW。"
           "「最終預期」再套政策表與詞表。「TTS 判讀」＝baseline（無則目前 verify）同一位置的判讀。", "",
           "### 2.1 依（字, g2pW → 教育部）", "",
           md_table(["字", "g2pW", "教育部", "處", "採用 moe-dict", "教育部讀音在審訂表", "詞條（處數）"],
                    [[c, g, m, len(rs), sum(x["base"] == "moe-dict" for x in rs), "是" if m in rev(c) else "**否**",
                      "、".join("%s（%d）" % (w, n) for w, n in sorted({x["moe_word"]: sum(y["moe_word"] == x["moe_word"] for y in rs) for x in rs}.items(), key=lambda x: -x[1])[:8])]
                     for (c, g, m), rs in sorted(byc.items(), key=lambda x: -len(x[1]))]), "",
           "### 2.2 依詞條（全部）", "",
           md_table(["詞條", "字", "g2pW", "教育部", "採用", "處", "最終預期", "TTS 判讀（例）", "單元", "例句"],
                    [[w, c, g, m, b, len(rs), final(rs[0]), tts(next((x for x in rs if tts(x) != "-"), rs[0])),
                      "、".join(sorted({x["unit"] for x in rs}))[:60], mark(rs[0]["sentence"], int(rs[0]["pos"]))[:70]]
                     for (c, g, m, w, b), rs in sorted(grp.items(), key=lambda x: (-len(x[1]), x[0]))]), ""]
    R = brows or vrows
    ch = []
    for r in R:
        if r.get("tier") in (None, "fail"):
            continue
        old = classify(dict(r, moe="-"), rules)
        new = classify(r, rules)
        if old[0] != new[0] or old[1] != new[1]:
            ch.append((r, old, new))
    trans = {}
    for r, o, n in ch:
        trans[(o[0], n[0])] = trans.get((o[0], n[0]), 0) + 1
    NM = {"ok": "唸對", "ok-accept": "接受讀法", "wrong": "唸錯", "listen": "試聽"}
    sk = sum(eligible(dict(r, moe="-"), rules) != eligible(r, rules) for r in drows)
    md += ["## 3. 因預期讀音改變而改變判定的位置（%s 的 %d 處已驗位置中 %d 處）" % ("baseline" if brows else "verify", len(R), len(ch)), "",
           "舊＝只用 g2pW、新＝教育部辭典分層；判讀（TTS 唸成什麼）不變，只有預期讀音改變。另有 %d 處的「可驗／無參考音」狀態改變（要重跑 verify 才有判讀）。" % sk, "",
           md_table(["舊判定 → 新判定", "處"], [["%s → %s" % (NM.get(o, o), NM.get(n, n)), c] for (o, n), c in sorted(trans.items(), key=lambda x: -x[1])]) if trans else "（無）", "",
           md_table(["位置", "字", "舊預期", "新預期", "教育部詞條", "TTS 判讀", "舊 → 新", "句子"],
                    [[pg(r), r["char"], o[1], n[1], dkey.get(key(r), {}).get("moe_word", "-"), "%s %s" % (r["pred"], r["tier"]),
                      "%s → %s" % (NM.get(o[0], o[0]), NM.get(n[0], n[0])), mark(r["sentence"], int(r["pos"]))[:70]]
                     for r, o, n in sorted(ch, key=lambda x: (x[0]["char"], x[0]["unit"], nk(x[0]["page"])))]) if ch else "", ""]
    pr = []
    for rule in sorted(rules, key=lambda r: r["line"]):
        hits = [r for r in drows if any(h is rule for h in policy_hits(rules, r["sentence"], int(r["pos"])))]
        dist_ = {}
        for r in hits:
            dist_[(r["moe_word"], r["moe"])] = dist_.get((r["moe_word"], r["moe"]), 0) + 1
        own = sorted({e[0].split(" ")[rule["idx"]] for e in dict_.get(rule["word"], []) + con_.get(rule["word"], [])}) if len(rule["word"]) > 1 else []
        want = {rule["readings"][0]} if rule["kind"] == "override" else set(rule["readings"])
        if not hits:
            v = "稿件裡沒有命中"
        elif own:
            ok = set(own) == want if rule["kind"] == "override" else set(own) <= want
            v = ("一致" if ok else "**不一致**") + "（辭典「%s」%s）" % (rule["word"], "／".join(own))
        else:
            v = "%s；審訂表%s此音" % ("單字規則" if len(rule["word"]) == 1 else "辭典沒有此詞", "有" if want <= rev(rule["char"]) else "**沒有**")
        pr.append([rule["kind"], rule["word"], rule["ctx"][:30], " ".join(rule["readings"]), len(hits), "／".join(own) or "-",
                   "、".join("%s→%s（%d）" % (w, m, c) for (w, m), c in sorted(dist_.items(), key=lambda x: -x[1])[:4]) or "-",
                   "／".join(sorted(rev(rule["char"]))) or "-", v, rule["origin"]])
    md += ["## 4. 政策表逐條複核（教育部讀音）", "",
           "「詞本身」＝規則的詞在修訂本＋簡編本裡給該字的讀音；「命中位置的最長詞條」可能跨詞，只供參考。`accept` 的結論看教育部讀音在不在接受範圍內。", "",
           md_table(["類型", "詞", "上下文", "讀音", "命中處", "辭典：詞本身", "命中位置的最長詞條（處）", "審訂表", "結論", "來源"], pr), ""]
    lx = [r for r in drows if r["lex"] != "-"]
    lg = {}
    for r in lx:
        lg.setdefault((r["lex"], r["lex_status"]), []).append(r)
    rows5 = []
    for (l, st), rs in sorted(lg.items(), key=lambda x: (x[0][1], -len(x[1]))):
        rd = rs[0]["lex_reading"]
        vs = [vk[key(r)] for r in rs if key(r) in vk]
        ap = [v for v in vs if v.get("applied") == "1"]
        rows5.append([l, st, len(rs), rd, sum(bopo(r["g2pw"]) == rd for r in rs),
                      "%d／%d／%d" % (sum(r["moe"] == rd for r in rs), sum(moe_one(r) and r["moe"] != rd for r in rs), sum(not moe_one(r) for r in rs)),
                      len(ap), sum(v["pred"] == rd and v["tier"] in ("exact", "clear") for v in ap), sum(v["tier"] == "unsure" for v in ap),
                      sum(v["pred"] != rd and v["tier"] in ("exact", "clear") for v in ap)])
    md += ["## 5. 詞表位置：讀音雙重確認與替換後判讀", "",
           "「g2pW 同」＝g2pW 對該位置的讀音與詞表讀音相同；「教育部 同／異／無」＝辭典一讀且相同／一讀但不同／多讀或查不到。判讀欄只算目前 verify 裡實際套用（`applied`）的位置，"
           "用替換稿合成、另一個同音字當參考。", "",
           md_table(["詞條", "status", "處", "詞表讀音", "g2pW 同", "教育部 同／異／無", "已套已驗", "判回詞表讀音", "unsure", "判為其他讀音"], rows5) if rows5 else "（無）", ""]
    bad5 = [r for r in lx if r["lex_status"] == DEFAULT_STATUS and ((moe_one(r) and r["moe"] != r["lex_reading"]) or bopo(r["g2pw"]) != r["lex_reading"])]
    if bad5:
        md += ["詞表讀音與 g2pW 或教育部不同的位置（%d 處，逐一看是不是換錯）：" % len(bad5), "",
               md_table(["位置", "詞條", "詞表讀音", "g2pW", "教育部（詞條）", "句子"],
                        [[pg(r), r["lex"], r["lex_reading"], bopo(r["g2pw"]), "%s（%s）" % (r["moe"], r["moe_word"]), mark(r["sentence"], int(r["pos"]))[:70]] for r in bad5]), ""]
    units = sorted({r["unit"] for r in drows}, key=nk)
    sub, wr, un = {}, {}, {}
    for r in drows:
        if r["lex_status"] == DEFAULT_STATUS and r["lex_char"] != "-":
            sub.setdefault(r["unit"], {}).setdefault(r["page"], set()).add(r["lex"])
    for r in vrows:
        if r.get("applied") == "1" or r.get("tier") in (None, "fail"):
            continue
        res = classify(r, rules)[0]
        if res == "wrong":
            wr.setdefault(r["unit"], set()).add(r["page"])
        elif res == "listen":
            un.setdefault(r["unit"], set()).add(r["page"])
    rows6 = [[u, len(sub.get(u, {})), "、".join(sorted(sub.get(u, {}), key=nk)) or "-",
              "、".join(sorted(wr.get(u, set()), key=nk)) or "-", len(un.get(u, set()))] for u in units]
    allp = sum(len(v) for v in sub.values())
    md += ["## 6. 重出範圍（以目前詞表 `%s` 為準）" % DEFAULT_STATUS, "",
           "「會變的頁」＝詞表替換會改變送 TTS 的文字（重出後音訊會不同）；「仍唸錯的頁」＝目前 verify 判為唸錯、而且該位置沒有被詞表替換（詞表沒涵蓋，重出也不會變）；"
           "「試聽頁數」＝unsure 尚未定案。共 %d 單元、%d 頁會變。" % (sum(1 for u in units if sub.get(u)), allp), "",
           md_table(["單元", "會變的頁數", "會變的頁（詞表替換）", "仍唸錯的頁（未修）", "試聽頁數"], rows6), "",
           "各頁套到的詞條：", "",
           md_table(["單元", "頁", "詞條"], [[u, p, "、".join(sorted(ls))] for u in units for p, ls in sorted(sub.get(u, {}).items(), key=lambda x: nk(x[0]))]) if sub else "（無）", ""]
    manual = os.path.join(os.path.dirname(os.path.abspath(a.out)), "moe-crosscheck-manual.md")
    if os.path.exists(manual):  # 人工判斷：重產報告時保留
        md += ["---", "", read(manual).strip(), ""]
    write(a.out, "\n".join(md))
    print("OK %s：不一致 %d 處、判定變更 %d 處、%d 單元 %d 頁會變%s" % (a.out, len(dis), len(ch), sum(1 for u in units if sub.get(u)), allp,
                                                       "（含 moe-crosscheck-manual.md）" if os.path.exists(manual) else ""))
    return 0


# ── AI 讀音校對（review）：執行 skill 的 AI 判斷讀音、腳本把關；腳本不呼叫任何 LLM ──

READ_COLS = ["位置", "字", "原詞", "前後文", "詞表", "建議讀音", "信心", "理由", "來源"]
CONFIDENCE = ("high", "medium", "low")
ONE_SYL = re.compile(r"˙?[ㄅ-ㄩ]+[ˉˊˇˋ]?|[ㄅ-ㄩ]+˙")


def norm_syl(s):
    """單一音節正規化：˙ 放前面、一聲的 ˉ 拿掉；不合法 → None"""
    s = (s or "").strip()
    if not ONE_SYL.fullmatch(s):
        return None
    if s.endswith("˙"):
        s = "˙" + s[:-1]
    return s.replace("ˉ", "")


def lex_cover(rows, text):
    """詞表（四層合併、有讀音的列）對每個位置給的讀音 → {位置: (詞條, 該字讀音或 None)}"""
    cov = {}
    for i, r in match([r for r in rows if r["reading"]], text):
        rd = r["reading"].split()
        for k in range(len(r["src"])):
            cov[i + k] = (r, rd[k] if len(rd) == len(r["src"]) else None)
    return cov


def review_chars(a):
    chars = ""
    for part in (a.scope or "risk,refs").split(","):
        part = part.strip()
        if part == "risk":
            chars += load_risk(a.risk)
        elif part == "refs":
            chars += "".join(load_refs(a.refs))
        elif part == "lexicon":
            chars += "".join(r["src"] for r in lexicon_rows(a) if len(r["src"]) == 1)
        elif part:
            raise Bad("--scope 只能是 risk、refs、lexicon 的組合：%s" % part)
    chars += a.chars or ""
    return "".join(dict.fromkeys(c for c in chars if HAN1.match(c)))


def cmd_review_prepare(a):
    text = read(a.txt)
    chars = review_chars(a)
    rows = lexicon_rows(a)
    cov = lex_cover(rows, text)
    pos = [i for i, c in enumerate(text) if c in chars]
    out = a.out or re.sub(r"\.txt$", "", a.txt) + ".readings.tsv"
    lines = ["# 讀音標註檔（tts-polyphone review prepare 產生，給執行 skill 的 AI 填；格式見 references/ai-review.md）",
             "# 稿件：%s（%d 字）；要判斷的字：%s；共 %d 處，每段 %d 處" % (os.path.basename(a.txt), len(text), chars, len(pos), a.chunk),
             "# 填法：每列只填「建議讀音」（該字的注音，含聲調；一聲不標、輕聲 ˙ 寫在前面）、「信心」（high／medium／low）、「理由」（一句話）。",
             "# 「位置」「字」「前後文」不要改；「詞表」欄有值的位置由詞表決定讀音（套用時詞表優先），仍請填你的判斷，不同時會列成衝突。",
             "# 不確定就填 low：low 的位置會進試聽清單、不會自動處理。不要改原文稿。",
             "\t".join(READ_COLS)]
    for n, i in enumerate(pos):
        if n % a.chunk == 0:
            lines.append("# 段 %d（第 %d～%d 處）" % (n // a.chunk + 1, n + 1, min(n + a.chunk, len(pos))))
        ctx = (text[max(0, i - 12):i] + "【" + text[i] + "】" + text[i + 1:i + 13]).replace("\t", " ").replace("\r", " ").replace("\n", " ")
        lx = cov.get(i)
        word = lx[0]["src"] if lx else text[i]
        lxs = "%s %s（%s）" % (lx[0]["src"], lx[0]["reading"], lx[0]["layer"]) if lx else "-"
        lines.append("\t".join([str(i), text[i], word, ctx, lxs, "", "", "", "ai"]))
    write(out, "\n".join(lines) + "\n")
    print("OK %s：%d 處（%d 段）要判斷；詞表已涵蓋 %d 處" % (out, len(pos), (len(pos) + a.chunk - 1) // a.chunk if pos else 0,
                                                 sum(1 for i in pos if i in cov)))
    return 0


def load_readings(path, text, strict_fill=True):
    """→ ({位置: dict}, 錯誤 list)：格式、注音、位置對得上原文"""
    head, rows, _ = raw_rows(path)
    errs = []
    if head is None:
        return {}, ["讀不到標註檔或沒有表頭：%s" % path]
    miss = [c for c in ("位置", "字", "建議讀音", "信心") if c not in head]
    if miss:
        return {}, ["表頭少了欄：%s" % "、".join(miss)]
    out = {}
    for k, r in enumerate(rows, 1):
        where = "第 %d 筆（位置 %s）" % (k, r.get("位置", ""))
        try:
            i = int(r["位置"])
        except ValueError:
            errs.append("%s：位置不是整數" % where); continue
        if not 0 <= i < len(text):
            errs.append("%s：位置超出原文（原文 %d 字）" % (where, len(text))); continue
        if text[i] != r["字"]:
            errs.append("%s：原文這個位置是「%s」，標註檔寫「%s」（位置對不上）" % (where, text[i], r["字"])); continue
        if i in out:
            errs.append("%s：位置重複" % where); continue
        rd = norm_syl(r["建議讀音"])
        if not r["建議讀音"].strip():
            if strict_fill:
                errs.append("%s「%s」：建議讀音沒填" % (where, r["字"]))
            continue
        if rd is None:
            errs.append("%s「%s」：建議讀音不是一個合法的注音音節：%s" % (where, r["字"], r["建議讀音"])); continue
        conf = r["信心"].strip().lower()
        if conf not in CONFIDENCE:
            errs.append("%s「%s」：信心要是 high、medium 或 low：%s" % (where, r["字"], r["信心"])); continue
        out[i] = dict(r, pos=i, reading=rd, conf=conf)
    return out, errs


def cmd_review_check(a):
    text = read(a.txt)
    ann, errs = load_readings(a.readings, text)
    for e in errs:
        print("ERR %s" % e)
    if errs:
        print("CHECK-READINGS 不合格：%d 個錯誤（修正標註檔後重跑）" % len(errs))
        return 1
    rules, rows = policy_rows(a), lexicon_rows(a)
    cov = lex_cover(rows, text)
    moe = load_moe(a.moe) if a.moe and a.moe != "none" else None
    det = {}
    if a.detect:
        drows = tsv_rows(a.detect, DETECT_COLS_MIN)
        stem = re.sub(r"\.txt$", "", os.path.basename(a.txt))
        multi = len({r["page"] for r in drows}) > 1
        for r in drows:
            if multi and r["page"] != stem:
                continue  # detect 含多份稿件：只取同名的那份
            det[int(r["page_pos"])] = r
    if STANDARD == "moe-strict" and moe is None and not (a.detect and detect_moe_used(a.detect)):
        raise NoMoe("沒有教育部資料，無法用嚴格模式（moe-strict）：review check 要給 --moe <index.json>，或用 --moe 產生的 --detect")
    sents = sentences(text)
    listen, conflict, agree = [], [], 0
    for i in sorted(ann):
        r = ann[i]
        st = next(((n, at, s) for n, at, s in sents if at <= i < at + len(s)), (0, 0, text))
        _, at, s = st
        k = i - at
        why = []
        lx = cov.get(i)
        if lx and lx[1] and bopo(lx[1]) != r["reading"]:
            conflict.append((r, lx))
            why.append("詞表（%s，%s）給 %s" % (lx[0]["src"], lx[0]["layer"], lx[1]))
        d = det.get(i)
        g2 = bopo(d["g2pw"]) if d else ""
        mo = ""
        if d and d.get("base") == "moe-dict":
            mo = d.get("moe", "")
        elif moe:
            mw, mr, other = moe_lookup(moe, s, k)
            if len(mr) == 1 and moe_base(mw, mr, other, g2 or mr[0]) == "moe-dict":
                mo = mr[0]
        exp, src, acc = judge_reading(rules, s, k, g2 or r["reading"], (lx[1] if lx and lx[1] else "-"), mo or "-")
        if mo and r["reading"] != mo and r["reading"] not in acc - {exp}:
            why.append("教育部（%s）%s" % (mw if not d else d.get("moe_word", ""), mo) if not d else "教育部（%s）%s" % (d.get("moe_word", ""), mo))
        if g2 and r["reading"] != g2 and r["reading"] not in acc:
            why.append("g2pW %s" % g2)
        if not lx and r["reading"] not in acc:
            why.append("政策表預期 %s（%s）" % (exp, src))
        if STANDARD == "moe-strict" and mo and r["reading"] != mo and not any("教育部" in w for w in why):
            why.append("moe-strict：教育部 %s" % mo)
        if r["conf"] == "low":
            why.append("AI 信心 low")
        if why:
            listen.append((r, why))
        else:
            agree += 1
    out = a.out or re.sub(r"\.tsv$", "", a.readings) + ".listen.md"
    md = ["# 讀音標註檢查（review check）", "",
          "> 稿件 `%s`、標註檔 `%s`；讀音標準 %s；對照：詞表（%s）%s%s。" % (
              os.path.basename(a.txt), os.path.basename(a.readings), STANDARD, "、".join(a.layers),
              "、教育部索引" if moe else "", "、detect（g2pW%s）" % ("＋教育部" if a.detect and detect_moe_used(a.detect) else "") if det else ""),
          "> 原文稿與字幕檔都沒有改。下面的位置要人耳試聽確認；確認後要記成詞表才用 `learn add`（不自動學習）。", "",
          "## 詞表與 AI 標註衝突（%d 處；套用時以詞表為準）" % len(conflict), "",
          md_table(["位置", "前後文", "詞表", "AI", "AI 理由"],
                   [[r["pos"], r.get("前後文", ""), "%s %s（%s）" % (lx[0]["src"], lx[1], lx[0]["layer"]), r["reading"], r.get("理由", "")] for r, lx in conflict]) if conflict else "（無）", "",
          "## 試聽清單（%d 處：意見不同或信心 low）" % len(listen), "",
          md_table(["位置", "前後文", "AI 建議", "信心", "不同意見", "AI 理由", "你聽到的"],
                   [[r["pos"], r.get("前後文", ""), r["reading"], r["conf"], "；".join(w), r.get("理由", ""), ""] for r, w in listen]) if listen else "（無）", ""]
    write(out, "\n".join(md))
    print("CHECK-READINGS %d 處：一致 %d、試聽 %d、詞表衝突 %d → %s" % (len(ann), agree, len(listen), len(conflict), out))
    return 0


def readings_plan(a, text, rows, hits):
    """apply --readings：詞表命中以外、AI 標註的位置 → [(位置, 讀音, 標註)]；衝突與略過另列"""
    ann, errs = load_readings(a.readings, text, strict_fill=False)
    if errs:
        raise Bad("標註檔有錯（先跑 review check）：%s" % "；".join(errs[:5]))
    covered = {}
    for i, r in hits:
        rd = r["reading"].split()
        for k in range(len(r["src"])):
            covered[i + k] = (r, rd[k] if len(rd) == len(r["src"]) else None)
    use, conflicts = [], []
    for i in sorted(ann):
        x = ann[i]
        if i in covered:
            r, rd = covered[i]
            if rd and bopo(rd) != x["reading"]:
                conflicts.append((i, x, r, rd))
            continue
        use.append((i, x))
    for i, x, r, rd in conflicts:
        print("CONFLICT 位置 %d「%s」：詞表「%s」（%s）給 %s、AI 給 %s → 以詞表為準（要改就改詞表）" % (i, x["字"], r["src"], r.get("layer", "-"), rd, x["reading"]), file=sys.stderr)
    return use, conflicts


def apply_readings_substitute(a, text, tts, rows):
    """edge-tts：AI 標註的位置依讀音換成 refs.tsv 的同音字（等長、讀音單一、原文沒有出現過）；找不到就不換、列試聽"""
    refs = load_refs(a.refs)
    hits = substitute([r for r in rows if r["status"] in a._want], text)[1]
    use, _ = readings_plan(a, text, rows, hits)
    out, done, skip = list(tts), [], []
    allow = CONFIDENCE[:CONFIDENCE.index(a.readings_confidence) + 1]
    for i, x in use:
        if x["conf"] not in allow:
            skip.append((i, x, "信心 %s" % x["conf"])); continue
        cand = [h for h in refs.get(x["字"], {}).get(x["reading"], "") if h != x["字"] and h not in text and h not in "".join(out)]
        if not cand:
            skip.append((i, x, "refs.tsv 沒有可用的同音字（或同音字已出現在稿件）")); continue
        out[i] = cand[0]; done.append((i, x, cand[0]))
    for i, x, h in done:
        print("%d\t%s\t%s\t%s\tai" % (i, x["字"], h, x["reading"]))
    for i, x, why in skip:
        print("LISTEN 位置 %d「%s」%s：%s，沒有替換" % (i, x["字"], x["reading"], why), file=sys.stderr)
    return "".join(out)


# ── 校正紀錄（learn）與詞表分層（lexicon） ──

LEARN_EXTRA = ["判定", "日期", "讀音標準", "範圍", "範例句"]
LEARN_LEX_HEADER = LEX_HEADER + "\t" + "\t".join(LEARN_EXTRA)
LEARN_POL_HEADER = POL_HEADER + "\t" + "\t".join(LEARN_EXTRA)
LEARN_HEAD_NOTE = ("# 累積詞表（tts-polyphone learn 寫入；不建議手改，要改讀音請改同目錄的 %s）\n"
                   "# 每筆是經 verify（exact／clear）或人耳試聽確認過的校正紀錄；skill 安裝、更新、重裝都不會改這個檔。\n")
METHODS = {"exact": "參考音比對 exact", "clear": "參考音比對 clear", "listen": "人耳試聽"}


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def raw_rows(path):
    """TSV → (表頭 list, [dict]、註解行)；不存在 → (None, [], [])"""
    if not os.path.isfile(path):
        return None, [], []
    head, rows, notes = None, [], []
    for ln in read(path).splitlines():
        if not ln.strip():
            continue
        if ln.startswith("#"):
            if head is None:
                notes.append(ln)
            continue
        f = ln.split("\t")
        if head is None:
            head = f; continue
        rows.append(dict(zip(head, f + [""] * (len(head) - len(f)))))
    return head, rows, notes


def save_rows(path, header, rows, notes):
    lines = notes + ["\t".join(header)] + ["\t".join(str(r.get(h, "")).replace("\t", " ").replace("\n", " ") for h in header) for r in rows]
    write(path, "\n".join(lines) + "\n")


def lex_key(src, ctx):
    return (src, (ctx or "-").strip() or "-")


def all_layer_rows(a, kind):
    """每層的原始列：[(層, 檔, [dict])]"""
    out = []
    keep = a.layers
    a.layers = LAYERS if a.lexicon or a.policy else LAYERS[:3]
    try:
        for layer, f in layer_files(a, kind):
            out.append((layer, f, raw_rows(f)[1]))
    finally:
        a.layers = keep
    return out


def learn_lex_entry(a, src, dst, reading, ctx, engine, method, example, note, local):
    if not src or not reading:
        raise Bad("learn add 要有 --src 與 --reading")
    if method not in METHODS:
        raise Bad("--method 要是 exact、clear 或 listen（人耳試聽）")
    if not engine or ":" not in engine:
        raise Bad("--engine 要寫成 引擎:聲音（例 edge-tts:zh-TW-HsiaoChenNeural）：讀音判定是某個聲音的實測結果")
    if dst and (len(dst) != len(src) or dst == src):
        raise Bad("替換必須和原詞等長且不同：%s → %s" % (src, dst))
    parse_ctx(ctx or "-", "--ctx")
    sapi_ph(reading, src, "--reading")  # 注音音節要認得、音節數要對
    date = now_iso()[:10]
    return {"原詞": src, "替換": dst, "讀音": reading, "上下文條件": ctx or "-", "適用": engine, "status": "confirmed-wrong",
            "來源": "%s %s（%s）" % (engine, METHODS[method], date), "備註": note,
            "判定": method, "日期": now_iso(), "讀音標準": STANDARD, "範圍": "本機" if local else "通用", "範例句": example}


def learn_conflicts(a, e):
    """→ (衝突 [(層, 檔, 列)], 相同 [(層, 檔)])：同（原詞, 上下文條件）但讀音或替換不同＝衝突"""
    key, bad, same = lex_key(e["原詞"], e["上下文條件"]), [], []
    for layer, f, rows in all_layer_rows(a, "lexicon"):
        for r in rows:
            if lex_key(r.get("原詞", ""), r.get("上下文條件", "")) != key:
                continue
            if r.get("讀音", "").split() == e["讀音"].split() and r.get("替換", "") == e["替換"]:
                same.append((layer, f))
            else:
                bad.append((layer, f, r))
    return bad, same


def cmd_learn_add(a):
    lex_p, _ = learned_paths()
    entries = []
    if a.from_suggestions:
        if not a.ids:
            raise Bad("--from-suggestions 要用 --ids 指定要記錄的建議（例 S001,S003）：report 的建議不自動寫入")
        want = [x.strip() for x in a.ids.split(",") if x.strip()]
        head, rows, _ = raw_rows(a.from_suggestions)
        if head is None:
            raise Bad("讀不到 %s" % a.from_suggestions)
        by = {r["id"]: r for r in rows}
        for i in want:
            r = by.get(i)
            if not r:
                raise Bad("%s 沒有 %s" % (a.from_suggestions, i))
            engine = a.engine or "%s:%s" % (r.get("引擎", ""), r.get("聲音", ""))
            tier = r.get("判定", "")
            method = a.method or ("exact" if re.search(r"exact [1-9]", tier) else "clear")
            # 建議只有那個字的讀音：整詞讀音要使用者給（--reading）或只有 1 字詞
            reading = a.reading or (r["讀音"] if len(HAN1.findall(r["原詞"])) == 1 else "")
            if not reading:
                raise Bad("%s「%s」是多字詞：建議只有「%s」的讀音 %s，請用 --reading 給整詞讀音（一次記一筆）" % (i, r["原詞"], r["字"], r["讀音"]))
            entries.append(learn_lex_entry(a, r["原詞"], a.dst if a.dst is not None else r["替換"], reading, a.ctx or "-", engine, method,
                                           a.example or r.get("範例句", ""), a.note or "由 report 建議 %s 確認" % i, a.local))
    else:
        entries.append(learn_lex_entry(a, a.src, a.dst or "", a.reading, a.ctx or "-", a.engine, a.method, a.example, a.note, a.local))
    head, rows, notes = raw_rows(lex_p)
    if head is None:
        head, notes = LEARN_LEX_HEADER.split("\t"), (LEARN_HEAD_NOTE % "lexicon-custom.tsv").rstrip("\n").split("\n")
    rc, wrote = 0, 0
    for e in entries:
        bad, same = learn_conflicts(a, e)
        if same and not bad:
            print("SAME 「%s」（%s）已在 %s，不重複記錄" % (e["原詞"], e["上下文條件"], "、".join(LAYER_NAMES[l] for l, _ in same)))
            continue
        if bad and not a.replace:
            print("CONFLICT 「%s」（上下文 %s）與既有詞條不同，沒有寫入；確認要記錄這筆就加 --replace：" % (e["原詞"], e["上下文條件"]))
            for layer, f, r in bad:
                print("  %s %s：讀音 %s、替換 %s" % (LAYER_NAMES[layer], os.path.basename(f), r.get("讀音", ""), r.get("替換", "") or "-"))
            print("  新：讀音 %s、替換 %s" % (e["讀音"], e["替換"] or "-"))
            rc = 1
            continue
        key = lex_key(e["原詞"], e["上下文條件"])
        rows = [r for r in rows if lex_key(r.get("原詞", ""), r.get("上下文條件", "")) != key]  # --replace：累積詞表同鍵的舊列換掉
        rows.append(e); wrote += 1
        hi = [l for l, _, _ in bad if LAYERS.index(l) > LAYERS.index("learned")]
        print("OK 記錄「%s」→ 讀音 %s、替換 %s（%s）%s" % (e["原詞"], e["讀音"], e["替換"] or "-", e["來源"],
                                                    "；注意：%s 有同鍵詞條，它的優先順序比累積詞表高，仍會蓋過這筆" % "、".join(LAYER_NAMES[l] for l in hi) if hi else ""))
    if wrote:
        save_rows(lex_p, head, rows, notes)
    return rc


def cmd_learn_policy(a):
    _, pol_p = learned_paths()
    if a.kind not in ("accept", "override") or not a.word or not a.char or not a.reading:
        raise Bad("learn policy 要有 --kind accept|override、--word、--char、--reading")
    if len(a.char) != 1 or a.char not in a.word:
        raise Bad("--char 要是 --word 裡的一個字")
    if a.method not in METHODS:
        raise Bad("--method 要是 exact、clear 或 listen")
    rds = [bopo(x) for x in a.reading.split()]
    if a.kind == "override" and len(rds) != 1:
        raise Bad("override 的讀音只能一個")
    parse_ctx(a.ctx or "-", "--ctx")
    e = {"類型": a.kind, "詞": a.word, "字": a.char, "上下文條件": a.ctx or "-", "讀音": " ".join(rds),
         "來源": "%s %s（%s）" % (a.engine or "-", METHODS[a.method], now_iso()[:10]), "備註": a.note,
         "判定": a.method, "日期": now_iso(), "讀音標準": STANDARD, "範圍": "本機" if a.local else "通用", "範例句": a.example}
    key = (a.kind, a.word, a.char, e["上下文條件"])
    bad = []
    for layer, f, rows in all_layer_rows(a, "policy"):
        for r in rows:
            if (r.get("類型"), r.get("詞"), r.get("字"), r.get("上下文條件", "-") or "-") == key and \
                    sorted(bopo(x) for x in r.get("讀音", "").split()) != sorted(rds):
                bad.append((layer, f, r))
    if bad and not a.replace:
        print("CONFLICT 政策 %s「%s」與既有規則的讀音不同，沒有寫入；確認要記錄就加 --replace：" % (a.kind, a.word))
        for layer, f, r in bad:
            print("  %s %s：%s" % (LAYER_NAMES[layer], os.path.basename(f), r.get("讀音", "")))
        return 1
    head, rows, notes = raw_rows(pol_p)
    if head is None:
        head, notes = LEARN_POL_HEADER.split("\t"), (LEARN_HEAD_NOTE % "policy-custom.tsv").rstrip("\n").split("\n")
    rows = [r for r in rows if (r.get("類型"), r.get("詞"), r.get("字"), r.get("上下文條件", "-") or "-") != key]
    rows.append(e)
    save_rows(pol_p, head, rows, notes)
    print("OK 記錄政策 %s「%s」%s：%s" % (a.kind, a.word, a.char, e["讀音"]))
    return 0


def cmd_learn_list(a):
    for (label, path) in zip(("累積詞表", "累積政策表"), learned_paths()):
        head, rows, _ = raw_rows(path)
        print("%s %s：%s" % (label, path, "%d 筆" % len(rows) if head else "（還沒有）"))
        for r in rows:
            if "原詞" in r:
                print("  %s\t%s\t%s\t%s\t%s\t%s" % (r["原詞"], r.get("替換", "") or "-", r.get("讀音", ""), r.get("上下文條件", "-"), r.get("適用", ""), r.get("來源", "")))
            else:
                print("  %s\t%s\t%s\t%s\t%s" % (r.get("類型", ""), r.get("詞", ""), r.get("字", ""), r.get("讀音", ""), r.get("來源", "")))
    return 0


def cmd_learn_export(a):
    """累積詞表 → 可併入下一版 skill 起始詞表的格式（去掉範例句與日期時間、證據只留描述），附建議分類；不改 skill"""
    lex_p, pol_p = learned_paths()
    builtin = {lex_key(r[0], r[3]): r for _, r in ((n, c + [""] * 8) for n, c in table_rows(DEFAULT_LEXICON, "詞表"))} \
        if os.path.isfile(DEFAULT_LEXICON) else {}
    out_dir = a.out_dir or os.path.join(a.workdir, "learn-export")
    head, rows, _ = raw_rows(lex_p)
    lines = ["# tts-polyphone 累積詞表匯出（%s）。格式同 skill 的 data/lexicon-starter.tsv，另加「分類」欄：" % now_iso(),
             "# 建議併入＝可以收進下一版 skill 的起始詞表；只留本機＝專案專用、單字無上下文、或內建已有。併入時刪掉「分類」欄。",
             LEX_HEADER + "\t分類"]
    n_in = n_local = 0
    for r in rows:
        key = lex_key(r.get("原詞", ""), r.get("上下文條件", ""))
        why = ""
        if r.get("範圍") == "本機":
            why = "只留本機（專案專用）"
        elif len(HAN1.findall(r.get("原詞", ""))) < 2 and (r.get("上下文條件", "-") or "-") == "-":
            why = "只留本機（單字、沒有上下文條件，全域套用會誤套）"
        elif key in builtin and builtin[key][2].split() == r.get("讀音", "").split() and builtin[key][1] == r.get("替換", ""):
            why = "只留本機（內建已有）"
        cls = why or "建議併入"
        n_in += cls == "建議併入"; n_local += cls != "建議併入"
        src_desc = "%s %s" % (r.get("適用", ""), METHODS.get(r.get("判定", ""), r.get("判定", "")))
        lines.append("\t".join([r.get("原詞", ""), r.get("替換", ""), r.get("讀音", ""), r.get("上下文條件", "-") or "-", r.get("適用", "*"),
                                r.get("status", "confirmed-wrong"), src_desc, r.get("備註", ""), cls]))
    write(os.path.join(out_dir, "lexicon-export.tsv"), "\n".join(lines) + "\n")
    ph, prow, _ = raw_rows(pol_p)
    pl = ["# tts-polyphone 累積政策表匯出（%s）。格式同 data/policy-starter.tsv，另加「分類」欄。" % now_iso(), POL_HEADER + "\t分類"]
    for r in prow:
        cls = "只留本機（專案專用）" if r.get("範圍") == "本機" else "建議併入"
        pl.append("\t".join([r.get("類型", ""), r.get("詞", ""), r.get("字", ""), r.get("上下文條件", "-") or "-", r.get("讀音", ""),
                             METHODS.get(r.get("判定", ""), r.get("判定", "")), r.get("備註", ""), cls]))
    write(os.path.join(out_dir, "policy-export.tsv"), "\n".join(pl) + "\n")
    print("OK 匯出 %s：詞表 %d 筆（建議併入 %d、只留本機 %d）、政策表 %d 筆；skill 本身沒有改動" % (out_dir, len(rows), n_in, n_local, len(prow)))
    return 0


def cmd_learn_promote(a):
    """把一筆累積紀錄搬到自訂詞彙表（使用者之後自己維護）"""
    lex_p, _ = learned_paths()
    ensure_custom()
    cus_p = shared_paths()["custom"][0]
    head, rows, notes = raw_rows(lex_p)
    key = lex_key(a.word, a.ctx or "-")
    hit = [r for r in rows if lex_key(r.get("原詞", ""), r.get("上下文條件", "")) == key]
    if not hit:
        raise Bad("累積詞表沒有「%s」（上下文 %s）：learn list 看有哪些" % (a.word, a.ctx or "-"))
    ch, crows, cnotes = raw_rows(cus_p)
    if ch is None:
        ch, cnotes = LEX_HEADER.split("\t"), []
    if any(lex_key(r.get("原詞", ""), r.get("上下文條件", "")) == key for r in crows):
        print("CONFLICT 自訂詞彙表已有「%s」（上下文 %s）：沒有搬，請自己編輯 %s" % (a.word, a.ctx or "-", cus_p))
        return 1
    r = dict(hit[0]); r["來源"] = r.get("來源", "") + "；由累積詞表搬來"
    crows.append(r)
    save_rows(cus_p, ch, crows, cnotes)
    save_rows(lex_p, head, [x for x in rows if x is not hit[0]], notes)
    print("OK「%s」已從累積詞表搬到自訂詞彙表 %s" % (a.word, cus_p))
    return 0


def cmd_lexicon(a):
    """列出各層檔案、筆數；--word：這個詞最後採用哪一層"""
    keep = a.layers
    print("讀音標準：%s；使用的層：%s" % (STANDARD, "、".join(keep)))
    for layer in LAYERS:
        a.layers = [layer]
        lf, pf = layer_files(a, "lexicon"), layer_files(a, "policy")
        sp = shared_paths()
        path = {"builtin": DEFAULT_LEXICON, "learned": sp["learned"][0], "custom": sp["custom"][0], "project": a.lexicon or "（沒有 --lexicon）"}[layer]
        n_l = len(load_lexicon(lf[0][1])) if lf else 0
        n_p = len(load_policy(pf[0][1])) if pf else 0
        print("%s %s%s：%s（詞表 %d 筆、政策表 %d 筆）" % ("●" if layer in keep else "○", layer, "", path, n_l, n_p))
        print("    %s；%s" % (LAYER_NAMES[layer], {"builtin": "隨 skill 版本更新、會被覆蓋", "learned": "learn 寫入；skill 更新不會動",
                                                   "custom": "手改、存檔後下一次執行就生效；skill 更新不會動", "project": "每次執行用 --lexicon／--policy 指定"}[layer]))
    a.layers = keep
    if a.word:
        rows_all = []
        for layer, f in layer_files(a, "lexicon"):
            rows_all += [(layer, r) for r in load_lexicon(f, a.engine) if r["src"] == a.word]
        used = {(r["src"], r["ctx"]): (l, r) for l, r in sorted(rows_all, key=lambda x: LAYERS.index(x[0]))}
        print("「%s」：%s" % (a.word, "沒有詞條" if not rows_all else ""))
        for (src, ctx), (l, r) in used.items():
            print("  採用 %s：讀音 %s、替換 %s、上下文 %s、status %s（%s 第 %d 行）" % (l, r["reading"], r["dst"] or "-", ctx, r["status"], r["where"].split(":")[0], r["line"]))
            for l2, r2 in rows_all:
                if (r2["src"], r2["ctx"]) == (src, ctx) and l2 != l:
                    print("    被蓋過 %s：讀音 %s、替換 %s" % (l2, r2["reading"], r2["dst"] or "-"))
    return 0


# ── 現成影片／音檔＋字幕（1.1.0；實作在 scripts/media.py，只有 media 子指令會載入） ──

MEDIA_EXTS = (".mp4", ".mkv", ".mov", ".m4v", ".webm", ".avi", ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus")
FFMPEG_HINT = ("找不到 ffmpeg／ffprobe（media 子指令與 verify 都要）。安裝後重開終端機，或用環境變數 TTS_POLYPHONE_FFMPEG 指到放 ffmpeg 的目錄：\n"
               "  Windows：winget install Gyan.FFmpeg\n"
               "  macOS：brew install ffmpeg\n"
               "  Debian／Ubuntu：sudo apt install ffmpeg")


class NoFfmpeg(Bad):
    """找不到 ffmpeg／ffprobe：exit 2，印三平台安裝提示"""


def ffmpeg_bin(name="ffmpeg"):
    """ffmpeg／ffprobe 的路徑：TTS_POLYPHONE_FFMPEG（目錄）→ PATH；找不到 → NoFfmpeg"""
    d = os.environ.get("TTS_POLYPHONE_FFMPEG", "").strip()
    if d:
        for c in (name + ".exe", name) if os.name == "nt" else (name,):
            p = os.path.join(d, c)
            if os.path.isfile(p):
                return p
        print("WARN TTS_POLYPHONE_FFMPEG=%s 裡沒有 %s，改找 PATH" % (d, name), file=sys.stderr)
    p = shutil.which(name)
    if not p:
        raise NoFfmpeg(FFMPEG_HINT)
    return p


def media_module():
    """依路徑載入同目錄的 media.py（python -I 不會把腳本目錄加進 sys.path）"""
    import importlib.util
    path = os.path.join(HERE, "media.py")
    if not os.path.isfile(path):
        raise Bad("找不到 %s：skill 安裝不完整，請重裝 tts-polyphone 1.2.0" % path)
    spec = importlib.util.spec_from_file_location("tts_polyphone_media", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def azure_module():
    """依路徑載入同目錄的 azure_tts.py（1.2.0；金鑰儲存、連線檢查、聲音清單、REST 合成）"""
    import importlib.util
    path = os.path.join(HERE, "azure_tts.py")
    if not os.path.isfile(path):
        raise Bad("找不到 %s：skill 安裝不完整，請重裝 tts-polyphone 1.2.0" % path)
    if "tts_polyphone_azure" in sys.modules:
        return sys.modules["tts_polyphone_azure"]
    spec = importlib.util.spec_from_file_location("tts_polyphone_azure", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.PACE_FACTORY = azure_pace  # 1.2.1：synth 沒拿到 pace 時用本行程共用的 Azure 配速層
    sys.modules["tts_polyphone_azure"] = mod
    return mod


def media_parsers(sub):
    s = sub.add_parser("media", help="現成影片／音檔＋字幕：匯入（import）、比對原聲音（voice）、原片讀音檢查（verify）、量測語速（rate）、修正（fix）")
    ms = s.add_subparsers(dest="media_cmd", required=True)
    t = ms.add_parser("import", help="影片或音檔＋字幕 → 原文稿、條目與句子對照、16 kHz 音軌（不呼叫 TTS；要 ffmpeg）")
    t.add_argument("inputs", nargs="+", help="影片或音檔（mp4 mkv mov webm mp3 wav m4a…），或含它們的資料夾；字幕找同名的 .srt .vtt .ass .ssa .sbv .lrc")
    t.add_argument("--subs", default="", help="字幕檔（只給一個媒體檔時；預設找同名字幕）")
    t.add_argument("--encoding", default="", help="字幕沒有 BOM 又不是 UTF-8 時的編碼（例 big5、cp950）")
    t.add_argument("--style", default="", help="ASS／SSA：只取這些樣式（逗號分隔）；預設只取含漢字的行、同時間同文字只算一次")
    t.add_argument("--audio-stream", type=int, default=None, help="第幾條音軌（從 0 起；預設＝標成預設的音軌，否則第一條）")
    t = ms.add_parser("voice", help="比對影片的聲音與語速是哪個 edge-tts 聲音（要 edge-tts、librosa、ffmpeg）")
    t.add_argument("target", help="匯入過的影片／音檔，或它的匯入目錄（.tts-polyphone/media/<檔名>/）")
    t.add_argument("--voice", default="", help="另外加的候選聲音（逗號分隔）；和 --rate 一起給＝跳過比對、直接採用")
    t.add_argument("--rate", default="", help="語速（例 +10%%）；給了就不估語速")
    t.add_argument("--sentences", type=int, default=8, help="挑幾句比對（6～10；預設 %(default)s）")
    t.add_argument("--cache", default=None, help="合成快取目錄（預設 <媒體所在資料夾>/.tts-polyphone/cache；--workdir 指定時 <workdir>/cache）")
    t.add_argument("--jobs", type=int, default=None, help="edge-tts 同時請求數上限（預設：環境變數 TTS_POLYPHONE_EDGE_JOBS，否則 %d）" % EDGE_JOBS)
    t.add_argument("--edge-gap", type=float, default=None, help="edge-tts 相鄰兩次請求的最短間隔秒數（預設：TTS_POLYPHONE_EDGE_GAP，否則 %g）" % EDGE_GAP)
    t.add_argument("--edge-stop", type=int, default=None, help="edge-tts 連續幾句合成失敗就停下（預設：TTS_POLYPHONE_EDGE_STOP，否則 %d）" % EDGE_STOP)
    t.add_argument("--max-dist", type=float, default=None, help="聲音比對：最近距離上限（預設見 references/verify-method.md L1）")
    t.add_argument("--min-ratio", type=float, default=None, help="聲音比對：次近／最近至少多少（預設見 references/verify-method.md L1）")
    t = ms.add_parser("verify", help="原片讀音檢查：L1（比對到原聲音、證明是同一段音）或 L3（只出試聽清單＋影片片段）")
    t.add_argument("target", help="匯入過的影片／音檔，或它的匯入目錄")
    t.add_argument("--detect", default=None, help="detect 對 <匯入目錄>/<檔名>.txt 的輸出（預設 <匯入目錄>/report/detect.tsv）")
    t.add_argument("--out", default=None, help="報告目錄（預設 <匯入目錄>/report）")
    t.add_argument("--status", default=DEFAULT_STATUS, help="哪些詞表 status 算「替換稿」的候選（預設 %(default)s）")
    t.add_argument("--full", default="all", help="全量驗的字（預設 all＝全部）")
    t.add_argument("--sample", type=int, default=-1, help="其他字每組抽幾處（預設 -1＝全部）")
    t.add_argument("--seed", type=int, default=20261024, help="抽樣種子")
    t.add_argument("--chars", default="", help="只驗這些字")
    t.add_argument("--cache", default=None, help="合成快取目錄（預設 <媒體所在資料夾>/.tts-polyphone/cache；--workdir 指定時 <workdir>/cache）")
    t.add_argument("--jobs", type=int, default=None, help="edge-tts 同時請求數上限（預設：環境變數 TTS_POLYPHONE_EDGE_JOBS，否則 %d）" % EDGE_JOBS)
    t.add_argument("--edge-gap", type=float, default=None, help="edge-tts 相鄰兩次請求的最短間隔秒數（預設：TTS_POLYPHONE_EDGE_GAP，否則 %g）" % EDGE_GAP)
    t.add_argument("--edge-stop", type=int, default=None, help="edge-tts 連續幾句合成失敗就停下（預設：TTS_POLYPHONE_EDGE_STOP，否則 %d）" % EDGE_STOP)
    t.add_argument("--exact", type=float, default=EXACT, help="verify 的 exact 門檻（預設 %(default)s）")
    t.add_argument("--clear", type=float, default=CLEAR, help="verify 的 clear 門檻（預設 %(default)s）")
    t.add_argument("--margin", type=float, default=MARGIN, help="verify 的 clear 次近／最近比（預設 %(default)s）")
    t.add_argument("--same", type=float, default=None, help="L1「同一段音」門檻（預設見 references/verify-method.md L1）")
    t.add_argument("--mismatch", type=float, default=None, help="超過這個距離標「字幕與語音不符」（預設見 references/verify-method.md L1）")
    t.add_argument("--level", choices=("auto", "L3"), default="auto", help="auto＝比對到原聲音就 L1，否則 L3；L3＝只出試聽清單（不呼叫 TTS）")
    t.add_argument("--no-report", action="store_true", help="只寫 verify.tsv，不寫報告")
    t = ms.add_parser("rate", help="量測語速（1.2.2）：新聲音在 +0%% 下合成少量樣本、和原片比 → 整支引擎語速（存 <檔名>.rate.json；media fix --mode c 用）")
    t.add_argument("target", help="匯入過的影片／音檔，或它的匯入目錄")
    t.add_argument("--engine", choices=("edge-tts", "azure"), default="edge-tts", help="要輸出的引擎（預設 %(default)s）")
    t.add_argument("--voice", default="", help="聲音（預設同 media fix：比對到的原聲音，否則 %s；Azure：共用區的預設聲音）" % DEFAULT_VOICE)
    t.add_argument("--dry-run", action="store_true", help="只列要送的樣本與字數（寫 <檔名>.rate-plan.json），不合成、不連網、不讀金鑰")
    t.add_argument("--status", default=DEFAULT_STATUS, help=argparse.SUPPRESS)
    t.add_argument("--verify", default=None, help=argparse.SUPPRESS)
    t.add_argument("--detect", default=None, help=argparse.SUPPRESS)
    t.add_argument("--readings", default=None, help=argparse.SUPPRESS)
    t.add_argument("--readings-confidence", default="medium", choices=CONFIDENCE_ARG, help=argparse.SUPPRESS)
    t.add_argument("--confirmed", default=None, help="讀音校正確認的讀音（1.2.3；同 media fix --confirmed：樣本的替換稿也照確認的結果）")
    t.add_argument("--rate", default="", help=argparse.SUPPRESS)
    t.add_argument("--cache", default=None, help="合成快取目錄（預設 <媒體所在資料夾>/.tts-polyphone/cache；--workdir 指定時 <workdir>/cache）")
    t.add_argument("--jobs", type=int, default=None, help="edge-tts 同時請求數上限（預設：環境變數 TTS_POLYPHONE_EDGE_JOBS，否則 %d）" % EDGE_JOBS)
    t.add_argument("--edge-gap", type=float, default=None, help="edge-tts 相鄰兩次請求的最短間隔秒數（預設：TTS_POLYPHONE_EDGE_GAP，否則 %g）" % EDGE_GAP)
    t.add_argument("--edge-stop", type=int, default=None, help="edge-tts 連續幾句合成失敗就停下（預設：TTS_POLYPHONE_EDGE_STOP，否則 %d）" % EDGE_STOP)
    t.add_argument("--region", default="", help="Azure：區域（預設：環境變數 → 共用區 → eastasia）")
    t.add_argument("--azure-key-stdin", action="store_true", help="Azure：金鑰從 stdin 第一行讀（給讀音校正工具的「只這次用」；不放命令列）")
    t.add_argument("--endpoint", default="", help=argparse.SUPPRESS)   # 測試用（本機假 Azure 伺服器）
    t.add_argument("--azure-timeout", type=float, default=60.0, help="Azure：每次請求的逾時秒數（預設 %(default)s）")
    t.add_argument("--azure-max-chars", type=int, default=0, help="Azure：要送的字數超過就不送、exit 2（預設 0＝不限）")
    t.add_argument("--azure-plan", choices=("f0", "s0"), default=None, help="Azure 定價層：f0／s0（決定配速預設；預設：環境變數 TTS_POLYPHONE_AZURE_PLAN，否則 f0）")
    t = ms.add_parser("fix", help="修正：A＝修正稿（替換稿或 SSML）＋條目對照；C＝依段重配音、自驗、排時間、組回影片、新字幕（輸出到 fixed/）")
    t.add_argument("target", help="匯入過的影片／音檔，或它的匯入目錄")
    t.add_argument("--mode", choices=("a", "b", "c"), required=True, help="a＝修正稿；c＝整支重配音（先做 a）；b 1.1.0 不提供（印說明、exit 2）")
    t.add_argument("--engine", choices=("edge-tts", "azure"), default="edge-tts", help="送哪個引擎（預設 %(default)s；azure：A 寫 SSML，C 用 SSML＋phoneme 送 Azure REST，1.2.0）")
    t.add_argument("--voice", default="", help="聲音（預設：media voice 比對到的原聲音，比對不到用 %s）" % DEFAULT_VOICE)
    t.add_argument("--rate", default="", help="語速（例 +0%%）。C 每條字幕起點不動（預設）：給了就不量測、照這個語速；沒給用量測結果（media rate），"
                                         "沒有量測結果時執行前先自動量測。--align segment：預設＝比對到的原語速，否則 +0%%")
    t.add_argument("--align", choices=("cue", "segment"), default="cue",
                   help="C 的時間排法：cue＝每條字幕起點不動、字幕沿用原檔、影片不延長（1.2.2 預設）；segment＝1.1.0～1.2.1 的段對齊（重算字幕時間、可延長畫面）")
    t.add_argument("--status", default=DEFAULT_STATUS, help="套用哪些詞表 status（預設 %(default)s）")
    t.add_argument("--verify", default=None, help="media verify 的 verify.tsv（唸錯處併進修正計畫；預設 <匯入目錄>/report/verify.tsv，none＝不用）")
    t.add_argument("--readings", default=None, help="讀音標註檔（預設 <匯入目錄>/<檔名>.readings.tsv，有就用；none＝不用）")
    t.add_argument("--readings-confidence", default="medium", choices=CONFIDENCE_ARG, help="標註檔套用到哪個信心等級（預設 medium）")
    t.add_argument("--confirmed", default=None, help="讀音校正確認的讀音（1.2.3；TSV：位置、字、讀音、替換；格式見 references/existing-media.md〈確認的讀音〉）："
                                                     "逐處最優先，蓋過詞表、verify、讀音標註檔；Azure 包 phoneme，edge-tts 用選定的替換字（沒選＝原字）")
    t.add_argument("--detect", default=None, help="detect 的結果（C 自驗用；預設 <匯入目錄>/report/detect.tsv）")
    t.add_argument("--out", default=None, help="輸出資料夾（預設 <媒體所在資料夾>/fixed/）")
    t.add_argument("--force", action="store_true", help="輸出資料夾已有同名檔時覆蓋（預設改用 <檔名>-2、-3…）")
    t.add_argument("--dry-run", action="store_true", help="只寫修正計畫與預覽（字數、各段長度差、借空檔／加速／延長、SSML），不合成、不連網")
    t.add_argument("--no-extend", action="store_true", help="C（--align segment）：不准延長畫面——有段放不下就列出、不產出（exit 1）。cue 對齊一律不延長")
    t.add_argument("--narration-only", action="store_true", help="C：只輸出新旁白音軌（wav）與字幕，不組回影片（有背景聲時用）；放不下的段不能延長")
    t.add_argument("--cache", default=None, help="合成快取目錄（預設 <媒體所在資料夾>/.tts-polyphone/cache；--workdir 指定時 <workdir>/cache）")
    t.add_argument("--jobs", type=int, default=None, help="edge-tts 同時請求數上限（預設：環境變數 TTS_POLYPHONE_EDGE_JOBS，否則 %d）" % EDGE_JOBS)
    t.add_argument("--edge-gap", type=float, default=None, help="edge-tts 相鄰兩次請求的最短間隔秒數（預設：TTS_POLYPHONE_EDGE_GAP，否則 %g）" % EDGE_GAP)
    t.add_argument("--edge-stop", type=int, default=None, help="edge-tts 連續幾句合成失敗就停下（預設：TTS_POLYPHONE_EDGE_STOP，否則 %d）" % EDGE_STOP)
    t.add_argument("--region", default="", help="Azure：區域（預設：環境變數 → 共用區 → eastasia）")
    t.add_argument("--azure-key-stdin", action="store_true", help="Azure：金鑰從 stdin 第一行讀（給讀音校正工具的「只這次用」；不放命令列）")
    t.add_argument("--endpoint", default="", help=argparse.SUPPRESS)   # 測試用（本機假 Azure 伺服器）
    t.add_argument("--azure-timeout", type=float, default=60.0, help="Azure：每次請求的逾時秒數（預設 %(default)s）")
    t.add_argument("--azure-max-chars", type=int, default=0, help="Azure：這次要送的字數（段＋自驗參考音，不含快取）超過就不送、exit 2（預設 0＝不限）")
    t.add_argument("--azure-plan", choices=("f0", "s0"), default=None, help="Azure 定價層：f0＝免費（每 60 秒 20 次）、s0＝標準；決定配速預設（預設：環境變數 TTS_POLYPHONE_AZURE_PLAN，否則 f0）")


def main(argv):
    global REFS, RISK, STANDARD
    p = argparse.ArgumentParser(prog="polyphone.py", description=__doc__,
                                epilog="詳細說明見 skill 的 SKILL.md 與 references/",
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lexicon", default="", help="專案本地詞表 TSV（最優先的一層；四層合併見 references/lexicon-format.md）")
    p.add_argument("--policy", default="", help="專案本地政策表 TSV（detect／verify／report／crosscheck）")
    p.add_argument("--layers", default=None, help="用哪幾層，逗號分隔：builtin,learned,custom,project（預設全部；設定檔 layers 可改）")
    p.add_argument("--standard", default=None, choices=STANDARDS, help="讀音標準：common（預設，接受常用讀法）或 moe-strict（只認教育部讀音）；設定檔 standard 可改")
    p.add_argument("--refs", default=DEFAULT_REFS, help="同音字參考表（verify；預設 data/refs.tsv）")
    p.add_argument("--risk", default=DEFAULT_RISK, help="高風險字表（detect；預設 data/risk-chars.txt）")
    p.add_argument("--workdir", default=None, help="工作目錄（報告、快取、模型、教育部索引；預設目前目錄下 %s/；media 預設在媒體所在資料夾）" % DEFAULT_WORKDIR)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("apply", help="套詞表：同音字替換稿／SSML phoneme／試聽清單")
    s.add_argument("--mode", choices=("substitute", "ssml-sapi", "plain"), default="substitute", help="輸出種類（預設 substitute）")
    s.add_argument("--status", default=DEFAULT_STATUS, help="套用哪些 status，逗號分隔（預設 %s）" % DEFAULT_STATUS)
    s.add_argument("--engine", default=None, help="只用「適用」含這個引擎的詞條（引擎 或 引擎:聲音，例 edge-tts:zh-TW-HsiaoChenNeural）")
    s.add_argument("--voice", default=DEFAULT_VOICE, help="ssml-sapi 的聲音（預設 %(default)s）")
    s.add_argument("--rate", default="", help="ssml-sapi：<prosody rate>（例 -5%%）")
    s.add_argument("--pitch", default="", help="ssml-sapi：<prosody pitch>（例 +2st）")
    s.add_argument("--sentence-break", default="", help="ssml-sapi：在 。！？ 後插入 <break time>（例 300ms）")
    s.add_argument("--lexicon-uri", default="", help="ssml-sapi：加 <lexicon uri>（自訂詞典的公開網址）")
    s.add_argument("--readings", default="", help="AI 讀音標註檔（review prepare 產生、AI 填好、review check 過）：詞表命中以外的位置逐處處理")
    s.add_argument("--readings-confidence", default="medium", choices=CONFIDENCE_ARG,
                   help="substitute 時套用到哪個信心等級（預設 medium＝high 與 medium；low 只進試聽清單）")
    s.add_argument("txt", help="稿件（UTF-8 文字檔）")
    s.add_argument("out", nargs="?", default="", help="輸出（替換稿／SSML；plain 可省略）")
    for name in ("restore-subs", "restore-srt"):
        s = sub.add_parser(name, help="把替換稿產生的字幕（srt／vtt／ass／ssa／sbv／lrc）還原成原文" + ("（舊名）" if name == "restore-srt" else ""))
        s.add_argument("subs", help="字幕檔（.srt .vtt .ass .ssa .sbv .lrc）")
        s.add_argument("txt", help="原文稿件")
        s.add_argument("tts", help="送 TTS 的替換稿")
        s.add_argument("--out", default="", help="寫到別的檔（預設原地改寫）")
        s.add_argument("--encoding", default="", help="沒有 BOM 又不是 UTF-8 的字幕（例 big5、cp950）；寫回保持同一編碼")
    s = sub.add_parser("check", help="字幕不得含詞表的替換字詞")
    s.add_argument("target", help="字幕檔，或含 *.srt *.vtt *.ass *.ssa *.sbv *.lrc 的目錄")
    s.add_argument("--encoding", default="", help="沒有 BOM 又不是 UTF-8 的字幕（例 big5、cp950）")
    s = sub.add_parser("subs", help="原文 → 依字數比例估時間的 srt（給不回字幕的引擎）")
    s.add_argument("txt", help="原文稿")
    s.add_argument("--duration", type=float, required=True, help="音訊秒數")
    s.add_argument("--out", required=True, help="輸出 .srt")
    s.add_argument("--max-chars", type=int, default=20, help="每條字幕大約幾個字（預設 %(default)s）")
    s = sub.add_parser("pls", help="由詞表產生 Azure 自訂詞典（PLS，x-microsoft-sapi）")
    s.add_argument("--status", default=DEFAULT_STATUS, help="收哪些 status（預設 %(default)s）")
    s.add_argument("--engine", default=None, help="只收「適用」含這個引擎的詞條")
    s.add_argument("--out", default="", help="輸出檔（預設 stdout）")
    s = sub.add_parser("review", help="AI 讀音校對：prepare 產生給 AI 填的標註檔、check 檢查並對照（腳本不呼叫 LLM）")
    rs = s.add_subparsers(dest="review_cmd", required=True)
    t = rs.add_parser("prepare", help="列出要判斷的位置（附前後文、分段），輸出給 AI 填的標註檔")
    t.add_argument("txt", help="送 TTS 的原文稿")
    t.add_argument("--out", default="", help="標註檔（預設 <稿>.readings.tsv）")
    t.add_argument("--scope", default="risk,refs", help="要判斷的字：risk（高風險字）、refs（同音字參考表的字）、lexicon（詞表的單字詞條），逗號分隔")
    t.add_argument("--chars", default="", help="另外加的字（例 行長）")
    t.add_argument("--chunk", type=int, default=40, help="每段幾處（長稿分段給 AI；預設 %(default)s）")
    t = rs.add_parser("check", help="檢查 AI 填好的標註檔，對照詞表、教育部、g2pW、讀音標準，寫試聽清單")
    t.add_argument("txt", help="原文稿")
    t.add_argument("readings", help="標註檔")
    t.add_argument("--moe", default="", help="教育部索引（選用；moe-strict 必要）")
    t.add_argument("--detect", default="", help="同一份稿件的 detect TSV（選用：拿 g2pW 與教育部讀音對照）")
    t.add_argument("--out", default="", help="試聽清單（預設 <標註檔>.listen.md）")
    s = sub.add_parser("lexicon", help="詞表分層：各層檔案、筆數，某個詞最後採用哪一層")
    s.add_argument("--show-layers", action="store_true", help="列出各層（預設就是這個）")
    s.add_argument("--word", default="", help="查這個原詞採用哪一層")
    s.add_argument("--engine", default=None, help="只看「適用」含這個引擎的詞條")
    s = sub.add_parser("learn", help="校正紀錄：寫入累積詞表（共用區）、列出、匯出、搬到自訂詞彙表")
    ls = s.add_subparsers(dest="learn_cmd", required=True)
    t = ls.add_parser("add", help="記錄一筆詞表校正（或 --from-suggestions 指定 report 的建議編號）")
    t.add_argument("--src", default="", help="原詞")
    t.add_argument("--reading", default="", help="整詞讀音（注音，音節以空白分隔）")
    t.add_argument("--dst", default=None, help="替換字（等長；可空＝只給 SSML／試聽清單用）")
    t.add_argument("--ctx", default="", help="上下文條件（前=<regex> 後=<regex>；預設 -）")
    t.add_argument("--engine", default="", help="引擎:聲音（實測的聲音，寫進「適用」）")
    t.add_argument("--method", default="", help="判定方式：exact、clear、listen（人耳試聽）")
    t.add_argument("--example", default="", help="範例句（匯出時會拿掉）")
    t.add_argument("--note", default="", help="備註")
    t.add_argument("--local", action="store_true", help="專案專用（匯出時分到「只留本機」）")
    t.add_argument("--replace", action="store_true", help="與既有詞條衝突時仍記錄（使用者確認過）")
    t.add_argument("--from-suggestions", default="", help="report 產生的 suggestions.tsv")
    t.add_argument("--ids", default="", help="要記錄的建議編號（例 S001,S003）")
    t = ls.add_parser("policy", help="記錄一筆政策（accept／override）")
    for k, h in (("--kind", "accept 或 override"), ("--word", "詞"), ("--char", "詞裡的破音字"), ("--reading", "讀音（accept 可多個）"),
                 ("--ctx", "上下文條件"), ("--engine", "引擎:聲音"), ("--method", "exact、clear、listen"), ("--example", "範例句"), ("--note", "備註")):
        t.add_argument(k, default="", help=h)
    t.add_argument("--local", action="store_true", help="專案專用")
    t.add_argument("--replace", action="store_true", help="與既有規則衝突時仍記錄")
    ls.add_parser("list", help="列出累積詞表與累積政策表")
    t = ls.add_parser("export", help="匯出成可併入下一版 skill 起始詞表的格式（附建議分類；不改 skill）")
    t.add_argument("--out-dir", default="", help="輸出目錄（預設 <workdir>/learn-export）")
    t = ls.add_parser("promote", help="把一筆累積紀錄搬到自訂詞彙表")
    t.add_argument("word", help="原詞")
    t.add_argument("--ctx", default="", help="上下文條件（同一原詞有多筆時）")
    s = sub.add_parser("moe-build", help="教育部辭典（與選用的審訂表）→ 本機查詢索引（openpyxl；審訂表要 pymupdf）")
    s.add_argument("--raw", default=None, help="教育部原始資料目錄（預設 <workdir>/moe/raw；沒有時用共用區 moe/raw）")
    s.add_argument("--out", default=None, help="索引 JSON（預設 <workdir>/moe/index.json；raw 用共用區時是共用區 moe/index.json）")
    s = sub.add_parser("moe", help="教育部辭典（1.2.6）：download 從教育部官方網址下載並建索引（先預覽、加 --yes 才下載）、status 看有沒有索引")
    ms = s.add_subparsers(dest="moe_cmd", required=True)
    t = ms.add_parser("download", help="下載教育部辭典並建索引（不加 --yes 只顯示來源、授權、出處、檔名、大小、放哪裡；中斷後再執行會續傳）")
    t.add_argument("--yes", action="store_true", help="確定下載（不加＝只預覽、不下載）")
    t.add_argument("--dest", default=None, help="放到哪裡（預設 共用區/moe：raw/ 放原始檔、index.json 是索引；detect 不用另外設定就找得到）")
    t.add_argument("--from", dest="from_dir", default=None, help="不連網：用自己下載的檔（放 zip 或解開的 xlsx、使用說明 PDF 的資料夾）")
    t.add_argument("--no-build", action="store_true", help="只下載、放好，不建索引")
    t.add_argument("--json", action="store_true", help="輸出一行一個 JSON（預覽、進度、結果；給讀音校正工具讀）")
    t.add_argument("--timeout", type=float, default=MODEL_TIMEOUT, help="連線與讀取逾時秒數（預設 %(default)s）")
    for k, ty in (("--base-url", str), ("--free-bytes", int)):
        t.add_argument(k, type=ty, default=None, help=argparse.SUPPRESS)   # 測試用（本機測試伺服器、模擬磁碟空間）；正式版不顯示
    t = ms.add_parser("status", help="教育部索引：有沒有、detect 會用哪一份、版本、建立時間、來源（不連網）：有 exit 0、沒有 exit 1")
    t.add_argument("--moe", default=None, help="同 detect 的 --moe")
    t.add_argument("--json", action="store_true", help="輸出 JSON")
    s = sub.add_parser("detect", help="高風險字的預期讀音：教育部辭典 → g2pW → 政策表（g2pw 等臨時套件）")
    s.add_argument("inputs", nargs="+", help="稿件文字檔，或含 *.txt 的目錄（可多個）")
    s.add_argument("--out", default=None, help="輸出 TSV（預設 <workdir>/report/detect.tsv）")
    s.add_argument("--model", default=None, help="g2pW 模型目錄（不給：環境變數 TTS_POLYPHONE_G2PW_MODEL → <workdir>/models/G2PWModel → 預設位置 共用區/models/G2PWModel）")
    s.add_argument("--moe", default=None, help="教育部索引（預設：專案 <workdir>/moe/index.json → 共用區 moe/index.json；none＝只用 g2pW）")
    s.add_argument("--g2pw-from", default="", help="沿用這份 detect TSV 的 g2pW 結果、不跑 g2pW（稿件沒改時，只重算預期讀音）")
    s.add_argument("--engine", default=None, help="詞表只用「適用」含這個引擎的詞條（同 apply）")
    s = sub.add_parser("verify", help="同音字參考音比對 detect 的位置（edge-tts、librosa、ffmpeg）")
    s.add_argument("detect", help="detect 輸出的 TSV")
    s.add_argument("--engine", default="edge-tts", help="合成引擎（預設 %(default)s；沒有轉接的引擎只寫試聽清單）")
    s.add_argument("--out", default=None, help="報告目錄（預設 <workdir>/report）")
    s.add_argument("--voice", default=DEFAULT_VOICE, help="聲音（預設 %(default)s）")
    s.add_argument("--rate", default="+0%", help="語速（預設 %(default)s）")
    s.add_argument("--cache", default=None, help="合成快取目錄（預設 <workdir>/cache）")
    s.add_argument("--status", default=DEFAULT_STATUS, help="哪些詞表 status 視為已套（用替換稿合成），逗號分隔；none＝都不套（預設 %(default)s）")
    s.add_argument("--full", default="", help="全量驗的字（例 行長量；all＝全部；預設不指定＝全部抽樣）")
    s.add_argument("--sample", type=int, default=6, help="其他字每個（字, 預期讀音）抽幾處（預設 %(default)s；-1＝全部）")
    s.add_argument("--seed", type=int, default=20261024, help="抽樣種子（預設 %(default)s）")
    s.add_argument("--chars", default="", help="只驗這些字（例 行長）")
    s.add_argument("--limit", type=int, default=0, help="最多驗幾處（試跑用）")
    s.add_argument("--jobs", type=int, default=None, help="edge-tts 同時請求數上限（預設：環境變數 TTS_POLYPHONE_EDGE_JOBS，否則 %d）" % EDGE_JOBS)
    s.add_argument("--edge-gap", type=float, default=None, help="edge-tts 相鄰兩次請求的最短間隔秒數（預設：TTS_POLYPHONE_EDGE_GAP，否則 %g）" % EDGE_GAP)
    s.add_argument("--edge-stop", type=int, default=None, help="edge-tts 連續幾句合成失敗就停下（預設：TTS_POLYPHONE_EDGE_STOP，否則 %d）" % EDGE_STOP)
    s.add_argument("--batch", type=int, default=60, help="每批幾處（合成→判讀→寫出；預設 %(default)s）")
    s.add_argument("--exact", type=float, default=EXACT, help="exact 門檻（預設 %(default)s；edge-tts zh-TW-HsiaoChenNeural +0%% 校準）")
    s.add_argument("--clear", type=float, default=CLEAR, help="clear 門檻（預設 %(default)s）")
    s.add_argument("--margin", type=float, default=MARGIN, help="clear 的次近／最近比（預設 %(default)s）")
    s.add_argument("--resume", action="store_true", help="接續既有 verify.tsv（略過已驗的位置）")
    s.add_argument("--no-report", action="store_true", help="只寫 verify.tsv，不寫報告")
    s = sub.add_parser("edge-pace", help="edge-tts 配速層給殼層腳本用（tts-edge.sh）：wait＝等到可以送、ok／fail＝回報結果（連續失敗達門檻 exit 75）")
    s.add_argument("pace_cmd", choices=("wait", "ok", "fail"))
    s.add_argument("--state", required=True, help="配速狀態檔（同一批合成共用一個；跑完可以刪）")
    s.add_argument("--jobs", type=int, default=None, help=argparse.SUPPRESS)
    s.add_argument("--edge-gap", type=float, default=None, help="相鄰兩次請求的最短間隔秒數（預設：TTS_POLYPHONE_EDGE_GAP，否則 %g）" % EDGE_GAP)
    s.add_argument("--edge-stop", type=int, default=None, help="連續幾次失敗就停下（預設：TTS_POLYPHONE_EDGE_STOP，否則 %d）" % EDGE_STOP)
    s = sub.add_parser("report", help="由 verify.tsv 依目前政策表重寫報告（不合成）")
    s.add_argument("--verify", default=None, help="verify.tsv（預設 <workdir>/report/verify.tsv）")
    s.add_argument("--detect", default="", help="detect TSV（預設：verify-meta.json 記的那份）")
    s.add_argument("--out", default=None, help="報告目錄（預設 <workdir>/report）")
    s = sub.add_parser("crosscheck", help="教育部讀音與 g2pW 對照、判定變更、政策表複核、重出範圍（不合成）")
    s.add_argument("--detect", default=None, help="detect TSV（預設 <workdir>/report/detect.tsv）")
    s.add_argument("--verify", default=None, help="目前的 verify.tsv（預設 <workdir>/report/verify.tsv）")
    s.add_argument("--baseline", default="", help="比較判定變更用的舊 verify.tsv")
    s.add_argument("--moe", default=None, help="教育部索引（審訂表欄用；預設：專案 <workdir>/moe/index.json → 共用區 moe/index.json）")
    s.add_argument("--out", default=None, help="輸出（預設 <workdir>/report/moe-crosscheck.md；同目錄有 moe-crosscheck-manual.md 時附在最後）")
    media_parsers(sub)
    azure_module().add_parser(sub)
    s = sub.add_parser("model", help="g2pW 模型（detect 要用）：download 從官方來源下載（先預覽、加 --yes 才下載）、check 看在哪裡")
    ms = s.add_subparsers(dest="model_cmd", required=True)
    t = ms.add_parser("download", help="下載 g2pW 模型（不加 --yes 只顯示來源、授權、大小、放哪裡、磁碟空間；中斷後再執行會續傳）")
    t.add_argument("--yes", action="store_true", help="確定下載（不加＝只預覽、不下載）")
    t.add_argument("--dest", default=None, help="放到哪裡（預設 共用區/models/G2PWModel：detect 不用另外設定就找得到）")
    t.add_argument("--json", action="store_true", help="輸出一行一個 JSON（預覽、進度、結果；給讀音校正工具讀）")
    t.add_argument("--timeout", type=float, default=MODEL_TIMEOUT, help="連線與讀取逾時秒數（預設 %(default)s）")
    t.add_argument("--no-tokenizer", action="store_true", help="不預先下載 bert-base-chinese tokenizer")
    for k, ty in (("--url", str), ("--sha256", str), ("--size", int), ("--unpacked", int), ("--free-bytes", int)):
        t.add_argument(k, type=ty, default=None, help=argparse.SUPPRESS)   # 測試用（本機測試伺服器、模擬磁碟空間）；正式版不顯示
    t = ms.add_parser("check", help="g2pW 模型在哪裡、完不完整（找的順序同 detect）：完整 exit 0、沒有或不完整 exit 1")
    t.add_argument("--model", default=None, help="同 detect 的 --model")
    t.add_argument("--json", action="store_true", help="輸出 JSON")
    a = p.parse_args(argv)
    sys.stdout.reconfigure(newline="\n")  # Windows 也輸出 LF：呼叫的腳本逐行解析
    a.workdir_explicit = a.workdir is not None  # media：沒指定時中間檔放在媒體所在資料夾的 .tts-polyphone/
    a.workdir = a.workdir or DEFAULT_WORKDIR
    W = a.workdir
    if a.cmd in ("detect", "crosscheck") and a.moe is None:   # 1.2.6：教育部索引依序找：專案 <workdir>/moe/index.json → 共用區
        try:
            a.moe = moe_find(None, W)[0]
        except Bad:
            pass
    if a.cmd == "moe-build" and a.raw is None and not os.path.isdir(os.path.join(W, "moe", "raw")):
        try:                                                 # 1.2.6：專案沒有 raw/ → 共用區（moe download 放的位置）
            shared = moe_dir_default()
        except Bad:
            shared = None
        if shared and os.path.isdir(os.path.join(shared, "raw")):
            a.raw = os.path.join(shared, "raw")
            if a.out is None:
                a.out = os.path.join(shared, "index.json")
    defaults = {"raw": os.path.join(W, "moe", "raw"), "moe": os.path.join(W, "moe", "index.json"),   # model：1.1.1 起由 model_find 依順序找
                "cache": os.path.join(W, "cache"), "verify": os.path.join(W, "report", "verify.tsv")}
    for k, v in defaults.items():
        if getattr(a, k, "") is None and a.cmd not in ("media", "moe"):  # media：預設跟著匯入目錄走（media.py 決定）；moe status：--moe 不給＝依序找
            setattr(a, k, v)
    if a.cmd == "media":
        pass
    elif getattr(a, "out", "") is None:
        a.out = {"moe-build": os.path.join(W, "moe", "index.json"), "detect": os.path.join(W, "report", "detect.tsv"),
                 "crosscheck": os.path.join(W, "report", "moe-crosscheck.md")}.get(a.cmd, os.path.join(W, "report"))
    if getattr(a, "detect", "") is None and a.cmd != "media":
        a.detect = os.path.join(W, "report", "detect.tsv")
    try:
        cfg, _ = load_config(W)
        STANDARD = a.standard or cfg.get("standard") or "common"
        if STANDARD not in STANDARDS:
            raise Bad("設定檔的 standard 要是 %s：%s" % ("、".join(STANDARDS), STANDARD))
        lay = a.layers or cfg.get("layers") or ",".join(LAYERS)
        a.layers = [x.strip() for x in (lay if isinstance(lay, str) else ",".join(lay)).split(",") if x.strip()]
        if not a.layers or any(x not in LAYERS for x in a.layers):
            raise Bad("--layers 只能是 %s 的組合：%s" % ("、".join(LAYERS), lay))
        if a.cmd in ("detect", "verify", "report", "crosscheck", "moe-build", "moe") or (a.cmd == "media" and a.media_cmd in ("verify", "fix", "rate")):
            REFS, RISK = load_refs(a.refs), load_risk(a.risk)
        if a.cmd == "media":
            return media_module().run(sys.modules[__name__], a)
        if a.cmd == "azure":
            return azure_module().cli(a)
        if a.cmd == "model":
            return {"download": cmd_model_download, "check": cmd_model_check}[a.model_cmd](a)
        if a.cmd == "moe":
            return {"download": cmd_moe_download, "status": cmd_moe_status}[a.moe_cmd](a)
        if a.cmd == "review":
            return {"prepare": cmd_review_prepare, "check": cmd_review_check}[a.review_cmd](a)
        if a.cmd == "learn":
            return {"add": cmd_learn_add, "policy": cmd_learn_policy, "list": cmd_learn_list, "export": cmd_learn_export,
                    "promote": cmd_learn_promote}[a.learn_cmd](a)
        return {"lexicon": cmd_lexicon, "apply": cmd_apply, "restore-subs": cmd_restore, "restore-srt": cmd_restore, "check": cmd_check, "subs": cmd_subs, "pls": cmd_pls,
                "detect": cmd_detect, "verify": cmd_verify, "report": cmd_report, "moe-build": cmd_moe_build, "edge-pace": cmd_edge_pace,
                "crosscheck": cmd_crosscheck}[a.cmd](a)
    except NoMoe as e:
        print("ERR %s" % e)
        return 3
    except Bad as e:
        print("ERR %s" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
