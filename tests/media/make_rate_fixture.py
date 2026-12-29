#!/usr/bin/env python3
"""tts-polyphone 1.2.2 語速量測與「字幕起點不動」的測試素材（自寫稿件；產物不進 repo）

要 edge-tts（連網）與 ffmpeg。在 repo 根目錄：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/make_rate_fixture.py --out <輸出目錄>

用 make_media_fixture.py 的兩段稿件，以 HsiaoChen 的**已知語速**一段一段合成（模仿「一張投影片一段講稿」）：
  fx-r-m04.mp4／.srt   語速 −4%
  fx-r-p08.mp4／.srt   語速 +8%
  fx-r-m12.mp4／.srt   語速 −12%
  fx-r-aud.m4a／.srt   只有音檔（−4% 那條音軌）
字幕條目的切法（每段四句）：第 1 句在「，」切成兩條；第 2 句一條；第 3、4 句併成一條（一條字幕好幾句）。
條目時間＝該條第一個字與最後一個字的字級時間戳，再加固定的小偏差（模仿人工對時，±0.1 秒內）。
rate-truth.json：每支的語速、每條字幕的字級起訖與聽得到的起點（乾淨音軌、−40 dBFS）。合成 6 次（3 種語速 × 2 段）。
"""
import argparse, array, asyncio, importlib.util, json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mmf", os.path.join(HERE, "make_media_fixture.py"))
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
RATES = {"fx-r-m04": "-4%", "fx-r-p08": "+8%", "fx-r-m12": "-12%"}
JITTER = (0.06, -0.05, 0.08, -0.04, 0.03, -0.07, 0.05, -0.02)   # 條目起點的固定偏差（秒）
VOICE = "zh-TW-HsiaoChenNeural"


def layout(para):
    """一段的句子 → 條目字範圍 [(起, 迄)]：第 1 句在「，」切兩條、第 2 句一條、第 3＋4 句一條（其餘每句一條）"""
    ss = []
    for at, s in F.sentences(para):
        a0 = at + len(s) - len(s.lstrip())
        ss.append((a0, at + len(s.rstrip())))
    out = []
    a, b = ss[0]
    cut = para.find("，", a, b) + 1
    out += [(a, cut), (cut, b)] if 0 < cut < b else [(a, b)]
    if len(ss) > 1:
        out.append(ss[1])
    if len(ss) > 3:
        out.append((ss[2][0], ss[3][1]))
        out += ss[4:]
    elif len(ss) > 2:
        out += ss[2:]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="fxr-", dir=a.out)
    truth = {"voice": VOICE, "paragraphs": F.PARAGRAPHS, "variants": {}}
    try:
        async def go():
            res = {}
            for name, rate in RATES.items():
                res[name] = [await F.synth(p, VOICE, rate) for p in F.PARAGRAPHS]
            return res
        res = asyncio.run(go())
        for name, rate in RATES.items():
            track, starts = F.build_track([F.pcm(mp3, tmp) for mp3, _ in res[name]], tmp)
            wav = os.path.join(tmp, name + ".wav")
            F.write_wav(wav, track)
            dur = len(track) / F.SR_OUT
            cues, j = [], 0
            for k, (p, (_, words), st0) in enumerate(zip(F.PARAGRAPHS, res[name], starts)):
                ct = F.char_times(p, words)
                for x, y in layout(p):
                    t0 = st0 + ct[x][0]
                    t1 = st0 + max(c[1] for c in ct[x:y])
                    on = F.audible(track, t0 - 0.05, t0 + 0.6)[0]
                    js = JITTER[j % len(JITTER)]; j += 1
                    cues.append({"text": p[x:y], "para": k, "word_start": round(t0, 3), "word_end": round(t1, 3), "onset": on,
                                 "start": round(max(0.0, t0 + js), 3), "end": round(t1 + 0.1, 3)})
            for i in range(len(cues) - 1):     # 字幕不重疊
                cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"])
            split = starts[1] - F.GAP / 2
            F.make_mp4(os.path.join(a.out, name + ".mp4"), wav, dur, split)
            F.write_subs(os.path.join(a.out, name), cues, ("srt",), dur)
            truth["variants"][name] = {"rate": rate, "duration": round(dur, 3), "cues": cues}
            if name == "fx-r-m04":
                F.ffmpeg("-i", wav, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=%d" % F.SR_OUT, "-c:a", "aac", "-b:a", "112k", "-ac", "1",
                         "-map_metadata", "-1", os.path.join(a.out, "fx-r-aud.m4a"))
                shutil.copyfile(os.path.join(a.out, name + ".srt"), os.path.join(a.out, "fx-r-aud.srt"))
                truth["variants"]["fx-r-aud"] = dict(truth["variants"][name], audio_only=True)
        with open(os.path.join(a.out, "rate-truth.json"), "w", encoding="utf-8") as f:
            json.dump(truth, f, ensure_ascii=False, indent=1)
        print("OK 素材 %s：%s（合成 %d 次）" % (a.out, "、".join(sorted(truth["variants"])), len(RATES) * len(F.PARAGRAPHS)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
