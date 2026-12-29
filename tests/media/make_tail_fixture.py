#!/usr/bin/env python3
"""tts-polyphone 1.2.4「尾字不截斷」的測試素材（自寫稿件；產物不進 repo）

要 edge-tts（連網）、ffmpeg 與 skill（合成走 skill 的配速層 synth_edge）。在 repo 根目錄：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/make_tail_fixture.py \\
      --skill TTS-Polyphone-Skill/tts-polyphone-v1.2.4 --out <輸出目錄>

原片：HsiaoChen −4%（一段一段合成；同一段裡的條目在原片是連著唸的），條目間的停頓照下面的稿。輸出 fx-tail.mp4／.srt 與 tail-truth.json。
情況（每段一行；「|」是條目界）：
  U1  一條，後面停 1.00 秒
  U2  22 字、句末沒有標點，後面停 2.27 秒；停頓中間有一條沒有漢字的條目（♪ ♪，匯入時不收）
  U3  19 字，後面停 0.29 秒（新稿和 U2 同一句：新聲音連著唸，原片卻有停頓）
  U4  計|所：原片連著唸（弱音「計」）
  U5  的|另：原片連著唸（弱音「的」）
  U6  嗎|好|我：中間一條只有 1 個字（原片各停 0.35 秒；新稿同一句，新聲音連著唸）
  U7  原片語速 +14%（比新聲音快，要加速到約 1.14 倍），後面只停 0.20 秒；U7|U8 新稿同一句（連著唸）
  U8  一條（段界：前面停 2.40 秒）
  U9  長|大：一句在詞中間切成兩條（原片連著唸），「長」用確認的讀音 ㄓㄤˇ（替換「掌」）
合成 11 次（快取在輸出目錄的 .cache，重跑不重送）。
"""
import argparse, importlib.util, json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mmf_tail", os.path.join(HERE, "make_media_fixture.py"))
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
VOICE = "zh-TW-HsiaoChenNeural"
# (條目文字…, 語速, 後面停幾秒, 停頓中間的無漢字條目)
UTTER = [
    (["這段先說明流程目的。"], "-4%", 1.00, None),
    (["接下來要把每個步驟仔細檢查一遍確認沒有問題的"], "-4%", 2.27, "♪ ♪"),
    (["另外再把結果整理成一份完整的報告給大家。"], "-4%", 0.29, None),
    (["這部分會影響整體的設計", "所以要先確認需求。"], "-4%", 1.00, None),
    (["這是我們這次要特別注意的", "另外還有兩個小地方。"], "-4%", 1.00, None),
    (["大家準備好了嗎"], "-4%", 0.35, None),
    (["好"], "-4%", 0.35, None),
    (["我們開始吧。"], "-4%", 2.40, None),
    (["接著看第二個例子"], "+14%", 0.20, None),
    (["這個例子比較短。"], "-4%", 2.40, None),
    (["小朋友都在慢慢長", "大了。"], "-4%", 0.80, None),
]
CONFIRMED = {"char": "長", "in": "慢慢長", "reading": "ㄓㄤˇ", "repl": "掌"}
LEAD = 0.6


def load_core(skill):
    sys.dont_write_bytecode = True
    sp = importlib.util.spec_from_file_location("tp_core_tailfx", os.path.join(skill, "scripts", "polyphone.py"))
    C = importlib.util.module_from_spec(sp); sp.loader.exec_module(C)
    return C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    C = load_core(os.path.abspath(a.skill))
    cache = os.path.join(a.out, ".cache")
    tmp = tempfile.mkdtemp(prefix="fxt-", dir=a.out)
    try:
        audio = {}
        for rate in sorted({u[1] for u in UTTER}):
            texts = ["".join(u[0]) for u in UTTER if u[1] == rate]
            got, new, fail = C.synth_edge(texts, VOICE, rate, cache)
            if fail:
                print("ERR 合成失敗：%s" % fail)
                return 1
            for t in texts:
                mp3, words = got[t]
                audio[(t, rate)] = (open(mp3, "rb").read(), words)
        import array
        track = array.array("h", [0] * int(LEAD * F.SR_OUT))
        cues, ut = [], []
        for parts, rate, gap, silent in UTTER:
            text = "".join(parts)
            mp3, words = audio[(text, rate)]
            st0 = len(track) / F.SR_OUT
            track.extend(F.pcm(mp3, tmp))
            ct = F.char_times(text, words)
            at = 0
            for p in parts:
                xs = [c for c in ct[at:at + len(p)] if c]
                cues.append({"text": p, "utter": len(ut), "start": round(st0 + xs[0][0], 3), "end": round(st0 + xs[-1][1] + 0.1, 3),
                             "word_start": round(st0 + xs[0][0], 3), "word_end": round(st0 + xs[-1][1], 3), "connected_orig": len(parts) > 1})
                at += len(p)
            end_speech = len(track) / F.SR_OUT
            if silent:
                mid = end_speech + gap / 2
                cues.append({"text": silent, "utter": None, "start": round(mid - 0.5, 3), "end": round(mid + 0.5, 3), "silent": True})
            track.extend([0] * int(gap * F.SR_OUT))
            ut.append({"text": text, "rate": rate, "start": round(st0, 3), "end": round(end_speech, 3), "gap_after": gap})
        track.extend([0] * int(0.8 * F.SR_OUT))
        for i in range(len(cues) - 1):
            cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"])
        dur = len(track) / F.SR_OUT
        wav = os.path.join(tmp, "fx-tail.wav")
        F.write_wav(wav, track)
        F.make_mp4(os.path.join(a.out, "fx-tail.mp4"), wav, dur, dur / 2)
        F.write_subs(os.path.join(a.out, "fx-tail"), cues, ("srt",), dur)
        truth = {"voice": VOICE, "duration": round(dur, 3), "utterances": ut, "cues": cues, "confirmed": CONFIRMED}
        with open(os.path.join(a.out, "tail-truth.json"), "w", encoding="utf-8") as f:
            json.dump(truth, f, ensure_ascii=False, indent=1)
        print("OK 素材 %s：fx-tail.mp4／.srt（%d 條，%.1f 秒）、tail-truth.json" % (a.out, len(cues), dur))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
