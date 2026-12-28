# tts-polyphone：Azure 金鑰與區域的讀取、儲存、刪除（PowerShell 5.1 與 7 共用；由 set-azure-key.ps1、tts-azure.ps1、check-azure.ps1 dot-source）
#
# 共用區：使用者層、與 skill 安裝位置無關、Claude Code 與 Codex 兩邊安裝共用的設定目錄。
#   預設 %USERPROFILE%\.tts-polyphone\（macOS／Linux：~/.tts-polyphone/），環境變數 TTS_POLYPHONE_HOME 可改。
#   不能在 skill 安裝目錄裡（重裝會被覆蓋、打包可能帶出去），也不能在 git repo 裡。
# 金鑰一律以 DPAPI（CurrentUser）加密存檔：ConvertFrom-SecureString 不帶 -Key，只有同一台機器、同一個 Windows 使用者解得開；
#   PowerShell 5.1 與 7 讀寫同一個檔。Windows 上沒有明碼存法。區域是明碼。
# 1.2.0：scripts/azure_tts.py（Python，讀音校正工具與 polyphone.py azure 用）讀寫同一個 DPAPI 檔、同一個格式，兩邊互通。
# 讀取順序：環境變數 AZURE_SPEECH_KEY／AZURE_SPEECH_REGION → 共用區 → （互動時）請使用者輸入，再選「1 儲存／2 僅此次使用」。
# 任何情況都不印金鑰、不寫進 log、暫存檔或命令列參數；只在記憶體裡以 SecureString 保存，送 HTTP 標頭時才短暫解出。

Set-StrictMode -Version 2.0

$script:TtsDefaultRegion = 'eastasia'
$script:TtsKeyFile = 'azure-speech.key.dpapi'
$script:TtsRegionFile = 'azure-speech.region'
$script:TtsNoKeyExit = 5
$script:TtsNoKeyMessage = '找不到 Azure 金鑰：請在自己的終端機執行 set-azure-key（或直接執行合成腳本）輸入；不要把金鑰貼進對話'

function Test-TtsWindows {
    if ($PSVersionTable.PSVersion.Major -le 5) { return $true }
    return [bool]$IsWindows
}

function Get-TtsPolyphoneHome {
    $h = $env:TTS_POLYPHONE_HOME
    if (-not $h) { $h = Join-Path ([Environment]::GetFolderPath('UserProfile')) '.tts-polyphone' }
    $full = [IO.Path]::GetFullPath($h).TrimEnd('\', '/')
    $skill = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..')).TrimEnd('\', '/')
    $sep = [IO.Path]::DirectorySeparatorChar
    if ($full.Equals($skill, 'OrdinalIgnoreCase') -or $full.StartsWith($skill + $sep, 'OrdinalIgnoreCase')) {
        throw "共用區 $full 在 skill 安裝目錄裡：重裝會被覆蓋。TTS_POLYPHONE_HOME 改到安裝目錄以外"
    }
    $d = $full
    while ($d) {
        if (Test-Path -LiteralPath (Join-Path $d '.git')) { throw "共用區 $full 在 git repo（$d）裡：金鑰不能進 repo。TTS_POLYPHONE_HOME 改到 repo 以外" }
        $p = [IO.Path]::GetDirectoryName($d)
        if (-not $p -or $p -eq $d) { break }
        $d = $p
    }
    return $full
}

function Get-TtsKeyPath { Join-Path (Get-TtsPolyphoneHome) $script:TtsKeyFile }
function Get-TtsRegionPath { Join-Path (Get-TtsPolyphoneHome) $script:TtsRegionFile }

function Test-TtsAzureKeySet {
    # 只回 $true／$false，不解密、不印值
    return (Test-Path -LiteralPath (Get-TtsKeyPath))
}

function Get-TtsStoredRegion {
    $p = Get-TtsRegionPath
    if (Test-Path -LiteralPath $p) {
        $r = ([IO.File]::ReadAllText($p)).Trim()
        if ($r) { return $r }
    }
    return $null
}

function Save-TtsAzureKey {
    param([Parameter(Mandatory = $true)][Security.SecureString]$Key, [string]$Region)
    if (-not (Test-TtsWindows)) { throw 'PowerShell 版只在 Windows 用 DPAPI 加密存檔；macOS／Linux 請用 set-azure-key.sh' }
    $home_ = Get-TtsPolyphoneHome
    if (-not (Test-Path -LiteralPath $home_)) { New-Item -ItemType Directory -Path $home_ -Force | Out-Null }
    $enc = ConvertFrom-SecureString -SecureString $Key   # 不帶 -Key：DPAPI CurrentUser
    $tmp = (Get-TtsKeyPath) + '.tmp'
    [IO.File]::WriteAllText($tmp, $enc, [Text.Encoding]::ASCII)
    Move-Item -LiteralPath $tmp -Destination (Get-TtsKeyPath) -Force
    if ($Region) { [IO.File]::WriteAllText((Get-TtsRegionPath), $Region.Trim(), (New-Object Text.UTF8Encoding $false)) }
}

function Get-TtsStoredKey {
    # → SecureString 或 $null；解不開（換了機器或使用者）時回 $null 並警告
    $p = Get-TtsKeyPath
    if (-not (Test-Path -LiteralPath $p)) { return $null }
    try {
        return (ConvertTo-SecureString -String ([IO.File]::ReadAllText($p)).Trim())
    } catch {
        Write-Warning '共用區的 Azure 金鑰解不開（DPAPI 只有存檔的同一台機器、同一個 Windows 使用者解得開）：重新執行 set-azure-key'
        return $null
    }
}

function Remove-TtsAzureKey {
    foreach ($p in @((Get-TtsKeyPath), (Get-TtsRegionPath), (Join-Path (Get-TtsPolyphoneHome) 'azure-speech.voice'))) {
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force }
    }
}

function Test-TtsInteractive {
    # 非互動：stdin 不是終端機（agent 的工具呼叫、CI、管線）或 -NonInteractive
    if ([Console]::IsInputRedirected) { return $false }
    if (-not [Environment]::UserInteractive) { return $false }
    foreach ($a in [Environment]::GetCommandLineArgs()) { if ($a -match '^-noni') { return $false } }
    return $true
}

# 下面三個是讀輸入的地方（測試時可以換成測試替身）
function Read-TtsSecret { param([string]$Prompt) Read-Host -Prompt $Prompt -AsSecureString }
function Read-TtsLine { param([string]$Prompt) Read-Host -Prompt $Prompt }
function Write-TtsInfo { param([string]$Text) [Console]::Error.WriteLine($Text) }

function Read-TtsSaveChoice {
    # 「1 儲存（DPAPI 加密存到共用區）／2 僅此次使用（不寫任何檔）」，預設 2；其他值再問一次
    while ($true) {
        $c = Read-TtsLine '要不要儲存這把金鑰？ 1 儲存（DPAPI 加密存到共用區）／2 僅此次使用（不寫任何檔） [2]'
        if ($null -eq $c) { $c = '' }
        $c = $c.Trim()
        if ($c -eq '' -or $c -eq '2') { return 2 }
        if ($c -eq '1') { return 1 }
        Write-TtsInfo '請輸入 1 或 2（直接按 Enter＝2 僅此次使用）'
    }
}

function Read-TtsKeyInteractive {
    param([string]$Region)
    Write-TtsInfo "共用區：$(Get-TtsPolyphoneHome)"
    $k = Read-TtsSecret 'Azure Speech 金鑰（輸入時不顯示）'
    if ($null -eq $k -or $k.Length -eq 0) { throw '沒有輸入金鑰' }
    if (-not $Region) {
        $def = Get-TtsStoredRegion
        if (-not $def) { $def = $script:TtsDefaultRegion }
        $r = Read-TtsLine "區域（例 eastasia、japaneast、westus2） [$def]"
        if ($null -eq $r -or -not $r.Trim()) { $r = $def }
        $Region = $r.Trim()
    }
    return @{ Key = $k; Region = $Region }
}

function Resolve-TtsAzureCredential {
    # → @{ Key = SecureString; Region = 字串; Source = env|store|prompt|prompt-saved }
    # 找不到金鑰且非互動 → 丟出 TTS_NO_KEY（呼叫端印 $script:TtsNoKeyMessage、exit 5）
    param([string]$Region)
    $reg = $Region
    if (-not $reg -and $env:AZURE_SPEECH_REGION) { $reg = $env:AZURE_SPEECH_REGION }
    if ($env:AZURE_SPEECH_KEY) {
        if (-not $reg) { $reg = Get-TtsStoredRegion }
        if (-not $reg) { $reg = $script:TtsDefaultRegion }
        return @{ Key = (ConvertTo-SecureString -String $env:AZURE_SPEECH_KEY -AsPlainText -Force); Region = $reg; Source = 'env' }
    }
    $k = Get-TtsStoredKey
    if ($null -ne $k) {
        if (-not $reg) { $reg = Get-TtsStoredRegion }
        if (-not $reg) { $reg = $script:TtsDefaultRegion }
        return @{ Key = $k; Region = $reg; Source = 'store' }
    }
    if (-not (Test-TtsInteractive)) { throw 'TTS_NO_KEY' }
    $in = Read-TtsKeyInteractive -Region $reg
    $choice = Read-TtsSaveChoice
    if ($choice -eq 1) {
        Save-TtsAzureKey -Key $in.Key -Region $in.Region
        Write-TtsInfo "已用 DPAPI 加密存到 $(Get-TtsKeyPath)（區域 $($in.Region)）"
        return @{ Key = $in.Key; Region = $in.Region; Source = 'prompt-saved' }
    }
    Write-TtsInfo '僅此次使用：金鑰只在記憶體裡，沒有寫任何檔'
    return @{ Key = $in.Key; Region = $in.Region; Source = 'prompt' }
}

function Get-TtsKeySourceLabel {
    # dry-run 用：只說金鑰從哪裡來（不解密、不印值）
    if ($env:AZURE_SPEECH_KEY) { return '環境變數 AZURE_SPEECH_KEY（已設定，不顯示）' }
    if (Test-TtsAzureKeySet) { return "共用區 $(Get-TtsKeyPath)（DPAPI，已設定，不顯示）" }
    return '未設定（實際執行時會請你輸入，並問要不要儲存）'
}

function Invoke-TtsWithPlainKey {
    # 只在這個 scriptblock 執行期間解出明碼金鑰，結束就清掉
    param([Security.SecureString]$Key, [scriptblock]$Action)
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Key)
    try {
        $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
        return (& $Action $plain)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        $plain = $null
    }
}

function Get-TtsHttpStatus {
    # 從 Invoke-WebRequest 的例外取出 HTTP 狀態碼（5.1 與 7 不同）；連不上 → 0
    param($ErrorRecord)
    $resp = $null
    try { $resp = $ErrorRecord.Exception.Response } catch { $resp = $null }
    if ($null -eq $resp) { return 0 }
    try { return [int]$resp.StatusCode } catch { return 0 }
}

function Get-TtsHttpHint {
    param([int]$Status)
    switch ($Status) {
        0 { return '連不上服務：區域名稱錯（主機不存在）、網路或 proxy 問題' }
        400 { return '請求格式錯：SSML 不合法（zh-TW 的 phoneme 要用注音，不能用拼音）或標頭太長' }
        401 { return '金鑰錯，或金鑰與區域不符：在 Azure 入口網站的 Speech 資源「金鑰與端點」確認金鑰與區域，再執行 set-azure-key' }
        403 { return '沒有權限：資源已停用、訂用帳戶有限制、或區域與資源不符；確認資源狀態與區域' }
        404 { return '找不到端點：區域名稱錯（例 eastasia 拼錯），或這個區域沒有該服務' }
        415 { return 'Content-Type 錯：要是 application/ssml+xml' }
        429 { return '額度或速率超過：免費層（F0）每月額度用完或呼叫太快；等一下再試，或升級定價層' }
        default {
            if ($Status -ge 500) { return '服務端錯誤：稍後再試' }
            return '其他錯誤'
        }
    }
}
