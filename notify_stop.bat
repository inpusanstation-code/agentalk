@echo off
rem Stop agentalk notifier (only pythonw processes running notify.py)
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | Where-Object CommandLine -like '*notify.py*' | ForEach-Object { Stop-Process -Id $_.ProcessId }"
