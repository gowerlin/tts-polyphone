#!/usr/bin/env python3
"""tts-polyphone 1.2.6 `moe download`／`moe status`／找索引的順序 的離線測試（只用標準函式庫；不連外網）

  python -X utf8 -I -B TTS-Polyphone-Skill/tests/test_moe.py [--skill <版本目錄>] [--tmp <暫存目錄>] [--no-build]

- 下載來源是本機的 HTTP 伺服器（測試裡開，只聽 127.0.0.1）：假的「國語辭典公眾授權網」首頁、兩個下載頁（頁上另留一個已刪掉的舊版連結）、
  兩個自製的辭典 zip（裡面是假的 xlsx）與使用說明 PDF；用 skill 的隱藏參數 --base-url／--free-bytes 指向它（正式網址不會被呼叫）。
- 情境：預覽不下載、下載完成（--no-build）、續傳、伺服器不支援續傳、中途被結束（讀音校正按「取消」的做法）再跑會續傳、連不上、逾時、
  HTTP 404、--base-url 不是本機、磁碟空間不足（模擬）、zip 格式不對、CRC 不對、少必要檔、不安全路徑、使用說明不是 PDF、
  HEAD 與 GET 的大小不同、下載頁格式改了、磁碟上已有舊版（換版：新版放好才刪舊版）、--from（自己下載的檔）、找索引的順序、
  moe status、moe-build 沒有審訂表也能建（要 uv：真的建一份小索引，再用 moe-strict 跑 detect）。
- 失敗時 raw/ 與舊索引不動、exit 非 0 並寫原因；共用區 TTS_POLYPHONE_HOME 一律在暫存目錄。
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
SKILL = os.path.join(ROOT, "TTS-Polyphone-Skill", "tts-polyphone-v1.2.6")
RESULTS = []
REV, CON = "2015_20991231", "2014_20991231"      # 測試用的版本編號（不是教育部真的版本）
OLD = "2015_20250627"


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def fake_xlsx(tag):
    """假的 xlsx（zip 開頭、內容是測試字串）：--no-build 的情境只核對它是不是 zip 格式"""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook>%s</workbook>" % tag)
    return b.getvalue()


def dict_zip(prefix, ver, xlsx=None, extra=(), drop_main=False, utf8_flag=True, unsafe=False):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        if not drop_main:
            z.writestr("dict_%s_%s.xlsx" % (prefix, ver), xlsx if xlsx is not None else fake_xlsx(prefix + ver) + os.urandom(150000))
        for name, data in extra:
            z.writestr(name, data)
        if unsafe:
            z.writestr("../evil.xlsx", b"PK\x03\x04x")
    raw = b.getvalue()
    return raw if utf8_flag else clear_utf8_flag(raw)


def clear_utf8_flag(raw):
    """把每個成員的 UTF-8 旗標（bit 11）清掉：檔名 bytes 不變，讀的人要自己猜編碼（像教育部的 zip）"""
    import struct
    b = bytearray(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        offs = [i.header_offset for i in z.infolist()]
    end = raw.rfind(b"PK\x05\x06")
    n, cd = struct.unpack("<H", raw[end + 10:end + 12])[0], struct.unpack("<I", raw[end + 16:end + 20])[0]
    for o in offs:                       # 本機標頭：旗標在 +6（bit 11 在第二個 byte）
        b[o + 7] &= 0xF7
    p = cd
    for _ in range(n):                   # 中央目錄：旗標在 +8（bit 11 在第二個 byte）；下一筆在 46＋檔名＋extra＋註解之後
        b[p + 9] &= 0xF7
        ln, le, lc = struct.unpack("<HHH", raw[p + 28:p + 34])
        p += 46 + ln + le + lc
    return bytes(b)


PDF = b"%PDF-1.4\n% fake usage\n" + b"x" * 5000


def page(prefix, vers):
    links = "".join('<a href="download/dict_%s_%s.zip">下載</a>\n<a href="download/dict_%s_pic_%s.zip">字圖</a>\n' % (prefix, v, prefix, v) for v in vers)
    return ("<html><body>%s</body></html>" % links).encode("utf-8")


HOME = '<html><a href="dict_reviseddict_download.html">x</a><a href="reviseddict_10312.pdf">pdf</a><a href="conciseddict_10312.pdf">pdf</a></html>'.encode()


class Srv:
    """本機測試伺服器：GET／HEAD；Range 可開關、某個檔可在第 N bytes 斷線、可慢、HEAD 的大小可改；記下每個請求"""

    def __init__(self):
        self.files, self.log = {}, []
        self.reset()
        srv = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_HEAD(self):
                self.serve(head=True)

            def do_GET(self):
                self.serve(head=False)

            def serve(self, head):
                srv.log.append({"method": "HEAD" if head else "GET", "path": self.path, "range": self.headers.get("Range")})
                if srv.sleep and self.path.endswith(".zip") and not head:
                    time.sleep(srv.sleep)
                data = srv.files.get(self.path)
                if data is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start, rg = 0, self.headers.get("Range")
                if rg and srv.range_ok and rg.startswith("bytes=") and not head:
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
                n = len(body)
                if head and self.path in srv.head_len:
                    n = srv.head_len[self.path]
                self.send_header("Content-Length", str(n))
                self.send_header("Accept-Ranges", "bytes" if srv.range_ok else "none")
                self.end_headers()
                if head:
                    return
                cut = srv.drop.get(self.path)
                if cut is not None and start < cut:
                    self.wfile.write(body[:cut - start])
                    self.wfile.flush()
                    self.close_connection = True
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return
                if srv.trickle and self.path.endswith(".zip"):
                    for i in range(0, len(body), 4096):
                        self.wfile.write(body[i:i + 4096])
                        self.wfile.flush()
                        time.sleep(srv.trickle)
                    return
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.httpd.handle_error = lambda *a: None      # 測試會故意結束連線（取消、斷線）：伺服器端不印 Traceback
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def base(self):
        return "http://127.0.0.1:%d/respub/" % self.port

    def reset(self):
        self.log = []
        self.range_ok, self.drop, self.sleep, self.head_len, self.trickle = True, {}, 0, {}, 0

    def site(self, rev=REV, con=CON, rev_zip=None, con_zip=None, rev_pdf=PDF, old_link=True):
        f = self.files
        f.clear()
        f["/respub/index.html"] = HOME
        f["/respub/dict_reviseddict_download.html"] = page("revised", ([OLD] if old_link else []) + [rev])
        f["/respub/dict_concised_download.html"] = page("concised", [con])
        f["/respub/download/dict_revised_%s.zip" % rev] = rev_zip if rev_zip is not None else dict_zip(
            "revised", rev, extra=[("dict_revised_%s_欄位說明.xlsx" % rev, fake_xlsx("cols"))], utf8_flag=False)
        f["/respub/download/dict_concised_%s.zip" % con] = con_zip if con_zip is not None else dict_zip("concised", con)
        f["/respub/reviseddict_10312.pdf"] = rev_pdf
        f["/respub/conciseddict_10312.pdf"] = PDF

    def gets(self, suffix=".zip"):
        return [x for x in self.log if x["method"] == "GET" and x["path"].endswith(suffix)]


def run(args, env, cwd, timeout=180):
    p = subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", os.path.join(SKILL, "scripts", "polyphone.py")] + list(args),
                       capture_output=True, env=env, cwd=cwd, timeout=timeout)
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


def last(ev, kind=None):
    xs = [e for e in ev if kind is None or e.get("event") == kind]
    return xs[-1] if xs else {}


def main():
    global SKILL
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default=SKILL)
    ap.add_argument("--tmp", default=os.path.join(os.environ.get("TEMP") or "/tmp", "tts-polyphone-test-moe"))
    ap.add_argument("--no-build", action="store_true", help="不測真的建索引（沒有 uv 時）")
    a = ap.parse_args()
    SKILL = os.path.abspath(a.skill)
    tmp = os.path.abspath(a.tmp)
    if os.path.isdir(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    home = os.path.join(tmp, "home")
    os.makedirs(home)
    env = dict(os.environ, TTS_POLYPHONE_HOME=home, NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
    for k in ("HTTP_PROXY", "http_proxy"):
        env.pop(k, None)
    cwd = os.path.join(tmp, "cwd")
    os.makedirs(cwd)
    skill_before = {p: hashlib.sha256(open(os.path.join(SKILL, p), "rb").read()).hexdigest() for p in tree(SKILL)}
    moe = os.path.join(home, "moe")
    raw = os.path.join(moe, "raw")
    stage = os.path.join(moe, ".download")
    S = Srv()
    S.site()
    want_raw = sorted(["conciseddict_10312.pdf", "dict_concised_%s.xlsx" % CON, "dict_revised_%s.xlsx" % REV,
                       "dict_revised_%s_欄位說明.xlsx" % REV, "moe-source.json", "reviseddict_10312.pdf"])

    def dl(*extra, yes=True, js=True, build=False, base=None, timeout_s="3"):
        args = ["moe", "download", "--base-url", base or S.base(), "--timeout", timeout_s] + (["--yes"] if yes else []) + \
               (["--json"] if js else []) + ([] if build else ["--no-build"]) + list(extra)
        return run(args, env, cwd)

    def clean():
        shutil.rmtree(moe, ignore_errors=True)

    # ---- 預覽：只讀網頁（GET 下載頁、HEAD 檔案），不下載、不寫檔
    rc, out, err = dl(yes=False)
    ev = events(out)
    pv = last(ev, "preview")
    rec("預覽（不加 --yes）：exit 0、沒有下載任何資料檔（只 GET 網頁、HEAD 檔案）、沒有寫檔",
        rc == 0 and pv and not S.gets(".zip") and not S.gets(".pdf") and not tree(home), (rc, [x["path"] for x in S.log][:6]))
    files = {f["name"]: f for f in pv.get("files", [])}
    rz = S.files["/respub/download/dict_revised_%s.zip" % REV]
    rec("預覽：找到目前版本（頁上舊版 %s 的連結不採用）、4 個檔（2 個 zip＋2 份使用說明）與大小" % OLD,
        sorted(files) == sorted(["dict_revised_%s.zip" % REV, "dict_concised_%s.zip" % CON, "reviseddict_10312.pdf", "conciseddict_10312.pdf"])
        and files["dict_revised_%s.zip" % REV]["size"] == len(rz) and pv.get("versions") == {"dict": REV, "concised": CON}, sorted(files))
    rec("預覽：授權（CC BY-ND 3.0 TW＋原文連結）、出處標示（含版本編號）、放哪裡（共用區 moe/raw、moe/index.json）、不得散布、審訂表只給連結",
        "BY-ND 3.0 TW" in pv.get("license", {}).get("name", "") and pv["license"].get("url", "").endswith("/by-nd/3.0/tw/legalcode")
        and any(REV in x and "重編國語辭典修訂本" in x and "中華民國教育部" in x for x in pv.get("attribution", []))
        and os.path.normcase(pv.get("raw", "")) == os.path.normcase(raw) and os.path.normcase(pv.get("index", "")) == os.path.normcase(os.path.join(moe, "index.json"))
        and "不得放進任何 repo" in pv.get("no_distribute", "") and "web.archive.org" in pv.get("review", {}).get("archive", "")
        and "不代為下載" in pv.get("review", {}).get("note", "") and pv.get("enough") is True and pv.get("test_source") is True)
    rc, out, err = dl(yes=False, js=False)
    rec("預覽（文字）：寫「加 --yes 才下載」、授權、出處、審訂表連結、不得散布", rc == 0 and "加 --yes 才下載" in out and "CC BY-ND 3.0 TW" in out
        and "出處標示" in out and "web.archive.org" in out and "不得放進任何 repo" in out and not tree(home), out.splitlines()[:2])

    # ---- 用法與網路
    rc, out, err = run(["moe", "download", "--base-url", "https://example.com/x/", "--yes"], env, cwd)
    rec("--base-url 不是本機：exit 2、拒絕（正式下載一律用教育部官方網址）", rc == 2 and "只給測試用" in out and "language.moe.gov.tw" in out, out.strip()[:80])
    S.reset()
    rc, out, err = dl("--free-bytes", "1000")
    rec("磁碟空間不夠（模擬）：exit 2、寫可用／需要、沒有下載資料檔", rc == 2 and "磁碟空間不夠" in out and not S.gets(".zip") and not tree(raw), out.strip()[:90])
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        dead = sk.getsockname()[1]
    rc, out, err = dl(base="http://127.0.0.1:%d/respub/" % dead)
    e = last(events(out), "error")
    rec("連不上：exit 4、寫原因、沒有寫檔", rc == 4 and "連不上" in e.get("message", "") and not tree(home), e.get("message", "")[:80])
    S.reset()
    S.sleep = 5
    rc, out, err = dl(timeout_s="1")
    e = last(events(out), "error")
    rec("逾時：exit 4、寫原因", rc == 4 and "逾時" in e.get("message", ""), e.get("message", "")[:80])
    clean()
    S.reset()
    S.files["/respub/dict_concised_download.html"] = b"<html>no links</html>"
    rc, out, err = dl()
    e = last(events(out), "error")
    rec("下載頁格式改了（找不到 dict_…zip 連結）：exit 6、請手動下載（--from）、沒有寫檔", rc == 6 and "手動下載" in e.get("message", "")
        and "--from" in e.get("message", "") and not tree(home), e.get("message", "")[:90])
    S.site()
    del S.files["/respub/download/dict_concised_%s.zip" % CON]
    S.reset()
    rc, out, err = dl()
    e = last(events(out), "error")
    rec("檔案 404（下載頁的連結已失效）：exit 4、寫 HTTP 404", rc == 4 and "404" in e.get("message", ""), e.get("message", "")[:90])
    S.site()

    # ---- 下載完成（--no-build）
    clean()
    S.reset()
    rc, out, err = dl()
    ev = events(out)
    prog = [x for x in ev if x.get("event") == "progress"]
    rec("下載（--yes --no-build）：exit 0、raw/ 有 2 個 xlsx＋附的欄位說明＋2 份使用說明＋來源紀錄、暫存資料夾刪掉、zip 不留",
        rc == 0 and tree(raw) == want_raw and not os.path.isdir(stage) and last(ev).get("event") == "done", (rc, tree(moe)))
    rec("中文檔名（zip 沒有 UTF-8 旗標）解對：dict_revised_…_欄位說明.xlsx", "dict_revised_%s_欄位說明.xlsx" % REV in tree(raw))
    rz = S.files["/respub/download/dict_revised_%s.zip" % REV]
    with zipfile.ZipFile(io.BytesIO(rz)) as z:
        same = z.read("dict_revised_%s.xlsx" % REV) == open(os.path.join(raw, "dict_revised_%s.xlsx" % REV), "rb").read()
    rec("解出的 xlsx 與 zip 裡的逐位元組相同（不改作）", same)
    tot = prog[-1]["total"] if prog else 0
    rec("進度：累計所有檔、只增不減、最後＝總大小", prog and all(prog[i]["done"] <= prog[i + 1]["done"] for i in range(len(prog) - 1))
        and prog[-1]["done"] == tot == sum(len(S.files[p]) for p in S.files if p.endswith((".zip", ".pdf"))), (len(prog), tot))
    src = json.load(open(os.path.join(raw, "moe-source.json"), encoding="utf-8"))
    rec("來源紀錄 moe-source.json：下載時間、授權、出處標示、每個檔的網址與版本",
        src.get("how") == "moe download" and src.get("downloaded_at") and "BY-ND" in src.get("license", "")
        and any(REV in x for x in src.get("attribution", [])) and len(src.get("files", [])) == 4 and all(f.get("url") for f in src["files"]))
    rc, out, err = dl(yes=False)
    pv = last(events(out), "preview")
    rec("已下載但還沒建索引：預覽寫「只要建索引」（build_only）、不列要下載的檔", rc == 0 and pv.get("build_only") is True and not pv.get("files"), pv.get("files"))
    S.reset()
    rc, out, err = dl()
    rec("已下載、--no-build 再執行：不重新下載資料檔", rc == 0 and not S.gets(".zip"), [x["path"] for x in S.gets()])

    # ---- 續傳
    clean()
    S.reset()
    cut = len(rz) // 2
    S.drop["/respub/download/dict_revised_%s.zip" % REV] = cut
    rc, out, err = dl()
    part = os.path.join(stage, "dict_revised_%s.zip.part" % REV)
    rec("中途斷線：exit 4、已下載的部分保留、raw/ 沒有東西", rc == 4 and os.path.isfile(part) and os.path.getsize(part) == cut and not tree(raw), (rc, tree(moe)))
    S.reset()
    rc, out, err = dl()
    ev = events(out)
    g = [x for x in S.gets() if "revised" in x["path"]]
    rec("再執行：用 Range 從斷點續傳、完成", rc == 0 and g and g[0]["range"] == "bytes=%d-" % cut and any(x.get("event") == "resume" for x in ev)
        and tree(raw) == want_raw, (rc, [x["range"] for x in g]))
    clean()
    S.reset()
    S.drop["/respub/download/dict_revised_%s.zip" % REV] = cut
    dl()
    S.reset()
    S.range_ok = False
    rc, out, err = dl()
    ev = events(out)
    rec("伺服器不支援續傳：從頭下載（restart）、完成", rc == 0 and any(x.get("event") == "restart" for x in ev) and tree(raw) == want_raw, rc)

    # ---- 中途被結束（讀音校正的「取消」＝結束子行程）→ 再跑續傳
    clean()
    S.site(rev_zip=dict_zip("revised", REV, xlsx=fake_xlsx("big") + os.urandom(3 << 20)))   # 大一點：每次讀 256 KB，要讀好幾次
    S.reset()
    S.trickle = 0.01
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-I", "-B", os.path.join(SKILL, "scripts", "polyphone.py"), "moe", "download", "--base-url", S.base(),
                          "--yes", "--json", "--no-build", "--timeout", "5"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=cwd)
    t0 = time.time()
    while time.time() - t0 < 30:
        if os.path.isfile(part) and os.path.getsize(part) > 600000:
            break
        time.sleep(0.1)
    p.kill()
    p.wait()
    got = os.path.getsize(part) if os.path.isfile(part) else 0
    rec("取消（結束行程）：已下載的部分留著、raw/ 沒有東西", 0 < got < len(S.files["/respub/download/dict_revised_%s.zip" % REV]) and not tree(raw), got)
    S.reset()
    rc, out, err = dl()
    g = [x for x in S.gets() if "revised" in x["path"]]
    rec("取消後再按：續傳、完成", rc == 0 and g and (g[0]["range"] or "").startswith("bytes=") and tree(raw) == [x for x in want_raw if "欄位說明" not in x],
        (rc, got, [(x["method"], x["path"][-30:], x["range"]) for x in S.log], tree(moe)))

    # ---- 核對失敗：一律刪掉暫存檔，raw/ 與舊索引不動
    def bad_case(name, kw, code=6, words=()):
        clean()
        os.makedirs(raw)
        keep = os.path.join(raw, "dict_revised_%s.xlsx" % OLD)
        open(keep, "wb").write(b"PK\x03\x04old")
        idx = os.path.join(moe, "index.json")
        open(idx, "w", encoding="utf-8").write('{"meta":{"built_at":"x","sources":{"dict":{"version":"%s"}}},"dict":{}}' % OLD)
        S.site(**kw)
        S.reset()
        rc, out, err = dl()
        e = last(events(out), "error")
        rec(name, rc == code and all(w in e.get("message", "") for w in words) and not os.path.isdir(stage)
            and tree(raw) == ["dict_revised_%s.xlsx" % OLD] and open(idx, encoding="utf-8").read().startswith('{"meta"'), (rc, e.get("message", "")[:100]))

    bad_case("zip 格式不對（下載到的不是 zip）：exit 6、暫存檔刪掉、raw/ 與舊索引沒動", {"rev_zip": b"<html>error page</html>" * 50}, words=("不是正確的 zip",))
    good = bytearray(dict_zip("revised", REV, xlsx=b"PK\x03\x04" + b"A" * 300000))
    with zipfile.ZipFile(io.BytesIO(bytes(good))) as z:
        i = z.infolist()[0]
        off = i.header_offset + 30 + len(i.filename.encode()) + 100
    good[off] ^= 0xFF
    bad_case("核對失敗（CRC 不對）：exit 6", {"rev_zip": bytes(good)}, words=("CRC",))
    bad_case("少必要檔（zip 裡沒有 dict_revised_<版本>.xlsx）：exit 6", {"rev_zip": dict_zip("revised", REV, drop_main=True, extra=[("readme.txt", b"x")])},
             words=("裡沒有 dict_revised_%s.xlsx" % REV,))
    bad_case("版本對不上（zip 裡的 xlsx 是別的版本）：exit 6", {"rev_zip": dict_zip("revised", "2015_20000101")}, words=("版本編號",))
    bad_case("不安全的路徑（../）：exit 6", {"rev_zip": dict_zip("revised", REV, unsafe=True)}, words=("不安全的路徑",))
    bad_case("使用說明不是 PDF（錯誤頁面）：exit 6", {"rev_pdf": b"<html>404</html>"}, words=("不是 PDF",))
    clean()
    S.site()
    S.reset()
    S.head_len["/respub/download/dict_concised_%s.zip" % CON] = 12345
    rc, out, err = dl()
    e = last(events(out), "error")
    rec("預覽（HEAD）與下載（GET）的大小不同（剛好換版）：exit 6、請重新預覽", rc == 6 and "再執行一次預覽" in e.get("message", "") and not tree(raw), e.get("message", "")[:90])

    # ---- 磁碟上已有舊版：換版
    clean()
    os.makedirs(raw)
    for n in ("dict_revised_%s.xlsx" % OLD, "dict_revised_%s_欄位說明.xlsx" % OLD, "dict_concised_2014_20250627.xlsx", "polyphone10112_1020207updatemail.pdf"):
        open(os.path.join(raw, n), "wb").write(b"PK\x03\x04old" if n.endswith(".xlsx") else PDF)
    S.site()
    S.reset()
    rc, out, err = dl(yes=False)
    pv = last(events(out), "preview")
    rep = {r["key"]: (r["old"], r["new"]) for r in pv.get("replace", [])}
    rec("磁碟上已有舊版：預覽列出換版（舊 → 新）", rep == {"dict": (OLD, REV), "concised": ("2014_20250627", CON)}, rep)
    rc, out, err = dl()
    ev = events(out)
    rec("換版：新版放好後刪掉同一部辭典的舊版（含舊的欄位說明）、自己放的審訂表不動",
        rc == 0 and tree(raw) == sorted(want_raw + ["polyphone10112_1020207updatemail.pdf"])
        and sorted(last(ev, "unpack").get("removed", [])) == sorted(["dict_revised_%s.xlsx" % OLD, "dict_revised_%s_欄位說明.xlsx" % OLD, "dict_concised_2014_20250627.xlsx"]),
        tree(raw))

    # ---- --from：自己下載的檔（不連網）
    clean()
    mine = os.path.join(tmp, "mine")
    os.makedirs(mine)
    for path, n in (("/respub/download/dict_revised_%s.zip" % REV, None), ("/respub/download/dict_concised_%s.zip" % CON, None),
                    ("/respub/reviseddict_10312.pdf", None), ("/respub/conciseddict_10312.pdf", None)):
        open(os.path.join(mine, path.split("/")[-1]), "wb").write(S.files[path])
    S.reset()
    rc, out, err = run(["moe", "download", "--from", mine, "--json", "--no-build"], env, cwd)
    pv = last(events(out), "preview")
    rec("--from 預覽：列出資料夾裡的檔、沒有連網、沒有寫檔", rc == 0 and pv.get("local") is True and len(pv.get("files", [])) == 4 and not S.log and not tree(home), rc)
    rc, out, err = run(["moe", "download", "--from", mine, "--json", "--no-build", "--yes"], env, cwd)
    rec("--from --yes：核對後放進 raw/、沒有連網、使用者的資料夾不動", rc == 0 and tree(raw) == want_raw and not S.log and len(os.listdir(mine)) == 4, (rc, tree(raw)))
    rec("--from 的來源紀錄：how＝moe download --from、沒有網址", json.load(open(os.path.join(raw, "moe-source.json"), encoding="utf-8")).get("how") == "moe download --from")
    os.remove(os.path.join(mine, "dict_concised_%s.zip" % CON))
    rc, out, err = run(["moe", "download", "--from", mine, "--yes", "--no-build"], env, cwd)
    rec("--from 少一部辭典：exit 2、寫缺哪一部與官方網址", rc == 2 and "國語辭典簡編本" in out and "language.moe.gov.tw" in out, out.strip()[:100])

    # ---- 找索引的順序與 moe status（不連網）
    clean()
    proj = os.path.join(tmp, "proj")
    pidx = os.path.join(proj, ".tts-polyphone", "moe", "index.json")
    sidx = os.path.join(moe, "index.json")
    os.makedirs(os.path.dirname(pidx))
    os.makedirs(moe)
    meta = lambda v: '{"meta":{"built_at":"2026-01-01T00:00:00+0800","sources":{"dict":{"version":"%s","words":1},"concised":{"version":"%s","words":1}}},"dict":{},"concised":{}}' % (v, v)  # noqa: E731
    open(sidx, "w", encoding="utf-8").write(meta("shared"))
    rc, out, err = run(["moe", "status", "--json"], env, proj)
    st = json.loads(out) if rc in (0, 1) and out.strip().startswith("{") else {}
    rec("moe status：只有共用區 → 用共用區、exit 0", rc == 0 and os.path.normcase(st.get("index") or "") == os.path.normcase(sidx), (rc, st.get("source")))
    open(pidx, "w", encoding="utf-8").write(meta("project"))
    rc, out, err = run(["moe", "status", "--json"], env, proj)
    st = json.loads(out) if out.strip().startswith("{") else {}
    rec("找索引的順序：專案 <workdir>/moe/index.json 優先於共用區（舊做法照舊有效）", rc == 0 and os.path.normcase(st.get("index") or "") == os.path.normcase(pidx)
        and [c["source"][:2] for c in st.get("candidates", [])] == ["專案", "共用"], st.get("source"))
    rc, out, err = run(["moe", "status", "--json", "--moe", os.path.join(tmp, "nope.json")], env, proj)
    st = json.loads(out) if out.strip().startswith("{") else {}
    rec("--moe 明確指定但不存在：exit 1（不悄悄改用別處）", rc == 1 and st.get("ok") is False, rc)
    rc, out, err = run(["moe", "status"], env, proj)
    rec("moe status（文字）：版本、建立時間、detect 會用哪一份", rc == 0 and "版本：修訂本 project" in out and "detect 會用" in out, out.splitlines()[-1][:80] if out else rc)
    shutil.rmtree(os.path.join(proj, ".tts-polyphone"))
    os.remove(sidx)
    rc, out, err = run(["moe", "status"], env, proj)
    rec("都沒有：exit 1、提示 moe download", rc == 1 and "moe download" in out, rc)
    open(os.path.join(tmp, "x.txt"), "w", encoding="utf-8").write("我們一行人去銀行。\n")
    rc, out, err = run(["detect", os.path.join(tmp, "x.txt")], env, proj)
    rec("detect 沒有索引時的訊息：提示 moe download（一鍵下載）或 --moe none", rc == 2 and "moe download" in out and "--moe none" in out, out.strip()[:100])

    # ---- 真的建一份小索引（要 uv：臨時套件 openpyxl）→ 沒有審訂表也能建 → moe-strict 的 detect 可以用
    uv = shutil.which("uv")
    if a.no_build or not uv:
        rec("略過：真的建索引（%s）" % ("--no-build" if a.no_build else "這台電腦沒有 uv"), True)
    else:
        mk = os.path.join(tmp, "mkx.py")
        open(mk, "w", encoding="utf-8").write(
            "import openpyxl, sys\n"
            "rows = {'revised': [('銀行', 'ㄧㄣˊ　ㄏㄤˊ'), ('行為', 'ㄒㄧㄥˊ　ㄨㄟˊ'), ('一行人', 'ㄧ　ㄒㄧㄥˊ　ㄖㄣˊ')], 'concised': [('銀行', 'ㄧㄣˊ　ㄏㄤˊ')]}\n"
            "for kind, ver, out in zip(sys.argv[1::3], sys.argv[2::3], sys.argv[3::3]):\n"
            "    wb = openpyxl.Workbook(); ws = wb.active\n"
            "    ws.append(['字詞名', '字詞號', '注音一式', '變體類型', '變體注音', '釋義'])\n"
            "    for w, z in rows[kind]: ws.append([w, '1', z, '', '', '1.測試用的釋義'])\n"
            "    wb.save(out)\n")
        xr, xc = os.path.join(tmp, "r.xlsx"), os.path.join(tmp, "c.xlsx")
        p = subprocess.run([uv, "run", "--no-project", "--python", "3.12", "--with", "openpyxl", "python", "-X", "utf8", "-I", "-B", mk,
                            "revised", REV, xr, "concised", CON, xc], capture_output=True, timeout=300)
        ok = p.returncode == 0 and os.path.isfile(xr)
        rec("（準備）用 openpyxl 做兩個小 xlsx", ok, p.stderr.decode("utf-8", "replace")[-200:] if not ok else "")
        if ok:
            clean()
            S.site(rev_zip=dict_zip("revised", REV, xlsx=open(xr, "rb").read()), con_zip=dict_zip("concised", CON, xlsx=open(xc, "rb").read()))
            S.reset()
            rc, out, err = dl(build=True)
            ev = events(out)
            d = last(ev, "done")
            rec("下載＋自動建索引（沒有審訂表）：exit 0、共用區 moe/index.json、build 事件", rc == 0 and os.path.isfile(sidx) and any(x.get("event") == "build" for x in ev)
                and d.get("versions") == {"dict": REV, "concised": CON}, (rc, last(ev).get("message", "")[:160]))
            idx = json.load(open(sidx, encoding="utf-8")) if os.path.isfile(sidx) else {}
            m = idx.get("meta", {})
            rec("索引內容：兩部辭典、審訂表空（moe_review 欄為 -）、meta 記版本、下載來源、使用說明",
                "銀行" in idx.get("dict", {}) and "銀行" in idx.get("concised", {}) and idx.get("review") == {} and m.get("sources", {}).get("dict", {}).get("version") == REV
                and m.get("download", {}).get("how") == "moe download" and m.get("usage") == ["conciseddict_10312.pdf", "reviseddict_10312.pdf"], m.get("sources", {}).keys())
            S.reset()
            rc, out, err = dl(build=True)
            rec("再執行：已是最新（exists）、不下載、不重建", rc == 0 and last(events(out)).get("event") == "exists" and not S.gets(".zip"), last(events(out)).get("event"))
            open(os.path.join(tmp, "x.txt"), "w", encoding="utf-8").write("我們一行人去銀行。\n")
            sys.path.insert(0, os.path.join(SKILL, "scripts"))
            import polyphone as P  # noqa: E402
            text = open(os.path.join(tmp, "x.txt"), encoding="utf-8").read()
            old = os.path.join(tmp, "old-detect.tsv")
            with open(old, "w", encoding="utf-8", newline="") as w:
                w.write("\t".join(P.DETECT_COLS_MIN) + "\n")
                for n, at, s in P.sentences(text):
                    for k, c in enumerate(s):
                        if c == "行":
                            w.write("\t".join([os.path.basename(tmp), "x", str(n), str(k), str(at + k), c, "ㄒㄧㄥˊ" if s[k - 1] == "一" else "ㄏㄤˊ",
                                               "-", "-", "-", "-", "-", "-", "-", s]) + "\n")
            rc, out, err = run(["--standard", "moe-strict", "detect", os.path.join(tmp, "x.txt"), "--g2pw-from", old, "--out", os.path.join(tmp, "d.tsv")], env, proj)
            dt = open(os.path.join(tmp, "d.tsv"), encoding="utf-8").read() if os.path.isfile(os.path.join(tmp, "d.tsv")) else ""
            rec("detect（moe-strict、不給 --moe）：自動用共用區的索引、有 moe-dict 的列", rc == 0 and "# detect-moe index.json" in dt and "\tmoe-dict\t" in dt, (rc, out.strip()[-120:]))
            rc, out, err = run(["moe-build"], env, proj)
            rec("moe-build 在沒有 openpyxl 的 Python：exit 2、寫要用 uv 的臨時套件（不丟出 Traceback）", rc == 2 and "openpyxl" in out and "uv run" in out and "Traceback" not in err,
                out.strip()[:100])
            p = subprocess.run([uv, "run", "--no-project", "--python", "3.12", "--with", "openpyxl", "python", "-X", "utf8", "-I", "-B",
                                os.path.join(SKILL, "scripts", "polyphone.py"), "moe-build"], capture_output=True, env=env, cwd=proj, timeout=300)
            out = p.stdout.decode("utf-8", "replace")
            rec("moe-build（不給 --raw）：專案沒有 raw/ → 用共用區 moe/raw、寫共用區的 index.json、沒有審訂表也能建", p.returncode == 0
                and os.path.normcase(sidx) in os.path.normcase(out) and "審訂表：沒有" in out, out.strip()[-120:])

    after = {p: hashlib.sha256(open(os.path.join(SKILL, p), "rb").read()).hexdigest() for p in tree(SKILL)}
    rec("skill 目錄沒有被改動（沒有 __pycache__、沒有下載的檔）", after == skill_before, set(after) ^ set(skill_before))
    S.httpd.shutdown()
    bad = [n for n, ok in RESULTS if not ok]
    print("\n%d／%d PASS" % (len(RESULTS) - len(bad), len(RESULTS)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
