#!/usr/bin/env python3
"""tts-polyphone 1.2.1 的長素材產生器：120 句以上的影片＋字幕（自寫稿件；不用任何客戶或專案素材；產物不進 repo）

用途：media voice／media verify 在「整支影片、上百句」規模下的合成量與配速（edge-tts 會不會被擋、要多久）。
要 edge-tts（呼叫微軟的免費服務，要連網）與 ffmpeg。在 repo 根目錄：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/make_long_fixture.py --out <輸出目錄>

合成是一句一句、一次一個、每句之間至少隔 --gap 秒（預設 0.6）；失敗就退避重試，連續 5 句都失敗就停下（不要把服務打到被擋）。
已合成的句子留在 <輸出目錄>/parts/，重跑只補缺的。
產生（<輸出目錄>/）：
  fx-long.mp4＋fx-long.srt   --voice（預設 zh-TW-HsiaoChenNeural）、--rate（預設 +6%）、--sentences 句（預設 120）；每 --para 句一段（預設 6），
                             句間停頓 0.45 秒、段間 1.8 秒（高於 media.chunk_groups() 的切段門檻）；畫面是單色 640×360、10 fps
  long-truth.json            聲音、語速、每句文字與起訖
"""
import argparse, asyncio, json, os, subprocess, sys, time, wave

CN = "零一二三四五六七八九"
TEMPLATES = [
    "請打開第{n}行，確認行號沒有寫錯。",
    "如果連線失敗，就等{k}秒再重試一次。",
    "第{n}組資料重複了，要先去重再匯入。",
    "這棵小樹長得很快，{k}個月就長高了不少。",
    "我們量了一下，這個檔案大約有{n}行。",
    "銀行的系統會在{k}點重新開機。",
    "畫面上第{n}行的字太小，可以放大來看。",
    "這個步驟很重要，第{k}次執行前要先備份。",
    "音樂播放器的音量調到{n}就好。",
    "還有{k}個問題，我們下一次再討論。",
    "重量超過{n}公斤的包裹要另外處理。",
    "他在第{k}排的座位上睡著了，大家都覺得好笑。",
]
SR = 48000


def cn(n):
    if n < 10:
        return CN[n]
    if n < 20:
        return "十" + (CN[n % 10] if n % 10 else "")
    if n < 100:
        return CN[n // 10] + "十" + (CN[n % 10] if n % 10 else "")
    h, r = divmod(n, 100)
    return CN[h] + "百" + ("" if not r else ("零" + CN[r] if r < 10 else cn(r) if r >= 20 else "一" + cn(r)))


def sentences(n):
    out, k = {}, 0
    while len(out) < n:
        for i, t in enumerate(TEMPLATES):
            if len(out) >= n:
                break
            out.setdefault(t.format(n=cn(12 + 7 * k + i), k=cn(2 + (k * 5 + i * 3) % 97)), None)
        k += 1
    return list(out)


def ffmpeg(*args):
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y"] + list(args), capture_output=True)
    if p.returncode:
        raise SystemExit("ffmpeg 失敗：%s" % p.stderr.decode("utf-8", "replace")[-600:])
    return p.stdout


async def synth_all(texts, voice, rate, parts, gap):
    import edge_tts
    os.makedirs(parts, exist_ok=True)
    fails, sent, last = 0, 0, 0.0
    for i, t in enumerate(texts):
        mp3, js = os.path.join(parts, "%03d.mp3" % i), os.path.join(parts, "%03d.json" % i)
        if os.path.exists(mp3) and os.path.exists(js):
            continue
        for attempt in range(4):
            wait = gap - (time.time() - last)
            if wait > 0:
                await asyncio.sleep(wait)
            last = time.time(); sent += 1
            try:
                audio, words = bytearray(), []
                async for ch in edge_tts.Communicate(t, voice, rate=rate, boundary="WordBoundary").stream():
                    if ch["type"] == "audio":
                        audio += ch["data"]
                    elif ch["type"] == "WordBoundary":
                        words.append((ch["offset"] / 1e7, ch["duration"] / 1e7, ch["text"]))
                if not audio or not words:
                    raise RuntimeError("沒有音訊或字級時間戳")
                open(mp3, "wb").write(audio)
                json.dump({"text": t, "words": words}, open(js, "w", encoding="utf-8"), ensure_ascii=False)
                fails = 0
                break
            except Exception as e:
                print("  ⚠ 第 %d 句第 %d 次失敗：%s" % (i + 1, attempt + 1, type(e).__name__), file=sys.stderr, flush=True)
                await asyncio.sleep(3 * (attempt + 1))
        else:
            fails += 1
            if fails >= 5:
                raise SystemExit("連續 %d 句合成失敗：服務可能暫時擋下，稍後重跑（已合成的在 %s，會接著做）" % (fails, parts))
        if (i + 1) % 20 == 0:
            print("  %d/%d 句" % (i + 1, len(texts)), flush=True)
    return sent


def pcm(mp3):
    raw = ffmpeg("-i", mp3, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-")
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--voice", default="zh-TW-HsiaoChenNeural")
    ap.add_argument("--rate", default="+6%")
    ap.add_argument("--sentences", type=int, default=120)
    ap.add_argument("--para", type=int, default=6)
    ap.add_argument("--gap", type=float, default=0.6, help="相鄰兩次請求的最短間隔秒數（預設 %(default)s）")
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    texts = sentences(a.sentences)
    parts = os.path.join(out, "parts")
    t0 = time.time()
    sent = asyncio.run(synth_all(texts, a.voice, a.rate, parts, a.gap))
    print("合成 %d 句（本次送出 %d 次請求、%.0f 秒）" % (len(texts), sent, time.time() - t0), flush=True)
    pcm_all, cues, t = bytearray(), [], 0.6
    pcm_all += b"\0\0" * int(SR * 0.6)
    for i, s in enumerate(texts):
        words = json.load(open(os.path.join(parts, "%03d.json" % i), encoding="utf-8"))["words"]
        y = pcm(os.path.join(parts, "%03d.mp3" % i))
        a0, a1 = words[0][0], words[-1][0] + words[-1][1]
        seg = y[int(max(0.0, a0 - 0.05) * SR) * 2:int((a1 + 0.12) * SR) * 2]
        start = t + (a0 - max(0.0, a0 - 0.05))
        cues.append({"n": i + 1, "text": s, "start": round(start, 3), "end": round(start + (a1 - a0), 3)})
        pcm_all += seg
        t += len(seg) / 2 / SR
        g = 1.8 if (i + 1) % a.para == 0 else 0.45
        pcm_all += b"\0\0" * int(SR * g)
        t += g
    wav = os.path.join(out, "fx-long.wav")
    with wave.open(wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(bytes(pcm_all))
    dur = len(pcm_all) / 2 / SR
    ffmpeg("-f", "lavfi", "-i", "color=c=0x334455:s=640x360:r=10:d=%.3f" % dur, "-i", wav, "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-ar", "48000", "-ac", "1", "-shortest", os.path.join(out, "fx-long.mp4"))
    os.remove(wav)

    def ts(x):
        ms = int(round(x * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
        return "%02d:%02d:%02d,%03d" % (h, m, s, ms)
    with open(os.path.join(out, "fx-long.srt"), "w", encoding="utf-8", newline="\n") as f:
        for c in cues:
            f.write("%d\n%s --> %s\n%s\n\n" % (c["n"], ts(c["start"]), ts(c["end"]), c["text"]))
    json.dump({"voice": a.voice, "rate": a.rate, "duration": round(dur, 3), "para": a.para, "cues": cues},
              open(os.path.join(out, "long-truth.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("OK %s：%d 句、%.1f 秒" % (os.path.join(out, "fx-long.mp4"), len(texts), dur))


if __name__ == "__main__":
    main()
