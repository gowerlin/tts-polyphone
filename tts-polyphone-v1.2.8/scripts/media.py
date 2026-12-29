"""media.py —— tts-polyphone 1.1.0：只有現成影片（或音檔）＋字幕時的匯入與原片讀音檢查

由 polyphone.py 的 `media` 子指令依路徑載入（`python -I` 不會把腳本目錄加進 sys.path）；core＝polyphone 模組。
  media import <影片或音檔 | 資料夾>…   字幕 → 原文稿、條目與句子對照；抽 16 kHz 單聲道音軌；靜音校正句子時間；背景聲偵測。
                                        只用標準函式庫＋ffmpeg，不呼叫 TTS；原檔不動。
  media voice <匯入過的媒體 | 匯入目錄>  在 edge-tts zh-TW 聲音裡比對影片的聲音與語速（要 edge-tts、librosa、numpy）。
  media verify <同上> --detect <tsv>    L1：比對到原聲音、而且影片這一句≈同聲音合成的原文或替換稿 → 在合成音上跑 verify；
                                        L3：其他 → 只出試聽清單＋影片片段（不給 exact／clear／unsure）。輸出同 verify 的格式。
  media fix <同上> --mode a|c           修正計畫（<檔名>.fix.tsv）→ A：修正稿（替換稿或 SSML）＋條目對照；C：依段重配音（edge-tts，
                                        或 1.2.0 起 Azure：SSML＋phoneme）、自驗、排時間、組回影片、新字幕。--dry-run 只寫計畫與預覽。
                                        輸出只新增到 <媒體所在資料夾>/fixed/。
中間檔：<媒體所在資料夾>/.tts-polyphone/media/<檔名>/（--workdir 指定時改在 <workdir>/media/<檔名>/），清單 media/manifest.json。
"""
import array, glob, hashlib, json, math, os, re, statistics, subprocess, sys, time, wave
from operator import mul

MEDIA_VERSION = "1.2.8"
SR = 16000
HOP = 160               # 10 ms 一框（與 verify 的 MFCC 相同）
SNAP = 1.0              # 字幕時間前後 ±1.0 秒內找靜音邊界
PAD = 0.3               # 找不到靜音邊界時前後各補 300 ms
MIN_SIL = 0.15          # 靜音段至少 150 ms
BG_DB = -50.0           # 句間雜訊底高於 −50 dBFS → 有背景聲
CLIP_PAD = 0.4          # 試聽用的影片片段前後各補 0.4 秒
# L1 門檻：用 tests/media 的自製素材校準（references/verify-method.md〈L1〉有量測條件、樣本數與分布）
SAME = 7.0              # 「同一段音」：影片這一句與同聲音合成的同一句（單句或整段合成取較近）MFCC＋DTW 距離低於這個值
MISMATCH = 18.0         # 高於這個值標「字幕與語音不符」（同聲音合成的最近距離仍然這麼遠）
VOICE_MAX = 7.0         # 聲音比對：最近的聲音（各句距離中位數）要低於這個值
VOICE_RATIO = 2.0       # 聲音比對：次近／最近至少這麼多
LOCAL_RATIO = 1.2       # 原文與替換稿都通過「同一段音」時：差異處的局部距離要差這麼多才算分得出來
RETRY_WAIT = 8.0        # media voice：候選聲音有句子合成失敗時，隔這麼久對失敗的再試一次（edge-tts 服務端偶爾拒絕某個聲音）
SYNTH_FAIL = "參考音合成失敗"  # 1.2.1：合成不到參考音的句子一律這樣標、列試聽（不當判讀結果）
VOICES = ("zh-TW-HsiaoChenNeural", "zh-TW-HsiaoYuNeural", "zh-TW-YunJheNeural")  # edge-tts --list-voices（7.3.1）的 zh-TW 聲音
MEDIA_COLS = ["level", "media", "media_time", "media_pos", "same_dist", "media_note", "tts_unit", "unit_pos"]
C = None  # polyphone 模組


def run(core, a):
    global C
    C = core
    return {"import": cmd_import, "voice": cmd_voice, "verify": cmd_verify, "fix": cmd_fix, "rate": cmd_rate}[a.media_cmd](a)


# ───────────────────────── 共用 ─────────────────────────

def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def jwrite(path, obj):
    C.write(path, json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def jread(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise C.Bad("讀不了 %s：%s" % (path, e))


def media_root(media, a):
    if getattr(a, "workdir_explicit", False):
        return os.path.abspath(os.path.join(a.workdir, "media"))
    return os.path.join(os.path.dirname(os.path.abspath(media)), ".tts-polyphone", "media")


def stem_of(path):
    return os.path.splitext(os.path.basename(path))[0]


def find_import(target, a):
    """匯入目錄或媒體檔 → (匯入目錄, media.json 內容)"""
    if os.path.isdir(target) and os.path.isfile(os.path.join(target, "media.json")):
        d = os.path.abspath(target)
    elif os.path.isfile(target):
        d = os.path.join(media_root(target, a), stem_of(target))
        alt = os.path.join(os.path.dirname(os.path.abspath(target)), ".tts-polyphone", "media", stem_of(target))
        if not os.path.isfile(os.path.join(d, "media.json")) and os.path.isfile(os.path.join(alt, "media.json")):
            d = alt  # 匯入時沒有指定 --workdir：中間檔在媒體所在資料夾
    else:
        raise C.Bad("找不到 %s（給匯入過的影片／音檔，或它的匯入目錄）" % target)
    mj = os.path.join(d, "media.json")
    if not os.path.isfile(mj):
        raise C.Bad("%s 還沒匯入：先跑 media import %s" % (target, target))
    return d, jread(mj)


def save_meta(d, meta):
    jwrite(os.path.join(d, "media.json"), meta)
    update_manifest(os.path.dirname(d), meta)


def update_manifest(root, meta):
    """<media 根目錄>/manifest.json：每個匯入一列（讀音校正工具讀這份）"""
    p = os.path.join(root, "manifest.json")
    man = jread(p) if os.path.isfile(p) else {"version": MEDIA_VERSION, "items": []}
    items = [x for x in man.get("items", []) if x.get("stem") != meta["stem"]]
    v = meta.get("voice") or {}
    items.append({"stem": meta["stem"], "dir": meta["stem"], "media": meta["media"]["name"], "subs": meta["subs"]["name"],
                  "has_video": meta["media"]["has_video"], "imported_at": meta["imported_at"], "sentences": meta["sentences"],
                  "background": meta["background"]["detected"], "voice": v.get("voice") if v.get("passed") else None,
                  "rate": v.get("rate") if v.get("passed") else None, "voice_method": v.get("method"),
                  "verify": meta.get("verify")})
    man.update(version=MEDIA_VERSION, updated_at=now(), items=sorted(items, key=lambda x: C.nk(x["stem"])))
    jwrite(p, man)


def tsv_write(path, head, rows):
    C.write(path, C.tsv_line(head) + "".join(C.tsv_line(r) for r in rows))


def read_sentences(d, stem):
    rows = C.tsv_rows(os.path.join(d, stem + ".sentences.tsv"))
    for r in rows:
        r["sent"], r["char_from"], r["char_to"] = int(r["sent"]), int(r["char_from"]), int(r["char_to"])
        r["start"], r["end"] = float(r["start"]), float(r["end"])
    return rows


def run_ff(args, what):
    p = subprocess.run(args, capture_output=True)
    if p.returncode:
        raise C.Bad("%s 失敗（ffmpeg exit %d）：%s" % (what, p.returncode, p.stderr.decode("utf-8", "replace").strip()[-400:]))
    return p.stdout


# ───────────────────────── media import ─────────────────────────

def same_stem_subs(media, required):
    d, st = os.path.dirname(os.path.abspath(media)), stem_of(media)
    hits = sorted(f for f in glob.glob(os.path.join(glob.escape(d), glob.escape(st) + ".*"))
                  if f.lower().endswith(C.SUB_EXTS) and stem_of(f) == st)
    if len(hits) > 1:
        raise C.Bad("%s 有多個同名字幕（%s）：用 --subs 指定" % (media, "、".join(os.path.basename(h) for h in hits)))
    if not hits and required:
        raise C.Bad("%s 旁邊找不到同名字幕（%s）：用 --subs 指定" % (media, " ".join(C.SUB_EXTS)))
    return hits[0] if hits else None


def probe(ffprobe, media):
    out = run_ff([ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", media], "ffprobe %s" % media)
    try:
        return json.loads(out.decode("utf-8", "replace"))
    except ValueError:
        raise C.Bad("ffprobe 讀不懂 %s" % media)


def select_cues(doc, styles):
    """字幕條目 → 要檢查的條目：只取含漢字的行；同時間同文字只算一次；--style 只取指定樣式（ASS／SSA）"""
    out, seen = [], set()
    st = {"lines_no_han": 0, "dup": 0, "style": 0, "empty": 0}
    for c in doc.cues:
        if styles and doc.fmt in ("ass", "ssa") and c.style not in styles:
            st["style"] += 1; continue
        lines = [ln for ln in c.lines if ln.strip()]
        han = [ln for ln in lines if C.HAN1.search(ln)]
        st["lines_no_han"] += len(lines) - len(han)
        text = C.join_lines(han)
        if not text:
            st["empty"] += 1; continue
        key = (round(c.start, 2), None if c.end is None else round(c.end, 2), text)
        if key in seen:
            st["dup"] += 1; continue
        seen.add(key)
        out.append({"no": c.no, "start": c.start, "end": c.end, "end_est": c.end_est, "ref": c.ref, "text": text, "cue": c})
    return out, st


def frame_db(wav_path):
    """16 kHz 單聲道 wav → 每 10 ms 的能量（dBFS）list（只用標準函式庫）"""
    import math
    with wave.open(wav_path, "rb") as w:
        n = w.getnframes()
        data = array.array("h")
        data.frombytes(w.readframes(n))
    if sys.byteorder == "big":
        data.byteswap()
    out = []
    full = 32768.0 * 32768.0
    for i in range(0, len(data) - HOP + 1, HOP):
        fr = data[i:i + HOP]
        e = sum(map(mul, fr, fr)) / HOP
        out.append(10 * math.log10(e / full + 1e-10))
    return out


def pct(xs, q):
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(q * (len(s) - 1))))] if s else -100.0


def silences(db):
    """→ (靜音段 [(起秒, 迄秒)], 門檻, 雜訊底, 語音位準)：門檻依這支音訊的雜訊底與語音位準自動決定"""
    noise, speech = pct(db, 0.10), pct(db, 0.90)
    thr = max(noise + 8.0, speech - 35.0)
    sm = [sum(db[max(0, k - 2):k + 3]) / len(db[max(0, k - 2):k + 3]) for k in range(len(db))]  # 50 ms 移動平均：背景雜訊的起伏不切斷靜音
    raw, run0 = [], None
    for k, v in enumerate(sm + [999.0]):
        if v < thr:
            if run0 is None:
                run0 = k
        elif run0 is not None:
            raw.append([run0, k]); run0 = None
    merged = []
    for r in raw:  # 中間不到 60 ms 的非靜音（雜訊突起）合併
        if merged and (r[0] - merged[-1][1]) * HOP / SR < 0.06:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    out = [(a * HOP / SR, b * HOP / SR) for a, b in merged if (b - a) * HOP / SR >= MIN_SIL]
    return out, thr, noise, speech


def background(db, sil):
    """句間雜訊底：0.3 秒以上靜音段（去掉頭尾 50 ms）的能量中位數；高於 −50 dBFS → 有背景聲"""
    vals = []
    for s, e in sil:
        if e - s >= 0.3:
            vals += db[int((s + 0.05) * SR / HOP):int((e - 0.05) * SR / HOP)]
    if not vals:
        return {"noise_db": None, "detected": True, "threshold_db": BG_DB,
                "note": "找不到 0.3 秒以上的靜音段（可能整支都有背景音樂或音效）"}
    nd = statistics.median(vals)
    return {"noise_db": round(nd, 1), "detected": nd > BG_DB, "threshold_db": BG_DB,
            "note": "句間雜訊底 %.1f dBFS %s −50 dBFS" % (nd, "高於" if nd > BG_DB else "低於")}


def snap(t, cands, side):
    """字幕時間 t 前後 ±SNAP 內最近的靜音邊界（較長的靜音優先一點）→ 秒或 None。side＝start（靜音結束＝語音開始）／end"""
    best = None
    for b, dur in cands:
        dt = abs(b - t)
        if dt > SNAP:
            continue
        score = dt - 0.5 * min(dur, 1.0)
        if best is None or score < best[0]:
            best = (score, b)
    return None if best is None else best[1]


def build_text(cues):
    """條目文字依序相接（中文不加分隔；前後都是英數字時補空白）→ (原文稿, 每條的 (起字, 迄字))"""
    text, spans = "", []
    for c in cues:
        t = c["text"]
        if text and re.match(r"[0-9A-Za-z]", t[0]) and re.match(r"[0-9A-Za-z]", text[-1]):
            text += " "
        spans.append((len(text), len(text) + len(t)))
        text += t
    return text, spans


def time_at(pos, side, cues, spans, duration):
    """原文稿第 pos 字（side＝start：字的開頭；end：字的結尾）對應的字幕時間 → (秒, 是否為條目內依字數估計)"""
    for c, (a, b) in zip(cues, spans):
        if (side == "start" and a <= pos < b) or (side == "end" and a < pos <= b):
            end = c["end"] if c["end"] is not None else duration
            if (side == "start" and pos == a):
                return c["start"], False
            if side == "end" and pos == b:
                return end, bool(c["end_est"])
            return c["start"] + (pos - a) / max(1, b - a) * (end - c["start"]), True
    return (cues[0]["start"] if side == "start" else (cues[-1]["end"] or duration)), True


def cmd_import(a):
    items = []
    for inp in a.inputs:
        if os.path.isdir(inp):
            for m in sorted(glob.glob(os.path.join(glob.escape(inp), "*")), key=lambda f: C.nk(os.path.basename(f))):
                if os.path.isfile(m) and m.lower().endswith(C.MEDIA_EXTS):
                    try:
                        s = same_stem_subs(m, required=False)
                    except C.Bad as e:
                        print("WARN %s，略過（單獨匯入這個檔並加 --subs）" % e, file=sys.stderr)
                        continue
                    if s:
                        items.append((m, s))
                    else:
                        print("WARN %s 沒有同名字幕，略過" % os.path.basename(m), file=sys.stderr)
        elif os.path.isfile(inp):
            items.append((inp, None))
        else:
            raise C.Bad("找不到 %s" % inp)
    if a.subs and len(items) != 1:
        raise C.Bad("--subs 只能配一個媒體檔")
    items = [(m, s or a.subs or same_stem_subs(m, required=True)) for m, s in items]
    if not items:
        raise C.Bad("沒有可匯入的媒體檔（%s）" % " ".join(C.MEDIA_EXTS))
    ff, fp = C.ffmpeg_bin("ffmpeg"), C.ffmpeg_bin("ffprobe")
    for m, s in items:
        import_one(a, m, s, ff, fp)
    return 0


def import_one(a, media, subs, ff, fp):
    t0 = time.time()
    if not media.lower().endswith(C.MEDIA_EXTS):
        raise C.Bad("%s 不是支援的影片／音檔（%s）" % (media, " ".join(C.MEDIA_EXTS)))
    before = (sha256(media), sha256(subs))
    info = probe(fp, media)
    streams = info.get("streams", [])
    auds = [s for s in streams if s.get("codec_type") == "audio"]
    if not auds:
        raise C.Bad("%s 沒有音軌" % media)
    if a.audio_stream is not None:
        if not 0 <= a.audio_stream < len(auds):
            raise C.Bad("--audio-stream %d 超出範圍：%s 有 %d 條音軌（0～%d）" % (a.audio_stream, media, len(auds), len(auds) - 1))
        n = a.audio_stream
    else:
        n = next((k for k, s in enumerate(auds) if (s.get("disposition") or {}).get("default")), 0)
    if len(auds) > 1:
        print("WARN %s 有 %d 條音軌，用第 %d 條（--audio-stream 可改）" % (os.path.basename(media), len(auds), n), file=sys.stderr)
    has_video = any(s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic") for s in streams)
    try:
        duration = float((info.get("format") or {}).get("duration") or auds[n].get("duration"))
    except (TypeError, ValueError):
        raise C.Bad("ffprobe 讀不到 %s 的長度" % media)
    stem = stem_of(media)
    root = media_root(media, a)
    d = os.path.join(root, stem)
    os.makedirs(d, exist_ok=True)
    wav = os.path.join(d, stem + ".audio.wav")
    run_ff([ff, "-nostdin", "-v", "error", "-y", "-i", media, "-map", "0:a:%d" % n, "-vn", "-sn", "-dn",
            "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", wav], "抽音軌")
    doc = C.sub_load(subs, a.encoding or None)
    styles = {x.strip() for x in a.style.split(",") if x.strip()}
    if styles and doc.fmt not in ("ass", "ssa"):
        print("WARN --style 只對 ASS／SSA 有效，%s 是 %s" % (os.path.basename(subs), doc.fmt), file=sys.stderr)
    if styles and doc.fmt in ("ass", "ssa") and not any(c.style in styles for c in doc.cues):
        raise C.Bad("%s 沒有樣式 %s（有：%s）" % (subs, "、".join(sorted(styles)), "、".join(sorted({c.style for c in doc.cues}))))
    cues, st = select_cues(doc, styles)
    if not cues:
        raise C.Bad("%s 沒有含漢字的字幕條目" % subs)
    text, spans = build_text(cues)
    db = frame_db(wav)
    sil, thr, noise, speech = silences(db)
    adur = len(db) * HOP / SR
    starts = [(e, e - s) for s, e in sil]                         # 靜音結束＝語音開始
    ends = [(s, e - s) for s, e in sil]                           # 靜音開始＝語音結束
    if not sil or sil[0][0] > 0.0:
        starts.append((0.0, 1.0))                                 # 一開頭就是語音：音檔開頭也算
    if not sil or sil[-1][1] < adur - 0.011:
        ends.append((adur, 1.0))                                  # 到結尾都還是語音：音檔結尾也算
    sents = []
    q = {"snapped": 0, "subtitle": 0, "estimated": 0}
    for no, at, s in C.sentences(text):
        lead = len(s) - len(s.lstrip())
        a0, b0 = at + lead, at + len(s.rstrip())
        if b0 <= a0:
            continue
        ss, est0 = time_at(a0, "start", cues, spans, duration)
        se, est1 = time_at(b0, "end", cues, spans, duration)
        cs = [k for k, (x, y) in enumerate(spans) if x < b0 and y > a0]
        st0, st1 = snap(ss, starts, "start"), snap(se, ends, "end")
        if st0 is not None and st1 is not None and st1 - st0 > 0.2:
            t0_, t1_, qual = st0, st1, "snapped"
        else:
            t0_ = st0 if st0 is not None else max(0.0, ss - PAD)
            t1_ = st1 if st1 is not None and (st1 - t0_) > 0.2 else min(duration, se + PAD)
            qual = "estimated" if (est0 or est1) else "subtitle"
        q[qual] += 1
        sents.append([no, a0, b0, ",".join(str(cues[k]["no"]) for k in cs), "%.3f" % ss, "%.3f" % se, "%.3f" % t0_, "%.3f" % t1_, qual, text[a0:b0]])
    bg = background(db, sil)
    C.write(os.path.join(d, stem + ".txt"), text)
    tsv_write(os.path.join(d, stem + ".cues.tsv"), ["cue", "start", "end", "end_estimated", "char_from", "char_to", "format_ref", "text"],
              [[c["no"], "%.3f" % c["start"], "%.3f" % (c["end"] if c["end"] is not None else duration), "1" if c["end_est"] or c["end"] is None else "0",
                x, y, c["ref"], c["text"]] for c, (x, y) in zip(cues, spans)])
    tsv_write(os.path.join(d, stem + ".sentences.tsv"),
              ["sent", "char_from", "char_to", "cues", "sub_start", "sub_end", "start", "end", "time_quality", "text"], sents)
    old = jread(os.path.join(d, "media.json")) if os.path.isfile(os.path.join(d, "media.json")) else {}
    keep = old.get("media", {}).get("sha256") == before[0] and old.get("subs", {}).get("sha256") == before[1]
    base = os.path.dirname(os.path.dirname(root))
    meta = {"version": MEDIA_VERSION, "imported_at": now(), "stem": stem,
            "media": {"path": os.path.abspath(media), "relpath": os.path.relpath(os.path.abspath(media), base).replace("\\", "/"),
                      "name": os.path.basename(media), "size": os.path.getsize(media), "sha256": before[0], "duration": round(duration, 3),
                      "has_video": has_video, "audio_stream": n, "audio_streams": len(auds),
                      "audio": {"codec": auds[n].get("codec_name"), "sample_rate": int(auds[n].get("sample_rate") or 0),
                                "channels": auds[n].get("channels"), "index": auds[n].get("index")}},
            "subs": {"path": os.path.abspath(subs), "relpath": os.path.relpath(os.path.abspath(subs), base).replace("\\", "/"),
                     "name": os.path.basename(subs), "format": doc.fmt, "encoding": doc.enc, "bom": bool(doc.bom), "sha256": before[1],
                     "cues_total": len(doc.cues), "cues_used": len(cues), "skipped": st, "styles": sorted(styles)},
            "files": {"text": stem + ".txt", "cues": stem + ".cues.tsv", "sentences": stem + ".sentences.tsv", "audio": stem + ".audio.wav"},
            "levels": {"noise_db": round(noise, 1), "speech_db": round(speech, 1), "silence_threshold_db": round(thr, 1), "silences": len(sil)},
            "background": bg, "sentences": len(sents), "time_quality": q,
            "voice": old.get("voice") if keep else None, "verify": old.get("verify") if keep else None}
    if (sha256(media), sha256(subs)) != before:
        raise C.Bad("匯入過程中 %s 或 %s 被改動了" % (media, subs))
    save_meta(d, meta)
    if st["lines_no_han"]:
        print("WARN %s：%d 行不含漢字（雙語字幕的外語行），原樣保留、不檢查" % (os.path.basename(subs), st["lines_no_han"]), file=sys.stderr)
    if st["dup"]:
        print("INFO %s：同時間同文字的條目 %d 條只算一次（描邊／陰影疊層）" % (os.path.basename(subs), st["dup"]), file=sys.stderr)
    if bg["detected"]:
        print("WARN %s：有背景聲（%s）" % (os.path.basename(media), bg["note"]), file=sys.stderr)
    print("OK media import %s：%s＋%s（%s、%s）→ %s：%d 條字幕、%d 句（時間 snapped %d／estimated %d／subtitle %d）、音訊 %.1f 秒、%s、%.1f 秒" % (
        stem, os.path.basename(media), os.path.basename(subs), doc.fmt, doc.enc, d, len(cues), len(sents),
        q["snapped"], q["estimated"], q["subtitle"], duration, "有背景聲" if bg["detected"] else "沒有背景聲", time.time() - t0))
    return 0


# ───────────────────────── 聲學（voice／verify；要 numpy、librosa） ─────────────────────────

def load_wav16(path):
    import numpy as np
    with wave.open(path, "rb") as w:
        if w.getframerate() != SR or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise C.Bad("%s 不是 16 kHz 單聲道 16 bit：重跑 media import" % path)
        b = w.readframes(w.getnframes())
    return np.frombuffer(b, dtype="<i2").astype(np.float32) / 32768.0


def trim(y, top_db=40.0):
    """去掉頭尾靜音 → (片段, 起點秒)"""
    import numpy as np
    n = len(y) // HOP
    if n < 3:
        return y, 0.0
    fr = y[:n * HOP].reshape(n, HOP)
    db = 10 * np.log10((fr * fr).mean(axis=1) + 1e-10)
    idx = np.where(db > db.max() - top_db)[0]
    if not len(idx):
        return y, 0.0
    a, b = max(0, idx[0] - 2) * HOP, min(n, idx[-1] + 3) * HOP
    return y[a:b], a / SR


def feats(y):
    import numpy as np
    return C.mfcc(y if len(y) >= 512 else np.pad(y, (0, 512 - len(y))))


def cost(ma, mb):
    """與 verify 的 dist() 相同的框距離（各係數歐氏距離 ÷ √係數數），用矩陣乘法算（長句也不吃記憶體）"""
    import numpy as np
    a2 = (ma * ma).sum(axis=0)[:, None]
    b2 = (mb * mb).sum(axis=0)[None, :]
    return np.sqrt(np.maximum(a2 + b2 - 2.0 * (ma.T @ mb), 0.0)) / np.sqrt(ma.shape[0])


def dtw(c, subseq=False):
    import numpy as np
    import librosa
    _, wp = librosa.sequence.dtw(C=c, subseq=subseq)
    wp = wp[::-1].copy()
    wp[:, 0] = np.clip(wp[:, 0], 0, c.shape[0] - 1)  # subseq 的路徑偶爾多出一格
    wp[:, 1] = np.clip(wp[:, 1], 0, c.shape[1] - 1)
    return float(np.mean(c[wp[:, 0], wp[:, 1]])), wp


def match(vy, t0, t1, sy):
    """影片 [t0, t1]（前後多看 0.5 秒）裡找合成句 sy（已去頭尾靜音）：
    第一輪 subsequence DTW 找出對應的範圍，第二輪只用那個範圍重算 MFCC（含 CMN）與整句 DTW → dict(d, a, b, path)"""
    w0, w1 = max(0.0, t0 - 0.5), min(len(vy) / SR, t1 + 0.5)
    seg = vy[int(w0 * SR):int(w1 * SR)]
    fs = feats(sy)
    if len(seg) < HOP * 5:
        return {"d": 99.0, "a": t0, "b": t1, "path": None}
    _, wp = dtw(cost(fs, feats(seg)), subseq=True)
    j0, j1 = int(wp[:, 1].min()), int(wp[:, 1].max())
    a, b = w0 + j0 * HOP / SR, min(w1, w0 + (j1 + 1) * HOP / SR)
    seg2 = vy[int(a * SR):int(b * SR)]
    if len(seg2) < HOP * 5:
        return {"d": 99.0, "a": a, "b": b, "path": None}
    d, wp2 = dtw(cost(fs, feats(seg2)))
    return {"d": d, "a": a, "b": b, "path": wp2, "fs": fs, "seg": seg2}


def to_video(m, ts, off):
    """合成音的時間 ts（秒，相對未去靜音的合成音）→ 影片時間（用第二輪 DTW 的路徑）"""
    import numpy as np
    if m.get("path") is None:
        return None
    i = int(round((ts - off) * SR / HOP))
    p = m["path"]
    i = min(max(i, int(p[:, 0].min())), int(p[:, 0].max()))
    js = p[p[:, 0] == i, 1]
    return m["a"] + float(np.median(js)) * HOP / SR


def win_feats(full, w):
    """音訊 full 的時間窗 w（秒）→ MFCC（太短 → None）"""
    if w is None:
        return None
    s = full[max(0, int(w[0] * SR)):max(0, int(w[1] * SR))]
    return feats(s) if len(s) >= HOP * 3 else None


def video_win(m, w):
    """合成音（單位音檔）的時間窗 w → 影片上對應的 (起, 迄)（用第二輪 DTW 的路徑）；對不到 → None"""
    if m.get("path") is None or w is None:
        return None
    v0, v1 = to_video(m, w[0], m["off"]), to_video(m, w[1], m["off"])
    if v0 is None or v1 is None or v1 - v0 < 0.05:
        return None
    return v0, v1


def rate_str(p):
    p = int(round(p))
    return "%+d%%" % p if p else "+0%"


def rate_num(s):
    m = re.fullmatch(r"\s*([+-]?\d+)\s*%\s*", s or "")
    if not m:
        raise C.Bad("語速要寫成 +10%% 或 -5%% 這種格式：%s" % s)
    return int(m.group(1))


class SynthFail(Exception):
    """edge-tts 合成失敗（服務端暫時拒絕、網路）"""


class Synth:
    """edge-tts 合成＋載入（快取在 <cache>/；同聲音同語速同文字只合成一次）"""

    def __init__(self, cache, a):
        """a＝命令列參數（--jobs、--edge-gap、--edge-stop → 環境變數 → 預設）；整個指令共用一個配速層（1.2.1）"""
        self.cache, self.waves, self.new, self.fail = cache, {}, 0, 0
        self.pace = C.EdgePace(getattr(a, "jobs", None), getattr(a, "edge_gap", None), getattr(a, "edge_stop", None))

    def get(self, texts, voice, rate, strict=False):
        """→ {文字: (mp3, words)}；停下時丟 C.EdgeStop（blocked／unsupported），已合成的在快取裡"""
        texts = list(dict.fromkeys(texts))
        audio, new, fail = C.synth_edge(texts, voice, rate, self.cache, pace=self.pace)
        self.new += new; self.fail += len(fail)
        if strict and fail:
            raise SynthFail("%d 句合成失敗（%s %s，例：%s）" % (len(fail), voice, rate, fail[0][:20]))
        return audio

    def wave(self, mp3):
        if mp3 not in self.waves:
            self.waves[mp3] = C.load_audio(mp3)
        return self.waves[mp3]


# ── 比對單位：影片可能是一句一句合成，也可能一段（一張投影片）一起合成；edge-tts 同一句在段落裡和單獨合成的聲音不同，
#    所以每句都用「單句」與「所在的段（以長停頓切）」兩種單位合成，取比較像的那個 ──

def chunk_groups(sents):
    """句子 → 段（句間停頓 ≥ max(1.2 秒, 1.6×中位數) 處切開）→ ([[句…]…], 門檻秒)"""
    if len(sents) < 2:
        return [list(sents)], None
    gaps = [b["start"] - a["end"] for a, b in zip(sents, sents[1:])]
    g = max(1.2, 1.6 * statistics.median(gaps))
    out, cur = [], [sents[0]]
    for r, gap in zip(sents[1:], gaps):
        if gap >= g:
            out.append(cur); cur = []
        cur.append(r)
    out.append(cur)
    return out, g


def units_of(sr, chunk_of, text):
    """一句 → 比對單位 [(種類, 單位文字, 單位在原文稿的起字)]：sent＝單句；chunk＝所在的段（段裡不只一句時）"""
    out = [("sent", text[sr["char_from"]:sr["char_to"]], sr["char_from"])]
    ch = chunk_of.get(sr["sent"])
    if ch and len(ch) > 1:
        a, b = ch[0]["char_from"], ch[-1]["char_to"]
        out.append(("chunk", text[a:b], a))
    return out


def span_time(words, text, a, b):
    """單位文字第 a～b 字（不含 b）在合成音裡的 (起, 迄) 秒：用字級時間戳，標點略過"""
    t0 = t1 = None
    for k in range(a, b):
        w = C.window(words, text, k, pad=0.0)
        if w:
            t0 = w[0]; break
    for k in range(b - 1, a - 1, -1):
        w = C.window(words, text, k, pad=0.0)
        if w:
            t1 = w[1]; break
    return t0, t1


def measure(vy, sr, unit, au, syn):
    """影片的這一句 vs 單位合成音裡的同一句 → match 結果（加上單位資訊；之後用來把合成音的時間對到影片）"""
    kind, text, frm = unit
    if text not in au:
        return None
    mp3, words = au[text]
    full = syn.wave(mp3)
    t0, t1 = span_time(words, text, sr["char_from"] - frm, sr["char_to"] - frm)
    if t0 is None:
        y, off = trim(full)
    else:
        s0 = max(0.0, t0 - 0.05)
        y, off = trim(full[int(s0 * SR):int((t1 + 0.25) * SR)])
        off += s0
    m = match(vy, sr["start"], sr["end"], y)
    m.update(vy=vy, full=full, off=off, words=words, text=text, frm=frm, unit=kind, seg_len=len(y) / SR)
    return m


def best_of(vy, sr, units, au, syn):
    ms = [m for m in (measure(vy, sr, u, au, syn) for u in units) if m]
    return min(ms, key=lambda m: m["d"]) if ms else None


def local_dist(m, k):
    """單位文字第 k 字的時間窗（合成音）與它對到的影片那一段 → MFCC＋DTW 距離（判斷原文／替換稿）"""
    w = C.window(m["words"], m["text"], k)
    vw = video_win(m, w)
    fa, fb = win_feats(m["full"], w), (win_feats(m["vy"], vw) if vw else None)
    return C.dist(fa, fb) if fa is not None and fb is not None else None


# ───────────────────────── media voice ─────────────────────────

def pick_sentences(sents, n):
    """挑 n 句：時間 snapped、長 2～6 秒優先，平均散在整支影片"""
    n = max(3, min(10, n))
    tiers = [lambda r: r["time_quality"] == "snapped" and 2.0 <= r["end"] - r["start"] <= 6.0,
             lambda r: r["time_quality"] == "snapped" and 1.2 <= r["end"] - r["start"] <= 10.0,
             lambda r: 1.0 <= r["end"] - r["start"] <= 12.0]
    pool = []
    for f in tiers:
        pool += [r for r in sents if f(r) and r not in pool]
        if len(pool) >= n:
            break
    pool.sort(key=lambda r: r["sent"])
    if len(pool) <= n:
        return pool
    return [pool[int(k * (len(pool) - 1) / (n - 1))] for k in range(n)]


def score_voice(a, vy, pick, units, syn, v):
    """一個候選聲音：估語速 → 用估出的語速再合成確認 → {rate, dist, dists, duration_ratio}；合成失敗 → SynthFail"""
    texts = [u[1] for r in pick for u in units[r["sent"]]]

    def at(rate):
        au = syn.get(texts, v, rate)
        miss = [t for t in dict.fromkeys(texts) if t not in au]
        if miss and au:  # 服務端偶爾拒絕（有些句子成功、有些失敗）：隔幾秒對失敗的再試一次；全部失敗＝這個聲音暫時不給，不再等
            time.sleep(RETRY_WAIT)
            au.update(syn.get(miss, v, rate))
        lost = [r["sent"] for r in pick if not any(u[1] in au for u in units[r["sent"]])]
        if lost:  # 每句至少要有「單句」或「整段」其中一種合成到，否則這個候選不算
            raise SynthFail("第 %s 句單句與整段都合成失敗（%s %s）" % ("、".join(map(str, lost)), v, rate))
        ms = [best_of(vy, r, units[r["sent"]], au, syn) for r in pick]
        ds = [m["d"] for m in ms]
        rs = [m["seg_len"] / max(0.05, m["b"] - m["a"]) for m in ms]  # 合成長÷影片長
        return statistics.median(ds), ds, statistics.median(rs), [m["unit"] for m in ms]
    base = None
    if a.rate:
        rate = rate_str(rate_num(a.rate))
    else:
        base = at("+0%")
        rate = rate_str((base[2] - 1) * 100)
    try:
        dm, ds, ratio2, us = base if rate == "+0%" and base else at(rate)
        if not a.rate and abs(ratio2 - 1) > 0.02:  # 用估出的語速再合成一次確認；還差 2% 以上就再修一次
            rate2 = rate_str((1 + rate_num(rate) / 100.0) * ratio2 * 100 - 100)
            if rate2 != rate:
                r2 = at(rate2)
                if r2[0] <= dm:
                    rate, (dm, ds, ratio2, us) = rate2, r2
    except C.EdgeStop as e:
        if e.kind != "unsupported":
            raise
        # 1.2.1：edge-tts 服務端不給這個聲音非預設語速（實測 zh-TW-YunJheNeural）→ 改用 +0% 的比對結果再判：
        # 原片語速若不是 +0%，距離會變大、通常比對不到（L3）；比對得到時 media verify 仍逐句檢查「同一段音」，對不上的句子列試聽
        if base is None:
            base = at("+0%")
        dm, ds, ratio2, us = base
        return {"rate": "+0%", "dist": round(dm, 3), "dists": [round(x, 3) for x in ds], "duration_ratio": round(ratio2, 4), "units": us,
                "rate_unsupported": e.rate, "note": "edge-tts 不給 %s 非預設語速（要 %s）：改用 +0%% 比對" % (e.voice, e.rate)}
    return {"rate": rate, "dist": round(dm, 3), "dists": [round(x, 3) for x in ds], "duration_ratio": round(ratio2, 4), "units": us}


def cmd_voice(a):
    d, meta = find_import(a.target, a)
    stem = meta["stem"]
    extra = [v.strip() for v in a.voice.split(",") if v.strip()]
    if extra and a.rate and len(extra) == 1:  # 使用者指定：跳過比對（verify 仍逐句檢查「同一段音」，對不上就 L3）
        meta["voice"] = {"engine": "edge-tts", "voice": extra[0], "rate": rate_str(rate_num(a.rate)), "method": "user", "passed": True,
                         "at": now(), "note": "使用者指定聲音與語速，沒有比對；media verify 仍逐句檢查「同一段音」，對不上的句子走 L3"}
        save_meta(d, meta)
        print("OK media voice %s：使用者指定 %s %s（沒有比對；media verify 仍逐句檢查）" % (stem, extra[0], meta["voice"]["rate"]))
        return 0
    max_d = a.max_dist if a.max_dist is not None else VOICE_MAX
    min_r = a.min_ratio if a.min_ratio is not None else VOICE_RATIO
    sents = read_sentences(d, stem)
    pick = pick_sentences(sents, a.sentences)
    cands = list(dict.fromkeys(list(VOICES) + extra))
    t0 = time.time()
    if len(pick) < 3:
        meta["voice"] = {"engine": "edge-tts", "voice": None, "rate": None, "method": "matched", "passed": False, "at": now(),
                         "note": "可用的句子不到 3 句（時間不確定或太短），無法比對"}
        save_meta(d, meta)
        print("NO-MATCH media voice %s：可用的句子不到 3 句，無法比對 → media verify 會走 L3" % stem)
        return 0
    text = C.read(os.path.join(d, stem + ".txt"))
    subtext = C.substitute([x for x in C.lexicon_rows(a) if x["status"] == C.DEFAULT_STATUS], text)[0]  # 影片也可能是用替換稿產生的
    groups, _ = chunk_groups(sents)
    chunk_of = {r["sent"]: g for g in groups for r in g}
    units = {r["sent"]: list(dict.fromkeys(units_of(r, chunk_of, text) + units_of(r, chunk_of, subtext))) for r in pick}
    vy = load_wav16(os.path.join(d, stem + ".audio.wav"))
    syn = Synth(a.cache or os.path.join(os.path.dirname(os.path.dirname(d)), "cache"), a)
    res, failed = {}, {}
    for v in cands:
        try:
            res[v] = score_voice(a, vy, pick, units, syn, v)
        except SynthFail as e:  # 服務端暫時不給這個聲音：這個候選不算，結果裡寫明
            failed[v] = str(e)
            print("WARN 候選聲音 %s 合成失敗，沒有比對：%s" % (v, e), file=sys.stderr)
        except C.EdgeStop as e:  # 連續失敗（服務暫時擋下）：停下；已合成的在快取裡
            if e.kind == "unsupported":
                failed[v] = str(e)
                print("WARN 候選聲音 %s 合成失敗，沒有比對：%s" % (v, e), file=sys.stderr)
                continue
            raise C.Bad("%s\n  media voice 已停下；稍後重跑會接著做（已合成的句子不重送）" % e)
    if not res:
        raise C.Bad("候選聲音全部合成失敗（edge-tts 服務端或網路問題）：稍後重跑 media voice")
    rank = sorted(res, key=lambda v: res[v]["dist"])
    best, second = rank[0], (rank[1] if len(rank) > 1 else None)
    db_, ds_ = res[best]["dist"], (res[second]["dist"] if second else None)
    ratio = (ds_ / max(db_, 1e-9)) if second else None
    passed = db_ < max_d and (ratio is None or ratio >= min_r)
    meta["voice"] = {"engine": "edge-tts", "voice": best if passed else None, "rate": res[best]["rate"] if passed else None,
                     "method": "matched", "passed": passed, "at": now(), "best": best, "second": second,
                     "ratio": None if ratio is None else round(ratio, 3), "thresholds": {"max_dist": max_d, "min_ratio": min_r},
                     "sentences": [r["sent"] for r in pick], "candidates": res, "failed": failed, "synth_new": syn.new, "synth_fail": syn.fail,
                     "seconds": round(time.time() - t0), "pace": syn.pace.summary()}
    save_meta(d, meta)
    det = "最近 %s %s（距離 %.2f）%s" % (best, res[best]["rate"], db_, "；次近 %s（%.2f，比值 %.2f）" % (second, ds_, ratio) if second else "")
    if res[best].get("rate_unsupported"):
        det += "；%s" % res[best]["note"]
    if failed:
        det += "；合成失敗沒有比對：%s" % "、".join(failed)
    if passed:
        print("OK media voice %s：比對到 %s %s（%s；%d 句、新合成 %d、%.0f 秒）" % (stem, best, res[best]["rate"], det, len(pick), syn.new, time.time() - t0))
    else:
        print("NO-MATCH media voice %s：比對不到原聲音（%s；門檻 距離 < %.2f 且 比值 ≥ %.2f）。\n"
              "  可以：① media verify 只出試聽清單（L3，不自動判讀）；② 換指定的引擎／聲音依字幕整支重產（C：media fix --mode c）。"
              "不要自己指定一個聲音硬套三級門檻。" % (stem, det, max_d, min_r))
    return 0


# ───────────────────────── media verify ─────────────────────────

def clip(ff, meta, a_, b_, path):
    """從原檔切一段聲音（前後各補 CLIP_PAD 秒）→ wav（原取樣率）"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    s = max(0.0, a_ - CLIP_PAD)
    e = min(meta["media"]["duration"], b_ + CLIP_PAD)
    run_ff([ff, "-nostdin", "-v", "error", "-y", "-ss", "%.3f" % s, "-to", "%.3f" % e, "-i", meta["media"]["path"],
            "-map", "0:a:%d" % meta["media"]["audio_stream"], "-vn", "-sn", "-dn", "-c:a", "pcm_s16le", path], "切影片片段")


def l3_row(r, s, clip_rel, mt, sd, note):
    row = dict(r)
    for k in C.VERIFY_COLS:
        row.setdefault(k, "-")
    row.update(applied="0", pred="-", tier="listen", best="-", other="-", dists="-", fix_char="-", fix_pred="-", fix_tier="-",
               fix_best="-", window="-", tts=s, level="L3", media=clip_rel, media_time=mt, media_pos="-", same_dist=sd, media_note=note,
               tts_unit="-", unit_pos="-")
    return row


def guard(m, row, v, au2, vs):
    """L1 的逐處把關：影片在這一處的聲音，要最接近 verify 在合成音上判出的讀音（合成音本身算 pred 那一讀）。
    → (通過?, 說明)；對不到影片時間 → (False, …)"""
    pos = int(row["pos"])
    w = C.window(m["words"], m["text"], pos)
    vw = video_win(m, w)
    fv = win_feats(m["vy"], vw) if vw else None
    if fv is None:
        return False, "影片這一處對不到時間"
    per = {}
    own = win_feats(m["full"], w)
    if own is not None:
        per[v["pred"]] = C.dist(fv, own)
    for rd, _, t in vs:
        if t in au2:
            fr = win_feats(syn_wave(au2[t][0]), C.window(au2[t][1], t, pos))
            if fr is not None:
                per[rd] = min(per.get(rd, 1e9), C.dist(fv, fr))
    if len(per) < 2:
        return False, "參考音不夠，無法把關"
    near = min(per, key=per.get)
    if near != v["pred"]:
        return False, "影片這一處較像 %s，合成音判為 %s（%s）" % (near, v["pred"], ",".join("%s=%.2f" % x for x in sorted(per.items(), key=lambda x: x[1])))
    return True, ""


SYN = None


def syn_wave(mp3):
    return SYN.wave(mp3)


def verify_stop(e, syn, voice, rate):
    """media verify 的合成停下：unsupported（聲音不給這個語速）→ 回空的結果，之後的句子列試聽；blocked（連續失敗）→ 停下、寫原因"""
    if e.kind == "unsupported":
        print("WARN %s" % e, file=sys.stderr)
        return {}
    raise C.Bad("%s\n  media verify 已停下（%s %s）：沒有寫出 verify.tsv；稍後重跑 media verify 會接著做（已合成的參考音在 %s，不重送）"
                % (e, voice, rate, syn.cache))


def cmd_verify(a):
    global SYN
    t0 = time.time()
    d, meta = find_import(a.target, a)
    stem = meta["stem"]
    out = os.path.abspath(a.out or os.path.join(d, "report"))
    detect = os.path.abspath(a.detect or os.path.join(d, "report", "detect.tsv"))
    if not os.path.isfile(detect):
        raise C.Bad("找不到 detect 的結果 %s：先對原文稿跑 detect，例如\n  polyphone.py detect \"%s\" --out \"%s\" --moe none（g2pW 模型：polyphone.py model download）"
                    % (detect, os.path.join(d, stem + ".txt"), detect))
    if not os.path.isfile(meta["media"]["path"]) or sha256(meta["media"]["path"]) != meta["media"]["sha256"]:
        raise C.Bad("%s 不見了或改過了：重跑 media import" % meta["media"]["path"])
    ff = C.ffmpeg_bin("ffmpeg")
    rules = C.policy_rows(a)
    C.require_moe(detect, "detect TSV")
    rows = [r for r in C.tsv_rows(detect, C.DETECT_COLS_MIN) if r["page"] == stem]
    if not rows:
        raise C.Bad("%s 裡沒有 %s 的位置（要對 %s 跑 detect）" % (detect, stem, os.path.join(d, stem + ".txt")))
    text = C.read(os.path.join(d, stem + ".txt"))
    sl = read_sentences(d, stem)
    sents = {r["sent"]: r for r in sl}
    allsent = {n: (at, s) for n, at, s in C.sentences(text)}
    for r in rows:
        n = int(r["sent"])
        if n not in allsent or allsent[n][1].replace("\t", " ").replace("\r", " ").replace("\n", " ") != r["sentence"]:
            raise C.Bad("%s 與目前的 %s.txt 不一致（第 %d 句）：重跑 detect" % (detect, stem, n))
    want = {s.strip() for s in a.status.split(",") if s.strip() and s.strip() != "none"}
    lex = C.lexicon_rows(a)
    subtext = C.substitute([x for x in lex if x["status"] in want], text)[0]  # 套詞表的替換稿（影片可能是用它產生的）
    C.EXACT, C.CLEAR, C.MARGIN = a.exact, a.clear, a.margin
    same = a.same if a.same is not None else SAME
    mism = a.mismatch if a.mismatch is not None else MISMATCH
    chars = set(a.chars) if a.chars else None
    full = set(C.RISK) if a.full == "all" else set(a.full)
    import random
    rng = random.Random(a.seed)
    pool, groups_ = [], {}
    for r in rows:
        if chars and r["char"] not in chars:
            continue
        r["skip"] = C.eligible(r, rules)
        if r["skip"] in (None, "no-ref"):
            pool.append(r)
    pick = [r for r in pool if r["char"] in full or r["skip"] == "no-ref"]
    for r in pool:
        if r["char"] not in full and r["skip"] is None:
            groups_.setdefault((r["char"], r["expected"]), []).append(r)
    for key in sorted(groups_):
        g = groups_[key]
        pick += g if a.sample < 0 else rng.sample(g, min(a.sample, len(g)))
    order = {id(r): k for k, r in enumerate(rows)}
    pick.sort(key=lambda r: order[id(r)])
    voice = meta.get("voice") or {}
    use_l1 = bool(a.level == "auto" and voice.get("passed") and voice.get("voice"))
    why_l3 = ("指定 --level L3" if a.level == "L3" else
              "還沒跑 media voice" if not voice else
              "比對不到原聲音（media voice）" if not voice.get("passed") else "")
    by_sent = {}
    for r in pick:
        by_sent.setdefault(int(r["sent"]), []).append(r)
    clips = {n: "clips/%s-s%03d.wav" % (stem, n) for n in by_sent if n in sents}
    stats = {"L1": 0, "L3": 0, "mismatch": 0, "not_same": 0, "ambiguous": 0, "guard": 0, "synth_new": 0, "synth_fail": 0, "synth_l3": 0,
             "sentences": len(by_sent), "units": {"sent": 0, "chunk": 0}}
    done, syn, unsup = [], None, None
    groups, gap_thr = chunk_groups(sl)
    chunk_of = {r["sent"]: g for g in groups for r in g}
    if use_l1:
        syn = SYN = Synth(a.cache or os.path.join(os.path.dirname(os.path.dirname(d)), "cache"), a)
        vy = load_wav16(os.path.join(d, stem + ".audio.wav"))
        vname, vrate = voice["voice"], voice["rate"]
        units = {}
        for n in by_sent:
            if n in sents:
                units[n] = {"orig": units_of(sents[n], chunk_of, text)}
                us = units_of(sents[n], chunk_of, subtext)
                if any(u[1] != o[1] for u, o in zip(us, units[n]["orig"])):
                    units[n]["sub"] = us
        try:
            au = syn.get([u[1] for n in units for k in units[n] for u in units[n][k]], vname, vrate)
        except C.EdgeStop as e:
            au, unsup = verify_stop(e, syn, vname, vrate), str(e)
    t_loop, last_p, n_all = time.time(), time.time(), len(by_sent)
    for k_s, n in enumerate(sorted(by_sent)):
        if use_l1 and time.time() - last_p >= C.EDGE_REPORT:  # 1.2.1：逐句合成參考音的整體進度
            last_p = time.time()
            el = last_p - t_loop
            print("  media verify：%d/%d 句、%.0f 秒、剩約 %.0f 分（參考音新合成 %d、失敗 %d；同時 %d、間隔 %.1f 秒）" % (
                k_s, n_all, el, el / max(k_s, 1) * (n_all - k_s) / 60, syn.new, syn.fail, syn.pace.jobs, syn.pace.interval()),
                file=sys.stderr, flush=True)
        rs, sr = by_sent[n], sents.get(n)
        at, s = allsent[n]
        mt = "%.2f-%.2f" % (sr["start"], sr["end"]) if sr else "-"
        if not use_l1 or sr is None:
            for r in rs:
                done.append(l3_row(r, s, clips.get(n, "-"), mt, "-", why_l3 or "句子時間對不上"))
            stats["L3"] += len(rs)
            continue
        if unsup:  # 這個聲音不給這個語速：L1 做不了 → 列試聽
            for r in rs:
                done.append(l3_row(r, s, clips.get(n, "-"), mt, "-", "%s：%s；重跑 media voice（1.2.1 起改用 +0%% 比對）" % (SYNTH_FAIL, unsup)))
            stats["L3"] += len(rs); stats["synth_l3"] += len(rs)
            continue
        ms = {k: best_of(vy, sr, us, au, syn) for k, us in units[n].items()}
        ms = {k: m for k, m in ms.items() if m}
        if not ms:
            for r in rs:
                done.append(l3_row(r, s, clips.get(n, "-"), mt, "-", "%s（這一句的單句與整段都沒有合成到）" % SYNTH_FAIL))
            stats["L3"] += len(rs); stats["synth_l3"] += len(rs)
            continue
        best = min(ms.values(), key=lambda m: m["d"])
        ok = {k: m for k, m in ms.items() if m["d"] < same}
        if not ok:
            note = ("字幕與語音不符（最近距離 %.2f ≥ %.2f）" % (best["d"], mism)) if best["d"] >= mism else \
                ("影片這一句和 %s %s 的合成不是同一段音（距離 %.2f ≥ %.2f）" % (vname, vrate, best["d"], same))
            stats["mismatch" if best["d"] >= mism else "not_same"] += 1
            for r in rs:
                done.append(l3_row(r, s, clips.get(n, "-"), "%.2f-%.2f" % (best["a"], best["b"]), "%.2f" % best["d"], note))
            stats["L3"] += len(rs)
            continue
        choice = None
        if len(ok) == 1:
            choice = next(iter(ok))
        else:  # 原文與替換稿都像：看差異處的局部距離
            mo, msub = ok["orig"], ok["sub"]
            diff = [k for k in range(sr["char_from"], sr["char_to"]) if text[k] != subtext[k]]
            lo = [x for x in (local_dist(mo, k - mo["frm"]) for k in diff) if x is not None]
            ls = [x for x in (local_dist(msub, k - msub["frm"]) for k in diff) if x is not None]
            if lo and ls:
                so, ss_ = sum(lo) / len(lo), sum(ls) / len(ls)
                if max(so, ss_) / max(min(so, ss_), 1e-9) >= LOCAL_RATIO:
                    choice = "orig" if so < ss_ else "sub"
        kinds = [choice] if choice else ["orig", "sub"]
        plan, need = {}, []
        for kind in kinds:
            m = ok[kind]
            t = m["text"]
            for r in rs:
                up = int(r["page_pos"]) - m["frm"]
                skip = t[up] if t[up] != text[int(r["page_pos"])] else None
                vs = C.variants(t, up, r["char"], skip) if r["char"] in C.REFS and r["skip"] is None else []
                plan[(kind, id(r))] = (up, skip, vs)
                need += [t] + [x for _, _, x in vs]
        try:
            au2 = syn.get(need, vname, vrate)
        except C.EdgeStop as e:
            au2, unsup = verify_stop(e, syn, vname, vrate), str(e)
        feats_, waves_ = {}, {}
        for r in rs:
            res = {}
            for kind in kinds:
                m = ok[kind]
                up, skip, vs = plan[(kind, id(r))]
                row = dict(r, pos=str(up), applied="1" if skip else "0", lex_char=skip or r["lex_char"])
                v = C.verdict(row, m["text"], au2, feats_, waves_) if vs else None
                res[kind] = (row, v, vs)
            if choice:
                kind = choice
            else:
                ps = {k: (v["pred"] if v else None) for k, (_, v, _) in res.items()}
                if len(set(ps.values())) == 1:
                    kind = min(ok, key=lambda k: ok[k]["d"])
                else:
                    stats["ambiguous"] += 1
                    done.append(l3_row(r, s, clips.get(n, "-"), "%.2f-%.2f" % (best["a"], best["b"]), "%.2f" % best["d"],
                                       "分不出影片用的是原文還是替換稿，兩者判讀不同"))
                    stats["L3"] += 1
                    continue
            row, v, vs = res[kind]
            m = ok[kind]
            stats["units"][m["unit"]] += 1
            k0 = int(r["page_pos"]) - int(r["pos"]) - m["frm"]  # 句子在單位文字裡的起字
            base_cols = {"tts_unit": m["text"], "unit_pos": row["pos"], "media": clips.get(n, "-"),
                         "media_time": "%.2f-%.2f" % (m["a"], m["b"]), "same_dist": "%.2f" % m["d"]}
            note = ("替換稿" if kind == "sub" else "原文") + ("、整段合成" if m["unit"] == "chunk" else "、單句合成")
            if v is None:  # 沒有參考音（no-ref）或合成失敗：L1 也判不了 → 試聽
                out_row = l3_row(r, s, clips.get(n, "-"), base_cols["media_time"], base_cols["same_dist"],
                                 note + ("；沒有參考音" if r["skip"] == "no-ref" else "；" + SYNTH_FAIL))
                done.append(out_row); stats["L3"] += 1
                if r["skip"] != "no-ref":
                    stats["synth_l3"] += 1
                continue
            g_ok, g_note = guard(m, row, v, au2, vs)
            if not g_ok:
                stats["guard"] += 1
                done.append(l3_row(r, s, clips.get(n, "-"), base_cols["media_time"], base_cols["same_dist"], note + "；" + g_note))
                stats["L3"] += 1
                continue
            row.update({k: v.get(k, row.get(k, "-")) for k in C.VERIFY_COLS if k in v or k not in row})
            row["pos"], row["tts"] = r["pos"], m["text"][k0:k0 + len(s)] if k0 >= 0 else s
            w = (float(x) for x in v["window"].split("-")) if v.get("window", "-") not in ("-", None) else None
            vw = video_win(m, tuple(w)) if w else None
            row.update(base_cols, level="L1", media_pos="%.2f-%.2f" % vw if vw else "-", media_note=note)
            done.append(row)
            stats["L1"] += 1
    for n, rel in clips.items():
        sr = sents[n]
        clip(ff, meta, sr["start"], sr["end"], os.path.join(out, rel))
    if syn:
        stats["synth_new"], stats["synth_fail"] = syn.new, syn.fail
    os.makedirs(out, exist_ok=True)
    vpath = os.path.join(out, "verify.tsv")
    cols = C.VERIFY_COLS + MEDIA_COLS
    with open(vpath + ".tmp", "w", encoding="utf-8", newline="") as w:
        w.write(C.tsv_line(cols))
        for r in done:
            w.write(C.tsv_line([r.get(k, "-") for k in cols]))
    os.replace(vpath + ".tmp", vpath)
    level = "L1" if stats["L1"] and not stats["L3"] else "L3" if not stats["L1"] else "L1+L3"
    vm = {"engine": "edge-tts", "voice": voice.get("voice") if use_l1 else "-", "rate": voice.get("rate") if use_l1 else "-",
          "cache": os.path.abspath(syn.cache) if syn else "-", "detect": detect, "full": "".join(sorted(full & set(C.RISK))),
          "sample": a.sample, "seed": a.seed, "status": sorted(want), "standard": C.STANDARD,
          "thresholds": {"exact": C.EXACT, "clear": C.CLEAR, "margin": C.MARGIN},
          "runs": [{"at": now(), "seconds": round(time.time() - t0), "positions": len(done), "pool": len(pool),
                    "synth_new": stats["synth_new"], "synth_fail": stats["synth_fail"], "judged": stats["L1"],
                    "pace": syn.pace.summary() if syn else None}],
          "media": {"version": MEDIA_VERSION, "stem": stem, "import_dir": d, "media": meta["media"]["name"], "subs": meta["subs"]["name"],
                    "level": level, "counts": stats, "same": same, "mismatch": mism, "chunk_gap": gap_thr, "voice": voice or None,
                    "l3_reason": why_l3 or None, "clip_pad": CLIP_PAD, "synth_unsupported": unsup,
                    "uncalibrated": bool(use_l1 and (voice.get("voice") != C.DEFAULT_VOICE or voice.get("rate") != "+0%"))}}
    jwrite(os.path.join(out, "verify-meta.json"), vm)
    meta["verify"] = {"at": now(), "level": level, "L1": stats["L1"], "L3": stats["L3"], "out": os.path.relpath(out, d).replace("\\", "/")}
    save_meta(d, meta)
    print("OK media verify %s：%s；L1 %d 處、L3 %d 處（只供試聽）%s%s%s%s；新合成 %d、%.0f 秒 → %s" % (
        stem, level, stats["L1"], stats["L3"], "；字幕與語音不符 %d 句" % stats["mismatch"] if stats["mismatch"] else "",
        "；不是同一段音 %d 句" % stats["not_same"] if stats["not_same"] else "",
        "；%s %d 處（列試聽）" % (SYNTH_FAIL, stats["synth_l3"]) if stats["synth_l3"] else "",
        "；%s" % why_l3 if why_l3 else "", stats["synth_new"], time.time() - t0, vpath))
    if unsup:
        print("WARN %s：%s → 這些句子列試聽；重跑 media voice（1.2.1 起改用 +0%% 比對）再跑 media verify" % (SYNTH_FAIL, unsup), file=sys.stderr)
    if vm["media"]["uncalibrated"]:
        print("WARN verify 的三級門檻只對 %s +0%% 校準過；%s %s 的 L1 判讀請多試聽（references/verify-method.md）" % (
            C.DEFAULT_VOICE, voice.get("voice"), voice.get("rate")), file=sys.stderr)
    if a.no_report:
        return 0
    a.verify, a.detect, a.out = vpath, detect, out
    return C.cmd_report(a)


# ───────────────────────── media fix（A 修正稿、C 整支重配音） ─────────────────────────
# 修正計畫 <檔名>.fix.tsv（A、C 共用；格式寫在 references/existing-media.md〈修正計畫〉，讀音校正工具 1.1.0 讀它）：
#   每處一列：句號、字位置、原字（詞）、該唸的讀音、替換字、修法（substitute／phoneme／both）、來源（lexicon:<層>／verify:<級>:<判定>／readings:<信心>）
#   由四層詞表（status＝--status）、media verify 的唸錯處、讀音標註檔算出；檔頭記詞表雜湊，詞表後來改了，下一次 media fix 會提示並重算。

FIX_COLS = ["sent", "pos", "sent_pos", "len", "src", "reading", "dst", "fix", "source", "note"]
GAP_KEEP = 0.15         # C：借用段後空檔時，和下一段起點之間至少留 150 ms
TEMPO_MIN, TEMPO_MAX = 0.92, 1.08   # C：整體比例只在 0.92～1.08 倍內做；每段的總速度（整體×單段）不超過 1.08 倍
TEMPO_SKIP = 0.01       # 整體比例和 1 差不到 1% 就不調
FADE = 0.005            # 每段頭尾 5 ms 淡入淡出（避免爆音）
AUDIO_ENC = {"aac": "aac", "mp3": "libmp3lame", "opus": "libopus", "vorbis": "libvorbis", "flac": "flac", "alac": "alac",
             "ac3": "ac3", "eac3": "eac3", "pcm_s16le": "pcm_s16le", "pcm_s24le": "pcm_s24le", "pcm_f32le": "pcm_f32le"}
VIDEO_ENC = {"h264": "libx264", "hevc": "libx265", "vp9": "libvpx-vp9", "vp8": "libvpx", "av1": "libaom-av1", "mpeg4": "mpeg4"}
B_HELP = """media fix --mode b（只換改過的句子、出新影片）1.1.0 不提供。
  理由：B 只在原聲音可重現時能用，而那種影片用 C（--mode c，預設用比對到的原聲音整支重產）幾乎可以取代；
  B 獨有的接縫、響度對齊、聲音比對誤判時的混聲是風險最高的部分，有背景音樂時也不能做。
  改用：--mode a（修正稿，交回原流程重產）或 --mode c（整支重配音、對齊畫面、新字幕）。說明：references/existing-media.md〈限制〉"""


def norm(p):
    return os.path.normcase(os.path.realpath(p))


def cue_rows(d, stem):
    rows = C.tsv_rows(os.path.join(d, stem + ".cues.tsv"))
    for r in rows:
        r["char_from"], r["char_to"] = int(r["char_from"]), int(r["char_to"])
        r["start"], r["end"] = float(r["start"]), float(r["end"])
    return rows


def lexicon_hash(a):
    """四層詞表＋政策表（實際用到的檔案，依層的順序）的 SHA-256 → (雜湊, [(層, 種類, 檔)])"""
    h, used = hashlib.sha256(), []
    for kind in ("lexicon", "policy"):
        for layer, f in C.layer_files(a, kind):
            h.update(("%s:%s\n" % (kind, layer)).encode())
            try:
                h.update(open(f, "rb").read())
            except OSError:
                h.update(b"-")
            used.append((layer, kind, f))
    return h.hexdigest(), used


def pick_voice(a, meta):
    """→ (聲音, 語速, 怎麼決定的)：--voice ＞ media voice 比對到的原聲音（edge-tts）＞ zh-TW-HsiaoChenNeural +0%"""
    v = meta.get("voice") or {}
    rate = rate_str(rate_num(a.rate)) if a.rate else None
    if a.voice:
        return a.voice, rate or "+0%", "--voice 指定"
    if a.engine == "edge-tts" and v.get("passed") and v.get("voice"):
        return v["voice"], rate or v["rate"], "media voice 比對到的原聲音（%s）" % ("使用者指定" if v.get("method") == "user" else "比對")
    if a.engine == "azure":
        try:
            sv = C.azure_module().stored_voice()
        except Exception:  # noqa: BLE001  —— 共用區位置不合規則：用預設
            sv = None
        if sv:
            return sv, rate or "+0%", "共用區的 Azure 預設聲音"
    return C.DEFAULT_VOICE, rate or "+0%", "預設（%s）" % ("比對不到原聲音" if v else "沒有跑 media voice")


def fix_row(text, sents, pos, src, reading, dst, fix, source, note):
    n, at = next(((k, at) for k, at, s in sents if at <= pos < at + len(s)), (0, 0))
    return {"sent": n, "pos": pos, "sent_pos": pos - at, "len": len(src), "src": src, "reading": reading or "-", "dst": dst or "-",
            "fix": fix, "source": source, "note": note or "-"}


class Clash(Exception):
    """原文已含詞表的替換字詞：印 ERR、exit 1（同 apply）"""


def build_plan(a, d, meta, text):
    """→ (計畫列 list, 資訊 dict)；原文已含替換字詞時 raise Clash（同 apply 的 ERR）"""
    stem = meta["stem"]
    want = {s.strip() for s in a.status.split(",") if s.strip()}
    rows = C.lexicon_rows(a)
    clash = sorted({x for x in C.tokens(rows) if x in text})
    if clash:
        raise Clash("原文已含詞表的替換字詞（還原與 check 會分不出來；改詞表的替換字）：%s" % "、".join(clash))
    use = [r for r in rows if r["status"] in want]
    sents = C.sentences(text)
    plan, span = [], {}
    for i, r in C.substitute(use, text)[1]:  # 與 apply（substitute）同一套比對
        x = fix_row(text, sents, i, r["src"], r["reading"], r["dst"], "substitute", "lexicon:" + r["layer"], r["where"])
        plan.append(x)
        for k in range(i, i + len(r["src"])):
            span[k] = x
    for i, r in C.match([r for r in use if r["reading"]], text):  # 與 apply --mode ssml-sapi 同一套比對
        x = span.get(i)
        if x and x["pos"] == i and x["src"] == r["src"]:
            x["fix"] = "both"
            continue
        over = any(k in span for k in range(i, i + len(r["src"])))
        y = fix_row(text, sents, i, r["src"], r["reading"], "", "phoneme", "lexicon:" + r["layer"],
                    r["where"] + ("（和替換字的詞條重疊：只用在 SSML）" if over else "（詞表沒有替換字：edge-tts 改不了，列試聽）"))
        plan.append(y)
        for k in range(i, i + len(r["src"])):
            span.setdefault(k, y)
    info = {"stem": stem, "status": sorted(want), "layers": a.layers, "sources": {"lexicon": len(plan)}}
    used = set()
    # media verify 判出的唸錯處（L1；exact／clear 且不是預期讀音）：詞表沒涵蓋的才另加一列
    vpath = None if a.verify == "none" else (a.verify or os.path.join(d, "report", "verify.tsv"))
    if vpath and os.path.isfile(vpath):
        rules = C.policy_rows(a)
        det = {}
        dpath = a.detect or os.path.join(d, "report", "detect.tsv")
        if os.path.isfile(dpath):
            det = {r["page_pos"]: r for r in C.tsv_rows(dpath, C.DETECT_COLS_MIN) if r["page"] == stem}
        n_v = 0
        for r in C.tsv_rows(vpath, C.VERIFY_COLS):
            if r["page"] != stem:
                continue
            dr = det.get(r["page_pos"], {})
            r.update(lex_reading=dr.get("lex_reading", "-"), moe=dr.get("moe", "-"), base=dr.get("base", "g2pw"))
            res, exp, _ = C.classify(r, rules)
            if res != "wrong":
                continue
            p = int(r["page_pos"])
            if p >= len(text) or text[p] != r["char"]:
                raise C.Bad("%s 與原文稿對不上（位置 %d）：重跑 media verify" % (vpath, p))
            x = span.get(p)
            if x:
                x["note"] += "；media verify 也判唸錯（%s，唸成 %s）" % (r["tier"], r["pred"])
                if r.get("applied") == "1":
                    x["note"] += "——影片已用替換字仍唸錯：請試聽、改詞表的替換字"
                continue
            homs = C.REFS.get(r["char"], {}).get(exp, "")
            pref = [r["fix_char"]] if r.get("fix_char") in homs and r.get("fix_pred") == exp and r.get("fix_tier") in ("exact", "clear") else []
            cand = [h for h in pref + list(homs) if h != r["char"] and h not in text and h not in used]
            dst = cand[0] if cand else ""
            used.add(dst)
            y = fix_row(text, sents, p, r["char"], exp, dst, "both" if dst else "phoneme", "verify:%s:%s" % (r.get("level") or "-", r["tier"]),
                        "media verify：唸成 %s（最近 %s）%s" % (r["pred"], r["best"], "" if dst else "；refs.tsv 沒有可用的同音字：edge-tts 改不了，列試聽"))
            plan.append(y); span[p] = y; n_v += 1
        info["sources"]["verify"] = n_v
        info["verify"] = {"path": os.path.abspath(vpath), "sha256": sha256(vpath)}
    # 讀音標註檔（review／讀音校正工具；同 apply --readings：詞表命中以外的位置、信心 --readings-confidence 以上）
    rpath = None if a.readings == "none" else (a.readings or os.path.join(d, stem + ".readings.tsv"))
    if rpath and os.path.isfile(rpath):
        ann, errs = C.load_readings(rpath, text, strict_fill=False)
        if errs:
            raise C.Bad("讀音標註檔 %s 有錯（先跑 review check）：%s" % (rpath, "；".join(errs[:5])))
        allow = C.CONFIDENCE[:C.CONFIDENCE.index(a.readings_confidence) + 1]
        n_r = 0
        for i in sorted(ann):
            x = ann[i]
            if i in span or x["conf"] not in allow:
                continue
            cand = [h for h in C.REFS.get(x["字"], {}).get(x["reading"], "") if h != x["字"] and h not in text and h not in used]
            dst = cand[0] if cand else ""
            used.add(dst)
            y = fix_row(text, sents, i, x["字"], x["reading"], dst, "both" if dst else "phoneme", "readings:%s" % x["conf"],
                        (x.get("理由") or "-")[:60])
            plan.append(y); span[i] = y; n_r += 1
        info["sources"]["readings"] = n_r
        info["readings"] = {"path": os.path.abspath(rpath), "sha256": sha256(rpath)}
    # 1.2.3：讀音校正確認的讀音（--confirmed）：最優先——蓋過詞表、verify、讀音標註檔；一處只標一次。確認的讀音和計畫已給的相同、替換字也沒換 → 照舊
    if getattr(a, "confirmed", None):
        conf = load_confirmed(a.confirmed, text)
        n_c, n_same = apply_confirmed(text, sents, plan, conf, used)
        info["sources"]["confirmed"] = n_c
        info["confirmed"] = {"path": os.path.abspath(a.confirmed), "sha256": sha256(a.confirmed)}
        a._confirmed = conf
        a._confirmed_info = {"total": len(conf), "applied": n_c, "same": n_same}
    plan.sort(key=lambda r: (r["pos"], r["fix"] == "phoneme"))
    info["lexicon_sha256"], files = lexicon_hash(a)
    info["lexicon_files"] = ["%s %s %s" % x for x in files]
    info["text_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return plan, info


CONFIRMED_COLS = ["位置", "字", "讀音", "替換"]


def load_confirmed(path, text):
    """--confirmed（1.2.3，讀音校正寫的）→ {位置: {"char", "reading", "repl"}}。每處一列：位置（原文稿的字位置）、字、讀音（一個注音音節）、
    替換（edge-tts 用的同音字，一個字；- 或空白＝原字不換）；# 開頭是註解。格式不對 → Bad（不悄悄略過）"""
    head, rows, _ = C.raw_rows(path)
    if head is None:
        raise C.Bad("讀不到確認讀音檔或沒有表頭：%s" % path)
    miss = [c for c in CONFIRMED_COLS[:3] if c not in head]
    if miss:
        raise C.Bad("確認讀音檔 %s 的表頭少了欄：%s" % (path, "、".join(miss)))
    out, errs = {}, []
    for k, r in enumerate(rows, 1):
        where = "第 %d 筆（位置 %s）" % (k, r.get("位置", ""))
        try:
            i = int(r["位置"])
        except ValueError:
            errs.append("%s：位置不是整數" % where); continue
        if not 0 <= i < len(text) or text[i] != r["字"]:
            errs.append("%s：原文這個位置是「%s」，確認讀音檔寫「%s」（稿件改過？重新確認）" % (where, text[i] if 0 <= i < len(text) else "-", r["字"])); continue
        if i in out:
            errs.append("%s：位置重複" % where); continue
        rd = C.norm_syl(r["讀音"])
        if rd is None:
            errs.append("%s「%s」：讀音不是一個合法的注音音節：%s" % (where, r["字"], r["讀音"])); continue
        repl = (r.get("替換") or "").strip()
        repl = "" if repl in ("", "-", r["字"]) else repl
        if repl and (len(repl) != 1 or not C.HAN1.match(repl)):
            errs.append("%s「%s」：替換要是一個漢字：%s" % (where, r["字"], repl)); continue
        out[i] = {"char": r["字"], "reading": rd, "repl": repl}
    if errs:
        raise C.Bad("確認讀音檔 %s 有錯：%s" % (path, "；".join(errs[:5])))
    return out


def apply_confirmed(text, sents, plan, conf, used):
    """把確認的讀音套進修正計畫（就地改 plan）→ (套用處數, 和計畫相同而照舊的處數)。
    一處只標一次：只涵蓋這一字的列（詞表單字、verify、讀音標註檔）拿掉；多字詞條只改這一字的讀音（Azure）與替換字（edge-tts），其他字照舊。
    edge-tts：用確認時選的替換字；沒選（原字）就不換——詞表原本替換了這一字也改回原字。"""
    n_c = n_same = 0
    for p in sorted(conf):
        rd, repl, ch = conf[p]["reading"], conf[p]["repl"], conf[p]["char"]
        cov = [x for x in plan if x["pos"] <= p < x["pos"] + x["len"]]
        cur = set()
        for x in cov:
            syl = x["reading"].split() if x["reading"] != "-" else []
            if x["fix"] in ("phoneme", "both") and len(syl) == x["len"]:
                cur.add(C.norm_syl(C.bopo(syl[p - x["pos"]])))
        subs = [x for x in cov if x["fix"] in ("substitute", "both") and x["dst"] != "-"]
        sub_now = subs[0]["dst"][p - subs[0]["pos"]] if subs else ""
        if cur == {rd} and (not repl or repl == sub_now):
            n_same += 1          # 確認的就是計畫已給的讀音（例：詞表預設讀音）→ 照舊，修正計畫與快取都不變
            continue
        tag = "讀音校正確認 位置 %d：%s%s" % (p, rd, "、替換 %s" % repl if repl else "")
        for x in cov:
            if x["len"] == 1:
                plan.remove(x)
                continue
            o = p - x["pos"]
            syl = x["reading"].split() if x["reading"] != "-" else []
            if x["fix"] in ("phoneme", "both"):
                if len(syl) == x["len"]:
                    syl[o] = rd
                    x["reading"] = " ".join(syl)
                else:            # 讀音拆不成逐字：這個詞條不再標注音（這一字另外一列）
                    x["fix"] = "substitute" if x["fix"] == "both" else "drop"
            if x["fix"] in ("substitute", "both") and x["dst"] != "-":
                dl = list(x["dst"])
                dl[o] = repl or ch
                x["dst"] = "".join(dl)
                if x["dst"] == x["src"]:
                    x["dst"] = "-"
                    x["fix"] = "phoneme" if x["fix"] == "both" else "drop"
            x["source"] += "+confirmed"
            x["note"] = (x["note"] + "；" if x["note"] not in ("", "-") else "") + tag
            if x["fix"] == "drop":
                plan.remove(x)
        left = [x for x in plan if x["pos"] <= p < x["pos"] + x["len"]]
        has_ph = any(x["fix"] in ("phoneme", "both") for x in left)
        has_sub = any(x["fix"] in ("substitute", "both") and x["dst"] != "-" for x in left)
        dst = repl if repl and not has_sub else ""
        if repl:
            used.add(repl)
        if not has_ph or dst:
            fix = ("both" if not has_ph else "substitute") if dst else "phoneme"
            plan.append(fix_row(text, sents, p, ch, rd, dst, fix, "confirmed", tag + ("" if dst or has_sub else "（沒有選替換字：edge-tts 照原字送）")))
        n_c += 1
    return n_c, n_same


def plan_apply(text, plan):
    """→ (edge-tts 用的替換稿, SSML 用的命中 [(位置, 詞條)])"""
    out = list(text)
    for r in plan:
        if r["fix"] in ("substitute", "both") and r["dst"] != "-":
            out[r["pos"]:r["pos"] + r["len"]] = r["dst"]
    tts = "".join(out)
    if len(tts) != len(text):
        raise C.Bad("替換稿和原文不等長（%d ≠ %d）：詞表有問題" % (len(tts), len(text)))
    hits = [(r["pos"], {"src": r["src"], "reading": r["reading"], "where": "%s 位置 %d" % (r["source"], r["pos"])})
            for r in plan if r["fix"] in ("phoneme", "both") and r["reading"] != "-"]
    return tts, hits


def write_plan(path, plan, info):
    head = ["# tts-polyphone %s media fix 修正計畫：%s" % (MEDIA_VERSION, info["stem"]),
            "# created_at: %s" % now(),
            "# lexicon_sha256: %s" % info["lexicon_sha256"],
            "# text_sha256: %s" % info["text_sha256"],
            "# status: %s；layers: %s" % (",".join(info["status"]), ",".join(info["layers"])),
            "# sources: %s" % "、".join("%s %d" % kv for kv in info["sources"].items())]
    for k in ("verify", "readings", "confirmed"):
        if info.get(k):
            head.append("# %s: %s（sha256 %s）" % (k, info[k]["path"], info[k]["sha256"][:16]))
    C.write(path, "\n".join(head) + "\n" + C.tsv_line(FIX_COLS) + "".join(C.tsv_line([r[k] for k in FIX_COLS]) for r in plan))


def read_plan(path):
    """→ (檔頭 {鍵: 值}, 列)；沒有檔 → (None, [])"""
    if not os.path.isfile(path):
        return None, []
    head = {}
    for ln in C.read(path).splitlines():
        m = re.match(r"#\s*(lexicon_sha256|text_sha256|created_at):\s*(\S+)", ln)
        if m:
            head[m.group(1)] = m.group(2)
    return head, C.tsv_rows(path)


def stale_note(path, plan, info):
    """上一份計畫的詞表雜湊和現在不同 → 提示（這一次已重算）"""
    head, old = read_plan(path)
    if not head:
        return None
    if head.get("lexicon_sha256") == info["lexicon_sha256"] and head.get("text_sha256") == info["text_sha256"]:
        return None
    k = lambda r: (str(r["pos"]), r["src"], r["dst"], r["reading"])
    o, n = {k(r) for r in old}, {k(r) for r in plan}
    what = "詞表" if head.get("lexicon_sha256") != info["lexicon_sha256"] else "原文稿"
    return "%s在上一次計畫（%s）之後改過（雜湊 %s → %s）：修正計畫已重算，新增 %d 處、拿掉 %d 處" % (
        what, head.get("created_at", "-"), (head.get("lexicon_sha256") or "-")[:12], info["lexicon_sha256"][:12], len(n - o), len(o - n))


def out_set(a, meta, d, suffixes):
    """輸出到 <媒體所在資料夾>/fixed/（或 --out）：只新增、不覆蓋——同名檔已存在就改用 <檔名>-2、-3…（整組一起換），--force 才覆蓋"""
    out = os.path.abspath(a.out) if a.out else os.path.join(os.path.dirname(meta["media"]["path"]), "fixed")
    stem, n = meta["stem"], 1
    while True:
        s2 = stem if n == 1 else "%s-%d" % (stem, n)
        paths = {k: os.path.join(out, s2 + k) for k in suffixes}
        if a.force or not any(os.path.exists(p) for p in paths.values()):
            break
        n += 1
    keep = {norm(meta["media"]["path"]), norm(meta["subs"]["path"]), norm(os.path.join(d, stem + ".txt"))}
    hit = [p for p in paths.values() if norm(p) in keep]
    if hit:
        raise C.Bad("輸出會蓋掉原檔 %s：--out 換一個資料夾" % hit[0])
    return out, s2, paths


class Stage:
    """輸出先寫到 <輸出資料夾>/.<檔名>.part/，全部成功才搬進輸出資料夾（中途失敗不留半套檔）"""

    def __init__(self, out, s2, paths):
        import shutil
        self.dir, self.final = os.path.join(out, ".%s.part" % s2), paths
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        self.tmp = {k: os.path.join(self.dir, os.path.basename(p)) for k, p in paths.items()}

    def commit(self):
        import shutil
        for k, p in self.tmp.items():
            if os.path.exists(p):
                os.replace(p, self.final[k])
        shutil.rmtree(self.dir, ignore_errors=True)

    def abort(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)


def ssml_fix(text, hits, groups, cues, voice, rate, breaks=()):
    """Azure SSML：每段前 <!-- cue 起-迄 -->、句子包 <s>、命中處 <phoneme alphabet="sapi">（用 skill 既有的 sapi_ph／跳脫）；
    breaks（1.2.5，C 字幕起點不動）＝實際送出時在這些字前面加的 <break>（同 az_seg_breaks 的條件）"""
    from xml.sax.saxutils import escape as xe
    parts = []
    for g in groups:
        a0, b0 = g[0]["char_from"], g[-1]["char_to"]
        cs = [c["cue"] for c in cues if c["char_from"] < b0 and c["char_to"] > a0]
        if cs:
            parts.append("<!-- cue %s -->" % (cs[0] if cs[0] == cs[-1] else "%s-%s" % (cs[0], cs[-1])))
        bk = set(p + a0 for p in az_seg_breaks(text, hits, {"sents": g, "a0": a0}, breaks)) if breaks else set()
        for s in g:
            s0, s1, at, body = s["char_from"], s["char_to"], s["char_from"], []

            def xb(x, y):
                for p in sorted(p for p in bk if x <= p < y):
                    body.append(xe(text[x:p])); body.append('<break time="%dms"/>' % AZ_CUE_BREAK_MS); x = p
                body.append(xe(text[x:y]))
            for i, r in hits:
                if s0 <= i < s1 and i >= at:
                    xb(at, i)
                    body.append('<phoneme alphabet="sapi" ph="%s">%s</phoneme>' % (C.sapi_ph(r["reading"], r["src"], r["where"]), xe(r["src"])))
                    at = i + len(r["src"])
            xb(at, max(at, s1))
            parts.append("<s>%s</s>" % "".join(body))
    body = "\n".join(parts)
    if rate and rate != "+0%":
        body = '<prosody rate="%s">\n%s\n</prosody>' % (xe(rate, {'"': "&quot;"}), body)
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW">'
            '<voice name="%s">\n%s\n</voice></speak>\n' % (xe(voice, {'"': "&quot;"}), body))


def mark_readings(text, hits, a0, b0):
    """Azure：條目文字裡命中處加〔注音〕（給人看的「送引擎的文字」）"""
    out, at = [], a0
    for i, r in hits:
        if a0 <= i < b0 and i >= at:
            out.append(text[at:i] + r["src"] + "〔%s〕" % r["reading"]); at = i + len(r["src"])
    out.append(text[at:max(at, b0)])
    return "".join(out)


def write_a(paths, engine, text, tts, ssml, hits, cues, sl, plan, info, plan_path, tts_file=None):
    """A 的輸出：修正稿（替換稿或 SSML）、條目對照、改過的句子、修正計畫；tts_file（1.2.7，C）＝實際送出的替換稿（句中條目界加了逗號）"""
    if engine == "edge-tts":
        C.write(paths[".tts.txt"], tts if tts_file is None else tts_file)
        send = lambda x, y: tts[x:y]
        changed = lambda x, y: tts[x:y] != text[x:y]
    else:
        C.write(paths[".ssml"], ssml)
        send = lambda x, y: mark_readings(text, hits, x, y)
        changed = lambda x, y: any(x <= i < y for i, _ in hits)
    tsv_write(paths[".fix-cues.tsv"], ["cue", "start", "end", "text", "send", "changed"],
              [[c["cue"], "%.3f" % c["start"], "%.3f" % c["end"], text[c["char_from"]:c["char_to"]], send(c["char_from"], c["char_to"]),
                "1" if changed(c["char_from"], c["char_to"]) else "0"] for c in cues])
    rows = []
    for s in sl:
        x, y = s["char_from"], s["char_to"]
        if changed(x, y):
            fx = ["%d:%s→%s%s" % (r["pos"], r["src"], r["dst"] if engine == "edge-tts" and r["dst"] != "-" else "〔%s〕" % r["reading"],
                                  "" if r["fix"] != "phoneme" or engine != "edge-tts" else "（只有注音：edge-tts 改不了）")
                  for r in plan if x <= r["pos"] < y]
            rows.append([s["sent"], x, y, s["cues"], "%.3f" % s["start"], "%.3f" % s["end"], text[x:y], send(x, y), "；".join(fx)])
    tsv_write(paths[".fix-sentences.tsv"], ["sent", "char_from", "char_to", "cues", "start", "end", "text", "send", "fixes"], rows)
    shutil_copy(plan_path, paths[".fix.tsv"])


def shutil_copy(src, dst):
    import shutil
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)


# ── C：時間排法（dry-run 預估與實際合成共用） ──

def plan_timing(segs, total, fps):
    """segs＝[{start, end, len}]（原片該段語音起訖、新旁白該段的語音長度＝原速）→ (整體比例, 套用的整體速度, 每段 dict, 延長總量)。
    1. 整體比例 R＝新總長÷原總長，在 0.92～1.08 倍內就整支 atempo 到 R（差不到 1% 不調）；
    2. 每段放在原片該段語音起點（前面延長過就跟著往後移）：比原段短 → 補靜音；長 → 借到下一段起點前的空檔（至少留 150 ms）；
       還不夠 → 這段再加速（總速度 ≤ 1.08）；
    3. 還放不下 → 段尾凍結最後一格延長畫面（影片時以影格為單位），後面的畫面與字幕整體往後移。"""
    lo = sum(s["end"] - s["start"] for s in segs)
    ln = sum(s["len"] for s in segs)
    R = ln / lo if lo > 0 else 1.0
    g = R if TEMPO_MIN <= R <= TEMPO_MAX and abs(R - 1) >= TEMPO_SKIP else 1.0
    out, shift = [], 0.0
    for k, s in enumerate(segs):
        nxt = segs[k + 1]["start"] if k + 1 < len(segs) else total
        avail = nxt - GAP_KEEP - s["start"]
        orig = s["end"] - s["start"]
        t, ext = g, 0.0
        if s["len"] / g <= orig + 1e-3:
            how = "原位"
        elif s["len"] / g <= avail:
            how = "借空檔"
        elif s["len"] / max(TEMPO_MAX, g) <= avail:
            t, how = s["len"] / avail, "單段加速"
        else:
            t = max(TEMPO_MAX, g)
            raw = s["len"] / t - avail
            ext = (math.ceil(raw * fps - 1e-6) / fps) if fps else math.ceil(raw * 1000 - 1e-6) / 1000.0
            how = "加速＋延長畫面" if fps else "加速＋延後"
        freeze = (math.floor(s["end"] * fps + 1e-6) / fps) if fps else s["end"]
        out.append({"tempo": t, "place": s["start"] + shift, "ext": ext, "how": how, "avail": avail, "orig": orig, "need": s["len"] / t,
                    "freeze": freeze, "shift": shift})
        shift += ext
    return R, g, out, shift


def warp_fn(anchors):
    """[(原時間, 新時間)] → 單調的分段線性對應（頭尾外插斜率 1）"""
    pts = []
    for o, n in sorted(anchors):
        if pts and o <= pts[-1][0] + 1e-6:
            continue
        if pts and n < pts[-1][1]:
            n = pts[-1][1]
        pts.append((o, n))

    def f(t):
        if not pts:
            return t
        if t <= pts[0][0]:
            return pts[0][1] + (t - pts[0][0])
        for (o0, n0), (o1, n1) in zip(pts, pts[1:]):
            if t <= o1:
                return n0 + (t - o0) * (n1 - n0) / (o1 - o0)
        return pts[-1][1] + (t - pts[-1][0])
    return f


def char_times(text, words):
    """字級時間戳（詞）→ 每個字的 (起, 迄)（詞內依字數平均分）；標點等沒有時間的字 → None"""
    t, cur = [None] * len(text), 0
    for st, du, w in words:
        i = text.find(w, cur)
        if i < 0:
            continue
        for k in range(len(w)):
            t[i + k] = (st + du * k / len(w), st + du * (k + 1) / len(w))
        cur = i + len(w)
    return t


def seg_groups(sl, text):
    groups, gap = chunk_groups(sl)
    segs = []
    for k, g in enumerate(groups, 1):
        segs.append({"seg": k, "sents": g, "a0": g[0]["char_from"], "b0": g[-1]["char_to"], "start": g[0]["start"], "end": g[-1]["end"]})
    return segs, gap


def cached_len(cache, voice, rate, text):
    """快取裡已有這段的合成 → 語音長度（字級時間戳的頭到尾，秒）；沒有 → None（dry-run 用，不解碼、不連網）"""
    js = os.path.join(cache, C.cache_key(voice, rate, text) + ".json")
    if not os.path.isfile(js):
        return None
    w = json.load(open(js, encoding="utf-8")).get("words") or []
    return (w[-1][0] + w[-1][1] - w[0][0]) if w else None


# ── C：字幕起點不動（cue 對齊，1.2.2 預設；--align segment 是 1.1.0～1.2.1 的段對齊）──
#    每條字幕的新語音從原片這條字幕的語音起點開始，字幕檔沿用原檔；影片一律不延長（-c:v copy）。
#    合成單位仍是段（快取鍵＝聲音＋語速＋送出的文字，照舊），合成後依字級時間戳把段音切成每條字幕一片。
ALIGN_MAX = 1.15        # 每條的後製變速 1/1.15～1.15 倍（使用者指定的範圍）
CUE_SNAP = 0.6          # 條目起點：字幕時間前後 ±0.6 秒內找靜音邊界（條目在句子中間切開時，靜音只有逗號那麼長）
SPC_RANGE = (0.12, 0.40)  # 1.2.8：判斷這一條自己的句內停頓用的每字秒數（匯入時的句子時間÷字數）限在這個範圍
CUE_TAIL = 4            # 1.2.8：前一條在條目界前 1～4 個字有句內標點（再前面的停頓離字幕起點超過 0.6 秒，本來就不找）
CUE_NEAR = 0.10         # 1.2.8：前一條在條目界前有句內標點（條目界本身沒有）時，只採用字幕起點前 0.10 秒以內或之後的靜音結束處
                        #        （逗號後面那幾個字是前一條的：自製素材逗號後 2～3 字只有 0.23～0.42 秒、每字 0.12～0.14 秒，比整句的平均每字秒數短很多，
                        #        用每字秒數估會估錯，所以用固定的寬限；字幕起點本身的偏差 ±0.08 秒以內都還採用）
END_KEEP = 0.02         # 最後一條到片尾前至少留 20 ms
RATE_LIMIT = 30         # 整支引擎語速 −30%～+30%
RATE_MAX_CHARS, RATE_WANT_CHARS = 200, 120   # 量測語速送出的字數上限與目標
RATE_GROUP = (25, 70)   # 量測樣本：同一段裡相連的幾句，合計 25～70 字（和段落合成的韻律接近）


def speak_n(s):
    return sum(1 for ch in s if C.HAN1.match(ch) or ch.isalnum())


def smooth_db(db):
    return [sum(db[max(0, k - 2):k + 3]) / len(db[max(0, k - 2):k + 3]) for k in range(len(db))]


def test_old(what):
    """只給測試：重現舊版的開關。TTS_POLYPHONE_TEST_OLD_CUT=1（1.2.3 的切法）、TTS_POLYPHONE_TEST_126_CUT=1（1.2.6 的切法）也重現 1.2.7 以前的其他行為
    （條目起點、不插入沒有漢字的條目）；TTS_POLYPHONE_TEST_127_SNAP=1 只重現 1.2.7 的條目起點、TTS_POLYPHONE_TEST_127_NONHAN=1 只不插入沒有漢字的條目"""
    e = os.environ.get
    return e("TTS_POLYPHONE_TEST_" + what) == "1" or e("TTS_POLYPHONE_TEST_OLD_CUT") == "1" or e("TTS_POLYPHONE_TEST_126_CUT") == "1"


def cue_inner(text, cues, i, k0):
    """1.2.8：第 i 條（第一個要唸的字在 k0）起點附近的句內停頓 → (m, n)：
    m＝前一條在條目界前 m 個字有標點（前一條結尾的句內停頓；標點就在條目界上＝None），n＝這一條開頭 n 個字後有標點（這一條自己的句內停頓）"""
    m = n = None
    if i > 0:
        s0 = text[cues[i - 1]["char_from"]:k0]
        q = max((j for j, ch in enumerate(s0) if ch in AZ_BREAKS), default=None)
        if q is not None:
            m = speak_n(s0[q + 1:]) or None
    s1 = text[k0:cues[i]["char_to"]]
    q = next((j for j, ch in enumerate(s1) if ch in AZ_BREAKS), None)
    if q is not None:
        n = speak_n(s1[:q]) or None
    return m, n


def cue_spc(text, sl, k0):
    """1.2.8：k0 所在那一句在原片的每字秒數（匯入時的句子時間÷字數；SPC_RANGE 內，找不到句子 → 0.25）"""
    s = next((r for r in sl if r["char_from"] <= k0 < r["char_to"]), None)
    n_ = speak_n(text[s["char_from"]:s["char_to"]]) if s else 0
    if not n_ or float(s["end"]) <= float(s["start"]):
        return 0.25
    return min(SPC_RANGE[1], max(SPC_RANGE[0], (float(s["end"]) - float(s["start"])) / n_))


def cue_times(d, stem, meta, text, cues, sl):
    """每條字幕在原片的語音起點與終點 → [{cue, start, end, quality}]（條目順序）。
    起點：條目第一個字剛好是一句的開頭、而且匯入時那句靜音校正過 → 那句的起點；否則在字幕起點 ±0.6 秒內找靜音結束處
    （較長的靜音優先一點，同 import）；找不到 → 字幕起點（quality＝subtitle）。終點：到下一條起點前、最後一個高於靜音門檻的 10 ms 框。
    1.2.8：句內停頓不採用——前一條在條目界前 m 個字有標點（或這一條開頭 n 個字後有標點）時，那個停頓結束的時間約在字幕起點前 m 個字
    （後 n 個字＋停頓長）；一個靜音結束處離那裡比離字幕起點近，就是句內停頓（後面的語音屬於前一條，或是這一條自己的第 n＋1 個字），不採用
    （1.2.2～1.2.7 會採用：條目在句中切開、前一條結尾附近有逗號時，下一條的起點被提早到逗號後面，前一條的可用時間變短）。
    只用標準函式庫（dry-run 也用）；結果存在 <匯入目錄>/<檔名>.cue-times.json（匯入時間與條目相同才沿用）"""
    cp = os.path.join(d, stem + ".cue-times.json")
    key = {"v": 2, "imported_at": meta.get("imported_at"), "cues": sha256(os.path.join(d, stem + ".cues.tsv"))}
    xs = [c for c in cues if c.get("nonhan")]
    if xs:      # 1.2.8：C 插入了有配音的非漢字條目（條目表不變，插入的條目另外算進鍵）
        key["nonhan"] = hashlib.sha256(json.dumps([[c["cue"], c["start"], c["char_from"], c["char_to"]] for c in xs]).encode("utf-8")).hexdigest()
    old_snap = test_old("127_SNAP")    # 只給測試：重現 1.2.7 的起點（句內停頓照樣採用；重現 1.2.6／1.2.3 切法的開關也一樣）
    if old_snap:
        key["test_127_snap"] = True
    if os.path.isfile(cp):
        try:
            j = json.load(open(cp, encoding="utf-8"))
            if j.get("key") == key:
                return j["cues"]
        except (OSError, ValueError):
            pass
    db = frame_db(os.path.join(d, stem + ".audio.wav"))
    sil, thr, _, _ = silences(db)
    sm = smooth_db(db)
    total = min(meta["media"]["duration"], len(db) * HOP / SR)
    starts = [(e, e - s) for s, e in sil]
    if not sil or sil[0][0] > 0.0:
        starts.append((0.0, 1.0))
    sent_at = {r.get("_cf0", r["char_from"]): r for r in sl}     # 1.2.8：句子前面插了非漢字條目 → 用那句原本第一個字的位置
    out, prev = [], -1.0
    for ci, c in enumerate(cues):
        k0 = next((p for p in range(c["char_from"], c["char_to"]) if speak_n(text[p])), c["char_from"])
        s = next((sent_at[p] for p in range(c["char_from"], k0 + 1) if p in sent_at), None)
        if s is not None and s["time_quality"] == "snapped" and s["start"] > prev + 0.1:
            t, q = s["start"], "snapped"
        else:
            best = None
            m_, n_ = (None, None) if old_snap else cue_inner(text, cues, ci, k0)
            spc = cue_spc(text, sl, k0) if n_ else None
            for b, dur in starts:
                if abs(b - c["start"]) > CUE_SNAP or b <= prev + 0.1 or b >= max(c["end"], c["start"] + 0.2):
                    continue
                d0 = abs(b - c["start"])
                if m_ and m_ <= CUE_TAIL and b < c["start"] - CUE_NEAR:     # 前一條結尾的句內停頓：後面那幾個字是前一條的
                    continue
                if n_ and abs(b - (c["start"] + n_ * spc + min(dur, 1.0))) < d0:     # 這一條自己的句內停頓
                    continue
                sc = abs(b - c["start"]) - 0.5 * min(dur, 1.0)
                if best is None or sc < best[0]:
                    best = (sc, b)
            t, q = (best[1], "snapped") if best else (max(c["start"], prev + 0.1), "subtitle")
        out.append({"cue": str(c["cue"]), "start": round(t, 3), "quality": q})
        prev = t
    for k, o in enumerate(out):
        nxt = out[k + 1]["start"] if k + 1 < len(out) else total
        a_, b_ = int(o["start"] * SR / HOP), min(len(sm), int(nxt * SR / HOP))
        last = next((j for j in range(b_ - 1, a_ - 1, -1) if sm[j] >= thr), None)
        o["end"] = round(min(nxt, (last + 1) * HOP / SR), 3) if last is not None else round(min(nxt, o["start"] + 0.1), 3)
    try:
        jwrite(cp, {"key": key, "cues": out})
    except OSError:
        pass
    return out


def cue_slots(text, cues, ctimes, segs, total):
    """段 × 字幕條目 → 每片 {cue, seg, a, b, start（原片語音起點）, end, orig, avail, quality, first, text}：一條字幕一片；
    一條字幕跨兩段（中間有長停頓）時在段界再切，後一片的起點用那一段第一句在原片的起點"""
    ct = {o["cue"]: o for o in ctimes}
    slots = []
    for k, s in enumerate(segs):
        for c in cues:
            a, b = max(c["char_from"], s["a0"]), min(c["char_to"], s["b0"])
            if b <= a or not speak_n(text[a:b]):
                continue
            first = not speak_n(text[c["char_from"]:a])
            o = ct[str(c["cue"])]
            st, q = (o["start"], o["quality"]) if first else (s["sents"][0]["start"], s["sents"][0]["time_quality"])
            slots.append({"cue": str(c["cue"]), "seg": k, "a": a, "b": b, "start": st, "quality": q, "first": first,
                          "text": text[a:b], "cue_end": o["end"], "seg_end": s["end"], "nonhan": bool(c.get("nonhan"))})
    slots.sort(key=lambda x: x["a"])
    for i in range(1, len(slots)):
        if slots[i]["start"] < slots[i - 1]["start"] + 0.1:
            slots[i]["start"], slots[i]["quality"] = round(slots[i - 1]["start"] + 0.1, 3), "adjusted"
    for i, x in enumerate(slots):
        nx = slots[i + 1] if i + 1 < len(slots) else None
        end = x["seg_end"] if nx is not None and nx["cue"] == x["cue"] else x["cue_end"]
        lim = nx["start"] if nx is not None else total
        x["end"] = round(max(x["start"] + 0.05, min(end, lim)), 3)
        x["orig"] = x["end"] - x["start"]
        x["avail"] = (nx["start"] - GAP_KEEP if nx is not None else total - END_KEEP) - x["start"]
    return slots


# ── 1.2.8：沒有漢字的條目（C 字幕起點不動）──
#    匯入時不收沒有漢字的行（原文稿、條目表、讀音偵測都不變）；C 換掉整條音軌時，原片在這種條目（OK、2026…）有人聲的話那段會沒有聲音。
#    C 的時候重讀原字幕：可以唸（有拉丁字母或數字）、不是音效標籤／網址／路徑、原片那段確實有人聲的 → 插回它所在的句子（送出的文字以字幕原文為準），
#    合成、切片、放置、預覽都照一般條目（起點不動、變速、NO-FIT、併片退路、尾字檢查）；沒有讀音檢查（讀音偵測只管漢字）。
NONHAN_VOICED = 0.15    # 原片在條目時間內高於「語音位準−NONHAN_DB」的 10 ms 框合計 ≥ 0.15 秒＝有人聲（自製素材實測：有人說的 8 條 0.43～1.03 秒、
                        #   沒人說的 0 秒；相鄰條目的語音拖進字幕時間 0.22 秒的那條，拖進來的部分不算 → 0 秒）
NONHAN_DB = 30.0
NONHAN_EDGE = 0.10      # 條目時間頭尾各 0.10 秒不算（相鄰條目的語音拖進來）
ALNUM = re.compile(r"[0-9A-Za-z]")
NONHAN_TAG = re.compile(r"^[\[［(（【〔<＜《「『{＊*#].*[\]］)）】〕>＞》」』}＊*#]$")
NONHAN_URL = re.compile(r"(https?://|ftp://|www\.|[A-Za-z0-9-]+\.(com|net|org|edu|gov|io|tw|jp|cn|hk|dev|ai|app|me|info|biz)\b|"
                        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.|[A-Za-z]:[\\/]|\\\\|(^|\s)~?/[A-Za-z0-9_.-]+/|[A-Za-z0-9_.-]+\\[A-Za-z0-9_.-]+|"
                        r"\.(txt|md|py|js|json|csv|exe|zip|pdf|docx?|xlsx?|pptx?|png|jpe?g|mp4|mp3|wav)\b)", re.I)


def nonhan_why(text):
    """沒有漢字的條目文字 → 不配音的原因（None＝可以唸）"""
    import unicodedata
    t = unicodedata.normalize("NFKC", text).strip()
    if any(ch in t for ch in "♪♫♬♩"):
        return "歌詞或音樂（♪）"
    if NONHAN_TAG.match(t):
        return "音效標籤或註記（整條在括號裡）"
    if not ALNUM.search(t):
        return "只有符號或標點" if not any(ch.isalpha() for ch in t) else "不是拉丁字母或數字（zh-TW 聲音唸不了）"
    if NONHAN_URL.search(t):
        return "網址、檔案路徑或電子郵件（不適合唸）"
    return None


def nonhan_voice(db, thr, speech, t0, t1, prev_end=None, next_start=None):
    """原片在 t0～t1（條目時間，頭尾各去掉 NONHAN_EDGE）裡高於 max(靜音門檻, 語音位準−NONHAN_DB) 的秒數、最大能量（相對語音位準 dB）、
    拖進來的秒數。開頭那段聲音在前一條字幕結束前就開始了（結尾那段在後一條字幕開始後才結束）→ 是相鄰條目的語音拖進這條的字幕時間，不算"""
    a_, b_ = int((t0 + NONHAN_EDGE) * SR / HOP), int((t1 - NONHAN_EDGE) * SR / HOP)
    if b_ - a_ < 3:     # 條目太短：整條時間都算
        a_, b_ = int(t0 * SR / HOP), int(t1 * SR / HOP)
    a_, b_ = max(0, a_), max(0, min(len(db), b_))
    if b_ <= a_:
        return 0.0, None, 0.0
    g = max(thr, speech - NONHAN_DB)
    on = [db[k] >= g for k in range(a_, b_)]
    drop = 0
    if on[0] and prev_end is not None:
        k = a_
        while k > 0 and db[k - 1] >= g:
            k -= 1
        if k * HOP / SR < prev_end - 0.05:
            j = 0
            while j < len(on) and on[j]:
                on[j] = False; j += 1; drop += 1
    if on and on[-1] and next_start is not None:
        k = b_
        while k < len(db) and db[k] >= g:
            k += 1
        if k * HOP / SR > next_start + 0.05:
            j = len(on) - 1
            while j >= 0 and on[j]:
                on[j] = False; j -= 1; drop += 1
    return sum(on) * HOP / SR, round(max(db[a_:b_]) - speech, 1), drop * HOP / SR


class NonHan:
    """C 插入非漢字條目後的稿件（text、cues、sl、plan 都是插入後的字位置）與對照：xs(p)＝原文稿第 p 字（字的開頭）在插入後的位置、
    xe(p)＝原文稿位置 p 當作範圍結尾時的位置（插在 p 的條目不算進前面）"""

    def __init__(self):
        self.dub, self.skip, self.note = [], [], None
        self.text = self.cues = self.sl = self.plan = None
        self.XS = self.XE = None

    def xs(self, p):
        return self.XS[p]

    def xe(self, p):
        return self.XE[p]

    def public(self):
        return {"dubbed": [{k: x[k] for k in ("cue", "start", "end", "text", "voiced", "peak_db")} for x in self.dub],
                "skipped": [{k: x.get(k) for k in ("cue", "start", "end", "text", "why", "voiced", "peak_db")} for x in self.skip],
                "note": self.note}


def nonhan_text(lst, why=False):
    return "、".join("條目 %s「%s」（%s%s）" % (x["cue"], x["text"][:20], clock(x["start"]), "：" + x["why"] if why else "") for x in lst)


def nonhan_md(xm):
    """報告與預覽的〈沒有漢字的條目〉段落（沒有這種條目 → []）"""
    if xm is None or not (xm.dub or xm.skip or xm.note):
        return []
    md = ["", "### 沒有漢字的條目（1.2.8）", ""]
    if xm.note:
        md += ["- ⚠️ %s" % xm.note]
    md += ["匯入時不收沒有漢字的行（原文稿、讀音偵測不變）。C 換掉整條音軌時，原片那段有人聲、可以唸（有英文字母或數字）的條目照字幕原文送出、"
           "插回它所在的句子一起合成，排法同一般條目；沒有讀音檢查（讀音偵測只管漢字），數字、縮寫照引擎預設的唸法（要改唸法：改稿或在詞表加替換）。", ""]
    if xm.dub:
        md += ["| 條目 | 原片 | 文字 | 原片人聲（秒） | 詞表 |", "|---|---|---|---|---|"]
        md += ["| %s | %s | %s | %.2f | %s |" % (x["cue"], clock(x["start"]), x["text"][:30].replace("|", "｜"), x["voiced"], "、".join(x.get("lex") or []) or "-")
               for x in xm.dub]
        md.append("")
    if xm.skip:
        md += ["沒有配音（%d 條；新影片在那段時間沒有聲音）：" % len(xm.skip), ""]
        md += ["- 條目 %s（原片 %s）「%s」：%s" % (x["cue"], clock(x["start"]), x["text"][:30], x["why"]) for x in xm.skip] + [""]
    return md


def nonhan_extend(a, d, meta, text, cues, sl, plan):
    """1.2.8（C 字幕起點不動）：重讀原字幕，找出沒有漢字的條目 → NonHan（dub＝要配音的、skip＝不配音的與原因；有要配音的才建插入後的稿件）"""
    xm = NonHan()
    sp = meta["subs"]["path"]
    if not os.path.isfile(sp) or sha256(sp) != meta["subs"]["sha256"]:
        xm.note = "字幕檔不見了或改過了，沒有檢查沒有漢字的條目（重跑 media import）"
        return xm
    doc = C.sub_load(sp, meta["subs"]["encoding"])
    styles = set(meta["subs"].get("styles") or [])
    seen_h, seen_x, nh, cand = set(), set(), 0, []
    for c in doc.cues:      # 同 select_cues 的順序與篩選：含漢字的條目依序對到條目表，沒有漢字的記下前面有幾條含漢字的
        if styles and doc.fmt in ("ass", "ssa") and c.style not in styles:
            continue
        lines = [ln for ln in c.lines if ln.strip()]
        han = [ln for ln in lines if C.HAN1.search(ln)]
        if han:
            t = C.join_lines(han)
            k = (round(c.start, 2), None if c.end is None else round(c.end, 2), t)
            if t and k not in seen_h:
                seen_h.add(k)
                if nh >= len(cues) or str(cues[nh]["cue"]) != str(c.no):
                    xm.note = "字幕檔的條目和匯入時對不上，沒有檢查沒有漢字的條目（重跑 media import）"
                    return xm
                nh += 1
            continue
        t = C.join_lines(lines)
        k = (round(c.start, 2), None if c.end is None else round(c.end, 2), t)
        if not t or k in seen_x:
            continue
        seen_x.add(k)
        end = c.end if c.end is not None else min(meta["media"]["duration"], c.start + 2.0)
        cand.append({"cue": str(c.no), "start": round(c.start, 3), "end": round(end, 3), "text": t, "ref": c.ref, "after": nh})
    if not cand:
        return xm
    db = None
    for x in cand:
        w = nonhan_why(x["text"])
        if w is None:
            if db is None:
                raw = frame_db(os.path.join(d, meta["stem"] + ".audio.wav"))
                _, thr, _, speech = silences(raw)
                db = smooth_db(raw)
            pv = cues[x["after"] - 1]["end"] if x["after"] > 0 else None
            nv = cues[x["after"]]["start"] if x["after"] < len(cues) else None
            x["voiced"], x["peak_db"], bleed = nonhan_voice(db, thr, speech, x["start"], x["end"], pv, nv)
            if x["voiced"] < NONHAN_VOICED:
                w = "原片那段沒有人聲（高於語音位準 −%d dB 的聲音 %.2f 秒%s）" % (
                    NONHAN_DB, x["voiced"], "；另有 %.2f 秒是相鄰條目的語音拖進這條的字幕時間，不算" % bleed if bleed else "")
        if w is None and x["after"] > 0 and x["after"] < len(cues):
            q = cues[x["after"] - 1]["char_to"]
            if any(r["pos"] < q < r["pos"] + r["len"] for r in plan):
                w = "夾在修正計畫的多字詞中間（條目 %s 和 %s 之間），沒有插入" % (cues[x["after"] - 1]["cue"], cues[x["after"]]["cue"])
        if w:
            x["why"] = w
            xm.skip.append(x)
        else:
            xm.dub.append(x)
    if xm.dub:
        nonhan_build(a, xm, text, cues, sl, plan)
    return xm


def nonhan_build(a, xm, text, cues, sl, plan):
    """插入要配音的條目：插在前一條含漢字的條目結尾（前後都是英數字時補一個空白，同 build_text）→ xm.text／cues／sl／plan 與 XS／XE"""
    at = {}
    for x in xm.dub:
        at.setdefault(cues[x["after"] - 1]["char_to"] if x["after"] > 0 else 0, []).append(x)
    out, XS, XE, sh, blocks = [], [0] * (len(text) + 1), [0] * (len(text) + 1), 0, []
    for p in range(len(text) + 1):
        XE[p] = p + sh
        if p in at:
            s0 = p + sh
            ins, L = "", text[p - 1] if p > 0 else ""
            for x in at[p]:
                if L and ALNUM.match(L) and ALNUM.match(x["text"][0]):
                    ins += " "
                x["char_from"] = s0 + len(ins)
                ins += x["text"]
                x["char_to"] = s0 + len(ins)
                L = x["text"][-1]
            if p < len(text) and ALNUM.match(L) and ALNUM.match(text[p]):
                ins += " "
            out.append(ins); sh += len(ins)
            blocks.append((p, s0, s0 + len(ins), at[p]))
        XS[p] = p + sh
        if p < len(text):
            out.append(text[p])
    xm.text, xm.XS, xm.XE = "".join(out), XS, XE
    # 條目表：原條目照順序、插入的條目放在它前面那條之後
    cs = []
    for k, c in enumerate(cues):
        if k == 0:
            cs += [dict(x, nonhan=True) for x in xm.dub if x["after"] == 0]
        cs.append(dict(c, char_from=XS[c["char_from"]], char_to=XE[c["char_to"]]))
        cs += [dict(x, nonhan=True) for x in xm.dub if x["after"] == k + 1]
    xm.cues = [dict(c, end_estimated=c.get("end_estimated", "0"), format_ref=c.get("format_ref", c.get("ref", "-"))) if c.get("nonhan") else c for c in cs]
    # 句子：原句照搬（位置換成插入後的）；插在句子中間的自然在那句裡面；插在兩句之間的 → 併進時間比較近的那一句（不另成一句、句號不變）
    rows = [dict(r, char_from=XS[r["char_from"]], char_to=XE[r["char_to"]]) for r in sl]
    for p, s0, s1, xs_ in blocks:
        if any(r["char_from"] < s0 and r["char_to"] >= s1 for r in rows):
            r = next(r for r in rows if r["char_from"] < s0 and r["char_to"] >= s1)
        else:
            prv = max((r for r in rows if r["char_to"] <= s0), key=lambda r: r["char_to"], default=None)
            nxt = min((r for r in rows if r["char_from"] >= s1), key=lambda r: r["char_from"], default=None)
            gp = xs_[0]["start"] - prv["end"] if prv else None
            gn = nxt["start"] - xs_[-1]["end"] if nxt else None
            if nxt is not None and (prv is None or gn <= gp):
                r = nxt
                r.setdefault("_cf0", r["char_from"])
                r["char_from"] = s0
            else:
                r = prv
                r["char_to"] = s1
        cl = [c for c in r["cues"].split(",") if c]
        for x in xs_:
            if x["cue"] not in cl:
                cl.append(x["cue"])
        r["cues"] = ",".join(sorted(cl, key=lambda c: next((k for k, y in enumerate(xm.cues) if str(y["cue"]) == c), 0)))
        r["text"] = xm.text[r["char_from"]:r["char_to"]]
    xm.sl = rows
    # 修正計畫：原位置換成插入後的；插入的條目另外照詞表（同 build_plan 的比對：替換字、讀音）
    pl = [dict(r, pos=XS[r["pos"]]) for r in plan]
    want = {s.strip() for s in a.status.split(",") if s.strip()}
    use = [r for r in C.lexicon_rows(a) if r["status"] in want]
    sents = C.sentences(xm.text)
    for x in xm.dub:
        t, span = x["text"], {}
        for i, r in C.substitute(use, t)[1]:
            y = fix_row(xm.text, sents, x["char_from"] + i, r["src"], r["reading"], r["dst"], "substitute", "lexicon:" + r["layer"], r["where"] + "（非漢字條目 %s）" % x["cue"])
            pl.append(y)
            for k in range(i, i + len(r["src"])):
                span[k] = y
        for i, r in C.match([r for r in use if r["reading"]], t):
            y = span.get(i)
            if y and y["pos"] == x["char_from"] + i and y["src"] == r["src"]:
                y["fix"] = "both"
                continue
            if any(k in span for k in range(i, i + len(r["src"]))):
                continue
            pl.append(fix_row(xm.text, sents, x["char_from"] + i, r["src"], r["reading"], "", "phoneme", "lexicon:" + r["layer"], r["where"] + "（非漢字條目 %s）" % x["cue"]))
        x["lex"] = [y["src"] + "→" + (y["dst"] if y["dst"] not in ("", "-") else "〔%s〕" % y["reading"]) for y in pl if x["char_from"] <= y["pos"] < x["char_to"]]
    pl.sort(key=lambda r: (r["pos"], r["fix"] == "phoneme"))
    xm.plan = pl


def cue_timing(slots, lens):
    """每片的後製變速：目標是新語音長度接近原片這條的語音長度，範圍 1/1.15～1.15；超過可用時間才再往 1.15 加速；
    加速到 1.15 仍放不下 → fit False（over＝要多幾秒）。lens＝每片的新語音長度（引擎語速套上後、變速前）"""
    out = []
    for x, L in zip(slots, lens):
        t = L / x["orig"] if x["orig"] > 0.05 else 1.0
        t = min(ALIGN_MAX, max(1 / ALIGN_MAX, t))
        if abs(t - 1) < TEMPO_SKIP:
            t = 1.0
        how = "原速" if t == 1.0 else ("加快" if t > 1 else "放慢")
        fit, over = True, 0.0
        if L / t > x["avail"] + 1e-3:
            t2 = L / max(x["avail"], 1e-3)
            if t2 > ALIGN_MAX + 1e-6:
                t, how, fit, over = ALIGN_MAX, "放不下", False, L / ALIGN_MAX - x["avail"]
            else:   # 1.2.4：標籤照實際的變速寫（目標是放慢、但放慢到原長會超過可用時間 → 少放慢一點，仍是放慢）
                t, how = t2, ("加快" if t2 > 1 else "放慢" if t2 < 1 else "原速") + "（放進可用時間）"
        out.append({"tempo": t, "how": how, "fit": fit, "over": over, "need": L / t, "place": x["start"], "ext": 0.0,
                    "avail": x["avail"], "orig": x["orig"]})
    return out


def piece_slots(slots, groups):
    """每一片的時間（執行與預覽共用，1.2.5 抽出）：groups＝每片的條目（slots 的序）；併成一片的條目＝第一條的起點到最後一條的終點，
    可用時間到最後一條的可用時間為止（下一片起點前 150 ms）；cue＝「39+40」"""
    out = []
    for g in groups:
        f_, l_ = slots[g[0]], slots[g[-1]]
        out.append(dict(f_, cue="+".join(slots[i]["cue"] for i in g), text="".join(slots[i]["text"] for i in g),
                        end=l_["end"], orig=l_["end"] - f_["start"], avail=l_["start"] + l_["avail"] - f_["start"], members=list(g)))
    return out


FB_JOIN = 0.04          # 1.2.5 併片退路：片和片之間只留 40 ms（拿掉原本的停頓與 SSML 的 break，像連著唸）
FB_DEV_MAX = 0.30       # 1.2.5 併片退路：第二條以後新語音的起點和原片起點最多差 0.30 秒（超過就不併、照 NO-FIT；理由見 existing-media.md〈時間排法〉）


def slot_sent(slots, segs, i, last=False):
    """slots[i] 第一個（last：最後一個）字所在的句子（段內的序）"""
    x = slots[i]
    p = x["b"] - 1 if last else x["a"]
    return next((n for n, s in enumerate(segs[x["seg"]]["sents"]) if s["char_from"] <= p < s["char_to"]), None)


def fallback_merge(slots, segs, groups, plen, ofs):
    """1.2.5 併片退路（執行與預覽共用）：一片在自己的可用時間裡放不下（cue_timing 的 fit False）→ 依序和同一段、同一句的下一片併起來，
    直到併成的片放得下、而且第二條以後每一條新語音的起點和原片起點差都 ≤ FB_DEV_MAX；找不到就不併（照 NO-FIT）。放得下的片不動。
    plen(g)＝這幾條（slots 的序）合成一片時的新語音長度（變速前）；ofs(g, i)＝第 i 條第一個字在這片新語音裡的時間（變速前，相對片的語音起點）。
    → (新的 groups, {片的第一條: [(條目序, 起點差秒)…]}, {放不下的片的第一條: 最小的超過上限的起點差（併片放得下、但偏差太大而沒併）})"""
    out, fb, rej, k = [], {}, {}, 0
    while k < len(groups):
        g = groups[k]
        if cue_timing(piece_slots(slots, [g]), [plen(g)])[0]["fit"]:
            out.append(g); k += 1
            continue
        hit, m = None, list(g)
        for j in range(k + 1, len(groups)):
            nx = groups[j]
            if slots[nx[0]]["seg"] != slots[g[0]]["seg"] or slot_sent(slots, segs, nx[0]) != slot_sent(slots, segs, m[-1], last=True):
                break
            m = m + list(nx)
            gx = piece_slots(slots, [m])[0]
            t = cue_timing([gx], [plen(m)])[0]
            if not t["fit"]:
                continue
            devs = [(i, round(gx["start"] + ofs(m, i) / t["tempo"] - slots[i]["start"], 3)) for i in m[1:]]
            if all(abs(dv) <= FB_DEV_MAX for _, dv in devs):
                hit = (j, m, devs)
                break
            w = max(devs, key=lambda x: abs(x[1]))
            if g[0] not in rej or abs(w[1]) < abs(rej[g[0]][1]):
                rej[g[0]] = w
        if hit:
            out.append(hit[1]); fb[hit[1][0]] = hit[2]; k = hit[0] + 1
        else:
            out.append(g); k += 1
    return out, fb, rej


def fallback_text(slots, fb):
    """INFO／預覽用：條目 5+6（原片 0:10.91；條目 6 起點差 +0.12 秒）"""
    return "；".join("條目 %s（原片 %s；%s）" % ("+".join([slots[g0]["cue"]] + [slots[i]["cue"] for i, _ in dv]), clock(slots[g0]["start"]),
                                          "、".join("條目 %s 起點差 %+.2f 秒" % (slots[i]["cue"], d_) for i, d_ in dv)) for g0, dv in fb.items())


def nofit_list(slots, tm):
    return [dict({"cue": x["cue"], "text": x["text"].strip()[:20], "over": round(t["over"], 2), "avail": round(x["avail"], 2), "need": round(t["need"], 2)},
                 **({"fallback_rejected": {"cue": x["fb_rej"][0], "dev": x["fb_rej"][1], "max": FB_DEV_MAX}} if x.get("fb_rej") else {}))
            for x, t in zip(slots, tm) if not t["fit"]]


def nofit_text(nf):
    return "；".join("條目 %s「%s」要多 %.2f 秒%s" % (n["cue"], n["text"], n["over"], "（和下一條併成一片放得下，但條目 %s 的起點會差 %+.2f 秒，超過 %.2f 秒，不用退路）" % (
        n["fallback_rejected"]["cue"], n["fallback_rejected"]["dev"], FB_DEV_MAX) if n.get("fallback_rejected") else "") for n in nf)


def seg_char_times(seg_text, words):
    return char_times(seg_text, words)


def piece_span(rel, a, b):
    """段內第 a～b 字（不含 b）的字級時間 → (第一個字起, 最後一個字迄)；沒有時間 → (None, None)"""
    ts = [rel[p] for p in range(a, b) if 0 <= p < len(rel) and rel[p]]
    return (ts[0][0], ts[-1][1]) if ts else (None, None)


CUT_AFTER = 0.07        # 1.2.4：新聲音連著唸時，切點只找在前一片最後一個字的字級迄點 0.07 秒之後（實測真正的字界在迄點後 0.07～0.16 秒；
                        #        1.2.3 從迄點前 0.05 秒開始找能量最低的框，常落在那個字自己的聲母上，把整個字或它的韻母切到下一片）
CUT_SPAN = 0.10         # 能量谷找到後一片第一個字的字級起點後 0.10 秒為止（自製素材 74 個邊界調出來的：再寬會切進下一個字）
CUT_PAUSE = 5           # 停頓＝至少 5 框（50 ms）低於最大值−35 dB（1.2.3 沒有下限，字裡的塞音閉塞也會被當成停頓）
TEMPO_PAD = 0.1         # 每片變速前尾端先補 100 ms 靜音（實測 ffmpeg atempo 放慢時輸出少 4～18 ms、最後有聲框提早最多 24 ms，吃掉尾巴的弱音）
TAIL_DB = 25.0          # 尾字檢查：高於段音最大值−25 dB 的框算「有聲」
TAIL_LOST = 3           # 尾字檢查：切點到前一片最後一個字的字級迄點＋0.07 秒之間，有聲的框 ≥ 3（30 ms）→ 疑似截到最後一個字
TAIL_SHORT = 0.03       # 尾字檢查：變速後片尾最後一個有聲框比預期早超過 30 ms → 疑似截掉尾巴
VALLEY_DIP = 8.0        # 1.2.7：能量谷要比左右 0.15 秒內的聲音低 ≥ 8 dB、而且不在搜尋窗的邊上，才算可靠的字界（真 edge-tts 22 個連唸的界：
                        #        谷 ≥ 8 dB 的 9 個都切準（≤ 30 ms）；< 8 dB 的 12 個能量平平的，截到前一字 40～50 ms 的 3 個都在裡面）
TAIL_VOICED = 20        # 1.2.7 尾字檢查：切點前 30 ms 內高於段音最大值−25 dB 的框 ≥ 20 ms＝切的時候聲音還在響
TAIL_GAP = 0.10         # 1.2.7 尾字檢查：聲音還在響就切掉、而且輸出裡這一片後面接著 ≥ 0.10 秒的空白 → 聽起來最後一個字被截掉（cut）
EDGE_COMMA_GAP = 0.20   # 1.2.7（edge-tts）：同一句、兩條之間沒有標點，但原片在那裡停了 ≥ 0.20 秒 → 送出的文字在那個條目界加「，」，
                        #        新聲音在那裡停一下才切得開（1.2.6 只能切在連唸的能量谷，前一條結尾的字被縮短、在有聲處切斷；字幕檔不變）


def seg_db(y, sr):
    import numpy as np
    hop = max(1, sr // 100)
    n = len(y) // hop
    if n < 1:
        return np.zeros(0)
    fr = y[:n * hop].reshape(n, hop)
    return 10 * np.log10((fr * fr).mean(axis=1) + 1e-12)


def cut_kind(e1, s2, est):
    """1.2.5：一個條目界切不切（只看字級時間；預覽和執行共用）→ None＝切；字串＝不切、和下一片併成一片的原因"""
    if e1 is None or s2 is None:
        return "沒有字級時間"
    if est and s2 - e1 < EST_CUT_GAP:
        return "連著唸、字級時間是估計的（字界沒有對到停頓，找不到可靠的切點）"
    return None


def est_suspect_nocut(slots, ks, rel, a0):
    """1.2.7（Azure，執行與預覽共用）：字界估計可疑的條目 → {邊界序（ks 的第 j 與 j+1 條之間）: 原因}。
    一條估計的長度（第一個字起～最後一個字迄）< 字數×整段平均每字秒數×EST_SUS[0]，或 > ×EST_SUS[1]＋EST_SUS[2] 秒 → 這條的字界至少有一邊偏了：
    和前後條併成一片，併到整片的長度合理為止（最多整段一片）；併成的片放的時候對齊第一條的原片起點，實際長度用切出來的段音量（不是估計值）"""
    sp = [piece_span(rel, slots[i]["a"] - a0, slots[i]["b"] - a0) for i in ks]
    nn = [speak_n(slots[i]["text"]) for i in ks]
    ok = [k for k, (t0, t1) in enumerate(sp) if t0 is not None and nn[k]]
    if len(ok) < 2:
        return {}
    avg = (sp[ok[-1]][1] - sp[ok[0]][0]) / max(1, sum(nn[k] for k in ok))

    def bad(lo, hi):
        t0 = next((sp[k][0] for k in range(lo, hi + 1) if sp[k][0] is not None), None)
        t1 = next((sp[k][1] for k in range(hi, lo - 1, -1) if sp[k][1] is not None), None)
        n_ = sum(nn[lo:hi + 1])
        if t0 is None or not n_:
            return None
        L = t1 - t0
        return L if (L < EST_SUS[0] * n_ * avg or L > EST_SUS[1] * n_ * avg + EST_SUS[2]) else None
    out = {}
    for k in ok:
        L = bad(k, k)
        if L is None:
            continue
        lo = hi = k
        while bad(lo, hi) is not None and (lo > 0 or hi < len(ks) - 1):
            lo, hi = max(0, lo - 1), min(len(ks) - 1, hi + 1)
        why = "字界估計可疑（條目 %s %d 字估成 %.2f 秒），和前後條併成一片" % (slots[ks[k]]["cue"], nn[k], L)
        for j in range(lo, hi):
            out.setdefault(j, why)
    return out


def cut_plan(y, sr, rel, ranges, est=False, old=False, nocut=None):
    """段音依各片的字範圍切開（1.2.4）→ {"cuts": 每個邊界 {how, at（樣本；merge 為 None）, e1, s2, why}, "pieces": [(起樣本, 迄樣本, [片序…])]}。
    how：pause＝前一片最後一個字的字級迄點到後一片第一個字起點後 0.35 秒內，最長、至少 50 ms 的低能量處（最大值−35 dB），切在中點；
    valley＝沒有停頓（新聲音連著唸）：在前一字字級迄點＋0.07 秒～後一字字級起點＋0.10 秒之間找能量谷（3 框平均最低），切在谷底，
    切點一定在前一字迄點＋0.07 秒之後；merge＝沒有字級時間，或字級時間是估計的（Azure，est）又沒對到停頓 → 不切，和下一片併成一片放。
    1.2.5（est，Azure）：只在估計時間對到停頓的字界切（cut_kind；e1～s2 就是那個停頓，句中的條目界有 SSML 加的 break），
    切在那個停頓的中點；沒對到的一律併成一片（1.2.4 在 e1 之後 0.35 秒內找 ≥ 50 ms 的低能量處，估計時間偏掉時常切到塞音閉塞，
    前一片多帶或少帶好幾個字）。
    old＝1.2.3 的切法（只給測試重現用：環境變數 TTS_POLYPHONE_TEST_OLD_CUT=1）。
    1.2.7：valley 另記 dip（能量谷比左右 0.15 秒內的聲音低幾 dB）與 weak（谷不到 VALLEY_DIP、或落在搜尋窗的邊上＝能量上看不出字界）；
    每個有切的邊界記 voiced（切點前 30 ms 內聲音還在響的 ms，尾字檢查用）；nocut＝{邊界序: 原因}：這些邊界不切、和下一片併成一片
    （edge-tts 的弱谷併片、Azure 的字界估計可疑，由呼叫端決定）"""
    import numpy as np
    nocut = nocut or {}
    hop = max(1, sr // 100)
    n = len(y) // hop
    if not ranges:
        return {"cuts": [], "pieces": []}
    if n < 3 or len(ranges) < 2:
        cuts = [{"how": "merge", "at": None, "e1": None, "s2": None, "why": "段音太短"} for _ in ranges[1:]]
        return {"cuts": cuts, "pieces": [(0, len(y), list(range(len(ranges))))]}
    db = seg_db(y, sr)
    low = db < db.max() - 35.0
    smv = np.convolve(db, np.ones(3) / 3.0, mode="same")
    cuts, prev = [], 0

    def longest(lo, hi, need):
        best, k = None, lo
        while k <= hi:
            if low[k]:
                j = k
                while j <= hi and low[j]:
                    j += 1
                if j - k >= need and (best is None or j - k > best[1] - best[0]):
                    best = (k, j)
                k = j
            else:
                k += 1
        return best
    for bi, ((a1, b1), (a2, b2)) in enumerate(zip(ranges, ranges[1:])):
        e1, s2 = piece_span(rel, a1, b1)[1], piece_span(rel, a2, b2)[0]
        if bi in nocut and not old:
            cuts.append({"how": "merge", "at": None, "e1": e1, "s2": s2, "why": nocut[bi]}); continue
        if old:     # 1.2.3：窗從字級迄點前 0.05 秒開始、低能量處不論長短、找不到就取窗內能量最低的框
            if e1 is None or s2 is None:
                tot = max(1, ranges[-1][1] - ranges[0][0])
                e1 = s2 = len(y) / sr * (a2 - ranges[0][0]) / tot
            lo = max(prev + 1, int((min(e1, s2) - 0.05) * 100))
            hi = min(n - 1, int((max(e1, s2) + 0.2) * 100))
            if hi <= lo:
                f, how = min(n - 1, max(prev + 1, int(s2 * 100))), "old"
            else:
                best = longest(lo, hi, 1)
                f, how = ((best[0] + best[1]) // 2, "old") if best else (lo + int(np.argmin(db[lo:hi + 1])), "old")
            cuts.append({"how": how, "at": f * hop, "e1": e1, "s2": s2, "why": "1.2.3 的切法（測試）"}); prev = f
            continue
        why0 = cut_kind(e1, s2, est)
        if why0:
            cuts.append({"how": "merge", "at": None, "e1": e1, "s2": s2, "why": why0}); continue
        if est:     # 1.2.5：估計時間對到停頓（e1～s2 就是那個停頓）→ 切在停頓裡最長的低能量處的中點；找不到就切在 e1～s2 的中點
            lo = max(prev + 1, int(round((e1 - 0.05) * 100)))
            hi = min(n - 1, int(round((s2 + 0.05) * 100)))
            best = longest(lo, hi, 3) if hi >= lo else None
            f = (best[0] + best[1]) // 2 if best else max(prev + 1, min(n - 1, int(round((e1 + s2) * 50))))
            cuts.append({"how": "pause", "at": f * hop, "e1": e1, "s2": s2,
                         "why": "停頓 %d ms（估計時間對到的停頓）" % (10 * (best[1] - best[0]) if best else int(round(1000 * (s2 - e1))))}); prev = f
            continue
        lo = max(prev + 1, int(round(e1 * 100)))
        hi = min(n - 1, int(round((max(e1, s2) + 0.35) * 100)))
        best = longest(lo, hi, CUT_PAUSE) if hi >= lo else None
        if best:
            f, how, why = (best[0] + best[1]) // 2, "pause", "停頓 %d ms" % (10 * (best[1] - best[0]))
        else:
            lo = max(prev + 1, int(round((e1 + CUT_AFTER) * 100)))
            hi = min(n - 1, int(round((max(e1, s2) + CUT_SPAN) * 100)))
            if hi < lo:
                cuts.append({"how": "merge", "at": None, "e1": e1, "s2": s2, "why": "連著唸、前一字之後到段尾太短"}); continue
            f = lo + int(np.argmin(smv[lo:hi + 1]))
            # 1.2.7：谷比左右 0.15 秒內的聲音低多少（取兩邊較低的那一邊）；谷在窗的邊上＝最低點可能在窗外，不可靠
            dip = float(min(smv[max(0, f - 15):f + 1].max(), smv[f:min(n, f + 16)].max()) - smv[f])
            weak = dip < VALLEY_DIP or (hi > lo and f in (lo, hi))
            how, why = "valley", "連著唸（能量谷 %.0f dB，比兩邊低 %.0f dB%s）" % (smv[f] - db.max(), dip, "，不明顯" if weak else "")
            cuts.append({"how": how, "at": f * hop, "e1": e1, "s2": s2, "why": why, "dip": round(dip, 1), "weak": weak}); prev = f
            continue
        cuts.append({"how": how, "at": f * hop, "e1": e1, "s2": s2, "why": why}); prev = f
    for c in cuts:      # 1.2.7：切點前 30 ms 內聲音還在響的 ms（尾字檢查：還在響就切、輸出裡後面接著空白 → 聽起來被截）
        if c["at"] is not None:
            k = c["at"] // hop
            c["voiced"] = 10 * int((db[max(0, k - 3):k] > db.max() - TAIL_DB).sum())
    pieces, start, mem = [], 0, [0]
    for i, c in enumerate(cuts):
        if c["at"] is None:
            mem.append(i + 1)
            continue
        pieces.append((start, c["at"], mem))
        start, mem = c["at"], [i + 1]
    pieces.append((start, len(y), mem))
    return {"cuts": cuts, "pieces": pieces}


def seg_cut_plan(y, sr, rel, slots, ks, a0, est=False, old=False, nocut=None):
    """一段的切法（執行與預覽共用，1.2.7）：cut_plan；edge-tts 的弱谷（能量上看不出字界）先試著和下一片併成一片——
    併起來放得下、而且第二條以後每一條新語音的起點和原片起點差 ≤ FB_DEV_MAX 才併；不然照舊切在谷底（尾字檢查會看它）。
    nocut＝呼叫端先決定不切的邊界（Azure 字界估計可疑，est_suspect_nocut）→ cut_plan 的結果"""
    ranges = [(slots[i]["a"] - a0, slots[i]["b"] - a0) for i in ks]
    nc = dict(nocut or {})
    pl = cut_plan(y, sr, rel, ranges, est=est, old=old, nocut=nc)
    if est or old or not any(c.get("weak") for c in pl["cuts"]) or os.environ.get("TTS_POLYPHONE_TEST_126_CUT") == "1":
        return pl
    note = {}
    for j, cu in enumerate(pl["cuts"]):
        if not cu.get("weak"):
            continue
        trial = dict(nc)
        trial[j] = "連著唸、能量谷不明顯（比兩邊低 %.0f dB），併成一片" % cu["dip"]
        p2 = cut_plan(y, sr, rel, ranges, nocut=trial)
        c0, c1, mem = next(p for p in p2["pieces"] if j in p[2] and j + 1 in p[2])
        on, off = speech_span(y[c0:c1], sr)
        g = [ks[m] for m in mem]
        gx = piece_slots(slots, [g])[0]
        t = cue_timing([gx], [(off - on) / sr])[0]
        devs = []
        for m in mem[1:]:
            tm_ = piece_span(rel, ranges[m][0], ranges[m][1])[0]
            if tm_ is not None:
                devs.append((slots[ks[m]]["cue"], round(gx["start"] + (tm_ - (c0 + on) / sr) / t["tempo"] - slots[ks[m]]["start"], 3)))
        if t["fit"] and all(abs(dv) <= FB_DEV_MAX for _, dv in devs):
            trial[j] += "（%s）" % "、".join("條目 %s 起點差 %+.2f 秒" % x for x in devs) if devs else ""
            nc = trial
        else:
            w = max(devs, key=lambda x: abs(x[1])) if devs else None
            note[j] = ("；併成一片%s，仍切在谷底" % ("放不下" if not t["fit"] else "條目 %s 的起點會差 %+.2f 秒（超過 %.2f 秒）" % (w[0], w[1], FB_DEV_MAX)),
                       {"nofit": True} if not t["fit"] else {"cue": w[0], "dev": w[1]})
    out = cut_plan(y, sr, rel, ranges, nocut=nc) if len(nc) > len(nocut or {}) else pl
    for j, (x, nt) in note.items():
        if out["cuts"][j]["how"] == "valley":
            out["cuts"][j]["why"] += x
            out["cuts"][j]["merge_note"] = nt
    return out


def edge_cue_commas(text, hits, slots, segs):
    """1.2.7（edge-tts、C 字幕起點不動）：送出的文字要在前面加「，」的字位置＝後一條第一個要唸的字 → {字位置: 原片在那裡停了幾秒}。
    條件：兩條在同一段、同一句、中間沒有標點（新稿連著唸）、不在詞表替換的多字詞裡面，而且原片在兩條之間停了 ≥ EDGE_COMMA_GAP 秒
    （例：前一條句末沒有標點、中間夾一條沒有漢字的條目）。原片本來就連著唸的界不加（例：一個詞被切成兩條），照舊看能量谷"""
    sent_of = {}
    for s in segs:
        for x in s["sents"]:
            for p in range(x["char_from"], x["char_to"]):
                sent_of[p] = (s["seg"], x["char_from"])
    out = {}
    for x0, x in zip(slots, slots[1:]):
        if x0["seg"] != x["seg"]:
            continue
        k = next((p for p in range(x["a"], x["b"]) if speak_n(text[p])), None)
        j = next((p for p in range(k - 1, x0["a"] - 1, -1) if speak_n(text[p])), None) if k is not None else None
        if j is None or sent_of.get(j) is None or sent_of.get(j) != sent_of.get(k) or any(ch in AZ_BREAKS for ch in text[j + 1:k]):
            continue
        if any(h <= j and k < h + len(r["src"]) for h, r in hits):
            continue
        gap = x["start"] - x0["end"]
        if gap >= EDGE_COMMA_GAP:
            out[k] = round(gap, 3)
    return out


def edge_sent(seg_text, a0, commas):
    """1.2.7：段的送出文字（tts[a0:b0]）在 commas 的字位置前面加「，」→ (送出的文字, smap)；smap[段內字位置]＝在送出文字裡的位置（多一格＝長度）"""
    out, smap = [], []
    for i, ch in enumerate(seg_text):
        if a0 + i in commas:
            out.append("，")
        smap.append(len(out)); out.append(ch)
    smap.append(len(out))
    return "".join(out), smap


def comma_list(slots, commas):
    """加逗號的條目界 → [{cue（後一條）, prev（前一條）, gap（原片停頓秒）}]"""
    out = []
    for x0, x in zip(slots, slots[1:]):
        k = next((p for p in commas if x["a"] <= p < x["b"]), None)
        if k is not None and x0["seg"] == x["seg"]:
            out.append({"prev": x0["cue"], "cue": x["cue"], "gap": commas[k]})
    return out


def comma_text(slots, commas):
    return "、".join("條目 %s｜%s（原片停 %.2f 秒）" % (c["prev"], c["cue"], c["gap"]) for c in comma_list(slots, commas))


def seg_smap(a, k):
    return (getattr(a, "_smap", None) or {}).get(k)


def rel_orig(rel_sent, smap):
    """送出文字的每字時間 → 段文字（沒加逗號）的每字時間"""
    return list(rel_sent) if smap is None else [rel_sent[smap[i]] for i in range(len(smap) - 1)]


def tts_with_commas(tts, commas):
    """.tts.txt（1.2.7）：實際送出的文字＝替換稿在 commas 的位置前面加「，」"""
    return edge_sent(tts, 0, commas)[0] if commas else tts


def tail_lost(y, sr, cut):
    """尾字檢查（輸出前，1.2.4）：一個有切的邊界 → 切點到前一片最後一個字的字級迄點＋0.07 秒之間，段音同位置高於最大值−25 dB 的框數 ×10（ms）；
    0＝沒有截到（切在停頓或前一字之後）"""
    if cut.get("at") is None or cut.get("e1") is None:
        return 0
    db = seg_db(y, sr)
    if not len(db):
        return 0
    k0, k1 = cut["at"] // max(1, sr // 100), min(len(db), int(round((cut["e1"] + CUT_AFTER) * 100)))
    return 10 * int((db[k0:k1] > db.max() - TAIL_DB).sum()) if k1 > k0 else 0


CUT_LABEL = {"pause": "停頓", "valley": "連著唸（切在能量谷）", "merge": "併成一片", "fallback": "併成一片（退路：放不下）", "seg-end": "段尾",
             "old": "1.2.3 的切法（測試）"}


def clock(t):
    """秒 → m:ss.ss（報告與訊息用）"""
    return "%d:%05.2f" % (int(t // 60), t - 60 * int(t // 60))


def tail_text(x):
    """fix-timing.tsv 的 tail_check 欄：ok／cut <ms>（切點截到最後一個字）／short <ms>（變速後片尾短了）"""
    t = x.get("tail")
    return "ok" if not t else "%s %d" % t


TAIL_ADVICE = "建議：把引擎語速調得接近原片（量測語速：media rate，或讀音校正的「量測語速」），或在字幕／稿件裡這兩條之間加標點，再重跑"


def tail_why(x, gap):
    """1.2.7：尾字檢查（聲音還在響就切、後面接著空白）的原因"""
    if x.get("cut") == "valley":
        nt = x.get("cut_note") or {}
        mg = "；併成一片放不下" if nt.get("nofit") else "；併成一片會讓條目 %s 的起點差 %+.2f 秒，超過 %.2f 秒" % (nt["cue"], nt["dev"], FB_DEV_MAX) if nt.get("cue") else ""
        return "新聲音和下一條連著唸、找不到停頓，能量谷也不明顯%s；切在聲音還在響的地方，後面接著 %.2f 秒空白" % (mg, gap)
    return "切在聲音還在響的地方，後面接著 %.2f 秒空白" % gap


def tail_suspects(slots):
    return [dict({"cue": x["cue"], "start": round(x["start"], 3), "kind": x["tail"][0], "ms": x["tail"][1], "text": x["text"].strip()[:20]},
                 **({"why": x["tail_why"]} if x.get("tail_why") else {})) for x in slots if x.get("tail")]


def tail_suspect_text(sus, advice=True):
    t = "；".join("條目 %s（原片 %s，%s %d ms）「%s」" % (s["cue"], clock(s["start"]), s.get("why") or ("切點早於最後一個字的聲音結束" if s["kind"] == "cut"
                                                                                       else "變速後片尾短了"), s["ms"], s["text"]) for s in sus)
    return t + ("。" + TAIL_ADVICE if advice and any(s.get("why") for s in sus) else "")


def merged_list(slots, tm):
    seen, out = set(), []
    for x, t in zip(slots, tm):
        p = t.get("piece", x["cue"])
        if p in seen:
            continue
        mem = [(y, u) for y, u in zip(slots, tm) if u.get("piece", y["cue"]) == p]
        if len(mem) > 1:
            seen.add(p)
            # 1.2.5：併片裡每一條的原片起點、新語音起點、差多少（第一條對齊原片；第二條以後跟著第一條唸下去，起點和原片不同）
            out.append({"cues": "、".join(y["cue"] for y, _ in mem), "start": round(x["start"], 3), "why": x.get("cut_why", ""),
                        "fallback": bool(mem[0][1].get("fallback")),
                        "avail": round(mem[0][1]["avail"], 3) if mem[0][1].get("avail") is not None else None,
                        "members": [{"cue": y["cue"], "orig_start": round(y["start"], 3),
                                     "new_start": round(u["place"], 3) if u.get("place") is not None else None,
                                     "diff": round(u["place"] - y["start"], 3) if u.get("place") is not None else None} for y, u in mem]})
    return out


def merged_text(mg):
    """INFO 併成一片／報告用：條目 39+40（原片 1:02.30；條目 40 新起點比原片 早 0.42 秒）"""
    def one(m):
        d = [x for x in m["members"][1:] if x["diff"] is not None]
        return "條目 %s（原片 %s%s）" % (m["cues"].replace("、", "+"), clock(m["start"]), "".join(
            "；條目 %s 新起點比原片%s %.2f 秒" % (x["cue"], "早" if x["diff"] < 0 else "晚", abs(x["diff"])) for x in d))
    return "；".join(one(m) for m in mg)


# ── 語速量測（1.2.2）：原片每條字幕／每句的語速 vs 新聲音在 +0% 下的語速 → 整支的引擎語速 ──

def rate_path(d, stem):
    return os.path.join(d, stem + ".rate.json")


def rate_groups(segs):
    """量測樣本的候選：同一段裡相連、匯入時靜音校正過的幾句，合計 25～70 字（和段落合成的韻律接近）"""
    out = []
    for s in segs:
        cur = []
        for r in s["sents"]:
            ok = r["time_quality"] == "snapped" and speak_n(r["text"]) >= 4
            if not ok:
                cur = []
                continue
            if cur and sum(len(x["text"]) for x in cur) + len(r["text"]) > RATE_GROUP[1]:
                cur = []
            cur.append(r)
            n = sum(len(x["text"]) for x in cur)
            if n >= RATE_GROUP[0]:
                out.append(list(cur)); cur = []
        if cur and sum(len(x["text"]) for x in cur) >= 12:
            out.append(list(cur))
    return out


def rate_pick(groups):
    """平均散在整支：照位置等距挑，總字數 ≤ 200、到 120 字就停"""
    if not groups:
        return []
    m = len(groups)
    order, seen = [], set()
    for n in range(1, m + 1):
        for k in range(n):
            i = int(round(k * (m - 1) / max(1, n - 1))) if n > 1 else m // 2
            if i not in seen:
                seen.add(i); order.append(i)
    pick, chars = [], 0
    for i in order:
        c = sum(len(r["text"]) for r in groups[i])
        if chars + c > RATE_MAX_CHARS:
            continue
        pick.append(i); chars += c
        if chars >= RATE_WANT_CHARS:
            break
    return [groups[i] for i in sorted(pick)]


def rate_samples(text, tts, segs, engine, voice, cache, a):
    """→ 量測計畫 {samples:[{kind, sents, chars, orig, send, cached}], send_chars, requests, cached}：
    已在快取的段（同聲音、+0%，送出的文字相同）先用，不必再送；其他從原文挑幾組相連的句子（總字數 ≤ 200）"""
    syn_az = AzSynth(cache, a, voice, "+0%") if engine == "azure" else None

    def cached(x, sents):
        if engine == "azure":
            return syn_az.cached(az_parts(tts, [], sents, voice, "+0%"))
        return os.path.isfile(os.path.join(cache, C.cache_key(voice, "+0%", x) + ".json"))
    samples = []
    for s in segs:
        x = tts[s["a0"]:s["b0"]]
        if speak_n(x) >= 8 and s["end"] - s["start"] > 1.0 and cached(x, s["sents"]):
            samples.append({"kind": "seg", "seg": s["seg"], "sents": [r["sent"] for r in s["sents"]], "chars": len(x), "orig": round(s["end"] - s["start"], 3),
                            "send": x, "cached": True, "_sents": s["sents"]})
    have = sum(x["chars"] for x in samples)
    if have < RATE_WANT_CHARS:
        used = {r["sent"] for x in samples for r in x["_sents"]}
        for g in rate_pick([g for g in rate_groups(segs) if not any(r["sent"] in used for r in g)]):
            x = tts[g[0]["char_from"]:g[-1]["char_to"]]
            samples.append({"kind": "sents", "sents": [r["sent"] for r in g], "chars": len(x), "orig": round(g[-1]["end"] - g[0]["start"], 3),
                            "send": x, "cached": cached(x, g), "_sents": g})
    if not samples:   # 沒有靜音校正過的句子：用整支最長的幾句（原長用字幕時間，比較不準）
        for r in sorted((r for s in segs for r in s["sents"] if speak_n(r["text"]) >= 4), key=lambda r: -(r["end"] - r["start"]))[:4]:
            x = tts[r["char_from"]:r["char_to"]]
            samples.append({"kind": "sents", "sents": [r["sent"]], "chars": len(x), "orig": round(r["end"] - r["start"], 3), "send": x,
                            "cached": cached(x, [r]), "_sents": [r]})
    todo = [x for x in samples if not x["cached"]]
    return {"samples": samples, "send_chars": sum(x["chars"] for x in todo), "requests": len(todo), "cached": len(samples) - len(todo),
            "engine": engine, "voice": voice}


def rate_key(meta, engine, voice):
    return {"engine": engine, "voice": voice, "media_sha256": meta["media"]["sha256"], "subs_sha256": meta["subs"]["sha256"]}


def rate_load(d, stem, meta, engine, voice):
    """→ (量測結果或 None, 為什麼不能用)：引擎或聲音改了、原檔重新匯入過 → 失效"""
    p = rate_path(d, stem)
    if not os.path.isfile(p):
        return None, "還沒有量測"
    try:
        j = json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return None, "量測結果讀不了"
    k = j.get("key") or {}
    if k.get("engine") != engine or k.get("voice") != voice:
        return None, "量測結果是 %s %s 的，這次是 %s %s：換了聲音或引擎要重新量測" % (k.get("engine"), k.get("voice"), engine, voice)
    if k != rate_key(meta, engine, voice):
        return None, "原影片或字幕在量測之後重新匯入過：要重新量測"
    return j, ""


def rate_ref(meta, voice, rate):
    """media voice 比對到的原片語速（參考）：同一個聲音時兩者差幾個百分點"""
    v = meta.get("voice") or {}
    if not (v.get("passed") and v.get("voice")):
        return None
    out = {"voice": v["voice"], "rate": v.get("rate"), "method": v.get("method")}
    if v["voice"] == voice and rate is not None:
        out["diff"] = rate_num(rate) - rate_num(v.get("rate") or "+0%")
    return out


def rate_measure(a, d, meta, text, tts, segs, engine, voice, cache):
    """量測（要連網；Azure 會計費）：樣本在 +0% 下合成 → 新聲音長度 ÷ 原片長度＝K → 引擎語速＝K−1（−30%～+30%，整數百分比）。
    結果寫 <匯入目錄>/<檔名>.rate.json"""
    import numpy as np
    plan = rate_samples(text, tts, segs, engine, voice, cache, a)
    if not plan["samples"]:
        raise C.Bad("找不到可以量測語速的句子（每句至少 4 個字）")
    ff = C.ffmpeg_bin("ffmpeg")
    if engine == "azure":
        syn = AzSynth(cache, a, voice, "+0%")
        syn.total = plan["requests"]
        if a.azure_max_chars and plan["send_chars"] > a.azure_max_chars:
            raise C.Bad("量測語速要送 Azure %d 字，超過 --azure-max-chars %d：沒有送出任何請求" % (plan["send_chars"], a.azure_max_chars))
        for x in plan["samples"]:
            path, _ = syn.one(az_parts(tts, [], x["_sents"], voice, "+0%"), x["send"], "量測語速")
            y, sr = wav_float(path)
            on, off = speech_span(y, sr)
            x["new"] = round((off - on) / sr, 3)
        sent = {"requests": syn.requests, "text_chars": syn.sent_text, "ssml_chars": syn.sent_chars}
    else:
        syn = Synth(cache, a)
        try:
            au = syn.get([x["send"] for x in plan["samples"]], voice, "+0%")
        except C.EdgeStop as e:
            raise C.Bad("%s\n  量測語速已停下：稍後重跑（已合成的樣本在快取裡）" % e)
        for x in plan["samples"]:
            if x["send"] not in au:
                continue
            y = decode_pcm(ff, au[x["send"]][0], SR)
            on, off = speech_span(y, SR)
            x["new"] = round((off - on) / SR, 3)
        sent = {"requests": syn.new, "text_chars": sum(x["chars"] for x in plan["samples"] if not x["cached"])}
    ok = [x for x in plan["samples"] if x.get("new") and x["orig"] > 0.3]
    if not ok:
        raise C.Bad("量測語速的樣本都合成失敗（%s %s）：稍後重跑" % (engine, voice))
    K = sum(x["new"] for x in ok) / sum(x["orig"] for x in ok)
    raw = (K - 1) * 100
    pct_ = int(round(max(-RATE_LIMIT, min(RATE_LIMIT, raw))))
    rate = rate_str(pct_)
    per = sorted(x["new"] / x["orig"] for x in ok)
    res = {"version": MEDIA_VERSION, "measured_at": now(), "key": rate_key(meta, engine, voice), "engine": engine, "voice": voice,
           "rate": rate, "ratio": round(K, 4), "raw_percent": round(raw, 2), "clamped": abs(raw) > RATE_LIMIT,
           "median_ratio": round(statistics.median(per), 4), "orig_cps": round(sum(speak_n(x["send"]) for x in ok) / sum(x["orig"] for x in ok), 3),
           "new_cps_at_0": round(sum(speak_n(x["send"]) for x in ok) / sum(x["new"] for x in ok), 3),
           "samples": [{k: v for k, v in x.items() if not k.startswith("_")} for x in plan["samples"]], "sent": sent,
           "media_voice": rate_ref(meta, voice, rate)}
    jwrite(rate_path(d, meta["stem"]), res)
    return res


def rate_line(res):
    mv = res.get("media_voice")
    ref = ""
    if mv and mv.get("diff") is not None:
        ref = "；media voice 比對到 %s（差 %+d 個百分點）" % (mv["rate"], mv["diff"])
    elif mv:
        ref = "；media voice 比對到的是 %s %s（不同聲音，只供參考）" % (mv["voice"], mv["rate"])
    return "原片 %.2f 字／秒、新聲音 +0%% %.2f 字／秒 → 比例 %.3f → 引擎語速 %s%s（%d 組樣本、送出 %d 字）%s" % (
        res["orig_cps"], res["new_cps_at_0"], res["ratio"], res["rate"], "（超出 ±30%，已限在範圍內）" if res.get("clamped") else "",
        len(res["samples"]), res["sent"].get("text_chars", 0), ref)


def rate_voice(a, meta):
    """cue 對齊時的聲音：--voice ＞ media voice 比對到的原聲音（edge-tts）＞ 共用區的 Azure 預設聲音 ＞ HsiaoChen；語速另外決定（量測）"""
    b = argparse_ns(a, rate="")
    v, _, why = pick_voice(b, meta)
    return v, why


def argparse_ns(a, **kw):
    import copy
    b = copy.copy(a)
    for k, v in kw.items():
        setattr(b, k, v)
    return b


def cmd_rate(a):
    """media rate：量測新聲音的語速、和原片比 → 整支的引擎語速（存 <匯入目錄>/<檔名>.rate.json；media fix --mode c 會用）。
    --dry-run：只列要送的樣本與字數（不連網、不讀金鑰）"""
    a._session_key = None
    if getattr(a, "azure_key_stdin", False):
        ln = sys.stdin.readline().strip()
        if a.engine != "azure":
            raise C.Bad("--azure-key-stdin 只給 --engine azure 用")
        if not C.azure_module().valid_key(ln):
            raise C.Bad("stdin 的 Azure 金鑰格式不對（只有英文字母與數字）")
        a._session_key = ln
    try:
        return cmd_rate_(a)
    except NoAzureKey as e:
        print("ERR %s" % e)
        return 5
    except Exception as e:
        az = sys.modules.get("tts_polyphone_azure")
        if az is not None and isinstance(e, az.AzureError):
            print("ERR Azure：%s（已合成的樣本在快取裡，重跑不會重送）" % e)
            return 3
        raise


def plan_tts(a, d, meta, text):
    """送出的文字（替換稿）：算修正計畫但不寫檔；原文已含替換字詞時用原文"""
    try:
        plan, _ = build_plan(a, d, meta, text)
    except Clash:
        return text, []
    return plan_apply(text, plan)


def cmd_rate_(a):
    d, meta = find_import(a.target, a)
    stem = meta["stem"]
    text = C.read(os.path.join(d, stem + ".txt"))
    sl = read_sentences(d, stem)
    segs, _ = seg_groups(sl, text)
    voice, vwhy = rate_voice(a, meta)
    cache = os.path.abspath(a.cache or os.path.join(os.path.dirname(os.path.dirname(d)), "cache"))
    tts, _ = plan_tts(a, d, meta, text)
    plan = rate_samples(text, tts, segs, a.engine, voice, cache, a)
    old, why = rate_load(d, stem, meta, a.engine, voice)
    pv = {"version": MEDIA_VERSION, "stem": stem, "engine": a.engine, "voice": voice, "voice_why": vwhy,
          "samples": [{k: v for k, v in x.items() if not k.startswith("_")} for x in plan["samples"]],
          "send_chars": plan["send_chars"], "requests": plan["requests"], "cached": plan["cached"],
          "measured": {k: old[k] for k in ("rate", "ratio", "measured_at")} if old else None, "measured_why": why}
    if a.engine == "azure":
        ssml = sum(len(p) for x in plan["samples"] if not x["cached"] for p in az_parts(tts, [], x["_sents"], voice, "+0%"))
        pv["send_ssml_chars"] = ssml
        pv["estimate"] = AZ().estimate(plan["send_chars"], ssml)
    if a.dry_run:
        jwrite(os.path.join(d, stem + ".rate-plan.json"), pv)
        print("DRY-RUN media rate %s（%s %s）：量測要送 %d 字（%d 組樣本、%d 次請求；快取 %d 組不必送）到 %s；%s；沒有連網" % (
            stem, a.engine, voice, plan["send_chars"], len(plan["samples"]), plan["requests"], plan["cached"],
            "Azure（依字元數計費）" if a.engine == "azure" else "edge-tts",
            "已有量測結果 %s（%s）" % (old["rate"], old["measured_at"]) if old else why))
        return 0
    if a.engine == "azure":
        AzSynth(cache, a, voice, "+0%").need_cred_into(a)
    res = rate_measure(a, d, meta, text, tts, segs, a.engine, voice, cache)
    print("RATE media rate %s（%s %s）：%s → %s" % (stem, a.engine, voice, rate_line(res), rate_path(d, stem)))
    return 0


# ── C：Azure（1.2.0）：段落 SSML（命中處 phoneme）送 Azure REST；REST 不回字級時間 → 依音訊能量與標點估每個字的時間 ──
AZ_PAUSE = 0.12         # 音訊裡至少 120 ms 的靜音才當成停頓（對到稿子的標點）
AZ_TOP_DB = 35.0        # 語音框＝能量高於最大值−35 dB
AZ_BREAKS = "，。！？；：、,.!?;:…"
AZ_CUE_BREAK_MS = 150   # 1.2.5：C（字幕起點不動）時，句中的條目界（前後沒有標點）在 SSML 加 <break time="150ms"/>：送出的文字逐字不變，
                        #        合成出來那裡一定有停頓，估計字界對得到、可以切開（1.2.4 在句中只能靠塞音閉塞之類的短靜音，常切錯字）
EST_V = 3               # 估計字界的版本（快取 .json 的 est；1.2.5 是 2，1.2.7 是 3）；舊版估的快取在本機用 .wav 重估，不重送
AZ_SKIP_PAUSE = (20, 50)    # 1.2.5 估計字界：停頓沒對到任何標點或 break 的代價（框；短停頓、≥ 250 ms 的長停頓）
AZ_SKIP_BRK = (30, 80)      #                標點、break 沒對到停頓的代價（框；標點、break）
EST_CUT_GAP = 0.08      # 1.2.5：Azure 的字界「對到停頓」＝估計的前一字迄點到後一字起點相差 ≥ 80 ms（沒對到的字界前後字時間相連）
EST_RATE = (0.45, 2.2)  # 1.2.7 估計字界：兩個對上的停頓之間，每字的語音框數要在整段平均的 0.45～2.2 倍（1.2.5 沒有這個限制，
                        #        相鄰的兩個錨點可以對到靠得很近的兩個停頓，中間十幾個字被擠進零點幾秒、下一條被拉長好幾秒）
EST_RATE_PAD = 12       #        上下限另外放寬 12 框（字少的區間語速變化大）
EST_WIN = (12, 16)      #        動態規劃一步最多跳過 12 個標點／break、16 個停頓
EST_END_SD = 1.5       #        段尾那一個區間（最後一個對上的停頓到段尾）的標準差放寬 1.5 倍：句末的字常拖長
EST_SD = 0.3            #        每字的長度約差平均的 30%（假 Azure 的字 0.12～0.34 秒；edge-tts 的字級時間量起來也差不多）
EST_SKIP = {"pause": (1.0, 4.0), "punct": 4.0, "break": 3.0}    # 沒對上的代價（單位＝標準差的平方）：停頓（短、≥ 250 ms）、標點、break
EST_SHORT = {"punct": (20, 2.0), "break": (15, 4.0)}            # 標點對到 < 200 ms、break 對到 < 150 ms 的停頓 → 另加的代價
EST_SUS = (0.35, 2.5, 0.6)  # 1.2.7「字界估計可疑」：一條（或併成的一片）估計長度 < 字數×平均每字秒數×0.35，或 > ×2.5＋0.6 秒
                        #        → 不在它前後切、和前後條併成一片，直到長度合理（最多整段一片）；不會因此直接 NO-FIT
AZ_UNCAL = "Azure 的聲音沒有校準 verify 門檻（門檻是 edge-tts HsiaoChen +0% 校準的）：clear 一律降為試聽、只有 exact 照判"


class NoAzureKey(Exception):
    """Azure 金鑰找不到（非互動）：exit 5"""


def AZ():
    return C.azure_module()


def az_units(text, hits, a0, b0, override=None):
    """text[a0:b0] 裡要包 phoneme 的地方 → [(起, 迄, 讀音, 原詞, 出處)]。讀音音節數＝字數的多字詞拆成逐字（自驗才能只換一個字）；
    override＝(位置, 讀音)：這一個字改用這個讀音（自驗的參考音），蓋過原本涵蓋它的詞條"""
    units = []
    for i, r in hits:
        if i + len(r["src"]) <= a0 or i >= b0:
            continue
        syl = r["reading"].split()
        if len(r["src"]) > 1 and len(syl) == len(r["src"]) and all(C.HAN1.match(ch) for ch in r["src"]):
            units += [(i + k, i + k + 1, sy, r["src"][k], r["where"]) for k, sy in enumerate(syl)]
        else:
            units.append((i, i + len(r["src"]), r["reading"], r["src"], r["where"]))
    if override:
        p, rd = override
        units = [u for u in units if not (u[0] <= p < u[1])] + [(p, p + 1, rd, text[p], "自驗參考音 位置 %d" % p)]
    out, end = [], a0
    for u in sorted(u for u in units if u[0] >= a0 and u[1] <= b0):
        if u[0] >= end:
            out.append(u); end = u[1]
    return out


def az_body(text, a0, b0, units, breaks=()):
    """text[a0:b0] → SSML 本文：命中處包 phoneme；breaks（1.2.5，字位置）＝在這個字前面加 <break>（落在多字的 phoneme 裡面就不加）"""
    from xml.sax.saxutils import escape as xe
    out, at = [], a0
    bk = sorted(p for p in breaks if a0 < p < b0 and not any(s < p < e for s, e, _, _, _ in units))

    def plain(x, y):
        for p in [p for p in bk if x <= p < y]:
            out.append(xe(text[x:p])); out.append('<break time="%dms"/>' % AZ_CUE_BREAK_MS); x = p
        out.append(xe(text[x:y]))
    for s, e, rd, src, where in units:
        plain(at, s)
        out.append('<phoneme alphabet="sapi" ph="%s">%s</phoneme>' % (C.sapi_ph(rd, src, where), xe(text[s:e])))
        at = e
    plain(at, b0)
    return "".join(out)


def az_seg_breaks(text, hits, seg, breaks):
    """1.2.5：這一段的 SSML 實際加了 break 的字位置（段內；同 az_body 的條件：句中、不在多字的 phoneme 裡面）"""
    out = []
    for s in seg["sents"]:
        s0, s1 = s["char_from"], s["char_to"]
        units = az_units(text, hits, s0, s1)
        out += [p - seg["a0"] for p in breaks if s0 < p < s1 and not any(u0 < p < u1 for u0, u1, _, _, _ in units)]
    return sorted(out)


def az_cue_breaks(text, cues, segs):
    """1.2.5：要加 <break> 的字位置＝每條字幕第一個要唸的字，和前一條最後一個要唸的字在同一段、同一句、中間沒有標點"""
    sent_of = {}
    for s in segs:
        for x in s["sents"]:
            for p in range(x["char_from"], x["char_to"]):
                sent_of[p] = (s["seg"], x["char_from"])
    out = set()
    for c in cues[1:]:
        k = next((p for p in range(c["char_from"], c["char_to"]) if speak_n(text[p])), None)
        if k is None:
            continue
        j = next((p for p in range(k - 1, -1, -1) if speak_n(text[p])), None)
        if j is None or sent_of.get(j) is None or sent_of.get(j) != sent_of.get(k) or any(ch in AZ_BREAKS for ch in text[j + 1:k]):
            continue
        out.add(k)
    return out


def az_ssml(body, voice, rate):
    from xml.sax.saxutils import escape as xe
    if rate and rate != "+0%":
        body = '<prosody rate="%s">%s</prosody>' % (xe(rate, {'"': "&quot;"}), body)
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW"><voice name="%s">%s</voice></speak>'
            % (xe(voice, {'"': "&quot;"}), body))


def az_parts(text, hits, sents, voice, rate, override=None, breaks=()):
    """一段（數句）→ 要送的 SSML 清單：每句包 <s>；超過單次上限就依句子拆成幾次送（音訊接起來）；breaks＝az_cue_breaks()（1.2.5）"""
    lim = AZ().MAX_SSML_CHARS
    parts, cur = [], []
    for s in sents:
        b = "<s>%s</s>" % az_body(text, s["char_from"], s["char_to"], az_units(text, hits, s["char_from"], s["char_to"], override), breaks)
        if cur and len(az_ssml("".join(cur + [b]), voice, rate)) > lim:
            parts.append(az_ssml("".join(cur), voice, rate)); cur = []
        cur.append(b)
    if cur:
        parts.append(az_ssml("".join(cur), voice, rate))
    return parts


def wav_pcm(data):
    """wav bytes → (取樣率, 聲道, 樣本寬, frames bytes)"""
    import io
    with wave.open(io.BytesIO(data), "rb") as w:
        return w.getframerate(), w.getnchannels(), w.getsampwidth(), w.readframes(w.getnframes())


def wav_float(path):
    import numpy as np
    with wave.open(path, "rb") as w:
        sr, ch, sw, b = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.readframes(w.getnframes())
    if sw != 2:
        raise C.Bad("%s 不是 16 bit PCM" % path)
    y = np.frombuffer(b, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        y = y.reshape(-1, ch).mean(axis=1)
    return y, sr


def est_align(pos, pauses, brk, kind, exp, tol):
    """1.2.5 的對齊（1.2.7 起不用，留著給測試對照）：停頓與標點／break 依先後順序對齊（動態規劃，不交叉）：pos＝每個停頓前面唸了多少語音（框），
    exp＝每個標點或 break 預期前面唸了多少語音；對上的代價＝兩者差幾框；停頓沒對上、標點或 break 沒對上各有代價；差超過 tol 框不能對
    → [(字數位置, 停頓序)]"""
    m, n = len(pauses), len(brk)
    INF = float("inf")
    dp = [[INF] * (n + 1) for _ in range(m + 1)]
    bk = [[None] * (n + 1) for _ in range(m + 1)]
    dp[0][0] = 0.0
    sp_ = [AZ_SKIP_PAUSE[1] if pe - ps >= 25 else AZ_SKIP_PAUSE[0] for ps, pe in pauses]
    sb_ = [AZ_SKIP_BRK[1] if kind[b] == "break" else AZ_SKIP_BRK[0] for b in brk]
    for i in range(m + 1):
        for j in range(n + 1):
            v = dp[i][j]
            if v == INF:
                continue
            if i < m and v + sp_[i] < dp[i + 1][j]:
                dp[i + 1][j], bk[i + 1][j] = v + sp_[i], (i, j, False)
            if j < n and v + sb_[j] < dp[i][j + 1]:
                dp[i][j + 1], bk[i][j + 1] = v + sb_[j], (i, j, False)
            if i < m and j < n:
                d = abs(pos[i] - exp[brk[j]])
                if d <= tol and v + d < dp[i + 1][j + 1]:
                    dp[i + 1][j + 1], bk[i + 1][j + 1] = v + d, (i, j, True)
    out, i, j = [], m, n
    while bk[i][j] is not None:
        pi, pj, mt = bk[i][j]
        if mt:
            out.append((brk[pj], pi))
        i, j = pi, pj
    return out[::-1]


def est_chain(pos, pauses, brk, kind, N, S):
    """1.2.7：停頓與標點／break 的對齊（動態規劃，依先後順序、不交叉），代價看「相鄰兩個錨點之間」：
    區間的語音框數和「字數×整段平均每字框數」差了幾個標準差（每字的長度約差平均的 EST_SD，區間的標準差隨字數的平方根變大）的平方；
    每字框數超出平均的 EST_RATE 倍（另放寬 EST_RATE_PAD 框）就不能對；中間沒對上的停頓、標點、break 各有代價（EST_SKIP），
    標點、break 對到太短的停頓另外加代價（EST_SHORT：break 沒效果時常對到塞音閉塞或韻律停頓）。pos＝每個停頓前面唸了多少語音（框，停頓不算）；brk＝標點或 break 的字數位置。
    → [(字數位置, 停頓序)]（1.2.5 的 est_align 比的是每個錨點自己的位置，兩個錨點可以對到靠得很近的兩個停頓）"""
    m, n = len(pauses), len(brk)
    r = S / max(1, N)
    sp_ = [EST_SKIP["pause"][1] if pe - ps >= 25 else EST_SKIP["pause"][0] for ps, pe in pauses]
    sb_ = [EST_SKIP[kind[b]] for b in brk]
    plen_ = [pe - ps for ps, pe in pauses]
    cp, cb = [0.0], [0.0]
    for x in sp_:
        cp.append(cp[-1] + x)
    for x in sb_:
        cb.append(cb[-1] + x)

    def step(b0, p0, b1, p1, k=1.0):
        db_, dp_ = b1 - b0, p1 - p0
        if dp_ < EST_RATE[0] * r * db_ - EST_RATE_PAD or dp_ > EST_RATE[1] * r * db_ + EST_RATE_PAD:
            return None
        z = (dp_ - r * db_) / (k * EST_SD * r * max(1, db_) ** 0.5 + 3.0)
        return z * z
    INF = float("inf")
    # 節點：(-1, -1)＝開頭；(j, i)＝第 j 個標點／break 對到第 i 個停頓
    best = {(-1, -1): (0.0, None)}
    order = sorted(((j, i) for j in range(n) for i in range(m)), key=lambda x: (x[0], x[1]))
    for j, i in order:
        bj, pi = brk[j], pos[i]
        cur = INF, None
        cand = [(-1, -1)] + [(j0, i0) for j0 in range(max(0, j - EST_WIN[0]), j) for i0 in range(max(0, i - EST_WIN[1]), i) if (j0, i0) in best]
        for j0, i0 in cand:
            v = best[(j0, i0)][0]
            c = step(0 if j0 < 0 else brk[j0], 0.0 if i0 < 0 else pos[i0], bj, pi)
            if c is None:
                continue
            c += v + (cp[i] - cp[i0 + 1]) + (cb[j] - cb[j0 + 1]) + (EST_SHORT[kind[bj]][1] if plen_[i] < EST_SHORT[kind[bj]][0] else 0.0)
            if c < cur[0]:
                cur = c, (j0, i0)
        if cur[1] is not None:
            best[(j, i)] = cur
    end = INF, None
    for (j0, i0), (v, _) in best.items():
        c = step(0 if j0 < 0 else brk[j0], 0.0 if i0 < 0 else pos[i0], N, float(S), EST_END_SD)
        if c is None:
            c = 1e4     # 收尾一定要能接上：超出比例也接，代價很高
        c += v + (cp[m] - cp[i0 + 1]) + (cb[n] - cb[j0 + 1])
        if c < end[0]:
            end = c, (j0, i0)
    out, k = [], end[1]
    while k is not None and k != (-1, -1):
        out.append((brk[k[0]], k[1]))
        k = best[k][1]
    return out[::-1]


def est_words(y, sr, text, forced=()):
    """Azure REST 不回字級時間：依音訊能量找停頓、對到稿子的標點，停頓之間的字平均分時間 → [(起點秒, 長度秒, 字)]（估計值）。
    1.2.5：forced＝SSML 加了 <break> 的字位置（那個字前面一定有停頓）；停頓和標點／break 依先後順序對齊（est_align），
    先用整段平均語速估預期位置，再用第一輪對上的停頓分段重估一次（1.2.4 是每個停頓各自找最近的標點、可差到全長 35%，
    句中有不在標點上的停頓時會對錯，後面的字整串偏掉）"""
    import numpy as np
    hop = max(1, sr // 100)
    n = len(y) // hop
    toks = [i for i, ch in enumerate(text) if C.HAN1.match(ch) or ch.isalnum()]
    if n < 3 or not toks:
        return []
    fr = y[:n * hop].reshape(n, hop)
    db = 10 * np.log10((fr * fr).mean(axis=1) + 1e-10)
    sp = db > db.max() - AZ_TOP_DB
    idx = np.where(sp)[0]
    if not len(idx):
        return []
    on, off = int(idx[0]), int(idx[-1]) + 1
    pauses, k, need = [], on, int(round(AZ_PAUSE * 100))
    while k < off:
        if not sp[k]:
            j = k
            while j < off and not sp[j]:
                j += 1
            if j - k >= need:
                pauses.append((k, j))
            k = j
        else:
            k += 1
    kind = {j + 1: "punct" for j in range(len(toks) - 1) if any(text[x] in AZ_BREAKS for x in range(toks[j] + 1, toks[j + 1]))}
    for p in forced:
        b = sum(1 for t in toks if t < p)
        if 0 < b < len(toks):
            kind[b] = "break"
    brk = sorted(kind)
    N = len(toks)
    cs = np.concatenate([[0], np.cumsum(sp[on:off])])     # 語音框的累計（停頓不算）：位置用「前面唸了多少語音」比，句中再長的停頓也不會把後面推偏
    S = max(1, int(cs[-1]))
    spos = [float(cs[ps - on]) for ps, pe in pauses]      # 每個停頓前面唸了多少語音（框）
    anchors = [(0, on, on)] + [(b, pauses[i][0], pauses[i][1]) for b, i in est_chain(spos, pauses, brk, kind, N, S)] \
        + [(N, off, off)]    # (字數, 前一段結束框, 下一段開始框)
    words = []
    for (k0, _, s0), (k1, e1, _) in zip(anchors, anchors[1:]):
        if k1 <= k0:
            continue
        # 1.2.7：錨點之間的字依「語音框」平均分（沒對上的停頓不算進字的長度；1.2.5 依牆鐘時間平均分）；字和字相連
        fr_ = [f for f in range(s0, max(s0 + 1, e1)) if f < len(sp) and sp[f]] or list(range(s0, max(s0 + 1, e1)))
        T, K = len(fr_), k1 - k0
        at = [fr_[min(T - 1, (T * q) // K)] for q in range(K)] + [max(e1, fr_[-1] + 1)]
        for q in range(K):
            st_, en_ = at[q], max(at[q] + 1, at[q + 1]) if q + 1 < K else max(at[q] + 1, e1)
            words.append((round(st_ / 100.0, 3), round((en_ - st_) / 100.0, 3), text[toks[k0 + q]]))
    return words


class AzSynth:
    """Azure 合成＋載入：快取 <cache>/azure/<鍵>.wav＋.json（鍵＝聲音＋語速＋送出的 SSML）——同樣的段只送一次，
    所以「只重產有變的段」，中途失敗或取消後重跑會從已完成的段接著做。金鑰第一次要送時才讀。"""

    def __init__(self, cache, a, voice, rate):
        self.dir, self.a, self.voice, self.rate = os.path.join(cache, "azure"), a, voice, rate
        self.cred, self.waves, self.new, self.fail = None, {}, 0, 0
        self.requests = self.sent_chars = self.sent_text = 0
        self.done = self.total = 0
        self.pace = C.azure_pace(getattr(a, "azure_plan", None))   # 1.2.1：配速層（方案 F0／S0）

    def key(self, parts):
        return hashlib.sha1(("azure\n%s\n%s\n%s" % (self.voice, self.rate, "\n".join(parts))).encode("utf-8")).hexdigest()[:16]

    def paths(self, parts):
        k = self.key(parts)
        return os.path.join(self.dir, k + ".wav"), os.path.join(self.dir, k + ".json")

    def cached(self, parts):
        w, j = self.paths(parts)
        return os.path.isfile(w) and os.path.isfile(j)

    def need_cred_into(self, a):
        self.need_cred()
        a._cred = self.cred

    def need_cred(self):
        if self.cred is None and getattr(self.a, "_cred", None) is not None:
            self.cred = self.a._cred
        if self.cred is None:
            try:
                self.cred = AZ().resolve(self.a.region or None, session_key=getattr(self.a, "_session_key", None),
                                         prompt=not self.a.azure_key_stdin)
            except AZ().KeyStoreError as e:
                raise C.Bad(str(e))
            if self.cred is None:
                raise NoAzureKey(AZ().NO_KEY_MESSAGE)

    def progress(self, what):
        self.done += 1
        print("PROGRESS azure %d/%d %s" % (self.done, self.total, what), flush=True)

    def one(self, parts, plain, what, forced=()):
        """→ (wav 路徑, 估計的字級時間)；快取有就不送。forced（1.2.5）＝SSML 加了 break 的字位置（plain 內）；
        快取的字級時間是舊版估的（.json 沒有 est 或不是 EST_V）→ 用快取的 .wav 在本機重估、改寫 .json（不重送）"""
        wpath, jpath = self.paths(parts)
        if os.path.isfile(wpath) and os.path.isfile(jpath):
            j = json.load(open(jpath, encoding="utf-8"))
            if j.get("est") != EST_V:
                y, sr = wav_float(wpath)
                j.update(words=est_words(y, sr, plain, forced), est=EST_V, breaks=sorted(forced))
                tmp = jpath + ".part"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(j, f, ensure_ascii=False)
                os.replace(tmp, jpath)
            return wpath, j["words"]
        self.need_cred()
        fmt, frames = None, []
        for ssml in parts:
            data = AZ().synth(ssml, self.cred, self.a.endpoint or None, self.a.azure_timeout,
                              log=lambda s: print(s, file=sys.stderr, flush=True), pace=self.pace)
            self.requests += 1; self.sent_chars += len(ssml)
            sr, ch, sw, fb = wav_pcm(data)
            if fmt and fmt != (sr, ch, sw):
                raise C.Bad("Azure 回傳的音訊格式前後不一致")
            fmt = (sr, ch, sw); frames.append(fb)
        self.sent_text += len(plain)
        os.makedirs(self.dir, exist_ok=True)
        tmp = wpath + ".part"
        with wave.open(tmp, "wb") as w:
            w.setnchannels(fmt[1]); w.setsampwidth(fmt[2]); w.setframerate(fmt[0])
            w.writeframes(b"".join(frames))
        y, sr = wav_float(tmp)
        words = est_words(y, sr, plain, forced)
        jtmp = jpath + ".part"
        with open(jtmp, "w", encoding="utf-8") as f:
            json.dump({"engine": "azure", "voice": self.voice, "rate": self.rate, "text": plain, "ssml": parts, "words": words,
                       "words_estimated": True, "est": EST_V, "breaks": sorted(forced), "region": self.cred.region}, f, ensure_ascii=False)
        os.replace(tmp, wpath)
        os.replace(jtmp, jpath)        # json 最後寫：兩個都在才算快取有
        self.new += 1
        self.progress(what)
        return wpath, words

    def wave(self, path):
        if path not in self.waves:
            self.waves[path] = C.load_audio(path)
        return self.waves[path]


def az_ref_jobs(text, hits, rows, rules, segs, seg_of, sents_all, voice, rate):
    """自驗的參考音：每處所在的句子，把這一個字用各讀音的 phoneme 合成（同一個 Azure 聲音）→
    ([(列, 段號, 段內位置, 句起點, 句子, [(讀音, SSML 清單)])], 略過的列)"""
    jobs = []
    for r in rows:
        r["skip"] = C.eligible(r, rules)
        p = int(r["page_pos"])
        if r["skip"] not in (None, "no-ref") or p not in seg_of:
            continue
        k = seg_of[p]
        at, s_ = sents_all[int(r["sent"])]
        refs = []
        if r["skip"] is None and r["char"] in C.REFS:
            sl = [{"char_from": at, "char_to": at + len(s_)}]
            for rd in C.REFS[r["char"]]:
                try:
                    refs.append((rd, az_parts(text, hits, sl, voice, rate, override=(p, rd))))
                except C.Bad:
                    continue
        jobs.append((r, k, p - segs[k]["a0"], at, s_, refs))
    return jobs


def az_feat(syn, path, words, text, pos, feats):
    import numpy as np
    k = (path, pos)
    if k not in feats:
        y, w = syn.wave(path), C.window(words, text, pos)
        seg = y if w is None else y[max(int(w[0] * SR), 0):max(int(w[1] * SR), int(w[0] * SR) + 1)]
        feats[k] = (C.mfcc(seg if len(seg) >= 512 else np.pad(seg, (0, 512 - len(seg)))), w)
    return feats[k]


def az_verdict(syn, seg_audio, seg_text, up, refs_au, sp, feats):
    """一處的判讀（Azure）：送出的段音在這一字的時間窗 vs 各讀音參考音（同聲音、同一句）的同一字 → 最近的讀音、三級判定"""
    fo, w = az_feat(syn, seg_audio[0], seg_audio[1], seg_text, up, feats)
    per = {}
    for rd, (path, words, s_) in refs_au.items():
        per[rd] = C.dist(fo, az_feat(syn, path, words, s_, sp, feats)[0])
    if len(per) < 2:
        return None
    pred, tier, best, other = C.decide(per)
    return {"pred": pred, "tier": tier, "best": "%.2f" % best, "other": "%.2f" % other,
            "dists": ",".join("%s=%.2f" % kv for kv in sorted(per.items(), key=lambda x: x[1])),
            "window": "-" if w is None else "%.2f-%.2f" % w, "fix_char": "-", "fix_pred": "-", "fix_tier": "-", "fix_best": "-"}


def az_guard(syn, m, up, v, refs_au, sp):
    """成品的逐處把關（Azure）：成品在這一處要最接近 verify 判出的讀音（同 guard，參考音是同一句的 phoneme 版本）"""
    w = C.window(m["words"], m["text"], up)
    vw = video_win(m, w)
    fv = win_feats(m["vy"], vw) if vw else None
    if fv is None:
        return False, "成品這一處對不到時間"
    per = {}
    own = win_feats(m["full"], w)
    if own is not None:
        per[v["pred"]] = C.dist(fv, own)
    for rd, (path, words, s_) in refs_au.items():
        fr = win_feats(syn.wave(path), C.window(words, s_, sp))
        if fr is not None:
            per[rd] = min(per.get(rd, 1e9), C.dist(fv, fr))
    if len(per) < 2:
        return False, "參考音不夠，無法把關"
    near = min(per, key=per.get)
    if near != v["pred"]:
        return False, "成品這一處較像 %s，段音判為 %s（%s）" % (near, v["pred"], ",".join("%s=%.2f" % x for x in sorted(per.items(), key=lambda x: x[1])))
    return True, ""


def az_c_synth_verify(a, text, hits, segs, rows, rules, seg_of, sents_all, syn, voice, rate, plan):
    """Azure 的 C 第 1～2 步：依段合成（快取）→ 自驗（參考音同聲音）→ (送出的段文字, 段音, 快取?, 新合成段數, 判讀列, judged)"""
    st = [text[s["a0"]:s["b0"]] for s in segs]
    bks = getattr(a, "_az_breaks", None) or set()       # 1.2.5：C 字幕起點不動時，句中的條目界加 break
    parts = [az_parts(text, hits, s["sents"], voice, rate, breaks=bks) for s in segs]
    syn.seg_keys = [syn.key(p) for p in parts]
    was = [syn.cached(p) for p in parts]
    jobs = az_ref_jobs(text, hits, rows, rules, segs, seg_of, sents_all, voice, rate)
    ref_need = {}
    for r, k, up, at, s_, refs in jobs:
        for rd, pp in refs:
            ref_need.setdefault(syn.key(pp), (pp, s_))
    todo_chars = sum(len(x) for x, w in zip(st, was) if not w) + sum(len(s_) for pp, s_ in ref_need.values() if not syn.cached(pp))
    if a.azure_max_chars and todo_chars > a.azure_max_chars:
        raise C.Bad("這次要送 Azure 約 %d 字（段 %d 字＋自驗參考音），超過 --azure-max-chars %d：沒有送出任何請求" % (
            todo_chars, sum(len(x) for x, w in zip(st, was) if not w), a.azure_max_chars))
    syn.total = sum(not w for w in was) + sum(not syn.cached(pp) for pp, _ in ref_need.values())
    print("PROGRESS azure 0/%d 開始（段 %d、參考音 %d；快取 %d）" % (syn.total, len(segs), len(ref_need), sum(was)), flush=True)
    au = {}
    for k, (x, pp) in enumerate(zip(st, parts)):
        au[x] = syn.one(pp, x, "第 %d 段" % segs[k]["seg"], az_seg_breaks(text, hits, segs[k], bks))
    n_new_seg = sum(not w for w in was)
    ref_au = {}
    for key_, (pp, s_) in ref_need.items():
        ref_au[key_] = syn.one(pp, s_, "參考音")
    feats, vrows, judged = {}, [], []
    for r, k, up, at, s_, refs in jobs:
        p = int(r["page_pos"])
        covered = any(i <= p < i + len(h["src"]) for i, h in hits)
        U = st[k]
        rmap = {rd: (ref_au[syn.key(pp)][0], ref_au[syn.key(pp)][1], s_) for rd, pp in refs}
        v = az_verdict(syn, au[U], U, up, rmap, p - at, feats) if len(rmap) >= 2 else None
        out = dict(r, applied="1" if covered else "0", tts=s_, level="C", media="-", media_time="-", media_pos="-", same_dist="-",
                   tts_unit=U, unit_pos=str(up), media_note="C 重產第 %d 段（Azure %s %s；字的時間是估計）" % (segs[k]["seg"], voice, rate))
        if v is None:
            out.update(pred="-", tier="listen" if r["skip"] == "no-ref" else "fail")
            out["media_note"] += "；沒有參考音" if r["skip"] == "no-ref" else "；參考音合成失敗"
        else:
            out.update({x: v.get(x, "-") for x in C.VERIFY_COLS if x in v})
            if v["tier"] == "clear":
                out["tier"] = "unsure"
                out["media_note"] += "；未校準：clear 降為試聽"
        for x in C.VERIFY_COLS:
            out.setdefault(x, "-")
        out["pos"] = str(p - at)
        res, exp, _ = C.classify(out, rules)
        out["_res"], out["_exp"] = res, exp
        vrows.append(out)
        judged.append((r, k, U, up, None, (rmap, p - at), v, out))
    return st, au, was, n_new_seg, vrows, judged


def az_preview(a, text, hits, segs, d, stem, voice, rate, cache):
    """dry-run 用（不連網、不讀金鑰）：要送的段數、字數、SSML 字元數、自驗參考音、已在快取的 → dict"""
    syn = AzSynth(cache, a, voice, rate)
    parts = [az_parts(text, hits, s["sents"], voice, rate, breaks=getattr(a, "_az_breaks", None) or set()) for s in segs]
    was = [syn.cached(p) for p in parts]
    seg_chars = [s["b0"] - s["a0"] for s in segs]
    refs, ref_chars, ref_ssml, ref_cached = 0, 0, 0, 0
    dpath = a.detect or os.path.join(d, "report", "detect.tsv")
    have_detect = os.path.isfile(dpath)
    if have_detect:
        rows = [r for r in C.tsv_rows(dpath, C.DETECT_COLS_MIN) if r["page"] == stem]
        seg_of = {p: k for k, s in enumerate(segs) for p in range(s["a0"], s["b0"])}
        sents_all = {n: (at, s_) for n, at, s_ in C.sentences(text)}
        seen = {}
        for r, k, up, at, s_, rr in az_ref_jobs(text, hits, rows, C.policy_rows(a), segs, seg_of, sents_all, voice, rate):
            for rd, pp in rr:
                seen.setdefault(syn.key(pp), (pp, s_))
        for pp, s_ in seen.values():
            refs += 1
            if syn.cached(pp):
                ref_cached += 1
            else:
                ref_chars += len(s_); ref_ssml += sum(len(x) for x in pp)
    t_chars = sum(c for c, w in zip(seg_chars, was) if not w) + ref_chars
    s_chars = sum(sum(len(x) for x in p) for p, w in zip(parts, was) if not w) + ref_ssml
    st = AZ().status()
    plan = C.azure_plan(getattr(a, "azure_plan", None))
    pz = C.AzurePace(plan)
    est = AZ().estimate(t_chars, s_chars)
    nreq = sum(len(p) for p, w in zip(parts, was) if not w) + (refs - ref_cached)
    return {"segments": len(segs), "requests": nreq,
            "plan": plan, "pace": {"jobs": pz.jobs, "gap": pz.gap}, "min_seconds": round(max(0, nreq - 1) * pz.gap / max(1, pz.jobs)),
            "free_note": AZ().free_quota_note(est, plan),
            "cached_segments": sum(was), "segment_chars": sum(seg_chars), "ssml_chars_segments": sum(sum(len(x) for x in p) for p in parts),
            "verify_refs": refs, "verify_refs_cached": ref_cached, "verify_chars": ref_chars, "have_detect": have_detect,
            "send_text_chars": t_chars, "send_ssml_chars": s_chars, "estimate": est,
            "key": {"set": st["key_set"], "source": st["source_label"], "region": st["region"], "env": st["env_key"]},
            "parts": parts}


def cmd_fix(a):
    a._session_key = None
    if getattr(a, "azure_key_stdin", False):
        ln = sys.stdin.readline().strip()        # 金鑰只在記憶體裡（不印、不寫檔）
        if a.engine != "azure":
            raise C.Bad("--azure-key-stdin 只給 --engine azure 用")
        if not C.azure_module().valid_key(ln):
            raise C.Bad("stdin 的 Azure 金鑰格式不對（只有英文字母與數字）")
        a._session_key = ln
    try:
        return cmd_fix_(a)
    except NoAzureKey as e:
        print("ERR %s" % e)
        return 5
    except Exception as e:
        az = sys.modules.get("tts_polyphone_azure")
        if az is not None and isinstance(e, az.AzureError):
            print("ERR Azure：%s（已完成的段在快取裡，重跑會接著做、不會重送）" % e)
            return 3
        raise


def cmd_fix_(a):
    if a.mode == "b":
        print(B_HELP)
        return 2
    t0 = time.time()
    d, meta = find_import(a.target, a)
    stem = meta["stem"]
    text = C.read(os.path.join(d, stem + ".txt"))
    sl, cues = read_sentences(d, stem), cue_rows(d, stem)
    a.align = getattr(a, "align", None) or "cue"
    cue = a.mode == "c" and a.align == "cue"
    a._rate = None
    if cue:
        # 1.2.2：字幕起點不動。語速：--rate ＞ 這個引擎與聲音的量測結果（<檔名>.rate.json）＞ 自動量測（dry-run 不連網：標「未量測」）
        voice, vwhy = rate_voice(a, meta)
        old, owhy = rate_load(d, stem, meta, a.engine, voice)
        if a.rate:
            rate = rate_str(rate_num(a.rate))
            a._rate = {"status": "override", "why": "--rate 指定（沒有量測）", "measured": old, "stale": None if old else owhy}
        elif old:
            rate = old["rate"]
            a._rate = {"status": "measured", "why": "量測結果（%s）" % old["measured_at"], "measured": old}
        else:
            rate = "+0%"
            a._rate = {"status": "unmeasured", "why": owhy, "measured": None}
        if a.no_extend:
            print("INFO 字幕起點不動（--align cue）時一律不延長影片，--no-extend 不必加", file=sys.stderr)
    else:
        voice, rate, vwhy = pick_voice(a, meta)
    try:
        plan, info = build_plan(a, d, meta, text)
    except Clash as e:
        print("ERR %s" % e)
        return 1
    plan_path = os.path.join(d, stem + ".fix.tsv")
    note = stale_note(plan_path, plan, info)
    if note:
        print("NOTE %s" % note)
    write_plan(plan_path, plan, info)
    tts, hits = plan_apply(text, plan)
    segs, gap_thr = seg_groups(sl, text)
    a._xm, a._rate_src = None, (text, tts, segs)       # 量測語速一律用原文稿（同 1.2.7）
    if cue and not test_old("127_NONHAN"):
        # 1.2.8：沒有漢字的條目——原片有人聲、可以唸的插回稿件（只在這次 C；原文稿、條目表、修正計畫檔不變）
        xm = a._xm = nonhan_extend(a, d, meta, text, cues, sl, plan)
        if xm.note:
            print("WARN %s" % xm.note, file=sys.stderr)
        if xm.dub:
            a._text0, a._tts0 = text, tts
            if len(xm.plan) > len(plan):        # 插入的條目另外套到詞表的處數（修正計畫檔 .fix.tsv 只有原文稿的）
                info = dict(info, sources=dict(info["sources"], **{"lexicon（沒有漢字的條目）": len(xm.plan) - len(plan)}))
            text, cues, sl, plan = xm.text, xm.cues, xm.sl, xm.plan
            tts, hits = plan_apply(text, plan)
            segs, gap_thr = seg_groups(sl, text)
        if xm.dub or xm.skip:
            print("INFO 沒有漢字的條目（1.2.8）：配音 %d 條%s；沒有配音 %d 條%s" % (
                len(xm.dub), "（%s：原片那段有人聲，照字幕原文送出，沒有讀音檢查，列入試聽）" % nonhan_text(xm.dub) if xm.dub else "",
                len(xm.skip), "（%s）" % nonhan_text(xm.skip, why=True) if xm.skip else ""), file=sys.stderr)
    a._az_breaks = az_cue_breaks(text, cues, segs) if cue and a.engine == "azure" else set()    # 1.2.5
    ssml = ssml_fix(text, hits, [s["sents"] for s in segs], cues, voice, rate, a._az_breaks) if a.engine == "azure" else None
    a._ssml = ssml
    cache = os.path.abspath(a.cache or os.path.join(os.path.dirname(os.path.dirname(d)), "cache"))
    bg = (meta.get("background") or {}).get("detected")
    if bg and a.mode == "c" and not a.narration_only:
        print("WARN %s 有背景聲（%s）：C 會把整條音軌換掉，原片的音樂與音效也會一起不見；建議加 --narration-only 只輸出新旁白音軌，自己和背景聲混音" % (
            meta["media"]["name"], meta["background"].get("note", "")), file=sys.stderr)
    src_n = "、".join("%s %d" % kv for kv in info["sources"].items())
    if cue:
        ctimes = cue_times(d, stem, meta, text, cues, sl)
        a._slots = cue_slots(text, cues, ctimes, segs, float(meta["media"]["duration"]))
    # 1.2.7（edge-tts）：同一句、原片在條目之間有停頓的地方，送出的文字加「，」（字幕檔不變；這幾段的快取鍵跟著變、會重新合成）
    # 測試用：TTS_POLYPHONE_TEST_OLD_CUT=1（1.2.3 的切法）、TTS_POLYPHONE_TEST_126_CUT=1（1.2.6 的切法：不加逗號、弱谷不併）重現舊版，不加逗號
    old_ = os.environ.get("TTS_POLYPHONE_TEST_OLD_CUT") == "1" or os.environ.get("TTS_POLYPHONE_TEST_126_CUT") == "1"
    a._edge_commas = edge_cue_commas(text, hits, a._slots, segs) if cue and a.engine == "edge-tts" and not old_ else {}
    a._smap = {k: edge_sent(tts[s["a0"]:s["b0"]], s["a0"], a._edge_commas)[1] for k, s in enumerate(segs)
               if any(s["a0"] <= p < s["b0"] for p in a._edge_commas)}
    if a.dry_run:
        return fix_dry_run(a, d, meta, text, tts, hits, ssml, segs, plan, info, voice, rate, vwhy, cache, bg, src_n)
    if cue and a._rate["status"] == "unmeasured":
        # 自動量測（要連網；Azure 會計費，送出的字數另印）
        if a.engine == "azure":
            AzSynth(cache, a, voice, rate).need_cred_into(a)
        res = rate_measure(a, d, meta, *a._rate_src, a.engine, voice, cache)
        print("RATE media rate %s（%s %s，自動量測）：%s" % (stem, a.engine, voice, rate_line(res)), flush=True)
        rate = res["rate"]
        a._rate = {"status": "measured", "why": "自動量測（%s）" % res["measured_at"], "measured": res}
        if a.engine == "azure":
            ssml = ssml_fix(text, hits, [s["sents"] for s in segs], cues, voice, rate, a._az_breaks)
            a._ssml = ssml
    ext_a =".tts.txt" if a.engine == "edge-tts" else ".ssml"
    sa = [ext_a, ".fix-cues.tsv", ".fix-sentences.tsv", ".fix.tsv"]
    if a.mode == "a":
        out, s2, paths = out_set(a, meta, d, sa)
        stage = Stage(out, s2, paths)
        try:
            write_a(stage.tmp, a.engine, text, tts, ssml, hits, cues, sl, plan, info, plan_path)
        except BaseException:
            stage.abort(); raise
        stage.commit()
        print("OK media fix %s --mode a（%s）：修正計畫 %d 處（%s）→ %s：%s" % (
            stem, a.engine, len(plan), src_n, out, "、".join(os.path.basename(p) for p in paths.values())))
        if s2 != stem:
            print("INFO fixed/ 已有同名輸出，這次改用 %s.*（--force 才覆蓋）" % s2)
        return 0
    if a.engine == "azure":          # 金鑰先確認（找不到就 exit 5，不必等到合成；也不必先載入 numpy）
        AzSynth(cache, a, voice, rate).need_cred_into(a)
    return fix_c(a, d, meta, text, tts, hits, segs, gap_thr, cues, sl, plan, info, plan_path, voice, rate, vwhy, cache, bg, sa, t0)


def fix_dry_run(a, d, meta, text, tts, hits, ssml, segs, plan, info, voice, rate, vwhy, cache, bg, src_n):
    """只寫修正計畫與預覽：不合成、不連網（已在快取的段用快取的長度，其他段依原片語速估）"""
    if a.mode == "c" and a.align == "cue":
        return fix_dry_run_cue(a, d, meta, text, tts, hits, ssml, segs, plan, info, voice, rate, vwhy, cache, bg, src_n)
    stem = meta["stem"]
    v = meta.get("voice") or {}
    same = v.get("passed") and v.get("voice") == voice
    f0 = 1 + (rate_num(v["rate"]) if same else 0) / 100.0
    f1 = 1 + rate_num(rate) / 100.0
    rows, lens, n_cache = [], [], 0
    for s in segs:
        st = tts[s["a0"]:s["b0"]]
        L = cached_len(cache, voice, rate, st) if a.engine == "edge-tts" else None
        if L is None:
            L, how = (s["end"] - s["start"]) * f0 / f1, ("估計（同原片語速）" if same else "估計（不知道新聲音的語速，照原片長度×語速比）")
        else:
            how = "快取"; n_cache += 1
        lens.append(L)
        rows.append((s, st, L, how))
    fps = video_fps(meta) if meta["media"]["has_video"] else None
    R, g, tm, ext_total = plan_timing([dict(s, len=L) for s, _, L, _ in rows], meta["media"]["duration"], fps)
    nch = sum(len(st) for _, st, _, _ in rows)
    azp = az_preview(a, text, hits, segs, d, stem, voice, rate, cache) if a.engine == "azure" and a.mode == "c" else None
    md = ["# media fix 預覽（--dry-run）：%s" % stem, "",
          "> 只寫修正計畫與這份預覽：**沒有合成、沒有連網**。長度：已在快取的段用快取的實際長度，其他段是估計。", "",
          "- 模式：%s；引擎：%s；聲音 %s %s（%s）" % (a.mode, a.engine, voice, rate, vwhy),
          "- 修正計畫：%d 處（%s）→ `%s`" % (len(plan), src_n, os.path.join(d, stem + ".fix.tsv")),
          "- 要送出的字數：%d 字（%d 段）%s" % (nch, len(segs), "；SSML %d 字元（Azure 依字元數計費，計費規則以 Azure 官網為準）" % len(ssml) if ssml else ""),
          "- 整體比例（估）：%.3f → %s" % (R, "整支 atempo %.3f" % g if g != 1.0 else "不做整體調整"),
          "- 延長%s（估）：%.2f 秒" % ("畫面" if fps else "", ext_total)]
    if bg:
        md.append("- ⚠️ 原片有背景聲：C 會把整條音軌換掉（音樂、音效也不見）；建議 `--narration-only`")
    md += az_preview_md(a, azp)
    md += ["", "| 段 | 句 | 字數 | 原長（秒） | 新長（秒） | 長度差 | 可用空間 | 排法 | 速度 | 延長 | 長度來源 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for (s, st, L, how), t in zip(rows, tm):
        md.append("| %d | %s | %d | %.2f | %.2f | %+.2f | %.2f | %s | %.3f | %.2f | %s |" % (
            s["seg"], "%d–%d" % (s["sents"][0]["sent"], s["sents"][-1]["sent"]), len(st), t["orig"], L, L - t["orig"], t["avail"],
            t["how"], t["tempo"], t["ext"], how))
    return fix_dry_run_end(a, d, meta, stem, md, ssml, azp, plan, src_n, voice, rate, vwhy, segs, nch, n_cache,
                           {"ratio": round(R, 4), "extend": round(ext_total, 3), "align": "segment"},
                           "整體比例 %.3f、排法 %s、延長 %.2f 秒" % (R, "／".join("%s %d" % (k, [t["how"] for t in tm if t["how"] != "原位"].count(k))
                                                                 for k in dict.fromkeys(t["how"] for t in tm if t["how"] != "原位")) or "全部原位",
                                                     ext_total))


def az_preview_md(a, azp):
    md = []
    if azp:
        e = azp["estimate"]
        md += ["- Azure：要送 %d 次請求——段 %d 段（快取 %d）、自驗參考音 %d 句（快取 %d%s）" % (
                   azp["requests"], azp["segments"], azp["cached_segments"], azp["verify_refs"], azp["verify_refs_cached"],
                   "" if azp["have_detect"] else "；還沒有 detect 結果，實際執行前要先跑 detect"),
               "- Azure 要送的字數：文字 %d 字、SSML %d 字元（已在快取的不再送）" % (azp["send_text_chars"], azp["send_ssml_chars"]),
               ] + (["- 其中執行前先量測語速：%d 次請求、文字 %d 字、SSML %d 字元（樣本用 +0%%）" % (
                   azp["rate_measure"]["requests"], azp["rate_measure"]["text_chars"], azp["rate_measure"]["ssml_chars"])] if azp.get("rate_measure") else []) + [
               "- 預估費用：%s；詳見 %s" % (C.azure_module().cost_text(e), e["page"]),
               "- 配速（方案 %s）：同時 %d、每次間隔 %.2f 秒 → 送完至少約 %d 秒（%s）" % (
                   azp["plan"].upper(), azp["pace"]["jobs"], azp["pace"]["gap"], azp["min_seconds"],
                   "免費層每 60 秒最多 20 次；付費層用 --azure-plan s0" if azp["plan"] == "f0" else "標準層預設每秒 30 次")]
        if azp.get("free_note"):
            md.append("- ⚠️ %s" % azp["free_note"])
        md += [
               "- Azure 金鑰：%s；區域 %s（預覽不讀金鑰、不連網）" % ("已設定（來源：%s）" % azp["key"]["source"] if azp["key"]["set"] else "未設定（執行前要先設定）", azp["key"]["region"]),
               "- ⚠️ Azure REST 不回字級時間：段內每個字的時間依音訊能量與標點估計；%s" % AZ_UNCAL]
    elif a.engine == "azure":
        md.append("- Azure：A 只寫 SSML（不連網）；要整支重配音用 --mode c --engine azure")
    return md


def fix_dry_run_end(a, d, meta, stem, md, ssml, azp, plan, src_n, voice, rate, vwhy, segs, nch, n_cache, extra, how_txt):
    """預覽的共同結尾：SSML、fix-preview.md／.json、DRY-RUN 一行"""
    if ssml:
        sp = os.path.join(d, stem + ".fix-preview.ssml")
        C.write(sp, ssml)
        md += ["", "Azure 要送的 SSML：`%s`" % sp]
    ci = getattr(a, "_confirmed_info", None)
    if ci:          # 1.2.3：讀音校正確認的讀音
        md += ["", "讀音校正確認的讀音（--confirmed）：共 %d 處，套用 %d 處（Azure 包注音、edge-tts 用選定的替換字）、和計畫原本相同照舊 %d 處" % (
            ci["total"], ci["applied"], ci["same"])]
    pp = os.path.join(d, stem + ".fix-preview.md")
    C.write(pp, "\n".join(md) + "\n")
    pj = {"version": MEDIA_VERSION, "stem": stem, "mode": a.mode, "engine": a.engine, "voice": voice, "rate": rate, "voice_why": vwhy,
          "plan": len(plan), "segments": len(segs), "chars": nch, "ssml_chars": len(ssml) if ssml else None, "cache_segments": n_cache}
    pj.update(extra)
    if getattr(a, "_confirmed_info", None):      # 1.2.3：讀音校正確認的讀音（--confirmed）套用幾處
        pj["confirmed"] = a._confirmed_info
    if azp:
        pj["azure"] = {k: v for k, v in azp.items() if k != "parts"}
    jwrite(os.path.join(d, stem + ".fix-preview.json"), pj)
    print("DRY-RUN media fix %s --mode %s（%s %s %s）：修正計畫 %d 處（%s）、送出 %d 字%s、%d 段（快取 %d）、%s；沒有合成、沒有連網 → %s" % (
              stem, a.mode, a.engine, voice, rate if rate else "語速未量測", len(plan), src_n, nch, "（SSML %d 字元）" % len(ssml) if ssml else "", len(segs),
              azp["cached_segments"] if azp else n_cache, how_txt, pp))
    if azp:
        print("DRY-RUN Azure：%d 次請求、文字 %d 字、SSML %d 字元；%s；配速 %s 同時 %d、間隔 %.2f 秒（至少約 %d 秒）" % (
            azp["requests"], azp["send_text_chars"], azp["send_ssml_chars"], C.azure_module().cost_text(azp["estimate"]),
            azp["plan"].upper(), azp["pace"]["jobs"], azp["pace"]["gap"], azp["min_seconds"]))
        if azp.get("free_note"):
            print("WARN %s" % azp["free_note"], file=sys.stderr)
    return 0


def cue_cached_words(a, cache, voice, rate, tts, hits, s):
    """dry-run：這段在快取裡（同聲音、語速、送出的文字）→ 字級時間戳；沒有 → None（不連網）。
    Azure（1.2.5）：tts 傳原文稿（同執行）、SSML 帶句中條目界的 break；快取是舊版估的字級時間 → 在記憶體裡用快取的 .wav 重估（同執行；不改快取）"""
    x = tts[s["a0"]:s["b0"]]
    if a.engine == "azure":
        bks = getattr(a, "_az_breaks", None) or set()
        w_, j = AzSynth(cache, a, voice, rate).paths(az_parts(tts, hits, s["sents"], voice, rate, breaks=bks))
    else:       # 1.2.7：送出的文字（句中條目界加了逗號的段，快取鍵跟著變）
        j = os.path.join(cache, C.cache_key(voice, rate, edge_sent(x, s["a0"], getattr(a, "_edge_commas", None) or {})[0]) + ".json")
    if not os.path.isfile(j):
        return None
    try:
        js = json.load(open(j, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if a.engine == "azure" and js.get("est") != EST_V and os.path.isfile(w_):
        try:
            y, sr = wav_float(w_)
            return est_words(y, sr, x, az_seg_breaks(tts, hits, s, bks)) or None
        except ImportError:     # 沒有 numpy：用快取裡舊版的估計
            pass
    return js.get("words") or None


def edge_preview_plans(a, meta, cache, voice, rate, tts, segs, slots, words_of):
    """預覽（1.2.7，edge-tts）：有快取的段，解碼快取的段音（本機、不連網）、用和執行同一套 seg_cut_plan 決定哪些界併成一片；
    沒有 numpy 或解碼不了 → {}（預覽照 1.2.6：每條都切）"""
    try:
        import numpy  # noqa: F401
    except ImportError:
        return {}
    ff = C.ffmpeg_bin("ffmpeg")
    sr = int(((meta.get("media") or {}).get("audio") or {}).get("sample_rate") or 0) or 48000
    out = {}
    for k, rel in words_of.items():
        s = segs[k]
        ks = [i for i, x in enumerate(slots) if x["seg"] == k]
        if len(ks) < 2:
            continue
        mp3 = os.path.join(cache, C.cache_key(voice, rate, edge_sent(tts[s["a0"]:s["b0"]], s["a0"], a._edge_commas)[0]) + ".mp3")
        try:
            y = decode_pcm(ff, mp3, sr)
        except Exception:
            continue
        out[k] = seg_cut_plan(y, sr, rel, slots, ks, s["a0"])
    return out


def preview_groups(a, text, hits, slots, segs, words_of, plans=None):
    """預覽（1.2.5）：每一片有哪幾條（slots 的序）＋併成一片的 [(片名, 原因)]——和執行的 cut_plan 同一套判斷（cut_kind）。
    有快取的段：看字級時間（Azure 是估計的，要對到停頓才切）；沒有快取：edge-tts 每條都切（執行時有字級時間），
    Azure 在句中的條目界有加 break 或兩條之間有標點才預計切得開，否則預計併成一片。
    1.2.7：Azure 的字界估計可疑（est_suspect_nocut）→ 和執行一樣併成一片；edge-tts 有快取的段音（plans＝seg_cut_plan 的結果）→
    和執行一樣，能量谷不明顯又併得起來的界併成一片"""
    est = a.engine == "azure"
    bks = getattr(a, "_az_breaks", None) or set()
    groups, why = [], []
    for k, s in enumerate(segs):
        ks = [i for i, x in enumerate(slots) if x["seg"] == k]
        if not ks:
            continue
        rel, a0 = words_of.get(k), s["a0"]
        sbk = set(az_seg_breaks(text, hits, s, bks)) if est else set()
        sus = est_suspect_nocut(slots, ks, rel, a0) if est and rel is not None else {}
        pl = (plans or {}).get(k)
        cur, cw = [ks[0]], []
        for n_, (i, j) in enumerate(zip(ks, ks[1:])):
            if pl is not None:
                w = pl["cuts"][n_]["why"] if pl["cuts"][n_]["how"] == "merge" else None
            elif n_ in sus:
                w = sus[n_]
            elif rel is not None:
                w = cut_kind(piece_span(rel, slots[i]["a"] - a0, slots[i]["b"] - a0)[1], piece_span(rel, slots[j]["a"] - a0, slots[j]["b"] - a0)[0], est)
            elif est:
                p = next((q for q in range(slots[j]["a"], slots[j]["b"]) if speak_n(text[q])), slots[j]["a"])
                q0 = next((q for q in range(p - 1, -1, -1) if speak_n(text[q])), p)
                w = None if (p - a0) in sbk or any(ch in AZ_BREAKS for ch in text[q0 + 1:p]) else "預計：句中沒有標點、也加不了 break（段還沒合成）"
            else:
                w = None
            if w:
                cur.append(j); cw.append(w)
            else:
                groups.append(cur)
                if len(cur) > 1:
                    why.append(("+".join(slots[x]["cue"] for x in cur), cw[0]))
                cur, cw = [j], []
        groups.append(cur)
        if len(cur) > 1:
            why.append(("+".join(slots[x]["cue"] for x in cur), cw[0]))
    return groups, why


def fix_dry_run_cue(a, d, meta, text, tts, hits, ssml, segs, plan, info, voice, rate, vwhy, cache, bg, src_n):
    """字幕起點不動（1.2.2）的預覽：每條字幕一列（條目、字數、原長、可用時間、新長〔快取／已量測估計／未量測〕、變速、放得下嗎）"""
    stem = meta["stem"]
    slots = a._slots
    ri = a._rate
    st = ri["status"]
    m = ri.get("measured")
    K = m["ratio"] if m else None
    f1 = 1 + rate_num(rate) / 100.0
    lens, srcs, n_cache = [], [], 0
    words_of, plans = {}, {}
    if st != "unmeasured":
        for k, s in enumerate(segs):
            w = cue_cached_words(a, cache, voice, rate, text if a.engine == "azure" else tts, hits, s)
            if w:
                if a.engine == "azure":     # 1.2.7：Azure 的字級時間是在原文稿上估的（同執行）；1.2.6 拿替換稿對，確認讀音換了字的地方對不上、後面整串錯位
                    words_of[k] = char_times(text[s["a0"]:s["b0"]], w)
                else:       # 1.2.7：送出的文字有加逗號的段 → 字級時間對回段文字的位置
                    words_of[k] = rel_orig(char_times(edge_sent(tts[s["a0"]:s["b0"]], s["a0"], a._edge_commas)[0], w), seg_smap(a, k))
                n_cache += 1
        if a.engine == "edge-tts" and words_of:
            plans = edge_preview_plans(a, meta, cache, voice, rate, tts, segs, slots, words_of)
    for x in slots:
        rel = words_of.get(x["seg"])
        t0, t1 = piece_span(rel, x["a"] - segs[x["seg"]]["a0"], x["b"] - segs[x["seg"]]["a0"]) if rel else (None, None)
        if t0 is not None:
            lens.append(t1 - t0); srcs.append("快取")
        elif K is not None:
            lens.append(x["orig"] * K / f1); srcs.append("估計（已量測）")
        else:
            lens.append(x["orig"]); srcs.append("估計（未量測）")
    # 1.2.5：和執行同一套切法（cut_kind）與可用時間（piece_slots）：併成一片的條目一起算、可用時間到最後一條
    groups, gwhy = preview_groups(a, text, hits, slots, segs, words_of, plans)
    wk = []     # 1.2.7：預覽看得到的「連著唸、谷不明顯又併不起來」的界（執行時切在谷底，尾字檢查可能列出）
    for k, pl in sorted(plans.items()):
        ks = [i for i, x in enumerate(slots) if x["seg"] == k]
        for n_, cu in enumerate(pl["cuts"]):
            if cu["how"] == "valley" and cu.get("weak"):
                nt = cu.get("merge_note") or {}
                wk.append(dict({"cue": slots[ks[n_]]["cue"], "next": slots[ks[n_ + 1]]["cue"], "start": round(slots[ks[n_]]["start"], 3), "dip": cu.get("dip")},
                               **({"nofit": True} if nt.get("nofit") else {"dev_cue": nt["cue"], "dev": nt["dev"]} if nt.get("cue") else {})))

    def pspan(g):
        rel = words_of.get(slots[g[0]]["seg"])
        a0 = segs[slots[g[0]]["seg"]]["a0"]
        return piece_span(rel, slots[g[0]]["a"] - a0, slots[g[-1]]["b"] - a0) if rel else (None, None)

    gof = {i: tuple(g) for g in groups for i in g}

    def subs(g):            # 這幾條涵蓋的原片（依序）：併片退路時片和片之間只留 FB_JOIN（同執行）
        us = []
        for i in g:
            if not us or us[-1] != gof[i]:
                us.append(gof[i])
        return us

    def glen(h):
        t0, t1 = pspan(list(h))
        return t1 - t0 if t0 is not None else sum(lens[i] for i in h)

    def plen(g):
        us = subs(g)
        return sum(glen(h) for h in us) + FB_JOIN * (len(us) - 1)

    def ofs(g, i):          # 第 i 條第一個字在這片新語音裡的時間：快取有字級時間就用，沒有就照前面幾條的新長相加
        cum = 0.0
        for h in subs(g):
            if h == gof[i]:
                break
            cum += glen(h) + FB_JOIN
        t0, ti = pspan(list(gof[i]))[0], pspan([i])[0]
        return cum + (ti - t0 if t0 is not None and ti is not None else sum(lens[j] for j in gof[i][:gof[i].index(i)]))
    groups, fbp, rejp = fallback_merge(slots, segs, groups, plen, ofs)     # 1.2.5：和執行同一套併片退路
    for g0, (i, dv) in rejp.items():
        slots[g0]["fb_rej"] = (slots[i]["cue"], dv)
    gsl = piece_slots(slots, groups)
    plens = [plen(g) for g in groups]
    tmu = cue_timing(gsl, plens)
    nf = nofit_list(gsl, tmu)
    tm, pof, fdev = [None] * len(slots), [None] * len(slots), {}
    for g, gx, t, L in zip(groups, gsl, tmu, plens):
        for i in g:
            tm[i], pof[i] = t, (gx["cue"], L, len(g) > 1)
    for g0, dv in fbp.items():
        fdev[g0] = 0.0
        fdev.update(dict(dv))
    joined = []         # 1.2.4：和下一條（同一段）之間，快取的新聲音有沒有停頓（字級時間相差 < 0.1 秒＝連著唸；執行時切在前一條最後一個字之後）
    for i, x in enumerate(slots):
        nx = slots[i + 1] if i + 1 < len(slots) else None
        rel = words_of.get(x["seg"])
        if nx is None or nx["seg"] != x["seg"] or not rel:
            joined.append(None)
            continue
        a0 = segs[x["seg"]]["a0"]
        e1, s2 = piece_span(rel, x["a"] - a0, x["b"] - a0)[1], piece_span(rel, nx["a"] - a0, nx["b"] - a0)[0]
        joined.append(None if e1 is None or s2 is None else s2 - e1 < 0.1)
    nj = sum(1 for j in joined if j)
    nch = sum(s["b0"] - s["a0"] for s in segs)
    azp = az_preview(a, text, hits, segs, d, stem, voice, rate, cache) if a.engine == "azure" else None
    rp = rate_samples(*(getattr(a, "_rate_src", None) or (text, tts, segs)), a.engine, voice, cache, a)
    if azp and st == "unmeasured" and rp["requests"]:
        # 執行時會先自動量測：量測的請求、字數一起算進要送的（費用與配速也照總數估）
        ms = sum(len(p) for x in rp["samples"] if not x["cached"] for p in az_parts(tts, [], x["_sents"], voice, "+0%"))
        azp["rate_measure"] = {"requests": rp["requests"], "text_chars": rp["send_chars"], "ssml_chars": ms}
        azp["requests"] += rp["requests"]
        azp["send_text_chars"] += rp["send_chars"]
        azp["send_ssml_chars"] += ms
        azp["estimate"] = AZ().estimate(azp["send_text_chars"], azp["send_ssml_chars"])
        azp["free_note"] = AZ().free_quota_note(azp["estimate"], azp["plan"])
        pz = C.AzurePace(azp["plan"])
        azp["min_seconds"] = round(max(0, azp["requests"] - 1) * pz.gap / max(1, pz.jobs))
    ref = rate_ref(meta, voice, rate if st != "unmeasured" else None)
    if st == "unmeasured":
        rtxt = "**未量測**（假設新聲音和原片一樣快）：%s。量測要送 %d 字（%d 組樣本；快取 %d 組不必送）到 %s：`media rate` 或讀音校正的「量測語速」；不量測就執行時會先自動量測" % (
            ri["why"], rp["send_chars"], len(rp["samples"]), rp["cached"], "Azure（依字元數計費）" if a.engine == "azure" else "edge-tts")
    elif st == "override":
        rtxt = "%s（--rate 指定，沒有量測）%s" % (rate, "；量測結果是 %s" % m["rate"] if m else "")
    else:
        rtxt = "%s（量測：原片 %.2f 字／秒、新聲音 +0%% %.2f 字／秒、比例 %.3f；%s）" % (rate, m["orig_cps"], m["new_cps_at_0"], m["ratio"], m["measured_at"])
    if ref:
        rtxt += "；media voice 比對到原片 %s %s%s" % (ref["voice"], ref["rate"], "（差 %+d 個百分點）" % ref["diff"] if ref.get("diff") is not None else "")
    md = ["# media fix 預覽（--dry-run）：%s" % stem, "",
          "> 只寫修正計畫與這份預覽：**沒有合成、沒有連網**。新長：「快取」是快取裡的實際合成（字級時間）；「估計（已量測）」依量測的語速比例估；"
          "「估計（未量測）」假設新聲音和原片一樣快。", "",
          "- 模式：%s；引擎：%s；聲音 %s（%s）" % (a.mode, a.engine, voice, vwhy),
          "- 對齊：**每條字幕起點不動**（新語音從原片這條字幕的語音起點開始；字幕檔沿用原檔；影片不延長、影片串流不重新編碼）",
          "- 引擎語速：%s" % rtxt,
          "- 每條微調：%.2f～%.2f 倍（ffmpeg atempo）；放不下（加速到 %.2f 倍仍超過可用時間）的條目要先改稿或改詞表" % (1 / ALIGN_MAX, ALIGN_MAX, ALIGN_MAX),
          "- 修正計畫：%d 處（%s）→ `%s`" % (len(plan), src_n, os.path.join(d, stem + ".fix.tsv")),
          "- 要送出的字數：%d 字（%d 段）%s" % (nch, len(segs), "；SSML %d 字元（Azure 依字元數計費，計費規則以 Azure 官網為準）" % len(ssml) if ssml else ""),
          "- 放不下：%s" % ("%d 條（%s）" % (len(nf), nofit_text(nf)) if nf else "沒有"),
          "- 和下一條連著唸（新聲音沒有停頓；只看快取裡的段）：%s" % ("%d 條（執行時切在前一條最後一個字之後的能量谷；找不到可靠的切點就和下一條併成一片，並做尾字檢查）" % nj
                                                    if nj else "沒有" if words_of else "還不知道（段還沒合成）"),
          "- 併成一片（和執行同一套判斷，1.2.5）：%s" % ("%d 處（%s）：一起放、只對齊第一條的起點，可用時間算到最後一條" % (
              len(gwhy), "；".join("條目 %s（%s）" % (c, w) for c, w in gwhy)) if gwhy else "沒有"),
          "- 用退路（併片，1.2.5）：%s" % ("%d 處（放不下，和同一句的下一條併成一片才放得下；起點差 ≤ %.2f 秒才併，超過就列為放不下）：%s" % (
              len(fbp), FB_DEV_MAX, fallback_text(slots, fbp)) if fbp else "沒有")]
    if a.engine == "azure" and getattr(a, "_az_breaks", None):
        md.append("- Azure 句中的條目界：%d 處在 SSML 加 `<break time=\"%dms\"/>`（送出的文字不變；合成出來那裡有停頓，才切得開）" % (
            len(a._az_breaks), AZ_CUE_BREAK_MS))
    if wk:
        md.append("- 連著唸、能量谷不明顯又併不起來（1.2.7）：%d 處（%s）：執行時切在谷底；切點聲音還在響、後面接著空白時，尾字檢查會列出。%s" % (
            len(wk), "；".join("條目 %s｜%s（原片 %s%s）" % (w["cue"], w["next"], clock(w["start"]), "；併成一片放不下" if w.get("nofit") else
                                                       "；併成一片會讓條目 %s 起點差 %+.2f 秒，超過 %.2f 秒" % (w["dev_cue"], w["dev"], FB_DEV_MAX) if w.get("dev_cue") else "")
                               for w in wk), TAIL_ADVICE))
    if getattr(a, "_edge_commas", None):
        md.append("- 句中條目界加逗號（edge-tts，1.2.7）：%d 處（%s）：同一句、兩條之間沒有標點，但原片在那裡停了 ≥ %.2f 秒 → 送出的文字在那裡加「，」，"
                  "新聲音停一下才切得開、前一條最後一個字唸得完整；字幕檔不變。這 %d 段的送出文字變了，執行時會重新合成" % (
                      len(a._edge_commas), comma_text(slots, a._edge_commas), EDGE_COMMA_GAP, len(a._smap)))
    xm = getattr(a, "_xm", None)
    if xm is not None and (xm.dub or xm.skip or xm.note):
        md.append("- 沒有漢字的條目（1.2.8）：配音 %d 條%s；沒有配音 %d 條%s%s" % (
            len(xm.dub), "（%s：原片那段有人聲，照字幕原文送出、沒有讀音檢查，執行後列入試聽）" % nonhan_text(xm.dub) if xm.dub else "",
            len(xm.skip), "（%s；新影片在那段時間沒有聲音）" % nonhan_text(xm.skip, why=True) if xm.skip else "", "；⚠️ " + xm.note if xm.note else ""))
    if bg:
        md.append("- ⚠️ 原片有背景聲：C 會把整條音軌換掉（音樂、音效也不見）；建議 `--narration-only`")
    md += nonhan_md(xm)
    md += az_preview_md(a, azp)
    md += ["", "| 條目 | 字數 | 原長（秒） | 可用（秒） | 新長（秒） | 新長來源 | 變速 | 放得下 | 和下一條 | 文字 |", "|---|---|---|---|---|---|---|---|---|---|"]
    rows = []
    for i, (x, t, L, sr_, jn) in enumerate(zip(slots, tm, lens, srcs, joined)):
        pc, PL, mg_ = pof[i]
        nxt_same = i + 1 < len(slots) and pof[i + 1][0] == pc
        md.append("| %s | %d | %.2f | %.2f | %.2f | %s | %.3f | %s | %s | %s |" % (
            (x["cue"] if not mg_ else "%s（片 %s）" % (x["cue"], pc)) + ("（非漢字）" if x.get("nonhan") else ""), speak_n(x["text"]), x["orig"], t["avail"] if mg_ else x["avail"],
            PL if mg_ else L, sr_, t["tempo"],
            "是" if t["fit"] else "**否**（要多 %.2f 秒）" % t["over"],
            ("退路：併片" if i in fdev else "併成一片") if nxt_same else "連著唸" if jn else "停頓" if jn is False else "-",
            x["text"].strip()[:20].replace("|", "｜")))
        rows.append({"cue": x["cue"], "chars": speak_n(x["text"]), "start": round(x["start"], 3), "orig": round(x["orig"], 3), "avail": round(x["avail"], 3),
                     "new": round(L, 3), "new_src": sr_, "tempo": round(t["tempo"], 4), "how": t["how"], "fit": t["fit"], "over": round(t["over"], 3),
                     "quality": x["quality"], "text": x["text"].strip()[:40], "joined_next": jn,
                     "piece": pc, "piece_avail": round(t["avail"], 3), "piece_new": round(PL, 3), "merged_next": nxt_same,
                     "fallback": i in fdev, "start_dev": round(fdev[i], 3) if i in fdev else None, "kind": "latin" if x.get("nonhan") else "han"})
    extra = {"align": "cue", "joined": nj, "ratio": None, "extend": 0.0, "cues": rows, "nofit": nf, "weak_cuts": wk,
             "nonhan": xm.public() if xm is not None else {"dubbed": [], "skipped": [], "note": None},
             "edge_commas": comma_list(slots, getattr(a, "_edge_commas", None) or {}), "edge_comma_segments": len(getattr(a, "_smap", None) or {}),
             "merged": [{"cues": c, "why": w} for c, w in gwhy],
             "fallback": [{"cues": "+".join([slots[g0]["cue"]] + [slots[i]["cue"] for i, _ in dv]), "start": round(slots[g0]["start"], 3),
                           "devs": [{"cue": slots[i]["cue"], "dev": d_} for i, d_ in dv]} for g0, dv in fbp.items()], "fallback_dev_max": FB_DEV_MAX,
             "rate_info": {"value": rate if st != "unmeasured" else None, "status": st, "why": ri["why"],
                           "measured": {k: m[k] for k in ("rate", "ratio", "orig_cps", "new_cps_at_0", "measured_at")} if m else None,
                           "plan": {"send_chars": rp["send_chars"], "samples": len(rp["samples"]), "requests": rp["requests"], "cached": rp["cached"]},
                           "media_voice": ref}}
    how_txt = "每條字幕起點不動、%d 條（放不下 %d%s）、語速 %s" % (len(slots), len(nf), "、用退路 %d 處" % len(fbp) if fbp else "",
                                                       rate if st != "unmeasured" else "未量測（假設和原片一樣快）")
    fix_dry_run_end(a, d, meta, stem, md, ssml, azp, plan, src_n, voice, rate if st != "unmeasured" else None, vwhy, segs, nch, n_cache, extra, how_txt)
    if nf:
        print("NO-FIT（預覽）%d 條放不下：%s" % (len(nf), nofit_text(nf)))
    return 0


def video_fps(meta):
    """影片的影格率（ffprobe r_frame_rate）→ float；匯入時沒記 → 重新 ffprobe"""
    vs = meta.get("_video") or video_stream(meta)
    return vs["fps"] if vs else None


def video_stream(meta):
    info = probe(C.ffmpeg_bin("ffprobe"), meta["media"]["path"])
    for s in info.get("streams", []):
        if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic"):
            from fractions import Fraction
            fr = Fraction(s.get("r_frame_rate") or s.get("avg_frame_rate") or "30/1")
            meta["_video"] = {"fps": float(fr), "fps_str": "%d/%d" % (fr.numerator, fr.denominator), "stream": s}
            meta["_probe"] = info
            return meta["_video"]
    meta["_probe"] = info
    return None


# ── C：合成、自驗、組回 ──

def decode_pcm(ff, path, sr, stream=None):
    import numpy as np
    args = [ff, "-nostdin", "-v", "error", "-i", path] + (["-map", stream] if stream else []) + ["-vn", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"]
    return np.frombuffer(run_ff(args, "解碼 %s" % os.path.basename(path)), dtype="<f4").copy()


def atempo(ff, y, sr, t):
    import numpy as np
    if abs(t - 1.0) < 1e-4:
        return y
    p = subprocess.run([ff, "-nostdin", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-af", "atempo=%.6f" % t,
                        "-f", "f32le", "-"], input=y.astype("<f4").tobytes(), capture_output=True)
    if p.returncode:
        raise C.Bad("atempo 失敗：%s" % p.stderr.decode("utf-8", "replace")[-300:])
    return np.frombuffer(p.stdout, dtype="<f4").copy()


def speech_span(y, sr, top_db=40.0):
    """→ (語音起點樣本, 語音終點樣本)：10 ms 框能量 > 最大值−40 dB"""
    import numpy as np
    hop = max(1, sr // 100)
    n = len(y) // hop
    if n < 3:
        return 0, len(y)
    fr = y[:n * hop].reshape(n, hop)
    db = 10 * np.log10((fr * fr).mean(axis=1) + 1e-12)
    idx = np.where(db > db.max() - top_db)[0]
    if not len(idx):
        return 0, len(y)
    return int(idx[0] * hop), int(min(len(y), (idx[-1] + 1) * hop))


def speech_db(y, sr):
    """語音位準：10 ms 框能量的第 90 百分位（dBFS；同 media import 的 levels.speech_db）"""
    import numpy as np
    hop = max(1, sr // 100)
    n = len(y) // hop
    fr = y[:n * hop].reshape(n, hop)
    return float(np.percentile(10 * np.log10((fr * fr).mean(axis=1) + 1e-10), 90))


def write_pcm16(path, y, sr, ch):
    import numpy as np
    z = (np.clip(y, -1.0, 1.0) * 32767.0).astype("<i2")
    if ch > 1:
        z = np.repeat(z[:, None], ch, axis=1).reshape(-1)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(ch); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(z.tobytes())


def audio_opts(s, pos):
    """原音軌的編碼參數 → 新音軌用的 ffmpeg 選項（編碼器、取樣率、聲道、位元率照原檔）"""
    codec = s.get("codec_name") or "aac"
    enc = AUDIO_ENC.get(codec, codec)
    o = ["-c:a:%d" % pos, enc, "-ar:a:%d" % pos, str(s.get("sample_rate") or 48000), "-ac:a:%d" % pos, str(s.get("channels") or 1)]
    if s.get("bit_rate") and not codec.startswith(("pcm_", "flac", "alac")):
        o += ["-b:a:%d" % pos, str(s["bit_rate"])]
    return o


def chapters_meta(info, shift_at, path):
    """章節依延長量平移 → ffmetadata 檔；沒有章節 → None"""
    ch = info.get("chapters") or []
    if not ch:
        return None
    esc = lambda s: re.sub(r"([=;#\\\n])", r"\\\1", s)
    L = [";FFMETADATA1"]
    for c in ch:
        s, e = float(c["start_time"]), float(c["end_time"])
        L += ["[CHAPTER]", "TIMEBASE=1/1000", "START=%d" % round(shift_at(s) * 1000), "END=%d" % round(shift_at(e) * 1000)]
        for k, v in (c.get("tags") or {}).items():
            L.append("%s=%s" % (esc(k), esc(v)))
    C.write(path, "\n".join(L) + "\n")
    return path


def assemble(a, ff, meta, info, narr, out_path, freezes, ext_total, work):
    """組回：沒有延長 → 影片串流 -c:v copy、只換音軌（其他音軌、字幕軌、章節照搬）；
    有延長 → 影片在凍結點補前一格（setpts 平移＋fps 補格）重新編碼（參數照原片），其他音軌插入靜音平移、章節平移；只有音檔 → 輸出音檔"""
    src = meta["media"]["path"]
    streams = sorted(info.get("streams", []), key=lambda s: s["index"])
    sel = meta["media"]["audio"]["index"]
    sa = next(s for s in streams if s["index"] == sel)
    warns = []
    if not meta["media"]["has_video"]:
        args = [ff, "-nostdin", "-v", "error", "-y", "-i", narr, "-i", src, "-map", "0:a:0", "-map_metadata", "1"] + audio_opts(sa, 0) + [out_path]
        run_ff(args, "輸出音檔")
        return warns
    args = [ff, "-nostdin", "-v", "error", "-y", "-i", src, "-i", narr]
    if not freezes:
        maps, na, apos = [], 0, 0
        for s in streams:
            if s["index"] == sel:
                maps += ["-map", "1:a:0"]; apos = na; na += 1
            else:
                maps += ["-map", "0:%d" % s["index"]]
                na += s.get("codec_type") == "audio"
        args += maps + ["-c", "copy"] + audio_opts(sa, apos) + ["-map_metadata", "0", "-map_chapters", "0",
                                                                "-map_metadata:s:a:%d" % apos, "0:s:%d" % sel]
        if (sa.get("disposition") or {}).get("default"):
            args += ["-disposition:a:%d" % apos, "default"]
        run_ff(args + [out_path], "組回影片（影片串流不重新編碼）")
        return warns
    vs = meta["_video"]
    half = 0.5 / vs["fps"]  # 以半格為界：凍結點那一格（含）以後整體後移，前一格補成延長的畫面
    expr = "+".join("gte(T-STARTT,%.6f)*%.6f" % (tk - half, ek) for tk, ek in freezes)
    v0 = vs["stream"]
    fl = ["[0:%d]setpts='PTS-STARTPTS+(%s)/TB',fps=%s[v]" % (v0["index"], expr, vs["fps_str"])]  # 運算式裡的逗號要用引號包起來
    maps, na, apos, k = ["-map", "[v]"], 0, 0, 0
    for s in streams:
        if s["index"] == v0["index"]:
            continue
        t = s.get("codec_type")
        if s["index"] == sel:
            maps += ["-map", "1:a:0"]; apos = na; na += 1
        elif t == "audio":
            fl.append("[0:%d]asetpts='PTS-STARTPTS+(%s)/TB',aresample=async=1:min_hard_comp=0.01:first_pts=0[a%d]" % (s["index"], expr, k))
            maps += ["-map", "[a%d]" % k]; na += 1; k += 1
        elif t == "video":
            warns.append("第 %d 條影像軌（%s）延長畫面時沒有搬（只處理主影片）" % (s["index"], s.get("codec_name")))
        elif t == "subtitle":
            warns.append("內嵌字幕軌 %d（%s）延長畫面時沒辦法平移，沒有搬；請用輸出的外掛字幕檔" % (s["index"], s.get("codec_name")))
        else:
            warns.append("第 %d 條 %s 軌延長畫面時沒有搬" % (s["index"], t))
    enc = VIDEO_ENC.get(v0.get("codec_name"), v0.get("codec_name"))
    vopt = ["-c:v", enc, "-pix_fmt", v0.get("pix_fmt") or "yuv420p"]
    vopt += ["-b:v", str(v0["bit_rate"])] if v0.get("bit_rate") else ["-crf", "18"]
    if enc == "libx264":
        vopt += ["-preset", "medium"]
    shift_at = lambda t: t + sum(e for tk, e in freezes if t >= tk - 1e-6)
    cm = chapters_meta(info, shift_at, os.path.join(work, "chapters.ffmeta"))
    if cm:
        args += ["-f", "ffmetadata", "-i", cm]
    args += ["-filter_complex", ";".join(fl)] + maps + vopt + ["-c:a", "aac"] + audio_opts(sa, apos)
    args += ["-map_metadata", "0", "-map_chapters", "2" if cm else "-1", "-map_metadata:s:a:%d" % apos, "0:s:%d" % sel]
    run_ff(args + [out_path], "組回影片（延長畫面，影片重新編碼）")
    return warns


def retime_subs(meta, cues, char_new, warp, dur_new, out_path):
    """新字幕：條目切法、文字、樣式照原字幕，只改時間（用字幕格式層寫回原格式）→ 寫出的條數"""
    doc = C.sub_load(meta["subs"]["path"], meta["subs"]["encoding"])
    used, _ = select_cues(doc, set(meta["subs"].get("styles") or []))
    if len(used) != len(cues) or any(u["text"] != c["text"] for u, c in zip(used, cues)):
        raise C.Bad("%s 和匯入時不一樣：重跑 media import" % meta["subs"]["path"])
    new = []
    for c in cues:
        ts = [char_new[p] for p in range(c["char_from"], c["char_to"]) if p < len(char_new) and char_new[p]]
        new.append([ts[0][0], ts[-1][1]] if ts else [warp(c["start"]), warp(c["end"])])
    for k in range(len(new)):
        if k:
            new[k][0] = max(new[k][0], new[k - 1][0])
        if k + 1 < len(new) and cues[k + 1]["start"] - cues[k]["end"] < 0.05 and new[k + 1][0] >= new[k][0]:
            new[k][1] = new[k + 1][0]  # 原字幕條目相接 → 新字幕也相接（逗號停頓時字幕不閃掉）
        new[k][1] = min(max(new[k][1], new[k][0] + 0.01), dur_new)
        new[k][0] = min(new[k][0], dur_new)
    for u, (s, e) in zip(used, new):
        C.sub_set_time(doc, u["cue"], s, e)
    by_id = {id(u["cue"]) for u in used}
    orig = {id(u["cue"]): (u["start"], u["end"]) for u in used}
    newt = {id(u["cue"]): tuple(x) for u, x in zip(used, new)}
    for c in doc.cues:  # 沒有用到的條目（外語行、描邊疊層、畫面標題…）：同時間同文字的跟著用到的那條，其他照時間對應
        if id(c) in by_id:
            continue
        twin = next((newt[id(u["cue"])] for u in used if abs(orig[id(u["cue"])][0] - c.start) < 0.005 and
                     (c.end is None or orig[id(u["cue"])][1] is None or abs(orig[id(u["cue"])][1] - c.end) < 0.005)), None)
        s, e = twin if twin else (warp(c.start), warp(c.end) if c.end is not None else None)
        C.sub_set_time(doc, c, min(s, dur_new), None if e is None else min(e, dur_new))
    if doc.fmt == "lrc":  # 只有時間沒有文字的行（上一行的結束）：對到原本那條的結束，否則照時間對應
        owned = {id(c.tstart) for c in doc.cues}
        ends = sorted((orig[id(u["cue"])][1] or 0.0, newt[id(u["cue"])][1]) for u in used)
        for ps in doc.pieces.values():
            for p in ps:
                if p.kind == "time" and id(p) not in owned:
                    t = C._lrc_sec(p.orig) - doc.offset / 1000.0
                    tn = next((n for o, n in ends if abs(o - t) < 0.006), None)
                    p.raw = C.sub_fmt_time(min(dur_new, tn if tn is not None else warp(t)) + doc.offset / 1000.0, p)
    doc.save(out_path)
    return len(doc.cues)


def fix_c(a, d, meta, text, tts, hits, segs, gap_thr, cues, sl, plan, info, plan_path, voice, rate, vwhy, cache, bg, sa, t0):
    global SYN
    import numpy as np
    stem = meta["stem"]
    mpath = meta["media"]["path"]
    if not os.path.isfile(mpath) or sha256(mpath) != meta["media"]["sha256"]:
        raise C.Bad("%s 不見了或改過了：重跑 media import" % mpath)
    if not os.path.isfile(meta["subs"]["path"]) or sha256(meta["subs"]["path"]) != meta["subs"]["sha256"]:
        raise C.Bad("%s 不見了或改過了：重跑 media import" % meta["subs"]["path"])
    detect = os.path.abspath(a.detect or os.path.join(d, "report", "detect.tsv"))
    if not os.path.isfile(detect):
        raise C.Bad("C 重產後要自驗，找不到 detect 的結果 %s：先對原文稿跑 detect（同 media verify）" % detect)
    C.require_moe(detect, "detect TSV")
    rows = [r for r in C.tsv_rows(detect, C.DETECT_COLS_MIN) if r["page"] == stem]
    conf = getattr(a, "_confirmed", None) or {}
    xm = getattr(a, "_xm", None)
    xm = xm if xm is not None and xm.dub else None
    text0 = a._text0 if xm else text          # 1.2.8：detect 的位置是原文稿的
    for r in rows:
        if int(r["page_pos"]) >= len(text0) or text0[int(r["page_pos"])] != r["char"]:
            raise C.Bad("%s 與目前的 %s.txt 不一致：重跑 detect" % (detect, stem))
        if int(r["page_pos"]) in conf:       # 1.2.3：確認過的地方，自驗的預期讀音＝確認的讀音（詞表讀音的優先序）
            r["lex_reading"] = conf[int(r["page_pos"])]["reading"]
    ff = C.ffmpeg_bin("ffmpeg")
    vs = video_stream(meta) if meta["media"]["has_video"] else None
    if not vs:
        meta["_probe"] = probe(C.ffmpeg_bin("ffprobe"), mpath)
    info_p = meta["_probe"]
    sa_s = next(s for s in info_p["streams"] if s["index"] == meta["media"]["audio"]["index"])
    SR_O = int(sa_s.get("sample_rate") or 48000)
    CH_O = int(sa_s.get("channels") or 1)
    fps = vs["fps"] if vs else None
    work = os.path.join(d, "fix")
    os.makedirs(work, exist_ok=True)
    rules = C.policy_rows(a)
    seg_of = {}
    for k, s in enumerate(segs):
        for p in range(s["a0"], s["b0"]):
            seg_of[p] = k
    sents_all = {n: (at, s_) for n, at, s_ in C.sentences(text)}
    if xm:      # 1.2.8：插了非漢字條目 → 自驗在插入後的稿件上算（位置換過的副本），寫出去的列照原文稿的位置與句子
        sents0 = {n: (at, s_) for n, at, s_ in C.sentences(text0)}
        sents_all = {r["sent"]: (r["char_from"], text[r["char_from"]:r["char_to"]]) for r in sl}
        rows = [dict(r, page_pos=str(xm.xs(int(r["page_pos"]))), _pp0=r["page_pos"], _pos0=r["pos"]) for r in rows]
    if a.engine == "azure":
        # 1～2（Azure）：依段送 SSML（快取鍵＝聲音＋語速＋SSML）→ 只重產有變的段、中斷後接著做；自驗參考音＝同一句、同聲音、phoneme 換讀音
        syn = SYN = AzSynth(cache, a, voice, rate)
        st, au, was, n_new_seg, vrows, judged = az_c_synth_verify(a, text, hits, segs, rows, rules, seg_of, sents_all, syn, voice, rate, plan)
        au_all, cal = au, False
    else:
        syn, st, au, was, n_new_seg, cal, vrows, judged, au_all = edge_c_synth_verify(a, text, tts, segs, rows, rules, seg_of, sents_all, cache, voice, rate)
    if xm:
        for o in vrows:
            at0, s0 = sents0[int(o["sent"])]
            o.update(page_pos=o.pop("_pp0"), pos=o.pop("_pos0"), tts=(s0 if a.engine == "azure" else a._tts0[at0:at0 + len(s0)]))
    return fix_c_rest(a, d, meta, text, tts, hits, segs, cues, sl, plan, info, plan_path, voice, rate, vwhy, cache, bg, sa, t0, stem, mpath, detect,
                      ff, vs, info_p, sa_s, SR_O, CH_O, fps, work, syn, st, au, was, n_new_seg, cal, vrows, judged, au_all, seg_of)


def edge_c_synth_verify(a, text, tts, segs, rows, rules, seg_of, sents_all, cache, voice, rate):
    """edge-tts 的 C 第 1～2 步（1.1.0 起的做法）"""
    global SYN
    # 1. 依段合成（快取鍵＝聲音＋語速＋送出的文字；快取目錄只放 edge-tts）→ 只重產有變的段
    syn = SYN = Synth(cache, a)
    st = [edge_sent(tts[s["a0"]:s["b0"]], s["a0"], getattr(a, "_edge_commas", None) or {})[0] for s in segs]   # 1.2.7：句中條目界的逗號
    was = [os.path.isfile(os.path.join(cache, C.cache_key(voice, rate, x) + ".json")) for x in st]
    try:
        au = syn.get(st, voice, rate)
    except C.EdgeStop as e:
        raise C.Bad("%s\n  C 重配音已停下：%s" % (e, "改用 --rate +0%（或換聲音）再跑" if e.kind == "unsupported"
                                                    else "稍後重跑會接著做（已合成的段在快取裡、不會重產）"))
    miss = [s["seg"] for s, x in zip(segs, st) if x not in au]
    if miss:
        raise C.Bad("第 %s 段合成失敗（edge-tts 服務端或網路）：稍後重跑，已合成的段在快取裡、不會重產" % "、".join(map(str, miss)))
    n_new_seg = sum(not w for w in was)
    # 2. 自驗：對送出的段跑 verify（參考句＝把該字換成各讀音同音字的整段，同一個聲音）
    cal = voice == C.DEFAULT_VOICE and rate == "+0%"
    plans, need = [], []
    for r in rows:
        r["skip"] = C.eligible(r, rules)
        p = int(r["page_pos"])
        if r["skip"] not in (None, "no-ref") or p not in seg_of:
            continue
        k = seg_of[p]
        U = st[k]
        sm_ = seg_smap(a, k)
        up = p - segs[k]["a0"] if sm_ is None else sm_[p - segs[k]["a0"]]     # 1.2.7：送出的文字有加逗號時，位置對到送出的文字
        skip = U[up] if U[up] != text[p] else None
        vs_ = C.variants(U, up, r["char"], skip) if r["char"] in C.REFS and r["skip"] is None else []
        plans.append((r, k, U, up, skip, vs_))
        need += [x for _, _, x in vs_]
    try:
        au2 = syn.get(need, voice, rate)
    except C.EdgeStop as e:
        raise C.Bad("%s\n  C 自驗已停下：稍後重跑會接著做（已合成的段與參考音在快取裡、不會重產）" % e)
    au_all = dict(au); au_all.update(au2)
    feats_, waves_, vrows, judged = {}, {}, [], []
    for r, k, U, up, skip, vs_ in plans:
        at, s_ = sents_all[int(r["sent"])]
        row = dict(r, pos=str(up), applied="1" if skip else "0", lex_char=skip or r["lex_char"])
        v = C.verdict(row, U, au_all, feats_, waves_) if vs_ else None
        sp = int(r["pos"])
        out = dict(r, applied=row["applied"], lex_char=row["lex_char"], tts=tts[at:at + len(s_)], level="C", media="-", media_time="-",
                   media_pos="-", same_dist="-", tts_unit=U, unit_pos=str(up), media_note="C 重產第 %d 段（%s %s）" % (segs[k]["seg"], voice, rate))
        if v is None:
            out.update(pred="-", tier="listen" if r["skip"] == "no-ref" else "fail")
            out["media_note"] += "；沒有參考音" if r["skip"] == "no-ref" else "；" + SYNTH_FAIL
        else:
            out.update({x: v.get(x, "-") for x in C.VERIFY_COLS if x in v})
            if not cal and v["tier"] == "clear":  # 未校準的聲音／語速：clear 降為 unsure（列試聽），只有 exact 照判
                out["tier"] = "unsure"
                out["media_note"] += "；未校準：clear 降為試聽"
        for x in C.VERIFY_COLS:
            out.setdefault(x, "-")
        out["pos"] = str(sp)
        res, exp, _ = C.classify(out, rules)
        out["_res"], out["_exp"] = res, exp
        vrows.append(out)
        judged.append((r, k, U, up, skip, vs_, v, out))
    return syn, st, au, was, n_new_seg, cal, vrows, judged, au_all


def fix_c_rest(a, d, meta, text, tts, hits, segs, cues, sl, plan, info, plan_path, voice, rate, vwhy, cache, bg, sa, t0, stem, mpath, detect,
               ff, vs, info_p, sa_s, SR_O, CH_O, fps, work, syn, st, au, was, n_new_seg, cal, vrows, judged, au_all, seg_of):
    import numpy as np
    vdir = os.path.join(work, "report")
    os.makedirs(vdir, exist_ok=True)
    with open(os.path.join(vdir, "verify.tsv"), "w", encoding="utf-8", newline="") as w:
        cols = C.VERIFY_COLS + MEDIA_COLS
        w.write(C.tsv_line(cols))
        for r in vrows:
            w.write(C.tsv_line([r.get(x, "-") for x in cols]))
    cnt = {x: sum(r["_res"] == x for r in vrows) for x in ("ok", "ok-accept", "wrong", "listen", "fail")}
    # 3. 段音檔：解碼到原取樣率、找語音起訖
    pcm = []
    for k, s in enumerate(segs):
        y = decode_pcm(ff, au[st[k]][0], SR_O)
        on, off = speech_span(y, SR_O)
        pcm.append((y, on, off))
        s["len"] = (off - on) / SR_O
    total0 = float(sa_s.get("duration") or meta["media"]["duration"])
    if a.align == "cue":
        return fix_c_rest_cue(a, d, meta, text, tts, hits, segs, cues, sl, plan, info, plan_path, voice, rate, vwhy, cache, bg, sa, t0, stem,
                              ff, info_p, SR_O, CH_O, work, syn, st, au, was, n_new_seg, cal, vrows, judged, au_all, seg_of, cnt, detect,
                              vdir, pcm, total0, mpath)
    R, g, tm, ext_total = plan_timing(segs, total0, fps)
    tight = [(s, t) for s, t in zip(segs, tm) if t["ext"] > 0]
    if tight and (a.no_extend or a.narration_only):
        print("NO-FIT media fix %s：%d 段放不下（%s；%s）→ 沒有產出" % (
            stem, len(tight), "；".join("第 %d 段（句 %d–%d、條目 %s–%s）要延長 %.2f 秒" % (
                s["seg"], s["sents"][0]["sent"], s["sents"][-1]["sent"], s["sents"][0]["cues"].split(",")[0],
                s["sents"][-1]["cues"].split(",")[-1], t["ext"]) for s, t in tight),
            "--no-extend 不准延長畫面" if a.no_extend else "--narration-only 不改影片，放不下的段不能延長"))
        return 1
    # 4. 排時間、混成新旁白（每段語音起點放在原片該段語音起點；頭尾 5 ms 淡入淡出；整體位準對齊原片語音）
    N = int(round((total0 + ext_total) * SR_O))
    buf = np.zeros(N, dtype=np.float32)
    char_new = [None] * len(text)
    anchors = [(0.0, 0.0)]
    for k, (s, t) in enumerate(zip(segs, tm)):
        y, on, off = pcm[k]
        c0, c1 = max(0, on - int(0.02 * SR_O)), min(len(y), off + int(0.03 * SR_O))
        z = atempo(ff, y[c0:c1], SR_O, t["tempo"])
        nf = min(len(z) // 2, int(FADE * SR_O))
        if nf:
            z[:nf] *= np.linspace(0, 1, nf, dtype=np.float32); z[-nf:] *= np.linspace(1, 0, nf, dtype=np.float32)
        p0 = int(round(t["place"] * SR_O - (on - c0) / t["tempo"]))
        a_, b_ = max(0, p0), min(N, p0 + len(z))
        if b_ > a_:
            buf[a_:b_] += z[a_ - p0:b_ - p0]
        on_s = on / SR_O
        for i, ct in enumerate(char_times(st[k], au[st[k]][1])):
            if ct:
                char_new[s["a0"] + i] = (t["place"] + (ct[0] - on_s) / t["tempo"], t["place"] + (ct[1] - on_s) / t["tempo"])
        t["new_end"] = t["place"] + s["len"] / t["tempo"]
        anchors += [(s["start"], t["place"]), (s["end"], t["new_end"])]
        if t["ext"] > 0:
            anchors += [(t["freeze"], t["freeze"] + t["shift"]), (t["freeze"] + 1e-4, t["freeze"] + t["shift"] + t["ext"])]
    anchors.append((total0, total0 + ext_total))
    warp = warp_fn(anchors)
    gain = (meta.get("levels") or {}).get("speech_db")
    if gain is not None:
        gdb = gain - speech_db(buf, SR_O)  # 同 media import 的定義：整條音軌 10 ms 框能量的第 90 百分位
        buf *= np.float32(10 ** (gdb / 20.0))
    pk = float(np.max(np.abs(buf))) if len(buf) else 0.0
    if pk > 0.89:
        buf *= np.float32(0.89 / pk)
    narr = os.path.join(work, "narration.wav")
    write_pcm16(narr, buf, SR_O, CH_O)
    # 5. 輸出（只新增到 fixed/）
    mext = os.path.splitext(mpath)[1].lower()
    sext = os.path.splitext(meta["subs"]["path"])[1].lower()
    suff = sa + [sext, ".fix-segments.tsv", ".fix-report.md"] + ([".narration.wav"] if a.narration_only else [mext])
    out, s2, final = out_set(a, meta, d, suff)
    stage = Stage(out, s2, final)
    try:
        return fix_c_out(a, d, meta, text, tts, hits, segs, cues, sl, plan, info, plan_path, voice, rate, vwhy, cache, bg, t0, stem, ff, info_p,
                         narr, tm, R, g, ext_total, total0, warp, char_new, st, was, n_new_seg, au, au_all, syn, seg_of, vrows, judged, cnt, cal,
                         detect, vdir, mext, sext, out, s2, final, stage)
    except BaseException:
        stage.abort(); raise


def fix_c_rest_cue(a, d, meta, text, tts, hits, segs, cues, sl, plan, info, plan_path, voice, rate, vwhy, cache, bg, sa, t0, stem,
                   ff, info_p, SR_O, CH_O, work, syn, st, au, was, n_new_seg, cal, vrows, judged, au_all, seg_of, cnt, detect, vdir, pcm, total0, mpath):
    """字幕起點不動（1.2.2）：段音依字級時間戳切成每條字幕一片 → 每片的語音起點放在原片這條字幕的語音起點，
    每片 atempo 1/1.15～1.15（目標是原片這條的語音長度；超過可用時間才再加速）；放不下 → 列出、不產出、exit 1。影片不延長。"""
    import numpy as np
    slots = cue_slots(text, cues, cue_times(d, stem, meta, text, cues, sl), segs, total0)
    old_cut = os.environ.get("TTS_POLYPHONE_TEST_OLD_CUT") == "1"   # 只給測試：重現 1.2.3 的切法與變速（驗尾字檢查抓得到）
    rel_of, units = {}, []      # units：實際放進音軌的每一片 {seg, idx（片裡的條目，slots 的序）, c0, c1, on, off}
    for k, s in enumerate(segs):
        y = pcm[k][0]
        rel_of[k] = rel_orig(char_times(st[k], au[st[k]][1]), seg_smap(a, k))     # 1.2.7：送出的文字有加逗號 → 對回段文字的位置
        ks = [i for i, x in enumerate(slots) if x["seg"] == k]
        est = a.engine == "azure"
        sus = est_suspect_nocut(slots, ks, rel_of[k], s["a0"]) if est and not old_cut else {}     # 1.2.7：字界估計可疑 → 不切
        pl = seg_cut_plan(y, SR_O, rel_of[k], slots, ks, s["a0"], est=est, old=old_cut, nocut=sus)
        for j, cu in enumerate(pl["cuts"]):
            x = slots[ks[j]]
            lost = tail_lost(y, SR_O, cu)
            x["cut"], x["cut_why"], x["tail"] = cu["how"], cu["why"], (("cut", lost) if lost >= 10 * TAIL_LOST else None)
            x["cut_at"] = None if cu["at"] is None else cu["at"] / SR_O
            x["cut_voiced"], x["cut_weak"], x["cut_note"] = cu.get("voiced", 0), cu.get("weak"), cu.get("merge_note")
        if ks:
            slots[ks[-1]].update(cut="seg-end", cut_why="段尾", tail=None, cut_at=None)
        for c0, c1, mem in pl["pieces"]:
            on, off = speech_span(y[c0:c1], SR_O)
            units.append({"seg": k, "idx": [ks[m] for m in mem], "c0": c0, "c1": c1, "on": c0 + on, "off": c0 + off})
    units.sort(key=lambda u: slots[u["idx"][0]]["a"])
    fb = {}
    if not old_cut:     # 1.2.5 併片退路：放不下的片和同一句的下一片併起來（放得下、起點差 ≤ FB_DEV_MAX 才併）
        uof = {i: u for u in units for i in u["idx"]}

        def subs(g):        # 這幾條涵蓋的原片（依序）；併片時片和片之間的停頓（含 SSML 的 break）拿掉，只留 FB_JOIN
            us = []
            for i in g:
                if not us or us[-1] is not uof[i]:
                    us.append(uof[i])
            return us

        def plen(g):
            us = subs(g)
            return sum(u["off"] - u["on"] for u in us) / SR_O + FB_JOIN * (len(us) - 1)

        def ofs(g, i):
            k, cum = slots[i]["seg"], 0.0
            for u in subs(g):
                if u is uof[i]:
                    break
                cum += (u["off"] - u["on"]) / SR_O + FB_JOIN
            t0_ = piece_span(rel_of[k], slots[i]["a"] - segs[k]["a0"], slots[i]["b"] - segs[k]["a0"])[0]
            return cum + (t0_ if t0_ is not None else uof[i]["on"] / SR_O) - uof[i]["on"] / SR_O

        def join(us):       # 併片的音：第一片頭留 20 ms、最後一片尾留 30 ms，中間每片只取語音、片和片之間 FB_JOIN 靜音、接縫 5 ms 淡入淡出
            y, parts, at, shift = pcm[us[0]["seg"]][0], [], 0, {}
            nfd = int(FADE * SR_O)
            for n_, su in enumerate(us):
                a_s = max(su["c0"], su["on"] - int(0.02 * SR_O)) if n_ == 0 else su["on"]
                b_s = min(su["c1"], su["off"] + int(0.03 * SR_O)) if n_ == len(us) - 1 else su["off"]
                z_ = y[a_s:b_s].copy()
                f_ = min(len(z_) // 2, nfd)
                if f_ and n_:
                    z_[:f_] *= np.linspace(0, 1, f_, dtype=np.float32)
                if f_ and n_ < len(us) - 1:
                    z_[-f_:] *= np.linspace(1, 0, f_, dtype=np.float32)
                for i in su["idx"]:
                    shift[i] = (at - a_s) / SR_O     # 段音時間 → 併片音時間
                if n_ == 0:
                    on_z = su["on"] - a_s
                parts.append(z_); at += len(z_)
                if n_ < len(us) - 1:
                    parts.append(np.zeros(int(FB_JOIN * SR_O), dtype=np.float32)); at += int(FB_JOIN * SR_O)
            off_z = at - (b_s - su["off"])
            z = np.concatenate(parts)
            return {"seg": us[0]["seg"], "idx": [i for u in us for i in u["idx"]], "z": z, "c0": 0, "c1": len(z), "on": on_z, "off": off_z, "shift": shift}
        groups, fb, rej = fallback_merge(slots, segs, [u["idx"] for u in units], plen, ofs)
        for g0, (i, dv) in rej.items():
            slots[g0]["fb_rej"] = (slots[i]["cue"], dv)
        if fb:
            nu, p = [], 0
            for g in groups:
                us = []
                while p < len(units) and units[p]["idx"][0] in g:
                    us.append(units[p]); p += 1
                nu.append(us[0] if len(us) == 1 else join(us))
            units = nu
            for g0, dv in fb.items():
                g = next(u["idx"] for u in units if u["idx"][0] == g0)
                for i in g[:-1]:        # 片裡面的切點不用了：這些界不做切點的尾字檢查（片尾的檢查照舊）
                    slots[i].update(cut="fallback", cut_why="退路：放不下，和下一條併成一片（起點差 ≤ %.2f 秒）" % FB_DEV_MAX, tail=None)
                for i in g:
                    slots[i]["fb"] = g0
    gsl = piece_slots(slots, [u["idx"] for u in units])
    tmu = cue_timing(gsl, [(u["off"] - u["on"]) / SR_O for u in units])
    nf = nofit_list(gsl, tmu)
    tm = [None] * len(slots)
    for u, t in zip(units, tmu):
        for i in u["idx"]:
            tm[i] = dict(t, how=t["how"] + ("（%s和條目 %s 併成一片）" % ("退路：" if slots[i].get("fb") is not None else "",
                                                                   "、".join(slots[j]["cue"] for j in u["idx"] if j != i)) if len(u["idx"]) > 1 else ""),
                         piece=slots[u["idx"][0]]["cue"], fallback=slots[i].get("fb") is not None)
    a._slots, a._cue_tm, a._fb = slots, tm, fb
    if nf:
        jwrite(os.path.join(d, stem + ".fix-nofit.json"), {"at": now(), "voice": voice, "rate": rate, "nofit": nf})
        print("NO-FIT media fix %s：%d 條放不下（加速到 %.2f 倍仍超過可用時間；%s）→ 沒有產出。改稿（縮短這幾條）或改詞表後再跑" % (
            stem, len(nf), ALIGN_MAX, nofit_text(nf)))
        return 1
    nfp = os.path.join(d, stem + ".fix-nofit.json")
    if os.path.isfile(nfp):
        os.remove(nfp)
    N = int(round(total0 * SR_O))
    buf = np.zeros(N, dtype=np.float32)
    char_new = [None] * len(text)
    for ui, (u, gx, t) in enumerate(zip(units, gsl, tmu)):
        k = u["seg"]
        y = u["z"] if "z" in u else pcm[k][0]       # 1.2.5：併片退路的片用拼好的音（z；時間＝段音時間＋shift）
        c0, c1, on, off = u["c0"], u["c1"], u["on"], u["off"]
        b0, b1 = max(c0, on - int(0.02 * SR_O)), min(c1, off + int(0.03 * SR_O))
        nf_ = int(FADE * SR_O)
        if old_cut:     # 1.2.3：直接變速、變速後才淡入淡出
            z = atempo(ff, y[b0:b1], SR_O, t["tempo"])
            nf_ = min(len(z) // 2, nf_)
            if nf_:
                z[:nf_] *= np.linspace(0, 1, nf_, dtype=np.float32); z[-nf_:] *= np.linspace(1, 0, nf_, dtype=np.float32)
        else:           # 1.2.4：先淡入淡出（切點處不爆音），尾端補 100 ms 靜音再變速（atempo 吃掉的是補的靜音，不是尾巴的聲音）
            z = y[b0:b1].copy()
            nf_ = min(len(z) // 2, nf_)
            if nf_:
                z[:nf_] *= np.linspace(0, 1, nf_, dtype=np.float32); z[-nf_:] *= np.linspace(1, 0, nf_, dtype=np.float32)
            if t["tempo"] != 1.0:
                z = atempo(ff, np.concatenate([z, np.zeros(int(TEMPO_PAD * SR_O), dtype=np.float32)]), SR_O, t["tempo"])
        exp_end = (off - b0) / SR_O / t["tempo"]        # 變速後，這片最後一個有聲框應該在的位置（相對片頭）
        if t["tempo"] != 1.0 and len(z):
            zs = speech_span(z, SR_O)[1] / SR_O
            if exp_end - zs > TAIL_SHORT and slots[u["idx"][-1]].get("tail") is None:
                slots[u["idx"][-1]]["tail"] = ("short", int(round(1000 * (exp_end - zs))))
        # 1.2.7 尾字檢查（所有切法）：這一片的結尾是切出來的（不是段尾）、切的時候聲音還在響（切點前 30 ms）、切點不是可靠的能量谷
        # （可靠的谷是字和字之間的界；不明顯的谷、停頓裡還有聲音、1.2.3 的切法才算），而且輸出裡這一片後面接著 ≥ TAIL_GAP 的空白
        # → 聽起來最後一個字被截掉（cut）
        xl = slots[u["idx"][-1]]
        if xl.get("tail") is None and (xl.get("cut") in ("pause", "old") or (xl.get("cut") == "valley" and xl.get("cut_weak"))) \
                and xl.get("cut_voiced", 0) >= TAIL_VOICED and ui + 1 < len(units):
            gap_ = gsl[ui + 1]["start"] - (gx["start"] + (off - on) / SR_O / t["tempo"])
            if gap_ >= TAIL_GAP:
                xl["tail"] = ("cut", xl["cut_voiced"])
                xl["tail_why"] = tail_why(xl, gap_)
        p0 = int(round(gx["start"] * SR_O - (on - b0) / t["tempo"]))
        a_, b_ = max(0, p0), min(N, p0 + len(z))
        if b_ > a_:
            buf[a_:b_] += z[a_ - p0:b_ - p0]
        on_s = on / SR_O
        a0 = segs[k]["a0"]
        for j, i in enumerate(u["idx"]):
            x = slots[i]
            sh = (u.get("shift") or {}).get(i, 0.0)
            for p in range(x["a"], x["b"]):
                ct = rel_of[k][p - a0] if 0 <= p - a0 < len(rel_of[k]) else None
                if ct:
                    char_new[p] = (gx["start"] + (ct[0] + sh - on_s) / t["tempo"], gx["start"] + (ct[1] + sh - on_s) / t["tempo"])
            ts_ = [char_new[p] for p in range(x["a"], x["b"]) if char_new[p]]
            st_ = gx["start"] if j == 0 or not ts_ else ts_[0][0]
            en_ = gx["start"] + (off - on) / SR_O / t["tempo"] if j == len(u["idx"]) - 1 or not ts_ else ts_[-1][1]
            tm[i].update(place=st_, new_end=en_, new_len=(en_ - st_) * t["tempo"])
            x["new"] = (en_ - st_) * t["tempo"]
    gain = (meta.get("levels") or {}).get("speech_db")
    if gain is not None:
        gdb = gain - speech_db(buf, SR_O)
        buf *= np.float32(10 ** (gdb / 20.0))
    pk = float(np.max(np.abs(buf))) if len(buf) else 0.0
    if pk > 0.89:
        buf *= np.float32(0.89 / pk)
    narr = os.path.join(work, "narration.wav")
    write_pcm16(narr, buf, SR_O, CH_O)
    mext = os.path.splitext(mpath)[1].lower()
    sext = os.path.splitext(meta["subs"]["path"])[1].lower()
    suff = sa + [sext, ".fix-segments.tsv", ".fix-timing.tsv", ".fix-report.md"] + ([".narration.wav"] if a.narration_only else [mext])
    out, s2, final = out_set(a, meta, d, suff)
    stage = Stage(out, s2, final)
    try:
        return fix_c_out(a, d, meta, text, tts, hits, segs, cues, sl, plan, info, plan_path, voice, rate, vwhy, cache, bg, t0, stem, ff, info_p,
                         narr, tm, 1.0, 1.0, 0.0, total0, None, char_new, st, was, n_new_seg, au, au_all, syn, seg_of, vrows, judged, cnt, cal,
                         detect, vdir, mext, sext, out, s2, final, stage)
    except BaseException:
        stage.abort(); raise


def copy_subs(meta, out_path):
    """cue 對齊：新字幕＝原字幕（條目、文字、時間、格式逐位元組照原檔）→ 條數"""
    shutil_copy(meta["subs"]["path"], out_path)
    return len(C.sub_load(out_path, meta["subs"]["encoding"]).cues)


def fix_c_out(a, d, meta, text, tts, hits, segs, cues, sl, plan, info, plan_path, voice, rate, vwhy, cache, bg, t0, stem, ff, info_p,
              narr, tm, R, g, ext_total, total0, warp, char_new, st, was, n_new_seg, au, au_all, syn, seg_of, vrows, judged, cnt, cal,
              detect, vdir, mext, sext, out, s2, final, stage):
    """C 的輸出（寫在暫存子資料夾，最後才搬進 fixed/）：修正稿、成品、新字幕、成品 L1 抽驗、段落表、報告"""
    paths = stage.tmp
    write_a(paths, a.engine, text, tts, getattr(a, "_ssml", None) if a.engine == "azure" else None, hits, cues, sl, plan, info, plan_path,
            tts_file=tts_with_commas(tts, getattr(a, "_edge_commas", None) or {}))
    freezes = [(t["freeze"], t["ext"]) for t in tm if t["ext"] > 0]
    warns = []
    if a.narration_only:
        shutil_copy(narr, paths[".narration.wav"])
        prod = paths[".narration.wav"]
    else:
        prod = paths[mext]
        warns = assemble(a, ff, meta, info_p, narr, prod, freezes, ext_total, os.path.dirname(narr))
    pinfo = probe(C.ffmpeg_bin("ffprobe"), prod)
    dur_new = float((pinfo.get("format") or {}).get("duration") or (total0 + ext_total))
    cue = a.align == "cue"
    n_sub = copy_subs(meta, paths[sext]) if cue else retime_subs(meta, cues, char_new, warp, dur_new, paths[sext])
    doc2 = C.sub_load(paths[sext], meta["subs"]["encoding"])
    toks = C.tokens(C.lexicon_rows(a))
    bad = [(c.no, x) for c in doc2.cues for _, x in C.found(c.text, toks)]
    # 6. 成品 L1 抽驗：成品是已知聲音 → 每句和送出的段音「同一段音」、每處逐處把關
    apos = sum(1 for s in sorted(info_p["streams"], key=lambda s: s["index"])
               if s.get("codec_type") == "audio" and s["index"] < meta["media"]["audio"]["index"])
    vy = decode_pcm(ff, prod, SR, "0:a:%d" % (0 if (a.narration_only or not meta["media"]["has_video"]) else apos))
    fin = {"sent": 0, "same": 0, "max": 0.0, "pos": 0, "guard": 0, "fail": []}
    ms = {}
    for s_ in sl:
        k = seg_of.get(s_["char_from"])
        ts = [char_new[p] for p in range(s_["char_from"], s_["char_to"]) if char_new[p]]
        if k is None or not ts:
            continue
        sr2 = dict(s_, start=ts[0][0], end=ts[-1][1])
        sm_ = seg_smap(a, k)
        if sm_ is not None:     # 1.2.7：送出的文字有加逗號 → 句子的字範圍對到送出的文字
            a0_ = segs[k]["a0"]
            sr2.update(char_from=a0_ + sm_[s_["char_from"] - a0_], char_to=a0_ + sm_[s_["char_to"] - a0_])
        m = measure(vy, sr2, ("chunk", st[k], segs[k]["a0"]), au, syn)
        fin["sent"] += 1
        if m and m["d"] < SAME:
            fin["same"] += 1
        else:
            fin["fail"].append("句 %d 距離 %.2f" % (s_["sent"], m["d"] if m else 99))
        fin["max"] = max(fin["max"], m["d"] if m else 99.0)
        ms[s_["sent"]] = m
    for r, k, U, up, skip, vs_, v, out_r in judged:
        m = ms.get(int(r["sent"]))
        if v is None or not m or m.get("path") is None:
            continue
        fin["pos"] += 1
        if a.engine == "azure":
            ok, why = az_guard(syn, m, up, v, vs_[0], vs_[1])
        else:
            ok, why = guard(m, dict(r, pos=str(up)), v, au_all, vs_)
        if ok:
            fin["guard"] += 1
        else:
            fin["fail"].append("位置 %s「%s」%s" % (r.get("_pp0", r["page_pos"]), r["char"], why))
    # 7. 段落表、報告
    seg_rows = []
    if cue:
        slots = a._slots
        for k, (s, x, w_) in enumerate(zip(segs, st, was)):
            ks = [(sl_, t) for sl_, t in zip(slots, tm) if sl_["seg"] == k]
            seg_rows.append([s["seg"], "%d-%d" % (s["sents"][0]["sent"], s["sents"][-1]["sent"]),
                             "%s-%s" % (s["sents"][0]["cues"].split(",")[0], s["sents"][-1]["cues"].split(",")[-1]), len(x),
                             "%.3f" % s["start"], "%.3f" % s["end"], "%.3f" % (s["end"] - s["start"]), "%.3f" % s["len"], "-", "字幕對齊（%d 片，見 fix-timing.tsv）" % len(ks),
                             "-", "0.000", "%.3f" % (ks[0][0]["start"] if ks else s["start"]), "%.3f" % (ks[-1][1]["new_end"] if ks else s["end"]), "-",
                             "cache" if w_ else "new", syn.seg_keys[s["seg"] - 1] if a.engine == "azure" else C.cache_key(voice, rate, x), x])
        tsv_write(paths[".fix-timing.tsv"], ["cue", "seg", "chars", "orig_start", "orig_end", "orig_len", "avail", "new_len", "tempo", "how", "place",
                                             "new_end", "quality", "text", "piece", "cut", "cut_at", "tail_check", "fallback", "start_dev", "kind"],
                  [[x["cue"], segs[x["seg"]]["seg"], speak_n(x["text"]), "%.3f" % x["start"], "%.3f" % x["end"], "%.3f" % x["orig"], "%.3f" % x["avail"],
                    "%.3f" % x["new"], "%.4f" % t["tempo"], t["how"], "%.3f" % t["place"], "%.3f" % t["new_end"], x["quality"], x["text"],
                    t.get("piece", x["cue"]), x.get("cut", "-"), "-" if x.get("cut_at") is None else "%.3f" % x["cut_at"], tail_text(x),
                    "併片" if t.get("fallback") else "-", "%+.3f" % (t["place"] - x["start"]) if t.get("fallback") else "-",
                    "latin" if x.get("nonhan") else "han"]     # 1.2.8：latin＝沒有漢字的條目（英文字母、數字；沒有讀音檢查）
                   for x, t in zip(slots, tm)])
    for s, t, x, w_ in ([] if cue else zip(segs, tm, st, was)):
        seg_rows.append([s["seg"], "%d-%d" % (s["sents"][0]["sent"], s["sents"][-1]["sent"]),
                         "%s-%s" % (s["sents"][0]["cues"].split(",")[0], s["sents"][-1]["cues"].split(",")[-1]), len(x),
                         "%.3f" % s["start"], "%.3f" % s["end"], "%.3f" % t["orig"], "%.3f" % s["len"], "%.4f" % t["tempo"], t["how"],
                         "%.3f" % t["avail"], "%.3f" % t["ext"], "%.3f" % t["place"], "%.3f" % t["new_end"],
                         "%.3f" % t["freeze"] if t["ext"] > 0 else "-", "cache" if w_ else "new",
                         syn.seg_keys[s["seg"] - 1] if a.engine == "azure" else C.cache_key(voice, rate, x), x])
    tsv_write(paths[".fix-segments.tsv"], ["seg", "sents", "cues", "chars", "orig_start", "orig_end", "orig_len", "new_len", "tempo", "how",
                                           "avail", "ext", "place", "new_end", "freeze_at", "synth", "cache_key", "text"], seg_rows)
    vm = {"engine": a.engine, "voice": voice, "rate": rate, "cache": cache, "detect": detect, "full": "all", "sample": -1, "seed": 0,
          "status": info["status"], "standard": C.STANDARD, "thresholds": {"exact": C.EXACT, "clear": C.CLEAR, "margin": C.MARGIN},
          "runs": [{"at": now(), "seconds": round(time.time() - t0), "positions": len(vrows), "pool": len(vrows), "synth_new": syn.new,
                    "synth_fail": syn.fail, "judged": len(vrows)}],
          "media_fix": {"version": MEDIA_VERSION, "stem": stem, "import_dir": d, "media": meta["media"]["name"], "subs": meta["subs"]["name"],
                        "level": "C", "counts": {"C": len(vrows)}, "voice": {"voice": voice, "rate": rate, "method": vwhy}, "uncalibrated": not cal,
                    "fix": {"product": prod, "segments": len(segs), "synth_new_segments": n_new_seg},
                        "align": a.align, "rate": {k: v for k, v in (a._rate or {}).items() if k != "measured"} or None}}
    if cue:
        m = (a._rate or {}).get("measured")
        vm["media_fix"]["rate"]["measured"] = {k: m[k] for k in ("rate", "ratio", "measured_at")} if m else None
        vm["media_fix"]["cues"] = {"pieces": len(tm), "tempo_min": round(min(t["tempo"] for t in tm), 4) if tm else None,
                                   "tempo_max": round(max(t["tempo"] for t in tm), 4) if tm else None,
                                   "merged": merged_list(a._slots, tm), "tail_suspect": tail_suspects(a._slots),
                                   "fallback": [m for m in merged_list(a._slots, tm) if m["fallback"]], "fallback_dev_max": FB_DEV_MAX}
        if getattr(a, "_xm", None) is not None:
            vm["media_fix"]["cues"]["nonhan"] = a._xm.public()
    if a.engine == "azure":
        vm["media_fix"]["azure"] = {"region": syn.cred.region if syn.cred else None, "key_source": syn.cred.source if syn.cred else "（全部用快取，沒有讀金鑰）",
                                    "requests": syn.requests, "sent_ssml_chars": syn.sent_chars, "sent_text_chars": syn.sent_text,
                                    "estimate": C.azure_module().estimate(syn.sent_text, syn.sent_chars), "words_estimated": True,
                                    "thresholds_note": AZ_UNCAL}
    jwrite(os.path.join(vdir, "verify-meta.json"), vm)
    try:
        import copy
        b = copy.copy(a)
        b.verify, b.detect, b.out = os.path.join(vdir, "verify.tsv"), detect, vdir
        with open(os.devnull, "w", encoding="utf-8") as dn:
            so, sys.stdout = sys.stdout, dn
            try:
                C.cmd_report(b)
            finally:
                sys.stdout = so
    except Exception as e:  # 報告只是方便試聽；寫不出來不影響成品
        warns.append("自驗報告（report）寫不出來：%s" % e)
    wrong = [r for r in vrows if r["_res"] == "wrong"]
    listen = [r for r in vrows if r["_res"] in ("listen", "fail")]
    a._vm = vm
    md = fix_report(a, meta, stem, s2, voice, rate, vwhy, cal, plan, info, segs, tm, was, R, g, ext_total, total0, dur_new, n_new_seg,
                    vrows, cnt, wrong, listen, fin, bad, n_sub, final, warns, bg, vdir, final[".narration.wav" if a.narration_only else mext])
    C.write(paths[".fix-report.md"], md)
    stage.commit()
    for w_ in warns:
        print("WARN %s" % w_, file=sys.stderr)
    if cue:
        sus, mg = tail_suspects(a._slots), merged_list(a._slots, tm)
        fbl = [m for m in mg if m["fallback"]]
        mg = [m for m in mg if not m["fallback"]]
        xm_ = getattr(a, "_xm", None)
        tline = "每條字幕起點不動 %d 條（變速 %.3f～%.3f）、語速 %s（%s）、沒有延長；尾字檢查：疑似截斷 %d 條%s%s%s" % (
            len(tm), min(t["tempo"] for t in tm), max(t["tempo"] for t in tm), rate, (a._rate or {}).get("why", "-"), len(sus),
            "、併成一片 %d 處" % len(mg) if mg else "", "、用退路 %d 處" % len(fbl) if fbl else "",
            "、沒有漢字的條目配音 %d 條（沒有配音 %d 條）" % (len(xm_.dub), len(xm_.skip)) if xm_ is not None and (xm_.dub or xm_.skip) else "")
    else:
        tline = "整體比例 %.3f%s、%s" % (R, "（整支 atempo %.3f）" % g if g != 1.0 else "", "延長 %.2f 秒" % ext_total if ext_total else "沒有延長")
    print("OK media fix %s --mode c（%s%s %s；%s）：%d 段（新合成 %d、快取 %d）、%s；自驗 %d 處（唸對 %d、接受 %d、唸錯 %d、試聽 %d）%s；"
          "成品 L1 抽驗 同一段音 %d/%d、逐處把關 %d/%d；字幕 %d 條、check %d 命中 → %s（%.0f 秒）" % (
              stem, "Azure " if a.engine == "azure" else "", voice, rate, vwhy, len(segs), n_new_seg, len(segs) - n_new_seg, tline, len(vrows), cnt["ok"], cnt["ok-accept"], len(wrong), len(listen),
              "（未校準：clear 降為試聽）" if not cal else "", fin["same"], fin["sent"], fin["guard"], fin["pos"], n_sub, len(bad), out, time.time() - t0))
    if s2 != stem:
        print("INFO fixed/ 已有同名輸出，這次改用 %s.*（--force 才覆蓋）" % s2)
    if a.engine == "azure":
        az = vm["media_fix"]["azure"]
        print("AZURE 請求 %d 次、送出文字 %d 字（SSML %d 字元）；%s" % (az["requests"], az["sent_text_chars"], az["sent_ssml_chars"],
                                                              C.azure_module().cost_text(az["estimate"])))
    if cue and sus:
        print("WARN 尾字檢查：%d 條疑似被截斷，請試聽：%s" % (len(sus), tail_suspect_text(sus)))
    if cue and mg:
        print("INFO 併成一片（新聲音連著唸、找不到可靠的切點，這幾條一起放、只對齊第一條的起點，可用時間算到最後一條）：%s" % merged_text(mg))
    if cue and fbl:
        print("INFO 用退路 %d 處（放不下，和同一句的下一條併成一片才放得下；第二條以後的起點差都 ≤ %.2f 秒），請試聽起點是否還對得上字幕：%s" % (
            len(fbl), FB_DEV_MAX, merged_text(fbl)))
    if bad:
        for no, x in bad:
            print("BAD 新字幕第 %s 條含替換字詞「%s」" % (no, x))
        return 1
    return 1 if wrong or (cue and sus) else 0


def fix_report(a, meta, stem, s2, voice, rate, vwhy, cal, plan, info, segs, tm, was, R, g, ext_total, total0, dur_new, n_new_seg,
               vrows, cnt, wrong, listen, fin, bad, n_sub, paths, warns, bg, vdir, prod):
    sents = lambda s: "%d–%d" % (s["sents"][0]["sent"], s["sents"][-1]["sent"])
    md = ["# media fix C 報告：%s" % stem, "",
          "- 輸入：`%s`＋`%s`（原檔沒有改）" % (meta["media"]["name"], meta["subs"]["name"]),
          "- 引擎：%s；聲音 **%s %s**（%s）%s" % ("Azure AI Speech（SSML＋phoneme）" if a.engine == "azure" else "edge-tts", voice, rate, vwhy,
                                             "" if cal else "——**未校準**：verify 的門檻只對 edge-tts HsiaoChen +0% 校準過，clear 一律降為試聽、只有 exact 照判"),
          "- 修正計畫：%d 處（%s）；詞表雜湊 `%s`" % (len(plan), "、".join("%s %d" % kv for kv in info["sources"].items()), info["lexicon_sha256"][:16]),
          "- 段落：%d 段（新合成 %d、用快取 %d；快取鍵＝聲音＋語速＋送出的文字）" % (len(segs), n_new_seg, len(segs) - n_new_seg),
          ("- 時間：**每條字幕起點不動**；引擎語速 %s（%s）；沒有延長；原長 %.3f 秒 → 成品 %.3f 秒" % (rate, (a._rate or {}).get("why", "-"), total0, dur_new)
           if a.align == "cue" else
           "- 時間：整體比例 %.3f → %s；延長%s %.3f 秒；原長 %.3f 秒 → 成品 %.3f 秒" % (
              R, "整支 atempo %.3f" % g if g != 1.0 else "不做整體調整", "畫面" if meta["media"]["has_video"] else "", ext_total, total0, dur_new)),
          "- 成品：`%s`%s" % (os.path.basename(prod), "（只有新旁白音軌，背景聲要自己混）" if a.narration_only else "")]
    az = ((getattr(a, "_vm", None) or {}).get("media_fix") or {}).get("azure")
    if az:
        md += ["- Azure：區域 %s、金鑰來源 %s（不顯示）；請求 %d 次、送出文字 %d 字（SSML %d 字元）" % (
                   az["region"] or "-", az["key_source"], az["requests"], az["sent_text_chars"], az["sent_ssml_chars"]),
               "- Azure 費用（估計）：%s" % C.azure_module().cost_text(az["estimate"]),
               "- ⚠️ Azure REST 不回字級時間：段內每個字的時間依音訊能量與標點估計（新字幕的時間、自驗的時間窗都用這個估計）"]
    if bg:
        md.append("- ⚠️ 原片有背景聲：%s" % ("這次只輸出新旁白音軌（--narration-only）" if a.narration_only else "整條音軌換掉了，原片的音樂與音效不見；建議 `--narration-only` 自己混音"))
    for w in warns:
        md.append("- ⚠️ %s" % w)
    if a.align == "cue":
        md += ["", "## 每條字幕的排法（字幕起點不動）", "",
               "新語音從原片這條字幕的語音起點開始（原片的起點：匯入時靜音校正過的時間，校正不到用字幕起點）；每條變速 %.2f～%.2f 倍，"
               "目標是原片這條的語音長度，超過可用時間（到下一條起點前留 150 ms）才再加速。字幕檔沿用原檔，影片沒有延長。" % (1 / ALIGN_MAX, ALIGN_MAX), "",
               "和下一條的切法：停頓＝新聲音在兩條之間有停頓；連著唸＝沒有停頓，切在前一條最後一個字之後的能量谷；併成一片＝找不到可靠的切點，"
               "和下一條一起放。尾字檢查：切點比前一條最後一個字的聲音結束早（截到字）、變速後片尾短了，或切在聲音還在響的地方而後面接著空白"
               "（1.2.7：能量谷不明顯又併不起來的連唸界、停頓裡還有聲音），就列「疑似截斷」。", "",
               "| 條目 | 段 | 原起點 | 原長 | 可用 | 新長 | 變速 | 排法 | 起點依據 | 和下一條的切法 | 尾字檢查 | 合成 |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for x, t in zip(a._slots, tm):
            md.append("| %s | %d | %.2f | %.2f | %.2f | %.2f | %.3f | %s | %s | %s | %s | %s |" % (
                x["cue"] + ("（非漢字）" if x.get("nonhan") else ""), segs[x["seg"]]["seg"], x["start"], x["orig"], x["avail"], x["new"], t["tempo"], t["how"], x["quality"],
                CUT_LABEL.get(x.get("cut"), "-"), "**%s**" % tail_text(x) if x.get("tail") else "沒有問題", "快取" if was[x["seg"]] else "新合成"))
        md += nonhan_md(getattr(a, "_xm", None))
        mg = merged_list(a._slots, tm)
        if mg:      # 1.2.5：併片的條目、原片起點、新起點與差多少
            md += ["", "### 併成一片（%d 處）" % len(mg), "",
                   "這幾條一起放：只有第一條的新語音起點對齊原片，可用時間算到最後一條（下一片起點前 150 ms）。第二條以後跟著第一條唸下去，"
                   "起點和原片不同；差很多時在兩條之間加標點，或改用 edge-tts。", "",
                   "退路＝這幾條切得開，但第一條在自己的可用時間裡放不下，和同一句的下一條併起來才放得下（第二條以後起點差 ≤ %.2f 秒才併，超過就照 NO-FIT）；"
                   "用退路的條目也列在下面的試聽清單。" % FB_DEV_MAX, "",
                   "| 併片 | 原因 | 可用 | 條目 | 原片起點 | 新起點 | 差（秒） |", "|---|---|---|---|---|---|---|"]
            for m in mg:
                for x in m["members"]:
                    md.append("| %s | %s | %s | %s | %s | %s | %s |" % (m["cues"].replace("、", "+"), "**退路：併片**" if m["fallback"] else "切不開",
                                                             "%.2f" % m["avail"] if m["avail"] is not None else "-",
                                                             x["cue"], clock(x["orig_start"]), "-" if x["new_start"] is None else clock(x["new_start"]),
                                                             "-" if x["diff"] is None else "%+.2f" % x["diff"]))
        sus = tail_suspects(a._slots)
        if sus:
            md[md.index("## 每條字幕的排法（字幕起點不動）") + 1:md.index("## 每條字幕的排法（字幕起點不動）") + 1] = [
                "", "> ⚠️ 尾字檢查：%d 條疑似被截斷，請試聽：%s" % (len(sus), tail_suspect_text(sus))]
    else:
        md += ["", "## 段落與排法", "", "| 段 | 句 | 原長 | 新長 | 可用 | 排法 | 速度 | 延長 | 放在 | 合成 |", "|---|---|---|---|---|---|---|---|---|---|"]
        for s, t, w in zip(segs, tm, was):
            md.append("| %d | %s | %.2f | %.2f | %.2f | %s | %.3f | %.2f | %.2f | %s |" % (s["seg"], sents(s), t["orig"], s["len"], t["avail"], t["how"],
                                                                                t["tempo"], t["ext"], t["place"], "快取" if w else "新合成"))
    md += ["", "## 重產後自驗（verify，在送出的段音上）", "",
           "%d 處：唸對 %d、接受讀法 %d、**唸錯 %d**、試聽 %d（unsure／沒有參考音／合成失敗）。報告與試聽檔：`%s`" % (
               len(vrows), cnt["ok"], cnt["ok-accept"], len(wrong), len(listen), vdir), ""]
    fbl = [m for m in merged_list(a._slots, tm) if m["fallback"]] if a.align == "cue" else []
    tsl = tail_suspects(a._slots) if a.align == "cue" else []     # 1.2.7：尾字檢查列出的條目也進試聽清單
    xdl = [x for x in a._slots if x.get("nonhan")] if a.align == "cue" else []     # 1.2.8：配了音的非漢字條目也進試聽清單
    for title, lst in (("唸錯（改詞表後重跑 `media fix --mode c`，只會重產有變的段）", wrong), ("試聽清單", listen)):
        md += ["### %s（%d）" % (title, len(lst) + (len(fbl) + len(tsl) + len(xdl) if lst is listen else 0)), ""]
        if lst:
            md += [C.md_table(["位置", "字", "預期", "判讀", "判定", "句子（送出的）"],
                              [[r["page_pos"], r["char"], r["_exp"], r["pred"], r["tier"], C.mark(r["tts"], int(r["pos"]))] for r in lst]), ""]
        elif not (lst is listen and (fbl or tsl or xdl)):
            md += ["（無）", ""]
        if lst is listen and xdl:
            md += ["沒有漢字的條目（%d 條；照字幕原文送出、沒有讀音檢查，聽唸法對不對，例如數字怎麼唸）：" % len(xdl), ""]
            md += ["- 條目 %s（原片 %s）「%s」" % (x["cue"], clock(x["start"]), x["text"].strip()[:30]) for x in xdl] + [""]
        if lst is listen and tsl:
            md += ["尾字檢查列出的條目（%d 條；聽這條最後一個字是不是完整）：" % len(tsl), ""]
            md += ["- %s" % tail_suspect_text([x], advice=False) for x in tsl] + ([TAIL_ADVICE, ""] if any(x.get("why") for x in tsl) else [""])
        if lst is listen and fbl:     # 1.2.5：用了併片退路的條目（聽第二條以後的起點是否還對得上字幕）
            md += ["用了併片退路的條目（%d 處；聽第二條以後的起點是否還對得上字幕）：" % len(fbl), ""]
            md += ["- %s" % merged_text([m]) for m in fbl] + [""]
    md += ["## 成品 L1 抽驗", "", "成品是已知聲音：每句和送出的段音比「同一段音」（< %.1f）、每處逐處把關（成品在這一處要最接近 verify 判出的讀音）。" % SAME, "",
           "- 同一段音：%d/%d 句（最大距離 %.2f）" % (fin["same"], fin["sent"], fin["max"]),
           "- 逐處把關：%d/%d 處" % (fin["guard"], fin["pos"])]
    md += ["- ⚠️ %s" % x for x in fin["fail"]]
    md += ["", "## 新字幕", "", ("- %d 條：沿用原字幕（條目、文字、時間、格式都和原檔相同）；`check` %d 命中" if a.align == "cue" else
                                 "- %d 條（條目切法、文字、樣式照原字幕，只重算時間）；`check` %d 命中") % (n_sub, len(bad)), "",
           "## 輸出（`%s`）" % os.path.dirname(prod), ""]
    md += ["- `%s`" % os.path.basename(p) for p in paths.values()]
    if s2 != stem:
        md.append("- fixed/ 已有同名輸出：這次改用 `%s.*`（--force 才覆蓋）" % s2)
    return "\n".join(md) + "\n"
