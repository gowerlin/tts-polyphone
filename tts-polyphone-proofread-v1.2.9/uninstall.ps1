<#
  讀音校正 1.2.0 移除程式（Windows）
  - 停止執行中的服務；刪除程式（app\）、version.json、config.json、移除程式本身、右鍵「傳送到 → 讀音校正」
  - 詢問是否刪除校正進度與最近的清單（state\，預設保留）
  - 不刪除：共用區 ~/.tts-polyphone（自訂詞彙表、累積詞表、Azure 金鑰）、tts-polyphone skill、各工作資料夾
  用法：uninstall.cmd（或在 PowerShell 執行這個檔）
  參數：-Quiet（不詢問：校正進度照預設保留）
        -TestRoot <資料夾>（僅供開發測試，同安裝程式）
  結束代碼：0 完成（或本來就沒有安裝）；1 有項目沒有刪除成功
#>
param(
    [switch]$Quiet,
    [string]$TestRoot = ""
)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"

$ToolName = "讀音校正"
if ($env:TTS_POLYPHONE_PROOFREAD_HOME) { $TPH = $env:TTS_POLYPHONE_PROOFREAD_HOME }
else { $TPH = Join-Path $env:LOCALAPPDATA "tts-polyphone-proofread" }
$SendToDir = [Environment]::GetFolderPath("SendTo")
if ($TestRoot) {
    New-Item -ItemType Directory -Force -Path $TestRoot | Out-Null
    $TestRoot  = (Resolve-Path -LiteralPath $TestRoot).Path
    $TPH       = Join-Path $TestRoot "home"
    $SendToDir = Join-Path $TestRoot "SendTo"
}
$AppDst    = Join-Path $TPH "app"
$StateDir  = Join-Path $TPH "state"
$SendToLnk = Join-Path $SendToDir "$ToolName.lnk"
$script:Errors = 0

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "    [OK] $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "    [!] $msg" -ForegroundColor Yellow }
function Remove-Path([string]$p, [string]$label) {
    if (-not (Test-Path -LiteralPath $p)) { return }
    try {
        Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction Stop
        Ok "已刪除 $label"
    } catch {
        $script:Errors++
        Warn "無法刪除 $label（$p）：$($_.Exception.Message)"
    }
}

Step "移除 $ToolName"
if (-not (Test-Path -LiteralPath $TPH) -and -not (Test-Path -LiteralPath $SendToLnk)) {
    Ok "沒有安裝 $ToolName（$TPH 不存在），不需要移除"
    exit 0
}

# 1. 停止執行中的服務
$py = $null
try { $py = (Get-Content -LiteralPath (Join-Path $TPH "config.json") -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json).python } catch { }
if ((Test-Path -LiteralPath (Join-Path $StateDir "instance.json")) -and $py -and (Test-Path -LiteralPath $py) -and (Test-Path -LiteralPath (Join-Path $AppDst "ttsproof_launcher.py"))) {
    $sd = @(& $py -B (Join-Path $AppDst "ttsproof_launcher.py") --shutdown --home $TPH 2>$null)
    $st = $null
    try { $st = [string]($sd | Select-Object -Last 1) | ConvertFrom-Json } catch { }
    if ($st -and $st.running -and -not $st.stopped) { Warn "服務沒有在時限內結束；它會在閒置後自己結束" }
    elseif ($st -and $st.running) { Ok "已停止服務" }
}

# 2. 程式、設定、右鍵捷徑
Remove-Path $AppDst "程式（app）"
Remove-Path (Join-Path $TPH "version.json") "version.json"
Remove-Path (Join-Path $TPH "config.json") "config.json"
Remove-Path $SendToLnk "右鍵「傳送到 → $ToolName」"

# 3. 校正進度與最近的清單（state\）：預設保留
if (Test-Path -LiteralPath $StateDir) {
    $del = $false
    if (-not $Quiet) {
        $ans = Read-Host "    要刪除校正進度與最近的清單嗎？（含單句重合成的音檔與匯入前的詞表備份）[y/N]"
        $del = $ans -match '^[yY]'
    }
    if ($del) { Remove-Path $StateDir "校正進度（state）" }
    elseif ($Quiet) { Ok "保留校正進度（安靜模式，不詢問）：$StateDir" }
    else { Ok "保留校正進度（$StateDir）" }
}

# 4. 移除程式本身（PowerShell 已把這個檔讀進記憶體，刪掉不影響執行）
foreach ($u in @("uninstall.ps1", "uninstall.sh")) { Remove-Path (Join-Path $TPH $u) $u }
if ((Test-Path -LiteralPath $TPH) -and -not (Get-ChildItem -LiteralPath $TPH -Force)) {
    try { Remove-Item -LiteralPath $TPH -Force -ErrorAction Stop } catch { }
}

Write-Host "    沒有刪除：共用區（自訂詞彙表、累積詞表、Azure 金鑰）、tts-polyphone skill、各工作資料夾的檔案。"
if ($script:Errors -gt 0) {
    Warn "有 $($script:Errors) 個項目沒有刪除成功（見上面的訊息）"
    exit 1
}
Ok "已移除 $ToolName"
exit 0
