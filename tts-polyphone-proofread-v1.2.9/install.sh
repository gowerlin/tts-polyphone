#!/bin/bash
# 讀音校正 1.2.9 安裝程式（macOS；tts-polyphone 的附屬工具）
#   - 需要先安裝 tts-polyphone 1.1.0 以上（Claude Code 的 ~/.claude/skills/tts-polyphone，或 Codex 的 ~/.codex/skills/tts-polyphone；
#     環境變數 TTS_POLYPHONE_SKILL 可指定）與 python3（3.9 以上；不另裝任何套件）
#   - 把程式複製到 ~/Library/Application Support/tts-polyphone-proofread/app（環境變數 TTS_POLYPHONE_PROOFREAD_HOME 可改；
#     升級時整個換新，進度 state/ 保留）
#   - 建立 ~/Applications/讀音校正.app：把工作資料夾拖上去就開始校正
#   - 不寫共用區（~/.tts-polyphone：詞表與金鑰），不改 tts-polyphone 的任何檔
# 用法：./install.command（Finder 雙擊）或 ./install.sh
# 其他：--skill <skill 目錄>（指定 tts-polyphone 的位置）
#       --test-root <資料夾>（僅供開發測試：本工具的資料夾與 .app 都改到這個資料夾底下；沒有 osacompile 的環境只寫出 .app 的腳本）
# 結束代碼：0 完成；2 沒有 tts-polyphone、版本太舊或不相容、沒有 python3（沒有寫入任何檔案）；1 其他錯誤
# 註：macOS 內建 bash 3.2，本腳本避免使用 bash 4 以上語法。

set -o pipefail

VERSION="1.2.9"
MIN_SKILL="1.1.0"
TOOL_NAME="讀音校正"
HERE="$(cd "$(dirname "$0")" && pwd)"
if command -v cygpath >/dev/null 2>&1; then HERE="$(cygpath -m "$HERE")"; fi   # Windows 的 Git Bash（測試）：原生 Python 看得懂的路徑
APP_SRC="$HERE/payload/app"
export PYTHONUTF8=1
export PYTHONDONTWRITEBYTECODE=1

SKILL=""
TEST_ROOT=""
while [ $# -gt 0 ]; do
    case "$1" in
        --skill) SKILL="$2"; shift 2 ;;
        --test-root) TEST_ROOT="$2"; shift 2 ;;
        *) echo "未知參數：$1"; exit 1 ;;
    esac
done

c_cyan=$'\033[36m'; c_green=$'\033[32m'; c_yellow=$'\033[33m'; c_red=$'\033[31m'; c_off=$'\033[0m'
step() { printf '\n%s==> %s%s\n' "$c_cyan" "$1" "$c_off"; }
ok()   { printf '    %s[OK]%s %s\n' "$c_green" "$c_off" "$1"; }
warn() { printf '    %s[!]%s %s\n' "$c_yellow" "$c_off" "$1"; }
stop_with() { printf '\n%s[錯誤]%s %s\n' "$c_red" "$c_off" "$2"; exit "$1"; }

setup_paths() {
    TPH="${TTS_POLYPHONE_PROOFREAD_HOME:-$HOME/Library/Application Support/tts-polyphone-proofread}"
    APPS_DIR="$HOME/Applications"
    if [ -n "$TEST_ROOT" ]; then
        mkdir -p "$TEST_ROOT" || exit 1
        TEST_ROOT="$(cd "$TEST_ROOT" && pwd)"
        if command -v cygpath >/dev/null 2>&1; then TEST_ROOT="$(cygpath -m "$TEST_ROOT")"; fi
        TPH="$TEST_ROOT/home"
        APPS_DIR="$TEST_ROOT/Applications"
    fi
    APP_DST="$TPH/app"
    STATE_DIR="$TPH/state"
    LAUNCHER="$APP_DST/ttsproof_launcher.py"
    MAC_APP="$APPS_DIR/$TOOL_NAME.app"
}

# ------------------------------------------------------------------ 1. python3（3.9 以上）
find_python() {
    step "檢查 Python"
    [ -f "$APP_SRC/ttsproof_launcher.py" ] || stop_with 1 "找不到安裝檔 payload/app。請先把下載的 zip 完整解壓縮，再執行解開後資料夾裡的 install.command"
    PY=""
    local c out
    for c in "${TTS_POLYPHONE_PYTHON:-}" python3 python; do
        [ -n "$c" ] || continue
        command -v "$c" >/dev/null 2>&1 || continue
        out="$("$c" -c 'import sys; print(sys.executable if sys.version_info >= (3, 9) else "")' 2>/dev/null)" || continue
        out="$(printf '%s' "$out" | tr -d '\r' | tail -n 1)"
        if [ -n "$out" ]; then PY="$out"; break; fi
    done
    [ -n "$PY" ] || stop_with 2 "找不到 Python 3.9 以上（python3）。macOS 可執行 xcode-select --install，或從 python.org 安裝；也可設 TTS_POLYPHONE_PYTHON 指定"
    ok "Python（$PY）"
}

# ------------------------------------------------------------------ 2. tts-polyphone（只讀）
check_skill() {
    step "檢查 tts-polyphone"
    local out rc=0 parsed
    if [ -n "$SKILL" ]; then
        out="$("$PY" -B "$APP_SRC/ttsproof_skill.py" --check --skill "$SKILL" 2>/dev/null)" || rc=$?
    else
        out="$("$PY" -B "$APP_SRC/ttsproof_skill.py" --check 2>/dev/null)" || rc=$?
    fi
    parsed="$(printf '%s' "$out" | "$PY" -B -c '
import json, sys
d = None
for line in reversed(sys.stdin.read().strip().splitlines()):
    if line.strip().startswith("{"):
        d = json.loads(line)
        break
print("ok" if d and d.get("ok") else ("bad" if d else "none"))
print((d or {}).get("version") or "")
print((d or {}).get("skill") or "")
print("1" if (d or {}).get("edge_tts") else "0")
print((d or {}).get("message") or "")
' 2>/dev/null)" || parsed="none"
    local kind
    kind="$(printf '%s\n' "$parsed" | sed -n 1p)"
    SKILL_VERSION="$(printf '%s\n' "$parsed" | sed -n 2p)"
    SKILL_DIR="$(printf '%s\n' "$parsed" | sed -n 3p)"
    EDGE="$(printf '%s\n' "$parsed" | sed -n 4p)"
    case "$kind" in
        ok) ;;
        bad) stop_with 2 "$(printf '%s\n' "$parsed" | sed -n 5p)" ;;
        *) stop_with 2 "無法檢查 tts-polyphone（exit $rc）" ;;
    esac
    ok "tts-polyphone $SKILL_VERSION（最低 $MIN_SKILL；介面檢查通過）"
    if [ "$EDGE" != 1 ]; then
        warn "沒有 edge-tts：校正可以照常做，只有「單句重合成」與「產生參考音」要它。要用時在終端機執行 uv tool install edge-tts（或 python3 -m pip install edge-tts）。本安裝程式不會自動安裝。"
    fi
}

# ------------------------------------------------------------------ 3. 停止執行中的舊服務
stop_old() {
    [ -f "$STATE_DIR/instance.json" ] || return 0
    step "停止執行中的讀音校正服務"
    local st
    st="$("$PY" -B "$APP_SRC/ttsproof_launcher.py" --shutdown --home "$TPH" 2>/dev/null | tail -n 1)" || true
    case "$st" in
        *'"running": true'*'"stopped": false'*) warn "服務沒有在時限內結束；安裝繼續，下次開啟會改用新版" ;;
        *'"running": true'*) ok "已停止" ;;
        *) ok "沒有執行中的服務" ;;
    esac
}

# ------------------------------------------------------------------ 4. 複製程式（升級：換掉 app/，保留 state/）
copy_app() {
    step "安裝讀音校正 $VERSION 到 $TPH"
    local upgrade="" now u
    [ -f "$TPH/version.json" ] && upgrade=1
    mkdir -p "$TPH" || stop_with 1 "無法建立 $TPH"
    rm -rf "$APP_DST" || stop_with 1 "無法刪除舊的 $APP_DST"
    cp -R "$APP_SRC" "$APP_DST" || stop_with 1 "複製檔案失敗"
    find "$APP_DST" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null
    for u in uninstall.sh uninstall.ps1; do
        if [ -f "$HERE/$u" ]; then cp "$HERE/$u" "$TPH/$u" || stop_with 1 "複製 $u 失敗"; fi
    done
    chmod 755 "$TPH/uninstall.sh" 2>/dev/null
    mkdir -p "$STATE_DIR" || stop_with 1 "無法建立 $STATE_DIR"
    now="$(date "+%Y-%m-%dT%H:%M:%S%z" | sed 's/\([0-9][0-9]\)$/:\1/')"
    printf '{\n  "version": "%s",\n  "installed_at": "%s",\n  "skill_version_at_install": "%s"\n}\n' \
        "$VERSION" "$now" "$SKILL_VERSION" > "$TPH/version.json" || stop_with 1 "寫入 version.json 失敗"
    TPP_CFG="$TPH/config.json" TPP_SKILL="$SKILL_DIR" TPP_PY="$PY" "$PY" -B -c '
import json, os
p = os.environ["TPP_CFG"]
try:
    d = json.load(open(p, encoding="utf-8"))
    d = d if isinstance(d, dict) else {}
except (OSError, ValueError):
    d = {}
d["skill"], d["python"] = os.environ["TPP_SKILL"], os.environ["TPP_PY"]
open(p, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
' || stop_with 1 "寫入 config.json 失敗"
    if [ -n "$upgrade" ]; then ok "已升級（各工作資料夾的校正進度保留）"; else ok "已安裝"; fi
}

# ------------------------------------------------------------------ 5. ~/Applications/讀音校正.app（拖放）
applescript_source() {
    # 背景執行啟動器、輸出丟棄，不開「終端機」
    cat <<APPLESCRIPT
on open theItems
    set args to ""
    repeat with f in theItems
        set args to args & " " & quoted form of POSIX path of f
    end repeat
    do shell script "TTS_POLYPHONE_PROOFREAD_HOME=" & quoted form of "$TPH" & " " & quoted form of "$PY" & " -B " & quoted form of "$LAUNCHER" & args & " > /dev/null 2>&1 &"
end open

on run
    do shell script "TTS_POLYPHONE_PROOFREAD_HOME=" & quoted form of "$TPH" & " " & quoted form of "$PY" & " -B " & quoted form of "$LAUNCHER" & " --home-page > /dev/null 2>&1 &"
end run
APPLESCRIPT
}

make_app() {
    step "建立「$TOOL_NAME.app」"
    mkdir -p "$APPS_DIR" || stop_with 1 "無法建立 $APPS_DIR"
    rm -rf "$MAC_APP"
    if command -v osacompile >/dev/null 2>&1; then
        applescript_source | osacompile -o "$MAC_APP" || stop_with 1 "osacompile 建立 .app 失敗"
    elif [ -n "$TEST_ROOT" ]; then
        mkdir -p "$MAC_APP/Contents" && applescript_source > "$MAC_APP/Contents/ttsproof-applescript.txt"
        warn "測試模式：沒有 osacompile，只寫出 .app 的腳本"
        return 0
    else
        stop_with 1 "找不到 osacompile（macOS 內建）；這個安裝程式只能在 macOS 執行"
    fi
    ok "已建立 $MAC_APP（把工作資料夾拖到它上面就開始校正；直接打開＝首頁）"
}

summary() {
    step "安裝完成（$TOOL_NAME $VERSION，搭配 tts-polyphone $SKILL_VERSION）"
    echo "    開啟方式：把工作資料夾（放稿件與 tts-polyphone 校對結果的資料夾）拖到 ~/Applications 的「$TOOL_NAME.app」上。"
    echo "    校正進度存在 $STATE_DIR，關掉再開會接著做。"
    echo "    使用說明：安裝包裡的 README.md。"
    echo "    移除：執行安裝包裡的 uninstall.command（或 bash \"$TPH/uninstall.sh\"）。移除不會動共用區（詞表、金鑰）。"
    if [ -n "$TEST_ROOT" ]; then warn "測試模式（--test-root）：所有檔案寫到 $TEST_ROOT"; fi
}

main() {
    if [ "$(uname -s)" != "Darwin" ] && [ -z "$TEST_ROOT" ]; then
        stop_with 1 "這是 macOS 安裝程式；Windows 請執行 install.cmd"
    fi
    setup_paths
    find_python
    check_skill
    stop_old
    copy_app
    make_app
    summary
    exit 0
}

main
