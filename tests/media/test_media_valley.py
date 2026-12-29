#!/usr/bin/env python3
"""tts-polyphone 1.2.7：C「每條字幕起點不動」cue 32 型（前一條句末沒有標點、中間夾一條沒有漢字的條目、新稿連著唸）不再截掉最後一個字

素材：make_valley_fixture.py 的輸出（fx-valley.mp4／.srt、valley-truth.json，12 組，真 edge-tts HsiaoChen −4%）。素材先複製到 --tmp，原素材不動。
連網（edge-tts；要 numpy、librosa）：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 --with librosa python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_valley.py \\
      --fixture <素材目錄> --tmp <暫存目錄> --detect-head <任一份 detect.tsv（只取表頭）> [--skill <1.2.7 以後>] [--skill-126 <1.2.6>] [--table <json>]
做的事（同一個快取：段只合成一次）：
  1. 重現（--skill-126）：1.2.6 的切法在 12 個 A｜B 界都是 valley、尾字檢查全部 ok、exit 0（看不出來）；
     和真值（在條目界插「，」合成、MFCC DTW 對回）比，量每個界截掉多少 ms，以及切點前 30 ms 的聲音還在不在
  2. 尾字檢查（1.2.7）修好前抓得到：TTS_POLYPHONE_TEST_126_CUT=1 用 1.2.6 的切法 → 切點和 1.2.6 相同、聲音還在響就切掉又接著空白的界列為 cut、WARN、exit 1
  3. 1.2.7：12 個界都在送出的文字加了「，」（.tts.txt；字幕檔逐位元組不變）、都切在停頓（pause，切點 ±20 ms 是靜音）、尾字檢查 0、exit 0；
     A 片比 1.2.6 長（最後一個字唸完整）；輸出音軌每條最後一個有聲框不早於預期、起點誤差 ≤ 50 ms
  4. 沒有漢字的條目（OK、2026，原片有人聲）：新影片那段時間有沒有聲音（1.2.7 只查、回報：沒有聲音；1.2.8 起有配音：有聲音，
     A｜X、X｜B 都加逗號、切在停頓；TTS_POLYPHONE_TEST_126_CUT=1 也不插入，照舊重現 1.2.6）
  5. 預覽（快取已有）：寫出加逗號的 12 處、和執行同一套切法（每片的條目相同）
"""
import argparse, csv, hashlib, importlib.util, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.7")
SKILL126 = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.6")
RESULTS, TABLE = [], {}
VOICE, RATE = "zh-TW-HsiaoChenNeural", "-4%"


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def tsv(p):
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader((ln for ln in f if not ln.startswith("#")), delimiter="\t"))


def load(skill, tag):
    sys.dont_write_bytecode = True
    sp = importlib.util.spec_from_file_location("tp_core_v" + tag, os.path.join(skill, "scripts", "polyphone.py"))
    C = importlib.util.module_from_spec(sp); sp.loader.exec_module(C)
    sp = importlib.util.spec_from_file_location("tp_media_v" + tag, os.path.join(skill, "scripts", "media.py"))
    M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
    M.C = C
    return C, M


class Runner:
    def __init__(self, skill, home):
        self.py, self.home = os.path.join(skill, "scripts", "polyphone.py"), home

    def __call__(self, *args, env=None):
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        for k in ("TTS_POLYPHONE_TEST_OLD_CUT", "TTS_POLYPHONE_TEST_126_CUT"):
            e.pop(k, None)
        e.update(env or {})
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", self.py] + [str(x) for x in args], capture_output=True, env=e)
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


def detect_head(src, dst):
    lines = [ln for ln in open(src, encoding="utf-8").read().splitlines() if ln.startswith(("#", "unit\t"))]
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(("\n".join(lines) + "\n").encode("utf-8"))


def seg_map(fixed, stem):
    """fix-segments.tsv／fix-timing.tsv → 每段 {text（送出的文字）, key, rows（條目，段內字位置 _off：段文字、不含加的逗號）}"""
    segs = {r["seg"]: {"text": r["text"], "key": r["cache_key"], "rows": []} for r in tsv(os.path.join(fixed, stem + ".fix-segments.tsv"))}
    for r in tsv(os.path.join(fixed, stem + ".fix-timing.tsv")):
        segs[r["seg"]]["rows"].append(r)
    for s in segs.values():
        at = 0
        for r in s["rows"]:
            r["_off"] = at
            at += len(r["text"])
    return segs


def paused_text(seg_text, offs):
    out, at, marks = "", 0, []
    for o in offs:
        out += seg_text[at:o]
        if not out or out[-1] not in "，。！？；、":
            out += "，"
        marks.append(len(out))
        at = o
    return out + seg_text[at:], marks


def truth_cuts(C, M, cache, seg_text, offs, home):
    """連著唸的段音（seg_text，語速 RATE）的每個條目界 → 真正的字界（秒）：同一段在條目界插「，」另外合成（＝1.2.7 送出的文字，
    已在快取就不再送），去掉插入的停頓、MFCC DTW 對回連唸的段音（同 test_media_tail.py 的方法）"""
    import numpy as np
    Y16 = decode(os.path.join(cache, C.cache_key(VOICE, RATE, seg_text) + ".mp3"), 16000)
    P, marks = paused_text(seg_text, offs)
    os.environ["TTS_POLYPHONE_HOME"] = home
    got, new, fail = C.synth_edge([P], VOICE, RATE, cache)
    TABLE["truth_synth"] = TABLE.get("truth_synth", 0) + new
    mp3, wP = got[P]
    P16 = decode(mp3, 16000)
    dbP = fdb(P16, 16000); thr = dbP.max() - 35.0
    relP = M.char_times(P, wP)
    pauses = []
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


def out_tail(prod, rows):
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
        idx = [k for k in range(len(w)) if w[k] >= w.max() - 40.0]
        res.append((r["cue"], round(1000 * ((max(0, k0) + idx[-1] + 1) / 100 - exp)), round(1000 * ((max(0, k0) + idx[0]) / 100 - place))))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--detect-head", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--skill-126", default=SKILL126)
    ap.add_argument("--table", default="")
    a = ap.parse_args()
    import numpy as np
    tmp = os.path.abspath(a.tmp)
    fx = os.path.join(tmp, "fx")
    for x in ("fx", "c-126", "c-126cut", "c-new", "home"):
        shutil.rmtree(os.path.join(tmp, x), ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    shutil.copytree(a.fixture, fx, ignore=shutil.ignore_patterns(".tts-polyphone", "fixed", "fxv-*"))
    truth = json.load(open(os.path.join(fx, "valley-truth.json"), encoding="utf-8"))
    home = os.path.join(tmp, "home")
    os.environ["TTS_POLYPHONE_HOME"] = home
    for k in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION", "TTS_POLYPHONE_TEST_OLD_CUT", "TTS_POLYPHONE_TEST_126_CUT"):
        os.environ.pop(k, None)
    skill, s126 = os.path.abspath(a.skill), os.path.abspath(a.skill_126)
    P, P6 = Runner(skill, home), Runner(s126, home)
    C, M = load(skill, "new")
    # 1.2.8 起：原片有人聲的非漢字條目（OK、2026）有配音，插在 A、B 之間（A｜OK、OK｜B 兩個界都加逗號、切在停頓）
    new8 = tuple(int(x) for x in C.SKILL_VERSION.split(".")) >= (1, 2, 8)
    before = {f: sha(os.path.join(fx, f)) for f in os.listdir(fx) if os.path.isfile(os.path.join(fx, f))}
    mp4, stem = os.path.join(fx, "fx-valley.mp4"), "fx-valley"
    rc, out, err = P("media", "import", mp4)
    rec("匯入素材", rc == 0, (out + err)[-200:])
    d = os.path.join(fx, ".tts-polyphone", "media", stem)
    detect_head(a.detect_head, os.path.join(d, "report", "detect.tsv"))
    ng = len(truth["groups"])
    cues = tsv(os.path.join(d, stem + ".cues.tsv"))
    rec("沒有漢字的條目（♪、OK、2026）匯入時不收：條目表 %d 條（字幕 %d 條）" % (len(cues), len(truth["cues"])), len(cues) == 2 * ng)
    base = ["media", "fix", mp4, "--mode", "c", "--rate=" + RATE, "--voice", VOICE]
    cache = os.path.join(fx, ".tts-polyphone", "cache")
    srt0 = sha(os.path.join(fx, stem + ".srt"))
    # 1. 1.2.6（重現）
    o6 = os.path.join(tmp, "c-126")
    rc6, out6, err6 = P6(*base, "--out", o6)
    r6 = tsv(os.path.join(o6, stem + ".fix-timing.tsv")) if os.path.isfile(os.path.join(o6, stem + ".fix-timing.tsv")) else []
    A6 = [r for r in r6 if r["cut"] not in ("seg-end",) and r["text"].rstrip()[-1:] not in "。！？"]
    rec("1.2.6（重現）：12 個 A｜B 界都是 valley、尾字檢查全部 ok、exit 0（尾字檢查看不出來）",
        rc6 == 0 and len(A6) == ng and all(r["cut"] == "valley" and r["tail_check"] == "ok" for r in A6), (out6 + err6)[-300:] if rc6 else [(r["cue"], r["cut"], r["tail_check"]) for r in A6])
    # 3. 1.2.7（先跑：送出的文字加了逗號的段也是真值的「插逗號版本」，快取共用）
    on = os.path.join(tmp, "c-new")
    n0 = len([f for f in os.listdir(cache) if f.endswith(".mp3")])
    rcn, outn, errn = P(*base, "--out", on)
    n1 = len([f for f in os.listdir(cache) if f.endswith(".mp3")])
    rn = tsv(os.path.join(on, stem + ".fix-timing.tsv")) if rcn in (0, 1) and os.path.isfile(os.path.join(on, stem + ".fix-timing.tsv")) else []
    An = [r for r in rn if r["cut"] != "seg-end" and r["text"].rstrip()[-1:] not in "。！？" and r.get("kind", "han") == "han"]
    Xn = [r for r in rn if r.get("kind") == "latin"]
    spk = [g for g in truth["groups"] if g["spoken"]]
    TABLE["new_rows"] = [{k: r[k] for k in ("cue", "seg", "chars", "orig_start", "orig_len", "avail", "new_len", "tempo", "how", "cut", "cut_at", "tail_check")} for r in rn]
    TABLE["old_rows"] = [{k: r[k] for k in ("cue", "seg", "new_len", "tempo", "how", "cut", "cut_at", "tail_check")} for r in r6]
    rec("1.2.7：exit 0、摘要行「疑似截斷 0 條」、12 個 A｜B 界都切在停頓（pause）、尾字檢查全部 ok；加了逗號的段重新合成（%d 段）" % (n1 - n0),
        rcn == 0 and "疑似截斷 0 條" in outn and len(An) == ng and all(r["cut"] == "pause" and r["tail_check"] == "ok" for r in An) and n1 - n0 >= 1,
        (outn + errn)[-300:] if rcn else [(r["cue"], r["cut"], r["tail_check"]) for r in An])
    tt = open(os.path.join(on, stem + ".tts.txt"), encoding="utf-8").read() if rn else ""
    if new8:
        rec("1.2.8：原片有人聲的非漢字條目（%s）有配音、切在停頓、尾字檢查 ok" % "、".join(g["mid"] for g in spk),
            sorted(r["text"] for r in Xn) == sorted(g["mid"] for g in spk) and all(r["cut"] == "pause" and r["tail_check"] == "ok" for r in Xn),
            [(r["cue"], r["text"], r["cut"], r["tail_check"]) for r in Xn])
    rec("1.2.7：.tts.txt（實際送出的文字）在 12 個 A｜B 界加了「，」%s；字幕檔沿用原檔（逐位元組相同）" % ("（1.2.8：有人聲的非漢字條目是 A，X，B）" if new8 else ""),
        all((g["A"] + "，" + g["mid"] + "，" + g["B"] if new8 and g["spoken"] else g["A"] + "，" + g["B"]) in tt for g in truth["groups"])
        and sha(os.path.join(on, stem + ".srt")) == srt0 if rn else False)
    segs_n = seg_map(on, stem) if rn else {}
    rec("fix-segments.tsv 的送出文字與快取鍵是加了逗號的版本", segs_n and all("，" in s["text"] for s in segs_n.values())
        and all(s["key"] == C.cache_key(VOICE, RATE, s["text"]) for s in segs_n.values()))
    # 切點都在靜音裡（送出文字的段音，±20 ms 低於最大值−35 dB）
    quiet = []
    for sk, s in segs_n.items():
        y = decode(os.path.join(cache, s["key"] + ".mp3"), 48000)
        db = fdb(y, 48000)
        for r in s["rows"]:
            if r["cut"] == "pause" and r["cut_at"] != "-":
                k = int(round(float(r["cut_at"]) * 100))
                quiet.append((r["cue"], round(float(db[max(0, k - 2):k + 2].max() - db.max()), 1)))
    rec("1.2.7：每個切點前後 20 ms 都是靜音（低於段音最大值−35 dB；最大 %s dB）" % (max((q for _, q in quiet), default=None)),
        quiet and all(q < -35 for _, q in quiet), [x for x in quiet if x[1] >= -35])
    ot = out_tail(os.path.join(on, stem + ".mp4"), rn) if rn else []
    rec("1.2.7：輸出音軌每條最後一個有聲框不早於預期 30 ms 以上（%d 條，最早 %+d ms）、起點誤差 ≤ 50 ms（最大 %d ms）" % (
        len(ot), min((x[1] for x in ot), default=0), max((abs(x[2]) for x in ot), default=0)),
        ot and min(x[1] for x in ot) >= -30 and max(abs(x[2]) for x in ot) <= 50, [x for x in ot if x[1] < -30 or abs(x[2]) > 50])
    # 1. 真值：1.2.6 的 valley 切點截掉多少
    segs6 = seg_map(o6, stem) if r6 else {}
    bnd = []
    for sk, s in segs6.items():
        offs, ix = [], []
        for i, r in enumerate(s["rows"][:-1]):
            if r["cut"] == "valley":
                offs.append(s["rows"][i + 1]["_off"]); ix.append(i)
        if not offs:
            continue
        tr = truth_cuts(C, M, cache, s["text"], offs, home)
        y = decode(os.path.join(cache, s["key"] + ".mp3"), 48000)
        db = fdb(y, 48000)
        # 這一段用 1.2.7 的 cut_plan 再算一次（同一段音、同一份字級時間）：每個界的谷明不明顯（weak）
        js_ = json.load(open(os.path.join(cache, s["key"] + ".json"), encoding="utf-8"))
        rel_ = M.char_times(s["text"], js_["words"])
        rg_ = [(r["_off"], r["_off"] + len(r["text"])) for r in s["rows"]]
        wk_ = {i: bool(c.get("weak")) for i, c in enumerate(M.cut_plan(y, 48000, rel_, rg_)["cuts"])}
        for t, i in zip(tr, ix):
            r = s["rows"][i]
            cut = float(r["cut_at"])
            k = int(round(cut * 100))
            bnd.append({"cue": r["cue"], "next": s["rows"][i + 1]["cue"], "last": r["text"].strip()[-1:], "first": s["rows"][i + 1]["text"][:1],
                        "truth": None if t is None else round(t, 3), "cut": cut, "trunc_ms": None if t is None else round(1000 * (t - cut)),
                        "voiced_ms": 10 * int((db[max(0, k - 3):k] > db.max() - 25).sum()), "cut_db": round(float(db[max(0, k - 2):k + 2].max() - db.max()), 1),
                        "weak": wk_.get(i)})
    TABLE["boundaries_126"] = bnd
    for x in bnd:
        print("  1.2.6 界 條目 %s|%s「%s｜%s」真 %s 切 %.2f 截 %s ms、切點前 30 ms 有聲 %d ms（%.0f dB）" % (
            x["cue"], x["next"], x["last"], x["first"], x["truth"], x["cut"], x["trunc_ms"], x["voiced_ms"], x["cut_db"]), flush=True)
    tr_bad = [x for x in bnd if (x["trunc_ms"] or 0) > 30]
    voiced = [x for x in bnd if x["voiced_ms"] >= 20]
    TABLE["repro"] = {"boundaries": len(bnd), "trunc_gt30": len(tr_bad), "trunc_max_ms": max((x["trunc_ms"] or 0 for x in bnd), default=0),
                      "voiced_cut": len(voiced)}
    rec("重現（1.2.6）：%d 個界；真值比對截到前一字 > 30 ms 的 %d 個（最多 %d ms）；切點前 30 ms 聲音還在響的 %d 個" % (
        len(bnd), len(tr_bad), TABLE["repro"]["trunc_max_ms"], len(voiced)), len(bnd) == ng and voiced)
    # A 片的長度：1.2.7（加逗號、切在停頓）比 1.2.6（連唸、切在谷底）長多少
    byc6, bycn = {r["cue"]: r for r in r6}, {r["cue"]: r for r in rn}
    dl = [round(1000 * (float(bycn[x["cue"]]["new_len"]) - float(byc6[x["cue"]]["new_len"]))) for x in bnd if x["cue"] in bycn]
    TABLE["a_len_diff_ms"] = dl
    rec("1.2.7 的 A 片比 1.2.6 長（最後一個字唸完整；平均 %+d ms，%+d～%+d）" % (int(np.mean(dl)) if dl else 0, min(dl or [0]), max(dl or [0])),
        dl and np.mean(dl) > 0, dl)
    # 2. 尾字檢查修好前抓得到：1.2.7 程式＋1.2.6 的切法
    oc = os.path.join(tmp, "c-126cut")
    rcc, outc, errc = P(*base, "--out", oc, env={"TTS_POLYPHONE_TEST_126_CUT": "1"})
    rc_ = tsv(os.path.join(oc, stem + ".fix-timing.tsv")) if os.path.isfile(os.path.join(oc, stem + ".fix-timing.tsv")) else []
    same = rc_ and [(r["cue"], r["cut"], r["cut_at"]) for r in rc_] == [(r["cue"], r["cut"], r["cut_at"]) for r in r6]
    rec("TTS_POLYPHONE_TEST_126_CUT=1：切法和 1.2.6 相同（每條的 cut、cut_at 一樣）、送出的文字沒加逗號", same, [(r["cue"], r["cut"], r["cut_at"]) for r in rc_][:6])
    flag = {r["cue"]: r["tail_check"] for r in rc_ if r["tail_check"] != "ok"}
    caught = [x for x in tr_bad if x["cue"] in flag]
    # 1.2.7 的尾字檢查：聲音還在響就切、切點不是可靠的谷（weak）、後面接著空白 → 列出；可靠的谷是字和字之間的界，不列
    vw = [x for x in voiced if x["weak"]]
    caught_v = [x for x in vw if x["cue"] in flag]
    fp = [x["cue"] for x in bnd if x["cue"] in flag and (x["voiced_ms"] < 20 or not x["weak"])]
    TABLE["detect"] = {"flagged": flag, "trunc_gt30": len(tr_bad), "caught_trunc": len(caught), "voiced": len(voiced), "voiced_weak": len(vw),
                       "caught_voiced_weak": len(caught_v), "voiced_reliable_not_flagged": [x["cue"] for x in voiced if not x["weak"]], "false_flag": fp}
    rec("尾字檢查（1.2.7）修好前抓得到：1.2.6 的切法列出 %d 條（WARN、exit 1）；真值截 > 30 ms 的 %d/%d、聲音還在響又谷不明顯的 %d/%d 都列出"
        "（聲音還在響但谷明顯的 %d 條不列）；不該列卻列出 %d" % (len(flag), len(caught), len(tr_bad), len(caught_v), len(vw), len(voiced) - len(vw), len(fp)),
        rcc == 1 and "WARN 尾字檢查" in outc and len(caught) == len(tr_bad) and len(caught_v) == len(vw) and not fp, (outc + errc)[-300:] if rcc != 1 else flag)
    # 4. 沒有漢字的條目：原片有人聲時，新影片那段時間
    if rn:
        yo, yn = decode(mp4, 16000), decode(os.path.join(on, stem + ".mp4"), 16000)
        do, dn = fdb(yo, 16000), fdb(yn, 16000)
        sp = []
        for c in truth["cues"]:
            if c.get("role") == "mid" and c.get("spoken"):
                w0, w1 = int((c["start"] + 0.1) * 100), int((c["end"] - 0.1) * 100)
                sp.append({"text": c["text"], "start": c["start"], "orig_db": round(float(do[w0:w1].max() - do.max()), 1),
                           "new_db": round(float(dn[w0:w1].max() - dn.max()), 1)})
        TABLE["no_han_spoken"] = sp
        if new8:
            rec("沒有漢字的條目（原片有人聲：%s）：1.2.8 有配音，新影片那段時間有聲音：%s" % (
                "、".join(x["text"] for x in sp), "；".join("%s 原片 %.0f dB → 新 %.0f dB" % (x["text"], x["orig_db"], x["new_db"]) for x in sp)),
                sp and all(x["orig_db"] > -30 and x["new_db"] > -30 for x in sp), sp)
        else:
            rec("沒有漢字的條目（原片有人聲：%s）：新影片那段時間沒有聲音（只查、回報，處理方式不改）：%s" % (
                "、".join(x["text"] for x in sp), "；".join("%s 原片 %.0f dB → 新 %.0f dB" % (x["text"], x["orig_db"], x["new_db"]) for x in sp)),
                sp and all(x["orig_db"] > -30 and x["new_db"] < -40 for x in sp), sp)
    # 5. 預覽：快取已有
    rc, outp, errp = P(*base, "--dry-run")
    pj = json.load(open(os.path.join(d, stem + ".fix-preview.json"), encoding="utf-8")) if rc == 0 else {}
    md = open(os.path.join(d, stem + ".fix-preview.md"), encoding="utf-8").read() if rc == 0 else ""
    ec = pj.get("edge_commas") or []
    rec("預覽：寫出加逗號的 %d 處（JSON edge_commas、md「句中條目界加逗號」%s）、新長來源是快取" % (len(ec), "；1.2.8：有人聲的非漢字條目前後各一處" if new8 else ""),
        len(ec) == ng + (len(spk) if new8 else 0) and "句中條目界加逗號" in md and all(c["new_src"] == "快取" for c in pj.get("cues", [])), (len(ec), (outp + errp)[-200:]))
    pv = [c["piece"].split("+")[0] for c in pj.get("cues", [])]
    rec("預覽和執行同一套切法：每條所在的片相同", pv == [r["piece"] for r in rn], (pv, [r["piece"] for r in rn]))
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
