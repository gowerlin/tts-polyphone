#!/usr/bin/env python3
"""tts-polyphone 1.2.7「cue 32 型：前一條最後一個字被截」的測試素材（自寫稿件；產物不進 repo）

要 edge-tts（連網）、ffmpeg 與 skill（合成走 skill 的配速層 synth_edge）。在 repo 根目錄：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/make_valley_fixture.py \\
      --skill TTS-Polyphone-Skill/tts-polyphone-v1.2.7 --out <輸出目錄>

原片：HsiaoChen −4%，每組「條目 A（句末沒有標點）｜一條沒有漢字的條目｜條目 B」：A、B 各自單獨合成（原片在 A 之後停了一段），
停頓中間有一條沒有漢字的條目（匯入時不收）→ 新稿把 A、B 接成同一句、新聲音連著唸，就是使用者 cue 32｜34 的情況。
A 的最後一個字涵蓋 -ㄧ、-ㄢ、-ㄤ、-ㄚ、-ㄛ、輕聲；B 的第一個字有塞音、擦音、鼻音、零聲母。其中 2 組的「沒有漢字的條目」在原片有人聲
（英文「OK」、數字「2026」），用來看新影片在那段時間的處理（只查、回報）。輸出 fx-valley.mp4／.srt 與 valley-truth.json。
合成 26 次（快取在輸出目錄的 .cache，重跑不重送）。
"""
import argparse, importlib.util, json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mmf_valley", os.path.join(HERE, "make_media_fixture.py"))
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
VOICE = "zh-TW-HsiaoChenNeural"
RATE = "-4%"
# (A, B, 原片在 A 之後停幾秒, 中間那條沒有漢字的條目, 那條在原片有沒有人聲)
GROUPS = [
    ("我們這次要重新檢查整個系統的設計", "所以要先確認需求。", 2.27, "♪ ♪", False),          # 計 -ㄧ｜所 擦音
    ("這件事要先排好下一次會議的時間", "大家可以再討論。", 1.60, "♪", False),                # 間 -ㄢ｜大 塞音
    ("我們會先調整整個專案前進的方向", "然後再決定細節。", 1.80, "OK", True),                # 向 -ㄤ｜然；中間有人說 OK
    ("今天的分享就到這裡謝謝大家", "我們繼續下一題。", 2.00, "♪ ♪", False),                  # 家 -ㄚ｜我 零聲母
    ("這個問題我們上個禮拜已經解決了", "接下來看第二個。", 1.40, "♪", False),                # 了 輕聲｜接
    ("這是我們這次要特別注意的", "另外還有兩個小地方。", 2.27, "♪ ♪", False),                # 的 輕聲｜另
    ("我覺得你剛剛說的完全沒有錯", "每個人都要參加。", 1.50, "2026", True),                  # 錯 -ㄛ｜每 鼻音；中間有人說 2026
    ("剛才提到的就是那個地方", "目前還沒有完成。", 1.90, "♪", False),                        # 方｜目 鼻音
    ("這些東西都是我們自己做的", "沒有請外面的人。", 1.70, "♪ ♪", False),                    # 的｜沒 鼻音
    ("這部分我剛剛已經說過很多", "不用再重複一次。", 1.30, "♪", False),                      # 多 -ㄛ｜不 塞音
    ("每一個步驟都要仔細的檢查", "而且要做紀錄。", 2.10, "♪ ♪", False),                      # 查 -ㄚ｜而 零聲母
    ("這個部分的資料都放在這裡了", "發現問題就馬上回報。", 1.60, "♪", False),                # 了｜發 擦音
]
BETWEEN = 1.0           # 組和組之間（B 的句號之後）
SPLIT_AFTER = 5         # 第 6 組之後停 2.6 秒（段界：分成兩段）
LEAD = 0.6


def load_core(skill):
    sys.dont_write_bytecode = True
    sp = importlib.util.spec_from_file_location("tp_core_valfx", os.path.join(skill, "scripts", "polyphone.py"))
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
    tmp = tempfile.mkdtemp(prefix="fxv-", dir=a.out)
    try:
        texts = [g[0] for g in GROUPS] + [g[1] for g in GROUPS] + [g[3] for g in GROUPS if g[4]]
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
            ct = F.char_times(text, words)
            xs = [c for c in ct if c]
            c = {"text": text, "start": round(st0 + xs[0][0], 3), "end": round(st0 + xs[-1][1] + 0.1, 3),
                 "word_start": round(st0 + xs[0][0], 3), "word_end": round(st0 + xs[-1][1], 3), "speech_end": round(len(track) / F.SR_OUT, 3)}
            c.update(extra or {})
            cues.append(c)
            return c
        for n, (A, B, gap, mid, spoken) in enumerate(GROUPS):
            ca = put(A, {"group": n, "role": "A"})
            g0 = len(track) / F.SR_OUT
            if spoken:      # 停頓中間有人聲（沒有漢字的條目）：前後各留一半
                track.extend([0] * int((gap / 2 - 0.3) * F.SR_OUT))
                cm = put(mid, {"group": n, "role": "mid", "silent": False, "spoken": True})
                cm["start"], cm["end"] = round(cm["start"] - 0.05, 3), round(cm["speech_end"] + 0.05, 3)
                rest = gap - (len(track) / F.SR_OUT - g0)
                track.extend([0] * int(max(0.3, rest) * F.SR_OUT))
            else:
                mid_t = g0 + gap / 2
                cues.append({"text": mid, "group": n, "role": "mid", "start": round(mid_t - 0.4, 3), "end": round(mid_t + 0.4, 3), "silent": True})
                track.extend([0] * int(gap * F.SR_OUT))
            cb = put(B, {"group": n, "role": "B"})
            groups.append({"A": A, "B": B, "gap": gap, "mid": mid, "spoken": spoken, "a_end": ca["speech_end"], "b_start": cb["start"]})
            track.extend([0] * int((2.6 if n == SPLIT_AFTER else BETWEEN) * F.SR_OUT))
        track.extend([0] * int(0.8 * F.SR_OUT))
        for i in range(len(cues) - 1):
            cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"])
        dur = len(track) / F.SR_OUT
        wav = os.path.join(tmp, "fx-valley.wav")
        F.write_wav(wav, track)
        F.make_mp4(os.path.join(a.out, "fx-valley.mp4"), wav, dur, dur / 2)
        F.write_subs(os.path.join(a.out, "fx-valley"), cues, ("srt",), dur)
        truth = {"voice": VOICE, "rate": RATE, "duration": round(dur, 3), "groups": groups, "cues": cues}
        with open(os.path.join(a.out, "valley-truth.json"), "w", encoding="utf-8") as f:
            json.dump(truth, f, ensure_ascii=False, indent=1)
        print("OK 素材 %s：fx-valley.mp4／.srt（%d 條，%.1f 秒）、valley-truth.json（新合成 %d）" % (a.out, len(cues), dur, new))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
