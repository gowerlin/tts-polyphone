#!/usr/bin/env python3
"""tts-polyphone 核心單元測試（只用標準函式庫；每個測試用暫存的 TTS_POLYPHONE_HOME，不碰真實共用區）

用法：python -X utf8 -I -B TTS-Polyphone-Skill/tests/test_core.py [--skill <版本目錄>] [--tmp <暫存目錄>] [-v]
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile, unittest
import xml.dom.minidom

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def latest_skill_dir(base=os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))):
    """預設的 skill 版本目錄：tests/ 旁邊版號最高的 tts-polyphone-v<版號>/（同 tools/make_dist.py 的找法）；--skill 可另外指定"""
    def key(v):
        return tuple((0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"[.\-+]", v))
    c = [n for n in os.listdir(base) if n.startswith("tts-polyphone-v") and n[len("tts-polyphone-v"):][:1].isdigit()
         and os.path.isdir(os.path.join(base, n))]
    return os.path.join(base, max(c, key=lambda n: key(n[len("tts-polyphone-v"):]))) if c else os.path.join(base, "tts-polyphone-v1.0.0")


SKILL = latest_skill_dir()
TMP = None
COURSE_LEX = os.environ.get("TTS_POLYPHONE_COURSE_LEX", "")  # 舊 7 欄詞表的路徑；沒設或檔案不在就略過 test_legacy_7col_lexicon
VOICE = "edge-tts:zh-TW-HsiaoChenNeural"
LEX_HEAD = "原詞\t替換\t讀音\t上下文條件\t適用\tstatus\t來源\t備註\n"


def sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(dir=TMP)
        self.home = os.path.join(self.d, "home")
        self.skill = SKILL

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def run_p(self, *args, env=None, skill=None, cwd=None):
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        e.pop("AZURE_SPEECH_KEY", None)
        e.update(env or {})
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", os.path.join(skill or self.skill, "scripts", "polyphone.py")] + list(args),
                           capture_output=True, env=e, cwd=cwd or self.d)
        return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")

    def f(self, name, text):
        p = os.path.join(self.d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        return p

    def rd(self, p):
        with open(p, encoding="utf-8", newline="") as fh:
            return fh.read()


# ── 核心 ──

class TestApply(Base):
    def test_equal_length_required(self):
        lex = self.f("lex.tsv", LEX_HEAD + "行號\t杭\tㄏㄤˊ ㄏㄠˋ\t-\t*\tconfirmed-wrong\tx\tx\n")
        t = self.f("a.txt", "看行號。")
        rc, out, _ = self.run_p("--layers", "project", "--lexicon", lex, "apply", t, os.path.join(self.d, "o.txt"))
        self.assertEqual(rc, 2); self.assertIn("等長", out)

    def test_clash_exit1_no_write(self):
        t = self.f("a.txt", "看杭號與行號。")
        o = os.path.join(self.d, "o.txt")
        rc, out, _ = self.run_p("--layers", "builtin", "apply", t, o)
        self.assertEqual(rc, 1); self.assertIn("ERR 原文已含詞表的替換字詞", out); self.assertFalse(os.path.exists(o))

    def test_context_regex(self):
        t = self.f("a.txt", "第一行程式。第一行動。第一行，好。")
        o = os.path.join(self.d, "o.txt")
        rc, out, _ = self.run_p("--layers", "builtin", "apply", t, o)
        self.assertEqual(rc, 0)
        self.assertEqual(self.rd(o), "第一杭程式。第一行動。第一杭，好。")

    def test_longest_first(self):
        lex = self.f("lex.tsv", LEX_HEAD + "行\t刑\tㄒㄧㄥˊ\t-\t*\tconfirmed-wrong\tx\tx\n行號\t杭號\tㄏㄤˊ ㄏㄠˋ\t-\t*\tconfirmed-wrong\tx\tx\n")
        t = self.f("a.txt", "行號與行")
        o = os.path.join(self.d, "o.txt")
        rc, out, _ = self.run_p("--layers", "project", "--lexicon", lex, "apply", t, o)
        self.assertEqual(rc, 0); self.assertEqual(self.rd(o), "杭號與刑")
        self.assertEqual(out.splitlines(), ["0\t行號\t杭號\tㄏㄤˊ ㄏㄠˋ", "3\t行\t刑\tㄒㄧㄥˊ"])

    def test_scope_filter(self):
        t = self.f("a.txt", "看行號。")
        o = os.path.join(self.d, "o.txt")
        self.assertEqual(self.run_p("--layers", "builtin", "apply", "--engine", VOICE, t, o)[0], 0)
        self.assertEqual(self.rd(o), "看杭號。")
        self.run_p("--layers", "builtin", "apply", "--engine", "edge-tts:zh-TW-YunJheNeural", t, o)
        self.assertEqual(self.rd(o), "看行號。")  # 起始詞表只標 HsiaoChen
        self.run_p("--layers", "builtin", "apply", "--engine", "edge-tts", t, o)
        self.assertEqual(self.rd(o), "看杭號。")  # 只給引擎＝該引擎所有聲音
        lex = self.f("lex.tsv", LEX_HEAD + "行號\t杭號\tㄏㄤˊ ㄏㄠˋ\t-\tazure:*,piper\tconfirmed-wrong\tx\tx\n")
        self.run_p("--layers", "project", "--lexicon", lex, "apply", "--engine", "azure:zh-TW-YunJheNeural", t, o)
        self.assertEqual(self.rd(o), "看杭號。")
        self.run_p("--layers", "project", "--lexicon", lex, "apply", "--engine", VOICE, t, o)
        self.assertEqual(self.rd(o), "看行號。")

    @unittest.skipUnless(COURSE_LEX and os.path.isfile(COURSE_LEX), "略過：沒有設定 TTS_POLYPHONE_COURSE_LEX（舊 7 欄詞表的路徑），或檔案不在")
    def test_legacy_7col_lexicon(self):
        t = self.f("a.txt", "第一行，找行號；重試一下。")
        o = os.path.join(self.d, "o.txt")
        rc, out, _ = self.run_p("--layers", "project", "--lexicon", COURSE_LEX, "apply", "--engine", "piper", t, o)
        self.assertEqual(rc, 0)  # 舊詞表沒有「適用」欄＝* ，任何引擎都套
        self.assertEqual(self.rd(o), "第一杭，找杭號；崇試一下。")

    def test_ssml_sapi(self):
        t = self.f("a.txt", "A & B <c> 長什麼樣？看行號。\n")
        o = os.path.join(self.d, "o.ssml")
        rc, out, _ = self.run_p("--layers", "builtin", "apply", "--mode", "ssml-sapi", "--voice", "zh-TW-YunJheNeural",
                                "--rate=-5%", "--pitch", "+2st", "--sentence-break", "300ms", t, o)
        self.assertEqual(rc, 0)
        s = self.rd(o)
        dom = xml.dom.minidom.parseString(s.encode("utf-8"))
        self.assertIn("A &amp; B &lt;c&gt;", s)
        ph = {p.firstChild.data: p.getAttribute("ph") for p in dom.getElementsByTagName("phoneme")}
        self.assertEqual(ph, {"長什麼": "ㄓㄤˇ ㄕㄣˊ ㄇㄜ˙", "行號": "ㄏㄤˊ ㄏㄠˋ"})  # 輕聲 ˙ 移到音節後
        self.assertTrue(all(p.getAttribute("alphabet") == "sapi" for p in dom.getElementsByTagName("phoneme")))
        self.assertEqual(dom.getElementsByTagName("voice")[0].getAttribute("name"), "zh-TW-YunJheNeural")
        pr = dom.getElementsByTagName("prosody")[0]
        self.assertEqual((pr.getAttribute("rate"), pr.getAttribute("pitch")), ("-5%", "+2st"))
        self.assertEqual(len(dom.getElementsByTagName("break")), 2)
        self.assertEqual(self.rd(t), "A & B <c> 長什麼樣？看行號。\n")  # 原文不動

    def test_ssml_bad_reading(self):
        lex = self.f("lex.tsv", LEX_HEAD + "行號\t杭號\tha2 hao4\t-\t*\tconfirmed-wrong\tx\tx\n")
        t = self.f("a.txt", "看行號。")
        rc, out, _ = self.run_p("--layers", "project", "--lexicon", lex, "apply", "--mode", "ssml-sapi", t, os.path.join(self.d, "o.ssml"))
        self.assertEqual(rc, 2); self.assertIn("認不得的注音", out)

    def test_plain(self):
        t = self.f("a.txt", "看行號。")
        o = os.path.join(self.d, "o.txt")
        rc, out, _ = self.run_p("--layers", "builtin", "apply", "--mode", "plain", t, o)
        self.assertEqual(rc, 0); self.assertEqual(self.rd(o), "看行號。")
        self.assertEqual(out.splitlines(), ["1\t行號\t-\tㄏㄤˊ ㄏㄠˋ\t看【行號】。"])

    def test_pls(self):
        o = os.path.join(self.d, "x.pls")
        rc, out, err = self.run_p("--layers", "builtin", "pls", "--out", o)
        self.assertEqual(rc, 0)
        dom = xml.dom.minidom.parse(o)
        self.assertEqual(dom.documentElement.getAttribute("alphabet"), "x-microsoft-sapi")
        g = [x.firstChild.data for x in dom.getElementsByTagName("grapheme")]
        self.assertIn("行號", g); self.assertNotIn("第一行", g)  # 有上下文條件的不收
        self.assertIn("WARN", err)


class TestSubs(Base):
    def make(self):
        orig = self.f("a.txt", "第一行，看行號。")
        tts = self.f("a.tts.txt", "第一杭，看杭號。")
        return orig, tts

    def test_restore_srt(self):
        orig, tts = self.make()
        srt = self.f("a.srt", "1\r\n00:00:00,000 --> 00:00:01,000\r\n第一杭，\r\n\r\n2\r\n00:00:01,000 --> 00:00:02,500\r\n看杭號。\r\n")
        rc, out, _ = self.run_p("--layers", "builtin", "restore-subs", srt, orig, tts)
        self.assertEqual(rc, 0); self.assertIn("OK 還原 2 條字幕（替換 2 字）", out)
        self.assertEqual(self.rd(srt), "1\r\n00:00:00,000 --> 00:00:01,000\r\n第一行，\r\n\r\n2\r\n00:00:01,000 --> 00:00:02,500\r\n看行號。\r\n")
        self.assertEqual(self.run_p("--layers", "builtin", "restore-srt", srt, orig, tts)[0], 0)  # 舊名、重跑

    def test_restore_vtt(self):
        orig, tts = self.make()
        vtt = self.f("a.vtt", "WEBVTT\n\nNOTE 第一杭 不是字幕\n\ncue-1\n00:00.000 --> 00:01.000 align:start\n第一杭，\n\n00:00:01.000 --> 00:00:02.500\n看杭號。\n")
        out_p = os.path.join(self.d, "b.vtt")
        rc, out, _ = self.run_p("--layers", "builtin", "restore-subs", vtt, orig, tts, "--out", out_p)
        self.assertEqual(rc, 0)
        s = self.rd(out_p)
        self.assertIn("cue-1\n00:00.000 --> 00:01.000 align:start\n第一行，", s)
        self.assertIn("00:00:01.000 --> 00:00:02.500\n看行號。", s)
        self.assertIn("NOTE 第一杭 不是字幕", s)  # NOTE 區塊不是字幕，不動
        self.assertEqual(self.rd(vtt).count("杭"), 3)  # --out：原檔不動

    def test_check(self):
        d = os.path.join(self.d, "subs")
        self.f("subs/a.srt", "1\n00:00:00,000 --> 00:00:01,000\n看杭號\n")
        self.f("subs/b.vtt", "WEBVTT\n\n00:00.000 --> 00:01.000\n乾淨\n")
        rc, out, _ = self.run_p("--layers", "builtin", "check", d)
        self.assertEqual(rc, 1); self.assertTrue(out.startswith("CHECK 2 2 1")); self.assertIn("BAD a.srt 第 1 條", out)
        os.remove(os.path.join(d, "a.srt"))
        rc, out, _ = self.run_p("--layers", "builtin", "check", d)
        self.assertEqual((rc, out.splitlines()[0]), (0, "CHECK 1 1 0"))

    def test_subs_estimate(self):
        t = self.f("a.txt", "第一句。第二句比較長一點。")
        o = os.path.join(self.d, "a.srt")
        rc, out, _ = self.run_p("subs", t, "--duration", "6", "--out", o)
        self.assertEqual(rc, 0)
        self.assertIn("00:00:06,000", self.rd(o))


# ── verify 對不支援的引擎只出試聽清單 ──

DET_HEAD = "\t".join(["unit", "page", "sent", "pos", "page_pos", "char", "g2pw", "expected", "source", "accept",
                      "lex", "lex_status", "lex_char", "lex_reading", "sentence", "base", "moe_word", "moe", "moe_review"])


def det_row(**k):
    d = dict(unit="u", page="p01", sent="0", pos="0", page_pos="0", char="當", g2pw="ㄉㄤˋ", expected="ㄉㄤˋ", source="moe-dict", accept="-",
             lex="-", lex_status="-", lex_char="-", lex_reading="-", sentence="當作例子。", base="moe-dict", moe_word="當作", moe="ㄉㄤˋ", moe_review="-")
    d.update(k)
    return "\t".join(d[c] for c in DET_HEAD.split("\t"))


VER_COLS = ["unit", "page", "sent", "pos", "page_pos", "char", "g2pw", "expected", "lex", "lex_status", "lex_char",
            "applied", "pred", "tier", "best", "other", "dists", "fix_char", "fix_pred", "fix_tier", "fix_best", "window", "sentence", "tts"]


class TestVerifyListenOnly(Base):
    def test_unsupported_engine(self):
        det = self.f("wd/report/detect.tsv", DET_HEAD + "\n# detect-moe none\n" + det_row(char="行", g2pw="ㄒㄧㄥˊ", expected="ㄏㄤˊ", sentence="看行號。", pos="1",
                                                                                        lex="行號→杭號", lex_status="confirmed-wrong", lex_char="杭", lex_reading="ㄏㄤˊ",
                                                                                        base="g2pw", moe="-", moe_word="-") + "\n")
        rc, out, _ = self.run_p("--layers", "builtin", "--workdir", os.path.join(self.d, "wd"), "verify", det, "--engine", "piper")
        self.assertEqual(rc, 0); self.assertIn("ONLY-LISTEN 引擎 piper", out)
        md = self.rd(os.path.join(self.d, "wd", "report", "listen-list.md"))
        self.assertIn("看【杭】號。", md)


# ── 讀音標準 ──

class TestStandard(Base):
    def files(self, moe=True):
        det = self.f("wd/report/detect.tsv", DET_HEAD + "\n# detect-moe %s\n" % ("index.json" if moe else "none") + det_row() + "\n")
        v = {k: "-" for k in VER_COLS}
        v.update(unit="u", page="p01", sent="0", pos="0", page_pos="0", char="當", g2pw="ㄉㄤˋ", expected="ㄉㄤˋ", applied="0",
                 pred="ㄉㄤ", tier="exact", best="0.10", other="5.00", dists="ㄉㄤ=0.10,ㄉㄤˋ=5.00", sentence="當作例子。", tts="當作例子。")
        ver = self.f("wd/report/verify.tsv", "\t".join(VER_COLS) + "\n" + "\t".join(v[c] for c in VER_COLS) + "\n")
        self.f("wd/report/verify-meta.json", json.dumps({"runs": [], "detect": det}))
        return det, ver

    def report(self, *extra):
        return self.run_p("--layers", "builtin", "--workdir", os.path.join(self.d, "wd"), *extra, "report",
                          "--verify", os.path.join(self.d, "wd", "report", "verify.tsv"), "--out", os.path.join(self.d, "wd", "out"))

    def test_common_vs_strict(self):
        self.files()
        rc, out, _ = self.report()
        self.assertEqual(rc, 0); self.assertIn("唸錯 0", out)
        s = self.rd(os.path.join(self.d, "wd", "out", "summary.md"))
        self.assertIn("讀音標準 common", s); self.assertRegex(s, r"\| 接受讀法 \| 1 \|")
        rc, out, _ = self.report("--standard", "moe-strict")
        self.assertEqual(rc, 0); self.assertIn("唸錯 1", out)
        s = self.rd(os.path.join(self.d, "wd", "out", "summary.md"))
        self.assertIn("moe-strict", s); self.assertRegex(s, r"\| 唸錯 \| 1 \|"); self.assertIn("override-manual", s)

    def test_strict_without_moe_fails(self):
        self.files(moe=False)
        rc, out, _ = self.report("--standard", "moe-strict")
        self.assertEqual(rc, 3); self.assertIn("沒有教育部資料，無法用嚴格模式", out)
        rc, out, _ = self.run_p("--standard", "moe-strict", "--workdir", os.path.join(self.d, "wd"), "detect", self.f("t/a.txt", "行號。"), "--moe", "none")
        self.assertEqual(rc, 3); self.assertIn("沒有教育部資料，無法用嚴格模式", out)
        rc, out, _ = self.run_p("--standard", "moe-strict", "--workdir", os.path.join(self.d, "wd"), "crosscheck")
        self.assertEqual(rc, 3)

    def test_config_files(self):
        self.files()
        self.f("wd/config.json", json.dumps({"standard": "moe-strict"}))  # 專案層
        self.assertIn("唸錯 1", self.report()[1])
        self.assertIn("唸錯 0", self.report("--standard", "common")[1])  # 命令列優先
        os.remove(os.path.join(self.d, "wd", "config.json"))
        os.makedirs(self.home, exist_ok=True)
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"standard": "moe-strict"}, fh)  # 共用區層
        self.assertIn("唸錯 1", self.report()[1])
        self.f("wd/config.json", json.dumps({"standard": "common"}))  # 專案層蓋過共用區層
        self.assertIn("唸錯 0", self.report()[1])

    def test_apply_check_unaffected(self):
        t = self.f("a.txt", "看行號。")
        o1, o2 = os.path.join(self.d, "1.txt"), os.path.join(self.d, "2.txt")
        r1 = self.run_p("--layers", "builtin", "apply", t, o1)
        r2 = self.run_p("--layers", "builtin", "--standard", "moe-strict", "apply", t, o2)
        self.assertEqual((r1[0], r1[1], self.rd(o1)), (r2[0], r2[1], self.rd(o2)))


# ── 四層詞表與 learn ──

class TestLayers(Base):
    def test_four_layers_precedence_and_custom_immediate(self):
        t = self.f("a.txt", "看行號。")
        o = os.path.join(self.d, "o.txt")
        self.run_p("apply", t, o)
        self.assertEqual(self.rd(o), "看杭號。")  # 固定詞表
        cus = os.path.join(self.home, "lexicon-custom.tsv")
        self.assertTrue(os.path.exists(cus))  # 第一次用到時建立空範本
        self.assertIn("自訂詞彙表", self.rd(cus))
        rc, out, _ = self.run_p("learn", "add", "--src", "行號", "--dst", "航號", "--reading", "ㄏㄤˊ ㄏㄠˋ", "--engine", VOICE, "--method", "exact")
        self.assertEqual(rc, 1); self.assertIn("CONFLICT", out)  # 與固定詞表衝突：不覆蓋
        rc, out, _ = self.run_p("learn", "add", "--src", "行號", "--dst", "航號", "--reading", "ㄏㄤˊ ㄏㄠˋ", "--engine", VOICE, "--method", "exact", "--replace")
        self.assertEqual(rc, 0)
        self.run_p("apply", t, o); self.assertEqual(self.rd(o), "看航號。")  # 累積詞表蓋過固定詞表
        with open(cus, "a", encoding="utf-8") as fh:
            fh.write("行號\t吭號\tㄏㄤˊ ㄏㄠˋ\t-\t*\tconfirmed-wrong\t自己\t-\n")
        self.run_p("apply", t, o); self.assertEqual(self.rd(o), "看吭號。")  # 自訂詞彙表存檔後下一次執行就生效
        lex = self.f("proj.tsv", LEX_HEAD + "行號\t絎號\tㄏㄤˊ ㄏㄠˋ\t-\t*\tconfirmed-wrong\tx\tx\n")
        self.run_p("--lexicon", lex, "apply", t, o); self.assertEqual(self.rd(o), "看絎號。")  # 專案層最優先
        self.run_p("--layers", "builtin,custom", "apply", t, o); self.assertEqual(self.rd(o), "看吭號。")
        rc, out, _ = self.run_p("--lexicon", lex, "lexicon", "--show-layers", "--word", "行號")
        self.assertEqual(rc, 0)
        for layer in ("builtin", "learned", "custom", "project"):
            self.assertIn("● %s" % layer, out)
        self.assertIn("採用 project：讀音 ㄏㄤˊ ㄏㄠˋ、替換 絎號", out)
        self.assertEqual(len(re.findall(r"被蓋過 (builtin|learned|custom)", out)), 3)

    def test_learn_evidence_same_and_untouched_custom(self):
        self.run_p("lexicon")  # 建立自訂詞彙表範本
        cus = os.path.join(self.home, "lexicon-custom.tsv")
        h0 = sha(cus)
        rc, out, _ = self.run_p("learn", "add", "--src", "量好", "--dst", "良好", "--reading", "ㄌㄧㄤˊ ㄏㄠˇ", "--engine", VOICE,
                                "--method", "listen", "--example", "先量好尺寸", "--local")
        self.assertEqual(rc, 0, out)
        learned = self.rd(os.path.join(self.home, "lexicon-learned.tsv"))
        head = [ln for ln in learned.splitlines() if ln.startswith("原詞")][0].split("\t")
        for c in ("判定", "日期", "讀音標準", "範圍", "範例句"):
            self.assertIn(c, head)
        row = dict(zip(head, [ln for ln in learned.splitlines() if ln.startswith("量好")][0].split("\t")))
        self.assertEqual((row["判定"], row["讀音標準"], row["範圍"], row["範例句"], row["適用"]), ("listen", "common", "本機", "先量好尺寸", VOICE))
        self.assertRegex(row["日期"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}$")
        rc, out, _ = self.run_p("learn", "add", "--src", "量好", "--dst", "良好", "--reading", "ㄌㄧㄤˊ ㄏㄠˇ", "--engine", VOICE, "--method", "exact")
        self.assertEqual(rc, 0); self.assertIn("SAME", out)
        self.assertEqual(sha(cus), h0)  # learn 不動自訂詞彙表
        rc, out, _ = self.run_p("learn", "add", "--src", "量好", "--reading", "ㄌㄧㄤˋ ㄏㄠˇ", "--engine", "edge-tts", "--method", "exact")
        self.assertEqual(rc, 2)  # --engine 要有聲音
        rc, out, _ = self.run_p("learn", "add", "--src", "量好", "--reading", "ㄌㄧㄤˋ", "--engine", VOICE, "--method", "exact")
        self.assertEqual(rc, 2)  # 音節數對不上

    def test_learn_policy_and_export_and_promote(self):
        self.assertEqual(self.run_p("learn", "add", "--src", "量好", "--dst", "良好", "--reading", "ㄌㄧㄤˊ ㄏㄠˇ", "--engine", VOICE, "--method", "exact",
                                    "--example", "先量好尺寸")[0], 0)
        self.assertEqual(self.run_p("learn", "add", "--src", "量表", "--dst", "", "--reading", "ㄌㄧㄤˊ ㄅㄧㄠˇ", "--engine", VOICE, "--method", "clear", "--local")[0], 0)
        self.assertEqual(self.run_p("learn", "policy", "--kind", "accept", "--word", "期間", "--char", "間", "--reading", "ㄐㄧㄢ ㄐㄧㄢˋ", "--method", "listen")[0], 0)
        rc, out, _ = self.run_p("learn", "policy", "--kind", "override", "--word", "載入", "--char", "載", "--reading", "ㄗㄞˇ", "--method", "listen")
        self.assertEqual(rc, 1); self.assertIn("CONFLICT", out)  # 與固定政策表衝突
        rc, out, _ = self.run_p("--workdir", os.path.join(self.d, "wd"), "learn", "export")
        self.assertEqual(rc, 0); self.assertIn("skill 本身沒有改動", out)
        ex = self.rd(os.path.join(self.d, "wd", "learn-export", "lexicon-export.tsv")).splitlines()
        head = [ln for ln in ex if ln.startswith("原詞")][0].split("\t")
        self.assertEqual(head, "原詞 替換 讀音 上下文條件 適用 status 來源 備註 分類".split())
        rows = {ln.split("\t")[0]: ln.split("\t") for ln in ex if not ln.startswith("#") and not ln.startswith("原詞")}
        self.assertEqual(rows["量好"][-1], "建議併入"); self.assertTrue(rows["量表"][-1].startswith("只留本機"))
        self.assertNotIn("先量好尺寸", "\n".join(ex))  # 範例句拿掉
        self.assertNotRegex("\n".join(ex[2:]), r"\d\d:\d\d:\d\d")  # 日期時間拿掉（只留描述）
        pol = self.rd(os.path.join(self.d, "wd", "learn-export", "policy-export.tsv"))
        self.assertIn("accept\t期間\t間", pol)
        rc, out, _ = self.run_p("learn", "promote", "量好")
        self.assertEqual(rc, 0)
        self.assertIn("量好\t良好", self.rd(os.path.join(self.home, "lexicon-custom.tsv")))
        self.assertNotIn("量好", self.rd(os.path.join(self.home, "lexicon-learned.tsv")))

    def test_suggestions_need_ids(self):
        sg = self.f("sug.tsv", "# x\nid\t原詞\t替換\t讀音\t字\t唸錯處\t判定\t替換後驗證\t替換字衝突\t引擎\t聲音\t讀音標準\t範例句\n"
                               "S001\t量好\t良好\tㄌㄧㄤˊ\t量\t1\texact 1／clear 0\t1/1\t0\tedge-tts\tzh-TW-HsiaoChenNeural\tcommon\t先量好尺寸\n")
        rc, out, _ = self.run_p("learn", "add", "--from-suggestions", sg)
        self.assertEqual(rc, 2); self.assertIn("不自動寫入", out)
        self.assertFalse(os.path.exists(os.path.join(self.home, "lexicon-learned.tsv")))
        rc, out, _ = self.run_p("learn", "add", "--from-suggestions", sg, "--ids", "S001", "--reading", "ㄌㄧㄤˊ ㄏㄠˇ")
        self.assertEqual(rc, 0, out)
        self.assertIn("量好\t良好\tㄌㄧㄤˊ ㄏㄠˇ", self.rd(os.path.join(self.home, "lexicon-learned.tsv")))

    def test_reinstall_keeps_shared(self):
        inst = os.path.join(self.d, "install", "tts-polyphone")
        shutil.copytree(SKILL, inst)
        t = self.f("a.txt", "看行號。")
        self.run_p("apply", t, os.path.join(self.d, "o.txt"), skill=inst)
        self.run_p("learn", "add", "--src", "量好", "--dst", "良好", "--reading", "ㄌㄧㄤˊ ㄏㄠˇ", "--engine", VOICE, "--method", "exact", skill=inst)
        cus, lrn = os.path.join(self.home, "lexicon-custom.tsv"), os.path.join(self.home, "lexicon-learned.tsv")
        with open(cus, "a", encoding="utf-8") as fh:
            fh.write("行號\t吭號\tㄏㄤˊ ㄏㄠˋ\t-\t*\tconfirmed-wrong\t自己\t-\n")
        before = (sha(cus), sha(lrn))
        shutil.rmtree(inst); shutil.copytree(SKILL, inst)  # 重裝：整個安裝目錄覆蓋
        self.run_p("apply", t, os.path.join(self.d, "o.txt"), skill=inst)
        self.assertEqual((sha(cus), sha(lrn)), before)
        self.assertEqual(self.rd(os.path.join(self.d, "o.txt")), "看吭號。")
        e = dict(os.environ, TTS_POLYPHONE_HOME=os.path.join(inst, "data", "home"))
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", os.path.join(inst, "scripts", "polyphone.py"), "apply", t, os.path.join(self.d, "o.txt")],
                           capture_output=True, env=e)
        self.assertEqual(p.returncode, 2); self.assertIn("安裝目錄", p.stdout.decode("utf-8"))


# ── AI 讀音校對 ──

class TestReview(Base):
    TEXT = "大家好。這一行要重來，銀行的長輩很長壽。重試三次。"

    def prepare(self):
        t = self.f("a.txt", self.TEXT)
        rc, out, _ = self.run_p("--layers", "builtin", "review", "prepare", t, "--chunk", "4")
        self.assertEqual(rc, 0, out)
        return t, os.path.join(self.d, "a.readings.tsv")

    def fill(self, path, readings, conf=None):
        lines = self.rd(path).splitlines()
        out = []
        for ln in lines:
            if ln.startswith("#") or ln.startswith("位置"):
                out.append(ln); continue
            f = ln.split("\t")
            pos = int(f[0])
            if pos in readings:
                f[5] = readings[pos]; f[6] = (conf or {}).get(pos, "high"); f[7] = "測試"
            out.append("\t".join(f))
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("\n".join(out) + "\n")

    def good(self):
        T = self.TEXT
        r = {}
        for i, c in enumerate(T):
            if c == "行":
                r[i] = "ㄏㄤˊ"
            elif c == "重":
                r[i] = "ㄔㄨㄥˊ"
            elif c == "長":
                r[i] = "ㄓㄤˇ" if T[i + 1] == "輩" else "ㄔㄤˊ"
            elif c == "要":
                r[i] = "ㄧㄠˋ"
            elif c == "好":
                r[i] = "ㄏㄠˇ"
        return r

    def test_prepare_format(self):
        t, rp = self.prepare()
        s = self.rd(rp)
        self.assertIn("位置\t字\t原詞\t前後文\t詞表\t建議讀音\t信心\t理由\t來源", s)
        self.assertIn("# 段 2", s)
        self.assertIn("一行 ㄧ ㄏㄤˊ（builtin）", s)
        rows = [ln.split("\t") for ln in s.splitlines() if ln and not ln.startswith("#") and not ln.startswith("位置")]
        self.assertTrue(all(self.TEXT[int(r[0])] == r[1] for r in rows))

    def test_check_good_and_bad(self):
        t, rp = self.prepare()
        h_txt = sha(t)
        self.fill(rp, self.good(), {self.TEXT.index("壽") - 1: "low"})
        rc, out, _ = self.run_p("--layers", "builtin", "review", "check", t, rp)
        self.assertEqual(rc, 0, out); self.assertIn("CHECK-READINGS", out)
        md = self.rd(re.sub(r"\.tsv$", "", rp) + ".listen.md")
        self.assertIn("AI 信心 low", md)
        self.assertEqual(sha(t), h_txt)
        bad = self.rd(rp).replace("ㄓㄤˇ", "zhang3", 1)
        with open(rp, "w", encoding="utf-8") as fh:
            fh.write(bad)
        rc, out, _ = self.run_p("--layers", "builtin", "review", "check", t, rp)
        self.assertEqual(rc, 1); self.assertIn("不是一個合法的注音音節", out)
        lines = self.rd(rp).replace("zhang3", "ㄓㄤˇ").splitlines()
        k = next(i for i, ln in enumerate(lines) if ln and ln[0].isdigit())
        f = lines[k].split("\t"); f[0] = str(int(f[0]) + 1); lines[k] = "\t".join(f)
        with open(rp, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        rc, out, _ = self.run_p("--layers", "builtin", "review", "check", t, rp)
        self.assertEqual(rc, 1); self.assertIn("位置對不上", out)
        with open(rp, "w", encoding="utf-8") as fh:
            fh.write("位置\t字\t建議讀音\n1\t家\tㄐㄧㄚ\n")
        rc, out, _ = self.run_p("--layers", "builtin", "review", "check", t, rp)
        self.assertEqual(rc, 1); self.assertIn("表頭少了欄", out)

    def test_apply_readings_both_modes_and_conflict(self):
        t, rp = self.prepare()
        r = self.good()
        i_yi = self.TEXT.index("一行") + 1
        r[i_yi] = "ㄒㄧㄥˊ"  # 故意和詞表（一行 ㄏㄤˊ）衝突
        low = self.TEXT.index("長壽")
        self.fill(rp, r, {low: "low"})
        h_txt = sha(t)
        srt = self.f("a.srt", "1\n00:00:00,000 --> 00:00:01,000\n大家好。\n")
        h_srt = sha(srt)
        o = os.path.join(self.d, "a.ssml")
        rc, out, err = self.run_p("--layers", "builtin", "apply", "--mode", "ssml-sapi", "--readings", rp, t, o)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("CONFLICT 位置 %d「行」" % i_yi, err); self.assertIn("以詞表為準", err)
        dom = xml.dom.minidom.parse(o)
        ph = [(p.firstChild.data, p.getAttribute("ph")) for p in dom.getElementsByTagName("phoneme")]
        self.assertIn(("一行", "ㄧ ㄏㄤˊ"), ph)  # 詞表優先
        self.assertIn(("銀行"[1], "ㄏㄤˊ"), ph)
        self.assertIn(("長", "ㄓㄤˇ"), ph); self.assertIn(("長", "ㄔㄤˊ"), ph)  # 逐處各自判斷
        self.assertIn(("重試", "ㄔㄨㄥˊ ㄕˋ"), ph)
        o2 = os.path.join(self.d, "a.tts.txt")
        rc, out, err = self.run_p("--layers", "builtin", "apply", "--mode", "substitute", "--readings", rp, t, o2)
        self.assertEqual(rc, 0, out + err)
        tts = self.rd(o2)
        self.assertEqual(len(tts), len(self.TEXT))
        self.assertEqual(tts[self.TEXT.index("一行") + 1], "杭")  # 詞表
        self.assertEqual(tts[self.TEXT.index("銀行") + 1], "航")  # AI → refs.tsv 同音字（「杭」已被詞表替換用掉，換下一個）
        self.assertEqual(tts[self.TEXT.index("長輩")], "掌")
        self.assertEqual(tts[low], "長")  # 信心 low：不換、進試聽
        self.assertIn("LISTEN 位置 %d「長」" % low, err)
        self.assertEqual((sha(t), sha(srt)), (h_txt, h_srt))  # 原文稿與字幕檔不變
        self.assertFalse(os.path.exists(os.path.join(self.home, "lexicon-learned.tsv")))  # 不自動學習


def main():
    global SKILL, TMP
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--tmp", default=None)
    ap.add_argument("-v", action="store_true")
    a, rest = ap.parse_known_args()
    SKILL, TMP = os.path.abspath(a.skill), a.tmp
    if TMP:
        os.makedirs(TMP, exist_ok=True)
    r = unittest.main(argv=[sys.argv[0]] + rest + (["-v"] if a.v else []), exit=False).result
    ok = r.wasSuccessful()
    for t, why in r.skipped:
        print("SKIP %s：%s" % (t.id().split(".")[-1], why))
    print("RESULT: %s（%d 項，失敗 %d、錯誤 %d、略過 %d）" % ("PASS" if ok else "FAIL", r.testsRun, len(r.failures), len(r.errors), len(r.skipped)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
