#!/usr/bin/env python3
"""tts-polyphone 1.1.0 media fix 驗收（A 修正稿、C 整支重配音；用 make_media_fixture.py 的素材，素材先複製到 --tmp，原素材不動）

離線（只要 ffmpeg；不呼叫 TTS）：
  python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_fix.py --fixture <素材目錄> --tmp <暫存目錄>
    A：6 種字幕格式都產得出（條數、原文欄、替換稿＝apply、apply 沒有 ERR）、Azure SSML 讀得回；--mode b；--dry-run（不合成、不連網）；
    fixed/ 不覆蓋（-2、--force）；詞表改了會提示重算；Azure 的 C：1.1.x 只有 dry-run（exit 2）、1.2.0 沒有金鑰時 exit 5；media.py 裡沒有 Azure 端點；原檔 SHA 不變
連網（edge-tts 合成；detect 要 g2pW 模型）：加 --net --model <G2PWModel 目錄>，在有臨時套件的環境跑：
  uv run --no-project --python 3.12 --with g2pw==0.1.2 --with "transformers<5" --with onnxruntime --with torch --with edge-tts==7.3.1 --with librosa \\
      python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_fix.py --fixture <素材目錄> --tmp <暫存目錄> --net --model <G2PWModel 目錄>
    測的項目：修正計畫＝L1 唸錯處＋詞表涵蓋處；C（比對到的 HsiaoChen +0%）；變體 (e) 的借空檔／單段加速／延長畫面與 --no-extend；
    換聲音（HsiaoYu）、只有音檔；改詞表只重產有變的段；背景聲提示與 --narration-only
"""
import argparse, csv, glob, hashlib, importlib.util, json, os, re, shutil, subprocess, sys
import xml.dom.minidom

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.1.0")
RESULTS = []
ALIGN = []   # 1.2.2 起 C 預設「每條字幕起點不動」：這支測的是段對齊（1.1.0～1.2.1 的行為），skill 有 --align 時明確加 --align segment
FMTS = ("srt", "vtt", "ass", "ssa", "sbv", "lrc")


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def tsv(p):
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


def load_core(skill):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("tts_core_fixtest", os.path.join(skill, "scripts", "polyphone.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path], capture_output=True).stdout
    return json.loads(out.decode("utf-8", "replace") or "{}")


def framemd5(path):
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:v", "-c", "copy", "-f", "framemd5", "-"], capture_output=True).stdout
    return [ln for ln in out.decode("utf-8", "replace").splitlines() if ln and not ln.startswith("#")]


def masked(doc):
    """字幕檔每一行，時間欄位換成 #（比「時間以外的位元組都沒變」）"""
    out = []
    for k, ln in enumerate(doc.lines):
        ps = sorted((p for p in doc.pieces.get(k, ()) if p.kind == "time"), key=lambda p: p.a)
        buf, at = [], 0
        for p in ps:
            buf.append(ln[at:p.a]); buf.append("#"); at = p.b
        buf.append(ln[at:])
        out.append("".join(buf) + doc.eols[k])
    return out


def subs_check(C, P, orig, new, dur, enc=None):
    """新字幕：同一個解析器讀得回、條數與文字和輸入相同、時間遞增、不超過成品長度、格式／編碼／BOM 相同、時間以外的位元組不變、check 0 命中"""
    d0, d1 = C.sub_load(orig, enc), C.sub_load(new, enc)
    c0, c1 = sorted(d0.cues, key=lambda c: c.order), sorted(d1.cues, key=lambda c: c.order)
    why = []
    if (d0.fmt, d0.enc, d0.bom) != (d1.fmt, d1.enc, d1.bom):
        why.append("格式／編碼不同")
    if [c.text for c in c0] != [c.text for c in c1]:
        why.append("條數或文字不同（%d／%d）" % (len(c0), len(c1)))
    st = [c.start for c in d1.cues]
    if any(b < a - 1e-6 for a, b in zip(st, st[1:])) or any(c.end is not None and c.end < c.start for c in d1.cues):
        why.append("時間沒有遞增")
    if any(c.start > dur + 1e-3 or (c.end is not None and c.end > dur + 0.011) for c in d1.cues):
        why.append("時間超過成品長度 %.3f" % dur)
    if masked(d0) != masked(d1):
        why.append("時間以外的位元組變了")
    rc, out, _ = P("check", new)
    if rc != 0 or not re.match(r"CHECK 1 \d+ 0", out):
        why.append("check：%s" % out.strip()[:80])
    return not why, "；".join(why) or "%d 條" % len(c1)


def onsets_ok(P, prod, subs, segs_tsv, wd):
    """成品重新匯入（同一套靜音偵測）→ 每段第一句的語音起點與報告的放置點差 ≤ 150 ms"""
    rc, out, err = P("--workdir", wd, "media", "import", prod, "--subs", subs)
    if rc:
        return False, (out + err)[-200:]
    stem = os.path.splitext(os.path.basename(prod))[0]
    ss = {int(r["sent"]): float(r["start"]) for r in tsv(os.path.join(wd, "media", stem, stem + ".sentences.tsv"))}
    diffs = [abs(ss[int(r["sents"].split("-")[0])] - float(r["place"])) for r in tsv(segs_tsv)]
    return max(diffs) <= 0.15, "最大 %.0f ms（%s）" % (1000 * max(diffs), "、".join("%.0f" % (1000 * x) for x in diffs))


def has_edge_tts():
    p = subprocess.run([sys.executable, "-I", "-c", "import edge_tts"], capture_output=True)
    return p.returncode == 0


def offline(P, C, fx, tmp):
    root = os.path.join(fx, ".tts-polyphone", "media")
    d = os.path.join(root, "fx-base")
    orig_files = sorted(f for f in os.listdir(fx) if os.path.isfile(os.path.join(fx, f)))
    before = {f: sha(os.path.join(fx, f)) for f in orig_files}
    # A：6 種字幕格式
    for fmt in FMTS:
        rc, out, err = P("media", "import", os.path.join(fx, "fx-base.mp4"), "--subs", os.path.join(fx, "fx-base." + fmt))
        o = os.path.join(tmp, "fixed-" + fmt)
        rc, out, err = P("media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "a", "--verify", "none", "--out", o)
        text = open(os.path.join(d, "fx-base.txt"), encoding="utf-8").read()
        ok = rc == 0 and os.path.isfile(os.path.join(o, "fx-base.tts.txt"))
        why = (out + err)[-200:] if not ok else ""
        if ok:
            cues_in = tsv(os.path.join(d, "fx-base.cues.tsv"))
            fc = tsv(os.path.join(o, "fx-base.fix-cues.tsv"))
            doc = C.sub_load(os.path.join(fx, "fx-base." + fmt))
            tts = open(os.path.join(o, "fx-base.tts.txt"), encoding="utf-8").read()
            ap = os.path.join(tmp, "apply-%s.txt" % fmt)
            rc2, out2, _ = P("apply", os.path.join(d, "fx-base.txt"), ap)
            ok = (len(fc) == len(cues_in) == len(doc.cues) and [r["text"] for r in fc] == [c.text for c in doc.cues]
                  and len(tts) == len(text) and rc2 == 0 and not out2.startswith("ERR") and tts == open(ap, encoding="utf-8").read()
                  and all(r["changed"] == ("1" if r["send"] != r["text"] else "0") for r in fc))
            why = "條目 %d／輸入 %d；替換稿 %d 字、與 apply %s" % (len(fc), len(doc.cues), len(tts), "相同" if rc2 == 0 and tts == open(ap, encoding="utf-8").read() else "不同")
        rec("A fx-base＋%s：fix-cues 條數＝輸入、原文欄＝字幕文字、替換稿等長且＝apply（沒有 ERR）" % fmt, ok, why)
    # A：Azure SSML 讀得回
    o = os.path.join(tmp, "fixed-azure")
    rc, out, err = P("media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "a", "--engine", "azure", "--verify", "none", "--out", o)
    ok, why = rc == 0, (out + err)[-200:]
    if ok:
        s = open(os.path.join(o, "fx-base.ssml"), encoding="utf-8").read()
        dom = xml.dom.minidom.parseString(s.encode("utf-8"))
        sents = ["".join(n.data if n.nodeType == n.TEXT_NODE else "".join(x.data for x in n.childNodes) for n in el.childNodes)
                 for el in dom.getElementsByTagName("s")]
        want = [r["text"] for r in tsv(os.path.join(d, "fx-base.sentences.tsv"))]
        phs = [el.getAttribute("ph") for el in dom.getElementsByTagName("phoneme")]
        syl_ok = all(C.SAPI_SYL.fullmatch(x) for p in phs for x in p.split())
        comments = re.findall(r"<!-- cue ([\d-]+) -->", s)
        ok = sents == want and phs and syl_ok and len(comments) >= 1
        why = "%d 句 <s>、%d 個 phoneme、cue 註解 %s" % (len(sents), len(phs), comments)
    rec("A --engine azure：SSML 能被 minidom 讀回、<s> 文字＝原文句子、phoneme 都是合法 sapi 注音、每段有 <!-- cue … --> 註解", ok, why)
    # --mode b
    rc, out, _ = P("media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "b")
    rec("--mode b：exit 2、印說明（不提供、改用 a／c）", rc == 2 and "不提供" in out and "--mode a" in out and "--mode c" in out, out[:80])
    # --dry-run：不合成、不連網
    cache = os.path.join(root, "cache")
    cbefore = sorted(glob.glob(os.path.join(cache, "*"))) if os.path.isdir(cache) else []
    fixed = os.path.join(fx, "fixed")
    fbefore = sorted(os.listdir(fixed)) if os.path.isdir(fixed) else []
    rc, out, err = P("media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "c", *ALIGN, "--dry-run")
    pv = os.path.join(d, "fx-base.fix-preview.md")
    md = open(pv, encoding="utf-8").read() if os.path.isfile(pv) else ""
    ok = rc == 0 and "沒有合成、沒有連網" in out and "| 段 |" in md and "要送出的字數" in md
    rec("--dry-run（C、edge-tts）：exit 0、預覽有字數與各段長度差／排法表", ok, out[:160])
    rc, out, err = P("media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "c", "--engine", "azure", "--dry-run")
    ssml = os.path.join(d, "fx-base.fix-preview.ssml")
    ok = rc == 0 and "SSML" in out and os.path.isfile(ssml) and xml.dom.minidom.parse(ssml) is not None
    rec("--dry-run（C、azure）：SSML 與字元數、SSML 讀得回", ok, out[:160])
    cafter = sorted(glob.glob(os.path.join(cache, "*"))) if os.path.isdir(cache) else []
    fafter = sorted(os.listdir(fixed)) if os.path.isdir(fixed) else []
    rec("--dry-run：沒有合成（快取沒變）、fixed/ 沒有新檔%s" % ("；這個環境沒有 edge-tts，合成或連網都不可能" if not has_edge_tts() else ""),
        cbefore == cafter and fbefore == fafter, "快取 %d→%d、fixed %d→%d" % (len(cbefore), len(cafter), len(fbefore), len(fafter)))
    rc, out, _ = P("media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "c", "--engine", "azure")
    sk = os.path.dirname(os.path.dirname(P.py))        # 這次測的 skill（--skill）
    if os.path.isfile(os.path.join(sk, "scripts", "azure_tts.py")):
        # 1.2.0 起 C 可以用 Azure：沒有金鑰（暫存共用區、非互動）→ exit 5，什麼都沒送（整條流程在 tests/azure/test_azure.py 用假伺服器驗）
        rec("C 用 Azure（1.2.0；沒有金鑰、非互動）：exit 5、說明怎麼設定金鑰", rc == 5 and "金鑰" in out, out[:120])
    else:
        rec("C 用 Azure（不是 dry-run）：exit 2、說明 1.1.0 只有 dry-run", rc == 2 and "dry-run" in out, out[:120])
    src = open(os.path.join(sk, "scripts", "media.py"), encoding="utf-8").read().replace("http://www.w3.org/2001/10/synthesis", "")  # SSML 命名空間不是連線
    hit = re.findall(r"https?://\S+|tts\.speech\.microsoft|cognitiveservices|urllib|import requests|requests\.(?:get|post|Session)|aiohttp", src)
    rec("media.py 沒有任何 Azure 端點或 HTTP 呼叫（1.2.0 起連線都在 scripts/azure_tts.py）", not hit, hit[:3])
    # fixed/ 不覆蓋
    rc1, out1, _ = P("media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "a", "--verify", "none")
    first = {f: sha(os.path.join(fixed, f)) for f in os.listdir(fixed)}
    rc2, out2, _ = P("media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "a", "--verify", "none")
    kept = all(sha(os.path.join(fixed, f)) == h for f, h in first.items())
    rec("fixed/ 已有同名檔：第二次改用 fx-base-2.*、第一次的檔不變", rc1 == rc2 == 0 and kept and os.path.isfile(os.path.join(fixed, "fx-base-2.tts.txt"))
        and "fx-base-2" in out2, out2[-120:])
    open(os.path.join(fixed, "fx-base.tts.txt"), "w", encoding="utf-8").write("x")
    rc3, out3, _ = P("media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "a", "--verify", "none", "--force")
    rec("--force：覆蓋同名檔（不另取新名）", rc3 == 0 and open(os.path.join(fixed, "fx-base.tts.txt"), encoding="utf-8").read() != "x"
        and not os.path.isfile(os.path.join(fixed, "fx-base-3.tts.txt")))
    rec("fixed/ 沒有留下暫存子資料夾", not [f for f in os.listdir(fixed) if f.endswith(".part")])
    # 詞表改了 → 提示重算
    lex = os.path.join(tmp, "project-lexicon.tsv")
    open(lex, "w", encoding="utf-8").write(C.LEX_HEADER + "\n")
    P("--lexicon", lex, "media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "a", "--verify", "none", "--out", os.path.join(tmp, "fixed-lex"))
    open(lex, "a", encoding="utf-8").write("檔案\t擋案\tㄉㄤˇ ㄢˋ\t-\t*\tconfirmed-wrong\t測試\t-\n")
    rc, out, _ = P("--lexicon", lex, "media", "fix", os.path.join(fx, "fx-base.mp4"), "--mode", "a", "--verify", "none", "--out", os.path.join(tmp, "fixed-lex"))
    plan = tsv(os.path.join(d, "fx-base.fix.tsv"))
    rec("改詞表後重跑：印 NOTE 詞表改過、修正計畫已重算（多了「檔案」）", rc == 0 and "NOTE 詞表" in out and "已重算" in out
        and any(r["src"] == "檔案" and r["source"] == "lexicon:project" for r in plan), out[:200])
    head = open(os.path.join(d, "fx-base.fix.tsv"), encoding="utf-8").read().splitlines()[:6]
    rec("fix.tsv 檔頭有 lexicon_sha256、text_sha256；欄位＝句號、字位置、原字、讀音、替換字、修法、來源",
        any(h.startswith("# lexicon_sha256: ") for h in head) and any(h.startswith("# text_sha256: ") for h in head)
        and list(plan[0].keys())[:10] == ["sent", "pos", "sent_pos", "len", "src", "reading", "dst", "fix", "source", "note"])
    after = {f: sha(os.path.join(fx, f)) for f in orig_files}
    rec("原影片、原字幕逐位元組不變", before == after)


def segs_of(o, stem):
    return tsv(os.path.join(o, stem + ".fix-segments.tsv"))


def online(P, C, fx, tmp, model, truth):
    root = os.path.join(fx, ".tts-polyphone", "media")
    path = lambda s: os.path.join(fx, s + (".m4a" if s == "fx-audio" else ".mp4"))
    orig_files = sorted(f for f in os.listdir(fx) if os.path.isfile(os.path.join(fx, f)))
    before = {f: sha(os.path.join(fx, f)) for f in orig_files}
    for s in ("fx-base", "fx-e", "fx-audio", "fx-bg"):
        P("media", "import", path(s), "--subs", os.path.join(fx, s + ".srt"))
        d = os.path.join(root, s)
        rc, out, err = P("--workdir", os.path.join(fx, ".wd"), "detect", os.path.join(d, s + ".txt"), "--out", os.path.join(d, "report", "detect.tsv"),
                         "--moe", "none", "--model", model)
        if rc:
            rec("detect %s" % s, False, (out + err)[-300:])
    txt_sha = {s: sha(os.path.join(root, s, s + ".txt")) for s in ("fx-base", "fx-e", "fx-audio", "fx-bg")}
    rc, out, _ = P("media", "voice", path("fx-base"))
    rc, out, _ = P("media", "verify", path("fx-base"))
    d = os.path.join(root, "fx-base")
    # 〔修正計畫〕修正計畫＝L1 唸錯處＋詞表涵蓋處
    vr = tsv(os.path.join(d, "report", "verify.tsv"))
    wrong = {int(r["page_pos"]) for r in vr if r["level"] == "L1" and r["tier"] in ("exact", "clear") and r["pred"] != r["expected"]}
    rc, out, _ = P("media", "fix", path("fx-base"), "--mode", "a", "--out", os.path.join(tmp, "ac1"))
    plan = tsv(os.path.join(d, "fx-base.fix.tsv"))
    text = open(os.path.join(d, "fx-base.txt"), encoding="utf-8").read()
    _, hits = C.substitute([r for r in C.lexicon_rows(argparse.Namespace(layers=list(C.LAYERS), lexicon="", policy=""))
                            if r["status"] == C.DEFAULT_STATUS], text)
    lexcov = {i + k for i, r in hits for k in range(len(r["src"]))}
    cov = {int(r["pos"]) + k for r in plan for k in range(int(r["len"]))}
    rec("修正計畫：修正計畫涵蓋的位置＝詞表涵蓋處 ∪ L1 唸錯處（L1 唸錯 %d 處）" % len(wrong), wrong and cov == lexcov | wrong and wrong <= cov,
        "計畫 %d 字、詞表 %d 字、L1 唸錯 %s" % (len(cov), len(lexcov), sorted(wrong)))
    small = os.path.join(tmp, "small-lexicon.tsv")
    open(small, "w", encoding="utf-8").write(C.LEX_HEADER + "\n行號\t杭號\tㄏㄤˊ ㄏㄠˋ\t-\t*\tconfirmed-wrong\t測試\t-\n")
    rc, out, _ = P("--layers", "project", "--lexicon", small, "media", "fix", path("fx-base"), "--mode", "a", "--out", os.path.join(tmp, "ac1-small"))
    plan2 = tsv(os.path.join(d, "fx-base.fix.tsv"))
    cov2 = {int(r["pos"]) + k for r in plan2 for k in range(int(r["len"]))}
    smallcov = {text.find("行號"), text.find("行號") + 1}
    vrows = [r for r in plan2 if r["source"].startswith("verify:")]
    tts2 = open(os.path.join(tmp, "ac1-small", "fx-base.tts.txt"), encoding="utf-8").read()
    rec("修正計畫：詞表只有「行號」時：計畫＝行號 ∪ L1 唸錯處，詞表沒涵蓋的唸錯處來源是 verify、有同音替換字且不在原文裡",
        cov2 == smallcov | wrong and vrows and all(r["dst"] != "-" and r["dst"] not in text and tts2[int(r["pos"])] == r["dst"] for r in vrows),
        [(r["pos"], r["src"], r["dst"], r["source"]) for r in vrows])
    # 〔C（HsiaoChen +0%）〕C（edge-tts、比對到的 HsiaoChen +0%）
    o = os.path.join(tmp, "c-base")
    rc, out, err = P("media", "fix", path("fx-base"), "--mode", "c", *ALIGN, "--out", o)
    print("  " + out.strip().splitlines()[0][:300] if out.strip() else "  " + err[-300:])
    prod = os.path.join(o, "fx-base.mp4")
    ok = rc == 0 and os.path.isfile(prod)
    rec("C（HsiaoChen +0%）：C fx-base：exit 0、自驗沒有唸錯", ok and "唸錯 0" in out, (out + err)[-300:] if not ok else "")
    if ok:
        dur = float(probe(prod)["format"]["duration"])
        rec("C（HsiaoChen +0%）：新字幕（fx-base.srt）", *subs_check(C, P, os.path.join(fx, "fx-base.srt"), os.path.join(o, "fx-base.srt"), dur))
        rec("C（HsiaoChen +0%）：每段起點與語音實際起點差 ≤ 150 ms", *onsets_ok(P, prod, os.path.join(o, "fx-base.srt"), os.path.join(o, "fx-base.fix-segments.tsv"),
                                                        os.path.join(tmp, "wd-c-base")))
        ext = sum(float(r["ext"]) for r in segs_of(o, "fx-base"))
        f0, f1 = framemd5(path("fx-base")), framemd5(prod)
        d0 = float(probe(path("fx-base"))["format"]["duration"])
        rec("C（HsiaoChen +0%）：沒有延長畫面時：影片串流逐框相同（framemd5）、時長差 ≤ 1 框", ext == 0 and f0 == f1 and abs(dur - d0) <= 1 / 30.0 + 1e-6,
            "延長 %.3f、%d 框、時長 %.3f／%.3f" % (ext, len(f1), dur, d0))
        rep = open(os.path.join(o, "fx-base.fix-report.md"), encoding="utf-8").read()
        rec("C（HsiaoChen +0%）：報告有成品 L1 抽驗結果，而且全部通過", "## 成品 L1 抽驗" in rep and re.search(r"同一段音：(\d+)/\1 句", rep) and re.search(r"逐處把關：(\d+)/\1 處", rep))
    # 〔時間排法（變體 e）〕變體 (e)
    ve = ["--voice", "zh-TW-HsiaoChenNeural", "--rate", "+0%"]
    o = os.path.join(tmp, "c-e-noext")
    rc, out, _ = P("media", "fix", path("fx-e"), "--mode", "c", *ALIGN, "--no-extend", "--out", o, *ve)
    rec("時間排法（變體 e）：--no-extend：列出放不下的段、exit 1、沒有產出", rc == 1 and "放不下" in out and "第 2 段" in out and not (os.path.isdir(o) and os.listdir(o)), out[:200])
    o = os.path.join(tmp, "c-e")
    rc, out, err = P("media", "fix", path("fx-e"), "--mode", "c", *ALIGN, "--out", o, *ve)
    print("  " + (out.strip().splitlines() or [err[-300:]])[0][:300])
    prod = os.path.join(o, "fx-e.mp4")
    if rc == 0 and os.path.isfile(prod):
        sg = segs_of(o, "fx-e")
        how = [r["how"] for r in sg]
        ext = sum(float(r["ext"]) for r in sg)
        sp = [float(r["tempo"]) for r in sg]
        rec("時間排法（變體 e）：變體 (e)：借空檔、單段加速、加速＋延長畫面都觸發，速度都 ≤ 1.08", "借空檔" in how and "單段加速" in how and "加速＋延長畫面" in how
            and max(sp) <= 1.08 + 1e-6, list(zip(how, sp)))
        d0, d1 = float(probe(path("fx-e"))["format"]["duration"]), float(probe(prod)["format"]["duration"])
        rec("時間排法（變體 e）：總長＝原長＋報告的延長量（±1 框）", abs(d1 - (d0 + ext)) <= 1 / 30.0 + 1e-6, "%.3f＋%.3f＝%.3f；成品 %.3f" % (d0, ext, d0 + ext, d1))
        rec("時間排法（變體 e）：延長處是前一格的複本", *freeze_ok(prod, sg))
        rec("時間排法（變體 e）：新字幕（fx-e.srt）", *subs_check(C, P, os.path.join(fx, "fx-e.srt"), os.path.join(o, "fx-e.srt"), d1))
        rec("時間排法（變體 e）：每段起點與語音實際起點差 ≤ 150 ms", *onsets_ok(P, prod, os.path.join(o, "fx-e.srt"), os.path.join(o, "fx-e.fix-segments.tsv"),
                                                        os.path.join(tmp, "wd-c-e")))
    else:
        rec("時間排法（變體 e）：變體 (e) C", False, (out + err)[-300:])
    # 〔換聲音與只有音檔〕換聲音（HsiaoYu）、只有音檔
    o = os.path.join(tmp, "c-yu")
    rc, out, err = P("media", "fix", path("fx-base"), "--mode", "c", *ALIGN, "--voice", "zh-TW-HsiaoYuNeural", "--rate", "+0%", "--out", o)
    print("  " + (out.strip().splitlines() or [err[-300:]])[0][:300])
    prod = os.path.join(o, "fx-base.mp4")
    if rc == 0 and os.path.isfile(prod):
        rep = open(os.path.join(o, "fx-base.fix-report.md"), encoding="utf-8").read()
        rec("換聲音與只有音檔：HsiaoYu：exit 0、自驗沒有唸錯、報告標「未校準」（clear 降為試聽）", "唸錯 0" in out and "未校準" in rep)
        dur = float(probe(prod)["format"]["duration"])
        rec("換聲音與只有音檔：HsiaoYu 新字幕", *subs_check(C, P, os.path.join(fx, "fx-base.srt"), os.path.join(o, "fx-base.srt"), dur))
        rec("換聲音與只有音檔：HsiaoYu 每段起點與語音實際起點差 ≤ 150 ms", *onsets_ok(P, prod, os.path.join(o, "fx-base.srt"), os.path.join(o, "fx-base.fix-segments.tsv"),
                                                                 os.path.join(tmp, "wd-c-yu")))
        sg = segs_of(o, "fx-base")
        ext = sum(float(r["ext"]) for r in sg)
        d0 = float(probe(path("fx-base"))["format"]["duration"])
        if ext:
            rec("換聲音與只有音檔：HsiaoYu 延長畫面：總長＝原長＋延長量（±1 框）、延長處是前一格的複本",
                abs(dur - (d0 + ext)) <= 1 / 30.0 + 1e-6 and freeze_ok(prod, sg, moving=False)[0],
                "延長 %.3f、成品 %.3f；%s（fx-base 是靜態畫面）" % (ext, dur, freeze_ok(prod, sg, moving=False)[1]))
        else:
            rec("換聲音與只有音檔：HsiaoYu 沒有延長：影片串流逐框相同", framemd5(path("fx-base")) == framemd5(prod))
    else:
        rec("換聲音與只有音檔：HsiaoYu C", False, (out + err)[-300:])
    o = os.path.join(tmp, "c-audio")
    rc, out, err = P("media", "fix", path("fx-audio"), "--mode", "c", *ALIGN, "--out", o)
    print("  " + (out.strip().splitlines() or [err[-300:]])[0][:300])
    prod = os.path.join(o, "fx-audio.m4a")
    if rc == 0 and os.path.isfile(prod):
        pi = probe(prod)
        dur = float(pi["format"]["duration"])
        rec("換聲音與只有音檔：只有音檔：輸出 m4a（沒有影像軌、取樣率與聲道照原檔）、沒有 mp4",
            not any(s["codec_type"] == "video" for s in pi["streams"]) and not glob.glob(os.path.join(o, "*.mp4"))
            and [(s["sample_rate"], s["channels"]) for s in pi["streams"]] == [(s["sample_rate"], s["channels"]) for s in probe(path("fx-audio"))["streams"]])
        rec("換聲音與只有音檔：只有音檔 新字幕", *subs_check(C, P, os.path.join(fx, "fx-audio.srt"), os.path.join(o, "fx-audio.srt"), dur))
        rec("換聲音與只有音檔：只有音檔 每段起點與語音實際起點差 ≤ 150 ms", *onsets_ok(P, prod, os.path.join(o, "fx-audio.srt"), os.path.join(o, "fx-audio.fix-segments.tsv"),
                                                                 os.path.join(tmp, "wd-c-audio")))
    else:
        rec("換聲音與只有音檔：只有音檔 C", False, (out + err)[-300:])
    # 〔只重產有變的段〕改詞表後重跑：只有含改動的段重新合成
    lex = os.path.join(tmp, "ac6-lexicon.tsv")
    open(lex, "w", encoding="utf-8").write(C.LEX_HEADER + "\n")
    cache = os.path.join(tmp, "ac6-cache")
    o = os.path.join(tmp, "c-ac6")
    rc1, out1, err1 = P("--lexicon", lex, "media", "fix", path("fx-base"), "--mode", "c", *ALIGN, "--cache", cache, "--out", o)
    s1 = [r["synth"] for r in segs_of(o, "fx-base")] if rc1 == 0 else []
    open(lex, "a", encoding="utf-8").write("檔案\t擋案\tㄉㄤˇ ㄢˋ\t-\t*\tconfirmed-wrong\t測試\t-\n")  # 只出現在第 2 段
    rc2, out2, err2 = P("--lexicon", lex, "media", "fix", path("fx-base"), "--mode", "c", *ALIGN, "--cache", cache, "--out", o)
    s2 = [r["synth"] for r in segs_of(o, "fx-base-2")] if rc2 == 0 else []
    rec("只重產有變的段：第一次（空快取）每段都新合成；改詞表（「檔案」只在第 2 段）後重跑：第 1 段用快取、第 2 段重新合成，並提示詞表改過",
        s1 == ["new", "new"] and s2 == ["cache", "new"] and "NOTE 詞表" in out2 and "新合成 1、快取 1" in out2,
        "第一次 %s、第二次 %s；%s" % (s1, s2, (out2 + err2)[:160]))
    # 〔背景聲〕背景聲
    o = os.path.join(tmp, "c-bg")
    rc, out, err = P("media", "fix", path("fx-bg"), "--mode", "c", *ALIGN, "--out", o)
    rep = open(os.path.join(o, "fx-bg.fix-report.md"), encoding="utf-8").read() if rc in (0, 1) and os.path.isfile(os.path.join(o, "fx-bg.fix-report.md")) else ""
    rec("背景聲：背景聲素材（變體 c）：提示原片音樂會被換掉、建議 --narration-only（終端機與報告）", "有背景聲" in err and "--narration-only" in err and "背景聲" in rep,
        err[-200:])
    o = os.path.join(tmp, "c-bg-narr")
    rc, out, err = P("media", "fix", path("fx-bg"), "--mode", "c", *ALIGN, "--narration-only", "--out", o)
    files = sorted(os.listdir(o)) if os.path.isdir(o) else []
    nw = os.path.join(o, "fx-bg.narration.wav")
    rec("背景聲：--narration-only：只輸出旁白音軌（wav）＋字幕與修正稿，沒有影片", rc in (0, 1) and os.path.isfile(nw) and not [f for f in files if f.endswith(".mp4")]
        and not any(s["codec_type"] == "video" for s in probe(nw).get("streams", [])), files)
    after = {f: sha(os.path.join(fx, f)) for f in orig_files}
    rec("背景聲：原影片、原字幕逐位元組不變；匯入的原文稿沒有被改", before == after and all(sha(os.path.join(root, s, s + ".txt")) == h for s, h in txt_sha.items()))


def freeze_ok(prod, sg, moving=True):
    """延長處（凍結點那一格起、延長量那麼多格）和凍結前一格幾乎相同（PSNR ≥ 60 dB；重新編碼後不一定逐位元組相同）；
    moving＝素材每格都在動（變體 (e) 的 testsrc2）：另外要求凍結前後的正常影格彼此不同（< 40 dB），證明比得出差別"""
    import numpy as np
    fps = 30.0
    w, h = 320, 180
    msg = []
    ok = True
    shift = 0
    for r in sg:
        e = float(r["ext"])
        if not e:
            continue
        F = int(round(float(r["freeze_at"]) * fps)) + shift
        N = int(round(e * fps))
        a, b = F - 2, F + N
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", prod, "-vf", "select='between(n,%d,%d)',scale=%d:%d" % (a, b, w, h), "-fps_mode", "passthrough",
                              "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, dtype=np.uint8).reshape(-1, h, w).astype(np.float64)
        psnr = lambda x, y: 99.0 if ((x - y) ** 2).mean() == 0 else 10 * np.log10(255 ** 2 / ((x - y) ** 2).mean())
        ref = fr[1]  # 第 F-1 格
        dup = [psnr(fr[k], ref) for k in range(2, 2 + N)]
        before = psnr(fr[1], fr[0])
        after = psnr(fr[2 + N], fr[1 + N]) if len(fr) > 2 + N else 0.0
        good = len(fr) == N + 3 and min(dup) >= 60 and (not moving or (before < 40 and after < 40))
        ok = ok and good
        msg.append("第 %d 格起 %d 格：和前一格 PSNR 最低 %.1f dB；凍結前 %.1f、凍結後 %.1f dB" % (F, N, min(dup) if dup else 0, before, after))
        shift += N
    return ok, "；".join(msg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--net", action="store_true")
    ap.add_argument("--model", default="")
    a = ap.parse_args()
    tmp = os.path.abspath(a.tmp)
    fx = os.path.join(tmp, "fx")
    shutil.rmtree(fx, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    shutil.copytree(a.fixture, fx, ignore=shutil.ignore_patterns(".tts-polyphone", ".wd", ".home", "fixed"))
    truth = json.load(open(os.path.join(fx, "truth.json"), encoding="utf-8"))
    home = os.path.join(tmp, "home")
    os.environ["TTS_POLYPHONE_HOME"] = home
    P = Runner(os.path.abspath(a.skill), home)
    if "--align" in open(os.path.join(os.path.abspath(a.skill), "scripts", "polyphone.py"), encoding="utf-8").read():
        ALIGN[:] = ["--align", "segment"]
    C = load_core(os.path.abspath(a.skill))
    C.REFS, C.RISK = C.load_refs(C.DEFAULT_REFS), C.load_risk(C.DEFAULT_RISK)
    offline(P, C, fx, tmp)
    if a.net:
        if not a.model:
            raise SystemExit("--net 要 --model <G2PWModel 目錄>")
        online(P, C, fx, tmp, a.model, truth)
    bad = [n for n, ok in RESULTS if not ok]
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if not bad else "FAIL", len(RESULTS), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
