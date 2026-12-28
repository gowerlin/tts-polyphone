#!/usr/bin/env python3
"""tts-polyphone 1.1.0 的 media 測試素材產生器（自寫稿件；不用任何客戶或專案素材；產物不進 repo）

要 edge-tts（呼叫微軟的免費服務，要連網）與 ffmpeg。在 repo 根目錄：
  uv run --no-project --python 3.12 --with edge-tts==7.3.1 python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/make_media_fixture.py --out <輸出目錄>

輸出目錄放 repo 外，或 TTS-Polyphone-Skill/tests/media/out/（已在 .gitignore）。服務端偶爾不給某個聲音（實測 YunJhe 常回 NoAudioReceived）：
加 --allow-missing-b 照樣產其他素材，晚點再重跑。
產生（<輸出目錄>/）：
  fx-base.mp4      HsiaoChen +0%、原文（不套詞表＝會唸錯的地方照樣唸錯）、720p、loudnorm＋AAC 48 kHz 單聲道（模仿常見的產生流程）
  fx-lex.mp4       同上，但送 TTS 的是套了起始詞表的替換稿（正確答案）；字幕是原文
  fx-rate10.mp4    變體 (a)：語速 +10%
  fx-yunjhe.mp4    變體 (b)：另一個聲音 YunJheNeural
  fx-bg.mp4        變體 (c)：fx-base 的聲音墊一條低音量粉紅雜訊（背景聲）
  fx-dplus.mp4／fx-dminus.mp4  變體 (d)：與 fx-base 同一支影片，字幕時間整體偏 +300／−300 ms
  fx-unknown.mp4   比對不到的聲音：YunJhe 的聲音升調（asetrate），不是任何 edge-tts 聲音
  fx-audio.m4a     只有音檔（fx-base 的聲音，AAC）
  fx-bi.mp4＋fx-bi.ass         雙語 ASS：中文樣式 ZH（含描邊疊層的重複行）、英文樣式 EN、畫面標題樣式 Sign（中文但不是旁白）
  每支都有同名字幕：fx-base 有 .srt .vtt .ass .ssa .sbv .lrc 六種；其他是 .srt（fx-bi 是 .ass）
  fx-e.mp4＋fx-e.srt／.vtt  變體 (e)（media fix C 的時間排法）：三段、兩張會動的畫面（testsrc2，每格不同），每段用不同語速合成（+6%／+35%／+14%）、
                   段間停頓 1.8／1.6 秒、頭尾 0.6 秒（每段先切掉 edge-tts 自帶的頭尾靜音）。用 HsiaoChen +0% 重配時：
                   第 1 段要借段後空檔、第 2 段（空間很短）加速到 1.08 倍仍放不下 → 延長畫面、第 3 段單段加速（≤ 1.08）
  truth.json       每支的聲音、語速、每句真正的起訖（edge-tts 字級時間戳）、字幕條目、詞表替換處
--only e：只產生（或重產）變體 (e)，其他素材與 truth.json 的其他項目不動。
"""
import argparse, array, asyncio, json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.1.0")
SR_OUT = 48000
LEAD, GAP, TAIL = 0.6, 1.4, 0.8
# 自寫稿件：兩段（模仿「一張投影片一段講稿」），含 edge-tts HsiaoChen 已知會唸錯、起始詞表有收的詞
PARAGRAPHS = [
    "打開設定檔之後，先看第一行的行號。如果連線失敗，就等三秒再重試一次。這個步驟很重要，請不要跳過。小樹苗會慢慢長大，需要耐心照顧。",
    "接著量了一下檔案大小，大約五百行程式碼。資料整理好以後，重複的項目也不去重。畫面上那行字太小，可以放大來看。謝謝大家的收看，我們下次見。",
]
# 變體 (e)：三段、各段語速不同 → 用 +0% 重配時各段變長的比例不同（借空檔／延長畫面／單段加速各觸發一次）
E_PARAS = [PARAGRAPHS[0], PARAGRAPHS[1], "最後再提醒一次，設定完成以後要重新整理頁面。這個方法很簡單，大家都學得會。"]
E_RATES = ("+6%", "+35%", "+14%")
E_GAPS = (1.8, 1.6)  # 段間停頓要高於 chunk_groups() 的切段門檻（max(1.2 秒, 1.6×句間停頓中位數)；本稿約 1.36 秒）
E_LEAD, E_TAIL = 0.6, 0.6
EN = ["After opening the settings file, look at the line number of the first line.", "If the connection fails, wait three seconds and retry once.",
      "This step is important, please do not skip it.", "The sapling will grow up slowly and needs patient care.",
      "Next we measured the file size, about five hundred lines of code.", "After the data is organized, duplicates are not removed.",
      "The text on that line of the screen is too small, zoom in to read it.", "Thanks for watching, see you next time."]


def ffmpeg(*args):
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y"] + list(args), capture_output=True)
    if p.returncode:
        raise SystemExit("ffmpeg 失敗：%s" % p.stderr.decode("utf-8", "replace")[-600:])
    return p.stdout


def apply_lexicon(text, tmp):
    """用 skill 的 apply（只用固定詞表）產生替換稿"""
    src, dst = os.path.join(tmp, "p.txt"), os.path.join(tmp, "p.tts.txt")
    with open(src, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    env = dict(os.environ, TTS_POLYPHONE_HOME=os.path.join(tmp, "home"))
    p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", os.path.join(SKILL, "scripts", "polyphone.py"), "--layers", "builtin",
                        "apply", src, dst], capture_output=True, env=env)
    if p.returncode:
        raise SystemExit("apply 失敗：%s" % p.stdout.decode("utf-8"))
    hits = [ln.split("\t") for ln in p.stdout.decode("utf-8").splitlines() if ln.strip()]
    return open(dst, encoding="utf-8").read(), [{"pos": int(h[0]), "src": h[1], "dst": h[2], "reading": h[3]} for h in hits]


async def synth(text, voice, rate, tries=4):
    import edge_tts
    err = None
    for attempt in range(tries):
        try:
            com = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
            audio, words = bytearray(), []
            async for ch in com.stream():
                if ch["type"] == "audio":
                    audio += ch["data"]
                elif ch["type"] == "WordBoundary":
                    words.append((ch["offset"] / 1e7, ch["duration"] / 1e7, ch["text"]))
            return bytes(audio), words
        except Exception as e:  # 服務端偶發錯誤
            err = e
            await asyncio.sleep(3 * (attempt + 1))
    raise RuntimeError("edge-tts 合成失敗（%s %s）：%s" % (voice, rate, err))


def pcm(mp3, tmp):
    p = os.path.join(tmp, "x.mp3")
    with open(p, "wb") as f:
        f.write(mp3)
    raw = ffmpeg("-i", p, "-f", "s16le", "-ac", "1", "-ar", str(SR_OUT), "-")
    a = array.array("h"); a.frombytes(raw)
    return a


def sentences(text):
    out, at = [], 0
    for s in re.split(r"(?<=[。！？；])", text):
        if s.strip():
            out.append((at, s))
        at += len(s)
    return out


def char_times(text, words):
    """字級時間戳（詞）→ 每個字的 (起, 迄)（詞內依字數平均分）"""
    t, cur = [None] * len(text), 0
    for st, du, w in words:
        i = text.find(w, cur)
        if i < 0:
            continue
        for k in range(len(w)):
            t[i + k] = (st + du * k / len(w), st + du * (k + 1) / len(w))
        cur = i + len(w)
    for k in range(len(t)):  # 標點：沿用前一個字的結尾
        if t[k] is None:
            prev = t[k - 1][1] if k and t[k - 1] else 0.0
            t[k] = (prev, prev)
    return t


def build_track(paras_audio, tmp):
    """各段 PCM → 一條音軌（前 LEAD 秒、段間 GAP 秒、後 TAIL 秒靜音）→ (array, 每段的起點秒)"""
    out, starts = array.array("h", [0] * int(LEAD * SR_OUT)), []
    for k, a in enumerate(paras_audio):
        starts.append(len(out) / SR_OUT)
        out.extend(a)
        out.extend([0] * int((GAP if k + 1 < len(paras_audio) else TAIL) * SR_OUT))
    return out, starts


def write_wav(path, a):
    import wave
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR_OUT)
        w.writeframes(a.tobytes())


def audible(track, t0, t1, thr=-40.0):
    """乾淨音軌（loudnorm 前）在 [t0, t1] 內第一個與最後一個 ≥ thr dBFS 的 5 ms 框 → (聽得到的起, 迄)"""
    import math
    n = int(0.005 * SR_OUT)
    a, b = max(0, int(t0 * SR_OUT)), min(len(track), int(t1 * SR_OUT))
    hit = []
    for i in range(a, b - n, n):
        fr = track[i:i + n]
        if 10 * math.log10(sum(x * x for x in fr) / n / 32768.0 ** 2 + 1e-10) >= thr:
            hit.append(i)
    return (round(hit[0] / SR_OUT, 3), round((hit[-1] + n) / SR_OUT, 3)) if hit else (t0, t1)


def add_onsets(sents, track):
    """truth 的 start／end＝edge-tts 字級時間戳（WordBoundary：該字音訊段的開頭，前面約 0.1 秒聽不到）；
    onset／offset＝聽得到的起訖（media fix C 時間排法測試的對照基準）"""
    for k, s in enumerate(sents):
        lo = sents[k - 1]["end"] if k else 0.0
        hi = sents[k + 1]["start"] if k + 1 < len(sents) else len(track) / SR_OUT
        s["onset"], s["offset"] = audible(track, max(lo, s["start"] - 0.05), min(hi, s["end"] + 0.3))


def truth_for(paras_orig, paras_sent, words_list, starts):
    """每句真正的起訖（影片時間）與條目（句子內在「，」拆成兩條；條目時間依字數比例估，模仿常見的產生流程）"""
    sents, cues = [], []
    for k, (p, ws, st0) in enumerate(zip(paras_sent, words_list, starts)):
        ct = char_times(p, ws)
        for at, s in sentences(p):
            a0 = at + len(s) - len(s.lstrip())
            b0 = at + len(s.rstrip())
            t0, t1 = st0 + ct[a0][0], st0 + max(x[1] for x in ct[a0:b0])
            text = paras_orig[k][a0:b0]
            sents.append({"para": k, "text": text, "start": round(t0, 3), "end": round(t1, 3)})
            cut = text.find("，") + 1
            parts = [text[:cut], text[cut:]] if 0 < cut < len(text) else [text]
            at2 = t0
            for part in parts:
                dur = (t1 - t0) * len(part) / len(text)
                cues.append({"text": part, "start": round(at2, 3), "end": round(at2 + dur, 3)})
                at2 += dur
    return sents, cues


def ts(t, sep=",", hours=True, cs=False):
    ms = int(round(max(0.0, t) * 1000))
    if cs:
        c = int(round(max(0.0, t) * 100))
        return "%d:%02d:%02d.%02d" % (c // 360000, c // 6000 % 60, c // 100 % 60, c % 100)
    if hours:
        return "%02d:%02d:%02d%s%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, sep, ms % 1000)
    return "%02d:%02d.%03d" % (ms // 60000, ms // 1000 % 60, ms % 1000)


ASS_HEAD = """[Script Info]
; tts-polyphone 測試素材（自寫）
Title: fixture
ScriptType: %s
WrapStyle: 0
PlayResX: 1280
PlayResY: 720

[%s]
%s

[Events]
Format: %s
"""
ASS_STYLE = ("V4+ Styles", "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
             "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
             "Style: ZH,Noto Sans TC,48,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,10,10,30,1\n"
             "Style: EN,Arial,30,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,10,10,90,1\n"
             "Style: Sign,Noto Sans TC,60,&H0000FFFF,&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,2,1,8,10,10,30,1")


def write_subs(base, cues, fmts, duration):
    for fmt in fmts:
        L = []
        if fmt == "srt":
            for k, c in enumerate(cues, 1):
                L += [str(k), "%s --> %s" % (ts(c["start"]), ts(c["end"])), c["text"], ""]
        elif fmt == "vtt":
            L = ["WEBVTT", ""]
            for k, c in enumerate(cues, 1):
                L += ["%s --> %s" % (ts(c["start"], ".", False), ts(c["end"], ".", False)), c["text"], ""]
        elif fmt == "sbv":
            for c in cues:
                L += ["%s,%s" % (ts(c["start"], ".")[1:], ts(c["end"], ".")[1:]), c["text"], ""]
        elif fmt == "lrc":
            L = ["[ti:fixture]", "[by:tts-polyphone]"]
            prev_end = None
            for c in cues:
                if prev_end is not None and c["start"] - prev_end > 0.3:
                    L.append("[%s]" % ts(prev_end, ".", False)[:-1])
                L.append("[%s]%s" % (ts(c["start"], ".", False)[:-1], c["text"]))
                prev_end = c["end"]
            L.append("[%s]" % ts(prev_end, ".", False)[:-1])
        elif fmt in ("ass", "ssa"):
            if fmt == "ass":
                head = ASS_HEAD % ("v4.00+", ASS_STYLE[0], ASS_STYLE[1].split("\n", 1)[0] + "\nStyle: Default,Noto Sans TC,48,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,10,10,30,1",
                                   "Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text")
                L = head.rstrip("\n").split("\n")
                for c in cues:
                    L.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (ts(c["start"], cs=True), ts(c["end"], cs=True), c["text"]))
            else:
                head = ASS_HEAD % ("v4.00", "V4 Styles", "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, TertiaryColour, BackColour, Bold, Italic, "
                                   "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, AlphaLevel, Encoding\nStyle: Default,Arial,40,16777215,65535,65535,0,0,0,1,2,0,2,30,30,10,0,136",
                                   "Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text")
                L = head.rstrip("\n").split("\n")
                for c in cues:
                    L.append("Dialogue: Marked=0,%s,%s,Default,,0000,0000,0000,,%s" % (ts(c["start"], cs=True), ts(c["end"], cs=True), c["text"]))
        with open(base + "." + fmt, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(L) + "\n")


def write_bilingual(path, cues, sents):
    """雙語 ASS：每條中文（ZH，加一層描邊疊層的重複行）、每句一條英文（EN，事件順序打亂），另有畫面標題 Sign（中文、不是旁白）"""
    L = (ASS_HEAD % ("v4.00+", ASS_STYLE[0], ASS_STYLE[1], "Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text")).rstrip("\n").split("\n")
    ev = []
    for c in cues:
        ev.append("Dialogue: 0,%s,%s,ZH,,0,0,0,,%s" % (ts(c["start"], cs=True), ts(c["end"], cs=True), c["text"]))
        ev.append("Dialogue: 1,%s,%s,ZH,,0,0,0,,{\\bord6\\3c&H000000&}%s" % (ts(c["start"], cs=True), ts(c["end"], cs=True), c["text"]))
    for s, en in zip(sents, EN):
        ev.append("Dialogue: 0,%s,%s,EN,,0,0,0,,%s" % (ts(s["start"], cs=True), ts(s["end"], cs=True), en))
    ev.append("Dialogue: 0,%s,%s,Sign,,0,0,0,,{\\an8}第一部分：設定" % (ts(0.0, cs=True), ts(3.0, cs=True)))
    ev = ev[1::2] + ev[0::2]  # 事件不照時間排
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L + ev) + "\n")


def make_mp4(path, wav, duration, split, extra_af="", moving=False):
    """兩張畫面（split 秒換第二張）＋音軌；moving＝畫面用 testsrc2（每格都不同、有影格計數：驗「延長處是前一格的複本」用）"""
    af = (extra_af + "," if extra_af else "") + "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=%d" % SR_OUT
    src = ("testsrc2=s=1280x720:r=30:d=%.3f", "testsrc2=s=1280x720:r=30:d=%.3f,hue=h=120") if moving else \
        ("color=c=0x1f3a5f:s=1280x720:r=30:d=%.3f", "color=c=0x24553a:s=1280x720:r=30:d=%.3f")
    ffmpeg("-f", "lavfi", "-i", src[0] % split,
           "-f", "lavfi", "-i", src[1] % (duration - split + 0.5),
           "-i", wav, "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a]%s[a]" % af,
           "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "112k", "-ac", "1", "-ar", str(SR_OUT), "-shortest", "-map_metadata", "-1", path)


def make_variant_e(out, tmp):
    """變體 (e)：三段（各段語速不同、先切掉 edge-tts 的頭尾靜音）、段間 E_GAPS 秒、兩張會動的畫面 → fx-e.mp4、fx-e.srt／.vtt、truth 的一項"""
    async def go():
        return [await synth(p, "zh-TW-HsiaoChenNeural", r) for p, r in zip(E_PARAS, E_RATES)]
    res = asyncio.run(go())
    track, starts, cuts = array.array("h", [0] * int(E_LEAD * SR_OUT)), [], []
    for k, (mp3, _) in enumerate(res):
        a = pcm(mp3, tmp)
        t0, t1 = audible(a, 0.0, len(a) / SR_OUT)
        i0, i1 = max(0, int((t0 - 0.02) * SR_OUT)), min(len(a), int((t1 + 0.02) * SR_OUT))
        starts.append(len(track) / SR_OUT - i0 / SR_OUT)  # 字級時間戳的 0 點（切掉的頭也算進去）
        cuts.append(round(i0 / SR_OUT, 3))
        track.extend(a[i0:i1])
        track.extend([0] * int((E_GAPS[k] if k < len(E_GAPS) else E_TAIL) * SR_OUT))
    wav = os.path.join(tmp, "e.wav")
    write_wav(wav, track)
    dur = len(track) / SR_OUT
    sents, cues = truth_for(E_PARAS, E_PARAS, [w for _, w in res], starts)
    add_onsets(sents, track)
    para_end = [max(s["end"] for s in sents if s["para"] == k) for k in range(len(E_PARAS))]
    para_start = [min(s["start"] for s in sents if s["para"] == k) for k in range(len(E_PARAS))]
    split = round((para_end[0] + para_start[1]) / 2, 3)  # 第二張畫面從第 1、2 段之間開始
    make_mp4(os.path.join(out, "fx-e.mp4"), wav, dur, split, moving=True)
    write_subs(os.path.join(out, "fx-e"), cues, ("srt", "vtt"), dur)
    return {"voice": "zh-TW-HsiaoChenNeural", "rate": "／".join(E_RATES), "rates": list(E_RATES), "text": "original", "paragraphs": E_PARAS,
            "gaps": list(E_GAPS), "lead": E_LEAD, "tail": E_TAIL, "cut": cuts, "picture_split": split,
            "duration": round(dur, 3), "sentences": sents, "cues": cues, "subs_shift": 0.0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="", help="只產生這個變體（目前只支援 e）；其他素材與 truth.json 的其他項目不動")
    ap.add_argument("--bg-amplitude", type=float, default=0.02, help="變體 (c) 粉紅雜訊振幅（預設 %(default)s）")
    ap.add_argument("--voice-b", default="zh-TW-YunJheNeural", help="變體 (b) 的聲音（預設 %(default)s）")
    ap.add_argument("--allow-missing-b", action="store_true", help="變體 (b) 合成失敗時照樣產其他素材（服務端暫時不給這個聲音時）")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="fx-", dir=a.out)
    if a.only:
        if a.only != "e":
            raise SystemExit("--only 目前只支援 e")
        try:
            tp = os.path.join(a.out, "truth.json")
            truth = json.load(open(tp, encoding="utf-8")) if os.path.isfile(tp) else {"paragraphs": PARAGRAPHS, "variants": {}}
            truth["variants"]["fx-e"] = make_variant_e(a.out, tmp)
            with open(tp, "w", encoding="utf-8") as f:
                json.dump(truth, f, ensure_ascii=False, indent=1)
            print("OK 變體 (e) %s" % os.path.join(a.out, "fx-e.mp4"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return 0
    try:
        subs = [apply_lexicon(p, tmp) for p in PARAGRAPHS]
        lex_paras, lex_hits = [s[0] for s in subs], [s[1] for s in subs]

        async def all_synth():
            jobs = {}
            for name, voice, rate, paras in (("base", "zh-TW-HsiaoChenNeural", "+0%", PARAGRAPHS), ("lex", "zh-TW-HsiaoChenNeural", "+0%", lex_paras),
                                             ("rate10", "zh-TW-HsiaoChenNeural", "+10%", PARAGRAPHS), ("yunjhe", a.voice_b, "+0%", PARAGRAPHS)):
                try:
                    res = []
                    for p in paras:  # 一段一段送（同時送太多會被服務端拒絕）
                        res.append(await synth(p, voice, rate, tries=8 if name == "yunjhe" else 4))
                    jobs[name] = (voice, rate, paras, res)
                except RuntimeError as e:
                    if name != "yunjhe" or not a.allow_missing_b:
                        raise SystemExit(str(e))
                    print("WARN 變體 (b) 沒有產生：%s" % e, file=sys.stderr)
            return jobs
        jobs = asyncio.run(all_synth())
        truth = {"paragraphs": PARAGRAPHS, "lexicon_text": lex_paras, "lexicon_hits": lex_hits, "lead": LEAD, "gap": GAP, "tail": TAIL, "variants": {}}
        wavs = {}
        for name, (voice, rate, paras, res) in jobs.items():
            track, starts = build_track([pcm(mp3, tmp) for mp3, _ in res], tmp)
            wav = os.path.join(tmp, name + ".wav")
            write_wav(wav, track)
            dur = len(track) / SR_OUT
            sents, cues = truth_for(PARAGRAPHS, paras, [w for _, w in res], starts)
            add_onsets(sents, track)
            wavs[name] = (wav, dur, starts, sents, cues)
            truth["variants"]["fx-" + name] = {"voice": voice, "rate": rate, "text": "lexicon" if name == "lex" else "original",
                                               "duration": round(dur, 3), "sentences": sents, "cues": cues, "subs_shift": 0.0}
        for name, (wav, dur, starts, sents, cues) in wavs.items():
            split = starts[1] - GAP / 2
            make_mp4(os.path.join(a.out, "fx-%s.mp4" % name), wav, dur, split)
            write_subs(os.path.join(a.out, "fx-" + name), cues, ("srt", "vtt", "ass", "ssa", "sbv", "lrc") if name == "base" else ("srt",), dur)
        wav, dur, starts, sents, cues = wavs["base"]
        split = starts[1] - GAP / 2
        # (c) 背景聲
        bg_wav = os.path.join(tmp, "bg.wav")
        ffmpeg("-i", wav, "-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=%g:seed=7:sample_rate=%d" % (a.bg_amplitude, SR_OUT),
               "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=first:normalize=0[a]", "-map", "[a]", "-ac", "1", "-c:a", "pcm_s16le", bg_wav)
        make_mp4(os.path.join(a.out, "fx-bg.mp4"), bg_wav, dur, split)
        write_subs(os.path.join(a.out, "fx-bg"), cues, ("srt",), dur)
        truth["variants"]["fx-bg"] = dict(truth["variants"]["fx-base"], background={"color": "pink", "amplitude": a.bg_amplitude})
        # (d) 字幕時間偏 ±300 ms（同一支影片）
        for nm, sh in (("dplus", 0.3), ("dminus", -0.3)):
            shutil.copyfile(os.path.join(a.out, "fx-base.mp4"), os.path.join(a.out, "fx-%s.mp4" % nm))
            write_subs(os.path.join(a.out, "fx-" + nm), [dict(c, start=round(c["start"] + sh, 3), end=round(c["end"] + sh, 3)) for c in cues], ("srt",), dur)
            truth["variants"]["fx-" + nm] = dict(truth["variants"]["fx-base"], subs_shift=sh)
        # 比對不到的聲音：fx-base 的聲音升調 ×1.15（音色變了、時間不變；不是任何 edge-tts 聲音）
        make_mp4(os.path.join(a.out, "fx-unknown.mp4"), wav, dur, split, extra_af="asetrate=%d,aresample=%d,atempo=%.6f" % (int(SR_OUT * 1.15), SR_OUT, 1 / 1.15))
        write_subs(os.path.join(a.out, "fx-unknown"), cues, ("srt",), dur)
        truth["variants"]["fx-unknown"] = dict(truth["variants"]["fx-base"], voice="unknown（HsiaoChen 升調 ×1.15）")
        # 只有音檔
        ffmpeg("-i", wav, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=%d" % SR_OUT, "-c:a", "aac", "-b:a", "112k", "-ac", "1", "-map_metadata", "-1",
               os.path.join(a.out, "fx-audio.m4a"))
        shutil.copyfile(os.path.join(a.out, "fx-base.srt"), os.path.join(a.out, "fx-audio.srt"))
        truth["variants"]["fx-audio"] = dict(truth["variants"]["fx-base"], audio_only=True)
        # 雙語 ASS
        shutil.copyfile(os.path.join(a.out, "fx-base.mp4"), os.path.join(a.out, "fx-bi.mp4"))
        write_bilingual(os.path.join(a.out, "fx-bi.ass"), cues, sents)
        truth["variants"]["fx-bi"] = dict(truth["variants"]["fx-base"], bilingual=True)
        truth["variants"]["fx-e"] = make_variant_e(a.out, tmp)
        with open(os.path.join(a.out, "truth.json"), "w", encoding="utf-8") as f:
            json.dump(truth, f, ensure_ascii=False, indent=1)
        print("OK 素材 %s：%d 支影片／音檔（%s）" % (a.out, len([f for f in os.listdir(a.out) if f.endswith((".mp4", ".m4a", ".mp3"))]),
                                            "、".join(sorted(truth["variants"]))))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
