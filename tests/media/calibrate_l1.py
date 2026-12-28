#!/usr/bin/env python3
"""L1 門檻校準：用 make_media_fixture.py 的素材，量「同一段音」距離與聲音比對距離的分布（寫進 references/verify-method.md〈L1〉）

先跑：make_media_fixture.py → media import（每支）→ media voice --max-dist 99 --min-ratio 0（每支；收集候選聲音的距離）
再跑（要 edge-tts、librosa）：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 --with librosa python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/calibrate_l1.py \\
      --fixture <素材目錄> [--skill <版本目錄>] [--out <calibration.json>]
句子層的類別（每句取「單句」與「整段」兩種合成單位裡較近的那個）：
  same       同聲音、同語速、同文字（fx-base／fx-audio／fx-dplus 用原文，fx-lex 用替換稿，fx-rate10 用 +10%）
  same-bg    同上，但影片有背景聲（fx-bg）
  other-kind 同聲音，但文字是另一種（fx-base 對替換稿、fx-lex 對原文；只有差了替換字的句子）
  mismatch   同聲音，但是別句的文字（字幕與語音不符）
  voice      另一個聲音（HsiaoYu，語速用 media voice 估的）
  unknown    比對不到的聲音（fx-unknown 對 HsiaoChen +0%）
"""
import argparse, importlib.util, json, os, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.1.0")


def load(name, path):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    C = load("tts_core_cal", os.path.join(a.skill, "scripts", "polyphone.py"))
    M = load("tts_media_cal", os.path.join(a.skill, "scripts", "media.py"))
    M.C = C
    os.environ.setdefault("TTS_POLYPHONE_HOME", os.path.join(a.fixture, ".home"))

    class NS:
        layers, lexicon, policy = ["builtin"], "", ""
    lex = [x for x in C.lexicon_rows(NS) if x["status"] == C.DEFAULT_STATUS]
    root = os.path.join(a.fixture, ".tts-polyphone", "media")
    syn = M.Synth(os.path.join(a.fixture, ".tts-polyphone", "cache"), 6)
    M.SYN = syn
    cats = {k: [] for k in ("same", "same-bg", "other-kind", "mismatch", "voice", "unknown")}
    voice_level = {}
    plan = [("fx-base", "orig", "+0%"), ("fx-audio", "orig", "+0%"), ("fx-dplus", "orig", "+0%"), ("fx-lex", "sub", "+0%"),
            ("fx-rate10", "orig", "+10%"), ("fx-bg", "orig", "+0%"), ("fx-unknown", "orig", "+0%")]
    for stem, kind, rate in plan:
        d = os.path.join(root, stem)
        if not os.path.isfile(os.path.join(d, "media.json")):
            print("略過 %s（沒有匯入）" % stem); continue
        meta = json.load(open(os.path.join(d, "media.json"), encoding="utf-8"))
        v = meta.get("voice") or {}
        if v.get("candidates"):
            voice_level[stem] = {k: c["dist"] for k, c in v["candidates"].items()}
        text = C.read(os.path.join(d, stem + ".txt"))
        sub = C.substitute(lex, text)[0]
        sl = M.read_sentences(d, stem)
        groups, _ = M.chunk_groups(sl)
        chunk_of = {r["sent"]: g for g in groups for r in g}
        vy = M.load_wav16(os.path.join(d, stem + ".audio.wav"))
        right, wrong = (text, sub) if kind == "orig" else (sub, text)
        U = {r["sent"]: M.units_of(r, chunk_of, right) for r in sl}
        W = {r["sent"]: M.units_of(r, chunk_of, wrong) for r in sl}
        V = "zh-TW-HsiaoChenNeural"
        au = syn.get([u[1] for n in U for u in U[n] + W[n]], V, rate)
        cat = "unknown" if stem == "fx-unknown" else "same-bg" if stem == "fx-bg" else "same"
        for r in sl:
            m = M.best_of(vy, r, U[r["sent"]], au, syn)
            cats[cat].append((stem, r["sent"], round(m["d"], 3), m["unit"]))
            if stem in ("fx-base", "fx-lex") and text[r["char_from"]:r["char_to"]] != sub[r["char_from"]:r["char_to"]]:
                m2 = M.best_of(vy, r, W[r["sent"]], au, syn)
                cats["other-kind"].append((stem, r["sent"], round(m2["d"], 3), m2["unit"]))
        if stem == "fx-base":  # 字幕與語音不符：影片第 k 句 vs 第 k+1 句的文字
            for k, r in enumerate(sl):
                o = sl[(k + 1) % len(sl)]
                fake = dict(r, char_from=o["char_from"], char_to=o["char_to"])
                m = M.measure(vy, fake, ("sent", right[o["char_from"]:o["char_to"]], o["char_from"]), au, syn)
                cats["mismatch"].append((stem, r["sent"], round(m["d"], 3), "sent"))
            hy = (v.get("candidates") or {}).get("zh-TW-HsiaoYuNeural", {}).get("rate", "+0%")
            au_y = syn.get([u[1] for n in U for u in U[n]], "zh-TW-HsiaoYuNeural", hy)
            for r in sl:
                m = M.best_of(vy, r, U[r["sent"]], au_y, syn)
                cats["voice"].append((stem, r["sent"], round(m["d"], 3), m["unit"]))
    summary = {}
    print("| 類別 | n | 最小 | 中位數 | 最大 |")
    print("|---|---|---|---|---|")
    for k, xs in cats.items():
        ds = [x[2] for x in xs]
        if ds:
            summary[k] = {"n": len(ds), "min": min(ds), "median": round(statistics.median(ds), 3), "max": max(ds)}
            print("| %s | %d | %.2f | %.2f | %.2f |" % (k, len(ds), min(ds), statistics.median(ds), max(ds)))
    print("\n聲音比對（各句距離中位數，media voice）：")
    for stem, c in voice_level.items():
        print("  %-11s %s" % (stem, "  ".join("%s %.2f" % (k.replace("zh-TW-", "").replace("Neural", ""), x) for k, x in sorted(c.items(), key=lambda x: x[1]))))
    res = {"categories": summary, "samples": cats, "voice_level": voice_level, "synth_new": syn.new, "synth_fail": syn.fail,
           "thresholds_in_media_py": {"SAME": M.SAME, "MISMATCH": M.MISMATCH, "VOICE_MAX": M.VOICE_MAX, "VOICE_RATIO": M.VOICE_RATIO}}
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
