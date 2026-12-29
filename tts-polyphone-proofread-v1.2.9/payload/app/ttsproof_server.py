"""讀音校正：本機服務（只用標準函式庫）。由 ttsproof_launcher.py 在背景啟動，使用者不直接執行。

  <python> -B ttsproof_server.py [--home <本工具的資料夾>]

- 只綁 127.0.0.1，連接埠由作業系統挑空的（port 0）。啟動後把 {pid, port, secret, version, started_at} 寫進
  <home>/state/instance.json；啟動器用 secret 把要開的工作資料夾交給這個服務（同一位使用者只有一個服務）。
- 瀏覽器只能帶一次性登入權杖進來（/login?t=…，60 秒、用一次），換成 HttpOnly＋SameSite=Strict 的 cookie。
- 每個請求檢查 Host（只收 127.0.0.1:<port>、localhost:<port>）；寫入類請求另外要 cookie、同源 Origin 與 X-TPP: 1。
- API 只收 12 碼的工作資料夾 id 與 16 碼的音檔代號，不收任何路徑。唯一的例外是「指定現有模型資料夾」（1.1.1，POST /api/model/use）：
  收一個資料夾路徑，只檢查裡面有沒有 g2pW 模型的必要檔，完整才寫進本工具 config.json 的 g2pw_model（不讀內容、不複製、不改那個資料夾）。
- g2pW 模型（1.1.1）：按「下載 g2pW 模型」先執行 skill 的 model download（不加 --yes＝預覽：來源、授權、大小、位置、磁碟空間），
  使用者在確認畫面按「開始下載」才在背景執行 model download --yes（從 skill 寫的官方來源下載到 skill 的預設位置；可取消，再按會續傳）。
  完成後各份的「匯入並檢查」重新判斷能不能用（不用重開）。這是除了 TTS 之外唯一會外連的動作，只在使用者按下時。
- 教育部辭典（1.2.8，要 skill 1.2.6）：按「教育部辭典…」→「下載教育部辭典…」先執行 skill 的 moe download（不加 --yes＝預覽：
  來源、授權、出處、檔名、大小、位置、不得散布；這一步只讀教育部的下載頁，不下載資料檔），使用者在確認畫面按「同意並下載」才在背景執行
  moe download --yes（從教育部「國語辭典公眾授權網」下載到共用區 moe/、核對、自動建索引；可取消，再按會續傳）。
  「已經自己下載了：選資料夾…」＝ moe download --from <資料夾>（不連網）；這是 API 第二個收路徑的地方（POST /api/moe/preview 的 from，
  只交給 skill 讀那個資料夾裡的辭典檔，不改那個資料夾）。有索引之後，新匯入的 detect 帶 --moe <索引>；之前匯入的影片可以按
  「用教育部索引重算…」（detect --g2pw-from，沿用 g2pW 結果、不跑 g2pW、不連網），之後讀音標準 moe-strict 可以選。
- 原文稿、字幕、音檔、影片只讀；進度、單句合成的音檔、匯入前的備份都寫在 <home>/state/docs/<id>/。詞表只在按「匯入詞表」時經 skill 的 learn 寫進共用區。
- 影片＋字幕（1.1.0）：按「匯入並檢查」時在背景依序執行 skill 的 media import → detect → （選 L1 時）media voice → media verify；
  按「輸出」時先執行 media fix --dry-run 給使用者看預覽，按「確定執行」才在背景執行 media fix（A 修正稿、C 整支重配音）。
  這些指令照 skill 的規則只寫 <資料夾>/.tts-polyphone/ 與 <資料夾>/fixed/（只新增、不覆蓋）；原影片、原字幕不動。
- 只有按「重合成」「產生參考音」，或匯入並檢查選 L1（比對原聲音）、輸出 C 時才連 TTS 服務；其他時候不外連。
- Azure（1.2.0，要 skill 1.2.0）：「設定 Azure」在網頁裡輸入金鑰與區域——金鑰只放在 POST 本文（/api/azure/save），先做一次連線檢查，
  通過才交給 skill 的 azure_tts 存進共用區（Windows DPAPI／macOS 鑰匙圈／Linux 權限 600 的檔）；不進網址、不進 server.log、
  不寫進本工具的 config.json 或進度檔、不回傳給瀏覽器。「只這次用」只放在這個服務的記憶體裡（關掉就沒有），C 執行時經 stdin 交給子行程。
  已有金鑰（含 set-azure-key 存的 DPAPI 檔）時顯示「已設定（區域、來源）」與更換／刪除／檢查連線；打開 Azure 選項時自動檢查一次（每次開工具最多一次）。
- 什麼時候結束（1.2.4）：每個分頁開著時都和服務保持一條 WebSocket 長連線（GET /api/live，標準函式庫實作；同樣檢查 Host、cookie、
  同源 Origin）。只要還有任何一條連著（不論哪個工作資料夾、分頁在不在前景、有沒有開對話框），或還有背景工作在跑，服務就不結束；
  連線全部斷掉、背景工作也做完之後才開始倒數 idle_seconds（<home>/config.json，預設 180），倒數中又有分頁連上就取消。
  存活看的是連線本身，不看瀏覽器的計時器（背景分頁的計時器會被降頻或凍結）；電腦睡眠（或程序被暫停）回來時重新倒數。
  所有工作資料夾共用同一個服務：服務在跑時再「傳送到」，啟動器把資料夾交給同一個服務、開新分頁，不重啟、不換連接埠。
  server.log 只記「時間 方法 路徑 狀態碼」。

測試用的環境變數（使用者不需要）：TTSPROOF_AZURE_DRYRUN=1 Azure 一律只產 SSML、不連網（也當成有金鑰）；
TTSPROOF_MODEL_TEST（JSON：url、sha256、size、unpacked、free_bytes、timeout）model download 改用本機的測試來源（skill 只接受 127.0.0.1／localhost）；
TTSPROOF_MOE_TEST（JSON：base_url、free_bytes、timeout）moe download 改用本機的測試網站（skill 只接受 127.0.0.1／localhost）；
TTSPROOF_PICK_FOLDER 不開「選資料夾」視窗，直接當成選了這個路徑（空字串＝取消）。
（Azure 的端點可用 skill 的 TTS_POLYPHONE_AZURE_ENDPOINT 指到本機假伺服器；那是 skill 的測試變數，子行程照樣繼承。）
"""
import argparse
import base64
import collections
import io
import hashlib
import hmac
import json
import os
import re
import secrets
import select
import struct
import subprocess
import sys
import threading
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import ttsproof_skill as K  # noqa: E402

TOOL_NAME = "讀音校正"
STATIC = {"app.html": "text/html; charset=utf-8", "app.js": "text/javascript; charset=utf-8",
          "app.css": "text/css; charset=utf-8"}
MEDIA = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".opus": "audio/ogg"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; media-src 'self'; "
       "connect-src 'self'; font-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
ID_RE = re.compile(r"^[0-9a-f]{12}$")
DOC_RE = re.compile(r"^/api/doc/([0-9a-f]{12})/([a-z]+)(?:/([0-9a-f]{16}))?$")
NEXT_RE = re.compile(r"^/(?:d/[0-9a-f]{12})?$")
DEFAULT_IDLE, IDLE_MIN, IDLE_MAX = 180, 30, 3600
LOGIN_TTL = 60
MAX_BODY = 2 * 1024 * 1024
MAX_OPEN_TABS = 10
RECENT_KEEP = 20
CLOSING_WAIT = 10
SESSION_FORMAT = "tts-proofread-session/1"
STATES = ("confirmed", "skipped", "later")
VOICES = ("zh-TW-HsiaoChenNeural", "zh-TW-YunJheNeural", "zh-TW-HsiaoYuNeural")
RATE_RE = re.compile(r"^[+-]\d{1,2}%$")
LOG_LOCK = threading.Lock()
PREVIEW_TTL = 30 * 60           # 輸出：預覽之後 30 分鐘內按「確定執行」才算數（選項要和預覽的一樣）
JOB_LOG_KEEP = 400
A_NOFF = "A 的預覽（media fix --dry-run）會用 ffprobe 讀影片的影格率，所以影片的 A 也要 ffmpeg。"
FIX_EXIT = {0: "完成", 1: "完成但有要注意的地方（見下方訊息：例如自驗有唸錯、新字幕 check 有命中、有條目放不下）", 2: "沒有完成（用法或資料錯，見下方訊息）",
            3: "沒有完成：Azure 回報錯誤（見下方訊息）；已完成的段在快取裡，按「接著做」不會重送", 5: "沒有完成：找不到 Azure 金鑰（按「設定 Azure」）"}
PROGRESS_RE = re.compile(r"^PROGRESS azure (\d+)/(\d+) ?(.*)$")
NUM_PAIR = re.compile(r"(\d+)\s*/\s*(\d+)")           # 1.2.7：輸出行裡的「第幾／共幾」（長步驟的進度記錄只取數字）
JOB_PROGRESS_EVERY = float(os.environ.get("TTSPROOF_TEST_PROGRESS_S") or 30)   # 長步驟每幾秒記一筆進度（測試可改短）
AZ_FIELDS = ("key", "region", "voice", "mode")
# 1.2.4：分頁的長連線（WebSocket）。ping 只用來發現斷掉的連線（送不出去就算斷）；分頁在不在看連線本身，不要求分頁回應。
LIVE_PING = 20
LIVE_MAX_FRAME = 64 * 1024
SLEEP_GAP = 10                  # 監看迴圈兩圈之間超過這麼久＝電腦剛從睡眠（或程序暫停）回來：重新倒數，讓分頁有時間重新連上
WS_GUID = "258EAFA5-E914-47DA-95CA-" "C5AB0DC85B11"   # RFC 6455 規定的固定字串（分兩段寫：整串的樣子像識別碼，去識別掃描會誤判）
WS_KEY_RE = re.compile(r"^[A-Za-z0-9+/]{22}==$")


class Job:
    """一份工作資料夾的背景工作（同時只有一個）：依序執行幾個步驟，每步是一到多個 skill 指令；輸出逐行收進 log。"""

    def __init__(self, kind: str, title: str, steps: list):
        self.kind, self.title = kind, title
        self.steps = [{"label": s["label"], "state": "pending", "cmds": s["cmds"], "note": s.get("note", "")} for s in steps]
        self.log = collections.deque(maxlen=JOB_LOG_KEEP)
        self.state, self.started, self.ended, self.exit, self.result, self.error = "running", time.time(), None, None, None, None
        self.proc = None
        self.lock = threading.Lock()
        self.cancel = False
        self.user_cancel = False      # 使用者按「取消」（不是服務關閉）
        self.clean = None             # 畫面上的路徑換成名稱（path_cleaner）
        self.progress = None          # Azure 的 C：{done, total, what}
        self.stdin = None             # 交給子行程 stdin 的內容（只這次用的金鑰；用完清掉）
        self.count = None             # 1.2.7：輸出行裡最近的「第幾／共幾」（edge-tts 的句數等；只有數字）

    def line(self, s: str):
        s = s.rstrip("\r\n")
        m = PROGRESS_RE.match(s.strip())
        if m:
            with self.lock:
                self.progress = {"done": int(m.group(1)), "total": int(m.group(2)), "what": m.group(3)[:80]}
            return
        if self.clean:
            s = self.clean(s)
        with self.lock:
            self.log.append(s[:600])

    def public(self) -> dict:
        with self.lock:
            return {"kind": self.kind, "title": self.title, "state": self.state, "exit": self.exit, "error": self.error,
                    "elapsed": round((self.ended or time.time()) - self.started, 1), "result": self.result,
                    "steps": [{"label": s["label"], "state": s["state"], "note": s["note"]} for s in self.steps],
                    "log": list(self.log)[-60:], "progress": self.progress, "cancelled": self.user_cancel,
                    "can_cancel": self.state == "running" and self.kind in ("fix", "rate"), "count": self.count}

    def brief(self) -> dict:
        """1.2.7：經長連線推給分頁的工作狀態：只有種類、狀態與數字（不含指令、記錄、檔名）"""
        with self.lock:
            pr = self.progress or self.count
            return {"kind": self.kind, "name": self.title.split("（")[0].split("、")[0][:40], "state": self.state, "exit": self.exit,
                    "elapsed": round((self.ended or time.time()) - self.started, 1),
                    "steps": len(self.steps), "step": sum(1 for s in self.steps if s["state"] in ("done", "skipped", "failed")),
                    "done": pr["done"] if pr else None, "total": pr["total"] if pr else None, "cancelled": self.user_cancel}

    def kill(self):
        self.cancel = True
        p = self.proc
        if p and p.poll() is None:
            try:
                if sys.platform == "win32":     # uv 底下還有 python 子行程：整棵樹一起結束
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=30,
                                   creationflags=0x08000000)
                else:
                    p.kill()
            except (OSError, subprocess.SubprocessError):
                pass


class ModelJob:
    """下載 g2pW 模型的背景工作（1.1.1；整個服務同時只有一個，不屬於哪一份工作資料夾）：執行 skill 的 model download --json --yes，
    逐行讀它的 JSON（進度＝已下載 bytes／總 bytes）。取消＝結束子行程；已下載的部分留著，下次再按會續傳。"""
    PHASE = {"start": "連線中", "progress": "下載中", "verify": "核對大小與 SHA-256", "unpack": "解壓、檢查必要檔", "done": "完成"}

    def __init__(self, cmd: list):
        self.cmd = cmd
        self.state, self.phase, self.error, self.resumed = "running", "start", None, False
        self.done = self.total = self.have0 = 0
        self.started, self.ended, self.exit = time.time(), None, None
        self.proc, self.cancel, self.result, self.clean = None, False, None, None
        self.log = collections.deque(maxlen=40)
        self.lock = threading.Lock()

    def _c(self, s: str) -> str:
        return (self.clean(s) if self.clean else s)[:400]

    def feed(self, line: str):
        line = line.rstrip("\r\n")
        if not line.strip():
            return
        try:
            ev = json.loads(line)
        except ValueError:
            ev = None
        with self.lock:
            if isinstance(ev, dict) and ev.get("event"):
                e = ev["event"]
                if isinstance(ev.get("done"), int) and isinstance(ev.get("total"), int):
                    self.done, self.total = ev["done"], ev["total"]
                if e == "start":
                    self.have0 = self.done
                elif e == "resume":
                    self.resumed, self.have0 = True, self.done
                elif e == "restart":
                    self.have0 = 0
                if e in ("progress", "resume", "restart"):
                    self.phase = "progress"
                elif e in self.PHASE:
                    self.phase = e
                msg = str(ev.get("message") or "")
                if e == "error":
                    self.error = self._c(msg[4:] if msg.startswith("ERR ") else msg)
                if msg:
                    self.log.append(self._c(msg))
            else:
                if line.startswith("ERR "):
                    self.error = self._c(line[4:])
                self.log.append(self._c(line))

    def finish(self, code, err=None):
        with self.lock:
            self.exit, self.ended = code, time.time()
            if err:
                self.error = err
            if self.cancel:
                self.state, self.error = "cancelled", None
            elif code == 0:
                self.state, self.phase = "done", "done"
            else:
                self.state = "failed"
                self.error = self.error or "沒有完成（exit %s）" % code

    def public(self) -> dict:
        with self.lock:
            el = (self.ended or time.time()) - self.started
            return {"state": self.state, "phase": self.phase, "phase_label": self.PHASE.get(self.phase, self.phase), "done": self.done,
                    "total": self.total, "percent": round(100.0 * self.done / self.total, 1) if self.total else 0.0, "resumed": self.resumed,
                    "rate": round((self.done - self.have0) / el) if el > 0.5 and self.done > self.have0 else 0, "elapsed": round(el, 1),
                    "error": self.error, "exit": self.exit, "log": list(self.log)[-12:], "result": self.result}

    def kill(self):
        self.cancel = True
        p = self.proc
        if p and p.poll() is None:
            try:
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=30, creationflags=0x08000000)
                else:
                    p.kill()
            except (OSError, subprocess.SubprocessError):
                pass


class MoeJob(ModelJob):
    """下載教育部辭典的背景工作（1.2.8；整個服務同時只有一個）：執行 skill 的 moe download --json --yes（或 --from），
    進度＝全部檔加總的已下載 bytes／總 bytes。取消＝結束子行程（連同 uv 建索引的子行程）；已下載的部分留著，下次再按會續傳。"""
    PHASE = {"check": "讀教育部的下載頁", "start": "連線中", "progress": "下載中", "verify": "核對 zip 結構與必要檔",
             "unpack": "解出 Excel、放進共用區", "build": "建索引", "done": "完成"}


class ApiError(Exception):
    def __init__(self, code: int, error: str, message: str, **extra):
        super().__init__(message)
        self.code, self.payload = code, {"error": error, "message": message, **extra}


def write_text(path: Path, text: str):
    """暫存檔＋os.replace()：寫到一半失敗不會留下半個檔。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".~%s.%d.%d.tmp" % (path.name, os.getpid(), threading.get_ident()))
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def write_json(path: Path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=1))


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


ABS_WIN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s\"'`<>|，、；：（）()「」【】]*")
ABS_NIX = re.compile(r"(?<![A-Za-z0-9.])/(?:Users|home|private|var|tmp|Volumes)/[^\s\"'`<>|，、；：（）()「」【】]*")


def path_cleaner(pairs):
    """畫面上顯示的文字（執行紀錄、預覽）：已知的位置換成名稱（工作資料夾 → ‹資料夾名›），其他絕對路徑只留檔名。"""
    subs = []
    for p, label in pairs:
        if p:
            s = str(p)
            for v in {s, s.replace("\\", "/"), s.replace("/", "\\")}:
                subs.append((v, label))
    subs.sort(key=lambda x: -len(x[0]))

    def short(m):
        parts = [x for x in re.split(r"[\\/]", m.group(0)) if x]
        return "…/" + parts[-1] if parts else m.group(0)

    def clean(t: str) -> str:
        for v, label in subs:
            t = t.replace(v, label)
        return ABS_NIX.sub(short, ABS_WIN.sub(short, t))
    return clean


def display_cmd(cmd: list) -> str:
    """畫面上顯示的指令（python、uv 只寫名稱；skill 的 polyphone.py 只寫檔名）"""
    out = []
    for i, c in enumerate(str(x) for x in cmd):
        if i == 0:
            c = "uv" if Path(c).stem.lower() == "uv" else "python"
        elif c.endswith("polyphone.py"):
            c = "polyphone.py"
        out.append('"%s"' % c if " " in c else c)
    return " ".join(out)


# ---------------------------------------------------------------- 診斷記錄（1.2.6）
# 寫在本工具的資料夾 logs/：diag.log（預設；每行一筆 JSON、1 MB × 5 份輪替）——不含內容：句子與字幕文字、詞彙、注音、替換字都不寫
# （自由文字裡的漢字與注音換成「〔中文 N 字〕」），工作資料夾、檔名與路徑換成代號（doc#1、<HOME>…）。
# diag-detail.log（詳細記錄）只在使用者打開時寫，含內容、只給使用者自己看。金鑰、登入權杖、cookie 在任何模式都不寫。
DIAG_MAX, DIAG_KEEP = 1024 * 1024, 5
DIAG_TEXT = 600                         # 一個欄位最多幾個字
CJK_RUN = re.compile(r"[\u2e80-\u2fdf\u3005-\u3007\u3021-\u3029\u3038-\u303b\u3100-\u312f\u31a0-\u31bf\u3400-\u4dbf\u4e00-\u9fff"
                     r"\uf900-\ufaff\U00020000-\U0003ffff\u02c7\u02ca\u02cb\u02d9]+")
TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_\-])[A-Za-z0-9_\-]{24,}(?![A-Za-z0-9_\-])")
MEDIA_NAME = re.compile(r"[^\s\\/\"'<>|]+\.(?:mp4|m4a|mov|mkv|webm|avi|mp3|wav|aac|flac|ogg|opus|srt|vtt|ass|ssa|sbv|lrc|txt|tsv|json|md|ssml|zip)\b", re.I)
PATH_STYLE = [(re.compile(r"^/api/doc/[0-9a-f]{12}/media/[0-9a-f]{16}$"), "/api/doc/<doc>/media/<key>"),
              (re.compile(r"^/api/doc/[0-9a-f]{12}/"), "/api/doc/<doc>/"), (re.compile(r"^/api/docs/[0-9a-f]{12}/"), "/api/docs/<doc>/"),
              (re.compile(r"^/d/[0-9a-f]{12}$"), "/d/<doc>")]
DIAG_ARGS = {"--mode", "--engine", "--align", "--level", "--standard", "--readings-confidence"}   # 這幾個參數的值是固定選項，不是內容：照寫


def path_style(p: str) -> str:
    for rx, rep in PATH_STYLE:
        if rx.search(p):
            return rx.sub(rep, p) if not rep.endswith("<key>") else rep
    return p


def cmd_style(cmd: list) -> list:
    """skill 指令 → [子指令…, 參數名…]（參數值不寫；固定選項的值照寫）"""
    args = [str(x) for x in cmd]
    i = next((k for k, x in enumerate(args) if x.endswith("polyphone.py")), None)
    if i is None:
        return [Path(args[0]).stem] if args else []
    out, rest, pos = [], args[i + 1:], True
    k = 0
    while k < len(rest):
        x = rest[k]
        if x.startswith("--"):
            name = x.split("=", 1)[0]
            val = x.split("=", 1)[1] if "=" in x else (rest[k + 1] if k + 1 < len(rest) and not rest[k + 1].startswith("--") else None)
            if "=" not in x and val is not None and name not in ("--dry-run", "--json", "--yes", "--force", "--no-extend", "--narration-only", "--azure-key-stdin"):
                k += 1
            out.append(name + ("=" + val if name in DIAG_ARGS and val else ""))
        elif pos and re.fullmatch(r"[a-z][a-z-]{1,15}", x):
            out.append(x)
        else:
            pos = False
        k += 1
    return out


class Diag:
    def __init__(self, home: Path, max_bytes: int = DIAG_MAX, keep: int = DIAG_KEEP):
        self.dir = home / "logs"
        self.home = home
        self.max, self.keep = max_bytes, keep
        self.lock = threading.Lock()
        self.codes = {}                 # 工作資料夾、檔名 → 代號
        self.paths = []                 # (原字串, 代號)：越長的先換
        self.add_path(Path.home(), "<HOME>")
        self.add_path(home, "<TOOL>")
        self.detail = bool(K.tool_config(home).get("diag_detail"))
        self.client_times = collections.deque(maxlen=200)
        self.dropped = 0

    def add_path(self, p, code: str):
        if not p:
            return
        s = str(p)
        for v in {s, s.replace("\\", "/"), s.replace("/", "\\")}:
            if len(v) > 3:
                self.paths.append((v, code))
        self.paths.sort(key=lambda x: -len(x[0]))

    def code_of(self, kind: str, name: str) -> str:
        with self.lock:
            k = (kind, name)
            if k not in self.codes:
                self.codes[k] = "%s#%d" % (kind, 1 + sum(1 for x in self.codes if x[0] == kind))
            return self.codes[k]

    def add_doc(self, d):
        """工作資料夾登記時：資料夾路徑、資料夾名稱換成 doc#N；裡面的媒體與字幕檔名換成 file#N（在 mask 裡用名稱比對）"""
        c = self.code_of("doc", str(d.folder))
        self.add_path(d.folder, "<" + c + ">")
        with self.lock:
            self.paths.append((d.folder.name, c))
            self.paths.sort(key=lambda x: -len(x[0]))
        return c

    def add_names(self, names):
        """稿件與媒體的檔名（不含路徑）、檔名主幹：換成 file#N"""
        for n in names:
            n = str(n or "")
            if len(n) >= 2 and not any(v == n for v, _ in self.paths):
                c = self.code_of("file", n)
                with self.lock:
                    self.paths.append((n, c))
                    self.paths.sort(key=lambda x: -len(x[0]))

    def mask(self, t) -> str:
        """預設記錄的文字：路徑換代號、檔名換 <FILE>、長權杖樣式換 <TOKEN>、漢字與注音換成字數"""
        t = str(t)
        for v, code in list(self.paths):
            if v and v in t:
                t = t.replace(v, code)
        last = lambda m: "<PATH>/" + ([x for x in re.split(r"[\\/]", m.group(0)) if x] or [""])[-1]   # noqa: E731  （檔名另外遮）
        t = ABS_NIX.sub(last, ABS_WIN.sub(last, t))
        t = MEDIA_NAME.sub("<FILE>", t)
        t = TOKEN_RE.sub("<TOKEN>", t)
        t = CJK_RUN.sub(lambda m: "〔中文%d字〕" % len(m.group(0)), t)
        return t[:DIAG_TEXT]

    @staticmethod
    def secret_free(t) -> str:
        """詳細記錄也一樣：長權杖樣式（金鑰、登入權杖、cookie）一律拿掉"""
        return TOKEN_RE.sub("<TOKEN>", str(t))[:DIAG_TEXT * 4]

    def _write(self, name: str, rec: dict):
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        p = self.dir / name
        with self.lock:
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                if p.exists() and p.stat().st_size + len(line.encode("utf-8")) > self.max:
                    for k in range(self.keep - 1, 0, -1):          # diag.log.1 … diag.log.<keep-1>：最多 keep 份
                        src = p.with_name("%s.%d" % (name, k - 1)) if k > 1 else p
                        if src.exists():
                            os.replace(src, p.with_name("%s.%d" % (name, k)))
                with open(p, "a", encoding="utf-8", newline="\n") as f:
                    f.write(line)
            except OSError:
                pass

    def log(self, kind: str, src: str = "server", text=None, detail=None, **fields):
        """fields：結構欄位（代碼、狀態碼、耗時、名稱；不放內容）；text：自由文字（預設記錄遮掉內容）；detail：只寫進詳細記錄的內容"""
        rec = {"t": K.now_iso(), "v": K.TOOL_VERSION, "src": src, "kind": kind}      # 1.2.7：每一筆都帶讀音校正的版號
        fields = {k: v for k, v in fields.items() if v is not None}
        for k, v in fields.items():
            rec[k] = self.mask(v) if isinstance(v, str) else ([self.mask(x) if isinstance(x, str) else x for x in v] if isinstance(v, list) else v)
        if text is not None:
            rec["text"] = self.mask(text)
        self._write("diag.log", rec)
        if self.detail:
            d = {"t": rec["t"], "v": K.TOOL_VERSION, "src": src, "kind": kind}
            d.update({k: (self.secret_free(v) if isinstance(v, str) else v) for k, v in fields.items()})
            if text is not None:
                d["text"] = self.secret_free(text)
            if detail is not None:
                d["detail"] = self.secret_free(detail)
            self._write("diag-detail.log", d)

    def exc(self, where: str, ex: BaseException, **fields):
        import traceback
        tb = "".join(traceback.format_exception(type(ex), ex, ex.__traceback__))[-3000:]
        self.log("exception", where=where, type=type(ex).__name__, text=str(ex), stack=self.mask(tb), detail=tb, **fields)

    def set_detail(self, on: bool):
        cfg = K.tool_config(self.home)
        cfg = dict(cfg) if isinstance(cfg, dict) else {}
        if on:
            cfg["diag_detail"] = True
        else:
            cfg.pop("diag_detail", None)
        write_json(self.home / "config.json", cfg)
        self.detail = bool(on)
        self.log("diag-detail", on=bool(on))

    def delete_detail(self) -> int:
        n = 0
        with self.lock:
            for p in self.dir.glob("diag-detail.log*"):
                try:
                    p.unlink()
                    n += 1
                except OSError:
                    pass
        return n

    def files(self, name: str = "diag.log") -> list:
        fs = [self.dir / name] + [self.dir / ("%s.%d" % (name, k)) for k in range(1, self.keep)]
        return [p for p in fs if p.is_file()]

    def recent(self, limit: int = 2 * 1024 * 1024) -> str:
        """最近的預設記錄（舊的在前），最多 limit 位元組"""
        parts, n = [], 0
        for p in self.files():
            try:
                b = p.read_bytes()
            except OSError:
                continue
            parts.append(b)
            n += len(b)
            if n >= limit:
                break
        b = b"".join(reversed(parts))
        return b[-limit:].decode("utf-8", "replace")

    def client_ok(self, n: int) -> bool:
        """前端回報的頻率限制：每 60 秒最多 60 筆（超過的丟掉、記數）"""
        now = time.time()
        with self.lock:
            while self.client_times and now - self.client_times[0] > 60:
                self.client_times.popleft()
            if len(self.client_times) + n > 60:
                self.dropped += n
                return False
            self.client_times.extend([now] * n)
            return True


def server_config(home: Path) -> dict:
    v = K.tool_config(home).get("idle_seconds")
    ok = isinstance(v, int) and not isinstance(v, bool) and IDLE_MIN <= v <= IDLE_MAX
    return {"idle_seconds": v if ok else DEFAULT_IDLE}


# ---------------------------------------------------------------- 分頁的長連線（1.2.4，WebSocket，RFC 6455 的最小實作）
def ws_accept(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + WS_GUID).encode("ascii")).digest()).decode("ascii")


def ws_frame(buf: bytes):
    """從 buf 開頭拆一個瀏覽器送來的訊框 → (opcode, payload, 用掉的位元組數)；還不完整回傳 None。格式不對（沒遮罩、太大）丟 ValueError。"""
    if len(buf) < 2:
        return None
    op, masked, n, i = buf[0] & 0x0F, buf[1] & 0x80, buf[1] & 0x7F, 2
    if n == 126:
        if len(buf) < 4:
            return None
        n, i = struct.unpack(">H", buf[2:4])[0], 4
    elif n == 127:
        if len(buf) < 10:
            return None
        n, i = struct.unpack(">Q", buf[2:10])[0], 10
    if not masked or n > LIVE_MAX_FRAME:
        raise ValueError("frame")
    if len(buf) < i + 4 + n:
        return None
    mask = buf[i:i + 4]
    data = bytes(b ^ mask[j % 4] for j, b in enumerate(buf[i + 4:i + 4 + n]))
    return op, data, i + 4 + n


class LiveConn:
    """一個分頁的長連線。只在這個連線的處理執行緒裡收；送（ping、通知）可以從別的執行緒，用鎖排隊。"""

    def __init__(self, sock, did):
        self.sock, self.doc = sock, did
        self.wlock = threading.Lock()
        self.alive = True

    def frame(self, op: int, data: bytes = b""):
        n = len(data)
        head = bytes([0x80 | op]) + (bytes([n]) if n < 126 else (bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n)))
        with self.wlock:
            if not self.alive:
                return
            try:
                self.sock.sendall(head + data)
            except OSError:
                self.alive = False

    def send_json(self, obj):
        self.frame(0x1, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def close(self, code: int = 1000):
        self.frame(0x8, struct.pack(">H", code))
        self.alive = False

    def serve(self, S):
        """收到瀏覽器關閉、連線斷掉、或服務要結束時回來。"""
        buf, last_ping = b"", time.time()
        while self.alive:
            if S.closing:
                self.send_json({"closing": True})
                self.close(1001)
                return
            try:
                r = select.select([self.sock], [], [], 1.0)[0]
            except (OSError, ValueError):
                return
            if not r:
                if time.time() - last_ping >= LIVE_PING:
                    self.frame(0x9)
                    last_ping = time.time()
                continue
            try:
                got = self.sock.recv(65536)
            except OSError:
                return
            if not got:
                return
            buf += got
            while True:
                try:
                    fr = ws_frame(buf)
                except ValueError:
                    self.close(1009)
                    return
                if fr is None:
                    if len(buf) > LIVE_MAX_FRAME + 14:
                        self.close(1009)
                        return
                    break
                op, data, used = fr
                buf = buf[used:]
                if op == 0x8:
                    self.frame(0x8, data[:2])
                    self.alive = False
                    return
                if op == 0x9:
                    self.frame(0xA, data[:125])
                # 0xA pong、0x1／0x2 文字與二進位（分頁不送內容）、0x0 續傳：不處理


# ---------------------------------------------------------------- 狀態
class Doc:
    def __init__(self, did: str, folder: Path, state: Path):
        self.id, self.folder, self.dir = did, folder, state / "docs" / did
        self.lock = threading.RLock()
        self.audio = {}               # 16 碼代號 → 檔案（只有服務自己登記的檔能播）
        self.cache = {}               # 讀音標準 → (簽章, 結果)
        self.job = None               # 背景工作（Job）
        self.previews = {}            # 輸出：預覽過的選項 → 時間

    def session_path(self) -> Path:
        return self.dir / "session.json"

    def register(self, p) -> str:
        if not p:
            return None
        k = K.key_of(p)
        self.audio[k] = Path(p)
        return k


class State:
    def __init__(self, home: Path, skill: dict, idle: int, login_ttl: int):
        self.home, self.skill = home, skill
        self.core, self.skill_dir = skill["core"], Path(skill["skill"])
        self.state_dir = home / "state"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.idle, self.login_ttl = idle, login_ttl
        self.lock = threading.RLock()
        self.secret = secrets.token_urlsafe(32)
        self.logins, self.sessions, self.docs = {}, set(), {}
        self.last = time.time()
        self.port = None
        self.closing = None
        self.azure = None
        self.azure_session = None         # 「只這次用」的金鑰（skill 的 Cred；只在記憶體，關掉服務就沒有）
        self.azure_checked = False        # 這次開工具自動檢查過連線了沒（最多一次）
        self.azure_last = None            # 最後一次連線檢查的結果（不含金鑰）
        self.azure_voices = None          # 最後一次檢查取得的 zh-TW 聲音清單
        self.jobs_running = 0
        self.model_job = None             # g2pW 模型下載（1.1.1；整個服務一個）
        self.model_preview_at = None      # 看過下載前確認畫面的時間（之後 30 分鐘內才准開始下載）
        self.moe_job = None               # 教育部辭典下載（1.2.8；整個服務一個）
        self.moe_preview_at = None        # 看過教育部辭典確認畫面的時間（同上，30 分鐘）
        self.moe_from = None              # 確認畫面是「自己下載的資料夾」時的路徑（只在記憶體）
        self.live = {}                    # 1.2.4：分頁的長連線（編號 → LiveConn）；全部工作資料夾的分頁都算
        self.live_seq = 0
        self.diag = Diag(home)            # 1.2.6：診斷記錄（logs/）
        self.close_reason = None          # 服務為什麼結束（idle／shutdown／error）
        self.started = time.time()
        self.diag_export = {}             # 匯出診斷資料：預覽過的 zip（代號 → (時間, bytes)），存檔時給的就是預覽的那一份

    def touch(self):
        """重新開始倒數（有請求、分頁連上或斷開、背景工作做完、剛從睡眠回來）"""
        self.last = time.time()

    def job_done(self):
        with self.lock:
            self.jobs_running -= 1
            self.last = time.time()        # 背景工作做完才開始倒數（分頁都關了也一樣）

    def live_open(self, conn: LiveConn) -> int:
        with self.lock:
            self.live_seq += 1
            self.live[self.live_seq] = conn
            self.last = time.time()
            k = self.live_seq
            n = len(self.live)
        self.diag.log("live-open", conn=k, doc=self.doc_code(conn.doc), tabs=n)
        self.tabs_changed(conn.doc)
        return k

    def live_close(self, k: int):
        with self.lock:
            conn = self.live.pop(k, None)
            self.last = time.time()        # 最後一個分頁關掉的時間＝倒數的起點
            n = len(self.live)
        if conn is not None:
            self.diag.log("live-close", conn=k, doc=self.doc_code(conn.doc), tabs=n)
            self.tabs_changed(conn.doc)

    def doc_code(self, did) -> str:
        d = self.docs.get(did) if did else None
        return self.diag.code_of("doc", str(d.folder)) if d else "-"

    def doc_tabs(self, did) -> int:
        with self.lock:
            return sum(1 for c in self.live.values() if did and c.doc == did)

    def job_push(self, did, job):
        """1.2.7：這份的背景工作狀態推給這份的每個分頁（開始、進度、完成、失敗、取消）"""
        if not did or job is None:
            return
        b = job.brief()
        with self.lock:
            conns = [c for c in self.live.values() if c.doc == did]
            homes = [c for c in self.live.values() if not c.doc]
        for c in conns:
            c.send_json({"job": b})
        for c in homes:              # 首頁：哪一份的工作（首頁的卡片跟著更新）
            c.send_json({"doc_job": {"id": did, "job": b}})

    def tabs_changed(self, did):
        """同一份工作資料夾開在幾個分頁：告訴這份的每個分頁（兩個以上時畫面提醒只在一個分頁改）"""
        if not did:
            return
        with self.lock:
            conns = [c for c in self.live.values() if c.doc == did]
        for c in conns:
            c.send_json({"doc_tabs": len(conns)})

    def idle_due(self, now: float) -> bool:
        with self.lock:
            return not self.live and not self.jobs_running and now - self.last > self.idle

    def doc_id(self, folder: Path) -> str:
        return hashlib.sha256(str(folder.resolve()).lower().encode("utf-8")).hexdigest()[:12]

    def recent(self) -> list:
        try:
            rs = read_json(self.state_dir / "recent.json")
            return [r for r in rs if isinstance(r, dict) and ID_RE.match(str(r.get("id", "")))]
        except (OSError, ValueError, TypeError):
            return []

    def touch_recent(self, d: Doc, progress=None, saved_at=None, last_job=None):
        with self.lock:
            rs = self.recent()
            old = next((r for r in rs if r["id"] == d.id), {})
            rest = [r for r in rs if r["id"] != d.id]
            rest.insert(0, {"id": d.id, "dir": str(d.folder), "name": d.folder.name, "opened_at": K.now_iso(),
                            "saved_at": saved_at or old.get("saved_at"), "progress": progress or old.get("progress"),
                            "last_job": (None if last_job is False else last_job) if last_job is not None else old.get("last_job")})
            try:
                write_json(self.state_dir / "recent.json", rest[:RECENT_KEEP])
            except OSError:
                pass

    def register(self, folder: Path) -> Doc:
        folder = folder.resolve()
        did = self.doc_id(folder)
        with self.lock:
            if did not in self.docs:
                self.docs[did] = Doc(did, folder, self.state_dir)
                self.diag.add_doc(self.docs[did])
        self.touch_recent(self.docs[did])
        return self.docs[did]

    def login_url(self, nxt: str) -> str:
        t = secrets.token_urlsafe(24)
        with self.lock:
            now = time.time()
            self.logins = {k: v for k, v in self.logins.items() if v > now}
            self.logins[t] = now + self.login_ttl
        return "http://127.0.0.1:%d/login?t=%s&next=%s" % (self.port, t, nxt)

    def log_line(self, method: str, path: str, code):
        line = "%s %s %s %s\n" % (K.now_iso(), method, path, code)
        p = self.state_dir / "server.log"
        with LOG_LOCK:
            try:
                if p.exists() and p.stat().st_size > 1024 * 1024:
                    os.replace(p, p.with_name("server.log.1"))
                with open(p, "a", encoding="utf-8") as f:
                    f.write(line)
            except OSError:
                pass

    def azure_state(self) -> dict:
        """→ {available, how}（不含路徑與金鑰）：skill 1.2.0 每次看共用區（只看檔在不在）＋「只這次用」；1.1.x 用 set-azure-key -Status（記住結果）"""
        if os.environ.get("TTSPROOF_AZURE_DRYRUN"):
            return {"available": True, "how": "測試（只產 SSML）", "dry_run": True}
        if K.azure_mod(self.core) is not None:
            st = K.azure_status(self.skill_dir, self.core)
            env = st["status"]["env_key"]
            if self.azure_session and not env:
                return {"available": True, "how": "只這次用"}
            return {"available": st["available"], "how": st["how"]}
        if self.azure is None:
            self.azure = K.azure_status(self.skill_dir)
        return {"available": bool(self.azure.get("available")), "how": self.azure.get("how")}


# ---------------------------------------------------------------- 一份工作資料夾的進度
def empty_session(d: Doc, ws) -> dict:
    now = K.now_iso()
    return {"format": SESSION_FORMAT, "tool_version": K.TOOL_VERSION, "rev": 0, "created_at": now, "saved_at": now,
            "name": d.folder.name, "standard": None, "engine": {"name": "edge-tts", "voice": ws.voice, "rate": ws.rate},
            "decisions": {}, "synth": {}, "imports": [], "log": [], "sources": {}}


def log_op(sess: dict, action: str, note: str = ""):
    sess.setdefault("log", []).append({"at": K.now_iso(), "action": action, "note": note})
    sess["log"] = sess["log"][-300:]


def load_session(d: Doc, ws) -> tuple:
    """→ (session, 提示)；讀不到的暫存改名保留、從頭開始"""
    p = d.session_path()
    if p.exists():
        try:
            s = read_json(p)
            if not isinstance(s, dict) or not str(s.get("format", "")).startswith("tts-proofread-session/"):
                raise ValueError("format")
            for k, v in empty_session(d, ws).items():
                s.setdefault(k, v)
            return s, None
        except (OSError, ValueError) as ex:
            broken = "session.%s.broken.json" % K.stamp()
            try:
                os.replace(p, p.with_name(broken))
            except OSError:
                pass
            s = empty_session(d, ws)
            return s, "上次的進度讀不到（%s），已改名保留，從頭開始。" % type(ex).__name__
    s = empty_session(d, ws)
    log_op(s, "開始校正")
    write_json(p, s)
    return s, None


def progress(items: list, sess: dict) -> dict:
    dec = sess.get("decisions", {})
    c = {"confirmed": 0, "skipped": 0, "later": 0}
    for it in items:
        st = (dec.get(it["id"]) or {}).get("state")
        if st in c:
            c[st] += 1
    total = len(items)
    return {"total": total, "done": c["confirmed"] + c["skipped"], "pending": total - c["confirmed"] - c["skipped"] - c["later"], **c}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "ttsproof/" + K.TOOL_VERSION
    sys_version = ""
    protocol_version = "HTTP/1.1"
    S: State = None

    def log_request(self, code="-", size="-"):
        path = urlsplit(self.path).path
        code = getattr(code, "value", code)
        self.S.log_line(self.command, path, code)
        t0 = getattr(self, "_t0", None)
        self.S.diag.log("request", method=self.command, path=path_style(path), status=code,
                        ms=round((time.time() - t0) * 1000) if t0 else None, error=getattr(self, "_err", None))
        self._err = None

    def log_message(self, fmt, *args):
        pass

    def headers_common(self):
        p = self.S.port              # 1.2.4：長連線（ws://）也寫明在 connect-src（有些瀏覽器的 'self' 不含 ws:）
        self.send_header("Content-Security-Policy", CSP.replace("connect-src 'self'", "connect-src 'self' ws://127.0.0.1:%d ws://localhost:%d" % (p, p)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")

    def send(self, code: int, body: bytes = b"", ctype: str = "application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.headers_common()
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def js(self, code: int, obj):
        self.send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def page(self, code: int, title: str, msg: str):
        body = ("<!doctype html><html lang=\"zh-Hant-TW\" data-theme=\"dark\"><meta charset=\"utf-8\">"
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>%s｜%s</title>"
                "<link rel=\"stylesheet\" href=\"/static/app.css?v=%s\"><body class=\"plain\"><main class=\"plain-box\">"
                "<h1>%s</h1><p>%s</p></main></body></html>" % (title, TOOL_NAME, K.TOOL_VERSION, title, msg)).encode("utf-8")
        self.send(code, body, "text/html; charset=utf-8")

    def host_ok(self) -> bool:
        if (self.client_address or ("",))[0] not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):    # 只收本機來的連線（服務本來就只綁 127.0.0.1）
            return False
        return self.headers.get("Host", "") in ("127.0.0.1:%d" % self.S.port, "localhost:%d" % self.S.port)

    def site_ok(self) -> bool:
        """瀏覽器標的 Sec-Fetch-Site：有送就要是同源（擋別的網站送出的請求）"""
        v = self.headers.get("Sec-Fetch-Site")
        return v is None or v in ("same-origin", "none")

    def origin_ok(self) -> bool:
        return self.headers.get("Origin") in ("http://127.0.0.1:%d" % self.S.port, "http://localhost:%d" % self.S.port)

    def cookie_ok(self) -> bool:
        try:
            c = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        except cookies.CookieError:
            return False
        v = c["tpp_s"].value if "tpp_s" in c else ""
        return bool(v) and any(hmac.compare_digest(v, s) for s in list(self.S.sessions))

    def read_body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "body", "請求格式不正確") from None
        if n > MAX_BODY:
            self.close_connection = True
            raise ApiError(413, "too_large", "請求太大")
        raw = self.rfile.read(n) if n > 0 else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "body", "請求不是正確的 JSON") from None
        if not isinstance(data, dict):
            raise ApiError(400, "body", "請求不是正確的 JSON")
        return data

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.S.last = self._t0 = time.time()
        self._err = None
        if not self.host_ok():
            return self.send(403, b'{"error":"host"}')
        u = urlsplit(self.path)
        if u.path == "/login":
            return self.login(parse_qs(u.query))
        if u.path == "/favicon.ico":
            return self.send(204, b"", "image/x-icon")
        if u.path == "/static/app.css":
            return self.static("app.css")
        if not self.cookie_ok():
            if u.path.startswith("/api/"):
                return self.js(401, {"error": "login", "message": "請從右鍵「傳送到 → 讀音校正」重新開啟"})
            return self.page(401, "請從右鍵開啟", "這個頁面要從工作資料夾的右鍵「傳送到 → 讀音校正」（macOS：拖到「讀音校正.app」）開啟。")
        if u.path == "/" or re.fullmatch(r"/d/[0-9a-f]{12}", u.path):
            return self.static("app.html")
        if u.path == "/static/app.js":
            return self.static("app.js")
        if u.path.startswith("/api/"):
            self.check_client_v()
        if u.path == "/api/live":
            return self.live_ws(parse_qs(u.query))
        if u.path == "/api/docs":
            return self.guard(self.api_docs)
        if u.path == "/api/model":
            return self.guard(self.model_get)
        if u.path == "/api/moe":
            return self.guard(lambda: self.moe_get(parse_qs(u.query)))
        if u.path == "/api/azure":
            return self.guard(lambda: self.js(200, self.azure_info(auto=parse_qs(u.query).get("auto") == ["1"])))
        if u.path == "/api/diag":
            return self.guard(lambda: self.js(200, self.diag_status()))
        m = re.fullmatch(r"/api/diag/export/([0-9a-f]{16})", u.path)
        if m:
            return self.guard(lambda: self.diag_download(m.group(1)))
        if u.path == "/api/diag/fault" and os.environ.get("TTSPROOF_TEST_FAULT"):     # 測試用：製造一個伺服器例外
            return self.guard(lambda: (_ for _ in ()).throw(RuntimeError("diag test fault")))
        m = DOC_RE.match(u.path)
        if m:
            return self.guard(lambda: self.doc_get(m.group(1), m.group(2), m.group(3)))
        return self.send(404, b'{"error":"not_found"}')

    def do_POST(self):
        self.S.last = self._t0 = time.time()
        self._err = None
        if not self.host_ok():
            return self.send(403, b'{"error":"host"}')
        u = urlsplit(self.path)
        if u.path == "/api/handoff":
            return self.guard(self.handoff)
        if not (self.cookie_ok() and self.origin_ok() and self.site_ok() and self.headers.get("X-TPP") == "1"):
            self.close_connection = True
            return self.send(403, b'{"error":"auth"}')

        self.check_client_v()

        def run():
            data = self.read_body()
            if u.path == "/api/ping":
                return self.js(200, {"ok": True, "closing": bool(self.S.closing), "version": K.TOOL_VERSION})
            if u.path == "/api/client-log":
                return self.client_log(data)
            m = re.fullmatch(r"/api/diag/(detail|delete-detail|preview)", u.path)
            if m:
                return self.diag_post(m.group(1), data)
            m = re.fullmatch(r"/api/docs/([0-9a-f]{12})/reopen", u.path)
            if m:
                return self.reopen(m.group(1))
            m = re.fullmatch(r"/api/model/(preview|download|cancel|pick|use)", u.path)
            if m:
                return self.model_post(m.group(1), data)
            m = re.fullmatch(r"/api/moe/(preview|download|cancel|pick)", u.path)
            if m:
                return self.moe_post(m.group(1), data)
            m = re.fullmatch(r"/api/azure/(check|save|remove|migrate|forget)", u.path)
            if m:
                try:
                    return self.azure_post(m.group(1), data)
                finally:
                    data.clear()                # 金鑰不留在請求的資料裡
            m = DOC_RE.match(u.path)
            if m and not m.group(3):
                return self.doc_post(m.group(1), m.group(2), data)
            return self.send(404, b'{"error":"not_found"}')
        return self.guard(run)

    def check_client_v(self):
        """1.2.7：網頁程式送的 X-TPP-V（app.js 的版號）和服務不同 → 記一筆（每種版號只記一次）。1.2.6 以前的網頁沒有這個標頭。"""
        if self.headers.get("X-TPP") != "1":
            return
        v = self.headers.get("X-TPP-V") or ""
        if v == K.TOOL_VERSION:
            return
        v = v if re.fullmatch(r"[0-9A-Za-z._\-]{1,40}", v) else ("?" if v else "")
        with self.S.lock:
            seen = self.S.__dict__.setdefault("client_v_seen", set())
            if v in seen:
                return
            seen.add(v)
        self.S.diag.log("client-version", appv=v or "none", old=not v, path=path_style(urlsplit(self.path).path))

    def guard(self, fn):
        try:
            return fn()
        except ApiError as ex:
            self._err = ex.payload.get("error")
            if ex.code >= 500 or self.S.diag.detail:     # 詳細記錄打開時，4xx 的原因也記（預設記錄照樣遮掉內容）
                self.S.diag.log("api-error", path=path_style(urlsplit(self.path).path), status=ex.code, error=self._err, text=ex.payload.get("message", ""))
            return self.js(ex.code, ex.payload)
        except (ConnectionError, TimeoutError) as ex:
            self.S.diag.log("connection", path=path_style(urlsplit(self.path).path), type=type(ex).__name__)
            self.close_connection = True
        except Exception as ex:  # noqa: BLE001
            self._err = "internal"
            self.S.diag.exc("request", ex, path=path_style(urlsplit(self.path).path), method=self.command)
            return self.js(500, {"error": "internal", "message": "讀音校正內部錯誤（%s）" % type(ex).__name__})

    # ---- 診斷記錄（1.2.6）
    CLIENT_KINDS = ("error", "rejection", "fetch", "stuck", "live", "info", "handler", "init", "blocked", "version")   # 1.2.7：後四種

    def client_log(self, data: dict):
        """前端回報（window.onerror、unhandledrejection、請求失敗、按鈕沒回應、連線）：寫進同一份記錄、標 client。限制頻率與單筆大小"""
        evs = data.get("events")
        if not isinstance(evs, list) or len(evs) > 20:
            raise ApiError(400, "invalid", "events 要是 20 筆以內的清單")
        evs = [e for e in evs if isinstance(e, dict) and e.get("kind") in self.CLIENT_KINDS]
        if not self.S.diag.client_ok(len(evs)):
            return self.js(429, {"error": "rate", "message": "回報太多：這批先不記", "dropped": self.S.diag.dropped})
        for e in evs:
            f = {}
            for k in ("where", "method", "at"):
                if isinstance(e.get(k), str):
                    f[k] = e[k][:200]
            for k in ("appv", "step"):          # 1.2.7：網頁程式（app.js）自己的版號、初始化失敗的是哪一步（固定的名稱）
                if isinstance(e.get(k), str) and re.fullmatch(r"[0-9A-Za-z._\-]{1,40}", e[k]):
                    f[k] = e[k]
            if isinstance(e.get("src"), str):
                f["file"] = path_style(urlsplit(e["src"][:300]).path)
            for k in ("url", "page"):
                if isinstance(e.get(k), str):
                    f[k] = path_style(urlsplit(e[k][:300]).path)
            for k in ("status", "line", "col", "ms", "n"):
                if isinstance(e.get(k), (int, float)) and not isinstance(e.get(k), bool):
                    f[k] = int(e[k])
            msg = str(e.get("msg") or "")[:600]
            extra = "\n".join(str(e.get(k))[:1500] for k in ("text", "stack") if e.get(k))
            self.S.diag.log("client-" + e["kind"], src="client", text=msg, detail=extra or None,
                            stack=self.S.diag.mask(str(e.get("stack") or ""))[:600] if e.get("stack") else None, **f)
        self.js(200, {"ok": True, "n": len(evs)})

    def diag_status(self) -> dict:
        dg = self.S.diag
        size = lambda name: sum(p.stat().st_size for p in dg.files(name))   # noqa: E731
        return {"detail": dg.detail, "files": len(dg.files()), "bytes": size("diag.log"), "detail_bytes": size("diag-detail.log"),
                "max_bytes": dg.max, "keep": dg.keep, "folder": "logs/（讀音校正的資料夾）"}

    def diag_post(self, op: str, data: dict):
        dg = self.S.diag
        if op == "detail":
            dg.set_detail(bool(data.get("on")))
            return self.js(200, self.diag_status())
        if op == "delete-detail":
            if dg.detail:
                raise ApiError(409, "detail_on", "先關掉詳細記錄再刪除")
            n = dg.delete_detail()
            dg.log("diag-detail-deleted", files=n)
            return self.js(200, dict(self.diag_status(), deleted=n))
        # preview：組好要匯出的內容（只有預設記錄＋版本與設定名稱），先給使用者看；存檔時給的就是這一份
        appv = data.get("appv") if isinstance(data.get("appv"), str) and re.fullmatch(r"[0-9A-Za-z._\-]{1,40}", data.get("appv")) else None
        info = self.diag_info(str(data.get("ua") or "")[:300], appv)
        text = dg.recent()
        files = [("diag-info.json", json.dumps(info, ensure_ascii=False, indent=1)), ("diag.log", text)]
        buf = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, t in files:
                zi = zipfile.ZipInfo(name, date_time=time.localtime()[:6])
                zi.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(zi, t.encode("utf-8"))
        eid = secrets.token_hex(8)
        with self.S.lock:
            self.S.diag_export = {k: v for k, v in self.S.diag_export.items() if time.time() - v[0] < 1800}
            self.S.diag_export[eid] = (time.time(), buf.getvalue())
        dg.log("diag-export-preview", bytes=len(buf.getvalue()), lines=text.count("\n"))
        self.js(200, {"id": eid, "name": "讀音校正-診斷資料-%s.zip" % time.strftime("%Y%m%d-%H%M%S"), "bytes": len(buf.getvalue()),
                      "files": [{"name": n, "bytes": len(t.encode("utf-8")), "text": t[-200000:]} for n, t in files]})

    def diag_download(self, eid: str):
        with self.S.lock:
            x = self.S.diag_export.get(eid)
        if not x:
            raise ApiError(404, "no_export", "預覽已經過期：重新按「匯出診斷資料…」")
        self.S.diag.log("diag-export-saved", bytes=len(x[1]))
        self.send(200, x[1], "application/zip", {"Content-Disposition": "attachment; filename=\"ttsproof-diag.zip\""})

    def diag_info(self, ua: str, appv=None) -> dict:
        """版本、作業系統、瀏覽器、Python、ffmpeg；設定只列名稱與是否已設定（不寫值）"""
        import platform
        ffv = "-"
        try:
            with K.LOCK:
                ff = self.S.core.ffmpeg_bin("ffmpeg")
            p = subprocess.run([ff, "-version"], capture_output=True, timeout=20, **({"creationflags": 0x08000000} if sys.platform == "win32" else {}))
            ffv = p.stdout.decode("utf-8", "replace").splitlines()[0][:120] if p.stdout else "-"
        except Exception as ex:  # noqa: BLE001
            ffv = "找不到（%s）" % type(ex).__name__
        cfg = K.tool_config(self.S.home)
        envs = sorted(k for k in os.environ if k.startswith(("TTS_POLYPHONE_", "TTSPROOF_", "AZURE_SPEECH_")))
        return {"tool_version": K.TOOL_VERSION, "skill_version": self.S.skill.get("version"),
                "app_version": appv or "（沒有回報：網頁程式是 1.2.6 以前的，請重新整理）",
                "app_version_match": appv == K.TOOL_VERSION,
                "os": platform.platform(), "python": platform.python_version(), "browser": self.S.diag.mask(ua), "ffmpeg": self.S.diag.mask(ffv),
                "uv": "有" if K.uv_bin() else "沒有", "config": {k: "已設定" for k in sorted(cfg)}, "env": {k: "已設定" for k in envs},
                "detail_log": "開" if self.S.diag.detail else "關", "uptime_s": round(time.time() - self.S.started),
                "docs_open": len(self.S.docs), "tabs": len(self.S.live), "note": "預設記錄：不含句子、字幕、詞彙、注音、替換字；路徑與檔名換成代號；沒有金鑰與權杖"}

    def static(self, name: str):
        self.send(200, (HERE / "static" / name).read_bytes(), STATIC[name])

    # ---- 登入與交接
    def login(self, q: dict):
        t = (q.get("t") or [""])[0]
        nxt = (q.get("next") or ["/"])[0]
        if not NEXT_RE.match(nxt):
            nxt = "/"
        with self.S.lock:
            now = time.time()
            hit = next((k for k in list(self.S.logins) if hmac.compare_digest(t, k)), None)
            ok = hit is not None and self.S.logins.get(hit, 0) > now
            if hit is not None:
                del self.S.logins[hit]
        if not ok:
            return self.page(401, "連結已失效", "這個開啟連結已經用過或過期。請再從右鍵開啟一次。")
        sid = secrets.token_urlsafe(32)
        with self.S.lock:
            self.S.sessions.add(sid)
        self.send(303, b"", "text/plain; charset=utf-8",
                  {"Location": nxt, "Set-Cookie": "tpp_s=%s; HttpOnly; SameSite=Strict; Path=/" % sid})

    def handoff(self):
        if self.headers.get("Origin") is not None or not hmac.compare_digest(self.headers.get("X-TPP-Handoff", ""), self.S.secret):
            self.close_connection = True
            return self.send(403, b'{"error":"handoff"}')
        data = self.read_body()
        with self.S.lock:
            if data.get("shutdown"):
                self.S.closing = self.S.closing or time.time()
                self.S.close_reason = self.S.close_reason or "shutdown"      # 啟動器要求（升級、移除、測試）
            closing = self.S.closing
            self.S.touch()
        if data.get("shutdown"):
            return self.js(200, {"closing": True})
        if closing:
            return self.js(503, {"error": "closing", "message": "服務正在關閉"})
        found, res, seen = [], [], set()
        for f in [x for x in data.get("folders") or [] if isinstance(x, str)]:
            folder = K.resolve_folder(f, self.S.core)
            if folder is None:
                res.append({"input": Path(f).name, "status": "invalid"})
                continue
            did = self.S.doc_id(folder)
            if did in seen:
                continue
            seen.add(did)
            found.append(folder)
        many = len(found) > MAX_OPEN_TABS
        for folder in found:
            d = self.S.register(folder)
            if many:
                res.append({"input": folder.name, "id": d.id, "status": "listed"})
            else:
                res.append({"input": folder.name, "id": d.id, "status": "open", "url": self.S.login_url("/d/" + d.id)})
        if data.get("home") or many or not found:
            res.append({"status": "home", "url": self.S.login_url("/")})
        self.js(200, {"results": res, "version": K.TOOL_VERSION})

    # ---- 分頁的長連線（1.2.4）
    def live_ws(self, q: dict):
        """GET /api/live?doc=<id>（WebSocket）：分頁開著就一直連著；服務看有沒有連線決定要不要倒數結束。"""
        self.close_connection = True
        if not (self.cookie_ok() and self.origin_ok() and self.site_ok()):
            return self.send(403, b'{"error":"auth"}')
        key = self.headers.get("Sec-WebSocket-Key", "")
        if (self.headers.get("Upgrade", "").lower() != "websocket" or "upgrade" not in self.headers.get("Connection", "").lower()
                or self.headers.get("Sec-WebSocket-Version") != "13" or not WS_KEY_RE.match(key)):
            return self.send(400, b'{"error":"websocket"}', extra={"Sec-WebSocket-Version": "13"})
        did = (q.get("doc") or [""])[0]
        did = did if ID_RE.match(did) and did in self.S.docs else None
        if self.S.closing:
            return self.send(503, b'{"error":"closing"}')
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", ws_accept(key))
        self.end_headers()
        self.wfile.flush()
        conn = LiveConn(self.connection, did)
        k = self.S.live_open(conn)
        try:
            dj = self.S.docs[did].job if did else None
            conn.send_json({"ok": True, "version": K.TOOL_VERSION, "doc_tabs": self.S.doc_tabs(did) if did else 0,
                            "job": dj.brief() if dj else None})      # 1.2.7：連上（重新載入、重新連線）時就告訴分頁目前的工作狀態
            conn.serve(self.S)
        except Exception:  # noqa: BLE001
            pass
        finally:
            conn.alive = False
            self.S.live_close(k)

    # ---- 首頁
    def api_docs(self):
        with self.S.lock:
            docs = dict(self.S.docs)
        rec = {r["id"]: r for r in self.S.recent()}
        run = lambda d: d.job.brief() if d.job and d.job.state == "running" else None   # noqa: E731
        lastj = lambda k: (rec.get(k) or {}).get("last_job") if (rec.get(k) or {}).get("last_job") and not rec[k]["last_job"].get("seen") else None   # noqa: E731
        opened = [{"id": k, "name": v.folder.name, "job": run(v), "last_job": lastj(k)} for k, v in docs.items()]
        recent = [{"id": r["id"], "name": r.get("name"), "opened_at": r.get("opened_at"), "saved_at": r.get("saved_at"),
                   "progress": r.get("progress"), "open": r["id"] in docs, "job": run(docs[r["id"]]) if r["id"] in docs else None,
                   "last_job": lastj(r["id"])} for r in self.S.recent()]
        self.js(200, {"open": opened, "recent": recent, "version": K.TOOL_VERSION, "skill_version": self.S.skill["version"],
                      "idle_seconds": self.S.idle})

    def reopen(self, did: str):
        r = next((x for x in self.S.recent() if x["id"] == did), None)
        folder = K.resolve_folder(r["dir"], self.S.core) if r and isinstance(r.get("dir"), str) else None
        if folder is None or self.S.doc_id(folder) != did:
            return self.js(404, {"error": "gone", "message": "這份的資料夾找不到了（可能已搬移或刪除），或裡面已經沒有校對結果"})
        self.S.register(folder)
        self.js(200, {"ok": True})

    # ---- 單份
    def doc_of(self, did: str) -> Doc:
        d = self.S.docs.get(did)
        if not d:
            raise ApiError(404, "not_open", "這份沒有開啟，請從右鍵或首頁開啟")
        if not d.folder.is_dir():
            raise ApiError(404, "gone", "這份的資料夾找不到了（可能已搬移或刪除）")
        return d

    def workspace(self, d: Doc):
        ws = K.Workspace(self.S.core, self.S.skill_dir, d.folder, d.dir)
        try:          # 1.2.6：診斷記錄裡稿件與媒體的檔名換成代號
            names = []
            for s in ws.info["scripts"]:
                names += [s["stem"], s["txt"].name] + ([s["media"]["name"], s["media"].get("subs")] if s.get("media") else [])
            for x in ws.info["media"]["pending"]:
                names += [x["stem"], x["media"].name, x["subs"].name]
            self.S.diag.add_names(names)
        except (KeyError, TypeError, AttributeError):
            pass
        return ws

    def signature(self, ws) -> tuple:
        paths = [s["txt"] for s in ws.info["scripts"]] + [s["readings"] for s in ws.info["scripts"] if s["readings"]]
        paths += [ws.info["verify"], ws.info["detect"]] + list(ws.shared_files().values())
        for s in ws.info["scripts"]:
            if s["media"]:
                paths += [s["verify"], s["detect"], s["cverify"], s["media"]["dir"] / (s["stem"] + ".sentences.tsv")]
        paths.append(ws.info["media"]["root"] / "manifest.json")
        try:
            with K.LOCK:
                sp = self.S.core.shared_paths()
            paths += [Path(sp["learned"][1]), Path(sp["custom"][1])]
        except Exception:  # noqa: BLE001
            pass
        out = []
        for p in paths:
            try:
                st = Path(p).stat() if p else None
                out.append((str(p), st.st_mtime_ns if st else 0, st.st_size if st else -1))
            except OSError:
                out.append((str(p), 0, -1))
        return tuple(out)

    def built(self, d: Doc, ws, standard: str) -> dict:
        sig = self.signature(ws)
        hit = d.cache.get(standard)
        if hit and hit[0] == sig:
            return hit[1]
        try:
            res = ws.build(standard)
        except self.S.core.NoMoe as ex:
            raise ApiError(409, "no_moe", str(ex)) from None
        except self.S.core.Bad as ex:
            raise ApiError(500, "skill", "tts-polyphone 回報錯誤：%s" % ex) from None
        d.cache[standard] = (sig, res)
        return res

    def doc_get(self, did: str, op: str, key):
        d = self.doc_of(did)
        if op == "audio" and key:
            return self.media(d, key)
        if op == "data":
            with d.lock:
                ws = self.workspace(d)
                sess, notice = load_session(d, ws)
                return self.js(200, self.data_of(d, ws, sess, notice))
        if op == "job":
            j = d.job
            return self.js(200, {"job": j.public() if j else None})
        if op == "importing":          # 1.2.7：匯入詞表寫入中的進度（只有數字）
            x = getattr(d, "importing", None)
            return self.js(200, {"importing": dict(x) if x else None})
        if op == "log":
            with d.lock:
                ws = self.workspace(d)
                sess, _ = load_session(d, ws)
            return self.js(200, {"log": sess.get("log", []), "rev": sess["rev"]})
        raise ApiError(404, "not_found", "找不到")

    def standard_of(self, ws, sess) -> str:
        return sess.get("standard") or ws.default_standard()

    def data_of(self, d: Doc, ws, sess: dict, notice) -> dict:
        std = self.standard_of(ws, sess)
        problems = []
        moe_fallback = False
        try:
            b = self.built(d, ws, std)
        except ApiError as ex:
            if ex.payload.get("error") != "no_moe" or std == "common":
                raise
            problems.append(self.moe_why(self.moe_doc(d, ws)) + "（這次先用 common 顯示）")
            std, moe_fallback = "common", True
            b = self.built(d, ws, std)
        items = []
        for it in b["items"]:
            it = json.loads(json.dumps(it, ensure_ascii=False))
            a = it.pop("audio")
            it["audio"] = {"sentence": d.register(a["sentence"]), "c_segment": d.register(a.get("c_segment")), "c_text": a.get("c_text"),
                           "segment": dict(a["segment"], key=d.register(a["segment"]["path"]), path=None) if a["segment"] else None,
                           "refs": {rd: {"key": d.register(v["path"]), "char": v["char"], "span": v.get("span"), "text": v.get("text"), "k": v.get("k")}
                                    for rd, v in a["refs"].items()},
                           "sentence_span": a.get("sentence_span"), "range": a.get("range"), "cue_synth": None}
            if it["audio"]["segment"]:
                it["audio"]["segment"].pop("path")
            cs = a.get("cue_synth")
            if cs:          # 1.2.3：整條字幕的合成（verify 的聲音）：快取有、或之前按過「合成這條字幕」就直接播
                p = Path(cs["path"]) if cs.get("path") else self.cue_file(d, cs)
                it["audio"]["cue_synth"] = {"text": cs["text"], "voice": cs["voice"], "rate": cs["rate"],
                                            "key": d.register(str(p)) if p.is_file() and p.stat().st_size else None}
            items.append(it)
        synth = {}
        for iid, x in (sess.get("synth") or {}).items():
            p = d.dir / "audio" / str(x.get("file", ""))
            if x.get("file") and p.is_file():
                synth[iid] = dict({k: v for k, v in x.items() if k != "file"}, key=d.register(p))
        changed = [s["name"] for s in b["scripts"] if sess.get("sources", {}).get(s["stem"]) not in (None, s["sha"])]
        eng = sess.get("engine") or {}
        edge = K.edge_cmd()
        return {"id": d.id, "name": d.folder.name, "tool_version": K.TOOL_VERSION, "skill_version": self.S.skill["version"],
                "standard": std, "moe_available": ws.moe_available(), "moe": self.moe_doc(d, ws), "moe_fallback": moe_fallback,
                "scripts": b["scripts"], "items": items,
                "problems": b["problems"] + problems, "notice": notice, "changed": changed,
                "engine": {"name": eng.get("name", "edge-tts"), "voice": eng.get("voice", ws.voice), "rate": eng.get("rate", ws.rate)},
                "voices": list(VOICES), "engines": {"edge-tts": {"available": bool(edge), "hint": None if edge else K.EDGE_HINT},
                                                    "azure": self.S.azure_state()},
                "session": {"rev": sess["rev"], "saved_at": sess.get("saved_at"), "created_at": sess.get("created_at"),
                            "decisions": sess.get("decisions", {}), "synth": synth},
                "progress": progress(items, sess),
                "imports": [{"at": x.get("at"), "rows": len(x.get("results") or []), "target": x.get("target")} for x in sess.get("imports", [])],
                "media": self.media_with_confirmed(d, ws, sess), "job": d.job.public() if d.job else None,
                "last_job": sess.get("last_job") if sess.get("last_job") and not sess["last_job"].get("seen") else None}

    def media_with_confirmed(self, d: Doc, ws, sess: dict) -> dict:
        """1.2.6：每支影片已確認幾處、幾處還沒匯入詞表（輸出對話框顯示「套用已確認的讀音 N 處」；這裡不寫檔）"""
        m = self.media_of(d, ws)
        m["confirmed"] = K.confirmed_can(self.S.skill["version"])
        by = {s["stem"]: s for s in ws.info["scripts"] if s["media"]}
        for x in m["imports"]:
            if x["stem"] in by:
                cf = self.confirmed_for(d, by[x["stem"]], sess, write=False)
                x["confirmed"] = {"n": cf["n"], "not_imported": cf["not_imported"]}
        return m

    # ---- 影片＋字幕（1.1.0）
    def caps(self, d: Doc, ws) -> dict:
        """外部程式與資料：ffmpeg、uv、g2pW 模型、edge-tts、Azure → 哪些選項能用（不能用的寫原因，畫面灰掉）"""
        ff = K.ffmpeg_state(self.S.core)
        uv = K.uv_bin()
        ms = K.model_state(self.S.home, d.folder, self.S.core)
        mj = self.S.model_job
        az = self.S.azure_state()
        return {"ffmpeg": ff, "uv": {"ok": bool(uv), "hint": None if uv else K.UV_HINT},
                "model": {"ok": ms["ok"], "hint": None if ms["ok"] else K.MODEL_HINT, "label": K.path_label(ms["dir"]) if ms["dir"] else "",
                          "source": ms["source"], "notes": ms["notes"], "download": K.model_can_download(self.S.core, self.S.skill["version"]),
                          "job": mj.public() if mj else None},
                "azure": {"ok": bool(az.get("available")), "how": az.get("how"), "supported": K.azure_can(self.S.core, self.S.skill["version"])["ok"],
                          "hint": None if az.get("available") else "Azure 金鑰還沒設定：按「設定 Azure…」輸入金鑰與區域"}}

    def media_of(self, d: Doc, ws) -> dict:
        info = ws.info["media"]
        caps = self.caps(d, ws)
        out = {"pending": [{"stem": p["stem"], "media": p["media"].name, "subs": p["subs"].name, "why": p["why"], "has_video": p["has_video"]}
                           for p in info["pending"]],
               "imports": [], "caps": caps, "voices": list(VOICES), "problems": info["problems"],
               "cue": K.cue_can(self.S.skill["version"])}
        ns = ws.ns()
        for s in ws.info["scripts"]:
            m = s["media"]
            if not m:
                continue
            try:
                plan = K.plan_state(self.S.core, ns, m["dir"], s["stem"])
            except Exception:  # noqa: BLE001
                plan = {"exists": False, "stale": False}
            cm = (s.get("cmeta") or {}).get("media_fix") or {}
            v = m["voice"] or {}
            out["imports"].append({
                "stem": s["stem"], "media": m["name"], "subs": m["subs"], "format": m["format"], "has_video": m["has_video"],
                "duration": m["duration"], "background": m["background"], "sentences": m["sentences"], "imported_at": m["imported_at"],
                "checked": bool(s["verify"]), "detected": bool(s["detect"]), "level": (m["verify"] or {}).get("level"),
                "l3_reason": (s["meta"].get("media") or {}).get("l3_reason"), "counts": {"L1": (m["verify"] or {}).get("L1"), "L3": (m["verify"] or {}).get("L3")},
                "voice": {"voice": v.get("voice"), "rate": v.get("rate"), "passed": v.get("passed"), "method": v.get("method")} if v else None,
                "a_block": (A_NOFF + caps["ffmpeg"]["hint"]) if (not caps["ffmpeg"]["ok"] and m["has_video"]) else None,
                "plan": plan, "fixed": K.fixed_outputs(d.folder, s["stem"]), "rate": self.rate_of(m["dir"], s["stem"]),
                "c_report": {"voice": (cm.get("voice") or {}).get("voice"), "rate": (cm.get("voice") or {}).get("rate"),
                             "uncalibrated": cm.get("uncalibrated"), "rows": (cm.get("counts") or {}).get("C")} if cm else None})
        return out

    def rate_of(self, mdir, stem: str):
        """匯入目錄的量測結果（media rate，skill 1.2.2）→ {engine, voice, rate, ratio, measured_at}；沒有 → None"""
        try:
            j = read_json(mdir / (stem + ".rate.json"))
        except (OSError, ValueError):
            return None
        if not isinstance(j, dict) or not j.get("rate"):
            return None
        mv = j.get("media_voice") or {}
        return {"engine": j.get("engine"), "voice": j.get("voice"), "rate": j.get("rate"), "ratio": j.get("ratio"), "measured_at": j.get("measured_at"),
                "orig_cps": j.get("orig_cps"), "new_cps_at_0": j.get("new_cps_at_0"), "clamped": j.get("clamped"),
                "media_voice": {"voice": mv.get("voice"), "rate": mv.get("rate"), "diff": mv.get("diff")} if mv else None}

    def job_busy(self, d: Doc):
        if d.job and d.job.state == "running":
            raise ApiError(409, "busy", "這份還有工作在跑（%s），等它完成再按" % d.job.title)

    def op_prepare(self, d: Doc, ws, sess: dict, data: dict):
        """匯入並檢查：沒匯入的先 media import，沒 detect 的跑 detect（g2pW，用 uv 臨時套件），再 media verify（L1 先 media voice）。
        dry_run → 只回要做的步驟（給確認畫面）。"""
        info = ws.info["media"]
        want = data.get("stems")
        level = "L1" if data.get("level") == "L1" else "L3"
        pend = {p["stem"]: p for p in info["pending"]}
        imps = {s["stem"]: s for s in ws.info["scripts"] if s["media"]}
        if want is None:
            stems = list(pend) + [k for k, s in imps.items() if not s["verify"]]
        else:
            if not isinstance(want, list) or not all(isinstance(x, str) for x in want):
                raise ApiError(400, "invalid", "stems 格式不正確")
            stems = [x for x in want if x in pend or x in imps]
        if not stems:
            raise ApiError(400, "empty", "沒有要匯入或檢查的影片")
        caps = self.caps(d, ws)
        need_import = [x for x in stems if x in pend]
        need_detect = [x for x in stems if x in pend or not imps[x]["detect"]]
        if need_import and not caps["ffmpeg"]["ok"]:
            raise ApiError(409, "no_ffmpeg", caps["ffmpeg"]["hint"])
        if need_detect and not caps["uv"]["ok"]:
            raise ApiError(409, "no_uv", K.UV_HINT)
        if need_detect and not caps["model"]["ok"]:
            raise ApiError(409, "no_model", K.MODEL_HINT)
        if level == "L1" and not caps["uv"]["ok"]:
            raise ApiError(409, "no_uv", K.UV_HINT)
        root = ws.info["media"]["root"]
        wd = ["--workdir", ws.info["workdir"]]
        run = ws.runner
        mpath = {x: (pend[x]["media"] if x in pend else imps[x]["media"]["path"]) for x in stems}
        txt = {x: root / x / (x + ".txt") for x in stems}           # 匯入目錄＝<資料夾>/.tts-polyphone/media/<檔名>/（skill 的規則）
        steps = []
        if need_import:
            steps.append({"label": "匯入 %d 支（media import：抽音軌、字幕轉原文稿、句子時間；只要 ffmpeg）" % len(need_import),
                          "cmds": [run.cmd(wd + ["media", "import"] + [mpath[x] for x in need_import])]})
        if need_detect:
            comb = d.dir / "work" / ("detect-%s.tsv" % K.stamp())
            model = K.g2pw_model(self.S.home, d.folder, self.S.core)
            moe = K.moe_index(self.S.core, d.folder)      # 1.2.8：有教育部索引就用（和 skill 指令列的預設相同）；沒有＝none（同 1.2.7）
            cmds = [run.cmd(wd + ["detect"] + [txt[x] for x in need_detect] + ["--out", comb, "--moe", "none", "--model", model], K.PKG_DETECT)]
            cmds += [run.cmd(wd + ["detect", txt[x], "--out", root / x / "report" / "detect.tsv", "--moe", moe, "--g2pw-from", comb])
                     for x in need_detect]
            steps.append({"label": "偵測破音字 %d 支（detect：g2pW，用 uv 的臨時套件；第一次會下載套件%s）"
                          % (len(need_detect), "；預期讀音也查教育部辭典" if moe != "none" else ""), "cmds": cmds})
        if level == "L1":
            steps.append({"label": "比對原聲音（media voice：edge-tts 合成幾句來比，要連網）",
                          "cmds": [run.cmd(wd + ["media", "voice", mpath[x]], K.PKG_AUDIO) for x in stems]})
            steps.append({"label": "原片讀音檢查（media verify：比對到原聲音的走 L1、比對不到的走 L3）",
                          "cmds": [run.cmd(wd + ["media", "verify", mpath[x]], K.PKG_AUDIO) for x in stems]})
        else:
            steps.append({"label": "列出試聽清單（media verify --level L3：不呼叫 TTS、不自動判讀）",
                          "cmds": [run.cmd(wd + ["media", "verify", mpath[x], "--level", "L3"]) for x in stems]})
        plan = {"stems": stems, "level": level, "imports": need_import, "detect": need_detect,
                "steps": [s["label"] for s in steps], "writes": [".tts-polyphone/（中間檔、報告、快取）"],
                "net": level == "L1", "untouched": "原影片、原字幕不會被修改"}
        if data.get("dry_run"):
            return self.js(200, plan)
        self.job_busy(d)
        title = "匯入並檢查（%s）" % ("L1：比對原聲音" if level == "L1" else "L3：只出試聽清單")
        self.start_job(d, Job("prepare", title, steps), "匯入並檢查", "%s；%s" % ("、".join(stems), level))
        self.js(202, {"started": True, "job": d.job.public(), "plan": plan})

    def op_moe(self, d: Doc, ws, sess: dict, data: dict):
        """用教育部索引重算（1.2.8）：detect 不是用教育部索引做的影片 → detect --g2pw-from <原本的 detect> --moe <索引>
        （沿用原本的 g2pW 結果：不跑 g2pW、不用 uv、不連網）。dry_run → 只回要做的事（給確認畫面）"""
        st = K.moe_state(self.S.core, d.folder)
        if not st["ok"]:
            raise ApiError(409, "no_moe_index", K.MOE_HINT)
        rc = ws.moe_recompute()
        if not rc["stems"]:
            raise ApiError(409, "nothing", "沒有要重算的影片：%s" % (
                "%s 的 detect 是用 tts-polyphone 指令做的，請用 detect --moe 重跑" % "、".join(rc["other"]) if rc["other"] else "都已經是用教育部索引做的"))
        plan = {"stems": [x["stem"] for x in rc["stems"]], "other": rc["other"], "index": K.path_label(st["index"]), "versions": st["versions"],
                "writes": [".tts-polyphone/media/<檔名>/report/detect.tsv（換成用教育部索引算的；g2pW 結果不變）"],
                "effect": "重算後，common 與 moe-strict 的預期讀音都會參考教育部辭典（辭典只有一種讀音、而且是 3 字以上的詞或和 g2pW 相同時採用教育部讀音），"
                          "和 tts-polyphone 指令列有索引時的預設相同。已確認的決定不變。"}
        if data.get("dry_run"):
            return self.js(200, plan)
        self.job_busy(d)
        wd = ["--workdir", ws.info["workdir"]]
        cmds = [ws.runner.cmd(wd + ["detect", x["txt"], "--out", x["detect"], "--moe", st["index"], "--g2pw-from", x["detect"]]) for x in rc["stems"]]
        job = Job("moe", "用教育部索引重算（%d 支）" % len(cmds),
                  [{"label": "用教育部索引重算預期讀音 %d 支（detect --g2pw-from：沿用原本的 g2pW 結果，不重跑 g2pW、不連網）" % len(cmds), "cmds": cmds}])
        self.start_job(d, job, "用教育部索引重算", "、".join(plan["stems"]))
        self.js(202, {"started": True, "job": d.job.public(), "plan": plan})

    def fix_opts(self, data: dict, imps: dict) -> dict:
        stem = data.get("stem")
        if stem not in imps:
            raise ApiError(404, "no_media", "找不到這支影片（還沒匯入？請重新整理）")
        if not imps[stem]["verify"]:
            raise ApiError(409, "not_checked", "這支還沒檢查：先按「匯入並檢查」")
        mode = data.get("mode")
        if mode not in ("a", "c"):
            raise ApiError(400, "invalid", "輸出要是 A（修正稿）或 C（整支重配音）")
        engine = data.get("engine") or "edge-tts"
        if engine not in ("edge-tts", "azure"):
            raise ApiError(400, "invalid", "引擎要是 edge-tts 或 azure")
        voice = data.get("voice") or ""
        if engine == "azure":
            names = [v["name"] for v in self.azure_voice_list()]
            if voice and voice not in names:
                raise ApiError(400, "invalid", "Azure 的聲音要是聲音清單裡的 zh-TW 聲音，或空白（用設定的預設聲音）")
        elif voice and voice not in VOICES:
            raise ApiError(400, "invalid", "聲音要是 %s，或空白（用比對到的原聲音或預設）" % "、".join(VOICES))
        cue_ok = K.cue_can(self.S.skill["version"])["ok"]
        align, rate = "", ""
        if mode == "c" and cue_ok:      # skill 1.2.2：對齊方式（預設每條字幕起點不動）與引擎語速（空白＝自動量測）
            align = data.get("align") or "cue"
            if align not in ("cue", "segment"):
                raise ApiError(400, "invalid", "對齊方式要是 cue（每條字幕起點不動）或 segment（舊的段對齊）")
            if data.get("rate"):
                rate = K.rate_check(str(data.get("rate")))
                if rate is None:
                    raise ApiError(400, "invalid", "引擎語速要寫成 -4% 這種整數百分比，範圍 −30%～+30%（空白＝自動量測）")
        return {"stem": stem, "mode": mode, "engine": engine, "voice": voice if mode == "c" else "", "align": align, "rate": rate,
                "no_extend": bool(data.get("no_extend")) and mode == "c" and align != "cue", "narration_only": bool(data.get("narration_only")) and mode == "c"}

    def confirmed_for(self, d: Doc, s: dict, sess: dict, write: bool = True) -> dict:
        """1.2.6：這支已確認的讀音（輸出直接套用，不必先匯入詞表）→ {n, not_imported, ok, why, path, sha}。
        skill 1.2.3 以上才寫 media fix／rate --confirmed 的檔（本工具的資料夾，內容只看確認的結果）；舊 skill：ok＝False，照詞表輸出"""
        try:
            text = K.read_text(s["txt"])
        except (OSError, UnicodeDecodeError):
            text = ""
        decs = sess.get("decisions") or {}
        rows = K.confirmed_rows(text, s["stem"], decs)
        can = K.confirmed_can(self.S.skill["version"])
        done = {}               # 匯入過（寫進或已有相同詞條）且在最後一次確認之後 → 算已匯入
        for rec in sess.get("imports") or []:
            t = K.iso_ts(rec.get("at"))
            for x in rec.get("results") or []:
                if x.get("status") in ("custom", "learned", "same") and x.get("id") and t is not None:
                    done[x["id"]] = max(done.get(x["id"], t), t)
        ni = 0
        for p, _, _, _ in rows:
            iid = "%s@%d" % (s["stem"], p)
            ta = K.iso_ts((decs.get(iid) or {}).get("at"))
            if iid not in done or (ta is not None and ta > done[iid]):
                ni += 1
        out = {"n": len(rows), "not_imported": ni, "ok": can["ok"], "why": can["why"], "path": None, "sha": None}
        if rows and can["ok"] and write:
            body = K.confirmed_tsv(rows, s["stem"])
            path = d.dir / "work" / ("confirmed-%s.tsv" % hashlib.sha1(s["stem"].encode("utf-8")).hexdigest()[:12])
            try:
                same = path.is_file() and path.read_text(encoding="utf-8") == body
            except (OSError, UnicodeDecodeError):
                same = False
            if not same:
                write_text(path, body)
            out.update(path=path, sha=hashlib.sha256(body.encode("utf-8")).hexdigest())
        return out

    @staticmethod
    def confirmed_public(cf: dict, applied=None) -> dict:
        return {"n": cf["n"], "not_imported": cf["not_imported"], "ok": cf["ok"], "why": cf["why"], "applied": applied}

    def fix_args(self, ws, o: dict, mpath, dry: bool, confirmed=None) -> list:
        a = ["--workdir", ws.info["workdir"], "media", "fix", mpath, "--mode", o["mode"], "--engine", o["engine"]]
        if confirmed:
            a += ["--confirmed", confirmed]
        if o["voice"]:
            a += ["--voice", o["voice"]]
        if o.get("align"):
            a += ["--align", o["align"]]
        if o.get("rate"):
            a.append("--rate=" + o["rate"])      # 負的語速要寫成 --rate=-4%（否則會被當成另一個選項）
        if o["no_extend"]:
            a.append("--no-extend")
        if o["narration_only"]:
            a.append("--narration-only")
        if dry:
            a.append("--dry-run")
        return a

    def op_fix(self, d: Doc, ws, sess: dict, data: dict):
        """輸出：dry_run＝先跑 media fix --dry-run、回傳預覽（不合成、不連網）；之後同樣的選項才能「確定執行」（背景）。"""
        imps = {s["stem"]: s for s in ws.info["scripts"] if s["media"]}
        o = self.fix_opts(data, imps)
        s = imps[o["stem"]]
        caps = self.caps(d, ws)
        cf = self.confirmed_for(d, s, sess)
        key = json.dumps([o, cf["sha"]], sort_keys=True)     # 1.2.6：預覽之後確認的讀音改了 → 要重新預覽
        if o["mode"] == "c" and not caps["ffmpeg"]["ok"]:
            raise ApiError(409, "no_ffmpeg", caps["ffmpeg"]["hint"])
        if o["mode"] == "a" and not caps["ffmpeg"]["ok"] and s["media"]["has_video"]:
            raise ApiError(409, "no_ffmpeg", A_NOFF + caps["ffmpeg"]["hint"])
        if data.get("dry_run"):
            pj = s["media"]["dir"] / (o["stem"] + ".fix-preview.json")
            t0 = time.time()
            code, so, se = ws.runner.run(self.fix_args(ws, o, s["media"]["path"], True, cf["path"]), timeout=300)
            pv = s["media"]["dir"] / (o["stem"] + ".fix-preview.md")
            ps = s["media"]["dir"] / (o["stem"] + ".fix-preview.ssml")
            text = K.read_text(pv) if code == 0 and pv.is_file() else ""
            ssml = K.read_text(ps) if code == 0 and o["engine"] == "azure" and ps.is_file() else ""
            est, cue, applied = None, None, None
            try:
                if code == 0 and pj.is_file() and pj.stat().st_mtime >= t0 - 2:    # skill 1.2.0 才有（舊 skill 沒有這個檔）
                    pjd = read_json(pj) or {}
                    est = pjd.get("azure")
                    applied = pjd.get("confirmed")      # skill 1.2.3：--confirmed 套用幾處（applied）、和計畫相同照舊幾處（same）
                    if pjd.get("align") == "cue":      # skill 1.2.2：每條字幕一列、語速狀態、放不下的清單
                        cue = {"align": "cue", "rate": pjd.get("rate"), "rate_info": pjd.get("rate_info"), "cues": pjd.get("cues") or [],
                               "nofit": pjd.get("nofit") or [], "voice": pjd.get("voice"),
                               "nonhan": pjd.get("nonhan")}     # 1.2.9（skill 1.2.8）：沒有漢字的條目（配音的、沒有配音的與原因）；舊 skill 沒有 → None
            except (OSError, ValueError):
                est, cue = None, None
            if code == 0:
                d.previews[key] = time.time()
            can, why = True, ""
            if o["mode"] == "c" and o["engine"] == "azure":
                ac = K.azure_can(self.S.core, self.S.skill["version"])
                if not ac["ok"]:
                    can, why = False, ac["why"]
                elif not caps["uv"]["ok"]:
                    can, why = False, K.UV_HINT
                elif not caps["azure"]["ok"]:
                    can, why = False, "Azure 金鑰還沒設定：按「設定 Azure…」輸入金鑰與區域"
            elif o["mode"] == "c" and not caps["uv"]["ok"]:
                can, why = False, K.UV_HINT
            d.cache.clear()
            cl = self.cleaner(d)
            if est:
                est = {k: v for k, v in est.items() if k in ("segments", "requests", "cached_segments", "segment_chars", "verify_refs", "verify_refs_cached",
                                                             "verify_chars", "have_detect", "send_text_chars", "send_ssml_chars", "estimate", "key",
                                                             "plan", "pace", "min_seconds", "free_note", "rate_measure")}   # plan～free_note：skill 1.2.1 起；rate_measure：1.2.2（執行前自動量測）
            if cue:
                for c in cue["cues"]:
                    c["text"] = cl(c.get("text") or "")
                nh = cue.get("nonhan") if isinstance(cue.get("nonhan"), dict) else None
                cue["nonhan"] = None if nh is None else {
                    "dubbed": [{"cue": x.get("cue"), "start": x.get("start"), "text": cl(x.get("text") or "")} for x in nh.get("dubbed") or []],
                    "skipped": [{"cue": x.get("cue"), "start": x.get("start"), "text": cl(x.get("text") or ""), "why": cl(x.get("why") or "")}
                                for x in nh.get("skipped") or []],
                    "note": cl(nh["note"]) if nh.get("note") else None}
            return self.js(200, {"ok": code == 0, "exit": code, "preview": cl(text), "ssml": ssml, "stdout": cl((so + se).strip()[-3000:]),
                                 "can_run": can and code == 0, "why": why, "options": o, "azure": est, "cue": cue,
                                 "confirmed": self.confirmed_public(cf, applied)})
        t = d.previews.get(key)
        if not t or time.time() - t > PREVIEW_TTL:
            raise ApiError(409, "need_preview", "先按「預覽」看過要做的事（選項改過也要重新預覽），再按「確定執行」")
        stdin = None
        extra = []
        if o["mode"] == "c" and o["engine"] == "azure":
            ac = K.azure_can(self.S.core, self.S.skill["version"])
            if not ac["ok"]:
                raise ApiError(409, "skill_old", ac["why"])
            cred = self.azure_cred()
            if cred is None:
                raise ApiError(409, "no_azure", "Azure 金鑰還沒設定：按「設定 Azure…」輸入金鑰與區域")
            if cred.source == "session":            # 只這次用：經 stdin 交給子行程（不放命令列、不寫檔）
                stdin = (cred.key + "\n").encode("ascii")
                extra = ["--azure-key-stdin", "--region", cred.region]
        if o["mode"] == "c" and not caps["uv"]["ok"]:
            raise ApiError(409, "no_uv", K.UV_HINT)
        self.job_busy(d)
        before = {x["name"] for x in K.fixed_outputs(d.folder, o["stem"])}
        eng = "Azure" if o["engine"] == "azure" else "edge-tts"
        label = ("A 修正稿（%s）" % ("SSML" if o["engine"] == "azure" else "同音字替換稿") if o["mode"] == "a" else
                 "C 整支重配音（%s %s%s%s%s%s）" % (eng, o["voice"] or ("設定的預設聲音" if o["engine"] == "azure" else "比對到的原聲音或預設"),
                                                 "、每條字幕起點不動" if o.get("align") == "cue" else "、段對齊" if o.get("align") == "segment" else "",
                                                 "、語速 " + o["rate"] if o.get("rate") else "",
                                                 "、不准延長畫面" if o["no_extend"] else "", "、只輸出新旁白" if o["narration_only"] else ""))
        if cf["path"]:
            label += "、套用已確認的讀音 %d 處" % cf["n"]
        cmd = ws.runner.cmd(self.fix_args(ws, o, s["media"]["path"], False, cf["path"]) + extra, K.PKG_AUDIO if o["mode"] == "c" else None)
        steps = [{"label": "media fix --mode %s：%s%s" % (o["mode"], label, "（合成、自驗、組回影片；要連網）" if o["mode"] == "c" else ""), "cmds": [cmd]}]
        d.previews.pop(key, None)
        job = Job("fix", "輸出 " + label, steps)
        job.stdin = stdin
        job.after = lambda j: self.fix_result(d, o, before, j)
        self.start_job(d, job, "輸出", "%s：%s" % (o["stem"], label))
        self.js(202, {"started": True, "job": d.job.public()})

    def fix_result(self, d: Doc, o: dict, before: set, j: Job) -> dict:
        now = K.fixed_outputs(d.folder, o["stem"])
        new = [x for x in now if x["name"] not in before]
        ok_line = next((ln for ln in reversed(list(j.log)) if ln.startswith(("OK media fix", "NO-FIT media fix"))), "")
        az_line = next((ln for ln in reversed(list(j.log)) if ln.startswith("AZURE ")), "")
        resume = o["mode"] == "c" and o["engine"] == "azure" and (j.exit not in (0, 1) or j.user_cancel)
        nofit = None
        if ok_line.startswith("NO-FIT"):      # skill 1.2.2：每條字幕起點不動時放不下的條目（條目、文字前 20 字、要多幾秒）
            try:
                s = next((x for x in self.workspace(d).info["scripts"] if x["stem"] == o["stem"] and x["media"]), None)
                nf = read_json(s["media"]["dir"] / (o["stem"] + ".fix-nofit.json")) if s else None
                if nf and nf.get("at", "") >= time.strftime("%Y-%m-%dT%H:%M", time.localtime(j.started)):
                    nofit = [{"cue": x.get("cue"), "text": self.cleaner(d)(x.get("text") or ""), "over": x.get("over")} for x in nf.get("nofit") or []]
            except (OSError, ValueError, KeyError, TypeError):
                nofit = None
        return {"stem": o["stem"], "mode": o["mode"], "engine": o["engine"], "new_files": new, "meaning": FIX_EXIT.get(j.exit, "exit %s" % j.exit),
                "summary": ok_line, "azure": az_line[len("AZURE "):] if az_line else "", "resume": o if resume else None, "nofit": nofit,
                "reopen": o if nofit else None}

    def op_rate(self, d: Doc, ws, sess: dict, data: dict):
        """量測語速（skill 1.2.2 的 media rate）：dry_run＝列出要送的樣本與字數（不連網、不讀金鑰）；否則背景執行（要連網，Azure 會計費）。"""
        if not K.cue_can(self.S.skill["version"])["ok"]:
            raise ApiError(409, "skill_old", K.cue_can(self.S.skill["version"])["why"])
        imps = {s["stem"]: s for s in ws.info["scripts"] if s["media"]}
        o = self.fix_opts(dict(data, mode="c"), imps)
        s = imps[o["stem"]]
        args = ["--workdir", ws.info["workdir"], "media", "rate", s["media"]["path"], "--engine", o["engine"]] + (["--voice", o["voice"]] if o["voice"] else [])
        cf = self.confirmed_for(d, s, sess)
        if cf["path"]:          # 1.2.6：量測的樣本（替換稿）也照已確認的讀音
            args += ["--confirmed", cf["path"]]
        if data.get("dry_run"):
            t0 = time.time()
            code, so, se = ws.runner.run(args + ["--dry-run"], timeout=120)
            pp = s["media"]["dir"] / (o["stem"] + ".rate-plan.json")
            plan = None
            try:
                if code == 0 and pp.is_file() and pp.stat().st_mtime >= t0 - 2:
                    plan = read_json(pp)
            except (OSError, ValueError):
                plan = None
            if plan:
                n_s = len(plan.get("samples") or [])
                plan = {k: plan.get(k) for k in ("engine", "voice", "send_chars", "requests", "cached", "send_ssml_chars", "estimate", "measured", "measured_why")}
                plan["samples"] = n_s
            caps = self.caps(d, ws)
            can, why = code == 0 and bool(plan), ""
            if not caps["uv"]["ok"]:
                can, why = False, K.UV_HINT
            elif o["engine"] == "azure" and not caps["azure"]["ok"]:
                can, why = False, "Azure 金鑰還沒設定：按「設定 Azure…」輸入金鑰與區域"
            return self.js(200, {"ok": code == 0, "exit": code, "plan": plan, "can_run": can, "why": why, "options": o,
                                 "stdout": self.cleaner(d)((so + se).strip()[-2000:]), "confirmed": self.confirmed_public(cf)})
        caps = self.caps(d, ws)
        if not caps["uv"]["ok"]:
            raise ApiError(409, "no_uv", K.UV_HINT)
        stdin, extra = None, []
        if o["engine"] == "azure":
            cred = self.azure_cred()
            if cred is None:
                raise ApiError(409, "no_azure", "Azure 金鑰還沒設定：按「設定 Azure…」輸入金鑰與區域")
            if cred.source == "session":
                stdin = (cred.key + "\n").encode("ascii")
                extra = ["--azure-key-stdin", "--region", cred.region]
        self.job_busy(d)
        eng = "Azure" if o["engine"] == "azure" else "edge-tts"
        steps = [{"label": "media rate：%s %s 在 +0%% 下合成少量樣本、和原片比（要連網%s）" % (eng, o["voice"] or "（輸出用的聲音）",
                                                                                "，Azure 依字元數計費" if o["engine"] == "azure" else ""),
                  "cmds": [ws.runner.cmd(args + extra, K.PKG_AUDIO)]}]
        job = Job("rate", "量測語速（%s）" % o["stem"], steps)
        job.stdin = stdin
        job.after = lambda j: self.rate_result(d, o, j)
        self.start_job(d, job, "量測語速", "%s：%s %s" % (o["stem"], eng, o["voice"] or "-"))
        self.js(202, {"started": True, "job": d.job.public()})

    def rate_result(self, d: Doc, o: dict, j: Job) -> dict:
        line = next((ln for ln in reversed(list(j.log)) if ln.startswith("RATE media rate")), "")
        rate = None
        try:
            s = next((x for x in self.workspace(d).info["scripts"] if x["stem"] == o["stem"] and x["media"]), None)
            rate = self.rate_of(s["media"]["dir"], o["stem"]) if s else None
        except (OSError, KeyError, TypeError):
            rate = None
        return {"kind": "rate", "stem": o["stem"], "summary": line, "rate": rate if j.exit == 0 else None,
                "meaning": "完成" if j.exit == 0 else FIX_EXIT.get(j.exit, "exit %s" % j.exit), "reopen": dict(o, rate="")}

    def cleaner(self, d: Doc):
        return path_cleaner([(d.folder, "‹%s›" % d.folder.name), (self.S.skill_dir, "‹tts-polyphone›"), (d.dir, "‹讀音校正›"),
                             (self.S.home, "‹讀音校正›"), (K.g2pw_model(self.S.home, d.folder, self.S.core), "‹g2pW 模型›")])

    def start_job(self, d: Doc, job: Job, action: str, note: str):
        job.clean = self.cleaner(d)
        d.job = job
        with self.S.lock:
            self.S.jobs_running += 1
        dg = self.S.diag
        dg.log("job-start", doc=self.S.doc_code(d.id), job=job.kind, steps=len(job.steps), detail=note)
        self.S.job_push(d.id, job)

        def work():
            try:
                for st in job.steps:
                    if job.cancel:
                        st["state"] = "skipped"
                        continue
                    st["state"] = "running"
                    self.S.job_push(d.id, job)
                    code = 0
                    for cmd in st["cmds"]:
                        if cmd is None:
                            job.line("ERR 找不到 uv（%s）" % K.UV_HINT)
                            code = 2
                            break
                        job.line("$ " + display_cmd(cmd))
                        code = self.run_cmd(job, d, cmd)
                        if code not in (0,) and not (job.kind == "fix" and code == 1):
                            break
                    job.exit = code
                    st["state"] = "done" if code == 0 or (job.kind == "fix" and code == 1) else "failed"
                    if st["state"] == "failed":
                        for rest in job.steps:
                            if rest["state"] == "pending":
                                rest["state"] = "skipped"
                        break
                failed = any(s["state"] == "failed" for s in job.steps) or job.cancel
                job.state = ("cancelled" if job.user_cancel else "failed") if failed else "done"
                if job.user_cancel:
                    job.error = "已取消。" + ("已完成的段在快取裡，按「接著做」會從那裡繼續、不會重送。" if job.kind == "fix" else "")
                elif job.cancel:
                    job.error = "服務關閉，工作中斷"
                after = getattr(job, "after", None)
                if after:
                    try:
                        job.result = after(job)
                    except Exception as ex:  # noqa: BLE001
                        job.result = {"error": type(ex).__name__}
                        dg.exc("job-result", ex, job=job.kind)
            except Exception as ex:  # noqa: BLE001
                job.state, job.error = "failed", "讀音校正內部錯誤（%s）" % type(ex).__name__
                dg.exc("job", ex, job=job.kind)
            finally:
                job.ended = time.time()
                dg.log("job-end", doc=self.S.doc_code(d.id), job=job.kind, state=job.state, exit=job.exit, ms=round((job.ended - job.started) * 1000),
                       cancelled=bool(job.user_cancel), text=job.error or "", detail="\n".join(list(job.log)[-40:]))
                d.cache.clear()
                self.S.job_done()
                try:
                    with d.lock:
                        ws = self.workspace(d)
                        sess, _ = load_session(d, ws)
                        log_op(sess, action + ("（完成）" if job.state == "done" else "（沒有完成）"),
                               (note + ("；exit %s" % job.exit if job.exit is not None else ""))[:300])
                        lj = {"kind": job.kind, "name": job.title.split("（")[0].split("、")[0][:40], "state": job.state, "exit": job.exit,
                              "ended_at": K.now_iso(), "seconds": round(job.ended - job.started), "seen": False}
                        sess["last_job"] = lj          # 1.2.7：最後一次工作的結果（看過才收起；分頁都關了、服務結束後下次打開也看得到）
                        self.save(d, sess, bump=False)
                        self.S.touch_recent(d, None, sess["saved_at"], last_job=lj)
                except Exception:  # noqa: BLE001
                    pass
                self.S.job_push(d.id, job)       # 1.2.7：完成、失敗、取消都推給分頁（記進進度與最近清單之後：首頁重新讀時就有結果）
        threading.Thread(target=work, daemon=True).start()

    def run_cmd(self, job: Job, d: Doc, cmd: list) -> int:
        cwd = d.dir / "work"
        cwd.mkdir(parents=True, exist_ok=True)
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        slow = os.environ.get("TTSPROOF_TEST_JOB_SLEEP")       # 測試用：每個指令前先等幾秒（模擬很久的工作；可取消）
        if slow:
            end = time.time() + float(slow)
            while time.time() < end and not job.cancel:
                time.sleep(0.2)
            if job.cancel:
                return 2
        if os.environ.get("TTSPROOF_TEST_JOB_FAIL") and not job.cancel:     # 測試用：這個指令當成失敗（exit 2）
            job.line("ERR 測試：模擬指令失敗")
            return 2
        data, job.stdin = job.stdin, None          # 只這次用的金鑰：交給第一個指令後就丟掉
        try:
            p = subprocess.Popen(cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 stdin=subprocess.PIPE if data else subprocess.DEVNULL,
                                 env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1"), **kw)
        except OSError as ex:
            job.line("ERR 執行不了（%s）" % type(ex).__name__)
            return 2
        if data:
            try:
                p.stdin.write(data)
                p.stdin.close()
            except OSError:
                pass
            data = None
        job.proc = p
        t0, n0 = time.time(), len(job.log)
        every = JOB_PROGRESS_EVERY
        last, nl, nums, pushed, sent = t0, 0, None, t0, None
        for raw in iter(p.stdout.readline, b""):
            s = raw.decode("utf-8", "replace")
            job.line(s)
            nl += 1
            mm = NUM_PAIR.findall(s)
            if mm:
                nums = mm[-1]
                with job.lock:
                    job.count = {"done": int(nums[0]), "total": int(nums[1])}
            now = time.time()
            cur = (job.progress or job.count or {}).get("done")
            if cur != sent and now - pushed >= 2:      # 進度有變：最多每 2 秒推一次
                pushed, sent = now, cur
                self.S.job_push(d.id, job)
            if now - last >= every:      # 1.2.7：長步驟的進度（第幾筆／共幾筆、輸出幾行、跑了幾秒；不含內容）
                last = now
                pr = job.progress or ({"done": int(nums[0]), "total": int(nums[1])} if nums else None)
                self.S.diag.log("job-progress", doc=self.S.doc_code(d.id), job=job.kind, cmd=cmd_style(cmd)[:3], s=round(now - t0), lines=nl,
                                done=pr["done"] if pr else None, total=pr["total"] if pr else None)
        p.wait()
        job.proc = None
        tail = list(job.log)[-8:]
        self.S.diag.log("job-step", doc=self.S.doc_code(d.id), job=job.kind, cmd=cmd_style(cmd), exit=p.returncode,
                        ms=round((time.time() - t0) * 1000), text="\n".join(x for x in tail if x.startswith(("ERR", "WARN", "NO-FIT", "Traceback", "  File")) or "Error" in x)[-600:],
                        detail="\n".join(tail))
        return p.returncode

    def media(self, d: Doc, key: str):
        p = d.audio.get(key)
        if not p or not p.is_file() or p.suffix.lower() not in MEDIA:
            return self.send(404, b'{"error":"no_media"}')
        size = p.stat().st_size
        rng = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
        a, b, partial = 0, size - 1, False
        if rng and (rng.group(1) or rng.group(2)):
            partial = True
            if rng.group(1):
                a = int(rng.group(1))
                b = min(int(rng.group(2)), size - 1) if rng.group(2) else size - 1
            else:
                a = max(size - int(rng.group(2)), 0)
            if a > b or a >= size:
                return self.send(416, b"", "text/plain", {"Content-Range": "bytes */%d" % size})
        n = b - a + 1
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", MEDIA[p.suffix.lower()])
        self.send_header("Content-Length", str(n))
        self.send_header("Accept-Ranges", "bytes")
        if partial:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, size))
        self.headers_common()
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(p, "rb") as f:
            f.seek(a)
            left = n
            while left > 0:
                chunk = f.read(min(1024 * 1024, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    # ---- g2pW 模型（1.1.1）：下載（skill 的 model download）、指定現有資料夾（寫進本工具的 config.json）
    def model_info(self) -> dict:
        """模型現在的狀態、能不能從這裡下載、背景下載的進度（GET /api/model 與各份的 caps 共用）"""
        st = K.model_state(self.S.home, None, self.S.core)
        can = K.model_can_download(self.S.core, self.S.skill["version"])
        j = self.S.model_job
        return {"ok": st["ok"], "label": K.path_label(st["dir"]) if st["dir"] else "", "source": st["source"], "notes": st["notes"],
                "default": K.path_label(K.model_default(self.S.core)), "download": can, "job": j.public() if j else None,
                "configured": bool(str(K.tool_config(self.S.home).get("g2pw_model") or "").strip())}

    def model_args(self) -> list:
        """skill 的 model download 參數（TTSPROOF_MODEL_TEST＝測試用的本機來源，JSON：url、sha256、size、unpacked、free_bytes、timeout）"""
        args = ["model", "download", "--json"]
        t = os.environ.get("TTSPROOF_MODEL_TEST")
        if t:
            try:
                x = json.loads(t)
            except ValueError:
                x = {}
            for k in ("url", "sha256", "size", "unpacked", "free_bytes", "timeout"):
                if x.get(k) is not None:
                    args += ["--" + k.replace("_", "-"), str(x[k])]
        return args

    def model_get(self):
        return self.js(200, self.model_info())

    def model_post(self, op: str, data: dict):
        if op == "preview":
            return self.model_preview()
        if op == "download":
            return self.model_download()
        if op == "cancel":
            j = self.S.model_job
            if not j or j.state != "running":
                raise ApiError(409, "not_running", "沒有在下載")
            j.kill()
            return self.js(200, {"ok": True})
        if op == "pick":
            st, val = K.pick_folder("選 g2pW 模型資料夾（裡面有 g2pw.onnx、version 等檔的 G2PWModel）")
            if st == "ok":
                return self.model_use(val)
            return self.js(200, {"ok": False, "status": st, "message": val if st == "unavailable" else "沒有選資料夾"})
        if op == "use":
            p = data.get("path")
            if not isinstance(p, str) or not p.strip() or len(p) > 1000:
                raise ApiError(400, "invalid", "請貼上模型資料夾的路徑")
            return self.model_use(p.strip().strip('"'))
        raise ApiError(404, "not_found", "找不到")

    def model_use(self, path: str):
        """指定現有模型資料夾：必要檔都在才寫進本工具 config.json 的 g2pw_model（不複製、不改那個資料夾）"""
        p = Path(os.path.expanduser(path))
        if not p.is_absolute():
            raise ApiError(400, "invalid", "要是完整的資料夾路徑（從磁碟代號或 / 開始）")
        if not p.is_dir():
            raise ApiError(400, "not_dir", "找不到這個資料夾")
        miss = K.model_missing(p, self.S.core)
        if miss:
            if (p / "G2PWModel").is_dir() and not K.model_missing(p / "G2PWModel", self.S.core):
                p = p / "G2PWModel"            # 選到上一層（models/）：用裡面的 G2PWModel
            else:
                raise ApiError(400, "incomplete", "這個資料夾不是完整的 g2pW 模型（缺 %s）。要選解開後的 G2PWModel 資料夾。" % "、".join(miss))
        try:
            K.set_tool_config(self.S.home, "g2pw_model", str(p.resolve()))
        except OSError as ex:
            raise ApiError(500, "write", "寫不進本工具的設定（%s）" % type(ex).__name__) from None
        for d in list(self.S.docs.values()):
            d.cache.clear()
        info = self.model_info()
        return self.js(200, dict(info, saved=True, message="已設定：%s（寫進本工具的設定 g2pw_model）" % K.path_label(p)))

    def model_preview(self):
        can = K.model_can_download(self.S.core, self.S.skill["version"])
        if not can["ok"]:
            raise ApiError(409, "skill_old", can["why"])
        j = self.S.model_job
        if j and j.state == "running":
            return self.js(200, {"running": True, "job": j.public()})
        runner = K.SkillRunner(self.S.skill_dir, self.S.state_dir / "work")
        code, so, se = runner.run(self.model_args(), timeout=120)
        ev = None
        for ln in so.splitlines():
            try:
                x = json.loads(ln)
            except ValueError:
                continue
            if isinstance(x, dict) and x.get("event") in ("preview", "exists"):
                ev = x
        if code != 0 or not ev:
            err = next((ln[4:] for ln in so.splitlines() if ln.startswith("ERR ")), "") or (so + se).strip()[-300:]
            raise ApiError(409, "preview", "tts-polyphone 的 model download 預覽沒有成功：%s" % self.model_clean(err))
        if ev["event"] == "exists":
            for d in list(self.S.docs.values()):
                d.cache.clear()
            return self.js(200, {"exists": True, "dest": K.path_label(ev.get("dest")), "model": self.model_info()})
        self.S.model_preview_at = time.time()
        lic = ev.get("license") or {}
        return self.js(200, {"preview": {"source": ev.get("source"), "page": ev.get("page"), "license": lic.get("name"), "license_urls": lic.get("urls") or [],
                                         "license_note": lic.get("note"), "size": ev.get("size"), "unpacked": ev.get("unpacked"), "sha256": ev.get("sha256"),
                                         "dest": K.path_label(ev.get("dest")), "have": ev.get("have") or 0, "need": ev.get("need"), "free": ev.get("free"),
                                         "enough": bool(ev.get("enough")), "tokenizer": ev.get("tokenizer"), "test_source": bool(ev.get("test_source"))}})

    def model_clean(self, s: str) -> str:
        return path_cleaner([(self.S.home, "‹讀音校正›"), (self.S.skill_dir, "‹tts-polyphone›")])(s)

    def model_download(self):
        can = K.model_can_download(self.S.core, self.S.skill["version"])
        if not can["ok"]:
            raise ApiError(409, "skill_old", can["why"])
        with self.S.lock:
            j = self.S.model_job
            if j and j.state == "running":
                raise ApiError(409, "busy", "已經在下載了")
            t = self.S.model_preview_at
            if not t or time.time() - t > PREVIEW_TTL:
                raise ApiError(409, "need_preview", "先看過下載前的確認畫面（來源、授權、大小、位置），再按「開始下載」")
            self.S.model_preview_at = None
            runner = K.SkillRunner(self.S.skill_dir, self.S.state_dir / "work")
            job = ModelJob(runner.cmd(self.model_args() + ["--yes"]))
            job.clean = self.model_clean
            self.S.model_job = job
            with self.S.lock:
                self.S.jobs_running += 1
        threading.Thread(target=self.model_work, args=(job,), daemon=True).start()
        self.js(202, {"started": True, "job": job.public()})

    def model_work(self, job):
        cwd = self.S.state_dir / "work"
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        try:
            cwd.mkdir(parents=True, exist_ok=True)
            p = subprocess.Popen(job.cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1"), **kw)
            job.proc = p
            for raw in iter(p.stdout.readline, b""):
                job.feed(raw.decode("utf-8", "replace"))
            p.wait()
            job.proc = None
            job.finish(p.returncode)
        except Exception as ex:  # noqa: BLE001
            job.finish(None, "讀音校正內部錯誤（%s）" % type(ex).__name__)
        finally:
            for d in list(self.S.docs.values()):
                d.cache.clear()
            self.S.job_done()
            if job.state == "done":
                job.result = self.model_info()

    # ---- 教育部辭典（1.2.8）：下載（skill 的 moe download）、用自己下載的資料夾（--from）、狀態
    def moe_info(self) -> dict:
        """教育部索引現在的狀態（共用區；不看哪一份工作資料夾）、能不能從這裡下載、背景下載的進度、授權與審訂表的連結（取自 skill）"""
        core = self.S.core
        st = K.moe_state(core, None)
        can = K.moe_can_download(core, self.S.skill["version"])
        j = self.S.moe_job
        out = {"ok": st["ok"], "label": K.path_label(st["index"]) if st["ok"] else "", "versions": st["versions"], "built_at": st["built_at"],
               "review_in_index": st["review"], "download": can, "job": j.public() if j else None, "portal": None, "license": None, "review": None,
               "default": ""}
        if can["ok"]:
            try:
                with K.LOCK:
                    out.update(portal=core.MOE_HOME, license=dict(core.MOE_LICENSE), review=dict(core.MOE_REVIEW),
                               default=K.path_label(Path(core.moe_dir_default())), no_distribute=core.MOE_NO_DIST)
            except Exception:  # noqa: BLE001  —— 共用區設定錯
                pass
        return out

    def moe_doc(self, d: Doc, ws) -> dict:
        """一份工作資料夾看到的教育部辭典：detect 會用哪一份索引、這份能不能用 moe-strict、哪些影片可以重算"""
        st = K.moe_state(self.S.core, d.folder)
        avail = ws.moe_available()
        rc = ws.moe_recompute() if st["ok"] and not avail else {"stems": [], "other": []}    # 已經能用 moe-strict：不必再讀一次 detect
        j = self.S.moe_job
        return {"index": st["ok"], "label": K.path_label(st["index"]) if st["ok"] else "", "source": st["source"], "versions": st["versions"],
                "built_at": st["built_at"], "available": avail, "recompute": [x["stem"] for x in rc["stems"]], "other": rc["other"],
                "download": K.moe_can_download(self.S.core, self.S.skill["version"]), "job": j.public() if j else None}

    def moe_why(self, md: dict) -> str:
        if not md["index"]:
            return "沒有教育部資料，無法用嚴格模式（moe-strict）：" + K.MOE_HINT
        if md["recompute"]:
            return ("已有教育部索引（%s），但這份有 %d 支影片的 detect 是在那之前做的：按「教育部辭典…」→「用教育部索引重算…」"
                    "（沿用 g2pW 結果，幾秒就好），之後就能用 moe-strict。" % (md["label"], len(md["recompute"])))
        return ("已有教育部索引（%s），但這份的 detect 不是用它做的%s：用 tts-polyphone 的 detect --moe 重跑，或改用 common。"
                % (md["label"], "（%s）" % "、".join(md["other"]) if md["other"] else ""))

    def moe_get(self, q: dict):
        did = (q.get("doc") or [""])[0]
        out = self.moe_info()
        if did:
            if not ID_RE.match(did):
                raise ApiError(400, "invalid", "doc 格式不正確")
            d = self.doc_of(did)
            with d.lock:
                ws = self.workspace(d)
                out["doc"] = self.moe_doc(d, ws)
        return self.js(200, out)

    def moe_args(self) -> list:
        """skill 的 moe download 參數（TTSPROOF_MOE_TEST＝測試用的本機網站，JSON：base_url、free_bytes、timeout）"""
        args = ["moe", "download", "--json"]
        t = os.environ.get("TTSPROOF_MOE_TEST")
        if t:
            try:
                x = json.loads(t)
            except ValueError:
                x = {}
            for k in ("base_url", "free_bytes", "timeout"):
                if x.get(k) is not None:
                    args += ["--" + k.replace("_", "-"), str(x[k])]
        return args

    def moe_clean(self, s: str) -> str:
        pairs = [(self.S.home, "‹讀音校正›"), (self.S.skill_dir, "‹tts-polyphone›")]
        try:
            with K.LOCK:
                pairs.append((Path(self.S.core.moe_dir_default()), "‹共用區 moe›"))
        except Exception:  # noqa: BLE001
            pass
        return path_cleaner(pairs)(s)

    def moe_post(self, op: str, data: dict):
        if op == "preview":
            src = data.get("from")
            if src is not None and (not isinstance(src, str) or not src.strip() or len(src) > 1000):
                raise ApiError(400, "invalid", "請貼上放教育部辭典檔的資料夾路徑")
            return self.moe_preview(src.strip().strip('"') if src else None)
        if op == "download":
            return self.moe_download()
        if op == "cancel":
            j = self.S.moe_job
            if not j or j.state != "running":
                raise ApiError(409, "not_running", "沒有在下載")
            j.kill()
            return self.js(200, {"ok": True})
        if op == "pick":
            st, val = K.pick_folder("選放教育部辭典檔的資料夾（dict_revised_….zip、dict_concised_….zip 或解開後的 .xlsx）")
            if st == "ok":
                return self.moe_preview(val)
            return self.js(200, {"ok": False, "status": st, "message": val if st == "unavailable" else "沒有選資料夾"})
        raise ApiError(404, "not_found", "找不到")

    def moe_preview(self, src):
        can = K.moe_can_download(self.S.core, self.S.skill["version"])
        if not can["ok"]:
            raise ApiError(409, "skill_old", can["why"])
        j = self.S.moe_job
        if j and j.state == "running":
            return self.js(200, {"running": True, "job": j.public()})
        local = None
        if src:
            local = Path(os.path.expanduser(src))
            if not local.is_absolute():
                raise ApiError(400, "invalid", "要是完整的資料夾路徑（從磁碟代號或 / 開始）")
            if not local.is_dir():
                raise ApiError(400, "not_dir", "找不到這個資料夾")
        runner = K.SkillRunner(self.S.skill_dir, self.S.state_dir / "work")
        args = self.moe_args() + (["--from", str(local)] if local else [])
        try:
            code, so, se = runner.run(args, timeout=180)
        except subprocess.TimeoutExpired:
            raise ApiError(409, "preview", "讀教育部的下載頁太久沒有回應：檢查網路後再試一次") from None
        ev = None
        for ln in so.splitlines():
            try:
                x = json.loads(ln)
            except ValueError:
                continue
            if isinstance(x, dict) and x.get("event") in ("preview", "exists", "error"):
                ev = x
        if code != 0 or not ev or ev.get("event") == "error":
            err = (ev or {}).get("message") or next((ln[4:] for ln in so.splitlines() if ln.startswith("ERR ")), "") or (so + se).strip()[-300:]
            err = err[4:] if err.startswith("ERR ") else err
            raise ApiError(409, "preview", "教育部辭典的下載預覽沒有成功：%s" % self.moe_clean(err),
                           page=self.moe_info().get("portal"), local=bool(local))
        if ev["event"] == "exists":
            for d in list(self.S.docs.values()):
                d.cache.clear()
            return self.js(200, {"exists": True, "label": K.path_label(ev.get("index")), "versions": ev.get("versions"), "moe": self.moe_info()})
        self.S.moe_preview_at = time.time()
        self.S.moe_from = str(local) if local else None
        lab = K.path_label
        pv = {k: ev.get(k) for k in ("files", "size", "have", "need", "free", "enough", "license", "attribution", "review", "no_distribute",
                                     "replace", "build_only", "versions", "test_source", "local", "source", "pages")}
        pv["files"] = [dict(f, url=None if local else f.get("url")) for f in (pv["files"] or [])]   # 自己的資料夾：畫面不列本機路徑
        pv.update(dest=lab(ev.get("dest")), raw=lab(ev.get("raw")), index=lab(ev.get("index")), from_label=lab(local) if local else None)
        return self.js(200, {"preview": pv})

    def moe_download(self):
        can = K.moe_can_download(self.S.core, self.S.skill["version"])
        if not can["ok"]:
            raise ApiError(409, "skill_old", can["why"])
        with self.S.lock:
            j = self.S.moe_job
            if j and j.state == "running":
                raise ApiError(409, "busy", "已經在下載了")
            t = self.S.moe_preview_at
            if not t or time.time() - t > PREVIEW_TTL:
                raise ApiError(409, "need_preview", "先看過下載前的確認畫面（來源、授權、出處、大小、位置），再按「同意並下載」")
            self.S.moe_preview_at = None
            src, self.S.moe_from = self.S.moe_from, None
            runner = K.SkillRunner(self.S.skill_dir, self.S.state_dir / "work")
            job = MoeJob(runner.cmd(self.moe_args() + (["--from", src] if src else []) + ["--yes"]))
            job.clean = self.moe_clean
            self.S.moe_job = job
            self.S.jobs_running += 1
        threading.Thread(target=self.moe_work, args=(job,), daemon=True).start()
        self.js(202, {"started": True, "job": job.public()})

    def moe_work(self, job):
        cwd = self.S.state_dir / "work"
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        try:
            cwd.mkdir(parents=True, exist_ok=True)
            p = subprocess.Popen(job.cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1", NO_COLOR="1"), **kw)
            job.proc = p
            for raw in iter(p.stdout.readline, b""):
                job.feed(raw.decode("utf-8", "replace"))
            p.wait()
            job.proc = None
            job.finish(p.returncode)
        except Exception as ex:  # noqa: BLE001
            job.finish(None, "讀音校正內部錯誤（%s）" % type(ex).__name__)
        finally:
            for d in list(self.S.docs.values()):
                d.cache.clear()
            self.S.job_done()
            if job.state == "done":
                job.result = self.moe_info()

    # ---- Azure（1.2.0）：網頁輸入金鑰（只放 POST 本文）、檢查連線、更換、刪除；金鑰不進網址、記錄、設定檔、進度檔，也不回傳
    def azure_cred(self):
        """要用的金鑰：環境變數 → 只這次用 → 共用區 → Cred 或 None（不含在任何回應裡）"""
        az = K.azure_mod(self.S.core)
        if az is None:
            return None
        sess = self.S.azure_session
        try:
            with K.LOCK:
                if sess and not os.environ.get("AZURE_SPEECH_KEY"):
                    return az.Cred(sess.key, os.environ.get("AZURE_SPEECH_REGION") or sess.region, "session", sess.voice)
                return az.resolve(None, prompt=False, err=io.StringIO())
        except az.KeyStoreError:
            return None

    def azure_voice_list(self) -> list:
        az = K.azure_mod(self.S.core)
        if self.S.azure_voices:
            return self.S.azure_voices
        return list(az.BUILTIN_VOICES) if az else [{"name": v, "label": v.replace("zh-TW-", "").replace("Neural", ""), "gender": ""} for v in VOICES]

    def azure_info(self, auto=False, message=None) -> dict:
        """設定畫面要的狀態（不含金鑰、不含本機路徑）。auto＝打開 Azure 選項時：有金鑰而這次開工具還沒檢查過 → 檢查一次"""
        az = K.azure_mod(self.S.core)
        can = K.azure_can(self.S.core, self.S.skill["version"])
        if az is None:
            st = self.S.azure_state()
            return {"supported": False, "why": can["why"], "key_set": bool(st.get("available")), "source_label": st.get("how"),
                    "check": None, "voices": self.azure_voice_list(), "message": message}
        with K.LOCK:
            st = az.status()
        sess = self.S.azure_session
        src = "env" if st["env_key"] else ("session" if sess else st["source"])
        info = {"supported": True, "key_set": bool(src), "source": src, "source_label": az.STORE_LABEL.get(src, "未設定") if src else "未設定",
                "region": (os.environ.get("AZURE_SPEECH_REGION") or sess.region) if (sess and not st["env_key"]) else st["region"],
                "stored": st["stored"], "stored_label": az.STORE_LABEL.get(st["stored"], "") if st["stored"] else "",
                "stored_region": st["stored_region"], "env_key": st["env_key"], "env_region": st["env_region"], "session": bool(sess),
                "voice": st["voice"], "default_voice": az.DEFAULT_VOICE, "store_kind": st["store_kind"], "store_note": st["store_note"],
                "store_label": az.STORE_LABEL[st["store_kind"]], "encrypted": st["store_kind"] != "file", "migrate": st["migrate"],
                "error": self.model_clean(st["error"]) if st["error"] else None, "regions": list(az.REGIONS),
                "voices": self.azure_voice_list(), "check": self.S.azure_last, "message": message}
        if auto and info["key_set"] and not self.S.azure_checked:
            self.S.azure_checked = True
            info["check"] = self.azure_do_check()
        return info

    def azure_do_check(self, cred=None) -> dict:
        az = K.azure_mod(self.S.core)
        cred = cred or self.azure_cred()
        if cred is None:
            r = {"ok": False, "code": "no_key", "reason": "沒有可用的金鑰", "region": None, "source_label": "未設定"}
        else:
            r = az.check(cred, None, 15.0)
            if r["ok"] and r.get("voices"):
                self.S.azure_voices = r["voices"]
        res = {"ok": r["ok"], "code": r["code"], "reason": r["reason"], "region": r["region"], "source_label": r.get("source_label"),
               "at": K.now_iso(), "status": r.get("status")}
        self.S.azure_last = res
        return res

    def azure_post(self, op: str, data: dict):
        az = K.azure_mod(self.S.core)
        if az is None:
            raise ApiError(409, "skill_old", K.azure_can(self.S.core, self.S.skill["version"])["why"])
        if op == "check":
            self.S.azure_checked = True
            r = self.azure_do_check()
            return self.js(200, self.azure_info(message=("連線正常（區域 %s，來源：%s）" % (r["region"], r["source_label"])) if r["ok"] else
                                                       "檢查失敗：%s" % r["reason"]))
        if op == "forget":
            self.S.azure_session = None
            return self.js(200, self.azure_info(message="已清掉「只這次用」的金鑰"))
        if op == "remove":
            with K.LOCK:
                gone = az.remove_key()
            self.S.azure_last, self.S.azure_voices = None, None
            for d in list(self.S.docs.values()):
                d.cache.clear()
            return self.js(200, self.azure_info(message="已刪除共用區的 Azure 金鑰與設定" if gone else "共用區本來就沒有 Azure 金鑰"))
        if op == "migrate":
            try:
                with K.LOCK:
                    moved = az.migrate()
            except az.KeyStoreError as ex:
                raise ApiError(500, "store", str(ex)) from None
            return self.js(200, self.azure_info(message="已搬進 macOS 鑰匙圈，舊檔已刪" if moved else "不用搬"))
        # save：先檢查連線，通過才存（或只這次用）；不通過 → 舊的不動
        if set(data) - set(AZ_FIELDS):
            raise ApiError(400, "invalid", "設定 Azure 的欄位不正確")
        key = data.get("key")
        key = key.strip() if isinstance(key, str) else ""
        region = str(data.get("region") or "").strip().lower()
        voice = data.get("voice")
        voice = str(voice).strip() if isinstance(voice, str) else None
        mode = "session" if data.get("mode") == "session" else "save"
        try:
            if key and not az.valid_key(key):
                raise ApiError(400, "format", "金鑰格式不對：Azure Speech 的金鑰只有英文字母與數字（通常 32 或 84 個字），請重新貼上")
            if region and not az.valid_region(region):
                raise ApiError(400, "format", "區域格式不對：小寫英文字母與數字（例 eastasia、japaneast）")
            if voice and not az.valid_voice(voice):
                raise ApiError(400, "format", "聲音名稱格式不對")
            if mode == "session":
                if not key:
                    raise ApiError(400, "need_key", "「只這次用」要輸入金鑰")
                cred = az.Cred(key, region or az.DEFAULT_REGION, "session", voice or None)
                r = az.check(cred, None, 15.0)
                self.S.azure_checked = True
                if not r["ok"]:
                    self.S.azure_last = {"ok": False, "code": r["code"], "reason": r["reason"], "region": cred.region, "source_label": "只這次用（沒有存）",
                                         "at": K.now_iso(), "status": r.get("status")}
                    raise ApiError(422, r["code"] or "check", "檢查沒有通過，沒有使用這把金鑰：%s" % r["reason"], saved=False)
                self.S.azure_session = cred
                self.S.azure_voices = r.get("voices") or self.S.azure_voices
                self.S.azure_last = {"ok": True, "code": None, "reason": r["reason"], "region": cred.region, "source_label": "只這次用",
                                     "at": K.now_iso(), "status": r.get("status")}
                msg = "只這次用：金鑰只在讀音校正的記憶體裡，關掉工具就沒有（沒有寫任何檔）"
            else:
                with K.LOCK:
                    r = az.update(key or None, region or None, voice if voice is not None else None, None, True, 15.0)
                self.S.azure_checked = True
                chk = r.get("check") or {}
                if not r["ok"]:
                    if r["code"] in ("format", "no_key", "store"):
                        raise ApiError(400, r["code"], r["reason"])
                    self.S.azure_last = {"ok": False, "code": r["code"], "reason": r["reason"], "region": r.get("region"), "source_label": "新輸入的（沒有存）",
                                         "at": K.now_iso(), "status": chk.get("status")}
                    raise ApiError(422, r["code"] or "check", "檢查沒有通過，沒有儲存（原本存的金鑰沒有動）：%s" % r["reason"], saved=False)
                self.S.azure_session = None          # 存好了：改用共用區的
                self.S.azure_voices = chk.get("voices") or self.S.azure_voices
                self.S.azure_last = {"ok": True, "code": None, "reason": chk.get("reason") or "連線正常", "region": r["region"],
                                     "source_label": r["store_label"], "at": K.now_iso(), "status": chk.get("status")}
                msg = "已儲存（來源：%s）" % r["store_label"]
                if os.environ.get("AZURE_SPEECH_KEY"):
                    msg += "。注意：目前用的是環境變數 AZURE_SPEECH_KEY，網頁存的值會被環境變數蓋過；要先移除環境變數才會生效"
        finally:
            key = None
        for d in list(self.S.docs.values()):
            d.cache.clear()
        return self.js(200, dict(self.azure_info(message=msg), saved=mode == "save"))

    # ---- 寫入
    def doc_post(self, did: str, op: str, data: dict):
        d = self.doc_of(did)
        if op not in ("session", "settings", "synth", "import", "undo", "prepare", "fix", "rate", "cancel", "jobseen", "moe"):
            raise ApiError(404, "not_found", "找不到")
        if op == "cancel":
            j = d.job
            if not j or j.state != "running":
                raise ApiError(409, "not_running", "沒有在跑的工作")
            j.user_cancel = True
            j.kill()
            return self.js(200, {"ok": True})
        with d.lock:
            ws = self.workspace(d)
            sess, _ = load_session(d, ws)
            if op in ("session", "settings", "import") and not data.get("dry_run"):
                try:
                    base = int(data.get("base_rev", -1))
                except (TypeError, ValueError):
                    base = -1
                if base != sess["rev"]:
                    raise ApiError(409, "rev", "這份在別的分頁存過更新的進度，這個分頁的修改沒有存；請重新整理", rev=sess["rev"])
            return getattr(self, "op_" + op)(d, ws, sess, data)

    def save(self, d: Doc, sess: dict, items=None, bump=True):
        sess.update(rev=sess["rev"] + (1 if bump else 0), saved_at=K.now_iso(), tool_version=K.TOOL_VERSION)
        try:
            write_json(d.session_path(), sess)
        except OSError as ex:
            raise ApiError(500, "write", "寫不進進度檔（%s）" % type(ex).__name__) from None
        pg = progress(items, sess) if items is not None else None
        self.S.touch_recent(d, pg, sess["saved_at"])
        return pg

    def items_of(self, d: Doc, ws, sess) -> list:
        std = self.standard_of(ws, sess)
        if std == "moe-strict" and not ws.moe_available():
            std = "common"
        return self.built(d, ws, std)["items"]

    def op_session(self, d: Doc, ws, sess: dict, data: dict):
        core = self.S.core
        decs = data.get("decisions")
        if not isinstance(decs, dict):
            raise ApiError(400, "invalid", "decisions 要是物件")
        clean = {}
        for iid, x in decs.items():
            if not isinstance(iid, str) or len(iid) > 200 or not isinstance(x, dict):
                raise ApiError(400, "invalid", "決定的格式不正確")
            st = x.get("state")
            if st not in STATES:
                continue
            rd = x.get("reading") or ""
            if rd and core.norm_syl(rd) is None:
                raise ApiError(400, "invalid", "「%s」不是一個合法的注音音節" % rd)
            if st == "confirmed" and not rd:
                raise ApiError(400, "invalid", "確認要先選一個讀音")
            repl = str(x.get("repl") or "")[:1]
            clean[iid] = {"state": st, "reading": core.norm_syl(rd) if rd else "", "repl": repl,
                          "note": str(x.get("note") or "")[:500], "at": x.get("at") or K.now_iso()}
        items = self.items_of(d, ws, sess)
        sess["decisions"] = clean
        b = self.built(d, ws, "common")
        sess["sources"] = {s["stem"]: s["sha"] for s in b["scripts"]}
        pg = progress(items, sess)
        if data.get("manual_save"):
            log_op(sess, "儲存（手動）", "已處理 %d／%d" % (pg["done"], pg["total"]))
        elif data.get("reason"):
            log_op(sess, "儲存（%s）" % str(data["reason"])[:20])
        pg = self.save(d, sess, items)
        self.js(200, {"rev": sess["rev"], "saved_at": sess["saved_at"], "progress": pg})

    def op_settings(self, d: Doc, ws, sess: dict, data: dict):
        if "standard" in data:
            std = data["standard"]
            if std not in self.S.core.STANDARDS:
                raise ApiError(400, "invalid", "讀音標準要是 common 或 moe-strict")
            try:
                self.built(d, ws, std)          # 沒有教育部資料 → 409，不改設定
            except ApiError as ex:
                if ex.payload.get("error") != "no_moe":
                    raise
                md = self.moe_doc(d, ws)        # 1.2.8：409 帶上教育部辭典的狀態，畫面接著提供「下載教育部辭典…」或「用教育部索引重算…」
                raise ApiError(409, "no_moe", self.moe_why(md), moe=md) from None
            if std != self.standard_of(ws, sess):
                log_op(sess, "切換讀音標準", "%s → %s（已確認的決定不變）" % (self.standard_of(ws, sess), std))
            sess["standard"] = std
        eng = dict(sess.get("engine") or {})
        if "engine" in data:
            if data["engine"] not in ("edge-tts", "azure"):
                raise ApiError(400, "invalid", "引擎要是 edge-tts 或 azure")
            eng["name"] = data["engine"]
        if "voice" in data:
            if data["voice"] not in VOICES:
                raise ApiError(400, "invalid", "聲音要是 %s" % "、".join(VOICES))
            eng["voice"] = data["voice"]
        if "rate" in data:
            if not RATE_RE.match(str(data["rate"])):
                raise ApiError(400, "invalid", "語速要寫成 +0%、-5% 這樣")
            eng["rate"] = data["rate"]
        sess["engine"] = eng
        self.save(d, sess)
        self.js(200, {"rev": sess["rev"], "saved_at": sess["saved_at"], "standard": sess["standard"], "engine": eng})

    def find_item(self, d, ws, sess, iid) -> dict:
        it = next((x for x in self.items_of(d, ws, sess) if x["id"] == iid), None)
        if not it:
            raise ApiError(404, "no_item", "找不到這一處（稿件或校對結果可能改過，請重新整理）")
        return it

    @staticmethod
    def cue_file(d: Doc, cs: dict) -> Path:
        h = hashlib.sha1(json.dumps(["edge-cue", cs["voice"], cs["rate"], cs["text"]], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
        return d.dir / "audio" / ("cue-%s.mp3" % h)

    def op_synth(self, d: Doc, ws, sess: dict, data: dict):
        """單句重合成（或產生某個讀音的參考音）。只在使用者按下時才連 TTS 服務；送出的就是回傳的 text。
        purpose＝cue（1.2.3）：這句在字幕裡和別的句子同一條、沒有可靠的單句時間 → 用 verify 的聲音、語速合成整條字幕（已套詞表），
        和「稿件音檔的這一條字幕」比對；不改進度。"""
        core = self.S.core
        it = self.find_item(d, ws, sess, str(data.get("item", "")))
        if data.get("purpose") == "cue":
            cs = it["audio"].get("cue_synth")
            if not cs:
                raise ApiError(400, "invalid", "這一處不需要合成整條字幕")
            out = Path(cs["path"]) if cs.get("path") else self.cue_file(d, cs)
            if not out.is_file():
                ok, msg = K.synth_edge(cs["text"], cs["voice"], cs["rate"], out)
                if not ok:
                    raise ApiError(502, "synth", msg)
            return self.js(200, {"key": d.register(str(out)), "text": cs["text"], "engine": "edge-tts", "voice": cs["voice"], "rate": cs["rate"],
                                 "purpose": "cue"})
        rd = core.norm_syl(str(data.get("reading") or ""))
        if rd is None:
            raise ApiError(400, "invalid", "請先選一個讀音")
        repl = str(data.get("repl") or "")
        if len(repl) > 1:
            raise ApiError(400, "invalid", "替換字要剛好一個字")
        eng = dict(sess.get("engine") or {}, **({"name": data["engine"]} if data.get("engine") in ("edge-tts", "azure") else {}))
        name, voice, rate = eng.get("name", "edge-tts"), eng.get("voice", ws.voice), eng.get("rate", ws.rate)
        purpose = "ref" if data.get("purpose") == "ref" else "synth"
        adir = d.dir / "audio"
        if name == "azure":
            az = self.S.azure_state()
            if not az.get("available"):
                raise ApiError(409, "no_azure", "Azure 金鑰還沒設定：按「設定 Azure…」輸入金鑰與區域（或在自己的終端機執行 tts-polyphone 的 set-azure-key；不要把金鑰貼進對話）。")
            readings = ws.azure_readings(it, rd)
            dry = bool(az.get("dry_run"))
            h = hashlib.sha1(json.dumps(["azure", voice, it["sentence"], readings], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
            out = adir / ("%s.wav" % h)
            if not dry and K.azure_mod(self.S.core) is not None:
                if not out.is_file():
                    cred = self.azure_cred()
                    if cred is None:
                        raise ApiError(409, "no_azure", "Azure 金鑰還沒設定：按「設定 Azure…」輸入金鑰與區域")
                    ok, msg, ssml = K.synth_azure_mod(self.S.core, it["sentence"].strip(), readings, voice, cred, out)
                    if not ok:
                        raise ApiError(502, "synth", msg, ssml=ssml)
            elif dry or not out.is_file():
                ok, msg, ssml = K.synth_azure(self.S.skill_dir, it["sentence"].strip(), readings, voice, self.S.state_dir / "work" / ("az-" + h), out, dry)
                if not ok:
                    raise ApiError(502, "synth", msg, ssml=ssml)
                if dry:
                    return self.js(200, {"dry_run": True, "ssml": ssml, "text": it["sentence"].strip(), "engine": "azure", "voice": voice})
            sent = it["sentence"].strip()
        else:
            text = ws.synth_text(it, rd, repl)
            h = hashlib.sha1(json.dumps(["edge", voice, rate, text], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
            out = adir / ("%s.mp3" % h)
            if not out.is_file():
                ok, msg = K.synth_edge(text, voice, rate, out)
                if not ok:
                    raise ApiError(502, "synth", msg)
            sent = text
        rec = {"engine": name, "voice": voice, "rate": rate, "reading": rd, "repl": repl, "text": sent, "file": out.name, "at": K.now_iso()}
        if purpose == "synth":
            sess.setdefault("synth", {})[it["id"]] = rec
            log_op(sess, "單句重合成", "%s %s（%s）" % (it["id"], rd, name))
            self.save(d, sess)
        self.js(200, dict({k: v for k, v in rec.items() if k != "file"}, key=d.register(out), rev=sess["rev"], purpose=purpose))

    def op_import(self, d: Doc, ws, sess: dict, data: dict):
        std = self.standard_of(ws, sess)
        items = {x["id"]: x for x in self.items_of(d, ws, sess)}
        eng = sess.get("engine") or {}
        engine = "%s:%s" % (eng.get("name", "edge-tts"), eng.get("voice", ws.voice))
        rows = data.get("rows")
        if rows is None:      # 預設的列：每個已確認的地方一列
            rows = []
            for iid, dec in sess.get("decisions", {}).items():
                if dec.get("state") == "confirmed" and dec.get("reading") and iid in items:
                    syn = (sess.get("synth") or {}).get(iid) or {}
                    rows.append(ws.learn_row(items[iid], dec, "%s:%s" % (syn["engine"], syn["voice"]) if syn else engine))
        if not isinstance(rows, list) or len(rows) > 500:
            raise ApiError(400, "invalid", "rows 格式不正確")
        clean = []
        for r in rows:
            if not isinstance(r, dict):
                raise ApiError(400, "invalid", "rows 格式不正確")
            clean.append({"id": str(r.get("id", ""))[:200], "src": str(r.get("src", ""))[:40], "dst": str(r.get("dst") or "")[:40],
                          "reading": str(r.get("reading", ""))[:200], "ctx": str(r.get("ctx") or "-")[:200],
                          "engine": str(r.get("engine") or engine)[:80], "example": str(r.get("example", ""))[:300],
                          "local": bool(r.get("local")), "target": "learned" if r.get("target") == "learned" else "custom",
                          "on_conflict": "replace" if r.get("on_conflict") == "replace" else "keep", "skip": bool(r.get("skip"))})
        plan = ws.plan(clean, std)
        if data.get("dry_run"):
            files = {n: str(p) for n, p in ws.shared_files().items()}
            return self.js(200, {"rows": plan, "files": {n: os.path.basename(p) for n, p in files.items()}, "standard": std})
        bad = [r for r in plan if r["error"] and not r["skip"]]
        if bad:
            raise ApiError(400, "invalid", "有 %d 列格式不對，沒有寫入任何檔：%s" % (len(bad), bad[0]["error"]), rows=plan)
        if not any(not r["skip"] for r in plan):
            raise ApiError(400, "empty", "沒有勾選要匯入的列")
        bdir = d.dir / "backups" / K.stamp()
        k = 2
        while bdir.exists():       # 同一秒內匯入兩次：不能蓋掉上一次的備份（否則「復原」回不到原狀）
            bdir = d.dir / "backups" / ("%s-%d" % (K.stamp(), k))
            k += 1
        todo = sum(1 for r in clean if not r["skip"])
        d.importing = {"done": 0, "total": todo, "phase": "write"}

        def on_row(i):
            d.importing = {"done": i, "total": todo, "phase": "write"}
        try:
            rec = ws.apply_import(clean, std, bdir, on_row)
        except (OSError, subprocess.SubprocessError) as ex:     # 1.2.6：寫不進去要寫原因與下一步，不只「內部錯誤」
            what = "learn 指令逾時" if isinstance(ex, subprocess.TimeoutExpired) else "%s%s" % (type(ex).__name__, "：" + ex.strerror if getattr(ex, "strerror", None) else "")
            d.importing = None
            raise ApiError(500, "import_failed", "寫進共用區的詞表沒有完成（%s）。寫入前的兩份詞表已備份在讀音校正的資料夾；"
                                                 "可能是詞表檔被其他程式開著、或共用區不能寫入：排除後再按「確定寫入」。" % what) from None
        rec.update(at=K.now_iso(), standard=std, target=sorted({r["target"] for r in clean if not r["skip"]}))
        # 1.2.7：「現在採用」每個原詞只查一次、最多 4 個同時查（唯讀）；1.2.6 每列各查一次，148 列約 20 秒
        words = sorted({x["src"] for x in rec["results"] if x["status"] in ("custom", "learned", "same")})
        d.importing = {"done": todo, "total": todo, "phase": "layers"}
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=4) as pool:
                lay = dict(zip(words, pool.map(ws.layers_of, words)))
        finally:
            d.importing = None
        for x in rec["results"]:
            if x["status"] in ("custom", "learned", "same"):
                x["layers"] = lay.get(x["src"], "")
        sess.setdefault("imports", []).append(rec)
        n = {k: sum(1 for x in rec["results"] if x["status"] == k) for k in ("custom", "learned", "same", "kept", "error", "skipped")}
        log_op(sess, "匯入詞表", "自訂詞彙表 %d、累積詞表 %d、相同 %d、保留既有 %d、失敗 %d" % (n["custom"], n["learned"], n["same"], n["kept"], n["error"]))
        d.cache.clear()
        self.save(d, sess)
        self.js(200 if not n["error"] else 207, {"results": rec["results"], "counts": n, "rev": sess["rev"], "saved_at": sess["saved_at"]})

    def op_jobseen(self, d: Doc, ws, sess: dict, data: dict):
        """1.2.7：使用者看過最後一次工作的結果 → 首頁與頂端不再顯示「已完成〔看結果〕」（不改 rev）"""
        lj = sess.get("last_job")
        if lj and not lj.get("seen"):
            lj["seen"] = True
            self.save(d, sess, bump=False)
            self.S.touch_recent(d, None, sess["saved_at"], last_job=False)
        self.js(200, {"ok": True, "rev": sess["rev"]})

    def op_undo(self, d: Doc, ws, sess: dict, data: dict):
        if not sess.get("imports"):
            raise ApiError(400, "none", "沒有可以復原的匯入")
        rec = sess["imports"][-1]
        res = ws.undo_import(rec, bool(data.get("dry_run")))
        if not res["ok"]:
            raise ApiError(409, "modified", res["message"])
        if data.get("dry_run"):
            return self.js(200, res)
        sess["imports"].pop()
        log_op(sess, "復原上次匯入", "用匯入前的備份還原")
        d.cache.clear()
        self.save(d, sess)
        self.js(200, {"ok": True, "rev": sess["rev"], "saved_at": sess["saved_at"]})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="讀音校正的本機服務（由啟動器在背景執行）")
    ap.add_argument("--home", help="本工具的資料夾（預設 TTS_POLYPHONE_PROOFREAD_HOME 或系統預設位置）")
    ap.add_argument("--idle", type=int, help="（測試用）覆寫閒置結束秒數")
    ap.add_argument("--login-ttl", type=int, default=LOGIN_TTL, help="（測試用）登入連結有效秒數")
    a = ap.parse_args(argv)
    home = Path(a.home) if a.home else K.tool_home()
    res = K.check(home)
    if not res["ok"]:
        return 2
    idle = a.idle if a.idle else server_config(home)["idle_seconds"]
    S = State(home, res, idle, a.login_ttl)
    Handler.S = S
    import platform

    def on_run(cmd, code, ms, out, err):     # 每個 skill 指令（預覽、檢查、匯入詞表…）：子指令與參數名、exit、耗時、stderr 尾端
        bad = [ln for ln in (out + "\n" + err).splitlines() if ln.startswith(("ERR", "WARN", "Traceback", "  File")) or "Error" in ln]
        S.diag.log("skill", cmd=cmd_style(cmd), exit=code, ms=ms, text="\n".join(bad[-6:])[-600:], detail=(err or out)[-1500:])
    K.SkillRunner.on_run = on_run
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    S.port = httpd.server_address[1]
    inst = S.state_dir / "instance.json"
    write_json(inst, {"pid": os.getpid(), "port": S.port, "secret": S.secret, "version": K.TOOL_VERSION, "started_at": K.now_iso()})
    S.diag.log("service-start", version=K.TOOL_VERSION, skill_version=res.get("version"), pid=os.getpid(), idle=idle,
               python=platform.python_version(), os=platform.platform(), detail_log=S.diag.detail)

    def watch():
        prev = time.time()
        while True:
            time.sleep(0.5)
            now = time.time()
            if now - prev > SLEEP_GAP:              # 剛從睡眠（或程序暫停）回來：重新倒數，分頁的長連線斷了也來得及重新連上
                S.touch()
            prev = now
            if S.closing:
                for d in list(S.docs.values()):      # 關閉時結束還在跑的背景工作（不留下子行程）
                    if d.job and d.job.state == "running":
                        d.job.kill()
                if S.model_job and S.model_job.state == "running":   # 模型下載：已下載的部分留著，下次再按會續傳
                    S.model_job.kill()
                if S.moe_job and S.moe_job.state == "running":       # 教育部辭典下載（1.2.8）：同上
                    S.moe_job.kill()
                if time.time() - S.closing > 1.5:
                    break
            elif S.idle_due(now):      # 1.2.4：沒有任何分頁連著、沒有背景工作，倒數也到了（見檔頭〈什麼時候結束〉）
                with S.lock:
                    if S.idle_due(time.time()):
                        S.closing = time.time()     # 之後的交接回 503：啟動器等這個服務結束再啟動新的
                        S.close_reason = "idle"         # 分頁全關、沒有背景工作，閒置到時間
        httpd.shutdown()
    threading.Thread(target=watch, daemon=True).start()
    try:
        httpd.serve_forever(poll_interval=0.25)
    except BaseException as ex:
        S.close_reason = "error:" + type(ex).__name__
        S.diag.exc("service", ex)
        raise
    finally:
        S.diag.log("service-stop", reason=S.close_reason or "-", uptime_s=round(time.time() - S.started), tabs=len(S.live), jobs=S.jobs_running)
        httpd.server_close()
        try:
            if read_json(inst).get("pid") == os.getpid():
                inst.unlink()
        except (OSError, ValueError, AttributeError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
