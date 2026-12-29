#!/usr/bin/env python3
"""tts-polyphone 1.2.4：C「每條字幕起點不動」尾字不截斷的驗收

素材：make_tail_fixture.py 的輸出（fx-tail.mp4／.srt、tail-truth.json）。素材先複製到 --tmp，原素材不動。detect 用只有表頭的檔（不自驗，少送參考音）。
連網（edge-tts；要 numpy、librosa）：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 --with librosa python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_tail.py \\
      --fixture <素材目錄> --tmp <暫存目錄> --detect-head <任一份 detect.tsv（只取表頭）> [--skill <版本目錄>] [--table <json>]
做的事（同一個快取：段只合成一次）：
  1. 1.2.3 的切法（TTS_POLYPHONE_TEST_OLD_CUT=1 重現）：尾字檢查列出疑似截斷、WARN、exit 1（修好前抓得到）
  2. 1.2.4：沒有疑似截斷、exit 0；每個切點和真值（每條之間插入「，」的同一段另外合成、MFCC DTW 對回原段音）比對：
     截到前一條 ≤ 30 ms、切進下一條 ≤ 60 ms；輸出音軌每條最後一個有聲框不早於預期（變速、放置沒有截掉尾巴）、起點誤差 ≤ 50 ms
  3. how 標籤照實際的變速；1 字的條目不吃到前後條；沒有漢字的條目（不進稿）那段時間沒有聲音；緊的條目加速且放得下；段界；確認讀音
  4. 加速到 1.15 倍仍放不下 → NO-FIT、沒有產出（不截斷）；--align segment 照舊可以輸出；預覽寫出「和下一條連著唸」
  1.2.7 起：原片有停頓、新稿同一句的界（條目 2｜4 等）送出的文字加「，」、切在停頓；原片連著唸又看不出能量谷的界併成一片（第二條起點差 ≤ 0.30 秒）
  5. 假 Azure（字級時間是估計的）：1.2.4 連著唸的地方併成一片（INFO）、沒有疑似截斷；1.2.5 句中的條目界在 SSML 加 break、切開，
     這個假 Azure 比原片慢：條目 5 用併片退路（條目 6 起點差 ≤ 0.30 秒），條目 7 併片要差約 0.5 秒 → 超過上限、NO-FIT（預覽相同）
"""
import argparse, array, csv, glob, hashlib, importlib.util, json, math, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.4")
sys.path.insert(0, os.path.join(HERE, "..", "azure"))
RESULTS, TABLE = [], {}
VOICE = "zh-TW-HsiaoChenNeural"
K1 = "fake-key-tail-0001"


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def tsv(p):
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader((ln for ln in f if not ln.startswith("#")), delimiter="\t"))


def version_of(skill):
    """skill 目錄的 MEDIA_VERSION → (1, 2, 5)"""
    m = re.search(r'^MEDIA_VERSION = "(\d+)\.(\d+)\.(\d+)"', open(os.path.join(skill, "scripts", "media.py"), encoding="utf-8").read(), re.M)
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def load(skill):
    sys.dont_write_bytecode = True
    sp = importlib.util.spec_from_file_location("tp_core_tail", os.path.join(skill, "scripts", "polyphone.py"))
    C = importlib.util.module_from_spec(sp); sp.loader.exec_module(C)
    sp = importlib.util.spec_from_file_location("tp_media_tail", os.path.join(skill, "scripts", "media.py"))
    M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
    M.C = C
    return C, M


class Runner:
    def __init__(self, skill, home):
        self.py, self.home = os.path.join(skill, "scripts", "polyphone.py"), home

    def __call__(self, *args, env=None, stdin=None):
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        e.pop("TTS_POLYPHONE_TEST_OLD_CUT", None)
        e.update(env or {})
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", self.py] + [str(x) for x in args], capture_output=True, env=e, input=stdin)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def decode(path, sr, stream="0:a:0"):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", stream, "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4").copy()


def fdb(y, sr):
    import numpy as np
    hop = sr // 100
    n = len(y) // hop
    fr = y[:n * hop].reshape(n, hop)
    return 10 * np.log10((fr * fr).mean(axis=1) + 1e-12)


def paused_text(seg_text, offs):
    """段文字在各條目界（offs：段內字位置）插入「，」（那裡已有標點就不插）→ (新文字, 每個界在新文字裡的位置)"""
    out, at, marks = "", 0, []
    for o in offs:
        out += seg_text[at:o]
        if not out or out[-1] not in "，。！？；、":
            out += "，"
        marks.append(len(out))
        at = o
    return out + seg_text[at:], marks


def truth_cuts(C, M, cache_seg, cache_truth, seg_text, offs, home):
    """一段連著唸的段音的每個條目界 → 真正的字界（秒；MFCC DTW）。要多合成一次（插停頓的同一段）"""
    import numpy as np
    k = C.cache_key(VOICE, "+0%", seg_text)
    Y16 = decode(os.path.join(cache_seg, k + ".mp3"), 16000)
    P, _ = paused_text(seg_text, offs)
    os.environ["TTS_POLYPHONE_HOME"] = home
    got, new, fail = C.synth_edge([P], VOICE, "+0%", cache_truth)
    TABLE["truth_synth"] = TABLE.get("truth_synth", 0) + new
    mp3, wP = got[P]
    P16 = decode(mp3, 16000)
    dbP = fdb(P16, 16000); thr = dbP.max() - 35.0
    relP = M.char_times(P, wP)
    # 每個插入的停頓：前一個字的字級迄點附近往後，第一個連續 5 框低於門檻
    pauses, at = [], 0
    _, marks = paused_text(seg_text, offs)
    for mk in marks:
        last = max(p for p in range(0, mk) if relP[p])
        kk = int((relP[last][1] - 0.1) * 100)
        while kk < len(dbP) - 5 and not all(dbP[kk:kk + 5] < thr):
            kk += 1
        j = kk
        while j < len(dbP) and dbP[j] < thr:
            j += 1
        pauses.append((kk, j))
    keep, mk2, prev = [], [], 0
    for kk, j in pauses:
        keep.append(P16[prev * 160:(kk + 2) * 160]); mk2.append(sum(len(x) for x in keep) // 160)
        prev = max(kk + 2, j - 2)
    keep.append(P16[prev * 160:])
    c = M.cost(M.feats(np.concatenate(keep)), M.feats(Y16))
    _, wp = M.dtw(c)
    out = []
    for f in mk2:
        js = wp[wp[:, 0] == min(f, c.shape[0] - 1), 1]
        out.append(float(js.mean()) / 100 if len(js) else None)
    return out


def detect_head(src, dst):
    lines = [ln for ln in open(src, encoding="utf-8").read().splitlines() if ln.startswith(("#", "unit\t"))]
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(("\n".join(lines) + "\n").encode("utf-8"))


def seg_map(fixed, stem):
    """fix-segments.tsv／fix-timing.tsv → 每段 {text, key, rows（條目，段內字位置 off）}"""
    segs = {r["seg"]: {"text": r["text"], "key": r["cache_key"], "rows": []} for r in tsv(os.path.join(fixed, stem + ".fix-segments.tsv"))}
    for r in tsv(os.path.join(fixed, stem + ".fix-timing.tsv")):
        s = segs[r["seg"]]
        s["rows"].append(r)
    for s in segs.values():
        at = 0
        for r in s["rows"]:
            r["_off"] = at
            at += len(r["text"])
    return segs


def out_tail(prod, rows, label, record=True):
    """輸出音軌：每條（單獨一片）最後一個有聲框（這條自己的最大值−40 dB）vs 預期（place＋new_len/tempo）；起點 vs place"""
    y = decode(prod, 16000)
    db = fdb(y, 16000)
    res = []
    for i, r in enumerate(rows):
        if r["piece"] != r["cue"] or (i + 1 < len(rows) and rows[i + 1]["piece"] == r["cue"]):
            continue
        place, nl, tp = float(r["place"]), float(r["new_len"]), float(r["tempo"])
        exp = place + nl / tp
        nxt = float(rows[i + 1]["place"]) if i + 1 < len(rows) else len(db) / 100
        k0, k1 = int(place * 100) - 3, min(len(db), int(nxt * 100) - 1)
        w = db[max(0, k0):k1]
        if not len(w):
            continue
        thr = w.max() - 40.0
        idx = [k for k in range(len(w)) if w[k] >= thr]
        last = (max(0, k0) + idx[-1] + 1) / 100
        first = (max(0, k0) + idx[0]) / 100
        res.append((r["cue"], round(1000 * (last - exp)), round(1000 * (first - place))))
    worst_short = min((d for _, d, _ in res), default=0)
    worst_on = max((abs(o) for _, _, o in res), default=0)
    if not record:
        return res
    rec("%s：輸出音軌每條的最後一個有聲框不早於預期 30 ms 以上（變速、放置沒有截掉尾巴；%d 條，最早 %+d ms）" % (label, len(res), worst_short),
        res and worst_short >= -30, [x for x in res if x[1] < -30])
    rec("%s：每條的新語音起點和放置點差 ≤ 50 ms（最大 %d ms）" % (label, worst_on), res and worst_on <= 50, [x for x in res if abs(x[2]) > 50])
    return res


def how_ok(rows):
    bad = []
    for r in rows:
        t, h = float(r["tempo"]), r["how"]
        if h.startswith("放不下"):
            continue
        want = "加快" if t > 1 + 1e-9 else "放慢" if t < 1 - 1e-9 else "原速"
        if not h.startswith(want):
            bad.append((r["cue"], t, h))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--detect-head", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--table", default="")
    ap.add_argument("--no-azure", action="store_true")
    a = ap.parse_args()
    tmp = os.path.abspath(a.tmp)
    fx = os.path.join(tmp, "fx")
    for x in ("fx", "fx-az", "c-old", "c-new", "c-nofit", "c-seg", "az-old", "az-new", "home", "home-az"):     # 上一輪的輸出（truth-cache 留著，不重送）
        shutil.rmtree(os.path.join(tmp, x), ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    shutil.copytree(a.fixture, fx, ignore=shutil.ignore_patterns(".tts-polyphone", "fixed", ".cache", "fxt-*"))
    truth = json.load(open(os.path.join(fx, "tail-truth.json"), encoding="utf-8"))
    home = os.path.join(tmp, "home")
    os.environ["TTS_POLYPHONE_HOME"] = home
    for k in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION", "TTS_POLYPHONE_TEST_OLD_CUT"):
        os.environ.pop(k, None)
    skill = os.path.abspath(a.skill)
    P = Runner(skill, home)
    C, M = load(skill)
    before = {f: sha(os.path.join(fx, f)) for f in os.listdir(fx) if os.path.isfile(os.path.join(fx, f))}
    mp4 = os.path.join(fx, "fx-tail.mp4")
    rc, out, err = P("media", "import", mp4)
    rec("匯入素材", rc == 0, (out + err)[-200:])
    d = os.path.join(fx, ".tts-polyphone", "media", "fx-tail")
    detect_head(a.detect_head, os.path.join(d, "report", "detect.tsv"))
    cues = tsv(os.path.join(d, "fx-tail.cues.tsv"))
    text = open(os.path.join(d, "fx-tail.txt"), encoding="utf-8").read()
    srt_n = sum(1 for c in truth["cues"])
    rec("沒有漢字的條目（♪ ♪）匯入時不收：條目表 %d 條（字幕 %d 條）、原文稿沒有它" % (len(cues), srt_n),
        len(cues) == srt_n - 1 and "♪" not in text)
    cf = truth["confirmed"]
    pos = text.index(cf["in"]) + cf["in"].index(cf["char"])
    conf = os.path.join(tmp, "confirmed.tsv")
    with open(conf, "w", encoding="utf-8", newline="\n") as f:
        f.write("位置\t字\t讀音\t替換\n%d\t%s\t%s\t%s\n" % (pos, cf["char"], cf["reading"], cf["repl"]))
    base = ["media", "fix", mp4, "--mode", "c", "--rate=+0%", "--voice", VOICE, "--confirmed", conf]
    cache = os.path.join(fx, ".tts-polyphone", "cache")
    # 1. 1.2.3 的切法（重現）
    o_old = os.path.join(tmp, "c-old")
    rc, out, err = P(*base, "--out", o_old, env={"TTS_POLYPHONE_TEST_OLD_CUT": "1"})
    rows_old = tsv(os.path.join(o_old, "fx-tail.fix-timing.tsv")) if os.path.isfile(os.path.join(o_old, "fx-tail.fix-timing.tsv")) else []
    sus_old = [(r["cue"], r["tail_check"]) for r in rows_old if r["tail_check"] != "ok"]
    v127 = version_of(skill) >= (1, 2, 7)
    rec("1.2.3 的切法（重現）：尾字檢查列出疑似截斷（WARN、exit 1）、成品照樣產出", rc == 1 and "WARN 尾字檢查" in out and sus_old
        and os.path.isfile(os.path.join(o_old, "fx-tail.mp4")), (out + err)[-300:] if rc != 1 else sus_old)
    rec("1.2.3 的切法：「原片有停頓、新稿和下一條同一句」的條目（條目 2）（原片前後有停頓、新稿和下一條同一句）被列出", any(c == "2" for c, _ in sus_old), sus_old)
    # 2. 1.2.4
    o_new = os.path.join(tmp, "c-new")
    n0 = len(glob.glob(os.path.join(cache, "*.mp3")))
    rc, out, err = P(*base, "--out", o_new)
    n1 = len(glob.glob(os.path.join(cache, "*.mp3")))
    rows = tsv(os.path.join(o_new, "fx-tail.fix-timing.tsv")) if rc in (0, 1) and os.path.isfile(os.path.join(o_new, "fx-tail.fix-timing.tsv")) else []
    # 1.2.7：送出的文字加了逗號的段會重新合成（其他段同一個快取）
    rec("1.2.4：exit 0、沒有疑似截斷（摘要行寫「疑似截斷 0 條」）、同一個快取（沒有再合成；1.2.7 起只有加了逗號的段重新合成：%d 段）" % (n1 - n0),
        rc == 0 and "疑似截斷 0 條" in out and rows and all(r["tail_check"] == "ok" for r in rows) and (n1 == n0 if not v127 else n1 - n0 >= 1),
        (out + err)[-300:] if rc else out.strip().splitlines()[-1][:200])
    if not rows:
        return finish(a, fx, before)
    rec("fix-timing.tsv 有新欄位 piece、cut、cut_at、tail_check", all(k in rows[0] for k in ("piece", "cut", "cut_at", "tail_check")), list(rows[0])[-4:])
    rec("how 標籤照實際的變速（加快＞1、放慢＜1、原速＝1）", not how_ok(rows), how_ok(rows))
    TABLE["new_rows"] = [{k: r[k] for k in ("cue", "seg", "chars", "orig_start", "orig_len", "avail", "new_len", "tempo", "how", "cut", "cut_at", "tail_check")}
                         for r in rows]
    TABLE["old_rows"] = [{k: r[k] for k in ("cue", "seg", "new_len", "tempo", "how", "cut", "cut_at", "tail_check")} for r in rows_old]
    # 真值：每段連著唸的界
    segs = seg_map(o_new, "fx-tail")
    segs_old = seg_map(o_old, "fx-tail")
    tcache = os.path.join(tmp, "truth-cache")
    cmp_rows = []
    for sk, s in segs.items():
        offs, ix = [], []
        for i, r in enumerate(s["rows"][:-1]):
            if r["cut"] in ("pause",):
                continue
            offs.append(s["rows"][i + 1]["_off"]); ix.append(i)
        if not offs:
            continue
        # 真值用舊切法那一輪的段音（沒加逗號；1.2.6 以前兩輪是同一段音）；新切點只在新舊段音相同時比
        tr = truth_cuts(C, M, cache, tcache, segs_old[sk]["text"], offs, home)
        same_audio = s["text"] == segs_old[sk]["text"]
        for t, i in zip(tr, ix):
            r, ro = s["rows"][i], segs_old[sk]["rows"][i]
            nc = None if r["cut_at"] == "-" or not same_audio else float(r["cut_at"])
            oc = None if ro["cut_at"] == "-" else float(ro["cut_at"])
            cmp_rows.append({"cue": r["cue"], "next": s["rows"][i + 1]["cue"], "last": r["text"].strip()[-1:], "truth": t,
                             "new_cut": nc, "new_how": r["cut"], "new_trunc_ms": None if nc is None or t is None else round(1000 * (t - nc)),
                             "old_cut": oc, "old_trunc_ms": None if oc is None or t is None else round(1000 * (t - oc)), "old_check": ro["tail_check"]})
    TABLE["boundaries"] = cmp_rows
    bo = {r["cue"]: r for r in rows_old}
    TABLE["cue32_like"] = {c: {"old": {k: bo[c][k] for k in ("new_len", "tempo", "how", "tail_check")} if c in bo else None,
                               "new": {k: r[k] for k in ("orig_len", "avail", "new_len", "tempo", "how", "tail_check")}}
                           for c, r in ((r["cue"], r) for r in rows) if c in ("1", "2", "4")}
    for x in cmp_rows:
        print("  界 條目 %s|%s「%s」 真 %s  舊 %s（截 %s ms，檢查 %s）  新 %s %s（截 %s ms）" % (
            x["cue"], x["next"], x["last"], "%.2f" % x["truth"] if x["truth"] else "-", x["old_cut"], x["old_trunc_ms"], x["old_check"],
            x["new_cut"], x["new_how"], x["new_trunc_ms"]), flush=True)
    bad = [x for x in cmp_rows if x["new_trunc_ms"] is not None and (x["new_trunc_ms"] > 30 or x["new_trunc_ms"] < -60)]
    rec("1.2.4：連著唸的每個界都切在真正字界附近（截到前一條 ≤ 30 ms、切進下一條 ≤ 60 ms；%d 個界）" % len(cmp_rows), cmp_rows and not bad, bad)
    if v127:    # 1.2.7：原片連著唸、能量谷不明顯的界併成一片 → 第二條以後的起點和原片差多少
        mg = [(r["cue"], round(float(r["place"]) - float(r["orig_start"]), 3)) for i, r in enumerate(rows) if i and rows[i - 1]["piece"] == r["piece"]]
        TABLE["merged_dev_127"] = mg
        rec("1.2.7：連著唸又看不出能量谷的界併成一片（%s）、第二條的起點和原片差 ≤ 0.30 秒" % "、".join("條目 %s %+.3f 秒" % x for x in mg),
            mg and all(abs(dv) <= 0.30 for _, dv in mg), mg)
    old_bad = [x for x in cmp_rows if (x["old_trunc_ms"] or 0) > 30]
    caught = [x for x in old_bad if x["old_check"] != "ok"]
    if v127:
        # 1.2.7 的尾字檢查另外抓「切在聲音還在響的地方、輸出裡後面接著 ≥ 0.10 秒空白」（聽起來被截；切晚了把下一個字的頭帶進來也算）：
        # 這種不算誤判。用舊切法那一輪的段音與輸出時間判斷
        bo_ = {r["cue"]: r for r in rows_old}
        for x in cmp_rows:
            so = next(s_ for s_ in segs_old.values() if any(r["cue"] == x["cue"] for r in s_["rows"]))
            y = decode(os.path.join(cache, so["key"] + ".mp3"), 48000)
            db_ = fdb(y, 48000)
            k = int(round(x["old_cut"] * 100))
            ro, rn_ = bo_[x["cue"]], bo_[x["next"]]
            x["old_voiced_ms"] = 10 * int((db_[max(0, k - 3):k] > db_.max() - 25).sum())
            x["old_gap"] = round(float(rn_["place"]) - float(ro["new_end"]), 3)
        fp = [x for x in cmp_rows if (x["old_trunc_ms"] or 0) <= 30 and x["old_check"] != "ok" and not (x["old_voiced_ms"] >= 20 and x["old_gap"] >= 0.10)]
        TABLE["detect_voiced_gap"] = [(x["cue"], x["old_trunc_ms"], x["old_voiced_ms"], x["old_gap"], x["old_check"]) for x in cmp_rows]
    else:
        fp = [x for x in cmp_rows if (x["old_trunc_ms"] or 0) <= 30 and x["old_check"] != "ok"]
    TABLE["detect_rate"] = {"old_truncated": len(old_bad), "caught": len(caught), "false_positive": len(fp), "boundaries": len(cmp_rows)}
    rec("尾字檢查（在 1.2.3 的切法上）：截到前一條的界全部抓到（%d/%d）、沒有誤判（%d）" % (len(caught), len(old_bad), len(fp)),
        old_bad and len(caught) == len(old_bad) and not fp, TABLE["detect_rate"])
    out_tail(os.path.join(o_new, "fx-tail.mp4"), rows, "1.2.4")
    TABLE["old_out_tail"] = out_tail(os.path.join(o_old, "fx-tail.mp4"), rows_old, "（對照）1.2.3 的切法", record=False) if rows_old else None
    # 3. 個別情況
    byc = {r["cue"]: r for r in rows}
    small = byc.get("10")
    rec("1 字的條目（好）：自己一片、新長 ≤ 0.6 秒、切點在前後兩條的切點之間（沒有吃到前後條）",
        small and small["piece"] == "10" and 0.05 < float(small["new_len"]) <= 0.6 and float(byc["9"]["cut_at"]) < float(small["cut_at"]), small)
    y = decode(os.path.join(o_new, "fx-tail.mp4"), 16000)
    db = fdb(y, 16000)
    sil = next(c for c in truth["cues"] if c.get("silent"))
    w = db[int((sil["start"] + 0.2) * 100):int((sil["end"] - 0.2) * 100)]
    rec("沒有漢字的條目（不進稿）那段時間，新影片沒有聲音（最大 %.0f dB，整支最大 %.0f dB）" % (w.max(), db.max()), w.max() < db.max() - 40)
    t12 = byc.get("12")
    rec("緊的條目（原片快、後面只停 0.20 秒）：加速（%s）而且放得下" % (t12 and t12["tempo"]), t12 and float(t12["tempo"]) > 1.05 and t12["how"].startswith("加快"), t12)
    rec("段界：條目 11（段尾）和 12 在不同段", byc["11"]["cut"] == "seg-end" and byc["11"]["seg"] != byc["12"]["seg"], (byc["11"]["seg"], byc["12"]["seg"]))
    if v127:    # 1.2.7：送出的文字在條目 2｜4 加了「，」→ 切在停頓
        tt = open(os.path.join(o_new, "fx-tail.tts.txt"), encoding="utf-8").read()
        rec("「原片有停頓、新稿和下一條同一句」的條目（條目 2）：1.2.7 送出的文字在它後面加了「，」、切在停頓（cut＝pause）、沒有疑似截斷",
            byc["2"]["cut"] == "pause" and byc["2"]["tail_check"] == "ok" and (byc["2"]["text"].strip() + "，" + byc["4"]["text"].strip()[:2]) in tt, byc["2"])
    else:
        rec("「原片有停頓、新稿和下一條同一句」的條目（條目 2）：新聲音和下一條連著唸（cut＝valley）、放慢、沒有疑似截斷", byc["2"]["cut"] == "valley" and byc["2"]["tail_check"] == "ok", byc["2"])
    fs = os.path.join(o_new, "fx-tail.fix-sentences.tsv")
    rec("確認的讀音（%s→%s，條目在詞中間切開）：替換稿用了「%s」、那個界沒有截字" % (cf["char"], cf["repl"], cf["repl"]),
        os.path.isfile(fs) and cf["repl"] in open(fs, encoding="utf-8").read() and all(x["new_trunc_ms"] is None or x["new_trunc_ms"] <= 30
                                                                                  for x in cmp_rows if x["cue"] == "14"))
    # 4. NO-FIT、--align segment、預覽
    o_nf = os.path.join(tmp, "c-nofit")
    rc, out, err = P("media", "fix", mp4, "--mode", "c", "--rate=-30%", "--voice", VOICE, "--confirmed", conf, "--out", o_nf)
    rec("加速到 1.15 倍仍放不下（--rate=-30%）：NO-FIT、exit 1、沒有產出（不截斷）", rc == 1 and "NO-FIT media fix" in out and not (os.path.isdir(o_nf) and os.listdir(o_nf)),
        out[-200:])
    o_sg = os.path.join(tmp, "c-seg")
    rc, out, err = P("media", "fix", mp4, "--mode", "c", "--align", "segment", "--rate", "+0%", "--voice", VOICE, "--confirmed", conf, "--out", o_sg)
    rec("--align segment：照舊輸出（段對齊不切片）", rc in (0, 1) and os.path.isfile(os.path.join(o_sg, "fx-tail.mp4")), (out + err)[-200:])
    rc, out, err = P(*base, "--dry-run")
    pj = json.load(open(os.path.join(d, "fx-tail.fix-preview.json"), encoding="utf-8")) if rc == 0 else {}
    jn = {c["cue"]: c.get("joined_next") for c in pj.get("cues", [])}
    md = open(os.path.join(d, "fx-tail.fix-preview.md"), encoding="utf-8").read() if rc == 0 else ""
    if v127:    # 1.2.7：條目 2｜4 加了逗號 → 新聲音在那裡停頓；5、7 仍連著唸（併成一片）；預覽和執行同一套切法
        pv = {c["cue"]: c["piece"].split("+")[0] for c in pj.get("cues", [])}
        rec("預覽（快取已有，1.2.7）：條目 2 加了逗號、和下一條之間是停頓；5、7 連著唸；寫出加逗號的條目界；每條所在的片和執行相同",
            jn.get("2") is False and jn.get("5") is True and jn.get("7") is True and "句中條目界加逗號" in md
            and any(c["prev"] == "2" and c["cue"] == "4" for c in pj.get("edge_commas") or []) and pv == {r["cue"]: r["piece"] for r in rows}, (jn, pv))
    else:
        rec("預覽（快取已有）：寫出和下一條連著唸的條目（條目 2、5、7 是；1 不是）、表有「和下一條」欄",
            jn.get("2") is True and jn.get("5") is True and jn.get("7") is True and jn.get("1") is False and "和下一條" in md and pj.get("joined", 0) >= 3, jn)
    # 5. 假 Azure
    if not a.no_azure:
        azure(a, tmp, fx, conf, skill)
    return finish(a, fx, before)


def azure(a, tmp, fx, conf, skill):
    from fake_azure import FakeAzure
    srv = FakeAzure(K1).start()
    home = os.path.join(tmp, "home-az")
    P = Runner(skill, home)
    env = {"TTS_POLYPHONE_AZURE_ENDPOINT": srv.url, "TTS_POLYPHONE_AZURE_BACKOFF": "0.02", "AZURE_SPEECH_KEY": K1, "AZURE_SPEECH_REGION": "eastasia"}
    try:
        az = os.path.join(tmp, "fx-az")
        shutil.rmtree(az, ignore_errors=True)
        shutil.copytree(fx, az, ignore=shutil.ignore_patterns(".tts-polyphone", "fixed"))
        mp4 = os.path.join(az, "fx-tail.mp4")
        P("media", "import", mp4, env=env)
        d = os.path.join(az, ".tts-polyphone", "media", "fx-tail")
        detect_head(a.detect_head, os.path.join(d, "report", "detect.tsv"))
        base = ["media", "fix", mp4, "--mode", "c", "--engine", "azure", "--rate=+0%", "--voice", VOICE, "--confirmed", conf]
        o1 = os.path.join(tmp, "az-old")
        rc1, out1, err1 = P(*base, "--out", o1, env=dict(env, TTS_POLYPHONE_TEST_OLD_CUT="1"))
        r1 = tsv(os.path.join(o1, "fx-tail.fix-timing.tsv")) if os.path.isfile(os.path.join(o1, "fx-tail.fix-timing.tsv")) else []
        o2 = os.path.join(tmp, "az-new")
        rc2, out2, err2 = P(*base, "--out", o2, env=env)
        r2 = tsv(os.path.join(o2, "fx-tail.fix-timing.tsv")) if os.path.isfile(os.path.join(o2, "fx-tail.fix-timing.tsv")) else []
        TABLE["azure"] = {"old": [(r["cue"], r["cut"], r["tail_check"]) for r in r1], "new": [(r["cue"], r["piece"], r["cut"], r["tail_check"]) for r in r2],
                          "requests": len(srv.synth_requests())}
        v125 = version_of(skill) >= (1, 2, 5)
        if v125:
            # 1.2.5：句中的條目界在 SSML 加 break → 都切得開。這個假 Azure（每字固定 0.2 秒）比原片慢：條目 5、7 在自己的時間裡放不下。
            # 條目 5 和 6 併成一片放得下、條目 6 起點差 ≤ 0.30 秒 → 退路；條目 7 和 8 併起來條目 8 要晚約 0.5 秒 → 超過上限，照 NO-FIT、沒有產出
            nb = sum(len(re.findall(r'<break time="\d+ms"/>', x.get("ssml") or "")) for x in srv.synth_requests())
            nfp = os.path.join(d, "fx-tail.fix-nofit.json")
            nf = json.load(open(nfp, encoding="utf-8"))["nofit"] if rc2 == 1 and os.path.isfile(nfp) else []
            TABLE["azure"]["nofit_125"] = nf
            rej = (nf[0].get("fallback_rejected") or {}) if len(nf) == 1 else {}
            rec("假 Azure 1.2.5：句中的條目界加了 break（%d 處）；條目 7 用退路起點會差 %s 秒、超過 0.30 → NO-FIT、exit 1、沒有產出（不截斷）" % (nb, rej.get("dev")),
                rc2 == 1 and nb and [n["cue"] for n in nf] == ["7"] and rej.get("cue") == "8" and abs(rej.get("dev", 0)) > 0.30
                and "超過 0.30 秒，不用退路" in out2 and not (os.path.isdir(o2) and os.listdir(o2)), (out2 + err2)[-400:])
            rc3, out3, err3 = P(*base, "--dry-run", env=env)
            pj = json.load(open(os.path.join(d, "fx-tail.fix-preview.json"), encoding="utf-8")) if rc3 == 0 else {}
            fbp = pj.get("fallback") or []
            TABLE["azure"]["preview_125"] = {"fallback": fbp, "nofit": pj.get("nofit")}
            rec("假 Azure 1.2.5 預覽（合成後）：條目 5+6 用退路（條目 6 起點差 %s 秒 ≤ 0.30）、條目 7 放不下，和執行相同" % (
                fbp[0]["devs"][0]["dev"] if fbp and fbp[0]["cues"] == "5+6" else "-"),
                rc3 == 0 and any(f["cues"] == "5+6" and all(abs(x["dev"]) <= 0.30 for x in f["devs"]) for f in fbp)
                and [n["cue"] for n in pj.get("nofit") or []] == ["7"] and "用退路（併片" in open(os.path.join(d, "fx-tail.fix-preview.md"), encoding="utf-8").read(),
                (fbp, pj.get("nofit")))
        else:
            rec("假 Azure 1.2.4：exit 0、沒有疑似截斷、連著唸的界併成一片（INFO 列出）", rc2 == 0 and r2 and all(r["tail_check"] == "ok" for r in r2)
                and any(r["cut"] == "merge" for r in r2) and "INFO 併成一片" in out2, (out2 + err2)[-300:] if rc2 else [(r["cue"], r["piece"], r["cut"]) for r in r2])
            rec("假 Azure 1.2.4（併成一片的條目）：每片的起點是第一條的原片起點、how 照實際的變速", r2 and not how_ok(r2)
                and all(abs(float(r["place"]) - float(r["orig_start"])) < 1e-3 for r in r2 if r["piece"] == r["cue"]), how_ok(r2))
        TABLE["azure"]["old_rc"] = rc1
        TABLE["azure"]["old_line"] = next((ln for ln in out1.splitlines() if ln.startswith(("OK media fix", "NO-FIT media fix", "WARN 尾字"))), "")[:300]
        rec("假 Azure 1.2.3 的切法（重現，只記錄）：exit %d（%s）" % (rc1, TABLE["azure"]["old_line"][:60]), rc1 in (0, 1))
    finally:
        srv.stop()


def finish(a, fx, before):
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
