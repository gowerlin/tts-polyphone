#!/usr/bin/env python3
"""tts-polyphone 1.2.7：Azure（C、每條字幕起點不動）長段的字界估計不再偏掉，預覽與執行不再出現「字少卻要多十幾秒」（1.2.5 修過、長段還會發生）

素材：make_azlong_fixture.py 的輸出（fx-azlong.mp4／.srt、azlong-truth.json；離線）。Azure 一律用本機假伺服器（tests/azure/fake_azure.py），
音長可控：每字 0.12～0.34 秒、約 1/3 的字前面有塞音閉塞、句中有韻律停頓（素材給的 pause_after）、句中的條目界有 SSML 的 break。要 numpy、librosa：
  uv run --no-project --python 3.12 --with librosa python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_azest.py \\
      --fixture <素材目錄> --tmp <暫存目錄> --detect-head <任一份 detect.tsv（只取表頭）> [--skill <1.2.7 以後>] [--skill-126 <1.2.6>] [--table <json>]
做的事：
  1. 重現（--skill-126）：1.2.6 合成（快取的字級時間是 est 2），預覽與執行：每條（或每片）的長度和字數比明顯不合理、切出來的片多帶或少帶別條的字
  2. 1.2.7 用同一份快取：不重送（在本機用快取的 .wav 重估成 est 3），每條的估計長度合理、片的內容對（真值＝假 Azure 回報的每個字的起訖）、
     預覽和執行每片的條目相同、新長接近
  3.「字界估計可疑」的防護（est_suspect_nocut）：用使用者 fix-preview.json 的數字型態（53 字的併片 1.57 秒、10 字 17.8 秒）抓得到、
     正常的估計不會觸發
"""
import argparse, csv, hashlib, importlib.util, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.7")
SKILL126 = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.6")
sys.path.insert(0, os.path.join(HERE, "..", "azure"))
RESULTS, TABLE = [], {}
VOICE, STEM, K1 = "zh-TW-HsiaoChenNeural", "fx-azlong", "fake-key-azest-0001"
RATE = "+20%"           # 新聲音比原片稍快（假 Azure 照 <prosody rate> 變快）：真的放不下的條目少，才看得到切法本身的對錯
TIMING = {"vary": True, "closure": True, "gap": 0.03}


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


def load(skill, tag):
    sys.dont_write_bytecode = True
    sp = importlib.util.spec_from_file_location("tp_core_ae" + tag, os.path.join(skill, "scripts", "polyphone.py"))
    C = importlib.util.module_from_spec(sp); sp.loader.exec_module(C)
    sp = importlib.util.spec_from_file_location("tp_media_ae" + tag, os.path.join(skill, "scripts", "media.py"))
    M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
    M.C = C
    return C, M


class Run:
    def __init__(self, a, srv, fx, home, timing):
        self.a, self.srv, self.fx, self.home, self.timing = a, srv, fx, home, timing
        self.mp4 = os.path.join(fx, STEM + ".mp4")
        self.d = os.path.join(fx, ".tts-polyphone", "media", STEM)

    def P(self, skill, *args, azure=True):
        self.srv.control["timing"] = dict(self.timing, truth=self.srv.truth)
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        for k in ("TTS_POLYPHONE_TEST_OLD_CUT", "TTS_POLYPHONE_TEST_126_CUT", "AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"):
            e.pop(k, None)
        if azure:
            e.update(TTS_POLYPHONE_AZURE_ENDPOINT=self.srv.url, TTS_POLYPHONE_AZURE_BACKOFF="0.02", AZURE_SPEECH_KEY=K1, AZURE_SPEECH_REGION="eastasia")
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", os.path.join(skill, "scripts", "polyphone.py")] + [str(x) for x in args],
                           capture_output=True, env=e)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")

    def base(self):
        return ["media", "fix", self.mp4, "--mode", "c", "--engine", "azure", "--rate=" + RATE, "--voice", VOICE] + (
            ["--confirmed", self.conf] if getattr(self, "conf", None) else [])

    def fix(self, skill, tag):
        o = os.path.join(self.a.tmp, tag)
        shutil.rmtree(o, ignore_errors=True)
        rc, out, err = self.P(skill, *self.base(), "--out", o)
        return {"rc": rc, "out": out + err, "dir": o, "rows": tsv(os.path.join(o, STEM + ".fix-timing.tsv")),
                "segs": tsv(os.path.join(o, STEM + ".fix-segments.tsv"))}

    def dry(self, skill):
        rc, out, err = self.P(skill, *self.base(), "--dry-run")
        pj = os.path.join(self.d, STEM + ".fix-preview.json")
        return json.load(open(pj, encoding="utf-8")) if rc == 0 and os.path.isfile(pj) else {}


def absurd(cues):
    """預覽 JSON 的 cues（或 fix-timing 的列）→ 長度和字數比不合理的條目：每條（併片取整片）新長 vs 字數×整支平均每字秒數"""
    tot_n = sum(int(c["chars"]) for c in cues)
    pieces = {}
    for c in cues:
        p = c["piece"]
        pieces.setdefault(p, {"n": 0, "L": float(c["piece_new"] if "piece_new" in c else c["_L"])})
        pieces[p]["n"] += int(c["chars"])
    avg = sum(v["L"] for v in pieces.values()) / max(1, tot_n)
    return [(p, v["n"], round(v["L"], 3)) for p, v in pieces.items() if v["L"] < 0.35 * v["n"] * avg or v["L"] > 2.5 * v["n"] * avg + 0.6], round(avg, 3)


def content(M, cache_dir, truth_lists, cues_truth, guard):
    """離線重算切法（快取的段音＋這個版本的 est_words／cut_plan；guard＝1.2.7 的 est_suspect_nocut＋seg_cut_plan）→
    每片實際含的字（真值字中點落在兩個切點之間）vs 應該含的字 → ([(片的第一條, 差幾個字)], 段數, 片數)"""
    han = re.compile(r"[㐀-鿿]")
    by_text = {"".join(c for c, _, _ in tr): tr for tr in truth_lists}
    bad, nseg, npc = [], 0, 0
    for jf in sorted(os.listdir(cache_dir)):
        if not jf.endswith(".json"):
            continue
        js = json.load(open(os.path.join(cache_dir, jf), encoding="utf-8"))
        text = js["text"]
        tr = by_text.get("".join(ch for ch in text if han.match(ch)))
        if tr is None:
            continue
        # 這一段的條目（素材的條目文字依序接起來＝段文字）
        cs, at = [], 0
        for c in cues_truth:
            if text.startswith(c["text"], at) and (not cs or cs[-1]["b"] == at):
                cs.append({"cue": str(len(cs) + 1), "seg": 0, "a": at, "b": at + len(c["text"]), "text": c["text"], "start": 0.0})
                at += len(c["text"])
            if at == len(text):
                break
        if at != len(text):
            continue
        nseg += 1
        y, sr = M.wav_float(os.path.join(cache_dir, jf[:-5] + ".wav"))
        rel = M.char_times(text, M.est_words(y, sr, text, js.get("breaks") or []))
        ks = list(range(len(cs)))
        if guard:
            pl = M.seg_cut_plan(y, sr, rel, cs, ks, 0, est=True, nocut=M.est_suspect_nocut(cs, ks, rel, 0))
        else:
            pl = M.cut_plan(y, sr, rel, [(x["a"], x["b"]) for x in cs], est=True)
        hz = [i for i, ch in enumerate(text) if han.match(ch)]
        tpos = {p: tr[q] for q, p in enumerate(hz)}
        for c0, c1, mem in pl["pieces"]:
            npc += 1
            want = {p for m in mem for p in range(cs[m]["a"], cs[m]["b"]) if p in tpos}
            got = {p for p, (_, ta, tb) in tpos.items() if c0 / sr <= (ta + tb) / 2 < c1 / sr}
            if want ^ got:
                bad.append((cs[mem[0]]["cue"], len(want ^ got)))
    return bad, nseg, npc


def guard_unit(M):
    """使用者回報的數字型態：組內每條的估計長度很亂、下一條很長 → est_suspect_nocut 要把它們併起來"""
    def mk(spec):
        text, slots, rel, t = "", [], [], 0.0
        for cue, n, L in spec:
            a0 = len(text)
            text += "字" * n
            for q in range(n):
                rel.append((t + L * q / n, t + L * (q + 1) / n))
            t += L + 0.25
            slots.append({"cue": str(cue), "seg": 0, "a": a0, "b": len(text), "text": "字" * n})
        return slots, rel
    out = {}
    # 1：48+49+50 併片 53 字 1.569 秒、51 13 字 6.186 秒（前後各放兩條正常的條目）
    s1, r1 = mk([(46, 16, 4.0), (47, 14, 3.6), (48, 20, 1.371), (49, 15, 3.417), (50, 18, 0.197), (51, 13, 6.186), (52, 15, 3.9), (53, 12, 3.2)])
    out["case48"] = M.est_suspect_nocut(s1, list(range(len(s1))), r1, 0)
    # 2：75～79 84 字 2.936 秒、80 10 字 17.797 秒
    s2, r2 = mk([(73, 16, 4.1), (74, 14, 3.7), (75, 21, 2.554), (76, 18, 0.191), (77, 23, 5.141), (78, 1, 0.10), (79, 21, 0.191), (80, 10, 17.797),
                 (81, 15, 3.8), (82, 12, 3.1)])
    out["case80"] = M.est_suspect_nocut(s2, list(range(len(s2))), r2, 0)
    # 3：正常（每字 0.2～0.3 秒）不觸發
    s3, r3 = mk([(i, 8 + (i * 7) % 15, (8 + (i * 7) % 15) * (0.2 + 0.01 * (i % 10))) for i in range(1, 16)])
    out["normal"] = M.est_suspect_nocut(s3, list(range(len(s3))), r3, 0)
    return out, s1, s2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--detect-head", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--skill-126", default=SKILL126)
    ap.add_argument("--table", default="")
    a = ap.parse_args()
    a.tmp = os.path.abspath(a.tmp)
    from fake_azure import FakeAzure
    skill, s126 = os.path.abspath(a.skill), os.path.abspath(a.skill_126)
    C, M = load(skill, "new")
    # 3. 防護（單元）
    g, s1, s2 = guard_unit(M)
    TABLE["guard_unit"] = {k: {str(j): w for j, w in v.items()} for k, v in g.items()}
    j48 = set(g["case48"]); j80 = set(g["case80"])
    rec("防護：48+49+50（53 字 1.57 秒）、51（13 字 6.19 秒）的界不切（併片 %s）" % sorted(j48), {2, 3, 4} <= j48, g["case48"])
    # 可疑的條目（76、79：約 20 字估成 0.19 秒；80：10 字 17.8 秒）兩邊的界都不切；77、78 的估計合理，77｜78 照切
    rec("防護：75～79（84 字 2.94 秒）、80（10 字 17.8 秒）：可疑條目 76、79、80 兩邊的界不切（併片 %s）" % sorted(j80), {2, 3, 5, 6, 7} <= j80, g["case80"])
    rec("防護：正常的估計（每字 0.2～0.3 秒）不觸發", not g["normal"], g["normal"])
    srv = FakeAzure(K1).start()
    srv.truth = []      # 假 Azure 每次合成 append 一份每個字的真值（timing["truth"]）
    try:
        fx = os.path.join(a.tmp, "fx")
        shutil.rmtree(fx, ignore_errors=True)
        os.makedirs(a.tmp, exist_ok=True)
        shutil.copytree(a.fixture, fx, ignore=shutil.ignore_patterns(".tts-polyphone", "fixed", "fxa-*"))
        truth = json.load(open(os.path.join(fx, "azlong-truth.json"), encoding="utf-8"))
        R = Run(a, srv, fx, os.path.join(a.tmp, "home"), dict(TIMING, pause_after=truth["pause_after"]))
        before = {f: sha(os.path.join(fx, f)) for f in os.listdir(fx) if os.path.isfile(os.path.join(fx, f))}
        rc, out, err = R.P(skill, "media", "import", R.mp4, azure=False)
        rec("匯入素材", rc == 0, (out + err)[-200:])
        lines = [ln for ln in open(a.detect_head, encoding="utf-8").read().splitlines() if ln.startswith(("#", "unit\t"))]
        os.makedirs(os.path.join(R.d, "report"), exist_ok=True)
        with open(os.path.join(R.d, "report", "detect.tsv"), "wb") as f:
            f.write(("\n".join(lines) + "\n").encode("utf-8"))
        # 確認的讀音（SSML 會包 phoneme）：每段第一個「重」「調」「數」
        text = open(os.path.join(R.d, STEM + ".txt"), encoding="utf-8").read()
        CONF = {"重": ("ㄓㄨㄥˋ", "眾"), "調": ("ㄊㄧㄠˊ", "條"), "數": ("ㄕㄨˋ", "樹")}
        R.conf = os.path.join(a.tmp, "confirmed.tsv")
        rowsc = []
        for ch, (rd, rp) in CONF.items():
            at = 0
            for k in range(3):
                p_ = text.find(ch, at)
                if p_ < 0:
                    break
                rowsc.append("%d\t%s\t%s\t%s" % (p_, ch, rd, rp)); at = p_ + 120
        with open(R.conf, "w", encoding="utf-8", newline="\n") as f:
            f.write("位置\t字\t讀音\t替換\n" + "\n".join(rowsc) + "\n")
        TABLE["confirmed"] = len(rowsc)
        # 1. 1.2.6
        n0 = len(srv.synth_requests())
        r6 = R.fix(s126, "c-126")
        n6 = len(srv.synth_requests())
        t6 = list(srv.truth)
        p6 = R.dry(s126)
        ab6, avg6 = absurd(p6.get("cues", []))
        for r in r6["rows"]:
            r["_L"] = r["new_len"]
        C6, M6 = load(s126, "126")
        adir = os.path.join(fx, ".tts-polyphone", "cache", "azure")
        bad6, ns6, np6 = content(M6, adir, t6, truth["cues"], False)
        TABLE["126"] = {"rc": r6["rc"], "requests": n6 - n0, "preview_absurd": ab6, "preview_nofit": p6.get("nofit"), "content_bad": bad6,
                        "pieces": len({r["piece"] for r in r6["rows"]}), "line": next((ln for ln in r6["out"].splitlines() if ln.startswith(("OK media", "NO-FIT"))), "")[:300]}
        rec("重現（1.2.6）：預覽的長度和字數比不合理 %d 片（每字平均 %.3f 秒；%s）、放不下 %d 條；執行 exit %d；切出來的片內容不對 %d/%d 片（最多差 %d 字）" % (
            len(ab6), avg6, ab6[:4], len(p6.get("nofit") or []), r6["rc"], len(bad6), np6, max((d for _, d in bad6), default=0)),
            ns6 == len(truth["seeds"]) and (ab6 or p6.get("nofit")) and bad6, TABLE["126"]["line"])
        # 2. 1.2.7（同一份快取）
        r7 = R.fix(skill, "c-127")
        n7 = len(srv.synth_requests())
        ests = []
        for jf in os.listdir(os.path.join(fx, ".tts-polyphone", "cache", "azure")):
            if jf.endswith(".json"):
                ests.append(json.load(open(os.path.join(fx, ".tts-polyphone", "cache", "azure", jf), encoding="utf-8")).get("est"))
        nph = sum(len(re.findall(r"<phoneme ", x.get("ssml") or "")) for x in srv.synth_requests())
        rec("確認的讀音 %d 處：送出的 SSML 有 phoneme（%d 處）" % (len(rowsc), nph), rowsc and nph >= len(rowsc))
        rec("1.2.7：同一份快取、沒有再送 Azure（%d 個請求）、快取的字級時間在本機重估成 est 3（%s）" % (n7 - n6, sorted(set(map(str, ests)))),
            n7 == n6 and ests and all(e == 3 for e in ests))
        p7 = R.dry(skill)
        ab7, avg7 = absurd(p7.get("cues", []))
        for r in r7["rows"]:
            r["_L"] = r["new_len"]
        bad7, ns7, np7 = content(M, adir, t6, truth["cues"], True)
        TABLE["127"] = {"rc": r7["rc"], "preview_absurd": ab7, "preview_nofit": p7.get("nofit"), "content_bad": bad7,
                        "pieces": len({r["piece"] for r in r7["rows"]}), "merged": p7.get("merged"),
                        "line": next((ln for ln in r7["out"].splitlines() if ln.startswith(("OK media", "NO-FIT"))), "")[:300]}
        nfp = os.path.join(R.d, STEM + ".fix-nofit.json")
        nf7 = [n["cue"] for n in json.load(open(nfp, encoding="utf-8"))["nofit"]] if r7["rc"] == 1 and os.path.isfile(nfp) else []
        rec("1.2.7：預覽沒有長度不合理的片（每字平均 %.3f 秒）、放不下 0；執行 exit 0" % avg7, not ab7 and not p7.get("nofit") and r7["rc"] == 0,
            (ab7, p7.get("nofit"), TABLE["127"]["line"][:200]))
        rec("1.2.7：預覽與執行列出的放不下條目相同（%s）" % (nf7 or "沒有"), [n["cue"] for n in p7.get("nofit") or []] == nf7, ([n["cue"] for n in p7.get("nofit") or []], nf7))
        nrow = len(r7["rows"])
        npc = len({r["piece"] for r in r7["rows"]})
        rec("1.2.7：切出來的片內容對（%d 段 %d 片；多或少字的 %d 片，最多差 %d 字；1.2.6 是 %d/%d 片、最多差 %d 字）" % (
            ns7, np7, len(bad7), max((d for _, d in bad7), default=0), len(bad6), np6, max((d for _, d in bad6), default=0)),
            ns7 == len(truth["seeds"]) and len(bad7) <= max(1, np7 // 10) and all(d <= 2 for _, d in bad7) and len(bad7) < len(bad6), bad7)
        pv = {c["cue"]: c["piece"].split("+")[0] for c in p7.get("cues", [])}
        ex = {r["cue"]: r["piece"] for r in r7["rows"]}
        rec("1.2.7：預覽和執行每條所在的片相同（%d 條）" % nrow, pv == ex, [(c, pv.get(c), ex.get(c)) for c in ex if pv.get(c) != ex.get(c)][:6])
        pl = {}
        for c in p7.get("cues", []):
            pl.setdefault(c["piece"].split("+")[0], c["piece_new"])
        exl = {}
        for r in r7["rows"]:
            exl[r["piece"]] = exl.get(r["piece"], 0.0) + float(r["new_len"])
        dl = [round(abs(pl[p] - exl[p]), 3) for p in exl if p in pl]
        TABLE["preview_vs_run"] = dl
        rec("1.2.7：預覽的每片新長和執行差 ≤ 0.30 秒（最大 %.3f）" % max(dl or [0]), dl and max(dl) <= 0.30, dl)
        after = {f: sha(os.path.join(fx, f)) for f in before}
        rec("原影片、原字幕逐位元組不變", before == after)
    finally:
        srv.stop()
    if a.table:
        with open(a.table, "w", encoding="utf-8") as f:
            json.dump(TABLE, f, ensure_ascii=False, indent=1)
    bad = [n for n, ok in RESULTS if not ok]
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if not bad else "FAIL", len(RESULTS), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
