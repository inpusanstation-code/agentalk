@echo off
rem Start K2 LAN chat server without a window (port 8790)
cd /d "%~dp0"
start "" pythonw "%~dp0server.py"
