"""讀音校正：單元測試（只用標準函式庫）＋安裝包的靜態檢查。

  python -X utf8 -I -B test_units.py --skill <tts-polyphone 版本目錄> --fixture <make_fixture.py 的輸出> --tmp <暫存目錄> \
      [--media-fixture <tts-polyphone 的 tests/media/make_media_fixture.py 產生的素材目錄（要有 fx-base.mp4 與 fx-base.{srt,vtt,ass,ssa,sbv,lrc}）>]

skill 的版號一律讀 --skill 的 SKILL.md（不寫死）；要求不低於本工具的 MIN_SKILL。
"""
import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VER = HERE.parent
APP = VER / "payload" / "app"
sys.path.insert(0, str(APP))
sys.dont_write_bytecode = True
import ttsproof_skill as K  # noqa: E402

RESULTS = []


def rec(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (("：" + str(detail)) if detail else ""), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--media-fixture", default="")
    ap.add_argument("--skill-110", default="", help="tts-polyphone 1.1.0 版本目錄（工具搭 skill 1.1.0：下載按鈕灰掉）")
    ap.add_argument("--skill-111", default="", help="tts-polyphone 1.1.1 版本目錄（工具 1.2.0 搭 skill 1.1.1：Azure 設定與 Azure 的 C 灰掉）")
    a = ap.parse_args()
    skill, fix, tmp = Path(a.skill).resolve(), Path(a.fixture).resolve(), Path(a.tmp).resolve()
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    os.environ["TTS_POLYPHONE_HOME"] = str(tmp / "shared")
    os.environ.pop("TTS_POLYPHONE_SKILL", None)

    # ---- 相容檢查（skill 的版號讀 SKILL.md，不寫死）
    sv = K.skill_version(skill)
    res = K.check(skill=str(skill))
    rec("相容檢查：tts-polyphone %s（SKILL.md 讀到的版號）通過、不低於 MIN_SKILL %s" % (sv, K.MIN_SKILL),
        res["ok"] and res["version"] == sv and K.parse_version(sv) >= K.parse_version(K.MIN_SKILL), res["message"])
    rec("版號：工具 %s、MIN_SKILL %s（搭 skill 1.1.0 照常可用；下載模型要 skill 1.1.1、Azure 設定與 C 要 1.2.0）" % (K.TOOL_VERSION, K.MIN_SKILL),
        K.TOOL_VERSION == "1.2.9" and K.MIN_SKILL == "1.1.0" and K.AZURE_SKILL == "1.2.0")
    html = (APP / "static" / "app.html").read_text(encoding="utf-8")
    js = (APP / "static" / "app.js").read_text(encoding="utf-8")
    rec("1.2.7：網頁的程式與樣式網址帶版號（app.js?v=、app.css?v= 與工具版號相同）、app.js 自己的版號相同",
        ("/static/app.js?v=%s\"" % K.TOOL_VERSION) in html and ("/static/app.css?v=%s\"" % K.TOOL_VERSION) in html
        and ("var APP_V = '%s'" % K.TOOL_VERSION) in js)
    rec("1.2.6：輸出直接套用已確認的讀音要 skill 1.2.3（1.2.2 以前不提供並寫「要 1.2.3」）",
        K.confirmed_can("1.2.3")["ok"] and K.confirmed_can("1.3.0")["ok"] and not K.confirmed_can("1.2.2")["ok"] and "1.2.3" in K.confirmed_can("1.2.2")["why"]
        and not K.confirmed_can(None)["ok"])
    cr = K.confirmed_rows("很重要長大會", "s", {"s@1": {"state": "confirmed", "reading": "ㄔㄨㄥˊ", "repl": "蟲"}, "s@3": {"state": "confirmed", "reading": "ㄔㄤˊ", "repl": "長"},
                                              "s@5": {"state": "later", "reading": "ㄏㄨㄟˇ"}, "s@2": {"state": "skipped", "reading": "ㄧㄠ"}, "t@1": {"state": "confirmed", "reading": "ㄏ"},
                                              "s@99": {"state": "confirmed", "reading": "ㄏ"}, "s@0": {"state": "confirmed", "reading": ""}})
    tsv = K.confirmed_tsv(cr, "s")
    rec("1.2.6：確認讀音檔只收這支、已確認、位置在原文裡的；替換字和原字相同算「原字」；之後再看、略過、待確認不收；同樣的確認寫出同樣的檔",
        cr == [(1, "重", "ㄔㄨㄥˊ", "蟲"), (3, "長", "ㄔㄤˊ", "")] and tsv.splitlines()[1:] == ["位置\t字\t讀音\t替換", "1\t重\tㄔㄨㄥˊ\t蟲", "3\t長\tㄔㄤˊ\t-"]
        and K.confirmed_tsv(cr, "s") == tsv, tsv)
    rec("1.2.6：時間比較（瀏覽器的 …Z 與本工具的 +08:00 是同一刻）", K.iso_ts("2026-12-28T16:30:00.000Z") == K.iso_ts("2026-12-29T00:30:00+08:00") and K.iso_ts("x") is None)
    rec("1.2.5：「每條字幕起點不動」與量測語速要 skill 1.2.2（1.2.1、1.1.0 不提供並寫原因；1.2.2、1.3.0 可用）",
        K.cue_can("1.2.2")["ok"] and K.cue_can("1.3.0")["ok"] and not K.cue_can("1.2.1")["ok"] and "1.2.2" in K.cue_can("1.2.1")["why"]
        and not K.cue_can("1.1.0")["ok"] and not K.cue_can(None)["ok"])
    rc_ = {x: K.rate_check(x) for x in ("-4%", "+8%", "4", "-4", "0%", "-30%", "+30%", "+31%", "-40%", "abc", "", "4.5%", "－4％")}
    rec("1.2.5：手動語速的寫法（整數百分比、−30%～+30%；只寫數字補 %、全形符號也可以）",
        rc_ == {"-4%": "-4%", "+8%": "+8%", "4": "+4%", "-4": "-4%", "0%": "+0%", "-30%": "-30%", "+30%": "+30%", "+31%": None, "-40%": None, "abc": None,
                "": None, "4.5%": None, "－4％": "-4%"}, rc_)
    core = res["core"]
    r = K.check(skill=str(tmp / "none"))
    rec("相容檢查：找不到 skill → 不通過、寫明要先裝", not r["ok"] and "找不到 tts-polyphone" in r["message"])
    old = tmp / "old"
    shutil.copytree(skill, old)
    sm = old / "SKILL.md"
    sm.write_text(sm.read_text(encoding="utf-8").replace("tts-polyphone-version: %s" % sv, "tts-polyphone-version: 1.0.0"), encoding="utf-8")
    r = K.check(skill=str(old))
    rec("相容檢查：skill 1.0.0 → 明確拒絕、提示先更新 skill 到 1.1.0", not r["ok"] and "版本太舊" in r["message"] and "更新" in r["message"]
        and "1.1.0" in r["message"], r["message"])
    sm.write_text(sm.read_text(encoding="utf-8").replace("tts-polyphone-version: 1.0.0", "tts-polyphone-version: %s" % sv), encoding="utf-8")
    py = old / "scripts" / "polyphone.py"
    py.write_text(py.read_text(encoding="utf-8").replace("def learn_conflicts(", "def learn_conflicts_renamed("), encoding="utf-8")
    r = K.check(skill=str(old))
    rec("相容檢查：介面少了 learn_conflicts → 不相容（不用錯的格式寫檔）", not r["ok"] and "不相容" in r["message"] and "learn_conflicts" in r["message"])
    py.write_text(py.read_text(encoding="utf-8").replace("def learn_conflicts_renamed(", "def learn_conflicts("), encoding="utf-8")
    mp = old / "scripts" / "media.py"
    mp.write_text(mp.read_text(encoding="utf-8").replace("def lexicon_hash(", "def lexicon_hash_renamed("), encoding="utf-8")
    r = K.check(skill=str(old))
    rec("相容檢查：media.py 少了 lexicon_hash（修正計畫過期判斷）→ 不相容", not r["ok"] and "不相容" in r["message"] and "lexicon_hash" in r["message"], r["message"])
    res = K.check(skill=str(skill))      # 回到正式的 skill（_CORE 指向它）
    core = res["core"]
    rec("相容檢查：沒有在 skill 目錄留下 __pycache__", not list(skill.rglob("__pycache__")) and not list(old.rglob("__pycache__")))

    # ---- 工作資料夾
    w = tmp / "w"
    shutil.copytree(fix, w)
    rec("找工作資料夾：資料夾本身", K.resolve_folder(str(w)) == w.resolve())
    rec("找工作資料夾：子資料夾 text/（上一層有 .tts-polyphone）", K.resolve_folder(str(w / "text")) == w.resolve())
    rec("找工作資料夾：稿件檔本身", K.resolve_folder(str(w / "text" / "p10.txt")) == w.resolve())
    rec("找工作資料夾：.tts-polyphone/", K.resolve_folder(str(w / ".tts-polyphone")) == w.resolve())
    ro = tmp / "readings-only"
    ro.mkdir()
    shutil.copyfile(w / "text" / "p10.txt", ro / "p10.txt")
    shutil.copyfile(w / "text" / "p10.readings.tsv", ro / "p10.readings.tsv")
    rec("找工作資料夾：只有 AI 標註檔（沒有 verify）也可以", K.resolve_folder(str(ro)) == ro.resolve())
    (tmp / "plain").mkdir()
    (tmp / "plain" / "a.txt").write_text("沒有校對結果", encoding="utf-8")
    rec("找工作資料夾：只有稿件、沒有校對結果 → 不是", K.resolve_folder(str(tmp / "plain")) is None)
    s = K.scan(w)
    rec("掃描：稿件、音檔、字幕、標註檔、verify、detect、快取", [x["txt"].name for x in s["scripts"]] == ["p05.txt", "p10.txt"]
        and all(x["audio"] and x["subs"] for x in s["scripts"]) and s["scripts"][1]["readings"] and s["verify"] and s["detect"] and s["cache"])

    # ---- 小工具
    md = "## 試聽清單（2 處）\n\n| 位置 | 前後文 |\n|---|---|\n| 12 | 有 \\| 直線 |\n| 30 | 一般 |\n\n## 下一節\n| x |\n|---|\n| y |\n"
    rows = K.md_rows(md, "## 試聽清單")
    rec("讀 skill 的 markdown 表格（含跳脫的 |）", rows == [["12", "有 | 直線"], ["30", "一般"]], rows)
    text = (w / "text" / "p10.txt").read_text(encoding="utf-8")
    spans = K.cue_spans(w / "out" / "p10.srt", text)
    rec("字幕條目對到原文位置（全部條目）", len(spans) == 13 and spans[0][0] == 0 and spans[-1][1] <= len(text), len(spans))
    for raw in ("複", " Exp", "a.b(", "x y"):
        ctx = "後=" + K.ctx_escape(raw)
        before, after = core.parse_ctx(ctx, "test")
        ok = after is not None and after.match(raw + "尾", 0) is not None and " " not in ctx
        if not ok:
            break
    rec("上下文條件的跳脫：skill 解析得了、比對得到原字串（空白寫成 \\x20）", ok, ctx)

    # ---- 影片＋字幕（1.1.0）
    if a.media_fixture:
        mf = Path(a.media_fixture).resolve()
        fmts = ("srt", "vtt", "ass", "ssa", "sbv", "lrc")
        base_text, spans_by = None, {}
        for ext in fmts:
            doc = core.sub_load(str(mf / ("fx-base." + ext)))
            t = "".join(c.text for c in doc.cues)
            base_text = base_text or t
            spans_by[ext] = K.cue_spans(mf / ("fx-base." + ext), base_text, core)
        st0 = [x[2] for x in spans_by["srt"]]
        rec("字幕格式層（skill 的 sub_load）：6 種格式都對到原文、條數與開始時間相同（ASS／SSA／LRC 精度百分之一秒，差 ≤ 10 ms）",
            all(len(v) == len(st0) > 0 and all(abs(x[2] - y) <= 0.0101 for x, y in zip(v, st0)) for v in spans_by.values()),
            {k: len(v) for k, v in spans_by.items()})
        mv = tmp / "media6"
        mv.mkdir()
        for ext in fmts:
            shutil.copyfile(mf / "fx-base.mp4", mv / ("第1課-%s.mp4" % ext))
            shutil.copyfile(mf / ("fx-base." + ext), mv / ("第1課-%s.%s" % (ext, ext)))
        rec("找工作資料夾：只有影片＋字幕（6 種副檔名）的資料夾可以開", K.resolve_folder(str(mv)) == mv.resolve())
        rec("找工作資料夾：對影片檔本身按右鍵 → 開它所在的資料夾", K.resolve_folder(str(mv / "第1課-srt.mp4")) == mv.resolve())
        sm_ = K.scan_media(mv, core)
        rec("掃描：6 支都列為「要先匯入」（還沒有 manifest）", sorted(p["stem"] for p in sm_["pending"]) == sorted("第1課-%s" % e for e in fmts)
            and not sm_["items"] and all(p["why"] == "還沒匯入" for p in sm_["pending"]), [p["stem"] for p in sm_["pending"]])
        nv = tmp / "video-only"
        nv.mkdir()
        shutil.copyfile(mf / "fx-base.mp4", nv / "a.mp4")
        rec("找工作資料夾：只有影片、沒有同名字幕 → 不是", K.resolve_folder(str(nv)) is None)
        shutil.copyfile(mf / "fx-base.srt", nv / "a.srt")
        shutil.copyfile(mf / "fx-base.vtt", nv / "a.vtt")
        sm2 = K.scan_media(nv, core)
        rec("掃描：同一支影片有兩個同名字幕 → 不猜、寫進問題", not sm2["pending"] and sm2["problems"] and "多個同名字幕" in sm2["problems"][0], sm2["problems"])
        mx = tmp / "mixed"
        mx.mkdir()
        for n in ("p05.txt", "p05.readings.tsv"):
            if (w / "text" / n).is_file():
                shutil.copyfile(w / "text" / n, mx / n)
        shutil.copyfile(w / "text" / "p10.readings.tsv", mx / "p10.readings.tsv")
        shutil.copyfile(w / "text" / "p10.txt", mx / "p10.txt")
        shutil.copyfile(w / "out" / "p10.mp3", mx / "p10.mp3")
        shutil.copyfile(w / "out" / "p10.srt", mx / "p10.srt")
        sm3 = scan_m = K.scan(mx, core)
        rec("掃描：1.0.0 工作資料夾裡稿件自己的合成音檔（同名 mp3＋srt）不會被當成要匯入的影片", not scan_m["media"]["pending"]
            and any(x["stem"] == "p10" and x["audio"] for x in sm3["scripts"]))

    # ---- g2pW 模型（1.1.1）：必要檔、找模型的順序、顯示的位置、設定檔、能不能下載
    def fake_model(d, files=K.MODEL_FILES):
        d.mkdir(parents=True, exist_ok=True)
        for f in files:
            (d / f).write_text("x", encoding="utf-8")
        return d
    mroot = tmp / "models"
    full, half = fake_model(mroot / "full"), fake_model(mroot / "half", K.MODEL_FILES[1:])
    rec("模型必要檔：skill 的 model_missing（5 檔）與工具的備用清單相同", list(core.G2PW_MODEL_FILES) == list(K.MODEL_FILES)
        and K.model_missing(full, core) == [] and K.model_missing(half, core) == ["version"] and K.model_missing(mroot / "none", core) == list(K.MODEL_FILES))
    th = tmp / "toolhome"
    th.mkdir()
    (th / "config.json").write_text(json.dumps({"skill": str(skill), "python": "py", "idle_seconds": 120}), encoding="utf-8")
    fo = tmp / "folder-m"
    legacy = fake_model(fo / ".tts-polyphone" / "models" / "G2PWModel")
    dflt = fake_model(Path(core.model_default()))
    envm = fake_model(mroot / "env")
    cfgm = fake_model(mroot / "cfg")
    K.set_tool_config(th, "g2pw_model", str(cfgm))
    cfg = json.loads((th / "config.json").read_text(encoding="utf-8"))
    rec("設定檔：寫 g2pw_model 時其他鍵（skill、python、idle_seconds）照舊", cfg == {"skill": str(skill), "python": "py", "idle_seconds": 120, "g2pw_model": str(cfgm)}, cfg)
    os.environ["TTS_POLYPHONE_G2PW_MODEL"] = str(envm)
    seq = [K.model_state(th, fo, core)["source"]]
    K.set_tool_config(th, "g2pw_model", "")
    seq.append(K.model_state(th, fo, core)["source"])
    os.environ.pop("TTS_POLYPHONE_G2PW_MODEL")
    seq.append(K.model_state(th, fo, core)["source"])
    shutil.rmtree(legacy)
    st_d = K.model_state(th, fo, core)
    seq.append(st_d["source"])
    rec("找模型的順序：工具設定 → 環境變數 → 資料夾的 .tts-polyphone/models/G2PWModel → skill 的預設位置", seq[0].startswith("工具設定") and seq[1].startswith("環境變數")
        and seq[2].startswith("這個資料夾") and seq[3].startswith("tts-polyphone 的預設位置") and st_d["dir"] == Path(core.model_default()), " → ".join(seq))
    K.set_tool_config(th, "g2pw_model", str(half))
    st_h = K.model_state(th, fo, core)
    rec("工具設定指到不完整的資料夾：不當成有（改用下一個完整的），並寫一句提醒", st_h["source"].startswith("tts-polyphone 的預設位置") and st_h["notes"]
        and "不完整" in st_h["notes"][0] and "version" in st_h["notes"][0], st_h["notes"])
    shutil.rmtree(dflt)
    st_n = K.model_state(th, fo, core)
    rec("都沒有完整的模型 → ok False（畫面提醒＋下載按鈕）", not st_n["ok"] and K.g2pw_model(th, fo, core) is None)
    K.set_tool_config(th, "g2pw_model", "")
    lab_h = K.path_label(Path.home() / "x" / "G2PWModel")
    lab_o = K.path_label(Path(Path.home().anchor) / "zz-elsewhere" / "a" / "b" / "G2PWModel") if Path.home().anchor else "…/a/b/G2PWModel"
    rec("畫面上的位置：家目錄底下寫 ~/…、其他只留最後三層（不顯示本機完整路徑）", lab_h == "~/x/G2PWModel" and lab_o == "…/a/b/G2PWModel", (lab_h, lab_o))
    rec("能不能從這裡下載：skill %s 有 model download → 可以" % sv, K.model_can_download(core, sv)["ok"])
    if a.skill_110:
        c110 = K.load_module(Path(a.skill_110).resolve())
        r110 = K.model_can_download(c110, K.skill_version(Path(a.skill_110)))
        rec("skill 1.1.0 → 下載按鈕灰掉、原因寫「要先把 skill 更新到 1.1.1」；必要檔改用工具自己的清單", not r110["ok"] and "1.1.1" in r110["why"]
            and K.model_missing(full, c110) == [] and K.model_missing(half, c110) == ["version"], r110["why"])
        K.check(skill=str(skill))
    rec("缺模型的提醒：寫兩個按鈕、不含網址", "下載 g2pW 模型" in K.MODEL_HINT and "指定現有模型資料夾" in K.MODEL_HINT and "http" not in K.MODEL_HINT)
    os.environ["TTSPROOF_PICK_FOLDER"] = str(full)
    p1 = K.pick_folder("t")
    os.environ["TTSPROOF_PICK_FOLDER"] = ""
    p2 = K.pick_folder("t")
    os.environ.pop("TTSPROOF_PICK_FOLDER")
    rec("選資料夾（測試替身）：選了 → ok＋路徑；取消 → cancel", p1 == ("ok", str(full)) and p2 == ("cancel", None), (p1, p2))

    # ---- 預設的詞表列
    ws = K.Workspace(core, skill, w, tmp / "state")
    b = ws.build("common")
    items = {x["id"]: x for x in b["items"]}
    r1 = ws.learn_row(items["p10@102"], {"reading": "ㄒㄧㄥˊ", "repl": "形"}, "edge-tts:zh-TW-HsiaoChenNeural")
    rec("預設列：詞表已涵蓋（一行）→ 同一個詞與上下文、整詞讀音只換這一字、替換字放進詞裡", r1["src"] == "一行" and r1["reading"] == "ㄧ ㄒㄧㄥˊ"
        and r1["dst"] == "一形" and r1["ctx"] == items["p10@102"]["lexicon"]["ctx"], r1)
    r2 = ws.learn_row(items["p10@408"], {"reading": "ㄔㄨㄥˊ", "repl": "崇"}, "edge-tts:zh-TW-HsiaoChenNeural")
    rec("預設列：沒有涵蓋 → 單字＋後一字的上下文", (r2["src"], r2["ctx"], r2["reading"], r2["dst"]) == ("重", "後=複", "ㄔㄨㄥˊ", "崇"), r2)
    pl = ws.plan([r1, r2, dict(r2, reading="ㄅ ㄆ")], "common")
    rec("匯入預覽用 skill 的檢查：一行 與固定詞表衝突、重 可寫、讀音音節數不對 → 錯誤", pl[0]["conflicts"] and not pl[1]["error"]
        and not pl[1]["conflicts"] and pl[2]["error"], [x["error"] for x in pl])
    rec("匯入預覽不寫入（累積詞表不存在）", not (tmp / "shared" / "lexicon-learned.tsv").exists())
    t1 = ws.synth_text(items["p10@408"], "ㄔㄨㄥˊ", "崇")
    t2 = ws.synth_text(items["p10@102"], "ㄒㄧㄥˊ", "形")
    rec("單句重合成的文字：目前送出的句子（已套詞表）只換這一個字", t1 == "它刻意不崇複 CI 已經做的事。" and "再給一形規模統計" in t2 and "杭" not in t2.split("一形")[1][:2], t2[:40])
    # ---- 1.2.1：參考音合成失敗 → 清單標「參考音合成失敗」（不當判讀結果）；單句重合成走 skill 的配速層
    wf = tmp / "w-synthfail"
    shutil.copytree(fix, wf)
    vp = next(wf.rglob("verify.tsv"))
    lines = vp.read_text(encoding="utf-8").split("\n")
    head = lines[0].split("\t")
    ti, pi, gi = head.index("tier"), head.index("page"), head.index("page_pos")
    for k, ln in enumerate(lines[1:], 1):
        c = ln.split("\t")
        if len(c) == len(head) and (c[pi], c[gi]) == ("p10", "408"):
            c[ti], c[head.index("pred")] = "fail", "-"
            lines[k] = "\t".join(c)
    vp.write_text("\n".join(lines), encoding="utf-8", newline="")
    itf = {x["id"]: x for x in K.Workspace(core, skill, wf, tmp / "state-sf").build("common")["items"]}
    sf = itf.get("p10@408") or {}
    rec("1.2.1：參考音合成失敗的地方 → 種類「參考音合成失敗」、原因寫「沒有自動判讀，請試聽」（不當成唸錯或無法確定）",
        sf.get("kinds") == ["synth-fail"] and K.KIND_LABEL["synth-fail"] == "參考音合成失敗" and "沒有自動判讀" in " ".join(sf.get("why", [])),
        (sf.get("kinds"), sf.get("why")))
    css = (APP / "static" / "app.css").read_text(encoding="utf-8")
    rec("1.2.1：「參考音合成失敗」的標籤有自己的樣式", ".chip.k-synth-fail" in css)
    if getattr(core, "edge_cli_run", None):
        cnt, fake = tmp / "edge-n.txt", tmp / "fake_edge_cli.py"
        fake.write_text("import os, sys\np = %r\nn = int(open(p).read()) if os.path.exists(p) else 0\nopen(p, 'w').write(str(n + 1))\n"
                        "out = sys.argv[sys.argv.index('--write-media') + 1]\n"
                        "if n < 1:\n    sys.stderr.write('NoAudioReceived: No audio was received.\\n'); sys.exit(1)\n"
                        "open(out, 'wb').write(b'ID3x')\n" % str(cnt), encoding="utf-8")
        old_cmd, old_core, old_pace = K.edge_cmd, K._CORE, core.PACE
        K.edge_cmd, K._CORE = (lambda: [sys.executable, "-I", "-B", str(fake)]), core
        core.PACE = core.EdgePace(1, 0.0, 3)
        try:
            ok1, msg1 = K.synth_edge("單句重合成的測試。", "zh-TW-HsiaoChenNeural", "+0%", tmp / "syn" / "a.mp3")
            pace = core.PACE
        finally:
            K.edge_cmd, K._CORE, core.PACE = old_cmd, old_core, old_pace
        rec("1.2.1：單句重合成走 skill 的配速層（第一次沒有音訊 → 放慢後重試成功；送了 2 次）",
            ok1 and (tmp / "syn" / "a.mp3").is_file() and pace.sent == 2 and pace.req_fail == 1 and not (tmp / "syn" / "a.txt").exists(), (ok1, msg1))
    az = ws.azure_readings(items["p10@102"], "ㄒㄧㄥˊ")
    ac = K.azure_can(core, sv)
    rec("Azure（1.2.0）：skill %s 有 azure 模組 → 設定與 C 可用" % sv, ac["ok"] and K.azure_mod(core) is not None)
    x = K.azure_ssml(core, "看<行>號 & 一", [(3, "行", "ㄏㄤˊ")], "zh-TW-YunJheNeural")
    rec("Azure 單句 SSML：這個字包 sapi phoneme（用 skill 的注音轉換）、其他字跳脫", '<phoneme alphabet="sapi" ph="ㄏㄤˊ">行</phoneme>' in x
        and "&lt;" in x and "&amp;" in x and 'name="zh-TW-YunJheNeural"' in x, x[-120:])
    st0 = K.azure_status(skill, core)
    rec("Azure 狀態（skill 1.2.0）：沒有金鑰 → 未設定；不解密、不含路徑以外的祕密", st0["available"] is False and st0["how"] == "未設定", st0["how"])
    if a.skill_111:
        c111 = K.load_module(Path(a.skill_111).resolve())
        a111 = K.azure_can(c111, K.skill_version(Path(a.skill_111)))
        rec("skill 1.1.1 → Azure 設定與 C 灰掉、原因寫「要先把 tts-polyphone skill 更新到 1.2.0」", not a111["ok"] and "1.2.0" in a111["why"] and K.azure_mod(c111) is None, a111["why"])
        K.check(skill=str(skill))
    rec("Azure 的逐處讀音：這個位置用選定的讀音、句子裡其他詞表命中照舊", (items["p10@102"]["k"], "行", "ㄒㄧㄥˊ") in az
        and any(c == "一" and rd == "ㄧ" for _, c, rd in az), az[:3])

    # ---- 安裝包靜態檢查
    files = [p for p in VER.rglob("*") if p.is_file() and "tests" not in p.relative_to(VER).parts and "__pycache__" not in p.parts
             and p.name != ".gitattributes"]   # .gitattributes 是 repo 的設定，不進安裝包
    names = sorted(str(p.relative_to(VER)).replace("\\", "/") for p in files)
    want = ["LICENSE", "README.md", "install.cmd", "install.command", "install.ps1", "install.sh", "payload/app/static/app.css",
            "payload/app/static/app.html", "payload/app/static/app.js", "payload/app/ttsproof_launcher.py", "payload/app/ttsproof_server.py",
            "payload/app/ttsproof_skill.py", "uninstall.cmd", "uninstall.command", "uninstall.ps1", "uninstall.sh"]
    rec("安裝包內容固定（16 檔，沒有清單以外的檔）", names == want, sorted(set(names) ^ set(want)))
    vers = {"ttsproof_skill.py": re.search(r'^TOOL_VERSION = "([^"]+)"', (APP / "ttsproof_skill.py").read_text(encoding="utf-8"), re.M),
            "install.ps1": re.search(r'^\$Version\s*=\s*"([^"]+)"', (VER / "install.ps1").read_text(encoding="utf-8-sig"), re.M),
            "install.sh": re.search(r'^VERSION="([^"]+)"', (VER / "install.sh").read_text(encoding="utf-8"), re.M),
            "README.md": re.search(r"^>\s*版本\s*([0-9][^\s｜|]*)", (VER / "README.md").read_text(encoding="utf-8"), re.M)}
    vv = {k: (m.group(1) if m else None) for k, m in vers.items()}
    dirv = VER.name.rsplit("-v", 1)[-1]
    rec("版號一致（程式、兩個安裝程式、README、目錄名）", set(vv.values()) == {dirv}, vv)
    bad = []
    for p in files:
        b_ = p.read_bytes()
        n = p.name
        if n.endswith(".cmd") and (b"\r\n" not in b_ or b_.replace(b"\r\n", b"").count(b"\n") or any(c > 127 for c in b_)):
            bad.append(n + "：要 CRLF、只有 ASCII")
        if n.endswith(".ps1") and not b_.startswith(b"\xef\xbb\xbf"):
            bad.append(n + "：要 UTF-8 帶 BOM（Windows PowerShell 5.1）")
        if n.endswith((".sh", ".command", ".py", ".js", ".css", ".html", ".md")) and b"\r" in b_:
            bad.append(n + "：不能有 CR")
    rec("換行與編碼（.cmd CRLF＋ASCII、.ps1 帶 BOM、其他 LF）", not bad, bad)
    txt = "\n".join(p.read_text(encoding="utf-8-sig", errors="replace") for p in list(files) + [p for p in HERE.rglob("*") if p.is_file() and p.suffix in (".py", ".mjs", ".ps1", ".sh")])
    ids = re.findall(r"\b(?:T0\d{3}|D\d{3,4}|PLAN-\d+|BUG-\d+)\b", txt)
    paths = re.findall(r"(?<![A-Za-z\\])[A-Za-z]:[\\/](?!Program Files)[^\s\"'`)）]+|/Users/[A-Za-z0-9._-]+|\\Users\\[A-Za-z0-9._-]+", txt)
    rec("內部編號 0、本機路徑 0（安裝包與測試）", not ids and not paths, (ids[:3], paths[:3]))
    urls = set(re.findall(r"https?://[^\s\"'`<>)）]+", "\n".join(p.read_text(encoding="utf-8-sig", errors="replace") for p in files)))
    ext = sorted(u for u in urls if not re.match(r"https?://(127\.0\.0\.1|localhost)[:/]", u))
    rec("安裝包不含外部網址（只有本機 127.0.0.1／localhost）", not ext, ext)
    fails = [n for n, ok in RESULTS if not ok]
    print("RESULT: %d PASS / %d FAIL" % (len(RESULTS) - len(fails), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
