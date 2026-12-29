#!/usr/bin/env python3
"""tts-polyphone 1.2.8：C「每條字幕起點不動」的條目起點不再被吸到前一條的逗號停頓

素材：make_snap_fixture.py 的輸出（fx-snap.mp4／.srt、snap-truth.json，9 段 28 條，真 edge-tts HsiaoChen −4% 整段合成）。素材先複製到 --tmp，原素材不動。
離線（只要 ffmpeg；不呼叫 TTS）：
  python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_snap.py --fixture <素材目錄> --tmp <暫存目錄> --detect-head <任一份 detect.tsv> \\
      [--skill <1.2.8 以後>] [--skill-127 <1.2.7>] [--table <json>]
    1. 重現（1.2.7 的 cue_times）：切在逗號後（前一條結尾前 1～3 個字有逗號）的條目起點被提早到逗號後面
    2. 1.2.8：起點誤差（對字級時間戳的真值；連著唸的條目界找不到語音起點 → 字幕起點）；不受影響的條目和 1.2.7 相同；
       TTS_POLYPHONE_TEST_127_SNAP=1 重現 1.2.7
連網（edge-tts；要 numpy、librosa）：加 --net，在有臨時套件的環境跑：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 --with librosa python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_snap.py ... --net
    3. C（新聲音同原片 −4%）：1.2.7 的起點 → 前一條可用時間變短、放不下（NO-FIT、沒有產出）；1.2.8 → 放得下、產出成品、
       每條的新語音起點＝cue_times 的起點；字幕檔逐位元組不變
"""
import argparse, csv, hashlib, importlib.util, json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.8")
SKILL127 = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.7")
RESULTS, TABLE = [], {}
VOICE, RATE = "zh-TW-HsiaoChenNeural", "-4%"
STEM = "fx-snap"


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
    sp = importlib.util.spec_from_file_location("tp_core_s" + tag, os.path.join(skill, "scripts", "polyphone.py"))
    C = importlib.util.module_from_spec(sp); sp.loader.exec_module(C)
    sp = importlib.util.spec_from_file_location("tp_media_s" + tag, os.path.join(skill, "scripts", "media.py"))
    M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
    M.C = C
    return C, M


class Runner:
    def __init__(self, skill, home):
        self.py, self.home = os.path.join(skill, "scripts", "polyphone.py"), home

    def __call__(self, *args, env=None):
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        for k in ("TTS_POLYPHONE_TEST_OLD_CUT", "TTS_POLYPHONE_TEST_126_CUT", "TTS_POLYPHONE_TEST_127_SNAP"):
            e.pop(k, None)
        e.update(env or {})
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", self.py] + [str(x) for x in args], capture_output=True, env=e)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def ctimes(C, M, d, old=False):
    meta = json.load(open(os.path.join(d, "media.json"), encoding="utf-8"))
    try:
        os.remove(os.path.join(d, STEM + ".cue-times.json"))
    except OSError:
        pass
    if old:
        os.environ["TTS_POLYPHONE_TEST_127_SNAP"] = "1"
    try:
        return M.cue_times(d, STEM, meta, C.read(os.path.join(d, STEM + ".txt")), M.cue_rows(d, STEM), M.read_sentences(d, STEM))
    finally:
        os.environ.pop("TTS_POLYPHONE_TEST_127_SNAP", None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--detect-head", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--skill-127", default=SKILL127)
    ap.add_argument("--net", action="store_true")
    ap.add_argument("--table", default="")
    a = ap.parse_args()
    tmp = os.path.abspath(a.tmp)
    fx = os.path.join(tmp, "fx")
    for x in ("fx", "c-new", "c-old", "home"):
        shutil.rmtree(os.path.join(tmp, x), ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    shutil.copytree(a.fixture, fx, ignore=shutil.ignore_patterns(".tts-polyphone", "fixed", "fxs-*", ".cache"))
    truth = json.load(open(os.path.join(fx, "snap-truth.json"), encoding="utf-8"))["cues"]
    home = os.path.join(tmp, "home")
    os.environ["TTS_POLYPHONE_HOME"] = home
    for k in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION", "TTS_POLYPHONE_TEST_OLD_CUT", "TTS_POLYPHONE_TEST_126_CUT", "TTS_POLYPHONE_TEST_127_SNAP"):
        os.environ.pop(k, None)
    skill = os.path.abspath(a.skill)
    P = Runner(skill, home)
    before = {f: sha(os.path.join(fx, f)) for f in os.listdir(fx) if os.path.isfile(os.path.join(fx, f))}
    mp4 = os.path.join(fx, STEM + ".mp4")
    rc, out, err = P("media", "import", mp4)
    rec("匯入素材（%d 條）" % len(truth), rc == 0, (out + err)[-200:])
    d = os.path.join(fx, ".tts-polyphone", "media", STEM)
    lines = [ln for ln in open(a.detect_head, encoding="utf-8").read().splitlines() if ln.startswith(("#", "unit\t"))]
    os.makedirs(os.path.join(d, "report"), exist_ok=True)
    with open(os.path.join(d, "report", "detect.tsv"), "wb") as f:
        f.write(("\n".join(lines) + "\n").encode("utf-8"))
    tr = [max(c["onset"], c["word_start"]) for c in truth]      # 前面有停頓：聽得到的起點；連著唸：字級時間戳
    C7, M7 = load(os.path.abspath(a.skill_127), "127")
    C8, M8 = load(skill, "new")
    o7, o8, o8old = ctimes(C7, M7, d), ctimes(C8, M8, d), ctimes(C8, M8, d, old=True)
    rows = []
    for c, t, x7, x8 in zip(truth, tr, o7, o8):
        rows.append({"cue": x8["cue"], "kind": c["kind"] or "first", "text": c["text"], "truth": t, "sub_err": round(c["start"] - t, 3),
                     "err_127": round(x7["start"] - t, 3), "q_127": x7["quality"], "err_128": round(x8["start"] - t, 3), "q_128": x8["quality"]})
    TABLE["cues"] = rows
    for r in rows:
        print("  條目 %s %-6s「%s」字幕 %+.3f｜1.2.7 %+.3f %s｜1.2.8 %+.3f %s" % (
            r["cue"], r["kind"], r["text"][:10], r["sub_err"], r["err_127"], r["q_127"], r["err_128"], r["q_128"]), flush=True)
    after = [r for r in rows if r["kind"] in ("after", "both")]
    pulled7 = [r for r in after if r["err_127"] < -0.15]
    TABLE["repro"] = {"after": len(after), "pulled_127": len(pulled7), "pulled_127_max": min((r["err_127"] for r in after), default=0)}
    rec("重現（1.2.7）：切在逗號後的 %d 條裡 %d 條起點被提早到逗號後面（早 %.2f～%.2f 秒）" % (
        len(after), len(pulled7), -max((r["err_127"] for r in pulled7), default=0), -min((r["err_127"] for r in pulled7), default=0)),
        len(pulled7) >= 5, [(r["cue"], r["err_127"]) for r in after])
    rec("1.2.8：沒有一條起點比真值早 0.10 秒以上（最早 %+.3f 秒）" % min(r["err_128"] for r in rows), all(r["err_128"] >= -0.10 for r in rows),
        [(r["cue"], r["err_128"]) for r in rows if r["err_128"] < -0.10])
    rec("1.2.8：切在逗號後的 %d 條，起點誤差都在字幕本身的偏差以內（≤ 0.08 秒）或 ≤ 60 ms" % len(after),
        all(abs(r["err_128"]) <= 0.06 or (r["q_128"] == "subtitle" and abs(r["err_128"] - r["sub_err"]) < 1e-6) for r in after),
        [(r["cue"], r["err_128"], r["q_128"]) for r in after])
    rec("1.2.8：每條起點誤差 ≤ 0.10 秒（最大 %.3f）；前面有停頓的條目（段首、切在逗號上）≤ 50 ms（最大 %.3f）" % (
        max(abs(r["err_128"]) for r in rows), max(abs(r["err_128"]) for r in rows if r["kind"] in ("first", "at"))),
        all(abs(r["err_128"]) <= 0.10 for r in rows) and all(abs(r["err_128"]) <= 0.05 for r in rows if r["kind"] in ("first", "at")))
    same = [r for r in rows if r["kind"] not in ("after", "both")]
    rec("1.2.8：其他 %d 條（段首、切在逗號上、切在逗號前、沒有逗號）起點和 1.2.7 相同" % len(same),
        all(r["err_127"] == r["err_128"] and r["q_127"] == r["q_128"] for r in same), [(r["cue"], r["err_127"], r["err_128"]) for r in same if r["err_127"] != r["err_128"]])
    rec("TTS_POLYPHONE_TEST_127_SNAP=1：起點和 1.2.7 逐條相同", [x["start"] for x in o8old] == [x["start"] for x in o7])
    if a.net:
        net(a, P, fx, d, mp4, o8, o7, rows, tmp)
    after_ = {f: sha(os.path.join(fx, f)) for f in before}
    rec("原影片、原字幕逐位元組不變", before == after_)
    if a.table:
        with open(a.table, "w", encoding="utf-8") as f:
            json.dump(TABLE, f, ensure_ascii=False, indent=1)
    bad = [n for n, ok in RESULTS if not ok]
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if not bad else "FAIL", len(RESULTS), len(bad)))
    return 0 if not bad else 1


def net(a, P, fx, d, mp4, o8, o7, rows, tmp):
    base = ["media", "fix", mp4, "--mode", "c", "--rate=" + RATE, "--voice", VOICE]
    srt0 = sha(os.path.join(fx, STEM + ".srt"))
    oo = os.path.join(tmp, "c-old")
    rco, outo, erro = P(*base, "--out", oo, env={"TTS_POLYPHONE_TEST_127_SNAP": "1"})
    nf = json.load(open(os.path.join(d, STEM + ".fix-nofit.json"), encoding="utf-8")).get("nofit", []) if rco == 1 else []
    TABLE["nofit_127"] = nf
    rec("重現（1.2.7 的起點、新聲音同原片 −4%%）：前一條的可用時間變短 → %d 條放不下（NO-FIT、沒有產出）" % len(nf),
        rco == 1 and "NO-FIT" in outo and nf and not os.path.isfile(os.path.join(oo, STEM + ".mp4")), (outo + erro)[-300:])
    after = {r["cue"] for r in rows if r["kind"] in ("after", "both")}
    prev_of = {rows[i + 1]["cue"]: rows[i]["cue"] for i in range(len(rows) - 1)}
    hit = [n for n in nf if any(prev_of.get(c) == n["cue"] for c in after)]
    rec("放不下的條目都是「下一條起點被提早」的前一條（%d／%d）" % (len(hit), len(nf)), nf and len(hit) == len(nf), [n["cue"] for n in nf])
    on = os.path.join(tmp, "c-new")
    rcn, outn, errn = P(*base, "--out", on)
    rn = tsv(os.path.join(on, STEM + ".fix-timing.tsv")) if rcn in (0, 1) and os.path.isfile(os.path.join(on, STEM + ".fix-timing.tsv")) else []
    TABLE["new_rows"] = [{k: r[k] for k in ("cue", "orig_start", "orig_len", "avail", "new_len", "tempo", "how", "place", "quality", "cut", "tail_check")} for r in rn]
    rec("1.2.8：放得下、產出成品（exit %d；%s）" % (rcn, (outn.strip().splitlines() or [""])[-1][:120]),
        rcn in (0, 1) and "NO-FIT" not in outn and os.path.isfile(os.path.join(on, STEM + ".mp4")), (outn + errn)[-300:])
    byc = {x["cue"]: x for x in o8}
    rec("1.2.8：fix-timing.tsv 每條的原片起點＝cue_times 的起點（%d 條）" % len(rn),
        rn and all(abs(float(r["orig_start"]) - byc[r["cue"]]["start"]) < 0.002 for r in rn))
    lead = [r for r in rn if r["piece"] == r["cue"]]
    rec("1.2.8：每片第一條的新語音起點＝原片起點（%d 片，差 ≤ 1 ms）" % len(lead), lead and all(abs(float(r["place"]) - float(r["orig_start"])) <= 0.001 for r in lead))
    o7c, o8c = {x["cue"]: x for x in o7}, byc
    pulled = {r["cue"] for r in rows if r["kind"] in ("after", "both") and r["err_127"] < -0.15}
    gain = [(c, round(o8c[c]["start"] - o7c[c]["start"], 3)) for c in sorted(pulled, key=int)]
    TABLE["start_shift"] = gain
    rec("1.2.8：1.2.7 被提早的 %d 條不再提早 → 前一條的可用時間多 %s 秒" % (len(gain), "、".join("%+.2f" % g for _, g in gain)),
        gain and all(g > 0.1 for _, g in gain), gain)
    rec("字幕檔沿用原檔（逐位元組相同）", rn and sha(os.path.join(on, STEM + ".srt")) == srt0)


if __name__ == "__main__":
    sys.exit(main())
