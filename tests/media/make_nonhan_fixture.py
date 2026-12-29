#!/usr/bin/env python3
"""tts-polyphone 1.2.8「沒有漢字的條目」的測試素材（自寫稿件；產物不進 repo）

要 edge-tts（連網）、ffmpeg 與 skill（合成走 skill 的配速層 synth_edge）。在 repo 根目錄：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/make_nonhan_fixture.py \\
      --skill TTS-Polyphone-Skill/tts-polyphone-v1.2.8 --out <輸出目錄>

原片：HsiaoChen −4%，每組「條目 A｜一條沒有漢字的條目 X｜條目 B」，A、B、X 各自單獨合成。X 涵蓋：英文（OK、Python、AI）、數字（2026）、
常見符號（50%、A+B）、原片沒有人聲（Thank you）、音效標籤（[Music]、(laughs)）、網址（www.example.com，原片有唸）、檔案路徑、只有符號（...），
以及「沒有人聲、但前一條的語音拖進這條的字幕時間」（Bye：A 的字幕提早 0.25 秒結束）。X 在句中（A 沒有句末標點）與兩句之間（A 有句號）都有。
輸出 fx-nonhan.mp4／.srt 與 nonhan-truth.json（每條的字級起訖、預期配不配音）。合成 33 次（快取在輸出目錄的 .cache，重跑不重送）。
"""
import argparse, importlib.util, json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mmf_nonhan", os.path.join(HERE, "make_media_fixture.py"))
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
VOICE = "zh-TW-HsiaoChenNeural"
RATE = "-4%"
# (A, X, B, X 在原片有沒有人聲, 預期：dub／tag／url／voice／symbol, 備註)
GROUPS = [
    ("我們先看今天的重點", "OK", "然後開始第一個部分。", True, "dub", "句中、英文"),
    ("這次的目標訂在明年。", "2026", "大家覺得怎麼樣。", True, "dub", "兩句之間、數字"),
    ("這個版本的效能提升了", "50%", "比上一版快很多。", True, "dub", "句中、百分比"),
    ("接下來請大家打開", "Python", "的編輯器。", True, "dub", "句中、英文單字"),
    ("我們用", "AI", "來整理銀行的資料。", True, "dub", "句中、縮寫"),
    ("今天就先講到這裡。", "Thank you", "我們下次見。", False, "voice", "原片沒有人聲"),
    ("請看畫面上的說明。", "[Music]", "這是很重要的一步。", False, "tag", "音效標籤"),
    ("細節都寫在網站上", "www.example.com", "有空可以去看看。", True, "url", "網址（原片有唸）"),
    ("設定檔放在這個位置", "setup/config.json", "記得先備份。", False, "url", "檔案路徑"),
    ("這一段大家可以笑一下。", "(laughs)", "好，我們繼續。", False, "tag", "音效標籤"),
    ("答案就是", "A+B", "這麼簡單。", True, "dub", "句中、加號"),
    ("最後再提醒一次", "Bye", "還是要多練習。", False, "voice", "沒有人聲、前一條的語音拖進字幕時間"),
    ("影片到這裡結束。", "...", "謝謝收看。", False, "symbol", "只有符號"),
]
GAP = 1.6               # A 和 B 之間（X 在中間）
BETWEEN = 1.0           # 組和組之間
SPLIT_AFTER = 6         # 第 7 組之後停 2.6 秒（段界：分成兩段）
LEAD = 0.6
BLEED = 0.25            # Bye：A 的字幕比語音結束早 0.25 秒結束、X 從那裡開始


def load_core(skill):
    sys.dont_write_bytecode = True
    sp = importlib.util.spec_from_file_location("tp_core_nhfx", os.path.join(skill, "scripts", "polyphone.py"))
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
    tmp = tempfile.mkdtemp(prefix="fxn-", dir=a.out)
    try:
        texts = [g[0] for g in GROUPS] + [g[2] for g in GROUPS] + [g[1] for g in GROUPS if g[3]]
        got, new, fail = C.synth_edge(texts, VOICE, RATE, cache)
        if fail:
            print("ERR 合成失敗：%s" % fail)
            return 1
        import array
        track = array.array("h", [0] * int(LEAD * F.SR_OUT))
        cues, groups = [], []

        def put(text, extra=None):
            mp3, words = got[text]
            st0 = len(track) / F.SR_OUT
            track.extend(F.pcm(open(mp3, "rb").read(), tmp))
            xs = [c for c in F.char_times(text, words) if c] or [(0.05, len(track) / F.SR_OUT - st0 - 0.05)]
            on = F.audible(track, st0 + xs[0][0] - 0.1, st0 + xs[0][0] + 0.6)[0]
            c = {"text": text, "start": round(st0 + xs[0][0], 3), "end": round(st0 + xs[-1][1] + 0.1, 3),
                 "word_start": round(st0 + xs[0][0], 3), "word_end": round(st0 + xs[-1][1], 3), "onset": on,
                 "speech_end": round(len(track) / F.SR_OUT, 3)}
            c.update(extra or {})
            cues.append(c)
            return c
        for n, (A, X, B, spoken, exp, note) in enumerate(GROUPS):
            ca = put(A, {"group": n, "role": "A"})
            g0 = len(track) / F.SR_OUT
            if spoken:      # X 在原片有人聲：前後各留一些停頓
                track.extend([0] * int(0.5 * F.SR_OUT))
                cx = put(X, {"group": n, "role": "X", "spoken": True, "expect": exp, "note": note})
                cx["start"], cx["end"] = round(cx["start"] - 0.05, 3), round(cx["speech_end"] + 0.05, 3)
                rest = GAP - (len(track) / F.SR_OUT - g0)
                track.extend([0] * int(max(0.5, rest) * F.SR_OUT))
            else:
                if exp == "voice" and X == "Bye":       # 前一條的字幕提早結束、X 的字幕時間蓋到前一條的語音尾巴
                    ca["end"] = round(ca["word_end"] - BLEED, 3)
                    cues.append({"text": X, "group": n, "role": "X", "spoken": False, "expect": exp, "note": note,
                                 "start": ca["end"], "end": round(g0 + 0.6, 3)})
                else:
                    mid = g0 + GAP / 2
                    cues.append({"text": X, "group": n, "role": "X", "spoken": False, "expect": exp, "note": note,
                                 "start": round(mid - 0.4, 3), "end": round(mid + 0.4, 3)})
                track.extend([0] * int(GAP * F.SR_OUT))
            cb = put(B, {"group": n, "role": "B"})
            groups.append({"A": A, "X": X, "B": B, "spoken": spoken, "expect": exp, "note": note, "b_start": cb["start"]})
            track.extend([0] * int((2.6 if n == SPLIT_AFTER else BETWEEN) * F.SR_OUT))
        track.extend([0] * int(0.8 * F.SR_OUT))
        for i in range(len(cues) - 1):
            cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"])
        dur = len(track) / F.SR_OUT
        wav = os.path.join(tmp, "fx-nonhan.wav")
        F.write_wav(wav, track)
        F.make_mp4(os.path.join(a.out, "fx-nonhan.mp4"), wav, dur, dur / 2)
        F.write_subs(os.path.join(a.out, "fx-nonhan"), cues, ("srt",), dur)
        truth = {"voice": VOICE, "rate": RATE, "duration": round(dur, 3), "groups": groups, "cues": cues}
        with open(os.path.join(a.out, "nonhan-truth.json"), "w", encoding="utf-8") as f:
            json.dump(truth, f, ensure_ascii=False, indent=1)
        print("OK 素材 %s：fx-nonhan.mp4／.srt（%d 條，%.1f 秒）、nonhan-truth.json（新合成 %d）" % (a.out, len(cues), dur, new))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
