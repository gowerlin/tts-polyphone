#!/usr/bin/env python3
"""tts-polyphone 1.2.3：media fix／media rate 的 --confirmed（讀音校正確認的讀音）測試。素材只用自製的（tests/azure 的 Azure 素材），
Azure 一律用本機假伺服器（tests/azure/fake_azure.py），不連 edge-tts（A 與預覽不合成；C 只用 Azure）。

  python -X utf8 -I -B TTS-Polyphone-Skill/tests/media/test_media_confirmed.py --skill <tts-polyphone-v1.2.3> --tmp <暫存> --fixture <Azure 素材>
      [--legacy-skill <tts-polyphone-v1.2.2>]   # 沒有 --confirmed 時 A 的輸出與 1.2.2 逐位元組相同

素材＝fx-base.mp4／.srt、fx-audio.m4a／.srt 與兩份 <檔名>.detect.tsv（同 test_azure.py --fixture）。C 要 uv 的 librosa。
檢查：A（edge-tts 替換稿、Azure SSML）、C（Azure；cue 與 segment）每一處確認的讀音都生效、一處只標一次；和詞表預設讀音相同的地方照舊；
略過的格式錯誤一律 exit 1 並寫原因；快取只重產有變的段；量測語速的樣本也照確認的結果；C 的自驗以確認的讀音為預期。
"""
import argparse, glob, json, os, re, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "azure"))
import test_azure as TA  # noqa: E402
from fake_azure import FakeAzure  # noqa: E402

rec = TA.rec
# 素材 fx-base 的位置：12 行（第一行，詞表 ㄏㄤˊ→杭）、39 重（很重要，詞表沒有）、51 會（詞表沒有）、54 長（長大，詞表 ㄓㄤˇ→掌）、79 行（百行，第 2 段）
C1 = [(54, "長", "ㄔㄤˊ", "常"), (39, "重", "ㄔㄨㄥˊ", "蟲"), (12, "行", "ㄏㄤˊ", "-"), (51, "會", "ㄏㄨㄟˇ", "-")]


def write_conf(path, rows, head="位置\t字\t讀音\t替換"):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 測試用的確認讀音\n" + head + "\n" + "".join("%s\t%s\t%s\t%s\n" % r for r in rows))
    return path


def ssml_chars(s):
    """SSML → (純文字, {位置: 讀音}, {位置: 被幾個 phoneme 涵蓋})"""
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    plain, rd, cov = [], {}, {}
    for m in re.finditer(r'<phoneme alphabet="sapi" ph="([^"]+)">([^<]*)</phoneme>|<[^>]+>|([^<]+)', s):
        if m.group(2) is not None:
            w, syl = m.group(2), m.group(1).split()
            for k, ch in enumerate(w):
                if len(syl) == len(w):
                    rd[len(plain)] = syl[k]
                cov[len(plain)] = cov.get(len(plain), 0) + 1
                plain.append(ch)
        elif m.group(3):
            plain.extend(m.group(3).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))
    return "".join(plain), rd, cov


def read_at(text, plain, rd, pos):
    """原文稿的第 pos 字在 SSML 的讀音（以前後各 3 字的上下文對到 SSML 的純文字）"""
    ctx = text[max(0, pos - 3):pos + 4]
    i = plain.find(ctx)
    return rd.get(i + (pos - max(0, pos - 3))) if i >= 0 else "（對不到）"


def plan_rows(p):
    lines = [ln.split("\t") for ln in open(p, encoding="utf-8").read().splitlines() if ln and not ln.startswith("#")]
    return [dict(zip(lines[0], x)) for x in lines[1:]]


def heads(p):
    return [ln for ln in open(p, encoding="utf-8").read().splitlines() if ln.startswith("#")]


def newest(d, ext):
    c = glob.glob(os.path.join(d, "*" + ext))
    return max(c, key=os.path.getmtime) if c else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--tmp", required=True)
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--legacy-skill", default="")
    ap.add_argument("--no-c", action="store_true", help="略過 C（不跑 uv）")
    a = ap.parse_args()
    skill, tmp = os.path.abspath(a.skill), os.path.abspath(a.tmp)
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    before = {os.path.relpath(p, skill): TA.sha(p) for p in glob.glob(os.path.join(skill, "**", "*"), recursive=True) if os.path.isfile(p)}
    py = os.path.join(skill, "scripts", "polyphone.py")
    srv = FakeAzure(TA.K1, {}).start()
    with TA.Env(tmp, "home", TTS_POLYPHONE_AZURE_ENDPOINT=srv.url, TTS_POLYPHONE_AZURE_BACKOFF="0.02") as E:
        dest = os.path.join(tmp, "work")
        TA.fixture_dir(os.path.abspath(a.fixture), dest, skill, E.home)
        mp4 = os.path.join(dest, "fx-base.mp4")
        md = os.path.join(dest, ".tts-polyphone", "media", "fx-base")
        fixed = os.path.join(dest, "fixed")
        text = open(os.path.join(md, "fx-base.txt"), encoding="utf-8").read()
        for p, ch, _, _ in C1:
            assert text[p] == ch, (p, text[p], ch)
        c1 = write_conf(os.path.join(tmp, "c1.tsv"), C1)

        def fix(*extra, py_=None):
            return TA.run([py, "media", "fix", mp4] + list(extra), py=py_)

        # ---- 沒有 --confirmed：和以前一樣（與 1.2.2 逐位元組相同）
        rc, out, _ = fix("--mode", "a", "--engine", "edge-tts", "--out", os.path.join(tmp, "a0e"))
        p0 = plan_rows(os.path.join(md, "fx-base.fix.tsv"))
        rc2, out2, _ = fix("--mode", "a", "--engine", "azure", "--out", os.path.join(tmp, "a0a"))
        bare = out + out2  # 暫存資料夾的名稱可能就含 confirmed：比對前先拿掉路徑
        for t_ in {tmp, os.path.normpath(tmp), tmp.replace("\\", "/")}:
            bare = bare.replace(t_, "<TMP>")
        rec("沒有 --confirmed：A（edge-tts、Azure）照常、計畫來源沒有 confirmed", rc == 0 and rc2 == 0 and "confirmed" not in bare
            and not any("confirmed" in r["source"] for r in p0), out.strip()[-100:])
        if a.legacy_skill:
            lpy = os.path.join(os.path.abspath(a.legacy_skill), "scripts", "polyphone.py")
            TA.run([lpy, "media", "fix", mp4, "--mode", "a", "--engine", "edge-tts", "--out", os.path.join(tmp, "l0e")])
            TA.run([lpy, "media", "fix", mp4, "--mode", "a", "--engine", "azure", "--out", os.path.join(tmp, "l0a")])
            same = []
            for x, y in (("a0e", "l0e"), ("a0a", "l0a")):
                for f in sorted(os.listdir(os.path.join(tmp, y))):
                    A_, B_ = os.path.join(tmp, x, f), os.path.join(tmp, y, f)
                    if f.endswith(".fix.tsv"):
                        strip = lambda p: [ln for ln in open(p, encoding="utf-8").read().splitlines() if not ln.startswith(("# created_at", "# tts-polyphone"))]  # noqa: E731
                        same.append(strip(A_) == strip(B_))
                    else:
                        same.append(os.path.isfile(A_) and TA.sha(A_) == TA.sha(B_))
            rec("不回歸：沒有 --confirmed 時 A 的替換稿、SSML、條目對照、句子表與 1.2.2 逐位元組相同（修正計畫只差產生時間與版號）", same and all(same), str(same))
        # ---- A：edge-tts 用確認時選的替換字；Azure 在那一處包確認的注音；一處只標一次
        rc, out, _ = fix("--mode", "a", "--engine", "edge-tts", "--confirmed", c1, "--out", os.path.join(tmp, "a1e"))
        tts = open(newest(os.path.join(tmp, "a1e"), ".tts.txt"), encoding="utf-8").read()
        rows = plan_rows(os.path.join(md, "fx-base.fix.tsv"))
        hd = heads(os.path.join(md, "fx-base.fix.tsv"))
        rec("A edge-tts：確認的替換字（長→常、重→蟲）；確認同詞表預設讀音的「行」照舊（杭）；沒選替換字的「會」照原字；長大的「大」照舊",
            rc == 0 and tts[54] == "常" and tts[55] == "大" and tts[39] == "蟲" and tts[12] == "杭" and tts[51] == "會" and len(tts) == len(text),
            "%s%s %s %s %s" % (tts[54], tts[55], tts[39], tts[12], tts[51]))
        r54 = [r for r in rows if int(r["pos"]) <= 54 < int(r["pos"]) + int(r["len"])]
        rec("修正計畫：來源 confirmed 3（同詞表預設讀音的 1 處不算）、檔頭記確認讀音檔；長大是同一列改一字（lexicon:…+confirmed、讀音 ㄔㄤˊ ㄉㄚˋ、替換 常大）",
            any("confirmed 3" in h for h in hd) and any(h.startswith("# confirmed:") for h in hd) and len(r54) == 1
            and r54[0]["source"].endswith("+confirmed") and r54[0]["reading"] == "ㄔㄤˊ ㄉㄚˋ" and r54[0]["dst"] == "常大",
            json.dumps([hd[-2:], r54], ensure_ascii=False)[:300])
        r12 = [r for r in rows if int(r["pos"]) <= 12 < int(r["pos"]) + int(r["len"])]
        o12 = [r for r in p0 if int(r["pos"]) <= 12 < int(r["pos"]) + int(r["len"])]
        rec("確認的讀音和詞表預設讀音相同（行 ㄏㄤˊ）→ 計畫那一列不變", r12 == o12, json.dumps(r12, ensure_ascii=False)[:160])
        pj = json.load(open(os.path.join(md, "fx-base.fix-preview.json"), encoding="utf-8")) if os.path.isfile(os.path.join(md, "fx-base.fix-preview.json")) else {}
        rc, out, _ = fix("--mode", "a", "--engine", "azure", "--confirmed", c1, "--out", os.path.join(tmp, "a1a"))
        ss = open(newest(os.path.join(tmp, "a1a"), ".ssml"), encoding="utf-8").read()
        plain, rd, cov = ssml_chars(ss)
        got = {p: read_at(text, plain, rd, p) for p in (54, 55, 39, 12, 51)}
        rec("A Azure：每一處包確認的注音（長 ㄔㄤˊ、大 ㄉㄚˋ、重 ㄔㄨㄥˊ、行 ㄏㄤˊ、會 ㄏㄨㄟˇ），每個字最多被一個 phoneme 涵蓋",
            rc == 0 and got == {54: "ㄔㄤˊ", 55: "ㄉㄚˋ", 39: "ㄔㄨㄥˊ", 12: "ㄏㄤˊ", 51: "ㄏㄨㄟˇ"} and max(cov.values()) == 1, json.dumps(got, ensure_ascii=False))
        # ---- 只有和詞表相同的確認 → 計畫與輸出都和沒有 --confirmed 一樣
        cs = write_conf(os.path.join(tmp, "same.tsv"), [(12, "行", "ㄏㄤˊ", "-")])
        rc, out, _ = fix("--mode", "a", "--engine", "edge-tts", "--confirmed", cs, "--out", os.path.join(tmp, "a2e"))
        rows2 = plan_rows(os.path.join(md, "fx-base.fix.tsv"))
        rec("只確認詞表預設讀音：計畫列與替換稿都和沒有 --confirmed 相同（confirmed 0）", rc == 0 and rows2 == p0
            and TA.sha(newest(os.path.join(tmp, "a2e"), ".tts.txt")) == TA.sha(newest(os.path.join(tmp, "a0e"), ".tts.txt")) and "confirmed 0" in out, out.strip()[-80:])
        # ---- 格式錯誤：exit 1、寫原因、沒有輸出
        bad = {"稿件改過": [(55, "長", "ㄔㄤˊ", "-")], "不是一個合法的注音音節": [(54, "長", "chang2", "-")], "替換要是一個漢字": [(54, "長", "ㄔㄤˊ", "常嘗")],
               "位置重複": [(54, "長", "ㄔㄤˊ", "-"), (54, "長", "ㄓㄤˇ", "-")]}
        okb = []
        for why, rws in bad.items():
            p = write_conf(os.path.join(tmp, "bad.tsv"), rws)
            rc, out, err = fix("--mode", "a", "--engine", "edge-tts", "--confirmed", p, "--out", os.path.join(tmp, "bad-out"))
            okb.append(rc != 0 and why in out + err and not os.path.isdir(os.path.join(tmp, "bad-out")))
        p = write_conf(os.path.join(tmp, "bad.tsv"), [(54, "長", "ㄔㄤˊ", "-")], head="pos\tchar\treading")
        rc, out, err = fix("--mode", "a", "--engine", "edge-tts", "--confirmed", p, "--out", os.path.join(tmp, "bad-out"))
        okb.append(rc != 0 and "表頭少了欄" in out + err)
        rec("確認讀音檔格式錯（字對不上、注音不對、替換不是一個字、位置重複、表頭不對）→ exit 不是 0、寫原因、沒有輸出", all(okb), str(okb))
        # ---- 量測語速（預覽）：樣本送的是套了確認讀音的替換稿
        rc, out, _ = TA.run([py, "media", "rate", mp4, "--engine", "edge-tts", "--dry-run", "--confirmed", c1])
        rp = json.load(open(os.path.join(md, "fx-base.rate-plan.json"), encoding="utf-8"))
        sends = [x["send"] for x in rp.get("samples", [])]
        rec("media rate --confirmed（預覽）：每組樣本的文字都是套了確認讀音的替換稿的一段", rc == 0 and sends and all(x in tts for x in sends),
            "%d 組" % len(sends))
        # ---- C 的預覽（edge-tts，不連網）：送出的是同一份替換稿
        rc, out, _ = fix("--mode", "c", "--engine", "edge-tts", "--dry-run", "--confirmed", c1)
        pj = json.load(open(os.path.join(md, "fx-base.fix-preview.json"), encoding="utf-8"))
        pmd = open(os.path.join(md, "fx-base.fix-preview.md"), encoding="utf-8").read()
        rec("C edge-tts 預覽：fix-preview.json 與 .md 寫確認的讀音（共 4、套用 3、照舊 1）",
            rc == 0 and pj.get("confirmed") == {"total": 4, "applied": 3, "same": 1} and "共 4 處，套用 3 處" in pmd, json.dumps(pj.get("confirmed"), ensure_ascii=False))
        if not a.no_c:
            TA.run([py, "azure", "set", "--stdin-json"], stdin=json.dumps({"key": TA.K1, "region": "eastasia"}).encode())
            # ---- C Azure（cue）：送出的段 SSML 有確認的注音；自驗以確認的讀音為預期（exit 0）
            n0 = len(srv.synth_requests())
            rc, out, err = fix("--mode", "c", "--engine", "azure", "--rate=+0%", "--confirmed", c1, py_=TA.UV)
            rq = [e for e in srv.synth_requests()[n0:] if e["result"] == 200]
            segs = []
            for e in rq:
                pl, r_, cv = ssml_chars(e.get("ssml", ""))
                if "慢慢長大" in pl and len(pl) > 30:
                    segs.append({p: read_at(text, pl, r_, p) for p in (54, 39, 12, 51)})
            rec("C Azure（cue）：送出的段 SSML 每一處都是確認的注音；完成 exit 0（自驗沒有把確認的讀音判成唸錯）", rc == 0 and segs
                and segs[0] == {54: "ㄔㄤˊ", 39: "ㄔㄨㄥˊ", 12: "ㄏㄤˊ", 51: "ㄏㄨㄟˇ"}, "exit %s %s %s" % (rc, segs[:1], (out + err).strip()[-200:]))
            vt = os.path.join(md, "fix", "report", "verify.tsv")
            vr = {r["page_pos"]: r for r in plan_rows(vt) if r["page"] == "fx-base"} if os.path.isfile(vt) else {}
            rec("C 的自驗：確認處的自驗列存在（applied＝1：成品有套用）", all(vr.get(str(p), {}).get("applied") == "1" for p in (54, 39)), json.dumps({p: vr.get(str(p), {}).get("pred") for p in ("54", "39")}, ensure_ascii=False))
            # ---- 快取：只改第 2 段的一處確認 → 預覽寫第 1 段在快取、執行只重送第 2 段
            c2 = write_conf(os.path.join(tmp, "c2.tsv"), C1 + [(79, "行", "ㄒㄧㄥˊ", "形")])
            rc, out, _ = fix("--mode", "c", "--engine", "azure", "--rate=+0%", "--dry-run", "--confirmed", c2)
            az = (json.load(open(os.path.join(md, "fx-base.fix-preview.json"), encoding="utf-8")).get("azure") or {})
            rec("快取：只改第 2 段的一處 → 預覽 2 段裡 1 段在快取", rc == 0 and az.get("segments") == 2 and az.get("cached_segments") == 1,
                json.dumps({k: az.get(k) for k in ("segments", "cached_segments")}))
            n1 = len(srv.synth_requests())
            rc, out, err = fix("--mode", "c", "--engine", "azure", "--rate=+0%", "--confirmed", c2, py_=TA.UV)
            rq2 = [e for e in srv.synth_requests()[n1:] if e["result"] == 200]
            seg1 = [e for e in rq2 if "慢慢長大" in ssml_chars(e.get("ssml", ""))[0] and len(ssml_chars(e.get("ssml", ""))[0]) > 40 and "百行" in ssml_chars(e.get("ssml", ""))[0]]
            seg2 = [e for e in rq2 if "百行" in ssml_chars(e.get("ssml", ""))[0] and len(ssml_chars(e.get("ssml", ""))[0]) > 30]
            r79 = [read_at(text, *ssml_chars(e["ssml"])[:2], 79) for e in seg2[:1]]
            first = [e for e in rq2 if "慢慢長大" in ssml_chars(e.get("ssml", ""))[0] and "很重要" in ssml_chars(e.get("ssml", ""))[0] and "打開設定檔" in ssml_chars(e.get("ssml", ""))[0]]
            rec("快取：執行只重送第 2 段（含 行 ㄒㄧㄥˊ），第 1 段沒有再送", rc == 0 and seg2 and r79 == ["ㄒㄧㄥˊ"] and not first and not seg1, "exit %s；第 2 段 %s" % (rc, r79))
            # ---- C Azure（segment）
            rc, out, err = fix("--mode", "c", "--engine", "azure", "--align", "segment", "--confirmed", c2, py_=TA.UV)
            ss = open(newest(fixed, ".ssml"), encoding="utf-8").read()
            pl, r_, cv = ssml_chars(ss)
            got = {p: read_at(text, pl, r_, p) for p in (54, 39, 12, 51, 79)}
            rec("C Azure（segment）：完成；SSML 每一處都是確認的注音", rc in (0, 1) and got == {54: "ㄔㄤˊ", 39: "ㄔㄨㄥˊ", 12: "ㄏㄤˊ", 51: "ㄏㄨㄟˇ", 79: "ㄒㄧㄥˊ"},
                "exit %s %s" % (rc, json.dumps(got, ensure_ascii=False)))
    srv.stop()
    after = {os.path.relpath(p, skill): TA.sha(p) for p in glob.glob(os.path.join(skill, "**", "*"), recursive=True) if os.path.isfile(p)}
    rec("skill 目錄 byte 不變、沒有留下 __pycache__", after == before)
    fails = [n for n, ok in TA.RESULTS if not ok]
    print("RESULT: %d PASS / %d FAIL" % (len(TA.RESULTS) - len(fails), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
