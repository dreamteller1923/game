@echo off
rem Double-click to start a LAN game server on Windows (Python 3 required)
cd /d "%~dp0"
py -3 server.py --mode lan
pause
