@echo off
rem agentalk Windows notifications. Usage: notify_start.bat YourName [--me]
rem Without a name you get every new message.
cd /d "%~dp0"
if "%~1"=="" (start "" pythonw "%~dp0notify.py") else (start "" pythonw "%~dp0notify.py" -n %*)
