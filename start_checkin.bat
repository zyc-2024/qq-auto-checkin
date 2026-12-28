@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 结束正在运行的QQ进程…
taskkill /f /im qq.exe
echo 启动 Napcat……
start cmd /c "%~dp0scripts\start_napcat.bat"
echo 启动 QQ 群打卡（前台运行，关闭窗口即停止）...
echo 日志同时写入 logs\qqcheck.log
echo.
python main.py
echo.
echo 程序已退出（代码 %ERRORLEVEL%）。
pause
