"""讀音校正與 tts-polyphone（下稱 skill）的接點：找 skill、相容檢查、讀 skill 產出的結果、呼叫 skill 的指令。

  python -B ttsproof_skill.py --check [--skill <skill 目錄>]     # 安裝程式用：印一行 JSON，exit 0 通過、2 不通過

這個模組是**唯讀的轉接層**：
- 讀音判定、詞表合併、注音格式、累積詞表的寫入與衝突偵測一律用 skill 自己的程式（import scripts/polyphone.py 的函式，
  或執行它的子指令 `review check`、`learn add`、`learn promote`），不另寫一套。
- 不改 skill 的任何檔；原文稿、字幕、音檔、影片、標註檔一律只讀。
- 本工具自己寫的只有：本工具自己的資料夾（進度、單句合成的音檔、備份），以及使用者按「匯入詞表」時經 `learn` 寫進共用區的詞表。
- 只有現成影片＋字幕的資料夾（1.1.0）：使用者按「匯入並檢查」「輸出」時才執行 skill 的 `media import`／`detect`／`media voice`／
  `media verify`／`media fix`；它們照 skill 的規則只寫 `<資料夾>/.tts-polyphone/`（中間檔、報告、快取）與 `<資料夾>/fixed/`（只新增、不覆蓋）。

找 skill 的順序：環境變數 TTS_POLYPHONE_SKILL → 安裝時記下的位置（config.json 的 skill）→ Claude Code 的
~/.claude/skills/tts-polyphone → Codex 的 ~/.codex/skills/tts-polyphone。版號讀 SKILL.md 的 `tts-polyphone-version` 註解。
需要臨時套件的步驟（detect 的 g2pW、media voice／verify L1／fix C 的 edge-tts＋librosa）用 `uv run --no-project --with …` 執行；
g2pW 模型目錄（1.1.1）：本工具 config.json 的 g2pw_model → 環境變數 TTS_POLYPHONE_G2PW_MODEL → <資料夾>/.tts-polyphone/models/G2PWModel
→ skill 的預設位置（共用區 models/G2PWModel）；取第一個完整的（必要檔都在）。沒有時可按「下載 g2pW 模型」（執行 skill 1.1.1 的
`model download`，模型只從 skill 寫的官方來源下載到使用者自己的電腦）或「指定現有模型資料夾」（檢查必要檔後寫進 config.json 的 g2pw_model）。
Azure（1.2.0）：金鑰的儲存、讀取、連線檢查、聲音清單、合成一律用 skill 1.2.0 的 scripts/azure_tts.py（import，在本工具的行程裡呼叫，
金鑰不經命令列、不寫進本工具的任何檔）。skill 1.1.x 沒有這個模組：Azure 的設定與 C 灰掉並寫「要先把 skill 更新到 1.2.0」。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

TOOL_VERSION = "1.2.9"
MIN_SKILL = "1.1.0"
DEFAULT_VOICE = "zh-TW-HsiaoChenNeural"
DEFAULT_RATE = "+0%"
VERSION_RE = re.compile(r"<!--\s*tts-polyphone-version:\s*([0-9][^\s>]*)\s*-->")
# 會用到的 skill 介面（啟動時逐一確認還在；skill 改版拿掉了就停下並提示，不用錯的格式寫檔）
INTERFACE = ("LAYERS", "LAYER_NAMES", "STANDARDS", "READ_COLS", "VERIFY_COLS", "DETECT_COLS_MIN", "DEFAULT_REFS",
             "DEFAULT_RISK", "Bad", "NoMoe", "lexicon_rows", "policy_rows", "match", "substitute", "load_refs", "bopo",
             "norm_syl", "judge_reading", "classify", "sentences", "tsv_rows", "detect_moe_used", "cache_key",
             "learn_lex_entry", "learn_conflicts", "raw_rows", "save_rows", "shared_paths", "lex_key", "sapi_ph",
             "load_readings", "lex_cover", "load_config", "parse_ctx", "ensure_custom",
             # 1.1.0：字幕格式層（6 種）、影片／音檔、ffmpeg、media 子指令（依路徑載入的 media.py）
             "SUB_EXTS", "MEDIA_EXTS", "sub_load", "ffmpeg_bin", "NoFfmpeg", "media_module")
MEDIA_INTERFACE = ("MEDIA_VERSION", "lexicon_hash", "read_plan", "VOICES")   # media.py 裡用到的名稱
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".ogg", ".opus")
SUB_EXT = (".srt", ".vtt", ".ass", ".ssa", ".sbv", ".lrc")     # 只在 skill 還沒載入時（安裝程式的檢查）當備用；正式掃描用 skill 的 SUB_EXTS
MEDIA_EXT = (".mp4", ".mkv", ".mov", ".m4v", ".webm", ".avi", ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus")
SKIP_DIRS = {".tts-polyphone", "cache", "listen", "failed", "fixed", "__pycache__", ".git", "node_modules"}
LOCK = threading.RLock()            # skill 模組的全域設定（讀音標準）不是執行緒安全的：呼叫時一律上鎖
HAN = re.compile(r"[㐀-鿿豈-﫿\U00020000-\U0003ffff]")
KIND_LABEL = {"ai-low": "AI 信心低", "ai-diff": "AI 與其他來源意見不同", "conflict": "詞表與 AI 衝突",
              "verify-wrong": "自動判讀：唸錯", "verify-unsure": "自動判讀：無法確定",
              "media-listen": "原片只供試聽（L3）", "c-wrong": "重配音自驗：唸錯", "c-unsure": "重配音自驗：無法確定",
              "synth-fail": "參考音合成失敗"}
SYNTH_FAIL = "參考音合成失敗"        # 1.2.1：skill 對合成不到參考音的地方的標示（media_note）；這些地方沒有自動判讀，列試聽
_CORE = None                        # check() 通過時載入的 skill 模組（掃描時用它的副檔名清單）
# 臨時套件（skill 的 references/workflow.md 的 UV 指令，依步驟分成兩組）
UV_BASE = ["run", "--no-project", "--python", "3.12"]
PKG_DETECT = ["g2pw==0.1.2", "transformers<5", "onnxruntime", "torch"]
PKG_AUDIO = ["edge-tts==7.3.1", "librosa"]


# ---------------------------------------------------------------- 版號與位置
def parse_version(v) -> tuple:
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def tool_home() -> Path:
    """本工具的資料夾：TTS_POLYPHONE_PROOFREAD_HOME，沒有就用系統預設位置（不在共用區、不在 skill 裡）。"""
    env = os.environ.get("TTS_POLYPHONE_PROOFREAD_HOME")
    if env:
        return Path(env)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "tts-polyphone-proofread"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "tts-polyphone-proofread"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "tts-polyphone-proofread"


def tool_config(home: Path) -> dict:
    try:
        d = json.loads((home / "config.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def skill_candidates(home: Path = None) -> list:
    out = []
    if os.environ.get("TTS_POLYPHONE_SKILL"):
        out.append(Path(os.environ["TTS_POLYPHONE_SKILL"]))
    if home is not None and tool_config(home).get("skill"):
        out.append(Path(tool_config(home)["skill"]))
    out += [Path.home() / ".claude" / "skills" / "tts-polyphone", Path.home() / ".codex" / "skills" / "tts-polyphone"]
    return out


def skill_version(skill: Path):
    try:
        m = VERSION_RE.search((skill / "SKILL.md").read_text(encoding="utf-8"))
    except OSError:
        return None
    return m.group(1) if m else None


def load_module(skill: Path):
    """import skill 的 scripts/polyphone.py（不在 skill 目錄留下 __pycache__）。"""
    path = skill / "scripts" / "polyphone.py"
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("tts_polyphone_core", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check(home: Path = None, skill: str = None) -> dict:
    """找 skill 並檢查版號與介面。回傳 {ok, message, skill, version, core}（core＝import 好的模組，只在 ok 時有）。"""
    cands = [Path(skill)] if skill else skill_candidates(home)
    found = [c for c in cands if (c / "SKILL.md").is_file() and (c / "scripts" / "polyphone.py").is_file()]
    if not found:
        return {"ok": False, "message": "找不到 tts-polyphone（%s 以上）。請先把 tts-polyphone skill 裝到 Claude Code 或 Codex，"
                                        "再執行本工具的安裝程式。" % MIN_SKILL, "skill": None, "version": None}
    sk = found[0].resolve()
    ver = skill_version(sk)
    if parse_version(ver) < parse_version(MIN_SKILL):
        return {"ok": False, "skill": str(sk), "version": ver,
                "message": "tts-polyphone 版本太舊（%s）：讀音校正 %s 需要 tts-polyphone %s 以上。請先把 tts-polyphone skill 更新到 %s 以上，"
                           "再開啟（或重新執行本工具的安裝程式）。" % (ver or "看不出版號", TOOL_VERSION, MIN_SKILL, MIN_SKILL)}
    try:
        core = load_module(sk)
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "skill": str(sk), "version": ver, "message": "tts-polyphone 的程式載入失敗（%s）" % type(ex).__name__}
    miss = [n for n in INTERFACE if not hasattr(core, n)]
    if not miss:
        try:
            med = media_of(core)
            miss = ["media." + n for n in MEDIA_INTERFACE if not hasattr(med, n)]
        except Exception:  # noqa: BLE001
            miss = ["scripts/media.py"]
    if miss:
        return {"ok": False, "skill": str(sk), "version": ver,
                "message": "tts-polyphone %s 與本工具不相容（少了 %s）。請到發布頁下載相容的讀音校正版本。" % (ver, "、".join(miss[:5]))}
    global _CORE
    _CORE = core
    return {"ok": True, "skill": str(sk), "version": ver, "core": core, "message": "tts-polyphone %s" % ver}


_MEDIA = {}


def media_of(core):
    """skill 的 scripts/media.py（skill 自己的 media_module() 依路徑載入；它的全域 C 要指向 polyphone 模組）"""
    k = id(core)
    if k not in _MEDIA:
        with LOCK:
            m = core.media_module()
            m.C = core
            _MEDIA[k] = m
    return _MEDIA[k]


def public(res: dict) -> dict:
    return {k: v for k, v in res.items() if k != "core"}


# ---------------------------------------------------------------- 小工具
def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def file_sha(p: Path):
    try:
        return sha256_bytes(p.read_bytes())
    except OSError:
        return None


def read_text(p: Path) -> str:
    with open(p, encoding="utf-8", newline="") as f:
        return f.read()


def key_of(p) -> str:
    return hashlib.sha1(str(p).encode("utf-8")).hexdigest()[:16]


def now_iso() -> str:
    from datetime import datetime
    return datetime.now().astimezone().isoformat(timespec="seconds")


def iso_ts(s):
    """ISO 8601 時間（本工具的 +08:00 或瀏覽器的 …Z）→ epoch 秒；不是時間 → None"""
    from datetime import datetime
    try:
        t = datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t.timestamp() if t.tzinfo else None


def stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def console_python() -> str:
    """子行程用的 python：服務本身是 pythonw（沒有主控台）時，改用同目錄的 python.exe（子行程另外不開視窗）"""
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe" and (py.parent / "python.exe").exists():
        return str(py.parent / "python.exe")
    return str(py)


def ctx_escape(s: str) -> str:
    """上下文條件的 regex：跳脫特殊字，空白寫成 \\x20（skill 以空白分隔前／後條件）"""
    return "".join("\\x%02x" % ord(c) if c.isspace() and ord(c) < 256 else ("\\s" if c.isspace() else re.escape(c)) for c in s)


# ---------------------------------------------------------------- 工作資料夾
def _txts(d: Path) -> list:
    try:
        return sorted(p for p in d.glob("*.txt") if p.is_file() and not p.name.endswith(".tts.txt"))
    except OSError:
        return []


def _subdirs(d: Path) -> list:
    try:
        return sorted(x for x in d.iterdir() if x.is_dir() and x.name not in SKIP_DIRS and not x.name.startswith("."))
    except OSError:
        return []


def read_json_dict(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _exts(core, name: str, fallback: tuple) -> tuple:
    c = core if core is not None else _CORE
    v = getattr(c, name, None) if c is not None else None
    return tuple(x.lower() for x in v) if v else fallback


def report_of(rep: Path, workdir: Path) -> dict:
    """一個 report 目錄 → verify、detect、快取、verify-meta（只讀；沒有的回 None）"""
    meta = read_json_dict(rep / "verify-meta.json")
    verify = rep / "verify.tsv"
    detect = Path(meta["detect"]) if isinstance(meta.get("detect"), str) and Path(meta["detect"]).is_file() else rep / "detect.tsv"
    cache = Path(meta["cache"]) if isinstance(meta.get("cache"), str) and Path(meta["cache"]).is_dir() else workdir / "cache"
    return {"verify": verify if verify.is_file() else None, "detect": detect if detect.is_file() else None,
            "cache": cache if cache.is_dir() else None, "meta": meta}


def scan_media(folder: Path, core=None, script_stems=()) -> dict:
    """影片／音檔＋同名字幕（1.1.0）：資料夾本身（不含子資料夾，同 skill 的 media import <資料夾>）裡的媒體檔，
    與 .tts-polyphone/media/manifest.json 列的匯入 → {root, items（已匯入）, pending（要先匯入）, problems}。只讀。"""
    sub_ext, med_ext = _exts(core, "SUB_EXTS", SUB_EXT), _exts(core, "MEDIA_EXTS", MEDIA_EXT)
    workdir = folder / ".tts-polyphone"
    root = workdir / "media"
    imported = {}
    for x in read_json_dict(root / "manifest.json").get("items") or []:
        if isinstance(x, dict) and isinstance(x.get("stem"), str) and isinstance(x.get("dir"), str) and "/" not in x["dir"] and "\\" not in x["dir"]:
            mj = read_json_dict(root / x["dir"] / "media.json")
            if isinstance(mj.get("media"), dict) and isinstance(mj.get("subs"), dict):
                imported[x["stem"]] = (root / x["dir"], mj, x)
    try:
        files = sorted(p for p in folder.iterdir() if p.is_file())
    except OSError:
        files = []
    items, pending, problems = [], [], []
    for m in files:
        if m.suffix.lower() not in med_ext or m.stem in script_stems:     # 稿件自己的合成音檔（1.0.0 的工作資料夾）不算
            continue
        subs = [p for p in files if p.suffix.lower() in sub_ext and p.stem == m.stem]
        if len(subs) > 1:
            problems.append("%s 有多個同名字幕（%s）：只留一個再開啟" % (m.name, "、".join(p.name for p in subs)))
            continue
        if not subs:
            continue
        sub = subs[0]
        rec = imported.get(m.stem)
        why = "還沒匯入"
        if rec:
            mj = rec[1]
            try:
                same = (mj["media"].get("name") == m.name and mj["media"].get("size") == m.stat().st_size
                        and mj["subs"].get("name") == sub.name and mj["subs"].get("sha256") == file_sha(sub))
            except OSError:
                same = False
            if same:
                items.append(media_item(folder, rec[0], mj, m, sub))
                continue
            why = "影片或字幕在上次匯入之後改過，要重新匯入"
        pending.append({"stem": m.stem, "media": m, "subs": sub, "why": why, "has_video": m.suffix.lower() in
                        (".mp4", ".mkv", ".mov", ".m4v", ".webm", ".avi")})
    return {"root": root, "items": items, "pending": pending, "problems": problems}


def media_item(folder: Path, d: Path, mj: dict, media: Path, subs: Path) -> dict:
    """一個已匯入的影片 → 一份「稿件」（原文稿＝匯入產生的 <檔名>.txt；聲音＝匯入的 16 kHz wav）＋它自己的報告"""
    stem = mj.get("stem") or media.stem
    workdir = folder / ".tts-polyphone"
    rep = report_of(d / "report", workdir)
    crep = report_of(d / "fix" / "report", workdir)
    rd = d / (stem + ".readings.tsv")
    wav = d / (stem + ".audio.wav")
    return {"txt": d / (stem + ".txt"), "stem": stem, "unit": d.name, "readings": rd if rd.is_file() else None,
            "audio": wav if wav.is_file() else None, "subs": subs, "verify": rep["verify"], "detect": rep["detect"],
            "cache": rep["cache"] or crep["cache"], "meta": rep["meta"], "cverify": crep["verify"], "cmeta": crep["meta"],
            "media": {"dir": d, "path": media, "name": media.name, "subs": subs.name, "format": (mj.get("subs") or {}).get("format"),
                      "has_video": bool((mj.get("media") or {}).get("has_video")), "duration": (mj.get("media") or {}).get("duration"),
                      "background": bool((mj.get("background") or {}).get("detected")), "voice": mj.get("voice") or None,
                      "verify": mj.get("verify") or None, "imported_at": mj.get("imported_at"), "sentences": mj.get("sentences")}}


def scan(folder: Path, core=None) -> dict:
    """工作資料夾 → 稿件、標註檔、verify 結果、音檔、字幕的位置，以及影片＋字幕的匯入（只讀）。
    每份稿件帶自己的 verify／detect／快取（1.0.0 的稿件共用資料夾的 .tts-polyphone/report/；影片用自己的匯入目錄）。"""
    folder = folder.resolve()
    workdir = folder / ".tts-polyphone"
    txts = _txts(folder)
    for d in _subdirs(folder):
        txts += _txts(d)
    rep = report_of(workdir / "report", workdir)
    dirs = [folder] + _subdirs(folder)
    aud_ext, sub_ext = AUDIO_EXT, _exts(core, "SUB_EXTS", SUB_EXT)
    scripts = []
    for t in txts:
        stem = t.stem
        aud = next((d / (stem + e) for d in dirs for e in aud_ext if (d / (stem + e)).is_file()), None)
        sub = next((d / (stem + e) for d in dirs for e in sub_ext if (d / (stem + e)).is_file()), None)
        rd = t.with_name(stem + ".readings.tsv")
        scripts.append({"txt": t, "stem": stem, "unit": t.parent.name, "readings": rd if rd.is_file() else None,
                        "audio": aud, "subs": sub, "verify": rep["verify"], "detect": rep["detect"], "cache": rep["cache"],
                        "meta": rep["meta"], "cverify": None, "cmeta": {}, "media": None})
    media = scan_media(folder, core, {s["stem"] for s in scripts})
    scripts += media["items"]
    return {"folder": folder, "workdir": workdir, "scripts": scripts, "verify": rep["verify"], "detect": rep["detect"],
            "cache": rep["cache"], "meta": rep["meta"], "media": media}


def is_workspace(s: dict) -> bool:
    """可以開啟：稿件＋（AI 標註檔或 verify 結果），或有影片／音檔＋同名字幕（匯入過或還沒匯入都算）"""
    return bool(any(x["verify"] or x["readings"] for x in s["scripts"]) or s["media"]["pending"] or s["media"]["items"])


def resolve_folder(p: str, core=None):
    """傳進來的路徑 → 工作資料夾：資料夾本身、檔案所在資料夾；上一層有 .tts-polyphone/ 時是上一層（例 text/ 或 .tts-polyphone/ 的上一層）。
    要有稿件（*.txt）＋（AI 標註檔 <稿>.readings.tsv 或 verify 結果 .tts-polyphone/report/verify.tsv），
    或有影片／音檔＋同名字幕（SRT／VTT／ASS／SSA／SBV／LRC；1.1.0）。對影片檔本身按右鍵也可以（開它所在的資料夾）。"""
    try:
        path = Path(p)
        base = path if path.is_dir() else path.parent
        if base.name == ".tts-polyphone":
            base = base.parent
        elif base.parent.name == ".tts-polyphone" or base.parent.parent.name == ".tts-polyphone":   # .tts-polyphone/media/<檔名>/
            base = next(x for x in base.parents if x.name == ".tts-polyphone").parent
        order = (base,)
        if not (base / ".tts-polyphone").is_dir() and (base.parent / ".tts-polyphone").is_dir():
            order = (base.parent, base)       # 例：對 text/ 按右鍵，工作目錄在上一層（只有上一層真的是工作資料夾才往上找）
        for c in order:
            s = scan(c, core)
            if is_workspace(s):
                return s["folder"]
    except (OSError, ValueError, StopIteration):
        return None
    return None


def fixed_outputs(folder: Path, stem: str) -> list:
    """<資料夾>/fixed/ 裡這支影片的輸出（<檔名>.* 與 <檔名>-2.* …）→ [{name, size, mtime}]（只讀）"""
    out = []
    pat = re.compile(r"^%s(?:-\d+)?\." % re.escape(stem))
    try:
        for p in sorted((folder / "fixed").iterdir()):
            if p.is_file() and pat.match(p.name):
                st = p.stat()
                out.append({"name": p.name, "size": st.st_size, "mtime": st.st_mtime})
    except OSError:
        pass
    return out


# ---------------------------------------------------------------- 字幕時間
def cue_spans(sub_path: Path, text: str, core=None) -> list:
    """字幕條目依序對到原文 → [(起字, 迄字, 起秒, 迄秒)]（比對時忽略空白；對不到的條目略過）。
    字幕用 skill 的字幕格式層讀（SRT／VTT／ASS／SSA／SBV／LRC；標籤、ruby、實體都由 skill 處理）。"""
    c = core if core is not None else _CORE
    try:
        doc = c.sub_load(str(sub_path))
    except Exception:  # noqa: BLE001  —— 讀不了（編碼要指定等）就不給時間，不猜
        return []
    cues = []
    for k, q in enumerate(doc.cues):
        end = q.end if q.end is not None else (doc.cues[k + 1].start if k + 1 < len(doc.cues) else q.start + 3.0)
        cues.append([q.start, end, q.text])
    idx = [i for i, c in enumerate(text) if not c.isspace()]
    flat = "".join(text[i] for i in idx)
    out, at = [], 0
    for a, b, s in cues:
        s = re.sub(r"\s+", "", s)
        if not s:
            continue
        k = flat.find(s, at)
        if k < 0:
            continue
        out.append((idx[k], idx[k + len(s) - 1] + 1, a, b))
        at = k + len(s)
    return out


# ---------------------------------------------------------------- 播放範圍（1.2.3）
SNAP_LEAD = 0.03      # 靜音校正過的句子開頭往前多留 30 ms（開頭的前導不超過 0.1 秒）
SNAP_TAIL = 0.03      # 結尾往後多留 30 ms（最後一個字的尾音不切掉）
SYN_LEAD = 0.03       # 整段合成裡切出一句：第一個字的時間戳往前 30 ms
SYN_TAIL = 0.06       # 最後一個字的時間戳結束後 60 ms


def soft_gap(text: str, a: int, b: int) -> bool:
    """text[a:b]（a > b 時對調）只有標點與空白：字幕條目和句子的邊界差這幾個字仍算對齊（例 。」）"""
    if a > b:
        a, b = b, a
    return not any(c.isalnum() or HAN.match(c) for c in text[a:b])


def unit_span(mp3: str, ua: int, ub: int):
    """合成音（verify 快取的 mp3＋同名 .json 的字級時間戳）裡第 ua～ub 字（不含 ub）的 (起秒, 迄秒)；
    這段就是整個合成單位 → None（整個檔都播）；沒有時間戳或對不上 → False"""
    try:
        j = json.loads(Path(mp3).with_suffix(".json").read_text(encoding="utf-8"))
        unit, words = j["text"], j["words"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if not (0 <= ua < ub <= len(unit)):
        return False
    if soft_gap(unit, 0, ua) and soft_gap(unit, ub, len(unit)):
        return None
    t0 = t1 = None
    cur = 0
    for w in words:
        try:
            st, du, wt = float(w[0]), float(w[1]), str(w[2])
        except (IndexError, TypeError, ValueError):
            return False
        i = unit.find(wt, cur) if wt else -1
        if i < 0:
            continue
        cur = i + len(wt)
        if i < ub and cur > ua:
            if t0 is None:
                t0 = st
            t1 = st + du
    if t0 is None or t1 is None or t1 <= t0:
        return False
    return round(max(0.0, t0 - SYN_LEAD), 3), round(t1 + SYN_TAIL, 3)


# ---------------------------------------------------------------- 讀 review check 的結果
def md_rows(md: str, heading: str) -> list:
    """skill 的 markdown 表格（md_table：| 以 \\| 跳脫）→ [[欄…]]；找不到或「（無）」→ []"""
    lines = md.splitlines()
    try:
        k = next(i for i, ln in enumerate(lines) if ln.startswith(heading))
    except StopIteration:
        return []
    rows, started = [], False
    for ln in lines[k + 1:]:
        if ln.startswith("## "):
            break
        if ln.startswith("|"):
            if not started:
                started = True          # 表頭
                continue
            if re.match(r"^\|(---\|)+$", ln):
                continue
            cells = [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", ln)[1:-1]]
            rows.append(cells)
    return rows


class SkillRunner:
    """執行 skill 的子指令（同一個 Python、-X utf8 -I -B）；工作目錄是本工具的資料夾，不在稿件資料夾留檔。"""

    def __init__(self, skill: Path, cwd: Path):
        self.core = skill / "scripts" / "polyphone.py"
        self.cwd = cwd

    def cmd(self, args: list, pkgs=None) -> list:
        """skill 的指令列：沒有臨時套件 → 本工具的 Python；要臨時套件（pkgs）→ uv run --no-project --with …（找不到 uv → None）"""
        tail = ["-X", "utf8", "-I", "-B", str(self.core)] + [str(a) for a in args]
        if not pkgs:
            return [console_python()] + tail
        uv = uv_bin()
        if not uv:
            return None
        w = []
        for p in pkgs:
            w += ["--with", p]
        return [uv] + UV_BASE + w + ["python"] + tail

    def env(self) -> dict:
        return dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")

    on_run = None        # 1.2.6：診斷記錄（服務設定）：on_run(指令, exit, 毫秒, stdout, stderr)

    def run(self, args: list, timeout: float = 120) -> tuple:
        cmd = self.cmd(args)
        self.cwd.mkdir(parents=True, exist_ok=True)
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        t0 = time.time()
        try:
            p = subprocess.run(cmd, cwd=str(self.cwd), capture_output=True, timeout=timeout, env=self.env(), stdin=subprocess.DEVNULL, **kw)
        except subprocess.TimeoutExpired:
            if SkillRunner.on_run:
                SkillRunner.on_run(cmd, "timeout", round((time.time() - t0) * 1000), "", "")
            raise
        dec = lambda b: b.decode("utf-8", "replace").replace("\r\n", "\n")  # noqa: E731
        out, err = dec(p.stdout), dec(p.stderr)
        if SkillRunner.on_run:
            try:
                SkillRunner.on_run(cmd, p.returncode, round((time.time() - t0) * 1000), out, err)
            except Exception:  # noqa: BLE001  —— 記錄失敗不影響工作
                pass
        return p.returncode, out, err


# ---------------------------------------------------------------- 影片＋字幕要用到的外部程式
def uv_bin():
    """uv（跑臨時套件）：環境變數 TTS_POLYPHONE_UV（完整路徑）→ PATH；沒有 → None"""
    e = os.environ.get("TTS_POLYPHONE_UV", "").strip()
    if e:
        return e if Path(e).is_file() else None
    return shutil.which("uv")


MODEL_FILES = ("version", "g2pw.onnx", "config.py", "POLYPHONIC_CHARS.txt", "MONOPHONIC_CHARS.txt")   # skill 1.1.0 沒有 model_missing 時的備用清單


def model_missing(d, core=None) -> list:
    """g2pW 模型目錄缺哪些必要檔（skill 1.1.1 起用 skill 的 model_missing；1.1.0 用同一份清單）"""
    c = core if core is not None else _CORE
    f = getattr(c, "model_missing", None) if c is not None else None
    if f:
        return list(f(str(d)))
    p = Path(d)
    return [x for x in MODEL_FILES if not (p / x).is_file()] if p.is_dir() else list(MODEL_FILES)


def model_default(core=None):
    """skill 的預設位置（共用區 models/G2PWModel；skill 1.1.1 的 model download 放這裡）"""
    c = core if core is not None else _CORE
    if c is None:
        return None
    try:
        with LOCK:
            return Path(c.model_default()) if hasattr(c, "model_default") else Path(c.tts_home()) / "models" / "G2PWModel"
    except Exception:  # noqa: BLE001  —— 共用區設定錯（例如在 skill 目錄裡）：沒有預設位置
        return None


def model_can_download(core=None, version=None) -> dict:
    """skill 有沒有 model download（1.1.1 起）→ {ok, why}"""
    c = core if core is not None else _CORE
    if c is not None and hasattr(c, "cmd_model_download") and hasattr(c, "G2PW_MODEL_URL"):
        return {"ok": True, "why": None}
    return {"ok": False, "why": "要先把 tts-polyphone skill 更新到 1.1.1 以上（目前 %s），才能從這裡下載 g2pW 模型；"
                                "已經有模型的話可以按「指定現有模型資料夾」。" % (version or "看不出版號")}


def model_candidates(home: Path, folder: Path, core=None) -> list:
    """detect 要的 g2pW 模型目錄，依序：本工具 config.json 的 g2pw_model → 環境變數 TTS_POLYPHONE_G2PW_MODEL →
    <資料夾>/.tts-polyphone/models/G2PWModel（1.1.0 的位置）→ skill 的預設位置（共用區 models/G2PWModel）"""
    out = []
    v = str(tool_config(home).get("g2pw_model") or "").strip() if home else ""
    if v:
        out.append((Path(v), "工具設定（config.json 的 g2pw_model）"))
    v = os.environ.get("TTS_POLYPHONE_G2PW_MODEL", "").strip()
    if v:
        out.append((Path(v), "環境變數 TTS_POLYPHONE_G2PW_MODEL"))
    if folder:
        out.append((Path(folder) / ".tts-polyphone" / "models" / "G2PWModel", "這個資料夾的 .tts-polyphone/models/G2PWModel"))
    d = model_default(core)
    if d is not None:
        out.append((d, "tts-polyphone 的預設位置（共用區 models/G2PWModel）"))
    return out


def model_state(home: Path, folder: Path, core=None) -> dict:
    """→ {ok, dir, source, notes}：取第一個完整的；設定了但不完整的寫進 notes（不悄悄當成有）"""
    notes = []
    for d, src in model_candidates(home, folder, core):
        miss = model_missing(d, core)
        if not miss:
            return {"ok": True, "dir": d, "source": src, "notes": notes}
        if src.startswith(("工具設定", "環境變數")):
            notes.append("%s指的資料夾%s，沒有使用" % (src, "不存在" if not d.is_dir() else "不完整（缺 %s）" % "、".join(miss)))
    return {"ok": False, "dir": None, "source": None, "notes": notes}


def g2pw_model(home: Path, folder: Path, core=None):
    """detect 要的 g2pW 模型目錄（model_state 的順序；沒有完整的 → None）"""
    return model_state(home, folder, core)["dir"]


def set_tool_config(home: Path, key: str, value) -> None:
    """改本工具 config.json 的一個鍵（其他鍵照舊；暫存檔＋os.replace，寫到一半不會壞掉）"""
    cfg = tool_config(home)
    cfg[key] = value
    p = Path(home) / "config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(".~config.%d.tmp" % os.getpid())
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def path_label(p) -> str:
    """畫面上顯示的位置：家目錄底下寫成 ~/…，其他只留最後三層（畫面不出現本機的完整路徑）"""
    if not p:
        return ""
    p = Path(p)
    try:
        return "~/" + p.resolve().relative_to(Path.home().resolve()).as_posix()
    except (ValueError, OSError):
        parts = p.parts[-3:]
        return "…/" + "/".join(parts)


def pick_folder(title: str) -> tuple:
    """開系統的「選資料夾」視窗 → ("ok", 路徑)／("cancel", None)／("unavailable", 原因)。
    TTSPROOF_PICK_FOLDER（測試用）：不開視窗，直接當成選了這個路徑（空字串＝按了取消）。"""
    if "TTSPROOF_PICK_FOLDER" in os.environ:
        v = os.environ["TTSPROOF_PICK_FOLDER"]
        return ("ok", v) if v else ("cancel", None)
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        if sys.platform == "win32":
            import base64
            ps = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8\n"
                  "Add-Type -AssemblyName System.Windows.Forms\n"
                  "$o = New-Object System.Windows.Forms.Form -Property @{TopMost = $true; ShowInTaskbar = $false; Opacity = 0; Width = 1; Height = 1}\n"
                  "$o.Show(); $o.Activate()\n"
                  "$d = New-Object System.Windows.Forms.FolderBrowserDialog\n"
                  "$d.Description = '%s'\n$d.ShowNewFolderButton = $false\n"
                  "$r = $d.ShowDialog($o)\n$o.Close()\n"
                  "if ($r -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write($d.SelectedPath) }\n" % title.replace("'", "''"))
            cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass",
                   "-EncodedCommand", base64.b64encode(ps.encode("utf-16-le")).decode("ascii")]
        elif sys.platform == "darwin":
            cmd = ["osascript", "-e", 'POSIX path of (choose folder with prompt "%s")' % title.replace('"', "'")]
        elif shutil.which("zenity"):
            cmd = ["zenity", "--file-selection", "--directory", "--title", title]
        else:
            return "unavailable", "這個系統沒有可以叫出的「選資料夾」視窗：請在下面貼上資料夾路徑"
        p = subprocess.run(cmd, capture_output=True, timeout=900, stdin=subprocess.DEVNULL, **kw)
    except (OSError, subprocess.TimeoutExpired) as ex:
        return "unavailable", "叫不出「選資料夾」視窗（%s）：請在下面貼上資料夾路徑" % type(ex).__name__
    out = p.stdout.decode("utf-8", "replace").strip()
    return ("ok", out.rstrip("/") if len(out) > 1 else out) if p.returncode == 0 and out else ("cancel", None)


def ffmpeg_state(core) -> dict:
    """ffmpeg／ffprobe 找得到嗎（用 skill 的找法：TTS_POLYPHONE_FFMPEG → PATH）→ {ok, hint}"""
    try:
        with LOCK:
            core.ffmpeg_bin("ffmpeg")
            core.ffmpeg_bin("ffprobe")
        return {"ok": True, "hint": None}
    except core.NoFfmpeg as ex:
        return {"ok": False, "hint": "沒有 ffmpeg：" + str(ex).strip()}


UV_HINT = ("要 uv 才能執行需要臨時套件的步驟（detect 的 g2pW、比對原聲音、C 整支重配音的 edge-tts 與 librosa）：照 tts-polyphone 的 "
           "references/workflow.md 安裝 uv（Windows `winget install astral-sh.uv`、macOS `brew install uv`），裝好後重新整理。本工具不會自動安裝。")
# ---------------------------------------------------------------- 教育部辭典（1.2.8，要 skill 1.2.6 的 moe download）
def moe_can_download(core=None, version=None) -> dict:
    """skill 有沒有 moe download（1.2.6 起）→ {ok, why}"""
    c = core if core is not None else _CORE
    if c is not None and hasattr(c, "cmd_moe_download") and hasattr(c, "MOE_HOME") and hasattr(c, "moe_find"):
        return {"ok": True, "why": None}
    return {"ok": False, "why": "要先把 tts-polyphone skill 更新到 1.2.6 以上（目前 %s），才能從這裡下載教育部辭典；"
                                "也可以照 tts-polyphone 的 references/detect-data.md 手動下載、建索引。" % (version or "看不出版號")}


def moe_state(core, folder) -> dict:
    """detect 會用的教育部索引（skill 的找法：專案 <資料夾>/.tts-polyphone/moe/index.json → 共用區 moe/index.json）
    → {ok, index, source, versions, built_at, review, download}。skill 1.2.5 以前：只看專案的位置"""
    c = core if core is not None else _CORE
    wd = str(Path(folder) / ".tts-polyphone") if folder else None
    p, src = None, None
    try:
        with LOCK:
            if c is not None and hasattr(c, "moe_find"):
                p, src = c.moe_find(None, wd)
            elif wd and (Path(wd) / "moe" / "index.json").is_file():
                p, src = str(Path(wd) / "moe" / "index.json"), "專案（<workdir>/moe/index.json）"
    except Exception:  # noqa: BLE001  —— 共用區設定錯：當成沒有
        p, src = None, None
    meta = None
    if p and Path(p).is_file() and c is not None and hasattr(c, "moe_index_meta"):
        meta = c.moe_index_meta(p)
    elif p and Path(p).is_file():
        meta = {}
    ok = bool(p) and Path(p).is_file() and meta is not None
    srcs = (meta or {}).get("sources") or {}
    return {"ok": ok, "index": Path(p) if ok else None, "source": src if ok else None,
            "versions": {k: (srcs.get(k) or {}).get("version") for k in ("dict", "concised")} if ok else {},
            "built_at": (meta or {}).get("built_at") if ok else None, "review": bool((srcs.get("review") or {}).get("file")) if ok else False,
            "download": (meta or {}).get("download") if ok else None}


def moe_index(core, folder):
    """detect 要給的 --moe：有索引 → 路徑；沒有 → "none"（只用 g2pW，和 1.2.7 一樣）"""
    st = moe_state(core, folder)
    return str(st["index"]) if st["ok"] else "none"


MOE_HINT = ("讀音標準 moe-strict（只認教育部讀音）要教育部辭典：按「教育部辭典…」→「下載教育部辭典…」，從教育部「國語辭典公眾授權網」"
            "下載到這台電腦並建索引（先顯示來源、授權、出處、大小、位置，你同意後才下載）。")


MODEL_HINT = ("找不到 g2pW 模型（detect 要用，約 562 MB）：按「下載 g2pW 模型」從 g2pW 作者發布的官方來源下載到這台電腦"
              "（先顯示來源、授權、大小、位置，你確認後才下載）；已經有模型的話按「指定現有模型資料夾」。")


def plan_state(core, ns, d: Path, stem: str) -> dict:
    """修正計畫 <匯入目錄>/<檔名>.fix.tsv 過期了沒（skill 的算法：目前詞表與政策表的雜湊、原文稿的雜湊，和檔頭比）"""
    p = d / (stem + ".fix.tsv")
    if not p.is_file():
        return {"exists": False, "stale": False}
    med = media_of(core)
    with LOCK:
        head, rows = med.read_plan(str(p))
        lex, _ = med.lexicon_hash(ns)
    txt = file_sha(d / (stem + ".txt"))
    head = head or {}
    stale = head.get("lexicon_sha256") != lex or head.get("text_sha256") != txt
    return {"exists": True, "stale": bool(stale), "created_at": head.get("created_at"), "rows": len(rows),
            "why": ("詞表在上次產生修正計畫之後改過" if head.get("lexicon_sha256") != lex else "原文稿改過") if stale else None}


# ---------------------------------------------------------------- 一份工作資料夾
class Workspace:
    """一份工作資料夾在某個讀音標準下的「要確認的地方」。core＝skill 的 polyphone 模組。"""

    def __init__(self, core, skill: Path, folder: Path, state: Path):
        self.core, self.skill, self.state = core, Path(skill), state
        self.info = scan(folder, core)
        self.folder = self.info["folder"]
        self.runner = SkillRunner(self.skill, state / "work")
        meta = self.info["meta"]
        self.voice = meta.get("voice") or DEFAULT_VOICE
        self.rate = meta.get("rate") or DEFAULT_RATE
        self.refs = core.load_refs(core.DEFAULT_REFS)

    # ---- skill 的參數物件（四層詞表；不給專案詞表）
    def ns(self, standard="common"):
        import argparse as ap
        cfg = {}
        try:
            cfg, _ = self.core.load_config(str(self.info["workdir"]))
        except Exception:  # noqa: BLE001
            cfg = {}
        lay = cfg.get("layers") or ",".join(self.core.LAYERS[:3])
        layers = [x.strip() for x in (lay if isinstance(lay, str) else ",".join(lay)).split(",") if x.strip() in self.core.LAYERS]
        return ap.Namespace(layers=[x for x in layers if x != "project"] or list(self.core.LAYERS[:3]), lexicon="", policy="",
                            workdir=str(self.info["workdir"]), refs=self.core.DEFAULT_REFS, risk=self.core.DEFAULT_RISK,
                            standard=standard)

    def default_standard(self) -> str:
        try:
            cfg, _ = self.core.load_config(str(self.info["workdir"]))
        except Exception:  # noqa: BLE001
            cfg = {}
        s = cfg.get("standard")
        return s if s in self.core.STANDARDS else "common"

    def moe_available(self) -> bool:
        ds = {s["detect"] for s in self.info["scripts"] if s["detect"]} or ({self.info["detect"]} if self.info["detect"] else set())
        return bool(ds) and all(self.core.detect_moe_used(str(d)) for d in ds)

    def moe_recompute(self) -> dict:
        """1.2.8：detect 不是用教育部索引做的地方 → {stems: [{stem, txt, detect}]（影片：可以用 detect --g2pw-from 重算，不跑 g2pW）,
        other: [稿件名]（稿件資料夾共用的 detect：由 skill 指令產生，這裡不重算）}"""
        stems, other, seen = [], [], set()
        for s in self.info["scripts"]:
            d = s["detect"]
            if not d or d in seen:
                continue
            seen.add(d)
            if self.core.detect_moe_used(str(d)):
                continue
            if s.get("media") and Path(s["txt"]).is_file():
                stems.append({"stem": s["stem"], "txt": Path(s["txt"]), "detect": Path(d)})
            else:
                other.append(s["stem"])
        return {"stems": stems, "other": other}

    # ---- 主要：逐處列出要確認的地方
    def build(self, standard: str) -> dict:
        """→ {scripts, items, problems}；standard 是 moe-strict 但沒有教育部資料 → 拋 NoMoe（不悄悄退回 common）"""
        core = self.core
        if standard == "moe-strict" and not self.moe_available():
            raise core.NoMoe("沒有教育部資料，無法用嚴格模式（moe-strict）：這份的 detect 不是用教育部索引產生的。"
                             "照 tts-polyphone 的 references/detect-data.md 建索引後重跑 detect、verify，或改用 common。")
        with LOCK:
            core.STANDARD = standard
            ns = self.ns(standard)
            rows = core.lexicon_rows(ns)
            rules = core.policy_rows(ns)
            vcache, dcache = {}, {}

            def vload(p):
                if p not in vcache:
                    vcache[p] = core.tsv_rows(str(p), core.VERIFY_COLS) if p else []
                return vcache[p]

            def dload(p):
                if p not in dcache:
                    dr = core.tsv_rows(str(p), core.DETECT_COLS_MIN) if p else []
                    dcache[p] = (dr, {(r["unit"], r["page"], r["sent"], r["pos"]): r for r in dr})
                return dcache[p]
            scripts, items, problems = [], [], []
            for si, s in enumerate(self.info["scripts"]):
                if s["media"] and not s["verify"] and not s["readings"] and not s["cverify"]:
                    continue                 # 匯入了、還沒檢查：在「影片」區提示，不列出
                try:
                    text = read_text(s["txt"])
                except (OSError, UnicodeDecodeError) as ex:
                    problems.append("%s 讀不到（%s）" % (s["txt"].name, type(ex).__name__))
                    continue
                vrows = vload(s["verify"])
                drows, dkey = dload(s["detect"])
                md = s["media"]
                sc = {"i": si, "name": md["name"] if md else s["txt"].name, "stem": s["stem"], "unit": s["unit"], "chars": len(text),
                      "sha": sha256_bytes(text.encode("utf-8")), "readings": s["readings"].name if s["readings"] else None,
                      "audio": (md["name"] if md else s["audio"].name) if s["audio"] else None,
                      "subs": s["subs"].name if s["subs"] else None, "media": bool(md),
                      "level": ((md.get("verify") or {}).get("level") if md else None), "l3_reason": (s["meta"].get("media") or {}).get("l3_reason") if md else None}
                scripts.append(sc)
                found = {}
                ann = {}
                if s["readings"]:
                    ann, errs = core.load_readings(str(s["readings"]), text, strict_fill=False)
                    rc = self.review_check(s, standard)
                    if rc.get("error"):
                        problems.append(rc["error"])
                    for r in rc.get("listen", []):
                        it = found.setdefault(r["pos"], {"kinds": [], "why": []})
                        it["kinds"].append("ai-low" if r["conf"] == "low" and not r["diff"] else "ai-diff")
                        it["why"] += r["why"]
                    for r in rc.get("conflict", []):
                        it = found.setdefault(r["pos"], {"kinds": [], "why": []})
                        it["kinds"].append("conflict")
                        it["why"].append("詞表 %s、AI %s" % (r["lex"], r["ai"]))
                vmap = {}
                for r in vrows:
                    if r["page"] != s["stem"] or (r["unit"] != s["unit"] and len({x["unit"] for x in vrows}) > 1):
                        continue
                    d = dkey.get((r["unit"], r["page"], r["sent"], r["pos"]), {})
                    r = dict(r, lex_reading=d.get("lex_reading", "-"), moe=d.get("moe", "-"), base=d.get("base", "g2pw"),
                             moe_word=d.get("moe_word", "-"), accept=d.get("accept", "-"))
                    try:
                        pp = int(r["page_pos"])
                    except ValueError:
                        continue
                    if pp >= len(text) or text[pp] != r["char"]:
                        problems.append("%s：verify 第 %s 處對不上目前的稿件（稿件改過？請重跑 verify）" % (s["txt"].name, r["page_pos"]))
                        continue
                    res, exp, acc = core.classify(r, rules)
                    r.update(res=res, exp=exp, acc=sorted(acc))
                    vmap[pp] = r
                    if res in ("wrong", "listen", "fail"):
                        it = found.setdefault(pp, {"kinds": [], "why": []})
                        note = r.get("media_note") if r.get("media_note") not in (None, "", "-") else ""
                        if res == "fail" or SYNTH_FAIL in note:   # 1.2.1：參考音合成失敗＝沒有自動判讀，列試聽（不當判讀結果）
                            it["kinds"].append("synth-fail")
                            it["why"].append("參考音合成失敗，沒有自動判讀，請試聽%s" % ("：" + note if note else "（edge-tts 沒有回音訊；稍後重跑檢查會接著做）"))
                        elif r.get("level") == "L3":      # 原片只供試聽：沒有自動判讀，不顯示 exact／clear／unsure
                            it["kinds"].append("media-listen")
                            it["why"].append("原片只供試聽（L3，沒有自動判讀）：%s" % (r.get("media_note") if r.get("media_note") not in (None, "", "-") else "比對不到原聲音"))
                        else:
                            it["kinds"].append("verify-wrong" if res == "wrong" else "verify-unsure")
                            it["why"].append("TTS 唸成 %s（%s；預期 %s）" % (r["pred"], r["tier"], exp) if res == "wrong"
                                             else "自動判讀無法確定（%s）" % (r.get("dists") or r["tier"]))
                cmap = {}
                for r in vload(s["cverify"]) if s["cverify"] else []:   # C 整支重配音的自驗（<匯入目錄>/fix/report/verify.tsv）
                    if r["page"] != s["stem"]:
                        continue
                    d = dkey.get((r["unit"], r["page"], r["sent"], r["pos"]), {})
                    r = dict(r, lex_reading=d.get("lex_reading", "-"), moe=d.get("moe", "-"), base=d.get("base", "g2pw"),
                             moe_word=d.get("moe_word", "-"), accept=d.get("accept", "-"))
                    try:
                        pp = int(r["page_pos"])
                    except ValueError:
                        continue
                    if pp >= len(text) or text[pp] != r["char"]:
                        continue
                    res, exp, acc = core.classify(r, rules)
                    r.update(res=res, exp=exp, acc=sorted(acc))
                    cmap[pp] = r
                    if res in ("wrong", "listen", "fail"):
                        it = found.setdefault(pp, {"kinds": [], "why": []})
                        it["kinds"].append("c-wrong" if res == "wrong" else "synth-fail" if res == "fail" else "c-unsure")
                        it["why"].append("重配音後自驗：唸成 %s（%s；預期 %s）" % (r["pred"], r["tier"], exp) if res == "wrong"
                                         else "重配音後自驗無法確定（%s）" % (r.get("media_note") if r.get("media_note") not in (None, "", "-") else r["tier"]))
                cov = core.lex_cover(rows, text)
                sents = core.sentences(text)
                tts_text, _ = core.substitute([r for r in rows if r["status"] == "confirmed-wrong"], text)
                spans = cue_spans(s["subs"], text, core) if s["subs"] and not md else []
                if md:       # 1.2.3：匯入的字幕條目（cues.tsv）與 L1 量到的句子時間 → 播放範圍
                    spans = self.media_cues(s)
                stimes = self.sentence_times(s) if md else {}
                l1t = {}
                for r in vmap.values():
                    if r.get("level") == "L1" and str(r.get("sent", "")).isdigit():
                        mt = re.fullmatch(r"\s*(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)\s*", str(r.get("media_time") or ""))
                        if mt and float(mt.group(2)) > float(mt.group(1)):
                            l1t.setdefault(int(r["sent"]), (float(mt.group(1)), float(mt.group(2))))
                dmap = {}
                for r in drows:
                    if r["page"] == s["stem"] and r.get("page_pos", "").isdigit():
                        dmap[int(r["page_pos"])] = r
                for pos in sorted(found):
                    it = self.item(si, s, text, tts_text, sents, spans, pos, found[pos], ann.get(pos), vmap.get(pos),
                                   cov.get(pos), rules, standard, dmap.get(pos), stimes, cmap.get(pos), l1t)
                    items.append(it)
        return {"scripts": scripts, "items": items, "problems": problems + self.info["media"]["problems"]}

    def sentence_times(self, s: dict) -> dict:
        """匯入的 <檔名>.sentences.tsv → {句號: {start, end（校正後）, sub_start, sub_end（字幕時間）, char_from, char_to, quality}}"""
        p = s["media"]["dir"] / (s["stem"] + ".sentences.tsv")
        out = {}
        try:
            for r in self.core.tsv_rows(str(p)):
                x = {"start": float(r["start"]), "end": float(r["end"]), "quality": r.get("time_quality", "")}
                for k in ("sub_start", "sub_end"):
                    x[k] = float(r[k]) if r.get(k) not in (None, "", "-") else None
                for k in ("char_from", "char_to"):
                    x[k] = int(r[k]) if str(r.get(k, "")).isdigit() else None
                out[int(r["sent"])] = x
        except (Exception,):  # noqa: BLE001
            return {}
        return out

    def media_cues(self, s: dict) -> list:
        """匯入的 <檔名>.cues.tsv → [(起字, 迄字, 起秒, 迄秒)]（與 cue_spans 同格式；沒有或讀不了 → []）"""
        p = s["media"]["dir"] / (s["stem"] + ".cues.tsv")
        out = []
        try:
            for r in self.core.tsv_rows(str(p)):
                out.append((int(r["char_from"]), int(r["char_to"]), float(r["start"]), float(r["end"])))
        except (Exception,):  # noqa: BLE001
            return []
        return sorted(out)

    def play_range(self, s, text, n, at, sent, pos, spans, stimes, l1t) -> dict:
        """1.2.3：「影片／音檔／稿件音檔的這一句」與「這句目前的合成」共同的播放範圍（同一段文字）→
        {a, b（原文稿的字）, start, end（原片的秒）, basis, note} 或 None。規則：
        - 這一句剛好是一條（或幾條完整的）字幕：就是這條字幕的時間（影片：匯入時靜音校正過的；校正不到的一邊用字幕時間）。
        - 一條字幕有好幾句：用 verify（L1）比對量到的這一句時間；沒有 L1 → 兩邊都播整條字幕（不用字數比例估的時間）。"""
        lead = len(sent) - len(sent.lstrip())
        a0, b0 = at + lead, at + len(sent.rstrip())
        md = s.get("media")
        st = stimes.get(n) if stimes else None
        if md and st and st.get("char_from") is not None:
            a0, b0 = st["char_from"], st["char_to"]
        if b0 <= a0 or not s.get("audio"):
            return None
        cov = [c for c in spans if c[0] < b0 and c[1] > a0]
        inside = bool(cov) and all((c[0] >= a0 or soft_gap(text, c[0], a0)) and (c[1] <= b0 or soft_gap(text, b0, c[1])) for c in cov)
        dur = (md or {}).get("duration") or 0

        def snapped(side, x):
            """sentences.tsv 的這一邊是不是靜音校正過的（skill：校正不到時是字幕時間 ∓ 0.3 秒）"""
            if not x or x.get(side) is None or x.get("sub_" + side) is None:
                return None
            v, sub = x[side], x["sub_" + side]
            fb = max(0.0, sub - 0.3) if side == "start" else (min(dur, sub + 0.3) if dur else sub + 0.3)
            return (v - SNAP_LEAD if side == "start" else v + SNAP_TAIL) if abs(v - fb) > 0.0015 else sub

        if inside:
            if md and st:
                t0, t1 = snapped("start", st), snapped("end", st)
                if t0 is None or t1 is None:
                    t0, t1 = cov[0][2], cov[-1][3]
            else:
                t0, t1 = cov[0][2], cov[-1][3]
            basis = "cue"
            note = "這一句剛好是%s字幕%s" % ("一條" if len(cov) == 1 else " %d 條" % len(cov), "（匯入時靜音校正過的時間）" if md else "的時間")
        elif md and n in l1t:
            t0, t1 = l1t[n]
            basis, note = "l1", "這條字幕不只一句：用比對原聲音（L1）時量到的這一句時間"
        elif cov:
            a0, b0 = cov[0][0], cov[-1][1]
            t0, t1 = cov[0][2], cov[-1][3]
            if md:        # 整條字幕的頭尾：從這條字幕開頭／結尾的那一句取靜音校正過的時間
                for x in stimes.values():
                    if x.get("char_from") == a0 and snapped("start", x) is not None:
                        t0 = snapped("start", x)
                    if x.get("char_to") == b0 and snapped("end", x) is not None:
                        t1 = snapped("end", x)
            basis = "cues"
            note = "這句和別的句子在同一條字幕裡，沒有可靠的單句時間：%s播整條字幕" % ("兩個按鈕都" if not md or n in l1t else "")
        elif md and st:   # 沒有條目對照（舊的匯入）：只能用估計的時間，畫面寫明
            t0, t1 = st["start"], st["end"]
            basis, note = "est", "估計：依字幕與字數比例估的時間，可能和這一句有偏差"
        else:
            return None
        while a0 < b0 and text[a0].isspace():
            a0 += 1
        while b0 > a0 and text[b0 - 1].isspace():
            b0 -= 1
        return {"a": a0, "b": b0, "start": round(max(0.0, t0), 3), "end": round(t1, 3), "basis": basis, "note": note}

    def cache_audio(self, s: dict, vr: dict, meta: dict, ch: str, info=None) -> tuple:
        """verify 的快取 → (這句／這段的合成, {讀音: 參考音})。整段合成（media verify L1、C 自驗）用 tts_unit／unit_pos 找；
        info（dict）：另外填合成的單位文字 unit 與這個字在單位裡的位置 upos（1.2.3 播放範圍用）"""
        core = self.core
        cache = Path(meta["cache"]) if isinstance(meta.get("cache"), str) and Path(meta["cache"]).is_dir() else s["cache"]
        if not cache:
            return None, {}
        voice = meta.get("voice") if meta.get("voice") not in (None, "", "-") else self.voice
        rate = meta.get("rate") if meta.get("rate") not in (None, "", "-") else self.rate
        if vr.get("tts_unit") not in (None, "", "-") and str(vr.get("unit_pos", "")).isdigit():
            unit, upos = vr["tts_unit"], int(vr["unit_pos"])
        else:
            unit, upos = vr["tts"], int(vr["pos"])
        mp3 = cache / (core.cache_key(voice, rate, unit) + ".mp3")
        refs = {}
        skip = vr["lex_char"] if vr.get("applied") == "1" else None
        for rd, hs in self.refs.get(ch, {}).items():
            h = next((x for x in hs if x != skip), None)
            if h and upos < len(unit):
                p = cache / (core.cache_key(voice, rate, unit[:upos] + h + unit[upos + 1:]) + ".mp3")
                if p.is_file():
                    refs[rd] = {"path": str(p), "char": h}
        if info is not None:
            info.update(unit=unit, upos=upos)
        return (str(mp3) if mp3.is_file() else None), refs

    def synth_cue(self, s: dict, text: str) -> dict:
        """1.2.3：沒有可靠的單句時間時，「目前的合成」也播整條字幕：verify 的聲音、語速合成這段文字（已套詞表）。
        verify 的快取剛好有就直接用；否則等使用者按下時才合成（由服務存到這份的 audio/）"""
        meta = s.get("meta") or {}
        voice = meta.get("voice") if meta.get("voice") not in (None, "", "-") else self.voice
        rate = meta.get("rate") if meta.get("rate") not in (None, "", "-") else self.rate
        cache = Path(meta["cache"]) if isinstance(meta.get("cache"), str) and Path(meta["cache"]).is_dir() else s["cache"]
        p = cache / (self.core.cache_key(voice, rate, text) + ".mp3") if cache else None
        return {"text": text, "voice": voice, "rate": rate, "path": str(p) if p and p.is_file() and p.stat().st_size else None}

    def review_check(self, s: dict, standard: str) -> dict:
        """執行 skill 的 `review check`（結果寫到本工具的資料夾），讀它的試聽清單與衝突表。"""
        out = self.state / "work" / ("review-%s-%s-%s.md" % (key_of(s["txt"]), standard, os.getpid()))
        args = ["--standard", standard, "--workdir", self.info["workdir"], "review", "check", s["txt"], s["readings"], "--out", out]
        if self.info["detect"]:
            pages = {r["page"] for r in self.core.tsv_rows(str(self.info["detect"]), self.core.DETECT_COLS_MIN)}
            if s["stem"] in pages:
                args += ["--detect", self.info["detect"]]
        code, so, se = self.runner.run(args)
        if code == 3:
            raise self.core.NoMoe(so.strip().replace("ERR ", "", 1))
        if code != 0:
            errs = [ln[4:] for ln in so.splitlines() if ln.startswith("ERR ")]
            return {"error": "%s 的 AI 標註檔沒有通過 review check：%s" % (s["readings"].name, "；".join(errs[:3]) or (so + se).strip()[:200])}
        try:
            md = read_text(out)
        finally:
            try:
                out.unlink()
            except OSError:
                pass
        res = {"listen": [], "conflict": []}
        for c in md_rows(md, "## 試聽清單"):
            if len(c) >= 6 and c[0].isdigit():
                why = [w for w in c[4].split("；") if w]
                res["listen"].append({"pos": int(c[0]), "conf": c[3], "why": why,
                                      "diff": any(w != "AI 信心 low" for w in why)})
        for c in md_rows(md, "## 詞表與 AI 標註衝突"):
            if len(c) >= 4 and c[0].isdigit():
                res["conflict"].append({"pos": int(c[0]), "lex": c[2], "ai": c[3]})
        return res

    def item(self, si, s, text, tts_text, sents, spans, pos, found, ai, vr, cv, rules, standard, dr=None, stimes=None, cr=None, l1t=None) -> dict:
        core = self.core
        ch = text[pos]
        n, at, sent = next(((n, at, x) for n, at, x in sents if at <= pos < at + len(x)), (0, 0, text))
        k = pos - at
        prev = next((x for m, _, x in sents if m == n - 1), "")
        nxt = next((x for m, _, x in sents if m == n + 1), "")
        lex = None
        if cv:
            r, rd = cv
            lex = {"word": r["src"], "reading": r["reading"], "char_reading": core.bopo(rd) if rd else None, "dst": r["dst"] or "",
                   "ctx": r["ctx"], "status": r["status"], "layer": r.get("layer", "builtin"),
                   "layer_name": core.LAYER_NAMES.get(r.get("layer", "builtin"), r.get("layer", "")),
                   "offset": pos - next(i for i in range(pos, -1, -1) if text.startswith(r["src"], i) and i + len(r["src"]) > pos)}
        src_row = vr or dr or {}
        moe = src_row["moe"] if src_row.get("moe") not in (None, "", "-") and "/" not in src_row["moe"] else ""
        g2 = core.bopo(src_row["g2pw"]) if src_row.get("g2pw") not in (None, "", "-") else ""
        if vr:
            exp, acc = vr["exp"], set(vr["acc"])
            src = "verify"
        else:
            exp, src, acc = core.judge_reading(rules, sent, k, g2 or (ai["reading"] if ai else ""),
                                               (lex["char_reading"] if lex and lex["char_reading"] else "-"), moe or "-")
        ai_rd = ai["reading"] if ai else ""
        cands = []
        pool = list(self.refs.get(ch, {}).keys())
        for x in (lex and lex["char_reading"], ai_rd, exp, moe, g2, vr and core.bopo(vr["pred"]) if vr and vr.get("pred") not in ("", "-") else None):
            if x and x not in pool:
                pool.append(x)
        for x in sorted(acc):
            if x and x not in pool:
                pool.append(x)
        for rd in pool:
            labels = []
            if lex and lex["char_reading"] == rd:
                labels.append("詞表（%s）" % lex["layer_name"])
            if ai_rd == rd:
                labels.append("AI（信心 %s）" % ai["conf"])
            if moe == rd:
                labels.append("教育部")
            if g2 == rd:
                labels.append("g2pW")
            if vr and core.bopo(vr.get("pred", "")) == rd:
                labels.append("TTS 唸成（%s）" % vr["tier"])
            if standard == "moe-strict":
                grade = "教育部讀音" if moe and rd == moe else ("預期讀音（人工指定）" if rd == exp else "非教育部讀音")
            else:
                grade = "預期讀音" if rd == exp else ("接受的常用讀法" if rd in acc else "其他讀音")
            homs = [h for h in self.refs.get(ch, {}).get(rd, "") if h != ch]
            cands.append({"reading": rd, "labels": labels, "grade": grade, "homophones": homs,
                          "free_homophones": [h for h in homs if h not in text]})
        # 目前送出的讀音：只有詞表（status confirmed-wrong）會在合成時套用；其他位置沒有指定，由引擎自己決定
        if lex and lex["char_reading"] and lex["status"] == "confirmed-wrong":
            cur, cur_src = lex["char_reading"], "詞表（%s：%s）" % (lex["layer_name"], lex["word"])
        else:
            cur, cur_src = "", "沒有指定（由引擎自己決定）"
        audio = {"sentence": None, "segment": None, "refs": {}, "c_segment": None, "sentence_span": None, "range": None, "cue_synth": None}
        level = vr.get("level") if vr and vr.get("level") not in (None, "", "-") else None
        uinfo = {}
        if vr and level != "L3":         # L3：原片的聲音和任何合成都不是同一個聲音，不拿快取當「這句的合成」
            audio["sentence"], audio["refs"] = self.cache_audio(s, vr, s["meta"], ch, uinfo)
        if cr:                           # C 自驗用的段音（成品實際送出的那一段）
            cinfo = {}
            audio["c_segment"], _ = self.cache_audio(s, cr, s.get("cmeta") or {}, ch, cinfo)
            if audio["c_segment"]:
                audio["c_text"] = cinfo.get("unit")
        # 1.2.3：兩個按鈕播同一段文字（play_range）；影片／音檔播到範圍結尾就停（前後不再各補 0.4 秒）
        rg = self.play_range(s, text, n, at, sent, pos, spans, stimes or {}, l1t or {})
        if rg:
            audio["segment"] = {"path": str(s["audio"]), "start": rg["start"], "end": rg["end"], "basis": rg["basis"],
                                "from": ("video" if s["media"]["has_video"] else "audio") if s.get("media") else "script"}
            audio["range"] = {"text": text[rg["a"]:rg["b"]], "k": pos - rg["a"], "basis": rg["basis"], "note": rg["note"]}
            if audio["sentence"] and uinfo.get("unit"):
                ua = uinfo["upos"] - (pos - rg["a"])
                sp = unit_span(audio["sentence"], ua, ua + rg["b"] - rg["a"])
                if sp is False:          # 這段文字不在合成的單位裡（例：整條字幕比單句長）或對不上時間戳：這個合成不是同一段文字
                    audio["sentence"] = None
                else:
                    audio["sentence_span"] = sp
                for v in audio["refs"].values():   # 參考音（同一個單位、只換這個字）：切同一段文字；切不到就整個播、畫面寫出播的文字
                    rsp = unit_span(v["path"], ua, ua + rg["b"] - rg["a"]) if sp is not False else False
                    u, up = uinfo["unit"], uinfo["upos"]
                    if rsp is not False:
                        v["span"], v["text"], v["k"] = rsp, text[rg["a"]:rg["b"]], pos - rg["a"]
                    else:
                        v["span"], v["text"], v["k"] = None, u.strip(), up - (len(u) - len(u.lstrip()))
            if not audio["sentence"] and vr and level != "L3" and rg["basis"] == "cues":
                audio["cue_synth"] = self.synth_cue(s, tts_text[rg["a"]:rg["b"]].strip())
        return {"id": "%s@%d" % (s["stem"], pos), "script": si, "pos": pos, "char": ch, "sentence": sent, "k": k,
                "prev": prev, "next": nxt, "tts_sentence": tts_text[at:at + len(sent)],
                "kinds": list(dict.fromkeys(found["kinds"])), "kind_labels": [KIND_LABEL[x] for x in dict.fromkeys(found["kinds"])],
                "why": list(dict.fromkeys(found["why"])), "current": cur, "current_src": cur_src, "expected": exp,
                "lexicon": lex, "ai": {"reading": ai_rd, "conf": ai["conf"], "why": ai.get("理由", "")} if ai else None,
                "verify": ({"pred": "", "tier": "listen", "res": "listen", "dists": "", "level": "L3"} if level == "L3" else
                           {"pred": core.bopo(vr["pred"]) if vr.get("pred") not in ("", "-") else "", "tier": vr["tier"],
                            "res": vr["res"], "dists": vr.get("dists", ""), "level": level}) if vr else None,
                "level": level, "media": bool(s.get("media")),
                "media_note": vr.get("media_note") if vr and vr.get("media_note") not in (None, "", "-") else "",
                "c_verify": {"pred": core.bopo(cr["pred"]) if cr.get("pred") not in ("", "-") else "", "tier": cr["tier"], "res": cr["res"],
                             "note": cr.get("media_note") if cr.get("media_note") not in (None, "", "-") else "",
                             "voice": (s.get("cmeta") or {}).get("voice"), "rate": (s.get("cmeta") or {}).get("rate")} if cr else None,
                "moe": moe, "g2pw": g2, "accept": sorted(acc), "candidates": cands, "audio": audio, "standard": standard,
                "source": src}

    # ---- 單句重合成的文字
    def synth_text(self, item: dict, reading: str, repl: str) -> str:
        """edge-tts：這一句目前送出的文字（已套詞表），把這個位置換成 repl（同音字；空＝用原字）"""
        s, k = item["tts_sentence"], item["k"]
        c = repl or item["char"]
        if len(c) != 1:
            raise ValueError("替換字要剛好一個字")
        return (s[:k] + c + s[k + 1:]).strip()

    def azure_readings(self, item: dict, reading: str) -> list:
        """Azure：這一句的逐處讀音（目前的詞表命中照舊，這個位置換成選定的讀音）→ [(句內位置, 字, 讀音)]"""
        core = self.core
        sent, k = item["sentence"], item["k"]
        with LOCK:
            rows = core.lexicon_rows(self.ns(item["standard"]))
            out = {}
            for i, r in core.match([r for r in rows if r["reading"] and r["status"] == "confirmed-wrong"], sent):
                rd = r["reading"].split()
                if len(rd) == len(r["src"]):
                    for j in range(len(r["src"])):
                        out[i + j] = core.bopo(rd[j])
        out[k] = reading
        return [(i, sent[i], out[i]) for i in sorted(out) if HAN.match(sent[i])]

    # ---- 經驗匯入
    def learn_row(self, item: dict, decision: dict, engine: str) -> dict:
        """一筆確認結果 → 預設的詞表列（詞表已涵蓋：同一個詞與上下文、讀音換掉這一字；沒涵蓋：單字＋前後一字的上下文）"""
        rd, ch, sent, k = decision["reading"], item["char"], item["sentence"], item["k"]
        repl = decision.get("repl") or ""
        lex = item.get("lexicon")
        if lex and len(lex["reading"].split()) == len(lex["word"]):
            syl = lex["reading"].split()
            syl[lex["offset"]] = rd
            dst = ""
            if repl and repl != ch:
                base = lex["dst"] or lex["word"]
                dst = base[:lex["offset"]] + repl + base[lex["offset"] + 1:]
            elif lex["dst"] and lex["char_reading"] == rd:
                dst = lex["dst"]
            word, ctx, reading = lex["word"], lex["ctx"], " ".join(syl)
        else:
            nxt = sent[k + 1] if k + 1 < len(sent) else ""
            prv = sent[k - 1] if k > 0 else ""
            after = re.match(r"\s*\S{1,3}", sent[k + 1:])      # 前後不是漢字（例「Do 和 Expect」）：取緊鄰的一段（含空白）
            before = re.search(r"\S{1,3}\s*$", sent[:k])
            if nxt and HAN.match(nxt):
                ctx = "後=" + ctx_escape(nxt)
            elif prv and HAN.match(prv):
                ctx = "前=" + ctx_escape(prv) + "$"
            elif after:
                ctx = "後=" + ctx_escape(after.group())
            elif before:
                ctx = "前=" + ctx_escape(before.group()) + "$"
            else:
                ctx = "-"
            word, reading, dst = ch, rd, (repl if repl and repl != ch else "")
        return {"id": item["id"], "src": word, "dst": dst, "reading": reading, "ctx": ctx, "engine": engine,
                "example": sent.strip(), "local": False, "target": "custom", "on_conflict": "keep"}

    def plan(self, rows: list, standard: str) -> list:
        """匯入前預覽：每列用 skill 的 learn_lex_entry 驗格式、learn_conflicts 找衝突（不寫任何檔）"""
        core = self.core
        out = []
        with LOCK:
            core.STANDARD = standard
            ns = self.ns(standard)
            for r in rows:
                o = dict(r, error=None, conflicts=[], same=[])
                try:
                    e = core.learn_lex_entry(ns, r["src"], r.get("dst") or "", r["reading"], r.get("ctx") or "-", r["engine"],
                                             "listen", r.get("example", ""), "", bool(r.get("local")))
                except core.Bad as ex:
                    o["error"] = str(ex)
                    out.append(o)
                    continue
                bad, same = core.learn_conflicts(ns, e)
                o["conflicts"] = [{"layer": l, "layer_name": core.LAYER_NAMES[l], "reading": x.get("讀音", ""),
                                   "dst": x.get("替換", "") or "-"} for l, _, x in bad]
                o["same"] = [core.LAYER_NAMES[l] for l, _ in same]
                out.append(o)
        return out

    def shared_files(self) -> dict:
        with LOCK:
            sp = self.core.shared_paths()
        return {"lexicon-learned.tsv": Path(sp["learned"][0]), "lexicon-custom.tsv": Path(sp["custom"][0])}

    def apply_import(self, rows: list, standard: str, backup_dir: Path, on_row=None) -> dict:
        """依預覽與使用者的選擇寫入：learn add（衝突時使用者選「用新的」才加 --replace）；目標是自訂詞彙表時再 learn promote。
        寫入前把共用區的兩份詞表備份到本工具的資料夾。回傳每列的結果與 skill 的輸出。"""
        core = self.core
        files = self.shared_files()
        backup_dir.mkdir(parents=True, exist_ok=True)
        backups = {}
        for name, p in files.items():
            if p.exists():
                shutil.copy2(p, backup_dir / name)
                backups[name] = str(backup_dir / name)
            else:
                backups[name] = None
        results = []
        seen = {}          # 1.2.7：同一次匯入裡完全相同的列（原詞、讀音、替換、上下文、寫到哪、選項）只跑一次，其餘照第一列的結果
        done = 0
        for r in rows:
            if r.get("skip"):
                results.append({"id": r["id"], "src": r["src"], "status": "skipped", "detail": "沒有勾選"})
                continue
            done += 1
            if on_row:
                on_row(done - 1)
            key = (r["src"], r["reading"], r.get("dst") or "", r.get("ctx") or "-", r.get("target", "custom"), bool(r.get("local")), r.get("on_conflict"), r["engine"])
            if key in seen:
                first = seen[key]
                st = "same" if first["status"] in ("custom", "learned", "same") else first["status"]
                results.append({"id": r["id"], "src": r["src"], "ctx": r.get("ctx") or "-", "target": r.get("target", "custom"), "output": "",
                                "status": st, "detail": "和同一次匯入的前一列相同" + ("：已寫過，不重複記錄" if st == "same" else "：" + first.get("detail", ""))})
                continue
            replace = r.get("on_conflict") == "replace"
            args = ["--standard", standard, "learn", "add", "--src=" + r["src"], "--reading=" + r["reading"],
                    "--dst=" + (r.get("dst") or ""), "--ctx=" + (r.get("ctx") or "-"), "--engine=" + r["engine"], "--method=listen",
                    "--example=" + r.get("example", ""), "--note=讀音校正確認"]
            if r.get("local"):
                args.append("--local")
            if replace:
                args.append("--replace")
            code, so, se = self.runner.run(args)
            out = (so + se).strip()
            res = {"id": r["id"], "src": r["src"], "ctx": r.get("ctx") or "-", "target": r.get("target", "custom"), "output": out}
            if code == 2:
                res.update(status="error", detail=out)
            elif "CONFLICT" in so and not replace:
                res.update(status="kept", detail="與既有詞條不同，照你的選擇保留既有的、沒有寫入")
            elif so.startswith("SAME") or "\nSAME" in so:
                res.update(status="same", detail="已有相同的詞條，不重複記錄")
            elif code == 0 and "OK" in so:
                res.update(status="learned", detail="已寫進累積詞表")
                if r.get("target", "custom") == "custom":
                    with LOCK:
                        cus = Path(core.shared_paths()["custom"][0])
                        key = core.lex_key(r["src"], r.get("ctx") or "-")
                        head, crows, notes = core.raw_rows(str(cus))
                        if head is not None and any(core.lex_key(x.get("原詞", ""), x.get("上下文條件", "")) == key for x in crows):
                            if replace:   # 使用者選「用新的」：自訂詞彙表裡同一個詞先拿掉（已備份），再搬過去
                                core.save_rows(str(cus), head, [x for x in crows if core.lex_key(x.get("原詞", ""), x.get("上下文條件", "")) != key], notes)
                    pa = ["learn", "promote", "--ctx=" + (r.get("ctx") or "-"), "--", r["src"]]
                    c2, o2, e2 = self.runner.run(pa)
                    res["output"] += "\n" + (o2 + e2).strip()
                    if c2 == 0:
                        res.update(status="custom", detail="已寫進自訂詞彙表（立即生效）")
                    else:
                        res.update(status="learned", detail="已寫進累積詞表；搬到自訂詞彙表沒有成功：" + (o2 + e2).strip()[:200])
            else:
                res.update(status="error", detail=out or "exit %d" % code)
            results.append(res)
            seen[key] = res
        if on_row:
            on_row(done)
        after = {name: file_sha(p) for name, p in files.items()}
        return {"results": results, "backups": backups, "after": after, "files": {n: str(p) for n, p in files.items()}}

    def undo_import(self, rec: dict, dry_run: bool) -> dict:
        files = {n: Path(p) for n, p in rec["files"].items()}
        for n, p in files.items():
            if file_sha(p) != rec["after"].get(n):
                return {"ok": False, "message": "%s 在匯入後又被改過，不能自動復原（備份在本工具的 backups 資料夾）" % n}
        if dry_run:
            return {"ok": True, "plan": [{"file": n, "what": "還原成匯入前" if b else "原本沒有這個檔：刪除"} for n, b in rec["backups"].items()]}
        for n, b in rec["backups"].items():
            if b:
                shutil.copyfile(b, files[n])
            elif files[n].exists():
                files[n].unlink()
        return {"ok": True}

    def layers_of(self, word: str) -> str:
        code, so, se = self.runner.run(["lexicon", "--show-layers", "--word", word])
        return so.split("「%s」" % word, 1)[-1].strip() if code == 0 else (so + se).strip()


# ---------------------------------------------------------------- 引擎
def edge_cmd():
    """edge-tts 的指令（CLI，或 Python 模組）；沒有 → None"""
    exe = shutil.which("edge-tts")
    if exe:
        return [exe]
    try:
        import importlib.util as u
        if u.find_spec("edge_tts"):
            return [console_python(), "-m", "edge_tts"]
    except (ImportError, ValueError):
        pass
    return None


EDGE_HINT = ("單句重合成要 edge-tts（沒有安裝）。在終端機執行 `uv tool install edge-tts`（或 `python -m pip install edge-tts`），"
             "裝好後重新整理這個頁面。本工具不會自動安裝。")


def synth_edge(text: str, voice: str, rate: str, out: Path) -> tuple:
    """單句重合成。skill 1.2.1 起走 skill 的 edge-tts 配速層（同時數、最短間隔、失敗放慢、重試；與 media verify 等共用同一套規則）；
    舊 skill 沒有配速層 → 照 1.2.0 送一次"""
    cmd = edge_cmd()
    if not cmd:
        return False, EDGE_HINT
    out.parent.mkdir(parents=True, exist_ok=True)
    tf = out.with_suffix(".txt")
    tf.write_text(text, encoding="utf-8")
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    run_paced = getattr(_CORE, "edge_cli_run", None) if _CORE is not None else None
    if run_paced is not None:
        try:
            with LOCK:
                pace = _CORE.edge_pace()
            ok, msg = run_paced(cmd + ["-f", str(tf), "--voice", voice, "--rate=" + rate], str(out), timeout=90, pace=pace, **kw)
        finally:
            try:
                tf.unlink()
            except OSError:
                pass
        return ok, msg
    try:
        p = subprocess.run(cmd + ["-f", str(tf), "--voice", voice, "--rate=" + rate, "--write-media", str(out)],
                           capture_output=True, timeout=90, **kw)
    except (OSError, subprocess.TimeoutExpired) as ex:
        return False, "edge-tts 沒有完成（%s）" % type(ex).__name__
    finally:
        try:
            tf.unlink()
        except OSError:
            pass
    if p.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
        msg = p.stderr.decode("utf-8", "replace").strip().splitlines()
        return False, "edge-tts 失敗（exit %d）：%s" % (p.returncode, msg[-1] if msg else "沒有音訊")
    return True, ""


AZURE_SKILL = "1.2.0"


def azure_mod(core=None):
    """skill 1.2.0 的 Azure 模組（金鑰儲存、檢查、聲音清單、合成）；skill 1.1.x → None"""
    c = core if core is not None else _CORE
    f = getattr(c, "azure_module", None) if c is not None else None
    if not f:
        return None
    try:
        with LOCK:
            return f()
    except Exception:  # noqa: BLE001
        return None


CUE_MIN = (1, 2, 2)
CONFIRMED_MIN = (1, 2, 3)
RATE_RE = re.compile(r"^[+-]?\d{1,2}%$")


def ver_tuple(v) -> tuple:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def cue_can(version=None) -> dict:
    """C 的「每條字幕起點不動」與量測語速（media rate）能不能用：要 skill 1.2.2 以上 → {ok, why}；舊 skill 照舊用段對齊"""
    if ver_tuple(version) >= CUE_MIN:
        return {"ok": True, "why": None}
    return {"ok": False, "why": "「每條字幕起點不動」與「量測語速」要 tts-polyphone 1.2.2 以上（目前 %s）；現在的 C 是舊的段對齊（可延長畫面、重算字幕時間）。" % (
        version or "看不出版號")}


def confirmed_can(version=None) -> dict:
    """輸出（A、C、量測語速）直接套用這份已確認的讀音（media fix／rate --confirmed）：要 skill 1.2.3 以上 → {ok, why}；
    舊 skill：輸出照詞表（確認的讀音要先「匯入詞表…」才會用到）"""
    if ver_tuple(version) >= CONFIRMED_MIN:
        return {"ok": True, "why": None}
    return {"ok": False, "why": "輸出直接套用已確認的讀音要 tts-polyphone 1.2.3 以上（目前 %s）；現在的輸出照詞表：確認的讀音要先按「匯入詞表…」才會用到。" % (
        version or "看不出版號")}


def confirmed_rows(text: str, stem: str, decisions: dict) -> list:
    """這份已確認的讀音（state＝confirmed）裡屬於這支（id＝<檔名>@<位置>）、位置對得上原文稿的 → [(位置, 字, 讀音, 替換字)]（依位置排序）。
    略過、之後再看、待確認不算；替換字是明細裡選的同音字或自己輸入的字，沒選＝原字（不換）"""
    out = []
    for iid, x in (decisions or {}).items():
        m = re.fullmatch(r"(.+)@(\d+)", str(iid))
        if not m or m.group(1) != stem or not isinstance(x, dict) or x.get("state") != "confirmed" or not x.get("reading"):
            continue
        p = int(m.group(2))
        if p >= len(text):
            continue
        repl = str(x.get("repl") or "")
        out.append((p, text[p], x["reading"], repl if len(repl) == 1 and repl != text[p] else ""))
    return sorted(out)


def confirmed_tsv(rows: list, stem: str) -> str:
    """media fix／rate --confirmed 的檔案內容（skill 1.2.3 的格式：位置、字、讀音、替換；- ＝原字）；內容只看確認的結果（沒有時間），同樣的確認寫出同樣的檔"""
    lines = ["# 讀音校正 %s：%s 已確認的讀音（media fix／rate --confirmed）" % (TOOL_VERSION, stem), "位置\t字\t讀音\t替換"]
    lines += ["%d\t%s\t%s\t%s" % (p, ch, rd, repl or "-") for p, ch, rd, repl in rows]
    return "\n".join(lines) + "\n"


def rate_check(rate: str):
    """手動指定的引擎語速 → '+4%' 這種寫法；格式不對或超出 −30%～+30% → None"""
    r = (rate or "").strip().replace("＋", "+").replace("－", "-").replace("％", "%")
    if r and not r.endswith("%"):
        r += "%"
    if not RATE_RE.match(r):
        return None
    n = int(r[:-1])
    if not -30 <= n <= 30:
        return None
    return "+0%" if n == 0 else "%+d%%" % n


def azure_can(core=None, version=None) -> dict:
    """Azure 的設定畫面與 C 能不能用（要 skill 1.2.0 的 azure 模組）→ {ok, why}"""
    if azure_mod(core) is not None:
        return {"ok": True, "why": None}
    return {"ok": False, "why": "要先把 tts-polyphone skill 更新到 1.2.0 以上（目前 %s），才能在這裡設定 Azure、用 Azure 整支重配音。" % (version or "看不出版號")}


def azure_ssml(core, sentence: str, readings: list, voice: str) -> str:
    """單句重合成（Azure）：逐處讀音包 phoneme——用 skill 的 ssml_doc（注音轉換、跳脫、<speak> 都照 skill 的寫法），其他字照原文"""
    import types
    hits, at = [], 0
    for i, ch, rd in sorted(readings):
        if i >= at:
            hits.append((i, {"src": ch, "reading": rd, "where": "讀音校正 位置 %d" % i}))
            at = i + len(ch)
    ns = types.SimpleNamespace(voice=voice, rate="", pitch="", sentence_break="", lexicon_uri="")
    with LOCK:
        return core.ssml_doc(sentence, hits, ns)


def synth_azure_mod(core, sentence: str, readings: list, voice: str, cred, out: Path) -> tuple:
    """skill 1.2.0：在本工具的行程裡送一句 SSML（金鑰只在記憶體）→ (成功, 訊息, SSML)"""
    az = azure_mod(core)
    ssml = azure_ssml(core, sentence, readings, voice)
    try:
        data = az.synth(ssml, cred, None, 60.0)
    except az.AzureError as ex:
        return False, "Azure 合成失敗：%s" % ex, ssml
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, out)
    return True, "", ssml


def azure_script(skill: Path):
    if sys.platform == "win32":
        p = skill / "adapters" / "azure" / "tts-azure.ps1"
    else:
        p = skill / "adapters" / "azure" / "tts-azure.sh"
    return p if p.is_file() else None


def azure_status(skill: Path, core=None) -> dict:
    """Azure 金鑰是否已設定（只回已設定／未設定與來源；不解密、不讀金鑰）。skill 1.2.0 用它的 azure 模組，1.1.x 用 set-azure-key -Status"""
    az = azure_mod(core)
    if az is not None:
        with LOCK:
            st = az.status()
        return {"available": bool(st["key_set"]), "how": st["source_label"], "status": st}
    if os.environ.get("AZURE_SPEECH_KEY"):
        return {"available": True, "how": "環境變數"}
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        if sys.platform == "win32":
            s = skill / "scripts" / "set-azure-key.ps1"
            cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(s), "-Status"]
        else:
            s = skill / "scripts" / "set-azure-key.sh"
            cmd = ["bash", str(s), "--status"]
        if not s.is_file():
            return {"available": False, "how": "沒有金鑰設定程式"}
        p = subprocess.run(cmd, capture_output=True, timeout=30, stdin=subprocess.DEVNULL, **kw)
        txt = p.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return {"available": False, "how": "無法檢查"}
    return {"available": "金鑰：已設定" in txt, "how": "共用區" if "金鑰：已設定" in txt else "未設定"}


def synth_azure(skill: Path, sentence: str, readings: list, voice: str, work: Path, out: Path, dry_run: bool) -> tuple:
    """用 skill 的 Azure 合成腳本合成一句：句子與逐處讀音寫成暫存的稿件＋標註檔，只用標註（不套詞表），金鑰由 skill 讀。
    回傳 (成功, 訊息, dry-run 時的 SSML)。非互動找不到金鑰 → skill 的 exit 5。"""
    sc = azure_script(skill)
    if not sc:
        return False, "這個系統沒有 tts-polyphone 的 Azure 合成腳本", ""
    work.mkdir(parents=True, exist_ok=True)
    (work / ".tts-polyphone").mkdir(exist_ok=True)
    (work / ".tts-polyphone" / "config.json").write_text('{"layers": "project"}\n', encoding="utf-8")   # 只用下面的逐處標註
    (work / "s.txt").write_text(sentence, encoding="utf-8")
    lines = ["\t".join(("位置", "字", "原詞", "前後文", "詞表", "建議讀音", "信心", "理由", "來源"))]
    lines += ["%d\t%s\t%s\t-\t-\t%s\thigh\t讀音校正\tai" % (i, c, c, r) for i, c, r in readings]
    (work / "s.readings.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    od = work / "out"
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    env = dict(os.environ, TTS_POLYPHONE_PYTHON=console_python(), TTS_READINGS="1")
    if sys.platform == "win32":
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(sc),
               "-Source", str(work / "s.txt"), "-OutDir", str(od), "-Voice", voice, "-UseReadings", "-NoSubtitles"]
        if dry_run:
            cmd.append("-DryRun")
    else:
        cmd = ["bash", str(sc), str(work / "s.txt"), str(od), voice] + (["--dry-run"] if dry_run else [])
    try:
        p = subprocess.run(cmd, cwd=str(work), capture_output=True, timeout=120, stdin=subprocess.DEVNULL, env=env, **kw)
    except (OSError, subprocess.TimeoutExpired) as ex:
        return False, "Azure 合成沒有完成（%s）" % type(ex).__name__, ""
    txt = p.stdout.decode("utf-8", "replace")
    ssml = ""
    if (od / "s.ssml").is_file():
        ssml = (od / "s.ssml").read_text(encoding="utf-8")
    if p.returncode == 5:
        return False, ("找不到 Azure 金鑰：請在自己的終端機執行 tts-polyphone 的 set-azure-key 輸入金鑰（不要把金鑰貼進對話或網頁）。"), ssml
    if p.returncode != 0:
        last = [ln for ln in txt.splitlines() if ln.startswith("ERR")]
        return False, "Azure 合成失敗（exit %d）：%s" % (p.returncode, last[-1] if last else ""), ssml
    if dry_run:
        return True, "DRY-RUN：沒有連網", ssml
    wav = od / "s.wav"
    if not wav.is_file():
        return False, "Azure 沒有回傳音訊", ssml
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(wav), str(out))
    return True, "", ssml


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="讀音校正：檢查 tts-polyphone（安裝程式用）")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--skill", default=None)
    ap.add_argument("--home", default=None)
    a = ap.parse_args(argv)
    res = check(Path(a.home) if a.home else None, a.skill)
    out = public(res)
    out["edge_tts"] = bool(edge_cmd())
    print(json.dumps(out, ensure_ascii=False))
    return 0 if res["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
