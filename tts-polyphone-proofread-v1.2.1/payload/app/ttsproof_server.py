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
- 原文稿、字幕、音檔、影片只讀；進度、單句合成的音檔、匯入前的備份都寫在 <home>/state/docs/<id>/。詞表只在按「匯入詞表」時經 skill 的 learn 寫進共用區。
- 影片＋字幕（1.1.0）：按「匯入並檢查」時在背景依序執行 skill 的 media import → detect → （選 L1 時）media voice → media verify；
  按「輸出」時先執行 media fix --dry-run 給使用者看預覽，按「確定執行」才在背景執行 media fix（A 修正稿、C 整支重配音）。
  這些指令照 skill 的規則只寫 <資料夾>/.tts-polyphone/ 與 <資料夾>/fixed/（只新增、不覆蓋）；原影片、原字幕不動。
- 只有按「重合成」「產生參考音」，或匯入並檢查選 L1（比對原聲音）、輸出 C 時才連 TTS 服務；其他時候不外連。
- Azure（1.2.0，要 skill 1.2.0）：「設定 Azure」在網頁裡輸入金鑰與區域——金鑰只放在 POST 本文（/api/azure/save），先做一次連線檢查，
  通過才交給 skill 的 azure_tts 存進共用區（Windows DPAPI／macOS 鑰匙圈／Linux 權限 600 的檔）；不進網址、不進 server.log、
  不寫進本工具的 config.json 或進度檔、不回傳給瀏覽器。「只這次用」只放在這個服務的記憶體裡（關掉就沒有），C 執行時經 stdin 交給子行程。
  已有金鑰（含 set-azure-key 存的 DPAPI 檔）時顯示「已設定（區域、來源）」與更換／刪除／檢查連線；打開 Azure 選項時自動檢查一次（每次開工具最多一次）。
- 最後一個請求之後超過 idle_seconds（<home>/config.json，預設 180）就結束（背景工作還在跑時不結束）。server.log 只記「時間 方法 路徑 狀態碼」。

測試用的環境變數（使用者不需要）：TTSPROOF_AZURE_DRYRUN=1 Azure 一律只產 SSML、不連網（也當成有金鑰）；
TTSPROOF_MODEL_TEST（JSON：url、sha256、size、unpacked、free_bytes、timeout）model download 改用本機的測試來源（skill 只接受 127.0.0.1／localhost）；
TTSPROOF_PICK_FOLDER 不開「選資料夾」視窗，直接當成選了這個路徑（空字串＝取消）。
（Azure 的端點可用 skill 的 TTS_POLYPHONE_AZURE_ENDPOINT 指到本機假伺服器；那是 skill 的測試變數，子行程照樣繼承。）
"""
import argparse
import collections
import io
import hashlib
import hmac
import json
import os
import re
import secrets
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
FIX_EXIT = {0: "完成", 1: "完成但有要注意的地方（見下方訊息：例如自驗有唸錯、新字幕 check 有命中、有段放不下）", 2: "沒有完成（用法或資料錯，見下方訊息）",
            3: "沒有完成：Azure 回報錯誤（見下方訊息）；已完成的段在快取裡，按「接著做」不會重送", 5: "沒有完成：找不到 Azure 金鑰（按「設定 Azure」）"}
PROGRESS_RE = re.compile(r"^PROGRESS azure (\d+)/(\d+) ?(.*)$")
AZ_FIELDS = ("key", "region", "voice", "mode")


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
                    "can_cancel": self.state == "running" and self.kind == "fix"}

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


def server_config(home: Path) -> dict:
    v = K.tool_config(home).get("idle_seconds")
    ok = isinstance(v, int) and not isinstance(v, bool) and IDLE_MIN <= v <= IDLE_MAX
    return {"idle_seconds": v if ok else DEFAULT_IDLE}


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

    def doc_id(self, folder: Path) -> str:
        return hashlib.sha256(str(folder.resolve()).lower().encode("utf-8")).hexdigest()[:12]

    def recent(self) -> list:
        try:
            rs = read_json(self.state_dir / "recent.json")
            return [r for r in rs if isinstance(r, dict) and ID_RE.match(str(r.get("id", "")))]
        except (OSError, ValueError, TypeError):
            return []

    def touch_recent(self, d: Doc, progress=None, saved_at=None):
        with self.lock:
            rs = self.recent()
            old = next((r for r in rs if r["id"] == d.id), {})
            rest = [r for r in rs if r["id"] != d.id]
            rest.insert(0, {"id": d.id, "dir": str(d.folder), "name": d.folder.name, "opened_at": K.now_iso(),
                            "saved_at": saved_at or old.get("saved_at"), "progress": progress or old.get("progress")})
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
        self.S.log_line(self.command, urlsplit(self.path).path, getattr(code, "value", code))

    def log_message(self, fmt, *args):
        pass

    def headers_common(self):
        self.send_header("Content-Security-Policy", CSP)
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
                "<link rel=\"stylesheet\" href=\"/static/app.css\"><body class=\"plain\"><main class=\"plain-box\">"
                "<h1>%s</h1><p>%s</p></main></body></html>" % (title, TOOL_NAME, title, msg)).encode("utf-8")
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
        self.S.last = time.time()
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
        if u.path == "/api/docs":
            return self.guard(self.api_docs)
        if u.path == "/api/model":
            return self.guard(self.model_get)
        if u.path == "/api/azure":
            return self.guard(lambda: self.js(200, self.azure_info(auto=parse_qs(u.query).get("auto") == ["1"])))
        m = DOC_RE.match(u.path)
        if m:
            return self.guard(lambda: self.doc_get(m.group(1), m.group(2), m.group(3)))
        return self.send(404, b'{"error":"not_found"}')

    def do_POST(self):
        self.S.last = time.time()
        if not self.host_ok():
            return self.send(403, b'{"error":"host"}')
        u = urlsplit(self.path)
        if u.path == "/api/handoff":
            return self.guard(self.handoff)
        if not (self.cookie_ok() and self.origin_ok() and self.site_ok() and self.headers.get("X-TPP") == "1"):
            self.close_connection = True
            return self.send(403, b'{"error":"auth"}')

        def run():
            data = self.read_body()
            if u.path == "/api/ping":
                return self.js(200, {"ok": True, "closing": bool(self.S.closing)})
            m = re.fullmatch(r"/api/docs/([0-9a-f]{12})/reopen", u.path)
            if m:
                return self.reopen(m.group(1))
            m = re.fullmatch(r"/api/model/(preview|download|cancel|pick|use)", u.path)
            if m:
                return self.model_post(m.group(1), data)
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

    def guard(self, fn):
        try:
            return fn()
        except ApiError as ex:
            return self.js(ex.code, ex.payload)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as ex:  # noqa: BLE001
            return self.js(500, {"error": "internal", "message": "讀音校正內部錯誤（%s）" % type(ex).__name__})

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
        if data.get("shutdown"):
            self.S.closing = self.S.closing or time.time()
            return self.js(200, {"closing": True})
        if self.S.closing:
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

    # ---- 首頁
    def api_docs(self):
        with self.S.lock:
            opened = [{"id": k, "name": v.folder.name} for k, v in self.S.docs.items()]
        recent = [{"id": r["id"], "name": r.get("name"), "opened_at": r.get("opened_at"), "saved_at": r.get("saved_at"),
                   "progress": r.get("progress"), "open": r["id"] in self.S.docs} for r in self.S.recent()]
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
        return K.Workspace(self.S.core, self.S.skill_dir, d.folder, d.dir)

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
        try:
            b = self.built(d, ws, std)
        except ApiError as ex:
            if ex.payload.get("error") != "no_moe" or std == "common":
                raise
            problems.append(ex.payload["message"] + "（這次先用 common 顯示）")
            std = "common"
            b = self.built(d, ws, std)
        items = []
        for it in b["items"]:
            it = json.loads(json.dumps(it, ensure_ascii=False))
            a = it.pop("audio")
            it["audio"] = {"sentence": d.register(a["sentence"]), "c_segment": d.register(a.get("c_segment")),
                           "segment": dict(a["segment"], key=d.register(a["segment"]["path"]), path=None) if a["segment"] else None,
                           "refs": {rd: {"key": d.register(v["path"]), "char": v["char"]} for rd, v in a["refs"].items()}}
            if it["audio"]["segment"]:
                it["audio"]["segment"].pop("path")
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
                "standard": std, "moe_available": ws.moe_available(), "scripts": b["scripts"], "items": items,
                "problems": b["problems"] + problems, "notice": notice, "changed": changed,
                "engine": {"name": eng.get("name", "edge-tts"), "voice": eng.get("voice", ws.voice), "rate": eng.get("rate", ws.rate)},
                "voices": list(VOICES), "engines": {"edge-tts": {"available": bool(edge), "hint": None if edge else K.EDGE_HINT},
                                                    "azure": self.S.azure_state()},
                "session": {"rev": sess["rev"], "saved_at": sess.get("saved_at"), "created_at": sess.get("created_at"),
                            "decisions": sess.get("decisions", {}), "synth": synth},
                "progress": progress(items, sess),
                "imports": [{"at": x.get("at"), "rows": len(x.get("results") or []), "target": x.get("target")} for x in sess.get("imports", [])],
                "media": self.media_of(d, ws), "job": d.job.public() if d.job else None}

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
               "imports": [], "caps": caps, "voices": list(VOICES), "problems": info["problems"]}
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
                "plan": plan, "fixed": K.fixed_outputs(d.folder, s["stem"]),
                "c_report": {"voice": (cm.get("voice") or {}).get("voice"), "rate": (cm.get("voice") or {}).get("rate"),
                             "uncalibrated": cm.get("uncalibrated"), "rows": (cm.get("counts") or {}).get("C")} if cm else None})
        return out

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
            cmds = [run.cmd(wd + ["detect"] + [txt[x] for x in need_detect] + ["--out", comb, "--moe", "none", "--model", model], K.PKG_DETECT)]
            cmds += [run.cmd(wd + ["detect", txt[x], "--out", root / x / "report" / "detect.tsv", "--moe", "none", "--g2pw-from", comb])
                     for x in need_detect]
            steps.append({"label": "偵測破音字 %d 支（detect：g2pW，用 uv 的臨時套件；第一次會下載套件）" % len(need_detect), "cmds": cmds})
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
        return {"stem": stem, "mode": mode, "engine": engine, "voice": voice if mode == "c" else "",
                "no_extend": bool(data.get("no_extend")) and mode == "c", "narration_only": bool(data.get("narration_only")) and mode == "c"}

    def fix_args(self, ws, o: dict, mpath, dry: bool) -> list:
        a = ["--workdir", ws.info["workdir"], "media", "fix", mpath, "--mode", o["mode"], "--engine", o["engine"]]
        if o["voice"]:
            a += ["--voice", o["voice"]]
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
        key = json.dumps(o, sort_keys=True)
        if o["mode"] == "c" and not caps["ffmpeg"]["ok"]:
            raise ApiError(409, "no_ffmpeg", caps["ffmpeg"]["hint"])
        if o["mode"] == "a" and not caps["ffmpeg"]["ok"] and s["media"]["has_video"]:
            raise ApiError(409, "no_ffmpeg", A_NOFF + caps["ffmpeg"]["hint"])
        if data.get("dry_run"):
            pj = s["media"]["dir"] / (o["stem"] + ".fix-preview.json")
            t0 = time.time()
            code, so, se = ws.runner.run(self.fix_args(ws, o, s["media"]["path"], True), timeout=300)
            pv = s["media"]["dir"] / (o["stem"] + ".fix-preview.md")
            ps = s["media"]["dir"] / (o["stem"] + ".fix-preview.ssml")
            text = K.read_text(pv) if code == 0 and pv.is_file() else ""
            ssml = K.read_text(ps) if code == 0 and o["engine"] == "azure" and ps.is_file() else ""
            est = None
            try:
                if code == 0 and pj.is_file() and pj.stat().st_mtime >= t0 - 2:    # skill 1.2.0 才有（舊 skill 沒有這個檔）
                    est = (read_json(pj) or {}).get("azure")
            except (OSError, ValueError):
                est = None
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
                                                             "plan", "pace", "min_seconds", "free_note")}   # 後四個：skill 1.2.1 起才有
            return self.js(200, {"ok": code == 0, "exit": code, "preview": cl(text), "ssml": ssml, "stdout": cl((so + se).strip()[-3000:]),
                                 "can_run": can and code == 0, "why": why, "options": o, "azure": est})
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
                 "C 整支重配音（%s %s%s%s）" % (eng, o["voice"] or ("設定的預設聲音" if o["engine"] == "azure" else "比對到的原聲音或預設"),
                                             "、不准延長畫面" if o["no_extend"] else "", "、只輸出新旁白" if o["narration_only"] else ""))
        cmd = ws.runner.cmd(self.fix_args(ws, o, s["media"]["path"], False) + extra, K.PKG_AUDIO if o["mode"] == "c" else None)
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
        return {"stem": o["stem"], "mode": o["mode"], "engine": o["engine"], "new_files": new, "meaning": FIX_EXIT.get(j.exit, "exit %s" % j.exit),
                "summary": ok_line, "azure": az_line[len("AZURE "):] if az_line else "", "resume": o if resume else None}

    def cleaner(self, d: Doc):
        return path_cleaner([(d.folder, "‹%s›" % d.folder.name), (self.S.skill_dir, "‹tts-polyphone›"), (d.dir, "‹讀音校正›"),
                             (self.S.home, "‹讀音校正›"), (K.g2pw_model(self.S.home, d.folder, self.S.core), "‹g2pW 模型›")])

    def start_job(self, d: Doc, job: Job, action: str, note: str):
        job.clean = self.cleaner(d)
        d.job = job
        self.S.jobs_running += 1

        def work():
            try:
                for st in job.steps:
                    if job.cancel:
                        st["state"] = "skipped"
                        continue
                    st["state"] = "running"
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
            except Exception as ex:  # noqa: BLE001
                job.state, job.error = "failed", "讀音校正內部錯誤（%s）" % type(ex).__name__
            finally:
                job.ended = time.time()
                d.cache.clear()
                with self.S.lock:
                    self.S.jobs_running -= 1
                try:
                    with d.lock:
                        ws = self.workspace(d)
                        sess, _ = load_session(d, ws)
                        log_op(sess, action + ("（完成）" if job.state == "done" else "（沒有完成）"),
                               (note + ("；exit %s" % job.exit if job.exit is not None else ""))[:300])
                        self.save(d, sess)
                except Exception:  # noqa: BLE001
                    pass
        threading.Thread(target=work, daemon=True).start()

    def run_cmd(self, job: Job, d: Doc, cmd: list) -> int:
        cwd = d.dir / "work"
        cwd.mkdir(parents=True, exist_ok=True)
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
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
        for raw in iter(p.stdout.readline, b""):
            job.line(raw.decode("utf-8", "replace"))
        p.wait()
        job.proc = None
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
            with self.S.lock:
                self.S.jobs_running -= 1
            if job.state == "done":
                job.result = self.model_info()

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
        if op not in ("session", "settings", "synth", "import", "undo", "prepare", "fix", "cancel"):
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

    def save(self, d: Doc, sess: dict, items=None):
        sess.update(rev=sess["rev"] + 1, saved_at=K.now_iso(), tool_version=K.TOOL_VERSION)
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
            self.built(d, ws, std)          # 沒有教育部資料 → 409，不改設定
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

    def op_synth(self, d: Doc, ws, sess: dict, data: dict):
        """單句重合成（或產生某個讀音的參考音）。只在使用者按下時才連 TTS 服務；送出的就是回傳的 text。"""
        core = self.S.core
        it = self.find_item(d, ws, sess, str(data.get("item", "")))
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
        rec = ws.apply_import(clean, std, bdir)
        rec.update(at=K.now_iso(), standard=std, target=sorted({r["target"] for r in clean if not r["skip"]}))
        for x in rec["results"]:
            if x["status"] in ("custom", "learned", "same"):
                x["layers"] = ws.layers_of(x["src"])
        sess.setdefault("imports", []).append(rec)
        n = {k: sum(1 for x in rec["results"] if x["status"] == k) for k in ("custom", "learned", "same", "kept", "error", "skipped")}
        log_op(sess, "匯入詞表", "自訂詞彙表 %d、累積詞表 %d、相同 %d、保留既有 %d、失敗 %d" % (n["custom"], n["learned"], n["same"], n["kept"], n["error"]))
        d.cache.clear()
        self.save(d, sess)
        self.js(200 if not n["error"] else 207, {"results": rec["results"], "counts": n, "rev": sess["rev"], "saved_at": sess["saved_at"]})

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
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    S.port = httpd.server_address[1]
    inst = S.state_dir / "instance.json"
    write_json(inst, {"pid": os.getpid(), "port": S.port, "secret": S.secret, "version": K.TOOL_VERSION, "started_at": K.now_iso()})

    def watch():
        while True:
            time.sleep(0.5)
            if S.closing:
                for d in list(S.docs.values()):      # 關閉時結束還在跑的背景工作（不留下子行程）
                    if d.job and d.job.state == "running":
                        d.job.kill()
                if S.model_job and S.model_job.state == "running":   # 模型下載：已下載的部分留著，下次再按會續傳
                    S.model_job.kill()
                if time.time() - S.closing > 1.5:
                    break
            elif time.time() - S.last > S.idle and not S.jobs_running:   # 背景工作還在跑時不因閒置結束
                break
        httpd.shutdown()
    threading.Thread(target=watch, daemon=True).start()
    try:
        httpd.serve_forever(poll_interval=0.25)
    finally:
        httpd.server_close()
        try:
            if read_json(inst).get("pid") == os.getpid():
                inst.unlink()
        except (OSError, ValueError, AttributeError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
