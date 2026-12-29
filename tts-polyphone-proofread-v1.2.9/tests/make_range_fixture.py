"""讀音校正 1.2.3：播放範圍測試的自製素材（影片＋字幕、音檔＋字幕、稿件＋音檔＋字幕）。

  python -X utf8 -I -B make_range_fixture.py --skill <tts-polyphone 版本目錄> --media-fixture <make_media_fixture.py 素材目錄（已匯入、L1 檢查過）>
      --script-fixture <make_fixture.py 素材目錄> --out <輸出目錄> [--cache <verify 的合成快取>]

素材：
- 影片：把 fx-base.mp4 每一句（truth.json 的 onset／offset）剪出來，句間只留 0.40 秒靜音、段間 1.5 秒，播放時 0.4 秒的前後補白就會播進上一句／下一句。
  - fx-one：一條字幕一句（字幕時間＝句子前 0.12 秒～後 0.08 秒）；media verify L1。
  - fx-multi：一條字幕兩句；media verify L1（L1 的單句時間）。
  - fx-multi3：同 fx-multi，media verify --level L3（沒有可靠的句子時間 → 整條字幕）。
  - fx-aud.m4a：只有聲音、一條字幕兩句；L3。
- 稿件＋音檔＋字幕（script/）：make_fixture.py 素材的 p05（一條字幕一句）與 p05m（同一份音檔與稿件，字幕兩句併一條）。
L1 的合成用 --cache 的快取（同聲音同文字），通常不會再連 edge-tts；缺的才合成（走 skill 的配速層）。
truth.json：每個素材的句子（文字、字的範圍、在影片裡的開始／結束秒）與字幕條目。
"""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys

SR = 24000
VOICE, RATE = "zh-TW-HsiaoChenNeural", "+0%"
LEAD, TAILPAD = 0.12, 0.08          # 每句剪下的範圍：onset 前 0.12 秒～offset 後 0.08 秒
GAP, PGAP, HEAD, TAIL = 0.40, 1.5, 0.6, 0.8


def ff(*a):
    return [shutil.which("ffmpeg") or "ffmpeg", "-nostdin", "-v", "error", "-y"] + list(a)


def srt_time(t):
    ms = int(round(t * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def write_srt(path, cues):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for k, (a, b, t) in enumerate(cues, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (k, srt_time(a), srt_time(b), t))


def run(cmd, uv=False):
    p = subprocess.run(cmd, capture_output=True)
    out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    if p.returncode != 0:
        sys.exit("FAIL %s\n%s" % (" ".join(str(c) for c in cmd[:8]), out[-2000:]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--media-fixture", required=True)
    ap.add_argument("--script-fixture", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache", default="")
    a = ap.parse_args()
    src = a.media_fixture
    truth = json.load(open(os.path.join(src, "truth.json"), encoding="utf-8"))["variants"]["fx-base"]
    out = os.path.abspath(a.out)
    shutil.rmtree(out, ignore_errors=True)
    vdir = os.path.join(out, "video")
    os.makedirs(vdir)
    raw = subprocess.run(ff("-i", os.path.join(src, "fx-base.mp4"), "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"),
                         capture_output=True, check=True).stdout
    pcm = struct.unpack("<%dh" % (len(raw) // 2), raw)
    buf, sents, t = [0] * int(HEAD * SR), [], HEAD
    prev_para = None
    for s in truth["sentences"]:
        if prev_para is not None:
            g = PGAP if s["para"] != prev_para else GAP
            buf += [0] * int(round(g * SR)); t = len(buf) / SR
        a0, b0 = int(round((s["onset"] - LEAD) * SR)), int(round((s["offset"] + TAILPAD) * SR))
        buf += list(pcm[a0:b0])
        sents.append({"text": s["text"], "para": s["para"], "seg_start": round(t, 3), "onset": round(t + LEAD, 3),
                      "offset": round(t + LEAD + s["offset"] - s["onset"], 3), "seg_end": round(len(buf) / SR, 3)})
        t = len(buf) / SR
        prev_para = s["para"]
    buf += [0] * int(TAIL * SR)
    dur = len(buf) / SR
    wav = os.path.join(out, "tight.pcm")
    with open(wav, "wb") as f:
        f.write(struct.pack("<%dh" % len(buf), *buf))
    pcm_in = ["-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", wav]
    mp4 = os.path.join(out, "tight.mp4")
    run(ff("-f", "lavfi", "-i", "color=c=0x203040:s=320x180:r=10:d=%.3f" % dur, *pcm_in, "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "96k", "-map_metadata", "-1", "-fflags", "+bitexact", mp4))
    m4a = os.path.join(out, "tight.m4a")
    run(ff(*pcm_in, "-c:a", "aac", "-b:a", "96k", "-map_metadata", "-1", "-fflags", "+bitexact", m4a))
    os.remove(wav)
    one = [(s["seg_start"], s["seg_end"], s["text"]) for s in sents]
    pairs = [(sents[k]["seg_start"], sents[k + 1]["seg_end"], sents[k]["text"] + sents[k + 1]["text"]) for k in range(0, len(sents), 2)]
    files = {"fx-one": ("mp4", one, "auto"), "fx-multi": ("mp4", pairs, "auto"), "fx-multi3": ("mp4", pairs, "L3"), "fx-aud": ("m4a", pairs, "L3")}
    for stem, (ext, cues, _) in files.items():
        shutil.copyfile(mp4 if ext == "mp4" else m4a, os.path.join(vdir, stem + "." + ext))
        write_srt(os.path.join(vdir, stem + ".srt"), cues)
    os.remove(mp4); os.remove(m4a)
    cache = os.path.join(vdir, ".tts-polyphone", "cache")
    if a.cache:
        shutil.copytree(a.cache, cache)
    core = os.path.join(a.skill, "scripts", "polyphone.py")
    py = [sys.executable, "-X", "utf8", "-I", "-B", core]
    uv = [shutil.which("uv") or "uv", "run", "--no-project", "--python", "3.12", "--with", "edge-tts==7.3.1", "--with", "librosa", "python",
          "-X", "utf8", "-I", "-B", core]
    det = os.path.join(src, ".tts-polyphone", "media", "fx-base", "report", "detect.tsv")
    log = []
    for stem, (ext, cues, level) in files.items():
        m = os.path.join(vdir, stem + "." + ext)
        log.append(run(py + ["media", "import", m]))
        rep = os.path.join(vdir, ".tts-polyphone", "media", stem, "report")
        os.makedirs(rep, exist_ok=True)
        with open(det, encoding="utf-8", newline="") as f, open(os.path.join(rep, "detect.tsv"), "w", encoding="utf-8", newline="") as w:
            for ln in f:
                if ln.startswith("fx-base\tfx-base\t"):
                    ln = "%s\t%s\t%s" % (stem, stem, ln[len("fx-base\tfx-base\t"):])
                w.write(ln)
        if level == "auto":
            log.append(run(py + ["media", "voice", m, "--voice", VOICE, "--rate", RATE]))
            log.append(run(uv + ["media", "verify", m, "--cache", cache], uv=True))
        else:
            log.append(run(py + ["media", "verify", m, "--level", "L3"]))
    # 稿件＋音檔＋字幕：p05（一條字幕一句）＋ p05m（兩句併一條）
    sdir = os.path.join(out, "script")
    shutil.copytree(a.script_fixture, sdir)
    srt = open(os.path.join(sdir, "out", "p05.srt"), encoding="utf-8").read().strip().split("\n\n")
    pc = []
    for blk in srt:
        ln = blk.split("\n")
        x, y = ln[1].split(" --> ")
        sec = lambda s: int(s[:2]) * 3600 + int(s[3:5]) * 60 + int(s[6:8]) + int(s[9:]) / 1000  # noqa: E731
        pc.append((sec(x), sec(y), "".join(ln[2:])))
    for e in ("mp3",):
        shutil.copyfile(os.path.join(sdir, "out", "p05." + e), os.path.join(sdir, "out", "p05m." + e))
    shutil.copyfile(os.path.join(sdir, "text", "p05.txt"), os.path.join(sdir, "text", "p05m.txt"))
    merged = [(pc[k][0], pc[min(k + 1, len(pc) - 1)][1], pc[k][2] + (pc[k + 1][2] if k + 1 < len(pc) else "")) for k in range(0, len(pc), 2)]
    write_srt(os.path.join(sdir, "out", "p05m.srt"), merged)
    # verify 結果：p05m 的稿件和 p05 相同 → 複製 p05 的 verify／detect 列（page 改 p05m）
    for name in ("verify.tsv", "detect.tsv"):
        p = os.path.join(sdir, ".tts-polyphone", "report", name)
        if not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8", newline="") as f:
            lines = f.readlines()
        extra = []
        for ln in lines:
            c = ln.split("\t")
            if len(c) > 2 and c[1] == "p05":
                c[1] = "p05m"
                extra.append("\t".join(c))
        with open(p, "w", encoding="utf-8", newline="") as w:
            w.writelines(lines + extra)
    json.dump({"duration": round(dur, 3), "sentences": sents, "video": {k: {"ext": v[0], "level": v[2], "cues": v[1]} for k, v in files.items()},
               "script": {"p05": pc, "p05m": merged}, "voice": VOICE, "rate": RATE},
              open(os.path.join(out, "truth.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    news = [ln for x in log for ln in x.splitlines() if "新合成" in ln or "synth_new" in ln or ln.startswith("OK media verify")]
    print("\n".join(news))
    print("OK %s（影片 %.1f 秒、%d 句）" % (out, dur, len(sents)))


if __name__ == "__main__":
    main()
