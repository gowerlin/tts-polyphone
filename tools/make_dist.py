#!/usr/bin/env python3
"""tts-polyphone 的發行檔打包：skill zip 與附屬工具「讀音校正」的安裝包，一次產出。

用法（在 repo 任意位置執行皆可）：

    python -X utf8 -I -B TTS-Polyphone-Skill/tools/make_dist.py                 # 兩個都打包（各取版號最高的版本目錄）
    python -X utf8 -I -B .../tools/make_dist.py --only skill                    # 只打包 skill（--only tool：只打包工具）
    python -X utf8 -I -B .../tools/make_dist.py --skill-dir tts-polyphone-v1.0.0 --tool-dir tts-polyphone-proofread-v1.0.0
    python -X utf8 -I -B .../tools/make_dist.py --out-dir <資料夾>              # 輸出位置（預設：TTS-Polyphone-Skill/）
    python -X utf8 -I -B .../tools/make_dist.py --root <資料夾>                 # 換一個根目錄（例：複製出去的暫存複本）

產出（zip 與 .sha256 不進版控，根目錄 .gitignore 已排除）：

- skill：`tts-polyphone-v<版號>.zip`，根目錄 `tts-polyphone/`（解開後就是 skill 目錄）；內容是版本目錄的固定清單
  （不含 `tests/`、`__pycache__`；`TTS-Polyphone-Skill/README.md` 不在版本目錄裡，也不進 zip）。
- 工具：`tts-polyphone-proofread-v<版號>-installer.zip`，根目錄 `tts-polyphone-proofread-v<版號>/`；內容固定 16 檔（1.0.0～1.2.9 相同）
  （不含 `tests/`、`.gitattributes`、`__pycache__`）。
- 兩個 zip 各有 `<zip 檔名>.sha256`（`<hex>  <檔名>`）。

打包前檢查（任何一項不符就報錯停止、exit 2，兩個 zip 都不產生）：

1. 版號一致
   - skill：`SKILL.md` 的 `tts-polyphone-version` 註解、frontmatter `name: tts-polyphone`、版本目錄名稱
   - 工具：`payload/app/ttsproof_skill.py` 的 `TOOL_VERSION`、`install.ps1` 的 `$Version`、`install.sh` 的 `VERSION`、
     README 標題下的「版本 X」、版本目錄名稱
2. 檔案清單與預期相同：必要檔都有、沒有清單以外的檔（版本目錄裡多了檔案也算不符）。在 git 工作目錄裡另外確認每個檔都已 git add。
3. 換行與編碼：`.cmd` 全部 CRLF 而且只有 ASCII（cmd.exe 的限制；取工作目錄的檔，不從 git 物件取）；`.ps1` UTF-8 帶 BOM
   （Windows PowerShell 5.1 才讀得懂中文）；其他檔沒有 CR、是 UTF-8。
4. 權限：`.sh`／`.command` 與清單標明的可執行檔在 zip 內是 755，其餘 644；在 git 工作目錄裡，git 記成 755 的檔一定要在 755 名單裡。
5. 工具安裝包只允許本機網址（`http://127.0.0.1`／`http://localhost`）；skill 本來就要寫 Azure 等服務網址，不檢查。

產出後再把 zip 打開核對一次：根目錄名、檔數、每個檔與版本目錄逐 byte 相同、權限。

只用 Python 標準函式庫；Windows／macOS／Linux 皆可執行；`git` 指令可有可無（沒有 git 或不在 git 工作目錄時略過第 2 點的 git add
檢查與第 4 點的 git 權限比對，並印出提示）。

新版本：版號一律從版本目錄讀；版本目錄的檔案增減時，改下方的檔案清單（清單就是「預期的內容」）。清單依版號挑：
skill 1.0.0 是 28 檔（SKILL_FILES_100），1.1.0 起 30 檔（SKILL_FILES，多 `scripts/media.py`、`references/existing-media.md`；1.1.1 的 `model` 子指令在 `scripts/polyphone.py` 裡，檔案清單同 1.1.0），
1.2.0 起 32 檔（SKILL_FILES_120，多 `scripts/azure_tts.py`、`LICENSE`；1.2.1 的配速層、1.2.2 的每條字幕起點不動與語速量測、1.2.3 的 `--confirmed`、1.2.4 的切片與尾字檢查、1.2.5 的 Azure 句中切點與併片退路、1.2.6 的 `moe download`／`moe status`、1.2.7 的句中逗號、尾字檢查與 Azure 字界估計、1.2.8 的沒有漢字的條目與條目起點在 `scripts/polyphone.py`／`media.py` 裡，檔案清單同 1.2.0），所以 `--skill-dir tts-polyphone-v1.0.0` 照樣能重產 1.0.0 的 zip。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # TTS-Polyphone-Skill/
EXCLUDED_PARTS = {"tests", "__pycache__"}
EXEC_SUFFIXES = (".sh", ".command")
BOM = b"\xef\xbb\xbf"

# skill 版本目錄的內容：1.0.0（28 檔）
SKILL_FILES_100 = (
    "SKILL.md",
    "references/workflow.md", "references/lexicon-format.md", "references/ai-review.md", "references/verify-method.md",
    "references/detect-data.md",
    "references/engines/edge-tts.md", "references/engines/azure.md", "references/engines/piper.md", "references/engines/other.md",
    "scripts/polyphone.py", "scripts/set-azure-key.ps1", "scripts/set-azure-key.sh",
    "scripts/azure-key-store.ps1", "scripts/azure-key-store.sh",
    "adapters/edge-tts/tts-edge.sh", "adapters/edge-tts/speed-check.py",
    "adapters/azure/tts-azure.ps1", "adapters/azure/tts-azure.sh", "adapters/azure/check-azure.ps1",
    "adapters/azure/examples/walkthrough.txt", "adapters/azure/examples/walkthrough.ssml",
    "adapters/azure/examples/walkthrough-prosody.ssml", "adapters/azure/examples/lexicon-starter.pls",
    "data/lexicon-starter.tsv", "data/policy-starter.tsv", "data/refs.tsv", "data/risk-chars.txt",
)
# 1.1.0 起（30 檔）：只有現成影片＋字幕時的 media 子指令與說明（1.1.1 相同）
SKILL_FILES = SKILL_FILES_100 + ("scripts/media.py", "references/existing-media.md")
# 1.2.0 起（32 檔；1.2.1～1.2.8 相同）：Azure 的金鑰儲存、連線檢查、REST 合成（scripts/azure_tts.py）與授權（LICENSE，MIT）
SKILL_FILES_120 = SKILL_FILES + ("scripts/azure_tts.py", "LICENSE")
# 工具安裝包的內容（16 檔；1.0.0～1.2.9 相同；1.2.6 的診斷記錄、1.2.7 的背景工作推送、1.2.8 的教育部辭典、1.2.9 的沒有漢字的條目都寫在 ttsproof_server.py／ttsproof_skill.py／app.js 裡）
TOOL_FILES = (
    "README.md", "LICENSE",
    "install.cmd", "install.command", "install.ps1", "install.sh",
    "uninstall.cmd", "uninstall.command", "uninstall.ps1", "uninstall.sh",
    "payload/app/ttsproof_launcher.py", "payload/app/ttsproof_server.py", "payload/app/ttsproof_skill.py",
    "payload/app/static/app.html", "payload/app/static/app.js", "payload/app/static/app.css",
)

URL_RE = re.compile(r"https?://[^\s\"'`<>)）]+", re.I)
LOCAL_URL_RE = re.compile(r"^http://(127\.0\.0\.1|localhost)([:/]|$)", re.I)


class DistError(Exception):
    """打包前檢查失敗。"""


@dataclass
class Product:
    key: str                      # skill / tool
    label: str
    dir_prefix: str               # 版本目錄名稱前綴
    files: tuple
    extra_exec: tuple             # .sh／.command 以外也要 755 的檔
    ignore: tuple                 # 版本目錄裡不進 zip、也不算「清單以外」的檔
    check_urls: bool
    zip_root: callable
    zip_name: callable
    versions: list = field(default_factory=list)   # (相對路徑, regex, 說明)
    files_for: object = None      # 版號 → 預期的檔案清單（沒有就用 files）

    def expected(self, version: str) -> tuple:
        return tuple(self.files_for(version)) if self.files_for else self.files


SKILL = Product(
    key="skill", label="tts-polyphone skill", dir_prefix="tts-polyphone-v", files=SKILL_FILES,
    extra_exec=("scripts/polyphone.py", "adapters/edge-tts/speed-check.py"), ignore=(), check_urls=False,
    zip_root=lambda v: "tts-polyphone", zip_name=lambda v: f"tts-polyphone-v{v}.zip",
    files_for=lambda v: (SKILL_FILES_120 if _version_key(v) >= _version_key("1.2.0") else
                         SKILL_FILES if _version_key(v) >= _version_key("1.1.0") else SKILL_FILES_100),
    versions=[
        ("SKILL.md", re.compile(r"<!--\s*tts-polyphone-version:\s*([0-9][^\s]*)\s*-->"), "SKILL.md tts-polyphone-version"),
    ],
)
TOOL = Product(
    key="tool", label="讀音校正（tts-polyphone-proofread）", dir_prefix="tts-polyphone-proofread-v", files=TOOL_FILES,
    extra_exec=(), ignore=(".gitattributes",), check_urls=True,
    zip_root=lambda v: f"tts-polyphone-proofread-v{v}", zip_name=lambda v: f"tts-polyphone-proofread-v{v}-installer.zip",
    versions=[
        ("payload/app/ttsproof_skill.py", re.compile(r'^TOOL_VERSION\s*=\s*"([^"]+)"', re.M), "ttsproof_skill.py TOOL_VERSION"),
        ("install.ps1", re.compile(r'^\$Version\s*=\s*"([^"]+)"', re.M), "install.ps1 $Version"),
        ("install.sh", re.compile(r'^VERSION="([^"]+)"', re.M), "install.sh VERSION"),
        ("README.md", re.compile(r"^>\s*版本\s*([0-9][^\s｜|]*)", re.M), "README 標題下的版本"),
    ],
)
PRODUCTS = {"skill": SKILL, "tool": TOOL}


def _version_key(ver: str) -> tuple:
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"[.\-+]", ver))


def find_version_dir(prod: Product, arg: str | None, root: Path) -> Path:
    if arg:
        path = Path(arg)
        if not path.is_absolute():
            path = (root / path) if (root / path).is_dir() else path.resolve()
        if not path.is_dir():
            raise DistError(f"找不到版本目錄：{arg}")
        if not (path.name.startswith(prod.dir_prefix) and path.name[len(prod.dir_prefix):][:1].isdigit()):
            raise DistError(f"{path.name} 不是 {prod.label} 的版本目錄（名稱要是 {prod.dir_prefix}<版號>）")
        return path.resolve()
    cands = [p for p in root.iterdir()
             if p.is_dir() and p.name.startswith(prod.dir_prefix) and p.name[len(prod.dir_prefix):][:1].isdigit()]
    if not cands:
        raise DistError(f"{root} 底下沒有 {prod.dir_prefix}<版號> 版本目錄")
    return max(cands, key=lambda p: _version_key(p.name[len(prod.dir_prefix):])).resolve()


def read_version(prod: Product, version_dir: Path) -> str:
    found, errors = {}, []
    for rel, pat, label in prod.versions:
        f = version_dir / rel
        if not f.is_file():
            errors.append(f"找不到 {rel}")
            continue
        m = pat.search(f.read_bytes().decode("utf-8-sig", errors="replace"))
        if not m:
            errors.append(f"{label}：找不到版號")
        else:
            found[label] = m.group(1)
    if prod.key == "skill" and (version_dir / "SKILL.md").is_file():
        head = (version_dir / "SKILL.md").read_bytes().decode("utf-8-sig", errors="replace")
        m = re.match(r"---\n(.*?)\n---\n", head.replace("\r\n", "\n"), re.S)
        if not m or not re.search(r"^name:\s*tts-polyphone\s*$", m.group(1), re.M):
            errors.append("SKILL.md frontmatter 沒有 name: tts-polyphone")
    if errors:
        raise DistError(f"{prod.label} 版號檢查失敗：\n  - " + "\n  - ".join(errors))
    first_label = prod.versions[0][2]
    version = found[first_label]
    for label, v in found.items():
        if v != version:
            errors.append(f"{label} {v} ≠ {first_label} {version}")
    if version_dir.name != f"{prod.dir_prefix}{version}":
        errors.append(f"版本目錄名稱 {version_dir.name} ≠ {prod.dir_prefix}{version}")
    if errors:
        raise DistError(f"{prod.label} 版號不一致：\n  - " + "\n  - ".join(errors))
    return version


def list_files(version_dir: Path) -> list[str]:
    """版本目錄裡的檔案（相對路徑、POSIX 分隔），排除 tests/ 與 __pycache__。"""
    out = []
    for p in version_dir.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(version_dir).as_posix()
        if EXCLUDED_PARTS.intersection(rel.split("/")):
            continue
        out.append(rel)
    return sorted(out)


def git_modes(version_dir: Path) -> dict | None:
    """git 追蹤的檔案與權限（相對於版本目錄）；不在 git 工作目錄或沒有 git → None。"""
    try:
        inside = subprocess.run(["git", "-C", str(version_dir), "rev-parse", "--is-inside-work-tree"],
                                capture_output=True, text=True)
    except FileNotFoundError:
        return None
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return None
    res = subprocess.run(["git", "-C", str(version_dir), "ls-files", "-s", "-z", "--", "."], capture_output=True)
    if res.returncode != 0:
        raise DistError(f"git ls-files 失敗：{res.stderr.decode(errors='replace').strip()}")
    modes = {}
    for raw in res.stdout.split(b"\0"):
        if not raw:
            continue
        meta, path = raw.split(b"\t", 1)
        modes[path.decode("utf-8")] = meta.split(b" ")[0].decode("ascii")
    return modes


def check_file_list(prod: Product, files: list[str], modes: dict | None, version: str) -> list[str]:
    expected = prod.expected(version)
    present = [f for f in files if f not in prod.ignore]
    missing = [f for f in expected if f not in present]
    extra = [f for f in present if f not in expected]
    errors = []
    if missing:
        errors.append("缺少：" + "、".join(missing))
    if extra:
        errors.append("清單以外的檔：" + "、".join(extra))
    if modes is not None:
        untracked = [f for f in expected if f in present and f not in modes]
        if untracked:
            errors.append("還沒 git add：" + "、".join(untracked))
    if errors:
        raise DistError(f"{prod.label} {version} 檔案清單不符（預期 {len(expected)} 檔）：\n  - " + "\n  - ".join(errors))
    return list(expected)


def check_encoding(prod: Product, version_dir: Path, files: list[str]) -> None:
    errors = []
    for rel in files:
        b = (version_dir / rel).read_bytes()
        name = rel.lower()
        if name.endswith(".cmd"):
            rest = b.replace(b"\r\n", b"")
            if b"\n" in rest or b"\r" in rest:
                errors.append(f"{rel}：要全部是 CRLF 換行")
            if any(c > 0x7F for c in b):
                errors.append(f"{rel}：只能有 ASCII 字元")
        else:
            if b"\r" in b:
                errors.append(f"{rel}：不能有 CR（要 LF 換行）")
            if name.endswith(".ps1") and not b.startswith(BOM):
                errors.append(f"{rel}：要是 UTF-8 帶 BOM（Windows PowerShell 5.1 才讀得懂中文）")
            if not name.endswith(".ps1") and b.startswith(BOM):
                errors.append(f"{rel}：不能有 BOM（只有 .ps1 帶 BOM）")
        try:
            b.decode("utf-8-sig")
        except UnicodeDecodeError:
            errors.append(f"{rel}：不是 UTF-8")
    if errors:
        raise DistError(f"{prod.label} 換行與編碼檢查失敗：\n  - " + "\n  - ".join(errors))


def exec_set(prod: Product, files: list[str], modes: dict | None) -> set[str]:
    ex = {f for f in files if f.endswith(EXEC_SUFFIXES)} | set(prod.extra_exec)
    if modes is not None:
        drift = [f for f in files if modes.get(f) == "100755" and f not in ex]
        if drift:
            raise DistError(f"{prod.label} 權限檢查失敗：git 記成 755、打包會變 644：" + "、".join(drift)
                            + "（把它加進 extra_exec，或在 git 改回 644）")
    return ex


def check_urls(prod: Product, version_dir: Path, files: list[str]) -> None:
    bad = []
    for rel in files:
        text = (version_dir / rel).read_bytes().decode("utf-8-sig", errors="replace")
        for n, line in enumerate(text.splitlines(), 1):
            for m in URL_RE.finditer(line):
                if not LOCAL_URL_RE.match(m.group(0)):
                    bad.append(f"{rel}:{n}")
    if bad:
        raise DistError(f"{prod.label} 含有外部網址（只允許 127.0.0.1／localhost）：\n  - " + "\n  - ".join(bad))


def build_zip(version_dir: Path, root_name: str, files: list[str], ex: set[str], dest: Path) -> None:
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in files:
            src = version_dir / rel
            mtime = time.localtime(max(src.stat().st_mtime, 315532800))  # zip 最早 1980-01-01
            info = zipfile.ZipInfo(f"{root_name}/{rel}", date_time=mtime[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3                                       # Unix，權限才會被解壓工具採用
            mode = 0o755 if rel in ex else 0o644
            info.external_attr = (0o100000 | mode) << 16
            zf.writestr(info, src.read_bytes())


def verify_zip(zpath: Path, version_dir: Path, root_name: str, files: list[str], ex: set[str]) -> None:
    errors = []
    with zipfile.ZipFile(zpath) as zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        if sorted(names) != sorted(f"{root_name}/{f}" for f in files):
            errors.append(f"zip 內容與清單不同（{len(names)} 項／預期 {len(files)}）")
        for i in infos:
            rel = i.filename[len(root_name) + 1:]
            if not i.filename.startswith(root_name + "/") or rel not in files:
                continue
            if zf.read(i) != (version_dir / rel).read_bytes():
                errors.append(f"{rel}：與版本目錄的 bytes 不同")
            want = 0o755 if rel in ex else 0o644
            if (i.external_attr >> 16) & 0o777 != want:
                errors.append(f"{rel}：權限 {oct((i.external_attr >> 16) & 0o777)} ≠ {oct(want)}")
    if errors:
        raise DistError(f"{zpath.name} 產出後核對失敗：\n  - " + "\n  - ".join(errors))


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def prepare(prod: Product, dir_arg: str | None, root: Path) -> dict:
    version_dir = find_version_dir(prod, dir_arg, root)
    version = read_version(prod, version_dir)
    modes = git_modes(version_dir)
    files = check_file_list(prod, list_files(version_dir), modes, version)
    check_encoding(prod, version_dir, files)
    ex = exec_set(prod, files, modes)
    if prod.check_urls:
        check_urls(prod, version_dir, files)
    return {"prod": prod, "version_dir": version_dir, "version": version, "files": files, "exec": ex,
            "git": modes is not None}


def make(only: str | None = None, skill_dir: str | None = None, tool_dir: str | None = None,
         out_dir: str | None = None, root: Path = ROOT) -> list[dict]:
    root = Path(root).resolve()
    keys = [only] if only else ["skill", "tool"]
    dirs = {"skill": skill_dir, "tool": tool_dir}
    # 先全部檢查完，任何一項失敗就一個 zip 都不產
    plans = [prepare(PRODUCTS[k], dirs[k], root) for k in keys]

    dist = Path(out_dir).resolve() if out_dir else root
    dist.mkdir(parents=True, exist_ok=True)
    results = []
    for p in plans:
        prod, version = p["prod"], p["version"]
        name, root_name = prod.zip_name(version), prod.zip_root(version)
        dest, tmp = dist / name, dist / f".tmp-{name}"
        try:
            build_zip(p["version_dir"], root_name, p["files"], p["exec"], tmp)
            verify_zip(tmp, p["version_dir"], root_name, p["files"], p["exec"])
            os.replace(tmp, dest)
        finally:
            if tmp.exists():
                tmp.unlink()
        digest = sha256_of(dest)
        sha = dest.with_name(name + ".sha256")
        tmp_sha = sha.with_name(".tmp-" + sha.name)
        tmp_sha.write_bytes(f"{digest}  {name}\n".encode("ascii"))
        os.replace(tmp_sha, sha)
        results.append({**p, "zip": dest, "root_name": root_name, "size": dest.stat().st_size, "sha256": digest})
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="產生 tts-polyphone skill zip 與讀音校正安裝包")
    ap.add_argument("--only", choices=("skill", "tool"), help="只打包其中一個（預設兩個都打包）")
    ap.add_argument("--skill-dir", help="skill 版本目錄（預設：版號最高的 tts-polyphone-v*）")
    ap.add_argument("--tool-dir", help="工具版本目錄（預設：版號最高的 tts-polyphone-proofread-v*）")
    ap.add_argument("--out-dir", help="輸出資料夾（預設：TTS-Polyphone-Skill/）")
    ap.add_argument("--root", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    try:
        results = make(args.only, args.skill_dir, args.tool_dir, args.out_dir, Path(args.root) if args.root else ROOT)
    except DistError as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        print("沒有產生任何 zip。", file=sys.stderr)
        return 2
    for r in results:
        prod = r["prod"]
        print(f"{prod.label} 版號 {r['version']}（{'、'.join(v[2] for v in prod.versions)}、目錄名稱一致）")
        print(f"  檔案清單：{len(r['files'])} 檔，與預期相同；換行、BOM 與 UTF-8 檢查通過；"
              f"755：{len(r['exec'])} 檔" + ("" if r["git"] else "（不在 git 工作目錄：略過 git add 與 git 權限比對）")
              + ("；外部網址 0" if prod.check_urls else ""))
        print(f"  {r['zip'].name}（根目錄 {r['root_name']}/）：{r['size']:,} bytes，sha256 {r['sha256']}")
    print(f".sha256 已寫入 {results[0]['zip'].parent}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
