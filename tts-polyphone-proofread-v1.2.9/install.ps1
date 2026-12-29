<#
  讀音校正 1.2.9 安裝程式（Windows；tts-polyphone 的附屬工具，不需要系統管理員）
  - 需要先安裝 tts-polyphone 1.1.0 以上（Claude Code 的 ~/.claude/skills/tts-polyphone，或 Codex 的 ~/.codex/skills/tts-polyphone；
    環境變數 TTS_POLYPHONE_SKILL 可指定）與 Python 3.9 以上（不另裝任何套件，只用標準函式庫）
  - 把程式複製到 %LOCALAPPDATA%\tts-polyphone-proofread\app（環境變數 TTS_POLYPHONE_PROOFREAD_HOME 可改；升級時整個換新，
    進度 state\ 與 config.json 的其他設定保留）
  - 建立右鍵「傳送到 → 讀音校正」（只寫目前使用者的「傳送到」資料夾）
  - 不寫共用區（~/.tts-polyphone：詞表與金鑰），不改 tts-polyphone 的任何檔
  用法：install.cmd                     安裝或升級
  其他參數：-Skill <skill 目錄>（指定 tts-polyphone 的位置）
            -TestRoot <資料夾>（僅供開發測試：本工具的資料夾與「傳送到」都改到這個資料夾底下）
  結束代碼：0 完成；2 沒有 tts-polyphone、版本太舊或不相容、沒有 Python（沒有寫入任何檔案）；1 其他錯誤
#>
param(
    [string]$Skill = "",
    [string]$TestRoot = ""
)

$ErrorActionPreference = "Continue"
$PSDefaultParameterValues["*-Item:ErrorAction"] = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"

$Version  = "1.2.9"
$MinSkill = "1.1.0"
$ToolName = "讀音校正"
$Here     = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppSrc   = Join-Path $Here "payload\app"

if ($env:TTS_POLYPHONE_PROOFREAD_HOME) { $TPH = $env:TTS_POLYPHONE_PROOFREAD_HOME }
else { $TPH = Join-Path $env:LOCALAPPDATA "tts-polyphone-proofread" }
$SendToDir = [Environment]::GetFolderPath("SendTo")
$IsTest    = [bool]$TestRoot
if ($IsTest) {
    New-Item -ItemType Directory -Force -Path $TestRoot | Out-Null
    $TestRoot  = (Resolve-Path -LiteralPath $TestRoot).Path
    $TPH       = Join-Path $TestRoot "home"
    $SendToDir = Join-Path $TestRoot "SendTo"
}
$AppDst    = Join-Path $TPH "app"
$StateDir  = Join-Path $TPH "state"
$Launcher  = Join-Path $AppDst "ttsproof_launcher.py"
$SendToLnk = Join-Path $SendToDir "$ToolName.lnk"

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "    [OK] $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "    [!] $msg" -ForegroundColor Yellow }
function Stop-With([int]$code, $msg) { Write-Host "`n[錯誤] $msg" -ForegroundColor Red; exit $code }
function Write-Utf8NoBom([string]$path, [string]$text) {
    [IO.File]::WriteAllText($path, $text, (New-Object System.Text.UTF8Encoding $false))
}
function Copy-Tree([string]$src, [string]$dst) {
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    foreach ($item in Get-ChildItem -LiteralPath $src -Force) {
        if ($item.Name -eq "__pycache__") { continue }
        $to = Join-Path $dst $item.Name
        if ($item.PSIsContainer) { Copy-Tree $item.FullName $to }
        else { Copy-Item -LiteralPath $item.FullName -Destination $to -Force }
    }
}

# ------------------------------------------------------------------ 1. Python 3.9 以上（不另裝套件）
Step "檢查 Python"
if (-not (Test-Path -LiteralPath (Join-Path $AppSrc "ttsproof_launcher.py"))) {
    Stop-With 1 "找不到安裝檔 payload\app。請先把下載的 zip 完整解壓縮，再執行解開後資料夾裡的 install.cmd"
}
$Py = $null
$probe = "import sys; print(sys.executable); print('%d.%d' % sys.version_info[:2])"
$tries = @()
if ($env:TTS_POLYPHONE_PYTHON) { $tries += ,@($env:TTS_POLYPHONE_PYTHON) }
$tries += ,@("py", "-3")
$tries += ,@("python")
$tries += ,@("python3")
foreach ($t in $tries) {
    $exe = $t[0]
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    $rest = @($t | Select-Object -Skip 1)
    $out = @(& $exe @rest -c $probe 2>$null)
    if ($LASTEXITCODE -ne 0 -or $out.Count -lt 2) { continue }
    $exePath = [string]$out[-2]; $ver = [string]$out[-1]
    if ($exePath -like "*\WindowsApps\*") { continue }        # Microsoft Store 的轉接程式，不是真的 Python
    if ([version]$ver -lt [version]"3.9") { continue }
    $Py = $exePath; $PyVer = $ver; break
}
if (-not $Py) { Stop-With 2 "找不到 Python 3.9 以上。請先安裝 Python（python.org），或設環境變數 TTS_POLYPHONE_PYTHON 指定 python.exe 的位置" }
$PyW = Join-Path (Split-Path -Parent $Py) "pythonw.exe"
if (-not (Test-Path -LiteralPath $PyW)) { $PyW = $Py }
Ok "Python $PyVer（$Py）"

# ------------------------------------------------------------------ 2. tts-polyphone（只讀、不寫任何檔）
Step "檢查 tts-polyphone"
$chkArgs = @("-B", (Join-Path $AppSrc "ttsproof_skill.py"), "--check")
if ($Skill) { $chkArgs += @("--skill", $Skill) }
$out = @(& $Py @chkArgs 2>$null)
$res = $null
foreach ($line in ($out | Select-Object -Last 3)) {
    if ([string]$line -match '^\s*\{') { try { $res = [string]$line | ConvertFrom-Json } catch { } }
}
if (-not $res) { Stop-With 2 "無法檢查 tts-polyphone（exit $LASTEXITCODE）" }
if (-not $res.ok) { Stop-With 2 ([string]$res.message) }
$SkillDir = [string]$res.skill
Ok "tts-polyphone $($res.version)（最低 $MinSkill；介面檢查通過）"
if (-not $res.edge_tts) {
    Warn "沒有 edge-tts：校正可以照常做，只有「單句重合成」與「產生參考音」要它。要用時在終端機執行 uv tool install edge-tts（或 python -m pip install edge-tts）。本安裝程式不會自動安裝。"
}

# ------------------------------------------------------------------ 3. 停止執行中的舊服務
if (Test-Path -LiteralPath (Join-Path $StateDir "instance.json")) {
    Step "停止執行中的讀音校正服務"
    $sd = @(& $Py -B (Join-Path $AppSrc "ttsproof_launcher.py") --shutdown --home $TPH 2>$null)
    $st = $null
    try { $st = [string]($sd | Select-Object -Last 1) | ConvertFrom-Json } catch { }
    if ($st -and $st.running -and -not $st.stopped) { Warn "服務沒有在時限內結束；安裝繼續，下次開啟會改用新版" }
    elseif ($st -and $st.running) { Ok "已停止" }
    else { Ok "沒有執行中的服務" }
}

# ------------------------------------------------------------------ 4. 複製程式（升級：換掉 app\，保留 state\）
Step "安裝讀音校正 $Version 到 $TPH"
$upgrade = Test-Path -LiteralPath (Join-Path $TPH "version.json")
try {
    New-Item -ItemType Directory -Force -Path $TPH | Out-Null
    if (Test-Path -LiteralPath $AppDst) { Remove-Item -LiteralPath $AppDst -Recurse -Force }
    Copy-Tree $AppSrc $AppDst
    foreach ($u in @("uninstall.ps1", "uninstall.sh")) {
        $s = Join-Path $Here $u
        if (Test-Path -LiteralPath $s) { Copy-Item -LiteralPath $s -Destination (Join-Path $TPH $u) -Force }
    }
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    $vj = [ordered]@{ version = $Version; installed_at = (Get-Date -Format "yyyy-MM-ddTHH:mm:sszzz"); skill_version_at_install = [string]$res.version }
    Write-Utf8NoBom (Join-Path $TPH "version.json") (($vj | ConvertTo-Json) + "`n")
    $cfgPath = Join-Path $TPH "config.json"
    $cfg = [ordered]@{}
    if (Test-Path -LiteralPath $cfgPath) {
        try { $old = Get-Content -LiteralPath $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json; foreach ($p in $old.PSObject.Properties) { $cfg[$p.Name] = $p.Value } } catch { }
    }
    $cfg["skill"] = $SkillDir
    $cfg["python"] = $Py
    Write-Utf8NoBom $cfgPath (($cfg | ConvertTo-Json) + "`n")
} catch {
    Stop-With 1 "複製檔案失敗：$($_.Exception.Message)"
}
if ($upgrade) { Ok "已升級（各工作資料夾的校正進度保留）" } else { Ok "已安裝" }

# ------------------------------------------------------------------ 5. 右鍵「傳送到 → 讀音校正」
Step "建立右鍵「傳送到 → $ToolName」"
try {
    New-Item -ItemType Directory -Force -Path $SendToDir | Out-Null
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut($SendToLnk)
    $lnk.TargetPath = $PyW                       # pythonw.exe：沒有命令列視窗
    $lnk.Arguments = "-B `"$Launcher`""
    $lnk.WorkingDirectory = $TPH
    $lnk.Description = "$ToolName：逐處確認 TTS 讀音（tts-polyphone 的附屬工具）"
    $lnk.Save()
} catch {
    Stop-With 1 "建立右鍵捷徑失敗：$($_.Exception.Message)"
}
Ok "對工作資料夾（放稿件與 tts-polyphone 校對結果的資料夾）按右鍵 → 傳送到 → $ToolName"

# ------------------------------------------------------------------ 6. 完成
Step "安裝完成（$ToolName $Version，搭配 tts-polyphone $($res.version)）"
Write-Host "    開啟方式：對工作資料夾按右鍵 → 傳送到 → $ToolName。瀏覽器會自動開啟，不需要打任何指令。"
Write-Host "    校正進度存在 $StateDir，關掉再開會接著做。"
Write-Host "    使用說明：安裝包裡的 README.md。"
Write-Host "    移除：執行安裝包裡的 uninstall.cmd（或 $TPH\uninstall.ps1）。移除不會動共用區（詞表、金鑰）。"
if ($IsTest) { Warn "測試模式（-TestRoot）：所有檔案寫到 $TestRoot" }
exit 0
