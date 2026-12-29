# tts-polyphone：Azure 金鑰與區域（macOS／Linux 的 bash 版；由 set-azure-key.sh、adapters/azure/tts-azure.sh source）
#
# 存法（1.2.0；與 scripts/azure_tts.py 相同，兩邊讀寫同一份）：
#   macOS：系統鑰匙圈（security 指令；服務名 tts-polyphone-azure-speech、帳號＝登入名稱）。金鑰經 stdin 給 `security -i`，不放命令列參數。
#          1.1.x 存的 azure-speech.key（權限 600 的明碼檔）第一次讀到時提示搬進鑰匙圈，使用者同意才搬，搬完刪舊檔。
#   Linux：共用區的 azure-speech.key，權限 600——⚠️ 沒有加密（只有自己的帳號讀得到）。
#   Windows（含 Git Bash）上不存檔：請用 PowerShell 版 set-azure-key.ps1（DPAPI 加密）。
# 共用區：預設 ~/.tts-polyphone/，TTS_POLYPHONE_HOME 可改；不能在 skill 安裝目錄或 git repo 裡。
# 任何情況都不印金鑰。測試用：TTS_POLYPHONE_UNAME（當成這個 uname -s）、TTS_POLYPHONE_SECURITY_CMD（模擬的 security 指令）。

TTS_DEFAULT_REGION=eastasia
TTS_NO_KEY_EXIT=5
TTS_NO_KEY_MESSAGE='找不到 Azure 金鑰：請在自己的終端機執行 set-azure-key（或直接執行合成腳本）輸入；不要把金鑰貼進對話'
TTS_KC_SERVICE=tts-polyphone-azure-speech
_TTS_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

tts_uname() { printf '%s' "${TTS_POLYPHONE_UNAME:-$(uname -s 2>/dev/null)}"; }

tts_is_windows() {
  case "$(tts_uname)" in MINGW*|MSYS*|CYGWIN*) return 0 ;; Darwin|Linux) return 1 ;; esac
  [ "${OS:-}" = "Windows_NT" ]
}

tts_is_macos() { [ "$(tts_uname)" = "Darwin" ]; }

tts_security() { ${TTS_POLYPHONE_SECURITY_CMD:-security} "$@"; }

tts_account() { printf '%s' "${USER:-$(id -un 2>/dev/null || echo tts-polyphone)}"; }

tts_home() {  # 印出共用區路徑；位置不合規則 → 回 1
  local h="${TTS_POLYPHONE_HOME:-$HOME/.tts-polyphone}" skill d
  h="$(cd "$h" 2>/dev/null && pwd || printf '%s' "$h")"
  skill="$(cd "$_TTS_LIB_DIR/.." && pwd)"
  case "$h/" in "$skill/"*) echo "共用區 $h 在 skill 安裝目錄裡：重裝會被覆蓋。TTS_POLYPHONE_HOME 改到安裝目錄以外" >&2; return 1 ;; esac
  d="$h"
  while [ -n "$d" ] && [ "$d" != "/" ] && [ "$d" != "." ]; do
    if [ -e "$d/.git" ]; then echo "共用區 $h 在 git repo（$d）裡：金鑰不能進 repo" >&2; return 1; fi
    d="$(dirname "$d")"
  done
  printf '%s\n' "$h"
}

tts_kc_exists() { tts_security find-generic-password -a "$(tts_account)" -s "$TTS_KC_SERVICE" >/dev/null 2>&1; }
tts_kc_read() { tts_security find-generic-password -a "$(tts_account)" -s "$TTS_KC_SERVICE" -w 2>/dev/null; }

tts_kc_write() {  # 金鑰從變數 TTS__KEY 讀；經 stdin 給 security -i（不放命令列）
  case "$TTS__KEY" in *[!A-Za-z0-9]*|"") echo "金鑰格式不對：Azure Speech 的金鑰只有英文字母與數字" >&2; return 2 ;; esac
  printf 'add-generic-password -U -a "%s" -s "%s" -l "tts-polyphone Azure Speech" -w %s\n' "$(tts_account)" "$TTS_KC_SERVICE" "$TTS__KEY" \
    | tts_security -i >/dev/null 2>&1 || { echo "存不進 macOS 鑰匙圈" >&2; return 2; }
  [ "$(tts_kc_read)" = "$TTS__KEY" ] || { echo "存進 macOS 鑰匙圈後讀不回來" >&2; return 2; }
}

tts_key_set() {  # 共用區（或鑰匙圈）有金鑰 → 0
  local h; h="$(tts_home)" || return 2
  if tts_is_macos && tts_kc_exists; then return 0; fi
  ! tts_is_windows && [ -s "$h/azure-speech.key" ]
}

tts_store_label() {
  local h; h="$(tts_home)" || return 0
  if tts_is_macos; then
    if tts_kc_exists; then echo "鑰匙圈"; elif [ -s "$h/azure-speech.key" ]; then echo "檔案（1.1.x 的明碼檔，建議搬進鑰匙圈）"; fi
  elif [ -s "$h/azure-speech.key" ]; then echo "檔案（權限 600，沒有加密）"; fi
}

tts_stored_region() { local h; h="$(tts_home)" || return 0; [ -s "$h/azure-speech.region" ] && tr -d '\r\n ' < "$h/azure-speech.region"; return 0; }

tts_save_key() {  # tts_save_key <region>；金鑰從變數 TTS__KEY 讀（不經命令列參數）
  local h; h="$(tts_home)" || return 2
  if tts_is_windows; then echo "Windows 上請用 set-azure-key.ps1（DPAPI 加密）；bash 版不在 Windows 存檔" >&2; return 2; fi
  mkdir -p "$h"
  if tts_is_macos; then
    tts_kc_write || return 2
    rm -f "$h/azure-speech.key"
  else
    ( umask 077; printf '%s' "$TTS__KEY" > "$h/azure-speech.key.tmp" && mv -f "$h/azure-speech.key.tmp" "$h/azure-speech.key" )
    chmod 600 "$h/azure-speech.key"
  fi
  [ -n "${1:-}" ] && printf '%s' "$1" > "$h/azure-speech.region"
  return 0
}

tts_remove_key() {
  local h; h="$(tts_home)" || return 2
  rm -f "$h/azure-speech.key" "$h/azure-speech.region" "$h/azure-speech.voice"
  if tts_is_macos && tts_kc_exists; then tts_security delete-generic-password -a "$(tts_account)" -s "$TTS_KC_SERVICE" >/dev/null 2>&1 || true; fi
  return 0
}

tts_migrate() {  # macOS：1.1.x 的明碼檔 → 鑰匙圈（讀回相同才刪舊檔）
  local h; h="$(tts_home)" || return 2
  [ -s "$h/azure-speech.key" ] || return 0
  TTS__KEY="$(cat "$h/azure-speech.key")"
  tts_kc_write || return 2
  rm -f "$h/azure-speech.key"
}

tts_interactive() { [ -t 0 ]; }

tts_save_choice() {  # 印 1 或 2；預設 2；其他值再問一次
  local c note="權限 600，沒有加密"
  tts_is_macos && note="macOS 鑰匙圈"
  while :; do
    printf '要不要儲存這把金鑰？ 1 儲存（%s）／2 僅此次使用（不寫任何檔） [2] ' "$note" >&2
    IFS= read -r c || c=""
    case "$c" in ""|2) echo 2; return ;; 1) echo 1; return ;; *) echo "請輸入 1 或 2（直接按 Enter＝2 僅此次使用）" >&2 ;; esac
  done
}

tts_resolve_key() {  # 設定 TTS__KEY、TTS__REGION、TTS__SOURCE；找不到金鑰且非互動 → 回 5
  TTS__REGION="${1:-${AZURE_SPEECH_REGION:-}}"
  local h
  if [ -n "${AZURE_SPEECH_KEY:-}" ]; then
    TTS__KEY="$AZURE_SPEECH_KEY"; TTS__SOURCE=env
  else
    h="$(tts_home)" || return 2
    if tts_is_macos && TTS__KEY="$(tts_kc_read)" && [ -n "$TTS__KEY" ]; then
      TTS__SOURCE=keychain
    elif ! tts_is_windows && [ -s "$h/azure-speech.key" ]; then
      TTS__KEY="$(cat "$h/azure-speech.key")"; TTS__SOURCE=store
      if tts_is_macos; then
        if tts_interactive; then
          printf '共用區有 1.1.x 存的 Azure 金鑰（權限 600 的明碼檔）。要搬進 macOS 鑰匙圈嗎？搬完會刪掉舊檔 [y/N] ' >&2
          local ans; IFS= read -r ans || ans=""
          case "$ans" in y|Y|yes) tts_migrate && { echo "已搬進 macOS 鑰匙圈，舊檔已刪" >&2; TTS__SOURCE=keychain; } ;; esac
        else
          echo "NOTE 共用區的 Azure 金鑰還是 1.1.x 的明碼檔：在終端機執行 set-azure-key.sh --migrate 搬進 macOS 鑰匙圈" >&2
        fi
      fi
    else
      TTS__KEY=""
      if ! tts_interactive; then return "$TTS_NO_KEY_EXIT"; fi
      if tts_is_windows; then echo "提示：Windows 上要儲存金鑰請用 set-azure-key.ps1（DPAPI）；這裡輸入的金鑰只用這一次" >&2; fi
      printf 'Azure Speech 金鑰（輸入時不顯示）：' >&2
      IFS= read -rs TTS__KEY || TTS__KEY=""
      echo >&2
      [ -n "$TTS__KEY" ] || { echo "沒有輸入金鑰" >&2; return 2; }
      if [ -z "$TTS__REGION" ]; then
        local def r; def="$(tts_stored_region)"; def="${def:-$TTS_DEFAULT_REGION}"
        printf '區域（例 eastasia、japaneast、westus2） [%s] ' "$def" >&2
        IFS= read -r r || r=""
        TTS__REGION="${r:-$def}"
      fi
      TTS__SOURCE=prompt
      if ! tts_is_windows && [ "$(tts_save_choice)" = 1 ]; then
        tts_save_key "$TTS__REGION" && echo "已儲存（$(tts_store_label)）" >&2
        TTS__SOURCE=prompt-saved
      else
        echo "僅此次使用：金鑰只在記憶體裡，沒有寫任何檔" >&2
      fi
    fi
  fi
  [ -n "$TTS__REGION" ] || TTS__REGION="$(tts_stored_region)"
  [ -n "$TTS__REGION" ] || TTS__REGION="$TTS_DEFAULT_REGION"
  return 0
}

tts_key_source_label() {
  if [ -n "${AZURE_SPEECH_KEY:-}" ]; then echo "環境變數 AZURE_SPEECH_KEY（已設定，不顯示）"
  elif ! tts_is_windows && tts_key_set 2>/dev/null; then echo "共用區・$(tts_store_label)（已設定，不顯示）"
  else echo "未設定（實際執行時會請你輸入，並問要不要儲存）"; fi
}

tts_http_hint() {
  case "$1" in
    000|0) echo "連不上服務：區域名稱錯（主機不存在）、網路或 proxy 問題" ;;
    400) echo "請求格式錯：SSML 不合法（zh-TW 的 phoneme 要用注音，不能用拼音）或標頭太長" ;;
    401) echo "金鑰錯，或金鑰與區域不符：確認 Speech 資源的金鑰與區域，再執行 set-azure-key" ;;
    403) echo "沒有權限：資源已停用、訂用帳戶有限制、或區域與資源不符" ;;
    404) echo "找不到端點：區域名稱錯，或這個區域沒有該服務" ;;
    415) echo "Content-Type 錯：要是 application/ssml+xml" ;;
    429) echo "額度或速率超過：免費層每月額度用完或呼叫太快" ;;
    5*) echo "服務端錯誤：稍後再試" ;;
    *) echo "其他錯誤" ;;
  esac
}
