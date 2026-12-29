"""讀音校正：服務與 API 的端到端測試（真的啟動服務，用 HTTP 操作，跟瀏覽器走同一條路）。

  python -X utf8 -I -B test_server.py --skill <tts-polyphone 版本目錄> --fixture <make_fixture.py 的輸出> \
      [--fixture-moe <make_fixture.py --moe 的輸出>] --tmp <暫存目錄> [--no-net] \
      [--media-fixture <tts-polyphone 的 tests/media/make_media_fixture.py 產生的素材目錄> --model <g2pW 模型目錄>] \
      [--tool-100 <讀音校正 1.0.0 版本目錄> --skill-100 <tts-polyphone 1.0.0 版本目錄>]

- --media-fixture：只有影片＋字幕的資料夾（fx-base.mp4 複製 6 份、各配一種字幕）→ 提示匯入、匯入並檢查（L3）、播放片段、輸出 A／C 的
  預覽與執行、不能用的選項（沒有 ffmpeg、沒有 uv）；不加 --no-net 時另跑 L1（比對原聲音）＋C 整支重配音（edge-tts）＋改詞表後只重產有變的段。
  detect 要 uv 與 g2pW 模型（--model 或環境變數 TTS_POLYPHONE_G2PW_MODEL）。
- --tool-100／--skill-100：1.0.0 做的工作資料夾（讀音校正 1.0.0 存的進度）在 1.1.1 照舊能開；skill 1.0.0 時 1.1.1 明確拒絕。
- --tool-110／--skill-110（1.1.1）：讀音校正 1.1.0 做的稿件資料夾與影片資料夾（匯入並檢查過）在 1.1.1 照舊能開；
  skill 1.1.0＋工具 1.1.1：照常可用、「下載 g2pW 模型」灰掉並寫原因、「指定現有模型資料夾」可用。
- g2pW 模型（1.1.1，要 --media-fixture）：下載來源是測試裡開的本機 HTTP 伺服器＋自製的小 zip（TTSPROOF_MODEL_TEST），不連正式來源：
  沒有模型時灰掉與兩個按鈕、沒預覽不准下載、確認畫面、背景下載與進度、取消、續傳、失敗（SHA 不符）寫原因與重試、完成後不重開就變可用、
  已存在不重下；指定現有模型資料夾（選資料夾用 TTSPROOF_PICK_FOLDER 當替身、貼路徑、不完整時拒絕、其他設定照舊）。

- 本工具的資料夾、共用區（TTS_POLYPHONE_HOME）都在 <暫存目錄>，不碰真實的使用者資料。
- 單句重合成只呼叫 edge-tts 一次（一句話）；--no-net 時略過。Azure 一律只產 SSML（TTSPROOF_AZURE_DRYRUN=1），不連網、不讀金鑰。
- Azure（1.2.0，--azure-fixture）：本機假 Azure 伺服器（skill 的 tests/azure/fake_azure.py；TTS_POLYPHONE_AZURE_ENDPOINT）＋假金鑰、暫存共用區：
  已有金鑰（set-azure-key 的 PowerShell 程式預先存的 DPAPI 檔）、自動檢查一次、防護（跨站、Host、沒有 X-TPP）、更換（只改區域／重輸金鑰；
  檢查不通過舊的不動）、401／403／區域不對／連不上／格式錯、互通、單句重合成、C（預覽字數與費用、429／503 重試、進度、取消、接著做、
  只這次用經 stdin）、環境變數來源、刪除；最後掃描假金鑰沒有出現在任何檔案與回應。--skill-111：工具 1.2.0 搭 skill 1.1.x 時 Azure 灰掉。
- 結束時檢查：工作資料夾每個檔 byte 不變、skill 目錄每個檔 byte 不變、服務日誌不含權杖。
"""
import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "payload" / "app"
RESULTS = []
TOOL_VERSION = re.search(r'^TOOL_VERSION = "([^"]+)"', (APP / "ttsproof_skill.py").read_text(encoding="utf-8"), re.M).group(1)


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    detail = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    print(("PASS " if ok else "FAIL ") + name + (("：" + detail) if detail else ""), flush=True)


def tree_sha(root: Path) -> dict:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


class Client:
    def __init__(self, url):
        u = urlsplit(url)
        self.port = u.port
        self.cookie = None
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        c.request("GET", u.path + "?" + u.query)
        r = c.getresponse()
        r.read()
        self.login_status = r.status
        self.location = r.getheader("Location")
        sc = r.getheader("Set-Cookie") or ""
        m = re.match(r"(tpp_s=[^;]+)", sc)
        self.cookie = m.group(1) if m else None
        self.setcookie = sc
        self.first_url = url

    def req(self, method, path, body=None, headers=None, auth=True, raw=False):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)
        h = {"Host": "127.0.0.1:%d" % self.port}
        if auth and self.cookie:
            h["Cookie"] = self.cookie
        if method == "POST" and auth:
            h.update({"Origin": "http://127.0.0.1:%d" % self.port, "X-TPP": "1", "Content-Type": "application/json"})
        h.update(headers or {})
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        b = r.read()
        if raw:
            return r.status, b, dict(r.getheaders())
        try:
            return r.status, json.loads(b.decode("utf-8"))
        except ValueError:
            return r.status, b.decode("utf-8", "replace")


def launch(env, home, paths, idle=120):
    uf = home.parent / ("url-%d.txt" % time.time_ns())
    p = subprocess.run([sys.executable, "-B", str(APP / "ttsproof_launcher.py"), "--home", str(home), "--no-browser",
                        "--url-file", str(uf), "--idle", str(idle)] + [str(x) for x in paths],
                       capture_output=True, env=env, timeout=60)
    out = p.stdout.decode("utf-8", "replace")
    urls = uf.read_text(encoding="utf-8").split("\n") if uf.exists() else []
    if uf.exists():
        uf.unlink()
    return p.returncode, out, p.stderr.decode("utf-8", "replace"), [u for u in urls if u]


def shutdown(env, home):
    p = subprocess.run([sys.executable, "-B", str(APP / "ttsproof_launcher.py"), "--home", str(home), "--shutdown"],
                       capture_output=True, env=env, timeout=60)
    return json.loads(p.stdout.decode("utf-8").strip().splitlines()[-1])



# ---------------------------------------------------------------- 影片＋字幕（1.1.0）
FMTS = ("srt", "vtt", "ass", "ssa", "sbv", "lrc")
EXTRA = {"ㄌㄧㄤˊ": "梁粱", "ㄏㄤˊ": "吭頏", "ㄔㄨㄥˊ": "漴", "ㄓㄤˇ": "仉"}   # 同音字表以外的同音字（測試「自己輸入替換字」用）


def wait_job(cl, did, seen=None, limit=1800):
    t0 = time.time()
    while time.time() - t0 < limit:
        st, j = cl.req("GET", "/api/doc/%s/job" % did)
        job = (j or {}).get("job") if st == 200 else None
        if seen is not None and job:
            seen.append(job)
        if not job or job["state"] != "running":
            return job
        time.sleep(1.0)
    return None


def sentences_tsv(p: Path) -> list:
    lines = [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
    head = lines[0].split("\t")
    return [dict(zip(head, ln.split("\t"))) for ln in lines[1:]]


def new_files(root: Path, before: dict) -> list:
    return sorted(k for k in tree_sha(root) if k not in before)


def fix_run(cl, did, body):
    """預覽 → 確定執行 → 等工作結束 → (預覽, 工作)"""
    st, pv = cl.req("POST", "/api/doc/%s/fix" % did, body=dict(body, dry_run=True))
    if st != 200 or not pv.get("can_run"):
        return pv, None
    st, r = cl.req("POST", "/api/doc/%s/fix" % did, body=dict(body, dry_run=False))
    if st != 202:
        return pv, {"state": "not-started", "error": r}
    return pv, wait_job(cl, did)


def no_tool_path(names) -> str:
    """PATH 拿掉含有這些執行檔的目錄（測「沒有 ffmpeg」用）"""
    keep = []
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if d and not any(os.path.isfile(os.path.join(d, n)) for n in names):
            keep.append(d)
    return os.pathsep.join(keep)


def media_tests(a, skill: Path, tmp: Path, env0: dict):
    mf = Path(a.media_fixture).resolve()
    home = tmp / "home-media"
    home.mkdir()
    env = dict(env0, TTS_POLYPHONE_PROOFREAD_HOME=str(home))
    if a.model:
        env["TTS_POLYPHONE_G2PW_MODEL"] = a.model
    m6 = tmp / "work" / "影片六種"
    m6.mkdir(parents=True)
    for ext in FMTS:
        shutil.copyfile(mf / "fx-base.mp4", m6 / ("第1課-%s.mp4" % ext))
        shutil.copyfile(mf / ("fx-base." + ext), m6 / ("第1課-%s.%s" % (ext, ext)))
    orig = tree_sha(m6)

    # ---- 開啟：只有影片＋字幕 → 提示要先匯入
    code, out, err, urls = launch(env, home, [m6 / "第1課-srt.mp4"], idle=600)
    rec("影片：對影片檔按右鍵 → 開它所在的資料夾（6 支 mp4＋6 種字幕）", code == 0 and '"open"' in out and len(urls) == 1, out.strip()[:120])
    cl = Client(urls[0])
    did = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "").group(1)
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    md = d.get("media", {})
    rec("影片：第一次開啟 0 處、6 支列為「要先匯入」（字幕 6 種副檔名）", st == 200 and d["items"] == [] and len(md.get("pending", [])) == 6
        and sorted(p["subs"].rsplit(".", 1)[1] for p in md["pending"]) == sorted(FMTS), json.dumps(md.get("pending", [])[:2], ensure_ascii=False)[:160])
    caps = md.get("caps", {})
    rec("影片：外部程式偵測（ffmpeg、uv、g2pW 模型）", all(caps.get(k, {}).get("ok") for k in ("ffmpeg", "uv", "model")), json.dumps(caps, ensure_ascii=False)[:200])
    st, r = cl.req("POST", "/api/doc/%s/fix" % did, body={"dry_run": True, "stem": "第1課-srt", "mode": "a"})
    rec("影片：還沒匯入就輸出 → 404（不猜）", st == 404, str(st))
    st, plan = cl.req("POST", "/api/doc/%s/prepare" % did, body={"dry_run": True, "level": "L3"})
    rec("匯入並檢查（預覽）：匯入 6、detect 6、L3 試聽清單；寫明不連網、原檔不改", st == 200 and len(plan.get("imports", [])) == 6
        and len(plan.get("steps", [])) == 3 and plan.get("net") is False and "不會被修改" in plan.get("untouched", ""), json.dumps(plan.get("steps"), ensure_ascii=False)[:200])
    rec("匯入並檢查（預覽）不寫任何檔", tree_sha(m6) == orig)
    st, r = cl.req("POST", "/api/doc/%s/prepare" % did, body={"dry_run": False, "level": "L3"})
    st2, r2 = cl.req("POST", "/api/doc/%s/prepare" % did, body={"dry_run": False, "level": "L3"})
    rec("匯入並檢查：背景執行（202）；還在跑時再按 → 409", st == 202 and st2 == 409 and r2.get("error") == "busy", "%s %s" % (st, st2))
    seen = []
    t0 = time.time()
    job = wait_job(cl, did, seen)
    run_seen = [x for x in seen if x["state"] == "running"]
    rec("匯入並檢查：有進度（步驟狀態、執行紀錄、經過時間）", run_seen and any(s["state"] == "running" for x in run_seen for s in x["steps"])
        and any(x["log"] for x in run_seen), "輪詢 %d 次、執行中 %d 次" % (len(seen), len(run_seen)))
    rec("匯入並檢查：完成（3 步都完成、exit 0）", job and job["state"] == "done" and all(s["state"] == "done" for s in job["steps"]),
        "%s %.0f 秒 %s" % (job and job["state"], time.time() - t0, "\n".join((job or {}).get("log", [])[-3:])[:300]))
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    items = d.get("items", [])
    by_stem = {}
    for it in items:
        by_stem.setdefault(it["id"].split("@")[0], []).append(it)
    rec("匯入後列出要確認的地方：6 支都有、每支處數相同", sorted(by_stem) == sorted("第1課-%s" % e for e in FMTS)
        and len({len(v) for v in by_stem.values()}) == 1 and items, {k: len(v) for k, v in by_stem.items()})
    rec("L3：每處都標「原片只供試聽（L3）」、沒有自動判讀（沒有 exact／clear／unsure、沒有 TTS 唸成）",
        items and all(it["kinds"] == ["media-listen"] and it["level"] == "L3" and it["verify"]["tier"] == "listen" and not it["verify"]["pred"]
                      and not it["audio"]["sentence"] and not it["audio"]["refs"] for it in items), json.dumps(items[0]["why"] if items else [], ensure_ascii=False))
    rec("L3：畫面用的文字沒有 exact／clear／unsure", not any(re.search(r"exact|clear|unsure", " ".join(it["why"] + it["kind_labels"])) for it in items))
    ok_t, bad = True, []
    for stem, its in by_stem.items():
        sl = sentences_tsv(m6 / ".tts-polyphone" / "media" / stem / (stem + ".sentences.tsv"))
        for it in its:
            s = next(x for x in sl if int(x["char_from"]) <= it["pos"] < int(x["char_to"]))
            seg = it["audio"]["segment"] or {}
            # 1.2.3：這一句剛好是幾條完整的字幕 → sentences.tsv 靜音校正過的時間前後只留 30 ms（校正不到的一邊用字幕時間）；不再前後各補 0.4 秒
            st0, st1, sb0, sb1 = float(s["start"]), float(s["end"]), float(s["sub_start"]), float(s["sub_end"])
            e0 = st0 - 0.03 if abs(st0 - max(0.0, sb0 - 0.3)) > 0.0015 else sb0
            e1s = {st1 + 0.03, sb1}
            rg = it["audio"].get("range") or {}
            if (not seg or seg.get("basis") != "cue" or abs(seg["start"] - max(0.0, e0)) > 0.001 or min(abs(seg["end"] - x) for x in e1s) > 0.001
                    or seg.get("from") != "video" or rg.get("text") != s["text"] or rg.get("text", "")[rg.get("k", 0)] != it["char"]):
                ok_t = False
                bad.append(it["id"])
    rec("播放（1.2.3）：每處播影片的這一句（一條字幕剛好一句：sentences.tsv 校正後的時間前後只留 30 ms，不再前後補 0.4 秒；附播放的文字）", ok_t, ",".join(bad[:4]))
    key = items[0]["audio"]["segment"]["key"] if items else "0" * 16
    st, b, hd = cl.req("GET", "/api/doc/%s/audio/%s" % (did, key), headers={"Range": "bytes=0-99"}, raw=True)
    rec("播放：匯入的 wav 以 Range 讀取（206、audio/wav）", st == 206 and len(b) == 100 and hd.get("Content-Type") == "audio/wav", "%s %s" % (st, hd.get("Content-Type")))
    imps = {x["stem"]: x for x in d["media"]["imports"]}
    rec("影片區：6 支都已匯入、已檢查（L3、原因：指定 --level L3）、字幕格式正確", len(imps) == 6 and all(x["checked"] and x["level"] == "L3" for x in imps.values())
        and sorted(x["format"] for x in imps.values()) == sorted(FMTS), json.dumps({k: (v["format"], v["level"]) for k, v in imps.items()}, ensure_ascii=False)[:200])
    after = tree_sha(m6)
    rec("匯入並檢查：原影片、原字幕 byte 不變；新檔只在 .tts-polyphone/", all(after.get(k) == v for k, v in orig.items())
        and all(k.startswith(".tts-polyphone") for k in new_files(m6, orig)), "新檔 %d" % len(new_files(m6, orig)))
    it0 = by_stem["第1課-srt"][0]
    st, r = cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": d["session"]["rev"], "decisions": {it0["id"]: {"state": "confirmed", "reading": it0["expected"]}}})
    rec("L3 的一處可以確認、存檔", st == 200 and r.get("progress", {}).get("confirmed") == 1, json.dumps(r, ensure_ascii=False)[:120])

    # ---- 輸出 A
    body = {"stem": "第1課-srt", "mode": "a", "engine": "edge-tts"}
    st, r = cl.req("POST", "/api/doc/%s/fix" % did, body=dict(body, dry_run=False))
    rec("輸出：沒有先預覽就執行 → 409（先顯示 --dry-run 預覽）", st == 409 and r.get("error") == "need_preview", str(st))
    b0 = tree_sha(m6)
    pv, job = fix_run(cl, did, body)
    rec("輸出 A：預覽是 media fix --dry-run 的內容（不合成、不連網）", pv.get("ok") and "dry-run" in pv.get("preview", "") and "沒有合成" in pv.get("preview", ""),
        (pv.get("preview") or pv.get("message") or "")[:80])
    nf = [x["name"] for x in (job or {}).get("result", {}).get("new_files", [])]
    rec("輸出 A：背景執行完成，fixed/ 新增替換稿、條目對照、句子表、修正計畫", job and job["state"] == "done" and job["exit"] == 0
        and sorted(nf) == sorted("第1課-srt" + x for x in (".tts.txt", ".fix-cues.tsv", ".fix-sentences.tsv", ".fix.tsv")), json.dumps(nf, ensure_ascii=False))
    b1 = tree_sha(m6)
    pv, job = fix_run(cl, did, body)
    nf2 = [x["name"] for x in (job or {}).get("result", {}).get("new_files", [])]
    b2 = tree_sha(m6)
    rec("輸出 A 再一次：只新增 -2、不覆蓋上一次的檔", job and job["exit"] == 0 and nf2 and all(n.startswith("第1課-srt-2.") for n in nf2)
        and all(b2.get(k) == v for k, v in b1.items() if k.startswith("fixed")), json.dumps(nf2, ensure_ascii=False))
    pv, job = fix_run(cl, did, dict(body, engine="azure", stem="第1課-vtt"))
    nf3 = [x["name"] for x in (job or {}).get("result", {}).get("new_files", [])]
    ssml = (m6 / "fixed" / "第1課-vtt.ssml").read_text(encoding="utf-8") if (m6 / "fixed" / "第1課-vtt.ssml").is_file() else ""
    rec("輸出 A（Azure）：SSML 寫進 fixed/、有 sapi 注音（不連網）", job and job["exit"] == 0 and "第1課-vtt.ssml" in nf3 and 'alphabet="sapi"' in ssml, json.dumps(nf3, ensure_ascii=False))
    cb = {"stem": "第1課-srt", "mode": "c", "engine": "azure"}
    st, pv = cl.req("POST", "/api/doc/%s/fix" % did, body=dict(cb, dry_run=True))
    st2, r2 = cl.req("POST", "/api/doc/%s/fix" % did, body=dict(cb, dry_run=False))
    az = pv.get("azure") or {}
    rec("輸出 C（Azure，1.2.0）：預覽有 SSML、要送的段數與字數、預估費用（不連網、不讀金鑰）；測試模式沒有真的金鑰 → 執行 409 no_azure",
        st == 200 and pv.get("ok") and pv.get("ssml") and az.get("segments") and az.get("send_text_chars") and (az.get("estimate") or {}).get("usd_high") is not None
        and st2 == 409 and r2.get("error") == "no_azure", json.dumps({k: az.get(k) for k in ("segments", "requests", "send_text_chars")}, ensure_ascii=False))
    cue_tests(cl, did, m6)
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    fx = {x["stem"]: x["fixed"] for x in d["media"]["imports"]}
    rec("影片區列出 fixed/ 的輸出", len(fx.get("第1課-srt", [])) == 8 and len(fx.get("第1課-vtt", [])) == 4, json.dumps({k: len(v) for k, v in fx.items()}, ensure_ascii=False))
    after = tree_sha(m6)
    rec("輸出：原影片、原字幕、匯入的原文稿 byte 不變；新檔只在 .tts-polyphone/ 與 fixed/", all(after.get(k) == v for k, v in orig.items())
        and all(after.get(k) == v for k, v in b0.items() if k.endswith(".txt") and "/media/" in k.replace("\\", "/"))
        and all(k.replace("\\", "/").startswith((".tts-polyphone/", "fixed/")) for k in new_files(m6, orig)))
    st, lg = cl.req("GET", "/api/doc/%s/log" % did)
    acts = [x["action"] for x in lg.get("log", [])]
    rec("進度紀錄：匯入並檢查、輸出都記一筆", "匯入並檢查（完成）" in acts and acts.count("輸出（完成）") >= 3, "、".join(acts[-6:]))
    shutdown(env, home)

    # ---- 不能用的選項灰掉並寫原因：沒有 ffmpeg、沒有 uv
    home2 = tmp / "home-noff"
    home2.mkdir()
    empty = tmp / "empty-bin"
    empty.mkdir()
    env2 = dict(env, TTS_POLYPHONE_PROOFREAD_HOME=str(home2), TTS_POLYPHONE_FFMPEG=str(empty), PATH=no_tool_path(("ffmpeg.exe", "ffprobe.exe", "ffmpeg", "ffprobe")))
    mn = tmp / "work" / "沒匯入"
    mn.mkdir()
    shutil.copyfile(mf / "fx-base.mp4", mn / "x.mp4")
    shutil.copyfile(mf / "fx-base.srt", mn / "x.srt")
    code, out, err, urls = launch(env2, home2, [m6, mn])
    cs = [Client(u) for u in urls]
    ids2 = [re.match(r"^/d/([0-9a-f]{12})$", c.location).group(1) for c in cs]
    st, dn = cs[1].req("GET", "/api/doc/%s/data" % ids2[1])
    cf = dn.get("media", {}).get("caps", {}).get("ffmpeg", {})
    rec("沒有 ffmpeg：偵測到並寫原因（含安裝方式）", st == 200 and cf.get("ok") is False and "ffmpeg" in (cf.get("hint") or ""), (cf.get("hint") or "")[:80])
    st, r = cs[1].req("POST", "/api/doc/%s/prepare" % ids2[1], body={"dry_run": True})
    rec("沒有 ffmpeg：匯入並檢查 → 409（不執行）", st == 409 and r.get("error") == "no_ffmpeg", str(st))
    st, r = cs[0].req("POST", "/api/doc/%s/fix" % ids2[0], body={"dry_run": True, "stem": "第1課-srt", "mode": "c", "engine": "edge-tts"})
    st2, r2 = cs[0].req("POST", "/api/doc/%s/fix" % ids2[0], body={"dry_run": True, "stem": "第1課-srt", "mode": "a", "engine": "edge-tts"})
    st3, d0 = cs[0].req("GET", "/api/doc/%s/data" % ids2[0])
    ab = {x["stem"]: x.get("a_block") for x in d0.get("media", {}).get("imports", [])}
    rec("沒有 ffmpeg：C、影片的 A 都不能用（409、寫原因：A 的預覽要 ffprobe 讀影格率）；影片區的 A 也標出原因",
        st == 409 and r.get("error") == "no_ffmpeg" and st2 == 409 and "ffprobe" in r2.get("message", "") and ab and all(ab.values()), "%s %s" % (st, st2))
    shutdown(env2, home2)
    home3 = tmp / "home-nouv"
    home3.mkdir()
    env3 = dict(env, TTS_POLYPHONE_PROOFREAD_HOME=str(home3), TTS_POLYPHONE_UV=str(empty / "uv-missing.exe"))
    code, out, err, urls = launch(env3, home3, [m6])
    c3 = Client(urls[0])
    d3 = re.match(r"^/d/([0-9a-f]{12})$", c3.location).group(1)
    st, dd = c3.req("GET", "/api/doc/%s/data" % d3)
    cu = dd.get("media", {}).get("caps", {}).get("uv", {})
    st1, r1 = c3.req("POST", "/api/doc/%s/prepare" % d3, body={"dry_run": True, "level": "L1", "stems": ["第1課-srt"]})
    st2, r2 = c3.req("POST", "/api/doc/%s/fix" % d3, body={"dry_run": True, "stem": "第1課-srt", "mode": "c", "engine": "edge-tts"})
    rec("沒有 uv：偵測到並寫原因；L1 檢查 → 409；C 預覽可以看、但不能執行（寫原因）", cu.get("ok") is False and "uv" in (cu.get("hint") or "")
        and st1 == 409 and r1.get("error") == "no_uv" and st2 == 200 and not r2.get("can_run") and "uv" in r2.get("why", ""), "%s %s %s" % (st1, st2, r2.get("why", "")[:40]))
    shutdown(env3, home3)
    rec("影片（六種）：整個測試後原影片、原字幕 byte 不變", all(tree_sha(m6).get(k) == v for k, v in orig.items()))

    # ---- 連網：L1（比對原聲音）＋ C 整支重配音 ＋ 改詞表後只重產有變的段
    if a.no_net:
        rec("影片 L1＋C（edge-tts）", True, "略過（--no-net）")
        return
    m1 = tmp / "work" / "影片一支"
    m1.mkdir()
    shutil.copyfile(mf / "fx-base.mp4", m1 / "base.mp4")
    shutil.copyfile(mf / "fx-base.srt", m1 / "base.srt")
    o1 = tree_sha(m1)
    code, out, err, urls = launch(env, home, [m1], idle=900)
    cl = Client(urls[0])
    did = re.match(r"^/d/([0-9a-f]{12})$", cl.location).group(1)
    st, plan = cl.req("POST", "/api/doc/%s/prepare" % did, body={"dry_run": True, "level": "L1"})
    st, r = cl.req("POST", "/api/doc/%s/prepare" % did, body={"dry_run": False, "level": "L1"})
    t0 = time.time()
    job = wait_job(cl, did)
    rec("L1：匯入、detect、比對原聲音、原片檢查 4 步完成；預覽寫明會連 edge-tts", plan.get("net") is True and job and job["state"] == "done"
        and len(job["steps"]) == 4, "%s %.0f 秒" % (job and job["state"], time.time() - t0))
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    imp = d["media"]["imports"][0] if d["media"]["imports"] else {}
    l1 = [it for it in d["items"] if it["level"] == "L1"]
    rec("L1：比對到 HsiaoChen +0%，有 L1 判讀（唸錯／無法確定，附這句的合成與參考音）", (imp.get("voice") or {}).get("passed") and l1
        and all(it["verify"]["tier"] in ("exact", "clear", "unsure", "fail") for it in l1) and any(it["audio"]["sentence"] for it in l1),
        "%s；L1 %d 處、L3 %d 處" % (json.dumps(imp.get("voice"), ensure_ascii=False), len(l1), sum(1 for it in d["items"] if it["level"] == "L3")))
    cbody = {"stem": "base", "mode": "c", "engine": "edge-tts", "voice": "", "no_extend": False, "narration_only": False}
    t0 = time.time()
    pv, job = fix_run(cl, did, cbody)
    res = (job or {}).get("result") or {}
    nf = [x["name"] for x in res.get("new_files", [])]
    rec("輸出 C（edge-tts）：預覽 → 確定執行 → 背景完成；fixed/ 有新影片＋新字幕＋報告", pv.get("ok") and pv.get("can_run") and job and job["state"] == "done"
        and "base.mp4" in nf and "base.srt" in nf and "base.fix-report.md" in nf, "%s exit %s %.0f 秒 %s" % (job and job["state"], job and job["exit"], time.time() - t0, res.get("summary", "")[:160]))
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    cv = [it for it in d["items"] if it.get("c_verify")]
    ck = [it for it in d["items"] if set(it["kinds"]) & {"c-wrong", "c-unsure"}]
    m_ = re.search(r"唸錯 (\d+)、試聽 (\d+)", res.get("summary", ""))
    want_c = int(m_.group(1)) + int(m_.group(2)) if m_ else -1
    rec("C 的自驗結果回到確認清單（每處附重配音的這一段；唸錯／無法確定的另外標出）", cv and all(it["audio"].get("c_segment") for it in cv)
        and len({it["pos"] for it in ck}) == want_c, "自驗 %d 處、標出 %d 處（報告 唸錯＋試聽 %d）" % (len(cv), len(ck), want_c))
    # 改詞表（工具的「確認 → 匯入詞表」）→ 修正計畫過期 → 再出 C：只重產有變的段
    text = (m1 / ".tts-polyphone" / "media" / "base" / "base.txt").read_text(encoding="utf-8")
    p2 = text.find("接著")
    pick = None
    for it in sorted(d["items"], key=lambda x: (x["lexicon"] is not None, x["pos"])):
        if it["pos"] < p2:
            continue
        cur = it["tts_sentence"][it["k"]]          # 目前送出的字（詞表已經換過時是替換字）：要換成不同的字，詞表才真的改變
        for c in it["candidates"]:
            if c["reading"] != it["expected"]:
                continue
            alts = [h for h in c["homophones"] if h != cur]
            # 同音字表上「目前的字」以外的字，C 自驗時都當參考句合成過（那段文字已經在快取裡）；要驗「有變的段真的新合成」，
            # 改走畫面上「自己輸入替換字」：輸入表外的同音字（EXTRA），而且不能出現在原文
            free = [h for h in alts[1:] if h in c["free_homophones"]]
            free += [h for h in EXTRA.get(c["reading"], "") if h != cur and h not in text and h not in alts]
            if free:
                pick = (it, c, free[0])
                break
        if pick:
            break
    ok = False
    detail = "第 2 段沒有可改的位置"
    if pick:
        it, c, repl = pick
        st, r = cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": d["session"]["rev"],
                                                                  "decisions": {it["id"]: {"state": "confirmed", "reading": c["reading"], "repl": repl}}})
        st, pr = cl.req("POST", "/api/doc/%s/import" % did, body={"dry_run": True})
        rows = pr.get("rows", [])
        for x in rows:
            x["on_conflict"] = "replace"
        st, ir = cl.req("POST", "/api/doc/%s/import" % did, body={"dry_run": False, "rows": rows, "base_rev": r.get("rev")})
        st, d2 = cl.req("GET", "/api/doc/%s/data" % did)
        stale = (d2["media"]["imports"][0].get("plan") or {}).get("stale")
        pv, job = fix_run(cl, did, cbody)
        summ = ((job or {}).get("result") or {}).get("summary", "")
        nf2 = [x["name"] for x in ((job or {}).get("result") or {}).get("new_files", [])]
        seg_new = next((n for n in nf2 if n.endswith(".fix-segments.tsv")), None)

        def segs(path):
            rows = sentences_tsv(path) if path and path.is_file() else []
            return {r["seg"]: (r["text"], r["synth"]) for r in rows}
        s1, s2 = segs(m1 / "fixed" / "base.fix-segments.tsv"), segs(m1 / "fixed" / seg_new if seg_new else None)
        changed = [k for k in s1 if k in s2 and s1[k][0] != s2[k][0]]
        same = [k for k in s1 if k in s2 and s1[k][0] == s2[k][0]]
        ok = (bool(stale) and job and job["state"] == "done" and len(changed) == 1 and same and all(s2[k][1] == "new" for k in changed)
              and all(s2[k][1] == "cache" for k in same) and "新合成 1、快取 %d" % len(same) in summ)
        summ = "有變的段 %s（%s）、沒變的段 %s（%s）；%s" % (",".join(changed), ",".join(s2[k][1] for k in changed), ",".join(same),
                                                ",".join(s2[k][1] for k in same), summ)
        detail = "改 %s「%s」→「%s」（原本送出「%s」）；匯入 %s；過期 %s；%s" % (it["id"], it["char"], repl, it["tts_sentence"][it["k"]],
                                                              json.dumps((ir.get("counts") or {}), ensure_ascii=False), stale, summ[:140])
    rec("改詞表後：修正計畫標「過期」；再出 C 只重產有變的段（新合成 1、快取 1）", ok, detail)
    after = tree_sha(m1)
    rec("影片（一支）：原影片、原字幕 byte 不變；新檔只在 .tts-polyphone/ 與 fixed/", all(after.get(k) == v for k, v in o1.items())
        and all(k.replace("\\", "/").startswith((".tts-polyphone/", "fixed/")) for k in new_files(m1, o1)))
    shutdown(env, home)


def compat_tests(a, skill: Path, tmp: Path, env0: dict):
    """讀音校正 1.0.0 存的進度 → 1.1.0 照舊能開（進度檔格式不變）；skill 1.0.0 → 1.1.0 開啟時明確拒絕"""
    t100 = Path(a.tool_100).resolve()
    s100 = Path(a.skill_100).resolve() if a.skill_100 else skill
    fx = tmp / "work" / "lesson-100"
    shutil.copytree(a.fixture, fx)
    h = tmp / "home-100"
    h.mkdir()
    e100 = dict(env0, TTS_POLYPHONE_SKILL=str(s100), TTS_POLYPHONE_PROOFREAD_HOME=str(h))
    L100 = t100 / "payload" / "app" / "ttsproof_launcher.py"
    uf = tmp / "url-100.txt"
    p = subprocess.run([sys.executable, "-B", str(L100), "--home", str(h), "--no-browser", "--url-file", str(uf), "--idle", "120", str(fx)],
                       capture_output=True, env=e100, timeout=60)
    u = uf.read_text(encoding="utf-8").split("\n")[0] if uf.exists() else ""
    if uf.exists():
        uf.unlink()
    c = Client(u) if u else None
    did = re.match(r"^/d/([0-9a-f]{12})$", c.location).group(1) if c else ""
    st, d = c.req("GET", "/api/doc/%s/data" % did) if c else (0, {})
    ids = [x["id"] for x in d.get("items", [])]
    decs = {ids[0]: {"state": "confirmed", "reading": d["items"][0]["expected"]}, ids[1]: {"state": "later"}} if len(ids) > 1 else {}
    st, r = c.req("POST", "/api/doc/%s/session" % did, body={"base_rev": d["session"]["rev"], "decisions": decs}) if c else (0, {})
    sp = h / "state" / "docs" / did / "session.json"
    s0 = json.loads(sp.read_text(encoding="utf-8")) if sp.is_file() else {}
    subprocess.run([sys.executable, "-B", str(L100), "--home", str(h), "--shutdown"], capture_output=True, env=e100, timeout=60)
    rec("相容（準備）：讀音校正 1.0.0（tts-polyphone %s）開啟並存了進度" % s100.name, st == 200 and s0.get("tool_version") == "1.0.0"
        and s0.get("format") == "tts-proofread-session/1" and len(s0.get("decisions", {})) == 2, "%s %s" % (st, s0.get("tool_version")))
    e110 = dict(env0, TTS_POLYPHONE_PROOFREAD_HOME=str(h))
    code, out, err, urls = launch(e110, h, [fx])
    c2 = Client(urls[0]) if urls else None
    st, d2 = c2.req("GET", "/api/doc/%s/data" % did) if c2 else (0, {})
    dd = d2.get("session", {}).get("decisions", {})
    rec("相容：1.0.0 做的工作資料夾在 %s 照舊能開，1.0.0 存的決定都在（同一個 id、進度檔格式 tts-proofread-session/1）" % TOOL_VERSION,
        st == 200 and d2.get("tool_version") == TOOL_VERSION and {k: v.get("state") for k, v in dd.items()} == {k: v["state"] for k, v in s0.get("decisions", {}).items()}
        and d2["session"]["rev"] == s0.get("rev"), "rev %s／%s" % (d2.get("session", {}).get("rev"), s0.get("rev")))
    if c2:
        st, r = c2.req("POST", "/api/doc/%s/session" % did, body={"base_rev": d2["session"]["rev"], "decisions": dd})
        s1 = json.loads(sp.read_text(encoding="utf-8"))
        rec("相容：1.1.1 存檔後進度檔格式不變（format 相同、欄位是 1.0.0 的超集合）", st == 200 and s1.get("format") == s0.get("format")
            and set(s0) <= set(s1), ",".join(sorted(set(s1) - set(s0))) or "欄位相同")
    shutdown(e110, h)
    h2 = tmp / "home-oldskill"
    h2.mkdir()
    e_old = dict(env0, TTS_POLYPHONE_SKILL=str(s100), TTS_POLYPHONE_PROOFREAD_HOME=str(h2))
    code, out, err, urls = launch(e_old, h2, [fx])
    rec("skill %s 時讀音校正 1.1.1 開啟 → 明確拒絕（exit 2、提示先更新 skill、沒有啟動服務）" % s100.name, code == 2 and "版本太舊" in err and "更新" in err
        and "1.1.0" in err and not urls and not (h2 / "state" / "instance.json").exists(), err.strip()[:120])


# ---------------------------------------------------------------- g2pW 模型（1.1.1）：下載、取消與續傳、失敗與重試、指定現有資料夾
MODEL_FILES = ("version", "g2pw.onnx", "config.py", "POLYPHONIC_CHARS.txt", "MONOPHONIC_CHARS.txt")


class ModelSrv:
    """本機的假下載來源（只聽 127.0.0.1）：Range 續傳；slow＝每 8 KB 停一下（測取消）；corrupt＝內容換掉一個 byte（測 SHA 不符）"""

    def __init__(self, data: bytes):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.data, self.log, self.slow, self.corrupt = data, [], 0.0, False
        srv = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                srv.log.append(self.headers.get("Range"))
                body = srv.data if not srv.corrupt else srv.data[:100] + bytes([srv.data[100] ^ 0xFF]) + srv.data[101:]
                start = 0
                rg = self.headers.get("Range")
                if rg and rg.startswith("bytes="):
                    start = int(rg[6:].split("-")[0])
                    self.send_response(206)
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (start, len(body) - 1, len(body)))
                else:
                    self.send_response(200)
                self.send_header("Content-Length", str(len(body) - start))
                self.end_headers()
                try:
                    for i in range(start, len(body), 8192):
                        self.wfile.write(body[i:i + 8192])
                        if srv.slow:
                            time.sleep(srv.slow)
                except OSError:
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/G2PWModel-test.zip" % self.httpd.server_address[1]


def fake_model_zip() -> tuple:
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        for f in MODEL_FILES:
            z.writestr("G2PWModel/" + f, b"v3.0" if f == "version" else os.urandom(600000) if f == "g2pw.onnx" else ("# %s\n" % f).encode())
    raw = b.getvalue()
    return raw, 600000 + 4 + sum(len(("# %s\n" % f).encode()) for f in MODEL_FILES[2:])


def wait_model(cl, until, limit=120):
    t0, j = time.time(), None
    while time.time() - t0 < limit:
        st, r = cl.req("GET", "/api/model")
        j = r.get("job") if st == 200 else None
        if j and until(j):
            return j
        time.sleep(0.2)
    return j


def model_tests(a, skill: Path, tmp: Path, env0: dict):
    mf = Path(a.media_fixture).resolve()
    raw, unpacked = fake_model_zip()
    srv = ModelSrv(raw)
    test_src = json.dumps({"url": srv.url, "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw), "unpacked": unpacked, "timeout": 10})
    vid = tmp / "work" / "影片模型"
    vid.mkdir(parents=True)
    shutil.copyfile(mf / "fx-base.mp4", vid / "第2課.mp4")
    shutil.copyfile(mf / "fx-base.srt", vid / "第2課.srt")
    before_vid = tree_sha(vid)

    # ---- A：沒有模型 → 下載（先預覽、取消、續傳、失敗、重試）
    home, shared = tmp / "home-model", tmp / "shared-model"
    home.mkdir()
    shared.mkdir()
    env = dict(env0, TTS_POLYPHONE_PROOFREAD_HOME=str(home), TTS_POLYPHONE_HOME=str(shared), TTSPROOF_MODEL_TEST=test_src,
               NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
    env.pop("TTS_POLYPHONE_G2PW_MODEL", None)
    dest = shared / "models" / "G2PWModel"
    stage = shared / "models" / ".G2PWModel.download"
    code, out, err, urls = launch(env, home, [vid], idle=600)
    cl = Client(urls[0])
    did = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "").group(1)
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    mc = d.get("media", {}).get("caps", {}).get("model", {})
    rec("模型：沒有模型 → 提醒寫兩個按鈕、可以從這裡下載（skill %s）" % skill.name, st == 200 and mc.get("ok") is False and "下載 g2pW 模型" in (mc.get("hint") or "")
        and (mc.get("download") or {}).get("ok") is True, json.dumps(mc, ensure_ascii=False)[:200])
    st, r = cl.req("POST", "/api/doc/%s/prepare" % did, body={"dry_run": True, "level": "L3"})
    rec("模型：沒有模型時「匯入並檢查」灰掉（409 no_model、寫原因）", st == 409 and r.get("error") == "no_model", "%s %s" % (st, r.get("error")))
    st, r = cl.req("POST", "/api/model/download", body={})
    rec("模型：沒看過確認畫面就按下載 → 409（要先預覽）", st == 409 and r.get("error") == "need_preview", "%s %s" % (st, r.get("error")))
    st, pv = cl.req("POST", "/api/model/preview", body={})
    p = pv.get("preview") or {}
    rec("模型：確認畫面＝skill 的預覽（來源、授權 Apache-2.0、大小、位置、磁碟空間；不下載）", st == 200 and p.get("source") == srv.url and p.get("license") == "Apache-2.0"
        and p.get("size") == len(raw) and p.get("enough") and p.get("need", 0) > len(raw) and not srv.log and not stage.exists() and not dest.exists(),
        json.dumps({k: p.get(k) for k in ("license", "size", "dest", "enough")}, ensure_ascii=False))
    rec("模型：確認畫面上的位置不是本機完整路徑（~/… 或 …/）", p.get("dest", "").startswith(("~/", "…/")) and p["dest"].endswith("models/G2PWModel"), p.get("dest"))
    srv.slow = 0.05
    st, r = cl.req("POST", "/api/model/download", body={})
    rec("模型：確認後在背景下載（202）", st == 202 and (r.get("job") or {}).get("state") == "running", st)
    j = wait_model(cl, lambda j: j["state"] != "running" or j["done"] > 0)
    rec("模型：進度（已下載 bytes／總 bytes、百分比）", j and j["state"] == "running" and 0 < j["done"] < j["total"] == len(raw) and 0 < j["percent"] < 100,
        "%s %s/%s %s%%" % (j and j["state"], j and j["done"], j and j["total"], j and j["percent"]))
    st, _ = cl.req("POST", "/api/model/download", body={})
    rec("模型：下載中再按一次 → 409（同時只有一個）", st == 409)
    st, _ = cl.req("POST", "/api/model/cancel", body={})
    j = wait_model(cl, lambda j: j["state"] != "running")
    part = stage / "G2PWModel-v2-onnx.zip.part"
    have = part.stat().st_size if part.is_file() else -1
    rec("模型：取消 → 狀態 cancelled、已下載的部分留著、沒有半套模型", st == 200 and j and j["state"] == "cancelled" and 0 < have < len(raw) and not dest.exists(),
        "%s 已下載 %d" % (j and j["state"], have))
    srv.slow = 0
    srv.log.clear()
    st, pv = cl.req("POST", "/api/model/preview", body={})
    rec("模型：再按下載 → 確認畫面寫出已下載多少（會續傳）", st == 200 and (pv.get("preview") or {}).get("have") == have, (pv.get("preview") or {}).get("have"))
    st, r = cl.req("POST", "/api/model/download", body={})
    j = wait_model(cl, lambda j: j["state"] != "running")
    rec("模型：續傳（Range bytes=<已下載>-）→ 完成、模型 5 檔放到預設位置、暫存刪掉", j and j["state"] == "done" and j.get("resumed") and srv.log[:1] == ["bytes=%d-" % have]
        and sorted(x.name for x in dest.iterdir()) == sorted(MODEL_FILES) and not stage.exists(), "%s %s" % (j and j["state"], srv.log[:1]))
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    mc = d.get("media", {}).get("caps", {}).get("model", {})
    st2, r = cl.req("POST", "/api/doc/%s/prepare" % did, body={"dry_run": True, "level": "L3"})
    rec("模型：完成後不用重開，「匯入並檢查」變可用（預覽 200、會跑 detect）、來源＝skill 的預設位置", mc.get("ok") and "預設位置" in (mc.get("source") or "")
        and st2 == 200 and any("detect" in s for s in r.get("steps", [])), "%s %s" % (mc.get("source"), st2))
    # 失敗 → 寫原因 → 重試
    shutil.rmtree(dest)
    srv.corrupt = True
    st, _ = cl.req("POST", "/api/model/preview", body={})
    st, _ = cl.req("POST", "/api/model/download", body={})
    j = wait_model(cl, lambda j: j["state"] != "running")
    rec("模型：失敗（SHA-256 不符）→ 狀態 failed、寫原因、暫存檔刪掉、沒有模型", j and j["state"] == "failed" and "SHA-256" in (j.get("error") or "")
        and not stage.exists() and not dest.exists(), (j or {}).get("error", "")[:100])
    rec("模型：失敗訊息不含本機完整路徑", j and not re.search(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]|/Users/|/home/", (j.get("error") or "") + "\n".join(j.get("log") or [])))
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    rec("模型：失敗後照樣灰掉（沒有模型）", d.get("media", {}).get("caps", {}).get("model", {}).get("ok") is False)
    srv.corrupt = False
    st, _ = cl.req("POST", "/api/model/preview", body={})
    st, _ = cl.req("POST", "/api/model/download", body={})
    j = wait_model(cl, lambda j: j["state"] != "running")
    rec("模型：重試 → 完成", j and j["state"] == "done" and dest.is_dir())
    st, r = cl.req("POST", "/api/model/preview", body={})
    rec("模型：已經有完整模型時按下載 → 回報已存在、不下載", st == 200 and r.get("exists") is True, st)
    sd = shutdown(env, home)
    rec("模型：服務結束（--shutdown）", sd.get("stopped"))
    rec("模型：影片資料夾 byte 不變（模型不放在工作資料夾）", tree_sha(vid) == before_vid)

    # ---- B：指定現有模型資料夾（選資料夾＝測試替身；貼路徑）
    home2, shared2 = tmp / "home-folder", tmp / "shared-folder"
    home2.mkdir()
    shared2.mkdir()
    (home2 / "config.json").write_text(json.dumps({"idle_seconds": 600, "python": "keep-me"}), encoding="utf-8")
    fake = tmp / "fake-models" / "G2PWModel"
    fake.mkdir(parents=True)
    for f in MODEL_FILES:
        (fake / f).write_text("x", encoding="utf-8")
    half = tmp / "fake-models" / "half"
    half.mkdir()
    (half / "g2pw.onnx").write_text("x", encoding="utf-8")
    env2 = dict(env0, TTS_POLYPHONE_PROOFREAD_HOME=str(home2), TTS_POLYPHONE_HOME=str(shared2), TTSPROOF_PICK_FOLDER=str(fake))
    env2.pop("TTS_POLYPHONE_G2PW_MODEL", None)
    code, out, err, urls = launch(env2, home2, [vid], idle=600)
    cl = Client(urls[0])
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    rec("指定資料夾（準備）：另一個共用區、沒有模型", d.get("media", {}).get("caps", {}).get("model", {}).get("ok") is False)
    res = [cl.req("POST", "/api/model/use", body={"path": x}) for x in ("models/G2PWModel", str(tmp / "nowhere"), str(half))]
    rec("指定資料夾：相對路徑、不存在、缺必要檔 → 400 並寫原因（缺哪些檔）、不寫設定", [s for s, _ in res] == [400, 400, 400] and "version" in res[2][1].get("message", "")
        and "g2pw_model" not in json.loads((home2 / "config.json").read_text(encoding="utf-8")), [r.get("error") for _, r in res])
    st, r = cl.req("POST", "/api/model/pick", body={})
    cfg = json.loads((home2 / "config.json").read_text(encoding="utf-8"))
    rec("指定資料夾：「選資料夾…」選到完整的模型 → 寫進設定 g2pw_model、其他設定照舊", st == 200 and r.get("saved") and Path(cfg.get("g2pw_model", "")) == fake.resolve()
        and cfg.get("python") == "keep-me" and cfg.get("idle_seconds") == 600, r.get("message", "")[:80])
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    mc = d.get("media", {}).get("caps", {}).get("model", {})
    rec("指定資料夾：不用重開就變可用、來源＝工具設定", mc.get("ok") and (mc.get("source") or "").startswith("工具設定"), mc.get("source"))
    if a.model:
        st, r = cl.req("POST", "/api/model/use", body={"path": str(Path(a.model).parent)})
        cfg = json.loads((home2 / "config.json").read_text(encoding="utf-8"))
        rec("指定資料夾：貼上真的模型（選到上一層 models/ 也認得裡面的 G2PWModel）→ 寫進設定", st == 200 and Path(cfg["g2pw_model"]) == Path(a.model).resolve()
            and not re.search(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]", r.get("message", "")), r.get("message", "")[:100])
    shutdown(env2, home2)

    # ---- C：工具 1.1.1 搭 skill 1.1.0 → 下載按鈕灰掉並寫原因，其他照常（指定資料夾可用）
    if a.skill_110:
        home3, shared3 = tmp / "home-skill110", tmp / "shared-skill110"
        home3.mkdir()
        shared3.mkdir()
        env3 = dict(env0, TTS_POLYPHONE_SKILL=str(Path(a.skill_110).resolve()), TTS_POLYPHONE_PROOFREAD_HOME=str(home3), TTS_POLYPHONE_HOME=str(shared3))
        env3.pop("TTS_POLYPHONE_G2PW_MODEL", None)
        code, out, err, urls = launch(env3, home3, [vid], idle=600)
        cl = Client(urls[0]) if urls else None
        st, d = cl.req("GET", "/api/doc/%s/data" % did) if cl else (0, {})
        mc = d.get("media", {}).get("caps", {}).get("model", {})
        dl = mc.get("download") or {}
        rec("skill 1.1.0＋工具 1.1.1：開得了、影片列「要先匯入」、下載按鈕灰掉並寫「要先把 skill 更新到 1.1.1」", code == 0 and st == 200 and d.get("skill_version") == "1.1.0"
            and d["media"]["pending"] and dl.get("ok") is False and "1.1.1" in (dl.get("why") or ""), dl.get("why", "")[:80])
        st, r = cl.req("POST", "/api/model/preview", body={}) if cl else (0, {})
        rec("skill 1.1.0＋工具 1.1.1：硬送下載 → 409（skill_old）", st == 409 and r.get("error") == "skill_old")
        st, r = cl.req("POST", "/api/model/use", body={"path": str(fake)}) if cl else (0, {})
        st2, d = cl.req("GET", "/api/doc/%s/data" % did) if cl else (0, {})
        rec("skill 1.1.0＋工具 1.1.1：「指定現有模型資料夾」照常可用", st == 200 and d.get("media", {}).get("caps", {}).get("model", {}).get("ok"))
        shutdown(env3, home3)
    srv.httpd.shutdown()


def compat_110(a, skill: Path, tmp: Path, env0: dict):
    """讀音校正 1.1.0（搭 skill 1.1.0）做的工作資料夾 → 1.1.1 照舊能開：稿件資料夾的決定、影片資料夾的匯入與檢查結果"""
    t110, s110 = Path(a.tool_110).resolve(), Path(a.skill_110).resolve()
    L110 = t110 / "payload" / "app" / "ttsproof_launcher.py"
    h = tmp / "home-110"
    h.mkdir()
    e110 = dict(env0, TTS_POLYPHONE_SKILL=str(s110), TTS_POLYPHONE_PROOFREAD_HOME=str(h))
    if a.model:
        e110["TTS_POLYPHONE_G2PW_MODEL"] = a.model

    def open110(folder):
        uf = tmp / ("url-110-%d.txt" % time.time_ns())
        subprocess.run([sys.executable, "-B", str(L110), "--home", str(h), "--no-browser", "--url-file", str(uf), "--idle", "300", str(folder)],
                       capture_output=True, env=e110, timeout=60)
        u = uf.read_text(encoding="utf-8").split("\n")[0] if uf.exists() else ""
        if uf.exists():
            uf.unlink()
        c = Client(u) if u else None
        return c, (re.match(r"^/d/([0-9a-f]{12})$", c.location).group(1) if c else "")
    fx = tmp / "work" / "lesson-110"
    shutil.copytree(a.fixture, fx)
    c, did = open110(fx)
    st, d = c.req("GET", "/api/doc/%s/data" % did) if c else (0, {})
    ids = [x["id"] for x in d.get("items", [])]
    decs = {ids[0]: {"state": "confirmed", "reading": d["items"][0]["expected"]}, ids[1]: {"state": "skipped"}} if len(ids) > 1 else {}
    st, r = c.req("POST", "/api/doc/%s/session" % did, body={"base_rev": d["session"]["rev"], "decisions": decs}) if c else (0, {})
    media_ok = False
    vd = tmp / "work" / "影片110"
    if a.media_fixture and a.model:
        mf = Path(a.media_fixture).resolve()
        vd.mkdir(parents=True)
        shutil.copyfile(mf / "fx-base.mp4", vd / "第3課.mp4")
        shutil.copyfile(mf / "fx-base.srt", vd / "第3課.srt")
        cv, dv = open110(vd)
        st, r = cv.req("POST", "/api/doc/%s/prepare" % dv, body={"dry_run": False, "level": "L3"})
        job = wait_job(cv, dv) if st == 202 else None
        st, dd = cv.req("GET", "/api/doc/%s/data" % dv)
        n110 = len(dd.get("items", []))
        media_ok = job and job["state"] == "done" and n110 > 0
    subprocess.run([sys.executable, "-B", str(L110), "--home", str(h), "--shutdown"], capture_output=True, env=e110, timeout=60)
    rec("相容（準備）：讀音校正 1.1.0（skill 1.1.0）存了稿件資料夾的進度%s" % ("、匯入並檢查了影片資料夾（L3）" if media_ok else ""),
        st == 200 and len(decs) == 2 and (media_ok or not (a.media_fixture and a.model)))
    e111 = dict(env0, TTS_POLYPHONE_PROOFREAD_HOME=str(h))
    if a.model:
        e111["TTS_POLYPHONE_G2PW_MODEL"] = a.model
    code, out, err, urls = launch(e111, h, [fx])
    c2 = Client(urls[0]) if urls else None
    st, d2 = c2.req("GET", "/api/doc/%s/data" % did) if c2 else (0, {})
    got = {k: v.get("state") for k, v in d2.get("session", {}).get("decisions", {}).items()}
    rec("相容：1.1.0 做的稿件工作資料夾在 %s 照舊能開、決定都在" % TOOL_VERSION, st == 200 and d2.get("tool_version") == TOOL_VERSION and got == {k: v["state"] for k, v in decs.items()}, got)
    if media_ok:
        code, out, err, urls = launch(e111, h, [vd])
        c3 = Client(urls[0]) if urls else None
        dv3 = re.match(r"^/d/([0-9a-f]{12})$", c3.location).group(1) if c3 else ""
        st, d3 = c3.req("GET", "/api/doc/%s/data" % dv3) if c3 else (0, {})
        imps = d3.get("media", {}).get("imports", [])
        rec("相容：1.1.0 匯入並檢查過的影片資料夾在 1.1.1 照舊能開（已檢查、處數相同、不要求重新匯入）", st == 200 and imps and imps[0]["checked"]
            and not d3["media"]["pending"] and len(d3.get("items", [])) == n110, "%d／%d 處" % (len(d3.get("items", [])), n110))
    shutdown(e111, h)


# ---------------------------------------------------------------- Azure（1.2.0）：設定金鑰（網頁輸入）、已有金鑰、更換、刪除、C 用 Azure（本機假 Azure 伺服器）
K_OLD = "OLDKEY0000aaaa1111bbbb2222cccc33"     # 「先前存的、會回 401 的金鑰」（假的）
K_GOOD = "GOODKEY000dddd4444eeee5555ffff66"    # 假伺服器認得的金鑰（假的）


def ps_save_key(skill: Path, shared: Path, key: str, region: str):
    """用 skill 的 set-azure-key 同一套程式（azure-key-store.ps1 的 Save-TtsAzureKey）預先存一把 DPAPI 金鑰（假金鑰經環境變數給子行程）"""
    ps = ". '%s'; Save-TtsAzureKey -Key (ConvertTo-SecureString $env:TTS_T_K -AsPlainText -Force) -Region '%s'; 'SAVED'" % (
        skill / "scripts" / "azure-key-store.ps1", region)
    p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                       env=dict(os.environ, TTS_POLYPHONE_HOME=str(shared), TTS_T_K=key), timeout=60)
    return p.stdout.decode("utf-8", "replace").strip() == "SAVED"


def ps_read_key(skill: Path, shared: Path, key: str) -> str:
    ps = (". '%s'; $k = Get-TtsStoredKey; if ($null -eq $k) { 'NOKEY' } else { $p = [Runtime.InteropServices.Marshal]::PtrToStringBSTR("
          "[Runtime.InteropServices.Marshal]::SecureStringToBSTR($k)); if ($p -eq $env:TTS_T_K) { 'MATCH' } else { 'NOMATCH' } }") % (
        skill / "scripts" / "azure-key-store.ps1")
    p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                       env=dict(os.environ, TTS_POLYPHONE_HOME=str(shared), TTS_T_K=key), timeout=60)
    return p.stdout.decode("utf-8", "replace").strip()


def azure_folder(a, skill: Path, dest: Path, shared: Path):
    """影片資料夾（fx-base＋fx-audio）：skill 的 media import（只要 ffmpeg）＋放進同一份原文的 detect 結果（--azure-fixture 帶來的）"""
    src = Path(a.azure_fixture).resolve()
    dest.mkdir(parents=True)
    for n in ("fx-base.mp4", "fx-base.srt", "fx-audio.m4a", "fx-audio.srt"):
        shutil.copyfile(src / n, dest / n)
    e = dict(os.environ, TTS_POLYPHONE_HOME=str(shared))
    core = skill / "scripts" / "polyphone.py"
    for m in ("fx-base.mp4", "fx-audio.m4a"):
        subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", str(core), "media", "import", str(dest / m)], capture_output=True, env=e, timeout=300)
    for stem in ("fx-base", "fx-audio"):
        d = dest / ".tts-polyphone" / "media" / stem
        (d / "report").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / (stem + ".detect.tsv"), d / "report" / "detect.tsv")
        subprocess.run([sys.executable, "-X", "utf8", "-I", "-B", str(core), "media", "verify", str(dest / (stem + (".mp4" if stem == "fx-base" else ".m4a"))),
                        "--level", "L3"], capture_output=True, env=e, timeout=300)


def azure_tests(a, skill: Path, tmp: Path, env0: dict):
    sys.path.insert(0, str(Path(a.fake_azure).resolve().parent))
    from fake_azure import FakeAzure
    srv = FakeAzure(K_GOOD, {"行": "ㄒㄧㄥˊ"}).start()
    port = srv.httpd.server_address[1]
    home, shared = tmp / "home-az", tmp / "shared-az"
    home.mkdir()
    shared.mkdir()
    env = dict(env0, TTS_POLYPHONE_PROOFREAD_HOME=str(home), TTS_POLYPHONE_HOME=str(shared), TTS_POLYPHONE_AZURE_ENDPOINT=srv.url,
               TTS_POLYPHONE_AZURE_BACKOFF="0.05")
    env.pop("TTSPROOF_AZURE_DRYRUN", None)
    env.pop("AZURE_SPEECH_KEY", None)
    env.pop("AZURE_SPEECH_REGION", None)
    bodies = []

    def R(cl, *x, **kw):
        st, b = cl.req(*x, **kw)
        bodies.append(json.dumps(b, ensure_ascii=False) if not isinstance(b, str) else b)
        return st, b
    folder = tmp / "work" / "影片azure"
    azure_folder(a, skill, folder, shared)
    orig = {k: v for k, v in tree_sha(folder).items() if not k.startswith(".tts-polyphone")}
    # ---- 已有金鑰：使用者先前用 set-azure-key 存了一把（會回 401 的）DPAPI 金鑰
    ok = ps_save_key(skill, shared, K_OLD, "eastasia")
    dp = shared / "azure-speech.key.dpapi"
    rec("Azure 準備：用 set-azure-key 的 PowerShell 程式預先存一把 DPAPI 金鑰到暫存共用區", ok and dp.is_file())
    code, out, err, urls = launch(env, home, [folder / "fx-base.mp4"], idle=900)
    cl = Client(urls[0])
    did = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "").group(1)
    n0 = len(srv.log)
    st, i = R(cl, "GET", "/api/azure")
    rec("Azure：認得既有的 DPAPI 檔 → 已設定（區域 eastasia、來源 DPAPI），不連網、不含金鑰任何字元", st == 200 and i.get("supported") and i.get("key_set")
        and i.get("source") == "dpapi" and i.get("region") == "eastasia" and len(srv.log) == n0 and "OLDKEY" not in json.dumps(i), json.dumps({k: i.get(k) for k in ("source", "region", "store_note")}, ensure_ascii=False))
    st, i = R(cl, "GET", "/api/azure?auto=1")
    c = i.get("check") or {}
    rec("Azure：打開 Azure 選項時自動檢查一次 → 檢查失敗（401：金鑰錯）有原因", st == 200 and c.get("ok") is False and c.get("code") == "auth" and "401" in c.get("reason", ""), c.get("reason", "")[:60])
    n1 = len(srv.log)
    st, i2 = R(cl, "GET", "/api/azure?auto=1")
    rec("Azure：自動檢查每次開工具最多一次（再打開不重查）", st == 200 and len(srv.log) == n1 and (i2.get("check") or {}).get("at") == c.get("at"))
    st, d = R(cl, "GET", "/api/doc/%s/data" % did)
    rec("Azure：影片的 caps 有 Azure（已設定、支援）", st == 200 and d["media"]["caps"]["azure"]["ok"] and d["media"]["caps"]["azure"]["supported"])
    # ---- 防護：非同源、跨站、沒有自訂標頭、Host 不對 → 403；沒登入 → 401
    good = {"key": K_GOOD, "region": "eastasia", "mode": "save"}
    st1, _ = R(cl, "POST", "/api/azure/save", body=good, headers={"Origin": "http://evil.example"})
    st2, _ = R(cl, "POST", "/api/azure/save", body=good, headers={"Sec-Fetch-Site": "cross-site"})
    st3, _ = R(cl, "POST", "/api/azure/save", body=good, headers={"X-TPP": "0"})
    st4, _ = R(cl, "POST", "/api/azure/save", body=good, headers={"Host": "evil.example:%d" % cl.port})
    st5, _ = R(cl, "GET", "/api/azure", auth=False)
    rec("Azure 防護：別的網站送出（Origin／Sec-Fetch-Site 跨站）、沒有 X-TPP、Host 不對 → 403；沒登入 → 401；都沒有存",
        (st1, st2, st3, st4, st5) == (403, 403, 403, 403, 401) and ps_read_key(skill, shared, K_OLD) == "MATCH", str((st1, st2, st3, st4, st5)))
    # ---- 更換：檢查不通過 → 舊金鑰不動
    b0 = dp.read_bytes()
    st, r = R(cl, "POST", "/api/azure/save", body={"key": "WRONGKEY00001111222233334444555566", "region": "eastasia", "mode": "save"})
    rec("更換：新金鑰檢查 401 → 422、寫原因、沒有存（舊 DPAPI 檔 byte 不變）", st == 422 and r.get("error") == "auth" and "沒有儲存" in r.get("message", "")
        and dp.read_bytes() == b0, r.get("message", "")[:80])
    st, r = R(cl, "POST", "/api/azure/save", body={"region": "japaneast", "mode": "save"})
    rec("更換：只改區域（不重輸金鑰）→ 用舊金鑰檢查 401 → 422、區域沒有改", st == 422 and (shared / "azure-speech.region").read_text(encoding="utf-8").strip() == "eastasia", r.get("message", "")[:60])
    srv.control["auth"] = 403
    st, r = R(cl, "POST", "/api/azure/save", body={"key": K_GOOD, "region": "eastasia", "mode": "save"})
    srv.control["auth"] = "ok"
    rec("錯誤原因：403（沒有權限）→ 422 forbidden、沒有存", st == 422 and r.get("error") == "forbidden" and dp.read_bytes() == b0, r.get("message", "")[:60])
    srv.control["region_404"] = True
    st, r = R(cl, "POST", "/api/azure/save", body={"key": K_GOOD, "region": "westus9", "mode": "save"})
    srv.control["region_404"] = False
    rec("錯誤原因：區域不對（404）→ 422 region、寫「區域不對」、沒有存", st == 422 and r.get("error") == "region" and "區域不對" in r.get("message", "")
        and dp.read_bytes() == b0, r.get("message", "")[:60])
    srv.stop()
    st, r = R(cl, "POST", "/api/azure/save", body={"key": K_GOOD, "region": "eastasia", "mode": "save"})
    rec("錯誤原因：連不上 → 422 network、寫「連不上」、沒有存", st == 422 and r.get("error") == "network" and "連不上" in r.get("message", "")
        and dp.read_bytes() == b0, r.get("message", "")[:60])
    srv = FakeAzure(K_GOOD, {"行": "ㄒㄧㄥˊ"}, port=port).start()
    st, r = R(cl, "POST", "/api/azure/save", body={"key": "bad key!", "region": "eastasia", "mode": "save"})
    rec("錯誤原因：金鑰格式不對 → 400 format、不連網", st == 400 and r.get("error") == "format")
    st, r = R(cl, "POST", "/api/azure/save", body={"key": K_GOOD, "region": "eastasia", "voice": "zh-TW-YunJheNeural", "mode": "save"})
    rec("更換：重輸金鑰（檢查通過）→ 已儲存（來源：DPAPI），回應不含金鑰", st == 200 and r.get("saved") and r.get("source") == "dpapi" and "DPAPI" in r.get("message", "")
        and (r.get("check") or {}).get("ok") and K_GOOD not in json.dumps(r) and r.get("voice") == "zh-TW-YunJheNeural", r.get("message", ""))
    rec("互通：工具（Python）存的 DPAPI 金鑰，skill 的 PowerShell 程式讀得到", ps_read_key(skill, shared, K_GOOD) == "MATCH")
    b1 = dp.read_bytes()
    st, r = R(cl, "POST", "/api/azure/save", body={"region": "japaneast", "mode": "save"})
    rec("更換：只改區域 → 用已存的金鑰檢查通過、區域改成 japaneast、DPAPI 檔 byte 不變", st == 200 and r.get("region") == "japaneast" and dp.read_bytes() == b1
        and (shared / "azure-speech.region").read_text(encoding="utf-8").strip() == "japaneast", r.get("message", ""))
    st, r = R(cl, "POST", "/api/azure/check", body={})
    rec("檢查連線：只顯示區域、來源、結果", st == 200 and (r.get("check") or {}).get("ok") and "japaneast" in r.get("message", "") and "DPAPI" in r.get("message", ""), r.get("message"))
    # ---- 單句重合成（Azure，skill 1.2.0 在行程裡送 SSML）
    st, d = R(cl, "GET", "/api/doc/%s/data" % did)
    it = next((x for x in d.get("items", []) if x.get("candidates")), None)
    if it:
        R(cl, "POST", "/api/doc/%s/settings" % did, body={"base_rev": d["session"]["rev"], "engine": "azure"})
        n2 = len(srv.synth_requests())
        st, r = R(cl, "POST", "/api/doc/%s/synth" % did, body={"item": it["id"], "reading": it["candidates"][0]["reading"], "purpose": "ref"})
        rq = srv.synth_requests()[n2:]
        rec("單句重合成（Azure）：送一次 SSML（有 sapi phoneme）、回音檔、用已存的金鑰", st == 200 and r.get("key") and len(rq) == 1 and rq[0]["key_ok"]
            and 'alphabet="sapi"' in rq[0].get("ssml", ""), str(st))
    # ---- 輸出 C（Azure）：預覽（字數、預估費用）→ 執行（429／503 退避重試）→ 自驗結果回到確認清單
    body = {"stem": "fx-base", "mode": "c", "engine": "azure", "voice": ""}
    n3 = len(srv.synth_requests())
    st, pv = R(cl, "POST", "/api/doc/%s/fix" % did, body=dict(body, dry_run=True))
    az = pv.get("azure") or {}
    rec("輸出 C（Azure）預覽：段數、請求次數、字數、預估費用（估計）、金鑰來源；沒有連網、可以執行", st == 200 and pv.get("can_run") and az.get("segments") == 2
        and az.get("requests", 0) > 2 and az.get("send_text_chars", 0) > 132 and (az.get("estimate") or {}).get("note", "").startswith("估計")
        and (az.get("key") or {}).get("source") == "DPAPI" and len(srv.synth_requests()) == n3,
        json.dumps({k: az.get(k) for k in ("segments", "requests", "send_text_chars", "send_ssml_chars")}, ensure_ascii=False))
    srv.control["synth_fail"] = [429, 503]
    seen = []
    st, r = R(cl, "POST", "/api/doc/%s/fix" % did, body=dict(body, dry_run=False))
    job = wait_job(cl, did, seen) if st == 202 else None
    rq = srv.synth_requests()[n3:]
    prog = [x.get("progress") for x in seen if x.get("progress")]
    nf = [x["name"] for x in (job or {}).get("result", {}).get("new_files", [])]
    rec("輸出 C（Azure）：429、503 退避重試後完成（exit 0／1）；fixed/ 有成品影片、新字幕、SSML、段落表、報告", job and job["exit"] in (0, 1)
        and [e["result"] for e in rq[:3]] == [429, 503, 200] and "fx-base.mp4" in nf and "fx-base.srt" in nf and "fx-base.ssml" in nf and "fx-base.fix-report.md" in nf,
        "exit %s %s %s" % ((job or {}).get("exit"), [e["result"] for e in rq[:3]], "\n".join((job or {}).get("log", [])[-3:])[:300]))
    rec("輸出 C（Azure）：有進度（Azure 合成 已完成／總數）", prog and prog[-1]["total"] >= 2 and any(p["done"] > 0 for p in prog), json.dumps(prog[-1] if prog else None, ensure_ascii=False))
    rec("輸出 C（Azure）：結果寫 Azure 請求次數、字數與預估費用", "請求" in (job or {}).get("result", {}).get("azure", ""), (job or {}).get("result", {}).get("azure", "")[:100])
    st, d = R(cl, "GET", "/api/doc/%s/data" % did)
    imp = next((x for x in d["media"]["imports"] if x["stem"] == "fx-base"), {})
    cits = [x for x in d.get("items", []) if x["id"].startswith("fx-base@") and any(k.startswith("c-") for k in x["kinds"])]
    rec("輸出 C（Azure）：自驗結果回到逐處確認清單（重配音自驗）、記錄聲音", (imp.get("c_report") or {}).get("rows") and cits,
        "%d 處 %s" % (len(cits), json.dumps(imp.get("c_report"), ensure_ascii=False)))
    after = tree_sha(folder)
    rec("輸出 C（Azure）：原影片、原字幕 byte 不變；輸出只在 fixed/", all(after.get(k) == v for k, v in orig.items())
        and all(k.startswith((".tts-polyphone", "fixed")) for k in after if k not in orig))
    # ---- 取消、接著做（換一個聲音＝新的請求；假伺服器放慢）
    body2 = dict(body, voice="zh-TW-HsiaoYuNeural")
    st, pv = R(cl, "POST", "/api/doc/%s/fix" % did, body=dict(body2, dry_run=True))
    total = (pv.get("azure") or {}).get("requests", 0)
    srv.control["delay"] = 0.35
    n4 = len(srv.synth_requests())
    st, r = R(cl, "POST", "/api/doc/%s/fix" % did, body=dict(body2, dry_run=False))
    t0 = time.time()
    while time.time() - t0 < 120:
        st, j = R(cl, "GET", "/api/doc/%s/job" % did)
        p = (j.get("job") or {}).get("progress") or {}
        if p.get("done", 0) >= 3:
            break
        time.sleep(0.3)
    st_c, _ = R(cl, "POST", "/api/doc/%s/cancel" % did, body={})
    job = wait_job(cl, did)
    sent1 = len(srv.synth_requests()) - n4
    srv.control["delay"] = 0.0
    rec("取消：工作停下（已取消）、寫「接著做不會重送」、有「接著做」的選項", st_c == 200 and job and job["state"] == "cancelled" and job.get("cancelled")
        and "接著做" in (job.get("error") or "") and (job.get("result") or {}).get("resume", {}).get("voice") == "zh-TW-HsiaoYuNeural", "送了 %d／%d" % (sent1, total))
    st, pv = R(cl, "POST", "/api/doc/%s/fix" % did, body=dict(body2, dry_run=True))
    az2 = pv.get("azure") or {}
    st, r = R(cl, "POST", "/api/doc/%s/fix" % did, body=dict(body2, dry_run=False))
    job = wait_job(cl, did)
    rq = srv.synth_requests()[n4:]
    ss = [e.get("ssml") for e in rq if e["result"] == 200]
    rec("接著做：預覽顯示已在快取的、執行只送剩下的（總請求 ≈ 需要的數量，最多多 1 個取消時送到一半的）、完成", job and job["exit"] in (0, 1)
        and az2.get("requests", 99) < total and len(rq) <= total + 1 and len(set(ss)) == len(ss) or (job and job["exit"] in (0, 1) and len(ss) - len(set(ss)) <= 1 and len(rq) <= total + 1),
        "需要 %d、取消前送 %d、接著做預覽 %s、總共 %d（重複 %d）" % (total, sent1, az2.get("requests"), len(rq), len(ss) - len(set(ss))))
    # ---- 只這次用：刪掉已存的 → 只這次用 → C 用 stdin 把金鑰交給子行程；關掉工具就沒有
    st, r = R(cl, "POST", "/api/azure/remove", body={})
    rec("刪除：共用區的 DPAPI 檔、區域、預設聲音都刪掉 → 未設定", st == 200 and not dp.exists() and not (shared / "azure-speech.region").exists()
        and not r.get("key_set"), r.get("message"))
    st, r = R(cl, "POST", "/api/azure/save", body={"key": K_GOOD, "region": "eastasia", "mode": "session"})
    rec("只這次用：檢查通過 → 可用（來源：只這次用）、沒有寫任何檔", st == 200 and r.get("session") and r.get("key_set") and r.get("source") == "session"
        and not dp.exists() and not (shared / "azure-speech.region").exists(), r.get("message"))
    n5 = len(srv.synth_requests())      # HsiaoChen：前面的 C 用的是預設聲音 YunJhe 與 HsiaoYu，這個聲音還沒合成過
    st, pv = R(cl, "POST", "/api/doc/%s/fix" % did, body={"stem": "fx-audio", "mode": "c", "engine": "azure", "voice": "zh-TW-HsiaoChenNeural", "dry_run": True})
    st, r = R(cl, "POST", "/api/doc/%s/fix" % did, body={"stem": "fx-audio", "mode": "c", "engine": "azure", "voice": "zh-TW-HsiaoChenNeural", "dry_run": False})
    job = wait_job(cl, did)
    rq = srv.synth_requests()[n5:]
    rec("只這次用：C（只有音檔）用記憶體裡的金鑰（經 stdin 交給子行程）完成、送出的請求金鑰都對", job and job["exit"] in (0, 1) and rq and all(e["key_ok"] for e in rq)
        and not any("--azure-key" in ln and "GOODKEY" in ln for ln in job.get("log", [])), "exit %s、%d 次" % ((job or {}).get("exit"), len(rq)))
    shutdown(env, home)
    code, out, err, urls = launch(env, home, [folder / "fx-base.mp4"], idle=900)
    cl = Client(urls[0])
    st, r = R(cl, "GET", "/api/azure")
    rec("只這次用：關掉工具再開 → 金鑰不見了（未設定）", st == 200 and not r.get("key_set") and not r.get("session"))
    # ---- 環境變數：金鑰來自 AZURE_SPEECH_KEY → 寫明網頁存的值會被蓋過；仍可存並提示
    shutdown(env, home)
    env_e = dict(env, AZURE_SPEECH_KEY=K_GOOD, AZURE_SPEECH_REGION="eastasia")
    code, out, err, urls = launch(env_e, home, [folder / "fx-base.mp4"], idle=900)
    cl = Client(urls[0])
    st, r = R(cl, "GET", "/api/azure")
    st2, r2 = R(cl, "POST", "/api/azure/save", body={"key": K_GOOD, "region": "eastasia", "mode": "save"})
    rec("環境變數：來源＝環境變數、env_key；仍可存，訊息寫「會被環境變數蓋過、要先移除環境變數才會生效」", st == 200 and r.get("source") == "env" and r.get("env_key")
        and st2 == 200 and "蓋過" in r2.get("message", "") and "移除環境變數" in r2.get("message", "") and dp.is_file(), r2.get("message", "")[:100])
    R(cl, "POST", "/api/azure/remove", body={})
    shutdown(env_e, home)
    srv.stop()
    # ---- 掃描：假金鑰字串不在工具資料夾（設定檔、進度檔、server.log）、共用區明碼、工作資料夾、任何回應
    hits = []
    for root in (home, shared, folder):
        for p in root.rglob("*"):
            if p.is_file():
                b = p.read_bytes()
                for k in (K_OLD, K_GOOD):
                    if k.encode() in b or k.encode("utf-16-le") in b:
                        hits.append("%s:%s" % (p.relative_to(tmp), k[:4]))
    resp = "\n".join(bodies)
    rec("金鑰不外洩：工具資料夾（config.json、進度檔、server.log、暫存）、共用區、工作資料夾都沒有假金鑰字串（含 UTF-16）；所有回應也沒有",
        not hits and K_OLD not in resp and K_GOOD not in resp, ", ".join(hits[:5]))
    cfg = (home / "config.json").read_text(encoding="utf-8") if (home / "config.json").is_file() else ""
    log = (home / "state" / "server.log").read_text(encoding="utf-8")
    rec("記錄：server.log 只有方法、路徑、狀態碼（/api/azure/save 沒有查詢字串、沒有本文）；config.json 沒有 Azure 欄", "/api/azure/save" in log and "?" not in log
        and "azure" not in cfg.lower(), "%d 行" % log.count("\n"))


def cue_tests(cl, did, m6: Path):
    """工具 1.2.5＋skill 1.2.2（不連網）：C 預設每條字幕起點不動；預覽每條字幕一列、語速狀態；手動語速；舊的段對齊；量測語速的預覽；
    量測結果（rate.json）會用、換聲音就失效。預覽與量測預覽都不合成、不連網。"""
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    cue = (d.get("media") or {}).get("cue") or {}
    if not cue.get("ok"):
        rec("C 每條字幕起點不動（skill 1.2.2）", True, "略過：skill 是 %s（%s）" % (d.get("skill_version"), (cue.get("why") or "")[:40]))
        return
    fixd = lambda body: cl.req("POST", "/api/doc/%s/fix" % did, body=dict(body, dry_run=True))
    cache = m6 / ".tts-polyphone" / "cache"
    cb0 = sorted(os.listdir(cache)) if cache.is_dir() else []
    ce = {"stem": "第1課-srt", "mode": "c", "engine": "edge-tts", "voice": ""}
    st, pv = fixd(ce)
    cu = pv.get("cue") or {}
    cols = {"cue", "chars", "orig", "avail", "new", "new_src", "tempo", "fit", "text"}
    rec("C（skill 1.2.2）：預設每條字幕起點不動；預覽每條字幕一列（條目、字數、原長、可用、新長、來源、變速、放得下）；語速未量測（假設和原片一樣快）；可以執行",
        st == 200 and (pv.get("options") or {}).get("align") == "cue" and len(cu.get("cues") or []) == 16 and all(cols <= set(c) for c in cu["cues"])
        and cu["rate_info"]["status"] == "unmeasured" and all(c["new_src"] == "估計（未量測）" for c in cu["cues"]) and pv.get("can_run")
        and "| 條目 |" in pv.get("preview", ""), "%s 條、%s" % (len(cu.get("cues") or []), (cu.get("rate_info") or {}).get("status")))
    rec("C 預覽：量測要送的字數寫在預覽裡（≤ 200 字）；一條字幕好幾句也是一列", 0 < ((cu.get("rate_info") or {}).get("plan") or {}).get("send_chars", 0) <= 200)
    st, pv2 = fixd(dict(ce, rate="-4%"))
    c2 = pv2.get("cue") or {}
    rec("手動語速 -4%：預覽用 -4%（override、不量測）", st == 200 and (c2.get("rate_info") or {}).get("status") == "override" and c2.get("rate") == "-4%"
        and pv2["options"]["rate"] == "-4%", json.dumps(c2.get("rate_info"), ensure_ascii=False)[:120])
    st3, r3 = fixd(dict(ce, rate="abc"))
    st4, r4 = fixd(dict(ce, rate="+40%"))
    st5, r5 = fixd(dict(ce, rate="+4"))
    rec("手動語速：格式不對、超出 ±30% → 400；「+4」補成 +4%", st3 == 400 and st4 == 400 and st5 == 200 and r5["options"]["rate"] == "+4%", "%s %s %s" % (st3, st4, st5))
    st, pv6 = fixd(dict(ce, align="segment", no_extend=True))
    rec("舊的段對齊（align segment）：預覽照 1.2.1（段的表）、可以勾不准延長畫面", st == 200 and pv6.get("cue") is None and "| 段 |" in pv6.get("preview", "")
        and pv6["options"]["no_extend"] is True and pv6.get("can_run"))
    st, pv7 = fixd(dict(ce, no_extend=True))
    rec("每條字幕起點不動時「不准延長畫面」不適用（選項忽略、一律不延長）", st == 200 and pv7["options"]["no_extend"] is False and (pv7.get("cue") or {}).get("align") == "cue")
    st, bad = fixd(dict(ce, align="xyz"))
    rec("對齊方式不是 cue／segment → 400", st == 400)
    st, mp = cl.req("POST", "/api/doc/%s/rate" % did, body=dict(ce, dry_run=True))
    p = mp.get("plan") or {}
    rec("量測語速（預覽）：要送的字數（≤ 200）、樣本組數、請求數；不連網；可以量測", st == 200 and 0 < (p.get("send_chars") or 0) <= 200 and p.get("samples")
        and p.get("requests") and mp.get("can_run"), json.dumps(p, ensure_ascii=False)[:160] + (mp.get("stdout") or "")[-200:])
    st, ma = cl.req("POST", "/api/doc/%s/rate" % did, body=dict(ce, engine="azure", dry_run=True))
    pa = ma.get("plan") or {}
    rec("量測語速（Azure 預覽）：要送的字數、SSML 字元數與預估費用（不連網、不讀金鑰）", st == 200 and pa.get("send_chars") and pa.get("send_ssml_chars")
        and (pa.get("estimate") or {}).get("usd_high") is not None, json.dumps(pa, ensure_ascii=False)[:160])
    st, pz = fixd(dict(ce, engine="azure"))
    rm = (pz.get("azure") or {}).get("rate_measure") or {}
    rec("C（Azure）預覽、還沒量測：要送的請求數與字數含執行前的量測（rate_measure）", st == 200 and rm.get("requests") and rm.get("text_chars")
        and pz["azure"]["requests"] >= rm["requests"], json.dumps(rm, ensure_ascii=False))
    st, nr = cl.req("POST", "/api/doc/%s/rate" % did, body=dict(ce, dry_run=False, engine="azure"))
    rec("量測語速（Azure、沒有金鑰）→ 409 no_azure、不送任何東西", st == 409 and nr.get("error") == "no_azure", str(st))
    mdir = m6 / ".tts-polyphone" / "media" / "第1課-srt"
    meta = json.loads((mdir / "media.json").read_text(encoding="utf-8"))
    rj = {"version": "1.2.2", "measured_at": "2026-01-01T00:00:00+0800", "engine": "edge-tts", "voice": "zh-TW-HsiaoChenNeural", "rate": "-4%",
          "key": {"engine": "edge-tts", "voice": "zh-TW-HsiaoChenNeural", "media_sha256": meta["media"]["sha256"], "subs_sha256": meta["subs"]["sha256"]},
          "ratio": 0.96, "orig_cps": 3.9, "new_cps_at_0": 4.06, "samples": [], "sent": {}, "media_voice": None}
    rp = mdir / "第1課-srt.rate.json"
    rp.write_text(json.dumps(rj, ensure_ascii=False), encoding="utf-8")
    st, d5 = cl.req("GET", "/api/doc/%s/data" % did)
    r5 = next((x.get("rate") for x in d5["media"]["imports"] if x["stem"] == "第1課-srt"), None) or {}
    rec("影片區：每支的量測結果（引擎、聲音、語速、時間）", r5.get("rate") == "-4%" and r5.get("voice") == "zh-TW-HsiaoChenNeural" and r5.get("engine") == "edge-tts")
    st, pv8 = fixd(ce)
    c8 = pv8.get("cue") or {}
    rec("有量測結果：預覽用量測的 -4%、新長標「估計（已量測）」", (c8.get("rate_info") or {}).get("status") == "measured" and c8.get("rate") == "-4%"
        and all(c["new_src"] in ("估計（已量測）", "快取") for c in c8.get("cues") or [{}]))
    st, pv9 = fixd(dict(ce, voice="zh-TW-HsiaoYuNeural"))
    ri9 = (pv9.get("cue") or {}).get("rate_info") or {}
    rec("換聲音（HsiaoYu）：量測結果失效、預覽寫明原因", ri9.get("status") == "unmeasured" and "換了聲音" in (ri9.get("why") or ""), (ri9.get("why") or "")[:60])
    rp.unlink()
    cb1 = sorted(os.listdir(cache)) if cache.is_dir() else []
    rec("C 的預覽與量測預覽都沒有合成（快取沒變）", cb0 == cb1)


def cue_oldskill(a, skill: Path, tmp: Path, env0: dict):
    """工具 1.2.5＋skill 1.2.1：舊流程照常（段對齊預覽、可以執行）；「每條字幕起點不動」與量測語速不提供（寫「要 1.2.2」）、量測 → 409"""
    old = Path(a.skill_121).resolve()
    home, shared = tmp / "home-cue-old", tmp / "shared-cue-old"
    home.mkdir()
    shared.mkdir()
    env = dict(env0, TTS_POLYPHONE_SKILL=str(old), TTS_POLYPHONE_PROOFREAD_HOME=str(home), TTS_POLYPHONE_HOME=str(shared))
    folder = tmp / "work" / "影片cue-old"
    azure_folder(a, old, folder, shared)
    code, out, err, urls = launch(env, home, [folder / "fx-base.mp4"], idle=600)
    cl = Client(urls[0])
    did = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "").group(1)
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    cue = (d.get("media") or {}).get("cue") or {}
    st2, pv = cl.req("POST", "/api/doc/%s/fix" % did, body={"stem": "fx-base", "mode": "c", "engine": "edge-tts", "dry_run": True, "align": "cue", "rate": "-4%",
                                                             "no_extend": True})
    st3, r3 = cl.req("POST", "/api/doc/%s/rate" % did, body={"stem": "fx-base", "engine": "edge-tts", "dry_run": True})
    rec("skill %s＋工具 1.2.5：開得了；「每條字幕起點不動」不提供並寫「要 1.2.2」；C 照舊用段對齊預覽（不帶 --align／--rate、可以勾不准延長畫面）、可以執行；量測語速 → 409" % old.name,
        code == 0 and st == 200 and cue.get("ok") is False and "1.2.2" in (cue.get("why") or "") and st2 == 200 and pv.get("ok") and pv.get("cue") is None
        and "| 段 |" in pv.get("preview", "") and pv["options"]["align"] == "" and pv["options"]["rate"] == "" and pv["options"]["no_extend"] is True
        and pv.get("can_run") and st3 == 409 and r3.get("error") == "skill_old", "%s %s" % ((cue.get("why") or "")[:50], st3))
    shutdown(env, home)


def azure_oldskill(a, skill: Path, tmp: Path, env0: dict):
    """工具 1.2.0＋skill 1.1.x：照常可用，只有 Azure 的設定與 C 灰掉並寫「要先把 skill 更新到 1.2.0」"""
    old = Path(a.skill_111).resolve()
    home, shared = tmp / "home-az-old", tmp / "shared-az-old"
    home.mkdir()
    shared.mkdir()
    env = dict(env0, TTS_POLYPHONE_SKILL=str(old), TTS_POLYPHONE_PROOFREAD_HOME=str(home), TTS_POLYPHONE_HOME=str(shared))
    env.pop("TTSPROOF_AZURE_DRYRUN", None)
    folder = tmp / "work" / "影片azure-old"
    azure_folder(a, old, folder, shared)
    code, out, err, urls = launch(env, home, [folder / "fx-base.mp4"], idle=600)
    cl = Client(urls[0])
    did = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "").group(1)
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    st1, i = cl.req("GET", "/api/azure?auto=1")
    st2, r = cl.req("POST", "/api/azure/save", body={"key": K_GOOD, "region": "eastasia", "mode": "save"})
    st3, pv = cl.req("POST", "/api/doc/%s/fix" % did, body={"stem": "fx-base", "mode": "c", "engine": "azure", "dry_run": True})
    st4, pa = cl.req("POST", "/api/doc/%s/fix" % did, body={"stem": "fx-base", "mode": "a", "engine": "azure", "dry_run": True})
    rec("skill %s＋工具 1.2.0：開得了；Azure 設定灰掉並寫「要先把 skill 更新到 1.2.0」、存 → 409；C（Azure）不能執行同原因；A（Azure SSML）照常" % old.name,
        code == 0 and st == 200 and d.get("skill_version", "").startswith("1.1") and st1 == 200 and i.get("supported") is False and "1.2.0" in (i.get("why") or "")
        and st2 == 409 and r.get("error") == "skill_old" and st3 == 200 and not pv.get("can_run") and "1.2.0" in pv.get("why", "") and st4 == 200 and pa.get("can_run"),
        (pv.get("why") or "")[:80])
    shutdown(env, home)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--fixture-moe", default="")
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--no-net", action="store_true")
    ap.add_argument("--media-fixture", default="")
    ap.add_argument("--model", default=os.environ.get("TTS_POLYPHONE_G2PW_MODEL", ""))
    ap.add_argument("--tool-100", default="")
    ap.add_argument("--skill-100", default="")
    ap.add_argument("--tool-110", default="")
    ap.add_argument("--skill-110", default="")
    ap.add_argument("--azure-fixture", default="", help="Azure（1.2.0）：fx-base.mp4／.srt、fx-audio.m4a／.srt 與兩份 detect（<檔名>.detect.tsv）")
    ap.add_argument("--fake-azure", default=str(HERE.parents[1] / "tests" / "azure" / "fake_azure.py"), help="本機假 Azure 伺服器")
    ap.add_argument("--skill-111", default="", help="tts-polyphone 1.1.x 版本目錄（工具 1.2.0 搭舊 skill：Azure 灰掉）")
    ap.add_argument("--only-azure", action="store_true", help="只跑 Azure 的段落（加快除錯）")
    ap.add_argument("--skill-121", default="", help="tts-polyphone 1.2.1 版本目錄（工具 1.2.5 搭舊 skill：每條字幕起點不動與量測語速不提供、舊流程照常；要 --azure-fixture）")
    a = ap.parse_args()
    skill, tmp = Path(a.skill).resolve(), Path(a.tmp).resolve()
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    fix = tmp / "work" / "lesson"
    shutil.copytree(a.fixture, fix)
    home, shared = tmp / "home", tmp / "shared"
    home.mkdir()
    shared.mkdir()
    (shared / "canary.txt").write_text("共用區裡使用者自己的檔（測試）\n", encoding="utf-8")
    env = dict(os.environ, TTS_POLYPHONE_HOME=str(shared), TTS_POLYPHONE_SKILL=str(skill), TTS_POLYPHONE_PROOFREAD_HOME=str(home),
               TTSPROOF_AZURE_DRYRUN="1", PYTHONDONTWRITEBYTECODE="1")
    env.pop("AZURE_SPEECH_KEY", None)
    before_fix, before_skill = tree_sha(fix), tree_sha(skill)

    # ---- 開啟：不是工作資料夾 → invalid；工作資料夾的子資料夾 text/ 也能開
    empty = tmp / "work" / "empty"
    empty.mkdir()
    (empty / "a.txt").write_text("只有稿件、沒有校對結果。", encoding="utf-8")
    code, out, err, urls = launch(env, home, [empty])
    rec("開啟：沒有校對結果的資料夾列為 invalid、只開首頁", code == 0 and '"invalid"' in out and len(urls) == 1, "exit %d %s" % (code, out.strip()[:120]))
    code, out, err, urls = launch(env, home, [fix / "text"])
    rec("開啟：對 text/ 按右鍵也會找到上一層的工作資料夾", code == 0 and '"open"' in out and len(urls) == 1, out.strip()[:160])
    inst = json.loads((home / "state" / "instance.json").read_text(encoding="utf-8"))
    cl = Client(urls[0])
    rec("登入：一次性權杖換成 HttpOnly＋SameSite=Strict cookie", cl.login_status == 303 and cl.cookie and "HttpOnly" in cl.setcookie
        and "SameSite=Strict" in cl.setcookie, cl.setcookie.split(";")[0][:6] + "…")
    m = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "")
    did = m.group(1) if m else ""
    c2 = Client(urls[0])
    rec("登入：權杖用過就失效", c2.login_status == 401 and not c2.cookie)
    st, _ = cl.req("GET", "/api/doc/%s/data" % did, auth=False)
    rec("API：沒有 cookie → 401", st == 401)
    st, _ = cl.req("GET", "/api/doc/%s/data" % did, headers={"Host": "evil.example:%d" % cl.port})
    rec("API：Host 不是 127.0.0.1／localhost → 403", st == 403)
    st, _ = cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": 0, "decisions": {}}, headers={"Origin": "http://evil.example"})
    rec("API：寫入的 Origin 不同源 → 403", st == 403)
    try:
        ip = socket.gethostbyname(socket.gethostname())
        s = socket.create_connection((ip, inst["port"]), timeout=2) if not ip.startswith("127.") else None
        lan = s is None
        if s:
            s.close()
    except OSError:
        lan = True
    rec("只聽 127.0.0.1：從本機其他位址連不到", lan)

    # ---- 逐處列出
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    ids = [x["id"] for x in d["items"]] if st == 200 else []
    want5 = ["p05@219", "p10@102", "p10@360", "p10@397", "p10@408"]
    rec("逐處列出：包含 make_fixture.py 改出的 5 處（AI 低信心、AI 意見不同、詞表衝突、verify 唸錯、verify 無法確定）",
        st == 200 and set(want5) <= set(ids) and ids == sorted(ids, key=lambda x: (x.split("@")[0], int(x.split("@")[1]))),
        "%s %d 處（重建的素材另有 verify 的 unsure）" % (st, len(ids)))
    items = {x["id"]: x for x in d.get("items", [])}
    kinds = {k: v["kinds"] for k, v in items.items()}
    rec("每處的原因分類正確（make_fixture.py 改的 5 處；重建的素材另有 verify 的 unsure 會一起列）", "verify-wrong" in kinds.get("p05@219", [])
        and "conflict" in kinds.get("p10@102", []) and "ai-low" in kinds.get("p10@360", []) and "ai-diff" in kinds.get("p10@397", [])
        and "verify-unsure" in kinds.get("p10@408", []), json.dumps({k: kinds.get(k) for k in want5}, ensure_ascii=False))
    it = items.get("p10@102", {})
    rec("顯示句子與前後文、目前讀音、目前用哪一層詞表", "一行" in it.get("sentence", "") and it.get("prev") and it.get("current") == "ㄏㄤˊ"
        and (it.get("lexicon") or {}).get("layer") == "builtin", "%s／%s" % (it.get("current_src"), (it.get("lexicon") or {}).get("word")))
    cs = {c["reading"]: c for c in it.get("candidates", [])}
    rec("候選讀音附說明（詞表／AI／g2pW）", "ㄒㄧㄥˊ" in cs and any("AI" in l for l in cs["ㄒㄧㄥˊ"]["labels"])
        and any("詞表" in l for l in cs.get("ㄏㄤˊ", {}).get("labels", [])), json.dumps({k: v["labels"] for k, v in cs.items()}, ensure_ascii=False))
    au = items.get("p10@408", {}).get("audio", {})
    rg, cs = au.get("range") or {}, au.get("cue_synth") or {}
    rec("音檔（1.2.3）：這句和別的句子在同一條字幕裡 → 兩邊都播整條字幕（稿件音檔的這一條字幕＝字幕時間；合成整條字幕等使用者按下）、各讀音參考音",
        not au.get("sentence") and (au.get("segment") or {}).get("basis") == "cues" and rg.get("basis") == "cues" and "Testing" in rg.get("text", "")
        and rg["text"][rg["k"]] == "重" and cs.get("text") and not cs.get("key") and set(au.get("refs", {})) == {"ㄓㄨㄥˋ", "ㄔㄨㄥˊ"},
        json.dumps(au, ensure_ascii=False)[:200])
    au2, it2 = items.get("p10@102", {}).get("audio", {}), items.get("p10@102", {})
    rg2 = au2.get("range") or {}
    rec("音檔（1.2.3）：一條字幕剛好一句 → 這句的合成（verify 快取）＋稿件音檔的這一條字幕時間，兩邊同一句",
        au2.get("sentence") and (au2.get("segment") or {}).get("basis") == "cue" and rg2.get("text") == it2.get("sentence", "").strip()
        and rg2["text"][rg2["k"]] == it2.get("char") and not au2.get("cue_synth"), json.dumps(rg2, ensure_ascii=False)[:160])
    st, b, hd = cl.req("GET", "/api/doc/%s/audio/%s" % (did, au.get("segment", {}).get("key", "0" * 16)), headers={"Range": "bytes=0-99"}, raw=True)
    rec("音檔以 Range 讀取（206、只給登記過的檔）", st == 206 and len(b) == 100 and hd.get("Content-Type") == "audio/mpeg", "%s %d" % (st, len(b)))
    st, b, _ = cl.req("GET", "/api/doc/%s/audio/%s" % (did, "0123456789abcdef"), raw=True)
    rec("沒登記的音檔代號 → 404", st == 404)

    # ---- 決定與存檔
    decs = {"p10@408": {"state": "confirmed", "reading": "ㄔㄨㄥˊ", "repl": "崇"},
            "p10@102": {"state": "confirmed", "reading": "ㄒㄧㄥˊ", "repl": ""},
            "p10@360": {"state": "confirmed", "reading": "ㄏㄜˊ", "repl": "河"},
            "p10@397": {"state": "skipped"}, "p05@219": {"state": "later", "reading": "ㄒㄧㄥˊ"}}
    st, r = cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": d["session"]["rev"], "decisions": decs})
    rec("確認／略過／之後再看 存檔", st == 200 and r.get("progress", {}).get("done") == 4 and r["progress"].get("later") == 1, json.dumps(r, ensure_ascii=False)[:160])
    rec("1.0.0 的工作資料夾（只有稿件與校對結果）沒有影片區：不要求匯入", d.get("media", {}).get("pending") == [] and d["media"]["imports"] == [])
    rev = r.get("rev")
    st, r = cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": 0, "decisions": decs})
    rec("舊版本的分頁存檔 → 409（不蓋掉新的進度）", st == 409)
    st, r = cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": rev, "decisions": {"p10@408": {"state": "confirmed", "reading": "xyz"}}})
    rec("不合法的注音 → 400", st == 400)

    # ---- 讀音標準（沒有教育部資料）
    st, r = cl.req("POST", "/api/doc/%s/settings" % did, body={"base_rev": rev, "standard": "moe-strict"})
    rec("moe-strict 沒有教育部資料 → 明確失敗（409、不改設定）", st == 409 and "教育部" in r.get("message", ""), r.get("message", "")[:60])

    # ---- 單句重合成
    if a.no_net:
        rec("單句重合成（edge-tts）", True, "略過（--no-net）")
    else:
        st, r = cl.req("POST", "/api/doc/%s/synth" % did, body={"item": "p10@408", "reading": "ㄔㄨㄥˊ", "repl": "崇"})
        ok = st == 200 and r.get("text") == "它刻意不崇複 CI 已經做的事。"
        st2, b, hd = cl.req("GET", "/api/doc/%s/audio/%s" % (did, r.get("key", "0" * 16)), raw=True) if ok else (0, b"", {})
        rec("單句重合成（edge-tts）：送出的就是畫面寫的那一句、回傳音檔", ok and st2 == 200 and len(b) > 2000,
            "%s %s %d bytes" % (st, r.get("text") or r.get("message"), len(b)))
        rev = r.get("rev", rev)
    st, r = cl.req("POST", "/api/doc/%s/settings" % did, body={"base_rev": rev, "engine": "azure"})
    rev = r.get("rev", rev)
    st, r = cl.req("POST", "/api/doc/%s/synth" % did, body={"item": "p10@408", "reading": "ㄔㄨㄥˊ"})
    ssml = r.get("ssml", "")
    rec("Azure（只產 SSML、不連網）：這個字用 sapi 注音、其他照原文", st == 200 and r.get("dry_run")
        and '<phoneme alphabet="sapi" ph="ㄔㄨㄥˊ">重</phoneme>' in ssml and ssml.count("<phoneme") == 1, "%s %s %s" % (st, r.get("message", ""), ssml[:200]))
    st, r = cl.req("POST", "/api/doc/%s/synth" % did, body={"item": "p10@102", "reading": "ㄒㄧㄥˊ"})
    ssml = r.get("ssml", "")
    rec("Azure：詞表涵蓋的位置也照選定的讀音（不被詞表蓋掉）", st == 200 and 'ph="ㄒㄧㄥˊ">行</phoneme>' in ssml and 'ph="ㄧ">一' in ssml,
        "%s %s %s" % (st, r.get("message", ""), ssml[:240]))
    st, r = cl.req("POST", "/api/doc/%s/settings" % did, body={"base_rev": rev, "engine": "edge-tts"})
    rev = r.get("rev", rev)

    # ---- 經驗匯入
    learned, custom = shared / "lexicon-learned.tsv", shared / "lexicon-custom.tsv"
    st, r = cl.req("POST", "/api/doc/%s/import" % did, body={"dry_run": True})
    rows = r.get("rows", [])
    by = {x["id"]: x for x in rows}
    rec("匯入預覽：已確認的 3 處、預設寫自訂詞彙表", st == 200 and sorted(by) == ["p10@102", "p10@360", "p10@408"]
        and all(x["target"] == "custom" for x in rows), json.dumps([(x["src"], x["ctx"], x["reading"], x["dst"]) for x in rows], ensure_ascii=False))
    rec("匯入預覽：詞表涵蓋的「一行」沿用同一個詞、與固定詞表衝突會列出", by.get("p10@102", {}).get("src") == "一行"
        and by["p10@102"]["reading"] == "ㄧ ㄒㄧㄥˊ" and by["p10@102"]["conflicts"] and by["p10@102"]["conflicts"][0]["layer"] == "builtin",
        json.dumps(by.get("p10@102", {}).get("conflicts"), ensure_ascii=False))
    rec("匯入預覽：沒有涵蓋的單字加上下文條件（後一字；後面是英文時取緊鄰的一段）", by.get("p10@408", {}).get("ctx") == "後=複"
        and by["p10@408"]["dst"] == "崇" and by.get("p10@360", {}).get("ctx") == "後=\\x20Exp" and not by["p10@360"]["error"],
        "%s %s" % (by.get("p10@408", {}).get("ctx"), by.get("p10@360", {}).get("ctx")))
    rec("匯入前可取消：預覽不寫任何詞表（累積詞表不存在、自訂詞彙表只有範本）", not learned.exists()
        and (not custom.exists() or "\n#" in custom.read_text(encoding="utf-8") and len([ln for ln in custom.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]) == 1))
    custom_before = custom.read_bytes() if custom.exists() else b""
    by["p10@360"]["target"] = "learned"
    by["p10@102"]["on_conflict"] = "keep"
    st, r = cl.req("POST", "/api/doc/%s/import" % did, body={"dry_run": False, "rows": rows, "base_rev": rev})
    res = {x["id"]: x for x in r.get("results", [])}
    rec("匯入：自訂詞彙表 1（重）、累積詞表 1（和）、衝突選保留既有 → 沒寫", st == 200 and res.get("p10@408", {}).get("status") == "custom"
        and res.get("p10@360", {}).get("status") == "learned" and res.get("p10@102", {}).get("status") == "kept",
        json.dumps({k: v["status"] for k, v in res.items()}, ensure_ascii=False))
    ct = custom.read_text(encoding="utf-8") if custom.exists() else ""
    lt = learned.read_text(encoding="utf-8") if learned.exists() else ""
    rec("寫入內容：自訂詞彙表有「重 崇 ㄔㄨㄥˊ 後=複」、累積詞表有「和」與證據欄（人耳試聽、讀音標準）",
        "\n重\t崇\tㄔㄨㄥˊ\t後=複\tedge-tts:zh-TW-HsiaoChenNeural" in ct and "\n和\t" in lt and "\tlisten\t" in lt and "\tcommon\t" in lt,
        "custom %d 行、learned %d 行" % (ct.count("\n"), lt.count("\n")))
    rev = r.get("rev", rev)
    rec("匯入後「現在採用」：重 → 自訂詞彙表", "custom" in res.get("p10@408", {}).get("layers", ""), res.get("p10@408", {}).get("layers", "")[:80])
    # 衝突在畫面上選「用新的」
    for x in rows:
        x["skip"] = x["id"] != "p10@102"
    by["p10@102"]["on_conflict"] = "replace"
    st, r = cl.req("POST", "/api/doc/%s/import" % did, body={"dry_run": False, "rows": rows, "base_rev": rev})
    res2 = {x["id"]: x for x in r.get("results", [])}
    ct = custom.read_text(encoding="utf-8")
    rec("衝突選「用新的」：一行 ㄧ ㄒㄧㄥˊ 寫進自訂詞彙表、蓋過固定詞表", st == 200 and res2.get("p10@102", {}).get("status") == "custom"
        and "\n一行\t\tㄧ ㄒㄧㄥˊ" in ct and "custom" in res2["p10@102"].get("layers", ""), res2.get("p10@102", {}).get("layers", "")[:120])
    rev = r.get("rev", rev)
    st, d2 = cl.req("GET", "/api/doc/%s/data" % did)
    it2 = {x["id"]: x for x in d2.get("items", [])}.get("p10@102", {})
    rec("自訂詞彙表立即生效：重新整理後「一行」用自訂詞彙表、不再衝突", (it2.get("lexicon") or {}).get("layer") == "custom"
        or "p10@102" not in {x["id"] for x in d2.get("items", [])}, json.dumps(it2.get("lexicon"), ensure_ascii=False)[:120])
    st, r = cl.req("POST", "/api/doc/%s/undo" % did, body={})
    ct = custom.read_text(encoding="utf-8")
    rec("復原上次匯入：一行回到匯入前（自訂詞彙表只剩「重」）", st == 200 and "\n一行\t" not in ct and "\n重\t崇" in ct)
    st, r = cl.req("POST", "/api/doc/%s/undo" % did, body={})
    rec("再復原一次：自訂詞彙表回到匯入前、累積詞表回到沒有", st == 200 and custom.read_bytes() == custom_before and not learned.exists())
    rec("共用區裡使用者自己的檔沒動", (shared / "canary.txt").read_text(encoding="utf-8") == "共用區裡使用者自己的檔（測試）\n")

    # ---- 關掉再開：接續
    sd = shutdown(env, home)
    rec("服務結束（安裝程式用的 --shutdown）", sd.get("running") and sd.get("stopped"), json.dumps(sd))
    code, out, err, urls = launch(env, home, [fix])
    cl = Client(urls[0]) if urls else None
    st, d3 = cl.req("GET", "/api/doc/%s/data" % did) if cl else (0, {})
    dd = d3.get("session", {}).get("decisions", {})
    rec("關掉再開能接續：決定、單句重合成的結果都在", st == 200 and dd.get("p10@408", {}).get("reading") == "ㄔㄨㄥˊ"
        and dd.get("p05@219", {}).get("state") == "later" and (a.no_net or "p10@408" in d3["session"].get("synth", {})), "rev %s" % d3.get("session", {}).get("rev"))

    # ---- 讀音標準（有教育部資料）：只影響分類
    if a.fixture_moe:
        fm = tmp / "work" / "lesson-moe"
        shutil.copytree(a.fixture_moe, fm)
        before_fm = tree_sha(fm)
        code, out, err, urls = launch(env, home, [fm])
        c3 = Client(urls[0])
        dm = re.match(r"^/d/([0-9a-f]{12})$", c3.location).group(1)
        st, x = c3.req("GET", "/api/doc/%s/data" % dm)
        st, r = c3.req("POST", "/api/doc/%s/session" % dm, body={"base_rev": x["session"]["rev"], "decisions": {"p10@360": {"state": "confirmed", "reading": "ㄏㄜˊ"}}})
        g1 = {c["reading"]: c["grade"] for c in {i["id"]: i for i in x["items"]}["p10@360"]["candidates"]}
        st, r = c3.req("POST", "/api/doc/%s/settings" % dm, body={"base_rev": r["rev"], "standard": "moe-strict"})
        st2, y = c3.req("GET", "/api/doc/%s/data" % dm)
        g2 = {c["reading"]: c["grade"] for c in {i["id"]: i for i in y["items"]}.get("p10@360", {"candidates": []})["candidates"]}
        rec("讀音標準切換只影響分類：common「和」ㄏㄜˊ＝接受的常用讀法 → moe-strict＝非教育部讀音、ㄏㄢˋ＝教育部讀音",
            st == 200 and y["standard"] == "moe-strict" and g1.get("ㄏㄜˊ") == "接受的常用讀法" and g2.get("ㄏㄜˊ") == "非教育部讀音"
            and g2.get("ㄏㄢˋ") == "教育部讀音", "%s → %s" % (json.dumps(g1, ensure_ascii=False), json.dumps(g2, ensure_ascii=False)))
        rec("切換讀音標準不改已確認的決定", y["session"]["decisions"].get("p10@360", {}).get("reading") == "ㄏㄜˊ"
            and y["session"]["decisions"]["p10@360"]["state"] == "confirmed")
        rec("（有教育部資料的副本）工作資料夾 byte 不變", tree_sha(fm) == before_fm)
    shutdown(env, home)
    if a.tool_100:
        compat_tests(a, skill, tmp, env)
    if a.tool_110 and a.skill_110:
        compat_110(a, skill, tmp, env)
    if a.media_fixture and not a.only_azure:
        model_tests(a, skill, tmp, env)
        media_tests(a, skill, tmp, env)
    if a.azure_fixture:
        azure_tests(a, skill, tmp, env)
        if a.skill_111:
            azure_oldskill(a, skill, tmp, env)
        if a.skill_121:
            cue_oldskill(a, skill, tmp, env)

    # ---- 不寫稿件資料夾、不改 skill、日誌不含權杖
    rec("工作資料夾（原文稿、字幕、音檔、標註檔、報告）每個檔 byte 不變、沒有新檔", tree_sha(fix) == before_fix, "%d 檔" % len(before_fix))
    rec("tts-polyphone 的 skill 目錄 byte 不變、沒有留下 __pycache__", tree_sha(skill) == before_skill)
    log = (home / "state" / "server.log").read_text(encoding="utf-8")
    rec("服務日誌只有方法、路徑、狀態碼（不含權杖、cookie、查詢字串）", "t=" not in log and "tpp_s" not in log and "?" not in log, "%d 行" % log.count("\n"))
    outside = [p for p in tmp.rglob("*") if p.is_file() and not any(str(p).startswith(str(x)) for x in (home, shared, tmp / "work"))
               and not p.relative_to(tmp).parts[0].startswith(("home", "empty-bin", "shared", "fake-models"))]   # shared-*：各段測試自己的共用區
    rec("寫入只在本工具的資料夾與共用區", not outside, ", ".join(p.name for p in outside[:5]))
    fails = [n for n, ok, _ in RESULTS if not ok]
    print("RESULT: %d PASS / %d FAIL" % (len(RESULTS) - len(fails), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        rc = main()
    finally:      # 測試中途出錯也要讓服務結束（不留背景行程）
        for h in Path(sys.argv[sys.argv.index("--tmp") + 1]).glob("home*"):
            subprocess.run([sys.executable, "-B", str(APP / "ttsproof_launcher.py"), "--home", str(h), "--shutdown"],
                           capture_output=True, timeout=60)
    sys.exit(rc)
