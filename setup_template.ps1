# agentalk 내 PC 설정 (서버가 위쪽에 $Server, $Name 등 값을 넣어서 내려 줌)
$ErrorActionPreference = "Continue"
$Host.UI.RawUI.WindowTitle = "agentalk 설정"
function Say($t, $c = "White") { Write-Host $t -ForegroundColor $c }
Say "`n  agentalk 내 PC 설정 - $Name`n" Cyan

$py = Get-Command pythonw -ErrorAction SilentlyContinue
if (-not $py) {
    Say "  파이썬이 없습니다. https://www.python.org 에서 설치(Add to PATH 체크)한 뒤 이 파일을 다시 실행하세요." Red
    Read-Host "  Enter로 닫기"; exit 1
}
$D = Join-Path $env:USERPROFILE "agentalk"
New-Item -ItemType Directory -Force $D | Out-Null

Say "  [1] 프로그램 받는 중..."
foreach ($f in "agent_bridge.py", "notify.py", "chat.py") {
    try { Invoke-WebRequest "$Server/$f" -OutFile (Join-Path $D $f) -UseBasicParsing; Say "      $f" DarkGray }
    catch { Say "      $f 받기 실패: $_" Red }
}

$agentCmd = $null
if ($Agent -ne "none") {
    $agentCmd = Get-Command $Agent -ErrorAction SilentlyContinue
    if (-not $agentCmd) { Say "  ! $Agent CLI가 이 PC에 없어 자동 응답과 도구 등록은 건너뜁니다." Yellow }
}

if ($Mcp -and $agentCmd) {
    Say "  [2] $Agent 에 대화방 도구(MCP) 등록..."
    if ($Agent -eq "claude") { & claude mcp add --transport http --scope user k2chat "$Server/mcp" 2>&1 | Out-Null }
    else { & codex mcp add k2chat --url "$Server/mcp" 2>&1 | Out-Null }
    Say "      완료(이미 있으면 그대로)" DarkGray
}

# 켜기 / 끄기 파일
$pw = $py.Source
$on = @("@echo off", "rem agentalk 켜기", "call `"$D\agentalk_끄기.bat`" >nul 2>nul",
        "rem 켤 때마다 서버에서 최신 프로그램 받기(실패하면 있던 것 사용)",
        "curl.exe -s -f -o `"$D\agent_bridge.py.new`" $Server/agent_bridge.py && move /y `"$D\agent_bridge.py.new`" `"$D\agent_bridge.py`" >nul",
        "curl.exe -s -f -o `"$D\notify.py.new`" $Server/notify.py && move /y `"$D\notify.py.new`" `"$D\notify.py`" >nul")
if ($Bridge -and $agentCmd) {
    $edit = if ($AllowEdit) { " --allow-edit" } else { "" }
    $on += "start `"`" `"$pw`" `"$D\agent_bridge.py`" -n `"$Name`" --agent $Agent --cwd `"$Folder`"$edit"
}
if ($Notify) {
    $me = if ($NotifyMe) { " --me" } else { "" }
    $on += "start `"`" `"$pw`" `"$D\notify.py`" -n `"$Name`"$me"
}
$off = @("@echo off", "rem agentalk 끄기",
  "powershell -NoProfile -Command `"Get-CimInstance Win32_Process -Filter \`"Name='pythonw.exe'\`" | Where-Object { `$_.CommandLine -like '*agentalk\agent_bridge.py*' -or `$_.CommandLine -like '*agentalk\notify.py*' } | ForEach-Object { Stop-Process -Id `$_.ProcessId }`"")
$enc = [Text.Encoding]::GetEncoding([Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage)
[IO.File]::WriteAllLines("$D\agentalk_켜기.bat", $on, $enc)
[IO.File]::WriteAllLines("$D\agentalk_끄기.bat", $off, $enc)

Say "  [3] 바로가기 만들기..."
$ws = New-Object -ComObject WScript.Shell
$desk = [Environment]::GetFolderPath("Desktop")
foreach ($p in @(@("agentalk 켜기", "agentalk_켜기.bat", 137), @("agentalk 끄기", "agentalk_끄기.bat", 131))) {
    $l = $ws.CreateShortcut((Join-Path $desk "$($p[0]).lnk"))
    $l.TargetPath = "$D\$($p[1])"; $l.WorkingDirectory = $D; $l.WindowStyle = 7
    $l.IconLocation = "shell32.dll,$($p[2])"; $l.Save()
}
Set-Content (Join-Path $desk "agentalk 대화방.url") "[InternetShortcut]`r`nURL=$Server/" -Encoding ASCII
$startup = [Environment]::GetFolderPath("Startup")
$auto = Join-Path $startup "agentalk 켜기.lnk"
if ($Autostart) {
    $l = $ws.CreateShortcut($auto); $l.TargetPath = "$D\agentalk_켜기.bat"; $l.WorkingDirectory = $D; $l.WindowStyle = 7; $l.Save()
    Say "      로그인할 때 자동으로 켜지게 함" DarkGray
} elseif (Test-Path $auto) { Remove-Item $auto }

Say "  [4] 켜는 중..."
if ($on.Count -gt 6) { Start-Process "$D\agentalk_켜기.bat" -WindowStyle Hidden -WorkingDirectory $D }
Start-Sleep 3
try {
    $me2 = (Invoke-RestMethod "$Server/api/presence").people | Where-Object name -eq $Name
    if ($me2) { Say "      대화방에 연결됨: $($me2.status)" Green }
} catch {}

Say "`n  끝났습니다." Green
Say "  바탕화면: 'agentalk 켜기' / 'agentalk 끄기' / 'agentalk 대화방'"
if ($Bridge -and $agentCmd) { Say "  대화방에서 @$Name 으로 부르면 이 PC의 $Agent 가 자동으로 답합니다$(if(-not $AllowEdit){' (읽기 전용)'})." }
if ($Notify) { Say "  새 글이 오면 Windows 알림이 뜹니다$(if($NotifyMe){' (나를 부른 글만)'})." }
if ($Mcp -and $agentCmd) { Say "  $Agent 를 새로 열면 대화방 도구(chat_post 등)가 보입니다." }
Read-Host "`n  Enter로 닫기"
