@echo off
cd /d "%~dp0"
echo 启动Napcat…
start cmd.exe /k scripts\start_napcat.bat
echo 启动 QQ 群打卡（前台运行，关闭窗口即停止）...
echo 日志同时写入 logs\qqcheck.log
echo.
python main.py
echo.
echo 程序已退出（代码 %ERRORLEVEL%）。
pause
