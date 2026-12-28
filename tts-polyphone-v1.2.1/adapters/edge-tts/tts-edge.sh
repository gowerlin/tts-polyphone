#!/usr/bin/env bash
# tts-polyphone：edge-tts 範例（完整流程）——每個稿件 <name>.txt → <name>.mp3（或 .wav）＋ <name>.srt（字幕已還原成原文）
# 用法：adapters/edge-tts/tts-edge.sh <稿件目錄 | 稿件.txt> <輸出目錄> [voice] [rate]
#   voice 預設 zh-TW-HsiaoChenNeural；rate 預設 +0%（例 -5%、+10%）
# 需要：edge-tts（例 uv tool install edge-tts）、python 3；截短偵測或轉 wav 另要 ffmpeg／ffprobe。macOS／Linux／Git Bash 都可跑。
#
# 流程（每份稿件）：
#   1. polyphone.py apply（substitute）：套讀音詞表，產生 <輸出>/<name>.tts.txt（同音字替換稿）；沒有替換就直接送原文
#   2. edge-tts 合成替換稿（edge-tts 不收 SSML，同音字替換是唯一能指定讀音的方法）
#   3. polyphone.py restore-subs：把 <name>.srt 還原成原文的字（時間戳不動）
#   4. polyphone.py check：字幕不得含任何替換字詞（還原失敗會在這裡抓到）
#   5. 截短偵測（預設開）：speed-check.py 看語速、字幕涵蓋率、字幕末時間戳 vs 音訊長度；異常就刪檔、退避後重試
#
# 環境變數：
#   TTS_POLYPHONE=0       關閉破音字處理（不套詞表、不還原、不 check；行為等於直接呼叫 edge-tts）
#   TTS_LEXICON=<tsv>     專案本地詞表（polyphone.py --lexicon；四層合併見 references/lexicon-format.md）
#   TTS_SCOPE=<引擎:聲音> 只用「適用」含它的詞條（預設 edge-tts:<voice>；設成空字串＝不看適用欄）
#   TTS_READINGS=1        有 <稿件目錄>/<name>.readings.tsv（AI 讀音標註，review check 過）時一起套用（apply --readings）
#   TTS_SPEED_CHECK=0     關閉截短偵測（預設開；門檻只對 zh-TW-HsiaoChenNeural、+0% 校準過，換聲音或語速要重新校準）
#   TTS_RETRIES=3、TTS_BACKOFF=5   截短重試次數與退避秒數（5、10、20 s）
#   TTS_KEEP_FAILED=1     重試前把異常的 mp3／srt／檢查結果複製到 <輸出>/failed/<name>-<第幾次>/
#   TTS_WAV=1             另轉成 48 kHz mono PCM wav（並刪 mp3）
#   TTS_POLYPHONE_PYTHON  python 執行檔（預設 python3，沒有就 python）
#   TTS_POLYPHONE_EDGE_GAP=0.5、TTS_POLYPHONE_EDGE_STOP=6   edge-tts 配速（1.2.1；與 verify、media 共用 polyphone.py 的配速層）：
#                         相鄰兩次請求最短間隔秒數；失敗自動放慢；連續這麼多次失敗就停下（服務暫時擋下，exit 3）
# exit：0 成功；2 用法錯誤；3 截短重試後仍異常（或 edge-tts 一直失敗）；4 詞表、字幕還原或字幕檢查失敗（不要重試：重試結果一樣）
set -euo pipefail
# 交給原生 Windows 程式（edge-tts、ffmpeg、python）的路徑先轉成 C:/… 形式（Git Bash 設了 MSYS_NO_PATHCONV=1 時不會自動轉）
wp() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE="$HERE/../../scripts/polyphone.py"
SRC=${1:-}; OUT_DIR=${2:-}
if [ -z "$SRC" ] || [ -z "$OUT_DIR" ]; then
  echo "用法：tts-edge.sh <稿件目錄 | 稿件.txt> <輸出目錄> [voice] [rate]" >&2; exit 2
fi
VOICE=${3:-zh-TW-HsiaoChenNeural}; RATE=${4:-+0%}
RETRIES=${TTS_RETRIES:-3}; BACKOFF=${TTS_BACKOFF:-5}; KEEP=${TTS_KEEP_FAILED:-0}; POLY=${TTS_POLYPHONE:-1}
SPEED=${TTS_SPEED_CHECK:-1}; WAV=${TTS_WAV:-0}; READINGS=${TTS_READINGS:-0}
SCOPE=${TTS_SCOPE-edge-tts:$VOICE}
PYBIN=${TTS_POLYPHONE_PYTHON:-}
if [ -z "$PYBIN" ]; then if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys' >/dev/null 2>&1; then PYBIN=python3; else PYBIN=python; fi; fi
py() { "$PYBIN" -X utf8 -I -B "$@"; }
core() {
  local args=()
  if [ -n "${TTS_LEXICON:-}" ]; then args+=(--lexicon "$(wp "$TTS_LEXICON")"); fi
  py "$(wp "$CORE")" ${args[@]+"${args[@]}"} "$@"
}
command -v edge-tts >/dev/null 2>&1 || { echo "  ✖ 找不到 edge-tts（例 uv tool install edge-tts）" >&2; exit 2; }
if [ "$SPEED" != 0 ] || [ "$WAV" = 1 ]; then
  command -v ffprobe >/dev/null 2>&1 || { echo "  ✖ 截短偵測（TTS_SPEED_CHECK）或轉 wav 要 ffmpeg／ffprobe；不要就設 TTS_SPEED_CHECK=0" >&2; exit 2; }
fi
if [ -d "$SRC" ]; then
  FILES=()
  for f in "$SRC"/*.txt; do case "$f" in *.tts.txt) ;; *) [ -f "$f" ] && FILES+=("$f") ;; esac; done
  [ "${#FILES[@]}" -gt 0 ] || { echo "  ✖ $SRC 沒有 *.txt" >&2; exit 2; }
else
  [ -f "$SRC" ] || { echo "  ✖ 找不到 $SRC" >&2; exit 2; }
  FILES=("$SRC")
fi
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR/durations.tsv"
PACE_STATE="$OUT_DIR/.edge-pace.json"   # 配速狀態（1.2.1；這一批合成共用，跑完刪掉）
rm -f "$PACE_STATE"; trap 'rm -f "$PACE_STATE"' EXIT
pace() { py "$(wp "$CORE")" edge-pace "$1" --state "$(wp "$PACE_STATE")"; }
synth() {  # synth <送 edge-tts 的文字檔> <name>：先等配速層放行，再回報結果；連續失敗達門檻 → return 75
  pace wait || return 1
  if edge-tts --voice "$VOICE" --rate="$RATE" --file "$(wp "$1")" --write-media "$(wp "$OUT_DIR/$2.mp3")" --write-subtitles "$(wp "$OUT_DIR/$2.srt")"; then
    pace ok; return 0
  fi
  pace fail || return 75
  return 1
}
for f in "${FILES[@]}"; do
  n=$(basename "$f" .txt)
  src="$f"
  if [ "$POLY" != 0 ]; then
    extra=()
    if [ -n "$SCOPE" ]; then extra+=(--engine "$SCOPE"); fi
    rd="$(dirname "$f")/$n.readings.tsv"
    if [ "$READINGS" = 1 ] && [ -f "$rd" ]; then extra+=(--readings "$(wp "$rd")"); fi
    map="$(core apply --mode substitute ${extra[@]+"${extra[@]}"} "$(wp "$f")" "$(wp "$OUT_DIR/$n.tts.txt")")" ||
      { echo "  ✖ $n：polyphone.py apply 失敗：$map" >&2; exit 4; }
    if cmp -s "$f" "$OUT_DIR/$n.tts.txt"; then
      rm -f "$OUT_DIR/$n.tts.txt"
    else
      src="$OUT_DIR/$n.tts.txt"
      echo "  ⓘ $n：破音字替換 $(printf '%s\n' "$map" | awk -F'\t' 'NF >= 3 {printf "%s%s→%s", (k++ ? "、" : ""), $2, $3}')" >&2
    fi
  fi
  try=0
  while :; do
    src_rc=0; synth "$src" "$n" || src_rc=$?
    if [ "$src_rc" = 75 ]; then
      rm -f "$OUT_DIR/$n.mp3" "$OUT_DIR/$n.srt" "$PACE_STATE"
      echo "  ✖ $n：edge-tts 連續失敗，服務暫時擋下（或網路不穩），已停下；稍後重跑（間隔可用 TTS_POLYPHONE_EDGE_GAP 調大）" >&2
      exit 3
    fi
    if [ "$src_rc" = 0 ]; then
      if [ "$src" != "$f" ]; then
        r="$(core restore-subs "$(wp "$OUT_DIR/$n.srt")" "$(wp "$f")" "$(wp "$src")")" ||
          { echo "  ✖ $n：字幕還原失敗：$r" >&2; exit 4; }
      fi
      if [ "$POLY" != 0 ]; then
        c="$(core check "$(wp "$OUT_DIR/$n.srt")")" || { echo "  ✖ $n：字幕仍含替換字詞：$c" >&2; exit 4; }
      fi
      d=-
      if [ "$SPEED" != 0 ] || [ "$WAV" = 1 ]; then
        d="$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$(wp "$OUT_DIR/$n.mp3")")" || d=0
      fi
      if [ "$SPEED" = 0 ]; then break; fi
      chk="$(py "$(wp "$HERE/speed-check.py")" page "$(wp "$f")" "${d:-0}" "$(wp "$OUT_DIR/$n.srt")")" && break
    else
      chk="edge-tts 失敗"
    fi
    if [ "$KEEP" = 1 ]; then
      keep="$OUT_DIR/failed/$n-$((try + 1))"
      mkdir -p "$keep"
      for x in mp3 srt tts.txt; do if [ -f "$OUT_DIR/$n.$x" ]; then cp -f "$OUT_DIR/$n.$x" "$keep/"; fi; done
      printf '%s\n' "$chk" > "$keep/check.txt"
      echo "  ⓘ $n：異常檔已保留在 $keep/" >&2
    fi
    rm -f "$OUT_DIR/$n.mp3" "$OUT_DIR/$n.srt"
    if [ "$try" -ge "$RETRIES" ]; then
      echo "  ✖ $n：重試 $RETRIES 次仍異常：$chk" >&2
      exit 3
    fi
    try=$((try + 1)); wait_s=$((BACKOFF * (1 << (try - 1))))
    echo "  ⚠ $n：$chk；${wait_s}s 後重試（$try／$RETRIES）" >&2
    sleep "$wait_s"
  done
  if [ "$WAV" = 1 ]; then
    ffmpeg -nostdin -v error -y -i "$(wp "$OUT_DIR/$n.mp3")" -ar 48000 -ac 1 -c:a pcm_s16le "$(wp "$OUT_DIR/$n.wav")" && rm -f "$OUT_DIR/$n.mp3"
  fi
  rm -f "$OUT_DIR/$n.tts.txt"
  printf '%s\t%s\n' "$n" "$d"
done | tee "$OUT_DIR/durations.tsv.tmp"
mv "$OUT_DIR/durations.tsv.tmp" "$OUT_DIR/durations.tsv"
