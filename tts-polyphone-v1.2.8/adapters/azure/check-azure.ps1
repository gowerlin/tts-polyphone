<#
.SYNOPSIS
  tts-polyphone：檢查 Azure AI Speech 是否可用（金鑰、區域、權限、zh-TW 聲音、選用的合成）

.DESCRIPTION
  依序檢查，逐項印 PASS／FAIL 與 HTTP 狀態碼：
    ① 金鑰與區域能換到存取權杖：POST https://<區域>.api.cognitive.microsoft.com/sts/v1.0/issueToken（權杖不印）
    ② 語音清單：GET https://<區域>.tts.speech.microsoft.com/cognitiveservices/voices/list 回 200，且有 zh-TW 聲音（列出名稱）
    ③ 選用 -Synth：合成一句含 <phoneme alphabet="sapi"> 的極短 SSML（「第一行」），回 200 且有音訊——會產生少量費用，預設不跑
  金鑰讀取同合成腳本（環境變數 → 共用區 → 互動輸入並選「1 儲存／2 僅此次使用」）；非互動找不到金鑰 → exit 5。
  任何輸出都不含金鑰或權杖；金鑰不放進命令列參數。-DryRun 只印會呼叫的端點，不讀金鑰、不連網。
  -TokenEndpoint／-TtsEndpoint 可改端點（自訂網域、主權雲，或離線測試指向本機不存在的位址）。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File check-azure.ps1
  powershell -ExecutionPolicy Bypass -File check-azure.ps1 -Synth
  exit：0 全部 PASS；1 有 FAIL；2 用法錯誤；5 找不到金鑰且非互動
#>
param(
    [string]$Region = '',
    [switch]$Synth,
    [string]$Voice = 'zh-TW-HsiaoChenNeural',
    [string]$TokenEndpoint = '',
    [string]$TtsEndpoint = '',
    [int]$TimeoutSec = 15,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }
$skill = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
. (Join-Path $skill 'scripts\azure-key-store.ps1')

function Get-Urls {
    param([string]$Reg)
    $tok = if ($TokenEndpoint) { $TokenEndpoint.TrimEnd('/') + '/sts/v1.0/issueToken' } else { "https://$Reg.api.cognitive.microsoft.com/sts/v1.0/issueToken" }
    $base = if ($TtsEndpoint) { $TtsEndpoint.TrimEnd('/') } else { "https://$Reg.tts.speech.microsoft.com" }
    return @{ Token = $tok; Voices = "$base/cognitiveservices/voices/list"; Synth = "$base/cognitiveservices/v1" }
}

$reg0 = $Region
if (-not $reg0 -and $env:AZURE_SPEECH_REGION) { $reg0 = $env:AZURE_SPEECH_REGION }
if (-not $reg0) { $reg0 = Get-TtsStoredRegion }
if (-not $reg0) { $reg0 = $script:TtsDefaultRegion }

if ($DryRun) {
    $u = Get-Urls $reg0
    Write-Output 'DRY-RUN 不連網、不讀金鑰。'
    Write-Output "金鑰：$(Get-TtsKeySourceLabel)；區域：$reg0"
    Write-Output "① POST $($u.Token)"
    Write-Output "② GET  $($u.Voices)"
    Write-Output ("③ POST {0}{1}" -f $u.Synth, $(if ($Synth) { '（-Synth：會產生少量費用）' } else { '（預設不跑；加 -Synth 才跑）' }))
    exit 0
}

try {
    $cred = Resolve-TtsAzureCredential -Region $Region
} catch {
    if ($_.Exception.Message -eq 'TTS_NO_KEY') { Write-Output $script:TtsNoKeyMessage; exit $script:TtsNoKeyExit }
    Write-Output "ERR $($_.Exception.Message)"; exit 2
}
$u = Get-Urls $cred.Region
Write-Output "Azure 檢查：區域 $($cred.Region)；金鑰來源 $($cred.Source)（不顯示）"
$fail = 0

function Show-Result {
    param([string]$Step, [bool]$Ok, [int]$Status, [string]$Detail)
    $code = if ($Status) { "HTTP $Status" } else { '連不上' }
    if ($Ok) { Write-Output "PASS $Step（$code）$Detail" }
    else { Write-Output "FAIL $Step（$code）：$(Get-TtsHttpHint $Status)$Detail"; $script:fail++ }
}

# ① 換權杖
try {
    $r = Invoke-TtsWithPlainKey -Key $cred.Key -Action {
        param($k)
        Invoke-WebRequest -Method Post -Uri $u.Token -Headers @{ 'Ocp-Apim-Subscription-Key' = $k } -Body '' -UseBasicParsing -TimeoutSec $TimeoutSec
    }
    $ok = ([int]$r.StatusCode -eq 200) -and ([string]$r.Content).Length -gt 0
    Show-Result '① 金鑰與區域換存取權杖（issueToken）' $ok ([int]$r.StatusCode) ''
} catch { Show-Result '① 金鑰與區域換存取權杖（issueToken）' $false (Get-TtsHttpStatus $_) '' }

# ② 語音清單與 zh-TW 聲音
try {
    $r = Invoke-TtsWithPlainKey -Key $cred.Key -Action {
        param($k)
        Invoke-WebRequest -Method Get -Uri $u.Voices -Headers @{ 'Ocp-Apim-Subscription-Key' = $k } -UseBasicParsing -TimeoutSec $TimeoutSec
    }
    $content = $r.Content
    if ($content -is [byte[]]) { $content = [Text.Encoding]::UTF8.GetString($content) }
    $voices = @($content | ConvertFrom-Json)
    $tw = @($voices | Where-Object { $_.Locale -eq 'zh-TW' } | ForEach-Object { $_.ShortName })
    $ok = ([int]$r.StatusCode -eq 200) -and $tw.Count -gt 0
    $detail = if ($tw.Count) { "：zh-TW 聲音 $($tw.Count) 個（$($tw -join '、')）" } else { '：沒有 zh-TW 聲音（區域不支援？）' }
    if (-not $ok -and [int]$r.StatusCode -eq 200) { Write-Output "FAIL ② 語音清單（HTTP 200）$detail"; $fail++ }
    else { Show-Result '② 語音清單（voices/list）' $ok ([int]$r.StatusCode) $detail }
} catch { Show-Result '② 語音清單（voices/list）' $false (Get-TtsHttpStatus $_) '' }

# ③ 選用：合成含 phoneme 的極短 SSML
if ($Synth) {
    $ssml = '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-TW"><voice name="' + $Voice + '"><phoneme alphabet="sapi" ph="ㄉㄧˋ ㄧ ㄏㄤˊ">第一行</phoneme></voice></speak>'
    $body = [Text.Encoding]::UTF8.GetBytes($ssml)
    try {
        $r = Invoke-TtsWithPlainKey -Key $cred.Key -Action {
            param($k)
            $h = @{ 'Ocp-Apim-Subscription-Key' = $k; 'X-Microsoft-OutputFormat' = 'riff-24khz-16bit-mono-pcm'; 'User-Agent' = 'tts-polyphone' }
            Invoke-WebRequest -Method Post -Uri $u.Synth -Headers $h -ContentType 'application/ssml+xml; charset=utf-8' -Body $body -UseBasicParsing -TimeoutSec $TimeoutSec
        }
        $len = 0
        if ($r.Content -is [byte[]]) { $len = $r.Content.Length } elseif ($r.RawContentLength) { $len = $r.RawContentLength }
        Show-Result '③ 合成含 sapi phoneme 的 SSML（第一行）' (([int]$r.StatusCode -eq 200) -and $len -gt 44) ([int]$r.StatusCode) "：音訊 $len bytes"
    } catch { Show-Result '③ 合成含 sapi phoneme 的 SSML（第一行）' $false (Get-TtsHttpStatus $_) '' }
} else {
    Write-Output 'SKIP ③ 合成（預設不跑：會產生少量費用；要檢查就加 -Synth）'
}
if ($fail) { Write-Output "RESULT: FAIL（$fail 項）"; exit 1 }
Write-Output 'RESULT: PASS'
exit 0
