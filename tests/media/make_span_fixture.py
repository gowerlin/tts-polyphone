#!/usr/bin/env python3
"""tts-polyphone 1.2.5「一句跨好幾條字幕」的測試素材：離線、不呼叫 TTS（自寫稿件；產物不進 repo）

原片的聲音用假 Azure 的合成音節（tests/azure/fake_azure.py 的 tone()，另一個音色、48 kHz）：每個字 0.24～0.32 秒、字和字之間 30 ms，
同一句裡的條目在原片是連著唸的（條目界在句子中間、沒有停頓）。只要 ffmpeg：
  python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/make_span_fixture.py --out <輸出目錄>
輸出 fx-span.mp4／.srt 與 span-truth.json（每條的字、原片起訖）。情況（每段一行；「|」是條目界）：
  S1  一條，後面停 0.80 秒（S2 後停 3.00 秒＝段界，其他句間 0.80 秒）
  S2  我們今天要介紹的|這個方法其實並不複雜|只要照著步驟一步一步做|就可以完成所有的設定。  三個界都在句中
  S3  接下來我們會一起|看看這份資料裡面最|重要的幾個數字然後再討|論下一季要怎麼調整|預算的分配方式。  四個界都在句中，兩個在詞中間
  S4  第三個部分比較簡單，|大家只要記得每天|檢查一次系統的狀態就好了。  一個界在逗號、一個在句中
  S5  一條（段尾）
"""
import argparse, array, hashlib, importlib.util, json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "azure"))
import fake_azure as FA     # noqa: E402

spec = importlib.util.spec_from_file_location("mmf_span", os.path.join(HERE, "make_media_fixture.py"))
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
UTTER = [   # (條目文字…, 後面停幾秒)
    (["這段先說明今天要做的事情。"], 0.8),
    (["我們今天要介紹的", "這個方法其實並不複雜", "只要照著步驟一步一步做", "就可以完成所有的設定。"], 3.0),
    (["接下來我們會一起", "看看這份資料裡面最", "重要的幾個數字然後再討", "論下一季要怎麼調整", "預算的分配方式。"], 0.8),
    (["第三個部分比較簡單，", "大家只要記得每天", "檢查一次系統的狀態就好了。"], 0.8),
    (["最後謝謝大家的參與。"], 0.0),
]
LEAD, VOICE = 0.6, "fixture-original"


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
    cues, ut = [], []
    for parts, gap in UTTER:
        st0 = len(track) / F.SR_OUT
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
                elif c in FA.COMMA:
                    track.extend([0] * int(0.25 * F.SR_OUT))
            cues.append({"text": p, "utter": len(ut), "start": round(first, 3), "end": round(last + 0.1, 3),
                         "word_start": round(first, 3), "word_end": round(last, 3)})
        ut.append({"text": "".join(parts), "start": round(st0, 3), "end": round(len(track) / F.SR_OUT, 3), "gap_after": gap})
        track.extend([0] * int(gap * F.SR_OUT))
    track.extend([0] * int(1.0 * F.SR_OUT))
    for i in range(len(cues) - 1):
        cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"])
    dur = len(track) / F.SR_OUT
    tmp = tempfile.mkdtemp(prefix="fxs-", dir=a.out)
    try:
        wav = os.path.join(tmp, "fx-span.wav")
        F.write_wav(wav, track)
        F.make_mp4(os.path.join(a.out, "fx-span.mp4"), wav, dur, dur / 2)
        F.write_subs(os.path.join(a.out, "fx-span"), cues, ("srt",), dur)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with open(os.path.join(a.out, "span-truth.json"), "w", encoding="utf-8") as f:
        json.dump({"duration": round(dur, 3), "utterances": ut, "cues": cues}, f, ensure_ascii=False, indent=1)
    print("OK 素材 %s：fx-span.mp4／.srt（%d 條，%.1f 秒）、span-truth.json" % (a.out, len(cues), dur))
    return 0


if __name__ == "__main__":
    sys.exit(main())
