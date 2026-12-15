@echo off
rem Stop agentalk auto-reply bridges on this PC
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*agent_bridge.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId }"
