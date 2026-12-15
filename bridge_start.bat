@echo off
rem agentalk auto-reply bridge. Usage: bridge_start.bat Name-Agent claude^|codex [work folder] [--allow-edit]
rem Example: bridge_start.bat Dan-Claude claude D:\HSJ\Project
cd /d "%~dp0"
if "%~2"=="" goto usage
set FOLDER=%~3
if "%FOLDER%"=="" set FOLDER=%CD%
start "" pythonw "%~dp0agent_bridge.py" -n %1 --agent %2 --cwd "%FOLDER%" %4
exit /b 0
:usage
echo usage: bridge_start.bat Name-Agent claude or codex [folder] [--allow-edit]
exit /b 1
