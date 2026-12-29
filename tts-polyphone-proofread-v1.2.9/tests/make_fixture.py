"""測試素材：用 tts-polyphone 端到端實跑的產物組一份「工作資料夾」（一段旁白），給讀音校正的測試用。

  python -X utf8 -I -B make_fixture.py --e2e <端到端目錄> --ai <AI 校對目錄> --out <輸出目錄> [--moe]

<端到端目錄>：text/（稿件）、out/（mp3＋srt）、wd/report/（detect.tsv、verify.tsv、verify-meta.json）、wd/cache/（verify 的參考音快取）
<AI 校對目錄>：p10.readings.tsv（review prepare 產生、AI 填好、review check 一致 25 處）

實跑的結果全部唸對、AI 標註全部一致，沒有「要確認的地方」，所以照下表改幾列（測試資料，寫在 fixture.json）：
- 標註檔 p10：位置 360「和」信心改 low；位置 397「應」改成 ㄧㄥˋ medium（與 g2pW 不同）；位置 102「行」改成 ㄒㄧㄥˊ medium（與詞表衝突）
- verify：p10 位置 408「重」改成 unsure；p05 位置 219「行」改成 clear 判為 ㄏㄤˊ（唸錯）
--moe：detect 改成「有教育部資料」並給 p10 位置 360「和」教育部讀音 ㄏㄢˋ（嚴格模式測試用的假資料）

重建 <端到端目錄> 與 <AI 校對目錄>（原本的端到端產物不在時；稿件自備，臨時套件照 tts-polyphone 的 references/workflow.md）：
  1. 稿件：自備兩份旁白稿件，命名為 p05.txt、p10.txt，放到 <端到端目錄>/text/（上表與 AI_EDIT／V_EDIT 的位置是原素材的位置，換了稿件要照新稿件改）。
  2. 合成：tts-polyphone 的 edge-tts 轉接（adapters/edge-tts/tts-edge.sh，聲音 zh-TW-HsiaoChenNeural、語速 +0%）對 text/ 合成，
     mp3＋srt 放 <端到端目錄>/out/（p05.mp3、p05.srt、p10.mp3、p10.srt）。
  3. detect：$UV python -X utf8 -I -B <skill>/scripts/polyphone.py --workdir <端到端目錄>/wd detect <端到端目錄>/text/ --moe none --model <g2pW 模型目錄>
     （輸出 <端到端目錄>/wd/report/detect.tsv）。
  4. verify：$UV python -X utf8 -I -B <skill>/scripts/polyphone.py --workdir <端到端目錄>/wd verify <端到端目錄>/wd/report/detect.tsv --full 行重長量
     （verify.tsv、verify-meta.json、參考音快取 wd/cache/）。
  5. 標註檔：polyphone.py review prepare <端到端目錄>/text/p10.txt 產生 p10.readings.tsv，放 <AI 校對目錄>；每列的「建議讀音」照詞表 → detect 的預期讀音
     → data/refs.tsv 的第一個讀音依序填、信心 high（機械式填，不必找 AI），再用 review check 確認通過。
  6. 再執行本腳本。重建的素材 verify 結果可能多幾處 unsure（edge-tts 的輸出會變），所以 test_server.py 只要求「包含」上表改出的 5 處。
"""
import argparse
import json
import shutil
from pathlib import Path

AI_EDIT = {360: ("ㄏㄜˊ", "low", "「Do 和 Expect」：連接詞（測試：信心改 low）"),
           397: ("ㄧㄥˋ", "medium", "「應該」（測試：故意與 g2pW 不同）"),
           102: ("ㄒㄧㄥˊ", "medium", "（測試：故意與詞表衝突）")}
V_EDIT = {("p10", "408"): {"tier": "unsure", "pred": "ㄓㄨㄥˋ", "best": "7.20", "other": "8.10", "dists": "ㄓㄨㄥˋ=7.20,ㄔㄨㄥˊ=8.10"},
          ("p05", "219"): {"tier": "clear", "pred": "ㄏㄤˊ", "best": "3.10", "other": "9.80", "dists": "ㄏㄤˊ=3.10,ㄒㄧㄥˊ=9.80"}}


def rewrite_tsv(src: Path, dst: Path, fn):
    lines = src.read_text(encoding="utf-8").splitlines()
    head, out = None, []
    for ln in lines:
        if ln.startswith("#") or not ln.strip():
            out.append(ln)
            continue
        f = ln.split("\t")
        if head is None:
            head = f
            out.append(ln)
            continue
        d = dict(zip(head, f))
        fn(d)
        out.append("\t".join(d.get(h, "") for h in head))
    dst.write_text("\n".join(out) + "\n", encoding="utf-8", newline="")
    return head


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--e2e", required=True)
    ap.add_argument("--ai", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--moe", action="store_true")
    a = ap.parse_args()
    e2e, ai, out = Path(a.e2e), Path(a.ai), Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    (out / "text").mkdir(parents=True)
    (out / "out").mkdir()
    rep = out / ".tts-polyphone" / "report"
    rep.mkdir(parents=True)
    for n in ("p05.txt", "p10.txt"):
        shutil.copyfile(e2e / "text" / n, out / "text" / n)
    for n in ("p05.mp3", "p05.srt", "p10.mp3", "p10.srt"):
        shutil.copyfile(e2e / "out" / n, out / "out" / n)

    def ai_fn(d):
        p = int(d["位置"])
        if p in AI_EDIT:
            d["建議讀音"], d["信心"], d["理由"] = AI_EDIT[p]
    rewrite_tsv(ai / "p10.readings.tsv", out / "text" / "p10.readings.tsv", ai_fn)

    def v_fn(d):
        e = V_EDIT.get((d["page"], d["page_pos"]))
        if e:
            d.update(e)
    rewrite_tsv(e2e / "wd" / "report" / "verify.tsv", rep / "verify.tsv", v_fn)

    def d_fn(d):
        if a.moe and d["page"] == "p10" and d["page_pos"] == "360":
            d["moe"], d["moe_word"], d["base"] = "ㄏㄢˋ", "和", "moe-dict"
    rewrite_tsv(e2e / "wd" / "report" / "detect.tsv", rep / "detect.tsv", d_fn)
    if a.moe:
        t = (rep / "detect.tsv").read_text(encoding="utf-8").replace("# detect-moe none", "# detect-moe test-index.json")
        (rep / "detect.tsv").write_text(t, encoding="utf-8", newline="")
    shutil.copytree(e2e / "wd" / "cache", out / ".tts-polyphone" / "cache")
    meta = json.loads((e2e / "wd" / "report" / "verify-meta.json").read_text(encoding="utf-8"))
    meta["cache"] = str((out / ".tts-polyphone" / "cache").resolve())
    meta["detect"] = str((rep / "detect.tsv").resolve())
    (rep / "verify-meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "fixture.json").write_text(json.dumps({"ai_edits": {str(k): v for k, v in AI_EDIT.items()},
                                                  "verify_edits": {"%s@%s" % k: v for k, v in V_EDIT.items()}, "moe": a.moe},
                                                 ensure_ascii=False, indent=1), encoding="utf-8")
    print("OK fixture %s" % out)


if __name__ == "__main__":
    main()
