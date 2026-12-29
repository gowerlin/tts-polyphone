#!/usr/bin/env bash
# tts-polyphone：Azure AI Speech（REST）合成，bash 版（選用；Windows 建議用 tts-azure.ps1）
# 用法：adapters/azure/tts-azure.sh <稿件目錄 | 稿件.txt> <輸出目錄> [voice] [--dry-run]
#   每份稿件：polyphone.py apply --mode ssml-sapi → <name>.ssml → POST …/cognitiveservices/v1 → <name>.wav；字幕用原文另產（polyphone.py subs，估計時間）
# 環境變數：AZURE_SPEECH_KEY／AZURE_SPEECH_REGION（優先）；TTS_LEXICON（專案詞表）；TTS_READINGS=1（套 <name>.readings.tsv）；
#   TTS_RATE、TTS_PITCH、TTS_SENTENCE_BREAK、TTS_LEXICON_URI（SSML 選項）；TTS_OUTPUT_FORMAT（預設 riff-24khz-16bit-mono-pcm）；
#   TTS_AZURE_ENDPOINT（改端點）；TTS_POLYPHONE_PYTHON
# 金鑰：環境變數 → 共用區（set-azure-key.sh 存的；Windows 不讀）→ 互動輸入並選「1 儲存／2 僅此次使用」；非互動找不到 → exit 5。
#   金鑰經 curl --config -（stdin）傳入，不出現在命令列參數；不寫 log 或暫存檔。--dry-run 不讀金鑰、不連網。⚠️ 會產生 Azure 費用。
# exit：0 成功；2 用法錯誤；3 HTTP 錯誤；4 產 SSML 或字幕失敗；5 找不到金鑰且非互動
set -euo pipefail
wp() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL="$(cd "$HERE/../.." && pwd)"
. "$SKILL/scripts/azure-key-store.sh"
CORE="$SKILL/scripts/polyphone.py"
DRY=0; POS=()
for x in "$@"; do if [ "$x" = "--dry-run" ]; then DRY=1; else POS+=("$x"); fi; done
SRC=${POS[0]:-}; OUT_DIR=${POS[1]:-}; VOICE=${POS[2]:-zh-TW-HsiaoChenNeural}
[ -n "$SRC" ] && [ -n "$OUT_DIR" ] || { echo "用法：tts-azure.sh <稿件目錄 | 稿件.txt> <輸出目錄> [voice] [--dry-run]" >&2; exit 2; }
FMT=${TTS_OUTPUT_FORMAT:-riff-24khz-16bit-mono-pcm}
PYBIN=${TTS_POLYPHONE_PYTHON:-}
if [ -z "$PYBIN" ]; then if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys' >/dev/null 2>&1; then PYBIN=python3; else PYBIN=python; fi; fi
core() { local a=(); [ -n "${TTS_LEXICON:-}" ] && a+=(--lexicon "$(wp "$TTS_LEXICON")"); "$PYBIN" -X utf8 -I -B "$(wp "$CORE")" ${a[@]+"${a[@]}"} "$@"; }
if [ -d "$SRC" ]; then
  FILES=(); for f in "$SRC"/*.txt; do case "$f" in *.tts.txt) ;; *) [ -f "$f" ] && FILES+=("$f") ;; esac; done
else FILES=("$SRC"); fi
[ "${#FILES[@]}" -gt 0 ] && [ -f "${FILES[0]}" ] || { echo "ERR 找不到稿件：$SRC" >&2; exit 2; }
mkdir -p "$OUT_DIR"
for f in "${FILES[@]}"; do
  n=$(basename "$f" .txt); opt=(--voice "$VOICE")
  [ -n "${TTS_RATE:-}" ] && opt+=("--rate=$TTS_RATE"); [ -n "${TTS_PITCH:-}" ] && opt+=("--pitch=$TTS_PITCH")
  [ -n "${TTS_SENTENCE_BREAK:-}" ] && opt+=(--sentence-break "$TTS_SENTENCE_BREAK"); [ -n "${TTS_LEXICON_URI:-}" ] && opt+=(--lexicon-uri "$TTS_LEXICON_URI")
  rd="$(dirname "$f")/$n.readings.tsv"; [ "${TTS_READINGS:-0}" = 1 ] && [ -f "$rd" ] && opt+=(--readings "$(wp "$rd")")
  core apply --mode ssml-sapi "${opt[@]}" "$(wp "$f")" "$(wp "$OUT_DIR/$n.ssml")" >/dev/null || { echo "ERR $n：產 SSML 失敗" >&2; exit 4; }
done
REG="${AZURE_SPEECH_REGION:-$(tts_stored_region)}"; REG="${REG:-$TTS_DEFAULT_REGION}"
url() { if [ -n "${TTS_AZURE_ENDPOINT:-}" ]; then printf '%s/cognitiveservices/v1' "${TTS_AZURE_ENDPOINT%/}"; else printf 'https://%s.tts.speech.microsoft.com/cognitiveservices/v1' "$1"; fi; }
if [ "$DRY" = 1 ]; then
  echo "DRY-RUN 不連網、不讀金鑰。"
  echo "POST $(url "$REG")"
  echo "  Ocp-Apim-Subscription-Key: $(tts_key_source_label)"
  echo "  Content-Type: application/ssml+xml; charset=utf-8"; echo "  X-Microsoft-OutputFormat: $FMT"; echo "  User-Agent: tts-polyphone"
  for f in "${FILES[@]}"; do n=$(basename "$f" .txt); echo "--- $n.ssml → $n.wav"; cat "$OUT_DIR/$n.ssml"; done
  exit 0
fi
command -v curl >/dev/null 2>&1 || { echo "ERR 要 curl" >&2; exit 2; }
rc=0; tts_resolve_key "${AZURE_SPEECH_REGION:-}" || rc=$?
if [ "$rc" = "$TTS_NO_KEY_EXIT" ]; then echo "$TTS_NO_KEY_MESSAGE"; exit "$TTS_NO_KEY_EXIT"; elif [ "$rc" != 0 ]; then exit 2; fi
U="$(url "$TTS__REGION")"
for f in "${FILES[@]}"; do
  n=$(basename "$f" .txt)
  code=$(printf 'header = "Ocp-Apim-Subscription-Key: %s"\n' "$TTS__KEY" | curl -sS --config - -X POST "$U" \
    -H "Content-Type: application/ssml+xml; charset=utf-8" -H "X-Microsoft-OutputFormat: $FMT" -H "User-Agent: tts-polyphone" \
    --data-binary "@$(wp "$OUT_DIR/$n.ssml")" -o "$(wp "$OUT_DIR/$n.wav")" -w '%{http_code}' --max-time 120 2>/dev/null) || code=${code:-000}
  if [ "$code" != 200 ]; then rm -f "$OUT_DIR/$n.wav"; echo "ERR $n：HTTP $code：$(tts_http_hint "$code")"; unset TTS__KEY; exit 3; fi
  sec=$("$PYBIN" -X utf8 -I -B -c 'import sys,wave; w=wave.open(sys.argv[1]); print("%.3f" % (w.getnframes()/w.getframerate()))' "$(wp "$OUT_DIR/$n.wav")" 2>/dev/null || echo 0)
  core subs "$(wp "$f")" --duration "$sec" --out "$(wp "$OUT_DIR/$n.srt")" >/dev/null || { echo "ERR $n：字幕產生失敗" >&2; exit 4; }
  printf '%s\t%s\n' "$n" "$sec"
done
unset TTS__KEY
