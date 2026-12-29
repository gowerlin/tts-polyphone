#!/usr/bin/env python3
"""tts-polyphone 1.2.8：C「每條字幕起點不動」時，沒有漢字的條目（OK、2026、50%…）原片有人聲、可以唸的要配音

素材：make_nonhan_fixture.py 的輸出（fx-nonhan.mp4／.srt、nonhan-truth.json，13 組，真 edge-tts HsiaoChen −4%）。素材先複製到 --tmp，原素材不動。
detect：--detect-head 只取表頭，另外在原文稿的 4 個多音字（重點、銀行、重要、還是）加列，看自驗的位置對不對得回原文稿。
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 --with librosa python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_nonhan.py \\
      --fixture <素材目錄> --tmp <暫存目錄> --detect-head <任一份 detect.tsv> [--skill <1.2.8 以後>] [--skill-127 <1.2.7>] [--no-net] [--cache <快取>] [--table <json>]
做的事：
  1. 預覽（離線）：要配音的 6 條（英文、數字、%、+；句中與兩句之間）、不配音的 7 條與原因（沒有人聲、相鄰條目的語音拖進來、音效標籤、網址、路徑、只有符號）；
     預覽 JSON 的 nonhan、每條的 kind；詞表替換（--lexicon：OK→歐給）也套到插入的條目
  2. 假 Azure（離線，tests/azure/fake_azure.py）：1.2.7 重現（新影片在那幾條的時間沒有聲音）；1.2.8 有聲音、SSML 送出字幕原文、
     自驗的位置與句子照原文稿（和 1.2.7 相同）、fix-timing.tsv 的 kind、報告與試聽清單
  3. edge-tts（連網；--no-net 略過）：同 2，另外看起點誤差、.tts.txt、和 1.2.7 的自驗判讀相同
"""
import argparse, csv, hashlib, importlib.util, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(HERE, "..", "azure"))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.8")
SKILL127 = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.7")
RESULTS, TABLE = [], {}
VOICE, RATE = "zh-TW-HsiaoChenNeural", "-4%"
STEM = "fx-nonhan"
K1 = "fake-key-nonhan-0001"
DET_WORDS = [("重點", 0, "ㄓㄨㄥˋ"), ("銀行", 1, "ㄏㄤˊ"), ("重要", 0, "ㄓㄨㄥˋ"), ("還是", 0, "ㄏㄞˊ")]
CX = []         # --cache：合成快取放在暫存目錄外（重跑不重送）
WHY = {"voice": "沒有人聲", "tag": "音效標籤", "url": "網址、檔案路徑", "symbol": "只有符號"}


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
    sp = importlib.util.spec_from_file_location("tp_core_n" + tag, os.path.join(skill, "scripts", "polyphone.py"))
    C = importlib.util.module_from_spec(sp); sp.loader.exec_module(C)
    return C


class Runner:
    def __init__(self, skill, home, srv):
        self.py, self.home, self.srv = os.path.join(skill, "scripts", "polyphone.py"), home, srv

    def __call__(self, *args, engine="edge-tts"):
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        for k in ("TTS_POLYPHONE_TEST_OLD_CUT", "TTS_POLYPHONE_TEST_126_CUT", "TTS_POLYPHONE_TEST_127_SNAP", "AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"):
            e.pop(k, None)
        if engine == "azure":
            e.update(TTS_POLYPHONE_AZURE_ENDPOINT=self.srv.url, TTS_POLYPHONE_AZURE_BACKOFF="0.02", AZURE_SPEECH_KEY=K1, AZURE_SPEECH_REGION="eastasia")
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", self.py] + [str(x) for x in args], capture_output=True, env=e)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def decode(path, sr=16000):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", "0:a:0", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4").copy()


def fdb(y, sr=16000):
    import numpy as np
    hop = sr // 100
    n = len(y) // hop
    fr = y[:n * hop].reshape(n, hop)
    return 10 * np.log10((fr * fr).mean(axis=1) + 1e-12)


def write_detect(C, head, d, text):
    """只有表頭的 detect.tsv＋原文稿 4 個多音字的列（g2pw＝expected＝這個詞的讀音）"""
    lines = [ln for ln in open(head, encoding="utf-8").read().splitlines() if ln.startswith(("#", "unit\t"))]
    sents = C.sentences(text)
    rows = []
    for w, k, rd in DET_WORDS:
        p = text.find(w) + k
        n, at, s = next((n, at, s) for n, at, s in sents if at <= p < at + len(s))
        rows.append([STEM, STEM, str(n), str(p - at), str(p), text[p], rd, rd, "g2pw", "-", "-", "-", "-", "-", s.strip(), "g2pw", "-", "-", "-"])
    os.makedirs(os.path.join(d, "report"), exist_ok=True)
    with open(os.path.join(d, "report", "detect.tsv"), "wb") as f:
        f.write(("\n".join(lines + ["\t".join(r) for r in rows]) + "\n").encode("utf-8"))
    return rows


def windows(prod, truth):
    """成品在每條沒有漢字的條目時間內（頭尾各去掉 0.1 秒）最大能量（相對整支最大值 dB）"""
    db = fdb(decode(prod))
    top = float(db.max())
    out = {}
    for c in truth["cues"]:
        if c.get("role") != "X":
            continue
        w = db[int((c["start"] + 0.1) * 100):int((c["end"] - 0.1) * 100)]
        out[c["text"]] = round(float(w.max()) - top, 1) if len(w) else None
    return out


def keep_verify(d, dst):
    src = os.path.join(d, "fix", "report", "verify.tsv")
    if os.path.isfile(src):
        shutil.copyfile(src, dst)
        return tsv(dst)
    return []


def check_run(tag, P, a, fx, d, mp4, truth, text0, det, srt0, engine, outdir, extra=()):
    """1.2.8 的 C：沒有漢字的條目有配音、排法、輸出、自驗的位置"""
    rc, out, err = P("media", "fix", mp4, "--mode", "c", "--engine", engine, "--rate=" + RATE, "--voice", VOICE, "--out", outdir, *CX, *extra, engine=engine)
    tp = os.path.join(outdir, STEM + ".fix-timing.tsv")
    rows = tsv(tp) if os.path.isfile(tp) else []
    prod = os.path.join(outdir, STEM + ".mp4")
    rec("%s：exit %d、產出成品、沒有 NO-FIT；摘要行寫「沒有漢字的條目配音 6 條（沒有配音 7 條）」" % (tag, rc),
        rc in (0, 1) and os.path.isfile(prod) and "NO-FIT" not in out and "沒有漢字的條目配音 6 條（沒有配音 7 條）" in out, (out + err)[-400:])
    if not rows:
        return None
    dub = [c for c in truth["cues"] if c.get("role") == "X" and c["expect"] == "dub"]
    lat = {r["cue"]: r for r in rows if r.get("kind") == "latin"}
    TABLE[tag + "_latin"] = [{k: r[k] for k in ("cue", "text", "orig_start", "orig_len", "avail", "new_len", "tempo", "how", "place", "cut", "tail_check")} for r in lat.values()]
    rec("%s：fix-timing.tsv 的 kind＝latin 剛好是要配音的 6 條（%s），其他都是 han" % (tag, "、".join(r["text"] for r in lat.values())),
        sorted(r["text"] for r in lat.values()) == sorted(c["text"] for c in dub) and all(r["kind"] in ("han", "latin") for r in rows))
    err_ = []
    for c in dub:
        r = next((r for r in lat.values() if r["text"] == c["text"]), None)
        if r is not None:
            err_.append((c["text"], round(1000 * (float(r["place"]) - max(c["onset"], c["word_start"])))))
    TABLE[tag + "_onset_ms"] = err_
    rec("%s：配音的非漢字條目新語音起點＝原片的語音起點（誤差 ≤ 50 ms；%s）" % (tag, "、".join("%s %+d" % x for x in err_)),
        len(err_) == len(dub) and all(abs(e) <= 50 for _, e in err_))
    w = windows(prod, truth)
    TABLE[tag + "_windows_db"] = w
    sk = [c for c in truth["cues"] if c.get("role") == "X" and c["expect"] != "dub" and c["text"] != "Bye"]
    rec("%s：成品在配音的條目時間有聲音（%s）、不配音的沒有聲音（%s）" % (
        tag, "、".join("%s %.0f dB" % (c["text"], w[c["text"]]) for c in dub), "、".join("%s %.0f" % (c["text"], w[c["text"]]) for c in sk)),
        all(w[c["text"]] > -25 for c in dub) and all(w[c["text"]] < -40 for c in sk))
    rec("%s：字幕檔沿用原檔（逐位元組相同）" % tag, sha(os.path.join(outdir, STEM + ".srt")) == srt0)
    rep = open(os.path.join(outdir, STEM + ".fix-report.md"), encoding="utf-8").read()
    lst = rep[rep.find("### 試聽清單"):]
    rec("%s：報告有〈沒有漢字的條目〉（配音 6 條、沒有配音 7 條的原因）、試聽清單列出配音的 6 條" % tag,
        "### 沒有漢字的條目（1.2.8）" in rep and "沒有配音（7 條" in rep and all("「%s」" % c["text"] in lst for c in dub))
    vm = json.load(open(os.path.join(d, "fix", "report", "verify-meta.json"), encoding="utf-8"))
    nh = ((vm.get("media_fix") or {}).get("cues") or {}).get("nonhan") or {}
    rec("%s：verify-meta.json 的 nonhan（配音 %d、沒有配音 %d）" % (tag, len(nh.get("dubbed", [])), len(nh.get("skipped", []))),
        len(nh.get("dubbed", [])) == 6 and len(nh.get("skipped", [])) == 7)
    vr = keep_verify(d, os.path.join(a.tmp, tag + "-verify.tsv"))
    key = {(r[4], r[3], r[2]) for r in det}
    rec("%s：自驗 %d 處的位置、句子是原文稿的（page_pos 的字對得上、和 detect 相同）、送出的句子欄是原文稿的句子" % (tag, len(vr)),
        len(vr) == len(det) and all(text0[int(r["page_pos"])] == r["char"] for r in vr) and {(r["page_pos"], r["pos"], r["sent"]) for r in vr} == key
        and all(r["tts"] in text0 and r["tts"].strip() == next(x[14] for x in det if x[4] == r["page_pos"]) for r in vr),
        [(r["page_pos"], r["char"], r["pos"], r["sent"], r["tts"][:12]) for r in vr])
    rec("%s：自驗每處都有判讀（不是合成失敗或對不到）：%s" % (tag, "、".join("%s %s→%s %s" % (r["page_pos"], r["char"], r["pred"], r["tier"]) for r in vr)),
        vr and all(r["pred"] not in ("-", "") for r in vr))
    return {"rows": rows, "verify": vr, "out": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--detect-head", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--skill-127", default=SKILL127)
    ap.add_argument("--no-net", action="store_true")
    ap.add_argument("--table", default="")
    ap.add_argument("--cache", default="", help="合成快取的資料夾（不給＝暫存目錄裡，每次重來）")
    a = ap.parse_args()
    a.tmp = os.path.abspath(a.tmp)
    if a.cache:
        CX.extend(["--cache", os.path.abspath(a.cache)])
    fx = os.path.join(a.tmp, "fx")
    for x in os.listdir(a.tmp) if os.path.isdir(a.tmp) else []:
        p = os.path.join(a.tmp, x)
        shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
    os.makedirs(a.tmp, exist_ok=True)
    shutil.copytree(a.fixture, fx, ignore=shutil.ignore_patterns(".tts-polyphone", "fixed", "fxn-*", ".cache"))
    truth = json.load(open(os.path.join(fx, "nonhan-truth.json"), encoding="utf-8"))
    home = os.path.join(a.tmp, "home")
    os.environ["TTS_POLYPHONE_HOME"] = home
    from fake_azure import FakeAzure
    srv = FakeAzure(K1).start()
    try:
        run(a, fx, truth, home, srv)
    finally:
        srv.stop()
    if a.table:
        with open(a.table, "w", encoding="utf-8") as f:
            json.dump(TABLE, f, ensure_ascii=False, indent=1)
    bad = [n for n, ok in RESULTS if not ok]
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if not bad else "FAIL", len(RESULTS), len(bad)))
    return 0 if not bad else 1


def run(a, fx, truth, home, srv):
    skill, s127 = os.path.abspath(a.skill), os.path.abspath(a.skill_127)
    P, P7 = Runner(skill, home, srv), Runner(s127, home, srv)
    C = load(skill, "new")
    before = {f: sha(os.path.join(fx, f)) for f in os.listdir(fx) if os.path.isfile(os.path.join(fx, f))}
    mp4 = os.path.join(fx, STEM + ".mp4")
    rc, out, err = P("media", "import", mp4)
    d = os.path.join(fx, ".tts-polyphone", "media", STEM)
    cues = tsv(os.path.join(d, STEM + ".cues.tsv")) if rc == 0 else []
    nx = len([c for c in truth["cues"] if c.get("role") == "X"])
    rec("匯入：沒有漢字的條目照舊不收（條目表 %d 條＝字幕 %d 條－%d 條；原文稿不變）" % (len(cues), len(truth["cues"]), nx), rc == 0 and len(cues) == len(truth["cues"]) - nx)
    text0 = C.read(os.path.join(d, STEM + ".txt"))
    det = write_detect(C, a.detect_head, d, text0)
    srt0 = sha(os.path.join(fx, STEM + ".srt"))
    # 1. 預覽
    rc, outp, errp = P("media", "fix", mp4, "--mode", "c", "--rate=" + RATE, "--voice", VOICE, "--dry-run", *CX)
    pj = json.load(open(os.path.join(d, STEM + ".fix-preview.json"), encoding="utf-8")) if rc == 0 else {}
    md = open(os.path.join(d, STEM + ".fix-preview.md"), encoding="utf-8").read() if rc == 0 else ""
    nh = pj.get("nonhan") or {}
    exp_dub = [c["text"] for c in truth["cues"] if c.get("role") == "X" and c["expect"] == "dub"]
    rec("預覽：配音 %d 條＝%s（英文、數字、%%、+；句中與兩句之間）" % (len(nh.get("dubbed", [])), "、".join(x["text"] for x in nh.get("dubbed", []))),
        [x["text"] for x in nh.get("dubbed", [])] == exp_dub, (outp + errp)[-300:])
    sk = {x["text"]: x["why"] for x in nh.get("skipped", [])}
    bad = [(c["text"], sk.get(c["text"])) for c in truth["cues"] if c.get("role") == "X" and c["expect"] != "dub" and WHY[c["expect"]] not in (sk.get(c["text"]) or "")]
    rec("預覽：不配音 %d 條、每條的原因對（%s）" % (len(sk), "；".join("%s：%s" % kv for kv in sk.items())), len(sk) == nx - len(exp_dub) and not bad, bad)
    rec("預覽：「Bye」原片沒有人聲、相鄰條目的語音拖進它的字幕時間 → 不配音，原因寫出拖進來幾秒", "拖進這條的字幕時間" in (sk.get("Bye") or ""), sk.get("Bye"))
    vo = {x["text"]: x["voiced"] for x in nh.get("dubbed", [])}
    TABLE["voiced"] = {"dubbed": vo, "skipped": {x["text"]: x.get("voiced") for x in nh.get("skipped", [])}}
    rec("預覽：配音的條目原片人聲 %.2f～%.2f 秒（門檻 0.15）" % (min(vo.values() or [0]), max(vo.values() or [0])), vo and min(vo.values()) >= 0.25)
    lat = [c["text"] for c in pj.get("cues", []) if c.get("kind") == "latin"]
    rec("預覽：每條字幕一列，配音的 6 條 kind＝latin、列在原本的時間順序", lat == exp_dub and [c["start"] for c in pj.get("cues", [])] == sorted(c["start"] for c in pj.get("cues", [])), lat)
    rec("預覽 md：摘要列「沒有漢字的條目」、〈沒有漢字的條目（1.2.8）〉段落、表格標「（非漢字）」",
        "- 沒有漢字的條目（1.2.8）：配音 6 條" in md and "### 沒有漢字的條目（1.2.8）" in md and md.count("（非漢字）") == 6)
    rec("預覽 stdout 有 INFO（配音 6、沒有配音 7）", "INFO 沒有漢字的條目（1.2.8）：配音 6 條" in errp)
    lex = os.path.join(a.tmp, "proj-lexicon.tsv")
    with open(lex, "w", encoding="utf-8", newline="\n") as f:
        f.write("原詞\t替換\t讀音\t上下文條件\t適用\tstatus\t來源\t備註\nOK\t歐給\t-\t-\t-\tconfirmed-wrong\t測試\t-\n")
    rc, outl, errl = P("--lexicon", lex, "media", "fix", mp4, "--mode", "c", "--rate=" + RATE, "--voice", VOICE, "--dry-run", *CX)
    mdl = open(os.path.join(d, STEM + ".fix-preview.md"), encoding="utf-8").read() if rc == 0 else ""
    rec("詞表的替換也套到插入的條目（--lexicon：OK→歐給，〈沒有漢字的條目〉的詞表欄、修正計畫 1 處）",
        rc == 0 and "| OK→歐給 |" in mdl and "修正計畫：1 處" in mdl, (outl + errl)[-300:])
    # 2. 假 Azure
    o7 = os.path.join(a.tmp, "az-127")
    rc7, out7, err7 = P7("media", "fix", mp4, "--mode", "c", "--engine", "azure", "--rate=" + RATE, "--voice", VOICE, "--out", o7, *CX, engine="azure")
    w7 = windows(os.path.join(o7, STEM + ".mp4"), truth) if os.path.isfile(os.path.join(o7, STEM + ".mp4")) else {}
    TABLE["azure_127_windows_db"] = w7
    rec("重現（1.2.7、假 Azure）：新影片在要配音的 6 條時間沒有聲音（%s）" % "、".join("%s %.0f dB" % (t, w7.get(t) or 0) for t in exp_dub),
        w7 and all(w7[t] < -40 for t in exp_dub), (out7 + err7)[-300:])
    v7a = keep_verify(d, os.path.join(a.tmp, "az-127-verify.tsv"))
    ra = check_run("1.2.8 假 Azure", P, a, fx, d, mp4, truth, text0, det, srt0, "azure", os.path.join(a.tmp, "az-128"))
    if ra:
        ss = open(os.path.join(a.tmp, "az-128", STEM + ".ssml"), encoding="utf-8").read()
        rec("1.2.8 假 Azure：SSML 送出字幕原文（%s），插在原本的句子裡" % "、".join(exp_dub), all(t in ss for t in exp_dub) and "config.json" not in ss and "Thank you" not in ss)
        rec("1.2.8 假 Azure：自驗判讀和 1.2.7 相同（%d 處）" % len(v7a),
            v7a and [(r["page_pos"], r["pred"]) for r in v7a] == [(r["page_pos"], r["pred"]) for r in ra["verify"]],
            ([(r["page_pos"], r["pred"], r["tier"]) for r in v7a], [(r["page_pos"], r["pred"], r["tier"]) for r in ra["verify"]]))
    if a.no_net:
        rec("（--no-net：略過 edge-tts）", True)
    else:
        # 3. edge-tts
        o7e = os.path.join(a.tmp, "e-127")
        rc7, out7, err7 = P7("media", "fix", mp4, "--mode", "c", "--rate=" + RATE, "--voice", VOICE, "--out", o7e, *CX)
        w7e = windows(os.path.join(o7e, STEM + ".mp4"), truth) if os.path.isfile(os.path.join(o7e, STEM + ".mp4")) else {}
        TABLE["edge_127_windows_db"] = w7e
        rec("重現（1.2.7、edge-tts）：新影片在要配音的 6 條時間沒有聲音（%s；原片 %s）" % (
            "、".join("%s %.0f dB" % (t, w7e.get(t) or 0) for t in exp_dub), "、".join("%.0f" % v for v in windows(mp4, truth).values() if v is not None)),
            w7e and all(w7e[t] < -40 for t in exp_dub), (out7 + err7)[-300:])
        v7e = keep_verify(d, os.path.join(a.tmp, "e-127-verify.tsv"))
        re_ = check_run("1.2.8 edge-tts", P, a, fx, d, mp4, truth, text0, det, srt0, "edge-tts", os.path.join(a.tmp, "e-128"))
        if re_:
            tt = open(os.path.join(a.tmp, "e-128", STEM + ".tts.txt"), encoding="utf-8").read()
            order = [(g["A"], g["X"], g["B"]) for g in truth["groups"] if g["expect"] == "dub"]
            ok = all(0 <= tt.find(A) < tt.find(X) < tt.find(B) for A, X, B in order)
            rec("1.2.8 edge-tts：.tts.txt（實際送出的文字）在原本的位置插入了 6 條的字幕原文（不配音的沒有）", ok and "Thank you" not in tt and "www." not in tt,
                [tt[max(0, tt.find(X) - 6):tt.find(X) + len(X) + 6] for _, X, _ in order])
            rec("1.2.8 edge-tts：自驗判讀和 1.2.7 相同（%d 處）" % len(v7e),
                v7e and [(r["page_pos"], r["pred"]) for r in v7e] == [(r["page_pos"], r["pred"]) for r in re_["verify"]],
                ([(r["page_pos"], r["pred"], r["tier"]) for r in v7e], [(r["page_pos"], r["pred"], r["tier"]) for r in re_["verify"]]))
    after = {f: sha(os.path.join(fx, f)) for f in before}
    rec("原影片、原字幕逐位元組不變", before == after)
    rec("原文稿、條目表沒有被改（C 只在這次插入）", C.read(os.path.join(d, STEM + ".txt")) == text0 and len(tsv(os.path.join(d, STEM + ".cues.tsv"))) == len(cues))


if __name__ == "__main__":
    sys.exit(main())
