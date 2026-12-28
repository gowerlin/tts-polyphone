#!/usr/bin/env python3
"""tts-polyphone 1.2.1：edge-tts 配速層（EdgePace、synth_edge、edge-pace 子指令、edge_cli_run）的測試——不連網，用假的 edge_tts 模組

  python -X utf8 -I -B TTS-Polyphone-Skill/tests/test_pace.py [--skill <版本目錄>] [-v]

假 edge_tts（FakeEdge）可以設定：每個請求花多久、哪些（聲音, 語速）一律 NoAudioReceived（服務端不給那個語速）、
前 N 個請求失敗（暫時擋下）、全部失敗、隨機間歇失敗、沒有音訊；記下每個請求的開始時間與同時進行數。
涵蓋：並行上限、最短間隔、失敗自動放慢與恢復、連續失敗停下（EdgeStop blocked）、間歇失敗重試後全部成功、
聲音不給非預設語速（EdgeStop unsupported）、沒有可唸的字不送、沒有音訊不寫快取、重跑只送缺的、參數 → 環境變數 → 預設、
edge-pace 子指令（跨行程狀態、exit 75）、edge_cli_run（假 CLI）。
"""
import argparse, asyncio, importlib.util, json, os, random, shutil, subprocess, sys, tempfile, time, types, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..", "tts-polyphone-v1.2.1")
P = None  # polyphone 模組


class NoAudioReceived(Exception):
    pass


class FakeEdge:
    """假的 edge_tts：Communicate(text, voice, rate=…, boundary=…, receive_timeout=…).stream()"""

    def __init__(self, delay=0.01, unsupported=(), fail_first=0, fail_all=False, p_fail=0.0, empty=(), seed=1, bad_voices=(), bad_texts=()):
        self.delay, self.unsupported, self.fail_first, self.fail_all = delay, set(unsupported), fail_first, fail_all
        self.p_fail, self.empty, self.rng = p_fail, set(empty), random.Random(seed)
        self.bad_voices, self.bad_texts = set(bad_voices), set(bad_texts)
        self.starts, self.active, self.max_active, self.n = [], 0, 0, 0
        self.texts = []
        fake = self

        class Communicate:
            def __init__(self, text, voice, rate="+0%", boundary="WordBoundary", receive_timeout=60, **kw):
                self.text, self.voice, self.rate = text, voice, rate

            async def stream(self):
                fake.n += 1
                k = fake.n
                fake.starts.append(time.monotonic())
                fake.texts.append((self.text, self.voice, self.rate))
                fake.active += 1
                fake.max_active = max(fake.max_active, fake.active)
                try:
                    await asyncio.sleep(fake.delay)
                    bad = (fake.fail_all or k <= fake.fail_first or (self.voice, self.rate) in fake.unsupported
                           or self.voice in fake.bad_voices or self.text in fake.bad_texts
                           or (fake.p_fail and fake.rng.random() < fake.p_fail))
                    if bad:
                        raise NoAudioReceived("No audio was received. Please verify that your parameters are correct.")
                    if self.text in fake.empty:
                        return
                    yield {"type": "audio", "data": b"ID3fake" + self.text.encode("utf-8")}
                    yield {"type": "WordBoundary", "offset": 1000000, "duration": 2000000, "text": self.text[:1]}
                finally:
                    fake.active -= 1
        self.module = types.SimpleNamespace(Communicate=Communicate, exceptions=types.SimpleNamespace(NoAudioReceived=NoAudioReceived))

    def gaps(self):
        s = sorted(self.starts)
        return [b - a for a, b in zip(s, s[1:])]


def load(skill):
    spec = importlib.util.spec_from_file_location("polyphone_t", os.path.join(skill, "scripts", "polyphone.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Quiet:
    def write(self, s):
        pass

    def flush(self):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t-pace-")
        self.cache = os.path.join(self.tmp, "cache")
        P.EDGE_UNSUPPORTED.clear(); P.EDGE_FAILED.clear()
        self._env = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("TTS_POLYPHONE_EDGE_")}
        self._err, sys.stderr = sys.stderr, Quiet()
        self._slow = (P.EDGE_SLOW_BASE, P.EDGE_RECOVER)
        P.EDGE_SLOW_BASE = 0.02  # 讓「放慢」在測試裡以 20 ms 為單位（規則一樣，只是時間縮短）

    def tearDown(self):
        sys.stderr = self._err
        P.EDGE_SLOW_BASE, P.EDGE_RECOVER = self._slow
        os.environ.update(self._env)
        sys.modules.pop("edge_tts", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def use(self, fake):
        sys.modules["edge_tts"] = fake.module
        return fake

    def synth(self, texts, voice="zh-TW-HsiaoChenNeural", rate="+0%", **kw):
        pace = P.EdgePace(out=Quiet(), **kw)
        return P.synth_edge(texts, voice, rate, self.cache, pace=pace), pace


TEXTS = ["第%d句要重新檢查行號。" % i for i in range(20)]


class TestPace(Base):
    def test_concurrency_limit(self):
        f = self.use(FakeEdge(delay=0.05))
        (out, new, fail), pace = self.synth(TEXTS, jobs=2, gap=0.0)
        self.assertEqual((len(out), new, fail), (20, 20, []))
        self.assertLessEqual(f.max_active, 2)
        self.assertEqual(f.max_active, 2)

    def test_min_gap(self):
        f = self.use(FakeEdge(delay=0.0))
        (out, new, fail), pace = self.synth(TEXTS[:8], jobs=4, gap=0.06)
        self.assertEqual(len(out), 8)
        g = f.gaps()  # Windows 的計時器解析度約 16 ms：單一間隔容許差一格，平均要到
        self.assertGreaterEqual(min(g), 0.06 - 0.017, g)
        self.assertGreaterEqual(sum(g) / len(g), 0.06 * 0.95, g)

    def test_default_values(self):
        pace = P.EdgePace(out=Quiet())
        self.assertEqual((pace.jobs, pace.gap, pace.stop), (P.EDGE_JOBS, P.EDGE_GAP, P.EDGE_STOP))

    def test_env_and_args(self):
        os.environ.update(TTS_POLYPHONE_EDGE_JOBS="3", TTS_POLYPHONE_EDGE_GAP="0.25", TTS_POLYPHONE_EDGE_STOP="9")
        pace = P.EdgePace(out=Quiet())
        self.assertEqual((pace.jobs, pace.gap, pace.stop), (3, 0.25, 9))
        pace = P.EdgePace(1, 0.0, 2, out=Quiet())  # 參數優先於環境變數
        self.assertEqual((pace.jobs, pace.gap, pace.stop), (1, 0.0, 2))
        os.environ["TTS_POLYPHONE_EDGE_JOBS"] = "0"
        with self.assertRaises(P.Bad):
            P.EdgePace(out=Quiet())
        os.environ["TTS_POLYPHONE_EDGE_JOBS"] = "abc"
        with self.assertRaises(P.Bad):
            P.EdgePace(out=Quiet())
        with self.assertRaises(P.Bad):
            P.EdgePace(gap=-1, out=Quiet())

    def test_slow_down_and_recover(self):
        t = [0.0]
        pace = P.EdgePace(1, 0.5, 6, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s), out=Quiet())
        P.EDGE_SLOW_BASE = 1.0
        self.assertEqual(pace.interval(), 0.5)
        pace.bad(); self.assertEqual(pace.interval(), 2.0)
        pace.bad(); self.assertEqual(pace.interval(), 4.0)
        for _ in range(10):
            pace.bad()
        self.assertEqual(pace.slow, P.EDGE_SLOW_MAX)
        self.assertEqual(pace.interval(), 1.0 * P.EDGE_SLOW_MAX)
        for _ in range(P.EDGE_RECOVER):
            pace.ok()
        self.assertEqual(pace.slow, P.EDGE_SLOW_MAX / 2)
        for _ in range(P.EDGE_RECOVER * 10):
            pace.ok()
        self.assertEqual((pace.slow, pace.interval()), (1.0, 0.5))
        # 放慢後下一個請求真的要等那麼久
        pace.bad()
        t0 = t[0]
        pace.slot()
        self.assertGreaterEqual(t[0] - t0, 2.0 - 1e-9)

    def test_temporary_block_then_ok(self):
        f = self.use(FakeEdge(fail_first=5))   # 前 5 個請求被擋，之後恢復
        (out, new, fail), pace = self.synth(TEXTS, jobs=2, gap=0.0)
        self.assertEqual((len(out), fail), (20, []))
        self.assertEqual(pace.req_fail, 5)
        t0 = [st for (t, _, _), st in zip(f.texts, f.starts) if t == TEXTS[0]]
        self.assertGreaterEqual(len(t0), 2)
        self.assertGreaterEqual(t0[1] - t0[0], 0.02 - 0.005)  # 同一句的重試有退避（基準 20 ms × 2 的次方）

    def test_consecutive_fail_stops(self):
        f = self.use(FakeEdge(fail_all=True))
        with self.assertRaises(P.EdgeStop) as cm:
            self.synth(TEXTS, jobs=2, gap=0.0, stop=3)
        self.assertEqual(cm.exception.kind, "blocked")
        self.assertIn("稍後重跑會接著做", str(cm.exception))
        # 停下：沒有把 20 句都送完（每句最多 EDGE_TRIES 次；同時 2 句 → 最多 (3 + 1) × 4 次，加上對照句最多 2 次）
        self.assertLessEqual(f.n, (3 + 1) * P.EDGE_TRIES + 2)
        self.assertIn((P.EDGE_CONTROL, P.DEFAULT_VOICE, "+0%"), f.texts)  # 停下前先送對照句確認服務真的擋下
        self.assertFalse(os.listdir(self.cache))

    def test_bad_voice_does_not_stop(self):
        # 這個聲音的句子一律沒有音訊（實測 YunJhe 有些句子連 +0% 都這樣），但對照（預設聲音）有 → 服務正常：不停下，句子算失敗
        V = "zh-TW-YunJheNeural"
        f = self.use(FakeEdge(bad_voices={V}))
        (out, new, fail), pace = self.synth(TEXTS[:10], voice=V, jobs=2, gap=0.0, stop=3)
        self.assertEqual((len(out), sorted(fail)), (0, sorted(TEXTS[:10])))
        self.assertGreaterEqual(sum(t == P.EDGE_CONTROL for t, _, _ in f.texts), 1)
        # 只有部分句子給不出音訊：其他照常
        f = self.use(FakeEdge(bad_texts={TEXTS[11], TEXTS[12], TEXTS[13], TEXTS[14]}))
        (out, new, fail), pace = self.synth(TEXTS[10:20], jobs=1, gap=0.0, stop=3)
        self.assertEqual((len(out), sorted(fail)), (6, sorted(TEXTS[11:15])))

    def test_failed_not_resent_in_same_run(self):
        # 同一個指令裡已經重試到底仍失敗的句子不再重送（media voice 的補送輪、verify 的逐句參考音重複時）
        f = self.use(FakeEdge(bad_texts={TEXTS[0]}))
        (out, new, fail), _ = self.synth(TEXTS[:3], jobs=1, gap=0.0)
        n1 = f.n
        (out2, new2, fail2), _ = self.synth(TEXTS[:3], jobs=1, gap=0.0)
        self.assertEqual((fail, fail2, f.n), ([TEXTS[0]], [TEXTS[0]], n1))
        self.assertEqual(n1, 2 + P.EDGE_TRIES)
        # 一句失敗到底（NoAudioReceived、前一句沒有失敗）不放慢；連著兩句失敗到底才加倍（同一句的重試不疊加）
        self.use(FakeEdge(bad_texts={TEXTS[5]}))
        _, pace = self.synth([TEXTS[5]], jobs=1, gap=0.0)
        self.assertEqual((pace.req_fail, pace.slow), (P.EDGE_TRIES, 1.0))
        P.EDGE_FAILED.clear()
        self.use(FakeEdge(bad_texts={TEXTS[5], TEXTS[6]}))
        _, pace = self.synth([TEXTS[5], TEXTS[6]], jobs=1, gap=0.0)
        self.assertEqual((pace.req_fail, pace.slow), (2 * P.EDGE_TRIES, 2.0))
        # 成功之後的孤立 NoAudioReceived（句子內容的問題）不放慢；成功、失敗交錯也不會一直慢下來
        P.EDGE_FAILED.clear()
        self.use(FakeEdge(bad_texts={TEXTS[i] for i in range(1, 12, 2)}))
        (out, new, fail), pace = self.synth(TEXTS[:12], jobs=1, gap=0.0)
        self.assertEqual((len(out), len(fail), pace.slow, pace.slowed), (7, 5, 1.0, 0))  # 第 1 句前面已經快取

    def test_slow_max_control_restores(self):
        # 放慢到上限時送一句對照：對照正常 → 間隔恢復（這個聲音的失敗句連著出現也不會一直慢）
        V = "zh-TW-YunJheNeural"
        P.EDGE_SLOW_BASE = 0.005
        bad = {TEXTS[i] for i in (0, 1, 2, 3, 4)}
        f = self.use(FakeEdge(bad_texts=bad))
        (out, new, fail), pace = self.synth(TEXTS[:12], voice=V, jobs=1, gap=0.0, stop=6)
        self.assertEqual((len(out), sorted(fail)), (7, sorted(bad)))
        self.assertIn((P.EDGE_CONTROL, P.DEFAULT_VOICE, "+0%"), f.texts)
        self.assertEqual(pace.slow, 1.0)

    def test_intermittent_all_succeed(self):
        self.use(FakeEdge(p_fail=0.2, seed=7))  # 每次 20% 失敗；每句 4 次都失敗的機率 0.16%
        (out, new, fail), pace = self.synth(TEXTS, jobs=2, gap=0.0)
        self.assertEqual((len(out), fail), (20, []))
        self.assertGreater(pace.req_fail, 0)

    def test_unsupported_rate(self):
        V = "zh-TW-YunJheNeural"
        f = self.use(FakeEdge(unsupported=[(V, "+7%")]))
        with self.assertRaises(P.EdgeStop) as cm:
            self.synth(TEXTS[:6], voice=V, rate="+7%", jobs=2, gap=0.0)
        e = cm.exception
        self.assertEqual((e.kind, e.voice, e.rate), ("unsupported", V, "+7%"))
        self.assertEqual(P.EDGE_UNSUPPORTED.get(V), "+7%")
        self.assertLessEqual(sum(r == "+0%" for _, _, r in f.texts), 2)  # 改用 +0% 試：最多同時進行的句數（jobs）次
        # +0% 照常
        (out, new, fail), _ = self.synth(TEXTS[:6], voice=V, rate="+0%", jobs=2, gap=0.0)
        self.assertEqual((len(out), fail), (6, []))
        # 其他聲音的 +7% 照常
        (out, new, fail), _ = self.synth(TEXTS[:3], voice="zh-TW-HsiaoYuNeural", rate="+7%", jobs=2, gap=0.0)
        self.assertEqual(len(out), 3)

    def test_unspeakable_not_sent(self):
        f = self.use(FakeEdge())
        texts = ["……", "？", "\u3000", "——", "", "😀", "正常的一句。"]
        (out, new, fail), _ = self.synth(texts, jobs=2, gap=0.0)
        self.assertEqual(list(out), ["正常的一句。"])
        self.assertEqual(sorted(fail), sorted(texts[:6]))
        self.assertEqual([t for t, _, _ in f.texts], ["正常的一句。"])

    def test_empty_audio_not_cached(self):
        self.use(FakeEdge(empty={TEXTS[0]}))
        (out, new, fail), _ = self.synth(TEXTS[:3], jobs=1, gap=0.0)
        self.assertEqual(fail, [TEXTS[0]])
        self.assertNotIn(TEXTS[0], out)
        self.assertFalse(os.path.exists(os.path.join(self.cache, P.cache_key("zh-TW-HsiaoChenNeural", "+0%", TEXTS[0]) + ".mp3")))

    def test_empty_cache_from_old_version_resynth(self):
        f = self.use(FakeEdge())
        os.makedirs(self.cache)
        k = P.cache_key("zh-TW-HsiaoChenNeural", "+0%", TEXTS[0])
        open(os.path.join(self.cache, k + ".mp3"), "wb").close()  # 1.2.0 會留下的空 mp3
        json.dump({"words": []}, open(os.path.join(self.cache, k + ".json"), "w", encoding="utf-8"))
        (out, new, fail), _ = self.synth(TEXTS[:2], jobs=1, gap=0.0)
        self.assertEqual((len(out), new, fail), (2, 2, []))
        self.assertGreater(os.path.getsize(os.path.join(self.cache, k + ".mp3")), 0)

    def test_rerun_only_missing(self):
        self.use(FakeEdge())
        (out, new, fail), _ = self.synth(TEXTS[:10], jobs=2, gap=0.0)
        f2 = self.use(FakeEdge())
        (out, new, fail), _ = self.synth(TEXTS, jobs=2, gap=0.0)
        self.assertEqual((len(out), new), (20, 10))
        self.assertEqual(sorted(t for t, _, _ in f2.texts), sorted(TEXTS[10:]))

    def test_blocked_then_rerun_resumes(self):
        self.use(FakeEdge())
        (out, _, _), _ = self.synth(TEXTS[:7], jobs=2, gap=0.0)       # 先成功 7 句
        self.use(FakeEdge(fail_all=True))
        with self.assertRaises(P.EdgeStop):
            self.synth(TEXTS, jobs=2, gap=0.0, stop=2)
        P.EDGE_FAILED.clear()   # 稍後重跑＝新的行程
        h = self.use(FakeEdge())
        (out, new, fail), _ = self.synth(TEXTS, jobs=2, gap=0.0)
        self.assertEqual((len(out), new, fail), (20, 13, []))
        self.assertEqual(len(h.texts), 13)

    def test_progress_line(self):
        self.use(FakeEdge())
        buf = []

        class W:
            def write(self, s):
                buf.append(s)

            def flush(self):
                pass
        pace = P.EdgePace(2, 0.0, out=W())
        P.synth_edge(TEXTS[:3], "zh-TW-HsiaoChenNeural", "+0%", self.cache, pace=pace)
        self.assertEqual("".join(buf), "")  # 小批（10 句以下、15 秒內完成）不印，由呼叫端印整體進度
        P.synth_edge(TEXTS[3:15], "zh-TW-HsiaoChenNeural", "+0%", self.cache, pace=pace)
        line = "".join(buf)
        self.assertIn("12/12 句", line)
        self.assertIn("每分鐘", line)
        self.assertIn("剩約", line)


class TestCli(Base):
    def run_core(self, *args, env=None):
        e = dict(os.environ, **(env or {}))
        return subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", os.path.join(SKILL_DIR, "scripts", "polyphone.py")] + list(args),
                              capture_output=True, env=e)

    def test_edge_pace_subcommand(self):
        st = os.path.join(self.tmp, "pace.json")
        t0 = time.time()
        for _ in range(3):
            self.assertEqual(self.run_core("edge-pace", "wait", "--state", st, "--edge-gap", "0.4").returncode, 0)
            self.assertEqual(self.run_core("edge-pace", "ok", "--state", st).returncode, 0)
        self.assertGreaterEqual(time.time() - t0, 0.8)  # 跨行程保留間隔：3 次至少隔 2 × 0.4 秒
        rcs = [self.run_core("edge-pace", "fail", "--state", st, "--edge-stop", "3").returncode for _ in range(3)]
        self.assertEqual(rcs, [0, 0, 75])
        js = json.load(open(st, encoding="utf-8"))
        self.assertGreater(js["slow"], 1)
        p = self.run_core("edge-pace", "fail", "--state", st, env={"TTS_POLYPHONE_EDGE_STOP": "x"})
        self.assertEqual(p.returncode, 2)

    def test_edge_cli_run(self):
        # 假 CLI：前 2 次失敗（exit 1、沒有檔），第 3 次寫出 mp3
        cnt = os.path.join(self.tmp, "n.txt")
        fake = os.path.join(self.tmp, "fake_cli.py")
        with open(fake, "w", encoding="utf-8") as f:
            f.write("import sys\np=%r\nn=int(open(p).read()) if __import__('os').path.exists(p) else 0\nopen(p,'w').write(str(n+1))\n"
                    "a=sys.argv\nout=a[a.index('--write-media')+1]\n"
                    "if n<2:\n    sys.stderr.write('NoAudioReceived: No audio was received.\\n'); sys.exit(1)\n"
                    "open(out,'wb').write(b'ID3x')\n" % cnt)
        out = os.path.join(self.tmp, "o.mp3")
        pace = P.EdgePace(1, 0.0, 3, out=Quiet())
        ok, msg = P.edge_cli_run([sys.executable, "-I", "-B", fake, "-f", "x.txt"], out, pace=pace)
        self.assertTrue(ok, msg)
        self.assertEqual((pace.sent, pace.req_fail), (3, 2))
        # 一直失敗 → 不成功、訊息有最後的錯誤
        os.remove(out)
        open(cnt, "w").write("-100")
        ok, msg = P.edge_cli_run([sys.executable, "-I", "-B", fake, "-f", "x.txt"], out, pace=P.EdgePace(1, 0.0, 1, out=Quiet()))
        self.assertFalse(ok)
        self.assertIn("No audio", msg)
        self.assertIn("稍後重跑", msg)
        self.assertFalse(os.path.exists(out))


SKILL_DIR = SKILL

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("-v", action="store_true")
    a, rest = ap.parse_known_args()
    SKILL_DIR = os.path.abspath(a.skill)
    P = load(SKILL_DIR)
    r = unittest.main(argv=[sys.argv[0]] + rest, verbosity=2 if a.v else 1, exit=False).result
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if r.wasSuccessful() else "FAIL", r.testsRun, len(r.failures) + len(r.errors)))
    sys.exit(0 if r.wasSuccessful() else 1)
