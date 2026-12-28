#!/bin/bash
# 讀音校正 1.2.0 移除程式（macOS）
#   - 停止執行中的服務；刪除程式（app/）、version.json、config.json、移除程式本身、~/Applications/讀音校正.app
#   - 詢問是否刪除校正進度與最近的清單（state/，預設保留）
#   - 不刪除：共用區 ~/.tts-polyphone（自訂詞彙表、累積詞表、Azure 金鑰）、tts-polyphone skill、各工作資料夾
# 用法：./uninstall.command（Finder 雙擊）或 bash uninstall.sh
# 參數：--quiet（不詢問：校正進度照預設保留）
#       --test-root <資料夾>（僅供開發測試，同安裝程式）
# 結束代碼：0 完成（或本來就沒有安裝）；1 有項目沒有刪除成功
# 註：全部寫在 main 裡、最後才呼叫：bash 先讀完整個函式，刪掉這個檔不影響執行。

TOOL_NAME="讀音校正"
export PYTHONUTF8=1
export PYTHONDONTWRITEBYTECODE=1

main() {
    local quiet="" test_root="" errors=0
    while [ $# -gt 0 ]; do
        case "$1" in
            --quiet) quiet=1; shift ;;
            --test-root) test_root="$2"; shift 2 ;;
            *) echo "未知參數：$1"; return 1 ;;
        esac
    done
    local c_cyan=$'\033[36m' c_green=$'\033[32m' c_yellow=$'\033[33m' c_off=$'\033[0m'
    step() { printf '\n%s==> %s%s\n' "$c_cyan" "$1" "$c_off"; }
    ok()   { printf '    %s[OK]%s %s\n' "$c_green" "$c_off" "$1"; }
    warn() { printf '    %s[!]%s %s\n' "$c_yellow" "$c_off" "$1"; }

    local tph="${TTS_POLYPHONE_PROOFREAD_HOME:-$HOME/Library/Application Support/tts-polyphone-proofread}"
    local apps="$HOME/Applications"
    if [ -n "$test_root" ]; then
        mkdir -p "$test_root" || return 1
        test_root="$(cd "$test_root" && pwd)"
        if command -v cygpath >/dev/null 2>&1; then test_root="$(cygpath -m "$test_root")"; fi
        tph="$test_root/home"
        apps="$test_root/Applications"
    fi
    local app_dst="$tph/app" state="$tph/state" mac_app="$apps/$TOOL_NAME.app" py=""

    rm_path() {   # rm_path <路徑> <說明>
        [ -e "$1" ] || return 0
        if rm -rf "$1" 2>/dev/null && [ ! -e "$1" ]; then ok "已刪除 $2"
        else errors=$((errors + 1)); warn "無法刪除 $2（$1）"; fi
    }

    step "移除 $TOOL_NAME"
    if [ ! -e "$tph" ] && [ ! -e "$mac_app" ]; then
        ok "沒有安裝 $TOOL_NAME（$tph 不存在），不需要移除"
        return 0
    fi

    # 1. 停止執行中的服務
    if [ -f "$tph/config.json" ]; then
        py="$(sed -n 's/.*"python": *"\([^"]*\)".*/\1/p' "$tph/config.json" | head -n 1)"
        py="${py//\\\\/\\}"
    fi
    if [ -z "$py" ] || [ ! -x "$py" ]; then py="$(command -v python3 2>/dev/null)"; fi
    if [ -f "$state/instance.json" ] && [ -f "$app_dst/ttsproof_launcher.py" ] && [ -n "$py" ] && [ -x "$py" ]; then
        local st
        st="$("$py" -B "$app_dst/ttsproof_launcher.py" --shutdown --home "$tph" 2>/dev/null | tail -n 1)" || true
        case "$st" in
            *'"running": true'*'"stopped": false'*) warn "服務沒有在時限內結束；它會在閒置後自己結束" ;;
            *'"running": true'*) ok "已停止服務" ;;
        esac
    fi

    # 2. 程式、設定、.app
    rm_path "$app_dst" "程式（app）"
    rm_path "$tph/version.json" "version.json"
    rm_path "$tph/config.json" "config.json"
    rm_path "$mac_app" "$TOOL_NAME.app"

    # 3. 校正進度（state/）：預設保留
    if [ -d "$state" ]; then
        local ans=""
        if [ -z "$quiet" ]; then read -r -p "    要刪除校正進度與最近的清單嗎？（含單句重合成的音檔與匯入前的詞表備份）[y/N] " ans; fi
        case "$ans" in
            [yY]*) rm_path "$state" "校正進度（state）" ;;
            *) if [ -n "$quiet" ]; then ok "保留校正進度（安靜模式，不詢問）：$state"; else ok "保留校正進度（$state）"; fi ;;
        esac
    fi

    # 4. 移除程式本身
    rm_path "$tph/uninstall.sh" "uninstall.sh"
    rm_path "$tph/uninstall.ps1" "uninstall.ps1"
    rmdir "$tph" 2>/dev/null

    echo "    沒有刪除：共用區（自訂詞彙表、累積詞表、Azure 金鑰）、tts-polyphone skill、各工作資料夾的檔案。"
    if [ "$errors" -gt 0 ]; then
        warn "有 $errors 個項目沒有刪除成功（見上面的訊息）"
        return 1
    fi
    ok "已移除 $TOOL_NAME"
    return 0
}

main "$@"; exit $?
