#!/bin/bash
# 讀音校正：macOS 安裝與移除程式的測試（--test-root 假家目錄；不寫 ~/Applications、不寫共用區）
#   bash test-install.sh <tts-polyphone 版本目錄> <暫存目錄>
# 在沒有 osacompile 的環境（Windows 的 Git Bash、Linux）只檢查 .app 的腳本內容；真的 .app 要在 macOS 跑。
VER="$(cd "$(dirname "$0")/.." && pwd)"
SKILL="$1"; TMP="$2"
[ -n "$SKILL" ] && [ -n "$TMP" ] || { echo "用法：test-install.sh <skill> <暫存>"; exit 2; }
rm -rf "$TMP"; mkdir -p "$TMP/shared"
printf '# 使用者自己的自訂詞彙表（測試）\n' > "$TMP/shared/lexicon-custom.tsv"
export TTS_POLYPHONE_HOME="$TMP/shared"
unset TTS_POLYPHONE_SKILL TTS_POLYPHONE_PROOFREAD_HOME
fails=0; n=0
rec() { n=$((n + 1)); if [ "$2" = 0 ]; then echo "PASS $1"; else echo "FAIL $1 $3"; fails=$((fails + 1)); fi; }
sum() { (cd "$1" 2>/dev/null && find . -type f -exec sha256sum {} + | sort) ; }
before_shared="$(sum "$TMP/shared")"; before_skill="$(sum "$SKILL")"

bash "$VER/install.sh" --test-root "$TMP/r0" --skill "$TMP/no-such" > "$TMP/o0.txt" 2>&1; c=$?
[ "$c" = 2 ] && [ ! -e "$TMP/r0/home" ] && [ ! -e "$TMP/r0/Applications" ]; rec "沒有 tts-polyphone → exit 2、沒有寫入任何檔" $? "exit $c"

bash "$VER/install.sh" --test-root "$TMP/r1" --skill "$SKILL" > "$TMP/o1.txt" 2>&1; c=$?
rec "安裝 exit 0" "$c" "$(tail -n 3 "$TMP/o1.txt")"
H="$TMP/r1/home"
[ "$(find "$H/app" -type f | wc -l)" -eq 6 ] && [ -f "$H/uninstall.sh" ] && [ -f "$H/version.json" ] && [ -f "$H/config.json" ]
rec "程式複製到假家目錄（app/ 6 檔、uninstall.sh、version.json、config.json）" $?
grep -q '"skill"' "$H/config.json" && grep -q '"python"' "$H/config.json"; rec "config.json 記下 skill 與 Python 的位置" $?
A="$TMP/r1/Applications/讀音校正.app/Contents/ttsproof-applescript.txt"
[ -f "$A" ] && grep -q "on open theItems" "$A" && grep -q "ttsproof_launcher.py" "$A" && grep -q "TTS_POLYPHONE_PROOFREAD_HOME=" "$A" && grep -q -- "--home-page" "$A"
rec ".app 的腳本：拖放＝開這些資料夾、直接打開＝首頁（背景執行、不開終端機）" $?
echo "進度（測試）" > "$H/state/marker.txt"
bash "$VER/install.sh" --test-root "$TMP/r1" --skill "$SKILL" > "$TMP/o2.txt" 2>&1; c=$?
[ "$c" = 0 ] && grep -q "已升級" "$TMP/o2.txt" && [ -f "$H/state/marker.txt" ]; rec "升級：exit 0、保留 state/" $?

bash "$VER/uninstall.sh" --test-root "$TMP/r1" --quiet > "$TMP/o3.txt" 2>&1; c=$?
rec "移除 exit 0" "$c"
[ ! -e "$H/app" ] && [ ! -e "$H/config.json" ] && [ ! -e "$TMP/r1/Applications/讀音校正.app" ] && [ ! -e "$H/uninstall.sh" ]
rec "移除：程式、設定、.app 都刪掉" $?
[ -f "$H/state/marker.txt" ]; rec "移除：校正進度預設保留" $?
[ "$(sum "$TMP/shared")" = "$before_shared" ]; rec "共用區 byte 不變" $?
[ "$(sum "$SKILL")" = "$before_skill" ]; rec "tts-polyphone skill 目錄 byte 不變" $?
echo "RESULT: $((n - fails)) PASS / $fails FAIL（install.sh，osacompile：$(command -v osacompile >/dev/null && echo 有 || echo 沒有)）"
[ "$fails" = 0 ]
