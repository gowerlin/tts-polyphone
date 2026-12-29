#!/usr/bin/env python3
"""tts-polyphone 1.2.8「條目起點被吸到前一條的逗號停頓」的測試素材（自寫稿件；產物不進 repo）

要 edge-tts（連網）與 ffmpeg（合成走 skill 的配速層 synth_edge）。在 repo 根目錄：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/make_snap_fixture.py \\
      --skill TTS-Polyphone-Skill/tts-polyphone-v1.2.8 --out <輸出目錄>

原片：HsiaoChen −4%，每段整段合成（逗號處是新聲音自己的停頓，模仿一般的講稿錄音）。字幕條目在句中切開，每個條目界標一種：
  after＝切在逗號後（前一條在條目界前 1～3 個字有逗號：逗號在前一條結尾前約 0.3～0.6 秒）
  before＝切在逗號前（這一條開頭 1～3 個字後有逗號）
  at＝切在逗號上（前一條以逗號結尾；一般的情況）
  none＝附近沒有逗號（前後 4 個字內沒有標點，新聲音連著唸）
  both＝前一條結尾前、這一條開頭後都有逗號
條目起點＝第一個字的字級時間戳加固定的小偏差（±0.08 秒內，同 make_rate_fixture.py），終點＝下一條起點。
snap-truth.json：每條的字級起點、聽得到的起點、條目界的種類、前一條的最後一個字的字級迄點。合成 9 次。
"""
import argparse, importlib.util, json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mmf_snap", os.path.join(HERE, "make_media_fixture.py"))
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
VOICE = "zh-TW-HsiaoChenNeural"
RATE = "-4%"
# 每段：(段落文字, [每條的第一個字串（從這裡切開）…，第一條從段首開始])；每個切點後面標種類
PARAS = [
    ("今天我們要談的是，如何在短時間內完成一份報告，這需要一些技巧。",
     [("在短時間", "after"), ("這需要", "at")]),
    ("首先，大家要把資料整理好，接著再決定報告的架構，最後才開始寫。",
     [("整理好", "before"), ("的架構", "before")]),
    ("很多人覺得寫報告很難，其實只要方法對了，就會變得簡單很多。",
     [("其實只要", "at"), ("變得", "after")]),
    ("我們先來看一個例子，這是去年某個團隊做的專案，他們只花了三天就完成。",
     [("團隊做的", "none"), ("只花了", "after")]),
    ("如果你也想試試看，可以從今天就開始練習，不用等到下個月再說。",
     [("試試看", "before"), ("不用等", "at"), ("下個月", "none")]),
    ("這個方法的重點在於，每天花一點時間，慢慢累積自己的經驗。",
     [("每天花", "at"), ("累積", "after")]),
    ("所以請大家記得每天都要抽出一點時間來練習。",
     [("每天都要", "none"), ("一點時間", "none")]),
    ("我先講結論，再說明原因，最後回答大家的問題。",
     [("說明原因", "after"), ("最後", "at")]),
    ("大家看這張圖，左邊是舊的，右邊是新的，差別很明顯。",
     [("舊的", "both"), ("的，差別", "before")]),
]
JITTER = (0.06, -0.05, 0.08, -0.04, 0.03, -0.07, 0.05, -0.02)
LEAD, BETWEEN = 0.6, 1.4


def load_core(skill):
    sys.dont_write_bytecode = True
    sp = importlib.util.spec_from_file_location("tp_core_snfx", os.path.join(skill, "scripts", "polyphone.py"))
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
    tmp = tempfile.mkdtemp(prefix="fxs-", dir=a.out)
    try:
        got, new, fail = C.synth_edge([p for p, _ in PARAS], VOICE, RATE, cache)
        if fail:
            print("ERR 合成失敗：%s" % fail)
            return 1
        import array
        track = array.array("h", [0] * int(LEAD * F.SR_OUT))
        cues, warn, j = [], [], 0
        for pi, (para, cuts) in enumerate(PARAS):
            mp3, words = got[para]
            st0 = len(track) / F.SR_OUT
            track.extend(F.pcm(open(mp3, "rb").read(), tmp))
            ct = F.char_times(para, words)
            wst = set()
            at = 0
            for st, du, w in words:
                i = para.find(w, at)
                if i >= 0:
                    wst.add(i); at = i + len(w)
            pos, kinds = [0], [None]
            for s, kind in cuts:
                p = para.find(s, pos[-1] + 1)
                if p < 0:
                    raise SystemExit("找不到切點 %s" % s)
                if p not in wst:
                    warn.append("段 %d 切點「%s」不在字級時間戳的詞首（起點用詞內平均分的時間）" % (pi, s))
                pos.append(p); kinds.append(kind)
            pos.append(len(para))
            for k in range(len(pos) - 1):
                x, y = pos[k], pos[k + 1]
                xs = [c for c in ct[x:y] if c]
                t0 = st0 + xs[0][0]
                prev_end = None
                if k > 0:
                    pv = [c for c in ct[pos[k - 1]:x] if c]
                    prev_end = round(st0 + pv[-1][1], 3)
                on = F.audible(track, t0 - 0.05, t0 + 0.6)[0]
                js = JITTER[j % len(JITTER)]; j += 1
                cues.append({"text": para[x:y].strip(), "para": pi, "kind": kinds[k], "word_start": round(t0, 3), "onset": on,
                             "prev_word_end": prev_end, "start": round(max(0.0, t0 + js), 3), "end": round(st0 + xs[-1][1] + 0.1, 3)})
            track.extend([0] * int(BETWEEN * F.SR_OUT))
        track.extend([0] * int(0.8 * F.SR_OUT))
        for i in range(len(cues) - 1):
            cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"])
        dur = len(track) / F.SR_OUT
        wav = os.path.join(tmp, "fx-snap.wav")
        F.write_wav(wav, track)
        F.make_mp4(os.path.join(a.out, "fx-snap.mp4"), wav, dur, dur / 2)
        F.write_subs(os.path.join(a.out, "fx-snap"), cues, ("srt",), dur)
        truth = {"voice": VOICE, "rate": RATE, "duration": round(dur, 3), "cues": cues, "warn": warn}
        with open(os.path.join(a.out, "snap-truth.json"), "w", encoding="utf-8") as f:
            json.dump(truth, f, ensure_ascii=False, indent=1)
        for w in warn:
            print("WARN %s" % w)
        print("OK 素材 %s：fx-snap.mp4／.srt（%d 條，%.1f 秒）、snap-truth.json（新合成 %d）" % (a.out, len(cues), dur, new))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
