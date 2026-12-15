# K2 LAN 대화방(8790) 마무리 설정. 관리자 PowerShell에서 한 번 실행.
# 1) 방화벽: 192.168.3.0/24에서만 TCP 8790 허용
# 2) 로그온 때 서버 자동 실행(시작프로그램에 K2_LAN_chat.bat)
# 되돌리기: Remove-NetFirewallRule -DisplayName "K2 LAN chat 8790"; 시작프로그램 폴더의 K2_LAN_chat.bat 삭제
$name = "K2 LAN chat 8790"
Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $name -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8790 `
  -RemoteAddress 192.168.3.0/24 -Profile Any | Out-Null
Get-NetFirewallRule -DisplayName $name | Format-Table DisplayName, Enabled, Action, Profile

$startup = "C:\Users\user\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup"
Set-Content -Encoding ascii "$startup\K2_LAN_chat.bat" "@echo off`r`ncall `"D:\HSJ\Project\LAN_CHAT\start_server.bat`""
Write-Host "완료: 방화벽 규칙과 자동 실행 등록. 서버 자체도 192.168.3.x 외 접속은 거부합니다."
