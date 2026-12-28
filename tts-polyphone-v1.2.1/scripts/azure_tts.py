"""azure_tts.py —— tts-polyphone 1.2.0：Azure AI Speech 的金鑰儲存、連線檢查、聲音清單、REST 合成（只用標準函式庫）

由 polyphone.py 的 azure_module() 依路徑載入（`python -I` 不會把腳本目錄加進 sys.path）；讀音校正工具也 import 這個模組。

金鑰儲存（共用區：TTS_POLYPHONE_HOME，預設 ~/.tts-polyphone/；不能在 skill 安裝目錄或 git repo 裡）：
  Windows：DPAPI（CurrentUser）加密檔 azure-speech.key.dpapi——和 set-azure-key.ps1（ConvertFrom-SecureString 不帶 -Key）
           同一個檔、同一個格式（UTF-16LE 明文的 DPAPI blob，十六進位文字）：PowerShell 存的這裡讀得到，這裡存的 PowerShell 讀得到。
  macOS：系統鑰匙圈（security 指令；服務名 tts-polyphone-azure-speech，帳號＝登入名稱）。1.1.x 的 azure-speech.key（權限 600）
         第一次讀到時提示搬進鑰匙圈，使用者同意才搬（搬完刪舊檔）。
  Linux：azure-speech.key，權限 600——**沒有加密**（只有自己的帳號讀得到）。
  區域（azure-speech.region）與預設聲音（azure-speech.voice）不是祕密，明碼存。
讀取順序（不變）：環境變數 AZURE_SPEECH_KEY／AZURE_SPEECH_REGION → 共用區 → （互動時）請使用者輸入。
任何情況都不印、不記錄金鑰；金鑰不放命令列參數（macOS 的 security 也是經 stdin 給）。

測試用的環境變數（使用者不需要）：TTS_POLYPHONE_PLATFORM＝windows／darwin／linux（換成另一個平台的存法）；
TTS_POLYPHONE_SECURITY＝模擬 security 指令的程式（.py 用目前的 Python 執行）；TTS_POLYPHONE_AZURE_ENDPOINT＝端點
（只接受 https，或 http://127.0.0.1／localhost 的本機假伺服器）；TTS_POLYPHONE_AZURE_BACKOFF＝重試等待的基本秒數。
"""
import getpass, json, os, re, socket, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.normpath(os.path.join(HERE, ".."))

DEFAULT_REGION = "eastasia"
DEFAULT_VOICE = "zh-TW-HsiaoChenNeural"
KEY_DPAPI, KEY_FILE, REGION_FILE, VOICE_FILE = "azure-speech.key.dpapi", "azure-speech.key", "azure-speech.region", "azure-speech.voice"
KEYCHAIN_SERVICE = "tts-polyphone-azure-speech"
OUTPUT_FORMAT = "riff-24khz-16bit-mono-pcm"
USER_AGENT = "tts-polyphone"
NO_KEY_EXIT = 5
NO_KEY_MESSAGE = ("找不到 Azure 金鑰：請在自己的終端機執行 set-azure-key（或 polyphone.py azure set），或在讀音校正工具的「設定 Azure」輸入；"
                  "不要把金鑰貼進對話")
KEY_RE = re.compile(r"^[A-Za-z0-9]{16,128}$")
REGION_RE = re.compile(r"^[a-z][a-z0-9]{1,39}$")
VOICE_RE = re.compile(r"^[A-Za-z]{2,3}-[A-Za-z]{2,4}-[A-Za-z0-9]+$")
# 單次請求的上限（Azure REST 即時合成：一次最多 10 分鐘音訊）——保守取 SSML 一次不超過這麼多字元，超過的段依句子拆開送
MAX_SSML_CHARS = 6000
RETRIES = 4
# 費用估算（只是估計：實際單價、免費額度、計費字元的算法以 Azure 定價頁為準）
PRICE_USD_PER_M = 15.0          # 神經語音、即時合成、隨用隨付的公開單價（每 100 萬字元，美元）
FREE_CHARS_PER_MONTH = 500000   # 免費層（F0）每月額度
PRICE_PAGE = "https://azure.microsoft.com/pricing/details/speech/"
# 內建聲音清單（取不到 Azure 的聲音清單時用；zh-TW 神經語音）
BUILTIN_VOICES = [{"name": "zh-TW-HsiaoChenNeural", "label": "曉臻（女）", "gender": "Female"},
                  {"name": "zh-TW-HsiaoYuNeural", "label": "曉雨（女）", "gender": "Female"},
                  {"name": "zh-TW-YunJheNeural", "label": "雲哲（男）", "gender": "Male"}]
# 常見區域（畫面下拉用；也可自填）
REGIONS = ("eastasia", "southeastasia", "japaneast", "japanwest", "koreacentral", "australiaeast", "centralindia",
           "eastus", "eastus2", "westus", "westus2", "westus3", "centralus", "northcentralus", "southcentralus", "canadacentral",
           "northeurope", "westeurope", "uksouth", "francecentral", "germanywestcentral", "swedencentral", "switzerlandnorth")
HINTS = {
    "network": "連不上 Azure：網路、proxy 或防火牆擋住（區域名稱沒有錯的話）",
    "region": "區域不對：找不到這個區域的服務（拼錯，或這個區域沒有 Speech）——到 Azure 入口網站 Speech 資源的「金鑰與端點」看「位置／區域」",
    "auth": "金鑰錯，或金鑰與區域不符（HTTP 401）：到 Azure 入口網站 Speech 資源的「金鑰與端點」確認金鑰與區域",
    "forbidden": "沒有權限（HTTP 403）：資源已停用、訂用帳戶有限制，或區域與資源不符",
    "rate": "額度或速率超過（HTTP 429）：免費層每月額度用完或呼叫太快；等一下再試，或升級定價層",
    "server": "Azure 服務端錯誤（HTTP 5xx）：稍後再試",
    "bad_request": "請求格式錯（HTTP 400）：SSML 不合法（zh-TW 的 phoneme 要用注音）或太長",
    "timeout": "Azure 沒有在時間內回應（逾時）：網路慢或服務忙，稍後再試",
    "other": "其他錯誤",
}


class AzureError(Exception):
    """Azure 呼叫失敗：code＝network／region／auth／forbidden／rate／server／bad_request／timeout／other，status＝HTTP 狀態碼（連不上＝0）"""

    def __init__(self, code, status=0, detail=""):
        self.code, self.status, self.detail = code, status, detail
        super().__init__("%s%s%s" % (HINTS.get(code, HINTS["other"]), "（HTTP %d）" % status if status and "HTTP" not in HINTS.get(code, "") else "",
                                      "：" + detail if detail else ""))


class KeyStoreError(Exception):
    """金鑰存不了或讀不了（訊息不含金鑰）"""


# ───────────────────────── 平台與共用區 ─────────────────────────

def platform():
    p = os.environ.get("TTS_POLYPHONE_PLATFORM", "").strip().lower()
    if p in ("windows", "darwin", "linux"):
        return p
    if sys.platform == "win32":
        return "windows"
    return "darwin" if sys.platform == "darwin" else "linux"


def home():
    """共用區路徑；在 skill 安裝目錄或 git repo 裡 → KeyStoreError（金鑰不能被重裝覆蓋、不能進 repo）"""
    h = os.path.abspath(os.environ.get("TTS_POLYPHONE_HOME") or os.path.join(os.path.expanduser("~"), ".tts-polyphone"))
    nh, ns = os.path.normcase(h), os.path.normcase(SKILL_DIR)
    if nh == ns or nh.startswith(ns + os.sep):
        raise KeyStoreError("共用區 %s 在 skill 安裝目錄裡：重裝會被覆蓋。TTS_POLYPHONE_HOME 改到安裝目錄以外" % h)
    d = h
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            raise KeyStoreError("共用區 %s 在 git repo（%s）裡：金鑰不能進 repo。TTS_POLYPHONE_HOME 改到 repo 以外" % (h, d))
        p = os.path.dirname(d)
        if not p or p == d:
            break
        d = p
    return h


def _path(name):
    return os.path.join(home(), name)


def _write_atomic(path, data, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp%d" % os.getpid()
    if mode is not None:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
    else:
        with open(tmp, "wb") as f:
            f.write(data)
    os.replace(tmp, path)
    if mode is not None:
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def _read_plain(name):
    p = _path(name)
    try:
        with open(p, encoding="utf-8-sig") as f:
            v = f.read().strip()
        return v or None
    except OSError:
        return None


def valid_key(k):
    return bool(k) and bool(KEY_RE.match(k))


def valid_region(r):
    return bool(r) and bool(REGION_RE.match(r))


def valid_voice(v):
    return bool(v) and bool(VOICE_RE.match(v))


# ───────────────────────── Windows：DPAPI（與 PowerShell 的 ConvertFrom-SecureString 互通） ─────────────────────────

def _dpapi(data, protect):
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(BLOB), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(BLOB)]
    fn.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    buf = ctypes.create_string_buffer(data, len(data))
    inp = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    if not fn(ctypes.byref(inp), None, None, None, None, 1, ctypes.byref(out)):   # 1＝CRYPTPROTECT_UI_FORBIDDEN
        raise KeyStoreError("DPAPI %s失敗（Windows 錯誤 %d）" % ("加密" if protect else "解密", ctypes.GetLastError()))
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
        ctypes.memset(buf, 0, len(data))


def _dpapi_save(key):
    blob = _dpapi(key.encode("utf-16-le"), True)
    _write_atomic(_path(KEY_DPAPI), blob.hex().encode("ascii"))


def _dpapi_load():
    p = _path(KEY_DPAPI)
    if not os.path.isfile(p):
        return None
    try:
        raw = bytes.fromhex(open(p, encoding="ascii").read().strip())
        return _dpapi(raw, False).decode("utf-16-le")
    except (ValueError, UnicodeDecodeError, KeyStoreError, OSError):
        raise KeyStoreError("共用區的 Azure 金鑰解不開（DPAPI 只有存檔的同一台機器、同一個 Windows 使用者解得開）：重新設定金鑰") from None


# ───────────────────────── macOS：鑰匙圈（security 指令） ─────────────────────────

def _security_cmd():
    s = os.environ.get("TTS_POLYPHONE_SECURITY", "").strip()
    if s:
        return [sys.executable, "-X", "utf8", "-I", "-B", s] if s.lower().endswith(".py") else [s]
    return ["security"]


def _security(args, stdin=None):
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        p = subprocess.run(_security_cmd() + args, input=stdin, capture_output=True, timeout=30, **kw)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise KeyStoreError("叫不動 macOS 的 security 指令（%s）" % type(e).__name__) from None
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def _account():
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001
        return "tts-polyphone"


def _kc_q(s):
    return '"%s"' % s.replace("\\", "\\\\").replace('"', '\\"')


def _keychain_save(key):
    # 金鑰經 stdin 給 `security -i`（互動模式讀指令），不出現在命令列參數（ps 看得到）；金鑰只含英數字，不必跳脫
    cmd = "add-generic-password -U -a %s -s %s -l %s -w %s\n" % (_kc_q(_account()), _kc_q(KEYCHAIN_SERVICE), _kc_q("tts-polyphone Azure Speech"), key)
    code, _, err = _security(["-i"], cmd.encode("utf-8"))
    if code != 0 or "error" in err.lower():
        raise KeyStoreError("存不進 macOS 鑰匙圈（security exit %d）" % code)


def _keychain_load():
    code, out, _ = _security(["find-generic-password", "-a", _account(), "-s", KEYCHAIN_SERVICE, "-w"])
    if code != 0:
        return None
    v = out.strip()
    return v or None


def _keychain_exists():
    code, _, _ = _security(["find-generic-password", "-a", _account(), "-s", KEYCHAIN_SERVICE])
    return code == 0


def _keychain_delete():
    _security(["delete-generic-password", "-a", _account(), "-s", KEYCHAIN_SERVICE])


# ───────────────────────── 權限 600 的檔（Linux；macOS 1.1.x 的舊檔） ─────────────────────────

def _file_save(key):
    _write_atomic(_path(KEY_FILE), key.encode("ascii"), 0o600)


def _file_load():
    p = _path(KEY_FILE)
    try:
        with open(p, encoding="ascii") as f:
            v = f.read().strip()
        return v or None
    except (OSError, UnicodeDecodeError):
        return None


# ───────────────────────── 對外：儲存、讀取、刪除、狀態 ─────────────────────────

STORE_LABEL = {"dpapi": "DPAPI", "keychain": "鑰匙圈", "file": "檔案", "env": "環境變數", "session": "只這次用", "prompt": "這次輸入"}


def store_kind():
    return {"windows": "dpapi", "darwin": "keychain", "linux": "file"}[platform()]


def store_note():
    k = store_kind()
    if k == "dpapi":
        return "Windows DPAPI 加密（只有這台電腦、這個 Windows 使用者解得開）"
    if k == "keychain":
        return "macOS 鑰匙圈（系統加密保管）"
    return "權限 600 的檔案（只有你的帳號讀得到）——沒有加密"


def stored_kind():
    """共用區現在存的是哪一種（不解密）：dpapi／keychain／file／None（macOS 只有舊檔時＝file）"""
    pf = platform()
    if pf == "windows":
        return "dpapi" if os.path.isfile(_path(KEY_DPAPI)) else None
    if pf == "darwin":
        if _keychain_exists():
            return "keychain"
        return "file" if _file_load() else None
    return "file" if _file_load() else None


def migrate_pending():
    """macOS：鑰匙圈沒有、但有 1.1.x 的權限 600 檔 → True（要提示搬進鑰匙圈）"""
    if platform() != "darwin" or not _file_load():
        return False
    try:
        return not _keychain_exists()
    except KeyStoreError:
        return False


def load_stored():
    """共用區的金鑰（明碼，只在記憶體）→ (金鑰, 種類)；沒有 → (None, None)；解不開 → KeyStoreError"""
    pf = platform()
    if pf == "windows":
        k = _dpapi_load()
        return (k, "dpapi") if k else (None, None)
    if pf == "darwin":
        k = _keychain_load()
        if k:
            return k, "keychain"
        k = _file_load()
        return (k, "file") if k else (None, None)
    k = _file_load()
    return (k, "file") if k else (None, None)


def save_key(key):
    """存金鑰（依平台）→ 種類；格式不對 → KeyStoreError（訊息不含金鑰）"""
    if not valid_key(key):
        raise KeyStoreError("金鑰格式不對：Azure Speech 的金鑰只有英文字母與數字（通常 32 或 84 個字）")
    k = store_kind()
    if k == "dpapi":
        _dpapi_save(key)
    elif k == "keychain":
        _keychain_save(key)
        if _keychain_load() != key:
            raise KeyStoreError("存進 macOS 鑰匙圈後讀不回來")
        if os.path.isfile(_path(KEY_FILE)):     # 鑰匙圈有了，1.1.x 的明碼舊檔就刪掉
            os.remove(_path(KEY_FILE))
    else:
        _file_save(key)
    return k


def save_settings(region=None, voice=None):
    if region is not None:
        if not valid_region(region):
            raise KeyStoreError("區域格式不對：小寫英文字母與數字（例 eastasia、japaneast）")
        _write_atomic(_path(REGION_FILE), region.encode("utf-8"))
    if voice is not None:
        if voice == "":
            if os.path.isfile(_path(VOICE_FILE)):
                os.remove(_path(VOICE_FILE))
        elif not valid_voice(voice):
            raise KeyStoreError("聲音名稱格式不對（例 zh-TW-HsiaoChenNeural）")
        else:
            _write_atomic(_path(VOICE_FILE), voice.encode("utf-8"))


def remove_key():
    """刪除共用區的金鑰（三種存法都清）、區域與預設聲音 → 刪掉的項目"""
    gone = []
    for name in (KEY_DPAPI, KEY_FILE, REGION_FILE, VOICE_FILE):
        p = _path(name)
        if os.path.isfile(p):
            os.remove(p)
            gone.append(name)
    if platform() == "darwin":
        try:
            if _keychain_exists():
                _keychain_delete()
                gone.append("keychain:" + KEYCHAIN_SERVICE)
        except KeyStoreError:
            pass
    return gone


def migrate():
    """macOS：把 1.1.x 的權限 600 檔搬進鑰匙圈（讀回相同才刪舊檔）→ True 搬了／False 不用搬"""
    if not migrate_pending():
        return False
    k = _file_load()
    _keychain_save(k)
    if _keychain_load() != k:
        raise KeyStoreError("搬進鑰匙圈後讀不回來：舊檔沒有刪")
    os.remove(_path(KEY_FILE))
    return True


def stored_region():
    r = _read_plain(REGION_FILE)
    return r if r and valid_region(r) else None


def stored_voice():
    v = _read_plain(VOICE_FILE)
    return v if v and valid_voice(v) else None


def status():
    """→ dict（不解密、不含金鑰）：key_set、source（env／dpapi／keychain／file／None）、region（＋來源）、voice、環境變數、舊檔要不要搬"""
    env_key, env_region = bool(os.environ.get("AZURE_SPEECH_KEY")), bool(os.environ.get("AZURE_SPEECH_REGION"))
    out = {"platform": platform(), "store_kind": store_kind(), "store_note": store_note(), "env_key": env_key, "env_region": env_region,
           "stored": None, "error": None, "migrate": False}
    try:
        out["home"] = home()
        out["stored"] = stored_kind()
        out["migrate"] = migrate_pending()
    except KeyStoreError as e:
        out["error"] = str(e)
    src = "env" if env_key else out["stored"]
    sr = None if out["error"] else stored_region()
    reg = os.environ.get("AZURE_SPEECH_REGION") or sr or DEFAULT_REGION
    out.update(key_set=bool(src), source=src, source_label=STORE_LABEL.get(src, "未設定") if src else "未設定",
               region=reg, region_source="env" if env_region else ("store" if sr else "default"), stored_region=sr,
               voice=None if out["error"] else stored_voice(), encrypted=(src in ("dpapi", "keychain")))
    return out


class Cred:
    """一組可用的金鑰與區域（金鑰只在記憶體；repr 不含金鑰）"""

    def __init__(self, key, region, source, voice=None):
        self.key, self.region, self.source, self.voice = key, region, source, voice

    def __repr__(self):
        return "Cred(region=%r, source=%r)" % (self.region, self.source)


def interactive():
    """stdin 是真的終端機嗎。Windows 上 NUL（讀音校正等程式給子行程的 stdin）的 isatty() 也是 True，所以再用 GetConsoleMode 確認是主控台"""
    try:
        if sys.stdin is None or not sys.stdin.isatty():
            return False
    except (AttributeError, ValueError, OSError):
        return False
    if os.name == "nt":
        try:
            import ctypes, msvcrt
            mode = ctypes.c_uint32()
            return bool(ctypes.windll.kernel32.GetConsoleMode(ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno())), ctypes.byref(mode)))
        except Exception:  # noqa: BLE001
            return False
    return True


def resolve(region=None, session_key=None, prompt=False, err=None):
    """環境變數 → session_key（呼叫端在記憶體裡的「只這次用」金鑰）→ 共用區 → （prompt 且是終端機）互動輸入。
    → Cred；找不到 → None。macOS 只有舊檔時：互動就問要不要搬進鑰匙圈，非互動照用並提示。"""
    err = err or sys.stderr
    reg = region or os.environ.get("AZURE_SPEECH_REGION") or None
    if os.environ.get("AZURE_SPEECH_KEY"):
        return Cred(os.environ["AZURE_SPEECH_KEY"].strip(), reg or stored_region() or DEFAULT_REGION, "env", stored_voice())
    if session_key:
        return Cred(session_key, reg or stored_region() or DEFAULT_REGION, "session", stored_voice())
    k, kind = load_stored()
    if k:
        if kind == "file" and platform() == "darwin":
            if prompt and interactive():
                ans = input("共用區有 1.1.x 存的 Azure 金鑰（權限 600 的檔，沒有加密）。要搬進 macOS 鑰匙圈嗎？搬完會刪掉舊檔 [y/N] ").strip().lower()
                if ans in ("y", "yes"):
                    migrate()
                    kind = "keychain"
                    print("已搬進 macOS 鑰匙圈，舊檔已刪", file=err)
            else:
                print("NOTE 共用區的 Azure 金鑰還是 1.1.x 的明碼檔：執行 polyphone.py azure migrate（或在讀音校正工具按「搬進鑰匙圈」）搬進 macOS 鑰匙圈", file=err)
        return Cred(k, reg or stored_region() or DEFAULT_REGION, kind, stored_voice())
    if not (prompt and interactive()):
        return None
    k = getpass.getpass("Azure Speech 金鑰（輸入時不顯示）：").strip()
    if not valid_key(k):
        raise KeyStoreError("沒有輸入金鑰，或格式不對（只有英文字母與數字）")
    if not reg:
        d = stored_region() or DEFAULT_REGION
        reg = input("區域（例 eastasia、japaneast、westus2） [%s] " % d).strip() or d
    c = input("要不要儲存這把金鑰？ 1 儲存（%s）／2 僅此次使用（不寫任何檔） [2] " % store_note()).strip()
    if c == "1":
        save_key(k)
        save_settings(region=reg)
        print("已儲存（%s）" % STORE_LABEL[store_kind()], file=err)
        return Cred(k, reg, store_kind(), stored_voice())
    print("僅此次使用：金鑰只在記憶體裡，沒有寫任何檔", file=err)
    return Cred(k, reg, "prompt", stored_voice())


# ───────────────────────── 連線：端點、檢查、聲音清單、合成 ─────────────────────────

def endpoint_base(endpoint=None):
    """自訂端點（--endpoint 或 TTS_POLYPHONE_AZURE_ENDPOINT）→ 正規化後的網址；沒有 → None。只接受 https，或本機的 http"""
    e = (endpoint or os.environ.get("TTS_POLYPHONE_AZURE_ENDPOINT") or "").strip().rstrip("/")
    if not e:
        return None
    u = urllib.parse.urlsplit(e)
    if u.scheme == "https" and u.hostname:
        return e
    if u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost"):
        return e
    raise AzureError("other", 0, "端點只接受 https://…，或本機測試用的 http://127.0.0.1／localhost")


def urls(region, endpoint=None):
    b = endpoint_base(endpoint)
    if b:
        return {"token": b + "/sts/v1.0/issueToken", "voices": b + "/cognitiveservices/voices/list", "synth": b + "/cognitiveservices/v1"}
    return {"token": "https://%s.api.cognitive.microsoft.com/sts/v1.0/issueToken" % region,
            "voices": "https://%s.tts.speech.microsoft.com/cognitiveservices/voices/list" % region,
            "synth": "https://%s.tts.speech.microsoft.com/cognitiveservices/v1" % region}


def _code_of(status):
    if status == 401:
        return "auth"
    if status == 403:
        return "forbidden"
    if status == 404:
        return "region"
    if status == 429:
        return "rate"
    if status == 400:
        return "bad_request"
    if status >= 500:
        return "server"
    return "other"


def _request(url, key, method="GET", body=None, headers=None, timeout=15.0, region=None):
    h = {"Ocp-Apim-Subscription-Key": key, "User-Agent": USER_AGENT}
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        try:
            e.read()
        except Exception:  # noqa: BLE001
            pass
        ex = AzureError(_code_of(e.code), e.code)
        ex.retry_after = (e.headers or {}).get("Retry-After") if e.headers else None
        raise ex from None
    except (socket.timeout, TimeoutError):
        raise AzureError("timeout") from None
    except urllib.error.URLError as e:
        r = e.reason
        if isinstance(r, (socket.timeout, TimeoutError)):
            raise AzureError("timeout") from None
        if isinstance(r, socket.gaierror) and not endpoint_base():
            # 主機名稱查不到：區域拼錯（不在常見區域裡）最常見；常見區域也查不到 → 多半是網路
            raise AzureError("network" if region in REGIONS else "region", 0) from None
        raise AzureError("network", 0) from None
    except (ConnectionError, OSError):
        raise AzureError("network", 0) from None


def parse_voices(raw):
    try:
        vs = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return []
    out = []
    for v in vs if isinstance(vs, list) else []:
        if isinstance(v, dict) and v.get("Locale") == "zh-TW" and v.get("ShortName"):
            g = v.get("Gender") or ""
            out.append({"name": v["ShortName"], "label": "%s（%s）" % (v.get("LocalName") or v["ShortName"], {"Female": "女", "Male": "男"}.get(g, g or "-")),
                        "gender": g})
    return out


def check(cred, endpoint=None, timeout=15.0):
    """連線檢查（不合成、不花錢）：① 金鑰＋區域換存取權杖 ② 聲音清單有 zh-TW。
    → {ok, code, status, reason, region, source, voices}（不含金鑰與權杖）"""
    u = urls(cred.region, endpoint)
    res = {"ok": False, "code": None, "status": None, "reason": "", "region": cred.region, "source": cred.source,
           "source_label": STORE_LABEL.get(cred.source, cred.source), "voices": [], "steps": []}
    try:
        st, body, _ = _request(u["token"], cred.key, "POST", b"", timeout=timeout, region=cred.region)
        res["steps"].append("① 金鑰與區域換存取權杖：HTTP %d" % st)
        st, body, _ = _request(u["voices"], cred.key, "GET", timeout=timeout, region=cred.region)
        tw = parse_voices(body)
        res["steps"].append("② 聲音清單：HTTP %d、zh-TW 聲音 %d 個" % (st, len(tw)))
        if not tw:
            res.update(code="region", status=st, reason="這個區域的聲音清單沒有 zh-TW 聲音（換一個區域）")
            return res
        res.update(ok=True, status=st, voices=tw, reason="連線正常")
    except AzureError as e:
        res.update(code=e.code, status=e.status, reason=str(e))
    return res


def voices(cred, endpoint=None, timeout=15.0):
    """zh-TW 聲音清單 → (清單, 來源 azure／builtin)；取不到用內建清單"""
    if cred is None:
        return list(BUILTIN_VOICES), "builtin"
    try:
        _, body, _ = _request(urls(cred.region, endpoint)["voices"], cred.key, timeout=timeout, region=cred.region)
        tw = parse_voices(body)
        if tw:
            return tw, "azure"
    except AzureError:
        pass
    return list(BUILTIN_VOICES), "builtin"


def backoff_base():
    try:
        return max(0.0, float(os.environ.get("TTS_POLYPHONE_AZURE_BACKOFF", "") or 2.0))
    except ValueError:
        return 2.0


PACE_FACTORY = None  # polyphone.py 載入本模組時設成它的 azure_pace（1.2.1 配速層）；直接 import 本檔時沒有


def synth(ssml, cred, endpoint=None, timeout=60.0, retries=RETRIES, fmt=OUTPUT_FORMAT, log=None, pace=None):
    """送一份 SSML → wav bytes。429／5xx／逾時重試；401／403／400 不重試。
    1.2.1：走 polyphone.py 的配速層（pace；沒給就用 PACE_FACTORY()）——同時數、最短間隔依方案（F0／S0），失敗自動放慢，
    有 Retry-After 就至少等那麼久（最多 60 秒）。沒有配速層（直接 import 本檔）時照 1.2.0 退避（Retry-After 最多 30 秒）。"""
    if len(ssml) > MAX_SSML_CHARS * 2:
        raise AzureError("bad_request", 0, "一次送的 SSML 太長（%d 字元）" % len(ssml))
    body = ssml.encode("utf-8")
    hd = {"Content-Type": "application/ssml+xml; charset=utf-8", "X-Microsoft-OutputFormat": fmt}
    url = urls(cred.region, endpoint)["synth"]
    if pace is None and PACE_FACTORY is not None:
        pace = PACE_FACTORY()
    if pace is not None:
        return _synth_paced(url, cred, body, hd, timeout, retries, log, pace)
    last = None
    for attempt in range(retries + 1):
        try:
            st, data, _ = _request(url, cred.key, "POST", body, hd, timeout=timeout, region=cred.region)
            if len(data) <= 44 or data[:4] != b"RIFF":
                raise AzureError("other", st, "Azure 沒有回傳音訊")
            return data
        except AzureError as e:
            last = e
            if e.code not in ("rate", "server", "timeout") or attempt >= retries:
                raise
            ra = getattr(e, "retry_after", None)
            try:
                wait = min(30.0, float(ra)) if ra else backoff_base() * (2 ** attempt)
            except ValueError:
                wait = backoff_base() * (2 ** attempt)
            if log:
                log("RETRY Azure %s（第 %d 次，%.1f 秒後再送）" % (e.code + (" HTTP %d" % e.status if e.status else ""), attempt + 1, wait))
            time.sleep(wait)
    raise last


def _retry_after(e):
    ra = getattr(e, "retry_after", None)
    try:
        return float(ra) if ra else None
    except ValueError:
        return None


def _synth_paced(url, cred, body, hd, timeout, retries, log, pace):
    """synth 的配速版：每次送之前等配速層放行；成功／失敗回報給它（失敗放慢、Retry-After 照等）"""
    last = None
    for attempt in range(retries + 1):
        try:
            with pace.sem:
                with pace._tlock:
                    w = pace._take()
                if w > 0:
                    if log and w >= 1:
                        log("PACE Azure 等 %.1f 秒再送（方案 %s：同時 %d、間隔 %.1f 秒%s）" % (
                            w, getattr(pace, "plan", "-"), pace.jobs, pace.interval(), "，失敗後放慢 ×%g" % pace.slow if pace.slow > 1 else ""))
                    pace.sleep(w)
                st, data, _ = _request(url, cred.key, "POST", body, hd, timeout=timeout, region=cred.region)
            if len(data) <= 44 or data[:4] != b"RIFF":
                raise AzureError("other", st, "Azure 沒有回傳音訊")
            pace.ok(); pace.text_ok()
            return data
        except AzureError as e:
            last = e
            if e.code not in ("rate", "server", "timeout"):
                raise
            ra = _retry_after(e)
            pace.bad(ra)
            if attempt >= retries:
                raise
            if log:
                log("RETRY Azure %s（第 %d 次%s；配速放慢到每 %.1f 秒一次）" % (
                    e.code + (" HTTP %d" % e.status if e.status else ""), attempt + 1,
                    "，服務要求等 %g 秒（Retry-After）" % ra if ra else "", max(pace.interval(), ra or 0)))
    raise last


# ───────────────────────── 費用估算 ─────────────────────────

def estimate(text_chars, ssml_chars):
    """→ dict：計費字元的估計範圍與美元（估計）。下限＝要唸的文字字數；上限＝整份 SSML 的字元數×2（中文字以 2 個字元計的最保守情況）"""
    lo, hi = int(text_chars), int(ssml_chars) * 2
    return {"text_chars": int(text_chars), "ssml_chars": int(ssml_chars), "billable_low": lo, "billable_high": max(lo, hi),
            "usd_low": round(lo * PRICE_USD_PER_M / 1e6, 4), "usd_high": round(max(lo, hi) * PRICE_USD_PER_M / 1e6, 4),
            "price_per_m": PRICE_USD_PER_M, "free_per_month": FREE_CHARS_PER_MONTH, "page": PRICE_PAGE,
            "note": "估計：以神經語音即時合成的公開單價 US$%.0f／100 萬字元計；實際單價、免費額度（F0 每月 %d 字元）與計費字元的算法以 Azure 定價頁為準" % (
                PRICE_USD_PER_M, FREE_CHARS_PER_MONTH)}


FREE_WARN_RATIO = 0.8  # F0：這次預估的計費字元（上限）到每月免費額度的這個比例就提醒（只提醒、不擋）


def free_quota_note(e, plan):
    """F0 每月額度提醒（只提醒、不擋）→ 字串或 None。額度是整個月、所有用量合計：本工具不知道這個月已經用了多少"""
    if plan != "f0":
        return None
    try:   # 官方額度改了（或測試）時可用 TTS_POLYPHONE_AZURE_FREE_CHARS 指定
        free = max(1, int(os.environ.get("TTS_POLYPHONE_AZURE_FREE_CHARS", "") or FREE_CHARS_PER_MONTH))
    except ValueError:
        free = FREE_CHARS_PER_MONTH
    hi = e["billable_high"]
    if hi < free * FREE_WARN_RATIO:
        return None
    return ("免費層（F0）每月只有 %s 字元：這次預估最多約 %s 字元（%d%%），%s；這個月其他用量也算在內。"
            "超過時 Azure 會回 HTTP 429、合成停下（已完成的段在快取裡，下個月或升級 S0 後重跑會接著做）" % (
                format(free, ","), format(hi, ","), round(hi * 100 / free),
                "已超過每月額度" if hi > free else "接近每月額度"))


def cost_text(e):
    return "計費字元約 %s～%s（%s）→ 約 US$%.4f～%.4f（%s）" % (
        format(e["billable_low"], ","), format(e["billable_high"], ","), "文字字數～SSML 字元×2", e["usd_low"], e["usd_high"], e["note"])


# ───────────────────────── 金鑰設定（CLI 與讀音校正工具共用）：先檢查連線，通過才寫 ─────────────────────────

def update(key=None, region=None, voice=None, endpoint=None, do_check=True, timeout=15.0):
    """設定或更換：key＝新金鑰（None＝沿用共用區已存的金鑰，只改區域／預設聲音）。
    先用新的組合檢查連線，通過才覆寫；不通過 → 舊的完全不動。→ {ok, saved, code, reason, store, region, voice, check}"""
    if key is not None and not valid_key(key):
        return {"ok": False, "saved": False, "code": "format", "reason": "金鑰格式不對：Azure Speech 的金鑰只有英文字母與數字（通常 32 或 84 個字）"}
    if region is not None and not valid_region(region):
        return {"ok": False, "saved": False, "code": "format", "reason": "區域格式不對：小寫英文字母與數字（例 eastasia、japaneast）"}
    if voice and not valid_voice(voice):
        return {"ok": False, "saved": False, "code": "format", "reason": "聲音名稱格式不對（例 zh-TW-HsiaoChenNeural）"}
    use = key
    if use is None:
        try:
            use, _ = load_stored()
        except KeyStoreError as e:
            return {"ok": False, "saved": False, "code": "store", "reason": str(e)}
        if not use:
            return {"ok": False, "saved": False, "code": "no_key", "reason": "共用區沒有已存的金鑰：要輸入金鑰"}
    reg = region or stored_region() or DEFAULT_REGION
    chk = None
    if do_check:
        chk = check(Cred(use, reg, "new"), endpoint, timeout)
        if not chk["ok"]:
            return {"ok": False, "saved": False, "code": chk["code"], "reason": chk["reason"], "check": chk, "region": reg}
    try:
        kind = save_key(key) if key is not None else stored_kind()
        save_settings(region=reg, voice=voice if voice is not None else None)
    except (KeyStoreError, OSError) as e:
        return {"ok": False, "saved": False, "code": "store", "reason": "存不進共用區：%s" % (e if isinstance(e, KeyStoreError) else type(e).__name__)}
    return {"ok": True, "saved": True, "code": None, "store": kind, "store_label": STORE_LABEL.get(kind, kind), "region": reg,
            "voice": stored_voice(), "check": chk, "reason": "已儲存（來源：%s）" % STORE_LABEL.get(kind, kind)}


# ───────────────────────── CLI：polyphone.py azure … ─────────────────────────

def cli(a):
    j = getattr(a, "json", False)

    def emit(obj, text):
        print(json.dumps(obj, ensure_ascii=False) if j else text)
    try:
        if a.azure_cmd == "status":
            s = status()
            emit(s, "\n".join(["Azure 金鑰：%s" % ("已設定（來源：%s）" % s["source_label"] if s["key_set"] else "未設定"),
                               "區域：%s（%s）" % (s["region"], {"env": "環境變數", "store": "共用區", "default": "預設"}[s["region_source"]]),
                               "預設聲音：%s" % (s["voice"] or "未設定（%s）" % DEFAULT_VOICE),
                               "存法：%s" % s["store_note"]] +
                              (["注意：環境變數 AZURE_SPEECH_KEY 已設定，合成時會優先用它（共用區存的值被蓋過）"] if s["env_key"] and s["stored"] else []) +
                              (["注意：共用區還有 1.1.x 的明碼檔，執行 polyphone.py azure migrate 搬進 macOS 鑰匙圈"] if s["migrate"] else []) +
                              (["ERR %s" % s["error"]] if s["error"] else [])))
            return 2 if s["error"] else 0
        if a.azure_cmd == "remove":
            g = remove_key()
            emit({"removed": g}, "已刪除共用區的 Azure 金鑰與設定（%s）" % ("、".join(g) if g else "本來就沒有"))
            return 0
        if a.azure_cmd == "migrate":
            if not migrate_pending():
                emit({"migrated": False}, "不用搬：%s" % ("這個平台不是 macOS" if platform() != "darwin" else "沒有 1.1.x 的明碼檔，或鑰匙圈已經有了"))
                return 0
            if not a.yes:
                if not interactive() or input("把共用區 1.1.x 的明碼檔搬進 macOS 鑰匙圈（搬完刪舊檔）？ [y/N] ").strip().lower() not in ("y", "yes"):
                    emit({"migrated": False}, "沒有搬（加 --yes 或在終端機回答 y）")
                    return 0
            migrate()
            emit({"migrated": True}, "已搬進 macOS 鑰匙圈，舊檔已刪")
            return 0
        if a.azure_cmd == "set":
            key = None
            if a.stdin_json:
                try:
                    d = json.loads(sys.stdin.read() or "{}")
                except ValueError:
                    emit({"ok": False, "code": "usage"}, "ERR --stdin-json 要一個 JSON 物件")
                    return 2
                key = d.get("key") or None
                region, voice = d.get("region") or a.region or None, d.get("voice", a.voice)
            else:
                region, voice = a.region or None, a.voice
                if not a.keep_key:
                    if not interactive():
                        emit({"ok": False, "code": "no_tty"}, "ERR " + NO_KEY_MESSAGE)
                        return NO_KEY_EXIT
                    print("共用區：%s；存法：%s" % (home(), store_note()), file=sys.stderr)
                    key = getpass.getpass("Azure Speech 金鑰（輸入時不顯示）：").strip()
                    if not region:
                        dflt = stored_region() or DEFAULT_REGION
                        region = input("區域（例 eastasia、japaneast、westus2） [%s] " % dflt).strip() or dflt
            r = update(key, region, voice if voice is not None else None, a.endpoint, not a.no_check, a.timeout)
            if os.environ.get("AZURE_SPEECH_KEY") and r.get("saved"):
                r["note"] = "環境變數 AZURE_SPEECH_KEY 已設定：合成時會用環境變數，共用區存的值要等移除環境變數才會生效"
            emit({k: v for k, v in r.items()}, ("OK " if r["ok"] else "ERR ") + r["reason"] + ("（區域 %s）" % r.get("region") if r.get("region") else "") +
                 ("\nNOTE " + r["note"] if r.get("note") else ""))
            return 0 if r["ok"] else (2 if r["code"] in ("format", "no_key", "store") else 1)
        if a.azure_cmd in ("check", "voices"):
            cred = resolve(a.region or None, prompt=not j)
            if cred is None:
                emit({"ok": False, "code": "no_key", "reason": NO_KEY_MESSAGE}, NO_KEY_MESSAGE)
                return NO_KEY_EXIT
            if a.azure_cmd == "voices":
                vs, src = voices(cred, a.endpoint, a.timeout)
                emit({"voices": vs, "source": src}, "\n".join("%s\t%s" % (v["name"], v["label"]) for v in vs) + ("\n（取不到 Azure 的清單，這是內建清單）" if src == "builtin" else ""))
                return 0
            r = check(cred, a.endpoint, a.timeout)
            emit(r, "\n".join(["Azure 檢查：區域 %s；金鑰來源 %s（不顯示）" % (r["region"], r["source_label"])] + r["steps"] +
                              ["RESULT: %s%s" % ("PASS" if r["ok"] else "FAIL", "" if r["ok"] else "：" + r["reason"])]))
            return 0 if r["ok"] else 1
    except KeyStoreError as e:
        emit({"ok": False, "code": "store", "reason": str(e)}, "ERR %s" % e)
        return 2
    except AzureError as e:
        emit({"ok": False, "code": e.code, "reason": str(e)}, "ERR %s" % e)
        return 1
    return 2


def add_parser(sub):
    s = sub.add_parser("azure", help="Azure AI Speech 金鑰與連線（1.2.0）：status、set、remove、check、voices、migrate；任何輸出都不含金鑰")
    zs = s.add_subparsers(dest="azure_cmd", required=True)
    t = zs.add_parser("status", help="金鑰設定了沒、來源（環境變數／DPAPI／鑰匙圈／檔案）、區域、預設聲音（不解密）")
    t.add_argument("--json", action="store_true")
    t = zs.add_parser("set", help="輸入並儲存金鑰（輸入時不顯示；先檢查連線，通過才存，不通過舊的不動）")
    t.add_argument("--region", default="", help="區域（例 eastasia）；不給＝互動時問，否則沿用已存的")
    t.add_argument("--voice", default=None, help="預設聲音（例 zh-TW-YunJheNeural；空字串＝清掉）")
    t.add_argument("--keep-key", action="store_true", help="不重輸金鑰，只改區域／預設聲音（用已存的金鑰檢查連線）")
    t.add_argument("--stdin-json", action="store_true", help="從 stdin 讀 JSON {key, region, voice}（給其他程式用；金鑰不放命令列）")
    t.add_argument("--no-check", action="store_true", help="不檢查連線就存（不建議）")
    t.add_argument("--endpoint", default="", help=argparse_suppress())
    t.add_argument("--timeout", type=float, default=15.0, help="連線逾時秒數")
    t.add_argument("--json", action="store_true")
    t = zs.add_parser("remove", help="刪除共用區的金鑰（三種存法都清）、區域與預設聲音")
    t.add_argument("--json", action="store_true")
    t = zs.add_parser("migrate", help="macOS：把 1.1.x 的權限 600 明碼檔搬進鑰匙圈（搬完刪舊檔）")
    t.add_argument("--yes", action="store_true")
    t.add_argument("--json", action="store_true")
    for name, hp in (("check", "連線檢查：金鑰＋區域換存取權杖、聲音清單有 zh-TW（不合成、不花錢；只顯示區域、金鑰來源、結果）"),
                     ("voices", "zh-TW 神經語音清單（從 Azure 取，取不到用內建清單）")):
        t = zs.add_parser(name, help=hp)
        t.add_argument("--region", default="", help="區域（預設：環境變數 → 共用區 → %s）" % DEFAULT_REGION)
        t.add_argument("--endpoint", default="", help=argparse_suppress())
        t.add_argument("--timeout", type=float, default=15.0, help="連線逾時秒數")
        t.add_argument("--json", action="store_true")


def argparse_suppress():
    import argparse
    return argparse.SUPPRESS
