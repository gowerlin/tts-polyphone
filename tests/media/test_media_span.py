#!/usr/bin/env python3
"""tts-polyphone 1.2.5：C（Azure、字幕起點不動）「一句跨好幾條字幕、條目界在句中」不再誤判 NO-FIT 的驗收

素材：make_span_fixture.py 的輸出（fx-span.mp4／.srt、span-truth.json；離線產生）。素材先複製到 --tmp，原素材不動。
detect 用只有表頭的檔（不自驗）。新聲音是假 Azure（tests/azure/fake_azure.py），音長可控：每個字 0.12～0.34 秒、約 1/3 的字前面有
60～100 ms 的塞音閉塞、句中有不在標點上的韻律停頓（1.2.4 以前的假 Azure 每個字都 0.2 秒，估計的字界剛好準，測不出這個問題）。
離線（要 numpy；ffmpeg）：
  uv run --no-project --python 3.12 --with librosa python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_span.py \\
      --fixture <素材目錄> --tmp <暫存目錄> --detect-head <任一份 detect.tsv（只取表頭）> [--skill <1.2.5>] \\
      [--skill-124 <1.2.4> --skill-123 <1.2.3>] [--table <json>]
連網（edge-tts 對照）：加 --net，在有 edge-tts 的環境跑（--with edge-tts==7.3.1）
做的事：
  1. 重現（給了 --skill-124／--skill-123）：同樣條件 1.2.4、1.2.3 誤判 NO-FIT，合成前的預覽卻說放得下
  2. 1.2.5：exit 0、沒有放不下；句中的條目界在 SSML 加 <break>（送出的文字逐字不變、和 1.2.4 只差 break）；每個切點在真正的字界
     （假 Azure 回報的每個字的真值）上、沒有截到字；每條的新語音起點＝原片起點（≤ 50 ms）；影片逐框相同、字幕逐位元組相同；
     預覽（合成前、合成後）和執行的切法、放不下的判斷相同
  2b. 切得開又放得下時不走退路
  3a. 併片退路：一條自己放不下（句中有不在標點上的長停頓）、和同一句的下一條併成一片放得下、第二條起點差 ≤ 0.30 秒 → exit 0、摘要行「用退路 1 處」、
      tsv 的 fallback／start_dev、報告與試聽清單列出、預覽相同；3b. 起點差超過 0.30 秒 → NO-FIT（訊息寫被拒的起點差）、預覽相同
  3. break 沒效果（假 Azure 忽略 break）：連著唸的條目併成一片，可用時間算到最後一條、沒有誤判 NO-FIT；
     輸出與報告列出併片的條目、原片起點、新起點與差多少；預覽事先看得出哪幾條會併
  4. 真的放不下（新聲音整體慢 1.6 倍）：照舊 NO-FIT、exit 1、沒有產出；預覽一樣列出
  5. 暫時做法（用 1.2.4，只記錄）：--align segment、整支提高引擎語速；--net：edge-tts
"""
import argparse, csv, glob, hashlib, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.5")
sys.path.insert(0, os.path.join(HERE, "..", "azure"))
RESULTS, TABLE = [], {}
VOICE = "zh-TW-HsiaoChenNeural"
K1 = "fake-key-span-0001"
STEM = "fx-span"
TIMING = {"vary": True, "closure": True, "gap": 0.02, "pause_after": {"其實": 0.18, "裡面最": 0.16, "大家只要": 0.17}}
BREAK_TAG = re.compile(r'<break time="\d+ms"/>')


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def tsv(p):
    if not os.path.isfile(p):
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader((ln for ln in f if not ln.startswith("#")), delimiter="\t"))


def decode(path, sr=16000, stream="0:a:0"):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", stream, "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4").copy()


def fdb(y, sr=16000):
    import numpy as np
    hop = sr // 100
    n = len(y) // hop
    fr = y[:n * hop].reshape(n, hop)
    return 10 * np.log10((fr * fr).mean(axis=1) + 1e-12)


def framemd5(path):
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", "0:v:0", "-c", "copy", "-f", "framemd5", "-"], capture_output=True)
    return [ln.split(",")[-1].strip() for ln in p.stdout.decode().splitlines() if ln and not ln.startswith("#")]


class Case:
    """一個情況：自己的素材複本（快取在素材底下，各情況不共用）、TTS_POLYPHONE_HOME、假 Azure 的 timing"""

    def __init__(self, a, name, timing, skill, srv):
        self.a, self.name, self.timing, self.srv = a, name, timing, srv
        self.dir = os.path.join(a.tmp, name)
        shutil.rmtree(self.dir, ignore_errors=True)
        shutil.copytree(a.fixture, os.path.join(self.dir, "fx"), ignore=shutil.ignore_patterns(".tts-polyphone", "fixed"))
        self.home = os.path.join(self.dir, "home")
        self.mp4 = os.path.join(self.dir, "fx", STEM + ".mp4")
        self.d = os.path.join(self.dir, "fx", ".tts-polyphone", "media", STEM)
        self.set_skill(skill)

    def set_skill(self, skill):
        self.py = os.path.join(skill, "scripts", "polyphone.py")

    def P(self, *args, engine="azure"):
        self.srv.control["timing"] = dict(self.timing, truth=self.srv.truth) if self.timing is not None else None
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        for k in ("TTS_POLYPHONE_TEST_OLD_CUT", "AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"):
            e.pop(k, None)
        if engine == "azure":
            e.update(TTS_POLYPHONE_AZURE_ENDPOINT=self.srv.url, TTS_POLYPHONE_AZURE_BACKOFF="0.02", AZURE_SPEECH_KEY=K1, AZURE_SPEECH_REGION="eastasia")
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", self.py] + [str(x) for x in args], capture_output=True, env=e)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")

    def imp(self):
        rc, out, err = self.P("media", "import", self.mp4, engine="none")
        lines = [ln for ln in open(self.a.detect_head, encoding="utf-8").read().splitlines() if ln.startswith(("#", "unit\t"))]
        os.makedirs(os.path.join(self.d, "report"), exist_ok=True)
        with open(os.path.join(self.d, "report", "detect.tsv"), "wb") as f:
            f.write(("\n".join(lines) + "\n").encode("utf-8"))
        return rc, out + err

    def base(self, engine="azure", extra=()):
        return ["media", "fix", self.mp4, "--mode", "c", "--engine", engine, "--rate=+0%", "--voice", VOICE] + list(extra)

    def dry(self, engine="azure", extra=()):
        rc, out, err = self.P(*self.base(engine, extra), "--dry-run", engine=engine)
        pj = os.path.join(self.d, STEM + ".fix-preview.json")
        j = json.load(open(pj, encoding="utf-8")) if rc == 0 and os.path.isfile(pj) else {}
        md = open(os.path.join(self.d, STEM + ".fix-preview.md"), encoding="utf-8").read() if rc == 0 else ""
        return rc, j, md, out + err

    def fix(self, tag, engine="azure", extra=()):
        out_dir = os.path.join(self.dir, tag)
        rc, out, err = self.P(*self.base(engine, extra), "--out", out_dir, engine=engine)
        nfp = os.path.join(self.d, STEM + ".fix-nofit.json")
        nf = json.load(open(nfp, encoding="utf-8"))["nofit"] if rc == 1 and os.path.isfile(nfp) else []
        return {"rc": rc, "out": out, "err": err, "dir": out_dir, "rows": tsv(os.path.join(out_dir, STEM + ".fix-timing.tsv")), "nofit": nf,
                "line": next((ln for ln in out.splitlines() if ln.startswith(("OK media fix", "NO-FIT media fix"))), (out + err)[-300:])[:400]}


def pieces_of(rows):
    """fix-timing.tsv → 每片的條目 [[cue…]…]"""
    out = []
    for r in rows:
        if out and out[-1][0] == r["piece"]:
            out[-1][1].append(r["cue"])
        else:
            out.append((r["piece"], [r["cue"]]))
    return [m for _, m in out]


def preview_pieces(j):
    out = []
    for c in j.get("cues", []):
        if out and out[-1][0] == c.get("piece"):
            out[-1][1].append(c["cue"])
        else:
            out.append((c.get("piece"), [c["cue"]]))
    return [m for _, m in out]


def strip_ssml(s):
    return re.sub(r"<[^>]+>", "", s)


def cut_truth(rows, truth_segs, text_of_seg):
    """每個有切的界：切點（段音秒）vs 假 Azure 的真值（前一條最後一個字的迄點、下一條第一個字的起點）→ [(條目, 切點, 迄, 起, 誤差 ms)]"""
    out = []
    by_seg = {}
    for r in rows:
        by_seg.setdefault(r["seg"], []).append(r)
    for sk, rs in by_seg.items():
        tr = truth_segs.get(text_of_seg.get(sk))
        if tr is None:
            continue
        k = 0
        for i, r in enumerate(rs[:-1]):
            n = sum(1 for ch in r["text"] if re.match(r"[㐀-鿿豈-﫿]", ch))
            k += n
            if r["cut_at"] in ("-", ""):
                continue
            ca = float(r["cut_at"])
            e1, s2 = tr[k - 1][2], tr[k][1]
            out.append((r["cue"], round(ca, 3), e1, s2, round(1000 * (ca - (e1 + s2) / 2))))
    return out


def onset_err(prod, rows):
    """輸出音軌：每片（片的第一條）語音起點 vs place（ms；同 test_media_tail 的 out_tail：從 place 前 30 ms 到下一片 place 前 10 ms，
    這片自己的最大值−40 dB 以上的第一框）"""
    db = fdb(decode(prod))
    res = []
    for i, r in enumerate(rows):
        if r["piece"] != r["cue"]:
            continue
        place = float(r["place"])
        nxt = next((float(x["place"]) for x in rows[i + 1:] if x["piece"] == x["cue"]), len(db) / 100)
        k0, k1 = max(0, int(place * 100) - 3), min(len(db), int(nxt * 100) - 1)
        w = db[k0:k1]
        if not len(w):
            continue
        thr = w.max() - 40.0
        first = next((k for k in range(len(w)) if w[k] >= thr), None)
        if first is not None:
            res.append((r["cue"], round(1000 * ((k0 + first) / 100 - place))))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--detect-head", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--skill-124", default="")
    ap.add_argument("--skill-123", default="")
    ap.add_argument("--net", action="store_true")
    ap.add_argument("--table", default="")
    a = ap.parse_args()
    a.tmp, a.fixture, a.skill = os.path.abspath(a.tmp), os.path.abspath(a.fixture), os.path.abspath(a.skill)
    os.makedirs(a.tmp, exist_ok=True)
    before = {f: sha(os.path.join(a.fixture, f)) for f in os.listdir(a.fixture) if os.path.isfile(os.path.join(a.fixture, f))}
    truth = json.load(open(os.path.join(a.fixture, "span-truth.json"), encoding="utf-8"))
    from fake_azure import FakeAzure
    srv = FakeAzure(K1).start()
    srv.truth = []
    try:
        run_all(a, srv, truth)
    finally:
        srv.stop()
    after = {f: sha(os.path.join(a.fixture, f)) for f in before}
    rec("原素材（影片、字幕）逐位元組不變", before == after)
    if a.table:
        with open(a.table, "w", encoding="utf-8") as f:
            json.dump(TABLE, f, ensure_ascii=False, indent=1)
    bad = [n for n, ok in RESULTS if not ok]
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if not bad else "FAIL", len(RESULTS), len(bad)))
    return 0 if not bad else 1


def run_all(a, srv, truth):
    ssml_old = None
    # 1. 重現（1.2.4、1.2.3）
    for ver, sk in (("1.2.4", a.skill_124), ("1.2.3", a.skill_123)):
        if not sk:
            continue
        c = Case(a, "old" + ver.replace(".", ""), TIMING, os.path.abspath(sk), srv)
        c.imp()
        rc0, j0, _, _ = c.dry()
        n0 = len(srv.synth_requests())
        r = c.fix("out")
        ssml = [x["ssml"] for x in srv.synth_requests()[n0:] if x.get("ssml")]
        if ver == "1.2.4":
            ssml_old = ssml
        rc1, j1, _, _ = c.dry()
        TABLE["repro_" + ver] = {"rc": r["rc"], "line": r["line"], "nofit": r["nofit"], "preview_before": j0.get("nofit"), "preview_after": j1.get("nofit")}
        rec("重現 %s：同樣條件誤判 NO-FIT（exit %d，%d 條：%s），合成前的預覽卻說放得下（%d 條）" % (
            ver, r["rc"], len(r["nofit"]), "、".join("條目 %s 可用 %.2f 需要 %.2f" % (n["cue"], n["avail"], n["need"]) for n in r["nofit"]),
            len(j0.get("nofit") or [])), r["rc"] == 1 and r["nofit"] and rc0 == 0 and not j0.get("nofit"), r["line"])
    # 2. 1.2.5
    c = Case(a, "new", TIMING, a.skill, srv)
    rc, o = c.imp()
    rec("匯入素材（%d 條）" % len(truth["cues"]), rc == 0, o[-200:])
    rc0, j0, md0, o0 = c.dry()
    rec("1.2.5 預覽（合成前）：沒有放不下、預計沒有併成一片、寫出句中的條目界加了 break", rc0 == 0 and not j0.get("nofit") and not j0.get("merged")
        and "<break time=" in md0, (j0.get("nofit"), j0.get("merged"), o0[-200:]))
    del srv.truth[:]
    n0 = len(srv.synth_requests())
    r = c.fix("out")
    reqs = srv.synth_requests()[n0:]
    ssml = [x["ssml"] for x in reqs if x.get("ssml")]
    rows = r["rows"]
    rec("1.2.5：exit 0、沒有放不下、沒有疑似截斷（%s）" % r["line"][:120], r["rc"] == 0 and rows and all(x["tail_check"] == "ok" for x in rows), (r["out"] + r["err"])[-400:])
    if not rows:
        return
    segs_tsv = tsv(os.path.join(r["dir"], STEM + ".fix-segments.tsv"))
    text_of_seg = {s["seg"]: s["text"] for s in segs_tsv}
    plain = [strip_ssml(x) for x in ssml]
    rec("送出的文字逐字不變：每段 SSML 去掉標籤＝那一段的文字（%d 段）" % len(ssml), len(ssml) == len(segs_tsv) and
        sorted(plain) == sorted(s["text"] for s in segs_tsv), [(p[:20], s["text"][:20]) for p, s in zip(plain, segs_tsv)])
    nb = sum(len(BREAK_TAG.findall(x)) for x in ssml)
    want_b = 0
    for u in truth["utterances"]:
        parts = [cc for cc in truth["cues"] if cc["utter"] == truth["utterances"].index(u)]
        want_b += sum(1 for p in parts[:-1] if p["text"][-1] not in "，。！？、；：")
    rec("句中的條目界（前後沒有標點）才加 break：%d 處（應為 %d）" % (nb, want_b), nb == want_b)
    if ssml_old is not None:
        rec("和 1.2.4 送出的 SSML 只差 break", sorted(BREAK_TAG.sub("", x) for x in ssml) == sorted(ssml_old), None)
    TABLE["ssml_new"] = ssml
    trs = {}
    for t in srv.truth:
        trs.setdefault("".join(ch for ch, _, _ in t), t)
    tsegs = {}
    for sk, tx in text_of_seg.items():
        key = "".join(ch for ch in tx if re.match(r"[㐀-鿿豈-﫿]", ch))
        if key in trs:
            tsegs[tx] = trs[key]
    cuts = cut_truth(rows, tsegs, text_of_seg)
    TABLE["cuts"] = cuts
    bad = [x for x in cuts if not (x[2] - 0.005 <= x[1] <= x[3] + 0.005)]
    worst = max((abs(x[4]) for x in cuts), default=None)
    rec("每個切點都在真正的字界上（前一條最後一個字的迄點～下一條第一個字的起點之間；%d 個界，離中點最大 %s ms），沒有截到字" % (len(cuts), worst),
        cuts and not bad and len(cuts) == sum(1 for x in rows if x["cut"] == "pause"), bad)
    rec("沒有併成一片：每條各自一片、句中的界都是 pause", all(x["piece"] == x["cue"] for x in rows), pieces_of(rows))
    pe = [(x["cue"], round(1000 * (float(x["place"]) - float(x["orig_start"])))) for x in rows]
    rec("每條的新語音放置點＝原片這條的起點（%d 條，最大差 %d ms）" % (len(pe), max(abs(d) for _, d in pe)), all(abs(d) <= 1 for _, d in pe), pe)
    oe = onset_err(os.path.join(r["dir"], STEM + ".mp4"), rows)
    TABLE["onset_ms"] = oe
    rec("輸出音軌每條的語音起點和放置點差 ≤ 50 ms（%d 條，最大 %d ms）" % (len(oe), max((abs(d) for _, d in oe), default=-1)),
        oe and all(abs(d) <= 50 for _, d in oe), oe)
    tp = [float(x["tempo"]) for x in rows]
    rec("每條變速在 1/1.15～1.15（%.3f～%.3f）" % (min(tp), max(tp)), all(1 / 1.15 - 1e-6 <= t <= 1.15 + 1e-6 for t in tp))
    rec("影片串流逐框相同（%d 框）" % len(framemd5(c.mp4)), framemd5(c.mp4) == framemd5(os.path.join(r["dir"], STEM + ".mp4")))
    rec("字幕和原檔逐位元組相同", sha(os.path.join(r["dir"], STEM + ".srt")) == sha(os.path.join(c.dir, "fx", STEM + ".srt")))
    rc1, j1, md1, _ = c.dry()
    rec("預覽（合成後、用快取）和執行一樣：切法（每片的條目）相同、沒有放不下", rc1 == 0 and preview_pieces(j1) == pieces_of(rows) and not j1.get("nofit"),
        (preview_pieces(j1), pieces_of(rows), j1.get("nofit")))
    ln = [x for x in tsv(os.path.join(r["dir"], STEM + ".fix-timing.tsv"))]
    pv = {x["cue"]: x for x in j1.get("cues", [])}
    dl = [(x["cue"], round(abs(pv[x["cue"]]["new"] - float(x["new_len"])), 3)) for x in ln if x["cue"] in pv]
    TABLE["preview_vs_run_len"] = dl
    rec("預覽的新長（快取的估計字級時間）和執行的新長差 ≤ 0.10 秒（最大 %.3f）" % max(d for _, d in dl), all(d <= 0.10 for _, d in dl), dl)
    rec("切得開又放得下時不走退路：fix-timing.tsv 的 fallback 都是「-」、摘要行沒有「用退路」、預覽沒有退路",
        all(x["fallback"] == "-" for x in rows) and "用退路" not in r["out"] and not j1.get("fallback"), [x["cue"] for x in rows if x["fallback"] != "-"])
    # 3a. 併片退路：條目 12 裡有一個不在標點上的長停頓（0.4 秒），自己放不下；和條目 13 併成一片放得下、條目 13 起點差 ≤ 0.30 秒
    cf = Case(a, "fallback", dict(TIMING, pause_after=dict(TIMING["pause_after"], **{"大家只要": 0.4})), a.skill, srv)
    cf.imp()
    rf = cf.fix("out")
    frows = rf["rows"]
    fb_rows = [x for x in frows if x["fallback"] == "併片"]
    TABLE["fallback"] = [(x["cue"], x["piece"], x["cut"], x["start_dev"], x["tempo"], x["tail_check"]) for x in fb_rows]
    rec("併片退路：條目 12 自己放不下、和 13 併成一片 → exit 0、摘要行「用退路 1 處」、INFO 列出（%s）" % rf["line"][:80],
        rf["rc"] == 0 and [x["cue"] for x in fb_rows] == ["12", "13"] and all(x["piece"] == "12" for x in fb_rows) and "用退路 1 處" in rf["out"]
        and "INFO 用退路 1 處" in rf["out"], (rf["out"] + rf["err"])[-400:])
    devs = [float(x["start_dev"]) for x in fb_rows]
    rec("併片退路：第一條起點差 0、第二條起點差 %+.3f 秒 ≤ 0.30；tsv 的 cut 寫 fallback" % (devs[1] if len(devs) > 1 else float("nan")),
        len(devs) == 2 and abs(devs[0]) < 1e-3 and 0 < abs(devs[1]) <= 0.30 and fb_rows[0]["cut"] == "fallback", TABLE["fallback"])
    rec("併片退路：沒有疑似截斷（尾字檢查照舊）、變速在 1/1.15～1.15、其他條目各自一片", all(x["tail_check"] == "ok" for x in frows)
        and all(1 / 1.15 - 1e-6 <= float(x["tempo"]) <= 1.15 + 1e-6 for x in frows) and all(x["piece"] == x["cue"] for x in frows if x["fallback"] == "-"))
    rep = open(os.path.join(rf["dir"], STEM + ".fix-report.md"), encoding="utf-8").read()
    rec("併片退路：報告〈併成一片〉標「退路：併片」、試聽清單列出這一片", "**退路：併片**" in rep and "用了併片退路的條目（1 處" in rep)
    oe2 = onset_err(os.path.join(rf["dir"], STEM + ".mp4"), frows)
    rec("併片退路：每片的語音起點和放置點差 ≤ 50 ms（最大 %d ms）" % max((abs(d_) for _, d_ in oe2), default=-1), oe2 and all(abs(d_) <= 50 for _, d_ in oe2), oe2)
    rcf, jf, mdf, _ = cf.dry()
    pfb = jf.get("fallback") or []
    rec("併片退路：預覽（合成後）事先列出同一片、起點差和執行差 ≤ 0.02 秒，也寫「用退路」", rcf == 0 and [f["cues"] for f in pfb] == ["12+13"]
        and len(devs) == 2 and abs(pfb[0]["devs"][0]["dev"] - devs[1]) <= 0.02 and "用退路（併片" in mdf and not jf.get("nofit"), (pfb, devs))
    # 3b. 起點差超過上限：停頓 0.9 秒 → 併片放得下但條目 13 要晚超過 0.30 秒 → NO-FIT
    co = Case(a, "fallback-over", dict(TIMING, pause_after=dict(TIMING["pause_after"], **{"大家只要": 0.9})), a.skill, srv)
    co.imp()
    ro = co.fix("out")
    rj = (ro["nofit"][0].get("fallback_rejected") or {}) if ro["nofit"] else {}
    TABLE["fallback_over"] = ro["nofit"]
    rec("起點差超過上限：條目 12 照 NO-FIT、exit 1、沒有產出，訊息寫條目 13 的起點會差 %s 秒（> 0.30）" % rj.get("dev"),
        ro["rc"] == 1 and [n["cue"] for n in ro["nofit"]] == ["12"] and rj.get("cue") == "13" and abs(rj.get("dev", 0)) > 0.30
        and "不用退路" in ro["out"] and not (os.path.isdir(ro["dir"]) and os.listdir(ro["dir"])), ro["line"])
    rco, jo, _, _ = co.dry()
    rec("起點差超過上限：預覽（合成後）一樣列為放不下、寫出被拒的起點差", rco == 0 and [n["cue"] for n in jo.get("nofit") or []] == ["12"]
        and (jo["nofit"][0].get("fallback_rejected") or {}).get("cue") == "13" and not jo.get("fallback"), jo.get("nofit"))
    # 3. break 沒效果 → 併成一片
    cm = Case(a, "merge", dict(TIMING, ignore_break=True), a.skill, srv)
    cm.imp()
    rm = cm.fix("out")
    mrows = rm["rows"]
    mp = pieces_of(mrows)
    multi = [m for m in mp if len(m) > 1]
    rec("break 沒效果（假 Azure 忽略 break）：連著唸的條目併成一片、exit 0（沒有誤判 NO-FIT；%d 處：%s）" % (
        len(multi), "、".join("+".join(m) for m in multi)), rm["rc"] == 0 and multi, rm["line"])
    vmp = os.path.join(cm.d, "fix", "report", "verify-meta.json")
    vm = json.load(open(vmp, encoding="utf-8")) if os.path.isfile(vmp) else {}
    mg = ((vm.get("media_fix") or {}).get("cues") or {}).get("merged") or []
    by = {x["cue"]: x for x in mrows}
    ok_av = []
    for m in mg:
        cs = [x["cue"] for x in m["members"]]
        f_, l_ = by[cs[0]], by[cs[-1]]
        want = float(l_["orig_start"]) + float(l_["avail"]) - float(f_["orig_start"])
        ok_av.append((m["cues"], m["avail"], round(want, 3), abs(m["avail"] - want) < 0.002))
    TABLE["merged"] = mg
    rec("併片的可用時間算到併入的最後一條（下一片起點前 150 ms）", mg and all(x[3] for x in ok_av), ok_av)
    rec("輸出列出併片的條目、原片起點、新起點與差多少（INFO、報告、verify-meta）", "INFO 併成一片" in rm["out"] and "新起點比原片" in rm["out"] and mg
        and all(x["diff"] is not None for m in mg for x in m["members"]) and "### 併成一片" in open(os.path.join(rm["dir"], STEM + ".fix-report.md"), encoding="utf-8").read(),
        [ln for ln in rm["out"].splitlines() if ln.startswith("INFO 併")][:1])
    rc2, j2, md2, _ = cm.dry()
    rec("預覽（合成後）事先看得出哪幾條會併（和執行相同）、也沒有放不下", rc2 == 0 and preview_pieces(j2) == mp and not j2.get("nofit") and "併成一片（和執行同一套判斷" in md2,
        (preview_pieces(j2), mp))
    # 4. 真的放不下
    cs_ = Case(a, "slow", dict(TIMING, scale=1.6), a.skill, srv)
    cs_.imp()
    rs = cs_.fix("out")
    rec("真的放不下（新聲音整體慢 1.6 倍）：NO-FIT、exit 1、沒有產出（%d 條）" % len(rs["nofit"]), rs["rc"] == 1 and "NO-FIT media fix" in rs["out"] and rs["nofit"]
        and not (os.path.isdir(rs["dir"]) and os.listdir(rs["dir"])), rs["line"])
    rc3, j3, _, _ = cs_.dry()
    rec("真的放不下：預覽（合成後）列出同樣的條目", rc3 == 0 and sorted(n["cue"] for n in j3.get("nofit") or []) == sorted(n["cue"] for n in rs["nofit"]),
        (j3.get("nofit"), rs["nofit"]))
    # 5. 暫時做法（1.2.4）與 edge-tts 對照
    work = {}
    if a.skill_124:
        for tag, extra in (("align-segment", ["--align", "segment"]), ("rate+10", ["--rate=+10%"]), ("rate+20", ["--rate=+20%"])):
            cw = Case(a, "wa-" + tag, TIMING, os.path.abspath(a.skill_124), srv)
            cw.imp()
            base_x = [x for x in extra if not x.startswith("--rate")]
            rate_x = [x for x in extra if x.startswith("--rate")]
            args = ["media", "fix", cw.mp4, "--mode", "c", "--engine", "azure"] + (rate_x or ["--rate=+0%"]) + ["--voice", VOICE] + base_x
            rc, out, err = cw.P(*args, "--out", os.path.join(cw.dir, "out"))
            work[tag] = {"rc": rc, "line": next((ln for ln in out.splitlines() if ln.startswith(("OK media fix", "NO-FIT media fix"))), (out + err)[-200:])[:300]}
            rec("暫時做法（1.2.4）%s：exit %d（只記錄）" % (tag, rc), rc in (0, 1), work[tag]["line"][:160])
    if a.net:
        mv_ = re.search(r'^MEDIA_VERSION = "([\d.]+)"', open(os.path.join(a.skill, "scripts", "media.py"), encoding="utf-8").read(), re.M)
        for ver, sk in (("1.2.4", a.skill_124), (mv_.group(1) if mv_ else "1.2.5", a.skill)):
            if not sk:
                continue
            ce = Case(a, "edge" + ver.replace(".", ""), None, os.path.abspath(sk), srv)
            ce.imp()
            re_ = ce.fix("out", engine="edge-tts")
            work["edge-" + ver] = {"rc": re_["rc"], "line": re_["line"][:300], "nofit": re_["nofit"],
                                   "pieces": pieces_of(re_["rows"]), "cuts": [(x["cue"], x["cut"], x["tail_check"]) for x in re_["rows"]]}
            mv = re.search(r'^MEDIA_VERSION = "(\d+)\.(\d+)\.(\d+)"', open(os.path.join(sk, "scripts", "media.py"), encoding="utf-8").read(), re.M)
            if mv and tuple(int(x) for x in mv.groups()) >= (1, 2, 7):
                # 1.2.7（裁示：照舊切、列出）：這份素材的新聲音（--rate=+0% 指定）比原片快很多，每片都放慢到 1/1.15 仍短很多。原片連著唸、能量谷不明顯、
                # 併成一片又會讓下一條起點差超過 0.30 秒的界，照舊切在谷底；切點聲音還在響、後面接著空白 → 尾字檢查列出（WARN、exit 1、成品照樣產出）。
                # 1.2.6 在同樣情況 exit 0、疑似截斷 0，是檢查看不出來（漏抓），不是改壞
                fl = [x for x in re_["rows"] if x["tail_check"] != "ok"]
                pr = ce.dry(engine="edge-tts")[1]
                wkc = {w["cue"] for w in (pr.get("weak_cuts") or [])} if isinstance(pr, dict) else set()
                work["edge-" + ver]["weak_cuts_preview"] = sorted(wkc)
                rec("edge-tts 對照（%s）：同樣的素材 exit %d、放不下 %d 條、疑似截斷 %d 條（都是能量谷不明顯又併不起來的連唸界；WARN 寫原因與建議；預覽列出）" % (
                    ver, re_["rc"], len(re_["nofit"]), len(fl)),
                    re_["rc"] in (0, 1) and not re_["nofit"] and os.path.isfile(os.path.join(re_["dir"], STEM + ".mp4"))
                    and all(x["cut"] == "valley" and x["tail_check"].startswith("cut") for x in fl)
                    and (not fl or (re_["rc"] == 1 and "能量谷也不明顯" in re_["out"] and "量測語速" in re_["out"] and {x["cue"] for x in fl} <= wkc)),
                    (re_["line"][:200], [x["cue"] for x in fl], sorted(wkc)))
            else:
                rec("edge-tts 對照（%s）：同樣的素材 exit %d、放不下 %d 條、疑似截斷 %d 條" % (ver, re_["rc"], len(re_["nofit"]),
                                                                           sum(1 for x in re_["rows"] if x["tail_check"] != "ok")),
                    re_["rc"] == 0 and not re_["nofit"], re_["line"][:200])
    TABLE["workarounds"] = work


if __name__ == "__main__":
    sys.exit(main())
