#!/usr/bin/env python3
"""本機假 Azure AI Speech 伺服器（測試用；只用標準函式庫、只綁 127.0.0.1，不連外網）

端點（同 Azure REST）：POST /sts/v1.0/issueToken、GET /cognitiveservices/voices/list、POST /cognitiveservices/v1
- 驗金鑰（Ocp-Apim-Subscription-Key 要等於啟動時給的假金鑰，否則 401）
- 合成：驗 Content-Type、X-Microsoft-OutputFormat、SSML（XML 格式、<speak>／<voice name>、<phoneme alphabet="sapi" ph> 要是注音）→
  依 SSML 產生**固定的**音檔（同一份 SSML 每次 bytes 相同）：每個漢字一個 0.2 秒的合成音節，音色由讀音（phoneme 的注音；
  沒有 phoneme 時用 defaults 指定的讀音，否則用字本身）決定；逗號類停 0.25 秒、句號類停 0.45 秒。
- 模擬故障（control）：auth＝401／403、synth_fail＝接下來幾次合成依序回的狀態（429、500、503、"timeout"、"drop"）、
  region_404＝所有請求回 404、delay＝每次合成多等幾秒、retry_after＝429 帶的 Retry-After 秒數（預設 "0"）、
  max_concurrent＝同時進行的合成超過這個數就回 429（模擬並行超限；1.2.1 配速測試用）。
- 紀錄（log）：每個請求的方法、路徑、金鑰對不對（不存金鑰本身）、SSML 與錯誤。

  用法（程式裡）：srv = FakeAzure(key).start(); srv.url; srv.control.update(...); srv.log; srv.stop()
  用法（獨立）：python fake_azure.py --key <假金鑰> [--url-file <檔>]（Ctrl+C 結束）
"""
import argparse, hashlib, io, json, math, re, struct, sys, threading, time, wave
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NS = "{http://www.w3.org/2001/10/synthesis}"
SR = 24000
SYL = re.compile(r"^[ㄅ-ㄩ]+[ˉˊˇˋ˙]?$")
HAN = re.compile(r"[㐀-鿿豈-﫿]")
COMMA, STOP = "，、；：,;:", "。！？.!?…"
VOICES = [{"Name": "Microsoft Server Speech Text to Speech Voice (zh-TW, HsiaoChenNeural)", "ShortName": "zh-TW-HsiaoChenNeural",
           "Gender": "Female", "Locale": "zh-TW", "LocalName": "曉臻"},
          {"Name": "Microsoft Server Speech Text to Speech Voice (zh-TW, YunJheNeural)", "ShortName": "zh-TW-YunJheNeural",
           "Gender": "Male", "Locale": "zh-TW", "LocalName": "雲哲"},
          {"Name": "Microsoft Server Speech Text to Speech Voice (zh-TW, HsiaoYuNeural)", "ShortName": "zh-TW-HsiaoYuNeural",
           "Gender": "Female", "Locale": "zh-TW", "LocalName": "曉雨"},
          {"Name": "Microsoft Server Speech Text to Speech Voice (en-US, JennyNeural)", "ShortName": "en-US-JennyNeural",
           "Gender": "Female", "Locale": "en-US", "LocalName": "Jenny"}]
_TONES = {}


def tone(label, voice, dur=0.2):
    """一個音節的波形（預設 0.2 秒、24 kHz、int16 list）：音色由 (聲音, 讀音) 的雜湊決定（固定）"""
    k = (voice, label, dur)
    if k not in _TONES:
        h = int(hashlib.sha1(("%s|%s" % k[:2]).encode("utf-8")).hexdigest(), 16)
        f0 = 110.0 + h % 90
        f1, f2 = 300.0 + (h >> 7) % 700, 1000.0 + (h >> 14) % 1600
        n = int(dur * SR)
        amps = []
        for m in range(1, 16):
            f = m * f0
            amps.append((f, math.exp(-((f - f1) / 160.0) ** 2) + 0.7 * math.exp(-((f - f2) / 220.0) ** 2) + 0.02))
        out = []
        for i in range(n):
            t = i / SR
            env = math.sin(math.pi * i / n) ** 0.6
            out.append(int(9000 * env * sum(a * math.sin(2 * math.pi * f * t) for f, a in amps) / 2.2))
        _TONES[k] = [max(-32767, min(32767, x)) for x in out]
    return _TONES[k]


def break_sec(el):
    """<break time="150ms"/>／"0.2s" → 秒；沒有 time → 0.3"""
    t = (el.get("time") or "").strip()
    m = re.match(r"^(\d+(?:\.\d+)?)(ms|s)$", t)
    if not m:
        return 0.3
    return float(m.group(1)) / (1000.0 if m.group(2) == "ms" else 1.0)


def tokens(el, defaults, out):
    """SSML 元素 → [(種類, 標籤, 字)]：('syl', 讀音或字, 字)／('pause', 秒, 標點)／('break', 秒, '')"""
    def text(s, ph=None):
        syls = ph.split() if ph else []
        hz = [c for c in s if HAN.match(c)]
        k = 0
        for c in s:
            if HAN.match(c):
                if syls and len(syls) == len(hz):
                    out.append(("syl", syls[k], c)); k += 1
                elif syls:
                    out.append(("syl", "+".join(syls) + "#%d" % k, c)); k += 1
                else:
                    out.append(("syl", defaults.get(c, c), c))
            elif c.isalnum():
                out.append(("syl", c, c))
            elif c in COMMA:
                out.append(("pause", 0.25, c))
            elif c in STOP:
                out.append(("pause", 0.45, c))
    if el.text and el.tag not in (NS + "phoneme",):
        text(el.text)
    for ch in el:
        if ch.tag == NS + "phoneme":
            text(ch.text or "", ch.get("ph"))
        elif ch.tag == NS + "break":
            out.append(("break", break_sec(ch), ""))
        else:
            tokens(ch, defaults, out)
        if ch.tail:
            text(ch.tail)
    return out


def syl_dur(c, timing):
    """timing["vary"]（1.2.5 測試）：每個字的長度依字的雜湊在 0.12～0.34 秒（固定）；否則 0.2 秒"""
    if not timing.get("vary"):
        return 0.2
    h = int(hashlib.sha1(c.encode("utf-8")).hexdigest(), 16)
    return round(0.12 + (h % 1000) / 1000.0 * 0.22, 4)


def closure(c, timing):
    """timing["closure"]：約 1/3 的字前面有 60～100 ms 的無聲（模擬塞音閉塞；固定）"""
    if not timing.get("closure"):
        return 0.0
    h = int(hashlib.sha1(("c" + c).encode("utf-8")).hexdigest(), 16)
    return 0.06 + (h % 40) / 1000.0 if h % 3 == 0 else 0.0


def render(ssml_bytes, defaults, timing=None):
    """→ (wav bytes, 錯誤)：SSML 不合法 → (None, 原因)。
    timing（control["timing"]，1.2.5 測試用；沒給＝和以前逐位元組相同）：vary＝每個字的長度不同、gap＝字和字之間的無聲（預設 0.03 秒）、
    closure＝部分字前面有塞音閉塞的無聲、pause_after＝{字串: 秒}（唸完這幾個字後停一下，模擬不在標點上的韻律停頓）、
    truth＝list（每次合成 append 一份每個字的真值 [(字, 起, 迄)]，給測試比對切點）"""
    try:
        root = ET.fromstring(ssml_bytes.decode("utf-8"))
    except (ET.ParseError, UnicodeDecodeError) as e:
        return None, "SSML 不是合法的 XML：%s" % e
    if root.tag != NS + "speak" or root.get("version") != "1.0":
        return None, "根元素要是 <speak version=\"1.0\" xmlns=…>"
    vs = root.findall(NS + "voice")
    if len(vs) != 1 or not vs[0].get("name"):
        return None, "要剛好一個 <voice name=…>"
    for ph in root.iter(NS + "phoneme"):
        if ph.get("alphabet") != "sapi":
            return None, "phoneme 的 alphabet 要是 sapi"
        if not ph.get("ph") or not all(SYL.match(s) for s in ph.get("ph").split()):
            return None, "phoneme 的 ph 要是注音音節：%r" % ph.get("ph")
    voice = vs[0].get("name")
    toks = tokens(vs[0], defaults, [])
    tm = timing or {}
    gap = float(tm.get("gap", 0.03))
    pa = tm.get("pause_after") or {}
    sc = float(tm.get("scale", 1.0))        # 整體放慢（>1）：模擬新聲音真的比原片慢很多
    pr = vs[0].find(".//" + NS + "prosody")
    if tm and pr is not None and re.match(r"^[+-]\d+%$", pr.get("rate") or ""):
        sc /= 1 + int(pr.get("rate")[:-1]) / 100.0      # 有 timing 時照 <prosody rate> 變快變慢（音節與字間無聲；停頓不變）
    if tm.get("ignore_break"):
        toks = [t for t in toks if t[0] != "break"]     # 模擬 break 沒有效果
    pcm = [0] * int(0.1 * SR)
    said, truth = "", []
    for kind, x, c in toks:
        if kind == "syl":
            if said:
                pcm += [0] * int(closure(c, tm) * SR)
            st = len(pcm) / SR
            pcm += tone(x, voice, round(syl_dur(c, tm) * sc, 4)) if tm else tone(x, voice)
            truth.append((c, round(st, 4), round(len(pcm) / SR, 4)))
            pcm += [0] * int(gap * sc * SR)
            said += c
            for k, v in pa.items():
                if said.endswith(k):
                    pcm += [0] * int(float(v) * SR)
        else:
            pcm += [0] * int(x * SR)
    pcm += [0] * int(0.1 * SR)
    if isinstance(tm.get("truth"), list):
        tm["truth"].append(truth)
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(struct.pack("<%dh" % len(pcm), *pcm))
    return b.getvalue(), None


class FakeAzure:
    def __init__(self, key, defaults=None, port=0):
        self.key, self.port = key, port
        self.control = {"auth": "ok", "synth_fail": [], "region_404": False, "delay": 0.0, "defaults": dict(defaults or {})}
        self.log, self.lock = [], threading.Lock()
        self.active = self.max_active = 0
        self.httpd = None

    @property
    def url(self):
        return "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def start(self):
        srv = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def reply(self, code, body=b"", ctype="application/json", extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def entry(self, **kw):
                e = {"method": self.command, "path": self.path, "key_ok": self.headers.get("Ocp-Apim-Subscription-Key") == srv.key,
                     "has_key": bool(self.headers.get("Ocp-Apim-Subscription-Key")), "ua": self.headers.get("User-Agent"), "at": time.time()}
                e.update(kw)
                with srv.lock:
                    srv.log.append(e)
                return e

            def common(self):
                c = srv.control
                if c.get("region_404"):
                    self.entry(result=404)
                    self.reply(404, b'{"error":"not found"}')
                    return False
                if self.headers.get("Ocp-Apim-Subscription-Key") != srv.key:
                    self.entry(result=401)
                    self.reply(401, b'{"error":{"code":"401","message":"Access denied due to invalid subscription key."}}')
                    return False
                if c.get("auth") in (401, 403):
                    self.entry(result=c["auth"])
                    self.reply(c["auth"], b'{"error":"denied"}')
                    return False
                return True

            def do_GET(self):
                if self.path != "/cognitiveservices/voices/list":
                    return self.reply(404)
                if not self.common():
                    return
                self.entry(result=200)
                self.reply(200, json.dumps(VOICES, ensure_ascii=False).encode("utf-8"))

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                if self.path == "/sts/v1.0/issueToken":
                    if not self.common():
                        return
                    self.entry(result=200)
                    return self.reply(200, b"fake-access-token", "text/plain")
                if self.path != "/cognitiveservices/v1":
                    return self.reply(404)
                if not self.common():
                    return
                c = srv.control
                with srv.lock:
                    fail = c["synth_fail"].pop(0) if c["synth_fail"] else None
                    srv.active += 1
                    srv.max_active = max(srv.max_active, srv.active)
                    if fail is None and c.get("max_concurrent") and srv.active > c["max_concurrent"]:
                        fail = 429
                try:
                    return self.synth(c, fail, body)
                finally:
                    with srv.lock:
                        srv.active -= 1

            def synth(self, c, fail, body):
                if fail == "timeout":
                    self.entry(result="timeout", ssml=body.decode("utf-8", "replace"))
                    time.sleep(float(c.get("timeout_sleep", 3.0)))
                    return self.reply(504, b"")
                if fail == "drop":
                    self.entry(result="drop")
                    self.close_connection = True
                    return
                if isinstance(fail, int):
                    self.entry(result=fail, ssml=body.decode("utf-8", "replace"))
                    return self.reply(fail, b'{"error":"busy"}', extra={"Retry-After": str(c.get("retry_after", "0"))} if fail == 429 else None)
                ct = self.headers.get("Content-Type", "")
                fmt = self.headers.get("X-Microsoft-OutputFormat", "")
                if not ct.startswith("application/ssml+xml"):
                    self.entry(result=415, error="content-type")
                    return self.reply(415)
                if fmt != "riff-24khz-16bit-mono-pcm":
                    self.entry(result=400, error="format %s" % fmt)
                    return self.reply(400)
                wav, err = render(body, c.get("defaults") or {}, c.get("timing"))
                if err:
                    self.entry(result=400, error=err, ssml=body.decode("utf-8", "replace"))
                    return self.reply(400, json.dumps({"error": err}, ensure_ascii=False).encode("utf-8"))
                if c.get("delay"):
                    time.sleep(float(c["delay"]))
                self.entry(result=200, ssml=body.decode("utf-8"), bytes=len(wav))
                self.reply(200, wav, "audio/x-wav")

        class Srv(ThreadingHTTPServer):
            def handle_error(self, request, client_address):     # 用戶端中途斷線（取消時子行程被結束）：不印 traceback
                if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
                    super().handle_error(request, client_address)
        self.httpd = Srv(("127.0.0.1", self.port), H)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()

    def synth_requests(self):
        with self.lock:
            return [e for e in self.log if e["path"] == "/cognitiveservices/v1"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True)
    ap.add_argument("--url-file", default="")
    ap.add_argument("--defaults", default="", help='JSON：{"字": "讀音"}（沒有 phoneme 時這個字唸成這個讀音）')
    ap.add_argument("--delay", type=float, default=0.0, help="每次合成多等幾秒（畫面測試要看得到進度）")
    a = ap.parse_args()
    s = FakeAzure(a.key, json.loads(a.defaults) if a.defaults else None).start()
    s.control["delay"] = a.delay
    if a.url_file:
        open(a.url_file, "w", encoding="utf-8").write(s.url)
    print(s.url, flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        s.stop()


if __name__ == "__main__":
    sys.exit(main())
