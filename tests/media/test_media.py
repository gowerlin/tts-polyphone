#!/usr/bin/env python3
"""tts-polyphone 1.1.0 media 驗收（用 make_media_fixture.py 的素材；素材先複製到 --tmp，原素材不動）

離線（只要 ffmpeg）：
  python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media.py --fixture <素材目錄> --tmp <暫存目錄>
    media import：句子與條目、6 種字幕、只有音檔、變體 (d) 起點誤差、雙語 ASS 與 --style、背景聲、沒有 ffmpeg、原檔不變、manifest
連網（edge-tts 合成；detect 要 g2pW 模型）：加 --net --model <G2PWModel 目錄>，並在有臨時套件的環境跑：
  uv run --no-project --python 3.12 --with g2pw==0.1.2 --with "transformers<5" --with onnxruntime --with torch --with edge-tts==7.3.1 --with librosa \\
      python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media.py --fixture <素材目錄> --tmp <暫存目錄> --net --model <G2PWModel 目錄>
    media voice：原聲音判對、+10% 語速估對（±3%）、另一個聲音不被判成 HsiaoChen（素材有 fx-yunjhe 時）、不明聲音比對不到
    media verify：L1 的唸錯處＝同一份 detect 的文字層 verify（逐句合成）唸錯處、套詞表版沒有唸錯；比對不到／指定錯的聲音 → 全部 L3、
                  沒有 exact／clear／unsure；report 讀得了
"""
import argparse, csv, hashlib, json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.1.0")
RESULTS = []


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Runner:
    def __init__(self, skill, home):
        self.py = os.path.join(skill, "scripts", "polyphone.py")
        self.home = home

    def __call__(self, *args, env=None):
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        e.update(env or {})
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", self.py] + [str(x) for x in args], capture_output=True, env=e)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def tsv(p):
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader((ln for ln in f if not ln.startswith("#")), delimiter="\t"))


def offline(P, fx, truth):
    root = os.path.join(fx, ".tts-polyphone", "media")
    media = sorted(f for f in os.listdir(fx) if f.endswith((".mp4", ".m4a", ".ass", ".srt", ".vtt", ".ssa", ".sbv", ".lrc")))
    before = {f: sha(os.path.join(fx, f)) for f in media}
    rc, out, err = P("media", "import", fx)
    rec("import 資料夾：exit 0，有多個同名字幕的 fx-base 略過並提示", rc == 0 and "fx-base.mp4 有多個同名字幕" in err, out[-300:] + err[-300:])
    base_text = "".join(truth["paragraphs"])
    for fmt in ("srt", "vtt", "ass", "ssa", "sbv", "lrc"):
        rc, out, err = P("media", "import", os.path.join(fx, "fx-base.mp4"), "--subs", os.path.join(fx, "fx-base." + fmt))
        d = os.path.join(root, "fx-base")
        txt = open(os.path.join(d, "fx-base.txt"), encoding="utf-8").read() if rc == 0 else ""
        cues, sents = (tsv(os.path.join(d, "fx-base.cues.tsv")), tsv(os.path.join(d, "fx-base.sentences.tsv"))) if rc == 0 else ([], [])
        ok = rc == 0 and txt == base_text and len(cues) == 16 and len(sents) == 8 and all(
            s["text"] == t["text"] for s, t in zip(sents, truth["variants"]["fx-base"]["sentences"]))
        ok = ok and all(txt[int(c["char_from"]):int(c["char_to"])] == c["text"] for c in cues)
        rec("import fx-base＋%s：原文稿＝字幕文字、16 條、8 句、條目字位置對得上" % fmt, ok, (out + err)[-200:] if not ok else "")
    for stem in ("fx-base", "fx-dplus", "fx-dminus"):
        sents = tsv(os.path.join(root, stem, stem + ".sentences.tsv"))
        tv = truth["variants"][stem]["sentences"]
        err_s = [abs(float(s["start"]) - t["onset"]) for s, t in zip(sents, tv)]
        rec("%s（字幕偏 %+.1f 秒）：校正後起點與聽得到的起點誤差 ≤ 100 ms" % (stem, truth["variants"][stem]["subs_shift"]),
            max(err_s) <= 0.1 and all(s["time_quality"] == "snapped" for s in sents), "最大 %.0f ms" % (1000 * max(err_s)))
    ma = json.load(open(os.path.join(root, "fx-audio", "media.json"), encoding="utf-8"))
    rec("只有音檔（m4a）：匯入成功、沒有影像軌、8 句", not ma["media"]["has_video"] and ma["sentences"] == 8)
    mb = json.load(open(os.path.join(root, "fx-bi", "media.json"), encoding="utf-8"))
    sb = tsv(os.path.join(root, "fx-bi", "fx-bi.sentences.tsv"))
    rec("雙語 ASS 預設：英文行略過（8 行）、描邊疊層的重複行只算一次（16 條）、含漢字的畫面標題照收",
        mb["subs"]["skipped"]["lines_no_han"] == 8 and mb["subs"]["skipped"]["dup"] == 16 and sb[0]["text"].startswith("第一部分"), mb["subs"]["skipped"])
    rc, out, err = P("media", "import", os.path.join(fx, "fx-bi.mp4"), "--style", "ZH")
    txt = open(os.path.join(root, "fx-bi", "fx-bi.txt"), encoding="utf-8").read()
    rec("雙語 ASS --style ZH：只取 ZH 樣式，原文稿＝旁白", rc == 0 and txt == base_text, (out + err)[-200:])
    rc, out, _ = P("media", "import", os.path.join(fx, "fx-bi.mp4"), "--style", "NOPE")
    rec("--style 指定不存在的樣式：exit 2", rc == 2 and "沒有樣式" in out)
    bg = json.load(open(os.path.join(root, "fx-bg", "media.json"), encoding="utf-8"))["background"]
    bb = json.load(open(os.path.join(root, "fx-base", "media.json"), encoding="utf-8"))["background"]
    rec("變體 (c) 標出有背景聲；fx-base 沒有", bg["detected"] and not bb["detected"], "fx-bg %s／fx-base %s dBFS" % (bg["noise_db"], bb["noise_db"]))
    empty = os.path.join(fx, ".empty-ffmpeg")
    os.makedirs(empty, exist_ok=True)
    rc, out, err = P("media", "import", os.path.join(fx, "fx-lex.mp4"), env={"TTS_POLYPHONE_FFMPEG": empty, "PATH": empty})
    rec("沒有 ffmpeg（TTS_POLYPHONE_FFMPEG 指到空目錄、PATH 移除）：exit 2、印三平台安裝提示",
        rc == 2 and "winget install Gyan.FFmpeg" in out and "brew install ffmpeg" in out and "apt install ffmpeg" in out, out[-300:])
    shutil.rmtree(empty, ignore_errors=True)
    after = {f: sha(os.path.join(fx, f)) for f in media}
    rec("原檔（影片、音檔、字幕）逐位元組不變", before == after)
    man = json.load(open(os.path.join(root, "manifest.json"), encoding="utf-8"))
    rec("manifest.json 列出每個匯入", {"fx-base", "fx-bi", "fx-audio", "fx-bg", "fx-lex"} <= {x["stem"] for x in man["items"]}, len(man["items"]))


def online(P, fx, truth, model):
    root = os.path.join(fx, ".tts-polyphone", "media")
    have = {k for k in truth["variants"] if os.path.isfile(os.path.join(fx, k + ".mp4")) or os.path.isfile(os.path.join(fx, k + ".m4a"))}
    path = lambda s: os.path.join(fx, s + (".m4a" if s == "fx-audio" else ".mp4"))
    P("media", "import", path("fx-base"), "--subs", os.path.join(fx, "fx-base.srt"))
    vres = {}
    for s in sorted({"fx-base", "fx-lex", "fx-rate10", "fx-unknown", "fx-yunjhe"} & have):
        rc, out, err = P("media", "voice", path(s))
        vres[s] = json.load(open(os.path.join(root, s, "media.json"), encoding="utf-8"))["voice"]
        print("  " + out.strip().splitlines()[0][:220])
    v = vres["fx-base"]
    rec("voice fx-base：判為 HsiaoChen +0%", v["passed"] and v["voice"] == "zh-TW-HsiaoChenNeural" and v["rate"] == "+0%", (v.get("best"), v.get("rate"), v.get("ratio")))
    v = vres["fx-lex"]
    rec("voice fx-lex（套詞表版）：判為 HsiaoChen +0%", v["passed"] and v["voice"] == "zh-TW-HsiaoChenNeural" and v["rate"] == "+0%")
    v = vres["fx-rate10"]
    est = int(v["rate"].rstrip("%")) if v.get("rate") else None
    rec("voice 變體 (a)：語速估對 +10%（±3%）", v["passed"] and est is not None and abs(est - 10) <= 3, v.get("rate"))
    v = vres["fx-unknown"]
    rec("voice 不明聲音：比對不到（passed false）", not v["passed"], (v.get("best"), v.get("candidates", {}).get(v.get("best"), {}).get("dist"), v.get("ratio")))
    if "fx-yunjhe" in vres:
        v = vres["fx-yunjhe"]
        rec("voice 變體 (b) YunJhe：不被判成 HsiaoChen", v.get("voice") != "zh-TW-HsiaoChenNeural" and v.get("best") != "zh-TW-HsiaoChenNeural"
            if v["passed"] else True, (v.get("voice"), v.get("best"), v.get("failed")))
    else:
        rec("voice 變體 (b) YunJhe：素材沒有 fx-yunjhe（edge-tts 服務端沒有給這個聲音）→ 沒有測", False, "SKIP")
    detect = {}
    for s in ("fx-base", "fx-lex", "fx-unknown", "fx-audio"):
        d = os.path.join(root, s)
        det = os.path.join(d, "report", "detect.tsv")
        rc, out, err = P("--workdir", os.path.join(fx, ".wd"), "detect", os.path.join(d, s + ".txt"), "--out", det, "--moe", "none", "--model", model)
        detect[s] = det
        if rc:
            rec("detect %s" % s, False, (out + err)[-300:])
    P("media", "voice", path("fx-audio"), "--voice", "zh-TW-HsiaoYuNeural", "--rate", "+0%")  # 使用者指定錯的聲音
    ver = {}
    for s in ("fx-base", "fx-lex", "fx-unknown", "fx-audio"):
        rc, out, err = P("media", "verify", path(s))
        ver[s] = tsv(os.path.join(root, s, "report", "verify.tsv")) if rc == 0 else []
        print("  " + (out.strip().splitlines() or ["(無輸出)"])[0][:220])
        rec("media verify %s：exit 0、report 寫出 summary.md" % s, rc == 0 and os.path.isfile(os.path.join(root, s, "report", "summary.md")), (out + err)[-300:] if rc else "")
    rc, out, err = P("--workdir", os.path.join(fx, ".wd"), "verify", detect["fx-base"], "--status", "none", "--full", "all",
                     "--out", os.path.join(fx, ".wd", "textlevel"), "--cache", os.path.join(fx, ".wd", "cache"), "--no-report")
    tl = {(r["sent"], r["pos"]): r for r in tsv(os.path.join(fx, ".wd", "textlevel", "verify.tsv"))}
    wrong = lambda r: r["tier"] in ("exact", "clear") and r["pred"] != r["expected"]
    w_tl = {k for k, r in tl.items() if wrong(r)}
    w_l1 = {(r["sent"], r["pos"]) for r in ver["fx-base"] if r["level"] == "L1" and wrong(r)}
    lexpos = {(r["sent"], r["pos"]) for r in tsv(detect["fx-base"]) if r["lex_status"] == "confirmed-wrong"}
    rec("verify fx-base（原文）L1：唸錯處＝文字層 verify 的唸錯處（%d 處），而且都在詞表標 confirmed-wrong 的位置" % len(w_tl),
        w_tl and w_l1 == w_tl and w_l1 <= lexpos, "L1 %s／文字層 %s" % (sorted(w_l1), sorted(w_tl)))
    miss = [k for k in lexpos if k in w_tl and k not in w_l1]
    rec("verify fx-base：文字層判唸錯的位置，L1 沒有漏（也沒有變成 L3）", not miss, miss)
    lw = [r for r in ver["fx-lex"] if wrong(r)]
    rec("verify fx-lex（套詞表版）：沒有誤報唸錯；套詞表的位置都判為替換稿", not lw and all(
        r["media_note"].startswith("替換稿") for r in ver["fx-lex"] if r["level"] == "L1"), [(r["sent"], r["pos"], r["pred"]) for r in lw])
    for s, why in (("fx-unknown", "不明聲音"), ("fx-audio", "指定錯的聲音 HsiaoYu")):
        rows = ver[s]
        rec("verify %s（%s）：全部 L3、沒有 exact／clear／unsure" % (s, why), rows and all(r["level"] == "L3" and r["tier"] == "listen" for r in rows),
            sorted({(r["level"], r["tier"]) for r in rows}))
    rc, out, err = P("report", "--verify", os.path.join(root, "fx-unknown", "report", "verify.tsv"), "--out", os.path.join(fx, ".wd", "report-l3"))
    md = open(os.path.join(fx, ".wd", "report-l3", "summary.md"), encoding="utf-8").read() if rc == 0 else ""
    rec("report 單獨讀 media verify 的輸出（L3）", rc == 0 and "原片檢查（media verify）" in md, (out + err)[-200:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--net", action="store_true")
    ap.add_argument("--model", default="")
    a = ap.parse_args()
    fx = os.path.join(os.path.abspath(a.tmp), "fx")
    shutil.rmtree(fx, ignore_errors=True)
    shutil.copytree(a.fixture, fx, ignore=shutil.ignore_patterns(".tts-polyphone", ".wd", ".home"))
    truth = json.load(open(os.path.join(fx, "truth.json"), encoding="utf-8"))
    P = Runner(os.path.abspath(a.skill), os.path.join(os.path.abspath(a.tmp), "home"))
    offline(P, fx, truth)
    if a.net:
        if not a.model:
            raise SystemExit("--net 要 --model <G2PWModel 目錄>")
        online(P, fx, truth, a.model)
    bad = [n for n, ok in RESULTS if not ok]
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if not bad else "FAIL", len(RESULTS), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
