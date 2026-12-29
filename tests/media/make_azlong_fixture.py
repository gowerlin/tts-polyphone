#!/usr/bin/env python3
"""tts-polyphone 1.2.7「Azure 長段：字少卻要多十幾秒」的測試素材：離線、不呼叫 TTS（自寫稿件；產物不進 repo）

原片的聲音用假 Azure 的合成音節（tests/azure/fake_azure.py 的 tone()，另一個音色、48 kHz）：每個字 0.24～0.32 秒、字和字之間 30 ms、
逗號 0.25 秒、句和句之間 0.6 秒（同一段）、段和段之間 3.0 秒。同一句裡的條目在原片是連著唸的。只要 ffmpeg：
  python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/make_azlong_fixture.py --out <輸出目錄>
稿件：每段 6～10 句、每句 14～34 字、約四成有逗號，每句在句中切成 1～4 條（固定的亂數種子 SEEDS；字是從固定的字表抽的，不成句子，
只給假 Azure 唸）。輸出 fx-azlong.mp4／.srt 與 azlong-truth.json（每條的字、原片起訖；給假 Azure 的韻律停頓 pause_after）。
"""
import argparse, array, hashlib, importlib.util, json, os, random, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "azure"))
import fake_azure as FA     # noqa: E402

spec = importlib.util.spec_from_file_location("mmf_azlong", os.path.join(HERE, "make_media_fixture.py"))
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
SEEDS = [11, 29, 14, 17, 5]     # 這幾個種子的段，在 1.2.6 的字界估計上偏得最多（自製模擬，1.2.7 開發時量的）
CH = "我們今天要介紹的這個方法其實並不複雜只照著步驟一做就可以完成所有設定接下來會起看份資料裡面最重幾數字然後再討論季怎麼調整預算分配方式第三部分比較簡單大家記得每天檢查次系統狀態好了謝參與"
LEAD, VOICE = 0.6, "fixture-original"


def sentence(rng):
    n = rng.randint(14, 34)
    s = "".join(rng.choice(CH) for _ in range(n))
    if rng.random() < 0.4:
        k = rng.randint(5, n - 5)
        s = s[:k] + "，" + s[k:]
    return s + "。"


def build(rng):
    """一段：6～10 句；每句在句中切成 1～4 條（不在標點上）→ [[條目文字…]…]（每句一個 list）"""
    out = []
    for _ in range(rng.randint(6, 10)):
        s = sentence(rng)
        nc = rng.randint(1, 4)
        hz = [i for i, ch in enumerate(s) if FA.HAN.match(ch)]
        cuts = sorted(rng.sample(range(3, len(hz) - 3), min(nc - 1, max(0, len(hz) - 7)))) if nc > 1 else []
        # 逗號前後 3 個字內不切（下一條的起點會被吸到逗號的停頓：cue_times 在字幕起點 ±0.6 秒內找靜音，是另一件事，這份素材避開）
        cuts = [hz[c] for c in cuts if "，" not in s[max(0, hz[c] - 3):hz[c] + 3]]
        b = [0] + cuts + [len(s)]
        out.append([s[x:y] for x, y in zip(b, b[1:]) if y > x])
    pa = {}
    text = "".join(p for sent in out for p in sent)
    for _ in range(rng.randint(2, 6)):      # 新聲音（假 Azure）句中的韻律停頓：唸完某兩個字之後停 0.15～0.35 秒
        i = rng.randrange(2, len(text) - 1)
        if FA.HAN.match(text[i]) and FA.HAN.match(text[i - 1]):
            pa[text[i - 1:i + 1]] = round(rng.uniform(0.15, 0.35), 3)
    return out, pa


def odur(c):
    h = int(hashlib.sha1(("o" + c).encode("utf-8")).hexdigest(), 16)
    return 0.24 + (h % 80) / 1000.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    FA.SR = F.SR_OUT
    FA._TONES.clear()
    track = array.array("h", [0] * int(LEAD * F.SR_OUT))
    cues, pause_after, segs = [], {}, []
    for si, seed in enumerate(SEEDS):
        sents, pa = build(random.Random(seed))
        pause_after.update(pa)
        segs.append({"seed": seed, "sents": len(sents), "chars": sum(len(p) for s in sents for p in s)})
        for n, parts in enumerate(sents):
            for p in parts:
                first = None
                for c in p:
                    if FA.HAN.match(c):
                        t0 = len(track) / F.SR_OUT
                        track.extend(FA.tone(c, VOICE, odur(c)))
                        t1 = len(track) / F.SR_OUT
                        track.extend([0] * int(0.03 * F.SR_OUT))
                        first = t0 if first is None else first
                        last = t1
                    elif c == "，":
                        track.extend([0] * int(0.25 * F.SR_OUT))
                cues.append({"text": p, "seg": si, "start": round(first, 3), "end": round(last + 0.1, 3), "word_start": round(first, 3), "word_end": round(last, 3)})
            track.extend([0] * int((0.6 if n < len(sents) - 1 else 3.0) * F.SR_OUT))
    track.extend([0] * int(1.0 * F.SR_OUT))
    for i in range(len(cues) - 1):
        cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"])
    dur = len(track) / F.SR_OUT
    tmp = tempfile.mkdtemp(prefix="fxa-", dir=a.out)
    try:
        wav = os.path.join(tmp, "fx-azlong.wav")
        F.write_wav(wav, track)
        F.make_mp4(os.path.join(a.out, "fx-azlong.mp4"), wav, dur, dur / 2)
        F.write_subs(os.path.join(a.out, "fx-azlong"), cues, ("srt",), dur)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with open(os.path.join(a.out, "azlong-truth.json"), "w", encoding="utf-8") as f:
        json.dump({"duration": round(dur, 3), "seeds": SEEDS, "segments": segs, "cues": cues, "pause_after": pause_after}, f, ensure_ascii=False, indent=1)
    print("OK 素材 %s：fx-azlong.mp4／.srt（%d 條、%d 段，%.1f 秒）、azlong-truth.json" % (a.out, len(cues), len(SEEDS), dur))
    return 0


if __name__ == "__main__":
    sys.exit(main())
