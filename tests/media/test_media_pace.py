#!/usr/bin/env python3
"""tts-polyphone 1.2.1：media voice／media verify 遇到 edge-tts 合成失敗時的行為（不連網：假的 edge_tts 模組）

假 edge_tts 的音訊來自一次真實執行留下的快取（--source：make_long_fixture.py 的影片跑過 media import → detect → media voice → media verify 的
「媒體所在資料夾」，裡面有 .tts-polyphone/media/<檔名>/ 與 .tts-polyphone/cache/）：同聲音、同語速、同文字就回那份音訊與字級時間戳，
其他一律 NoAudioReceived。另外可以設定：含某些字串的文字一律失敗、全部失敗、第 N 個請求以後全部失敗、某些聲音的非預設語速一律失敗。

  uv run --no-project --python 3.12 --with numpy --with librosa \\
      python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_pace.py --source <媒體所在資料夾> --tmp <暫存目錄> [--skill <版本目錄>]

測試裡 polyphone.py 用 `python -X utf8 -B`（不加 -I）執行，讓 PYTHONPATH 上的假 edge_tts 蓋過真的。
  A 部分句子的參考音永遠合成不到（對照句正常）→ 不停下；那些句子列試聽、media_note「參考音合成失敗」、tier listen、不是 L1；其他句子照常 L1；完成訊息列處數
  B 連續失敗 → media verify 停下（exit 2）、寫「稍後重跑 media verify 會接著做」、不寫 verify.tsv；恢復後重跑只送沒有的、結果與一次跑完相同
  C 比對結果是聲音不給的語速（舊版留下 YunJhe +6% 這種）→ 全部列試聽、標「參考音合成失敗」、提示重跑 media voice；不會空送上百句
  D media voice：比對到的聲音不給非預設語速 → 改用 +0% 再判（rate_unsupported 有記錄），不會整個候選消失
"""
import argparse, glob, hashlib, json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.1")
RESULTS = []

FAKE = r'''
"""假 edge_tts（測試用）：音訊來自 FAKE_EDGE_SOURCE 的快取；設定在 FAKE_EDGE_CONFIG（JSON）；每個請求記一行到 FAKE_EDGE_LOG"""
import asyncio, hashlib, json, os


class NoAudioReceived(Exception):
    pass


class exceptions:
    NoAudioReceived = NoAudioReceived


def _key(voice, rate, text):
    s = "%s\n%s" % (voice, text) if rate == "+0%" else "%s\n%s\n%s" % (voice, rate, text)
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def _cfg():
    p = os.environ.get("FAKE_EDGE_CONFIG", "")
    return json.load(open(p, encoding="utf-8")) if p and os.path.exists(p) else {}


def _count():
    log = os.environ["FAKE_EDGE_LOG"]
    return sum(1 for _ in open(log, encoding="utf-8")) if os.path.exists(log) else 0


class Communicate:
    def __init__(self, text, voice, rate="+0%", boundary="WordBoundary", receive_timeout=60, **kw):
        self.text, self.voice, self.rate = text, voice, rate

    async def stream(self):
        c = _cfg()
        n = _count() + 1
        with open(os.environ["FAKE_EDGE_LOG"], "a", encoding="utf-8") as f:
            f.write(json.dumps([self.voice, self.rate, self.text], ensure_ascii=False) + "\n")
        await asyncio.sleep(0.001)
        bad = (c.get("fail_all") or (c.get("fail_after") is not None and n > c["fail_after"])
               or any(x in self.text for x in c.get("fail_texts", []))
               or (self.voice in c.get("unsupported", []) and self.rate != "+0%"))
        src = os.environ["FAKE_EDGE_SOURCE"]
        k = _key(self.voice, self.rate, self.text)
        mp3, js = os.path.join(src, k + ".mp3"), os.path.join(src, k + ".json")
        if not bad and self.text == "測試一下。":   # skill 連續失敗時送的對照句：服務正常時有音訊
            yield {"type": "audio", "data": b"ID3control"}
            return
        if bad or not (os.path.exists(mp3) and os.path.exists(js)):
            raise NoAudioReceived("No audio was received. Please verify that your parameters are correct.")
        yield {"type": "audio", "data": open(mp3, "rb").read()}
        for o, d, t in json.load(open(js, encoding="utf-8"))["words"]:
            yield {"type": "WordBoundary", "offset": int(round(o * 1e7)), "duration": int(round(d * 1e7)), "text": t}
'''


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


class Env:
    def __init__(self, skill, tmp, source, name):
        self.skill, self.dir = skill, os.path.join(tmp, name)
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        src_media = glob.glob(os.path.join(source, ".tts-polyphone", "media", "*", "media.json"))
        if not src_media:
            raise SystemExit("--source 裡找不到 .tts-polyphone/media/*/media.json")
        self.stem = os.path.basename(os.path.dirname(src_media[0]))
        self.v = os.path.join(self.dir, "v")
        os.makedirs(self.v)
        mj = json.load(open(src_media[0], encoding="utf-8"))
        for f in (mj["media"]["name"], mj["subs"]["name"]):
            shutil.copy2(os.path.join(source, f), self.v)
        shutil.copytree(os.path.join(source, ".tts-polyphone", "media"), os.path.join(self.v, ".tts-polyphone", "media"))
        self.media_dir = os.path.join(self.v, ".tts-polyphone", "media", self.stem)
        # media.json 的路徑改指複製過來的影片（sha256 相同）
        mj["media"]["path"] = os.path.join(self.v, mj["media"]["name"])
        json.dump(mj, open(os.path.join(self.media_dir, "media.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        for p in glob.glob(os.path.join(self.media_dir, "report", "verify*")) + [os.path.join(self.media_dir, "report", "clips")]:
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
        self.src_cache = os.path.join(source, ".tts-polyphone", "cache")
        self.fake = os.path.join(self.dir, "fake")
        os.makedirs(os.path.join(self.fake, "edge_tts"))
        open(os.path.join(self.fake, "edge_tts", "__init__.py"), "w", encoding="utf-8").write(FAKE)
        self.cfg, self.log = os.path.join(self.dir, "fake.json"), os.path.join(self.dir, "requests.log")
        self.home = os.path.join(self.dir, "home")
        os.makedirs(self.home)

    def config(self, **c):
        json.dump(c, open(self.cfg, "w", encoding="utf-8"))
        if os.path.exists(self.log):
            os.remove(self.log)

    def requests(self):
        return [json.loads(x) for x in open(self.log, encoding="utf-8")] if os.path.exists(self.log) else []

    def meta(self):
        return json.load(open(os.path.join(self.media_dir, "media.json"), encoding="utf-8"))

    def set_voice(self, voice, rate):
        mj = self.meta()
        mj["voice"] = dict(mj.get("voice") or {}, voice=voice, rate=rate, passed=True)
        json.dump(mj, open(os.path.join(self.media_dir, "media.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def run(self, *args, env=None):
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home, PYTHONPATH=self.fake, FAKE_EDGE_SOURCE=self.src_cache,
                 FAKE_EDGE_CONFIG=self.cfg, FAKE_EDGE_LOG=self.log, TTS_POLYPHONE_EDGE_GAP="0")
        e.update(env or {})
        p = subprocess.run([sys.executable, "-X", "utf8", "-B", os.path.join(self.skill, "scripts", "polyphone.py")] + list(args),
                           capture_output=True, env=e)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")

    def verify(self, *extra, env=None):
        return self.run("media", "verify", os.path.join(self.v, self.meta()["media"]["name"]), "--no-report", *extra, env=env)

    def rows(self):
        p = os.path.join(self.media_dir, "report", "verify.tsv")
        if not os.path.exists(p):
            return None
        lines = open(p, encoding="utf-8").read().splitlines()
        head = lines[0].split("\t")
        return [dict(zip(head, ln.split("\t"))) for ln in lines[1:] if ln]


def sent_spans(env):
    p = os.path.join(env.media_dir, env.stem + ".sentences.tsv")
    lines = open(p, encoding="utf-8").read().splitlines()
    head = lines[0].split("\t")
    return {int(r["sent"]): (int(r["char_from"]), int(r["char_to"])) for r in (dict(zip(head, ln.split("\t"))) for ln in lines[1:])}


def para_of(env):
    """句子 → 第幾段（同 media.py 的 chunk_groups：句間停頓 ≥ max(1.2 秒, 1.6×中位數) 處切開）"""
    import statistics
    p = os.path.join(env.media_dir, env.stem + ".sentences.tsv")
    lines = open(p, encoding="utf-8").read().splitlines()
    head = lines[0].split("\t")
    rs = sorted((dict(zip(head, ln.split("\t"))) for ln in lines[1:]), key=lambda r: int(r["sent"]))
    gaps = [float(b["start"]) - float(a["end"]) for a, b in zip(rs, rs[1:])]
    g = max(1.2, 1.6 * statistics.median(gaps)) if gaps else 0
    out, k = {int(rs[0]["sent"]): 0}, 0
    for r, gap in zip(rs[1:], gaps):
        k += gap >= g
        out[int(r["sent"])] = k
    return out


def sentence_texts(env):
    p = os.path.join(env.media_dir, env.stem + ".sentences.tsv")
    lines = open(p, encoding="utf-8").read().splitlines()
    head = lines[0].split("\t")
    txt = open(os.path.join(env.media_dir, env.stem + ".txt"), encoding="utf-8").read()
    out = {}
    for ln in lines[1:]:
        r = dict(zip(head, ln.split("\t")))
        out[int(r["sent"])] = txt[int(r["char_from"]):int(r["char_to"])]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--only", default="ABCD", help="只跑這些情境（例 A；參考那一次一定會跑）")
    a = ap.parse_args()
    skill, tmp, source = os.path.abspath(a.skill), os.path.abspath(a.tmp), os.path.abspath(a.source)
    os.makedirs(tmp, exist_ok=True)

    # 參考：全部成功的一次（同一份來源快取）
    E0 = Env(skill, tmp, source, "ok")
    voice = E0.meta()["voice"]
    E0.config()
    rc, out, err = E0.verify()
    base = E0.rows() or []
    nreq0 = len(E0.requests())
    l1 = [r for r in base if r["level"] == "L1"]
    rec("參考：假 edge-tts 全部成功 → exit 0、有 L1（%s %s）" % (voice.get("voice"), voice.get("rate")), rc == 0 and l1, (rc, len(l1), err[-300:]))
    rec("配速：完成時印速度與預估剩餘時間", "每分鐘" in err and "剩約" in err)

    if "A" in a.only:
        # A：兩句的參考音永遠合成不到
        sents = sentence_texts(E0)
        l1_sents = sorted({int(r["sent"]) for r in l1})
        bad = l1_sents[1:3] if len(l1_sents) >= 3 else l1_sents[:1]
        EA = Env(skill, tmp, source, "a-some-fail")
        # 替換稿（media verify 也會用替換稿合成比對單位）：用 skill 的 apply 產生，取同一句
        st_ = os.path.join(EA.dir, "sub.txt")
        EA.run("apply", "--mode", "substitute", os.path.join(EA.media_dir, EA.stem + ".txt"), st_)
        subtext = open(st_, encoding="utf-8").read() if os.path.exists(st_) else ""
        sub = {subtext[a_:b_] for n, (a_, b_) in sent_spans(EA).items() if n in bad} if subtext else set()
        EA.config(fail_texts=sorted({sents[n] for n in bad} | sub))
        rc, out, err = EA.verify()
        ra = EA.rows() or []
        badrows = [r for r in ra if int(r["sent"]) in bad]
        okrows = [r for r in ra if int(r["sent"]) not in bad and r["level"] == "L1"]
        rec("A 部分句子合成不到參考音：exit 0", rc == 0, (rc, out[-200:], err[-300:]))
        rec("A 那些句子全部列試聽（L3、tier listen、沒有 pred）、media_note 有「參考音合成失敗」",
            badrows and all(r["level"] == "L3" and r["tier"] == "listen" and r["pred"] == "-" and "參考音合成失敗" in r["media_note"] for r in badrows),
            [(r["sent"], r["level"], r["media_note"][:30]) for r in badrows][:4])
        others = [r for r in ra if int(r["sent"]) not in bad]
        n_base = len([r for r in l1 if int(r["sent"]) not in bad])
        sf_other = [r for r in others if "參考音合成失敗" in r["media_note"]]
        seg = para_of(EA)
        # 同一段的句子：整段單位含失敗句、合成不到 → 改用單句單位；替身的音訊來源（真實執行的快取）沒有那些單句參考音，也會列「參考音合成失敗」
        rec("A 其他句子：標「參考音合成失敗」的只有和失敗句同一段的句子；L1 照常（至少全部成功時的九成）",
            all(seg.get(int(r["sent"])) in {seg.get(n) for n in bad} for r in sf_other) and len(okrows) >= 0.9 * n_base,
            (len(okrows), n_base, sorted({int(r["sent"]) for r in sf_other})))
        rec("A 完成訊息列「參考音合成失敗 N 處」", "參考音合成失敗" in out, out[-200:])

    if "B" in a.only:
        # B：中途被擋 → 停下；恢復後重跑只補沒有的
        EB = Env(skill, tmp, source, "b-blocked")
        half = max(10, nreq0 // 3)
        EB.config(fail_after=half)
        rc, out, err = EB.verify("--edge-stop", "3")
        n1 = len(EB.requests())
        rec("B 中途連續失敗：media verify 停下（exit 2）、寫「稍後重跑 media verify 會接著做」、沒有寫出 verify.tsv",
            rc == 2 and "稍後重跑 media verify 會接著做" in out and EB.rows() is None, (rc, out[-300:]))
        rec("B 停下時沒有把剩下的都送完（%d 次請求；全部要 %d 次）" % (n1, nreq0), n1 < nreq0 * 0.8, n1)
        EB.config()
        rc, out, err = EB.verify()
        n2 = len(EB.requests())
        rb = EB.rows() or []
        rec("B 恢復後重跑：exit 0、只送沒有的（第二次 %d 次，第一次成功 %d 次，合計 = 一次跑完的 %d 次）" % (n2, half, nreq0),
            rc == 0 and n2 + half == nreq0, (rc, n2, half, nreq0))
        rec("B 重跑的結果與一次跑完相同", [(r["sent"], r["pos"], r["level"], r["pred"], r["tier"]) for r in rb]
            == [(r["sent"], r["pos"], r["level"], r["pred"], r["tier"]) for r in base])

    if "C" in a.only:
        # C：比對結果是聲音不給的語速
        EC = Env(skill, tmp, source, "c-unsupported")
        EC.set_voice("zh-TW-YunJheNeural", "+6%")
        EC.config(unsupported=["zh-TW-YunJheNeural"])
        rc, out, err = EC.verify()
        rcr = EC.rows() or []
        nreq = len(EC.requests())
        rec("C 聲音不給這個語速：exit 0、全部列試聽、標「參考音合成失敗」、提示重跑 media voice",
            rc == 0 and rcr and all(r["level"] == "L3" and "參考音合成失敗" in r["media_note"] for r in rcr) and "重跑 media voice" in err,
            (rc, len(rcr), err[-300:]))
        rec("C 沒有空送上百句（%d 次請求）" % nreq, nreq <= 2 * 4 + 2, nreq)

    if "D" in a.only:
        # D：media voice 比對到的聲音不給非預設語速 → 改用 +0% 再判
        ED = Env(skill, tmp, source, "d-voice")
        ED.config(unsupported=[voice.get("voice")])
        rc, out, err = ED.run("media", "voice", os.path.join(ED.v, ED.meta()["media"]["name"]))
        mv = ED.meta().get("voice") or {}
        cand = (mv.get("candidates") or {}).get(voice.get("voice")) or {}
        rec("D media voice：%s 的非預設語速不給 → 這個候選改用 +0%% 判、記 rate_unsupported（不會整個消失）" % voice.get("voice"),
            rc == 0 and cand.get("rate") == "+0%" and cand.get("rate_unsupported") and voice.get("voice") not in (mv.get("failed") or {}),
            (rc, cand.get("rate"), cand.get("rate_unsupported"), out[-300:]))
        rec("D 結果的語速不是被拒的那個（L1 用得到的語速）", mv.get("rate") in (None, "+0%") or mv.get("voice") != voice.get("voice"), (mv.get("voice"), mv.get("rate")))

    n_ok = sum(ok for _, ok in RESULTS)
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if n_ok == len(RESULTS) else "FAIL", len(RESULTS), len(RESULTS) - n_ok))
    return 0 if n_ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
