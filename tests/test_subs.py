#!/usr/bin/env python3
"""tts-polyphone 1.1.0 字幕格式層測試（只用標準函式庫；不連網、不呼叫 TTS；暫存的 TTS_POLYPHONE_HOME，不碰真實共用區）

手寫邊界字幕在 tests/media/subs/case.*（UTF-8、LF；repo 的 .gitattributes 會把換行正規化，所以 BOM、CRLF、UTF-16、Big5 的變體由本測試產生）。
  1. 讀進 → 原樣寫回：每種格式 × 每種變體逐位元組相同
  2. 只改時間 → 再讀回：文字不變、時間是新的、時間以外的位元組不變
  3. 條目內容：ASS 排序、Comment 略過、\\N、雙語；VTT NOTE／STYLE／REGION、<ruby><rt>、實體；LRC offset、一行多時間、空文字行；SRT 標籤
  4. 編碼：UTF-8／BOM／UTF-16 自動；Big5 沒給 --encoding → exit 2；給了能正確讀寫（寫回仍是 Big5）
  5. restore-subs、check：5 種格式（含 SSA）還原正確、標籤與註解不動、check 抓得到殘留替換字

用法：python -X utf8 -I -B TTS-Polyphone-Skill/tests/test_subs.py [--skill <版本目錄>] [--tmp <暫存目錄>] [-v]
"""
import argparse, importlib.util, os, re, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.1.0")
CASES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "media", "subs")
FORMATS = ("srt", "vtt", "ass", "ssa", "sbv", "lrc")
ORIG = "請看行號，失敗就重試。字幕要對得上原文，才不會留下奇怪的字。英文 A&B 照原樣。"
TTS = "請看杭號，失敗就崇試。字幕要對得上原文，才不會留下奇怪的字。英文 A&B 照原樣。"
TMP = None
P = None  # polyphone 模組


def load_core(skill):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("tts_polyphone_core_t", os.path.join(skill, "scripts", "polyphone.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def case_bytes(fmt):
    with open(os.path.join(CASES, "case." + fmt), "rb") as f:
        b = f.read()
    assert b"\r" not in b, "邊界字幕應以 LF 存進 repo"
    return b


def variants(fmt):
    """(名稱, bytes)：LF、CRLF、UTF-8 BOM＋CRLF、UTF-16LE BOM、UTF-16BE BOM、混合換行"""
    b = case_bytes(fmt)
    t = b.decode("utf-8")
    crlf = t.replace("\n", "\r\n")
    lines = t.split("\n")
    mixed = "".join(ln + ("\r\n" if k % 2 else "\n") for k, ln in enumerate(lines[:-1])) + lines[-1]
    return [("lf", b), ("crlf", crlf.encode("utf-8")), ("bom-crlf", b"\xef\xbb\xbf" + crlf.encode("utf-8")),
            ("utf16le", b"\xff\xfe" + t.encode("utf-16-le")), ("utf16be", b"\xfe\xff" + crlf.encode("utf-16-be")),
            ("mixed-eol", mixed.encode("utf-8"))]


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(dir=TMP)
        self.home = os.path.join(self.d, "home")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def put(self, name, data):
        p = os.path.join(self.d, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def run_p(self, *args):
        e = dict(os.environ, TTS_POLYPHONE_HOME=self.home)
        p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", os.path.join(SKILL, "scripts", "polyphone.py")] + list(args),
                           capture_output=True, env=e, cwd=self.d)
        return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")


class TestRoundTrip(Base):
    def test_identity_all_formats_and_variants(self):
        n = 0
        for fmt in FORMATS:
            for name, data in variants(fmt):
                with self.subTest(fmt=fmt, variant=name):
                    p = self.put("x.%s" % fmt, data)
                    doc = P.sub_load(p)
                    self.assertEqual(doc.dump(), data)
                    self.assertTrue(doc.cues)
                    n += 1
        self.assertEqual(n, 36)

    def test_time_only_change(self):
        for fmt in FORMATS:
            for name, data in variants(fmt):
                with self.subTest(fmt=fmt, variant=name):
                    p = self.put("t.%s" % fmt, data)
                    doc = P.sub_load(p)
                    before = [(c.no, c.text) for c in doc.cues]
                    times = [(c.start, c.end) for c in doc.cues]
                    for c in doc.cues:
                        P.sub_set_time(doc, c, c.start + 1.234, None if c.end is None else c.end + 1.234)
                    q = self.put("t2.%s" % fmt, doc.dump())
                    doc2 = P.sub_load(q)
                    self.assertEqual([(c.no, c.text) for c in doc2.cues], before)
                    step = 0.01 if fmt in ("ass", "ssa", "lrc") else 0.001
                    for (s0, e0), c in zip(times, doc2.cues):
                        self.assertAlmostEqual(c.start, s0 + 1.234, delta=step / 2 + 1e-9)
                        if fmt != "lrc":
                            self.assertAlmostEqual(c.end, e0 + 1.234, delta=step / 2 + 1e-9)
                    # 時間以外的位元組不變：把兩份檔的時間字串都換成同一個記號再比
                    strip = lambda b: re.sub(r"\d+:\d\d(?::\d\d)?[.,:]\d{1,3}|\d+:\d\d:\d\d", "T", b.decode(doc.enc))
                    self.assertEqual(strip(open(q, "rb").read()[len(doc.bom):]), strip(data[len(doc.bom):]))


class TestCues(Base):
    def cues(self, fmt, data=None):
        return P.sub_load(self.put("c.%s" % fmt, data or case_bytes(fmt))).cues

    def test_srt(self):
        cs = self.cues("srt")
        self.assertEqual([c.no for c in cs], ["1", "2", "5", "6", "7"])
        self.assertEqual(cs[0].text, "請看杭號，")
        self.assertEqual(cs[1].text, "失敗就崇試。")  # {\an8}、<b> 是標籤
        self.assertEqual(cs[2].lines, ["字幕要對得上", "原文，"])
        self.assertEqual(cs[4].lines, ["英文 A&B 照原樣。", "English line stays as is"])
        self.assertEqual((cs[2].start, cs[2].end), (4.2, 6.0))

    def test_vtt(self):
        cs = self.cues("vtt")
        self.assertEqual(len(cs), 5)  # NOTE／STYLE／REGION 不是字幕
        self.assertEqual(cs[0].no, "c1")
        self.assertEqual(cs[1].text, "失敗就崇試。")  # <rt> 的注音丟掉
        self.assertEqual(cs[2].text, "字幕要對得上原文，")  # 卡拉 OK 時間標籤去掉
        self.assertEqual(cs[3].text, "才不會留下奇怪的字。")  # &lrm; 解碼後比對時去掉
        self.assertEqual(cs[4].text, "英文 A&B 照原樣。")  # &amp; &nbsp; 解碼
        self.assertEqual((cs[0].start, cs[1].start), (1.0, 2.5))

    def test_ass(self):
        cs = self.cues("ass")
        self.assertEqual(len(cs), 8)  # Comment: 不算
        self.assertEqual([c.start for c in cs], sorted(c.start for c in cs))  # 事件排序
        zh = [c for c in cs if c.style == "ZH"]
        self.assertEqual(zh[0].text, "請看杭號，")  # {註解} 與覆寫標籤都去掉
        self.assertEqual(next(c for c in cs if c.style == "EN" and c.start == 1.0).text, "Please look at the line number, then retry.")  # 文字含逗號
        self.assertEqual(next(c for c in zh if c.start == 4.2).lines, ["字幕要對得上", "原文，"])  # \N
        self.assertEqual(zh[-1].text, "英文 A&B 照原樣。")  # \h 硬空白
        self.assertEqual(next(c for c in zh if c.start == 2.5).no, "1")  # 序號＝原檔第幾個 Dialogue

    def test_ssa_marked(self):
        cs = self.cues("ssa")
        self.assertEqual(len(cs), 5)
        self.assertEqual(cs[2].layer, "Marked=1")
        self.assertEqual(cs[2].lines, ["字幕要對得上", "原文，"])

    def test_sbv(self):
        cs = self.cues("sbv")
        self.assertEqual([c.text for c in cs][:2], ["請看杭號，", "失敗就崇試。"])
        self.assertEqual((cs[1].start, cs[1].end), (2.5, 4.0))

    def test_lrc(self):
        cs = self.cues("lrc")
        self.assertEqual(len(cs), 6)  # 一行兩個時間 → 兩條；空文字行不是字幕
        self.assertEqual([round(c.start, 3) for c in cs], [1.0, 2.5, 4.2, 6.0, 8.0, 12.2])  # offset +500：實際＝標記−0.5
        self.assertEqual(cs[3].end, 7.5)  # 空文字行＝上一行的結束
        self.assertIsNone(cs[-1].end)
        self.assertTrue(all(c.end_est for c in cs))
        self.assertEqual(cs[1].text, "失敗就崇試。")  # 增強型 LRC 的字級時間去掉
        self.assertEqual(cs[2].text, cs[5].text)


class TestEncoding(Base):
    def test_big5_needs_encoding(self):
        t = case_bytes("srt").decode("utf-8").replace("\n", "\r\n")
        data = t.encode("big5")
        p = self.put("b5.srt", data)
        with self.assertRaises(P.Bad):
            P.sub_load(p)
        doc = P.sub_load(p, "big5")
        self.assertEqual(doc.dump(), data)
        self.assertEqual(doc.cues[0].text, "請看杭號，")
        orig, tts = self.put("o.txt", ORIG.encode("utf-8")), self.put("o.tts.txt", TTS.encode("utf-8"))
        rc, out, _ = self.run_p("--layers", "builtin", "restore-subs", p, orig, tts)
        self.assertEqual(rc, 2); self.assertIn("--encoding", out)
        self.assertEqual(open(p, "rb").read(), data)  # 失敗時沒有改檔
        rc, out, _ = self.run_p("--layers", "builtin", "check", p)
        self.assertEqual(rc, 2)
        rc, out, _ = self.run_p("--layers", "builtin", "restore-subs", p, orig, tts, "--encoding", "big5")
        self.assertEqual(rc, 0, out)
        got = open(p, "rb").read()
        self.assertEqual(got, t.replace("杭號", "行號").replace("崇試", "重試").encode("big5"))  # 寫回仍是 Big5、CRLF
        rc, out, _ = self.run_p("--layers", "builtin", "check", p, "--encoding", "cp950")
        self.assertEqual((rc, out.splitlines()[0]), (0, "CHECK 1 5 0"))

    def test_auto_detect(self):
        for name, data in variants("vtt"):
            with self.subTest(variant=name):
                doc = P.sub_load(self.put("e.vtt", data))
                self.assertEqual(doc.cues[0].text, "請看杭號，")
                self.assertEqual(doc.enc, {"utf16le": "utf-16-le", "utf16be": "utf-16-be"}.get(name, "utf-8"))


class TestRestoreCheck(Base):
    def expected(self, fmt, data):
        t = data.decode("utf-8")
        t = t.replace("杭號", "行號").replace("崇試", "重試")
        t = t.replace("行號註", "杭號註").replace("重試 這行是註解", "崇試 這行是註解")  # 註解、NOTE、Comment: 不動
        return t.encode("utf-8")

    def test_restore_and_check_all_formats(self):
        orig, tts = self.put("o.txt", ORIG.encode("utf-8")), self.put("o.tts.txt", TTS.encode("utf-8"))
        for fmt in FORMATS:
            for name, data in variants(fmt)[:3]:
                with self.subTest(fmt=fmt, variant=name):
                    p = self.put("r.%s" % fmt, data)
                    rc, out, _ = self.run_p("--layers", "builtin", "check", p)
                    self.assertEqual(rc, 1, out); self.assertIn("BAD r.%s" % fmt, out)  # 還原前抓得到替換字
                    rc, out, err = self.run_p("--layers", "builtin", "restore-subs", p, orig, tts)
                    self.assertEqual(rc, 0, out + err); self.assertIn("OK 還原", out)
                    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
                    body = data[len(bom):].replace(b"\r\n", b"\n")
                    want = self.expected(fmt, body)
                    if b"\r\n" in data:
                        want = want.replace(b"\n", b"\r\n")
                    self.assertEqual(open(p, "rb").read(), bom + want)
                    rc, out, _ = self.run_p("--layers", "builtin", "check", p)
                    self.assertEqual(rc, 0, out)
                    rc, out, _ = self.run_p("--layers", "builtin", "restore-subs", p, orig, tts)  # 重跑：已經是原文
                    self.assertEqual(rc, 0); self.assertEqual(open(p, "rb").read(), bom + want)

    def test_check_directory_new_formats(self):
        d = os.path.join(self.d, "subs")
        os.makedirs(d)
        for fmt in FORMATS:
            with open(os.path.join(d, "a.%s" % fmt), "wb") as f:
                f.write(case_bytes(fmt))
        rc, out, _ = self.run_p("--layers", "builtin", "check", d)
        self.assertEqual(rc, 1)
        first = out.splitlines()[0].split()
        self.assertEqual(first[:2], ["CHECK", "6"])  # 1.1.0：目錄裡 6 種副檔名都查（1.0.0 只查 srt、vtt）
        for fmt in FORMATS:
            self.assertIn("BAD a.%s" % fmt, out)
        self.assertNotIn("這行是註解", out)  # ASS Comment: 不算字幕


def main():
    global SKILL, TMP, P
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--tmp", default=None)
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    SKILL, TMP = os.path.abspath(a.skill), a.tmp
    if TMP:
        os.makedirs(TMP, exist_ok=True)
    P = load_core(SKILL)
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = unittest.TextTestRunner(verbosity=2 if a.v else 1).run(suite)
    n = res.testsRun
    print("RESULT: %s（%d 項，失敗 %d、錯誤 %d）" % ("PASS" if res.wasSuccessful() else "FAIL", n, len(res.failures), len(res.errors)))
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
