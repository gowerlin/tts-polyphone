<#
.SYNOPSIS
  tts-polyphone：Azure AI Speech（REST）合成——稿件 → SSML（命中處包 <phoneme alphabet="sapi" ph="注音">）→ wav ＋ 估計時間的 srt

.DESCRIPTION
  每份稿件 <name>.txt：
    1. polyphone.py apply --mode ssml-sapi 產生 <輸出>/<name>.ssml（詞表四層合併；-UseReadings 時一併套用 <name>.readings.tsv 的 AI 讀音標註）
    2. POST https://<區域>.tts.speech.microsoft.com/cognitiveservices/v1 → <輸出>/<name>.wav
    3. 字幕用原文另產（REST 不回字幕，不必還原）：polyphone.py subs 依字數比例估時間 → <name>.srt（估計值）
  金鑰與區域讀取順序：環境變數 AZURE_SPEECH_KEY／AZURE_SPEECH_REGION → 共用區（set-azure-key 存的 DPAPI 檔）→
  互動輸入（不顯示），再選「1 儲存（DPAPI 加密存到共用區）／2 僅此次使用（不寫任何檔）」，預設 2。
  非互動（agent 的工具呼叫、CI、管線）找不到金鑰 → 立刻 exit 5，不等輸入。
  金鑰只在記憶體裡（送 HTTP 標頭時才解出），不寫進 log、暫存檔或命令列參數；-DryRun 不讀金鑰也不連網。
  ⚠️ 會產生 Azure 費用（依字元數計費）；先用 -DryRun 看要送的內容。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tts-azure.ps1 -Source text\ -OutDir out\ -DryRun
  powershell -ExecutionPolicy Bypass -File tts-azure.ps1 -Source text\p10.txt -OutDir out\ -Voice zh-TW-YunJheNeural -Rate -5%
  exit：0 成功；2 用法錯誤；3 HTTP 錯誤（印狀態碼與原因）；4 polyphone.py 產 SSML 失敗；5 找不到金鑰且非互動
#>
param(
    [Parameter(Mandatory = $true)][string]$Source,
    [Parameter(Mandatory = $true)][string]$OutDir,
    [string]$Voice = 'zh-TW-HsiaoChenNeural',
    [string]$Rate = '',
    [string]$Pitch = '',
    [string]$SentenceBreak = '',
    [string]$Lexicon = '',
    [string]$LexiconUri = '',
    [switch]$UseReadings,
    [string]$Status = 'confirmed-wrong',
    [string]$OutputFormat = 'riff-24khz-16bit-mono-pcm',
    [string]$Region = '',
    [string]$Endpoint = '',
    [switch]$NoSubtitles,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }
$skill = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
. (Join-Path $skill 'scripts\azure-key-store.ps1')
$core = Join-Path $skill 'scripts\polyphone.py'

function Get-TtsPython {
    if ($env:TTS_POLYPHONE_PYTHON) { return $env:TTS_POLYPHONE_PYTHON }
    foreach ($c in @('python3', 'python', 'py')) { if (Get-Command $c -ErrorAction SilentlyContinue) { return $c } }
    throw '找不到 python（設 TTS_POLYPHONE_PYTHON 指定）'
}
function Read-Utf8 { param([string]$Path) [IO.File]::ReadAllText($Path, (New-Object Text.UTF8Encoding $false)) }
function Get-WavSeconds {
    param([string]$Path)
    $b = [IO.File]::ReadAllBytes($Path)
    if ($b.Length -lt 44) { return 0 }
    $byteRate = [BitConverter]::ToInt32($b, 28)
    if ($byteRate -le 0) { return 0 }
    $i = 12
    while ($i + 8 -le $b.Length) {
        $id = [Text.Encoding]::ASCII.GetString($b, $i, 4); $sz = [BitConverter]::ToInt32($b, $i + 4)
        if ($id -eq 'data') { return [double][Math]::Min($sz, $b.Length - $i - 8) / $byteRate }
        $i += 8 + $sz
    }
    return 0
}

# 稿件清單
if (Test-Path -LiteralPath $Source -PathType Container) {
    $files = @(Get-ChildItem -LiteralPath $Source -Filter '*.txt' | Where-Object { $_.Name -notlike '*.tts.txt' } | Sort-Object Name)
} elseif (Test-Path -LiteralPath $Source -PathType Leaf) {
    $files = @(Get-Item -LiteralPath $Source)
} else { Write-Output "ERR 找不到 $Source"; exit 2 }
if ($files.Count -eq 0) { Write-Output "ERR $Source 沒有 *.txt"; exit 2 }
if (-not (Test-Path -LiteralPath $OutDir)) { New-Item -ItemType Directory -Path $OutDir -Force | Out-Null }
$py = Get-TtsPython

# 1. 產生 SSML（不需要金鑰）
$jobs = @()
foreach ($f in $files) {
    $n = [IO.Path]::GetFileNameWithoutExtension($f.Name)
    $ssml = Join-Path $OutDir "$n.ssml"
    $args_ = @('-X', 'utf8', '-I', '-B', $core)
    if ($Lexicon) { $args_ += @('--lexicon', $Lexicon) }
    $args_ += @('apply', '--mode', 'ssml-sapi', '--status', $Status, '--voice', $Voice)
    if ($Rate) { $args_ += @("--rate=$Rate") }
    if ($Pitch) { $args_ += @("--pitch=$Pitch") }
    if ($SentenceBreak) { $args_ += @('--sentence-break', $SentenceBreak) }
    if ($LexiconUri) { $args_ += @('--lexicon-uri', $LexiconUri) }
    $rd = Join-Path $f.DirectoryName "$n.readings.tsv"
    if ($UseReadings -and (Test-Path -LiteralPath $rd)) { $args_ += @('--readings', $rd) }
    $args_ += @($f.FullName, $ssml)
    $map = & $py @args_ 2>&1
    if ($LASTEXITCODE -ne 0) { Write-Output "ERR $n：polyphone.py 產 SSML 失敗：$($map -join ' ')"; exit 4 }
    $cnt = @($map | Where-Object { "$_" -match "^\d+`t" }).Count
    [Console]::Error.WriteLine("  ⓘ ${n}：SSML phoneme $cnt 處")
    $jobs += @{ Name = $n; Txt = $f.FullName; Ssml = $ssml }
}

$credRegion = $Region
if (-not $credRegion -and $env:AZURE_SPEECH_REGION) { $credRegion = $env:AZURE_SPEECH_REGION }
if (-not $credRegion) { $credRegion = Get-TtsStoredRegion }
if (-not $credRegion) { $credRegion = $script:TtsDefaultRegion }

if ($DryRun) {
    $url = if ($Endpoint) { $Endpoint.TrimEnd('/') + '/cognitiveservices/v1' } else { "https://$credRegion.tts.speech.microsoft.com/cognitiveservices/v1" }
    Write-Output "DRY-RUN 不連網、不讀金鑰。"
    Write-Output "POST $url"
    Write-Output "  Ocp-Apim-Subscription-Key: $(Get-TtsKeySourceLabel)"
    Write-Output "  Content-Type: application/ssml+xml; charset=utf-8"
    Write-Output "  X-Microsoft-OutputFormat: $OutputFormat"
    Write-Output "  User-Agent: tts-polyphone"
    foreach ($j in $jobs) {
        Write-Output "--- $($j.Name).ssml → $($j.Name).wav"
        Write-Output (Read-Utf8 $j.Ssml)
    }
    exit 0
}

# 2. 金鑰（環境變數 → 共用區 → 互動輸入）
try {
    $cred = Resolve-TtsAzureCredential -Region $Region
} catch {
    if ($_.Exception.Message -eq 'TTS_NO_KEY') { Write-Output $script:TtsNoKeyMessage; exit $script:TtsNoKeyExit }
    Write-Output "ERR $($_.Exception.Message)"; exit 2
}
$url = if ($Endpoint) { $Endpoint.TrimEnd('/') + '/cognitiveservices/v1' } else { "https://$($cred.Region).tts.speech.microsoft.com/cognitiveservices/v1" }

foreach ($j in $jobs) {
    $wav = Join-Path $OutDir "$($j.Name).wav"
    $body = [Text.Encoding]::UTF8.GetBytes((Read-Utf8 $j.Ssml))
    try {
        Invoke-TtsWithPlainKey -Key $cred.Key -Action {
            param($k)
            $h = @{ 'Ocp-Apim-Subscription-Key' = $k; 'X-Microsoft-OutputFormat' = $OutputFormat; 'User-Agent' = 'tts-polyphone' }
            Invoke-WebRequest -Method Post -Uri $url -Headers $h -ContentType 'application/ssml+xml; charset=utf-8' -Body $body -OutFile $wav -UseBasicParsing -TimeoutSec 120 | Out-Null
        } | Out-Null
    } catch {
        $st = Get-TtsHttpStatus $_
        Write-Output ("ERR {0}：HTTP {1}：{2}" -f $j.Name, $(if ($st) { $st } else { '-' }), (Get-TtsHttpHint $st))
        if (Test-Path -LiteralPath $wav) { Remove-Item -LiteralPath $wav -Force }
        exit 3
    }
    $sec = Get-WavSeconds $wav
    if (-not $NoSubtitles -and $sec -gt 0) {
        $o = & $py -X utf8 -I -B $core subs $j.Txt --duration ([string]$sec) --out (Join-Path $OutDir "$($j.Name).srt") 2>&1
        if ($LASTEXITCODE -ne 0) { Write-Output "ERR $($j.Name)：字幕產生失敗：$($o -join ' ')"; exit 4 }
    }
    Write-Output ("{0}`t{1:0.000}" -f $j.Name, $sec)
}
exit 0
