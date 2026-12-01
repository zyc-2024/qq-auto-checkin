@echo off
chcp 65001 >nul
cd /d "%~dp0.."

if not exist "logs" mkdir "logs"

set "QQ="
if exist "napcat\quick_login.txt" set /p QQ=<"napcat\quick_login.txt"

set "QARGS="
if defined QQ set "QARGS=-q %QQ%"

call "napcat\launcher-user.bat" %QARGS% < nul >> "logs\napcat.log" 2>&1
