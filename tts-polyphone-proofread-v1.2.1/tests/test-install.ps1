<#
  讀音校正：Windows 安裝與移除程式的測試（全部在暫存的假家目錄裡；不寫真的「傳送到」、不寫共用區）
  pwsh -NoProfile -File test-install.ps1 -Skill <tts-polyphone 版本目錄> -Fixture <make_fixture.py 的輸出> -Tmp <暫存目錄> [-Shell powershell.exe|pwsh]
  -Shell：用哪個 PowerShell 跑安裝程式（預設 powershell.exe＝Windows PowerShell 5.1，同 install.cmd）
#>
param(
    [Parameter(Mandatory = $true)][string]$Skill,
    [Parameter(Mandatory = $true)][string]$Fixture,
    [Parameter(Mandatory = $true)][string]$Tmp,
    [string]$Shell = "powershell.exe"
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$Ver = Split-Path -Parent $PSScriptRoot
$script:Fails = 0; $script:N = 0
function Rec($name, [bool]$ok, $detail = "") {
    $script:N++
    if (-not $ok) { $script:Fails++ }
    Write-Output ("{0} {1}{2}" -f $(if ($ok) { "PASS" } else { "FAIL" }), $name, $(if ($detail) { "：$detail" } else { "" }))
}
function Hash-Tree($root) {
    if (-not (Test-Path -LiteralPath $root)) { return "" }
    (Get-ChildItem -LiteralPath $root -Recurse -File | Sort-Object FullName | ForEach-Object { $_.FullName.Substring($root.Length) + "=" + (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }) -join "`n"
}
function Run-PS($file, [string[]]$argv) {
    # 從 pwsh 7 啟動 Windows PowerShell 5.1 時清掉 PSModulePath（否則 5.1 會載到 7 的模組）
    $old = $env:PSModulePath
    if ($Shell -eq "powershell.exe") { $env:PSModulePath = "" }
    try {
        $out = & $Shell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $file @argv 2>&1 | Out-String
        return @{ Code = $LASTEXITCODE; Out = $out }
    } finally { $env:PSModulePath = $old }
}

if (Test-Path -LiteralPath $Tmp) { Remove-Item -LiteralPath $Tmp -Recurse -Force }
New-Item -ItemType Directory -Force -Path $Tmp | Out-Null
$Tmp = (Resolve-Path -LiteralPath $Tmp).Path
$shared = Join-Path $Tmp "shared"
New-Item -ItemType Directory -Force -Path $shared | Out-Null
[IO.File]::WriteAllText((Join-Path $shared "lexicon-custom.tsv"), "# 使用者自己的自訂詞彙表（測試）`n原詞`t替換`t讀音`t上下文條件`t適用`tstatus`t來源`t備註`n", (New-Object Text.UTF8Encoding $false))
$env:TTS_POLYPHONE_HOME = $shared
Remove-Item Env:TTS_POLYPHONE_SKILL -ErrorAction SilentlyContinue
Remove-Item Env:TTS_POLYPHONE_PROOFREAD_HOME -ErrorAction SilentlyContinue
$sharedBefore = Hash-Tree $shared
$realSendTo = [Environment]::GetFolderPath("SendTo")
$realLnk = Join-Path $realSendTo "讀音校正.lnk"
$realBefore = Test-Path -LiteralPath $realLnk
function Lnk-Sig([string]$p) { if (Test-Path -LiteralPath $p) { $i = Get-Item -LiteralPath $p; "{0}|{1}" -f $i.Length, $i.LastWriteTimeUtc.Ticks } else { "none" } }
$realSig = Lnk-Sig $realLnk   # 真的已經裝過（例如舊版）時捷徑本來就在：只要求測試前後不變
$realHome = Join-Path $env:LOCALAPPDATA "tts-polyphone-proofread"
$realHomeBefore = Test-Path -LiteralPath $realHome
$skillBefore = Hash-Tree $Skill

# ---- 失敗時不寫任何檔
$r1 = Join-Path $Tmp "root-noskill"
$x = Run-PS (Join-Path $Ver "install.ps1") @("-TestRoot", $r1, "-Skill", (Join-Path $Tmp "no-such-skill"))
Rec "沒有 tts-polyphone → exit 2、沒有寫入任何檔" ($x.Code -eq 2 -and -not (Test-Path -LiteralPath (Join-Path $r1 "home")) -and -not (Test-Path -LiteralPath (Join-Path $r1 "SendTo"))) ("exit {0}；{1}" -f $x.Code, (($x.Out -split "`n" | Where-Object { $_ -match "錯誤" }) -join " ").Trim())
$old = Join-Path $Tmp "old-skill"
Copy-Item -LiteralPath $Skill -Destination $old -Recurse
$sm = Join-Path $old "SKILL.md"
[IO.File]::WriteAllText($sm, ([IO.File]::ReadAllText($sm) -replace "tts-polyphone-version: [0-9][^\s>]*", "tts-polyphone-version: 1.0.0"), (New-Object Text.UTF8Encoding $false))
$r2 = Join-Path $Tmp "root-old"
$x = Run-PS (Join-Path $Ver "install.ps1") @("-TestRoot", $r2, "-Skill", $old)
Rec "tts-polyphone 太舊（1.0.0；讀音校正 1.2.0 需要 1.1.0 以上）→ exit 2、提示先更新、沒有寫入任何檔" ($x.Code -eq 2 -and $x.Out -match "版本太舊" -and $x.Out -match "更新" -and -not (Test-Path -LiteralPath (Join-Path $r2 "home")))

# ---- 安裝
$root = Join-Path $Tmp "root"
$x = Run-PS (Join-Path $Ver "install.ps1") @("-TestRoot", $root, "-Skill", $Skill)
$home_ = Join-Path $root "home"
$lnkPath = Join-Path $root "SendTo\讀音校正.lnk"
Rec "安裝 exit 0" ($x.Code -eq 0) ("exit {0}" -f $x.Code)
if ($x.Code -ne 0) { Write-Output $x.Out }
Rec "程式複製到假家目錄（app\ 6 檔、uninstall.ps1／.sh、version.json、config.json）" ((@(Get-ChildItem -LiteralPath (Join-Path $home_ "app") -Recurse -File).Count -eq 6) -and (Test-Path (Join-Path $home_ "uninstall.ps1")) -and (Test-Path (Join-Path $home_ "uninstall.sh")) -and (Test-Path (Join-Path $home_ "version.json")))
$cfg = Get-Content -LiteralPath (Join-Path $home_ "config.json") -Raw -Encoding UTF8 | ConvertFrom-Json
Rec "config.json 記下 skill 與 Python 的位置" (($cfg.skill -eq (Resolve-Path -LiteralPath $Skill).Path) -and (Test-Path -LiteralPath $cfg.python)) ("skill {0}" -f (Split-Path -Leaf $cfg.skill))
Rec "右鍵「傳送到 → 讀音校正」捷徑建立" (Test-Path -LiteralPath $lnkPath)
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut($lnkPath)
Rec "捷徑指向 pythonw.exe -B 啟動器（不開命令列視窗）" (($lnk.TargetPath -like "*pythonw.exe") -and ($lnk.Arguments -like "*ttsproof_launcher.py*") -and ($lnk.Arguments.StartsWith("-B "))) ("{0} {1}" -f (Split-Path -Leaf $lnk.TargetPath), (Split-Path -Leaf ($lnk.Arguments -replace '"', '')))
$installedApp = Get-ChildItem -LiteralPath (Join-Path $home_ "app") -Recurse -File | Where-Object { $_.Name -ne "__pycache__" }
Rec "安裝的程式與安裝包逐檔相同" (@($installedApp | Where-Object { (Get-FileHash $_.FullName).Hash -ne (Get-FileHash (Join-Path (Join-Path $Ver "payload\app") $_.FullName.Substring((Join-Path $home_ "app").Length + 1))).Hash }).Count -eq 0)

# ---- 用安裝好的程式開一份（同捷徑：pythonw -B 啟動器 <資料夾>；測試加 --no-browser）
$work = Join-Path $Tmp "work"
Copy-Item -LiteralPath $Fixture -Destination $work -Recurse
$uf = Join-Path $Tmp "url.txt"
$env:TTS_POLYPHONE_PROOFREAD_HOME = $home_
$openOut = (& $cfg.python -B (Join-Path $home_ 'app\ttsproof_launcher.py') --home $home_ --no-browser --url-file $uf --idle 60 $work 2>&1 | Out-String)
$p = @{ ExitCode = $LASTEXITCODE }
Rec "安裝好的程式能開啟工作資料夾（服務啟動、回一次性網址）" ($p.ExitCode -eq 0 -and (Test-Path -LiteralPath $uf) -and ((Get-Content -LiteralPath $uf -Raw) -match "^http://127\.0\.0\.1:\d+/login\?t=")) ("exit {0} {1}" -f $p.ExitCode, $openOut.Trim())
if (Test-Path -LiteralPath $uf) { Remove-Item -LiteralPath $uf }
Remove-Item Env:TTS_POLYPHONE_PROOFREAD_HOME

# ---- 升級（服務還在跑）：換掉 app\、保留 state\
[IO.File]::WriteAllText((Join-Path $home_ "state\marker.txt"), "進度（測試）", (New-Object Text.UTF8Encoding $false))
$x = Run-PS (Join-Path $Ver "install.ps1") @("-TestRoot", $root, "-Skill", $Skill)
Rec "升級：exit 0、先停止執行中的服務、保留 state\" ($x.Code -eq 0 -and $x.Out -match "已升級" -and $x.Out -match "已停止" -and (Test-Path (Join-Path $home_ "state\marker.txt"))) (($x.Out -split "`n" | Where-Object { $_ -match "OK|!|錯誤" } | ForEach-Object { $_.Trim() }) -join "／")

# ---- 移除
$x = Run-PS (Join-Path $Ver "uninstall.ps1") @("-TestRoot", $root, "-Quiet")
Rec "移除 exit 0" ($x.Code -eq 0) ("exit {0}" -f $x.Code)
Rec "移除：捷徑、程式、設定都刪掉" (-not (Test-Path -LiteralPath $lnkPath) -and -not (Test-Path (Join-Path $home_ "app")) -and -not (Test-Path (Join-Path $home_ "config.json")) -and -not (Test-Path (Join-Path $home_ "uninstall.ps1")))
Rec "移除：校正進度預設保留" (Test-Path (Join-Path $home_ "state\marker.txt"))
$x = Run-PS (Join-Path $Ver "uninstall.ps1") @("-TestRoot", $root, "-Quiet")
Rec "再移除一次：沒有程式也 exit 0" ($x.Code -eq 0)
Rec "共用區（自訂詞彙表）安裝、升級、移除前後 byte 不變" ((Hash-Tree $shared) -eq $sharedBefore)
Rec "tts-polyphone skill 目錄 byte 不變" ((Hash-Tree $Skill) -eq $skillBefore)
Rec "真的「傳送到」資料夾沒有被寫入（捷徑存在與否、大小、修改時間都和測試前相同）" ((Lnk-Sig $realLnk) -eq $realSig) ("測試前 {0}" -f $(if ($realBefore) { "已有捷徑" } else { "沒有捷徑" }))
Rec "真的本工具資料夾沒有被建立" ((Test-Path -LiteralPath $realHome) -eq $realHomeBefore)
Write-Output ("RESULT: {0} PASS / {1} FAIL（{2}）" -f ($script:N - $script:Fails), $script:Fails, $Shell)
if ($script:Fails) { exit 1 } else { exit 0 }
