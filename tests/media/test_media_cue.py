#!/usr/bin/env python3
"""tts-polyphone 1.2.2：C 整支重配音「每條字幕起點不動」與語速量測（media rate）的驗收

素材：make_rate_fixture.py 的輸出（已知語速 −4%／+8%／−12% 的自製影片、只有音檔；rate-truth.json）。素材先複製到 --tmp，原素材不動。
detect 的結果：--detect-src 給一份同稿件（make_media_fixture.py 的 fx-base）的 detect.tsv（換掉 unit／page 欄就能用）；
fx-r-m04 用全部的位置，其他只留兩處（少送參考音）。

離線（只要 ffmpeg；不呼叫 TTS）：
  python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_cue.py --fixture <素材目錄> --tmp <暫存目錄> --detect-src <detect.tsv>
    預覽（未量測、表頭與欄位、--align segment 照舊）、media rate --dry-run（字數 ≤ 200、不連網；匯入目錄已有 verify 結果時也能跑）、
    量測結果失效（換聲音、換引擎）、使用者覆寫語速時的預覽與放不下的清單、時間排法的單元測試（變速範圍、放不下）、dry-run 不合成也不連網
連網（edge-tts；要 numpy、librosa）：加 --net，在有臨時套件的環境跑：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 --with librosa python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_cue.py \\
      --fixture <素材目錄> --tmp <暫存目錄> --detect-src <detect.tsv> --net
    量測準確度（已知語速，誤差 ≤ 2 個百分點）、C 的輸出（影片串流逐框相同、長度相同、字幕和原檔逐位元組相同、每條起點誤差 ≤ 50 ms、
    變速在 1/1.15～1.15）、一條字幕好幾句、只有音檔、放不下（exit 1、沒有產出）、覆寫語速、換聲音後重新量測
舊流程照舊：加 --legacy-skill <tts-polyphone-v1.2.1> --legacy-fixture <make_media_fixture.py 的素材>：A 修正稿兩版逐位元組相同（離線）；
    --net 時 C 段對齊（變體 e）1.2.1 預設與 1.2.2 --align segment 的段落表、字幕、成品相同（同一個快取，只合成一次）。--legacy-only 只跑這一段
"""
import argparse, array, glob, hashlib, importlib.util, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.2")
RESULTS = []
TABLE = []
HOP_S = 0.005


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def tsv(p):
    import csv
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader((ln for ln in f if not ln.startswith("#")), delimiter="\t"))


class Runner:
    def __init__(self, skill, home):
        self.py = os.path.join(skill, "scripts", "polyphone.py")
        self.home = home

    def __call__(self, *args, env=None):
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        e.update(env or {})
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", self.py] + [str(x) for x in args], capture_output=True, env=e)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def load_media(skill):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("tts_core_cuetest", os.path.join(skill, "scripts", "polyphone.py"))
    C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)
    spec = importlib.util.spec_from_file_location("tts_media_cuetest", os.path.join(skill, "scripts", "media.py"))
    M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
    M.C = C
    return C, M


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path], capture_output=True).stdout
    return json.loads(out.decode("utf-8", "replace") or "{}")


def framemd5(path):
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:v", "-c", "copy", "-f", "framemd5", "-"], capture_output=True).stdout
    return [ln for ln in out.decode("utf-8", "replace").splitlines() if ln and not ln.startswith("#")]


def db_track(path):
    """媒體檔的音軌 → 每 5 ms 的能量（dBFS）"""
    import math
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-f", "s16le", "-ac", "1", "-ar", "16000", "-"], capture_output=True).stdout
    a = array.array("h"); a.frombytes(raw[:len(raw) // 2 * 2])
    n = int(16000 * HOP_S)
    return [10 * math.log10(sum(x * x for x in a[i:i + n]) / n / 32768.0 ** 2 + 1e-10) for i in range(0, len(a) - n, n)]


def onset(db, t0, t1, thr, quiet=0.06):
    """[t0, t1] 內第一個「前面至少 60 ms 低於門檻」的語音框 → 秒；沒有 → None"""
    k0, k1 = max(0, int(t0 / HOP_S)), min(len(db), int(t1 / HOP_S))
    run = 0
    for k in range(max(0, k0 - int(quiet / HOP_S)), k1):
        if db[k] < thr:
            run += 1
        else:
            if k >= k0 and run * HOP_S >= quiet:
                return k * HOP_S
            run = 0
    return None


def onset_errors(orig, prod, cues):
    """每條字幕：原片與成品各自（同一個方法、各自的門檻＝最大值−35 dB）量到的語音起點 → [(條目, 原, 新, 誤差 ms)]"""
    d0, d1 = db_track(orig), db_track(prod)
    th0, th1 = max(d0) - 35.0, max(d1) - 35.0
    out = []
    for k, c in enumerate(cues, 1):
        o = onset(d0, c["word_start"] - 0.15, c["word_start"] + 0.5, th0)
        n = onset(d1, o - 0.15, o + 0.3, th1) if o is not None else None
        out.append((k, o, n, None if o is None or n is None else round(1000 * (n - o))))
    return out


def write_detect(d, stem, src, full):
    os.makedirs(os.path.join(d, "report"), exist_ok=True)
    lines = open(src, encoding="utf-8").read().splitlines()
    keep = [ln for ln in lines if ln.startswith(("#", "unit\t"))]
    rows = [ln for ln in lines if not ln.startswith(("#", "unit\t"))]
    if not full:
        rows = [ln for ln in rows if ln.split("\t")[4] in ("12", "29")]
    rows = [re.sub(r"^[^\t]*\t[^\t]*\t", "%s\t%s\t" % (stem, stem), ln) for ln in rows]
    with open(os.path.join(d, "report", "detect.tsv"), "wb") as f:
        f.write(("\n".join(keep + rows) + "\n").encode("utf-8"))


def offline(P, C, M, fx, tmp, truth):
    root = os.path.join(fx, ".tts-polyphone", "media")
    cache = os.path.join(fx, ".tts-polyphone", "cache")
    path = lambda s: os.path.join(fx, s + (".m4a" if s == "fx-r-aud" else ".mp4"))
    cb = sorted(glob.glob(os.path.join(cache, "*"))) if os.path.isdir(cache) else []
    d = os.path.join(root, "fx-r-m04")
    # 預覽：未量測
    rc, out, err = P("media", "fix", path("fx-r-m04"), "--mode", "c", "--dry-run")
    pj = json.load(open(os.path.join(d, "fx-r-m04.fix-preview.json"), encoding="utf-8")) if rc == 0 else {}
    md = open(os.path.join(d, "fx-r-m04.fix-preview.md"), encoding="utf-8").read() if rc == 0 else ""
    rec("預覽（未量測）：exit 0、對齊＝cue、語速狀態 unmeasured、每條字幕一列、新長標「估計（未量測）」、寫出量測要送的字數",
        rc == 0 and pj.get("align") == "cue" and pj["rate_info"]["status"] == "unmeasured" and len(pj["cues"]) == len(truth["variants"]["fx-r-m04"]["cues"])
        and all(c["new_src"] == "估計（未量測）" for c in pj["cues"]) and "未量測" in md and "假設新聲音和原片一樣快" in md
        and 0 < pj["rate_info"]["plan"]["send_chars"] <= 200, (out + err)[:200])
    head = next((ln for ln in md.splitlines() if ln.startswith("| 條目 |")), "")
    rec("預覽的表頭：條目、字數、原長、可用、新長、新長來源、變速、放得下", all(x in head for x in ("條目", "字數", "原長", "可用", "新長", "新長來源", "變速", "放得下")), head)
    rec("預覽：一條字幕好幾句也是一列（條目文字含兩個句號）", any(c["text"].count("。") >= 2 for c in pj.get("cues", [])))
    rec("預覽：沒有延長（extend 0）、每條的原起點遞增", pj.get("extend") == 0.0 and all(b["start"] > a["start"] for a, b in zip(pj["cues"], pj["cues"][1:])))
    rc, out, _ = P("media", "fix", path("fx-r-m04"), "--mode", "c", "--dry-run", "--align", "segment")
    md2 = open(os.path.join(d, "fx-r-m04.fix-preview.md"), encoding="utf-8").read()
    rec("--align segment：照 1.2.1 的段對齊預覽（段的表、整體比例、延長）", rc == 0 and "| 段 | 句 |" in md2 and "整體比例" in out and "延長" in out, out[:160])
    # media rate --dry-run
    rc, out, _ = P("media", "rate", path("fx-r-m04"), "--dry-run")
    rp = json.load(open(os.path.join(d, "fx-r-m04.rate-plan.json"), encoding="utf-8")) if rc == 0 else {}
    rec("media rate --dry-run：exit 0、列出要送的字數（≤ 200）與樣本、沒有連網", rc == 0 and "沒有連網" in out and 0 < rp.get("send_chars", 0) <= 200
        and rp.get("samples"), out[:160])
    rc, out, _ = P("media", "rate", path("fx-r-m04"), "--dry-run", "--engine", "azure")
    rp = json.load(open(os.path.join(d, "fx-r-m04.rate-plan.json"), encoding="utf-8")) if rc == 0 else {}
    rec("media rate --dry-run --engine azure：列出 SSML 字元數與預估費用、不讀金鑰", rc == 0 and rp.get("send_ssml_chars", 0) > 0 and rp.get("estimate"), out[:160])
    rc, out, err = P("media", "rate", path("fx-r-p08"), "--dry-run")
    rec("media rate --dry-run：匯入目錄已有 verify 結果時也能跑（修正計畫讀 verify）", rc == 0 and "DRY-RUN media rate" in out, (out + err)[-160:])
    # 量測結果失效（換聲音、換引擎）：用一份同格式的量測結果
    meta = json.load(open(os.path.join(d, "media.json"), encoding="utf-8"))
    fake = {"version": "1.2.2", "measured_at": "2026-01-01T00:00:00+0800", "key": M.rate_key(meta, "edge-tts", "zh-TW-HsiaoChenNeural"),
            "engine": "edge-tts", "voice": "zh-TW-HsiaoChenNeural", "rate": "-4%", "ratio": 0.96, "orig_cps": 3.9, "new_cps_at_0": 4.0,
            "samples": [], "sent": {}, "media_voice": None}
    rp_ = os.path.join(d, "fx-r-m04.rate.json")
    had = open(rp_, "rb").read() if os.path.isfile(rp_) else None
    with open(rp_, "w", encoding="utf-8") as f:
        json.dump(fake, f, ensure_ascii=False)
    rc, out, _ = P("media", "fix", path("fx-r-m04"), "--mode", "c", "--dry-run")
    pj = json.load(open(os.path.join(d, "fx-r-m04.fix-preview.json"), encoding="utf-8"))
    rec("有量測結果：預覽用量測的語速（-4%）、新長標「估計（已量測）」", pj["rate_info"]["status"] == "measured" and pj["rate"] == "-4%"
        and all(c["new_src"] in ("估計（已量測）", "快取") for c in pj["cues"]), out[:160])
    rc, out, _ = P("media", "fix", path("fx-r-m04"), "--mode", "c", "--dry-run", "--voice", "zh-TW-HsiaoYuNeural")
    pj = json.load(open(os.path.join(d, "fx-r-m04.fix-preview.json"), encoding="utf-8"))
    rec("換聲音：量測結果失效（unmeasured，寫明是換了聲音）", pj["rate_info"]["status"] == "unmeasured" and "換了聲音" in pj["rate_info"]["why"], pj["rate_info"]["why"])
    rc, out, _ = P("media", "fix", path("fx-r-m04"), "--mode", "c", "--dry-run", "--engine", "azure")
    pj = json.load(open(os.path.join(d, "fx-r-m04.fix-preview.json"), encoding="utf-8"))
    rec("換引擎（Azure）：量測結果失效", pj["rate_info"]["status"] == "unmeasured" and "換了聲音或引擎" in pj["rate_info"]["why"], pj["rate_info"]["why"])
    # 覆寫語速：不量測；+8% 的原片用 -12%（新聲音比原片長很多）→ 預覽列出放不下
    dp = os.path.join(root, "fx-r-p08")
    mp = json.load(open(os.path.join(dp, "media.json"), encoding="utf-8"))
    with open(os.path.join(dp, "fx-r-p08.rate.json"), "w", encoding="utf-8") as f:
        json.dump(dict(fake, key=M.rate_key(mp, "edge-tts", "zh-TW-HsiaoChenNeural"), rate="+8%", ratio=1.08), f, ensure_ascii=False)
    rc, out, _ = P("media", "fix", path("fx-r-p08"), "--mode", "c", "--dry-run", "--rate=-12%")
    pj = json.load(open(os.path.join(dp, "fx-r-p08.fix-preview.json"), encoding="utf-8"))
    v125 = tuple(int(x) for x in M.MEDIA_VERSION.split(".")) >= (1, 2, 5)
    if not v125:
        rec("覆寫語速（--rate=-12%）：狀態 override、用 -12%、預覽列出放不下的條目（條目編號、文字、要多幾秒）",
            pj["rate_info"]["status"] == "override" and pj["rate"] == "-12%" and pj["nofit"] and all(n["over"] > 0 and n["text"] for n in pj["nofit"])
            and "NO-FIT（預覽）" in out, out[-200:])
    else:   # 1.2.5：放不下的條目若和同一句的下一條併成一片放得下、起點差 ≤ 0.30 秒 → 預覽寫「用退路」；放得下的就不在放不下的清單裡
        fbs = pj.get("fallback") or []
        rec("覆寫語速（--rate=-12%）：狀態 override、用 -12%、預覽列出放不下的條目，或用併片退路的條目（起點差 ≤ 0.30 秒；1.2.5）",
            pj["rate_info"]["status"] == "override" and pj["rate"] == "-12%" and (pj["nofit"] or fbs)
            and all(n["over"] > 0 and n["text"] for n in pj["nofit"]) and all(abs(x["dev"]) <= 0.30 for f in fbs for x in f["devs"])
            and ("NO-FIT（預覽）" in out or "用退路" in out), (pj["nofit"], fbs))
        rc, out, _ = P("media", "fix", path("fx-r-p08"), "--mode", "c", "--dry-run", "--rate=-30%")
        pj = json.load(open(os.path.join(dp, "fx-r-p08.fix-preview.json"), encoding="utf-8"))
        rec("覆寫語速（--rate=-30%，1.2.5）：退路也放不下 → 預覽列出放不下的條目（條目編號、文字、要多幾秒）",
            pj["rate"] == "-30%" and pj["nofit"] and all(n["over"] > 0 and n["text"] for n in pj["nofit"]) and "NO-FIT（預覽）" in out, out[-200:])
    os.remove(os.path.join(dp, "fx-r-p08.rate.json"))
    if had is None:
        os.remove(rp_)
    else:
        open(rp_, "wb").write(had)
    # 時間排法的單元測試
    sl = [{"start": 0.0, "orig": 2.0, "avail": 3.0}, {"start": 3.15, "orig": 2.0, "avail": 2.05}, {"start": 6.0, "orig": 2.0, "avail": 2.1},
          {"start": 9.0, "orig": 2.0, "avail": 5.0}, {"start": 15.0, "orig": 2.0, "avail": 3.0}]
    tm = M.cue_timing(sl, [2.6, 2.3, 2.6, 1.2, 2.01])
    rec("時間排法：每條變速在 1/1.15～1.15；目標是原長（長 → 加快、短很多 → 最多放慢到 1/1.15、其餘補靜音）；差不到 1% 不變速",
        all(1 / 1.15 - 1e-9 <= t["tempo"] <= 1.15 + 1e-9 for t in tm) and abs(tm[0]["tempo"] - 1.15) < 1e-9 and tm[0]["fit"]
        and abs(tm[1]["tempo"] - 1.15) < 1e-6 and tm[1]["fit"] and abs(tm[3]["tempo"] - 1 / 1.15) < 1e-9 and tm[4]["tempo"] == 1.0,
        [(round(t["tempo"], 3), t["how"]) for t in tm])
    rec("時間排法：加速到 1.15 倍仍超過可用時間 → 放不下（要多幾秒）", not tm[2]["fit"] and abs(tm[2]["over"] - (2.6 / 1.15 - 2.1)) < 1e-9, tm[2])
    ca = sorted(glob.glob(os.path.join(cache, "*"))) if os.path.isdir(cache) else []
    rec("預覽與 media rate --dry-run 都沒有合成（快取沒變）、fixed/ 沒有產生", cb == ca and not os.path.isdir(os.path.join(fx, "fixed")))


def check_c(fx, stem, out_dir, truth, out, err, rc, label, ext):
    prod = os.path.join(out_dir, stem + ext)
    src = os.path.join(fx, stem + ext)
    ok = rc == 0 and os.path.isfile(prod)
    rec("%s：exit 0、有成品" % label, ok, (out + err)[-300:] if not ok else out.strip().splitlines()[-1][:220])
    if not ok:
        return
    d0, d1 = float(probe(src)["format"]["duration"]), float(probe(prod)["format"]["duration"])
    if ext == ".mp4":
        f0, f1 = framemd5(src), framemd5(prod)
        rec("%s：影片串流逐框相同（framemd5 %d 框）、長度相同（差 ≤ 1 框）" % (label, len(f1)), f0 == f1 and abs(d1 - d0) <= 1 / 30.0 + 1e-6,
            "%.3f／%.3f 秒" % (d0, d1))
    else:
        pi = probe(prod)
        rec("%s：輸出同格式音檔（沒有影像軌）、長度相同（差 ≤ 50 ms）" % label, not any(s["codec_type"] == "video" for s in pi["streams"])
            and abs(d1 - d0) <= 0.05, "%.3f／%.3f 秒" % (d0, d1))
    rec("%s：輸出字幕和原字幕逐位元組相同（條目、文字、時間）" % label, sha(os.path.join(out_dir, stem + ".srt")) == sha(os.path.join(fx, stem + ".srt")))
    tim = tsv(os.path.join(out_dir, stem + ".fix-timing.tsv"))
    sp = [float(r["tempo"]) for r in tim]
    rec("%s：每條變速在 1/1.15～1.15（%.3f～%.3f）、沒有延長" % (label, min(sp), max(sp)), all(1 / 1.15 - 1e-6 <= x <= 1.15 + 1e-6 for x in sp)
        and all(float(r["ext"]) == 0 for r in tsv(os.path.join(out_dir, stem + ".fix-segments.tsv"))))
    errs = onset_errors(src, prod, truth["variants"][stem]["cues"])
    worst = max((abs(e) for _, _, _, e in errs if e is not None), default=None)
    rec("%s：每條字幕的新語音起點和原片的語音起點差 ≤ 50 ms（%d 條，最大 %s ms）" % (label, len(errs), worst),
        worst is not None and worst <= 50 and all(e is not None for *_, e in errs), errs)
    multi = [k for k, c in enumerate(truth["variants"][stem]["cues"], 1) if c["text"].count("。") >= 2]
    rec("%s：一條字幕好幾句的條目（%s）也照起點放、誤差 ≤ 50 ms" % (label, multi),
        multi and all(e is not None and abs(e) <= 50 for k, _, _, e in errs if k in multi))
    TABLE.append((label, errs, min(sp), max(sp)))


def online(P, fx, tmp, truth):
    root = os.path.join(fx, ".tts-polyphone", "media")
    path = lambda s: os.path.join(fx, s + (".m4a" if s == "fx-r-aud" else ".mp4"))
    # 量測準確度
    acc = {}
    for stem in ("fx-r-m04", "fx-r-p08", "fx-r-m12"):
        rc, out, err = P("media", "rate", path(stem))
        j = json.load(open(os.path.join(root, stem, stem + ".rate.json"), encoding="utf-8")) if rc == 0 else {}
        known = int(truth["variants"][stem]["rate"].rstrip("%"))
        got = int(j["rate"].rstrip("%")) if j else None
        acc[stem] = (known, got, j.get("raw_percent"), j.get("ratio"), sum(x["chars"] for x in j.get("samples", [])))
        rec("量測準確度 %s：已知 %+d%%，量到 %s（原始 %s%%）、誤差 ≤ 2 個百分點" % (stem, known, j.get("rate"), j.get("raw_percent")),
            rc == 0 and got is not None and abs(got - known) <= 2, (out + err)[-200:])
    TABLE.append(("accuracy", acc))
    # C：-4%（全部位置自驗）、+8%、-12%：已有量測結果（上一步）
    for stem in ("fx-r-m04", "fx-r-p08", "fx-r-m12"):
        o = os.path.join(tmp, "c-" + stem)
        rc, out, err = P("media", "fix", path(stem), "--mode", "c", "--out", o)
        check_c(fx, stem, o, truth, out, err, rc, "C %s（量測 %s）" % (stem, acc[stem][1]), ".mp4")
    # 只有音檔：沒有量測結果 → 執行時自動量測
    o = os.path.join(tmp, "c-aud")
    rc, out, err = P("media", "fix", path("fx-r-aud"), "--mode", "c", "--out", o)
    rec("只有音檔：沒有量測結果時，執行前先自動量測（印 RATE …自動量測）", "自動量測" in out, out[:200])
    check_c(fx, "fx-r-aud", o, truth, out, err, rc, "C 只有音檔", ".m4a")
    # 放不下：+8% 的原片用 --rate=-25%（覆寫、不量測）
    o = os.path.join(tmp, "c-nofit")
    rc, out, err = P("media", "fix", path("fx-r-p08"), "--mode", "c", "--rate=-25%", "--out", o)
    nfp = os.path.join(root, "fx-r-p08", "fx-r-p08.fix-nofit.json")
    nf = json.load(open(nfp, encoding="utf-8")) if os.path.isfile(nfp) else {}
    rec("放不下（覆寫 --rate=-25%）：exit 1、列出條目編號／文字前 20 字／要多幾秒、沒有產出", rc == 1 and "NO-FIT media fix" in out and "條目" in out
        and "要多" in out and not (os.path.isdir(o) and os.listdir(o)) and nf.get("nofit"), out[:300])
    rec("覆寫語速：沒有量測（沒有印 RATE）、用 -25%", "RATE " not in out and nf.get("rate") == "-25%")
    # 換聲音：HsiaoYu 的量測（新的量測結果），之後 HsiaoChen 的預覽說量測失效
    rc, out, err = P("media", "rate", path("fx-r-m04"), "--voice", "zh-TW-HsiaoYuNeural")
    j = json.load(open(os.path.join(root, "fx-r-m04", "fx-r-m04.rate.json"), encoding="utf-8"))
    rec("換聲音（HsiaoYu）重新量測：量測結果改成 HsiaoYu 的", rc == 0 and j["voice"] == "zh-TW-HsiaoYuNeural", (out + err)[-200:])
    TABLE.append(("hsiaoyu", j.get("rate"), j.get("ratio")))
    rc, out, err = P("media", "fix", path("fx-r-m04"), "--mode", "c", "--dry-run")
    pj = json.load(open(os.path.join(root, "fx-r-m04", "fx-r-m04.fix-preview.json"), encoding="utf-8"))
    rec("換回 HsiaoChen：HsiaoYu 的量測結果不能用（unmeasured）", pj["rate_info"]["status"] == "unmeasured", pj["rate_info"]["why"])
    rc, out, err = P("media", "fix", path("fx-r-m04"), "--mode", "c", "--dry-run", "--voice", "zh-TW-HsiaoYuNeural")
    pj = json.load(open(os.path.join(root, "fx-r-m04", "fx-r-m04.fix-preview.json"), encoding="utf-8"))
    rec("HsiaoYu 的預覽：用 HsiaoYu 的量測結果（已量測）", pj["rate_info"]["status"] == "measured" and pj["voice"] == "zh-TW-HsiaoYuNeural")


def legacy(P, a, tmp, net):
    """舊流程照舊（已驗收的行為不回歸）：同一份素材、同一個快取——A 修正稿 1.2.1 與 1.2.2 逐位元組相同；
    （--net）C 段對齊：1.2.1 預設 與 1.2.2 --align segment 的成品（影片逐框、音軌）、字幕、段落表相同"""
    lfx = os.path.join(tmp, "legacy")
    shutil.rmtree(lfx, ignore_errors=True)
    os.makedirs(lfx)
    for f in ("fx-base.mp4", "fx-base.srt", "fx-e.mp4", "fx-e.srt"):
        shutil.copy2(os.path.join(a.legacy_fixture, f), lfx)
    P0 = Runner(os.path.abspath(a.legacy_skill), P.home)
    for stem in ("fx-base", "fx-e"):
        P("media", "import", os.path.join(lfx, stem + ".mp4"))
        write_detect(os.path.join(lfx, ".tts-polyphone", "media", stem), stem, a.detect_src, False)
    same = []
    for k, R in (("121", P0), ("122", P)):
        o = os.path.join(tmp, "legacy-a-" + k)
        rc, out, err = R("media", "fix", os.path.join(lfx, "fx-base.mp4"), "--mode", "a", "--verify", "none", "--out", o)
        same.append((rc, {f: sha(os.path.join(o, f)) for f in ("fx-base.tts.txt", "fx-base.fix-cues.tsv", "fx-base.fix-sentences.tsv")} if rc == 0 else None))
    rec("A 修正稿：1.2.1 與 1.2.2 的替換稿、條目對照、改過的句子逐位元組相同", same[0][0] == same[1][0] == 0 and same[0][1] == same[1][1])
    if not net:
        return
    cache = os.path.join(tmp, "legacy-cache")
    ve = ["--voice", "zh-TW-HsiaoChenNeural", "--rate", "+0%", "--cache", cache]
    outs = {}
    for k, R, extra in (("121", P0, []), ("122", P, ["--align", "segment"])):
        o = os.path.join(tmp, "legacy-c-" + k)
        rc, out, err = R("media", "fix", os.path.join(lfx, "fx-e.mp4"), "--mode", "c", *extra, "--out", o, *ve)
        outs[k] = (rc, o, out + err)
    ok = all(outs[k][0] == 0 for k in outs)
    rec("C 段對齊：1.2.1（預設）與 1.2.2（--align segment）都 exit 0", ok, [x[2][-200:] for x in outs.values() if x[0]])
    if not ok:
        return
    o1, o2 = outs["121"][1], outs["122"][1]
    strip = lambda rows: [{k: v for k, v in r.items() if k != "synth"} for r in rows]
    s1, s2 = tsv(os.path.join(o1, "fx-e.fix-segments.tsv")), tsv(os.path.join(o2, "fx-e.fix-segments.tsv"))
    amd5 = lambda p: subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-map", "0:a", "-f", "md5", "-"], capture_output=True).stdout.strip()
    rec("C 段對齊（變體 e：借空檔、單段加速、延長畫面）：1.2.2 --align segment 的段落表（排法、速度、延長、放置點）和 1.2.1 相同",
        strip(s1) == strip(s2) and any(float(r["ext"]) > 0 for r in s2), [(r["how"], r["tempo"], r["ext"]) for r in s2])
    rec("C 段對齊：新字幕（重算的時間）和 1.2.1 逐位元組相同", sha(os.path.join(o1, "fx-e.srt")) == sha(os.path.join(o2, "fx-e.srt")))
    rec("C 段對齊：成品影片逐框相同、音軌相同", framemd5(os.path.join(o1, "fx-e.mp4")) == framemd5(os.path.join(o2, "fx-e.mp4"))
        and amd5(os.path.join(o1, "fx-e.mp4")) == amd5(os.path.join(o2, "fx-e.mp4")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--detect-src", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--net", action="store_true")
    ap.add_argument("--table", default="", help="把量測表寫成 JSON（回報用）")
    ap.add_argument("--legacy-skill", default="", help="舊版 skill（例 tts-polyphone-v1.2.1）：比對 A 與段對齊的 C 和舊版相同")
    ap.add_argument("--legacy-fixture", default="", help="make_media_fixture.py 的素材（fx-base、fx-e）；和 --legacy-skill 一起給")
    ap.add_argument("--legacy-only", action="store_true", help="只跑舊流程照舊這一段（少送 edge-tts）")
    a = ap.parse_args()
    tmp = os.path.abspath(a.tmp)
    fx = os.path.join(tmp, "fx")
    shutil.rmtree(fx, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    shutil.copytree(a.fixture, fx, ignore=shutil.ignore_patterns(".tts-polyphone", "fixed"))
    truth = json.load(open(os.path.join(fx, "rate-truth.json"), encoding="utf-8"))
    home = os.path.join(tmp, "home")
    os.environ["TTS_POLYPHONE_HOME"] = home
    for k in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"):
        os.environ.pop(k, None)
    P = Runner(os.path.abspath(a.skill), home)
    C, M = load_media(os.path.abspath(a.skill))
    before = {f: sha(os.path.join(fx, f)) for f in os.listdir(fx) if os.path.isfile(os.path.join(fx, f))}
    if not a.legacy_only:
        for stem in ("fx-r-m04", "fx-r-p08", "fx-r-m12", "fx-r-aud"):
            ext = ".m4a" if stem == "fx-r-aud" else ".mp4"
            rc, out, err = P("media", "import", os.path.join(fx, stem + ext))
            if rc:
                rec("匯入 %s" % stem, False, (out + err)[-200:])
            write_detect(os.path.join(fx, ".tts-polyphone", "media", stem), stem, a.detect_src, stem == "fx-r-m04")
        rc, out, err = P("media", "verify", os.path.join(fx, "fx-r-p08.mp4"), "--level", "L3")   # 有 verify 結果的匯入（修正計畫會讀它）：量測與預覽也要能跑
        rec("fx-r-p08 先跑 media verify --level L3（不呼叫 TTS）", rc == 0, (out + err)[-160:])
        offline(P, C, M, fx, tmp, truth)
        if a.net:
            online(P, fx, tmp, truth)
    if a.legacy_skill and a.legacy_fixture:
        legacy(P, a, tmp, a.net)
    after = {f: sha(os.path.join(fx, f)) for f in before}
    rec("原影片、原字幕逐位元組不變", before == after)
    if a.table:
        with open(a.table, "w", encoding="utf-8") as f:
            json.dump(TABLE, f, ensure_ascii=False, indent=1)
    bad = [n for n, ok in RESULTS if not ok]
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if not bad else "FAIL", len(RESULTS), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
