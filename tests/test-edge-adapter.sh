#!/usr/bin/env bash
# tts-polyphone 測試：adapters/edge-tts/tts-edge.sh 的流程（不連網：用假的 edge-tts）
#   假 edge-tts：字幕＝送進來的文字（一條、0～60 秒），音訊＝0.5 秒靜音 → 語速與時間軸都會判成「截短」
#   1. 預設（截短偵測開）：重試後仍異常 → exit 3
#   2. TTS_SPEED_CHECK=0（關）：exit 0；字幕已還原成原文、check 0 命中、送 edge-tts 的是替換稿
#   3. TTS_POLYPHONE=0：送 edge-tts 的是原文
#   4.（1.2.1 起）配速層：edge-tts 一直失敗 → 連續失敗達 TTS_POLYPHONE_EDGE_STOP 就停下、exit 3、寫「服務暫時擋下」；跑完不留配速狀態檔
# 用法：bash test-edge-adapter.sh <暫存目錄> [<skill 版本目錄>]   需要 ffmpeg（產生靜音 mp3）；版本目錄預設 tests/ 旁邊版號最高的 tts-polyphone-v<版號>/
set -uo pipefail
wp() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
latest() {  # tests/ 旁邊版號最高的版本（數字逐段比；macOS 的 sort 也能用）
  for d in "$HERE"/../tts-polyphone-v[0-9]*/; do [ -d "$d" ] || continue; d=${d%/}; printf '%s\n' "${d##*/tts-polyphone-v}"; done | sort -t. -k1,1n -k2,2n -k3,3n | tail -1
}
SKILL="${2:-$HERE/../tts-polyphone-v$(latest)}"; if command -v cygpath >/dev/null 2>&1; then SKILL="$(cygpath -u "$SKILL")"; fi
T="${1:?暫存目錄}"; if command -v cygpath >/dev/null 2>&1; then T="$(cygpath -u "$T")"; fi; rm -rf "$T"; mkdir -p "$T/bin" "$T/text" "$T/home"
export TTS_POLYPHONE_HOME="$(wp "$T/home")"
ffmpeg -nostdin -v error -y -f lavfi -i anullsrc=r=24000:cl=mono -t 0.5 -q:a 9 "$(wp "$T/silence.mp3")" || { echo "需要 ffmpeg"; exit 2; }
cat > "$T/bin/edge-tts" <<'EOF'
#!/usr/bin/env bash
# 假 edge-tts：記下收到的文字，字幕＝原樣文字，音訊＝0.5 秒靜音
while [ $# -gt 0 ]; do case "$1" in --file) f="$2"; shift 2 ;; --write-media) m="$2"; shift 2 ;; --write-subtitles) s="$2"; shift 2 ;; *) shift ;; esac; done
if [ "${FAKE_FAIL:-0}" = 1 ]; then echo "NoAudioReceived: No audio was received." >&2; exit 1; fi
cp "$f" "$FAKE_LOG_DIR/sent-$(basename "$m" .mp3).txt"
cp "$FAKE_SILENCE" "$m"
{ printf '1\n00:00:00,000 --> 00:01:00,000\n'; cat "$f"; printf '\n\n'; } > "$s"
EOF
chmod +x "$T/bin/edge-tts"
export PATH="$T/bin:$PATH" FAKE_SILENCE="$T/silence.mp3" FAKE_LOG_DIR="$T"
printf '%s' '這份稿件的第一行，要看行號；失敗就重試一次，再看下一行。這是一份夠長的稿件，讓語速檢查判得出來。' > "$T/text/p01.txt"
pass=0; fail=0
ok() { if [ "$1" = 0 ]; then echo "PASS $2"; pass=$((pass + 1)); else echo "FAIL $2"; fail=$((fail + 1)); fi; }
E="$SKILL/adapters/edge-tts/tts-edge.sh"

TTS_BACKOFF=0 TTS_RETRIES=1 bash "$E" "$T/text" "$T/out1" > "$T/log1" 2>&1; rc=$?
[ "$rc" = 3 ] && grep -q '重試 1 次仍異常' "$T/log1"; ok $? "截短偵測預設開：重試後仍異常 → exit 3（實際 $rc）"
[ ! -f "$T/out1/durations.tsv" ]; ok $? "失敗時不寫 durations.tsv"

TTS_SPEED_CHECK=0 bash "$E" "$T/text" "$T/out2" > "$T/log2" 2>&1; rc=$?
ok "$rc" "TTS_SPEED_CHECK=0 關掉截短偵測 → exit 0"
grep -q '第一杭' "$T/sent-p01.txt" && grep -q '杭號' "$T/sent-p01.txt" && grep -q '崇試' "$T/sent-p01.txt"; ok $? "送 edge-tts 的是替換稿（第一杭、杭號、崇試）"
grep -q '第一行，要看行號；失敗就重試' "$T/out2/p01.srt" && ! grep -q '[杭崇]' "$T/out2/p01.srt"; ok $? "字幕已還原成原文、不含替換字"
python -X utf8 -I -B "$(wp "$SKILL/scripts/polyphone.py")" check "$(wp "$T/out2")" | grep -q '^CHECK 1 1 0'; ok $? "check 0 命中"
[ -f "$T/out2/p01.mp3" ] && [ ! -f "$T/out2/p01.tts.txt" ] && grep -q '^p01' "$T/out2/durations.tsv"; ok $? "輸出 mp3、durations.tsv；替換稿已清掉"

TTS_POLYPHONE=0 TTS_SPEED_CHECK=0 bash "$E" "$T/text" "$T/out3" > "$T/log3" 2>&1; rc=$?
[ "$rc" = 0 ] && cmp -s "$T/sent-p01.txt" "$T/text/p01.txt"; ok $? "TTS_POLYPHONE=0：送 edge-tts 的是原文"

if [ -f "$SKILL/scripts/polyphone.py" ] && grep -q 'edge-pace' "$SKILL/adapters/edge-tts/tts-edge.sh"; then
  [ ! -f "$T/out2/.edge-pace.json" ]; ok $? "跑完不留配速狀態檔（1.2.1）"
  s0=$(date +%s)
  FAKE_FAIL=1 TTS_SPEED_CHECK=0 TTS_BACKOFF=0 TTS_RETRIES=5 TTS_POLYPHONE_EDGE_STOP=2 TTS_POLYPHONE_EDGE_GAP=0 bash "$E" "$T/text" "$T/out4" > "$T/log4" 2>&1; rc=$?
  [ "$rc" = 3 ] && grep -q '服務暫時擋下' "$T/log4" && [ ! -f "$T/out4/.edge-pace.json" ] && [ ! -f "$T/out4/durations.tsv" ]
  ok $? "edge-tts 一直失敗：連續 2 次就停下、exit 3、寫「服務暫時擋下」、不留狀態檔（實際 $rc，$(( $(date +%s) - s0 )) 秒）"
  [ "$(grep -c '後重試' "$T/log4")" = 1 ]; ok $? "停下前只重試 1 次（不是 TTS_RETRIES=5 次）"
fi

echo "RESULT: $([ "$fail" = 0 ] && echo PASS || echo FAIL)（$((pass + fail)) 項，失敗 $fail）"
[ "$fail" = 0 ]
