<#
.SYNOPSIS
  tts-polyphone：設定 Azure Speech 金鑰與區域（Windows；DPAPI 加密存到共用區）

.DESCRIPTION
  在自己的終端機執行（金鑰輸入時不顯示）。金鑰以 DPAPI（CurrentUser）加密存到共用區
  （預設 %USERPROFILE%\.tts-polyphone\，TTS_POLYPHONE_HOME 可改），只有同一台機器、同一個 Windows 使用者解得開；
  PowerShell 5.1 與 7 都能讀。區域以明碼存。任何輸出都不含金鑰；不接受把金鑰寫在命令列參數。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File set-azure-key.ps1            # 輸入金鑰與區域
  powershell -ExecutionPolicy Bypass -File set-azure-key.ps1 -Status    # 只回 已設定／未設定
  powershell -ExecutionPolicy Bypass -File set-azure-key.ps1 -Remove    # 刪除
  exit：0 成功；2 用法或共用區位置錯；5 非互動（不能輸入金鑰）
#>
param(
    [switch]$Status,
    [switch]$Remove,
    [string]$Region = ''
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }
. (Join-Path $PSScriptRoot 'azure-key-store.ps1')

try {
    $h = Get-TtsPolyphoneHome
} catch {
    Write-Output "ERR $($_.Exception.Message)"; exit 2
}
if ($Status -and $Remove) { Write-Output 'ERR -Status 與 -Remove 只能選一個'; exit 2 }
if ($Status) {
    $set = Test-TtsAzureKeySet
    $r = Get-TtsStoredRegion
    Write-Output ("Azure 金鑰：{0}" -f $(if ($set) { '已設定' } else { '未設定' }))
    Write-Output ("區域：{0}" -f $(if ($r) { $r } else { '未設定' }))
    Write-Output "共用區：$h"
    if ($env:AZURE_SPEECH_KEY) { Write-Output '注意：環境變數 AZURE_SPEECH_KEY 已設定，合成時會優先用它' }
    exit 0
}
if ($Remove) {
    Remove-TtsAzureKey
    Write-Output "已刪除共用區的 Azure 金鑰與區域（$h）"
    exit 0
}
if (-not (Test-TtsWindows)) { Write-Output 'ERR macOS／Linux 請用 set-azure-key.sh'; exit 2 }
if (-not (Test-TtsInteractive)) { Write-Output "ERR $script:TtsNoKeyMessage"; exit $script:TtsNoKeyExit }
try {
    $in = Read-TtsKeyInteractive -Region $Region
    Save-TtsAzureKey -Key $in.Key -Region $in.Region
} catch {
    Write-Output "ERR $($_.Exception.Message)"; exit 2
}
Write-Output "已用 DPAPI 加密存到 $(Get-TtsKeyPath)（區域 $($in.Region)）。檢查服務是否可用：adapters/azure/check-azure.ps1"
exit 0
