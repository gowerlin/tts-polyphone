#!/usr/bin/env python3
"""speed-check.py —— 抓 edge-tts 偶發的音訊截短（edge-tts 會回傳被截短的音訊而且 exit 0）

三項檢查（門檻常數都在下面一處，也可用環境變數改）：
  語速     去空白字數 ÷ 音訊秒數，超出 SPEED_MIN～SPEED_MAX
  涵蓋率   字幕文字對原文的涵蓋率（兩邊都去標點空白、英文轉小寫）< SRT_COVER_MIN
  時間軸   字幕最後一個結束時間戳 > 音訊秒數 ＋ SRT_END_SLACK，或 音訊秒數 < 字幕末時間戳 × SRT_END_RATIO
  沒有字幕的引擎略過後兩項並印「略過」。

用法：
  python -X utf8 -I -B speed-check.py page <稿件.txt> <秒數> [<字幕.srt>]
      單份：印 `OK <語速> <字數> <秒數> <srt 欄>` 或 `BAD … <原因；原因>`；正常 exit 0、異常 exit 1
  python -X utf8 -I -B speed-check.py tsv <稿件目錄> <durations.tsv>
      整批：逐列（name<TAB>秒數）對 <稿件目錄>/<name>.txt 與 durations.tsv 同目錄的 <name>.srt 檢查。
      第一行 `STAT <份數> <最高> <其名> <最低> <其名>`（語速），第二行 `SRT <份數> <最低涵蓋率> <其名> <最大時間軸差> <其名>`；
      之後每個異常一行 `BAD <name> …`；全部正常 exit 0、有異常 exit 1
  exit 2：用法錯誤或讀不到檔

門檻的校準條件：edge-tts zh-TW-HsiaoChenNeural、語速 +0%，約 800 份中文旁白（每份 50～800 字）實測正常語速 4.5～7.8 字／秒，
  上下各留約 1 字／秒取 4.0～9.0。語速 7.8 的稿件截掉約 14% 以上、5.5 的截掉約 39% 以上會超過 9.0；
  「截掉約 40%」但字幕完整的型（字幕末時間戳遠大於音訊長度）由時間軸項抓。正常稿件字幕涵蓋率都是 1.000、
  時間軸差（字幕末 − 音訊）在 −0.07～0 秒。字幕只少最後 ≤ 2% 的字、音訊也只少同樣一段時抓不到。
  換聲音、換語速（rate）或換語言要重新量正常範圍再調門檻（TTS_SPEED_MAX／TTS_SPEED_MIN 等環境變數）。
  下限只看 ≥ SPEED_MIN_CHARS 字的稿件：極短句的頭尾留白占比大，會誤判。
"""
import difflib, os, re, sys, unicodedata


def env_f(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


SPEED_MAX = env_f("TTS_SPEED_MAX", 9.0)          # 字／秒，高於此＝音訊被截短
SPEED_MIN = env_f("TTS_SPEED_MIN", 4.0)          # 字／秒，低於此＝音訊異常拉長（只看 ≥ SPEED_MIN_CHARS 字）
SPEED_MIN_CHARS = int(env_f("TTS_SPEED_MIN_CHARS", 40))
SRT_COVER_MIN = env_f("TTS_SRT_COVER_MIN", 0.98)  # 字幕文字涵蓋率低於此＝字幕（連同音訊）被截短
SRT_END_SLACK = env_f("TTS_SRT_END_SLACK", 0.5)   # 秒；字幕末時間戳超過音訊長度＋此值＝音訊被截短
SRT_END_RATIO = env_f("TTS_SRT_END_RATIO", 0.9)   # 音訊長度不到字幕末時間戳 × 此值＝音訊被截短（短稿用）
SRT_TIME = re.compile(r"(?:(\d+):)?(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(?:(\d+):)?(\d\d):(\d\d)[,.](\d{3})")


def chars(path):
    return len(re.sub(r"\s", "", open(path, encoding="utf-8").read()))


def judge(c, sec):
    """回傳 (語速, 原因)；原因為空字串＝正常"""
    if sec <= 0:
        return float("inf"), "音訊長度 0"
    r = c / sec
    if r > SPEED_MAX:
        return r, "> %.1f 字／秒（音訊被截短？）" % SPEED_MAX
    if r < SPEED_MIN and c >= SPEED_MIN_CHARS:
        return r, "< %.1f 字／秒（音訊異常拉長？）" % SPEED_MIN
    return r, ""


def norm(t):
    """去標點、空白與符號，英文轉小寫：只留字母與數字（Unicode 類別 L*、N*）"""
    return "".join(ch for ch in t.lower() if unicodedata.category(ch)[0] in "LN")


def read_srt(path):
    """回傳 (字幕文字, 最後一個結束時間戳秒數)；srt 與 vtt 都可"""
    text, end, cue = [], 0.0, False
    for ln in open(path, encoding="utf-8-sig"):
        ln = ln.strip()
        m = SRT_TIME.search(ln)
        if m:
            g = m.groups()[4:]
            h = int(g[0] or 0)
            mi, se, ms = (int(x) for x in g[1:])
            end, cue = max(end, h * 3600 + mi * 60 + se + ms / 1000), True
        elif not ln:
            cue = False
        elif cue:
            text.append(ln)
    return "".join(text), end


def cover(txt_path, srt_text):
    """字幕文字對原文的涵蓋率＝依序對得上的字數 ÷ 原文字數（都先 norm）"""
    t, s = norm(open(txt_path, encoding="utf-8").read()), norm(srt_text)
    if not t:
        return 1.0
    sm = difflib.SequenceMatcher(None, t, s, autojunk=False)
    return sum(b.size for b in sm.get_matching_blocks()) / len(t)


def judge_srt(txt_path, srt_path, sec):
    """回傳 (涵蓋率, 字幕末時間戳, 原因)；原因為空字串＝正常"""
    srt_text, end = read_srt(srt_path)
    c = cover(txt_path, srt_text)
    why = []
    if c < SRT_COVER_MIN:
        why.append("字幕涵蓋率 %.3f < %.2f（字幕連同音訊被截短？）" % (c, SRT_COVER_MIN))
    if end > sec + SRT_END_SLACK:
        why.append("字幕末 %.2f s > 音訊 %.2f s ＋ %.1f（音訊被截短？）" % (end, sec, SRT_END_SLACK))
    elif sec < end * SRT_END_RATIO:
        why.append("音訊 %.2f s < 字幕末 %.2f s × %.1f（音訊被截短？）" % (sec, end, SRT_END_RATIO))
    return c, end, "；".join(why)


def fmt(r):
    return "inf" if r == float("inf") else "%.2f" % r


def main(argv):
    if len(argv) in (3, 4) and argv[0] == "page":
        try:
            c, sec = chars(argv[1]), float(argv[2])
        except (OSError, ValueError) as e:
            print("ERR %s" % e); return 2
        r, why = judge(c, sec)
        whys = [why] if why else []
        if len(argv) == 4:
            try:
                cv, end, why = judge_srt(argv[1], argv[3], sec)
                col = "srt 涵蓋 %.3f 末 %.3fs" % (cv, end)
                if why:
                    whys.append(why)
            except (OSError, UnicodeDecodeError) as e:
                col = "srt 讀不到"; whys.append(str(e))
        else:
            col = "srt 略過"
        print("%s %s %d %.3f %s%s" % ("BAD" if whys else "OK", fmt(r), c, sec, col, " " + "；".join(whys) if whys else ""))
        return 1 if whys else 0
    if len(argv) == 3 and argv[0] == "tsv":
        text_dir, tsv = argv[1], argv[2]
        audio_dir = os.path.dirname(os.path.abspath(tsv))
        try:
            rows = [ln.rstrip("\r\n").split("\t") for ln in open(tsv, encoding="utf-8") if ln.strip()]
        except OSError as e:
            print("ERR %s" % e); return 2
        has_srt = any(os.path.isfile(os.path.join(audio_dir, row[0] + ".srt")) for row in rows if row)
        stats, srt_stats, bad = [], [], []
        for row in rows:
            if len(row) < 2:
                bad.append("BAD %s 格式不對（應為 name<TAB>秒數）" % row[0]); continue
            name, txt = row[0], os.path.join(text_dir, row[0] + ".txt")
            if not os.path.isfile(txt):
                bad.append("BAD %s 缺 %s.txt" % (name, name)); continue
            try:
                sec = float(row[1])
            except ValueError:
                bad.append("BAD %s 秒數不是數字：%s" % (name, row[1])); continue
            c = chars(txt)
            r, why = judge(c, sec)
            stats.append((r, name))
            if why:
                bad.append("BAD %s %s 字／秒（%d 字 ÷ %.2f s）%s" % (name, fmt(r), c, sec, why))
            if not has_srt:
                continue
            srt = os.path.join(audio_dir, name + ".srt")
            if not os.path.isfile(srt):
                bad.append("BAD %s 缺 %s.srt（同目錄其他份有字幕：輸出不完整？）" % (name, name)); continue
            try:
                cv, end, why = judge_srt(txt, srt, sec)
            except (OSError, UnicodeDecodeError) as e:
                bad.append("BAD %s 讀不到 %s.srt：%s" % (name, name, e)); continue
            srt_stats.append((cv, end - sec, name))
            if why:
                bad.append("BAD %s %s" % (name, why))
        if stats:
            hi, lo = max(stats), min(stats)
            print("STAT %d %s %s %s %s" % (len(stats), fmt(hi[0]), hi[1], fmt(lo[0]), lo[1]))
        else:
            print("STAT 0 - - - -")
        if srt_stats:
            lo, gap = min(srt_stats, key=lambda x: x[0]), max(srt_stats, key=lambda x: x[1])
            print("SRT %d %.3f %s %+.3f %s" % (len(srt_stats), lo[0], lo[2], gap[1], gap[2]))
        else:
            print("SRT 0 略過" if not has_srt else "SRT 0 - - - -")
        for b in bad:
            print(b)
        return 1 if bad else 0
    print(__doc__[__doc__.index("用法："):].split("\n\n")[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
