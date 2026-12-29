#!/usr/bin/env bash
# tts-polyphone：設定 Azure Speech 金鑰與區域（macOS／Linux）
# 存法（1.2.0）：macOS＝系統鑰匙圈；Linux＝共用區的 azure-speech.key，權限 600——⚠️ 沒有加密。Windows 請用 set-azure-key.ps1（DPAPI 加密）。
# 用法：set-azure-key.sh            輸入金鑰（不顯示）與區域
#       set-azure-key.sh --status   只回 已設定／未設定、存在哪裡
#       set-azure-key.sh --remove   刪除（鑰匙圈與檔案都清）
#       set-azure-key.sh --migrate  macOS：把 1.1.x 的明碼檔搬進鑰匙圈（搬完刪舊檔）
# 存之前要檢查連線：polyphone.py azure set（會先檢查，通過才存）或 polyphone.py azure check
# exit：0 成功；2 用法或共用區位置錯；5 非互動（不能輸入金鑰）
set -euo pipefail
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/azure-key-store.sh"
H="$(tts_home)" || exit 2
case "${1:-}" in
  --status)
    if ! tts_is_windows && tts_key_set; then echo "Azure 金鑰：已設定（$(tts_store_label)）"; else echo "Azure 金鑰：未設定"; fi
    r="$(tts_stored_region)"; echo "區域：${r:-未設定}"; echo "共用區：$H"
    [ -n "${AZURE_SPEECH_KEY:-}" ] && echo "注意：環境變數 AZURE_SPEECH_KEY 已設定，合成時會優先用它"
    exit 0 ;;
  --remove) tts_remove_key; echo "已刪除共用區的 Azure 金鑰與區域（$H）"; exit 0 ;;
  --migrate)
    if ! tts_is_macos; then echo "不用搬：鑰匙圈只在 macOS"; exit 0; fi
    if [ ! -s "$H/azure-speech.key" ]; then echo "不用搬：沒有 1.1.x 的明碼檔"; exit 0; fi
    tts_migrate || exit 2
    echo "已搬進 macOS 鑰匙圈，舊檔已刪"; exit 0 ;;
  "") ;;
  *) echo "用法：set-azure-key.sh [--status | --remove | --migrate]" >&2; exit 2 ;;
esac
if tts_is_windows; then echo "ERR Windows 請用 set-azure-key.ps1（DPAPI 加密）" >&2; exit 2; fi
if ! tts_interactive; then echo "ERR $TTS_NO_KEY_MESSAGE" >&2; exit "$TTS_NO_KEY_EXIT"; fi
printf 'Azure Speech 金鑰（輸入時不顯示）：' >&2
IFS= read -rs TTS__KEY || TTS__KEY=""
echo >&2
[ -n "$TTS__KEY" ] || { echo "ERR 沒有輸入金鑰" >&2; exit 2; }
def="$(tts_stored_region)"; def="${def:-$TTS_DEFAULT_REGION}"
printf '區域（例 eastasia、japaneast、westus2） [%s] ' "$def" >&2
IFS= read -r reg || reg=""
reg="${reg:-$def}"
tts_save_key "$reg" || exit 2
unset TTS__KEY
if tts_is_macos; then
  echo "已存進 macOS 鑰匙圈（區域 $reg）。檢查服務：polyphone.py azure check"
else
  echo "已存到 $H/azure-speech.key（權限 600，沒有加密；區域 $reg）。檢查服務：polyphone.py azure check"
fi
