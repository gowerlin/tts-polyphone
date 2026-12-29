"""讀音校正 1.2.6：輸出直接套用已確認的讀音、匯入詞表的回應、診斷記錄（logs/）。真的啟動服務、用 HTTP 操作。

  python -X utf8 -I -B test_confirmed.py --skill <tts-polyphone 1.2.3 版本目錄> --azure-fixture <Azure 素材> --tmp <暫存> \\
      [--skill-122 <tts-polyphone 1.2.2 版本目錄>] [--no-c]

- 素材＝fx-base.mp4／.srt、fx-audio.m4a／.srt 與兩份 <檔名>.detect.tsv（同 test_server.py --azure-fixture）；匯入並 L3 檢查（不呼叫 TTS）。
- Azure 一律用本機假伺服器（skill 的 tests/azure/fake_azure.py）與假金鑰；不連 edge-tts（A 與預覽不合成，C 只用 Azure）。
- 本工具的資料夾、共用區（TTS_POLYPHONE_HOME）都在 <暫存目錄>；工作資料夾名稱含標記字，最後掃描診斷記錄與匯出的 zip 找不到標記字、自製路徑、金鑰與權杖。
- --skill-122：工具 1.2.6 搭 skill 1.2.2 時畫面寫「要 tts-polyphone 1.2.3」、輸出照詞表、不帶 --confirmed，其餘照常。
"""
import argparse, base64, http.client, io, json, os, re, shutil, socket, sys, time, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_server as TS  # noqa: E402
TOOL_V = re.search(r'^TOOL_VERSION = "([^"]+)"', (Path(__file__).resolve().parent.parent / "payload" / "app" / "ttsproof_skill.py").read_text(encoding="utf-8"), re.M).group(1)

rec = TS.rec
MARK = "鱻驫標記"                      # 工作資料夾名稱與前端錯誤訊息裡的標記字
WORDS = ("小樹苗", "耐心照顧", "很重要", "跳過")   # 字幕裡的句子（內容）
# 確認：54 長（長大，詞表 ㄓㄤˇ→掌）→ ㄔㄤˊ 常；39 重（詞表沒有）→ ㄔㄨㄥˊ 蟲；12 行（第一行）→ ㄏㄤˊ（同詞表預設）；51 會 → ㄏㄨㄟˇ 原字；
# 40 要：之後再看（不套用）；44 要：略過（不套用）
DECS = {"fx-base@54": ("confirmed", "ㄔㄤˊ", "常"), "fx-base@39": ("confirmed", "ㄔㄨㄥˊ", "蟲"), "fx-base@12": ("confirmed", "ㄏㄤˊ", ""),
        "fx-base@51": ("confirmed", "ㄏㄨㄟˇ", ""), "fx-base@40": ("later", "ㄧㄠ", "腰"), "fx-base@44": ("skipped", "ㄧㄠ", "腰")}


def ssml_read(text, ssml, pos):
    s = re.sub(r"<!--.*?-->", "", ssml, flags=re.S)
    plain, rd = [], {}
    for m in re.finditer(r'<phoneme alphabet="sapi" ph="([^"]+)">([^<]*)</phoneme>|<[^>]+>|([^<]+)', s):
        if m.group(2) is not None:
            syl = m.group(1).split()
            for k, ch in enumerate(m.group(2)):
                if len(syl) == len(m.group(2)):
                    rd[len(plain)] = syl[k]
                plain.append(ch)
        elif m.group(3):
            plain.extend(m.group(3).replace("&amp;", "&"))
    plain = "".join(plain)
    a0 = max(0, pos - 3)
    i = plain.find(text[a0:pos + 4])
    return rd.get(i + pos - a0) if i >= 0 else "（對不到）"


def decide(cl, did, decs):
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    body = {iid: {"state": s, "reading": r, "repl": p} for iid, (s, r, p) in decs.items()}
    return cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": d["session"]["rev"], "decisions": body})


def newest(folder: Path, ext: str, before: set):
    c = [p for p in folder.glob("*" + ext) if p.name not in before] if folder.is_dir() else []
    return max(c, key=lambda p: p.stat().st_mtime) if c else None


def ws_open(cl, did):
    """最小的 WebSocket 連線（RFC 6455 握手）：連上就算一個分頁"""
    s = socket.create_connection(("127.0.0.1", cl.port), timeout=10)
    key = base64.b64encode(os.urandom(16)).decode()
    req = ("GET /api/live?doc=%s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
           "Sec-WebSocket-Version: 13\r\nOrigin: http://127.0.0.1:%d\r\nCookie: %s\r\n\r\n") % (did, cl.port, key, cl.port, cl.cookie)
    s.sendall(req.encode())
    head = s.recv(4096).decode("latin-1")
    return s, head.startswith("HTTP/1.1 101")


def diag_lines(home: Path, name="diag.log") -> list:
    out = []
    for p in sorted((home / "logs").glob(name + "*")):
        for ln in p.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(ln))
            except ValueError:
                out.append({"kind": "BROKEN", "line": ln[:80]})
    return out


def output_tests(a, skill: Path, tmp: Path, env0: dict, srv, folder: Path, home: Path, shared: Path):
    env = dict(env0)
    code, out, err, urls = TS.launch(env, home, [folder / "fx-base.mp4"], idle=900)
    cl = TS.Client(urls[0])
    did = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "").group(1)
    st, r = cl.req("POST", "/api/azure/save", body={"key": TS.K_GOOD, "region": "eastasia", "mode": "session"})
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    rec("確認讀音：skill 1.2.3 → 可以直接套用（media.confirmed.ok）", st == 200 and (d["media"].get("confirmed") or {}).get("ok"), json.dumps(d["media"].get("confirmed"), ensure_ascii=False))
    st, r = decide(cl, did, DECS)
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    imp = next(x for x in d["media"]["imports"] if x["stem"] == "fx-base")
    rec("每支影片的確認處數：已確認 4 處（之後再看、略過不算）、還沒匯入詞表 4 處", imp.get("confirmed") == {"n": 4, "not_imported": 4}, json.dumps(imp.get("confirmed")))
    mdir = folder / ".tts-polyphone" / "media" / "fx-base"
    text = (mdir / "fx-base.txt").read_text(encoding="utf-8")
    fixed = folder / "fixed"
    # ---- A edge-tts
    before = {p.name for p in fixed.glob("*")} if fixed.is_dir() else set()
    pv, job = TS.fix_run(cl, did, {"stem": "fx-base", "mode": "a", "engine": "edge-tts"})
    c = (pv or {}).get("confirmed") or {}
    tts = newest(fixed, ".tts.txt", before)
    tt = tts.read_text(encoding="utf-8") if tts else ""
    rec("A edge-tts：預覽寫套用 4 處、還沒匯入 4 處、照舊 1 處；替換稿 長→常、重→蟲、行→杭（詞表照舊）、會照原字；之後再看與略過的「要」不換",
        c.get("n") == 4 and c.get("not_imported") == 4 and (c.get("applied") or {}).get("same") == 1 and job and job["exit"] == 0 and tt
        and tt[54] == "常" and tt[39] == "蟲" and tt[12] == "杭" and tt[51] == "會" and tt[40] == "要" and tt[44] == "要",
        json.dumps({"c": c, "chars": tt[54] + tt[39] + tt[12] + tt[51] + tt[40] + tt[44] if tt else None}, ensure_ascii=False))
    # ---- A Azure
    before = {p.name for p in fixed.glob("*")}
    pv, job = TS.fix_run(cl, did, {"stem": "fx-base", "mode": "a", "engine": "azure"})
    p = newest(fixed, ".ssml", before)
    ss = p.read_text(encoding="utf-8") if p else ""
    got = {x: ssml_read(text, ss, x) for x in (54, 39, 12, 51, 40, 44)}
    rec("A Azure：SSML 在確認處包確認的注音（長 ㄔㄤˊ、重 ㄔㄨㄥˊ、行 ㄏㄤˊ、會 ㄏㄨㄟˇ）；之後再看與略過的「要」沒有指定",
        got == {54: "ㄔㄤˊ", 39: "ㄔㄨㄥˊ", 12: "ㄏㄤˊ", 51: "ㄏㄨㄟˇ", 40: None, 44: None}, json.dumps(got, ensure_ascii=False))
    # ---- 量測語速（預覽）：樣本用確認後的替換稿
    st, rp = cl.req("POST", "/api/doc/%s/rate" % did, body={"stem": "fx-base", "engine": "edge-tts", "dry_run": True})
    plan = json.loads((mdir / "fx-base.rate-plan.json").read_text(encoding="utf-8"))
    sends = [x["send"] for x in plan.get("samples", [])]
    rec("量測語速（預覽）：寫套用 4 處；每組樣本都是確認後替換稿的一段", st == 200 and (rp.get("confirmed") or {}).get("n") == 4 and sends and all(x in tt for x in sends), "%d 組" % len(sends))
    if a.no_c:
        TS.shutdown(env, home)
        return
    # ---- C Azure（cue）：送給假伺服器的段 SSML
    n0 = len(srv.synth_requests())
    before = {p.name for p in fixed.glob("*")}
    pv, job = TS.fix_run(cl, did, {"stem": "fx-base", "mode": "c", "engine": "azure", "voice": "", "align": "cue", "rate": "+0%"})
    rq = [e for e in srv.synth_requests()[n0:] if e["result"] == 200]
    seg = next((e["ssml"] for e in rq if "慢慢" in e.get("ssml", "") and "打開設定檔" in e.get("ssml", "")), "")
    got = {x: ssml_read(text, seg, x) for x in (54, 39, 12, 51)}
    rec("C Azure（cue）：預覽寫套用 4 處；送出的段 SSML 每一處都是確認的注音；完成 exit 0；工作名稱寫「套用已確認的讀音 4 處」",
        (pv.get("confirmed") or {}).get("n") == 4 and job and job["exit"] == 0 and got == {54: "ㄔㄤˊ", 39: "ㄔㄨㄥˊ", 12: "ㄏㄤˊ", 51: "ㄏㄨㄟˇ"}
        and "套用已確認的讀音 4 處" in job.get("title", "") + json.dumps(job.get("steps"), ensure_ascii=False), "exit %s %s" % ((job or {}).get("exit"), got))
    # ---- 預覽之後改了確認 → 要重新預覽；只改第 2 段 → 只重產第 2 段
    st, pv1 = cl.req("POST", "/api/doc/%s/fix" % did, body={"stem": "fx-base", "mode": "c", "engine": "azure", "voice": "", "align": "cue", "rate": "+0%", "dry_run": True})
    d2 = dict(DECS, **{"fx-base@79": ("confirmed", "ㄒㄧㄥˊ", "形")})
    decide(cl, did, d2)
    st, r = cl.req("POST", "/api/doc/%s/fix" % did, body={"stem": "fx-base", "mode": "c", "engine": "azure", "voice": "", "align": "cue", "rate": "+0%", "dry_run": False})
    rec("預覽之後改了確認的讀音 → 「確定執行」要先重新預覽（409 need_preview）", st == 409 and r.get("error") == "need_preview", str(st))
    n1 = len(srv.synth_requests())
    pv, job = TS.fix_run(cl, did, {"stem": "fx-base", "mode": "c", "engine": "azure", "voice": "", "align": "cue", "rate": "+0%"})
    rq = [e for e in srv.synth_requests()[n1:] if e["result"] == 200]
    s1 = [e for e in rq if "打開設定檔" in e.get("ssml", "") and "慢慢" in e.get("ssml", "")]
    s2 = [e for e in rq if "百" in e.get("ssml", "") and "大約五" in e.get("ssml", "")]
    rec("快取：只改第 2 段的確認 → 預覽 1 段在快取；執行只重送第 2 段（行 ㄒㄧㄥˊ），第 1 段沒有再送",
        (pv.get("azure") or {}).get("cached_segments") == 1 and job and job["exit"] == 0 and s2 and not s1 and ssml_read(text, s2[0]["ssml"], 79) == "ㄒㄧㄥˊ",
        "cached %s、第 1 段 %d、第 2 段 %d" % ((pv.get("azure") or {}).get("cached_segments"), len(s1), len(s2)))
    # ---- C Azure（segment）
    before = {p.name for p in fixed.glob("*")}
    pv, job = TS.fix_run(cl, did, {"stem": "fx-base", "mode": "c", "engine": "azure", "voice": "", "align": "segment"})
    p = newest(fixed, ".ssml", before)
    ss = p.read_text(encoding="utf-8") if p else ""
    got = {x: ssml_read(text, ss, x) for x in (54, 39, 12, 51, 79)}
    rec("C Azure（segment）：完成；SSML 每一處都是確認的注音", job and job["exit"] in (0, 1) and got == {54: "ㄔㄤˊ", 39: "ㄔㄨㄥˊ", 12: "ㄏㄤˊ", 51: "ㄏㄨㄟˇ", 79: "ㄒㄧㄥˊ"},
        "exit %s %s" % ((job or {}).get("exit"), json.dumps(got, ensure_ascii=False)))
    # ---- 匯入詞表之後：還沒匯入的處數減少
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    st, r = cl.req("POST", "/api/doc/%s/import" % did, body={"base_rev": d["session"]["rev"]})
    st2, d = cl.req("GET", "/api/doc/%s/data" % did)
    imp = next(x for x in d["media"]["imports"] if x["stem"] == "fx-base")
    rec("匯入詞表之後：寫進或已有相同詞條的確認處不再算「還沒匯入」（長大衝突、保留既有 → 仍算還沒匯入）", st == 200 and imp["confirmed"]["n"] == 5
        and imp["confirmed"]["not_imported"] == r["counts"]["kept"] + r["counts"]["error"] + r["counts"]["skipped"], json.dumps([imp["confirmed"], r.get("counts")]))
    TS.shutdown(env, home)


def oldskill_tests(a, tmp: Path, env0: dict):
    skill = Path(a.skill_122).resolve()
    home, shared = tmp / "home-122", tmp / "shared-122"
    home.mkdir()
    shared.mkdir()
    folder = tmp / "work" / "old122"
    TS.azure_folder(argparse.Namespace(azure_fixture=a.azure_fixture), skill, folder, shared)
    env = dict(env0, TTS_POLYPHONE_SKILL=str(skill), TTS_POLYPHONE_HOME=str(shared), TTS_POLYPHONE_PROOFREAD_HOME=str(home))
    code, out, err, urls = TS.launch(env, home, [folder / "fx-base.mp4"], idle=300)
    cl = TS.Client(urls[0])
    did = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "").group(1)
    decide(cl, did, DECS)
    st, d = cl.req("GET", "/api/doc/%s/data" % did)
    cf = d["media"].get("confirmed") or {}
    fixed = folder / "fixed"
    before = {p.name for p in fixed.glob("*")} if fixed.is_dir() else set()
    pv, job = TS.fix_run(cl, did, {"stem": "fx-base", "mode": "a", "engine": "edge-tts"})
    tts = newest(fixed, ".tts.txt", before)
    tt = tts.read_text(encoding="utf-8") if tts else ""
    log = " ".join((job or {}).get("log", []))
    rec("搭 skill 1.2.2：畫面寫「要 tts-polyphone 1.2.3」；A 照常輸出（照詞表：長→掌）、沒有帶 --confirmed", not cf.get("ok") and "1.2.3" in (cf.get("why") or "")
        and (pv.get("confirmed") or {}).get("ok") is False and job and job["exit"] == 0 and tt and tt[54] == "掌" and "--confirmed" not in log, (cf.get("why") or "")[:60])
    TS.shutdown(env, home)


def import_tests(a, skill: Path, tmp: Path, env0: dict):
    """匯入詞表的每一種情況都有回應（成功寫入並回結果；失敗回原因）。都在暫存的共用區。"""
    res = []

    def fresh(name):
        home, shared = tmp / ("home-imp-" + name), tmp / ("shared-imp-" + name)
        home.mkdir()
        shared.mkdir()
        folder = tmp / "work" / ("imp-" + name)
        shutil.copytree(tmp / "work" / "base", folder)
        env = dict(env0, TTS_POLYPHONE_HOME=str(shared), TTS_POLYPHONE_PROOFREAD_HOME=str(home))
        code, out, err, urls = TS.launch(env, home, [folder / "fx-base.mp4"], idle=300)
        cl = TS.Client(urls[0])
        did = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "").group(1)
        return env, home, shared, cl, did

    def imp(cl, did, rows=None, **kw):
        st, d = cl.req("GET", "/api/doc/%s/data" % did)
        body = dict({"base_rev": d["session"]["rev"]}, **kw)
        if rows is not None:
            body["rows"] = rows
        return cl.req("POST", "/api/doc/%s/import" % did, body=body)

    def preview(cl, did):
        return cl.req("POST", "/api/doc/%s/import" % did, body={"dry_run": True})[1]["rows"]

    env, home, shared, cl, did = fresh("a")
    decide(cl, did, {"fx-base@39": ("confirmed", "ㄔㄨㄥˊ", "")})
    rec("匯入（詞表檔還不存在、一列）：預覽時共用區沒有兩份詞表 → 寫進自訂詞彙表、回結果", not (shared / "lexicon-learned.tsv").exists()
        and (lambda r: r[0] == 200 and r[1]["counts"]["custom"] == 1)(imp(cl, did, preview(cl, did))), "")
    decide(cl, did, {"fx-base@39": ("confirmed", "ㄔㄨㄥˊ", ""), "fx-base@51": ("confirmed", "ㄏㄨㄟˇ", ""), "fx-base@54": ("confirmed", "ㄔㄤˊ", "")})
    rows = preview(cl, did)
    st, r = imp(cl, did, rows)
    rec("匯入（多列、詞表檔已存在）：已有相同 1、寫入 1、衝突預設保留既有 1；每列都有結果", st == 200 and r["counts"] == {"custom": 1, "learned": 0, "same": 1, "kept": 1, "error": 0, "skipped": 0},
        json.dumps(r.get("counts")))
    rows = [dict(x, on_conflict="replace") if x["src"] == "長大" else dict(x, skip=True) for x in preview(cl, did)]
    st, r = imp(cl, did, rows)
    rec("匯入（衝突選「用新的」）：寫進自訂詞彙表、其他勾掉的列是「沒有勾選」", st == 200 and r["counts"]["custom"] == 1 and r["counts"]["skipped"] == 2, json.dumps(r.get("counts")))
    rows = [dict(x, target="learned", on_conflict="replace", skip=x["src"] != "會") for x in preview(cl, did)]
    rows = [dict(x, reading="ㄏㄨㄟˋ") if x["src"] == "會" else x for x in rows]
    st, r = imp(cl, did, rows)
    rec("匯入（寫進累積詞表）", st == 200 and r["counts"]["learned"] == 1, json.dumps(r.get("counts")))
    rows = [dict(x, src="") for x in preview(cl, did)][:1]
    st, r = imp(cl, did, rows)
    rec("匯入（原詞空白，沒按重新檢查就寫入）→ 400、寫原因、回每一列的檢查結果、沒有寫入", st == 400 and r.get("error") == "invalid" and "格式不對" in r.get("message", "") and r.get("rows"), r.get("message", "")[:60])
    rows = [dict(x, dst="") for x in preview(cl, did) if x["src"] == "長大"]
    st, r = imp(cl, did, [dict(x, on_conflict="replace") for x in rows])
    rec("匯入（替換字空白）：可以寫入", st == 200 and r["counts"]["error"] == 0, json.dumps(r.get("counts")))
    st, r = imp(cl, did, [dict(x, skip=True) for x in preview(cl, did)])
    rec("匯入（全部沒勾）→ 400 empty、寫原因", st == 400 and r.get("error") == "empty", r.get("message", "")[:40])
    st, r = cl.req("POST", "/api/doc/%s/import" % did, body={"base_rev": -5, "rows": preview(cl, did)})
    rec("匯入（別的分頁先存過）→ 409、寫原因", st == 409 and r.get("error") == "rev", r.get("message", "")[:40])
    learned = shared / "lexicon-learned.tsv"
    learned.unlink()
    learned.mkdir()
    st, r = imp(cl, did, preview(cl, did))
    rec("匯入（共用區寫不進去：詞表檔變成資料夾）→ 500 import_failed、原因與下一步（已備份、排除後再按）", st == 500 and r.get("error") == "import_failed"
        and "已備份" in r.get("message", "") and "再按" in r.get("message", ""), r.get("message", "")[:80])
    learned.rmdir()
    TS.shutdown(env, home)
    return res


def diag_tests(a, tmp: Path, env0: dict, home: Path, folder: Path, shared: Path):
    env = dict(env0, TTSPROOF_TEST_FAULT="1")
    code, out, err, urls = TS.launch(env, home, [folder / "fx-base.mp4"], idle=900)
    cl = TS.Client(urls[0])
    did = re.match(r"^/d/([0-9a-f]{12})$", cl.location or "").group(1)
    secrets_ = [TS.K_GOOD, cl.cookie.split("=", 1)[1]] + [re.search(r"t=([^&]+)", u).group(1) for u in urls if "t=" in u]
    st, r = cl.req("GET", "/api/diag/fault")
    rev = lambda: cl.req("GET", "/api/doc/%s/data" % did)[1]["session"]["rev"]   # noqa: E731
    st2, _ = cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": rev(), "decisions": {"fx-base@39": {"state": "confirmed", "reading": "ㄅㄅㄅ" + MARK}}})
    s, ok = ws_open(cl, did)
    time.sleep(0.5)
    s.close()
    time.sleep(1.5)
    st3, r3 = cl.req("POST", "/api/client-log", body={"events": [
        {"kind": "error", "msg": "TypeError: x is undefined " + MARK + " 小樹苗", "src": "/static/app.js", "line": 12, "col": 3, "stack": "at f (app.js:12)"},
        {"kind": "fetch", "method": "POST", "url": "/api/doc/%s/import" % did, "status": 500, "ms": 9},
        {"kind": "stuck", "where": "div#import-dialog>button.btn.primary", "ms": 10000, "text": "確定寫入"},
        {"kind": "live", "msg": "reconnected", "n": 2, "ms": 3000}, {"kind": "bogus", "msg": "x"}]})
    st4, r4 = cl.req("POST", "/api/client-log", body={"events": [{"kind": "info", "msg": "x"}] * 20})
    st5, r5 = cl.req("POST", "/api/client-log", body={"events": [{"kind": "info", "msg": "x"}] * 20})
    st6, r6 = cl.req("POST", "/api/client-log", body={"events": [{"kind": "info", "msg": "x"}] * 20})
    rec("前端回報：收下 4 筆（不認得的種類丟掉）；每分鐘最多 60 筆，超過回 429", st3 == 200 and r3.get("n") == 4 and st4 == 200 and st5 == 200 and st6 == 429, "%s %s %s %s" % (st3, st4, st5, st6))
    L = diag_lines(home)
    kinds = {x["kind"] for x in L}
    exc = [x for x in L if x["kind"] == "exception"]
    rec("診斷記錄：伺服器例外記類型、訊息、堆疊（500）", st == 500 and exc and exc[-1].get("type") == "RuntimeError" and "Traceback" in exc[-1].get("stack", ""), json.dumps(exc[-1] if exc else None, ensure_ascii=False)[:160])
    rec("診斷記錄：每個請求有方法、路徑樣式（ID 換成代號）、狀態碼、耗時、錯誤代碼", any(x["kind"] == "request" and x.get("path") == "/api/doc/<doc>/session" and x.get("status") == 400
        and x.get("error") == "invalid" and isinstance(x.get("ms"), int) for x in L) and not any("/api/doc/%s" % did in json.dumps(x) for x in L))
    rec("診斷記錄：長連線的連上與斷線（doc 代號、分頁數）", ok and any(x["kind"] == "live-open" and x.get("doc", "").startswith("doc#") for x in L) and any(x["kind"] == "live-close" for x in L))
    cs = {x["kind"] for x in L if x.get("src") == "client"}
    rec("診斷記錄：前端錯誤、請求失敗、按鈕沒回應、重新連線都寫進來、標 client", {"client-error", "client-fetch", "client-stuck", "client-live"} <= cs, str(sorted(cs)))
    sk = [x for x in L if x["kind"] in ("skill", "job-step")]
    rec("診斷記錄：skill 指令記子指令與參數名、exit、耗時（前面幾段的匯入與輸出）", sk and all(isinstance(x.get("cmd"), list) and "exit" in x and "ms" in x for x in sk)
        and any("media" in x["cmd"] and "fix" in x["cmd"] for x in sk), "%d 筆" % len(sk))
    rec("診斷記錄：背景工作的開始與結束寫在檔案裡（服務結束後還在）、服務起訖記原因", {"job-start", "job-end", "service-start", "service-stop"} <= kinds
        and any(x["kind"] == "service-stop" and x.get("reason") == "shutdown" for x in L), str(sorted(kinds))[:200])
    # ---- 詳細記錄：預設關；打開才寫含內容的 diag-detail.log；關掉不再寫；刪除
    st, s0 = cl.req("GET", "/api/diag")
    rec("詳細記錄：預設關、沒有 diag-detail.log", st == 200 and s0["detail"] is False and not list((home / "logs").glob("diag-detail.log*")))
    st, s1 = cl.req("POST", "/api/diag/detail", body={"on": True})
    cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": rev(), "decisions": {"fx-base@39": {"state": "confirmed", "reading": "ㄆㄆㄆ" + MARK}}})
    det = (home / "logs" / "diag-detail.log").read_text(encoding="utf-8") if (home / "logs" / "diag-detail.log").is_file() else ""
    cfg = json.loads((home / "config.json").read_text(encoding="utf-8")) if (home / "config.json").is_file() else {}
    rec("詳細記錄：打開後 diag-detail.log 有內容（標記字）、設定記在 config.json", s1.get("detail") and MARK in det and cfg.get("diag_detail") is True, "%d bytes" % len(det))
    st, s2 = cl.req("POST", "/api/diag/delete-detail", body={})
    rec("詳細記錄：開著時不能刪（409）", st == 409)
    cl.req("POST", "/api/diag/detail", body={"on": False})
    n_det = (home / "logs" / "diag-detail.log").stat().st_size
    cl.req("POST", "/api/doc/%s/session" % did, body={"base_rev": rev(), "decisions": {"fx-base@39": {"state": "confirmed", "reading": "ㄇㄇㄇ" + MARK}}})
    rec("詳細記錄：關掉之後不再寫", (home / "logs" / "diag-detail.log").stat().st_size == n_det and "diag_detail" not in json.loads((home / "config.json").read_text(encoding="utf-8")))
    st, s3 = cl.req("POST", "/api/diag/delete-detail", body={})
    rec("詳細記錄：關掉後可以刪除（檔案不見了）", st == 200 and s3.get("deleted", 0) >= 1 and not list((home / "logs").glob("diag-detail.log*")))
    # ---- 匯出：先預覽內容；存的 zip 就是預覽的內容（不含詳細記錄）
    st, pv = cl.req("POST", "/api/diag/preview", body={"ua": "Mozilla/5.0 (test) " + MARK, "appv": TOOL_V})     # 1.2.7：網頁程式的版號
    st2, raw, hd = cl.req("GET", "/api/diag/export/%s" % pv.get("id", "0" * 16), raw=True)
    names, same = [], False
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        names = z.namelist()
        same = all(z.read(f["name"]).decode("utf-8")[-200000:] == f["text"] for f in pv["files"])
        info = json.loads(z.read("diag-info.json").decode("utf-8"))
    except (zipfile.BadZipFile, KeyError, ValueError):
        info = {}
    rec("匯出：預覽列出 diag-info.json 與 diag.log；存的 zip 內容和預覽相同；沒有詳細記錄", st == 200 and st2 == 200 and names == ["diag-info.json", "diag.log"] and same
        and "application/zip" in hd.get("Content-Type", ""), str(names))
    rec("匯出：版本（讀音校正、網頁程式、skill）、作業系統、瀏覽器、Python、ffmpeg；設定只有名稱與「已設定」", info.get("tool_version") == TOOL_V and info.get("app_version") == TOOL_V and info.get("app_version_match") is True and info.get("skill_version") and info.get("os")
        and info.get("python") and info.get("ffmpeg") and "Mozilla" in info.get("browser", "") and all(v == "已設定" for v in list(info.get("config", {}).values()) + list(info.get("env", {}).values())),
        json.dumps({k: info.get(k) for k in ("tool_version", "skill_version", "python")}, ensure_ascii=False))
    st, _ = cl.req("GET", "/api/diag/export/%s" % ("f" * 16))
    rec("匯出：沒有預覽過（或過期）的代號 → 404", st == 404)
    TS.shutdown(env, home)
    # ---- 內容掃描：預設記錄（每一份）與匯出的 zip 都找不到標記字、句子、檔名、自製路徑、家目錄、金鑰與權杖
    blobs = {p.name: p.read_bytes() for p in (home / "logs").glob("diag.log*")}
    blobs["export.zip/diag.log"] = zipfile.ZipFile(io.BytesIO(raw)).read("diag.log") if names else b""
    blobs["export.zip/diag-info.json"] = zipfile.ZipFile(io.BytesIO(raw)).read("diag-info.json") if names else b""
    needles = [MARK, folder.name] + list(WORDS) + ["fx-base", "fx-audio", "ㄔㄤˊ", "ㄔㄨㄥˊ", str(tmp), str(tmp).replace("\\", "/"), str(Path.home()),
                                                  str(Path.home()).replace("\\", "/"), Path.home().name] + secrets_
    hits = ["%s:%s" % (n, x[:8]) for n, b in blobs.items() for x in needles if x and (x.encode("utf-8") in b or x.encode("utf-8").decode("utf-8").replace("\\", "\\\\").encode("utf-8") in b)]
    rec("內容掃描：預設記錄 %d 份與匯出的 zip 都沒有標記字、句子、檔名、自製路徑、家目錄、金鑰、登入權杖與 cookie" % (len(blobs) - 2), not hits and len(blobs) >= 3, ", ".join(hits[:6]))


def rotate_test(tmp: Path):
    sys.path.insert(0, str(HERE.parent / "payload" / "app"))
    import ttsproof_server as SV
    h = tmp / "rot-home"
    h.mkdir()
    dg = SV.Diag(h, max_bytes=4000, keep=5)
    for i in range(600):
        dg.log("request", method="GET", path="/x", status=200, ms=i)
    fs = sorted((h / "logs").glob("diag.log*"))
    sizes = [p.stat().st_size for p in fs]
    last = json.loads((h / "logs" / "diag.log").read_text(encoding="utf-8").splitlines()[-1])
    rec("輪替：每份不超過上限、最多 5 份（diag.log＋.1～.4）、最新的一筆在 diag.log", len(fs) == 5 and max(sizes) <= 4000 and last["ms"] == 599,
        "%d 份 %s" % (len(fs), sizes))
    m = dg.mask("%s 小樹苗 ㄔㄤˊ GOODKEY000dddd4444eeee5555ffff66 ok" % (tmp / "x" / MARK / "第1課.mp4"))
    rec("遮罩：路徑、檔名、漢字與注音、長權杖都換掉，英文與數字留著", MARK not in m and "小樹苗" not in m and "ㄔㄤˊ" not in m and "GOODKEY" not in m and "ok" in m, m)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--azure-fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--skill-122", default="")
    ap.add_argument("--no-c", action="store_true")
    ap.add_argument("--fake-azure", default=str(HERE.parents[1] / "tests" / "azure" / "fake_azure.py"))
    a = ap.parse_args()
    skill, tmp = Path(a.skill).resolve(), Path(a.tmp).resolve()
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    sys.path.insert(0, str(Path(a.fake_azure).resolve().parent))
    from fake_azure import FakeAzure
    srv = FakeAzure(TS.K_GOOD, {}).start()
    home, shared = tmp / "home", tmp / "shared"
    home.mkdir()
    shared.mkdir()
    env0 = dict(os.environ, TTS_POLYPHONE_HOME=str(shared), TTS_POLYPHONE_SKILL=str(skill), TTS_POLYPHONE_PROOFREAD_HOME=str(home),
                TTS_POLYPHONE_AZURE_ENDPOINT=srv.url, TTS_POLYPHONE_AZURE_BACKOFF="0.05", PYTHONDONTWRITEBYTECODE="1")
    for k in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION", "TTSPROOF_AZURE_DRYRUN"):
        env0.pop(k, None)
    os.environ["TTS_POLYPHONE_HOME"] = str(shared)
    base = tmp / "work" / "base"
    TS.azure_folder(argparse.Namespace(azure_fixture=a.azure_fixture), skill, base, shared)
    folder = tmp / "work" / ("課程%s資料夾" % MARK)
    TS.azure_folder(argparse.Namespace(azure_fixture=a.azure_fixture), skill, folder, shared)
    before_skill = TS.tree_sha(skill)
    try:
        output_tests(a, skill, tmp, env0, srv, folder, home, shared)
        if a.skill_122:
            oldskill_tests(a, tmp, env0)
        import_tests(a, skill, tmp, env0)
        diag_tests(a, tmp, env0, home, folder, shared)
        rotate_test(tmp)
    finally:
        srv.stop()
        for h in tmp.glob("home*"):
            TS.subprocess.run([sys.executable, "-B", str(TS.APP / "ttsproof_launcher.py"), "--home", str(h), "--shutdown"], capture_output=True, timeout=60)
    rec("tts-polyphone 的 skill 目錄 byte 不變", TS.tree_sha(skill) == before_skill)
    fails = [n for n, ok, _ in TS.RESULTS if not ok]
    print("RESULT: %d PASS / %d FAIL" % (len(TS.RESULTS) - len(fails), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
