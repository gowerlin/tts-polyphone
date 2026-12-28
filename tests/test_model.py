#!/usr/bin/env python3
"""tts-polyphone 1.1.1 `model download`／`model check` 的離線測試（只用標準函式庫；不連外網）

  python -X utf8 -I -B TTS-Polyphone-Skill/tests/test_model.py [--skill <版本目錄>] [--tmp <暫存目錄>]

- 下載來源是本機的 HTTP 伺服器（測試裡開，只聽 127.0.0.1）＋自製的小 zip（模型的 5 個必要檔，內容是假的）；
  用 skill 的隱藏參數 --url／--sha256／--size／--unpacked／--free-bytes 指向它（正式來源不會被呼叫）。
- 情境：預覽不下載、下載完成、目的地已有模型不重下、中途斷線再跑會續傳（Range）、伺服器不支援 Range 時從頭下、
  大小不符、SHA-256 不符、zip 少必要檔、不是 zip、zip 有不安全路徑、磁碟空間不足（模擬）、目的地有不完整的資料夾、
  連不上、逾時、HTTP 404、--url 不是本機、找模型的順序（--model → 環境變數 → 工作目錄 → 預設位置）、detect 沒有模型時的訊息。
- 失敗時不留半套模型（目的地沒有東西）、exit 非 0 並寫原因；共用區 TTS_POLYPHONE_HOME 一律在暫存目錄。
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.1.1")
FILES = ("version", "g2pw.onnx", "config.py", "POLYPHONIC_CHARS.txt", "MONOPHONIC_CHARS.txt")
RESULTS = []


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def make_zip(files=FILES, top="G2PWModel", extra=None, big=200000):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        for f in files:
            data = (b"v3.0" if f == "version" else os.urandom(big) if f == "g2pw.onnx" else ("# %s\n" % f).encode())
            z.writestr("%s/%s" % (top, f) if top else f, data)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    raw = b.getvalue()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        unpacked = sum(i.file_size for i in z.infolist())
    return raw, unpacked


class Srv:
    """本機測試伺服器：/m.zip（Range 可開關、可在第 N bytes 斷線、可慢、可改 Content-Length）；記下每個請求的 Range"""

    def __init__(self):
        self.files, self.log = {}, []
        self.range_ok, self.drop_after, self.sleep, self.length = True, None, 0, None
        srv = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                srv.log.append({"path": self.path, "range": self.headers.get("Range")})
                if srv.sleep:
                    time.sleep(srv.sleep)
                data = srv.files.get(self.path)
                if data is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start = 0
                rg = self.headers.get("Range")
                if rg and srv.range_ok and rg.startswith("bytes="):
                    start = int(rg[6:].split("-")[0])
                    if start >= len(data):
                        self.send_response(416)
                        self.send_header("Content-Range", "bytes */%d" % len(data))
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    self.send_response(206)
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (start, len(data) - 1, len(data)))
                else:
                    self.send_response(200)
                body = data[start:]
                self.send_header("Content-Length", str(srv.length if srv.length is not None else len(body)))
                self.send_header("Accept-Ranges", "bytes" if srv.range_ok else "none")
                self.end_headers()
                if srv.drop_after is not None and start < srv.drop_after:
                    self.wfile.write(body[:srv.drop_after - start])
                    self.wfile.flush()
                    self.close_connection = True
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, path="/m.zip"):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def reset(self):
        self.log.clear()
        self.range_ok, self.drop_after, self.sleep, self.length = True, None, 0, None


def run(args, env, cwd):
    p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", os.path.join(SKILL, "scripts", "polyphone.py")] + list(args),
                       capture_output=True, env=env, cwd=cwd, timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def events(out):
    ev = []
    for ln in out.splitlines():
        try:
            ev.append(json.loads(ln))
        except ValueError:
            ev.append({"event": "text", "message": ln})
    return ev


def tree(d):
    return sorted(os.path.relpath(os.path.join(r, f), d).replace("\\", "/") for r, _, fs in os.walk(d) for f in fs) if os.path.isdir(d) else []


def main():
    global SKILL
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--tmp", default=os.path.join(os.environ.get("TEMP") or "/tmp", "tts-polyphone-test-model"))
    a = ap.parse_args()
    SKILL = os.path.abspath(a.skill)
    tmp = os.path.abspath(a.tmp)
    if os.path.isdir(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    home = os.path.join(tmp, "home")
    os.makedirs(home)
    env = dict(os.environ, TTS_POLYPHONE_HOME=home, NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
    env.pop("TTS_POLYPHONE_G2PW_MODEL", None)
    for k in ("HTTP_PROXY", "http_proxy"):
        env.pop(k, None)
    cwd = os.path.join(tmp, "cwd")
    os.makedirs(cwd)
    skill_before = {p: hashlib.sha256(open(os.path.join(SKILL, p), "rb").read()).hexdigest() for p in tree(SKILL)}
    dest = os.path.join(home, "models", "G2PWModel")
    stage = os.path.join(home, "models", ".G2PWModel.download")
    S = Srv()
    good, unpacked = make_zip()
    S.files["/m.zip"] = good
    sha = hashlib.sha256(good).hexdigest()

    def dl(*extra, url=None, size=None, sha256=None, yes=True, js=True):
        args = ["model", "download", "--url", url or S.url(), "--sha256", sha256 or sha, "--size", str(size if size is not None else len(good)),
                "--unpacked", str(unpacked), "--no-tokenizer", "--timeout", "3"] + (["--yes"] if yes else []) + (["--json"] if js else []) + list(extra)
        return run(args, env, cwd)

    # ---- 預覽：不下載、不寫檔
    rc, out, err = dl(yes=False)
    ev = events(out)
    pv = ev[0] if ev else {}
    rec("預覽（不加 --yes）：exit 0、沒有連伺服器、沒有寫任何檔", rc == 0 and not S.log and not tree(home) and pv.get("event") == "preview", rc)
    rec("預覽內容：來源、授權（Apache-2.0＋連結）、大小、解開後大小、放哪裡（預設＝共用區/models/G2PWModel）、需要與可用空間",
        pv.get("source") == S.url() and pv.get("license", {}).get("name") == "Apache-2.0" and len(pv["license"].get("urls", [])) == 2
        and pv.get("size") == len(good) and pv.get("unpacked") == unpacked and os.path.normcase(pv.get("dest", "")) == os.path.normcase(dest)
        and pv.get("need", 0) > len(good) + unpacked and pv.get("free", 0) > 0 and pv.get("enough") is True and pv.get("test_source") is True,
        json.dumps({k: pv.get(k) for k in ("size", "unpacked", "need", "enough")}))
    rc, out, err = run(["model", "download"], env, cwd)
    rec("預覽（文字）：正式來源與授權寫在預覽裡、沒有下載", rc == 0 and "https://huggingface.co/YC-Chen/g2pW/resolve/main/G2PWModel-v2-onnx.zip" in out
        and "Apache-2.0" in out and "加 --yes 才下載" in out and not tree(home), out.splitlines()[0] if out else rc)

    # ---- 磁碟空間不足（模擬）
    S.reset()
    rc, out, err = dl("--free-bytes", "1000")
    rec("磁碟空間不夠：exit 2、寫原因（可用／需要）、沒有連伺服器、沒有寫檔", rc == 2 and "磁碟空間不夠" in out and not S.log and not tree(home), out.strip()[:100])

    # ---- 下載完成
    S.reset()
    rc, out, err = dl()
    ev = events(out)
    kinds = [e.get("event") for e in ev]
    prog = [e for e in ev if e.get("event") == "progress"]
    rec("下載：exit 0、模型 5 個必要檔放到預設位置、暫存資料夾刪掉", rc == 0 and tree(dest) == sorted(FILES) and not os.path.exists(stage), "%s %s" % (rc, kinds))
    rec("下載：輸出進度（已下載 bytes／總 bytes）與 start／verify／unpack／done", prog and prog[-1].get("done") == len(good) and prog[-1].get("total") == len(good)
        and kinds[0] == "start" and "verify" in kinds and "unpack" in kinds and kinds[-1] == "done", "%d 筆進度" % len(prog))
    rc, out, err = run(["model", "check", "--json"], env, cwd)
    ck = json.loads(out) if rc == 0 else {}
    rec("model check：完整、來源是預設位置（之後 detect 不用另外設定）", rc == 0 and ck.get("ok") and os.path.normcase(ck.get("dir") or "") == os.path.normcase(dest)
        and "預設位置" in (ck.get("source") or ""), ck.get("source"))

    # ---- 目的地已有模型：不重下
    S.reset()
    rc, out, err = dl()
    rec("目的地已有完整模型：exit 0、回報已存在、沒有連伺服器", rc == 0 and events(out)[-1].get("event") == "exists" and not S.log, out.strip()[:80])
    rc, out, err = dl(yes=False)
    rec("目的地已有完整模型：預覽也回報已存在", rc == 0 and events(out)[-1].get("event") == "exists")
    shutil.rmtree(dest)

    # ---- 中途斷線 → 再跑續傳（Range）
    S.reset()
    S.drop_after = len(good) // 3
    rc, out, err = dl()
    part = os.path.join(stage, "G2PWModel-v2-onnx.zip.part")
    have = os.path.getsize(part) if os.path.isfile(part) else -1
    rec("中途斷線：exit 4、寫原因（再執行會續傳）、保留已下載的部分、目的地沒有半套模型", rc == 4 and "續傳" in out and have == len(good) // 3 and not os.path.exists(dest),
        "exit %d、已下載 %d" % (rc, have))
    rc, out, err = dl(yes=False)
    rec("斷線後預覽：寫出已下載多少（會從這裡續傳）、需要的空間變少", rc == 0 and events(out)[0].get("have") == have)
    S.reset()
    rc, out, err = dl()
    kinds = [e.get("event") for e in events(out)]
    rec("再跑：送 Range bytes=<已下載>- → 206 續傳、完成、核對通過", rc == 0 and S.log and S.log[0]["range"] == "bytes=%d-" % have and "resume" in kinds
        and tree(dest) == sorted(FILES) and not os.path.exists(stage), "%s %s" % (S.log[:1], kinds))
    shutil.rmtree(dest)

    # ---- 伺服器不支援 Range：從頭下
    S.reset()
    S.drop_after = len(good) // 2
    S.range_ok = False
    rc, out, err = dl()
    S.drop_after = None
    S.log.clear()
    rc2, out2, err2 = dl()
    kinds = [e.get("event") for e in events(out2)]
    rec("伺服器不支援 Range（回 200 整個檔）：從頭下載、完成", rc == 4 and rc2 == 0 and "restart" in kinds and S.log and S.log[0]["range"]
        and tree(dest) == sorted(FILES), "%s → %s %s" % (rc, rc2, kinds))
    shutil.rmtree(dest)

    # ---- 大小不符
    S.reset()
    rc, out, err = dl(size=len(good) + 5)
    rec("大小不符（伺服器的 Content-Length 和預期不同）：exit 6、寫原因、暫存檔刪掉、沒有模型", rc == 6 and "bytes" in out and not os.path.exists(stage)
        and not os.path.exists(dest), out.strip().splitlines()[-1][:120] if out.strip() else rc)
    S.reset()
    S.drop_after = len(good) // 4
    rc, out, err = dl()
    S.reset()
    rc2, out2, err2 = dl(size=len(good) - 10)
    rec("大小不符（已下載一部分之後預期大小變了）：暫存檔作廢重下、伺服器大小不同 → exit 6、暫存檔刪掉、沒有模型",
        rc == 4 and rc2 == 6 and not os.path.exists(stage) and not os.path.exists(dest), "%s → %s" % (rc, rc2))

    # ---- SHA-256 不符
    S.reset()
    rc, out, err = dl(sha256="0" * 64)
    rec("SHA-256 不符：exit 6、寫原因（實際值與預期值）、暫存檔刪掉、沒有模型、沒有解壓", rc == 6 and "SHA-256 不符" in out and sha in out
        and not os.path.exists(stage) and not os.path.exists(dest), out.strip().splitlines()[-1][:120] if out.strip() else rc)

    # ---- zip 少必要檔、不是 zip、不安全路徑
    for name, (raw, why) in {"/miss.zip": (make_zip(files=FILES[1:])[0], "少必要檔"), "/notzip.zip": (b"not a zip" * 100, "不是 zip"),
                             "/evil.zip": (make_zip(extra={"../evil.txt": b"x"})[0], "不安全路徑")}.items():
        S.reset()
        S.files[name] = raw
        rc, out, err = dl(url=S.url(name), size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        rec("zip %s：exit 6、寫原因、暫存檔刪掉、目的地沒有半套模型、zip 外面沒有被寫" % why, rc == 6 and not os.path.exists(stage)
            and not os.path.exists(dest) and not os.path.exists(os.path.join(home, "models", "evil.txt")) and not os.path.exists(os.path.join(home, "evil.txt")),
            out.strip().splitlines()[-1][:120] if out.strip() else rc)
    S.reset()
    flat, fu = make_zip(top="")
    S.files["/flat.zip"] = flat
    rc, out, err = run(["model", "download", "--url", S.url("/flat.zip"), "--sha256", hashlib.sha256(flat).hexdigest(), "--size", str(len(flat)),
                        "--unpacked", str(fu), "--no-tokenizer", "--yes", "--json"], env, cwd)
    rec("zip 沒有最上層資料夾（檔案直接在根目錄）也能用", rc == 0 and tree(dest) == sorted(FILES), rc)
    shutil.rmtree(dest)

    # ---- 目的地有不完整的資料夾
    os.makedirs(dest)
    open(os.path.join(dest, "g2pw.onnx"), "wb").write(b"half")
    S.reset()
    rc, out, err = dl()
    rec("目的地已有不完整的資料夾：exit 2、寫缺哪些檔、不動它、沒有連伺服器", rc == 2 and "不是完整的 g2pW 模型" in out and tree(dest) == ["g2pw.onnx"] and not S.log, out.strip()[:100])
    shutil.rmtree(dest)
    os.makedirs(dest)
    S.reset()
    rc, out, err = dl()
    rec("目的地是空資料夾：照常下載放進去", rc == 0 and tree(dest) == sorted(FILES), rc)
    shutil.rmtree(dest)

    # ---- --dest
    other = os.path.join(tmp, "elsewhere", "G2PW")
    S.reset()
    rc, out, err = dl("--dest", other)
    rec("--dest 指定別的位置：放到那裡、結果提示 detect 要加 --model", rc == 0 and tree(other) == sorted(FILES) and "--model" in events(out)[-1].get("message", "")
        and not os.path.exists(dest), rc)

    # ---- 網路錯誤
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    dead = s.getsockname()[1]
    s.close()
    rc, out, err = dl(url="http://127.0.0.1:%d/m.zip" % dead)
    rec("連不上：exit 4、寫「連不上」與網址、沒有模型", rc == 4 and "連不上" in out and str(dead) in out and not os.path.exists(dest), out.strip()[:100])
    S.reset()
    S.sleep = 5
    t0 = time.time()
    rc, out, err = dl()
    rec("逾時（--timeout 3、伺服器 5 秒才回）：exit 4、寫「逾時」、不會卡住", rc == 4 and "逾時" in out and time.time() - t0 < 30, "%.1f 秒" % (time.time() - t0))
    S.reset()
    rc, out, err = dl(url=S.url("/nothing.zip"))
    rec("HTTP 404：exit 4、寫狀態碼", rc == 4 and "404" in out, out.strip()[:80])
    rc, out, err = run(["model", "download", "--url", "https://example.com/m.zip", "--yes"], env, cwd)
    rec("--url 不是本機（127.0.0.1／localhost）→ 拒絕（exit 2）：正式下載只用官方來源", rc == 2 and "官方來源" in out)
    shutil.rmtree(stage, ignore_errors=True)

    # ---- 找模型的順序
    S.reset()
    rc, out, err = dl()
    envd = os.path.join(tmp, "env-model")
    wd = os.path.join(cwd, ".tts-polyphone", "models", "G2PWModel")
    for d in (envd, wd):
        shutil.copytree(dest, d)
    e2 = dict(env, TTS_POLYPHONE_G2PW_MODEL=envd)
    ck = lambda e, *x: json.loads(run(["model", "check", "--json"] + list(x), e, cwd)[1])   # noqa: E731
    r1, r2, r3 = ck(e2, "--model", other), ck(e2), ck(env)
    shutil.rmtree(wd)
    r4 = ck(env)
    rec("找模型的順序：--model → 環境變數 TTS_POLYPHONE_G2PW_MODEL → <workdir>/models/G2PWModel（1.1.0 的位置）→ 預設位置",
        r1["source"] == "--model" and "環境變數" in r2["source"] and "工作目錄" in r3["source"] and "預設位置" in r4["source"],
        " → ".join(x["source"] for x in (r1, r2, r3, r4)))
    bad = os.path.join(tmp, "bad-model")
    os.makedirs(bad)
    rc, out, err = run(["model", "check", "--json"], dict(env, TTS_POLYPHONE_G2PW_MODEL=bad), cwd)
    r5 = json.loads(out)
    rec("環境變數指的資料夾不完整：停在那裡回報（exit 1），不悄悄改用預設位置", rc == 1 and not r5["ok"] and os.path.normcase(r5["dir"]) == os.path.normcase(os.path.abspath(bad)))

    # ---- detect：沒有模型、模型不完整（在載入 g2pw 之前就停下，不需要臨時套件）
    shutil.rmtree(dest)
    txt = os.path.join(cwd, "a.txt")
    open(txt, "w", encoding="utf-8").write("銀行的行長說話。")
    rc, out, err = run(["detect", txt, "--moe", "none"], env, cwd)
    rec("detect 找不到模型：exit 2、提示 model download（一行指令）", rc == 2 and "model download" in out and "找不到 g2pW 模型" in out, out.strip()[:120])
    rc, out, err = run(["detect", txt, "--moe", "none", "--model", bad], env, cwd)
    rec("detect --model 指到不完整的資料夾：exit 2、寫缺哪些檔（g2pw 不會自己去下載）", rc == 2 and "不完整" in out and "version" in out, out.strip()[:120])

    # ---- 沒有改到 skill
    after = {p: hashlib.sha256(open(os.path.join(SKILL, p), "rb").read()).hexdigest() for p in tree(SKILL)}
    rec("skill 目錄 byte 不變、沒有留下 __pycache__", after == skill_before)
    S.httpd.shutdown()
    fails = [n for n, ok in RESULTS if not ok]
    print("RESULT: %d PASS / %d FAIL" % (len(RESULTS) - len(fails), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
