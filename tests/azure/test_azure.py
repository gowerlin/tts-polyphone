#!/usr/bin/env python3
"""tts-polyphone 1.2.0 Azure 測試（不連真 Azure：本機假伺服器 fake_azure.py＋假金鑰；暫存的 TTS_POLYPHONE_HOME）

  python -X utf8 -I -B TTS-Polyphone-Skill/tests/azure/test_azure.py --skill <版本目錄> --tmp <暫存> [--fixture <素材>]

- 金鑰儲存：Windows DPAPI（存、讀、刪；PowerShell 5.1／7 ↔ Python 雙向互通）、macOS 鑰匙圈（模擬的 security 指令：Python 與 bash 兩邊、
  1.1.x 明碼檔的搬移、金鑰不出現在命令列參數）、Linux 權限 600 的檔（流程；Windows 檔案系統驗不了權限位元）、讀取順序（環境變數 → 共用區）、
  共用區不能在 skill 目錄或 git repo 裡、status 不解密
- 連線：檢查（換權杖＋聲音清單；401／403／區域不對／連不上／逾時各有原因）、聲音清單（取不到用內建）、合成的 429／5xx／逾時退避重試、401 不重試
- CLI：polyphone.py azure status／set（先檢查、通過才存，不通過舊的不動；--keep-key 只改區域）／remove／check／voices；輸出不含金鑰
- --fixture（素材：fx-base.mp4／.srt、fx-audio.m4a／.srt、<檔名>.detect.tsv；要 uv 的 librosa）：media fix --mode c --engine azure 的整條流程——
  預覽不連網不讀金鑰、字數與預估費用；合成、時間對齊、--no-extend、--narration-only、只重產有變的段、429／5xx 重試、中斷續做、
  --azure-key-stdin、--azure-max-chars、沒有金鑰 exit 5；輸出只在 fixed/、原檔 SHA 不變；自驗結果寫進 fix/report/verify.tsv
"""
import argparse, glob, hashlib, importlib.util, json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fake_azure import FakeAzure  # noqa: E402

RESULTS = []
K1 = "TESTKEY1aaaa2222bbbb3333cccc4444"      # 假金鑰（假伺服器認得）
K2 = "TESTKEY2zzzz9999yyyy8888xxxx7777"      # 假金鑰（假伺服器不認得 → 401）
UV = ["uv", "run", "--no-project", "--python", "3.12", "--with", "edge-tts==7.3.1", "--with", "librosa", "python"]


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def load_az(skill):
    spec = importlib.util.spec_from_file_location("az_test_%d" % time.time_ns(), os.path.join(skill, "scripts", "azure_tts.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Env:
    """暫存的共用區與環境變數（每段測試一份）"""

    def __init__(self, tmp, name, **extra):
        self.home = os.path.join(tmp, name)
        os.makedirs(self.home, exist_ok=True)
        self.saved = {k: os.environ.get(k) for k in ("TTS_POLYPHONE_HOME", "TTS_POLYPHONE_PLATFORM", "TTS_POLYPHONE_SECURITY", "FAKE_SECURITY_STORE",
                                                       "FAKE_SECURITY_ARGV", "AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION", "TTS_POLYPHONE_AZURE_ENDPOINT",
                                                       "TTS_POLYPHONE_AZURE_BACKOFF")}
        self.extra = dict({"TTS_POLYPHONE_HOME": self.home}, **extra)

    def __enter__(self):
        for k in self.saved:
            os.environ.pop(k, None)
        os.environ.update({k: v for k, v in self.extra.items() if v is not None})
        return self

    def __exit__(self, *a):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run(args, env=None, stdin=None, py=None):
    e = dict(os.environ)
    e.update(env or {})
    p = subprocess.run((py or [sys.executable]) + ["-X", "utf8", "-I", "-B"] + args, capture_output=True, env=e, input=stdin)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def ps(skill, home, script, key, exe="powershell.exe"):
    full = ". '%s'; %s" % (os.path.join(skill, "scripts", "azure-key-store.ps1"), script)
    p = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", full], capture_output=True,
                       env=dict(os.environ, TTS_POLYPHONE_HOME=home, TTS_T_K=key), timeout=120)
    return p.stdout.decode("utf-8", "replace").strip()


PS_SAVE = "Save-TtsAzureKey -Key (ConvertTo-SecureString $env:TTS_T_K -AsPlainText -Force) -Region 'japaneast'; 'SAVED'"
PS_READ = ("$k = Get-TtsStoredKey; if ($null -eq $k) { 'NOKEY' } else { $p = [Runtime.InteropServices.Marshal]::PtrToStringBSTR("
           "[Runtime.InteropServices.Marshal]::SecureStringToBSTR($k)); if ($p -eq $env:TTS_T_K) { 'MATCH' } else { 'NOMATCH' } }")


def key_store_windows(skill, tmp):
    with Env(tmp, "home-win") as E:
        az = load_az(skill)
        rec("Windows：存法＝DPAPI", az.platform() == "windows" and az.store_kind() == "dpapi")
        az.save_key(K1)
        az.save_settings(region="eastasia", voice="zh-TW-YunJheNeural")
        raw = open(os.path.join(E.home, az.KEY_DPAPI), "rb").read()
        rec("DPAPI：存成十六進位文字（與 ConvertFrom-SecureString 同格式），檔裡沒有明碼（ASCII／UTF-16）", raw.isascii() and K1.encode() not in raw
            and K1.encode("utf-16-le") not in bytes.fromhex(raw.decode()) and raw[:8] == b"01000000")
        k, kind = az.load_stored()
        rec("DPAPI：Python 存 → Python 讀回相同", k == K1 and kind == "dpapi")
        for exe in ("powershell.exe", "pwsh.exe"):
            if shutil.which(exe):
                rec("互通：Python 存的 DPAPI 檔，PowerShell %s 讀得到" % ("5.1" if exe.startswith("powershell") else "7"), ps(skill, E.home, PS_READ, K1, exe) == "MATCH")
        for exe, kk in (("powershell.exe", K2), ("pwsh.exe", K1)):
            if shutil.which(exe):
                out = ps(skill, E.home, PS_SAVE, kk, exe)
                k, _ = az.load_stored()
                rec("互通：PowerShell %s（set-azure-key 用的 Save-TtsAzureKey）存的，Python 讀得到；區域也讀得到" % ("5.1" if exe.startswith("powershell") else "7"),
                    out == "SAVED" and k == kk and az.stored_region() == "japaneast")
        st = az.status()
        rec("status：已設定、來源 DPAPI、區域、預設聲音；不含金鑰", st["key_set"] and st["source"] == "dpapi" and st["region"] == "japaneast"
            and st["voice"] == "zh-TW-YunJheNeural" and K1 not in json.dumps(st) and K2 not in json.dumps(st))
        os.environ["AZURE_SPEECH_KEY"] = K2
        c = az.resolve()
        st = az.status()
        rec("讀取順序：環境變數 AZURE_SPEECH_KEY 優先（status 寫明環境變數，共用區仍標已存）", c.key == K2 and c.source == "env" and st["source"] == "env"
            and st["env_key"] and st["stored"] == "dpapi")
        os.environ.pop("AZURE_SPEECH_KEY")
        c = az.resolve()
        rec("讀取順序：沒有環境變數 → 共用區（DPAPI）；repr 不含金鑰", c.source == "dpapi" and c.region == "japaneast" and K1 not in repr(c) and K2 not in repr(c))
        rec("非互動找不到金鑰 → None（呼叫端 exit 5）", (az.remove_key() and az.resolve(prompt=True) is None))
        rec("刪除：DPAPI 檔、區域、預設聲音都刪掉", not any(os.path.exists(os.path.join(E.home, n)) for n in (az.KEY_DPAPI, az.REGION_FILE, az.VOICE_FILE)))
        with open(os.path.join(E.home, az.KEY_DPAPI), "w") as f:
            f.write("01000000ffff")
        try:
            az.load_stored()
            bad = False
        except az.KeyStoreError as e:
            bad = "解不開" in str(e)
        rec("DPAPI 解不開（壞檔、換了機器或使用者）→ 寫原因，不當成有金鑰", bad)
        os.remove(os.path.join(E.home, az.KEY_DPAPI))
    for where, h in (("skill 安裝目錄", os.path.join(skill, "x-home")), ("git repo", os.path.join(os.path.dirname(skill), "x-home"))):
        with Env(tmp, "home-x", TTS_POLYPHONE_HOME=h):
            az = load_az(skill)
            try:
                az.home()
                ok = False
            except az.KeyStoreError as e:
                ok = where in str(e) or ("repo" in str(e) and where == "git repo")
            rec("共用區不能在%s裡（金鑰不能被重裝覆蓋、不能進 repo）" % where, ok)


def fake_sec_env(tmp, name):
    st = os.path.join(tmp, name + "-keychain.json")
    lg = os.path.join(tmp, name + "-argv.log")
    for p in (st, lg):
        if os.path.exists(p):
            os.remove(p)
    return st, lg


def key_store_mac(skill, tmp):
    st, lg = fake_sec_env(tmp, "mac")
    with Env(tmp, "home-mac", TTS_POLYPHONE_PLATFORM="darwin", TTS_POLYPHONE_SECURITY=os.path.join(HERE, "fake_security.py"),
             FAKE_SECURITY_STORE=st, FAKE_SECURITY_ARGV=lg) as E:
        az = load_az(skill)
        old = os.path.join(E.home, az.KEY_FILE)
        with open(old, "w") as f:      # 1.1.x 存的明碼檔
            f.write(K2)
        s = az.status()
        rec("macOS（模擬）：1.1.x 的明碼檔 → status 標「要搬」、來源＝檔案", s["migrate"] and s["source"] == "file" and s["store_kind"] == "keychain")
        import io
        err = io.StringIO()
        c = az.resolve(prompt=False, err=err)
        rec("macOS：非互動讀到舊檔 → 照用並提示搬進鑰匙圈（不自己搬）", c.key == K2 and "migrate" in err.getvalue() and os.path.exists(old))
        moved = az.migrate()
        k, kind = az.load_stored()
        rec("macOS：同意搬 → 存進鑰匙圈、讀回相同才刪舊檔", moved and kind == "keychain" and k == K2 and not os.path.exists(old) and not az.migrate_pending())
        az.save_key(K1)
        k, kind = az.load_stored()
        rec("macOS：存新金鑰 → 鑰匙圈（-U 覆寫）、沒有寫明碼檔", k == K1 and kind == "keychain" and not os.path.exists(old))
        argv = open(lg, encoding="utf-8").read()
        rec("macOS：金鑰沒有出現在 security 的命令列參數（經 stdin 給 security -i）", K1 not in argv and K2 not in argv and '"-i"' in argv)
        az.remove_key()
        rec("macOS：刪除 → 鑰匙圈也清掉", az.load_stored() == (None, None) and json.load(open(st, encoding="utf-8")) == {})
        # bash 版（set-azure-key.sh／azure-key-store.sh）與 Python 讀寫同一個鑰匙圈項目
        bash = shutil.which("bash")
        if bash:
            sec = os.path.join(tmp, "fake-security.sh")
            with open(sec, "w", newline="\n") as f:
                f.write('#!/usr/bin/env bash\nexec "%s" -X utf8 -I -B "%s" "$@"\n' % (sys.executable.replace("\\", "/"), os.path.join(HERE, "fake_security.py").replace("\\", "/")))
            lib = os.path.join(skill, "scripts", "azure-key-store.sh").replace("\\", "/")
            be = dict(os.environ, TTS_POLYPHONE_UNAME="Darwin", TTS_POLYPHONE_SECURITY_CMD="bash " + sec.replace("\\", "/"), TTS__KEY=K1, USER=az._account())
            p = subprocess.run([bash, "-c", '. "%s"; tts_save_key eastasia && tts_kc_read' % lib], capture_output=True, env=be)
            k, kind = az.load_stored()
            rec("macOS：bash 版存進鑰匙圈 → Python 讀得到（同一個項目）", p.returncode == 0 and kind == "keychain" and k == K1, p.stderr.decode("utf-8", "replace")[-200:])
            with open(old, "w") as f:
                f.write(K2)
            az.remove_key()
            with open(old, "w") as f:
                f.write(K2)
            p = subprocess.run([bash, os.path.join(skill, "scripts", "set-azure-key.sh").replace("\\", "/"), "--migrate"], capture_output=True, env=be)
            k, kind = az.load_stored()
            rec("macOS：set-azure-key.sh --migrate 搬進鑰匙圈、刪舊檔", p.returncode == 0 and kind == "keychain" and k == K2 and not os.path.exists(old),
                p.stdout.decode("utf-8", "replace").strip()[-80:])
            p = subprocess.run([bash, os.path.join(skill, "scripts", "set-azure-key.sh").replace("\\", "/"), "--status"], capture_output=True, env=be)
            rec("macOS：set-azure-key.sh --status 寫「已設定（鑰匙圈）」", "已設定（鑰匙圈）" in p.stdout.decode("utf-8", "replace"))
            az.remove_key()


def key_store_linux(skill, tmp):
    with Env(tmp, "home-linux", TTS_POLYPHONE_PLATFORM="linux") as E:
        az = load_az(skill)
        az.save_key(K1)
        k, kind = az.load_stored()
        p = os.path.join(E.home, az.KEY_FILE)
        s = az.status()
        rec("Linux（模擬）：存成 azure-speech.key（建立時權限 0600；Windows 檔案系統驗不了權限位元）、status 寫「沒有加密」", kind == "file" and k == K1
            and os.path.isfile(p) and "沒有加密" in s["store_note"] and s["encrypted"] is False)
        bash = shutil.which("bash")
        if bash:
            be = dict(os.environ, TTS_POLYPHONE_UNAME="Linux", TTS__KEY=K2)
            lib = os.path.join(skill, "scripts", "azure-key-store.sh").replace("\\", "/")
            r = subprocess.run([bash, "-c", '. "%s"; tts_save_key westus2' % lib], capture_output=True, env=be)
            k, kind = az.load_stored()
            rec("Linux：bash 版存的檔，Python 讀得到（同一個檔、同一個區域檔）", r.returncode == 0 and k == K2 and az.stored_region() == "westus2")
        az.remove_key()


def connection(skill, tmp):
    srv = FakeAzure(K1).start()
    with Env(tmp, "home-conn", TTS_POLYPHONE_AZURE_ENDPOINT=srv.url, TTS_POLYPHONE_AZURE_BACKOFF="0.02"):
        az = load_az(skill)
        ok = az.check(az.Cred(K1, "eastasia", "t"))
        rec("檢查連線：換權杖＋聲音清單（zh-TW 3 個）→ 通過；結果不含金鑰", ok["ok"] and len(ok["voices"]) == 3 and K1 not in json.dumps(ok))
        r = az.check(az.Cred(K2, "eastasia", "t"))
        rec("檢查連線：401 → auth、寫「金鑰錯，或金鑰與區域不符」", not r["ok"] and r["code"] == "auth" and "金鑰錯" in r["reason"])
        srv.control["auth"] = 403
        r = az.check(az.Cred(K1, "eastasia", "t"))
        srv.control["auth"] = "ok"
        rec("檢查連線：403 → forbidden", r["code"] == "forbidden")
        srv.control["region_404"] = True
        r = az.check(az.Cred(K1, "eastasia", "t"))
        vs, src = az.voices(az.Cred(K1, "eastasia", "t"))
        srv.control["region_404"] = False
        rec("檢查連線：404 → region（區域不對）；聲音清單取不到 → 內建清單", r["code"] == "region" and "區域不對" in r["reason"] and src == "builtin" and len(vs) == 3)
        n = len(srv.log)
        srv.control["synth_fail"] = [429, 500, 503]
        wav = az.synth('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW"><voice name="zh-TW-HsiaoChenNeural">測試。</voice></speak>',
                       az.Cred(K1, "eastasia", "t"))
        rec("合成：429、500、503 退避重試後成功（共 4 次請求）", wav[:4] == b"RIFF" and [e["result"] for e in srv.log[n:]] == [429, 500, 503, 200])
        srv.control["synth_fail"] = [500] * 9
        try:
            az.synth('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW"><voice name="v">一。</voice></speak>', az.Cred(K1, "e", "t"))
            ok2 = False
        except az.AzureError as e:
            ok2 = e.code == "server"
        srv.control["synth_fail"] = []
        rec("合成：重試 %d 次仍是 5xx → 停下、寫 server 原因" % az.RETRIES, ok2)
        n = len(srv.log)
        try:
            az.synth('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW"><voice name="v">一。</voice></speak>', az.Cred(K2, "e", "t"))
            ok3 = False
        except az.AzureError as e:
            ok3 = e.code == "auth" and len(srv.log) - n == 1
        rec("合成：401 不重試（只送 1 次）", ok3)
        srv.control.update(synth_fail=["timeout"], timeout_sleep=2.5)
        n = len(srv.log)
        wav = az.synth('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW"><voice name="v">一。</voice></speak>', az.Cred(K1, "e", "t"),
                       timeout=1.0)
        rec("合成：逾時 → 重試後成功", wav[:4] == b"RIFF" and len(srv.log) - n == 2)
        try:
            az.synth('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW"><voice name="v"><phoneme alphabet="sapi" ph="xing2">行</phoneme></voice></speak>',
                     az.Cred(K1, "e", "t"))
            ok4 = False
        except az.AzureError as e:
            ok4 = e.code == "bad_request"
        rec("合成：SSML 的 phoneme 不是注音 → 假伺服器 400 → bad_request（不重試）", ok4)
    srv.stop()
    with Env(tmp, "home-conn2", TTS_POLYPHONE_AZURE_ENDPOINT="http://127.0.0.1:9"):
        az = load_az(skill)
        r = az.check(az.Cred(K1, "eastasia", "t"), timeout=3)
        rec("檢查連線：連不上 → network（寫「連不上」）", r["code"] == "network" and "連不上" in r["reason"])
    with Env(tmp, "home-conn3", TTS_POLYPHONE_AZURE_ENDPOINT="http://example.com"):
        az = load_az(skill)
        try:
            az.urls("eastasia")
            ok5 = False
        except az.AzureError:
            ok5 = True
        rec("端點只接受 https 或本機的 http（測試變數不能指到別的 http 主機）", ok5)


def cli(skill, tmp):
    srv = FakeAzure(K1).start()
    py = os.path.join(skill, "scripts", "polyphone.py")
    with Env(tmp, "home-cli", TTS_POLYPHONE_AZURE_ENDPOINT=srv.url, TTS_POLYPHONE_AZURE_BACKOFF="0.02") as E:
        dp = os.path.join(E.home, "azure-speech.key.dpapi")
        rc, out, _ = run([py, "azure", "set", "--stdin-json", "--json"], stdin=json.dumps({"key": K2, "region": "eastasia"}).encode())
        rec("CLI set：檢查不通過（401）→ exit 1、沒有存、輸出不含金鑰", rc == 1 and not os.path.exists(dp) and K2 not in out and '"auth"' in out, out[:80])
        rc, out, _ = run([py, "azure", "set", "--stdin-json", "--json"], stdin=json.dumps({"key": K1, "region": "eastasia", "voice": "zh-TW-HsiaoYuNeural"}).encode())
        rec("CLI set：檢查通過 → 已儲存（DPAPI）", rc == 0 and os.path.exists(dp) and '"saved": true' in out and K1 not in out, out[:80])
        b = open(dp, "rb").read()
        rc, out, _ = run([py, "azure", "set", "--keep-key", "--region", "japaneast", "--json"])
        rec("CLI set --keep-key：只改區域（用已存的金鑰檢查）→ 區域改了、金鑰檔不變", rc == 0 and open(dp, "rb").read() == b
            and open(os.path.join(E.home, "azure-speech.region"), encoding="utf-8").read().strip() == "japaneast", out[:80])
        rc, out, _ = run([py, "azure", "status"])
        rec("CLI status：已設定（DPAPI）、區域、預設聲音、存法", rc == 0 and "已設定（來源：DPAPI）" in out and "japaneast" in out and "HsiaoYu" in out and K1 not in out)
        rc, out, _ = run([py, "azure", "check"], stdin=b"")
        rec("CLI check：只顯示區域、金鑰來源、結果", rc == 0 and "區域 japaneast" in out and "DPAPI" in out and "RESULT: PASS" in out and K1 not in out, out.strip()[-60:])
        rc, out, _ = run([py, "azure", "voices", "--json"], stdin=b"")
        rec("CLI voices：zh-TW 聲音（從 Azure 取）", rc == 0 and '"source": "azure"' in out and "zh-TW-YunJheNeural" in out)
        rc, out, _ = run([py, "azure", "check"], env={"AZURE_SPEECH_KEY": K2}, stdin=b"")
        rec("CLI check：環境變數優先（金鑰錯 → FAIL、exit 1，寫原因）", rc == 1 and "環境變數" in out and "FAIL" in out, out.strip()[-60:])
        rc, out, _ = run([py, "azure", "set"], stdin=b"")
        rec("CLI set：非互動（stdin 不是終端機）→ exit 5、不等輸入", rc == 5, out.strip()[:60])
        rc, out, _ = run([py, "azure", "remove"])
        rec("CLI remove：刪掉", rc == 0 and not os.path.exists(dp))
        rc, out, _ = run([py, "azure", "check", "--json"], stdin=b"")
        rec("CLI check：沒有金鑰（非互動）→ exit 5", rc == 5)
    srv.stop()


def fixture_dir(fx, dest, skill, home):
    os.makedirs(dest)
    for n in ("fx-base.mp4", "fx-base.srt", "fx-audio.m4a", "fx-audio.srt"):
        shutil.copyfile(os.path.join(fx, n), os.path.join(dest, n))
    py = os.path.join(skill, "scripts", "polyphone.py")
    for n in ("fx-base.mp4", "fx-audio.m4a"):
        run([py, "media", "import", os.path.join(dest, n)], env={"TTS_POLYPHONE_HOME": home})
    for s in ("fx-base", "fx-audio"):
        d = os.path.join(dest, ".tts-polyphone", "media", s, "report")
        os.makedirs(d, exist_ok=True)
        shutil.copyfile(os.path.join(fx, s + ".detect.tsv"), os.path.join(d, "detect.tsv"))


def seg_rows(p):
    lines = [ln.split("\t") for ln in open(p, encoding="utf-8").read().splitlines() if ln and not ln.startswith("#")]
    return [dict(zip(lines[0], x)) for x in lines[1:]]


def media_c(skill, tmp, fx):
    srv = FakeAzure(K1, {"行": "ㄒㄧㄥˊ"}).start()
    py = os.path.join(skill, "scripts", "polyphone.py")
    with Env(tmp, "home-c", TTS_POLYPHONE_AZURE_ENDPOINT=srv.url, TTS_POLYPHONE_AZURE_BACKOFF="0.02") as E:
        dest = os.path.join(tmp, "c-work")
        fixture_dir(fx, dest, skill, E.home)
        orig = {n: sha(os.path.join(dest, n)) for n in os.listdir(dest) if os.path.isfile(os.path.join(dest, n))}
        mp4 = os.path.join(dest, "fx-base.mp4")
        base = [py, "media", "fix", mp4, "--mode", "c", "--engine", "azure"]
        # 預覽：沒有金鑰也能跑、不連網、不讀金鑰
        rc, out, _ = run(base + ["--dry-run"])
        pj = json.load(open(os.path.join(dest, ".tts-polyphone", "media", "fx-base", "fx-base.fix-preview.json"), encoding="utf-8"))
        md = open(os.path.join(dest, ".tts-polyphone", "media", "fx-base", "fx-base.fix-preview.md"), encoding="utf-8").read()
        azp = pj.get("azure") or {}
        rec("C 預覽（--dry-run）：沒有金鑰也能預覽、沒有連網（假伺服器 0 次）；段數、請求、字數、預估費用（寫明估計）、金鑰未設定",
            rc == 0 and not srv.log and azp.get("segments") == 2 and azp.get("send_text_chars", 0) > 132 and azp["estimate"]["note"].startswith("估計")
            and "預估費用" in md and "未設定" in md and "US$" in out, out.strip().splitlines()[-1][:120] if out.strip() else "")
        rc, out, _ = run(base, py=UV)
        rec("C：沒有金鑰（非互動）→ exit 5、沒有送任何請求", rc == 5 and not srv.synth_requests(), out.strip()[:80])
        rc, out, _ = run([py, "azure", "set", "--stdin-json"], stdin=json.dumps({"key": K1, "region": "eastasia"}).encode())
        rc, out, _ = run(base + ["--azure-max-chars", "100"], py=UV)
        rec("C：--azure-max-chars 不夠 → exit 2、沒有送任何請求", rc == 2 and not srv.synth_requests() and "沒有送出任何請求" in out, out.strip()[:80])
        # 中斷續做：第 3 次請求起連續 5xx（超過重試）→ exit 3；再跑從已完成的接著做
        n0 = len(srv.synth_requests())
        # 讓前 2 次成功，之後 5 次 500：假伺服器的 synth_fail 依序套用（None＝正常）
        srv.control["synth_fail"] = [None, None] + [500] * 5
        rc, out, err = run(base, py=UV)
        r1 = srv.synth_requests()[n0:]
        ok_sent = [e for e in r1 if e["result"] == 200]
        rec("C 中斷：第 3 次請求起一直 5xx（超過重試）→ exit 3、寫原因與「重跑會接著做」、沒有產出", rc == 3 and "接著做" in out
            and not os.path.isdir(os.path.join(dest, "fixed")) and len(ok_sent) == 2, out.strip()[-120:])
        cache = os.path.join(dest, ".tts-polyphone", "cache", "azure")
        n_cache = len(glob.glob(os.path.join(cache, "*.json")))
        n1 = len(srv.synth_requests())
        srv.control["synth_fail"] = [429, 503]
        t0 = time.time()
        rc, out, err = run(base, py=UV)
        r2 = srv.synth_requests()[n1:]
        ss = [e.get("ssml") for e in r2 if e["result"] == 200]
        done_before = {e.get("ssml") for e in ok_sent}
        rec("C 續做：已完成的 %d 段不再送；429、503 退避重試；完成（exit 0／1）" % n_cache, rc in (0, 1) and not (set(ss) & done_before)
            and [e["result"] for e in r2[:3]] == [429, 503, 200] and "OK media fix" in out, "%s %.0f 秒" % (out.strip().splitlines()[-2][:150] if out.strip() else err[-300:], time.time() - t0))
        fixed = os.path.join(dest, "fixed")
        outs = sorted(os.listdir(fixed)) if os.path.isdir(fixed) else []
        rec("C 輸出：只在 fixed/（成品影片、新字幕、SSML、條目對照、句子表、修正計畫、段落表、報告）", all(x in outs for x in (
            "fx-base.mp4", "fx-base.srt", "fx-base.ssml", "fx-base.fix-cues.tsv", "fx-base.fix-sentences.tsv", "fx-base.fix.tsv", "fx-base.fix-segments.tsv",
            "fx-base.fix-report.md")), ", ".join(outs))
        now = {n: sha(os.path.join(dest, n)) for n in orig}
        rec("C：原影片、原字幕 SHA 不變", now == orig)
        sg = seg_rows(os.path.join(fixed, "fx-base.fix-segments.tsv"))
        okt = all(abs(float(r["place"]) - float(r["orig_start"])) < 0.002 for r in sg if r["how"] == "原位")
        rec("C 時間對齊：原位的段放在原片該段語音起點；沒有延長畫面時成品長度＝原片", okt and all(float(r["ext"]) == 0 for r in sg), json.dumps([(r["how"], r["place"], r["orig_start"]) for r in sg], ensure_ascii=False))
        rep = open(os.path.join(fixed, "fx-base.fix-report.md"), encoding="utf-8").read()
        rec("C 報告：引擎 Azure、請求次數與字數、預估費用、字的時間是估計、未校準說明", "Azure AI Speech" in rep and "請求" in rep and "US$" in rep and "估計" in rep and "未校準" in rep)
        vt = os.path.join(dest, ".tts-polyphone", "media", "fx-base", "fix", "report", "verify.tsv")
        vm = json.load(open(os.path.join(dest, ".tts-polyphone", "media", "fx-base", "fix", "report", "verify-meta.json"), encoding="utf-8"))
        rows = [ln for ln in open(vt, encoding="utf-8").read().splitlines()[1:] if ln]
        rec("C 自驗：verify.tsv 寫進 fix/report（讀音校正的確認清單從這裡讀）、引擎 azure、記錄請求數", rows and vm["engine"] == "azure"
            and vm["media_fix"]["azure"]["requests"] > 0 and vm["media_fix"]["uncalibrated"] is True, "%d 處" % len(rows))
        if os.path.isfile(os.path.join(fixed, "fx-base.fix-timing.tsv")):
            # 1.2.2：每條字幕起點不動（預設）——量測語速的樣本用 +0%（不帶 prosody）、段落帶量到的 <prosody rate>；字幕沿用原檔
            rj = json.load(open(os.path.join(dest, ".tts-polyphone", "media", "fx-base", "fx-base.rate.json"), encoding="utf-8"))
            tag = '<prosody rate="%s">' % rj["rate"]
            segs_ssml = [e.get("ssml") or "" for e in srv.synth_requests() if e["result"] == 200 and "<!--" not in (e.get("ssml") or "")]
            rec("C（1.2.2 cue 對齊）：自動量測語速（Azure、+0%% 的樣本）→ %s；段落 SSML 帶 %s；新字幕＝原字幕（逐位元組）" % (rj["rate"], tag),
                rj["engine"] == "azure" and rj["sent"]["requests"] > 0 and (rj["rate"] == "+0%" or any(tag in x for x in segs_ssml))
                and sha(os.path.join(fixed, "fx-base.srt")) == orig["fx-base.srt"], "量測送 %d 次" % rj["sent"]["requests"])
        rec("C：送出的每個請求都是合法 SSML（假伺服器驗過）、有 sapi phoneme、User-Agent tts-polyphone、金鑰正確",
            all(e["key_ok"] and e["ua"] == "tts-polyphone" for e in srv.synth_requests() if e["result"] == 200)
            and not [e for e in srv.log if e.get("error")] and any('alphabet="sapi"' in (e.get("ssml") or "") for e in srv.synth_requests()))
        n2 = len(srv.synth_requests())
        rc, out, _ = run(base, py=UV)
        rec("C 再跑一次（詞表沒改）：全部用快取、0 次請求；另存 -2 不覆蓋", rc in (0, 1) and len(srv.synth_requests()) == n2 and "新合成 0" in out
            and os.path.isfile(os.path.join(fixed, "fx-base-2.mp4")), (out.strip().splitlines() or [""])[0][:120])
        # 只重產有變的段：自訂詞彙表加一條只影響第 2 段的詞條
        lc = os.path.join(E.home, "lexicon-custom.tsv")
        new = not os.path.isfile(lc) or os.path.getsize(lc) == 0
        with open(lc, "a", encoding="utf-8", newline="") as f:
            if new:
                f.write("原詞\t替換\t讀音\t上下文條件\t適用\tstatus\t來源\t備註\n")
            f.write("耐心\t\tㄋㄞˋ ㄒㄧㄣ\t-\t*\tconfirmed-wrong\t測試\t只影響一段\n")
        n3 = len(srv.synth_requests())
        rc, out, _ = run(base, py=UV)
        r3 = [e for e in srv.synth_requests()[n3:] if e["result"] == 200]
        segs_sent = [e for e in r3 if "<s>" in (e.get("ssml") or "") and (e.get("ssml") or "").count("<s>") > 1]
        rec("C 只重產有變的段：改詞表後只送有變的段（1 段，新詞條的讀音逐字包 phoneme）與它影響的參考音（同一句）", rc in (0, 1) and len(segs_sent) == 1 and 'ph="ㄋㄞˋ">耐</phoneme>' in segs_sent[0]["ssml"]
            and "新合成 1" in out, "這次送 %d 次、其中段 %d" % (len(r3), len(segs_sent)))
        # --no-extend、--narration-only、--azure-key-stdin（金鑰不在共用區也能跑）
        rc, out, _ = run(base + ["--no-extend"], py=UV)
        rec("C --no-extend：放得下時照常完成（不延長畫面）", rc in (0, 1) and "沒有延長" in out, (out.strip().splitlines() or [""])[-1][:100])
        run([py, "azure", "remove"])
        rc, out, _ = run(base + ["--narration-only", "--azure-key-stdin", "--voice", "zh-TW-YunJheNeural"], py=UV, stdin=(K1 + "\n").encode())
        nar = [x for x in os.listdir(fixed) if x.endswith(".narration.wav")]
        rec("C --narration-only＋--azure-key-stdin：金鑰從 stdin（共用區沒有）、只輸出新旁白音軌", rc in (0, 1) and nar and not os.path.exists(os.path.join(E.home, "azure-speech.key.dpapi"))
            and K1 not in out, ", ".join(nar))
        rc, out, _ = run([py, "media", "fix", os.path.join(dest, "fx-audio.m4a"), "--mode", "c", "--engine", "azure", "--azure-key-stdin"], py=UV, stdin=(K1 + "\n").encode())
        rec("C 只有音檔（fx-audio.m4a）：輸出新音檔", rc in (0, 1) and os.path.isfile(os.path.join(dest, "fixed", "fx-audio.m4a")), out.strip()[-100:])
        hits = []
        for root in (E.home, dest):
            for p in glob.glob(os.path.join(root, "**", "*"), recursive=True):
                if os.path.isfile(p):
                    b = open(p, "rb").read()
                    if K1.encode() in b or K1.encode("utf-16-le") in b:
                        hits.append(os.path.relpath(p, tmp))
        rec("C：假金鑰沒有出現在共用區、工作資料夾的任何檔（快取、報告、修正計畫）", not hits, ", ".join(hits[:5]))
    srv.stop()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--fixture", default="")
    a = ap.parse_args()
    skill, tmp = os.path.abspath(a.skill), os.path.abspath(a.tmp)
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    before = {os.path.relpath(p, skill): sha(p) for p in glob.glob(os.path.join(skill, "**", "*"), recursive=True) if os.path.isfile(p)}
    if sys.platform == "win32":
        key_store_windows(skill, tmp)
    key_store_mac(skill, tmp)
    key_store_linux(skill, tmp)
    connection(skill, tmp)
    if sys.platform == "win32":
        cli(skill, tmp)
    if a.fixture:
        media_c(skill, tmp, os.path.abspath(a.fixture))
    after = {os.path.relpath(p, skill): sha(p) for p in glob.glob(os.path.join(skill, "**", "*"), recursive=True) if os.path.isfile(p)}
    rec("skill 目錄 byte 不變、沒有留下 __pycache__", after == before)
    fails = [n for n, ok in RESULTS if not ok]
    print("RESULT: %d PASS / %d FAIL" % (len(RESULTS) - len(fails), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
