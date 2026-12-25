@echo off
chcp 65001 >nul
cd /d "%~dp0.."

rem 隔离内置 QQ 的数据目录（必须与 scripts\start_napcat.bat 保持一致，否则开机自启又会卡在初始化）
for %%I in ("%~dp0..\napcat-node\qqdata") do set "NAPCAT_QQ_DATA_DIR=%%~fI"

if not exist "logs" mkdir "logs"

set "QQ="
if exist "napcat-node\napcat\config\quick_login.txt" set /p QQ=<"napcat-node\napcat\config\quick_login.txt"

set "QARGS="
if defined QQ set "QARGS=-q %QQ%"

call "%~dp0..\napcat-node\napcat.bat" %QARGS% < nul >> "logs\napcat.log" 2>&1
