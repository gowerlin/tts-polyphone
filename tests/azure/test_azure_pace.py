#!/usr/bin/env python3
"""tts-polyphone 1.2.1：Azure 合成走配速層（AzurePace）的測試——只連本機假 Azure 伺服器（fake_azure.py），不連真 Azure

  python -X utf8 -I -B TTS-Polyphone-Skill/tests/azure/test_azure_pace.py [--skill <版本目錄>]

涵蓋：方案別預設（f0／s0、環境變數、參數錯誤）、經 polyphone.py 載入的 azure 模組自動接上配速層、最短間隔、
429＋Retry-After 照等、連續 5xx 放慢、並行超限（假伺服器同時超過 1 個就回 429）時 F0 預設一次一個、F0 每月額度提醒。
"""
import argparse, importlib.util, os, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
from fake_azure import FakeAzure  # noqa: E402

SKILL = os.path.join(HERE, "..", "..", "tts-polyphone-v1.2.1")
K1 = "TESTKEY3pppp4444qqqq5555rrrr6666"
RESULTS = []
SSML = '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW"><voice name="zh-TW-HsiaoChenNeural">%s</voice></speak>'


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def load_core(skill):
    spec = importlib.util.spec_from_file_location("poly_pace_%d" % time.time_ns(), os.path.join(skill, "scripts", "polyphone.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    sys.modules.pop("tts_polyphone_azure", None)
    return m


def clear_env():
    for k in list(os.environ):
        if k.startswith("TTS_POLYPHONE_AZURE_"):
            os.environ.pop(k)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default=SKILL)
    a = ap.parse_args()
    skill = os.path.abspath(a.skill)
    tmp = tempfile.mkdtemp(prefix="t-azpace-")
    os.environ["TTS_POLYPHONE_HOME"] = os.path.join(tmp, "home")
    clear_env()
    C = load_core(skill)

    # 方案別預設
    f0, s0 = C.AzurePace(), C.AzurePace("s0")
    rec("方案預設：f0（保守）＝同時 1、間隔 3.2 秒（官方 F0 每 60 秒 20 次）；s0＝同時 4、間隔 0.05 秒（官方 S0 預設 30 TPS 以下）",
        (f0.plan, f0.jobs, f0.gap) == ("f0", 1, 3.2) and (s0.plan, s0.jobs, s0.gap) == ("s0", 4, 0.05), (f0.summary(), s0.summary()))
    rec("F0 的間隔換算每分鐘不超過 20 次", 60 / f0.gap <= 20)
    os.environ["TTS_POLYPHONE_AZURE_PLAN"] = "s0"
    rec("環境變數 TTS_POLYPHONE_AZURE_PLAN=s0 → s0", C.AzurePace().plan == "s0")
    os.environ["TTS_POLYPHONE_AZURE_GAP"] = "0.2"
    rec("環境變數 TTS_POLYPHONE_AZURE_GAP 覆寫方案的間隔", C.AzurePace().gap == 0.2)
    os.environ["TTS_POLYPHONE_AZURE_PLAN"] = "x1"
    try:
        C.AzurePace(); bad = False
    except C.Bad as e:
        bad = "f0" in str(e)
    rec("方案寫錯 → 明確錯誤（寫 f0／s0）", bad)
    clear_env()

    srv = FakeAzure(K1).start()
    try:
        os.environ["TTS_POLYPHONE_AZURE_ENDPOINT"] = srv.url
        az = C.azure_module()
        rec("經 polyphone.py 載入的 azure 模組接上配速層（PACE_FACTORY）", az.PACE_FACTORY is C.azure_pace)
        cred = az.Cred(K1, "eastasia", "t")

        # 最短間隔
        pace = C.AzurePace("f0", gap=0.3)
        n = len(srv.log)
        t = []
        for i in range(4):
            az.synth(SSML % ("第%d句。" % i), cred, pace=pace)
            t.append(time.monotonic())
        gaps = [b - a for a, b in zip(t, t[1:])]
        rec("最短間隔：相鄰兩次請求至少隔設定的秒數（0.3 秒）", min(gaps) >= 0.3 - 0.02 and len(srv.log) - n == 4, [round(x, 3) for x in gaps])

        # 429＋Retry-After 照等
        srv.control.update(synth_fail=[429], retry_after="1.5")
        pace = C.AzurePace("s0", gap=0.0)
        n = len(srv.log)
        t0 = time.monotonic()
        wav = az.synth(SSML % "等一下再送。", cred, pace=pace)
        el = time.monotonic() - t0
        rec("429＋Retry-After 1.5 秒 → 至少等 1.5 秒再送、成功（共 2 次請求）", wav[:4] == b"RIFF" and el >= 1.5 - 0.02
            and [e["result"] for e in srv.log[n:]] == [429, 200], round(el, 2))
        srv.control.update(synth_fail=[429], retry_after="999")
        pace = C.AzurePace("s0", gap=0.0, clock=time.monotonic)
        slept = []
        pace.sleep = lambda s: slept.append(s)
        az.synth(SSML % "等太久。", cred, pace=pace)
        rec("Retry-After 太大（999 秒）→ 最多照等 %g 秒" % C.AZURE_RETRY_AFTER_MAX, slept and max(slept) <= C.AZURE_RETRY_AFTER_MAX + 0.01, slept)

        # 連續 5xx → 放慢
        srv.control.update(synth_fail=[500, 503, 500], retry_after="0")
        pace = C.AzurePace("s0", gap=0.0)
        C.EDGE_SLOW_BASE, base0 = 0.05, C.EDGE_SLOW_BASE
        n = len(srv.log)
        t = []
        orig = pace._take

        def take():
            t.append(time.monotonic())
            return orig()
        pace._take = take
        wav = az.synth(SSML % "連續錯誤。", cred, pace=pace)
        C.EDGE_SLOW_BASE = base0
        gaps = [b - a for a, b in zip(t, t[1:])]
        rec("連續 5xx：每失敗一次間隔加倍（放慢），最後成功", wav[:4] == b"RIFF" and len(gaps) == 3 and gaps[1] > gaps[0] and gaps[2] > gaps[1]
            and pace.req_fail == 3, [round(x, 3) for x in gaps])
        srv.control.update(synth_fail=[500] * 20)
        try:
            az.synth(SSML % "一直錯。", cred, pace=C.AzurePace("s0", gap=0.0))
            ok5 = False
        except az.AzureError as e:
            ok5 = e.code == "server"
        srv.control.update(synth_fail=[])
        rec("一直 5xx：重試 %d 次後停下、寫 server 原因（不會無限重試）" % az.RETRIES, ok5)

        # 並行超限：假伺服器同時超過 1 個就回 429；F0 預設一次一個 → 不會撞到
        srv.control.update(max_concurrent=1, delay=0.15)
        C.AZ_PACE = None
        os.environ["TTS_POLYPHONE_AZURE_GAP"] = "0"   # 只看同時數（F0 預設 jobs 1）
        pace = C.azure_pace("f0")
        res, n = [], len(srv.log)

        def work(i):
            res.append(az.synth(SSML % ("並行第%d句。" % i), cred, pace=pace)[:4])
        th = [threading.Thread(target=work, args=(i,)) for i in range(3)]
        for x in th:
            x.start()
        for x in th:
            x.join()
        r429 = sum(1 for e in srv.log[n:] if e["result"] == 429)
        rec("並行超限：F0 預設一次一個 → 三個執行緒同時送也沒有 429（假伺服器同時 > 1 就回 429）",
            res == [b"RIFF"] * 3 and r429 == 0 and srv.max_active <= 1, (r429, srv.max_active))
        srv.control.update(max_concurrent=0, delay=0.0)
        clear_env()
        os.environ["TTS_POLYPHONE_AZURE_ENDPOINT"] = srv.url
    finally:
        srv.stop()

    # F0 額度提醒
    est_lo = az.estimate(1000, 2000)
    est_hi = az.estimate(300000, 230000)
    est_over = az.estimate(400000, 300000)
    n1, n2, n3, n4 = (az.free_quota_note(est_lo, "f0"), az.free_quota_note(est_hi, "f0"), az.free_quota_note(est_over, "f0"),
                      az.free_quota_note(est_hi, "s0"))
    rec("F0 額度提醒：遠低於每月額度 → 不提醒；接近（≥ 80%）→「接近每月額度」；超過 →「已超過每月額度」；S0 不提醒",
        n1 is None and n2 and "接近每月額度" in n2 and n3 and "已超過每月額度" in n3 and n4 is None, (n2, n3))
    rec("F0 額度提醒寫明只提醒、超過時會怎樣（429、停下、重跑接著做）", n3 and "429" in n3 and "接著做" in n3)

    ok = sum(x for _, x in RESULTS)
    print("RESULT: %s（%d 項，失敗 %d）" % ("PASS" if ok == len(RESULTS) else "FAIL", len(RESULTS), len(RESULTS) - ok))
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
