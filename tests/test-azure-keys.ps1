<#
  tts-polyphone 測試：Azure 金鑰（DPAPI 存→讀→刪、PowerShell 5.1／7 互讀、環境變數優先、互動輸入與「儲存／僅此次使用」、
  非互動立即結束）與 Azure 腳本離線行為（dry-run、端點指向本機不存在的位址、輸出不含金鑰）。
  只用假金鑰與暫存共用區；不連 Azure、不讀寫真實的 ~/.tts-polyphone/。
  用法：pwsh -NoProfile -File test-azure-keys.ps1 -Skill <版本目錄> -Tmp <暫存目錄>
  （-Op 是內部用：子行程在指定的 PowerShell 版本裡執行單一步驟）
#>
param([string]$Skill, [string]$Tmp, [string]$Op = '')
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }
$Fake = 'TEST-KEY-0000'
$Fake2 = 'TEST-KEY-0001'

if ($Op) {
    . (Join-Path $Skill 'scripts\azure-key-store.ps1')
    switch ($Op) {
        'save' { Save-TtsAzureKey -Key (ConvertTo-SecureString $env:TTS_TEST_FAKE -AsPlainText -Force) -Region 'eastasia'; 'SAVED' }
        'read' {
            $k = Get-TtsStoredKey
            if ($null -eq $k) { 'NOKEY' } else {
                $p = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($k))
                if ($p -eq $env:TTS_TEST_FAKE) { 'MATCH' } else { 'NOMATCH' }
            }
        }
        'remove' { Remove-TtsAzureKey; 'REMOVED' }
        'status' { if (Test-TtsAzureKeySet) { 'SET' } else { 'UNSET' } }
        'version' { $PSVersionTable.PSVersion.Major }
    }
    exit 0
}

$results = New-Object System.Collections.Generic.List[string]
$fails = 0
function Assert-That([string]$Name, [bool]$Ok, [string]$Detail = '') {
    if ($Ok) { $script:results.Add("PASS $Name") } else { $script:results.Add("FAIL $Name $Detail"); $script:fails++ }
}
function Invoke-Child([string]$Exe, [string[]]$ArgList, [hashtable]$Env = @{}) {
    # 子行程：stdin 重導（＝非互動），回傳 @{ Code; Out }
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = $Exe
    $psi.Arguments = ($ArgList | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }) -join ' '
    $psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $psi.StandardOutputEncoding = [Text.Encoding]::UTF8; $psi.StandardErrorEncoding = [Text.Encoding]::UTF8
    foreach ($k in @('AZURE_SPEECH_KEY', 'AZURE_SPEECH_REGION')) { if ($psi.EnvironmentVariables.ContainsKey($k)) { $psi.EnvironmentVariables.Remove($k) } }
    # 從 pwsh 7 叫 Windows PowerShell 5.1 時要清掉 PSModulePath（否則 5.1 載到 7 的模組，ConvertTo-SecureString 等會失敗）
    if ($Exe -eq $script:pw5 -and $psi.EnvironmentVariables.ContainsKey('PSModulePath')) { $psi.EnvironmentVariables.Remove('PSModulePath') }
    $psi.EnvironmentVariables['TTS_POLYPHONE_HOME'] = $script:Home_
    foreach ($k in $Env.Keys) { $psi.EnvironmentVariables[$k] = $Env[$k] }
    $p = [Diagnostics.Process]::Start($psi)
    $p.StandardInput.Close()
    $o = $p.StandardOutput.ReadToEndAsync(); $e = $p.StandardError.ReadToEndAsync()
    $done = $p.WaitForExit(60000)
    if (-not $done) { $p.Kill(); return @{ Code = -1; Out = 'TIMEOUT' } }
    return @{ Code = $p.ExitCode; Out = ($o.Result + $e.Result) }
}
$pw7 = (Get-Command pwsh).Source
$pw5 = (Get-Command powershell).Source
$self = $MyInvocation.MyCommand.Path
$Home_ = Join-Path $Tmp 'home'
if (Test-Path $Home_) { Remove-Item $Home_ -Recurse -Force }
$allOut = New-Object System.Text.StringBuilder

function Step([string]$Exe, [string]$OpName) {
    $r = Invoke-Child $Exe @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $self, '-Skill', $Skill, '-Tmp', $Tmp, '-Op', $OpName) @{ TTS_TEST_FAKE = $Fake }
    [void]$script:allOut.Append($r.Out)
    return $r.Out.Trim()
}

# 1. 版本
Assert-That 'pwsh 是 7.x' ((Step $pw7 'version') -match '^7') ''
Assert-That 'powershell 是 5.1' ((Step $pw5 'version') -eq '5') ''

# 2. 7 存 → 5.1 讀 → 5.1 刪；5.1 存 → 7 讀 → 7 刪
Assert-That '7 存' ((Step $pw7 'save') -eq 'SAVED')
$keyFile = Join-Path $Home_ 'azure-speech.key.dpapi'
$raw = [IO.File]::ReadAllBytes($keyFile)
$txt = [Text.Encoding]::ASCII.GetString($raw)
$plainA = [Text.Encoding]::ASCII.GetBytes($Fake); $plainW = [Text.Encoding]::Unicode.GetBytes($Fake)
function Test-Contains([byte[]]$Hay, [byte[]]$Needle) { ([BitConverter]::ToString($Hay)).Contains([BitConverter]::ToString($Needle)) }
Assert-That '存檔不含明碼（ASCII、UTF-16）' (-not (Test-Contains $raw $plainA) -and -not (Test-Contains $raw $plainW))
Assert-That '存檔是 DPAPI 十六進位（01000000d08c9ddf 開頭）' ($txt -match '^01000000d08c9ddf[0-9a-f]+$') $txt.Substring(0, [Math]::Min(16, $txt.Length))
Assert-That '5.1 讀到 7 存的金鑰' ((Step $pw5 'read') -eq 'MATCH')
Assert-That 'status＝SET' ((Step $pw5 'status') -eq 'SET')
Assert-That '5.1 刪' ((Step $pw5 'remove') -eq 'REMOVED')
Assert-That '刪後 status＝UNSET' ((Step $pw7 'status') -eq 'UNSET')
Assert-That '5.1 存' ((Step $pw5 'save') -eq 'SAVED')
Assert-That '7 讀到 5.1 存的金鑰' ((Step $pw7 'read') -eq 'MATCH')
Assert-That '7 刪' ((Step $pw7 'remove') -eq 'REMOVED')

# 3. 讀取順序、互動輸入（測試替身）、儲存／僅此次使用
$env:TTS_POLYPHONE_HOME = $Home_
Remove-Item Env:AZURE_SPEECH_KEY -ErrorAction SilentlyContinue
Remove-Item Env:AZURE_SPEECH_REGION -ErrorAction SilentlyContinue
. (Join-Path $Skill 'scripts\azure-key-store.ps1')
function Get-Plain($s) { [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)) }
$script:answers = New-Object System.Collections.Queue
$script:secretCalls = 0
function Test-TtsInteractive { $true }
function Read-TtsSecret { param([string]$Prompt) $script:secretCalls++; ConvertTo-SecureString $Fake2 -AsPlainText -Force }
function Read-TtsLine { param([string]$Prompt) if ($script:answers.Count) { $script:answers.Dequeue() } else { '' } }
function Write-TtsInfo { param([string]$Text) [void]$script:allOut.AppendLine($Text) }

# 3a. 預設（Enter）＝2 僅此次使用：不寫檔
$script:answers.Clear(); $script:answers.Enqueue(''); $script:answers.Enqueue('')
$c = Resolve-TtsAzureCredential
Assert-That '互動：Enter＝僅此次使用，來源 prompt' ($c.Source -eq 'prompt' -and (Get-Plain $c.Key) -eq $Fake2 -and $c.Region -eq 'eastasia')
Assert-That '互動：僅此次使用不寫任何檔' (-not (Test-Path $Home_) -or @(Get-ChildItem $Home_ -File).Count -eq 0)
# 3b. 輸入其他值會再問一次，之後選 2
$script:answers.Clear(); foreach ($x in @('japaneast', 'x', '3', '2')) { $script:answers.Enqueue($x) }
$c = Resolve-TtsAzureCredential
Assert-That '互動：其他值再問、選 2、區域照輸入' ($c.Source -eq 'prompt' -and $c.Region -eq 'japaneast' -and $script:answers.Count -eq 0)
Assert-That '互動：選 2 仍不寫檔' (-not (Test-Path (Join-Path $Home_ 'azure-speech.key.dpapi')))
# 3c. 選 1＝儲存：寫成 DPAPI 檔
$script:answers.Clear(); foreach ($x in @('', '1')) { $script:answers.Enqueue($x) }
$c = Resolve-TtsAzureCredential
$saved = Join-Path $Home_ 'azure-speech.key.dpapi'
Assert-That '互動：選 1 儲存，來源 prompt-saved' ($c.Source -eq 'prompt-saved')
Assert-That '互動：選 1 寫成 DPAPI 檔、不含明碼' ((Test-Path $saved) -and ([IO.File]::ReadAllText($saved) -match '^01000000d08c9ddf') -and -not (Test-Contains ([IO.File]::ReadAllBytes($saved)) ([Text.Encoding]::ASCII.GetBytes($Fake2))))
# 3d. 共用區已有金鑰時不問
$script:secretCalls = 0; $script:answers.Clear()
$c = Resolve-TtsAzureCredential
Assert-That '共用區有金鑰：不問、來源 store' ($c.Source -eq 'store' -and $script:secretCalls -eq 0 -and (Get-Plain $c.Key) -eq $Fake2)
# 3e. 環境變數優先
$env:AZURE_SPEECH_KEY = $Fake
$c = Resolve-TtsAzureCredential
Assert-That '環境變數優先於共用區' ($c.Source -eq 'env' -and (Get-Plain $c.Key) -eq $Fake)
Remove-Item Env:AZURE_SPEECH_KEY
# 3f. 共用區位置限制
$env:TTS_POLYPHONE_HOME = Join-Path $Skill 'data\x'
$bad1 = $false; try { Get-TtsPolyphoneHome | Out-Null } catch { $bad1 = $_.Exception.Message -match '安裝目錄' }
$env:TTS_POLYPHONE_HOME = Join-Path (Split-Path $Skill -Parent) 'tests\home-in-repo'
$bad2 = $false; try { Get-TtsPolyphoneHome | Out-Null } catch { $bad2 = $_.Exception.Message -match 'git repo' }
Assert-That '共用區不能在 skill 安裝目錄裡' $bad1
Assert-That '共用區不能在 git repo 裡' $bad2
$env:TTS_POLYPHONE_HOME = $Home_
Remove-TtsAzureKey

# 4. 非互動：找不到金鑰 → 立刻 exit 5、提示正確、不卡住
$tts = Join-Path $Skill 'adapters\azure\tts-azure.ps1'
$chk = Join-Path $Skill 'adapters\azure\check-azure.ps1'
$set = Join-Path $Skill 'scripts\set-azure-key.ps1'
$ex = Join-Path $Skill 'adapters\azure\examples\walkthrough.txt'
$od = Join-Path $Tmp 'az-out'
$msg = '找不到 Azure 金鑰：請在自己的終端機執行 set-azure-key（或直接執行合成腳本）輸入；不要把金鑰貼進對話'
foreach ($exe in @($pw7, $pw5)) {
    $v = if ($exe -eq $pw7) { '7' } else { '5.1' }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-Child $exe @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $tts, '-Source', $ex, '-OutDir', $od)
    [void]$allOut.Append($r.Out)
    Assert-That "非互動 tts-azure（$v）：exit 5、提示正確、$([int]$sw.Elapsed.TotalSeconds) 秒內結束" ($r.Code -eq 5 -and $r.Out.Contains($msg) -and $sw.Elapsed.TotalSeconds -lt 30) "code=$($r.Code)"
    $r = Invoke-Child $exe @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $chk)
    [void]$allOut.Append($r.Out)
    Assert-That "非互動 check-azure（$v）：exit 5" ($r.Code -eq 5 -and $r.Out.Contains($msg)) "code=$($r.Code)"
    $r = Invoke-Child $exe @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $set)
    [void]$allOut.Append($r.Out)
    Assert-That "非互動 set-azure-key（$v）：exit 5" ($r.Code -eq 5) "code=$($r.Code)"
    $r = Invoke-Child $exe @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $set, '-Status')
    Assert-That "set-azure-key -Status（$v）：未設定" ($r.Code -eq 0 -and $r.Out.Contains('Azure 金鑰：未設定'))
}

# 5. dry-run：exit 0、不連網（端點指向不存在的位址也能過）、印 URL 與 SSML、不含金鑰
$r = Invoke-Child $pw5 @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $tts, '-Source', $ex, '-OutDir', $od, '-DryRun', '-Endpoint', 'http://127.0.0.1:9') @{ AZURE_SPEECH_KEY = $Fake }
[void]$allOut.Append($r.Out)
Assert-That 'tts-azure -DryRun：exit 0、印 URL 與 SSML、金鑰只寫來源' ($r.Code -eq 0 -and $r.Out.Contains('POST http://127.0.0.1:9/cognitiveservices/v1') -and $r.Out.Contains('<phoneme alphabet="sapi" ph="ㄏㄤˊ ㄏㄠˋ">行號</phoneme>') -and $r.Out.Contains('已設定，不顯示'))
$r = Invoke-Child $pw7 @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $chk, '-DryRun', '-Synth') @{ AZURE_SPEECH_KEY = $Fake }
[void]$allOut.Append($r.Out)
Assert-That 'check-azure -DryRun：exit 0、印三個端點' ($r.Code -eq 0 -and $r.Out.Contains('issueToken') -and $r.Out.Contains('voices/list') -and $r.Out.Contains('cognitiveservices/v1'))

# 6. 假金鑰＋端點指向本機不存在的位址：錯誤處理、輸出不含金鑰
foreach ($exe in @($pw7, $pw5)) {
    $v = if ($exe -eq $pw7) { '7' } else { '5.1' }
    $r = Invoke-Child $exe @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $chk, '-Synth', '-TokenEndpoint', 'http://127.0.0.1:9', '-TtsEndpoint', 'http://127.0.0.1:9', '-TimeoutSec', '5') @{ AZURE_SPEECH_KEY = $Fake }
    [void]$allOut.Append($r.Out)
    $nFail = ([regex]::Matches($r.Out, '(?m)^FAIL ')).Count
    Assert-That "check-azure 連不上（$v）：①②③ 都 FAIL、exit 1" ($r.Code -eq 1 -and $nFail -eq 3 -and $r.Out.Contains('連不上服務')) "code=$($r.Code) fail=$nFail"
    $r = Invoke-Child $exe @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $tts, '-Source', $ex, '-OutDir', $od, '-Endpoint', 'http://127.0.0.1:9') @{ AZURE_SPEECH_KEY = $Fake }
    [void]$allOut.Append($r.Out)
    Assert-That "tts-azure 連不上（$v）：exit 3、不留 wav" ($r.Code -eq 3 -and $r.Out.Contains('連不上服務') -and -not (Test-Path (Join-Path $od 'walkthrough.wav'))) "code=$($r.Code)"
}

# 7. 所有輸出都不含金鑰
$all = $allOut.ToString()
Assert-That '所有測試輸出都不含假金鑰' (-not $all.Contains($Fake) -and -not $all.Contains($Fake2))
Remove-TtsAzureKey

$results | ForEach-Object { Write-Output $_ }
Write-Output ("RESULT: {0}（{1} 項，失敗 {2}）" -f $(if ($fails) { 'FAIL' } else { 'PASS' }), $results.Count, $fails)
exit $(if ($fails) { 1 } else { 0 })
